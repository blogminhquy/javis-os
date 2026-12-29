"""Claude Code on the web, started and read with the Claude login of this machine. Nothing to set up per project.

The CLI opens a hosted session only from a terminal. Its RemoteTrigger tool can: it creates, fills and runs the cloud
scheduled tasks of claude.ai. `claude mcp serve` hands that tool to other programs, so no model runs here and nothing
counts against the plan. Javis keeps one task per project and account, without a schedule. For a new chat it writes the
message into the task and runs it once, which opens a session. Later messages go in with `claude -p --cloud`
(`queue`). That command takes no image, so a later message with images goes through a second task, one that is
made for this session. The session's log tells what Claude does and when the turn ends.

The log cuts long texts and drops the line breaks. So the answer itself is read from the conversation that
`claude --teleport` copies to this machine, together with a command that needs no model.

Until 2026-12-28 a project could also be linked by hand: a task of the owner opened its sessions, and hooks in the project
reported to Javis. Those chats go on here (`_since`), and no new one begins that way."""
import asyncio
import base64
import calendar
import contextlib
import json
import logging
import os
import re
import shutil
import tempfile
import time
import uuid
from pathlib import Path

import cloud_claude
import winproc
from cloud_claude import SESSION, SendError
from cloud_codex import clean, reopens
from cloud_codex import answer as tidy
from cloud_store import Conflict

VIA = "task"  # In the `turn` event of a chat that is read this way.
CALL_LIMIT = 60  # seconds for one request
LINE = 32 * 1024 * 1024  # one reply is one line
PAGES = 10  # of the log, 200 events each
TURN_LIMIT = 6 * 3600
START_LIMIT, QUIET_LIMIT, STOP_LIMIT = 600, 1800, 300  # seconds without a new line in the log
PACE = ((120, 3), (900, 6), (TURN_LIMIT, 15))  # (seconds since the start, seconds between two looks)
RETRIES = 5  # looks at the log that fail for the same reason
# After the result of a turn that got more messages, or a Stop: seconds until a turn of their own would show in the log
# (there is none when Claude read them in time), and for one that is still on its way or being answered.
SETTLE, ARRIVE = 5, 60

RULES = """This session was started by Javis, the owner's own assistant, from a chat about the repository {repo}. Every user message is typed by the owner in that chat.

- Work from the branch {ref}. The checkout can be a detached HEAD at its newest commit.
- Answer in the language of the request. The owner reads only the final message of each turn. Put the whole answer there, and any question you have, in plain words.
- This is a chat, not a scheduled run: write no routine summary.
- Finish the work before you answer. Wait for every command and helper you started, because nobody reads a message that comes later on its own.
- To change files, work on a branch whose name starts with claude/. Commit and push after each finished step, so that no work is lost when this machine is reclaimed. Never push to the default branch.
- Open a pull request only when the owner asks for one. Do not watch a pull request or its checks after the answer and do not offer to. This session can be subscribed to a new pull request by itself: call unsubscribe_pr_activity right after you open one, before you answer. When the owner wants to know about the checks, wait for them before you answer.
- The owner can merge your pull request between two messages. Before you change files again, look at it: when it is merged, start a new branch from the newest {ref}.
- If you pushed, the last line of the answer is JAVIS_BRANCH: <branch name>"""

# A question box there would wait for ever. A pull request it watches starts turns that no chat shows.
DENIED = ("AskUserQuestion", "ExitPlanMode", "mcp__claude-code-remote__subscribe_pr_activity")

# Goes with the first message into a session of a linked project, which was never told so (see RULES).
FINISH = ("\n\n(Note from Javis: from now on finish all work before you answer, also what runs in the background. Nobody "
          "reads a message that comes later on its own.)")

STOP = ("The owner pressed Stop in Javis. Stop the current work now: end every command and helper that still runs, "
        "start nothing new and change nothing more. Reply with one short sentence and wait for the next message.")


# ---- the CLI as a tool server ----

class Lost(Exception):
    """No reply came, so nobody knows whether the request arrived."""


class Gone(SendError):
    """There is no such session any more."""


