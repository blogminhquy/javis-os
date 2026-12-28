"""The Claude plan rewrites a dictated sentence (2026-12-27).

Rule of the repo owner, 2026-12-27: a dictation runs on the model the chat runs on, so a chat on Claude does not spend the
quota of another plan. Claude has no ear Javis can use: speech-to-text exists only inside Claude Code itself, needs a
microphone on that machine and does not know Vietnamese (code.claude.com/docs/en/voice-dictation). What Claude can do is
the second half, rewriting what the ear and the browser wrote down (transcript_fix.py).

One `claude` per sentence, because a program that stays open would carry one dictation into the next. It is started while
the ear is still listening to the recording (`warm`, from POST /stt), so the sentence only waits for the answer. Measured
on Claude Code 2.1: about 0.4 s to start, 1.0 to 1.5 s to answer.

No tools and no MCP: a dictated sentence that reads like an order is only rewritten, never carried out. The prompt also
holds the last messages of the chat, a customer's among them, so it goes out as text only (plain_prompt.py, applied by the
voice brain's client).
"""
from __future__ import annotations

import asyncio
import sys
import time

import voice_brain

# Haiku answers half a second sooner but leaves English words spelled out as Vietnamese syllables ("lên đinh pây").
MODEL = "sonnet"
# A program started for a sentence that never came (the dictation was cancelled) is closed after this.
IDLE_S = 60.0
# No answer in time: the next sentences go straight to the next model for this long, instead of waiting it out each time.
SILENT_S = 120.0

_ready: dict = {}      # the program started ahead: {"brain", "start" (task), "account", "at"}
_closing: set = set()  # tasks that close a program; kept so they are not collected half way
_silent = {"until": 0.0}


class _OneAnswer(voice_brain.ClaudeVoiceBrain):
    """The voice brain's Claude client, for one question with the rewrite's own system prompt."""

    def _options(self):
        import config as cfgmod
        opts = super()._options()
        fields = getattr(type(opts), "__dataclass_fields__", {})
        home = cfgmod.STATE_DIR / "dictation_claude"
        home.mkdir(parents=True, exist_ok=True)
        no_mcp = home / "no-mcp.json"
        if not no_mcp.exists() or not no_mcp.stat().st_size:
            no_mcp.write_text('{"mcpServers":{}}', encoding="utf-8")
        opts.cwd = str(home)
        opts.permission_mode = "default"          # nothing may run, so nothing has to be waved through
        opts.mcp_servers = str(no_mcp)            # strict only counts next to a config file (claude_cli.py)
        if "strict_mcp_config" in fields:
            opts.strict_mcp_config = True
        import claude_cli
        if "effort" in fields and claude_cli.co_co("--effort"):
            opts.effort = "low"
        if "extra_args" in fields and claude_cli.co_co("--no-session-persistence"):
            opts.extra_args = {**(opts.extra_args or {}), "no-session-persistence": None}   # no copy of it on disk
        return opts

    async def _ensure(self):
        if self.client is not None:
            return
        try:
            await super()._ensure()
        except BaseException:
            await self.close()                    # a client that did not connect must not pass for a running one
            raise
        self._seeded = True                       # the question goes out as written, without the voice call's headings


def account(cfg: dict):
    """The Claude account a rewrite runs on now, or None when the plan cannot be asked: Claude Code is not installed, the
    account is out of quota, the card is paused after a lock, the person dictating may not use any of its accounts, or it
    did not answer a moment ago."""
    if time.monotonic() < _silent["until"]:
        return None
    try:
        if not voice_brain.plan_brain_available("claude", cfg):
            return None
        import model_routing
        import plan_accounts
        import plan_ban
        now = plan_accounts.current((cfg or {}).get("model") or {}, "anthropic-cli")
        if plan_ban.paused("anthropic-cli") or model_routing.resting_until("anthropic-cli", now):
            return None
        return now
    except Exception:   # noqa: BLE001 - one model less to ask, never a lost dictation
        return None


