"""Check installed packs and plugins against a core version before updating to it (C2, 2026-12-15).

The Update button replaces the core in one go. A pack whose `compat.app` range leaves out the new version, or a plugin
built for a plugin API number the new core no longer offers, would simply stop loading after the restart, and the owner
would find out by a missing tool. So before an update starts, Javis compares what is installed with the release it is
about to install, and when something would stop the owner is told which and decides: update anyway, or wait for the
pack to catch up.

Two checks, both read only:
- packs: `packs.compat_with(target)`, the range each installed pack states;
- plugins: the plugin API range of the target (`plugin_api.api_range` on that release's copy of plugin_api.py)
  against the `requires_api` of every plugin running now that does not ship with the app (pack, user and brain
  plugins). One that is off, or already refused, is left out: the update changes nothing for it.

The release's plugin_api.py is fetched by the caller (it knows where releases live). When it cannot be read, only the
packs are checked and `api_unknown` says so: this check warns, it never blocks an update on its own guess.
"""
import packs
import plugin_api
import plugins_host


def plugin_conflicts(version, oldest, vault_roots=()) -> list:
    """Plugins running now, not shipped with the app, that a core offering plugin API `oldest`..`version` would not load:
    [{"kind": "plugin", "id", "name", "needs"}]."""
    out, seen = [], set()
    for root in [None, *[str(r) for r in vault_roots or () if r]]:
        try:
            items = plugins_host.describe(root)
        except Exception:  # noqa: BLE001 - one brain that cannot be listed does not hide the others
            continue
        for p in items:
            key = (p.get("source"), p.get("dir"))
            if key in seen or p.get("source") == "bundled" or not p.get("loaded"):
                continue
            seen.add(key)
            need = int(p.get("requires_api") or 0)
            if not plugin_api.supports({"requires_api": need}, version, oldest):
                out.append({"kind": "plugin", "id": str(p.get("slug") or ""), "name": str(p.get("name") or ""),
                            "needs": need})
    return out


def conflicts(target_version, api_source=None, vault_roots=(), lang="vi") -> dict:
    """What would stop working on Javis `target_version`:
    {"items": [...], "api_unknown": bool}. `api_source`: the text of that release's plugin_api.py, None when it could
    not be read; `lang` names the packs. Never raises: a check that fails reports nothing rather than blocking the owner."""
    items = []
    try:
        for p in packs.compat_with(str(target_version or ""), lang):
            items.append({"kind": "pack", "id": p["id"], "name": p["name"], "range": p["range"]})
    except Exception as e:  # noqa: BLE001
        print(f"[update check] packs: {type(e).__name__}: {e}")
    rng = plugin_api.api_range(api_source) if api_source else None
    if rng:
        try:
            items.extend(plugin_conflicts(rng[0], rng[1], vault_roots))
        except Exception as e:  # noqa: BLE001
            print(f"[update check] plugins: {type(e).__name__}: {e}")
    return {"items": items, "api_unknown": rng is None}
