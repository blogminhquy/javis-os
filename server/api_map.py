"""The API map of one custom API connection: every endpoint it has, searchable, stored as one JSON file.

A connection made with the `http-api` card has one tool, `api_request`. The map lists the endpoints the API
describes (api_spec.py reads its OpenAPI, Swagger or Postman file) so `api_search` can find the right one, and it
remembers which endpoints a real call has already answered with 2xx ("verified").

File: STATE_DIR/api_maps/<conn_id>.json

    {"version": 1, "title", "kind", "sources": [{"kind", "source", "url", "fetched_at"}], "truncated",
     "auth": {"style", "note", "apply"}, "operations": [...], "updated_at"}

Rules kept here (tests/python/test_api_map.py, section B):
- Sources rank preset > openapi > learned for the same "METHOD path"; a refresh of one source replaces only that
  source's rows, and a row keeps "verified" across refreshes.
- No secret is ever written here: the map holds paths, names and descriptions, never a key or a header value.
- Every write is a temp file plus os.replace under one lock, so concurrent verifications and a refresh never leave
  a half-written or lost file. Two imports of one connection run one after the other.
- The inferred key format is applied only to a NEW connection whose owner left the format empty. A later refresh
  never turns it on; it keeps it on only while the inferred format is unchanged.
"""
from __future__ import annotations

import asyncio
import collections
import json
import os
import re
import threading
import time
import unicodedata
import weakref
from urllib.parse import urlsplit

import api_spec
import config
import http_api_mcp
import localefmt

MAP_DIR = config.STATE_DIR / "api_maps"
MAX_MAP_BYTES = 8_000_000
VERSION = 1
_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_PRIORITY = {"preset": 3, "openapi": 2, "learned": 1}
_CACHE_MAX = 8

_lock = threading.Lock()
# conn_id -> ((mtime_ns, size), data, index or None); the index (_build_index) is built on first search or match
_cache: "collections.OrderedDict[str, tuple]" = collections.OrderedDict()
_import_locks: "weakref.WeakKeyDictionary" = weakref.WeakKeyDictionary()   # event loop -> {conn_id: Lock}


def _path(conn_id):
    if not isinstance(conn_id, str) or not _ID.match(conn_id):
        return None
    return MAP_DIR / f"{conn_id}.json"


# ------------------------------------------------------------------ disk (callers hold _lock)

def _parse(p):
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and isinstance(data.get("operations"), list) else None


def _read_cached(conn_id):
    """The parsed map, shared and read-only: hot paths (one check per API call) skip re-parsing a large file."""
    p = _path(conn_id)
    if p is None:
        return None
    try:
        st = p.stat()
    except OSError:
        _cache.pop(conn_id, None)
        return None
    key = (st.st_mtime_ns, st.st_size)
    hit = _cache.get(conn_id)
    if hit and hit[0] == key:
        _cache.move_to_end(conn_id)
        return hit[1]
    data = _parse(p)
    if data is not None:
        _remember(conn_id, key, data)
    return data


def _remember(conn_id, key, data, index=None):
    _cache[conn_id] = (key, data, index)
    _cache.move_to_end(conn_id)
    while len(_cache) > _CACHE_MAX:
        _cache.popitem(last=False)


def _fit(data):
    """JSON text under MAX_MAP_BYTES: drop every body first, then operations from the end."""
    text = json.dumps(data, ensure_ascii=False)
    if len(text.encode("utf-8")) <= MAX_MAP_BYTES:
        return text, data
    data = dict(data, truncated=True, operations=[dict(o, body=None) for o in data.get("operations") or []])
    text = json.dumps(data, ensure_ascii=False)
    ops = data["operations"]
    while len(text.encode("utf-8")) > MAX_MAP_BYTES and ops:
        size = len(text.encode("utf-8"))
        keep = max(0, min(len(ops) - 1, int(len(ops) * MAX_MAP_BYTES / size * 0.97)))
        ops = ops[:keep]
        data = dict(data, operations=ops)
        text = json.dumps(data, ensure_ascii=False)
    return text, data


