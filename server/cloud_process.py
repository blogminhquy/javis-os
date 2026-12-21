"""Bounded coordinator subprocesses. No local engine, chat context, shell or after_turn."""
import asyncio
import os
import winproc
import signal
import tempfile

import cloud_claude as claude
import cloud_codex as codex
import cloud_policy as policy
from cloud_store import Conflict

_slots = asyncio.Semaphore(2)


async def process(argv, env, cwd, text="", consume=None):
    proc = await asyncio.create_subprocess_exec(
        *argv, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        env=env, cwd=cwd, start_new_session=os.name == "posix", **winproc.kwargs_no_window())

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
        out, err, _, code = await asyncio.wait_for(asyncio.gather(*jobs), timeout=1800 if consume else 120)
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

        argv = codex.command(binary, flag, pick["env_ref"], pick["model_id"], parser.remote)
        code, _, err = await process(argv, env, cwd, prompt, feed)
        await feed(b"\n")
        parser.diagnostic(err)
        return parser.result(code)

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

    status, answer, error = "unknown", "", None
    submitted = False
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
            await asyncio.to_thread(policy.recheck_submission, pick, not run["remote_id"])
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
                    await asyncio.to_thread(codex.context, cwd)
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
        import logging
        logging.getLogger(__name__).warning("Cloud coordinator stopped (%s)", type(exc).__name__)
        status = "unknown" if submitted else "failed"
    finally:
        await emit("status", {"status": status}, status=status, error=error,
                   source="provider" if submitted else "preflight")
        await publish(dict(type="turn_done", session_id=db.sid))