class Bridge:
    """One `claude mcp serve` for all chats of an account that are under way. It takes over 100 MB and most of a second
    to start, so it is neither kept for good nor started for each look at a log."""
    def __init__(self, binary, env):
        self.binary, self.env = binary, env
        self.users, self.count, self.proc, self.reader, self.folder, self.up = 0, 0, None, None, "", False
        self.waiting = {}
        self.starting = asyncio.Lock()

    async def _start(self):
        self.folder = self.folder or tempfile.mkdtemp(prefix="javis-exec-")
        self.waiting, env = {}, self.env
        if "CLAUDE_CONFIG_DIR" in env:  # Then HOME is the disposable directory of one chat (cloud_policy.native).
            env = dict(env, HOME=self.folder, USERPROFILE=self.folder)
        try:
            self.proc = await asyncio.create_subprocess_exec(
                self.binary, "mcp", "serve", stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL, env=env, cwd=self.folder, limit=LINE,
                start_new_session=os.name == "posix", **winproc.kwargs_no_window())
            self.reader, self.up = asyncio.create_task(self._read(self.proc, self.waiting)), True
            await self._ask("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                           "clientInfo": {"name": "javis", "version": "1"}})
            await self._write({"jsonrpc": "2.0", "method": "notifications/initialized"})
        except (OSError, Lost):
            self._kill()
            raise SendError("cli") from None

    async def _read(self, proc, waiting):
        try:
            while line := await proc.stdout.readline():
                try:
                    data = json.loads(line)
                except ValueError:
                    continue
                job = waiting.pop(data.get("id"), None) if isinstance(data, dict) else None
                if job and not job.done():
                    job.set_result(data)
        except (OSError, ValueError):
            pass
        finally:
            for job in waiting.values():
                if not job.done():
                    job.set_exception(Lost())
            waiting.clear()

    async def _write(self, data):
        try:
            self.proc.stdin.write(json.dumps(data).encode() + b"\n")
            await self.proc.stdin.drain()
        except (OSError, RuntimeError):
            raise Lost from None

    async def _ask(self, method, params):
        self.count += 1
        number, waiting = self.count, self.waiting
        job = waiting[number] = asyncio.get_running_loop().create_future()
        try:
            if self.reader.done():
                raise Lost
            await self._write({"jsonrpc": "2.0", "id": number, "method": method, "params": params})
            return await asyncio.wait_for(job, CALL_LIMIT)
        except asyncio.TimeoutError:
            self._kill()  # The next request starts a fresh one.
            raise Lost from None
        finally:
            waiting.pop(number, None)
            if job.done() and not job.cancelled():
                job.exception()  # Seen, also when the write failed first.

    async def call(self, action, **given):
        """(HTTP status, data, log text) of one RemoteTrigger request."""
        async with self.starting:
            if not self.up or self.proc.returncode is not None or self.reader.done():
                await self._start()
        reply = await self._ask("tools/call", {"name": "RemoteTrigger", "arguments": dict(given, action=action)})
        if "error" in reply:
            raise SendError("claudeTool")  # An old version, or a login that may not use the cloud.
        try:
            text = reply["result"]["content"][0]["text"]
        except (KeyError, IndexError, TypeError):
            raise Lost from None
        try:
            answer = json.loads(text)
            data = json.loads(answer.get("json") or "{}")
            return int(answer["status"]), data if isinstance(data, dict) else {}, str(answer.get("summary") or "")
        except (AttributeError, KeyError, TypeError, ValueError):
            # The CLI itself refused: signed out, switched off by an organization, no network.
            signed_out = re.search(r"/login|log ?in\b|authenticat", str(text), re.I)
            raise SendError("login" if signed_out else "failed",
                            "" if signed_out else clean(" ".join(str(text).split()))[:300]) from None

    def _kill(self):
        from cloud_process import kill
        self.up = False
        if self.proc is not None and self.proc.returncode is None:
            kill(self.proc)

    async def close(self):
        self._kill()
        if self.reader:
            self.reader.cancel()
            await asyncio.gather(self.reader, return_exceptions=True)
        if self.proc is not None:
            with contextlib.suppress(asyncio.TimeoutError):
                await asyncio.wait_for(self.proc.wait(), 3)
        await asyncio.to_thread(shutil.rmtree, self.folder, ignore_errors=True)


_bridges: dict[tuple, Bridge] = {}


@contextlib.asynccontextmanager
async def bridge(binary, env):
    key = (binary, env.get("CLAUDE_CONFIG_DIR") or env.get("HOME", ""))
    mine = _bridges.get(key) or _bridges.setdefault(key, Bridge(binary, env))
    mine.users += 1
    try:
        yield mine
    finally:
        mine.users -= 1
        if not mine.users:
            _bridges.pop(key, None)
            await mine.close()


def check(status, data):
    """Turn a refusal of the API into a code the dashboard has words for."""
    if status in (200, 201):
        return
    problem = data.get("error")
    problem = problem if isinstance(problem, dict) else {}
    text = str(problem.get("message") or "")
    if problem.get("sub_reason") == "repo_access_denied" or status == 403 and "access to a repository" in text:
        # The refusal names the page where the owner lets Claude into this repository.
        page = re.search(r"https://claude\.ai/customize/connectors/[\w./?=&%-]+", text)
        raise SendError("claudeRepo", page[0] if page else "")
    code = {401: "login", 429: "claudeLimit"}.get(status) or ("claudeOffline" if status >= 500 else "failed")
    raise SendError(code, clean(text)[:300] if code == "failed" else "")


# ---- what the CLI saves about a call ----

async def _transcript(process, argv, env, cwd):
    """The rows of the conversation this call leaves behind, which is removed again."""
    _, out, _ = await process(argv, env, cwd)
    try:
        name = str(uuid.UUID(json.loads(out)["session_id"]))
    except (KeyError, TypeError, ValueError):
        return []

    def read():
        rows, base = [], Path(env.get("CLAUDE_CONFIG_DIR") or Path(env.get("HOME") or Path.home(), ".claude"))
        for path in (base / "projects").glob(f"*/{name}.jsonl"):
            for line in path.read_text(encoding="utf-8").splitlines():
                with contextlib.suppress(ValueError):
                    row = json.loads(line)
                    if isinstance(row, dict) and isinstance(row.get("message"), dict):
                        rows.append(row)
            path.unlink(missing_ok=True)
            # The CLI names the folder after the directory of the call, which is a disposable one.
            if path.parent.name.endswith(re.sub(r"[^a-zA-Z0-9]", "-", Path(cwd).name)):
                shutil.rmtree(path.parent, ignore_errors=True)
        return rows
    return await asyncio.to_thread(read)


def _text(message):
    content = message.get("content")
    if isinstance(content, str):
        return content
    return "\n\n".join(str(b.get("text") or "") for b in content if isinstance(b, dict) and b.get("type") == "text"
                       ) if isinstance(content, list) else ""


_QUIET = ["--tools", "", "--strict-mcp-config", "--setting-sources", "", "--max-turns", "1", "--output-format", "json"]


# ---- the environment of a project ----

async def environments(process, binary, env, cwd):
    """[(id, name)] of the owner's cloud environments. The CLI looks them up for its /schedule command and says them to
    the model. There is no such model here, so the call ends at that point and costs nothing."""
    rows = await _transcript(process, [binary, "-p", "/schedule list", "--model", "none", *_QUIET], env, cwd)
    said = "\n".join(_text(r["message"]) for r in rows if r.get("type") == "user")
    return re.findall(r'(?m)^- id: (env_[\w-]+), kind: anthropic_cloud, name: "?(.*?)"?\s*$', said)


def _repo_of(task):
    try:
        source = task["job_config"]["ccr"]["session_context"]["sources"][0]["git_repository"]["url"]
        return source.removesuffix(".git").removeprefix("https://github.com/").lower()
    except (AttributeError, IndexError, KeyError, TypeError):
        return ""


def _environment_of(task):
    try:
        found = task["job_config"]["ccr"]["environment_id"]
        return found if re.fullmatch(r"env_[\w-]+", found) else ""
    except (KeyError, TypeError):
        return ""


# In the saved prompt of a task that was made to link a project by hand. The environment of such a task lets the hooks
# of the project report to Javis. When they cannot reach it, they hold back the end of each turn for ten minutes.
LINKED = "started by Javis, the owner's own assistant, each time the owner opens a new chat"


async def environment(api, process, binary, env, cwd, repo):
    """Where the first task of a project runs. Later the task itself tells, so the owner can change it on claude.ai."""
    status, data, _ = await api.call("list")
    check(status, data)
    tasks = [t for t in data.get("data") or [] if isinstance(t, dict)]
    linked = {_environment_of(t) for t in tasks if LINKED in json.dumps(t.get("job_config"), ensure_ascii=False)}

    def free(found):
        return next((e for e in found if e and e not in linked), "")
    same = [_environment_of(t) for t in tasks if _repo_of(t) == repo.lower()]
    if free(same):
        return free(same)

    def read():
        base = Path(env.get("CLAUDE_CONFIG_DIR") or Path(env.get("HOME") or Path.home(), ".claude"))
        return json.loads((base / "settings.json").read_text(encoding="utf-8"))["remote"]["defaultEnvironmentId"]
    chosen = ""
    with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
        chosen = await asyncio.to_thread(read)
        chosen = chosen if re.fullmatch(r"env_[\w-]+", chosen) else ""
    if free([chosen]):
        return chosen

    def plain(name):
        return re.sub(r"[\W_]+", "", name).lower()
    known = await environments(process, binary, env, cwd)
    named = [key for wanted in (plain(repo.partition("/")[2]), "default") for key, name in known if plain(name) == wanted]
    # The one of a link before a stranger's, which can hold the variables of another project.
    for found in (free(named), chosen, *named, *same, *(key for key, _ in known), *map(_environment_of, tasks)):
        if found:
            return found
    raise SendError("claudeSetup")


# ---- a new session ----

def body(pick, prompt, where, images=(), remote="", effort=""):
    """`images`: [(kind, bytes)]. `remote`: the runs go on in this session instead of a new one, which claude.ai
    accepts only when the task is made."""
    repo = pick["full_name"]
    context = {"sources": [{"git_repository": {"url": "https://github.com/" + repo,
                                               "revision": "refs/heads/" + pick["base_ref"]}}],
               "disallowed_tools": list(DENIED),
               "append_system_prompt": RULES.format(repo=repo, ref=pick["base_ref"])}
    if pick["model_id"]:
        context["model"] = pick["model_id"]
    if effort:
        context["effort_level"] = effort
    content = [{"type": "text", "text": prompt}, *(
        {"type": "image", "source": {"type": "base64", "media_type": "image/" + ("jpeg" if kind == "jpg" else kind),
                                     "data": base64.b64encode(raw).decode()}} for kind, raw in images)]
    message = {"uuid": str(uuid.uuid4()), "session_id": "", "type": "user", "parent_tool_use_id": None,
               "message": {"role": "user", "content": content if images else prompt}}
    title = " ".join(prompt.split())
    return {"name": f"Javis · {repo.partition('/')[2]} · {title[:50].strip()}", "enabled": True,
            "clear_mcp_connections": True,
            **({"persist_session": True, "persistent_session_id": remote} if remote else {}),
            "job_config": {"ccr": {"environment_id": where, "product_surface": "PRODUCT_SURFACE_CODE_REMOTE",
                                   "session_context": context, "events": [{"data": message}]}}}


_filling: dict[str, asyncio.Lock] = {}  # one chat at a time writes its message into a task and runs it


def _task_key(pick):
    return pick["principal"] + "/" + pick["full_name"].lower()


async def start(store, api, pick, prompt, stop, find, images=(), remote="", effort=""):
    """Open a session with this message, or take the message into the session `remote`. `find()` picks the environment
    of a first task. Returns the id of the session and the effort it took."""
    key = pick["principal"] + "/" + remote if remote else _task_key(pick)

    def known():
        rows = store._read("SELECT trigger FROM cloud_tasks WHERE id=?", (key,))
        return rows[0]["trigger"] if rows else ""

    def keep(trigger):
        store._write(lambda c: c.execute("INSERT OR REPLACE INTO cloud_tasks VALUES(?,?,?)",
                                         (key, trigger, time.time())))
    trigger = where = ""

    async def attempt(effort):
        """The reply of claude.ai. A 400 means that nothing began."""
        nonlocal trigger
        # A run uses whatever the task holds, so nothing may run unless the new message is in.
        filled = body(pick, prompt, where, images, remote, effort)
        try:
            status, data, _ = await (api.call("update", trigger_id=trigger, body=filled) if trigger
                                     else api.call("create", body=filled))
            if status == 400:
                return status, data
            check(status, data)
            made = data.get("trigger") if isinstance(data.get("trigger"), dict) else data
            trigger = trigger or str(made.get("id") or "")
            if not trigger:
                raise SendError("failed")
            await asyncio.to_thread(keep, trigger)
        except Lost:
            raise SendError("claudeOffline") from None  # Nothing ran yet.
        stop.check()
        try:
            status, data, _ = await api.call("run", trigger_id=trigger)
        except (Lost, SendError):
            raise SendError("claudeUnsure") from None  # Never run it again: the session may exist.
        if status >= 500:
            raise SendError("claudeUnsure")
        return status, data
    lock = _filling.setdefault(key, asyncio.Lock())
    async with lock:
        try:
            trigger = await asyncio.to_thread(known)
            if trigger:
                status, data, _ = await api.call("get", trigger_id=trigger)
                if status == 404:
                    trigger = ""  # The owner deleted it on claude.ai.
                else:
                    check(status, data)
                    where = _environment_of(data.get("trigger") or {})
            where = where or await find()
        except Lost:
            raise SendError("claudeOffline") from None
        stop.check()
        status, data = await attempt(effort)
        if status == 400 and effort:  # Not every model and organization has each effort. The message matters more.
            effort = ""
            status, data = await attempt(effort)
        check(status, data)
        if images:  # The session has them now. Left in the task, they would come along with every list of the tasks.
            with contextlib.suppress(Lost, SendError):
                await api.call("update", trigger_id=trigger, body=body(pick, prompt, where, (), remote))
        opened = str(data.get("session_id") or "")
        if not re.fullmatch(SESSION, opened) or remote and opened.partition("_")[2] != remote.partition("_")[2]:
            raise SendError("claudeUnsure")
        return "session_" + opened.partition("_")[2], effort


# ---- the log of a session ----

_ENTRY = re.compile(r"\[(\d{4}-\d\d-\d\dT[\d:]+)(\.\d+)?Z?\] (tool_use \S+|[\w\[\]]+): ?(.*)")
_EFFORT = re.compile(r"(?:<command-\w+>[^<]*</command-\w+>\s*)*(?:<command-name>)?/effort\b")
# What Claude Code replies to it.
_LEVEL = re.compile(r"(<local-command-\w+>\s*)?(?:Set effort level to|Effort level set to) \w")
_CUT = re.compile(r"\s*\u2026 \[\+\d+ chars\]\s*$")


def _plain(text):
    return " ".join(text.split())


def parse(text):
    """[(time, kind, text)], oldest first. One event is one line."""
    found = (_ENTRY.fullmatch(line) for line in text.split("\n"))
    return [(m[1] + (m[2] or ".").ljust(10, "0"), m[3], m[4]) for m in found if m]


async def log(api, remote, after="~"):
    """The lines after this time. Without one: the newest page."""
    lines, cursor = [], ""
    for _ in range(PAGES):
        status, data, text = await api.call("get_run_log", session_id="cse_" + remote.partition("_")[2],
                                            **({"cursor": cursor} if cursor else {}))
        if status in (404, 410):
            raise Gone("failed")
        check(status, data)
        page = parse(text)
        lines = page + lines
        cursor = data.get("next_cursor")
        if not isinstance(cursor, str) or not cursor or page and page[0][0] <= after:
            break
    return lines


def _step(kind, text):
    """A tool the way the chat shows it."""
    import tool_label
    try:
        given = json.loads(text)
    except ValueError:  # Cut in the middle.
        given = {}
        for name, value in re.findall(r'"(\w+)":"((?:[^"\\]|\\.)*)', text):
            with contextlib.suppress(ValueError):
                given.setdefault(name, json.loads(f'"{value}"'))
    given = ({k: _CUT.sub("\u2026", v)[:300] for k, v in given.items() if isinstance(v, str)}
             if isinstance(given, dict) else {})
    return {"tool": clean(kind.partition(" ")[2])[:80], "detail": clean(tool_label.chi_tiet({"input": given}))[:240]}


# Claude Code ends a turn like this, as a success, when a hook of the project refuses the message. Claude never saw it.
# The brackets hold the name or the command of the hook, which says nothing to the owner.
_BLOCKED = re.compile(r"(?:UserPrompt\w+ operation blocked|Operation stopped) by hook\b:? ?(?:\[.*?\]: ?)?"
                      r"(?P<why>.*?)(?: ?Original prompt: ?(?P<asked>.*))?\Z")


def ending(text, said):
    """(status, error, detail, answer) of a `result:` line. `said`: the last thing Claude wrote, which is cut later."""
    head, _, answer = text.partition(" \u2014 ")
    blocked = not said and _BLOCKED.match(_plain(answer))
    if blocked:
        why = clean(_CUT.sub("\u2026", blocked["why"]))[:300]
        empty = why == "No stderr output" or why.startswith("[") and "]" not in why  # Only the command, cut short.
        return "failed", "hookBlocked", "" if empty else why, ""
    if "is_error=true" not in head and head.startswith("success"):
        if _CUT.search(answer) and _plain(said).startswith(_plain(_CUT.sub("", answer))[:200]):
            answer = said
        return ("completed", None, "", answer.strip()) if answer.strip() else ("unknown", "silent", "", "")
    errors = re.search(r"errors=(\[.*\])", text)
    with contextlib.suppress(ValueError, TypeError):
        answer = " ".join(json.loads(errors[1])) if errors else answer
    low = answer.lower()
    code = ("noBranch" if "branch or commit was not found" in low else
            "quota" if re.search(r"(usage|session|weekly|rate) limit|hit your .*limit|credit balance", low) else
            "login" if re.search(r"/login|authenticat|oauth", low) else
            "chooseModel" if "model" in low and re.search(r"not (exist|found|available|have access)|issue with", low) else
            "failed")
    if "interrupt" in low or "interrupt" in head:
        return "canceled", None, "", ""  # Somebody stopped it on the page of Claude.
    detail = clean(answer.strip())[:300] if code == "failed" else ""
    if code == "quota" and "(" in answer:  # A time without its zone is on the clock of the hosted machine.
        detail = reopens(answer)
    return "failed", code, detail, ""


def _aside(text, due=False):
    """Is this `result:` line the reply to `/effort`? The command runs without the model, so it takes no turns. `due`:
    this turn sent one, so its reply may read otherwise. One from an earlier turn can still come as well."""
    head, _, answer = text.partition(" \u2014 ")
    answer, idle = _plain(answer), head.startswith("success") and " turns=0 " in head
    return bool((idle or due) and _LEVEL.match(answer) or idle and due and not _BLOCKED.match(answer))


class Watch:
    """One message whose answer Javis waits for. Not every turn of a session comes from Javis: the owner can type on
    claude.ai, and work left in the background starts a turn by itself. So the answer is the first result after the
    line that carries the message.

    What the owner sends meanwhile (`extras`) stands in the log when it arrives. Claude reads it at its next step, and
    the result covers it too, or gives it a turn of its own right after the result (`goes`). STOP is such a message."""
    def __init__(self, api, remote, prompt, emit, *, since="", shown="", begun=False, confirm=None, sent=0, place=None,
                 joined=False, extras=None, aside=False):
        self.api, self.remote, self.emit, self.confirm = api, remote, emit, confirm
        self.aside = aside  # The reply to `/effort` is still to come, maybe after the line of the message.
        self.asked, self.since, self.shown, self.begun = _plain(prompt)[:200], since, shown, begun
        self.mine = joined or not since  # A new session starts with it.
        # STOP, and the latest of `extras`: 1 it is in the log, 2 a tool ended since, 3 Claude went on, so it has read it.
        self.halted = self.unread = 0
        self.seen, self.last, self.said, self.thought = set(), since, "", ""
        self.sent, self.place = sent, place  # After a restart: when the message left, and what finds it in the log.
        self.over, self.ended, self.in_time = None, "", False  # `in_time`: STOP was in the log before the result
        # After the result: does Claude work on, did it answer STOP, did a message arrive (then its turn is sure to come),
        # and did that happen in this look?
        self.goes = self.replied = self.comes = self.late = False
        self.extras, self.due = extras, list(extras.gone) if extras else []  # `due`: not in the log yet

    async def look(self):
        """Take the new lines. Returns whether there were any. `over` is the end of the turn once it is there."""
        fresh = False
        if self.place:
            self.since = self.last = await self.place(await log(self.api, self.remote, ""))
            self.mine, self.place = not self.since, None
        for entry in await log(self.api, self.remote, self.last):
            if entry[0] <= self.since or entry in self.seen:
                continue
            self.seen.add(entry)
            self.last = max(self.last, entry[0])
            if entry[1] == "user" and not self.asked.startswith("/effort"):  # Javis said this one, see `set_effort`.
                level = _LEVEL.match(entry[2])
                if _EFFORT.match(entry[2]):
                    self.aside = True
                    continue
                if level and level[1]:
                    continue
            fresh = True
            if self.over is None:
                self.over, self.ended = await self.take(*entry), entry[0]
                self.in_time = bool(self.halted)
            elif entry[1] == "user":
                if self.arrived(entry[2]):
                    self.comes = self.late = True
            elif entry[1] == "result":
                self.replied = self.replied or bool(self.halted)
            elif entry[1] in ("init", "assistant") or entry[1].startswith("tool_use "):
                self.goes = True
        return fresh

    def arrived(self, text):
        """Whether this line is STOP or one of `extras`."""
        line = _plain(text)
        if line.startswith(_plain(STOP)[:80]):
            self.halted = self.halted or 1
            return True
        for item in self.due:
            asked = _plain(item["text"])[:200]
            if line.startswith(asked) or asked.startswith("/"):
                self.due.remove(item)
                self.unread = 1
                return True
        return False

    def open(self):
        """Whether Claude may still give what it got from `extras` a turn of its own."""
        return bool(self.extras and (self.extras.gone or self.extras.rest))

    def wait(self, told):
        """How many seconds without news to go on reading after the result."""
        if self.over[0] != "completed":
            return 0
        if told is not None:  # Either this is what Claude said to STOP, or that came too late and gets its own turn.
            return 0 if self.halted == 3 or self.replied else SETTLE if self.in_time and not self.goes else ARRIVE
        if self.halted or not self.open():
            return 0
        if len(self.due) == len(self.extras.gone) and not self.extras.rest:
            return ARRIVE  # Whatever Claude does now is not for them.
        return 0 if self.goes else ARRIVE if self.due or self.comes else SETTLE

    def outcome(self, told):
        if self.in_time and (told is None or self.halted == 3 or not self.goes or self.over[0] != "completed"):
            return "canceled", None, "", ""
        if told is None and self.goes and self.open() and (
                self.extras.rest or len(self.due) < len(self.extras.gone)):
            self.extras.goes_on = self.ended
        return self.over

    async def take(self, at, kind, text):
        if kind == "user":
            line = _plain(text)
            if line.startswith(_plain(STOP)[:80]):
                self.arrived(text)
            elif not self.mine and (line.startswith(self.asked) or self.asked.startswith("/")):
                self.mine = True
                if self.confirm:
                    await self.confirm()
            else:
                self.arrived(text)
        elif not self.asked.startswith("/effort") and (
                kind == "result" and _aside(text, self.aside) or kind == "assistant" and _LEVEL.match(text)):
            self.aside = self.aside and kind != "result"
            return None
        elif kind == "result":
            if self.mine or self.repeated(text):
                return ending(text, self.said)
            self.said, self.thought, self.halted = "", "", 0
        if not self.mine:
            return None
        self.halted, self.unread = (n + 1 if n == 1 and kind == "tool_result" or n == 2 and (
            kind == "assistant" or kind.startswith("tool_use ")) else n for n in (self.halted, self.unread))
        if self.unread == 3:
            self.unread = 0
            await self.extras.read([item for item in self.extras.gone if item not in self.due])
        if not self.begun and kind in ("user", "init", "assistant") and (self.since or kind != "user"):
            self.begun = True
            await self.emit("status", {"status": "running"}, status="running")
        if kind == "assistant" and text != "[thinking]":
            self.said = self.thought = text
        elif kind.startswith("tool_use ") and at > self.shown:
            if self.thought:  # What Claude says between two steps. The last one is the answer and comes on its own.
                await self.emit("progress", {"content": clean(_CUT.sub("\u2026", self.thought)), "at": at})
                self.thought = ""
            await self.emit("tool_call", dict(_step(kind, text), at=at))
        elif kind == "tool_result" and at > self.shown:
            await self.emit("tool_result", {"at": at})
        return None

    def repeated(self, text):
        """Whether a hook refused this very message. The log may lack its own line, and may cut the copy short."""
        blocked = _BLOCKED.match(_plain(text.partition(" \u2014 ")[2]))
        copy = blocked and blocked["asked"] or ""
        kept = _plain(_CUT.sub("", copy))[:200]  # Javis may have added text after the typed words.
        return bool(kept and self.asked) and (kept.startswith(self.asked) or
                                              bool(_CUT.search(copy)) and self.asked.startswith(kept))

    async def follow(self, stop, halt, working, hand):
        """(status, error, detail, answer) of the turn. `halt()` tells the session to stop, `working()` asks whether
        it still does something, `hand()` gives it what the owner sent meanwhile."""
        began = heard = fast = time.monotonic()
        told, failed, ended = None, 0, None
        while True:
            fresh = False
            try:
                fresh = await self.look()
                failed = 0
            except (Lost, SendError) as exc:
                failed += 1
                logging.getLogger(__name__).info("Claude log not read (%s)", exc or "no reply")
                if failed >= RETRIES and not self.over:
                    if str(exc) in ("login", "cli", "claudeTool"):
                        return "unknown", str(exc), "", ""
                    if self.sent and isinstance(exc, Gone):
                        return "unknown", "silent", "", ""
            now = time.monotonic()
            if self.over:
                if told is None and stop.asked.is_set() and self.open():  # What it still holds must not start now.
                    try:
                        await halt()
                    except SendError:
                        return self.over
                    told, self.late = now, True
                if self.late or not ended:
                    ended, self.late = time.monotonic(), False
                if now - ended < self.wait(told):
                    await asyncio.sleep(PACE[0][1])
                    continue
                return self.outcome(told)
            heard = now if fresh else heard
            if self.sent and not failed:  # A session that went silent long ago gets no second half hour.
                newest = max(self.sent, calendar.timegm(time.strptime(self.last[:19], "%Y-%m-%dT%H:%M:%S")) if len(self.last) > 19 else 0)
                heard, self.sent = now - max(0, time.time() - newest), 0
            if stop.asked.is_set() and told is None:
                told = fast = now
                try:
                    await halt()
                except SendError as exc:
                    if str(exc) != "claudeUnsure":
                        return "unknown", "stopUnsure", "", ""
            quiet = now - (heard if told is None else max(heard, told))
            if told is not None:
                if quiet >= STOP_LIMIT:
                    return "unknown", "stopUnsure", "", ""
            elif quiet >= (QUIET_LIMIT if self.begun else START_LIMIT) or now - began >= TURN_LIMIT:
                if now - began >= TURN_LIMIT or not self.begun or not await working():
                    return "unknown", "silent", "", ""
                heard = now  # A long command writes nothing until it is done.
            if told is None and self.extras and self.mine and (given := await hand()):
                self.due += given
                now = heard = fast = time.monotonic()
            pace = next((p for limit, p in PACE if now - fast < limit), PACE[-1][1])
            if told is None:
                with contextlib.suppress(asyncio.TimeoutError):
                    await asyncio.wait_for(stop.stir.wait(), pace)
                stop.stir.clear()
            else:
                await asyncio.sleep(pace)


async def full(process, binary, env, cwd, remote, repo, prompt, short):
    """The answer as Claude wrote it. `short`: what the log has, in case it cannot be read."""
    import cloud_codex
    asked, cut = _plain(prompt)[:200], _plain(_CUT.sub("", short))[:200]
    argv = [binary, "-p", "--teleport", remote, "--model", "haiku", *_QUIET, "/cost"]
    try:
        # The CLI takes a session along only into a checkout of its project. An empty one is enough.
        await asyncio.to_thread(cloud_codex.context, cwd, f"https://github.com/{repo}.git")
        for wait in (0, 3):
            await asyncio.sleep(wait)
            found = None
            rows = [r for r in await _transcript(process, argv, env, cwd) if not (r.get("isMeta") or r.get("isSidechain"))]
            typed = [_plain(_text(r["message"])) for r in rows if r.get("type") == "user"]
            # The first message of a linked project stands behind lines Javis put before it.
            whole = any(text.startswith(asked) for text in typed)
            for row in rows:
                message, text = row["message"], _text(row["message"])
                if row.get("type") == "user" and (_plain(text).startswith(asked) if whole else asked in _plain(text)):
                    found = ""  # The latest message with these words is the one.
                elif row.get("type") == "assistant" and message.get("stop_reason") == "end_turn" and found == "" \
                        and _plain(text).startswith(cut):  # Not the one to what the owner sent meanwhile.
                    found = text.strip()
            if found:
                return found
    except Exception as exc:  # noqa: BLE001 - the answer is here, only without its line breaks
        logging.getLogger(__name__).info("Full Claude answer not read (%s)", type(exc).__name__)
    if _CUT.search(short):
        short = _CUT.sub("\u2026", short) + "\n\nhttps://claude.ai/code/" + remote
    return re.sub(r"\s+(`?JAVIS_BRANCH:\s*\S+)\s*$", r"\n\1", short)


# ---- one turn ----

async def queue(process, binary, env, cwd, remote, prompt):
    """A follow-up message, through the CLI."""
    try:
        code, out, err = await process(cloud_claude.follow_up(binary, remote), env, cwd, prompt)
    except (OSError, asyncio.TimeoutError):
        raise SendError("claudeUnsure") from None
    if code and not out.strip():  # Refused before anything was sent: a policy, a login, an unknown option.
        raise SendError("failed", clean(" ".join(err.split()))[:300])
    try:
        cloud_claude.receipt(out, remote)
    except Conflict as exc:
        if str(exc) != "failed":
            raise SendError("claudeUnsure") from None
        raise SendError("failed", clean(str(json.loads(out).get("error") or ""))[:300]) from None


def _stamp(seconds):
    """This time the way `parse` gives those of the log."""
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(seconds)) + ".000000000"


