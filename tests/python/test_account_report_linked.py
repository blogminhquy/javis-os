"""An account's background report reaches its own linked Telegram or Zalo chat (C11 fix of C7, 2026-12-20).

    python tests/run.py account_report_linked      (no network)

C7 routed a report of an account's work to its own linked chat (`_account_report_route` -> `external`), but the
owner's senders (`_gui_qua_kenh`, `_zalo_send_to`) only reach the owner's allow-listed chats, and a linked chat is
never on that list. Every such report was refused and stayed in the bell. Now it leaves through
`main._account_chat_send` (invite_delivery.send_text).

Contract (the real sender, httpx faked):
1. The account's linked Telegram and Zalo chats get the report, as plain text, the short form (`ngan`) when there is
   one; the bell keeps the full text. The HTTP call runs off the event loop.
2. Asked again at send time: a chat no longer linked to that account, another account's chat, a channel withdrawn,
   a bot switched off: nothing is sent, the report stays in the account's bell.
3. A failed send keeps the bell copy and logs neither the chat id nor the text.
4. A long report is cut to one message with a pointer to the bell.
5. The owner's reports keep their path (`_gui_qua_kenh` to the owner's allow-listed chat), and an id off the owner's
   list is still not reached for the owner.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import contextlib
import io
import os
import tempfile
import threading
from pathlib import Path

_STATE = Path(tempfile.mkdtemp(prefix="javis-account-report-linked-"))
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"

import httpx                # noqa: E402
import access               # noqa: E402
import accounts             # noqa: E402
import channel_links        # noqa: E402
import config as c          # noqa: E402
import inbox                # noqa: E402
import main                 # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:400]}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau-chu-1")))}
cfg["telegram"] = {"enabled": True, "token": "111:TGSECRET", "chat_id": "111"}
cfg["zalo_bot"] = {"enabled": True, "token": "ZLSECRET", "chat_id": "zowner"}
c.write_settings(cfg)
accounts.create("lan", "Lan")
accounts.create("minh", "Minh")
ALLOWED = {"lan": {"telegram", "zalo"}, "minh": {"telegram", "zalo"}}
access.set_provider(lambda q: q.get("channel") in ALLOWED.get(q.get("user_id"), set())
                    if q.get("kind") == "channel" else True, "test")


def link(uid, channel, chat):
    code = channel_links.issue_code(uid, channel)["code"]
    assert channel_links.redeem(channel, chat, code, name=uid, private=True) == uid


link("lan", "telegram", "777001")
link("lan", "zalo", "z999")

POSTS = []           # (url, body, thread id)
REFUSE = set()       # chat ids the fake API refuses
MAIN_THREAD = threading.get_ident()


class FakeResponse:
    def __init__(self, ok):
        self.status_code = 200 if ok else 400
        self.content = b"x"
        self._ok = ok

    def json(self):
        return {"ok": self._ok, "description": "refused"}


class FakeClient:
    def __init__(self, *a, **k):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def post(self, url, json=None):
        POSTS.append((url, json, threading.get_ident()))
        return FakeResponse(json.get("chat_id") not in REFUSE)


httpx.Client = FakeClient
OWNER_SENT = []


async def fake_owner_tg(token, chat, text, **k):
    OWNER_SENT.append((chat, text))
    return True, ""


main.telegram_bot.send_message = fake_owner_tg


async def no_push(*a, **k):
    return {}


main.webpush.gui_het = no_push
main._owner_telegram_id = lambda: "111"


async def report(chat, text, **k):
    POSTS.clear()
    OWNER_SENT.clear()
    before = {it["id"] for it in inbox.danh_sach(400, include_hidden=True)}
    k.setdefault("level", "important")
    ok, err = await main._notify_owner(chat, text, **k)
    await asyncio.sleep(0.05)
    new = [it for it in inbox.danh_sach(400, include_hidden=True) if it["id"] not in before]
    return ok, new, list(POSTS), list(OWNER_SENT)


async def run():
    # 1. its own linked chats get it
    ok, new, posts, own = await report("777001", "Full result of Lan's job, long version", user_id="lan",
                                       ngan="Lan's job: done")
    check("1. its linked Telegram chat gets the report", ok and len(posts) == 1
          and posts[0][0] == "https://api.telegram.org/bot111:TGSECRET/sendMessage"
          and posts[0][1]["chat_id"] == "777001" and posts[0][1]["text"] == "Lan's job: done"
          and "parse_mode" not in posts[0][1], posts)
    check("1. ... off the event loop", posts and posts[0][2] != MAIN_THREAD)
    check("1. the bell keeps the full text, for lan", len(new) == 1 and inbox.recipient(new[0]) == "lan"
          and "long version" in new[0]["body"], new)
    check("1. nothing to the owner's Telegram", own == [], own)
    ok, new, posts, own = await report("zalo:z999", "Lan's Zalo job done", user_id="lan")
    check("1. its linked Zalo chat gets the report", ok and len(posts) == 1
          and "bot-api.zaloplatforms.com/botZLSECRET/sendMessage" in posts[0][0]
          and posts[0][1] == {"chat_id": "z999", "text": "Lan's Zalo job done"} and own == [], posts)

    # 2. asked again at send time
    ok, new, posts, own = await report("zalo:z999", "Minh points at Lan's chat", user_id="minh")
    check("2. another account's linked chat gets nothing", posts == [] and own == [] and len(new) == 1
          and inbox.recipient(new[0]) == "minh", (posts, new))
    channel_links.unlink("telegram", "777001", "lan")
    ok, new, posts, own = await report("777001", "After unlinking", user_id="lan")
    check("2. a chat no longer linked gets nothing; the bell keeps it", posts == [] and own == [] and len(new) == 1
          and inbox.recipient(new[0]) == "lan", (posts, own, new))
    sent = await main._account_chat_send("lan", "777001", "direct")
    check("2. the sender itself refuses a chat no longer linked", sent[0] is False and not POSTS and "777001"
          not in sent[1], sent)
    link("lan", "telegram", "777001")
    ALLOWED["lan"] = {"zalo"}
    POSTS.clear()
    sent = await main._account_chat_send("lan", "777001", "direct")
    check("2. a channel withdrawn: not sent", sent[0] is False and not POSTS, sent)
    ALLOWED["lan"] = {"telegram", "zalo"}
    cfg2 = c.read_settings()
    cfg2["zalo_bot"]["enabled"] = False
    c.write_settings(cfg2)
    sent = await main._account_chat_send("lan", "zalo:z999", "direct")
    check("2. a bot switched off: not sent", sent[0] is False and not POSTS, sent)
    cfg2["zalo_bot"]["enabled"] = True
    c.write_settings(cfg2)
    cfg2["telegram"]["chat_id"] = "111,777001"
    c.write_settings(cfg2)
    sent = await main._account_chat_send("lan", "777001", "direct")
    check("2. a chat the owner put on its list is the owner's: not sent as lan", sent[0] is False and not POSTS, sent)
    cfg2["telegram"]["chat_id"] = "111"
    c.write_settings(cfg2)
    sent = await main._account_chat_send("owner", "777001", "direct")
    check("2. never for the owner", sent[0] is False and not POSTS, sent)

    # 3. a failed send
    REFUSE.add("777001")
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        ok, new, posts, own = await report("777001", "SECRET-REPORT-TEXT for Lan", user_id="lan")
    REFUSE.clear()
    check("3. the send was tried and failed; the bell keeps the report", len(posts) == 1 and len(new) == 1
          and inbox.recipient(new[0]) == "lan" and ok, (posts, new, ok))
    check("3. no fallback to the owner's Telegram", own == [], own)
    check("3. neither the chat id nor the text is logged", "777001" not in err.getvalue()
          and "SECRET-REPORT-TEXT" not in err.getvalue() and "TGSECRET" not in err.getvalue(), err.getvalue())

    # 4. a long report
    ok, new, posts, own = await report("zalo:z999", "x" * 5000, user_id="lan")
    body = posts[0][1]["text"] if posts else ""
    check("4. cut to one Zalo message with a pointer to the bell", len(posts) == 1 and len(body) <= 1900
          and body.startswith("x" * 1000) and body.rstrip().endswith(")") and "\n\n..." in body, (len(body), body[-80:]))

    # 5. the owner keeps its path
    ok, new, posts, own = await report("", "Owner engine signed out", kind="system", level="urgent")
    check("5. the owner's report goes to the owner's own Telegram as before", own and own[0][0] == "111"
          and posts == [], (own, posts))
    ok, new, posts, own = await report("777001", "Owner report pointing at a linked chat")
    check("5. an id off the owner's list is still not reached for the owner", own == [] and posts == [], (own, posts))


asyncio.run(run())
access.clear_provider()
print("ALL OK" if not _fails else f"{len(_fails)} FAILED: {_fails}")
raise SystemExit(1 if _fails else 0)
