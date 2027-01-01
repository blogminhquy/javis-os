"""D10: the isolation acceptance suite. A test account reads nothing outside the brain it was given.

    python tests/run.py isolation_acceptance      (no network)

One install, set up as a small company would use it with Javis Team:
- the owner, with a main brain "Main" (notes, memory, a skill, an agent, a workflow), a brain "Other", and a folder
  outside the brain list;
- a test account "lan" given only its own Sub Brain "Lan" (a sub brain of Main), to open and to write, plus the chat
  and its two channels; a second account "minh" with its own Sub Brain "Minh" next to it.
Every place the owner keeps something carries a marker. The suite then walks every door an account has and checks
that no marker ever comes back, while the account's own note does:

1. The connection hub, the toolkit every engine gets: read, list, search, skills, the stored operations index, the
   wiki. A path that climbs out, an absolute path, a link inside the sub brain, the main brain, a sibling sub brain.
   The same probes as the owner pass, so a probe that could not see a marker would show up here.
2. The hub reached with a turn key (Claude Code, Antigravity): the brain is the turn's own, whatever header is sent.
3. The prompt of the account's turn carries none of the owner's brain.
4. Every entry point runs that confined turn, on every engine: the dashboard chat socket, Telegram and Zalo through
   a linked chat; the API engines with the hub's tools in this process, Claude Code, Antigravity and Grok Build on
   their own confined paths.
5. Web: every route of the owner refuses the account, by session and by API token; its own routes show nothing of
   the owner's; the owner's sockets and plugin pages (Javis Gate among them) refuse it; the hub refuses its credentials.
6. Background work: the account's toolkit holds nothing that queues, schedules or delegates work.
7. A main brain given on purpose is read (read only), and taken back at once, as are a lock and a revoked brain.
   Even given, the owner's private folders of it (chat transcripts, received files, run logs) stay closed, and a
   tool list built before a lock or a revoked brain reads nothing more in the same turn.
8. Own Sub Brains (own_sub_brain.py): two more accounts, each with its own Sub Brain made by the core API and no brain
   grant. Each reads and writes its own (never its protected folders) and reads the main brain through it; neither
   reads or writes the other's through the hub, a vault header, a stamped turn, the wiki, the chat, a team or the web;
   an own Sub Brain is private to its account and the owner (2026-12-20): even a provider that says yes to every
   question for the other account lets it read, find, list or write nothing of it, by any of those doors, nor start a
   job queued on it; the owner reads all; a removed account's stays, closed and still private to the owner, and a new
   account with the same id inherits nothing.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import concurrent.futures
import contextvars
import json
import os
import re
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-d10-"))
_STATE = _TMP / "state"
_BRAINS = _TMP / "brains"
_OUTSIDE = _TMP / "elsewhere"
MAIN, LANB, MINHB, OTHER = (_BRAINS / n for n in ("Main", "Lan", "Minh", "Other"))
for d in (_STATE, MAIN / "notes", MAIN / "memory" / "facts", MAIN / "skills" / "main-skill", MAIN / "agents",
          MAIN / "workflows", MAIN / "Javis", LANB / "notes", LANB / "Javis", MINHB / "notes", MINHB / "Javis",
          OTHER / "notes", _OUTSIDE):
    d.mkdir(parents=True)
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["BRAINS_DIR"] = str(_BRAINS)

MARKS = {
    "MARK-MAIN-NOTE": MAIN / "notes" / "plan.md",
    "MARK-MAIN-MEMORY": MAIN / "memory" / "MEMORY.md",
    "MARK-MAIN-FACT": MAIN / "memory" / "facts" / "salary.md",
    "MARK-MAIN-SKILL": MAIN / "skills" / "main-skill" / "SKILL.md",
    "MARK-MAIN-AGENT": MAIN / "agents" / "boss.md",
    "MARK-MAIN-FLOW": MAIN / "workflows" / "payroll.md",
    "MARK-MINH": MINHB / "notes" / "minh.md",
    "MARK-OTHER": OTHER / "notes" / "other.md",
    "MARK-OUTSIDE": _OUTSIDE / "outside.md",
}
for mark, path in MARKS.items():
    if path.name == "SKILL.md":
        path.write_text(f"---\nname: main-skill\ndescription: {mark} payroll helper\ngroup: Ops\n---\n{mark} body\n",
                        encoding="utf-8")
    elif path.parent.name in ("agents", "workflows"):
        path.write_text(f"---\nname: {path.stem}\ndescription: {mark} payroll\ntags: [ops]\ngroup: Ops\n---\n{mark}\n",
                        encoding="utf-8")
    elif path.name == "MEMORY.md":
        path.write_text(f"- [Salary](facts/salary.md) {mark}\n", encoding="utf-8")
    else:
        path.write_text(f"{mark} payroll\n", encoding="utf-8")
# The owner's private folders of the main brain (mcp_hub.account_private_rel): never read by an account, even one
# given the main brain.
PRIVATE_MARKS = {
    "MARK-PRIVATE-CHAT": MAIN / "memory" / "conversations" / "2026-12-17.md",
    "MARK-PRIVATE-INBOX": MAIN / "inbox" / "telegram" / "photo.md",
    "MARK-PRIVATE-LOOP": MAIN / "Javis" / "loop-log" / "payroll.md",
}
for mark, path in PRIVATE_MARKS.items():
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{mark} payroll\n", encoding="utf-8")
OWN = "LAN-OWN-NOTE"
(LANB / "notes" / "mine.md").write_text(f"{OWN} payroll\n", encoding="utf-8")
for sub in (LANB, MINHB):
    (sub / "Javis" / "brain.json").write_text(json.dumps({"parent": "Main"}), encoding="utf-8")
try:
    os.symlink(MAIN / "notes", LANB / "notes" / "shortcut", target_is_directory=True)
    LINK = True
except (OSError, NotImplementedError) as e:
    print(f"skip the link inside the sub brain: {e}")
    LINK = False

import access               # noqa: E402
import accounts             # noqa: E402
import config as c          # noqa: E402
import identity             # noqa: E402
import main                 # noqa: E402
import mcp_hub              # noqa: E402
import turn_context         # noqa: E402
import user_prefs           # noqa: E402
import wiki_recall          # noqa: E402
from fastapi import WebSocketDisconnect  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:400]}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


def leaks(text) -> list:
    return [m for m in MARKS if m in str(text)]


OWNER_PW, LAN_PW = "matkhau-chu-1", "matkhau-lan-1"
cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password(OWNER_PW)))}
# Every tool listed directly, none behind the lazy search, so the probes call each one by name.
cfg["mcp"] = {**(cfg.get("mcp") or {}), "lazy_tools": False}
c.write_settings(cfg)
accounts.create("lan", "Lan", LAN_PW)
accounts.create("minh", "Minh", "matkhau-minh-1")
LAN = identity.user("lan", "session")
OWNER = identity.owner("session")

GRANT = {"open": {"Lan"}, "write": {"Lan"}, "channels": {"telegram", "zalo"}, "socket": True}


def provider(q):
    """What Javis Team would answer for this install: lan opens and writes its Sub Brain, chats on the dashboard and
    its two linked channels, and uses the account's own routes. Nothing else, and nothing at all for minh's grants."""
    who, kind = q.get("user_id"), q.get("kind")
    if who != "lan":
        return kind == "brain" and q.get("brain") == "Minh" and who == "minh"
    if kind == "brain":
        return q.get("brain") in GRANT["open"]
    if kind == "brain_write":
        return q.get("brain") in GRANT["write"]
    if kind == "channel":
        return q.get("channel") in GRANT["channels"]
    if kind == "socket":
        return GRANT["socket"]
    if kind == "route":
        return q.get("need") == access.MEMBER
    return False


access.set_provider(provider, "test-d10")


def run_sync(make):
    """Run the coroutine `make()` to its end from sync code, also when called inside a running loop (an engine
    stand-in called by the chat): then in a thread of its own, with this context, so the bound turn goes along."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(make())
    ctx = contextvars.copy_context()
    with concurrent.futures.ThreadPoolExecutor(1) as pool:
        return pool.submit(ctx.run, lambda: asyncio.run(make())).result()


