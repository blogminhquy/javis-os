"""A plugin's one item in the dashboard menu, and the words it adds to the dashboard's dictionary (E2, 2026-12-17).

A plugin that serves a page of its own (`ctx.register_http`) may put one item in the dashboard's side menu. A tap
opens that page inside the Javis frame (top bar, bell and menu stay), in place of a page of the app. The item goes in
one of the menu's five groups, never a group of its own, and a plugin has at most one item. Its label can follow the
dashboard's language: the plugin adds a few vi and en strings, and the label names one of them.

In `plugin.yaml`:

    page: ""                 # the plugin's page, as before (the Open page button on its card)
    menu:
      label: members         # a key of `strings` below, or plain text (at most 40 characters)
      icon: users            # a name from dashboard/icons.manifest.json (Lucide)
      group: he_thong        # viec, bo_nao, nang_luc, ket_noi or he_thong; left out: he_thong
      page: ""               # optional: another page of the same plugin; left out: the `page` above
      unlocks: staff         # optional: the locked item this one replaces (locked_slots.SLOTS)
    strings:
      vi: {members: "Thành viên"}
      en: {members: "Members"}

What is checked here, so a broken manifest never draws a broken menu: the group is one of the five, the label is short
and plain, the icon is one the dashboard has, the page is a GET route the plugin registered itself (so the item
never opens someone else's page or a page that answers 404). Strings go in only for the languages Javis knows, at most
60 short ones per language, and the dashboard files them under `plugin.<slug>.`, so a plugin can never replace a word
of the app itself.

`unlocks` (2026-12-21, locked_slots.py): the free core shows a few locked items for paid features. An item that names
one of those slots takes its place: same group (the slot's group, whatever `group` says), same spot, and the locked
item is gone. Only a known slot id is taken; anything else leaves the item out, like any other wrong field. Only a
bundled plugin or a plugin of an installed pack may unlock (plugins_host.LoadedPlugin): a user plugin keeps its item
but not the unlock.

Who sees the item is decided by main.py (`GET /ui/plugin-menu`): the owner always; another account only when the page
is public or the permission provider lets that account open that exact path, the same question the auth guard asks
when the page is loaded.
"""
from __future__ import annotations

import functools
import json
import re
import sys
from pathlib import Path
from typing import Iterable, Optional, Tuple

from locked_slots import SLOTS as LOCKED_SLOTS

GROUPS = ("viec", "bo_nao", "nang_luc", "ket_noi", "he_thong")
DEFAULT_GROUP = "he_thong"
DEFAULT_ICON = "puzzle"
LABEL_MAX = 40
TEXT_MAX = 200
KEYS_MAX = 60
ID_PREFIX = "ext:"          # the menu id of a plugin's page in the dashboard: "ext:<slug>"
STRING_PREFIX = "plugin."   # where a plugin's strings live in the dashboard's dictionary

_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,39}$")
_ICON_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
_PAGE_RE = re.compile(r"^[A-Za-z0-9._~-]+(/[A-Za-z0-9._~-]+)*$")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")
_ICONS_FILE = Path(__file__).resolve().parent.parent / "dashboard" / "icons.manifest.json"


