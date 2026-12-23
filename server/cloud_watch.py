"""What a hosted Claude session reports to Javis, through the hooks of its project (cloud_link.hooks).

The session calls Javis at each step and once with its answer, so nothing here polls. Every call waits for the reply,
which is how the Stop button reaches a session that has no command for it: the reply tells Claude to end the turn.

A turn in Claude Code has a prompt id. The one that ran when a message was sent belongs to somebody else, for example
to the owner typing on claude.ai/code. Its answer counts only if no other prompt follows, because Claude may also take
a queued message into the turn it is on."""
import asyncio
import logging
import time
from collections import OrderedDict

import cloud_claude as claude
import cloud_link
from cloud_codex import clean
from cloud_store import Conflict

BODY_LIMIT = 256 * 1024
# Seconds without a word from the session. A machine starts in a minute or two, a single command may take ten.
START_LIMIT, QUIET_LIMIT, STOP_LIMIT = 600, 1800, 660
SETTLE = 45  # how long another prompt may take to follow the one that was already running
TICK = 5
PROBLEMS = {"rate_limit": "quota", "billing_error": "quota", "authentication_failed": "login",
            "oauth_org_not_allowed": "login", "account_on_hold": "login", "model_not_found": "taskModel"}
ENDINGS = ("Stop", "StopFailure", "Interrupt")
publish = None  # cloud_runner.resume: async (frame), to every open page


class Session:
    """What this process knows about one hosted session. Lost at a restart, and nothing depends on it then."""
    def __init__(self):
        self.last = ""  # the newest prompt heard of
        self.ended = {}  # prompt -> was it stopped from Javis
        self.watch = None
        self.halt = False  # Javis gave up waiting for a stop, which still holds until the next message


_sessions: "OrderedDict[str, Session]" = OrderedDict()


def _key(remote):
    """A session is called session_x outside and cse_x on its own machine."""
    return str(remote or "").partition("_")[2]


def _session(remote):
    key = _key(remote)
    found = _sessions.setdefault(key, Session())
    _sessions.move_to_end(key)
    for old in [k for k, s in _sessions.items() if s.watch is None and k != key][:max(0, len(_sessions) - 200)]:
        del _sessions[old]
    return found


class Watch:
    """One turn that Javis waits for."""
    def __init__(self, remote, stop):
        self.session, self.stop = _session(remote), stop
        self.before = self.session.last if self.session.last not in self.session.ended else ""
        self.events = asyncio.Queue()
        self.session.watch, self.session.halt = self, False

    def close(self):
        if self.session.watch is self:
            self.session.watch = None

    async def follow(self, emit):
        """(status, error, detail, answer) of the turn."""
        begun, held, heard, asked = False, None, time.monotonic(), None
        while True:
            try:
                event = await asyncio.wait_for(self.events.get(), TICK)
            except asyncio.TimeoutError:
                now = time.monotonic()
                if self.stop.asked.is_set() and asked is None:
                    asked = now
                quiet = now - (heard if asked is None else max(heard, asked))
                if held:
                    if quiet >= SETTLE:
                        return held
                elif asked is not None:
                    if quiet >= STOP_LIMIT:
                        self.session.halt = True
                        return "unknown", "stopUnsure", "", ""
                elif quiet >= (QUIET_LIMIT if begun else START_LIMIT):
                    return "unknown", "silent" if begun else "noReport", "", ""
                continue
            heard = time.monotonic()
            foreign = bool(self.before) and event["prompt"] == self.before
            if not foreign:
                held = None
            if not begun and event["event"] not in ENDINGS:
                begun = True
                await emit("status", {"status": "running"}, status="running")
            over = await self.take(event, emit)
            if over and foreign:
                held = over
            elif over:
                return over

    async def take(self, event, emit):
        name, main = event["event"], not event["agent"]
        if main and event["halted"]:
            return "canceled", None, "", ""
        if name == "PreToolUse" and not event["halted"] and event["tool"] not in ASKS:
            import tool_label
            detail = clean(tool_label.chi_tiet({"input": event["input"]}))[:240]
            await emit("tool_call", {"tool": clean(event["tool"])[:80], "detail": detail})
        elif name == "PostToolBatch":
            await emit("tool_result", {})
        elif name == "Notification" and event["kind"] == "permission_prompt":
            return "needs_input", None, "", ""
        elif main and name in ENDINGS:
            return ending(event)
        return None


def ending(event):
    if event["event"] == "Interrupt":
        return "canceled", None, "", ""
    if event["event"] == "StopFailure":
        code = PROBLEMS.get(event["error"], "failed")
        return "failed", code, clean(event["detail"] or event["text"])[:300] if code == "failed" else "", ""
    text = clean(event["text"]).strip()
    return ("completed", None, "", text) if text else ("unknown", "silent", "", "")


# ---- the calls of a session ----

FIELDS = ("session", "event", "prompt", "agent", "tool", "text", "error", "detail", "kind")
ASKS = ("AskUserQuestion", "ExitPlanMode")


