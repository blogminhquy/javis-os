"""Bounded coordinator subprocesses. No local engine, chat context, shell or after_turn."""
import asyncio
import logging
import os
import winproc
import signal
import tempfile
import time

import cloud_claude as claude
import cloud_codex as codex
import cloud_policy as policy
import cloud_tasks
from cloud_link import SendError
from cloud_store import Conflict

# The CLI only relays a turn that runs on the provider's machine, so several chats can wait at once.
_slots = asyncio.Semaphore(6)
TURN_LIMIT = 6 * 3600
STOP_LIMIT = 90  # seconds a CLI may take to confirm that the turn really stopped
# After a lost connection: seconds before asking the thread for its answer, doubled up to the second number while the
# thread still works. A question that the thread took costs quota, so there are at most ASKS of them.
RECOVER_WAIT, RECOVER_MAX, ASKS = 20, 300, 3
RESUME_DELAY = 15  # seconds after a start of Javis, so that the network and the plan login are ready
_stops: dict[str, "Stop"] = {}  # one entry per chat with a turn under way that can be stopped


class Stop:
    """The Stop button of one turn. It may come before the CLI exists: during the checks or while waiting for a slot."""
    def __init__(self, remote=False):
        self.remote = remote  # no process here to signal: the hosted session hears of it (cloud_watch)
        self.asked = asyncio.Event()
        self.proc = None
        self.forced = False  # the CLI never confirmed, so it was ended here and the thread may go on

    def attach(self, proc):
        self.proc = proc
        if self.asked.is_set():
            self.send()

    def send(self):
        """Ctrl+C: the CLI passes it on to the Cloud thread before it exits."""
        if self.proc is not None and self.proc.returncode is None:
            try:
                self.proc.send_signal(signal.SIGINT)
            except ProcessLookupError:
                pass

    async def patience(self, proc):
        """The CLI does not say when its request to stop failed, it just goes on."""
        await self.asked.wait()
        await asyncio.sleep(STOP_LIMIT)
        self.forced = True
        kill(proc)

    def check(self):
        if self.asked.is_set():
            raise Conflict("canceled")

    async def slot(self):
        """Wait for a free slot, or for Stop."""
        take, asked = asyncio.ensure_future(_slots.acquire()), asyncio.ensure_future(self.asked.wait())
        try:
            await asyncio.wait({take, asked}, return_when=asyncio.FIRST_COMPLETED)
            self.check()
        except BaseException:
            take.cancel()
            if (await asyncio.gather(take, return_exceptions=True))[0] is True:
                _slots.release()
            raise
        finally:
            asked.cancel()


def interrupt(sid):
    stop = _stops.get(sid)
    if stop is None or not stop.remote and os.name != "posix":
        return False
    stop.asked.set()
    stop.send()
    return True


def kill(proc):
    try:
        if os.name == "posix":
            os.killpg(proc.pid, signal.SIGKILL)
        elif proc.returncode is None:
            proc.kill()
    except ProcessLookupError:
        pass


def stopping(sid):
    return sid in _stops and _stops[sid].asked.is_set()


async def process(argv, env, cwd, text="", consume=None, stop=None):
    proc = await asyncio.create_subprocess_exec(
        *argv, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        env=env, cwd=cwd, start_new_session=os.name == "posix", **winproc.kwargs_no_window())

    if stop:
        stop.attach(proc)

    async def read(stream, callback):
        kept = bytearray()
        total = 0
        while True:
            chunk = await stream.read(16384)
            if not chunk:
                break
            total += len(chunk)
            if total > 16 * 1024 * 1024:
                raise Conflict("size")
            if callback:
                await callback(chunk)
            elif len(kept) < 65536:
                kept.extend(chunk)
        return kept.decode("utf-8", "replace")

    async def write():
        assert proc.stdin is not None  # PIPE above
        try:
            proc.stdin.write(text.encode())
            await proc.stdin.drain()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            proc.stdin.close()

    jobs = [asyncio.create_task(job) for job in
            (read(proc.stdout, consume), read(proc.stderr, None), write(), proc.wait())]
    patience = asyncio.create_task(stop.patience(proc)) if stop else None
    try:
        out, err, _, code = await asyncio.wait_for(asyncio.gather(*jobs), timeout=TURN_LIMIT if consume else 120)
        return code, out, err
    except BaseException:
        # A reader can fail while its pipe is full. wait() alone then blocks even after SIGKILL.
        for job in jobs:
            job.cancel()
        kill(proc)
        await asyncio.gather(*jobs, return_exceptions=True)

        async def discard(stream):
            while await stream.read(65536):
                pass

        try:
            await asyncio.wait_for(asyncio.gather(discard(proc.stdout), discard(proc.stderr),
                                                  proc.wait(), return_exceptions=True), timeout=3)
        except asyncio.TimeoutError:
            pass
        raise
    finally:
        if patience:
            patience.cancel()