def _write(conn_id, data, carry=None):
    """carry: the index of the version this one only re-flags (mark_verified); kept when no operation moved."""
    p = _path(conn_id)
    if p is None:
        raise ValueError("bad connection id")
    text, data = _fit(data)
    MAP_DIR.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    for attempt in range(5):
        try:
            os.replace(tmp, p)
            break
        except PermissionError:          # Windows: a reader in another process holds the file a moment
            if attempt == 4:
                tmp.unlink(missing_ok=True)
                raise
            time.sleep(0.05 * (attempt + 1))
    st = p.stat()
    index = None
    if carry is not None:
        ops = [o for o in data.get("operations") or [] if isinstance(o, dict)]
        if len(ops) == len(carry["ops"]):
            index = dict(carry, ops=ops)
    _remember(conn_id, (st.st_mtime_ns, st.st_size), data, index)


def _indexed(conn_id):
    """(data, index) of the cached map, the index built once per version of the file. Callers hold _lock."""
    data = _read_cached(conn_id)
    if data is None:
        return None, None
    key, _data, index = _cache[conn_id]
    if index is None:
        index = _build_index(data)
        _cache[conn_id] = (key, data, index)
    return data, index


# ------------------------------------------------------------------ public store

def load(conn_id: str) -> dict | None:
    """A fresh copy of the map, safe to change; None when there is none or the id is not a connection id."""
    p = _path(conn_id)
    if p is None:
        return None
    with _lock:
        return _parse(p)


def save(conn_id: str, data: dict) -> None:
    with _lock:
        _write(conn_id, data)


def delete(conn_id: str) -> bool:
    p = _path(conn_id)
    if p is None:
        return False
    with _lock:
        _cache.pop(conn_id, None)
        p.with_name(p.name + ".tmp").unlink(missing_ok=True)
        try:
            p.unlink()
            return True
        except FileNotFoundError:
            return False


# ------------------------------------------------------------------ merge, search, match

def _key(op) -> str:
    return f'{str(op.get("method") or "GET").upper()} {op.get("path") or "/"}'


def _empty() -> dict:
    return {"version": VERSION, "title": "", "kind": "", "sources": [], "truncated": False,
            "auth": {"style": "", "note": "", "apply": False}, "operations": [], "updated_at": 0}


def merge(current: dict | None, operations: list, source: str, *, spec_truncated: bool | None = None) -> dict:
    """A new map: `current` without its rows from `source`, plus `operations` where no stronger source has them.

    spec_truncated: whether the description just read was cut. Given by an import, it replaces the mark of the
    previous read; None keeps it (a merge of learned rows does not read the description again)."""
    out = dict(_empty(), **(current or {}))
    if spec_truncated is not None:
        out["spec_truncated"] = bool(spec_truncated)
    old = [o for o in (current or {}).get("operations") or [] if isinstance(o, dict)]
    verified = {_key(o) for o in old if o.get("verified")}
    rank = _PRIORITY.get(source, 0)
    rows = {}
    for o in old:
        if o.get("source") != source:
            rows[_key(o)] = dict(o)
    for o in operations or []:
        if not isinstance(o, dict):
            continue
        row = dict(o, method=str(o.get("method") or "GET").upper(), source=source)
        row.setdefault("params", [])
        row.setdefault("tags", [])
        row.setdefault("summary", "")
        row.setdefault("operation_id", "")
        row.setdefault("body", None)
        k = _key(row)
        row["verified"] = bool(row.get("verified")) or k in verified
        have = rows.get(k)
        if have is None or rank > _PRIORITY.get(have.get("source"), 0):
            rows[k] = row
    ops = list(rows.values())
    capped = len(ops) > api_spec.MAX_OPERATIONS
    if capped:
        ops = sorted(ops, key=lambda o: -_PRIORITY.get(o.get("source"), 0))[:api_spec.MAX_OPERATIONS]
    # "truncated" is recomputed, never carried: the description's own cut (spec_truncated) or this cap
    out["truncated"] = capped or bool(out.get("spec_truncated"))
    out["operations"] = ops
    out["version"] = VERSION
    out["updated_at"] = time.time()
    return out


def _fold(text) -> str:
    text = unicodedata.normalize("NFD", str(text).replace("đ", "d").replace("Đ", "D"))
    return "".join(c for c in text if not unicodedata.combining(c))


def _tokens(text) -> list:
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", str(text or ""))
    return [t for t in re.split(r"[\W_]+", _fold(text).lower()) if t]


def _fields(op):
    """(weight, tokens) per searchable field of one operation."""
    path = re.sub(r"\{[^{}]*\}", " ", str(op.get("path") or ""))
    return ((3, set(_tokens(path))), (2, set(_tokens(op.get("operation_id")))), (2, set(_tokens(op.get("summary")))),
            (2, set(t for tag in op.get("tags") or [] for t in _tokens(tag))),
            (1, set(_tokens(op.get("method")))),
            (1, set(t for x in op.get("params") or [] if isinstance(x, dict) for t in _tokens(x.get("name")))))


