"""Voice notes: Javis records a short spoken message and attaches it to its answer (0.202.0).

Idea borrowed from OpenMausBot's voice notes. Some answers are better heard than read: a morning
summary to play while driving, a reminder read out to someone at home. The tool `javis_voice_note`
(bundled plugin `voice-note`) turns a short text into an mp3 in the brain's `attachments/voice/`,
and the answer embeds it; the dashboard draws an audio player (chat-render.js), Telegram and the
other channels send the file. The same text stays as the visible caption, so the chat is still
readable and searchable without playing anything.

Edge TTS (free, the app's default voice engine), picked by the language of the text unless a
voice is named. At most MAX_CHARS characters, the same limit OpenMausBot uses.

0.255.0: when ElevenLabs is the chosen voice (Settings > Voice) the note is spoken by it, so Javis
sounds the same in a note as in the chat. If ElevenLabs fails (quota, key revoked) the note falls
back to Edge rather than not being made.
"""
from __future__ import annotations

import os
import re
import time
from pathlib import Path

MAX_CHARS = 1000
VI_VOICE = "vi-VN-HoaiMyNeural"
DEFAULT_VOICE = "en-US-EmmaMultilingualNeural"
_VI_CHARS = re.compile(r"[ăâđêôơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]", re.I)
_VOICE_RE = re.compile(r"^[a-z]{2,3}-[A-Z]{2}-[A-Za-z]+Neural$")
_RATE_RE = re.compile(r"^[+-]\d{1,3}%$")
DEFAULT_RATE = "+0%"


def valid_edge_voice(voice) -> bool:
    """An Edge voice name, or "auto" (follow the language of the text)."""
    v = str(voice or "").strip()
    return v == "auto" or bool(_VOICE_RE.match(v))


def valid_rate(rate) -> bool:
    """An Edge speaking rate in its "+N%" / "-N%" form."""
    return bool(_RATE_RE.match(str(rate or "").strip()))


def _english(text: str) -> bool:
    """An English note that names a Vietnamese page or person is still English (2026-11-08)."""
    try:
        import phien_am
        return phien_am.is_english_text(text)
    except Exception:
        return False


def pick_voice(text: str, voice: str = "", chosen: str = "") -> str:
    """The voice the tool named, else the owner's Edge voice from Settings matched to the language
    of the note (owner, 2026-11-08): Vietnamese is read by a Vietnamese voice, English by a voice
    that speaks English, of the same gender as the one picked (phien_am.speech_plan). Nothing
    picked, or "auto": the language default."""
    v = str(voice or "").strip()
    if v and _VOICE_RE.match(v):
        return v
    c = str(chosen or "").strip()
    if c != "auto" and _VOICE_RE.match(c):
        try:
            import phien_am
            return phien_am.speech_plan(text, c)[1]
        except Exception:
            return c
    vi = bool(_VI_CHARS.search(text or "")) and not _english(text)
    if vi:
        return VI_VOICE
    return os.getenv("TTS_VOICE", "") or DEFAULT_VOICE


def spoken(text: str) -> str:
    """What the voice reads: markdown syntax and links dropped, the words kept."""
    t = re.sub(r"```.*?```", " ", str(text or ""), flags=re.S)
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", t)
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"[*_`#>|]+", " ", t)
    t = re.sub(r"https?://\S+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


async def make(vault_root: str, text: str, voice: str = "", synth=None) -> dict:
    """{ok, rel_path, voice, chars} or {ok: False, error}. `synth(text, voice) -> bytes` is injectable
    for tests; the default is Edge TTS."""
    if not vault_root:
        return {"ok": False, "error": "no brain for this turn"}
    words = spoken(text)
    if not words:
        return {"ok": False, "error": "empty text"}
    if len(words) > MAX_CHARS:
        return {"ok": False, "error": f"text longer than {MAX_CHARS} characters; shorten it"}
    v = pick_voice(words, voice, _chosen_edge_voice())
    if synth is None:
        synth = _chosen_synth()
    try:
        audio = await synth(words, v)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    if not audio:
        return {"ok": False, "error": "the voice engine returned no audio"}
    folder = Path(vault_root) / "attachments" / "voice"
    folder.mkdir(parents=True, exist_ok=True)
    name = time.strftime("voice-%Y%m%d-%H%M%S") + f"-{os.getpid() % 1000:03d}.mp3"
    path = folder / name
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(audio)
    os.replace(tmp, path)
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return {"ok": True, "rel_path": f"attachments/voice/{name}", "voice": v, "chars": len(words)}


# ---- Telegram voice messages (2026-12-08) ----
# Telegram shows a file as a voice message (waveform, playback speed, "Voice message" in the notification) only when it
# arrives through sendVoice as Ogg Opus. The mp3 sent through sendAudio landed as a music track with a file name, so a
# note read aloud looked like a downloaded song rather than a message from Javis.

OPUS_RATE = 48000       # Ogg Opus granule positions always count 48 kHz samples, whatever the input rate
OPUS_TIMEOUT_S = 60


def is_voice_note(path) -> bool:
    """Whether `path` is a note `make` wrote: an mp3 in a brain's attachments/voice/. Other audio (a song, a podcast
    the owner asked for) keeps going out as a music file."""
    p = Path(str(path or ""))
    return p.suffix.lower() == ".mp3" and p.parent.name == "voice" and p.parent.parent.name == "attachments"


def _encode_opus(src: str) -> bytes:
    """Blocking: `src` re-encoded by ffmpeg as mono Ogg Opus, b"" when ffmpeg is missing, lacks libopus or fails.

    Never raises: the temp folder can be full, read-only, or (Windows) locked by an antivirus during cleanup, and any
    of those must leave the caller free to send the mp3 instead of losing the note."""
    import shutil
    import subprocess
    import tempfile
    import winproc
    if not shutil.which("ffmpeg"):
        return b""
    try:
        with tempfile.TemporaryDirectory(prefix="javis-voice-", ignore_cleanup_errors=True) as d:
            dst = os.path.join(d, "voice.ogg")
            r = subprocess.run(
                ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", src, "-vn", "-map_metadata", "-1", "-ac", "1",
                 "-ar", str(OPUS_RATE), "-c:a", "libopus", "-b:a", "32k", "-application", "voip", dst],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=OPUS_TIMEOUT_S, creationflags=winproc.no_window())
            if r.returncode != 0 or not os.path.exists(dst):
                return b""
            with open(dst, "rb") as f:
                return f.read()
    except Exception as e:  # noqa: BLE001 - the caller falls back to the mp3
        import sys
        print(f"[voice note] Opus encoding failed: {type(e).__name__}: {e}", file=sys.stderr)
        return b""


