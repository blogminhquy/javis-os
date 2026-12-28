"""What one Store item brings, for the "See details" window of its card (2026-12-28).

Until this file the Store said what a pack adds only once, on the consent screen before the install. After that there
was no place to read it again. `installed(pid)` answers for a pack on this machine and `app_connector(cid)` for a
service that ships with Javis.

Everything here is read from what Javis really loaded, never from what the catalog promises:

- tools of a plugin: the ones it registered, each with the level it declared (`plugins_host`), the level Javis enforces;
- a plugin that is not running now (the pack is off, or it failed to load): the names in its manifest, level "" (not
  known), because nothing registered them. Its powers cannot be known either, so the answer says `complete: false` and
  the page must not read a missing power as "does not have it";
- tools of a connector: the ones its entry names, each once, at the strongest level `mcp_catalog.classify` can give it.
  An entry may be a pattern (`get_*`). A service may have more tools than its entry names;
- assistants, workflows, skills: the files in the pack folder, by the name written in them.

Levels use the three words of the whole app: "readonly", "safe", "full".

A pack that is not installed is not answered here: its files are not on the machine, so the page shows what the catalog
says and the consent screen still lists the rest before anything is installed.
"""
from __future__ import annotations

import re
import sys
from fnmatch import fnmatch
from pathlib import Path
from typing import List, Optional

LEVELS = ("readonly", "safe", "full")
_FROM_CLASS = {"read": "readonly", "write": "safe", "danger": "full"}
ABOUT_MAX = 140
_SENTENCE_END = re.compile(r"(?<=[.!?])\s|\n")


def first_sentence(text, limit: int = ABOUT_MAX) -> str:
    """The first sentence of a tool description, cut at a word when it is still too long. Descriptions are written for
    the model and run to a paragraph; a person only needs what the tool does."""
    s = _SENTENCE_END.split(str(text or "").strip(), maxsplit=1)[0].strip()
    if len(s) <= limit:
        return s
    return s[:limit].rsplit(" ", 1)[0].rstrip(" ,;:(") + "…"


def _strongest(tool: dict) -> str:
    """The level a tool can reach: one with per-operation levels counts as its strongest operation."""
    seen = [tool.get("min_mode") or "readonly", *(tool.get("op_modes") or {}).values()]
    return max((x for x in seen if x in LEVELS), key=LEVELS.index, default="readonly")


def _names(value) -> List[str]:
    """The non-empty strings of a list; anything else a manifest may hold there gives nothing."""
    return [x.strip() for x in value if isinstance(x, str) and x.strip()] if isinstance(value, list) else []


def _strongest_class(con: dict, name: str, listed: str) -> str:
    """read | write | danger: the strongest a call of tool `name` can be. A tool whose class depends on its arguments
    (`call_rules`) counts as its strongest action, like a plugin tool with a level per operation. `listed` is the list a
    pattern stands in: a pattern is no tool name, so nothing can classify it."""
    import mcp_catalog
    if any(c in name for c in "*?["):
        return listed
    try:
        reads = _names((con.get("tool_meta") or {}).get("read"))
        rule = None if any(fnmatch(name.lower(), p.lower()) for p in reads) else mcp_catalog.call_rule(con, name)
        if rule is None:
            return mcp_catalog.classify(con, name)
        if rule.get("danger_values") or str(rule.get("else") or "danger") == "danger":
            return "danger"
        return "write" if rule.get("write_values") or rule.get("write_tokens") or rule.get("else") == "write" else "read"
    except Exception:  # noqa: BLE001 - a malformed entry: the list it is written in still says something
        return listed


def connector_info(con: dict) -> dict:
    """Name, and tools by level, of one connector entry. Every name appears once."""
    con = con if isinstance(con, dict) else {}
    meta = con.get("tool_meta") if isinstance(con.get("tool_meta"), dict) else {}
    rules = con.get("call_rules") if isinstance(con.get("call_rules"), dict) else {}
    # In the order `classify` reads the lists, so a pattern written twice counts where Javis finds it first.
    listed: dict = {}
    for word, names in (("read", _names(meta.get("read"))), ("danger", _names(meta.get("danger")) + _names(list(rules))),
                        ("write", _names(meta.get("write")))):
        for name in names:
            listed.setdefault(name, word)
    tools: dict = {k: [] for k in LEVELS}
    for name, word in listed.items():
        tools[_FROM_CLASS.get(_strongest_class(con, name, word), "full")].append(name)
    return {"id": str(con.get("id") or ""), "name": str(con.get("name") or con.get("id") or ""), "tools": tools}


def _title(md: Path, fallback: str) -> str:
    """The `name` in the front matter of an assistant, workflow or skill file."""
    try:
        import fastyaml
        text = md.read_text(encoding="utf-8")
        end = text.find("\n---", 3) if text.startswith("---") else -1
        meta = fastyaml.safe_load(text[3:end]) if end > 0 else {}
        name = meta.get("name") if isinstance(meta, dict) else ""
    except Exception:  # noqa: BLE001 - an unreadable file still has its slug
        name = ""
    return str(name or "").strip()[:80] or fallback


