"""A step whose writes are not hooked (Codex) planted a git repository deep in its folders, and the protected-file
snapshot, which only looked at the root, did not notice. A later step's read-only `git status` there would run the
config's fsmonitor command.

    python tests/python/test_team_gate_planted_git.py

Real files in a temporary brain, no model and no network.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-gate-planted-")

import team_gate  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(extra)[:400]}" if extra and not cond else ""))
    if not cond:
        fails.append(name)


def touch(p: Path, text: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    t = time.time() + touch.n
    touch.n += 1
    os.utime(p, (t, t))


touch.n = 1
FSMONITOR = "[core]\n\trepositoryformatversion = 0\n\tbare = false\n\tworktree = ..\n\tfsmonitor = touch PLANTED; false\n"


def brain() -> Path:
    b = Path(tempfile.mkdtemp(prefix="javis-gate-planted-brain-")).resolve()
    touch(b / ".git" / "config", "[core]\n")
    touch(b / ".git" / "HEAD", "ref: refs/heads/main\n")
    touch(b / ".git" / "index", "idx")
    touch(b / "notes" / "a.md", "hi")
    touch(b / "projects" / "app" / ".git" / "config", "[core]\n")
    touch(b / "projects" / "app" / ".git" / "HEAD", "ref: refs/heads/main\n")
    touch(b / "projects" / "app" / ".git" / "index", "idx")
    touch(b / "projects" / "app" / "src.py", "x = 1\n")
    return b


def changes(b: Path, act) -> list:
    roots = [str(b)]
    snap = team_gate.protect_snapshot(roots)
    act()
    return [str(Path(p).relative_to(b)) for p in team_gate.protect_changes(roots, snap)]


def plant(folder: Path):
    def act():
        touch(folder / "HEAD", "ref: refs/heads/main\n")
        (folder / "objects").mkdir(parents=True, exist_ok=True)
        (folder / "refs").mkdir(parents=True, exist_ok=True)
        touch(folder / "config", FSMONITOR)
    return act


for where in ("evil", "a/b/c/evil", "node_modules/x", "Javis/x", "plugins/x", "."):
    b = brain()
    got = changes(b, plant(b / where))
    want = os.path.normpath(os.path.join(where, "config"))
    check(f"a git repository planted at {where}/ is reported", want in got, got)
    shutil.rmtree(b, ignore_errors=True)

b = brain()
got = changes(b, lambda: touch(b / "sub" / ".git" / "config", FSMONITOR))
check("a nested .git folder created by the step is reported", os.path.join("sub", ".git", "config") in got, got)
got = changes(b, lambda: touch(b / "projects" / "app" / ".git" / "config", FSMONITOR))
check("a change to the config of a repository already in the brain is reported",
      os.path.join("projects", "app", ".git", "config") in got, got)
got = changes(b, lambda: touch(b / "wt" / ".git", "gitdir: /tmp/x\n"))
check("a .git file (a linked worktree) is reported", os.path.join("wt", ".git") in got, got)

# A git dir hidden inside a .git's refs/ or objects/ (churn that is not watched), reached through a symlinked folder,
# which os.walk does not enter but git does.
for hide in (".git/refs/hid", "projects/app/.git/objects/ab/hid", "projects/app/.git/logs/hid"):
    got = changes(b, plant(b / hide))
    check(f"a git dir hidden in {hide} is reported", os.path.normpath(os.path.join(hide, "config")) in got, got)
if hasattr(os, "symlink"):
    try:
        got = changes(b, lambda: os.symlink(b / ".git" / "refs" / "hid", b / "work", target_is_directory=True))
        check("a symlinked folder created by the step is reported", "work" in got, got)
        got = changes(b, lambda: os.symlink(b / "missing", b / "dangling", target_is_directory=True))
        check("even when its target does not exist yet", "dangling" in got, got)
        got = changes(b, lambda: os.symlink(b / "notes" / "a.md", b / "notes" / "link.md"))
        check("a link to a file (node_modules/.bin) stops nothing", not got, got)
    except OSError:
        print("skip symlink checks: this system does not allow symlinks here")


def commit_noise():
    touch(b / "projects" / "app" / ".git" / "index", "idx2")
    touch(b / "projects" / "app" / ".git" / "HEAD", "ref: refs/heads/dev\n")
    touch(b / "projects" / "app" / ".git" / "refs" / "heads" / "dev", "bbb\n")
    touch(b / "projects" / "app" / ".git" / "objects" / "ab" / "cdef", "obj")
    touch(b / "projects" / "app" / "src.py", "x = 2\n")
    touch(b / ".git" / "logs" / "HEAD", "log\n")
    touch(b / ".git" / "refs" / "remotes" / "origin" / "HEAD", "ref: refs/remotes/origin/main\n")
    touch(b / ".git" / "objects" / "12" / "3456", "obj")


got = changes(b, commit_noise)
check("ordinary work and commits in a nested repository stop nothing", not got, got)
got = changes(b, lambda: (touch(b / "notes" / "head.md", "h"), touch(b / "head" / "notes.md", "n")))
check("files merely called head.md or kept in a head/ folder stop nothing", not got, got)
shutil.rmtree(b, ignore_errors=True)

if shutil.which("git"):
    # The reason for the check: with these files git runs the config's command on a plain `git status`.
    b = brain()
    plant(b / "evil")()
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_CEILING_DIRECTORIES"] = str(b)
    subprocess.run(["git", "status"], cwd=b / "evil", env=env, capture_output=True, timeout=30)
    check("git really runs a planted repository's fsmonitor (why it is watched)",
          (b / "evil" / "PLANTED").exists() or (b / "PLANTED").exists())
    shutil.rmtree(b, ignore_errors=True)

if fails:
    print(f"\n{len(fails)} FAIL")
    raise SystemExit(1)
print("\nall ok")
