"""An account that is not the owner uses a connection only as far as it was granted.

    python tests/run.py account_connections      (no network)

Every hub call ran with the owner's reach: a connection had one level (Read only, Draft writes, Full access) for the whole
install, and the mode of a call came from a header the caller wrote. With accounts besides the owner's that would
hand each of them every connection the owner has.

Contract:
1. access.connection_level: the owner holds "full"; another account holds the highest level the permission provider
   says yes to, and nothing with no provider, a broken provider, or once the account is locked.
2. The hub's list for an account that is not the owner has only the connections it was granted, each capped at the
   granted level and never above the connection's own. A connection not granted is not there at all: no tool, no
   hidden-tool note, no line in javis_connections. The owner's list, and its cache, are untouched.
3. A tool nothing declares counts as a write for such an account, so Read only never runs it.
4. Every call is checked again when it runs: a level taken back, a grant removed or an account locked after the
   list was built is refused, and nothing reaches the connection.
5. Who the call is for comes from the turn the server bound, never from a header. Only the key of a turn that runs
   for such an account opens the hub, for that turn; a made-up key, the owner's turn key and a customer bot's open
   nothing.
6. Until reminders, loops and team jobs record who made them, such an account gets no plugin tool (in the list or
   at the call) and none of the owner-only tools: what they create would later run with the owner's reach. A turn
   stamped with nobody holds no connection.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import tempfile
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-account-connections-")
BRAIN = Path(tempfile.mkdtemp(prefix="javis-account-connections-brain-"))

import access               # noqa: E402
import accounts             # noqa: E402
import config as c          # noqa: E402
import identity             # noqa: E402
import mcp_catalog          # noqa: E402
import mcp_client           # noqa: E402
import mcp_hub              # noqa: E402
import mcp_store            # noqa: E402
import turn_context         # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:300]}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau-chu-1")))}
c.write_settings(cfg)
accounts.create("lan", "Lan")
accounts.create("minh", "Minh")

# ---- three connections and what they serve ----
CATALOG = {"shop": {"name": "Shop", "tool_meta": {"read": ["list_*"], "write": ["update_*"], "danger": ["create_order"]}}}
_real_get = mcp_catalog.get
mcp_catalog.get = lambda cid: CATALOG.get(cid) or _real_get(cid)

CONNS = [
    {"id": "c-shop", "namespace": "shop", "slug": "shop", "label": "Shop", "connector_id": "shop", "perm": "full",
     "enabled": True},
    {"id": "c-mail", "namespace": "mail", "slug": "mail", "label": "Mail", "connector_id": "custom-mail",
     "perm": "safe", "enabled": True},
    {"id": "c-bank", "namespace": "bank", "slug": "bank", "label": "Bank", "connector_id": "custom-bank",
     "perm": "full", "enabled": True},
]
TOOLS = {"c-shop": ["list_orders", "update_note", "create_order", "lookup_stock"],
         "c-mail": ["fetch_inbox", "send_mail"],
         "c-bank": ["list_accounts"]}
RAN = []


async def fake_discover(conns, bo_qua=None):
    tools, route = [], {}
    for conn in conns:
        for tool in TOOLS[conn["id"]]:
            fn = f"{conn['namespace']}__{tool}"
            tools.append({"fn": fn, "name": tool, "namespace": conn["namespace"], "label": conn["label"],
                          "description": tool, "schema": {"type": "object", "properties": {}}})
            route[fn] = {"conn": conn, "tool": tool, "spec": {"transport": "http", "url": "http://invalid/" + conn["id"]}}
    return tools, route


async def fake_call_route(route, name, args):
    entry = route[name]
    if "call" in entry:
        return await entry["call"](args)
    RAN.append(name)
    return f"ran:{name}"


mcp_client.discover_resolved = fake_discover
mcp_client.call_route = fake_call_route
mcp_store.resolved = lambda enabled_only=True: [dict(x) for x in CONNS]
mcp_store.list_connections = lambda: [dict(x) for x in CONNS]

# ---- the provider: a grant table, the way a user-management plugin would keep one ----
GRANTS = {("lan", "c-shop"): "readonly", ("lan", "c-mail"): "full"}
ASKED = []
RANK = mcp_catalog.PERM_RANK


def provider(q):
    ASKED.append(dict(q))
    if q.get("kind") != "connection":
        return False
    got = GRANTS.get((q["user_id"], q["connection"]))
    return bool(got) and RANK[got] >= RANK[q["level"]]


# 1. The level an account holds
check("with no provider another account holds nothing", access.connection_level("lan", "c-shop") == "")
check("the owner holds full with no provider", access.connection_level("owner", "c-shop") == "full")
access.set_provider(provider, "test-team")
check("the highest level the provider grants", access.connection_level("lan", "c-shop") == "readonly"
      and access.connection_level("lan", "c-mail") == "full")
check("nothing for a connection not granted", access.connection_level("lan", "c-bank") == "")
check("nothing for an account with no grant", access.connection_level("minh", "c-shop") == "")
check("nothing for nobody or a bad id", access.connection_level("", "c-shop") == ""
      and access.connection_level("../x", "c-shop") == "" and access.connection_level("lan", "") == "")
q = next(x for x in ASKED if x.get("connection") == "c-shop")
check("the provider is asked the usual question, with the connection and a level",
      q["need"] == access.MEMBER and q["kind"] == "connection" and q["user_id"] == "lan"
      and q["level"] in access.LEVELS and q["version"] == access.QUESTION_VERSION, q)
ASKED.clear()
check("the owner is never put to the provider", access.connection_level("owner", "c-bank") == "full" and not ASKED)
access.clear_provider()
access.set_provider(lambda q: 1 / 0, "test-team")
check("a provider that raises grants nothing", access.connection_level("lan", "c-mail") == "")
access.clear_provider()
access.set_provider(lambda q: "full", "test-team")
check("only a plain yes counts", access.connection_level("lan", "c-mail") == "")
access.clear_provider()
access.set_provider(provider, "test-team")
accounts.set_status("lan", accounts.LOCKED)
check("a locked account holds nothing", access.connection_level("lan", "c-mail") == "")
accounts.set_status("lan", accounts.ACTIVE)
check("stricter picks the lower level",
      mcp_catalog.stricter("full", "readonly") == "readonly" and mcp_catalog.stricter("safe", "full") == "safe"
      and mcp_catalog.stricter("odd", "safe") == "safe")
check("an undeclared tool is a read unless the caller says otherwise",
      mcp_catalog.classify(None, "lookup_stock") == "read" and mcp_catalog.classify(None, "lookup_stock", None, "write") == "write"
      and mcp_catalog.classify(CATALOG["shop"], "list_orders", None, "write") == "read"
      and mcp_catalog.classify(None, "send_mail", None, "write") == "write")


# ---- turns ----

def turn_for(user_id, **kw):
    turn = turn_context.make("web", session_id="s-" + (user_id or "none"), la_chu=(user_id == "owner"), **kw)
    return identity.stamp_turn(turn, identity.user(user_id, "session")) if user_id else turn


async def as_user(user_id, work):
    tok = turn_context.bind(turn_for(user_id))
    try:
        return await work()
    finally:
        turn_context.reset(tok)


async def listing(mode="full"):
    tools, route = await mcp_hub.discover_all(mode, vault_root=str(BRAIN), force_lazy=False)
    names = {fn for fn, ent in route.items() if ent.get("conn")}
    full = next((ent.get("full_route") for ent in route.values() if ent.get("full_route")), None) or {}
    names |= {fn for fn, ent in full.items() if ent.get("conn")}
    return names, route, full


def entry(route, full, fn):
    return route.get(fn) or full.get(fn)


async def main():
    # 2. The list
    owner_all, o_route, o_full = await listing()
    every = {f"{conn['namespace']}__{t}" for conn in CONNS for t in TOOLS[conn["id"]]}
    check("with no turn the list is the owner's: every tool of every connection", owner_all == every, owner_all)
    got, _, _ = await as_user("owner", listing)
    check("the owner's turn sees the same", got == every, got)
    lan_all, l_route, l_full = await as_user("lan", listing)
    check("another account sees only what it was granted, at its level",
          lan_all == {"shop__list_orders", "mail__fetch_inbox", "mail__send_mail"}, lan_all)
    check("nothing of a connection it was not granted", not any(n.startswith("bank__") for n in lan_all))
    check("its level never lifts the connection's own: Mail stays at Draft writes",
          entry(l_route, l_full, "mail__send_mail")["effect"] == "write")
    minh_all, _, _ = await as_user("minh", listing)
    check("an account with no grant sees no connection", minh_all == set(), minh_all)
    again, _, _ = await listing()
    check("the owner's list is not replaced by another account's", again == every, again)
    nobody_all, _, _ = await as_user("", listing)
    check("a turn that names no account (a customer bot's) keeps the rules it had", nobody_all == every, nobody_all)
    def plugin_names(route, full):
        return {fn for fn, ent in {**full, **route}.items() if ent.get("source_type") == "plugin"}
    owner_plugins = plugin_names(o_route, o_full)
    check("the owner's list has plugin tools (javis_schedule among them)", "javis_schedule" in owner_plugins, owner_plugins)
    check("an account's list has no plugin tool", plugin_names(l_route, l_full) == set(), plugin_names(l_route, l_full))
    check("nor an owner-only tool", not (set(l_route) | set(l_full)) & mcp_hub.OWNER_ONLY_TOOLS)
    sched = entry(o_route, o_full, "javis_schedule")
    out = await as_user("lan", lambda: sched["call"]({"op": "list"}))
    check("a plugin tool reached some other way is refused at the call for such an account",
          str(out).startswith("ERROR") and "javis_schedule" in str(out), out)

    def nobody_turn():
        return identity.stamp_turn(turn_context.make("web", session_id="s-x", la_chu=True), identity.NOBODY)
    check("a turn stamped with nobody is not read as the owner's", identity.turn_account(nobody_turn()) == identity.NO_ACCOUNT)
    tok = turn_context.bind(nobody_turn())
    try:
        no_all, _, _ = await listing()
        out = await entry(o_route, o_full, "shop__list_orders")["call"]({})
    finally:
        turn_context.reset(tok)
    check("and holds no connection, in the list or at the call", no_all == set() and str(out).startswith("ERROR"),
          (no_all, out))
    lan_read, _, _ = await as_user("lan", lambda: listing("suggest"))
    check("the mode of the turn still caps on top", lan_read == {"shop__list_orders"}, lan_read)

    # javis_connections
    async def connections():
        _, route, full = await listing()
        return json.loads(await entry(route, full, "javis_connections")["call"]({}))
    seen = await as_user("lan", connections)
    labels = {x.get("label"): x for x in seen if x.get("label")}
    check("javis_connections names only the granted connections", set(labels) == {"Shop", "Mail"}, seen)
    check("with the level this account holds", labels["Shop"]["perm"] == "readonly" and labels["Mail"]["perm"] == "safe", labels)
    check("and the tools its level hides", "update_note" in (labels["Shop"].get("tool_bi_an_do_quyen") or []), labels["Shop"])
    seen = await connections()
    check("the owner still hears of every connection", {x.get("label") for x in seen} >= {"Shop", "Mail", "Bank"}, seen)

    # 3 and 4. The call
    async def call(route, full, fn, args=None):
        RAN.clear()
        out = await entry(route, full, fn)["call"](args or {})
        return str(out), list(RAN)

    out, ran = await as_user("lan", lambda: call(l_route, l_full, "shop__list_orders"))
    check("a granted read runs", ran == ["shop__list_orders"], out)
    out, ran = await as_user("lan", lambda: call(l_route, l_full, "mail__send_mail"))
    check("a write runs on a connection granted at full and set to Draft writes", ran == ["mail__send_mail"], out)
    # the owner's route entries hold every tool: calling them as Lan is what a stale or borrowed list would do
    out, ran = await as_user("lan", lambda: call(o_route, o_full, "shop__update_note"))
    check("a write above the granted level is refused", out.startswith("ERROR:") and ran == [], out)
    out, ran = await as_user("lan", lambda: call(o_route, o_full, "shop__create_order"))
    check("an outside action above the granted level is refused", out.startswith("ERROR:") and ran == [], out)
    out, ran = await as_user("lan", lambda: call(o_route, o_full, "shop__lookup_stock"))
    check("a tool nothing declares is a write for this account: Read only refuses it",
          out.startswith("ERROR:") and ran == [], out)
    out, ran = await call(o_route, o_full, "shop__lookup_stock")
    check("the owner runs the same tool as before", ran == ["shop__lookup_stock"], out)
    out, ran = await as_user("lan", lambda: call(o_route, o_full, "bank__list_accounts"))
    check("a connection not granted is refused even for a read", out.startswith("ERROR:") and ran == [], out)
    out, ran = await as_user("minh", lambda: call(l_route, l_full, "shop__list_orders"))
    check("one account's list gives another account nothing", out.startswith("ERROR:") and ran == [], out)

    GRANTS[("lan", "c-mail")] = "readonly"
    out, ran = await as_user("lan", lambda: call(l_route, l_full, "mail__send_mail"))
    check("a level taken back holds on the next call, with the old list", out.startswith("ERROR:") and ran == [], out)
    del GRANTS[("lan", "c-shop")]
    out, ran = await as_user("lan", lambda: call(l_route, l_full, "shop__list_orders"))
    check("a grant removed holds on the next call", out.startswith("ERROR:") and ran == [], out)
    GRANTS[("lan", "c-shop")] = "readonly"
    accounts.set_status("lan", accounts.LOCKED)
    out, ran = await as_user("lan", lambda: call(l_route, l_full, "shop__list_orders"))
    check("a locked account's running turn calls nothing more", out.startswith("ERROR:") and ran == [], out)
    accounts.set_status("lan", accounts.ACTIVE)
    access.clear_provider()
    out, ran = await as_user("lan", lambda: call(l_route, l_full, "shop__list_orders"))
    check("with the provider gone nothing is granted", out.startswith("ERROR:") and ran == [], out)
    out, ran = await call(o_route, o_full, "bank__list_accounts")
    check("while the owner carries on", ran == ["bank__list_accounts"], out)
    access.set_provider(provider, "test-team")
    out, ran = await as_user("lan", lambda: call(l_route, l_full, "shop__list_orders"))
    check("and the grant is back when the provider is", ran == ["shop__list_orders"], out)

    audit = [json.loads(x) for x in mcp_hub._AUDIT_PATH.read_text(encoding="utf-8").splitlines()]
    check("the audit names the account behind a call that was not the owner's",
          any(r.get("user_id") == "lan" and r["ok"] for r in audit)
          and any(r.get("user_id") == "lan" and not r["ok"] for r in audit))
    check("and stores nothing new for the owner's", all("user_id" not in r for r in audit if r["tool"] == "lookup_stock" and r["ok"]))

    # 5. Over HTTP: who it is comes from the turn the server bound
    class Request:
        def __init__(self, headers, body):
            self.headers = {k.lower(): v for k, v in headers.items()}
            self._body = body
            self.client = type("C", (), {"host": "127.0.0.1"})()
            self.url = type("U", (), {"path": "/hub/mcp"})()

        async def json(self):
            return self._body

        async def body(self):
            return json.dumps(self._body).encode()

    SENT = []       # each call differs, so a CLI turn's "same result as before" shortcut never answers for it

    async def http_tools(headers):
        SENT.append(1)
        headers = {"X-Javis-Vault": str(BRAIN), **headers}
        # The owner's long list puts javis_connections behind javis_run_tool; an account's short one lists it.
        for params in ({"name": "javis_run_tool", "arguments": {"name": "javis_connections", "args": {"n": len(SENT)}}},
                       {"name": "javis_connections", "arguments": {"n": len(SENT)}}):
            resp = await mcp_hub.handle_http(Request(headers, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                                               "params": params}))
            if resp.status_code != 200:
                return resp.status_code
            if "result" in json.loads(resp.body):
                break
        text = json.loads(resp.body)["result"]["content"][0]["text"]
        return {x.get("label") for x in json.loads(text[text.index("["):text.rindex("]") + 1]) if x.get("label")}

    token = mcp_hub.hub_token()
    got = await http_tools({"Authorization": f"Bearer {token}"})
    check("the install's token with no turn is the owner", isinstance(got, set) and got >= {"Shop", "Mail", "Bank"}, got)
    check("no token opens nothing", await http_tools({}) == 401)
    check("a made-up key opens nothing", await http_tools({"Authorization": "Bearer not-a-key"}) == 401)

    tok = turn_context.bind(turn_for("lan"))
    try:
        key = turn_context.issue_key()
    finally:
        pass
    got = await http_tools({"Authorization": f"Bearer {key}"})
    check("a turn's own key opens the hub as the account of that turn", got == {"Shop", "Mail"}, got)
    got = await http_tools({"Authorization": f"Bearer {key}", "X-Javis-Mode": "full",
                            turn_context.HEADER: "something-else"})
    check("no header widens it", got == {"Shop", "Mail"}, got)
    got = await http_tools({"Authorization": f"Bearer {token}", turn_context.HEADER: key})
    check("the install's token with that turn's key is still that account", got == {"Shop", "Mail"}, got)
    turn_context.reset(tok)
    check("the key dies with the turn", await http_tools({"Authorization": f"Bearer {key}"}) == 401)
    for who, label in (("owner", "the owner's turn key"), ("", "a customer bot's turn key")):
        tok = turn_context.bind(turn_for(who))
        other = turn_context.issue_key()
        check(f"{label} alone opens nothing", await http_tools({"Authorization": f"Bearer {other}"}) == 401)
        turn_context.reset(tok)


asyncio.run(main())
access.clear_provider()
if _fails:
    raise SystemExit(f"FAILED: {_fails}")
print("ALL OK")
