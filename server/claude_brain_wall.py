"""The wall between brains (brain_wall.py) around a Claude Code process.

Two things, both from outside `ClaudeSDK._options` like claude_secret_hook.py, because claude_sdk_engine.py is pinned byte
for byte to the source the native trial path was qualified with:
- a PreToolUse hook that judges Claude Code's own file tools by their path and a shell command by the paths it names, so the
  model reads why a call is refused and what the owner can do about it;
- where the kernel can hold the process itself, `cli_path` becomes a small script that starts `claude` behind the wall.

A turn without a wall (the owner's own chat with Javis Core, a Javis with one brain) gets neither.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from team_gate import SHELL_TOOLS            # on Windows the shell of Claude Code is PowerShell

_MARK = "_javis_brain_wall"
_WRITE_TOOLS = frozenset({"Write", "Edit", "MultiEdit", "NotebookEdit"})
_SEARCH_TOOLS = frozenset({"Glob", "Grep"})
_FILE_TOOLS = _WRITE_TOOLS | _SEARCH_TOOLS | {"Read", "LS", "NotebookRead"}
_PATH_KEYS = ("file_path", "notebook_path", "path")
_WILD = re.compile(r"[*?\[{]")


def refusal_for(name: str, tool_input, wall, cwd="", by_kernel=False) -> str:
    """Why this call is refused, "" when it may run. Pure: no engine, no SDK. `by_kernel`: see brain_wall.text_refusal."""
    import brain_wall
    inp = tool_input if isinstance(tool_input, dict) else {}
    if name in SHELL_TOOLS:
        return brain_wall.text_refusal(wall, str(inp.get("command") or ""), by_kernel)
    if name not in _FILE_TOOLS:
        return ""
    base = Path(str(cwd or wall.home))
    raw = next((str(inp[k]) for k in _PATH_KEYS if inp.get(k)), "")
    where = base / Path(raw).expanduser() if raw else base
    shown = raw or str(base)
    if name == "Glob" and inp.get("pattern"):       # judged by the folder its fixed part leads to
        parts = Path(str(inp["pattern"])).expanduser().parts
        wild = next((i for i, x in enumerate(parts) if _WILD.search(x)), len(parts))
        if ".." in parts[wild:]:
            where, shown = Path(brain_wall.brains_dir()), str(inp["pattern"])
        elif wild:
            where, shown = where / Path(*parts[:wild]), str(inp["pattern"])
    return brain_wall.path_refusal(wall, str(where), shown, writing=name in _WRITE_TOOLS, recursive=name in _SEARCH_TOOLS)


def make_hook(home, cwd="", work=(), held=()):
    """`held`: what the kernel closed to this process when it started, () when it runs without that."""
    async def brain_wall_hook(input_data, tool_use_id, context):
        """PreToolUse. The brains and their switches are read at every call: a warm process outlives a change of them.
        Fails closed for the file tools."""
        name = str((input_data or {}).get("tool_name") or "")
        if name not in SHELL_TOOLS and name not in _FILE_TOOLS:
            return {}
        try:
            import brain_wall
            wall = brain_wall.wall(home, work)
            by_kernel = bool(held) and wall is not None and set(wall.closed) <= set(held)     # none closed since then
            why = refusal_for(name, (input_data or {}).get("tool_input"), wall, cwd, by_kernel) if wall else ""
        except Exception as e:  # noqa: BLE001
            print(f"[brain wall] {name}: {type(e).__name__}: {e}", file=sys.stderr)
            why = "" if name in SHELL_TOOLS else (
                f"Javis could not check which brain this path belongs to ({type(e).__name__}), so the call was refused.")
        if not why:
            return {}
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                       "permissionDecisionReason": why}}

    setattr(brain_wall_hook, _MARK, True)
    return brain_wall_hook


def _sdk_program() -> str:
    """The `claude` the SDK picks by itself when it is given no path: the one it ships, else the one on PATH."""
    import shutil
    import claude_agent_sdk
    own = Path(claude_agent_sdk.__file__).resolve().parent / "_bundled" / "claude"
    return str(own) if own.is_file() else (shutil.which("claude") or "")


def add_to_options(engine, opts):
    """Put the wall of the running turn on built ClaudeAgentOptions. Returns `opts`."""
    import brain_wall
    cwd = str(getattr(engine, "cwd", None) or "")
    home = str(getattr(engine, "javis_vault", None) or cwd)
    work = [cwd] if cwd else []
    wall = brain_wall.current(home, work)
    if wall is None:
        return opts
    closed = ()
    if hasattr(opts, "cli_path"):
        real = str(getattr(opts, "cli_path", None) or "") or _sdk_program()
        held = brain_wall.program(real, cwd, home)
        if held != real:
            opts.cli_path, closed = held, wall.closed
    from claude_agent_sdk import HookMatcher
    hooks = dict(getattr(opts, "hooks", None) or {})
    hook = make_hook(wall.home, cwd, (*work, *wall.opened), closed)
    hooks["PreToolUse"] = [HookMatcher(matcher=None, hooks=[hook])] + list(hooks.get("PreToolUse") or [])
    opts.hooks = hooks
    return opts


def install() -> bool:
    """Wrap ClaudeSDK._options once. Idempotent. False when the installed SDK has no PreToolUse hooks."""
    import claude_sdk_engine as eng
    cls = eng.ClaudeSDK
    f = cls._options
    while f is not None:                     # whichever order the wrappers of _options went on
        if getattr(f, _MARK, False):
            return True
        f = getattr(f, "__wrapped__", None)
    if not cls.pre_tool_hooks_supported():
        return False
    original = cls._options

    def _options(self):
        opts = original(self)
        if opts is None or getattr(self, "trial_profile", None) is not None:
            return opts
        return add_to_options(self, opts)

    setattr(_options, _MARK, True)
    _options.__wrapped__ = original
    cls._options = _options
    return True