def _score(query_tokens, op, fields=None) -> float:
    total = 0.0
    for weight, toks in (fields if fields is not None else _fields(op)):
        for q in query_tokens:
            if q in toks:
                total += weight
            elif len(q) >= 4 and any(len(t) >= 4 and (t.startswith(q) or q.startswith(t)) for t in toks):
                total += weight / 2           # "order" finds "orders"
    return total


def _required(op) -> list:
    req = [x.get("name") for x in op.get("params") or [] if isinstance(x, dict) and x.get("required")]
    if isinstance(op.get("body"), dict) and op["body"].get("required"):
        req.append("body")
    return [str(x) for x in req if x]


def _row(op) -> dict:
    return {"op": _key(op), "summary": op.get("summary") or "", "required": _required(op),
            "source": op.get("source") or "", "verified": bool(op.get("verified"))}


def _rank(ops, fields, query, limit) -> list:
    limit = max(1, int(limit or 10))
    q = list(dict.fromkeys(_tokens(query)))
    if not q:
        return [_row(o) for o in ops[:limit]]
    scored = [(_score(q, o, f), len(str(o.get("path") or "")), i, o)
              for i, (o, f) in enumerate(zip(ops, fields))]
    scored = [s for s in scored if s[0] > 0]
    scored.sort(key=lambda s: (-s[0], s[1], s[2]))
    return [_row(s[3]) for s in scored[:limit]]


def search(data: dict | None, query: str, limit: int = 10) -> list:
    """Compact rows, best match first; an empty query lists the first endpoints."""
    ops = [o for o in (data or {}).get("operations") or [] if isinstance(o, dict)]
    return _rank(ops, [_fields(o) for o in ops], query, limit)


def search_conn(conn_id: str, query: str, limit: int = 10) -> list:
    """search() on a connection's saved map, through its index: the words of every endpoint are read once per
    version of the map, not once per search. Blocking: call it from a thread."""
    if _path(conn_id) is None:
        return []
    with _lock:
        _data, index = _indexed(conn_id)
    return _rank(index["ops"], index["fields"], query, limit) if index else []


def _clean_path(path) -> str:
    p = str(path or "").split("#", 1)[0].split("?", 1)[0].strip()
    if not re.match(r"^[A-Za-z][A-Za-z0-9+.-]*://", p) and not p.startswith("/"):
        p = "/" + p
    if len(p) > 1:
        p = p.rstrip("/") or "/"
    return p


def _template_re(path):
    parts = re.split(r"(\{[^{}/]+\})", _clean_path(path))
    return re.compile("".join("[^/]+" if x.startswith("{") and x.endswith("}") else re.escape(x) for x in parts))


def _build_index(data) -> dict:
    """Search words per endpoint, exact paths, and compiled templates grouped by method and "/" count (a variable
    never spans a "/", so only templates with as many segments as the request can match it)."""
    ops = [o for o in (data or {}).get("operations") or [] if isinstance(o, dict)]
    exact, templates = {}, {}
    for i, o in enumerate(ops):
        method, have = str(o.get("method") or "").upper(), _clean_path(o.get("path"))
        exact.setdefault((method, have), i)
        n = have.count("{")
        if n:
            templates.setdefault((method, have.count("/")), []).append((n, i, _template_re(have)))
    for group in templates.values():
        group.sort(key=lambda t: (t[0], t[1]))          # fewest variables first, then file order: like _match
    return {"ops": ops, "fields": [_fields(o) for o in ops], "exact": exact, "templates": templates}


def _match_pos(index, method, path):
    """Position in index["ops"] of the operation a request hits, or None: the same answer as _match."""
    m = str(method or "GET").strip().upper() or "GET"
    want = _clean_path(path)
    pos = index["exact"].get((m, want))
    if pos is not None:
        return pos
    for _n, i, rx in index["templates"].get((m, want.count("/")), ()):
        if rx.fullmatch(want):
            return i
    return None


