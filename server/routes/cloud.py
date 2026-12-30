"""Execution routes share the existing GitHub connection and dashboard owner policy."""
import asyncio
import os
import re

from fastapi import APIRouter, Request, Depends
from fastapi.responses import JSONResponse

import cloud_policy as policy
import cloud_store as cs
import coding_store
import config
import github_repos as repos
from github_api import GitHubError
from sessions import get_store


def public(b):
    return {k: b[k] for k in ("full_name", "base_ref", "provider", "model_id", "revision", "locked_at",
                              "target_preference", "effective_target", "account_ref") if k in b}


def error(e, current=None):
    return JSONResponse({"ok": False, "code": str(e) if isinstance(e, cs.Conflict) else "repo",
                         "binding": public(current or {})}, status_code=409)


def make_pick(db, data, mcfg, route, codex_model):
    provider, _, _, model = route
    name = repos.norm_full_name(data["full_name"])
    pref = data.get("target_preference", "auto")
    where = policy.target(provider, pref)
    if (provider, model or "", where) != (data.get("provider"), data.get("model_id"), data.get("effective_target")):
        raise cs.Conflict("model")
    if coding_store.thu_muc_cua_phien(db.sid):
        raise cs.Conflict("folder")
    client = repos.client()
    repo = client.repo(name)
    branch = repos.norm_branch(data.get("base_ref") or repo.get("default_branch"))
    sha = client.branch_sha(name, branch)
    if (not repo.get("id") or repo.get("full_name", "").lower() != name.lower()
            or not re.fullmatch("[0-9a-f]{40}", sha or "")):
        raise cs.Conflict("repo")
    account = policy.account_ref(mcfg, provider)
    if data.get("account_ref") != account:
        raise cs.Conflict("account")
    env = identity = ""
    if where == "cloud":
        try:
            _, _, env, identity = policy.verified(provider, account, model, name, branch, sha, store=db.store,
                                                  repo_id=repo["id"])
        except cs.Conflict:
            pass  # A draft can outlive a login. Recheck before dispatch.
    else:
        identity = policy.local_principal(mcfg, route)
        if provider == "openai-oauth" and not model:
            # Keep the empty provider pin. Bind its resolved launch model privately.
            env = "local-default:" + codex_model("")
    return dict(full_name=name, base_ref=branch, base_sha=sha, repo_id=repo["id"], provider=provider,
                model_id=model or "", account_ref=account, env_ref=env, principal=identity, github_id=repos.user_id(),
                target_preference=pref, effective_target=where,
                reasoning=db.store.get_session(db.sid).get("pinned_reasoning") or "")