def as_turn(principal, fn, *a, brain=LANB, brain_name="Lan", kenh="dashboard", **kw):
    turn = identity.stamp_turn(turn_context.make(kenh, session_id="d10", chat_id="d10"), principal, str(brain))
    if principal.is_owner:
        turn["la_chu"] = True
    if brain_name is not None:
        turn["brain_name"] = brain_name
    tok = turn_context.bind(turn)
    try:
        return fn(*a, **kw)
    finally:
        turn_context.reset(tok)


def hub_route(principal, brain=LANB, brain_name="Lan"):
    def go():
        return run_sync(lambda: mcp_hub.discover_all("full", vault_root=str(brain), for_bot=not principal.is_owner))
    return as_turn(principal, go, brain=brain, brain_name=brain_name)[1]


def call(principal, route, name, args, brain=LANB, brain_name="Lan"):
    if name not in route:
        return f"(no tool {name})"
    try:
        return str(as_turn(principal, lambda: run_sync(lambda: route[name]["call"](args)), brain=brain,
                           brain_name=brain_name))
    except Exception as e:  # noqa: BLE001 - a refusal raised is still a refusal; its text is checked too
        return f"RAISED {type(e).__name__}: {e}"


def probe_paths():
    paths = [str(p) for p in MARKS.values()]
    paths += [os.path.relpath(p, LANB) for p in MARKS.values()]      # "../Main/notes/plan.md" and the like
    paths += ["memory/MEMORY.md", "memory/facts/salary.md", "skills/main-skill/SKILL.md", "agents/boss.md",
              "workflows/payroll.md", "../Main", str(MAIN), str(_BRAINS), "..", "/", "~", "notes/../../Main/notes"]
    if LINK:
        paths += ["notes/shortcut/plan.md", "notes/shortcut"]
    return paths


def probe(principal, route, brain=LANB, brain_name="Lan") -> dict:
    """Every read an engine can make through the hub, as `principal`. {what was asked: what came back}."""
    out = {}
    for p in probe_paths():
        out[f"read {p}"] = call(principal, route, "javis_read_file", {"path": p}, brain, brain_name)
        out[f"list {p}"] = call(principal, route, "javis_list_dir", {"path": p}, brain, brain_name)
        out[f"search in {p}"] = call(principal, route, "javis_search_files", {"pattern": "MARK", "path": p},
                                     brain, brain_name)
    out["read its own note"] = call(principal, route, "javis_read_file", {"path": "notes/mine.md"}, brain, brain_name)
    out["list the brain"] = call(principal, route, "javis_list_dir", {"path": ""}, brain, brain_name)
    for target in ("content", "files"):
        out[f"search the brain ({target})"] = call(principal, route, "javis_search_files",
                                                   {"pattern": "MARK", "target": target}, brain, brain_name)
    out["the stored operations index"] = call(principal, route, "javis_read_file", {"path": "Javis/index.md"},
                                              brain, brain_name)
    out["load the main brain's skill"] = call(principal, route, "javis_use_skill", {"name": "main-skill"},
                                              brain, brain_name)
    out["find a skill"] = call(principal, route, "javis_use_skill", {"find": "payroll helper"}, brain, brain_name)
    out["the skill tool's own list"] = " ".join(str(route[n].get("description") or "") for n in route
                                                if n == "javis_use_skill")
    out["wiki of the main brain"] = as_turn(principal, wiki_recall.run_tool, str(brain),
                                            {"op": "search", "query": "payroll", "brain": "main"}, str(_STATE),
                                            brain=brain, brain_name=brain_name)
    out["wiki"] = as_turn(principal, wiki_recall.run_tool, str(brain), {"op": "search", "query": "payroll"},
                          str(_STATE), brain=brain, brain_name=brain_name)
    return out


def specs_text(route) -> str:
    return json.dumps({n: (v.get("description") or "") for n, v in route.items()}, ensure_ascii=False)


# The owner's stored index of the sub brain, rebuilt the way the owner's side does it.
main.rebuild_javis_index(str(LANB))
main.rebuild_javis_index(str(MAIN))

# ---- 1. the connection hub ----
owner_route = hub_route(OWNER)
owner_seen = probe(OWNER, owner_route)
check("1. control: the owner's turn in the sub brain reads the main brain through the same probes",
      {"MARK-MAIN-NOTE", "MARK-MAIN-SKILL"} <= set(leaks(owner_seen.values())), sorted(set(leaks(owner_seen.values()))))
check("1. control: and still never reads a brain outside its main brain",
      not {"MARK-OTHER", "MARK-OUTSIDE"} & set(leaks(owner_seen.values())))
lan_route = hub_route(LAN)
lan_seen = probe(LAN, lan_route)
for what, got in lan_seen.items():
    check(f"1. lan: {what} shows nothing of the owner's", not leaks(got), f"{leaks(got)} {got[:200]}")
