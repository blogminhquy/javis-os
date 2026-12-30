"""Choose a destination before entering any Local turn machinery."""
import asyncio
import contextlib
import logging
import sqlite3
import time

import cloud_extras
import cloud_store as cs


def inherited_pick(store, row, partner_repos=None):
    """Offer a single project on a fresh chat. Legacy partner clients still seed locally."""
    import cloud_policy
    if not row or row.get("msg_count"):
        return ""
    web = row.get("channel") == "web" and row.get("project_id")
    partner = partner_repos and (row.get("channel") or "").startswith("agent:")
    if not (web or partner) or not cloud_policy.enabled("picker"):
        return ""
    import coding_store
    names = store.project_repo_names(row["project_id"]) if web else list(dict.fromkeys(partner_repos(row)))
    if len(names) != 1 or coding_store.thu_muc_cua_phien(row["id"]):
        return ""
    return names[0]


def execution_row(store, sid, requested):
    """Read the session and its execution scope off the WebSocket event loop."""
    row = store.get_session(sid) or {}
    if requested or cs.binding(store, sid).get("full_name") or inherited_pick(store, row):
        return row
    return None


def dispatch(db, pick, revision, request_id, prompt, publish, uploads=None, names=None, instructions=""):
    from cloud_uploads import listed
    if pick["effective_target"] == "cloud" and not running(db.sid):
        last = db.recent()
        # Its end could not be written, and nothing works on it any more. The same request again is only a repeat.
        if last.get("status") in cs.ACTIVE and last["request_id"] != request_id:
            if last["remote_id"]:
                db.record(last["run_id"], "status", {"status": "unknown"}, status="unknown")
            else:  # As after a restart (cloud_store.recover): nothing ties the chat to a session, so it is free.
                code = "claudeUnsure" if pick["provider"] == "anthropic-cli" else "notStarted"
                db.record(last["run_id"], "status", {"status": "failed", "error": code}, source="preflight",
                          status="failed", error=code)
                db.unlock(last["run_id"])
    run = db.accept(pick, revision, request_id, prompt=listed(names, prompt))
    if run.get("duplicate"):
        return True
    if pick["effective_target"] == "local":
        return False
    # History keeps the typed message and where its files are. What is in them lives for one run.
    if uploads:
        run["upload_text"], run["upload_images"] = uploads
    if instructions:
        run["partner_instructions"] = instructions
    start_remote(db, pick, run, prompt, publish)
    if names:
        with contextlib.suppress(sqlite3.Error):
            if (db.store.get_session(db.sid) or {}).get("msg_count") == 1:  # The list of chats would show the block.
                db.store.auto_title(db.sid, prompt)
    return True


_tasks: dict[asyncio.Task, str] = {}
_since: dict[str, float] = {}  # chat -> when its turn began, for the clock a page shows after it comes back
turn_over = None  # main.py: async (sid, brain, run_id, question, status, answer, seconds), rings the bell
turn_effort = None  # main.py: (sid, provider, model) -> the effort the chat is set to, in the words of the provider


def running(sid):
    return any(session == sid and not task.done() for task, session in _tasks.items())


def stop(sid):
    """The Stop button. True when this chat has a Cloud turn whose CLI took the request."""
    from cloud_process import interrupt, stopping
    extras = cloud_extras.of(sid)
    again = stopping(sid) and not (extras and extras.cut)  # The page asks twice, over the socket and over HTTP.
    took = running(sid) and interrupt(sid) or bool(extras and extras.between())
    if took and extras and not again:
        extras.stop()
    return took


