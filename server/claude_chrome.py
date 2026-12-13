"""Claude in Chrome for an owner chat on the Claude Code engine (#2137).

Claude Code only adds its `mcp__claude-in-chrome__*` tools to a print-mode run (what the Agent SDK starts) when it gets
`--chrome` or CLAUDE_CODE_ENABLE_CFC=1: the "Enabled by default" choice of `/chrome` (`claudeInChromeDefaultEnabled` in
`.claude.json`) only counts for an interactive `claude`. So an owner who paired the extension and turned that on still
had no browser tools in a Javis chat. Javis now passes `--chrome` for an owner chat turn when that choice is on and
this `claude` knows the flag. Measured on Claude Code 2.1.340 with no browser and no extension: the 20 tools appear,
start-up takes no longer, and on an API key or a `setup-token` login the CLI silently adds nothing.

Lives in its own module on purpose: `claude_sdk_engine.py` is pinned byte for byte to the source the native trial path
was qualified with, so, like claude_secret_hook.py, this wraps `ClaudeSDK._options` from outside. Only
`main._cli_chrome` turns `chrome` on; customer bots, gated runs and qualification trials never pass the flag.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

_MARK = "_javis_chrome"


def default_on() -> bool:
    """Is "Enabled by default" on in Claude Code's `/chrome`, and does this `claude` know `--chrome`? Off when the
    config file is missing or unreadable, so a machine that never set up Chrome sees no change."""
    d = (os.environ.get("CLAUDE_CONFIG_DIR") or "").strip()
    f = Path(d).expanduser() / ".claude.json" if d else Path.home() / ".claude.json"
    try:
        on = (json.loads(f.read_text(encoding="utf-8")) or {}).get("claudeInChromeDefaultEnabled") is True
    except (OSError, ValueError, AttributeError):
        return False
    if not on:
        return False
    import claude_cli
    return claude_cli.co_co("--chrome")


def add_to_options(eng, opts):
    """Put `--chrome` into the built options when `eng.chrome` is set, the turn runs at full access and the run is
    not gated. The browser tools are not hub tools, so a "suggest" or "auto" turn must not get them. Returns `opts`."""
    if (not getattr(eng, "chrome", False) or getattr(eng, "allowed_tools", None) or not hasattr(opts, "extra_args")
            or (getattr(eng, "javis_mode", None) or "full") != "full"):
        return opts
    opts.extra_args = {**(getattr(opts, "extra_args", None) or {}), "chrome": None}
    return opts


def install() -> bool:
    """Wrap ClaudeSDK._options once. Idempotent."""
    import claude_sdk_engine as eng
    cls = eng.ClaudeSDK
    f = cls._options
    while f is not None:
        if getattr(f, _MARK, False):
            return True
        f = getattr(f, "__wrapped__", None)
    original = cls._options

    def _options(self):
        opts = original(self)
        if getattr(self, "trial_profile", None) is not None:
            return opts
        try:
            return add_to_options(self, opts)
        except Exception:  # noqa: BLE001 - the browser tools must never stop a turn from starting
            return opts

    setattr(_options, _MARK, True)
    _options.__wrapped__ = original
    cls._options = _options
    return True
