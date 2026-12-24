"""Locked menu slots: the few places where the free core shows a paid feature it does not ship (2026-12-21).

Javis OS (MIT) and Javis Business (the pack `javis.business`, a plugin) show the same menu. The core holds no
permission code for those features. It only draws a few locked items: the item sits in its usual group, dimmer, with
a lock at its right edge, and a tap opens a short intro page. Decided 2026-12-21: locks live in this one file and are
few, never spread over the app.

- `SLOTS`: the known slots. Today one: `staff` (Staff and permissions), in the System group after Settings.
- Unlocking: a bundled or pack plugin whose menu item declares `unlocks: staff` (plugin_menu.menu_of checks the id,
  plugins_host checks the source). Its item then stands where the locked item stood and the locked item is gone.
- The intro page has two states. `upgrade` when the Store catalog lists the slot's pack (read from the catalog cache
  the Store already keeps, packs_store._doc_cache: no network here), `soon` otherwise. The upgrade link is the
  entry's own `listing.purchase_url` or `homepage` when it is an https address on javisos.com, else
  `DEFAULT_UPGRADE_URL` (the Store address is the owner's setting, so another store may list the pack). When the
  entry is a paid pack (`paid` in the catalog, 2026-12-22) the item carries `store: true` and "Upgrade" opens the
  pack's own Store card instead: buying there carries the install id and the return address, and the code is saved
  where the pack is installed and updated. A paid pack the index does not list at all uses the core's built-in entry
  (paid_packs.CATALOG, 2026-12-24), so its item reads `upgrade` with `store: true` too. A pack that
  is installed but whose plugin does not unlock the slot (turned off, failed to load) reads `installed`: the page
  points to the Packs page, never to buying it again.
- "Tell me when it is out": a flag in the owner's settings (`locked_slots.notify.<slot>`). The Store update check
  that already runs (pack_updates.check, at most once in six hours, catalog from the same cache) calls `on_catalog`;
  once the pack is listed, the owner gets ONE bell notice and the flag is cleared. No call to any other server.
- Owner only: an account that is not the owner gets no locked item (main.py, GET /ui/plugin-menu), and the dashboard
  never draws one for it (rail-layout.js).
"""
from __future__ import annotations

import re
import sys
from typing import Iterable, List, Optional
from urllib.parse import urlparse

# slot id -> where the locked item sits and which Store pack unlocks it. `after` is the app page it follows in its
# group; `icon` a Lucide name of dashboard/icons.manifest.json.
SLOTS = {
    "staff": {"group": "he_thong", "after": "settings", "icon": "users", "pack": "javis.business"},
}
ID_PREFIX = "lock:"                # the menu id of a locked item in the dashboard: "lock:<slot>"
CHANNEL_PREFIX = "locked:"         # bell channel; a tap opens the slot's page (notifications.js)
DEFAULT_UPGRADE_URL = "https://javisos.com/business"
UPGRADE_HOST = "javisos.com"       # the upgrade link must stay on this site or a subdomain of it
URL_MAX = 300
_URL_BAD = re.compile(r"[\s\"'<>\\`\x00-\x1f\x7f]")


def known(slot) -> bool:
    return isinstance(slot, str) and slot in SLOTS


def _https(value) -> str:
    """An https address on javisos.com safe to open in a new tab, or "" (catalog text is written by strangers)."""
    if not isinstance(value, str):
        return ""
    url = value.strip()
    if not url.startswith("https://") or len(url) > URL_MAX or _URL_BAD.search(url):
        return ""
    try:
        host = urlparse(url).hostname or ""
    except ValueError:
        return ""
    host = host.lower()
    return url if host == UPGRADE_HOST or host.endswith("." + UPGRADE_HOST) else ""


def catalog_entry(packs, slot: str) -> Optional[dict]:
    """The Store entry of the pack that unlocks `slot`, or None when the catalog does not list it."""
    want = SLOTS.get(slot, {}).get("pack")
    for g in packs or []:
        if isinstance(g, dict) and want and g.get("id") == want:
            return g
    return None


def upgrade_url(entry) -> str:
    """Where "Upgrade" leads: the entry's purchase link, else its homepage, else the default page."""
    entry = entry if isinstance(entry, dict) else {}
    listing = entry.get("listing") if isinstance(entry.get("listing"), dict) else {}
    return _https(listing.get("purchase_url")) or _https(entry.get("homepage")) or DEFAULT_UPGRADE_URL


def unlocked_by(items: Iterable[dict]) -> set:
    """The slots unlocked by the given dashboard menu items (plugins_host.ui_menu, already source-checked)."""
    return {it.get("unlocks") for it in items or () if isinstance(it, dict) and known(it.get("unlocks"))}


