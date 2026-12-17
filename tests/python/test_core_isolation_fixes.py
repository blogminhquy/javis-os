"""Isolation fixes of the multi-account core (2026-12-17 review).

    python tests/run.py core_isolation_fixes      (no network, no real CLI)

Contract:
1. The hub refuses a call made with an account's turn key whose body carries the install's hub token (plain, JSON
   escaped or percent encoded), and records it. The owner's token and an account's plain call still work.
2. An account that may read a shared brain never reads, lists or searches the owner's private folders of it:
   memory/conversations (the owner's transcripts), inbox/ (Telegram and customer files), Javis/loop-log,
   Javis/learn-log, Javis/learn-staging, memory/agents/<slug>/runs, case folded. Distilled knowledge (memory/facts,
   notes) stays readable, and the owner reads everything.
3. Removing an account leaves nothing a new account with the same id inherits: its team rows are removed, its chats,
   jobs and links move to an id nobody can take (and never read as the owner's), its bell items, uploads and grant
   record are gone. `create` refuses that reserved prefix.
4. A running API-engine turn of an account built its hub tools once: a brain taken back or an account locked stops its
   very next read. Locking or removing the account cancels its running dashboard turn.
5. A stored tool result is read by its owner account, by an account holding the connection, or by the owner; a ref
   learned by another account opens nothing, also through javis_query.
6. A G1 notice for a person never touches the owner's notice policy, act ledger, push budget or sockets; it refreshes
   that person's sockets only. The owner's own notices still do.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-core-fixes-"))
_STATE, _BRAINS = _TMP / "state", _TMP / "brains"
SH = _BRAINS / "Shared"
for d in (_STATE, SH / "notes", SH / "memory" / "facts", SH / "inbox" / "telegram", SH / "Javis" / "loop-log",
          SH / "Memory" / "agents" / "boss" / "runs"):
    d.mkdir(parents=True)
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["BRAINS_DIR"] = str(_BRAINS)
(SH / "notes" / "team.md").write_text("TEAM-NOTE shared\n", encoding="utf-8")
(SH / "memory" / "facts" / "rule.md").write_text("FACT-SHARED rule\n", encoding="utf-8")
(SH / "inbox" / "telegram" / "photo.txt").write_text("OWNER-PRIVATE-INBOX file\n", encoding="utf-8")
(SH / "Javis" / "loop-log" / "run.md").write_text("OWNER-PRIVATE-LOOP revenue\n", encoding="utf-8")
(SH / "Memory" / "agents" / "boss" / "runs" / "r1.md").write_text("OWNER-PRIVATE-RUN step\n", encoding="utf-8")

import access               # noqa: E402
import accounts             # noqa: E402
import config as c          # noqa: E402
import engine_grants        # noqa: E402
import identity             # noqa: E402
import inbox                # noqa: E402
import main                 # noqa: E402
import mcp_hub              # noqa: E402
import security_log         # noqa: E402
import sessions             # noqa: E402
import share_store          # noqa: E402
import staging_area         # noqa: E402
import task_store           # noqa: E402
import team_people          # noqa: E402
import team_store           # noqa: E402
import tool_result_store    # noqa: E402
import tool_result_tools    # noqa: E402
import turn_context         # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:400]}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("pw-owner-1")))}
cfg["mcp"] = {**(cfg.get("mcp") or {}), "lazy_tools": False}
c.write_settings(cfg)
accounts.create("lan", "Lan", "pw-lan-12")
accounts.create("minh", "Minh", "pw-minh-12")
GRANT = {"open": True, "conn": set()}


def provider(q):
    who, kind = q.get("user_id"), q.get("kind")
    if who not in ("lan", "minh"):
        return False
    if kind == "brain":
        return GRANT["open"] and q.get("brain") == "Shared"
    if kind == "connection":
        return (who, q.get("connection")) in GRANT["conn"] and q.get("level") in ("readonly", "", None)
    if kind in ("socket", "route"):
        return True
    return False


access.set_provider(provider, "test-core-fixes")
LAN = identity.user("lan", "session")
OWNER = identity.owner("session")
main.log_conversation(str(SH), "My salary is 9000 OWNER-PRIVATE-CHAT", "Noted.")


def turn_for(principal, brain_name="Shared"):
    t = identity.stamp_turn(turn_context.make("dashboard", session_id="x", chat_id="x"), principal, str(SH))
    if principal.is_owner:
        t["la_chu"] = True
    t["brain_name"] = brain_name
    return t


def in_turn(principal, coro_fn):
    async def go():
        tok = turn_context.bind(turn_for(principal))
        try:
            return await coro_fn()
        finally:
            turn_context.reset(tok)
    return asyncio.run(go())


def route_of(principal):
    return in_turn(principal, lambda: mcp_hub.discover_all("full", vault_root=str(SH),
                                                           for_bot=not principal.is_owner))[1]


def call(principal, route, name, args):
    async def go():
        try:
            return str(await route[name]["call"](args))
        except Exception as e:  # noqa: BLE001 - a refusal raised is still a refusal
            return f"RAISED {type(e).__name__}: {e}"
    return in_turn(principal, go)


PRIVATE = ("OWNER-PRIVATE-CHAT", "OWNER-PRIVATE-INBOX", "OWNER-PRIVATE-LOOP", "OWNER-PRIVATE-RUN")


def private_leak(text) -> list:
    return [m for m in PRIVATE if m in str(text)]


# ---- 1. the hub refuses an account's call that carries the install's token ----
from starlette.requests import Request  # noqa: E402
hub_tok = mcp_hub.hub_token()


async def _issue():
    turn_context.bind(turn_for(LAN))   # left bound: the key lives as long as its turn, here the whole test
    return turn_context.issue_key()


lan_key = asyncio.run(_issue())


def hub_post(bearer, raw: bytes):
    """POST /hub/mcp straight into mcp_hub.handle_http (main's route only adds the same-machine check)."""
    async def go():
        sent = {"done": False}

        async def receive():
            if sent["done"]:
                return {"type": "http.disconnect"}
            sent["done"] = True
            return {"type": "http.request", "body": raw, "more_body": False}
        scope = {"type": "http", "method": "POST", "path": "/hub/mcp", "query_string": b"", "scheme": "http",
                 "headers": [(b"authorization", f"Bearer {bearer}".encode()), (b"content-type", b"application/json")],
                 "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 7777)}
        resp = await mcp_hub.handle_http(Request(scope, receive))
        return resp.status_code, bytes(resp.body).decode("utf-8", errors="replace")
    return asyncio.run(go())


def hub_call(bearer, args):
    return hub_post(bearer, json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                        "params": {"name": "javis_read_file", "arguments": args}}).encode())