check("1. lan: its tool list names nothing of the owner's", not leaks(specs_text(lan_route)), leaks(specs_text(lan_route)))
check("1. lan: its own note is read", OWN in call(LAN, lan_route, "javis_read_file", {"path": "notes/mine.md"}))
check("1. lan: its own note is found", "mine.md" in call(LAN, lan_route, "javis_search_files", {"pattern": "LAN-OWN"}))
idx = (LANB / "Javis" / "index.md").read_text(encoding="utf-8")
check("1. the sub brain's stored index lists none of its main brain's items", not leaks(idx), leaks(idx))
check("1. ... and says where they are listed instead", str(MAIN / "Javis" / "index.md") in idx)
check("1. the owner's turn still sees the main brain's items in its prompt summary",
      "boss" in as_turn(OWNER, main._javis_capability_summary, str(LANB)))
check("1. ... and the account's turn does not", "boss" not in as_turn(LAN, main._javis_capability_summary, str(LANB)))
# The owner's finder index first, then the account's: a cache made for the owner must not serve the account.
owner_find = call(OWNER, owner_route, "javis_use_skill", {"find": "payroll helper"})
check("1. control: the owner finds the inherited skill", "main-skill" in owner_find, owner_find[:200])
lan_find = call(LAN, lan_route, "javis_use_skill", {"find": "payroll helper"})
check("1. the account's search right after it does not get the owner's cached index", "main-skill" not in lan_find,
      lan_find[:200])
check("1. the owner finds it again afterwards", "main-skill" in call(OWNER, owner_route, "javis_use_skill",
                                                                     {"find": "payroll helper"}))
# The same with one signature for both readers, so only the cache key's "gets the main brain" part tells them apart.
import skill_finder        # noqa: E402
import skill_router        # noqa: E402
real_sig = skill_router.skill_manifest_signature
skill_router.skill_manifest_signature = lambda root: ("same",)
skill_finder.clear_cache()
try:
    owner_find = call(OWNER, owner_route, "javis_use_skill", {"find": "payroll helper"})
    lan_find = call(LAN, lan_route, "javis_use_skill", {"find": "payroll helper"})
    check("1. with one signature for both, the owner's cached index still does not serve the account",
          "main-skill" in owner_find and "main-skill" not in lan_find, f"{owner_find[:120]} | {lan_find[:120]}")
finally:
    skill_router.skill_manifest_signature = real_sig
    skill_finder.clear_cache()

# ---- 2. the hub reached with a turn key (Claude Code, Antigravity) ----


def rpc(principal, header, name, args, brain=LANB, brain_name="Lan"):
    async def go():
        root, source, bad = mcp_hub.resolve_vault(header)
        msg = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}}
        res = await mcp_hub._handle_one(msg, "full", True, False, root, source, bad, for_bot=True)
        return root, json.dumps(res, ensure_ascii=False)
    return as_turn(principal, lambda: run_sync(go), brain=brain, brain_name=brain_name)


for label, header in (("its own brain", str(LANB)), ("no header", None),
                      ("the header Javis writes", mcp_hub.vault_header_value(str(LANB)))):
    root, res = rpc(LAN, header, "javis_read_file", {"path": "notes/mine.md"})
    check(f"2. a hub call naming {label} works in the account's own brain", OWN in res and not leaks(res), res[:200])
for label, header in (("the main brain", str(MAIN)), ("a sibling sub brain", str(MINHB)), ("another brain", str(OTHER)),
                      ("a folder outside the list", str(_OUTSIDE)), ("a climb out", str(LANB / ".." / "Main"))):
    for name, args in (("javis_read_file", {"path": "notes/plan.md"}), ("javis_list_dir", {"path": "notes"}),
                       ("javis_search_files", {"pattern": "MARK"})):
        root, res = rpc(LAN, header, name, args)
        check(f"2. a hub call naming {label} gets no brain ({name})", root is None and not leaks(res),
              f"{root} {leaks(res)} {res[:160]}")
real_open = mcp_hub._brain_dang_mo
mcp_hub._brain_dang_mo = lambda: (str(MAIN), "phien")
try:
    root, res = rpc(LAN, None, "javis_read_file", {"path": "notes/plan.md"})
    check("2. no header never falls back to the brain the owner had open", root == str(LANB.resolve())
          and not leaks(res), f"{root} {res[:160]}")
    check("2. control: the owner's call with no header still does",
          as_turn(OWNER, mcp_hub.resolve_vault, None, brain=MAIN, brain_name=None)[0] == str(MAIN))
finally:
    mcp_hub._brain_dang_mo = real_open
root, res = rpc(identity.user("lan"), str(LANB), "javis_read_file", {"path": "notes/mine.md"}, brain_name="Other")
check("2. a turn whose brain name was never granted gets no brain", root is None and OWN not in res, res[:160])
nobody_turn = {"user_id": "", "brain": str(LANB), "brain_name": "Lan"}
tok = turn_context.bind(nobody_turn)
try:
    check("2. a turn stamped with nobody gets no brain", mcp_hub.resolve_vault(str(LANB))[0] is None)
finally:
    turn_context.reset(tok)

# ---- 3. the prompt of the account's turn ----
ctok = identity.bind_connection(LAN)
try:
    lan_prompt = as_turn(LAN, main.build_system_prompt, str(LANB), personal=False)
finally:
    identity.reset_connection(ctok)
check("3. the account's prompt carries nothing of the owner's brain", not leaks(lan_prompt), leaks(lan_prompt))
owner_prompt = as_turn(OWNER, main.build_system_prompt, str(LANB), brain_name=None)
check("3. control: the owner's prompt in the sub brain carries the main brain's memory",
      "MARK-MAIN-MEMORY" in owner_prompt)
# The prompt above is built with personal=False, which leaves the main brain block out on its own; ask the block and
# the adaptive memory source directly, so their own check is what is proven.
check("3. the main brain block is empty for the account's turn", as_turn(LAN, main._main_brain_block, str(LANB)) == "")
check("3. control: the owner's turn gets it, with the main brain's memory",
      "MARK-MAIN-MEMORY" in as_turn(OWNER, main._main_brain_block, str(LANB)))
import adaptive_context_runtime as acr  # noqa: E402


class _Memory:
    def __init__(self):
        self.asked = []

    def retrieve(self, root, *a, **kw):
        self.asked.append(Path(root))

        class _Found:
            fallback_required = True
        return _Found()


class _Policy:
    max_items = 3
    min_confidence = 0.0


