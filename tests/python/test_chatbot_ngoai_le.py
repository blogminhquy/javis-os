"""Per-chat exceptions for a bot (`ngoai_le`), 0.172.0.

    python tests/run.py chatbot_ngoai_le      (no network; TestClient)

The owner of a personal Zalo nick runs ONE bot that answers ~90 parents at "Read only", and wants the same bot to
help his mother edit her Word/Excel files in her own chat. Raising the whole bot would hand those tools to every
stranger who messages the nick. An exception names exactly one private chat and gives it its own level and wait.
What this file guards:

  1. PARSING. Empty = none (old records unchanged); a broken list is REJECTED on save, never half-applied.
  2. THE RISK GATE. An exception that RAISES a chat to "Can write" or "Full power" needs its OWN confirmation
     (`xac_nhan_ngoai_le`), on the store AND on the route (which answers can_force so the form can ask). The
     bot-level flag `xac_nhan_rui_ro` never acknowledges an exception. Saving the same list again, or lowering,
     does not ask.
  3. THE TURN. `ap_ngoai_le` swaps the level only for that private chat ON THE ACCOUNT the exception names, on a
     copy; a group with the same id, the same id on another account, and every other chat keep the bot's level.
     A RAISED chat counts as a chosen person and its prompt says so; a LOWERED one gains nothing.
  4. END TO END (review of #653): the live turn through `_make_answer_fn` and the inbox "Reply for me" /
     "Suggest a reply" (`manual_answer`) both hand `_deps["answer"]` the excepted level for that chat and the
     bot's level for others.
  5. The known-chats list tags each private chat with its account, so the form picks instead of typing.
  8. GROUPS (2026-12-05): a group entry (`chat_type: "group"`) raises only that group on that account, never a
     private chat with the same id; it has its own risk gate, no wait, counts as an allowed group when raised, and
     switching it off in the inbox holds.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import sys
import tempfile

_STATE = tempfile.mkdtemp(prefix="javis-ngoaile-")
os.environ["JAVIS_STATE_DIR"] = _STATE
os.environ["JAVIS_ALLOWED_HOSTS"] = "testserver"
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import chatbot_runtime  # noqa: E402
import chatbot_store  # noqa: E402
import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

_fails = []


def check(name, cond, them=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(them) + "]") if them and not cond else ""))
    if not cond:
        _fails.append(name)


if _STATE not in str(chatbot_store.STORE_PATH):
    print(f"FAIL store is not in the temp folder: {chatbot_store.STORE_PATH}. STOP.")
    sys.exit(1)

ACC = "zalo-acc-1"
ME = {"account_id": ACC, "chat_id": "u_me", "ten": "Mẹ", "muc_quyen": "full", "cho_giay": 10}

# ============================================================
# 1. Parsing
# ============================================================
for rong in (None, "", []):
    check(f"empty value {rong!r} = no exception", chatbot_store.parse_ngoai_le(rong) == ([], ""))
ok, loi = chatbot_store.parse_ngoai_le(json.dumps([ME]))
check("JSON text from the form", not loi and ok == [ME], (ok, loi))
ok, loi = chatbot_store.parse_ngoai_le([{"account_id": f" {ACC} ", "chat_id": " u_me ", "ten": "  Mẹ   yêu ",
                                         "muc_quyen": "AUTO", "cho_giay": ""}])
check("trimmed ids, collapsed label, level lower-cased, empty wait = channel default",
      ok == [{"account_id": ACC, "chat_id": "u_me", "ten": "Mẹ yêu", "muc_quyen": "auto", "cho_giay": None}], (ok, loi))
ok, loi = chatbot_store.parse_ngoai_le([ME, dict(ME, account_id="tg-acc-1")])
check("the same chat id on two different accounts is two exceptions", ok is not None and len(ok) == 2, (ok, loi))
for xau, ly_do in ((["u_me"], "not an object"),
                   ([{"account_id": ACC, "chat_id": "", "muc_quyen": "auto"}], "no id"),
                   ([{"chat_id": "u_me", "muc_quyen": "auto"}], "no channel account (a raw typed id)"),
                   ([{"account_id": "acc 1", "chat_id": "u_me", "muc_quyen": "auto"}], "account with a space"),
                   ([{"account_id": ACC, "chat_id": "u me", "muc_quyen": "auto"}], "id with a space"),
                   ([{"account_id": ACC, "chat_id": "u_me", "muc_quyen": "admin"}], "unknown level"),
                   ([{"account_id": ACC, "chat_id": "u_me", "muc_quyen": "auto", "cho_giay": 61}], "wait over 60 s"),
                   ([{"account_id": ACC, "chat_id": "u_me", "muc_quyen": "auto", "cho_giay": "abc"}], "wait not a number"),
                   ([ME, dict(ME, ten="Mẹ 2")], "same chat on the same account twice"),
                   ([{"account_id": ACC, "chat_id": f"u{i}", "muc_quyen": "suggest"} for i in range(21)], "more than 20"),
                   ("{không phải json", "broken JSON"), ({"chat_id": "u_me"}, "not a list")):
    ok, loi = chatbot_store.parse_ngoai_le(xau)
    check(f"rejected: {ly_do}", ok is None and loi, (ok, loi))

# ============================================================
# 2. The risk gate (store): the exception's OWN flag
# ============================================================
bid, err = chatbot_store.create_bot({"name": "Trợ lý Zalo", "agent_slug": "tro-ly", "brain": "brain",
                                     "audience": "chon", "people": "u_ph1"})
check("(setup) a read-only bot that answers chosen people", bid and not err, err)
check("old records read as no exception", chatbot_store.get_bot(bid)["ngoai_le"] == [])
ok, loi = chatbot_store.update_bot(bid, {"ngoai_le": json.dumps([ME])})
check("raising one chat to Full power WITHOUT confirmation is refused", not ok and loi, loi)
check("and nothing was saved", chatbot_store.get_bot(bid)["ngoai_le"] == [])
ok, loi = chatbot_store.update_bot(bid, {"ngoai_le": json.dumps([ME]), "xac_nhan_rui_ro": True})
check("CANARY: the BOT-level confirmation does not acknowledge an exception", not ok and loi
      and chatbot_store.get_bot(bid)["ngoai_le"] == [], loi)
check("the refusal names the exception's own flag", "xac_nhan_ngoai_le" in str(loi), loi)
ok, loi = chatbot_store.update_bot(bid, {"ngoai_le": json.dumps([{"chat_id": "u_me", "account_id": ACC}]),
                                         "xac_nhan_ngoai_le": True})
check("a broken list is refused even with the confirmation", not ok and loi, loi)
ok, loi = chatbot_store.update_bot(bid, {"ngoai_le": json.dumps([ME]), "xac_nhan_ngoai_le": True})
check("with the exception's confirmation it is saved", ok and chatbot_store.get_bot(bid)["ngoai_le"] == [ME], loi)
check("the bot itself stays Read only", chatbot_store.get_bot(bid)["muc_quyen"] == "suggest")
ok, loi = chatbot_store.update_bot(bid, {"ngoai_le": json.dumps([ME]), "name": "Trợ lý Zalo MTM"})
check("saving the edit form again with the same exception does not ask again", ok, loi)
ok, loi = chatbot_store.update_bot(bid, {"ngoai_le": json.dumps([ME, dict(ME, account_id="tg-acc-1")])})
check("the same chat id raised on ANOTHER account asks again", not ok, loi)
ok, loi = chatbot_store.update_bot(bid, {"ngoai_le": json.dumps([dict(ME, muc_quyen="auto")])})
check("lowering never asks", ok and chatbot_store.get_bot(bid)["ngoai_le"][0]["muc_quyen"] == "auto", loi)
ok, loi = chatbot_store.update_bot(bid, {"ngoai_le": json.dumps([ME])})
check("raising it back from Can write to Full power asks again", not ok, loi)
ok, loi = chatbot_store.update_bot(bid, {"ngoai_le": json.dumps(
    [{"account_id": ACC, "chat_id": "u_x", "muc_quyen": "read_docs"}])})
check("an exception to a level without risk needs no confirmation", ok, loi)
nid, err = chatbot_store.create_bot({"name": "Bot hai", "agent_slug": "tro-ly", "brain": "brain",
                                     "ngoai_le": json.dumps([ME]), "xac_nhan_rui_ro": True})
check("create: a raising exception with only the bot-level confirmation is refused", not nid and err, err)

# ============================================================
# 3. The route answers can_force so the form can ask
# ============================================================
c = TestClient(main.app)
r = c.post(f"/chatbots/{bid}/update", data={"ngoai_le": json.dumps([ME])})
j = r.json()
check("route: 400 with can_force, the level, its risk lines and the flag to resend",
      r.status_code == 400 and j.get("can_force") and j.get("muc_quyen") == "full" and j.get("canh_bao")
      and j.get("co") == "xac_nhan_ngoai_le", j)
r = c.post(f"/chatbots/{bid}/update", data={"ngoai_le": json.dumps([ME]), "xac_nhan_rui_ro": "1"})
check("CANARY route: the bot-level flag (what the form sends on every save) does not raise a chat",
      r.status_code == 400 and r.json().get("can_force") and chatbot_store.get_bot(bid)["ngoai_le"][0]["chat_id"] == "u_x",
      r.text)
r = c.post(f"/chatbots/{bid}/update", data={"ngoai_le": json.dumps([ME]), "xac_nhan_ngoai_le": "1"})
check("route: confirmed with its own flag, saved",
      r.status_code == 200 and chatbot_store.get_bot(bid)["ngoai_le"] == [ME], r.text)
r = c.post(f"/chatbots/{bid}/update", data={"ngoai_le": "[1]"})
check("route: a broken list is a plain 400 with the reason", r.status_code == 400 and not r.json().get("can_force"), r.text)
r = c.post("/chatbots", data={"name": "Bot ba", "agent_slug": "tro-ly", "brain": "brain", "ngoai_le": json.dumps([ME]),
                              "xac_nhan_rui_ro": "1"})
check("route create: asks too, even with the bot-level flag", r.status_code == 400 and r.json().get("can_force"), r.text)

# ============================================================
# 4. The turn
# ============================================================
cfg = chatbot_store.get_bot(bid)
rieng = {"chat_id": "u_me", "chat_type": "private", "account_id": ACC}
cfg_me = chatbot_store.ap_ngoai_le(cfg, rieng)
check("her private chat runs at Full power", cfg_me["muc_quyen"] == "full" and cfg_me["_ngoai_le"]["ten"] == "Mẹ")
check("on a COPY: the bot record is untouched", cfg["muc_quyen"] == "suggest" and "_ngoai_le" not in cfg)
check("applying twice keeps the bot's own level", chatbot_store.ap_ngoai_le(cfg_me, rieng) is cfg_me
      and cfg_me["_muc_bot"] == "suggest")
check("another private chat keeps the bot's level",
      chatbot_store.ap_ngoai_le(cfg, dict(rieng, chat_id="u_ph1")) is cfg)
check("a GROUP with the same id is never an exception",
      chatbot_store.ap_ngoai_le(cfg, dict(rieng, chat_type="group")) is cfg)
check("CANARY: the same id on ANOTHER account (e.g. the bot's Telegram) is never an exception",
      chatbot_store.ap_ngoai_le(cfg, dict(rieng, account_id="tg-acc-1")) is cfg)
check("a turn with no account is never an exception",
      chatbot_store.ap_ngoai_le(cfg, {"chat_id": "u_me", "chat_type": "private"}) is cfg)
check("no meta, no exception", chatbot_store.ap_ngoai_le(cfg, None) is cfg)
check("the raised chat counts as a chosen person (audience 'chon')",
      chatbot_runtime._ly_do_im_co_ban(cfg, rieng) == "")
check("a stranger is still not chosen",
      chatbot_runtime._ly_do_im_co_ban(cfg, dict(rieng, chat_id="u_la")) == "nguoi_chua_chon")
chatbot_runtime.wire(answer=lambda *a, **k: None, brain_root=lambda b: _STATE,
                     read_agent=lambda br, slug: ({"name": "Lan", "role": "Trợ lý"}, "Trả lời ngắn."))
p_me = chatbot_runtime.build_turn_block(cfg_me)
check("her prompt states the level given to this chat", "THIS CHAT'S PERMISSION" in p_me and "Full power" in p_me
      and '"Mẹ"' in p_me, p_me[-300:])
check("other prompts say nothing about it", "THIS CHAT'S PERMISSION" not in chatbot_runtime.build_turn_block(cfg))

# A LOWERED chat: a Full bot whose owner distrusts one chat and puts it at Read only.
fid, err = chatbot_store.create_bot({"name": "Bot full", "agent_slug": "tro-ly", "brain": "brain", "muc_quyen": "full",
                                     "xac_nhan_rui_ro": True, "audience": "chon", "people": "u_ph1",
                                     "ngoai_le": json.dumps([{"account_id": ACC, "chat_id": "u_nghi", "ten": "Khách lạ",
                                                              "muc_quyen": "suggest"}])})
check("(setup) a Full bot with one chat lowered to Read only, no exception confirmation needed", fid and not err, err)
fcfg = chatbot_store.get_bot(fid)
nghi = {"chat_id": "u_nghi", "chat_type": "private", "account_id": ACC}
fcfg_nghi = chatbot_store.ap_ngoai_le(fcfg, nghi)
check("the lowered chat runs at Read only", fcfg_nghi["muc_quyen"] == "suggest")
check("CANARY: a lowered chat is NOT told 'this is not a stranger'",
      "THIS CHAT'S PERMISSION" not in chatbot_runtime.build_turn_block(fcfg_nghi))
check("CANARY: lowering a chat never makes it a chosen person",
      chatbot_runtime._ly_do_im_co_ban(fcfg, nghi) == "nguoi_chua_chon")

# ============================================================
# 5. End to end: the live turn and the inbox path hand the engine the right level
# ============================================================
LUOT = []


async def _engine(text, meta, progress, *, channel="", bot=None, **kw):
    LUOT.append({"chat": (meta or {}).get("chat_id"), "acc": (meta or {}).get("account_id"),
                 "muc": (bot or {}).get("muc_quyen"), "prompt": chatbot_runtime.build_bot_prompt(bot) + chatbot_runtime.build_turn_block(bot)})
    return {"text": "Dạ", "files": []}


chatbot_runtime.wire(answer=_engine, brain_root=lambda b: _STATE,
                     read_agent=lambda br, slug: ({"name": "Lan", "role": "Trợ lý"}, "Trả lời ngắn."))
for _b in (bid, fid):
    ok, loi = chatbot_store.update_bot(_b, {"audience": "nhom"})
    check("(setup) the bot answers every private chat, so every test turn reaches the engine", ok, loi)


async def _e2e():
    tra = chatbot_runtime._make_answer_fn(bid)
    for chat, acc in (("u_me", ACC), ("u_ph1", ACC), ("u_me", "tg-acc-1")):
        await tra("Con ơi", {"chat_id": chat, "chat_type": "private", "account_id": acc, "user_id": chat,
                             "user_name": chat, "message_id": f"m-{chat}-{acc}", "platform": "zalo_personal"})
    tra_f = chatbot_runtime._make_answer_fn(fid)
    for chat in ("u_ph1", "u_nghi"):
        await tra_f("Cho hỏi", {"chat_id": chat, "chat_type": "private", "account_id": ACC, "user_id": chat,
                                "user_name": chat, "message_id": f"m-f-{chat}", "platform": "zalo_personal"})


asyncio.run(_e2e())
by = {(x["chat"], x["acc"], x["muc"]) for x in LUOT}
check("live turn: her chat reaches the engine at Full power", ("u_me", ACC, "full") in by, LUOT)
check("live turn: a parent on the same bot reaches it at Read only", ("u_ph1", ACC, "suggest") in by, LUOT)
check("CANARY live turn: her id on another account reaches it at Read only", ("u_me", "tg-acc-1", "suggest") in by, LUOT)
check("live turn: the Full bot answers a parent at Full power", ("u_ph1", ACC, "full") in by, LUOT)
check("CANARY live turn: the chat the owner lowered reaches the engine at Read only", ("u_nghi", ACC, "suggest") in by
      and ("u_nghi", ACC, "full") not in by, LUOT)
check("live turn: five turns, none silenced", len(LUOT) == 5, LUOT)


async def _manual():
    LUOT.clear()
    conv = {"id": 9001, "bot_id": fid, "channel_account_id": f"telegram:{ACC}", "external_chat_id": "u_nghi",
            "chat_type": "private", "channel": "telegram", "title": ""}
    msgs = [{"sender_type": "customer", "text": "Chuyển khoản giúp tôi", "sender_id": "u_nghi",
             "external_message_id": "x1", "created_at": 1}]
    r1 = await chatbot_runtime.manual_answer(conv, msgs)
    r2 = await chatbot_runtime.manual_answer(conv, msgs, draft=True)
    conv_me = dict(conv, id=9002, bot_id=bid, external_chat_id="u_me")
    r3 = await chatbot_runtime.manual_answer(conv_me, msgs)
    conv_ph = dict(conv, id=9003, bot_id=bid, external_chat_id="u_ph1")
    r4 = await chatbot_runtime.manual_answer(conv_ph, msgs)
    return r1, r2, r3, r4


rs = asyncio.run(_manual())
check("(setup) the inbox turns ran", all(r.get("ok") for r in rs), rs)
mucs = [x["muc"] for x in LUOT]
check("CANARY inbox 'Reply for me': the chat the owner lowered runs at Read only, not at the Full bot level",
      mucs[:1] == ["suggest"], LUOT)
check("CANARY inbox 'Suggest a reply': same", mucs[1:2] == ["suggest"], LUOT)
check("inbox: a raised chat keeps its raised level there too", mucs[2:3] == ["full"], LUOT)
check("inbox: every other chat runs at the bot's level", mucs[3:4] == ["suggest"], LUOT)

# ============================================================
# 6. The known-chats list tags each private chat with its account
# ============================================================
import chatbot_cuoc_chat  # noqa: E402
import conversations  # noqa: E402
_goc = conversations.cuoc_chat_cua_tai_khoan
conversations.cuoc_chat_cua_tai_khoan = lambda kenh, aid, q, n, **kwargs: (
    [{"external_chat_id": "u_me", "chat_type": "private", "customer_name": "Mẹ", "last_message_at": 5}]
    if aid == ACC else [])
try:
    dong = chatbot_cuoc_chat.danh_sach([{"id": ACC, "channel": "zalo_personal"}, {"id": "tg-acc-1", "channel": "telegram"}])
finally:
    conversations.cuoc_chat_cua_tai_khoan = _goc
check("a known private chat carries the account it lives on, for the exception picker",
      [(d["id"], d["tk"]) for d in dong] == [("u_me", ACC)], dong)

# ============================================================
# 7. Zalo Bot: a message without its chat type is not taken as private on trust
# ============================================================
import zalo_bot  # noqa: E402
check("Zalo Bot: missing type, chat id = sender id -> private", zalo_bot._chat_type(None, "123", "123") == "private")
check("CANARY Zalo Bot: missing type, chat id != sender id -> group, so a group id never matches an exception",
      zalo_bot._chat_type(None, "g-999", "123") == "group")
check("Zalo Bot: an explicit PRIVATE stays private", zalo_bot._chat_type("PRIVATE", "g-999", "123") == "private")
meta_zb = zalo_bot.ZaloBot._build_meta(type("B", (), {"bot_username": "", "_co_nhac_ten": lambda self, m: False})(),
                                       {"chat": {"id": "g-999"}, "from": {"id": "123"}, "message_id": "z1"})
check("Zalo Bot: the meta of a typeless group message is a group", meta_zb["chat_type"] == "group", meta_zb)

# ============================================================
# 8. Groups (2026-12-05): a group the owner picks gets its own level too
# ============================================================
GRP = {"account_id": ACC, "chat_id": "6774746859990905024", "ten": "Nhà mình", "muc_quyen": "full", "cho_giay": None,
       "chat_type": "group"}
SAME_ID_PRIVATE = {k: v for k, v in GRP.items() if k != "chat_type"}
ok, loi = chatbot_store.parse_ngoai_le([dict(GRP, cho_giay=10)])
check("a group entry keeps its type and drops the wait (a group has none)", ok == [GRP], (ok, loi))
ok, loi = chatbot_store.parse_ngoai_le([dict(GRP, chat_type="weird")])
check("any other chat_type is a private entry, saved without the key (as every record before groups)",
      ok == [SAME_ID_PRIVATE], (ok, loi))
ok, loi = chatbot_store.parse_ngoai_le([GRP, SAME_ID_PRIVATE])
check("a group and a private chat with the same id on one account are two exceptions", ok == [GRP, SAME_ID_PRIVATE],
      (ok, loi))
ok, loi = chatbot_store.parse_ngoai_le([GRP, dict(GRP, ten="Nhà 2")])
check("rejected: the same group twice on the same account", ok is None and loi, (ok, loi))

gid, err = chatbot_store.create_bot({"name": "Bot nhóm", "agent_slug": "tro-ly", "brain": "brain", "audience": "nhom"})
check("(setup) a read-only bot that answers every private chat and no group yet", gid and not err, err)
ok, loi = chatbot_store.update_bot(gid, {"ngoai_le": json.dumps([GRP])})
check("raising a GROUP without its confirmation is refused", not ok and chatbot_store.get_bot(gid)["ngoai_le"] == [], loi)
r = c.post(f"/chatbots/{gid}/update", data={"ngoai_le": json.dumps([GRP])})
check("route: a raised group answers can_force with the exception's own flag",
      r.status_code == 400 and r.json().get("can_force") and r.json().get("co") == "xac_nhan_ngoai_le", r.text)
ok, loi = chatbot_store.update_bot(gid, {"ngoai_le": json.dumps([SAME_ID_PRIVATE]), "xac_nhan_ngoai_le": True})
check("(setup) the same id raised as a PRIVATE chat, confirmed", ok, loi)
ok, loi = chatbot_store.update_bot(gid, {"ngoai_le": json.dumps([GRP])})
check("CANARY: a raised private chat never stands for raising the group with the same id", not ok, loi)
ok, loi = chatbot_store.update_bot(gid, {"ngoai_le": json.dumps([GRP]), "xac_nhan_ngoai_le": True})
check("with its own confirmation the group exception is saved",
      ok and chatbot_store.get_bot(gid)["ngoai_le"] == [GRP], loi)

gcfg = chatbot_store.get_bot(gid)
group_turn = {"chat_id": "6774746859990905024", "chat_type": "group", "account_id": ACC, "mentioned": True}
check("the group runs at Full power", chatbot_store.ap_ngoai_le(gcfg, group_turn)["muc_quyen"] == "full")
check("a Telegram supergroup turn is a group turn too",
      chatbot_store.ap_ngoai_le(gcfg, dict(group_turn, chat_type="supergroup"))["muc_quyen"] == "full")
check("CANARY: a PRIVATE chat with the group's id keeps the bot's level",
      chatbot_store.ap_ngoai_le(gcfg, dict(group_turn, chat_type="private")) is gcfg)
check("CANARY: the group's id on ANOTHER account keeps the bot's level",
      chatbot_store.ap_ngoai_le(gcfg, dict(group_turn, account_id="tg-acc-1")) is gcfg)
check("CANARY: a turn that does not say its chat type gets no exception",
      chatbot_store.ap_ngoai_le(gcfg, {"chat_id": "6774746859990905024", "account_id": ACC}) is gcfg)
check("a group never waits, exception or not", chatbot_store.quiet_wait_of(gcfg, group_turn) == 0.0)

check("the raised group is let in though it is not on the allowed groups",
      chatbot_runtime._ly_do_im_co_ban(gcfg, group_turn) == "")
check("it still follows 'reply when': not called by name = silent, nothing to approve",
      chatbot_runtime._ly_do_im_co_ban(gcfg, dict(group_turn, mentioned=False)) == "khong_goi_ten")
check("another group still waits for the owner", chatbot_runtime._ly_do_im_co_ban(gcfg, dict(group_turn, chat_id="1234567890123456789"))
      == "nhom_chua_bat")
check("CANARY: the same group seen by another account still waits for the owner",
      chatbot_runtime._ly_do_im_co_ban(gcfg, dict(group_turn, account_id="tg-acc-1")) == "nhom_chua_bat")
check("inbox: the raised group reads as answered on its account", chatbot_store.chat_allowed(gcfg, "group", "6774746859990905024", ACC))
check("inbox: and not on another account", not chatbot_store.chat_allowed(gcfg, "group", "6774746859990905024", "tg-acc-1"))
p_g = chatbot_runtime.build_turn_block(chatbot_store.ap_ngoai_le(gcfg, group_turn))
check("the group's prompt says the owner picked this GROUP and its level",
      "THIS CHAT'S PERMISSION" in p_g and "picked this group" in p_g and '"Nhà mình"' in p_g and "Full power" in p_g,
      p_g[-400:])

patch = chatbot_store.allow_patch(gcfg, "group", "6774746859990905024", False)
check("switching the raised group off in the inbox puts it on the blocked list", "6774746859990905024" in patch["blocked"], patch)
ok, loi = chatbot_store.update_bot(gid, patch)
check("and the switch holds: the bot stays out of that group",
      ok and not chatbot_store.chat_allowed(chatbot_store.get_bot(gid), "group", "6774746859990905024", ACC), loi)
check("switching it on again unblocks it", chatbot_store.chat_allowed(
    dict(chatbot_store.get_bot(gid), **chatbot_store.allow_patch(chatbot_store.get_bot(gid), "group", "6774746859990905024", True)),
    "group", "6774746859990905024", ACC))
check("the same holds for a raised PRIVATE chat the audience does not cover (it used to snap back on)",
      "u_me" in chatbot_store.allow_patch(dict(chatbot_store.get_bot(bid), audience="chon"), "private", "u_me",
                                          False)["blocked"])
ok, loi = chatbot_store.update_bot(fid, {"ngoai_le": json.dumps([dict(GRP, muc_quyen="suggest")]), "audience": "nhom"})
check("(setup) a Full bot with one group LOWERED to Read only", ok, loi)
fcfg = chatbot_store.get_bot(fid)
check("the lowered group runs at Read only", chatbot_store.ap_ngoai_le(fcfg, group_turn)["muc_quyen"] == "suggest")
check("CANARY: lowering a group never lets the bot into it", chatbot_runtime._ly_do_im_co_ban(fcfg, group_turn)
      == "nhom_chua_bat" and not chatbot_store.chat_allowed(fcfg, "group", "6774746859990905024", ACC))

# A Telegram group that becomes a supergroup changes id (-123 to -100123): its exception follows, level kept.
TG_OLD, TG_NEW = "-123456789", "-100123456789"
ok, loi = chatbot_store.update_bot(gid, {"ngoai_le": json.dumps([dict(GRP, account_id="tg-acc-1", chat_id=TG_OLD)]),
                                         "xac_nhan_ngoai_le": True, "blocked": "[]"})
check("(setup) a raised Telegram group exception", ok, loi)
asyncio.run(chatbot_runtime._make_event_fn(gid)("nhom_nang_cap", {"chat_id": TG_OLD, "chat_id_moi": TG_NEW}))
after = chatbot_store.get_bot(gid)["ngoai_le"]
check("supergroup upgrade: the group exception now names the new id, at the same level",
      [(e["chat_id"], e["muc_quyen"], e.get("chat_type")) for e in after] == [(TG_NEW, "full", "group")], after)
check("and the upgraded group is still let in on its account", chatbot_runtime._ly_do_im_co_ban(
    chatbot_store.get_bot(gid), {"chat_id": TG_NEW, "chat_type": "supergroup", "account_id": "tg-acc-1",
                                 "mentioned": True}) == "")
check("an upgrade of a group no exception names changes nothing",
      chatbot_runtime._upgraded_exceptions(after, "-555", "-100555") is None)
check("CANARY: a private exception that happens to carry the old id is never rewritten",
      chatbot_runtime._upgraded_exceptions([dict(SAME_ID_PRIVATE, chat_id=TG_OLD)], TG_OLD, TG_NEW) is None)

# The owner switched the bot off in a raised group, then Telegram upgraded it: it must stay off under the new id.
ok, loi = chatbot_store.update_bot(gid, {"ngoai_le": json.dumps([dict(GRP, account_id="tg-acc-1", chat_id=TG_OLD)]),
                                         "xac_nhan_ngoai_le": True, "blocked": "[]", "groups": "[]",
                                         "audience": "nhom"})
check("(setup) the same raised Telegram group again", ok, loi)
ok, loi = chatbot_store.update_bot(gid, chatbot_store.allow_patch(chatbot_store.get_bot(gid), "group", TG_OLD, False))
check("(setup) the owner switches the bot off in it", ok and TG_OLD in chatbot_store.get_bot(gid)["blocked"], loi)
asyncio.run(chatbot_runtime._make_event_fn(gid)("nhom_nang_cap", {"chat_id": TG_OLD, "chat_id_moi": TG_NEW}))
off_cfg = chatbot_store.get_bot(gid)
check("supergroup upgrade: the switched-off group is blocked under its new id", TG_NEW in off_cfg["blocked"]
      and TG_OLD not in off_cfg["blocked"], off_cfg["blocked"])
check("CANARY: a raised group the owner switched off does not come back on after the upgrade",
      chatbot_runtime._ly_do_im_co_ban(off_cfg, {"chat_id": TG_NEW, "chat_type": "supergroup",
                                                 "account_id": "tg-acc-1", "mentioned": True}) == "chat_tat"
      and not chatbot_store.chat_allowed(off_cfg, "supergroup", TG_NEW, "tg-acc-1"))

conversations.cuoc_chat_cua_tai_khoan = lambda kenh, aid, q, n, **kwargs: (
    [{"external_chat_id": "6774746859990905024", "chat_type": "group", "title": "Nhà mình", "last_message_at": 5}]
    if aid == ACC and kwargs.get("chat_type") == "group" else [])
try:
    dong = chatbot_cuoc_chat.danh_sach([{"id": ACC, "channel": "zalo_personal"}], chat_type="group")
finally:
    conversations.cuoc_chat_cua_tai_khoan = _goc
check("a known group carries the account it lives on, for the Group tab of the picker",
      [(d["id"], d["loai"], d["tk"]) for d in dong] == [("6774746859990905024", "group", ACC)], dong)

# ============================================================
# 9. Search by id (2026-12-09), on the real inbox store: two people share a display name, the picker shows each
#    id under the name, and typing an id (or part of it) finds that one chat. A group is found by its id the same way.
# ============================================================
SAME_A, SAME_B, GRP_ID = "5550001112223334441", "5550001112223334442", "5550009998887776661"
for cid, ctype, sender in ((SAME_A, "private", SAME_A), (SAME_B, "private", SAME_B), (GRP_ID, "group", SAME_A)):
    ev = {"channel": "zalo_personal", "account_id": "zp-search", "account_name": "Nick", "external_chat_id": cid,
          "chat_type": ctype, "sender_type": "customer", "sender_id": sender, "sender_name": "Lan Anh",
          "text": "chào"}
    if ctype == "group":
        ev["chat_title"] = "Nhóm quảng cáo"
    check(f"(setup) inbox message {cid}", conversations.ghi_su_kien(ev).get("ok"))
ZP = [{"id": "zp-search", "channel": "zalo_personal"}]


def _found(q, kind="private"):
    return sorted(d["id"] for d in chatbot_cuoc_chat.danh_sach(ZP, q, 80, chat_type=kind))


check("by name both people named Lan Anh come back (the id under each name tells them apart)",
      _found("Lan Anh") == sorted([SAME_A, SAME_B]), _found("Lan Anh"))
check("CANARY by the full id only that person comes back", _found(SAME_A) == [SAME_A], _found(SAME_A))
check("part of the id is enough", _found(SAME_A[-7:]) == [SAME_A] and _found(SAME_B[-9:]) == [SAME_B],
      (_found(SAME_A[-7:]), _found(SAME_B[-9:])))
check("a group is found by its id on the Group tab", _found(GRP_ID, "group") == [GRP_ID], _found(GRP_ID, "group"))
check("a person's id never lists a group on the Person tab, nor the reverse",
      GRP_ID not in _found(GRP_ID) and SAME_B not in _found(SAME_B, "group"))

print()
if _fails:
    print(f"{len(_fails)} FAIL")
    sys.exit(1)
print("Tất cả xanh.")
