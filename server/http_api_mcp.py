"""Custom API connector: any REST API with an API key (transport "internal", catalog id `http-api`).

Many tools (POS, CRM, shipping, e-invoices...) publish a REST API and a key but no MCP server. The owner fills in a
base URL and a key on the Connections page; every engine then calls the API through ONE tool, `api_request`, and the
server adds the key on the way out. Several APIs are several connections, each namespaced by the hub.

A second tool, `api_search`, searches the connection's API map (api_map.py): every endpoint read from the API's own
OpenAPI, Swagger or Postman description, plus which ones a real call already answered with 2xx ("verified").

spec["secrets"] (from `mcp_store.resolved`, all encrypted at rest):
    base_url       required, e.g. https://api.example.com/v1
    api_key        required
    auth_style     optional, how the key travels. Empty = "Authorization: Bearer {key}". Also accepted:
                   "X-API-Key: {key}" (any header, {key} is replaced), "X-Token" (a bare header name, raw key),
                   "?api_key={key}" (query parameter). "Authorization: Basic {key}" with a "user:secret" key is
                   base64-encoded.
    extra_headers  optional, one "Name: value" per line, sent on every call (a shop id, a second secret)
    docs_url       optional, shown to the model so it can read the API docs; also where the map is read from
    notes          optional, the owner's notes for the model (common endpoints, rules)

Rules kept here (tests/python/test_http_api_connector.py):
- The key never reaches the model: it is not in the tool description and every secret value is scrubbed from results.
- The key only goes to the base URL's host: absolute URLs and redirects to another origin are refused / not followed.
- Plain http only for loopback, private and single-label hosts, so a key never crosses the internet in clear text.
- Permissions come from the catalog's `call_rules` on `method`: GET/HEAD/OPTIONS read, anything else needs Full
  access. So a GET may not carry a body or a method-override header, which would turn a read into a write.
- The model gets at most MAX_OUT characters. A javis_code script (audience "raw") gets the whole result up to the
  script's own cap, because it filters the data itself and only what it prints reaches the model.
- An empty `auth_style` uses the key format inferred from the API's description only when api_map applied it to this
  connection; the owner's own format always wins.
"""
from __future__ import annotations

import asyncio
import base64
import ipaddress
import json
import re
from urllib.parse import quote, quote_plus, urljoin, urlsplit

import httpx

import localefmt

_transport = None          # tests put an httpx.MockTransport here

METHODS = ("GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE")
READ_METHODS = ("GET", "HEAD", "OPTIONS")
TIMEOUT = 60.0
MAX_REDIRECTS = 5
MAX_READ = 2_000_000       # bytes read from the wire
MAX_OUT = 24_000           # characters handed to the model
RAW_READ_MAX = 3_000_000   # bytes read when a javis_code script reads the result itself
SEARCH_LIMIT, SEARCH_MAX = 10, 30
_OVERRIDE_HEADERS = {"x-http-method-override", "x-http-method", "x-method-override"}
_FIXED_HEADERS = {"host", "content-length", "transfer-encoding", "connection"}
_HEADER_NAME = re.compile(r"^[A-Za-z0-9!#$%&'*+.^_`|~-]+$")
_PLACEHOLDER = re.compile(r"\{(?:api_)?key\}")


def _err(vi, en):
    return "ERROR: " + localefmt.chu(vi, en)


def _t(name, description, props, required=None):
    return {"name": name, "description": description,
            "inputSchema": {"type": "object", "properties": props, "required": required or []}}


# ------------------------------------------------------------------ config

def _private_host(host: str) -> bool:
    h = (host or "").strip("[]").lower()
    if h == "localhost" or h.endswith((".localhost", ".local", ".lan", ".internal", ".home.arpa")):
        return True
    if "." not in h and ":" not in h:
        return True                       # single-label name on the LAN ("nas")
    try:
        ip = ipaddress.ip_address(h)
    except ValueError:
        return False
    return ip.is_private or ip.is_loopback or ip.is_link_local