def _left(store, run):
    """(since, shown, known, joined, aside) of a turn that Javis was watching when it went down. `known`: is `since` in
    the notes? The ones of a linked project do not have it, see `_since`. `joined`: see `turn`. `aside`: see `Watch`."""
    since = shown = ""
    known = seen = joined = aside = False
    for row in store._read("SELECT type,payload FROM cloud_events WHERE run_id=? AND type IN "
                           "('turn','effort','tool_call','tool_result') ORDER BY seq", (run["run_id"],)):
        data = json.loads(row["payload"])
        if row["type"] == "turn":
            since, known, joined = data.get("since", ""), data.get("via") == VIA, data.get("joined", False)
        elif row["type"] == "effort":
            aside = data.get("said", False)
        else:
            shown, seen = max(shown, data.get("at", "")), True
    if seen and not known:  # The steps the chat shows already.
        shown = _stamp(run["updated_at"])
    return since, shown, known, joined, aside


def _known(store, sid, lines):
    """The time in the log of the last answer the chat has, "" when it is not found. A linked chat got every answer of
    its session, those to messages typed on claude.ai too, so what comes after this one is new."""
    said = [_plain(m["content"]) for m in store.get_messages(sid) if m["role"] == "assistant"]
    if not said:
        return ""

    def same(text, answer):
        body = text.partition(" \u2014 ")[2]
        whole = re.sub(r"\s*`?JAVIS_BRANCH:\s*\S+\s*$", "", _plain(_CUT.sub("", body)))  # The chat never has that line.
        return bool(whole) and (answer.startswith(whole) if _CUT.search(body) else answer == whole)
    found = [(at, text) for at, kind, text in lines if kind == "result" and same(text, said[-1])]
    # The same words can be the new answer as well ("Done."), so count how many of them the chat has.
    many = sum(any(same(text, answer) for _, text in found) for answer in said)
    return found[min(many, len(found)) - 1][0] if found else ""


