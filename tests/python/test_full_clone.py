"""A blob-less install becomes a full clone with one download (full_clone.py, 2026-12-21).

The desktop installers clone with `--filter=blob:none`. git then fetches old file contents by itself, one round trip
per commit walked, and on 2026-12-21 four machines sent over 13,000 git requests to the release host that way. This
file builds a real blob-less clone of a small local repository and checks, with git itself, that:
- before the fix `git log -p` goes back to the remote again and again (the fault, measured, not assumed),
- one call of full_clone.run_once makes a single fetch and takes the filter off,
- after it the same command, and a later ordinary fetch, never reach the remote for an old file,
- a remote that cannot be reached leaves the clone untouched and is not tried again within a day,
- a full clone and a folder without git are left alone without any git network command.

Run: python tests/run.py full_clone
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import full_clone  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
    if not cond:
        fails.append(name)


TMP = Path(tempfile.mkdtemp(prefix="javis-full-clone-"))
full_clone.STATE_DIR = TMP / "state"
ENV = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull, GIT_TERMINAL_PROMPT="0")
os.environ.update({"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull})


def git(cwd, *args, trace=False):
    env = dict(ENV, GIT_TRACE="1") if trace else ENV
    return subprocess.run(["git", "-C", str(cwd)] + list(args), capture_output=True, text=True, env=env, timeout=300)


def remote_trips(cwd, *args):
    """How many times this git command started a fetch from the remote on its own."""
    err = git(cwd, *args, trace=True).stderr or ""
    return sum(1 for line in err.splitlines() if "run_command:" in line and " fetch " in line)


def missing(cwd):
    out = git(cwd, "rev-list", "--objects", "--all", "--missing=print").stdout or ""
    return sum(1 for line in out.splitlines() if line.startswith("?"))


def cfg(cwd, key):
    return (git(cwd, "config", "--local", "--get", key).stdout or "").strip()


# ── A small release repository: 30 commits, each changing three files ───────────────────────
SRC = TMP / "src.git"
subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(SRC)], env=ENV, check=True)
git(SRC, "config", "uploadpack.allowFilter", "true")
git(SRC, "config", "uploadpack.allowAnySHA1InWant", "true")
WORK = TMP / "work"
subprocess.run(["git", "init", "-q", "-b", "main", str(WORK)], env=ENV, check=True)
for k, v in (("user.email", "t@example.invalid"), ("user.name", "t")):
    git(WORK, "config", k, v)


def commit(n):
    for f in ("a", "b", "c"):
        (WORK / f"{f}.txt").write_text(f"{f} at commit {n}\n" * 3, encoding="utf-8")
    git(WORK, "add", "-A")
    git(WORK, "commit", "-q", "-m", f"commit {n}")


for i in range(30):
    commit(i)
git(WORK, "push", "-q", str(SRC), "main")
URL = SRC.as_uri()


def blobless(name):
    dst = TMP / name
    r = subprocess.run(["git", "clone", "-q", "--filter=blob:none", "--branch", "main", URL, str(dst)],
                       capture_output=True, text=True, env=ENV)
    assert r.returncode == 0, r.stderr
    return dst


# ── 1. The fault itself ─────────────────────────────────────────────────────────────────────
A = blobless("a")
check("the installer's clone is a filtered one", full_clone.filtered_remotes(A) == ["origin"],
      str(full_clone.filtered_remotes(A)))
check("it lacks old file contents", missing(A) > 50, str(missing(A)))
trips = remote_trips(blobless("probe"), "log", "-p")
check("before the fix, one `git log -p` goes back to the remote many times", trips >= 10, str(trips))

# ── 2. One call fixes it with one fetch ─────────────────────────────────────────────────────
CALLS = []
real_git = full_clone._git


def counting_git(root, args, timeout=full_clone.QUICK_TIMEOUT):
    CALLS.append(list(args))
    return real_git(root, args, timeout)


full_clone._git = counting_git
check("run_once reports done", full_clone.run_once(A, now=1000.0) == "done")
fetches = [c for c in CALLS if c and c[0] == "fetch"]
check("exactly one fetch was made", len(fetches) == 1, str(fetches))
check("nothing is missing afterwards", missing(A) == 0, str(missing(A)))
check("the filter is off the remote", cfg(A, "remote.origin.partialclonefilter") == "")
check("the remote is an ordinary one again", cfg(A, "remote.origin.promisor") == "")
check("no remote is filtered any more", full_clone.filtered_remotes(A) == [])
check("`git log -p` no longer reaches the remote", remote_trips(A, "log", "-p") == 0)
check("the checkout itself did not change", (git(A, "status", "--porcelain").stdout or "").strip() == "")
check("git finds the clone sound", git(A, "fsck", "--connectivity-only").returncode == 0)

# A later release, fetched the way the updater does it (by address), brings its file contents along.
commit(30)
commit(31)
git(WORK, "push", "-q", str(SRC), "main")
check("a later fetch works", git(A, "fetch", "-q", URL, "main").returncode == 0)
check("the merge works", git(A, "merge", "-q", "--no-edit", "FETCH_HEAD").returncode == 0)
check("still nothing missing after the next release", missing(A) == 0, str(missing(A)))
check("history of the new release reads without the remote", remote_trips(A, "log", "-p") == 0)

CALLS.clear()
check("a second call has nothing to do", full_clone.run_once(A, now=2000.0) == "full")
check("and runs no fetch", not [c for c in CALLS if c and c[0] == "fetch"])

# ── 3. A remote that cannot be reached ──────────────────────────────────────────────────────
B = blobless("b")
git(B, "remote", "set-url", "origin", (TMP / "gone.git").as_uri())
shutil.rmtree(full_clone.STATE_DIR, ignore_errors=True)
before = missing(B)
CALLS.clear()
check("a failed download reports failed", full_clone.run_once(B, now=5000.0) == "failed")
check("the filter stays, so the clone works as before", cfg(B, "remote.origin.partialclonefilter") == "blob:none")
check("the remote stays a promisor", cfg(B, "remote.origin.promisor") == "true")
check("nothing was lost", missing(B) == before)
CALLS.clear()
check("an hour later it is not tried again", full_clone.run_once(B, now=5000.0 + 3600) == "wait")
check("and no fetch is made while waiting", not [c for c in CALLS if c and c[0] == "fetch"])
git(B, "remote", "set-url", "origin", URL)
check("a day later it is tried again and succeeds", full_clone.run_once(B, now=5000.0 + full_clone.RETRY + 1) == "done")
check("that clone is whole too", missing(B) == 0)

# ── 4. Installs that need nothing ───────────────────────────────────────────────────────────
C = TMP / "c"
subprocess.run(["git", "clone", "-q", "--branch", "main", URL, str(C)], capture_output=True, env=ENV)
CALLS.clear()
check("a full clone is left alone", full_clone.run_once(C, now=9000.0) == "full")
check("without any fetch", not [c for c in CALLS if c and c[0] == "fetch"])
D = TMP / "no-git"
D.mkdir()
CALLS.clear()
check("a folder without git (Docker image) is left alone", full_clone.run_once(D, now=9000.0) == "full")
check("without running git at all", CALLS == [], str(CALLS))
full_clone._git = real_git

# ── 5. The schedule ─────────────────────────────────────────────────────────────────────────
check("the download waits at least two minutes after the start", full_clone.START_DELAY[0] >= 120)
check("and is spread over a quarter of an hour or more",
      full_clone.START_DELAY[1] - full_clone.START_DELAY[0] >= 900)
check("a failed try waits a day", full_clone.RETRY == 24 * 3600)
main_src = (Path(SERVER) / "main.py").read_text(encoding="utf-8")
check("the server starts it in the background", "full_clone.run_after_start()" in main_src)

shutil.rmtree(TMP, ignore_errors=True)
print()
if fails:
    print(f"{len(fails)} FAIL: {fails}")
    raise SystemExit(1)
print("ALL OK")