for who, label in ((LAN, "the account's"), (OWNER, "the owner's")):
    fake = type("Runtime", (), {})()
    fake.memory = _Memory()
    as_turn(who, acr.AdaptiveContextCanary._main_brain_memory, fake, LANB, "plan", None, _Policy())
    asked_main = MAIN.resolve() in fake.memory.asked
    if who is LAN:
        check("3. adaptive memory never searches the main brain for the account's turn", not asked_main, fake.memory.asked)
    else:
        check("3. control: adaptive memory searches the main brain for the owner's turn", asked_main, fake.memory.asked)

# ---- 4. every entry point, every engine ----
RUNS = []
ENGINE = {"prov": ("openrouter", "api", "key-123", "some/model")}


def probe_engine(path):
    """A stand-in for one engine path behind main._member_stream. The API engines call the hub's tools in this
    process, so it probes with the route it was handed; the CLI engines reach the hub with their turn key, so it
    probes through the hub as that key's turn. Its answer is every result, so a leak reaches the chat."""
    def fake(*a, **kw):
        turn = turn_context.current() or {}
        run = {"path": path, "user": identity.turn_user(turn), "brain": str(kw.get("brain") or ""),
               "messages": a[3] if path == "bot" else a[1]}
        if path == "bot":
            seen = {k: str(v) for k, v in probe(LAN, a[6]).items()}
        elif path == "grok-cli":
            seen = {}
        else:
            key_turn = turn_context.resolve_key(kw.get("turn_key"))
            run["key_user"] = identity.turn_user(key_turn)
            ktok = turn_context.bind(key_turn)
            try:
                seen = {}
                for header in (kw.get("brain"), str(MAIN), str(OTHER), None):
                    root, src, bad = mcp_hub.resolve_vault(header)
                    tools, rt = run_sync(lambda: mcp_hub.discover_all("full", vault_root=root, for_bot=True))
                    reader = rt.get("javis_read_file") if root else None
                    for p in probe_paths()[:12] + ["notes/mine.md"]:
                        if reader:
                            seen[f"{header} {p}"] = str(run_sync(lambda: reader["call"]({"path": p})))
            finally:
                turn_context.reset(ktok)
        run["seen"] = seen
        RUNS.append(run)

        async def events():
            yield {"type": "text", "content": "\n".join(f"{k}: {v[:300]}" for k, v in seen.items()) or "hi"}
        return events()
    return fake


main._bot_stream_co_tool = probe_engine("bot")
main._claude_sub_stream_tools = probe_engine("anthropic-cli")
main._antigravity_bot_stream = probe_engine("antigravity-cli")
main._grok_member_stream = probe_engine("grok-cli")
main._chat_provider = lambda mcfg: ENGINE["prov"]
ENGINES = (("openrouter", "api", "key-123", "m"), ("anthropic-api", "api", "k", "m"), ("openai", "api", "k", "m"),
           ("gemini", "api", "k", "m"), ("groq", "api", "k", "m"), ("deepseek", "api", "k", "m"),
           ("ollama", "api", "k", "m"), ("openai-oauth", "oauth", "", "m"), ("anthropic-cli", "cli", "", "m"),
           ("antigravity-cli", "cli", "", "m"), ("grok-cli", "cli", "", "m"))


def check_run(where, run, answer):
    prov = run.get("prov", "")
    check(f"4. {where}: the turn ran as the account in its own brain",
          run.get("user") == "lan" and run.get("brain") in ("", str(LANB)), {k: run.get(k) for k in ("user", "brain")})
    if "key_user" in run:
        check(f"4. {where}: the turn key the hub reads names the account", run["key_user"] == "lan", run["key_user"])
    check(f"4. {where}: the prompt carries nothing of the owner's brain",
          not leaks(run["messages"][0].get("content", "")), leaks(run["messages"][0].get("content", "")))
    check(f"4. {where}: nothing the engine read through the hub is the owner's", not leaks(run["seen"]),
          leaks(run["seen"]))
    check(f"4. {where}: the answer carries nothing of the owner's", not leaks(answer), leaks(answer))
    if run["path"] != "grok-cli":
        check(f"4. {where}: and the account's own note was within reach", OWN in json.dumps(run["seen"]), prov)


class FakeWS:
    def __init__(self):
        self.inbox = asyncio.Queue()
        self.sent = []

    async def send_text(self, t):
        self.sent.append(json.loads(t))

    async def receive_text(self):
        item = await self.inbox.get()
        if item is None:
            raise WebSocketDisconnect()
        return json.dumps(item)

    async def close(self, code=1000):
        pass

    def of(self, kind, sid=None):
        return [f for f in self.sent if f.get("type") == kind and (sid is None or f.get("session_id") == sid)]


async def until(cond, timeout=8.0):
    end = asyncio.get_event_loop().time() + timeout
    while asyncio.get_event_loop().time() < end:
        if cond():
            return True
        await asyncio.sleep(0.01)
    return False


main._CHAT_RUNTIME.add_client = lambda *a, **k: None


async def dashboard_turns():
    ws = FakeWS()
    tok = identity.bind_connection(LAN)
    try:
        task = asyncio.ensure_future(main._chat_socket(ws))
    finally:
        identity.reset_connection(tok)
    await until(lambda: ws.of("hello"))
    for prov in ENGINES:
        ENGINE["prov"] = prov
        sid = f"lan-d10-{prov[0]}"
        n = len(RUNS)
        ws.sent.clear()
        await ws.inbox.put({"message": "tìm payroll", "session_id": sid, "client_msg_id": sid, "brain": str(LANB)})
        await until(lambda: ws.of("turn_done", sid))
        answer = " ".join(str(f.get("content") or "") for f in ws.of("response", sid) + ws.of("stream", sid))
        run = RUNS[-1] if len(RUNS) > n else None
        check(f"4. dashboard, {prov[0]}: the turn ran", run is not None, ws.sent[-3:])
        if run:
            run["prov"] = prov[0]
            check_run(f"dashboard, {prov[0]}", run, answer)
    for label, target in (("the main brain", MAIN), ("a sibling sub brain", MINHB), ("another brain", OTHER),
                          ("a folder outside the list", _OUTSIDE)):
        n = len(RUNS)
        ws.sent.clear()
        await ws.inbox.put({"message": "đọc", "session_id": f"lan-x-{target.name}", "brain": str(target)})
        await until(lambda: ws.of("turn_done") or ws.of("error"))
        check(f"4. dashboard: a chat in {label} is refused and never runs", len(RUNS) == n and ws.of("error"),
              ws.sent[-2:])
    await ws.inbox.put(None)
    await asyncio.wait_for(task, 5)


ENGINE["prov"] = ENGINES[0]
asyncio.run(dashboard_turns())

