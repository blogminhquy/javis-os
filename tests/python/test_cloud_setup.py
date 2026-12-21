"""Real HTTP routes, SQLite and worker dispatch with isolated provider transports."""
from _paths import ROOT  # noqa: F401
import asyncio
import json
import os
from pathlib import Path
import re
import tempfile
import unittest
import uuid
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from _fake_github import FakeGitHub, GOOD_TOKEN

root = tempfile.TemporaryDirectory()
fake = FakeGitHub()
os.environ.update(JAVIS_STATE_DIR=root.name, JAVIS_GITHUB_API=fake.url)
import main
import cloud_process
import cloud_policy
import cloud_store as cs
import github_repos

repo = "sample/demo"
fake.add_repo(repo)
fake.repos[repo]["id"] = 5
github_repos.connect(GOOD_TOKEN)
sha = github_repos.client().branch_sha(repo, "main")


class Setup(unittest.TestCase):
    def setUp(self):
        self.api = TestClient(main.app, base_url="http://127.0.0.1")
        self.store = main.get_store()
        self.data = dict(provider="openai-oauth", model="example", account="main", repo=repo,
                         branch="main", ticket=os.urandom(16).hex())
        self.calls = []
        self.reply = ""
        self.head = sha
        self.uid = os.urandom(8).hex()
        for ctx in (
            patch.dict(os.environ),
            patch("cloud_policy.supports", side_effect=lambda p: p in cloud_policy.PROVIDERS),
            patch("cloud_policy.local_codex_principal", return_value="principal"),
            patch("cloud_policy.probe", return_value=("fixture", "1.0", "--env", "principal")),
            patch("cloud_process.process", self.transport),
            patch("cloud_policy.profile", return_value={"PATH":os.environ["PATH"]}),
            patch("github_repos.ensure_clone", side_effect=AssertionError),
        ):
            ctx.start()
            self.addCleanup(ctx.stop)
        for key in list(os.environ):
            if key.startswith("JAVIS_CLOUD_"):
                del os.environ[key]

    async def transport(self, argv, env, cwd, text, consume=None):
        self.calls.append((argv, text))
        if "JAVIS_" in text:
            nonce = re.search("JAVIS_[a-f0-9]+", text)[0]
            self.reply = f"{nonce} {repo} {self.head}"
            self.assertNotIn(sha, text)
            self.assertNotIn("user draft", text)
        if "exec" not in argv:
            remote = argv[argv.index("--cloud")+1]
            return 0, json.dumps(dict(ok=True, session_id=remote, url="https://claude.ai/code/"+remote)), ""
        if "resume" in argv:
            self.assertIn(self.thread, argv)
            self.assertNotIn("--model", argv)
            self.assertNotIn("--env", argv)
        else:
            self.assertEqual(argv[argv.index("--model")+1], self.data["model"])
            self.assertNotIn("--env", argv)
            self.assertIn("https://github.com/sample/demo.git", (Path(cwd)/".git/config").read_text())
            self.assertEqual(os.listdir(cwd), [".git"])
        self.thread = str(uuid.UUID(self.uid * 2))
        for event in (dict(type="thread.started", thread_id=self.thread),
                      dict(type="item.completed", item=dict(type="agent_message", text=self.reply)),
                      dict(type="turn.completed")):
            await consume((json.dumps(event)+"\n").encode())
        return 0, "", ""

    def setup_call(self, action, **more):
        r = self.api.post("/github/execution/setup", json=dict(self.data, action=action, **more))
        self.assertIn(r.status_code, (200, 409))
        return r.json()

    def prepare(self):
        check = self.setup_call("check")
        self.assertEqual(check["state"], "available")
        self.assertNotIn("principal", str(check))
        self.assertFalse(self.calls)
        self.data.update(revision=check["revision"], allow=True)

    def send(self):
        p = self.data["provider"]
        cap = self.api.get("/github/execution", params=dict(provider=p, model="example", repo=repo,
                         branch="main", setup=self.data["ticket"])).json()
        self.assertEqual((cap["reason"], cap["env_ref"], cap["follow_up"]), ("", "", True))
        brain = main._brain_key("brain")
        sid = self.store.create_session(brain=brain)
        self.store.set_pinned_model(sid,p,"example")
        pick = dict(brain="brain", revision=0, provider=p, model_id="example", account_ref="main",
                    full_name=repo, base_ref="main", target_preference="cloud", effective_target="cloud",
                    setup_id=self.data["ticket"])
        route = f"/github/session/{sid}/execution"
        response = self.api.put(route, json=pick)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertNotIn("session_private", response.text)
        db = cs.Execution(self.store, sid, brain)
        b = db.get()
        for i in range(2):
            run = db.accept(b, 1, str(i))
            asyncio.run(cloud_process.execute(db, b, run, "user draft", AsyncMock()))
            self.assertEqual(db.recent()["status"], "completed" if p=="openai-oauth" else "queued")
        self.assertEqual([msg for _, msg in self.calls[1:]], ["user draft"]*2)
        self.assertEqual(self.setup_call("check")["code"], "locked")
        self.assertTrue(self.store.delete(sid))
        self.assertFalse(self.store._read("SELECT id FROM cloud_setup WHERE id=?", (self.data["ticket"],)))

    def test_codex(self):
        self.prepare()
        self.assertEqual(self.setup_call("start", allow=False)["code"], "stale")
        self.assertEqual(self.setup_call("start", revision="wrong")["code"], "stale")
        self.assertEqual(self.setup_call("start")["state"], "ready")
        self.assertEqual(self.setup_call("start")["state"], "ready")
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.setup_call("check", model="changed")["code"], "stale")
        self.send()

    def test_claude(self):
        self.data.update(provider="anthropic-cli")
        self.prepare()
        for url in ["https://example.org/code/session_bad", "https://claude.ai/code/session_bad?secret=1"]:
            self.assertEqual(self.setup_call("start", link=url)["code"], "badLink")
        url = "https://claude.ai/code/session_private"+self.uid
        self.assertEqual(self.setup_call("start", link=url)["state"], "waiting")
        self.assertNotIn(self.reply, str(self.setup_call("check")))
        self.assertEqual(self.setup_call("confirm", reply=sha)["code"], "wrongReply")
        self.assertEqual(self.setup_call("confirm", reply=self.reply)["state"], "ready")
        self.send()
        self.assertEqual(self.setup_call("start", link=url, ticket="e"*32)["code"], "sessionUsed")

    def test_wrong_checkout_and_admin_opt_out(self):
        self.prepare()
        with patch.dict(os.environ, JAVIS_CLOUD_CODEX="0"):
            self.assertEqual(self.setup_call("start")["code"], "managed")
        self.head = "0"*40
        self.assertEqual(self.setup_call("start")["code"], "wrongCheckout")
        self.assertEqual(self.setup_call("start")["state"], "unknown")
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.setup_call("forget")["state"], "off")

    def test_disabled_main_and_expired_ticket(self):
        self.prepare()
        with patch("plan_accounts.has_extra", return_value=False), patch("plan_accounts.pick", return_value=None):
            self.assertEqual(self.setup_call("start")["code"], "unavailable")
        self.assertFalse(self.calls)
        self.assertEqual(self.setup_call("start")["state"], "ready")
        self.store._write(lambda c: c.execute("UPDATE cloud_setup SET created=0 WHERE id=?", (self.data["ticket"],)))
        self.assertEqual(self.setup_call("check")["code"], "setupExpired")

    def test_forgery(self):
        self.assertEqual(self.setup_call("check", provider="openai")["code"], "disabled")
        self.assertEqual(self.setup_call("check", model="-x")["code"], "chooseModel")
        self.assertEqual(self.setup_call("check", account="wrong")["code"], "account")
        self.assertEqual(self.setup_call("check", branch="../x")["code"], "repo")
        self.assertEqual(self.setup_call("check", ticket="")["code"], "setupExpired")
        self.assertFalse(self.calls)


if __name__ == "__main__":
    try:
        unittest.main()
    finally:
        fake.close()
