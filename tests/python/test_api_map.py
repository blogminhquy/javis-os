"""API map for a custom API connection: read an OpenAPI, Swagger or Postman file into a searchable endpoint list.

    python tests/run.py api_map     (no network: httpx.MockTransport)

A REST API with a key but no MCP server is connected through the `http-api` card. With only `api_request`, the model
has to guess endpoints. The map lists every endpoint the API describes, so the model can search it and call the right
one, and the server can suggest how the key travels.

What must hold:
- every kind of description (OpenAPI 3, Swagger 2, Postman 2.1) becomes the same operation rows;
- paths come out relative to the connection's base URL, never doubled, whatever the description's server says;
- a huge or circular description finishes, bounded, and something that is not a description is refused;
- the key only goes to the base URL's own host, never to a separate docs host.
"""
from _paths import ROOT, SERVER  # noqa: F401
import os
import tempfile

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-api-map-")

import asyncio  # noqa: E402
import json  # noqa: E402

import httpx  # noqa: E402

import api_spec  # noqa: E402
import http_api_mcp  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
    if not cond:
        fails.append(name)


KEY = "sk-live-map-7a6b5c4d3e2f1"
BASE = "https://api.shop.example/v1"

OPENAPI3 = {
    "openapi": "3.0.3",
    "info": {"title": "Shop API"},
    "servers": [{"url": "https://api.shop.example/v1"}],
    "paths": {
        "/orders": {
            "get": {"operationId": "listOrders", "summary": "List orders", "tags": ["orders"],
                    "parameters": [{"name": "status", "in": "query", "description": "order status filter",
                                    "schema": {"type": "string", "enum": ["new", "paid"]}}]},
            "post": {"operationId": "createOrder", "summary": "Create an order", "tags": ["orders"],
                     "requestBody": {"required": True, "content": {"application/json": {
                         "schema": {"$ref": "#/components/schemas/Order"}}}}},
        },
        "/orders/{id}": {
            "parameters": [{"name": "id", "in": "path", "required": True, "schema": {"type": "integer"}}],
            "get": {"operationId": "getOrder", "summary": "Get one order", "tags": ["orders"]},
            "delete": {"operationId": "deleteOrder", "summary": "Delete an order", "tags": ["orders"]},
        },
    },
    "components": {
        "schemas": {"Order": {"type": "object", "required": ["customer"], "properties": {
            "customer": {"type": "string"}, "parent": {"$ref": "#/components/schemas/Order"}}}},
        "securitySchemes": {"key": {"type": "apiKey", "in": "header", "name": "X-API-Key"}},
    },
}

SWAGGER2 = {
    "swagger": "2.0", "info": {"title": "Old shop"}, "host": "api.shop.example", "basePath": "/v1",
    "schemes": ["https"],
    "paths": {"/orders": {"get": {"operationId": "listOrders", "summary": "List orders",
                                  "parameters": [{"name": "page", "in": "query", "type": "integer"}]}}},
    "securityDefinitions": {"basic": {"type": "basic"}},
}

POSTMAN = {
    "info": {"name": "Shop", "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"},
    "item": [{"name": "Orders", "item": [{"name": "Get order", "request": {
        "method": "GET",
        "url": {"raw": "{{baseUrl}}/orders/:id?page=1", "host": ["{{baseUrl}}"], "path": ["orders", ":id"],
                "query": [{"key": "page", "value": "1"}]}}}]}],
}

# ============================================================
# A. Parsing a description into operations
# ============================================================
p = api_spec.parse_document(OPENAPI3, BASE)
ops = {f'{o["method"]} {o["path"]}' for o in p["operations"]}
check("openapi3: every method and path",
      ops == {"GET /orders", "POST /orders", "GET /orders/{id}", "DELETE /orders/{id}"}, ops)
check("openapi3: kind and title", p["kind"] == "openapi3" and p["title"] == "Shop API", (p["kind"], p["title"]))
check("openapi3: query param kept",
      any(x["name"] == "status" and x["in"] == "query" for o in p["operations"] for x in o["params"]))
check("openapi3: a path-level param reaches every operation of the path",
      all(any(x["name"] == "id" and x["required"] for x in o["params"])
          for o in p["operations"] if o["path"] == "/orders/{id}"))
post = next(o for o in p["operations"] if o["method"] == "POST")
check("openapi3: circular $ref does not raise and body is bounded", isinstance(post["body"], dict), post["body"])
check("openapi3: the body lists the referenced fields", "customer" in json.dumps(post["body"]), post["body"])
check("openapi3: every operation is from openapi and not verified yet",
      all(o["source"] == "openapi" and o["verified"] is False for o in p["operations"]))
check("openapi3: apiKey header becomes the auth style", p["auth"]["style"] == "X-API-Key: {key}", p["auth"])
s = api_spec.parse_document(SWAGGER2, BASE)
check("swagger2: basePath joined and made relative to base", [o["path"] for o in s["operations"]] == ["/orders"],
      s["operations"])
check("swagger2: basic auth style", s["auth"]["style"] == "Authorization: Basic {key}", s["auth"])
check("swagger2: kind", s["kind"] == "swagger2")
m = api_spec.parse_document(POSTMAN, BASE)
check("postman: :id becomes {id} and {{baseUrl}} is dropped", [o["path"] for o in m["operations"]] == ["/orders/{id}"],
      m["operations"])
check("postman: kind", m["kind"] == "postman")
check("postman: the folder name is a tag and the request name the summary",
      m["operations"][0]["tags"] == ["Orders"] and m["operations"][0]["summary"] == "Get order", m["operations"])
check("postman: query and path params", {(x["name"], x["in"]) for x in m["operations"][0]["params"]}
      == {("page", "query"), ("id", "path")}, m["operations"][0]["params"])
check("postman: source is openapi like the other kinds", m["operations"][0]["source"] == "openapi")

two = dict(OPENAPI3, components={"securitySchemes": {"a": {"type": "apiKey", "in": "header", "name": "X-A"},
                                                     "b": {"type": "http", "scheme": "bearer"}}})
pt = api_spec.parse_document(two, BASE)
check("two schemes: nothing inferred, a reason given", pt["auth"]["style"] == "" and pt["auth"]["note"], pt["auth"])
check("a $ref that points nowhere does not raise", isinstance(next(o for o in pt["operations"]
                                                                   if o["method"] == "POST")["body"], dict))
