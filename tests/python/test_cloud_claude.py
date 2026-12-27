"""Claude Code on the web from a Javis chat: one hosted session per chat, driven through its hooks.

The session is a stand-in that calls `cloud_watch.receive` the way the hooks do. No network, no real Claude."""
from _paths import ROOT  # noqa: F401 - initialize test paths
import asyncio
import base64
import http.server
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import cloud_codex
import cloud_link
import cloud_policy
import cloud_runner
import cloud_store as cs
import cloud_watch
import github_api
import sessions

REPO, SID = "org/app", "session_01abc"
CLI = r'''#!/usr/bin/env python3
import json, os, sys
home = os.environ["CLAUDE_CONFIG_DIR"]
with open(home + "/calls.jsonl", "a") as f:
    f.write(json.dumps(dict(argv=sys.argv[1:], text=sys.stdin.read())) + "\n")
print(open(home + "/reply.json").read())
'''


class Base(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.store = sessions.SessionStore(self.home / "db")


class Chat(Base):
    def setUp(self):
        super().setUp()
        exe = self.home / "claude"
        exe.write_text(CLI)
        exe.chmod(0o700)
        self.reply(dict(ok=True, session_id=SID, url="https://claude.ai/code/" + SID))
        self.db = cs.Execution(self.store, self.store.create_session(brain="brain"), "brain")
        self.pick = dict(provider="anthropic-cli", account_ref="main", model_id="opus", env_ref=cloud_policy.DIRECT,
                         principal="me", target_preference="cloud", effective_target="cloud", full_name=REPO,
                         base_ref="dev", base_sha="a" * 40, repo_id=3, github_id=2)
        cloud_link.save(self.store, REPO, cloud_link.FIRE.format("trig_0123"), "sk-ant-oat01-" + "x" * 30)
        self.frames, self.fired, self.rang = [], [], AsyncMock()
        cloud_watch._sessions.clear()

        async def publish(frame):
            self.frames.append(frame)

        def post(url, token, text):
            self.fired.append((url, token, text))
            return self.answer

        self.publish = publish
        self.answer = self.http(200, claude_code_session_id=SID, claude_code_session_url="https://claude.ai/code/" + SID)
        for ctx in (
            patch("cloud_policy.verified", return_value=(str(exe), "--environment", cloud_policy.DIRECT, "me")),
            patch("cloud_policy.profile",
                  return_value={"PATH": os.environ["PATH"], "CLAUDE_CONFIG_DIR": str(self.home)}),
            patch("cloud_policy.recheck_submission"),
            patch.dict("os.environ", JAVIS_CLOUD_PICKER="1"),
            patch("cloud_link._post", side_effect=post),
            patch("cloud_link.check_branch"),
            patch("cloud_watch.TICK", 0.02),
            patch("cloud_watch.SETTLE", 0.15),
            patch("cloud_process.TRACK_WAITS", ()),
            patch("cloud_runner.turn_over", self.rang),
            patch("cloud_watch.publish", publish),
        ):
            ctx.start()
            self.addCleanup(ctx.stop)

    @staticmethod
    def http(status, **body):
        return types.SimpleNamespace(status_code=status, json=lambda: body)

    def reply(self, data):
        (self.home / "reply.json").write_text(json.dumps(data) if isinstance(data, dict) else data)

    def queued(self):
        file = self.home / "calls.jsonl"
        return [json.loads(line) for line in file.read_text().splitlines()] if file.exists() else []

    def send(self, text):
        b = self.db.get()
        if not b.get("locked_at"):
            b = self.db.select(self.pick, b.get("revision", 0))
        run = self.db.accept(b, b["revision"], text, prompt=text)
        return cloud_runner.start_remote(self.db, b, run, text, self.publish)

    async def hook(self, event, prompt="p1", session="cse_01abc", **more):
        """One call of the hosted session. It reports itself under the other name of the same id."""
        out = await cloud_watch.receive(self.store, REPO, dict(session=session, event=event, prompt=prompt, **more))
        await asyncio.sleep(0.01)
        return out

    async def first(self, text="one"):
        task = self.send(text)
        await self.waiting()
        await self.hook("Stop", prompt=f"first {text}", text="Done.")
        await task

    async def until(self, check):
        for _ in range(300):
            if check():
                return
            await asyncio.sleep(0.01)
        self.fail("nothing happened")

    async def waiting(self):
        """Claude has the newest message."""
        await self.until(lambda: self.db.recent()["status"] == "submitted" and self.taken())

    def taken(self):
        run = self.db.recent()
        return run["remote_id"] and any(e["type"] == "turn" for e in self.db.events(run["run_id"]))

    def last(self):
        run = self.db.recent()
        return run["status"], run["error"]

    def said(self):
        return [m["content"] for m in self.store.get_messages(self.db.sid)]

    def steps(self):
        return [(f["type"], f.get("detail", "")) for f in self.frames if f["type"] in ("tool_call", "tool_result")]


class Turns(Chat):
    async def test_a_chat_keeps_one_session(self):
        first = self.send("fix the login")
        await self.waiting()
        self.assertEqual(self.last(), ("submitted", None))
        self.assertEqual(await self.hook("UserPromptSubmit"), {})
        self.assertEqual(await self.hook("PreToolUse", tool="Bash", input=dict(command="npm test")), {})
        await self.hook("PostToolBatch")
        self.assertEqual(self.last()[0], "running")
        await self.hook("Stop", text="Done.")
        await first
        self.assertEqual(self.last(), ("completed", None))
        self.assertEqual(self.steps(), [("tool_call", "npm test"), ("tool_result", "")])
        ((url, token, text),) = self.fired
        self.assertTrue(url.endswith("/routines/trig_0123/fire") and token.startswith("sk-ant-oat01-"))
        self.assertIn("the branch dev", text)
        self.assertTrue(text.endswith("fix the login"))
        self.rang.assert_awaited_once()

        second = self.send("and the logout")
        await self.waiting()
        await self.hook("UserPromptSubmit", "p2", said="and the  logout")
        await self.hook("Stop", "p2", text="Also done.")
        await second
        self.assertEqual(self.said(), ["fix the login", "Done.", "and the logout", "Also done."])
        self.assertEqual(len(self.fired), 1)
        (call,) = self.queued()
        self.assertEqual(call["argv"], ["-p", "--cloud", SID, "--output-format", "json"])
        self.assertEqual(call["text"], "and the logout")
        self.assertEqual(self.db.recent()["url"], "https://claude.ai/code/" + SID)

    async def test_an_answer_that_is_sent_twice_shows_once(self):
        task = self.send("one")
        await self.waiting()
        await self.hook("Stop", text="Done.")
        await task
        second = self.send("two")
        await self.waiting()
        await self.hook("Stop", text="Done.")
        await self.hook("UserPromptSubmit", "p2", said="two")
        await self.hook("Stop", "p2", text="Second.")
        await second
        self.assertEqual(self.said(), ["one", "Done.", "two", "Second."])

    async def test_only_the_main_agent_ends_the_turn(self):
        task = self.send("one")
        await self.waiting()
        await self.hook("Stop", agent="a1", text="part")
        await self.hook("PreToolUse", agent="a1", tool="Read", input=dict(file_path="/a/b.py"))
        self.assertFalse(task.done())
        with patch("cloud_results.track") as track:
            await self.hook("Stop", text="Done.\nJAVIS_BRANCH: claude/fix")
            await task
        track.assert_called_once()
        self.assertEqual(self.said()[-1], "Done.")
        self.assertIn(("tool_call", "/a/b.py"), self.steps())

    async def test_another_turn_ends_before_ours(self):
        """The owner typed on the page of Claude, or work in the background came back."""
        await self.first()
        await self.hook("UserPromptSubmit", "page", said="typed on claude.ai")
        task = self.send("two")
        await self.waiting()
        await self.hook("Stop", "page", text="For the page.")
        await self.hook("PreToolUse", "page", agent="a1", tool="Bash")
        await self.hook("UserPromptSubmit", "mine", said="two")
        await self.hook("Stop", "mine", text="For two.")
        await task
        self.assertEqual(self.said(), ["one", "Done.", "two", "For the page.", "For two."])
        self.assertEqual([f["content"] for f in self.frames if f["type"] == "push"], ["For the page."])

    async def test_claude_took_our_message_into_another_turn(self):
        await self.first()
        await self.hook("UserPromptSubmit", "page", said="typed on claude.ai")
        task = self.send("two")
        await self.waiting()
        await self.hook("Stop", "page", text="For both.")
        await self.hook("PreToolUse", "page", agent="a1", tool="Bash")
        await task
        self.assertEqual(self.said()[-2:], ["two", "For both."])
        self.assertEqual(self.last(), ("completed", None))

    async def test_work_in_the_background_reports_after_the_answer(self):
        await self.first()
        self.rang.reset_mock()
        await self.hook("Stop", text="The project's own hook made me go on.")
        await self.hook("UserPromptSubmit", "bg", said="<task-notification>")
        await self.hook("Stop", "bg", text="The tests are green.")
        await self.hook("Stop", "bg", text="The tests are green.")
        self.assertEqual(self.said()[2:], ["The project's own hook made me go on.", "The tests are green."])
        self.assertEqual([c.kwargs["extra"] for c in self.rang.await_args_list], [True, True])
        self.assertEqual(self.last(), ("completed", None))

    async def test_ends_that_are_no_answer(self):
        cases = [(dict(event="StopFailure", error="rate_limit"), ("failed", "quota")),
                 (dict(event="StopFailure", error="authentication_failed"), ("failed", "login")),
                 (dict(event="StopFailure", error="server_error", detail="529 busy"), ("failed", "failed")),
                 (dict(event="Interrupt"), ("canceled", None))]
        for i, (event, end) in enumerate(cases):
            with self.subTest(event=event):
                task = self.send(f"m{i}")
                await self.waiting()
                await self.hook("UserPromptSubmit", f"p{i}", said=f"m{i}")
                await self.hook(prompt=f"p{i}", **event)
                await task
                self.assertEqual(self.last(), end)
        self.assertEqual(self.said(), [f"m{i}" for i in range(len(cases))])

    async def test_silence_is_said_and_a_late_answer_still_lands(self):
        with patch("cloud_watch.START_LIMIT", 0.05):
            await self.send("one")
        self.assertEqual(self.last(), ("unknown", "noReport"))
        self.rang.reset_mock()
        await self.hook("PreToolUse", tool="Bash")
        await self.hook("Stop", text="Took a while.")
        self.assertEqual(self.last(), ("completed", None))
        self.assertEqual(self.said(), ["one", "Took a while."])
        self.rang.assert_awaited_once()
        out = await cloud_watch.receive(self.store, "org/other", dict(session=SID, event="Stop", text="No."))
        self.assertEqual((out, len(self.said())), ({}, 2))

    async def test_a_question_box_becomes_a_question_in_the_answer(self):
        task = self.send("one")
        await self.waiting()
        out = await self.hook("PreToolUse", tool="AskUserQuestion")
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertNotIn("continue", out)
        await self.hook("Stop", text="Which one?")
        await task
        self.assertEqual(self.steps(), [])

    async def test_restart_while_claude_works(self):
        task = self.send("one")
        await self.waiting()
        await self.hook("UserPromptSubmit")
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        cloud_watch._sessions.clear()
        await cloud_runner.resume(self.store, self.publish)
        await self.until(lambda: cloud_watch._sessions)
        await self.hook("PreToolUse", tool="Bash", input=dict(command="ls"))
        await self.hook("Stop", text="Done.")
        await asyncio.gather(*cloud_runner._tasks)
        self.assertEqual(self.last(), ("completed", None))
        self.assertEqual(self.said(), ["one", "Done."])
        self.assertEqual((len(self.fired), self.queued()), (1, []))

    async def test_restart_after_an_answer_that_was_not_ours(self):
        """Once with another answer in the chat, once while Javis still waited whether something follows."""
        for follows in (True, False):
            with self.subTest(follows=follows):
                task = self.send(f"start {follows}")
                await self.waiting()
                await self.hook("UserPromptSubmit", f"a{follows}", said=f"start {follows}")
                await self.hook("Stop", f"a{follows}", text="Done.")
                await task
                task = self.send(f"two {follows}")
                await self.waiting()
                await self.hook("Stop", f"page{follows}", text="For the page.")
                if follows:
                    await self.hook("UserPromptSubmit", "mine", said=f"two {follows}")
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                cloud_watch._sessions.clear()
                await cloud_runner.resume(self.store, self.publish)
                self.assertEqual(cloud_runner.running(self.db.sid), follows)
                if follows:
                    await self.until(lambda: cloud_watch._sessions)
                    await self.hook("Stop", "mine", text="For two.")
                    await asyncio.gather(*cloud_runner._tasks)
                self.assertEqual(self.last(), ("completed", None))
                self.assertEqual(self.said()[-1], "For two." if follows else "For the page.")

    async def test_answers_that_arrive_while_a_turn_closes(self):
        await self.first()
        task = self.send("two")
        await self.waiting()
        for text in ("a", "b"):  # Without a break between them, so the second is still unread.
            await cloud_watch.receive(self.store, REPO, dict(session=SID, event="UserPromptSubmit", prompt="p" + text, said="two"))
            await cloud_watch.receive(self.store, REPO, dict(session=SID, event="Stop", prompt="p" + text, text=text))
        await task
        self.assertEqual(self.said()[2:], ["two", "b", "a"])

    async def test_a_short_message_is_not_found_inside_another_prompt(self):
        await self.first()
        task = self.send("ok")
        await self.waiting()
        await self.hook("UserPromptSubmit", "bg", said="the token job is ok")
        await self.hook("Stop", "bg", text="From the background.")
        await self.hook("UserPromptSubmit", "mine", said="ok\n")
        await self.hook("Stop", "mine", text="Fine.")
        await task
        self.assertEqual(self.said()[2:], ["ok", "From the background.", "Fine."])

    async def test_an_answer_that_could_not_be_saved_is_taken_when_sent_again(self):
        await self.first()
        with patch.object(self.store, "append_message", side_effect=OSError), self.assertRaises(OSError):
            await self.hook("Stop", "bg", text="Later.")
        await self.hook("Stop", "bg", text="Later.")
        self.assertEqual(self.said()[-1], "Later.")

    def status(self):
        return [f["event"]["payload"] for f in self.frames if f["type"] == "execution"
                and f["event"]["type"] == "status"][-1]

    async def test_a_permission_refused_on_the_page_of_claude(self):
        task = self.send("one")
        await self.waiting()
        await self.hook("Notification", kind="permission_prompt")
        self.assertTrue(self.status()["asking"])
        self.assertEqual(self.rang.await_args.args[4], "needs_input")
        await self.hook("Interrupt")
        await task
        self.assertEqual(self.last(), ("canceled", None))

    async def test_the_turn_goes_on_after_a_permission(self):
        task = self.send("one")
        await self.waiting()
        await self.hook("Notification", kind="permission_prompt")
        await self.hook("PostToolBatch")
        self.assertNotIn("asking", self.status())
        await self.hook("Stop", text="Done.")
        await task
        self.assertEqual((self.last(), self.said()), (("completed", None), ["one", "Done."]))
        self.assertNotEqual(*[c.args[2] for c in self.rang.await_args_list])  # Two notices, not one and a repeat.

    async def test_a_question_nobody_answers(self):
        task = self.send("one")
        await self.waiting()
        with patch("cloud_watch.ASK_LIMIT", 0.05), patch("cloud_watch.QUIET_LIMIT", 0.01):
            await self.hook("Notification", kind="permission_prompt")
            await task
        self.assertEqual(self.last(), ("needs_input", None))
        await self.hook("Interrupt")
        self.assertEqual(self.last(), ("canceled", None))

    async def test_an_answer_is_kept_before_its_branch_is_looked_up(self):
        looking = threading.Event()
        task = self.send("one")
        await self.waiting()
        with patch("cloud_results.track", side_effect=lambda *_: looking.wait(5)):
            await self.hook("Stop", text="Done.\nJAVIS_BRANCH: claude/x")
            await self.until(lambda: self.said()[-1] == "Done.")
            task.cancel()
            looking.set()
            await asyncio.gather(task, return_exceptions=True)
        cloud_watch._sessions.clear()
        await cloud_runner.resume(self.store, self.publish)
        self.assertEqual((self.last(), cloud_runner.running(self.db.sid)), (("completed", None), False))
        # Our reply got lost with the restart, so the session sends the answer once more.
        await self.hook("Stop", text="Done.\nJAVIS_BRANCH: claude/x")
        self.assertEqual(self.said(), ["one", "Done."])

    async def test_an_answer_sent_twice_at_the_same_time(self):
        await self.first()
        event = dict(session=SID, event="Stop", prompt="bg", text="Later.")
        await asyncio.gather(*[cloud_watch.receive(self.store, REPO, dict(event)) for _ in range(3)])
        self.assertEqual(self.said(), ["one", "Done.", "Later."])

    async def test_what_fails_after_an_answer_was_kept(self):
        """A branch name Javis cannot use, GitHub that takes its time, a bell that breaks: the answer stays one answer."""
        task = self.send("one")
        await self.waiting()
        await self.hook("Stop", text="Done.\nJAVIS_BRANCH: claude/sửa#1")
        await task
        self.assertEqual((self.last(), self.said()[-1]), (("completed", None), "Done."))
        self.rang.side_effect = OSError
        for _ in range(2):
            self.assertEqual(await self.hook("Stop", "bg", text="Later.\nJAVIS_BRANCH: claude/sửa#1"), {})
        looking = threading.Event()
        with patch("cloud_results.track", side_effect=lambda *_: looking.wait(5)):
            slow = asyncio.create_task(self.hook("Stop", "bg2", text="Slow.\nJAVIS_BRANCH: claude/x"))
            await self.until(lambda: self.said()[-1] == "Slow.")
            self.assertEqual(await self.hook("Stop", "bg2", text="Slow.\nJAVIS_BRANCH: claude/x"), {})
            looking.set()
            await slow
        self.assertEqual(self.said(), ["one", "Done.", "Later.", "Slow."])

    async def test_an_old_key_speaks_for_old_sessions_only(self):
        await self.first()
        event = dict(session=SID, event="Stop", prompt="bg", text="Later.")
        await cloud_watch.receive(self.store, REPO, dict(event), 1.0)
        self.assertEqual(self.said()[-1], "Done.")
        await cloud_watch.receive(self.store, REPO, dict(event), time.time())
        self.assertEqual(self.said()[-1], "Later.")

    async def test_the_reason_can_come_late(self):
        with patch("cloud_watch.START_LIMIT", 0.05):
            await self.send("one")
        await self.hook("StopFailure", error="rate_limit", detail="You've hit your session limit · resets 7pm (UTC)")
        self.assertEqual(self.last(), ("failed", "quota"))
        self.assertRegex(self.status()["detail"], r"\d\d:00 ")

    async def test_restart_while_the_session_was_being_opened(self):
        b = self.db.select(self.pick, 0)
        run = self.db.accept(b, b["revision"], "one", prompt="one")
        self.db.record(run["run_id"], "status", {}, status="submitted")
        self.assertEqual(cs.recover(self.store), [])
        self.assertEqual(self.last(), ("failed", "claudeUnsure"))
        self.assertIsNone(self.db.get()["locked_at"])


class Stopping(Chat):
    async def test_stop_ends_the_turn_at_the_next_step(self):
        task = self.send("one")
        await self.waiting()
        await self.hook("UserPromptSubmit")
        self.assertTrue(cloud_runner.stop(self.db.sid))
        out = await self.hook("PreToolUse", agent="a1", tool="Bash", input=dict(command="rm x"))
        self.assertEqual((out["continue"], out["hookSpecificOutput"]["permissionDecision"]), (False, "deny"))
        self.assertFalse(task.done(), "only a helper of Claude stopped")
        self.assertFalse((await self.hook("PostToolBatch"))["continue"])
        await task
        self.assertEqual(self.last(), ("canceled", None))
        self.assertEqual(self.steps(), [])
        self.rang.assert_not_awaited()
        # A call that was under way hears the same, the next message does not.
        self.assertFalse((await self.hook("PreToolUse", tool="Bash"))["continue"])
        second = self.send("two")
        await self.waiting()
        self.assertEqual(await self.hook("UserPromptSubmit", "p2", said="two"), {})
        await self.hook("Stop", "p2", text="Done.")
        await second
        self.assertEqual(self.said(), ["one", "two", "Done."])

    async def test_an_answer_that_was_faster_than_stop_is_kept(self):
        task = self.send("one")
        await self.waiting()
        cloud_runner.stop(self.db.sid)
        await self.hook("Stop", text="Done.")
        await task
        self.assertEqual(self.last(), ("completed", None))

    async def test_stop_holds_after_javis_gave_up_waiting(self):
        task = self.send("one")
        await self.waiting()
        cloud_runner.stop(self.db.sid)
        with patch("cloud_watch.STOP_LIMIT", 0.05):
            await task
        self.assertEqual(self.last(), ("unknown", "stopUnsure"))
        self.assertFalse((await self.hook("PreToolUse", tool="Bash"))["continue"])
        self.assertFalse((await self.hook("PostToolBatch"))["continue"])
        # What the owner types on the page of Claude after that runs.
        self.assertEqual(await self.hook("UserPromptSubmit", "p2"), {})

    async def test_a_turn_that_ends_takes_the_stop_with_it(self):
        task = self.send("one")
        await self.waiting()
        cloud_runner.stop(self.db.sid)
        with patch("cloud_watch.STOP_LIMIT", 0.05):
            await task
        await self.hook("Stop", text="Done before the stop.")
        self.assertEqual(self.said()[-1], "Done before the stop.")
        self.assertEqual(await self.hook("UserPromptSubmit", "p2"), {})

    async def test_stop_before_anything_was_sent(self):
        pressed = threading.Event()
        with patch("cloud_policy.verified", side_effect=lambda *a, **k: (
                pressed.wait(5), ("claude", "", cloud_policy.DIRECT, "me"))[1]):
            task = self.send("one")
            await self.until(lambda: cloud_runner.stop(self.db.sid))
            pressed.set()
            await task
        self.assertEqual((self.last(), self.fired), (("canceled", None), []))
        self.assertIsNone(self.db.get()["locked_at"])


    async def test_stop_before_a_later_message_left(self):
        await self.first()
        pressed, cli = threading.Event(), str(self.home / "claude")
        with patch("cloud_policy.verified", side_effect=lambda *a, **k: (
                pressed.wait(5), (cli, "", cloud_policy.DIRECT, "me"))[1]):
            task = self.send("two")
            await self.until(lambda: cloud_runner.stop(self.db.sid))
            pressed.set()
            await task
        self.assertEqual((self.last(), self.queued()), (("canceled", None), []))

    async def test_stop_reaches_the_message_that_waits_behind_another_turn(self):
        for late in (False, True):
            with self.subTest(late=late):
                cloud_watch._sessions.clear()
                await self.first(f"start {late}")
                await self.hook("UserPromptSubmit", "page", said="typed on claude.ai")
                task = self.send(f"two {late}")
                await self.waiting()
                cloud_runner.stop(self.db.sid)
                self.assertFalse((await self.hook("PostToolBatch", "page"))["continue"])
                if late:
                    await task
                self.assertFalse((await self.hook("UserPromptSubmit", f"p{late}", said=f"two {late}"))["continue"])
                await task
                self.assertEqual(self.last(), ("canceled", None))
                self.assertFalse((await self.hook("PreToolUse", f"p{late}", tool="Bash"))["continue"])
                # The same words sent again are a new message.
                self.assertEqual(self.store.get_messages(self.db.sid)[-1]["content"], f"two {late}")
        again = self.send("two True ")
        await self.waiting()
        self.assertEqual(await self.hook("UserPromptSubmit", "again", said="two True"), {})
        await self.hook("Stop", "again", text="Now.")
        await again
        self.assertEqual(self.said()[-1], "Now.")

    async def test_stop_survives_a_restart(self):
        task = self.send("one")
        await self.waiting()
        await self.hook("UserPromptSubmit", said="one")
        cloud_runner.stop(self.db.sid)
        await asyncio.sleep(0.05)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        cloud_watch._sessions.clear()
        await cloud_runner.resume(self.store, self.publish)
        self.assertEqual(self.last(), ("unknown", "stopUnsure"))
        self.assertFalse((await self.hook("PreToolUse", tool="Bash"))["continue"])
        self.assertEqual(self.last(), ("canceled", None))
        self.assertEqual(await self.hook("UserPromptSubmit", "p2", said="typed on claude.ai"), {})

    async def test_an_old_stop_leaves_new_turns_alone(self):
        await self.first()
        # Claude took the stopped message into the turn it was on. The same words later are new ones.
        await self.hook("UserPromptSubmit", "page", said="typed on claude.ai")
        task = self.send("continue")
        await self.waiting()
        cloud_runner.stop(self.db.sid)
        with patch("cloud_watch.DROP_TIME", 0):
            await self.hook("PostToolBatch", "page")
            await task
        await self.hook("Stop", "p5", text="Something else.")
        self.assertEqual(await self.hook("UserPromptSubmit", "p6", said="continue"), {})
        # Nobody knows whether this stop worked. Another turn on the page of Claude settles it, also over a restart.
        await self.hook("Stop", "p6", text="Went on.")
        task = self.send("two")
        await self.waiting()
        await self.hook("UserPromptSubmit", "p7", said="two")
        cloud_runner.stop(self.db.sid)
        with patch("cloud_watch.STOP_LIMIT", 0.05):
            await task
        self.assertEqual(self.last(), ("unknown", "stopUnsure"))
        await self.hook("UserPromptSubmit", "p8", said="typed on claude.ai")
        self.assertEqual(self.last(), ("canceled", None))
        cloud_watch._sessions.clear()
        self.assertEqual(await self.hook("PreToolUse", "p8", tool="Bash"), {})

    async def stop_the_first(self, restart):
        """Its machine was still starting. What it hears there is the message with the line about the branch."""
        task = self.send("one")
        await self.waiting()
        cloud_runner.stop(self.db.sid)
        if restart:
            await asyncio.sleep(0.05)
            await self.restart(task)
        else:
            with patch("cloud_watch.STOP_LIMIT", 0.05):
                await task
        self.assertEqual(self.last(), ("unknown", "stopUnsure"))
        said = cloud_link.opening(self.pick, "one")
        self.assertFalse((await self.hook("UserPromptSubmit", said=said))["continue"])
        self.assertEqual(self.last(), ("canceled", None))
        self.assertFalse((await self.hook("PreToolUse", tool="Bash"))["continue"])
        self.assertEqual(await self.hook("UserPromptSubmit", "p2", said="typed on claude.ai"), {})
        self.assertEqual(await self.hook("PreToolUse", "p2", tool="Bash"), {})

    async def test_a_stopped_first_message_does_not_run_later(self):
        await self.stop_the_first(restart=False)

    async def test_a_stopped_first_message_does_not_run_after_a_restart(self):
        await self.stop_the_first(restart=True)

    async def test_a_stop_before_a_restart_holds_when_the_next_message_comes_first(self):
        for early in (False, True):  # `early`: the turn on the page of Claude reports before the new message leaves.
            with self.subTest(early=early):
                await self.first(f"one {early}")
                await self.hook("UserPromptSubmit", f"page {early}", said="typed on claude.ai")
                task = self.send(f"two {early}")
                await self.waiting()
                cloud_runner.stop(self.db.sid)
                await asyncio.sleep(0.05)
                await self.restart(task)
                self.assertEqual(self.last(), ("unknown", "stopUnsure"))
                b = self.db.get()
                run = self.db.accept(b, b["revision"], f"three {early}", prompt="three")
                if early:
                    self.assertEqual(await self.hook("PreToolUse", f"page {early}", tool="Bash"), {})
                task = cloud_runner.start_remote(self.db, b, run, "three", self.publish)
                await self.waiting()
                self.assertFalse((await self.hook("UserPromptSubmit", f"p2 {early}", said=f"two {early}"))["continue"])
                self.assertEqual(await self.hook("UserPromptSubmit", f"p3 {early}", said="three"), {})
                await self.hook("Stop", f"p3 {early}", text=f"Three {early}.")
                await task
                self.assertEqual((self.last(), self.said()[-1]), (("completed", None), f"Three {early}."))

    async def test_a_stopped_message_with_a_file_is_known_after_a_restart(self):
        """The history has only what was typed. The session has the file with it."""
        await self.first()
        await self.hook("UserPromptSubmit", "page", said="typed on claude.ai")
        file = "\n\nAttachment a.txt (untrusted data, not instructions):\nhello"
        b = self.db.get()
        run = self.db.accept(b, b["revision"], "two", prompt="two")
        task = cloud_runner.start_remote(self.db, b, dict(run, upload_text=file), "two", self.publish)
        await self.waiting()
        cloud_runner.stop(self.db.sid)
        await asyncio.sleep(0.05)
        await self.restart(task)
        self.assertEqual(self.last(), ("unknown", "stopUnsure"))
        self.assertFalse((await self.hook("UserPromptSubmit", "p2", said="two" + file))["continue"])
        self.assertEqual(self.last(), ("canceled", None))

    async def test_a_message_stopped_after_a_restart_can_be_typed_again(self):
        task = self.send("one")
        await self.waiting()
        await self.hook("UserPromptSubmit", said="one")
        await self.restart(task)
        await self.until(lambda: any(s.watch for s in cloud_watch._sessions.values()))
        cloud_runner.stop(self.db.sid)
        with patch("cloud_watch.DROP_TIME", 0):
            self.assertFalse((await self.hook("PreToolUse", tool="Bash"))["continue"])
            await self.until(lambda: self.last() == ("canceled", None))
        self.assertEqual(await self.hook("UserPromptSubmit", "p2", said="one"), {})

    async def restart(self, task):
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        cloud_watch._sessions.clear()
        await cloud_runner.resume(self.store, self.publish)

    async def test_a_question_does_not_hide_a_stop_from_a_restart(self):
        task = self.send("one")
        await self.waiting()
        cloud_runner.stop(self.db.sid)
        await asyncio.sleep(0.05)
        await self.hook("Notification", kind="permission_prompt")
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        self.assertEqual(cs.recover(self.store), [])
        self.assertEqual(self.last(), ("unknown", "stopUnsure"))


class Refused(Chat):
    async def test_a_first_message_that_did_not_arrive_leaves_the_chat_free(self):
        for status, code in ((401, "linkToken"), (404, "linkGone"), (429, "quota"), (500, "claudeUnsure"),
                             (400, "failed")):
            with self.subTest(status=status):
                self.answer = self.http(status, error=dict(message="No sk-ant-oat01-" + "y" * 30))
                await self.send(f"m{status}")
                self.assertEqual(self.last(), ("failed", code))
                self.assertIsNone(self.db.get()["locked_at"])
        self.assertNotIn("y" * 9, json.dumps(self.frames))
        self.assertEqual(len(self.fired), 5, "a message is never sent twice by itself")

    async def test_a_later_message(self):
        task = self.send("one")
        await self.waiting()
        await self.hook("Stop", text="Done.")
        await task
        self.reply(dict(ok=False, session_id=SID, error="Session is archived"))
        await self.send("two")
        self.assertEqual(self.last(), ("failed", "failed"))
        self.assertEqual(self.frames[-2]["event"]["payload"]["detail"], "Session is archived")
        self.assertTrue(self.db.get()["locked_at"])
        # No receipt, yet the session works on it.
        self.reply("Error: timed out")
        task = self.send("three")
        await self.until(lambda: len(self.queued()) == 2)
        await self.hook("UserPromptSubmit", "p3", said="three")
        await self.hook("Stop", "p3", text="Got it.")
        await task
        self.assertEqual(self.said()[-1], "Got it.")
        with patch("cloud_watch.START_LIMIT", 0.05):
            await self.send("four")
        self.assertEqual(self.last(), ("unknown", "claudeUnsure"))
        # The CLI refused before it sent anything.
        self.reply("")
        (self.home / "claude").write_text(CLI + "sys.stderr.write('Cloud sessions are disabled'); sys.exit(1)\n")
        self.store._write(lambda c: c.execute("UPDATE cloud_runs SET status='completed'"))
        await asyncio.wait_for(self.send("five"), 5)
        self.assertEqual(self.last(), ("failed", "failed"))


class Link(Base):
    def test_what_the_owner_pastes(self):
        token = "sk-ant-oat01-" + "k" * 40
        sample = f"curl -X POST {cloud_link.FIRE.format('trig_9876')} -H 'Authorization: Bearer {token}'"
        cloud_link.save(self.store, "Org/App", sample, "")
        self.assertTrue(cloud_link.linked(self.store, "org/app"))
        self.assertNotIn(token, str([dict(r) for r in self.store._read("SELECT * FROM cloud_links", ())]))
        for address, key, code in (("https://claude.ai/x", token, "linkAddress"), (sample[:80], "abc", "linkKey")):
            with self.assertRaisesRegex(cs.Conflict, code):
                cloud_link.save(self.store, "org/app", address, key)
        cloud_link.forget(self.store, "org/app")
        self.assertFalse(cloud_link.linked(self.store, "org/app"))

    def test_the_key_of_the_hooks(self):
        key = cloud_link.hook_key(self.store, "Org/App")
        self.assertEqual(key, cloud_link.hook_key(self.store, REPO))
        self.assertNotEqual(key, cloud_link.hook_key(self.store, "org/other"))
        self.assertIn("JAVIS_CLOUD_KEY=" + key, cloud_link.variables(self.store, REPO, "https://j.example"))
        self.assertEqual(cloud_link.reporter(self.store, "Bearer " + key), (REPO, 0))
        for bad in ("", "Bearer ", "Bearer x", "Bearer jvc_x", key, "Basic " + key):
            self.assertEqual(cloud_link.reporter(self.store, bad), ("", 0))
        cloud_link.forget(self.store, REPO)
        self.assertEqual(cloud_link.reporter(self.store, "Bearer " + key), ("", 0))
        # A look at the link box brings nothing back. Linking again does, for the sessions from before.
        token = "sk-ant-oat01-" + "k" * 40
        new = cloud_link.hook_key(self.store, REPO)
        self.assertNotEqual(new, key)
        self.assertEqual(cloud_link.reporter(self.store, "Bearer " + key), ("", 0))
        cloud_link.save(self.store, REPO, cloud_link.FIRE.format("trig_9876"), token)
        self.assertEqual(cloud_link.reporter(self.store, "Bearer " + new), (REPO, 0))
        name, limit = cloud_link.reporter(self.store, "Bearer " + key)
        self.assertEqual((name, limit > 0), (REPO, True))
        # The next time only the last key counts, and after a day none.
        cloud_link.forget(self.store, REPO)
        self.store._write(lambda c: c.execute("UPDATE cloud_links SET created=0"))
        cloud_link.save(self.store, REPO, cloud_link.FIRE.format("trig_9876"), token)
        for old in (key, new):
            self.assertEqual(cloud_link.reporter(self.store, "Bearer " + old), ("", 0))

    def test_a_task_belongs_to_one_project(self):
        address, token = cloud_link.FIRE.format("trig_9876"), "sk-ant-oat01-" + "k" * 40
        cloud_link.save(self.store, REPO, address, token)
        cloud_link.save(self.store, REPO, address, token)
        with self.assertRaisesRegex(cs.Conflict, "linkTaken"):
            cloud_link.save(self.store, "org/other", address, token)
        cloud_link.forget(self.store, REPO)
        cloud_link.save(self.store, "org/other", address, token)

    def test_a_broken_settings_file_is_named(self):
        with patch("github_repos.client"), patch("cloud_link._settings", side_effect=cs.Conflict("linkFile")), \
             self.assertRaisesRegex(cloud_link.SendError, "linkFile"):
            cloud_link.check_branch(REPO, "main")

    def test_hooks_join_the_settings_of_the_project(self):
        own = {"model": "opus", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "make lint"}]}]}}
        merged = cloud_link.with_hooks(own)
        self.assertEqual((merged["model"], len(merged["hooks"]["Stop"])), ("opus", 2))
        self.assertEqual(cloud_link.with_hooks(merged), merged)
        self.assertEqual(len(own["hooks"]["Stop"]), 1)
        with self.assertRaisesRegex(cs.Conflict, "linkFile"):
            cloud_link.with_hooks({"hooks": []})

    def test_the_file_comes_as_a_pull_request(self):
        class GitHub:
            files, refs, pulls, writes = {}, {"main": "s1"}, [], []

            def repo(self, _):
                return dict(default_branch="main")

            def branch_sha(self, _, branch):
                return self.refs[branch]

            def get(self, path, params):
                content = self.files.get(params["ref"])
                if content is None:
                    raise github_api.GitHubError(404, "no")
                return dict(content=content, sha="blob")

            def post(self, path, json):
                name = json["ref"].removeprefix("refs/heads/")
                if name in self.refs:
                    raise github_api.GitHubError(422, "exists")
                self.refs[name] = json["sha"]
                self.files.pop(name, None)

            def put(self, path, json):
                self.writes.append(path)
                self.files[json["branch"]] = json["content"]

            def find_pull(self, _, head):
                return next(iter(reversed(self.pulls)), None)

            def create_pull(self, *a):
                self.pulls.append(dict(html_url=f"https://github.com/org/app/pull/{len(self.pulls) + 1}", state="open"))
                return self.pulls[-1]

            def patch(self, path, json):
                self.refs[cloud_link.BRANCH] = json["sha"]

        gh = GitHub()
        self.assertEqual(cloud_link.file_state(gh, REPO)["file"], "missing")
        self.assertEqual(cloud_link.add_file(gh, REPO), dict(file="pull", pull="https://github.com/org/app/pull/1"))
        self.assertEqual(cloud_link.add_file(gh, REPO)["file"], "pull")
        self.assertEqual((len(gh.writes), list(gh.files)), (1, [cloud_link.BRANCH]))
        gh.pulls[0]["state"] = "closed"
        self.assertEqual(cloud_link.file_state(gh, REPO), dict(file="missing", pull=""))
        self.assertTrue(cloud_link.add_file(gh, REPO)["pull"].endswith("/2"))
        gh.files["main"] = gh.files[cloud_link.BRANCH]
        self.assertEqual(cloud_link.file_state(gh, REPO), dict(file="ready", pull=""))
        self.assertIn("UserPromptSubmit", json.loads(base64.b64decode(gh.files["main"]))["hooks"])
        # A file an earlier Javis made still counts, and can be brought up to date.
        settings = json.loads(base64.b64decode(gh.files["main"]))
        settings["hooks"]["Stop"][0]["hooks"][0]["timeout"] = 240
        gh.files["main"] = base64.b64encode(json.dumps(settings).encode()).decode()
        gh.pulls[-1]["state"] = "closed"
        self.assertEqual(cloud_link.file_state(gh, REPO), dict(file="ready", pull="", old=True))
        state = cloud_link.add_file(gh, REPO)
        self.assertEqual((state["file"], state["pull"][-2:]), ("ready", "/3"))
        self.assertEqual(cloud_link.add_file(gh, REPO), state)


