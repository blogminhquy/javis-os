"""Real Git checks: runtime state files that a release tracks, changes or untracks never block an update (#2090).

The server writes server/push_policy.json and friends at runtime, so on a running install they are always modified.
Releases used to commit new copies of them, and the updater's `git stash apply --index` then conflicted on every
update. The updater now sets the allowlisted files aside before the stash and writes them back afterwards; a conflict
on a real source file must still behave exactly as before.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))
import _paths  # noqa: E402,F401  - private temp folder, removed on exit (see _paths.py)

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-runtime-state-")
import updater  # noqa: E402

STATE = "server/push_policy.json"
PIDS = "server/mcp-stdio-pids.json"


def git(repo, *args):
    result = subprocess.run(["git", *map(str, args)], cwd=repo, capture_output=True,
                            text=True, encoding="utf-8", errors="replace")
    assert result.returncode == 0, (args, result.stdout, result.stderr)
    return result.stdout.strip()


def commit(repo, message, files):
    for rel, text in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        git(repo, "add", rel)
    git(repo, "commit", "-m", message)


def run_update(install, health=(True,), version="2.0.0"):
    """Drive updater.main() on a real checkout; only the server, pip and the health probe are faked."""
    state = {}
    health = iter(health)
    with patch.object(sys, "argv", ["updater.py", "--old-sha", git(install, "rev-parse", "HEAD"),
                                   "--old-version", "1.0.0", "--target", version]), \
         patch.multiple(updater,
                        ROOT=install,
                        release_source=lambda: ("origin", "main"),
                        service_mode=lambda: "nohup",
                        stop_server=lambda *a: None,
                        start_server=lambda *a: None,
                        pip_install=lambda: SimpleNamespace(returncode=0),
                        poll_health=lambda *a: next(health),
                        mark_server_logs=lambda: None,
                        record_startup_failure=lambda *a: ""), \
         patch.object(updater.time, "sleep", lambda _: None), \
         patch.object(updater.us, "write_state", state.update), \
         patch.object(updater.us, "record_boot_version", lambda v: None):
        result = updater.main()
    return result, state


with tempfile.TemporaryDirectory(prefix="javis-updater-runtime-") as tmp:
    base = Path(tmp)
    remote = base / "release"
    remote.mkdir()
    git(remote, "init", "-b", "main")
    git(remote, "config", "user.name", "Javis Test")
    git(remote, "config", "user.email", "javis-test@example.invalid")
    commit(remote, "release one", {"VERSION": "1.0.0\n", "server/app.py": "print('one')\n",
                                   STATE: '{"shipped": 1}\n', PIDS: "{}\n"})

    install = base / "install"
    git(base, "clone", remote, install)
    git(install, "config", "user.name", "Javis Test")
    git(install, "config", "user.email", "javis-test@example.invalid")

    # 1. A running install: the server rewrote the state file, and the owner also edited a source file.
    local_state = '{"learned": {"job": 3}, "digest": ["mine"]}\n'
    (install / STATE).write_text(local_state, encoding="utf-8")
    (install / "notes.txt").write_text("untracked notes\n", encoding="utf-8")
    commit(remote, "release two", {"VERSION": "2.0.0\n", STATE: '{"shipped": 2}\n',
                                   "server/app.py": "print('two')\n"})
    (install / "server" / "local.py").write_text("x = 1\n", encoding="utf-8")
    git(install, "add", "server/local.py")
    git(install, "commit", "-m", "owner's own file")
    (install / "server" / "local.py").write_text("x = 2\n", encoding="utf-8")

    result, state = run_update(install)
    assert result == 0 and state["result"] == "success", state
    assert (install / "VERSION").read_text(encoding="utf-8") == "2.0.0\n"
    assert (install / STATE).read_text(encoding="utf-8") == local_state, "the machine's state must survive the update"
    assert (install / "server" / "local.py").read_text(encoding="utf-8") == "x = 2\n"
    assert (install / "notes.txt").read_text(encoding="utf-8") == "untracked notes\n"
    assert git(install, "stash", "list") == "", "nothing may be left in the stash"
    print("ok   a release that changes a tracked state file updates cleanly and keeps the local copy")

    # 2. The release that stops tracking the state files. The local copy stays, now untracked and ignored.
    local_state = '{"learned": {"job": 4}}\n'
    (install / STATE).write_text(local_state, encoding="utf-8")
    (install / PIDS).write_text('{"123": {"server": "zalo"}}\n', encoding="utf-8")
    git(remote, "rm", "-q", "--cached", STATE, PIDS)
    commit(remote, "release three", {"VERSION": "3.0.0\n", ".gitignore": f"{STATE}\n{PIDS}\n"})
    result, state = run_update(install, version="3.0.0")
    assert result == 0 and state["result"] == "success", state
    assert (install / STATE).read_text(encoding="utf-8") == local_state
    assert (install / PIDS).read_text(encoding="utf-8") == '{"123": {"server": "zalo"}}\n'
    assert git(install, "ls-files", STATE, PIDS) == "", "the state files must no longer be tracked"
    assert git(install, "check-ignore", STATE, PIDS).split() == [STATE, PIDS]
    assert git(install, "status", "--porcelain", "--untracked-files=no") == "M server/local.py"
    assert git(install, "stash", "list") == ""
    print("ok   the release that untracks the state files keeps the local copies, untracked and ignored")

    # 3. A failed start rolls back to the release that still tracked the file: the local copy survives that too.
    git(install, "reset", "-q", "--hard", "HEAD~1")
    (install / "server" / "local.py").write_text("x = 3\n", encoding="utf-8")
    local_state = '{"learned": {"job": 5}}\n'
    (install / STATE).write_text(local_state, encoding="utf-8")
    old = git(install, "rev-parse", "HEAD")
    result, state = run_update(install, health=(False, True), version="3.0.0")
    assert result == 0 and state["result"] == "rolled_back", state
    assert git(install, "rev-parse", "HEAD") == old
    assert (install / STATE).read_text(encoding="utf-8") == local_state
    assert (install / "server" / "local.py").read_text(encoding="utf-8") == "x = 3\n"
    assert git(install, "stash", "list") == ""
    print("ok   a rollback to a release that still tracks the file keeps the local copy")

    # A merge that git refuses (a local commit conflicts with the release) is aborted; the local copy survives.
    (install / "VERSION").write_text("2.0.0-mine\n", encoding="utf-8")
    git(install, "commit", "-q", "-m", "local version", "VERSION")
    result, state = run_update(install, version="3.0.0")
    assert result == 1 and state["result"] == "pull_failed", state
    assert (install / STATE).read_text(encoding="utf-8") == local_state
    assert (install / "server" / "local.py").read_text(encoding="utf-8") == "x = 3\n"
    assert git(install, "stash", "list") == ""
    git(install, "reset", "-q", "--keep", "HEAD~1")
    print("ok   an aborted merge keeps the local copy")

    # 4. A real source conflict behaves as before: the release is installed, the owner's edit waits in the stash.
    result, state = run_update(install, version="3.0.0")
    assert result == 0 and state["result"] == "success", state
    (install / "server" / "app.py").write_text("print('mine')\n", encoding="utf-8")
    commit(remote, "release four", {"VERSION": "4.0.0\n", "server/app.py": "print('four')\n"})
    result, state = run_update(install, version="4.0.0")
    assert result == 1 and state["result"] == "error" and state["stashed"] is True, state
    assert "git stash" in state["error"], state
    assert (install / "server" / "app.py").read_text(encoding="utf-8") == "print('four')\n"
    stashed = git(install, "stash", "show", "--name-only", "stash@{0}").split()
    assert "server/app.py" in stashed and STATE not in stashed, stashed
    assert git(install, "show", "stash@{0}:server/app.py") == "print('mine')"
    assert (install / STATE).read_text(encoding="utf-8") == local_state
    print("ok   a real source conflict still keeps the owner's edit in the stash, as before")

    # 5. Only the allowlist is touched: a clean state file and an untracked one are left alone.
    assert updater.RUNTIME_STATE_FILES == ("server/engine_down_notified.json", PIDS, STATE)
    with patch.object(updater, "ROOT", install):
        assert updater.set_aside_runtime_state() == {}

print("ALL PASS: tracked runtime state never blocks an update and survives it")