def _new(system: str) -> _OneAnswer:
    brain = _OneAnswer(MODEL)
    brain.system = system
    return brain


def _start(brain: _OneAnswer) -> asyncio.Task:
    task = asyncio.get_running_loop().create_task(brain._ensure())
    task.add_done_callback(lambda t: t.cancelled() or t.exception())   # read, so a failed start is not logged twice
    return task


def _close(entry: dict) -> None:
    async def run():
        start = entry["start"]
        if not start.done():
            start.cancel()
        try:
            await start
        except BaseException:   # noqa: BLE001 - a start that failed or was cancelled leaves nothing to report
            pass
        await entry["brain"].close()
    task = asyncio.get_running_loop().create_task(run())
    _closing.add(task)
    task.add_done_callback(_closing.discard)


def _drop(entry: dict) -> None:
    if _ready.get("brain") is entry["brain"]:
        _ready.clear()
        _close(entry)


def warm(cfg: dict, system: str) -> bool:
    """Start the program for the sentence being heard now. Returns at once; False when there is nothing to start."""
    who = account(cfg)
    if who is None:
        return False
    if _ready:
        if _ready["account"] == who and time.monotonic() - _ready["at"] < IDLE_S / 2:
            return True
        _drop(dict(_ready))
    brain = _new(system)
    entry = {"brain": brain, "start": _start(brain), "account": who, "at": time.monotonic()}
    _ready.update(entry)
    asyncio.get_running_loop().call_later(IDLE_S, _drop, entry)
    return True


def _tell(who: str, text: str) -> None:
    """Pass on the error Claude Code gave instead of a rewrite, so chat and the next dictation do not run into it again: an
    account out of quota rests until its reset, and a lock pauses the card. Never called with an answer: that is what the
    person dictated, and it may well be about a usage limit."""
    import limit_learner
    import model_routing
    import plan_ban
    limit = limit_learner.parse_subscription_limit(text, engine_hint=limit_learner.ENGINE_HINT_BY_PROVIDER["anthropic-cli"])
    if limit is not None:
        reset = float(getattr(limit, "reset_epoch", 0) or 0)
        if reset > time.time():
            model_routing.mark_rest("anthropic-cli", who, until=reset, persist=True)
        else:
            model_routing.mark_rest("anthropic-cli", who, seconds=3600)
        return
    plan_ban.note_error("anthropic-cli", text, account=who)


async def ask(cfg: dict, system: str, prompt: str) -> str:
    """The answer to one prompt, on the program started ahead when there is one. Raises when the plan gives none."""
    who = account(cfg)
    if who is None:
        raise RuntimeError("the Claude plan cannot be asked now")
    entry = dict(_ready)
    _ready.clear()
    if entry and entry["account"] != who:
        _close(entry)
        entry = {}
    if not entry:
        brain = _new(system)
        entry = {"brain": brain, "start": _start(brain)}
    pieces = []
    try:
        try:
            # Shielded: a program that hangs while starting is closed behind the sentence, which does not wait for that.
            await asyncio.shield(entry["start"])
        except Exception as e:   # noqa: BLE001 - stream() below starts a new one
            print(f"[dictation claude] did not start: {type(e).__name__}", file=sys.stderr)
        # A limit or a missing sign-in is printed like an answer too, but its result is marked as an error (measured on
        # Claude Code 2.1), which stream() raises.
        async for piece in entry["brain"].stream(prompt, []):
            pieces.append(piece)
        return "".join(pieces)
    except asyncio.CancelledError:   # the time for this sentence ran out (rewrite_transcript)
        if not pieces:               # not a word yet; a long dictation that was still being written is no silence
            _silent["until"] = time.monotonic() + SILENT_S
        raise
    except Exception as e:
        _tell(who, str(e))
        raise
    finally:
        _close(entry)
