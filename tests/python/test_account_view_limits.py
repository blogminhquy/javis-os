"""What must not come out, or be done, through a view of another account (server/account_view.py, 2026-12-31).

    python tests/run.py account_view_limits      (no network)

The ways round a view that a security read of it tried, each kept as a check:
1. A name typed for an account, or the words beside it, never becomes markup on the page of whoever looks.
2. Test chats stay out of the owner's own history, search and routes.
3. What an administrator may not know stays out of every list built for the person: the tools of a connection they were
   not granted (also from the hub's kept lists, in both directions), the brains the person runs, notices of a team,
   the main brain behind the person's own Sub Brain, a file sent up in a chat, the brain a new chat opens on, a cursor.
4. Live frames on a test account's screen are asked about like a request.
5. What is the person's alone stays theirs for everyone who looks: linked chats, their own AI sign-ins, what was said
   about a task while it was private, tags.
6. Every end of a view is in the log, however it came, and nothing in a log says the person did what a viewer did.
7. An answer a coworker gives because of a view keeps the narrower rights.
8. A plugin's page: what was drawn in a view is not sent as the viewer after it, and its public door is no way in.
9. A test account has no sign-in, whatever the files say.
10. The Partners page of an account (0.823.0) in a look at it: the chats with a partner and the test chats with one stand
    there and not on the Chat page, a search is in the log and stays in the brains both may open, no pin tells of a brain
    the administrator may not know of, and what is read, pinned or saved there stays as it was.
"""
from _view_host import *        # noqa: E402,F401,F403
from _view_host import _BRAINS  # noqa: E402
import contextlib
import types

import account_activity     # noqa: E402
import ai_accounts          # noqa: E402
import channel_links        # noqa: E402
import engine_grants        # noqa: E402
import own_sub_brain        # noqa: E402
import staging_area         # noqa: E402
import sub_brain            # noqa: E402
import team_links           # noqa: E402
import user_prefs           # noqa: E402

store = main.get_store()
SHOP, KHO = str(_BRAINS / "Shop"), str(_BRAINS / "Kho")
KIND_MORE = {}              # a kind answered differently for one check


def asked(q):
    fn = KIND_MORE.get(q.get("kind"))
    return provider(q) if fn is None else fn(q)


def provide(*more):
    access.set_provider(asked, "test-account-view", kinds=KINDS + more)


provide()


@contextlib.contextmanager
def turn_as(principal, root=""):
    t = turn_context.make("dashboard", chat_id="x", la_chu=False, session_id="x")
    identity.stamp_turn(t, principal, root)
    tok = turn_context.bind(t)
    try:
        yield
    finally:
        turn_context.reset(tok)


@contextlib.contextmanager
def view_of(uid, viewer):
    tok = identity.bind_connection(identity.view(uid, viewer, "session"))
    try:
        yield
    finally:
        identity.reset_connection(tok)


def log_of(event="viewed_as"):
    return [(e.get("user"), e.get("detail")) for e in security_log.recent(500) if e["event"] == event]


# ---------------------------------------------------------------- 1. a name is never markup
BAD = '</script><script src="//e.vn/x.js"></script>'
accounts.create("la", BAD, "matkhau-la-12")
r, _v = begin(owner, "la", "<img src=x onerror=1>")
html = owner.get("/", headers=H).text
block = re.search(r'<script id="javis-fresh"[^>]*>(.*?)</script>', html, re.S).group(1)
check("1. the page holds the name as data", json.loads(block)["view"]["name"] == accounts.get("la")["name"]
      and "<" not in json.loads(block)["view"]["name"].replace("<", "") and "//e.vn/x.js" in json.loads(block)["view"]["name"], block[:300])
check("1. ... and never as a tag", "<" not in block and '<script src="//e.vn' not in html and "<img src=x" not in html)
owner.post("/view/stop", headers=H)
accounts.remove("la")

