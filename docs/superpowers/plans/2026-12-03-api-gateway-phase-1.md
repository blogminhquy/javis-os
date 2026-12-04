# API Gateway Phase 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A custom API connection (`http-api`) gets an API map imported from OpenAPI, Swagger or Postman, an `api_search` tool, untruncated results inside code mode, and capped writes from `javis_code` scripts when the connection has Full access.

**Architecture:** Two new modules: `api_spec.py` turns a machine-readable API description into a list of operations and an auth hint; `api_map.py` stores one map per connection under `STATE_DIR/api_maps/`, merges sources, searches and marks operations verified. `http_api_mcp.py` exposes `api_search` and reads the map; `code_mode.py` lets gateway writes through the hub's guarded route with two write-only limits. The Connections page shows the map status and a refresh button in the account menu.

**Tech Stack:** Python 3.12, httpx (with `MockTransport` in tests), pyyaml (`safe_load`), FastAPI routes in `server/main.py`, vanilla JS in `dashboard/console.js`, script-style tests (`check(...)`) run by `tests/run.py`.

**Spec:** `docs/superpowers/specs/2026-12-03-api-gateway-design.md` (sections 6.1, 6.2, 6.3 minus `api_map_save`, 6.5, 6.8 minus the "draft map" button, 6.9). Phase 2 (`api_map_save`, drafting from HTML docs) and phase 3 (auth flows, Store profiles) are out of scope.

## Global Constraints

- Every new name (module, function, variable, test) and every comment, docstring and commit message is English (`tests/python/test_english_identifiers.py` fails on new Vietnamese names).
- Text sent to the model (tool descriptions, errors meant for the model) is English, one version for every language.
- Text shown to the owner: server side `localefmt.chu("<Vietnamese with diacritics>", "<English>")`; dashboard side a key in BOTH `dashboard/i18n/vi.json` and `dashboard/i18n/en.json`, read with `window.t(...)`.
- Never write the em dash character (U+2014) in code, comments, docs or UI strings.
- Catalog `guide` and `risk` text: at most 200 characters per line (`test_catalog_guides`, `test_canh_bao_rui_ro`).
- A dashboard string over 100 characters goes inside an (i) popup (`tests/python/test_info_tip_rule.py`).
- Do not edit `VERSION`, `CHANGELOG.md` or `CHANGELOG.en.md`; add one `changelog.d/<slug>.md` (format in `changelog.d/README.md`).
- Do not quote the owner's chat words in code, docs, commits or the PR.
- Secrets: the key, extra header values and any value from the connection's secrets never appear in a map, a tool result, a log line or a route response.
- Run tests with the main checkout's interpreter: `D:\Project\Javis-OS\.venv\Scripts\python.exe tests/run.py <keyword>` from the worktree root. Tests are scripts with `check(name, cond, extra)`, not pytest.
- Limits from the spec: `MAX_OPERATIONS = 5000`, map file at most `8_000_000` bytes, spec download at most `10_000_000` bytes, field descriptions cut to `300` characters, body schema depth `3`, raw result cap `code_mode.CALL_RESULT_MAX` (3,000,000), writes per script run default `10` (range 0 to 200), script writes per connection per 10 minutes default `30`.

## Review Focus

1. **A spec whose `servers[0].url` is relative ("/api/v1") or has variables ("https://{region}.x.com/v1")**: paths must still come out relative to the connection's base URL, never doubled ("/v1/v1/orders"). Test in Task 1.
2. **A spec that is huge or has circular `$ref`**: import finishes, keeps at most 5,000 operations, marks the map truncated, never raises `RecursionError`, and parsing runs off the event loop. Test in Task 1 and Task 2.
3. **`docs_url` that serves an HTML page, not a spec**: no crash; the result says no machine-readable spec was found and the map stays absent. Test in Task 2.
4. **Script writes racing a refresh** (several `mark_verified` calls while an import saves): the map file is never half-written or lost. Test in Task 2.
5. **`api_request` with a query string or an absolute same-host URL** ("/orders?status=new", "https://api.shop.example/v1/orders/7"): verification still matches "GET /orders" and "GET /orders/{id}". Test in Task 3.

---

### Task 1: Parse machine-readable API descriptions (`api_spec.py`)

**Files:**
- Create: `server/api_spec.py`
- Test: `tests/python/test_api_map.py` (section A; the file is new, Task 2 appends section B)

**Interfaces:**
- Produces:
  - `class SpecError(ValueError)`
  - `load_text(text: str) -> dict`: JSON first, then `yaml.safe_load`; raises `SpecError` when the result is not a dict.
  - `parse_document(doc: dict, base_url: str) -> dict` returning `{"kind": "openapi3" | "swagger2" | "postman", "title": str, "operations": list[dict], "truncated": bool, "auth": {"style": str, "note": str}}`; raises `SpecError` for anything else.
  - Operation dict: `{"method": "GET", "path": "/orders/{id}", "operation_id": str, "summary": str, "tags": [str], "params": [{"name": str, "in": "query" | "path" | "header", "required": bool, "type": str, "description": str}], "body": dict | None, "source": "openapi", "verified": False}`. `source` is `"openapi"` for all three kinds.
  - `normalize_path(server_url: str, op_path: str, base_url: str) -> str`
  - `PROBE_PATHS = ("/openapi.json", "/openapi.yaml", "/swagger.json", "/v3/api-docs", "/api-docs", "/swagger/v1/swagger.json")`
  - `async fetch_spec(secrets: dict) -> tuple[dict | None, str, str]` returning `(doc, source_url, error)`.
  - Constants `MAX_SPEC_BYTES = 10_000_000`, `MAX_OPERATIONS = 5000`, `DESC_CHARS = 300`, `BODY_DEPTH = 3`, `REF_DEPTH = 12`.

- [ ] **Step 1: Write the failing tests (section A of `tests/python/test_api_map.py`)**

