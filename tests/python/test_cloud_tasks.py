"""Claude Code on the web from a Javis chat, for a project where nothing was set up: Javis opens the session itself.

A small program stands in for the Claude CLI: its tool server, its follow-up messages and the copy of a conversation.
No network, no real Claude."""
from _paths import ROOT  # noqa: F401 - initialize test paths
import asyncio
import base64
import json
import os
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import cloud_policy
import cloud_runner
import cloud_store as cs
import cloud_tasks
import sessions
from cloud_claude import SendError

REPO, SID = "org/app", "session_01abc"
PAGE = "https://claude.ai/code/" + SID
GRANT = "https://claude.ai/customize/connectors/github?repo=org"
LIST = '''Available environments:
- id: env_first, kind: anthropic_cloud, name: "Something else"
- id: env_app, kind: anthropic_cloud, name: "App"
- id: env_default, kind: anthropic_cloud, name: "Default"
'''
CLI = r'''#!/usr/bin/env python3
import json, os, sys, time, uuid
from pathlib import Path
home, argv = Path(os.environ["CLAUDE_CONFIG_DIR"]), sys.argv[1:]

def load(name, default):
    file = home / name
    return json.loads(file.read_text()) if file.exists() else default

def note(what, **more):
    with open(home / "calls.jsonl", "a") as f:
        f.write(json.dumps(dict(more, what=what)) + "\n")

def say(kind, text):
    now = time.time()
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(now)) + ".%06dZ" % (now % 1 * 1e6)
    with open(home / "log.txt", "a") as f:
        f.write("[%s] %s: %s\n" % (stamp, kind, " ".join(text.split())))

def transcript(rows):
    name, folder = str(uuid.uuid4()), home / "projects" / ("-tmp-" + Path.cwd().name.replace("_", "-"))
    folder.mkdir(parents=True, exist_ok=True)
    (folder / (name + ".jsonl")).write_text("\n".join(json.dumps(r) for r in rows))
    print(json.dumps(dict(session_id=name)))

def trigger(a):
    """(status, data, summary)"""
    tasks, action = load("tasks.json", {}), a["action"]
    if action == "list":
        return 200, dict(data=list(tasks.values())), ""
    if action == "list_runs":
        return 200, dict(data=load("runs.json", [])), ""
    if action == "get_run_log":
        file = home / "log.txt"
        return 200, dict(next_cursor=None), "{}\n" + (file.read_text() if file.exists() else "")
    name = a.get("trigger_id") or "trig_%d" % (len(tasks) + 1)
    if action != "create" and name not in tasks:
        return 404, dict(error=dict(message="not found")), ""
    if load("strict.json", "") == action and "effort_level" in json.dumps(a.get("body") or tasks.get(name)):
        return 400, dict(error=dict(message="invalid effort")), ""
    if action in ("create", "update"):
        tasks[name] = dict(tasks.get(name, {}), **dict(a["body"], id=name))
        (home / "tasks.json").write_text(json.dumps(tasks))
    if action == "run":
        bound = tasks[name].get("persistent_session_id")
        if not bound:
            (home / "log.txt").unlink(missing_ok=True)  # Each session has its own.
        said = tasks[name]["job_config"]["ccr"]["events"][0]["data"]["message"]["content"]
        for part in [dict(text=said)] if isinstance(said, str) else said:
            say("user", part.get("text") or "[image]")
        return 200, dict(session_id="cse_" + (bound or "session_01abc").partition("_")[2]), ""
    return 200, dict(trigger=tasks[name]), ""

if argv == ["mcp", "serve"]:
    note("serve")
    for line in sys.stdin:
        ask = json.loads(line)
        if "id" not in ask:
            continue
        reply = dict(jsonrpc="2.0", id=ask["id"])
        if ask["method"] == "initialize":
            reply["result"] = {}
        else:
            given = ask["params"]["arguments"]
            note(given["action"], given=given)
            answer = load("refuse.json", {}).get(given["action"])
            if answer == "die":
                sys.exit(1)
            if answer == "unknown":
                reply["error"] = dict(code=-32603, message="Tool RemoteTrigger not found")
            else:
                if not isinstance(answer, str):
                    status, data, text = answer + [""] if answer else trigger(given)
                    answer = json.dumps(dict(status=status, json=json.dumps(data), summary=text))
                reply["result"] = dict(content=[dict(type="text", text=answer)])
        print(json.dumps(reply), flush=True)
elif "--cloud" in argv:
    text = sys.stdin.read()
    note("message", argv=argv, text=text)
    answer = load("refuse.json", {}).get("message")
    if answer != "lost":
        say("user", "<command-name>%s</command-name> <command-args>%s</command-args>" % tuple(text.split(" ", 1))
            if text.startswith("/effort ") else text)
    print(json.dumps(answer) if isinstance(answer, dict) else "" if answer else json.dumps(
        dict(ok=True, session_id="session_01abc", url="https://claude.ai/code/session_01abc")))
elif "--teleport" in argv:
    note("copy", argv=argv)
    transcript(load("rows.json", []))
elif "/schedule list" in argv:
    note("environments", argv=argv)
    transcript([dict(type="user", message=dict(role="user", content=load("environments.json", "")))])
else:
    sys.exit(2)
'''


class Chat(unittest.IsolatedAsyncioTestCase):
    PICK = dict(provider="anthropic-cli", account_ref="main", model_id="opus", env_ref=cloud_policy.DIRECT, principal="me",
                target_preference="cloud", effective_target="cloud", full_name=REPO, base_ref="dev", base_sha="a" * 40,
                repo_id=3, github_id=2)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        exe = self.home / "claude"
        exe.write_text(CLI)
        exe.chmod(0o700)
        self.put("environments.json", LIST)
        self.store = sessions.SessionStore(self.home / "db")
        self.db = self.chat()
        self.frames, self.rang = [], AsyncMock()

        async def publish(frame):
            self.frames.append(frame)
        self.publish = publish
        for ctx in (
            patch("cloud_policy.verified", return_value=(str(exe), "--environment", cloud_policy.DIRECT, "me")),
            patch("cloud_policy.profile",
                  return_value={"PATH": os.environ["PATH"], "CLAUDE_CONFIG_DIR": str(self.home)}),
            patch("cloud_policy.recheck_submission"),
            patch.dict("os.environ", JAVIS_CLOUD_PICKER="1"),
            patch("cloud_process.RESUME_DELAY", 0.01),
            patch("cloud_tasks.PACE", ((60, 0.02),)),
            patch("cloud_tasks.SETTLE", 0.1),
            patch("cloud_runner.turn_over", self.rang),
        ):
            ctx.start()
            self.addCleanup(ctx.stop)

    def chat(self):
        return cs.Execution(self.store, self.store.create_session(brain="brain"), "brain")

    def put(self, name, data):
        (self.home / name).write_text(json.dumps(data))

    def refuse(self, **answers):
        self.put("refuse.json", answers)

    def calls(self, *what):
        file = self.home / "calls.jsonl"
        rows = [json.loads(line) for line in file.read_text().splitlines(True) if line.endswith("\n")] if file.exists() else []
        return [r for r in rows if r["what"] in what] if what else [r["what"] for r in rows]

    def send(self, text, db=None, images=(), **pick):
        db = db or self.db
        b = db.get()
        if not b.get("locked_at"):
            b = db.select(dict(self.PICK, **pick), b.get("revision", 0))
        run = db.accept(b, b["revision"], text[:20], prompt=text)
        if images:
            run["upload_images"] = list(images)
        return cloud_runner.start_remote(db, b, run, text, self.publish)

    clock = 0

    def log(self, *lines):
        """What Claude does. The clock is ahead of the messages, which the stand-in stamps itself."""
        with open(self.home / "log.txt", "a") as f:
            for line in lines:
                Chat.clock += 1
                f.write(f"[2090-01-01T{Chat.clock // 3600:02}:{Chat.clock // 60 % 60:02}:{Chat.clock % 60:02}.5Z] {line}\n")

    def done(self, answer):
        return f"result: success is_error=false turns=1 duration=2s \u2014 {answer}"

    def copy(self, *talk):
        self.put("rows.json", [dict(type=who, message=dict(
            role=who, content=[dict(type="text", text=text)], stop_reason="end_turn" if who == "assistant" else None))
            for who, text in talk])

    async def until(self, check):
        for _ in range(500):
            if check():
                return
            await asyncio.sleep(0.01)
        self.fail("nothing happened")

    async def sent(self):
        """Claude has the newest message."""
        await self.until(lambda: self.turns(self.db.recent()["run_id"]))

    def turns(self, run_id):
        return [e for e in self.db.events(run_id) if e["type"] == "turn"]

    def last(self, db=None):
        run = (db or self.db).recent()
        return run["status"], run["error"]

    def detail(self):
        rows = self.store._read("SELECT payload FROM cloud_events WHERE run_id=? AND type='status' ORDER BY seq DESC "
                                "LIMIT 1", (self.db.recent()["run_id"],))
        return json.loads(rows[0]["payload"])["detail"]

    def said(self):
        return [m["content"] for m in self.store.get_messages(self.db.sid)]

    async def first(self):
        """A chat with one answer."""
        task = self.send("one")
        await self.sent()
        self.copy(("user", "one"), ("assistant", "Done."))
        self.log(self.done("Done."))
        await task
        self.assertEqual((self.last(), self.said()), (("completed", None), ["one", "Done."]))
        (self.home / "calls.jsonl").unlink()