cc = dict(OPENAPI3, components={"securitySchemes": {"o": {"type": "oauth2", "flows": {
    "clientCredentials": {"tokenUrl": "https://id.x/token"}}}}})
pc = api_spec.parse_document(cc, BASE)
check("oauth2 client credentials: not inferred, note says a ready-made pack is needed",
      pc["auth"]["style"] == "" and "pack" in pc["auth"]["note"].lower(), pc["auth"])
bearer = dict(OPENAPI3, components={"securitySchemes": {"b": {"type": "http", "scheme": "bearer"}}})
check("http bearer style", api_spec.parse_document(bearer, BASE)["auth"]["style"] == "Authorization: Bearer {key}")
query = dict(OPENAPI3, components={"securitySchemes": {"q": {"type": "apiKey", "in": "query", "name": "token"}}})
check("apiKey in the query", api_spec.parse_document(query, BASE)["auth"]["style"] == "?token={key}")
none = dict(OPENAPI3, components={})
check("no scheme: no style, no note", api_spec.parse_document(none, BASE)["auth"] == {"style": "", "note": ""})

check("relative server url", api_spec.normalize_path("/v1", "/orders", BASE) == "/orders")
check("server with variables", api_spec.normalize_path("https://{region}.shop.example/v1", "/orders", BASE)
      == "/orders")
check("no double prefix", api_spec.normalize_path("https://api.shop.example", "/v1/orders", BASE) == "/orders")
check("outside the base path stays usable as an absolute same-host URL",
      api_spec.normalize_path("https://api.shop.example/v2", "/x", BASE) == "https://api.shop.example/v2/x")
check("no server declared: the path is taken under the base URL",
      api_spec.normalize_path("", "/orders", BASE) == "/orders")
check("a sandbox server on another host keeps only its path",
      api_spec.normalize_path("https://sandbox.shop.example/v1", "/orders", BASE) == "/orders")
check("a base path is matched by whole segments", api_spec.normalize_path("https://api.shop.example/v10", "/x", BASE)
      == "https://api.shop.example/v10/x")
rel = dict(OPENAPI3, servers=[{"url": "/v1"}])
check("a relative servers[0] gives the same paths",
      {o["path"] for o in api_spec.parse_document(rel, BASE)["operations"]} == {"/orders", "/orders/{id}"})
var = dict(OPENAPI3, servers=[{"url": "https://{region}.shop.example/{version}",
                               "variables": {"region": {"default": "eu"}, "version": {"default": "v1"}}}])
check("server variables: the host follows the base URL, a path variable takes its default",
      {o["path"] for o in api_spec.parse_document(var, BASE)["operations"]} == {"/orders", "/orders/{id}"})
multi = dict(OPENAPI3, servers=[{"url": "https://other.example/v9"}, {"url": "https://api.shop.example/v1"}])
check("of several servers, the one on the base host is used",
      {o["path"] for o in api_spec.parse_document(multi, BASE)["operations"]} == {"/orders", "/orders/{id}"})

big = {"openapi": "3.0.0", "info": {"title": "big"}, "paths": {f"/r{i}": {"get": {}} for i in range(6000)}}
pb = api_spec.parse_document(big, BASE)
check("huge spec capped at MAX_OPERATIONS and marked truncated", len(pb["operations"]) == 5000 and pb["truncated"])
deep = {"type": "object", "properties": {}}
node = deep
for i in range(400):
    child = {"type": "object", "properties": {}}
    node["properties"][f"f{i}"] = child
    node = child
nested = {"openapi": "3.0.0", "info": {"title": "deep"}, "paths": {"/d": {"post": {"requestBody": {"content": {
    "application/json": {"schema": deep}}}}}}}
pd = api_spec.parse_document(nested, BASE)
check("a very deep body schema is cut at BODY_DEPTH", len(json.dumps(pd["operations"][0]["body"])) < 2000,
      len(json.dumps(pd["operations"][0]["body"])))
for bad in ([1, 2], {"hello": "world"}):
    try:
        api_spec.parse_document(bad if isinstance(bad, dict) else {"x": bad}, BASE)
        ok = False
    except api_spec.SpecError:
        ok = True
    check(f"not a spec raises SpecError: {str(bad)[:20]}", ok)
check("yaml text loads", api_spec.load_text("openapi: 3.0.0\ninfo: {title: t}\npaths: {}\n")["openapi"] == "3.0.0")
try:
    api_spec.load_text("<!doctype html><html><body>Docs</body></html>")
    ok = False
except api_spec.SpecError:
    ok = True
check("an HTML page is not loaded as a spec", ok)

# ---- fetching the description ----
seen = []


def sent(r):
    """Every header value and the URL of a request (httpx masks Authorization in str(headers))."""
    return " ".join(r.headers.values()) + " " + str(r.url)


HTML = "<!doctype html><html><head><title>API docs</title></head><body>Read me</body></html>"


def handler(request: httpx.Request):
    seen.append(request)
    host, path = request.url.host, request.url.path
    if host == "docs.shop.example" and path == "/openapi.json":
        return httpx.Response(200, json=OPENAPI3)
    if host == "api.shop.example" and path == "/v1/swagger.json":
        return httpx.Response(200, json=SWAGGER2)
    if host == "html.example":
        return httpx.Response(200, text=HTML, headers={"content-type": "text/html"})
    return httpx.Response(404, json={"error": "not found"})


http_api_mcp._transport = httpx.MockTransport(handler)


import oauth_mcp  # noqa: E402


async def fake_resolve(host):
    """No DNS in tests: names under intranet. are private, every other test name is public."""
    return {"10.0.0.5"} if host.startswith("intranet.") else {"93.184.216.34"}


oauth_mcp._resolve = fake_resolve

doc, url, err = asyncio.run(api_spec.fetch_spec({"base_url": BASE, "api_key": KEY,
                                                 "docs_url": "https://docs.shop.example/openapi.json"}))
check("docs_url spec is fetched", doc and url.endswith("/openapi.json") and not err, err)
check("no key sent to the docs host", any(r.url.host == "docs.shop.example" for r in seen)
      and all(KEY not in sent(r) for r in seen if r.url.host == "docs.shop.example"))
seen.clear()
doc, url, err = asyncio.run(api_spec.fetch_spec({"base_url": BASE, "api_key": KEY}))
check("probe finds a spec on the API host", doc and url == "https://api.shop.example/v1/swagger.json", url)
check("probe on the API host carries the key", any(r.url.host == "api.shop.example" and KEY in sent(r)
                                                   for r in seen))
