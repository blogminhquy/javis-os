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

    def test_local_key_and_account_are_bound(self):
        from cloud_store import Conflict
        from cloud_runner import verify
        m = {"accounts": {"openai": [{"id": "a"}, {"id": "b"}]},
             "account_keys": {"a": "fixture-a", "b": "fixture-b"}}
        route = ("openai", "api", "fixture-a", "m")
        with patch("model_routing.resting_until", return_value=0):
            a = policy.account_ref(m, "openai")
        pick = dict(provider="openai", model_id="m", account_ref=a, locked_at=1, revision=1,
                    effective_target="local", target_preference="local", full_name="org/app", base_ref="main",
                    principal=policy.local_principal(m, route))
        with patch("model_routing.resting_until", side_effect=lambda p, acc, now: acc == "a"):
            self.assertNotEqual(a, policy.account_ref(m, "openai"))
            with self.assertRaisesRegex(Conflict, "account"):
                verify(None, pick, pick, route, m, [], {})
        with patch("model_routing.resting_until", return_value=0):
            with self.assertRaisesRegex(Conflict, "account"):
                verify(None, pick, pick, ("openai", "api", "changed", "m"), m, [], {})
        cli = ("anthropic-cli", "cli", "", "m")
        self.assertNotEqual(policy.local_principal({}, cli),
                            policy.local_principal({"claude_auth":"api_key", "anthropic_api_key":"fixture"}, cli))

    def test_cloud_requires_the_selected_login(self):
        from cloud_store import Conflict
        with patch("claude_auth.che_do", return_value="token"), self.assertRaisesRegex(Conflict, "account"):
            policy.profile("anthropic-cli", "main")
        with patch("plan_accounts.home", return_value=None), self.assertRaisesRegex(Conflict, "account"):
            policy.profile("openai-oauth", "extra")

    def test_local_codex_same_slot_relogin(self):
        from cloud_store import Conflict
        from cloud_runner import verify
        m = {"openai_oauth": {"account_id": "first"}}
        route = ("openai-oauth", "oauth", "", "chosen")
        with patch("codex_steer._codex_account", return_value="-"):
            original = policy.local_principal(m, route)
            with self.assertRaisesRegex(Conflict, "account"):
                policy.local_codex_principal(m, "main", launched=True)
        with patch("codex_steer._codex_account", return_value="first"):
            self.assertEqual(original, policy.local_codex_principal(m, "main", launched=True))
        pick = dict(provider=route[0], account_ref="main", model_id=route[3], revision=1, locked_at=1,
                    full_name="org/app", base_ref="main", effective_target="local", target_preference="local",
                    principal=original)
        with patch("codex_steer._codex_account", return_value="second"):
            with self.assertRaisesRegex(Conflict, "account"):
                policy.local_codex_principal(m, "main", launched=True)
            m["openai_oauth"]["account_id"] = "second"
            with self.assertRaisesRegex(Conflict, "account"):
                verify(None, pick, pick, route, m, [], {}, lambda name: name)

    def test_no_fallback(self):
        with patch.dict("os.environ", {"JAVIS_CLOUD_CODEX": "0"}):
            cap = policy.capability("openai-oauth", "m", {}, "org/app", "main")
            self.assertTrue(cap["cloud"])
            self.assertEqual(cap["reason"], "disabled")


    def test_account_changed_in_same_slot_or_ref_moved(self):
        import json
        from cloud_store import Conflict
        scope = dict(provider="openai-oauth", account="main", model="m", repo="org/app", ref="main",
                     version="1", env="dev", sha="1"*40, pinned_sha="1"*40, principal="fixture")
        with patch.dict("os.environ", JAVIS_CLOUD_CODEX="1", JAVIS_CLOUD_VERIFIED=json.dumps([scope])), \
             patch("cloud_policy.probe") as probe:
            args = ("openai-oauth", "main", "m", "org/app", "main")
            probe.return_value = ("codex", "1", "--env", "fixture")
            self.assertEqual(policy.verified(*args, "1"*40)[2], "dev")
            with self.assertRaisesRegex(Conflict, "ref_changed"):
                policy.verified(*args, "2"*40)
            with patch.dict("os.environ", JAVIS_CLOUD_VERIFIED=json.dumps([dict(scope, pinned_sha=None)])):
                with self.assertRaisesRegex(Conflict, "unverified"):
                    policy.verified(*args, "1"*40)
            probe.return_value = ("codex", "1", "--env", "other")
            with self.assertRaisesRegex(Conflict, "account"):
                policy.verified(*args, "1"*40)

if __name__ == "__main__":
    unittest.main()
