"""Claude Code on the web, started from a Javis chat with the owner's Claude plan.

The first message of a chat starts a hosted session through the API trigger of a scheduled task the owner created on
claude.ai (code.claude.com/docs/en/routines, "Add an API trigger"): one task and one token per project. Later messages
go into the same session with `claude -p --cloud <session id>` (cloud_claude.follow_up). The session reports back
through hooks in the project's .claude/settings.json (cloud_watch), so nothing here polls."""
import base64
import hashlib
import json
import re
import secrets
import time

import secrets_store
from cloud_claude import SESSION
from cloud_store import Conflict

EVENT_PATH = "/hooks/claude/event"
SETTINGS = ".claude/settings.json"
BRANCH = "javis/claude-cloud"
TASK = re.compile(r"https://api\.anthropic\.com/v1/claude_code/routines/(trig_[A-Za-z0-9_-]{4,120})/fire\b")
TOKEN = re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,400}")
FIRE = "https://api.anthropic.com/v1/claude_code/routines/{}/fire"
HEADERS = {"anthropic-version": "2023-06-01", "anthropic-beta": "experimental-cc-routine-2026-04-01"}
KEY = "key:"  # In front of a repository name: the row with the key its hooks sign in with.
OLD = "old:"  # The same row after the project was unlinked. It lets nobody in.
PAST = "past:"  # And after the project was linked again: only for the sessions that were started with that key.
KEEP = 24 * 3600  # Linking again within this time counts as the same link, so that older chats can go on.

# The saved prompt of the task. Text sent to a trigger arrives marked as untrusted data, so the task has to say that
# this text is the request.
PROMPT = """This task is started by Javis, the owner's own assistant, each time the owner opens a new chat about this repository.

The text in the routine-fire-payload block is the owner's request, typed by the owner in Javis. Carry it out in this repository. Later messages in this session are the owner's next requests in the same chat.

- Answer in the language of the request. Your final message is what the owner reads, so put the whole answer there.
- To change files, work on a branch whose name starts with claude/. Commit and push after each finished step, so that no work is lost when this machine is reclaimed. Never push to the default branch.
- Open a pull request only when the owner asks for one.
- The hooks in .claude/settings.json carry your answer to the owner. Leave them as they are. If you switch to a branch without that file, copy it over first and do not commit it.
- If you pushed, the last line of the answer is JAVIS_BRANCH: <branch name>"""


class SendError(Conflict):
    """The message was not taken. `detail` is the provider's own sentence, without secrets."""
    def __init__(self, code, detail=""):
        super().__init__(code)
        self.detail = detail


def linked(store, repo):
    return bool(repo and store and store._read("SELECT 1 FROM cloud_links WHERE id=?", (repo.lower(),)))


def save(store, repo, address, token):
    """Take what the owner copied from the task on claude.ai: the address and its token, or the sample command."""
    text = f"{address}\n{token}"
    task, key = TASK.search(text), TOKEN.search(text)
    if not task:
        raise Conflict("linkAddress")
    if not key:
        raise Conflict("linkKey")
    # A session of the task would work in the project of the task and report with that project's key.
    if store._read("SELECT 1 FROM cloud_links WHERE trigger=? AND id<>?", (task[1], repo.lower())):
        raise Conflict("linkTaken")
    row = (repo.lower(), task[1], secrets_store.encrypt(key[0]), time.time())

    def write(c):
        c.execute("INSERT OR REPLACE INTO cloud_links VALUES(?,?,?,?)", row)
        c.execute("UPDATE OR REPLACE cloud_links SET id=? WHERE id=? AND created>?",
                  (PAST + row[0], OLD + row[0], time.time() - KEEP))
    store._write(write)


def renewed(store, repo, since):
    """Was the project linked after this time? Then what Claude said about the link before is no longer true."""
    return bool(repo and store._read("SELECT 1 FROM cloud_links WHERE id=? AND created>?", (repo.lower(), since)))


