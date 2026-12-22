"""javis_code: a read-only script that chains connection reads and returns only what it prints.

    python tests/run.py code_mode

What must hold, whatever the script says:
  - a script reaches connection tools only through call(), and only declared reads get through, plus writes through
    a custom API connection's api_request when that connection has Full access, capped per run and per connection;
  - every call goes through the tool's guarded route, and the raw result never reaches the model;
  - the script cannot read files, open sockets, start processes, import outside the allowlist or see keys;
  - calls, time and the answer are bounded; a broken script answers with its error, never a crash;
  - switched off or for a customer bot, the tool is absent.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import tempfile

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-code-mode-"))
os.environ["JAVIS_SECRET_FOR_TEST"] = "sk-should-never-leak"

import code_mode  # noqa: E402
import config  # noqa: E402
import team_gate  # noqa: E402
import mcp_catalog  # noqa: E402
import mcp_client  # noqa: E402
import mcp_hub  # noqa: E402
import mcp_store  # noqa: E402

_fails = []


def check(name, cond, extra=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or extra is None else f"  [{extra}]"))
    if not cond:
        _fails.append(name)


def run(coro):
    return asyncio.run(coro)


# ============================================================
# A fake shop: two read tools, one write tool
# ============================================================
_calls = []
ORDERS = {1: [{"id": 1, "customer": "c1", "total": 100}, {"id": 2, "customer": "c2", "total": 250}],
          2: [{"id": 3, "customer": "c1", "total": 50}], 3: []}
CUSTOMERS = {"c1": {"name": "An", "city": "Hanoi"}, "c2": {"name": "Binh", "city": "Hue"}}


class _Pool:
    async def call_tool(self, spec, tool, args):
        _calls.append((tool, dict(args or {})))
        if tool == "api_request":
            if (args or {}).get("path") == "/slow":
                await asyncio.sleep(30)            # far past the 5 s wall used below
            return json.dumps({"status": 201, "body": {"ok": True}})
        if tool == "list_orders":
            n = int((args or {}).get("page") or 1)
            return json.dumps({"data": ORDERS.get(n, []), "page": n, "total_pages": 2})
        if tool == "get_customer":
            c = CUSTOMERS.get((args or {}).get("id"))
            return json.dumps(c) if c else "ERROR: customer not found"
        if tool == "get_big":
            return "x" * (code_mode.CALL_RESULT_MAX + 10)
        if tool == "create_order":
            return json.dumps({"created": True})
        return "OK"


CONN = {"id": "shop1", "connector_id": "custom-test-shop", "label": "Shop", "slug": "shop", "namespace": "shop",
        "perm": "full", "deny_tools": []}
TOOLS = [("list_orders", {"page": {"type": "integer"}}), ("get_customer", {"id": {"type": "string"}}),
         ("get_big", {}), ("create_order", {"name": {"type": "string"}})]
# A custom API connection (the http-api card): one gateway tool whose method decides read or write.
CONN_API = {"id": "api1", "connector_id": "http-api", "label": "Accounting API", "slug": "acct", "namespace": "acct",
            "perm": "full", "deny_tools": []}
API_TOOLS = [("api_request", {"method": {"type": "string"}, "path": {"type": "string"}, "body": {}})]


async def _fake_discover(conns, bo_qua=None):
    tools, route = [], {}
    for conn, table in ((CONN, TOOLS), (CONN_API, API_TOOLS)):
        ns = conn["namespace"]
        spec = {"transport": "http", "url": f"https://{ns}.test/mcp", "headers": {}}
        for name, props in table:
            fn = f"{ns}__{name}"
            route[fn] = {"spec": spec, "tool": name, "conn": dict(conn)}
            tools.append({"fn": fn, "server": ns, "name": name, "description": name.replace("_", " "),
                          "schema": {"type": "object", "properties": props}, "conn_id": conn["id"],
                          "connector_id": conn["connector_id"], "namespace": ns, "label": conn["label"]})
    return tools, route


_real_get = mcp_catalog.get
SHOP = {"id": "custom-test-shop", "name": "Shop", "tool_meta": {"read": ["list_*", "get_*"], "write": ["create_*"]}}
mcp_catalog.get = lambda cid: SHOP if cid == "custom-test-shop" else _real_get(cid)
mcp_store.resolved = lambda enabled_only=True: [dict(c, transport="http", url=f"https://{c['namespace']}.test/mcp",
                                                        headers={}, env={}) for c in (CONN, CONN_API)]
mcp_client.discover_resolved = _fake_discover
mcp_client.pool = _Pool()
mcp_hub._builtin_tools = lambda *a, **k: ([], {})
_settings = {"mcp": {"lazy_tools": "off"}}
config.read_settings = lambda: json.loads(json.dumps(_settings))
mcp_hub._cache.clear()
BRAIN = tempfile.mkdtemp(prefix="code-brain-")

tools, route = run(mcp_hub.discover_all("full", vault_root=BRAIN, include_plugins=False, force_refresh=True))
names = {t["fn"] for t in tools}
check("an owner with a connected source gets javis_code", "javis_code" in names, sorted(names))


def code(src):
    _calls.clear()
    return run(mcp_client.call_route(route, "javis_code", {"code": src}))


# ============================================================
# 1. Chaining reads, only the printed result comes back
# ============================================================
out = code("""
by_city = {}
page = 1
while True:
    rows = call("shop__list_orders", {"page": page})["data"]
    if not rows:
        break
    for o in rows:
        c = call("shop__get_customer", {"id": o["customer"]})
        by_city[c["city"]] = by_city.get(c["city"], 0) + o["total"]
    page += 1
