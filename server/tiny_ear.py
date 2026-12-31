"""On-device ear: speech to text on the machine Javis runs on, with tinyasr (Telegram's small speech models).

What it changes for dictation: the recording a browser sends to POST /stt is written down here, with no API key, no plan
and no quota. Until now that needed a Groq, OpenAI or Gemini key or a ChatGPT plan, and the only offline road was
Whisper (`local_stt`, about 1 GB, slow on a small VPS, so a last resort).

- OPTIONAL (`optional_tools`, card "Offline ear" in the list of software on this machine): about 40 MB for Vietnamese.
  Nothing is downloaded until the owner presses Install, and Remove puts everything back as it was.
- Once installed it goes FIRST for dictation (`voice_ear.order`); every other ear stays behind it, so a sentence it
  cannot hear still gets written down. Voice messages (Telegram, Zalo) use it where they used the offline Whisper: last.
- The engine is a small native library, one per system, packed in `third_party/tinyasr/native` (how it is built, licence:
  PROVENANCE.md there). The models come from tinyasr's own repository at one pinned commit, each checked by sha256
  (`third_party/tinyasr/manifest.json`).
- It runs in a SEPARATE process (`tiny_ear_worker/worker.py`) with a lower priority: memory goes back when it exits and a
  crash in native code never touches the server. Starting it costs about 0.3 seconds a sentence.
- One model knows a few languages and never guesses which one it hears. The worker asks tinyasr's language detector first;
  speech in a language this machine has no model for goes to the next ear instead of coming out as nonsense.

A machine tinyasr has no build for (Alpine, 32-bit, Windows on ARM) keeps the offline Whisper: `supported()`.
"""
from __future__ import annotations

import asyncio
import functools
import json
import os
import platform
import shutil
import sys
import uuid
from pathlib import Path
from typing import Optional

import lang_registry
import localefmt
import winproc
from config import STATE_DIR

ROOT = STATE_DIR / "tiny-ear"
MODEL_DIR = ROOT / "models"
PYLIB = ROOT / "pylib"          # PyAV, only on a machine without ffmpeg
TMP_DIR = ROOT / "tmp"
HOME = Path(__file__).resolve().parent.parent / "third_party" / "tinyasr"
WORKER = Path(__file__).resolve().parent / "tiny_ear_worker" / "worker.py"
VAD = "silero_vad.onnx"
LID = "tinylid.bin"
TIMEOUT = 180.0
INSTALL_TIMEOUT = 1200.0
MAX_THREADS = 4                 # more threads do not make one sentence faster
_ONE = asyncio.Lock()           # one recording at a time: two at once would starve a small VPS


@functools.lru_cache(maxsize=1)
def manifest() -> dict:
    return json.loads((HOME / "manifest.json").read_text(encoding="utf-8"))


def platform_key(system: str = "", machine: str = "") -> str:
    """"linux-x86_64", "windows-x86_64", "macos-arm64"...; "" for a processor no build exists for."""
    name = {"linux": "linux", "windows": "windows", "darwin": "macos"}.get((system or platform.system()).lower(), "")
    arch = {"amd64": "x86_64", "x86_64": "x86_64", "arm64": "arm64", "aarch64": "arm64"}.get(
        (machine or platform.machine()).lower(), "")
    return f"{name}-{arch}" if name and arch else ""


@functools.lru_cache(maxsize=1)
def _native() -> dict:
    """The manifest entry of this machine's library, {} when there is none that can load here."""
    entry = (manifest().get("native") or {}).get(platform_key()) or {}
    if not entry or sys.maxsize <= 2 ** 32 or not (HOME / "native" / entry["file"]).is_file():
        return {}
    if platform.system() == "Linux" and platform.libc_ver()[0] != "glibc":     # Alpine: built for glibc only
        return {}
    return entry


def supported() -> bool:
    try:
        return bool(_native())
    except (OSError, ValueError, KeyError):     # an incomplete checkout means "not here", never a broken page
        return False


# ---------------------------------------------------------------- languages and files

def _entry(code: str) -> dict:
    """{"code", "model"} of a reply or interface language, {} when tinyasr has no model for it."""
    known = manifest().get("languages") or {}
    return known.get(lang_registry.reply_code(code) or "") or {}


def owner_languages(cfg: dict) -> list:
    """Languages this Javis should hear: the pinned reply language, the interface language, and the registry's default
    language (its speakers often run the interface in English)."""
    loc = (cfg or {}).get("locale") or {}
    out = []
    for code in (loc.get("reply_lang"), loc.get("ui_lang"), lang_registry.MAC_DINH):
        code = lang_registry.reply_code(code or "")
        if code and code not in out and _entry(code):
            out.append(code)
    return out