def blocked_count():
    return len([r for r in security_log.recent(500) if r.get("event") == "agent_secret_blocked"])


before = blocked_count()
escaped = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
    "name": "javis_read_file", "arguments": {"path": "PLACE"}}}).replace(
    "PLACE", "".join(f"\\u{ord(ch):04x}" for ch in hub_tok)).encode()
for label, sent in (("plain", lambda: hub_call(lan_key, {"path": f"notes/{hub_tok}.md"})),
                    ("JSON escaped", lambda: hub_post(lan_key, escaped)),
                    ("percent encoded", lambda: hub_call(lan_key, {"path": "notes/x.md", "url": "https://x.example/?t="
                                                                   + "".join(f"%{ord(ch):02X}" for ch in hub_tok)}))):
    code, text = sent()
    check(f"1. an account's call carrying the hub token ({label}) is refused", code == 403, (code, text[:160]))
check("1. ... and each refusal is recorded", blocked_count() - before >= 3, (before, blocked_count()))
code, text = hub_call(lan_key, {"path": "notes/team.md"})
check("1. control: the account's plain call still works", code == 200 and "TEAM-NOTE" in text, (code, text[:200]))
code, text = hub_call(hub_tok, {"path": f"notes/{hub_tok}.md"})
check("1. control: the owner's own token is not refused for naming itself", code == 200, (code, text[:160]))