# ---------------------------------------------------------------- 2. test chats and the owner's own history
lane = account_view.lane_of("vy", "lan")
store.create_session(brain=main._brain_key(SHOP), engine="", user_id=lane, session_id="lanetest1")
store.append_message("lanetest1", "user", "thu bi mat cua lan")
raw = owner.get("/sessions?limit=50", headers=H).text + owner.get("/sessions/search?q=bi+mat", headers=H).text
check("2. they are not in the owner's list nor its search", "lanetest1" not in raw and "thu bi mat" not in raw, raw[:300])
for method, path in (("GET", "/sessions/lanetest1"), ("GET", "/sessions/lanetest1/messages"), ("POST", "/sessions/lanetest1/rename")):
    r = owner.request(method, path, headers=H, **({"data": {"title": "x"}} if method == "POST" else {}))
    check(f"2. {method} {path} is not the owner's", r.status_code == 404 and "thu bi mat" not in r.text, (r.status_code, r.text[:200]))
check("2. ... and it is not called a removed account's", "chat th" in owner.get("/sessions/lanetest1", headers=H).json().get("message", ""))

# ---------------------------------------------------------------- 3. what an administrator may not know
GRANT = {"vy": {"c1", "c2"}, "thu": {"c1", "c2"}, "lan": {"c1"}}
KIND_MORE["connection"] = lambda q: q["connection"] in GRANT.get(q["user_id"], ()) and RANK[q["level"]] <= RANK["full"]
CONNS = [{"id": "c1", "connector_id": "my-own", "label": "Kho hang", "perm": "full", "namespace": "kho", "enabled": True},
         {"id": "c2", "connector_id": "my-own2", "label": "Luong", "perm": "full", "namespace": "luong", "enabled": True}]
real = mcp_hub.mcp_store.resolved, mcp_hub.mcp_client.discover_resolved, mcp_hub.mcp_catalog.get
mcp_hub.mcp_store.resolved = lambda enabled_only=True: list(CONNS)
mcp_hub.mcp_catalog.get = lambda cid: {"id": cid, "name": cid, "tool_meta": {"read": ["get_rows"]}}


async def discover(conns, bo_qua=None):
    fns = {conn["namespace"] + "__get_rows": conn for conn in conns}
    return ([{"fn": fn, "description": "Rows of " + conn["label"], "schema": {"type": "object", "properties": {}}} for fn, conn in fns.items()],
            {fn: {"conn": conn, "tool": "get_rows", "spec": {}} for fn, conn in fns.items()})
mcp_hub.mcp_client.discover_resolved = discover


def hub_lists(principal, mode):
    async def go():
        tools, route = await mcp_hub.discover_all(mode, vault_root=SHOP, for_bot=True)
        words = json.dumps(tools, ensure_ascii=False)
        if "javis_search_tools" in route:
            words += str(await route["javis_search_tools"]["call"]({"query": "rows of Luong"}))
        return "luong__get_rows" in words
    with turn_as(principal, SHOP):
        return asyncio.run(go())


for uid, mode in (("vy", "suggest"), ("thu", "full")):
    own, by_owner, by_lan = identity.user(uid, "system"), identity.view(uid, "owner"), identity.view(uid, "lan")
    for first, name in ((by_owner, "the owner's view"), (own, "the account's own work")):
        mcp_hub._cache.clear()
        had = hub_lists(first, mode)
        check(f"3. {uid}: after {name}, an administrator is not handed its tool list", had and not hub_lists(by_lan, mode))
    mcp_hub._cache.clear()
    hub_lists(by_lan, mode)
    check(f"3. {uid}: nor is the account handed the administrator's", hub_lists(own, mode))
mcp_hub.mcp_store.resolved, mcp_hub.mcp_client.discover_resolved, mcp_hub.mcp_catalog.get = real
KIND_MORE.clear()

