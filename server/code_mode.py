"""`javis_code`: run a short Python script that calls connection tools and returns only what it prints.

Why: Cloudflare's "Code Mode" showed that a model writing a little code against an API spends far fewer tokens than a
model calling tools one by one, because the intermediate results never pass through the conversation. Javis already
hides tool definitions behind the tool search and shapes large results into views with a ref (javis_query). What was
still missing is CHAINING: read orders, then look up each customer, then join with the ad spend, all in one step, with
only the final numbers coming back. This tool does that.

Hard rules, enforced here and not by the prompt:
  - Reads, plus one kind of write. A script can only reach connection tools through `call(tool, args)`, and every
    call must pass `tool_result_tools.is_plain_read` (the same strict test javis_query uses for reads Javis repeats by
    itself), or be a write through a custom API connection's `api_request` (`is_gateway_write`). Such a write is
    refused in a gated Team step, counted against a cap per run (`max_writes`) and per connection over 10 minutes
    (`writes_per_window`), and reported back by name. Every call then goes through the tool's normal guarded route:
    the connection's permission level (a write needs Full access), the loop's mode, rate limit and audit still apply.
  - Isolated. The script runs in a separate Python process with an empty environment (no keys), a temporary
    working directory, CPU, memory, file-size and process limits, and an audit hook that refuses files, sockets,
    subprocesses and any module outside a small allowlist. The parent never runs the script's code. A script can reach
    every name of that process, so nothing the hook decides with is a name it could change (2026-12-22): see `_audit`
    in CHILD. The call cap is counted again in the parent for the same reason.
  - Bounded. A cap on calls per run, on each call's result size, on wall-clock time, on runs at once, and on the
    answer's size (a long answer is stored whole and shown as a view with a reference).
  - Never worse than before. Switched off, busy or broken: one line telling the model to call the tools itself, and
    when writes were already sent, which ones, so nothing is repeated blindly.
"""
from __future__ import annotations

import asyncio
import collections
import dataclasses
import json
import os
import shutil
import sys
import tempfile
import time

import winproc

TOOL = "javis_code"
ANSWER_CHARS = 7000
OUTPUT_CHARS_MAX = 400_000          # what the child may print in total
CALL_RESULT_MAX = 3_000_000         # one tool result handed to the script
RPC_LINE_MAX = 8_000_000            # one protocol line from the child
CODE_CHARS_MAX = 20_000
MAX_CALLS_DEFAULT = 40
WALL_S_DEFAULT = 120
CPU_S_DEFAULT = 30
MEM_MB_DEFAULT = 1024
MAX_PARALLEL = 2
MAX_WRITES_DEFAULT = 10              # gateway writes per script run
WRITES_PER_WINDOW_DEFAULT = 30       # gateway writes from scripts per connection per WRITE_WINDOW_S
WRITE_WINDOW_S = 600
GATEWAY_TOOL = "api_request"

DESCRIPTION = (
    "Run a short Python script that READS from connected sources (and may write through a custom API connection) "
    "and returns only what it prints. Inside, "
    "`call(tool, args)` calls a connection tool by its exact name (from the tool search) and returns the "
    "parsed JSON (or text); a failed call raises ToolError. Use it to CHAIN reads: page through a period, look up "
    "details for each item, join two sources, then compute and print just the answer, so the raw data never enters "
    "this conversation. find_skills(query, limit=5) returns the skills that fit a job, each with its whole "
    "description (load one afterwards with javis_use_skill). For one call or SQL over one stored result, "
    "javis_query is simpler. Writes are refused, except POST/PUT/PATCH/DELETE through a custom API connection's "
    "api_request when that connection has Full access (at most 10 per run by default). "
    "json, math, re, datetime, statistics and collections are ready; also "
    "importable: itertools, functools, decimal, fractions, heapq, bisect, operator, string, textwrap, unicodedata. "
    "No files, no network, no subprocess. Limits: 40 calls, 120 s. print() only what the owner's answer needs.")

SCHEMA = {
    "type": "object",
    "properties": {
        "code": {"type": "string",
                 "description": "Python 3 source. Use call(tool, args) for data and print() for the result."},
    },
    "required": ["code"],
}

