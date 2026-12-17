"""The Chatbot pages of one brain show only that brain's channels, bots and customer chats (#2452).

    python tests/run.py inbox_brain_isolation      (no network, fake Zalo connections)

The bug: a personal Zalo connected to a bot of Brain A showed, with the bot's name and every customer chat, on the
Channels and Conversations tabs of Brain B with "All brains" off. A personal Zalo connection lives on the Apps page and
has no brain of its own, and the filter only left out accounts known to belong to another brain, so it stayed in every
brain. Accounts with no brain at all showed in every brain too.

Ownership now (`channel_accounts.brain_owners`): the account's own brain, else the brain of the bot serving it, else the
brain of the last bot that wrote in its chats. Nothing assigned = the default brain, so old records stay visible there
and under "All brains", and nowhere else.

Pinned here, both directions:
  1. Brain B sees neither Brain A's personal Zalo card nor its bot name nor its chats; Brain A sees neither of B's
  2. "All brains" (no brain) shows every account and every chat
  3. records with no owner (an account with no brain, a Zalo with no bot, chats of a deleted account) show in the
     default brain and under "All brains", not in A or B
  4. chats of an account left without a bot follow the brain of the bot that answered them
  5. the Stats tab: numbers and account picker of the open brain only
  6. the inbox tools (inbox_find, inbox_reply) of a chat in Brain B do not reach Brain A's customers, and back
  7. the dashboard sends the open brain to the Stats tab unless "All brains" is on
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import importlib.util
import json
import os
import sys
import tempfile
from pathlib import Path

_STATE = tempfile.mkdtemp(prefix="javis-inbox-isol-")
os.environ["JAVIS_STATE_DIR"] = _STATE
os.environ["JAVIS_SESSIONS_DB"] = str(Path(_STATE) / "sessions.db")
os.environ["BRAINS_DIR"] = str(Path(_STATE) / "brains")
os.environ["JAVIS_ALLOWED_HOSTS"] = "testserver"
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import channel_accounts  # noqa: E402
import chatbot_store  # noqa: E402
import conversations  # noqa: E402
import zalo_personal_channel as zc  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra)[:300] + "]") if extra and not cond else ""))
    if not cond:
        fails.append(name)


if _STATE not in str(conversations.DB_PATH):
    print(f"FAIL the inbox store is not in the temp dir: {conversations.DB_PATH}. STOP.")
    sys.exit(1)

from fastapi.testclient import TestClient  # noqa: E402
import main  # noqa: E402

cl = TestClient(main.app)
brains = Path(os.environ["BRAINS_DIR"])
A = brains / "Brain A"
B = brains / "Brain B"
for d in (A, B):
    d.mkdir(parents=True, exist_ok=True)
DEFAULT = Path(main._default_brain_dir())

# Three personal Zalo connections on the Apps page: one for a bot of A, one for a bot of B, one with no bot.
zc._ket_noi = lambda: [{"id": "zp-a", "label": "Zalo Shop A", "connector_id": "zalo"},
                       {"id": "zp-b", "label": "Zalo Shop B", "connector_id": "zalo"},
                       {"id": "zp-free", "label": "Zalo chưa gắn", "connector_id": "zalo"}]

bot_a, err_a = chatbot_store.create_bot({"name": "Bot Lan A", "agent_slug": "lan", "brain": str(A),
                                         "account_ids": ["zp-a"], "muc_quyen": "suggest"})
bot_b, err_b = chatbot_store.create_bot({"name": "Bot Minh B", "agent_slug": "minh", "brain": "path:" + str(B),
                                         "account_ids": ["zp-b"], "muc_quyen": "suggest"})
tg_a, _ = channel_accounts.create_account({"channel": "telegram", "token": "111:aaa", "label": "Telegram A",
                                           "bot_username": "a_bot", "brain": str(A)})
loose, _ = channel_accounts.create_account({"channel": "telegram", "token": "333:ccc", "label": "Chưa gán",
                                            "bot_username": "loose_bot"})
check("(setup) two bots and two token accounts", bot_a and bot_b and tg_a and loose, (err_a, err_b))


def say(channel, account_id, chat, text, bot_id=""):
    conversations.ghi_su_kien({"channel": channel, "account_id": account_id, "external_chat_id": chat,
                               "chat_type": "private", "sender_type": "customer", "sender_id": "k" + chat,
                               "sender_name": "Khách " + chat, "text": text, "bot_id": bot_id})


say("zalo_personal", "zp-a", "c-za", "Shop A còn hàng không?", bot_a)
say("zalo_personal", "zp-b", "c-zb", "Shop B mở cửa mấy giờ?", bot_b)
say("telegram", tg_a, "c-tga", "Telegram A đây")
say("zalo_personal", "zp-free", "c-zfree", "Zalo chưa gắn bot")
say("telegram", loose, "c-loose", "Xin chào")
say("telegram", "acc_deleted", "c-gone", "Tin cũ")
# An old Zalo whose connection and bot binding are gone; the last bot that answered there was A's.
say("zalo_personal", "zp-old", "c-zold", "Hỏi từ hồi trước", bot_a)

OWN_A = {"c-za", "c-tga", "c-zold"}
OWN_B = {"c-zb"}
LEGACY = {"c-zfree", "c-loose", "c-gone"}
EVERY = OWN_A | OWN_B | LEGACY


def chats(q):
    d = cl.get("/conversations?limit=50" + q).json()
    return {x["external_chat_id"] for x in d.get("items", [])}, d


def accounts(q):
    d = cl.get("/channels/accounts" + q).json()
    return {a["id"]: a for a in d.get("accounts", [])}


qa, qb, qd = "&brain=" + str(A), "&brain=" + str(B), "&brain=brain"

# ---- 1. conversations, both directions ----
got_b, d_b = chats(qb)
check("1. Brain B lists its own Zalo chat", OWN_B <= got_b, got_b)
check("1. Brain B lists none of Brain A's chats (personal Zalo included)", not (got_b & OWN_A), got_b)
check("1. Brain B's bot facet has no Brain A bot", bot_a not in (d_b.get("facets") or {}).get("bots", {}), d_b.get("facets"))
check("1. Brain B's rows never name Brain A's bot", all(x.get("bot_name") != "Bot Lan A" for x in d_b["items"]))
check("1. Brain B's total counts only its chats", d_b.get("total") == len(got_b), (d_b.get("total"), got_b))
got_a, d_a = chats(qa)
check("1. Brain A lists its own chats", OWN_A <= got_a, got_a)
check("1. Brain A lists none of Brain B's chats", not (got_a & OWN_B), got_a)
got_a2, _ = chats("&brain=path:" + str(A))
check("1. the 'path:' spelling of Brain A gives the same list", got_a2 == got_a, (got_a2, got_a))
you_b = (d_b.get("who_counts") or {}).get("you_by_account") or {}
check("1. 'needs you' per account in B has no account of A", not any(k.endswith((":zp-a", ":" + tg_a)) for k in you_b), you_b)

# ---- 1. channel accounts, both directions ----
acc_b = accounts("?brain=" + str(B))
check("1. Brain B's Channels tab shows its Zalo", "zp-b" in acc_b, list(acc_b))
check("1. Brain B's Channels tab does not show Brain A's Zalo or Telegram", not ({"zp-a", tg_a} & set(acc_b)), list(acc_b))
check("1. no card in Brain B names Brain A's bot", all(a.get("bot_name") != "Bot Lan A" for a in acc_b.values()))
acc_a = accounts("?brain=" + str(A))
check("1. Brain A's Channels tab shows its Zalo and Telegram", {"zp-a", tg_a} <= set(acc_a), list(acc_a))
check("1. Brain A's Channels tab does not show Brain B's Zalo", "zp-b" not in acc_a, list(acc_a))
check("1. a personal Zalo card carries its bot's brain", (acc_a.get("zp-a") or {}).get("brain") == str(A), acc_a.get("zp-a"))

# ---- 2. All brains ----
got_all, _ = chats("")
check("2. without brain every chat comes back", EVERY <= got_all, got_all)
acc_all = accounts("?brain=" + str(B) + "&tat_ca=1")
check("2. 'All brains' shows every account", {"zp-a", "zp-b", "zp-free", tg_a, loose} <= set(acc_all), list(acc_all))

# ---- 3. records with no owner: the default brain ----
got_d, _ = chats(qd)
check("3. the default brain lists chats nothing assigns", LEGACY <= got_d, got_d)
check("3. and neither A's nor B's", not (got_d & (OWN_A | OWN_B)), got_d)
got_d2, _ = chats("&brain=" + str(DEFAULT))
check("3. the default brain by its folder gives the same list", got_d2 == got_d, (got_d2, got_d))
check("3. Brain A and B do not list them", not (got_a & LEGACY) and not (got_b & LEGACY), (got_a, got_b))
acc_d = accounts("?brain=brain")
check("3. the default brain shows the Zalo with no bot and the account with no brain", {"zp-free", loose} <= set(acc_d),
      list(acc_d))
check("3. Brain B does not", not ({"zp-free", loose} & set(acc_b)), list(acc_b))
check("3. list_accounts(brain) follows the same rule",
      [a["id"] for a in channel_accounts.list_accounts("telegram", brain="brain")] == [loose]
      and [a["id"] for a in channel_accounts.list_accounts("telegram", brain=str(A))] == [tg_a])

# ---- 4. a Zalo left without a bot keeps the brain of the bot that answered there ----
check("4. the old Zalo chat stays in Brain A", "c-zold" in got_a and "c-zold" not in got_d, (got_a, got_d))
owners = channel_accounts.brain_owners()
check("4. owners: Zalo of A, Zalo of B, nobody for the free one",
      owners.get("zalo_personal:zp-a") == str(A) and owners.get("zalo_personal:zp-b") == "path:" + str(B)
      and owners.get("zalo_personal:zp-free", "") == "", owners)
check("helper: empty brain means no filter", channel_accounts.keys_of_other_brains("") == [])

# ---- 5. Stats tab ----
st_b = cl.get("/conversations/insights?days=7&brain=" + str(B)).json()
check("5. Brain B's stats count only its customer message", st_b["now"]["customer"] == 1, st_b["now"]["customer"])
check("5. Brain B's account picker lists only its account",
      [a["id"] for a in st_b["accounts"]] == ["zalo_personal:zp-b"], st_b["accounts"])
check("5. Brain B's stats name no bot of A", bot_a not in st_b["bot_names"], st_b["bot_names"])
st_all = cl.get("/conversations/insights?days=7").json()
check("5. without brain the stats count everything", st_all["now"]["customer"] == len(EVERY), st_all["now"]["customer"])
st_pick = cl.get("/conversations/insights?days=7&brain=" + str(B) + "&account=zalo_personal:zp-a").json()
check("5. Brain B cannot pick Brain A's account in the stats", st_pick["account"] == "" and st_pick["now"]["customer"] == 1,
      (st_pick["account"], st_pick["now"]["customer"]))

# ---- 6. inbox tools ----
spec = importlib.util.spec_from_file_location("inbox_reply_plugin_isol", ROOT / "system/plugins/inbox-reply/plugin.py")
plug = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plug)


class Ctx:
    def __init__(self, root):
        self.vault_root = str(root)


def found(root, **args):
    out = asyncio.run(plug._find(args, Ctx(root)))
    return {c["customer"] for c in json.loads(out)["conversations"]} if out.startswith("{") else out


def conv_id(chat):
    return next(x["id"] for x in conversations.danh_sach(limit=50) if x["external_chat_id"] == chat)


in_b = found(B)
check("6. inbox_find in Brain B finds its customer", "Khách c-zb" in in_b, in_b)
check("6. inbox_find in Brain B finds no customer of A or the default brain",
      not ({"Khách c-za", "Khách c-tga", "Khách c-zold"} | {"Khách " + c for c in LEGACY}) & in_b, in_b)
in_a = found(A)
check("6. inbox_find in Brain A finds no customer of B", "Khách c-zb" not in in_a and "Khách c-za" in in_a, in_a)
check("6. inbox_find in Brain B cannot open Brain A's chat by id",
      found(B, conversation_id=conv_id("c-za")).startswith("ERROR"))
out = asyncio.run(plug._send_reply({"conversation_id": conv_id("c-za"), "text": "chào"}, Ctx(B)))
check("6. inbox_reply in Brain B cannot write to Brain A's customer", out.startswith("ERROR: no conversation"), out)
in_d = found(DEFAULT)
check("6. inbox_find in the default brain finds the unassigned chats", {"Khách " + c for c in LEGACY} <= in_d, in_d)

# ---- 7. dashboard ----
js = (ROOT / "dashboard" / "inbox-stats.js").read_text(encoding="utf-8")
check("7. the Stats tab sends the open brain", "C.brainParam()" in js)
cjs = (ROOT / "dashboard" / "conversations.js").read_text(encoding="utf-8")
check("7. the page hands brainParam to its tabs", "brainParam: brainParam," in cjs)

for rel in ("server/channel_accounts.py", "server/conversations.py", "server/routes/channels.py",
            "server/routes/conversations.py", "dashboard/inbox-stats.js", "tests/python/test_inbox_brain_isolation.py"):
    s = (ROOT / rel).read_text(encoding="utf-8")
    check(f"{rel} has no long dash", chr(0x2014) not in s and chr(0x2013) not in s)

if fails:
    raise SystemExit(f"{len(fails)} check(s) failed: {fails}")
print("all ok")
