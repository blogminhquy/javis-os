from _paths import ROOT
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


if __name__ == "__main__":
    unittest.main()
