"""Restricted ChatGPT (Codex) builds: workflow steps with file writes delegated to the gated hub, and read-only
chat turns."""
from __future__ import annotations

import json
import re

from claude_cli import CodexCLI, codex_sandbox_cho_mode

HEADER = "X-Javis-Tool-Allowlist"
_FILE_TOOLS = {
    "Read": ("javis_read_file",),
    "LS": ("javis_list_dir",),
    "Glob": ("javis_list_dir", "javis_search_files"),
    "Grep": ("javis_search_files",),
    "Write": ("javis_write_file",),
    "Edit": ("javis_edit_file",),
    "WebFetch": ("javis_web_fetch",),
    "WebSearch": ("javis_web_search",),
}


def hub_allowlist(allowed):
    """Translate the existing Claude allowlist without granting an unrestricted dispatcher."""
    names = set()
    for item in allowed:
        name = str(item)
        if name in _FILE_TOOLS:
            names.update(_FILE_TOOLS[name])
        elif name.startswith(("mcp__javis__", "mcp__javis-plugins__")):
            names.add(name.split("__", 2)[2])
        elif name.startswith("mcp__") and len(name.split("__", 2)) == 3:
            names.add(name[5:])
        else:
            raise ValueError("Restricted ChatGPT workflow cannot grant tool: " + name)
    return sorted(names)


def build(*, cwd, model, instructions, allowed, mode, apply_hub, extra_servers):
    """No Claude fallback and no native write/network escape from an explicit tool list."""
    if codex_sandbox_cho_mode("suggest") != "read-only":
        raise ValueError("Restricted ChatGPT workflow requires the read-only Codex sandbox")
    if any(not re.fullmatch(r"[A-Za-z0-9_-]+", name) for name in extra_servers):
        raise ValueError("Restricted ChatGPT workflow cannot safely disable an external MCP server name")
    names = hub_allowlist(allowed)
    cli = CodexCLI(cwd=cwd, tag="workflow", model=model, instructions=instructions)
    if not cli.is_available():
        raise ValueError("ChatGPT workflow requires the Codex CLI")
    apply_hub(cli, cwd)
    if not cli.profile or not cli.hub_turn:
        raise ValueError("Restricted ChatGPT workflow requires the Javis MCP Hub")
    import mcp_hub
    cli.sandbox = "read-only"
    mcp_hub.dat_codex_mode(cli.extra_config, mode)
    mcp_hub.dat_codex_hub_bat_buoc(cli.extra_config)
    mcp_hub.dat_codex_tat_app(cli.extra_config)
    cli.extra_config += [
        "features.shell_tool=false", "features.multi_agent=false", "features.plugins=false",
        "features.browser_use=false", "features.browser_use_external=false",
        "features.computer_use=false", "features.image_generation=false", "features.goals=false",
        "features.skill_mcp_dependency_install=false", 'web_search="disabled"',
        "sandbox_workspace_write.network_access=false",
        'service_tier="default"',
        "mcp_servers.javis.http_headers." + HEADER + "=" + json.dumps(json.dumps(names)),
    ]
    # Keep the owner's persistent MCP configuration intact. Servers outside the permissioned
    # hub are disabled only for this restricted workflow process.
    cli.extra_config += ["mcp_servers." + name + ".enabled=false" for name in extra_servers]
    if not any("*" in name for name in names):
        cli.extra_config.append("mcp_servers.javis.enabled_tools=" + json.dumps(names))
    return cli


# The hub hides OWNER_ONLY_TOOLS from a process whose hub entry carries this header (mcp_hub, X-Javis-Bot).
BOT_HEADER_KEY = "mcp_servers.javis.http_headers.X-Javis-Bot"

# Native Codex features a read-only chat turn keeps off: each acts outside the gated hub (plugins bring their own MCP
# servers, a browser clicks on live pages) or starts work the turn does not see.
READ_ONLY_OFF = ("multi_agent", "multi_agent_v2", "plugins", "browser_use", "browser_use_external", "computer_use",
                 "in_app_browser", "image_generation", "goals", "skill_mcp_dependency_install")


def read_only_turn(cli, user_servers):
    """A Codex chat turn that only reads (Bàn với Agent): hub tools at `suggest` with a customer bot's filter (a
    customer's words ride in this turn, so the hub hides OWNER_ONLY_TOOLS: web search and fetch, pages opened signed
    in as the owner, every other customer's chat), ChatGPT apps off, web search off and the features in READ_ONLY_OFF
    off, as Claude Code there gets only Read, Glob, Grep and LS. The read-only sandbox refuses Codex's own file edits
    and keeps its shell off the network; it is set even when JAVIS_CODEX_SANDBOX=off, as `codex_text_only` does: where
    it cannot start (Docker) a shell command fails, while hub reads still work. The user's own top-level Codex MCP
    servers would run outside the hub, so they are switched off for this process (their config.toml is untouched).
    Text-only instead: with no hub entry (hub off: the profile then lists the connections straight, at no level, and
    an override under mcp_servers.javis would be a half entry Codex refuses, see aux_engine), or a server name an
    override cannot express."""
    import sys
    import mcp_hub
    from claude_cli import codex_text_only
    names = [str(n) for n in user_servers]
    if not (getattr(cli, "profile", None) and getattr(cli, "hub_turn", False)):
        print("[codex read-only] no Javis hub entry: text-only turn", file=sys.stderr)
        return codex_text_only(cli)
    if any(not re.fullmatch(r"[A-Za-z0-9_-]+", n) for n in names):
        print("[codex read-only] an MCP server of the Codex config cannot be switched off: text-only turn",
              file=sys.stderr)
        return codex_text_only(cli)
    cli.sandbox = "read-only"
    mcp_hub.dat_codex_mode(cli.extra_config, "suggest")
    mcp_hub.dat_codex_tat_app(cli.extra_config)
    drop = (("web_search=", "sandbox_workspace_write.network_access=", BOT_HEADER_KEY + "=")
            + tuple(f"features.{f}=" for f in READ_ONLY_OFF) + tuple(f"mcp_servers.{n}.enabled=" for n in names))
    cli.extra_config[:] = [x for x in cli.extra_config if not str(x).startswith(drop)]
    cli.extra_config += [BOT_HEADER_KEY + '="1"']
    cli.extra_config += ['web_search="disabled"', "sandbox_workspace_write.network_access=false"]
    cli.extra_config += [f"features.{f}=false" for f in READ_ONLY_OFF]
    cli.extra_config += [f"mcp_servers.{n}.enabled=false" for n in names]
    return cli
