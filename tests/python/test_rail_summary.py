"""The side rail reads all its marks in one request (2026-12-13).

    python tests/run.py rail_summary

The rail used to ask three places every time it refreshed: unread chats, unread teams, jobs waiting for the owner. It
refreshes on load, on every chat or team event, on tab focus and once a minute from every open tab. GET /rail/summary
answers all of it at once. What this pins:

- each number is the one its own route gives (same code, so they cannot drift apart);
- `skip` (chats still running or open on screen) is honoured;
- a part that cannot be counted is left out, the rest still answers;
- rail-unread.js asks only this route.
No network, no model.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import sys
import tempfile
from pathlib import Path

STATE = tempfile.mkdtemp(prefix="javis-rail-summary-")
os.environ["JAVIS_STATE_DIR"] = STATE
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import main  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra)[:300] + "]") if extra and not cond else ""))
    if not cond:
        fails.append(name)


main.cfgmod.gate_active = lambda: False
BR = Path(tempfile.mkdtemp(prefix="javis-rail-summary-brain-"))
KB = main._brain_key(str(BR))
client = TestClient(main.app, base_url="http://127.0.0.1")
P = {"brain": str(BR)}


def summary(**extra):
    return client.get("/rail/summary", params=dict(P, **extra)).json()


r = summary()
# 2026-12-14 (owner): the rail marks chats, partners and teams only. The `tasks` part (the number next to Tasks, one day
# old) is gone from the answer, and so are its route and its counter.
check("an empty brain answers every mark with 0, and Tasks has no part",
      r == {"ok": True, "chat": 0, "workspace": 0, "teams": 0}, r)

# Chats: one unread chat of the Chat page, one unread chat with a partner.
store = main.get_store()
c1 = store.create_session(brain=KB)
store.append_message(c1, "user", "hi")
store.append_message(c1, "assistant", "hello")
(BR / "agents").mkdir(parents=True, exist_ok=True)
(BR / "agents" / "viet-email.md").write_text("---\nname: Viet email\n---\nWrites email.\n", encoding="utf-8")
a1 = store.create_session(brain=KB, channel="agent:viet-email")
store.append_message(a1, "assistant", "draft ready")
r = summary()
old = client.get("/sessions/unread-summary", params=P).json()
check("chat and partner chats: the numbers of GET /sessions/unread-summary",
      r.get("chat") == old.get("chat") >= 1 and r.get("workspace") == old.get("workspace") == 1, (r, old))
r = summary(skip=c1 + "," + a1)
old = client.get("/sessions/unread-summary", params=dict(P, skip=c1 + "," + a1)).json()
check("chats open on screen are not counted", r.get("chat") == old.get("chat") == 0 and r.get("workspace") == 0, (r, old))

# Tasks: a job the owner must approve changes nothing on the rail.
feat = main.tasks_feature
root = feat._root(str(BR))
tid = feat.store.enqueue(root, "approve me", "x", capability="files", status="ready", dedupe_title=False)
check("the job is in review", bool(feat.store.move(tid, "review")))
r = summary()
check("a job waiting for the owner adds nothing to the answer", "tasks" not in r, r)
check("the count's own route is gone", client.get("/kanban/waiting", params=P).status_code == 404
      and not hasattr(feat.store, "count_waiting_owner"))

# Teams: the same counter as GET /teams/unread.
api = main._TEAM_API
real = api.unread_teams
api.unread_teams = lambda brain: 2 if str(brain) == str(BR) else 0
try:
    r = summary()
    old = client.get("/teams/unread", params=P).json()
    check("teams: the number of GET /teams/unread", r.get("teams") == old.get("teams") == 2, (r, old))

    def broken(_brain):
        raise RuntimeError("team store locked")
    api.unread_teams = broken
    res = client.get("/rail/summary", params=P)
    r = res.json()
    check("a part that cannot be counted is left out, the rest still answers",
          res.status_code == 200 and "teams" not in r and r.get("workspace") == 1
          and r.get("ok") is True, r)
finally:
    api.unread_teams = real
check("a brain that is not there has no unread team", api.unread_teams(str(BR / "nowhere")) == 0)

# The dashboard asks only this route.
ru = (Path(ROOT) / "dashboard" / "rail-unread.js").read_text(encoding="utf-8")
code = ru.split("(function () {", 1)[1]
owners, theirs = code.split("function refresh()", 1)[1].split("function refreshMember(", 1)
theirs = theirs.split("\n  }\n", 1)[0]
check("rail-unread.js makes one request per refresh",
      owners.count("getJson(") == 1 and '"/rail/summary?brain=" + b + skip' in owners
      and "/sessions/unread-summary" not in code and '"/teams/unread' not in code and "/kanban/waiting" not in code)
check("a member's menu asks for its own teams alone",
      theirs.count("getJson(") == 1 and 'getJson("/me/teams/unread")' in theirs and code.count("getJson(") == 3)
check("a missing answer or a missing part keeps what the rail shows",
      "if (!d) return;" in code and 'has("chat") ?' in code and 'has("workspace") ?' in code and 'has("teams") ?' in code)
check("rail-unread.js reads nothing about Tasks", "tasks" not in code and "st.counts" not in code)

print()
print("FAIL" if fails else "PASS", f"({len(fails)} failed)")
raise SystemExit(1 if fails else 0)