RUNS_TEAMS = {("vy", "Kho"), ("vy", "Shop"), ("lan", "Shop")}
KIND_MORE["team"] = lambda q: dict({a: (q["user_id"], q["brain"]) in RUNS_TEAMS for a in access.TEAM_ACTIONS}, role="")
provide("team")
(_BRAINS / "Kho" / "agents" / "bi-mat.md").write_text("---\nname: Cộng sự bí mật\ndescription: x\n---\nx\n", encoding="utf-8")
real_active, team_links.active = team_links.active, lambda: True
r, lv = begin(lan, "vy")
raw = lan.get("/me/teams/agents", headers=seen(lv)).text
check("3. brains the person runs: only the ones both do", "Shop" in raw and "Kho" not in raw and "bí mật" not in raw, raw[:300])
lan.post("/view/stop", headers=H)
begin(owner, "vy")
check("3. ... all of them for the owner", "Kho" in owner.get("/me/teams/agents", headers=H).text)
owner.post("/view/stop", headers=H)
team_links.active = real_active
KIND_MORE.clear()
provide()

for body, more in (("Nam nhắc bạn: cắt lương bộ phận của Lan", {"source": "team", "label": "Team"}),
                   ("Việc vừa giao: hồ sơ", {"source": "mytask", "dedup": "mtask:m_abcdef12:give:1"}),
                   ("Lỗi không ghi nguồn", {}),
                   ("Báo cáo ở Kho", {"source": "job", "brain": KHO}), ("Báo cáo ở Shop", {"source": "job", "brain": SHOP})):
    inbox.add(body, kind="report", user_id="vy", title=body, **more)


def bell(cl, v):
    got = cl.get("/me/inbox", headers=seen(v)).json()
    return " | ".join(i.get("body") or "" for i in got["items"]), got["unread"]


r, lv = begin(lan, "vy")
raw, n = bell(lan, lv)
check("3. a notice shows when what it is about is open to both", "Báo cáo ở Shop" in raw and "Việc vừa giao" in raw and n == 2, (raw, n))
check("3. ... never a team's words, a brain the administrator has not, or one that says neither",
      not any(x in raw for x in ("cắt lương", "ở Kho", "không ghi nguồn", "opened your")), raw)
KIND_MORE["member_task"] = lambda q: q["user_id"] != "lan"
raw, n = bell(lan, lv)
check("3. ... nor of the tasks of someone whose tasks they may not see", "Việc vừa giao" not in raw and n == 1, (raw, n))
asyncio.run(main.member_tasks_feature.own_op("new", "vy", {"title": "việc của Vy"}))
check("3. nor those tasks", "việc của Vy" not in lan.get("/me/tasks", headers=seen(lv)).text)
KIND_MORE.clear()
check("3. ... which show to an administrator in charge", "việc của Vy" in lan.get("/me/tasks", headers=seen(lv)).text)

own = own_sub_brain.create("vy", "Kho", "Vy")["folder"]
root = str(_BRAINS / own)
check("3. the main brain behind the person's own Sub Brain is read by the person", sub_brain.readable_parent(root, "vy") is not None)
with turn_as(identity.view("vy", "lan"), root):
    check("3. ... not by an administrator who may not open it", access.brain_allowed("vy", own) and sub_brain.readable_parent(root) is None)
with turn_as(identity.view("vy", "owner"), root):
    check("3. ... and by the owner", sub_brain.readable_parent(root) is not None)

area = staging_area.area(main.STAGING, "vy")
area.mkdir(parents=True, exist_ok=True)
for name in ("anh-kho.png", "anh-shop.png"):
    (area / name).write_bytes(b"\x89PNG")
for i in range(3):
    store.create_session(brain=main._brain_key(KHO), engine="", user_id="vy", session_id=f"kho{i}")
    store.append_message(f"kho{i}", "user", "xem /upload/raw?name=anh-kho.png")
store.create_session(brain=main._brain_key(SHOP), engine="", user_id="vy", session_id="shop1")
store.append_message("shop1", "user", "xem /upload/raw?name=anh-shop.png")
for i in range(3, 6):
    store.create_session(brain=main._brain_key(KHO), engine="", user_id="vy", session_id=f"kho{i}")
    store.append_message(f"kho{i}", "user", "x")