class Effort(Chat):
    """Each message goes out with the effort the chat has at that time."""
    level = "high"

    def setUp(self):
        super().setUp()
        ctx = patch("cloud_runner.turn_effort", lambda sid, provider, model: self.level)
        ctx.start()
        self.addCleanup(ctx.stop)

    def context(self, call):
        return call["given"]["body"]["job_config"]["ccr"]["session_context"]

    async def next(self, text, level):
        """What goes into the session for this message."""
        self.level = level
        task = self.send(text)
        await self.sent()
        self.copy(("user", text), ("assistant", text + " done"))
        self.log("user: " + text, self.done(text + " done"))
        await task
        self.assertEqual((self.last(), self.said()[-1]), (("completed", None), text + " done"))
        calls = [c["text"] for c in self.calls("message")]
        (self.home / "calls.jsonl").unlink()
        return calls

    async def test_a_new_session_begins_with_it(self):
        task = self.send("one")
        await self.sent()
        self.assertEqual(self.context(self.calls("create")[0])["effort_level"], "high")
        self.log(self.done("Done."))
        self.copy(("user", "one"), ("assistant", "Done."))
        await task

    async def test_the_default_of_the_model_is_not_named(self):
        self.level = ""
        await self.first()
        self.assertNotIn("effort_level", (self.home / "tasks.json").read_text())
        self.assertEqual(await self.next("two", ""), ["two"])

    async def test_a_new_level_goes_ahead_of_the_next_message(self):
        await self.first()
        self.assertEqual(await self.next("two", "high"), ["two"])
        self.assertEqual(await self.next("three", "low"), ["/effort low", "three"])
        self.assertEqual(await self.next("four", "low"), ["four"])
        self.assertEqual(await self.next("five", ""), ["/effort auto", "five"])
        self.assertEqual(await self.next("six", ""), ["six"])
        self.assertEqual(await self.next("seven", "max"), ["/effort max", "seven"])

    async def test_a_session_from_before_hears_it_once(self):
        self.level = ""
        await self.first()
        self.assertEqual(await self.next("two", "medium"), ["/effort medium", "two"])
        self.assertEqual(await self.next("three", "medium"), ["three"])

    async def test_a_level_that_is_refused_does_not_cost_the_message(self):
        await self.refused_by("create")

    async def test_a_level_that_the_run_refuses(self):
        await self.refused_by("run")

    async def refused_by(self, action):
        self.put("strict.json", action)
        await self.first()
        self.assertNotIn("effort_level", (self.home / "tasks.json").read_text())
        self.assertEqual(await self.next("two", "high"), ["/effort high", "two"], "the session has its own say")

    async def test_another_refusal_is_told_as_before(self):
        self.refuse(create=[400, dict(error=dict(message="no such model"))])
        await self.send("one")
        self.assertEqual((self.last(), self.detail()), (("failed", "failed"), "no such model"))
        self.assertEqual(self.calls("run"), [])

    async def test_the_message_goes_out_when_the_level_cannot(self):
        await self.first()
        queue = cloud_tasks.queue

        async def broken(process, binary, env, cwd, remote, text):
            if text.startswith("/effort"):
                raise cloud_tasks.SendError("failed")
            await queue(process, binary, env, cwd, remote, text)
        with patch("cloud_tasks.queue", broken):
            self.assertEqual(await self.next("two", "low"), ["two"])
        self.assertEqual(await self.next("three", "low"), ["/effort low", "three"], "tried again")

    async def test_the_reply_to_the_level_is_not_the_answer(self):
        """A command of the owner is not found in the log by its words, so it could take the first one for its own."""
        await self.first()
        self.level = "low"
        task = self.send("/review")
        await self.sent()
        self.log("user: <command-name>/effort</command-name> <command-message>effort</command-message> "
                 "<command-args>low</command-args>", "assistant: Set effort level to low", self.done("Set effort level to low"))
        await asyncio.sleep(0.1)
        self.assertFalse(task.done())
        self.log("user: <command-name>/review</command-name>", self.done("Looks good."))
        self.copy(("user", "/review"), ("assistant", "Looks good."))
        await task
        self.assertEqual(self.said()[-1], "Looks good.")

    async def late(self, *reply):
        """Claude was away, so the message stands in the log before the command has run."""
        await self.first()
        self.level = "low"
        task = self.send("fix it")
        await self.sent()
        self.log(self.COMMAND, "user: fix it", "init: model=opus", *reply)
        await asyncio.sleep(0.1)
        self.assertFalse(task.done())
        self.copy(("user", "fix it"), ("assistant", "Fixed."))
        self.log("init: model=opus", 'tool_use Bash: {"command":"ls"}', "tool_result: ok", self.done("Fixed."))
        await task
        self.assertEqual((self.last(), self.said()[-2:]), (("completed", None), ["fix it", "Fixed."]))
        self.assertNotIn("thinking", [f["type"] for f in self.frames], "nothing of the command is shown")

    COMMAND = "user: <command-name>/effort</command-name> <command-args>low</command-args>"
    SET = "Set effort level to low (this session only): Quick"

    async def test_the_reply_comes_after_the_line_of_the_message(self):
        await self.late("assistant: " + self.SET, "result: success is_error=false turns=0 duration=0s \u2014 " + self.SET)

    async def test_that_reply_in_other_words(self):
        await self.late("result: success is_error=false turns=0 duration=0s \u2014 Now at low")

    async def test_that_reply_counted_as_a_turn(self):
        await self.late("user: <local-command-stdout>%s</local-command-stdout>" % self.SET, self.done(self.SET))

    async def test_a_command_that_writes_no_reply(self):
        """Then the first result is the answer. So is one that the project refused, which takes no turn either."""
        await self.first()
        self.assertEqual(await self.next("two", "low"), ["/effort low", "two"])
        self.level = "high"
        task = self.send("three")
        await self.sent()
        self.log("user: three", "result: success is_error=false turns=0 duration=0s \u2014 UserPromptSubmit operation "
                 "blocked by hook: [check.sh]: Not today")
        await task
        self.assertEqual((self.last(), self.detail()), (("failed", "hookBlocked"), "Not today"))

    async def test_the_reply_comes_after_a_restart(self):
        await self.first()
        self.level = "low"
        task = self.send("two")
        await self.sent()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        self.copy(("user", "two"), ("assistant", "Two done."))
        self.log("user: two", "result: success is_error=false turns=0 duration=0s \u2014 " + self.SET, self.done("Two done."))
        await cloud_runner.resume(self.store, self.publish)
        await asyncio.gather(*cloud_runner._tasks)
        self.assertEqual((self.last(), self.said()[-1]), (("completed", None), "Two done."))

    async def test_a_level_stays_known_when_its_message_does_not_go_out(self):
        await self.first()
        queue = cloud_tasks.queue

        async def stopped(process, binary, env, cwd, remote, text):
            await queue(process, binary, env, cwd, remote, text)
            cloud_runner.stop(self.db.sid)
        self.level = "low"
        with patch("cloud_tasks.queue", stopped):
            await self.send("two")
        self.assertEqual((self.last()[0], [c["text"] for c in self.calls("message")]), ("canceled", ["/effort low"]))
        (self.home / "calls.jsonl").unlink()
        self.assertEqual(await self.next("three", "high"), ["/effort high", "three"])

    async def test_the_reply_to_the_level_of_an_earlier_message(self):
        """The owner pressed Stop after the level went in, and sent again while Claude was still away."""
        for level, sent in (("low", ["three"]), ("max", ["/effort max", "three"])):
            with self.subTest(level):
                self.db, self.level = self.chat(), "high"
                await self.first()
                queue = cloud_tasks.queue

                async def stopped(process, binary, env, cwd, remote, text):
                    await queue(process, binary, env, cwd, remote, text)
                    cloud_runner.stop(self.db.sid)
                self.level = "low"
                with patch("cloud_tasks.queue", stopped):
                    await self.send("two")
                self.log(self.COMMAND)
                (self.home / "calls.jsonl").unlink()
                self.level = level
                task = self.send("three")
                await self.sent()
                self.assertEqual([c["text"] for c in self.calls("message")], sent)
                self.log("user: three", *["result: success is_error=false turns=0 duration=0s \u2014 " + self.SET] * len(sent))
                await asyncio.sleep(0.1)
                self.assertFalse(task.done())
                self.copy(("user", "three"), ("assistant", "Three done."))
                self.log(self.done("Three done."))
                await task
                self.assertEqual((self.last(), self.said()[-1]), (("completed", None), "Three done."))
                (self.home / "calls.jsonl").unlink()

    async def test_stop_while_the_level_is_read(self):
        def slow(*_):
            time.sleep(0.2)
            return "high"
        with patch("cloud_runner.turn_effort", slow):
            task = self.send("one")
            await asyncio.sleep(0.05)
            self.assertTrue(cloud_runner.stop(self.db.sid))
            await task
        self.assertEqual((self.last()[0], self.calls("run")), ("canceled", []))

    async def test_a_level_that_may_not_have_arrived_goes_out_again(self):
        await self.first()
        queue = cloud_tasks.queue

        async def lost(process, binary, env, cwd, remote, text):
            await queue(process, binary, env, cwd, remote, text)
            if text.startswith("/effort"):
                raise cloud_tasks.SendError("claudeUnsure")
        with patch("cloud_tasks.queue", lost):
            self.assertEqual(await self.next("two", "low"), ["/effort low", "two"])
        self.assertEqual(await self.next("three", "high"), ["/effort high", "three"])
        self.assertEqual(await self.next("four", "high"), ["four"])

    async def test_the_owner_sets_it_by_hand(self):
        await self.first()
        self.level = "low"
        task = self.send("/effort max")
        await self.sent()
        self.log("user: <command-name>/effort</command-name> <command-args>max</command-args>",
                 self.done("Set effort level to max"))
        await task
        self.assertEqual([c["text"] for c in self.calls("message")], ["/effort max"])
        self.assertEqual(self.said()[-1], "Set effort level to max")

    async def test_a_chat_goes_on_when_its_level_cannot_be_read(self):
        await self.first()
        with patch("cloud_runner.turn_effort", side_effect=OSError):
            self.assertEqual(await self.next("two", ""), ["two"], "the session keeps the level it has")
        self.assertEqual(await self.next("three", "high"), ["three"])

    async def test_the_level_of_a_running_chat_can_change(self):
        await self.first()
        self.assertFalse(self.store.set_pinned_model(self.db.sid, "gemini", "x"))
        self.assertTrue(self.store.set_pinned_reasoning(self.db.sid, "low"))
        self.assertFalse(cs.fixes_effort(self.store, self.db.sid))
        self.assertEqual(await self.next("two", "high"), ["two"])