def _event(data):
    if not isinstance(data, dict):
        raise Conflict("stale")
    event = {k: data[k] if isinstance(data.get(k), str) else "" for k in FIELDS}
    given = data.get("input")
    event["input"] = {str(k): v for k, v in given.items() if isinstance(v, str)} if isinstance(given, dict) else {}
    event["halted"] = False
    return event


def _halt(name):
    reply = {"continue": False, "stopReason": "The owner pressed Stop in Javis. Wait for the next message."}
    if name == "PreToolUse":  # Ending the turn does not hold back the call that is about to run.
        reply["hookSpecificOutput"] = {"hookEventName": name, "permissionDecision": "deny",
                                       "permissionDecisionReason": reply["stopReason"]}
    return reply


async def receive(store, data):
    """Take one call and answer it. Unknown sessions get an empty answer, which changes nothing there."""
    event = _event(data)
    name, prompt = event["event"], event["prompt"]
    if not _key(event["session"]):
        return {}
    if _key(event["session"]) not in _sessions and not await asyncio.to_thread(_run, store, event["session"]):
        return {}
    session = _session(event["session"])
    can_halt = name in ("UserPromptSubmit", "PreToolUse", "PostToolBatch")
    if prompt and prompt in session.ended:
        # A call that was on its way when the turn ended, or one sent again because our reply got lost.
        return _halt(name) if session.ended[prompt] and can_halt else {}
    if prompt:
        session.last = prompt
    watch, main = session.watch, not event["agent"]
    event["halted"] = can_halt and (watch.stop.asked.is_set() if watch else session.halt)
    if prompt and main and (event["halted"] or name in ENDINGS):
        session.ended[prompt] = event["halted"]
        while len(session.ended) > 50:
            del session.ended[next(iter(session.ended))]
    if watch:
        watch.events.put_nowait(event)
    elif main and name == "Stop":
        await _late(store, event)
    if event["halted"]:
        return _halt(name)
    if name == "PreToolUse" and main and event["tool"] in ASKS:
        # The owner reads only the final message, so a question box on claude.ai would wait for ever.
        return {"hookSpecificOutput": {"hookEventName": name, "permissionDecision": "deny",
                                       "permissionDecisionReason": "The owner sees only your final message. Ask there, "
                                                                   "in plain words, and end the turn."}}
    return {}


def _run(store, remote):
    key = _key(remote)
    rows = store._read("SELECT r.*,b.brain FROM cloud_runs r JOIN cloud_bindings b USING(binding_id) WHERE "
                       "r.remote_id IN (?,?) AND b.provider='anthropic-cli' AND b.env_ref='direct' "
                       "ORDER BY r.created_at DESC LIMIT 1", ("session_" + key, "cse_" + key))
    return dict(rows[0]) if rows else None


async def _late(store, event):
    """An answer that came after Javis stopped waiting for it still belongs in the chat."""
    from cloud_runner import late_answer
    run = await asyncio.to_thread(_run, store, event["session"])
    status, _, _, text = ending(event)
    if not run or run["status"] not in ("unknown", "needs_input") or status != "completed":
        return
    try:
        await late_answer(store, run, text, publish)
    except Conflict as exc:
        logging.getLogger(__name__).info("Late Claude answer not kept (%s)", exc)


# ---- one turn ----

async def turn(db, pick, run, prompt, stop, emit, send, sent, *, resumed=False):
    """Send the message and wait for the answer. `send(remote)` queues it into an existing session with the CLI, `sent`
    is called once Claude has it. Returns what `follow` returns."""
    remote, watch, sure = run["remote_id"], None, True
    try:
        if remote:
            watch = Watch(remote, stop)  # Before the message leaves, because the session can answer at once.
            if not resumed:
                try:
                    await send(remote)
                except cloud_link.SendError as exc:
                    if str(exc) != "claudeUnsure":
                        raise
                    sure = False  # The session will tell whether it got the message.
                else:
                    await emit("turn", {})
        else:
            await asyncio.to_thread(cloud_link.check_branch, pick["full_name"], pick["base_ref"])
            stop.check()
            remote, url = await asyncio.to_thread(cloud_link.fire, db.store, pick["full_name"],
                                                  cloud_link.opening(pick, prompt))
            watch = Watch(remote, stop)
            await emit("thread", {"url": url, "status": "submitted"}, remote_id=remote, url=url)
            await emit("turn", {})
        sent(remote)
        status, error, detail, answer = await watch.follow(emit)
        return status, "claudeUnsure" if error == "noReport" and not sure else error, detail, answer
    finally:
        if watch:
            watch.close()


async def queue(process, binary, env, cwd, remote, prompt):
    """A follow-up message, through the CLI."""
    try:
        _, out, _ = await process(claude.follow_up(binary, remote), env, cwd, prompt)
    except (OSError, asyncio.TimeoutError):
        raise cloud_link.SendError("claudeUnsure") from None
    try:
        claude.receipt(out, remote)
    except Conflict as exc:
        if str(exc) != "failed":
            raise cloud_link.SendError("claudeUnsure") from None
        import json
        raise cloud_link.SendError("failed", clean(str(json.loads(out).get("error") or ""))[:300]) from None
