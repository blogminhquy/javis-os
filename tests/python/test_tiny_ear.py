"""The offline ear on tinyasr (server/tiny_ear.py): dictation written down on the machine Javis runs on.

    python tests/run.py tiny_ear      (no network: models and the native library's answers are faked)

Whether the real library hears real speech is checked on every system by .github/workflows/tinyasr-native.yml
(tools/tiny_ear_check.py), because that needs a 40 MB download. Locked here:
  - what ships: one library per system, each with the sha256 the manifest promises, and it loads;
  - nothing changes until the owner installs it; then it hears dictation first, every other ear stays behind it;
  - Remove brings the old order back; a machine without a build keeps the offline Whisper;
  - speech in a language this machine has no model for goes to the next ear.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import ctypes
import gzip
import hashlib
import http.server
import importlib.util
import json
import os
import sys
import tempfile
import threading
import wave
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-tiny-ear-")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import main  # noqa: E402
import optional_tools as ot  # noqa: E402
import stt  # noqa: E402
import tiny_ear  # noqa: E402
import voice_ear  # noqa: E402

spec = importlib.util.spec_from_file_location("tiny_ear_worker_under_test", tiny_ear.WORKER)
worker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra)[:400] + "]") if extra and not cond else ""))
    if not cond:
        _fails.append(name)


def run(coro):
    return asyncio.run(coro)


def refuses(fn, *args):
    try:
        fn(*args)
    except Exception as e:  # noqa: BLE001
        return str(e) or type(e).__name__
    return ""


# ============================================================
# 1. What ships in third_party/tinyasr
# ============================================================
m = tiny_ear.manifest()
SYSTEMS = ("linux-arm64", "linux-x86_64", "macos-arm64", "macos-x86_64", "windows-x86_64")
check("one library for every system Javis is installed on", tuple(sorted(m["native"])) == SYSTEMS, sorted(m["native"]))
MAGIC = {"so": b"\x7fELF", "dylib": b"\xcf\xfa\xed\xfe", "dll": b"MZ"}
for key, entry in sorted(m["native"].items()):
    raw = gzip.decompress((tiny_ear.HOME / "native" / entry["file"]).read_bytes())
    check(f"CANARY: {key}: the file is the one the manifest promises",
          hashlib.sha256(raw).hexdigest() == entry["sha256"] and entry["file"].startswith(key + ".")
          and raw.startswith(MAGIC[entry["file"].split(".")[1]]), entry)
check("no library lies there that the manifest does not know",
      sorted(p.name for p in (tiny_ear.HOME / "native").iterdir()) == sorted(e["file"] for e in m["native"].values()))
check("models come from one pinned commit, never from a branch", len(m["commit"]) == 40 and f"/{m['commit']}/" in m["base_url"])
check("every language has a model with a checksum",
      all(e["model"] in m["files"] and e["code"] for e in m["languages"].values()) and "vi" in m["languages"])
check("both checksums of every file are there",
      all(len(f["sha256"]) == 64 and len(f["gz_sha256"]) == 64 and f["gz_bytes"] > 0 for f in m["files"].values()))

for system, machine, want in (("Linux", "x86_64", "linux-x86_64"), ("Linux", "aarch64", "linux-arm64"),
                              ("Darwin", "arm64", "macos-arm64"), ("Darwin", "x86_64", "macos-x86_64"),
                              ("Windows", "AMD64", "windows-x86_64"), ("Linux", "armv7l", ""), ("FreeBSD", "amd64", "")):
    check(f"{system} {machine} -> {want or 'no build'}", tiny_ear.platform_key(system, machine) == want)
check("this test machine has a build", tiny_ear.supported())

# ============================================================
# 2. Languages and what gets downloaded
# ============================================================
check("a Javis with nothing set hears Vietnamese", tiny_ear.owner_languages({}) == ["vi"])
cfg = {"locale": {"reply_lang": "ja", "ui_lang": "en"}}
check("the reply language first, then the interface, Vietnamese always", tiny_ear.owner_languages(cfg) == ["ja", "en", "vi"])
check("a language tinyasr does not know is left out",
      tiny_ear.owner_languages({"locale": {"reply_lang": "auto", "ui_lang": "tl"}}) == ["vi"])
names = [f["name"] for f in tiny_ear.needed_files({})]
check("Vietnamese only: the two detectors and one model", names == [tiny_ear.VAD, tiny_ear.LID, "vi.tzf"], names)
check("about 40 MB, not the 1 GB of Whisper", 20e6 < sum(f["gz_bytes"] for f in tiny_ear.needed_files({})) < 60e6)
names = [f["name"] for f in tiny_ear.needed_files({"locale": {"reply_lang": "id", "ui_lang": "ms"}})]
check("two languages in one model are downloaded once", names.count("id-ms.tzf") == 1, names)

# ============================================================
# 3. Not installed: nothing changes
# ============================================================
KEYS = {"model": {"groq_api_key": "gsk_test", "openai_api_key": "sk-test"}, "voice": {}}
check("CANARY: not installed, the ears are what they were", voice_ear.order(KEYS, "groq") == ["groq", "openai"],
      voice_ear.order(KEYS, "groq"))
check("not installed and no key: still no ear", voice_ear.select_ear({"model": {}, "voice": {}})["provider"] == "")
check("not installed: transcribe hands over", run(tiny_ear.transcribe(b"x", "a.webm"))["ly_do"] == "thieu_key")
ids = [d["id"] for d in ot.danh_sach()]
check("CANARY: the list of software offers it, and the 1 GB Whisper no longer", "tiny_ear" in ids and "local_ear" not in ids, ids)
card = ot.trang_thai("tiny_ear")
check("the card: not installed, with the size of the download", card["trang_thai"] == "chua_cai"
      and card["dung_luong_uoc"].endswith(" MB") and not card.get("go_duoc"), card)
argv, cwd, env, limit, _ = ot._lenh_cai("tiny_ear")
check("Install runs the worker into the state folder", "--install" in argv and str(tiny_ear.MODEL_DIR) in argv
      and argv[2] == str(tiny_ear.WORKER) and cwd == str(tiny_ear.ROOT), argv)
check("the worker sits alone in its folder (no server module can shadow a library)",
      sorted(p.name for p in tiny_ear.WORKER.parent.iterdir() if p.suffix == ".py") == ["worker.py"])

# ============================================================
# 4. Installed: first for dictation, the others behind it
# ============================================================
tiny_ear.MODEL_DIR.mkdir(parents=True, exist_ok=True)
for name in (tiny_ear.VAD, tiny_ear.LID):
    (tiny_ear.MODEL_DIR / name).write_bytes(b"x")
check("without the language model it is not installed", not tiny_ear.installed({}))
check("the card says a file is missing", "chua_cai" == ot.trang_thai("tiny_ear")["trang_thai"]
      and ot.trang_thai("tiny_ear")["ly_do"] != card["ly_do"])
(tiny_ear.MODEL_DIR / "vi.tzf").write_bytes(b"x")
check("with it, installed", tiny_ear.installed({}))
card = ot.trang_thai("tiny_ear")
check("the card: ready, can be removed", card["trang_thai"] == "san_sang" and card.get("go_duoc"), card)
check("CANARY: installed, it hears dictation first, before the main brain's own vendor",
      voice_ear.order(KEYS, "groq") == ["tinyasr", "groq", "openai"], voice_ear.order(KEYS, "groq"))
r = voice_ear.select_ear({"model": {}, "voice": {}})
check("installed and no key at all: the mic has an ear", r["provider"] == "tinyasr" and r["kind"] == "upload"
      and r["reason"] == voice_ear.REASON_ON_DEVICE, r)
check("an ear the owner chose by hand still goes first",
      voice_ear.order({"model": KEYS["model"], "voice": {"ear": "groq"}})[0] == "groq")
check("the ear switched off stays off", voice_ear.order({"model": KEYS["model"], "voice": {"ear": "off"}}) == [])

HEARD = []


def fake_worker(code):
    """The real tiny_ear.transcribe with a stand-in for the worker process."""
    path = Path(tempfile.mkdtemp()) / "worker.py"
    path.write_text("import json, sys\n" + code, encoding="utf-8")
    tiny_ear.WORKER = path


real_worker = tiny_ear.WORKER
fake_worker("a = sys.argv\nprint('noise')\n"
            "print(json.dumps({'ok': True, 'text': ' mở ' + a[a.index('--hotwords') + 1] + ' ', 'language': 'vi',"
            " 'seconds': 1, 'took': 0.1, 'argv': a[1:]}, ensure_ascii=False))\n")
r = run(tiny_ear.transcribe(b"audio", "voice.webm", "vi", "Facebook"))
check("the words of the worker, with Javis's word list handed to it", r == {"ok": True, "text": "mở Facebook", "model": "tinyasr"}, r)
check("the recording is deleted right after", not list(tiny_ear.TMP_DIR.glob("*")))
check("an empty recording is not sent", run(tiny_ear.transcribe(b"", "voice.webm"))["ly_do"] == "rong")

_groq = stt.groq_nghe


async def fake_groq(data, name, key, model="", lang=None, hotwords=""):
    HEARD.append("groq")
    return {"ok": True, "text": "bật đèn phòng khách", "model": "whisper"}

stt.groq_nghe = fake_groq
sel = voice_ear.select_ear(KEYS, "groq")
r = run(voice_ear.transcribe_upload(KEYS, b"audio", "voice.webm", "vi", provider=sel["provider"], fallbacks=sel["fallbacks"]))
check("CANARY: a dictated sentence is written down on the machine, no key used", r.get("ok") and r["model"] == "tinyasr"
      and not HEARD, (r, HEARD))
for why, code in (("a crash in native code", "import os\nos._exit(134)\n"),
                  ("a language without a model here", "print(json.dumps({'ok': False, 'error': 'other language'}))\nsys.exit(1)\n"),
                  ("a model file that does not load", "print(json.dumps({'ok': False, 'error': 'model: bad'}))\nsys.exit(1)\n")):
    HEARD.clear()
    fake_worker(code)
    r = run(voice_ear.transcribe_upload(KEYS, b"audio", "voice.webm", "vi", provider=sel["provider"], fallbacks=sel["fallbacks"]))
    check(f"CANARY: {why}: the next ear hears the sentence", r.get("text") == "bật đèn phòng khách" and HEARD == ["groq"], (r, HEARD))
tiny_ear.TIMEOUT, limit = 0.5, tiny_ear.TIMEOUT
fake_worker("import time\ntime.sleep(30)\n")
r = run(tiny_ear.transcribe(b"audio", "voice.webm", "vi"))
check("a worker that hangs is stopped", r.get("ly_do") == "loi", r)
tiny_ear.TIMEOUT = limit
stt.groq_nghe = _groq

# Voice messages: a plan or key first, this ear last, where the offline Whisper was.
GOT = {}


async def fake_listen_any(data, name, keys, **kw):
    GOT.update(kw)
    return {"ok": False, "ly_do": "loi"}

_listen, stt.listen_any = stt.listen_any, fake_listen_any
fake_worker("print(json.dumps({'ok': True, 'text': 'alo shop', 'language': 'vi'}))\n")
run(main._stt_nghe(b"x", "voice.ogg"))
check("voice messages: not in the order, but the last resort", "tinyasr" not in GOT["order"] and GOT["local"], GOT)
r = run(GOT["local"](b"x", "voice.ogg", "vi"))
check("and that last resort is this ear", r.get("model") == "tinyasr" and r.get("text") == "alo shop", r)
stt.listen_any = _listen
tiny_ear.WORKER = real_worker

# ============================================================
# 5. Where the light ear has no build, Whisper stays
# ============================================================
_native = tiny_ear._native
tiny_ear._native = lambda: {}
ids = [d["id"] for d in ot.danh_sach()]
check("CANARY: no build for this machine -> the offline Whisper is still offered", "local_ear" in ids and "tiny_ear" not in ids, ids)
check("and the order is what it was", voice_ear.order(KEYS, "groq") == ["groq", "openai"])
tiny_ear._native = _native
import local_stt  # noqa: E402
local_stt.ROOT.mkdir(parents=True)
ids = [d["id"] for d in ot.danh_sach()]
check("a Whisper installed earlier keeps its card, so it can be removed", "local_ear" in ids and "tiny_ear" in ids, ids)
local_stt.ROOT.rmdir()

# ============================================================
# 6. The worker
# ============================================================
check("words are joined with spaces, except where the language has none",
      worker.join_words([{"text": "Xin"}, {"text": "chào"}, {"text": ".", "join": True}]) == "Xin chào."
      and worker.join_words([{"text": "你"}, {"text": "好", "join": True}]) == "你好" and worker.join_words([]) == "")

tmp = Path(tempfile.mkdtemp())
with wave.open(str(tmp / "a.wav"), "wb") as w:
    w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
    w.writeframes(b"\x00\x40" * 16000)
audio, seconds = worker.read_audio(str(tmp / "a.wav"), "")
pad = int(worker.PAD_SECONDS * 16000)
check("CANARY: silence is put around the recording (the first word was lost without it)",
      seconds == 1.0 and len(audio) == 16000 + 2 * pad and audio[0] == 0 and audio[pad] == 0.5 and audio[-1] == 0)


class FakeLib:
    """tinyasr's C functions as Python: `heard` = the language the detector names, with its probability."""

    def __init__(self, heard=("vi", 0.99)):
        self.heard, self.context, self.pushed, self.asked, self.waiting = heard, None, [], [], []

    def tinylid_load(self, data, size):
        return 1

    def tinylid_set_vad(self, *a):
        return 1

    def tinylid_free(self, m):
        pass

    def tinylid_detect(self, m, audio, n, codes, out, size, p):
        codes = codes.decode().split(",")
        self.asked.append(codes)
        out.value = (self.heard[0] if self.heard[0] in codes else codes[0]).encode()
        ctypes.cast(p, ctypes.POINTER(ctypes.c_float))[0] = self.heard[1]
        return 1

    def tinyasr_file_new(self, models, lang, flags, err, size):
        return 1

    def tinyasr_file_set_context(self, f, text, *a):
        self.context = text.decode("utf-8")

    def tinyasr_file_push(self, f, at, n):
        self.pushed.append(n)
        self.waiting.append([{"text": "phần"}, {"text": str(len(self.pushed))}])

    def tinyasr_file_finish(self, f):
        self.waiting.append([{"text": "hết"}])

    def tinyasr_file_next(self, f):
        return json.dumps(self.waiting.pop(0)).encode("utf-8") if self.waiting else None

    def tinyasr_file_free(self, f):
        pass