status = {name: lan.get(f"/upload/raw?name={name}", headers=seen(lv)).status_code for name in ("anh-kho.png", "anh-shop.png")}
check("3. a file sent up in a chat they may open, and no other", status == {"anh-kho.png": 404, "anh-shop.png": 200}, status)
check("3. the person gets both", [vy.get(f"/upload/raw?name={n_}", headers=H).status_code for n_ in ("anh-kho.png", "anh-shop.png")] == [200, 200])
got = lan.get("/me/sessions?limit=1", headers=seen(lv))
check("3. a page of chats names no other one, not even in its cursor", [s["id"] for s in got.json()["sessions"]] == ["shop1"] and "kho" not in got.text, got.text[:300])
got = lan.get("/me/sessions?limit=5", headers=seen(lv)).json()
check("3. ... and says there is no more", got["has_more"] is False and got["next"] is None, got)
user_prefs.update("vy", {"default_brain": KHO})
check("3. the brain a new chat opens on is not named", "default_brain" not in lan.get("/me/prefs", headers=seen(lv)).json()["prefs"])
check("3. ... except to the person", vy.get("/me/prefs", headers=H).json()["prefs"].get("default_brain") == KHO)
lan.post("/view/stop", headers=H)

# ---------------------------------------------------------------- 4. live frames of a test account's screen
BRAINS["thu"].add("Kho")
store.create_session(brain=main._brain_key(KHO), engine="", user_id="thu", session_id="thukho")
store.create_session(brain=main._brain_key(SHOP), engine="", user_id="thu", session_id="thushop")
(_BRAINS / "Shop" / "agents" / "tro-ly.md").write_text("---\nname: Trợ lý\ndescription: x\n---\nx\n", encoding="utf-8")
r = owner.post("/teams", params={"brain": SHOP}, headers=H, json={"name": "Quản lý", "members": ["tro-ly"], "leader_slug": "tro-ly"})
tid = (r.json().get("team") or {}).get("team_id") or ""
owner.post(f"/teams/{tid}/people", params={"brain": SHOP}, headers=H, json={"user_id": "thu"})
FRAMES = ({"type": "stream", "session_id": "thukho", "content": "ở Kho"}, {"type": "stream", "session_id": "thushop", "content": "ở Shop"},
          {"type": "inbox", "session_id": ""}, {"type": "team_message", "team_id": tid, "message": {"content": "Lan sắp chuyển"}})


def frames(viewer):
    with view_of("thu", viewer):
        return [f.get("content") or f["type"] for f in FRAMES if main._member_frame_open("thu", f)]


check("4. an administrator's page gets what they could ask for", frames("lan") == ["ở Shop", "inbox"], frames("lan"))
check("4. the owner's gets all of it", len(frames("owner")) == 4, frames("owner"))
owner.post(f"/teams/{tid}/people", params={"brain": SHOP}, headers=H, json={"user_id": "lan"})
check("4. a team both are in is live", frames("lan") == ["ở Shop", "inbox", "team_message"], frames("lan"))
r, tv = begin(lan, "thu")
main._MEMBER_RUNNING.update(thukho={"user": "thu", "text": "kín", "tag": "a", "task": None}, thushop={"user": "thu", "text": "mở", "tag": "b", "task": None})
with lan.websocket_connect(f"/ws?view={tv}", headers={"origin": "http://localhost", **H}) as ws:
    hello = ws.receive_json()
    senders = list(main._MEMBER_SOCKETS["thu"].values())
    for f in FRAMES[:2] + ({"type": "turn_done", "session_id": "thushop"},):
        ws.portal.call(senders[0], f)
    live = [ws.receive_json(), ws.receive_json()]
main._MEMBER_RUNNING.clear()
check("4. what still answers when the page opens, too", [x["session_id"] for x in hello["running"]] == ["thushop"], hello)
check("4. and through the socket itself", [x.get("content") or x["type"] for x in live] == ["ở Shop", "turn_done"], live)
lan.post("/view/stop", headers=H)

