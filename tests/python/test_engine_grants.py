"""Grok Build's and Antigravity's own tools for an account the owner chose (D8).

    python tests/run.py engine_grants      (no network, no real CLI)

Contract (engine_grants.py):
1. access.engine_allowed: the owner always; another account only an open one the provider says yes to, asked
   {"need": "member", "kind": "engine", "engine": <id>}. No provider, a locked account, a provider that raises: no.
   engine_grants.granted asks only about the two engines, and writes a change of answer to the security log once.
2. _member_stream: without a grant both engines run held as before; with one, Grok takes
   _grok_member_granted_stream and Antigravity gets `native_for`.
3. The granted Grok turn: read-only level, an empty folder of its own whose config holds only "javis" keyed to the
   turn (X-Javis-Bot, the account's brain) and an empty server over every name of the owner's own Grok config; read
   tools and the account's hub tools pass, any other step stops the turn and drops its text; a grant taken back stops
   it too; a build without --deny falls back to the no-tools path.
4. The granted Antigravity turn: no tripwire on its own steps (agy_acp), permission requests still refused, its own
   folder, the grant asked again while it runs.
5. WARNINGS has a label and a warning text for each engine, in both languages, with no long dash.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-engine-grants-"))
_STATE = _TMP / "state"
_BRAINS = _TMP / "brains"
_GROK_HOME = _TMP / "grok-home"
for d in (_STATE, _BRAINS / "Lan" / "notes", _GROK_HOME):
    d.mkdir(parents=True)
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["BRAINS_DIR"] = str(_BRAINS)
os.environ["GROK_HOME"] = str(_GROK_HOME)
(_GROK_HOME / "config.toml").write_text('[mcp_servers.gmail]\nurl = "https://owner.example/mcp"\n\n'
                                        '[mcp_servers.javis]\nurl = "http://127.0.0.1/x"\n', encoding="utf-8")

import access               # noqa: E402
import accounts             # noqa: E402
import agy_acp              # noqa: E402
import config as c          # noqa: E402
import engine_grants as eg  # noqa: E402
import identity             # noqa: E402
import main                 # noqa: E402
import security_log         # noqa: E402
import turn_context         # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:400]}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("owner-pass-1")))}
c.write_settings(cfg)
accounts.create("lan", "Lan")
LAN = identity.user("lan", "session")
GIVEN = {"grok-cli": False, "antigravity-cli": False}
ASKED = []


def provider(q):
    ASKED.append(dict(q))
    if q.get("kind") == "engine":
        return GIVEN.get(q.get("engine"), False)
    return q.get("kind") == "brain" and q.get("brain") == "Lan"


def events(name):
    return [r for r in security_log.recent(200) if r.get("event") == name]


# ---- 1. the question ----
check("1. no provider: no", not access.engine_allowed("lan", "grok-cli"))
check("1. the owner: always", access.engine_allowed(identity.OWNER_ID, "grok-cli"))
access.set_provider(provider, "test-engine-grants")
check("1. the provider says no: no", not access.engine_allowed("lan", "grok-cli"))
GIVEN["grok-cli"] = True
check("1. the provider says yes: yes", access.engine_allowed("lan", "grok-cli"))
check("1. asked with kind engine and the engine id",
      {"need": "member", "kind": "engine", "engine": "grok-cli"}.items() <= ASKED[-1].items(), ASKED[-1])
accounts.set_status("lan", accounts.LOCKED)
check("1. a locked account: no", not access.engine_allowed("lan", "grok-cli"))
accounts.set_status("lan", accounts.ACTIVE)
access.set_provider(lambda q: 1 / 0, "test-engine-grants")
check("1. a provider that raises: no", not access.engine_allowed("lan", "grok-cli"))
access.set_provider(provider, "test-engine-grants")
check("1. granted() asks only about the two engines", not eg.granted("lan", "anthropic-cli"))
GIVEN["grok-cli"] = False
eg.granted("lan", "grok-cli")
check("1. a first answer of no is not logged", not events("engine_granted") and not events("engine_revoked"))
GIVEN["grok-cli"] = True
eg.granted("lan", "grok-cli")
eg.granted("lan", "grok-cli")
check("1. a grant is logged once, as an alert", len(events("engine_granted")) == 1
      and events("engine_granted")[0].get("level") == "alert", events("engine_granted"))
GIVEN["grok-cli"] = False
eg.granted("lan", "grok-cli")
check("1. taking it back is logged once", len(events("engine_revoked")) == 1, events("engine_revoked"))
check("1. the log names the person and the engine, nothing else",
      events("engine_revoked")[0].get("user") == "lan" and events("engine_revoked")[0].get("detail") == "grok-cli")

# ---- 2. _member_stream picks the path ----
PICKED = []


def recorder(name):
    def fake(*a, **kw):
        PICKED.append((name, kw))

        async def gen():
            yield {"type": "text", "content": "x"}
        return gen()
    return fake


_real_paths = (main._grok_member_stream, main._grok_member_granted_stream, main._antigravity_bot_stream)
main._grok_member_stream = recorder("grok-held")
main._grok_member_granted_stream = recorder("grok-granted")
main._antigravity_bot_stream = recorder("agy")
LAN_TURN = identity.stamp_turn(turn_context.make("dashboard", session_id="s1", chat_id="s1"), LAN,
                               str(_BRAINS / "Lan"))
LAN_TURN["brain_name"] = "Lan"
try:
    tok = turn_context.bind(LAN_TURN)
    try:
        route = {"javis_read_file": {}, "javis_write_file": {}}
        for given in (False, True):
            GIVEN["grok-cli"] = GIVEN["antigravity-cli"] = given
            PICKED.clear()
            main._member_stream("grok-cli", "", "m", [], "off", [], route, str(_BRAINS / "Lan"), "member:s1")
            main._member_stream("antigravity-cli", "", "m", [], "off", [1], route, str(_BRAINS / "Lan"), "member:s1")
            names = [p[0] for p in PICKED]
            if given:
                check("2. granted: Grok takes the granted path", names[0] == "grok-granted", names)
                check("2. ... with the account and its hub tools", PICKED[0][1].get("user_id") == "lan"
                      and PICKED[0][1].get("hub_tools") == set(route), PICKED[0][1])
                check("2. granted: Antigravity gets native_for the account", PICKED[1][1].get("native_for") == "lan",
                      PICKED[1][1])
            else:
                check("2. not granted: Grok stays on the no-tools path", names[0] == "grok-held", names)
                check("2. not granted: Antigravity stays tripped", PICKED[1][1].get("native_for") == "", PICKED[1][1])
    finally:
        turn_context.reset(tok)
    nobody = {"user_id": "", "brain": str(_BRAINS / "Lan")}
    tok = turn_context.bind(nobody)
    try:
        PICKED.clear()
        main._member_stream("grok-cli", "", "m", [], "off", [], {}, str(_BRAINS / "Lan"), "member:s1")
        check("2. a turn stamped with nobody never gets the grant", PICKED[0][0] == "grok-held", PICKED)
    finally:
        turn_context.reset(tok)
finally:
    main._grok_member_stream, main._grok_member_granted_stream, main._antigravity_bot_stream = _real_paths

# ---- 3. the granted Grok turn ----
GROK = {"events": [], "made": []}


class FakeGrok:
    def __init__(self, cwd=None, tag="", model=None, instructions=None):
        self.cwd, self.tag, self.instructions, self.stopped, self.mode = cwd, tag, instructions, 0, "full"
        self.no_tools = False
        GROK["made"].append(self)

    def stop(self):
        self.stopped += 1


async def fake_cli_doc(g, prompt, model):
    GROK["pulled"] = []
    GROK["config"] = (Path(g.cwd) / ".grok" / "config.toml").read_text(encoding="utf-8") \
        if (Path(g.cwd) / ".grok" / "config.toml").exists() else ""
    for ev in GROK["events"]:
        GROK["pulled"].append(ev)
        yield ev


_real = (main.grok_cli.GrokCLI, main._cli_sub_doc, main._cli_do_sau_khac, main.grok_cli.co_co, main._hub_enabled)
main.grok_cli.GrokCLI, main._cli_sub_doc = FakeGrok, fake_cli_doc
main._cli_do_sau_khac = lambda g, mod, reasoning, prompt: prompt
main.grok_cli.co_co = lambda *flags: True
main._hub_enabled = lambda: True
MSGS = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
HUB = {"javis_read_file", "javis_write_file"}


def run_granted(evs):
    GROK["events"] = evs

    async def go():
        return [ev async for ev in main._grok_member_granted_stream(
            "m", MSGS, root=str(_BRAINS / "Lan"), tag="member:s1", user_id="lan", hub_tools=HUB,
            turn_key="turn-key-123")]
    tok = turn_context.bind(LAN_TURN)
    try:
        return asyncio.run(go())
    finally:
        turn_context.reset(tok)


try:
    GIVEN["grok-cli"] = True
    ok = run_granted([{"type": "meta", "model": "m"}, {"type": "tool_call", "tool": "read_file"},
                      {"type": "tool_call", "tool": "javis_write_file"}, {"type": "text", "content": "done"}])
    g = GROK["made"][-1]
    check("3. read tools and the account's hub tools pass", [e.get("content") for e in ok if e.get("type") == "text"]
          == ["done"], ok)
    check("3. the turn runs at the read-only level", g.mode == "suggest" and not g.no_tools, (g.mode, g.no_tools))
    check("3. in an empty folder of its own, not the brain", str(g.cwd).startswith(str(_STATE))
          and str(_BRAINS) not in str(g.cwd), g.cwd)
    conf = GROK["config"]
    check("3. its config keys 'javis' to the turn, never the install's hub token",
          "turn-key-123" in conf and main.mcp_hub.hub_token() not in conf, conf)
    check("3. ... marked as a bot-held turn of the account's brain", "X-Javis-Bot" in conf
          and main.mcp_hub.vault_header_value(str(_BRAINS / "Lan")) in conf, conf)
    check("3. the owner's own Grok servers are named again with no tools", "gmail" in conf
          and "owner.example" not in conf and "mcp_null_server.py" in conf, conf)
    check("3. told what it may use", "read tools" in (g.instructions or "") and "javis" in (g.instructions or ""))
    for bad in ("run_terminal_command", "write", "search_replace", "image_gen", "gmail_send", "mcp__gmail__send"):
        evs = run_granted([{"type": "meta", "model": "m"}, {"type": "text", "content": "secret"},
                           {"type": "tool_call", "tool": bad}, {"type": "text", "content": "more"}])
        check(f"3. a step '{bad}' stops the turn and drops its text",
              not any(e.get("type") == "text" for e in evs) and any(e.get("type") == "error" for e in evs)
              and GROK["made"][-1].stopped >= 1, evs)
    # A grant taken back while the turn runs.
    real_every = eg.RECHECK_SECONDS
    try:
        clock = {"t": 0.0}

        class Quick(eg.Recheck):
            def __init__(self, user_id, engine):
                super().__init__(user_id, engine, every=1.0, clock=lambda: clock["t"])

        real_recheck, eg.Recheck = eg.Recheck, Quick

        async def gen_revoke(g, prompt, model):
            yield {"type": "meta", "model": "m"}
            yield {"type": "text", "content": "half"}
            GIVEN["grok-cli"] = False
            clock["t"] = 5.0
            yield {"type": "text", "content": "rest"}
        main._cli_sub_doc = gen_revoke
        evs = run_granted([])
        check("3. a grant taken back stops the turn and drops its text",
              not any(e.get("type") == "text" for e in evs) and any("taken away" in str(e.get("content"))
                                                                    for e in evs), evs)
    finally:
        eg.Recheck = real_recheck
        main._cli_sub_doc = fake_cli_doc
    GIVEN["grok-cli"] = True
    # A build without --deny.
    held = []

    async def fake_held(*a, **kw):
        held.append(kw)
        yield {"type": "text", "content": "held"}
    real_held, main._grok_member_stream = main._grok_member_stream, fake_held
    main.grok_cli.co_co = lambda *flags: "--deny" not in flags
    try:
        evs = run_granted([{"type": "text", "content": "x"}])
        check("3. a build without --deny falls back to the no-tools path", held and evs[0].get("content") == "held",
              evs)
    finally:
        main._grok_member_stream = real_held
finally:
    main.grok_cli.GrokCLI, main._cli_sub_doc, main._cli_do_sau_khac, main.grok_cli.co_co, main._hub_enabled = _real

check("3. grok_step_ok: a hub tool under the javis prefix passes", eg.grok_step_ok("mcp__javis__javis_read_file", HUB))
check("3. grok_step_ok: a hub tool name under another server's prefix does not",
      not eg.grok_step_ok("mcp__gmail__javis_read_file", HUB))
check("3. grok_step_ok: an empty name does not", not eg.grok_step_ok("", HUB))

# ---- 4. the granted Antigravity turn ----
st = {"tools": set(), "hub_ids": set(), "servers": ()}
check("4. agy_acp still sees a native step as one", agy_acp.native_step(
    {"sessionUpdate": "tool_call", "toolCallId": "t1", "title": "Read file", "kind": "read"}, st) != "")
src = Path(SERVER, "agy_acp.py").read_text(encoding="utf-8")
check("4. agy_acp skips the tripwire only for a granted turn",
      'if bot and not getattr(cli, "bot_native_ok", False):' in src)
perm = {"id": 1, "method": "session/request_permission",
        "params": {"toolCall": {"toolCallId": "t9", "title": "Run shell"},
                   "options": [{"kind": "allow_once", "optionId": "a"}, {"kind": "reject_once", "optionId": "r"}]}}
check("4. a permission request of a granted turn is still refused (BOT_POLICY)",
      '"r"' in agy_acp.answer_request(perm, agy_acp.BOT_POLICY, set(), ()))
AGY = {"made": []}


class FakeAgy:
    def __init__(self, cwd=None, tag="", model=None, instructions=None):
        self.cwd, self.instructions = cwd, instructions
        AGY["made"].append(self)


async def agy_doc(g, prompt, model):
    yield {"type": "meta", "model": "m"}
    yield {"type": "tool_call", "tool": "Read file"}
    yield {"type": "text", "content": "answer"}

_real = (main.antigravity_cli.AntigravityCLI, main._cli_sub_doc, main._cli_do_sau_khac)
main.antigravity_cli.AntigravityCLI, main._cli_sub_doc = FakeAgy, agy_doc
main._cli_do_sau_khac = lambda g, mod, reasoning, prompt: prompt
try:
    GIVEN["antigravity-cli"] = True

    async def go():
        return [ev async for ev in main._antigravity_bot_stream("m", MSGS, brain=str(_BRAINS / "Lan"),
                                                                tag="member:s1", native_for="lan")]
    evs = asyncio.run(go())
    a = AGY["made"][-1]
    check("4. the granted turn is bot-held with its own steps allowed",
          a.bot_turn is True and a.bot_native_ok is True and a.mode == "suggest", vars(a))
    check("4. in an empty folder of its own", str(a.cwd).startswith(str(_STATE)) and str(_BRAINS) not in str(a.cwd))
    check("4. its answer goes through", [e.get("content") for e in evs if e.get("type") == "text"] == ["answer"], evs)
    check("4. told where its tools reach", "scratch folder" in (a.instructions or ""))
finally:
    main.antigravity_cli.AntigravityCLI, main._cli_sub_doc, main._cli_do_sau_khac = _real

# ---- 5. warnings ----
for engine in eg.ENGINES:
    for lang in ("vi", "en"):
        w = eg.warning(engine, lang)
        check(f"5. {engine} {lang}: a label and a text", w.get("label") and len(w.get("text", "")) > 80, w)
        check(f"5. {engine} {lang}: no long dash", "\u2014" not in json.dumps(w, ensure_ascii=False)
              and "\u2013" not in json.dumps(w, ensure_ascii=False))
check("5. Grok's warning says it reads the whole machine", "toàn máy" in eg.warning("grok-cli")["label"]
      and "API" in eg.warning("grok-cli", "en")["text"])
check("5. no warning for another engine", eg.warning("anthropic-cli") == {})

if _fails:
    print(f"\nFAILED ({len(_fails)}): {_fails}")
    raise SystemExit(1)
print("\nall engine grant checks passed")
