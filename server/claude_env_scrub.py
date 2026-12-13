"""Javis's own secrets reach every Claude Code turn empty (child_env, after Harness2#37).

The Agent SDK starts `claude` with the server's whole environment and only lets options override names, so the admin
password or a Javis token would be readable by a `printenv` the agent runs, and could land in a transcript or a log.
This adds each of those names to the options' env as an empty string.

Lives in its own module on purpose: `claude_sdk_engine.py` is pinned byte for byte to the source the native trial path
was qualified with (docs/superpowers/evidence/2026-10-25-m5-native-qualification-cli310.json), so, like
claude_secret_hook.py, this wraps `ClaudeSDK._options` from outside. `claude_cli` installs it where it builds every
Claude engine, before the secret hook (that one must stay the outermost wrapper). A qualified trial profile
(`trial_profile`) builds its own options and is left untouched.
"""
from __future__ import annotations

_MARK = "_javis_env_scrub"


def add_to_options(opts):
    """Blank Javis's own secrets in built ClaudeAgentOptions, keeping every other override. Returns `opts`."""
    if opts is None or not hasattr(opts, "env"):
        return opts
    import child_env
    blank = child_env.blanked()
    if blank:
        opts.env = {**(getattr(opts, "env", None) or {}), **blank}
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
            return add_to_options(opts)
        except Exception:  # noqa: BLE001 - a scrub that fails must never stop a turn from starting
            return opts

    setattr(_options, _MARK, True)
    _options.__wrapped__ = original
    cls._options = _options
    return True
