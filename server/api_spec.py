"""Read a machine-readable API description into API map operations (OpenAPI 3, Swagger 2, Postman 2.x).

The custom API connector (`http-api`, http_api_mcp.py) gives every engine one tool, `api_request`. Without a list of
endpoints the model guesses paths. This module turns the description an API already publishes into plain rows that
api_map.py stores per connection and `api_search` searches:

    {"method": "GET", "path": "/orders/{id}", "operation_id": "getOrder", "summary": "Get one order",
     "tags": ["orders"], "params": [{"name", "in", "required", "type", "description"}], "body": {...} or None,
     "source": "openapi", "verified": False}

Rules kept here (tests/python/test_api_map.py, section A):
- `path` is relative to the connection's base URL, never doubled ("/v1/v1/orders"), whatever the description's
  server says. A path outside the base path stays an absolute URL on the base host, which api_request accepts.
- A huge description keeps MAX_OPERATIONS rows and says it was truncated; a circular or very deep `$ref` is cut, never
  followed until Python's recursion limit. Only local refs ("#/...") are read: nothing is fetched from a ref.
- The auth hint is given only when exactly one supported scheme is declared; anything else gets a note and no style.
- `fetch_spec` sends the key and the extra headers only to the base URL's own origin, never to a separate docs host.
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from urllib.parse import parse_qsl, quote, quote_plus, unquote, urlencode, urljoin, urlsplit, urlunsplit

import httpx

import fastyaml
import http_api_mcp
import localefmt

MAX_SPEC_BYTES = 10_000_000      # a description larger than this is not downloaded
MAX_OPERATIONS = 5000            # rows kept per description
DESC_CHARS = 300                 # summaries and field descriptions are cut to this
BODY_DEPTH = 3                   # levels of a body schema kept below its root
REF_DEPTH = 12                   # $ref hops followed in one chain
BODY_NODES = 300                 # schema nodes kept per body, so one endpoint stays readable
MAX_ENUM = 20
MAX_TAGS = 5
PROBE_PATHS = ("/openapi.json", "/openapi.yaml", "/swagger.json", "/v3/api-docs", "/api-docs",
               "/swagger/v1/swagger.json")
FETCH_TIMEOUT = 30.0
FETCH_BUDGET_S = 90.0            # all probes together stop after this
MAX_REDIRECTS = 5

_HTTP_METHODS = ("get", "put", "post", "delete", "options", "head", "patch")
_PARAM_IN = ("query", "path", "header")
_SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")
_QUERY_NAME = re.compile(r"^[A-Za-z0-9_.\-\[\]]+$")
NOTE_SEVERAL = "several auth schemes declared"
NOTE_PACK = "needs a ready-made pack (token exchange)"
NOTE_UNSUPPORTED = "unsupported auth scheme"


class SpecError(ValueError):
    """The text or document is not an OpenAPI 3, Swagger 2 or Postman 2.x description."""


# ------------------------------------------------------------------ loading

def load_text(text: str) -> dict:
    """JSON first, then YAML. An HTML page or anything that is not an object raises SpecError."""
    s = str(text or "").lstrip("﻿").strip()
    if not s or s.startswith("<"):
        raise SpecError("not a JSON or YAML document")
    try:
        doc = json.loads(s)
    except (ValueError, RecursionError):
        try:
            doc = fastyaml.safe_load(s)
        except Exception as e:    # yaml.YAMLError, RecursionError on absurd nesting
            raise SpecError(f"neither JSON nor YAML ({type(e).__name__})") from None
    if not isinstance(doc, dict):
        raise SpecError("the document is not an object")
    return doc


def _kind(doc) -> str:
    if not isinstance(doc, dict):
        return ""
    if str(doc.get("openapi") or "").startswith("3"):
        return "openapi3"
    if str(doc.get("swagger") or "") == "2.0":
        return "swagger2"
    info = doc.get("info")
    if (isinstance(info, dict) and "postman" in str(info.get("schema") or "").lower()
            and isinstance(doc.get("item"), list)):
        return "postman"
    return ""


def _cut(text, n=DESC_CHARS) -> str:
    if isinstance(text, dict):            # Postman descriptions may be {"content": ...}
        text = text.get("content")
    if not isinstance(text, str):
        return ""
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 3].rstrip() + "..."


# ------------------------------------------------------------------ paths

def normalize_path(server_url: str, op_path: str, base_url: str) -> str:
    """The operation's path relative to the connection's base URL.

    The base URL's host always wins: the owner typed it, and a description often names production while the owner
    uses a sandbox. So only the server's PATH is used. When server path + operation path sits under the base path,
    the base path is stripped ("/v1" + "/orders" under ".../v1" is "/orders"); otherwise the result is an absolute
    URL on the base host. With no server declared, the path is taken as given under the base URL.
    """
    b = urlsplit(str(base_url or ""))
    base_path = b.path.rstrip("/")
    s = str(server_url or "").strip()
    if _SCHEME_RE.match(s):
        server_path = urlsplit(s).path
    else:
        server_path = s.split("?", 1)[0]
    declared = bool(s)
    op = "/" + str(op_path or "").strip().lstrip("/")
    joined = server_path.rstrip("/") + op
    if not joined.startswith("/"):
        joined = "/" + joined
    if not base_path:
        return joined
    if joined == base_path:
        return "/"
    if joined.startswith(base_path + "/"):
        return joined[len(base_path):]
    if not declared:
        return op
    return f"{b.scheme}://{b.netloc}{joined}"


def _host(url) -> str:
    try:
        return (urlsplit(url).hostname or "").lower() if _SCHEME_RE.match(url) else ""
    except ValueError:
        return ""


def _fill_vars(url: str, variables) -> str:
    if not isinstance(variables, dict):
        return url

    def one(m):
        v = variables.get(m.group(1))
        d = v.get("default") if isinstance(v, dict) else None
        return str(d) if isinstance(d, (str, int, float)) else m.group(0)
    return re.sub(r"\{([^{}/]+)\}", one, url)


def _pick_server(servers, base_url) -> str:
    """The declared server on the base URL's host, else the first one (only its path will be used)."""
    found = []
    for s in servers if isinstance(servers, list) else []:
        if isinstance(s, dict) and isinstance(s.get("url"), str):
            found.append(_fill_vars(s["url"].strip(), s.get("variables")))
    base_host = _host(str(base_url or ""))
    for url in found:
        if base_host and _host(url) == base_host:
            return url
    return found[0] if found else ""


