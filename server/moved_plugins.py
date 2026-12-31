"""Plugins that left the app for a Javis Store pack, and the machines that still need the app's copy (2026-12-31).

A plugin few people use belongs in a pack, not in every install. Deleting it from the app in the same version would take
it away, on an ordinary update, from the people who do use it. So its folder moves to `system/plugins-moved/<slug>`,
which Javis does not list, and `kept_dirs` says which of those folders THIS machine keeps: the plugin is in use here and
its pack has not taken over yet. Everybody else sees it only in the Store.

Nothing is downloaded, installed or written to decide this. The answer comes from files that are there anyway (which
packs are installed, which connections exist, which plugins the owner switched), so installing the pack is one press
when the owner likes, and going back to an older Javis finds everything as it was.

Moving one more plugin: `docs/quy-uoc-dev.md`, "Chuyển một plugin từ lõi sang Javis Store".
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import List

MOVED_DIR = Path(__file__).resolve().parent.parent / "system" / "plugins-moved"

# slug of the app's old plugin -> the pack that brings it now. The pack's plugin has ANOTHER slug and the SAME tool names:
# pack_install refuses a pack plugin named like one of the app, and equal tool names mean a machine never gets a tool
# twice, whichever of app and pack is updated first.
#   connector  a plugin that was ON for everybody and does nothing without this connection: in use when the connection's
#              card is installed or the connection exists. A plugin without it was OFF until the owner switched it on: in
#              use when the owner ever moved its switch.
MOVED = {
    "meta-ads-graph": {"pack": "javis.meta-ads-graph", "connector": "meta-ads-graph"},
    "tool-audit": {"pack": "javis.tool-usage-log"},
}

_KEPT = {"sig": None, "dirs": []}


def _in_use(slug: str, move: dict, state: dict) -> bool:
    """Whether this machine still needs the app's copy of `slug`. Raises when it cannot tell."""
    if slug in (state.get("removed") or []):
        return False                        # the owner uninstalled it
    import packs
    brought = packs.recorded_plugins(move["pack"])
    if brought:
        return False                        # the pack carries it now, also while the owner keeps that pack switched off
    if move.get("connector"):
        if brought is not None:
            return True                     # the card is installed at a version that still needs the app's plugin
        import mcp_store
        return move["connector"] in mcp_store.connector_ids()
    return slug in (state.get("enabled") or []) or slug in (state.get("disabled") or [])


def kept_dirs() -> List[Path]:
    """The folders in `system/plugins-moved` this machine still uses. plugins_host treats them as bundled plugins.

    On the path of every tool list, so the answer is kept until one of the three files it depends on changes. When a
    file cannot be read right now, the plugin stays and the answer is not kept: one too many beats one lost."""
    import mcp_store
    import packs
    import plugins_host
    sig = (str(MOVED_DIR),) + tuple((str(p), plugins_host._stat_sig(p))
                                    for p in (plugins_host._STATE_PATH, packs.LEDGER, mcp_store.STORE))
    if sig == _KEPT["sig"]:
        return list(_KEPT["dirs"])
    state = plugins_host._read_state()
    dirs, sure = [], True
    for slug, move in MOVED.items():
        folder = MOVED_DIR / slug
        if not folder.is_dir():
            continue
        try:
            keep = _in_use(slug, move, state)
        except Exception as e:  # noqa: BLE001
            print(f"[plugins] moved plugin '{slug}': {type(e).__name__}: {e}", file=sys.stderr)
            keep, sure = True, False
        if keep:
            dirs.append(folder)
    _KEPT.update(sig=sig if sure else None, dirs=dirs)
    return list(dirs)


def pack_removed(pid: str) -> None:
    """The owner uninstalled pack `pid`, which had taken over a plugin of the app: that one stays gone too, instead of
    coming back out of `system/plugins-moved` the moment its pack is no longer there."""
    import plugins_host
    for slug, move in MOVED.items():
        if move["pack"] == pid:
            plugins_host.set_removed(slug, True)