def _since(store, run, prompt, lines):
    """The time in the log after which this message of a linked session stands, "" when it is the first one there."""
    if not store._read("SELECT 1 FROM cloud_runs WHERE remote_id=? AND created_at<? LIMIT 1",
                       (run["remote_id"], run["created_at"])):
        return ""
    known = _known(store, run["sid"], lines)
    if known:
        return known
    # By the clock, which can differ on the two machines.
    start, asked = _stamp(run["created_at"] - 600), _plain(prompt)[:200]
    mine = [at for at, kind, text in lines if kind == "user" and at > start and _plain(text).startswith(asked)]
    return max((line[0] for line in lines if line[0] < mine[-1]), default=start) if mine else start


async def _missed(db, api, remote, push):
    """Before the first message that goes into a linked session from here: what its hooks had no chance to report since
    the update joins the chat."""
    lines = await log(api, remote, "")
    known = await asyncio.to_thread(_known, db.store, db.sid, lines)
    for at, kind, text in lines:
        status, _, _, answer = ending(text, "") if known and kind == "result" and at > known else ("", "", "", "")
        if status == "completed" and not _aside(text):
            answer = tidy(_CUT.sub("\u2026", answer) + ("\n\nhttps://claude.ai/code/" + remote if _CUT.search(answer) else ""))
            await push(answer)


