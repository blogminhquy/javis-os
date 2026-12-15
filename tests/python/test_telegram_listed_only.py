"""The owner's Telegram bot admits only listed chats; an empty list admits nobody (2026-12-15).

    python tests/python/test_telegram_listed_only.py

No pytest, no network (Telegram is a mock transport).

Before this, an owner who left "Allowed chat IDs" empty had a bot that ran an OWNER turn (shell, files, MCP) for
anyone who found its name. Now a stranger gets a pairing code and waits on the Channels page, the flow the Zalo bot
already had. Customer bots built on the same transport keep "empty = everyone": a shop bot answers whoever writes.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401  - puts server/ on sys.path
import asyncio
import json

import httpx

import main
import telegram_bot

errors = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + repr(extra) + "]") if extra and not cond else ""))
    if not cond:
        errors.append(name)


# ---- 1. Who a bot admits ----

owner_empty = telegram_bot.TelegramBot("t", "", None, listed_only=True)
customer_empty = telegram_bot.TelegramBot("t", "", None)
owner_listed = telegram_bot.TelegramBot("t", "111, 222", None, listed_only=True)
customer_listed = telegram_bot.TelegramBot("t", "111", None)
check("owner bot with an empty list admits nobody", not owner_empty.admits("999"))
check("customer bot with an empty list still admits everyone", customer_empty.admits("999"))
check("owner bot admits a listed chat", owner_listed.admits("222"))
check("owner bot refuses an unlisted chat", not owner_listed.admits("333"))
check("customer bot with a list refuses an unlisted chat", not customer_listed.admits("333"))
check("an empty chat id is never admitted by the owner bot", not owner_empty.admits(""))


# ---- 2. The real poll loop: a stranger gets the pairing reply, no turn runs ----

def run_loop(bot, updates, callback=None):
    """Drive `TelegramBot._loop` over a mock Telegram that delivers `updates` once, then stops the bot."""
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


turns = []


async def answer(text, meta=None, progress=None):
    turns.append(text)
    return "should never run"


strangers = []


def stranger(meta):
    strangers.append(meta)
    return "PAIRING 1234"


msg = {"update_id": 7, "message": {"message_id": 5, "chat": {"id": 555, "type": "private"},
                                   "from": {"id": 555, "first_name": "Lan", "last_name": "Pham", "username": "lanp"},
                                   "text": "hello"}}
bot = telegram_bot.TelegramBot("t", "", answer, listed_only=True, stranger_fn=stranger)
sent = run_loop(bot, [msg])
texts = [b.get("text", "") for m, b in sent if m == "sendMessage"]
check("a stranger on an empty owner list runs no turn", turns == [], turns)
check("the stranger callback is asked for the reply", len(strangers) == 1, strangers)
check("it gets the chat id and a readable name",
      strangers and strangers[0].get("chat_id") == "555" and strangers[0].get("user_name") == "Lan Pham", strangers)
check("the stranger receives exactly that reply", texts == ["PAIRING 1234"], texts)

# A callback that says nothing (asked recently) sends nothing.
quiet = telegram_bot.TelegramBot("t", "", answer, listed_only=True, stranger_fn=lambda m: "")
sent = run_loop(quiet, [dict(msg, update_id=8)])
check("an empty reply sends nothing", [m for m, _ in sent if m == "sendMessage"] == [], sent)

# A button press from an unlisted chat is refused, not dispatched.
pressed = []


async def on_button(data, chat):
    pressed.append((data, chat))
    return {}


cb_bot = telegram_bot.TelegramBot("t", "", answer, callback_fn=on_button, listed_only=True)
cq = {"update_id": 9, "callback_query": {"id": "c1", "data": "x", "message": {"message_id": 3, "chat": {"id": 555}}}}
sent = run_loop(cb_bot, [cq])
check("an unlisted button press is never dispatched", pressed == [], pressed)
check("and Telegram is told it is not allowed",
      any(m == "answerCallbackQuery" and b.get("text") for m, b in sent), sent)


# ---- 3. The owner's pairing queue, notice and one-click allow ----

settings = {"telegram": {"enabled": True, "token": "t", "chat_id": ""}}


def read_settings():
    return json.loads(json.dumps(settings))


def update_settings(patch):
    for k, v in patch.items():
        settings.setdefault(k, {}).update(v)
    return read_settings()


notices = []
real_read, real_update, real_add = main.cfgmod.read_settings, main.cfgmod.update_settings, main.inbox.add
main.cfgmod.read_settings = read_settings
main.cfgmod.update_settings = update_settings
main.inbox.add = lambda text, **kw: notices.append((text, kw)) or {}
try:
    main._TG_PAIRING.clear()
    main._TG_PAIRING_TOLD.clear()
    first = main._tg_stranger({"chat_id": "555", "user_name": "Lan Pham"})
    entry = main._TG_PAIRING.get("555") or {}
    check("a stranger joins the Telegram queue with their name", entry.get("ten") == "Lan Pham", entry)
    check("the reply carries the pairing code", entry.get("ma") and entry["ma"] in first, first)
    check("the owner gets ONE bell notice naming the code",
          len(notices) == 1 and entry.get("ma", "?") in notices[0][0] and notices[0][1].get("kind") == "system",
          notices)
    again = main._tg_stranger({"chat_id": "555", "user_name": "Lan Pham"})
    check("a second message soon after stays quiet", again == "", again)
    check("and rings no second notice", len(notices) == 1, notices)
    check("the Zalo queue is untouched", "555" not in main._ZALO_CHO)

    from fastapi.testclient import TestClient
    c = TestClient(main.app, base_url="http://localhost")
    st = c.get("/telegram/status").json()
    check("status lists the waiting chat", [x.get("chat_id") for x in st.get("cho", [])] == ["555"], st.get("cho"))

    class Live:
        chat_ids = []
    real_bot = main._TG_BOT
    main._TG_BOT = Live()
    try:
        r = c.post("/telegram/allow", data={"chat_id": "555", "on": "1"}).json()
        check("Allow adds the chat to the list", r.get("chat_ids") == ["555"], r)
        check("and saves it", main.tg_parse_ids(settings["telegram"]["chat_id"]) == ["555"], settings)
        check("the running bot takes it without a restart", main._TG_BOT.chat_ids == ["555"], main._TG_BOT.chat_ids)
        check("and the chat leaves the queue", "555" not in main._TG_PAIRING)
        main._tg_stranger({"chat_id": "777", "user_name": "Spam"})
        r = c.post("/telegram/allow", data={"chat_id": "777", "on": "0"}).json()
        check("Skip leaves the list as it was", r.get("chat_ids") == ["555"], r)
        check("and drops the chat from the queue", "777" not in main._TG_PAIRING)
        told = len(notices)
        again = main._tg_stranger({"chat_id": "777", "user_name": "Spam"})
        check("a skipped stranger who writes again still gets a code", "777" in main._TG_PAIRING and again, again)
        check("but rings no second bell the same day", len(notices) == told, notices[told:])
        main._TG_PAIRING_TOLD["777"] -= main.TG_PAIRING_NOTICE_GAP + 1
        main._TG_PAIRING.pop("777", None)
        main._tg_stranger({"chat_id": "777", "user_name": "Spam"})
        check("a day later it may ring once more", len(notices) == told + 1, notices[told:])
    finally:
        main._TG_BOT = real_bot
    check("the route is owner only", main.access.route_class("POST", "/telegram/allow") == "owner")

    # The one-time notice for a machine that ran with an empty list.
    notices.clear()
    settings["telegram"] = {"enabled": True, "token": "t", "chat_id": ""}
    main._tg_listed_only_notice(read_settings()["telegram"])
    check("an enabled bot with an empty list gets the change notice", len(notices) == 1, notices)
    check("the notice is remembered", settings["telegram"].get(main.TG_LISTED_ONLY_NOTICE) is True, settings)
    main._tg_listed_only_notice(read_settings()["telegram"])
    check("and posted only once", len(notices) == 1, notices)
    notices.clear()
    main._tg_listed_only_notice({"enabled": True, "token": "t", "chat_id": "123"})
    check("a bot that already has a list gets no notice", notices == [], notices)

    # Background sends never reach a chat outside the list, empty list included.
    settings["telegram"] = {"enabled": True, "token": "t", "chat_id": ""}
    tried = []
    real_client = httpx.AsyncClient
    httpx.AsyncClient = lambda *a, **kw: tried.append(1) or real_client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"ok": True})))
    try:
        ok, why = asyncio.run(main._tg_send_to("555", "hi"))
    finally:
        httpx.AsyncClient = real_client
    check("no send to an unlisted chat while the list is empty", not ok and tried == [], (ok, why, tried))
finally:
    main.cfgmod.read_settings, main.cfgmod.update_settings, main.inbox.add = real_read, real_update, real_add
    main._TG_PAIRING.clear()
    main._TG_PAIRING_TOLD.clear()


# ---- 4. The owner bot is built listed-only ----

src = (ROOT / "server" / "main.py").read_text(encoding="utf-8")
start = src.index("def restart_telegram():")
body = src[start:src.index("\n\n\n", start)]
check("restart_telegram builds the owner bot listed-only", "listed_only=True" in body and "stranger_fn=_tg_stranger" in body)
chan = (ROOT / "server" / "channels" / "telegram.py").read_text(encoding="utf-8")
check("customer bots are not listed-only", "listed_only" not in chan)

print()
if errors:
    print(f"FAIL: {len(errors)} check(s)")
    raise SystemExit(1)
print("All checks passed")