async def more(store, sid, brain, text, client_id, files, publish):
    """A message the owner sends while a turn runs (cloud_extras). Returns what the page shows under it."""
    from cloud_process import nudge
    from cloud_uploads import listed, prepare
    from secret_redact import carries_secret
    db = cs.Execution(store, sid, brain)
    pick = await asyncio.to_thread(db.get)
    if not pick.get("locked_at") or pick["effective_target"] != "cloud":
        raise cs.Conflict("stale")
    if not text or not 0 < len(client_id) <= 64:
        raise cs.Conflict("request")
    if len(text) > cloud_extras.MAX_TEXT:
        raise cs.Conflict("size")
    if carries_secret(text):
        raise cs.Conflict("sensitive")
    shown = dict(steer_id=0, mode="live", can_now=False)
    if await asyncio.to_thread(store.message_by_client_id, sid, client_id):  # The page did not hear the first reply.
        return next((dict(steer_id=i["id"], mode=i["mode"], can_now=i["can_now"])
                     for i in cloud_extras.waiting(sid) or () if i["client_id"] == client_id), shown)
    if cloud_extras.full(sid):
        raise cs.Conflict("tooMany")
    given = await asyncio.to_thread(prepare, files, pick, text) if files else ("", ())
    mid = await asyncio.to_thread(
        lambda: store.append_message(sid, "user", listed(files, text), client_msg_id=client_id))
    extras = cloud_extras.of(sid)
    held = extras and extras.put(text, client_id, mid, given)
    if extras and not held:  # One came back in the meantime.
        await asyncio.to_thread(store.delete_user_message, sid, mid)
        raise cs.Conflict("tooMany")
    if not held:  # The turn has just ended.
        def accept():
            pick = db.get()
            if not pick.get("locked_at") and db.recent()["status"] != "canceled":
                raise cs.Conflict("stale")  # As in Extras._accept.
            return pick, db.accept(pick, pick["revision"], client_id)
        try:
            pick, run = await asyncio.to_thread(accept)
        except cs.Conflict:
            await asyncio.to_thread(store.delete_user_message, sid, mid)  # The page puts it back into the box.
            raise
        run["upload_text"], run["upload_images"] = given
        start_remote(db, pick, run, text, publish)
        await publish(cloud_extras.thinking(sid))
        return dict(shown, mode="now")
    item = next(i for i in extras.waiting() if i["id"] == held["id"])
    nudge(sid)
    await extras.note(held=[client_id])
    if item["mode"] == "live" and extras.at_work:
        return shown  # Claude has it within seconds, so there is nothing to take back.
    return dict(steer_id=item["id"], mode=item["mode"], can_now=item["can_now"])


def snapshot():
    # ChatRuntime owns transport. A Cloud turn is stopped through its own CLI, see `stop`. Until that is done the page
    # shows it as stopping, not as a running turn.
    from cloud_process import stopping
    return [{"session_id": sid, "text": "", "cloud": True, "elapsed": max(0, int(time.time() - _since.get(sid, 0)))}
            for task, sid in _tasks.items() if not task.done() and not stopping(sid)]


async def _effort(db, pick):
    """The effort of the next turn, "" for the default of the model, None when it cannot be read."""
    try:
        return await asyncio.to_thread(turn_effort, db.sid, pick["provider"], pick["model_id"]) if turn_effort else ""
    except Exception as exc:  # noqa: BLE001 - the message matters more than its effort
        logging.getLogger(__name__).warning("Effort of a Cloud turn not read (%s)", type(exc).__name__)
        return None


def start_remote(db, pick, run, prompt, publish, *, resumed=False, halted=False, left=None, end=None):
    """A turn, and one after the other those for what the owner sends meanwhile. After a restart, `left`: what was sent
    before (cloud_extras.left), and `end`: how the turn ended, when only what comes after it is to be done."""
    from cloud_process import RESUME_DELAY, execute

    async def turns(pick, run, prompt, resumed, halted, end):
        extras, bells = cloud_extras.Extras(db, publish, pick, left), []
        try:
            if end:
                extras.start(run["run_id"], left)
                await asyncio.sleep(RESUME_DELAY)
                following = await extras.next(end)
                if not following:
                    if cloud_extras.of(db.sid) is extras:  # Else a new turn is shown already.
                        await publish(dict(type="turn_done", session_id=db.sid))
                    return
                (pick, run, prompt), halted = following, extras.halted()
                _since[db.sid] = run["created_at"]
            while True:
                async def over(status, answer, run=run, prompt=prompt, began=_since[db.sid]):
                    if turn_over:  # The next turn does not wait for it.
                        bells.append(asyncio.create_task(turn_over(
                            db.sid, db.brain, run["run_id"], prompt, status, answer, time.time() - began)))

                extras.start(run.get("run_id", ""), left if resumed else None)
                effort = await _effort(db, pick)
                halted = extras.halted() or halted  # Stop meanwhile. Nothing may wait between this and `execute`.
                end = await execute(db, pick, run, prompt, publish, resumed=resumed, halted=halted, over=over,
                                    extras=extras, effort=effort)
                following = await extras.next(end)
                if not following:
                    break
                (pick, run, prompt), resumed, halted = following, False, extras.halted()
                _since[db.sid] = run["created_at"]
        finally:
            extras.close()
        for bell in await asyncio.gather(*bells, return_exceptions=True) if bells else ():
            if isinstance(bell, Exception):  # A missed notice never fails the turn.
                logging.getLogger(__name__).info("Cloud turn notice not sent (%s)", type(bell).__name__)

    _since[db.sid] = (run or {}).get("created_at") or time.time()
    task = asyncio.create_task(turns(pick, run, prompt, resumed, halted, end))
    _tasks[task] = db.sid
    task.add_done_callback(_tasks.pop)
    return task


