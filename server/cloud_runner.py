"""Choose a destination before entering any Local turn machinery."""
import asyncio
import logging
import time

import cloud_store as cs


def inherited_pick(store, row):
    """Offer a single inherited project on a fresh web chat. Old chats keep normal seeding."""
    import cloud_policy
    if not (row and row.get("project_id") and row.get("channel") == "web"
            and not row.get("msg_count") and cloud_policy.enabled("picker")):
        return ""
    import coding_store
    names = store.project_repo_names(row["project_id"])
    if len(names) != 1 or coding_store.thu_muc_cua_phien(row["id"]):
        return ""
    return names[0]


def execution_row(store, sid, requested):
    """Read the session and its execution scope off the WebSocket event loop."""
    row = store.get_session(sid) or {}
    if requested or cs.binding(store, sid).get("full_name") or inherited_pick(store, row):
        return row
    return None


def dispatch(db, pick, revision, request_id, prompt, publish, uploads=None):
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
    run = db.accept(pick, revision, request_id, prompt=prompt)
    if run.get("duplicate"):
        return True
    if pick["effective_target"] == "local":
        return False
    # Only the typed message goes to history and notifications. The extra input lives for one run.
    if uploads:
        run["upload_text"], run["upload_images"] = uploads
    start_remote(db, pick, run, prompt, publish)
    return True


_tasks: dict[asyncio.Task, str] = {}
_since: dict[str, float] = {}  # chat -> when its turn began, for the clock a page shows after it comes back
turn_over = None  # main.py: async (sid, brain, run_id, question, status, answer, seconds), rings the bell


def running(sid):
    return any(session == sid and not task.done() for task, session in _tasks.items())


def stop(sid):
    """The Stop button. True when this chat has a Cloud turn whose CLI took the request."""
    from cloud_process import interrupt
    return running(sid) and interrupt(sid)


def snapshot():
    # ChatRuntime owns transport. A Cloud turn is stopped through its own CLI, see `stop`. Until that is done the page
    # shows it as stopping, not as a running turn.
    from cloud_process import stopping
    return [{"session_id": sid, "text": "", "cloud": True, "elapsed": max(0, int(time.time() - _since.get(sid, 0)))}
            for task, sid in _tasks.items() if not task.done() and not stopping(sid)]


def start_remote(db, pick, run, prompt, publish, *, resumed=False):
    from cloud_process import execute

    began = (run or {}).get("created_at") or time.time()

    async def over(status, answer):
        if turn_over:
            # A question while the turn goes on rings on its own, or the bell would take the answer for a repeat.
            tag = run["run_id"] + (f"-ask{int(time.time())}" if status == "needs_input" else "")
            await turn_over(db.sid, db.brain, tag, prompt, status, answer, time.time() - began)

    task = asyncio.create_task(execute(db, pick, run, prompt, publish, resumed=resumed, over=over))
    _tasks[task] = db.sid
    _since[db.sid] = began
    task.add_done_callback(_tasks.pop)
    return task


async def settle(store, run, status, error, detail, publish):
    """A turn that waited for the owner on the page of Claude ended there without an answer."""
    db = cs.Execution(store, run["sid"], run["brain"])
    event = await asyncio.to_thread(db.record, run["run_id"], "status",
                                    {"status": status, "error": error or "", "detail": detail},
                                    status=status, error=error)
    if publish:
        await publish({"type": "execution", "session_id": run["sid"], "event": event})


async def extra_answer(store, run, text, publish, ring=True, final=False, kept=None):
    """An answer of a hosted session that no waiting message gets. It joins the chat as a message of its own.
    `final`: it most likely answers the message under way, so nothing is left to wait for after a restart. `kept` is
    called as soon as it is stored: what fails after that is no reason to send it again."""
    from cloud_process import lasting, split_branch, track_branch
    sid, rid = run["sid"], run["run_id"]
    db = cs.Execution(store, sid, run["brain"])
    branch, text = split_branch(text)

    def keep():
        asked = [m["content"] for m in store.get_messages(sid) if m["role"] == "user"]
        mid = store.append_message(sid, "assistant", text)
        if kept:
            kept()
        if final:
            lasting(db.record, rid, "response", {"content": text[:30000]})
        # Javis had given up on this turn. Now it is known how it ended.
        late = db.recent()["status"] in ("unknown", "needs_input")
        return (asked or [""])[-1], mid, late and lasting(db.record, rid, "status", {"status": "completed"},
                                                         status="completed", error=None)

    question, mid, event = await asyncio.to_thread(keep)
    if publish:
        if event:
            await publish({"type": "execution", "session_id": sid, "event": event})
        await publish(dict(type="push", session_id=sid, content=text, message_id=mid))
    if branch:
        await track_branch(db, rid, branch)
    if ring and turn_over:
        try:
            await turn_over(sid, db.brain, f"{rid}-{mid}", question, "completed", text,
                            time.time() - run["created_at"], extra=not event)
        except Exception as exc:  # noqa: BLE001 - a missed notice never fails the answer
            logging.getLogger(__name__).info("Cloud turn notice not sent (%s)", type(exc).__name__)


async def resume(store, publish):
    """After a start of Javis: go and get the answers of the turns that were under way (cloud_store.recover)."""
    import cloud_watch
    cloud_watch.publish = publish

    def left():
        """(run, binding, question) of each turn, without those whose answer is already in the chat."""
        found = []
        for run_id in cs.recover(store):
            try:
                row = dict(store._read("SELECT r.*,b.brain FROM cloud_runs r JOIN cloud_bindings b USING(binding_id) "
                                       "WHERE run_id=?", (run_id,))[0])
                said = [m for m in store.get_messages(row["sid"]) if m["role"] in ("user", "assistant")]
                pick = cs.binding(store, row["sid"])
                # A Claude session can add answers that belong to another turn, so there the run itself has to know.
                kept = pick["provider"] != "anthropic-cli" or store._read(
                    "SELECT 1 FROM cloud_events WHERE run_id=? AND type='response'", (run_id,))
                if said and said[-1]["role"] == "assistant" and kept:
                    cs.Execution(store, row["sid"], row["brain"]).record(
                        run_id, "status", {"status": "completed"}, status="completed")
                else:
                    asked = [m["content"] for m in said if m["role"] == "user"]
                    found.append((row, pick, (asked or [""])[-1]))
            except Exception as exc:  # noqa: BLE001 - one broken chat must not keep Javis from starting
                logging.getLogger(__name__).warning("Cloud turn not resumed (%s)", type(exc).__name__)
        return found

    for row, pick, question in await asyncio.to_thread(left):
        start_remote(cs.Execution(store, row["sid"], row["brain"]), pick, row, question, publish, resumed=True)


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
                    codex_model=None):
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
        uploads = None
        if "execution_uploads" in payload:
            if pick["effective_target"] != "cloud":
                raise cs.Conflict("context")
            from cloud_uploads import prepare
            uploads = await asyncio.to_thread(prepare, payload["execution_uploads"], pick["provider"], payload["message"])
        if not dispatch(db, pick, snapshot["revision"], request, payload["message"].strip(), publish, uploads):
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