# ------------------------------------------------------------------ $ref and schemas

class _Refs:
    def __init__(self, doc):
        self.doc = doc

    def get(self, ref):
        if not isinstance(ref, str) or not ref.startswith("#/"):
            return None
        node = self.doc
        for part in ref[2:].split("/"):
            part = unquote(part).replace("~1", "/").replace("~0", "~")
            if isinstance(node, dict) and part in node:
                node = node[part]
            elif isinstance(node, list) and part.isdigit() and int(part) < len(node):
                node = node[int(part)]
            else:
                return None
        return node


def _ref_name(ref) -> str:
    return str(ref).rsplit("/", 1)[-1][:80]


def _deref(refs, node, stack=()):
    """Follow a chain of $ref. A cycle, a missing target or a too long chain becomes {"$ref": "<name>"}."""
    hops = 0
    while isinstance(node, dict) and isinstance(node.get("$ref"), str):
        ref = node["$ref"]
        target = refs.get(ref) if ref not in stack and hops < REF_DEPTH else None
        if target is None:
            return {"$ref": _ref_name(ref)}, stack
        stack = stack + (ref,)
        node = target
        hops += 1
    return node, stack


class _Budget:
    def __init__(self, n=BODY_NODES):
        self.n = n


def _scalar_list(values):
    return [v for v in values if isinstance(v, (str, int, float, bool)) or v is None][:MAX_ENUM]


