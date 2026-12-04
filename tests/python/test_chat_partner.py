"""One chat of a bot can be handed to another partner from the inbox (2026-12-04).

    python tests/run.py chat_partner      (no network, a fake engine)

The "Bàn với Agent" panel of the Conversations page has a Change button: the owner picks another partner of the bot's
brain for THIS chat, and every other customer stays with the bot's own partner. Checks:
  1. the store: the pick is kept on the conversation with the bot it was made under; empty hands it back;
  2. the live turn speaks as the picked partner (the bot record the engine gets names it, and the bot's reply in the
     inbox carries its name); other chats keep the bot's partner;
  3. a pick that cannot apply is ignored, never an error in front of a customer: made under another bot, a partner
     whose file is gone, a name that would climb out of the agents folder;
  4. the panel: shows the picked partner and the bot's own; the route checks the partner is in the bot's brain,
     picking the bot's own partner clears the pick;
  5. wiring: inbox drafts and learning go through the same pick, the doc tools get it from the turn, the page has the
     button and both dictionaries have the words.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-chat-partner-")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import chatbot_runtime as rt  # noqa: E402
import chatbot_store  # noqa: E402
import conversations  # noqa: E402
import inbox_agent_chat as iac  # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(detail)[:300] + "]") if detail and not cond else ""))
    if not cond:
        _fails.append(name)


BRAIN = Path(tempfile.mkdtemp(prefix="javis-chat-partner-brain-"))
(BRAIN / "agents").mkdir()
(BRAIN / "agents" / "lan.md").write_text("---\nname: Lan\nrole: Chăm khách\n---\nTrả lời ngắn.\n", encoding="utf-8")
(BRAIN / "agents" / "minh.md").write_text("---\nname: Minh Kỹ Thuật\nrole: Hỗ trợ kỹ thuật\n---\nGiải thích từng bước.\n",
                                          encoding="utf-8")


def read_md(brain, slug):
    f = BRAIN / "agents" / f"{slug}.md"
    if not f.is_file():
        return {}, ""
    head, _, body = f.read_text(encoding="utf-8").partition("\n---\n")
    meta = dict(line.split(": ", 1) for line in head.strip("-\n").splitlines() if ": " in line)
    return meta, body.strip()


SEEN = []


async def engine(text, meta, progress, *, channel="", bot=None, **kw):
    SEEN.append(dict(bot or {}))
    return {"text": "Dạ em đây ạ.", "files": []}


rt.wire(answer=engine, brain_root=lambda b: str(BRAIN), read_agent=read_md,
        session_probe=lambda key: ("sid", 0), session_undo=lambda key, keep: None)
iac.wire(iac.Deps(answer=None, brain_root=lambda b: str(BRAIN),
                  agent_file=lambda root, slug: read_md(root, slug) if (BRAIN / "agents" / f"{slug}.md").is_file() else None,
                  agent_key=lambda root, slug, reg: "", lesson_store=lambda create: None, sessions=lambda: None,
                  turn_session=lambda key, agent: ""))

bid, err = chatbot_store.create_bot({"name": "Lan", "agent_slug": "lan", "agent_brain": str(BRAIN), "brain": str(BRAIN),
                                     "muc_quyen": "suggest"})
check("(setup) a bot speaking as Lan", bool(bid) and not err, err)
answer = rt._make_answer_fn(bid)


def meta_of(chat):
    return {"chat_id": chat, "chat_type": "private", "user_id": chat, "user_name": "Chị Hoa", "message_id": "",
            "account_id": "", "platform": "telegram", "_kenh": "telegram"}


def turn(chat, text):
    SEEN.clear()
    out = asyncio.run(answer(text, meta_of(chat)))
    return out, (SEEN[-1] if SEEN else {})


def conv_of(chat):
    return next((x for x in conversations.danh_sach(limit=50) if x.get("external_chat_id") == chat), {})


# ---- 1-2. the store and the live turn ------------------------------------------------------------------
out, seen = turn("A", "Máy em không lên nguồn")
cid = (conv_of("A") or {}).get("id") or 0
check("(setup) the first turn made a conversation, answered by Lan",
      bool(cid) and (seen.get("agent") or {}).get("slug") == "lan", (cid, seen.get("agent")))
check("no pick yet: the chat follows the bot", rt.chat_partner_slug(chatbot_store.get_bot(bid), meta=meta_of("A")) == "")

check("pick Minh for chat A", conversations.set_chat_partner(cid, "minh", bid))
p = conversations.chat_partner(conversations.chi_tiet(cid))
check("the pick is kept with the bot it was made under", p.get("slug") == "minh" and p.get("bot_id") == bid, p)

out, seen = turn("A", "Em thử rồi vẫn không được")
check("the next turn speaks as Minh", (seen.get("agent") or {}).get("slug") == "minh"
      and (seen.get("agent") or {}).get("brain") == str(BRAIN), seen.get("agent"))
check("...the bot's own partner is kept beside it", (seen.get("_bot_agent") or {}).get("slug") == "lan")
last_ai = [m for m in conversations.tin_nhan(cid) if m["sender_type"] == "ai"][-1]
check("...and the reply in the inbox carries Minh's name", last_ai.get("sender_name") == "Minh Kỹ Thuật", last_ai)

out, seen = turn("B", "Shop còn hàng không?")
check("another customer of the same bot stays with Lan", (seen.get("agent") or {}).get("slug") == "lan"
      and "_bot_agent" not in seen, seen.get("agent"))

check("hand chat A back", conversations.set_chat_partner(cid, "", bid) and not conversations.chat_partner(conversations.chi_tiet(cid)))
out, seen = turn("A", "Cảm ơn em")
check("handed back: Lan answers again", (seen.get("agent") or {}).get("slug") == "lan" and "_bot_agent" not in seen)

# ---- 3. picks that cannot apply ------------------------------------------------------------------------
conversations.set_chat_partner(cid, "minh", "bot_other")
out, seen = turn("A", "Alo")
check("a pick made under another bot does not apply", (seen.get("agent") or {}).get("slug") == "lan", seen.get("agent"))

conversations.set_chat_partner(cid, "da-xoa", bid)
out, seen = turn("A", "Alo")
check("a picked partner whose file is gone: the bot's own partner answers",
      (out or {}).get("text") and (seen.get("agent") or {}).get("slug") == "lan", (out, seen.get("agent")))

conversations.set_chat_partner(cid, "../../etc/passwd", bid)
cfg = chatbot_store.get_bot(bid)
check("a name that climbs out of the agents folder is never read", rt.apply_chat_partner(cfg, meta_of("A")) is cfg)
conversations.set_chat_partner(cid, "", bid)

check("with_partner applies once (a second call keeps the first pick)",
      rt.with_partner(rt.with_partner(cfg, "minh"), "lan")["agent"]["slug"] == "minh")

# ---- 4. the panel and its route ------------------------------------------------------------------------
a = iac.agent_of(conversations.chi_tiet(cid))
check("panel: the bot's own partner, not picked", a.get("ok") and a.get("slug") == "lan" and a.get("picked") is False, a)
r = iac.set_partner(cid, "minh")
check("route: pick Minh", r.get("ok") and (r.get("agent") or {}).get("slug") == "minh"
      and (r.get("agent") or {}).get("picked") is True and (r.get("agent") or {}).get("bot_partner_name") == "Lan", r)
check("...stored for the live bot", rt.chat_partner_slug(chatbot_store.get_bot(bid), meta=meta_of("A")) == "minh")
r = iac.set_partner(cid, "khong-co")
check("route: a partner not in the bot's brain is refused, the pick stays",
      r.get("code") == "no_agent" and rt.chat_partner_slug(chatbot_store.get_bot(bid), meta=meta_of("A")) == "minh", r)
r = iac.set_partner(cid, "../lan")
check("route: a path-like name is refused", r.get("code") == "no_agent", r)
r = iac.set_partner(cid, "lan")
check("route: picking the bot's own partner clears the pick",
      r.get("ok") and not conversations.chat_partner(conversations.chi_tiet(cid))
      and (r.get("agent") or {}).get("picked") is False, r)
r = iac.set_partner(cid, "minh")
r = iac.set_partner(cid, "")
check("route: empty hands the chat back", r.get("ok") and not conversations.chat_partner(conversations.chi_tiet(cid)), r)
check("route: unknown conversation", iac.set_partner(999999, "minh").get("code") == "not_found")

# ---- 4b. what stays the bot's own (review, 2026-12-04) --------------------------------------------------
# The judge's role profile, its bootstrap cases and the "has documents" flag are stored per bot and used in every
# chat: a pick in one group must not rebuild them from the picked partner.
import chatbot_reply_policy  # noqa: E402
PROFILE_JOBS = []


async def capture_job(cfg, ask):
    PROFILE_JOBS.append(cfg)


old_job, old_ask = rt._rp_profile_job, chatbot_reply_policy.ask_fn
rt._rp_profile_job, chatbot_reply_policy.ask_fn = capture_job, (lambda: object())


async def schedule_with_pick():
    rt._RP_CHECKED.pop(bid, None)
    rt._rp_schedule_profile(rt.with_partner(chatbot_store.get_bot(bid), "minh"))
    await asyncio.sleep(0)


asyncio.run(schedule_with_pick())
rt._rp_profile_job, chatbot_reply_policy.ask_fn = old_job, old_ask
rt._RP_CHECKED.pop(bid, None)
job = PROFILE_JOBS[-1] if PROFILE_JOBS else {}
check("the bot-wide role profile is built from the bot's own partner, never a chat's pick",
      (job.get("agent") or {}).get("slug") == "lan" and "_bot_agent" not in job and "_partner_name" not in job,
      job.get("agent"))

# A reply sent from the inbox ("Reply for me", a sent draft) was written as the chat's partner and carries its name.
conversations.set_chat_partner(cid, "minh", bid)
rt.manual_done(conversations.chi_tiet(cid), [], "Dạ anh thử giữ nút nguồn 10 giây ạ.", meta_of("A"))
last_ai = [m for m in conversations.tin_nhan(cid) if m["sender_type"] == "ai"][-1]
check("a reply sent from the inbox carries the picked partner's name",
      last_ai.get("sender_name") == "Minh Kỹ Thuật" and "10 giây" in (last_ai.get("text") or ""), last_ai)
conversations.set_chat_partner(cid, "", bid)

# ---- 5. wiring -----------------------------------------------------------------------------------------
rt_src = (SERVER / "chatbot_runtime.py").read_text(encoding="utf-8")
check("live turn and inbox drafts apply the pick right after the per-chat exception",
      rt_src.count("cfg = apply_chat_partner(cfg, meta)") == 2)
check("learning from the owner's reply goes to the chat's partner", "apply_chat_partner(cfg, conv=conv)" in rt_src)
main_src = (SERVER / "main.py").read_text(encoding="utf-8")
check("the turn carries the partner for the doc tools", '_luot["bot_partner"]' in main_src)
doc_src = (SERVER / "chatbot_doc_tools.py").read_text(encoding="utf-8")
check("the doc tools list that partner's documents", 't.get("bot_partner")' in doc_src)
iac_src = (SERVER / "inbox_agent_chat.py").read_text(encoding="utf-8")
check("the route exists", '@app.post("/conversations/{conv_id}/partner")' in iac_src)
js = (ROOT / "dashboard" / "inbox-agent-chat.js").read_text(encoding="utf-8")
check("panel: a Change button and a search list outside the redrawn head",
      "ag-swap" in js and '<div class="ag-pick" hidden></div>' in js and '"/partner"' in js
      and "AP.filterItems(items, q)" in js)
check("panel: the no-match line names what was typed", 't("cb2.ag_none_q", { q: q.trim() })' in js)
for lang in ("vi", "en"):
    d = json.loads((ROOT / "dashboard" / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))
    check(f"i18n {lang}: the panel's words exist",
          all(d.get(k) for k in ("ib.ag_sub_picked", "ib.ag_swap", "ib.ag_swap_aria", "ib.ag_pick_note",
                                 "ib.ag_pick_back", "ib.ag_pick_none", "ib.ag_pick_busy", "ib.ag_pick_fail",
                                 "ib.ag_pick_done", "ib.ag_pick_back_done")))

check("no em dash in this file", chr(0x2014) not in open(__file__, encoding="utf-8").read())

if _fails:
    print(f"\n{len(_fails)} FAIL")
    sys.exit(1)
print("\nPASS")
