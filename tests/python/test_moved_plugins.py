"""Plugins that left the app for a Javis Store pack: nobody who uses one loses it on an update (moved_plugins.py).

    python tests/run.py moved_plugins

No network, no pytest, its own state folder. The packs here are small stand-ins with the ids, plugin slugs and tool
names of the real ones (javis-store keeps those and tests them against this repo).

Pinned, for each moved plugin:
  1. A fresh install does not see it: not on the Plugins page, no tool, no hook.
  2. A machine that used it keeps it across the update, with its data and its switch.
  3. Once the pack is installed the pack's copy takes over and every tool is there exactly once, also in the hours when
     the pack is new and the app is old.
  4. Uninstalling the pack does not bring the app's old copy back. A pack switched off does not either.
  5. A plugin the owner had uninstalled stays uninstalled.
  6. A file that cannot be read right now never takes a plugin away, and the doubt is not remembered.
  7. The skill that left the app stays in the brains that have it, and its pack takes that copy over.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401  - server/ on sys.path
import asyncio
import io
import json
import os
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-moved-")

import json_store  # noqa: E402
import mcp_catalog  # noqa: E402
import mcp_store  # noqa: E402
import moved_plugins  # noqa: E402
import pack_install  # noqa: E402
import pack_vault  # noqa: E402
import packs  # noqa: E402
import plugins_host  # noqa: E402
import system_sync  # noqa: E402

STATE = Path(os.environ["JAVIS_STATE_DIR"])
META_TOOLS = {"meta_ads_accounts", "meta_ads_insights", "meta_ads_campaigns", "meta_ads_get"}
_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else f"  [{str(detail)[:300]}]"))
    if not cond:
        _fails.append(name)


def fresh():
    """A machine with nothing on it."""
    for p in (plugins_host._STATE_PATH, packs.LEDGER, mcp_store.STORE):
        p.unlink(missing_ok=True)
    for d in (packs.PACKS_DIR, STATE / "plugin-data", STATE / "packs-state"):
        shutil.rmtree(d, ignore_errors=True)
    json_store._last.clear()
    reload()


def reload():
    packs.invalidate()
    mcp_catalog._cache.update(sig=None, by_id={})
    plugins_host.invalidate()


def connect_meta():
    mcp_store.STORE.write_text(json.dumps({"version": 2, "connections": [
        {"id": "c1", "connector_id": "meta-ads-graph", "label": "Meta", "slug": "meta", "transport": "http", "url": "",
         "enabled": True, "secrets": {}, "headers": {}, "env": {}, "perm": "full"}]}), encoding="utf-8")
    reload()


def switches(**state):
    plugins_host._write_state(state)
    reload()


def kept():
    return {d.name for d in moved_plugins.kept_dirs()}


def tools():
    return [t["fn"] for t in plugins_host.plugin_tools("full", None)[0]]


def on_page():
    return {d["slug"]: d for d in plugins_host.describe(None)}


def pack(pid, version="1.0.0", connector="", plugin="", names=(), skill=None):
    b = io.BytesIO()
    lines = [f"format: javis-pack\nspec: 1\nid: {pid}\nversion: {version}", f'name: {{vi: "{pid}", en: "{pid}"}}',
             'compat: {app: ">=0.1.0"}', "provides:"]
    with zipfile.ZipFile(b, "w") as z:
        if connector:
            lines.append(f"  connectors: [connectors/{connector}.yaml]")
            z.writestr(f"connectors/{connector}.yaml", f"id: {connector}\nname: Demo\nicon: assets/x.png\n"
                       "category: Demo\ndescription: Demo.\ntransport: http\nurl: https://example.com/mcp\n"
                       'auth: {type: apikey, fields: [{key: api_key, label: "API key"}]}\n')
            z.writestr("assets/x.png", b"\x89PNG\r\n")
        if plugin:
            lines.append(f"  plugins: [plugins/{plugin}]")
            z.writestr(f"plugins/{plugin}/plugin.yaml", f"name: {plugin}\nslug: {plugin}\nenabled: true\n")
            z.writestr(f"plugins/{plugin}/plugin.py", "def register(ctx):\n" + "".join(
                f"    ctx.register_tool({n!r}, 'demo', lambda a, c: 'from the pack', min_mode='readonly')\n"
                for n in names))
        if skill:
            lines.append(f"  skills: [skills/{skill.name}]")
            for f in sorted(x for x in skill.rglob("*") if x.is_file()):
                z.writestr(f"skills/{skill.name}/{f.relative_to(skill).as_posix()}", f.read_bytes())
        z.writestr("javis-pack.yaml", "\n".join(lines) + "\n")
    return b.getvalue()


def install(data, brain=""):
    seen = pack_install.soi(data, "pack.zip")
    done = pack_install.cai(seen.get("staging_id") or "", seen.get("sha256") or "", enable=True, brain_root=brain)
    reload()
    return done


def card(version):
    """The Meta Ads card: up to 1.0.2 the connector alone, from 1.1.0 with its plugin."""
    new = version >= "1.1.0"
    return pack("javis.meta-ads-graph", version, connector="meta-ads-graph", plugin="meta-ads" if new else "",
                names=sorted(META_TOOLS) if new else ())


def usage_log():
    return pack("javis.tool-usage-log", plugin="tool-usage-log", names=["javis_tool_stats"])


def once(names):
    have = tools()
    return all(have.count(n) == 1 for n in names)


def none_of(names):
    return not set(names) & set(tools())


# ---- 0. The table ----
check("table: every folder in plugins-moved has its line, and the other way round",
      {d.name for d in moved_plugins.MOVED_DIR.iterdir() if d.is_dir()} == set(moved_plugins.MOVED))
check("table: none of them is still in system/plugins", not set(moved_plugins.MOVED) & plugins_host._slug_bundled())

# ---- 1. A fresh install ----
fresh()
check("fresh install: nothing kept", kept() == set())
check("fresh install: not on the Plugins page", not set(moved_plugins.MOVED) & set(on_page()))
check("fresh install: none of the tools", none_of(META_TOOLS | {"javis_tool_stats"}))
check("fresh install: no hook around tool calls", not plugins_host.has_tool_hooks(None))

# ---- 2 to 5. Meta Ads ----
fresh()
connect_meta()
check("Meta, connected: kept, with its four tools", kept() == {"meta-ads-graph"} and once(META_TOOLS))
check("Meta, connected: on the Plugins page as a bundled plugin, switched on",
      on_page()["meta-ads-graph"]["source"] == "bundled" and on_page()["meta-ads-graph"]["enabled"])
check("Meta: the owner can still switch it off", plugins_host.set_enabled("meta-ads-graph", False)["ok"]
      and none_of(META_TOOLS) and "meta-ads-graph" in on_page())
switches(enabled=[], disabled=[], removed=["meta-ads-graph"])
check("Meta: a plugin the owner had uninstalled stays uninstalled", kept() == set() and none_of(META_TOOLS))

fresh()
check("Meta, the old card (1.0.2) installs", install(card("1.0.2")).get("ok"))
check("Meta, old card and nobody signed in yet: the tools are there for the day someone signs in", once(META_TOOLS))
connect_meta()
check("Meta, old card, signed in: still each tool once", once(META_TOOLS))
check("Meta, the new card (1.1.0) installs over it", install(card("1.1.0")).get("ok"))
check("Meta, new card: the pack's plugin took over", kept() == set() and "meta-ads-graph" not in on_page()
      and on_page()["meta-ads"]["source"] == "pack")
check("Meta, new card: each tool once, connection still there",
      once(META_TOOLS) and mcp_store.connector_ids() == {"meta-ads-graph"})
pack_install.dat_bat_tat("javis.meta-ads-graph", False)
reload()
check("Meta, new card switched off: the app's old copy does not step in", none_of(META_TOOLS))
pack_install.dat_bat_tat("javis.meta-ads-graph", True)
reload()
back = pack_install.rollback("javis.meta-ads-graph")
reload()
check("Meta, card taken back to 1.0.2: the tools are still there", back.get("ok") and once(META_TOOLS), back)
install(card("1.1.0"))
gone = asyncio.run(pack_install.go("javis.meta-ads-graph"))
reload()
check("Meta, card uninstalled: tools and connection gone, the old copy does not come back",
      gone.get("ok") and none_of(META_TOOLS) and kept() == set() and mcp_store.connector_ids() == set(), gone)
check("Meta, installed again later: works", install(card("1.1.0")).get("ok") and once(META_TOOLS))

# ---- 2 to 5. Tool usage log ----
fresh()
switches(enabled=["tool-audit"], disabled=[])
counts = STATE / "plugin-data" / "tool-audit" / "counts.json"
counts.parent.mkdir(parents=True)
counts.write_text(json.dumps({"javis_read": 250000}), encoding="utf-8")


def stats():
    return json.loads(asyncio.run(plugins_host.plugin_tools("full", None)[1]["javis_tool_stats"]["call"]({})))


check("log, switched on: kept, with the counts it had", kept() == {"tool-audit"} and stats()["total_calls"] == 250000)
plugins_host.fire_hook("post_tool_call", tool_name="javis_read")
check("log, switched on: goes on counting", stats()["total_calls"] == 250001)
plugins_host.set_enabled("tool-audit", False)
check("log, switched off by the owner: no tool, still on the page to switch on again",
      none_of(["javis_tool_stats"]) and on_page()["tool-audit"]["enabled"] is False)
plugins_host.set_enabled("tool-audit", True)
check("log, switched on again: the counts are still there", stats()["total_calls"] == 250001)
check("log, the pack installs", install(usage_log()).get("ok"))
check("log, pack installed: the pack took over, the tool is there once",
      kept() == set() and once(["javis_tool_stats"]) and "tool-audit" not in on_page())
check("log, pack installed: the old counts file is still there for the pack to copy", counts.is_file())
asyncio.run(pack_install.go("javis.tool-usage-log"))
reload()
check("log, pack uninstalled: the old copy does not start counting again",
      kept() == set() and none_of(["javis_tool_stats"]) and not plugins_host.has_tool_hooks(None))
check("log, pack uninstalled: other switches of the owner are untouched",
      plugins_host._read_state().get("enabled") == ["tool-audit"], plugins_host._read_state())
check("log, installed again later: works", install(usage_log()).get("ok") and once(["javis_tool_stats"]))

# ---- 3. New pack on an app that still bundles the plugin ----
fresh()
bundled = plugins_host.BUNDLED_DIR
old_app = Path(tempfile.mkdtemp(prefix="javis-oldapp-"))
for slug in moved_plugins.MOVED:
    shutil.copytree(moved_plugins.MOVED_DIR / slug, old_app / slug)
plugins_host.BUNDLED_DIR = old_app
try:
    switches(enabled=["tool-audit"], disabled=[])
    connect_meta()
    check("old app, new packs: both install beside the bundled plugins",
          install(card("1.1.0")).get("ok") and install(usage_log()).get("ok"))
    check("old app, new packs: every tool once", once(META_TOOLS | {"javis_tool_stats"}), tools())
finally:
    plugins_host.BUNDLED_DIR = bundled
    reload()

# ---- 6. Doubt ----
fresh()
connect_meta()
real = mcp_store._load
mcp_store._load = lambda: json_store.Unreadable({"version": 2, "connections": []})
try:
    moved_plugins._KEPT.update(sig=None, dirs=[])
    check("connections unreadable right now: the plugin stays", "meta-ads-graph" in kept())
    check("and the doubt is not remembered", moved_plugins._KEPT["sig"] is None)
finally:
    mcp_store._load = real
check("readable again: the answer is remembered", kept() == {"meta-ads-graph"} and moved_plugins._KEPT["sig"] is not None)
reads = []
mcp_store._load = lambda: reads.append(1) or real()
try:
    [moved_plugins.kept_dirs() for _ in range(50)]
finally:
    mcp_store._load = real
check("asked fifty times with nothing changed: no file is read again", not reads, len(reads))

# ---- 7. The skill that left the app ----
fresh()
check("skill: no longer a system skill", not system_sync.is_system_skill("html-to-webcake"))
brain = Path(tempfile.mkdtemp(prefix="javis-brain-"))
skill = brain / "skills" / "html-to-webcake"
(skill / "tools").mkdir(parents=True)
(skill / "SKILL.md").write_text("---\nname: HTML\ndescription: demo\n---\nRun tools/a.js\n", encoding="utf-8")
(skill / "tools" / "a.js").write_text("console.log(1)\n", encoding="utf-8")
source = Path(tempfile.mkdtemp(prefix="javis-skill-")) / "html-to-webcake"
shutil.copytree(skill, source)
(brain / ".javis").mkdir()
(brain / ".javis" / "system-manifest.json").write_text(json.dumps({"files": {
    "skills/html-to-webcake": {"hash": system_sync.skill_hash((skill / "SKILL.md").read_text(encoding="utf-8")),
                               "status": "managed"}}}), encoding="utf-8")
system_sync.sync_brain(str(brain))
check("skill: a brain that has it keeps it, tools included",
      (skill / "SKILL.md").is_file() and (skill / "tools" / "a.js").is_file())
other = Path(tempfile.mkdtemp(prefix="javis-brain2-"))
system_sync.sync_brain(str(other))
check("skill: a new brain does not get it", not (other / "skills" / "html-to-webcake").exists()
      and (other / "skills" / "javis-builder" / "SKILL.md").is_file())
done = install(pack("javis.html-to-webcake", skill=source), brain=str(brain))
check("skill: its pack takes over the copy the brain has, no second one",
      done.get("ok") and not (brain / "skills" / "html-to-webcake-2").exists()
      and pack_vault.con_lai("javis.html-to-webcake", str(brain)) == {"placed": 1, "present": 1}, done)

print()
if _fails:
    print(f"FAIL {len(_fails)}: {_fails}")
    sys.exit(1)
print("OK - test_moved_plugins")
