"""A send to another chat tells the model sent, failed or unknown, and the bot says only that (issue #2164).

    python tests/run.py send_receipt      (no network: fake MCP, fake engine)

Report: a customer bot told the customer the details "were not passed on successfully", but nothing showed a send had
failed; the same send from the owner's chat went through. Guarded here:
  1. `send_receipt.outcome`: a message id or a success flag is `sent`; an error or `success: false` is `failed` with its
     reason; a timeout is `unknown` (the message may have gone out); a result that proves nothing is `unknown`.
  2. Through the hub (`mcp_hub._guard` + `add_send_receipts`): a model reading a Zalo send's result gets the DELIVERY
     line under it; an internal caller gets the tool's own result; a read tool and "typing..." get no line. A plugin
     tool that sends (`plugins_host._make_call`) gets the line too.
  3. A bot at "Can write" or "Full power" has the rule in its prompt: report a failure only after `failed`, a success
     only after `sent`. A bot without send tools does not.
  4. A bot turn that passed something on stores each outcome on its reply in the inbox, for the owner to see.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-send-receipt-")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import chatbot_runtime  # noqa: E402
import chatbot_store  # noqa: E402
import conversations  # noqa: E402
import mcp_client  # noqa: E402
import mcp_hub  # noqa: E402
import plugins_host  # noqa: E402
import send_receipt  # noqa: E402
import tool_result_shaper  # noqa: E402
import turn_context  # noqa: E402

fails = []


def check(name, cond, more=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(more)[:400] + "]") if more and not cond else ""))
    if not cond:
        fails.append(name)


# ============================================================
# 1. The outcome of one send
# ============================================================
o = send_receipt.outcome('{"success": true, "messageId": "8567678366792"}')
check("a message id is a sent message", o["status"] == "sent" and o["message_id"] == "8567678366792", o)
o = send_receipt.outcome('{"ok": true, "result": {"message_id": 42}}')
check("a nested message id (Telegram) is a sent message", o["status"] == "sent" and o["message_id"] == "42", o)
o = send_receipt.outcome('{"success": false, "error": "Người nhận đã chặn tin nhắn"}')
check("success: false is a failure with the tool's reason", o["status"] == "failed" and "chặn" in o["reason"], o)
o = send_receipt.outcome("ERROR: Zalo refused the message")
check("an error is a failure with its reason", o["status"] == "failed" and o["reason"] == "Zalo refused the message", o)
o = send_receipt.outcome("ERROR: gọi tool lỗi: TimeoutError: tool không phản hồi sau 120s")
check("a timeout is unknown, never a failure", o["status"] == "unknown", o)
o = send_receipt.outcome('{"success": false, "error": "Request timed out"}')
check("a timeout the tool reports is unknown too", o["status"] == "unknown", o)
o = send_receipt.outcome('{"success": true, "messageId": ""}')
check("success without the message id Zalo gives is not a sent message", o["status"] == "failed", o)
o = send_receipt.outcome("Message queued")
check("a result that proves nothing is unknown", o["status"] == "unknown", o)
check("the lines say what happened", send_receipt.line({"status": "sent", "message_id": "9"}) == "DELIVERY: sent - message id 9."
      and send_receipt.line({"status": "failed", "reason": "blocked"}).startswith("DELIVERY: failed - blocked.")
      and "do not report it as failed" in send_receipt.line({"status": "unknown", "reason": "timeout"}))
check("send tools are known by the words of their name",
      all(send_receipt.is_send_tool(n) for n in ("zalo_send_message", "zalo_send_image", "send_email", "sendMessage",
                                                  "forward_message"))
      and not any(send_receipt.is_send_tool(n) for n in ("zalo_send_typing", "zalo_get_history", "sender_info",
                                                          "zalo_list_threads")))

# ============================================================
# 2. Through the hub and the plugin host
# ============================================================
CONN = {"id": "zalo-1", "label": "Shop", "connector_id": "zalo", "perm": "full"}
RESULT = {"v": '{"success": true, "messageId": "8567678366792"}'}


async def fake_call_route(route, fn, args):
    return RESULT["v"]


mcp_client.call_route = fake_call_route


def hub_route():
    route = {
        "zalo__zalo_send_message": {"call": mcp_hub._guard({"conn": dict(CONN), "tool": "zalo_send_message",
                                                            "spec": {"key": "zalo-1"}}, "zalo__zalo_send_message", "full"),
                                    "conn": dict(CONN), "tool": "zalo_send_message", "effect": "danger"},
        "zalo__zalo_get_history": {"call": fake_read, "conn": dict(CONN), "tool": "zalo_get_history", "effect": "read"},
        "zalo__zalo_send_typing": {"call": fake_read, "conn": dict(CONN), "tool": "zalo_send_typing", "effect": "write"},
    }
    return mcp_hub.add_send_receipts(route)


async def fake_read(args):
    return '{"messages": []}'


def model_call(route, fn, args):
    async def run():
        with tool_result_shaper.for_model():
            return await route[fn]["call"](args)
    return asyncio.run(run())


route = hub_route()
args = {"threadId": "staff-1", "threadType": 0, "text": "Khách Lan 0901 cần gọi lại"}
res = model_call(route, "zalo__zalo_send_message", args)
check("a model reading a Zalo send gets the tool's result and the DELIVERY line",
      res.startswith('{"success": true') and res.endswith("DELIVERY: sent - message id 8567678366792."), res)
RESULT["v"] = "ERROR: Zalo refused the message"
res = model_call(route, "zalo__zalo_send_message", args)
check("a refused send still starts with ERROR and says failed",
      res.startswith("ERROR:") and "DELIVERY: failed - Zalo refused the message. Nothing was delivered." in res, res)
RESULT["v"] = "ERROR: gọi tool lỗi: ReadTimeout: "
res = model_call(route, "zalo__zalo_send_message", args)
check("a send that timed out says unknown", "DELIVERY: unknown" in res, res)
RESULT["v"] = '{"success": true, "messageId": "1"}'
internal = asyncio.run(route["zalo__zalo_send_message"]["call"](args))
check("an internal caller gets the tool's own result", internal == RESULT["v"], internal)
check("a read tool and typing get no line",
      "DELIVERY" not in model_call(route, "zalo__zalo_get_history", {})
      and "DELIVERY" not in model_call(route, "zalo__zalo_send_typing", {"threadId": "x"}))


def send_image(args, ctx):
    return {"success": False, "error": "file not found"}


plugin_route = {"zalo_send_image": {"call": plugins_host._make_call(
    {"name": "zalo_send_image", "handler": send_image, "min_mode": "full"}, None, "full"),
    "source_type": "plugin", "effect": "danger"}}
mcp_hub.add_send_receipts(plugin_route)
res = model_call(plugin_route, "zalo_send_image", {"threadId": "staff-1", "paths": ["a.png"]})
check("a plugin tool that sends says failed with its reason", "DELIVERY: failed - file not found." in res, res)

# ============================================================
# 3. The rule in the bot's prompt
# ============================================================
BRAIN = Path(tempfile.mkdtemp(prefix="brain-send-receipt-"))
ROUTE = {"r": hub_route()}


async def bot_engine(text, meta, progress, channel=None, bot=None):
    # As main._tg_answer does: the turn names the bot and the chat, then the model calls a send tool.
    turn = turn_context.from_meta(channel, meta, la_chu=False)
    turn["bot_id"] = str(bot["id"])
    tok = turn_context.bind(turn)
    try:
        RESULT["v"] = '{"success": true, "messageId": "8567678366792"}'
        model_call_inline = ROUTE["r"]["zalo__zalo_send_message"]["call"]
        with tool_result_shaper.for_model():
            await model_call_inline({"threadId": "staff-1", "threadType": 0, "text": "Khách Lan cần gọi lại"})
            RESULT["v"] = "ERROR: Zalo refused the message"
            await model_call_inline({"threadId": "staff-2", "threadType": 0, "text": "Khách Lan cần gọi lại"})
    finally:
        turn_context.reset(tok)
    return {"text": BOT_REPLY["v"], "files": []}


BOT_REPLY = {"v": "Dạ em đã chuyển thông tin cho bộ phận chăm sóc ạ."}


chatbot_runtime.wire(answer=bot_engine, brain_root=lambda b: str(BRAIN),
                     read_agent=lambda br, slug: ({"name": "Vân Anh", "role": "CSKH"}, "Trả lời ngắn."),
                     session_probe=lambda key: ("sid", 0), session_undo=lambda key, keep: None)
for level, wanted in (("full", True), ("auto", True), ("read_docs", False), ("suggest", False)):
    prompt = chatbot_runtime.build_bot_prompt({"name": "Vân Anh", "muc_quyen": level, "agent": {"slug": "cskh"}})
    check(f"the send rule is in the prompt at '{level}': {wanted}", ("DELIVERY: failed" in prompt) == wanted, prompt[-600:])

# ============================================================
# 4. The outcome on the bot's reply in the inbox
# ============================================================
bid, err = chatbot_store.create_bot({"name": "Vân Anh", "agent_slug": "cskh", "brain": "b", "muc_quyen": "suggest",
                                     "audience": "all", "xac_nhan_rui_ro": True})
check("(setup) bot created", bool(bid) and not err, err)
answer = chatbot_runtime._make_answer_fn(bid)
meta = {"chat_id": "cust-1", "chat_type": "private", "user_id": "cust-1", "user_name": "Lan", "message_id": "m1",
        "account_id": "zl-1", "platform": "zalo_personal", "_kenh": "zalo_personal"}
before = time.time()
r = asyncio.run(answer("Em chuyển giúp chị số này cho bên chăm sóc nhé", meta))
check("the reply goes out", "đã chuyển" in (r.get("text") or ""), r)
rows = [x for x in conversations.tin_gan_day("zalo_personal", "zl-1", "cust-1", 10) if x.get("sender_type") == "ai"]
sends = (json.loads(rows[-1].get("metadata_json") or "{}").get("sends") if rows else None) or []
check("the reply in the inbox carries what was passed on and how",
      [(s["status"], s["to"], s["message_id"]) for s in sends] == [("sent", "staff-1", "8567678366792"),
                                                                    ("failed", "staff-2", "")]
      and sends[1]["reason"] == "Zalo refused the message", sends)
check("...and the record is used once", send_receipt.take(bid, "cust-1", before) == [])

# A hand-off that ends silently (the bot passes the message on and leaves it to the owner, or stays quiet): no bot
# message, so the outcomes go on the customer's message it answered, and the record is used up all the same.
for chat, reply in (("cust-2", "<!-- JAVIS_NEED_HUMAN: Khách Lan cần gọi lại -->"), ("cust-3", "[IM_LANG]")):
    BOT_REPLY["v"] = reply
    m = dict(meta, chat_id=chat, user_id=chat, message_id="m-" + chat)
    before = time.time()
    r = asyncio.run(answer("Em chuyển giúp chị số này cho bên chăm sóc nhé", m))
    msgs = conversations.tin_gan_day("zalo_personal", "zl-1", chat, 10)
    cust = [x for x in msgs if x.get("sender_type") == "customer"]
    sends = (json.loads(cust[-1].get("metadata_json") or "{}").get("sends") if cust else None) or []
    check(f"silent turn ({reply[:12]}): nothing sent, no bot message",
          r.get("im_lang") is True and not [x for x in msgs if x.get("sender_type") == "ai"], (r, msgs))
    check(f"silent turn ({reply[:12]}): the customer's message carries what was passed on",
          [(s["status"], s["to"]) for s in sends] == [("sent", "staff-1"), ("failed", "staff-2")], sends)
    check(f"silent turn ({reply[:12]}): the record is used once", send_receipt.take(bid, chat, before) == [])
BOT_REPLY["v"] = "Dạ em đã chuyển thông tin cho bộ phận chăm sóc ạ."

js = (ROOT / "dashboard" / "conversations.js").read_text(encoding="utf-8")
check("the inbox draws the outcomes", "metadata.sends" in js and "SEND_OUTCOME" in js)
check("...on any message that carries them, not only the bot's", 'sender_type === "ai" && t.metadata && t.metadata.sends'
      not in js)
for lang in ("vi", "en"):
    keys = json.loads((ROOT / "dashboard" / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))
    check(f"the outcome texts exist in {lang}", all(k in keys for k in ("ht.send_sent", "ht.send_failed", "ht.send_unknown")))

print("\nALL PASS" if not fails else f"\nFAILED ({len(fails)})")
sys.exit(1 if fails else 0)