class Turns(Chat):
    async def test_partner_instructions_only_travel_to_claude(self):
        sid = self.store.create_session(brain="brain", channel="agent:dev")
        self.db = cs.Execution(self.store, sid, "brain")
        pick = self.db.select(self.PICK, 0)
        run = self.db.accept(pick, pick["revision"], "review", prompt="review")
        run["partner_instructions"] = "\n\nYou are a reviewer."
        task = cloud_runner.start_remote(self.db, pick, run, "review", self.publish)
        await self.sent()
        made, = self.calls("create")
        ccr = made["given"]["body"]["job_config"]["ccr"]
        text = ccr["events"][0]["data"]["message"]["content"]
        self.assertEqual(text, "review\n\nYou are a reviewer.")
        self.copy(("user", text), ("assistant", "Checked."))
        self.log(self.done("Checked."))
        await task
        self.assertEqual(self.said(), ["review", "Checked."])

    async def test_the_first_message_opens_a_session(self):
        task = self.send("fix the login")
        await self.sent()
        self.assertEqual(self.db.recent()["url"], PAGE)
        self.log("init: model=opus", "assistant: I look first.", 'tool_use Bash: {"command":"npm test"}',
                 "tool_result: ok", "assistant: Fixed. - one - two")
        await self.until(lambda: any(f["type"] == "tool_result" for f in self.frames))
        self.assertEqual(self.last()[0], "running")
        self.copy(("user", "fix the login"), ("assistant", "Fixed.\n\n- one\n- two"))
        self.log(self.done("Fixed. - one - two"))
        await task
        self.assertEqual(self.last(), ("completed", None))
        self.assertEqual(self.said(), ["fix the login", "Fixed.\n\n- one\n- two"])
        self.assertEqual([(f["type"], f.get("detail") or f.get("content")) for f in self.frames
                          if f["type"] in ("thinking", "tool_call")],
                         [("thinking", "I look first."), ("tool_call", "npm test")])
        self.rang.assert_awaited_once()

        made, = self.calls("create")
        body = made["given"]["body"]
        ccr = body["job_config"]["ccr"]
        self.assertEqual(ccr["environment_id"], "env_app", "named like the project")
        self.assertFalse({"cron_expression", "run_once_at"} & set(body), "it never runs by itself")
        self.assertTrue(body["clear_mcp_connections"])
        self.assertEqual(ccr["events"][0]["data"]["message"], dict(role="user", content="fix the login"))
        context = ccr["session_context"]
        self.assertEqual(context["model"], "opus")
        self.assertEqual(context["sources"][0]["git_repository"],
                         dict(url="https://github.com/org/app", revision="refs/heads/dev"))
        self.assertIn("the branch dev", context["append_system_prompt"])
        self.assertIn("subscribe_pr_activity", " ".join(context["disallowed_tools"]),
                      "a pull request it watches wakes it up after the answer, and the chat does not hear that")
        self.assertIn("Do not watch a pull request", context["append_system_prompt"])
        self.assertIn("call unsubscribe_pr_activity", context["append_system_prompt"])
        self.assertEqual((len(self.calls("run")), len(self.calls("serve"))), (1, 1))
        self.assertEqual(list((self.home / "projects").iterdir()), [], "no copy of a conversation stays here")
        self.assertEqual(cloud_tasks._bridges, {})

    async def test_a_later_message_goes_into_the_same_session(self):
        await self.first()
        task = self.send("two")
        await self.sent()
        self.copy(("user", "one"), ("assistant", "Done."), ("user", "two"), ("assistant", "Also\ndone."))
        # The clock of the stand-in's own lines is behind the first answer, so the message is written here again.
        self.log("user: two", self.done("Also done."))
        await task
        self.assertEqual((self.last(), self.said()), (("completed", None), ["one", "Done.", "two", "Also\ndone."]))
        message, = self.calls("message")
        self.assertEqual((message["argv"], message["text"]), (["-p", "--cloud", SID, "--output-format", "json"], "two"))
        self.assertEqual(self.calls("create", "update", "run"), [])

    async def test_an_answer_to_somebody_else_is_not_ours(self):
        """The owner typed on the page of Claude while Javis sent a message."""
        await self.first()
        task = self.send("two")
        await self.sent()
        self.log("user: typed on claude.ai", self.done("For the page."))
        await asyncio.sleep(0.1)
        self.assertFalse(task.done())
        self.copy(("user", "two"), ("assistant", "For two."))
        self.log("user: two", self.done("For two."))
        await task
        self.assertEqual(self.said(), ["one", "Done.", "two", "For two."])

    async def test_another_chat_uses_the_same_task(self):
        await self.first()
        other = self.chat()
        task = self.send("three", other)
        await self.until(lambda: other.recent()["remote_id"])
        self.copy(("user", "three"), ("assistant", "Yes."))
        self.log(self.done("Yes."))
        await task
        self.assertEqual(self.last(other), ("completed", None))
        self.assertEqual(self.store.get_messages(other.sid)[-1]["content"], "Yes.")
        self.assertEqual([c for c in self.calls() if c in ("create", "get", "update", "run")], ["get", "update", "run"])
        body = self.calls("update")[0]["given"]["body"]
        self.assertEqual(body["job_config"]["ccr"]["events"][0]["data"]["message"]["content"], "three")

    async def test_a_task_that_was_deleted_is_made_again(self):
        await self.first()
        self.put("tasks.json", {"trig_9": {}})  # Not ours.
        other = self.chat()
        task = self.send("three", other)
        await self.until(lambda: self.calls("run"))
        self.log(self.done("Yes."))
        self.copy(("user", "three"), ("assistant", "Yes."))
        await task
        self.assertEqual((self.last(other), len(self.calls("create"))), (("completed", None), 1))
        self.assertEqual(self.store._read("SELECT trigger FROM cloud_tasks")[0]["trigger"], "trig_2")

    async def test_a_long_answer_is_whole_or_says_where_it_goes_on(self):
        long = "word " * 300
        task = self.send("one")
        await self.sent()
        self.copy(("user", "one"), ("assistant", long + "end"))
        self.log(self.done(long + "\u2026 [+3 chars]"))
        await task
        self.assertEqual(self.said()[-1], long + "end")
        self.put("rows.json", [])
        with patch("cloud_tasks.asyncio.sleep", AsyncMock()):
            short = await cloud_tasks.full(AsyncMock(return_value=(1, "", "")), "claude", {}, str(self.home), SID, REPO,
                                           "one", "It is \u2026 [+3 chars]")
        self.assertEqual(short, "It is\u2026\n\n" + PAGE)

    async def test_an_answer_keeps_its_code_and_its_end(self):
        code = "```js\nconst token = await getToken(user);\n```\n"
        key = "ghp_" + "a1B2" * 9
        text = code + "Found " + key + "\n" + "word " * 14000 + "\nThe end.\nJAVIS_BRANCH: claude/fix"
        task = self.send("one")
        await self.sent()
        self.copy(("user", "one"), ("assistant", text))
        self.log(self.done(code[:20] + "\u2026 [+70000 chars]"))
        with patch("cloud_results.track") as track:
            await task
        track.assert_called_once()
        said = self.said()[-1]
        self.assertTrue(said.startswith(code) and said.endswith("The end."))
        self.assertNotIn(key, said)
        self.assertLess(len(said), 61000)

    async def test_the_branch_of_the_answer_is_taken(self):
        task = self.send("one")
        await self.sent()
        self.copy(("user", "one"), ("assistant", "Done.\nJAVIS_BRANCH: claude/fix"))
        self.log(self.done("Done. JAVIS_BRANCH: claude/fix"))
        with patch("cloud_results.track") as track:
            await task
        track.assert_called_once()
        self.assertEqual(self.said()[-1], "Done.")


