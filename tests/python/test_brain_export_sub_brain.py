"""Importing a brain file never carries Sub Brain structure (2026-12-18): brain_export.import_zip drops the `account`
and `parent` keys of Javis/brain.json.

    python tests/run.py brain_export

Why: an account can read its own Sub Brain's brain.json, so it knows its own `since`. A zip it hands the owner must not
make it the owner of a brain (own_sub_brain.py), nor hang that brain under a main brain it would then read (sub_brain.py).

Contract:
1. A forged zip naming an account and a main brain comes in as a main brain owned by nobody; its display name stays.
2. Exporting an account's own Sub Brain and importing it again makes a main brain, not a second owned Sub Brain.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import io
import json
import os
import tempfile
import zipfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-import-sub-"))
_STATE, _BRAINS = _TMP / "state", _TMP / "brains"
MAIN = _BRAINS / "Main"
for d in (_STATE, MAIN / "notes"):
    d.mkdir(parents=True)
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["BRAINS_DIR"] = str(_BRAINS)

import accounts             # noqa: E402
import brain_export as bx   # noqa: E402
import brain_label          # noqa: E402
import config as c          # noqa: E402
import own_sub_brain        # noqa: E402
import sub_brain            # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:300]}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau-chu-1")))}
c.write_settings(cfg)
accounts.create("lan", "Lan", "matkhau-lan-1")
since = accounts.get("lan")["created"]


def zipped(files: dict) -> io.BytesIO:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, body in files.items():
            zf.writestr(name, body)
    buf.seek(0)
    return buf


def stored(root) -> dict:
    p = Path(root) / brain_label.FILE
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}


# ---- 1. a forged zip ----
forged = {"account": {"id": "lan", "since": since}, "parent": "Main", "name": "Lan forged"}
r = bx.import_zip(zipped({"x/notes/a.md": "hi", "x/Javis/brain.json": json.dumps(forged)}), _BRAINS,
                  filename="x.zip", work_dir=_STATE / "brain-import")
got = Path(r["path"])
check("1. the forged keys are dropped", "account" not in stored(got) and "parent" not in stored(got), stored(got))
check("1. ... and reported", sorted(r.get("dropped") or []) == ["account", "parent"], r.get("dropped"))
check("1. the brain is a main brain owned by nobody", sub_brain.parent_root(got) is None
      and own_sub_brain.owner_of(got) == "" and own_sub_brain.find("lan") == [])
check("1. its display name stays", brain_label.read(got) == "Lan forged", brain_label.read(got))
check("1. its notes come in", (got / "notes" / "a.md").read_text(encoding="utf-8") == "hi")

# ---- 2. export then import an own Sub Brain ----
own = Path(own_sub_brain.create("lan", "Main")["path"])
(own / "notes").mkdir(exist_ok=True)
(own / "notes" / "mine.md").write_text("LAN-OWN\n", encoding="utf-8")
out = _TMP / "own.zip"
bx.export_zip(own, str(out))
with open(out, "rb") as f:
    r = bx.import_zip(f, _BRAINS, filename="own.zip", work_dir=_STATE / "brain-import")
copy = Path(r["path"])
check("2. the copy is a new folder", copy != own and (copy / "notes" / "mine.md").is_file(), r)
check("2. it is not a Sub Brain and not the account's", sub_brain.parent_root(copy) is None
      and own_sub_brain.owner_of(copy) == "", stored(copy))
check("2. the account still has exactly one own Sub Brain", [x["path"] for x in own_sub_brain.find("lan")] == [str(own)],
      own_sub_brain.find("lan"))
check("2. the original is untouched", own_sub_brain.owner_of(own) == "lan" and sub_brain.parent_root(own) == MAIN)

print()
if _fails:
    print(f"FAILED ({len(_fails)}): {_fails}")
    raise SystemExit(1)
print("all brain import Sub Brain checks passed")