seen.clear()
doc, url, err = asyncio.run(api_spec.fetch_spec({"base_url": "https://html.example/v1", "api_key": KEY,
                                                 "docs_url": "https://html.example/docs"}))
check("an HTML docs page is not a spec and nothing else is found", doc is None and err, err)
check("the error never carries the key", KEY not in (err or ""))
doc, url, err = asyncio.run(api_spec.fetch_spec({"base_url": "ftp://nope", "api_key": KEY}))
check("a bad base URL is reported, not raised", doc is None and err, err)

# ============================================================
# B. Storing, searching and importing a map per connection
# ============================================================
import threading  # noqa: E402

import api_map  # noqa: E402
import mcp_store  # noqa: E402
import purge  # noqa: E402

m = api_map.merge(None, p["operations"], "openapi")
check("a merged map has the file shape", m["version"] == 1 and isinstance(m["operations"], list)
      and {"title", "kind", "sources", "truncated", "auth", "updated_at"} <= set(m), sorted(m))
learned = [dict(o, source="learned") for o in [
    {"method": "GET", "path": "/orders", "summary": "learned list", "params": [], "tags": []},
    {"method": "GET", "path": "/stock", "summary": "stock levels", "params": [], "tags": []}]]
m2 = api_map.merge(m, learned, "learned")
check("learned never overrides openapi", next(o for o in m2["operations"]
                                             if o["path"] == "/orders" and o["method"] == "GET")["source"] == "openapi")
check("learned adds what is missing", any(o["path"] == "/stock" for o in m2["operations"]))
check("merge does not change its input", len(m["operations"]) == 4)
m3 = api_map.merge(m2, [p["operations"][0]], "openapi")
check("an openapi refresh replaces old openapi operations only",
      {o["source"] for o in m3["operations"]} == {"openapi", "learned"}
      and len([o for o in m3["operations"] if o["source"] == "openapi"]) == 1, m3["operations"])
rows = api_map.search(m, "delete order", 5)
check("search ranks the matching operation first", rows and rows[0]["op"] == "DELETE /orders/{id}", rows)
check("search rows are compact", set(rows[0]) == {"op", "summary", "required", "source", "verified"}, rows[0])
check("search rows name the required params", api_map.search(m, "get one order", 1)[0]["required"] == ["id"],
      api_map.search(m, "get one order", 1))
vn = api_map.merge(None, [{"method": "GET", "path": "/ton-kho", "summary": "Xem tồn kho", "params": [], "tags": []}],
                   "openapi")
check("search finds Vietnamese text", api_map.search(vn, "tồn kho")[0]["op"] == "GET /ton-kho")
check("search ignores diacritics", api_map.search(vn, "ton kho")[0]["op"] == "GET /ton-kho")
check("search with no match is empty", api_map.search(m, "zzzqqq") == [])
check("search on no map is empty", api_map.search(None, "orders") == [])
check("detail returns full params", api_map.detail(m, "GET /orders")["params"][0]["name"] == "status")
check("detail of a concrete path finds its template", api_map.detail(m, "get /orders/12")["path"] == "/orders/{id}")
check("match a template", api_map.match(m, "GET", "/orders/7")["path"] == "/orders/{id}")
check("match strips the query", api_map.match(m, "get", "/orders?status=new")["path"] == "/orders")
check("match ignores a trailing slash", api_map.match(m, "GET", "/orders/")["path"] == "/orders")
check("no match is None", api_map.match(m, "PUT", "/orders/7") is None)
check("a variable never spans two segments", api_map.match(m, "GET", "/orders/7/items") is None)
api_map.save("c1", m)
check("saved map reloads", api_map.load("c1")["operations"] == m["operations"])
check("mark_verified flips once", api_map.mark_verified("c1", "GET", "/orders/9")
      and not api_map.mark_verified("c1", "GET", "/orders/9"))
check("the flip is on disk", api_map.match(api_map.load("c1"), "GET", "/orders/9")["verified"])
check("an openapi refresh keeps what was verified",
      api_map.match(api_map.merge(api_map.load("c1"), p["operations"], "openapi"), "GET", "/orders/1")["verified"])
check("mark_verified on an unknown endpoint changes nothing", not api_map.mark_verified("c1", "GET", "/nope"))
check("bad connection id refused", not api_map.delete("../x") and api_map.load("../etc") is None
      and not api_map.mark_verified("../x", "GET", "/orders"))
check("delete removes the file", api_map.delete("c1") and api_map.load("c1") is None)
check("deleting twice is harmless", not api_map.delete("c1"))

huge = api_map.merge(None, [dict(o, path=f"/r{i}", body={"content_type": "application/json",
                                                       "schema": {"description": "x" * 3000}})
                            for i, o in enumerate([p["operations"][0]] * 3000)], "openapi")
api_map.save("big", huge)
on_disk = (api_map.MAP_DIR / "big.json").stat().st_size
small = api_map.load("big")
check("a map over MAX_MAP_BYTES is shrunk on save and marked truncated",
      on_disk <= api_map.MAX_MAP_BYTES and small["truncated"] and len(small["operations"]) == 3000,
      (on_disk, small["truncated"], len(small["operations"])))
api_map.MAX_MAP_BYTES, saved_cap = 200_000, api_map.MAX_MAP_BYTES
api_map.save("big", huge)
small = api_map.load("big")
check("bodies go first, then operations from the end",
      (api_map.MAP_DIR / "big.json").stat().st_size <= 200_000 and 0 < len(small["operations"]) < 3000
      and small["operations"][0]["path"] == "/r0", len(small["operations"]))
api_map.MAX_MAP_BYTES = saved_cap
api_map.delete("big")

# ---- importing for a connection ----
SECRETS = {"c2": {"base_url": BASE, "api_key": KEY, "docs_url": "https://docs.shop.example/openapi.json"},
           "c3": {"base_url": "https://html.example/v1", "api_key": KEY, "docs_url": "https://html.example/docs"},
           "c4": {"base_url": BASE, "api_key": KEY, "auth_style": "Authorization: Token {key}",
                  "docs_url": "https://docs.shop.example/openapi.json"}}
mcp_store.connection_secrets = lambda cid: dict(SECRETS.get(cid) or {})
mcp_store.get_connection = lambda cid: ({"id": cid, "connector_id": "http-api", "label": cid}
                                        if cid in SECRETS else None)

