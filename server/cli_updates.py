"""One look at both plan CLIs for the Models page: installed version, newest on npm, and whether to update now (2026-12-08).

The Models page asks `GET /cli/updates` each time it opens. For Claude Code and Codex it answers which version runs,
which one npm calls `latest`, whether the card can update it, and the switch. When the switch is on and npm has a newer
version, the page-open check starts the update itself (server side, in the background), so a new model is there the
moment the owner looks for it, not up to a day later when the daily run comes round.

`auto_due` keeps that from turning into a loop: one try per new version, and not again within a few minutes.
"""
from __future__ import annotations

import time

import claude_cli
import claude_update
import codex_update
import deploy_info
import npm_latest

RECENT_TRY_S = 10 * 60


def newer(installed: str, latest: str) -> bool:
    """npm has a version above the installed one. Unknown on either side = no."""
    return bool(installed and latest) and claude_update.older_than(installed, latest)


def auto_due(info: dict, state: dict, now: float | None = None) -> bool:
    """Whether the page-open check should update this CLI now.

    Only when the switch is on, the card can update, npm has a newer version, no try ran in the last few minutes, and
    the last try did not already aim at this very version (a `claude update` on the stable channel stays a step behind
    npm's `latest`; a machine with no write access fails every time: either way once per release is enough)."""
    now = time.time() if now is None else now
    if not (info.get("auto") and info.get("can_update") and info.get("newer")):
        return False
    if now - float(state.get("ts") or 0) < RECENT_TRY_S:
        return False
    return not (state.get("for_latest") and state.get("for_latest") == info.get("latest"))


def claude_info(fresh: bool = False) -> dict:
    cli = claude_cli.find_claude_cli()
    docker = deploy_info.deploy_mode() == "docker"
    installed = claude_update.cli_version(cli) if cli else ""
    latest = npm_latest.latest(claude_update.NPM_PACKAGE, fresh=fresh) if cli else ""
    return {"found": bool(cli), "installed": installed, "latest": latest, "newer": newer(installed, latest),
            "can_update": bool(cli) and not docker, "docker": docker,
            "auto": claude_update.bat(), "auto_env_off": claude_update.env_off(),
            "last": claude_update.doc_trang_thai()}


def codex_info(fresh: bool = False) -> dict:
    cli = claude_cli.find_codex_cli()
    installed = codex_update.installed_version(cli) if cli else ""
    latest = codex_update.latest(fresh=fresh) if cli else ""
    return {"found": bool(cli), "installed": installed, "latest": latest, "newer": newer(installed, latest),
            "can_update": bool(cli), "docker": deploy_info.deploy_mode() == "docker",
            "auto": codex_update.enabled(), "auto_env_off": codex_update.env_off(),
            "manual": codex_update.manual_command(cli) if cli else "", "last": codex_update.read_state()}
