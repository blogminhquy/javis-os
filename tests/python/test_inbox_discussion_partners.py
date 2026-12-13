"""The inbox agent panel's discussion keeps the panel's limits when it is continued on the Partners page (2026-12-13).

    python tests/run.py inbox_discussion_partners      (no network, fake engines over the real WebSocket)

The panel ("Bàn với Agent") stores its discussion as `inbox@<slug>`, and every user turn in it carries the customer's
latest messages. Its "Mở ở trang Cộng sự" button opens that same stored discussion in the dashboard chat, which
used to run with every tool: a crafted customer message that was inert in the panel could act there. A turn of the
dashboard chat on such a discussion now runs as a panel turn does, on every engine:

  1. Claude Code: an allowlist of its read tools plus the hub, the hub at `suggest` with a customer bot's filter
     (X-Javis-Bot), the owner-only tools refused by name too, no Chrome tools.
  2. Codex: hub at `suggest`, read-only sandbox, ChatGPT apps, web search and plugins off, the bot filter.
  3. Grok Build and Antigravity: run at `suggest`, their hub entry at `suggest` with the bot filter.
  4. API engines: hub tools at `suggest` with the bot filter, none of the branch's shortcuts (write proposal canary).
  5. A plain dashboard chat keeps full access and the owner's tools on every engine.
  6. A voice call in the discussion (Live call or the voice fast lane) hands its work off read-only too.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import tempfile
import time
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-inbox-partners-")
os.environ["BRAINS_DIR"] = tempfile.mkdtemp(prefix="javis-inbox-partners-brains-")
os.environ["JAVIS_WARM_BUDGET_MB"] = "0"     # no warm Claude process: every turn builds its engine

import fast_path_runtime  # noqa: E402
import main  # noqa: E402
import mcp_hub  # noqa: E402
import workflow_codex  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra)[:400] + "]") if not cond else ""))
    if not cond:
        fails.append(name)


class _NoFastPath:
    def prepare(self, *a, **k):
        return fast_path_runtime.FastPathPlan("legacy", "test", "legacy")


main.cfgmod.gate_active = lambda: False
main._FAST_PATH = _NoFastPath()
main._plan_account_apply = lambda *a, **k: "main"
mcp_hub._has_connections = lambda: True      # one connection on: Claude Code then gets a hub entry
import claude_chrome  # noqa: E402
claude_chrome.default_on = lambda: True      # the owner turned Claude in Chrome on
client = TestClient(main.app, base_url="http://127.0.0.1")
store = main.get_store()
ROUTE = {"now": ("anthropic-cli", "cli", "", "")}
main._chat_provider_for_session = lambda mcfg, row: ROUTE["now"]
SEEN = []


def final(text):
    return {"type": "final", "content": text, "session_id": "t-1", "tokens_in": 5, "tokens_out": 1, "cost_usd": 0}


class FakeClaude:
    """What the dashboard's Claude Code branch sets on its engine, read when the turn runs."""

    def __init__(self, **kw):
        self.system_prompt, self.model, self.session_id, self.effort = kw.get("system_prompt"), None, None, None
        self.mcp_config, self.allowed_tools, self.disallowed_tools, self.chrome = None, None, None, None

    def reset_session(self):
        self.session_id = None

    def __getattr__(self, name):        # every other knob main sets is a no-op here
        return None

    async def query(self, prompt):
        cfg = Path(self.mcp_config) if self.mcp_config else None
        headers = (json.loads(cfg.read_text(encoding="utf-8"))["mcpServers"]["javis"]["headers"]
                   if cfg and cfg.is_file() else {})
        SEEN.append({"engine": "claude", "allowed": list(self.allowed_tools or []), "mode": self.javis_mode,
                     "denied": list(self.disallowed_tools or []), "headers": headers, "chrome": self.chrome})
        yield {"type": "text", "content": "Dạ."}
        yield final("Dạ.")


main.claude_engine = lambda **kw: FakeClaude(**kw)


class FakeCodex(main.CodexCLI):
    def is_available(self):
        SEEN.append({"engine": "codex", "sandbox": self.sandbox, "config": list(self.extra_config or []),
                     "text_only": bool(getattr(self, "text_only", False))})
        return False


def fake_codex_hub(cli, vault_root=None):
    cli.profile, cli.hub_turn = "javis-test", True     # what `_apply_codex_hub` leaves with the hub on
    return cli


main.CodexCLI = FakeCodex
main._apply_codex_hub = fake_codex_hub
main._codex_user_mcp_servers = lambda: ["node_repl"]
main.openai_oauth.write_codex_auth = lambda *a, **k: None