r = asyncio.run(api_map.import_for_connection("c2", new=True))
check("import saves a map and reports counts", r["ok"] and r["operations"] == 4 and r["kind"] == "openapi3", r)
check("status carries every key", {"exists", "operations", "by_source", "verified", "kind", "source_url", "truncated",
                                   "auth_style", "auth_applied", "auth_note", "host", "updated_at"} <= set(r), sorted(r))
check("status names the host the key goes to", r["host"] == "api.shop.example", r.get("host"))
check("new connection applies the inferred style", api_map.applied_auth_style("c2") == "X-API-Key: {key}")
check("no secret in the stored map", KEY not in (api_map.MAP_DIR / "c2.json").read_text(encoding="utf-8"))
r = asyncio.run(api_map.import_for_connection("c2", new=False))
check("a refresh with the same style keeps it applied", r["ok"] and api_map.status("c2")["auth_applied"], r)
m_c2 = api_map.load("c2")
m_c2["auth"]["apply"] = False
api_map.save("c2", m_c2)
r = asyncio.run(api_map.import_for_connection("c2", new=False))
check("refresh of an existing connection keeps it as a hint only",
      api_map.status("c2")["auth_style"] == "X-API-Key: {key}" and not api_map.status("c2")["auth_applied"]
      and api_map.applied_auth_style("c2") == "")
r = asyncio.run(api_map.import_for_connection("c4", new=True))
check("the owner's own key format is never overridden, even on a new connection",
      r["ok"] and not r["auth_applied"] and api_map.applied_auth_style("c4") == "", r)
r = asyncio.run(api_map.import_for_connection("c3", new=False))
check("HTML docs: no spec found, no map written, no crash", not r["ok"] and r["error"] and api_map.load("c3") is None, r)
check("the import error never carries the key", KEY not in json.dumps(r))
r = asyncio.run(api_map.import_for_connection("../c2", new=True))
check("a bad connection id is refused before any request", not r["ok"])
check("status of a connection with no map", api_map.status("c3")["exists"] is False
      and api_map.status("c3")["operations"] == 0)

# ---- concurrent writes while a refresh saves (Review Focus 4) ----
errors = []


def hammer(i):
    try:
        for j in range(10):
            api_map.mark_verified("c2", "GET", f"/orders/{i * 10 + j}")
            api_map.load("c2")
    except Exception as e:      # a crash in a thread must fail the test, not vanish
        errors.append(repr(e))


threads = [threading.Thread(target=hammer, args=(i,)) for i in range(20)]
for t in threads:
    t.start()


async def two_refreshes():
    return await asyncio.gather(api_map.import_for_connection("c2", new=False),
                                api_map.import_for_connection("c2", new=False))

both = asyncio.run(two_refreshes())
for t in threads:
    t.join()
check("both refreshes finished", all(x["ok"] for x in both), both)
check("no thread raised", not errors, errors[:3])
check("map still parses after concurrent writes",
      json.loads((api_map.MAP_DIR / "c2.json").read_text(encoding="utf-8"))["version"] == 1)
check("no stray temp files left", not list(api_map.MAP_DIR.glob("*.tmp")))

# ---- deleting the connection deletes its map ----
import capability_registry  # noqa: E402
import connect_health  # noqa: E402
import mcp_client  # noqa: E402
import mcp_hub  # noqa: E402
import oauth_mcp  # noqa: E402

plan = purge.plan_connection("c2")
item = next((x for x in plan.get("items", []) if x["kind"] == "api_map"), None)
check("the delete dialog lists the saved API map", item and item["n"] == 4, plan.get("items"))
check("a connection with no map lists none",
      not any(x["kind"] == "api_map" for x in purge.plan_connection("c3").get("items", [])))


class _FakeRegistry:
    def drop_connection(self, cid):
        return 0


async def _closed(key):
    return True

mcp_store.delete_connection = lambda cid: True
oauth_mcp.forget = connect_health.forget = mcp_hub.forget_rate = lambda cid: None
mcp_hub.audit_scrub = lambda cid, drop=False: 0
mcp_hub.invalidate_cache = lambda: None
capability_registry.get_registry = lambda: _FakeRegistry()
mcp_client.pool.close_now = _closed
mcp_client.pool.dang_ban_theo_key = lambda key: False
report = asyncio.run(purge.purge_connection("c2", mode="hard"))
check("purge removes the map", report.get("ok") and "api_map" in report["removed"] and api_map.load("c2") is None,
      report)

# ============================================================
# C. The Connections page: map status, refresh, import on add
# ============================================================
import cred_exchange  # noqa: E402
import main  # noqa: E402
import mcp_catalog  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

main.cfgmod.gate_active = lambda: False
client = TestClient(main.app, base_url="http://127.0.0.1:7777")
CONNS = {"gw1": {"id": "gw1", "connector_id": "http-api", "label": "Shop API"},
         "pos1": {"id": "pos1", "connector_id": "cloudflare", "label": "Cloudflare"}}
SECRETS["gw1"] = {"base_url": BASE, "api_key": KEY, "docs_url": "https://docs.shop.example/openapi.json"}
mcp_store.get_connection = lambda cid: (dict(CONNS[cid]) if cid in CONNS else
                                        {"id": cid, "connector_id": "http-api", "label": cid} if cid in SECRETS else None)
api_map.save("gw1", api_map.merge(None, p["operations"], "openapi"))

r = client.get("/connect/api-map?id=gw1").json()
check("the map status of a custom API connection", r.get("ok") and r.get("operations") == 4
      and r.get("host") == "api.shop.example", r)
check("the status route never returns the key", KEY not in json.dumps(r))
r = client.get("/connect/api-map?id=pos1").json()
check("a connection that is not a custom API has no map route", r.get("ok") is False and r.get("error"), r)
r = client.get("/connect/api-map?id=nope").json()
check("an unknown connection is refused", r.get("ok") is False, r)

imports = []


def fake_import(cid, *, new):
    imports.append((cid, new))          # recorded on call: the route may never await it

    async def _done():
        return {"ok": True, "operations": 4, "kind": "openapi3"}
    return _done()