# ---------------------------------------------------------------- 5. what is the person's alone


def own_op(op, **b):
    return vy.post(f"/me/tasks/{op}", json=b, headers=H).json()


t = own_op("new", title="Gọi khách A", private=True)["task"]
own_op("reply", id=t["id"], text="đang nộp đơn nghỉ việc")
own_op("state", id=t["id"], state="stuck", why="đi khám, chưa muốn ai biết")
own_op("update", id=t["id"], private=False, star=True, tags=["Phỏng vấn"])
own_op("tag", name="Phỏng vấn")
code = channel_links.issue_code("vy", "telegram")
channel_links.redeem("telegram", "555001122", code["code"], name="Vy riêng tư")
real = main.model_routing.accounts, ai_accounts.holder, ai_accounts.meta
main.model_routing.accounts = lambda m, prov, field=None: [{"id": "main", "label": "Chủ", "key": "k1", "enabled": True},
                                                           {"id": "acc9", "label": "khoá của Vy", "key": "k2", "enabled": True}]
ai_accounts.holder = lambda m, prov, acc: "vy" if acc == "acc9" else "owner"
ai_accounts.meta = lambda m, prov, acc: {"holder": ai_accounts.holder(m, prov, acc), "added_at": 5.0}
for viewer, cl in (("owner", owner), ("lan", lan)):
    r, v = begin(cl, "vy")
    raw = cl.get("/me/tasks", headers=seen(v)).text
    check(f"5. {viewer}: a task that was private shows from now on", "Gọi khách A" in raw and "nghỉ việc" not in raw and "đi khám" not in raw, raw[:400])
    check(f"5. {viewer}: and nothing of its tags or star", "Phỏng vấn" not in raw and '"star"' not in raw, raw[:400])
    got = cl.get("/me/channel-links", headers=seen(v)).json()
    check(f"5. {viewer}: no chat the person linked", got["links"] == [] and "telegram" in got["channels"], got)
    with view_of("vy", viewer), ai_accounts.acting_as("vy"):
        rows = main._member_ai_rows("vy", {}, "openrouter", [])
    check(f"5. {viewer}: no AI account the person signed in", [x["id"] for x in rows] == ["main"], rows)
    cl.post("/view/stop", headers=H)
with ai_accounts.acting_as("vy"):
    check("5. the person has it all", "khoá của Vy" in str(main._member_ai_rows("vy", {}, "openrouter", []))
          and "555001122" in vy.get("/me/channel-links", headers=H).text and "Phỏng vấn" in vy.get("/me/tasks", headers=H).text)
main.model_routing.accounts, ai_accounts.holder, ai_accounts.meta = real

# ---------------------------------------------------------------- 6. what the logs say


def ends(why, act, undo=lambda: None):
    cl = session_for("lan", "matkhau-lan-1")
    begin(cl, "vy")
    was = len(log_of())
    act(cl)
    cl.get("/auth/status", headers=H)
    new = [d for u, d in log_of()[:len(log_of()) - was] if u == "vy"]
    check(f"6. an end is logged: {why}", new == [f"lan read screen closed ({why})"], new)
    undo()


ends("left", lambda cl: cl.post("/view/stop", headers=H))
ends("signed out", lambda cl: cl.post("/auth/logout", headers=H))
ends("expired", lambda cl: [setattr(x, "last", 0) for x in account_view._VIEWS.values()])
ends("expired", lambda cl: VIEWS["lan"].discard("vy"), lambda: VIEWS["lan"].add("vy"))
ends("account closed", lambda cl: accounts.set_status("vy", "locked"), lambda: accounts.set_status("vy", "active"))
vy, lan = session_for("vy", "matkhau-vy-1"), session_for("lan", "matkhau-lan-1")
r, lv = begin(lan, "vy")
lan.get("/me/sessions/shop1/messages", headers=seen(lv))
check("6. a chat read by its messages alone is logged too", ("vy", "lan read chat:shop1") in log_of())
lan.post("/view/stop", headers=H)
KIND_MORE["engine"] = lambda q: q["user_id"] == "vy"
provide("engine")
engine_grants.seen("vy", "grok-cli", True)
was = len(log_of("engine_revoked")) + len(log_of("engine_granted"))
with turn_as(identity.view("vy", "lan")):
    check("6. an engine's tools: the narrower", engine_grants.granted("vy", "grok-cli") is False)