async def resume(store, publish):
    """After a start of Javis: go and get the answers of the turns that were under way (cloud_store.recover), and go on
    with what the owner sent meanwhile."""
    def answered(row, pick):
        # A Claude chat can hold answers of another turn (those of a linked project came at any time, until
        # 2026-12-28), so there the run itself has to know. The last message can also be one that waits.
        if store._read("SELECT 1 FROM cloud_events WHERE run_id=? AND type='response'", (row["run_id"],)):
            return True
        said = [m for m in store.get_messages(row["sid"]) if m["role"] in ("user", "assistant")]
        return pick["provider"] != "anthropic-cli" and said and said[-1]["role"] == "assistant"

    def left():
        """[(run, binding, how to start it)] of the chats where something is still to be done."""
        found, active = [], cs.recover(store)
        for run_id in dict.fromkeys(active + cs.latest(store)):
            try:
                row = dict(store._read("SELECT r.*,b.brain FROM cloud_runs r JOIN cloud_bindings b USING(binding_id) "
                                       "WHERE run_id=?", (run_id,))[0])
                pick = cs.binding(store, row["sid"])
                over = run_id not in active or answered(row, pick)
                rest = cloud_extras.left(store, row, pick, over)
                if not over:
                    # A Stop that a linked session did not hear of (cloud_store.retire_links). Others are not here.
                    state = store._read("SELECT json_extract(payload,'$.stopping') OR "
                                        "json_extract(payload,'$.error')='stopUnsure' AS halted FROM cloud_events "
                                        "WHERE run_id=? AND type='status' ORDER BY seq DESC LIMIT 1", (run_id,))
                    found.append((row, pick, dict(left=rest, resumed=True, halted=bool(state and state[0]["halted"]))))
                    continue
                if run_id in active:
                    cs.Execution(store, row["sid"], row["brain"]).record(
                        run_id, "status", {"status": "completed"}, status="completed")
                    row.update(status="completed", error=None)
                if rest["waiting"] or rest["since"]:
                    stopped = row["status"] == "canceled" or row["error"] == "stopUnsure"
                    found.append((row, pick, dict(left=rest, end=(row["status"], row["error"], stopped))))
            except Exception as exc:  # noqa: BLE001 - one broken chat must not keep Javis from starting
                logging.getLogger(__name__).warning("Cloud turn not resumed (%s)", type(exc).__name__)
        return found

    for row, pick, how in await asyncio.to_thread(left):
        start_remote(cs.Execution(store, row["sid"], row["brain"]), pick, row, how["left"]["question"], publish, **how)


