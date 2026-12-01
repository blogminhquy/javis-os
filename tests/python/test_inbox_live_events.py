"""Live inbox: the open inbox reloads when a chat changes, not every 5 seconds (owner, 2026-11-30).

    python tests/run.py inbox_live_events

No network. The conversation store keeps a change log written by SQLite triggers (`conversations.changes_since`),
`server/inbox_live.py` pushes it to the dashboard as `conversations_changed`, and the Conversations page reloads on
that event plus a slow safety refresh. Checked here:
1. every registered channel: a customer message lands in the log under its own chat, through the store and through
   the bot's own write path (customer message, bot answer),
2. a message read again by a channel poll (same id) and an `updated_at`-only write change nothing,
3. every owner action on a chat is logged (read, unread, hide, pin, tag, rename, customer name, mode, draft, note,
   delete), a no-op is not,
4. changes every chat shows (tag list, account renamed, "no bot needed") ask for a full reload,
5. the bot's reply decisions, kept in another store, reach the log through the hook `inbox_live` installs,
6. reading the inbox (list, chat, messages) writes nothing to the log, so a reload can never trigger another,
7. the log holds one row per chat at most and `changes_since` says "reload all" when it cannot list,
8. `inbox_live.step` publishes only when a page is connected and something changed; main.py starts the loop,
9. the dashboard routes the event, resyncs after a reconnect, and the inbox waits for events while the socket is up.
"""
from _paths import ROOT, SERVER, DASHBOARD  # noqa: F401
import asyncio
import os
import tempfile

STATE = tempfile.mkdtemp(prefix="javis-inbox-live-")
os.environ["JAVIS_STATE_DIR"] = STATE

import main  # noqa: E402
import channels  # noqa: E402
import conversations  # noqa: E402
import chatbot_runtime  # noqa: E402
import chatbot_reply_policy_store as rps  # noqa: E402
import inbox_live  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra)[:300] + "]") if extra and not cond else ""))
    if not cond:
        fails.append(name)


def changed(fn):
    """Run `fn`, return (its result, what the log says changed during it)."""
    before = conversations.change_rev()
    out = fn()
    return out, conversations.changes_since(before)


def logged(d, cid):
    return int(cid) in d["ids"] and not d["all"]


# ---------------------------------------------------------------- 1. every channel
ids = channels.ids()
check("1. the channel registry is not empty", len(ids) >= 5, ids)
conv_of = {}
for ch in ids:
    r, d = changed(lambda: conversations.ghi_su_kien({
        "channel": ch, "account_id": f"acc-{ch}", "external_chat_id": f"chat-{ch}", "sender_type": "customer",
        "sender_id": f"u-{ch}", "sender_name": "Khach", "text": f"hello {ch}", "external_message_id": f"m1-{ch}"}))
    ok = bool((r or {}).get("ok"))
    check(f"1. {ch}: a customer message is stored", ok, r)
    if not ok:
        continue
    cid = int(r["conversation_id"])
    conv_of[ch] = cid
    check(f"1. {ch}: ...and logged under its own chat", logged(d, cid) and d["ids"] == [cid], d)

    # The bot path (chatbot_runtime) every bot channel adapter writes through.
    cfg = {"id": f"bot-{ch}", "channel": ch, "name": "Bot"}
    meta = {"chat_id": f"botchat-{ch}", "_kenh": ch, "account_id": f"botacc-{ch}", "user_id": f"bu-{ch}",
            "user_name": "Khach", "message_id": f"bm1-{ch}"}
    _, d1 = changed(lambda: chatbot_runtime.record_customer_message(cfg, meta, f"hi bot {ch}"))
    bcid = conversations.conversation_id_of(ch, f"botacc-{ch}", f"botchat-{ch}")
    check(f"1. {ch}: a customer message through the bot path is logged", bcid > 0 and logged(d1, bcid), (bcid, d1))
    _, d2 = changed(lambda: chatbot_runtime.record_bot_message(cfg, meta, f"answer {ch}"))
    check(f"1. {ch}: the bot's answer is logged", logged(d2, bcid), d2)
    # A staff message typed in the channel's own app goes through the same `ghi_su_kien(_bot_event(...))` call.

