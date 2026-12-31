"""The offline ear on tinyasr (server/tiny_ear.py): dictation written down on the machine Javis runs on.

    python tests/run.py tiny_ear      (no network: models and the native library's answers are faked)

Whether the real library hears real speech is checked on every system by .github/workflows/tinyasr-native.yml
(tools/tiny_ear_check.py), because that needs a 40 MB download. Locked here:
  - what ships: one library per system, each with the sha256 the manifest promises, and it loads;
  - nothing changes until it is installed; then it hears dictation first, every other ear stays behind it;
  - it downloads itself where the interface is Vietnamese, never again after Remove, and fetches what a Javis update
    changed while the old version keeps hearing;
  - an install that stopped half way is not installed; Remove brings the old order back; a machine without a build keeps
    the offline Whisper;
  - a sentence it does not hear, or not in time, goes to the next ear, and no process stays behind;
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
import time
import types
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
    tiny_ear._MESSAGE, tiny_ear._DICTATION = asyncio.Lock(), asyncio.Lock()     # a lock belongs to one event loop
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
check("CANARY: customers' messages and the owner's dictation do not share a queue", tiny_ear._MESSAGE is not tiny_ear._DICTATION)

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
check("the list of software offers it", "tiny_ear" in ids, ids)
import localefmt  # noqa: E402
_ui = localefmt.ngon_ngu_giao_dien
for ui, whisper in (("vi", False), ("en", True)):
    localefmt.ngon_ngu_giao_dien = lambda ui=ui: ui
    ids = [d["id"] for d in ot.danh_sach()]
    check(f"CANARY: interface in {ui}: the Whisper that hears every other language is {'still' if whisper else 'no longer'} offered",
          ("local_ear" in ids) == whisper and "tiny_ear" in ids, ids)
localefmt.ngon_ngu_giao_dien = _ui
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


def ready(*codes, **other):
    """What a finished install for these languages leaves behind: its files and, last, the note that names them. `other`:
    parts of the note that an older version had."""
    note = dict(tiny_ear._wanted({"locale": {"reply_lang": codes[0], "ui_lang": codes[-1]}}), **other)
    tiny_ear.MODEL_DIR.mkdir(parents=True, exist_ok=True)
    (tiny_ear.PYLIB / "av").mkdir(parents=True, exist_ok=True)      # a test machine may have no ffmpeg
    for file in (note["vad"], note["lid"], *(e["file"] for e in note["languages"].values())):
        (tiny_ear.MODEL_DIR / file).write_bytes(b"x")
    tiny_ear.READY.write_text(json.dumps(note), encoding="utf-8")
    return note


VI = tiny_ear._wanted({})["languages"]["vi"]["file"]
ready("vi")
tiny_ear.READY.unlink()
check("CANARY: every file is there but the install never finished: not installed, not first",
      not tiny_ear.installed({}) and voice_ear.order(KEYS, "groq") == ["groq", "openai"])
card = ot.trang_thai("tiny_ear")
check("its card offers Install again, and Remove", card["trang_thai"] == "chua_cai" and card.get("go_duoc"), card)
for broken in ("", "[]", "{}", '{"library": 1}'):
    tiny_ear.READY.write_text(broken, encoding="utf-8")
    check(f"a damaged note ({broken or 'empty'}) is no install, not an error", not tiny_ear.installed({}))
ready("vi")
(tiny_ear.MODEL_DIR / VI).unlink()
check("without its language model it is not installed", not tiny_ear.installed({}))

# An older version: another library, another model, even under another name.
OLD = {"library": "0" * 64, "languages": {"vi": {"code": "vi", "file": "000000000000-vi-old.tzf"}}}
ready("vi", **OLD)
check("an older version whose library is gone does not count", not tiny_ear.installed({}))
old_lib = tiny_ear._library(OLD["library"])


def old_library():
    old_lib.parent.mkdir(parents=True, exist_ok=True)
    old_lib.write_bytes(b"x")


def part(argv, name):
    return argv[argv.index(name) + 1]


ready("vi", "en")
check("a language more than the owner still asks for is not a reason to download", tiny_ear.up_to_date({}))
(tiny_ear.MODEL_DIR / tiny_ear._wanted({"locale": {"ui_lang": "en"}})["languages"]["en"]["file"]).unlink()
check("CANARY: a model that got lost is fetched again", not tiny_ear.up_to_date({"locale": {"ui_lang": "en"}}) and tiny_ear.up_to_date({}))
worker.shutil.rmtree(tiny_ear.PYLIB)
_which, tiny_ear.shutil.which = tiny_ear.shutil.which, lambda name: None
check("CANARY: ffmpeg went away after the install: not installed, so what is missing is fetched", not tiny_ear.installed({}))
tiny_ear.shutil.which = _which

ready("vi", **OLD)
old_library()
check("CANARY: a Javis update brought a newer version: until it is downloaded the old one keeps hearing",
      tiny_ear.installed({}) and not tiny_ear.up_to_date({}), tiny_ear.languages({}))
argv = tiny_ear.hear_command({}, "", 1, "", Path("a.webm"))
check("CANARY: with its own model and the library that came with it", part(argv, "--lib") == str(old_lib)
      and json.loads(part(argv, "--languages")) == {"vi": str(tiny_ear.MODEL_DIR / "000000000000-vi-old.tzf")}, argv)
check("CANARY: the library this Javis ships can never be unpacked in its place", part(argv, "--lib-sha256") == OLD["library"], argv)
card = ot.trang_thai("tiny_ear")
check("the card says there is a newer one, and what to do where nothing is downloaded unasked",
      card["trang_thai"] == "san_sang" and "bản mới" in card["ly_do"] and "cài lại" in card["ly_do"], card)
ready("vi", library=OLD["library"])
check("CANARY: the same models with a library that was built again: still a new version", tiny_ear.installed({}) and not tiny_ear.up_to_date({}))
worker.shutil.rmtree(old_lib.parent)
ready("vi")
check("a finished install is installed", tiny_ear.installed({}) and tiny_ear.up_to_date({}))
card = ot.trang_thai("tiny_ear")
check("the card: ready, can be removed", card["trang_thai"] == "san_sang" and card.get("go_duoc"), card)
_settings, tiny_ear._settings = tiny_ear._settings, lambda: {"locale": {"ui_lang": "en"}}
card = ot.trang_thai("tiny_ear")
check("CANARY: the interface turned to English later: still ready, still removable, and English is on its way",
      card["trang_thai"] == "san_sang" and card.get("go_duoc") and "English" in card["ly_do"]
      and not tiny_ear.up_to_date(), card)
tiny_ear._settings = _settings
check("CANARY: installed, it hears dictation first, before the main brain's own vendor",
      voice_ear.order(KEYS, "groq") == ["tinyasr", "groq", "openai"], voice_ear.order(KEYS, "groq"))
r = voice_ear.select_ear({"model": {}, "voice": {}})
check("installed and no key at all: the mic has an ear", r["provider"] == "tinyasr" and r["kind"] == "upload"
      and r["reason"] == voice_ear.REASON_ON_DEVICE, r)
for old in ({"ear": "openai"}, {"stt_provider": "groq"}):
    c = {"model": KEYS["model"], "voice": old}
    first = old.get("ear") or old["stt_provider"]
    r = voice_ear.select_ear(c, "anthropic-cli")
    check(f"CANARY: an ear saved long ago ({first}) does not hide the one just installed: it comes right behind",
          r["provider"] == "tinyasr" and r["fallbacks"][0] == first and len(r["fallbacks"]) == 2, r)
check("the ear switched off stays off", voice_ear.order({"model": KEYS["model"], "voice": {"ear": "off"}}) == [])
c = {"locale": {"ui_lang": "en"}}
check("a language hint without a model here is ignored, not fatal", list(tiny_ear.languages(c, "en")) == ["vi"], tiny_ear.languages(c, "en"))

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

_vendors = (stt.groq_nghe, stt.openai_nghe)


async def fake_groq(data, name, key, model="", lang=None, hotwords=""):
    HEARD.append("groq")
    return {"ok": True, "text": "bật đèn phòng khách", "model": "whisper"}



async def no_network(*a, **k):
    HEARD.append("openai")
    return {"ok": False, "ly_do": "loi"}

stt.groq_nghe, stt.openai_nghe = fake_groq, no_network
sel = voice_ear.select_ear(KEYS, "groq")
r = run(voice_ear.transcribe_upload(KEYS, b"audio", "voice.webm", "vi", provider=sel["provider"], fallbacks=sel["fallbacks"]))
check("CANARY: a dictated sentence is written down on the machine, no key used", r.get("ok") and r["model"] == "tinyasr"
      and not HEARD, (r, HEARD))
for why, code in (("a crash in native code", "import os\nos._exit(134)\n"),
                  ("CANARY of its own: it heard nothing", "print(json.dumps({'ok': True, 'text': ''}))\n"),
                  ("a language without a model here", "print(json.dumps({'ok': False, 'error': 'other language'}))\nsys.exit(1)\n"),
                  ("a model file that does not load", "print(json.dumps({'ok': False, 'error': 'model: bad'}))\nsys.exit(1)\n")):
    HEARD.clear()
    fake_worker(code)
    r = run(voice_ear.transcribe_upload(KEYS, b"audio", "voice.webm", "vi", provider=sel["provider"], fallbacks=sel["fallbacks"]))
    check(f"CANARY: {why}: the next ear hears the sentence", r.get("text") == "bật đèn phòng khách" and HEARD == ["groq"], (r, HEARD))

# A slow machine: the sentence reaches the next ear while the page still waits, and nothing keeps running.
PIDS = Path(tempfile.mkdtemp()) / "pids"
fake_worker(f"import os, time\nopen({str(PIDS)!r}, 'a').write(str(os.getpid()) + chr(10))\ntime.sleep(60)\n")


def alive():
    if os.name == "nt":
        return []
    out = []
    for pid in PIDS.read_text().split():
        try:
            os.kill(int(pid), 0)
            out.append(pid)
        except OSError:
            pass
    return out


GAVE = []
_transcribe = tiny_ear.transcribe
ANSWERS = []


async def scripted(data, name="", lang=None, hotwords="", cfg=None, limit=0.0):
    GAVE.append(limit)
    await asyncio.sleep(0.3)
    return ANSWERS[min(len(GAVE), len(ANSWERS)) - 1]


def upload(cfg, answers, **kw):
    """One sentence with scripted answers of this ear; returns (result, the limits it was given, the vendors asked)."""
    GAVE.clear(), HEARD.clear()
    ANSWERS[:] = answers
    s = voice_ear.select_ear(cfg, "groq")
    r = run(voice_ear.transcribe_upload(cfg, b"audio", "voice.webm", provider=s["provider"], fallbacks=s["fallbacks"], **kw))
    return r, list(GAVE), list(HEARD)


tiny_ear.transcribe = scripted
GOOD, NOTHING, LATE = {"ok": True, "text": "mở lịch hôm nay"}, {"ok": False, "ly_do": "khong_nghe_ro"}, {"ok": False, "ly_do": "late"}
ALONE = {"model": {}, "voice": {}}
PAGE = {True: 45, False: 8}         # how long the page waits: a dictation, a sentence of a voice call
for dictation, seconds_ in ((True, 3.0), (False, 0.0)):
    behind, alone = upload(KEYS, [GOOD], seconds=seconds_)[1][0], upload(ALONE, [GOOD], seconds=seconds_)[1][0]
    check(f"CANARY: {'a dictation' if dictation else 'a voice call'}: this ear is done before the page leaves, and earlier with "
          "another ear behind it", PAGE[dictation] / 3 < behind < PAGE[dictation] * 0.6 < alone < PAGE[dictation]
          or (not dictation and behind <= 4 < alone < 8), (behind, alone))
r, gave, heard = upload(KEYS, [NOTHING], seconds=20.0)
check("CANARY: nothing heard twice: both tries share one budget, then a key hears it", r["ok"] and "groq" in heard
      and len(gave) == 2 and gave[1] < gave[0] - 0.2, (r, gave, heard))
r, gave, heard = upload(ALONE, [LATE], seconds=20.0)
check("CANARY: too late and alone: the page is told so once, and does not upload it again", r["ly_do"] == "late" and len(gave) == 1, (r, gave))
SHORT = [{"ok": True, "text": "mở"}, {"ok": True, "text": "mở lịch hôm nay của tôi giúp nhé"}]
ASKED = []


async def lossy_groq(data, name, key, model="", lang=None, hotwords=""):
    ASKED.append(1)
    return SHORT[min(len(ASKED), 2) - 1]

stt.groq_nghe = lossy_groq
r, gave, heard = upload(KEYS, [{"ok": True, "text": "mở"}], draft="mở lịch hôm nay của tôi giúp nhé", seconds=4.0)
check("the ear behind it keeps its own second try", r["ok"] and len(ASKED) == 2 and r["text"].startswith("mở lịch"), (r, ASKED))
stt.groq_nghe = fake_groq

WHISPERED = []


async def count_whisper(data, name, lang=None):
    WHISPERED.append(1)
    return {"ok": False, "ly_do": "khong_nghe_ro"}

import local_stt  # noqa: E402
_whisper = (local_stt.installed, local_stt.transcribe)
local_stt.installed, local_stt.transcribe = lambda: True, count_whisper
r, gave, heard = upload(ALONE, [NOTHING], seconds=20.0)
check("CANARY: silence with only the offline Whisper behind: it is not woken up for it", r["ly_do"] == "khong_nghe_ro" and not WHISPERED, r)
check("and it does not cost this ear any of its time", gave[0] > 30, gave)
r, gave, heard = upload(ALONE, [{"ok": False, "ly_do": "loi"}], seconds=3.0)
check("a broken ear still hands over to the offline Whisper, once", len(WHISPERED) == 1, WHISPERED)
local_stt.installed, local_stt.transcribe = _whisper
tiny_ear.transcribe = _transcribe

_limit, voice_ear.DICTATION_LIMIT = voice_ear.DICTATION_LIMIT, (1.0, 1.0)
HEARD.clear()
t = time.monotonic()
r = run(voice_ear.transcribe_upload(KEYS, b"audio", "voice.webm", "vi", provider=sel["provider"], fallbacks=sel["fallbacks"],
                                    seconds=3.0))
check("CANARY: it takes too long: the next ear hears the sentence", r.get("text") == "bật đèn phòng khách" and HEARD == ["groq"]
      and time.monotonic() - t < 15, (r, HEARD, time.monotonic() - t))
voice_ear.DICTATION_LIMIT = _limit
check("CANARY: and its process is gone", not alive(), alive())


async def two_at_once():
    message = asyncio.create_task(tiny_ear.transcribe(b"video", "clip.mp4"))
    await asyncio.sleep(0.5)
    began = time.monotonic()
    words = await asyncio.gather(*(tiny_ear.transcribe(b"audio", "voice.webm", limit=1.5) for _ in range(3)))
    took = time.monotonic() - began
    message.cancel()
    await asyncio.gather(message, return_exceptions=True)
    return words, took

words, took = run(two_at_once())
check("CANARY: three sentences at once all end within their limit, the wait for their turn included",
      took < 1.5 * 2 and all(w["ly_do"] == "late" for w in words), (took, words))
check("a call that is cancelled leaves no process", not alive(), alive())

fake_worker("import time\na = sys.argv[-1]\ntime.sleep(20 if a.endswith('.mp4') else 0.4)\n"
            "print(json.dumps({'ok': True, 'text': 'xong'}))\n")
words, took = run(two_at_once())
check("CANARY: a customer's long video does not keep the owner's dictation waiting", all(w["ok"] for w in words), (took, words))
tiny_ear.TIMEOUT, _timeout = 1.5, tiny_ear.TIMEOUT


async def queue():
    return await asyncio.gather(*(tiny_ear.transcribe(b"audio", f"{n}.ogg") for n in range(6)))

got = run(queue())
check("CANARY: customers' voice messages in a queue all get their turn, however long the queue", all(g["ok"] for g in got), got)
tiny_ear.TIMEOUT = _timeout

# An update ends while a message waits for its turn: it is heard with the new version, whole.
fake_worker("a = sys.argv\nprint(json.dumps({'ok': True, 'text': a[a.index('--lib') + 1] + ' ' + a[a.index('--languages') + 1]}))\n")


async def update_meanwhile():
    async with tiny_ear._MESSAGE:
        waiting = asyncio.create_task(tiny_ear.transcribe(b"audio", "a.ogg", cfg={}))
        await asyncio.sleep(0.2)
        ready("vi")
    return await waiting

ready("vi", **OLD)
old_library()
got = run(update_meanwhile())
check("CANARY: a message that waited through an update never mixes two versions", got["ok"] and "000000000000" not in got["text"]
      and VI in got["text"], got)
worker.shutil.rmtree(old_lib.parent)
stt.groq_nghe, stt.openai_nghe = _vendors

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
fake_worker("a = sys.argv\nprint(json.dumps({'ok': True, 'text': ' '.join(json.loads(a[a.index('--languages') + 1]))}))\n")
both = {"locale": {"ui_lang": "en"}}
ready("en")
r = run(voice_ear.offline_ear(both)(b"x", "voice.ogg", "en"))
check("CANARY: English interface, a Vietnamese voice message: both languages are open, not only the interface's",
      sorted(r.get("text", "").split()) == ["en", "vi"], r)

async def fake_whisper(data, name, lang=None):
    return {"ok": True, "text": "nghe bằng Whisper", "model": "whisper"}

_whisper = (local_stt.installed, local_stt.transcribe)
local_stt.installed, local_stt.transcribe = lambda: True, fake_whisper
fake_worker("print(json.dumps({'ok': False, 'error': 'spoken in a language without a model here'}))\nsys.exit(1)\n")
r = run(voice_ear.offline_ear(both)(b"x", "voice.ogg", "en"))
check("CANARY: a Whisper installed earlier hears the voice message this ear refused", r.get("text") == "nghe bằng Whisper", r)
local_stt.installed, local_stt.transcribe = _whisper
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
local_stt.ROOT.mkdir(parents=True)
localefmt.ngon_ngu_giao_dien = lambda: "vi"
ids = [d["id"] for d in ot.danh_sach()]
check("a Whisper installed earlier keeps its card, so it can be removed", "local_ear" in ids and "tiny_ear" in ids, ids)
localefmt.ngon_ngu_giao_dien = _ui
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
worker.fetch(dict(sums, name="m.tzf", file="1-m.tzf", url=base + "/good.gz"), str(folder))
check("a model is downloaded, checked and unpacked", (folder / "1-m.tzf").read_bytes() == b"model bytes")
worker.fetch(dict(sums, name="m.tzf", file="1-m.tzf", url=base + "/good.gz"), str(folder))
check("a file that is already right is not downloaded again", Store.hits == ["/good.gz"], Store.hits)
why = refuses(worker.fetch, dict(sums, name="n.tzf", file="1-n.tzf", url=base + "/bad.gz"), str(folder))
check("CANARY: a file with the wrong checksum is thrown away", "checksum" in why and sorted(p.name for p in folder.iterdir()) == ["1-m.tzf"], why)
check("a missing file is an error, not an empty model", bool(refuses(worker.fetch, dict(sums, name="o.tzf", file="1-o.tzf", url=base + "/no.gz"), str(folder))))
store.shutdown()

# The marker is the last thing an install writes, after every model loaded.
fake = types.SimpleNamespace(tinyasr_free=lambda models: None)
_parts = (worker.fetch, worker.bind, worker.load_model, worker.shutil.which)
worker.fetch, worker.bind, worker.shutil.which = lambda item, folder: None, lambda path: fake, lambda name: "/usr/bin/ffmpeg"
mark = tmp / "ready.json"
new_lib = tmp / "libs" / "new" / "tinyasr.so"
args = types.SimpleNamespace(files=json.dumps([dict(sums, name="vi.tzf", file="2-vi.tzf", url="")]), model_dir=str(folder),
                             lib=str(new_lib), vad="", pylib=str(tmp / "pylib"), ready=str(mark), note='{"library": "c1"}')
for p in (new_lib, tmp / "libs" / "old" / "tinyasr.so", folder / "1-vi.tzf", folder / "2-vi.tzf", folder / "3.77.gz.part",
          folder / "4.77.gz.part"):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"x")
os.utime(folder / "4.77.gz.part", (time.time() - 4000,) * 2)


def broken(*a):
    raise RuntimeError("model: bad processor")


worker.load_model = broken
why = refuses(worker.install, args)
check("CANARY: a model that does not load here: no marker, so the ear is not used", "bad processor" in why and not mark.exists(), why)
check("CANARY: and the version that worked is all still there", (folder / "1-vi.tzf").exists() and (tmp / "libs" / "old").exists())
check("CANARY: what a killed download left is gone at the next try, whatever becomes of that one", not (folder / "4.77.gz.part").exists()
      and (folder / "3.77.gz.part").exists())
worker.load_model = lambda *a: 1
args.ready = str(tmp / "no such folder" / "ready.json")
check("CANARY: nor does anything go when the note cannot be written", bool(refuses(worker.install, args))
      and (folder / "1-vi.tzf").exists() and (tmp / "libs" / "old").exists())
args.ready = str(mark)
check("a good install writes what it was told to note", worker.install(args) == 0
      and json.loads(mark.read_text(encoding="utf-8")) == {"library": "c1"})
check("and clears away the version before it, but not what another Javis is downloading right now",
      sorted(p.name for p in folder.iterdir()) == ["2-vi.tzf", "3.77.gz.part"]
      and [p.name for p in (tmp / "libs").iterdir()] == ["new"] and new_lib.exists())
mark.unlink()
worker.shutil.which = lambda name: None
_call, worker.subprocess.call = worker.subprocess.call, lambda *a, **k: 1
check("CANARY: no ffmpeg and pip cannot fetch the decoder: no marker", worker.install(args) == 1 and not mark.exists())
worker.subprocess.call = _call
worker.fetch, worker.bind, worker.load_model, worker.shutil.which = _parts

# The real library of this system: unpacked by the worker, loads, and says no to a broken model instead of crashing.
entry = tiny_ear._native()
lib_path = tmp / "lib" / entry["file"].removesuffix(".gz")
worker.unpack(str(tiny_ear.HOME / "native" / entry["file"]), str(lib_path), entry["sha256"])
real = worker.bind(str(lib_path))
why = refuses(worker.load_model, real, str(tmp / "lid"), str(tmp / "vad"), 1)
check("the real library loads here and refuses a broken model with a reason", why.startswith("model:"), why)
why = refuses(worker.unpack, str(tiny_ear.HOME / "native" / entry["file"]), str(tmp / "x.so"), "0" * 64)
check("CANARY: a library with the wrong checksum is never put in place", "checksum" in why and not (tmp / "x.so").exists(), why)
_install, worker.install = worker.install, lambda a: 0
lib_path.write_bytes(b"damaged")
worker.main(["--lib", str(lib_path), "--lib-gz", str(tiny_ear.HOME / "native" / entry["file"]), "--lib-sha256", entry["sha256"],
             "--vad", "", "--lid", "", "--pylib", "", "--install"])
check("CANARY: Install repairs a damaged library", worker.sha256_of(lib_path) == entry["sha256"])
worker.install = _install

# ============================================================
# 7. It downloads itself, and Remove ends that
# ============================================================
import config  # noqa: E402

check("tests never download the real models", ot._env_on(ot.ENV_SKIP_EAR) and ot.ENV_SKIP_EAR in ot.auto_ear_skip_reason())
os.environ.pop(ot.ENV_SKIP_EAR)
_read, SET = config.read_settings, {"locale": {"ui_lang": "vi"}}
config.read_settings = lambda *a, **k: SET
ready("vi")
check("nothing to download when everything is there", ot.auto_ear_skip_reason() == "up to date", ot.auto_ear_skip_reason())
ready("vi", **OLD)
old_library()
card = ot.trang_thai("tiny_ear")
check("the card says it comes by itself", "tự tải" in card["ly_do"], card)
check("CANARY: a Javis update with a newer version is downloaded by itself", ot.auto_ear_skip_reason() == "", ot.auto_ear_skip_reason())
SET = {"locale": {"ui_lang": "en"}}
check("also with an English interface, for an owner who pressed Install there", ot.auto_ear_skip_reason() == "")
tiny_ear.READY.unlink()
check("CANARY: but there it never starts unasked", ot.auto_ear_skip_reason() == "not a Vietnamese interface", ot.auto_ear_skip_reason())
_owner, config.owner_known = config.owner_known, lambda cfg=None: False
SET = {}
check("CANARY: a new machine whose owner has not chosen a language yet waits", ot.auto_ear_skip_reason() != "")
config.owner_known = lambda cfg=None: True
check("a machine from before that question existed reads Vietnamese", ot.auto_ear_skip_reason() == "", ot.auto_ear_skip_reason())
config.owner_known = _owner
SET = {"locale": {"ui_lang": "vi"}}
check("CANARY: a new machine with a Vietnamese interface downloads it", ot.auto_ear_skip_reason() == "", ot.auto_ear_skip_reason())
_usage, ot.shutil.disk_usage = ot.shutil.disk_usage, lambda p: types.SimpleNamespace(free=100 * 1024 * 1024)
check("an almost full disk is left alone", "disk" in ot.auto_ear_skip_reason())
ot.shutil.disk_usage = _usage
tiny_ear._native = lambda: {}
check("no build for this machine: nothing to download", ot.auto_ear_skip_reason() == "no build for this machine")
tiny_ear._native = _native

RUNS = []


async def fake_download(tool):
    RUNS.append(tool)
    if len(RUNS) == 1:
        ot._viec[tool] = {"dang_chay": False, "loi": "no network"}
    else:
        ready("vi")
        ot._viec[tool] = {"dang_chay": False, "loi": ""}

_command, tiny_ear.install_command = tiny_ear.install_command, lambda: (_ for _ in ()).throw(PermissionError("read-only folder"))
check("CANARY: an install that cannot even start is a failure, not a download that never ends",
      "read-only" in asyncio.run(ot.auto_install_ear()) and not ot._viec["tiny_ear"]["dang_chay"], ot._viec)
tiny_ear.install_command = _command
_download, ot._chay_tai = ot._chay_tai, fake_download
said = [asyncio.run(ot.auto_install_ear()) for _ in range(3)]
check("CANARY: a failed download is tried again, a finished one is not", said == ["failed: no network", "installed", "skipped: up to date"]
      and RUNS == ["tiny_ear"] * 2, (said, RUNS))

ready("vi", **OLD)
ot._viec["tiny_ear"] = {"dang_chay": True}
check("CANARY: nothing is started beside a download that runs", asyncio.run(ot.auto_install_ear()).startswith("skipped") and len(RUNS) == 2)
ot._viec.clear()
_reason, ot.auto_ear_skip_reason = ot.auto_ear_skip_reason, lambda: tiny_ear.REMOVED.write_text("x") and ""
check("CANARY: Remove pressed while Javis was looking wins", asyncio.run(ot.auto_install_ear()).startswith("skipped") and len(RUNS) == 2, RUNS)
ot.auto_ear_skip_reason = _reason
tiny_ear.REMOVED.unlink()
_removed, tiny_ear.REMOVED = tiny_ear.REMOVED, tmp / "no such folder" / "removed"
r = ot.go("tiny_ear")
check("CANARY: a disk too full for the note does not stop Remove", r.get("ok") and not tiny_ear.ROOT.exists(), r)
tiny_ear.REMOVED = _removed
ready("vi")

r = ot.go("tiny_ear")
check("CANARY: Remove deletes it and brings the old order back", r.get("ok") and not tiny_ear.ROOT.exists()
      and voice_ear.order(KEYS, "groq") == ["groq", "openai"], r)
check("CANARY: after Remove it is never downloaded unasked again", ot.auto_ear_skip_reason() == "the user removed the ear"
      and asyncio.run(ot.auto_install_ear()).startswith("skipped") and len(RUNS) == 2, ot.auto_ear_skip_reason())
check("removing it twice says so", not ot.go("tiny_ear")["ok"])


async def press_install():
    ot.bat_dau_cai("tiny_ear")
    await asyncio.sleep(0.05)

asyncio.run(press_install())
check("pressing Install again undoes the Remove", len(RUNS) == 3 and not tiny_ear.REMOVED.exists() and tiny_ear.installed({}), RUNS)
ot._chay_tai, config.read_settings = _download, _read
os.environ[ot.ENV_SKIP_EAR] = "1"

# The loop that keeps it up to date, started with the server.
import routes.tools as rt  # noqa: E402
STARTED, SAID = [], iter(["failed: no network", "installed", "skipped: up to date"])


class App:
    def on_event(self, name):
        return lambda fn: STARTED.append(fn) or fn

    def include_router(self, r):
        pass


SLEPT = []


async def looks():
    async def outcome():
        try:
            return next(SAID)
        except StopIteration:
            raise asyncio.CancelledError from None

    async def quick(seconds):
        SLEPT.append(seconds)
        await _sleep(0)
    _auto, _sleep = ot.auto_install_ear, asyncio.sleep
    ot.auto_install_ear, asyncio.sleep = outcome, quick
    try:
        await next(f for f in STARTED if "ear" in f.__name__)()
        await asyncio.gather(*rt._TASKS, return_exceptions=True)
    finally:
        ot.auto_install_ear, asyncio.sleep = _auto, _sleep

rt.register(App(), types.SimpleNamespace(co_phien=None, lam_moi_hub=None))
asyncio.run(looks())
check("CANARY: the server looks after start, waits long after every download, and keeps looking",
      SLEPT == [rt.EAR_FIRST_LOOK, rt.EAR_LOOK_AFTER_RUN, rt.EAR_LOOK_AFTER_RUN, rt.EAR_LOOK_EVERY], SLEPT)

print()
if _fails:
    print(f"{len(_fails)} FAILED: " + "; ".join(_fails))
    sys.exit(1)
print("all ok")