Header like `tests/python/test_http_api_connector.py` (`from _paths import ROOT, SERVER`, `check()`, `fails`), set `os.environ["JAVIS_STATE_DIR"]` to a `tempfile.mkdtemp()` before importing server modules. Inline the fixtures as dicts: `OPENAPI3` (servers `https://api.shop.example/v1`, paths `/orders` GET with query param `status`, `/orders/{id}` GET and DELETE, `/orders` POST with a JSON body that `$ref`s `#/components/schemas/Order`, where `Order` has a property that `$ref`s `Order` again; `securitySchemes` with one `apiKey` in header `X-API-Key`), `SWAGGER2` (`basePath: /v1`, one GET, `securityDefinitions` basic), `POSTMAN` (`info.schema` containing `v2.1.0`, one item in a folder, url `{{baseUrl}}/orders/:id`, query `page`).

```python
BASE = "https://api.shop.example/v1"
p = api_spec.parse_document(OPENAPI3, BASE)
ops = {f'{o["method"]} {o["path"]}' for o in p["operations"]}
check("openapi3: every method and path", ops == {"GET /orders", "POST /orders", "GET /orders/{id}", "DELETE /orders/{id}"}, ops)
check("openapi3: query param kept", any(x["name"] == "status" and x["in"] == "query" for o in p["operations"] for x in o["params"]))
check("openapi3: circular $ref does not raise and body is bounded", isinstance(next(o for o in p["operations"] if o["method"] == "POST")["body"], dict))
check("openapi3: apiKey header becomes the auth style", p["auth"]["style"] == "X-API-Key: {key}", p["auth"])
s = api_spec.parse_document(SWAGGER2, BASE)
check("swagger2: basePath joined and made relative to base", [o["path"] for o in s["operations"]] == ["/orders"], s["operations"])
check("swagger2: basic auth style", s["auth"]["style"] == "Authorization: Basic {key}")
m = api_spec.parse_document(POSTMAN, BASE)
check("postman: :id becomes {id} and {{baseUrl}} is dropped", [o["path"] for o in m["operations"]] == ["/orders/{id}"], m["operations"])
check("postman: kind", m["kind"] == "postman")
two = dict(OPENAPI3, components={"securitySchemes": {"a": {"type": "apiKey", "in": "header", "name": "X-A"}, "b": {"type": "http", "scheme": "bearer"}}})
check("two schemes: nothing inferred, a reason given", api_spec.parse_document(two, BASE)["auth"]["style"] == "" and api_spec.parse_document(two, BASE)["auth"]["note"])
cc = dict(OPENAPI3, components={"securitySchemes": {"o": {"type": "oauth2", "flows": {"clientCredentials": {"tokenUrl": "https://id.x/token"}}}}})
check("oauth2 client credentials: not inferred, note says a ready-made pack is needed", api_spec.parse_document(cc, BASE)["auth"]["style"] == "" and "pack" in api_spec.parse_document(cc, BASE)["auth"]["note"].lower())
check("relative server url", api_spec.normalize_path("/v1", "/orders", BASE) == "/orders")
check("server with variables", api_spec.normalize_path("https://{region}.shop.example/v1", "/orders", BASE) == "/orders")
check("no double prefix", api_spec.normalize_path("https://api.shop.example", "/v1/orders", BASE) == "/orders")
check("outside the base path stays usable as an absolute same-host URL", api_spec.normalize_path("https://api.shop.example/v2", "/x", BASE) == "https://api.shop.example/v2/x")
big = {"openapi": "3.0.0", "info": {"title": "big"}, "paths": {f"/r{i}": {"get": {}} for i in range(6000)}}
pb = api_spec.parse_document(big, BASE)
check("huge spec capped at MAX_OPERATIONS and marked truncated", len(pb["operations"]) == 5000 and pb["truncated"])
for bad in ([1, 2], {"hello": "world"}):
    try:
        api_spec.parse_document(bad if isinstance(bad, dict) else {"x": bad}, BASE); ok = False
    except api_spec.SpecError:
        ok = True
    check(f"not a spec raises SpecError: {str(bad)[:20]}", ok)
check("yaml text loads", api_spec.load_text("openapi: 3.0.0\ninfo: {title: t}\npaths: {}\n")["openapi"] == "3.0.0")
```

Also test `fetch_spec` with `http_api_mcp._transport = httpx.MockTransport(handler)` where the handler serves `OPENAPI3` at `https://docs.shop.example/openapi.json` and `/v1/swagger.json` on the API host, and records requests:

```python
doc, url, err = asyncio.run(api_spec.fetch_spec({"base_url": BASE, "api_key": KEY, "docs_url": "https://docs.shop.example/openapi.json"}))
check("docs_url spec is fetched", doc and url.endswith("/openapi.json") and not err, err)
check("no key sent to the docs host", all(KEY not in str(r.headers) and KEY not in str(r.url) for r in seen if r.url.host == "docs.shop.example"))
doc, url, err = asyncio.run(api_spec.fetch_spec({"base_url": BASE, "api_key": KEY}))
check("probe finds a spec on the API host", doc and url == "https://api.shop.example/v1/swagger.json", url)
check("probe on the API host carries the key", any(r.url.host == "api.shop.example" and KEY in str(r.headers) for r in seen))
doc, url, err = asyncio.run(api_spec.fetch_spec({"base_url": "https://html.example/v1", "api_key": KEY, "docs_url": "https://html.example/docs"}))
check("an HTML docs page is not a spec and nothing else is found", doc is None and err, err)
```

- [ ] **Step 2: Run the tests to see them fail**

Run: `D:\Project\Javis-OS\.venv\Scripts\python.exe tests/run.py api_map -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'api_spec'`.

- [ ] **Step 3: Implement `server/api_spec.py`**