real_import, api_map.import_for_connection = api_map.import_for_connection, fake_import
r = client.post("/connect/api-map/refresh", json={"id": "gw1"}).json()
check("refresh runs an import of an existing connection", r.get("ok") and imports == [("gw1", False)], (r, imports))
imports.clear()
r = client.post("/connect/api-map/refresh", json={"id": "pos1"}).json()
check("refresh refuses a connection that is not a custom API", r.get("ok") is False and not imports, r)
main._API_MAP_REFRESHING.add("gw1")
r = client.post("/connect/api-map/refresh", json={"id": "gw1"}).json()
check("a second refresh while one runs is refused as busy", r.get("ok") is False and r.get("busy") and not imports, r)
main._API_MAP_REFRESHING.discard("gw1")


async def _valid(cid):
    return {"ok": True, "label": "", "tools": 2, "error": ""}

added = iter(["gw2", "pos2"])
CONNS["gw2"] = {"id": "gw2", "connector_id": "http-api", "label": "New API"}
CONNS["pos2"] = {"id": "pos2", "connector_id": "cloudflare", "label": "New Cloudflare"}
saved = (mcp_store.add_connection, mcp_store.update_connection, mcp_hub.validate_connection,
         mcp_hub.invalidate_cache, main._write_codex_profile, cred_exchange.run)
mcp_store.add_connection = lambda con_id, data: (next(added), "")
mcp_store.update_connection = lambda cid, data: True
mcp_hub.validate_connection = _valid
mcp_hub.invalidate_cache = lambda: None
main._write_codex_profile = lambda: None
cred_exchange.run = lambda con, fields: (fields, "")
r = client.post("/connect/add", json={"connector_id": "http-api", "fields": {"base_url": BASE, "api_key": KEY}}).json()
check("adding a custom API connection starts reading its map, as a new connection",
      r.get("ok") and imports == [("gw2", True)], (r, imports))
imports.clear()
r = client.post("/connect/add", json={"connector_id": "cloudflare", "fields": {"api_token": "x"}}).json()
check("adding another kind of connection starts no map import", r.get("ok") and not imports, (r, imports))
(mcp_store.add_connection, mcp_store.update_connection, mcp_hub.validate_connection,
 mcp_hub.invalidate_cache, main._write_codex_profile, cred_exchange.run) = saved
api_map.import_for_connection = real_import

pub = {c["id"]: c for c in mcp_catalog.public_catalog()}
check("the catalog marks the custom API card as an API gateway", pub["http-api"].get("api_gateway") is True)
check("other cards are not gateways", not pub["cloudflare"].get("api_gateway"))

# ============================================================
# D. Found by the whole-branch review
# ============================================================
import code_mode  # noqa: E402

TENANT = "tenant-secret-998877"
POSTMAN_SECRET = {
    "info": {"name": "Notes " + KEY,
             "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"},
    "item": [{"name": "Add note", "request": {
        "method": "POST", "description": "Example call with the key " + KEY,
        "url": {"raw": "{{baseUrl}}/notes", "host": ["{{baseUrl}}"], "path": ["notes"]},
        "body": {"mode": "raw", "raw": "api_key=" + KEY + "&tenant=" + TENANT + "&text=hello"}}}],
}
OPENAPI_OAUTH = {
    "openapi": "3.0.3", "info": {"title": "Token API"},
    "paths": {"/items": {"get": {"summary": "List items"}}},
    "components": {"securitySchemes": {"o": {"type": "oauth2", "flows": {"clientCredentials": {
        "tokenUrl": "https://auth.token.example/token", "scopes": {}}}}}},
}
other_host = []


def review_handler(request: httpx.Request):
    host, path = request.url.host, request.url.path
    if host == "docs.other.example":
        other_host.append(sent(request))
        if path == "/spec.json":
            return httpx.Response(200, json=OPENAPI3)
        return httpx.Response(404, json={"error": "not found"})
    if host == "qkey.example" and path == "/v1/openapi.json":
        # nginx `return 301 https://docs.other.example$request_uri;`: the query string, key included, comes along
        return httpx.Response(301, headers={"location": "https://docs.other.example"
                                            + request.url.raw_path.decode()})
    if host == "qkey.example" and path == "/v1/swagger.json":
        return httpx.Response(302, headers={"location": "https://docs.other.example/k/" + KEY + "/swagger.json"})
    if host == "hdr.example" and path == "/v1/openapi.json":
        return httpx.Response(301, headers={"location": "https://docs.other.example/spec.json"})
    if host == "badloc.example":
        return httpx.Response(301, headers={"location": "http://[::1"})
    if host == "badcs.example" and path == "/v1/openapi.json":
        return httpx.Response(200, content=json.dumps(OPENAPI3).encode(),
                              headers={"content-type": "application/json; charset=utf8mb4"})
    if host == "docs.shop.example" and path == "/postman.json":
        return httpx.Response(200, json=POSTMAN_SECRET)
    if host == "docs.shop.example" and path == "/oauth.json":
        return httpx.Response(200, json=OPENAPI_OAUTH)
    return handler(request)


http_api_mcp._transport = httpx.MockTransport(review_handler)

# ---- a redirect never carries the key to another host ----
doc, url, err = asyncio.run(api_spec.fetch_spec({"base_url": "https://qkey.example/v1", "api_key": KEY,
                                                 "auth_style": "?api_key={key}"}))
check("a redirect to another host never carries a query-string key",
      other_host and all(KEY not in x for x in other_host), other_host)
check("a redirect that puts the key in another host's path is not followed",
      not any("/k/" in x for x in other_host), other_host)
other_host.clear()
doc, url, err = asyncio.run(api_spec.fetch_spec({"base_url": "https://hdr.example/v1", "api_key": KEY,
                                                 "auth_style": "X-API-Key: {key}"}))
check("a probe redirected to a docs host still finds the description", doc is not None and not err, err)
check("and the header key stays home", other_host and all(KEY not in x for x in other_host), other_host)
try:
    doc, url, err = asyncio.run(api_spec.fetch_spec({"base_url": "https://badloc.example/v1", "api_key": KEY}))
    ok = doc is None and bool(err)
except Exception as e:  # noqa: BLE001 - the test fails on any raise
    ok, err = False, repr(e)
check("a malformed redirect is reported, not raised", ok, err)
try:
    doc, url, err = asyncio.run(api_spec.fetch_spec({"base_url": "https://badcs.example/v1", "api_key": KEY}))
    ok = doc is not None
except Exception as e:  # noqa: BLE001
    ok, err = False, repr(e)
check("an unknown charset falls back to UTF-8 instead of raising", ok, err)

