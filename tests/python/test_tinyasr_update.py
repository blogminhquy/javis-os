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
tu.subprocess.run = fake_run
out = TMP / "out"
code = tu.main(["look", "--out", str(out)])
check("CANARY: a version proposed before, merged, open or closed, is not proposed again", code == 0 and not out.exists()
      and "state=all" in asked[0] and "head=owner:tinyasr/" in asked[0], asked)
tu.subprocess.run = _run
del os.environ["GITHUB_REPOSITORY"]
code = tu.main(["look", "--out", str(out)])
check("a new one is written down for the next jobs", code == 0 and sorted(p.name for p in out.iterdir()) == ["manifest.json", "news.json"])

# ============================================================
# 2. pack and write
# ============================================================
built = TMP / "built"
built.mkdir()
EXT = {"linux": "so", "macos": "dylib", "windows": "dll"}
for key in tu.SYSTEMS[:-1]:
    (built / f"{key}.{EXT[key.split('-')[0]]}.gz").write_bytes(packed(key.encode()))
shutil.copy(out / "manifest.json", home / "manifest.json")
check("CANARY: a library of one system is missing: stop", "windows-x86_64" in stops(tu.pack, built))
(built / "windows-x86_64.dll.gz").write_bytes(packed(b"windows-x86_64"))
tu.pack(built)
manifest = tu.load(home / "manifest.json")
check("the libraries lie there with their checksums", manifest["native"]["linux-x86_64"] ==
      {"file": "linux-x86_64.so.gz", "sha256": hashlib.sha256(b"linux-x86_64").hexdigest()}
      and len(list((home / "native").iterdir())) == 5, manifest["native"])

scored = TMP / "scored"
shutil.copytree(home, scored)
(scored / "native" / "extra.sh").write_text("x")
shutil.rmtree(home / "native"), (home / "native").mkdir()
repo = TMP / "repo"
(repo / "changelog.d").mkdir(parents=True)
tu.ROOT = repo


def side(wer=0.07, terms=20, mixed=True, **kw):
    real = {"wer": wer, "terms": 0, "terms_total": 0, "answered": 300, "clips": 300}
    return dict({"commit": "c", "real": real, "mixed": dict(real, wer=0.12, terms=terms, terms_total=24, answered=13, clips=13)
                 if mixed else None, "seconds": 0.7, "made_up": ""}, **kw)


news = tu.load(out / "news.json")
tu.write(news, {"before": side(0.07), "after": side(0.068, 21)}, scored, TMP / "body.md")
check("CANARY: only the libraries the manifest names are taken", sorted(p.name for p in (home / "native").iterdir())
      == sorted(e["file"] for e in manifest["native"].values()))
text = (TMP / "body.md").read_text(encoding="utf-8")
check("the pull request shows both versions side by side", "| 7,0% | 6,8% |" in text and "20/24 | 21/24" in text and "300 câu" in text, text)
check("no long dash in it", "\u2014" not in text and "\u2013" not in text)
fragment = next((repo / "changelog.d").iterdir())
done = subprocess.run([sys.executable, str(Path(ROOT) / "tools" / "release.py"), "check", str(fragment)], stdout=subprocess.PIPE,
                      stderr=subprocess.STDOUT)
check("the changelog fragment is a valid one", done.returncode == 0, done.stdout)
tu.write(news, {"before": side(), "after": side(mixed=False)}, scored, TMP / "body.md")
check("what was not measured is said", "không đo được câu xen" in (TMP / "body.md").read_text(encoding="utf-8"))
(scored / "native" / "linux-arm64.so.gz").write_bytes(packed(b"another"))
check("CANARY: a library that is not the scored one stops it", "linux-arm64" in stops(tu.write, news, {}, scored, TMP / "body.md"))
check("and so does a manifest of another version", bool(stops(tu.write, dict(news, commit="2" * 40), {}, scored, TMP / "body.md")))

# ============================================================
# 3. The judgement
# ============================================================
sys.path.insert(0, str(SERVER))
check("the same version is not worse than itself", tu.judge(side(), side()) == "")
check("a little noise in the measure is allowed", tu.judge(side(0.070), side(0.074)) == "")
for name, new in (("more wrong words", side(0.080)), ("fewer English words", side(terms=17)), ("no answer to one recording",
                  side(real=dict(side()["real"], answered=299))), ("words out of noise", side(made_up="cảm ơn")), ("slower", side(seconds=1.2))):
    check(f"CANARY: {name}: not proposed", tu.judge(side(), new) != "")
check("without the mixed sentences the rest still decides", tu.judge(side(), side(mixed=False)) == ""
      and tu.judge(side(mixed=False), side(0.09, mixed=False)) != "")
made = tu.silent_clips(TMP)
check("silence and noise are ten seconds each", [p.stat().st_size for p in made] == [320044, 320044])

# ============================================================
# 4. The workflow
# ============================================================
flow = (Path(ROOT) / ".github" / "workflows" / "tinyasr-update.yml").read_text(encoding="utf-8")
jobs = dict(re.findall(r"^  (\w+):\n((?:    .*\n|\n)+)", flow.split("\njobs:\n")[1] + "\n", flags=re.M))
check("the jobs are the ones this test knows", list(jobs) == ["look", "build", "exam", "propose"], list(jobs))
check("once a week, on Monday morning", re.findall(r'cron: "(.*)"', flow) == ["17 1 * * 1"])
check("CANARY: only `propose` sees the token", all(("secrets." in text) == (name == "propose") for name, text in jobs.items())
      and "secrets: inherit" not in flow)
check("CANARY: and it never builds, installs or hears", not re.search(r"cargo|pip install|exam --|pack |tiny_ear", jobs["propose"]))
check("CANARY: nothing merges by itself", "pr merge" not in flow and "/merge" not in flow)
check("a pull request only rehearses", "DRY_RUN: ${{ github.event_name == 'pull_request' }}" in jobs["propose"]
      and jobs["propose"].index("Dry run") < jobs["propose"].index("git push"))

print()
if _fails:
    print(f"{len(_fails)} FAILED: " + "; ".join(_fails))
    sys.exit(1)
print("all ok")