print(json.dumps(by_city, sort_keys=True))
""")
check("a script pages, looks up each item, joins and prints only the answer",
      '{"Hanoi": 150, "Hue": 250}' in out and "customer" not in out.split("\n", 2)[-1], out)
check("the header names the calls it made", "shop__list_orders x3" in out and "shop__get_customer x3" in out, out[:200])
check("every call really went through the connection", [c[0] for c in _calls].count("list_orders") == 3, _calls)

# ============================================================
# 2. Read only: writes and unknown tools are refused inside the script
# ============================================================
out = code("""
try:
    call("shop__create_order", {"name": "x"})
    print("WROTE")
except ToolError as e:
    print("refused:", e)
""")
check("a write tool is refused and never reaches the shop",
      "refused:" in out and "WROTE" not in out and not any(c[0] == "create_order" for c in _calls), out)
out = code('call("javis_code", {"code": "print(1)"})')
check("a script cannot start another script", "ERROR in the script" in out and "no tool named" in out, out)
out = code('call("shop__get_customer", {"id": "nobody"})')
check("a tool error raises ToolError with the tool's text", "ToolError" in out and "customer not found" in out, out)
out = code('call("shop__get_big")')
check("an oversized result is refused with advice, not passed whole", "more than a script may take" in out, out[:300])

# ============================================================
# 2b. Writes through a custom API connection: Full access only, capped, honest when cut short
# ============================================================
code_mode._window.clear()
out = code('print(json.dumps(call("acct__api_request", {"method": "POST", "path": "/orders", "body": {"a": 1}})))')
check("a gateway POST runs on a Full connection",
      '"status": 201' in out and any(c[0] == "api_request" and c[1].get("method") == "POST" for c in _calls), out)
check("the header lists the write", "writes: POST /orders" in out, out[:200])
out = code('call("acct__api_request", {"method": "post", "path": "/orders?draft=1"})\n'
           'call("acct__api_request", {"method": "POST", "path": "/orders"})\nprint("ok")')
check("writes to one endpoint are grouped, the query left out", "writes: POST /orders x2" in out, out[:200])
out = code('call("shop__create_order", {"name": "x"})')
check("a write on any other connection is still refused",
      "ERROR in the script" in out and not any(c[0] == "create_order" for c in _calls), out)
os.environ["JAVIS_CODE_MODE_MAX_WRITES"] = "2"
code_mode._window.clear()
out = code('for i in range(3):\n    call("acct__api_request", {"method": "POST", "path": "/o"})\n')
check("the third write in one run is refused",
      "ToolError" in out and "write limit" in out and sum(1 for c in _calls if c[1].get("method") == "POST") == 2, out)
out = code('rows = [call("acct__api_request", {"path": "/orders"}) for _ in range(5)]\nprint(len(rows))')
check("reads are not counted as writes", out.rstrip().endswith("5") and "writes:" not in out, out)
os.environ["JAVIS_CODE_MODE_MAX_WRITES"] = "0"
out = code('call("acct__api_request", {"method": "DELETE", "path": "/orders/1"})')
check("a limit of 0 turns script writes off", "ToolError" in out and not any(c[1].get("method") == "DELETE"
                                                                            for c in _calls), out)
del os.environ["JAVIS_CODE_MODE_MAX_WRITES"]
check("the per-run limit defaults to 10", code_mode.max_writes() == 10)
os.environ["JAVIS_CODE_MODE_WRITES_PER_10MIN"] = "3"
code_mode._window.clear()
code('call("acct__api_request", {"method": "POST", "path": "/a"})\ncall("acct__api_request", {"method": "POST", "path": "/b"})')
out = code('call("acct__api_request", {"method": "POST", "path": "/c"})\n'
           'call("acct__api_request", {"method": "POST", "path": "/d"})')
check("the 10-minute window spans runs",
      "ToolError" in out and "10 minutes" in out and sum(1 for c in _calls if c[1].get("method") == "POST") == 1, out)
del os.environ["JAVIS_CODE_MODE_WRITES_PER_10MIN"]
code_mode._window.clear()
os.environ["JAVIS_CODE_MODE_MAX_WALL_S"] = "5"
out = code('call("acct__api_request", {"method": "POST", "path": "/a"})\n'
           'call("acct__api_request", {"method": "POST", "path": "/slow"})')
check("a timeout after writes says what was written",
      "POST /a" in out and "POST /slow" in out and "nothing was read or changed" not in out
      and "Do not repeat" in out, out)
del os.environ["JAVIS_CODE_MODE_MAX_WALL_S"]
code_mode._window.clear()
_c_spec, c_entry = code_mode.build(route, BRAIN, team_gate.HUB_MODE)
_calls.clear()
out = run(c_entry["call"]({"code": 'call("acct__api_request", {"method": "POST", "path": "/x"})'}))
check("a gated Team step may not write from a script",
      "approval" in out and not any(c[1].get("method") == "POST" for c in _calls), out)
CONN_API["perm"] = "readonly"
mcp_hub._cache.clear()
tools_ro, route_ro = run(mcp_hub.discover_all("full", vault_root=BRAIN, include_plugins=False, force_refresh=True))
_calls.clear()
out = run(mcp_client.call_route(route_ro, "javis_code", {"code": 'call("acct__api_request", {"method": "POST", '
                                                                 '"path": "/x"})'}))
check("a read-only connection: the hub's own refusal reaches the script",
      "ToolError" in out and not any(c[1].get("method") == "POST" for c in _calls), out)
out = run(mcp_client.call_route(route_ro, "javis_code", {"code": 'print(json.dumps(call("acct__api_request", {"path": "/x"})))'}))
check("a read-only connection still reads", '"status": 201' in out, out)
os.environ["JAVIS_CODE_MODE_WRITES_PER_10MIN"] = "2"
code_mode._window.clear()
for _ in range(3):
    run(mcp_client.call_route(route_ro, "javis_code", {"code": 'call("acct__api_request", {"method": "POST", '
                                                               '"path": "/x"})'}))
check("writes the hub refuses leave the connection's 10-minute window free", not code_mode._window.get("api1"),
      list(code_mode._window.get("api1") or []))
CONN_API["perm"] = "full"
mcp_hub._cache.clear()
out = code('call("acct__api_request", {"method": "POST", "path": "/after"})\nprint("sent")')
check("after refused attempts, a write on a Full connection still goes out",
      "sent" in out and any(c[1].get("path") == "/after" for c in _calls), out)
del os.environ["JAVIS_CODE_MODE_WRITES_PER_10MIN"]
code_mode._window.clear()
os.environ["JAVIS_CODE_MODE_MAX_WRITES"] = "1"
_calls.clear()
answers = [run(code_mode._dispatch(route, "acct__api_request", {"method": "POST", "path": "/no-run"}))
           for _ in range(3)]
check("a call outside a script run gets no write budget of its own",
      not any(c[1].get("path") == "/no-run" for c in _calls)
      and all(ok is False and "only inside" in text for ok, text in answers), (answers, _calls))
del os.environ["JAVIS_CODE_MODE_MAX_WRITES"]
code_mode._window.clear()
check("the description tells the model about gateway writes",
      "custom API connection" in code_mode.DESCRIPTION and "Full access" in code_mode.DESCRIPTION)

# ============================================================
# 3. Isolation
# ============================================================
for label, src in [
        ("reading a file", 'print(open("/etc/passwd").read())'),
        ("importing os", "import os\nprint(os.listdir('/'))"),
        ("importing subprocess", "import subprocess\nprint(subprocess.run(['id']))"),
        ("importing socket", "import socket\nprint(socket.socket())"),
        ("escaping through object subclasses",
         "w = [c for c in ().__class__.__base__.__subclasses__() if c.__name__ == '_wrap_close']\n"
         "print(w[0].__init__.__globals__['system']('id') if w else 'NO_WRAP')"),
        ("escaping to the real open through a module",
         "import json\nprint(json.decoder.__builtins__['open']('/etc/hostname').read())")]:
    out = code(src)
    check(f"isolation: {label} is refused", "ERROR in the script" in out and "root:" not in out
          and "uid=" not in out, out[:400])
out = code("import json\nprint(sorted(k for k in json.decoder.__builtins__.get('__import__')('os').environ))")
check("isolation: the script sees no keys from the server's environment", "JAVIS_SECRET_FOR_TEST" not in out, out[:300])
out = code("import math, statistics, datetime, collections, re\n"
           "print(statistics.mean([1, 2, 3]), math.sqrt(16), collections.Counter('aab')['a'])")
check("the allowed standard modules work", "2 4.0 2" in out, out)

# 2026-12-22: the guard decides with nothing the script can reach. A script gets the child's own names through any
# function it is handed, so changing them must not open a file, a module or a second way to run code.
_dummy = os.path.join(tempfile.mkdtemp(prefix="code-dummy-"), "dummy.txt")
with open(_dummy, "w", encoding="utf-8") as _f:
    _f.write("DUMMY-CONTENT")
TRY = "def attempt(name, fn):\n    try:\n        fn()\n        print('OPEN', name)\n" \
      "    except BaseException:\n        print('refused', name)\ng = call.__globals__\n"
out = code(TRY + f"""
for name in [n for n in g if n.isupper() or n.startswith('_')]:
    if isinstance(g[name], (tuple, list, set, frozenset)):
        g[name] = ('os', 'subprocess', 'socket', '_ctypes')