ALLOWED_MODULES = (
    "json", "math", "cmath", "statistics", "datetime", "time", "calendar", "zoneinfo", "re", "collections",
    "itertools", "functools", "decimal", "fractions", "heapq", "bisect", "operator", "string", "textwrap",
    "unicodedata", "random", "copy", "pprint", "dataclasses", "typing", "enum", "numbers", "base64", "hashlib",
    "urllib.parse",
)

# Audit events the child refuses, by prefix. Files, network, processes; then what could switch the hook off or run code
# it never sees: the garbage collector (finds the hook), crafted bytecode, tracing, a second interpreter.
BLOCKED_EVENTS = (
    "open", "os.", "socket.", "subprocess.", "shutil.", "ctypes.", "_posixsubprocess", "pty.", "fcntl.",
    "mmap.", "sqlite3.", "urllib.Request", "http.", "ftplib.", "smtplib.", "glob.", "webbrowser.",
    "tempfile.", "resource.", "signal.", "builtins.input", "cpython.", "sys.monitoring", "pdb",
    "winreg.", "_winapi.", "msvcrt.", "gc.", "code.__new__", "marshal.", "sys.settrace", "sys.setprofile",
    "_thread.",
)

# The child. Runs with `python -I -S -c`, reads one JSON line (code + limits) from stdin, then speaks JSON lines:
# {"op": "call", "tool", "args"} out, {"ok", "text"} back, and finally {"op": "done", "output", "error"}.
CHILD = r'''
import sys, os, json, io, traceback, linecache, builtins, _imp, _strptime
_boot = json.loads(sys.stdin.buffer.readline())
try:
    import resource         # absent on Windows: the audit hook below still applies there
    def _lim(kind, value):
        try:
            resource.setrlimit(kind, (value, value))
        except (ValueError, OSError):
            pass
    _lim(resource.RLIMIT_CPU, _boot["cpu_s"])
    _lim(resource.RLIMIT_AS, _boot["mem_mb"] * 1024 * 1024)
    _lim(resource.RLIMIT_FSIZE, 0)
    _lim(resource.RLIMIT_NPROC, 0)
    _lim(resource.RLIMIT_CORE, 0)
except ImportError:
    pass
_ALLOWED = tuple(_boot["modules"])
for _m in _ALLOWED:
    try:
        __import__(_m)
    except Exception:
        pass
try:
    import zoneinfo
    for _z in ("UTC", "Asia/Ho_Chi_Minh", "Asia/Bangkok", "Asia/Singapore"):
        zoneinfo.ZoneInfo(_z)       # cached now: reading tz files is refused once the audit hook is on
except Exception:
    pass
_rpc_in, _rpc_out = sys.stdin.buffer, sys.stdout.buffer
_out = io.StringIO()
_cap = _boot["output_max"]
# Loading a built-in or frozen module from here raises no audit event, and everything the script may import is loaded.
for _n in dir(_imp):
    if _n.startswith(("create_", "exec_", "get_frozen", "init_")):
        delattr(_imp, _n)
def _audit(event, args, _exit=os._exit):
    # Every decision below uses literals and the methods of `str`, never a global, a builtin or a closure: those are
    # objects the script can reach and change. The function itself is out of its reach (no name left, gc refused).
    if event == "import":
        # args[1] is set only when a compiled extension is loaded by path; the name says nothing about the file then.
        if args[1] is None and "".__class__.__add__(args[0], ".").startswith(@MODULES@):
            return
        raise ImportError("module '%s' is not available in javis_code" % (args[0],))
    if event == "cpython.PyInterpreterState_Clear":
        _exit(0)            # the interpreter is about to drop this hook: nothing may run after that
    if event.startswith(@BLOCKED@):
        raise PermissionError("javis_code is read-only and isolated: '%s' is not allowed" % (event,))
sys.addaudithook(_audit)
del _audit
_real_import = builtins.__import__
def _gated_import(name, globals=None, locals=None, fromlist=(), level=0):
    if name == "_strptime":
        return _strptime        # what datetime.strptime asks for by itself; loaded above
    if level or not any(name == m or name.startswith(m + ".") for m in _ALLOWED):
        raise ImportError("module '%s' is not available in javis_code" % name)
    return _real_import(name, globals, locals, fromlist, level)
class ToolError(Exception):
    pass
_calls = [0]
def call(tool, args=None, **kwargs):
    """Call a connection tool. Returns parsed JSON, or the text when it is not JSON."""
    if args is None:
        args = {}
    if not isinstance(args, dict):
        raise ToolError("args must be a dict")
    args = dict(args, **kwargs)
    _calls[0] += 1
    if _calls[0] > _boot["max_calls"]:
        raise ToolError("call limit reached (%d calls per run)" % _boot["max_calls"])
    _rpc_out.write((json.dumps({"op": "call", "tool": str(tool), "args": args}, default=str) + "\n").encode())
    _rpc_out.flush()
    line = _rpc_in.readline()
    if not line:
        raise ToolError("the host stopped answering")
    reply = json.loads(line)
    if not reply.get("ok"):
        raise ToolError(reply.get("text") or "call failed")
    text = reply.get("text") or ""
    try:
        return json.loads(text)
    except ValueError:
        return text
def find_skills(query, limit=5):
    """Skills that fit a job, best first: [{"slug", "name", "group", "description", "score", "coverage"}]."""
    return call("javis_find_skills", {"query": str(query), "limit": int(limit)})
def _print(*a, **k):
    k.pop("file", None)
    k.pop("flush", None)
    if _out.tell() < _cap:
        builtins.print(*a, file=_out, **k)
_safe = {k: getattr(builtins, k) for k in dir(builtins)
         if k not in ("open", "input", "breakpoint", "exit", "quit", "help", "compile", "exec", "eval",
                      "__import__", "__loader__", "__spec__")}
_safe["__import__"] = _gated_import
_safe["print"] = _print
_src = _boot["code"]
linecache.cache["<javis_code>"] = (len(_src), None, _src.splitlines(True), "<javis_code>")
_env = {"__builtins__": _safe, "__name__": "__javis_code__", "call": call, "find_skills": find_skills,
        "ToolError": ToolError}
for _m in ("json", "math", "re", "datetime", "statistics", "collections"):
    if _m in sys.modules:
        _env[_m] = sys.modules[_m]          # ready without an import: models often forget one
_err = ""
try:
    exec(builtins.compile(_src, "<javis_code>", "exec"), _env)
except BaseException as _e:
    _tb = traceback.format_exception(type(_e), _e, _e.__traceback__)
    _err = "".join(t for t in _tb if "<javis_code>" in t or not t.startswith("  File ")).strip()
    _err = _err.replace("Traceback (most recent call last):\n", "")
_text = _out.getvalue()
if len(_text) > _cap:
    _text = _text[:_cap] + "\n[output cut at the limit]"
_rpc_out.write((json.dumps({"op": "done", "output": _text, "error": _err[-4000:], "calls": _calls[0]}) + "\n").encode())
_rpc_out.flush()
os._exit(0)
'''.replace("@MODULES@", repr(tuple(m + "." for m in ALLOWED_MODULES))).replace("@BLOCKED@", repr(BLOCKED_EVENTS))

