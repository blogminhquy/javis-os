"""Owner-only setup. Verify a dedicated provider thread before sending any chat text."""
import asyncio
import hashlib
import json
import os
import re
import secrets
import subprocess
import tempfile
import time

import cloud_claude as claude
import cloud_codex as codex
import cloud_policy as policy
import config
import github_repos as repos
import plan_accounts
from cloud_store import Conflict, SETUP_TTL

_slots = asyncio.Semaphore(2)


def _check(provider, model, account):
    if not policy.enabled("picker") or not policy.supports(provider):
        raise Conflict("disabled")
    if os.getenv("JAVIS_CLOUD_" + policy.PROVIDERS[provider].upper()) not in (None, "", "1"):
        raise Conflict("managed")
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_./:-]{0,159}", model):
        raise Conflict("chooseModel")
    m = config.read_settings().get("model", {})
    if plan_accounts.has_extra(m, provider) and not plan_accounts.pick(m, provider):
        raise Conflict("unavailable")
    if policy.account_ref(m, provider) != account:
        raise Conflict("account")
    try:
        result = policy.probe(provider, account, dashboard=True)
    except (OSError, ValueError, subprocess.SubprocessError):
        raise Conflict("cli") from None
    if provider == "openai-oauth" and policy.local_codex_principal(m, account) != result[3]:
        raise Conflict("account")
    return result


def _scope(data):
    provider, model, account = (data.get(k, "") for k in ("provider", "model", "account"))
    binary, version, flag, principal = _check(provider, model, account)
    repo = repos.norm_full_name(data.get("repo"))
    ref = repos.norm_branch(data.get("branch"))
    uid = repos.user_id()
    gh = repos.client()
    meta = gh.repo(repo)
    sha = gh.branch_sha(repo, ref)
    if (not uid or not meta.get("id") or meta.get("full_name") != repo
            or not re.fullmatch("[a-f0-9]{40}", sha or "") or repos.user_id() != uid):
        raise Conflict("repo")
    scope = dict(provider=provider, account=account, model=model, principal=principal, version=version,
                 repo=repo, ref=ref, sha=sha, repo_id=meta["id"], github_id=uid)
    return scope, binary, flag


def _load(store, token):
    if not store or not re.fullmatch("[a-f0-9]{32}", token):
        raise Conflict("setupExpired")
    rows = store._read("SELECT * FROM cloud_setup WHERE id=?", (token,))
    if rows and not rows[0]["sid"] and rows[0]["created"] <= time.time() - SETUP_TTL:
        raise Conflict("setupExpired")
    return dict(rows[0]) if rows else {}


def resolve(store, bound, provider, account, model, repo, ref, sha, sid, repo_id):
    row = _load(store, bound[3:])
    if row.get("state") != "ready" or (row["sid"] and row["sid"] != sid):
        raise Conflict("setupExpired")
    s = json.loads(row["scope"])
    if (provider, account, model, repo, ref) != tuple(s[k] for k in ("provider", "account", "model", "repo", "ref")):
        raise Conflict("stale")
    if repos.user_id() != s["github_id"] or (repo_id is not None and repo_id != s["repo_id"]):
        raise Conflict("repo")
    if sha and sha != s["sha"]:
        raise Conflict("ref_changed")
    binary, version, flag, principal = _check(provider, model, account)
    if (principal, version) != (s["principal"], s["version"]):
        raise Conflict("account")
    return binary, flag, bound, principal


def session(store, bound, sid):
    row = _load(store, bound[3:])
    if row.get("sid") != sid or row.get("state") != "ready" or not row.get("remote"):
        raise Conflict("unverified")
    return row["remote"]


def _reserve(store, token, scope, remote, nonce):
    def insert(c):
        c.execute("DELETE FROM cloud_setup WHERE sid IS NULL AND created<=?", (time.time() - SETUP_TTL,))
        if c.execute("SELECT 1 FROM cloud_setup WHERE id=? OR (scope=? AND state='running')",
                     (token, scope)).fetchone():
            raise Conflict("running")
        if remote:
            _claim(c, remote)
        c.execute("INSERT INTO cloud_setup(id,scope,state,created,remote,nonce) VALUES(?,?,'running',?,?,?)",
                  (token, scope, time.time(), remote, nonce))
    store._write(insert)


def _claim(c, remote):
    digest = hashlib.sha256(remote.encode()).hexdigest()
    if c.execute("SELECT 1 FROM cloud_runs WHERE remote_id=? LIMIT 1", (remote,)).fetchone():
        raise Conflict("sessionUsed")
    if not c.execute("INSERT OR IGNORE INTO cloud_claims VALUES(?)", (digest,)).rowcount:
        raise Conflict("sessionUsed")


def _advance(store, token, previous, state, remote=None):
    def update(c):
        if remote:
            _claim(c, remote)
        if not c.execute("UPDATE cloud_setup SET state=?,remote=COALESCE(?,remote) "
                         "WHERE id=? AND state=? AND sid IS NULL AND created>?",
                         (state, remote, token, previous, time.time() - SETUP_TTL)).rowcount:
            raise Conflict("setupExpired")
    store._write(update)