def _schema(refs, node, depth, budget, stack=()):
    """A compact copy of a JSON schema: type, format, description, enum, required, properties, items."""
    node, stack = _deref(refs, node, stack)
    if not isinstance(node, dict):
        return {}
    if set(node) == {"$ref"}:
        return dict(node)
    budget.n -= 1
    out = {}
    if isinstance(node.get("type"), (str, list)):
        out["type"] = node["type"] if isinstance(node["type"], str) else [str(t) for t in node["type"]][:5]
    if isinstance(node.get("format"), str):
        out["format"] = node["format"][:40]
    desc = _cut(node.get("description"))
    if desc:
        out["description"] = desc
    if isinstance(node.get("enum"), list):
        out["enum"] = _scalar_list(node["enum"])
    if depth >= BODY_DEPTH or budget.n <= 0:
        return out
    props, required = {}, []
    parts = [node]
    if isinstance(node.get("allOf"), list):
        for part in node["allOf"][:10]:
            resolved, _ = _deref(refs, part, stack)
            if isinstance(resolved, dict):
                parts.append(resolved)
    for part in parts:
        if isinstance(part.get("properties"), dict):
            for name, sub in part["properties"].items():
                if budget.n <= 0:
                    break
                if str(name) not in props:
                    props[str(name)[:100]] = _schema(refs, sub, depth + 1, budget, stack)
        if isinstance(part.get("required"), list):
            required += [str(r) for r in part["required"] if isinstance(r, str)]
        if "type" not in out and isinstance(part.get("type"), str):
            out["type"] = part["type"]
    if props:
        out["properties"] = props
    if required:
        out["required"] = list(dict.fromkeys(required))[:50]
    if "items" in node and budget.n > 0:
        out["items"] = _schema(refs, node["items"], depth + 1, budget, stack)
    for combo in ("oneOf", "anyOf"):
        if isinstance(node.get(combo), list) and budget.n > 0:
            out[combo] = [_schema(refs, x, depth + 1, budget, stack) for x in node[combo][:5]]
    return out


def _infer(value, depth, budget):
    """A schema guessed from an example value (Postman bodies)."""
    budget.n -= 1
    if isinstance(value, bool):
        return {"type": "boolean"}
    if isinstance(value, (int, float)):
        return {"type": "number"}
    if isinstance(value, str):
        return {"type": "string"}
    if isinstance(value, list):
        out = {"type": "array"}
        if value and depth < BODY_DEPTH and budget.n > 0:
            out["items"] = _infer(value[0], depth + 1, budget)
        return out
    if isinstance(value, dict):
        out = {"type": "object"}
        if depth < BODY_DEPTH:
            props = {}
            for k, v in value.items():
                if budget.n <= 0:
                    break
                props[str(k)[:100]] = _infer(v, depth + 1, budget)
            out["properties"] = props
        return out
    return {}


# ------------------------------------------------------------------ auth hint

def _style_for(scheme) -> dict:
    if not isinstance(scheme, dict):
        return {"style": "", "note": NOTE_UNSUPPORTED}
    t = str(scheme.get("type") or "").lower()
    if t == "apikey":
        name, where = str(scheme.get("name") or "").strip(), str(scheme.get("in") or "").lower()
        if where == "header" and http_api_mcp._HEADER_NAME.match(name):
            return {"style": name + ": {key}", "note": ""}
        if where == "query" and _QUERY_NAME.match(name):
            return {"style": "?" + name + "={key}", "note": ""}
        return {"style": "", "note": NOTE_UNSUPPORTED}
    if t == "http":
        sch = str(scheme.get("scheme") or "").lower()
        if sch == "bearer":
            return {"style": "Authorization: Bearer {key}", "note": ""}
        if sch == "basic":
            return {"style": "Authorization: Basic {key}", "note": ""}
        return {"style": "", "note": NOTE_UNSUPPORTED}
    if t == "basic":                      # Swagger 2
        return {"style": "Authorization: Basic {key}", "note": ""}
    if t in ("oauth2", "openidconnect"):
        return {"style": "", "note": NOTE_PACK}
    return {"style": "", "note": NOTE_UNSUPPORTED}


def _auth_from_schemes(refs, schemes) -> dict:
    items = []
    if isinstance(schemes, dict):
        for s in schemes.values():
            resolved, _ = _deref(refs, s)
            if isinstance(resolved, dict):
                items.append(resolved)
    if not items:
        return {"style": "", "note": ""}
    if len(items) > 1:
        return {"style": "", "note": NOTE_SEVERAL}
    return _style_for(items[0])


