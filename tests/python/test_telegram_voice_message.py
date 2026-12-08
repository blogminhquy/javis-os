"""A Javis voice note reaches Telegram as a real voice message (2026-12-08).

Before, the mp3 went out with sendAudio and Telegram showed it as a music track with a file name. Now a note from
`attachments/voice/` is re-encoded to Ogg Opus and sent with sendVoice (waveform, speed button), and falls back to
sendAudio when ffmpeg cannot make the file or Telegram refuses the voice message. Other audio stays a music file.

    python tests/run.py telegram_voice_message
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import telegram_bot as tb  # noqa: E402
import voice_note  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
    if not cond:
        fails.append(name)


class Reply:
    def __init__(self, body):
        self.body = body
        self.status_code = 200
        self.content = b"{}"

    def json(self):
        return self.body


class FakeClient:
    """Records each Bot API call as (method, form, files). `refuse` lists methods Telegram answers ok=false to."""
    def __init__(self, refuse=()):
        self.calls = []
        self.refuse = set(refuse)

    async def post(self, url, json=None, data=None, files=None, **_):
        method = url.rsplit("/", 1)[-1]
        self.calls.append((method, dict(data or {}), files or {}))
        if method in self.refuse:
            return Reply({"ok": False, "description": "Bad Request: VOICE_MESSAGES_FORBIDDEN"})
        return Reply({"ok": True, "result": {"message_id": len(self.calls)}})


def send(path, client, opus=None):
    """bot.send_file(path) against `client`; `opus` replaces the ffmpeg step when given."""
    bot = tb.TelegramBot("tok", "1", None)
    real_client, real_opus = tb.httpx.AsyncClient, voice_note.as_opus

    class Ctx:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return client

        async def __aexit__(self, *a):
            return False

    async def fake_opus(_path):
        if isinstance(opus, Exception):
            raise opus
        return opus

    tb.httpx.AsyncClient = Ctx
    if opus is not None:
        voice_note.as_opus = fake_opus
    try:
        return asyncio.run(bot.send_file(str(path), "Nhắc anh dậy"))
    finally:
        tb.httpx.AsyncClient, voice_note.as_opus = real_client, real_opus


def ogg_page(granule: int, payload: bytes) -> bytes:
    """One Ogg page with the given granule position (checksum left zero: only the header fields are read)."""
    return (b"OggS" + b"\x00\x00" + granule.to_bytes(8, "little", signed=True) + b"\x00" * 8 + b"\x00" * 4
            + b"\x01" + bytes([len(payload)]) + payload)


# A fake Ogg Opus stream: OpusHead with a pre-skip of 312, then a last page 3 s and 312 samples in.
head = b"OpusHead" + b"\x01\x01" + (312).to_bytes(2, "little") + (48000).to_bytes(4, "little") + b"\x00\x00\x00"
FAKE_OPUS = ogg_page(0, head) + ogg_page(0, b"OpusTags") + ogg_page(3 * 48000 + 312, b"\x00" * 20)

# ---- which files count as a voice note ----
brain = Path(tempfile.mkdtemp(prefix="tg-voice-"))
(brain / "attachments" / "voice").mkdir(parents=True)
note = brain / "attachments" / "voice" / "voice-20261208-070000-001.mp3"
note.write_bytes(b"ID3fakeaudio")
(brain / "music").mkdir()
song = brain / "music" / "song.mp3"
song.write_bytes(b"ID3fakesong")

check("an mp3 in attachments/voice is a voice note", voice_note.is_voice_note(note))
check("an mp3 elsewhere is not", not voice_note.is_voice_note(song))
check("a file named like a note but outside attachments/voice is not",
      not voice_note.is_voice_note(brain / "voice" / "x.mp3"))
check("the rel_path make() returns is recognised", voice_note.is_voice_note("attachments/voice/voice-1.mp3"))

# ---- duration read from the Ogg pages ----
check("duration: last granule minus pre-skip, at 48 kHz", voice_note.opus_seconds(FAKE_OPUS) == 3,
      voice_note.opus_seconds(FAKE_OPUS))
check("duration rounds up a part second",
      voice_note.opus_seconds(ogg_page(0, head) + ogg_page(48000 + 312 + 1, b"x")) == 2)
check("not Ogg Opus: no duration", voice_note.opus_seconds(b"ID3fakeaudio") == 0)
check("empty bytes: no duration", voice_note.opus_seconds(b"") == 0)

# ---- what goes to Telegram ----
c = FakeClient()
ok, err = send(note, c, opus=FAKE_OPUS)
check("a voice note goes out with sendVoice only", ok and [x[0] for x in c.calls] == ["sendVoice"], (ok, err, c.calls))
method, form, files = c.calls[0]
check("the voice message carries the Opus bytes as .ogg",
      files.get("voice", (None,))[0].endswith(".ogg") and files["voice"][1] == FAKE_OPUS
      and files["voice"][2] == "audio/ogg", files)
check("the voice message keeps chat, caption and duration",
      form.get("chat_id") == "1" and form.get("caption") == "Nhắc anh dậy" and form.get("duration") == "3", form)

c = FakeClient()
ok, _ = send(note, c, opus=b"")
check("no ffmpeg: the mp3 goes with sendAudio as before", ok and [x[0] for x in c.calls] == ["sendAudio"], c.calls)

c = FakeClient()
ok, _ = send(note, c, opus=PermissionError("[WinError 32] voice.ogg is in use"))
check("the Opus step raising (temp folder locked or full): the mp3 still goes with sendAudio",
      ok and [x[0] for x in c.calls] == ["sendAudio"], c.calls)

c = FakeClient(refuse={"sendVoice"})
ok, _ = send(note, c, opus=FAKE_OPUS)
check("voice message refused (voice messages turned off): the mp3 follows with sendAudio",
      ok and [x[0] for x in c.calls] == ["sendVoice", "sendAudio"], c.calls)

c = FakeClient()
ok, _ = send(song, c, opus=FAKE_OPUS)
check("other audio stays a music file", ok and [x[0] for x in c.calls] == ["sendAudio"], c.calls)

# ---- the real ffmpeg step, where ffmpeg with libopus is installed (the Docker image and install.sh install it) ----
has_opus = False
if shutil.which("ffmpeg"):
    enc = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True).stdout
    has_opus = "libopus" in enc and "libmp3lame" in enc   # lame builds the sample mp3 below
if has_opus:
    real = brain / "attachments" / "voice" / "voice-real.mp3"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=2.5",
                    "-c:a", "libmp3lame", "-b:a", "64k", str(real)], check=True)
    opus = asyncio.run(voice_note.as_opus(real))
    check("ffmpeg turns the note into Ogg Opus", opus.startswith(b"OggS") and b"OpusHead" in opus, opus[:16])
    check("its duration reads back as 3 s (2.5 s rounded up)", voice_note.opus_seconds(opus) == 3,
          voice_note.opus_seconds(opus))
    check("an unreadable file gives no Opus, so the mp3 path takes over",
          asyncio.run(voice_note.as_opus(note)) == b"")
else:
    print("skip ffmpeg with libopus and libmp3lame not installed: the real conversion is not exercised here")

import tempfile as _tf  # noqa: E402
_real_td = _tf.TemporaryDirectory


def _locked(*a, **k):
    raise PermissionError("[WinError 32] the temp folder is locked")


_tf.TemporaryDirectory = _locked
try:
    check("the encoder itself never raises when the temp folder fails", voice_note._encode_opus(str(note)) == b""
          or not shutil.which("ffmpeg"))
finally:
    _tf.TemporaryDirectory = _real_td

shutil.rmtree(brain, ignore_errors=True)

# ---- source rules ----
for name in ("server/voice_note.py", "server/telegram_bot.py", "tests/python/test_telegram_voice_message.py"):
    s = (ROOT / name).read_text(encoding="utf-8")
    check(f"{name} has no long dash", chr(0x2014) not in s and chr(0x2013) not in s)

print()
print("FAIL" if fails else "PASS", f"({len(fails)} failed)")
sys.exit(1 if fails else 0)