def _matches(answer, scope, nonce):
    expected = ["JAVIS_" + nonce, scope["repo"], scope["sha"]]
    return answer.strip().strip("`").casefold().split() == [x.casefold() for x in expected]


async def _test(binary, flag, scope, remote, nonce):
    from cloud_process import process
    # Do not include the expected git values, chat text, tokens or files in this check.
    prompt = ("Use your shell tool now for a read-only Git check in the project checkout. "
              "Run git rev-parse HEAD and git rev-parse --show-toplevel. Determine the GitHub "
              "owner/repository from the checkout path /workspace/owner/repository or from "
              "the Git origin (extract just owner/repository locally, omit .git). "
              "Do not print credentials or URLs, read source files, change files or contact the network. "
              "Reply with one plain line containing the actual values in this format: "
              f"JAVIS_{nonce} owner/repository full-40-character-HEAD-hash. "
              "If no shell is available reply NO_SHELL. If there is no checkout reply NO_PROJECT.")
    env = policy.profile(scope["provider"], scope["account"], dashboard=True)
    with tempfile.TemporaryDirectory(prefix="javis-check-") as cwd:
        env.update(HOME=cwd, USERPROFILE=cwd, GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1")
        if remote:
            code, out, _ = await process(claude.follow_up(binary, remote), env, cwd, prompt)
            if code or claude.receipt(out, remote)[0] != remote:
                raise Conflict("unknown")
            return None

        # Codex 0.179 infers the Cloud project from origin when --env is omitted.
        await asyncio.to_thread(codex.context, cwd, "https://github.com/" + scope["repo"] + ".git")
        parser = codex.Codex(None)

        async def feed(chunk):
            parser.feed(chunk)

        argv = codex.command(binary, flag, "", scope["model"], None)
        code, _, err = await process(argv, env, cwd, prompt, feed)
        parser.feed(b"\n")
        parser.diagnostic(err)
        status, answer = parser.result(code)
        if status != "completed" or not parser.remote:
            raise Conflict("providerCheck")
        if answer.strip().upper() in ("NO_PROJECT", "NO_SHELL", "UNAVAILABLE"):
            raise Conflict("providerCheck")
        if not _matches(answer, scope, nonce):
            raise Conflict("wrongCheckout")
        return parser.remote


async def handle(store, data):
    if any(not isinstance(data.get(k, ""), str) or len(data.get(k, "")) > 512 for k in
           ("action", "provider", "account", "model", "repo", "branch", "ticket", "link", "reply", "revision")):
        raise Conflict("scope")
    action, token = data.get("action"), data.get("ticket", "")
    if action not in ("check", "start", "confirm", "forget"):
        raise Conflict("scope")
    row = await asyncio.to_thread(_load, store, token)
    if row.get("sid"):
        raise Conflict("locked")
    if action == "forget":
        await asyncio.to_thread(store._write, lambda c: c.execute(
            "DELETE FROM cloud_setup WHERE id=? AND sid IS NULL AND state!='running'", (token,)))
        return {"ok": True, "state": "off"}
    async with _slots:
        scope, binary, flag = await asyncio.to_thread(_scope, data)
        encoded = json.dumps(scope, sort_keys=True)
        revision = hashlib.sha256(encoded.encode()).hexdigest()
        if row and row["scope"] != encoded:
            raise Conflict("stale")
        if action == "check":
            return dict(ok=True, state=row.get("state", "available"), revision=revision)
        if action == "confirm":
            if row.get("state") != "waiting" or not _matches(data.get("reply", ""), scope, row["nonce"]):
                raise Conflict("wrongReply")
            await asyncio.to_thread(_advance, store, token, "waiting", "ready")
            return dict(ok=True, state="ready")
        if data.get("allow") is not True or data.get("revision") != revision:
            raise Conflict("stale")
        if row:
            return dict(ok=True, state=row["state"])
        remote = None
        if scope["provider"] == "anthropic-cli":
            match = claude.LINK.fullmatch(data.get("link", "").strip().rstrip("/"))
            if not match:
                raise Conflict("badLink")
            remote = match[1]
        nonce = secrets.token_hex(8)
        await asyncio.to_thread(_reserve, store, token, encoded, remote, nonce)
        try:
            thread = await asyncio.wait_for(_test(binary, flag, scope, remote, nonce), timeout=110)
            current, _, _ = await asyncio.to_thread(_scope, data)
            if current != scope:
                raise Conflict("stale")
            state = "ready" if thread else "waiting"
            await asyncio.to_thread(_advance, store, token, "running", state, thread)
            return dict(ok=True, state=state)
        except BaseException as exc:
            await asyncio.to_thread(_advance, store, token, "running", "unknown")
            if isinstance(exc, (OSError, ValueError, asyncio.TimeoutError, subprocess.SubprocessError)):
                raise Conflict("unknown") from None
            raise