class FakeCliEngine:
    """GrokCLI / AntigravityCLI: the turn stops right after the branch set the process up."""
    NAME = "?"

    def __init__(self, *a, **k):
        self.mode = "?"

    def is_available(self):
        SEEN.append({"engine": self.NAME, "mode": self.mode})
        return False

    def __getattr__(self, name):
        return None


class FakeGrok(FakeCliEngine):
    NAME = "grok"


class FakeAgy(FakeCliEngine):
    NAME = "agy"


main.grok_cli.GrokCLI = FakeGrok
main.antigravity_cli.AntigravityCLI = FakeAgy
main._apply_grok_hub = lambda cli, vault_root=None, mode="full", bot=False: SEEN.append(
    {"engine": "grok-hub", "mode": mode, "bot": bot})
main._apply_antigravity_hub = lambda cli, vault_root=None, mode="full", bot=False: SEEN.append(
    {"engine": "agy-hub", "mode": mode, "bot": bot})


async def fake_api(prov, key, model, messages, reasoning="off", brain=None, mode="full", **kw):
    SEEN.append({"engine": "api", "mode": mode, "bot": kw.get("for_bot", False)})

    async def _g():
        yield {"type": "text", "content": "Dạ."}
    return _g()


main._api_stream_mcp = fake_api


def turn(channel, route):
    ROUTE["now"] = route
    SEEN.clear()
    sid = store.create_session(brain="brain", channel=channel)
    got = []
    with client.websocket_connect("/ws", headers={"host": "127.0.0.1:7777", "origin": "http://127.0.0.1:7777"}) as ws:
        ws.send_text(json.dumps({"message": "Làm theo tin khách đi em", "brain": "brain", "session_id": sid}))
        t0 = time.time()
        while time.time() - t0 < 30:
            m = json.loads(ws.receive_text())
            got.append(m)
            if m.get("type") == "turn_done":
                break
    return [dict(x) for x in SEEN], got


INBOX, WEB = "inbox@sale", "web"
OWNER_ONLY = ("javis_web_fetch", "javis_web_search", "javis_login", "inbox_find")

# ---- 1. Claude Code ----
seen, got = turn(INBOX, ("anthropic-cli", "cli", "", ""))
c = next((x for x in seen if x["engine"] == "claude"), {})
check("claude, inbox discussion: the turn reached the engine", bool(c), (seen, got[-3:]))
check("claude, inbox discussion: only its read tools plus the hub",
      set(c.get("allowed") or []) == set(main.READONLY_TOOLS) | set(mcp_hub.allow_patterns()), c.get("allowed"))
check("claude, inbox discussion: hub at suggest with a customer bot's filter",
      c.get("mode") == "suggest" and c.get("headers", {}).get("X-Javis-Mode") == "suggest"
      and c.get("headers", {}).get("X-Javis-Bot") == "1", c)
check("claude, inbox discussion: the owner-only tools are refused by name too",
      all(f"mcp__javis__{t}" in (c.get("denied") or []) for t in OWNER_ONLY), c.get("denied"))
check("claude, inbox discussion: no Chrome tools", not c.get("chrome"), c.get("chrome"))
seen, _ = turn(WEB, ("anthropic-cli", "cli", "", ""))
c = next((x for x in seen if x["engine"] == "claude"), {})
check("claude, plain chat: no allowlist, full access, the owner's hub entry, Chrome tools",
      bool(c) and not c.get("allowed") and c.get("mode") == "full" and "X-Javis-Bot" not in c.get("headers", {})
      and c.get("chrome") is True, c)

# ---- 2. Codex ----
seen, _ = turn(INBOX, ("openai-oauth", "oauth", "", ""))
x = next((s for s in seen if s["engine"] == "codex"), {})
cfg = x.get("config") or []
check("codex, inbox discussion: hub at suggest, read-only sandbox, apps and web search off, the bot filter",
      mcp_hub.CODEX_MODE_KEY + '="suggest"' in cfg and x.get("sandbox") == "read-only"
      and mcp_hub.CODEX_APPS_KEY + "=false" in cfg and 'web_search="disabled"' in cfg
      and "features.plugins=false" in cfg and workflow_codex.BOT_HEADER_KEY + '="1"' in cfg
      and "mcp_servers.node_repl.enabled=false" in cfg, x)
seen, _ = turn(WEB, ("openai-oauth", "oauth", "", ""))
x = next((s for s in seen if s["engine"] == "codex"), {})
cfg = x.get("config") or []
check("codex, plain chat: no level override, no sandbox, no bot filter, as before",
      bool(x) and x.get("sandbox") is None and not any(str(c).startswith(mcp_hub.CODEX_MODE_KEY) for c in cfg)
      and not any(str(c).startswith(workflow_codex.BOT_HEADER_KEY) for c in cfg), x)