PNG, JPG = ("png", b"\x89PNG\r\n\x1a\nfirst"), ("jpg", b"\xff\xd8\xffsecond")


def image(kind, raw):
    return dict(type="image", source=dict(type="base64", media_type="image/" + kind,
                                          data=base64.b64encode(raw).decode()))


class Images(Chat):
    """The CLI takes no image into a session on the web. A task does, for a new session and for one that exists."""
    def content(self, call):
        return call["given"]["body"]["job_config"]["ccr"]["events"][0]["data"]["message"]["content"]

    async def answer(self, task, asked, text):
        await self.sent()
        self.copy(("user", asked), ("assistant", text))
        self.log("user: " + asked, "user: [image]", self.done(text))
        await task

    async def test_in_the_first_message(self):
        await self.answer(self.send("what is this", images=[PNG, JPG]), "what is this", "A login page.")
        self.assertEqual((self.last(), self.said()), (("completed", None), ["what is this", "A login page."]))
        self.assertEqual(self.content(self.calls("create")[0]),
                         [dict(type="text", text="what is this"), image("png", PNG[1]), image("jpeg", JPG[1])])
        self.assertNotIn("persistent_session_id", self.calls("create")[0]["given"]["body"])
        # Every look at the list of tasks would carry the images along.
        self.assertEqual([c for c in self.calls() if c in ("create", "update", "run")], ["create", "run", "update"])
        self.assertEqual(self.content(self.calls("update")[0]), "what is this")

    async def test_in_later_messages_of_the_same_session(self):
        await self.first()
        await self.answer(self.send("and this", images=[PNG]), "and this", "A menu.")
        await self.answer(self.send("this too", images=[JPG]), "this too", "A chart.")
        self.assertEqual((self.last(), self.said()[-1]), (("completed", None), "A chart."))
        self.assertEqual(self.calls("message"), [])
        made, = self.calls("create")
        self.assertEqual([made["given"]["body"].get(k) for k in ("persist_session", "persistent_session_id")],
                         [True, SID])
        self.assertEqual([self.content(c) for c in self.calls("update")],
                         ["and this", [dict(type="text", text="this too"), image("jpeg", JPG[1])], "this too"])
        self.assertEqual({c["given"]["trigger_id"] for c in self.calls("run", "update")}, {"trig_2"})
        self.assertEqual({r["remote_id"] for r in self.store._read("SELECT remote_id FROM cloud_runs")}, {SID})

        task = self.send("only words")
        await self.sent()
        self.copy(("user", "only words"), ("assistant", "Fine."))
        self.log("user: only words", self.done("Fine."))
        await task
        self.assertEqual((self.said()[-1], len(self.calls("message"))), ("Fine.", 1))
        other = self.chat()
        task = self.send("new chat", other)
        await self.until(lambda: other.recent()["remote_id"])
        self.log(self.done("New."))
        await task
        self.assertEqual(self.calls("run")[-1]["given"]["trigger_id"], "trig_1", "a new chat opens its own session")

    async def test_a_run_without_a_reply_is_not_repeated(self):
        await self.first()
        self.refuse(run="die")
        with patch("cloud_tasks.START_LIMIT", 0.2):
            await self.send("two", images=[PNG])
        self.assertEqual(self.last(), ("unknown", "claudeUnsure"))
        self.assertEqual(len(self.calls("run")), 1)

    async def test_an_answer_from_another_session_is_not_waited_for(self):
        await self.first()
        self.refuse(run=[200, dict(session_id="cse_02def")])
        with patch("cloud_tasks.START_LIMIT", 0.2):
            await self.send("two", images=[PNG])
        self.assertEqual(self.last(), ("unknown", "claudeUnsure"))
        self.assertEqual(self.db.recent()["remote_id"], SID)

    async def test_the_answer_comes_also_when_the_images_stay_in_the_task(self):
        await self.first()
        (self.home / "tasks.json").unlink()
        self.refuse(update=[500, {}])
        await self.answer(self.send("two", images=[PNG]), "two", "Yes.")
        self.assertEqual((self.last(), self.said()[-1]), (("completed", None), "Yes."))