with turn_as(identity.user("vy")):
    engine_grants.granted("vy", "grok-cli")
check("6. ... which is no news about the person", len(log_of("engine_revoked")) + len(log_of("engine_granted")) == was)
KIND_MORE.clear()
provide()
rows, real = [], (mcp_hub._audit_append, mcp_hub.mcp_client.call_route)
mcp_hub._audit_append = rows.append


async def called(*a, **k):
    return "ok"
mcp_hub.mcp_client.call_route = called
conn = {"id": "c1", "connector_id": "my-own", "label": "Kho", "perm": "full"}
for who in (identity.view("vy", "lan"), identity.user("vy")):
    with turn_as(who):
        asyncio.run(mcp_hub._guard({"conn": conn, "tool": "get_rows", "spec": {}}, "kho__get_rows", "suggest")({}))
check("6. the connection log says who called", [(x.get("user_id"), x.get("viewer")) for x in rows] == [("vy", "lan"), ("vy", None)], rows)
mcp_hub._audit_append, mcp_hub.mcp_client.call_route = real
for row in rows:
    mcp_hub._audit_append(row)
got = [x["user_id"] for x in account_activity.connection_audit(None) if x["connection"] == "c1"]
check("6. ... and shows as theirs in what people did", sorted(got) == ["lan", "vy"], got)

# ---------------------------------------------------------------- 7. an answer given because of a view
SEEN = []


async def engine(*a, **k):
    turn = turn_context.current() or {}
    SEEN.append((turn.get("viewer"), access.brain_allowed(turn.get("user_id"), "Kho")))
    yield {"type": "text", "content": "ok"}
    yield {"type": "final", "content": "ok"}
real = main._bot_stream_co_tool, main._chat_provider
main._bot_stream_co_tool, main._chat_provider = engine, lambda mcfg: ("openrouter", "api", "key-123", "some/model")


async def answer(own_chat):
    async for _ in main._account_background_stream("thu", SHOP, "hỏi", mode="suggest", tag="team:x", own_chat=own_chat):
        pass
with view_of("thu", "lan"):
    asyncio.run(answer(True))
asyncio.run(answer(True))
check("7. it keeps the narrower rights", SEEN == [("lan", False), (None, True)], SEEN)
main._bot_stream_co_tool, main._chat_provider = real

# ---------------------------------------------------------------- 8. a plugin's page
plugin = main.plugins_host
real = plugin.tim_http, plugin.http_cong_khai
plugin.tim_http = lambda slug, rest, method: (types.SimpleNamespace(slug="pack", ctx=None), {
    "public": rest.startswith("pub"), "no_cookie": False,
    "handler": lambda request, ctx: {"as": identity.of(request).user_id, "viewer": identity.of(request).viewer}})
plugin.http_cong_khai = lambda path, method: path.startswith("/ext/pack/pub")
r, vid = begin(owner, "vy")
check("8. it is read", owner.get("/ext/pack/form", headers=H).json() == {"as": "vy", "viewer": "owner"})
for path in ("/ext/pack/save", "/ext/pack/pub-save"):
    r = owner.post(path, json={}, headers=H)
    check(f"8. {path} is held", r.status_code == 403 and r.json().get("blocked") == "view", (r.status_code, r.text[:200]))
for x in account_view._VIEWS.values():
    x.last = 0
for path in ("/ext/pack/save", "/ext/pack/pub-save"):
    r = owner.post(path, json={}, headers=H)
    check(f"8. sent after the view ran out, {path} is not the owner's word", r.status_code == 409 and r.json()["blocked"] == "view_changed", r.text[:200])