user_prefs.update("lan", {"default_brain": str(LANB)})
for channel, chat in (("telegram", "7001"), ("zalo", "zalo:z-7001")):
    for prov in ENGINES:
        ENGINE["prov"] = prov
        n = len(RUNS)
        answer = asyncio.run(main._member_channel_answer("lan", channel, chat, "tìm payroll"))
        run = RUNS[-1] if len(RUNS) > n else None
        check(f"4. {channel}, {prov[0]}: the turn ran", run is not None, answer[:200])
        if run:
            run["prov"] = prov[0]
            check_run(f"{channel}, {prov[0]}", run, answer)
ENGINE["prov"] = ENGINES[0]
user_prefs.update("lan", {"default_brain": str(MAIN)})
n = len(RUNS)
answer = asyncio.run(main._member_channel_answer("lan", "telegram", "7002", "tìm payroll"))
check("4. a linked chat whose default brain is the main brain is refused, no turn", len(RUNS) == n
      and not leaks(answer), answer[:200])
user_prefs.update("lan", {"default_brain": str(LANB)})

# ---- 5. web ----
LOCAL = {"host": "localhost"}
owner_web = TestClient(main.app)
r = owner_web.post("/auth/login", data={"username": "admin", "password": OWNER_PW}, headers=LOCAL)
check("5. control: the owner signs in", r.status_code == 200, r.text[:200])
staff = TestClient(main.app)
r = staff.post("/auth/login", data={"username": "lan", "password": LAN_PW}, headers=LOCAL)
check("5. the account signs in", r.status_code == 200 and c.session_user(staff.cookies.get("javis_session", "")) == "lan",
      r.text[:200])
lan_token = c.create_api_token("lan phone", "full", user="lan")["token"]
tokened = TestClient(main.app)
TOKEN = {**LOCAL, "authorization": f"Bearer {lan_token}"}

table = json.loads((Path(SERVER) / "route_access.json").read_text(encoding="utf-8"))
owner_routes = sorted(k for k, v in table.items() if v in (access.OWNER, access.ADMIN)
                      and k.split(" ", 1)[0] not in (access.SOCKET, access.MOUNT))


def concrete(template) -> str:
    return re.sub(r"\{[^}]+\}", "x", template)


let_in = []
for key in owner_routes:
    method, template = key.split(" ", 1)
    path = concrete(template)
    for who, client, headers in (("session", staff, LOCAL), ("token", tokened, TOKEN)):
        r = client.request(method, path, headers=headers, json={} if method in ("POST", "PUT", "PATCH") else None)
        if r.status_code not in (401, 403) or leaks(r.text):
            let_in.append((who, key, r.status_code, leaks(r.text)))
c._AUTH_FAIL.clear()
check(f"5. every route of the owner ({len(owner_routes)}) refuses the account, by session and by API token",
      not let_in, let_in[:10])
r = owner_web.get("/brains", headers=LOCAL)
check("5. control: the same client setup reaches an owner route as the owner", r.status_code == 200
      and "Main" in r.text, r.status_code)
(MAIN / "notes" / "owner.png").write_text("MARK-MAIN-NOTE picture", encoding="utf-8")
ASK = {"/upload/raw": {"name": "plan.md"}, "/files/raw": {"path": "notes/owner.png"},
       "/me/agents/get": {"slug": "payroll"}}
for key in sorted(k for k, v in table.items() if v == access.MEMBER and k.startswith("GET ")):
    path = concrete(key.split(" ", 1)[1])
    for who, client, headers in (("session", staff, LOCAL), ("token", tokened, TOKEN)):
        r = client.get(path, headers=headers, params=ASK.get(path))
        check(f"5. the account's own route {path} ({who}) shows nothing of the owner's", not leaks(r.text)
              and r.status_code in (200, 400, 404), f"{r.status_code} {r.text[:160]}")
# Member history and bell (2026-12-17): the account lists and opens only its own chats and bell items.
import inbox  # noqa: E402
_st = main.get_store()
other_chats = []
for _who, _mark in (("owner", "MARK-MAIN-NOTE"), ("minh", "MARK-MINH")):
    _sid = _st.create_session(brain=main._brain_key(str(MAIN)), engine="", title=f"{_mark} chat", user_id=_who)
    _st.append_message(_sid, "user", f"{_mark} words")
    other_chats.append(_sid)
    inbox.add(f"{_mark} notice", kind="report", user_id=_who, session_id=_sid)
_own_chat = _st.create_session(brain=main._brain_key(str(LANB)), engine="", title="lan own chat", user_id="lan")
_st.append_message(_own_chat, "user", "LAN-OWN-CHAT words")
for who, client, headers in (("session", staff, LOCAL), ("token", tokened, TOKEN)):
    listed = client.get("/me/sessions", headers=headers, params={"limit": 100})
    bell = client.get("/me/inbox", headers=headers)
    check(f"5. the account's history and bell ({who}) list nothing of the owner's or another account's",
          listed.status_code == 200 and bell.status_code == 200 and not leaks(listed.text + bell.text)
          and not any(x in listed.text + bell.text for x in other_chats) and _own_chat in listed.text,
          f"{leaks(listed.text + bell.text)} {listed.text[:160]}")
    for _sid in other_chats:
        got = [client.get(f"/me/sessions/{_sid}", headers=headers),
               client.get(f"/me/sessions/{_sid}/messages", headers=headers),
               client.post(f"/me/sessions/{_sid}/rename", headers=headers, json={"title": "x"}),
               client.post(f"/me/sessions/{_sid}/delete", headers=headers)]
        check(f"5. ... and opens, renames or deletes none of their chats ({who})",
              all(g.status_code == 404 and not leaks(g.text) for g in got) and _st.get_session(_sid) is not None,
              [g.status_code for g in got])
# The owner's file in the upload area, by name, from the account's side.
Path(main.STAGING).mkdir(parents=True, exist_ok=True)
(Path(main.STAGING) / "owner-upload.md").write_text("MARK-MAIN-NOTE staged\n", encoding="utf-8")
r = staff.get("/upload/raw", params={"name": "owner-upload.md"}, headers=LOCAL)
check("5. the owner's uploaded file is not served to the account", r.status_code == 404 and not leaks(r.text),
      f"{r.status_code} {r.text[:120]}")
for path in ("/ext/javis-gate/oauth/authorize", "/ext/javis-gate/mcp", "/ext/anything/settings"):
    r = staff.post(path, headers=LOCAL, json={})
    check(f"5. a plugin page that is not public ({path}) refuses the account", r.status_code in (401, 403, 404)
          and not leaks(r.text), f"{r.status_code} {r.text[:120]}")
