"""What a child process inherits from the server's environment: everything except the secrets.

After Harness2's fix "stop passing API keys and host tokens to agent subprocesses" (google-research/harness2#37,
2026-11-01). Javis started every stdio MCP server and every CLI engine (Claude Code, Codex, Grok Build, Antigravity)
with a copy of its whole environment. On a Docker install that copy holds the dashboard's admin password
(`JAVIS_ADMIN_PASSWORD`) and the update token, and Javis itself puts the saved ElevenLabs key there. An agent that runs
`env` while debugging then copies them into its transcript, which goes to the model provider and into the chat
history; an MCP package can write them into its own logs or a crash report.

This guards against that kind of leak. It is not a sandbox: a child running as the same OS user can still read
Javis's state files.

Two tiers:
- Javis's own secrets (`OWN_SECRETS`, and any `JAVIS_*` name that looks like a credential) never reach a child.
- Every other credential-looking name (`*_API_KEY`, `*_TOKEN`, `*_SECRET`, `*PASSWORD*`...) is also kept from stdio
  MCP servers. They are third-party packages, and a connection that needs a key sets it in its own `env`, which the
  caller adds back on top. CLI engines keep these, because an engine may run on a provider key the owner put in the
  environment (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `XAI_API_KEY`).
"""
from __future__ import annotations

import os
import re
from typing import List, Mapping, Optional

OWN_SECRETS = frozenset({
    "JAVIS_ADMIN_PASSWORD",       # docker-compose: the dashboard's admin password
    "WATCHTOWER_TOKEN",           # docker-compose: what the Update button sends to Watchtower
    "WATCHTOWER_HTTP_API_TOKEN",
})
# Not here on purpose: ELEVENLABS_API_KEY. config.apply_tool_env puts the key saved in Settings > Voice into the
# environment so the engines' shell children (video-use transcription) get it; for_mcp still withholds it from
# third-party MCP servers as a credential.
_CREDENTIAL = re.compile(r"(?:^|_)(?:API_?KEY|KEY|TOKEN|SECRET|PASSWORD|PASSWD|PASSPHRASE|CREDENTIALS?|COOKIE|"
                         r"PRIVATE_KEY|ACCESS_KEY|AUTH)(?:_|$)")
# Names that look like credentials but are not, and that tools started as children rely on.
_NOT_CREDENTIAL = frozenset({"SSH_AUTH_SOCK", "GPG_AGENT_INFO", "GNUPGHOME"})


def is_own_secret(name: str) -> bool:
    """A secret of Javis or of its deploy files: never passed to any child."""
    n = str(name or "").upper()
    return n in OWN_SECRETS or (n.startswith("JAVIS_") and bool(_CREDENTIAL.search(n[len("JAVIS_"):])))


def is_credential(name: str) -> bool:
    """Any name that reads like a key, token, password or cookie."""
    n = str(name or "").upper()
    return n not in _NOT_CREDENTIAL and bool(_CREDENTIAL.search(n))


def _source(base: Optional[Mapping[str, str]]) -> Mapping[str, str]:
    return os.environ if base is None else base


def for_engine(base: Optional[Mapping[str, str]] = None) -> dict:
    """The environment of a CLI engine: the server's (or `base`) without Javis's own secrets."""
    return {k: v for k, v in _source(base).items() if not is_own_secret(k)}


def for_mcp(base: Optional[Mapping[str, str]] = None) -> dict:
    """The base environment of a stdio MCP server: no Javis secret and no other credential. The caller puts the
    connection's own `env` on top, so a key the owner configured for this connection still arrives."""
    return {k: v for k, v in _source(base).items() if not is_own_secret(k) and not is_credential(k)}


def withheld_from_mcp(base: Optional[Mapping[str, str]] = None, given: Optional[Mapping[str, str]] = None) -> List[str]:
    """Names of credentials in the server's environment that a stdio MCP server does not get and its connection does
    not set either (Javis's own secrets left out): what to name in a log line when a server fails for want of one."""
    own = {str(k).upper() for k in (given or {})}
    return sorted(k for k in _source(base)
                  if is_credential(k) and not is_own_secret(k) and str(k).upper() not in own)


def blanked(base: Optional[Mapping[str, str]] = None) -> dict:
    """For a launcher that always copies the server's environment and only lets the caller override names (the
    Claude Agent SDK): each of Javis's own secrets set to an empty string."""
    return {k: "" for k in _source(base) if is_own_secret(k)}
