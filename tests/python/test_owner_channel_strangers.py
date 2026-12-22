"""A stranger on the owner's Slack, WhatsApp, Discord or Lark channel reaches nothing.

    python tests/run.py owner_channel_strangers

No network. The owner's channels take anyone's message and answer someone who is not allowed yet with a pairing code. That
check used to stand in front of ordinary messages only. Guarded here, on each of the four real transports:

  1. A stranger's command does not run and their /stop does not end the owner's running turn: they get the pairing code.
  2. A file or a voice message a stranger sends is neither downloaded nor transcribed.
  3. The person who is allowed keeps all of it.
  4. A check that breaks lets nobody in, and a customer bot, which has no such check, still answers commands.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import sys
import tempfile

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-strangers-"))

import owner_channels  # noqa: E402

_fails = []


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"  [{detail!r}]"))
    if not ok:
        _fails.append(name)


OWNER, STRANGER = "U0OWNER", "U0STRANGER"
settings = {
    "slack": {"enabled": True, "bot_token": "xoxb-1", "app_token": "xapp-1", "allow": OWNER},
    "whatsapp": {"enabled": True, "phone_number_id": "111", "access_token": "EAA", "app_secret": "s", "allow": OWNER},
    "discord": {"enabled": True, "bot_token": "t", "allow": OWNER},
    "lark": {"enabled": True, "app_id": "cli", "app_secret": "s", "allow": OWNER},
}
_n = iter(range(1, 10_000))


# One incoming message per channel, in the shape its transport reads. `kind`: "text" or "file".
async def slack(bot, who, kind, text):
    ev = {"type": "message", "channel": "D1", "channel_type": "im", "user": who, "text": text.replace("/", "!", 1),
          "ts": f"{next(_n)}.1"}
    if kind == "file":
        ev.update(subtype="file_share", files=[{"name": "a.md", "url_private": "https://files.example/a", "size": 3}])
    await bot._on_event(None, ev)


async def whatsapp(bot, who, kind, text):
    m = {"id": f"wamid.{next(_n)}", "from": who, "type": "text", "text": {"body": text}}
    if kind == "file":
        m = {"id": m["id"], "from": who, "type": "document",
             "document": {"id": "9", "filename": "a.md", "mime_type": "text/markdown"}}
    await bot._on_message(m, {})


async def discord(bot, who, kind, text):
    m = {"id": str(next(_n)), "type": 0, "channel_id": "dm1", "author": {"id": who, "username": "x"},
         "content": text.replace("/", "!", 1)}
    if kind == "file":
        m["attachments"] = [{"filename": "a.md", "url": "https://files.example/a", "size": 3}]
    await bot._on_message(None, m)


async def lark(bot, who, kind, text):
    msg = {"message_id": f"om_{next(_n)}", "chat_id": "oc_dm", "chat_type": "p2p", "message_type": "text",
           "content": json.dumps({"text": text})}
    if kind == "file":
        msg.update(message_type="file", content=json.dumps({"file_key": "k", "file_name": "a.md"}))
    await bot._on_event(None, {"header": {"event_type": "im.message.receive_v1", "event_id": msg["message_id"]},
                               "event": {"sender": {"sender_id": {"open_id": who}, "sender_type": "user"},
                                         "message": msg}})


SEND = {"slack": slack, "whatsapp": whatsapp, "discord": discord, "lark": lark}
CHAT = {"slack": "D1", "whatsapp": STRANGER, "discord": "dm1", "lark": "oc_dm"}


class World:
    """One owner channel started for real (`restart`), with only the network ends replaced."""

    def __init__(self, ch):
        self.ch, self.commands, self.turns, self.said, self.fetched = ch, [], [], [], []

        async def answer(text, meta, progress, channel=None, bot=None):
            self.turns.append(text)
            return {"text": "ok"}

        async def command(cmd, arg, chat, meta):
            self.commands.append(cmd)
            return {"reply": f"ran {cmd}"}

        ch.queue.clear()
        ch.wire(answer=answer, command=command, stt=None, brain_root_for=lambda key: tempfile.mkdtemp(prefix="brain-"),
                read_settings=lambda: json.loads(json.dumps(settings)), update_settings=lambda patch: None)
        transport = ch._transport()
        real_start, transport.start = transport.start, lambda bot: None
        try:
            ch.restart()
        finally:
            transport.start = real_start
        self.bot = ch.bot

        async def said(client, chat, text, *a, **k):
            self.said.append(text)

        async def fetched(*a, **k):
            self.fetched.append(1)
            return "a file"

        async def nothing(*a, **k):
            return ""
        self.bot._send = said
        self.bot._read_and_type = self.bot._display_name = nothing
        for name in ("_ingest_files", "_message_text", "message_text"):     # where a transport downloads and transcribes
            real = getattr(self.bot, name, None)
            if real is None:
                continue

            async def reading(client, msg, *a, _real=real, _name=name, **k):
                if _name == "_ingest_files" or (msg.get("type") or msg.get("message_type")) not in (None, "text"):
                    return await fetched()
                if msg.get("message_type") not in (None, "text"):
                    return await fetched()
                return await _real(client, msg, *a, **k)
            setattr(self.bot, name, reading)

        async def turn(client, chat, text, meta=None):
            self.turns.append(text)
        self.bot._handle_turn = turn

    async def send(self, who, kind="text", text="hello"):
        await SEND[self.ch.key](self.bot, who, kind, text)
        await asyncio.sleep(0)
        await asyncio.sleep(0)


async def one_channel(ch):
    label = ch.label
    w = World(ch)
    await w.send(STRANGER, text="/brain other")
    check(f"{label}: a stranger's command does not run", w.commands == [], w.commands)
    code = (ch.queue.get(STRANGER) or {}).get("ma", "none")
    check(f"{label}: they get the pairing code", len(w.said) == 1 and code in w.said[0], w.said)

    running = asyncio.ensure_future(asyncio.sleep(30))
    w.bot._current[CHAT[ch.key]] = running
    await w.send(STRANGER, text="/stop")
    await asyncio.sleep(0)
    check(f"{label}: a stranger's /stop leaves the running turn alone", not running.cancelled() and w.commands == [],
          w.commands)
    running.cancel()
    w.bot._current.clear()

    await w.send(STRANGER, kind="file", text="")
    check(f"{label}: a stranger's file is never downloaded", w.fetched == [], w.fetched)
    await w.send(STRANGER, text="hello")
    check(f"{label}: and no turn runs for them", w.turns == [], w.turns)
    check(f"{label}: one refusal, not one per message", len(w.said) == 1, w.said)

    w = World(ch)
    await w.send(OWNER, text="/brain other")
    check(f"{label}: the allowed person's command runs", w.commands == ["brain"] and w.said == ["ran brain"],
          (w.commands, w.said))
    await w.send(OWNER, kind="file", text="")
    check(f"{label}: and their file is read and answered", w.fetched == [1] and any("a file" in t for t in w.turns),
          (w.fetched, w.turns))

    w = World(ch)

    def broken(text, meta):
        raise RuntimeError("settings unreadable")
    w.bot.gate_fn = broken
    await w.send(OWNER, text="/brain other")
    await w.send(OWNER, text="hello")
    check(f"{label}: a check that breaks lets nobody in", not (w.commands or w.turns or w.said),
          (w.commands, w.turns, w.said))

    w = World(ch)
    w.bot.gate_fn = None                  # a customer bot
    await w.send(STRANGER, text="/id")
    check(f"{label}: a bot without that check still answers a command", w.commands == ["id"], w.commands)


for channel in owner_channels.ALL:
    asyncio.run(one_channel(channel))
check("all four owner channels are covered", {c.key for c in owner_channels.ALL} == set(SEND))

print()
if _fails:
    print(f"FAILED {len(_fails)}: " + ", ".join(_fails))
    sys.exit(1)
print("All green.")