check("1. every channel was checked", len(conv_of) == len(ids), sorted(set(ids) - set(conv_of)))

# Personal Zalo writes more than messages: the delivery state of a bot answer, the message id it gets once sent, group
# titles read from the nick, and the history import (old messages, not counted unread).
if "zalo_personal" in conv_of:
    zp = "zalo_personal"
    zcid = conv_of[zp]
    zcfg = {"id": f"bot-{zp}", "channel": zp, "name": "Bot"}
    zmeta = {"chat_id": f"botchat-{zp}", "_kenh": zp, "account_id": f"botacc-{zp}"}
    zbcid = conversations.conversation_id_of(zp, f"botacc-{zp}", f"botchat-{zp}")
    mid = chatbot_runtime.record_bot_message(zcfg, zmeta, "sending...", zalo_sending=True)
    out, d = changed(lambda: conversations.set_zalo_delivery(mid, "accepted"))
    check("1. zalo_personal: the delivery state of an answer is logged", out and logged(d, zbcid), (mid, out, d))
    _, d = changed(lambda: conversations.set_message_id(mid, "zmsg-1"))
    check("1. zalo_personal: the message id it gets once sent is logged", logged(d, zbcid), d)
    grp = conversations.ghi_su_kien({"channel": zp, "account_id": f"acc-{zp}", "external_chat_id": "grp-1",
                                     "chat_type": "group", "sender_type": "customer", "sender_id": "g-u", "text": "hi"})
    gcid = int(grp["conversation_id"])
    out, d = changed(lambda: conversations.sync_group_titles(zp, f"acc-{zp}", {"grp-1": "Nhom ban hang"}))
    check("1. zalo_personal: a group title read from the nick is logged", logged(d, gcid), (out, d))
    _, d = changed(lambda: conversations.ghi_su_kien(
        {"channel": zp, "account_id": f"acc-{zp}", "external_chat_id": f"chat-{zp}", "sender_type": "customer",
         "sender_id": f"u-{zp}", "text": "old one", "external_message_id": "old-1", "created_at": 1000.0},
        dem_chua_doc=False, late=True, seq=1.0))
    check("1. zalo_personal: a message from the history import is logged", logged(d, zcid), d)

ch0 = "telegram" if "telegram" in conv_of else next(iter(conv_of))
cid0 = conv_of[ch0]

# ---------------------------------------------------------------- 2. nothing new, nothing logged
_, d = changed(lambda: conversations.ghi_su_kien({
    "channel": ch0, "account_id": f"acc-{ch0}", "external_chat_id": f"chat-{ch0}", "sender_type": "customer",
    "sender_id": f"u-{ch0}", "sender_name": "Khach", "text": f"hello {ch0}", "external_message_id": f"m1-{ch0}"}))
check("2. the same message read again by a poll logs nothing", not d["ids"] and not d["all"], d)


def _touch_updated_at():
    db = conversations._conn()
    with conversations._lock:
        db.execute("UPDATE conversations SET updated_at=updated_at+1")
        db.execute("UPDATE customers SET updated_at=updated_at+1")
        db.execute("UPDATE channel_accounts SET updated_at=updated_at+1")
        db.commit()


_, d = changed(_touch_updated_at)
check("2. an updated_at-only write logs nothing", not d["ids"] and not d["all"], d)

# ---------------------------------------------------------------- 3. owner actions
tag, why = conversations.create_tag("VIP", "")
tag_id = int((tag or {}).get("id") or 0)
check("3. a tag to work with", tag_id > 0, why)
# A person the inbox only knows by id, to name below (a stored name is never replaced).
anon = conversations.ghi_su_kien({"channel": ch0, "account_id": f"acc-{ch0}", "external_chat_id": "anon-chat",
                                  "sender_type": "customer", "sender_id": "anon-user", "text": "hi"})
