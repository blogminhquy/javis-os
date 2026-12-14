"""The Javis Gate card of the Apps page, server side (#1726).

    python tests/run.py gate_brain_card -v      (no network)

GET /gate/brains feeds the card: whether the Javis Gate package is installed, its page, and the brain the Gate writes
to when an outside AI names none. 2026-12-14 (owner's call): that brain is the owner's default brain, the one starred
in the brain picker, and the Gate's own selector (POST /gate/default-brain, settings key `gate_default_brain`) is gone.
Locks: the card follows the star, an old saved choice no longer counts, the save route is gone, and the card only shows
while the Javis Gate package is installed.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import shutil
import sys
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="gate-brain-card-"))
for name in ("Brain Default", "Cá Nhân"):
    (_TMP / "brains" / name).mkdir(parents=True, exist_ok=True)
os.environ["JAVIS_STATE_DIR"] = str(_TMP / "state")
os.environ["BRAINS_DIR"] = str(_TMP / "brains")
(_TMP / "state").mkdir(parents=True, exist_ok=True)

from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402
import default_brain  # noqa: E402
import gate_brain  # noqa: E402
import packs  # noqa: E402
import plugins_host  # noqa: E402

main.cfgmod.gate_active = lambda: False
fails = []


def check(name, cond, info=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or info is None else f"  ({info!r})"))
    if not cond:
        fails.append(name)


c = TestClient(main.app, base_url="http://127.0.0.1:8080")
BRAINS = _TMP / "brains"

d = c.get("/gate/brains").json()
check("no star moved yet: the Gate writes to Brain Default", (d.get("brain") or {}).get("folder") == "Brain Default", d)
check("no Javis Gate package: the card stays hidden", d.get("installed") is False)
check("the card no longer carries a brain list for a select", "brains" not in d and "default" not in d, d)

ok, _ = default_brain.set_folder(BRAINS, "Cá Nhân")
d = c.get("/gate/brains").json()
check("starring another brain moves the Gate with it", ok and (d.get("brain") or {}).get("name") == "Cá Nhân", d)
check("and the Gate's rules agree", (gate_brain.default_brain() or {}).get("folder") == "Cá Nhân")

main.cfgmod.update_settings({"gate_default_brain": "Brain Default"})
check("an old choice saved by the removed selector no longer counts",
      (gate_brain.default_brain() or {}).get("folder") == "Cá Nhân")

r = c.post("/gate/default-brain", json={"brain": "Brain Default"})
check("the selector's save route is gone", r.status_code in (404, 405), r.status_code)

shutil.rmtree(BRAINS / "Cá Nhân")
d = c.get("/gate/brains").json()
check("the starred brain's folder is missing: no brain on the card (the Gate falls back to the brain used last)",
      d.get("brain") is None and gate_brain.default_brain() is None, d)

# The Javis Gate package installed: the card shows, with the package's page.
fake = _TMP / "packs" / "javis.gate" / "plugins" / "javis-gate"
fake.mkdir(parents=True)
packs.plugin_dirs = lambda: [("javis.gate", fake)]
plugins_host.describe = lambda *a, **k: [{"slug": "javis-gate", "page": "/ext/javis-gate/"}]
d = c.get("/gate/brains").json()
check("with the Javis Gate package the card shows", d.get("installed") is True, d)
check("with a link to the package's page", d.get("page") == "/ext/javis-gate/", d)

print(("FAILED: " + str(len(fails))) if fails else "all ok")
sys.exit(1 if fails else 0)
