"""A Store pack channel installed while Javis runs works at once: the inbox takes its messages and a bot keeps it.

    python tests/run.py pack_channel_live

No network. Before this fix the inbox store (`conversations.KENH`) and the bot store (`chatbot_store.KENH`) were
snapshots of the channel registry taken at import. A pack channel installed or switched on later had every message
refused by the inbox without a word (`ghi_su_kien` answered "unknown channel", and the bot runtime swallows that), and
a bot created on it was saved as a Telegram bot, until Javis restarted. Found while building the Pancake and Zernio
inbox channels of javis-store (#1633). Here main is imported FIRST, then the pack channel appears, then:
1. the snapshots indeed lack it (so the checks below exercise the live path),
2. the inbox stores a customer message on it, with the channel's label and the chat's network,
3. the bot store keeps the channel on a new bot, and names it in its messages,
4. a pack switched off again is refused by the inbox, like any unknown channel.
"""
from _paths import ROOT, SERVER  # noqa: F401
import json
import os
import tempfile
from pathlib import Path

STATE = tempfile.mkdtemp(prefix="javis-pack-chan-live-")
os.environ["JAVIS_STATE_DIR"] = STATE

import main  # noqa: E402,F401
import packs  # noqa: E402
import channels  # noqa: E402
import chatbot_store  # noqa: E402
import conversations  # noqa: E402
from plugins_host import _digest_thu_muc  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra)[:400] + "]") if extra and not cond else ""))
    if not cond:
        fails.append(name)


check("0. the live demo channel does not exist yet", channels.spec("livedemo") is None, channels.ids())

DEMO = '''
from channels import KenhSpec
SPEC = KenhSpec(id="livedemo", nhan="Live Demo", kind="bot", nang_luc={"gui_chu": True})

class Transport:
    pass
'''
d = Path(STATE) / "packs" / "live-demo-pack"
(d / "channels").mkdir(parents=True)
(d / "javis-pack.yaml").write_text(
    "format: javis-pack\nspec: 1\nid: live-demo-pack\nversion: 1.0.0\nname: {vi: D, en: D}\ndescription: {vi: D}\n"
    "compat: {app: \">=0.1.0\"}\nprovides:\n  channels: [channels/livedemo.py]\n", encoding="utf-8")
(d / "channels" / "livedemo.py").write_text(DEMO, encoding="utf-8")
packs.LEDGER.write_text(json.dumps({"live-demo-pack": {"enabled": True, "code_digest": _digest_thu_muc(d)}}))
packs.invalidate()

check("1. the registry sees the pack channel without a restart", channels.spec("livedemo") is not None, channels.ids())
check("1. the import-time snapshots do not", "livedemo" not in conversations.KENH and "livedemo" not in
      chatbot_store.KENH)

r = conversations.ghi_su_kien({"channel": "livedemo", "account_id": "acc-1", "account_name": "Shop",
                               "external_chat_id": "chat-1", "chat_type": "private", "chat_title": "Chị Hoa",
                               "sender_type": "customer", "sender_id": "cus-1", "sender_name": "Chị Hoa",
                               "message_type": "text", "text": "Còn hàng không shop?", "network": "shopee"})
check("2. the inbox stores a message of the pack channel", r.get("ok") and r.get("conversation_id"), r)
db = conversations._conn()
row = db.execute("SELECT network FROM conversations WHERE id=?", (r.get("conversation_id") or 0,)).fetchone()
check("2. with the chat's network", row is not None and row["network"] == "shopee", tuple(row) if row else None)
check("2. the channel label is read live", conversations.channel_label("livedemo") == "Live Demo",
      conversations.channel_label("livedemo"))

check("3. the bot store keeps the pack channel", chatbot_store._clean_kenh("livedemo") == "livedemo",
      chatbot_store._clean_kenh("livedemo"))
check("3. an unknown channel still falls back to the default", chatbot_store._clean_kenh("nope")
      == chatbot_store.KENH_DEFAULT)
bid, err = chatbot_store.create_bot({"name": "Bot Live", "agent_slug": "ban-hang", "brain": "brain",
                                     "channel": "livedemo"})
check("3. a bot created on it is saved on that channel", bid and (chatbot_store.get_bot(bid) or {}).get("channel")
      == "livedemo", (bid, err))
ok, why = chatbot_store.set_enabled(bid, True)
check("3. switching it on without a token names the pack channel", not ok and "Live Demo" in str(why), why)

packs.LEDGER.write_text(json.dumps({"live-demo-pack": {"enabled": False, "code_digest": _digest_thu_muc(d)}}))
packs.invalidate()
r = conversations.ghi_su_kien({"channel": "livedemo", "account_id": "acc-1", "external_chat_id": "chat-2",
                               "sender_type": "customer", "text": "hi"})
check("4. a pack switched off is refused by the inbox again", not r.get("ok"), r)

print()
print("FAILED: " + ", ".join(fails) if fails else "all ok")
raise SystemExit(1 if fails else 0)
