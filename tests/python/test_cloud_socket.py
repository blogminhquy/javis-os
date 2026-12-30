"""Actual dashboard web socket, FastAPI and SQLite. GitHub and Cloud are contract fixtures."""
from _paths import ROOT  # noqa: F401 - initialize test paths
import os
import tempfile
import unittest
from unittest.mock import patch, Mock
from pathlib import Path

root = tempfile.TemporaryDirectory()
os.environ.update(JAVIS_STATE_DIR=root.name, JAVIS_CLOUD_PICKER="1")
from anyio.from_thread import start_blocking_portal
from fastapi.testclient import TestClient
import main


class SocketTests(unittest.TestCase):
    def test_local_after_cloud_in_multi_repo_project(self):
        with patch("main._inherited_repos", return_value=["org/demo", "org/other"]):
            self.local_greeting(switch=True)

    def test_local_greeting_must_reach_the_selected_profile(self):
        self.local_greeting()

    def local_greeting(self, switch=False):
        import cloud_policy
        import cloud_store
        import fast_path_runtime
        self.assertTrue(fast_path_runtime.is_small_talk("hello"))
        self.enterContext(patch("main._brain_root", return_value=root.name))
        (Path(root.name) / ".git").write_text("fixture")
        store = main.get_store()
        brain = main._brain_key("brain")
        sid = store.create_session(brain=brain)
        db = cloud_store.Execution(store, sid, brain)
        api = TestClient(main.app, base_url="http://127.0.0.1")
        pick = db.select(dict(provider="openai-oauth", model_id="fixture-codex", account_ref="extra",
                              full_name="org/demo", base_ref="main", target_preference="local",
                              effective_target="local", github_id=1, repo_id=2, base_sha="b"*40,
                              principal=cloud_policy.principal("openai-oauth", "profile-b")), 0)
        if switch:
            cloud = db.select(dict(pick, target_preference="cloud", effective_target="cloud"), pick["revision"])
            pick = db.select(pick, cloud["revision"])
        gh = Mock()
        gh.branch_sha.return_value = "b"*40
        gh.repo.return_value = {"id":2}
        route = ("openai-oauth", "oauth", "", "fixture-codex")
        with patch("github_repos.client", return_value=gh), patch("github_repos.user_id", return_value=1), \
             patch("main._route_ready", return_value=True), patch("main._chat_provider_for_session", return_value=route), \
             patch("cloud_runner.prepare_local"), patch("cloud_runner.checked_local_cwd", return_value=root.name), \
             patch("plan_accounts.current", return_value="extra"), patch("plan_accounts.home", return_value=Path(root.name)), \
             patch("codex_steer._codex_account", return_value="profile-b"), patch("main._apply_codex_hub"), \
             patch("openai_oauth.write_codex_auth"), patch("openai_oauth.valid_creds", return_value={"account_id":"profile-a"}) as primary, \
             patch("main._FAST_PATH.prepare", return_value=None) as shortcut, patch("main.CodexCLI") as cli, \
             patch("main._plan_account_apply", side_effect=RuntimeError("fixture stop before dispatch")) as apply, \
             patch("github_work.after_turn"), \
             api.websocket_connect("/ws", headers={"host":"127.0.0.1:7777","origin":"http://127.0.0.1:7777"}) as ws:
            self.assertEqual(ws.receive_json()["type"], "hello")
            ws.send_json(dict(session_id=sid, brain="brain", client_msg_id="greet", message="hello", execution=pick))
            frames = [ws.receive_json()]
            self.assertFalse(frames[0].get("rejected"), frames[0])
            while frames[-1]["type"] != "turn_done":
                frames.append(ws.receive_json())
            self.assertEqual(apply.call_count, 1, frames)
            self.assertEqual(apply.call_args.args[:2], (cli.return_value, "openai-oauth"))
            shortcut.assert_not_called()
            primary.assert_not_called()

    def test_codex_public_turns(self):
        """Use the socket and message history with a deterministic official CLI protocol fixture."""
        self.codex_turns("sandbox", "'--env' in sys.argv and sys.stdin.read()=='one'")

    def test_codex_without_setup(self):
        """The same chat with nothing prepared: the project comes from Git origin and the first message."""
        self.codex_turns("direct", "'--env' not in sys.argv and sys.stdin.read().endswith('\\n\\none') "
                                   "and 'github.com/org/demo.git' in open('.git/config').read()")

    def test_cloud_uploads(self):
        staging = Path(main.STAGING)
        staging.mkdir(exist_ok=True)
        (staging / "demo.py").write_text("print(123)")
        (staging / "screen.png").write_bytes(b"\x89PNG\r\n\x1a\nfixture")
        self.codex_turns("direct", "'print(123)' in sys.stdin.read() and '--image' in sys.argv", uploads=True)

    def test_codex_takes_more_while_it_runs(self):
        """The second message comes over HTTP while the first turn runs. It waits, and is the next turn by itself."""
        self.codex_turns("direct", "sys.stdin.read().endswith('\\n\\none') and wait()", meanwhile=True)

    def partner(self):
        path = Path(root.name) / "developer.md"
        path.write_text("---\nname: Dev\nrole: Reviewer\nassets:\n  repos:\n    - full_name: org/demo\n"
                        "  files:\n    - path: private.txt\n---\nAlways check the tests.")
        self.enterContext(patch("main._agent_read_path", return_value=path))
        self.enterContext(patch("main._agent_memory", side_effect=AssertionError("private memory")))
        return "agent:developer"

    def test_core_project_keeps_its_model(self):
        import javis_core
        row = dict(channel=javis_core.CHANNEL, pinned_provider="openai-oauth", pinned_model="dev",
                   execution_locked_at=1)
        with patch("main._core_pin", return_value={"provider": "anthropic-cli", "model": "opus"}):
            self.assertEqual(main._chat_selected({}, row)["model"], "dev")
            self.assertEqual(main._chat_selected({}, dict(row, execution_locked_at=None))["model"], "opus")

    def test_partner_codex(self):
        self.codex_turns("direct", "(s := sys.stdin.read()) and 'Dev' in s and 'Reviewer' in s "
                         "and 'Always check the tests.' in s and 'private.txt' not in s",
                         channel=self.partner())

    def codex_turns(self, env, first, uploads=False, meanwhile=False, channel="web"):
        import cloud_store
        store = main.get_store()
        brain = main._brain_key("brain")
        sid = store.create_session(brain=brain, channel=channel)
        db = cloud_store.Execution(store, sid, brain)
        gh = Mock()
        gh.branch_sha.return_value = "b"*40
        gh.repo.return_value = {"id": 2, "full_name": "org/demo"}
        cli, gate = Path(root.name) / f"codex-{env}", Path(root.name) / "gate"
        cli.write_text("""#!/usr/bin/env python3
import json,os,sys,time
def wait():
    while not os.path.exists(GATE):
        time.sleep(.02)
    return True
uid='01234567-89ab-cdef-0123-456789abcdef'
assert '--cloud' in sys.argv and '--json' in sys.argv
if 'resume' in sys.argv:
    if UPLOADS:
        assert open(sys.argv[sys.argv.index('--image')+1], 'rb').read().endswith(b'fixture')
    assert uid in sys.argv and sys.stdin.read()=='two'
else:
    assert FIRST
print(json.dumps(dict(type='thread.started', thread_id=uid)))
print(json.dumps(dict(type='item.completed', item=dict(type='reasoning',text='hidden'))))
print(json.dumps(dict(type='item.completed', item=dict(type='agent_message',text='fixture answer'))))
print(json.dumps(dict(type='turn.completed', usage=dict(input_tokens=13))))
""".replace("FIRST", first).replace("UPLOADS", str(uploads)).replace("GATE", repr(str(gate))))
        cli.chmod(0o700)
        api = TestClient(main.app, base_url="http://127.0.0.1")
        pick = dict(provider="openai-oauth", model_id="fixture", account_ref="main",
                    full_name="org/demo", base_ref="main", target_preference="auto", effective_target="cloud",
                    principal="fixture", github_id=1, env_ref=env, repo_id=2, base_sha="b"*40)
        selection = db.select(pick, 0)
        # One loop for the socket and the requests, as on a real server.
        with start_blocking_portal() as api.portal, \
             patch("github_repos.client", return_value=gh), patch("github_repos.user_id", return_value=1), \
             patch("main._route_ready",return_value=True), patch("cloud_policy.supports",return_value=True), \
             patch("main._chat_provider_for_session",return_value=("openai-oauth","","","fixture")), \
             patch("cloud_policy.verified",return_value=(str(cli),"--env",env,"fixture")), \
             patch("github_work.after_turn",side_effect=AssertionError) as ship, \
             patch("github_repos.ensure_clone",side_effect=AssertionError) as clone, \
             api.websocket_connect("/ws", headers={"host":"127.0.0.1:7777","origin":"http://127.0.0.1:7777"}) as ws:
            self.assertEqual(ws.receive_json()["type"], "hello")
            for msg in ("one", "two"):
                packet = dict(session_id=sid,brain="brain",client_msg_id=msg,message=msg,
                              execution_text=msg,execution=selection)
                if channel != "web" and msg == "one":
                    with patch("main._cloud_partner_instructions", return_value="password=fixture"):
                        ws.send_json(packet)
                        self.assertEqual(ws.receive_json()["execution_error"], "partnerSensitive")
                    self.assertEqual(store.get_messages(sid), [])
                if uploads:
                    bad = dict(packet, execution_uploads=["../demo.py"])
                    ws.send_json(bad)
                    self.assertEqual(ws.receive_json().get("execution_error"), "context")
                    packet["execution_uploads"] = ["demo.py", "screen.png"] if msg == "one" else ["screen.png"]
                ws.send_json(packet)
                frames = [ws.receive_json()]
                self.assertEqual(frames[0]["type"],"chat_ack")
                self.assertFalse(frames[0].get("rejected"), frames[0])
                if meanwhile:
                    more = api.post(f"/github/session/{sid}/execution/more",
                                    json=dict(brain="brain", message="two", client_id="two")).json()
                    self.assertEqual((more.get("ok"), more.get("mode")), (True, "after"), more)
                    held = api.get(f"/sessions/{sid}/steer").json()["items"]
                    self.assertEqual([(i["id"], i["text"], i["mode"]) for i in held], [(more["steer_id"], "two", "after")])
                    gate.touch()
                    while [f["type"] for f in frames].count("turn_done") < 2:
                        frames.append(ws.receive_json())
                    self.assertEqual([f["type"] for f in frames if f["type"] in ("response", "turn_done", "steer_turn")],
                                     ["response", "turn_done", "steer_turn", "response", "turn_done"])
                    break
                while frames[-1]["type"] != "turn_done":
                    frames.append(ws.receive_json())
                self.assertEqual(sum(x["type"]=="response" for x in frames), 1)
                self.assertNotIn("hidden", str(frames))
                self.assertEqual(db.recent()["status"],"completed")
                ws.send_json(packet)
                self.assertTrue(ws.receive_json()["dup"])
            from cloud_uploads import listed
            self.assertEqual([m["content"] for m in store.get_messages(sid)],
                             [listed(["demo.py", "screen.png"] if uploads else [], "one"), "fixture answer",
                              listed(["screen.png"] if uploads else [], "two"), "fixture answer"])
            ship.assert_not_called()
            clone.assert_not_called()

    def test_cloud_only(self):
        self.claude_turns()

    def test_explicit_cloud_repo_outside_project_defaults(self):
        self.claude_turns(project_repos=["org/first", "org/second", "org/third"])

    def test_partner_claude_and_forks(self):
        self.claude_turns(channel=self.partner())

    def claude_turns(self, project_repos=None, channel="web"):
        import cloud_store
        store = main.get_store()
        brain = main._brain_key("brain")
        sid = store.create_session(brain=brain, channel=channel)
        if project_repos:
            project = store.create_project("Cloud defaults", brain=brain)
            store.set_project_repos(project, project_repos)
            self.assertTrue(store.set_project(sid, project))
        store.set_pinned_model(sid, "anthropic-cli", "opus")
        api = TestClient(main.app, base_url="http://127.0.0.1")
        url = f"/github/session/{sid}/execution"
        data = dict(brain="brain", revision=0, provider="anthropic-cli", model_id="opus", account_ref="main",
                    full_name="org/app", base_ref="sandbox/attachment-guard" if project_repos else "main",
                    target_preference="auto", effective_target="cloud")
        gh = Mock()
        gh.branch_sha.return_value = "a"*40
        gh.repo.return_value = {"id": 1, "full_name": "org/app"}
        remote = "session_partner" if channel != "web" else "session_project" if project_repos else "session_demo"
        cli = Path(root.name) / "fixture"
        cli.write_text("""#!/usr/bin/env python3
import sys
from pathlib import Path
if '--cloud' in sys.argv:
    text = sys.stdin.read()
    sent = Path(__file__ + '.sent')
    if PARTNER and not sent.exists():
        assert text.startswith('fixture') and 'Reviewer' in text
        sent.touch()
    else:
        assert text == 'fixture'
    print('{"ok":true,"session_id":"session_demo","url":"https://claude.ai/code/session_demo"}')
else:
    assert '-p' in sys.argv and '--environment' in sys.argv
    print('{"ok":true,"session_id":"session_demo","pool_id":"ccpool_sandbox","url":"https://claude.ai/code/session_demo"}')
""".replace("session_demo", remote).replace("PARTNER", str(channel != "web")))
        cli.chmod(0o700)
        with patch("github_repos.client",return_value=gh), patch("cloud_policy.supports",return_value=True), \
             patch("cloud_policy.verified",return_value=(str(cli),"--environment","ccpool_sandbox","fixture")), \
             patch("cloud_results.remember_setup",return_value=""), patch("cloud_claude.context"), \
             patch("github_repos.ensure_clone",side_effect=AssertionError) as clone, \
             patch("github_repos.ensure_worktree",side_effect=AssertionError) as tree, \
             patch("github_repos.seed_session",side_effect=AssertionError) as seed, \
             patch("github_repos.revive_worktrees",side_effect=AssertionError) as revive, \
             patch("github_work.after_turn",side_effect=AssertionError) as ship:
            if channel != "web":
                gh.repo.return_value["default_branch"] = "main"
                state = api.get(url, params={"brain": "brain"}).json()
                self.assertTrue(state["partner"])
                self.assertEqual(state["binding"]["full_name"], "org/demo")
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
                if project_repos:
                    ws.send_json(dict(msg, execution=dict(b, full_name=project_repos[0])))
                    self.assertEqual(ws.receive_json()["execution_error"], "stale")
                    with patch("cloud_policy.verified", side_effect=cloud_store.Conflict("login")):
                        ws.send_json(dict(msg, execution=b, message="chào em", execution_text="chào em"))
                        self.assertEqual(ws.receive_json()["execution_error"], "login")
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
                with patch("cloud_policy.verified", return_value=(str(cli),"--environment","ccpool_sandbox","other")):
                    ws.send_json(dict(packet,client_msg_id="changed"))
                    self.assertEqual(ws.receive_json()["execution_error"], "account")
                self.assertEqual(saved["run"]["remote_id"], remote)
                self.assertEqual(len(store.get_messages(sid)),2)
                self.assertFalse(store.set_pinned_model(sid,"gemini","x"))
                self.assertEqual(api.post(f"/sessions/{sid}/reasoning", data={"level": "low"}).json()["pinned_reasoning"], "low")
                self.assertEqual(main._cloud_turn_effort(sid, "anthropic-cli", "opus"), "low")
                self.assertFalse(store.set_project(sid,"other"))
                fork_sid = "another_" + sid
                fork = api.put(f"/github/session/{fork_sid}/execution", json=dict(data, fork_from=sid))
                self.assertEqual(fork.status_code, 200, fork.text)
                self.assertIsNone(fork.json()["binding"]["locked_at"])
                self.assertFalse(store.get_messages(fork_sid))
                self.assertEqual(store.get_session(fork_sid)["channel"], channel)
                if channel != "web":
                    wrong = store.create_session(brain=brain, channel="agent:other")
                    self.assertEqual(api.put(f"/github/session/{wrong}/execution",
                                             json=dict(data, fork_from=sid)).status_code, 409)
                with patch("cloud_policy.supports", return_value=True), patch("cloud_policy.local_principal", return_value="fixture"):
                    local = api.put(f"/github/session/local_{sid}/execution", json=dict(
                        data, fork_from=sid, target_preference="local"))
                    self.assertEqual(local.status_code, 200, local.text)
                    self.assertEqual(local.json()["binding"]["effective_target"], "local")
                    self.assertEqual(store.get_session("local_" + sid)["channel"], channel)
                    self.assertEqual(api.get(url, params={"brain":"brain"}).json()["binding"]["effective_target"], "cloud")
                self.assertEqual(api.put(url,json=dict(data,revision=1)).status_code,409)
                with patch.dict(os.environ,JAVIS_CLOUD_PICKER="0"):
                    ws.send_json(dict(packet,client_msg_id="off"))
                    self.assertEqual(ws.receive_json()["execution_error"],"disabled")
                    self.assertTrue(api.get(url,params={"brain":"brain"}).json()["run"]["url"])
            for spy in (clone,tree,seed,revive,ship):
                spy.assert_not_called()


if __name__ == "__main__":
    unittest.main()
