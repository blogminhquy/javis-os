"""On-device ear: speech to text on the machine Javis runs on, with tinyasr (Telegram's small speech models).

What it changes for dictation: the recording a browser sends to POST /stt is written down here, with no API key, no plan
and no quota. Until now that needed a Groq, OpenAI or Gemini key or a ChatGPT plan, and the only offline road was
Whisper (`local_stt`, about 1 GB, slow on a small VPS, so a last resort).

- Part of the basic experience since 2026-12-31: `optional_tools.auto_install_ear` downloads it in the background (about
  40 MB for Vietnamese) where the interface is Vietnamese, and Remove on its card is an opt-out that stays. With another
  interface it waits for the Install button: its reader may speak a language this ear has no model for, and the detector
  names a short sentence of one too rarely (German, Japanese and Indonesian under a third of the time) to be put first
  unasked.
- It follows tinyasr: `.github/workflows/tinyasr-update.yml` builds and scores every new version and proposes it, a Javis
  update brings the new manifest, and the background download fetches what changed. Until that download is complete the
  machine keeps hearing with the version it has.
- Once installed it goes FIRST for dictation (`voice_ear.order`); every other ear stays behind it, so a sentence it
  cannot hear still gets written down. Voice messages (Telegram, Zalo) use it where they used the offline Whisper: last.
- The engine is a small native library, one per system, packed in `third_party/tinyasr/native` (how it is built, licence:
  PROVENANCE.md there). The models come from tinyasr's own repository at one pinned commit, each checked by sha256
  (`third_party/tinyasr/manifest.json`).
- It runs in a SEPARATE process (`tiny_ear_worker/worker.py`) with a lower priority: memory goes back when it exits and a
  crash in native code never touches the server. Starting it costs about 0.3 seconds a sentence.
- One model knows a few languages and never guesses which one it hears. The worker asks tinyasr's language detector first;
  speech in a language this machine has no model for goes to the next ear instead of coming out as nonsense.
- "Installed" means the worker finished an install that loaded every model (`READY`), never "the files are there": an
  install that stopped half way must not go in front of the ears that work.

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
READY = ROOT / "ready.json"     # the install in use: {"commit", "files": {name: sha256}}, written last by the worker
REMOVED = STATE_DIR / "tiny-ear-removed"    # outside ROOT, which Remove deletes: no automatic download after it
HOME = Path(__file__).resolve().parent.parent / "third_party" / "tinyasr"
WORKER = Path(__file__).resolve().parent / "tiny_ear_worker" / "worker.py"
VAD = "silero_vad.onnx"
LID = "tinylid.bin"
TIMEOUT = 180.0
INSTALL_TIMEOUT = 1200.0
MAX_THREADS = 4                 # more threads do not make one sentence faster
DECODER_BYTES = 35 * 1024 * 1024    # about what PyAV adds to the download on a machine without ffmpeg
# One recording at a time each: two at once would starve a small VPS, but a customer's long video must not keep the owner's
# dictation waiting.
_MESSAGE, _DICTATION = asyncio.Lock(), asyncio.Lock()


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


def _file_name(name: str, sha256: str) -> str:
    """Files of two versions lie side by side, so an update downloads while the old version keeps hearing."""
    return f"{sha256[:12]}-{name}"


def _in_use() -> dict:
    """The finished install: {"commit", "files"}; {"commit": "", "files": {}} when there is none."""
    try:
        found = json.loads(READY.read_text(encoding="utf-8"))
        return {"commit": str(found["commit"]), "files": dict(found["files"])}
    except (OSError, ValueError, KeyError, TypeError):
        return {"commit": "", "files": {}}


def _path(name: str) -> Optional[Path]:
    """Where `name` of the install in use lies, None when it has no such file."""
    sha256 = _in_use()["files"].get(name)
    path = MODEL_DIR / _file_name(name, str(sha256)) if sha256 else None
    return path if path and path.is_file() else None


def _current(name: str) -> bool:
    """Installed, and the very file the manifest of this Javis version wants."""
    return bool(_path(name)) and _in_use()["files"][name] == (manifest()["files"].get(name) or {}).get("sha256")


def _library(commit: str) -> Path:
    """Where the native library of one tinyasr version lies. Models are only ever heard with the library they came with."""
    return ROOT / "lib" / commit[:12] / _native()["file"].removesuffix(".gz")


def up_to_date(cfg: Optional[dict] = None) -> bool:
    """Nothing left to do: the install in use is of the version this Javis ships, with every language of the owner."""
    cfg = _settings() if cfg is None else cfg
    return installed(cfg) and _in_use()["commit"] == manifest()["commit"] and all(
        _current(f["name"]) for f in needed_files(cfg))


def languages(cfg: dict, hint: Optional[str] = "") -> dict:
    """{tinyasr language code: model path} the worker may choose from. `hint`: the language the caller is sure of; ignored
    when its model is not here."""
    def usable(codes):
        entries = [e for e in map(_entry, codes) if e and _path(e["model"])]
        return {e["code"]: str(_path(e["model"])) for e in entries}
    return (usable([hint]) if hint else {}) or usable(owner_languages(cfg))


def needed_files(cfg: dict) -> list:
    """Manifest entries to download for the owner's languages, smallest first."""
    models = []
    for code in owner_languages(cfg):
        name = _entry(code)["model"]
        if name not in models:
            models.append(name)
    names = [VAD, LID] + models
    m = manifest()
    return [dict(m["files"][n], name=n, url=m["base_url"] + n + ".gz", file=_file_name(n, m["files"][n]["sha256"]))
            for n in names]


