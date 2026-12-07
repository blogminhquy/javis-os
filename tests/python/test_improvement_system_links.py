"""Linked-path checks accept only the OS's own top-level macOS links, never a planted link."""
from _paths import ROOT, SERVER  # noqa: F401

import os
import sys
import tempfile
import unittest
from pathlib import Path

from improvement_blobs import AssetUnavailable, check_ancestry, is_os_system_link


class SystemLinkTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="syslink-"))
        self.addCleanup(self._cleanup)

    def _cleanup(self):
        for path in sorted(self.root.rglob("*"), key=lambda item: len(item.parts), reverse=True):
            path.unlink() if path.is_symlink() or path.is_file() else path.rmdir()
        self.root.rmdir()

    def test_the_system_temp_dir_is_accepted(self):
        # macOS keeps it under /var/folders, behind the /var -> private/var link.
        check_ancestry(self.root / "brain" / "file.md")

    @unittest.skipIf(os.name == "nt", "symlinks need extra rights on Windows")
    def test_a_planted_link_is_still_rejected(self):
        real = self.root / "real"; real.mkdir()
        link = self.root / "link"; link.symlink_to(real, target_is_directory=True)
        with self.assertRaises(AssetUnavailable):
            check_ancestry(link / "file.md")
        self.assertFalse(is_os_system_link(link))

    @unittest.skipIf(os.name == "nt", "symlinks need extra rights on Windows")
    def test_a_user_link_named_like_a_system_one_is_rejected(self):
        real = self.root / "private" / "var"; real.mkdir(parents=True)
        link = self.root / "var"; link.symlink_to("private/var", target_is_directory=True)
        self.assertFalse(is_os_system_link(link))
        with self.assertRaises(AssetUnavailable):
            check_ancestry(link / "file.md")

    @unittest.skipUnless(sys.platform == "darwin", "macOS-only layout")
    def test_macos_top_level_links_are_trusted(self):
        for name in ("/tmp", "/var", "/etc"):
            self.assertTrue(is_os_system_link(Path(name)), name)

    @unittest.skipIf(sys.platform == "darwin", "these are real links only on macOS")
    def test_nothing_is_trusted_off_macos(self):
        for name in ("/tmp", "/var", "/etc"):
            self.assertFalse(is_os_system_link(Path(name)), name)


if __name__ == "__main__":
    unittest.main()
