"""Room for a Claude Code thread that starts heavy, and a second chance for one that fills up (2026-12-24).

Javis has Claude Code compact near 200k tokens (claude_cli.CLAUDE_COMPACT_WINDOW), which keeps a long chat cheap. That
number assumes an ordinary system prompt. A coworker with a long guide and a long memory of its own can carry 80k
tokens more in the system prompt, and compacting never gives those back. After each compact only a few tool results fit
before the thread is full again, and after three times in a row Claude Code gives up with "Autocompact is thrashing".
The turn is lost halfway, while the model itself still had hundreds of thousands of tokens to spare.

Two answers, on every lane (`ClaudeSDK.query` and the kept process of claude_warm):

1. `run_window`: what the system prompt carries beyond an ordinary chat is added to the window. An ordinary chat keeps
   exactly the number claude_cli gives it. A number set by hand (JAVIS_CLAUDE_COMPACT_WINDOW) is used as it is.
2. `carry_on`: a run that still fills up goes on in the SAME session with a wider window, as far as the model's real
   context allows. Measured on Claude Code 2.1.357: the session it gave up on resumes fine once the window is wider, and
   no earlier step runs again. When there is nothing wider the caller gets the full thread as before
   (claude_thread_full.py).

A thread keeps the window it was given. Claude Code keeps the system prompt of the first turn of a session anyway, and a
number that moved with every edit of a memory file would throw away the kept process each time (claude_warm.fingerprint).

claude_sdk_engine.py is pinned by the native qualification evidence, so this wraps `ClaudeSDK._options` and
`ClaudeSDK.query` from outside. A qualification trial (`trial_profile`) runs untouched.
"""
from __future__ import annotations

import json
import os
import sys
import time
from collections import OrderedDict

_MARK = "_javis_claude_window"

MAX_WINDOW = 1_000_000            # the most Claude Code accepts
ORDINARY_PROMPT_CHARS = 60_000    # Javis's own rules plus a normal memory: covered by the 200k window
CHARS_PER_TOKEN = 2.0             # low on purpose (Vietnamese text): too much room costs little, too little loses a turn
STEP = 25_000
DEFAULT_WINDOW = 400_000          # what Claude Code uses on a 1M model when Javis sets nothing (measured on 2.1.357)
MAX_ROUNDS = 2                    # times one turn may go on in a wider window
MIN_GAIN = 50_000                 # less than this is not worth another run
MIN_WALL_S = 30                   # a background run with less of its time left than this does not go on

_THREADS: "OrderedDict[str, int]" = OrderedDict()     # session id -> its window
_MAX_THREADS = 1_000


