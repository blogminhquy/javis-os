"""Cached Zalo history must not consume the outbound anti-spam budget."""
from _paths import ROOT, SERVER  # noqa: F401
import unittest
from unittest.mock import patch
import mcp_hub


class ZaloRateBudgetTests(unittest.TestCase):
    def setUp(self):
        self.connector = {"id": "zalo", "rate_limit": {"calls_per_min": 2}}
        mcp_hub.forget_rate("rate-test")

    def tearDown(self):
        mcp_hub.forget_rate("rate-test")

    def call(self, tool):
        return mcp_hub._rate_ok("rate-test", self.connector, tool)

    def test_cached_reads_do_not_starve_sends_and_both_are_bounded(self):
        with patch.object(mcp_hub.time, "monotonic", return_value=100):
            self.assertTrue(self.call("zalo_get_history"))
            self.assertTrue(self.call("zalo_search_history"))
            self.assertFalse(self.call("zalo_get_history"))
            self.assertTrue(self.call("zalo_send_message"))
            self.assertTrue(self.call("zalo_send_file"))
            self.assertFalse(self.call("zalo_add_reaction"))
            self.assertFalse(self.call("unknown_tool"))

    def test_remote_reads_keep_existing_budget(self):
        self.assertTrue(self.call("zalo_list_join_requests"))
        self.assertTrue(self.call("zalo_send_message"))
        self.assertFalse(self.call("zalo_send_message"))

    def test_other_connectors_keep_shared_budget(self):
        self.connector["id"] = "other"
        self.assertTrue(self.call("zalo_get_history"))
        self.assertTrue(self.call("zalo_send_message"))
        self.assertFalse(self.call("zalo_get_history"))

    def test_budget_recovers_and_forget_clears_both(self):
        with patch.object(mcp_hub.time, "monotonic", return_value=100):
            for tool in ("zalo_get_history", "zalo_send_message"):
                self.assertTrue(self.call(tool))
                self.assertTrue(self.call(tool))
                self.assertFalse(self.call(tool))
        with patch.object(mcp_hub.time, "monotonic", return_value=161):
            self.assertTrue(self.call("zalo_get_history"))
            self.assertTrue(self.call("zalo_send_message"))
        mcp_hub.forget_rate("rate-test")
        self.assertNotIn("rate-test", mcp_hub._rate)
        self.assertNotIn(("rate-test", "cached_read"), mcp_hub._rate)


if __name__ == "__main__":
    unittest.main()
