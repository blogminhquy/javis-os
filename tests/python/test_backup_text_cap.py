"""A text file over the per-file cap stays out of the brains backup, and a mirror already wedged by one recovers
(issue #2513).

The report: `_sync_mirror` capped images but copied every text file whatever its size, so a .jsonl or .sql export over
100 MB dropped into a brain was committed to the mirror, GitHub refused every push with GH001, and the blob stayed in
the unpushed history even after the file was deleted, so the backup was stuck for good.

Pinned here:
  - the text cap: 50 MB by default, env JAVIS_SYNC_TEXT_MAX_MB overrides, never at or above GitHub's 100 MB
  - `_sync_mirror` skips, counts and names a text file over the cap; a copy already in the mirror stays while the
    file is still on disk (no delete spreads to other machines) and goes once the file is deleted
  - integration (file:// remote whose hook refuses big blobs like GitHub does): a big dump never reaches the remote;
    a mirror wedged by an old unpushed commit squashes it away and pushes; a path whose newest version is the big one
    goes back to its pushed version; a first push into an empty repo recovers too; the brains folder is untouched

Run: python tests/run.py backup_text_cap (needs git for the integration part).
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

import git_brain as gb  # noqa: E402

_fails = []


def check(name, cond, them=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(them) + "]") if them and not cond else ""))
    if not cond:
        _fails.append(name)


MB = 1024 * 1024

# ---- the cap ----
os.environ.pop("JAVIS_SYNC_TEXT_MAX_MB", None)
check("default text cap is 50 MB", gb.text_max_bytes() == 50 * MB)
os.environ["JAVIS_SYNC_TEXT_MAX_MB"] = "20"
check("env overrides the cap", gb.text_max_bytes() == 20 * MB)
os.environ["JAVIS_SYNC_TEXT_MAX_MB"] = "500"
check("env can never reach GitHub's 100 MB limit", gb.text_max_bytes() < 100 * MB)
os.environ["JAVIS_SYNC_TEXT_MAX_MB"] = "rac"
check("junk env falls back to the default", gb.text_max_bytes() == 50 * MB)
os.environ["JAVIS_SYNC_ANH_MAX_MB"] = "500"
check("the image cap is clamped the same way", gb.anh_max_bytes() < 100 * MB)
os.environ.pop("JAVIS_SYNC_ANH_MAX_MB", None)

# The rest runs with a 1 MB cap so the files stay small.
os.environ["JAVIS_SYNC_TEXT_MAX_MB"] = "1"
BIG = b"{\"row\": 1}\n" * (MB // 11 + 20000)       # a little over 1 MB of .jsonl
SMALL = b"{\"row\": 1}\n"


def w(path, data):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))


TMP = Path(tempfile.mkdtemp(prefix="jv-textcap-")).resolve()

# ---- _sync_mirror ----
src, mir = TMP / "u" / "brains", TMP / "u" / "mirror"
w(src / "Shop" / "wiki" / "note.md", "note")
w(src / "Shop" / "exports" / "dump.jsonl", BIG)
w(src / "Shop" / "data" / "grows.sql", SMALL)
mir.mkdir(parents=True)
snap = gb._sync_mirror(str(src), str(mir))
check("a note is copied", (mir / "Shop" / "wiki" / "note.md").exists())
check("a text file over the cap is not copied", not (mir / "Shop" / "exports" / "dump.jsonl").exists())
check("it is counted", snap.get("text_skipped") == 1 and snap.get("text_skipped_bytes") == len(BIG), snap)
check("it is named", snap.get("text_skipped_sample") == ["Shop/exports/dump.jsonl"], snap)
check("the cap is reported", snap.get("text_max_mb") == 1, snap)
check("media counters are not mixed with text", snap.get("media_bo_qua") == 0 and snap.get("media_bytes") == 0, snap)
check("a small file under the cap is copied", (mir / "Shop" / "data" / "grows.sql").read_bytes() == SMALL)

w(src / "Shop" / "data" / "grows.sql", BIG)
gb._sync_mirror(str(src), str(mir))
check("a copy pushed while small stays while the file is on disk",
      (mir / "Shop" / "data" / "grows.sql").read_bytes() == SMALL)
(src / "Shop" / "data" / "grows.sql").unlink()
gb._sync_mirror(str(src), str(mir))
check("and goes once the file is deleted", not (mir / "Shop" / "data" / "grows.sql").exists())

check("GH001 is recognised", gb._push_refused_large(
    "remote: error: GH001: Large files detected. You may want to try Git Large File Storage\n"
    "remote: error: File a/dump.jsonl is 120.00 MB; this exceeds GitHub's file size limit of 100.00 MB"))
check("an ordinary rejection is not", not gb._push_refused_large("! [rejected] main -> main (fetch first)"))
msg = gb._large_file_message("remote: error: File a/dump.jsonl is 120.00 MB; this exceeds GitHub's file size limit")
check("the message names the file and says what to do", "a/dump.jsonl" in msg and "brains" in msg, msg)

if not gb.has_git():
    print("SKIP integration: git is not installed")
    sys.exit(1 if _fails else 0)

# ---- integration: a file:// remote that refuses big blobs like GitHub ----
HOOK = """#!/bin/sh
z=0000000000000000000000000000000000000000
while read old new ref; do
  if [ "$old" = "$z" ]; then range="$new"; else range="$old..$new"; fi
  big=$(git rev-list --objects $range | cut -d' ' -f1 | git cat-file --batch-check='%(objecttype) %(objectsize)' \\
        | awk '$1=="blob" && $2>1048576' | head -1)
  if [ -n "$big" ]; then
    echo "remote: error: GH001: Large files detected." >&2
    echo "remote: error: File x is 120.00 MB; this exceeds GitHub's file size limit of 100.00 MB" >&2
    exit 1
  fi
