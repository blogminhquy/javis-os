"""An inbox A.I. draft after the chat moved on reads the whole chat; dropping a draft keeps the owner's order.

    python tests/run.py inbox_draft_follow_up      (no network, fake engine)

Checks:
  1. The customer's last message was already answered (the owner or the bot wrote after it): the draft turn is the
     follow-up note, not that old message, and no row is cut out of the history (`message_id` is empty, so
     `_without_current` keeps every row, the owner's latest message included).
  2. Same with an order: the follow-up note, then the order note, and the order in the system prompt.
  3. Unchanged: the customer's last message still waiting gets answered as before; "reply for me" (not a draft)
     never takes the follow-up path; a chat with only bot messages and no order still has nothing to draft.
  4. The customer's old photo is not looked at again in a follow-up.
  5. Dashboard: dropping a draft puts its order back into an empty composer.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import sys
import tempfile
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-followup-")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import chatbot_runtime  # noqa: E402
import chatbot_store  # noqa: E402

fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(detail)[:400] + "]") if detail != "" and not cond else ""))
    if not cond:
        fails.append(name)


SENDER = "1000000002"      # fake platform ids, never real people
ACCOUNT = "acc-test-2"
BRAIN = Path(tempfile.mkdtemp(prefix="brain-followup-"))
calls = []


async def _answer(text, meta=None, progress=None, channel="telegram", bot=None, **kw):
    calls.append({"text": text, "meta": dict(meta or {}), "prompt": chatbot_runtime.build_bot_prompt(bot) + chatbot_runtime.build_turn_block(bot), "kw": kw})
    return {"text": "Dạ em gửi anh lịch tập tuần này ạ.", "files": []}


chatbot_runtime.wire(answer=_answer, brain_root=lambda b: str(BRAIN),
                     read_agent=lambda br, slug: ({"name": "Trợ lý thử", "role": "Trực kênh"}, "Luật riêng."))
bid, err = chatbot_store.create_bot({"name": "Bot thử", "agent_slug": "tro-ly", "brain": "b", "token": "1:x",
                                     "channel": "zalo", "muc_quyen": "suggest", "audience": "all",
                                     "xac_nhan_rui_ro": True})
check("(setup) bot created", bool(bid) and not err, err)

conv = {"id": "c-follow", "bot_id": bid, "channel": "zalo_personal", "channel_account_id": "zalo_personal:" + ACCOUNT,
        "external_chat_id": SENDER, "chat_type": "private", "title": ""}
OLD_Q = "Dạo này anh khỏe không"
customer = {"sender_type": "customer", "text": OLD_Q, "sender_id": SENDER, "sender_name": "Khách",
            "external_message_id": "m1", "created_at": 1}
owner_1 = {"sender_type": "human", "text": "Anh khỏe, cảm ơn em", "external_message_id": "m2", "created_at": 2}
owner_2 = {"sender_type": "human", "text": "Tuần này em có tập không", "external_message_id": "m3", "created_at": 3}
moved_on = [customer, owner_1, owner_2]

# ---- 1. follow-up without an order
r = asyncio.run(chatbot_runtime.manual_answer(conv, moved_on, draft=True))
c = calls[-1] if calls else {}
check("follow-up: a draft comes back", r.get("ok") and not r.get("silent"), r)
check("follow-up: the turn is the follow-up note, not the old customer message",
      c.get("text") == chatbot_runtime._FOLLOW_UP_NOTE and OLD_Q not in c.get("text", ""), c.get("text"))
check("follow-up: no message id, so nothing is cut out of the history", c.get("meta", {}).get("message_id") == "",
      c.get("meta"))
kept = chatbot_runtime._without_current(moved_on, c.get("meta", {}), c.get("text", ""))
check("follow-up: the whole chat stays in the history, the owner's latest message last",
      [x["external_message_id"] for x in kept] == ["m1", "m2", "m3"], kept)
check("follow-up: still a draft (nothing written to the session store)", c.get("kw", {}).get("ghi_kho") is False,
      c.get("kw"))

# ---- 2. follow-up with an order
ORDER = "rủ khách tập thứ 7"
r = asyncio.run(chatbot_runtime.manual_answer(conv, moved_on, draft=True, instruction=ORDER))
c = calls[-1]
note = chatbot_runtime._INSTRUCTION_NOTE.format(lenh=ORDER)
check("follow-up + order: follow-up note first, the order note last",
      c["text"] == chatbot_runtime._FOLLOW_UP_NOTE + "\n\n" + note, c["text"])
check("follow-up + order: the order is in the turn's block", ORDER in c["prompt"].split("[JAVIS_TURN ")[-1], c["prompt"][-300:])

# ---- 3. unchanged paths
waiting = [owner_1, customer]
r = asyncio.run(chatbot_runtime.manual_answer(conv, waiting, draft=True))
c = calls[-1]
check("customer waiting: the turn is the customer's message, as before", c["text"] == OLD_Q, c["text"])
check("customer waiting: its id is cut out of the history, as before", c["meta"].get("message_id") == "m1", c["meta"])
n = len(calls)
r = asyncio.run(chatbot_runtime.manual_answer(conv, moved_on, draft=False))
check("reply-for-me (not a draft) never takes the follow-up path",
      len(calls) == n + 1 and calls[-1]["text"] == OLD_Q, calls[-1]["text"] if len(calls) > n else r)
n = len(calls)
r = asyncio.run(chatbot_runtime.manual_answer(conv, [owner_1], draft=True))
check("no customer message and no order: nothing to draft, as before",
      r.get("code") == "no_message" and len(calls) == n, r)
check("_is_follow_up: an empty bot message does not count",
      not chatbot_runtime._is_follow_up([customer, {"sender_type": "ai", "text": "  "}], customer))

# ---- 4. the old photo is not looked at again
photo = {"sender_type": "customer", "text": "[ảnh]", "message_type": "image", "sender_id": SENDER,
         "sender_name": "Khách", "external_message_id": "p1", "created_at": 1,
         "metadata": {"image_url": "https://example.invalid/a.jpg"}}
r = asyncio.run(chatbot_runtime.manual_answer(conv, [photo, owner_2], draft=True))
c = calls[-1]
check("follow-up after a photo: no image in the turn", not c["meta"].get("co_anh") and not c["meta"].get("image_url")
      and c["text"] == chatbot_runtime._FOLLOW_UP_NOTE, c["meta"])

# ---- 5. dashboard
js = (ROOT / "dashboard" / "conversations.js").read_text(encoding="utf-8")
start = js.find("async function dropDraft(c)")
body = js[start:js.find("\n  }\n", start)] if start >= 0 else ""
check("dropDraft reads the draft's order before discarding it",
      "c.draft" in body and "instruction" in body and body.find("instruction") < body.find('action: "discard"'), body)
check("dropDraft puts the order back only into an empty composer",
      "replyBox()" in body and "!ta.value.trim()" in body and "ta.value = order" in body, body)

check("no em dash in this file", chr(0x2014) not in open(__file__, encoding="utf-8").read())

if fails:
    print(f"\n{len(fails)} FAIL")
    sys.exit(1)
print("\nPASS")