class Stopping(Chat):
    async def test_stop_is_a_message_to_the_session(self):
        task = self.send("one")
        await self.sent()
        self.log("assistant: I start.", 'tool_use Bash: {"command":"sleep 100"}')
        await self.until(lambda: any(f["type"] == "tool_call" for f in self.frames))
        self.assertTrue(cloud_runner.stop(self.db.sid))
        await self.until(lambda: self.calls("message"))
        self.assertEqual(self.calls("message")[0]["text"], cloud_tasks.STOP)
        self.assertFalse(task.done(), "Claude has not stopped yet")
        self.log(self.done("Stopped."))
        await task
        self.assertEqual((self.last(), self.said()), (("canceled", None), ["one"]))

    async def test_a_session_that_does_not_react_is_said(self):
        task = self.send("one")
        await self.sent()
        with patch("cloud_tasks.STOP_LIMIT", 0.2):
            cloud_runner.stop(self.db.sid)
            await task
        self.assertEqual(self.last(), ("unknown", "stopUnsure"))

    async def test_stop_before_the_message_left(self):
        with patch("cloud_tasks.environment", AsyncMock(
                side_effect=lambda *a: cloud_runner.stop(self.db.sid) and "env_app")):
            await self.send("one")
        self.assertEqual(self.last(), ("canceled", None))
        self.assertEqual(self.calls("create", "run"), [])
        self.assertIsNone(self.db.get()["locked_at"])


class Restart(Chat):
    async def down(self, task):
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        self.assertEqual(cloud_tasks._bridges, {})

    async def test_javis_goes_on_reading_after_a_restart(self):
        task = self.send("one")
        await self.sent()
        self.log('tool_use Bash: {"command":"ls"}', "tool_result: ok")
        await self.until(lambda: any(f["type"] == "tool_result" for f in self.frames))
        await self.down(task)
        self.copy(("user", "one"), ("assistant", "Done."))
        self.log('tool_use Read: {"file_path":"/a/b.py"}', self.done("Done."))
        await cloud_runner.resume(self.store, self.publish)
        await asyncio.gather(*cloud_runner._tasks)
        self.assertEqual((self.last(), self.said()), (("completed", None), ["one", "Done."]))
        self.assertEqual([f["detail"] for f in self.frames if f["type"] == "tool_call"], ["ls", "/a/b.py"])
        self.assertEqual(len(self.calls("run")), 1)

    async def test_a_message_with_files_after_a_restart(self):
        """The chat keeps the files in front of the words, and Claude has only the words."""
        b = self.db.select(dict(self.PICK), 0)
        cloud_runner.dispatch(self.db, b, b["revision"], "r", "one", self.publish, ("", [PNG]), ["a.png"])
        await self.sent()
        kept = self.said()[0]
        self.assertTrue(kept.startswith("[File đính kèm để ĐỌC (đường dẫn):\n- ") and kept.endswith("a.png\n]\n\none"), kept)
        self.assertNotIn("a.png", json.dumps(self.calls("create")))
        self.assertEqual(self.store.get_session(self.db.sid)["title"], "one")
        await self.down(next(iter(cloud_runner._tasks)))
        self.copy(("user", "one"), ("assistant", "Done."))
        self.log(self.done("Done."))
        await cloud_runner.resume(self.store, self.publish)
        await asyncio.gather(*cloud_runner._tasks)
        self.assertEqual((self.last(), self.said()), (("completed", None), [kept, "Done."]))
        self.assertEqual(self.rang.await_args.args[3], "one")

    async def test_a_later_message_with_files_keeps_the_name_of_the_chat(self):
        task = self.send("fix the login")
        await self.sent()
        self.log(self.done("Done."))
        await task
        b = self.db.get()
        cloud_runner.dispatch(self.db, b, b["revision"], "r", "look at this", self.publish, ("", [PNG]), ["a.png"])
        await self.until(lambda: len(self.said()) == 3)
        self.assertFalse(self.store.get_session(self.db.sid)["title"])
        await self.down(next(iter(cloud_runner._tasks)))

    async def test_stop_while_the_checks_fail_after_a_restart(self):
        """The network is not back yet. Claude hears of Stop as soon as it can be reached."""
        task = self.send("one")
        await self.sent()
        await self.down(task)
        ready, tries = cloud_policy.verified.return_value, []

        def verified(*_, **__):
            tries.append(1)
            if len(tries) < 3:
                raise cs.Conflict("login")
            return ready
        with patch("cloud_policy.verified", side_effect=verified), patch("cloud_process.RESUME_CHECKS", (0.1, 0.1, 0.1)):
            await cloud_runner.resume(self.store, self.publish)
            await self.until(lambda: tries)
            cloud_runner.stop(self.db.sid)
            await self.until(lambda: self.calls("message"))
            self.assertEqual(self.calls("message")[0]["text"], cloud_tasks.STOP)
            self.log("user: " + cloud_tasks.STOP, self.done("Stopped."))
            await asyncio.gather(*cloud_runner._tasks)
        self.assertEqual(self.last(), ("canceled", None))
        states = [json.loads(e["payload"]) if isinstance(e["payload"], str) else e["payload"]
                  for e in self.db.events(self.db.recent()["run_id"]) if e["type"] == "status"]
        self.assertTrue(any(s.get("recovering") for s in states))