- `parse_document` detects the kind by `doc.get("openapi")` starting with "3", `doc.get("swagger") == "2.0"`, or `"schema"` in `doc.get("info")` containing "postman". It walks paths in document order, stops at `MAX_OPERATIONS` and sets `truncated`.
- `$ref` is resolved only for local refs (`#/...`), with a depth limit of `REF_DEPTH` and a set of refs on the current branch. A cycle becomes `{"$ref": "<name>"}`, so the result stays a plain dict.
- Body schemas are compacted to `BODY_DEPTH` (properties, type, required, enum cut to 20 values).
- Swagger path base: `basePath`. OpenAPI path base: `servers[0].url`, with variables replaced by their `default`, or by the base URL's host when there is no default.
- Postman: walk items recursively and keep the folder name as a tag. Drop a leading `{{...}}` segment from the url, turn `:name` into `{name}`, and take the summary from `name`.
- Auth inference returns a style only when exactly one supported scheme is declared:
  - `apiKey`: `"<Name>: {key}"` in a header, `"?<name>={key}"` in a query.
  - `http` bearer: `"Authorization: Bearer {key}"`.
  - `http` basic: `"Authorization: Basic {key}"`.
- Any other case returns a style of `""` with a `note`:
  - two or more schemes: `"several auth schemes declared"`;
  - `oauth2`: `"needs a ready-made pack (token exchange)"`;
  - none: `""`.
- `fetch_spec`:
  - Reuse `http_api_mcp._base`, `_auth` and `_origin`.
  - Use `httpx.AsyncClient(transport=http_api_mcp._transport, follow_redirects=False, timeout=30)`.
  - Stream with a cut at `MAX_SPEC_BYTES`.
  - Send the auth headers and query only when the URL's origin equals the base origin.
  - Try `docs_url` first, then `PROBE_PATHS` joined under the base URL's origin plus its path.
  - Accept only bodies that `load_text` turns into a dict that `parse_document` would accept (`_kind(doc)` truthy).
  - Errors come from `localefmt.chu`, and no secret appears in any of them (`http_api_mcp._scrub`).

- [ ] **Step 4: Run the tests**

Run: `D:\Project\Javis-OS\.venv\Scripts\python.exe tests/run.py api_map -v`
Expected: section A all `ok`.

- [ ] **Step 5: Commit**

```
git add server/api_spec.py tests/python/test_api_map.py
git commit -m "Parse OpenAPI, Swagger and Postman into API map operations"
```

---

### Task 2: Store, search and import maps (`api_map.py`), cleaned on delete

**Files:**
- Create: `server/api_map.py`
- Modify: `server/purge.py` (`plan_connection` items list near line 180, `purge_connection` step list near line 267)
- Test: `tests/python/test_api_map.py` (section B)

**Interfaces:**
- Consumes: `api_spec.fetch_spec`, `api_spec.parse_document`, `mcp_store.connection_secrets(conn_id) -> dict`, `mcp_store.get_connection(conn_id)`.
- Produces:
  - `MAP_DIR = config.STATE_DIR / "api_maps"`; `MAX_MAP_BYTES = 8_000_000`.
  - `load(conn_id: str) -> dict | None`, `save(conn_id: str, data: dict) -> None`, `delete(conn_id: str) -> bool`.
  - `merge(current: dict | None, operations: list[dict], source: str) -> dict`
  - `search(data: dict | None, query: str, limit: int = 10) -> list[dict]`. Each row is `{"op": "GET /orders/{id}", "summary": str, "required": [str], "source": str, "verified": bool}`.
  - `detail(data: dict | None, op: str) -> dict | None`
  - `match(data: dict | None, method: str, path: str) -> dict | None`
  - `mark_verified(conn_id: str, method: str, path: str) -> bool`
  - `applied_auth_style(conn_id: str) -> str`
  - `status(conn_id: str) -> dict` with keys `exists, operations, by_source, verified, kind, source_url, truncated, auth_style, auth_applied, auth_note, host, updated_at`.
  - `async import_for_connection(conn_id: str, *, new: bool) -> dict` returns `{"ok": True, **status}` or `{"ok": False, "error": str}`.
- Map file shape: `{"version": 1, "title", "kind", "sources": [{"kind", "url", "fetched_at"}], "truncated", "auth": {"style", "note", "apply"}, "operations": [...], "updated_at"}`.

- [ ] **Step 1: Write the failing tests (section B)**

```python
m = api_map.merge(None, p["operations"], "openapi")
learned = [dict(o, source="learned") for o in [{"method": "GET", "path": "/orders", "summary": "learned list", "params": [], "tags": []},
                                                {"method": "GET", "path": "/stock", "summary": "stock levels", "params": [], "tags": []}]]
m2 = api_map.merge(m, learned, "learned")
check("learned never overrides openapi", next(o for o in m2["operations"] if o["path"] == "/orders" and o["method"] == "GET")["source"] == "openapi")
check("learned adds what is missing", any(o["path"] == "/stock" for o in m2["operations"]))
m3 = api_map.merge(m2, [p["operations"][0]], "openapi")
check("an openapi refresh replaces old openapi operations only", {o["source"] for o in m3["operations"]} == {"openapi", "learned"} and len([o for o in m3["operations"] if o["source"] == "openapi"]) == 1)
rows = api_map.search(m, "delete order", 5)
check("search ranks the matching operation first", rows and rows[0]["op"] == "DELETE /orders/{id}", rows)
check("search rows are compact", set(rows[0]) == {"op", "summary", "required", "source", "verified"})
check("search finds Vietnamese text", api_map.search(api_map.merge(None, [{"method": "GET", "path": "/ton-kho", "summary": "Xem tồn kho", "params": [], "tags": []}], "openapi"), "tồn kho")[0]["op"] == "GET /ton-kho")
check("detail returns full params", api_map.detail(m, "GET /orders")["params"][0]["name"] == "status")
check("match a template", api_map.match(m, "GET", "/orders/7")["path"] == "/orders/{id}")
check("match strips the query", api_map.match(m, "get", "/orders?status=new")["path"] == "/orders")
check("no match is None", api_map.match(m, "PUT", "/orders/7") is None)
api_map.save("c1", m)
check("saved map reloads", api_map.load("c1")["operations"] == m["operations"])
check("mark_verified flips once", api_map.mark_verified("c1", "GET", "/orders/9") and not api_map.mark_verified("c1", "GET", "/orders/9"))
check("bad connection id refused", not api_map.delete("../x") and api_map.load("../etc") is None)
check("delete removes the file", api_map.delete("c1") and api_map.load("c1") is None)
```

