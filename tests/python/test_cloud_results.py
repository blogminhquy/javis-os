"""GitHub response fixtures for Cloud. No working tree or CI mutations."""
from _paths import ROOT  # noqa: F401 - initialize test paths
import unittest
import tempfile
from pathlib import Path
from unittest.mock import Mock, patch
import sessions
from cloud_store import Execution
from cloud_results import update, poll
from cloud_results import inspect
from cloud_store import Conflict


class ResultTests(unittest.TestCase):
    def setUp(self):
        self.b = dict(repo_id=1, full_name="org/app", base_ref="main", base_sha="0"*40)
        self.gh = Mock()
        self.gh.repo.return_value = {"id": 1}
        self.gh.branch_sha.return_value = "a"*40
        self.gh.find_pull.return_value = None
        self.gh.get.return_value = {"status": "ahead"}
        self.gh.check_runs.return_value = []
        self.gh.statuses.return_value = []
        self.gh.required_checks.return_value = None
        self.pr = dict(number=4, base=dict(ref="main", repo=dict(id=1)),
                       head=dict(ref="feature", sha="a"*40, repo=dict(id=1)))

    def test_recipe_does_not_retain_hosted_session_id(self):
        import json
        from cloud_results import environment, remember_setup
        pick = dict(self.b, provider="anthropic-cli", effective_target="cloud", account_ref="main",
                    principal="fixture", env_ref="env_demo:session_private", model_id="opus")
        record = dict(env="env_demo", provider="anthropic-cli", account="main", principal="fixture",
                      repo="org/app", fingerprint=environment(self.gh, pick)["fingerprint"],
                      setup_passed=True, recipe="example")
        with tempfile.TemporaryDirectory() as tmp, patch("github_repos.client", return_value=self.gh), \
             patch.dict("os.environ", JAVIS_CLOUD_VERIFIED=json.dumps([record])):
            store = sessions.SessionStore(Path(tmp) / "state")
            db = Execution(store, store.create_session(), "brain")
            db.select(pick, 0)
            self.assertEqual(remember_setup(db, pick), "example")
            self.assertTrue(store.delete(db.sid))
            cache = store._read("SELECT id FROM cloud_recipes")
            self.assertIn("env_demo", cache[0]["id"])
            self.assertNotIn("session_private", cache[0]["id"])

    def test_draft_and_red(self):
        self.gh.create_pull.return_value = self.pr
        self.assertEqual(inspect(self.gh, self.b, "feature", "a"*40, True)["ci"], "none")
        self.gh.find_pull.return_value = self.pr
        self.gh.check_runs.return_value = [dict(name="test",status="completed",conclusion="failure")]
        self.assertEqual(inspect(self.gh, self.b, "feature", "a"*40, True)["ci"], "red")
        self.gh.create_pull.assert_called_once()
        self.gh.merge_pull.assert_not_called()

    def test_wrong_sha_or_fork(self):
        with self.assertRaises(Conflict):
            inspect(self.gh, self.b, "feature", "b"*40, True)
        self.pr["head"]["repo"]["id"] = 2
        self.gh.find_pull.return_value = self.pr
        with self.assertRaises(Conflict):
            inspect(self.gh, self.b, "feature", "a"*40, True)
        self.gh.create_pull.assert_not_called()


    def test_existing_pull_and_no_ci(self):
        self.gh.find_pull.return_value = self.pr
        result = inspect(self.gh, self.b, "feature", "a"*40, True)
        self.assertEqual(result["pr"], 4)
        self.assertEqual(result["ci"], "none")
        self.gh.create_pull.assert_not_called()
        self.gh.branch_sha.return_value = "c"*40
        with self.assertRaises(Conflict):
            inspect(self.gh, self.b, "feature", "a"*40, True)
        self.gh.create_pull.assert_not_called()

    def test_existing_run_ci_restart_and_duplicate_pr(self):
        with tempfile.TemporaryDirectory() as tmp, patch("github_repos.client", return_value=self.gh), \
                patch("github_repos.user_id", return_value=7):
            store = sessions.SessionStore(Path(tmp) / "state")
            sid = store.create_session()
            db = Execution(store, sid, "brain")
            pick = dict(self.b, provider="openai-oauth", model_id="test", github_id=7, effective_target="cloud")
            db.select(pick, 0)
            run = db.accept(pick, 1, "first")["run_id"]
            db.record(run, "thread", {}, remote_id="fixture", status="completed")
            update(db, run, "feature", "a"*40)
            self.gh.create_pull.return_value = self.pr
            self.assertEqual(update(db, run, "feature", "a"*40, True)["pr"], 4)
            with self.assertRaisesRegex(Conflict, "stale"):
                update(db, run, "feature", "a"*40, True)
            self.gh.create_pull.assert_called_once()
            self.gh.find_pull.return_value = self.pr
            self.gh.check_runs.return_value = [dict(name="build",status="completed",conclusion="failure")]
            store._write(lambda c: c.execute("UPDATE cloud_runs SET updated_at=0"))
            reopened = sessions.SessionStore(store.db_path)
            poll(reopened)
            self.assertEqual(db.recent()["ci"], "red")
            self.assertEqual(db.recent()["status"], "completed")
            self.gh.merge_pull.assert_not_called()
            db.accept(pick, 1, "second")
            self.assertIsNone(db.recent()["head_sha"])
            self.assertIsNone(db.recent()["ci"])


if __name__ == "__main__":
    unittest.main()
