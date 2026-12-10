"""#2220: a channel turn on Antigravity CLI or Grok Build sends the files it made (a voice note, an image).

    python tests/run.py channel_turn_files      (NO network, fake engines)

The Codex and Claude Code branches of `main._tg_answer_engine` gather the files a turn wrote or embedded
(`channel_context.collect_turn_files`) so Telegram and the other channels send them after the reply. The Antigravity CLI
and Grok Build branches returned `"files": []`, so a voice note made with `javis_voice_note` reached the brain's
attachments/voice/ and the stored reply, but never the owner's Telegram. Also guards that a voice note follows the
`voice.rate` saved in settings (voice_note._edge always spoke at "+0%").
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import sys
import tempfile
import types
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-turnfiles-")
os.environ["BRAINS_DIR"] = tempfile.mkdtemp(prefix="javis-turnfiles-brains-")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import fast_path_runtime  # noqa: E402
import main  # noqa: E402
import voice_note  # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else f"  [{str(detail)[:300]}]"))
    if not cond:
        _fails.append(name)


class _NoFastPath:
    def prepare(self, *a, **k):
        return fast_path_runtime.FastPathPlan("legacy", "test", "legacy")


main._FAST_PATH = _NoFastPath()
main._apply_antigravity_hub = lambda *a, **k: None
main._apply_grok_hub = lambda *a, **k: None
main._plan_account_apply = lambda *a, **k: "main"
ROOT_B = Path(main._brain_root("brain"))
(ROOT_B / "attachments").mkdir(parents=True, exist_ok=True)
(ROOT_B / "attachments" / "old.png").write_bytes(b"\x89PNG" + b"0" * 50)
os.utime(ROOT_B / "attachments" / "old.png", (1, 1))


class _FakeCli:
    """What the turn sees of AntigravityCLI / GrokCLI: the tool writes a voice note, the answer embeds it."""

    def __init__(self, name):
        self.name, self.session_id = name, "thread-1"

    def is_available(self):
        return True

    async def query(self, prompt):
        rel = f"attachments/voice/voice-{self.name}.mp3"
        yield {"type": "tool_call", "name": "javis_voice_note", "id": "1", "input": {"text": "xin chào"}}
        (ROOT_B / "attachments" / "voice").mkdir(parents=True, exist_ok=True)
        (ROOT_B / rel).write_bytes(b"ID3" + b"0" * 200)
        (ROOT_B / f"attachments/chart-{self.name}.png").write_bytes(b"\x89PNG" + b"0" * 50)
        yield {"type": "tool_result", "id": "1", "content": f"saved at {rel}"}
        yield {"type": "final", "content": (f"Dạ đây ạ.\n\n[🔊 Tin thoại]({rel})\n\nXin chào anh. "
                                            f"![biểu đồ](attachments/chart-{self.name}.png) Xem thêm ![cũ](attachments/old.png)")}


def turn(prov, key, bot=None):
    sess = {"last": None, "sent": set(), "or": None, key: _FakeCli(prov)}
    return asyncio.run(main._tg_answer_engine(
        "đọc cho anh nghe", {"chat_id": "1", "chat_type": "private"}, None, chat_id="1", sess=sess, brain="brain",
        mcfg={}, prov=prov, kind="cli", api_key="", api_model="m", bot=bot))


for prov, key in (("antigravity-cli", "antigravity"), ("grok-cli", "grok")):
    out = turn(prov, key)
    note = str((ROOT_B / f"attachments/voice/voice-{prov}.mp3").resolve())
    chart = str((ROOT_B / f"attachments/chart-{prov}.png").resolve())
    files = [str(Path(f).resolve()) for f in (out.get("files") or [])] if isinstance(out, dict) else []
    check(f"{prov}: the voice note and the image made this turn go out with the reply", files == [note, chart], out)
    check(f"{prov}: an old file the answer only names is not sent again",
          not any(f.endswith("old.png") for f in files), files)
    check(f"{prov}: the sent image's syntax leaves the text, the caption stays",
          isinstance(out, dict) and "chart-" not in out["text"] and "Xin chào anh" in out["text"], out)
    bot_out = turn(prov, key, bot={"id": "b1", "name": "Shop", "brain": "brain", "muc_quyen": "full",
                                   "agent": {"brain": "brain", "slug": "lan"}})
    check(f"{prov}: a dedicated bot at full sends no turn files (issue #1785)",
          not isinstance(bot_out, dict) or bot_out.get("files") == [], bot_out)

# ---- voice.rate from settings ----
_read = voice_note.__dict__.get("chosen_rate")
check("voice_note.chosen_rate exists", callable(_read))
import config as cfgmod  # noqa: E402

_orig = cfgmod.read_settings
said = []


class _Communicate:
    def __init__(self, text, voice, rate="+0%", **kw):
        said.append(rate)

    async def stream(self):
        yield {"type": "audio", "data": b"ID3x"}


sys.modules["edge_tts"] = types.SimpleNamespace(Communicate=_Communicate)
try:
    for saved, want in (("+50%", "+50%"), ("-20%", "-20%"), (None, "+0%"), ("fast", "+0%"), ("50%", "+0%"),
                        ("+50% ; x", "+0%"), (150, "+0%")):
        cfgmod.read_settings = lambda s=saved: {"voice": {} if s is None else {"rate": s}}
        said.clear()
        asyncio.run(voice_note._edge("xin chào", voice_note.VI_VOICE))
        check(f"voice.rate {saved!r}: Edge speaks at {want}", said == [want], said)
    cfgmod.read_settings = lambda: (_ for _ in ()).throw(OSError("unreadable"))
    said.clear()
    asyncio.run(voice_note._edge("xin chào", voice_note.VI_VOICE))
    check("unreadable settings: the note is still made at +0%", said == ["+0%"], said)
finally:
    cfgmod.read_settings = _orig

body = Path(__file__).read_text(encoding="utf-8")
check("no em or en dash in this file", chr(0x2014) not in body and chr(0x2013) not in body)

print()
if _fails:
    print(f"FAIL - test_channel_turn_files_agy_grok: {len(_fails)}: " + ", ".join(_fails))
    sys.exit(1)
print("OK - test_channel_turn_files_agy_grok: all pass")