The import, through a fake connection:
- Patch `mcp_store.connection_secrets` to return `{"base_url": BASE, "api_key": KEY, "docs_url": ".../openapi.json"}`.
- Patch `mcp_store.get_connection` to return `{"id": "c2", "connector_id": "http-api"}`.
- Reuse the Task 1 MockTransport.

```python
r = asyncio.run(api_map.import_for_connection("c2", new=True))
check("import saves a map and reports counts", r["ok"] and r["operations"] == 4 and r["kind"] == "openapi3", r)
check("new connection applies the inferred style", api_map.applied_auth_style("c2") == "X-API-Key: {key}")
check("no secret in the stored map", KEY not in (api_map.MAP_DIR / "c2.json").read_text(encoding="utf-8"))
r = asyncio.run(api_map.import_for_connection("c2", new=False))
check("refresh of an existing connection keeps it as a hint only", api_map.status("c2")["auth_style"] == "X-API-Key: {key}" and not api_map.status("c2")["auth_applied"])
# secrets now point docs_url at the HTML page from Task 1
r = asyncio.run(api_map.import_for_connection("c3", new=False))
check("HTML docs: no spec found, no map written, no crash", not r["ok"] and r["error"] and api_map.load("c3") is None, r)
```

The race (Review Focus 4): start 20 threads that call `api_map.mark_verified("c2", "GET", "/orders/<i>")`, and in parallel run `import_for_connection("c2", new=False)` twice. Then:

```python
check("map still parses after concurrent writes", json.loads((api_map.MAP_DIR / "c2.json").read_text(encoding="utf-8"))["version"] == 1)
check("no stray temp files left", not list(api_map.MAP_DIR.glob("*.tmp")))
```

Purge: patch `mcp_store.get_connection`, call `purge.plan_connection("c2")` and assert an item with `kind == "api_map"`. Run `asyncio.run(purge.purge_connection("c2", mode="hard"))` with the pool helpers patched as `tests/python/test_purge*.py` does (copy their setup), then assert `api_map.load("c2") is None`.

- [ ] **Step 2: Run the tests to see section B fail**

Run: `D:\Project\Javis-OS\.venv\Scripts\python.exe tests/run.py api_map -v`
Expected: FAIL with `No module named 'api_map'`.

- [ ] **Step 3: Implement `server/api_map.py`**

- `conn_id` must match `^[A-Za-z0-9_-]{1,64}$`; anything else gets `None` or `False`.
- `save`:
  - Write `<id>.json.tmp`, then `os.replace` it, under a module `threading.Lock`.
  - When the JSON is over `MAX_MAP_BYTES`, drop every `body`, then cut operations from the end, and set `truncated`.
- `mark_verified` and the save inside `import_for_connection` take the same lock around load-modify-save. A per-connection `asyncio.Lock` makes two imports of one connection run one after the other.
- Merge priority: `preset > openapi > learned`, keyed by `"METHOD path"`. A source's refresh replaces all operations of that source.
- Search scoring is weighted token overlap:
  - path segments 3, `operation_id` 2, summary 2, tags 2, param names 1;
  - tokens come from splitting on non-alphanumerics and camelCase, lowercased, Unicode letters kept;
  - ties go to the shorter path.
- `import_for_connection`:
  - Read the secrets and run `api_spec.fetch_spec`.
  - Run `parse_document` in `asyncio.to_thread`, then merge with source `"openapi"`.
  - Auth: `apply = new and not secrets.get("auth_style") and bool(parsed style)`. A later refresh never turns `apply` on; it keeps the stored `apply` only when the inferred style is unchanged.
  - `status()["host"]` is the base URL's hostname.

Add to `purge.py`:
- `plan_connection`: an item `{"kind": "api_map", "label": localefmt.chu("Bản đồ API đã lưu", "Saved API map"), "n": <operations>}` when `api_map.load(cid)` exists.
- `purge_connection`: a step `("api_map", lambda: api_map.delete(cid))` before `("store", ...)`.

- [ ] **Step 4: Run the tests**

Run: `D:\Project\Javis-OS\.venv\Scripts\python.exe tests/run.py api_map -v` then `D:\Project\Javis-OS\.venv\Scripts\python.exe tests/run.py purge`
Expected: all `ok`; the existing purge tests still pass.

- [ ] **Step 5: Commit**

```
git add server/api_map.py server/purge.py tests/python/test_api_map.py
git commit -m "Store, search and import API maps per connection"
```

---

### Task 3: `api_search`, untruncated raw results and verification in the API connector

**Files:**
- Modify: `server/http_api_mcp.py` (`list_tools` :139, `call` :261, `_send` :244, output cut :318)
- Modify: `system/mcp-catalog.json` and `system/mcp-catalog.en.json` (entry `http-api`)
- Test: `tests/python/test_http_api_connector.py` (new section 10 before the summary)

**Interfaces:**
- Consumes: `api_map.load`, `api_map.search`, `api_map.detail`, `api_map.mark_verified`, `api_map.applied_auth_style`, `tool_result_shaper.audience()`, `code_mode.CALL_RESULT_MAX`.
- Produces:
  - Tool `api_search` with schema `{"query": string, "limit": integer, "detail": string}`; `query` or `detail` required.
  - `RAW_READ_MAX = 3_000_000`.
  - `_limits() -> tuple[int, int]` returning `(read_bytes, out_chars)`.
  - `spec["key"]` is the connection id (already set by `mcp_client._conn_spec`).

