"""A private message outside a bot's active hours rings the owner's bell (issue #2280).

    python tests/run.py offhours_bell      (no network, fake engine and bell)

Before, such a message was written to the inbox and nothing else happened, so an owner who answers by hand at night
never learned the customer wrote. Checks:
  1. a private message at night rings once, names the customer, shows a short preview and opens that chat;
  2. the same message handed over twice rings once; a second message inside the bell gap does not ring;
  3. after the gap the next message rings again; `bell_gap_min` = 0 rings every message;
  4. no bell while a person (staff, inbox) answered that customer in the last few minutes;
  5. a group message at night (even tagging the bot) and a private message on duty never ring this bell;
  6. a long message is cut, a photo shows a placeholder; the engine is never reached at night.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

_STATE = tempfile.mkdtemp(prefix="javis-offhours-bell-")
os.environ["JAVIS_STATE_DIR"] = _STATE
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import chatbot_runtime  # noqa: E402
import chatbot_store  # noqa: E402
import conversations  # noqa: E402
import localefmt  # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(detail) + "]") if detail and not cond else ""))
    if not cond:
        _fails.append(name)


if _STATE not in str(chatbot_store.STORE_PATH):
    print(f"FAIL store is not in the temp folder: {chatbot_store.STORE_PATH}. STOP.")
    sys.exit(1)


def luc(h, m=0):
    return datetime(2026, 12, 17, h, m, tzinfo=localefmt.tz())


async def _engine_cam(*a, **k):
    raise AssertionError("engine called outside active hours")


BELL = []
BRAIN = Path(tempfile.mkdtemp(prefix="brain-offhours-"))
chatbot_runtime.wire(answer=_engine_cam, brain_root=lambda b: str(BRAIN), read_agent=lambda br, slug: ({}, ""),
                     notify=lambda text, channel="": BELL.append((text, channel)))

bid, err = chatbot_store.create_bot({"name": "Lan", "agent_slug": "lan", "brain": "b", "groups": "g1",
                                     "gio_truc": {"tu": "08:00", "den": "22:00"}})
check("(setup) bot created with active hours", bool(bid) and not err, err)
chan = chatbot_runtime._make_precheck_fn(bid)


def meta(chat="psid-1", name="Chị Hoa", mid="m1", **kw):
    return dict({"chat_id": chat, "chat_type": "private", "user_id": chat, "user_name": name, "message_id": mid}, **kw)


def key(chat="psid-1"):
    return (bid, chat)


_now_that = localefmt.now
try:
    localefmt.now = lambda: luc(23)

    # ---- 1. first private message at night ------------------------------------------------------------------
    r = chan("Shop ơi còn size M không ạ?", meta())
    check("night, private: still silent towards the customer", r == {}, r)
    check("night, private: one bell", len(BELL) == 1, BELL)
    cfg = chatbot_store.get_bot(bid)
    aid, kenh = chatbot_runtime._tai_khoan_cua(cfg, meta())
    cid = conversations.conversation_id_of(kenh, aid, "psid-1")
    check("(setup) the message is in the inbox", cid > 0, cid)
    text, channel = BELL[-1] if BELL else ("", "")
    check("the bell opens that customer's chat", channel == f"chatbot-chat:{cid}", channel)
    check("the bell names who wrote", "Chị Hoa" in text, text)
    check("the bell shows the message", "còn size M" in text, text)
    check("the bell says it came outside active hours",
          ("ngoài giờ trực" in text) or ("active hours" in text), text)
    check("no em dash or en dash in the bell", "\u2014" not in text and "\u2013" not in text)

    # ---- 2. the same message twice, a second one inside the gap ------------------------------------------------
    chan("Shop ơi còn size M không ạ?", meta())
    check("the same message handed over twice rings once", len(BELL) == 1, BELL)
    chan("Em lấy 2 cái nhé", meta(mid="m2"))
    check("a second message inside the bell gap does not ring", len(BELL) == 1, BELL)

    # ---- 3. after the gap; gap 0 -------------------------------------------------------------------------------
    gap = chatbot_runtime.bell_gap_seconds(cfg)
    check("an unset bell_gap_min uses the default gap", gap == chatbot_runtime.BAO_CHU_BELL_GAP_S, gap)
    chatbot_runtime._BAO_CHU_BELL[key()] = time.time() - gap - 1
    chan("Shop ơi?", meta(mid="m3"))
    check("after the gap the next message rings again", len(BELL) == 2, BELL)

    chan("Chào shop", meta(chat="psid-2", name="Anh Nam", mid="n1"))
    check("another customer gets their own bell", len(BELL) == 3 and "Anh Nam" in BELL[-1][0], BELL[-1:])

    ok, err = chatbot_store.update_bot(bid, {"bell_gap_min": 0})
    check("(setup) bell_gap_min 0 saved", ok, err)
    chan("Tin 1", meta(chat="psid-3", name="Chị Mai", mid="k1"))
    chan("Tin 2", meta(chat="psid-3", name="Chị Mai", mid="k2"))
    check("bell_gap_min 0 rings every message", len(BELL) == 5, len(BELL))
    chan("Tin 2", meta(chat="psid-3", name="Chị Mai", mid="k2"))
    check("... but still once per message", len(BELL) == 5, len(BELL))
    ok, err = chatbot_store.update_bot(bid, {"bell_gap_min": ""})
    check("(setup) bell_gap_min cleared", ok, err)

    # ---- 4. a person is already talking with the customer -----------------------------------------------------
    cfg = chatbot_store.get_bot(bid)
    conversations.ghi_su_kien(chatbot_runtime._bot_event(
        cfg, meta(chat="psid-4"), sender_type="human", sender_name="Nhân viên", message_type="text",
        text="Dạ em chào chị", created_at=time.time()))
    n = len(BELL)
    chan("Dạ chị cảm ơn", meta(chat="psid-4", name="Chị Lan", mid="h1"))
    check("no bell when a person answered that customer a moment ago", len(BELL) == n, BELL[n:])
    conversations.ghi_su_kien(chatbot_runtime._bot_event(
        cfg, meta(chat="psid-5"), sender_type="human", sender_name="Nhân viên", message_type="text",
        text="Dạ em chào anh", created_at=time.time() - chatbot_runtime.OFFHOURS_STAFF_QUIET_S - 60))
    chan("Shop còn mở không?", meta(chat="psid-5", name="Anh Tú", mid="h2"))
    check("a person's answer long ago does not hold the bell back", len(BELL) == n + 1, BELL[n:])

    # ---- 5. groups, and duty hours ------------------------------------------------------------------------------
    n = len(BELL)
    chan("@Lan cho hỏi giá", {"chat_id": "g1", "chat_type": "group", "user_id": "u1", "user_name": "B",
                              "message_id": "g-1", "mentioned": True})
    check("a group message at night (bot tagged) does not ring", len(BELL) == n, BELL[n:])
    localefmt.now = lambda: luc(10)
    r = chan("Shop ơi còn hàng không?", meta(chat="psid-6", name="Chị Thu", mid="d1"))
    check("on duty the message goes on to the bot (no gate)", r is None, r)
    check("on duty no off-hours bell", len(BELL) == n, BELL[n:])
    localefmt.now = lambda: luc(23)

    # ---- 6. preview -------------------------------------------------------------------------------------------
    n = len(BELL)
    chan("a" * 500, meta(chat="psid-7", name="Chị Dung", mid="l1"))
    check("a long message is cut in the bell", len(BELL) == n + 1 and "a" * 500 not in BELL[-1][0]
          and ("a" * chatbot_runtime.OFFHOURS_PREVIEW_MAX + "...") in BELL[-1][0], BELL[-1:])
    chan("[Người dùng gửi ảnh qua Messenger: /tmp/x.jpg]", meta(chat="psid-8", name="", mid="p1"))
    t = BELL[-1][0] if len(BELL) == n + 2 else ""
    check("a photo shows a placeholder, never the file path", t and "/tmp/x.jpg" not in t
          and ("ảnh hoặc tệp" in t or "photo or file" in t), BELL[-1:])
    check("a customer without a name is still told about", ("Một khách" in t) or ("A customer" in t), t)

    # ---- 7. no notify wired: nothing breaks --------------------------------------------------------------------
    chatbot_runtime._deps.pop("notify", None)
    r = chan("Có ai không?", meta(chat="psid-9", name="Chị Na", mid="z1"))
    check("no bell wired: the precheck still blocks silently", r == {}, r)
finally:
    localefmt.now = _now_that

print()
if _fails:
    print(f"{len(_fails)} FAIL")
    sys.exit(1)
print("ALL PASS")
