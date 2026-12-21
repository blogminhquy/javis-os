"""Actual dashboard web socket, FastAPI and SQLite. GitHub and Cloud are contract fixtures."""
from _paths import ROOT  # noqa: F401 - initialize test paths
import os
import tempfile
import unittest
from unittest.mock import patch, Mock
from pathlib import Path

root = tempfile.TemporaryDirectory()
os.environ.update(JAVIS_STATE_DIR=root.name, JAVIS_CLOUD_PICKER="1")
from fastapi.testclient import TestClient
import main


class SocketTests(unittest.TestCase):
    def test_cloud_only(self):
        store = main.get_store()
        brain = main._brain_key("brain")
        sid = store.create_session(brain=brain)
        store.set_pinned_model(sid, "anthropic-cli", "opus")
        api = TestClient(main.app, base_url="http://127.0.0.1")
        url = f"/github/session/{sid}/execution"
        data = dict(brain="brain", revision=0, provider="anthropic-cli", model_id="opus", account_ref="main",
                    full_name="org/app", base_ref="main", target_preference="auto", effective_target="cloud")
        gh = Mock()
        gh.branch_sha.return_value = "a"*40
        gh.repo.return_value = {"id": 1, "full_name": "org/app"}
        cli = Path(root.name) / "fixture"
        cli.write_text("""#!/usr/bin/env python3
import sys
if '-p' in sys.argv:
    assert sys.stdin.read() == 'fixture'
    print('{"ok":true,"session_id":"session_demo","url":"https://claude.ai/code/session_demo"}')
else:
    print('View: https://claude.ai/code/session_demo')
""")
        cli.chmod(0o700)
        with patch("github_repos.client",return_value=gh), patch("cloud_policy.supports",return_value=True), \
             patch("cloud_policy.verified",return_value=(str(cli),"--environment","sandbox","fixture")), \
             patch("cloud_results.remember_setup",return_value=""), patch("cloud_claude.context"), \
             patch("github_repos.ensure_clone",side_effect=AssertionError) as clone, \
             patch("github_repos.ensure_worktree",side_effect=AssertionError) as tree, \
             patch("github_repos.seed_session",side_effect=AssertionError) as seed, \
             patch("github_repos.revive_worktrees",side_effect=AssertionError) as revive, \
             patch("github_work.after_turn",side_effect=AssertionError) as ship:
            selected = api.put(url, json=data)
            self.assertEqual(selected.status_code, 200, selected.text)
            b = selected.json()["binding"]
            with api.websocket_connect("/ws", headers={"host":"127.0.0.1:7777", "origin":"http://127.0.0.1:7777"}) as ws:
                self.assertEqual(ws.receive_json()["type"],"hello")
                msg = dict(session_id=sid, brain="brain", client_msg_id="id0", message="fixture",execution_text="fixture")
                ws.send_json(msg)
                self.assertEqual(ws.receive_json()["execution_error"],"stale")
                ws.send_json(dict(msg,execution=dict(b,effective_target="local")))
                self.assertEqual(ws.receive_json()["execution_error"],"stale")
                with patch("main._route_ready", return_value=False):
                    ws.send_json(dict(msg, execution=b))
                    self.assertEqual(ws.receive_json()["execution_error"], "unavailable")
                ws.send_json(dict(msg, execution=b, message="password=fixture", execution_text="password=fixture"))
                self.assertEqual(ws.receive_json()["execution_error"], "sensitive")
                self.assertEqual(store.get_messages(sid), [])
                for i in range(2):
                    packet = dict(msg, client_msg_id="id"+str(i), execution=b)
                    ws.send_json(packet)
                    event = ws.receive_json()
                    self.assertEqual(event["type"], "chat_ack", event)
                    self.assertFalse(event.get("rejected"),event)
                    while True:
                        event = ws.receive_json()
                        self.assertNotEqual(event["type"], "response")
                        if event["type"] == "turn_done":
                            break
                    ws.send_json(packet)
                    self.assertTrue(ws.receive_json()["dup"])
                saved = api.get(url,params={"brain":"brain"}).json()
                self.assertEqual(saved["run"]["status"],"queued")
                rid = saved["run"]["run_id"]
                seq = saved["run"]["last_seq"]
                replay = api.get(url, params={"brain":"brain","cursor":rid,"after":seq-1}).json()
                self.assertEqual([e["seq"] for e in replay["events"]], [seq])
                self.assertEqual(replay["events"][0]["run_id"], rid)
                self.assertNotIn("principal", saved["binding"])
                for endpoint in ("merge", "push", "review", "next", "detach", "base"):
                    self.assertEqual(api.post(f"/github/session/{sid}/{endpoint}").status_code, 409)
                with patch("cloud_policy.verified", return_value=(str(cli),"--environment","sandbox","other")):
                    ws.send_json(dict(packet,client_msg_id="changed"))
                    self.assertEqual(ws.receive_json()["execution_error"], "account")
                self.assertEqual(saved["run"]["remote_id"],"session_demo")
                self.assertEqual(len(store.get_messages(sid)),2)
                self.assertFalse(store.set_pinned_model(sid,"gemini","x"))
                self.assertFalse(store.set_pinned_reasoning(sid,"high"))
                self.assertFalse(store.set_project(sid,"other"))
                fork = api.put("/github/session/another/execution", json=dict(data, fork_from=sid))
                self.assertEqual(fork.status_code, 200, fork.text)
                self.assertIsNone(fork.json()["binding"]["locked_at"])
                self.assertFalse(store.get_messages("another"))
                self.assertEqual(api.put(url,json=dict(data,revision=1)).status_code,409)
                with patch.dict(os.environ,JAVIS_CLOUD_PICKER="0"):
                    ws.send_json(dict(packet,client_msg_id="off"))
                    self.assertEqual(ws.receive_json()["execution_error"],"disabled")
                    self.assertTrue(api.get(url,params={"brain":"brain"}).json()["run"]["url"])
            for spy in (clone,tree,seed,revive,ship):
                spy.assert_not_called()


if __name__ == "__main__":
    unittest.main()
