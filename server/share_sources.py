"""What plugins have shared with other people, for the Sharing page (2026-12-21).

The Sharing page lists everything the owner handed to someone else. The core's own kind is the public link
(share_store.py: a file or a conversation, open to anyone with the address). Other kinds belong to a plugin: the
plugin that manages people can share an assistant, a workflow or an app with a team or one person. Such a plugin
registers a source here through `ctx.register_share_source(kinds, list_items, revoke)`, and the page shows its items
in the same list, each with whom it is shared with and its own Revoke button.

A source:

- `kinds`: {kind id: label}. The label is a key of the plugin's `strings` (plugin.yaml) or plain text, as for the
  plugin's menu item, and the dashboard shows it on a filter chip and on each row.
- `list_items()` -> a list of dicts: `id` (unique in the source), `kind` (one of `kinds`), `name`, `to` (whom it is
  shared with, already in words: "Team Sales", "Lan Nguyen") and optional `created` (epoch seconds). Anything else
  is dropped; a broken item is skipped, never shown half-drawn.
- `revoke(id)` -> True when the item is no longer shared.

Only a plugin that ships with Javis or came in an installed pack may register one (plugins_host checks), one source
per plugin, removed when the plugin is turned off or removed. A source that raises, or does not answer within
LIST_DEADLINE seconds, is reported as failed for that call and the rest of the page still loads. A source still busy
with an earlier call is not asked again until it answers, so a hung plugin holds one worker thread, never one per
visit of the page.
"""
from __future__ import annotations

import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, wait
from typing import Callable, Dict, Iterable, List, Optional

MAX_KINDS = 12
MAX_ITEMS = 500           # per source and call: the page is a list for people, not an export
TEXT_MAX = 120
LIST_DEADLINE = 4.0      # seconds one GET /share/others waits for all sources together
_KIND_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
_LABEL_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,39}$")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")

_lock = threading.Lock()
_sources: Dict[str, dict] = {}
_busy: set = set()       # sources whose list_items has not answered yet
_pool: Optional[ThreadPoolExecutor] = None


def _text(v, limit: int = TEXT_MAX) -> str:
    s = _CONTROL_RE.sub(" ", str(v if v is not None else "")).strip()
    return re.sub(r"\s+", " ", s)[:limit].strip()


def _clean_kinds(kinds) -> Dict[str, str]:
    if not isinstance(kinds, dict) or not kinds:
        raise ValueError("kinds must be a non-empty dict {kind id: label}")
    if len(kinds) > MAX_KINDS:
        raise ValueError(f"at most {MAX_KINDS} kinds")
    out = {}
    for k, label in kinds.items():
        kid = str(k or "")
        if not _KIND_RE.match(kid):
            raise ValueError(f"bad kind id: {k!r}")
        lab = _text(label, 40)
        if not lab:
            raise ValueError(f"kind {kid!r} needs a label")
        out[kid] = lab
    return out


def register(slug: str, kinds, list_items: Callable[[], Iterable[dict]], revoke: Callable[[str], bool]) -> None:
    """Install (or replace) the source of one plugin."""
    if not callable(list_items) or not callable(revoke):
        raise ValueError("list_items and revoke must be callables")
    src = {"kinds": _clean_kinds(kinds), "list": list_items, "revoke": revoke}
    with _lock:
        _sources[str(slug)] = src


def unregister(slug: str) -> bool:
    with _lock:
        return _sources.pop(str(slug), None) is not None


def keep_only(slugs: Iterable[str], keep: Iterable[str] = ()) -> List[str]:
    """Drop the sources of plugins that are no longer loaded (turned off, removed, refused). `keep`: slugs left as
    they are whatever happens (a plugin hidden by another folder of the same name). Returns the dropped slugs."""
    alive = set(slugs) | set(keep)
    with _lock:
        gone = [s for s in _sources if s not in alive]
        for s in gone:
            _sources.pop(s, None)
    return gone


