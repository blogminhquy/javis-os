"""PreToolUse hook that keeps Claude Code's own file tools in their place on a run below Full access (2026-11-10).

A loop, reminder or Kanban job at the "auto" level runs Claude Code with a tool whitelist: Read, Write, Edit, Glob,
Grep, LS plus the hub. The whitelist checks tool NAMES. Write and Edit are Claude Code's own tools, they take any path
on the machine, and the hub's rule for files that run or configure code (`mcp_hub._ghi_vung_bao_ve`, 2026-11-05) only
covers the hub's `javis_write_file`. So text an auto job read (a web page, an email, a customer message) could make it
write `<brain>/Javis/loops/x.md` with `mode: full`, or `<brain>/plugins/x/plugin.py`, and climb to Full access or to
Python inside the server.

On a whitelisted run that is not at Full access this hook refuses a write that
  - lands outside the brain and outside the folder the run works in, or
  - lands on a path that runs or configures code there (`team_gate.protected_rel`).
Reads (2026-12-23): on the same runs Read, Glob, Grep and LS keep to the brains of this Javis, the folder the run works
in, Javis's own docs and skills, the temp folder and Claude Code's own saved tool results (`read_roots`), plus a file the
owner uploaded in a chat, as `javis_read_file` does. Which brain a job may read is not decided here. A run that was given
Bash has no read limit, nor has the read-only check of a job at Full access (`javis_reads_free`): what it checks may lie
anywhere.
The owner's chat and every Full-access run are untouched (no whitelist, or level `full`). A gated Team step keeps its own
hook. Like claude_secret_hook.py this wraps `ClaudeSDK._options` from outside: claude_sdk_engine.py is pinned byte for
byte to the source the native trial path was qualified with.
"""
from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

_MARK = "_javis_write_scope_hook"
_WRITE_TOOLS = frozenset({"Write", "Edit", "MultiEdit", "NotebookEdit"})
_READ_TOOLS = frozenset({"Read", "Glob", "Grep", "LS", "NotebookRead"})
_PATH_KEYS = ("file_path", "notebook_path", "path")
_WILD = re.compile(r"[*?\[{]")


def restricted(engine) -> bool:
    """Does this engine run a whitelisted background job below Full access?"""
    if not getattr(engine, "allowed_tools", None):
        return False
    if getattr(engine, "team_gate", None):
        return False
    mode = str(getattr(engine, "javis_mode", None) or "").strip().lower()
    if not mode:
        return True          # a whitelist with no level attached: the safe background lane, never Full access
    if mode == "gated":
        return False
    try:
        import mcp_catalog
        return mcp_catalog.effective_perm("full", mode) != "full"
    except Exception:  # noqa: BLE001
        return mode != "full"


def roots_of(engine) -> list:
    out = []
    for raw in (getattr(engine, "javis_vault", None), getattr(engine, "cwd", None)):
        if not raw:
            continue
        try:
            p = Path(str(raw)).expanduser().resolve()
        except (OSError, ValueError):
            continue
        if p not in out:
            out.append(p)
    return out


def refusal_for(tool_name: str, tool_input, roots: list, cwd=None) -> str:
    """Why this call is refused, or "" when it may run. Pure: no engine, no SDK."""
    if tool_name not in _WRITE_TOOLS:
        return ""
    inp = tool_input if isinstance(tool_input, dict) else {}
    raw = next((str(inp[k]) for k in _PATH_KEYS if inp.get(k)), "")
    if not raw:
        return ""            # nothing to judge: Claude Code itself rejects a write with no path
    try:
        p = Path(raw).expanduser()
        if not p.is_absolute():
            p = Path(str(cwd or (roots[0] if roots else os.getcwd()))) / p
        p = p.resolve()
    except (OSError, ValueError):
        return _text(raw, "không đọc được đường dẫn")
    import team_gate
    for root in roots:
        try:
            rel = p.relative_to(root)
        except ValueError:
            continue
        if team_gate.protected_rel(rel):
            return _text(raw, "đây là nơi chứa mã chạy hoặc việc chạy toàn quyền (plugins/, Javis/, .claude, .git, "
                              "cấu hình engine)")
        return ""
    return _text(raw, "nằm ngoài bộ não và thư mục làm việc của việc này")


def read_roots(engine, extra=()) -> list:
    """The folders a restricted run may read, resolved. `extra`: the folders the engine itself was given (add_dirs)."""
    app = Path(__file__).resolve().parent.parent
    raw = [str(p) for p in extra or () if p] + [app / "docs", app / "system", tempfile.gettempdir()]
    try:
        import gate_brain
        raw.append(gate_brain.brains_dir())
        raw += [b["path"] for b in gate_brain.registered()]      # a brain that is a link to a folder elsewhere
    except Exception:  # noqa: BLE001 - the run's own brain is in roots_of either way
        pass
    out = roots_of(engine)
    for r in raw:
        try:
            p = Path(str(r)).expanduser().resolve()
        except (OSError, ValueError, RuntimeError):
            continue
        if p not in out:
            out.append(p)
    return out


