"""Built-in paid catalog: paid packs the core knows without the public Store index (2026-12-24).

A paid pack (today one: Javis Business, pack id `javis.business`) is sold by the Javis cloud and is not listed in the
public Store index. The core still needs three things for it: a Store card with the Buy link, an install after the
owner signs in ("I have bought it" on the Staff page, or the shop's `#license-code=` link), and an update notice.

- `CATALOG`: the pack id, the product id (the same word: the cloud only serves a pack whose product is its id), the
  name, the Buy link (https on my.javisos.com, as packs_store._buy_url wants) and the API origin.
- An index entry with the same id always wins: these entries are only used for an id the index does not list
  (`missing_from`). Stale or failed index: what it still lists counts as listed.
- Without a saved code the entry has no version and no fingerprint: the card offers only Buy and "I have bought it".
- With a code saved (packs_fetch.cloud_code: a `JB-` key or a `JM-` machine token), `latest()` asks
  `GET <API_ORIGIN>/api/packs/<id>/latest.json` with `Authorization: Bearer <code>` (packs_fetch sends the saved token
  to that host only). The answer is a Store-index-shaped entry {id, version, download {url, sha256, size, sig, key_id}};
  its version and download fill the card, the install and the update check.
- Cache: `CACHE`, one row per pack, keyed by a hash of the code (a new code is asked at once, never with the old
  answer). A good answer and a refusal (401, 403: wrong code, expired past its grace days, revoked) last `TTL`, the
  index's own cadence; the Store's Refresh asks again at most once per `MIN_REFRESH`. A refusal means no update and no
  notice. A network error keeps the last good answer and is retried after `RETRY`, quietly. Refresh asks again sooner
  where a new answer is likely: `PRESS_RETRY` after a network error, `RENEW_RETRY` after a 403 (a plan just renewed).
- The card must never call the installed version the newest when nobody could say so (2026-12-31: a code that stopped
  working read "this is the latest" for days). `newest()` answers how the question went, `latest_check` on the entry:
  "ok"; "no_code" (none saved, nobody asked); "signin" (401: the cloud no longer knows the saved code, because the plan
  was released or moved, or a new key replaced it; it never works again, so the way on is to sign in); "ended" (403: the
  plan is over, cancelled or locked); "offline" (no usable answer, also while an older good one is kept).
- A pack installed from these entries, or downloaded from the API origin, is checked against the paid signing keys
  (pack_signing.check_paid); free packs never are.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import sys
import time
from typing import Optional

from config import STATE_DIR

API_ORIGIN = "https://api.javisos.com"
BUY_URL = "https://my.javisos.com/buy"

CATALOG = {
    "javis.business": {
        "product": "javis.business",
        "name": {"vi": "Javis Business", "en": "Javis Business"},
        "icon": "/static/logos/javis-business.svg",
        "description": {
            "vi": "Cho nhiều người dùng chung một máy Javis: mỗi người một tài khoản, một Sub Brain riêng và đúng quyền "
                  "chủ máy cấp.",
            "en": "Lets several people share one Javis: each person gets an account, an own Sub Brain and exactly the "
                  "rights the owner gives.",
        },
        "buy_url": BUY_URL,
        "api_origin": API_ORIGIN,
    },
}

CACHE = STATE_DIR / "paid-packs-latest.json"
TTL = 6 * 3600          # packs_store.TTL: no more often than the index itself
MIN_REFRESH = 5 * 60    # the Store's Refresh button asks again at most this often
RETRY = 5 * 60          # after a network error
PRESS_RETRY = 20        # Refresh pressed after a network error
RENEW_RETRY = 90        # Refresh pressed after a 403 (the cloud answers one code 60 times an hour)
TIMEOUT = 15.0          # the whole latest.json call; the Store page waits for it
MAX_JSON = 64 * 1024

_VERSION_RE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z.+_-]{0,39}$")
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
_KEY_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def is_api_url(url: str) -> bool:
    """True for an address on the Javis cloud's API origin (the host paid packs are served from)."""
    u = str(url or "").strip()
    return u == API_ORIGIN or u.startswith(API_ORIGIN + "/")


def latest_url(pid: str) -> str:
    return f"{API_ORIGIN}/api/packs/{pid}/latest.json"


def latest_zip_url(pid: str) -> str:
    """The newest zip, used as the card's download address until latest.json has answered."""
    return f"{API_ORIGIN}/api/packs/{pid}/latest.zip"


