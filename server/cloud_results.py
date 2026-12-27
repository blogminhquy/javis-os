"""GitHub evidence for remote runs. Never register a Local shipping or merge job."""
import re
import threading
import time

import github_repos
import github_work
from cloud_store import Conflict, Execution

_guard = threading.Lock()


def validate(pr, b, branch, sha):
    head, base = pr.get("head") or {}, pr.get("base") or {}
    if (any((part.get("repo") or {}).get("id") != b["repo_id"] for part in (head, base))
            or head.get("ref") != branch or head.get("sha") != sha or base.get("ref") != b["base_ref"]):
        raise Conflict("ref_changed")


def inspect(gh, b, branch, sha, create=False):
    name = b["full_name"]
    branch = github_repos.norm_branch(branch)
    if (gh.repo(name).get("id") != b["repo_id"] or branch == b["base_ref"]
            or not re.fullmatch("[0-9a-f]{40}", sha) or gh.branch_sha(name, branch) != sha):
        raise Conflict("ref_changed")
    compare = gh.get(f"/repos/{name}/compare/{b['base_sha']}...{sha}", params={"per_page": 1})
    if compare.get("status") != "ahead":
        raise Conflict("ref_changed")
    pr = gh.find_pull(name, branch)
    if pr and pr.get("state") == "closed" and (pr.get("head") or {}).get("sha") != sha:
        pr = None  # That pull request is over. The work pushed after it needs one of its own.
    if not pr and create:
        if gh.branch_sha(name, branch) != sha:
            raise Conflict("ref_changed")
        pr = gh.create_pull(name, branch, b["base_ref"], "Review " + branch, "", draft=True)
    if pr:
        validate(pr, b, branch, sha)
    items = github_work.normalize_runs(gh.check_runs(name, sha), gh.statuses(name, sha))
    ci = github_work.aggregate(items, gh.required_checks(name, b["base_ref"]))
    return dict(branch=branch, head_sha=sha, pr=pr and int(pr["number"]), ci=ci)


def track(db, rid, branch):
    """The branch Codex says it pushed. Believed only once GitHub shows it ahead of the starting commit."""
    b = db.get()
    branch = github_repos.norm_branch(branch)
    if branch == b["base_ref"]:
        raise Conflict("ref_changed")
    return update(db, rid, branch, github_repos.client().branch_sha(b["full_name"], branch), moved=True)


def remember(db, rid, branch):
    """GitHub could not be asked about this branch now. Kept without a commit, `poll` looks again."""
    branch = github_repos.norm_branch(branch)
    db.record(rid, "github", {"branch": branch, "head_sha": None, "pr": None, "ci": None}, source="github",
              branch=branch, head_sha=None, pr=None, ci=None)


def update(db, rid, branch, sha, create=False, *, moved=False):
    with _guard:
        b = db.get()
        rows = db.store._read("SELECT * FROM cloud_runs WHERE binding_id=? AND run_id=?",
                              (b.get("binding_id"), rid))
        if (not rows or not rows[0]["remote_id"] or b["effective_target"] != "cloud"
                or github_repos.user_id() != b["github_id"]):
            raise Conflict("scope")
        row = dict(rows[0])
        if row["head_sha"] and not moved and (row["head_sha"], row["branch"]) != (sha, branch):
            raise Conflict("ref_changed")
        if create and (not row["head_sha"] or row["pr"]):
            raise Conflict("stale")
        data = inspect(github_repos.client(), b, branch, sha, create)
        if row["pr"] and row["branch"] == branch and row["pr"] != data["pr"] and not moved:
            raise Conflict("ref_changed")
        if any(row[k] != v for k, v in data.items()):
            db.record(rid, "github", data, source="github", **data)
        return data


def poll(store):
    from github_api import GitHubError
    rows = store._read("SELECT r.*,b.brain FROM cloud_runs r JOIN cloud_bindings b USING(binding_id) "
                       "WHERE (ci IN ('running','none') OR branch IS NOT NULL AND head_sha IS NULL) "
                       "AND created_at>? AND updated_at<? "
                       "ORDER BY updated_at LIMIT 4", (time.time()-86400, time.time()-90))
    for row in rows:
        db = Execution(store, row["sid"], row["brain"])
        try:
            if not row["head_sha"]:
                track(db, row["run_id"], row["branch"])
                continue
            update(db, row["run_id"], row["branch"], row["head_sha"])
        except Conflict:
            if not row["head_sha"]:  # GitHub has no such work.
                db.record(row["run_id"], "github", {"branch": None}, source="github", branch=None)
                continue
            db.record(row["run_id"], "github", {"ci": "stale"}, source="github", ci="stale")
        except (GitHubError, github_repos.RepoError):
            pass  # No retries of writes. The watcher may repeat a read later.
        store._write(lambda c, row=row: c.execute("UPDATE cloud_runs SET updated_at=? WHERE run_id=?",
                                         (time.time(), row["run_id"])))


def environment(gh, pick):
    """A setup fingerprint, never fetch .env values or execute manifest scripts."""
    import hashlib
    files = gh.get(f"/repos/{pick['full_name']}/git/trees/{pick['base_sha']}")
    if files.get("truncated"):
        raise Conflict("repo")
    manifests = {"package.json": "node", "pyproject.toml": "python", "requirements.txt": "python",
                 "go.mod": "go", "Cargo.toml": "rust", "composer.json": "php"}
    tracked = set(manifests) | {"AGENTS.md", "CLAUDE.md", ".env.example", ".nvmrc", ".python-version",
                                "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lock",
                                "uv.lock", "poetry.lock", "Cargo.lock", "go.sum", "composer.lock"}
    found = {f["path"]: f["sha"] for f in files.get("tree", []) if f.get("path") in tracked}
    runtime = sorted({v for k, v in manifests.items() if k in found})
    fingerprint = hashlib.sha256(str(sorted(found.items())).encode()).hexdigest()
    return {"runtime": runtime, "inputs": sorted(found), "fingerprint": fingerprint}


def remember_setup(db, pick):
    """Only an explicitly verified, matching environment recipe can enter the cache."""
    import json
    import os
    meta = environment(github_repos.client(), pick)
    environment_id = pick["env_ref"].split(":", 1)[0]
    key = [pick[k] for k in ("repo_id", "provider", "account_ref", "principal")]
    key.extend([environment_id, meta["runtime"], meta["fingerprint"]])
    identifier = json.dumps(key, sort_keys=True)
    rows = db.store._read("SELECT recipe FROM cloud_recipes WHERE id=?", (identifier,))
    if rows:
        return rows[0]["recipe"]
    for record in json.loads(os.getenv("JAVIS_CLOUD_VERIFIED", "[]")):
        if (isinstance(record, dict) and record.get("env") == environment_id
                and record.get("provider") == pick["provider"] and record.get("account") == pick["account_ref"]
                and record.get("repo") == pick["full_name"] and record.get("fingerprint") == meta["fingerprint"]
                and record.get("principal") == pick["principal"]
                and record.get("setup_passed") is True):
            name = record.get("recipe")
            if isinstance(name, str) and re.fullmatch("[a-zA-Z0-9_.-]{1,64}", name):
                db.store._write(lambda c, name=name: c.execute("INSERT OR IGNORE INTO cloud_recipes VALUES(?,?,?)",
                                                     (identifier, name, time.time())))
                return name
    return ""
