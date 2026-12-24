"""Locked menu items for paid features (server/locked_slots.py, 2026-12-21).

    python tests/run.py locked_slots      (no network)

1. plugin_menu.menu_of takes `unlocks` only for a known slot (the item then sits in the slot's group); any other value
   leaves the menu out with a reason, like any other wrong field. item() says which slot it unlocks and where it sits.
2. The intro page's state comes from the Store catalog: "upgrade" when it (or, since 2026-12-24, the core's built-in paid
   catalog) lists the slot's pack, "soon" otherwise. The
   upgrade link is the entry's purchase link or homepage when it is a plain https address, else the default page.
3. GET /ui/plugin-menu: the owner gets the locked item with its state (from the catalog cache, no network); an account
   that is not the owner never gets one. POST /ui/locked-slots/notify is the owner's only and takes known slots only.
4. Unlocking: a bundled plugin whose menu item unlocks the slot hides the locked item and carries the slot; a user
   plugin keeps its item but not the unlock, and the locked item stays.
5. "Tell me when it is out": once the catalog lists the pack, ONE bell notice and the flag is cleared; nothing while it
   is not listed; an installed pack only clears the flag. The Store update check (pack_updates.check) runs it.
6. The dashboard: a locked item sits right after its page, a plugin item that unlocks it takes the same spot, and a
   member's menu never holds it (rail-layout.js, run in node).
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-locked-"))
_STATE, _BRAINS = _TMP / "state", _TMP / "brains"
for d in (_STATE / "plugins", _STATE / "bundled", _BRAINS / "Main" / "notes"):
    d.mkdir(parents=True)
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["BRAINS_DIR"] = str(_BRAINS)
os.environ["JAVIS_ENABLE_USER_PLUGINS"] = "true"

import locked_slots as ls  # noqa: E402
import plugin_menu as pm  # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:300]}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


# ---- 1. menu_of / item ----
m, why = pm.menu_of({"menu": {"label": "Staff", "icon": "users", "unlocks": "staff"}})
check("1. a known slot is taken", m and m.get("unlocks") == "staff" and not why, (m, why))
m, why = pm.menu_of({"menu": {"label": "Staff", "icon": "users", "group": "viec", "unlocks": "staff"}})
_routes = [{"path": "", "methods": ("GET",), "public": False}]
check("1. the item sits in the slot's group whatever group says",
      pm.item("biz", m, {}, _routes)["group"] == "he_thong", m)
check("1. ...and without the unlock it keeps its own group",
      pm.item("biz", {k: v for k, v in m.items() if k != "unlocks"}, {}, _routes)["group"] == "viec")
for bad, label in [("payroll", "an unknown slot"), ("Staff", "a slot in the wrong case"), (["staff"], "a list"),
                   ({"id": "staff"}, "a mapping"), (1, "a number")]:
    got, why = pm.menu_of({"menu": {"label": "x", "icon": "users", "unlocks": bad}})
    check(f"1. ignored, item kept: {label}", got and "unlocks" not in got and not why, (got, why))
m, why = pm.menu_of({"menu": {"label": "x", "icon": "users", "unlocks": ""}})
check("1. an empty unlocks is no unlock", m and "unlocks" not in m and not why, (m, why))
check("1. a menu with no unlocks is exactly as before",
      pm.menu_of({"menu": {"label": "x", "icon": "users"}})[0] == {"label": "x", "icon": "users", "group": "he_thong",
                                                                    "page": ""})
routes = [{"path": "", "methods": ("GET",), "public": False}]
it = pm.item("biz", pm.menu_of({"menu": {"label": "Staff", "icon": "users", "unlocks": "staff"}})[0], {}, routes)
check("1. the item says which slot it unlocks and the page it follows",
      it["unlocks"] == "staff" and it["after"] == "settings" and it["group"] == "he_thong", it)
check("1. an ordinary item carries no unlock", "unlocks" not in pm.item(
    "biz", pm.menu_of({"menu": {"label": "x", "icon": "users"}})[0], {}, routes))

# ---- 2. state and link ----
biz = {"id": "javis.business", "homepage": "https://javisos.com/biz",
       "listing": {"purchase_url": "https://my.javisos.com/buy"}}
got = ls.locked([], packs=[{"id": "javis.zalo"}])[0]
check("2. not in the index: the built-in paid entry, upgrade through its Store card (2026-12-24)",
      got["state"] == "upgrade" and got["store"] is True and got["upgrade_url"] == "https://my.javisos.com/buy", got)
import paid_packs  # noqa: E402
_catalog = dict(paid_packs.CATALOG)
paid_packs.CATALOG.clear()
check("2. not listed anywhere: soon", ls.locked([], packs=[{"id": "javis.zalo"}])[0]["state"] == "soon")
paid_packs.CATALOG.update(_catalog)
got = ls.locked([], packs=[biz])[0]
check("2. listed: upgrade, with the purchase link", got["state"] == "upgrade"
      and got["upgrade_url"] == "https://my.javisos.com/buy" and got["id"] == "lock:staff", got)
check("2. no purchase link: the homepage",
      ls.upgrade_url({"homepage": "https://javisos.com/biz", "listing": {"purchase_url": ""}}) == "https://javisos.com/biz")
for bad in ("http://example.com/x", "https://example.com/buy", "https://javisos.com.evil.example/x",
            "https://notjavisos.com/x", "javascript:alert(1)", "https://", "https://exa mple.com", "https://a\"b.com",
            "https://example.com/" + "x" * 400, "//example.com", None, 5):
    check(f"2. unsafe link {str(bad)[:30]!r} falls back to the default",
          ls.upgrade_url({"homepage": bad, "listing": {"purchase_url": bad}}) == ls.DEFAULT_UPGRADE_URL)
check("2. a slot unlocked by an item is not locked", ls.locked([{"unlocks": "staff"}], packs=[]) == [])

# ---- 3. the route ----
import access  # noqa: E402
import accounts  # noqa: E402
import config as c  # noqa: E402
import inbox  # noqa: E402
import main  # noqa: E402
import pack_updates  # noqa: E402
import packs_store  # noqa: E402
import plugins_host  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

plugins_host.BUNDLED_DIR = _STATE / "bundled"
cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau-chu-1")))}
c.write_settings(cfg)
accounts.create("lan", "Lan", "matkhau-lan-1")
access.set_provider(lambda q: q.get("user_id") == "lan" and q.get("need") in (access.MEMBER, access.PLUGIN), "test-lock")
LOCAL = {"host": "localhost"}
owner = TestClient(main.app)
owner.post("/auth/login", data={"username": "admin", "password": "matkhau-chu-1"}, headers=LOCAL)
lan = TestClient(main.app)
r = lan.post("/auth/login", data={"username": "lan", "password": "matkhau-lan-1"}, headers=LOCAL)
check("3. the account signs in", r.status_code == 200, r.text[:200])


def menu(client):
    r = client.get("/ui/plugin-menu", headers=LOCAL)
    return r.json() if r.status_code == 200 else {"status": r.status_code}


d = menu(owner)
check("3. the owner gets the locked Staff item, upgrade from the built-in entry (no catalog yet)",
      [x["id"] for x in d.get("locked", [])] == ["lock:staff"] and d["locked"][0]["state"] == "upgrade"
      and d["locked"][0]["store"] is True
      and d["locked"][0]["group"] == "he_thong" and d["locked"][0]["notify"] is False, d)
d = menu(lan)
check("3. an account never gets a locked item", d.get("locked") == [], d)


def cache(packs):
    packs_store.CACHE.write_text(json.dumps({"fetched_at": time.time(), "packs": packs}), encoding="utf-8")


cache([{**biz, "download": {"url": "https://example.com/b.zip"}}])
d = menu(owner)
check("3. the catalog lists Business: upgrade, with its link", d["locked"][0]["state"] == "upgrade"
      and d["locked"][0]["upgrade_url"] == "https://my.javisos.com/buy", d)
check("3. ...and still nothing for the account", menu(lan).get("locked") == [])
cache([])

r = lan.post("/ui/locked-slots/notify", json={"slot": "staff"}, headers=LOCAL)
check("3. the account cannot ask to be told", r.status_code == 403, r.status_code)
check("3. ...and nothing was saved", ls.notify_wanted("staff") is False)
r = owner.post("/ui/locked-slots/notify", json={"slot": "payroll"}, headers=LOCAL)
check("3. an unknown slot is refused", r.status_code == 400, r.text[:200])
r = owner.post("/ui/locked-slots/notify", json={"slot": "staff"}, headers=LOCAL)
check("3. the owner asks to be told", r.status_code == 200 and r.json().get("ok") is True, r.text[:200])
check("3. ...the flag is saved and shown", ls.notify_wanted("staff") and menu(owner)["locked"][0]["notify"] is True)

# ---- 4. unlocking ----
PAGE = "def register(ctx):\n    ctx.register_http('', lambda request, ctx: '<p>page</p>')\n"


def plugin(base, slug, unlocks="staff"):
    pdir = base / slug
    pdir.mkdir(parents=True, exist_ok=True)
    (pdir / "plugin.yaml").write_text(
        f"name: {slug}\nslug: {slug}\nenabled: true\npage: \"\"\n"
        f"menu:\n  label: Staff\n  icon: users\n  unlocks: {unlocks}\n", encoding="utf-8")
    (pdir / "plugin.py").write_text(PAGE, encoding="utf-8")
    plugins_host.invalidate()
    return pdir


user_dir = plugin(_STATE / "plugins", "user-staff")
d = menu(owner)
items = {x["id"]: x for x in d.get("items", [])}
check("4. a user plugin keeps its item", "ext:user-staff" in items, d)
check("4. ...but not the unlock", "unlocks" not in items.get("ext:user-staff", {}), items)
check("4. ...and the locked item stays", [x["id"] for x in d.get("locked", [])] == ["lock:staff"], d)
shutil.rmtree(user_dir)
bundled_dir = plugin(_STATE / "bundled", "biz-staff")
d = menu(owner)
items = {x["id"]: x for x in d.get("items", [])}
check("4. a bundled plugin unlocks the slot", items.get("ext:biz-staff", {}).get("unlocks") == "staff"
      and items["ext:biz-staff"].get("after") == "settings", items)
check("4. ...and the locked item is gone", d.get("locked") == [], d)
shutil.rmtree(bundled_dir)
plugins_host.invalidate()
check("4. the plugin gone: the lock is back", [x["id"] for x in menu(owner).get("locked", [])] == ["lock:staff"])

# ---- 5. the notice ----
def notices():
    return [x for x in inbox.danh_sach(limit=500, include_hidden=True) if x.get("channel") == "locked:staff"]


check("5. not listed: no notice, the flag stays", ls.on_catalog([{"id": "javis.zalo"}]) == [] and not notices()
      and ls.notify_wanted("staff"))
out = ls.on_catalog([biz])
check("5. listed: one notice", len(out) == 1 and len(notices()) == 1 and "Javis Business" in notices()[0]["title"],
      notices())
check("5. ...and the flag is cleared", ls.notify_wanted("staff") is False)
check("5. the next check rings nothing", ls.on_catalog([biz]) == [] and len(notices()) == 1)
ls.set_notify("staff", True)
import pack_install  # noqa: E402
_doc_so = pack_install.doc_so
pack_install.doc_so = lambda: {"javis.business": {"version": "1.0.0"}}
try:
    check("5. installed already: no notice", ls.on_catalog([biz]) == [] and len(notices()) == 1)
    st = ls.locked([], packs=[biz])[0]["state"]
    check("5. installed but not unlocking (turned off): the page says installed, never upgrade", st == "installed", st)
finally:
    pack_install.doc_so = _doc_so
check("5. ...the flag is cleared", ls.notify_wanted("staff") is False)
import notify_policy  # noqa: E402
_decide = notify_policy.decide
notify_policy.decide = lambda *a, **k: {"verdict": "drop", "group": "update", "level": "important", "sig": "x",
                                        "why": "muted"}
try:
    # The earlier notice holds the dedup key; clear it so this one is a fresh notice.
    for x in notices():
        inbox.xoa(x["id"])
    ls.set_notify("staff", True)
    got = ls._notice("staff")
    check("5. a muted Store group still lands the notice the owner asked for, quietly",
          bool(got) and got.get("filtered") is True, got)
finally:
    notify_policy.decide = _decide
ls.set_notify("staff", True)
_lay, _notice, rung = packs_store.lay, ls._notice, []


async def fake_lay(lam_moi=False):
    return {"ok": True, "stale": False, "packs": [biz]}


packs_store.lay = fake_lay
ls._notice = lambda slot: rung.append(slot) or {"id": "x"}
try:
    asyncio.run(pack_updates.check())
finally:
    packs_store.lay, ls._notice = _lay, _notice
check("5. the Store update check rings it", rung == ["staff"], rung)
check("5. ...and clears the flag", ls.notify_wanted("staff") is False)

# ---- 6. the dashboard (rail-layout.js in node) ----
node = shutil.which("node")
if node:
    js = r"""
