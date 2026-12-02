"""Real Git checks for the one-time move of the release branch to a rebuilt history (0.685.0, git.javisos.com).

The new history holds the same trees as the old one from some release on, but no common commit, so `git merge` refuses
it as unrelated. The updater may switch the branch only when the install's tree is one of the new history's trees.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))
import _paths  # noqa: E402,F401  - thư mục tạm riêng, tự xoá khi thoát (xem _paths.py)

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-rebuilt-state-")
import updater  # noqa: E402

fails = []


def check(name, condition, extra=""):
    print(("ok   " if condition else "FAIL ") + name + ("" if condition else f"  {extra}"))
    if not condition:
        fails.append(name)


def git(repo, *args, ok=True):
    result = subprocess.run(["git", *map(str, args)], cwd=repo, capture_output=True,
                            text=True, encoding="utf-8", errors="replace")
    if ok:
        assert result.returncode == 0, (args, result.stdout, result.stderr)
    return result.stdout.strip()


def init(repo):
    repo.mkdir()
    git(repo, "init", "-b", "main")
    git(repo, "config", "user.name", "Javis Test")
    git(repo, "config", "user.email", "javis-test@example.invalid")


def commit(repo, files, message):
    for name, text in files.items():
        (repo / name).write_text(text, encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "-m", message)
    return git(repo, "rev-parse", "HEAD")


def install_from(base, old, name):
    repo = base / name
    git(base, "clone", old, repo)
    git(repo, "config", "user.name", "Javis Test")
    git(repo, "config", "user.email", "javis-test@example.invalid")
    return repo


with tempfile.TemporaryDirectory(prefix="javis-rebuilt-") as tmp:
    base = Path(tmp)
    old = base / "old-release"
    init(old)
    commit(old, {"VERSION": "1.0.0\n", "app.txt": "one\n"}, "release 1.0.0")
    old_tip = commit(old, {"VERSION": "1.1.0\n", "app.txt": "two\n"}, "release 1.1.0")

    # The rebuilt history: a snapshot of 1.1.0 as its root (same tree, different commit), then a new release.
    new = base / "new-release"
    init(new)
    commit(new, {"VERSION": "1.1.0\n", "app.txt": "two\n"}, "import 1.1.0")
    new_tip = commit(new, {"VERSION": "2.0.0\n", "app.txt": "three\n", "added.txt": "new file\n"}, "release 2.0.0")

    previous_root, previous_source = updater.ROOT, updater.release_source
    updater.release_source = lambda: (str(new), "main")
    try:
        # 1. A clean install of 1.1.0 moves onto the new history and lands on 2.0.0.
        clean = install_from(base, old, "clean")
        updater.ROOT = clean
        merged, safe = updater.merge_release()
        check("clean install: the switch succeeds and the tree is safe", merged.returncode == 0 and safe,
              (merged.stdout, merged.stderr))
        check("clean install: now on the new release", (clean / "VERSION").read_text(encoding="utf-8") == "2.0.0\n"
              and git(clean, "rev-parse", "HEAD") == new_tip)
        check("clean install: still on its own branch name", git(clean, "branch", "--show-current") == "main")
        check("clean install: the old commit is kept for rollback",
              subprocess.run(["git", "cat-file", "-e", old_tip], cwd=clean).returncode == 0)
        check("clean install: nothing left modified", git(clean, "status", "--porcelain") == "")

        # 2. An install with its own commit is NOT switched: the commit would be lost.
        custom = install_from(base, old, "custom")
        own = commit(custom, {"mine.txt": "my change\n"}, "local customization")
        updater.ROOT = custom
        refused, safe = updater.merge_release()
        detail = "\n".join((refused.stdout or "", refused.stderr or ""))
        check("own commit: the update stops", refused.returncode != 0 and safe, detail)
        check("own commit: HEAD and the file are untouched",
              git(custom, "rev-parse", "HEAD") == own and (custom / "mine.txt").exists())
        message = updater.chan_doan_pull_hong(detail, merge_aborted=safe)
        check("own commit: the diagnosis names the new history and keeps the commits",
              "lịch sử git mới" in message and "giữ nguyên" in message, message)
        check("own commit: the diagnosis never says to discard", "reset --hard" not in message, message)

        # 3. An untracked file the release would overwrite blocks the switch instead of being clobbered.
        blocked = install_from(base, old, "blocked")
        (blocked / "added.txt").write_text("owner's own notes\n", encoding="utf-8")
        updater.ROOT = blocked
        stopped, safe = updater.merge_release()
        check("untracked file in the way: the update stops safely", stopped.returncode != 0 and safe,
              (stopped.stdout, stopped.stderr))
        check("untracked file in the way: the owner's file is intact and HEAD unchanged",
              (blocked / "added.txt").read_text(encoding="utf-8") == "owner's own notes\n"
              and git(blocked, "rev-parse", "HEAD") == old_tip)

        # 4. Once switched, the next release is an ordinary fast-forward merge.
        newer = commit(new, {"VERSION": "2.1.0\n"}, "release 2.1.0")
        updater.ROOT = clean
        merged, safe = updater.merge_release()
        check("after the switch: the next release merges normally",
              merged.returncode == 0 and safe and git(clean, "rev-parse", "HEAD") == newer)
    finally:
        updater.ROOT, updater.release_source = previous_root, previous_source

check("the release source is git.javisos.com", updater.release_source() == ("https://git.javisos.com/javis-os.git", "main"))

if fails:
    print(f"THẤT BẠI {len(fails)}: {fails}")
    sys.exit(1)
print("TẤT CẢ PASS: chuyển sang lịch sử phát hành mới mà không mất commit riêng")
