"""Two live subprocess fixture turns per adapter, deliberately no network or real accounts."""
from _paths import ROOT  # noqa: F401 - initialize test paths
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
    assert sys.stdin.read() == "private prompt"
    if "resume" in sys.argv:
        assert uid in sys.argv
    print(json.dumps({"type":"thread.started","thread_id":uid}))
    print(json.dumps({"type":"item.completed","item":{"type":"agent_message","text":"public answer"}}))
    print(json.dumps({"type":"turn.completed"}))
elif "-p" in sys.argv:
    assert "session_example" in sys.argv and sys.stdin.read() == "private prompt"
    print(json.dumps({"ok":True,"session_id":"session_example","url":"https://claude.ai/code/session_example"}))
else:
    print("View: https://claude.ai/code/session_example")
'''


class ProcessTests(unittest.IsolatedAsyncioTestCase):
    async def test_two_turns(self):
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp)/"cli"
            exe.write_text(CLI)
            exe.chmod(0o700)
            store = sessions.SessionStore(Path(tmp)/"db")
            for provider in ("openai-oauth", "anthropic-cli"):
                sid = store.create_session()
                db = cs.Execution(store, sid, "brain")
                pick = dict(provider=provider, account_ref="main", model_id="test", env_ref="env", principal="fixture",
                            effective_target="cloud", full_name="org/app", base_ref="main", base_sha="a"*40)
                db.select(pick, 0)
                with patch.dict("os.environ", {"PRIVATE_SENTINEL":"yes","JAVIS_CLOUD_PICKER":"1"}), \
                     patch("cloud_policy.verified", return_value=(str(exe), "--env", "env", "fixture")), \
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