async def as_opus(path) -> bytes:
    """The voice note at `path` as Ogg Opus, b"" when it cannot be made. ffmpeg runs in a worker thread so the event
    loop (every page, chat and bot) never waits on it."""
    import asyncio
    return await asyncio.to_thread(_encode_opus, str(path))


def opus_seconds(data: bytes) -> int:
    """Whole seconds of an Ogg Opus stream: the granule position of its last page minus the pre-skip in its OpusHead,
    at 48 kHz, rounded up. 0 when the bytes are not Ogg Opus, so the caller leaves the duration out."""
    head = data.find(b"OpusHead")
    last = data.rfind(b"OggS")
    if head < 0 or last < 0 or len(data) < head + 12 or len(data) < last + 14:
        return 0
    granule = int.from_bytes(data[last + 6:last + 14], "little", signed=True)
    samples = granule - int.from_bytes(data[head + 10:head + 12], "little")
    if samples <= 0:
        return 0
    return -(-samples // OPUS_RATE)


def _account_voice(key: str) -> str:
    """The acting account's own choice (user_prefs.py, 2026-12-15), "" for the owner or when it has none."""
    try:
        import identity
        import user_prefs
        uid = identity.acting_user()
        if not uid or uid == identity.OWNER_ID:
            return ""
        return str((user_prefs.get(uid).get("voice") or {}).get(key) or "")
    except Exception:  # noqa: BLE001
        return ""


def _chosen_edge_voice() -> str:
    """The Edge voice picked in Settings > Voice (0.298.0), "" when none or unreadable. An account other than the
    owner speaks with its own voice when it picked one."""
    own = _account_voice("edge_voice")
    if own:
        return own
    try:
        import config as cfgmod
        return str(((cfgmod.read_settings() or {}).get("voice") or {}).get("edge_voice") or "")
    except Exception:  # noqa: BLE001
        return ""


def chosen_rate() -> str:
    """The Edge speaking rate in settings `voice.rate` ("+50%"), DEFAULT_RATE when unset or not in Edge's
    "+N%" / "-N%" form (#2220): a bad value would make Edge refuse the note."""
    own = _account_voice("rate")
    if own and _RATE_RE.match(own):
        return own
    try:
        import config as cfgmod
        rate = str(((cfgmod.read_settings() or {}).get("voice") or {}).get("rate") or "").strip()
    except Exception:  # noqa: BLE001
        return DEFAULT_RATE
    return rate if _RATE_RE.match(rate) else DEFAULT_RATE


def _chosen_synth():
    """ElevenLabs when it is the chosen voice and has a key, else Edge."""
    try:
        import config as cfgmod
        import tts_eleven
        cfg = cfgmod.read_settings()
        if not tts_eleven.chosen(cfg):
            return _edge
    except Exception:  # noqa: BLE001
        return _edge

    async def eleven_then_edge(text: str, voice: str) -> bytes:
        try:
            return await tts_eleven.synth(text, cfg)
        except Exception as e:  # noqa: BLE001
            import sys
            print(f"[voice note] ElevenLabs failed ({type(e).__name__}), using Edge", file=sys.stderr)
            return await _edge(text, voice)

    return eleven_then_edge


async def _edge(text: str, voice: str) -> bytes:
    import edge_tts   # lazy: optional feature, kept off the startup path (see test_khoi_dong_nhe)
    try:
        import phien_am
        text, voice = phien_am.speech_plan(text, voice)
    except Exception:
        pass
    out = b""
    async for chunk in edge_tts.Communicate(text, voice, rate=chosen_rate()).stream():
        if chunk.get("type") == "audio":
            out += chunk.get("data") or b""
    return out