done
exit 0
"""


def make_remote(name):
    rem = TMP / name
    subprocess.run(["git", "init", "--bare", "-b", "main", str(rem)], capture_output=True)
    hook = rem / "hooks" / "pre-receive"
    hook.write_text(HOOK, encoding="utf-8")
    hook.chmod(hook.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    return rem, "file:///" + str(rem).replace("\\", "/").lstrip("/")


def remote_files(rem):
    r = subprocess.run(["git", "--git-dir", str(rem), "ls-tree", "-r", "--name-only", "main"],
                       capture_output=True, text=True)
    return set((r.stdout or "").split("\n")) - {""}


def remote_show(rem, rel):
    r = subprocess.run(["git", "--git-dir", str(rem), "show", f"main:{rel}"], capture_output=True)
    return r.stdout if r.returncode == 0 else None


def mgit(m, *args):
    return subprocess.run(["git", "-C", str(m), *args], capture_output=True, text=True)


def sync(b, m, url):
    return gb.sync_brains(str(b), str(m), url, "x", "main", trash_dir=str(m.parent / "trash"), protected_names=set())


# (a) the cap keeps a dump off the remote in the first place
REM, URL = make_remote("a.git")
A = TMP / "a"
b, m = A / "brains", A / "mirror"
w(b / "Shop" / "wiki" / "note.md", "note")
w(b / "Shop" / "exports" / "dump.jsonl", BIG)
r = sync(b, m, URL)
check("sync with a big dump in a brain succeeds", r.get("ok") is True and r.get("pushed") is True, r)
check("the dump is not on the remote", "Shop/exports/dump.jsonl" not in remote_files(REM), remote_files(REM))
check("the note is", "Shop/wiki/note.md" in remote_files(REM))
check("the report counts the skipped text file", r.get("text_skipped") == 1, r)

# (b) a mirror wedged before the cap: a big blob in an unpushed commit, already deleted again
w(m / "Shop" / "exports" / "old.sql", BIG)
mgit(m, "add", "-A")
mgit(m, "commit", "-m", "old version committed a dump")
(m / "Shop" / "exports" / "old.sql").unlink()
mgit(m, "add", "-A")
mgit(m, "commit", "-m", "and deleted it")
w(b / "Shop" / "wiki" / "today.md", "today")
pushed_head = remote_show(REM, "Shop/wiki/note.md")
r = sync(b, m, URL)
check("a wedged mirror recovers and pushes", r.get("ok") is True and r.get("pushed") is True, r)
check("the report names the dropped file", r.get("oversized_dropped") == ["Shop/exports/old.sql"], r)
check("today's note reached the remote", remote_show(REM, "Shop/wiki/today.md") == b"today")
check("the next sync is clean", sync(b, m, URL).get("ok") is True)

# (c) the newest version of an already pushed file is the big one: back to the pushed version, no delete
w(b / "Shop" / "data" / "rows.csv", "a,b\n")
check("(setup) small csv pushed", sync(b, m, URL).get("ok") and remote_show(REM, "Shop/data/rows.csv") == b"a,b\n")
w(m / "Shop" / "data" / "rows.csv", BIG)
mgit(m, "add", "-A")
mgit(m, "commit", "-m", "old version committed the grown csv")
w(b / "Shop" / "data" / "rows.csv", BIG)
r = sync(b, m, URL)
check("a big newest version recovers too", r.get("ok") is True and "Shop/data/rows.csv" in (r.get("oversized_dropped") or []), r)
check("the remote keeps the pushed version, not a delete", remote_show(REM, "Shop/data/rows.csv") == b"a,b\n")
check("the brains file is untouched", (b / "Shop" / "data" / "rows.csv").read_bytes() == BIG)
check("the mirror holds the pushed version", (m / "Shop" / "data" / "rows.csv").read_bytes() == b"a,b\n")
check("the next sync is clean and keeps it", sync(b, m, URL).get("ok") is True
      and remote_show(REM, "Shop/data/rows.csv") == b"a,b\n")

# (d) first push into an empty repo, wedged by a dump still in HEAD
REM2, URL2 = make_remote("d.git")
D = TMP / "d"
b2, m2 = D / "brains", D / "mirror"
w(b2 / "Shop" / "wiki" / "note.md", "note")
m2.mkdir(parents=True)
mgit(m2, "init", "-b", "main")
mgit(m2, "config", "user.email", "t@t")
mgit(m2, "config", "user.name", "t")
w(m2 / "Shop" / "big.jsonl", BIG)
mgit(m2, "add", "-A")
mgit(m2, "commit", "-m", "old version")
w(b2 / "Shop" / "big.jsonl", BIG)
r = sync(b2, m2, URL2)
check("first push wedged by a dump recovers", r.get("ok") is True and r.get("oversized_dropped") == ["Shop/big.jsonl"], r)
check("the remote has the note and not the dump", remote_files(REM2) == {"Shop/wiki/note.md"}, remote_files(REM2))
check("the brains dump is untouched", (b2 / "Shop" / "big.jsonl").read_bytes() == BIG)

check("no em or en dash in this file or git_brain.py",
      all(c not in open(__file__, encoding="utf-8").read() + (Path(SERVER) / "git_brain.py").read_text(encoding="utf-8")
          for c in (chr(0x2014), chr(0x2013))))

if _fails:
    print(f"\n{len(_fails)} FAIL")
sys.exit(1 if _fails else 0)
