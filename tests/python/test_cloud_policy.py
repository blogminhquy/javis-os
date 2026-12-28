from _paths import ROOT  # noqa: F401 - initialize test paths
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import cloud_policy as policy
from cloud_store import Conflict


class PolicyTests(unittest.TestCase):
    def test_picker_defaults_on_independently_of_cloud_access(self):
        with patch.dict("os.environ", {}, clear=True), patch("cloud_policy.supports", return_value=True):
            self.assertTrue(policy.enabled("picker"))
            for provider, adapter in policy.PROVIDERS.items():
                self.assertFalse(policy.enabled(adapter))
                self.assertEqual(policy.default_preference(provider), "local")
                self.assertEqual(policy.target(provider, "cloud"), "cloud")
                with patch.dict("os.environ", {"JAVIS_CLOUD_" + adapter.upper(): "1"}):
                    self.assertEqual(policy.default_preference(provider), "auto")
            for flag in ("0", "invalid"):
                with patch.dict("os.environ", JAVIS_CLOUD_PICKER=flag):
                    self.assertFalse(policy.enabled("picker"))
            self.assertFalse(policy.enabled("gate_read"))
            self.assertFalse(policy.enabled("claude_login"))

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
            for payload, code in (({"voice": True}, "voice"), ({"action": "plan"}, "command"), ({}, "stale")):
                with self.assertRaisesRegex(Conflict, code):
                    verify(None, pick, pick, route, m, [], payload)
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

    def test_scoped_cloud_environment_ids(self):
        scoped = "11111111-1111-1111-1111-111111111111~asenvcfg_" + "a"*32
        for env in (scoped, "asenvcfg_base", "env_123", "dev-1"):
            self.assertTrue(policy.valid_environment("openai-oauth", env))
        for env in (None, "", "-c", "bad value", "a~b", "x/y", scoped + "!", "a"*161):
            self.assertFalse(policy.valid_environment("openai-oauth", env))
        self.assertFalse(policy.valid_environment("anthropic-cli", scoped))

    def test_claude_default_metadata_uses_native_home_only_for_status(self):
        import os
        from pathlib import Path
        from types import SimpleNamespace

        def run(args, env, **kwargs):
            if args[1] == "auth":
                self.assertNotIn("CLAUDE_CONFIG_DIR", env)
                self.assertEqual(env["HOME"], str(Path.home()))
                self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", env)
                out = '{"loggedIn":true,"authMethod":"claude.ai","email":"owner@example.com","orgId":"org"}'
            else:
                self.assertIn("CLAUDE_CONFIG_DIR", env)
                out = "2.1" if "--version" in args else "--cloud --environment"
            return SimpleNamespace(returncode=0, stdout=out)

        with patch.dict(os.environ, JAVIS_CLAUDE_CLI="fixture", CLAUDE_CODE_OAUTH_TOKEN="fixture"), \
             patch("claude_auth.che_do", return_value="token"), patch("subprocess.run", side_effect=run):
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
            os.environ.pop("JAVIS_CLOUD_CLAUDE_LOGIN", None)
            *_, owner = policy.probe("anthropic-cli", "main", dashboard=True)
            self.assertEqual(owner, policy.principal("anthropic-cli", "org/owner@example.com"))

    def test_explicit_claude_cloud_login_keeps_local_auth_separate(self):
        from cloud_store import Conflict
        with patch.dict("os.environ", JAVIS_CLOUD_CLAUDE_LOGIN="1", CLAUDE_CODE_OAUTH_TOKEN="fixture",
                        ANTHROPIC_API_KEY="fixture"), patch("claude_auth.che_do", return_value="token"):
            env = policy.profile("anthropic-cli", "main")
            self.assertIn("CLAUDE_CONFIG_DIR", env)
            self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", env)
            self.assertNotIn("ANTHROPIC_API_KEY", env)
            with patch("claude_auth.che_do", return_value="api_key"), self.assertRaisesRegex(Conflict, "account"):
                policy.profile("anthropic-cli", "main")
        self.assertFalse(policy.valid_environment("anthropic-cli", "cli-selected"))
        self.assertTrue(policy.valid_environment("anthropic-cli", "ccpool_example"))
        self.assertTrue(policy.valid_environment("anthropic-cli", "env_hosted"))

    def test_hosted_environment_must_match_saved_selection(self):
        import tempfile
        from pathlib import Path
        from cloud_store import Conflict
        with tempfile.TemporaryDirectory() as folder, patch("cloud_policy.profile", return_value={"CLAUDE_CONFIG_DIR":folder}):
            file = Path(folder) / "settings.json"
            args = ("anthropic-cli", "main", "env_hosted")
            with self.assertRaisesRegex(Conflict, "unverified"):
                policy.check_environment(*args)
            file.write_text('{"remote":{"defaultEnvironmentId":"env_hosted"}}')
            policy.check_environment(*args)
            for changed in ('{"remote":{"defaultEnvironmentId":"env_other"}}', 'null', 'invalid'):
                file.write_text(changed)
                with self.assertRaisesRegex(Conflict, "unverified"):
                    policy.check_environment(*args)

    def test_hosted_session_scope_is_private_and_required(self):
        import json
        scope = dict(provider="anthropic-cli", account="main", model="opus", repo="org/app", ref="main",
                     version="1", env="env_test", sha="1"*40, principal="fixture")
        args = ("anthropic-cli", "opus", {}, "org/app", "main")
        with patch("cloud_policy.supports", return_value=True), patch("cloud_policy.check_environment"), \
             patch("cloud_policy.probe", return_value=("claude","1","--environment","fixture")), \
             patch.dict("os.environ", JAVIS_CLOUD_CLAUDE="1", JAVIS_CLOUD_VERIFIED=json.dumps([scope])):
            self.assertEqual(policy.capability(*args)["reason"], "unverified")
            scope["session_id"] = "session_one"
            with patch.dict("os.environ", JAVIS_CLOUD_VERIFIED=json.dumps([scope])):
                cap = policy.capability(*args)
                self.assertEqual(cap["env_ref"], "env_test")
                self.assertNotIn("session_one", str(cap))

    def test_claimed_hosted_sessions_do_not_shadow_new_or_bound_sessions(self):
        import json
        import tempfile
        from pathlib import Path
        import sessions
        import cloud_store as cs
        first = dict(provider="anthropic-cli", account="main", model="opus", repo="org/app", ref="main",
                     version="1", env="env_test", sha="1"*40, principal="fixture", session_id="session_one")
        second = dict(first, session_id="session_two")
        args = ("anthropic-cli", "main", "opus", "org/app", "main", "1"*40)
        with tempfile.TemporaryDirectory() as tmp, patch("cloud_policy.supports", return_value=True), \
             patch("cloud_policy.check_environment"), \
             patch("cloud_policy.probe", return_value=("claude", "1", "--environment", "fixture")), \
             patch.dict("os.environ", JAVIS_CLOUD_CLAUDE="1", JAVIS_CLOUD_VERIFIED=json.dumps([first, second])):
            store = sessions.SessionStore(Path(tmp)/"db")
            db = cs.Execution(store, store.create_session(), "brain")
            env = policy.verified(*args, store=store)[2]
            self.assertEqual(env, "env_test:session_one")
            pick = dict(provider="anthropic-cli", account_ref="main", model_id="opus", env_ref=env,
                        principal="fixture", effective_target="cloud", full_name="org/app",
                        base_ref="main", base_sha="1"*40)
            db.select(pick, 0)
            run = db.accept(pick, 1, "one")
            db.record(run["run_id"], "status", {}, status="queued", remote_id="session_one")
            self.assertEqual(policy.verified(*args, store=store)[2], "env_test:session_two")
            with patch.dict("os.environ", JAVIS_CLOUD_VERIFIED=json.dumps([second, first])):
                self.assertEqual(policy.verified(*args, bound=env)[2], env)
            with patch.dict("os.environ", JAVIS_CLOUD_VERIFIED=json.dumps([second])):
                with self.assertRaisesRegex(cs.Conflict, "unverified"):
                    policy.verified(*args, bound=env)
            self.assertTrue(store.delete(db.sid))
            self.assertEqual(policy.verified(*args, store=store)[2], "env_test:session_two")
            with patch.dict("os.environ", JAVIS_CLOUD_VERIFIED=json.dumps([first])):
                with self.assertRaisesRegex(cs.Conflict, "unverified"):
                    policy.verified(*args, store=store)

    def test_no_fallback(self):
        with patch.dict("os.environ", {"JAVIS_CLOUD_CODEX": "0"}):
            cap = policy.capability("openai-oauth", "m", {}, "org/app", "main")
            self.assertTrue(cap["cloud"])
            self.assertEqual((cap["mode"], cap["reason"]), ("", "managed"))
            with self.assertRaises(Conflict):
                policy.verified("openai-oauth", "main", "m", "org/app", "main", bound=policy.DIRECT)

    def test_what_cloud_means_without_flags(self):
        """Codex and Claude answer in this chat. Neither needs a flag, and only the CLI and its login are looked at."""
        with patch.dict("os.environ"), patch("cloud_policy.supports", side_effect=lambda p: p in policy.PROVIDERS):
            for name in ("PICKER", "CODEX", "CLAUDE", "VERIFIED"):
                os.environ.pop("JAVIS_CLOUD_" + name, None)
            self.assertEqual([policy.mode(p) for p in ("openai-oauth", "anthropic-cli", "gemini")],
                             ["chat", "chat", ""])
            with patch("cloud_policy.dashboard_check", return_value=("codex", "1", "--env", "me")) as check:
                self.assertEqual(policy.verified("openai-oauth", "main", "", "org/app", "dev"),
                                 ("codex", "--env", policy.DIRECT, "me"))
                self.assertEqual(policy.capability("openai-oauth", "m", {}, "org/app", "dev")["reason"], "")
                check.side_effect = Conflict("login")
                self.assertEqual(policy.capability("openai-oauth", "m", {}, "org/app", "dev")["reason"], "login")
                self.assertEqual(policy.capability("anthropic-cli", "opus", {}, "org/app", "dev")["reason"], "login")
                check.side_effect, check.return_value = None, ("claude", "1", "--environment", "me")
                self.assertEqual(policy.capability("anthropic-cli", "opus", {}, "org/app", "dev")["reason"], "")
                self.assertEqual(policy.verified("anthropic-cli", "main", "opus", "org/app", "dev"),
                                 ("claude", "--environment", policy.DIRECT, "me"))

    def test_cli_help_is_read_once_until_the_cli_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            log, exe = Path(tmp) / "log", Path(tmp) / "codex"
            script = ("#!/bin/sh\necho \"$*\" >> " + str(log) + "\ncase \"$*\" in\n--version) echo codex-cli 1;;\n"
                      "login*) echo Logged in using ChatGPT;;\n*) echo --cloud --json --env;;\nesac\n")
            exe.write_text(script)
            exe.chmod(0o700)
            with patch.dict("os.environ", JAVIS_CODEX_BIN=str(exe)), \
                 patch("cloud_policy.profile", return_value={"PATH": os.environ["PATH"], "CODEX_HOME": tmp}), \
                 patch("codex_steer._codex_account", return_value="me"):
                self.assertIsNone(policy.codex_takes_effort(), "nobody asked this CLI yet")
                for _ in range(2):
                    self.assertEqual(policy.probe("openai-oauth", "main")[2], "--env")
                self.assertIs(policy.codex_takes_effort(), False)
                self.assertEqual(log.read_text().count("exec --help"), 1)
                self.assertEqual(log.read_text().count("login status"), 2)
                exe.write_text(script + "# newer\n")
                policy.probe("openai-oauth", "main")
                self.assertEqual(log.read_text().count("exec --help"), 2)
                exe.write_text(script.replace("--env;", "--env --effort;"))
                policy.probe("openai-oauth", "main")
                self.assertIs(policy.codex_takes_effort(), True)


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
