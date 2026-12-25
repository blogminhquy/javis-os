"""Tell the owner in the bell when an installed Store pack has a newer version (0.335.0).

The Store page already shows a banner with the packs that can be updated, but only to someone who opens it. This
module puts ONE notice in the bell (the inbox) listing what can be updated; pressing it opens the Store, where the
banner, the "Có bản mới" filter and the "Update all" button take it from there.

No background scan (0.340.0, decided 2026-10-26: a timer that fetched the catalog every six hours whether anyone used
Javis or not cost resources for nothing). Nothing runs on its own: the check rides on the dashboard, at most once per
`INTERVAL`, and reads the catalog through `packs_store.lay`, whose cache answers without any network for six hours. A
Javis nobody has open does no work at all. Two calls carry it:
  - the dashboard opening (`/version`, the call it already makes for the version label), `on_open`;
  - the side rail's once-a-minute poll while a tab is on screen (`/rail/summary`), `on_poll`. Without it a dashboard
    left open for days never checked again, because `/version` is only asked when the page loads (2026-12-14).

Rules:
  - Only packs installed from the Store or a zip (they have a row in the install ledger, `pack_install.doc_so`); the
    connectors that ship with the app update with the app.
  - Each version is announced once: `STATE` remembers the last version told per pack, so the bell does not ring every
    six hours for the same update, and the next version rings again.
  - The notice is "important" (2026-12-14). As "info" it was filed under Filtered, already read, on every Javis whose
    "Updates" group was set to "Important and up", so the owner never saw it. It is still silent when that group is
    on "Urgent only" or off.
  - Javis never updates anything on its own: an update installs new code and goes through a confirm screen, one pack
    at a time or all of them in one go.
  - A stale catalog (the last fetch failed) is not used: better one notice late than a notice built from old data.
"""
from __future__ import annotations

import asyncio
import json
import sys
import time
from typing import Dict, List, Optional

from config import STATE_DIR
import localefmt

STATE = STATE_DIR / "pack-update-notices.json"
INTERVAL = 6 * 3600         # at most one check per six hours, the same as the catalog cache (`packs_store.TTL`)
CHANNEL = "store:updates"   # the dashboard opens the Store for a bell item on this channel (notifications.js)
MAX_LINES = 8
LEVEL = "important"         # see the module rules: "info" was filtered away under "Important and up"
DEDUP = "pack-updates:" + LEVEL + ":"
OLD_DEDUP = "pack-updates:"  # the key of the notices sent as "info" (before 2026-12-14)
RULE_KEY, RULE = "_rule", "2"   # marks a STATE file written since the notice became "important"

_LAST = [0.0]
_BUSY = [False]


def _name(g: dict) -> str:
    names = g.get("name") or {}
    if not isinstance(names, dict):
        return str(names or g.get("id") or "")
    lang = localefmt.ngon_ngu_giao_dien()
    return str(names.get(lang) or names.get("en") or next(iter(names.values()), "") or g.get("id") or "")


def find_updates(store_packs, installed: dict) -> List[dict]:
    """Installed packs whose Store version is newer: [{id, name, from, to}]. Version compare is numeric
    (`packs._ver`), so 1.10.0 is newer than 1.9.0 and a Store entry with an older number is never an "update"."""
    import packs
    out = []
    for g in store_packs or []:
        if not isinstance(g, dict):
            continue
        row = (installed or {}).get(g.get("id"))
        renamed = False
        if not row:
            # 0.440.0: the pack changed its id (`replaces`); the old id installed here is updated by the new pack.
            old = next((o for o in (g.get("replaces") or []) if o in (installed or {})), "")
            row, renamed = ((installed or {}).get(old), True) if old else (None, False)
        cur, new = str((row or {}).get("version") or ""), str(g.get("version") or "")
        if not row or not cur or not new:
            continue
        if renamed or packs._ver(new) > packs._ver(cur):
            out.append({"id": str(g["id"]), "name": _name(g), "from": cur, "to": new})
    return out


def _load() -> Dict[str, str]:
    try:
        d = json.loads(STATE.read_text(encoding="utf-8"))
        return {str(k): str(v) for k, v in d.items()} if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d: Dict[str, str]) -> None:
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        tmp.replace(STATE)
    except OSError as e:
        print(f"[pack updates] could not save {STATE}: {e}", file=sys.stderr)


def _forget_filtered(told: Dict[str, str]) -> Dict[str, str]:
    """One time, for a STATE file written while the notice was "info": a version whose notice was filed under Filtered
    (already read, never seen) is not counted as told, so it is announced once at the new level. With the group on
    "all" a version whose notice did ring stays told. On "Important and up" nothing does: a version that rang while
    the group was still on "all" is then announced once more, the price of not missing the filtered ones."""
    import inbox
    import notify_policy
    # With the group on "Important and up" every "info" notice was filtered, and the old notice itself may be gone
    # from the inbox by now (it keeps a fixed number of items and trims read ones first): nothing counts as told.
    if notify_policy.mode_of("update")["mode"] == "important":
        return {}
    out = dict(told)
    for it in inbox.danh_sach(limit=500, include_hidden=True):
        key = str(it.get("dedup") or "")
        if (it.get("channel") != CHANNEL or not it.get("filtered") or not key.startswith(OLD_DEDUP)
                or key.startswith(DEDUP)):
            continue
        for part in key[len(OLD_DEDUP):].split(","):
            pid, _, ver = part.rpartition("@")
            if pid and out.get(pid) == ver:
                del out[pid]
    return out


