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

print()
print(f"{len(fails)} failed" if fails else "all passed")
raise SystemExit(1 if fails else 0)
