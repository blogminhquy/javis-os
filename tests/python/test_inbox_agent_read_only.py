"""Bàn với Agent only reads (2026-12-13): a turn on the inbox channel runs read-only on every engine.

    python tests/run.py inbox_agent_read_only      (no network: fake engines one level below each engine branch)

The inbox agent panel puts a customer's messages in the same turn as the owner's words, so that turn reads and never
acts. `main._tg_answer_engine` runs for real here; only the engine objects and the hub writers are faked.

  1. Grok Build and Antigravity run at `suggest` (their own native limits) and their hub entry carries `suggest`.
  2. Codex: hub level `suggest`, read-only sandbox, ChatGPT apps off, web search, plugins and browsers off, the user's
     own Codex MCP servers switched off; a server name an override cannot express makes the turn text-only, and so
     does the hub being off (no hub entry to carry the level).
  3. API engines get their hub tools at `suggest` (no terminal, no file write, no outside action); with the hub off,
     no connection at all.
  4. Claude Code: an allowlist of its own read tools plus the hub, the hub at `suggest`. Bash, Write, Edit, WebFetch
     and the account's connectors are refused call by call by the engine's gate.
  5. A customer's words ride in the turn, so every engine's hub entry carries a customer bot's filter (X-Javis-Bot):
     the hub then hides OWNER_ONLY_TOOLS (web search and fetch, pages opened as the owner, other customers' chats).
  6. The owner's other chats (here Telegram) keep full access and the owner's tools on every engine.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-inbox-ro-")
os.environ["BRAINS_DIR"] = tempfile.mkdtemp(prefix="javis-inbox-ro-brains-")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import fast_path_runtime  # noqa: E402
import main  # noqa: E402
import mcp_hub  # noqa: E402
import workflow_codex  # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else f"  [{str(detail)[:400]}]"))
    if not cond:
        _fails.append(name)


class _NoFastPath:
    def prepare(self, *a, **k):
        return fast_path_runtime.FastPathPlan("legacy", "test", "legacy")


ROOT_B = Path(main._brain_root("brain"))
(ROOT_B / "agents").mkdir(parents=True, exist_ok=True)
(ROOT_B / "agents" / "sale.md").write_text("---\nname: Sale\nrole: Tư vấn\n---\nTrả lời khách ngắn gọn.\n",
                                           encoding="utf-8")
AGENT = {"brain": str(ROOT_B), "slug": "sale"}
ASK = "[CUSTOMER CHAT: ...]\n\nKhách này nên chốt sao em?"

HUB = []
SEEN = []
USER_SERVERS = ["node_repl"]

main._FAST_PATH = _NoFastPath()
main._plan_account_apply = lambda *a, **k: "main"
main._apply_grok_hub = lambda cli, vault_root=None, mode="full", bot=False: HUB.append(("grok", mode, bot))
main._apply_antigravity_hub = lambda cli, vault_root=None, mode="full", bot=False: HUB.append(("agy", mode, bot))
CODEX_HUB = {"on": True}


def fake_codex_hub(cli, vault_root=None):
    # What `_apply_codex_hub` leaves: a profile, which is the hub entry only while the hub is on.
    cli.profile, cli.hub_turn = "javis-test", CODEX_HUB["on"]
    return cli


main._apply_codex_hub = fake_codex_hub
mcp_hub._has_connections = lambda: True     # one connection on: Claude Code then gets a hub entry
import claude_chrome  # noqa: E402
claude_chrome.default_on = lambda: True     # the owner turned Claude in Chrome on
main._codex_user_mcp_servers = lambda: list(USER_SERVERS)
main.openai_oauth.write_codex_auth = lambda *a, **k: None


class _FakeCli:
    """What the turn sees of GrokCLI / AntigravityCLI: the mode it set is read when the turn runs."""

    def __init__(self, name):
        self.name, self.session_id, self.mode = name, "thread-1", "?"

    def is_available(self):
        return True

    async def query(self, prompt):
        SEEN.append((self.name, self.mode))
        yield {"type": "final", "content": "Dạ."}


def turn(prov, kind, sess, channel, read_only=False):
    base = {"last": None, "sent": set(), "or": None, "cli": None}
    base.update(sess)
    return asyncio.run(main._tg_answer_engine(
        ASK, {"chat_id": "inbox:1", "chat_type": "private"}, None, chat_id="inbox:1", sess=base, brain="brain",
        mcfg={}, prov=prov, kind=kind, api_key="k", api_model="", channel=channel,
        agent=AGENT if channel == "inbox" else None, read_only=read_only))


# ---- 1. Grok Build and Antigravity ----
for prov, key, name in (("grok-cli", "grok", "grok"), ("antigravity-cli", "antigravity", "agy")):
    for channel, want, bot in (("inbox", "suggest", True), ("telegram", "full", False)):
        HUB.clear(); SEEN.clear()
        out = turn(prov, "cli", {key: _FakeCli(name)}, channel)
        check(f"{name} on {channel}: the engine runs at {want}", SEEN == [(name, want)], (SEEN, out))
        check(f"{name} on {channel}: its hub entry carries {want}" + (" and a customer bot's filter" if bot else ""),
              HUB == [(name, want, bot)], HUB)

# ---- 2. Codex ----
MODE_KEY = mcp_hub.CODEX_MODE_KEY + "="


def codex_turn(channel):
    cc = main.CodexCLI(cwd=str(ROOT_B), tag="telegram:t")
    cc.is_available = lambda: False      # stop right after the branch set the process up
    out = turn("openai-oauth", "oauth", {"codex": cc}, channel)
    return cc, out


cc, out = codex_turn("inbox")
cfg = list(cc.extra_config or [])
check("codex on inbox: the turn reached the engine setup", isinstance(out, str) and "Codex" in out, out)
check("codex on inbox: hub tools at suggest", MODE_KEY + '"suggest"' in cfg, cfg)
check("codex on inbox: read-only sandbox (no file edit, no shell network)", cc.sandbox == "read-only", cc.sandbox)
check("codex on inbox: ChatGPT apps off", any(str(x).startswith(mcp_hub.CODEX_APPS_KEY + "=false") for x in cfg), cfg)
check("codex on inbox: the user's own Codex MCP server is off for this process",
      "mcp_servers.node_repl.enabled=false" in cfg, cfg)
check("codex on inbox: web search off (Claude Code there has no WebSearch or WebFetch either)",
      'web_search="disabled"' in cfg, cfg)
check("codex on inbox: plugins (their own MCP servers), browsers and computer use off",
      all(f"features.{f}=false" in cfg for f in ("plugins", "browser_use", "browser_use_external", "computer_use",
                                                   "in_app_browser")), cfg)
check("codex on inbox: a customer bot's filter on its hub entry (no web, no owner-only tool)",
      workflow_codex.BOT_HEADER_KEY + '="1"' in cfg, cfg)
check("codex on inbox: the hub stays (not text-only)", not getattr(cc, "text_only", False))
cc, _ = codex_turn("telegram")
cfg = list(cc.extra_config or [])
check("codex on telegram: no level override and no sandbox, as before",
      not any(str(x).startswith(MODE_KEY) for x in cfg) and cc.sandbox is None
      and "mcp_servers.node_repl.enabled=false" not in cfg and "features.plugins=false" not in cfg
      and not any(str(x).startswith(workflow_codex.BOT_HEADER_KEY) for x in cfg), (cfg, cc.sandbox))
CODEX_HUB["on"] = False
cc, _ = codex_turn("inbox")
check("codex on inbox with the hub off: text-only (the profile would call the connections straight, at no level)",
      getattr(cc, "text_only", False) and cc.profile is None and "mcp_servers={}" in (cc.extra_config or [])
      and not any(str(x).startswith("mcp_servers.javis.") for x in cc.extra_config or []), cc.extra_config)
CODEX_HUB["on"] = True
USER_SERVERS[:] = ["my.server"]
cc, _ = codex_turn("inbox")
check("codex on inbox with a server an override cannot switch off: text-only (no tool at all)",
      getattr(cc, "text_only", False) and cc.profile is None and "mcp_servers={}" in (cc.extra_config or [])
      and cc.sandbox == "read-only", (cc.extra_config, cc.profile))
USER_SERVERS[:] = ["node_repl"]

# ---- 3. API engines ----
API = []


async def fake_api(prov, key, model, messages, reasoning="off", brain=None, mode="full", **kw):
    API.append((mode, kw.get("for_bot", False)))

    async def _g():
        yield {"type": "text", "content": "Dạ."}
    return _g()


real_api_stream_mcp = main._api_stream_mcp
main._api_stream_mcp = fake_api
for channel, want, bot in (("inbox", "suggest", True), ("telegram", "full", False)):
    API.clear()
    out = turn("openrouter", "api", {}, channel)
    check(f"api on {channel}: hub tools at {want}" + (" with a customer bot's filter" if bot else ""),
          API == [(want, bot)] and isinstance(out, dict), (API, out))

# What `for_bot` does inside `_api_stream_mcp`: the hub's bot filter, and no straight connection with the hub off.
DISC = []


async def fake_discover_all(mode, **kw):
    DISC.append(("hub", mode, kw.get("for_bot")))
    return [{"fn": "javis_read_file"}], {"javis_read_file": {}}


async def fake_client_discover(servers):
    DISC.append(("direct",))
    return [{"fn": "pos_create_order"}], {"pos_create_order": {}}


_hub_on = main._hub_enabled
main.mcp_hub.discover_all = fake_discover_all
main.mcp_client.discover = fake_client_discover
main.mcp_store.servers_for_client = lambda: [{"name": "pos", "url": "http://127.0.0.1:9/mcp"}]


def api_tools(for_bot, hub):
    DISC.clear()
    main._hub_enabled = lambda: hub
    try:
        asyncio.run(real_api_stream_mcp("openrouter", "k", "m", [{"role": "user", "content": "x"}], brain="brain",
                                        mode="suggest", owner_sid="inbox-1", for_bot=for_bot))
    except Exception as e:      # noqa: BLE001 - only the discovery before the model call matters here
        DISC.append(("error", type(e).__name__))
    return list(DISC)


check("api tools, panel turn: the hub lists them with the bot filter", api_tools(True, True)[:1] == [
    ("hub", "suggest", True)], DISC)
check("api tools, owner turn: no bot filter", api_tools(False, True)[:1] == [("hub", "suggest", False)], DISC)
check("api tools, panel turn with the hub off: no connection called straight",
      ("direct",) not in api_tools(True, False), DISC)
check("api tools, owner turn with the hub off: connections as before", ("direct",) in api_tools(False, False), DISC)
main._hub_enabled = _hub_on

# ---- 4. Claude Code ----
CL = []


async def fake_cold(cli, prompt):
    opts = cli._options()
    CL.append({"allowed": list(cli.allowed_tools or []), "mode": cli.javis_mode,
               "perm": getattr(opts, "permission_mode", None), "gate": getattr(opts, "can_use_tool", None),
               "denied": list(getattr(opts, "disallowed_tools", None) or []), "config": cli.mcp_config,
               "chrome": getattr(cli, "chrome", None)})
    yield {"type": "final", "content": "Dạ."}


main.claude_warm.cold_query = fake_cold


def claude_turn(channel, read_only=False):
    cli = main.claude_engine(system_prompt="x", cwd=main._brain_root("brain"), tag="telegram:inbox:1")
    CL.clear()
    out = turn("anthropic-cli", "cli", {"cli": cli}, channel, read_only=read_only)
    return cli, out


cli, out = claude_turn("inbox")
seen = CL[0] if CL else {}
check("claude on inbox: the turn ran", isinstance(out, dict) and seen, (out, CL))
check("claude on inbox: allowlist of its read tools plus the hub",
      set(seen.get("allowed") or []) == set(main.READONLY_TOOLS) | set(mcp_hub.allow_patterns()), seen.get("allowed"))
check("claude on inbox: hub at suggest", seen.get("mode") == "suggest", seen)
check("claude on inbox: every other tool goes through the engine's gate",
      seen.get("perm") == "default" and seen.get("gate") is not None, seen)


def gate(name):
    return type(asyncio.run(cli._permission_gate(name, {}, None))).__name__


for tool in ("Bash", "Write", "Edit", "NotebookEdit", "WebFetch", "mcp__claude_ai_Gmail__send_message"):
    check(f"claude on inbox: {tool} is refused", gate(tool) == "PermissionResultDeny", gate(tool))
for tool in ("Read", "Grep", "mcp__javis__javis_read_file"):
    check(f"claude on inbox: {tool} may run", gate(tool) == "PermissionResultAllow", gate(tool))
hub_cfg = Path(seen.get("config") or "/nonexistent")
hub_headers = (json.loads(hub_cfg.read_text(encoding="utf-8"))["mcpServers"]["javis"]["headers"]
               if hub_cfg.is_file() else {})
check("claude on inbox: its hub entry is a customer bot's (X-Javis-Bot) at suggest",
      hub_headers.get("X-Javis-Bot") == "1" and hub_headers.get("X-Javis-Mode") == "suggest", hub_headers)
check("claude on inbox: no Claude in Chrome tools (a customer's words ride in the turn)", seen.get("chrome") is False,
      seen.get("chrome"))
check("claude on inbox: the owner-only tools are refused by name too (web fetch, login, other customers' chats)",
      all(f"mcp__javis__{t}" in seen.get("denied", []) for t in ("javis_web_fetch", "javis_web_search",
                                                                   "javis_login", "inbox_find")), seen.get("denied"))
_hub_on, _loop_allow = main._hub_enabled, main._loop_mcp_allow
main._hub_enabled = lambda: False
main._loop_mcp_allow = lambda: ["mcp__pos"]     # one connection, which the hub-off path calls straight
cli, out = claude_turn("inbox")
seen = CL[0] if CL else {}
check("claude on inbox with the hub off: only its read tools (the connections would run at no level)",
      sorted(seen.get("allowed") or []) == sorted(main.READONLY_TOOLS), seen.get("allowed"))
main._hub_enabled, main._loop_mcp_allow = _hub_on, _loop_allow
cli, out = claude_turn("telegram")
seen = CL[0] if CL else {}
check("claude on telegram: no allowlist, full access, Chrome tools, as before",
      not seen.get("allowed") and seen.get("mode") == "full" and seen.get("perm") == "bypassPermissions"
      and seen.get("chrome") is True, seen)
tg_cfg = Path(seen.get("config") or "/nonexistent")
check("claude on telegram: the owner's hub entry (no bot filter)", tg_cfg.is_file()
      and "X-Javis-Bot" not in json.loads(tg_cfg.read_text(encoding="utf-8"))["mcpServers"]["javis"]["headers"],
      seen.get("config"))

# A voice call in a panel discussion hands its work off on channel "cli" with `read_only` (`_voice_ask_javis`): the
# same limits as a panel turn, while the same channel without the flag keeps the owner's tools.
cli, out = claude_turn("cli", read_only=True)
seen = CL[0] if CL else {}
check("claude on cli with read_only: read tools plus the hub at suggest, the bot filter, no Chrome tools",
      set(seen.get("allowed") or []) == set(main.READONLY_TOOLS) | set(mcp_hub.allow_patterns())
      and seen.get("mode") == "suggest" and seen.get("chrome") is False
      and "mcp__javis__javis_web_fetch" in seen.get("denied", []), seen)
cli, out = claude_turn("cli")
seen = CL[0] if CL else {}
check("claude on cli without it: full access and Chrome tools, as before",
      not seen.get("allowed") and seen.get("mode") == "full" and seen.get("chrome") is True, seen)
for prov, key, name in (("grok-cli", "grok", "grok"), ("antigravity-cli", "antigravity", "agy")):
    HUB.clear(); SEEN.clear()
    out = turn(prov, "cli", {key: _FakeCli(name)}, "cli", read_only=True)
    check(f"{name} on cli with read_only: runs at suggest, hub entry with the bot filter",
          SEEN == [(name, "suggest")] and HUB == [(name, "suggest", True)], (SEEN, HUB, out))

# The per-turn Antigravity config file (agy builds that take one) carries the filter as well, in a file of its own.
p_bot = Path(mcp_hub.antigravity_config_path("suggest", str(ROOT_B), bot=True))
p_own = Path(mcp_hub.antigravity_config_path("suggest", str(ROOT_B)))
check("agy per-turn config: the panel's has X-Javis-Bot in its own file, the owner's has none",
      p_bot != p_own and '"X-Javis-Bot": "1"' in p_bot.read_text(encoding="utf-8")
      and "X-Javis-Bot" not in p_own.read_text(encoding="utf-8"), (p_bot, p_own))

body = Path(__file__).read_text(encoding="utf-8")
check("no em or en dash in this file", chr(0x2014) not in body and chr(0x2013) not in body)

print()
if _fails:
    print(f"FAIL - test_inbox_agent_read_only: {len(_fails)}: " + ", ".join(_fails))
    sys.exit(1)
print("OK - test_inbox_agent_read_only: all pass")