def _postman_auth(auth) -> dict:
    if not isinstance(auth, dict):
        return {"style": "", "note": ""}
    t = str(auth.get("type") or "").lower()
    if t in ("", "noauth"):
        return {"style": "", "note": ""}
    if t == "bearer":
        return {"style": "Authorization: Bearer {key}", "note": ""}
    if t == "basic":
        return {"style": "Authorization: Basic {key}", "note": ""}
    if t == "apikey":
        kv = {str(x.get("key")): x.get("value") for x in auth.get("apikey") or [] if isinstance(x, dict)}
        return _style_for({"type": "apiKey", "name": kv.get("key"), "in": kv.get("in") or "header"})
    if t in ("oauth2", "oauth1"):
        return {"style": "", "note": NOTE_PACK}
    return {"style": "", "note": NOTE_UNSUPPORTED}


def _auth_params(auth) -> set:
    """Params the server fills itself: the model must not be asked for them."""
    names = {("authorization", "header")}
    style = auth.get("style") or ""
    m = re.fullmatch(r"\?([^=]+)=\{key\}", style)
    if m:
        names.add((m.group(1).lower(), "query"))
    elif ":" in style:
        names.add((style.split(":", 1)[0].strip().lower(), "header"))
    return names


# ------------------------------------------------------------------ OpenAPI 3 and Swagger 2

def _params(refs, items, kind, skip) -> dict:
    out = {}
    for raw in items if isinstance(items, list) else []:
        p, _ = _deref(refs, raw)
        if not isinstance(p, dict):
            continue
        name, where = p.get("name"), str(p.get("in") or "").lower()
        if not isinstance(name, str) or where not in _PARAM_IN or (name.lower(), where) in skip:
            continue
        if kind == "swagger2":
            typ, enum = p.get("type"), p.get("enum")
        else:
            sch, _ = _deref(refs, p.get("schema"))
            sch = sch if isinstance(sch, dict) else {}
            typ, enum = sch.get("type"), sch.get("enum")
        desc = _cut(p.get("description"))
        if isinstance(enum, list) and enum:
            desc = _cut((desc + " " if desc else "") + "One of: " + ", ".join(str(v) for v in _scalar_list(enum)))
        out[(name, where)] = {"name": name[:100], "in": where, "required": bool(p.get("required")) or where == "path",
                              "type": typ if isinstance(typ, str) else "", "description": desc}
    return out


def _body_openapi3(refs, request_body):
    rb, stack = _deref(refs, request_body)
    if not isinstance(rb, dict):
        return None
    content = rb.get("content")
    if not isinstance(content, dict) or not content:
        return None
    ctype = next((c for c in content if "json" in str(c).lower()), next(iter(content)))
    media = content.get(ctype)
    schema = media.get("schema") if isinstance(media, dict) else None
    out = {"content_type": str(ctype)[:80], "schema": _schema(refs, schema, 0, _Budget(), stack)}
    if rb.get("required"):
        out["required"] = True
    return out


def _body_swagger2(refs, items):
    body, form = None, {}
    for raw in items if isinstance(items, list) else []:
        p, _ = _deref(refs, raw)
        if not isinstance(p, dict):
            continue
        where = str(p.get("in") or "").lower()
        if where == "body":
            body = {"content_type": "application/json", "schema": _schema(refs, p.get("schema"), 0, _Budget())}
        elif where == "formdata" and isinstance(p.get("name"), str):
            form[p["name"][:100]] = {"type": p.get("type") if isinstance(p.get("type"), str) else "",
                                     "description": _cut(p.get("description")), "required": bool(p.get("required"))}
    if body:
        return body
    if form:
        multipart = any(f["type"] == "file" for f in form.values())
        return {"content_type": "multipart/form-data" if multipart else "application/x-www-form-urlencoded",
                "schema": {"type": "object", "properties": form}}
    return None