def slugs() -> List[str]:
    with _lock:
        return sorted(_sources)


def _snapshot() -> Dict[str, dict]:
    with _lock:
        return dict(_sources)


def _label(slug: str, label: str) -> dict:
    """A label the dashboard can show: a key of the plugin's strings (`plugin.<slug>.<key>`) or plain text."""
    if _LABEL_KEY_RE.match(label):
        return {"key": f"plugin.{slug}.{label}", "text": label}
    return {"key": "", "text": label}


def _clean_item(slug: str, kinds: Dict[str, str], raw) -> Optional[dict]:
    if not isinstance(raw, dict):
        return None
    iid = _text(raw.get("id"), 200)
    kind = str(raw.get("kind") or "")
    name = _text(raw.get("name"))
    to = _text(raw.get("to"))
    if not iid or kind not in kinds or not name or not to:
        return None
    try:
        created = int(raw.get("created") or 0)
    except (TypeError, ValueError, OverflowError):
        created = 0
    return {"source": slug, "id": iid, "kind": kind, "name": name, "to": to, "created": max(0, created)}


def _pool_get() -> ThreadPoolExecutor:
    global _pool
    with _lock:
        if _pool is None:
            _pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="share-src")
        return _pool


def _list_one(slug: str, fn: Callable) -> list:
    try:
        return list(fn() or [])
    finally:
        with _lock:
            _busy.discard(slug)


def collect(deadline: float = LIST_DEADLINE) -> dict:
    """Every source's items, for GET /share/others: {"sources": [...], "items": [...], "failed": [slugs]}.
    The sources are asked side by side; one that raises, is still busy from an earlier call, or misses `deadline`
    goes into `failed` and the others are listed all the same."""
    sources, items, failed, jobs = [], [], [], {}
    snap = sorted(_snapshot().items())
    for slug, src in snap:
        sources.append({"slug": slug, "kinds": {k: _label(slug, v) for k, v in src["kinds"].items()}})
        with _lock:
            if slug in _busy:
                failed.append(slug)
                continue
            _busy.add(slug)
        try:
            jobs[slug] = _pool_get().submit(_list_one, slug, src["list"])
        except Exception as e:  # noqa: BLE001 - the pool is shut down at exit
            with _lock:
                _busy.discard(slug)
            failed.append(slug)
            print(f"[share_sources] '{slug}' not asked: {type(e).__name__}: {e}", file=sys.stderr)
    if jobs:
        wait(list(jobs.values()), timeout=max(0.0, float(deadline)))
    for slug, src in snap:
        job = jobs.get(slug)
        if job is None:
            continue
        if not job.done():
            failed.append(slug)
            print(f"[share_sources] '{slug}' list took longer than {deadline}s", file=sys.stderr)
            continue
        try:
            got = job.result()
        except Exception as e:  # noqa: BLE001 - one broken source never empties the page
            failed.append(slug)
            print(f"[share_sources] '{slug}' list failed: {type(e).__name__}: {e}", file=sys.stderr)
            continue
        n = 0
        for raw in got:
            it = _clean_item(slug, src["kinds"], raw)
            if it is None:
                continue
            items.append(it)
            n += 1
            if n >= MAX_ITEMS:
                break
    items.sort(key=lambda x: -x["created"])
    return {"sources": sources, "items": items, "failed": sorted(failed)}


def revoke(slug: str, item_id: str) -> bool:
    """Ask the source to stop sharing one item. False when the source is unknown, refuses or fails."""
    src = _snapshot().get(str(slug or ""))
    iid = _text(item_id, 200)
    if not src or not iid:
        return False
    try:
        return src["revoke"](iid) is True
    except Exception as e:  # noqa: BLE001
        print(f"[share_sources] '{slug}' revoke failed: {type(e).__name__}: {e}", file=sys.stderr)
        return False
