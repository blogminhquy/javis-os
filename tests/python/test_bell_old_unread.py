"""The bell lists every unread notice its red badge counts (2026-12-27).

    python tests/python/test_bell_old_unread.py

The panel asked for the newest 40 notices and the badge counted every unread one. Newer notices that Javis Core had
filed as read or filtered pushed an older unread one out of the 40, so the badge stayed on with nothing to press.
"""
import json
import os
import tempfile

from _paths import ROOT, SERVER  # noqa: F401

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-bell-")

import inbox  # noqa: E402
import main  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

fails = []


def check(name, cond, detail=None):
    print(("PASS: " if cond else "FAIL: ") + name + ("" if cond or detail is None else f"  [{detail}]"))
    if not cond:
        fails.append(name)


def put(rows):
    inbox.STORE.write_text(json.dumps({"version": 1, "items": rows}), encoding="utf-8")


def row(i, **more):
    return {"id": f"n{i}", "kind": "report", "title": f"Notice {i}", "body": "x", "ts": float(i), "read": False, **more}


# 3 old unread notices, one of them another account's, then 60 newer ones already read.
put([row(1), row(2), row(3, user_id="lan")] + [row(i, read=True, filtered=True) for i in range(10, 70)])

check("a plain list still stops at its limit", len(inbox.danh_sach(40, user="owner")) == 40)
mine = inbox.danh_sach(40, user="owner", all_unread=True)
check("the bell's list adds the older unread ones, newest first",
      [x["id"] for x in mine[40:]] == ["n2", "n1"] and len(mine) == 42, [x["id"] for x in mine[40:]])
check("never another account's", "n3" not in {x["id"] for x in mine})

put([row(1, body="y" * 5000)] + [row(i, read=True, body="z" * 5000) for i in range(10, 70)])
mine = inbox.danh_sach(40, user="owner", all_unread=True)
check("an older unread one brings the start of its text only, the page itself the whole text",
      len(mine[40]["body"]) == inbox.OLD_BODY_CHARS and len(mine[0]["body"]) == 5000, [len(x["body"]) for x in mine[-2:]])
check("and the stored text is untouched", len(inbox.danh_sach(100, user="owner")[-1]["body"]) == 5000)
put([row(1), row(2), row(3, user_id="lan")] + [row(i, read=True, filtered=True) for i in range(10, 70)])

main.cfgmod.gate_active = lambda: False
client = TestClient(main.app, base_url="http://127.0.0.1")
d = client.get("/inbox?limit=40").json()
shown = [x for x in d["items"] if not x["read"]]
check("the badge number equals the unread notices in the list", d["unread"] == len(shown) == 2, (d["unread"], len(shown)))
r = client.post("/inbox/read", json={"ids": [x["id"] for x in shown]}).json()
check("reading what the list shows turns the badge off", r["changed"] == 2 and r["unread"] == 0, r)

# "Read all" of one kind sends every id it shows, which can now be more than 100.
put([row(i) for i in range(1, 151)])
check("a long list of ids is read in one go", inbox.mark_read_many([f"n{i}" for i in range(1, 151)], "owner") == 150
      and inbox.so_chua_doc("owner") == 0, inbox.so_chua_doc("owner"))

print()
if fails:
    print(f"FAIL - test_bell_old_unread: {len(fails)}")
    raise SystemExit(1)
print("OK - test_bell_old_unread: all pass")
