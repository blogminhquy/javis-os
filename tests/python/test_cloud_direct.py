"""Codex Cloud straight from the chat: no check beforehand, no lost answers, no dead chats.

The CLI is a stand-in that speaks the events and stderr lines of codex-cli 0.179.0 (codex-rs/exec). No network."""
from _paths import ROOT  # noqa: F401 - initialize test paths
import asyncio
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

import cloud_codex
import cloud_policy
import cloud_process
import cloud_runner
import cloud_store as cs
import github_api
import secret_redact
import sessions

REPO, SHA = "org/app", "a" * 40
CLI = r'''#!/usr/bin/env python3
import json, os, signal, sys, time
plan = json.load(open(os.environ["CODEX_HOME"] + "/plan.json"))
step = plan.pop(0)
json.dump(plan, open(os.environ["CODEX_HOME"] + "/plan.json", "w"))
text = sys.stdin.read()
with open(os.environ["CODEX_HOME"] + "/calls.jsonl", "a") as f:
    f.write(json.dumps(dict(argv=sys.argv[1:], text=text, git=open(".git/config").read())) + "\n")
def out(**event):
    print(json.dumps(event), flush=True)
sys.stderr.write(step.get("stderr", ""))
if step.get("thread"):
    out(type="thread.started", thread_id=step["thread"])
    if not step.get("untaken"):
        out(type="turn.started")
if step.get("hang"):
    def asked(*_):
        if step.get("angry"):
            print("Error: app-server disconnected: gone", file=sys.stderr)
        if not step.get("deaf"):
            sys.exit(1)
    signal.signal(signal.SIGINT, asked)
    print("{}", flush=True)
    open(os.environ["CODEX_HOME"] + "/ready", "w").close()
    time.sleep(20)
for event in step.get("events", []):
    out(**event)
if step.get("answer"):
    out(type="item.completed", item=dict(id="1", type="agent_message", text=step["answer"]))
    out(type="turn.completed", usage=dict(input_tokens=1))
sys.exit(step.get("code", 0))
'''
A = "01234567-89ab-cdef-0123-456789abcdef"
B = "11234567-89ab-cdef-0123-456789abcdef"
HUMAN = ("WARNING: This thread is configured to ask a human for approval. `codex exec` runs non-interactively and "
         "immediately rejects approval requests it receives.\n- To review requests yourself, run this turn from the TUI.\n")


