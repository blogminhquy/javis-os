from _paths import ROOT  # noqa: F401 - initialize test paths
import unittest
from unittest.mock import patch
import cloud_policy as policy


class PolicyTests(unittest.TestCase):
    def test_matrix(self):
        with patch("plan_accounts.in_use", return_value=True):
            for provider in ("openai-oauth", "anthropic-cli", "gemini", "grok-cli", "openai",
                             "anthropic", "openrouter", "ollama"):
                cloud = provider in ("openai-oauth", "anthropic-cli")
                self.assertEqual(policy.target(provider, "auto"), "cloud" if cloud else "local")
                self.assertEqual(policy.target(provider, "local"), "local")
        with patch("plan_accounts.in_use", return_value=False):
            self.assertEqual(policy.target("anthropic-cli", "auto"), "local")

    def test_no_fallback(self):
        with patch.dict("os.environ", {"JAVIS_CLOUD_CODEX": "0"}):
            cap = policy.capability("openai-oauth", "m", {}, "org/app", "main")
            self.assertTrue(cap["cloud"])
            self.assertEqual(cap["reason"], "disabled")


    def test_account_changed_in_same_slot_or_ref_moved(self):
        import json
        from cloud_store import Conflict
        scope = dict(provider="openai-oauth", account="main", model="m", repo="org/app", ref="main",
                     version="1", env="dev", sha="1"*40, principal="fixture")
        with patch.dict("os.environ", JAVIS_CLOUD_CODEX="1", JAVIS_CLOUD_VERIFIED=json.dumps([scope])), \
             patch("cloud_policy.probe") as probe:
            args = ("openai-oauth", "main", "m", "org/app", "main")
            probe.return_value = ("codex", "1", "--env", "fixture")
            self.assertEqual(policy.verified(*args, "1"*40)[2], "dev")
            with self.assertRaisesRegex(Conflict, "ref_changed"):
                policy.verified(*args, "2"*40)
            probe.return_value = ("codex", "1", "--env", "other")
            with self.assertRaisesRegex(Conflict, "account"):
                policy.verified(*args, "1"*40)

if __name__ == "__main__":
    unittest.main()
