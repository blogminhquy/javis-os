"""Bàn với Agent only reads (2026-12-13): a turn on the inbox channel runs read-only on every engine.

    python tests/run.py inbox_agent_read_only      (no network: fake engines one level below each engine branch)

The inbox agent panel puts a customer's messages in the same turn as the owner's words, so that turn reads and never
acts. `main._tg_answer_engine` runs for real here; only the engine objects and the hub writers are faked.

  1. Grok Build and Antigravity run at `suggest` (their own native limits) and their hub entry carries `suggest`.
  2. Codex: hub level `suggest`, read-only sandbox, ChatGPT apps off, web search, plugins and browsers off, the user's
     own Codex MCP servers switched off; a server name an override cannot express makes the turn text-only.
  3. API engines get their hub tools at `suggest` (no terminal, no file write, no outside action).
  4. Claude Code: an allowlist of its own read tools plus the hub, the hub at `suggest`. Bash, Write, Edit, WebFetch
     and the account's connectors are refused call by call by the engine's gate.
  5. The owner's other chats (here Telegram) keep full access on every engine.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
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
main._apply_grok_hub = lambda cli, vault_root=None, mode="full": HUB.append(("grok", mode))
main._apply_antigravity_hub = lambda cli, vault_root=None, mode="full": HUB.append(("agy", mode))
main._apply_codex_hub = lambda cli, vault_root=None: cli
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


def turn(prov, kind, sess, channel):
    base = {"last": None, "sent": set(), "or": None, "cli": None}
    base.update(sess)
    return asyncio.run(main._tg_answer_engine(
        ASK, {"chat_id": "inbox:1", "chat_type": "private"}, None, chat_id="inbox:1", sess=base, brain="brain",
        mcfg={}, prov=prov, kind=kind, api_key="k", api_model="", channel=channel,
        agent=AGENT if channel == "inbox" else None))


# ---- 1. Grok Build and Antigravity ----
for prov, key, name in (("grok-cli", "grok", "grok"), ("antigravity-cli", "antigravity", "agy")):
    for channel, want in (("inbox", "suggest"), ("telegram", "full")):
        HUB.clear(); SEEN.clear()
        out = turn(prov, "cli", {key: _FakeCli(name)}, channel)
        check(f"{name} on {channel}: the engine runs at {want}", SEEN == [(name, want)], (SEEN, out))
        check(f"{name} on {channel}: its hub entry carries {want}", HUB == [(name, want)], HUB)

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
check("codex on inbox: the hub stays (not text-only)", not getattr(cc, "text_only", False))
cc, _ = codex_turn("telegram")
cfg = list(cc.extra_config or [])
check("codex on telegram: no level override and no sandbox, as before",
      not any(str(x).startswith(MODE_KEY) for x in cfg) and cc.sandbox is None
      and "mcp_servers.node_repl.enabled=false" not in cfg and "features.plugins=false" not in cfg, (cfg, cc.sandbox))
USER_SERVERS[:] = ["my.server"]
cc, _ = codex_turn("inbox")
check("codex on inbox with a server an override cannot switch off: text-only (no tool at all)",
      getattr(cc, "text_only", False) and cc.profile is None and "mcp_servers={}" in (cc.extra_config or [])
      and cc.sandbox == "read-only", (cc.extra_config, cc.profile))
USER_SERVERS[:] = ["node_repl"]

# ---- 3. API engines ----
API = []


async def fake_api(prov, key, model, messages, reasoning="off", brain=None, mode="full", **kw):
    API.append(mode)

    async def _g():
        yield {"type": "text", "content": "Dạ."}
    return _g()


main._api_stream_mcp = fake_api
for channel, want in (("inbox", "suggest"), ("telegram", "full")):
    API.clear()
    out = turn("openrouter", "api", {}, channel)
    check(f"api on {channel}: hub tools at {want}", API == [want] and isinstance(out, dict), (API, out))

# ---- 4. Claude Code ----
CL = []


async def fake_cold(cli, prompt):
    opts = cli._options()
    CL.append({"allowed": list(cli.allowed_tools or []), "mode": cli.javis_mode,
               "perm": getattr(opts, "permission_mode", None), "gate": getattr(opts, "can_use_tool", None)})
    yield {"type": "final", "content": "Dạ."}


main.claude_warm.cold_query = fake_cold


def claude_turn(channel):
    cli = main.claude_engine(system_prompt="x", cwd=main._brain_root("brain"), tag="telegram:inbox:1")
    CL.clear()
    out = turn("anthropic-cli", "cli", {"cli": cli}, channel)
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
for tool in ("Read", "Grep", "mcp__javis__inbox_find"):
    check(f"claude on inbox: {tool} may run", gate(tool) == "PermissionResultAllow", gate(tool))
cli, out = claude_turn("telegram")
seen = CL[0] if CL else {}
check("claude on telegram: no allowlist, full access, as before",
      not seen.get("allowed") and seen.get("mode") == "full" and seen.get("perm") == "bypassPermissions", seen)

body = Path(__file__).read_text(encoding="utf-8")
check("no em or en dash in this file", chr(0x2014) not in body and chr(0x2013) not in body)

print()
if _fails:
    print(f"FAIL - test_inbox_agent_read_only: {len(_fails)}: " + ", ".join(_fails))
    sys.exit(1)
print("OK - test_inbox_agent_read_only: all pass")