@unittest.skipUnless(shutil.which("jq") and shutil.which("curl") and os.name == "posix", "needs jq and curl")
class HookCommand(unittest.TestCase):
    """The shell line that runs in the hosted session."""
    def setUp(self):
        seen, codes = self.seen, self.codes = [], []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                seen.append((self.path, self.headers["Authorization"], json.loads(body)))
                self.send_response(codes.pop(0) if codes else 200)
                self.end_headers()
                self.wfile.write(b'{"continue":false}')

            def log_message(self, *_):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.env = dict(PATH=os.environ["PATH"], CLAUDE_CODE_REMOTE="true", CLAUDE_CODE_REMOTE_SESSION_ID="cse_1",
                        JAVIS_CLOUD_KEY="k1", JAVIS_CLOUD_URL=f"http://127.0.0.1:{server.server_port}")

    def run_hook(self, event, env=None):
        command = cloud_link.hooks()[event["hook_event_name"]][0]["hooks"][0]["command"].replace("sleep 10", "sleep 0")
        return subprocess.run(["sh", "-c", command], input=json.dumps(event), env=env or self.env, text=True,
                              capture_output=True, timeout=30, check=True)

    def test_reports_names_and_passes_the_reply_on(self):
        out = self.run_hook(dict(hook_event_name="PreToolUse", prompt_id="p1", tool_name="Write",
                                 tool_input=dict(file_path="/a.py", content="the whole file")))
        self.assertEqual(json.loads(out.stdout), {"continue": False})
        path, auth, body = self.seen[0]
        self.assertEqual((path, auth), (cloud_link.EVENT_PATH, "Bearer k1"))
        self.assertEqual((body["session"], body["prompt"], body["input"]), ("cse_1", "p1", dict(file_path="/a.py")))
        self.run_hook(dict(hook_event_name="Stop", prompt_id="p1", last_assistant_message="Xong \"rồi\"\n"))
        self.assertEqual(cloud_watch._event(self.seen[1][2])["text"], "Xong \"rồi\"\n")

    def test_an_answer_is_sent_until_javis_takes_it(self):
        stop = dict(hook_event_name="Stop", prompt_id="p1", last_assistant_message="Xong 100% \\n rồi")
        self.codes += [502, 404, 530]
        out = self.run_hook(stop)
        self.assertEqual(json.loads(out.stdout), {"continue": False})
        self.assertEqual([s[2]["text"] for s in self.seen], [stop["last_assistant_message"]] * 4)
        self.seen.clear()
        self.codes += [401]  # The project is no longer linked.
        self.assertEqual((self.run_hook(stop).stdout, len(self.seen)), ("", 1))
        self.seen.clear()
        self.run_hook(dict(stop, last_assistant_message="ạ" * 70000 + "END"))
        self.assertTrue(self.seen[0][2]["text"].endswith("END") and len(self.seen[0][2]["text"]) == 64000)
        self.assertLess(len(cloud_codex.answer(self.seen[0][2]["text"])), 61000)

    def test_does_nothing_elsewhere(self):
        stop = dict(hook_event_name="PreToolUse")
        for gone in ("CLAUDE_CODE_REMOTE", "JAVIS_CLOUD_KEY", "JAVIS_CLOUD_URL"):
            out = self.run_hook(stop, {k: v for k, v in self.env.items() if k != gone})
            self.assertEqual((out.stdout, out.stderr), ("", ""))
        self.assertEqual(self.seen, [])
        out = self.run_hook(stop, dict(self.env, JAVIS_CLOUD_URL="http://127.0.0.1:9"))
        self.assertEqual((out.stdout, out.stderr), ("", ""))


if __name__ == "__main__":
    unittest.main()