def _openapi_ops(doc, base_url, kind, skip):
    refs = _Refs(doc)
    if kind == "swagger2":
        host = str(doc.get("host") or "").strip()
        base_path = str(doc.get("basePath") or "")
        schemes = doc.get("schemes") if isinstance(doc.get("schemes"), list) and doc.get("schemes") else ["https"]
        server = f"{schemes[0]}://{host}{base_path}" if host else base_path
    else:
        server = _pick_server(doc.get("servers"), base_url)
    paths = doc.get("paths")
    if not isinstance(paths, dict):
        return
    for raw_path, item in paths.items():
        item, _ = _deref(refs, item)
        if not isinstance(item, dict) or not isinstance(raw_path, str):
            continue
        path_server = server
        if kind == "openapi3" and isinstance(item.get("servers"), list) and item["servers"]:
            path_server = _pick_server(item["servers"], base_url)
        shared = _params(refs, item.get("parameters"), kind, skip)
        for method in _HTTP_METHODS:
            op = item.get(method)
            if not isinstance(op, dict):
                continue
            params = dict(shared)
            params.update(_params(refs, op.get("parameters"), kind, skip))
            if kind == "swagger2":
                lists = [x for x in (item.get("parameters"), op.get("parameters")) if isinstance(x, list)]
                body = _body_swagger2(refs, [p for lst in lists for p in lst])     # the operation's own wins
            else:
                body = _body_openapi3(refs, op.get("requestBody"))
            summary = _cut(op.get("summary")) or _cut(str(op.get("description") or "").strip().split("\n", 1)[0])
            yield {"method": method.upper(), "path": normalize_path(path_server, raw_path, base_url),
                   "operation_id": str(op.get("operationId") or "")[:120], "summary": summary,
                   "tags": [str(t)[:60] for t in op.get("tags") or [] if isinstance(t, (str, int))][:MAX_TAGS],
                   "params": list(params.values()), "body": body, "source": "openapi", "verified": False}


# ------------------------------------------------------------------ Postman

def _pm_segment(seg) -> str:
    if isinstance(seg, dict):
        seg = seg.get("value")
    seg = str(seg or "")
    if seg.startswith(":") and len(seg) > 1:
        return "{" + seg[1:] + "}"
    return re.sub(r"\{\{([^{}]+)\}\}", r"{\1}", seg)


def _pm_url(url):
    """(server_url, path, query_names) of a Postman url, which is a string or an object."""
    if isinstance(url, dict) and isinstance(url.get("path"), (list, str)):
        path = url["path"]
        segs = path if isinstance(path, list) else path.split("/")
        host = url.get("host")
        host = ".".join(str(h) for h in host) if isinstance(host, list) else str(host or "")
        server = "" if (not host or "{{" in host) else f'{url.get("protocol") or "https"}://{host}'
        query = [q.get("key") for q in url.get("query") or [] if isinstance(q, dict) and not q.get("disabled")]
        return server, "/" + "/".join(_pm_segment(s) for s in segs if _pm_segment(s)), query
    raw = url.get("raw") if isinstance(url, dict) else url
    raw = str(raw or "").strip().split("#", 1)[0]
    raw, _, qs = raw.partition("?")
    query = [kv.split("=", 1)[0] for kv in qs.split("&") if kv]
    server = ""
    if raw.startswith("{{"):
        end = raw.find("}}")
        raw = raw[end + 2:] if end >= 0 else ""
    elif _SCHEME_RE.match(raw):
        p = urlsplit(raw)
        server, raw = f"{p.scheme}://{p.netloc}", p.path
    elif raw and not raw.startswith("/"):
        host, _, rest = raw.partition("/")
        server, raw = "https://" + host, rest
    segs = [_pm_segment(s) for s in raw.split("/")]
    return server, "/" + "/".join(s for s in segs if s), query


def _pm_body(body):
    if not isinstance(body, dict):
        return None
    mode = str(body.get("mode") or "")
    if mode == "raw" and isinstance(body.get("raw"), str) and body["raw"].strip():
        text = re.sub(r"\{\{[^{}]+\}\}", "0", body["raw"])
        try:
            value = json.loads(text)
        except (ValueError, RecursionError):
            return {"content_type": "text/plain", "example": _cut(body["raw"])}
        return {"content_type": "application/json", "schema": _infer(value, 0, _Budget())}
    if mode in ("urlencoded", "formdata") and isinstance(body.get(mode), list):
        props = {str(f.get("key"))[:100]: {"type": "file" if f.get("type") == "file" else "string",
                                           "description": _cut(f.get("description"))}
                 for f in body[mode] if isinstance(f, dict) and f.get("key") and not f.get("disabled")}
        ctype = "multipart/form-data" if mode == "formdata" else "application/x-www-form-urlencoded"
        return {"content_type": ctype, "schema": {"type": "object", "properties": props}}
    return None


def _pm_items(items, folder, depth):
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict):
            continue
        if isinstance(it.get("item"), list):
            if depth < 30:
                yield from _pm_items(it["item"], str(it.get("name") or folder)[:60], depth + 1)
            continue
        if "request" in it:
            yield it, folder


