"""Member dashboard (2026-12-17): a signed-in account that is not the owner gets a page that never asks an owner route.

    python tests/run.py member_dashboard

Contract:
1. dashboard/account-mode.js MEMBER_ROUTES names exactly the "member" routes of server/route_access.json, plus public
   routes only. A new member route must be added there, or a member's page would refuse to send it.
2. Every prefix the page lets through is public or plugin in the table (the static mount, plugin pages, shared links).
3. The page the server serves tells a member's browser it is a member (`member` in the javis-fresh block), so the
   dashboard knows before its first request; the owner's page and a signed-out page carry no such key.
4. Only a member's page carries the X-Javis-Member: 1 header, so sw.js never keeps it as the shared offline copy of "/".
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import re
import tempfile

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-member-dash-")
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"

from fastapi.testclient import TestClient      # noqa: E402
import access           # noqa: E402
import accounts         # noqa: E402
import config as c      # noqa: E402
import main             # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {detail}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


src = (ROOT / "dashboard" / "account-mode.js").read_text(encoding="utf-8")
block = re.search(r"var MEMBER_ROUTES = \[(.*?)\];", src, re.S).group(1)
listed = re.findall(r'"([A-Z]+ /[^"]*)"', block)
prefixes = re.findall(r'"(/[^"]*)"', re.search(r"var OPEN_PREFIXES = \[(.*?)\];", src, re.S).group(1))
table = json.loads((SERVER / "route_access.json").read_text(encoding="utf-8"))

# 1.
members = sorted(k for k, v in table.items() if v == "member" and not k.startswith("WS "))
check("every member route of the table is in MEMBER_ROUTES", not [k for k in members if k not in listed],
      [k for k in members if k not in listed])
check("MEMBER_ROUTES holds only member and public routes",
      all(table.get(k) in ("member", "public") for k in listed), [k for k in listed if table.get(k) not in ("member", "public")])
check("no route is listed twice", len(listed) == len(set(listed)))

# 2.
for p in prefixes:
    keys = [k for k in table if k.split(" ", 1)[1].startswith(p) or k.split(" ", 1)[1] == p.rstrip("/")]
    check(f"the prefix {p} covers only public or plugin routes", keys and all(table[k] in ("public", "plugin") for k in keys),
          [(k, table[k]) for k in keys if table[k] not in ("public", "plugin")])

# 3. Through the real app.
cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau123")))}
c.write_settings(cfg)
accounts.create("lan", "Lan")
access.set_provider(lambda q: True, "test")
cl = TestClient(main.app)


def fresh(html):
    m = re.search(r'<script id="javis-fresh" type="application/json">(.*?)</script>', html, re.S)
    return json.loads(m.group(1)) if m else None


r = cl.get("/")
check("a signed-out page carries no member key", "member" not in (fresh(r.text) or {"member": 1}))
check("... and no X-Javis-Member header", "x-javis-member" not in r.headers)
cl.cookies.set("javis_session", c.new_session("", ""))
r = cl.get("/")
check("the owner's page carries no member key", "member" not in (fresh(r.text) or {"member": 1}))
check("... and no X-Javis-Member header (sw.js may keep it as the offline copy)", "x-javis-member" not in r.headers)
cl.cookies.set("javis_session", c.new_session("", "", user="lan"))
r = cl.get("/")
check("a member's page says it is a member", (fresh(r.text) or {}).get("member") is True)
# 4. (2026-12-17) sw.js never keeps a member's page: the server marks it with a header.
check("a member's page carries X-Javis-Member: 1", r.headers.get("x-javis-member") == "1")
access.clear_provider()

if _fails:
    raise SystemExit(f"FAILED: {_fails}")
print("ALL PASS")