_active = 0


def enabled() -> bool:
    """`mcp.code_mode`: true (default) | false. JAVIS_CODE_MODE=0|1 wins."""
    v = (os.getenv("JAVIS_CODE_MODE") or "").strip().lower()
    if v in ("0", "false", "off", "no"):
        return False
    if v in ("1", "true", "on", "yes"):
        return True
    try:
        import config
        return (config.read_settings().get("mcp") or {}).get("code_mode", True) is not False
    except Exception:  # noqa: BLE001
        return True


def _env_int(name: str, default: int, low: int, high: int) -> int:
    try:
        return max(low, min(high, int(os.getenv(name, "") or default)))
    except (TypeError, ValueError):
        return default


def max_writes() -> int:
    """Gateway writes one run may make: JAVIS_CODE_MODE_MAX_WRITES, then `mcp.code_mode_max_writes`, default 10."""
    if (os.getenv("JAVIS_CODE_MODE_MAX_WRITES") or "").strip():
        return _env_int("JAVIS_CODE_MODE_MAX_WRITES", MAX_WRITES_DEFAULT, 0, 200)
    try:
        import config
        v = (config.read_settings().get("mcp") or {}).get("code_mode_max_writes")
        return MAX_WRITES_DEFAULT if v is None else max(0, min(200, int(v)))
    except Exception:  # noqa: BLE001
        return MAX_WRITES_DEFAULT


def writes_per_window() -> int:
    """Gateway writes scripts may make on one connection in WRITE_WINDOW_S: JAVIS_CODE_MODE_WRITES_PER_10MIN."""
    return _env_int("JAVIS_CODE_MODE_WRITES_PER_10MIN", WRITES_PER_WINDOW_DEFAULT, 0, 1000)


