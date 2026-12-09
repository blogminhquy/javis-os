"""The bot's own model says when a person must step in (issue #2167).

    python tests/run.py bot_need_human      (no network, fake engine and bell)

A bot turn used to count as stuck (the "Bot bí" tab, the "needs a human" bell) only when the reply held one of the
fixed phrases in `_DAU_BI`. An Agent worded "Mình sẽ gửi cho quản lý" matched none, so the tab stayed empty and the
bell silent. Now the model adds `<!-- JAVIS_NEED_HUMAN: <message to the owner> -->`. Checks:
  1. `bot_need_human.pick`: the marker at the end, alone, in the middle, malformed (unclosed, no opener, `->`), none;
  2. every bot prompt carries the instruction, on every channel;
  3. a turn with the marker: the customer, the inbox and the log never see it, the turn is listed under "Bot bí",
     the bell rings at once with the model's own message;
  4. a reply that is only the marker sends nothing and still rings;
  5. the phrase list still works as the fallback; a custom wording without the marker is not flagged;
  6. "Thử bot" and the owner's draft never show the marker;
  7. the same through the engine's real packaging (`main._bot_ket`, `main._tg_buttons`), which strips every JAVIS_*
     block from the text before the runtime reads it.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import sys
import tempfile
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-need-human-")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import bot_need_human  # noqa: E402
import chatbot_log  # noqa: E402
import chatbot_runtime  # noqa: E402
import chatbot_store  # noqa: E402
import conversations  # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(detail) + "]") if detail and not cond else ""))
    if not cond:
        _fails.append(name)


def leaks(s):
    return "JAVIS" in str(s).upper() or "NEED_HUMAN" in str(s).upper() or "<!--" in str(s) or "-->" in str(s)


# ---- 1. pick ------------------------------------------------------------------------------------------
pick = bot_need_human.pick
t, n = pick("Dạ mình sẽ gửi cho quản lý ạ.\n<!-- JAVIS_NEED_HUMAN: Chị Hoa cần hoàn tiền đơn 123, đã báo chuyển quản lý -->")
check("end: the reply stays, the marker goes", t == "Dạ mình sẽ gửi cho quản lý ạ.", t)
check("end: the owner's message is kept", n == "Chị Hoa cần hoàn tiền đơn 123, đã báo chuyển quản lý", n)
t, n = pick("<!-- JAVIS_NEED_HUMAN: Khách đòi gặp người thật -->")
check("only the marker: nothing left for the customer", t == "" and n == "Khách đòi gặp người thật", (t, n))
t, n = pick("Dạ size M ạ.\n<!-- JAVIS_NEED_HUMAN: khách muốn đổi M -> L, cần kho xác nhận -->\nAnh chị chờ em xíu nhé.")
check("middle: both sides stay, the marker goes", t.startswith("Dạ size M ạ.") and t.endswith("chờ em xíu nhé.")
      and not leaks(t), t)
check("middle: an arrow inside the message does not end it", n == "khách muốn đổi M -> L, cần kho xác nhận", n)
for bad in ("Dạ em ghi nhận ạ.\n<!-- JAVIS_NEED_HUMAN: khách cần đổi hàng",
            "Dạ em ghi nhận ạ. JAVIS_NEED_HUMAN: khách cần đổi hàng",
            "Dạ em ghi nhận ạ.\n<!-- javis need human khách cần đổi hàng ->",
            "Dạ em ghi nhận ạ.\n`<!-- JAVIS-NEED-HUMAN: khách cần đổi hàng -->`",
            "Dạ em ghi nhận ạ.\n<!--JAVIS_NEED_HUMAN:khách cần đổi hàng\n-->"):
    t, n = pick(bad)
    check(f"malformed never leaks: {bad[19:50]!r}", t == "Dạ em ghi nhận ạ." and not leaks(t), t)
    check(f"malformed still flags the turn: {bad[19:50]!r}", n is not None and "đổi hàng" in n, n)
t, n = pick("Dạ em ghi nhận ạ.\n<!-- JAVIS_NEED_HUMAN -->")
check("a marker without a message: flagged with an empty message", t == "Dạ em ghi nhận ạ." and n == "", (t, n))
check("no marker: untouched, not flagged", pick("Dạ giá 500k ạ.") == ("Dạ giá 500k ạ.", None))
check("the owner's message is capped", len(pick("<!-- JAVIS_NEED_HUMAN: " + "x" * 5000 + " -->")[1])
      == bot_need_human.NOTE_MAX)

# ---- 2. the prompt --------------------------------------------------------------------------------------
BELL = []
REPLY = {"v": ""}


async def _engine(text, meta, progress, *, channel="", bot=None, **kw):
    return {"text": REPLY["v"], "files": []}


BRAIN = Path(tempfile.mkdtemp(prefix="brain-need-human-"))
chatbot_runtime.wire(answer=_engine, brain_root=lambda b: str(BRAIN),
                     read_agent=lambda br, slug: ({"name": "Lan", "role": "Bán hàng"}, "Trả lời ngắn."),
                     session_probe=lambda key: ("sid", 0), session_undo=lambda key, keep: None,
                     notify=lambda text, channel="": BELL.append(text))
bid, err = chatbot_store.create_bot({"name": "Lan", "agent_slug": "lan", "brain": "b", "muc_quyen": "suggest"})
check("(setup) bot created", bool(bid) and not err, err)
cfg = chatbot_store.get_bot(bid)
for kenh in ("telegram", "zalo_personal", "messenger", "zalo_bot", "api"):
    p = chatbot_runtime.build_bot_prompt(dict(cfg, _kenh_luot=kenh))
    check(f"prompt ({kenh}): the model is told how to ask for a person", "<!-- JAVIS_NEED_HUMAN:" in p)
check("prompt: the instruction is English", "When a person must step in" in bot_need_human.PROMPT_HINT)

# ---- 3. a turn with the marker -------------------------------------------------------------------------
answer = chatbot_runtime._make_answer_fn(bid)


def meta(chat="u1", name="Chị Hoa"):
    return {"chat_id": chat, "chat_type": "private", "user_id": chat, "user_name": name, "message_id": "",
            "platform": "telegram", "_kenh": "telegram"}


def inbox(chat):
    aid, kenh = chatbot_runtime._tai_khoan_cua(cfg, meta(chat))
    cid = conversations.conversation_id_of(kenh, aid, chat)
    return [m.get("text") or "" for m in conversations.tin_gan_day(kenh, aid, chat, 30)] if cid else []


REPLY["v"] = ("Dạ mình sẽ gửi cho người quản lý ạ.\n"
              "<!-- JAVIS_NEED_HUMAN: Chị Hoa muốn hoàn tiền đơn 123, mình đã báo sẽ gửi quản lý -->")
out = asyncio.run(answer("Shop hoàn tiền đơn 123 cho chị nhé", meta()))
check("the customer gets the reply without the marker", out.get("text") == "Dạ mình sẽ gửi cho người quản lý ạ."
      and not out.get("im_lang"), out)
check("the bell rang ONCE, at the first turn", len(BELL) == 1, BELL)
check("the bell carries the model's own message",
      BELL and "Chị Hoa muốn hoàn tiền đơn 123, mình đã báo sẽ gửi quản lý" in BELL[-1] and not leaks(BELL[-1]), BELL)
row = chatbot_log.doc(bid, 1)[-1]
check("log: the turn is flagged stuck and handed to a person", row.get("bi") is True and row.get("chuyen_nguoi") is True,
      row)
check("log: no marker in the reply", not leaks(row.get("dap")), row.get("dap"))
check("\"Bot bí\" lists the question", any("hoàn tiền đơn 123" in g["hoi"] for g in chatbot_log.lo_hong(bid)),
      chatbot_log.lo_hong(bid))
check("inbox: no marker in what the bot said", inbox("u1") and not any(leaks(x) for x in inbox("u1")), inbox("u1"))

# ---- 4. only the marker --------------------------------------------------------------------------------
n = len(BELL)
REPLY["v"] = "<!-- JAVIS_NEED_HUMAN: Anh Nam đòi gặp người thật -->"
out = asyncio.run(answer("Cho anh gặp người thật", meta("u2", "Anh Nam")))
check("only the marker: nothing is sent", out.get("im_lang") is True and not out.get("text"), out)
check("only the marker: the bell rang with the model's message",
      len(BELL) == n + 1 and "Anh Nam đòi gặp người thật" in BELL[-1], BELL[n:])
check("only the marker: listed under \"Bot bí\"", chatbot_log.doc(bid, 1)[-1].get("bi") is True)
check("only the marker: nothing in the inbox from the bot", not any(leaks(x) for x in inbox("u2")), inbox("u2"))

# a malformed marker in a real turn
REPLY["v"] = "Dạ em ghi nhận ạ.\n<!-- JAVIS_NEED_HUMAN: khách cần đổi hàng"
out = asyncio.run(answer("Đổi hàng giúp chị", meta("u3", "Chị Mai")))
check("malformed in a turn: no leak", out.get("text") == "Dạ em ghi nhận ạ.", out)
check("malformed in a turn: the bell rang", "khách cần đổi hàng" in BELL[-1], BELL[-1:])

# ---- 5. fallback and no false alarm --------------------------------------------------------------------
n = len(BELL)
REPLY["v"] = "Dạ mình sẽ gửi cho quản lý ạ."
asyncio.run(answer("Câu gì đó", meta("u4", "Khách 4")))
check("custom wording without the marker: not flagged, no bell", chatbot_log.doc(bid, 1)[-1].get("bi") is False
      and len(BELL) == n)
REPLY["v"] = "Dạ em chưa có thông tin về việc này ạ."
asyncio.run(answer("Câu khó", meta("u5", "Khách 5")))
check("fallback phrase still flags the turn", chatbot_log.doc(bid, 1)[-1].get("bi") is True)

# ---- 6. Thử bot and the owner's draft ------------------------------------------------------------------
REPLY["v"] = "Dạ mình sẽ gửi cho quản lý ạ.\n<!-- JAVIS_NEED_HUMAN: khách cần giá sỉ -->"
res = asyncio.run(chatbot_runtime.try_message(bid, "Giá sỉ bao nhiêu em?"))
check("Thử bot: the reply shown has no marker", res.get("text") == "Dạ mình sẽ gửi cho quản lý ạ.", res)
REPLY["v"] = "<!-- JAVIS_NEED_HUMAN: khách cần giá sỉ -->"
res = asyncio.run(chatbot_runtime.try_message(bid, "Giá sỉ bao nhiêu em?"))
check("Thử bot: only the marker shows as left to the owner", res.get("escalate") is True
      and "giá sỉ" in str(res.get("reason")) and not res.get("would_reply"), res)

# ---- 7. through the engine's own packaging -------------------------------------------------------------
# The live engine strips every JAVIS_* block (`channel_context.strip_control_blocks`) before this runtime reads the
# text, so the marker must ride beside it. Each engine path packs its answer with `_bot_ket` (the narrow bot paths) or
# `_tg_buttons` (fast path, Grok, Antigravity, Codex, API and Claude Code branches); both are used here as they are.
import main  # noqa: E402
import channel_context  # noqa: E402

PACK = {"v": "narrow"}


async def _engine_real(text, meta, progress, *, channel="", bot=None, **kw):
    raw = REPLY["v"]
    if PACK["v"] == "narrow":
        return main._bot_ket(raw, [])
    return main._tg_buttons({"text": channel_context.strip_control_blocks(raw), "files": []}, raw, bot)


chatbot_runtime.wire(answer=_engine_real, brain_root=lambda b: str(BRAIN),
                     read_agent=lambda br, slug: ({"name": "Lan", "role": "Bán hàng"}, "Trả lời ngắn."),
                     session_probe=lambda key: ("sid", 0), session_undo=lambda key, keep: None,
                     notify=lambda text, channel="": BELL.append(text))
for PACK["v"] in ("narrow", "engine"):
    n = len(BELL)
    REPLY["v"] = "Dạ mình chuyển quản lý ạ.\n<!-- JAVIS_NEED_HUMAN: Chị Lan cần xuất hóa đơn công ty -->"
    out = asyncio.run(answer("Xuất hóa đơn công ty giúp chị", meta(f"r-{PACK['v']}", "Chị Lan")))
    check(f"real strip ({PACK['v']}): the customer gets the reply, no marker",
          out.get("text") == "Dạ mình chuyển quản lý ạ." and not leaks(out), out)
    check(f"real strip ({PACK['v']}): the bell rang with the model's message",
          len(BELL) == n + 1 and "xuất hóa đơn công ty" in BELL[-1], BELL[n:])
    row = chatbot_log.doc(bid, 1)[-1]
    check(f"real strip ({PACK['v']}): the turn is listed under \"Bot bí\"", row.get("bi") is True
          and row.get("chuyen_nguoi") is True and not leaks(row.get("dap")), row)
    check(f"real strip ({PACK['v']}): no marker in the inbox",
          not any(leaks(x) for x in inbox(f"r-{PACK['v']}")), inbox(f"r-{PACK['v']}"))
    n = len(BELL)
    REPLY["v"] = "<!-- JAVIS_NEED_HUMAN: Anh Tú đòi gặp chủ shop -->"
    out = asyncio.run(answer("Cho anh gặp chủ", meta(f"s-{PACK['v']}", "Anh Tú")))
    check(f"real strip ({PACK['v']}), only the marker: nothing sent, the bell rang",
          out.get("im_lang") is True and not out.get("text") and len(BELL) == n + 1 and "gặp chủ shop" in BELL[-1],
          (out, BELL[n:]))
    REPLY["v"] = "<!-- JAVIS_NEED_HUMAN: khách cần giá sỉ -->"
    res = asyncio.run(chatbot_runtime.try_message(bid, "Giá sỉ bao nhiêu em?"))
    check(f"real strip ({PACK['v']}), Thử bot: only the marker shows as left to the owner",
          res.get("escalate") is True and "giá sỉ" in str(res.get("reason")), res)
check("an owner turn carries no need-human key", "need_human" not in main._tg_buttons(
    {"text": "x", "files": []}, "x <!-- JAVIS_NEED_HUMAN: y -->", None))

check("no em dash in this file", chr(0x2014) not in open(__file__, encoding="utf-8").read())
check("no em dash in the module", chr(0x2014) not in (SERVER / "bot_need_human.py").read_text(encoding="utf-8"))

if _fails:
    print(f"\n{len(_fails)} FAIL")
    sys.exit(1)
print("\nPASS")
