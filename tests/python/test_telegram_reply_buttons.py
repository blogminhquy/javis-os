"""Tap buttons on the owner's Telegram (issue #2184).

    python tests/run.py telegram_reply_buttons

A draft sent to the owner's Telegram by a schedule should be approved with one tap. An answer, a reminder or a
background report that ends with a JAVIS_ASK block or a JAVIS_CARD buttons block now goes out with an inline
keyboard in place of the numbered list. A tap (`rp:<id>:<n>`) counts as the owner sending that button's reply in the
chat (an ASK option: its question and label, so a late tap stands alone), the message is edited to say what was chosen
(and the reply it sent, when that says more than the label) and loses its keyboard, and the same buttons cannot run
twice.
Taps from a chat that is not on the allow-list do nothing. No network: HTTP clients are fakes.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import tempfile
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-reply-buttons-")

import channel_context  # noqa: E402
import telegram_reply_buttons as trb  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{str(extra)[:300]}]" if extra and not cond else ""))
    if not cond:
        fails.append(name)


CARD = ('Draft for the Fanpage:\n\n**Winter sale** starts Friday.\n\n<!-- JAVIS_CARD: {"type":"buttons",'
        '"title":"Post it?","buttons":[{"label":"Post","reply":"Post draft winter-sale.md to the Fanpage"},'
        '{"label":"Edit","reply":"Edit draft winter-sale.md"},{"label":"Drop"}]} -->')
ASK = ('Revenue today 250k.\n\n<!-- JAVIS_ASK: {"question":"Which period?","options":[{"label":"This week"},'
       '{"label":"This month"}]} -->')

# ---- 1. The block becomes buttons, and the numbered list they replace can be taken out ----
btns = channel_context.reply_buttons(CARD)
check("card: three buttons, reply falls back to the label",
      btns == [{"label": "Post", "reply": "Post draft winter-sale.md to the Fanpage"},
               {"label": "Edit", "reply": "Edit draft winter-sale.md"}, {"label": "Drop", "reply": "Drop"}], btns)
check("ask: an option sends its question with its label, so a late tap still stands alone",
      channel_context.reply_buttons(ASK)
      == [{"label": "This week", "reply": "Which period?: This week", "ask": True},
          {"label": "This month", "reply": "Which period?: This month", "ask": True}], channel_context.reply_buttons(ASK))
check("chosen line: a card button shows the reply it sends when it differs from the label",
      trb.chosen_text(btns[0]) == "Post \u2192 Post draft winter-sale.md to the Fanpage", trb.chosen_text(btns[0]))
check("chosen line: a button whose reply is its label shows the label", trb.chosen_text(btns[2]) == "Drop")
check("chosen line: an ask option shows its label (the question is the message above)",
      trb.chosen_text(channel_context.reply_buttons(ASK)[0]) == "This week")
long_hit = {"label": "Go", "reply": "Run " + "x" * 500}
check("chosen line: a long reply is cut short", trb.chosen_text(long_hit).startswith("Go \u2192 Run x")
      and len(trb.chosen_text(long_hit)) <= len("Go \u2192 ") + trb.CHOSEN_REPLY_MAX, trb.chosen_text(long_hit))
check("no block: no buttons", channel_context.reply_buttons("Just text.") == [])
check("a chart card has no buttons", channel_context.reply_buttons(
    '<!-- JAVIS_CARD: {"type":"chart","labels":["a"],"series":[{"data":[1]}]} -->') == [])
plain = channel_context.strip_control_blocks(CARD)
check("other channels keep the numbered list", "1. Post\n2. Edit\n3. Drop" in plain, plain)
tg = channel_context.drop_button_list(plain + "\n\nSee details on the Tasks page.", btns)
check("Telegram text drops the list, keeps the rest",
      "1. Post" not in tg and "Post it?" in tg and "Winter sale" in tg and tg.endswith("Tasks page."), tg)
tg_ask = channel_context.drop_button_list(channel_context.strip_control_blocks(ASK),
                                          channel_context.reply_buttons(ASK))
check("ask: the question stays, the list goes", tg_ask == "Revenue today 250k.\n\nWhich period?", tg_ask)

# ---- 2. The store: short callback data, one use, right chat only, expiry ----
kb = trb.keyboard("42", btns)
datas = [k["callback_data"] for row in kb["inline_keyboard"] for k in row]
check("keyboard: one key per button", [k["text"] for row in kb["inline_keyboard"] for k in row] == ["Post", "Edit", "Drop"])
check("callback data fits Telegram's 64 bytes", all(d.startswith("rp:") and len(d.encode()) <= 64 for d in datas), datas)
check("a tap from another chat gets nothing", trb.take(datas[0], "99") is None)
hit = trb.take(datas[0], "42")
check("a tap gives that button's reply", hit == btns[0], hit)
check("the set is used up: no second tap, not even another button", trb.take(datas[0], "42") is None
      and trb.take(datas[1], "42") is None)
old = trb.keyboard("42", btns, now=1000.0)
check("an expired set gives nothing",
      trb.take(old["inline_keyboard"][0][0]["callback_data"], "42", now=1000.0 + trb.TTL_S + 1) is None)
check("no chat or no buttons: no keyboard", trb.keyboard("", btns) is None and trb.keyboard("42", []) is None)

# ---- 3. The bot: an answer carries its keyboard; a tap is the owner's message; a stranger's tap does nothing ----
import main  # noqa: E402
from telegram_bot import TelegramBot  # noqa: E402


class Resp:
    status_code = 200
    content = b"{}"

    def __init__(self, data=None):
        self._d = data or {"ok": True, "result": {"message_id": 1}}
        self.text = json.dumps(self._d)

    def json(self):
        return self._d


class Client:
    def __init__(self):
        self.calls = []

    async def post(self, url, json=None, **kw):
        self.calls.append((url.rsplit("/", 1)[-1], json or {}))
        return Resp()


async def answer(text, meta, progress):
    return {"text": "Pick one", "files": [], "reply_markup": {"inline_keyboard": [[{"text": "A", "callback_data": "rp:x:0"}]]}}

bot = TelegramBot("123:abc", "42", answer, callback_fn=main._tg_callback)
bot.giau_trang_thai = True     # no status message, so the only sendMessage is the answer
c = Client()
asyncio.run(bot._handle_turn(c, "42", "hi", {"chat_id": "42"}))
sends = [p for m, p in c.calls if m == "sendMessage"]
check("the answer goes out with its keyboard", sends and sends[-1].get("reply_markup", {}).get("inline_keyboard"), c.calls)

kb = trb.keyboard("42", btns)
tap = {"id": "cq1", "data": kb["inline_keyboard"][0][0]["callback_data"], "from": {"id": 42, "first_name": "Owner"},
       "message": {"message_id": 7, "chat": {"id": 42, "type": "private"}, "from": {"id": 1, "is_bot": True},
                   "text": "Draft for the Fanpage:\nWinter sale", "entities": [{"type": "bold", "offset": 22, "length": 11}]}}
said = []


async def dispatch(client, chat, text, meta=None):
    said.append((chat, text, meta))

bot._dispatch = dispatch
c = Client()
asyncio.run(bot._handle_callback(c, tap))
edits = [p for m, p in c.calls if m == "editMessageText"]
check("tap: the message says what was chosen and what it sent",
      edits and edits[0]["text"].endswith("Post \u2192 Post draft winter-sale.md to the Fanpage")
      and edits[0]["text"].startswith("Draft for the Fanpage:\nWinter sale\n\n"), c.calls)
check("tap: the edit keeps the formatting and drops the keyboard",
      edits and edits[0].get("entities") == tap["message"]["entities"] and "reply_markup" not in edits[0], edits)
check("tap: counts as the owner sending the reply",
      said == [("42", "Post draft winter-sale.md to the Fanpage", said[0][2] if said else None)], said)
check("tap: the turn is the tapping person's", said and said[0][2].get("user_id") == "42", said)

said.clear()
c = Client()
asyncio.run(bot._handle_callback(c, tap))
check("second tap: no message sent, keyboard removed",
      not said and any(m == "editMessageReplyMarkup" for m, _ in c.calls), c.calls)

kb = trb.keyboard("77", btns)
stranger = dict(tap, data=kb["inline_keyboard"][0][0]["callback_data"],
                message=dict(tap["message"], chat={"id": 77, "type": "private"}))
c = Client()
asyncio.run(bot._handle_callback(c, stranger))
check("a chat off the allow-list: nothing runs, nothing edited",
      not said and not [m for m, _ in c.calls if m.startswith("edit")], c.calls)
check("... and its buttons stay unused", trb.take(stranger["data"], "77") is not None)

ask_kb = trb.keyboard("42", channel_context.reply_buttons(ASK))
said.clear()
c = Client()
asyncio.run(bot._handle_callback(c, dict(tap, data=ask_kb["inline_keyboard"][0][0]["callback_data"])))
edits = [p for m, p in c.calls if m == "editMessageText"]
check("ask tap: the owner's message carries the question, the chosen line the label",
      said and said[0][1] == "Which period?: This week" and edits and edits[0]["text"].endswith("This week")
      and "\u2192" not in edits[0]["text"], (said, edits))

# ---- 4. The owner's answer: buttons in place of the list, only on Telegram ----


async def fake_answer(text, meta, progress, channel="telegram", agent=None):
    return {"text": channel_context.strip_control_blocks(CARD), "files": [], "buttons": list(btns)}

real_answer = main._tg_answer
main._tg_answer = fake_answer
real_settings = main.cfgmod.read_settings
_listed = {**real_settings(), "telegram": {"chat_id": "42"}, "zalo_bot": {"chat_id": "5"}}
main.cfgmod.read_settings = lambda: _listed     # the owner's own chats: the owner lane only serves listed chats
try:
    out = asyncio.run(main._tg_owner_answer("draft?", {"chat_id": "42"}))
    check("telegram answer: keyboard and no numbered list",
          out.get("reply_markup") and "1. Post" not in out["text"] and "buttons" not in out, out)
    out = asyncio.run(main._tg_owner_answer("draft?", {"chat_id": "zalo:5"}, channel="zalo"))
    check("zalo answer: keeps the list, no keyboard", "reply_markup" not in out and "1. Post" in out["text"], out)
finally:
    main._tg_answer = real_answer
    main.cfgmod.read_settings = real_settings

# ---- 5. Reports (reminders, background jobs) reach Telegram with the keyboard ----
cfg = main.cfgmod.read_settings()
cfg.setdefault("telegram", {}).update({"enabled": True, "token": "123:abc", "chat_id": "42"})
main.cfgmod.write_settings(cfg)
posted = []


class HttpxClient:
    def __init__(self, *a, **kw):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def post(self, url, json=None, **kw):
        posted.append(json or {})
        return Resp()

import httpx  # noqa: E402
real_client = httpx.AsyncClient
httpx.AsyncClient = HttpxClient
try:
    ok, err = asyncio.run(main._gui_qua_kenh("42", channel_context.strip_control_blocks(CARD), buttons=btns))
    check("report to Telegram: sent with the keyboard and without the list",
          ok and posted and posted[-1].get("reply_markup") and "1. Post" not in posted[-1]["text"], (ok, err, posted))
    asyncio.run(main._gui_qua_kenh("42", channel_context.strip_control_blocks(CARD)))
    check("report without buttons: plain as before", "reply_markup" not in posted[-1], posted[-1])
finally:
    httpx.AsyncClient = real_client

import reminders  # noqa: E402
brain = Path(tempfile.mkdtemp(prefix="javis-reply-buttons-brain-"))
sent = []


async def send(chat_id, text, viec=None, web=None, **kw):
    sent.append(dict(kw, text=text))
    return True, ""


def atomic(p, t):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    Path(p).write_text(t, encoding="utf-8")


feat = reminders.RemindersFeature(reminders.RemindersDeps(
    brain_root=lambda _b: str(brain), atomic_write_text=atomic, send_telegram=send,
    build_system_prompt=lambda _b: "", aux_model=lambda: None, safe_tools=[], readonly_tools=[],
    scheduler_brains=lambda: [str(brain)]))
rem = feat._create(str(brain), CARD, delay_min=1, mode="notify", allow_no_channel=True)
asyncio.run(feat._fire(str(brain), dict(rem, chat_id="42")))
check("a reminder hands its buttons to the sender", sent and sent[-1].get("buttons") == btns, sent[-1:])

import tasks  # noqa: E402
check("a background job hands the buttons of its result to the report",
      tasks._report_buttons(main._notify_owner, "Done.\n\n" + CARD) == {"buttons": btns})
check("... not to a report hook that does not take them",
      tasks._report_buttons(lambda cid, text, quiet=False: None, CARD) == {})

if fails:
    print(f"\nFAIL - test_telegram_reply_buttons: {len(fails)}: {fails}")
    raise SystemExit(1)
print("\nOK - test_telegram_reply_buttons: all pass")
