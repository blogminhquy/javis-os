"""An invite or reset link sent straight to the account's own linked chat, and a notice in one account's bell (C11,
2026-12-20, invite_delivery.py, ctx.create_invite(deliver="linked_chat"), ctx.linked_chats, ctx.notify_account).

    python tests/run.py deliver_invite      (no network)

Contract:
1. Delivered: the full link (the core's public address + /invite#<token>) goes to the account's own linked chat only,
   through the owner's bot for that channel, in plain text with no link preview; the answer is {"delivered", "expires",
   "reset"} with no link in it, and the link sent works.
2. No linked chat: {"delivered": "", "reason": "no_linked_chat"}; no token kept, a reset's password kept.
3. Only chats that still speak for the account: a channel the provider no longer allows, a bot switched off, a chat
   the owner put on its own list (the owner's list wins), another account's chat: never used.
4. Send failure: {"delivered": "", "reason": "send_failed"}, no token kept, the password of a reset kept, the earlier
   link still working. No public address: "no_public_address", nothing made. An account locked while sending gets no
   link kept.
5. The token never lands in a file of the state dir (security log, invites store, bell, links) nor on stderr.
6. linked_chats: [{"channel", "label"}], one row per channel, best first, no chat id or name.
7. notify_account: the bell of that account only; the owner, an unknown account, another level, an empty text are
   refused.
8. Only a bundled plugin or one of an installed pack may call the three; `deliver` takes only None or "linked_chat".
9. The real sender: Telegram gets plain text with the preview off, Zalo its sendMessage; neither error carries the
   bot token.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import contextlib
import io
import json
import os
import re
import tempfile
from pathlib import Path

_STATE = Path(tempfile.mkdtemp(prefix="javis-deliver-invite-"))
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"
os.environ.pop("DOMAIN_NAME", None)

import access               # noqa: E402
import accounts             # noqa: E402
import channel_links        # noqa: E402
import config as c          # noqa: E402
import inbox                # noqa: E402
import invite_delivery      # noqa: E402
import invites              # noqa: E402
import plugins_host         # noqa: E402
from routes import domain   # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:400]}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau123")))}
cfg["telegram"] = {"enabled": True, "token": "111:TGSECRET", "chat_id": "900"}
cfg["zalo_bot"] = {"enabled": True, "token": "ZLSECRET", "chat_id": "zowner"}
cfg["domain"] = {"custom": "javis.example.com"}
c.write_settings(cfg)
domain._AUTO.clear()

ALLOWED = {"lan": {"telegram", "zalo"}, "hoa": {"zalo"}, "minh": {"telegram", "zalo"}, "tam": {"telegram"},
           "vy": {"telegram"}}


def provider(q):
    if q.get("kind") == "channel":
        return q.get("channel") in ALLOWED.get(q.get("user_id"), set())
    return True


access.set_provider(provider, "test")
accounts.create("lan", "Lan")
accounts.create("hoa", "Hoa", password="dacomatkhau1")
accounts.create("minh", "Minh", password="dacomatkhau1")
accounts.create("tam", "Tam")
accounts.create("vy", "Vy")


def link(uid, channel, chat):
    code = channel_links.issue_code(uid, channel)["code"]
    assert channel_links.redeem(channel, chat, code, name="Tên " + uid) == uid


link("lan", "telegram", "700")
link("lan", "zalo", "zlan")
link("hoa", "telegram", "701")      # Telegram not allowed for hoa
link("hoa", "zalo", "zhoa")
link("tam", "telegram", "702")
link("vy", "telegram", "703")

SENT = []        # (channel, chat_id, text)
FAIL_ON = set()  # channels whose send fails
TOKENS = []


def fake_send(channel, chat_id, text):
    SENT.append((channel, chat_id, text))
    m = re.search(r"/invite#([A-Za-z0-9_-]{43})", text)
    if m:
        TOKENS.append(m.group(1))
    if channel in FAIL_ON:
        return False, "HTTP 403"
    return True, ""


_REAL_SEND = invite_delivery._send
invite_delivery._send = fake_send
pack = plugins_host.PluginContext("javis.business", "pack", plugins_host.STATE_DIR, None)
err = io.StringIO()


def rows_of(uid):
    if not invites.path().exists():
        return []
    return [r for r in json.loads(invites.path().read_text(encoding="utf-8"))["invites"] if r["user_id"] == uid]


# 1. delivered
with contextlib.redirect_stderr(err):
    got = pack.create_invite("lan", deliver="linked_chat")
check("1. delivered to Telegram first", got.get("delivered") == "telegram", got)
check("1. the answer carries no link", "url_path" not in got and "#" not in json.dumps(got)
      and set(got) == {"delivered", "expires", "reset"}, got)
check("1. sent once, to lan's own Telegram chat only", [(s[0], s[1]) for s in SENT] == [("telegram", "700")], SENT)
text = SENT[0][2]
check("1. the full link on the public address", f"https://javis.example.com/invite#{TOKENS[0]}" in text, text)
check("1. a translated message around it", len(text.split("\n")) >= 3 and "7" in text, text)
check("1. one live link kept for lan", len(rows_of("lan")) == 1 and invites.pending("lan")["reset"] is False)
check("1. the link sent works", invites.redeem(TOKENS[0], "minh-rieng-123") == "lan"
      and accounts.sign_in("lan", "minh-rieng-123"))

# reset of an account with a password, delivered to Zalo (Telegram not allowed for hoa)
SENT.clear()
with contextlib.redirect_stderr(err):
    got = pack.create_invite("hoa", reset=True, deliver="linked_chat")
check("3. a channel not allowed is skipped: Zalo", got.get("delivered") == "zalo" and got.get("reset") is True
      and [(s[0], s[1]) for s in SENT] == [("zalo", "zhoa")], (got, SENT))
check("1. reset: the password ends once sent", not accounts.get("hoa")["has_password"]
      and accounts.sign_in("hoa", "dacomatkhau1") == "")

# 2. no linked chat
SENT.clear()
with contextlib.redirect_stderr(err):
    got = pack.create_invite("minh", reset=True, deliver="linked_chat")
check("2. no linked chat: not delivered", got == {"delivered": "", "reason": "no_linked_chat"}, got)
check("2. nothing sent, no token kept, password kept", not SENT and not rows_of("minh")
      and accounts.get("minh")["has_password"] and accounts.sign_in("minh", "dacomatkhau1"))
check("6. linked_chats is empty for minh", pack.linked_chats("minh") == [])

# 3. owner's list wins, bot off, channel withdrawn
cfg = c.read_settings()
cfg["telegram"]["chat_id"] = "900,702"
c.write_settings(cfg)
with contextlib.redirect_stderr(err):
    got = pack.create_invite("tam", deliver="linked_chat")
check("3. a chat on the owner's list is the owner's: not used", got.get("reason") == "no_linked_chat" and not SENT,
      (got, SENT))
cfg["telegram"]["chat_id"] = "900"
cfg["telegram"]["enabled"] = False
c.write_settings(cfg)
check("3. a bot switched off is not offered", pack.linked_chats("lan") == [{"channel": "zalo", "label": "Zalo"}],
      pack.linked_chats("lan"))
cfg["telegram"]["enabled"] = True
c.write_settings(cfg)
ALLOWED["tam"] = set()
with contextlib.redirect_stderr(err):
    got = pack.create_invite("tam", deliver="linked_chat")
check("3. a channel withdrawn: not used", got.get("reason") == "no_linked_chat" and not SENT, (got, SENT))
ALLOWED["tam"] = {"telegram"}

# 6. linked_chats
lc = pack.linked_chats("lan")
check("6. one row per channel, best first, channel and label only",
      lc == [{"channel": "telegram", "label": "Telegram"}, {"channel": "zalo", "label": "Zalo"}], lc)
check("6. no chat id or name", "700" not in json.dumps(lc) and "zlan" not in json.dumps(lc)
      and "Tên" not in json.dumps(lc))
check("6. only its own chats", pack.linked_chats("vy") == [{"channel": "telegram", "label": "Telegram"}])

# 4. send failure, earlier link kept
earlier = invites.create("tam")
earlier_token = earlier["url_path"].partition("#")[2]
SENT.clear()
FAIL_ON.add("telegram")
with contextlib.redirect_stderr(err):
    got = pack.create_invite("tam", deliver="linked_chat")
FAIL_ON.clear()
check("4. send failed: not delivered", got == {"delivered": "", "reason": "send_failed"}, got)
check("4. the link it tried is not kept; the earlier one is", len(rows_of("tam")) == 1
      and rows_of("tam")[0]["hash"] == invites._hash(earlier_token), rows_of("tam"))
failed_token = TOKENS[-1]
try:
    invites.redeem(failed_token, "mat-khau-moi-1")
    check("4. the link that was not delivered does not work", False)
except invites.InviteError as e:
    check("4. the link that was not delivered does not work", e.code == "invalid")

accounts.set_password("vy", "dacomatkhau1")
SENT.clear()
FAIL_ON.add("telegram")
with contextlib.redirect_stderr(err):
    got = pack.create_invite("vy", reset=True, deliver="linked_chat")
FAIL_ON.clear()
check("4. a reset not delivered keeps the password and sessions", got.get("reason") == "send_failed"
      and accounts.sign_in("vy", "dacomatkhau1") and not rows_of("vy"), got)

cfg = c.read_settings()
cfg["domain"] = {}
c.write_settings(cfg)
SENT.clear()
with contextlib.redirect_stderr(err):
    got = pack.create_invite("vy", reset=True, deliver="linked_chat")
check("4. no public address: nothing made or sent", got == {"delivered": "", "reason": "no_public_address"}
      and not SENT and not rows_of("vy") and accounts.sign_in("vy", "dacomatkhau1"), got)
cfg["domain"] = {"custom": "javis.example.com"}
c.write_settings(cfg)


def lock_while_sending(channel, chat_id, text):
    fake_send(channel, chat_id, text)
    accounts.set_status("vy", accounts.LOCKED)
    return True, ""


invite_delivery._send = lock_while_sending
try:
    with contextlib.redirect_stderr(err):
        pack.create_invite("vy", reset=True, deliver="linked_chat")
    check("4. locked while sending: refused", False)
except invites.InviteError as e:
    check("4. locked while sending: refused, nothing kept", e.code == "locked" and not rows_of("vy"), e.code)
invite_delivery._send = fake_send
accounts.set_status("vy", accounts.ACTIVE)


def remake_while_sending(channel, chat_id, text):
    fake_send(channel, chat_id, text)
    accounts.remove("vy")
    accounts.create("vy", "Vy moi")
    return True, ""


accounts.set_status("vy", accounts.ACTIVE)
accounts.set_password("vy", "dacomatkhau1")
invite_delivery._send = remake_while_sending
try:
    with contextlib.redirect_stderr(err):
        pack.create_invite("vy", reset=True, deliver="linked_chat")
    check("4. removed and made again while sending: refused", False)
except invites.InviteError as e:
    check("4. removed and made again while sending: refused, the new account has no link",
          e.code == "unknown" and not rows_of("vy") and invites.pending("vy") is None, e.code)
invite_delivery._send = fake_send
try:
    invites.redeem(TOKENS[-1], "mat-khau-moi-1")
    check("4. the link sent to the old person does not open the new account", False)
except invites.InviteError as e:
    check("4. the link sent to the old person does not open the new account", e.code == "invalid")
link("vy", "telegram", "703")
accounts.set_password("vy", "dacomatkhau1")

# 6. a malformed linked_at in the store never breaks the list
_raw = json.loads(channel_links.path().read_text(encoding="utf-8"))
for _k, _v in _raw["links"].items():
    if _v.get("user_id") == "lan":
        _v["linked_at"] = "not a number" if _v["channel"] == "telegram" else {"x": 1}
channel_links.path().write_text(json.dumps(_raw), encoding="utf-8")
check("6. a malformed linked_at is tolerated", [r["channel"] for r in pack.linked_chats("lan")] == ["telegram", "zalo"],
      pack.linked_chats("lan"))

# 10. send_text: one message as the channel counts it, the note in the recipient's language
import user_prefs  # noqa: E402
user_prefs.update("lan", {"ui_lang": "en"})
SENT.clear()
ok, _e = invite_delivery.send_text("telegram", "700", "a" + "\U0001F600" * 3000, "lan")
body = SENT[-1][2] if SENT else ""
units = len(body.encode("utf-16-le")) // 2
check("10. Telegram: cut to 3900 UTF-16 units", ok and units <= invite_delivery.REPORT_MAX["telegram"] and units > 3800,
      units)
check("10. ... never through an emoji", body.encode("utf-16-le").decode("utf-16-le") == body
      and all(ord(ch) < 0xD800 or ord(ch) > 0xDFFF for ch in body))
check("10. ... and a lone surrogate from model output is counted, not raised on",
      invite_delivery._units("a\ud83d", "telegram") == 2)
check("10. the note is in the recipient's language", body.endswith("(more, read the full text in the Javis bell)"),
      body[-60:])
user_prefs.update("lan", {"ui_lang": "vi"})
SENT.clear()
invite_delivery.send_text("zalo", "zlan", "b" * 5000, "lan")
check("10. Zalo: cut to 1900 characters, note in Vietnamese", SENT and len(SENT[-1][2]) <= 1900
      and SENT[-1][2].endswith("(còn nữa, xem đầy đủ trong chuông của Javis)"), SENT[-1][2][-60:] if SENT else "")
SENT.clear()
invite_delivery.send_text("telegram", "700", "ngắn thôi", "lan")
check("10. a short text goes as it is", SENT and SENT[-1][2] == "ngắn thôi", SENT)

try:
    pack.create_invite("vy", deliver="linked_chat")
    check("1. account errors still raise (has_password)", False)
except invites.InviteError as e:
    check("1. account errors still raise (has_password)", e.code == "has_password")

# 7. notify_account
item = pack.notify_account("lan", "Tiêu đề", "Nội dung cho Lan", level="important")
mine = inbox.danh_sach(user="lan")
owners = inbox.danh_sach(user="owner")
check("7. the notice is in lan's bell", any(x["id"] == item["id"] for x in mine) and item.get("user_id") == "lan"
      and item.get("level") == "important" and item.get("title") == "Tiêu đề", item)
check("7. not in the owner's nor another account's", not any(x["id"] == item["id"] for x in owners)
      and not any(x["id"] == item["id"] for x in inbox.danh_sach(user="tam")))
for args, why in ((("owner", "t", "x"), "the owner"), (("nobody", "t", "x"), "unknown"), (("", "t", "x"), "empty id"),
                  (("lan", "t", "  "), "empty text")):
    try:
        pack.notify_account(*args)
        check(f"7. refused: {why}", False)
    except ValueError:
        check(f"7. refused: {why}", True)
try:
    pack.notify_account("lan", "t", "x", level="loud")
    check("7. refused: another level", False)
except ValueError:
    check("7. refused: another level", True)

# 8. who may call
for source in ("user", "vault"):
    ctx = plugins_host.PluginContext("x", source, plugins_host.STATE_DIR, None)
    for name, call in (("create_invite", lambda: ctx.create_invite("tam", deliver="linked_chat")),
                       ("linked_chats", lambda: ctx.linked_chats("lan")),
                       ("notify_account", lambda: ctx.notify_account("lan", "t", "x"))):
        try:
            call()
            check(f"8. a {source} plugin may not call {name}", False)
        except PermissionError:
            check(f"8. a {source} plugin may not call {name}", True)
bundled = plugins_host.PluginContext("core-team", "bundled", plugins_host.STATE_DIR, None)
check("8. a bundled plugin may", bundled.linked_chats("lan")[0]["channel"] == "telegram")
try:
    pack.create_invite("tam", deliver="email")
    check("8. deliver takes only linked_chat", False)
except ValueError:
    check("8. deliver takes only linked_chat", True)

# 5. the token is never kept or logged
blob = ""
for p in _STATE.rglob("*"):
    if p.is_file():
        try:
            blob += p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            pass
leaked = [t for t in TOKENS if t in blob or t in err.getvalue()]
check("5. tokens were seen", len(TOKENS) >= 5, len(TOKENS))
check("5. no token in any file of the state dir nor on stderr", not leaked, leaked)
import security_log  # noqa: E402
_log_path = security_log.state_dir() / security_log.LOG_NAME
_rows = [json.loads(x) for x in _log_path.read_text(encoding="utf-8").splitlines() if x.strip()]
_delivered = [r for r in _rows if r.get("event") in ("invite_delivered", "invite_not_delivered")]
check("5. delivery is logged by channel, without chat ids", _delivered and not any(
    cid in str(r.get("detail")) for r in _delivered for cid in ("700", "zlan", "zhoa", "702", "703")), _delivered)


# 9. the real sender
class FakeResponse:
    def __init__(self, ok):
        self.status_code = 200 if ok else 403
        self.content = b"x"
        self._ok = ok

    def json(self):
        return {"ok": self._ok}


CALLS = []


class FakeClient:
    def __init__(self, *a, **k):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def post(self, url, json=None):
        CALLS.append((url, json))
        if "boom" in str(json.get("text")):
            raise RuntimeError(f"connection to {url} failed")
        return FakeResponse(json.get("chat_id") != "bad")


import httpx  # noqa: E402
_real_client = httpx.Client
httpx.Client = FakeClient
invite_delivery._send = _REAL_SEND
try:
    ok, e1 = invite_delivery._send("telegram", "700", "hello")
    url, body = CALLS[-1]
    check("9. Telegram: plain text, no parse mode, preview off", ok and "api.telegram.org" in url
          and "parse_mode" not in body and body["link_preview_options"] == {"is_disabled": True}
          and body["chat_id"] == "700", body)
    ok, e2 = invite_delivery._send("zalo", "zlan", "hello")
    check("9. Zalo: its sendMessage", ok and "bot-api.zaloplatforms.com" in CALLS[-1][0]
          and CALLS[-1][1] == {"chat_id": "zlan", "text": "hello"}, CALLS[-1])
    ok3, e3 = invite_delivery._send("telegram", "bad", "hello")
    ok4, e4 = invite_delivery._send("telegram", "700", "boom")
    check("9. failures say so without the bot token", not ok3 and not ok4 and "TGSECRET" not in e3 + e4
          and e4 == "RuntimeError", (e3, e4))
finally:
    httpx.Client = _real_client

print("ALL OK" if not _fails else f"{len(_fails)} FAILED: {_fails}")
raise SystemExit(1 if _fails else 0)