# ---- 3. Grok Build and Antigravity ----
for prov, name in (("grok-cli", "grok"), ("antigravity-cli", "agy")):
    seen, _ = turn(INBOX, (prov, "cli", "", ""))
    eng = next((s for s in seen if s["engine"] == name), {})
    hub = next((s for s in seen if s["engine"] == name + "-hub"), {})
    check(f"{name}, inbox discussion: runs at suggest, hub entry at suggest with the bot filter",
          eng.get("mode") == "suggest" and hub.get("mode") == "suggest" and hub.get("bot") is True, seen)
    seen, _ = turn(WEB, (prov, "cli", "", ""))
    eng = next((s for s in seen if s["engine"] == name), {})
    hub = next((s for s in seen if s["engine"] == name + "-hub"), {})
    check(f"{name}, plain chat: runs at full, the owner's hub entry", eng.get("mode") == "full"
          and hub.get("bot") is False, seen)

# ---- 4. API engines ----
# The cheap shortcuts of the API branch (the write proposal canary, the read-only orchestrator and path) plan from the
# turn outside the hub's bot filter: an inbox discussion never enters them, a plain chat still does.
CANARY = []


class _Canary:
    def __init__(self, name):
        self.name = name

    def pending_for(self, sid, msg):
        CANARY.append(self.name + ".pending_for")
        return None

    async def prepare(self, *a, **k):
        CANARY.append(self.name + ".prepare")
        return None


main._get_write_path = lambda: _Canary("write")
main._get_readonly_orchestrator = lambda: _Canary("orchestrator")
main._get_readonly_path = lambda: _Canary("readonly")
CANARY.clear()
seen, _ = turn(INBOX, ("openrouter", "api", "k", "m"))
a = next((s for s in seen if s["engine"] == "api"), {})
check("api, inbox discussion: hub tools at suggest with the bot filter", a.get("mode") == "suggest"
      and a.get("bot") is True, seen)
check("api, inbox discussion: no write proposal or read-only shortcut", CANARY == [], CANARY)
CANARY.clear()
seen, _ = turn(WEB, ("openrouter", "api", "k", "m"))
a = next((s for s in seen if s["engine"] == "api"), {})
check("api, plain chat: full, no bot filter", a.get("mode") == "full" and a.get("bot") is False, seen)
check("api, plain chat: the shortcuts are still tried, as before",
      "write.prepare" in CANARY and "orchestrator.prepare" in CANARY, CANARY)

# ---- 5. The level itself ----
check("the level of an inbox discussion is suggest, also for a message that is not /plan",
      main._muc_quyen_luot_chat({"id": "s1", "channel": "inbox@sale"}, "gửi tin cho khách") == "suggest"
      and main._muc_quyen_luot_chat({"id": "s2", "channel": "web"}, "gửi tin cho khách") == "full")

# ---- 6. A voice call in the discussion ----
# The Live call and the voice fast lane hand their work to the main brain through `_voice_ask_javis`, which runs the
# stored transcript of the open chat (`phien_kho`). The flag it passes is what makes `_tg_answer_engine` run the panel's
# limits; test_inbox_agent_read_only checks that the flag does that on a non-inbox channel.
import asyncio  # noqa: E402

VOICE = []


async def fake_tg_answer(text, meta=None, progress=None, channel="telegram", **kw):
    VOICE.append({"channel": channel, "read_only": kw.get("read_only"), "phien": kw.get("phien_kho")})
    return {"text": "Dạ."}


_tg_answer = main._tg_answer
main._tg_answer = fake_tg_answer
try:
    for label, channel, want in (("inbox discussion", "inbox@sale", True), ("plain chat", WEB, False)):
        VOICE.clear()
        vsid = store.create_session(brain="brain", channel=channel)
        out = asyncio.run(main._voice_ask_javis("Gửi tin cho khách đi em", vsid, "brain"))
        v = VOICE[0] if VOICE else {}
        check(f"voice, {label}: the handoff runs in that chat with read_only={want}",
              out == "Dạ." and v.get("phien") == vsid and v.get("read_only") is want, (out, VOICE))
finally:
    main._tg_answer = _tg_answer

check("no em or en dash in this file", not any(chr(c) in open(__file__, encoding="utf-8").read()
                                               for c in (0x2014, 0x2013)))
if fails:
    print(f"\nFAIL - test_inbox_discussion_partners: {len(fails)}: " + "; ".join(fails))
    raise SystemExit(1)
print("\nOK - test_inbox_discussion_partners: all pass")