async def take_branch(db, rid, text):
    """The model names the branch it pushed on a line of its own. Show the branch as a result, not the line."""
    pushed = codex.BRANCH.findall(text)
    if not pushed:
        return text
    import cloud_results
    try:
        await asyncio.to_thread(cloud_results.track, db, rid, pushed[-1])
    except Exception as exc:  # noqa: BLE001 - the answer is already here; the branch line is an extra
        logging.getLogger(__name__).info("Cloud result branch not confirmed (%s)", type(exc).__name__)
    return codex.BRANCH.sub("", text).strip() or pushed[-1]


# The chat draws a Cloud step like a step of any other turn. What the model says while it works is a thought there.
FRAMES = {"progress": "thinking", "tool_call": "tool_call", "tool_result": "tool_result"}


def _image_args(cwd, images):
    """Write the entire batch in a worker before starting Codex."""
    args = []
    for index, (ext, data) in enumerate(images):
        path = os.path.join(cwd, f"attachment-{index}.{ext}")
        with open(path, "xb") as image:
            image.write(data)
        args.extend(["--image", path])
    return args


async def execute(db, pick, run, prompt, publish, *, resumed=False, over=None):
    """One Cloud turn, from the checks to the answer. `resumed`: the message was sent before Javis restarted, so only
    the answer is still to be fetched. `over(status, answer)` hears how it ended."""
    rid = run["run_id"]
    provider = pick["provider"]
    stage = run["status"]

    prompt += run.get("upload_text", "")

    async def emit(kind, payload, **fields):
        nonlocal stage
        stage = fields.get("status", stage)
        event = await asyncio.to_thread(db.record, rid, kind, payload, **fields)
        await publish({"type": "execution", "session_id": db.sid, "event": event})
        # After Stop the chat already shows the turn as over. A late step would bring its busy line back.
        if kind in FRAMES and not stop.asked.is_set():
            # The number tells the page a step it already drew from the stored events.
            await publish(dict(payload, type=FRAMES[kind], session_id=db.sid, cloud_run=rid, cloud_seq=event["seq"]))

    async def stopping():
        await stop.asked.wait()
        await emit("status", {"status": stage, "stopping": True})

    async def queue():
        nonlocal slot
        if _slots.locked():
            await emit("status", {"status": stage, "queued": True})
        await stop.slot()
        slot = True

    async def speak(binary, flag, env, cwd, text, images=()):
        """Send one message to the thread and read the turn to its end."""
        parser = codex.Codex(reached)

        async def feed(chunk):
            nonlocal reached
            events = parser.feed(chunk)
            reached = parser.remote or ""  # Before the write below, which can fail. The last status writes it again.
            for kind, payload in events:
                if kind == "link":
                    await emit(kind, payload, url=parser.url)
                elif kind == "thread":
                    await emit(kind, payload, remote_id=parser.remote, status="running")
                else:
                    await emit(kind, payload)

        argv = codex.command(binary, flag, "" if direct else pick["env_ref"], pick["model_id"], parser.remote)
        if images:
            argv[-1:-1] = await asyncio.to_thread(_image_args, cwd, images)
        stop.check()
        code, _, err = await process(argv, env, cwd, text, feed, stop)
        await feed(b"\n")
        parser.exited(code, err)
        return (parser, *parser.result(code))

    async def recover(binary, flag, env, cwd):
        """The connection broke, or Javis restarted, while the thread worked on. Wait until it is free, then ask it for
        the answer. While it works the CLI refuses the question, which costs nothing."""
        nonlocal error, slot
        await emit("status", {"status": "running", "recovering": True, "stopping": stop.asked.is_set()},
                   status="running")
        wait, asks, end = RECOVER_WAIT, 0, time.monotonic() + TURN_LIMIT
        while time.monotonic() < end:
            if slot:
                _slots.release()
                slot = False
            try:
                await asyncio.wait_for(stop.asked.wait(), wait)
            except asyncio.TimeoutError:
                pass
            try:
                await stop.slot()
                slot = True
            except Conflict:
                error = "stopUnsure"  # Nothing here is attached to that turn, so nothing here can end it.
                return "unknown", ""
            parser, state, text = await speak(binary, flag, env, cwd, codex.RECOVER)
            if state in ("completed", "needs_input") or stop.asked.is_set():
                return settle_stop(parser, state, text)
            if not (parser.lost or parser.failed):
                return "canceled" if parser.halted() else state, ""
            why = codex.explain(parser.problem) if parser.problem else "connection"
            asks += parser.begun
            if parser.failed and why != "stillWorking" or why not in ("stillWorking", "connection") or asks >= ASKS:
                error = why
                return "failed" if parser.failed else "unknown", ""
            wait = min(wait * 2, RECOVER_MAX)
        return "unknown", ""

    def settle_stop(parser, state, text):
        nonlocal error
        if not stop.asked.is_set() or state in ("completed", "needs_input"):
            return state, text
        if parser.opened and (stop.forced or parser.lost):
            error = "stopUnsure"  # The CLI ended without the thread's word that the turn is over.
            return "unknown", ""
        return "canceled", ""

    async def answered(state, text):
        nonlocal error, refused
        if state != "completed" or not direct:
            return state, text
        # Only a thread that never answered yet can lack the project. The answer may come a turn late.
        refusal = codex.refusal(text)
        if refusal and not await asyncio.to_thread(db.answered, reached):
            error, refused = refusal, True
            return "failed", ""
        return state, await take_branch(db, rid, text)

    async def codex_turn(binary, flag, env, cwd):
        nonlocal error, detail, ended
        # Say the project and the branch until a turn of this thread is known to have started with them.
        first = direct and not await asyncio.to_thread(db.confirmed, run["remote_id"])
        parser, state, text = await speak(binary, flag, env, cwd, codex.opening(pick, prompt) if first else prompt,
                                          run.get("upload_images", ()))
        # Only the provider's own end of the turn proves that no work goes on there. A CLI that died proves nothing.
        ended = parser.failed and not parser.worked
        if stop.asked.is_set() or state == "completed":
            return await answered(*settle_stop(parser, state, text))
        if direct and parser.halted():
            return "canceled", ""  # Someone stopped it on the page of the thread. Asking now would start it again.
        lost = parser.lost and state in ("failed", "unknown") and parser.begun and not parser.failed
        if direct and lost and codex.explain(parser.problem) in ("connection", "failed"):
            return await answered(*await recover(binary, flag, env, cwd))
        if direct and not parser.opened:
            error = codex.explain(parser.problem)
            if error == "failed" and parser.problem:
                detail = codex.clean(parser.problem)[:300]
            elif error in ("failed", "connection"):
                error = "notStarted"
            state = "failed"
        elif direct and state in ("failed", "unknown"):
            error = codex.explain(parser.problem) if parser.problem else None
            state = "failed" if parser.failed or error == "stillWorking" else "unknown"
            if error == "failed":
                error, detail = ("failed", codex.clean(parser.problem)[:300]) if parser.failed else (None, "")
            if not parser.begun and state == "unknown" and error in (None, "connection"):
                error = "unconfirmed"  # The message itself may not have arrived, so "continue" would mean nothing.
        elif state in ("failed", "unknown") and parser.problem:
            error = codex.explain(parser.problem)
            detail = codex.clean(parser.problem)[:300] if error == "failed" else ""
            # `accept` lets only direct and old setup chats go on after "unknown", so an administrator's chat gets this.
            state = "failed"
        return state, text

    async def claude_chat(binary, env, cwd):
        """Claude Code on the web: read from its log (cloud_tasks), or reporting by itself (cloud_watch)."""
        nonlocal error, detail, slot, refused
        import cloud_watch

        def sent(remote):
            nonlocal reached, slot
            reached = remote
            if slot:  # Only the sending needs a process here.
                _slots.release()
                slot = False

        async def send(remote):
            await cloud_watch.queue(process, binary, env, cwd, remote, prompt)

        if hooks:
            state, error, detail, text = await cloud_watch.turn(db, pick, run, prompt, stop, emit, send, sent,
                                                                resumed=resumed)
        else:
            state, error, detail, text = await cloud_tasks.turn(db, pick, run, prompt, stop, emit, sent, process,
                                                                binary, env, cwd, resumed=resumed)
            refused = error == "noBranch"  # The session never had the project, so it is of no use to the chat.
        return state, await take_branch(db, rid, text)

    async def claude_turn(binary, env, cwd):
        remote = run["remote_id"]
        if not remote:
            pool, _, hosted = pick["env_ref"].partition(":")
            if hosted:
                remote, url = claude.receipt("https://claude.ai/code/" + hosted)
            else:
                argv = claude.create(binary, pool, pick["model_id"], pick["base_ref"])
                code, out, _ = await process(argv, env, cwd)
                if code:
                    raise Conflict("unknown")
                remote, url = claude.created(out, pool)
            await emit("thread", {"url": url, "status": "submitted"}, remote_id=remote, url=url)
        code, out, _ = await process(claude.follow_up(binary, remote), env, cwd, prompt)
        claude.receipt(out, remote)
        return ("unknown" if code else "queued"), ""

    async def say():
        if answer:
            await asyncio.to_thread(db.store.append_message, db.sid, "assistant", answer)
            await emit("response", {"content": answer})
            await publish(dict(type="response", session_id=db.sid, content=answer, engine=provider))

    async def finish():
        nonlocal status, error
        if direct and not reached and status == "unknown":
            status, error = "failed", "notStarted"
        if resumed and not submitted:
            # Only the way to the answer is closed. The turn itself may be done, or may go on.
            status, error = "unknown", "stopUnsure" if status == "canceled" else error
        await emit("status", {"status": status, "error": error or "", "detail": detail}, status=status, error=error,
                   **(dict(remote_id=reached) if reached else {}), source="provider" if submitted else "preflight")
        # A first turn that certainly did nothing leaves the chat free to start over or to move to Local. When that is
        # not certain the chat stays with its thread, so that one request never runs twice.
        if not reached and (provider == "openai-oauth" or direct) and status in ("failed", "canceled") \
                and not pick["env_ref"].startswith("ui:") \
                or direct and status == "failed" and (ended or refused):
            await asyncio.to_thread(db.unlock, rid, refused)
        await publish(dict(type="turn_done", session_id=db.sid))
        if over and status != "canceled" and error != "stopUnsure":
            try:
                await over(status, answer)
            except Exception as exc:  # noqa: BLE001 - a missed notice never fails the turn
                logging.getLogger(__name__).info("Cloud turn notice not sent (%s)", type(exc).__name__)

    status, answer, error, detail = "unknown", "", None, ""
    closing = False
    direct = pick["env_ref"] == policy.DIRECT
    submitted = ended = refused = slot = False
    reached = run["remote_id"] or ""  # The chat knows the provider thread, from this turn or an earlier one.
    claude_direct = direct and provider == "anthropic-cli"
    hooks = False
    stop = Stop(claude_direct)
    if provider == "openai-oauth" or claude_direct:
        _stops[db.sid] = stop
    notice = asyncio.create_task(stopping())
    try:
        # Images go in through a task of claude.ai, also in a project that was linked by hand.
        hooks = claude_direct and not run.get("upload_images") and await asyncio.to_thread(
            cloud_tasks.reports, db.store, pick["full_name"], reached, resumed)
        if resumed and not hooks:
            try:
                await asyncio.wait_for(stop.asked.wait(), RESUME_DELAY)
            except asyncio.TimeoutError:
                pass
            stop.check()
        if resumed and hooks:
            submitted = True
            status, answer = await claude_chat("", {}, "")
            await say()
            return
        await queue()
        binary, flag, environment, identity = await asyncio.to_thread(
            policy.verified, provider, pick["account_ref"], pick["model_id"],
            pick["full_name"], pick["base_ref"], pick["base_sha"], bound=pick["env_ref"],
            store=db.store, sid=db.sid, repo_id=pick.get("repo_id"))
        if identity != pick["principal"]:
            raise Conflict("account")
        if environment != pick["env_ref"] or not policy.enabled("picker"):
            raise Conflict("disabled")
        await asyncio.to_thread(policy.recheck_submission, pick, not run["remote_id"] and not direct)
        with tempfile.TemporaryDirectory(prefix="javis-exec-") as cwd:
            dashboard = environment.startswith("ui:")
            env = policy.profile(provider, pick["account_ref"], dashboard=dashboard or claude_direct)
            if dashboard:
                import cloud_setup
                remote = await asyncio.to_thread(cloud_setup.session, db.store, environment, db.sid)
                if run["remote_id"] and run["remote_id"] != remote:
                    raise Conflict("stale")
                if not run["remote_id"]:
                    url = "https://claude.ai/code/" + remote if provider == "anthropic-cli" else ""
                    run, reached = dict(run, remote_id=remote), remote
                    await emit("thread", {"url": url, "status": "submitted"}, remote_id=remote, url=url)
            env.update(HOME=cwd, USERPROFILE=cwd, GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1")
            if provider == "openai-oauth":
                origin = "https://github.com/" + pick["full_name"] + ".git" if direct and not run["remote_id"] else ""
                await asyncio.to_thread(codex.context, cwd, origin)
            elif not direct and not run["remote_id"] and not environment.startswith("env_"):
                await asyncio.to_thread(claude.context, cwd, pick)
            if not resumed:
                await emit("status", {"status": "submitted"}, status="submitted")
            submitted = True
            if resumed and not claude_direct:
                status, answer = await answered(*await recover(binary, flag, env, cwd))
            elif provider == "openai-oauth":
                status, answer = await codex_turn(binary, flag, env, cwd)
            elif claude_direct:
                env = policy.native(env, pick["account_ref"])
                status, answer = await claude_chat(binary, env, cwd)
            else:
                status, answer = await claude_turn(binary, env, cwd)
        await say()
    except Conflict as exc:
        if str(exc) == "canceled":
            status = "canceled"
        elif isinstance(exc, SendError):
            status, error, detail = "failed", str(exc), exc.detail
        elif not submitted or str(exc) in ("failed", "ref_changed", "repo"):
            status, error = "failed", str(exc)
    except asyncio.CancelledError:
        closing = True  # Javis is shutting down. The run keeps its status, and the next start goes on from there.
        raise
    except (OSError, asyncio.TimeoutError, ValueError):
        status = "unknown" if submitted else "failed"
    except Exception as exc:
        # The CLI or Git diagnostics can contain private paths, environment data or user input.
        logging.getLogger(__name__).warning("Cloud coordinator stopped (%s)", type(exc).__name__)
        status = "unknown" if submitted else "failed"
    finally:
        if slot:
            _slots.release()
        if _stops.get(db.sid) is stop:
            del _stops[db.sid]
        if stop.asked.is_set() and not closing:
            await asyncio.gather(notice, return_exceptions=True)
        else:
            notice.cancel()
        if not closing:
            await finish()
