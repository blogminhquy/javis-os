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
import types
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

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
        out = await cloud_watch.receive(self.store, dict(session=session, event=event, prompt=prompt, **more))
        await asyncio.sleep(0.01)
        return out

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
        await self.hook("UserPromptSubmit", "p2")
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
        await self.hook("UserPromptSubmit", "p2")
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

    async def test_a_turn_started_on_the_page_of_claude(self):
        """Its answer is not the answer to our message, unless Claude took our message into it."""
        for follows, answer in ((True, "ours"), (False, "both")):
            with self.subTest(follows=follows):
                task = self.send(f"start {follows}")
                await self.waiting()
                await self.hook("Stop", f"a{follows}", text="ok")
                await task
                await self.hook("UserPromptSubmit", f"page{follows}")
                task = self.send(f"more {follows}")
                await self.waiting()
                await self.hook("Stop", f"page{follows}", text="both")
                if follows:
                    await self.hook("UserPromptSubmit", "mine")
                    await self.hook("Stop", "mine", text="ours")
                await task
                self.assertEqual(self.said()[-1], answer)

    async def test_ends_that_are_no_answer(self):
        cases = [(dict(event="StopFailure", error="rate_limit"), ("failed", "quota")),
                 (dict(event="StopFailure", error="authentication_failed"), ("failed", "login")),
                 (dict(event="StopFailure", error="server_error", detail="529 busy"), ("failed", "failed")),
                 (dict(event="Interrupt"), ("canceled", None)),
                 (dict(event="Notification", kind="permission_prompt"), ("needs_input", None))]
        for i, (event, end) in enumerate(cases):
            with self.subTest(event=event):
                task = self.send(f"m{i}")
                await self.waiting()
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
        await self.hook("Stop", "other", text="From the page of Claude.")
        self.assertEqual(len(self.said()), 2)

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
        self.assertEqual(await self.hook("UserPromptSubmit", "p2"), {})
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
        await self.hook("UserPromptSubmit", "p3")
        await self.hook("Stop", "p3", text="Got it.")
        await task
        self.assertEqual(self.said()[-1], "Got it.")
        with patch("cloud_watch.START_LIMIT", 0.05):
            await self.send("four")
        self.assertEqual(self.last(), ("unknown", "claudeUnsure"))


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
        key = cloud_link.hook_key(self.store)
        self.assertEqual(key, cloud_link.hook_key(self.store))
        self.assertIn("JAVIS_CLOUD_KEY=" + key, cloud_link.variables(self.store, "https://j.example"))
        self.assertTrue(cloud_link.authorized(self.store, "Bearer " + key))
        for bad in ("", "Bearer ", "Bearer x", key, "Basic " + key):
            self.assertFalse(cloud_link.authorized(self.store, bad))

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
                self.refs[json["ref"].removeprefix("refs/heads/")] = json["sha"]

            def put(self, path, json):
                self.writes.append(path)
                self.files[json["branch"]] = json["content"]

            def find_pull(self, _, head):
                return next(iter(self.pulls), None)

            def create_pull(self, *a):
                self.pulls.append(dict(html_url="https://github.com/org/app/pull/1"))
                return self.pulls[0]

        gh = GitHub()
        self.assertEqual(cloud_link.file_state(gh, REPO)["file"], "missing")
        self.assertEqual(cloud_link.add_file(gh, REPO), dict(file="pull", pull="https://github.com/org/app/pull/1"))
        self.assertEqual(cloud_link.add_file(gh, REPO)["file"], "pull")
        self.assertEqual((len(gh.writes), list(gh.files)), (1, [cloud_link.BRANCH]))
        gh.files["main"] = gh.files[cloud_link.BRANCH]
        self.assertEqual(cloud_link.file_state(gh, REPO), dict(file="ready", pull=""))
        self.assertIn("UserPromptSubmit", json.loads(base64.b64decode(gh.files["main"]))["hooks"])


@unittest.skipUnless(shutil.which("jq") and shutil.which("curl") and os.name == "posix", "needs jq and curl")
class HookCommand(unittest.TestCase):
    """The shell line that runs in the hosted session."""
    def setUp(self):
        seen = self.seen = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                seen.append((self.path, self.headers["Authorization"], json.loads(body)))
                self.send_response(200)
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
        command = cloud_link.hooks()[event["hook_event_name"]][0]["hooks"][0]["command"]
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
