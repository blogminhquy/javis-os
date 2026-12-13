"""Team member accounts (server/team_members.py, 2026-11-30).

    python tests/run.py team_members      (no network)

The owner signs in people of their team with a role. What this file guards, each one a way a member could end up with
the owner's powers or the owner could lose theirs:

1. The role policy: a member never reaches the machine (settings, keys, terminal, plugins), never starts AI work that
   runs with the owner's rights (chat, Kanban jobs, loops, files in the brain), and staff/viewer stay inside their pages.
2. Sign-in: a member signs in with their own name; the owner's name is never a member's; a locked or deleted member's
   sessions end at once.
3. Sockets: the chat, terminal and graph sockets refuse a member session.
4. The file browser holds a member request inside the brain.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import tempfile

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-members-test-")
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"

from fastapi.testclient import TestClient   # noqa: E402
from starlette.websockets import WebSocketDisconnect   # noqa: E402
import config as c   # noqa: E402
import main          # noqa: E402
import team_members as tm   # noqa: E402

_fails = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        _fails.append(name)


# ============================================================
# 1. The policy alone
# ============================================================
A = tm.allowed
for role in ("manager", "staff", "viewer"):   # "admin" is the owner's stand-in: own checks below
    for path in ("/settings", "/auth/members", "/auth/tokens", "/claude/status", "/plugins", "/terminal/x",
                 "/connect/catalog", "/backup/status", "/sessions", "/chat/route", "/logins", "/memory/list"):
        check(f"{role} cannot read {path}", not A(role, "GET", path))
    for path in ("/kanban/task", "/loops/save", "/reminders", "/agents/save", "/workflows/run", "/files/save",
                 "/settings", "/teams/x", "/chat/jobs", "/auth/members", "/javis-core/session"):
        check(f"{role} cannot write {path}", not A(role, "POST", path))
    check(f"{role} opens the app shell", A(role, "GET", "/") and A(role, "GET", "/auth/status"))
    check(f"{role} can sign out and change own password", A(role, "POST", "/auth/logout") and A(role, "POST", "/auth/me/password"))
    check(f"{role} reads the customer inbox", A(role, "GET", "/conversations"))
    check(f"{role} reads Kanban", A(role, "GET", "/kanban"))

# Pages ticked per member
check("ticked pages: staff without tasks cannot read Kanban", not A("staff", "GET", "/kanban", ["conversations", "files"]))
check("ticked pages: staff with skills reads skills", A("staff", "GET", "/skills", ["skills"]))
check("ticked pages: skills ticked never opens skill writes for staff", not A("staff", "POST", "/skills", ["skills"]))
check("ticked pages: manager without files cannot read files", not A("manager", "GET", "/files/tree", ["tasks"]))
check("ticked pages: no chat tick keeps chat closed", not A("manager", "POST", "/chat/route", ["conversations"]))
check("ticked pages: chat tick opens chat and sessions", A("staff", "POST", "/chat/route", ["chat"]) and A("staff", "GET", "/sessions", ["chat"]))
check("ticked pages: chat tick never opens settings or terminal", not A("staff", "GET", "/settings", ["chat"]) and not A("staff", "POST", "/terminal/x", ["chat"]) and not A("manager", "GET", "/auth/members", ["chat"]))
check("ticked pages: viewer with conversations still cannot reply", not A("viewer", "POST", "/conversations/5/reply", ["conversations"]))
check("owner pages: unticked webhooks stay closed", not A("manager", "GET", "/webhooks", ["tasks"]))
check("owner pages: ticked webhooks open reads and writes", A("staff", "GET", "/webhooks", ["webhooks"]) and A("staff", "POST", "/webhooks/x", ["webhooks"]))
check("owner pages: ticked mcp opens connections", A("manager", "POST", "/connect/save", ["mcp"]) and A("manager", "GET", "/mcp/list", ["mcp"]))
check("owner pages: channels opens /settings itself only", A("staff", "POST", "/settings", ["channels"]) and not A("staff", "GET", "/settings/export", ["channels"]))
check("owner pages: no page opens the member list or terminal", not any(A("manager", "POST", pth, list(tm.PAGE_CHOICES)) for pth in ("/auth/members", "/terminal/x", "/auth/password")))
check("owner pages: conversations tick keeps channel accounts readable without channels", A("staff", "GET", "/channels/accounts", ["conversations"]))
check("owner pages: channels unticked closes the bot settings", not A("manager", "GET", "/telegram/status", ["conversations"]))
ALL = list(tm.PAGE_CHOICES)
check("admin: ticked settings opens settings", A("admin", "POST", "/settings", ALL) and A("admin", "GET", "/backup/status", ALL))
check("admin: ticked models opens models", A("admin", "POST", "/provider/x", ALL) and A("admin", "GET", "/claude/status", ALL))
check("admin: never the owner's account, members, tokens or terminal", not any(A("admin", meth, pth, ALL) for meth, pth in (("GET", "/auth/members"), ("POST", "/auth/members"), ("POST", "/auth/password"), ("POST", "/auth/tokens"), ("POST", "/terminal/x"), ("POST", "/auth/disable"))))
check("admin: unticked settings stays closed", not A("admin", "POST", "/settings", ["chat"]) and not A("admin", "GET", "/backup/status", ["chat"]))
check("admin: unticked chat stays closed", not A("admin", "POST", "/chat/route", ["settings"]))
check("admin-only pages are dropped for other roles", tm.member_pages({"role": "manager", "pages": ["settings", "models", "files"]}) == ["files"])
check("admin keeps admin-only pages", tm.member_pages({"role": "admin", "pages": ["settings", "files"]}) == ["files", "settings"])
check("manager never reaches settings even if ticked", not A("manager", "POST", "/settings", ["settings"]) and not A("manager", "GET", "/backup/status", ["settings"]))
_pm = tm.create_member("promo1", "matkhau-dai-123", "manager", pages=["files"])
check("becoming admin adds Models and Settings", tm.update_member(_pm["id"], role="admin")["pages"] == ["files", "models", "settings"])
tm.delete_member(_pm["id"])
check("default pages follow the role", tm.member_pages({"role": "staff"}) == ["conversations", "tasks", "files"])
check("ticked pages are kept in order and cleaned", tm.member_pages({"role": "staff", "pages": ["chat", "x", "files"]}) == ["files", "chat"])

check("staff answers a customer", A("staff", "POST", "/conversations/5/reply"))
check("manager answers a customer", A("manager", "POST", "/conversations/5/reply"))
check("viewer cannot answer a customer", not A("viewer", "POST", "/conversations/5/reply"))
check("/conversation-like names do not ride on /conversations", not A("staff", "POST", "/conversationsX"))
check("staff cannot read agents", not A("staff", "GET", "/agents"))
check("manager reads agents and workflows", A("manager", "GET", "/agents") and A("manager", "GET", "/workflows"))
check("manager cannot run a workflow through a GET", not A("manager", "GET", "/workflows/run"))
check("the owner's notification bell is not the customer inbox", not A("staff", "GET", "/inbox")
      and not A("manager", "GET", "/inbox") and not A("staff", "POST", "/inbox/read"))
check("an unknown role opens nothing past the shell", not A("boss", "GET", "/kanban"))
check("page lists match the dashboard", set(tm.PAGES) == set(tm.ROLES))
js = (ROOT / "dashboard" / "console.js").read_text(encoding="utf-8")
for role, pages in tm.PAGES.items():
    want = role + ": [" + ", ".join('"' + p + '"' for p in pages) + "]"
    check(f"dashboard MEMBER_PAGES for {role} = server PAGES", want in js)


# ============================================================
# 2. Accounts and sign-in through the app
# ============================================================
cfg = c.read_settings()
cfg["auth"] = {"username": "owner", **dict(zip(("password_hash", "salt"), c.hash_password("ownerpass123")))}
c.write_settings(cfg)

owner = TestClient(main.app)
r = owner.post("/auth/login", data={"username": "owner", "password": "ownerpass123"})
check("owner signs in", r.status_code == 200 and r.json().get("ok"))
check("owner status says owner", owner.get("/auth/status").json().get("role") == "owner")

r = owner.post("/auth/members", json={"username": "owner", "password": "abcdefgh1", "role": "staff"})
check("a member cannot take the owner's name", r.status_code == 400)
r = owner.post("/auth/members", json={"username": "lan", "password": "short", "role": "staff"})
check("a short password is refused", r.status_code == 400)
r = owner.post("/auth/members", json={"username": "lan", "password": "lanpass123", "role": "boss"})
check("an unknown role is refused", r.status_code == 400)
r = owner.post("/auth/members", json={"username": "lan", "password": "lanpass123", "role": "staff", "name": "Lan"})
check("owner adds a staff member", r.status_code == 200 and r.json()["member"]["role"] == "staff")
lan_id = r.json()["member"]["id"]
check("the password hash never leaves the server", "password_hash" not in r.text and "salt" not in r.text)
r = owner.post("/auth/members", json={"username": "LAN", "password": "lanpass123", "role": "viewer"})
check("usernames are unique ignoring case", r.status_code == 400)
lst = owner.get("/auth/members").json()
check("owner lists members", [m["username"] for m in lst["members"]] == ["lan"])

lan = TestClient(main.app)
r = lan.post("/auth/login", data={"username": "Lan", "password": "lanpass123"})
check("member signs in (name case does not matter)", r.status_code == 200 and r.json().get("role") == "staff")
st = lan.get("/auth/status").json()
check("member status carries role and name", st.get("role") == "staff" and st.get("username") == "lan" and st.get("authed"))
check("member status says nothing of the owner's 2FA codes", st.get("totp_recovery_left") is None)
check("member gets 403 on settings", lan.get("/settings").status_code == 403)
check("member gets 403 on the member list", lan.get("/auth/members").status_code == 403)
check("member cannot add a member", lan.post("/auth/members", json={"username": "x1x", "password": "abcdefgh1",
                                                                   "role": "manager"}).status_code == 403)
check("member cannot queue an AI job", lan.post("/kanban/task", data={"title": "x"}).status_code == 403)
check("member reads Kanban", lan.get("/kanban").status_code != 403)
check("member's page knows its role", "window.JavisMember=" in lan.get("/").text)
check("owner's page has no member marker", "window.JavisMember=" not in owner.get("/").text)
check("member /auth/me says staff", lan.get("/auth/me").json().get("role") == "staff")

# Sockets
for path in ("/ws", "/ws/terminal", "/ws/graph"):
    closed = False
    try:
        with lan.websocket_connect(path) as ws:
            ws.receive_text()
    except WebSocketDisconnect:
        closed = True
    except Exception:  # noqa: BLE001 - any refusal of the handshake counts
        closed = True
    check(f"member socket {path} is refused", closed)

# File browser held to the brain
tok = tm.CURRENT.set({"id": lan_id, "role": "staff", "username": "lan"})
try:
    ceil = main._files_ceiling("brain")
    check("member's file browser stops at the brain", ceil == main.Path(main._brain_root("brain")).resolve())
finally:
    tm.CURRENT.reset(tok)

# Own password
r = lan.post("/auth/me/password", json={"current": "wrong-one", "new": "newpass123"})
check("wrong current password is refused", r.status_code == 400)
r = lan.post("/auth/me/password", json={"current": "lanpass123", "new": "newpass123"})
check("member changes own password", r.status_code == 200 and r.json().get("ok"))
check("old password no longer opens", tm.authenticate("lan", "lanpass123") is None)
check("new password opens", tm.authenticate("lan", "newpass123") is not None)

# Lock: sessions end at once, sign-in refused
r = owner.post(f"/auth/members/{lan_id}", json={"disabled": True})
check("owner locks a member", r.status_code == 200 and r.json()["member"]["disabled"])
check("a locked member's open session is ended", lan.get("/kanban").status_code == 401)
r = TestClient(main.app).post("/auth/login", data={"username": "lan", "password": "newpass123"})
check("a locked member cannot sign in", r.status_code == 401)
owner.post(f"/auth/members/{lan_id}", json={"disabled": False})

# Role change ends sessions too, and the new role applies
lan2 = TestClient(main.app)
lan2.post("/auth/login", data={"username": "lan", "password": "newpass123"})
check("staff may reply before the change", tm.allowed("staff", "POST", "/conversations/1/reply"))
owner.post(f"/auth/members/{lan_id}", json={"role": "viewer"})
check("a role change signs the member out", lan2.get("/kanban").status_code == 401)
lan2.post("/auth/login", data={"username": "lan", "password": "newpass123"})
check("viewer cannot answer customers", lan2.post("/conversations/1/reply", data={"text": "hi"}).status_code == 403)

# Delete
r = owner.delete(f"/auth/members/{lan_id}")
check("owner deletes a member", r.status_code == 200)
check("a deleted member's session is ended", lan2.get("/kanban").status_code == 401)
check("owner keeps working", owner.get("/settings").status_code == 200)

# The owner's sign-in is untouched by members
r = TestClient(main.app).post("/auth/login", data={"username": "owner", "password": "wrongpass1"})
check("owner's wrong password still fails", r.status_code == 401)

# ============================================================
# 5. Customer chats: an exact list of writes, the owner's private parts closed
# ============================================================
for role in ("manager", "staff"):
    for act in ("reply", "private-reply", "send-file", "note", "draft", "tags", "pin", "read", "unread", "contact"):
        check(f"{role} may {act} on one chat", A(role, "POST", f"/conversations/abc/{act}"))
    for path in ("/conversations/abc/ai", "/conversations/abc/delete", "/conversations/abc/agent-chat",
                 "/conversations/abc/leave", "/conversations/abc/block", "/conversations/tags/x",
                 "/conversations/abc", "/conversations"):
        check(f"{role} may not POST {path}", not A(role, "POST", path))
    check(f"{role} may not DELETE a tag", not A(role, "DELETE", "/conversations/tags/x"))
for role in ("manager", "staff", "viewer"):
    for part in ("private-chat", "agent-chat"):
        check(f"{role} does not read a chat's {part}", not A(role, "GET", f"/conversations/abc/{part}"))
        check(f"{role} with Conversations ticked does not read {part}",
              not A(role, "GET", f"/conversations/abc/{part}", ["conversations"]))
check("a member the owner gave the chat reads agent-chat",
      A("manager", "GET", "/conversations/abc/agent-chat", ["conversations", "chat"]))
check("an admin reads agent-chat", A("admin", "GET", "/conversations/abc/agent-chat"))
for path in ("/browser/status", "/graph", "/slash/memory", "/profile", "/agent-chat/x"):
    check(f"manager does not read {path}", not A("manager", "GET", path))

if _fails:
    raise SystemExit(f"{len(_fails)} check(s) failed")
print("all team member checks passed")