for n in ("lid", "vad"):
    (tmp / n).write_bytes(b"x")


def language(heard, mine=("vi",), known=("vi", "en", "ja", "fr")):
    return worker.pick_language(FakeLib(heard), str(tmp / "lid"), str(tmp / "vad"), audio, list(mine), list(known))


check("Vietnamese is heard as Vietnamese", language(("vi", 0.98)) == "vi")
check("CANARY: Japanese on a machine with only Vietnamese goes to the next ear", language(("ja", 0.97)) == "")
check("a guess about another language is not believed", language(("fr", 0.6)) == "vi")
check("English stays here: every model knows it", language(("en", 0.99)) == "vi")
check("two languages here: the one that was spoken", language(("ja", 0.97), mine=("vi", "ja")) == "ja")
lib = FakeLib()
long_audio = (ctypes.c_float * (worker.PUSH_SAMPLES * 2 + 100))()
text = worker.hear(lib, 1, long_audio, "vi", "Javis, Facebook")
check("a long recording goes in piece by piece and nothing is dropped",
      lib.pushed == [worker.PUSH_SAMPLES, worker.PUSH_SAMPLES, 100] and text == "phần 1 phần 2 phần 3 hết", (lib.pushed, text))
check("the word list reaches the engine", lib.context == "Javis, Facebook")

