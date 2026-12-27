"""Only explicit owner uploads can be sent to the selected provider."""
from _paths import ROOT  # noqa: F401
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cloud_store import Conflict
from cloud_uploads import prepare


class UploadTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("config.STATE_DIR", root))
        self.folder = root / ".staging"
        self.folder.mkdir()

    def test_text_for_linked_claude(self):
        (self.folder / "code.py").write_text("print('chào')", encoding="utf-8")
        text, images = prepare(["code.py"], "anthropic-cli", "review")
        self.assertIn("print('chào')", text)
        self.assertNotIn(str(self.folder), text)
        self.assertEqual(images, [])

    def test_reject_whole_bundle(self):
        (self.folder / "ok.txt").write_bytes(b"ok")
        for data, code in [(b"api_key=test", "sensitive"), (b"\x00", "context"),
                           (b"x" * 32000, "uploadSize"), (b"\xff\xd8\xff", "imageProvider")]:
            with self.subTest(code=code), self.assertRaisesRegex(Conflict, code):
                (self.folder / "bad.txt").write_bytes(data)
                prepare(["ok.txt", "bad.txt"], "anthropic-cli", "test")

    def test_what_a_file_may_hold(self):
        for data in ('password: "correcthorsebattery"', "db_password: correcthorse", 'client_secret: "abcdEFGhijklMNOPqrst"',
                     "Authorization: Basic dXNlcjpwdw==", "a: 1\n  api_key: abcdefghij  \nb: 2"):
            with self.subTest(data=data), self.assertRaisesRegex(Conflict, "sensitive"):
                (self.folder / "bad.txt").write_text(data, encoding="utf-8")
                prepare(["bad.txt"], "anthropic-cli", "test")
        code = ("const token = await getToken(user);\npassword: string;\nheaders: { Authorization: `Bearer ${token}` }\n"
                '"password": "Mật khẩu của bạn",\nDB_PASSWORD=${DB_PASSWORD}\npassword: process.env.DB_PASSWORD\n')
        (self.folder / "code.ts").write_text(code, encoding="utf-8")
        self.assertIn(code.strip(), prepare(["code.ts"], "anthropic-cli", "the token: how is it renewed?")[0])

    def test_scope(self):
        for name in ("../test.py", "accounts/a/file.txt", "unknown.txt"):
            with self.assertRaisesRegex(Conflict, "context"):
                prepare([name], "openai-oauth", "test")


if __name__ == "__main__":
    unittest.main()