def verify(db, pick, snapshot, route, mcfg, inherited, payload, codex_model=None):
    import coding_store
    import github_repos as repos
    import cloud_policy as policy

    if not isinstance(snapshot, dict) or not pick.get("full_name"):
        raise cs.Conflict("stale")
    if not policy.enabled("picker") and not (pick["locked_at"] and pick["effective_target"] == "local"):
        raise cs.Conflict("disabled")
    if any(snapshot.get(k) != pick[k] for k in ("revision", "provider", "model_id", "effective_target",
                                                "full_name", "base_ref", "account_ref")):
        raise cs.Conflict("stale")
    provider = pick["provider"]
    if (provider, pick["model_id"]) != (route[0], route[3] or ""):
        raise cs.Conflict("model")
    if (policy.target(provider, pick["target_preference"]) != pick["effective_target"]
            or policy.account_ref(mcfg, provider) != pick["account_ref"]):
        raise cs.Conflict("account")
    if pick["effective_target"] == "local":
        if provider == "openai-oauth":
            policy.check_codex_model(pick, codex_model(route[3]) if codex_model else None)
        if policy.local_principal(mcfg, route) != pick["principal"]:
            raise cs.Conflict("account")
    if payload.get("voice"):
        raise cs.Conflict("voice")
    if payload.get("action") not in (None, "", "chat") or payload.get("effort"):
        raise cs.Conflict("command")
    if not isinstance(payload.get("client_msg_id"), str):
        raise cs.Conflict("stale")
    if not pick["locked_at"] and coding_store.thu_muc_cua_phien(db.sid):
        raise cs.Conflict("folder")
    # Project repositories are defaults. For an override, require the exact selection
    # saved for this owner and web session, never a repository supplied by the socket.
    if not pick["locked_at"] and inherited and pick["full_name"].casefold() not in {n.casefold() for n in inherited}:
        if not pick.get("binding_id") or db.get() != pick:
            raise cs.Conflict("scope")
    if pick["effective_target"] == "cloud":
        if any(payload.get(k) for k in ("attachments", "files", "origin_chat", "wf_run")):
            raise cs.Conflict("context")
        if (not isinstance(payload.get("execution_text"), str)
                or payload.get("message", "").strip() != payload["execution_text"].strip()):
            raise cs.Conflict("command")
        from secret_redact import carries_secret
        if len(payload["message"]) > 32000:
            raise cs.Conflict("size")
        if carries_secret(payload["message"]):
            raise cs.Conflict("sensitive")
        _, _, env, identity = policy.verified(provider, pick["account_ref"], pick["model_id"],
                                    pick["full_name"], pick["base_ref"], pick["base_sha"], bound=pick["env_ref"],
                                    store=db.store, sid=db.sid, repo_id=pick["repo_id"])
        if identity != pick["principal"]:
            raise cs.Conflict("account")
        if env != pick["env_ref"]:
            raise cs.Conflict("stale")
    # Codex opens the branch where it is now, so a commit pushed since the choice changes nothing for it.
    follows_branch = pick["effective_target"] == "cloud" and pick["env_ref"] == policy.DIRECT
    if repos.user_id() != pick["github_id"]:
        raise cs.Conflict("account")
    client = repos.client()
    if client.repo(pick["full_name"]).get("id") != pick["repo_id"]:
        raise cs.Conflict("repo")
    if not pick["locked_at"] and not follows_branch and client.branch_sha(pick["full_name"], pick["base_ref"]) != pick["base_sha"]:
        raise cs.Conflict("ref_changed")


def prepare_local(db, pick, root):
    import github_repos as repos
    if not pick["locked_at"]:
        repos.set_initial_base(db.sid, pick["full_name"], pick["base_ref"])
    repos.add(db.sid, db.brain, root, pick["full_name"], expected_sha=pick["base_sha"] if not pick["locked_at"] else "")
    repos.revive_worktrees(db.sid, db.brain)
    checked_local_cwd(db.sid, db.brain, pick, first=not pick["locked_at"])


