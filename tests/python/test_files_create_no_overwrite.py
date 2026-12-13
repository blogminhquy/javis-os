"""Creating or renaming a file never replaces another file. Run by hand or in CI:

    python tests/run.py files_create_no_overwrite

No network. "New file" in the dashboard used to send an empty save to /files/write, so a name that was
already taken lost its whole content, and /files/rename onto a taken name destroyed that other file
(Path.rename replaces silently on Linux and macOS). Covers: create=1 refuses a taken name with 409 and
code "exists", the old content stays, two creates at the same moment have exactly one winner, a plain
save (the editor) still replaces, a rename onto another file is refused and both files stay.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401  - puts server/ on sys.path (tests/python/_paths.py)
import asyncio
import json
import os
import sys
import tempfile
import threading
from pathlib import Path

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-createtest-"))

import main  # noqa: E402

_fails = []


def check(name, cond):
    print(("ok  " if cond else "FAIL ") + name)
    if not cond:
        _fails.append(name)


BRAIN = Path(tempfile.mkdtemp(prefix="javis-createbrain-")).resolve()
(BRAIN / "note.md").write_text("old content that must survive", encoding="utf-8")
(BRAIN / "other.md").write_text("the other file", encoding="utf-8")
(BRAIN / "Projects").mkdir()

_orig_brain_root = main._brain_root
main._brain_root = lambda brain: str(BRAIN)
os.environ["JAVIS_FILES_ROOT"] = "brain"   # paths below are relative to the brain


def call(coro):
    """Run a route function; returns (status, body) whether it answered a dict or a JSONResponse."""
    r = asyncio.run(coro)
    if isinstance(r, dict):
        return 200, r
    return r.status_code, json.loads(bytes(r.body).decode("utf-8"))


def text(name):
    return (BRAIN / name).read_text(encoding="utf-8")


try:
    # ---- 1. create=1 makes a new file ----
    st, body = call(main.files_write(brain="brain", path="new.md", content="", create="1"))
    check("create: a free name is created", st == 200 and body.get("ok") is True and (BRAIN / "new.md").is_file())
    st, body = call(main.files_write(brain="brain", path="Projects/plan.md", content="# Plan", create="1"))
    check("create: the content given is written", st == 200 and text("Projects/plan.md") == "# Plan")

    # ---- 2. create=1 on a taken name: refused, old content intact ----
    st, body = call(main.files_write(brain="brain", path="note.md", content="", create="1"))
    check("create: a taken name answers 409", st == 409)
    check("create: the answer carries code 'exists' and a sentence", body.get("code") == "exists" and bool(body.get("error")))
    check("CANARY: the existing file keeps its content", text("note.md") == "old content that must survive")
    st, body = call(main.files_write(brain="brain", path="Projects", content="", create="1"))
    check("create: a folder of that name is also 'exists'", st == 409 and body.get("code") == "exists"
          and (BRAIN / "Projects").is_dir())

    # ---- 3. two creates of one name at the same moment: exactly one winner ----
    results = []
    gate = threading.Barrier(8)

    def racer(i):
        gate.wait()
        results.append((i,) + call(main.files_write(brain="brain", path="race.md", content=f"writer {i}", create="1")))

    threads = [threading.Thread(target=racer, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    winners = [r for r in results if r[1] == 200]
    check("race: exactly one of eight creates wins", len(winners) == 1)
    check("race: the others are told the name is taken",
          sorted(r[1] for r in results) == [200] + [409] * 7)
    check("race: the file holds the winner's content", winners and text("race.md") == f"writer {winners[0][0]}")

    # ---- 4. a plain save (the editor) still replaces, as before ----
    # (called directly, a missing form field is not filled in by FastAPI, so the editor's "no create" is create="")
    st, body = call(main.files_write(brain="brain", path="new.md", content="saved by the editor", create=""))
    check("save without create: still writes over the open file", st == 200 and text("new.md") == "saved by the editor")
    st, body = call(main.files_write(brain="brain", path="new.md", content="again", create="0"))
    check("save with create=0: same as a plain save", st == 200 and text("new.md") == "again")

    # ---- 5. rename onto another file: refused, both stay ----
    st, body = call(main.files_rename(brain="brain", path="note.md", newname="other.md"))
    check("rename: a name owned by another file answers 409 with code 'exists'",
          st == 409 and body.get("code") == "exists")
    check("CANARY: rename destroyed neither file",
          text("note.md") == "old content that must survive" and text("other.md") == "the other file")
    st, body = call(main.files_rename(brain="brain", path="note.md", newname="Projects"))
    check("rename: a folder of that name is refused too", st == 409 and (BRAIN / "note.md").is_file())
    st, body = call(main.files_rename(brain="brain", path="note.md", newname="renamed.md"))
    check("rename: a free name still works", st == 200 and text("renamed.md") == "old content that must survive"
          and not (BRAIN / "note.md").exists())
    st, body = call(main.files_rename(brain="brain", path="renamed.md", newname="Renamed.md"))
    check("rename: the same file under another letter case is allowed",
          st == 200 and text("Renamed.md") == "old content that must survive")
    st, body = call(main.files_rename(brain="brain", path="missing.md", newname="x.md"))
    check("rename: a missing file is still 404", st == 404)
finally:
    main._brain_root = _orig_brain_root
    os.environ.pop("JAVIS_FILES_ROOT", None)

if _fails:
    print(f"\n{len(_fails)} FAILED: " + "; ".join(_fails))
    sys.exit(1)
print("\nall ok")
