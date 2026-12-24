"""POST /brains/share: the owner opens a brain to the coworkers of the others, or closes it (brain_wall.py, 2026-12-23).

    python tests/run.py brain_share_route
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import sys
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-share-")).resolve()
os.environ["JAVIS_STATE_DIR"] = str(_TMP / "state")
os.environ["BRAINS_DIR"] = str(_TMP / "brains")
os.environ["JAVIS_ALLOWED_HOSTS"] = "testserver"
for n in ("Brain Default", "Shop"):
    (_TMP / "brains" / n / "notes").mkdir(parents=True)

import brain_wall  # noqa: E402
import main  # noqa: E402
import mcp_hub  # noqa: E402
import turn_context  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

_fails = []


def check(name, cond, extra=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or extra is None else f"  [{extra}]"))
    if not cond:
        _fails.append(name)


HOME, SHOP = _TMP / "brains" / "Brain Default", _TMP / "brains" / "Shop"
(SHOP / "notes" / "x.md").write_text("shop words", encoding="utf-8")
cl = TestClient(main.app)
rows = lambda: {b["name"]: b["shared"] for b in cl.get("/brains").json()["brains"]}   # noqa: E731
check("every brain starts closed", rows() == {"Brain Default": False, "Shop": False}, rows())
check("the list says how this machine holds them", cl.get("/brains").json()["wall"] in ("hard", "soft"))
r = cl.post("/brains/share", data={"brain": "path:" + str(SHOP), "on": "1"})
check("open one", r.status_code == 200 and r.json()["shared"] is True and rows()["Shop"] is True, r.text)


def bound(fn, **keys):
    t = turn_context.make("dashboard", la_chu=True)
    t["brain"] = "path:" + str(HOME)
    t.update(keys)
    tok = turn_context.bind(t)
    try:
        return fn()
    finally:
        turn_context.reset(tok)


read = lambda p, **k: mcp_hub._other_brain_path(str(HOME), p, **k)   # noqa: E731
want = SHOP / "notes" / "x.md"
check("the hub's file tools read it, by either spelling",
      bound(lambda: read(str(want)), assistant="lan") == want and bound(lambda: read("../Shop/notes/x.md"), assistant="lan") == want)
check("a customer bot does not", bound(lambda: read(str(want), for_bot=True), bot_id="b") is None)
own = HOME / "Javis" / "brain.json"
check("a coworker does not write the switch of its own brain",
      bound(lambda: mcp_hub._ghi_vung_bao_ve(own, str(HOME), None, "full"), assistant="lan").startswith("ERROR"))
check("the owner's chat does", bound(lambda: mcp_hub._ghi_vung_bao_ve(own, str(HOME), None, "full")) == "")
r = cl.post("/brains/share", data={"brain": "Shop", "on": ""})
check("close it again, by folder name", r.json()["shared"] is False and not brain_wall.shared(SHOP))
check("then the hub does not read it", bound(lambda: read(str(want)), assistant="lan") is None)
for bad in ("Nowhere", "path:" + str(_TMP), "path:" + str(_TMP / "brains")):
    check(f"no such brain: {bad.replace(str(_TMP), '')}", cl.post("/brains/share", data={"brain": bad, "on": "1"}).status_code == 404)
cl.post("/brains/share", data={"brain": "Shop", "on": "1"})
check("delete it, make one of the same name: closed", cl.post("/brains/delete", data={"name": "Shop", "confirm": "Shop"}).json().get("ok")
      and cl.post("/brains/new", data={"name": "Shop"}).json().get("ok") and rows()["Shop"] is False, rows())
r = cl.post("/brains/new", data={"name": "Tet", "parent": "Shop"})
check("a sub brain made here reads its main brain", str(SHOP) in brain_wall.wall(_TMP / "brains" / "Tet").read_only, r.text)
agents = main._agents_dir("brain")
(agents / "lan.md").write_text("---\nname: Lan\nrole: Writer\n---\nWrite.\n", encoding="utf-8")
check("a coworker's instructions carry the rule", "The other brains of this Javis are closed to you"
      in main._workflow_agent_helpers("brain", None)[1]("lan")[1])

print()
if _fails:
    print(f"{len(_fails)} FAILED: " + "; ".join(_fails))
    sys.exit(1)
print("ALL PASS")