class Direct(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        exe = self.home / "codex"
        exe.write_text(CLI)
        exe.chmod(0o700)
        self.store = sessions.SessionStore(self.home / "db")
        self.db = cs.Execution(self.store, self.store.create_session(brain="brain"), "brain")
        self.pick = dict(provider="openai-oauth", account_ref="main", model_id="gpt", env_ref=cloud_policy.DIRECT,
                         principal="me", target_preference="cloud", effective_target="cloud", full_name=REPO,
                         base_ref="dev", base_sha=SHA, repo_id=3, github_id=2)
        self.sent = AsyncMock()
        for ctx in (
            patch("cloud_policy.verified", return_value=(str(exe), "--env", cloud_policy.DIRECT, "me")),
            patch("cloud_policy.profile", return_value={"PATH": os.environ["PATH"], "CODEX_HOME": str(self.home)}),
            patch("cloud_policy.recheck_submission"),
            patch.dict("os.environ", JAVIS_CLOUD_PICKER="1"),
            patch("cloud_process.RECOVER_WAIT", 0.05),
            patch("cloud_process.RESUME_DELAY", 0.01),
            patch("cloud_process.RESUME_CHECKS", (0.01, 0.01)),
            patch("cloud_process.TRACK_WAITS", ()),
            patch("cloud_process.WRITE_WAITS", (0.01, 0.01)),
        ):
            ctx.start()
            self.addCleanup(ctx.stop)

    def plan(self, *steps):
        (self.home / "plan.json").write_text(json.dumps(steps))

    def calls(self):
        return [json.loads(line) for line in (self.home / "calls.jsonl").read_text().splitlines()]

    async def turn(self, text, name=None, effort=""):
        b = self.db.get()
        if not b.get("locked_at"):
            b = self.db.select(self.pick, b.get("revision", 0))
        run = self.db.accept(b, b["revision"], name or text, prompt=text)
        await cloud_process.execute(self.db, b, run, text, self.sent, effort=effort)
        return self.db.recent()

    def chat(self):
        return [m["content"] for m in self.store.get_messages(self.db.sid)]

    async def test_first_message_names_project_and_branch_later_ones_do_not(self):
        self.plan(dict(thread=A, answer="done"), dict(thread=A, answer="again"))
        self.assertEqual((await self.turn("fix the login"))["status"], "completed")
        self.assertEqual((await self.turn("and the logout"))["status"], "completed")
        first, second = self.calls()
        self.assertEqual(first["argv"], ["exec", "--cloud", "--json", "--model", "gpt", "-"])
        self.assertIn("https://github.com/org/app.git", first["git"])
        for part in (REPO, "starting branch dev", SHA[:12], "JAVIS_NO_PROJECT"):
            self.assertIn(part, first["text"])
        self.assertTrue(first["text"].endswith("\n\nfix the login"))
        self.assertEqual(second["argv"], ["exec", "resume", "--cloud", "--json", A, "-"])
        self.assertEqual(second["text"], "and the logout")
        self.assertNotIn("remote", second["git"])
        self.assertEqual(self.chat(), ["fix the login", "done", "and the logout", "again"])

    async def test_each_turn_names_its_effort(self):
        self.plan(*[dict(thread=A, answer="done")] * 3)
        with patch("cloud_policy.codex_takes_effort", return_value=True):
            await self.turn("one", effort="high")
            await self.turn("two", effort="low")
        with patch("cloud_policy.codex_takes_effort", return_value=False):
            await self.turn("three", effort="low")
        self.assertEqual([c["argv"] for c in self.calls()], [
            ["exec", "--cloud", "--json", "--model", "gpt", "--effort", "high", "-"],
            ["exec", "resume", "--cloud", "--json", "--effort", "low", A, "-"],
            ["exec", "resume", "--cloud", "--json", A, "-"]])

    async def test_warnings_and_reconnects_do_not_lose_the_answer(self):
        self.plan(dict(thread=A, stderr=HUMAN, answer="kept"),
                  dict(thread=A, events=[dict(type="error", message="stream disconnected, reconnecting")], answer="kept too"))
        self.assertEqual((await self.turn("one"))["status"], "completed")
        self.assertEqual((await self.turn("two"))["status"], "completed")
        self.assertEqual(self.chat(), ["one", "kept", "two", "kept too"])

    async def test_project_out_of_reach_frees_the_chat(self):
        self.plan(dict(thread=A, answer="`JAVIS_NO_PROJECT`"), dict(thread=B, answer="works now"))
        run = await self.turn("go")
        self.assertEqual((run["status"], run["error"]), ("failed", "noProject"))
        self.assertEqual(self.chat(), ["go"])
        self.assertFalse(self.db.get()["locked_at"])
        # The next send starts a new thread: the old one was created without the project.
        self.assertEqual((await self.turn("go again"))["remote_id"], B)
        self.assertNotIn("resume", self.calls()[1]["argv"])

    async def test_after_a_failed_start_the_owner_may_choose_local(self):
        self.plan(dict(stderr="Error: Sign in with ChatGPT and reopen Codex to use Cloud.\n", code=1))
        self.assertEqual((await self.turn("go"))["error"], "login")
        b = self.db.select(dict(self.pick, target_preference="local", effective_target="local", env_ref=""),
                           self.db.get()["revision"])
        self.assertEqual(self.db.accept(b, b["revision"], "local")["remote_id"], None)

    async def test_failure_after_work_keeps_the_thread(self):
        failed = dict(type="turn.failed", error=dict(message="You've hit your usage limit. Try again at 5:00."))
        self.plan(dict(thread=A, answer="first"), dict(thread=A, events=[failed], code=1), dict(thread=A, answer="on"))
        await self.turn("one")
        run = await self.turn("two")
        self.assertEqual((run["status"], run["error"]), ("failed", "quota"))
        self.assertTrue(self.db.get()["locked_at"])
        self.assertEqual((await self.turn("three"))["remote_id"], A)

    async def test_quota_in_the_middle_of_the_first_turn_keeps_the_thread(self):
        failed = dict(type="turn.failed", error=dict(message="You've hit your usage limit."))
        work = dict(type="item.completed", item=dict(type="command_execution"))
        self.plan(dict(thread=A, events=[work, failed], code=1), dict(thread=A, answer="on"))
        self.assertEqual((await self.turn("go"))["error"], "quota")
        self.assertTrue(self.db.get()["locked_at"])
        await self.turn("continue")
        self.assertIn("resume", self.calls()[1]["argv"])

    async def test_an_uncertain_start_stays_with_its_thread(self):
        """The request may be running there, so it is never sent to a second thread."""
        wrapped = ("Error: Check Cloud thread x before retrying submission\n\nCaused by:\n    0: turn/start failed\n"
                   "    1: mutation outcome unknown; do not automatically retry: %s\n")
        for n, (stderr, extra) in enumerate(((wrapped % "gRPC request timed out", dict(untaken=True)),
                                             (wrapped % "status 503", dict(untaken=True)),
                                             ("", dict(untaken=True)),
                                             ("Error: app-server stream disconnected: Sign in again\n", {}))):
            with self.subTest(n):
                (self.home / "calls.jsonl").unlink(missing_ok=True)
                self.db = cs.Execution(self.store, self.store.create_session(brain="brain"), "brain")
                self.plan(dict(thread=A, stderr=stderr, code=1, **extra), dict(thread=A, answer="ok"))
                run = await self.turn("go")
                self.assertEqual((run["status"], run["remote_id"]), ("unknown", A))
                self.assertEqual(run["error"], "unconfirmed" if extra else "login" if stderr else None)
                self.assertTrue(self.db.get()["locked_at"])
                self.assertEqual((await self.turn("again"))["status"], "completed")
                self.assertIn("resume", self.calls()[1]["argv"])
                # A thread that may not have taken the first message is told the project and branch again.
                self.assertEqual("starting branch dev" in self.calls()[1]["text"], bool(extra))

    async def test_refusal_after_an_uncertain_start_frees_the_chat(self):
        self.plan(dict(thread=A, untaken=True, code=1), dict(thread=A, answer="JAVIS_NO_PROJECT"))
        await self.turn("go")
        self.assertEqual((await self.turn("again"))["error"], "noProject")
        self.assertFalse(self.db.get()["locked_at"])

    async def test_quota_after_an_uncertain_turn_keeps_the_thread(self):
        failed = dict(type="turn.failed", error=dict(message="You've hit your usage limit."))
        self.plan(dict(thread=A, untaken=True, code=1), dict(thread=A, events=[failed], code=1),
                  dict(thread=A, answer="ok"))
        await self.turn("go")
        self.assertEqual((await self.turn("again"))["error"], "quota")
        self.assertTrue(self.db.get()["locked_at"])
        await self.turn("once more")
        self.assertIn("resume", self.calls()[2]["argv"])

    async def test_an_administrator_environment_can_go_on(self):
        self.pick["env_ref"] = "sandbox"
        self.plan(dict(stderr="Error: Sign in with ChatGPT\n", code=1), dict(thread=A, answer="one"),
                  dict(thread=A, stderr="Error: app-server stream disconnected\n", code=1), dict(thread=A, answer="two"))
        exe = str(self.home / "codex")
        with patch("cloud_policy.verified", return_value=(exe, "--env", "sandbox", "me")):
            self.assertEqual((await self.turn("no login"))["error"], "login")
            self.assertEqual((await self.turn("a"))["status"], "completed")
            self.assertEqual((await self.turn("b"))["error"], "connection")
            self.assertEqual((await self.turn("c"))["status"], "completed")
        self.assertIn("resume", self.calls()[3]["argv"])
        self.assertEqual([call["text"] for call in self.calls()], ["no login", "a", "b", "c"])

    async def test_a_late_refusal_is_not_shown_as_an_answer(self):
        self.plan(dict(thread=A, stderr="Error: app-server stream disconnected\n", code=1),
                  dict(thread=A, answer="JAVIS_NO_PROJECT"))
        self.assertEqual((await self.turn("go"))["error"], "noProject")
        self.assertEqual(len(self.calls()), 2)
        self.assertEqual(self.chat(), ["go"])
        self.assertFalse(self.db.get()["locked_at"])

    async def test_a_thread_that_could_not_be_stored_is_kept(self):
        self.plan(dict(thread=A, answer="lost"), dict(thread=A, answer="ok"))
        real = cs.Execution.record

        def record(db, rid, kind, *args, **fields):
            if kind == "thread":
                raise sqlite3.OperationalError("database is locked")
            return real(db, rid, kind, *args, **fields)

        with patch.object(cs.Execution, "record", record):
            run = await self.turn("go")
        self.assertEqual((run["status"], run["remote_id"]), ("unknown", A))
        self.assertEqual((await self.turn("again"))["status"], "completed")
        self.assertIn("resume", self.calls()[1]["argv"])

    async def test_nothing_sent_frees_the_chat(self):
        self.plan(dict(code=1), dict(stderr="Error: stream disconnected\n", code=1), dict(thread=B, answer="ok"))
        for text in ("silent exit", "dropped before the thread"):
            run = await self.turn(text)
            self.assertEqual((run["status"], run["error"]), ("failed", "notStarted"))
            self.assertFalse(self.db.get()["locked_at"])
        b = self.db.select(self.pick, self.db.get()["revision"])
        self.db.accept(b, b["revision"], "interrupted by an update")
        cs.recover(self.store)
        self.assertEqual(self.db.recent()["error"], "notStarted")
        self.assertFalse(self.db.get()["locked_at"])
        self.assertEqual((await self.turn("again"))["status"], "completed")

    async def test_quota_before_any_work_frees_the_chat(self):
        failed = dict(type="turn.failed", error=dict(message="You've hit your usage limit."))
        self.plan(dict(thread=A, events=[failed], code=1), dict(thread=B, answer="ok"))
        self.assertEqual((await self.turn("go"))["error"], "quota")
        self.assertEqual((await self.turn("again"))["remote_id"], B)

    async def test_the_start_is_remembered_after_a_long_turn(self):
        self.plan(dict(thread=A, answer="ok"))
        run = await self.turn("go")
        for n in range(300):
            self.db.record(run["run_id"], "progress", {"content": str(n)})
        self.assertTrue(self.db.confirmed(A))
        self.assertFalse(self.db.confirmed(B))

    LOST = dict(stderr="Error: app-server stream disconnected: gone\n", code=1)
    BUSY = dict(stderr="Error: thread 1 already has an active turn\n", code=1)

    def frames(self, kind):
        return [c.args[0] for c in self.sent.await_args_list if c.args[0]["type"] == kind]

    async def test_a_lost_connection_brings_the_answer_anyway(self):
        """The thread works on alone. Javis asks again until it is free, and the chat gets the answer of that turn."""
        self.plan(dict(thread=A, **self.LOST), self.BUSY, self.LOST,
                  dict(thread=A, answer="here is the result\n\nJAVIS_BRANCH: codex/fix"))
        with patch("cloud_results.track") as track:
            run = await self.turn("long job")
        self.assertEqual(run["status"], "completed")
        self.assertEqual(self.chat(), ["long job", "here is the result"])
        self.assertEqual(track.call_args.args[2], "codex/fix")
        asked = self.calls()[1:]
        self.assertEqual({c["text"] for c in asked}, {cloud_codex.RECOVER})
        self.assertTrue(all("resume" in c["argv"] and A in c["argv"] for c in asked))
        waiting = [f["event"]["payload"] for f in self.frames("execution") if f["event"]["type"] == "status"]
        self.assertIn({"status": "running", "recovering": True, "stopping": False}, waiting)
        self.assertEqual(cloud_process._slots._value, 6)

    async def test_a_turn_stopped_on_the_page_of_the_thread_is_not_started_again(self):
        """The CLI ends with 1 and no error line when the turn was interrupted. That is no lost connection."""
        self.plan(dict(thread=A, code=1), dict(thread=A, **self.LOST), dict(thread=A, code=1))
        self.assertEqual((await self.turn("stopped there"))["status"], "canceled")
        self.assertEqual(len(self.calls()), 1)
        self.assertEqual((await self.turn("lost, then stopped there"))["status"], "canceled")
        self.assertEqual(len(self.calls()), 3)
        self.assertTrue(self.db.get()["locked_at"])

    async def test_the_limit_reached_by_the_question_is_named(self):
        failed = dict(type="turn.failed", error=dict(message="You've hit your usage limit."))
        self.plan(dict(thread=A, **self.LOST), dict(thread=A, events=[failed], code=1))
        result = await self.turn("lost, then the limit")
        self.assertEqual((result["status"], self.db.recent()["error"]), ("failed", "quota"))
        self.plan(dict(thread=A, code=101), dict(thread=A, answer="after the crash"))
        self.assertEqual((await self.turn("the CLI crashed"))["status"], "completed")

    async def test_stop_around_a_restart(self):
        self.plan(dict(thread=A, answer="one"))
        await self.turn("first")
        b = self.db.get()
        # Pressed, then Javis restarted before the CLI confirmed it.
        run = self.db.accept(b, b["revision"], "second", prompt="second")
        self.db.record(run["run_id"], "turn", {}, status="running")
        self.db.record(run["run_id"], "status", {"status": "running", "stopping": True})
        await cloud_runner.resume(self.store, self.sent)
        self.assertFalse(cloud_runner.running(self.db.sid))
        self.assertEqual((self.db.recent()["status"], self.db.recent()["error"]), ("unknown", "stopUnsure"))
        # Pressed right after the restart, before Javis asked for the answer.
        run = self.db.accept(b, b["revision"], "third", prompt="third")
        self.db.record(run["run_id"], "turn", {}, status="running")
        rung = AsyncMock()
        with patch("cloud_process.RESUME_DELAY", 30), patch("cloud_runner.turn_over", rung):
            await cloud_runner.resume(self.store, self.sent)
            await asyncio.sleep(0.05)
            self.assertTrue(cloud_runner.stop(self.db.sid))
            await asyncio.wait_for(asyncio.gather(*cloud_runner._tasks), 5)
        self.assertEqual((self.db.recent()["status"], self.db.recent()["error"]), ("unknown", "stopUnsure"))
        self.assertEqual(len(self.calls()), 1)
        rung.assert_not_awaited()

    async def test_one_broken_chat_does_not_keep_javis_from_starting(self):
        self.plan(dict(thread=A, answer="one"))
        await self.turn("first")
        b = self.db.get()
        run = self.db.accept(b, b["revision"], "second", prompt="second")
        self.db.record(run["run_id"], "turn", {}, status="running")
        with patch.object(self.store, "get_messages", side_effect=cs.Conflict("scope")):
            await cloud_runner.resume(self.store, self.sent)

    async def test_questions_that_cost_quota_are_few(self):
        self.plan(*[dict(thread=A, **self.LOST)] * 9)
        run = await self.turn("long job")
        self.assertEqual((run["status"], run["error"]), ("unknown", "connection"))
        self.assertEqual(len(self.calls()), 1 + cloud_process.ASKS)
        self.assertTrue(self.db.get()["locked_at"])

    async def test_a_message_that_may_not_have_arrived_is_not_asked_about(self):
        self.plan(dict(thread=A, untaken=True, **self.LOST))
        run = await self.turn("go")
        self.assertEqual((run["status"], run["error"]), ("unknown", "unconfirmed"))
        self.assertEqual(len(self.calls()), 1)

    async def test_restart_fetches_the_answer(self):
        self.plan(dict(thread=A, answer="one"), dict(thread=A, answer="two"))
        await self.turn("first")
        b = self.db.get()
        run = self.db.accept(b, b["revision"], "second", prompt="second")
        self.db.record(run["run_id"], "turn", {}, status="running")
        rung = AsyncMock()
        with patch("cloud_runner.turn_over", rung):
            await cloud_runner.resume(self.store, self.sent)
            self.assertTrue(cloud_runner.running(self.db.sid))
            await asyncio.gather(*cloud_runner._tasks)
        self.assertEqual(self.db.recent()["status"], "completed")
        self.assertEqual(self.chat(), ["first", "one", "second", "two"])
        self.assertEqual(self.calls()[1]["text"], cloud_codex.RECOVER)
        self.assertEqual(rung.await_args.args[:6], (self.db.sid, "brain", run["run_id"], "second", "completed", "two"))

    async def test_restart_leaves_the_rest_to_the_owner(self):
        self.plan(dict(thread=A, answer="one"))
        await self.turn("first")
        b = self.db.get()
        self.db.accept(b, b["revision"], "never confirmed")
        await cloud_runner.resume(self.store, self.sent)
        self.assertFalse(cloud_runner.running(self.db.sid))
        self.assertEqual((self.db.recent()["status"], self.db.recent()["error"]), ("unknown", "unconfirmed"))
        run = self.db.accept(b, b["revision"], "continue")
        self.assertEqual(run["remote_id"], A)
        with self.assertRaisesRegex(cs.Conflict, "preparing"):
            self.db.accept(b, b["revision"], "too soon")
        # The process died between the answer and the last status: nothing to fetch.
        self.db.record(run["run_id"], "turn", {}, status="running")
        await cloud_runner.resume(self.store, self.sent)
        self.assertEqual(self.db.recent()["status"], "completed")
        self.assertEqual(len(self.calls()), 1)

    async def test_a_shutdown_keeps_the_turn_for_the_next_start(self):
        self.plan(dict(thread=A, hang=True))
        b = self.db.select(self.pick, 0)
        task = cloud_runner.start_remote(self.db, b, self.db.accept(b, 1, "x", prompt="x"), "x", self.sent)
        await self.until(lambda: self.db.confirmed(A))
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        self.assertEqual(self.db.recent()["status"], "running")
        self.assertEqual(self.frames("turn_done"), [])
        self.assertEqual(cs.recover(self.store), [self.db.recent()["run_id"]])

    async def test_steps_name_the_work(self):
        def item(kind, **fields):
            return dict(type="item." + kind, item=fields)

        shell = dict(id="1", type="command_execution", command="bash -lc 'npm test'", aggregated_output="PRIVATE LOG")
        self.plan(dict(thread=A, answer="ok", events=[
            item("completed", id="0", type="agent_message", phase="commentary", text="I will run the tests first."),
            item("started", **shell), item("completed", **shell),
            item("completed", id="2", type="file_change", changes=[dict(path="src/app.py", kind="update")]),
            item("completed", id="3", type="mcp_tool_call", server="docs", tool="lookup", arguments={"query": "login"}),
            item("started", id="4", type="command_execution", command="curl -H 'Authorization: Bearer sk-abcdefghijklmnop'"),
        ]))
        await self.turn("go")
        self.assertEqual([(f["tool"], f["detail"]) for f in self.frames("tool_call")][:3],
                         [("command_execution", "npm test"), ("apply_patch", "src/app.py"), ("lookup", "login")])
        self.assertEqual(len(self.frames("tool_call")), 4)
        self.assertEqual(len(self.frames("tool_result")), 3)
        self.assertEqual([f["content"] for f in self.frames("thinking")], ["I will run the tests first."])
        everything = str(self.sent.await_args_list)
        self.assertNotIn("PRIVATE LOG", everything)
        self.assertNotIn("sk-abcdefghijklmnop", everything)

    async def test_a_chat_in_line_says_so(self):
        full = asyncio.Semaphore(1)
        await full.acquire()
        self.plan(dict(thread=A, answer="ok"))
        with patch("cloud_process._slots", full):
            turn = asyncio.create_task(self.turn("go"))
            await self.until(lambda: self.frames("execution"))
            full.release()
            self.assertEqual((await turn)["status"], "completed")
        self.assertEqual(self.frames("execution")[0]["event"]["payload"], {"status": "preparing", "queued": True})

    async def until(self, ready):
        for _ in range(200):
            if ready():
                return
            await asyncio.sleep(0.03)
        self.fail("timeout")

    @unittest.skipIf(os.name == "nt", "needs SIGINT")
    async def test_stop(self):
        self.plan(dict(thread=A, hang=True), dict(thread=A, answer="ok"))
        b = self.db.select(self.pick, 0)
        run = self.db.accept(b, 1, "x", prompt="x")
        self.assertFalse(cloud_runner.stop(self.db.sid))
        task = cloud_runner.start_remote(self.db, b, run, "x", self.sent)
        for _ in range(200):
            await asyncio.sleep(0.03)
            if self.db.recent()["remote_id"]:
                break
        await asyncio.sleep(0.2)
        self.assertTrue(cloud_runner.stop(self.db.sid))
        await asyncio.wait_for(task, 10)
        self.assertEqual(self.db.recent()["status"], "canceled")
        said = [f["event"]["payload"] for f in self.frames("execution") if f["event"]["type"] == "status"]
        self.assertEqual([s.get("stopping", False) for s in said][-2:], [True, False])
        self.assertEqual((await self.turn("next"))["status"], "completed")

    @unittest.skipIf(os.name == "nt", "needs SIGINT")
    async def test_stop_without_the_word_of_the_thread(self):
        """The CLI ignores the request, or ends with an error: Javis does not claim that the work stopped."""
        for how in (dict(deaf=True), dict(angry=True)):
            self.plan(dict(thread=A, hang=True, **how), dict(thread=A, answer="ok"))
            b = self.db.get()
            b = b if b.get("locked_at") else self.db.select(self.pick, 0)
            run = self.db.accept(b, b["revision"], str(how), prompt="x")
            with patch("cloud_process.STOP_LIMIT", 0.3):
                task = cloud_runner.start_remote(self.db, b, run, "x", self.sent)
                await self.until(lambda: (self.home / "ready").exists())
                (self.home / "ready").unlink()
                self.assertTrue(cloud_runner.stop(self.db.sid))
                await asyncio.wait_for(task, 10)
            self.assertEqual((self.db.recent()["status"], self.db.recent()["error"]), ("unknown", "stopUnsure"))
        self.assertEqual((await self.turn("next"))["status"], "completed")

    async def test_stop_while_waiting_for_a_lost_answer(self):
        self.plan(dict(thread=A, **self.LOST))
        with patch("cloud_process.RECOVER_WAIT", 30):
            b = self.db.select(self.pick, 0)
            task = cloud_runner.start_remote(self.db, b, self.db.accept(b, 1, "x", prompt="x"), "x", self.sent)
            await self.until(lambda: "recovering" in str(self.frames("execution")))
            self.assertTrue(cloud_runner.stop(self.db.sid))
            await asyncio.wait_for(task, 5)
        self.assertEqual((self.db.recent()["status"], self.db.recent()["error"]), ("unknown", "stopUnsure"))
        self.assertEqual(len(self.calls()), 1)

    @unittest.skipIf(os.name == "nt", "needs SIGINT")
    async def test_stop_before_the_turn_was_sent(self):
        self.plan(dict(thread=A, answer="ok"))
        full = asyncio.Semaphore(1)
        await full.acquire()
        gate = asyncio.Event()

        def slow_check(*_a, **_k):
            asyncio.run_coroutine_threadsafe(gate.wait(), loop).result(10)

        loop = asyncio.get_running_loop()
        for waiting_for in (patch("cloud_process._slots", full), patch("cloud_policy.recheck_submission", slow_check)):
            gate.clear()
            with waiting_for:
                b = self.db.select(self.pick, self.db.get().get("revision", 0))
                run = self.db.accept(b, b["revision"], str(waiting_for.attribute), prompt="x")
                task = cloud_runner.start_remote(self.db, b, run, "x", self.sent)
                await asyncio.sleep(0.2)
                self.assertTrue(cloud_runner.stop(self.db.sid))
                gate.set()
                await asyncio.wait_for(task, 10)
            self.assertEqual(self.db.recent()["status"], "canceled")
            self.assertFalse(self.db.get()["locked_at"])
        self.assertFalse((self.home / "calls.jsonl").exists())
        self.assertEqual(cloud_process._slots._value, 6)
        self.assertEqual((await self.turn("again"))["status"], "completed")

    def test_chat_connected_by_the_old_setup_goes_on(self):
        import cloud_setup
        token = "a" * 32
        scope = dict(provider="openai-oauth", account="main", model="gpt", repo=REPO, ref="dev", sha=SHA, repo_id=3,
                     github_id=2, principal="me")
        self.store._write(lambda c: c.execute("INSERT INTO cloud_setup VALUES(?,?,'ready',0,?,NULL,?)",
                                              (token, json.dumps(scope), A, self.db.sid)))
        args = ("ui:" + token, "openai-oauth", "main", "gpt", REPO, "dev", SHA, self.db.sid, 3)
        with patch("github_repos.user_id", return_value=2), \
             patch("cloud_policy.dashboard_check", return_value=("codex", "a newer version", "--env", "me")) as check:
            self.assertEqual(cloud_setup.resolve(self.store, *args)[3], "me")
            self.assertEqual(cloud_setup.session(self.store, args[0], self.db.sid), A)
            check.return_value = ("codex", "1", "--env", "someone else")
            with self.assertRaisesRegex(cs.Conflict, "account"):
                cloud_setup.resolve(self.store, *args)
        with self.assertRaisesRegex(cs.Conflict, "unverified"):
            cloud_setup.session(self.store, args[0], "another chat")

    async def test_pushed_branch_is_checked_and_stays_on_screen(self):
        self.plan(dict(thread=A, answer="Fixed.\n\n`JAVIS_BRANCH: codex/login`"), dict(thread=A, answer="Because."))
        with patch("cloud_results.update", side_effect=lambda db, rid, branch, sha, **_: db.record(
                rid, "github", {"branch": branch}, branch=branch, head_sha=sha, ci="green")) as update, \
             patch("github_repos.client") as gh:
            gh.return_value.branch_sha.return_value = "b" * 40
            run = await self.turn("fix")
            self.assertEqual(update.call_args.args[2:], ("codex/login", "b" * 40))
        self.assertEqual((run["status"], run["branch"]), ("completed", "codex/login"))
        self.assertEqual(self.chat()[-1], "Fixed.")
        self.assertEqual((await self.turn("why"))["branch"], "codex/login")

    async def test_unconfirmed_branch_does_not_lose_the_answer(self):
        self.plan(dict(thread=A, answer="Fixed.\nJAVIS_BRANCH: main"))
        with patch("github_repos.client", side_effect=OSError):
            run = await self.turn("fix")
        # GitHub was not there, which says nothing about the push: the branch waits for the next look (`poll`).
        self.assertEqual((run["status"], run["branch"], run["head_sha"], self.chat()[-1]),
                         ("completed", "main", None, "Fixed."))

    @staticmethod
    def github(sha="b" * 40, pull=None):
        gh = Mock()
        gh.repo.return_value = {"id": 3}
        gh.branch_sha.return_value = sha
        gh.get.return_value = {"status": "ahead"}
        gh.find_pull.return_value = pull
        gh.check_runs.return_value, gh.statuses.return_value, gh.required_checks.return_value = [], [], None
        return gh

    async def test_a_branch_github_could_not_show_is_looked_up_again(self):
        import cloud_results
        self.plan(dict(thread=A, answer="Fixed.\nJAVIS_BRANCH: codex/login"), dict(thread=A, answer="Nothing.\nJAVIS_BRANCH: codex/none"))
        gh = self.github()
        gh.check_runs.side_effect = github_api.GitHubError(502, "bad gateway")
        with patch("github_repos.client", return_value=gh), patch("github_repos.user_id", return_value=2):
            run = await self.turn("fix")
            self.assertEqual((run["branch"], run["head_sha"]), ("codex/login", None))
            gh.check_runs.side_effect = None
            self.store._write(lambda c: c.execute("UPDATE cloud_runs SET updated_at=0"))
            cloud_results.poll(self.store)
            self.assertEqual((self.db.recent()["branch"], self.db.recent()["head_sha"]), ("codex/login", "b" * 40))
            # GitHub's own answer is final: there is no such work, and the earlier branch stays.
            gh.get.return_value = {"status": "identical"}
            run = await self.turn("again")
            self.assertEqual((run["branch"], run["head_sha"]), ("codex/login", "b" * 40))

    async def test_work_after_a_merged_pull_request(self):
        self.plan(dict(thread=A, answer="One.\nJAVIS_BRANCH: codex/login"), dict(thread=A, answer="Two.\nJAVIS_BRANCH: codex/login"))
        pull = dict(number=5, state="open", base=dict(ref="dev", repo=dict(id=3)),
                    head=dict(ref="codex/login", sha="b" * 40, repo=dict(id=3)))
        gh = self.github(pull=pull)
        with patch("github_repos.client", return_value=gh), patch("github_repos.user_id", return_value=2):
            self.assertEqual((await self.turn("one"))["pr"], 5)
            pull["state"] = "closed"
            gh.branch_sha.return_value = "c" * 40
            run = await self.turn("two")
        self.assertEqual((run["head_sha"], run["pr"]), ("c" * 40, None))

    async def test_code_in_an_answer_stays_as_it_is(self):
        code = ("```js\nconst token = await getToken(user);\nlet password = req.body.password;\n"
                "headers.Authorization = `Bearer ${token}`;\n```\nPassword: at least 8 characters.")
        self.plan(dict(thread=A, answer=code + "\nDB_PASSWORD=hunter2222"))
        await self.turn("go")
        self.assertEqual(self.chat()[-1], code + "\nDB_PASSWORD=[redacted]")

    async def test_much_output_and_a_long_answer(self):
        noise = [dict(type="item.completed", item=dict(id=str(i), type="command_execution", command="cat log",
                                                       aggregated_output="x" * 3_000_000)) for i in range(6)]
        text = "y" * 90000 + "\nThe end."
        self.plan(dict(thread=A, events=noise, answer=text + "\nJAVIS_BRANCH: codex/x"))
        with patch("cloud_results.track") as track:
            run = await self.turn("go")
        self.assertEqual(run["status"], "completed")
        self.assertTrue(len(self.chat()[-1]) < 61000 and self.chat()[-1].endswith("\nThe end."))
        track.assert_called_once()

    async def test_out_of_quota_says_when_it_opens_again(self):
        failed = dict(type="turn.failed", error=dict(message="You've hit your usage limit. Try again at Dec 27th, 2999 5:00 AM."))
        self.plan(dict(thread=A, events=[failed], code=1))
        self.assertEqual((await self.turn("go"))["error"], "quota")
        payload = [c.args[0]["event"]["payload"] for c in self.sent.await_args_list if c.args[0]["type"] == "execution"][-1]
        self.assertIn("27/12", payload["detail"])

    async def test_an_answer_waits_until_the_checks_after_a_restart_pass(self):
        self.plan(dict(thread=A, answer="one"), dict(thread=A, answer="two"))
        await self.turn("first")
        b = self.db.get()
        run = self.db.accept(b, b["revision"], "second", prompt="second")
        self.db.record(run["run_id"], "turn", {}, status="running")
        with patch("cloud_policy.recheck_submission", side_effect=[cs.Conflict("repo"), None]):
            await cloud_runner.resume(self.store, self.sent)
            await asyncio.gather(*cloud_runner._tasks)
        self.assertEqual((self.db.recent()["status"], self.chat()[-1]), ("completed", "two"))

    async def test_a_write_that_fails(self):
        real = cs.Execution.record
        self.plan(*[dict(thread=A, answer=f"a{i}") for i in range(3)])

        def fails(kind, times):
            left = [times]

            def record(db, rid, found, *a, **f):
                if found == kind and (kind != "status" or f.get("status") == "completed") and left[0]:
                    left[0] -= 1
                    raise sqlite3.OperationalError("database or disk is full")
                return real(db, rid, found, *a, **f)
            return patch.object(cs.Execution, "record", record)

        with fails("usage", 1):
            self.assertEqual((await self.turn("one"))["status"], "completed")
        with fails("status", 1):
            self.assertEqual((await self.turn("two"))["status"], "completed")
        self.sent.reset_mock()
        with fails("status", 9):
            self.assertEqual((await self.turn("three"))["status"], "running")
        self.assertEqual(self.sent.await_args.args[0]["type"], "turn_done")
        self.assertEqual(self.chat()[-1], "a2")
        # The next message is not refused because of it.
        self.plan(dict(thread=A, answer="a3"))
        b = self.db.get()
        cloud_runner.dispatch(self.db, b, b["revision"], "four", "four", self.sent)
        await asyncio.gather(*cloud_runner._tasks)
        self.assertEqual((self.db.recent()["status"], self.chat()[-1]), ("completed", "a3"))

    async def test_a_first_turn_whose_end_could_not_be_written_frees_the_chat(self):
        b = self.db.select(self.pick, 0)
        self.db.accept(b, b["revision"], "one", prompt="one")
        with self.assertRaisesRegex(cs.Conflict, "stale"):  # The page reads the chat again and offers to send.
            cloud_runner.dispatch(self.db, b, b["revision"], "two", "two", self.sent)
        self.assertIsNone(self.db.get()["locked_at"])
        self.assertEqual((self.db.recent()["status"], self.db.recent()["error"]), ("failed", "notStarted"))

    def test_what_counts_as_a_secret(self):
        for text in ('DB_PASSWORD="P@ss!w0rd"', "password=abc", "password: hunter2", "API_TOKEN: 9f8e7d6c5b4a", "DB_PASSWORD=${PW:-hunter2}",
                     "token=self.token\npassword=hunter", "postgres://u:$ecretPw9@h/db", "glpat-abcdefghijklmnopqrst"):
            self.assertTrue(secret_redact.carries_secret(text), text)
        for text in ("Sửa lỗi hết hạn token: tự đăng nhập lại", "sao token == null", "password: string",
                     "token = getToken()", "dùng process.env.API_KEY", "MAX_TOKEN=100000", "postgres://u:${PW}@h/db",
                     "DB_PASSWORD=${DB_PASSWORD}", '?token=${token}', "password: String!", "def f(token=None, cookie=null)",
                     "connect(token=token, api_key=api_key)", "WHERE password=?", "password=%s", "password: where?"):
            self.assertFalse(secret_redact.carries_secret(text), text)
        self.assertEqual(secret_redact.redact_answer('DB_PASSWORD="P@ss!w0rd"'), 'DB_PASSWORD="[redacted]"')

    def test_plain_reasons(self):
        for text, code in (("Sign in with ChatGPT and reopen Codex to use Cloud.", "login"),
                           ("You've hit your usage limit.", "quota"),
                           ("The model gpt-x is not supported in Cloud", "cloudModel"),
                           ("remote thread already has an active turn", "stillWorking"),
                           ("could not clone repository", "noProject"),
                           ("app-server disconnected: eof", "connection"), ("boom", "failed")):
            self.assertEqual(cloud_codex.explain(text), code, text)


if __name__ == "__main__":
    unittest.main()
