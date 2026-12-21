"""Codex exec Cloud JSONL. Only public, structured fields cross into chat."""
import json
import os
import re
import subprocess
import uuid

import turn_plan
import winproc
from cloud_store import Conflict
from secret_redact import redact_secrets


def clean(value):
    text = redact_secrets(str(value))
    return re.sub(r"(?im)\b([A-Z0-9_]*(?:TOKEN|SECRET|PASSWORD|API_KEY|COOKIE|AUTHORIZATION))\s*[:=].*",
                  r"\1=[redacted]", text)[:32000]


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


def command(binary, flag, env, model, remote):
    args = [binary, "exec"]
    if remote:
        args.append("resume")
    args += ["--cloud", "--json"]
    # Cloud resumes use the saved model and environment. Even re-stating the
    # original model makes Codex 0.179 reject the request before reading stdin.
    if model and not remote:
        args += ["--model", model]
    if remote:
        args.append(thread(remote))
    elif env:
        args += [flag, env]
    return args + ["-"]


class Codex:
    def __init__(self, remote):
        self.remote = remote
        self.buffer = b""
        self.final = ""
        self.url = ""
        self.completed = self.failed = self.approval = False

    def diagnostic(self, text):
        if re.search(r"approval|needs? (?:user )?input|requires? user|user input", text, re.IGNORECASE):
            self.approval = True

    def feed(self, chunk):
        lines = (self.buffer + chunk).split(b"\n")
        self.buffer = lines.pop()
        if len(self.buffer) > 1024 * 1024:
            raise Conflict("size")
        events = []
        for line in lines:
            try:
                event = json.loads(line)
            except (ValueError, UnicodeError):
                continue
            if not isinstance(event, dict):
                continue
            kind = event.get("type")
            if kind in ("thread.started", "approval.requested", "user_input.requested"):
                url = event.get("url") or event.get("thread_url")
                if isinstance(url, str) and re.fullmatch(
                        r"https://chatgpt\.com/codex/(?:tasks/|cloud/)?[a-zA-Z0-9_-]{1,160}", url):
                    self.url = url
                    events.append(("link", {"url": url}))
            if kind == "thread.started":
                rid = thread(event.get("thread_id"))
                if self.remote and rid != self.remote:
                    raise Conflict("account")
                self.remote = rid
                events.append(("thread", {"remote_id": rid, "status": "running"}))
            elif kind == "turn.completed":
                self.completed = True
                usage = event.get("usage")
                if isinstance(usage, dict):
                    events.append(("usage", {k: usage[k] for k in ("input_tokens", "output_tokens",
                                    "cached_input_tokens", "reasoning_output_tokens") if type(usage.get(k)) is int}))
            elif kind in ("error", "turn.failed"):
                self.diagnostic(str(event.get("error") or event.get("message")))
                self.failed = True
            elif kind in ("approval.requested", "user_input.requested"):
                self.approval = True
            elif kind in ("item.started", "item.updated", "item.completed"):
                item = event.get("item")
                if not isinstance(item, dict):
                    continue
                tool = item.get("type")
                if tool == "agent_message" and kind == "item.completed":
                    text = clean(item.get("text") or "")
                    if item.get("phase") == "commentary":
                        events.append(("progress", {"content": text}))
                    elif text:
                        if self.final and self.final != text:
                            events.append(("progress", {"content": self.final}))
                        self.final = text
                elif tool in ("command_execution", "file_change", "mcp_tool_call", "todo_list", "web_search"):
                    data = {"tool": tool, "phase": kind}
                    if tool == "file_change":
                        data["files"] = [clean(f.get("path", ""))[:240] for f in (item.get("changes") or [])[:30]
                                         if isinstance(f, dict)]
                    if tool == "todo_list":
                        safe = [{"text": clean(i.get("text", ""))[:300], "completed": i.get("completed") is True}
                                for i in (item.get("items") or [])[:32] if isinstance(i, dict)]
                        data.update(turn_plan.fields({"item": {"type": tool, "items": safe}}))
                    events.append(("tool_call", data))
        return events

    def result(self, code):
        if self.approval:
            return "needs_input", ""
        if not self.remote:
            return "unknown", ""
        if self.failed or code:
            return "failed", ""
        if self.completed and self.final:
            return "completed", self.final
        return "unknown", ""