def _postman_ops(doc, base_url, skip):
    for it, folder in _pm_items(doc.get("item"), "", 0):
        req = it["request"]
        req = {"url": req, "method": "GET"} if isinstance(req, str) else req
        if not isinstance(req, dict):
            continue
        method = str(req.get("method") or "GET").upper()
        if method.lower() not in _HTTP_METHODS:
            continue
        server, path, query = _pm_url(req.get("url"))
        params = {}
        for name in re.findall(r"\{([^{}/]+)\}", path):
            params[(name, "path")] = {"name": name[:100], "in": "path", "required": True, "type": "", "description": ""}
        for name in query:
            if name and (str(name).lower(), "query") not in skip:
                params[(str(name), "query")] = {"name": str(name)[:100], "in": "query", "required": False, "type": "",
                                                "description": ""}
        for h in req.get("header") or []:
            if (isinstance(h, dict) and isinstance(h.get("key"), str) and not h.get("disabled")
                    and (h["key"].lower(), "header") not in skip and h["key"].lower() != "content-type"):
                params[(h["key"], "header")] = {"name": h["key"][:100], "in": "header", "required": False, "type": "",
                                                "description": _cut(h.get("description"))}
        yield {"method": method, "path": normalize_path(server, path, base_url), "operation_id": "",
               "summary": _cut(it.get("name")) or _cut(req.get("description")),
               "tags": [folder] if folder else [], "params": list(params.values()), "body": _pm_body(req.get("body")),
               "source": "openapi", "verified": False}


# ------------------------------------------------------------------ entry points

def parse_document(doc: dict, base_url: str) -> dict:
    """{"kind", "title", "operations", "truncated", "auth": {"style", "note"}}; SpecError for anything else."""
    kind = _kind(doc)
    if not kind:
        raise SpecError("not an OpenAPI 3, Swagger 2 or Postman 2 document")
    info = doc.get("info") if isinstance(doc.get("info"), dict) else {}
    refs = _Refs(doc)
    if kind == "postman":
        auth = _postman_auth(doc.get("auth"))
        gen = _postman_ops(doc, base_url, _auth_params(auth))
    else:
        comps = doc.get("components") if isinstance(doc.get("components"), dict) else {}
        schemes = comps.get("securitySchemes") if kind == "openapi3" else doc.get("securityDefinitions")
        auth = _auth_from_schemes(refs, schemes)
        gen = _openapi_ops(doc, base_url, kind, _auth_params(auth))
    ops, keys, truncated = [], set(), False
    for op in gen:
        key = op["method"] + " " + op["path"]
        if key in keys:
            continue
        if len(ops) >= MAX_OPERATIONS:
            truncated = True
            break
        keys.add(key)
        ops.append(op)
    title = info.get("title") or info.get("name") or ""
    return {"kind": kind, "title": _cut(title, 200), "operations": ops, "truncated": truncated, "auth": auth}


def _candidates(secrets, base):
    docs = str(secrets.get("docs_url") or "").strip()
    out = []
    try:
        if urlsplit(docs).scheme in ("http", "https") and urlsplit(docs).hostname:
            out.append(docs)
    except ValueError:
        docs = ""
    b = urlsplit(base)
    out += [urljoin(base, p.lstrip("/")) for p in PROBE_PATHS]
    if b.path.strip("/"):
        out += [f"{b.scheme}://{b.netloc}{p}" for p in PROBE_PATHS]
    return list(dict.fromkeys(out)), (docs if out and out[0] == docs else "")


def _secret_in(text, secret_values) -> bool:
    """Does this text hold a secret, raw or URL-encoded?"""
    text = str(text or "")
    for v in secret_values:
        if v and len(v) >= 4 and any(x in text for x in {v, quote(v, safe=""), quote_plus(v)}):
            return True
    return False


def _away_from_home(url, auth_query):
    """A redirect target on another host, with the key's query parameters taken off: a server that redirects with
    `$request_uri` copies the query string, the key included."""
    if not auth_query:
        return url
    parts = urlsplit(url)
    names = {str(k) for k in auth_query}
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k not in names]
    return urlunsplit(parts._replace(query=urlencode(query)))


