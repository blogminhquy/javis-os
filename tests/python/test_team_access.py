"""The Team page for everyone: a decision for every route (server/team_access.py, 2026-12-31).

    python tests/run.py team_access -v

The owner's Team page and the page of any other person are one page. A new Team feature therefore needs one more
decision, "who gets it", and this test asks for it:

1. Every `/teams` route the server serves has a line in team_access.ROUTES, and the table names no route that is gone.
2. A route that is not CLOSED has its twin under `/me`, and every `/me/teams` route is one the table knows.
3. route_access.json agrees: the owner's routes are "owner", the twins "member"; the dashboard's list holds the twins.
4. No line at all means closed: `need` of an unknown route is CLOSED, and team_member_api refuses to register it.
5. Jobs, approvals, the working folder, documents and authority stay the owner's.

No network, no model.
"""
from _paths import ROOT, SERVER  # noqa: F401
import json
import os
import re
import tempfile
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-team-access-")

import main                 # noqa: E402
import team_access as ta    # noqa: E402
import team_member_api      # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:600]}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


served = set()


def walk(routes):
    for r in routes:
        for m in getattr(r, "methods", None) or []:
            if m != "HEAD":
                served.add(f"{m} {r.path}")
        walk(getattr(r, "routes", None) or getattr(getattr(r, "original_router", None), "routes", None) or [])


walk(main.app.routes)
owner = {k for k in served if re.match(r"^[A-Z]+ /teams(/|$)", k)}
people = {k for k in served if re.match(r"^[A-Z]+ /me/teams(/|$)", k)}
check("the server serves both sides", len(owner) > 40 and len(people) > 20, (len(owner), len(people)))

HOW = ("a Team route needs a line in server/team_access.py ROUTES: which right a person needs for it, or CLOSED for the "
       "owner alone. CLOSED is the safe answer; an open one needs its twin in server/team_member_api.py: ")
missing = sorted(owner - set(ta.ROUTES))
check("1. every Team route says who gets it", not missing, HOW + ", ".join(missing))
check("1. the table names no route that is gone", not set(ta.ROUTES) - owner, sorted(set(ta.ROUTES) - owner))
check("1. each line is a known need", set(ta.ROUTES.values()) | set(ta.PERSON_ONLY.values()) <= set(ta.NEEDS))

want = set(ta.open_to_people())
check("2. an open route has its twin under /me", want <= people, sorted(want - people))
check("2. no /me/teams route the table does not know", people <= want, sorted(people - want))

table = json.loads((Path(SERVER) / "route_access.json").read_text(encoding="utf-8"))
check("3. the owner's Team routes are the owner's", all(table.get(k) == "owner" for k in owner),
      [k for k in sorted(owner) if table.get(k) != "owner"])
check("3. the twins are member routes", all(table.get(k) == "member" for k in people),
      [k for k in sorted(people) if table.get(k) != "member"])
page = (Path(ROOT) / "dashboard" / "account-mode.js").read_text(encoding="utf-8")
check("3. the dashboard's own list holds the twins", all(f'"{k}"' in page for k in want),
      [k for k in sorted(want) if f'"{k}"' not in page])

check("4. no line means closed", ta.need("POST /teams/{team_id}/rocket") == ta.CLOSED
      and ta.need_for_person("POST /me/teams/{team_id}/rocket") == ta.CLOSED
      and ta.need_for_person("GET /teams/{team_id}") == ta.CLOSED and ta.need("") == ta.CLOSED)


class App:
    """Counts what register() would add."""

    def __init__(self):
        self.added = []

    def add_api_route(self, path, *_a, **_k):
        self.added.append(path)


was = ta.ROUTES.pop("GET /teams/{team_id}/search")
app = App()
try:
    team_member_api.register(app, main._TEAM_API)
    refused = False
except RuntimeError as e:
    refused = "search" in str(e)
finally:
    ta.ROUTES["GET /teams/{team_id}/search"] = was
check("4. a /me/teams route nobody decided on cannot be registered", refused, app.added)
none = {a: False for a in ta.access.TEAM_ACTIONS}
check("4. no right opens nothing but one's own list", not any(ta.holds(none, n) for n in ta.NEEDS if n != ta.LIST)
      and ta.holds(none, ta.LIST))
check("4. only an exact yes is a right", not ta.holds({"send": 1}, "send") and not ta.holds({"send": "yes"}, "send")
      and not ta.holds(None, "send") and not ta.holds({"closed": True}, ta.CLOSED))

for part in ("/authority", "/caps", "/work_mode", "/approvals", "/files", "/tasks/", "/queue/", "/accept", "/reject",
             "/decision", "/mandate", "/quality-policy", "/managed", "/turns", "/export", "/import", "/retry"):
    open_ones = [k for k in owner if part in k.split(" ", 1)[1] and ta.need(k) != ta.CLOSED]
    check(f"5. {part} stays the owner's", not open_ones, open_ones)

print()
if _fails:
    print(f"{len(_fails)} FAILED: {_fails}")
    raise SystemExit(1)
print("ALL OK")
