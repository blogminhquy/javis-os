"""POST /hub/inbox-copy: a script of a brain asks for its own copy of the customer inbox (brain_inbox.py, 2026-12-24).

    python tests/run.py brain_inbox_route

The route is open without sign-in like /hub/mcp, so it holds itself: this machine only, and the hub's token. What it says is
a path. test_brain_inbox.py covers what the copy holds and who can open it.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-inbox-route-")).resolve()
os.environ.update(JAVIS_STATE_DIR=str(_TMP / "state"), BRAINS_DIR=str(_TMP / "brains"), JAVIS_ALLOWED_HOSTS="testserver,127.0.0.1")
A, B = _TMP / "brains" / "Brain Default", _TMP / "brains" / "Shop"
for d in (_TMP / "state", A, B):
    d.mkdir(parents=True)

import brain_inbox  # noqa: E402
import channel_accounts  # noqa: E402
import conversations  # noqa: E402
import main  # noqa: E402
import mcp_hub  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

_fails = []


def check(name, cond, extra=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or extra is None else f"  [{extra}]"))
    if not cond:
        _fails.append(name)


key = {"Authorization": "Bearer " + mcp_hub.hub_token()}
here = TestClient(main.app, client=("127.0.0.1", 5000))
away = TestClient(main.app, client=("203.0.113.7", 5000))
ask = lambda c=here, h=key, **k: c.post("/hub/inbox-copy", headers=h, **({"json": {"brain": str(A)}} | k))   # noqa: E731

real, brain_inbox.source = brain_inbox.source, lambda: _TMP / "none.sqlite3"
r = ask()
check("no inbox on this Javis yet: said", r.status_code == 500 and "no inbox" in r.json()["error"], r.text)
brain_inbox.source = real
for acc, text in (("a", "words of A"), ("b", "words of B")):
    conversations.ghi_su_kien({"channel": "zalo_personal", "account_id": acc, "external_chat_id": acc, "sender_id": acc,
                               "text": text, "sender_type": "customer", "external_message_id": acc})
channel_accounts.brain_owners = lambda: {"zalo_personal:a": f"path:{A}", "zalo_personal:b": f"path:{B}"}
r = ask()
check("the path of its copy", r.status_code == 200 and Path(r.json()["copy"]).parent == brain_inbox.folder(A) and set(r.json()) == {"ok", "copy"}, r.text)
check("made by then, with its own chats", sqlite3.connect(r.json()["copy"]).execute("SELECT text FROM messages").fetchall() == [("words of A",)])
check("nothing of the inbox in the answer", "words" not in r.text)
check("no token, a wrong one", ask(h={}).status_code == 401 and ask(h={"Authorization": "Bearer x"}).status_code == 401)
check("another machine, and one that comes through a proxy", ask(away).status_code == 403
      and ask(h=key | {"X-Forwarded-For": "203.0.113.7"}).status_code == 403)
for what, body in (("a folder that is no brain", {"json": {"brain": str(_TMP / "state")}}), ("none", {"json": {}}),
                   ("not JSON", {"json": None, "content": b"x"}), ("a list", {"json": ["x"]})):
    check(f"{what}: refused, and no copy is made", ask(**body).status_code == 404 and len(brain_inbox._there()) == 1, ask(**body).text)

print()
if _fails:
    print(f"{len(_fails)} FAILED: " + "; ".join(_fails))
    sys.exit(1)
print("ALL PASS")