owner.get("/ext/pack/form", headers={**H, "accept": "application/json"})
check("8. ... not by reading a little more either", owner.post("/ext/pack/save", json={}, headers=H).status_code == 409)
owner.get("/", headers={**H, "accept": "text/html,application/xhtml+xml"})
check("8. a page loaded again is the owner's", owner.post("/ext/pack/save", json={}, headers=H).json() == {"as": "owner", "viewer": ""})
check("8. other browsers never noticed", session_for("Quy", "matkhau-chu-1").post("/ext/pack/save", json={}, headers=H).status_code == 200)
plugin.tim_http, plugin.http_cong_khai = real

# ---------------------------------------------------------------- 9. no sign-in for a test account
tam = session_for("tam", "matkhau-tam-1")
token = c.create_api_token("t", "full", user="tam")["token"]
check("9. (an ordinary account has one)", tam.get("/auth/status", headers=H).json()["user"] == "tam" and c.verify_api_token(token) is not None)
rec = json.loads(accounts.path().read_text(encoding="utf-8"))
for row in rec["accounts"]:
    if row["id"] == "tam":
        row["test"] = True
accounts.path().write_text(json.dumps(rec), encoding="utf-8")
accounts.forget()
check("9. marked as a test account by hand, its sign-in is over", accounts.is_test("tam") and tam.get("/me/prefs", headers=H).status_code == 401,
      tam.get("/me/prefs", headers=H).text[:200])
check("9. ... and its token", c.verify_api_token(token) is None)
made = c.new_session(user="thu")
check("9. a session written for one opens nothing", not c.valid_session(made) and c.session_user(made) == "" and not c.live_session_keys("thu"))

# ---------------------------------------------------------------- 10. the Partners page in a look
for brain, slug in (("Shop", "mia"), ("Kho", "kin")):
    (_BRAINS / brain / "agents" / f"{slug}.md").write_text(f"---\ntype: agent\nname: {slug.title()}\nrole: Trả lời\n---\n\nCHI DAN\n", encoding="utf-8")
keys = {b: main._brain_key(Path(p)) for b, p in (("Shop", SHOP), ("Kho", KHO))}
own = {b: store.create_session(brain=keys[b], channel=f"member-agent:{x}", user_id="vy") for b, x in (("Shop", "mia"), ("Kho", "kin"))}
plain = store.create_session(brain=keys["Shop"], channel="web", user_id="vy")
for sid in (*own.values(), plain):
    store.append_message(sid, "user", "câu quetzalcoatl ở đây")
store.mark_read(own["Shop"])
store.append_message(own["Shop"], "assistant", "trả lời mới")
for what in ((SHOP, "mia"), (KHO, "kin")):
    r = vy.post("/me/agents/pin", json={"brain": what[0], "what": "agent", "slug": what[1], "on": True}, headers=H)
    check(f"10. (vy pins {what[1]})", r.status_code == 200, r.text[:200])


def ids(cl, vid, **q):
    r = cl.get("/me/sessions", params=q, headers=seen(vid) if vid else H).json()
    return {x["id"]: x for x in r["sessions"]}


