"""Real git checks: the updater settles the merge conflicts that need no judgement (2026-12-13).

An install with its own commits stopped on every release: an untracked draft where the release adds a file, the
generated route_table.json, i18n JSON with keys appended on both sides, code where both sides added lines at the same
spot. Each is settled now; a change to the same existing lines still stops the update with the local branch untouched.
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "server"))
import _paths  # noqa: E402,F401

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-settle-state-")
import update_merge  # noqa: E402
import updater  # noqa: E402

_fails = []


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"  [{detail}]"))
    if not ok:
        _fails.append(name)


def git(repo, *args):
    r = subprocess.run(["git", *map(str, args)], cwd=repo, capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    assert r.returncode == 0, (args, r.stdout, r.stderr)
    return r.stdout.strip()


def write(repo, rel, text):
    p = Path(repo) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")


def commit(repo, msg):
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", msg)


def setup(base):
    remote = Path(base) / "release"
    remote.mkdir()
    git(remote, "init", "-q", "-b", "main")
    for repo in (remote,):
        git(repo, "config", "user.name", "Javis Test")
        git(repo, "config", "user.email", "javis-test@example.invalid")
    write(remote, "VERSION", "1.0.0\n")
    write(remote, "server/app.py", "import os\n\n\ndef a():\n    return 1\n\n\ndef z():\n    return 26\n")
    write(remote, "dashboard/i18n/vi.json", json.dumps({"a": "A", "b": "B"}, indent=2) + "\n")
    write(remote, "tests/python/route_table.json", json.dumps(["/a"], indent=2) + "\n")
    write(remote, "shared.txt", "base\n")
    commit(remote, "release one")
    install = Path(base) / "install"
    git(base, "clone", "-q", remote, install)
    git(install, "config", "user.name", "Javis Test")
    git(install, "config", "user.email", "javis-test@example.invalid")
    git(install, "switch", "-q", "-c", "local/custom")
    return remote, install


def use(install):
    updater.ROOT = install
    updater.release_source = lambda: ("origin", "main")


# ---------- pure helpers ----------
check("dicts: both append different keys", update_merge.merge_dicts({"a": 1}, {"a": 1, "x": 2}, {"a": 1, "y": 3})
      == {"a": 1, "y": 3, "x": 2})
check("dicts: release order kept, local edit kept",
      list(update_merge.merge_dicts({"a": 1, "b": 2}, {"a": 9, "b": 2}, {"b": 2, "a": 1})) == ["b", "a"]
      and update_merge.merge_dicts({"a": 1, "b": 2}, {"a": 9, "b": 2}, {"b": 2, "a": 1})["a"] == 9)
check("dicts: same key changed both ways stops", update_merge.merge_dicts({"a": 1}, {"a": 2}, {"a": 3}) is None)
check("dicts: removed locally stays removed", update_merge.merge_dicts({"a": 1, "b": 2}, {"a": 1}, {"a": 1, "b": 2})
      == {"a": 1})
conflict = "x\n<<<<<<< ours\nmine\n||||||| base\n=======\ntheirs\n>>>>>>> theirs\ny\n"
check("union: pure insertions keep both, ours first", update_merge.union_insertions(conflict) == "x\nmine\ntheirs\ny\n")
changed = "<<<<<<< ours\nmine\n||||||| base\nold\n=======\ntheirs\n>>>>>>> theirs\n"
check("union: a changed existing line stops", update_merge.union_insertions(changed) is None)
same_def = "<<<<<<< ours\ndef helper():\n    return 1\n||||||| base\n=======\ndef helper():\n    return 2\n>>>>>>> theirs\n"
check("union: both sides add the same function stops", update_merge.union_insertions(same_def) is None)
same_route = ('<<<<<<< ours\n@app.get("/x")\ndef mine():\n    pass\n||||||| base\n=======\n@app.get("/x")\n'
              'def theirs():\n    pass\n>>>>>>> theirs\n')
check("union: both sides add the same route stops", update_merge.union_insertions(same_route) is None)
bump = ('<<<<<<< ours\n  <link href="/static/console.css?v=152">\n||||||| base\n'
        '  <link href="/static/console.css?v=151">\n=======\n  <link href="/static/console.css?v=153">\n>>>>>>> theirs\n')
check("version: both bumped ?v= goes above both", update_merge.union_insertions(bump)
      == '  <link href="/static/console.css?v=154">\n')
bump_add = ('<<<<<<< ours\n  "/static/agent-groups.js?v=1",\n  "/static/workspace.js?v=38"\n||||||| base\n'
            '  "/static/workspace.js?v=36"\n=======\n  "/static/workspace.js?v=37"\n>>>>>>> theirs\n')
check("version: a local line added next to a bump is kept", update_merge.union_insertions(bump_add)
      == '  "/static/agent-groups.js?v=1",\n  "/static/workspace.js?v=39"\n')
real_edit = ('<<<<<<< ours\n  <link href="/static/a.css?v=2">\n||||||| base\n  <link href="/static/a.css?v=1">\n=======\n'
             '  <link href="/static/b.css?v=1">\n>>>>>>> theirs\n')
check("version: a real edit beside a bump still stops", update_merge.union_insertions(real_edit) is None)
check("blockers parsed from git's message", update_merge.untracked_blockers(
    "error: The following untracked working tree files would be overwritten by merge:\n\ta.bat\n\tsub/b.ps1\n"
    "Please move or remove them before you merge.\nAborting\n") == ["a.bat", "sub/b.ps1"])

previous_root, previous_source = updater.ROOT, updater.release_source
try:
    # ---------- everything mechanical at once: merges and commits ----------
    with tempfile.TemporaryDirectory(prefix="javis-settle-") as tmp:
        remote, install = setup(tmp)
        write(install, "server/app.py", "import os\n\n\ndef a():\n    return 1\n\n\ndef mine():\n    return 2\n"
                                        "\n\ndef z():\n    return 26\n")
        write(install, "dashboard/i18n/vi.json", json.dumps({"a": "A", "b": "B", "mine.k": "M"}, indent=2) + "\n")
        write(install, "tests/python/route_table.json", json.dumps(["/a", "/mine"], indent=2) + "\n")
        commit(install, "local feature")
        write(install, "watchdog.bat", "old local draft\n")          # untracked, the release ships it
        local = git(install, "rev-parse", "HEAD")

        write(remote, "VERSION", "2.0.0\n")
        write(remote, "server/app.py", "import os\n\n\ndef a():\n    return 1\n\n\ndef theirs():\n    return 3\n"
                                       "\n\ndef z():\n    return 26\n")
        write(remote, "dashboard/i18n/vi.json", json.dumps({"a": "A", "b": "B", "new.k": "N"}, indent=2) + "\n")
        write(remote, "tests/python/route_table.json", json.dumps(["/a", "/theirs"], indent=2) + "\n")
        write(remote, "watchdog.bat", "release copy\n")
        commit(remote, "release two")

        use(install)
        merged, safe = updater.merge_release()
        check("merge settled and committed", merged.returncode == 0 and safe, (merged.stdout, merged.stderr))
        check("release VERSION in place", (install / "VERSION").read_text(encoding="utf-8") == "2.0.0\n")
        check("local commit kept in history", git(install, "merge-base", "--is-ancestor", local, "HEAD") == "")
        check("still on the local branch", git(install, "branch", "--show-current") == "local/custom")
        check("tree clean", git(install, "status", "--porcelain", "--untracked-files=no") == "")
        app = (install / "server/app.py").read_text(encoding="utf-8")
        check("code: both added functions kept", "def mine()" in app and "def theirs()" in app and "<<<<" not in app)
        vi = json.loads((install / "dashboard/i18n/vi.json").read_text(encoding="utf-8"))
        check("i18n: both new keys", vi.get("mine.k") == "M" and vi.get("new.k") == "N", vi)
        check("route table: release copy (no generator in this repo)",
              json.loads((install / "tests/python/route_table.json").read_text(encoding="utf-8")) == ["/a", "/theirs"])
        check("blocker: release copy in place",
              (install / "watchdog.bat").read_text(encoding="utf-8") == "release copy\n")
        backups = list((Path(os.environ["JAVIS_STATE_DIR"]) / "update-backup").glob("*/watchdog.bat"))
        check("blocker: remembered for a rollback", [str(src.name) for src, _ in updater._MOVED_ASIDE] == ["watchdog.bat"])
        check("blocker: local draft kept in update-backup",
              len(backups) == 1 and backups[0].read_text(encoding="utf-8") == "old local draft\n", backups)

    # ---------- both sides bump the same cache number in index.html ----------
    with tempfile.TemporaryDirectory(prefix="javis-settle-") as tmp:
        remote, install = setup(tmp)
        page = '<head>\n  <link rel="stylesheet" href="/static/console.css?v={}">\n</head>\n'
        write(remote, "dashboard/index.html", page.format(151))
        commit(remote, "page")
        git(install, "pull", "-q", "origin", "main")
        write(install, "dashboard/index.html", page.format(152))
        commit(install, "local css")
        write(remote, "dashboard/index.html", page.format(152))
        write(remote, "VERSION", "2.0.0\n")
        write(remote, "shared.txt", "base\nrelease line\n")
        commit(remote, "release css")
        write(remote, "dashboard/index.html", page.format(153))
        commit(remote, "release css again")
        use(install)
        merged, safe = updater.merge_release()
        check("version bump: merge settled", merged.returncode == 0 and safe, (merged.stdout, merged.stderr))
        check("version bump: number above both sides",
              (install / "dashboard/index.html").read_text(encoding="utf-8") == page.format(154))

    # ---------- a real conflict still stops, and moved files come back ----------
    with tempfile.TemporaryDirectory(prefix="javis-settle-") as tmp:
        remote, install = setup(tmp)
        write(install, "shared.txt", "local edit\n")
        write(install, "dashboard/i18n/vi.json", json.dumps({"a": "A", "b": "B", "mine.k": "M"}, indent=2) + "\n")
        commit(install, "local edit")
        write(install, "draft.ps1", "my draft\n")
        before = git(install, "rev-parse", "HEAD")
        write(remote, "shared.txt", "release edit\n")
        write(remote, "dashboard/i18n/vi.json", json.dumps({"a": "A", "b": "B", "new.k": "N"}, indent=2) + "\n")
        write(remote, "draft.ps1", "release draft\n")
        commit(remote, "release edit")

        use(install)
        merged, safe = updater.merge_release()
        check("real conflict: update stops, abort is clean", merged.returncode != 0 and safe, merged.stderr)
        check("real conflict: HEAD untouched", git(install, "rev-parse", "HEAD") == before)
        check("real conflict: tree clean", git(install, "status", "--porcelain", "--untracked-files=no") == "")
        check("real conflict: local text kept", (install / "shared.txt").read_text(encoding="utf-8") == "local edit\n")
        check("real conflict: moved draft put back",
              (install / "draft.ps1").read_text(encoding="utf-8") == "my draft\n")
        detail = "\n".join((merged.stdout or "", merged.stderr or ""))
        check("real conflict: message names the file",
              "shared.txt" in updater.chan_doan_pull_hong(detail, merge_aborted=safe))

    # ---------- an insertion that breaks Python is not kept ----------
    with tempfile.TemporaryDirectory(prefix="javis-settle-") as tmp:
        remote, install = setup(tmp)
        write(install, "server/app.py", "import os\n\n\ndef a():\n    return 1\n\n\nif True:\n\n\ndef z():\n"
                                        "    return 26\n")
        commit(install, "local half block")
        write(remote, "server/app.py", "import os\n\n\ndef a():\n    return 1\n\n\nx = (\n\n\ndef z():\n"
                                       "    return 26\n")
        commit(remote, "release half block")
        before = git(install, "rev-parse", "HEAD")
        use(install)
        merged, safe = updater.merge_release()
        check("broken union: update stops", merged.returncode != 0 and safe)
        check("broken union: HEAD untouched", git(install, "rev-parse", "HEAD") == before)
finally:
    updater.ROOT, updater.release_source = previous_root, previous_source

print("\n" + ("ALL OK" if not _fails else "FAILED: " + "; ".join(_fails)))
raise SystemExit(1 if _fails else 0)
