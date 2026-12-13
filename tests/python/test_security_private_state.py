"""Private account files and audit history, using only disposable state."""
from _paths import SERVER  # noqa: F401
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-private-state-")

import config as cfg  # noqa: E402
from private_files import staged_bytes  # noqa: E402
import secret_guard  # noqa: E402
import secrets_store  # noqa: E402
import security_log  # noqa: E402


class PrivateStateTests(unittest.TestCase):
    def test_account_files(self):
        old_mask = os.umask(0o022)
        self.addCleanup(os.umask, old_mask)
        import memory_control
        memory_control.write_profile("Private profile")
        self.assertEqual(memory_control.read_profile(), "Private profile")
        cfg.write_settings(cfg.read_settings())
        cfg.update_settings({"workspace_name": "Private"})
        cfg.new_session(ip="192.0.2.1", ua="Test")
        cfg.create_api_token("Test")
        self.assertTrue(secrets_store.encryption_available())
        security_log.note_login_network("192.0.2.1")
        security_log.record("login_ok")
        cfg.note_token_failure("192.0.2.1")
        for path in (memory_control._profile_path(), cfg.SETTINGS_PATH, cfg._bak_path(), cfg._stamp_path(), cfg._SESS_PATH,
                     cfg._SESS_META_PATH, cfg._TOKENS_PATH, secrets_store._KEY_PATH, cfg._AUTH_AUDIT,
                     security_log._log_path(), security_log._networks_path()):
            with self.subTest(name=path.name):
                self.assertTrue(path.is_file())
                if os.name == "posix":
                    self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_recovery_files(self):
        old_mask = os.umask(0o022)
        self.addCleanup(os.umask, old_mask)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            with staged_bytes(path, b"{}") as tmp:
                if os.name == "posix":
                    self.assertEqual(stat.S_IMODE(tmp.stat().st_mode), 0o600)
            self.assertFalse(tmp.exists())
            with patch.object(cfg, "SETTINGS_PATH", path), patch.object(cfg, "_READ_TRIES", 1):
                path.write_bytes(b"{")
                cfg._doc_file_settings()
                recovery, = path.parent.glob("settings.json.bad-*")
                self.assertEqual(recovery.read_bytes(), b"{")
                if os.name == "posix":
                    self.assertEqual(stat.S_IMODE(recovery.stat().st_mode), 0o600)

    def test_audit_prefix(self):
        for value in ("short-sample", "a-different-service-token", "jvs_short", "jvc_short", "jvs_" + "!" * 43):
            cfg.note_token_failure("192.0.2.2", value)
            row = json.loads(cfg._AUTH_AUDIT.read_text(encoding="utf-8").splitlines()[-1])
            self.assertEqual(row["prefix"], "")
        for start in ("jvs_", "jvc_"):
            value = start + "a" * 43
            cfg.note_token_failure("192.0.2.3", value)
            row = json.loads(cfg._AUTH_AUDIT.read_text(encoding="utf-8").splitlines()[-1])
            self.assertEqual(row["prefix"], value[:12])

    def test_history_survives_damaged_record_and_unicode(self):
        path = security_log._log_path()
        path.write_bytes(b'{"event":"login_ok"}\n\xff\n')
        security_log.record("logout", ua="Test\u2028Device")
        self.assertEqual([r["event"] for r in security_log.recent(2)], ["logout", "login_ok"])

    def test_rotated_log(self):
        path = security_log._log_path()
        path.write_bytes(b'{"event":"login_ok"}\n')
        if os.name == "posix":
            path.chmod(0o644)
        with patch.object(security_log, "MAX_BYTES", 1):
            security_log.record("logout")
        self.assertEqual([r["event"] for r in security_log.recent(2)], ["logout", "login_ok"])
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(path.with_name(security_log.OLD_NAME).stat().st_mode), 0o600)

    def test_staged_settings_guard(self):
        for name in (".settings.json.a.tmp", ".settings.json.bak.b.tmp"):
            self.assertEqual(secret_guard.check_text(str(cfg.STATE_DIR / name)), "settings.json")
        self.assertEqual(secret_guard.check_text(".vscode/settings.json"), "")


if __name__ == "__main__":
    unittest.main()