def _saved_tool_result(p: Path) -> bool:
    """Claude Code saves a long tool result to `<its config>/projects/<folder>/<session>/tool-results/` and tells the
    model to read it there."""
    parts = p.parts
    return "tool-results" in parts[:-1] and "projects" in parts[:parts.index("tool-results")]


def _owner_upload(p: Path) -> bool:
    """A file the owner sent into a chat (staging_area.py): the message or the job names it by its full path. Never the
    part of another account."""
    try:
        import mcp_hub
        import staging_area
        stage = mcp_hub._vung_nhan_file()
        return bool(stage) and not mcp_hub._hub_account() and staging_area.holds(stage, "", p)
    except Exception:  # noqa: BLE001
        return False


def read_refusal_for(tool_name: str, tool_input, roots: list, cwd=None) -> str:
    """Why this read is refused, or "" when it may run. A pattern is judged by the folder it starts from; one that climbs
    out after a wildcard is refused."""
    if tool_name not in _READ_TOOLS:
        return ""
    inp = tool_input if isinstance(tool_input, dict) else {}
    raw = next((str(inp[k]) for k in _PATH_KEYS if inp.get(k)), "")
    pattern = str(inp.get("pattern") or "") if tool_name == "Glob" else ""
    if not raw and not pattern:
        return ""            # the folder the run works in
    try:
        base = Path(str(cwd or (roots[0] if roots else os.getcwd())))
        p = base / Path(raw).expanduser() if raw else base
        if pattern:
            parts = Path(pattern).expanduser().parts
            wild = next((i for i, x in enumerate(parts) if _WILD.search(x)), len(parts))
            if ".." in parts[wild:]:
                return _read_text(pattern)
            p = p / Path(*parts[:wild]) if wild else p
        p = p.resolve()
    except (OSError, ValueError, RuntimeError):
        return _read_text(raw or pattern)
    if any(p == r or r in p.parents for r in roots) or _saved_tool_result(p) or _owner_upload(p):
        return ""
    return _read_text(raw or pattern)


def _read_text(path: str) -> str:
    return (f"Javis refused to read '{path}': it is outside the brains and the folder this run works in. This run is below "
            "Full access, so it reads only files there. This is a permission rule, not a disk error. If the file is "
            "really needed, tell the owner to copy it into the brain or to set this job to Full access.")


def _text(path: str, why: str) -> str:
    return (f"Javis CHẶN ghi vào '{path}': {why}. Việc này đang chạy dưới mức Toàn quyền nên chỉ ghi được file thường "
            "trong bộ não đang làm việc. Đây là rào bảo mật, không phải lỗi ổ đĩa hay sandbox. Ghi nội dung vào chỗ "
            "khác trong bộ não (ví dụ drafts/), hoặc đưa nội dung vào câu trả lời để chủ tự lưu.")


def make_hook(engine, add_dirs=()):
    roots = roots_of(engine)
    has_shell = "Bash" in (getattr(engine, "allowed_tools", None) or ())
    open_reads = has_shell or bool(getattr(engine, "javis_reads_free", False))
    reads = [] if open_reads else read_roots(engine, add_dirs)
    cwd = getattr(engine, "cwd", None)
    tag = str(getattr(engine, "tag", "") or "")

    async def write_scope_hook(input_data, tool_use_id, context):
        """PreToolUse. Fails closed for the file tools: an error inside the check refuses the call."""
        name = str((input_data or {}).get("tool_name") or "")
        reading = name in _READ_TOOLS
        if name not in _WRITE_TOOLS and (open_reads or not reading):
            return {}
        try:
            args = (input_data or {}).get("tool_input") or {}
            why = read_refusal_for(name, args, reads, cwd) if reading else refusal_for(name, args, roots, cwd)
        except Exception as e:  # noqa: BLE001
            why = f"Javis không kiểm được đường dẫn của lời gọi này ({type(e).__name__}), đã chặn."
        if not why:
            return {}
        try:
            if not reading:          # an ordinary file elsewhere is not an incident; secret files have their own hook
                import security_log
                security_log.record("agent_secret_blocked", detail=f"claude:{name} write scope; {tag[:40]}")
        except Exception:  # noqa: BLE001
            pass
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                       "permissionDecisionReason": why}}

    setattr(write_scope_hook, _MARK, True)
    return write_scope_hook


def add_to_options(engine, opts):
    """Add the hook to built ClaudeAgentOptions when `engine` is a restricted run. Returns `opts`."""
    if opts is None or not hasattr(opts, "hooks") or not restricted(engine):
        return opts
    from claude_agent_sdk import HookMatcher
    hooks = dict(getattr(opts, "hooks", None) or {})
    pre = list(hooks.get("PreToolUse") or [])
    if any(getattr(h, _MARK, False) for m in pre for h in (getattr(m, "hooks", None) or [])):
        return opts
    hooks["PreToolUse"] = [HookMatcher(matcher=None, hooks=[make_hook(engine, getattr(opts, "add_dirs", None) or ())])] + pre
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
        if getattr(self, "trial_profile", None) is not None:
            return opts
        return add_to_options(self, opts)

    setattr(_options, _MARK, True)
    _options.__wrapped__ = original
    cls._options = _options
    return True