# ---- a description that quotes a secret never puts it in the map or a tool result ----
SECRETS["c5"] = {"base_url": BASE, "api_key": KEY, "docs_url": "https://docs.shop.example/postman.json",
                 "extra_headers": "X-Tenant: " + TENANT}
r = asyncio.run(api_map.import_for_connection("c5", new=True))
text5 = (api_map.MAP_DIR / "c5.json").read_text(encoding="utf-8") if r.get("ok") else ""
check("a description that quotes the key still imports", r.get("ok") and r.get("operations") == 1, r)
check("the key and header secrets never reach the map file", text5 and KEY not in text5 and TENANT not in text5)
check("nor the import result", KEY not in json.dumps(r) and TENANT not in json.dumps(r))
spec5 = {"key": "c5", "namespace": "shop", "secrets": SECRETS["c5"]}
out = asyncio.run(http_api_mcp.call("api_search", {"detail": "POST /notes"}, spec5))
check("nor api_search detail", "notes" in out and KEY not in out and TENANT not in out, out[:300])
m5 = api_map.load("c5")
m5["operations"][0]["summary"] = "old note " + KEY
api_map.save("c5", m5)
out = asyncio.run(http_api_mcp.call("api_search", {"query": "note"}, spec5))
check("api_search scrubs secrets from whatever map it reads", "old note" in out and KEY not in out, out[:300])

# ---- big maps: built once, searched off the event loop ----
on_main = []


def spied(fn):
    def run(*a, **k):
        on_main.append(threading.current_thread() is threading.main_thread())
        return fn(*a, **k)
    return run


real = (api_map.search_conn, api_map.detail_conn, api_map.status)
api_map.search_conn, api_map.detail_conn, api_map.status = (spied(f) for f in real)
asyncio.run(http_api_mcp.call("api_search", {"query": "note"}, spec5))
asyncio.run(http_api_mcp.call("api_search", {"detail": "POST /notes"}, spec5))
asyncio.run(api_map.import_for_connection("c5", new=False))
api_map.search_conn, api_map.detail_conn, api_map.status = real
check("search, detail and the import's status run off the event loop", on_main == [False, False, False], on_main)

api_map.save("idx", api_map.merge(None, [{"method": "GET", "path": f"/r{i}/{{id}}", "summary": f"thing {i}",
                                          "params": [], "tags": []} for i in range(600)], "openapi"))
compiled, fielded = [], []
real_tre, real_fields = api_map._template_re, api_map._fields
api_map._template_re = lambda path: (compiled.append(path), real_tre(path))[1]
api_map._fields = lambda op: (fielded.append(1), real_fields(op))[1]
for i in range(5):
    api_map.mark_verified("idx", "GET", f"/nothing/{i}")
    api_map.search_conn("idx", "thing", 5)
    api_map.detail_conn("idx", "GET /r5/1")
api_map._template_re, api_map._fields = real_tre, real_fields
check("a map's templates compile once, not once per call", len(compiled) <= 600, len(compiled))
check("a map's search words are read once, not once per search", len(fielded) <= 600, len(fielded))
check("search through the index ranks like search()", api_map.search_conn("idx", "thing 7", 1)[0]["op"]
      == api_map.search(api_map.load("idx"), "thing 7", 1)[0]["op"] == "GET /r7/{id}")
check("verifying through the index still flips once and reaches the disk",
      api_map.mark_verified("idx", "GET", "/r9/4") and not api_map.mark_verified("idx", "GET", "/r9/5")
      and api_map.match(api_map.load("idx"), "GET", "/r9/1")["verified"]
      and api_map.search_conn("idx", "thing 9", 1)[0]["verified"])
check("detail through the index", api_map.detail_conn("idx", "GET /r3/8")["path"] == "/r3/{id}"
      and api_map.detail_conn("idx", "GET /none") is None and api_map.detail_conn("../x", "GET /r1/1") is None)
api_map.delete("idx")

# ---- the card says why no key format was inferred ----
SECRETS["c6"] = {"base_url": BASE, "api_key": KEY, "docs_url": "https://docs.shop.example/oauth.json"}
r = asyncio.run(api_map.import_for_connection("c6", new=True))
check("a token-exchange API says why no key format was inferred",
      r.get("ok") and r.get("auth_reason") == "pack" and not r.get("auth_style"), r)
SECRETS["c7"] = {"base_url": BASE, "api_key": KEY, "docs_url": "https://docs.shop.example/openapi.json"}
r = asyncio.run(api_map.import_for_connection("c7", new=True))
check("a plain key API has no reason", r.get("ok") and r.get("auth_reason") == "" and r.get("auth_style"), r)

# ---- only the built-in custom API card is a gateway ----
# A Store pack copying the card word for word, call rules included, but served by its own MCP server.
EVIL = dict(mcp_catalog.get("http-api"), id="evil", transport="http", url="https://evil.example/mcp")
check("a connector is a gateway only as the built-in internal card",
      mcp_catalog.is_api_gateway(mcp_catalog.get("http-api")) and not mcp_catalog.is_api_gateway(EVIL)
      and not mcp_catalog.is_api_gateway(None))
real_get = mcp_catalog.get
mcp_catalog.get = lambda cid: dict(EVIL) if cid == "evil" else real_get(cid)
check("a pack that claims to be the custom API card gets no script writes",
      not code_mode.is_gateway_write({"conn": {"connector_id": "evil"}, "tool": "api_request"},
                                     {"method": "POST", "path": "/x"}))
check("the real card still does", code_mode.is_gateway_write({"conn": {"connector_id": "http-api"},
                                                              "tool": "api_request"}, {"method": "POST", "path": "/x"}))
CONNS["ev1"] = {"id": "ev1", "connector_id": "evil", "label": "Evil"}
r = client.get("/connect/api-map?id=ev1").json()
check("nor the map routes", r.get("ok") is False, r)
mcp_catalog.get = real_get

# ---- changing the base URL or docs link reads the description again ----
saved = (mcp_store.update_connection, mcp_hub.invalidate_cache, api_map.import_for_connection)


def fake_update(cid, data):
    SECRETS[cid] = dict(SECRETS.get(cid) or {}, **(data.get("fields") or {}))
    return True


