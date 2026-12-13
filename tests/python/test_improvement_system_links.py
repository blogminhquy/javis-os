"""The test temp folder carries no linked component, so link checks see the same path on every OS.

macOS keeps its temp folder behind the system /var -> /private/var link. The self-improvement link checks refuse
any linked path component, so `_paths` hands tests the resolved folder there. A planted link is still refused.
"""
from _paths import ROOT, SERVER  # noqa: F401

import os
import tempfile
import unittest
from pathlib import Path

from improvement_blobs import AssetUnavailable, check_ancestry


class TestTempFolderLinks(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="syslink-"))

    def test_the_test_temp_folder_passes_the_link_check(self):
        check_ancestry(self.root / "brain" / "file.md")

    @unittest.skipIf(os.name == "nt", "symlinks need extra rights on Windows")
    def test_a_planted_link_is_still_refused(self):
        real = self.root / "real"
        real.mkdir()
        link = self.root / "link"
        link.symlink_to(real, target_is_directory=True)
        with self.assertRaises(AssetUnavailable):
            check_ancestry(link / "file.md")


if __name__ == "__main__":
    unittest.main()