# Download: the real code against a local stand-in for the model store.
BODY = {"/good.gz": gzip.compress(b"model bytes"), "/bad.gz": gzip.compress(b"something else")}


class Store(http.server.BaseHTTPRequestHandler):
    hits = []

    def do_GET(self):
        Store.hits.append(self.path)
        body = BODY.get(self.path, b"")
        self.send_response(200 if body else 404)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


store = http.server.HTTPServer(("127.0.0.1", 0), Store)
threading.Thread(target=store.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{store.server_port}"
sums = {"gz_sha256": hashlib.sha256(BODY["/good.gz"]).hexdigest(), "sha256": hashlib.sha256(b"model bytes").hexdigest()}
folder = tmp / "models"
for var in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
    os.environ.pop(var, None)
worker.fetch(dict(sums, name="m.tzf", url=base + "/good.gz"), str(folder))
check("a model is downloaded, checked and unpacked", (folder / "m.tzf").read_bytes() == b"model bytes")
worker.fetch(dict(sums, name="m.tzf", url=base + "/good.gz"), str(folder))
check("a file that is already right is not downloaded again", Store.hits == ["/good.gz"], Store.hits)
why = refuses(worker.fetch, dict(sums, name="n.tzf", url=base + "/bad.gz"), str(folder))
check("CANARY: a file with the wrong checksum is thrown away", "checksum" in why and sorted(p.name for p in folder.iterdir()) == ["m.tzf"], why)
check("a missing file is an error, not an empty model", bool(refuses(worker.fetch, dict(sums, name="o.tzf", url=base + "/no.gz"), str(folder))))
store.shutdown()

# The real library of this system: unpacked by the worker, loads, and says no to a broken model instead of crashing.
entry = tiny_ear._native()
lib_path = tmp / "lib" / entry["file"].removesuffix(".gz")
worker.unpack(str(tiny_ear.HOME / "native" / entry["file"]), str(lib_path), entry["sha256"])
real = worker.bind(str(lib_path))
why = refuses(worker.load_model, real, str(tmp / "lid"), str(tmp / "vad"), 1)
check("the real library loads here and refuses a broken model with a reason", why.startswith("model:"), why)
why = refuses(worker.unpack, str(tiny_ear.HOME / "native" / entry["file"]), str(tmp / "x.so"), "0" * 64)
check("CANARY: a library with the wrong checksum is never put in place", "checksum" in why and not (tmp / "x.so").exists(), why)

# ============================================================
# 7. Remove
# ============================================================
r = ot.go("tiny_ear")
check("CANARY: Remove deletes it and brings the old order back", r.get("ok") and not tiny_ear.ROOT.exists()
      and voice_ear.order(KEYS, "groq") == ["groq", "openai"], r)
check("removing it twice says so", not ot.go("tiny_ear")["ok"])

print()
if _fails:
    print(f"{len(_fails)} FAILED: " + "; ".join(_fails))
    sys.exit(1)
print("all ok")