- [ ] **Step 1: Write the failing tests**

At the very top of the file, before any server import, add `os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-http-api-"))` so maps never land in a real state dir. Import `api_map`, `api_spec`, `tool_result_shaper`, `tool_result_tools`. Define `OPENAPI3_MIN` inline: servers `https://api.shop.example/v1`, `/orders` GET with query param `status`, `/orders/{id}` GET.

```python
CONN = "conn-a"
api_map.save(CONN, api_map.merge(None, api_spec.parse_document(OPENAPI3_MIN, "https://api.shop.example/v1")["operations"], "openapi"))
S = dict(spec(), key=CONN, namespace="shop")
tools = asyncio.run(api.list_tools(S))
check("two tools: api_request and api_search", [t["name"] for t in tools] == ["api_request", "api_search"])
check("api_request points to the search tool by its hub name", "shop__api_search" in tools[0]["description"])
out = asyncio.run(api.call("api_search", {"query": "orders"}, S))
check("api_search returns compact rows", json.loads(out)["results"][0]["op"].startswith("GET /orders"), out)
out = asyncio.run(api.call("api_search", {"detail": "GET /orders"}, S))
check("detail returns params", "status" in out, out)
out = asyncio.run(api.call("api_search", {"query": "x"}, dict(S, key="no-map")))
check("no map: says so and points at docs_url", "no API map" in out and "docs" in out.lower(), out)
with tool_result_shaper.raw_results():
    out = run({"path": "big"}, S)
check("raw audience: a 200k body is not clipped", len(out) > 200_000 and "truncated" not in out.lower(), len(out))
out = run({"path": "big"}, S)
check("normal audience: still clipped at 24k", len(out) < 40_000)
run({"path": "/orders/7?x=1"}, S)
check("a 2xx call marks the matching template verified", api_map.match(api_map.load(CONN), "GET", "/orders/7")["verified"])
run({"path": "https://api.shop.example/v1/orders"}, S)
check("absolute same-host URL verifies the relative operation", api_map.match(api_map.load(CONN), "GET", "/orders")["verified"])
m = api_map.load(CONN); m["auth"] = {"style": "X-API-Key: {key}", "note": "", "apply": True}; api_map.save(CONN, m)
run({"path": "orders"}, S)
check("an applied inferred style is used when auth_style is empty", last().headers.get("x-api-key") == KEY and "authorization" not in last().headers)
run({"path": "orders"}, dict(S, secrets=dict(S["secrets"], auth_style="Authorization: Bearer {key}")))
check("the owner's auth_style always wins", last().headers.get("authorization") == "Bearer " + KEY)
m["auth"]["apply"] = False; api_map.save(CONN, m)
run({"path": "orders"}, S)
check("a hint that is not applied changes nothing", last().headers.get("authorization") == "Bearer " + KEY)
con = mcp_catalog.get("http-api")
check("api_search is a declared read", mcp_catalog.classify(con, "api_search", {"query": "x"}) == "read")
check("api_search is a plain read for code mode", tool_result_tools.is_plain_read({"conn": {"connector_id": "http-api"}, "tool": "api_search"}, {"query": "x"}))
```

Update section 8: `[t["name"] for t in tools] == ["api_request", "api_search"]`.

- [ ] **Step 2: Run to see it fail**

Run: `D:\Project\Javis-OS\.venv\Scripts\python.exe tests/run.py http_api_connector -v`
Expected: FAIL on "two tools" and the following checks.

- [ ] **Step 3: Implement**

- `list_tools`:
  - `api_request` description gains one sentence: `"Find the right endpoint and its parameters first with <namespace>__api_search."` Use plain `api_search` when the namespace is empty.
  - New `api_search` description: `"Search this API's endpoint map (imported from its OpenAPI, Swagger or Postman description). Returns compact rows: op (METHOD path), summary, required params, source, verified. Pass detail="METHOD path" for one endpoint's full parameters and body. Then call <ns>__api_request."`
- `call("api_search")`:
  - Return JSON `{"results": [...]}`, or `{"endpoint": {...}}` for `detail`.
  - Limit default 10, max 30.
  - With no map, return the model text: `"No API map for this connection yet. Read the documentation at <docs_url> with a web fetch tool, or ask the owner to refresh the map on the Connections page."` Leave out the docs clause when there is no `docs_url`.
- `_limits()` returns `(RAW_READ_MAX, code_mode.CALL_RESULT_MAX)` when `tool_result_shaper.audience() == "raw"`, else `(MAX_READ, MAX_OUT)`. Import both modules inside the function, so that `http_api_mcp` stays importable without them.
- `_send(..., max_read)` takes the byte limit as a parameter.
- After the final response:
  - If `200 <= status < 300`, compute the request path relative to the base path (strip the base path prefix, keep a leading "/").
  - Call `await asyncio.to_thread(api_map.mark_verified, spec.get("key"), method, rel)` inside `try/except Exception: pass`.
- Auth: when `secrets.get("auth_style")` is empty and `spec.get("key")` is set, use `api_map.applied_auth_style(spec["key"])` if non-empty.
- Catalog, both files:
  - Add `"tool_meta": {"read": ["api_search"]}`.
  - Relabel field `docs_url` to `"Link tài liệu hoặc file OpenAPI/Postman (tuỳ chọn, để Javis tự đọc)"` / `"API docs or OpenAPI/Postman file link (optional, Javis reads it)"`.
  - Add one guide line: `"Có file OpenAPI, Swagger hoặc Postman thì Javis tự biết mọi lệnh và cách gửi key."` / `"With an OpenAPI, Swagger or Postman file, Javis learns every endpoint and how to send the key."`

