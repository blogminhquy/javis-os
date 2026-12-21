"""Claude minimal context against a real Git upload-pack and two disposable refs. No GitHub login."""
from _paths import ROOT  # noqa: F401 - initialize test paths
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import cloud_claude
import github_repos
from cloud_store import Conflict


class ContextTests(unittest.TestCase):
    def test_thin_git_context(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, GIT_NO_LAZY_FETCH="1"):
            source = Path(tmp) / "sandbox"
            source.mkdir()

            def git(*args):
                return subprocess.check_output(["git", *args], cwd=source, text=True, stderr=subprocess.PIPE).strip()

            git("init", "--template=", "-b", "main")
            git("config", "uploadpack.allowFilter", "true")
            git("config", "user.name", "Fixture")
            git("config", "user.email", "fixture@example.invalid")
            shas = {}
            for ref in ("main", "second"):
                if ref != "main":
                    git("checkout", "-b", ref)
                (source / "marker").write_text(ref)
                git("add", "marker")
                git("commit", "-m", ref)
                shas[ref] = git("rev-parse", "HEAD")
            real = github_repos.git
            sentinel = "https://github.com/example/disposable.git"

            def transport(args, cwd, **kwargs):
                if args[0] == "fetch":
                    self.assertEqual(kwargs["origin"], sentinel)
                    self.assertTrue(kwargs["auth"])
                    args = [source.as_uri() if arg == "origin" else arg for arg in args]
                    kwargs = {}
                return real(args, cwd, **kwargs)

            gh = Mock()
            gh.repo.return_value = {"clone_url": sentinel}
            pick = dict(full_name="example/disposable", base_ref="second", base_sha=shas["second"])
            with patch("github_repos.client", return_value=gh), patch("github_repos.git", side_effect=transport):
                for expected in ("second", "main"):
                    cwd = Path(tmp) / expected
                    cwd.mkdir()
                    if expected == "main":
                        with self.assertRaisesRegex(Conflict, "ref_changed"):
                            cloud_claude.context(str(cwd), dict(pick, base_sha=shas["main"]))
                        continue
                    cloud_claude.context(str(cwd), pick)
                    self.assertFalse((cwd / "marker").exists())
                    types = real(["cat-file", "--batch-all-objects", "--batch-check=%(objecttype)"],
                                 str(cwd)).stdout.splitlines()
                    self.assertEqual(types, ["commit"])
                    total = sum(f.stat().st_size for f in (cwd / ".git").rglob("*") if f.is_file())
                    print("Thin context bytes", total)


if __name__ == "__main__":
    unittest.main()
