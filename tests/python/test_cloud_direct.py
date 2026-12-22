"""Codex Cloud straight from the chat: no check beforehand, no lost answers, no dead chats.

The CLI is a stand-in that speaks the events and stderr lines of codex-cli 0.179.0 (codex-rs/exec). No network."""
from _paths import ROOT  # noqa: F401 - initialize test paths
import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import cloud_codex
import cloud_policy
import cloud_process
import cloud_runner
import cloud_store as cs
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
    out(type="turn.started")
if step.get("hang"):
    signal.signal(signal.SIGINT, lambda *_: sys.exit(0))
    print("{}", flush=True)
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
        ):
            ctx.start()
            self.addCleanup(ctx.stop)

    def plan(self, *steps):
        (self.home / "plan.json").write_text(json.dumps(steps))

    def calls(self):
        return [json.loads(line) for line in (self.home / "calls.jsonl").read_text().splitlines()]

    async def turn(self, text, name=None):
        b = self.db.get()
        if not b.get("locked_at"):
            b = self.db.select(self.pick, b.get("revision", 0))
        run = self.db.accept(b, b["revision"], name or text, prompt=text)
        await cloud_process.execute(self.db, b, run, text, self.sent)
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

    async def test_lost_connection_or_restart_can_go_on(self):
        self.plan(dict(thread=A, stderr="Error: app-server stream disconnected: gone\n", code=1),
                  dict(thread=A, answer="here is the result"))
        self.assertEqual((await self.turn("long job"))["status"], "unknown")
        self.assertTrue(self.db.get()["locked_at"])
        self.assertEqual((await self.turn("continue"))["status"], "completed")
        self.assertIn("resume", self.calls()[1]["argv"])
        b = self.db.get()
        self.db.accept(b, b["revision"], "interrupted by an update")
        cs.recover(self.store)
        self.assertEqual(self.db.recent()["status"], "unknown")
        self.assertEqual(self.db.accept(b, b["revision"], "continue 2")["remote_id"], A)
        with self.assertRaisesRegex(cs.Conflict, "preparing"):
            self.db.accept(b, b["revision"], "too soon")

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
        self.assertEqual((await self.turn("next"))["status"], "completed")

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
        self.assertEqual((run["status"], run["branch"], self.chat()[-1]), ("completed", None, "Fixed."))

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