- [ ] **Step 4: Run the tests**

Run: `D:\Project\Javis-OS\.venv\Scripts\python.exe tests/run.py http_api_connector` then `D:\Project\Javis-OS\.venv\Scripts\python.exe tests/run.py catalog`
Expected: all pass, including `test_catalog_guides` and `test_canh_bao_rui_ro`.

- [ ] **Step 5: Commit**

```
git add server/http_api_mcp.py system/mcp-catalog.json system/mcp-catalog.en.json tests/python/test_http_api_connector.py
git commit -m "Add api_search and full results in code mode to the custom API connector"
```

---

### Task 4: Capped gateway writes from `javis_code`

**Files:**
- Modify: `server/code_mode.py` (`DESCRIPTION` :44, `_fallback` :219, `_dispatch` :241, `run` :275, `build` :371)
- Modify: `server/mcp_hub.py` (`CODE_MODE_HINT` :449, `code_mode.build(...)` call :2435)
- Modify: `docs/16-cau-hinh-env.md` (after line 160) and `docs/en/16-env-configuration.md` (matching row)
- Test: `tests/python/test_code_mode.py` (new section after section 2)

**Interfaces:**
- Consumes: hub route entries `{"call", "conn", "tool"}` (`mcp_hub.py:2407`), `mcp_catalog.get`, `mcp_catalog.classify`, `team_gate.HUB_MODE`.
- Produces:
  - `build(route_ref: dict, scope: str, mode: str = "") -> tuple`
  - `run(route: dict, code: str, scope: str = "", mode: str = "") -> str`
  - `is_gateway_write(ent: dict, args: dict) -> bool`
  - `max_writes() -> int`: env `JAVIS_CODE_MODE_MAX_WRITES`, then settings `mcp.code_mode_max_writes`, default 10, clamped 0 to 200.
  - `writes_per_window() -> int`: env `JAVIS_CODE_MODE_WRITES_PER_10MIN`, default 30, clamped 0 to 1000; `WRITE_WINDOW_S = 600`.
  - `_window: dict[str, collections.deque]`: script write times per connection id (tests clear it).
  - `class _RunState` (dataclass) with `done: list[str]`, `failed: list[str]`, `in_flight: str`, `writes: int`.
  - `_fallback(why: str, state: "_RunState | None" = None) -> str`

- [ ] **Step 1: Write the failing tests**

Extend the fake setup in `tests/python/test_code_mode.py`:
- Add a second connection `CONN_API = {"id": "api1", "connector_id": "http-api", "namespace": "acct", "perm": "full", ...}` to `mcp_store.resolved` and `_fake_discover`, with tool `api_request`.
- `_Pool.call_tool` answers `api_request` with `json.dumps({"status": 201, "body": {"ok": True}})`, and sleeps 30 s when `args["path"] == "/slow"` (well past the 5 s wall limit used below).
- Rebuild `tools, route` after adding it. Reset `code_mode._window.clear()` between cases.

```python
out = code('print(call("acct__api_request", {"method": "POST", "path": "/orders", "body": {"a": 1}}))')
check("a gateway POST runs on a Full connection", '"status": 201' in out and any(c[0] == "api_request" and c[1].get("method") == "POST" for c in _calls), out)
check("the header lists the write", "writes: POST /orders" in out, out[:200])
out = code('call("shop__create_order", {"name": "x"})')
check("a write on any other connection is still refused", "ERROR in the script" in out and not any(c[0] == "create_order" for c in _calls), out)
os.environ["JAVIS_CODE_MODE_MAX_WRITES"] = "2"
out = code('for i in range(3):\n    call("acct__api_request", {"method": "POST", "path": "/o"})\n')
check("the third write in one run is refused", "ToolError" in out and sum(1 for c in _calls if c[1].get("method") == "POST") == 2, out)
out = code('rows = [call("acct__api_request", {"path": "/orders"}) for _ in range(5)]\nprint(len(rows))')
check("reads are not counted as writes", "5" in out.split("\n")[-1], out)
del os.environ["JAVIS_CODE_MODE_MAX_WRITES"]
os.environ["JAVIS_CODE_MODE_WRITES_PER_10MIN"] = "3"; code_mode._window.clear()
code('call("acct__api_request", {"method": "POST", "path": "/a"})\ncall("acct__api_request", {"method": "POST", "path": "/b"})')
out = code('call("acct__api_request", {"method": "POST", "path": "/c"})\ncall("acct__api_request", {"method": "POST", "path": "/d"})')
check("the 10-minute window spans runs", "ToolError" in out and sum(1 for c in _calls if c[1].get("method") == "POST") == 1, out)
del os.environ["JAVIS_CODE_MODE_WRITES_PER_10MIN"]; code_mode._window.clear()
os.environ["JAVIS_CODE_MODE_MAX_WALL_S"] = "5"
out = code('call("acct__api_request", {"method": "POST", "path": "/a"})\ncall("acct__api_request", {"method": "POST", "path": "/slow"})')
check("a timeout after writes says what was written", "POST /a" in out and "POST /slow" in out and "nothing was read or changed" not in out, out)
del os.environ["JAVIS_CODE_MODE_MAX_WALL_S"]
```

Two more cases build `code_mode.build(route, BRAIN, mode)` directly and call its entry:
- **Gated team:** with `mode=team_gate.HUB_MODE`, a POST is refused with "approval" in the text, and the pool sees no POST.
- **Read-only connection:** with `CONN_API["perm"] = "readonly"`, the POST comes back as a `ToolError` whose text is the hub's refusal, and the pool sees no POST.

- [ ] **Step 2: Run to see it fail**

Run: `D:\Project\Javis-OS\.venv\Scripts\python.exe tests/run.py code_mode -v`
Expected: FAIL on "a gateway POST runs on a Full connection".

- [ ] **Step 3: Implement**