anon_cid = int(anon["conversation_id"])
actions = [
    ("read", lambda: conversations.danh_dau_da_doc(cid0)),
    ("unread", lambda: conversations.mark_unread(cid0)),
    ("read again", lambda: conversations.danh_dau_da_doc(cid0)),
    ("hide", lambda: conversations.set_hidden(cid0, True)),
    ("unhide", lambda: conversations.set_hidden(cid0, False)),
    ("pin", lambda: conversations.dat_ghim(cid0, True)),
    ("unpin", lambda: conversations.dat_ghim(cid0, False)),
    ("tag on", lambda: conversations.set_conversation_tag(cid0, tag_id, True)),
    ("tag off", lambda: conversations.set_conversation_tag(cid0, tag_id, False)),
    ("rename", lambda: conversations.rename_conversation(cid0, "Khach quen")),
    ("draft", lambda: conversations.save_draft(cid0, "draft text")),
    ("note", lambda: conversations.set_note(cid0, "a note")),
    ("mode", lambda: conversations.dat_che_do(cid0, "human")),
]
for name, fn in actions:
    out, d = changed(fn)
    check(f"3. owner action '{name}' is logged", logged(d, cid0), (out, d))
out, d = changed(lambda: conversations.set_customer_name(ch0, f"acc-{ch0}", "anon-user", "Anh Ba"))
check("3. a customer named from the channel is logged", out and logged(d, anon_cid), (out, d))
_, d = changed(lambda: conversations.danh_dau_da_doc(cid0))
_, d = changed(lambda: conversations.danh_dau_da_doc(cid0))
check("3. marking an already read chat read logs nothing", not d["ids"] and not d["all"], d)

# ---------------------------------------------------------------- 4. changes every chat shows
for name, fn in [("tag created", lambda: conversations.create_tag("Moi", "")),
                 ("tag renamed", lambda: conversations.update_tag(tag_id, name="VIP 2")),
                 ("no bot needed", lambda: conversations.set_no_bot(f"{ch0}:acc-{ch0}", True))]:
    _, d = changed(fn)
    check(f"4. '{name}' asks for a full reload", d["all"], d)


def _rename_account():
    with conversations._lock:
        db = conversations._conn()
        db.execute("UPDATE channel_accounts SET display_name='Renamed shop' WHERE id=(SELECT MIN(id) FROM channel_accounts)")
        db.commit()


_, d = changed(_rename_account)
check("4. an account renamed asks for a full reload", d["all"], d)
_, d = changed(lambda: conversations.delete_tag(tag_id))
check("4. a tag deleted asks for a full reload", d["all"], d)

# ---------------------------------------------------------------- 5. reply decisions (another store)
inbox_live.install_hooks()
check("5. inbox_live installs the reply decision hook", rps.on_change is inbox_live._nudge_chat)
bch = ch0
bcid = conversations.conversation_id_of(bch, f"botacc-{bch}", f"botchat-{bch}")
_, d = changed(lambda: rps.log_decision({"bot_id": f"bot-{bch}", "chat_id": f"botchat-{bch}", "text": "hi",
                                         "verdict": "silent", "reason": "test"}))
check("5. a reply decision logs the bot's chat", logged(d, bcid), (bcid, d))
_, d = changed(lambda: rps.log_decision({"bot_id": "no-such-bot", "chat_id": "nowhere", "verdict": "silent"}))
check("5. a decision for an unknown chat logs nothing", not d["ids"] and not d["all"], d)
_, d = changed(lambda: conversations.touch(cid0))
check("5. touch() logs one chat", d["ids"] == [cid0], d)

# ---------------------------------------------------------------- 6. reading never writes
c = TestClient(main.app, base_url="http://127.0.0.1:8080")
before = conversations.change_rev()
codes = [c.get("/conversations", params={"limit": 40}).status_code,
         c.get("/conversations", params={"limit": 40, "channels": 0}).status_code,
         c.get(f"/conversations/{cid0}").status_code,
         c.get(f"/conversations/{cid0}/messages", params={"limit": 40}).status_code,
         c.get(f"/conversations/{bcid}/messages", params={"limit": 30}).status_code]
check("6. the inbox reads answered", all(x == 200 for x in codes), codes)
check("6. ...and wrote nothing to the log (no reload loop)", conversations.change_rev() == before,
      conversations.changes_since(before))

