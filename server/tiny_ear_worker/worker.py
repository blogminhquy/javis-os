"""The on-device ear's own process (tinyasr). Run by `server/tiny_ear.py`, never imported by the server.

Alone in its folder on purpose, like `offline_ear/worker.py`: Python puts the script's folder first on `sys.path`, and
`server/` holds modules whose names could shadow a library. Standard library only (plus httpx for the download and PyAV
where the machine has no ffmpeg).

Two modes; the LAST stdout line is the JSON result (install also prints plain progress lines):
  --install   download the files listed in --files, check their sha256, unpack them, load each model once, and only then
              write --ready: the server uses this ear when that file is there
  <audio>     transcribe one recording
A native library that crashes takes only this process with it.
"""
import argparse
import ctypes
import gzip
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import wave

RATE = 16000
# Silence put around the recording: the speech detector misses the first word of a clip that starts with it.
PAD_SECONDS = 0.5
PUSH_SAMPLES = 30 * RATE
ERR = 512
DECODER = "av>=12,<20"
# No console window flashing up on Windows (server/winproc.py says why; this process cannot import it).
NO_WINDOW = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
SURE = 0.9      # a language named with less than this is a guess (short clips, English words inside a sentence)


def say(**kw):
    print(json.dumps(kw, ensure_ascii=False), flush=True)


def be_nice():
    """Lower priority than the Javis server, so a long recording never makes the dashboard wait."""
    try:
        os.nice(10)
    except (AttributeError, OSError):
        pass


# ---------------------------------------------------------------- the native library

def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for piece in iter(lambda: f.read(1 << 20), b""):
            h.update(piece)
    return h.hexdigest()


def unpack(packed, target, sha256):
    """`packed` (.gz) unpacked to `target`; `sha256` is of the unpacked file."""
    part = f"{target}.{os.getpid()}.part"
    os.makedirs(os.path.dirname(target), exist_ok=True)
    try:
        with gzip.open(packed, "rb") as src, open(part, "wb") as out:
            shutil.copyfileobj(src, out, 1 << 20)
        if sha256_of(part) != sha256:
            raise RuntimeError(f"{os.path.basename(target)}: wrong checksum")
        os.replace(part, target)
    finally:
        if os.path.exists(part):
            os.unlink(part)


def bind(path):
    """The functions of include/tinyasr.h and include/tinylid.h this file calls."""
    lib = ctypes.CDLL(path)
    ptr, text, size, u32 = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_uint32
    for name, result, args in (
        ("tinyasr_load_file", ptr, [text, text, text, size]),
        ("tinyasr_set_threads", None, [ptr, u32]),
        ("tinyasr_file_new", ptr, [ptr, text, u32, text, size]),
        ("tinyasr_file_set_context", None, [ptr, text, text, text, ctypes.c_float]),
        ("tinyasr_file_push", None, [ptr, ptr, size]),
        ("tinyasr_file_finish", None, [ptr]),
        ("tinyasr_file_next", text, [ptr]),
        ("tinyasr_file_free", None, [ptr]),
        ("tinyasr_free", None, [ptr]),
        ("tinylid_load", ptr, [text, size]),
        ("tinylid_set_vad", ctypes.c_int32, [ptr, text, size]),
        ("tinylid_detect", ctypes.c_int32, [ptr, ptr, size, text, text, size, ctypes.POINTER(ctypes.c_float)]),
        ("tinylid_free", None, [ptr]),
    ):
        fn = getattr(lib, name)
        fn.restype, fn.argtypes = result, args
    return lib


def fs_path(path):
    """A path as the C API wants it: UTF-8, on Windows too (Rust reads it as UTF-8)."""
    return os.path.abspath(path).encode("utf-8")


def load_model(lib, model, vad, threads):
    err = ctypes.create_string_buffer(ERR)
    models = lib.tinyasr_load_file(fs_path(model), fs_path(vad), err, ERR)
    if not models:
        raise RuntimeError("model: " + err.value.decode("utf-8", "replace"))
    lib.tinyasr_set_threads(models, max(1, threads))
    return models


# ---------------------------------------------------------------- audio