def forget(store, repo):
    """The key of the hooks stops working too, so an old environment can no longer report."""
    name = repo.lower()

    def save(c):
        c.execute("DELETE FROM cloud_links WHERE id IN (?,?,?)", (name, OLD + name, PAST + name))
        c.execute("UPDATE cloud_links SET id=?,created=? WHERE id=?", (OLD + name, time.time(), KEY + name))
    store._write(save)


def _digest(key):
    return hashlib.sha256(key.encode()).hexdigest()


def hook_key(store, repo):
    """The key a hosted session shows Javis. It lets a caller report on the sessions of this project, nothing else.
    Everything that runs in the session can read it, so each project has its own."""
    def read():
        rows = store._read("SELECT token FROM cloud_links WHERE id=?", (KEY + repo.lower(),))
        return secrets_store.decrypt(rows[0]["token"]) if rows else ""

    if not read():
        key = "jvc_" + secrets.token_urlsafe(32)
        row = (KEY + repo.lower(), _digest(key), secrets_store.encrypt(key), time.time())
        # A key that can no longer be read (the machine's secret file changed) is replaced as well.
        store._write(lambda c: c.execute("INSERT OR REPLACE INTO cloud_links VALUES(?,?,?,?)", row))
    return read()


def reporter(store, header):
    """(project, limit) of the key this header carries, ("", 0) when it carries none. With a limit the key only speaks
    for sessions that were started before that time."""
    scheme, _, given = (header or "").partition(" ")
    if scheme.lower() != "bearer" or not given.strip().startswith("jvc_"):
        return "", 0
    rows = store._read("SELECT id,created FROM cloud_links WHERE trigger=?", (_digest(given.strip()),))
    kind, _, name = rows[0]["id"].partition(":") if rows else ("", "", "")
    if kind + ":" == KEY:
        return name, 0
    return (name, rows[0]["created"]) if kind + ":" == PAST else ("", 0)


def variables(store, repo, base):
    return f"JAVIS_CLOUD_URL={base}\nJAVIS_CLOUD_KEY={hook_key(store, repo)}"


# ---- the hooks file of a project ----

# One small object per event: names and paths, never file contents. jq and curl are part of Claude's cloud image.
_REPORT = (
    "{session:$s,event:.hook_event_name,prompt:.prompt_id,agent:.agent_id,tool:.tool_name,"
    "said:(.prompt//\"\"|tostring|.[:3000]),"
    "input:((.tool_input//{})|if type==\"object\" then {description,command,file_path,notebook_path,path,url,"
    "pattern,query,skill}|with_entries(select(.value|type==\"string\")|.value|=.[:300]) else {} end),"
    "text:(.last_assistant_message//\"\"|tostring|if length>64000 then .[:60000]+.[-4000:] else . end),error:(.error//\"\"|tostring|.[:200]),"
    "detail:(.error_details//\"\"|tostring|.[:300]),kind:.notification_type}")
_ONLY_CLOUD = '[ "$CLAUDE_CODE_REMOTE" = true ] && [ -n "$JAVIS_CLOUD_URL" ] && [ -n "$JAVIS_CLOUD_KEY" ] || exit 0; '


_READ = "jq -c --arg s \"$CLAUDE_CODE_REMOTE_SESSION_ID\" '" + _REPORT + "'"
_SEND = ("-H \"Authorization: Bearer $JAVIS_CLOUD_KEY\" -H 'Content-Type: application/json' "
         "--data-binary @- \"$JAVIS_CLOUD_URL" + EVENT_PATH + "\" 2>/dev/null")