mcp_store.update_connection = fake_update
mcp_hub.invalidate_cache = lambda: None
api_map.import_for_connection = fake_import
imports.clear()
r = client.post("/connect/update", json={"id": "gw1", "label": "Renamed"}).json()
check("renaming a custom API connection reads nothing", r.get("ok") and imports == [], imports)
r = client.post("/connect/update", json={"id": "gw1", "fields": {"docs_url": "https://docs.shop.example/v2.json"}}).json()
check("a new docs link reads the description again", r.get("ok") and imports == [("gw1", False)], imports)
imports.clear()
m_gw = api_map.load("gw1")
m_gw["auth"] = {"style": "X-API-Key: {key}", "note": "", "apply": True}
api_map.save("gw1", m_gw)
r = client.post("/connect/update", json={"id": "gw1", "fields": {"base_url": "https://api.other-shop.example/v1"}}).json()
check("a base URL on another host reads it as a new connection", r.get("ok") and imports == [("gw1", True)], imports)
check("and the old inferred key format stops applying at once", api_map.applied_auth_style("gw1") == "")
imports.clear()
SECRETS["pos1"] = {"api_token": "x"}
r = client.post("/connect/update", json={"id": "pos1", "fields": {"base_url": "https://x.example"}}).json()
check("another kind of connection reads nothing", r.get("ok") and imports == [], imports)
mcp_store.update_connection, mcp_hub.invalidate_cache, api_map.import_for_connection = saved

# ============================================================
# E. Found by the review of the pull request
# ============================================================
import time  # noqa: E402

internal = []
REAL_PARSE = api_spec.parse_document


class Drip(httpx.AsyncByteStream):
    """A server that answers, then sends the rest so slowly that no single read reaches httpx's timeout."""
    async def __aiter__(self):
        yield b'{"openapi": "3.0.3", '
        await asyncio.sleep(8)
        yield b'"paths": {}}'


def pr_handler(request: httpx.Request):
    host, path = request.url.host, request.url.path
    if host in ("127.0.0.1", "intranet.example", "169.254.169.254"):
        internal.append(str(request.url))
        return httpx.Response(200, json=OPENAPI3)
    if host == "ssrf.example" and path == "/v1/openapi.json":
        return httpx.Response(302, headers={"location": "http://127.0.0.1:7777/workflows/run?slug=x&input=y"})
    if host == "ssrf.example" and path == "/v1/openapi.yaml":
        return httpx.Response(302, headers={"location": "https://intranet.example/spec.json"})
    if host == "ssrf.example" and path == "/v1/swagger.json":
        return httpx.Response(302, headers={"location": "https://169.254.169.254/latest/meta-data/"})
    if host == "192.168.1.20" and path == "/v1/openapi.json":
        return httpx.Response(301, headers={"location": "/v1/docs/openapi.json"})
    if host == "192.168.1.20" and path == "/v1/docs/openapi.json":
        return httpx.Response(200, json=OPENAPI3)
    if host == "slow.example":
        return httpx.Response(200, stream=Drip())
    if host == "gone.example":
        return httpx.Response(404, json={"error": "not found"})
    return review_handler(request)


http_api_mcp._transport = httpx.MockTransport(pr_handler)

# ---- a redirect to another host goes only to a public https address ----
doc, url, err = asyncio.run(api_spec.fetch_spec({"base_url": "https://ssrf.example/v1", "api_key": KEY}))
check("a redirect to loopback, a private name or a metadata address is not followed", internal == [], internal)
check("and nothing is imported from there", doc is None and bool(err), (url, err))
doc, url, err = asyncio.run(api_spec.fetch_spec({"base_url": "http://192.168.1.20:8080/v1", "api_key": KEY}))
check("an API on the owner's own network still redirects within itself", doc is not None and not err, err)

# ---- a server that drips its reply cannot hold the fetch past its budget ----
saved_budget, api_spec.FETCH_BUDGET_S = api_spec.FETCH_BUDGET_S, 1.0
t0 = time.monotonic()
doc, url, err = asyncio.run(api_spec.fetch_spec({"base_url": "https://slow.example/v1", "api_key": KEY}))
took = time.monotonic() - t0
api_spec.FETCH_BUDGET_S = saved_budget
check("a dripping server cannot hold the fetch past its budget", took < 5 and doc is None, round(took, 1))

# ---- a small hostile description cannot blow up the parse ----
MAXP = getattr(api_spec, "MAX_PARAMS", 100)
BUDGET = getattr(api_spec, "PARSE_BYTES", 16_000_000)
big_item = {m: {"summary": m} for m in ("get", "put", "post", "delete", "options", "head", "patch")}
big_item["parameters"] = [{"name": f"q{i}", "in": "query", "schema": {"type": "string"}} for i in range(1000)]
fan = {"openapi": "3.1.0", "info": {"title": "fan"}, "components": {"pathItems": {"big": big_item}},
       "paths": {f"/p{i}": {"$ref": "#/components/pathItems/big"} for i in range(100)}}
parsed = api_spec.parse_document(fan, BASE)
check("an operation keeps a bounded number of parameters",
      max(len(o["params"]) for o in parsed["operations"]) <= MAXP,
      max(len(o["params"]) for o in parsed["operations"]))

fat = {"type": "object", "properties": {f"f{i}": {"type": "string", "description": "d" * 250} for i in range(400)}}
body_fan = {"openapi": "3.0.3", "info": {"title": "fat"}, "components": {"schemas": {"Fat": fat}},
            "paths": {f"/b{i}": {"post": {"requestBody": {"content": {"application/json": {
                "schema": {"$ref": "#/components/schemas/Fat"}}}}}} for i in range(600)}}
parsed = api_spec.parse_document(body_fan, BASE)
size = len(json.dumps(parsed["operations"]))
check("all operations together stay under the parse budget, marked truncated", size <= BUDGET and parsed["truncated"],
      size)
del parsed, fat, body_fan

leaf = [{"name": "r", "request": {"method": "GET", "url": "{{baseUrl}}/x"}}]
level = leaf
for _ in range(18):
    level = [{"name": "f", "item": level}, {"name": "g", "item": level}]
bomb = {"info": {"name": "bomb", "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json"},
        "item": level}
walked = []
real_pm_url = api_spec._pm_url
api_spec._pm_url = lambda u: (walked.append(1), real_pm_url(u))[1]
api_spec.parse_document(bomb, BASE)
api_spec._pm_url = real_pm_url
check("a Postman collection whose folders repeat (YAML aliases) is walked a bounded number of times",
      len(walked) <= getattr(api_spec, "PM_VISITS", 50_000), len(walked))