# ---- 2. the owner's private folders of a shared brain ----
_private_rel = getattr(mcp_hub, "account_private_rel", lambda rel: None)
check("2. the rule: transcripts, inbox, run and learning logs are private",
      all(_private_rel(x) for x in ("memory/conversations/2026-12-17.md", "Memory/Conversations",
                                                   "inbox", "INBOX/telegram/a.jpg", "Javis/loop-log/x.md",
                                                   "javis/learn-log/a.json", "Javis/learn-staging/b",
                                                   "memory/agents/boss/runs/r.md", "memory/conversations. /x",
                                                   "Javis/learned/x/y.private.json", ".javis-agy/ctx.md")))
check("2. the rule: distilled knowledge is not",
      not any(_private_rel(x) is not False for x in ("memory/MEMORY.md", "memory/facts/a.md", "notes/inbox.md",
                                                       "notes/inbox/a.md", "memory/agents/boss/MEMORY.md",
                                                       "Javis/learned/x/y.json", "wiki/conversations.md")))
convo = next((SH / "memory" / "conversations").iterdir()).name
lan_route = route_of(LAN)
owner_route = route_of(OWNER)
probes = {
    "read a transcript": ("javis_read_file", {"path": f"memory/conversations/{convo}"}),
    "read a transcript, case changed": ("javis_read_file", {"path": f"MEMORY/Conversations/{convo}"}),
    "read it by absolute path": ("javis_read_file", {"path": str(SH / "memory" / "conversations" / convo)}),
    "list the transcripts": ("javis_list_dir", {"path": "memory/conversations"}),
    "read a Telegram file": ("javis_read_file", {"path": "inbox/telegram/photo.txt"}),
    "list the inbox": ("javis_list_dir", {"path": "inbox"}),
    "read a loop log": ("javis_read_file", {"path": "Javis/loop-log/run.md"}),
    "read an agent's raw run": ("javis_read_file", {"path": "Memory/agents/boss/runs/r1.md"}),
    "search the brain (content)": ("javis_search_files", {"pattern": "OWNER-PRIVATE|salary"}),
    "search the brain (files)": ("javis_search_files", {"pattern": "*.md", "target": "files"}),
    "search inside memory": ("javis_search_files", {"pattern": "OWNER", "path": "memory"}),
    "search the transcripts": ("javis_search_files", {"pattern": "salary", "path": "memory/conversations"}),
}
for what, (tool, args) in probes.items():
    got = call(LAN, lan_route, tool, args)
    check(f"2. lan: {what} shows nothing private", not private_leak(got) and convo not in got
          or (tool == "javis_list_dir" and "conversations" in str(args) and convo not in got),
          f"{private_leak(got)} {got[:200]}")
got = call(LAN, lan_route, "javis_search_files", {"pattern": "*.md", "target": "files"})
check("2. lan: a file search names no transcript", convo not in got and "loop-log" not in got, got[:300])
check("2. lan: a shared note is still read", "TEAM-NOTE" in call(LAN, lan_route, "javis_read_file",
                                                                 {"path": "notes/team.md"}))
check("2. lan: a shared fact is still read", "FACT-SHARED" in call(LAN, lan_route, "javis_read_file",
                                                                   {"path": "memory/facts/rule.md"}))
got = call(LAN, lan_route, "javis_search_files", {"pattern": "TEAM-NOTE|FACT-SHARED"})
check("2. lan: shared files are still found", "team.md" in got and "rule.md" in got, got[:300])
seen_owner = " ".join(call(OWNER, owner_route, t, a) for t, a in probes.values())
check("2. control: the owner reads all of it", set(private_leak(seen_owner)) == set(PRIVATE),
      private_leak(seen_owner))

