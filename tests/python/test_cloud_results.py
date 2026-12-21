"""GitHub response fixtures for Cloud. No working tree or CI mutations."""
from _paths import ROOT  # noqa: F401 - initialize test paths
import unittest
from unittest.mock import Mock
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

if __name__ == "__main__":
    unittest.main()
