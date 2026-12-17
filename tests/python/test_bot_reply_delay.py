"""A live customer bot waits a random few seconds before it sends a reply (2026-12-04).

    python tests/run.py bot_reply_delay      (no network, a fake engine, the wait is recorded, never slept)

A bot that answers every message after the same short time reads as a machine, to the customer and to the platform.
Each bot has a "random reply time" range (default 3 to 10 seconds) that the form can change. Checks:
  1. the setting: `reply_delay_s` is cleaned ([min, max] whole seconds 0-60), saved, kept on junk, cleared on blank;
     `reply_delay_of` gives the bot's range, else 3 to 10, and nothing on the internal API;
  2. the wait counts composing: a target already passed means no wait at all;
  3. the live answer function waits once inside the range before a reply; a silent turn, a draft and a caller that
     did not ask for it (tests, previews) never wait;
  4. a person who takes the chat during the wait (Take over) gets it: the bot drops the reply and logs why;
  5. wiring: the live transports ask for the wait, the create route and the form carry the field, both dictionaries
     have its words.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-reply-delay-")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import chatbot_log  # noqa: E402
import chatbot_runtime as rt  # noqa: E402
import chatbot_store  # noqa: E402
import conversations  # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(detail)[:300] + "]") if detail and not cond else ""))
    if not cond:
        _fails.append(name)


# ---- 1. the setting ------------------------------------------------------------------------------------
c = chatbot_store.clean_reply_delay
check("clean: the form's text, a list, its JSON and one number",
      c("3-10") == [3, 10] and c(" 3 - 10 ") == [3, 10] and c([2, 8]) == [2, 8] and c("[1, 4]") == [1, 4]
      and c("5") == [5, 5] and c(7) == [7, 7] and c("0-0") == [0, 0], (c("3-10"), c("5")))
check("clean: blank, junk, fractions, out of range, reversed and booleans are unset",
      all(c(v) is None for v in ("", None, "x", "3-61", "1.5-3", "-1-3", "10-3", "1-2-3", True, [True, 2], "[1,", [])))
check("clean: the top of the range is allowed", c("60-60") == [60, 60] and c("0-60") == [0, 60])
check("clean: NaN and infinity are unset, not an error", c("[1e999, 5]") is None and c([float("nan"), 5]) is None
      and c(float("inf")) is None)

bid, err = chatbot_store.create_bot({"name": "Lan", "agent_slug": "lan", "brain": "b", "muc_quyen": "suggest",
                                     "reply_delay_s": "4-9"})
check("(setup) bot created with a range", bool(bid) and not err and chatbot_store.get_bot(bid)["reply_delay_s"] == [4, 9],
      err)
chatbot_store.update_bot(bid, {"reply_delay_s": "abc"})
check("update: an unreadable range keeps the old one", chatbot_store.get_bot(bid)["reply_delay_s"] == [4, 9])
chatbot_store.update_bot(bid, {"reply_delay_s": "0-0"})
check("update: 0 to 0 is kept (answer at once)", chatbot_store.get_bot(bid)["reply_delay_s"] == [0, 0])
chatbot_store.update_bot(bid, {"reply_delay_s": ""})
check("update: blank clears it", chatbot_store.get_bot(bid)["reply_delay_s"] is None)
bid2, _ = chatbot_store.create_bot({"name": "Mai", "agent_slug": "mai", "brain": "b", "muc_quyen": "suggest"})
check("a new bot without the field is unset", chatbot_store.get_bot(bid2).get("reply_delay_s") is None)

of = chatbot_store.reply_delay_of
check("default: 3 to 10 seconds", of({}, "telegram") == chatbot_store.DEFAULT_REPLY_DELAY_S == (3, 10))
check("the bot's own range", of({"reply_delay_s": [2, 5]}, "messenger") == (2, 5))
check("a broken stored value falls back to the default", of({"reply_delay_s": "zz"}, "zalo") == (3, 10))
check("the internal API never waits: a caller's HTTP request is waiting", of({"reply_delay_s": [5, 9]}, "api") == (0, 0))

# ---- 2. composing counts toward the wait ---------------------------------------------------------------
old_pick = rt._reply_pick
rt._reply_pick = lambda lo, hi: hi
check("the wait is the target minus what composing took", rt.reply_wait_seconds({"reply_delay_s": [3, 10]}, "zalo", 4) == 6)
check("a reply that took longer than the target goes at once", rt.reply_wait_seconds({}, "zalo", 12) == 0)
check("0 to 0 never waits", rt.reply_wait_seconds({"reply_delay_s": [0, 0]}, "zalo", 0) == 0)
rt._reply_pick = old_pick
seen = set()
for _ in range(200):
    w = rt.reply_wait_seconds({"reply_delay_s": [3, 10]}, "zalo", 0)
    seen.add(round(w))
    if not 3 <= w <= 10:
        break
check("the real pick stays inside the range and varies", min(seen) >= 3 and max(seen) <= 10 and len(seen) >= 5, seen)

# ---- 3-4. the live turn --------------------------------------------------------------------------------
BRAIN = Path(tempfile.mkdtemp(prefix="javis-reply-delay-brain-"))
REPLY = {"text": "Dạ shop còn hàng ạ."}
ON_COMPOSE = []


async def engine(text, meta, progress, *, channel="", bot=None, **kw):
    for fn in ON_COMPOSE:
        fn()
    return {"text": REPLY["text"], "files": []}


rt.wire(answer=engine, brain_root=lambda b: str(BRAIN),
        read_agent=lambda br, slug: ({"name": "Lan", "role": "Bán hàng"}, "Trả lời ngắn."),
        session_probe=lambda key: ("sid", 0), session_undo=lambda key, keep: None)
chatbot_store.update_bot(bid, {"reply_delay_s": "3-10"})
SLEPT = []
ON_SLEEP = []


async def fake_sleep(s):
    SLEPT.append(s)
    for fn in ON_SLEEP:
        fn()


rt._reply_sleep = fake_sleep
live = rt._make_answer_fn(bid, reply_delay=True)
plain = rt._make_answer_fn(bid)
M = {"chat_id": "900", "chat_type": "private", "user_id": "900", "user_name": "Chị Hoa", "message_id": "",
     "account_id": "", "platform": "telegram", "_kenh": "telegram"}


def turn(fn, text, **more):
    SLEPT.clear()
    return asyncio.run(fn(text, dict(M, **more)))


# The pick is pinned to the top of the range: the wait is that minus composing time, and composing a fake answer on a
# busy CI machine can take a second, so a random pick near 3 could legitimately wait under any fixed floor.
rt._reply_pick = lambda lo, hi: hi
out = turn(live, "Còn hàng không em?")
rt._reply_pick = old_pick
check("live: the reply goes out", (out or {}).get("text") == REPLY["text"], out)
check("live: it waited once, the target minus composing", len(SLEPT) == 1 and 5 <= SLEPT[0] <= 10, SLEPT)

out = turn(plain, "Còn hàng không em?", message_id="m2")
check("a caller that did not ask (tests, previews) never waits", (out or {}).get("text") and SLEPT == [], SLEPT)

chatbot_store.update_bot(bid, {"reply_delay_s": "0-0"})
out = turn(live, "Ship tỉnh không em?", message_id="m3")
check("0 to 0: the live bot answers at once", (out or {}).get("text") and SLEPT == [], SLEPT)
chatbot_store.update_bot(bid, {"reply_delay_s": "3-10"})

REPLY["text"] = "[IM_LANG]"
out = turn(live, "ok", message_id="m4")
check("a silent turn never waits", (out or {}).get("im_lang") and SLEPT == [], (out, SLEPT))
REPLY["text"] = "Dạ shop còn hàng ạ."

conv = [x for x in conversations.danh_sach(limit=50) if x.get("external_chat_id") == "900"]
cid = conv[0]["id"] if conv else 0
check("(setup) the turns made a conversation", bool(cid), conv)
conversations.dat_che_do(cid, "draft")
out = turn(live, "Giá bao nhiêu em?", message_id="m5")
check("a draft waits for the owner, not the customer: no wait", (out or {}).get("draft") and SLEPT == [], (out, SLEPT))

conversations.dat_che_do(cid, "ai")
ON_SLEEP.append(lambda: conversations.dat_che_do(cid, "human"))
n_ai = sum(1 for m in conversations.tin_nhan(cid) if m["sender_type"] == "ai")
out = turn(live, "Có màu đỏ không em?", message_id="m6")
ON_SLEEP.clear()
check("Take over during the wait: the bot does not send", (out or {}).get("im_lang") and not (out or {}).get("text")
      and len(SLEPT) == 1, (out, SLEPT))
check("...nor writes the reply as the bot's words",
      sum(1 for m in conversations.tin_nhan(cid) if m["sender_type"] == "ai") == n_ai)
last = (chatbot_log.doc(bid, 1) or [{}])[-1]
check("...and the bot log says why", last.get("bo_qua") == "taken_over_while_waiting", last)
conversations.dat_che_do(cid, "ai")

# Issue #2524: composing took longer than the random reply time, so there is no wait left. The person check used to sit
# behind the wait and was skipped with it: a Take over (or a staff reply) made while the bot composed did not stop it.
rt._reply_pick = lambda lo, hi: 0
ON_COMPOSE.append(lambda: conversations.dat_che_do(cid, "human"))
out = turn(live, "Có màu xanh không em?", message_id="m7")
ON_COMPOSE.clear()
rt._reply_pick = old_pick
check("#2524: Take over while composing, no wait left: the bot does not send",
      (out or {}).get("im_lang") and not (out or {}).get("text") and SLEPT == [], (out, SLEPT))
check("#2524: ...and the bot log says why", (chatbot_log.doc(bid, 1) or [{}])[-1].get("bo_qua") == "taken_over_while_waiting")
conversations.dat_che_do(cid, "ai")
ON_COMPOSE.append(lambda: conversations.dat_che_do(cid, "human"))
out = turn(plain, "Có màu tím không em?", message_id="m8")
ON_COMPOSE.clear()
check("#2524: the check runs for a caller without the wait too", (out or {}).get("im_lang") and not (out or {}).get("text"),
      out)
conversations.dat_che_do(cid, "ai")

# Personal Zalo: the bot speaks from the owner's own account. The owner answering by hand from the Zalo app is noted by
# the channel (`zalo_personal_channel._TAY`), not as staff, and that must stop the bot's reply too.
import zalo_personal_channel as zc  # noqa: E402
ZM = dict(M, chat_id="901", user_id="901", account_id="zc-test", platform="zalo_personal", _kenh="zalo_personal")
ON_SLEEP.append(lambda: zc._TAY.__setitem__(("zc-test", "901"), time.time()))
out = turn(live, "Còn size M không em?", **ZM)
ON_SLEEP.clear()
check("personal Zalo: the owner answering by hand during the wait drops the bot's reply",
      (out or {}).get("im_lang") and not (out or {}).get("text") and len(SLEPT) == 1, (out, SLEPT))
check("...and the bot log says why",
      (chatbot_log.doc(bid, 1) or [{}])[-1].get("bo_qua") == "taken_over_while_waiting")
GM = dict(ZM, chat_id="g-902", user_id="u-77", chat_type="group", chat_title="Nhóm khách sỉ")
zc._TAY.__setitem__(("zc-test", "g-902"), time.time())
check("personal Zalo group: the owner talking in the group does not silence the bot",
      not rt._person_took_over(chatbot_store.get_bot(bid), GM, "zalo_personal", "zc-test", "g-902", since=1.0))
zc._TAY.__setitem__(("zc-test", "901"), 5.0)
check("personal Zalo: a hand reply from before the turn began does not count",
      not rt._person_took_over(chatbot_store.get_bot(bid), ZM, "zalo_personal", "zc-test", "901", since=10.0))

# ---- 5. wiring -----------------------------------------------------------------------------------------
rt_src = (SERVER / "chatbot_runtime.py").read_text(encoding="utf-8")
check("the live transports ask for the wait", "_make_answer_fn(bot_id, reply_delay=True)" in rt_src)
check("only the test suite's flag skips the real wait (other tests drive live bots)",
      '_reply_sleep = _no_reply_sleep if os.environ.get("JAVIS_NO_REPLY_DELAY") == "1" else asyncio.sleep' in rt_src
      and '"JAVIS_NO_REPLY_DELAY"' not in (SERVER / "main.py").read_text(encoding="utf-8"))
check("the wait sits before the stale-turn check (a customer writing again gets one answer)",
      rt_src.index("await _pace_reply(") < rt_src.index("if not loi_ky_thuat and dap and _luot_cu(meta):"))
main_src = (SERVER / "main.py").read_text(encoding="utf-8")
check("create route takes the field",
      'reply_delay_s: str = Form("")' in main_src and '"reply_delay_s": reply_delay_s' in main_src)
check("update accepts the field", "reply_delay_s" in chatbot_store._PATCHABLE)
js = (ROOT / "dashboard" / "chatbots.js").read_text(encoding="utf-8")
check("form: two number boxes, checked and saved",
      'id="cbDelayMin"' in js and 'id="cbDelayMax"' in js and "reply_delay_s: delay," in js
      and 'window.t("cb.reply_delay_sai")' in js)
for lang in ("vi", "en"):
    d = json.loads((ROOT / "dashboard" / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))
    check(f"i18n {lang}: the control's words exist",
          all(d.get(k) for k in ("cb.reply_delay", "cb.reply_delay_to", "cb.reply_delay_unit", "cb.reply_delay_min",
                                 "cb.reply_delay_max", "cb.hint_reply_delay", "cb.reply_delay_sai")))

check("no em dash in this file", chr(0x2014) not in open(__file__, encoding="utf-8").read())

if _fails:
    print(f"\n{len(_fails)} FAIL")
    sys.exit(1)
print("\nPASS")