def _all_codes() -> str:
    return ",".join(dict.fromkeys(e["code"] for e in manifest()["languages"].values()))


def _settings() -> dict:
    import config
    return config.read_settings()


def _on_disk(name: str) -> bool:
    return (MODEL_DIR / name).is_file()


def languages(cfg: dict, hint: Optional[str] = "") -> dict:
    """{tinyasr language code: model path} the worker may choose from. `hint`: the language the caller is sure of."""
    wanted = [hint] if hint and _entry(hint) else owner_languages(cfg)
    out = {}
    for code in wanted:
        e = _entry(code)
        if e and _on_disk(e["model"]):
            out[e["code"]] = str(MODEL_DIR / e["model"])
    return out


def needed_files(cfg: dict) -> list:
    """Manifest entries to download for the owner's languages, smallest first."""
    models = []
    for code in owner_languages(cfg):
        name = _entry(code)["model"]
        if name not in models:
            models.append(name)
    names = [VAD, LID] + models
    m = manifest()
    return [dict(m["files"][n], name=n, url=m["base_url"] + n + ".gz") for n in names]


def installed(cfg: Optional[dict] = None) -> bool:
    """At least one of the owner's languages can be heard now."""
    if not supported() or not _on_disk(VAD) or not _on_disk(LID):
        return False
    return bool(languages(_settings() if cfg is None else cfg))


def _missing(cfg: dict) -> list:
    return [f["name"] for f in needed_files(cfg) if not _on_disk(f["name"])]


def _mb(n: int) -> str:
    return f"{n / 1024 / 1024:.0f} MB"


# ---------------------------------------------------------------- the card (optional_tools)

def describe() -> dict:
    return {
        "id": "tiny_ear",
        "ten": localefmt.chu("Bộ nghe offline (tinyasr)", "Offline ear (tinyasr)"),
        "mo_ta": localefmt.chu(
            "Chép lời ngay trên máy này khi bạn bấm mic trong ô chat, không cần API key và không tốn hạn mức gói nào. "
            "Cài xong là Javis dùng bộ này trước, các bộ nghe khác đứng sau dự phòng. Nghe tiếng Việt tốt, từ tiếng "
            "Anh nói xen vào đôi khi viết sai. Tin thoại và video khách gửi vẫn do gói hoặc key đang có nghe trước.",
            "Writes down what you say on this machine when you press the mic in a chat box, with no API key and no plan "
            "quota. Once installed Javis uses it first and keeps the other ears as a fallback. It hears Vietnamese "
            "well; English words mixed into a sentence are sometimes misspelled. Voice messages and customers' videos "
            "are still heard by your plan or key first."),
        "dung_luong_uoc": _size_hint(),
    }


def _size_hint() -> str:
    try:
        return _mb(sum(f["gz_bytes"] for f in needed_files(_settings())))
    except (OSError, ValueError, KeyError):
        return ""


def _size(p: Path) -> int:
    n = 0
    try:
        for f in p.rglob("*"):
            if f.is_file():
                n += f.stat().st_size
    except OSError:
        pass
    return n


def status(d: dict, job: dict) -> dict:
    """Fill the card fields of `optional_tools.trang_thai` for this tool."""
    cfg = _settings()
    state, why = "chua_cai", localefmt.chu("Chưa cài.", "Not installed.")
    if job.get("dang_chay"):
        state, why = "dang_cai", localefmt.chu("Đang tải bộ nghe về.", "Downloading the ear.")
    elif installed(cfg) and not _missing(cfg):
        names = ", ".join(lang_registry.reply_info(c).native for c in owner_languages(cfg))
        state, why = "san_sang", localefmt.chu(f"Đang chép lời cho ô chat: {names}.", f"Writing down dictation: {names}.")
    elif ROOT.exists():
        why = localefmt.chu("Thiếu tệp cho ngôn ngữ đang dùng. Bấm cài lại, chỉ tải phần còn thiếu.",
                            "A file for your language is missing. Install again, only the missing part is downloaded.")
    here = ROOT.exists()
    d.update({"trang_thai": state, "ly_do": why, "go_duoc": state == "san_sang",
              "duong_dan": str(ROOT) if here else "", "dung_luong": _mb(_size(ROOT)) if here else ""})
    return d


# ---------------------------------------------------------------- the worker process