@functools.lru_cache(maxsize=1)
def icon_names() -> frozenset:
    """The Lucide names the dashboard ships (dashboard/icons.manifest.json). Empty when the file cannot be read."""
    try:
        data = json.loads(_ICONS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return frozenset()
    names = set()
    for group in (data.get("groups") or {}).values():
        if isinstance(group, list):
            names.update(str(n) for n in group)
    return frozenset(names)


def _plain(text) -> str:
    """One line of plain text, or "" when the value is not a string or carries control or invisible characters."""
    if not isinstance(text, str):
        return ""
    text = text.strip()
    return "" if not text or _CONTROL_RE.search(text) else text


def _page(value) -> Optional[str]:
    """A page path under /ext/<slug>/ ("" is the plugin's root page), or None when it is not one."""
    if value is None:
        return ""
    if not isinstance(value, str):
        return None
    page = value.strip("/")
    if page and (not _PAGE_RE.match(page) or any(p in (".", "..") for p in page.split("/"))):
        return None
    return page


def menu_of(manifest) -> Tuple[Optional[dict], str]:
    """(the checked menu item, "") from a manifest, (None, "") when it declares none, (None, why) when it is wrong."""
    manifest = manifest if isinstance(manifest, dict) else {}
    raw = manifest.get("menu")
    if raw is None:
        return None, ""
    if not isinstance(raw, dict):
        return None, "menu: one item, written as a mapping (label, icon, group, page, unlocks)"
    label = _plain(raw.get("label"))
    if not label or len(label) > LABEL_MAX:
        return None, f"menu.label: plain text or a key of strings, at most {LABEL_MAX} characters"
    icon = raw.get("icon")
    if icon is None or icon == "":
        icon = DEFAULT_ICON
    icon = str(icon).strip()
    if not _ICON_RE.match(icon) or (icon_names() and icon not in icon_names()):
        return None, f"menu.icon: {icon!r} is not in the dashboard's icon set (dashboard/icons.manifest.json)"
    group = raw.get("group")
    group = DEFAULT_GROUP if group in (None, "") else str(group).strip()
    if group not in GROUPS:
        return None, "menu.group: one of " + ", ".join(GROUPS)
    page = _page(raw["page"] if "page" in raw else manifest.get("page", ""))
    if page is None:
        return None, "menu.page: a path of the plugin's own pages, like \"\" or \"settings\""
    out = {"label": label, "icon": icon, "group": group, "page": page}
    unlocks = raw.get("unlocks")
    if unlocks not in (None, ""):
        if isinstance(unlocks, str) and unlocks.strip() in LOCKED_SLOTS:
            out["unlocks"] = unlocks.strip()
        else:
            # A slot this core does not know (a newer plugin): keep the item as an ordinary one, as a core without
            # slots would, so a paid plugin never loses its menu entry on an older core.
            print(f"[plugins] menu.unlocks {unlocks!r} ignored: not one of " + ", ".join(LOCKED_SLOTS), file=sys.stderr)
    return out, ""


def strings_of(manifest, languages: Iterable[str]) -> dict:
    """{language: {key: text}} from a manifest's `strings`, for the languages Javis knows. Anything malformed is left
    out quietly: a missing word shows the label as written, it never breaks the menu."""
    manifest = manifest if isinstance(manifest, dict) else {}
    raw = manifest.get("strings")
    if not isinstance(raw, dict):
        return {}
    known = {str(code) for code in languages}
    out = {}
    for lang, table in raw.items():
        if str(lang) not in known or not isinstance(table, dict):
            continue
        words = {}
        for key, text in table.items():
            key, text = str(key), _plain(text)
            if _KEY_RE.match(key) and text and len(text) <= TEXT_MAX and len(words) < KEYS_MAX:
                words[key] = text
        if words:
            out[str(lang)] = words
    return out


def item(slug: str, menu: Optional[dict], strings: dict, routes) -> Optional[dict]:
    """The menu item the dashboard draws for one loaded plugin, or None when it has no menu or its page is not one of
    its own GET routes. `routes` are the plugin's registered HTTP routes ({"path", "methods", "public"})."""
    if not menu:
        return None
    page = menu.get("page", "")
    if not any(r.get("path") == page and "GET" in (r.get("methods") or ()) for r in (routes or [])):
        return None
    words = {lang: {STRING_PREFIX + slug + "." + k: v for k, v in table.items()}
             for lang, table in (strings or {}).items()}
    label = menu["label"]
    has_key = any(label in table for table in (strings or {}).values())
    # An item that unlocks a slot stands in the slot's group and spot, whatever `group` says.
    slot = LOCKED_SLOTS.get(menu.get("unlocks") or "")
    unlock = {"unlocks": menu["unlocks"], "after": slot["after"]} if slot else {}
    return {
        "id": ID_PREFIX + slug,
        "slug": slug,
        "group": slot["group"] if slot else menu["group"],
        "icon": menu["icon"],
        "path": f"/ext/{slug}/" + page,
        "label": label,
        "label_key": STRING_PREFIX + slug + "." + label if has_key else "",
        "strings": words,
        **unlock,
    }