def installed(cfg: Optional[dict] = None) -> bool:
    """At least one of the owner's languages can be heard now."""
    if not supported() or not _path(VAD) or not _path(LID):
        return False
    commit = _in_use()["commit"]
    if commit != manifest()["commit"] and not _library(commit).is_file():
        return False        # the worker can unpack only the library this Javis ships, not the one of an older version
    return bool(languages(_settings() if cfg is None else cfg))


def _mb(n: int) -> str:
    return f"{n / 1024 / 1024:.0f} MB"


# ---------------------------------------------------------------- the card (optional_tools)

def describe() -> dict:
    return {
        "id": "tiny_ear",
        "ten": localefmt.chu("Bộ nghe offline (tinyasr)", "Offline ear (tinyasr)"),
        "mo_ta": localefmt.chu(
            "Chép lời ngay trên máy này khi bạn bấm mic trong ô chat, không cần API key và không tốn hạn mức gói nào. "
            "Javis tự tải về và dùng bộ này trước, các bộ nghe khác đứng sau dự phòng. Nghe tiếng Việt tốt, từ tiếng "
            "Anh nói xen vào đôi khi viết sai. Tin thoại và video khách gửi vẫn do gói hoặc key đang có nghe trước.",
            "Writes down what you say on this machine when you press the mic in a chat box, with no API key and no plan "
            "quota. Once installed Javis uses it first and keeps the other ears as a fallback. It hears Vietnamese "
            "well; English words mixed into a sentence are sometimes misspelled. Voice messages and customers' videos "
            "are still heard by your plan or key first."),
        "dung_luong_uoc": _size_hint(),
    }


def _size_hint() -> str:
    try:
        size = _mb(sum(f["gz_bytes"] for f in needed_files(_settings())) + (0 if shutil.which("ffmpeg") else DECODER_BYTES))
        return localefmt.chu(f"khoảng {size}", f"about {size}")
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
    state, why, here = "chua_cai", "", ROOT.exists()    # the card says "not installed" and "installing" by itself
    if job.get("dang_chay"):
        state, here = "dang_cai", False
    elif installed(cfg):
        def names(codes):
            return ", ".join(lang_registry.reply_info(c).native for c in codes)
        mine = owner_languages(cfg)
        ready = [c for c in mine if _path(_entry(c)["model"])]
        state, why = "san_sang", localefmt.chu(f"Đang chép lời cho ô chat: {names(ready)}.",
                                               f"Writing down dictation: {names(ready)}.")
        rest = names(c for c in mine if c not in ready)
        if rest:
            why += " " + localefmt.chu(f"Javis sẽ tự tải thêm {rest}.", f"Javis will add {rest} by itself.")
        elif not up_to_date(cfg):
            why += " " + localefmt.chu("Có bản mới, Javis sẽ tự tải.", "There is a newer version, Javis will fetch it by itself.")
    d.update({"trang_thai": state, "ly_do": why, "go_duoc": here,
              "duong_dan": str(ROOT) if here else "", "dung_luong": _mb(_size(ROOT)) if here and state == "san_sang" else ""})
    return d


# ---------------------------------------------------------------- the worker process

def _threads() -> int:
    """One core stays with the server. JAVIS_LOCAL_STT_THREADS overrides, as for the offline Whisper."""
    try:
        n = int(os.environ.get("JAVIS_LOCAL_STT_THREADS") or 0)
    except ValueError:
        n = 0
    return n if n > 0 else max(1, min(MAX_THREADS, (os.cpu_count() or 2) - 1))