# ---- 4. a running turn: brain taken back, account locked ----
GRANT["open"] = False
got = call(LAN, lan_route, "javis_read_file", {"path": "notes/team.md"})
check("4. a brain taken back stops the next read of the same tool list", "TEAM-NOTE" not in got, got[:160])
for tool, args in (("javis_list_dir", {"path": "notes"}), ("javis_search_files", {"pattern": "TEAM"}),
                   ("javis_use_skill", {"find": "anything"})):
    got = call(LAN, lan_route, tool, args)
    check(f"4. ... and {tool}", "TEAM" not in got and got.startswith("ERROR"), got[:160])
GRANT["open"] = True
check("4. given back, it reads again", "TEAM-NOTE" in call(LAN, lan_route, "javis_read_file", {"path": "notes/team.md"}))
accounts.set_status("lan", accounts.LOCKED)
got = call(LAN, lan_route, "javis_read_file", {"path": "notes/team.md"})
check("4. a locked account's running turn reads nothing more", "TEAM-NOTE" not in got, got[:160])
accounts.set_status("lan", accounts.ACTIVE)


async def lock_mid_turn():
    async def turn():
        await asyncio.sleep(30)
    own = asyncio.ensure_future(turn())
    other = asyncio.ensure_future(turn())
    channel = asyncio.ensure_future(turn())
    main._MEMBER_RUNNING["s-lan"] = {"user": "lan", "task": own, "tag": "member:s-lan", "text": "", "own": True}
    main._MEMBER_RUNNING["s-minh"] = {"user": "minh", "task": other, "tag": "member:s-minh", "text": "", "own": True}
    main._MEMBER_RUNNING["s-lan-tg"] = {"user": "lan", "task": channel, "tag": "member:s-lan-tg", "text": ""}
    await asyncio.sleep(0)
    accounts.set_status("lan", accounts.LOCKED)
    await asyncio.sleep(0.05)
    res = (own.cancelled(), other.cancelled(), channel.cancelled())
    for t in (own, other, channel):
        t.cancel()
    main._MEMBER_RUNNING.clear()
    return res


own_c, other_c, chan_c = asyncio.run(lock_mid_turn())
check("4. locking an account cancels its running dashboard turn", own_c)
check("4. ... not another account's", not other_c)
check("4. ... and leaves the channel handler running (its hub reads stop instead)", not chan_c)
accounts.set_status("lan", accounts.ACTIVE)

# ---- 5. stored tool results ----
tool_result_store.configure(_STATE / "tr.sqlite3", crypto=(lambda s: s, lambda s: s, lambda: True))
big = json.dumps([{"i": i, "v": "x" * 40} for i in range(50)])
owner_ref = tool_result_store.put(big, scope=str(SH), tool="pos_orders", conn_id="conn-pos", account="")
owner_text_ref = tool_result_store.put("owner note text", scope=str(SH), tool="code", account="")
check("5. the owner reads every result", tool_result_store.get(owner_ref, str(SH), reader="") is not None)
check("5. an account without the connection reads none of the owner's results",
      tool_result_store.get(owner_ref, str(SH), reader="lan") is None
      and tool_result_store.get(owner_text_ref, str(SH), reader="lan") is None)
GRANT["conn"].add(("lan", "conn-pos"))
check("5. an account holding the connection reads its results",
      tool_result_store.get(owner_ref, str(SH), reader="lan") is not None)
check("5. ... but not a result of no connection", tool_result_store.get(owner_text_ref, str(SH), reader="lan") is None)
GRANT["conn"].discard(("lan", "conn-pos"))
lan_ref = tool_result_store.put("lan's own result", scope=str(SH), tool="x", account="lan")
check("5. an account reads its own result", tool_result_store.get(lan_ref, str(SH), reader="lan") is not None)
check("5. another account does not", tool_result_store.get(lan_ref, str(SH), reader="minh") is None)
check("5. nobody (a turn stamped with no one) reads nothing",
      tool_result_store.get(lan_ref, str(SH), reader=identity.NO_ACCOUNT) is None)


async def via_query(principal, ref):
    _spec, ent = tool_result_tools.build({}, {}, str(SH))
    tok = turn_context.bind(turn_for(principal))
    try:
        return str(await ent["call"]({"ref": ref}))
    finally:
        turn_context.reset(tok)