def _step_up(tokens) -> int:
    return -(-int(tokens) // STEP) * STEP


def prompt_allowance(chars: int) -> int:
    """Tokens to add to the window for a system prompt of `chars` characters. 0 for an ordinary chat."""
    extra = max(0, int(chars or 0) - ORDINARY_PROMPT_CHARS) / CHARS_PER_TOKEN
    return _step_up(extra)


def _set_by_hand() -> bool:
    return bool((os.getenv("JAVIS_CLAUDE_COMPACT_WINDOW") or "").strip())


def run_window(cli, base):
    """The window this run gets. `base` is what the settings carry (None = left to Claude Code)."""
    kept = _THREADS.get(str(getattr(cli, "session_id", None) or ""))
    if kept:
        return kept
    if not base or _set_by_hand():
        return base
    return min(MAX_WINDOW, base + prompt_allowance(len(getattr(cli, "system_prompt", None) or "")))


def remember(session_id, window) -> None:
    if not (session_id and window):
        return
    _THREADS[str(session_id)] = int(window)
    _THREADS.move_to_end(str(session_id))
    while len(_THREADS) > _MAX_THREADS:
        _THREADS.popitem(last=False)


def add_to_options(cli, opts):
    """Write this run's window into the settings Claude Code starts with, and note it on the engine."""
    settings = json.loads(getattr(opts, "settings", None) or "{}")
    base = settings.get("autoCompactWindow")
    window = run_window(cli, base)
    if window and window != base:
        settings["autoCompactWindow"] = window
        opts.settings = json.dumps(settings, ensure_ascii=False)
    cli.compact_window = window
    return opts


def wider(window, context):
    """The next window for a thread that filled `window`, or None when the model has no more room to give."""
    top = min(int(context or 0), MAX_WINDOW)
    now = min(int(window or DEFAULT_WINDOW), top)
    if top - now < MIN_GAIN or (os.getenv("CLAUDE_CODE_AUTO_COMPACT_WINDOW") or "").strip():
        return None               # that variable overrides the settings: a wider number would change nothing
    return min(top, max(DEFAULT_WINDOW, _step_up(now * 1.5)))


# The request itself is not repeated here: Claude Code's summary carries it, and a customer's words taken out of the
# original prompt would lose what marks them as a customer's.
GO_ON = ("[Javis] Your context filled up in the middle of this turn and the run stopped. You have more room now. Go on "
         "from where you stopped and finish what was asked. Do not repeat a step that already went through (a message "
         "sent, an order created, a file written): when unsure, look at its result first. Read large data in smaller "
         "parts from here: filter it, or take a few items at a time.")


def _add_up(earlier: dict, final: dict) -> dict:
    """`final` with what the earlier runs of the same turn used. Claude Code counts tokens per run, but carries the cost
    over when a session is resumed (measured on 2.1.357), so the cost is only added when it did not."""
    out = dict(final)
    for key in ("tokens_in", "tokens_out", "tokens_cache_read", "duration_ms"):
        if earlier.get(key):
            out[key] = (out.get(key) or 0) + earlier[key]
    before, now = earlier.get("cost_usd") or 0, out.get("cost_usd") or 0
    if before:
        out["cost_usd"] = now if now >= before else now + before
    return out


async def carry_on(cli, prompt, run):
    """The events of `run(prompt)`. When its thread fills up, `run` is called again on the same session with a wider
    window, and the caller sees one turn: no notice, one final event, everything the turn used added up."""
    if getattr(cli, "trial_profile", None) is not None:
        async for ev in run(prompt):
            yield ev
        return
    import claude_thread_full
    import text_breaks
    used, ran_tool, tail = {}, False, ""
    cap, started = getattr(cli, "max_wall_s", None), time.monotonic()
    try:
        for round_no in range(MAX_ROUNDS + 1):
            session = window = None
            fresh = bool(round_no)            # the first words after going on start a new paragraph
            stream = run(prompt)
            try:
                async for ev in stream:
                    kind = ev.get("type")
                    ran_tool = ran_tool or kind == "tool_call"
                    if ev.get("thread_full"):
                        if kind == "error" and round_no < MAX_ROUNDS:
                            session = ev.get("full_session")
                            window = session and wider(getattr(cli, "compact_window", None), ev.get("model_context"))
                            if window and cap and cap - (time.monotonic() - started) < MIN_WALL_S:
                                window = None
                        if window:
                            if kind == "final":
                                used = _add_up(used, ev)
                            continue
                    if round_no and kind == "warm":
                        continue              # how the turn started was told by the first run
                    if round_no and ev.get("resume_failed"):
                        ev = {**ev, "thread_full": True}      # lost while going on: no rerun after a tool either
                    ev = claude_thread_full.after_tools(ev, ran_tool)
                    if round_no and kind == "final":
                        ev = _add_up(used, ev)
                    if kind == "text" and ev.get("content"):
                        if fresh:
                            ev = {**ev, "content": text_breaks.lead(tail, ev["content"]) + ev["content"]}
                        tail, fresh = (tail + ev["content"])[-4:], False
                    yield ev
            finally:
                await stream.aclose()
            if not window:
                remember(getattr(cli, "session_id", None), getattr(cli, "compact_window", None))
                return
            print(f"[claude window] tag={getattr(cli, 'tag', '')} session={session}: full at "
                  f"{getattr(cli, 'compact_window', None)}, going on at {window}", file=sys.stderr)
            remember(session, window)
            cli.session_id = session
            if cap:
                cli.max_wall_s = max(1.0, cap - (time.monotonic() - started))
            prompt = GO_ON
    finally:
        if cap:
            cli.max_wall_s = cap


def _wrapped(f) -> bool:
    while f is not None:                     # whichever order the wrappers went on
        if getattr(f, _MARK, False):
            return True
        f = getattr(f, "__wrapped__", None)
    return False


def install_options() -> bool:
    """Wrap ClaudeSDK._options once. Idempotent. Before the secret hook, which must stay the outermost wrapper."""
    import claude_sdk_engine as eng
    cls = eng.ClaudeSDK
    if _wrapped(cls._options):
        return True
    original = cls._options

    def _options(self):
        opts = original(self)
        if getattr(self, "trial_profile", None) is not None:   # a qualification trial runs the exact options
            return opts
        try:
            return add_to_options(self, opts)
        except Exception as e:  # noqa: BLE001 - the run keeps the ordinary window
            print(f"[claude window] {type(e).__name__}: {e}", file=sys.stderr)
            return opts

    setattr(_options, _MARK, True)
    _options.__wrapped__ = original
    cls._options = _options
    return True


def install_query() -> bool:
    """Wrap ClaudeSDK.query once. Idempotent. Over cpu_yield, so each run of a turn gets its CPU priority, and under
    claude_exit_reason, which looks for its own mark only on top."""
    import claude_sdk_engine as eng
    cls = eng.ClaudeSDK
    if _wrapped(cls.query):
        return True
    original = cls.query

    async def query(self, prompt):
        stream = carry_on(self, prompt, lambda p: original(self, p))
        try:
            async for ev in stream:
                yield ev
        finally:
            await stream.aclose()

    setattr(query, _MARK, True)
    query.__wrapped__ = original
    cls.query = query
    return True