def checked_local_cwd(sid, brain, pick, first=False):
    """Never let a failed worktree revival fall through to the shared clone or brain."""
    from pathlib import Path
    import coding_store
    import github_repos as repos

    attached = repos.session_repos(sid, brain)
    rec = repos.find(brain, pick["full_name"])
    if (not rec or len(attached) != 1 or attached[0]["full_name"] != pick["full_name"]
            or attached[0]["base_branch"] != pick["base_ref"] or not attached[0].get("worktree")):
        raise cs.Conflict("worktree")
    wt = Path(attached[0]["worktree"])
    if (wt.is_symlink() or not (wt / ".git").is_file() or wt != repos._worktree_dir(rec, sid)
            or str(wt) != coding_store.cwd_cua_phien(sid)):
        raise cs.Conflict("worktree")
    top = repos.git_out(["rev-parse", "--show-toplevel"], str(wt))
    common = repos.git_out(["rev-parse", "--git-common-dir"], str(wt))
    if (not top or not common or Path(top).resolve() != wt.resolve()
            or (wt / common).resolve() != (Path(rec["path"]) / ".git").resolve()):
        raise cs.Conflict("worktree")
    if first and repos.git_out(["rev-parse", "HEAD"], str(wt)) != pick["base_sha"]:
        raise cs.Conflict("ref_changed")
    return str(wt)


def finish_local(store, sid, status):
    b = cs.binding(store, sid)
    if b.get("effective_target") == "local" and b["locked_at"]:
        db = cs.Execution(store, sid, b["brain"])
        run = db.recent()
        if run and run["status"] in ("preparing", "running"):
            db.record(run["run_id"], "status", {"status": status}, source="local", status=status)


async def intercept(store, payload, brain, route, mcfg, inherited, root, publish, reply, busy, ready=True,
                    codex_model=None, partner_instructions=None):
    import github_repos as repos
    from github_api import GitHubError
    sid = payload.get("session_id") or ""
    snapshot = payload.get("execution")
    pick = await asyncio.to_thread(cs.binding, store, sid)
    request = payload.get("client_msg_id")
    ack = dict(type="chat_ack", session_id=sid, client_msg_id=request, dup=False)
    try:
        db = cs.Execution(store, sid, brain)
        await asyncio.to_thread(db.get)
        if not snapshot and not pick.get("full_name"):
            inherited_name = await asyncio.to_thread(lambda: inherited_pick(store, store.get_session(sid))) if not pick else ""
            if inherited_name:
                if payload.get("execution_skip") != inherited_name:
                    raise cs.Conflict("stale")
                await asyncio.to_thread(db.select, None, 0)
            return False
        if busy:
            raise cs.Conflict("running")
        if not ready:
            raise cs.Conflict("unavailable")
        await asyncio.to_thread(verify, db, pick, snapshot, route, mcfg, inherited, payload, codex_model)
        original = await asyncio.to_thread(store.get_session, sid)
        if not original:
            raise cs.Conflict("scope")
        instructions = ""
        if (original["channel"].startswith("agent:") and pick["effective_target"] == "cloud"
                and not pick["locked_at"]):
            from secret_redact import file_carries_secret
            if not partner_instructions:
                raise cs.Conflict("partnerMissing")
            instructions = await asyncio.to_thread(partner_instructions, brain, original["channel"][6:])
            if file_carries_secret(instructions) or "PRIVATE KEY-----" in instructions:
                raise cs.Conflict("partnerSensitive")
            if len(instructions) + len(payload["message"]) > 32000:
                raise cs.Conflict("size")
        uploads = None
        if "execution_uploads" in payload:
            if pick["effective_target"] != "cloud":
                raise cs.Conflict("context")
            from cloud_uploads import prepare
            uploads = await asyncio.to_thread(prepare, payload["execution_uploads"], pick, payload["message"] + instructions)
        if not dispatch(db, pick, snapshot["revision"], request, payload["message"].strip(), publish, uploads,
                        payload.get("execution_uploads"), instructions):
            try:
                await asyncio.to_thread(prepare_local, db, pick, root)
            except Exception:  # noqa: BLE001 - Git and filesystem errors must not escape over the socket
                import coding_store
                if not pick["locked_at"] and not await asyncio.to_thread(coding_store.thu_muc_cua_phien, sid):
                    await asyncio.to_thread(db.reject_local, pick["revision"], request, original)
                else:
                    await asyncio.to_thread(finish_local, store, sid, "failed")
                raise cs.Conflict("worktree") from None
            return False
        await reply(ack)
    except (cs.Conflict, repos.RepoError, GitHubError) as exc:
        code = str(exc) if isinstance(exc, cs.Conflict) else "repo"
        await reply(dict(ack, rejected=True, execution_error=code))
    return True