class Linked(Chat):
    """An update from a Javis where a project was linked by hand: its sessions told Javis everything through hooks."""
    OPENING = "Start from the branch dev of org/app: fetch it and switch to it first. "

    def was(self, text, status, error=None, answer=None, steps=(), stopping=False, turn=True, ago=0, took=0):
        """One message, the way the old version left it. It was sent `ago` seconds before now and was over after `took`."""
        b = self.db.get()
        if not b.get("locked_at"):
            b = self.db.select(self.PICK, b.get("revision", 0))
        run = self.db.accept(b, b["revision"], f"{text} {ago}", prompt=text)["run_id"]
        self.db.record(run, "thread", {"url": PAGE, "status": "submitted"}, remote_id=SID, url=PAGE)
        if turn:
            self.db.record(run, "turn", {})
        for step in steps:
            self.db.record(run, "tool_call", step)
        if answer:
            self.store.append_message(self.db.sid, "assistant", answer)
            self.db.record(run, "response", {"content": answer})
        self.db.record(run, "status", dict(status=status, error=error or "", stopping=stopping), status=status, error=error)
        self.store._write(lambda c: c.execute("UPDATE cloud_runs SET created_at=?,updated_at=? WHERE run_id=?", (
            time.time() - ago, time.time() - ago + took, run)))
        return run

    def at(self, ago, *lines):
        """Lines of the log from that many seconds before now."""
        with open(self.home / "log.txt", "a") as f:
            f.writelines(f"[{cloud_tasks._stamp(time.time() - ago)[:-7]}Z] {line}\n" for line in lines)

    def link(self, *keys):
        def save(c):
            c.execute("CREATE TABLE IF NOT EXISTS cloud_links (id TEXT PRIMARY KEY, trigger TEXT, token TEXT, created REAL)")
            for key in keys or ("org/app", "key:org/app"):
                c.execute("INSERT INTO cloud_links VALUES(?,?,?,?)", (key, "trig_old", "secret", 1.0))
        self.store._write(save)

    async def update(self):
        await cloud_runner.resume(self.store, self.publish)
        await asyncio.wait_for(asyncio.gather(*cloud_runner._tasks), 20)

    async def test_an_answer_that_never_got_through_is_fetched(self):
        self.link()
        self.was("one", "unknown", "noReport")
        self.log("user: " + self.OPENING + "one", 'tool_use Bash: {"command":"ls"}', self.done("Done \u2026 [+9 chars]"))
        self.copy(("user", self.OPENING + "\n\none"), ("assistant", "Done\n\nand told."))
        await self.update()
        self.assertEqual((self.last(), self.said()), (("completed", None), ["one", "Done\n\nand told."]))
        self.assertEqual([f["detail"] for f in self.frames if f["type"] == "tool_call"], ["ls"])
        self.assertEqual(self.calls("run", "message"), [], "nothing is sent again")
        self.assertEqual(self.store._read("SELECT name FROM sqlite_master WHERE name='cloud_links'"), [])
        await self.update()
        self.assertEqual(self.said(), ["one", "Done\n\nand told."])

    async def test_a_turn_under_way_at_the_update(self):
        self.link()
        self.was("one", "completed", answer="First.")
        self.was("two", "running", steps=[dict(tool="Bash", detail="ls")])
        self.log("user: " + self.OPENING + "one", self.done("First."), "user: two", self.done("Second."))
        self.copy(("user", "one"), ("assistant", "First."), ("user", "two"), ("assistant", "Second."))
        self.refuse(get_run_log=[500, {}])
        await cloud_runner.resume(self.store, self.publish)
        await self.until(lambda: self.calls("get_run_log"))
        self.refuse()
        await asyncio.gather(*cloud_runner._tasks)
        self.assertEqual((self.last(), self.said()), (("completed", None), ["one", "First.", "two", "Second."]))

    async def test_a_message_that_still_waits_behind_another_turn(self):
        """The same words as before, too: the older answer is not taken for the new one."""
        self.link()
        self.was("start", "completed", answer="Started.", ago=500, took=100)
        self.was("go on", "completed", answer="Step 1.", ago=300, took=100)
        run = self.was("go on", "running", ago=100)
        self.at(490, "user: " + self.OPENING + "start", self.done("Started."))
        self.at(290, "user: go on")
        self.at(210, self.done("Step 1."))
        self.at(105, "user: typed on the page")
        await cloud_runner.resume(self.store, self.publish)
        await self.until(lambda: len(self.turns(run)) == 2)
        self.log(self.done("For the page."), "user: go on", self.done("Step 2."))
        self.copy(("user", "go on"), ("assistant", "Step 1."), ("user", "go on"), ("assistant", "Step 2."))
        await asyncio.gather(*cloud_runner._tasks)
        self.assertEqual(self.said()[-3:], ["Step 1.", "go on", "Step 2."])
        # Another restart finds the place in the notes.
        self.assertTrue(cloud_tasks._left(self.store, dict(run_id=run, updated_at=0))[2])

    async def test_a_command_is_known_by_its_place(self):
        """The log does not show it the way it was typed."""
        self.link()
        self.was("one", "completed", answer="First.", ago=300, took=100)
        self.was("/review", "running", ago=100)
        self.at(290, "user: " + self.OPENING + "one")
        self.at(210, self.done("First."))
        self.at(99, "user: Review the changes of this branch", self.done("All good."))
        await self.update()
        self.assertEqual((self.last(), self.said()[-1]), (("completed", None), "All good."))

    async def test_the_log_stays_out_of_reach(self):
        self.link()
        self.was("one", "running")
        self.refuse(get_run_log=[401, {}])
        await self.update()
        self.assertEqual(self.last(), ("unknown", "login"))

    async def test_stop_while_the_log_is_out_of_reach(self):
        self.link()
        self.was("one", "running")
        self.refuse(get_run_log=[500, {}])
        await cloud_runner.resume(self.store, self.publish)
        await self.until(lambda: self.calls("get_run_log"))
        cloud_runner.stop(self.db.sid)
        await self.until(lambda: self.calls("message"))
        self.assertEqual(self.calls("message")[0]["text"], cloud_tasks.STOP)
        self.refuse()
        self.log("user: " + self.OPENING + "one", "user: " + cloud_tasks.STOP, self.done("Stopped."))
        await asyncio.gather(*cloud_runner._tasks)
        self.assertEqual(self.last(), ("canceled", None))

    async def test_a_session_that_ended_long_ago_leaves_the_chat_free(self):
        self.link()
        self.was("one", "unknown", "silent", ago=3 * 86400)
        self.at(3 * 86400 - 10, "user: " + self.OPENING + "one", "assistant: I start.")
        await self.update()
        self.assertEqual(self.last(), ("unknown", "silent"))
        self.rang.assert_not_awaited()

    async def test_a_session_of_an_old_task_is_known_to_work(self):
        """A long command writes nothing until it is done."""
        self.link()
        self.was("one", "running", ago=7200)
        self.at(7000, "user: " + self.OPENING + "one", 'tool_use Bash: {"command":"make"}')
        self.put("tasks.json", {"trig_old": {}})
        self.put("runs.json", [dict(id="cse_01abc", worker_status="running")])
        await cloud_runner.resume(self.store, self.publish)
        await self.until(lambda: self.calls("list_runs"))
        self.assertEqual(self.calls("list_runs")[0]["given"]["trigger_id"], "trig_old")
        self.log(self.done("Built."))
        await asyncio.gather(*cloud_runner._tasks)
        self.assertEqual(self.last(), ("completed", None))

    async def test_a_question_that_was_answered_on_the_page_of_claude(self):
        self.link()
        self.was("one", "needs_input", ago=60)
        self.at(50, "user: " + self.OPENING + "one", self.done("Allowed and done."))
        await self.update()
        self.assertEqual((self.last(), self.said()[-1]), (("completed", None), "Allowed and done."))

    async def halted(self, *left, **how):
        """Stop went out with the next report of the session, which has no reader any more."""
        self.link()
        self.was("one", *left, **how)
        self.log("user: " + self.OPENING + "one")
        await cloud_runner.resume(self.store, self.publish)
        await self.until(lambda: self.calls("message"))
        self.assertEqual(self.calls("message")[0]["text"], cloud_tasks.STOP)
        self.log("user: " + cloud_tasks.STOP, self.done("Stopped."))
        await asyncio.wait_for(asyncio.gather(*cloud_runner._tasks), 20)
        self.assertEqual((self.last(), self.said()), (("canceled", None), ["one"]))

    async def test_a_stop_right_before_the_update_reaches_claude(self):
        await self.halted("running", stopping=True)

    async def test_a_stop_javis_was_not_sure_of_reaches_claude(self):
        await self.halted("unknown", "stopUnsure")

    async def test_clocks_that_differ(self):
        """The place comes from the last answer the chat has, one to a message typed on claude.ai included."""
        self.link()
        self.was("start", "completed", answer="Started.", ago=900, took=100)
        self.store.append_message(self.db.sid, "assistant", "Done.")
        self.was("go on", "running", ago=100)
        # The log is two minutes behind.
        self.at(1010, "user: " + self.OPENING + "start", self.done("Started."))
        self.at(500, "user: go on", self.done("Done."))
        self.at(220, "user: go on", self.done("Done."))
        await self.update()
        self.assertEqual((self.last(), self.said()), (("completed", None), ["start", "Started.", "Done.", "go on", "Done."]))

    async def test_an_answer_the_log_shows_differently(self):
        self.link()
        self.was("start", "completed", answer="Key [hidden].", ago=3000, took=100)
        self.was("go on", "running", ago=100)
        self.at(2990, "user: " + self.OPENING + "start")
        self.at(2900, self.done("The key x."))
        self.at(2000, "user: go on", self.done("For the page."))
        self.at(99, "user: go on", self.done("Second."))
        await self.update()
        self.assertEqual(self.said()[-1], "Second.")

    async def test_a_session_that_is_gone(self):
        self.link()
        self.was("one", "unknown", "noReport", ago=5 * 86400)
        self.refuse(get_run_log=[404, dict(error=dict(message="not found"))])
        await self.update()
        self.assertEqual(self.last(), ("unknown", "silent"))

    async def test_a_restart_without_a_network(self):
        """The CLI says it with the same code as a refusal. That is no reason to give the answer up."""
        task = self.send("one")
        await self.sent()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        self.refuse(get_run_log="Unable to connect to the API (ECONNRESET)")
        before = len(self.calls("get_run_log"))
        await cloud_runner.resume(self.store, self.publish)
        await self.until(lambda: len(self.calls("get_run_log")) > before + cloud_tasks.RETRIES + 2)
        self.refuse()
        self.log(self.done("Done."))
        await asyncio.gather(*cloud_runner._tasks)
        self.assertEqual((self.last(), self.said()), (("completed", None), ["one", "Done."]))

    async def test_an_old_answer_that_begins_like_the_last_one(self):
        self.link()
        answers = ["Done.", "Second answer.", "Done. The PR is open."]
        for n, answer in enumerate(answers):
            self.was("go on", "completed", answer=answer, ago=500 - n * 100, took=50)
            self.at(490 - n * 100, "user: " + (self.OPENING if not n else "") + "go on")
            self.at(450 - n * 100, self.done(answer))
        self.was("go on", "running", ago=100)
        self.at(99, "user: go on", self.done("Fourth."))
        await self.update()
        self.assertEqual([t for t in self.said() if t != "go on"], [*answers, "Fourth."])
        task = self.send("next")
        await self.sent()
        self.log("user: next", self.done("Fifth."))
        await task
        self.assertEqual([t for t in self.said() if t not in ("go on", "next")], [*answers, "Fourth.", "Fifth."])

    async def test_a_report_after_an_answer_that_was_fetched(self):
        """Also behind an answer that named a branch, a line the chat does not show."""
        self.link()
        self.was("one", "running", ago=600)
        self.at(590, "user: " + self.OPENING + "one", self.done("Started. JAVIS_BRANCH: claude/fix"))
        with patch("cloud_process.track_branch", AsyncMock()):
            await self.update()
            self.at(100, self.done("The build is broken."))
            task = self.send("two")
            await self.sent()
            self.log("user: two", self.done("Fixed."))
            await task
        self.assertEqual(self.said(), ["one", "Started.", "two", "The build is broken.", "Fixed."])
        self.assertEqual(self.calls("message")[0]["text"], "two" + cloud_tasks.FINISH)

    async def test_what_came_after_the_answer_is_not_lost(self):
        """Linked sessions answered "I report later". The next message brings that report and tells them to wait."""
        self.link()
        self.was("one", "completed", answer="Started, I report later.", ago=600, took=100)
        self.at(590, "user: " + self.OPENING + "one", self.done("Started, I report later."))
        self.at(300, self.done("The build is broken."))
        await self.update()
        for text in ("two", "three"):
            task = self.send(text)
            await self.sent()
            self.log("user: " + text, self.done("Fixed " + text))
            await task
        self.assertEqual(self.said(), ["one", "Started, I report later.", "two", "The build is broken.", "Fixed two",
                                       "three", "Fixed three"])
        self.assertEqual([c["text"] for c in self.calls("message")], ["two" + cloud_tasks.FINISH, "three"])

    async def test_what_is_left_alone(self):
        self.link()
        old = self.was("one", "unknown", "noReport")
        self.was("two", "failed", "taskModel")
        await self.update()
        errors = dict((r["run_id"], r["error"]) for r in self.store._read("SELECT run_id,error FROM cloud_runs"))
        self.assertEqual(errors.pop(old), "silent", "the chat went on without it")
        self.assertEqual(list(errors.values()), ["chooseModel"])
        self.db = self.chat()
        self.link()
        self.was("three", "unknown", "silent", turn=False)
        await self.update()
        self.assertEqual(self.last(), ("unknown", "silent"), "nobody knows whether Claude got it")
        self.assertEqual(self.calls(), [])
        for code in errors.values():
            self.assertIn("execution." + code, json.loads((ROOT / "dashboard/i18n/vi.json").read_text(encoding="utf-8")))

    async def test_the_chat_and_the_project_go_on(self):
        """A later message goes into the session of the chat. A new chat gets a task that is not tied to the link."""
        self.link("org/app", "key:org/app", "old:org/gone")
        self.was("one", "completed", answer="First.")
        self.store._write(lambda c: c.executemany("INSERT INTO cloud_tasks VALUES(?,?,1)", [
            ("me/org/app", "trig_1"), ("me/org/gone", "trig_2"), ("me/my_org/app", "trig_3")]))
        self.put("tasks.json", {"trig_old": Where.task(REPO, "env_link", cloud_tasks.LINKED + " about this repository.")})
        self.log("user: " + self.OPENING + "one", self.done("First."))
        await self.update()
        task = self.send("two")
        await self.sent()
        self.log("user: two", self.done("Second."))
        await task
        self.assertEqual((self.said(), len(self.calls("message"))), (["one", "First.", "two", "Second."], 1))
        self.db = self.chat()
        task = self.send("new")
        await self.sent()
        self.log(self.done("New."))
        await task
        made, = self.calls("create")
        self.assertEqual(made["given"]["body"]["job_config"]["ccr"]["environment_id"], "env_app")
        self.assertEqual({r["id"]: r["trigger"] for r in self.store._read("SELECT * FROM cloud_tasks")}, {
            "me/org/app": "trig_2", "me/my_org/app": "trig_3", "old/me/org/app": "trig_1", "old/me/org/gone": "trig_2",
            "old/link/org/app": "trig_old"})