# Script write times per connection id. Module level on purpose: the cap spans runs, so a model cannot get around
# it by starting one script after another.
_window: dict = {}


@dataclasses.dataclass
class _RunState:
    """What one run's writes did, for the header and for an honest early stop."""
    done: list = dataclasses.field(default_factory=list)       # sent and answered
    failed: list = dataclasses.field(default_factory=list)     # refused or failed (an ERROR result)
    in_flight: str = ""                                         # sent, no answer yet
    writes: int = 0


def is_gateway_write(ent: dict, args: dict) -> bool:
    """A write through a custom API connection's api_request (anything the catalog does not class as a read)."""
    try:
        import mcp_catalog
        conn = ent.get("conn") or {}
        connector = mcp_catalog.get(conn.get("connector_id")) or {}
        return (mcp_catalog.is_api_gateway(connector) and ent.get("tool") == GATEWAY_TOOL
                and mcp_catalog.classify(connector, GATEWAY_TOOL, args) != "read")
    except Exception:  # noqa: BLE001 - cannot prove what it is: not a gateway write
        return False


def _write_label(args) -> str:
    method = str(args.get("method") or "").strip().upper() or "?"
    path = str(args.get("path") or "/").split("?", 1)[0].split("#", 1)[0].strip() or "/"
    return f"{method} {path[:80]}"


def _grouped(labels) -> str:
    return ", ".join(f"{label} x{n}" if n > 1 else label for label, n in collections.Counter(labels).items())


def _window_full(conn_id: str) -> bool:
    cap = writes_per_window()
    dq = _window.setdefault(conn_id, collections.deque())
    cutoff = time.time() - WRITE_WINDOW_S
    while dq and dq[0] <= cutoff:
        dq.popleft()
    return len(dq) >= cap


def _hub_allows(ent: dict, mode: str, args: dict) -> bool:
    """Whether the hub's permission check (the connection's level, the loop's mode) lets this write out. A write it
    refuses is never sent, so it must not use up the connection's 10-minute window: an `auto` loop's refused tries
    would otherwise block the owner's own script writes on that connection. The call still goes through the hub, which
    refuses it and writes the audit row. A refusal by the hub's rate limit is not foreseen here and still counts."""
    try:
        import mcp_catalog
        conn = ent.get("conn") or {}
        connector = mcp_catalog.get(conn.get("connector_id")) or {}
        return bool(mcp_catalog.allowed(connector, conn.get("perm"), mode, ent.get("tool"), args)[0])
    except Exception:  # noqa: BLE001 - cannot tell: count it, as before
        return True


def _write_refusal(ent: dict, mode: str, state: _RunState) -> str:
    """Why this gateway write may not run from a script, or ""."""
    try:
        import team_gate
        if mode == team_gate.HUB_MODE:
            return ("a gated Team step needs the owner's approval for each write; call it directly outside the "
                    "script so the approval can be asked")
    except Exception:  # noqa: BLE001
        pass
    cap = max_writes()
    if state.writes >= cap:
        return f"write limit reached ({cap} per run). Call it directly outside the script if it is really needed."
    if _window_full(str((ent.get("conn") or {}).get("id") or "")):
        return (f"write limit reached for this connection ({writes_per_window()} in 10 minutes). Wait, or call it "
                "directly outside the script.")
    return ""


def _child_env() -> dict:
    """No keys and no tokens: only what a Python process needs to start."""
    env = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "PYTHONIOENCODING": "utf-8"}
    if os.name == "nt" and os.environ.get("SYSTEMROOT"):
        env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
    return env


def _err(msg: str) -> str:
    return "ERROR: " + msg


def _fallback(why: str, state: "_RunState | None" = None) -> str:
    if state is None or state.writes == 0:
        return _err(f"{TOOL} did not run ({why}). Call the tools yourself; nothing was read or changed.")
    text = f"{TOOL} stopped early ({why}). Writes already sent: {_grouped(state.done) or 'none'}."
    if state.failed:
        text += f" Refused or failed: {_grouped(state.failed)}."
    if state.in_flight:
        text += f" Result unknown, check on the service before retrying: {state.in_flight}."
    return _err(text + " Do not repeat these writes blindly.")