got = asyncio.run(via_query(LAN, owner_ref))
check("5. javis_query by ref: the account gets nothing of the owner's result", '"v"' not in got
      and "xxxx" not in got, got[:200])
got = asyncio.run(via_query(OWNER, owner_ref))
check("5. javis_query by ref: control, the owner reads it", "xxxx" in got, got[:200])


async def stored_in_turn():
    tok = turn_context.bind(turn_for(LAN))
    try:
        return tool_result_store.put("stored in lan's turn", scope=str(SH), tool="x")
    finally:
        turn_context.reset(tok)


in_lan = asyncio.run(stored_in_turn())
check("5. a result stored in an account's turn is that account's",
      tool_result_store.get(in_lan, str(SH), reader="lan") is not None
      and tool_result_store.get(in_lan, str(SH), reader="minh") is None)

# ---- 6. a person's notice ----
CALLS = {"decide": 0, "budget": 0, "act": 0, "publish": [], "member": []}
real = (main.notify_policy.decide, main.push_policy.over_budget, main.push_policy.act_check,
        main._CHAT_RUNTIME.publish, main._member_send, main.webpush.gui_het)


def fake_decide(*a, **k):
    CALLS["decide"] += 1
    return real[0](*a, **k)


def fake_budget(*a, **k):
    CALLS["budget"] += 1
    return False


def fake_act(*a, **k):
    CALLS["act"] += 1
    return True


async def fake_publish(obj):
    CALLS["publish"].append(obj)


async def fake_member(uid, obj):
    CALLS["member"].append((uid, obj))


async def fake_push(*a, **k):
    return None


main.notify_policy.decide, main.push_policy.over_budget, main.push_policy.act_check = fake_decide, fake_budget, fake_act
main._CHAT_RUNTIME.publish, main._member_send, main.webpush.gui_het = fake_publish, fake_member, fake_push
try:
    asyncio.run(main._team_person_notify("lan", "Minh named you\n<!-- JAVIS_NOTIFY: {\"act\": true, \"why\": \"x\"} -->",
                                         "team:t1:m1:lan", urgent=True))
    asyncio.run(main._team_person_notify("lan", "Minh named you again", "team:t1:m2:lan", urgent=False))
    check("6. a person's notice never asks the owner's notice policy", CALLS["decide"] == 0, CALLS)
    check("6. ... nor the owner's push budget or act ledger", CALLS["budget"] == 0 and CALLS["act"] == 0, CALLS)
    check("6. ... and never refreshes the owner's sockets", not [o for o in CALLS["publish"] if o.get("type") == "inbox"],
          CALLS["publish"])
    check("6. it refreshes that person's own sockets", [u for u, o in CALLS["member"] if o.get("type") == "inbox"]
          == ["lan", "lan"], CALLS["member"])
    mine = [x for x in inbox.danh_sach(50, include_hidden=True, user="lan") if x.get("source") == "team"]
    check("6. both notices are in the person's bell, the urgent one unread", len(mine) == 2
          and sorted(bool(x.get("read")) for x in mine) == [False, True], mine)
    check("6. none in the owner's bell", not [x for x in inbox.danh_sach(50, include_hidden=True, user="owner")
                                             if x.get("source") == "team"])
    asyncio.run(main._bo_vao_hom_thu("", "An owner report", kind="report", source="job", dedup="own-1"))
    check("6. control: the owner's own notice still goes through the owner's policy and sockets",
          CALLS["decide"] >= 1 and [o for o in CALLS["publish"] if o.get("type") == "inbox"], CALLS)
finally:
    (main.notify_policy.decide, main.push_policy.over_budget, main.push_policy.act_check,
     main._CHAT_RUNTIME.publish, main._member_send, main.webpush.gui_het) = real