class Refused(Chat):
    async def fails(self, code, **answers):
        self.refuse(**answers)
        await self.send("one")
        self.assertEqual(self.last(), ("failed", code))
        self.assertIsNone(self.db.get()["locked_at"], "the chat is free to start over")
        self.assertEqual(self.said(), ["one"])

    async def test_nothing_runs_unless_the_message_is_in(self):
        wrong = dict(error=dict(message="Bad sk-ant-oat01-" + "y" * 30))
        for answer, code in (([400, wrong], "failed"), ([401, {}], "login"), ([429, {}], "claudeLimit"),
                             ([500, {}], "claudeOffline"), ("die", "claudeOffline"), ("unknown", "claudeTool"),
                             ("Not logged in. Please run /login", "login")):
            with self.subTest(code=code, answer=answer):
                self.db = self.chat()
                await self.fails(code, create=answer)
        self.assertEqual(self.calls("run"), [])
        self.assertNotIn("y" * 9, json.dumps(self.frames))
        self.assertEqual(self.store._read("SELECT * FROM cloud_tasks"), [])

    async def test_an_old_message_never_runs(self):
        await self.first()
        self.db = self.chat()
        await self.fails("claudeOffline", update=[500, {}])
        self.assertEqual(self.calls("run"), [])

    async def test_a_project_claude_may_not_open(self):
        text = "The account has no access to a repository of this task. Allow it at " + GRANT + " and retry."
        await self.fails("claudeRepo", create=[403, dict(error=dict(message=text))])
        self.assertEqual(self.detail(), GRANT)

    async def test_a_run_without_a_reply_is_not_repeated(self):
        for answer in ("die", [502, {}], [200, {}]):
            with self.subTest(answer=answer):
                self.db = self.chat()
                self.refuse(run=answer)
                (self.home / "calls.jsonl").unlink(missing_ok=True)
                await self.send("one")
                self.assertEqual(self.last(), ("failed", "claudeUnsure"))
                self.assertEqual(len(self.calls("run")), 1)

    async def test_no_program(self):
        with patch("cloud_policy.verified", return_value=(str(self.home / "none"), "", cloud_policy.DIRECT, "me")):
            await self.fails("cli")

    async def test_a_branch_claude_does_not_find(self):
        task = self.send("one")
        await self.sent()
        self.log('result: error_during_execution is_error=true turns=0 duration=0s errors=["The requested branch or '
                 'commit was not found in the git_repository source."]')
        await task
        self.assertEqual(self.last(), ("failed", "noBranch"))
        self.assertIsNone(self.db.get()["locked_at"], "another branch can be chosen")

    async def test_a_hook_of_the_project_refuses_the_message(self):
        """Claude Code calls that a success, and its text is not an answer of Claude."""
        for text, why in (
                ("UserPromptSubmit operation blocked by hook: [command hook 1]: Needs a ticket. Original prompt: one", "Needs a ticket."),
                ("UserPromptSubmit operation blocked by hook: [sh -c 'exit 2']: No stderr output Original prompt: one", ""),
                ("UserPromptExpansion operation blocked by hook: Needs a ticket", "Needs a ticket"),
                ("UserPromptSubmit operation blocked by hook: [sh check.sh]: [JIRA] Needs a ticket", "[JIRA] Needs a ticket"),
                ("UserPromptSubmit operation blocked by hook: [node -e 'long \u2026 [+90 chars]", ""),
                ("Operation stopped by hook: [policy] closed today", "[policy] closed today")):
            with self.subTest(text=text):
                self.db = self.chat()
                task = self.send("one")
                await self.sent()
                self.log("init: model=opus", self.done(text))
                await task
                self.assertEqual((self.last(), self.detail(), self.said()), (("failed", "hookBlocked"), why, ["one"]))
                self.assertTrue(self.db.get()["locked_at"], "another message may pass")

    async def test_a_hook_refuses_a_later_message(self):
        """The log may leave out a message that Claude never saw. The refusal repeats it, perhaps cut short."""
        task = self.send("one")
        await self.sent()
        self.log(self.done("Done."))
        await task
        refused = "UserPromptSubmit operation blocked by hook: "
        for turn, (typed, copy) in enumerate((("two\nlines", "two lines Attachment 1: notes.txt"), ("three\nlines", "three \u2026 [+6 chars]")), 1):
            task = self.send(typed)
            await self.until(lambda: len(self.calls("message")) == turn)
            self.log(self.done(refused + "Not yours Original prompt: another message"),
                     self.done(refused + "Needs a ticket Original prompt: " + copy))
            await task
            self.assertEqual((self.last(), self.detail()), (("failed", "hookBlocked"), "Needs a ticket"))

    async def test_an_answer_about_a_hook_is_an_answer(self):
        text = "UserPromptSubmit operation blocked by hook: that line comes from .claude/settings.json"
        task = self.send("one")
        await self.sent()
        self.copy(("user", "one"), ("assistant", text))
        self.log("assistant: " + text, self.done(text))
        await task
        self.assertEqual((self.last(), self.said()), (("completed", None), ["one", text]))

    async def test_a_later_message_that_did_not_arrive(self):
        await self.first()
        self.refuse(message=dict(ok=False, error="The session was archived"))
        await self.send("two")
        self.assertEqual((self.last(), self.detail()), (("failed", "failed"), "The session was archived"))
        self.assertTrue(self.db.get()["locked_at"], "the session is still that of the chat")

    async def test_a_later_message_with_an_unknown_fate(self):
        await self.first()
        self.refuse(message="lost")
        with patch("cloud_tasks.START_LIMIT", 0.2):
            await self.send("two")
        self.assertEqual(self.last(), ("unknown", "claudeUnsure"))
        self.assertEqual(self.turns(self.db.recent()["run_id"]), [])
        task = self.send("three")
        await self.until(lambda: len(self.calls("message")) == 2)
        self.copy(("user", "three"), ("assistant", "Here."))
        self.log("user: three", self.done("Here."))
        await task
        self.assertEqual((self.last(), self.said()[-1]), (("completed", None), "Here."))

    async def test_a_session_that_says_nothing(self):
        task = self.send("one")
        await self.sent()
        self.log("init: model=opus")
        self.put("runs.json", [dict(id="cse_01abc", worker_status="running")])
        with patch("cloud_tasks.QUIET_LIMIT", 0.1):
            await asyncio.sleep(0.4)
            self.assertFalse(task.done(), "a long command writes nothing until it is done")
            self.put("runs.json", [dict(id="cse_01abc", worker_status="idle")])
            await task
        self.assertEqual(self.last(), ("unknown", "silent"))


