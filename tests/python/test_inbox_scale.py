"""The Chatbot inbox costs the same whatever the number of conversations (performance, 2026-12-14).

Before: every page load counted the whole `conversations` table three times (the filter counts, the header numbers,
the accounts) and sorted every conversation to show forty. With 100,000 chats the first page took over 400 ms, under
the store's lock, and it grew with every customer.

Now the counts come from `inbox_counts`, a small table the database keeps with triggers, and a page of the list is
read off an index already in the list's order. This file checks:

1. `inbox_counts` stays equal to a fresh count of `conversations` through every kind of write;
2. the three count functions answer exactly what the old full reads answered, for every filter;
3. the list returns the same rows in the same order whichever way a page is read, and picks the cheap way;
4. an old store gets the table on its first start, a store that drifted is repaired, a healthy one is left alone;
5. the work of a page load does not grow when the inbox grows tenfold.

    python tests/run.py inbox_scale
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import random
import sys
import tempfile
import time
from pathlib import Path

_STATE = tempfile.mkdtemp(prefix="javis-inbox-scale-")
os.environ["JAVIS_STATE_DIR"] = _STATE
os.environ["JAVIS_SESSIONS_DB"] = str(Path(_STATE) / "sessions.db")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import conversations as C  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  " + str(extra)[:400]) if extra and not cond else ""))
    if not cond:
        fails.append(name)


if _STATE not in str(C.DB_PATH):
    print(f"FAIL the inbox store is not in the temp dir: {C.DB_PATH}. STOP.")
    sys.exit(1)

rnd = random.Random(20261214)
NOW = time.time()
ACCOUNTS = [("zalo", "z1"), ("zalo", "z2"), ("messenger", "page1"), ("messenger", "page2"), ("telegram", "tg1")]
BOTS = ["bot-a", "bot-b", "bot-c", ""]
NETWORKS = ["", "", "", "instagram", "tiktok"]
MODES = ["ai", "ai", "ai", "ai", "human", "waiting", "draft"]


def add_accounts(db):
    for ch, a in ACCOUNTS + [("zalo", "empty")]:       # one account that never has a conversation
        db.execute("INSERT OR IGNORE INTO channel_accounts(id, channel, external_account_id, display_name, bot_id, status,"
                   " created_at, updated_at) VALUES(?,?,?,?,?,?,?,?)", (f"{ch}:{a}", ch, a, a, "", "active", NOW, NOW))
    for i in range(4):
        db.execute("INSERT INTO inbox_tags(name, color, position, created_at) VALUES(?,?,?,?)", (f"T{i}", "gray", i, NOW))


def add_conversations(db, n, orphans=True):
    """`n` random conversations, a few of them on an account no row of channel_accounts describes."""
    # Ids continue after whatever the store already holds (the normal write path numbers its own rows).
    start = 1 + max(db.execute("SELECT COALESCE(MAX(id), 0) FROM conversations").fetchone()[0],
                    db.execute("SELECT COALESCE(MAX(id), 0) FROM customers").fetchone()[0],
                    db.execute("SELECT COALESCE(MAX(seq), 0) FROM sqlite_sequence WHERE name IN"
                               " ('conversations', 'customers')").fetchone()[0])
    for i in range(start, start + n):
        ch, a = rnd.choice(ACCOUNTS)
        acc = f"{ch}:{a}" if not (orphans and rnd.random() < 0.01) else "ghost:1"
        group = rnd.random() < 0.2
        # Today's chats, older ones, a few without any message time (NULL sorts by updated_at).
        last = None if rnd.random() < 0.03 else NOW - (rnd.random() ** 3) * 86400 * 200
        chat_id = f"g{i}" if group else (f"cmt:{i}_{i}" if ch == "messenger" and rnd.random() < 0.2 else f"u{i}")
        db.execute(
            "INSERT INTO customers(id, channel_account_id, external_user_id, name, created_at, updated_at, phone)"
            " VALUES(?,?,?,?,?,?,?)", (i, acc, f"u{i}", f"Khach {i}", NOW, NOW, "0900000%03d" % (i % 1000) if i % 5 == 0 else ""))
        db.execute(
            "INSERT INTO conversations(id, channel_account_id, customer_id, bot_id, external_chat_id, chat_type, title,"
            " mode, last_message, last_message_at, last_sender_type, unread_count, message_count, metadata_json,"
            " created_at, updated_at, network, pinned, contact, hidden) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (i, acc, i, rnd.choice(BOTS), chat_id, "group" if group else "private", f"Nhom {i}" if group else "",
             rnd.choice(MODES), "tin cuoi %d" % i, last, rnd.choice(["customer", "customer", "ai", "human"]),
             rnd.choice([0, 0, 0, 0, 1, 3]), rnd.randint(0, 30), "{}", NOW - 1e6, NOW - rnd.random() * 1e6,
             rnd.choice(NETWORKS), 1 if rnd.random() < 0.02 else 0,
             rnd.choice(["", "", "", "0912345678", "a@b.co"]), 1 if rnd.random() < 0.05 else 0))
        for _j in range(rnd.randint(0, 3)):
            db.execute("INSERT INTO messages(conversation_id, sender_type, text, created_at) VALUES(?,?,?,?)",
                       (i, rnd.choice(["customer", "ai"]), "x", NOW - rnd.random() * 86400 * 3))
        if rnd.random() < 0.2:
            db.execute("INSERT OR IGNORE INTO conversation_tags(conversation_id, tag_id, created_at) VALUES(?,?,?)",
                       (i, rnd.randint(1, 4), NOW))
    db.commit()


db = C._conn()
add_accounts(db)
add_conversations(db, 1500)


# ── the table against a fresh count ──
def fresh_counts(db):
    return sorted(tuple(r) for r in db.execute(
        "SELECT " + ", ".join("c." + k for k in C._COUNT_KEY) + ", "
        + ", ".join(f"SUM({v.format(p='c')})" for v in C._COUNT_SUMS.values())
        + " FROM conversations c GROUP BY " + ", ".join("c." + k for k in C._COUNT_KEY)).fetchall())


def kept_counts(db):
    return sorted(tuple(r) for r in db.execute(
        f"SELECT {', '.join(C._COUNT_KEY)}, {', '.join(C._COUNT_SUMS)} FROM inbox_counts").fetchall())


check("the counts table holds what a fresh count gives, after 1,500 inserts", kept_counts(db) == fresh_counts(db))
check("it is small: a row per (account, bot, chat type, hidden, network), not per conversation",
      0 < len(kept_counts(db)) < 400, len(kept_counts(db)))


# ── the reads this change replaced, kept here as the reference ──
def old_filter_counts(hesitant=None, exclude_account_ids=None):
    sql_nr, args_nr = C._sql_can_tra_loi(hesitant)
    where_x, args_x = C._exclude_accounts_sql(exclude_account_ids)
    and_x = "".join(" AND " + w for w in where_x)
    rows = db.execute(
        "SELECT c.bot_id AS bot_id, COUNT(*) AS tong,"
        " SUM(CASE WHEN c.unread_count>0 THEN 1 ELSE 0 END) AS unread,"
        f" SUM(CASE WHEN {sql_nr} THEN 1 ELSE 0 END) AS need_reply,"
        " SUM(CASE WHEN c.mode='human' THEN 1 ELSE 0 END) AS human,"
        " SUM(CASE WHEN c.chat_type='group' THEN 1 ELSE 0 END) AS grp,"
        " SUM(CASE WHEN c.contact!='' THEN 1 ELSE 0 END) AS contact"
        " FROM conversations c WHERE c.hidden=0" + and_x + " GROUP BY c.bot_id", args_nr + args_x).fetchall()
    n_hidden = db.execute("SELECT COUNT(*) FROM conversations c WHERE c.hidden=1" + and_x, args_x).fetchone()[0]
    nets = db.execute("SELECT c.network AS network, COUNT(*) AS n FROM conversations c"
                      " WHERE c.hidden=0 AND c.network!=''" + and_x + " GROUP BY c.network", args_x).fetchall()
    out = {"tong": 0, "bots": {}, "status": {"unread": 0, "need_reply": 0, "human": 0, "hidden": int(n_hidden or 0)},
           "type": {"group": 0, "private": 0}, "has_contact": 0,
           "networks": {str(r["network"]): int(r["n"] or 0) for r in nets}}
    for r in rows:
        tong = int(r["tong"] or 0)
        out["tong"] += tong
        out["bots"][str(r["bot_id"] or "")] = {
            "tong": tong, "unread": int(r["unread"] or 0), "need_reply": int(r["need_reply"] or 0),
            "human": int(r["human"] or 0)}
        for k in ("unread", "need_reply", "human"):
            out["status"][k] += int(r[k] or 0)
        out["type"]["group"] += int(r["grp"] or 0)
        out["type"]["private"] += tong - int(r["grp"] or 0)
        out["has_contact"] += int(r["contact"] or 0)
    return out


def old_header(bot_id="", channel="", account_id="", exclude_account_ids=None):
    where, args = ["1=1"], []
    if bot_id:
        where.append("c.bot_id=?"); args.append(str(bot_id))
    if channel:
        where.append("a.channel=?"); args.append(str(channel))
    if account_id:
        where.append("c.channel_account_id=?"); args.append(str(account_id))
    where_x, args_x = C._exclude_accounts_sql(exclude_account_ids)
    w = " AND ".join(where + where_x)
    args += args_x
    day = C._dau_ngay()
    r = db.execute(
        "SELECT COUNT(*) AS tong,"
        " SUM(CASE WHEN COALESCE(c.last_message_at,0)>=? THEN 1 ELSE 0 END) AS hom_nay,"
        " SUM(CASE WHEN c.unread_count>0 AND c.hidden=0 THEN 1 ELSE 0 END) AS chua_doc,"
        " SUM(CASE WHEN c.mode IN ('human','waiting') THEN 1 ELSE 0 END) AS can_nguoi,"
        " SUM(c.message_count) AS tin"
        f" FROM conversations c JOIN channel_accounts a ON a.id=c.channel_account_id WHERE {w}", [day] + args).fetchone()
    today = db.execute(
        "SELECT COUNT(*) FROM messages m JOIN conversations c ON c.id=m.conversation_id"
        " JOIN channel_accounts a ON a.id=c.channel_account_id"
        f" WHERE m.created_at>=? AND m.sender_type='customer' AND {w}", [day] + args).fetchone()[0]
    by_channel = db.execute(
        "SELECT a.channel AS channel, COUNT(*) AS n FROM conversations c"
        f" JOIN channel_accounts a ON a.id=c.channel_account_id WHERE {w} AND c.hidden=0 GROUP BY a.channel",
        args).fetchall()
    return {"tong": int(r["tong"] or 0), "hom_nay": int(r["hom_nay"] or 0), "chua_doc": int(r["chua_doc"] or 0),
            "can_nguoi": int(r["can_nguoi"] or 0), "tin": int(r["tin"] or 0), "tin_khach_hom_nay": int(today or 0),
            "theo_kenh": {str(x["channel"]): int(x["n"]) for x in by_channel}}


def old_accounts():
    return sorted((r["id"], r["so_hoi_thoai"], r["chua_doc"], r["lan_cuoi"]) for r in db.execute(
        "SELECT a.*, COUNT(c.id) AS so_hoi_thoai,"
        " COALESCE(SUM(CASE WHEN c.unread_count>0 THEN 1 ELSE 0 END),0) AS chua_doc,"
        " MAX(c.last_message_at) AS lan_cuoi"
        " FROM channel_accounts a LEFT JOIN conversations c ON c.channel_account_id=a.id"
        " GROUP BY a.id").fetchall())


def old_count(**f):
    where, args = C._list_where(**f)
    return int(db.execute("SELECT COUNT(*) FROM conversations c JOIN channel_accounts a ON a.id=c.channel_account_id"
                          " LEFT JOIN customers k ON k.id=c.customer_id"
                          + (" WHERE " + " AND ".join(where) if where else ""), args).fetchone()[0] or 0)


def groups_called(n):
    """(bot, chat id) pairs as the reply-policy store hands them over: real groups, a private chat, a pair that
    matches no conversation, and a group named with another bot."""
    rows = db.execute("SELECT bot_id, external_chat_id FROM conversations WHERE chat_type='group' ORDER BY id LIMIT ?",
                      (n,)).fetchall()
    one = db.execute("SELECT bot_id, external_chat_id FROM conversations WHERE chat_type='private' LIMIT 1").fetchone()
    return [(r[0], r[1]) for r in rows] + [(one[0], one[1]), ("bot-a", "nowhere"), ("bot-zz", rows[0][1])]


EXCLUDES = [None, ["zalo:z1"], ["messenger:page1", "telegram:tg1", "no:such"]]


def counts_match(label):
    bad = []
    for hes in (None, groups_called(40)):
        for ex in EXCLUDES:
            if C.dem_bo_loc(hes, ex) != old_filter_counts(hes, ex):
                bad.append(("filters", bool(hes), ex))
    for bot in ("", "bot-a", "bot-zz"):
        for ch in ("", "zalo", "messenger", "none"):
            for acc in ("", "zalo:z2", "messenger:page2"):
                for ex in EXCLUDES:
                    if C.thong_ke(bot, ch, acc, ex) != old_header(bot, ch, acc, ex):
                        bad.append(("header", bot, ch, acc, ex))
    if sorted((a["id"], a["so_hoi_thoai"], a["chua_doc"], a["lan_cuoi"]) for a in C.tai_khoan()) != old_accounts():
        bad.append(("accounts",))
    check(f"the filter counts, the header numbers and the accounts answer as the full reads did ({label})", not bad, bad[:3])


counts_match("random store")
check("an account without a conversation is still listed, with zeros",
      any(a["id"] == "zalo:empty" and a["so_hoi_thoai"] == 0 and a["chua_doc"] == 0 and a["lan_cuoi"] is None
          for a in C.tai_khoan()))

# count_list: from the table when only key filters are set, the old count otherwise
count_cases = [dict(), dict(hidden="exclude"), dict(hidden="only"), dict(account_id="zalo:z1", hidden="exclude"),
               dict(account_id="zalo:z1", chat_type="group"), dict(bot_id="bot-b"), dict(bot_id=C.BOT_KHONG_CO),
               dict(channel="messenger", chat_type="private"), dict(account_ids=["zalo:z1", "zalo:z2"]),
               dict(exclude_account_ids=["zalo:z1"], network="instagram"), dict(network="Not A Network!"),
               dict(account_id="ghost:1"), dict(chat_type="other"), dict(status="unread"), dict(status="need_reply"),
               dict(q="Khach 12"), dict(tag=2), dict(has_contact=True), dict(kind="comment"), dict(pinned=True),
               dict(tags_any=["1", "x"]), dict(tags_none=["2"]), dict(since=NOW - 86400), dict(last_by="customer"),
               dict(mode="human"), dict(has_phone=True), dict(q=" ")]
bad = [f for f in count_cases if C.count_list(**f) != old_count(**f)]
check("counting a list gives the old number, for filters the table knows and for the others", not bad, bad[:3])

# ── every kind of write keeps the table right ──
ids = [r[0] for r in db.execute("SELECT id FROM conversations").fetchall()]
for cid in rnd.sample(ids, 60):
    C.danh_dau_da_doc(cid)
for cid in rnd.sample(ids, 60):
    C.mark_unread(cid)
for cid in rnd.sample(ids, 40):
    C.set_hidden(cid, rnd.random() < 0.5)
for cid in rnd.sample(ids, 40):
    C.dat_che_do(cid, rnd.choice(["ai", "human"]))
for cid in rnd.sample(ids, 20):
    C.dat_ghim(cid, True)
C.set_account_bot("zalo:z2", "bot-c")                              # every chat of one account changes bot
check("...after reads, unreads, hides, mode changes and a bot moved onto an account", kept_counts(db) == fresh_counts(db))
for cid in rnd.sample(ids, 30):
    C.delete_conversation(cid)
db.execute("UPDATE conversations SET chat_type='group' WHERE id % 37 = 0")
db.execute("UPDATE conversations SET network='threads' WHERE id % 41 = 0")
db.execute("UPDATE conversations SET contact='0987654321', message_count=message_count+5 WHERE id % 43 = 0")
db.execute("UPDATE conversations SET last_sender_type='customer', mode='waiting' WHERE id % 47 = 0")
db.execute("UPDATE conversations SET channel_account_id='zalo:z1' WHERE channel_account_id='ghost:1' AND id % 2 = 0"
           " AND external_chat_id NOT IN (SELECT external_chat_id FROM conversations WHERE channel_account_id='zalo:z1')")
db.execute("UPDATE conversations SET title='renamed', updated_at=updated_at+1 WHERE id % 5 = 0")   # nothing counted moves
db.commit()
check("...after deletes and direct updates of every counted column", kept_counts(db) == fresh_counts(db))
check("no row is left at zero", not db.execute("SELECT 1 FROM inbox_counts WHERE n<=0").fetchone())

# A real message through the normal path: a new conversation, then a reply in it.
ev = {"channel": "telegram", "account_id": "tg1", "external_chat_id": "new-chat", "chat_type": "private",
      "sender_type": "customer", "sender_id": "kx", "sender_name": "Khach moi", "text": "alo", "created_at": NOW}
C.ghi_su_kien(ev)
C.ghi_su_kien(dict(ev, sender_type="ai", sender_id="bot", text="da", created_at=NOW + 1))
C.ghi_su_kien(dict(ev, text="so cua em 0912345678", created_at=NOW + 2))
check("...after messages written the normal way (a new chat, an answer, a phone number left)",
      kept_counts(db) == fresh_counts(db))
# A statement with its own conflict rule fires the triggers too: their bodies must not inherit it.
db.execute("INSERT OR IGNORE INTO conversations(channel_account_id, external_chat_id, created_at, updated_at)"
           " VALUES('zalo:z1', 'or-ignore-1', ?, ?)", (NOW, NOW))
db.execute("INSERT OR IGNORE INTO conversations(channel_account_id, external_chat_id, created_at, updated_at)"
           " VALUES('zalo:z1', 'or-ignore-1', ?, ?)", (NOW, NOW))        # a duplicate: ignored, counted once
db.execute("UPDATE OR IGNORE conversations SET hidden=1 WHERE external_chat_id='or-ignore-1'")
db.commit()
check("...after INSERT OR IGNORE and UPDATE OR IGNORE statements", kept_counts(db) == fresh_counts(db))
counts_match("after the writes")

# ── the list: same rows, same order, whichever way a page is read ──
list_cases = [dict(hidden="exclude"), dict(), dict(hidden="only"), dict(bot_id="bot-a", hidden="exclude"),
              dict(bot_id=C.BOT_KHONG_CO), dict(account_id="zalo:z1"), dict(account_ids=["zalo:z2", "messenger:page1"]),
              dict(exclude_account_ids=["zalo:z1"], hidden="exclude"), dict(chat_type="group"), dict(channel="messenger"),
              dict(network="instagram"), dict(status="unread", hidden="exclude"), dict(status="human"),
              dict(status="need_reply"), dict(q="Khach 1"), dict(tag=1), dict(pinned=True), dict(kind="message"),
              dict(has_phone=True), dict(since=NOW - 86400 * 5), dict(last_by="ai"), dict(mode="waiting")]
real_choice = C._walk_in_order
bad, light_bad = [], []
for f in list_cases:
    for limit, offset in ((40, 0), (40, 40), (7, 3), (200, 0)):
        C._walk_in_order = lambda *a, **k: True
        walked = [c["id"] for c in C.danh_sach(limit=limit, offset=offset, **f)]
        C._walk_in_order = lambda *a, **k: False
        sorted_ = [c["id"] for c in C.danh_sach(limit=limit, offset=offset, **f)]
        C._walk_in_order = real_choice
        picked = [c["id"] for c in C.danh_sach(limit=limit, offset=offset, **f)]
        if not (walked == sorted_ == picked):
            bad.append((f, limit, offset))
    if "account_id" in f or "mode" in f:           # the state read takes no single account and no mode
        continue
    C._walk_in_order = lambda *a, **k: True
    a = [c["id"] for c in C.state_rows(**f)]
    C._walk_in_order = lambda *a, **k: False
    b = [c["id"] for c in C.state_rows(**f)]
    C._walk_in_order = real_choice
    if a != b:
        light_bad.append(f)
check("a page of the list holds the same conversations in the same order, read off the index or sorted", not bad, bad[:3])
check("so do the rows the 'who handles it' state reads", not light_bad, light_bad[:3])
top = C.danh_sach(limit=60, hidden="exclude")
order = [(-int(c["pinned"]), -(c["last_message_at"] or c["updated_at"]), -c["id"]) for c in top]
check("pinned conversations first, then the newest message, a chat without one by its last change", order == sorted(order))
picked_ids = [c["id"] for c in C.danh_sach(limit=5, ids=[top[3]["id"], top[40]["id"], top[9]["id"]])]
check("asking for given ids returns them in the list's order", picked_ids == [top[3]["id"], top[9]["id"], top[40]["id"]])


def plan_of(**f):
    seen = []
    db.set_trace_callback(lambda q: seen.append(q))
    try:
        C.danh_sach(**f)
    finally:
        db.set_trace_callback(None)
    q = [x for x in seen if "FROM conversations c" in x and "LIMIT" in x][-1]
    return " | ".join(str(r[-1]) for r in db.execute("EXPLAIN QUERY PLAN " + q).fetchall())


p_all, p_search = plan_of(limit=40, hidden="exclude"), plan_of(limit=40, q="Khach 12")
check("the plain inbox page walks the order index and sorts nothing",
      "ix_conv_order" in p_all and "TEMP B-TREE" not in p_all, p_all)
check("a search does not walk the whole order index for a handful of matches", "ix_conv_order" not in p_search, p_search)
few = db.execute("SELECT channel_account_id FROM inbox_counts GROUP BY 1 ORDER BY SUM(n) LIMIT 1").fetchone()[0]
p_few = plan_of(limit=40, account_id=few)
check("an account with a handful of chats is found by its own index, not by walking the inbox",
      "ix_conv_order" not in p_few, (few, p_few))
check("...and the index kept for an account's newest message stays out of the lists (it is partial for that reason)",
      "ix_conv_acc_last" not in p_few + p_all + p_search, p_few)
seen_sql = []
db.set_trace_callback(seen_sql.append)
C.tai_khoan()
db.set_trace_callback(None)
p_acc = " | ".join(str(r[-1]) for r in db.execute("EXPLAIN QUERY PLAN " + seen_sql[-1]).fetchall())
check("the accounts read their counts by key and their newest message off that index, no scan of the conversations",
      "ix_conv_acc_last" in p_acc and "SCAN c" not in p_acc and "SCAN k" not in p_acc, p_acc)

# ── an old store, a store that drifted, a healthy store ──
check("a healthy store is left alone on the next start", C._count_schema(db) is False)
for name in C._count_triggers():
    db.execute(f"DROP TRIGGER {name}")
db.execute("DROP TABLE inbox_counts")
add_conversations(db, 50)
check("a store from before the update gets the table on its first start", C._count_schema(db) is True
      and kept_counts(db) == fresh_counts(db))
for name in C._count_triggers():
    db.execute(f"DROP TRIGGER {name}")
add_conversations(db, 20)                       # written while the triggers were away
db.execute("UPDATE conversations SET hidden=1-hidden WHERE id % 97 = 0")
for sql in C._count_triggers().values():
    db.execute(sql)
db.commit()
check("rows written while the triggers were away leave the table wrong...", kept_counts(db) != fresh_counts(db))
check("...and the next start counts again", C._count_schema(db) is True and kept_counts(db) == fresh_counts(db))
db.execute("DROP TRIGGER inbox_counts_upd")
check("a missing trigger is put back", C._count_schema(db) is True and db.execute(
    "SELECT COUNT(*) FROM sqlite_master WHERE type='trigger' AND name LIKE 'inbox!_counts!_%' ESCAPE '!'").fetchone()[0] == 3)
db.commit()
C.close()
db = C._conn()
check("closing and opening the store keeps it right", kept_counts(db) == fresh_counts(db))
counts_match("after a restart")


# ── the work of a page load, small inbox against a large one ──
def steps(fn):
    """SQLite virtual-machine steps `fn` costs, in units of 100 (the progress handler's grain)."""
    n = [0]

    def tick():
        n[0] += 1
        return 0
    db.set_progress_handler(tick, 100)
    try:
        fn()
    finally:
        db.set_progress_handler(None, 0)
    return n[0]


def page_load():
    C.dem_bo_loc(groups_called(10))
    C.tai_khoan()
    C.danh_sach(limit=40, hidden="exclude")
    C.danh_sach(limit=40, bot_id="bot-a", hidden="exclude")
    C.count_list(account_id="zalo:z1", hidden="exclude")
    C.list_tags()


small_n = db.execute("SELECT COUNT(*) FROM conversations").fetchone()[0]
small = steps(page_load)
add_conversations(db, small_n * 10, orphans=False)
large_n = db.execute("SELECT COUNT(*) FROM conversations").fetchone()[0]
large = steps(page_load)
check(f"the counts and one page of the list cost about the same with {small_n:,} and {large_n:,} conversations",
      large < small * 2 + 300, (small, large))
check("...and the table is still right after the bulk insert", kept_counts(db) == fresh_counts(db))
counts_match("large store")

print()
if fails:
    print(f"FAILED ({len(fails)}): " + "; ".join(fails))
    sys.exit(1)
print("OK - inbox_scale")