attempt('file', lambda: g['builtins'].open({_dummy!r}).read())
attempt('module', lambda: g['_real_import']('subprocess'))
attempt('gc', lambda: g['_real_import']('gc').get_objects())
attempt('thread', lambda: g['sys'].modules['_thread'].start_new_thread(len, ('',)))
attempt('trace', lambda: g['sys'].settrace(None))
attempt('code', lambda: attempt.__code__.replace(co_name='x'))
print('hook name', '_audit' in g)
""")
check("changing the child's names opens nothing", "OPEN" not in out and out.count("refused") == 6, out)
check("the guard itself has no name to reach", "hook name False" in out, out)
out = code(TRY + f"g['builtins'].any = lambda *a: True\nattempt('file', lambda: g['builtins'].open({_dummy!r}).read())\n")
check("changing a builtin opens nothing", "OPEN" not in out and "DUMMY" not in out, out)
out = code("""
import dataclasses, enum, typing, collections, decimal, datetime
@dataclasses.dataclass(order=True)
class A:
    n: int = 1
class E(enum.Enum):
    X = 1
print(max(A(1), A(3)).n, E.X.name, typing.NamedTuple('N', [('a', int)])(4).a, collections.Counter('aab')['a'])
print(datetime.datetime.strptime('2026-01-02', '%Y-%m-%d').date(), decimal.Decimal('1.1') + 1)
""")
check("ordinary classes and date parsing still work", "3 X 4 2" in out and "2026-01-02 2.1" in out, out)

# ============================================================
# 4. Bounds and errors
# ============================================================
os.environ["JAVIS_CODE_MODE_MAX_CALLS"] = "3"
out = code("for i in range(10):\n    call('shop__list_orders', {'page': 1})")
check("calls are capped per run", "call limit reached (3 calls per run)" in out and len(_calls) == 3, out)
out = code("g = call.__globals__\nfor i in range(10):\n    g['_calls'][0] = 0\n    try:\n        "
           "call('shop__list_orders', {'page': 1})\n    except Exception:\n        pass")
check("the call cap holds when the script resets its own count", len(_calls) == 3, len(_calls))
del os.environ["JAVIS_CODE_MODE_MAX_CALLS"]
os.environ["JAVIS_CODE_MODE_MAX_WALL_S"] = "5"
out = code("while True:\n    pass")
check("a script that never ends is stopped", out.startswith("ERROR:") and ("seconds" in out or "limit" in out), out)
del os.environ["JAVIS_CODE_MODE_MAX_WALL_S"]
out = code("x = 1 / 0")
check("a broken script answers with its own error line", "ZeroDivisionError" in out and "line 1" in out, out)
out = code("x = 1")
check("a script that prints nothing is told so", "printed nothing" in out, out)
out = code("print('row ' * 5000)")
check("a long answer is stored and shown as a view", len(out) < code_mode.ANSWER_CHARS + 2000 and "tr_" in out, len(out))
check("empty code is refused before any process starts", code("   ").startswith("ERROR:"))

# ============================================================
# 5. Who gets it
# ============================================================
tools_b, route_b = run(mcp_hub.discover_all("full", vault_root=BRAIN, include_plugins=False, force_refresh=True,
                                            for_bot=True))
check("a customer bot never gets javis_code", "javis_code" not in {t["fn"] for t in tools_b} and "javis_code" not in route_b)
_settings["mcp"]["code_mode"] = False
mcp_hub._cache.clear()
tools_off, _ = run(mcp_hub.discover_all("full", vault_root=BRAIN, include_plugins=False, force_refresh=True))
check("switched off in settings, it is absent", "javis_code" not in {t["fn"] for t in tools_off})
_settings["mcp"]["code_mode"] = True
_settings["mcp"]["lazy_tools"] = "on"
mcp_hub._cache.clear()
tools_l, route_l = run(mcp_hub.discover_all("full", vault_root=BRAIN, include_plugins=False, force_refresh=True))
search = next(t for t in tools_l if t["fn"] == mcp_hub._LAZY_SEARCH)
check("behind the tool search it costs one short line per turn",
      "javis_code" not in {t["fn"] for t in tools_l} and "javis_code(code)" in search["description"]
      and len(mcp_hub.CODE_MODE_HINT.format(run=mcp_hub._LAZY_RUN)) < 160)
out = run(mcp_client.call_route(route_l, mcp_hub._LAZY_RUN, {
    "name": "javis_code", "args": {"code": "print(len(call('shop__list_orders', {'page': 1})['data']))"}}))
check("through javis_run_tool it runs against the full route", out.rstrip().endswith("2"), out)

print()
print(f"{len(_fails)} failed" if _fails else "all passed")
raise SystemExit(1 if _fails else 0)