class Reading(unittest.IsolatedAsyncioTestCase):
    def test_lines(self):
        lines = cloud_tasks.parse('{"session_id":"cse_1"}\n[2026-12-27T07:46:10.5Z] user: Hello: you\nnoise\n'
                                  '[2026-12-27T07:46:11Z] tool_use Bash: {"command":"ls"}\n'
                                  '[2026-12-27T07:46:12.123456Z] tool_result[error]: no')
        self.assertEqual(lines, [("2026-12-27T07:46:10.500000000", "user", "Hello: you"),
                                 ("2026-12-27T07:46:11.000000000", "tool_use Bash", '{"command":"ls"}'),
                                 ("2026-12-27T07:46:12.123456000", "tool_result[error]", "no")])

    def test_a_step_that_was_cut(self):
        self.assertEqual(cloud_tasks._step("tool_use Bash", '{"command":"npm test","description":"Run \u2026 [+9 chars]'),
                         dict(tool="Bash", detail="Run\u2026"))
        self.assertEqual(cloud_tasks._step("tool_use Bash", '{"command":"npm test","timeout":5}')["detail"], "npm test")

    def test_how_a_turn_ends(self):
        def failed(text):
            return cloud_tasks.ending("error is_error=true errors=" + json.dumps([text]), "")[:3]
        for text, code in (("You've hit your weekly limit", "quota"), ("Please run /login", "login"),
                           ("The model does not exist", "chooseModel")):
            self.assertEqual(failed(text), ("failed", code, ""))
        self.assertEqual(failed("You've hit your session limit \u00b7 resets 3pm")[2], "")
        self.assertIn(":00", failed("You've hit your session limit \u00b7 resets 3pm (UTC)")[2])
        self.assertEqual(failed("Broken pipe"), ("failed", "failed", "Broken pipe"))
        self.assertEqual(failed("Request interrupted by user")[0], "canceled")
        self.assertEqual(cloud_tasks.ending("success is_error=false \u2014 ", "")[:2], ("unknown", "silent"))
        self.assertEqual(cloud_tasks.ending("success is_error=false \u2014 It is \u2026 [+9 chars]", "It is long")[3],
                         "It is long")

    async def test_pages_of_the_log(self):
        pages = {"": ("[2026-01-01T00:00:03Z] user: c", "2"), "2": ("[2026-01-01T00:00:02Z] user: b", "1"),
                 "1": ("[2026-01-01T00:00:01Z] user: a", None)}
        asked = []

        async def call(action, session_id, cursor=""):
            asked.append(cursor)
            return 200, dict(next_cursor=pages[cursor][1]), pages[cursor][0]
        api = types.SimpleNamespace(call=call)

        async def texts(*after):
            asked.clear()
            return [line[2] for line in await cloud_tasks.log(api, SID, *after)], len(asked)
        self.assertEqual(await texts(), (["c"], 1))
        self.assertEqual(await texts("2026-01-01T00:00:02.000000000"), (["b", "c"], 2))
        self.assertEqual(await texts(""), (["a", "b", "c"], 3))


class Where(unittest.IsolatedAsyncioTestCase):
    """The environment of the first task of a project."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)

    @staticmethod
    def task(repo, where, prompt="Sum up the day"):
        return dict(job_config=dict(ccr=dict(environment_id=where, session_context=dict(sources=[
            dict(git_repository=dict(url=f"https://github.com/{repo}"))]), events=[
                dict(data=dict(message=dict(role="user", content=prompt)))])))

    async def pick(self, *tasks, known=(), repo=REPO):
        api = types.SimpleNamespace(call=AsyncMock(return_value=(200, dict(data=list(tasks)), "")))
        with patch("cloud_tasks.environments", AsyncMock(return_value=list(known))):
            return await cloud_tasks.environment(api, None, "claude", {"CLAUDE_CONFIG_DIR": str(self.home)}, "", repo)

    async def test_order(self):
        known = [("env_x", "Other"), ("env_d", "Default"), ("env_n", "My-App")]
        self.assertEqual(await self.pick(known=known, repo="org/my_app"), "env_n")
        self.assertEqual(await self.pick(known=known), "env_d")
        self.assertEqual(await self.pick(known=known[:1]), "env_x")
        self.assertEqual(await self.pick(self.task("org/else", "env_e")), "env_e")
        with self.assertRaisesRegex(SendError, "claudeSetup"):
            await self.pick()
        (self.home / "settings.json").write_text('{"remote":{"defaultEnvironmentId":"env_s"}}')
        self.assertEqual(await self.pick(known=known), "env_s")
        self.assertEqual(await self.pick(self.task("Org/App.git", "env_t"), known=known), "env_t")

    async def test_the_environment_of_an_old_link_comes_last(self):
        old = self.task(REPO, "env_l", "This task is " + cloud_tasks.LINKED + " about this repository.")
        ours = self.task(REPO, "env_l")
        known = [("env_l", "Default"), ("env_x", "Other")]
        self.assertEqual(await self.pick(old, ours, known=[("env_l", "App link"), ("env_d", "Default")]), "env_d")
        self.assertEqual(await self.pick(old, self.task(REPO, "env_t"), known=known), "env_t")
        # But never the one of another project instead.
        self.assertEqual(await self.pick(old, ours, known=known), "env_l")
        self.assertEqual(await self.pick(old, ours, known=[("env_l", "App link"), ("env_x", "Other")]), "env_l")
        (self.home / "settings.json").write_text('{"remote":{"defaultEnvironmentId":"env_l"}}')
        self.assertEqual(await self.pick(old, known=known), "env_l")


if __name__ == "__main__":
    unittest.main()
