"""tools/tinyasr_update.py: follow tinyasr once a week, and propose a version only when it is not worse.

    python tests/run.py tinyasr_update      (no network: tinyasr's repository is a folder made here)

Locked here:
  - nothing is proposed when nothing Javis ships changed, or when that version was proposed before;
  - a changed licence and a model that is gone stop the run with a reason;
  - the checksums come from the new files, and a file that did not change keeps its own;
  - a version that hears worse, writes words where nobody spoke, or is much slower is not proposed;
  - the pull request carries only the manifest, the five libraries and a changelog fragment, each checked again;
  - the job that holds the token never runs tinyasr's code, and nothing merges by itself.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import gzip
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

sys.path.insert(0, str(SERVER))
spec = importlib.util.spec_from_file_location("tinyasr_update", Path(ROOT) / "tools" / "tinyasr_update.py")
tu = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tu)

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra)[:400] + "]") if extra and not cond else ""))
    if not cond:
        _fails.append(name)


def stops(fn, *args):
    try:
        fn(*args)
    except tu.Stop as e:
        return str(e)
    return ""


TMP = Path(tempfile.mkdtemp(prefix="javis-tinyasr-update-"))

# ============================================================
# 1. look: a stand-in for tinyasr's repository
# ============================================================
up = TMP / "upstream"
up.mkdir()


def git(*args):
    return subprocess.run(["git", "-C", str(up), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                          check=True, stdout=subprocess.PIPE).stdout.decode().strip()


def commit(**files):
    for name, data in files.items():
        path = up / name.replace("__", "/").replace("_dot_", ".")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.unlink(missing_ok=True) if data is None else path.write_bytes(data)
    git("add", "-A")
    git("commit", "-q", "-m", "x")
    return git("rev-parse", "HEAD")


def packed(data):
    return gzip.compress(data, mtime=0)


def sums(data):
    gz = packed(data)
    return {"gz_sha256": hashlib.sha256(gz).hexdigest(), "sha256": hashlib.sha256(data).hexdigest(), "gz_bytes": len(gz)}


# A partial clone reads its files later, and git trusts a folder for that only when told to.
os.environ.update(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="protocol.file.allow", GIT_CONFIG_VALUE_0="always")
git("init", "-q", "-b", "main")
git("config", "uploadpack.allowFilter", "true")
git("config", "uploadpack.allowAnySHA1InWant", "true")
first = commit(LICENSE=b"Apache 2.0\n", src__lib_dot_rs=b"code 1", Cargo_dot_toml=b"[package]", README_dot_md=b"hello",
               models__vi_dot_tzf_dot_gz=packed(b"vi 1"), models__lid_dot_bin_dot_gz=packed(b"lid 1"))
home = TMP / "home"
(home / "native").mkdir(parents=True)
(home / "LICENSE").write_bytes(b"Apache 2.0\r\n")
OLD = {"source": "x", "commit": first, "base_url": tu.RAW.format(first), "native": {},
       "files": {"vi.tzf": sums(b"vi 1"), "lid.bin": sums(b"lid 1")}, "languages": {"vi": {"code": "vi", "model": "vi.tzf"}}}
tu.save(home / "manifest.json", OLD)
tu.HOME, tu.UPSTREAM = home, up.as_uri()

check("CANARY: the same version: nothing to do", tu.look() is None)
manifest, news = tu.look(force=True)
check("asked to build again: the same manifest", manifest == OLD and news["changed"] == [], (manifest, news))
commit(README_dot_md=b"hello again", benchmark_dot_html=b"x")
check("CANARY: only the README changed: nothing to do", tu.look() is None)
second = commit(src__lib_dot_rs=b"code 2", models__vi_dot_tzf_dot_gz=packed(b"vi 2"), models__xx_dot_tzf_dot_gz=packed(b"xx"))
manifest, news = tu.look()
check("CANARY: a new version: its commit, its address and the checksums of its new model",
      manifest["commit"] == second and f"/{second}/" in manifest["base_url"] and manifest["files"]["vi.tzf"] == sums(b"vi 2"), manifest)
check("a file that did not change keeps its checksums, the languages stay", manifest["files"]["lid.bin"] == OLD["files"]["lid.bin"]
      and manifest["languages"] == OLD["languages"])
check("what changed is named, and a model Javis does not know", news["changed"] == ["models/vi.tzf.gz", "src/lib.rs"]
      and news["unknown"] == ["models/xx.tzf.gz"] and news["before"] == first, news)
tu.save(home / "manifest.json", dict(OLD, commit="1" * 40))
manifest, news = tu.look()
check("the pinned commit is gone from tinyasr: every file is read again", manifest["files"]["vi.tzf"] == sums(b"vi 2")
      and "models/lid.bin.gz" in news["changed"], news)
tu.save(home / "manifest.json", OLD)
commit(LICENSE=b"GPL\n")
check("CANARY: a changed licence stops it", "licence" in stops(tu.look))
commit(LICENSE=b"Apache 2.0\n", models__vi_dot_tzf_dot_gz=None)
check("CANARY: a model that is gone stops it, by name", "vi.tzf" in stops(tu.look))

asked, _run = [], tu.subprocess.run
os.environ["GITHUB_REPOSITORY"] = "owner/repo"


def fake_run(argv, **kw):
    if argv[0] != "gh":
        return _run(argv, **kw)
    asked.append(argv[2])
    return subprocess.CompletedProcess(argv, 0, b"1\n")


commit(models__vi_dot_tzf_dot_gz=packed(b"vi 3"))
version = tu.look()[1]["version"]
commit(README_dot_md=b"a typo less")
check("CANARY: a commit that changes nothing Javis ships is still the same version, so a no still counts",
      tu.look()[1]["version"] == version and re.fullmatch("[0-9a-f]{12}", version), version)
tu.subprocess.run = fake_run
out = TMP / "out"
code = tu.main(["look", "--out", str(out)])
check("CANARY: a version proposed before, merged, open or closed, is not proposed again", code == 0 and not out.exists()
      and "state=all" in asked[0] and f"head=owner:tinyasr/{version}" in asked[0], asked)
tu.subprocess.run = _run
del os.environ["GITHUB_REPOSITORY"]
code = tu.main(["look", "--out", str(out)])
check("a new one is written down for the next jobs", code == 0 and sorted(p.name for p in out.iterdir()) == ["manifest.json", "news.json"])

# ============================================================
# 2. pack and write
# ============================================================
built = TMP / "built"
built.mkdir()
for key, name in list(tu.LIBRARIES.items())[:-1]:
    (built / name).write_bytes(packed(key.encode()))
check("CANARY: a library of one system is missing: stop", "windows-x86_64" in stops(tu.pack, out, built))
(built / "windows-x86_64.dll.gz").write_bytes(packed(b"windows-x86_64"))
(built / "extra.sh").write_text("x")
manifest = tu.pack(out, built)
check("the libraries lie there with their checksums, and nothing else", manifest["native"]["linux-x86_64"] ==
      {"file": "linux-x86_64.so.gz", "sha256": hashlib.sha256(b"linux-x86_64").hexdigest()}
      and sorted(p.name for p in (home / "native").iterdir()) == sorted(tu.LIBRARIES.values()), manifest["native"])
check("the manifest is the one of the new version", tu.load(home / "manifest.json") == manifest
      and manifest["commit"] == tu.load(out / "news.json")["commit"])

repo, pr = TMP / "repo", TMP / "pr"
(repo / "changelog.d").mkdir(parents=True)
tu.ROOT = repo


def side(wer=0.07, terms=20, mixed=True, **kw):
    real = {"wer": wer, "terms": 0, "terms_total": 0, "answered": 300, "clips": 300}
    return dict({"native": manifest["native"], "real": real, "mixed": dict(real, wer=0.12, terms=terms, terms_total=24, answered=13,
                                                                          clips=13) if mixed else None,
                 "seconds": 0.7, "made_up": ""}, **kw)


def proposal(before, after):
    tu.write(out, built, {"before": before, "after": after}, pr)
    return (pr / "title.txt").read_text(encoding="utf-8") + (pr / "body.md").read_text(encoding="utf-8")


def fragment_ok():
    fragment = next((repo / "changelog.d").iterdir())
    done = subprocess.run([sys.executable, str(Path(ROOT) / "tools" / "release.py"), "check", str(fragment)],
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return done.returncode == 0, done.stdout


text = proposal(side(0.07), side(0.068, 21))
check("the pull request shows both versions side by side", "| 7,0% | 6,8% |" in text and "| 20/24 | 21/24 |" in text
      and "300 câu" in text and text.startswith("Offline ear: newer tinyasr ("), text)
check("no long dash in it", "\u2014" not in text and "\u2013" not in text)
check("the changelog fragment is a valid one", *fragment_ok())
check("what was not measured is said", "không so được câu xen" in proposal(side(), side(mixed=False)))
text = proposal(None, side())
check("CANARY: nor is a comparison claimed that nobody could make", "không kém" not in text and "| không đo được | 7,0% |" in text, text)
news = tu.load(out / "news.json")
tu.save(out / "news.json", dict(news, changed=[]))
text = proposal(side(), side())
check("the same version built again is called that", "built again" in text and "bản mới. Bản này" not in text and fragment_ok()[0], text)
tu.save(out / "news.json", news)
(built / "linux-arm64.so.gz").write_bytes(packed(b"another"))
check("CANARY: a library that is not the scored one stops it", "scored" in stops(tu.write, out, built, {"after": side()}, pr))

# ============================================================
# 3. The judgement
# ============================================================
check("the same version is not worse than itself", tu.judge(side(), side()) == "")
check("a little noise in the measure is allowed", tu.judge(side(0.070), side(0.074)) == "")
for name, new in (("more wrong words", side(0.080)), ("fewer English words", side(terms=17)), ("no answer to ten recordings",
                  side(real=dict(side()["real"], answered=290))), ("words out of noise", side(made_up="cảm ơn")), ("slower", side(seconds=1.2))):
    check(f"CANARY: {name}: not proposed", tu.judge(side(), new) != "")
check("without the mixed sentences the rest still decides", tu.judge(side(), side(mixed=False)) == ""
      and tu.judge(side(mixed=False), side(0.09, mixed=False)) != "")
check("nothing to compare with: only a version that is good by itself", tu.judge(None, side(0.09)) == ""
      and tu.judge(None, side(0.2)) != "" and tu.judge(None, side(made_up="cảm ơn")) != "")
made = tu.silent_clips(TMP)
check("silence and noise are ten seconds each", [p.stat().st_size for p in made] == [320044, 320044])

# ============================================================
# 4. The exam: real worker, with a library that is a text file saying what it hears
# ============================================================
os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-tinyasr-exam-")
import tiny_ear  # noqa: E402

STAND_IN = TMP / "worker.py"
STAND_IN.write_text(f"""import importlib.util, sys, types
spec = importlib.util.spec_from_file_location("w", {str(tiny_ear.WORKER)!r})
w = importlib.util.module_from_spec(spec)
spec.loader.exec_module(w)
w.bind = lambda path: types.SimpleNamespace(says=open(path, encoding="utf-8").read(), tinyasr_free=lambda m: None)
w.load_model = lambda *a: 1
w.pick_language = lambda *a: "vi"
w.hear = lambda lib, models, audio, lang, words: "" if max(audio) < 0.1 else lib.says if "Javis" in words else "no word list"
w.shutil.which = lambda name: "ffmpeg"


