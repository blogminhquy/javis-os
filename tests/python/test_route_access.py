"""Every route declares who may use it, and an account that is not the owner gets only what that allows.

    python tests/run.py route_access            # check (CI runs this)
    python tests/python/test_route_access.py --update   # after adding or removing a route ON PURPOSE

`server/route_access.json` gives every route one class: owner, admin, member, plugin or public (server/access.py).
This test is red when a route has no line there. A new route is "owner" unless you decide otherwise: --update adds
it as "owner" (or as what the auth guard already says about its path) and drops lines of routes that are gone. Change
the class by hand, in the same commit, when the route is meant for more than the owner.

Contract:
1. The table names exactly the routes the app has, each with a known class.
2. "public" in the table and "let through without sign-in" in the auth guard say the same thing for every route,
   and a plugin's own route under /ext is "plugin".
3. A route that is not declared is "owner".
4. The one question: the owner may do everything, nobody only what is public, and any other account only what a
   provider says yes to. No provider, a provider that raises and a provider that answers anything but True all
   mean no.
5. Through the real app: an account that is not the owner is refused an owner route with 403, a member route only
   opens when the provider allows it, a public route stays open, and the owner is never asked.
6. A WebSocket of an account that is not the owner is refused at the handshake.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-route-access-")
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"

from fastapi import Request                    # noqa: E402
from fastapi.testclient import TestClient      # noqa: E402
from starlette.websockets import WebSocketDisconnect   # noqa: E402
import access           # noqa: E402
import accounts         # noqa: E402
import config as c      # noqa: E402
import identity         # noqa: E402
import main             # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {detail}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


def guard_public(template: str) -> bool:
    """What the auth guard says about a path that has this template."""
    return (template in main._AUTH_PUBLIC_EXACT or any(template.startswith(p) for p in main._AUTH_PUBLIC_PREFIX)
            or (template.startswith("/zalo_verifier") and template.endswith(".html"))
            or main.invite_public_path(template))


def plugin_route(template: str) -> bool:
    return template.startswith("/ext/") or template.startswith("/.well-known/")


def expected(key: str) -> str:
    method, template = key.split(" ", 1)
    if method == access.MOUNT:
        return access.PUBLIC if guard_public(template.rstrip("/") + "/") else access.OWNER
    if plugin_route(template):
        return access.PLUGIN
    return access.PUBLIC if guard_public(template) else access.OWNER


keys = access.declared_keys(main.app)

if "--update" in sys.argv:
    old = access.load_table()
    new = {k: (old[k] if k in old else expected(k)) for k in sorted(keys)}
    access.TABLE_PATH.write_text(json.dumps(new, ensure_ascii=False, indent=0) + "\n", encoding="utf-8", newline="\n")
    added, gone = sorted(set(new) - set(old)), sorted(set(old) - set(new))
    print(f"route_access.json: {len(new)} routes, {len(added)} added, {len(gone)} removed")
    for k in added:
        print(f"  + {k}  ->  {new[k]}")
    for k in gone:
        print(f"  - {k}")
    access.forget_table()

# 1. The table names exactly the app's routes
table = access.table()
raw = json.loads(access.TABLE_PATH.read_text(encoding="utf-8"))
missing = [k for k in keys if k not in raw]
stale = [k for k in raw if k not in set(keys)]
check("every route is declared in server/route_access.json", not missing,
      "run: python tests/python/test_route_access.py --update, then set the class of: " + ", ".join(missing[:8]))
check("the table has no route that is gone", not stale, "run: python tests/python/test_route_access.py --update; gone: " + ", ".join(stale[:8]))
check("every class is a known one", all(v in access.CLASSES for v in raw.values()),
      str([k for k, v in raw.items() if v not in access.CLASSES][:5]))
check("the table is sorted, so two changes rarely touch the same lines", list(raw) == sorted(raw))

# 2. Agrees with the auth guard
wrong = [f"{k} is {table.get(k)}, the guard says {expected(k)}" for k in keys
         if (table.get(k) == access.PUBLIC) != (expected(k) == access.PUBLIC)]
check("public in the table = let through by the auth guard", not wrong, "; ".join(wrong[:5]))
check("a plugin's own route is 'plugin'",
      all(table.get(k) == access.PLUGIN for k in keys if plugin_route(k.split(" ", 1)[1])))
check("the sign-in page and its calls are public",
      all(access.route_class(m, p) == access.PUBLIC for m, p in (("GET", "/"), ("POST", "/auth/login"),
                                                                 ("GET", "/auth/status"), ("HEAD", "/"))))
check("the static mount is public", access.route_class(access.MOUNT, "/static") == access.PUBLIC)
check("the terminal socket is the owner's", access.route_class(access.SOCKET, "/ws/terminal") == access.OWNER)

# 3. Undeclared is the owner's
check("a route with no declaration is 'owner'", access.route_class("GET", "/no/such/route") == access.OWNER)
check("a path no route serves is 'owner'", access.request_class(main.app, "GET", "/no/such/route") == access.OWNER)
check("a path is matched to its template",
      access.match(main.app, "GET", "/static/app.js") == (access.MOUNT, "/static")
      and access.match(main.app, "POST", "/auth/login") == ("POST", "/auth/login")
      and access.match(main.app, access.SOCKET, "/ws") == (access.SOCKET, "/ws"))
check("an unreadable table declares nothing", access.load_table(Path(os.environ["JAVIS_STATE_DIR"]) / "none.json") == {})

# 4. The one question
OWNER, LAN, NOBODY = identity.owner("session"), identity.user("lan", "session"), identity.NOBODY
access.clear_provider()
for need in access.CLASSES:
    check(f"the owner may: {need}", access.allowed(OWNER, need))
    check(f"nobody may only what is public: {need}", access.allowed(NOBODY, need) is (need == access.PUBLIC))
    check(f"no provider, another account may only what is public: {need}",
          access.allowed(LAN, need) is (need == access.PUBLIC))
check("something that is not a principal is refused", not access.allowed("owner", access.MEMBER))
check("a class this version does not know is refused", not access.allowed(LAN, "superuser"))

asked = []


def provider(q):
    asked.append(q)
    return q["need"] == access.MEMBER and q.get("path") != "/secret"


access.set_provider(provider, "test")
check("the provider can allow a member route", access.allowed(LAN, access.MEMBER, kind="route", path="/chat"))
check("the question carries who, what and its version",
      asked[-1] == {"version": access.QUESTION_VERSION, "user_id": "lan", "via": "session", "need": "member",
                    "kind": "route", "path": "/chat"}, str(asked[-1:]))
check("the provider can refuse", not access.allowed(LAN, access.MEMBER, path="/secret"))
check("the provider is never asked about an owner route", not access.allowed(LAN, access.OWNER) and len(asked) == 2)
check("the provider is never asked about the owner", access.allowed(OWNER, access.ADMIN) and len(asked) == 2)
check("the caller cannot overwrite who is asking",
      access.allowed(LAN, access.MEMBER, user_id="owner", need="public") and asked[-1]["user_id"] == "lan"
      and asked[-1]["need"] == "member")
access.clear_provider()
access.set_provider(lambda q: 1, "truthy")
check("an answer that is not exactly True is a no", not access.allowed(LAN, access.MEMBER))


def broken(q):
    raise RuntimeError("provider down")


access.clear_provider()
access.set_provider(broken, "broken")
check("a provider that raises is a no", not access.allowed(LAN, access.MEMBER))
try:
    access.set_provider("not callable")
    check("a provider must be callable", False)
except TypeError:
    check("a provider must be callable", True)
try:
    access.set_provider(lambda q: True, "someone-else")
    check("the slot cannot be taken from the provider that holds it", False)
except ValueError:
    check("the slot cannot be taken from the provider that holds it", access.provider_name() == "broken")
check("clearing under another name does nothing", access.clear_provider("someone-else") is False)
access.clear_provider()
check("after clearing there is no provider", access.provider_name() == "" and not access.allowed(LAN, access.MEMBER))

# 5. Through the real app
cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau123")))}
c.write_settings(cfg)
accounts.create("lan", "Lan")   # a session of an id with no account is not a session


@main.app.get("/_test/owner-only")
async def _owner_only(request: Request):
    return {"who": identity.of(request).user_id}


@main.app.get("/_test/for-members")
async def _for_members(request: Request):
    return {"who": identity.of(request).user_id}


access.table()["GET /_test/for-members"] = access.MEMBER      # the owner route is left undeclared on purpose
cl = TestClient(main.app)
owner_tok, lan_tok = c.new_session("", ""), c.new_session("", "", user="lan")

cl.cookies.set("javis_session", owner_tok)
check("the owner reaches an undeclared route", cl.get("/_test/owner-only").json() == {"who": "owner"})
check("the owner reaches a member route", cl.get("/_test/for-members").status_code == 200)
check("the owner reaches a real owner route", cl.get("/brains").status_code == 200)

cl.cookies.set("javis_session", lan_tok)
r = cl.get("/_test/owner-only")
check("another account is refused an undeclared route with 403",
      r.status_code == 403 and r.json() == {"error": "forbidden", "blocked": "access", "need": "owner"}, r.text[:200])
check("and a real owner route", cl.get("/brains").status_code == 403)
check("and a member route while no provider is installed", cl.get("/_test/for-members").status_code == 403)
check("a path no route serves is refused, not revealed", cl.get("/_test/nothing-here").status_code == 403)
check("a public route stays open to it", cl.get("/auth/status").status_code == 200)
check("and so does the static mount", cl.get("/static/fonts/fonts.css").status_code == 200)

seen = []
access.set_provider(lambda q: seen.append(q) or q["need"] == access.MEMBER, "test")
r = cl.get("/_test/for-members")
check("with a provider that allows it, the member route opens", r.status_code == 200 and r.json() == {"who": "lan"})
check("the provider saw the route", seen and seen[-1]["kind"] == "route" and seen[-1]["method"] == "GET"
      and seen[-1]["path"] == "/_test/for-members", str(seen[-1:]))
check("the provider cannot open an owner route", cl.get("/_test/owner-only").status_code == 403)
access.clear_provider()

made = c.create_api_token("lan-cli", "full", user="lan")
cl.cookies.clear()
check("a token of another account is refused an owner route",
      cl.get("/_test/owner-only", headers={"Authorization": "Bearer " + made["token"]}).status_code == 403)
check("no sign-in at all is still 401, not 403", cl.get("/_test/owner-only").status_code == 401)

# 6. WebSockets


def socket_opens(path, token):
    cl.cookies.clear()
    if token:
        cl.cookies.set("javis_session", token)
    try:
        with cl.websocket_connect(path):
            return True
    except WebSocketDisconnect:
        return False
    except Exception as e:  # noqa: BLE001
        return f"{type(e).__name__}: {e}"


check("another account cannot open the terminal socket", socket_opens("/ws/terminal", lan_tok) is False)
check("nor the chat socket while it is an owner route", socket_opens("/ws", lan_tok) is False)
check("the owner still opens the chat socket", socket_opens("/ws", owner_tok) is True)
access.table()[access.route_key(access.SOCKET, "/ws")] = access.MEMBER
access.set_provider(lambda q: q.get("kind") == "socket" and q.get("path") == "/ws", "test")
check("a member socket opens when the provider allows it", socket_opens("/ws", lan_tok) is True)
check("and only that one", socket_opens("/ws/terminal", lan_tok) is False)
access.clear_provider()
access.forget_table()

if _fails:
    raise SystemExit(f"FAILED: {_fails}")
print("ALL OK")