`is_gateway_write(ent, args)` is true when all three hold:
- `mcp_catalog.get(ent["conn"]["connector_id"])` has `internal == "http_api"`;
- `ent["tool"] == "api_request"`;
- `mcp_catalog.classify(connector, "api_request", args) != "read"`.

In `_dispatch`, a call that fails `is_plain_read` but passes `is_gateway_write` goes through. The checks run in this order, and each refusal is returned as `(False, text)` without calling the tool:
1. `mode == team_gate.HUB_MODE`: refuse with "needs the owner's approval for each write; call it directly outside the script".
2. `state.writes >= max_writes()`: refuse with "write limit reached (N per run)".
3. The connection's window is full: refuse with "write limit reached for this connection (N in 10 minutes)".

Then:
- Record the label `f'{METHOD} {path without query, max 80 chars}'` in `state.in_flight`, increment `state.writes`, and append `time.time()` to `_window[conn_id]`, all BEFORE awaiting the call.
- After the call, move the label to `done`, or to `failed` when the text starts with `ERROR:`, and clear `in_flight`.

The window is a module dict of `deque` per connection id, trimmed to `WRITE_WINDOW_S`.

Changes in `run`:
- Create a `_RunState` and pass it, with `mode`, to `_dispatch`.
- On success, the header becomes `f"{TOOL} ran in {t:.1f}s, calls: {calls}."`, followed by `f" writes: {summary}."` when `state.done` is non-empty. The summary groups labels as `"POST /orders x3"`.
- Every early return (timeout, exception, ended without answer) passes `state` to `_fallback`.

`_fallback(why, state)` keeps today's exact text when there is no state or `state.writes == 0`. Otherwise it returns:

`"ERROR: javis_code stopped early (<why>). Writes already sent: <done or 'none'>. Result unknown, check on the service before retrying: <in_flight>. Do not repeat these writes blindly."`

Leave out the "Result unknown" clause when `in_flight` is empty.

`DESCRIPTION`:
- Replace `"Writes, sends and outside actions are refused."` with `"Writes are refused, except POST/PUT/PATCH/DELETE through a custom API connection's api_request when that connection has Full access (at most 10 per run by default)."`
- Change the first sentence to "READS from connected sources (and may write through a custom API connection)".

`CODE_MODE_HINT`: change "read-only Python script" to "Python script", and add "(writes only through a custom API connection with Full access)". Before editing, grep `tests/` for the old strings and update each test that pins them. `mcp_hub.py:2435` passes `mode`.

Docs: add one row per variable to both env tables, in the format of the `JAVIS_CODE_MODE_MAX_CALLS` row:
- Vietnamese: `Trần lời gọi ghi qua thẻ API tuỳ chỉnh trong một lượt javis_code` | `10` and `Trần lời gọi ghi từ script cho mỗi kết nối trong 10 phút` | `30`.
- English: the same rows in English.

- [ ] **Step 4: Run the tests**

Run: `D:\Project\Javis-OS\.venv\Scripts\python.exe tests/run.py code_mode` then `D:\Project\Javis-OS\.venv\Scripts\python.exe tests/run.py codex_text_only_code_mode` then `D:\Project\Javis-OS\.venv\Scripts\python.exe tests/run.py prompt_budget`
Expected: all pass.

- [ ] **Step 5: Commit**

```
git add server/code_mode.py server/mcp_hub.py docs/16-cau-hinh-env.md docs/en/16-env-configuration.md tests/python/test_code_mode.py
git commit -m "Let javis_code write through a custom API connection, with per-run and per-connection caps"
```

---

### Task 5: Map status and refresh on the Connections page

**Files:**
- Modify: `server/main.py` (`connect_add` :8205, new routes after `/connect/test` :8274)
- Modify: `server/mcp_catalog.py` (`public_catalog`, add one key)
- Create: `dashboard/api-map-menu.js` (the menu block, small enough to load alone in a test)
- Modify: `dashboard/console.js` (`openAccountMenu` :6742, two calls into the new file)
- Modify: `dashboard/index.html` (a `<script>` tag for the new file next to `console.js`, same `?v=` pattern as its neighbours)
- Modify: `dashboard/i18n/vi.json`, `dashboard/i18n/en.json`
- Test: `tests/python/test_api_map.py` (section C, routes) and `tests/js/test_api_map_menu.js` (new)

**Interfaces:**
- Consumes: `api_map.status`, `api_map.import_for_connection`.
- Produces:
  - `GET /connect/api-map?id=<conn_id>` returns `{"ok": True, **api_map.status(id)}`, or `{"ok": False, "error"}` for an unknown connection or a connection that is not a gateway.
  - `POST /connect/api-map/refresh {"id"}` returns the result of `import_for_connection(id, new=False)`.
  - `public_catalog()` entries gain `"api_gateway": bool` (`internal == "http_api"`).
  - `window.JavisApiMap = { html(con) -> string, wire(modal, c, deps) -> void }` in `dashboard/api-map-menu.js`:
    - `html` returns `""` unless `con && con.api_gateway`;
    - `deps = { postJson, esc, ic, WARN_ICON }` are passed in by `console.js`, so the file needs no other globals.
  - i18n keys under `cs.`:
    - `api_map_none`: "Chưa có bản đồ API" / "No API map yet"
    - `api_map_count`: "Bản đồ API: {n} lệnh ({kind}), {v} đã kiểm" / "API map: {n} endpoints ({kind}), {v} verified"
    - `api_map_key_to`: "Key gửi tới: {host}" / "Key is sent to: {host}"
    - `api_map_auth`: "Cách gửi key: {style}" / "Key format: {style}"
    - `api_map_auth_hint`: "Gợi ý từ tài liệu: {style}" / "Suggested by the docs: {style}"
    - `api_map_refresh`: "Làm mới bản đồ API" / "Refresh API map"
    - `api_map_refreshing`: "Đang đọc tài liệu API..." / "Reading the API description..."
    - `api_map_info`: the (i) text, Vietnamese then English, under 400 characters: what the map is, where it comes from, and that a refresh never changes a key format that already works.