def _threads() -> int:
    """One core stays with the server. JAVIS_LOCAL_STT_THREADS overrides, as for the offline Whisper."""
    try:
        n = int(os.environ.get("JAVIS_LOCAL_STT_THREADS") or 0)
    except ValueError:
        n = 0
    return n if n > 0 else max(1, min(MAX_THREADS, (os.cpu_count() or 2) - 1))


def _worker_args() -> list:
    """Interpreter, worker, and the library. The library sits in a folder named after the pinned commit, so a Javis
    update that brings a newer tinyasr unpacks its own copy by itself."""
    entry = _native()
    lib = ROOT / "lib" / manifest()["commit"][:12] / entry["file"].removesuffix(".gz")
    return [sys.executable, "-s", str(WORKER), "--lib", str(lib), "--lib-gz", str(HOME / "native" / entry["file"]),
            "--lib-sha256", entry["sha256"], "--vad", str(MODEL_DIR / VAD), "--lid", str(MODEL_DIR / LID),
            "--pylib", str(PYLIB)]


def _env() -> dict:
    return dict(os.environ, PYTHONNOUSERSITE="1", PYTHONIOENCODING="utf-8")


def install_command() -> tuple:
    """(argv, cwd, env, timeout, error when Python cannot run) for `optional_tools._chay_tai`."""
    ROOT.mkdir(parents=True, exist_ok=True)
    return (_worker_args() + ["--install", "--model-dir", str(MODEL_DIR),
                              "--files", json.dumps(needed_files(_settings()))],
            str(ROOT), _env(), INSTALL_TIMEOUT,
            localefmt.chu("Không chạy được Python để cài bộ nghe.", "Python could not be run to install the ear."))


def remove() -> dict:
    if not ROOT.exists():
        return {"ok": False, "error": localefmt.chu("Bộ nghe này chưa được cài.", "This ear is not installed.")}
    shutil.rmtree(ROOT, ignore_errors=True)
    return {"ok": True}


def _last_json(out: str) -> dict:
    for line in reversed((out or "").splitlines()):
        if line.strip().startswith("{"):
            try:
                return json.loads(line)
            except ValueError:
                continue
    return {}


async def transcribe(data: bytes, file_name: str = "audio", lang: Optional[str] = None, hotwords: str = "",
                     cfg: Optional[dict] = None) -> dict:
    """Same contract as `stt.groq_nghe`: {"ok", "text", "model"} or {"ok": False, "ly_do", "noi_voi_javis"}."""
    import stt

    def failed(code, detail=""):
        return {"ok": False, "ly_do": code, "noi_voi_javis": stt.loi_thanh_dong(code, detail)}

    cfg = _settings() if cfg is None else cfg
    known = languages(cfg, lang) if installed(cfg) else {}
    if not known:
        return failed("thieu_key")
    if not data:
        return failed("rong", "file rỗng")
    src = TMP_DIR / (uuid.uuid4().hex + (os.path.splitext(str(file_name or ""))[1][:8] or ".bin"))
    try:
        TMP_DIR.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(src.write_bytes, data)
        async with _ONE:
            proc = await asyncio.create_subprocess_exec(
                *_worker_args(), "--languages", json.dumps(known), "--known", _all_codes(), "--threads", str(_threads()),
                "--hotwords", str(hotwords or ""), str(src),
                stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                cwd=str(ROOT), env=_env(), **winproc.kwargs_no_window())
            try:
                out, err = await asyncio.wait_for(proc.communicate(), TIMEOUT)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()
                return failed("loi", "bộ nghe trên máy chạy quá lâu")
        res = _last_json(out.decode("utf-8", "replace"))
        if not res.get("ok"):
            why = str(res.get("error") or err.decode("utf-8", "replace")[-200:] or f"mã {proc.returncode}")
            print(f"[stt tinyasr] {why}", file=sys.stderr)
            return failed("loi", why[:200])
        # Measures only, never the words.
        print(f"[stt tinyasr] {res.get('seconds')}s audio, {res.get('took')}s, lang={res.get('language')}", file=sys.stderr)
        text = stt.loc_ao_giac(str(res.get("text") or "").strip())
        if not text:
            return failed("khong_nghe_ro")
        return {"ok": True, "text": text, "model": "tinyasr"}
    except Exception as e:      # noqa: BLE001 - a broken ear must never cost the sentence
        print(f"[stt tinyasr] {type(e).__name__}: {e}", file=sys.stderr)
        return failed("loi", type(e).__name__)
    finally:
        src.unlink(missing_ok=True)