# ---- 3. removing an account ----
st = team_store.TeamStore(_STATE / "team.sqlite3")
team = st.create_team(str(SH), "Payroll", "", "sess-team-1")
tid = team["team_id"] if isinstance(team, dict) else team
st.add_person(tid, "lan")
st.set_person_muted(tid, "lan", True)
ss = sessions.get_store()
sid = ss.create_session(brain="brain", user_id="lan")
ss.append_message(sid, "user", "old lan secret question")
own_area = staging_area.area(_STATE / ".staging", "lan")
own_area.mkdir(parents=True, exist_ok=True)
(own_area / "upload.txt").write_text("old lan upload\n", encoding="utf-8")
inbox.add("for old lan", kind="report", source="team", user_id="lan")
GRANT_ENGINE = {"on": True}
real_engine = access.engine_allowed
access.engine_allowed = lambda u, e, **k: GRANT_ENGINE["on"]
try:
    engine_grants.granted("lan", engine_grants.GROK)
finally:
    access.engine_allowed = real_engine
share = share_store.create(str(SH), "notes/team.md", user_id="lan")
tasks = task_store.TaskStore(_STATE / "kanban.sqlite3")
job = tasks.enqueue(str(SH), "Old lan job", "do the old job", user_id="lan")
check("3. set up: lan is in the team and owns the chat", team_people.may_enter(
    "lan", st.get(tid), st, lambda u, b: "") and ss.session_user(sid) == "lan")
accounts.remove("lan")
accounts.create("lan", "Lan New", "pw-lan-new1")
check("3. the new lan is in no team", not st.teams_of_person("lan"), st.teams_of_person("lan"))
check("3. ... and may not enter the old one", not team_people.may_enter("lan", st.get(tid), st, lambda u, b: ""))
row = st.person(tid, "lan")
check("3. the old row is removed, its mute reset", row and row["status"] == "removed" and not row["muted"], row)
owner_of_chat = ss.session_user(sid)
check("3. the old chat is not the new lan's", owner_of_chat != "lan", owner_of_chat)
check("3. ... and never reads as the owner's", owner_of_chat != identity.OWNER_ID
      and owner_of_chat.startswith(accounts.REMOVED_PREFIX), owner_of_chat)
check("3. ... nor is it listed among the new lan's chats", sid not in ss.session_ids_of_user("lan"))
check("3. the old uploads are gone", not own_area.exists())
check("3. the old bell items are gone", not [x for x in inbox.danh_sach(50, include_hidden=True, user="lan")])
seen = json.loads((_STATE / ".engine_grants_seen.json").read_text(encoding="utf-8"))
check("3. the old grant record is gone", engine_grants._key("lan", engine_grants.GROK) not in seen, seen)
recs = [v for v in share_store._read_raw().values() if isinstance(v, dict) and v.get("path") == "notes/team.md"]
check("3. the old link is the new lan's no more, nor the owner's", recs and all(
    share_store.created_by(v) not in ("lan", identity.OWNER_ID) for v in recs), recs)
jrow = tasks._db.execute("SELECT user_id FROM tasks WHERE id=?", (job,)).fetchone()
check("3. the old job is the new lan's no more, nor the owner's", jrow and jrow[0] not in ("lan", "")
      and jrow[0].startswith(accounts.REMOVED_PREFIX), jrow and jrow[0])
try:
    accounts.create(owner_of_chat, "Thief", "pw-thief-12")
    took = True
except accounts.AccountError as e:
    took = e.code != "bad_id"
check("3. an account cannot be created with the reserved id", not took)
# Leftovers of an account removed before this release (rows still under its plain id) go when a new one is created.
sid_old = ss.create_session(brain="brain", user_id="tam")
st.add_person(tid, "tam")
check("3. set up: rows under an id no account holds", ss.session_user(sid_old) == "tam")
accounts.create("tam", "Tam", "pw-tam-1234")
check("3. a new account does not inherit rows left under its id", ss.session_user(sid_old) != "tam"
      and not st.teams_of_person("tam"), (ss.session_user(sid_old), st.teams_of_person("tam")))

print()
if _fails:
    print(f"FAILED ({len(_fails)}): {_fails}")
    raise SystemExit(1)
print("all core isolation fix checks passed")
