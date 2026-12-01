"""Codex runs Auto goal turns text-only (2026-11-30).

    python tests/run.py codex_text_only_shared      (no network, no Codex binary needed)

An Auto goal whose background engine was ChatGPT (Codex) never ran: `resonance.pick_text_only_link` refused every
engine with native tools, and `aux_engine.strip_tools` only wiped Codex's MCP, so Codex kept its shell. The group
turn already had a tested text-only recipe for Codex (team_engine). That recipe now lives in `claude_cli` and is
shared: `strip_tools` applies it, and the Resonance gate accepts a Codex link only while `codex_is_text_only` holds.
"""
from _paths import ROOT, SERVER  # noqa: F401
import copy
import os
import tempfile
import types

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-codex-text-only-"))

import aux_engine  # noqa: E402
import claude_cli  # noqa: E402
import resonance as R  # noqa: E402
import team_engine  # noqa: E402
from claude_cli import CodexCLI, codex_is_text_only, codex_text_only  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
    if not cond:
        fails.append(name)


def codex(**kw):
    cc = CodexCLI(cwd=tempfile.mkdtemp(prefix="cx-"), tag="resonance", model="gpt-5.5")
    cc.profile = "javis"
    cc.hub_turn = True
    cc.steer = True
    cc.sandbox = None
    cc.extra_config = ["mcp_servers.javis.http_headers.X-Javis-Vault=\"/b\"", "features.shell_tool=true",
                       'web_search="live"', 'service_tier="priority"', 'model_reasoning_effort="high"']
    for k, v in kw.items():
        setattr(cc, k, v)
    return cc


# 1. The recipe
cc = codex_text_only(codex())
check("text-only: no profile, no hub key, no steering", cc.profile is None and not cc.hub_turn and not cc.steer)
check("text-only: read-only sandbox", cc.sandbox == "read-only")
check("text-only: MCP wiped, web search off", "mcp_servers={}" in cc.extra_config
      and 'web_search="disabled"' in cc.extra_config, cc.extra_config)
check("text-only: every native tool feature off",
      all(f"features.{f}=false" in cc.extra_config for f in claude_cli.CODEX_TEXT_ONLY_OFF_FEATURES))
check("text-only: earlier MCP, feature and web overrides are gone",
      not any(c.startswith("mcp_servers.javis") or c == "features.shell_tool=true" or c == 'web_search="live"'
              for c in cc.extra_config), cc.extra_config)
check("text-only: normal service tier", 'service_tier="default"' in cc.extra_config
      and 'service_tier="priority"' not in cc.extra_config, cc.extra_config)
check("text-only: unrelated settings kept", 'model_reasoning_effort="high"' in cc.extra_config)
check("text-only: verified", codex_is_text_only(cc))
args = cc._build_args() if cc.cli_path else None
if args:
    check("argv: read-only sandbox, no bypass, no profile", "--dangerously-bypass-approvals-and-sandbox" not in args
          and args[args.index("--sandbox") + 1] == "read-only" and "-p" not in args, args)

# 2. Anything that loosens it afterwards fails the check
for name, mutate in [
    ("an MCP server added back", lambda c: c.extra_config.append('mcp_servers.x.command="sh"')),
    ("a feature turned back on", lambda c: c.extra_config.append("features.shell_tool=true")),
    ("web search turned back on", lambda c: c.extra_config.append('web_search="live"')),
    ("a profile set", lambda c: setattr(c, "profile", "javis")),
    ("the hub turn key on", lambda c: setattr(c, "hub_turn", True)),
    ("live steering on", lambda c: setattr(c, "steer", True)),
    ("the sandbox loosened", lambda c: setattr(c, "sandbox", "workspace-write")),
    ("the sandbox bypassed", lambda c: setattr(c, "sandbox", None)),
    ("a feature flag dropped", lambda c: c.extra_config.remove("features.shell_tool=false")),
]:
    c2 = copy.deepcopy(cc)
    mutate(c2)
    check(f"check refuses: {name}", not codex_is_text_only(c2))
check("check refuses a Codex never put in text-only mode", not codex_is_text_only(codex()))

# 3. One recipe: the group turn uses the same function and list
check("team_engine uses the shared recipe", team_engine.codex_text_only is codex_text_only
      and team_engine.CODEX_OFF_FEATURES == claude_cli.CODEX_TEXT_ONLY_OFF_FEATURES)

# 4. strip_tools (judge, reply policy, Auto goal...) now makes Codex text-only, not only MCP-free
base = types.SimpleNamespace(allowed_tools=["javis_khong_cong_cu"], cwd=tempfile.mkdtemp(prefix="cx-base-"))
for env in ("auto", "off"):
    os.environ["JAVIS_CODEX_SANDBOX"] = env
    st = aux_engine.strip_tools(codex(), base)
    check(f"strip_tools (JAVIS_CODEX_SANDBOX={env}): Codex verified text-only", codex_is_text_only(st))
os.environ.pop("JAVIS_CODEX_SANDBOX", None)

# 5. The Resonance gate
CODEX = {"provider": "openai-oauth", "model": "gpt-5.5"}
ok_c = aux_engine.strip_tools(codex(), base)
e, info = R.pick_text_only_link(ok_c, base, CODEX, aux_engine._FallbackChain)
check("gate: text-only Codex accepted on the chosen provider", e is ok_c and info["text_only"] is True
      and info["provider"] == "openai-oauth", info)
e, info = R.pick_text_only_link(codex(), base, CODEX, aux_engine._FallbackChain)
check("gate: Codex with native tools still refused", e is None and "công cụ native" in info.get("blocked", ""), info)
bad = aux_engine.strip_tools(codex(), base)
bad.extra_config.append('mcp_servers.x.command="sh"')
e, info = R.pick_text_only_link(bad, base, CODEX, aux_engine._FallbackChain)
check("gate: Codex loosened after strip_tools refused", e is None, info)
fake = types.SimpleNamespace(text_only=True, profile=None, hub_turn=False, steer=False, sandbox="read-only",
                             extra_config=list(ok_c.extra_config), provider="grok-cli", model="")
e, info = R.pick_text_only_link(fake, base, {"provider": "grok-cli"}, aux_engine._FallbackChain)
check("gate: another engine dressed like Codex is not accepted", e is None, info)

# 6. The owner-facing advice names ChatGPT (Codex) as a working choice
src = open(os.path.join(SERVER, "resonance.py"), encoding="utf-8").read()
check("goal advice lists ChatGPT (Codex)", src.count("Claude Code, ChatGPT (Codex)") >= 2)

if fails:
    raise SystemExit(f"{len(fails)} FAIL: {fails}")
print("ALL PASS")