def _base(secrets):
    """(base_url, origin, error)."""
    raw = str(secrets.get("base_url") or "").strip()
    parts = urlsplit(raw)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return "", "", _err("Địa chỉ gốc của API phải bắt đầu bằng https:// (ví dụ https://api.ten-dich-vu.com/v1).",
                            "The API base URL must start with https:// (for example https://api.example.com/v1).")
    if parts.scheme == "http" and not _private_host(parts.hostname):
        return "", "", _err("Địa chỉ http:// sẽ gửi API key qua mạng không mã hoá. Dùng https://, hoặc http chỉ cho "
                            "máy trong mạng nội bộ.",
                            "An http:// address would send the API key unencrypted. Use https://, or http only for a "
                            "machine on your local network.")
    base = raw.rstrip("/") + "/"
    return base, _origin(base), ""


def _origin(url):
    p = urlsplit(url)
    port = p.port or (443 if p.scheme == "https" else 80)
    return (p.scheme, (p.hostname or "").lower(), port)


def _auth(secrets):
    """(headers, query, secret_values, error) carrying the key."""
    key = str(secrets.get("api_key") or "").strip()
    if not key:
        return {}, {}, [], _err("Chưa có API key.", "No API key is set.")
    style = str(secrets.get("auth_style") or "").strip() or "Authorization: Bearer {key}"
    values = [key]
    m = re.fullmatch(r"\??\s*([A-Za-z0-9_.\-\[\]]+)\s*=\s*\{(?:api_)?key\}", style)
    if m:
        return {}, {m.group(1): key}, values, ""
    if ":" in style:
        name, tmpl = style.split(":", 1)
        name, tmpl = name.strip(), tmpl.strip()
        if not _HEADER_NAME.match(name) or not _PLACEHOLDER.search(tmpl):
            return {}, {}, [], _err("Cách gửi key phải có dạng 'Tên-header: ... {key}' hoặc '?tham_so={key}'.",
                                    "The key format must look like 'Header-Name: ... {key}' or '?param={key}'.")
        if tmpl.lower().startswith("basic ") and ":" in key:
            encoded = base64.b64encode(key.encode()).decode()
            values.append(encoded)
            return {name: _PLACEHOLDER.sub(encoded, tmpl)}, {}, values, ""
        return {name: _PLACEHOLDER.sub(key, tmpl)}, {}, values, ""
    if _HEADER_NAME.match(style):
        return {style: key}, {}, values, ""
    return {}, {}, [], _err("Cách gửi key phải có dạng 'Tên-header: ... {key}' hoặc '?tham_so={key}'.",
                            "The key format must look like 'Header-Name: ... {key}' or '?param={key}'.")


def _limits():
    """(bytes read from the wire, characters returned) for whoever reads this result."""
    try:
        import code_mode
        import tool_result_shaper
        if tool_result_shaper.audience() == "raw":
            return RAW_READ_MAX, code_mode.CALL_RESULT_MAX
    except Exception:
        pass
    return MAX_READ, MAX_OUT


def _applied_style(conn_id) -> str:
    """The key format api_map applied to this connection, or "" (lazy import: api_map imports api_spec, which
    imports this module)."""
    if not conn_id:
        return ""
    try:
        import api_map
        return api_map.applied_auth_style(str(conn_id))
    except Exception:
        return ""


def _relative(url, base) -> str:
    """The request's path under the base URL's path ("/"-led), or an absolute URL when it is outside it."""
    u, b = urlsplit(str(url)), urlsplit(base)
    base_path, path = b.path.rstrip("/"), u.path or "/"
    if not base_path:
        return path
    if path == base_path:
        return "/"
    if path.startswith(base_path + "/"):
        return path[len(base_path):]
    return f"{b.scheme}://{b.netloc}{path}"


