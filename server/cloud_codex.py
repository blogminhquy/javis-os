"""Codex exec Cloud JSONL. Only public, structured fields cross into chat."""
import json
import os
import re
import subprocess
import uuid

import turn_plan
import winproc
from cloud_store import Conflict
from secret_redact import redact_answer, redact_secrets, redact_values

ANSWER_LIMIT, ANSWER_END = 60000, 4000
LINE_LIMIT = 2 * 1024 * 1024
PROGRESS_LIMIT = 30000


def clean(value):
    """One short line: a command, a file name, what the CLI said."""
    return redact_values(redact_secrets(str(value)))[:32000]


def answer(value):
    """What the owner reads and copies. Its lines stay as they are, and a text that is too long loses its middle, never
    its end: the conclusion and the branch line stand there."""
    text = redact_answer(str(value))
    if len(text) <= ANSWER_LIMIT:
        return text
    import localefmt
    cut = localefmt.chu("[Câu trả lời quá dài nên Javis lược phần giữa. Mở phiên trên cloud để xem đủ.]",
                        "[The answer is too long, so Javis left out the middle. Open the cloud session to read it all.]")
    return text[:ANSWER_LIMIT - ANSWER_END] + "\n\n" + cut + "\n\n" + text[-ANSWER_END:]


def thread(value):
    try:
        return str(uuid.UUID(str(value)))
    except ValueError:
        raise Conflict("missing_session") from None