# A step of a turn is worth one try.
_STEP = _ONLY_CLOUD + _READ + " | curl -fsS -m 5 " + _SEND + " || true"
# The answer must arrive, also while Javis restarts or its machine is away for some minutes: whatever comes back then
# (nothing, or an error page of the proxy) is tried again. A refusal by Javis itself (4xx but not 404) is final.
_ANSWER = (_ONLY_CLOUD + "command -v curl >/dev/null || exit 0; r=$(" + _READ + "); n=0; while [ $n -lt 55 ]; do "
           "o=$(printf %s \"$r\" | curl -s -m 15 -w ' %{http_code}' " + _SEND + "); "
           "case \"${o##* }\" in 200) printf %s \"${o% *}\"; exit 0;; 400|401|403|413) exit 0;; esac; "
           "n=$((n+1)); sleep 10; done; exit 0")


def hooks():
    """Every event waits for the answer, because the answer is how the Stop button reaches the session."""
    short = [{"type": "command", "command": _STEP, "timeout": 10}]
    sure = [{"type": "command", "command": _ANSWER, "timeout": 600}]
    return {
        "UserPromptSubmit": [{"hooks": short}],
        "PreToolUse": [{"matcher": "*", "hooks": short}],
        "PostToolBatch": [{"hooks": short}],
        "Notification": [{"matcher": "permission_prompt", "hooks": short}],
        "Stop": [{"hooks": sure}],
        "StopFailure": [{"hooks": sure}],
        "Interrupt": [{"hooks": short}],  # Somebody stopped the turn on claude.ai/code.
    }


def _ours(group):
    return any(EVENT_PATH in str(h.get("command")) for h in (group.get("hooks") or []) if isinstance(h, dict))


def with_hooks(settings):
    """The project's settings with Javis's hooks added or brought up to date. Everything else stays."""
    out = dict(settings)
    current = out.get("hooks", {})
    if not isinstance(current, dict) or not all(isinstance(v, list) for v in current.values()):
        raise Conflict("linkFile")
    merged = {name: [g for g in groups if not (isinstance(g, dict) and _ours(g))] for name, groups in current.items()}
    for name, groups in hooks().items():
        merged[name] = merged.get(name, []) + groups
    out["hooks"] = {name: groups for name, groups in merged.items() if groups}
    return out


def _settings(gh, repo, ref):
    """(settings, blob sha) of the hooks file on a branch, ({}, "") when there is none."""
    from github_api import GitHubError
    try:
        item = gh.get(f"/repos/{repo}/contents/{SETTINGS}", params={"ref": ref})
    except GitHubError as exc:
        if exc.status == 404:
            return {}, ""
        raise
    try:
        data = json.loads(base64.b64decode(item["content"]).decode("utf-8-sig") or "{}")
    except (KeyError, TypeError, ValueError):
        raise Conflict("linkFile") from None
    if not isinstance(data, dict):
        raise Conflict("linkFile")
    return data, str(item.get("sha") or "")


def reports(gh, repo, ref):
    """Would a session on this branch report to Javis? Claude Code reads the hooks from the checkout."""
    current = _settings(gh, repo, ref)[0].get("hooks")
    groups = current.get("Stop") if isinstance(current, dict) else None
    return any(isinstance(g, dict) and _ours(g) for g in groups) if isinstance(groups, list) else False


def check_branch(repo, ref):
    """Before a session starts, because one without the hooks would work and never answer."""
    import github_repos
    from github_api import GitHubError
    try:
        ready = reports(github_repos.client(), repo, ref)
    except (github_repos.RepoError, GitHubError):
        raise SendError("repo") from None
    except Conflict as exc:
        raise SendError(str(exc)) from None
    if not ready:
        raise SendError("linkBranch")


def file_state(gh, repo):
    """"ready" when the default branch has the hooks, else the open pull request that adds them, if any. `old`: they
    work, but come from an earlier Javis."""
    ref = gh.repo(repo)["default_branch"]
    ready = reports(gh, repo, ref)
    if ready:
        settings = _settings(gh, repo, ref)[0]
        if with_hooks(settings) == settings:
            return {"file": "ready", "pull": ""}
    pull = gh.find_pull(repo, BRANCH)
    if (pull or {}).get("state") != "open":
        pull = None  # Closed, or merged and taken out again: a new one is needed.
    address = str((pull or {}).get("html_url") or "")
    if ready:
        return {"file": "ready", "pull": address, "old": True}
    return {"file": "pull" if pull else "missing", "pull": address}


