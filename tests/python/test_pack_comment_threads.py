"""A Store pack channel can bring public comment threads into the inbox (2026-12-15, Pancake comments).

    python tests/run.py pack_comment_threads

No network. A pack channel declares `COMMENT_CHAT_PREFIX = "cmt:"`; then:
1. the registry hands the prefix out, and refuses a malformed one,
2. a chat with that prefix is a comment thread (row flag, Comments filter, no customer profile); a private chat of the
   same channel and a "cmt:" chat of another pack channel are not,
3. the inbox passes the Reply target (`reply_comment`) to that channel's `gui`, and to no channel without a prefix,
4. a manual bot turn in such a thread gets the pack's comment note,
5. the dashboard draws such a row as a comment and a select-type account setting as a select.
"""
from _paths import ROOT, SERVER  # noqa: F401
import asyncio
import json
import os
import tempfile
from pathlib import Path

STATE = tempfile.mkdtemp(prefix="javis-pack-comments-")
os.environ["JAVIS_STATE_DIR"] = STATE

import main  # noqa: E402,F401
import packs  # noqa: E402
import channels  # noqa: E402
import conversations  # noqa: E402
import chatbot_runtime  # noqa: E402
from routes import conversations as conv_routes  # noqa: E402
from plugins_host import _digest_thu_muc  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra)[:400] + "]") if extra and not cond else ""))
    if not cond:
        fails.append(name)


SENT = []
WITH_PREFIX = '''
from channels import KenhSpec
SPEC = KenhSpec(id="cmtdemo", nhan="Comment Demo", kind="bot", nang_luc={"gui_chu": True})
COMMENT_CHAT_PREFIX = "cmt:"
SENT = []

def comment_note(chat_id):
    return "PUBLIC REPLY under " + chat_id

async def gui(tk, chat_id, text, chat_type="private", **extra):
    SENT.append((chat_id, text, extra))
    return True, ""

class Transport:
    pass
'''
NO_PREFIX = '''
from channels import KenhSpec
SPEC = KenhSpec(id="plaindemo", nhan="Plain Demo", kind="bot", nang_luc={"gui_chu": True})
COMMENT_CHAT_PREFIX = "Bad Prefix"
SENT = []

async def gui(tk, chat_id, text, chat_type="private", **extra):
    SENT.append((chat_id, text, extra))
    return True, ""

class Transport:
    pass
'''
ledger = {}
for pid, name, code in (("cmt-demo-pack", "cmtdemo", WITH_PREFIX), ("plain-demo-pack", "plaindemo", NO_PREFIX)):
    d = Path(STATE) / "packs" / pid
    (d / "channels").mkdir(parents=True)
    (d / "javis-pack.yaml").write_text(
        f"format: javis-pack\nspec: 1\nid: {pid}\nversion: 1.0.0\nname: {{vi: D, en: D}}\ndescription: {{vi: D}}\n"
        f"compat: {{app: \">=0.1.0\"}}\nprovides:\n  channels: [channels/{name}.py]\n", encoding="utf-8")
    (d / "channels" / f"{name}.py").write_text(code, encoding="utf-8")
    ledger[pid] = {"enabled": True, "code_digest": _digest_thu_muc(d)}
packs.LEDGER.write_text(json.dumps(ledger))
packs.invalidate()

# ---- 1. registry ----------------------------------------------------------------------------------------------------
check("1. the pack channel loads", channels.spec("cmtdemo") is not None, channels.ids())
check("1. its comment prefix is handed out", channels.comment_prefix("cmtdemo") == "cmt:")
check("1. a malformed prefix is refused", channels.comment_prefix("plaindemo") == "")
check("1. a core channel has no pack prefix", channels.comment_prefix("messenger") == "")
check("1. the prefix map lists only the valid one", channels.comment_prefixes() == {"cmtdemo": "cmt:"},
      channels.comment_prefixes())


# ---- 2. comment threads in the store --------------------------------------------------------------------------------
def put(channel, chat, text, mid):
    r = conversations.ghi_su_kien({"channel": channel, "account_id": "acc-1", "account_name": "Shop",
                                   "external_chat_id": chat, "chat_type": "private", "chat_title": "x",
                                   "sender_type": "customer", "sender_id": "cus-" + mid, "sender_name": "Chị Lan",
                                   "message_type": "text", "text": text, "external_message_id": mid,
                                   "message_id": mid})
    return int(r.get("conversation_id") or 0)