def context(cwd, origin=""):
    """Codex checks for a Git root even with --cloud. Use an empty, disposable repo."""
    env = {key: os.environ[key] for key in ("PATH", "SystemRoot", "LANG") if key in os.environ}
    env.update(HOME=cwd, USERPROFILE=cwd, GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0")
    try:
        subprocess.run(["git", "init", "-q", "--template=", "-b", "main"], cwd=cwd, env=env,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=10, check=True, **winproc.kwargs_no_window())
        if origin:
            subprocess.run(["git", "remote", "add", "origin", origin], cwd=cwd, env=env, timeout=10, check=True,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           **winproc.kwargs_no_window())
    except (OSError, subprocess.SubprocessError):
        raise Conflict("repo") from None


STEPS = ("command_execution", "file_change", "mcp_tool_call", "web_search", "tool_call", "collab_tool_call")
BRANCH = re.compile(r"(?m)^[ \t]*`?JAVIS_BRANCH:[ \t]*`?([^\s`]{1,200})`?[ \t]*$")
# What the CLI says when it cannot run, in the owner's terms. First match wins. Texts: codex-rs/exec 0.179.0.
PROBLEMS = (
    ("stillWorking", r"already has an active turn"),
    ("quota", r"usage limit|rate limit|quota|out of credits|add credits"),
    ("login", r"sign in|log in|not logged in|unauthori[sz]ed|\b401\b"),
    ("cloudModel", r"model.{0,80}(?:not supported|unsupported|not available|does not exist|not found|unknown)"
                   r"|(?:unsupported|unknown|invalid) model"),
    ("noProject", r"(?:clone|access|find|open|check ?out).{0,60}repositor|repositor\w*.{0,60}(?:not found|access|denied)"),
    ("connection", r"disconnect|timed? ?out|network|connect|stream|unavailable|\b5\d\d\b"),
)


def explain(text):
    return next((code for code, pattern in PROBLEMS if re.search(pattern, text or "", re.IGNORECASE)), "failed")


def reopens(text):
    """When the plan opens again, on the owner's clock. The provider says it in English and in the time of its server."""
    import limit_learner
    import localefmt
    limit = limit_learner.parse_subscription_limit(text or "", "codex")
    return localefmt.chu("Có lại lúc {time}.", "Back at {time}.",
                         time=localefmt.format_ts(limit.reset_epoch, "%H:%M %d/%m")) if limit and limit.reset_epoch else ""


def opening(pick, prompt):
    """The first message of a Codex Cloud thread. Codex checks the project out by itself but takes no branch option,
    so the branch is asked for in words, and the two refusals are fixed codes Javis turns into a clear message."""
    name, ref = pick["full_name"], pick["base_ref"]
    return (
        f"Project: the GitHub repository {name}, starting branch {ref} (commit {pick['base_sha'][:12]} or newer).\n"
        f"Work in the checkout of that repository. Before anything else make sure it is on {ref}; fetch the branch and "
        "switch to it when it is not.\n"
        "If the repository is not checked out here, change nothing and answer only: JAVIS_NO_PROJECT\n"
        f"If {ref} cannot be opened, change nothing and answer only: JAVIS_NO_BRANCH\n"
        "For this message and every later one: if you change files, commit them on a new branch (or the branch you "
        f"already made in this thread) and push it. Never push to {ref}. After a push, the last line of the answer is "
        "JAVIS_BRANCH: <branch name>\n"
        "If a push is not possible, say in the answer that the changes are only in this Cloud session.\n"
        "The request:\n\n" + prompt)


# Sent after the connection to a thread was lost, once the thread is free again. The CLI cannot attach to a running turn
# or read an old answer, so asking is the only way to get the answer into the chat.
RECOVER = (
    "The connection was lost while you worked on my last request, so I never saw your answer. If the request is done, "
    "change nothing and repeat your final answer to it in full, word for word, with its last line. If the work stopped "
    "before it was done, I may have stopped it: do not go on with it, change nothing, and say in a few sentences what is "
    "done and what is left. Do not mention this message.")


def tool_name(item):
    """The names a local Codex turn uses, so the chat shows the same labels."""
    kind = item["type"]
    if kind == "file_change":
        return "apply_patch"
    if kind == "collab_tool_call":
        return "invoke_subagent"
    return clean(item.get("tool") or kind)[:80]


def step(item):
    """One line that says what the step works on: the command, the file, the search. Never its output."""
    import tool_label
    shown = {k: item[k] for k in ("command", "changes", "query", "arguments") if item.get(k)}
    return clean(tool_label.chi_tiet({"item": shown}))[:240]


def command(binary, flag, env, model, remote, effort=""):
    args = [binary, "exec"]
    if remote:
        args.append("resume")
    args += ["--cloud", "--json"]
    # Cloud resumes use the saved model and environment. Even re-stating the
    # original model makes Codex 0.179 reject the request before reading stdin.
    if model and not remote:
        args += ["--model", model]
    if effort:  # Every turn may name its own. The thread keeps the last one.
        args += ["--effort", effort]
    if remote:
        args.append(thread(remote))
    elif env:
        args += [flag, env]
    return args + ["-"]


class Codex:
    def __init__(self, remote):
        self.remote = remote
        self.buffer = b""
        self.skipping = False  # inside a line that is too long to keep
        self.final = ""
        self.url = ""
        self.completed = self.failed = self.approval = False
        # opened: this run printed its thread, which happens just before the turn is submitted, so without it nothing
        # was sent. begun: the provider confirmed the turn. worked: it said or did something.
        self.opened = self.begun = self.worked = False
        self.problem = ""
        self.lost = False  # stderr ended with an error: the CLI gave up, whatever the thread does
        self.code = None
        self.steps = set()  # steps already shown when they started

    def diagnostic(self, text):
        """stderr of the CLI. It also prints a standing warning about approvals before an ordinary turn, so only the
        line that ends the run counts."""
        if re.search(r"waiting for approval or user input", text, re.IGNORECASE):
            self.approval = True
        errors = re.findall(r"(?m)^Error: (.+)$", text)
        if errors:
            self.lost = True
            # The first line can be general advice. The reason is then in the list of causes under it.
            causes = re.findall(r"(?m)^\s+(?:\d+: )?(\S.*)$", text.partition("\nCaused by:")[2])
            self.problem = " ".join([errors[-1], *causes[:6]])

    def exited(self, code, text):
        self.code = code
        self.diagnostic(text)
        self.lost = self.lost or code not in (0, 1)  # Killed or crashed. The CLI itself ends with 0 or 1.

    def halted(self):
        """The turn was interrupted, here or on the page of the thread: the CLI then ends with 1 and says nothing."""
        return self.begun and self.code == 1 and not (self.lost or self.failed or self.completed)

    def feed(self, chunk):
        # The output of a command stands on one line, however long it is. Such a line is passed over, the turn goes on.
        lines = (self.buffer + chunk).split(b"\n")
        self.buffer = lines.pop()
        if self.skipping and lines:
            del lines[0]
            self.skipping = False
        if self.skipping or len(self.buffer) > LINE_LIMIT:
            self.buffer, self.skipping = b"", True
        events = []
        for line in lines:
            try:
                event = json.loads(line)
            except (ValueError, UnicodeError):
                continue
            if not isinstance(event, dict):
                continue
            kind = event.get("type")
            self.worked = self.worked or str(kind).startswith("item.")
            if not self.begun and (self.worked or kind in ("turn.started", "turn.completed")):
                self.begun = True
                events.append(("turn", {}))
            if kind in ("thread.started", "approval.requested", "user_input.requested"):
                for url in (event.get("thread_url"), event.get("url")):
                    if isinstance(url, str) and re.fullmatch(
                            r"https://chatgpt\.com/codex/(?:tasks/|cloud/)?[a-zA-Z0-9_-]{1,160}", url):
                        self.url = url
                        events.append(("link", {"url": url}))
                        break
            if kind == "thread.started":
                rid = thread(event.get("thread_id"))
                if self.remote and rid != self.remote:
                    raise Conflict("account")
                self.remote, self.opened = rid, True
                events.append(("thread", {"remote_id": rid, "status": "running"}))
            elif kind == "turn.completed":
                self.completed = True
                usage = event.get("usage")
                if isinstance(usage, dict):
                    events.append(("usage", {k: usage[k] for k in ("input_tokens", "output_tokens",
                                    "cached_input_tokens", "reasoning_output_tokens") if type(usage.get(k)) is int}))
            elif kind in ("error", "turn.failed"):
                # "error" is also sent for a dropped stream that the CLI then reconnects. Only turn.failed ends a turn.
                error = event.get("error")
                self.problem = str((error.get("message") if isinstance(error, dict) else error)
                                   or event.get("message") or "")
                if re.search(r"approval required|waiting for approval|user input", self.problem, re.IGNORECASE):
                    self.approval = True
                self.failed = self.failed or kind == "turn.failed"
            elif kind in ("approval.requested", "user_input.requested"):
                self.approval = True
            elif kind in ("item.started", "item.updated", "item.completed"):
                item = event.get("item")
                if not isinstance(item, dict):
                    continue
                tool = item.get("type")
                if tool == "agent_message" and kind == "item.completed":
                    text = answer(item.get("text") or "")
                    if item.get("phase") == "commentary":
                        events.append(("progress", {"content": text[:PROGRESS_LIMIT]}))
                    elif text:
                        if self.final and self.final != text:
                            events.append(("progress", {"content": self.final[:PROGRESS_LIMIT]}))
                        self.final = text
                elif tool == "todo_list":
                    safe = [{"text": clean(i.get("text", ""))[:300], "completed": i.get("completed") is True}
                            for i in (item.get("items") or [])[:32] if isinstance(i, dict)]
                    events.append(("tool_call", {"tool": tool, "phase": kind,
                                                 **turn_plan.fields({"item": {"type": tool, "items": safe}})}))
                elif tool in STEPS:
                    # A step shows once, when it is first heard of. A file change only reports its end.
                    key = str(item.get("id") or "")
                    if not key or key not in self.steps:
                        self.steps.add(key)
                        data = {"tool": tool_name(item), "phase": kind, "detail": step(item)}
                        if tool == "file_change":
                            data["files"] = [clean(f.get("path", ""))[:240] for f in (item.get("changes") or [])[:30]
                                             if isinstance(f, dict)]
                        events.append(("tool_call", data))
                    if kind == "item.completed":
                        events.append(("tool_result", {}))
        return events

    def result(self, code):
        if self.completed and self.final and self.remote and not self.failed:
            return "completed", self.final
        if self.approval:
            return "needs_input", ""
        if self.problem and not self.remote:
            return "failed", ""
        if not self.remote:
            return "unknown", ""
        if self.failed or code:
            return "failed", ""
        return "unknown", ""


def refusal(text):
    """An answer that is one of the two fixed codes of `opening`."""
    words = text.strip().strip("`.").upper()
    return {"JAVIS_NO_PROJECT": "noProject", "JAVIS_NO_BRANCH": "noBranch"}.get(words, "")
