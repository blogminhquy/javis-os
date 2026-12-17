"""E2: a plugin adds one item to the dashboard menu and the words of its label; an account sees only granted brains.

    python tests/run.py plugin_menu      (no network)

1. plugin_menu.menu_of checks a manifest's `menu`: one of the five groups (none given: System), a short plain label,
   an icon of the dashboard's set, a page path that cannot climb out. One item only: a list is refused.
2. strings_of keeps only the languages Javis knows, short plain words under plain keys, at most 60 per language.
3. item() draws only a page the plugin registered itself as a GET route, and files the words under plugin.<slug>.
4. GET /ui/plugin-menu: the owner sees a loaded plugin's item; another account sees it only when the provider lets it
   open that exact page (or the page is public); no plugin, no item.
5. GET /me/brains: an account gets only the brains it may open, each saying whether it may write there; the owner gets
   the full list.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-e2-"))
_STATE, _BRAINS = _TMP / "state", _TMP / "brains"
for d in (_STATE / "plugins", _BRAINS / "Main" / "notes", _BRAINS / "Lan" / "Javis", _BRAINS / "Other" / "notes"):
    d.mkdir(parents=True)
(_BRAINS / "Lan" / "Javis" / "brain.json").write_text(json.dumps({"parent": "Main"}), encoding="utf-8")
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["BRAINS_DIR"] = str(_BRAINS)
os.environ["JAVIS_ENABLE_USER_PLUGINS"] = "true"

import plugin_menu as pm  # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:300]}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


# ---- 1. menu_of ----
m, why = pm.menu_of({"page": "", "menu": {"label": "members", "icon": "users"}})
check("1. a menu with no group goes to the System group", m == {"label": "members", "icon": "users",
      "group": "he_thong", "page": ""} and not why, (m, why))
check("1. no menu, no item and no error", pm.menu_of({"page": ""}) == (None, ""))
for g in pm.GROUPS:
    check(f"1. group {g} is taken", pm.menu_of({"menu": {"label": "x", "icon": "users", "group": g}})[0]["group"] == g)
for bad, label in [({"label": "x", "icon": "users", "group": "tien_ich"}, "a new group"),
                   ({"label": "x" * 41, "icon": "users"}, "a label over 40 characters"),
                   ({"label": "", "icon": "users"}, "an empty label"),
                   ({"label": "a\u202eb", "icon": "users"}, "a label with a direction override"),
                   ({"label": "x", "icon": "not-an-icon-we-ship"}, "an icon the dashboard does not have"),
                   ({"label": "x", "icon": "<svg>"}, "markup as the icon"),
                   ({"label": "x", "icon": "users", "page": "../../brains"}, "a page that climbs out"),
                   ({"label": "x", "icon": "users", "page": "a//b"}, "a page with an empty part")]:
    got, why = pm.menu_of({"menu": bad})
    check(f"1. refused: {label}", got is None and why, (got, why))
got, why = pm.menu_of({"menu": [{"label": "a", "icon": "users"}, {"label": "b", "icon": "users"}]})
check("1. a list of items is refused (one item per plugin)", got is None and why, (got, why))
check("1. no icon given: the puzzle icon", pm.menu_of({"menu": {"label": "x"}})[0]["icon"] == "puzzle")
check("1. the menu page follows the manifest page when not given",
      pm.menu_of({"page": "settings", "menu": {"label": "x", "icon": "users"}})[0]["page"] == "settings")
check("1. the icon set is read from the dashboard", "users" in pm.icon_names() and len(pm.icon_names()) > 100)

# ---- 2. strings_of ----
s = pm.strings_of({"strings": {"vi": {"members": "Thành viên", "Bad Key": "x", "long": "x" * 201, "ctl": "a\x07b"},
                               "en": {"members": "Members"}, "xx-made-up": {"members": "?"}, "de": "not a table"}},
                  ["vi", "en"])
check("2. vi and en kept, an unknown language left out", set(s) == {"vi", "en"}, s)
check("2. bad keys, too long and control characters left out", s["vi"] == {"members": "Thành viên"}, s)
many = pm.strings_of({"strings": {"en": {f"k{i}": "w" for i in range(80)}}}, ["en"])
check("2. at most 60 words per language", len(many["en"]) == pm.KEYS_MAX)
check("2. no strings: nothing", pm.strings_of({}, ["vi"]) == {})

# ---- 3. item ----
menu = pm.menu_of({"page": "", "menu": {"label": "members", "icon": "users", "group": "viec"}})[0]
routes = [{"path": "", "methods": ("GET",), "public": False}, {"path": "api", "methods": ("POST",), "public": False}]
it = pm.item("team-demo", menu, s, routes)
check("3. the item opens the plugin's own page", it and it["id"] == "ext:team-demo" and it["path"] == "/ext/team-demo/"
      and it["group"] == "viec", it)
check("3. the label names a word filed under plugin.<slug>.", it["label_key"] == "plugin.team-demo.members"
      and it["strings"]["vi"] == {"plugin.team-demo.members": "Thành viên"}, it)
check("3. a page the plugin did not register as GET draws no item",
      pm.item("team-demo", {**menu, "page": "api"}, s, routes) is None
      and pm.item("team-demo", {**menu, "page": "nope"}, s, routes) is None)
other = pm.menu_of({"menu": {"label": "x", "icon": "users", "page": "/ext/other-plugin/"}})[0]
check("3. a path written like another plugin's page stays under this plugin, and draws nothing it did not register",
      pm.item("team-demo", other, s, routes) is None)
plain = pm.item("team-demo", {**menu, "label": "Người dùng"}, s, routes)
check("3. a label that is no key is shown as written", plain["label"] == "Người dùng" and plain["label_key"] == "")

# ---- 4. the route ----
import access  # noqa: E402
import accounts  # noqa: E402
import config as c  # noqa: E402
import main  # noqa: E402
import plugins_host  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau-chu-1")))}
c.write_settings(cfg)
accounts.create("lan", "Lan", "matkhau-lan-1")

ALLOW = {"page": True, "brains": {"Lan", "Main"}, "write": {"Lan"}}


def provider(q):
    if q.get("user_id") != "lan":
        return False
    if q.get("kind") == "brain":
        return q.get("brain") in ALLOW["brains"]
    if q.get("kind") == "brain_write":
        return q.get("brain") in ALLOW["write"]
    if q.get("need") == access.MEMBER:
        return True
    if q.get("need") == access.PLUGIN:
        return ALLOW["page"] and q.get("path") == "/ext/team-demo/"
    return False


access.set_provider(provider, "test-e2")
LOCAL = {"host": "localhost"}
owner = TestClient(main.app)
owner.post("/auth/login", data={"username": "admin", "password": "matkhau-chu-1"}, headers=LOCAL)
lan = TestClient(main.app)
r = lan.post("/auth/login", data={"username": "lan", "password": "matkhau-lan-1"}, headers=LOCAL)
check("4. the account signs in", r.status_code == 200, r.text[:200])


def menu_of(client):
    r = client.get("/ui/plugin-menu", headers=LOCAL)
    return r.status_code, (r.json().get("items") if r.status_code == 200 else r.text)


code, items = menu_of(owner)
check("4. no plugin: no item, for the owner", code == 200 and items == [], items)
code, items = menu_of(lan)
check("4. no plugin: no item, for the account", code == 200 and items == [], items)

pdir = _STATE / "plugins" / "team-demo"
pdir.mkdir()
(pdir / "plugin.yaml").write_text(
    "name: Team demo\nslug: team-demo\nenabled: true\npage: \"\"\n"
    "menu:\n  label: members\n  icon: users\n  group: he_thong\n"
    "strings:\n  vi: {members: \"Thành viên\"}\n  en: {members: \"Members\"}\n", encoding="utf-8")
(pdir / "plugin.py").write_text(
    "def register(ctx):\n    ctx.register_http('', lambda request, ctx: '<p>page</p>')\n", encoding="utf-8")
plugins_host.invalidate()

code, items = menu_of(owner)
check("4. the owner sees the plugin's item", code == 200 and len(items) == 1 and items[0]["id"] == "ext:team-demo"
      and items[0]["strings"]["en"] == {"plugin.team-demo.members": "Members"}, items)
code, items = menu_of(lan)
check("4. the account sees it while it may open that page", code == 200 and [i["id"] for i in items] == ["ext:team-demo"],
      items)
check("4. ...and the page itself opens for it", lan.get("/ext/team-demo/", headers=LOCAL).status_code == 200)
ALLOW["page"] = False
code, items = menu_of(lan)
check("4. not allowed to open the page: the item is hidden", code == 200 and items == [], items)
check("4. ...and the page refuses it too", lan.get("/ext/team-demo/", headers=LOCAL).status_code == 403)
(pdir / "plugin.py").write_text(
    "def register(ctx):\n    ctx.register_http('', lambda request, ctx: '<p>page</p>', public=True)\n", encoding="utf-8")
plugins_host.invalidate()
code, items = menu_of(lan)
check("4. a public page shows its item to the account", code == 200 and len(items) == 1, items)
(pdir / "plugin.yaml").write_text(
    "name: Team demo\nslug: team-demo\nenabled: true\npage: \"\"\nmenu:\n  label: x\n  group: tien_ich\n",
    encoding="utf-8")
plugins_host.invalidate()
code, items = menu_of(owner)
check("4. a menu in a group that does not exist draws nothing", code == 200 and items == [], items)
check("4. ...and the plugin itself still loads", any(p["slug"] == "team-demo" and p["loaded"]
                                                     for p in plugins_host.describe(None)))

# ---- 5. /me/brains ----
r = lan.get("/me/brains", headers=LOCAL)
names = {b["name"]: b for b in r.json().get("brains", [])} if r.status_code == 200 else {}
check("5. the account gets only granted brains", r.status_code == 200 and set(names) == {"Lan", "Main"}, r.text[:300])
check("5. each says whether it may write there", names.get("Lan", {}).get("writable") is True
      and names.get("Main", {}).get("writable") is False, names)
check("5. the folder of all brains is not given to the account", "dir" not in r.json())
check("5. a sub brain still names its main brain", names.get("Lan", {}).get("parent") == "Main", names)
ALLOW["brains"] = {"Lan"}
r = lan.get("/me/brains", headers=LOCAL)
check("5. a grant taken back drops the brain at once", [b["name"] for b in r.json()["brains"]] == ["Lan"], r.text[:300])
r = owner.get("/me/brains", headers=LOCAL)
check("5. the owner gets every brain", r.status_code == 200 and {b["name"] for b in r.json()["brains"]}
      >= {"Lan", "Main", "Other"}, r.text[:300])
check("5. the account cannot read the owner's list", lan.get("/brains", headers=LOCAL).status_code == 403)

print("\nALL OK" if not _fails else f"\nFAILED ({len(_fails)}): " + ", ".join(_fails))
raise SystemExit(1 if _fails else 0)
