"""What a hosted Claude session reports to Javis, through the hooks of its project (cloud_link.hooks).

The session calls Javis at each step and once with each answer, so nothing here polls. Every call waits for the reply,
which is how the Stop button reaches a session that has no command for it: the reply tells Claude to end the turn.

A turn in Claude Code has a prompt id. Not every turn comes from Javis: the owner can type on claude.ai/code, and work
that Claude left in the background starts a turn when it reports back. So the answer to a message is the one of the
prompt that carries its text. Claude may also take a waiting message into the turn it is on, which shows no prompt of
its own: then the answer of that turn counts, once nothing else follows. Every other answer still goes into the chat,
as a message of its own, because the chat and the session are one conversation."""
import asyncio
import logging
import time
from collections import OrderedDict

import cloud_claude as claude
import cloud_link
import cloud_tasks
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
        self.repo = ""
        self.heard = {}  # prompt -> the end it had, so that a call sent again changes nothing
        self.halted = {}  # prompts stopped from Javis
        self.watch = None
        self.halt = False  # Javis gave up waiting for a stop, which still holds for the turn that goes on


_sessions: "OrderedDict[str, Session]" = OrderedDict()


def _key(remote):
    """A session is called session_x outside and cse_x on its own machine."""
    return str(remote or "").partition("_")[2]


def _session(remote, repo):
    key = _key(remote)
    found = _sessions.setdefault(key, Session())
    found.repo = repo.lower()
    _sessions.move_to_end(key)
    for old in [k for k, s in _sessions.items() if s.watch is None and k != key][:max(0, len(_sessions) - 200)]:
        del _sessions[old]
    return found


def _keep(known, key, value):
    known[key] = value
    while len(known) > 50:
        del known[next(iter(known))]


def _plain(text):
    return " ".join(text.split())


class Watch:
    """One message whose answer Javis waits for. `alone`: nothing else can run in the session, or nobody knows any
    more (after a restart), so the next answer is taken."""
    def __init__(self, remote, repo, stop, text, alone, extra):
        self.session, self.stop = _session(remote, repo), stop
        self.text, self.alone, self.extra = _plain(text)[:200], alone, extra
        self.mine, self.held = "", None
        self.events = asyncio.Queue()
        self.session.watch, self.session.halt = self, False

    async def close(self, cut):
        """Claude was told that these answers arrived, so none may get lost. `cut`: Javis is shutting down."""
        if self.session.watch is self:
            self.session.watch = None
        rest = [ending(self.events.get_nowait()) for _ in range(self.events.qsize())]
        for end in [self.held, *rest]:
            if end and end[3]:
                await self.extra(end[3], cut and end is self.held)

    def ours(self, event):
        if event["event"] == "UserPromptSubmit" and self.text and _plain(event["said"])[:200] == self.text:
            self.mine = event["prompt"]
        return self.alone or bool(self.mine) and event["prompt"] == self.mine

    async def follow(self, emit, begun):
        """(status, error, detail, answer) of the turn."""
        since, heard, asked = 0.0, time.monotonic(), None
        while True:
            try:
                event = await asyncio.wait_for(self.events.get(), TICK)
            except asyncio.TimeoutError:
                now = time.monotonic()
                if self.stop.asked.is_set() and asked is None:
                    asked = now
                quiet = now - (heard if asked is None else max(heard, asked))
                if self.held:
                    if now - since >= SETTLE:
                        held, self.held = self.held, None
                        return held
                elif asked is not None:
                    if quiet >= STOP_LIMIT:
                        self.session.halt = True
                        return "unknown", "stopUnsure", "", ""
                elif quiet >= (QUIET_LIMIT if begun else START_LIMIT):
                    return "unknown", "silent" if begun else "noReport", "", ""
                continue
            heard = time.monotonic()
            ours = self.ours(event)
            if self.held and not event["agent"]:  # Helpers at work say nothing about the next prompt.
                held, self.held = self.held, None
                if held[3]:
                    await self.extra(held[3])  # The turn before ours had an answer of its own.
            if not begun and event["event"] not in ENDINGS:
                begun = True
                await emit("status", {"status": "running"}, status="running")
            over = await self.take(event, emit)
            if over and ours:
                return over
            if over:
                self.held, since = over, heard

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
        return ending(event)


def ending(event):
    """(status, error, detail, answer) when this call ends a turn, else None."""
    if event["agent"] or event["event"] not in ENDINGS:
        return None
    if event["event"] == "Interrupt":
        return "canceled", None, "", ""
    if event["event"] == "StopFailure":
        code = PROBLEMS.get(event["error"], "failed")
        return "failed", code, clean(event["detail"] or event["text"])[:300] if code == "failed" else "", ""
    text = clean(event["text"]).strip()
    return ("completed", None, "", text) if text else ("unknown", "silent", "", "")


# ---- the calls of a session ----

FIELDS = ("session", "event", "prompt", "agent", "tool", "said", "text", "error", "detail", "kind")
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