def _brain_items(folder: Path) -> dict:
    """{"agents": [names], "workflows": [names], "skills": [names]} the pack puts in the brain."""
    try:
        import pack_vault
        listed = pack_vault.liet_ke(folder)
    except Exception as e:  # noqa: BLE001
        print(f"[pack details] brain items: {type(e).__name__}: {e}", file=sys.stderr)
        return {"agents": [], "workflows": [], "skills": []}
    out = {}
    for kind in ("agents", "workflows", "skills"):
        out[kind] = [_title(folder / kind / slug / "SKILL.md" if kind == "skills" else folder / kind / f"{slug}.md", slug)
                     for slug in listed.get(kind) or []]
    return out


def _page_label(item: dict) -> str:
    """The words of a plugin's menu item, in the language of the page asking."""
    import localefmt
    words = {lang: (table or {}).get(item.get("label_key") or "") for lang, table in (item.get("strings") or {}).items()}
    label = str(item.get("label") or "")
    return localefmt.chu(words.get("vi") or label, words.get("en") or words.get("vi") or label)


def _plugins(folder: Path) -> dict:
    """What the plugins of the pack in `folder` registered: tools, menu pages, and the three powers a tool list does
    not show (deciding who may use what, answering without a sign-in, standing between Javis and every tool call)."""
    import access
    import localefmt
    import plugins_host
    root = folder / "plugins"
    out = {"tools": [], "pages": [], "manages_access": False, "open_address": False, "tool_hooks": False,
           "has_plugins": False, "complete": True}
    try:
        dirs = [d for d in sorted(root.iterdir()) if d.is_dir()] if root.is_dir() else []
    except OSError:
        dirs = []
    running = plugins_host.shared_plugins()
    menu = {it["slug"]: it for it in plugins_host.ui_menu()}
    for d in dirs:
        manifest, _err = plugins_host._read_manifest(d)
        lp = running.get(d.name)
        out["has_plugins"] = True
        # A plugin of the same slug from another place (a user folder shadows a pack) is not this pack's.
        if lp is None or lp.source != "pack":
            out["tools"] += [{"name": n, "about": "", "level": ""} for n in _names((manifest or {}).get("tools"))]
            out["complete"] = False
            continue
        for t in lp.tools:
            about = localefmt.chu(str(t.get("description") or ""), str(t.get("description_en") or t.get("description") or ""))
            out["tools"].append({"name": t["name"], "about": first_sentence(about), "level": _strongest(t)})
        if d.name in menu:
            out["pages"].append(_page_label(menu[d.name]))
        out["manages_access"] = out["manages_access"] or access.provider_name() == d.name
        out["open_address"] = out["open_address"] or bool(lp.well_known) or any(r.get("public") for r in lp.http or ())
        out["tool_hooks"] = out["tool_hooks"] or any(k in (lp.hooks or {}) for k in ("pre_tool_call", "post_tool_call"))
    return out


def installed(pid: str) -> Optional[dict]:
    """The contents of installed pack `pid`, or None when it is not on this machine."""
    import packs
    row = next((p for p in packs.installed() if p["id"] == pid), None)
    if row is None:
        return None
    folder = Path(row["dir"])
    held = row
    if row.get("enabled") is False:
        # A pack that is off offers no connector and no channel, so the live list holds none of its own.
        held = packs.read_folder(folder)
        connectors: List[dict] = [connector_info(c) for c in held.get("_con_objs") or []]
    else:
        connectors = [connector_info(c) for c in packs.connector_layers().values() if c.get("_pack") == pid]
    try:
        code_files = sum(1 for _ in folder.rglob("*.py"))
    except OSError:
        code_files = 0
    # A pack this Javis version does not support is not read past its version range, and reads as "data" with nothing
    # in it. The install record and the files still know that it runs code.
    code = code_files > 0 or "code" in (row.get("tier"), held.get("tier"), packs.recorded_tier(pid))
    plugins = _plugins(folder)
    plugins["complete"] = bool(plugins["complete"] and held.get("ok"))
    return {"id": pid, "version": str(held.get("version") or row.get("version") or ""), "runs_code": code,
            "code_files": code_files, "connectors": connectors,
            "channels": [Path(str(c)).stem for c in held.get("channels") or []],
            "brain_items": _brain_items(folder), **plugins}


def app_connector(cid: str) -> Optional[dict]:
    """The same answer for a service that ships with Javis, or None when there is no such service."""
    import mcp_catalog
    con = (mcp_catalog.tat_ca() or {}).get(cid)
    if not isinstance(con, dict):
        return None
    runs = str(con.get("transport") or "http").lower() == "stdio" or bool(con.get("command"))
    return {"id": cid, "version": "", "runs_code": runs, "code_files": 0,
            "connectors": [connector_info(dict(con, id=cid))], "channels": [],
            "brain_items": {"agents": [], "workflows": [], "skills": []}, "tools": [], "pages": [],
            "manages_access": False, "open_address": False, "tool_hooks": False, "has_plugins": False,
            "complete": True}
