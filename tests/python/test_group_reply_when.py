"""Each group can have its own "speak when" from the inbox (2026-12-08).

    python tests/run.py group_reply_when      (no network)

The Info panel of the Conversations page has "In this group, the AI speaks up when": it used to change the bot-wide
`reply_when`, so picking "Every message" for one group changed every group of that bot. Now the pick is kept on the
conversation, for that group alone, and its first choice follows the bot. Checks:
  1. the store: the pick is kept with the bot it was made under; empty or unknown hands it back to the bot;
  2. `apply_chat_reply_when`: only the picked group changes, other groups and private chats keep the bot's setting, a
     pick made under another bot does not apply, applying twice is harmless;
  3. the gate: a group set to "always" lets an unaddressed message through while the bot says "mention", and the
     reverse; the channel precheck follows the same pick;
  4. the route and the list: POST /conversations/{id}/reply-when sets and clears it, refuses a private chat and an
     unknown value; the list row carries reply_when, reply_when_bot and reply_when_own;
  5. wiring: the live turn, the inbox "Reply for me", the Zalo personal transport and the panel go through the pick.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import sys
import tempfile
from pathlib import Path

_STATE = tempfile.mkdtemp(prefix="javis-group-rw-")
os.environ["JAVIS_STATE_DIR"] = _STATE
os.environ["JAVIS_SESSIONS_DB"] = str(Path(_STATE) / "sessions.db")
os.environ["BRAINS_DIR"] = str(Path(_STATE) / "brains")
os.environ["JAVIS_ALLOWED_HOSTS"] = "testserver"
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import chatbot_runtime as rt  # noqa: E402
import chatbot_store  # noqa: E402
import conversations  # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(detail)[:300] + "]") if detail and not cond else ""))
    if not cond:
        _fails.append(name)


if _STATE not in str(conversations.DB_PATH):
    print(f"FAIL the inbox store is not in the temp dir: {conversations.DB_PATH}. STOP.")
    sys.exit(1)

bid, err = chatbot_store.create_bot({"name": "Lan", "agent_slug": "lan", "brain": "b", "muc_quyen": "suggest",
                                     "audience": "nhom", "groups": ["-1001", "-1002"], "reply_when": "mention"})
check("(setup) a bot that speaks in groups when called", bool(bid) and not err, err)


def ev(chat, ctype="group"):
    return conversations.ghi_su_kien({"channel": "telegram", "account_id": "acc1", "external_chat_id": chat,
                                      "chat_type": ctype, "chat_title": "Nhóm " + chat if ctype == "group" else "",
                                      "sender_type": "customer", "sender_id": "u" + chat, "sender_name": "Khách",
                                      "text": "Chào cả nhà", "bot_id": bid})["conversation_id"]


def meta_of(chat, ctype="group", **kw):
    m = {"chat_id": chat, "chat_type": ctype, "user_id": "u" + chat, "user_name": "Khách", "message_id": "",
         "account_id": "acc1", "platform": "telegram", "_kenh": "telegram"}
    m.update(kw)
    return m


g1, g2, p1 = ev("-1001"), ev("-1002"), ev("501", "private")
cfg = chatbot_store.get_bot(bid)

# ---- 1. the store ----------------------------------------------------------------------------------------------------
check("no pick yet: the group follows the bot", not conversations.chat_reply_when(conversations.chi_tiet(g1)))
check("pick 'always' for group 1", conversations.set_chat_reply_when(g1, "always", bid))
p = conversations.chat_reply_when(conversations.chi_tiet(g1))
check("...kept with the bot it was made under", p.get("value") == "always" and p.get("bot_id") == bid, p)
check("...readable by channel key", conversations.chat_reply_when_of_chat("telegram", "acc1", "-1001").get("value") == "always")
check("an unknown value hands it back", conversations.set_chat_reply_when(g1, "loud", bid)
      and not conversations.chat_reply_when(conversations.chi_tiet(g1)))
conversations.set_chat_reply_when(g1, "always", bid)
check("unknown conversation", not conversations.set_chat_reply_when(999999, "always", bid))

# ---- 2. apply ---------------------------------------------------------------------------------------------------------
c1 = rt.apply_chat_reply_when(cfg, meta_of("-1001"))
check("group 1 runs at its own pick", c1.get("reply_when") == "always" and c1.get("_bot_reply_when") == "mention", c1.get("reply_when"))
check("...on a copy: the bot record is untouched", cfg.get("reply_when") == "mention" and "_bot_reply_when" not in cfg)
check("group 2 keeps the bot's setting", rt.apply_chat_reply_when(cfg, meta_of("-1002")) is cfg)
check("a private chat never takes a group pick", rt.apply_chat_reply_when(cfg, meta_of("501", "private")) is cfg)
check("applying twice keeps the first", rt.apply_chat_reply_when(dict(c1, reply_when="auto"), meta_of("-1001"))["reply_when"] == "auto")
check("read from the conversation row too", rt.chat_reply_when(cfg, conv=conversations.chi_tiet(g1)) == "always")
conversations.set_chat_reply_when(g2, "auto", "bot_other")
check("a pick made under another bot does not apply", rt.apply_chat_reply_when(cfg, meta_of("-1002")) is cfg)
conversations.set_chat_reply_when(g2, "", bid)
check("the same value as the bot changes nothing", (conversations.set_chat_reply_when(g2, "mention", bid)
      and rt.apply_chat_reply_when(cfg, meta_of("-1002")) is cfg))
conversations.set_chat_reply_when(g2, "", bid)

# ---- 3. the gate -----------------------------------------------------------------------------------------------------
check("group 1 ('always'): an unaddressed message goes through",
      rt._ly_do_im_co_ban(rt.apply_chat_reply_when(cfg, meta_of("-1001")), meta_of("-1001")) == "")
check("group 2 (bot: 'mention'): the same message stays silent",
      rt._ly_do_im_co_ban(rt.apply_chat_reply_when(cfg, meta_of("-1002")), meta_of("-1002")) == "khong_goi_ten")
chatbot_store.update_bot(bid, {"reply_when": "always"})
cfg = chatbot_store.get_bot(bid)
conversations.set_chat_reply_when(g2, "mention", bid)
check("the reverse: bot 'always', group 2 'mention' stays silent unaddressed",
      rt._ly_do_im_co_ban(rt.apply_chat_reply_when(cfg, meta_of("-1002")), meta_of("-1002")) == "khong_goi_ten")
check("...and still answers when called", rt._ly_do_im_co_ban(rt.apply_chat_reply_when(cfg, meta_of("-1002", mentioned=True)),
                                                               meta_of("-1002", mentioned=True)) == "")
pre = rt._make_precheck_fn(bid)
check("the channel precheck follows the pick (group 2 silent)", pre("ai biết không", meta_of("-1002")) == {})
check("...and lets group 1 through", pre("ai biết không", meta_of("-1001")) is None)
check("open questions follow a group's 'auto' pick", (conversations.set_chat_reply_when(g2, "auto", bid)
      and rt._tracks_questions(cfg, meta_of("-1002")) and not rt._tracks_questions(cfg, meta_of("-1001"))))
chatbot_store.update_bot(bid, {"reply_when": "mention"})
cfg = chatbot_store.get_bot(bid)
conversations.set_chat_reply_when(g2, "", bid)

# ---- 4. route and list -------------------------------------------------------------------------------------------------
from fastapi.testclient import TestClient  # noqa: E402
import main  # noqa: E402

cl = TestClient(main.app)
r = cl.post(f"/conversations/{g2}/reply-when", data={"value": "auto"}).json()
check("route: set 'auto' for group 2", r.get("ok") and (r.get("conversation") or {}).get("reply_when") == "auto"
      and r["conversation"].get("reply_when_own") == "auto" and r["conversation"].get("reply_when_bot") == "mention", r)
check("...the bot itself is unchanged", chatbot_store.get_bot(bid).get("reply_when") == "mention")
rows = {x["id"]: x for x in cl.get("/conversations?limit=50").json().get("items") or []}
check("list: group 1 shows its own pick", rows.get(g1, {}).get("reply_when") == "always" and rows[g1].get("reply_when_own") == "always",
      rows.get(g1))
check("list: a group with no pick shows the bot's", not rows.get(g2, {}).get("reply_when_own") or rows[g2]["reply_when"] == "auto")
r = cl.post(f"/conversations/{g2}/reply-when", data={"value": ""}).json()
check("route: empty hands it back to the bot", r.get("ok") and r["conversation"].get("reply_when_own") == ""
      and r["conversation"].get("reply_when") == "mention", r)
r = cl.post(f"/conversations/{g2}/reply-when", data={"value": "loud"})
check("route: an unknown value is refused", r.status_code == 400)
r = cl.post(f"/conversations/{p1}/reply-when", data={"value": "always"})
check("route: a private chat is refused", r.status_code == 400 and r.json().get("code") == "not_group")
check("route: unknown conversation", cl.post("/conversations/999999/reply-when", data={"value": "auto"}).status_code == 404)

# ---- 5. wiring -----------------------------------------------------------------------------------------------------
rt_src = (SERVER / "chatbot_runtime.py").read_text(encoding="utf-8")
check("the live turn applies the pick", "cfg = apply_chat_reply_when(cfg, meta)\n        tran = channel_ceiling" in rt_src)
check("the inbox 'Reply for me' applies it", "cfg = apply_chat_reply_when(cfg, meta)  # and the same" in rt_src)
check("the judge hooks apply it", rt_src.count("apply_chat_reply_when(chatbot_store.get_bot(self.bot_id), meta)") == 2)
zp = (SERVER / "channels" / "zalo_personal.py").read_text(encoding="utf-8")
check("Zalo personal reads the mode per group", "self._che_do_nhom()" not in zp and "chatbot_runtime.apply_chat_reply_when(" in zp)
js = (ROOT / "dashboard" / "conversations.js").read_text(encoding="utf-8")
check("panel: the selector saves to this group", '"/conversations/" + convId + "/reply-when"' in js
      and 'c.reply_when_own || ""' in js)
check("panel: no longer changes the whole bot's reply_when", "patch.reply_when" not in js)
for lang in ("vi", "en"):
    d = json.loads((ROOT / "dashboard" / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))
    check(f"i18n {lang}: the panel's words exist",
          all(d.get(k) for k in ("ib.i_when", "ib.i_when_bot", "ib.t_when_group", "ib.t_when_follow")))

check("no em dash in this file", chr(0x2014) not in open(__file__, encoding="utf-8").read())

if _fails:
    print(f"\n{len(_fails)} FAIL")
    sys.exit(1)
print("\nPASS")
