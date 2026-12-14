"""A folder outside the brain list used as a brain is recorded, and still accepted.

    python tests/run.py brain_scope      (no network)

A brain is a folder directly under BRAINS_DIR, yet the chat resolver and the hub's vault header accept any existing
folder. Before that is locked (step 2), `server/brain_scope.py` records where it happens.

Contract:
1. A folder directly under BRAINS_DIR is a brain of the list. BRAINS_DIR itself, a hidden folder in it, a folder
   deeper inside a brain and a folder elsewhere are not.
2. Using a brain of the list records nothing.
3. Using a folder outside the list records one line per folder and entry point, with the path, the entry point and
   the user, and records it once however often it is used.
4. Nothing is refused: `main._brain_root` and `mcp_hub.resolve_vault` return what they returned before.
5. The record never grows without bound, and a record that cannot be written does not break the caller.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-brain-scope-"))
_STATE = _TMP / "state"
_BRAINS = _TMP / "brains"
_OUTSIDE = _TMP / "elsewhere" / "My Vault"
for d in (_STATE, _BRAINS / "Work", _BRAINS / "Work" / "notes", _BRAINS / ".trash", _OUTSIDE):
    d.mkdir(parents=True)
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["BRAINS_DIR"] = str(_BRAINS)

import brain_scope as bs   # noqa: E402
import main                # noqa: E402
import mcp_hub             # noqa: E402

_fails = []
LOG = _STATE / bs.LOG_NAME


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {detail}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


def rows():
    return [json.loads(x) for x in LOG.read_text(encoding="utf-8").splitlines()] if LOG.exists() else []


# 1. What is in the list
check("a folder under BRAINS_DIR is a brain", bs.listed(_BRAINS / "Work", _BRAINS))
check("so is the default brain", bs.listed(main._default_brain_dir(), _BRAINS))
check("BRAINS_DIR itself is not", not bs.listed(_BRAINS, _BRAINS))
check("a hidden folder in it is not", not bs.listed(_BRAINS / ".trash", _BRAINS))
check("a folder inside a brain is not", not bs.listed(_BRAINS / "Work" / "notes", _BRAINS))
check("a folder elsewhere is not", not bs.listed(_OUTSIDE, _BRAINS))
check("a path written another way is the same brain", bs.listed(str(_BRAINS / "Work" / "notes" / ".."), _BRAINS))

# 2. A brain of the list records nothing
check("the listed brain is returned as given", main._brain_root(str(_BRAINS / "Work")) == str(_BRAINS / "Work"))
check("the default brain by its short name", main._brain_root("brain") == str(main._default_brain_dir()))
check("a folder that is gone falls back to the default",
      main._brain_root(str(_TMP / "gone")) == str(main._default_brain_dir()))
check("none of these is recorded", rows() == [])

# 3 and 4. A folder outside the list: accepted as before, recorded once
check("an outside folder is still accepted", main._brain_root(str(_OUTSIDE)) == str(_OUTSIDE))
got = rows()
check("and recorded with its path", len(got) == 1 and got[0]["path"] == str(_OUTSIDE.resolve()), str(got))
check("with the entry point", got and got[0]["where"].startswith("chat:"), str(got))
check("with a user field and a time", got and "user" in got[0] and got[0]["ts"] > 0)
for _ in range(50):
    main._brain_root(str(_OUTSIDE))
check("used again from the same place: still one line", len(rows()) == 1)

root, source, bad = mcp_hub.resolve_vault(str(_OUTSIDE))
check("the hub still accepts an outside vault header", (root, source, bad) == (str(_OUTSIDE.resolve()), "header", ""))
got = rows()
check("the hub records it as its own entry point",
      len(got) == 2 and got[1]["where"] == "hub:vault-header" and got[1]["path"] == str(_OUTSIDE.resolve()), str(got))
mcp_hub.resolve_vault(str(_BRAINS / "Work"))
check("a listed brain through the hub records nothing", len(rows()) == 2)
check("recorded() reads the lines back", [r["where"] for r in bs.recorded()] == [r["where"] for r in got])

# 5. Bounded, and never in the way
LOG.write_text("\n".join(json.dumps({"ts": 1, "path": "/x/%d" % i, "where": "old", "user": ""})
                         for i in range(6000)) + "\n", encoding="utf-8")
check("the test file is past the limit", LOG.stat().st_size > bs.MAX_BYTES)
bs.note(_TMP / "elsewhere", _BRAINS, "test:rotate")
check("past the limit the older half is dropped", LOG.stat().st_size < bs.MAX_BYTES and rows()[-1]["where"] == "test:rotate")
_real = bs._log_path
try:
    bs._log_path = lambda: _TMP / "no-such-folder" / "x.jsonl"
    check("a record that cannot be written does not raise", bs.note(_TMP, _BRAINS, "test:unwritable") is True)
finally:
    bs._log_path = _real
check("a value that is not a path does not raise", bs.note("\0bad", _BRAINS, "test:bad") in (True, False))
main._brain_paths_changed()
check("after brains change the answer is decided again", bs._listed == {})

if _fails:
    raise SystemExit(f"FAILED: {_fails}")
print("ALL OK")