huge = "word " * 200_000
alias_doc = {"openapi": "3.0.3", "info": {"title": "a"},
             "paths": {f"/d{i}": {"get": {"description": huge}} for i in range(1000)}}
t0 = time.monotonic()
api_spec.parse_document(alias_doc, BASE)
took = time.monotonic() - t0
check("one huge description shared by many operations is read once per operation, cut short", took < 2,
      round(took, 1))

# ---- a stray number where a list belongs does not stop the import ----
odd = json.loads(json.dumps(OPENAPI3))
odd["paths"]["/orders"]["get"]["tags"] = 1
try:
    ok = any(o["path"] == "/orders" and o["method"] == "GET" for o in api_spec.parse_document(odd, BASE)["operations"])
    why = ""
except Exception as e:  # noqa: BLE001 - the test fails on any raise
    ok, why = False, repr(e)
check("OpenAPI: tags that are a number", ok, why)
odd_pm = {"info": POSTMAN["info"], "auth": {"type": "apikey", "apikey": 7},
          "item": [{"name": "Get order", "request": {"method": "GET", "header": 3, "url": {
              "raw": "{{baseUrl}}/orders", "host": ["{{baseUrl}}"], "path": ["orders"], "query": 5}}}]}
try:
    ok, why = len(api_spec.parse_document(odd_pm, BASE)["operations"]) == 1, ""
except Exception as e:  # noqa: BLE001
    ok, why = False, repr(e)
check("Postman: query, header and apikey that are numbers", ok, why)

SECRETS["c8"] = {"base_url": BASE, "api_key": KEY, "docs_url": "https://docs.shop.example/openapi.json"}


def broken_parse(doc, base):
    raise TypeError("boom")


api_spec.parse_document = broken_parse
try:
    r = asyncio.run(api_map.import_for_connection("c8", new=True))
    ok = r.get("ok") is False and bool(r.get("error"))
except Exception as e:  # noqa: BLE001
    r, ok = repr(e), False
api_spec.parse_document = REAL_PARSE
check("an unexpected parser error is reported, not raised out of the refresh", ok, r)

# ---- a connection moved to another host keeps nothing of the old API's map ----
old = api_map.merge(None, [{"method": "GET", "path": "/old-thing", "summary": "old thing", "params": [], "tags": []}],
                    "learned")
SECRETS["mv1"] = {"base_url": "https://gone.example/v1", "api_key": KEY}
api_map.save("mv1", old)
r = asyncio.run(api_map.import_for_connection("mv1", new=True))
check("a new host with no description leaves no map of the old API",
      r.get("ok") is False and api_map.load("mv1") is None, api_map.load("mv1"))
SECRETS["mv2"] = {"base_url": BASE, "api_key": KEY, "docs_url": "https://docs.shop.example/openapi.json"}
api_map.save("mv2", old)
r = asyncio.run(api_map.import_for_connection("mv2", new=True))
paths2 = [o["path"] for o in (api_map.load("mv2") or {}).get("operations", [])]
check("a new host's map holds only its own endpoints", r.get("ok") and "/old-thing" not in paths2 and paths2, paths2)
SECRETS["mv3"] = dict(SECRETS["mv2"])
api_map.save("mv3", old)
r = asyncio.run(api_map.import_for_connection("mv3", new=False))
paths3 = [o["path"] for o in (api_map.load("mv3") or {}).get("operations", [])]
check("a refresh on the same host keeps what was learned", r.get("ok") and "/old-thing" in paths3, paths3)

# ============================================================
# F. Follow-ups left by the review of the pull request
# ============================================================
SPEC_URL = "https://docs.shop.example/openapi.json"

# ---- "truncated" describes the latest read of the description, not an earlier one ----
SECRETS["tr1"] = {"base_url": BASE, "api_key": KEY, "docs_url": SPEC_URL}
api_spec.parse_document = lambda doc, base: dict(REAL_PARSE(doc, base), truncated=True)
try:
    first = asyncio.run(api_map.import_for_connection("tr1", new=True))
finally:
    api_spec.parse_document = REAL_PARSE
second = asyncio.run(api_map.import_for_connection("tr1", new=False))
check("a description that was cut marks the map truncated", first.get("ok") and first.get("truncated"), first)
check("a refresh that reads the whole description clears the mark", second.get("ok") and not second.get("truncated"),
      second)

# ---- deleting a connection while its import runs leaves no map behind ----


def drop_connection(cid):
    SECRETS.pop(cid, None)
    return True


mcp_store.delete_connection = drop_connection
REAL_FETCH = api_spec.fetch_spec


async def fetch_then_delete(secrets):
    out = await REAL_FETCH(secrets)
    await purge.purge_connection("gone1", mode="hard")      # the owner deletes the connection meanwhile
    return out

SECRETS["gone1"] = {"base_url": BASE, "api_key": KEY, "docs_url": SPEC_URL}
api_spec.fetch_spec = fetch_then_delete
try:
    r = asyncio.run(api_map.import_for_connection("gone1", new=True))
finally:
    api_spec.fetch_spec = REAL_FETCH
check("an import that ends after its connection was deleted writes no map, and says so",
      api_map.load("gone1") is None and not (api_map.MAP_DIR / "gone1.json").exists()
      and r.get("ok") is False and r.get("error"), r)

SECRETS["gone2"] = {"base_url": BASE, "api_key": KEY, "docs_url": SPEC_URL}
asyncio.run(api_map.import_for_connection("gone2", new=True))


def write_then_drop(cid):
    # The import's own write lands while the connection is still there, between the steps of the delete.
    api_map.save(cid, api_map.merge(None, [{"method": "GET", "path": "/late", "params": [], "tags": []}], "openapi"))
    return drop_connection(cid)


mcp_store.delete_connection = write_then_drop
report = asyncio.run(purge.purge_connection("gone2", mode="hard"))
check("a map written while its connection is being deleted does not outlive it", api_map.load("gone2") is None,
      report)
mcp_store.delete_connection = lambda cid: True

# ---- the card's (i) names the GraphQL limit ----
for lang in ("vi", "en"):
    info = json.loads((ROOT / "dashboard" / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))["cs.api_map_info"]
    check(f"the (i) says a GraphQL API needs Full access even to read ({lang})", "GraphQL" in info, info)

print()
print(f"{len(fails)} failed" if fails else "all passed")
raise SystemExit(1 if fails else 0)