def missing_from(index_packs) -> list:
    """The built-in ids the index does not list."""
    listed = {g.get("id") for g in index_packs or [] if isinstance(g, dict)}
    return [pid for pid in CATALOG if pid not in listed]


def entry(pid: str, latest: Optional[dict] = None) -> Optional[dict]:
    """The Store entry of a built-in pack, in the shape packs_store._lam_sach gives every index entry. `latest` is the
    checked latest.json answer, or None (no version, the download address of the newest zip, no fingerprint)."""
    meta = CATALOG.get(pid)
    if not meta:
        return None
    import packs_store
    dl = (latest or {}).get("download") or {"url": latest_zip_url(pid)}
    raw = {
        "id": pid, "name": meta["name"], "description": meta["description"], "icon": meta["icon"],
        "version": (latest or {}).get("version") or "", "author": {"name": "Javis"},
        "kind": "bundle", "tier": "code", "verified": True,
        "provides": {"connectors": [], "channels": []},
        "paid": {"product": meta["product"], "buy_url": meta["buy_url"]},
        "listing": {"purchase_url": meta["buy_url"]},
        "download": dl,
    }
    out = packs_store._lam_sach(raw)
    out["catalog"] = "builtin"
    return out


def _clean(pid: str, d) -> Optional[dict]:
    """latest.json checked field by field: {version, download} or None when it is not the contract for this pack."""
    if not isinstance(d, dict) or d.get("id") != pid:
        return None
    version = d.get("version")
    dl = d.get("download")
    if not isinstance(version, str) or not _VERSION_RE.match(version) or version.lower() == "latest":
        return None
    if not isinstance(dl, dict):
        return None
    url, sha = dl.get("url"), dl.get("sha256")
    if not isinstance(url, str) or not url.startswith(f"{API_ORIGIN}/api/packs/{pid}/") or len(url) > 500:
        return None
    if not isinstance(sha, str) or not _SHA_RE.match(sha.lower()):
        return None
    size = dl.get("size")
    sig, key_id = dl.get("sig"), dl.get("key_id")
    return {"version": version, "download": {
        "url": url, "sha256": sha.lower(),
        "size": size if isinstance(size, int) and not isinstance(size, bool) and size >= 0 else 0,
        "sig": sig[:200] if isinstance(sig, str) else "",
        "key_id": key_id if isinstance(key_id, str) and _KEY_ID_RE.match(key_id) else ""}}


def _tag(code: str) -> str:
    # Slow on purpose: the tag sits in a plain cache file, so it must not be cheap to turn back into the code.
    return hashlib.pbkdf2_hmac("sha256", code.encode("utf-8"), b"javis-paid-latest", 100_000)[:8].hex()