def _worker_args(lib: Path, vad: Path, lid: Path) -> list:
    """Interpreter, worker, and the library, which the worker unpacks into its folder when it is not there yet."""
    entry = _native()
    return [sys.executable, "-s", str(WORKER), "--lib", str(lib), "--lib-gz", str(HOME / "native" / entry["file"]),
            "--lib-sha256", entry["sha256"], "--vad", str(vad), "--lid", str(lid), "--pylib", str(PYLIB)]


def hear_command(known: dict, threads: int, hotwords: str, audio: Path) -> list:
    """One recording through the install in use."""
    return _worker_args(_library(_in_use()["commit"]), _path(VAD), _path(LID)) + [
        "--languages", json.dumps(known), "--known", _all_codes(), "--threads", str(threads), "--hotwords", hotwords,
        str(audio)]


def _env() -> dict:
    return dict(os.environ, PYTHONNOUSERSITE="1", PYTHONIOENCODING="utf-8")


def install_command() -> tuple:
    """(argv, cwd, env, timeout, error when Python cannot run) for `optional_tools._chay_tai`."""
    ROOT.mkdir(parents=True, exist_ok=True)
    files, commit = needed_files(_settings()), manifest()["commit"]
    path = {f["name"]: MODEL_DIR / f["file"] for f in files}
    return (_worker_args(_library(commit), path[VAD], path[LID]) + [
                "--install", "--model-dir", str(MODEL_DIR), "--ready", str(READY), "--commit", commit,
                "--files", json.dumps(files)],
            str(ROOT), _env(), INSTALL_TIMEOUT,
            localefmt.chu("Không chạy được Python để cài bộ nghe.", "Python could not be run to install the ear."))


def remove() -> dict:
    REMOVED.write_text("Remove was pressed\n", encoding="utf-8")
    if not ROOT.exists():
        return {"ok": False, "error": localefmt.chu("Bộ nghe này chưa được cài.", "This ear is not installed.")}
    READY.unlink(missing_ok=True)       # first, so no sentence starts on it while the folder goes
    shutil.rmtree(ROOT, ignore_errors=True)
    if ROOT.exists():                   # Windows keeps a file that is in use
        return {"ok": False, "error": localefmt.chu("Còn vài tệp đang được dùng, chờ một chút rồi bấm Cài và Gỡ lại.",
                                                    "Some files are in use. Wait a moment, then press Install and Remove again.")}
    return {"ok": True}


def _last_json(out: str) -> dict:
    for line in reversed((out or "").splitlines()):
        if line.strip().startswith("{"):
            try:
                return json.loads(line)
            except ValueError:
                continue
    return {}


async def _run_worker(argv: list) -> tuple:
    """(exit code, stdout, stderr) of one worker, which never outlives this call: a time limit or a page that went away
    cancels it here, and a process left behind would keep a core busy for nobody."""
    proc = await asyncio.create_subprocess_exec(
        *argv, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        cwd=str(ROOT), env=_env(), **winproc.kwargs_no_window())
    try:
        out, err = await proc.communicate()
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
    return proc.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")


async def _in_turn(argv: list, limit: float) -> tuple:
    """`_run_worker` when its turn comes. A dictation ends after `limit` seconds, the wait for its turn included, because a
    page is waiting. A customer's message waits as long as the queue is, and only its own work is limited."""
    if not limit:
        async with _MESSAGE:
            return await asyncio.wait_for(_run_worker(argv), TIMEOUT)

    async def turn():
        async with _DICTATION:
            return await _run_worker(argv)
    return await asyncio.wait_for(turn(), limit)


async def transcribe(data: bytes, file_name: str = "audio", lang: Optional[str] = None, hotwords: str = "",
                     cfg: Optional[dict] = None, limit: float = 0.0) -> dict:
    """Same contract as `stt.groq_nghe`: {"ok", "text", "model"} or {"ok": False, "ly_do", "noi_voi_javis"}.

    `limit`: seconds a page waits for this sentence, 0 for a voice message or a video (`_in_turn`). Past it the answer is
    "late", never "loi": dictate.js uploads the recording again after "loi", and it would only be late again."""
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
        try:
            code, out, err = await _in_turn(hear_command(known, _threads(), str(hotwords or ""), src), limit)
        except asyncio.TimeoutError:
            print(f"[stt tinyasr] stopped after {limit or TIMEOUT:.0f}s", file=sys.stderr)
            return dict(failed("loi", "bộ nghe trên máy chạy quá lâu"), ly_do="late" if limit else "loi")
        res = _last_json(out)
        if not res.get("ok"):
            why = str(res.get("error") or err[-200:] or f"mã {code}")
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
        try:
            src.unlink(missing_ok=True)
        except OSError:         # Windows: an antivirus may still hold it; the sentence was heard all the same
            pass