def register(app, brain_key, resolve, ready, busy, codex_model, publish, partner_repos=None):
    r = APIRouter()

    @r.get("/github/execution")
    def capability(provider: str = "", model: str = "", repo: str = "", branch: str = "",
                   project: str = "", brain: str = ""):
        m = config.read_settings().get("model", {})
        cap = policy.capability(provider, model, m, repo, branch, store=get_store())
        if provider and not cap["reason"] and not ready(m, provider):
            cap["reason"] = "unavailable"
        if project and policy.enabled("picker"):
            store = get_store()
            group = store.get_project(project) or {}
            names = store.project_repo_names(project)
            if len(names) == 1 and brain_key(group.get("brain")) == brain_key(brain):
                cap["inherited"] = names[0]
                try:
                    cap["base_ref"] = repos.norm_branch(repos.client().repo(names[0])["default_branch"])
                except (repos.RepoError, GitHubError):
                    cap["base_ref"] = ""
        cap["history"] = bool(get_store()._read("SELECT 1 FROM cloud_bindings WHERE full_name IS NOT NULL LIMIT 1", ()))
        providers = [p for p in policy.PROVIDERS if policy.supports(p)]
        return dict(cap, picker=policy.enabled("picker"), local=not provider or ready(m, provider),
                    providers=providers, modes={p: policy.mode(p) for p in providers}, cloud_defaults=[p for p in providers if policy.default_preference(p) == "auto"])

    @r.get("/github/session/{sid}/execution")
    def read(sid: str, brain: str, after: int = 0, run_id: str = "", cursor: str = ""):
        db = cs.Execution(get_store(), sid, brain_key(brain))
        try:
            b = db.get()
            run = db.recent() if b else {}
            rid = run_id or run.get("run_id")
            if cursor and cursor != rid:
                after = 0
            if not run_id:
                after = max(after, run.get("last_seq", 0) - 64)
            row = db.store.get_session(sid)
            if not b:
                from cloud_runner import inherited_pick
                name = inherited_pick(db.store, row, partner_repos)
                if name:
                    provider = resolve(config.read_settings().get("model", {}), row)[0]
                    b = dict(full_name=name, revision=0, target_preference=policy.default_preference(provider), base_ref="")
                    try:
                        b["base_ref"] = repos.norm_branch(repos.client().repo(name)["default_branch"])
                    except (repos.RepoError, GitHubError):
                        pass
            # Codex takes the Stop button through its CLI (cloud_process.interrupt), a Claude session as a message
            # (cloud_tasks.STOP). The sessions of an administrator's connection have neither.
            stop = (os.name == "posix" if b.get("provider") == "openai-oauth" else
                    (b.get("provider"), b.get("env_ref")) == ("anthropic-cli", policy.DIRECT))
            from cloud_process import stopping
            effort = b.get("provider") != "openai-oauth" or policy.codex_takes_effort() is not False
            return dict(ok=True, partner=row["channel"].startswith("agent:"), binding=public(b), run=run,
                        stop=stop, effort=effort, stopping=stopping(sid), gate=policy.enabled("gate_read"),
                        events=db.events(rid, after) if rid else [])
        except cs.Conflict as e:
            return error(e)

    @r.put("/github/session/{sid}/execution", dependencies=[Depends(serialized)])
    def select(sid: str, data: dict):
        store = get_store()
        brain = brain_key(data.get("brain") or "brain")
        db = cs.Execution(store, sid, brain)
        current = {}
        try:
            if any(not isinstance(value, str) or len(value) > 512 for key, value in data.items()
                   if key in ("brain", "provider", "account_ref", "model_id", "full_name", "base_ref", "target_preference")):
                raise cs.Conflict("stale")
            if not policy.enabled("picker") and data.get("full_name"):
                raise cs.Conflict("disabled")
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", sid):
                raise cs.Conflict("scope")
            # A fork stays in its source chat's history. Never trust a channel supplied by the client.
            source = original = None
            if data.get("fork_from"):
                parent = cs.Execution(store, str(data["fork_from"]), brain)
                original = parent.get()
                source = store.get_session(parent.sid)
                if (not source or not original.get("locked_at") or original["full_name"] != data.get("full_name")
                        or original["base_ref"] != data.get("base_ref")):
                    raise cs.Conflict("scope")
            creating = not store.get_session(sid)
            if creating:
                if not data.get("full_name") or data.get("revision") != 0:
                    raise cs.Conflict("stale")
                store.create_session(session_id=sid, brain=brain, channel=source["channel"] if source else "web")
            current = db.get()
            if current.get("locked_at"):
                raise cs.Conflict("locked")
            if busy(sid):
                raise cs.Conflict("busy")
            if current.get("revision", 0) != data.get("revision"):
                raise cs.Conflict("stale")
            m = config.read_settings().get("model", {})
            row = store.get_session(sid)
            route = resolve(m, row)
            if source:
                if current or row.get("msg_count") or row["channel"] != source["channel"]:
                    raise cs.Conflict("scope")
                if creating and source["channel"].startswith("agent:") and source.get("project_id"):
                    store.set_project(sid, source["project_id"])
                # A new chat can explicitly return to Local without changing the original Cloud session.
                pref = original.get("target_preference") or policy.default_preference(route[0])
                if data.get("target_preference") == "local":
                    pref = "local"
                data.update(provider=route[0], model_id=route[3] or "", account_ref=policy.account_ref(m, route[0]),
                            target_preference=pref, effective_target=policy.target(route[0], pref))
            pick = make_pick(db, data, m, route, codex_model) if data.get("full_name") else None
            recipe = ""
            if pick and pick["effective_target"] == "cloud" and pick["env_ref"] not in ("", policy.DIRECT):
                from cloud_results import remember_setup
                recipe = remember_setup(db, pick)
            return dict(ok=True, recipe=recipe, binding=public(db.select(pick, data["revision"])))
        except (cs.Conflict, repos.RepoError, GitHubError) as e:
            return error(e, current)

    @r.post("/github/session/{sid}/execution/more", dependencies=[Depends(serialized)])
    async def more(sid: str, data: dict):
        """A message sent while a Cloud turn runs. Over HTTP, because a phone's socket can be dead without saying so.
        The page repeats it with the same `client_id` until it hears a reply."""
        import cloud_runner
        files = data.get("uploads") or []
        try:
            if not isinstance(files, list) or any(not isinstance(data.get(k), str) for k in ("message", "client_id")):
                raise cs.Conflict("request")
            store, brain = await asyncio.to_thread(lambda: (get_store(), brain_key(data.get("brain") or "brain")))
            return dict(ok=True, **await cloud_runner.more(
                store, sid, brain, data["message"].strip(), data["client_id"], files, publish))
        except cs.Conflict as exc:
            return error(exc)

    @r.post("/github/session/{sid}/execution/result")
    def result(sid: str, data: dict):
        import cloud_results
        db = cs.Execution(get_store(), sid, brain_key(data.get("brain") or "brain"))
        try:
            create, merge = data.get("create") is True, data.get("merge") is True
            if (create or merge) and not policy.enabled("picker"):
                raise cs.Conflict("disabled")
            commit = str(data.get("run_id")), str(data.get("branch")), str(data.get("sha"))
            result = cloud_results.merge(db, *commit) if merge else cloud_results.update(db, *commit, create)
            return dict(ok=True, **result)
        except (cs.Conflict, repos.RepoError, GitHubError) as exc:
            return error(exc)

    @r.post("/github/session/{sid}/execution/gate")
    def gate(sid: str, data: dict):
        import cloud_gate
        db = cs.Execution(get_store(), sid, brain_key(data.get("brain") or "brain"))
        try:
            b, run = db.get(), db.recent()
            if (not policy.enabled("picker") or b.get("effective_target") != "cloud"
                    or not run.get("remote_id") or run["run_id"] != data.get("run_id")):
                raise cs.Conflict("scope")
            scope = (db.owner, db.brain, sid, run["run_id"])
            if not data.get("nonce"):
                return dict(ok=True, **cloud_gate.request(scope))
            counts = cloud_gate.consume(scope, str(data["nonce"]), data.get("allow") is True)
            return dict(ok=True, counts=counts)
        except (cs.Conflict, OSError) as exc:
            return error(exc)

    # ---- projects that were linked by hand, until 2026-12-28 ----

    @r.post("/hooks/claude/event")
    async def claude_event(request: Request):
        """Hooks in those projects still report each step of a session. Javis reads the session itself now
        (cloud_tasks), so nothing is kept. But without a proper answer the hooks try again for ten minutes and hold
        back the end of the turn. The same answer for everybody, so there is nothing to check."""
        import json
        body = b""
        async for chunk in request.stream():
            body += chunk
            if len(body) > 256 * 1024:
                return JSONResponse({"error": "too large"}, 413)
        try:
            data = json.loads(body)
        except ValueError:
            data = None
        if isinstance(data, dict) and data.get("event") == "PreToolUse" and data.get("tool") in ("AskUserQuestion", "ExitPlanMode"):
            # Those sessions were opened with these tools allowed (cloud_tasks.DENIED), and nobody sees the question.
            return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                           "permissionDecisionReason": "The owner sees only your final message. Ask "
                                                                       "there, in plain words, and end the turn."}}
        return {}

    app.include_router(r)


# Serialize the existing folder mutations with a draft PUT. Hold no SQLite lock over network I/O.
_locks = [asyncio.Lock() for _ in range(64)]


async def serialized(request: Request):
    sid = request.path_params.get("sid")
    if not sid or request.method == "GET":
        yield
        return
    async with _locks[hash(sid) % len(_locks)]:
        yield


def protect(request: Request, _serialized=Depends(serialized)):
    """Legacy mutation endpoints must not alter a selected or locked execution."""
    from fastapi import HTTPException
    sid = request.path_params.get("sid")
    if not sid:
        return
    store = get_store()
    if store.session_user(sid) != "owner":
        raise HTTPException(403, "scope")
    b = cs.binding(store, sid)
    if not b.get("full_name"):
        return
    if request.method != "GET":
        path = request.url.path
        if (cs.blocks_local(store, sid) or path.endswith(("/repos", "/detach", "/base", "/pin"))
                or path.endswith("/" + sid)):
            raise HTTPException(409, {"code": "locked", "binding": public(b)})