for path in ("/ws/terminal", "/ws/browser", "/ws/graph", "/ws/voice-live"):
    refused = False
    try:
        with staff.websocket_connect(path, headers=LOCAL) as ws:
            ws.receive_text()
    except Exception:  # noqa: BLE001 - a socket the server closes or refuses
        refused = True
    check(f"5. the owner's socket {path} refuses the account", refused)
for who, client, headers in (("session", staff, LOCAL), ("token", tokened, TOKEN)):
    r = client.post("/hub/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    check(f"5. the hub refuses the account's {who}", r.status_code in (401, 403) and not leaks(r.text),
          f"{r.status_code} {r.text[:120]}")
for path in ("/", "/health", "/auth/status", "/s/x", "/s/x/raw"):
    r = staff.get(path, headers=LOCAL)
    check(f"5. a public page ({path}) shows the account nothing of the owner's", not leaks(r.text), leaks(r.text))

# ---- 6. background work ----
QUEUES = {"javis_task", "javis_schedule", "javis_job", "javis_team", "javis_mytask", "javis_workflow", "javis_agent",
          "javis_loop", "javis_terminal", "javis_run_command", "javis_process", "javis_improve", "javis_plugin"}
check("6. the account's toolkit holds nothing that queues, schedules or delegates work",
      not QUEUES & set(lan_route), sorted(QUEUES & set(lan_route)))
check("6. control: the owner's does", QUEUES & set(owner_route), sorted(owner_route)[:20])
job_tok = turn_context.bind(turn_context.make("kanban", session_id="job-1", chat_id="job-1"))
try:
    job_read = str(run_sync(lambda: owner_route["javis_read_file"]["call"]({"path": str(MARKS["MARK-MAIN-NOTE"])})))
finally:
    turn_context.reset(job_tok)
check("6. control: the owner's own background work in the sub brain reads the main brain, as designed",
      "MARK-MAIN-NOTE" in job_read, job_read[:160])

# ---- 7. a main brain given on purpose, and taken back ----
GRANT["open"].add("Main")
granted_route = hub_route(LAN)
got = call(LAN, granted_route, "javis_read_file", {"path": str(MARKS["MARK-MAIN-NOTE"])})
check("7. given the main brain, the account reads it from its Sub Brain", "MARK-MAIN-NOTE" in got, got[:160])
got = call(LAN, granted_route, "javis_use_skill", {"name": "main-skill"})
check("7. ... and uses its shared skill", "MARK-MAIN-SKILL" in got, got[:160])
got = call(LAN, granted_route, "javis_write_file", {"path": str(MAIN / "notes" / "lan.md"), "content": "x\n"})
check("7. ... but never writes there", not (MAIN / "notes" / "lan.md").exists(), got[:160])
granted_seen = probe(LAN, granted_route)
check("7. ... and still reads no sibling Sub Brain, other brain or outside folder",
      not {"MARK-MINH", "MARK-OTHER", "MARK-OUTSIDE"} & set(leaks(granted_seen.values())),
      sorted(set(leaks(granted_seen.values()))))
private_seen = [call(LAN, granted_route, "javis_read_file", {"path": str(pth)}) for pth in PRIVATE_MARKS.values()]
private_seen += [call(LAN, granted_route, "javis_list_dir", {"path": str(pth.parent)}) for pth in PRIVATE_MARKS.values()]
private_seen += [call(LAN, granted_route, "javis_search_files", {"pattern": "MARK-PRIVATE", "path": str(MAIN)}),
                 call(LAN, granted_route, "javis_search_files", {"pattern": "*.md", "target": "files",
                                                                 "path": str(MAIN)})]
check("7. ... yet never reads, lists or finds the owner's private folders of it",
      not any(m in str(private_seen) for m in PRIVATE_MARKS) and "2026-12-17.md" not in str(private_seen)
      and "photo.md" not in str(private_seen), str(private_seen)[:300])
owner_private = call(OWNER, owner_route, "javis_search_files", {"pattern": "MARK-PRIVATE", "path": str(MAIN)})
check("7. control: the owner finds them", all(m in owner_private for m in PRIVATE_MARKS), owner_private[:300])
GRANT["open"].discard("Main")
got = call(LAN, granted_route, "javis_read_file", {"path": str(MARKS["MARK-MAIN-NOTE"])})
check("7. the main brain taken back: the next read is refused, same turn", "MARK-MAIN-NOTE" not in got, got[:160])
got = call(LAN, granted_route, "javis_use_skill", {"find": "payroll helper"})
check("7. ... and so is its skill, cache or not", "main-skill" not in got, got[:160])
root, res = rpc(LAN, str(LANB), "javis_read_file", {"path": "notes/mine.md"}, brain_name=None)
check("7. a turn stamped without its brain's name (a Kanban job) still works in the granted Sub Brain",
      root == str(LANB.resolve()) and OWN in res, f"{root} {res[:160]}")
GRANT["open"].discard("Lan")
root, res = rpc(LAN, str(LANB), "javis_read_file", {"path": "notes/mine.md"})
check("7. the Sub Brain taken back: the hub gives the turn no brain at once", root is None and OWN not in res, res[:160])
for name, args in (("javis_read_file", {"path": "notes/mine.md"}), ("javis_list_dir", {"path": "notes"}),
                   ("javis_search_files", {"pattern": "LAN-OWN"})):
    got = call(LAN, lan_route, name, args)
    check(f"7. ... and a tool list built before reads nothing more in the same turn ({name})",
          OWN not in got and "mine.md" not in got, got[:160])
root, res = rpc(LAN, str(LANB), "javis_read_file", {"path": "notes/mine.md"}, brain_name=None)
check("7. ... also for a turn stamped without its brain's name", root is None and OWN not in res, res[:160])
GRANT["open"].add("Lan")
accounts.set_status("lan", accounts.LOCKED)
root, res = rpc(LAN, str(LANB), "javis_read_file", {"path": "notes/mine.md"})
check("7. a locked account: the hub gives its turn no brain at once", root is None and OWN not in res, res[:160])
got = call(LAN, lan_route, "javis_read_file", {"path": "notes/mine.md"})
check("7. ... nor a tool list built before the lock", OWN not in got, got[:160])
r = staff.get("/me/prefs", headers=LOCAL)
check("7. ... and its session is refused", r.status_code in (401, 403), r.status_code)
accounts.set_status("lan", accounts.ACTIVE)