async def receive(store, repo, data):
    """Take one call and answer it. Sessions Javis did not start get an empty answer, which changes nothing there."""
    event = _event(data)
    name, prompt, main = event["event"], event["prompt"], not event["agent"]
    known = _sessions.get(_key(event["session"]))
    if not known and not await asyncio.to_thread(_run, store, repo, event["session"]) or known and known.repo != repo:
        return {}
    session = _session(event["session"], repo)
    can_halt = name in ("UserPromptSubmit", "PreToolUse", "PostToolBatch")
    if prompt and prompt in session.halted:
        return _halt(name) if can_halt else {}  # A call that was on its way when the turn ended.
    end = main and name in ENDINGS and (name, event["text"])
    if end and prompt and session.heard.get(prompt) == end:
        return {}  # Sent again, because our reply got lost.
    if end:
        session.halt = False
    watch = session.watch
    event["halted"] = can_halt and (watch.stop.asked.is_set() if watch else session.halt)
    if event["halted"] and main:
        _keep(session.halted, prompt, True)
        session.halt = False
    if watch:
        watch.events.put_nowait(event)
    elif end:
        await _late(store, repo, event)
    if end:
        _keep(session.heard, prompt, end)  # After it was kept, so that a failure lets the session send it again.
    if event["halted"]:
        return _halt(name)
    if name == "PreToolUse" and main and event["tool"] in ASKS:
        # The owner reads only the final message, so a question box on claude.ai would wait for ever.
        return {"hookSpecificOutput": {"hookEventName": name, "permissionDecision": "deny",
                                       "permissionDecisionReason": "The owner sees only your final message. Ask there, "
                                                                   "in plain words, and end the turn."}}
    return {}


def _run(store, repo, remote):
    key = _key(remote)
    rows = store._read("SELECT r.*,b.brain FROM cloud_runs r JOIN cloud_bindings b USING(binding_id) WHERE "
                       "r.remote_id IN (?,?) AND b.provider='anthropic-cli' AND b.env_ref='direct' "
                       "AND lower(b.full_name)=? ORDER BY r.created_at DESC LIMIT 1",
                       ("session_" + key, "cse_" + key, repo)) if key else ()
    return dict(rows[0]) if rows and not cloud_tasks.used(store, remote) else None


async def _late(store, repo, event):
    """An answer nobody waited for: Javis had given up, work in the background came back, or the owner typed on the page
    of Claude."""
    from cloud_runner import extra_answer, settle
    run = await asyncio.to_thread(_run, store, repo, event["session"])
    status, error, detail, text = ending(event)
    try:
        if run and text:
            await extra_answer(store, run, text, publish)
        elif run and run["status"] == "needs_input":
            await settle(store, run, status, error, detail, publish)
    except Conflict as exc:
        logging.getLogger(__name__).info("Late Claude answer not kept (%s)", exc)


# ---- one turn ----

async def turn(db, pick, run, prompt, stop, emit, send, sent, *, resumed=False):
    """Send the message and wait for the answer. `send(remote)` queues it into an existing session with the CLI, `sent`
    is called once Claude has it. Returns what `follow` returns."""
    from cloud_runner import extra_answer
    remote, watch, sure, cut, repo = run["remote_id"], None, True, False, pick["full_name"]

    async def extra(text, final=False):
        await extra_answer(db.store, dict(run, brain=db.brain), text, publish, ring=False, final=final)

    try:
        if remote:
            # Before the message leaves, because the session can answer at once.
            watch = Watch(remote, repo, stop, prompt, resumed, extra)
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
            await asyncio.to_thread(cloud_link.check_branch, repo, pick["base_ref"])
            stop.check()
            remote, url = await asyncio.to_thread(cloud_link.fire, db.store, repo,
                                                  cloud_link.opening(pick, prompt))
            watch = Watch(remote, repo, stop, prompt, True, extra)
            await emit("thread", {"url": url, "status": "submitted"}, remote_id=remote, url=url)
            await emit("turn", {})
        sent(remote)
        status, error, detail, answer = await watch.follow(emit, resumed)
        return status, "claudeUnsure" if error == "noReport" and not sure else error, detail, answer
    except asyncio.CancelledError:
        cut = True
        raise
    finally:
        if watch:
            await watch.close(cut)


async def queue(process, binary, env, cwd, remote, prompt):
    """A follow-up message, through the CLI."""
    try:
        code, out, err = await process(claude.follow_up(binary, remote), env, cwd, prompt)
    except (OSError, asyncio.TimeoutError):
        raise cloud_link.SendError("claudeUnsure") from None
    if code and not out.strip():  # Refused before anything was sent: a policy, a login, an unknown option.
        raise cloud_link.SendError("failed", clean(" ".join(err.split()))[:300])
    try:
        claude.receipt(out, remote)
    except Conflict as exc:
        if str(exc) != "failed":
            raise cloud_link.SendError("claudeUnsure") from None
        import json
        raise cloud_link.SendError("failed", clean(str(json.loads(out).get("error") or ""))[:300]) from None