# ---------------------------------------------------------------- 7. the log stays small, overflow means "all"
with conversations._lock:
    rows = conversations._conn().execute("SELECT COUNT(*), COUNT(DISTINCT conversation_id) FROM inbox_changes").fetchone()
check("7. one log row per chat at most", rows[0] == rows[1], tuple(rows))
start = conversations.change_rev()
for ch in list(conv_of)[:3]:
    conversations.touch(conv_of[ch])
d = conversations.changes_since(start, limit=2)
check("7. more changed chats than the limit asks for a full reload", d["all"] and not d["ids"], d)
d = conversations.changes_since(conversations.change_rev() + 50)
check("7. a mark ahead of the log (store replaced) asks for a full reload", d["all"], d)
d = conversations.changes_since(conversations.change_rev())
check("7. nothing after the newest mark", not d["ids"] and not d["all"], d)


def _ignore_insert():
    with conversations._lock:
        db = conversations._conn()
        db.execute("INSERT OR IGNORE INTO conversation_tags(conversation_id, tag_id) VALUES(?, ?)",
                   (cid0, int(conversations.create_tag("Khac", "")[0]["id"])))
        db.commit()


_, d = changed(_ignore_insert)
check("7. a write under INSERT OR IGNORE is still logged", cid0 in d["ids"] or d["all"], d)

# ---------------------------------------------------------------- 8. the push loop
sent = []


async def _pub(ev):
    sent.append(ev)


async def _steps():
    mark = conversations.change_rev()
    conversations.touch(cid0)
    m1 = await inbox_live.step(mark, _pub, lambda: False)
    n_off = len(sent)
    conversations.touch(cid0)
    m2 = await inbox_live.step(m1, _pub, lambda: True)
    n_on = len(sent)
    m3 = await inbox_live.step(m2, _pub, lambda: True)
    return m1, m2, m3, n_off, n_on, len(sent)


m1, m2, m3, n_off, n_on, n_idle = asyncio.run(_steps())
check("8. with no page connected nothing is sent, the mark moves on", n_off == 0 and m1 == m2 - 1, (m1, m2, n_off))
check("8. with a page connected the change is sent", n_on == 1 and sent[0]["type"] == "conversations_changed"
      and sent[0]["ids"] == [cid0] and sent[0]["all"] is False, sent)
check("8. a quiet tick sends nothing", n_idle == 1 and m3 == m2, (m3, m2, sent))
main_src = (SERVER / "main.py").read_text(encoding="utf-8")
check("8. main.py starts the loop at start-up", "inbox_live.run(_CHAT_RUNTIME.publish, ui_bridge.has_clients)" in main_src)

# ---------------------------------------------------------------- 9. the dashboard
app = (DASHBOARD / "app.js").read_text(encoding="utf-8")
conv = (DASHBOARD / "conversations.js").read_text(encoding="utf-8")
check("9. app.js routes the server event to the page",
      'data.type === "conversations_changed"' in app and '"javis:conversations-changed", { detail: data }' in app)
check("9. app.js asks for a full reload after a reconnect",
      '"javis:conversations-changed", { detail: { ids: [], all: true } }' in app)
check("9. app.js tells pages whether the socket is up", "window.JavisWsOpen = function" in app)
check("9. the inbox listens for the event", 'addEventListener("javis:conversations-changed", onConversationsChanged)' in conv)
check("9. the inbox catches up when the tab comes back", 'addEventListener("visibilitychange"' in conv)
check("9. with the socket up the beat only runs the 60s safety refresh",
      "SAFETY_MS = 60000" in conv and "(socketUp() ? SAFETY_MS : NHIP)" in conv)
beat = conv[conv.index("function nhip()"):conv.index("// ---------------------------------------------------------------- live inbox")]
check("9. the beat no longer reloads the list and the chat on every tick",
      "tai(true);" not in beat and "taiTin(true);" not in beat, beat[:400])

print()
print("FAILED: " + ", ".join(fails) if fails else "all ok")
raise SystemExit(1 if fails else 0)