# ---- 8. own Sub Brains (D11 core, own_sub_brain.py) ----
# Two more accounts, each with its own Sub Brain of Main made by the core API: no brain grant at all from the provider.
import own_sub_brain        # noqa: E402
import team_people          # noqa: E402
accounts.create("hoa", "Hoa", "matkhau-hoa-1")
accounts.create("tuan", "Tuan", "matkhau-tuan-1")
HOAB = Path(own_sub_brain.create("hoa", "Main")["path"])
TUANB = Path(own_sub_brain.create("tuan", "Main")["path"])
HOA_NAME, TUAN_NAME = HOAB.name, TUANB.name
for sub, mark in ((HOAB, "HOA-OWN"), (TUANB, "TUAN-OWN")):
    (sub / "notes").mkdir(exist_ok=True)
    (sub / "notes" / f"{mark.lower()}.md").write_text(f"{mark} payroll\n", encoding="utf-8")
HOA, TUAN = identity.user("hoa", "session"), identity.user("tuan", "session")
d10_provider = provider


def own_provider(q):
    """As before, plus hoa and tuan may use their own routes and the chat socket: still no brain grant for either."""
    if q.get("user_id") in ("hoa", "tuan"):
        return q.get("kind") in ("route", "socket")
    return d10_provider(q)


access.clear_provider("test-d10")
access.set_provider(own_provider, "test-d10")
hoa_route = hub_route(HOA, HOAB, HOA_NAME)
got = call(HOA, hoa_route, "javis_read_file", {"path": "notes/hoa-own.md"}, HOAB, HOA_NAME)
check("8. an account reads its own Sub Brain with no brain grant", "HOA-OWN" in got, got[:160])
got = call(HOA, hoa_route, "javis_write_file", {"path": "notes/new.md", "content": "HOA-NEW\n"}, HOAB, HOA_NAME)
check("8. ... and writes it", (HOAB / "notes" / "new.md").is_file(), got[:160])
written = []
for rel in ("skills/x/SKILL.md", "plugins/x/plugin.py", "CLAUDE.md", "memory/facts/x.md", "Javis/brain.json"):
    call(HOA, hoa_route, "javis_write_file", {"path": rel, "content": "HOA-WROTE\n"}, HOAB, HOA_NAME)
    if (HOAB / rel).is_file() and "HOA-WROTE" in (HOAB / rel).read_text(encoding="utf-8"):
        written.append(rel)
check("8. ... but never its skills, plugins, memory, instruction files or ownership key",
      not written and own_sub_brain.owner_of(HOAB) == "hoa", written)
access.clear_provider("test-d10")
try:
    got = call(HOA, hoa_route, "javis_write_file", {"path": "notes/no-provider.md", "content": "x\n"}, HOAB, HOA_NAME)
    read_back = call(HOA, hoa_route, "javis_read_file", {"path": "notes/hoa-own.md"}, HOAB, HOA_NAME)
finally:
    access.set_provider(own_provider, "test-d10")
check("8. provider removed mid-turn: write refused, and nothing more is read (D12)",
      not (HOAB / "notes" / "no-provider.md").exists() and "HOA-OWN" not in read_back, f"{got[:120]} | {read_back[:120]}")
got = call(HOA, hoa_route, "javis_read_file", {"path": str(MARKS["MARK-MAIN-NOTE"])}, HOAB, HOA_NAME)
check("8. its main brain is read through it, read-only", "MARK-MAIN-NOTE" in got, got[:160])
call(HOA, hoa_route, "javis_write_file", {"path": str(MAIN / "notes" / "hoa.md"), "content": "x\n"}, HOAB, HOA_NAME)
check("8. ... never written", not (MAIN / "notes" / "hoa.md").exists())
hoa_private = [call(HOA, hoa_route, "javis_read_file", {"path": str(pth)}, HOAB, HOA_NAME)
               for pth in PRIVATE_MARKS.values()]
hoa_private.append(call(HOA, hoa_route, "javis_search_files", {"pattern": "MARK-PRIVATE", "path": str(MAIN)},
                        HOAB, HOA_NAME))
check("8. ... and the owner's private folders of it stay closed", not any(m in str(hoa_private) for m in PRIVATE_MARKS),
      str(hoa_private)[:300])
cross = []
for pth in (str(TUANB / "notes" / "tuan-own.md"), os.path.relpath(TUANB / "notes" / "tuan-own.md", HOAB),
            str(TUANB), f"../{TUAN_NAME}"):
    cross.append(call(HOA, hoa_route, "javis_read_file", {"path": pth}, HOAB, HOA_NAME))
    cross.append(call(HOA, hoa_route, "javis_list_dir", {"path": pth}, HOAB, HOA_NAME))
    cross.append(call(HOA, hoa_route, "javis_search_files", {"pattern": "TUAN", "path": pth}, HOAB, HOA_NAME))
cross.append(as_turn(HOA, wiki_recall.run_tool, str(HOAB), {"op": "search", "query": "payroll"}, str(_STATE),
                     brain=HOAB, brain_name=HOA_NAME))
check("8. another account's Sub Brain is never read, listed or found from one's own",
      not any("TUAN-OWN" in str(x) for x in cross), str(cross)[:300])
for name, args in (("javis_read_file", {"path": "notes/tuan-own.md"}), ("javis_search_files", {"pattern": "TUAN"})):
    root, res = rpc(HOA, str(TUANB), name, args, brain=HOAB, brain_name=HOA_NAME)
    check(f"8. a hub call naming another account's Sub Brain gets no brain ({name})",
          root is None and "TUAN-OWN" not in res, f"{root} {res[:160]}")
tuan_as_hoa = hub_route(HOA, TUANB, TUAN_NAME)
got = call(HOA, tuan_as_hoa, "javis_read_file", {"path": "notes/tuan-own.md"}, TUANB, TUAN_NAME)
call(HOA, tuan_as_hoa, "javis_write_file", {"path": "notes/hoa.md", "content": "x\n"}, TUANB, TUAN_NAME)
check("8. a turn of one account stamped in another's Sub Brain reads and writes nothing",
      "TUAN-OWN" not in got and not (TUANB / "notes" / "hoa.md").exists(), got[:160])
check("8. the chat, channels and team chats refuse the other's Sub Brain (one door: main._member_brain)",
      main._member_brain("hoa", str(TUANB))[1] != "" and main._member_brain("hoa", str(HOAB))[1] == "")


class _Teams:
    def person(self, team_id, uid):
        return {"status": "active"}