theirs = vy.get("/me/agents", params={"brain": SHOP}, headers=H).json()["agents"]
check("10. (vy's own page: one unread reply, pinned)", [(a["unread"], a["pinned"]) for a in theirs if a["slug"] == "mia"] == [(1, True)], theirs)
for who, cl in (("the owner", owner), ("an administrator", lan)):
    cl.get("/", headers={**H, "accept": "text/html"})
    r, vid = begin(cl, "vy")
    check(f"10. {who} looks", bool(vid), r.text[:200])
    got = cl.get("/me/agents", params={"brain": SHOP}, headers=seen(vid)).json()["agents"]
    check("10. ... and sees the page as vy does", got == theirs, got)
    r = cl.post("/me/sessions/new", json={"brain": SHOP, "agent": "mia"}, headers=seen(vid)).json()
    tried = r.get("id")
    check("10. a test chat with the partner", bool(tried) and tried not in own.values() and store.session_user(tried) != "vy", r)
    with_it = ids(cl, vid, brain=SHOP, channel="member-agent:mia")
    check("10. ... stands on the partner's list beside vy's own, marked", set(with_it) == {own["Shop"], tried}
          and with_it[tried].get("tried") is True and "tried" not in with_it[own["Shop"]], with_it)
    web = ids(cl, vid, brain=SHOP, channel="web")
    check("10. ... and neither on the Chat page", plain in web and not {tried, own["Shop"]} & set(web), web)
    check("10. nor on vy's own list", tried not in ids(vy, "", brain=SHOP, channel="member-agent:mia"))
    r = cl.post(f"/me/sessions/{own['Shop']}/read", headers=seen(vid))
    now = vy.get("/me/agents", params={"brain": SHOP}, headers=H).json()["agents"]
    check("10. a chat opened in a look stays unread for vy", r.status_code == 200 and now == theirs, (r.text[:200], now))
    for path, body in (("/me/agents/save", {"brain": SHOP, "name": "Moi", "prompt": "x"}), ("/me/agents/pin", {"brain": SHOP, "what": "agent", "slug": "mia", "on": False}),
                       ("/me/agents/delete", {"brain": SHOP, "what": "agent", "slug": "mia"})):
        r = cl.post(path, json=body, headers=seen(vid))
        check(f"10. {path} is held", r.status_code == 403 and r.json().get("blocked") == "view", (r.status_code, r.text[:200]))
    before = len([x for x in log_of() if x[1].endswith("read search")])
    r = cl.get("/me/chat-search", params={"q": "quetzalcoatl", "brain": SHOP}, headers=seen(vid)).json()
    check("10. a search finds vy's chats", {h["session_id"] for h in r["results"]} == {own["Shop"], plain}, r)
    check("10. ... and is in the log", len([x for x in log_of() if x[1].endswith("read search")]) == before + 1, log_of()[:3])
    far = cl.get("/me/chat-search", params={"q": "quetzalcoatl", "brain": KHO}, headers=seen(vid))
    near = cl.get("/me/agents/get", params={"brain": KHO, "slug": "kin"}, headers=seen(vid))
    prefs = cl.get("/me/prefs", headers=seen(vid)).json()["prefs"]
    if who == "the owner":
        check("10. the owner also in vy's other brain", len(far.json()["results"]) == 1 and near.status_code == 200 and "partner_pins" in prefs, (far.text[:200], prefs))
    else:
        check("10. an administrator not in a brain they may not open", far.status_code == 404 and near.status_code == 404, (far.text[:200], near.text[:200]))
        check("10. ... nor told of it by a pin", "Kho" not in json.dumps(prefs), prefs)
    shown = cl.get("/me/agents/get", params={"brain": SHOP, "slug": "mia"}, headers=seen(vid)).text
    check("10. what a partner is told stays closed, as on vy's own page", "CHI DAN" not in shown and "Mia" in shown, shown[:200])
    cl.post("/view/stop", headers=seen(vid))
vy.post("/me/agents/pin", json={"brain": SHOP, "what": "agent", "slug": "mia", "on": False}, headers=H)
owner.get("/", headers={**H, "accept": "text/html"})
r, vid = begin(owner, "thu")
r = owner.post("/me/agents/pin", json={"brain": SHOP, "what": "agent", "slug": "mia", "on": True}, headers=seen(vid))
check("10. a test account pins for itself", r.status_code == 200 and user_prefs.get("thu").get("partner_pins") == [["agent", "Shop", "mia"]], r.text[:200])
r = owner.post("/me/agents/save", json={"brain": SHOP, "name": "Moi", "prompt": "x"}, headers=seen(vid))
check("10. ... but asks the owner to approve nothing", r.status_code == 403 and r.json()["why"] == account_view.SHARED, r.text[:200])
owner.post("/view/stop", headers=seen(vid))

done()