def _cached_packs() -> list:
    try:
        import packs_store
        return packs_store._doc_cache().get("packs") or []
    except Exception as e:  # noqa: BLE001 - no catalog reads as "soon"
        print(f"[locked slots] catalog cache: {type(e).__name__}: {e}", file=sys.stderr)
        return []


def _builtin_entry(pid: str) -> Optional[dict]:
    try:
        import paid_packs
        return paid_packs.entry(pid)
    except Exception as e:  # noqa: BLE001 - no built-in entry reads as "soon"
        print(f"[locked slots] built-in catalog: {type(e).__name__}: {e}", file=sys.stderr)
        return None


def _notify_flags() -> dict:
    try:
        import config
        raw = ((config.read_settings().get("locked_slots") or {}).get("notify") or {})
        return raw if isinstance(raw, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def notify_wanted(slot: str) -> bool:
    return known(slot) and _notify_flags().get(slot) is True


def set_notify(slot: str, on: bool) -> None:
    """Remember (or forget) that the owner asked to be told when the slot's pack is out."""
    if not known(slot):
        raise ValueError(f"unknown slot: {slot!r}")
    import config
    config.update_settings({"locked_slots": {"notify": {slot: bool(on)}}})


def locked(items: Iterable[dict], packs=None) -> List[dict]:
    """The locked items the owner's menu draws: every known slot no loaded plugin item unlocks, with its page state.
    `packs` is the Store catalog; left out, the cached one (no network)."""
    done = unlocked_by(items)
    todo = [s for s in SLOTS if s not in done]
    if not todo:
        return []
    packs = _cached_packs() if packs is None else packs
    flags = _notify_flags()
    out = []
    for slot in todo:
        meta = SLOTS[slot]
        entry = catalog_entry(packs, slot)
        if entry is None:
            # 2026-12-24: a paid pack the index does not list has its entry built into the core (paid_packs.CATALOG,
            # no network): "Upgrade" then opens that card, whose Buy link goes to the shop.
            entry = _builtin_entry(meta["pack"])
        state = "installed" if _installed(meta["pack"]) else ("upgrade" if entry else "soon")
        out.append({
            "id": ID_PREFIX + slot, "slot": slot, "group": meta["group"], "after": meta["after"],
            "icon": meta["icon"], "state": state,
            "upgrade_url": upgrade_url(entry) if entry else "",
            # 2026-12-22: the entry is a paid pack sold from its Store card (`paid`, packs_store._paid). "Upgrade" then
            # opens that card, where Buy carries this install's id and Enter code saves the code the install needs.
            "store": bool(entry and isinstance(entry.get("paid"), dict) and entry["paid"].get("product")),
            "pack": meta["pack"],
            "notify": flags.get(slot) is True,
        })
    return out


def _installed(pack_id: str) -> bool:
    try:
        import pack_install
        return pack_id in (pack_install.doc_so() or {})
    except Exception:  # noqa: BLE001
        return False


def on_catalog(packs) -> List[dict]:
    """Called with a fresh Store catalog (pack_updates.check). For each slot the owner asked to hear about whose pack
    is now listed: one bell notice, then the flag is cleared, so it never rings twice. A pack already installed only
    clears the flag. Returns the notices added."""
    flags = _notify_flags()
    out = []
    for slot in SLOTS:
        if flags.get(slot) is not True:
            continue
        entry = catalog_entry(packs, slot)
        if not entry:
            continue
        pack = SLOTS[slot]["pack"]
        if not _installed(pack):
            item = _notice(slot)
            if item:
                out.append(item)
        set_notify(slot, False)
    return out


def _notice(slot: str) -> Optional[dict]:
    import inbox
    import localefmt
    import notify_policy
    title = localefmt.chu("Javis Business đã ra mắt", "Javis Business is out")
    body = localefmt.chu("Nhân viên và phân quyền đã có trong Javis Business. Bấm để xem.",
                         "Staff and permissions are now in Javis Business. Press to see it.")
    dec = notify_policy.decide("update", "important", title)
    # The owner asked for this one by name, so a muted Store group never drops it: at worst it lands quietly.
    quiet = dec["verdict"] != "loud"
    return inbox.add(body, kind="system", title=title, label="Javis Business", source="store",
                     channel=CHANNEL_PREFIX + slot, dedup="locked-slot:" + slot, group=dec["group"],
                     level=dec["level"], sig=dec["sig"], filtered=quiet, why=dec["why"])
