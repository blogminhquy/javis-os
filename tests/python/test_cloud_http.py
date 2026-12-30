"""Exercise real routes, WS admission and a real isolated Git worktree with fixture GitHub."""
import asyncio
import os
import tempfile
from pathlib import Path
from unittest.mock import patch, AsyncMock

from _paths import ROOT  # noqa: F401 - initialize test paths
from _fake_github import FakeGitHub, GOOD_TOKEN
from fastapi.testclient import TestClient

with tempfile.TemporaryDirectory() as root:
    fake = FakeGitHub()
    for flag in ("PICKER", "CODEX", "CLAUDE"):
        os.environ.pop("JAVIS_CLOUD_" + flag, None)
    os.environ.update(JAVIS_STATE_DIR=root, JAVIS_GITHUB_API=fake.url)
    import main
    import github_repos
    import cloud_runner
    import cloud_store
    import config

    fake.add_repo("org/app")
    fake.repos["org/app"]["id"] = 33
    fake.add_branch("org/app", "develop")
    github_repos.connect(GOOD_TOKEN)
    store = main.get_store()
    brain = str(Path(root) / "brain")
    Path(brain).mkdir(exist_ok=True)
    sid = store.create_session(brain=brain)
    api = TestClient(main.app, base_url="http://127.0.0.1")
    # The sidebar uses one request for both kinds of chat. A provider's branch alone is not proof of a push.
    partner = store.create_session(brain=brain, channel="agent:dev")
    remote = cloud_store.Execution(store, partner, brain)
    target = dict(full_name="org/app", base_ref="develop", provider="openai-oauth", model_id="fixture",
                  account_ref="main", env_ref="direct", effective_target="cloud", target_preference="cloud")
    remote.select(target, 0)
    rid = remote.accept(target, 1, "start")["run_id"]

    def icons():
        return api.get("/github/icons", params={"sids": f"{sid},{partner}"}).json()["icons"]

    remote.record(rid, "github", {}, branch="work/ui")
    assert icons() == {}
    remote.record(rid, "github", {}, head_sha="a"*40, ci="running")
    assert icons()[partner]["github_path"] == "org/app/compare/develop...work%2Fui"
    remote.record(rid, "github", {}, pr=42, ci="merged")
    with patch("github_store.Store.sessions", return_value={sid: [dict(exec="idle", integ="merged", head_sha="b"*40)]}):
        statuses = icons()
        assert statuses[sid]["state"] == "merged"
        assert statuses[partner] == dict(github_path="org/app/pull/42", branch="work/ui", pr=42, ci="merged")
    remote.record(rid, "status", {}, status="completed", remote_id="test")
    next_id = remote.accept(target, 1, "follow")["run_id"]
    remote.record(next_id, "github", {}, branch="new", head_sha=None, pr=None, ci=None)
    assert icons() == {}
    info = api.get("/github/execution").json()
    assert info["picker"] and "openai-oauth" in info["providers"] and not info["cloud_defaults"], info
    with patch.dict(os.environ, JAVIS_CLOUD_CODEX="1"):
        assert api.get("/github/execution").json()["cloud_defaults"] == ["openai-oauth"]
    # Both send from the chat. Claude needs nothing per project, only the login on this machine.
    assert info["modes"] == {"openai-oauth": "chat", "anthropic-cli": "chat"}, info
    claude = dict(provider="anthropic-cli", model="opus", repo="org/app", branch="develop")
    with patch("cloud_policy.dashboard_check", return_value=("claude", "", "--environment", "me")):
        ready = api.get("/github/execution", params=claude).json()
        assert (ready["mode"], ready["env_ref"], ready["reason"]) == ("chat", "direct", ""), ready
    with patch("cloud_policy.dashboard_check", side_effect=cloud_store.Conflict("login")):
        assert api.get("/github/execution", params=claude).json()["reason"] == "login"
    with patch.dict(os.environ, JAVIS_CLOUD_CLAUDE="0"):
        off = api.get("/github/execution", params=claude).json()
        assert off["modes"]["anthropic-cli"] == "" and off["reason"] == "managed", off
    assert api.post("/github/execution/setup", json={}).status_code in (404, 405)
    # Projects that were linked by hand still report. They get an answer, or they would hold back the end of the turn.
    report = "/hooks/claude/event"
    assert (api.post(report, json=dict(event="Stop", text="hi")).json(), api.post(report, content=b"[1]").json()) == ({}, {})
    box = api.post(report, json=dict(event="PreToolUse", tool="AskUserQuestion")).json()
    assert box["hookSpecificOutput"]["permissionDecision"] == "deny", box
    assert api.post(report, json=dict(event="PreToolUse", tool="Bash")).json() == {}
    assert api.post(report, content=b"{" + b" " * 300000).status_code == 413
    with patch.dict(os.environ, JAVIS_CLOUD_PICKER="0"):
        assert not api.get("/github/execution").json()["picker"]
    # Progress belongs to the prompt, even when a stopped turn has no answer.
    for channel in ("web", "agent:dev"):
        chat = store.create_session(brain=brain, channel=channel)
        db = cloud_store.Execution(store, chat, brain)
        target = dict(full_name="org/app", base_ref="develop", provider="openai-oauth", model_id="fixture",
                      account_ref="main", env_ref="direct", effective_target="cloud", target_preference="cloud")
        db.select(target, 0)
        rid = db.accept(target, 1, "first", prompt="check")["run_id"]
        db.record(rid, "progress", {"content": "Checking files."})
        endpoint = f"/sessions/{chat}"
        def history():
            return api.get(endpoint, params={"limit": 10, "tools": 0}).json()["messages"]
        assert "cloud_progress" not in history()[0]  # An active turn already has its live steps.
        for n in range(260):
            db.record(rid, "tool_call", {"detail": "private log"})
        db.record(rid, "progress", {"content": "Testing."})
        db.record(rid, "status", {}, status="completed", remote_id="thread")
        store.append_message(chat, "assistant", "done")
        next_run = db.accept(target, 1, "second", prompt="continue")["run_id"]
        db.record(next_run, "progress", {"content": "Reviewing."})
        db.record(next_run, "status", {}, status="canceled")
        page = history()
        assert [m.get("cloud_progress") for m in page] == [["Checking files.", "Testing."], None, ["Reviewing."]], page
        older = api.get(endpoint + "/messages", params=dict(limit=1, tools=0, before_id=page[1]["id"],
                                                           before_ts=page[1]["ts"])).json()
        assert older["messages"] == page[:1]
        assert all("cloud_progress" not in m for m in store.get_messages(chat))
        assert "private log" not in str(page)
    project = store.create_project("Inherited", brain=brain)
    store.set_project_repos(project, ["org/app"])
    inherited = store.create_session(brain=brain)
    store.set_project(inherited, project)
    store.set_pinned_model(inherited, "openai-oauth", "fixture")
    inherited_url = f"/github/session/{inherited}/execution"
    def inherited_binding():
        return api.get(inherited_url, params={"brain": brain}).json()["binding"]
    assert inherited_binding()["target_preference"] == "local"
    with patch.dict(os.environ, JAVIS_CLOUD_CODEX="1"):
        assert inherited_binding()["target_preference"] == "auto"
    url = f"/github/session/{sid}/execution"
    m = config.read_settings().get("model", {})
    route = main._chat_provider_for_session(m, store.get_session(sid))
    data = dict(brain=brain, revision=0, provider=route[0], model_id=route[3] or "", account_ref="main",
                full_name="org/app", base_ref="develop", target_preference="local", effective_target="local")
    with patch.object(github_repos, "ensure_clone", side_effect=AssertionError):
        r = api.put(url, json=data)
        assert r.status_code == 200, r.text
        selected = r.json()["binding"]
        assert api.put(url, json=data).status_code == 409
        assert api.get(url, params={"brain": "wrong"}).status_code == 409
        assert api.post(f"/github/session/{sid}/repos", data={"add": "org/app"}).status_code == 409
    payload = dict(session_id=sid, message="fixture", execution=selected, client_msg_id="a")
    reply = AsyncMock()
    with patch("github_repos.add", side_effect=OSError):
        assert asyncio.run(cloud_runner.intercept(store, payload, brain, route, m, [], brain, AsyncMock(), reply, False))
        assert reply.call_args.args[0]["execution_error"] == "worktree"
        selected = api.get(url, params={"brain": brain}).json()["binding"]
        assert not selected["locked_at"] and selected["revision"] == 2
        payload.update(execution=selected, client_msg_id="retry")
    handled = asyncio.run(cloud_runner.intercept(store, payload, brain, route, m, [], brain, AsyncMock(), reply, False))
    assert not handled, reply.call_args
    assert github_repos.session_repos(sid, brain)[0]["base_branch"] == "develop"
    import cloud_store as cs
    from unittest import TestCase
    case = TestCase()
    pick = cs.binding(store, sid)
    attached = github_repos.session_repos(sid, brain)[0]
    row = dict(id=sid, _verified_worktree=cloud_runner.checked_local_cwd(sid, brain, pick))
    with patch("coding_store.cwd_cua_phien", return_value=attached["clone"]):
        assert main._cwd_luot_chat(row, brain) == attached["worktree"]
        with case.assertRaises(cs.Conflict):
            main._cwd_luot_chat(dict(row, _verified_worktree=root + "/gone"), brain)
    with patch("coding_store.cwd_cua_phien", return_value=attached["clone"]), case.assertRaises(cs.Conflict):
        cloud_runner.checked_local_cwd(sid, brain, pick)
    with patch("github_repos.session_repos", return_value=[dict(attached, worktree=root + "/gone")]), \
         case.assertRaises(cs.Conflict):
        cloud_runner.checked_local_cwd(sid, brain, pick)
    with case.assertRaisesRegex(cs.Conflict, "ref_changed"):
        cloud_runner.checked_local_cwd(sid, brain, dict(pick, base_sha="0"*40), first=True)
    cloud_runner.finish_local(store, sid, "completed")
    db = cs.Execution(store, sid, brain)

    def admit_during_scan(store, sid):
        db.accept(pick, pick["revision"], "next")
        return []

    with patch("main._chat_files_before_delete", side_effect=admit_during_scan):
        response = api.post(f"/sessions/{sid}/delete")
        assert response.status_code == 409 and response.json()["error"] == "running", response.text
        assert store.get_session(sid)
    cloud_runner.finish_local(store, sid, "completed")
    assert not store.set_pinned_reasoning(sid, "high"), "a Local chat keeps the effort it began with"
    for path in ("model", "project", "reasoning"):
        r = api.post(f"/sessions/{sid}/{path}", data={})
        assert r.status_code == 409, (path, r.text)
    assert api.post(f"/github/session/{sid}/detach", data={"full_name": "org/app"}).status_code == 409
    assert api.post(f"/coding/session/{sid}/pin", data={}).status_code == 409
    assert api.put(url, json=dict(data, revision=1)).status_code == 409
    codex = dict(pick, provider="openai-oauth", model_id="chosen", account_ref="main")
    catalog = {"model": {"catalog": {"openai-oauth": ["chosen", "other"]}}}
    with patch("config.read_settings", return_value=catalog):
        import cloud_policy
        cloud_policy.check_codex_model(codex, main._codex_safe_model("chosen"))
        catalog["model"]["catalog"]["openai-oauth"].remove("chosen")
        with case.assertRaisesRegex(cs.Conflict, "model"):
            cloud_runner.verify(db, codex, codex, ("openai-oauth", "oauth", "", "chosen"),
                                {}, [], payload, main._codex_safe_model)
        with case.assertRaisesRegex(cs.Conflict, "model"):
            cloud_policy.check_codex_model(codex, main._codex_safe_model("chosen"))
    for defaults in ([], ["default-codex"]):
        fresh = store.create_session(brain=brain)
        store.set_pinned_model(fresh, "openai-oauth", "")
        cfg = dict(config.read_settings(), model={"catalog": {"openai-oauth": defaults}})
        with patch("config.read_settings", return_value=cfg), \
             patch("cloud_policy.local_codex_principal", return_value="test"), \
             patch("cloud_results.remember_setup", side_effect=AssertionError):
            default_data = dict(data, provider="openai-oauth", model_id="")
            result = api.put(f"/github/session/{fresh}/execution", json=default_data)
            assert result.status_code == 200, result.text
            default_pick = cs.binding(store, fresh)
            assert default_pick["model_id"] == ""
            assert "env_ref" not in result.json()["binding"]
            cloud_policy.check_codex_model(default_pick, main._codex_safe_model(""))
            with case.assertRaisesRegex(cs.Conflict, "model"):
                cloud_policy.check_codex_model(default_pick, "changed")
    # Only a chat in the Cloud takes a message this way. The one of this machine has the socket.
    for body, code in ((dict(message="more", client_id="m"), "stale"), (dict(message="more"), "request"),
                       (dict(message="more", client_id="m", uploads="a.png"), "request")):
        refused = api.post(url + "/more", json=dict(body, brain=brain))
        assert refused.status_code == 409 and refused.json()["code"] == code, (body, refused.text)
    assert "more" not in [m["content"] for m in store.get_messages(sid)]
    # Merge is a press of its own: never part of a plain read, and off with the rest of Cloud.
    commit = dict(brain=brain, run_id="r", branch="claude/x", sha="a"*40)
    with patch("cloud_results.update", return_value={"ci": "green"}) as read, \
         patch("cloud_results.merge", return_value={"ci": "merged"}) as merge:
        assert api.post(url + "/result", json=dict(commit, merge="yes")).json() == {"ok": True, "ci": "green"}
        assert not merge.called and read.called
        assert api.post(url + "/result", json=dict(commit, merge=True)).json() == {"ok": True, "ci": "merged"}
        assert merge.call_args.args[1:] == ("r", "claude/x", "a"*40)
        with patch.dict(os.environ, JAVIS_CLOUD_PICKER="0"):
            assert api.post(url + "/result", json=dict(commit, merge=True)).json()["code"] == "disabled"
        assert merge.call_count == 1
    fake.close()
    print("HTTP, scope, stale tab, Local worktree and locked controls OK")