async def _get(client, url, origin, auth_headers, auth_query, extra, secret_values=()):
    """(text, reason). The key and extra headers ride only on the base origin, re-checked on every redirect hop, and
    a hop to another host never carries a secret in its URL."""
    for _hop in range(MAX_REDIRECTS + 1):
        headers = {"Accept": "application/json, application/yaml, text/yaml;q=0.9, */*;q=0.5"}
        params = None
        if http_api_mcp._origin(url) == origin:
            headers.update(extra)
            headers.update(auth_headers)
            params = auth_query or None
        req = client.build_request("GET", url, headers=headers, params=params)
        resp = await client.send(req, stream=True)
        try:
            if resp.is_redirect and resp.headers.get("location"):
                url = urljoin(url, resp.headers["location"])
                if http_api_mcp._origin(url) != origin:
                    url = _away_from_home(url, auth_query)
                    if _secret_in(url, secret_values):
                        return None, "redirect"
                continue
            if not 200 <= resp.status_code < 300:
                return None, f"HTTP {resp.status_code}"
            chunks, size = [], 0
            async for chunk in resp.aiter_bytes():
                size += len(chunk)
                if size > MAX_SPEC_BYTES:
                    return None, "too_big"
                chunks.append(chunk)
            raw = b"".join(chunks)
            try:
                return raw.decode(resp.charset_encoding or "utf-8", errors="replace"), ""
            except LookupError:                   # a charset Python does not know ("utf8mb4"): read it as UTF-8
                return raw.decode("utf-8", errors="replace"), ""
        finally:
            await resp.aclose()
    return None, "redirects"


def _docs_reason(reason) -> str:
    if reason == "web_page":
        return localefmt.chu("Link tài liệu là một trang web, không phải file OpenAPI, Swagger hay Postman.",
                             "The docs link is a web page, not an OpenAPI, Swagger or Postman file.")
    if reason == "too_big":
        return localefmt.chu("File ở link tài liệu lớn hơn 10 MB.", "The file at the docs link is larger than 10 MB.")
    return localefmt.chu("Không tải được link tài liệu ({why}).", "Could not download the docs link ({why}).",
                         why=reason)


async def fetch_spec(secrets: dict) -> tuple:
    """(doc, source_url, error): the docs link first, then the usual paths under the base URL, then at its root."""
    secrets = secrets or {}
    base, origin, err = http_api_mcp._base(secrets)
    if err:
        return None, "", err
    auth_headers, auth_query, secret_values, auth_err = http_api_mcp._auth(secrets)
    if auth_err:
        auth_headers, auth_query, secret_values = {}, {}, []
    extra = http_api_mcp._extra_headers(secrets)
    secret_values = list(secret_values) + list(extra.values())
    candidates, docs = _candidates(secrets, base)
    deadline = time.monotonic() + FETCH_BUDGET_S
    docs_reason = ""
    async with httpx.AsyncClient(timeout=FETCH_TIMEOUT, follow_redirects=False,
                                 transport=http_api_mcp._transport) as client:
        for url in candidates:
            if time.monotonic() > deadline:
                break
            is_docs = bool(docs) and url == docs
            try:
                text, reason = await _get(client, url, origin, auth_headers, auth_query, extra, secret_values)
            except Exception as e:  # noqa: BLE001 - a stranger's server: a bad Location or reply skips this candidate
                text, reason = None, type(e).__name__
            if text is None:
                if is_docs:
                    docs_reason = reason
                continue
            try:
                doc = await asyncio.to_thread(load_text, text)
            except SpecError:
                if is_docs:
                    docs_reason = "web_page"
                continue
            if _kind(doc):
                return doc, http_api_mcp._scrub(url, secret_values), ""
            if is_docs:
                docs_reason = "web_page"
    msg = localefmt.chu("Không tìm thấy file mô tả API (OpenAPI, Swagger hoặc Postman) ở link tài liệu hay các đường "
                        "dẫn quen thuộc. Có file đó thì dán link vào ô tài liệu của kết nối.",
                        "No OpenAPI, Swagger or Postman description was found at the docs link or the usual paths. "
                        "If you have one, paste its link into the connection's docs field.")
    if docs_reason:
        msg = _docs_reason(docs_reason) + " " + msg
    return None, "", http_api_mcp._scrub(msg, secret_values)
