"""The release-bot PR skips the heavy CI jobs by its branch name, so the required check `test` must prove it holds no code.

Anyone who can push can name a branch `release-bot/...`. This runs the real shell steps of the `test` job in ci.yml against
a stand-in `gh`, so a change that lets such a branch through with a code file turns red here (2026-12-27).
"""
from _paths import ROOT  # noqa: F401

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

CI = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
JOBS = CI["jobs"]
PREFIX = "startsWith(github.head_ref, 'release-bot/')"
GATE, VERDICT = JOBS["test"]["steps"]
VERSION_FILES = ["VERSION", "CHANGELOG.md", "CHANGELOG.en.md", "changelog.d/some-fix.md"]


@unittest.skipUnless(shutil.which("bash") and os.name != "nt", "needs bash")
class ReleasePrGate(unittest.TestCase):
    def run_step(self, step, env):
        tmp = Path(tempfile.mkdtemp())
        fake = tmp / "gh"
        fake.write_text("#!/bin/sh\nfor a in \"$@\"; do case \"$a\" in */files*) cat \"$FAKE_FILES\"; exit 0;; esac; done\n"
                        "printf '%s\\t%s\\t%s\\n' \"$FAKE_TOTAL\" \"$FAKE_BASE\" \"$FAKE_HEAD\"\n", encoding="utf-8")
        fake.chmod(0o755)
        files = tmp / "listing"
        rows = env.pop("rows", [])
        files.write_text("".join(f"{new}\t{old}\n" for new, old in rows), encoding="utf-8")
        full = dict(os.environ, PATH=f"{tmp}{os.pathsep}{os.environ['PATH']}", RUNNER_TEMP=str(tmp), FAKE_FILES=str(files),
                    GITHUB_REPOSITORY="o/r", PR_NUMBER="1", GH_TOKEN="x", **env)
        return subprocess.run(["bash", "-e", "-c", step["run"]], env=full, capture_output=True, text=True).returncode

    def gate(self, names, total=None, old=None, base="main", head="aaa", tested="aaa"):
        rows = [(n, (old or {}).get(n, n)) for n in names]
        return self.run_step(GATE, {"rows": rows, "FAKE_TOTAL": str(len(names) if total is None else total),
                                    "FAKE_BASE": base, "FAKE_HEAD": head, "TESTED_SHA": tested})

    def verdict(self, release, **results):
        env = {"KQ_PYTHON": "success", "KQ_CHUNG": "success", "KQ_CHANGELOG": "success", "KQ_WINDOWS": "success",
               "RELEASE_PR": "true" if release else "false", **results}
        return self.run_step(VERDICT, env)

    def test_a_real_release_pr_passes(self):
        self.assertEqual(self.gate(VERSION_FILES), 0)

    def test_any_other_file_fails(self):
        for name in ("server/main.py", "changelog.d/../server/main.py", "docs/VERSION", "changelog.d/a/b.md", "tests/run.py"):
            with self.subTest(name=name):
                self.assertNotEqual(self.gate(VERSION_FILES + [name]), 0)

    def test_code_renamed_into_the_changelog_folder_fails(self):
        self.assertNotEqual(self.gate(["changelog.d/x.md"], old={"changelog.d/x.md": "server/main.py"}), 0)

    def test_a_cut_or_empty_listing_fails(self):
        self.assertNotEqual(self.gate(VERSION_FILES, total=len(VERSION_FILES) + 1), 0)
        self.assertNotEqual(self.gate([], total=0), 0)

    def test_a_pr_into_another_branch_fails(self):
        # Opened against a branch that holds code, then retargeted to main: GitHub starts no new run for that.
        self.assertNotEqual(self.gate(["changelog.d/x.md"], base="claude/x"), 0)

    def test_a_rerun_after_the_branch_moved_fails(self):
        self.assertNotEqual(self.gate(VERSION_FILES, head="bbb"), 0)
        self.assertNotEqual(self.gate(VERSION_FILES, head="", tested=""), 0)

    def test_a_normal_pr_still_needs_every_job(self):
        self.assertEqual(self.verdict(False), 0)
        for key in ("KQ_PYTHON", "KQ_CHUNG", "KQ_CHANGELOG", "KQ_WINDOWS"):
            for bad in ("failure", "cancelled", "skipped"):
                with self.subTest(key=key, bad=bad):
                    self.assertNotEqual(self.verdict(False, **{key: bad}), 0)

    def test_a_release_pr_still_needs_the_changelog_job(self):
        skipped = dict(KQ_PYTHON="skipped", KQ_CHUNG="skipped", KQ_WINDOWS="skipped")
        self.assertEqual(self.verdict(True, **skipped), 0)
        self.assertNotEqual(self.verdict(True, **skipped, KQ_CHANGELOG="failure"), 0)


class WorkflowShape(unittest.TestCase):
    def test_skipping_and_checking_use_the_same_condition(self):
        for name in ("python", "chung", "windows-newest"):
            self.assertEqual(JOBS[name]["if"], "${{ !" + PREFIX + " }}", name)
        self.assertEqual(GATE["if"], "${{ " + PREFIX + " }}")
        self.assertEqual(GATE["env"]["TESTED_SHA"], "${{ github.event.pull_request.head.sha }}")
        self.assertEqual(VERDICT["env"]["RELEASE_PR"], "${{ " + PREFIX + " }}")
        self.assertNotIn("if", JOBS["changelog"])

    def test_every_shard_runs_and_the_count_matches(self):
        shards = JOBS["python"]["strategy"]["matrix"]["shard"]
        self.assertEqual(shards, list(range(1, len(shards) + 1)))
        command = next(s["run"] for s in JOBS["python"]["steps"] if "--shard" in s.get("run", ""))
        self.assertIn("--shard ${{ matrix.shard }}/%d " % len(shards), command)
        self.assertIn("/%d)" % len(shards), JOBS["python"]["name"])


if __name__ == "__main__":
    unittest.main()
