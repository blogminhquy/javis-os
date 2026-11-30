"""Phone and email of a customer chat, apart and editable (2026-11-30).

    python tests/run.py inbox_contact_edit      (no network)

The Info panel shows the phone and the email on two lines, each with a pencil. Guarded:
  1. Customer messages fill both: the phone stays in `contact` (the list and the "has phone" filter read it), the
     email goes in `email`, and an email that comes later never pushes out a phone the customer left.
  2. The owner's edit (`set_contact`, POST /conversations/{id}/contact): a phone in any usual spelling, a foreign
     number kept as digits, an email lowercased; an empty box clears; anything else is refused and nothing changes.
     Clearing the phone leaves the email as the chat's contact.
  3. An old store gets the `email` column, seeded from `contact` and from the customers' own messages.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

_STATE = tempfile.mkdtemp(prefix="javis-inbox-contact-")
os.environ["JAVIS_STATE_DIR"] = _STATE
os.environ["JAVIS_SESSIONS_DB"] = str(Path(_STATE) / "sessions.db")
os.environ["BRAINS_DIR"] = str(Path(_STATE) / "brains")
os.environ["JAVIS_ALLOWED_HOSTS"] = "testserver"
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import conversations  # noqa: E402

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra) + "]") if extra and not cond else ""))
    if not cond:
        _fails.append(name)


if _STATE not in str(conversations.DB_PATH):
    print(f"FAIL the inbox store is not in the temp dir: {conversations.DB_PATH}. STOP.")
    sys.exit(1)


def msg(chat, text, sender="customer", ts=1000.0):
    r = conversations.ghi_su_kien({"channel": "messenger", "account_id": "p1", "external_chat_id": chat,
                                   "chat_type": "private", "sender_type": sender, "sender_id": chat,
                                   "sender_name": "Khách", "text": text, "external_message_id": f"{chat}-{ts}",
                                   "created_at": ts})
    assert r["ok"], r
    return r["conversation_id"]


def row(cid):
    c = conversations.chi_tiet(cid)
    return c["contact"], c["email"]


# ---- 1. customer messages ----
a = msg("a", "mail em là Lan@Shop.vn", ts=1)
check("an email alone: it is the contact and the email", row(a) == ("lan@shop.vn", "lan@shop.vn"), row(a))
msg("a", "số em 0912 345 678", ts=2)
check("a phone then: the contact, the email kept", row(a) == ("0912345678", "lan@shop.vn"), row(a))
msg("a", "đổi mail sang moi@shop.vn nhé", ts=3)
check("a later email never pushes out the phone", row(a) == ("0912345678", "moi@shop.vn"), row(a))
msg("a", "Bot: email shop là bot@shop.vn", sender="ai", ts=4)
check("an email in a bot message does not count", row(a) == ("0912345678", "moi@shop.vn"), row(a))
check("phone_of / email_of read the row", conversations.phone_of(conversations.chi_tiet(a)) == "0912345678"
      and conversations.email_of(conversations.chi_tiet(a)) == "moi@shop.vn")
check("a row from before the email column still shows its email",
      conversations.email_of({"contact": "x@y.vn", "email": ""}) == "x@y.vn" and conversations.phone_of({"contact": "x@y.vn"}) == "")

# ---- 2. the owner's edit ----
b = msg("b", "hỏi giá", ts=5)
r = conversations.set_contact(b, "phone", "+84 987 654 321")
check("a phone in any spelling", r.get("ok") and row(b) == ("0987654321", ""), (r, row(b)))
r = conversations.set_contact(b, "email", " Khach@Gmail.COM ")
check("an email, lowercased; the phone stays the contact", r.get("ok") and row(b) == ("0987654321", "khach@gmail.com"), row(b))
r = conversations.set_contact(b, "phone", "abc 123")
check("not a phone: refused, nothing changes", not r.get("ok") and r.get("code") == "invalid"
      and row(b) == ("0987654321", "khach@gmail.com"), (r, row(b)))
r = conversations.set_contact(b, "email", "khach@")
check("not an email: refused", not r.get("ok") and r.get("code") == "invalid", r)
r = conversations.set_contact(b, "phone", "+44 20 7946 0958")
check("a foreign number is kept as digits", r.get("ok") and row(b)[0] == "+442079460958", row(b))
r = conversations.set_contact(b, "phone", "")
check("clearing the phone leaves the email as the contact", r.get("ok") and row(b) == ("khach@gmail.com", "khach@gmail.com"), row(b))
check("the 'has phone' filter follows", not conversations.is_phone_contact(row(b)[0]))
r = conversations.set_contact(b, "email", "")
check("clearing both empties the contact", r.get("ok") and row(b) == ("", ""), row(b))
check("an unknown field is refused", conversations.set_contact(b, "address", "x").get("code") == "bad_field")
check("a missing chat is not found", conversations.set_contact(99999, "phone", "0912345678").get("code") == "not_found")

from fastapi.testclient import TestClient  # noqa: E402
import main  # noqa: E402

cl = TestClient(main.app)
r = cl.post(f"/conversations/{b}/contact", data={"field": "phone", "value": "0912.000.111"})
j = r.json()
check("the route saves and returns the chat", r.status_code == 200 and j.get("phone") == "0912000111"
      and (j.get("conversation") or {}).get("contact") == "0912000111", j)
r = cl.post(f"/conversations/{b}/contact", data={"field": "email", "value": "khong-phai-email"})
check("the route refuses a bad value with its reason", r.status_code == 400 and r.json().get("error"), r.text)
check("the route says 404 for a missing chat",
      cl.post("/conversations/99999/contact", data={"field": "phone", "value": "0912000111"}).status_code == 404)

# ---- 3. an old store ----
old = Path(_STATE) / "old-store.db"
db = sqlite3.connect(str(old))
db.executescript(conversations._SCHEMA.split("CREATE TABLE IF NOT EXISTS inbox_tags")[0])
cols = {r[1] for r in db.execute("PRAGMA table_info(conversations)").fetchall()}
if "email" in cols:
    print("FAIL the base schema already has `email`: the upgrade below is not exercised")
    _fails.append("schema")
db.execute("INSERT INTO channel_accounts(id, channel, external_account_id, created_at, updated_at)"
           " VALUES('zalo_personal:z','zalo_personal','z',1,1)")
for i, t in ((1, "Mail only"), (2, "Phone and mail")):
    db.execute("INSERT INTO conversations(channel_account_id, external_chat_id, title, created_at, updated_at)"
               " VALUES('zalo_personal:z',?,?,1,1)", (f"c{i}", t))
db.execute("INSERT INTO messages(conversation_id, sender_type, text, created_at) VALUES(1,'customer','a@b.vn',1)")
db.execute("INSERT INTO messages(conversation_id, sender_type, text, created_at) VALUES(2,'customer','mail C@D.vn',1)")
db.execute("INSERT INTO messages(conversation_id, sender_type, text, created_at) VALUES(2,'customer','sdt 0912000333',2)")
db.commit()
db.close()
_orig = conversations.DB_PATH
conversations.close()
conversations.DB_PATH = old
try:
    cx = conversations._conn()
    rows = {r["title"]: (r["contact"], r["email"]) for r in cx.execute("SELECT title, contact, email FROM conversations")}
    check("an old store gets the email column, from the contact", rows.get("Mail only") == ("a@b.vn", "a@b.vn"), rows)
    check("and from the messages when the contact is a phone", rows.get("Phone and mail") == ("0912000333", "c@d.vn"), rows)
finally:
    conversations.close()
    conversations.DB_PATH = _orig

if _fails:
    print(f"\nFAIL {len(_fails)}: " + ", ".join(_fails))
    sys.exit(1)
print("\nOK - test_inbox_contact_edit: all pass")