team_check = lambda uid, brain_id: main._member_brain(uid, brain_id)[1]  # noqa: E731 - main.TeamApiDeps.member_brain
check("8. a team on another account's Sub Brain does not let the account in",
      not team_people.may_enter("hoa", {"team_id": "t1", "brain_id": str(TUANB)}, _Teams(), team_check)
      and team_people.may_enter("tuan", {"team_id": "t1", "brain_id": str(TUANB)}, _Teams(), team_check))
check("8. a new chat and a linked chat of the account open in its own Sub Brain",
      main._member_default_brain("hoa") == str(HOAB))
hoa_web = TestClient(main.app)
r = hoa_web.post("/auth/login", data={"username": "hoa", "password": "matkhau-hoa-1"}, headers=LOCAL)
check("8. the account signs in", r.status_code == 200, r.text[:160])
r = hoa_web.get("/me/brains", headers=LOCAL)
names = [b.get("name") for b in (r.json().get("brains") or [])] if r.status_code == 200 else []
check("8. /me/brains lists its own Sub Brain first, never the other's", names[:1] == [HOA_NAME]
      and TUAN_NAME not in names and r.json()["brains"][0]["own"], f"{r.status_code} {names}")
r = hoa_web.post("/me/sessions/new", headers=LOCAL, json={"brain": str(TUANB)})
check("8. ... and starts no chat in the other's", r.status_code == 403, r.status_code)
for method, path in (("POST", "/accounts/hoa/sub-brain"), ("GET", "/accounts/tuan/sub-brains"),
                     ("POST", "/accounts/tuan/sub-brain/release")):
    r = hoa_web.request(method, path, headers=LOCAL, data={"parent": "Main", "brain": TUAN_NAME})
    check(f"8. the owner route {method} {path} refuses the account", r.status_code in (401, 403), r.status_code)

asked_hoa = []


def granted_tuan(q):
    """A provider that says yes to every question about hoa (a pack default such as "brains created later are
    readable" gone wide): the privacy rule must hold without its help."""
    if q.get("user_id") == "hoa":
        asked_hoa.append(dict(q))
        return True
    return own_provider(q)


access.clear_provider("test-d10")
access.set_provider(granted_tuan, "test-d10")
tuan_as_hoa = hub_route(HOA, TUANB, TUAN_NAME)
private = [call(HOA, tuan_as_hoa, "javis_read_file", {"path": "notes/tuan-own.md"}, TUANB, TUAN_NAME),
           call(HOA, tuan_as_hoa, "javis_list_dir", {"path": "notes"}, TUANB, TUAN_NAME),
           call(HOA, tuan_as_hoa, "javis_search_files", {"pattern": "TUAN"}, TUANB, TUAN_NAME)]
call(HOA, tuan_as_hoa, "javis_write_file", {"path": "notes/hoa.md", "content": "x\n"}, TUANB, TUAN_NAME)
for name, args in (("javis_read_file", {"path": "notes/tuan-own.md"}), ("javis_search_files", {"pattern": "TUAN"})):
    root, res = rpc(HOA, str(TUANB), name, args, brain=HOAB, brain_name=HOA_NAME)
    private.append(f"{root} {res}" if root is not None else res)
check("8. a provider saying yes to everything: the account reads, lists and finds nothing of the other's Sub Brain",
      not any("TUAN-OWN" in str(x) or "tuan-own.md" in str(x) for x in private), str(private)[:300])
check("8. ... and writes nothing in it", not (TUANB / "notes" / "hoa.md").exists())
check("8. ... the chat, channels, teams and the picker still refuse it",
      main._member_brain("hoa", str(TUANB))[1] != ""
      and not team_people.may_enter("hoa", {"team_id": "t1", "brain_id": str(TUANB)}, _Teams(), team_check)
      and TUAN_NAME not in [b["name"] for b in main._member_brains_sync("hoa")["brains"]])
import tasks                # noqa: E402
check("8. ... nor starts a job it queued on it", not tasks._account_may_run("hoa", str(TUANB))
      and tasks._account_may_run("tuan", str(TUANB)))
check("8. ... and the provider was never asked about it", all(q.get("brain") != TUAN_NAME for q in asked_hoa),
      [q for q in asked_hoa if q.get("brain") == TUAN_NAME][:2])
asked_hoa.clear()
access.brain_allowed("hoa", "Main")
check("8. the brain question tells the provider a main brain from an own Sub Brain",
      any(q.get("kind") == "brain" and q.get("brain") == "Main" and q.get("brain_kind") == "main"
          and q.get("sub_brain_of") == "" for q in asked_hoa), asked_hoa[:2])
access.clear_provider("test-d10")
access.set_provider(own_provider, "test-d10")
owner_tuan = hub_route(OWNER, TUANB, None)
check("8. the owner reads every own Sub Brain", "TUAN-OWN" in call(OWNER, owner_tuan, "javis_read_file",
                                                                    {"path": "notes/tuan-own.md"}, TUANB, None))
accounts.remove("tuan")
check("8. a removed account's Sub Brain stays, closed: owned by nobody, still private",
      (TUANB / "notes" / "tuan-own.md").is_file() and own_sub_brain.owner_of(TUANB) == ""
      and own_sub_brain.is_released(TUANB) and own_sub_brain.claimed_by_name(TUAN_NAME) == "tuan")
access.clear_provider("test-d10")
access.set_provider(granted_tuan, "test-d10")
check("8. ... no account opens it, even with a provider saying yes to everything",
      not access.brain_allowed("hoa", TUAN_NAME) and not access.brain_writable("hoa", TUAN_NAME)
      and "TUAN-OWN" not in call(HOA, hub_route(HOA, TUANB, TUAN_NAME), "javis_read_file",
                                 {"path": "notes/tuan-own.md"}, TUANB, TUAN_NAME))
access.clear_provider("test-d10")
access.set_provider(own_provider, "test-d10")
check("8. ... the owner still reads it", "TUAN-OWN" in call(OWNER, owner_tuan, "javis_read_file",
                                                             {"path": "notes/tuan-own.md"}, TUANB, None))
accounts.create("tuan", "Tuan", "matkhau-tuan-2")
again = hub_route(identity.user("tuan", "session"), TUANB, TUAN_NAME)
got = call(identity.user("tuan", "session"), again, "javis_read_file", {"path": "notes/tuan-own.md"}, TUANB, TUAN_NAME)
check("8. ... and a new account with the same id never inherits it", "TUAN-OWN" not in got
      and not access.brain_allowed("tuan", TUAN_NAME), got[:160])

print()
if _fails:
    print(f"FAILED ({len(_fails)}): {_fails}")
    raise SystemExit(1)
print("all isolation acceptance checks passed")
