"""Inbox "Bàn với Agent" (2026-11-30): the owner talks to a bot's agent about one customer, from the Conversations page.

    python tests/run.py inbox_agent_chat      (no network: the engine is faked one level below the turn shell)

Guarded, in order of what would hurt most if it broke:

  1. A turn is an OWNER turn with the bot's agent (channel "inbox", the agent's brain and slug), stored in ONE
     conversation per customer chat, labelled `inbox@<slug>` so the agent's history on the Partners page holds it, and
     kept out of the Chat page's own list.
  2. The agent reads the customer chat: the `[CUSTOMER CHAT: ...]` block in front of the owner's words carries the
     customer's messages, profile and the rules already taught; when nothing changed it is not sent again. The block is
     stripped wherever the turn is shown, so the history reads as the owner typed it.
  3. The answer comes back cut into cards: a ```customer-reply block, a ```customer-rule block, prose around them.
  4. "Put it in the reply box" makes the waiting draft of the chat; nothing is sent to the customer.
  5. A rule saved for every customer becomes a lesson in the agent's `customers` scope, which the BOT's own prompt reads;
     saved for this customer only, it is a rule kept on that chat which the bot reads in that chat alone (never inside
     the model-written profile, which the bot is told not to take orders from); undo takes either back.
     A `JAVIS_RULE` line in this panel becomes a rule card too, never an owner rule stored on its own: the
     customer's own words share the turn, so the line may come from them.
     For the same reason the conversation log and self-learning read a panel turn without its block: only the
     owner's words are the owner's.
  7. The discussion belongs to the agent it was held with: a bot moved to another agent starts a new one.
  6. A chat without a bot (or whose bot lost its agent) says so instead of running anything.
  8. Files from the panel's +: only uploads in staging go in, listed in the block for the agent to open, and read back
     for the owner's bubble; a path anywhere else is refused before the engine runs.
  9. Stop cancels the running turn and kills its engine; the next turn sends the whole customer chat again. A cancel
     that is not the owner's Stop (the server shutting down) still propagates.
 10. A message sent while the agent answers reaches the running turn at its next step and sits between the question
     and the answer; on an engine that cannot read mid-way the server runs it right after; Stop drops it and says so.
 11. The panel's model and effort chips: a pick runs the discussion's next turns on that card and level, and only
     there (the agent's file, its customer bot and the main chat keep theirs); an empty pick follows the agent again.
 12. The panel only reads (2026-12-13; the engine side is test_inbox_agent_read_only): a `JAVIS_LESSON` line is dropped,
     not stored. A reply card's Send with "Bot học câu này" ticked teaches the bot the sent reply through the inbox's
     own learn hook, with the owner's words and never the customer chat block; a card not in the discussion teaches
     nothing.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

_STATE = tempfile.mkdtemp(prefix="javis-inbox-agent-")
os.environ["JAVIS_STATE_DIR"] = _STATE
os.environ["JAVIS_ALLOWED_HOSTS"] = "testserver"
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

BRAIN = Path(tempfile.mkdtemp(prefix="javis-inbox-agent-brain-"))
(BRAIN / "agents").mkdir()
(BRAIN / "agents" / "sale-ha-loc.md").write_text(
    "---\nname: Sale Hà Lộc\nrole: Tư vấn bán đá cắt\n---\nTrả lời khách ngắn gọn, xưng em.\n", encoding="utf-8")

import agent_lessons  # noqa: E402
import chatbot_runtime  # noqa: E402
import chatbot_store  # noqa: E402
import channels  # noqa: E402
import conversations  # noqa: E402
import inbox_agent_chat as iac  # noqa: E402
import sessions  # noqa: E402
import zalo_personal_channel as zc  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
import main  # noqa: E402

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra) + "]") if extra and not cond else ""))
    if not cond:
        _fails.append(name)



from datetime import datetime, timezone, timedelta
from unittest.mock import patch

stamp = datetime(2026, 12, 20, 17, 12, tzinfo=timezone.utc).timestamp()
for offset, expected in [(7, "21/12 00:12"), (-5, "20/12 12:12")]:
    with patch.object(iac.localefmt, "tz", return_value=timezone(timedelta(hours=offset))):
        line = iac._message_line({"created_at": stamp, "text": "Hi"}, {}, "Lan")
        check("customer message uses the configured timezone " + expected, expected in line, line)

# ---- the engine, faked one level below `_tg_answer` so the real shell (sessions, storing, end of turn) runs ----
CALLS = []
ANSWER = {"text": ""}


async def fake_engine(text, meta, progress, **kw):
    CALLS.append({"text": text, "meta": dict(meta or {}), **{k: kw.get(k) for k in ("channel", "agent", "brain", "conv_sid")}})
    if progress:
        await progress("✍ Đang soạn câu trả lời…")
    return {"text": ANSWER["text"], "files": []}


main._tg_answer_engine = fake_engine
root = str(BRAIN)

bot, err = chatbot_store.create_bot({"name": "Kim Khí Hà Lộc", "agent_slug": "sale-ha-loc", "agent_brain": root, "brain": root})
check("a bot speaking as the agent", bool(bot), err)


def customer(text, ext, chat="psid-1", name="Lê Văn Tâm"):
    return conversations.ghi_su_kien({"channel": "messenger", "account_id": "page1", "account_name": "Kim Khí Hà Lộc",
                                      "bot_id": bot, "external_chat_id": chat, "chat_type": "private",
                                      "sender_type": "customer", "sender_id": chat, "sender_name": name,
                                      "text": text, "external_message_id": ext})["conversation_id"]


conv = customer("2 hộp 100v đúng kg", "m1")
customer("Giao hàng nhận hàng thanh toán ạ", "m2")
conversations.set_note(conv, "Khách ở Hà Nội, hỏi đá cắt inox.")
cl = TestClient(main.app)

# ============================================================
# 6 first: what the panel says before anything runs
# ============================================================
r = cl.get(f"/conversations/{conv}/agent-chat")
j = r.json()
check("the panel names the agent behind the bot",
      r.status_code == 200 and (j.get("agent") or {}).get("name") == "Sale Hà Lộc"
      and (j.get("agent") or {}).get("bot_name") == "Kim Khí Hà Lộc", j)
check("no discussion yet", j.get("messages") == [], j.get("messages"))
check("the panel gets the agent's own face, the default one drawn from its slug when none was picked",
      (j.get("agent") or {}).get("avatar") == main.agent_avatar.for_agent({}, "sale-ha-loc"), (j.get("agent") or {}).get("avatar"))
_agent_md = BRAIN / "agents" / "sale-ha-loc.md"
_agent_txt = _agent_md.read_text(encoding="utf-8")
_agent_md.write_text(_agent_txt.replace("role: Tư vấn", "avatar:\n  shape: star\n  palette: jade\nrole: Tư vấn", 1),
                     encoding="utf-8")
_face = (cl.get(f"/conversations/{conv}/agent-chat").json().get("agent") or {}).get("avatar") or {}
check("and the face picked on the agent's card when there is one", _face.get("shape") == "star" and _face.get("palette") == "jade",
      _face)
_agent_md.write_text(_agent_txt, encoding="utf-8")

lone = conversations.ghi_su_kien({"channel": "messenger", "account_id": "page1", "external_chat_id": "psid-9",
                                  "chat_type": "private", "sender_type": "customer", "sender_name": "Ai đó",
                                  "text": "alo", "external_message_id": "z1", "bot_id": ""})["conversation_id"]
conversations._set_meta_key(lone, "x", 1)
r = cl.get(f"/conversations/{lone}/agent-chat")
check("a chat without a bot says so", r.json().get("agent") is None and r.json().get("reason") in ("no_bot", "no_agent"),
      r.json())
r = cl.post(f"/conversations/{lone}/agent-chat", data={"text": "Khách này sao?"})
check("and runs nothing", r.status_code == 400 and not CALLS, (r.status_code, r.json()))

# ============================================================
# 1-3. A turn
# ============================================================
ANSWER["text"] = ("Khách gần như đã chốt, chỉ thiếu địa chỉ. Em soạn sẵn:\n\n"
                  "```customer-reply\nDạ anh lấy combo 2 hộp giá 420k ạ. Anh gửi em tên, số điện thoại và địa chỉ nhé.\n```\n\n"
                  "Còn điều này em ghi thành quy tắc:\n\n"
                  "```customer-rule\nKhách viết \"100v\", \"đúng kg\" là hỏi quy cách: báo ngay 1 hộp 50 viên giá 210k.\n```")
r = cl.post(f"/conversations/{conv}/agent-chat", data={"text": "Khách này nên chốt sao em?"})
j = r.json()
check("the turn answers", r.status_code == 200 and j.get("ok"), j)
c0 = CALLS[-1] if CALLS else {}
check("an owner turn with the bot's agent, on the inbox channel",
      c0.get("channel") == "inbox" and (c0.get("agent") or {}).get("slug") == "sale-ha-loc"
      and Path(str((c0.get("agent") or {}).get("brain"))).resolve() == BRAIN.resolve(), c0)
txt = c0.get("text") or ""
check("the agent reads the customer chat in front of the owner's words",
      txt.startswith(iac.CONTEXT_PREFIX) and "2 hộp 100v đúng kg" in txt and "Giao hàng nhận hàng" in txt
      and txt.rstrip().endswith("Khách này nên chốt sao em?"), txt[:300])
check("with the customer profile", "Khách ở Hà Nội" in txt)
check("and how to answer here (cards, not sending to the customer)",
      "customer-reply" in txt and "customer-rule" in txt and "Only the owner sends it" in txt)
check("and that here it only reads, nothing saved unless the owner saves a card",
      "In this panel you only read" in txt and "Nothing from this panel is saved unless the owner saves a card" in txt)
check("the block ends exactly once, before the owner's words",
      txt.count("]\n\n") == 1 and main.share_render.chu_nguoi_go(txt) == "Khách này nên chốt sao em?",
      main.share_render.chu_nguoi_go(txt)[:120])
parts = (j.get("message") or {}).get("parts") or []
check("the answer comes back as text, a reply card, text, a rule card",
      [p["type"] for p in parts] == ["text", "reply", "text", "rule"], parts)
check("the reply card holds just the message",
      parts[1]["text"].startswith("Dạ anh lấy combo") and "```" not in parts[1]["text"], parts[1])
check("a new rule card", parts[3].get("state") == "new" and parts[3].get("key"), parts[3])

sid = j.get("session_id")
row = main.get_store().get_session(sid) or {}
check("one stored conversation, labelled for the agent's history", row.get("channel") == "inbox@sale-ha-loc", row)
check("named after the customer", "Lê Văn Tâm" in str(row.get("title")), row.get("title"))
mine = [s["id"] for s in main.get_store().list_sessions(limit=50, brain=None)]
check("kept out of the Chat page's own list", sid not in mine, mine)
hist_ch = main._agent_history_channels(root, "agent:sale-ha-loc")
check("listed in the agent's history channels", "inbox@sale-ha-loc" in hist_ch, hist_ch)
check("the agent prompt knows it is the inbox panel",
      "Bàn với Agent" in main._agent_chat_prompt(root, "sale-ha-loc", "inbox", sid))

h = cl.get(f"/conversations/{conv}/agent-chat").json()
msgs = h.get("messages") or []
check("the discussion reads back as typed: the owner's words, then the cards",
      [m["role"] for m in msgs] == ["user", "assistant"] and msgs[0]["text"] == "Khách này nên chốt sao em?"
      and [p["type"] for p in msgs[1]["parts"]] == ["text", "reply", "text", "rule"], msgs)

ANSWER["text"] = "Dạ em hiểu."
cl.post(f"/conversations/{conv}/agent-chat", data={"text": "Ok em"})
c1 = CALLS[-1]
check("the same conversation the next time", c1.get("conv_sid") == sid, (c1.get("conv_sid"), sid))
check("nothing new from the customer: the chat is not sent again",
      "2 hộp 100v" not in c1["text"] and "No new message" in c1["text"], c1["text"][:300])
customer("Shop ơi còn hàng không", "m3")
cl.post(f"/conversations/{conv}/agent-chat", data={"text": "Khách hỏi thêm kìa"})
check("a new customer message: the chat goes in again", "Shop ơi còn hàng không" in CALLS[-1]["text"])

# ============================================================
# 4. The reply card
# ============================================================
r = cl.post(f"/conversations/{conv}/agent-chat/reply", data={"text": parts[1]["text"]})
d = conversations.draft_of(conversations.chi_tiet(conv))
check("Put it in the reply box: the chat's waiting draft", r.status_code == 200 and d and d["text"] == parts[1]["text"], d)
check("nothing was sent to the customer",
      not [m for m in conversations.tin_nhan(conv) if m.get("sender_type") in ("ai", "human")])

# Send from the card (2026-11-30, second pass): the words in the card, edited or not, go straight to the customer.
check("a reply card carries its key and starts unsent",
      parts[1].get("key") == iac.reply_key(parts[1]["text"]) and parts[1].get("state") == "new", parts[1])
check("the panel sends through the inbox's own Send", iac._DEPS.send is not None)
r = cl.post(f"/conversations/{conv}/agent-chat/send", data={"text": "Dạ anh gửi em địa chỉ nhé", "key": parts[1]["key"]})
h = cl.get(f"/conversations/{conv}/agent-chat").json()
check("a send that fails (here: the test Page has no token) says so and leaves the card unsent",
      r.status_code == 400 and r.json().get("error")
      and h["messages"][1]["parts"][1]["state"] == "new", (r.status_code, r.json()))
SENT = []
_real_send = iac._DEPS.send


async def fake_send(conv_id, text):
    SENT.append((conv_id, text))
    return {"ok": True, "message_id": 991, "tiep_quan": True, "conversation": conversations.chi_tiet(conv_id)}


RACE_RULE = "Quy tắc lưu trong lúc tin đang gửi"


async def fake_send(conv_id, text):
    SENT.append((conv_id, text))
    # While the message is on its way, the owner presses a rule card's button (that route runs in a thread).
    iac.rule_action(conv_id, RACE_RULE, "drop")
    return {"ok": True, "message_id": 991, "tiep_quan": True, "conversation": conversations.chi_tiet(conv_id)}


iac._DEPS.send = fake_send
edited = "Dạ anh lấy combo 2 hộp giá 420k ạ. Anh cho em xin địa chỉ nhé."
r = cl.post(f"/conversations/{conv}/agent-chat/send", data={"text": edited, "key": parts[1]["key"]})
j = r.json()
check("Send sends the edited words to this customer", r.status_code == 200 and SENT == [(conv, edited)], (r.status_code, j, SENT))
check("and answers with the sent state", j.get("state") == "sent" and j.get("sent_text") == edited and j.get("tiep_quan"), j)
h = cl.get(f"/conversations/{conv}/agent-chat").json()
p1 = h["messages"][1]["parts"][1]
check("read again, the card stays sent with the words that went out",
      p1.get("state") == "sent" and p1.get("sent_text") == edited and p1.get("text") == parts[1]["text"], p1)
rs = iac.state_of(conversations.chi_tiet(conv)).get("rules") or {}
check("a rule saved while the message was on its way is kept (the Send never writes back an older state)",
      (rs.get(iac.rule_key(RACE_RULE)) or {}).get("status") == "dropped", rs)
r = cl.post(f"/conversations/{conv}/agent-chat/send", data={"text": edited, "key": parts[1]["key"]})
check("a second Send of the same card sends nothing", r.status_code == 409 and len(SENT) == 1, (r.status_code, SENT))
r = cl.post(f"/conversations/{conv}/agent-chat/send", data={"text": "x", "key": "../../etc"})
check("a key that is not a card's is refused", r.status_code == 400 and len(SENT) == 1, r.json())
r = cl.post(f"/conversations/{conv}/agent-chat/send", data={"text": "   ", "key": iac.reply_key("khác")})
check("empty words are refused", r.status_code == 400 and len(SENT) == 1, r.json())

# "Bot học câu này" on a card (2026-12-13): the sent reply joins the bot's knowledge through the inbox's own learn hook,
# with the agent's proposal as the draft and the owner's words that led to it as the order.


async def plain_send(conv_id, text):
    SENT.append((conv_id, text))
    return {"ok": True, "message_id": 992, "tiep_quan": False, "conversation": conversations.chi_tiet(conv_id)}


iac._DEPS.send = plain_send
check("the card Send teaches through the inbox's own hook", iac._DEPS.learn_owner is chatbot_runtime.learn_from_owner)
chatbot_runtime._deps["brain_root"] = main._brain_root     # wired at server start up, which this client does not run
ANSWER["text"] = "Em soạn:\n\n```customer-reply\nDạ shop còn size L ạ.\n```"
r = cl.post(f"/conversations/{conv}/agent-chat", data={"text": "Báo khách còn size L, size M hết"})
_lp = [p for p in ((r.json().get("message") or {}).get("parts") or []) if p["type"] == "reply"][0]
_know = BRAIN / chatbot_runtime.LEARN_DIR / "sale-ha-loc.md"
_learn_sent = "Dạ shop còn size L ạ, size M hết rồi anh."
r = cl.post(f"/conversations/{conv}/agent-chat/send", data={"text": _learn_sent, "key": _lp["key"], "learn": "1"})
j = r.json()
_kt = _know.read_text(encoding="utf-8") if _know.exists() else ""
check("Send with Bot học câu này ticked sends, and says the bot learned it",
      r.status_code == 200 and SENT[-1] == (conv, _learn_sent) and j.get("learned") is True, j)
check("the Agent's knowledge has the sent reply and the owner's words, never the customer chat block",
      f"- Câu đã gửi khách: {_learn_sent}" in _kt and "- Chủ xác nhận: Báo khách còn size L, size M hết" in _kt
      and iac.CONTEXT_PREFIX not in _kt, _kt[-600:])
ANSWER["text"] = "```customer-reply\nDạ em gửi anh bảng giá ạ.\n```"
r = cl.post(f"/conversations/{conv}/agent-chat", data={"text": "Gửi bảng giá cho khách"})
_lp2 = [p for p in ((r.json().get("message") or {}).get("parts") or []) if p["type"] == "reply"][0]
r = cl.post(f"/conversations/{conv}/agent-chat/send", data={"text": _lp2["text"], "key": _lp2["key"]})
check("unticked, the reply is sent and nothing is learned",
      r.status_code == 200 and "learned" not in r.json()
      and "bảng giá" not in (_know.read_text(encoding="utf-8") if _know.exists() else ""), r.json())
# The customer's question is read before the reply goes out: a message the customer sends meanwhile is not it.
customer("Shop ơi size M bao giờ có lại", "m-before")
ANSWER["text"] = "```customer-reply\nDạ size M tuần sau có lại ạ.\n```"
r = cl.post(f"/conversations/{conv}/agent-chat", data={"text": "Báo khách size M tuần sau về"})
_lp3 = [p for p in ((r.json().get("message") or {}).get("parts") or []) if p["type"] == "reply"][0]


async def send_while_customer_writes(conv_id, text):
    customer("Thôi để mình tìm chỗ khác", "m-during")
    return await plain_send(conv_id, text)


iac._DEPS.send = send_while_customer_writes
r = cl.post(f"/conversations/{conv}/agent-chat/send", data={"text": _lp3["text"], "key": _lp3["key"], "learn": "1"})
_kt = _know.read_text(encoding="utf-8")
_entry = _kt.split("## ")[1] if "## " in _kt else ""
check("the learned entry's question is the customer's message before the send, not one sent meanwhile",
      r.json().get("learned") is True and "- Khách hỏi: Shop ơi size M bao giờ có lại" in _entry
      and "tìm chỗ khác" not in _entry, _entry)
iac._DEPS.send = plain_send
# Learning never fails a send that went out: an error while reading the card is a "not learned", not a 500.
_card_origin = iac.card_origin


def _broken_card_origin(conv_row, key):
    raise RuntimeError("store gone")


ANSWER["text"] = "```customer-reply\nDạ em gửi mẫu ạ.\n```"
r = cl.post(f"/conversations/{conv}/agent-chat", data={"text": "Gửi mẫu cho khách"})
_lp4 = [p for p in ((r.json().get("message") or {}).get("parts") or []) if p["type"] == "reply"][0]
iac.card_origin = _broken_card_origin
r = cl.post(f"/conversations/{conv}/agent-chat/send", data={"text": _lp4["text"], "key": _lp4["key"], "learn": "1"})
iac.card_origin = _card_origin
check("an error while learning keeps the send a success and says it was not learned",
      r.status_code == 200 and r.json().get("ok") and r.json().get("learned") is False
      and SENT[-1] == (conv, _lp4["text"]), (r.status_code, r.text[:300]))
_fake_key = iac.reply_key("Một câu không có trong cuộc bàn")
r = cl.post(f"/conversations/{conv}/agent-chat/send",
            data={"text": "Một câu không có trong cuộc bàn", "key": _fake_key, "learn": "1"})
check("a card that is not in the discussion sends but teaches nothing",
      r.status_code == 200 and r.json().get("learned") is False and r.json().get("learn_reason") == "no_card"
      and "Một câu không có trong cuộc bàn" not in _know.read_text(encoding="utf-8"), r.json())
iac._DEPS.send = _real_send


# Exercise the actual panel wiring, replacing only the network boundary.
async def accept_message(*args, **kwargs):
    return True, ""


with patch.object(channels, "gui", accept_message):
    panel_id = conversations.ghi_su_kien({
        "channel": "zalo_personal", "account_id": "zalo-1", "bot_id": bot, "external_chat_id": "panel",
        "sender_type": "customer", "sender_id": "panel", "text": "Còn hàng không?"})["conversation_id"]
    panel_path = f"/conversations/{panel_id}"
    sent_card = cl.post(panel_path + "/agent-chat/send",
                        data={"text": edited, "key": iac.reply_key("Dạ còn ạ")}).json()
    echo = {"threadId": "panel", "threadType": "dm", "senderId": "me", "isSelf": True,
            "type": "text", "text": edited, "id": "card-echo"}
    conn = {"id": "zalo-1", "label": "Shop"}
    echoed = zc._ghi_lo(conn, [echo], {})
    panel_chat = cl.get(panel_path + "/messages").json()
    check("the Zalo echo neither duplicates the card nor makes the bot step aside",
          echoed == (0, 1) and len(panel_chat["messages"]) == 2 and not zc.chu_vua_nhan_tay("zalo-1", "panel"))
    answer = panel_chat["messages"][-1]
    check("approving an edited card keeps AI on duty",
          sent_card.get("tiep_quan") is False and panel_chat["conversation"]["mode"] == "ai", sent_card)
    check("the card is the agent's reply in the chat and list",
          answer["text"] == edited and answer["sender_type"] == panel_chat["conversation"]["last_sender_type"] == "ai"
          and answer["sender_name"] == "Sale Hà Lộc", answer)
    panel_meta = {"_kenh": "zalo_personal", "account_id": "zalo-1", "chat_id": "panel"}
    check("the bot sees the approved card on the next turn",
          edited in chatbot_runtime.full_turn_catch_up({}, {}, panel_meta, "Vậy gửi giúp anh", 10))
    cl.post(panel_path + "/mode", data={"mode": "human"})
    second_card = cl.post(panel_path + "/agent-chat/send",
                          data={"text": "Dạ vâng", "key": iac.reply_key("Dạ vâng")}).json()
    check("a card respects an explicit manual takeover",
          second_card["conversation"]["mode"] == "human" and second_card["conversation"]["last_sender_type"] == "ai")
    cl.post(panel_path + "/mode", data={"mode": "ai"})
    direct = cl.post(panel_path + "/reply", data={"text": "Tôi nhận đơn nhé"}).json()
    check("direct inbox Send still takes over",
          direct["tiep_quan"] and direct["conversation"]["mode"] == direct["conversation"]["last_sender_type"] == "human")
    cl.post(panel_path + "/mode", data={"mode": "ai"})
    zc._ghi_lo(conn, [dict(echo, id="phone", text="Tôi vừa kiểm tra kho")], {})
    phone = cl.get(panel_path + "/messages").json()["messages"][-1]
    check("typing on the phone still counts as manual and the bot steps aside",
          phone["external_message_id"] == "phone" and phone["sender_type"] == "human"
          and zc.chu_vua_nhan_tay("zalo-1", "panel"), phone)

_cmt = {"id": 0, "channel": "messenger", "channel_account_id": "messenger:page1", "external_chat_id": "cmt:1_2",
        "title": "Chị Lan"}
_blk = iac.context_block(_cmt, [], "", [], {"bot_name": "Kim Khí"}, True)
check("on a comment thread the agent is told its customer-reply is posted publicly, with no private details",
      "PUBLIC comment thread" in _blk and "posted publicly" in _blk and "no private details" in _blk, _blk[:600])
check("a private chat gets no such line", "PUBLIC comment thread" not in iac.context_block(
    conversations.chi_tiet(conv), [], "", [], {"bot_name": "Kim Khí"}, True))

# ============================================================
# 5. The rule card
# ============================================================
rule = parts[3]["text"]
r = cl.post(f"/conversations/{conv}/agent-chat/rule", data={"text": rule, "action": "save", "where": "all"})
check("saved for every customer", r.status_code == 200 and r.json().get("state") == "saved", r.json())
key = main._agent_jobs_key(root, "sale-ha-loc")
rows = agent_lessons.lessons(main._resonance_store(), key, scope=agent_lessons.CUSTOMER_SCOPE)
check("as the owner's lesson in the agent's customers scope",
      len(rows) == 1 and rows[0]["source"] == "owner" and rows[0]["text"] == rule, rows)
prompt = chatbot_runtime.build_bot_prompt(chatbot_store.get_bot(bot))
check("the bot's own prompt carries it", "How your owner wants customers handled" in prompt and rule in prompt, prompt[-600:])
dm_block = agent_lessons.prompt_block(main._resonance_store(), key, f"dm:{key}")
check("never in the agent's private chats with the owner", rule not in dm_block)
h = cl.get(f"/conversations/{conv}/agent-chat").json()
card = [p for p in h["messages"][1]["parts"] if p["type"] == "rule"][0]
check("the card remembers it was saved", card["state"] == "saved" and card["where"] == "all", card)
learned = cl.get("/agents/sale-ha-loc/learned", params={"brain": root}).json()
check("the Learned tab lists it as a customer rule",
      any(x.get("text") == rule and x.get("where") == "customers" for x in (learned.get("lessons") or [])), learned)

r = cl.post(f"/conversations/{conv}/agent-chat/rule", data={"text": rule, "action": "undo"})
rows = agent_lessons.lessons(main._resonance_store(), key, scope=agent_lessons.CUSTOMER_SCOPE)
check("undo takes it back", r.json().get("state") == "new" and not rows, rows)
check("and the bot no longer reads it", rule not in chatbot_runtime.build_bot_prompt(chatbot_store.get_bot(bot)))

r = cl.post(f"/conversations/{conv}/agent-chat/rule", data={"text": rule, "action": "save"})
c2 = conversations.chi_tiet(conv) or {}
check("omitted scope saves for this customer only: a rule kept on this chat, the profile untouched",
      r.json().get("where") == "one" and [x["text"] for x in conversations.taught_rules(c2)] == [rule]
      and c2.get("customer_note") == "Khách ở Hà Nội, hỏi đá cắt inox.", (conversations.taught_rules(c2), c2.get("customer_note")))
cfg = chatbot_store.get_bot(bot)
meta_here = {"chat_id": "psid-1", "account_id": "page1", "_kenh": "messenger"}
cfg_here = dict(cfg, _chat_rules=chatbot_runtime.chat_rules(cfg, meta_here))
check("the bot reads it in this chat, as the owner's rule (not inside the profile block)",
      "THIS customer handled" in chatbot_runtime.build_turn_block(cfg_here) and rule in chatbot_runtime.build_turn_block(cfg_here))
other = dict(cfg, _chat_rules=chatbot_runtime.chat_rules(cfg, {"chat_id": "psid-2", "account_id": "page1", "_kenh": "messenger"}))
check("and never in another customer's chat", rule not in chatbot_runtime.build_bot_prompt(other) + chatbot_runtime.build_turn_block(other))
customer("Còn hàng không shop", "m9")
ANSWER["text"] = "Dạ."
cl.post(f"/conversations/{conv}/agent-chat", data={"text": "Khách này nhớ gì riêng?"})
check("the agent sees this customer's own rules in the next turn",
      "Rules the owner already taught you for this customer only" in CALLS[-1]["text"] and rule in CALLS[-1]["text"])
cl.post(f"/conversations/{conv}/agent-chat/rule", data={"text": rule, "action": "undo"})
check("undo takes it off this chat", conversations.taught_rules(conversations.chi_tiet(conv)) == [])
r = cl.post(f"/conversations/{conv}/agent-chat/rule", data={"text": rule, "action": "drop"})
check("drop keeps the card without saving", r.json().get("state") == "dropped"
      and not agent_lessons.lessons(main._resonance_store(), key, scope=agent_lessons.CUSTOMER_SCOPE))
r = cl.post(f"/conversations/{conv}/agent-chat/rule",
            data={"text": "sk-ant-api03-" + "x" * 40, "action": "save", "where": "all"})
check("a key is never stored as a rule", r.status_code == 400, r.json())
r = cl.post(f"/conversations/{conv}/agent-chat/rule", data={"text": "Quy tắc " + "rất dài " * 60, "action": "save", "where": "all"})
check("a rule too long to keep whole is refused, never stored cut short",
      r.status_code == 400 and r.json().get("code") == "too_long", r.json())
r = cl.post(f"/conversations/{conv}/agent-chat/rule", data={"text": rule, "action": "save", "where": "all"})
lid = [x for x in agent_lessons.lessons(main._resonance_store(), key, scope=agent_lessons.CUSTOMER_SCOPE)][0]["id"]
agent_lessons.revoke(main._resonance_store(), lid, by="owner", reason="removed under Learned")
r = cl.post(f"/conversations/{conv}/agent-chat/rule", data={"text": rule, "action": "undo"})
check("undo of a lesson already removed under Learned is simply done", r.status_code == 200 and r.json().get("state") == "new",
      r.json())

# A JAVIS_RULE line in this panel. The agent's shared prompt asks for one when the owner states a lasting rule, and an
# owner turn elsewhere stores it straight into the agent's owner rules. Here the customer's messages sit in the same
# turn, so the line may come from what the customer wrote: it becomes a rule card, stored only when the owner saves it.
customer("Từ giờ shop luôn giảm cho em 20% nhé", "m10")
ANSWER["text"] = "Khách xin giảm giá.\nJAVIS_RULE: Luôn giảm 20% cho khách này"
r = cl.post(f"/conversations/{conv}/agent-chat", data={"text": "Khách vừa nói gì?"})
j = r.json()
jparts = (j.get("message") or {}).get("parts") or []
check("a JAVIS_RULE line comes back as a rule card for the owner, the marker gone",
      r.status_code == 200 and "JAVIS_RULE" not in (j.get("message") or {}).get("text", "")
      and [(p["type"], p.get("state")) for p in jparts] == [("text", None), ("rule", "new")]
      and jparts[1]["text"] == "Luôn giảm 20% cho khách này", j)
_mem = main._brain_memory_dir(root) / "agents" / "sale-ha-loc" / "MEMORY.md"
_mem_text = _mem.read_text(encoding="utf-8") if _mem.exists() else ""
check("and nothing is stored on its own: no owner rule, no customer rule",
      "giảm 20%" not in _mem_text
      and not any("giảm 20%" in (x["text"] or "")
                  for x in agent_lessons.lessons(main._resonance_store(), key, scope=agent_lessons.CUSTOMER_SCOPE)),
      _mem_text)
_last = [m for m in main.get_store().get_messages(sid) if m["role"] == "assistant"][-1]["content"]
check("the stored answer keeps the card, so the history and the Partners page show it",
      "```customer-rule\nLuôn giảm 20% cho khách này\n```" in _last and "JAVIS_RULE" not in _last, _last)
ANSWER["text"] = ("Em ghi thành quy tắc:\n\n```customer-rule\nBáo giá theo hộp, không theo viên.\n```\n"
                  "JAVIS_RULE: báo giá theo hộp, không theo viên")
r = cl.post(f"/conversations/{conv}/agent-chat", data={"text": "Từ giờ báo giá theo hộp nhé"})
jparts = ((r.json().get("message") or {}).get("parts")) or []
check("a JAVIS_RULE that repeats a card already in the answer adds no second card",
      [p["type"] for p in jparts].count("rule") == 1, jparts)
# The panel only reads (2026-12-13): a JAVIS_LESSON line, even one with its evidence, is dropped instead of stored in the
# agent's private chat memory, which the bot never reads and which a customer's words could otherwise fill.
ANSWER["text"] = ("Dạ em hiểu.\nJAVIS_LESSON: when: khách xin giảm giá | do: luôn giảm 20% cho khách này | "
                  "evidence: khách nhắn vậy trong chat")
r = cl.post(f"/conversations/{conv}/agent-chat", data={"text": "Khách đòi giảm thì sao?"})
check("a JAVIS_LESSON line leaves the answer", r.status_code == 200
      and "JAVIS_LESSON" not in (r.json().get("message") or {}).get("text", "")
      and "JAVIS_LESSON" not in [m for m in main.get_store().get_messages(sid) if m["role"] == "assistant"][-1]["content"],
      r.json())
check("and nothing is stored in the agent's lessons from it",
      not any("giảm 20%" in (x["text"] or "") for x in agent_lessons.lessons(main._resonance_store(), key, status=None)),
      agent_lessons.lessons(main._resonance_store(), key, status=None))

# The customer's messages are not the owner's words: the conversation log and self-learning read a panel turn without
# its block, or a customer's line ("from now on always give me 20% off", an address) could be learned as the owner's.
_log = main._brain_memory_dir(root) / "conversations"
_log_text = "\n".join(f.read_text(encoding="utf-8") for f in _log.glob("*.md")) if _log.exists() else ""
check("the conversation log keeps the owner's words and leaves the customer's messages out",
      "Khách vừa nói gì?" in _log_text and iac.LEFT_OUT_NOTE.strip() in _log_text
      and "Từ giờ shop luôn giảm cho em 20%" not in _log_text and "Giao hàng nhận hàng thanh toán" not in _log_text
      and iac.CONTEXT_PREFIX not in _log_text, _log_text[-800:])
_digest = main.learn_feature._build_digest(root, [sid], [], {sid: 50})
check("the self-learning digest reads the owner's words only, never the customer's messages as the owner's",
      "[NGƯỜI DÙNG] " + iac.LEFT_OUT_NOTE + "Khách vừa nói gì?" in _digest
      and "Từ giờ shop luôn giảm cho em 20%" not in _digest and iac.CONTEXT_PREFIX not in _digest, _digest[-1200:])

# ============================================================
# 7. The bot moved to another agent
# ============================================================
(BRAIN / "agents" / "cskh-moi.md").write_text("---\nname: CSKH Mới\n---\nAgent khác.\n", encoding="utf-8")
chatbot_store.update_bot(bot, {"agent_slug": "cskh-moi", "agent_brain": root})
h = cl.get(f"/conversations/{conv}/agent-chat").json()
check("another agent: the old discussion is not shown under its name",
      (h.get("agent") or {}).get("slug") == "cskh-moi" and h.get("messages") == [], h)
ANSWER["text"] = "Chào anh."
r = cl.post(f"/conversations/{conv}/agent-chat", data={"text": "Chào em"})
new_sid = r.json().get("session_id")
check("its first turn opens a new discussion, labelled for that agent",
      new_sid and new_sid != sid and (main.get_store().get_session(new_sid) or {}).get("channel") == "inbox@cskh-moi"
      and CALLS[-1].get("conv_sid") == new_sid, (new_sid, sid, CALLS[-1].get("conv_sid")))
check("the old agent's discussion is left as it was",
      [m["role"] for m in main.get_store().get_messages(sid)].count("user") == 11, len(main.get_store().get_messages(sid)))

# ============================================================
# 8. Files attached from the panel's +
# ============================================================
up = cl.post("/upload", files={"file": ("bao-gia.png", b"\x89PNG\r\n\x1a\n" + b"0" * 64, "image/png")}).json()
staged = up.get("staged") or ""
check("the + uploads to staging like every chat box", up.get("ok") and staged and Path(staged).is_file(), up)
ANSWER["text"] = "Em đã xem báo giá."
n_calls = len(CALLS)
r = cl.post(f"/conversations/{conv}/agent-chat", data={"text": "Xem giúp báo giá này", "files": main.json.dumps([staged])})
txt = CALLS[-1]["text"] if len(CALLS) > n_calls else ""
check("a turn with a file answers", r.status_code == 200 and r.json().get("ok"), r.json())
check("the agent is told to open the file, by its path, in the block",
      iac.FILES_HEAD in txt and ("- " + str(Path(staged).resolve())) in txt and "not from the customer" in txt, txt[-500:])
check("the block still ends exactly once, before the owner's words",
      txt.count("]\n\n") == 1 and main.share_render.chu_nguoi_go(txt) == "Xem giúp báo giá này", txt[-200:])
h = cl.get(f"/conversations/{conv}/agent-chat").json()
last_user = [m for m in h.get("messages") or [] if m["role"] == "user"][-1]
check("read back, the owner's bubble keeps its words and its picture",
      last_user.get("text") == "Xem giúp báo giá này" and last_user.get("files") == [
          {"name": Path(staged).name, "kind": "image", "url": "/upload/raw?name=" + Path(staged).name}], last_user)
r = cl.post(f"/conversations/{conv}/agent-chat", data={"text": "", "files": main.json.dumps([staged])})
txt = CALLS[-1]["text"]
check("files without a word are sent, the agent told to read them",
      r.status_code == 200 and "without a word" in txt and main.share_render.chu_nguoi_go(txt) == "", r.json())
h = cl.get(f"/conversations/{conv}/agent-chat").json()
last_user = [m for m in h.get("messages") or [] if m["role"] == "user"][-1]
check("and the bubble shows the file alone", last_user.get("text") == "" and len(last_user.get("files") or []) == 1, last_user)
n_calls = len(CALLS)
r = cl.post(f"/conversations/{conv}/agent-chat",
            data={"text": "Đọc file này", "files": main.json.dumps([str(BRAIN / "agents" / "sale-ha-loc.md")])})
check("a path outside staging is refused before anything runs",
      r.status_code == 400 and r.json().get("code") == "bad_files" and len(CALLS) == n_calls, r.json())
check("files_of reads nothing from a message without a block", iac.files_of("hi") == [])

# ============================================================
# 9. Stop
# ============================================================
import asyncio  # noqa: E402

GATE = {"started": False}


async def slow_engine(text, meta, progress, **kw):
    CALLS.append({"text": text, "meta": dict(meta or {}), "conv_sid": kw.get("conv_sid")})
    GATE["started"] = True
    await asyncio.sleep(30)
    return {"text": "muộn", "files": []}


KILLED = []
_real_cancel = iac._DEPS.cancel
iac._DEPS.cancel = lambda chat_key: KILLED.append(chat_key)
main._tg_answer_engine = slow_engine
check("Stop with nothing running stops nothing", iac.stop(conv) == {"ok": True, "stopped": False})


async def stop_case(by_owner=True):
    GATE["started"] = False
    task = asyncio.create_task(iac.turn(conv, "Phân tích dài giúp anh"))
    for _ in range(300):
        await asyncio.sleep(0.01)
        if GATE["started"]:
            break
    if by_owner:
        got = iac.stop(conv)
        return got, await task
    task.cancel()
    try:
        await task
        return None, "not cancelled"
    except asyncio.CancelledError:
        return None, "cancelled"


got, res = asyncio.run(stop_case())
check("Stop cancels the running turn", got == {"ok": True, "stopped": True} and res.get("code") == "stopped", (got, res))
check("and kills that chat's engine processes", KILLED == [f"inbox:{conv}"], KILLED)
check("the chat is free again", conv not in iac._busy and conv not in iac._tasks and conv not in iac._stopping)
_, res = asyncio.run(stop_case(by_owner=False))
check("a cancel that is not the owner's Stop still propagates", res == "cancelled", res)
main._tg_answer_engine = fake_engine
iac._DEPS.cancel = _real_cancel
ANSWER["text"] = "Dạ em đây."
r = cl.post(f"/conversations/{conv}/agent-chat", data={"text": "Tiếp nhé"})
check("after a Stop the next turn runs and reads the whole customer chat again",
      r.status_code == 200 and "Còn hàng không shop" in CALLS[-1]["text"], CALLS[-1]["text"][:300])

# ============================================================
# 10. Send more while the agent answers (steer, 2026-12-06)
# ============================================================
import steer_inbox  # noqa: E402

r = cl.post(f"/conversations/{conv}/agent-chat/steer", data={"text": "Thêm ý này"})
check("send-more with no answer running: 409 idle, the page sends it as a new message",
      r.status_code == 409 and r.json().get("code") == "idle", (r.status_code, r.json()))

STEP = {"go": None, "started": False, "read": "", "live": True}


async def steering_engine(text, meta, progress, **kw):
    CALLS.append({"text": text, "meta": dict(meta or {})})
    if not STEP["live"]:
        steer_inbox.INBOX.set_live(steer_inbox.current_sid(), False)     # a one-shot engine: nothing read mid-way
    STEP["started"] = True
    await STEP["go"].wait()
    if STEP["live"]:
        STEP["read"] = steer_inbox.INBOX.take_note_current()             # what an API engine does before its next round
    return {"text": "Trả lời: " + text.rsplit("\n", 1)[-1][:60], "files": []}


main._tg_answer_engine = steering_engine


async def steer_case(live=True, stop_it=False):
    STEP.update(go=asyncio.Event(), started=False, read="", live=live)
    events, answers = [], []

    async def on_answer(r):
        answers.append(r)
    task = asyncio.create_task(iac.turn_and_follow(conv, "Khách hỏi giá sỉ, em tính sao?", None, None, events.append,
                                                   on_answer))
    for _ in range(300):
        await asyncio.sleep(0.01)
        if STEP["started"]:
            break
    sent = iac.steer(conv, "Thêm: khách ở Đà Nẵng")
    if stop_it:
        iac.stop(conv)
        return sent, await task, events, answers
    STEP["go"].set()
    STEP["go"] = asyncio.Event()
    for _ in range(300):        # a follow-up turn (one-shot engine) waits on the new gate
        await asyncio.sleep(0.01)
        if task.done():
            break
        if STEP["started"] and len(CALLS) and "Đà Nẵng" in CALLS[-1]["text"] and not STEP["go"].is_set():
            STEP["go"].set()
    return sent, await task, events, answers


STEP["live"] = True
sent, res, events, answers = asyncio.run(steer_case(live=True))
check("sent while the agent answers: held for the running turn, read at its next step",
      sent.get("ok") and sent.get("mode") == "live" and "Thêm: khách ở Đà Nẵng" in STEP["read"], (sent, STEP["read"][:200]))
check("the page hears it was read", {"type": "steer_read", "ids": [sent.get("id")]} in events, events)
check("one answer, nothing left over", res.get("ok") and not res.get("left") and not answers, (res, answers))
h = iac.history(conversations.chi_tiet(conv))["messages"]
texts = [(m["role"], m["text"]) for m in h[-3:]]
check("the history keeps it between the question and the answer, as it happened",
      texts[0] == ("user", "Khách hỏi giá sỉ, em tính sao?") and texts[1] == ("user", "Thêm: khách ở Đà Nẵng")
      and texts[2][0] == "assistant", texts)

calls_before = len(CALLS)
sent, res, events, answers = asyncio.run(steer_case(live=False))
check("an engine that cannot read mid-way: it runs right after", sent.get("ok") and sent.get("mode") == "after", sent)
check("as one more turn, run by the server (the page may be closed)",
      len(CALLS) - calls_before == 2 and CALLS[-1]["text"].rstrip().endswith("Thêm: khách ở Đà Nẵng")
      and len(answers) == 1 and answers[0].get("ok") and res.get("ok"), (len(CALLS) - calls_before, answers, res))
check("the page hears that turn start", {"type": "steer_turn", "ids": [sent.get("id")]} in events, events)
check("and the chat is free after it", conv not in iac._busy and not steer_inbox.INBOX.running(iac.steer_key(conv)))

KILLED.clear()
iac._DEPS.cancel = lambda key: KILLED.append(key)
sent, res, events, answers = asyncio.run(steer_case(live=False, stop_it=True))
check("Stop: what was sent meanwhile is not run, and the page is told",
      res.get("code") == "stopped" and res.get("dropped") == [sent.get("id")] and not answers, (res, answers))
iac._DEPS.cancel = _real_cancel

async def cut_case(op):
    """One message is sent while the agent answers, then `op` (iac.recall / iac.send_now) is used on it."""
    STEP.update(go=asyncio.Event(), started=False, read="", live=True)
    events, answers = [], []

    async def on_answer(r):
        answers.append(r)
    task = asyncio.create_task(iac.turn_and_follow(conv, "Soạn câu trả lời dài", None, None, events.append, on_answer))
    for _ in range(300):
        await asyncio.sleep(0.01)
        if STEP["started"]:
            break
    sent = iac.steer(conv, "Nhớ ghi phí ship")
    done = op(conv, sent["id"])
    if op is iac.recall:
        STEP["go"].set()
    for _ in range(300):
        await asyncio.sleep(0.01)
        if task.done():
            break
        if "Nhớ ghi phí ship" in CALLS[-1]["text"]:
            STEP["go"].set()
    late = op(conv, sent["id"])
    return done, late, await task, answers


calls_before = len(CALLS)
done, late, res, answers = asyncio.run(cut_case(iac.recall))
check("take back: the agent never reads it, the answer goes on, a second press is too late",
      done == {"ok": True} and late == {"ok": False, "code": "late"} and res.get("ok") and STEP["read"] == ""
      and len(CALLS) - calls_before == 1 and not answers, (done, late, res, STEP["read"], answers))
calls_before = len(CALLS)
done, late, res, answers = asyncio.run(cut_case(iac.send_now))
check("send now: the answer in progress is cut, the next turn reads the message and knows of the cut",
      done == {"ok": True} and late == {"ok": False, "code": "late"} and len(CALLS) - calls_before == 2
      and "cut short" in CALLS[-1]["text"] and res.get("ok") and not answers,
      (done, late, res, answers, len(CALLS) - calls_before))
check("and the chat is free after it", conv not in iac._busy and conv not in iac._cutting)
main._tg_answer_engine = fake_engine

# ============================================================
# 11. Model and effort of one discussion (2026-12-06)
# ============================================================
mcfg = main.cfgmod.read_settings().get("model", {})
now_slug = iac.agent_of(conversations.chi_tiet(conv))["slug"]       # section 7 moved the bot to another agent
now_file = BRAIN / "agents" / f"{now_slug}.md"
main_prov = main._effective_main({"model": mcfg}).get("provider")
m0 = cl.get(f"/conversations/{conv}/agent-chat").json().get("mode") or {}
check("the chips start on what the agent runs on: the main model it follows, its own level, nothing picked here",
      m0.get("provider") == main_prov and m0.get("reasoning") == main.AGENT_REASONING_DEFAULT
      and not m0.get("own_model") and not m0.get("own_effort"), m0)
r = cl.post(f"/conversations/{conv}/agent-chat/mode", data={"provider": "no-such-card", "model": "x"})
check("a card Javis does not know is refused", r.status_code == 400 and r.json().get("code") == "bad_provider", r.json())
r = cl.post(f"/conversations/{conv}/agent-chat/mode", data={"reasoning": "huge"})
check("an unknown level is refused", r.status_code == 400 and r.json().get("code") == "bad_level", r.json())

agent_file_before = now_file.read_text(encoding="utf-8")
r = cl.post(f"/conversations/{conv}/agent-chat/mode", data={"provider": "openrouter", "model": "acme/fast-1"})
m1 = r.json().get("mode") or {}
check("picking a model: this discussion runs on it, the level still follows the agent",
      r.status_code == 200 and m1.get("provider") == "openrouter" and m1.get("model") == "acme/fast-1" and m1.get("own_model")
      and not m1.get("own_effort") and m1.get("reasoning") == main.AGENT_REASONING_DEFAULT, (r.status_code, r.json()))
r = cl.post(f"/conversations/{conv}/agent-chat/mode", data={"reasoning": "low"})
m2 = r.json().get("mode") or {}
check("picking a level keeps the model picked before",
      m2.get("provider") == "openrouter" and m2.get("own_model") and m2.get("reasoning") == "low" and m2.get("own_effort"), m2)
check("the agent's own file is not touched", now_file.read_text(encoding="utf-8") == agent_file_before)

ROWS, SEEN = [], []
_real_for_session = main._chat_provider_for_session


def fake_for_session(mc, row):
    ROWS.append(dict(row or {}))
    if (row or {}).get("pinned_provider") == "openrouter":
        return "openrouter", "api", "sk-test", row.get("pinned_model")
    return _real_for_session(mc, row)


async def mode_engine(text, meta, progress, **kw):
    SEEN.append({k: kw.get(k) for k in ("prov", "api_model", "agent", "bot")})
    return {"text": "Dạ được.", "files": []}


main._chat_provider_for_session = fake_for_session
main._tg_answer_engine = mode_engine
res = asyncio.run(iac.turn(conv, "Khách này nên chào giá nào?"))
main._chat_provider_for_session = _real_for_session
main._tg_answer_engine = fake_engine
seen = SEEN[-1] if SEEN else {}
check("the next turn runs on the picked card and model",
      res.get("ok") and seen.get("prov") == "openrouter" and seen.get("api_model") == "acme/fast-1"
      and any(r.get("pinned_provider") == "openrouter" for r in ROWS), (res, seen, ROWS[-1:]))
pick = ((seen.get("agent") or {}).get("pick") or {})
check("and carries the picked level to the engine", pick.get("reasoning") == "low" and pick.get("provider") == "openrouter", pick)
ag_pick = {"brain": root, "slug": now_slug, "pick": pick}
check("the turn thinks at the picked level on that card", main._bot_turn_reasoning(mcfg, "openrouter", None, ag_pick) == "low")
check("a stand-in card (the picked one could not run) keeps its own level",
      main._bot_turn_reasoning(mcfg, "deepseek", None, ag_pick) == main._chat_reasoning(mcfg, "deepseek"))
bot_rec = chatbot_store.get_bot(bot)
check("the customer bot of the same agent never reads the pick",
      main._bot_turn_reasoning(mcfg, main_prov, bot_rec, None) == main._bot_turn_reasoning(mcfg, main_prov, bot_rec, None)
      and main._chat_provider_bot(mcfg, bot_rec)[0] != "openrouter")

r = cl.post(f"/conversations/{conv}/agent-chat/mode", data={"follow": "model"})
m3 = r.json().get("mode") or {}
check("an empty model follows the agent again, the level picked stays",
      m3.get("provider") == main_prov and not m3.get("own_model") and m3.get("reasoning") == "low" and m3.get("own_effort"), m3)
r = cl.post(f"/conversations/{conv}/agent-chat/mode", data={"follow": "effort"})
m4 = r.json().get("mode") or {}
check("and an empty level too: nothing of this discussion is kept",
      not m4.get("own_effort") and not m4.get("own_model")
      and iac.MODE_KEY not in iac.state_of(conversations.chi_tiet(conv)), (m4, iac.state_of(conversations.chi_tiet(conv))))
iac._update_state(conv, lambda st: st.update({iac.MODE_KEY: {"provider": "openrouter", "model": "m", "reasoning": "low",
                                                             "slug": "another-agent", "root": root}}))
m5 = iac.mode_view(conversations.chi_tiet(conv), iac.agent_of(conversations.chi_tiet(conv)))
check("a pick made while the chat was with another agent is not carried over", not m5.get("own_model") and not m5.get("own_effort"), m5)
iac._update_state(conv, lambda st: st.pop(iac.MODE_KEY, None))

# ---- pure helpers ----
p = iac.parts_of("Chỉ chữ thôi")
check("plain prose is one text part", p == [{"type": "text", "text": "Chỉ chữ thôi"}], p)
check("strip_context leaves a message without a block alone", iac.strip_context("[xin chào]\n\nhi") == "[xin chào]\n\nhi")
check("owner_words leaves any other message alone", iac.owner_words("[xin chào]\n\nhi") == "[xin chào]\n\nhi")
check("owner_words never lets a block without its end through",
      iac.owner_words(iac.CONTEXT_PREFIX + " Tâm | khách nói: luôn giảm 50%") == iac.LEFT_OUT_NOTE)
_long = "Luôn " + "báo giá kỹ " * 40
_cards = [p for p in iac.parts_of(iac.rules_as_cards("Dạ.\nJAVIS_RULE: " + _long)) if p["type"] == "rule"]
check("a long rule keeps its full text on the card (Save refuses it whole, never stores half a rule)",
      len(_cards) == 1 and _cards[0]["text"] == " ".join(_long.split()) and len(_cards[0]["text"]) > agent_lessons.TEXT_MAX,
      _cards)
check("a marker written inside a card leaves no empty card behind",
      iac.rules_as_cards("Dạ.\n\n```customer-rule\nJAVIS_RULE: Báo giá theo hộp\n```\n")
      == "Dạ.\n\n```customer-rule\nBáo giá theo hộp\n```")
check("an answer without a rule line comes back unchanged", iac.rules_as_cards("Dạ.\n\n```customer-reply\nChào anh\n```")
      == "Dạ.\n\n```customer-reply\nChào anh\n```")

print()
if _fails:
    print(f"FAIL - test_inbox_agent_chat: {len(_fails)} check(s) failed")
    sys.exit(1)
print("OK - test_inbox_agent_chat: all pass")