def _extra_headers(secrets):
    out = {}
    for line in str(secrets.get("extra_headers") or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        name, value = line.split(":", 1)
        name = name.strip()
        if _HEADER_NAME.match(name):
            out[name] = value.strip()
    return out


# ------------------------------------------------------------------ tools

def _hub_name(spec, tool):
    ns = str((spec or {}).get("namespace") or "").strip()
    return f"{ns}__{tool}" if ns else tool


async def list_tools(spec):
    secrets = (spec or {}).get("secrets") or {}
    base = str(secrets.get("base_url") or "").strip()
    docs = str(secrets.get("docs_url") or "").strip()
    notes = str(secrets.get("notes") or "").strip()[:1500]
    desc = ("Call this connected REST API. Base URL: " + (base or "(not set)") + ". "
            "Authentication is added automatically by the server: never ask the user for the key and never put "
            "it in headers, query or body. `path` is relative to the base URL (an absolute URL must stay on the "
            "same host). GET/HEAD/OPTIONS only read; POST/PUT/PATCH/DELETE change data on the real service and "
            "need Full access on this connection, so use them only when the user asked for that change. "
            "Find the right endpoint and its parameters first with " + _hub_name(spec, "api_search") + ".")
    if docs:
        desc += " API documentation: " + docs + " (read it with a web fetch tool when unsure of an endpoint)."
    if notes:
        desc += " Owner's notes: " + notes
    return [_t("api_request", desc, {
        "method": {"type": "string", "enum": list(METHODS), "description": "HTTP method, default GET"},
        "path": {"type": "string", "description": "path under the base URL, e.g. /orders?status=new"},
        "query": {"type": "object", "description": "query parameters"},
        "body": {"description": "request body for POST/PUT/PATCH/DELETE: an object/array (JSON) or a string"},
        "body_format": {"type": "string", "enum": ["json", "form", "raw"],
                        "description": "json (default), form (x-www-form-urlencoded) or raw string"},
        "headers": {"type": "object", "description": "extra non-auth headers"},
    }, ["path"]), _t("api_search", (
        "Search this API's endpoint map (imported from its OpenAPI, Swagger or Postman description). Returns compact "
        "rows: op (METHOD path), summary, required params, source, verified. Pass detail=\"METHOD path\" for one "
        "endpoint's full parameters and body. Then call " + _hub_name(spec, "api_request") + "."), {
        "query": {"type": "string", "description": "words for the endpoint, e.g. 'create order' or 'stock levels'"},
        "limit": {"type": "integer", "description": f"rows to return, default {SEARCH_LIMIT}, at most {SEARCH_MAX}"},
        "detail": {"type": "string", "description": "\"METHOD path\" from a search row, for its full parameters"},
    })]


def _scrub(text, secrets_values):
    """Blank every secret in text, raw or URL-encoded (a key in a query string travels encoded)."""
    found = set()
    for s in secrets_values:
        if s and len(s) >= 4:
            found.update(x for x in (s, quote(s, safe=""), quote_plus(s)) if len(x) >= 4)
    for v in sorted(found, key=len, reverse=True):
        text = text.replace(v, "***")
    return text


def _secret_values(secrets) -> list:
    """Every secret of a connection that must never show: the key, its Basic form, the extra header values."""
    secrets = secrets or {}
    _headers, _query, values, _error = _auth(secrets)
    key = str(secrets.get("api_key") or "").strip()
    return list(dict.fromkeys([key, *values, *_extra_headers(secrets).values()]))


def _target(base, origin, path):
    path = str(path or "").strip()
    if path.startswith("//"):
        return "", _err("Đường dẫn không được đổi sang máy chủ khác.", "The path may not switch to another host.")
    if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", path):
        if _origin(path) != origin:
            return "", _err("Chỉ gọi được đúng máy chủ của địa chỉ gốc; API key không được gửi tới máy chủ khác.",
                            "Only the base URL's host can be called; the API key is never sent to another host.")
        return path, ""
    return urljoin(base, path.lstrip("/")), ""


def _model_headers(raw, blocked):
    if raw in (None, ""):
        return {}, ""
    if not isinstance(raw, dict):
        return {}, _err("headers phải là object.", "headers must be an object.")
    out = {}
    for k, v in raw.items():
        name, value = str(k).strip(), "" if v is None else str(v)
        if not _HEADER_NAME.match(name) or "\r" in value or "\n" in value:
            return {}, _err("Header không hợp lệ: " + name[:40], "Invalid header: " + name[:40])
        low = name.lower()
        if low in _OVERRIDE_HEADERS:
            return {}, _err("Không được đổi phương thức bằng header; hãy dùng đúng method.",
                            "The method may not be changed through a header; use the right method.")
        if low in blocked or low in _FIXED_HEADERS:
            continue                      # the server's auth and framing headers win
        out[name] = value
    return out, ""


def _body_kwargs(method, args):
    body = args.get("body")
    if body is None or body == "":
        return {}, ""
    if method in READ_METHODS:
        return {}, _err(method + " không được kèm body.", method + " may not carry a body.")
    fmt = str(args.get("body_format") or "").strip().lower() or ("raw" if isinstance(body, str) else "json")
    if fmt == "form":
        if not isinstance(body, dict):
            return {}, _err("body dạng form phải là object.", "A form body must be an object.")
        return {"data": {str(k): "" if v is None else str(v) for k, v in body.items()}}, ""
    if fmt == "raw":
        return {"content": body if isinstance(body, str) else json.dumps(body, ensure_ascii=False)}, ""
    return {"json": body}, ""


def _render(resp, data, truncated_wire, max_read=MAX_READ):
    ctype = (resp.headers.get("content-type") or "").lower()
    out = {"status": resp.status_code, "host": resp.request.url.host, "url": str(resp.request.url),
           "content_type": ctype.split(";")[0]}
    if resp.is_redirect and resp.headers.get("location"):
        out["location"] = resp.headers["location"]
    textual = (not ctype or "json" in ctype or ctype.startswith("text/") or "xml" in ctype
               or "javascript" in ctype or "x-www-form-urlencoded" in ctype)
    if not data:
        out["body"] = ""
    elif not textual:
        out["body"] = f"[binary content, {len(data):,} bytes, not shown]"
    else:
        text = data.decode(resp.charset_encoding or "utf-8", errors="replace")
        parsed = None
        if "json" in ctype or text[:1] in "[{":
            try:
                parsed = json.loads(text)
            except ValueError:
                parsed = None
        out["body"] = parsed if parsed is not None else text
    if truncated_wire:
        out["note"] = f"Response was longer than {max_read:,} bytes; only the start was read."
    return out


async def _send(client, method, url, headers, query, body_kwargs, max_read=MAX_READ):
    req = client.build_request(method, url, headers=headers, params=query or None, **body_kwargs)
    resp = await client.send(req, stream=True)
    try:
        chunks, size, cut = [], 0, False
        if method != "HEAD":
            async for chunk in resp.aiter_bytes():
                chunks.append(chunk)
                size += len(chunk)
                if size >= max_read:
                    cut = True
                    break
        return resp, b"".join(chunks)[:max_read], cut
    finally:
        await resp.aclose()


def _clip(text, out_max):
    if len(text) > out_max:
        text = (text[:out_max] + f"\n... [truncated: {len(text) - out_max:,} more characters. Narrow the request "
                "with query parameters, paging or a more specific path.]")
    return text


async def _search(args, spec):
    import api_map
    secrets = (spec or {}).get("secrets") or {}
    query = str(args.get("query") or "").strip()
    detail = str(args.get("detail") or "").strip()
    if not query and not detail:
        return "ERROR: pass query (words for the endpoint) or detail (\"METHOD path\" from a search row)."
    conn = str((spec or {}).get("key") or "")
    values = _secret_values(secrets)
    try:
        limit = max(1, min(SEARCH_MAX, int(args.get("limit") or SEARCH_LIMIT)))
    except (TypeError, ValueError):
        limit = SEARCH_LIMIT
    _read, out_max = _limits()
    # Off the event loop: a map of thousands of endpoints takes a while to search the first time.
    found = await asyncio.to_thread(_lookup, api_map, conn, query, detail, limit)
    if found is None:
        docs = str(secrets.get("docs_url") or "").strip()
        text = "No API map for this connection yet."
        if docs:
            text += (" Read the documentation at " + docs + " with a web fetch tool, or ask the owner to refresh "
                     "the map on the Connections page.")
        else:
            text += " Ask the owner to refresh the map on the Connections page, or to add a link to the API docs."
        return _scrub(text, values)
    kind, payload = found
    if kind == "detail":
        if not payload:
            return _scrub(f"ERROR: no endpoint '{detail[:120]}' in this API's map. Search with "
                          f"{_hub_name(spec, 'api_search')} first.", values)
        text = json.dumps({"endpoint": payload}, ensure_ascii=False)
    else:
        out = {"results": payload}
        if not payload:
            out["note"] = "No endpoint matched these words; try other words (path words in English often work)."
        text = json.dumps(out, ensure_ascii=False)
    # A map is scrubbed when it is imported; this also covers one written before that, or by hand.
    return _clip(_scrub(text, values), out_max)


def _lookup(api_map, conn, query, detail, limit):
    """None when the connection has no map, else ("detail", row or None) or ("rows", rows). Runs in a thread."""
    if not conn or not api_map.operation_count(conn):
        return None
    if detail:
        return "detail", api_map.detail_conn(conn, detail)
    return "rows", api_map.search_conn(conn, query, limit)


async def call(tool, arguments, spec):
    if tool == "api_search":
        return await _search(arguments or {}, spec)
    if tool != "api_request":
        return f"ERROR: tool '{tool}' is not part of the custom API connector"
    args = arguments or {}
    secrets = (spec or {}).get("secrets") or {}
    conn_id = (spec or {}).get("key")
    if not str(secrets.get("auth_style") or "").strip():
        inferred = await asyncio.to_thread(_applied_style, conn_id) if conn_id else ""
        if inferred:
            secrets = dict(secrets, auth_style=inferred)
    base, origin, err = _base(secrets)
    if err:
        return err
    auth_headers, auth_query, secret_values, err = _auth(secrets)
    if err:
        return err
    extra = _extra_headers(secrets)
    secret_values += [v for v in extra.values()]

    method = args.get("method", "GET")
    method = method.strip().upper() if isinstance(method, str) else ""
    method = method or "GET"
    if method not in METHODS:
        return _err("Phương thức không hỗ trợ: ", "Unsupported method: ") + str(args.get("method"))[:20]
    url, err = _target(base, origin, args.get("path"))
    if err:
        return err
    blocked = {k.lower() for k in list(auth_headers) + list(extra)}
    model_headers, err = _model_headers(args.get("headers"), blocked)
    if err:
        return err
    body_kwargs, err = _body_kwargs(method, args)
    if err:
        return err
    query = args.get("query") or {}
    if not isinstance(query, dict):
        return _err("query phải là object.", "query must be an object.")
    query = {str(k): ("" if v is None else v) for k, v in query.items()}
    query.update(auth_query)
    headers = {**model_headers, **extra, **auth_headers}
    max_read, out_max = _limits()
    asked_method, asked_url = method, url

    try:
        async with httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False, transport=_transport) as client:
            resp, data, cut = await _send(client, method, url, headers, query, body_kwargs, max_read)
            hops = 0
            while resp.is_redirect and hops < MAX_REDIRECTS:
                nxt = urljoin(str(resp.request.url), resp.headers.get("location") or "")
                if _origin(nxt) != origin:
                    break                 # another host: report it, never carry the key there
                hops += 1
                if resp.status_code == 303 or (resp.status_code in (301, 302) and method == "POST"):
                    method, body_kwargs = "GET", {}
                # the key rides again only on the same origin; the query already sits in the new URL or not at all
                resp, data, cut = await _send(client, method, nxt, headers, auth_query, body_kwargs, max_read)
    except httpx.TimeoutException:
        return _err("API không trả lời sau 60 giây.", "The API did not answer within 60 seconds.")
    except httpx.HTTPError as e:
        return _scrub(_err("Không gọi được API: ", "Could not reach the API: ") + f"{type(e).__name__}: {e}"[:300],
                      secret_values)

    if conn_id and 200 <= resp.status_code < 300:
        try:
            import api_map
            await asyncio.to_thread(api_map.mark_verified, str(conn_id), asked_method, _relative(asked_url, base))
        except Exception:
            pass                          # a map that cannot be updated never fails the call itself
    text = json.dumps(_render(resp, data, cut, max_read), ensure_ascii=False)
    return _clip(_scrub(text, secret_values), out_max)
