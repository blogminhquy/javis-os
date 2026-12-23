"""Two live subprocess fixture turns per adapter, deliberately no network or real accounts."""
from _paths import ROOT  # noqa: F401 - initialize test paths
import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
import sessions
import cloud_store as cs
import cloud_process

CLI = r'''#!/usr/bin/env python3
import json,os,sys
assert not os.getenv("PRIVATE_SENTINEL")
assert not os.getenv("OPENAI_API_KEY")
assert "private prompt" not in str(sys.argv)
uid = "01234567-89ab-cdef-0123-456789abcdef"
if "exec" in sys.argv:
    assert os.path.isdir(".git") and os.listdir() == [".git"]
    assert not os.listdir(".git/objects/pack")
    assert "[remote " not in open(".git/config").read()
    assert sys.stdin.read() == "private prompt"
    if "resume" in sys.argv:
        assert uid in sys.argv
    print(json.dumps({"type":"thread.started","thread_id":uid}))
    print(json.dumps({"type":"item.completed","item":{"type":"agent_message","text":"public answer"}}))
    print(json.dumps({"type":"turn.completed"}))
elif "--cloud" in sys.argv:
    assert "session_example" in sys.argv and sys.stdin.read() == "private prompt"
    print(json.dumps({"ok":True,"session_id":"session_example","url":"https://claude.ai/code/session_example"}))
else:
    assert "-p" in sys.argv and "--environment" in sys.argv and "--ref" in sys.argv
    print(json.dumps(dict(ok=True,session_id="session_example",pool_id="ccpool_env",url="https://claude.ai/code/session_example")))
'''


