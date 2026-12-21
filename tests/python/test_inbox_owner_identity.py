"""Role and name isolation for #2590. No channel or model is contacted."""
from _paths import ROOT, SERVER  # noqa: F401
import os
import tempfile

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-inbox-owner-")

import chatbot_store  # noqa: E402
import chatbot_reply_policy_store as store  # noqa: E402
import conversations  # noqa: E402
import inbox_agent_chat as chat  # noqa: E402


def contact(aid, name):
    return conversations.ghi_su_kien({
        "channel": "zalo_personal", "account_id": aid, "bot_id": "bot", "external_chat_id": "231",
        "chat_type": "private", "sender_type": "customer", "sender_id": "231", "sender_name": name,
        "sender_avatar": "https://example.org/" + aid, "text": "Hello"})["conversation_id"]


a, b = contact("a", "Alice"), contact("b", "Bob")
bot = {"id": "bot", "accounts": [{"id": "a", "channel": "zalo_personal", "label": "Account A"}],
       "ngoai_le": [{"chat_id": "231", "account_id": "a", "chat_type": "private", "muc_quyen": "full"}]}
for name in ["Old", "Newest", "231", ""]:
    store.log_decision({"bot_id": "bot", "chat_id": "group", "sender": name, "sender_id": "231"})
store.log_decision({"bot_id": "other", "chat_id": "group", "sender": "Unrelated", "sender_id": "231"})
assert store.trainer_names("bot", ["231"]) == {"231": "Newest"}
assert chat.policy_people(bot, [], b) == {"person": "", "people": {}}
assert chat.policy_people(bot, [], a) == {"person": "231", "people": {"231": {
    "account": "Account A", "name": "Alice", "avatar": "https://example.org/a", "level": "full",
    "level_label": chatbot_store.nhan_muc("full")}}}
assert "reply_policy" not in bot
conversations.sync_aliases("zalo_personal", "a", {"231": "Alias A"})
assert chat.policy_people(bot, ["231"])["people"]["231"]["name"] == "Alias A"
bot["accounts"].append({"id": "b", "channel": "zalo_personal"})
assert chat.policy_people(bot, ["231"])["people"]["231"] == {"name": "Newest"}
assert chat.policy_people(bot, ["231"], b)["people"]["231"]["level"] == "suggest"
assert chat.policy_people(bot, ["231"], b)["people"]["231"]["name"] == "Bob"
print("PASS account-scoped identity and independent permissions")
