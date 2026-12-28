"""Claude Code queues text without returning a transcript."""
import json
import re

from cloud_store import Conflict

SESSION = r"(?:session|cse)_[a-zA-Z0-9_-]{1,160}"
LINK = re.compile(r"(?<![\w./])https://claude\.ai/code/(" + SESSION + r")(?=[?#\s]|$)")


class SendError(Conflict):
    """The message was not taken. `detail` is the provider's own sentence, without secrets."""
    def __init__(self, code, detail=""):
        super().__init__(code)
        self.detail = detail


def receipt(text, expected=""):
    if expected:
        try:
            data = json.loads(text)
        except ValueError:
            raise Conflict("unknown") from None
        if not isinstance(data, dict) or data.get("ok") is not True:
            raise Conflict("failed" if isinstance(data, dict) and data.get("ok") is False else "unknown")
        if data.get("session_id") != expected:
            raise Conflict("unknown")
        text = str(data.get("url") or "")
    match = LINK.search(text.strip())
    if not match or (expected and match[1] != expected):
        raise Conflict("unknown")
    rid = match[1]
    stated = re.search(r"Session ID:\s*(" + SESSION + ")", text)
    if stated and stated[1] != rid:
        raise Conflict("unknown")
    return rid, "https://claude.ai/code/" + rid


def create(binary, env, model, ref):
    # Non-interactive creation is only available on a self-hosted pool.
    if not re.fullmatch(r"ccpool_[a-zA-Z0-9_-]{1,150}", env):
        raise Conflict("unverified")
    args = [binary, "-p", "Wait for the next message. Do not change files or run commands.",
            "--environment", env, "--ref", ref, "--output-format", "json"]
    if model:
        args += ["--model", model]
    return args


def created(text, pool):
    try:
        data = json.loads(text)
    except ValueError:
        raise Conflict("unknown") from None
    if not isinstance(data, dict) or data.get("pool_id") != pool:
        raise Conflict("unknown")
    remote = data.get("session_id")
    if not isinstance(remote, str) or not re.fullmatch(SESSION, remote):
        raise Conflict("unknown")
    return receipt(text, remote)


def follow_up(binary, remote):
    if not re.fullmatch(SESSION, remote):
        raise Conflict("missing_session")
    return [binary, "-p", "--cloud", remote, "--output-format", "json"]


def context(cwd, pick):
    """Fetch a single commit, no checkout, blobs, tags, submodules or setup."""
    import github_repos as repos
    name, ref = pick["full_name"], pick["base_ref"]
    origin = repos.client().repo(name).get("clone_url")
    if origin != "https://github.com/" + name + ".git":
        raise Conflict("repo")
    repos.git(["init", "-q", "--template=", "-b", ref], cwd)
    repos.git(["remote", "add", "origin", origin], cwd)
    repos.git(["fetch", "--no-tags", "--no-recurse-submodules", "--filter=tree:0", "--depth=1",
               "origin", "refs/heads/" + ref], cwd, auth=True, origin=origin, timeout=45)
    sha = repos.git_out(["rev-parse", "FETCH_HEAD"], cwd).strip()
    if sha != pick["base_sha"] or repos.git_out(["remote", "get-url", "origin"], cwd).strip() != origin:
        raise Conflict("ref_changed")
    repos.git(["update-ref", "refs/heads/" + ref, sha], cwd)
    if repos.git_out(["branch", "--show-current"], cwd).strip() != ref:
        raise Conflict("ref_changed")