- [ ] **Step 1: Write the failing tests**

Python routes, with `TestClient(main.app, base_url="http://127.0.0.1:7777")`, the session cookie set the way `tests/python/test_connect_*.py` does, and `mcp_store` patched to hold one `http-api` connection and one `pancake-pos` connection:
- `GET /connect/api-map?id=<gateway>` returns `ok` and the status keys.
- The same route for the non-gateway connection returns `ok: False`.
- `POST /connect/api-map/refresh` calls the patched `import_for_connection` with `new=False`.
- After `POST /connect/add` for `http-api` with `validate_connection` patched to ok, `import_for_connection` was scheduled with `new=True`.
- `mcp_catalog.public_catalog()` marks `http-api` with `api_gateway: True` and `pancake-pos` without it.

JS (`tests/js/test_api_map_menu.js`, following `tests/js/test_kho_cai_dat.js`): load `dashboard/api-map-menu.js` in the minimal DOM sandbox, stub `fetch` and the `deps`, and call `JavisApiMap.html` and `JavisApiMap.wire` for a gateway connector and for a plain one. Assert:
- the gateway HTML has a `[data-m="apimap"]` button and a `#cmMap` line;
- the plain one returns `""`;
- clicking the button posts `/connect/api-map/refresh` with the id and then renders the `api_map_count` text;
- every new key exists in both `vi.json` and `en.json`.

- [ ] **Step 2: Run to see them fail**

Run: `D:\Project\Javis-OS\.venv\Scripts\python.exe tests/run.py api_map` and `node tests/js/test_api_map_menu.js`
Expected: FAIL (404 route, missing button).

- [ ] **Step 3: Implement**

Routes:
- Both routes check that `mcp_store.get_connection(id)`'s connector has `internal == "http_api"`.
- Refresh refuses a second refresh while one for the same id is running: `{"ok": False, "busy": True}`.
- In `connect_add`, after `mcp_hub.invalidate_cache()`, when the connector is a gateway, start `api_map.import_for_connection(cid, new=True)` with the file's existing fire-and-forget helper (search `main.py` for how other routes start background coroutines and keep a reference). Do not await it.

Menu (in `dashboard/api-map-menu.js`; `openAccountMenu` puts `JavisApiMap.html(con)` first inside `.conn-menu`, and calls `JavisApiMap.wire(m, c, {...})` after the modal opens):
- When `con && con.api_gateway`, the HTML is:
  - a status line `<div class="mp-note" id="cmMap"></div>` with `JavisInfo.btn(window.t("info.more"))` and `JavisInfo.body(window.t("cs.api_map_info"))`;
  - a button `data-m="apimap"` with icon `map` and `cs.api_map_refresh`.
- On open, `fetch("/connect/api-map?id=...")` fills `#cmMap` with two lines:
  - `api_map_count`, or `api_map_none` when there is no map;
  - `api_map_key_to`, plus `api_map_auth` or `api_map_auth_hint` when `auth_style` is set (hint when `!auth_applied`).
- The button shows `api_map_refreshing`, posts the refresh, re-renders the line, and on failure shows the error with `WARN_ICON` in `#cmNote`.
- `esc()` every value that comes from the server.

- [ ] **Step 4: Run the tests and look at it**

Run: `D:\Project\Javis-OS\.venv\Scripts\python.exe tests/run.py api_map`, `node tests/js/test_api_map_menu.js`, `D:\Project\Javis-OS\.venv\Scripts\python.exe tests/run.py i18n`, `D:\Project\Javis-OS\.venv\Scripts\python.exe tests/run.py info_tip`
Expected: all pass.

Then open a sandbox Javis on port 7788 (temporary `JAVIS_STATE_DIR`, session minted with `config.new_session()`, never the owner's password). Add an `http-api` connection against a local fake API that serves an OpenAPI file, open its account menu, and check:
- the count line, the host line, refresh, and the (i) popup work;
- the layout holds at the `mobile` preset;
- then reset the size to `desktop`, stop the server and delete the temp dir.

- [ ] **Step 5: Commit**

```
git add server/main.py server/mcp_catalog.py dashboard/api-map-menu.js dashboard/console.js dashboard/index.html dashboard/i18n/vi.json dashboard/i18n/en.json tests/python/test_api_map.py tests/js/test_api_map_menu.js
git commit -m "Show the API map and a refresh button for custom API connections"
```

---

### Task 6: Changelog fragment, full check, PR

**Files:**
- Create: `changelog.d/api-gateway-map.md`

- [ ] **Step 1: Write the fragment** per `changelog.d/README.md`:
  - `bump: minor`
  - title `Custom API connections learn every endpoint, and code mode can write through them`
  - `## vi` and `## en` blocks, each with the same `###` groups and 2 or 3 bullets written for a phone reader (what the owner sees, no file names).
- [ ] **Step 2: Check it:** `D:\Project\Javis-OS\.venv\Scripts\python.exe tools/release.py check`. Expected: OK.
- [ ] **Step 3: Static scans and the whole suite (background, several minutes):** `D:\Project\Javis-OS\.venv\Scripts\python.exe tests/run.py --jobs 4 --known tests/known_failures.json`. Expected last line: `RELEASE CHECK: OK`. Judge any red against a clean worktree of `main` before blaming this branch.
- [ ] **Step 4: Commit, push the branch, open the PR** (English title without a version number, English body with what changed, how it was tested, and the spec link). End the body with the attribution line. Then follow `docs/quy-uoc-dev.md`: wait for CI and `Claude review` to be green before merging.

```
git add changelog.d/api-gateway-map.md
git commit -m "Add changelog fragment for the API gateway map"
```