def _match(data, method, path):
    m = str(method or "GET").strip().upper() or "GET"
    want = _clean_path(path)
    best, best_vars = None, None
    for o in (data or {}).get("operations") or []:
        if not isinstance(o, dict) or str(o.get("method") or "").upper() != m:
            continue
        have = _clean_path(o.get("path"))
        if have == want:
            return o
        n = have.count("{")
        if n and (best_vars is None or n < best_vars) and _template_re(have).fullmatch(want):
            best, best_vars = o, n
    return best


def match(data: dict | None, method: str, path: str) -> dict | None:
    """The operation a real request hits: exact path first, then the template with the fewest variables."""
    o = _match(data, method, path)
    return dict(o) if o else None


def _split_op(op):
    method, _, path = str(op or "").strip().partition(" ")
    if not path:
        method, path = "GET", method
    return method, path.strip()


def detail(data: dict | None, op: str) -> dict | None:
    """Full row of "METHOD path" (a concrete path finds its template)."""
    return match(data, *_split_op(op))


def detail_conn(conn_id: str, op: str) -> dict | None:
    """detail() on a connection's saved map, through its index. Blocking: call it from a thread."""
    if _path(conn_id) is None:
        return None
    with _lock:
        _data, index = _indexed(conn_id)
    if not index:
        return None
    pos = _match_pos(index, *_split_op(op))
    return dict(index["ops"][pos]) if pos is not None else None


def operation_count(conn_id: str) -> int | None:
    """Endpoints in the connection's saved map, None when it has none."""
    if _path(conn_id) is None:
        return None
    with _lock:
        data = _read_cached(conn_id)
    return None if data is None else sum(1 for o in data.get("operations") or [] if isinstance(o, dict))


def mark_verified(conn_id: str, method: str, path: str) -> bool:
    """Mark the endpoint a 2xx call just hit. True only when this call flipped it."""
    if _path(conn_id) is None:
        return False
    with _lock:
        _cached, index = _indexed(conn_id)
        pos = _match_pos(index, method, path) if index else None
        if pos is None or index["ops"][pos].get("verified"):
            return False
        data = _parse(_path(conn_id))              # a private copy to change, never the shared cache
        ops = [o for o in (data or {}).get("operations") or [] if isinstance(o, dict)]
        if pos >= len(ops) or _key(ops[pos]) != _key(index["ops"][pos]) or ops[pos].get("verified"):
            return False
        ops[pos]["verified"] = True
        _write(conn_id, data, carry=index)         # only a flag changed: the index stays valid
        return True


def stop_applying(conn_id: str) -> bool:
    """The connection moved to another host: the key format inferred for the old one stops applying now."""
    if _path(conn_id) is None:
        return False
    with _lock:
        data = _parse(_path(conn_id))
        if not data or not (data.get("auth") or {}).get("apply"):
            return False
        data["auth"] = dict(data["auth"], apply=False)
        _write(conn_id, data)
        return True


def applied_auth_style(conn_id: str) -> str:
    """The inferred key format, when it was applied to this connection; else ""."""
    if _path(conn_id) is None:
        return ""
    with _lock:
        data = _read_cached(conn_id)
    auth = (data or {}).get("auth") or {}
    return str(auth.get("style") or "") if auth.get("apply") else ""


# ------------------------------------------------------------------ status and import

def _secrets(conn_id) -> dict:
    import mcp_store
    try:
        return mcp_store.connection_secrets(conn_id) or {}
    except Exception:
        return {}


def _connection_exists(conn_id) -> bool:
    import mcp_store
    try:
        return mcp_store.get_connection(conn_id) is not None
    except Exception:  # noqa: BLE001 - cannot tell: write, as before this check existed
        return True


# Why no key format was inferred, as a code the card turns into a sentence in the owner's language.
_REASONS = {api_spec.NOTE_SEVERAL: "several", api_spec.NOTE_PACK: "pack", api_spec.NOTE_UNSUPPORTED: "unsupported"}


def status(conn_id: str) -> dict:
    if _path(conn_id) is None:
        data = {}
    else:
        with _lock:
            data = _read_cached(conn_id) or {}
    ops = [o for o in data.get("operations") or [] if isinstance(o, dict)]
    auth = data.get("auth") or {}
    secrets = _secrets(conn_id) if _path(conn_id) else {}
    sources = [s for s in data.get("sources") or [] if isinstance(s, dict)]
    try:
        host = (urlsplit(str(secrets.get("base_url") or "")).hostname or "").lower()
    except ValueError:
        host = ""
    return {"exists": bool(data), "operations": len(ops),
            "by_source": dict(collections.Counter(str(o.get("source") or "") for o in ops)),
            "verified": sum(1 for o in ops if o.get("verified")), "kind": data.get("kind") or "",
            "title": data.get("title") or "", "source_url": (sources[-1].get("url") if sources else "") or "",
            "truncated": bool(data.get("truncated")), "auth_style": str(auth.get("style") or ""),
            "auth_applied": bool(auth.get("apply")), "auth_note": str(auth.get("note") or ""),
            "auth_reason": _REASONS.get(str(auth.get("note") or ""), ""),
            "auth_owner": bool(str(secrets.get("auth_style") or "").strip()), "host": host,
            "updated_at": data.get("updated_at") or 0}


