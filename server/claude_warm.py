"""Claude Code chat turns on a `claude` process kept warm between turns (0.382.0).

Spec: docs/dev/2026-10-toc-do-luot-chat-spec.md. `ClaudeSDK.query` opens a new ClaudeSDKClient for every turn and
closes it at the end, so each turn pays the CLI start-up and reconnects every MCP server before the model starts. This
module runs the same turn on a client kept in warm_pool, so the next turn of the conversation only sends its message.

Why a separate module: claude_sdk_engine.py is pinned by the native qualification evidence (its source hash is checked
in tests/python/test_plan_limits.py), so it is not edited. The loop below follows `ClaudeSDK.query` and reuses its
helpers by module attribute (`eng.map_message`, so the plan_limits wrapper still sees rate-limit events).

What stays exactly as before: the options (built by the engine's own `_options`), the watchdogs, the events yielded.
What differs for a warm client:
- the hub turn header is the slot's lane key (turn_lane.Lane), pointed at the running turn each time;
- the client connects inside the lane's context, so hooks and in-process plugin tools (they run in tasks the SDK
  creates at connect time) see the turn that is running, not the first one;
- the steer hook and the stderr callback go through the handle to the engine of the running turn.
The system prompt is not part of the fingerprint: Claude Code keeps the system prompt of the first turn of a session
when it resumes (measured in 0.345.0), so a warm process does not change what the model sees.

`query(cli, prompt, key)` falls back to `cli.query(prompt)` whenever the turn is not eligible.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import sys
import time
from typing import AsyncIterator, Optional

import plain_prompt
import turn_lane
import warm_pool


class ClaudeHandle(warm_pool.Handle):
    kind = "claude"

    def __init__(self, client, lane):
        self.client = client
        self.lane = lane
        self.cli = None          # the engine of the turn now running (hook and stderr target)
        self.parts = None        # fingerprint parts it was last released with (to log what changed on a miss)
        self.new_thread = None   # (parts, recipe) of the same process on a NEW thread, see prepare_new_thread
        self.dead = False

    def alive(self) -> bool:
        if self.dead:
            return False
        try:
            proc = self.client._transport._process
            if proc is None or proc.returncode is not None:
                return False
            q = self.client._query
            task = getattr(q, "_read_task", None)
            return not getattr(q, "_closed", False) and not (task is not None and task.done())
        except Exception:  # noqa: BLE001 - an SDK without those fields: trust our own flag
            return True

    def quiet(self) -> bool:
        """Nothing left over from the last turn. The client has ONE message stream: whatever the CLI wrote after the
        last result (a background task's news, a turn it started by itself) would be read as this turn's. Only the
        end-of-turn system notes are drained; anything else means the process is not in a known state."""
        try:
            import anyio
            stream = self.client._query._message_receive
        except Exception:  # noqa: BLE001
            return True
        while True:
            try:
                m = stream.receive_nowait()
            except anyio.WouldBlock:
                return True
            except Exception:  # noqa: BLE001 - closed or broken: not reusable
                return False
            sub = str((m or {}).get("subtype") or "") if isinstance(m, dict) else ""
            if not (isinstance(m, dict) and m.get("type") == "system" and not sub.startswith("task_")):
                return False

    async def close(self) -> None:
        self.dead = True
        try:
            await self.client.disconnect()
        except Exception:  # noqa: BLE001
            pass
        if self.lane is not None:
            self.lane.close()

    async def steer_hook(self, input_data, tool_use_id, context):
        cli = self.cli
        if cli is None:
            return {}
        return await cli._steer_hook(input_data, tool_use_id, context)

    def on_stderr(self, line):
        cli = self.cli
        if cli is not None:
            cli._on_stderr(line)


def ineligible_reason(cli) -> str:
    """Why this engine never uses a warm process, "" when it may. Only the owner's dashboard chat engine does: SDK
    engine, no allowlist (background lanes), no trial profile."""
    if warm_pool.budget_mb() <= 0:
        return "pool_off"
    if type(cli).__name__ != "ClaudeSDK":
        return "engine_not_sdk"
    if getattr(cli, "trial_profile", None) is not None:
        return "trial_profile"
    if cli.allowed_tools or getattr(cli, "team_gate", None) or cli.max_wall_s:
        return "gated_engine"
    return "" if str(cli.tag or "").startswith("chat:") else "not_owner_chat"


def eligible(cli) -> bool:
    return not ineligible_reason(cli)


def _stat(p) -> str:
    try:
        st = os.stat(p)
        return f"{st.st_size}:{st.st_mtime_ns}"
    except OSError:
        return "-"


def _skills_stat(root: str) -> str:
    """Every SKILL.md under the mirrored skills folder: an edited skill changes its file, not the folder."""
    out = [_stat(root)]
    try:
        for e in sorted(os.scandir(root), key=lambda e: e.name):
            if e.is_dir():
                out.append(e.name + "=" + _stat(os.path.join(e.path, "SKILL.md")))
    except OSError:
        pass
    return hashlib.sha256("|".join(out).encode("utf-8")).hexdigest()


def fingerprint(cli, opts) -> str:
    """What decides whether a warm process still fits this turn. The resumed session is part of it."""
    return _hash_parts(fingerprint_parts(cli, opts))


def _hash_parts(parts: dict) -> str:
    return hashlib.sha256(json.dumps(parts, default=str, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def changed_parts(old: dict, new: dict) -> list:
    """Names of the fingerprint parts that differ, for the one log line a missed warm process leaves."""
    return sorted(k for k in set(old) | set(new) if old.get(k) != new.get(k))


def _prompt_mark(text) -> str:
    return hashlib.sha256(str(text or "").encode("utf-8")).hexdigest()


def new_thread_parts(parts: dict) -> dict:
    """The parts of the same process when it is opened ahead on a NEW thread: nothing to resume. The system prompt
    text is left out, as it is for a resumed process: a warm process always runs on the prompt it started with."""
    return {**parts, "resume": "", "new_thread_prompt": ""}


def fingerprint_parts(cli, opts, own_prompt: bool = False) -> dict:
    """`own_prompt`: this turn starts a thread and its per-turn context rides in the SYSTEM prompt (a prompt that is
    not plain text cannot carry it, see main._with_turn_context). A process opened ahead does not have that context,
    so the prompt text counts for this one turn and such a process never matches."""
    parts = _base_parts(cli, opts)
    if own_prompt and not parts["resume"]:
        raw = getattr(opts, "system_prompt", None)
        parts["new_thread_prompt"] = _prompt_mark(str(getattr(cli, "system_prompt", "") or "")
                                                  + "\x00" + (raw if isinstance(raw, str) else ""))
    return parts


def _base_parts(cli, opts) -> dict:
    import turn_context
    servers = {}
    raw = getattr(opts, "mcp_servers", None)
    if isinstance(raw, dict):
        for name, conf in raw.items():
            if isinstance(conf, dict) and conf.get("type") == "sdk":
                servers[name] = "sdk"
            elif isinstance(conf, dict):
                c = dict(conf)
                if isinstance(c.get("headers"), dict):
                    c["headers"] = {k: v for k, v in c["headers"].items() if k != turn_context.HEADER}
                servers[name] = c
    else:
        servers = str(raw)
    try:
        import plugins_host
        plugins = repr(plugins_host._signature(cli.javis_vault, scope_vault=False))
    except Exception:  # noqa: BLE001
        plugins = ""
    env = getattr(opts, "env", None) or {}
    auth = sorted((k, v) for k, v in env.items() if k.startswith(("ANTHROPIC_", "CLAUDE_")))
    cli_path = getattr(opts, "cli_path", None) or ""
    sp = getattr(opts, "system_prompt", None)
    cwd = str(getattr(opts, "cwd", "") or "")
    conf_dir = env.get("CLAUDE_CONFIG_DIR") or os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
    return {
        "cli": [str(cli_path), _stat(cli_path) if cli_path else ""], "cwd": cwd, "model": getattr(opts, "model", None),
        "effort": getattr(opts, "effort", None), "settings": str(getattr(opts, "settings", None)),
        "permission_mode": getattr(opts, "permission_mode", None),
        "setting_sources": list(getattr(opts, "setting_sources", None) or []),
        "disallowed_tools": list(getattr(opts, "disallowed_tools", None) or []),
        "stream_flags": [bool(getattr(opts, "include_partial_messages", False)),
                         bool(getattr(opts, "include_hook_events", False))],
        "system_prompt_type": sp.get("type") if isinstance(sp, dict) else ("raw" if sp else ""),
        "mcp_servers": servers, "plugins": plugins, "auth_env": hashlib.sha256(json.dumps(auth).encode()).hexdigest(),
        "mode": cli.javis_mode, "vault": str(cli.javis_vault or ""), "hooks": bool(getattr(opts, "hooks", None)),
        "resume": str(getattr(opts, "resume", None) or ""),
        "new_thread_prompt": "",       # filled only by fingerprint_parts(own_prompt=True)
        # Claude Code reads these at start-up only: a new skill or a CLAUDE.md edit needs a new process.
        "claude_md": _stat(os.path.join(cwd, "CLAUDE.md")),
        "skills": _skills_stat(os.path.join(cwd, ".claude", "skills")),
        "mcp_json": _stat(os.path.join(cwd, ".mcp.json")),
        "project_settings": [_stat(os.path.join(cwd, ".claude", "settings.json")),
                             _stat(os.path.join(cwd, ".claude", "settings.local.json"))],
        "user_settings": _stat(os.path.join(conf_dir, "settings.json")),
        # NOT the credentials file: Claude Code rewrites it on every run, so its stat changes every turn and no warm
        # process would ever be reused (0.387.0). A sign-in or sign-out through Javis drops the Claude slots instead
        # (warm_pool.drop_kind in main's /claude/login* and /claude/logout).
        "strict_mcp": bool(getattr(opts, "strict_mcp_config", False)),
        # Set when the process starts: a turn that is text only (plain_prompt.py) and one the owner typed never share one.
        "verbatim_prompts": bool(getattr(opts, "verbatim_prompts", False)),
        # #2252: CLI flags are read at start-up only, so turning Claude in Chrome on (`--chrome`) needs a new process.
        # The prompt file's path changes every turn and is left out, like the prompt text.
        "cli_flags": {k: v for k, v in (getattr(opts, "extra_args", None) or {}).items()
                      if k != "append-system-prompt-file"},
    }


def _warm_options(cli, opts, handle: ClaudeHandle):
    """The engine's own options, rerouted to the slot: lane key in the hub header, hooks and stderr via the handle."""
    import turn_context
    servers = getattr(opts, "mcp_servers", None)
    if isinstance(servers, dict) and isinstance(servers.get("javis"), dict):
        hub = dict(servers["javis"])
        if isinstance(hub.get("headers"), dict):
            hub["headers"] = {**hub["headers"], turn_context.HEADER: handle.lane.key}
            opts.mcp_servers = {**servers, "javis": hub}
    if getattr(opts, "hooks", None):
        from claude_agent_sdk import HookMatcher
        # The guards that judge a call before it runs stay on: Javis's secret files (claude_secret_hook.py) and the wall
        # between brains (claude_brain_wall.py). They hold nothing of one turn. Until 2026-12-23 they were dropped here.
        hooks = {"PreToolUse": opts.hooks["PreToolUse"]} if opts.hooks.get("PreToolUse") else {}
        for event in opts.hooks:
            if event in ("PostToolUse", "PostToolUseFailure"):
                hooks[event] = [HookMatcher(matcher=None, hooks=[handle.steer_hook])]
        opts.hooks = hooks or None
    if getattr(opts, "stderr", None) is not None:
        opts.stderr = handle.on_stderr
    return opts


async def _open(opts, handle: ClaudeHandle):
    from claude_agent_sdk import ClaudeSDKClient
    client = ClaudeSDKClient(options=opts)
    handle.client = client
    # The SDK makes its reader task (and every hook and in-process tool task after it) at connect time, copying the
    # context of whoever connects. Connecting inside the lane's context makes them follow the lane.
    # ctx.run around create_task works on every Python (create_task(context=) needs 3.11).
    await handle.lane.context().run(asyncio.get_running_loop().create_task, client.connect())
    try:   # the kept CLI runs below the web server's CPU priority (cpu_yield.py, 2026-12-21)
        import cpu_yield
        cpu_yield.lower_client(client)
    except Exception:  # noqa: BLE001 - never worth a failed turn
        pass
    return handle


def _recipe(cli, opts, sysprompt_text: Optional[str], parts: Optional[dict] = None):
    """Reopen the same process later (prewarm) on the session it ended with. The prompt file of the turn is gone by
    then, so it is written again for the start-up and removed after. `parts` are the fingerprint parts it is opened
    for, kept on the handle so a later miss can name what changed."""
    import copy

    async def _again() -> ClaudeHandle:
        import turn_context
        o = copy.copy(opts)
        tmp = None
        extra = dict(getattr(o, "extra_args", None) or {})
        if "append-system-prompt-file" in extra and sysprompt_text is not None:
            tmp = cli._write_sysprompt_file(sysprompt_text)
            extra["append-system-prompt-file"] = tmp
            o.extra_args = extra
        handle = ClaudeHandle(None, turn_lane.Lane())
        handle.cli = cli
        handle.parts = parts
        o = _warm_options(cli, o, handle)
        try:
            return await _open(o, handle)
        except BaseException:
            await handle.close()
            raise
        finally:
            if tmp:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
            handle.cli = None
    return _again


class _WarmStartFailed(Exception):
    """The warm process refused the message before the turn started: rerun the turn cold."""


def mark_background(cli, mark) -> None:
    """Start this engine's `claude` with tien_trinh_nen's environment mark, and note the mark for this turn's tag, so
    a command it leaves running (`nohup ffmpeg ... &`, a background task still running when the turn ends) is adopted
    and reported back to the chat when it finishes. Wraps the instance's `_options` (claude_sdk_engine.py is pinned).
    Idempotent: a Telegram engine is kept across turns."""
    try:
        import tien_trinh_nen
        env = tien_trinh_nen.env_mark(mark)
        if not env:
            return
        tien_trinh_nen.note_mark(getattr(cli, "tag", ""), mark)
        if getattr(cli, "_javis_bg_env", None) == env:
            return
        base = getattr(cli, "_javis_bg_base", None) or cli._options

        def _options():
            opts = base()
            try:
                opts.env = {**(getattr(opts, "env", None) or {}), **cli._javis_bg_env}
            except Exception:  # noqa: BLE001 - an options object without env: nothing to mark
                pass
            return opts
        cli._javis_bg_base = base
        cli._javis_bg_env = env
        cli._options = _options
    except Exception as e:  # noqa: BLE001 - the mark is a bonus, never a reason to fail a turn
        print(f"[claude warm] background mark: {type(e).__name__}: {e}", file=sys.stderr)


# A turn that ends while Claude Code still runs background tasks (the wait hit its cap, or the follow-up started more):
# closing the process would kill those tasks, so the render the owner is waiting for dies with the turn. The process
# is kept, out of the pool, until its tasks finish (tien_trinh_nen adopts them and reports back), then closed.
LINGER_MAX_S = 6 * 3600
_LINGERING: set = set()


def _linger(handle: "ClaudeHandle", completion, cap: float = LINGER_MAX_S) -> None:
    async def _run():
        loop = asyncio.get_running_loop()
        deadline = loop.time() + cap
        try:
            agen = handle.client.receive_messages().__aiter__()
            while completion.tasks:
                left = deadline - loop.time()
                if left <= 0:
                    print("[claude warm] background tasks still running at the linger cap, closing", file=sys.stderr)
                    break
                try:
                    msg = await asyncio.wait_for(agen.__anext__(), timeout=left)
                except (StopAsyncIteration, asyncio.TimeoutError):
                    break
                completion.observe(msg, 0, loop.time())
        except Exception as e:  # noqa: BLE001
            print(f"[claude warm] linger: {type(e).__name__}: {e}", file=sys.stderr)
        finally:
            await handle.close()
    try:
        t = asyncio.get_running_loop().create_task(_run())
    except RuntimeError:
        return
    _LINGERING.add(t)
    t.add_done_callback(_LINGERING.discard)


# A lost thread reported as an EXCEPTION instead of a ResultMessage (owner's report, 07/11/2026). Claude Code 2.1.31x
# prints "No conversation found with session ID" and exits 1 at once, so the SDK raises (ProcessError "exit code 1 ...
# Check stderr output for details" on 0.2.116, ResultError on 0.2.17x) before any ResultMessage reaches
# claude_sdk_engine.map_message, and the chat showed that raw error instead of priming a new thread. Seen every time a
# chat moved to another Claude account: the thread lives in the first account's config folder. Measured on 2.1.319.
# Recognised here and not in claude_sdk_engine.py, which must stay byte for byte the qualified source.
_LOST_THREAD = "no conversation found with session id"


def resume_lost(text: str, stderr_lines=()) -> bool:
    try:
        return _LOST_THREAD in (str(text or "") + " " + " ".join(str(x) for x in (stderr_lines or ()))).lower()
    except Exception:  # noqa: BLE001
        return False


def resume_lost_event() -> dict:
    """The event map_message gives a lost thread, so callers prime a new thread from the saved history."""
    import localefmt
    return {"type": "error", "resume_failed": True,
            "content": localefmt.chu(
                "Phiên Claude cũ không còn trên máy (mạch hội thoại phía Claude Code đã mất). Javis mở mạch mới và "
                "mồi lại từ lịch sử đã lưu.",
                "The old Claude session is no longer on this machine (Claude Code lost the conversation thread). "
                "Javis opens a new thread and primes it from the saved history.")}


async def cold_query(cli, prompt) -> AsyncIterator[dict]:
    """`cli.query`, with a lost thread reported by an exit code turned into the `resume_failed` event, and a full
    thread after a tool ran not marked for a rerun (#2272, claude_thread_full.after_tools)."""
    import claude_thread_full
    had = bool(getattr(cli, "session_id", None))
    ran_tool = False
    async for ev in cli.query(prompt):
        if ev.get("type") == "tool_call":
            ran_tool = True
        if (had and ev.get("type") == "error" and not ev.get("resume_failed")
                and resume_lost(ev.get("content"), getattr(cli, "_stderr_tail", ()))):
            cli.session_id = None
            ev = resume_lost_event()
        yield claude_thread_full.after_tools(ev, ran_tool)


async def query(cli, prompt, key: str) -> AsyncIterator[dict]:
    """One chat turn, on the conversation's warm `claude` when it has one that fits, else cold, keeping the process
    afterwards when the pool has room. Same events as `ClaudeSDK.query`."""
    import tien_trinh_nen
    mark_background(cli, tien_trinh_nen.mark_for(getattr(cli, "tag", "")) or key)
    never = "no_key" if not key else ineligible_reason(cli) or ("" if cli.is_available() else "engine_unavailable")
    if never:
        yield {"type": "warm", "warm": False, "cold": never}
        async for ev in cold_query(cli, prompt):
            yield ev
        return

    async def _run(text):
        try:
            async for ev in _query(cli, text, key, allow_warm=True):
                yield ev
        except _WarmStartFailed as e:
            print(f"[claude warm] the warm process failed before the turn started ({e}), running it cold",
                  file=sys.stderr)
            async for ev in _query(cli, text, key, allow_warm=False):
                yield ev
    import claude_window     # a thread that fills up goes on in the same session with a wider window
    async for ev in claude_window.carry_on(cli, prompt, _run):
        yield ev


def _warm_event(warm: bool, why: dict, opened_ahead: bool = False) -> dict:
    """What the caller learns once the message is sent: served warm, or cold and why. `opened_ahead` marks a new
    thread served by the process prepare_new_thread opened for it."""
    ev = {"type": "warm", "warm": bool(warm)}
    if warm and opened_ahead:
        ev["opened_ahead"] = True
    if not warm:
        ev["cold"] = why.get("cold") or "unknown"
        if why.get("cold_parts") and ev["cold"] in ("config_changed", "new_thread"):
            ev["cold_parts"] = list(why["cold_parts"])[:12]
    return ev


def _new_thread_plan(cli, opts, parts_now: dict, sysprompt_text):
    """(parts, recipe) to reopen this very configuration on a NEW thread. Nothing is opened here."""
    import copy
    fresh = copy.copy(opts)
    fresh.resume = None
    parts = new_thread_parts(parts_now)
    return parts, _recipe(cli, fresh, sysprompt_text, parts)


async def prepare_new_thread(key: str) -> bool:
    """The next turn of this conversation will start a new thread (main decides, compaction.next_turn_rotates): swap
    its idle process, which resumes the old thread and so cannot serve that turn, for one opened ahead on a new
    thread. Same slot, the old process is closed first, so no extra RAM. True when the swap was scheduled.

    Measured 2026-11-23 on two weeks of real turns: 38% of Claude turns ran cold for this one reason.

    The new process starts on the system prompt of the turn that just ended, not of the turn it will serve. That is
    the rule every warm turn already lives by (the fingerprint leaves the prompt text out), and requiring the same
    text would defeat this: on the same two weeks the prompt differed from the previous turn's on 70% of rotated
    turns. JAVIS_WARM_NEW_THREAD=0 switches the head start off."""
    if os.environ.get("JAVIS_WARM_NEW_THREAD", "1").strip().lower() in ("0", "false", "off", "no"):
        return False
    try:
        slot = warm_pool.POOL.peek(key)
        plan = getattr(slot.handle, "new_thread", None) if slot is not None and not slot.busy else None
        if not plan or slot.kind != "claude":
            return False
        parts, recipe = plan
        return warm_pool.POOL.swap_recipe(key, "claude", _hash_parts(parts), recipe)
    except Exception as e:  # noqa: BLE001 - a missed head start only costs the seconds it would have saved
        print(f"[claude warm] prepare new thread: {type(e).__name__}: {e}", file=sys.stderr)
        return False


def _options_and_fingerprint(cli, own_prompt: bool = False):
    opts = cli._options()
    parts = fingerprint_parts(cli, opts, own_prompt)
    return opts, _hash_parts(parts), parts


async def _query(cli, prompt, key: str, allow_warm: bool) -> AsyncIterator[dict]:
    import claude_bg_wait
    import claude_sdk_engine as eng
    import claude_thread_full
    import localefmt
    import turn_context
    from claude_agent_sdk import ResultMessage

    if plain_prompt.reads_only_text(cli):       # this lane does not go through ClaudeSDK.query, where the wrapper sits
        prompt = await plain_prompt.readable(prompt)
    IDLE = eng.tran_watchdog("JAVIS_CLAUDE_IDLE_TIMEOUT", "0")
    TOOL_IDLE = eng.tran_watchdog("JAVIS_CLAUDE_TOOL_TIMEOUT", "0")
    FIRST_IDLE = eng.tran_watchdog("JAVIS_CLAUDE_FIRST_TIMEOUT", "0")
    RESULT_IDLE = eng.tran_watchdog("JAVIS_CLAUDE_RESULT_TIMEOUT", "30")
    cli._sweep_stale_tmp()
    tran_init = eng.ap_tran_khoi_dong()
    cli._stderr_tail.clear()
    loop = asyncio.get_running_loop()
    # Off the loop: _options loads plugins and writes the prompt file, the fingerprint stats a few files.
    own_prompt = not cli.session_id and not isinstance(prompt, str)
    opts, fp, parts = await asyncio.to_thread(_options_and_fingerprint, cli, own_prompt)
    why = {} if allow_warm else {"cold": "warm_start_failed"}
    if allow_warm:
        held = warm_pool.POOL.peek(key)
        if held is not None and held.fingerprint != fp and getattr(held.handle, "parts", None):
            why["cold_parts"] = changed_parts(held.handle.parts, parts)
            if cli.session_id:
                print(f"[claude warm] {key[:12]}: config changed ({', '.join(why['cold_parts'])}),"
                      f" opening a new process", file=sys.stderr)
    # A turn without a session (a new or a rotated thread) only finds a process when prepare_new_thread opened one
    # ahead for exactly this configuration; otherwise it runs cold as it always did.
    slot = warm_pool.POOL.take(key, "claude", fp, why) if allow_warm else None
    if slot is not None and not slot.handle.quiet():
        warm_pool.POOL.release(slot, keep=False)
        slot = None
        why["cold"] = "leftover_output"
    if not cli.session_id and (why.get("cold") == "not_held" or (
            why.get("cold") == "config_changed" and "resume" in why.get("cold_parts", ()))):
        why["cold"] = "new_thread"      # nothing kept, or what was kept belongs to the thread this turn leaves behind
    handle: Optional[ClaudeHandle] = None
    if slot is not None:
        handle = slot.handle
        cli._cleanup_tmp()     # the prompt file of this turn is not needed: the process is running already
    completion = eng._CompletionWatch(RESULT_IDLE if getattr(opts, "include_hook_events", False) else None)
    started = time.time()
    tools_running = 0
    ran_tool = False
    got_any = False
    auth_race = False
    mcp_broken = False         # 2026-12-17: `init` showed a Javis MCP server not connected (claude_mcp_check)
    clean = False              # the turn reached its ResultMessage: the client is in a known state
    linger = False             # the turn ended while Claude Code's background tasks still run: keep them alive
    sysprompt_text = cli.system_prompt if not cli.system_prompt_raw else None
    try:
        try:
            import claude_token_gate
            nhan = await claude_token_gate.xep_hang()
            if nhan:
                print(f"[claude token] xếp hàng làm mới: {nhan}", file=sys.stderr)
        except Exception:
            pass
        if handle is None:
            handle = ClaudeHandle(None, turn_lane.Lane())
            handle.lane.attach()
            handle.cli = cli
            await _open(_warm_options(cli, opts, handle), handle)
        else:
            handle.lane.attach()
            handle.cli = cli
        client = handle.client
        with eng._LOCK:
            eng._ACTIVE[client] = (cli.tag, loop)
        try:
            if isinstance(prompt, list):
                blocks = prompt

                async def _one_message():
                    yield {"type": "user", "message": {"role": "user", "content": blocks}, "parent_tool_use_id": None}
                await client.query(_one_message())
            else:
                await client.query(prompt)
        except Exception as e:
            if slot is not None:
                raise _WarmStartFailed(f"{type(e).__name__}: {e}")
            raise
        yield _warm_event(slot is not None, why, opened_ahead=slot is not None and not cli.session_id)
        agen = client.receive_response().__aiter__()
        bg = claude_bg_wait.BackgroundWait(claude_bg_wait.bg_wait_cap())   # 0.453.0, issue #898 item 1
        while True:
            waiting_tool = tools_running > 0
            if waiting_tool:
                tran, ly_do = TOOL_IDLE, "tool"
            elif got_any:
                tran, ly_do = IDLE, "im"
            else:
                tran, ly_do = FIRST_IDLE, "dau"
            if completion.deadline is not None:
                con_lai = max(0.0, completion.deadline - loop.time())
                if tran is None or con_lai < tran:
                    tran, ly_do = con_lai, "ket"
            cho_nen = bg.due(completion, loop.time())
            if cho_nen is not None and (tran is None or cho_nen[0] < tran):
                tran, ly_do = cho_nen
            try:
                msg = await asyncio.wait_for(agen.__anext__(), timeout=tran)
            except StopAsyncIteration:
                break
            except asyncio.TimeoutError:
                if ly_do == "bg_nudge":
                    bg.nudge()
                    await client.query(claude_bg_wait.BG_NUDGE)
                    agen = client.receive_response().__aiter__()
                    continue
                if ly_do == "bg":
                    yield {"type": "text", "content": bg.gave_up_text()}
                    linger = bool(completion.tasks)
                    break
                if ly_do == "ket":
                    print(f"[claude completion] tag={cli.tag} session={cli.session_id} "
                          f"end_turn without result after {RESULT_IDLE}s", file=sys.stderr)
                    yield {"type": "final", "content": completion.text,
                           "session_id": cli.session_id, "completion_recovered": True}
                    break
                if ly_do == "tool":
                    err = localefmt.chu(
                        f"Tool chạy quá {int(TOOL_IDLE)}s chưa xong - đã dừng để tránh treo server. "
                        f"(tăng JAVIS_CLAUDE_TOOL_TIMEOUT nếu tác vụ thật sự dài hơn, đặt 0 để bỏ hẳn trần)",
                        f"A tool ran over {int(TOOL_IDLE)}s without finishing - stopped to avoid hanging the server. "
                        f"(raise JAVIS_CLAUDE_TOOL_TIMEOUT if the job really takes longer, set 0 to remove the limit)")
                elif ly_do == "dau":
                    err = localefmt.chu(
                        f"Claude chưa trả lời gì sau {int(FIRST_IDLE)}s - đã dừng để tránh treo server. Hay gặp khi "
                        f"hội thoại đã rất dài: lượt đầu phải nạp lại toàn bộ ngữ cảnh nên lâu. Mở hội thoại mới "
                        f"thường hết ngay. (JAVIS_CLAUDE_FIRST_TIMEOUT=0 để bỏ hẳn trần này)",
                        f"Claude had not answered after {int(FIRST_IDLE)}s - stopped to avoid hanging the server. "
                        f"Common when the conversation is very long: the first turn must reload the whole context, "
                        f"which is slow. A new conversation usually fixes it. "
                        f"(JAVIS_CLAUDE_FIRST_TIMEOUT=0 removes this limit)")
                else:
                    err = localefmt.chu(
                        f"Claude đang trả lời rồi im {int(IDLE)}s - đã dừng để tránh treo server. "
                        f"(JAVIS_CLAUDE_IDLE_TIMEOUT=0 để bỏ hẳn trần này)",
                        f"Claude went silent for {int(IDLE)}s mid-answer - stopped to avoid hanging the server. "
                        f"(JAVIS_CLAUDE_IDLE_TIMEOUT=0 removes this limit)")
                try:
                    await client.interrupt()
                except Exception:
                    pass
                yield {"type": "error", "content": err}
                break
            got_any = True
            if bg.observe(msg):
                yield {"type": "text", "content": "\n\n"}
            events, sid = eng.map_message(msg)
            if sid:
                if sid != cli.session_id and cli.javis_vault:
                    try:
                        import session_brain
                        session_brain.record(sid, cli.javis_vault)
                    except Exception:
                        pass
                cli.session_id = sid
            for ev in events:
                if ev.get("auth_refresh_race") or ev.get("dua_token"):
                    auth_race = True   # another process spent the refresh token: a new process reads the fresh file
                if ev["type"] == "mcp_missing":
                    # Not kept for the next turn: the next message starts a process that connects everything again
                    # (an in-process server that failed is not known to recover by itself, see claude_mcp_check).
                    mcp_broken = True
                if ev["type"] == "tool_call":
                    tools_running += 1
                    ran_tool = True
                elif ev["type"] == "tool_result":
                    tools_running = max(0, tools_running - 1)
                elif ev.get("resume_failed"):
                    cli.session_id = None
                yield bg.merge(claude_thread_full.after_tools(ev, ran_tool))   # #2272
            completion.observe(msg, tools_running, loop.time())
            if isinstance(msg, ResultMessage) and bg.keep_going(msg, completion, loop.time()):
                agen = client.receive_response().__aiter__()
                continue
            if isinstance(msg, ResultMessage):
                # Reusable only in a known state: a good result, nothing still running in the background.
                clean = (not getattr(msg, "is_error", False) and bool(cli.session_id) and not auth_race
                         and not mcp_broken and not completion.tasks and not completion.untracked_work)
                linger = bool(completion.tasks) and not getattr(msg, "is_error", False)
                break
    except _WarmStartFailed:
        clean = linger = False
        raise
    except Exception as e:
        linger = False
        clean = False
        if cli.session_id and resume_lost(str(e), cli._stderr_tail):
            cli.session_id = None   # 07/11/2026: the thread is not in this account's folder, prime a new one
            yield resume_lost_event()
            return
        chan_doan = None
        if "Control request timeout: initialize" in str(e):
            chan_doan = cli._startup_diagnosis(started)
            print(f"[claude init timeout] tag={cli.tag} sau={time.time() - started:.0f}s chan_doan={chan_doan}",
                  file=sys.stderr)
        clean = False
        import claude_exit_reason   # 12/11/2026: an exit code names the reason `claude` printed
        yield claude_exit_reason.rewrite({"type": "error", "content": eng.loi_de_hieu(e, tran_init, chan_doan)},
                                         cli._stderr_tail)
    finally:
        if handle is not None and handle.client is not None:
            with eng._LOCK:
                eng._ACTIVE.pop(handle.client, None)
        if handle is not None:
            handle.lane.detach()
            handle.cli = None
        if handle is not None:
            if clean:
                opts.resume = cli.session_id
                parts_now = await asyncio.to_thread(fingerprint_parts, cli, opts)
                fp_now = _hash_parts(parts_now)
                handle.parts = parts_now
                handle.new_thread = _new_thread_plan(cli, opts, parts_now, sysprompt_text)
                if slot is not None:
                    slot.recipe = _recipe(cli, opts, sysprompt_text, parts_now)   # a later prewarm resumes this session
                    warm_pool.POOL.release(slot, fingerprint=fp_now)
                else:
                    new = warm_pool.POOL.admit(key, "claude", fp_now, handle,
                                               recipe=_recipe(cli, opts, sysprompt_text, parts_now))
                    if new is not None:
                        warm_pool.POOL.release(new)
                    else:
                        await handle.close()
            elif linger and handle.alive():
                if slot is not None:
                    warm_pool.POOL.detach(slot)
                _linger(handle, completion)
            elif slot is not None:
                warm_pool.POOL.release(slot, keep=False)
            else:
                await handle.close()
        cli._cleanup_tmp()