def notify(updates: List[dict]) -> Optional[dict]:
    """Put one bell notice for the updates not announced yet. Returns the inbox item, or None when nothing is new."""
    told = _load()
    if told.pop(RULE_KEY, "") != RULE:
        told = _forget_filtered(told)
    told[RULE_KEY] = RULE
    fresh = [u for u in updates or [] if told.get(u["id"]) != u["to"]]
    if not fresh:
        _save(told)
        return None
    import inbox
    n = len(fresh)
    title = localefmt.chu(f"Store có bản mới cho {n} gói đã cài", f"Store has updates for {n} installed packs") \
        if n > 1 else localefmt.chu(f"Store có bản mới: {fresh[0]['name']} {fresh[0]['to']}",
                                    f"Store update: {fresh[0]['name']} {fresh[0]['to']}")
    lines = [f"- {u['name']}: {u['from']} → {u['to']}" for u in fresh[:MAX_LINES]]
    if n > MAX_LINES:
        lines.append(localefmt.chu(f"- và {n - MAX_LINES} gói khác", f"- and {n - MAX_LINES} more"))
    body = "\n".join(lines) + "\n\n" + localefmt.chu(
        "Bấm để mở Javis Store, cập nhật từng gói hoặc tất cả một lần. Javis không tự cập nhật: bạn vẫn là người "
        "bấm xác nhận.",
        "Press to open the Javis Store and update one pack or all of them at once. Javis never updates on its own: "
        "you still press confirm.")
    # 0.403.0: a notice of the group "update"; Javis Core's rules decide if it rings (see LEVEL).
    import notify_policy
    dec = notify_policy.decide("update", LEVEL, title)
    if dec["verdict"] == "drop":
        told.update({u["id"]: u["to"] for u in fresh})
        _save(told)
        return None
    item = inbox.add(body, kind="system", title=title, label="Javis Store", source="store", channel=CHANNEL,
                     dedup=DEDUP + ",".join(sorted(f"{u['id']}@{u['to']}" for u in fresh)),
                     group=dec["group"], level=dec["level"], sig=dec["sig"], filtered=dec["verdict"] != "loud",
                     why=dec["why"])
    told.update({u["id"]: u["to"] for u in fresh})
    _save(told)
    return item


async def check() -> Optional[dict]:
    """One check: the Store catalog (cached for `INTERVAL`) against the install ledger.

    2026-12-24: plus each installed paid pack the index does not list (paid_packs.CATALOG), when a code is saved: its
    latest.json, cached like the index. Refused (401, 403) or unreachable: nothing is announced for it."""
    import pack_install
    import packs_store
    d = await packs_store.lay()
    index_ok = bool(d.get("ok")) and not d.get("stale")
    installed = pack_install.doc_so()
    try:
        import paid_packs
        paid = await paid_packs.update_entries(d.get("packs") or [], installed)
    except Exception as e:  # noqa: BLE001 - never stops the index notice
        print(f"[pack updates] paid packs: {type(e).__name__}: {e}", file=sys.stderr)
        paid = []
    if not index_ok and not paid:
        return None
    if index_ok:
        # 2026-12-21: a locked menu item whose owner pressed "Tell me when it is out" rings once its pack is listed
        # (locked_slots.py). Same catalog, no extra fetch.
        try:
            import locked_slots
            locked_slots.on_catalog(d.get("packs") or [])
        except Exception as e:  # noqa: BLE001 - never stops the update notice
            print(f"[pack updates] locked slots: {type(e).__name__}: {e}", file=sys.stderr)
    store_packs = list(d.get("packs") or []) if index_ok else []
    return notify(find_updates(store_packs + paid, installed))


def due(now: Optional[float] = None) -> bool:
    """True when a check may run: none is running and the last one is at least `INTERVAL` old."""
    now = time.time() if now is None else now
    return not _BUSY[0] and not (_LAST[0] and now - _LAST[0] < INTERVAL)


async def on_open(now: Optional[float] = None) -> None:
    """Called when the owner opens the dashboard (main's `/version`, as a background task). Checks at most once per
    `INTERVAL`; any other call returns at once. A failed check only logs: the next open after six hours tries again."""
    now = time.time() if now is None else now
    if not due(now):
        return
    _BUSY[0], _LAST[0] = True, now
    try:
        await check()
    except Exception as e:      # noqa: BLE001 - a broken check must never stop the scheduler
        print(f"[pack updates] {type(e).__name__}: {e}", file=sys.stderr)
    finally:
        _BUSY[0] = False


def on_poll(loop, now: Optional[float] = None) -> bool:
    """Called from the side rail's poll (main's `/rail/summary`, a worker thread) while a dashboard tab is on screen.
    Almost every call ends at `due`, two comparisons; when a check is due it is handed to the server's event loop and
    this returns at once. True when a check was started."""
    if loop is None or not loop.is_running() or not due(now):
        return False
    asyncio.run_coroutine_threadsafe(on_open(now), loop)
    return True