def _bound_answer(text: str, scope: str) -> str:
    """A long answer is kept whole in the result store and shown as a view with a reference."""
    if len(text) <= ANSWER_CHARS:
        return text
    try:
        import tool_result_shaper
        import tool_result_store
        ref = tool_result_store.put(text, scope=scope, tool=TOOL, kind="text")
        if ref:
            return tool_result_shaper.build_text_preview(text, ref, ANSWER_CHARS)
    except Exception:  # noqa: BLE001
        pass
    return text[:ANSWER_CHARS] + "\n[answer cut here: it was longer than the limit]"


SKILL_SEARCH = "javis_find_skills"   # find_skills() in the script: a read of the brain's skill index, no route


async def _dispatch(route: dict, name: str, args, scope: str = "", *, mode: str = "",
                    state: "_RunState | None" = None) -> tuple:
    """One `call()` from the script: (ok, text). Declared reads and capped gateway writes, through the tool's
    guarded route."""
    import mcp_client
    import tool_result_shaper
    import tool_result_tools
    name = str(name or "").strip()
    args = args if isinstance(args, dict) else {}
    if name == SKILL_SEARCH:
        # Reads the skill index of this brain (skill_finder): descriptions only, never a skill body.
        if not scope:
            return False, "find_skills is not available here (no brain)."
        import skill_finder
        try:
            limit = max(1, min(10, int(args.get("limit") or 5)))
        except (TypeError, ValueError):
            limit = 5
        hits = await asyncio.to_thread(skill_finder.search, scope, str(args.get("query") or ""), limit)
        return True, json.dumps(hits, ensure_ascii=False)
    ent = route.get(name)
    if not ent or name == TOOL:
        return False, f"no tool named '{name}'. Use the exact name from the tool search."
    label = ""
    if not tool_result_tools.is_plain_read(ent, args):
        if not is_gateway_write(ent, args):
            return False, (f"'{name}' is not a read {TOOL} may call: only connection tools that are clearly reads, "
                           "and writes through a custom API connection's api_request. Call it directly outside the "
                           "script if it is really needed.")
        if state is None:
            # The per-run cap lives in a run's state: a call without one would get a fresh budget every time.
            return False, f"writes run only inside a {TOOL} script, which counts them."
        why = _write_refusal(ent, mode, state)
        if why:
            return False, why
        # Counted BEFORE the call: a write that never answers (timeout, crash) still happened as far as the cap
        # and the report are concerned.
        label = _write_label(args)
        state.in_flight = label
        state.writes += 1
        if _hub_allows(ent, mode, args):
            _window.setdefault(str((ent.get("conn") or {}).get("id") or ""), collections.deque()).append(time.time())
    with tool_result_shaper.raw_results():
        text = str(await mcp_client.call_route({name: ent}, name, args))
    if label:
        (state.failed if text.lstrip().startswith("ERROR:") else state.done).append(label)
        state.in_flight = ""
    if text.lstrip().startswith("ERROR:"):
        return False, text.strip()[:2000]
    if len(text) > CALL_RESULT_MAX:
        return False, (f"'{name}' returned {len(text)} characters, more than a script may take in one call "
                       f"({CALL_RESULT_MAX}). Ask for a shorter period, fewer fields or one page at a time.")
    return True, text


