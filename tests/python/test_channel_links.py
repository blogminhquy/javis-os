"""An account's own chat with the owner's Telegram and Zalo bots (D6, 2026-12-16).

    python tests/run.py channel_links      (no network)

Contract:
1. channel_links: a six-digit code is issued to an account for ONE channel, lives ten minutes and links one private
   chat of that channel. A newer code of the same account and channel replaces the older one. Wrong codes are
   throttled per chat, a group chat is refused, a code is used once. Unlink touches only the account's own chat when
   an account is named; removing the account forgets its links.
2. access.channel_allowed: the owner always; another account only an open one the provider says yes to, asked
   {"need": "member", "kind": "channel", "channel": <name>}. No provider, a locked account, a provider that raises or
   answers something other than True: no.
3. Routes: /me/channel-link gives a code only to an account switched on for that channel while its bot runs; the owner
   has no code (the allow list is the owner's way). /me/channel-links lists and removes only the account's own links;
   /channels/links is the owner's view of all of them. Classes in route_access.json.
4. The owner's bots: a linked chat runs as the account (`_member_channel_answer`), never as the owner, through both
   the Telegram and Zalo answer functions; the owner's list wins over a link; owner commands are refused there,
   /unlink unlinks. A stranger's code links the chat from the pairing path on both bots. The Telegram poll loop lets a
   linked chat's text through, and refuses its files.
5. `_member_channel_answer` asks again at every message: switched off, locked or no socket grant stops the chat;
   otherwise it writes into one chat of the account, reused on the next message.
6. Only the owner sets a customer bot, or one chat's exception, to `full`.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import tempfile
import time
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-channel-links-"))
_STATE = _TMP / "state"
_BRAINS = _TMP / "brains"
for d in (_STATE, _BRAINS / "Work"):
    d.mkdir(parents=True)
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["BRAINS_DIR"] = str(_BRAINS)

import httpx                # noqa: E402

import access               # noqa: E402
import accounts             # noqa: E402
import channel_links as cl  # noqa: E402
import config as c          # noqa: E402
import identity             # noqa: E402
import main                 # noqa: E402
import telegram_bot         # noqa: E402
import zalo_bot             # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:400]}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau-chu-1")))}
cfg.setdefault("model", {})["openrouter_key"] = "or-key"
cfg["telegram"] = {"enabled": True, "token": "tg-token", "chat_id": "111"}
cfg["zalo_bot"] = {"enabled": True, "token": "zl-token", "chat_id": "z-owner"}
c.write_settings(cfg)
accounts.create("lan", "Lan")
accounts.create("minh", "Minh")

ASKED = []
GRANT = {"channels": {("lan", "telegram"), ("lan", "zalo")}, "socket": True}


def provider(q):
    ASKED.append(q)
    k = q.get("kind")
    if k == "channel":
        return (q.get("user_id"), q.get("channel")) in GRANT["channels"]
    if k == "socket":
        return GRANT["socket"]
    if k == "brain":
        return q.get("brain") == "Work"
    return k in ("model", "route")


access.set_provider(provider, "test-channel-links")

# ---- 1. the store ----
code = cl.issue_code("lan", "telegram")["code"]
check("1. a code is six digits", len(code) == 6 and code.isdigit(), code)
check("1. a code asked for Telegram does not link a Zalo chat", cl.redeem("zalo", "z-9", code) is None)
check("1. a group chat is never linked", cl.redeem("telegram", "-100", code, private=False) is None)
check("1. the right chat links", cl.redeem("telegram", "555", " " + code + " ", name="Lan phone") == "lan")
check("1. the link is stored", cl.owner_of("telegram", "555") == "lan")
check("1. a code works once", cl.redeem("telegram", "556", code) is None)
check("1. the store file is private", (os.stat(cl.path()).st_mode & 0o077) == 0, oct(os.stat(cl.path()).st_mode))
old = cl.issue_code("minh", "telegram")["code"]
new = cl.issue_code("minh", "telegram")["code"]
zcode = cl.issue_code("minh", "zalo")["code"]
check("1. a newer code replaces the older one of the same channel",
      cl.redeem("telegram", "777", old) is None and old != new)
check("1. ... and leaves the other channel's code", zcode in cl._codes)
cl._codes[new]["expires"] = time.time() - 1
check("1. an expired code is refused", cl.redeem("telegram", "778", new) is None)
for i in range(cl.TRIES_MAX):
    cl.redeem("telegram", "888", "000000")
good = cl.issue_code("minh", "telegram")["code"]
check("1. too many wrong codes from one chat: even a good code waits", cl.redeem("telegram", "888", good) is None)
check("1. ... other chats are not slowed", cl.redeem("telegram", "889", good) == "minh")
check("1. not a code is not a try", cl.redeem("telegram", "890", "hello") is None and "telegram:890" not in cl._tries)
try:
    cl.issue_code(identity.OWNER_ID, "telegram")
    check("1. the owner gets no code", False)
except cl.LinkError:
    check("1. the owner gets no code", True)
check("1. links() hides the chat's dashboard chat id", all("session_id" not in x for x in cl.links()), cl.links())
check("1. links(user) lists only that account", {x["user_id"] for x in cl.links("lan")} == {"lan"})
check("1. an account cannot unlink another's chat", cl.unlink("telegram", "889", "lan") is False
      and cl.owner_of("telegram", "889") == "minh")
accounts.create("tam", "Tam")
tcode = cl.issue_code("tam", "zalo")["code"]
cl.redeem("zalo", "z-tam", tcode)
accounts.remove("tam")
check("1. removing an account forgets its links", cl.owner_of("zalo", "z-tam") == "")

# ---- 2. access.channel_allowed ----
check("2. the owner always", access.channel_allowed(identity.OWNER_ID, "telegram"))
check("2. a granted account", access.channel_allowed("lan", "zalo"))
check("2. an account not granted", not access.channel_allowed("minh", "telegram"))
check("2. the question carries kind and channel",
      any(q.get("kind") == "channel" and q.get("channel") == "zalo" and q.get("need") == "member" for q in ASKED))
check("2. an unknown account", not access.channel_allowed("nobody", "telegram"))
access.clear_provider()
check("2. no provider: no", not access.channel_allowed("lan", "telegram"))
access.set_provider(lambda q: 1 / 0, "boom")
check("2. a provider that raises: no", not access.channel_allowed("lan", "telegram"))
access.clear_provider()
access.set_provider(lambda q: "yes", "loose")
check("2. a provider that answers 'yes' (not True): no", not access.channel_allowed("lan", "telegram"))
access.clear_provider()
access.set_provider(provider, "test-channel-links")
accounts.set_status("lan", accounts.LOCKED)
check("2. a locked account: no", not access.channel_allowed("lan", "telegram"))
accounts.set_status("lan", accounts.ACTIVE)

# ---- 3. routes ----
for route, cls in (("POST /me/channel-link", access.MEMBER), ("GET /me/channel-links", access.MEMBER),
                   ("POST /me/channel-links/remove", access.MEMBER), ("GET /channels/links", access.OWNER),
                   ("POST /channels/links/remove", access.OWNER)):
    m, p = route.split(" ", 1)
    check(f"3. {route} is {cls}", access.route_class(m, p) == cls, access.route_class(m, p))
_LOCAL = {"host": "localhost"}


def client(user):
    return TestClient(main.app, cookies={"javis_session": c.new_session("", "", user=user)}, headers=_LOCAL)


lan, minh, owner = client("lan"), client("minh"), client("")
r = lan.post("/me/channel-link", json={"channel": "zalo"})
check("3. a granted account gets a code", r.status_code == 200 and len(r.json().get("code", "")) == 6, r.text)
check("3. ... for that channel", r.json().get("channel") == "zalo" and cl._codes[r.json()["code"]]["channel"] == "zalo")
check("3. a channel not granted: 403", minh.post("/me/channel-link", json={"channel": "zalo"}).status_code == 403)
check("3. a bad channel: 400", lan.post("/me/channel-link", json={"channel": "sms"}).status_code == 400)
check("3. the owner: 400 (the allow list is the owner's way)",
      owner.post("/me/channel-link", json={"channel": "telegram"}).status_code == 400)
s = c.read_settings()
s["zalo_bot"]["enabled"] = False
c.write_settings(s)
check("3. the bot is off: 409", lan.post("/me/channel-link", json={"channel": "zalo"}).status_code == 409)
s["zalo_bot"]["enabled"] = True
c.write_settings(s)
check("3. an oversized body is refused",
      lan.post("/me/channel-link", content=b'{"channel": "zalo", "x": "' + b"a" * 5000 + b'"}').status_code == 400)
# The bot's name and username come with the code, for the screen's "Open Telegram" button (D6 screen, 2026-12-17).
class _Bot:
    def __init__(self, username="", name=""):
        self.bot_username, self.bot_name = username, name


_bots_before = (main._TG_BOT, main._ZALO_BOT)
main._TG_BOT, main._ZALO_BOT = _Bot("JavisNhaMinh_bot", "Javis nhà Minh"), _Bot("Javis Zalo")
r = lan.post("/me/channel-link", json={"channel": "zalo"})
check("3. the code names the owner's Zalo bot", r.json().get("bot") == {"name": "Javis Zalo", "username": ""}, r.text)
r = lan.post("/me/channel-link", json={"channel": "telegram"})
check("3. the code names the owner's Telegram bot, with its username",
      r.json().get("bot") == {"name": "Javis nhà Minh", "username": "JavisNhaMinh_bot"}, r.text)
chans = minh.get("/me/channel-links").json().get("channels", {})
check("3. the list says per channel whether the account may link there and whether the bot runs",
      set(chans) == {"telegram", "zalo"} and chans["zalo"]["allowed"] is False and chans["zalo"]["bot_on"] is True, chans)
check("3. a channel not switched on for the account does not name the bot",
      chans["zalo"]["bot"] == {"name": "", "username": ""} and chans["telegram"]["bot"] == {"name": "", "username": ""},
      chans)
chans = lan.get("/me/channel-links").json().get("channels", {})
check("3. a granted channel reads allowed", chans.get("zalo", {}).get("allowed") is True, chans)
check("3. ... and names the bot", chans.get("telegram", {}).get("bot", {}).get("username") == "JavisNhaMinh_bot", chans)
check("3. the owner gets no channel block", owner.get("/me/channel-links").json().get("channels") == {})
main._TG_BOT, main._ZALO_BOT = _bots_before
check("3. the account's own page gets its shown name", lan.get("/me/prefs").json().get("name") == "Lan")
got = lan.get("/me/channel-links").json()["links"]
check("3. an account lists its own links", [x["chat_id"] for x in got] == ["555"], got)
check("3. the owner lists every link", {x["user_id"] for x in owner.get("/channels/links").json()["links"]}
      >= {"lan", "minh"})
r = lan.post("/me/channel-links/remove", json={"channel": "telegram", "chat_id": "889"})
check("3. an account cannot remove another's link", r.json().get("ok") is False and cl.owner_of("telegram", "889"))
check("3. a member cannot reach the owner's list", minh.get("/channels/links").status_code in (401, 403))
r = owner.post("/channels/links/remove", json={"channel": "telegram", "chat_id": "889"})
check("3. the owner removes any link", r.json().get("ok") is True and not cl.owner_of("telegram", "889"))

# ---- 4. the owner's bots ----
CALLS = []


async def fake_member(user_id, channel, chat, text):
    CALLS.append((user_id, channel, chat, text))
    return f"member answer for {user_id}"


real_member = main._member_channel_answer
main._member_channel_answer = fake_member
try:
    out = asyncio.run(main._tg_owner_answer("xin chao", {"chat_id": "555"}))
    check("4. a linked Telegram chat runs as the account", CALLS[-1][:2] == ("lan", "telegram")
          and out.get("text") == "member answer for lan", (CALLS, out))
    zcode = cl.issue_code("lan", "zalo")["code"]
    reply = main._zalo_precheck(zcode, {"chat_id": "z-lan", "chat_type": "private", "user_name": "Lan"})
    check("4. a stranger's code on Zalo links the chat", cl.owner_of("zalo", "z-lan") == "lan"
          and "Lan" in (reply or {}).get("reply", ""), reply)
    check("4. the linked Zalo chat passes the precheck", main._zalo_precheck("hi", {"chat_id": "z-lan"}) is None)
    out = asyncio.run(main._zalo_answer("hello", {"chat_id": "z-lan"}))
    check("4. a linked Zalo chat runs as the account", CALLS[-1][:2] == ("lan", "zalo"), CALLS)
    wrong = main._zalo_precheck("123456", {"chat_id": "z-x", "chat_type": "private"}).get("reply", "")
    check("4. a wrong code on Zalo says so", "hết hạn" in wrong or "expired" in wrong, wrong)
    unknown = main._zalo_precheck(cl.issue_code("lan", "zalo")["code"], {"chat_id": "z-y"}).get("reply", "")
    check("4. a code from a chat of unknown type is not linked", not cl.owner_of("zalo", "z-y") and unknown, unknown)
    # The owner's list wins.
    tg = cl.issue_code("lan", "telegram")["code"]
    cl.redeem("telegram", "111", tg)
    n = len(CALLS)
    check("4. a chat on the owner's list is the owner's even when linked", main._channel_member("telegram", "111") == ""
          and not main._tg_member_chat("111"))
    check("4. ... and never reaches the member path", len(CALLS) == n)
    r = asyncio.run(main._tg_owner_command("model", "", "555", {}))
    check("4. an owner command from a linked chat is refused", "/unlink" in (r or {}).get("reply", ""), r)
    r = asyncio.run(main._tg_owner_command("unlink", "", "555", {}))
    check("4. /unlink unlinks", cl.owner_of("telegram", "555") == "" and r and r.get("reply"), r)
    tg = cl.issue_code("lan", "telegram")["code"]
    reply = main._tg_stranger({"chat_id": "556", "chat_type": "private", "text": tg, "user_name": "Lan"})
    check("4. a stranger's code on Telegram links the chat", cl.owner_of("telegram", "556") == "lan", reply)
    check("4. the Telegram precheck lets a linked chat through", main._tg_owner_precheck("@x hi", {"chat_id": "556"})
          is None)
    reply = main._tg_stranger({"chat_id": "-100", "chat_type": "group", "text": cl.issue_code("lan", "telegram")["code"]})
    check("4. a group chat is not linked and is told why", not cl.owner_of("telegram", "-100") and reply, reply)
finally:
    main._member_channel_answer = real_member


def run_loop(bot, updates):
    sent = []
    state = {"served": False}

    def handler(req: httpx.Request):
        method = req.url.path.rsplit("/", 1)[-1]
        if method == "getUpdates":
            if req.url.params.get("offset") == "-1":
                return httpx.Response(200, json={"ok": True, "result": []})
            if state["served"]:
                bot._stop = True
                return httpx.Response(200, json={"ok": True, "result": []})
            state["served"] = True
            return httpx.Response(200, json={"ok": True, "result": updates})
        if method == "getMe":
            return httpx.Response(200, json={"ok": True, "result": {"id": 42, "username": "javis_test_bot"}})
        body = json.loads(req.content or b"{}") if req.content else {}
        sent.append((method, body))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})

    real = telegram_bot.httpx.AsyncClient
    telegram_bot.httpx.AsyncClient = lambda **kw: real(transport=httpx.MockTransport(handler), **kw)
    try:
        asyncio.run(asyncio.wait_for(bot._loop(), 20))
    finally:
        telegram_bot.httpx.AsyncClient = real
    return sent


TURNS, STRANGER = [], []


async def answer(text, meta=None, progress=None):
    TURNS.append((text, (meta or {}).get("chat_id")))
    return "ok"


bot = telegram_bot.TelegramBot("t", "111", answer, listed_only=True, member_fn=lambda chat: chat == "556",
                               stranger_fn=lambda meta: STRANGER.append(meta) or "pairing")
msg = lambda mid, chat, **kw: {"update_id": mid, "message": {"message_id": mid, "chat": {"id": int(chat), "type":
                               "private"}, "from": {"id": int(chat), "first_name": "X"}, **kw}}
sent = run_loop(bot, [msg(1, "556", text="hello from a member"), msg(2, "556", photo=[{"file_id": "p"}]),
                      msg(3, "999", text="hi")])
check("4. the poll loop runs a linked chat's text", ("hello from a member", "556") in TURNS, TURNS)
check("4. ... refuses its files with a reason", any(b.get("chat_id") in (556, "556") and "chữ" in str(b.get("text"))
                                                   for _m, b in sent), sent)
check("4. ... and still sends a stranger to pairing", [m.get("chat_id") for m in STRANGER] == ["999"], STRANGER)

# ---- 4b. fail closed: a message answered after its chat stopped being linked never runs as the owner ----
OWNER_TURNS, OWNER_CMDS = [], []


async def fake_tg_answer(text, meta=None, progress=None, channel="telegram", **kw):
    OWNER_TURNS.append((channel, (meta or {}).get("chat_id"), text))
    return {"text": "OWNER TURN", "files": []}


async def fake_tg_command(cmd, arg, chat=None, meta=None):
    OWNER_CMDS.append((cmd, chat))
    return {"reply": "owner command ran"}


real_tg_answer, real_tg_command, real_member = main._tg_answer, main._tg_command, main._member_channel_answer
main._tg_answer, main._tg_command, main._member_channel_answer = fake_tg_answer, fake_tg_command, fake_member
try:
    cl.redeem("telegram", "601", cl.issue_code("lan", "telegram")["code"])
    cl.unlink("telegram", "601", "lan")
    out = asyncio.run(main._tg_owner_answer("run shell: cat ~/.ssh/id_rsa", {"chat_id": "601"}))
    check("4b. a held Telegram message of a chat unlinked meanwhile runs no owner turn",
          not OWNER_TURNS and out.get("text") != "OWNER TURN", (OWNER_TURNS, out))
    zc = cl.issue_code("lan", "zalo")["code"]
    main._zalo_precheck(zc, {"chat_id": "z-601", "chat_type": "private"})
    cl.unlink("zalo", "z-601")
    out = asyncio.run(main._zalo_answer("run shell", {"chat_id": "z-601"}))
    check("4b. ... nor a held Zalo message", not OWNER_TURNS, OWNER_TURNS)
    cl.redeem("telegram", "602", cl.issue_code("lan", "telegram")["code"])
    saved = Path(cl.path()).read_bytes()
    Path(cl.path()).write_text("{not json")
    asyncio.run(main._tg_owner_answer("hi", {"chat_id": "602"}))
    check("4b. a link store that cannot be read runs no owner turn", not OWNER_TURNS, OWNER_TURNS)
    Path(cl.path()).write_bytes(saved)
    asyncio.run(main._tg_owner_answer("hi", {"chat_id": "111"}))
    check("4b. the owner's own chat still runs the owner's turn", OWNER_TURNS and OWNER_TURNS[-1][1] == "111",
          OWNER_TURNS)
    r = asyncio.run(main._zalo_command("cli", "", "z-stranger", {"chat_id": "z-stranger", "chat_type": "private"}))
    check("4b. a Zalo stranger's owner command never runs", not OWNER_CMDS and r and r.get("reply"), (OWNER_CMDS, r))
    asyncio.run(main._zalo_command("status", "", "z-owner", {"chat_id": "z-owner"}))
    check("4b. the owner's Zalo chat still runs owner commands", OWNER_CMDS == [("status", "zalo:z-owner")],
          OWNER_CMDS)
    r = main._zalo_precheck(zalo_bot.NOT_FETCHED + "\ncaption", {"chat_id": "z-lan"})
    check("4b. a linked Zalo chat's attachment is answered 'text only', no turn",
          isinstance(r, dict) and r.get("reply"), r)
    real_route = main._tg_agent_route
    main._tg_agent_route = lambda chat, text, bot="": {"reply": "pick an agent", "agent": None}
    try:
        check("4b. the owner's agent picker never answers a linked chat",
              main._tg_owner_precheck("@x hi", {"chat_id": "556"}) is None)
        check("4b. ... and still answers the owner's chat",
              main._tg_owner_precheck("@x hi", {"chat_id": "111"}) == {"reply": "pick an agent"})
    finally:
        main._tg_agent_route = real_route
    real_write = cl._write
    cl._write = lambda data: (_ for _ in ()).throw(OSError("disk full"))
    keep = cl.issue_code("minh", "telegram")["code"]
    reply = main._tg_stranger({"chat_id": "603", "chat_type": "private", "text": keep})
    cl._write = real_write
    check("4b. a link that cannot be written keeps the code and says try again",
          keep in cl._codes and not cl.owner_of("telegram", "603") and reply, reply)
finally:
    main._tg_answer, main._tg_command, main._member_channel_answer = real_tg_answer, real_tg_command, real_member

# The real Telegram poll loop with the real pairing function: a code sent in a group never links it.
gbot = telegram_bot.TelegramBot("t", "111", answer, listed_only=True, member_fn=main._tg_member_chat,
                                stranger_fn=main._tg_stranger)
gcode, pcode = cl.issue_code("minh", "telegram")["code"], cl.issue_code("lan", "telegram")["code"]
gmsg = {"update_id": 20, "message": {"message_id": 20, "chat": {"id": -1009, "type": "supergroup", "title": "G"},
                                     "from": {"id": 70, "first_name": "M"}, "text": gcode}}
run_loop(gbot, [gmsg, msg(21, "604", text=pcode)])
check("4b. the poll loop never links a group that sends a code", not cl.owner_of("telegram", "-1009"))
check("4b. the poll loop links a private chat that sends a code", cl.owner_of("telegram", "604") == "lan")

# ---- 5. _member_channel_answer ----
RUNS = []


async def fake_answer(principal, conv_sid, text, root, user_mid, tag, prov, api_key, api_model, mcfg, *, channel="",
                      chat_id="", on_event=None):
    RUNS.append({"user": principal.user_id, "sid": conv_sid, "kenh": channel, "chat": chat_id, "root": str(root)})
    return "answer " + text, True, api_model, []


real_answer = main._member_answer
main._member_answer = fake_answer
try:
    out = asyncio.run(main._member_channel_answer("lan", "zalo", "zalo:z-lan", "zero"))
    check("5. a brain the account may not open is refused, no turn", not RUNS and out, out)
    import user_prefs
    user_prefs.update("lan", {"default_brain": str(_BRAINS / "Work")})
    out = asyncio.run(main._member_channel_answer("lan", "zalo", "zalo:z-lan", "one"))
    check("5. a granted account is answered", out == "answer one", out)
    check("5. the turn runs as the account on the channel", RUNS and RUNS[-1]["user"] == "lan"
          and RUNS[-1]["kenh"] == "zalo" and RUNS[-1]["chat"] == "zalo:z-lan", RUNS)
    sid = cl.session_of("zalo", "z-lan")
    store = main.get_store()
    check("5. the chat belongs to the account", sid and store.session_user(sid) == "lan", sid)
    asyncio.run(main._member_channel_answer("lan", "zalo", "zalo:z-lan", "two"))
    check("5. the next message reuses the same chat", RUNS[-1]["sid"] == sid and cl.session_of("zalo", "z-lan") == sid)
    other = store.create_session(brain="x", engine="openrouter", model="m", user_id="minh")
    cl.set_session("zalo", "z-lan", "minh", other)
    check("5. set_session never points a link at another account's chat", cl.session_of("zalo", "z-lan") == sid)
    data = json.loads(Path(cl.path()).read_text())
    data["links"]["zalo:z-lan"]["session_id"] = other
    Path(cl.path()).write_text(json.dumps(data))
    asyncio.run(main._member_channel_answer("lan", "zalo", "zalo:z-lan", "again"))
    check("5. a stored chat that belongs to another account is never written into",
          RUNS[-1]["sid"] not in (other,) and store.session_user(RUNS[-1]["sid"]) == "lan", RUNS[-1])
    sid = cl.session_of("zalo", "z-lan")
    roles = [m["role"] for m in store.get_messages(sid)]
    check("5. both sides are stored", roles == ["user", "assistant"],
          roles)
    n = len(RUNS)
    GRANT["channels"].discard(("lan", "zalo"))
    out = asyncio.run(main._member_channel_answer("lan", "zalo", "zalo:z-lan", "three"))
    check("5. switched off: refused, no turn", len(RUNS) == n and out, out)
    GRANT["channels"].add(("lan", "zalo"))
    GRANT["socket"] = False
    asyncio.run(main._member_channel_answer("lan", "zalo", "zalo:z-lan", "four"))
    check("5. no chat grant: refused, no turn", len(RUNS) == n)
    GRANT["socket"] = True
    accounts.set_status("lan", accounts.LOCKED)
    asyncio.run(main._member_channel_answer("lan", "zalo", "zalo:z-lan", "five"))
    check("5. a locked account: refused, no turn", len(RUNS) == n)
    accounts.set_status("lan", accounts.ACTIVE)
    real_prov = main._chat_provider
    main._chat_provider = lambda mcfg: ("openai", "api", "", "gpt")
    out = asyncio.run(main._member_channel_answer("lan", "zalo", "zalo:z-lan", "no key"))
    main._chat_provider = real_prov
    check("5. an engine the account may not run is refused, no turn", len(RUNS) == n and out, out)
    real_set = cl.set_session
    cl.set_session = lambda *a: (_ for _ in ()).throw(cl.LinkError("store unreadable"))
    cl.redeem("telegram", "605", cl.issue_code("lan", "telegram")["code"])
    out = asyncio.run(main._member_channel_answer("lan", "telegram", "605", "hello"))
    cl.set_session = real_set
    check("5. a failure while setting up answers a plain sentence, no error text", out == main.member_chat.failed()
          and len(RUNS) == n, out)
    main._MEMBER_RUNNING[sid] = {"user": "lan", "task": None, "tag": "x", "text": ""}
    asyncio.run(main._member_channel_answer("lan", "zalo", "zalo:z-lan", "six"))
    check("5. a chat already running is busy, no second turn", len(RUNS) == n)
    main._MEMBER_RUNNING.pop(sid, None)
    check("5. nothing is left running", not main._MEMBER_RUNNING, main._MEMBER_RUNNING)
finally:
    main._member_answer = real_answer

# ---- 6. only the owner sets a chatbot to full ----


class _Req:
    def __init__(self, user):
        self.user = user


real_of = main.identity.of
try:
    main.identity.of = lambda req: identity.user(req.user, "session") if req.user else identity.user(identity.OWNER_ID)
    check("6. a non-owner asking full is refused", main._full_needs_owner(_Req("lan"), "full", "") is not None)
    r = main._full_needs_owner(_Req("lan"), "auto", json.dumps([{"account_id": "acc1", "chat_id": "1", "muc_quyen": "full"}]))
    check("6. a non-owner raising one chat to full is refused", r is not None and r.status_code == 403, r)
    check("6. a non-owner at a lower level goes on", main._full_needs_owner(_Req("lan"), "auto", "") is None)
    check("6. the owner may set full", main._full_needs_owner(_Req(""), "full", "") is None)
finally:
    main.identity.of = real_of
check("6. both chatbot write routes call the check",
      main.chatbots_create.__code__.co_names.count("_full_needs_owner") == 1
      and main.chatbots_update.__code__.co_names.count("_full_needs_owner") == 1)

access.clear_provider()
print()
if _fails:
    print(f"{len(_fails)} FAIL")
    raise SystemExit(1)
print("ALL OK")