def _untold(store, remote):
    """Is this the session of a linked project that did not get FINISH yet?"""
    turns = [json.loads(row["payload"]) for row in store._read(
        "SELECT e.payload FROM cloud_events e JOIN cloud_runs r USING(run_id) WHERE r.remote_id=? AND e.type='turn'",
        (remote,))]
    return any("via" not in t for t in turns) and not any(t.get("told") for t in turns)


def _effort_of(store, remote):
    """The effort Javis last gave this session, "" when it never did, None when nobody knows whether it arrived."""
    rows = store._read("SELECT e.payload FROM cloud_events e JOIN cloud_runs r USING(run_id) WHERE r.remote_id=? "
                       "AND e.type='effort' ORDER BY r.created_at DESC, e.seq DESC LIMIT 1", (remote,))
    return json.loads(rows[0]["payload"])["level"] if rows else ""


async def turn(db, pick, run, prompt, stop, emit, sent, push, process, binary, env, cwd, *, resumed=False, extras=None,
               effort=""):
    """Send the message, wait for the answer and bring it back. `push`: takes an answer that belongs to no message.
    `extras`: what the owner sends meanwhile (cloud_extras). When Claude gives it a turn of its own, that is the next
    run of the chat, and `joined` there is where it began in the log. `effort`: how hard Claude is to think, "" for the
    default of the model, None when that is not known. Returns (status, error, detail, answer)."""
    remote, repo, sure, since, shown = run["remote_id"], pick["full_name"], True, "", ""
    joined = run.get("joined", "")
    images, unplaced, aside, told = run.get("upload_images") or (), False, False, {}

    async def place(lines):
        nonlocal since
        since = await asyncio.to_thread(_since, db.store, run, prompt, lines)
        await confirm()
        return since

    async def confirm():
        await emit("turn", {"via": VIA, "since": since, **told})

    async def halt():
        await queue(process, binary, env, cwd, remote, STOP)

    async def hand():
        given = []
        while not stop.asked.is_set() and (item := extras.take()):
            await emit("steer", {"sent": [item["client_id"]]})  # Before it leaves: nothing may be done twice.
            try:
                await queue(process, binary, env, cwd, remote, item["text"] + item["files"][0])
            except SendError as exc:
                if str(exc) != "claudeUnsure":  # Then the log will tell whether it arrived.
                    await emit("steer", {"kept": [item["client_id"]]})
                    await extras.keep(item)
                    break
            given.append(await extras.left(item))
        return given

    async def set_effort():
        """A message carries no effort of its own, so a new one goes ahead as a command. That runs without the model.
        Returns whether Claude replies to one."""
        if effort is None or prompt.lstrip().startswith("/effort") or effort == (
                await asyncio.to_thread(_effort_of, db.store, remote)):
            return False
        level = effort
        try:
            await queue(process, binary, env, cwd, remote, "/effort " + (effort or "auto"))
        except SendError as exc:  # The message matters more. The next one tries again.
            logging.getLogger(__name__).info("Claude did not take the effort (%s)", exc)
            if str(exc) != "claudeUnsure":
                return False
            level = None
        await emit("effort", {"level": level, "said": True})  # Now: the message can still fail, or be stopped.
        return True

    async def find():
        return await environment(api, process, binary, env, cwd, repo)

    async def working():
        def tasks():
            name = "/" + repo.lower()  # The ones from before the update may have opened it: cloud_store.retire_links.
            return [row["trigger"] for row in db.store._read(
                "SELECT trigger FROM cloud_tasks WHERE id=? OR id GLOB 'old/*' AND substr(id,-length(?))=?",
                (_task_key(pick), name, name))]
        for task in await asyncio.to_thread(tasks):
            with contextlib.suppress(Lost, SendError):
                status, data, _ = await api.call("list_runs", trigger_id=task)
                if status == 200 and any(
                        isinstance(r, dict) and str(r.get("id") or "").partition("_")[2] == remote.partition("_")[2]
                        and r.get("worker_status") == "running" for r in data.get("data") or ()):
                    return True
        return False

    async with bridge(binary, env) as api:
        if resumed:
            since, shown, known, joined, aside = await asyncio.to_thread(_left, db.store, run)
            unplaced = not known
        elif joined:
            since = joined
        elif remote:
            text = prompt
            try:
                if await asyncio.to_thread(_untold, db.store, remote):
                    await _missed(db, api, remote, push)
                    text, told = text + FINISH, {"told": True}
                since = max((line[0] for line in await log(api, remote)), default="0")
            except Lost:
                raise SendError("claudeOffline") from None
            stop.check()
            aside = await set_effort()
            stop.check()
            try:
                if images:
                    await start(db.store, api, pick, text, stop, find, images, remote)
                else:
                    await queue(process, binary, env, cwd, remote, text)
            except SendError as exc:
                if str(exc) != "claudeUnsure":
                    raise
                sure = False  # The log will tell whether it arrived.
            else:
                await confirm()
        else:
            remote, taken = await start(db.store, api, pick, prompt, stop, find, images, effort=effort or "")
            url = "https://claude.ai/code/" + remote
            await emit("thread", {"url": url, "status": "submitted"}, remote_id=remote, url=url)
            if taken:
                await emit("effort", {"level": taken})
            await confirm()
        sent(remote)
        watch = Watch(api, remote, prompt, emit, since=since, shown=shown, begun=resumed or bool(joined),
                      confirm=None if sure else confirm, sent=run["created_at"] if resumed else 0,
                      place=place if unplaced else None, joined=bool(joined), extras=extras, aside=aside)
        if extras:
            extras.begun()
        status, error, detail, answer = await watch.follow(stop, halt, working, hand)
        if extras:
            extras.at_work = False
            await extras.settle(watch.due, stop.asked.is_set())
    if error == "silent" and not sure and not watch.mine:
        error = "claudeUnsure"
    if answer:
        answer = await full(process, binary, env, cwd, remote, repo, prompt, answer)
        # Scheduled tasks are told to sum up in this tag, and Claude may do so against the rules above.
        answer = tidy(re.sub(r"</?routine_summary>\s*", "", answer).strip())
    return status, error, detail, answer