async def run(route: dict, code: str, scope: str = "", mode: str = "") -> str:
    """One script run, start to finish. Always returns text for the calling model, never raises."""
    global _active
    code = str(code or "")
    if not code.strip():
        return _err("`code` is empty. Write Python that uses call(tool, args) and print().")
    if len(code) > CODE_CHARS_MAX:
        return _err(f"`code` is longer than {CODE_CHARS_MAX} characters; keep the script short.")
    if not enabled():
        return _fallback("it is switched off on this install")
    if _active >= MAX_PARALLEL:
        return _fallback(f"{_active} scripts are already running")
    max_calls = _env_int("JAVIS_CODE_MODE_MAX_CALLS", MAX_CALLS_DEFAULT, 1, 500)
    wall = _env_int("JAVIS_CODE_MODE_MAX_WALL_S", WALL_S_DEFAULT, 5, 1800)
    boot = {"code": code, "max_calls": max_calls, "modules": list(ALLOWED_MODULES), "output_max": OUTPUT_CHARS_MAX,
            "cpu_s": _env_int("JAVIS_CODE_MODE_CPU_S", CPU_S_DEFAULT, 1, 600),
            "mem_mb": _env_int("JAVIS_CODE_MODE_MEM_MB", MEM_MB_DEFAULT, 128, 8192)}
    workdir = await asyncio.to_thread(tempfile.mkdtemp, prefix="javis-code-")
    started = time.time()
    state = _RunState()
    used: dict = {}
    done = None
    proc = None
    _active += 1
    try:
        proc = await asyncio.create_subprocess_exec(
            sys.executable, "-I", "-S", "-c", CHILD,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            cwd=workdir, env=_child_env(),
            limit=RPC_LINE_MAX, **winproc.kwargs_no_window())

        async def _talk():
            nonlocal done
            proc.stdin.write((json.dumps(boot) + "\n").encode())
            await proc.stdin.drain()
            while True:
                line = await proc.stdout.readline()
                if not line:
                    return
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if msg.get("op") == "done":
                    done = msg
                    return
                if msg.get("op") == "call":
                    name = str(msg.get("tool") or "")
                    if sum(used.values()) >= max_calls:     # the child counts too; this is the count that holds
                        ok, text = False, f"call limit reached ({max_calls} calls per run)"
                    else:
                        ok, text = await _dispatch(route, name, msg.get("args"), scope, mode=mode, state=state)
                        used[name] = used.get(name, 0) + 1
                    proc.stdin.write((json.dumps({"ok": ok, "text": text}) + "\n").encode())
                    await proc.stdin.drain()

        try:
            await asyncio.wait_for(_talk(), timeout=wall)
        except asyncio.TimeoutError:
            return _fallback(f"the script was still running after {wall} seconds", state)
    except Exception as e:  # noqa: BLE001 - whatever broke, the model can still call the tools itself
        return _fallback(f"{type(e).__name__}: {str(e)[:200]}", state)
    finally:
        _active -= 1
        if proc is not None and proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            try:
                await asyncio.wait_for(proc.wait(), timeout=5)
            except Exception:  # noqa: BLE001
                pass
        await asyncio.to_thread(shutil.rmtree, workdir, ignore_errors=True)
    if done is None:
        tail = ""
        try:
            tail = (await asyncio.wait_for(proc.stderr.read(), timeout=2)).decode(errors="replace")[-600:]
        except Exception:  # noqa: BLE001
            pass
        why = "the script process ended without an answer"
        if tail.strip():
            why += ": " + tail.strip()
        elif proc.returncode is not None and proc.returncode < 0:
            why += " (stopped by a CPU or memory limit)"
        return _fallback(why, state)
    calls = ", ".join(f"{n} x{c}" if c > 1 else n for n, c in used.items()) or "none"
    head = f"{TOOL} ran in {time.time() - started:.1f}s, calls: {calls}."
    if state.done:
        head += f" writes: {_grouped(state.done)}."
    if state.failed:
        head += f" writes refused or failed: {_grouped(state.failed)}."
    output = str(done.get("output") or "")[:OUTPUT_CHARS_MAX + 100]
    error = str(done.get("error") or "").strip()
    if error:
        body = "ERROR in the script:\n" + error
        if output.strip():
            body += "\n\nPrinted before the error:\n" + output
        return head + "\n\n" + await asyncio.to_thread(_bound_answer, body, scope)
    if not output.strip():
        return head + "\n\nThe script printed nothing. print() the values the answer needs."
    return head + "\n\n" + await asyncio.to_thread(_bound_answer, output, scope)


def build(route_ref: dict, scope: str, mode: str = "") -> tuple:
    """(tool spec, route entry) for one tool list. `route_ref` is filled by the hub once every route is final.
    `mode` is the hub's mode for this list (a gated Team step refuses script writes)."""

    async def _call(args):
        args = args if isinstance(args, dict) else {}
        return await run(route_ref, args.get("code"), str(scope or ""), str(mode or ""))

    spec = {"fn": TOOL, "server": "javis", "name": TOOL, "namespace": "javis", "description": DESCRIPTION,
            "schema": SCHEMA}
    # Not a core tool: it lives behind the tool search, and the search tool's description names it in one line
    # (mcp_hub.CODE_MODE_HINT).
    entry = {"call": _call, "source_type": "builtin", "source_id": "javis",
             "effect": "read", "required_mode": "readonly", "health": "healthy"}
    return spec, entry
