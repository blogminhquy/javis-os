"""The project menu keeps its projects when another brain is made the default.

    python tests/run.py project_default_brain      (no network)

`GET /projects` matched `projects.brain` against the string the dashboard sent. The dashboard names the default brain
by the short name "brain" and any other brain by its path, so after "Make default" on brain X the menu of X asked for
"brain" and missed every project saved under X's path, while the projects of the old default (saved as "brain") showed
up in X. Pins the fix: the list matches every spelling of the brain, new projects store the canonical path, and a
repair moves the projects saved by the short name to the brain their chats live in.
"""
from _paths import ROOT, SERVER  # noqa: F401
import json
import os
import tempfile
from pathlib import Path

_STATE = tempfile.mkdtemp(prefix="javis-proj-default-")
os.environ["JAVIS_STATE_DIR"] = _STATE
os.environ["BRAINS_DIR"] = str(Path(_STATE) / "brains")
os.environ["JAVIS_SESSIONS_DB"] = str(Path(_STATE) / "sessions.db")

import main  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra)[:300] + "]") if extra and not cond else ""))
    if not cond:
        fails.append(name)


main.cfgmod.gate_active = lambda: False
client = TestClient(main.app, base_url="http://127.0.0.1")
store = main.get_store()

OLD = str(main._default_brain_dir().resolve())
SHOP = Path(main.BRAINS_DIR) / "Shop"
SHOP.mkdir(parents=True, exist_ok=True)
SHOP_P = str(SHOP.resolve())


def names(brain):
    r = client.get("/projects", params={"brain": brain})
    return sorted(p["name"] for p in r.json()["projects"])


# ── new projects store the canonical path ──
r = client.post("/projects", data={"name": "Mặc định A", "brain": "brain"})
pid_def = r.json()["id"]
check("a project made under the short name stores the default brain's path", store.get_project(pid_def)["brain"] == OLD,
      store.get_project(pid_def))
r = client.post("/projects", data={"name": "Shop A", "brain": SHOP_P + "/"})
pid_shop = r.json()["id"]
check("a trailing slash is stored as the same canonical path", store.get_project(pid_shop)["brain"] == SHOP_P,
      store.get_project(pid_shop))

# ── legacy rows, written by earlier versions with the short name ──
legacy_old = store.create_project("Cũ của mặc định", brain="brain")       # the old default's, it has a chat there
s1 = store.create_session(brain=OLD, channel="web")
store.set_project(s1, legacy_old)
legacy_empty = store.create_project("Cũ trống", brain="brain")             # no chat: goes to the default right now
check("before the switch the default's menu lists its projects",
      names("brain") == sorted(["Mặc định A", "Cũ của mặc định", "Cũ trống"]), names("brain"))
check("the shop's menu lists its project by path", names(SHOP_P) == ["Shop A"], names(SHOP_P))

# ── make Shop the default ──
r = client.post("/brains/default", data={"brain": SHOP_P})
check("Shop becomes the default", r.status_code == 200 and r.json().get("ok"), r.text)
check("the default brain is now Shop", str(main._default_brain_dir().resolve()) == SHOP_P)
check("the new default's menu (asked as 'brain') still lists the projects saved under its path",
      names("brain") == ["Shop A"], names("brain"))
check("the old default's projects stay with the old default", names(OLD) == sorted(["Mặc định A", "Cũ của mặc định",
                                                                                   "Cũ trống"]), names(OLD))

# ── a default switched by an earlier version: legacy short-name rows repaired by their chats ──
stale = store.create_project("Từ bản cũ", brain="brain")
s2 = store.create_session(brain=OLD, channel="web")
store.set_project(s2, stale)
lost = store.create_project("Thư mục đã mất", brain=str(Path(_STATE) / "brains" / "Gone"))
moved = main._rekey_projects()
check("the repair moves the short-name project to the brain its chats live in",
      store.get_project(stale)["brain"] == OLD, store.get_project(stale))
check("a project of a folder that is gone keeps its value", store.get_project(lost)["brain"].endswith("/Gone"))
check("the repair moved exactly the short-name project", moved == 1, moved)
check("the repair is idempotent", main._rekey_projects() == 0)
check("the new default's menu does not get the old default's projects", names("brain") == ["Shop A"], names("brain"))

# ── ordering by the short name reaches projects saved by path ──
pid_shop2 = client.post("/projects", data={"name": "Shop B", "brain": "brain"}).json()["id"]
r = client.post("/projects/order", data={"brain": "brain", "order": json.dumps([pid_shop2, pid_shop])})
check("ordering the default by its short name orders its projects", r.json().get("ordered") == 2, r.text)
got = [p["id"] for p in client.get("/projects", params={"brain": "brain"}).json()["projects"]]
check("the order comes back", got == [pid_shop2, pid_shop], got)

if fails:
    print(f"\n{len(fails)} FAIL")
    raise SystemExit(1)
print("\nall ok")
