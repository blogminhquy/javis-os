"""Only explicit owner uploads can be sent to the selected provider."""
from _paths import ROOT  # noqa: F401
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cloud_policy
from cloud_store import Conflict
from cloud_uploads import listed, prepare, typed

CODEX = dict(provider="openai-oauth", env_ref="env_1")
CLAUDE = dict(provider="anthropic-cli", env_ref=cloud_policy.DIRECT)
ADMIN = dict(provider="anthropic-cli", env_ref="env_1:session_1")  # Its messages go through the CLI, which takes text.
JPG = b"\xff\xd8\xff"


class UploadTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("config.STATE_DIR", root))
        self.folder = root / ".staging"
        self.folder.mkdir()

    def test_text_for_linked_claude(self):
        (self.folder / "code.py").write_text("print('chào')", encoding="utf-8")
        text, images = prepare(["code.py"], ADMIN, "review")
        self.assertIn("print('chào')", text)
        self.assertNotIn(str(self.folder), text)
        self.assertEqual(images, [])

    def test_reject_whole_bundle(self):
        (self.folder / "ok.txt").write_bytes(b"ok")
        for data, code in [(b"api_key=test", "sensitive"), (b"\x00", "context"),
                           (b"x" * 32000, "uploadSize"), (JPG, "imageProvider")]:
            with self.subTest(code=code), self.assertRaisesRegex(Conflict, code):
                (self.folder / "bad.txt").write_bytes(data)
                prepare(["ok.txt", "bad.txt"], ADMIN, "test")

    def test_images(self):
        png, webp = b"\x89PNG\r\n\x1a\n", b"RIFF0000WEBP"
        for name, data in (("a.png", png), ("b.jpg", JPG), ("c.webp", webp)):
            (self.folder / name).write_bytes(data)
        for pick in (CODEX, CLAUDE):
            self.assertEqual(prepare(["a.png", "b.jpg", "c.webp"], pick, "look"),
                             ("", [("png", png), ("jpg", JPG), ("webp", webp)]))

    def test_claude_takes_fewer_bytes_of_images(self):
        """Its API refuses a request over 4 MiB, and an image grows by a third on the way."""
        for name, size in (("a.jpg", 1_500_000), ("b.jpg", 1_500_000), ("c.jpg", 3)):
            (self.folder / name).write_bytes(JPG.ljust(size, b"x"))
        (self.folder / "notes.txt").write_bytes(b"ok")
        self.assertEqual(len(prepare(["a.jpg", "b.jpg", "notes.txt"], CLAUDE, "look")[1]), 2)
        with self.assertRaisesRegex(Conflict, "imageSize"):
            prepare(["a.jpg", "b.jpg", "c.jpg"], CLAUDE, "look")
        self.assertEqual(len(prepare(["a.jpg", "b.jpg", "c.jpg"], CODEX, "look")[1]), 3)

    def test_what_a_file_may_hold(self):
        for data in ('password: "correcthorsebattery"', "db_password: correcthorse", 'client_secret: "abcdEFGhijklMNOPqrst"',
                     "Authorization: Basic dXNlcjpwdw==", "a: 1\n  api_key: abcdefghij  \nb: 2"):
            with self.subTest(data=data), self.assertRaisesRegex(Conflict, "sensitive"):
                (self.folder / "bad.txt").write_text(data, encoding="utf-8")
                prepare(["bad.txt"], CLAUDE, "test")
        code = ("const token = await getToken(user);\npassword: string;\nheaders: { Authorization: `Bearer ${token}` }\n"
                '"password": "Mật khẩu của bạn",\nDB_PASSWORD=${DB_PASSWORD}\npassword: process.env.DB_PASSWORD\n')
        (self.folder / "code.ts").write_text(code, encoding="utf-8")
        self.assertIn(code.strip(), prepare(["code.ts"], CLAUDE, "the token: how is it renewed?")[0])

    def test_what_the_chat_keeps(self):
        self.assertEqual(listed([], "look"), "look")
        kept = listed(["a b.png", "c.txt"], "look\n\n[x]\n\n- y")
        self.assertIn(f"\n- {self.folder / 'a b.png'}\n- {self.folder / 'c.txt'}\n", kept)
        self.assertEqual(typed(kept), "look\n\n[x]\n\n- y")
        for plain in ("look", "[File đính kèm] look", ""):
            self.assertEqual(typed(plain), plain)

    def test_scope(self):
        for name in ("../test.py", "accounts/a/file.txt", "unknown.txt"):
            with self.assertRaisesRegex(Conflict, "context"):
                prepare([name], CODEX, "test")


if __name__ == "__main__":
    unittest.main()