const L = require(process.argv[1]);
const groups = [{ id: "he_thong", ids: ["models", "resources", "settings", "account"] }];
const locked = L.lockedItems([{ id: "lock:staff", slot: "staff", group: "he_thong", after: "settings", icon: "users",
  state: "upgrade", upgrade_url: "javascript:alert(1)" }], []);
const out = {
  locked: L.groupIds(groups, [], locked)[0].ids,
  badUrl: locked[0].upgradeUrl,
  plugins: (() => { const p = L.pluginItems([{ id: "ext:biz", path: "/ext/biz/", label: "Staff", group: "he_thong",
    unlocks: "staff", after: "settings" }]); return L.groupIds(groups, p, L.lockedItems([{ id: "lock:staff",
    group: "he_thong", after: "settings" }], p))[0].ids; })(),
  member: L.memberGroups(L.groupIds(groups, [], locked))[0].ids,
  memberPage: L.memberPage("lock:staff"),
};
console.log(JSON.stringify(out));
"""
    res = subprocess.run([node, "-e", js, str(ROOT / "dashboard" / "rail-layout.js")], capture_output=True, text=True)
    try:
        out = json.loads(res.stdout.strip().splitlines()[-1])
    except (ValueError, IndexError):
        out = {}
    check("6. the locked item sits right after Settings",
          out.get("locked") == ["models", "resources", "settings", "lock:staff", "account"], (out, res.stderr[-300:]))
    check("6. a link that is not https is dropped", out.get("badUrl") == "", out)
    check("6. the plugin that unlocks it takes the same spot and the lock is gone",
          out.get("plugins") == ["models", "resources", "settings", "ext:biz", "account"], out)
    check("6. a member's menu never holds it", "lock:staff" not in (out.get("member") or ["lock:staff"])
          and out.get("memberPage") is False, out)
else:
    print("skip 6. node not found")

print("\nALL OK" if not _fails else f"\nFAILED ({len(_fails)}): " + ", ".join(_fails))
raise SystemExit(1 if _fails else 0)
