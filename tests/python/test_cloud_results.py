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


class MergeTests(unittest.TestCase):
    """Merge happens only when a person presses it, and only on the commit whose checks they saw."""

    def setUp(self):
        self.sha = "a"*40
        self.gh = Mock()
        self.gh.repo.return_value = {"id": 1}
        self.gh.branch_sha.return_value = self.sha
        self.gh.statuses.return_value = []
        self.gh.required_checks.return_value = None
        self.gh.get.side_effect = lambda path, **_: (
            {"commit": {"committer": {"date": self.pushed}}} if "/commits/" in path else {"status": "ahead"})
        self.pushed = "2020-01-01T00:00:00Z"
        self.checks("success")
        self.pr = dict(number=4, node_id="node", state="open", draft=True, merged=False, mergeable=True,
                       created_at="2020-01-01T00:00:00Z", base=dict(ref="main", repo=dict(id=1)),
                       head=dict(ref="feature", sha=self.sha, repo=dict(id=1)))
        self.gh.find_pull.return_value = self.gh.pull.return_value = self.pr
        self.gh.merge_pull.return_value = {"sha": "d"*40}
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for name, value in (("client", self.gh), ("user_id", 7)):
            p = patch("github_repos." + name, return_value=value)
            p.start()
            self.addCleanup(p.stop)
        store = sessions.SessionStore(Path(tmp.name) / "state")
        self.db = Execution(store, store.create_session(), "brain")
        self.pick = dict(repo_id=1, full_name="org/app", base_ref="main", base_sha="0"*40, provider="anthropic-cli",
                         model_id="test", github_id=7, effective_target="cloud", env_ref="direct")
        self.db.select(self.pick, 0)
        self.run_id = self.db.accept(self.pick, 1, "first")["run_id"]
        self.db.record(self.run_id, "thread", {}, remote_id="fixture", status="completed")
        update(self.db, self.run_id, "feature", self.sha)

    def checks(self, conclusion):
        self.gh.check_runs.return_value = conclusion and [
            dict(name="test", status="completed" if conclusion != "running" else "in_progress",
                 conclusion=conclusion if conclusion != "running" else None)] or []

    def merge(self, sha=None):
        import cloud_results
        return cloud_results.merge(self.db, self.run_id, "feature", sha or self.sha)

    def refused(self, code, sha=None):
        with self.assertRaisesRegex(Conflict, "^" + code + "$"):
            self.merge(sha)

    def test_green_draft_is_marked_ready_then_merged_once(self):
        self.assertEqual(self.merge()["ci"], "merged")
        self.gh.mark_ready.assert_called_once_with("org/app", "node")
        self.gh.merge_pull.assert_called_once_with("org/app", 4, self.sha, "squash")
        self.assertEqual(self.db.recent()["ci"], "merged")
        self.pr.update(merged=True, state="closed")
        self.assertEqual(self.merge()["ci"], "merged")  # A second press only reads.
        self.gh.merge_pull.assert_called_once()
        self.db.store._write(lambda c: c.execute("UPDATE cloud_runs SET updated_at=0"))
        poll(self.db.store)
        self.assertEqual(self.db.recent()["ci"], "merged")

    def test_only_the_commit_with_passed_checks(self):
        for state in ("failure", "running", "cancelled"):
            self.checks(state)
            self.refused("mergeCI")
        self.checks("success")
        self.refused("ref_changed", "b"*40)
        self.pr["head"]["sha"] = "c"*40
        self.refused("ref_changed")
        self.pr["head"]["sha"] = self.sha
        self.pr["mergeable"] = False
        self.refused("mergeConflict")
        self.pr.update(mergeable=True, state="closed")
        self.refused("mergeBlocked")
        self.gh.merge_pull.assert_not_called()
        self.gh.mark_ready.assert_not_called()

    def test_a_project_without_checks_waits_for_them_to_appear(self):
        import time
        self.checks("")
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        self.pushed = now
        self.refused("mergeCI")
        self.pushed, self.pr["created_at"] = "2020-01-01T00:00:00Z", now
        self.refused("mergeCI")
        self.gh.merge_pull.assert_not_called()
        self.pr["created_at"] = "2020-01-01T00:00:00Z"
        self.assertEqual(self.merge()["ci"], "merged")

    def test_what_github_refuses(self):
        from github_api import GitHubError
        self.gh.merge_pull.side_effect = [GitHubError(405, "Squash merges are not allowed on this repository."),
                                          {"sha": "d"*40}]
        self.assertEqual(self.merge()["ci"], "merged")
        self.assertEqual([c.args[3] for c in self.gh.merge_pull.call_args_list], ["squash", "merge"])

        self.db.record(self.run_id, "github", {}, ci="green")
        self.gh.merge_pull.side_effect = GitHubError(409, "Head branch was modified")
        self.refused("ref_changed")
        self.gh.merge_pull.side_effect = GitHubError(405, "At least 1 approving review is required")
        self.refused("mergeBlocked")
        self.assertEqual(self.db.recent()["ci"], "green")

        def lost(*_):
            self.pr.update(merged=True, state="closed")
            raise GitHubError(0, "timeout")
        self.gh.merge_pull.side_effect = lost  # The answer was lost, the merge was not.
        self.assertEqual(self.merge()["ci"], "merged")

    def test_new_commits_after_the_merge_get_their_own_pull_request(self):
        self.pr.update(state="closed", merged_at="2026-01-01T00:00:00Z")  # Merged on GitHub itself.
        run = self.db.accept(self.pick, 1, "second")["run_id"]
        self.db.record(run, "thread", {}, remote_id="fixture", status="completed")
        update(self.db, run, "feature", self.sha, moved=True)
        self.assertEqual((self.db.recent()["pr"], self.db.recent()["ci"]), (4, "merged"))
        new = "e"*40
        self.gh.branch_sha.return_value = new
        update(self.db, run, "feature", new, moved=True)
        self.assertEqual((self.db.recent()["pr"], self.db.recent()["head_sha"]), (None, new))
        self.gh.create_pull.return_value = dict(self.pr, number=5, state="open", merged_at=None,
                                                head=dict(self.pr["head"], sha=new))
        self.assertEqual(update(self.db, run, "feature", new, True)["pr"], 5)


if __name__ == "__main__":
    unittest.main()
