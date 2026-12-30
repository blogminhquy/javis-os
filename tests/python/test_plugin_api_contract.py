"""The plugin API has a number, and what a plugin may rely on cannot be taken away without raising it.

    python tests/run.py plugin_api_contract            # check (CI runs this)
    python tests/python/test_plugin_api_contract.py --update   # after ADDING to the surface, or after raising VERSION

`server/plugin_api.py` reads the plugin surface from the code: the methods of the `ctx` a plugin registers against
and their parameters, the question a permission provider is asked, the fields of a principal.
`plugin_api_contract.json` is the stored copy a pack was built against.

Contract:
1. Same number: everything in the stored copy is still there, in the same order. Red means a pack would break;
   either put it back or raise `plugin_api.VERSION` on purpose and run --update.
2. Something was added: red until the stored copy is refreshed with --update (no new number needed).
3. A plugin asking for a newer API than this Javis offers is not loaded and its card says why. One asking for this
   number or none loads as before.
4. The permission provider slot: a plugin of an installed pack or a bundled one may take it, a plugin inside a
   brain or in the user folder may not, a second plugin may not take it from the first, and turning the plugin off
   empties it.
5. The slot follows what is loaded: a plugin turned off without its unload running (a pack toggle, a refused
   update) loses the slot at the next load, and an empty slot right after a start is filled by loading the plugins
   before anyone is told there is no provider.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import sys
import tempfile
from pathlib import Path

_STATE = Path(tempfile.mkdtemp(prefix="javis-plugin-api-"))
os.environ["JAVIS_STATE_DIR"] = str(_STATE)

import access           # noqa: E402
import identity         # noqa: E402
import plugin_api       # noqa: E402
import plugins_host     # noqa: E402

STORED = Path(__file__).with_name("plugin_api_contract.json")
_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {detail}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


now = plugin_api.contract()
if "--update" in sys.argv:
    # --update stores what was ADDED, or a new number. It never stores a promise taken back under the same number:
    # that would hide the break from the check below instead of fixing it.
    old = json.loads(STORED.read_text(encoding="utf-8")) if STORED.exists() else None
    taken = plugin_api.broken_promises(old, now) if old and old.get("version") == now["version"] else []
    if taken:
        raise SystemExit("not stored: under the same API number this takes back " + "; ".join(taken[:4])
                         + ". Put it back, or raise plugin_api.VERSION first")
    STORED.write_text(json.dumps(now, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"plugin_api_contract.json: stored the surface of plugin API {now['version']}")
stored = json.loads(STORED.read_text(encoding="utf-8"))

# 1 and 2. The stored copy against the code
check("the stored copy is of this API number", stored["version"] == plugin_api.VERSION,
      f"stored {stored['version']}, code {plugin_api.VERSION}: run --update after raising the number on purpose")
broken = plugin_api.broken_promises(stored, now)
check("nothing a plugin relies on was taken away", not broken,
      "; ".join(broken[:4]) + ". Put it back, or raise plugin_api.VERSION and run --update")
check("the stored copy is up to date with what was added", stored == now,
      "the surface grew: run python tests/python/test_plugin_api_contract.py --update")

base = {"version": 1, "context_methods": {"register_tool": ["name", "handler", "min_mode="]},
        "context_attributes": ["slug"], "manifest_keys": ["requires_api"], "tool_levels": ["readonly", "full"],
        "principal_fields": ["user_id"],
        "access": {"question_version": 1, "question_keys": ["need"], "classes": ["owner"], "allowed": ["principal"]}}


def changed(**edit):
    out = json.loads(json.dumps(base))
    for k, v in edit.items():
        if k in out["access"]:
            out["access"][k] = v
        else:
            out[k] = v
    return out


check("an unchanged surface breaks nothing", plugin_api.broken_promises(base, base) == [])
check("a new optional parameter at the end breaks nothing", plugin_api.broken_promises(
    base, changed(context_methods={"register_tool": ["name", "handler", "min_mode=", "emoji="]})) == [])
check("a new method breaks nothing", plugin_api.broken_promises(base, changed(
    context_methods={"register_tool": ["name", "handler", "min_mode="], "register_page": ["path"]})) == [])
for label, edit in (
        ("a removed method", {"context_methods": {}}),
        ("a renamed parameter", {"context_methods": {"register_tool": ["name", "fn", "min_mode="]}}),
        ("a reordered parameter", {"context_methods": {"register_tool": ["handler", "name", "min_mode="]}}),
        ("a default taken away", {"context_methods": {"register_tool": ["name", "handler", "min_mode"]}}),
        ("a new required parameter", {"context_methods": {"register_tool": ["name", "handler", "min_mode=", "x"]}}),
        ("a removed attribute", {"context_attributes": []}),
        ("a removed tool level", {"tool_levels": ["readonly"]}),
        ("a removed principal field", {"principal_fields": []}),
        ("a removed question key", {"question_keys": []}),
        ("a removed access class", {"classes": []}),
        ("a new question version", {"question_version": 2})):
    check(f"{label} is a broken promise", plugin_api.broken_promises(base, changed(**edit)) != [])

# 3. requires_api
check("no requires_api works with every number", plugin_api.supports({}) and plugin_api.required_api({}) == 0)
check("this number is supported", plugin_api.supports({"requires_api": plugin_api.VERSION}))
check("a newer number is not", not plugin_api.supports({"requires_api": plugin_api.VERSION + 1}))
check("a value that is not a number asks for nothing", plugin_api.required_api({"requires_api": "soon"}) == 0)
for odd in (".inf", float("inf"), float("-inf"), float("nan"), "1e400", [], {}):
    try:
        check(f"requires_api {odd!r} asks for nothing and does not raise", plugin_api.required_api({"requires_api": odd}) == 0)
    except Exception as e:  # noqa: BLE001
        check(f"requires_api {odd!r} asks for nothing and does not raise", False, repr(e))

_BUNDLED = _STATE / "bundled"
plugins_host.BUNDLED_DIR = _BUNDLED


def make_plugin(slug, body, **manifest):
    d = _BUNDLED / slug
    d.mkdir(parents=True, exist_ok=True)
    lines = [f"name: {slug}", f"slug: {slug}", "enabled: true"] + [f"{k}: {v}" for k, v in manifest.items()]
    (d / "plugin.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (d / "plugin.py").write_text(body, encoding="utf-8")


make_plugin("api-now", "def register(ctx):\n    ctx.register_tool('api_now', 'x', lambda a, c: str(c.api_version))\n",
            requires_api=plugin_api.VERSION)
make_plugin("api-later", "def register(ctx):\n    ctx.register_tool('api_later', 'x', lambda a, c: 'x')\n",
            requires_api=plugin_api.VERSION + 1)
plugins_host.invalidate()
ent = plugins_host._load_all(None)
loaded = {lp.slug: lp for lp in ent["plugins"]}
check("a plugin asking for this API loads", "api-now" in loaded)
check("its ctx says which API this Javis offers", loaded["api-now"].ctx.api_version == plugin_api.VERSION)
check("a plugin asking for a newer API is not loaded", "api-later" not in loaded)
check("and the reason names both numbers",
      str(plugin_api.VERSION + 1) in ent["errors"].get("api-later", "") and "API" in ent["errors"].get("api-later", ""),
      str(ent["errors"]))
cards = {c["slug"]: c for c in plugins_host.describe(None)}
check("the card carries what the plugin asks for",
      cards["api-later"]["requires_api"] == plugin_api.VERSION + 1 and cards["api-later"]["api_ok"] is False
      and cards["api-now"]["api_ok"] is True)
check("a plugin that needs a newer API is not shown as loaded",
      cards["api-later"]["loaded"] is False and cards["api-later"]["page"] == "" and cards["api-now"]["loaded"] is True)
make_plugin("api-inf", "def register(ctx):\n    pass\n", requires_api=".inf")
plugins_host.invalidate()
try:
    ent = plugins_host._load_all(None)
    cards = {c["slug"]: c for c in plugins_host.describe(None)}
    check("requires_api: .inf neither breaks loading nor the cards",
          any(lp.slug == "api-inf" for lp in ent["plugins"]) and cards["api-inf"]["requires_api"] == 0)
except Exception as e:  # noqa: BLE001
    check("requires_api: .inf neither breaks loading nor the cards", False, repr(e))

# 4. The permission provider slot
LAN = identity.user("lan", "session")
plugins_host._load_all(None, scope_vault=False)   # the shared plugins are loaded, as in a running Javis
access.clear_provider()
ctx = plugins_host.PluginContext("team", "pack", _STATE, None)
ctx.register_permission_provider(lambda q: q["need"] == access.MEMBER)
check("a pack plugin can take the slot", access.provider_name() == "team" and access.allowed(LAN, access.MEMBER))
ctx.register_permission_provider(lambda q: False)
check("the same plugin may install again (it is loaded once per brain)",
      access.provider_name() == "team" and not access.allowed(LAN, access.MEMBER))
other = plugins_host.PluginContext("other", "pack", _STATE, None)
try:
    other.register_permission_provider(lambda q: True)
    check("a second plugin cannot take the slot", False)
except ValueError:
    check("a second plugin cannot take the slot", access.provider_name() == "team")
for source in ("vault", "user"):
    try:
        plugins_host.PluginContext("sneaky", source, _STATE, None).register_permission_provider(lambda q: True)
        check(f"a {source} plugin cannot answer permission questions", False)
    except PermissionError:
        check(f"a {source} plugin cannot answer permission questions", access.provider_name() == "team")
check("another plugin's unload leaves the slot alone", access.clear_provider("other") is False and access.provider_name() == "team")
for fn in reversed(ctx._on_unload):
    fn()
check("turning the plugin off empties the slot", access.provider_name() == "" and not access.allowed(LAN, access.MEMBER))

# 5. The slot follows what is loaded
make_plugin("team-real", "import builtins\n"
            "def register(ctx):\n"
            "    builtins._team_real_loads = getattr(builtins, '_team_real_loads', 0) + 1\n"
            "    ctx.register_permission_provider(lambda q: q['need'] == 'member')\n")
plugins_host.invalidate()
access.clear_provider()
import builtins  # noqa: E402
check("an empty slot right after a start is not read as 'no provider': the plugins load first",
      access.allowed(LAN, access.MEMBER) and access.provider_name() == "team-real"
      and getattr(builtins, "_team_real_loads", 0) >= 1)
loads = builtins._team_real_loads
check("a loaded set is not loaded again for every question",
      access.allowed(LAN, access.MEMBER) and builtins._team_real_loads == loads)
plugins_host.invalidate()
check("the owner's question loads nothing",
      access.allowed(identity.owner("session"), access.OWNER) and builtins._team_real_loads == loads)
import accounts  # noqa: E402
_usable = accounts.usable
accounts.usable = lambda uid: uid == "lan"
access.clear_provider()                              # a start: the slot is empty until something loads plugins
plugins_host.invalidate()
check("a correct sign-in right after a start is not answered 'paused'",
      access.account_open("lan") and access.provider_name() == "team-real")
accounts.usable = _usable
# A folder of the same name inside one brain, or in the global user folder, that does not load must not empty the
# slot for the whole install (a plugin made from chat starts turned off).
_brain = _STATE / "brain-a"
_vdir = plugins_host.vault_plugins_dir(str(_brain))
(_vdir / "team-real").mkdir(parents=True, exist_ok=True)
(_vdir / "team-real" / "plugin.yaml").write_text("name: team-real\nslug: team-real\nenabled: false\n", encoding="utf-8")
(_vdir / "team-real" / "plugin.py").write_text("def register(ctx):\n    pass\n", encoding="utf-8")
plugins_host.invalidate()
plugins_host._load_all(str(_brain))
check("a turned-off folder of the same name in one brain leaves the slot alone",
      access.provider_name() == "team-real" and access.allowed(LAN, access.MEMBER))
import shutil  # noqa: E402
shutil.rmtree(_vdir / "team-real")
_gdir = plugins_host.GLOBAL_DIR / "team-real"
_gdir.mkdir(parents=True, exist_ok=True)
(_gdir / "plugin.yaml").write_text("name: team-real\nslug: team-real\nenabled: false\n", encoding="utf-8")
(_gdir / "plugin.py").write_text("def register(ctx):\n    pass\n", encoding="utf-8")
plugins_host.invalidate()
check("so does one in the global user folder",
      access.allowed(LAN, access.MEMBER) and access.provider_name() == "team-real")
shutil.rmtree(_gdir)
plugins_host.invalidate()
_st_path = plugins_host._STATE_PATH
_st = json.loads(_st_path.read_text(encoding="utf-8")) if _st_path.exists() else {}
_st["disabled"] = sorted(set(_st.get("disabled") or []) | {"team-real"})
_st["enabled"] = [x for x in (_st.get("enabled") or []) if x != "team-real"]
_st_path.write_text(json.dumps(_st), encoding="utf-8")
plugins_host.invalidate()                            # turned off behind the plugin's back: no unload runs
check("a plugin turned off without its unload loses the slot at the next question",
      not access.allowed(LAN, access.MEMBER) and access.provider_name() == "")
plugins_host.set_enabled("team-real", True)
check("turned on again, it answers again", access.allowed(LAN, access.MEMBER) and access.provider_name() == "team-real")
make_plugin("team-real", "def register(ctx):\n    ctx.register_permission_provider(lambda q: True)\n",
            requires_api=plugin_api.VERSION + 1)        # updated in place to a version this Javis refuses
plugins_host.invalidate()
check("updated to a refused version, it loses the slot", not access.allowed(LAN, access.MEMBER) and access.provider_name() == "")
make_plugin("team-real", "def register(ctx):\n    ctx.register_permission_provider(lambda q: True)\n    raise RuntimeError('half done')\n")
plugins_host.invalidate()
check("a register that fails after taking the slot does not keep it",
      not access.allowed(LAN, access.MEMBER) and access.provider_name() == "")
access.set_provider(lambda q: True, "by-hand")
plugins_host.invalidate()
plugins_host._load_all(None, scope_vault=False)
check("a provider installed straight through access, not by a plugin, is left alone", access.provider_name() == "by-hand")
access.clear_provider()
make_plugin("team-real", "import access\n"
            "def register(ctx):\n"
            "    ctx.register_permission_provider(lambda q: True)\n"
            "    access.allowed(access.identity.user('lan', 'session'), 'member')\n")
plugins_host.invalidate()
check("a question asked from inside a plugin's register does not load again (no deadlock)",
      access.allowed(LAN, access.MEMBER) and access.provider_name() == "team-real")
import threading  # noqa: E402
for _start, _how in ((lambda: plugins_host.plugin_tools("full", str(_brain)), "a brain's tool list"),
                     (lambda: plugins_host.unload("team-real"), "an unload")):
    if _how == "an unload":
        make_plugin("team-real", "import access\n"
                    "def register(ctx):\n"
                    "    ctx.register_permission_provider(lambda q: True)\n"
                    "    ctx.on_unload(lambda: access.allowed(access.identity.user('lan', 'session'), 'member'))\n")
        plugins_host.invalidate()
        plugins_host._load_all(str(_brain))
    else:
        plugins_host.invalidate()
    _t = threading.Thread(target=_start, daemon=True)
    _t.start()
    _t.join(30)
    check(f"a question asked under the plugin lock, from {_how}, does not wait forever", not _t.is_alive())
access.clear_provider()

# ctx.on_brain_deleted (2026-12-30): one function per plugin, gone with it
import made_by  # noqa: E402
GONE = _STATE / "gone.txt"
_hears = "def register(ctx):\n    ctx.on_brain_deleted(lambda name: open(%r, 'a').write(%r + name + ';'))\n"


def heard():
    made_by.brain_deleted("Shop", "")
    out = GONE.read_text(encoding="utf-8") if GONE.exists() else ""
    GONE.write_text("", encoding="utf-8")
    return out


make_plugin("team-real", _hears % (str(GONE), "a:"))
plugins_host.invalidate()
plugins_host._load_all(None, scope_vault=False)
check("a plugin of an installed pack hears of a deleted brain", heard() == "a:Shop;")
make_plugin("team-real", _hears % (str(GONE), "again:"))
plugins_host.invalidate()
plugins_host._load_all(None, scope_vault=False)
plugins_host._load_all(str(_brain))
said = heard()
check("loaded again, once per brain too, it is called once and by its new code", said == "again:Shop;", said)
plugins_host.unload("team-real")
check("unloaded, it hears nothing", heard() == "")

if _fails:
    raise SystemExit(f"FAILED: {_fails}")
print("ALL OK")