def fetch(item, folder):
    if "gone" in item["url"]:
        raise RuntimeError("Client error '404 Not Found'")
    if "hiccup" in item["url"] and not w.os.path.exists({str(TMP / "hiccup")!r}):
        open({str(TMP / "hiccup")!r}, "w").close()
        raise RuntimeError("ReadTimeout")
    if "down" in item["url"]:
        raise RuntimeError("ReadTimeout")
    w.os.makedirs(folder, exist_ok=True)
    open(w.os.path.join(folder, item["file"]), "w").close()


w.fetch = fetch
sys.stdout.reconfigure(encoding="utf-8")
sys.exit(w.main())
""", encoding="utf-8")
tiny_ear.WORKER = STAND_IN
tiny_ear.shutil.which = lambda name, *a, **k: "ffmpeg"       # a test machine may have none; the stand-in reads WAV only


def copy_of(name, says, url="ok"):
    """A copy of third_party/tinyasr whose library hears every recording as `says`."""
    folder = TMP / name
    (folder / "native").mkdir(parents=True)
    m = tu.load(Path(ROOT) / "third_party" / "tinyasr" / "manifest.json")
    data = says.encode("utf-8")
    for entry in m["native"].values():
        (folder / "native" / entry["file"]).write_bytes(packed(data))
        entry["sha256"] = hashlib.sha256(data).hexdigest()
    m["base_url"] = f"https://example.com/{url}/"
    tu.save(folder / "manifest.json", m)
    return folder


def loud(folder, count):
    import wave
    out = []
    for n in range(count):
        path = Path(folder) / f"real-{n}.wav"
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
            w.writeframes(b"\x00\x40" * 1600)
        out.append({"text": "mở lịch hôm nay", "terms": (), "path": path})
    return out


good, bad = copy_of("good", "mở lịch hôm nay"), copy_of("bad", "mở lạch hôm qua")
copy_of("hiccup-once", "mở lạch hôm qua", "hiccup"), copy_of("gone", "x", "gone"), copy_of("down", "x", "down")
tu.ROOT = Path(ROOT)
_clips, tu.real_clips, tu.mixed_clips = (tu.real_clips, tu.mixed_clips), loud, lambda folder: []
here = os.getcwd()
os.chdir(TMP)


def exam(before, new):
    shutil.rmtree(tiny_ear.ROOT, ignore_errors=True)        # the workflow does one exam on a clean machine
    tu.HOME = new
    return tu.exam(before, 2)


scores = exam("good", bad)          # the workflow passes a relative folder
check("CANARY: each version is heard with its own library, and the worse one is refused",
      scores["before"]["real"]["wer"] == 0.0 and scores["after"]["real"]["wer"] == 0.5 and "Vietnamese" in scores["why_not"], scores)
check("what was scored is noted, for the check before the pull request", scores["after"]["native"] == tu.load(bad / "manifest.json")["native"])
scores = exam("bad", good)
check("a better one is taken", scores["why_not"] == "" and scores["after"]["real"]["wer"] == 0.0, scores)
scores = exam("gone", good)
check("CANARY: the version in use cannot be installed any more: the new one is judged by itself", scores["before"] is None
      and scores["why_not"] == "", scores)
check("CANARY: a network that is down is not a version that is gone: no proposal without a comparison",
      "ReadTimeout" in stops(exam, "down", good))
check("one hiccup is tried again", exam("hiccup-once", good)["before"]["real"]["wer"] == 0.5)
check("a new version that does not install stops the run", "does not install" in stops(exam, "good", TMP / "gone"))
os.chdir(here)

# ============================================================
# 5. The workflow
# ============================================================
flow = (Path(ROOT) / ".github" / "workflows" / "tinyasr-update.yml").read_text(encoding="utf-8")
jobs = dict(re.findall(r"^  (\w+):\n((?:    .*\n|\n)+)", flow.split("\njobs:\n")[1] + "\n", flags=re.M))
check("the jobs are the ones this test knows", list(jobs) == ["look", "build", "exam", "propose"], list(jobs))
check("once a week, on Monday morning", re.findall(r'cron: "(.*)"', flow) == ["17 1 * * 1"])
check("CANARY: only `propose` sees the token", all(("secrets." in text) == (name == "propose") for name, text in jobs.items())
      and "secrets: inherit" not in flow)
native = (Path(ROOT) / ".github" / "workflows" / "tinyasr-native.yml").read_text(encoding="utf-8")
check("CANARY: the build this chain calls does not cancel the one a pull request starts, nor the other way round",
      re.search(r"group: .*inputs\.manifest", native) and "tinyasr-update-" in flow.split("\njobs:")[0])
check("CANARY: and it never builds, installs or hears", not re.search(r"cargo|pip install|py exam|tiny_ear", jobs["propose"]))
check("CANARY: nothing merges by itself", "pr merge" not in flow and "/merge" not in flow)
check("a pull request only rehearses", "DRY_RUN: ${{ github.event_name == 'pull_request' }}" in jobs["propose"]
      and jobs["propose"].index("Dry run") < jobs["propose"].index("git push"))

print()
if _fails:
    print(f"{len(_fails)} FAILED: " + "; ".join(_fails))
    sys.exit(1)
print("all ok")