cmt = put("cmtdemo", "cmt:111_222", "Giá bao nhiêu vậy shop?", "c-1")
dm = put("cmtdemo", "page_555", "Shop ơi", "m-1")
other = put("plaindemo", "cmt:333_444", "Hello", "c-2")
check("2. the three chats are stored", cmt and dm and other, (cmt, dm, other))
row = conversations.chi_tiet(cmt)
check("2. the prefixed chat is a comment thread", conversations.is_comment_chat(row))
check("2. the row says so to the dashboard", row.get("is_comment") is True, row.get("is_comment"))
check("2. a private chat of the same channel is not", not conversations.is_comment_chat(conversations.chi_tiet(dm)))
check("2. a cmt: chat of a channel without a valid prefix is not",
      not conversations.is_comment_chat(conversations.chi_tiet(other)))
ids_c = {c["id"] for c in conversations.danh_sach(kind="comment", limit=50)}
ids_m = {c["id"] for c in conversations.danh_sach(kind="message", limit=50)}
check("2. the Comments filter keeps the thread", cmt in ids_c and dm not in ids_c and other not in ids_c, ids_c)
check("2. the Messages filter keeps the others", cmt not in ids_m and dm in ids_m and other in ids_m, ids_m)
check("2. a comment thread has no customer profile", not conversations.is_profile_chat(row)
      and conversations.is_profile_chat(conversations.chi_tiet(dm)))
prof = {r[0] for r in conversations._conn().execute(
    "SELECT c.id FROM conversations c WHERE " + conversations._profile_chat_sql()).fetchall()}
check("2. the profile SQL agrees", cmt not in prof and dm in prof, prof)

# ---- 3. the Reply target reaches the pack's gui --------------------------------------------------------------------
m_cmt = channels.module("cmtdemo")
m_plain = channels.module("plaindemo")
target = {"id": "c-1", "name": "Chị Lan"}
ok, _ = asyncio.run(conv_routes._gui_tin(conversations.chi_tiet(cmt), "Dạ 150k ạ", reply_comment=target))
check("3. a reply in the thread is sent", ok and m_cmt.SENT, m_cmt.SENT)
check("3. with the comment it answers", m_cmt.SENT and m_cmt.SENT[-1][2].get("reply_comment") == target,
      m_cmt.SENT[-1:] if m_cmt.SENT else None)
asyncio.run(conv_routes._gui_tin(conversations.chi_tiet(dm), "Dạ", reply_comment=target))
check("3. a private chat gets no Reply target", m_cmt.SENT[-1][2] == {}, m_cmt.SENT[-1:])
asyncio.run(conv_routes._gui_tin(conversations.chi_tiet(other), "Hi", reply_comment=target))
check("3. a channel without a prefix never gets the argument", m_plain.SENT and m_plain.SENT[-1][2] == {},
      m_plain.SENT)

# ---- 4. manual bot turn note ----------------------------------------------------------------------------------------
last = (conversations.tin_nhan(cmt, limit=5) or [{}])[-1]
meta = chatbot_runtime.manual_meta(conversations.chi_tiet(cmt), last)
check("4. a manual turn in the thread gets the pack's comment note",
      meta.get("ghi_chu_dau") == "PUBLIC REPLY under cmt:111_222", meta.get("ghi_chu_dau"))
check("4. and knows the comment it answers", meta.get("comment") is True and meta.get("comment_id") == "c-1",
      (meta.get("comment"), meta.get("comment_id")))
meta_dm = chatbot_runtime.manual_meta(conversations.chi_tiet(dm), (conversations.tin_nhan(dm, limit=5) or [{}])[-1])
check("4. a private chat gets none", not meta_dm.get("ghi_chu_dau") and not meta_dm.get("comment"), meta_dm)

# ---- 5. dashboard -----------------------------------------------------------------------------------------------------
js = (Path(ROOT) / "dashboard" / "conversations.js").read_text(encoding="utf-8")
check("5. a row marked is_comment is a comment thread", 'c && c.is_comment ? "pkc" : ""' in js
      and 'k === "pkc"; }' in js)
check("5. its chip names the network", '"ht.net_comment"' in js)
check("5. a setting with options is drawn as a select", "Array.isArray(f.options)" in js
      and '<select class="ht-cai-dat"' in js)
check("5. a webhook that is optional is not told it needs HTTPS", "r.https || r.https_optional" in js)
for lang in ("vi", "en"):
    d = json.loads((Path(ROOT) / "dashboard" / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))
    check(f"5. {lang} has the comment chip words", "{network}" in d.get("ht.net_comment", "") and d.get("ht.comment"))

print()
print("FAIL" if fails else "OK", f"({len(fails)} failed)" if fails else "")
raise SystemExit(1 if fails else 0)