def _plain_wav(path):
    """16 kHz mono 16-bit WAV read without any decoder, or None for everything else."""
    try:
        with wave.open(path, "rb") as w:
            if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (RATE, 1, 2):
                return None
            raw = w.readframes(w.getnframes())
    except (wave.Error, EOFError):
        return None
    ints = memoryview(raw[:len(raw) // 2 * 2]).cast("h")
    return (ctypes.c_float * len(ints))(*(v / 32768.0 for v in ints))


def _ffmpeg(path):
    run = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", path, "-vn", "-ac", "1", "-ar", str(RATE),
                          "-f", "f32le", "-"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, **NO_WINDOW)
    if run.returncode != 0 and not run.stdout:
        raise RuntimeError("ffmpeg: " + run.stderr.decode("utf-8", "replace").strip()[-160:])
    return run.stdout


def _pyav(path, pylib):
    sys.path.insert(0, pylib)
    import av
    out = bytearray()
    with av.open(path) as box:
        fit = av.AudioResampler(format="flt", layout="mono", rate=RATE)
        frames = box.decode(audio=0)
        for frame in frames:
            for piece in fit.resample(frame):
                out += bytes(piece.planes[0])[:piece.samples * 4]
        for piece in fit.resample(None):
            out += bytes(piece.planes[0])[:piece.samples * 4]
    return bytes(out)


def read_audio(path, pylib):
    """(float array of 16 kHz mono samples with PAD_SECONDS of silence on both sides, seconds of real audio)."""
    plain = _plain_wav(path)
    if plain is not None:
        raw = bytes(plain)
    elif shutil.which("ffmpeg"):
        raw = _ffmpeg(path)
    else:
        raw = _pyav(path, pylib)
    raw = raw[:len(raw) // 4 * 4]
    pad = bytes(int(PAD_SECONDS * RATE) * 4)
    whole = pad + raw + pad
    return (ctypes.c_float * (len(whole) // 4)).from_buffer_copy(whole), len(raw) / 4 / RATE


# ---------------------------------------------------------------- hearing

def join_words(words):
    """tinyasr's words as one text. `join`: no space before this piece (Chinese, Japanese, punctuation)."""
    out = ""
    for w in words:
        piece = str(w.get("text") or "")
        out += piece if w.get("join") or not out else " " + piece
    return " ".join(out.split())


def pick_language(lib, lid, vad, audio, mine, known):
    """The code among `mine` (languages with a model here) to hear the recording in, or "" when it is clearly spoken in
    another language of `known`: a wrong model would write nonsense, the next ear can do better."""
    with open(lid, "rb") as f:
        model = f.read()
    with open(vad, "rb") as f:
        speech = f.read()
    m = lib.tinylid_load(model, len(model))
    if not m:
        raise RuntimeError("language model: not readable")

    def ask(candidates):
        code, p = ctypes.create_string_buffer(32), ctypes.c_float()
        got = lib.tinylid_detect(m, audio, len(audio), ",".join(candidates).encode("utf-8"), code, 32, ctypes.byref(p))
        return (code.value.decode("utf-8"), p.value) if got == 1 else ("", 0.0)

    try:
        lib.tinylid_set_vad(m, speech, len(speech))
        code, p = ask(known or mine)
        # Every model was taught with English in it, so an English sentence stays here.
        if code and code not in mine and p >= SURE and code != "en":
            return ""
        return code if code in mine else ask(mine)[0] or mine[0]
    finally:
        lib.tinylid_free(m)


def hear(lib, models, audio, lang, hotwords):
    err = ctypes.create_string_buffer(ERR)
    f = lib.tinyasr_file_new(models, lang.encode(), 0, err, ERR)
    if not f:
        raise RuntimeError("language: " + err.value.decode("utf-8", "replace"))
    words = []

    def drain():
        while True:
            got = lib.tinyasr_file_next(f)
            if got is None:
                return
            words.extend(json.loads(got.decode("utf-8")))

    try:
        if hotwords:
            lib.tinyasr_file_set_context(f, hotwords.encode("utf-8"), None, None, 0.0)
        for at in range(0, len(audio), PUSH_SAMPLES):
            n = min(PUSH_SAMPLES, len(audio) - at)
            lib.tinyasr_file_push(f, ctypes.byref(audio, at * 4), n)
            drain()
        lib.tinyasr_file_finish(f)
        drain()
    finally:
        lib.tinyasr_file_free(f)
    return join_words(words)


def transcribe(a):
    be_nice()
    languages = json.loads(a.languages)          # {code: model file}
    audio, seconds = read_audio(a.audio, a.pylib)
    began = time.monotonic()
    lib = bind(a.lib)
    code = pick_language(lib, a.lid, a.vad, audio, list(languages), [c for c in a.known.split(",") if c])
    if not code:
        say(ok=False, error="spoken in a language without a model here")
        return 1
    models = load_model(lib, languages[code], a.vad, a.threads)
    text = hear(lib, models, audio, code, a.hotwords)
    say(ok=True, text=text, language=code, seconds=round(seconds, 1), took=round(time.monotonic() - began, 2))
    return 0


# ---------------------------------------------------------------- install

def download(url, target, sha256, name):
    """`url` to `target` with a progress line every 10%. `sha256` is of the downloaded file."""
    import httpx     # not urllib: the python.org build for macOS has no certificates of its own, httpx carries certifi
    h, done, shown = hashlib.sha256(), 0, -1
    with httpx.stream("GET", url, follow_redirects=True, timeout=60) as r:
        r.raise_for_status()
        total = int(r.headers.get("content-length") or 0)
        with open(target, "wb") as f:
            for piece in r.iter_bytes(1 << 16):
                f.write(piece)
                h.update(piece)
                done += len(piece)
                tenth = done * 10 // total if total else 0
                if tenth != shown:
                    shown = tenth
                    print(f"Downloading {name}: {min(100, tenth * 10)}%", flush=True)
    if h.hexdigest() != sha256:
        raise RuntimeError(f"{name}: wrong checksum")


def fetch(item, folder):
    """One entry of --files: {"name", "file", "url", "gz_sha256", "sha256"}. Kept when the right file is already there."""
    target = os.path.join(folder, item["file"])
    if os.path.exists(target) and sha256_of(target) == item["sha256"]:
        return target
    os.makedirs(folder, exist_ok=True)
    packed = f"{target}.{os.getpid()}.gz.part"       # two Javis on one state folder must not write into one file
    try:
        download(item["url"], packed, item["gz_sha256"], item["name"])
        unpack(packed, target, item["sha256"])
    finally:
        if os.path.exists(packed):
            os.unlink(packed)
    return target


def drop(folder, keep):
    """Delete the files of `folder` that are not in `keep`, except a download another Javis is writing right now."""
    if not os.path.isdir(folder):
        return
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        try:
            if name not in keep and not (name.endswith(".part") and os.path.getmtime(path) > time.time() - 3600):
                os.unlink(path)
        except OSError:
            pass


def sweep(a, files):
    """What an older version left behind. Only after --ready names the new one; a file in use on Windows stays until next
    time."""
    drop(a.model_dir, {item["file"] for item in files})
    mine = os.path.dirname(os.path.abspath(a.lib))
    for name in os.listdir(os.path.dirname(mine)):
        if name != os.path.basename(mine):
            shutil.rmtree(os.path.join(os.path.dirname(mine), name), ignore_errors=True)


def install(a):
    be_nice()
    files = json.loads(a.files)
    # A download that was killed (time limit, server stopped) left its half file: without this they pile up.
    drop(a.model_dir, {n for n in os.listdir(a.model_dir) if not n.endswith(".part")} if os.path.isdir(a.model_dir) else ())
    for item in files:
        fetch(item, a.model_dir)
    if not shutil.which("ffmpeg"):
        print("Installing the audio decoder ...", flush=True)
        code = subprocess.call([sys.executable, "-m", "pip", "install", "--no-cache-dir", "--disable-pip-version-check",
                                "--upgrade", "--only-binary", ":all:", "--target", a.pylib, DECODER],
                               **NO_WINDOW)
        if code != 0:
            say(ok=False, error=f"pip exited with code {code}")
            return 1
        sys.path.insert(0, a.pylib)
        import av  # noqa: F401 - a decoder that does not load here fails the install, not the first sentence
    # Loading each model once is the check that this processor and system can run it.
    lib = bind(a.lib)
    for item in files:
        if item["name"].endswith(".tzf"):
            lib.tinyasr_free(load_model(lib, os.path.join(a.model_dir, item["file"]), a.vad, 1))
    with open(a.ready + ".part", "w", encoding="utf-8") as f:
        f.write(a.note)
    os.replace(a.ready + ".part", a.ready)
    sweep(a, files)
    say(ok=True)
    return 0


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--lib", required=True, help="the native library; unpacked from --lib-gz when missing")
    p.add_argument("--lib-gz", required=True)
    p.add_argument("--lib-sha256", required=True)
    p.add_argument("--vad", required=True)
    p.add_argument("--lid", required=True)
    p.add_argument("--pylib", required=True)
    p.add_argument("--install", action="store_true")
    p.add_argument("--files", default="[]")
    p.add_argument("--model-dir", default="")
    p.add_argument("--ready", default="", help="file written when everything above worked")
    p.add_argument("--note", default="", help="what --ready says")
    p.add_argument("--languages", default="{}", help="JSON: language code -> model file on this machine")
    p.add_argument("--known", default="", help="every language code tinyasr has a model for, comma separated")
    p.add_argument("--hotwords", default="")
    p.add_argument("--threads", type=int, default=1)
    p.add_argument("audio", nargs="?")
    a = p.parse_args(argv)
    try:
        if not os.path.exists(a.lib) or a.install and sha256_of(a.lib) != a.lib_sha256:     # Install repairs it
            unpack(a.lib_gz, a.lib, a.lib_sha256)
        return install(a) if a.install else transcribe(a)
    except Exception as e:      # noqa: BLE001 - the caller reads the JSON line, not a traceback
        say(ok=False, error=f"{type(e).__name__}: {e}"[:300])
        return 1


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    sys.exit(main())
