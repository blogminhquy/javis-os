"""What one Store item brings, for the "See details" window of its card (2026-12-28).

Until this file the Store said what a pack adds only once, on the consent screen before the install. After that there
was no place to read it again. `installed(pid)` answers for a pack on this machine and `app_connector(cid)` for a
service that ships with Javis.

Everything here is read from what Javis really loaded, never from what the catalog promises:

- tools of a plugin: the ones it registered, each with the level it declared (`plugins_host`), the level Javis enforces;
- a plugin that is not running now (the pack is off, or it failed to load): the names in its manifest, level "" (not
  known), because nothing registered them;
- tools of a connector: its `tool_meta`, the lists `mcp_catalog.classify` goes by. An entry may be a pattern (`get_*`);
- assistants, workflows, skills: the files in the pack folder, by the name written in them.

Levels use the three words of the whole app: "readonly", "safe", "full".

A pack that is not installed is not answered here: its files are not on the machine, so the page shows what the catalog
says and the consent screen still lists the rest before anything is installed.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import List, Optional

LEVELS = ("readonly", "safe", "full")
_FROM_META = {"read": "readonly", "write": "safe", "danger": "full"}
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


def connector_info(con: dict) -> dict:
    """Name, and tools by level, of one connector entry."""
    con = con if isinstance(con, dict) else {}
    meta = con.get("tool_meta") if isinstance(con.get("tool_meta"), dict) else {}
    tools: dict = {k: [] for k in LEVELS}
    for word, level in _FROM_META.items():
        names = meta.get(word)
        tools[level] = [str(x) for x in names if str(x or "").strip()] if isinstance(names, list) else []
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
           "has_plugins": False}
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
            out["tools"] += [{"name": str(n), "about": "", "level": ""} for n in manifest.get("tools") or []]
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
    if row.get("enabled") is False:
        # A pack that is off offers no connector and no channel, so the live list holds none of its own.
        row = packs.read_folder(folder)
        connectors: List[dict] = [connector_info(c) for c in row.get("_con_objs") or []]
    else:
        connectors = [connector_info(c) for c in packs.connector_layers().values() if c.get("_pack") == pid]
    try:
        code_files = sum(1 for _ in folder.rglob("*.py"))
    except OSError:
        code_files = 0
    return {"id": pid, "version": str(row.get("version") or ""), "runs_code": row.get("tier") == "code",
            "code_files": code_files, "connectors": connectors,
            "channels": [Path(str(c)).stem for c in row.get("channels") or []],
            "brain_items": _brain_items(folder), **_plugins(folder)}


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
            "manages_access": False, "open_address": False, "tool_hooks": False, "has_plugins": False}