def _read() -> dict:
    try:
        d = json.loads(CACHE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(pid: str, row: dict) -> None:
    d = _read()
    d[pid] = row
    try:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        tmp = CACHE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        tmp.replace(CACHE)
    except OSError as e:
        print(f"[paid packs] could not save {CACHE.name}: {e}", file=sys.stderr)


def _due(row: dict, tag: str, now: float, refresh: bool) -> bool:
    if not isinstance(row, dict) or row.get("tag") != tag:
        return True
    age = now - float(row.get("fetched_at") or 0)
    retry_at = float(row.get("retry_at") or 0)
    if age < -RETRY or retry_at > now + 2 * RETRY:
        return True                                # stamped by a clock that was ahead: it would hold Refresh back for days
    if row.get("state") == "error" or retry_at:    # no answer the last time, with or without an older good one kept
        return now >= retry_at or (refresh and now >= retry_at - RETRY + PRESS_RETRY)
    if row.get("state") == "refused" and row.get("status") not in (401, 403):
        return True                                # saved before 2026-12-31, without the reason: ask once more
    return age >= TTL or (refresh and age >= (RENEW_RETRY if row.get("status") == 403 else MIN_REFRESH))


def _check_of(row) -> str:
    """How the last question went, from its cached row (see `latest_check` in the module text)."""
    state = row.get("state")
    if state == "ok":
        return "offline" if row.get("retry_at") else "ok"
    if state == "refused":
        return "ended" if row.get("status") == 403 else "signin"
    return "offline"


async def _ask(pid: str) -> tuple:
    """("ok", latest) | ("refused", 401 or 403) | ("error", None). Never raises."""
    import packs_fetch
    try:
        raw = await asyncio.wait_for(packs_fetch.tai(latest_url(pid), tran=MAX_JSON), TIMEOUT)
    except packs_fetch.LoiTai as e:
        if getattr(e, "status", None) in (401, 403):
            return "refused", e.status
        print(f"[paid packs] {pid} latest.json: {getattr(e, 'status', '') or 'error'}", file=sys.stderr)
        return "error", None
    except Exception as e:  # noqa: BLE001 - timeout or transport: quiet
        print(f"[paid packs] {pid} latest.json: {type(e).__name__}", file=sys.stderr)
        return "error", None
    try:
        got = _clean(pid, json.loads(raw.decode("utf-8")))
    except (ValueError, UnicodeDecodeError):
        got = None
    if not got:
        print(f"[paid packs] {pid} latest.json: not the expected shape", file=sys.stderr)
        return "error", None
    return "ok", got


async def newest(pid: str, refresh: bool = False, force: bool = False, now: Optional[float] = None) -> tuple:
    """(latest, check): the newest release of built-in pack `pid` for the saved code, {version, download} or None, and
    how the question went (`latest_check`, see the module text). `refresh`: the Store's Refresh; `force`: ask now
    whatever the cache says (a signature check whose cached answer did not match the file)."""
    import packs_fetch
    if pid not in CATALOG:
        return None, "offline"
    code = packs_fetch.cloud_code()
    if not code:
        return None, "no_code"
    now = time.time() if now is None else now
    tag = _tag(code)
    row = _read().get(pid)
    if force or _due(row, tag, now, refresh):
        state, got = await _ask(pid)
        if state == "ok":
            row = {"tag": tag, "state": state, "fetched_at": now, "latest": got}
        elif state == "refused":
            row = {"tag": tag, "state": state, "status": got, "fetched_at": now, "latest": None}
        elif isinstance(row, dict) and row.get("tag") == tag and row.get("state") == "ok":
            row = dict(row, retry_at=now + RETRY)
        else:
            row = {"tag": tag, "state": state, "fetched_at": now, "retry_at": now + RETRY}
        _write(pid, row)
    return (row.get("latest") if row.get("state") == "ok" else None), _check_of(row)


async def latest(pid: str, refresh: bool = False, force: bool = False, now: Optional[float] = None) -> Optional[dict]:
    """The newest release alone, or None (no code, refused, or never reached)."""
    return (await newest(pid, refresh=refresh, force=force, now=now))[0]


async def merge(index_packs, refresh: bool = False) -> list:
    """The index entries plus a built-in entry for each built-in id the index does not list."""
    out = list(index_packs or [])
    for pid in missing_from(index_packs):
        try:
            got, how = await newest(pid, refresh=refresh)
        except Exception as e:  # noqa: BLE001 - the card still shows, with Buy only
            print(f"[paid packs] {pid}: {type(e).__name__}", file=sys.stderr)
            got, how = None, "offline"
        e = entry(pid, got)
        if e:
            e["latest_check"] = how
            out.append(e)
    return out


async def update_entries(index_packs, installed: dict) -> list:
    """For the update check: the built-in entries of installed packs the index does not list, with a saved code and a
    good latest.json answer. Refused or unreachable: nothing, so no notice."""
    out = []
    for pid in missing_from(index_packs):
        if pid not in (installed or {}):
            continue
        got = await latest(pid)
        if got:
            out.append(entry(pid, got))
    return out


async def install_entry(inspected: dict, url: str, index_packs) -> tuple:
    """(is_paid, entry) for a pack just downloaded by `/packs/install-url`.

    Paid when its index entry (by id or by download address) carries `paid`, when it came from the API origin, or when
    its id is a built-in paid pack the index does not list. `entry` is what the signature is checked against: the paid
    index entry, else the built-in entry with the newest latest.json answer, else the index entry by id, else None."""
    pid = str((inspected or {}).get("id") or "")
    index = [g for g in index_packs or [] if isinstance(g, dict)]
    by_id = next((g for g in index if g.get("id") == pid), None)
    by_url = next((g for g in index if str((g.get("download") or {}).get("url") or "") == str(url or "")), None)
    sold = lambda g: bool(g and isinstance(g.get("paid"), dict) and g["paid"].get("product"))  # noqa: E731
    builtin = by_id is None and pid in CATALOG
    if not (sold(by_id) or sold(by_url) or is_api_url(url) or builtin):
        return False, None
    if sold(by_id):
        return True, by_id
    if builtin:
        return True, entry(pid, await latest(pid))
    return True, by_id
