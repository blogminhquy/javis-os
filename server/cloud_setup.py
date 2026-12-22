"""Chats connected by the first Cloud setup (0.782.0 to 0.786.x). New chats no longer create these rows: Codex runs
without a check beforehand and Claude Code opens on claude.ai/code (cloud_policy.mode). A chat that already claimed its
row keeps the provider session stored in it, so it can go on."""
import json
import re

import cloud_policy as policy
import github_repos as repos
from cloud_store import Conflict


def _load(store, token):
    if not store or not re.fullmatch("[a-f0-9]{32}", token):
        raise Conflict("setupExpired")
    rows = store._read("SELECT * FROM cloud_setup WHERE id=? AND sid IS NOT NULL", (token,))
    return dict(rows[0]) if rows else {}


def resolve(store, bound, provider, account, model, repo, ref, sha, sid, repo_id):
    row = _load(store, bound[3:])
    if row.get("state") != "ready" or row["sid"] != sid:
        raise Conflict("setupExpired")
    s = json.loads(row["scope"])
    if (provider, account, model, repo, ref) != tuple(s[k] for k in ("provider", "account", "model", "repo", "ref")):
        raise Conflict("stale")
    if repos.user_id() != s["github_id"] or (repo_id is not None and repo_id != s["repo_id"]):
        raise Conflict("repo")
    if sha and sha != s["sha"]:
        raise Conflict("ref_changed")
    # The CLI updates itself every few days. The account must be the same one, the version need not be.
    binary, _, flag, principal = policy.dashboard_check(provider, model, account)
    if principal != s["principal"]:
        raise Conflict("account")
    return binary, flag, bound, principal


def session(store, bound, sid):
    row = _load(store, bound[3:])
    if row.get("sid") != sid or row.get("state") != "ready" or not row.get("remote"):
        raise Conflict("unverified")
    return row["remote"]