def _import_lock(conn_id):
    loop = asyncio.get_running_loop()
    locks = _import_locks.setdefault(loop, {})
    return locks.setdefault(conn_id, asyncio.Lock())


async def import_for_connection(conn_id: str, *, new: bool) -> dict:
    """Read the API's own description and store it as this connection's map."""
    if _path(conn_id) is None:
        return {"ok": False, "error": localefmt.chu("Mã kết nối không hợp lệ.", "Invalid connection id.")}
    async with _import_lock(conn_id):
        if new:
            # A new connection, or one moved to another host, is another API: nothing of an old map carries over
            # (endpoints, verified flags, learned rows), and a failed import leaves no map rather than the old one.
            await asyncio.to_thread(delete, conn_id)
        secrets = _secrets(conn_id)
        doc, url, err = await api_spec.fetch_spec(secrets)
        if doc is None:
            return {"ok": False, "error": err}
        try:
            parsed = await asyncio.to_thread(_parse_clean, doc, str(secrets.get("base_url") or ""),
                                             http_api_mcp._secret_values(secrets))
        except (api_spec.SpecError, RecursionError) as e:
            return {"ok": False, "error": localefmt.chu("Không đọc được file mô tả API ({why}).",
                                                        "Could not read the API description ({why}).",
                                                        why=str(e)[:120])}
        except Exception as e:  # noqa: BLE001 - a stranger's file: a shape the parser missed must not 500 the refresh
            return {"ok": False, "error": localefmt.chu("Không đọc được file mô tả API ({why}).",
                                                        "Could not read the API description ({why}).",
                                                        why=type(e).__name__)}
        owner_style = bool(str(secrets.get("auth_style") or "").strip())

        def store():
            with _lock:
                # The connection may have been deleted while its description was read (up to ~90 s). Checked under
                # the lock: a delete removes the connection before its map (purge.py), so a map written before this
                # check is removed by that delete, and none is written after it.
                if not _connection_exists(conn_id):
                    return False
                current = _parse(_path(conn_id))
                data = merge(current, parsed["operations"], "openapi", spec_truncated=parsed["truncated"])
                data["title"], data["kind"] = parsed["title"], parsed["kind"]
                data["sources"] = ([s for s in (current or {}).get("sources") or []
                                    if isinstance(s, dict) and s.get("source") != "openapi"]
                                   + [{"kind": parsed["kind"], "source": "openapi", "url": url,
                                       "fetched_at": time.time()}])
                style, old = parsed["auth"]["style"], (current or {}).get("auth") or {}
                if new:
                    apply = bool(style) and not owner_style
                else:
                    apply = bool(style) and bool(old.get("apply")) and old.get("style") == style and not owner_style
                data["auth"] = {"style": style, "note": parsed["auth"]["note"], "apply": apply}
                _write(conn_id, data)
                return True
        if not await asyncio.to_thread(store):
            return {"ok": False, "error": localefmt.chu("Kết nối này đã bị xoá.", "This connection was deleted.")}
    return {"ok": True, **(await asyncio.to_thread(status, conn_id))}


def _scrub_tree(obj, values):
    if isinstance(obj, str):
        return http_api_mcp._scrub(obj, values)
    if isinstance(obj, list):
        return [_scrub_tree(x, values) for x in obj]
    if isinstance(obj, dict):
        return {(_scrub_tree(k, values) if isinstance(k, str) else k): _scrub_tree(v, values) for k, v in obj.items()}
    return obj


def _parse_clean(doc, base_url, values):
    """Parse a description, then blank every secret it quotes: an exported collection often carries the real key in
    an example, and the map is stored unencrypted and shown to the model."""
    parsed = api_spec.parse_document(doc, base_url)
    return _scrub_tree(parsed, values) if any(values) else parsed
