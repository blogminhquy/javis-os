"""What the "See details" window of a Store card reads: server/pack_details.py (2026-12-28).

    python tests/run.py pack_details

No network, no real Store: a pack with a plugin, a connector, an assistant and a skill is installed from a zip made here,
through the real installer. The answer must be what Javis loaded (each tool with the level it registered), keep working
for a pack that is off, and be nothing at all for a pack that is not on the machine.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import io
import json
import sys
import tempfile
import zipfile
from pathlib import Path

import mcp_catalog
import pack_details
import pack_install
import packs
import plugins_host

_fails = []


def check(name, cond, detail=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or detail is None else f"  -> {detail!r}"))
    if not cond:
        _fails.append(name)


MANIFEST = """format: javis-pack
spec: 1
id: acme.all
version: 1.2.0
name: {vi: "Gói thử", en: "Test pack"}
compat: {app: ">=0.1.0"}
provides:
  connectors: [connectors/demo.yaml]
  plugins: [plugins/acme-demo]
"""
CONNECTOR = """id: acme-demo-con
name: Acme
icon: plug
category: Bán hàng
description: Connector thử.
transport: http
url: https://vi-du.dev/mcp
auth: {type: apikey, fields: [{key: api_key, label: "API key"}]}
tool_meta: {read: [acme_list, "acme_get_*"], write: [acme_note], danger: [acme_send]}
"""
PLUGIN_YAML = "name: Demo\nversion: 1.0.0\nenabled: true\nmin_mode: readonly\ntools:\n  - demo_read\n  - demo_work\n"
PLUGIN_PY = '''
def _call(args, ctx):
    return "ok"

def _page(request):
    return {}

def _watch(*a, **k):
    return None

def register(ctx):
    ctx.register_tool(name="demo_read", description="Đọc danh sách khách. Phần sau chỉ để cho AI đọc.", handler=_call,
                      min_mode="readonly", schema={"type": "object", "properties": {}})
    ctx.register_tool(name="demo_work", description="Đọc hoặc gửi", handler=_call, min_mode="readonly",
                      op_modes={"send": "full"},
                      schema={"type": "object", "properties": {"op": {"type": "string", "enum": ["list", "send"]}}})
    ctx.register_hook("pre_tool_call", _watch)
'''


def make_zip():
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("javis-pack.yaml", MANIFEST)
        z.writestr("connectors/demo.yaml", CONNECTOR)
        z.writestr("plugins/acme-demo/plugin.yaml", PLUGIN_YAML)
        z.writestr("plugins/acme-demo/plugin.py", PLUGIN_PY)
        z.writestr("agents/cham-khach.md", "---\nname: Chăm khách\ndescription: Thử\n---\nNội dung\n")
        z.writestr("skills/ban-hang/SKILL.md", "---\nname: Bán hàng\ndescription: Thử\n---\nNội dung\n")
        z.writestr("skills/khong-ten/SKILL.md", "Không có phần đầu\n")
    return b.getvalue()


def refresh():
    packs.invalidate()
    plugins_host.invalidate()
    mcp_catalog._cache.update(sig=None, by_id={})


# ---- the small readers ----
check("a description is cut to its first sentence", pack_details.first_sentence("Đọc tin. Dùng khi khách hỏi.") == "Đọc tin.")
check("...and a number with a point is not the end of one", pack_details.first_sentence("Cần bản 0.440.0 trở lên") == "Cần bản 0.440.0 trở lên")
long = pack_details.first_sentence("chữ " * 100)
check("a sentence that is too long ends at a word", len(long) <= pack_details.ABOUT_MAX + 1 and long.endswith("chữ…"), long)
check("no description at all", pack_details.first_sentence(None) == "")
info = pack_details.connector_info({"id": "x", "tool_meta": {"read": ["a"], "write": "wrong", "danger": ["", "b"]}})
check("a connector's lists become levels, and a broken one is dropped",
      info == {"id": "x", "name": "x", "tools": {"readonly": ["a"], "safe": [], "full": ["b"]}}, info)

twice = pack_details.connector_info({"id": "x", "tool_meta": {"write": ["send", "note", "*send*"], "danger": ["send", "*send*"]}})
check("a name in two lists appears once, at the level Javis enforces",
      twice["tools"] == {"readonly": [], "safe": ["note"], "full": ["send", "*send*"]}, twice)
ruled = pack_details.connector_info({"id": "x", "tool_meta": {"read": ["find"], "write": ["tab"]}, "call_rules": {
    "request": {"key": "method", "read_values": ["GET"], "else": "danger"},
    "tab": {"key": "action", "else": "write", "danger_values": ["delete"]},
    "label": {"key": "method", "read_values": ["get"], "else": "write"}, "find": {"key": "q", "else": "danger"}}})
check("a tool whose level depends on its arguments counts as its strongest, also when only a rule names it",
      ruled["tools"] == {"readonly": ["find"], "safe": ["label"], "full": ["request", "tab"]}, ruled)
RANK = {"readonly": 0, "safe": 1, "full": 2, "read": 0, "write": 1, "danger": 2}
weaker = [(cid, name) for cid, con in mcp_catalog.tat_ca().items()
          for level, names in pack_details.connector_info(con)["tools"].items() for name in names
          if not set(name) & set("*?[") and RANK[level] < RANK[mcp_catalog.classify(con, name)]]
check("no service of Javis shows a tool at a weaker level than Javis enforces", not weaker, weaker)

with tempfile.TemporaryDirectory() as td:
    tmp = Path(td)
    saved = (packs.PACKS_DIR, packs.LEDGER, pack_install.LEDGER, pack_install.STAGING, plugins_host._STATE_PATH)
    packs.PACKS_DIR = tmp / "packs"
    packs.LEDGER = pack_install.LEDGER = tmp / "packs.json"
    pack_install.STAGING = tmp / "packs-staging"
    plugins_host._STATE_PATH = tmp / "plugins.json"
    packs.PACKS_DIR.mkdir()
    brain = tmp / "brain"
    brain.mkdir()
    try:
        refresh()
        plugins_host._STATE_CACHE.update(sig=None, data=None)
        check("a pack that is not on the machine has no details", pack_details.installed("acme.all") is None)

        r = pack_install.soi(make_zip(), "acme.zip")
        done = pack_install.cai(r["staging_id"], r["sha256"], enable=True, brain_root=str(brain)) if r["ok"] else r
        check("the sample pack installs", done.get("ok"), done.get("error"))
        refresh()
        d = pack_details.installed("acme.all") or {}
        json.dumps(d)
        check("version and code", (d.get("version"), d.get("runs_code"), d.get("code_files")) == ("1.2.0", True, 1), d)
        tools = {t["name"]: t for t in d.get("tools") or []}
        check("a tool comes with the level it registered and one sentence",
              tools.get("demo_read") == {"name": "demo_read", "about": "Đọc danh sách khách.", "level": "readonly"}, tools)
        check("a tool with a level per operation counts as its strongest", tools.get("demo_work", {}).get("level") == "full", tools)
        check("a hook around every tool call is reported", d.get("tool_hooks") is True)
        check("a pack that runs is read in full", d.get("complete") is True)
        check("...and what the pack does not do is not", d.get("manages_access") is False and d.get("open_address") is False)
        check("the connection and its tools, patterns kept as written", d.get("connectors") == [
            {"id": "acme-demo-con", "name": "Acme",
             "tools": {"readonly": ["acme_list", "acme_get_*"], "safe": ["acme_note"], "full": ["acme_send"]}}], d.get("connectors"))
        check("assistants and skills by the name in their file, else by their folder",
              d.get("brain_items") == {"agents": ["Chăm khách"], "workflows": [], "skills": ["Bán hàng", "khong-ten"]},
              d.get("brain_items"))

        pack_install.dat_bat_tat("acme.all", False)
        refresh()
        off = pack_details.installed("acme.all") or {}
        check("a pack that is off still says what it holds", len(off.get("connectors") or []) == 1
              and off.get("brain_items") == d.get("brain_items"), off)
        check("...with its tools named and their level not known, because nothing registered them",
              off.get("tools") == [{"name": n, "about": "", "level": ""} for n in ("demo_read", "demo_work")], off.get("tools"))
        check("...and that its powers could not be read in full", off.get("complete") is False and off.get("runs_code") is True)

        folder = packs.PACKS_DIR / "acme.all"
        for value, want in (("3", []), ("demo_read", []), ("[demo_read, {a: b}, 7]", ["demo_read"])):
            (folder / "plugins" / "acme-demo" / "plugin.yaml").write_text(f"name: Demo\ntools: {value}\n", encoding="utf-8")
            refresh()
            got = [t["name"] for t in (pack_details.installed("acme.all") or {}).get("tools") or []]
            check(f"a manifest with tools: {value} breaks nothing", got == want, got)

        mf = folder / "javis-pack.yaml"
        mf.write_text(mf.read_text(encoding="utf-8").replace('">=0.1.0"', '">=999.0.0"'), encoding="utf-8")
        refresh()
        old = pack_details.installed("acme.all") or {}
        check("a pack this Javis does not support is never shown as one without code", old.get("runs_code") is True
              and old.get("complete") is False and old.get("version") == "1.2.0", old)
    finally:
        packs.PACKS_DIR, packs.LEDGER, pack_install.LEDGER, pack_install.STAGING, plugins_host._STATE_PATH = saved
        refresh()
        plugins_host._STATE_CACHE.update(sig=None, data=None)

# ---- a service that ships with Javis ----
cid = next(iter(mcp_catalog.tat_ca()))
own = pack_details.app_connector(cid) or {}
check("a service of Javis answers with its own connection", [c["id"] for c in own.get("connectors") or []] == [cid], own)
check("an unknown service answers nothing", pack_details.app_connector("khong-co-dau") is None)

# ---- the route: for the owner only, like the rest of the Store ----
access = json.loads((SERVER / "route_access.json").read_text(encoding="utf-8"))
check("the route is declared for the owner", '"GET /packs/details": "owner"' in json.dumps(access))
src = (SERVER / "routes" / "packs.py").read_text(encoding="utf-8")
body = src[src.index('@router.get("/packs/details")'):]
body = body[:body.index("@router.post(")]
check("...asks for a session first, and reads off the event loop", "_DEPS.co_phien(request)" in body
      and "asyncio.to_thread(" in body and body.index("co_phien") < body.index("to_thread"))

if _fails:
    print(f"\nFAIL - test_pack_details: {len(_fails)}: {_fails}")
    sys.exit(1)
print("\nOK - test_pack_details")
