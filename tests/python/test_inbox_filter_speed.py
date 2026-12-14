"""A filtered inbox page does its work once, and a quiet inbox does not redo it (performance, 2026-12-14).

With a filter set, the first page of GET /conversations cost two to three times the plain one:
  - it read the state of the whole inbox a second time (up to 5,000 rows) only to count "Needs you" per account;
  - it ran the filter twice, once for the state of every matching row and once for the 40 rows of the page (a search or
    "needs reply" reads every conversation, so that was two full reads);
  - and an open inbox asks again every five seconds, reading the same rows each time while nothing changed.

Now the second read asks SQLite only for the rows that can be under "Needs you", the page is fetched by id from the
rows already read, and a heavy read is kept for as long as nothing was written to the store. This file checks that
each of the three answers exactly what the long way answers:

1. a row the short read drops is never "Needs you", whatever the bot, and the counts under a filter equal the counts
   of the plain page;
2. the first page under every filter holds the rows the list itself returns, and a search runs once;
3. a kept read is never served after a write (through this module, on its connection, or from another connection),
   never leaks a change made to a returned row, and nothing outside the store is kept.

    python tests/run.py inbox_filter_speed
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import dataclasses
import json
import os
import random
import sqlite3
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlencode

_STATE = tempfile.mkdtemp(prefix="javis-inbox-filter-")
os.environ["JAVIS_STATE_DIR"] = _STATE
os.environ["JAVIS_SESSIONS_DB"] = str(Path(_STATE) / "sessions.db")
os.environ["BRAINS_DIR"] = str(Path(_STATE) / "brains")
os.environ["JAVIS_ALLOWED_HOSTS"] = "testserver"
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import chatbot_store  # noqa: E402
import conversations as C  # noqa: E402
import inbox_state  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  " + str(extra)[:500]) if extra and not cond else ""))
    if not cond:
        fails.append(name)


if _STATE not in str(C.DB_PATH):
    print(f"FAIL the inbox store is not in the temp dir: {C.DB_PATH}. STOP.")
    sys.exit(1)

rnd = random.Random(20261214)
NOW = time.time()

# Three bots that differ in every way the state looks at, a bot that was deleted, and chats with no bot.
BOTS = {}
for name, audience in (("all", "all"), ("chosen", "chon"), ("groups", "nhom")):
    bid, err = chatbot_store.create_bot({"name": name, "agent_slug": name, "brain": "b", "muc_quyen": "suggest",
                                         "audience": audience, "xac_nhan_rui_ro": True})
    if not bid:
        print("FAIL could not create a bot:", err)
        sys.exit(1)
    BOTS[name] = bid
BOT_IDS = list(BOTS.values()) + ["bot-deleted", ""]
ACCOUNTS = [("zalo", "z1"), ("zalo", "z2"), ("messenger", "page1"), ("telegram", "tg1")]
METAS = ["{}", "{}", "{}", "{}", json.dumps({"draft": {"text": "Dạ có ạ"}}), json.dumps({"draft": {"text": "  "}}),
         json.dumps({"note": "a draft was discussed"}), json.dumps({"draft": None, "x": 1})]
LAST = ["alo shop", "còn hàng không", "Lan đã đồng ý kết bạn", "ok", "Bạn vừa kết bạn với Hoa"]

db = C._conn()
for ch, a in ACCOUNTS:
    db.execute("INSERT INTO channel_accounts(id, channel, external_account_id, display_name, bot_id, status, created_at,"
               " updated_at) VALUES(?,?,?,?,?,?,?,?)", (f"{ch}:{a}", ch, a, a, "", "active", NOW, NOW))
for i in range(3):
    db.execute("INSERT INTO inbox_tags(name, color, position, created_at) VALUES(?,?,?,?)", (f"T{i}", "gray", i, NOW))
for i in range(1, 701):
    ch, a = rnd.choice(ACCOUNTS)
    group = rnd.random() < 0.25
    chat_id = f"g{i}" if group else (f"cmt:{i}_{i}" if ch == "messenger" and rnd.random() < 0.3 else f"u{i}")
    db.execute("INSERT INTO customers(id, channel_account_id, external_user_id, name, created_at, updated_at, phone)"
               " VALUES(?,?,?,?,?,?,?)", (i, f"{ch}:{a}", f"u{i}", f"Khach {i}", NOW, NOW, "0900000%03d" % i if i % 6 == 0 else ""))
    db.execute(
        "INSERT INTO conversations(id, channel_account_id, customer_id, bot_id, external_chat_id, chat_type, title, mode,"
        " last_message, last_message_at, last_sender_type, unread_count, message_count, metadata_json, created_at,"
        " updated_at, network, pinned, contact, hidden) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (i, f"{ch}:{a}", i, rnd.choice(BOT_IDS), chat_id, "group" if group else "private", f"Nhom {i}" if group else "",
         rnd.choice(["ai", "ai", "ai", "human", "waiting", "draft"]), rnd.choice(LAST), NOW - rnd.random() * 86400 * 60,
         rnd.choice(["customer", "customer", "ai", "human"]), rnd.choice([0, 0, 0, 1, 4]), rnd.randint(1, 20),
         rnd.choice(METAS), NOW - 1e6, NOW - rnd.random() * 1e5, rnd.choice(["", "", "instagram"]),
         1 if rnd.random() < 0.03 else 0, rnd.choice(["", "", "0912345678", "a@b.co"]), 1 if rnd.random() < 0.06 else 0))
    if rnd.random() < 0.25:
        db.execute("INSERT INTO conversation_tags(conversation_id, tag_id, created_at) VALUES(?,?,?)", (i, rnd.randint(1, 3), NOW))
db.commit()

# Someone called a bot in these chats (the approval queue): some where the bot is not allowed, some where it is.
rows_all = [dict(r) for r in db.execute("SELECT id, bot_id, external_chat_id, chat_type, unread_count FROM conversations")]
CALLED = {bid: [] for bid in BOTS.values()}
for r in rnd.sample([r for r in rows_all if r["bot_id"] in CALLED], 60):
    CALLED[r["bot_id"]].append({"chat_id": r["external_chat_id"], "lan": rnd.choice([0, 1, 3])})
RUNNING = {BOTS["all"]: True, BOTS["chosen"]: True, BOTS["groups"]: False}

# ── 1. the short read drops only rows that can never be "Needs you" ──
called_ids = sorted({x["chat_id"] for xs in CALLED.values() for x in xs if x["lan"] > 0})
full = C.state_rows(hidden="exclude")
cut = C.state_rows(hidden="exclude", maybe_you=called_ids)
kept_ids = {r["id"] for r in cut}
check("the short read returns rows of the full read, the same rows for the ones it keeps",
      kept_ids <= {r["id"] for r in full} and all(r in full for r in cut) and 0 < len(cut) < len(full), (len(cut), len(full)))
bots = {bid: chatbot_store.get_bot(bid) for bid in BOTS.values()}
pending = {bid: {x["chat_id"]: x["lan"] for x in xs if x["lan"] > 0} for bid, xs in CALLED.items()}
wrong, you_full = [], 0
for r in full:
    for running in (True, False):
        for hes in (None, [(r["bot_id"], r["external_chat_id"])]):
            who = inbox_state.state(r, bots.get(r["bot_id"]), running, pending.get(r["bot_id"], {}),
                                    C.khach_dang_cho(r, hes))["who"]
            you_full += who == "you"
            if who == "you" and r["id"] not in kept_ids:
                wrong.append((r["id"], running, bool(hes)))
check("no dropped row is 'Needs you', with the bot running or not, in a hesitant group or not", not wrong and you_full > 50,
      (wrong[:3], you_full))
codes = {inbox_state.state(r, bots.get(r["bot_id"]), RUNNING.get(r["bot_id"], False), pending.get(r["bot_id"], {}),
                           C.khach_dang_cho(r))["who_code"] for r in cut}
# ("waiting_you" needs a customer waiting in a chat the owner took over, which the inbox's rule never reports.)
check("the store holds every way the inbox reports 'Needs you' (a call, a draft, a customer waiting with no bot on it)",
      {"pending", "draft_ready", "waiting", "bot_off_waiting"} <= codes, sorted(codes))
check("with no called chat the read still lets drafts and unread chats through",
      {r["id"] for r in C.state_rows(hidden="exclude", maybe_you=[])}
      == {r["id"] for r in full if r["unread_count"] > 0 or "draft" in json.dumps(r["metadata"])})
check("the bots of the inbox are read off the counts table",
      sorted(C.inbox_bot_ids()) == sorted({r["bot_id"] for r in rows_all if r["bot_id"]}))

# ── the routes ──
from fastapi.testclient import TestClient  # noqa: E402
import main  # noqa: E402
import routes.conversations as conv_routes  # noqa: E402

DEPS = conv_routes._DEPS
conv_routes._DEPS = dataclasses.replace(
    DEPS, bot_status=lambda bid: {"running": RUNNING.get(bid, False)}, pending=lambda bid: list(CALLED.get(bid, [])))
cl = TestClient(main.app)


def get(**params):
    r = cl.get("/conversations?" + urlencode(params))
    assert r.status_code == 200, (r.status_code, r.text[:300])
    return r.json()


def fresh(**params):
    C._KEPT_READS.clear()
    return get(**params)


FILTERS = [dict(q="Khach 1"), dict(q="0900000"), dict(status="unread"), dict(status="need_reply"), dict(status="human"),
           dict(status="hidden"), dict(chat_type="group"), dict(chat_type="private"), dict(bot_id=BOTS["all"]),
           dict(bot_id="-"), dict(account_id="zalo:z1"), dict(account_ids="zalo:z1,telegram:tg1"), dict(tag=1),
           dict(has_contact=1), dict(sort="waiting", chat_type="private"), dict(pinned=1), dict(last_by="customer"),
           dict(network="instagram"), dict(channel="messenger"), dict(tags_any="1,2"), dict(tags_none="3", q="Khach"),
           dict(kind="comment", channel="messenger"), dict(has_phone=1, chat_type="private"), dict(mode="human"),
           dict(account_id="zalo:z1", account_ids="zalo:z1,zalo:z2"), dict(who="you", chat_type="private"),
           dict(who="log", q="Khach 2"), dict(q="nothing matches this")]
whole = get(limit=40)["who_counts"]
check("(setup) the plain page counts chats under 'Needs you' on several accounts",
      whole["you_total"] > 20 and len(whole["you_by_account"]) >= 3, whole)
bad = []
for f in FILTERS:
    w = get(limit=40, **f)["who_counts"]
    if w["you_by_account"] != whole["you_by_account"] or w["you_total"] != whole["you_total"]:
        bad.append((f, w["you_total"]))
check("under every filter the per-account 'Needs you' numbers are the plain page's (counted from the short read)",
      not bad, bad[:3])

seen_kw = []
real_state_rows = C.state_rows


def spy_state_rows(**kw):
    seen_kw.append(kw)
    return real_state_rows(**kw)


C.state_rows = spy_state_rows
get(limit=40, chat_type="group")
check("a filtered page asks the second read for the called chats only",
      len(seen_kw) == 2 and seen_kw[1].get("maybe_you") == called_ids, [k.get("maybe_you") for k in seen_kw])
seen_kw.clear()
get(limit=40)
check("the plain page reads the state once", len(seen_kw) == 1 and seen_kw[0].get("maybe_you") is None)
# More called chats than one query takes: the caller reads every row, and counts the same.
many = [{"chat_id": "x%d" % i, "lan": 1} for i in range(C.MAX_CALLED_CHATS + 1)]
conv_routes._DEPS = dataclasses.replace(conv_routes._DEPS, pending=lambda bid: list(CALLED.get(bid, [])) + many)
seen_kw.clear()
w = get(limit=40, chat_type="group")["who_counts"]
check("too many called chats: the full read, the same numbers",
      seen_kw[1].get("maybe_you", 0) is None and w["you_by_account"] == whole["you_by_account"], seen_kw[1].get("maybe_you"))
conv_routes._DEPS = dataclasses.replace(conv_routes._DEPS, pending=lambda bid: list(CALLED.get(bid, [])))
C.state_rows = real_state_rows


# ── 2. the first page is the head of the rows already read ──
def store_args(f: dict) -> dict:
    """The arguments GET /conversations hands the list for the route parameters `f` (first page, no `who`)."""
    kw = {k: v for k, v in f.items() if k in ("q", "status", "chat_type", "bot_id", "account_id", "sort", "last_by",
                                                "network", "channel", "mode", "kind")}
    for k in ("account_ids", "tags_any", "tags_none"):
        if k in f:
            kw[k] = f[k].split(",")
    for k in ("has_contact", "pinned", "has_phone"):
        if k in f:
            kw[k] = True
    if "tag" in f:
        kw["tag"] = int(f["tag"])
    kw["hidden"] = "only" if f.get("status") == "hidden" else ("" if str(f.get("q") or "").strip() else "exclude")
    return kw


bad = []
for f in FILTERS + [dict()]:
    if "who" in f:
        continue
    for limit in (1, 7, 40, 200):
        got = [c["id"] for c in get(limit=limit, **f)["items"]]
        want = [c["id"] for c in C.danh_sach(limit=limit, **store_args(f))]
        if got != want:
            bad.append((f, limit, got[:5], want[:5]))
check("the first page under every filter holds the rows the list itself returns, in its order", not bad, bad[:2])
page = get(limit=40, q="Khach 1")
check("the rows of a page fetched by id are whole (names, state, tags)",
      page["items"] and all(k in page["items"][0] for k in ("customer_name", "who", "who_code", "tags", "bot_name", "need_reply")),
      sorted(page["items"][0])[:40] if page["items"] else page)

statements = []
db = C._conn()


def count_reads(**params):
    """How many statements one fresh page load runs over `conversations`, and how many of them filter by a search."""
    C._KEPT_READS.clear()
    statements.clear()
    db.set_trace_callback(statements.append)
    try:
        get(**params)
    finally:
        db.set_trace_callback(None)
    over = [s for s in statements if "FROM conversations c" in s]
    return len([s for s in over if "LIKE" in s and "khach 1" in s.lower()]), len(over)


searches, _ = count_reads(limit=40, q="Khach 1")
check("a search reads the inbox once for a page (it was twice): the state read, then the page by id",
      searches == 2 and sum(1 for s in statements if "LIKE" in s and "khach 1" in s.lower() and "c.id IN" not in s) == 1,
      [s[:160] for s in statements if "khach 1" in s.lower()])

# ── 3. a kept read is exact ──
C._KEPT_READS.clear()
first = get(limit=40, chat_type="private")
statements.clear()
db.set_trace_callback(statements.append)
again = get(limit=40, chat_type="private")
db.set_trace_callback(None)
heavy = [s for s in statements if "c.metadata_json, c.contact" in s]
check("asked again with nothing written, the page runs no state read and no 'today' count",
      not heavy and not [s for s in statements if "ix_msg_time" in s or "ix_conv_last" in s], [s[:120] for s in heavy])
check("...and answers the same", again == first)
check("the kept reads stay few", 0 < len(C._KEPT_READS) <= C._KEPT_READS_MAX, len(C._KEPT_READS))

target = next(r for r in rows_all if r["chat_type"] == "private" and r["unread_count"] == 0)


def write_through_module():
    C.mark_unread(target["id"])


def write_on_the_connection():
    C._conn().execute("UPDATE conversations SET mode='human', last_sender_type='customer' WHERE id=?", (target["id"],))


def write_without_commit():
    C._conn().execute("UPDATE conversations SET unread_count=unread_count+1 WHERE chat_type='private' AND id % 9 = 0")


def write_from_another_connection():
    C._conn().commit()
    other = sqlite3.connect(str(C.DB_PATH), timeout=10)
    other.execute("UPDATE conversations SET hidden=1-hidden WHERE id % 11 = 0")
    other.commit()
    other.close()


def write_a_message():
    C.ghi_su_kien({"channel": "telegram", "account_id": "tg1", "external_chat_id": "brand-new", "chat_type": "private",
                   "sender_type": "customer", "sender_id": "kx", "sender_name": "Khach moi", "text": "alo", "created_at": time.time()})


def delete_one():
    C.delete_conversation(next(r["id"] for r in rows_all if r["chat_type"] == "private" and r["id"] != target["id"]))


VIEWS = [dict(limit=40, chat_type="private"), dict(limit=40), dict(limit=40, status="unread"), dict(limit=40, q="Khach")]
for label, write in (("a write through the store's functions", write_through_module),
                     ("a write on the store's connection", write_on_the_connection),
                     ("a write not committed yet", write_without_commit),
                     ("a write from another connection", write_from_another_connection),
                     ("a new message", write_a_message), ("a deleted conversation", delete_one)):
    before = [get(**v) for v in VIEWS]            # fills the kept reads
    write()
    after = [get(**v) for v in VIEWS]
    truth = [fresh(**v) for v in VIEWS]
    check(f"after {label}, every view answers what a read from scratch answers", after == truth,
          [i for i, (a, b) in enumerate(zip(after, truth)) if a != b])
    check("...and that is not the answer from before the write", after != before)
C._conn().commit()

a = C.state_rows(hidden="exclude")
a[0]["mode"], a[0]["metadata"]["x"] = "changed by the caller", 1
a.pop()
b = C.state_rows(hidden="exclude")
check("a caller that changes the rows it got does not change the next read",
      b[0]["mode"] != "changed by the caller" and "x" not in b[0]["metadata"] and len(b) == len(a) + 1)

# What is outside the store is never kept: a bot that stops running changes who handles its chats at once.
before = get(limit=40)["who_counts"]
RUNNING[BOTS["all"]] = False
after = get(limit=40)["who_counts"]
check("a bot that stops shows on the next page with no write to the store (only SQLite's rows are kept)",
      after != before and after["you"] > before["you"], (before, after))
RUNNING[BOTS["all"]] = True
check("...and back", get(limit=40)["who_counts"] == before)

for i in range(C._KEPT_READS_MAX * 3):
    get(limit=40, q="Khach %d" % i)
check("many different filters do not pile up kept reads", len(C._KEPT_READS) <= C._KEPT_READS_MAX, len(C._KEPT_READS))
view = get(limit=40, chat_type="private")
C.close()
check("closing the store drops the kept reads", not C._KEPT_READS)
check("...and a reopened store answers the same", get(limit=40, chat_type="private") == view)

# Today's numbers are kept too, and follow the day: the start of the day is part of what is asked.
stats = C.thong_ke()
real_day = C._dau_ngay
C._dau_ngay = lambda: real_day() - 86400 * 30
wider = C.thong_ke()
C._dau_ngay = real_day
check("today's numbers are asked again when the day changes",
      wider["hom_nay"] > stats["hom_nay"] and C.thong_ke() == stats, (stats["hom_nay"], wider["hom_nay"]))

conv_routes._DEPS = DEPS
print()
if fails:
    print(f"FAILED ({len(fails)}): " + "; ".join(fails))
    sys.exit(1)
print("OK - inbox_filter_speed")
