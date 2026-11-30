"""Personal Zalo fills missing names without waiting for an incoming message."""
from _paths import SERVER  # noqa: F401
import os
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock, patch

state_dir = TemporaryDirectory(prefix="javis-zalo-missing-names-")
os.environ["JAVIS_STATE_DIR"] = state_dir.name

import conversation_actions  # noqa: E402
import conversations  # noqa: E402
import zalo_personal_channel as zalo  # noqa: E402


def add_chat(account, uid, title="", chat_type="private", sender_type="human", sender_id=""):
    event = conversations.ghi_su_kien({
        "channel": "zalo_personal", "account_id": account, "external_chat_id": uid,
        "chat_type": chat_type, "chat_title": title, "sender_type": sender_type, "sender_id": sender_id,
        "text": "Hello",
    })
    return event["conversation_id"]


class MissingNamesTest(unittest.IsolatedAsyncioTestCase):
    async def test_idle_account_fills_only_its_blank_private_chats(self):
        account = {"id": "first"}
        blank = add_chat("first", "10101")
        named = add_chat("first", "10102")
        conversations.rename_conversation(named, "Tên chị đặt")
        group = add_chat("first", "10103", chat_type="group", sender_type="customer", sender_id="10104")
        group_title = conversations.chi_tiet(group)["title"]
        other = add_chat("second", "10101")
        self.assertIsNone(conversations.chi_tiet(blank)["customer_id"])

        settings = {"alias_due": 5000}
        with patch.object(conversation_actions, "profile", new_callable=AsyncMock) as profile:
            profile.return_value = {"ok": True, "name": "Dương"}
            await zalo._idle_turn(account, settings, 100)
            await settings["missing_name_task"]

        profile.assert_awaited_once_with({
            "channel": "zalo_personal", "channel_account_id": "zalo_personal:first",
            "external_chat_id": "10101", "chat_type": "private",
        })
        self.assertEqual(conversations.chi_tiet(blank)["title"], "Dương")
        self.assertEqual(conversations.chi_tiet(named)["title"], "Tên chị đặt")
        self.assertEqual(conversations.chi_tiet(group)["title"], group_title)
        self.assertEqual(conversations.chi_tiet(other)["title"], "10101")

    async def test_profile_failure_leaves_id_and_backs_off_before_retry(self):
        account = {"id": "retry"}
        blank = add_chat("retry", "20201")
        settings = {"alias_due": 5000}
        with patch.object(conversation_actions, "profile", new_callable=AsyncMock) as profile:
            profile.side_effect = [{"ok": True, "name": "20201"}, {"ok": True, "name": "Chị Vy"}]
            await zalo._idle_turn(account, settings, 100)
            await settings["missing_name_task"]
            self.assertEqual(conversations.chi_tiet(blank)["title"], "20201")

            await zalo._idle_turn(account, settings, 400)
            await settings["missing_name_task"]
            self.assertEqual(profile.await_count, 1)

            await zalo._idle_turn(account, settings, 2000)
            await settings["missing_name_task"]
            self.assertEqual(profile.await_count, 2)
        self.assertEqual(conversations.chi_tiet(blank)["title"], "Chị Vy")


if __name__ == "__main__":
    unittest.main()
