"""Bounded coordinator subprocesses. No local engine, chat context, shell or after_turn."""
import asyncio
import logging
import os
import winproc
import signal
import tempfile

import cloud_claude as claude
import cloud_codex as codex
import cloud_policy as policy
from cloud_store import Conflict

# The CLI only relays a turn that runs on the provider's machine, so several chats can wait at once.
_slots = asyncio.Semaphore(6)
TURN_LIMIT = 6 * 3600
# A first turn that ended this way did no work, so the chat may start over or move to Local (cloud_store.unlock).
UNLOCKS = ("noProject", "noBranch", "login", "quota", "cloudModel")
_live: dict[str, "asyncio.subprocess.Process"] = {}
_stopped: set[str] = set()


def interrupt(sid):
    """Ask Codex to stop the turn the way Ctrl+C does: the CLI passes it on to the Cloud thread before it exits."""
    proc = _live.get(sid)
    if proc is None or proc.returncode is not None or os.name != "posix":
        return False
    try:
        proc.send_signal(signal.SIGINT)
    except ProcessLookupError:
        return False
    _stopped.add(sid)
    return True


async def process(argv, env, cwd, text="", consume=None, sid=""):
    proc = await asyncio.create_subprocess_exec(
        *argv, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        env=env, cwd=cwd, start_new_session=os.name == "posix", **winproc.kwargs_no_window())

    if sid:
        _live[sid] = proc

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
    try:
        out, err, _, code = await asyncio.wait_for(asyncio.gather(*jobs), timeout=TURN_LIMIT if consume else 120)
        return code, out, err
    except BaseException:
        # A reader can fail while its pipe is full. wait() alone then blocks even after SIGKILL.
        for job in jobs:
            job.cancel()
        if os.name == "posix" or proc.returncode is None:
            try:
                if os.name == "posix":
                    os.killpg(proc.pid, signal.SIGKILL)
                else:
                    proc.kill()
            except ProcessLookupError:
                pass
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
        if sid and _live.get(sid) is proc:
            del _live[sid]


async def execute(db, pick, run, prompt, publish):
    rid = run["run_id"]
    provider = pick["provider"]

    async def emit(kind, payload, **fields):
        event = await asyncio.to_thread(db.record, rid, kind, payload, **fields)
        await publish({"type": "execution", "session_id": db.sid, "event": event})
        if kind in ("progress", "tool_call"):
            await publish(dict(payload, type=kind, session_id=db.sid))

    async def codex_turn(binary, flag, env, cwd):
        parser = codex.Codex(run["remote_id"])

        async def feed(chunk):
            for kind, payload in parser.feed(chunk):
                if kind == "link":
                    await emit(kind, payload, url=parser.url)
                elif kind == "thread":
                    await emit(kind, payload, remote_id=parser.remote, status="running")
                else:
                    await emit(kind, payload)

        argv = codex.command(binary, flag, "" if direct else pick["env_ref"], pick["model_id"], parser.remote)
        first = direct and not run["remote_id"]
        code, _, err = await process(argv, env, cwd, codex.opening(pick, prompt) if first else prompt, feed, db.sid)
        await feed(b"\n")
        parser.diagnostic(err)
        state, text = parser.result(code)
        nonlocal error, detail, reached
        reached = bool(parser.remote)
        if db.sid in _stopped and state != "completed":
            return "canceled", ""
        if state == "completed" and direct:
            refused = parser.refusal() if first else ""
            if refused:
                error = refused
                return "failed", ""
            pushed = codex.BRANCH.findall(text)
            if pushed:
                text = codex.BRANCH.sub("", text).strip() or pushed[-1]
                await remember_branch(pushed[-1])
        elif state in ("failed", "unknown") and parser.problem:
            error = codex.explain(parser.problem)
            detail = codex.clean(parser.problem)[:300] if error == "failed" else ""
            state = "failed" if parser.failed or not parser.remote or error != "connection" else "unknown"
        return state, text

    async def remember_branch(branch):
        import cloud_results
        try:
            await asyncio.to_thread(cloud_results.track, db, rid, branch)
        except Exception as exc:  # noqa: BLE001 - the answer is already here; the branch line is an extra
            logging.getLogger(__name__).info("Cloud result branch not confirmed (%s)", type(exc).__name__)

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

    status, answer, error, detail = "unknown", "", None, ""
    direct = pick["env_ref"] == policy.DIRECT
    submitted = reached = False
    _stopped.discard(db.sid)
    try:
        async with _slots:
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
                env = policy.profile(provider, pick["account_ref"], dashboard=dashboard)
                if dashboard:
                    import cloud_setup
                    remote = await asyncio.to_thread(cloud_setup.session, db.store, environment, db.sid)
                    if run["remote_id"] and run["remote_id"] != remote:
                        raise Conflict("stale")
                    if not run["remote_id"]:
                        url = "https://claude.ai/code/" + remote if provider == "anthropic-cli" else ""
                        run = dict(run, remote_id=remote)
                        await emit("thread", {"url": url, "status": "submitted"}, remote_id=remote, url=url)
                env.update(HOME=cwd, USERPROFILE=cwd, GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1")
                if provider == "openai-oauth":
                    origin = "https://github.com/" + pick["full_name"] + ".git" if direct and not run["remote_id"] else ""
                    await asyncio.to_thread(codex.context, cwd, origin)
                elif provider == "anthropic-cli" and not run["remote_id"] and not environment.startswith("env_"):
                    await asyncio.to_thread(claude.context, cwd, pick)
                await emit("status", {"status": "submitted"}, status="submitted")
                submitted = True
                if provider == "openai-oauth":
                    status, answer = await codex_turn(binary, flag, env, cwd)
                else:
                    status, answer = await claude_turn(binary, env, cwd)
        if answer:
            await asyncio.to_thread(db.store.append_message, db.sid, "assistant", answer)
            await emit("response", {"content": answer})
            await publish(dict(type="response", session_id=db.sid, content=answer, engine=provider))
    except Conflict as exc:
        if not submitted or str(exc) in ("failed", "ref_changed", "repo"):
            status, error = "failed", str(exc)
    except (OSError, asyncio.TimeoutError, ValueError):
        status = "unknown" if submitted else "failed"
    except Exception as exc:
        # The CLI or Git diagnostics can contain private paths, environment data or user input.
        logging.getLogger(__name__).warning("Cloud coordinator stopped (%s)", type(exc).__name__)
        status = "unknown" if submitted else "failed"
    finally:
        _stopped.discard(db.sid)
        await emit("status", {"status": status, "error": error or "", "detail": detail}, status=status, error=error,
                   source="provider" if submitted else "preflight")
        if status == "failed" and direct and (not reached or error in UNLOCKS):
            await asyncio.to_thread(db.unlock, rid)
        await publish(dict(type="turn_done", session_id=db.sid))