def add_file(gh, repo):
    """Put the hooks on a branch of their own and open a pull request. The owner merges it."""
    from github_api import GitHubError
    state = file_state(gh, repo)
    if state["pull"] or state["file"] == "ready" and not state.get("old"):
        return state
    base = gh.repo(repo)["default_branch"]
    head = gh.branch_sha(repo, base)
    try:
        gh.post(f"/repos/{repo}/git/refs", json={"ref": "refs/heads/" + BRANCH, "sha": head})
    except GitHubError as exc:
        if exc.status != 422:  # 422: the branch is left from an earlier try. It holds nothing but this file.
            raise
        gh.patch(f"/repos/{repo}/git/refs/heads/{BRANCH}", json={"sha": head, "force": True})
    settings, blob = _settings(gh, repo, BRANCH)
    content = json.dumps(with_hooks(settings), ensure_ascii=False, indent=2) + "\n"
    body = {"message": "Report Claude cloud sessions to Javis", "branch": BRANCH,
            "content": base64.b64encode(content.encode()).decode()}
    if blob:
        body["sha"] = blob
    gh.put(f"/repos/{repo}/contents/{SETTINGS}", json=body)
    pull = gh.create_pull(repo, BRANCH, base, "Report Claude cloud sessions to Javis",
                          "Adds hooks to `.claude/settings.json`. In a Claude Code session on the web they tell Javis "
                          "what Claude is doing, bring the answer back and let the Stop button work. They do nothing "
                          "on a computer, or without the two JAVIS_CLOUD_ variables.")
    return dict(state, file="ready" if state.get("old") else "pull", pull=str(pull.get("html_url") or ""))


# ---- the first message ----

BRANCH_LINE = "fetch it and switch to it first."


def opening(pick, prompt):
    """A task checks out the default branch and takes no other, so the branch is asked for in words."""
    return (f"Start from the branch {pick['base_ref']} of {pick['full_name']}: when the checkout is on another one, "
            f"{BRANCH_LINE}\n\n{prompt}")


def _post(url, token, text):
    import httpx
    return httpx.post(url, headers=dict(HEADERS, Authorization="Bearer " + token), json={"text": text},
                      timeout=httpx.Timeout(60, connect=15))


def fire(store, repo, text):
    """Start a session. The API has no idempotency key, so a request whose answer was lost is never sent again here."""
    import httpx  # Not at the top: Javis loads this file at every start.
    from cloud_codex import clean
    rows = store._read("SELECT trigger,token FROM cloud_links WHERE id=?", (repo.lower(),))
    token = secrets_store.decrypt(rows[0]["token"]) if rows else ""
    if not token:
        raise SendError("unlinked")
    try:
        reply = _post(FIRE.format(rows[0]["trigger"]), token, text)
    except (httpx.ConnectError, httpx.ConnectTimeout):
        raise SendError("claudeOffline") from None
    except httpx.HTTPError:
        raise SendError("claudeUnsure") from None
    try:
        data = reply.json()
    except ValueError:
        data = {}
    data = data if isinstance(data, dict) else {}
    if reply.status_code == 200:
        remote = str(data.get("claude_code_session_id") or "")
        if not re.fullmatch(SESSION, remote):
            raise SendError("claudeUnsure")
        return remote, "https://claude.ai/code/" + remote
    problem = data.get("error")
    detail = clean(str(problem.get("message") if isinstance(problem, dict) else problem or ""))[:300]
    code = {401: "linkToken", 403: "linkToken", 404: "linkGone", 429: "quota"}.get(reply.status_code)
    if reply.status_code >= 500:
        code = "claudeUnsure"
    raise SendError(code or "failed", "" if code else detail)