class ProcessTests(unittest.IsolatedAsyncioTestCase):
    async def test_pipe_error_reaps_child(self):
        import os
        import sys

        async def stop(chunk):
            raise cs.Conflict("callback")

        for callback, expected in ((None, "size"), (stop, "callback")):
            with self.subTest(expected), self.assertRaisesRegex(cs.Conflict, expected):
                job = cloud_process.process([sys.executable, "-c", "import sys; sys.stdout.write('x'*32000000)"],
                                            os.environ.copy(), os.getcwd(), consume=callback)
                await asyncio.wait_for(job, 8)

    async def test_moved_ref_after_admission(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = sessions.SessionStore(Path(tmp)/"db")
            db = cs.Execution(store, store.create_session(), "brain")
            pick = dict(provider="openai-oauth", account_ref="main", model_id="test", env_ref="env",
                        principal="fixture", effective_target="cloud", full_name="org/app", github_id=2,
                        repo_id=3, base_ref="main", base_sha="a"*40)
            db.select(pick, 0)
            run = db.accept(pick, 1, "first")
            with patch.dict("os.environ", JAVIS_CLOUD_PICKER="1"), \
                 patch("cloud_policy.verified", return_value=("cli", "--env", "env", "fixture")), \
                 patch("config.read_settings", return_value={}), patch("github_repos.user_id", return_value=2), \
                 patch("github_repos.client") as gh, patch("cloud_process.process") as cli:
                gh.return_value.repo.return_value = {"id":3}
                gh.return_value.branch_sha.return_value = "b"*40
                await cloud_process.execute(db, pick, run, "private prompt", AsyncMock())
                cli.assert_not_called()
                self.assertEqual((db.recent()["status"], db.recent()["error"]), ("failed", "ref_changed"))

    async def test_socket_lifetime(self):
        import cloud_runner
        from types import SimpleNamespace
        finished = asyncio.Event()
        started = asyncio.Event()

        async def worker(*args, **_):
            started.set()
            await finished.wait()

        async def subscriber():
            cloud_runner.start_remote(SimpleNamespace(sid="session"), {}, {}, "", None)
            await asyncio.Event().wait()

        with patch("cloud_process.execute", side_effect=worker):
            ws = asyncio.create_task(subscriber())
            await asyncio.wait_for(started.wait(), timeout=2)
            ws.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await ws
            self.assertTrue(cloud_runner.running("session"))
            self.assertEqual(cloud_runner.snapshot(),
                             [{"session_id": "session", "text": "", "cloud": True, "elapsed": 0}])
            finished.set()
            await asyncio.sleep(0)
            self.assertFalse(cloud_runner.running("session"))

    @patch("cloud_policy.recheck_submission", new=lambda *_: None)
    async def test_git_preparation_fails_before_submission(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = sessions.SessionStore(Path(tmp)/"db")
            sid = store.create_session()
            db = cs.Execution(store, sid, "brain")
            pick = dict(provider="anthropic-cli", account_ref="main", model_id="test", env_ref="env",
                        principal="fixture", effective_target="cloud", full_name="org/app",
                        base_ref="main", base_sha="a"*40)
            db.select(pick, 0)
            with patch.dict("os.environ", JAVIS_CLOUD_PICKER="1"), \
                 patch("cloud_policy.verified", return_value=("cli", "--environment", "env", "fixture")), \
                 patch("cloud_claude.context", side_effect=OSError), patch("cloud_process.process") as cli:
                run = db.accept(pick, 1, "first")
                await cloud_process.execute(db, pick, run, "private prompt", AsyncMock())
                cli.assert_not_called()
                self.assertEqual(db.recent()["status"], "failed")
                self.assertNotIn("submitted", str(db.events(run["run_id"])))
                self.assertTrue(db.accept(pick, 1, "first")["duplicate"])
                self.assertIsNone(db.accept(pick, 1, "manual-retry")["remote_id"])

    @patch("cloud_policy.recheck_submission", new=lambda *_: None)
    async def test_hosted_session_is_dedicated_and_never_recreated(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp)/"cli"
            exe.write_text(CLI)
            exe.chmod(0o700)
            store = sessions.SessionStore(Path(tmp)/"db")
            db = cs.Execution(store, store.create_session(), "brain")
            env = "env_example:session_example"
            pick = dict(provider="anthropic-cli", account_ref="main", model_id="test", env_ref=env,
                        principal="fixture", effective_target="cloud", full_name="org/app",
                        base_ref="main", base_sha="b"*40)
            db.select(pick, 0)
            with patch.dict("os.environ", JAVIS_CLOUD_PICKER="1"), \
                 patch("cloud_policy.verified", return_value=(str(exe), "--environment", env, "fixture")), \
                 patch("cloud_claude.context") as git, patch("cloud_claude.create") as create:
                for i in range(2):
                    run = db.accept(pick, 1, str(i))
                    await cloud_process.execute(db, pick, run, "private prompt", AsyncMock())
                    self.assertEqual(db.recent()["status"], "queued")
                    self.assertEqual(db.recent()["remote_id"], "session_example")
                git.assert_not_called()
                create.assert_not_called()
            self.assertTrue(store.delete(db.sid))
            second = cs.Execution(store, store.create_session(), "brain")
            second.select(pick, 0)
            with self.assertRaisesRegex(cs.Conflict, "unverified"):
                second.accept(pick, 1, "another", prompt="new chat")
            self.assertFalse(second.get()["locked_at"])
            self.assertFalse(store.get_messages(second.sid))

    @patch("cloud_policy.recheck_submission", new=lambda *_: None)
    async def test_two_turns(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp)/"cli"
            exe.write_text(CLI)
            exe.chmod(0o700)
            store = sessions.SessionStore(Path(tmp)/"db")
            for provider in ("openai-oauth", "anthropic-cli"):
                sid = store.create_session()
                db = cs.Execution(store, sid, "brain")
                environment = "ccpool_env" if provider == "anthropic-cli" else "env"
                pick = dict(provider=provider, account_ref="main", model_id="test", env_ref=environment, principal="fixture",
                            effective_target="cloud", full_name="org/app", base_ref="main", base_sha="a"*40)
                db.select(pick, 0)
                with patch.dict("os.environ", {"PRIVATE_SENTINEL":"yes","JAVIS_CLOUD_PICKER":"1"}), \
                     patch("cloud_policy.verified", return_value=(str(exe), "--env", environment, "fixture")), \
                     patch("cloud_claude.context") as git, patch("github_work.after_turn", side_effect=AssertionError):
                    for i in range(2):
                        run = db.accept(pick, 1, str(i))
                        await cloud_process.execute(db, pick, run, "private prompt", AsyncMock())
                        saved = db.recent()
                        self.assertEqual(saved["status"], "queued" if provider == "anthropic-cli" else "completed")
                        if i:
                            self.assertEqual(saved["remote_id"], run["remote_id"])
                        events = db.events(run["run_id"], 1)
                        self.assertEqual(events[0]["seq"], 2)
                        self.assertNotIn("private prompt", str(events))
                    self.assertEqual(git.call_count, int(provider == "anthropic-cli"))
                    self.assertEqual(len(store.get_messages(sid)), 0 if provider == "anthropic-cli" else 2)


if __name__ == "__main__":
    unittest.main()
