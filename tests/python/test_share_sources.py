"""What plugins shared with other people, on the Sharing page (share_sources.py, 2026-12-21).

    python tests/run.py share_sources

The Sharing page lists the core's public links and, next to them, what a plugin shared with a team or one person.
A plugin registers a source through `ctx.register_share_source`; the page reads GET /share/others and takes an item
back with POST /share/others/revoke. Checked here:

  1. Only a bundled or pack plugin may register (a folder in a brain can be written by a model).
  2. Items are cleaned: broken ones are skipped, text is cut and stripped of control characters, a kind must be
     declared, labels are a key of the plugin's strings or plain text.
  3. One broken source never empties the page; a source that raises on revoke answers "not revoked".
  4. Turning the plugin off removes its source, through its unload or at the next load when the unload never ran.
  5. Both routes are owner-only in route_access.json.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import sys
import tempfile
from pathlib import Path

_STATE = tempfile.mkdtemp(prefix="javis-share-src-")
_BRAINS = tempfile.mkdtemp(prefix="javis-share-src-brains-")
os.environ["JAVIS_STATE_DIR"] = _STATE
os.environ["BRAINS_DIR"] = _BRAINS
os.makedirs(os.path.join(_BRAINS, "brain"), exist_ok=True)

from fastapi.testclient import TestClient   # noqa: E402
import share_sources                        # noqa: E402
import plugins_host                         # noqa: E402
import main                                 # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

_fails = []


def check(name, cond, extra=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or extra is None else f"  [{extra}]"))
    if not cond:
        _fails.append(name)


def ctx(slug, source):
    d = Path(tempfile.mkdtemp(prefix="plug-"))
    return plugins_host.PluginContext(slug, source, d, None)


STORE = {
    "a1": {"id": "a1", "kind": "agent", "name": "Trợ lý bán hàng", "to": "Team Kinh doanh", "created": 1789000300},
    "p1": {"id": "p1", "kind": "app", "name": "Zalo", "to": "Lan Nguyễn", "created": 1789000050},
}


def list_items():
    return list(STORE.values()) + [
        {"id": "x", "kind": "secret", "name": "Không khai loại", "to": "Ai đó"},      # undeclared kind
        {"id": "", "kind": "agent", "name": "Không có id", "to": "Ai đó"},             # no id
        {"id": "y", "kind": "agent", "name": "Không ghi cho ai", "to": ""},            # no recipient
        "not a dict",
        {"id": "z", "kind": "agent", "name": "Tên\u202edài\n" + "x" * 300, "to": "Team\x00 A", "created": "bad"},
    ]


def revoke(item_id):
    return STORE.pop(item_id, None) is not None


# ---- 1. who may register ----
for src in ("user", "vault", "brain"):
    try:
        ctx("someone", src).register_share_source({"agent": "Agent"}, list_items, revoke)
        ok = False
    except PermissionError:
        ok = True
    check(f"a {src} plugin may not register a share source", ok and "someone" not in share_sources.slugs())

c = ctx("javis-business", "pack")
c.register_share_source({"agent": "k_agent", "app": "Ứng dụng"}, list_items, revoke)
check("a pack plugin registers its source", share_sources.slugs() == ["javis-business"])
for bad in ({}, {"Bad Kind": "x"}, {"agent": ""}, "agent", {f"k{i}": "x" for i in range(20)}):
    try:
        share_sources.register("bad", bad, list_items, revoke)
        ok = False
    except ValueError:
        ok = True
    check(f"bad kinds are refused: {str(bad)[:30]}", ok and "bad" not in share_sources.slugs())

# ---- 2. what the page reads ----
cl = TestClient(main.app, base_url="http://localhost")
_real_load = plugins_host.ensure_shared_loaded
_loads = []
plugins_host.ensure_shared_loaded = lambda: _loads.append(1)   # no plugin folders here; the ctx above stands in for a loaded pack
_real_load_all = plugins_host._load_all


class _FakeLoaded:
    def __init__(self, slug, strings):
        self.slug, self.strings = slug, strings


plugins_host._load_all = lambda *a, **k: {"plugins": [
    _FakeLoaded("javis-business", {"vi": {"k_agent": "Cộng sự"}, "en": {"k_agent": "Assistant"}}),
    _FakeLoaded("other", {"vi": {"x": "Không liên quan"}})]}
r = cl.get("/share/others")
d = r.json()
check("GET /share/others answers", r.status_code == 200 and d.get("ok") is True, r.status_code)
ids = [x["id"] for x in d["items"]]
check("good items are listed, newest first, broken ones skipped", ids == ["a1", "p1", "z"], ids)
z = [x for x in d["items"] if x["id"] == "z"][0]
check("text is cut and control characters are gone", len(z["name"]) <= share_sources.TEXT_MAX
      and "\u202e" not in z["name"] and "\n" not in z["name"] and "\x00" not in z["to"], z)
check("a bad created time reads as 0", z["created"] == 0)
check("every item names its source", all(x["source"] == "javis-business" for x in d["items"]))
kinds = d["sources"][0]["kinds"]
check("a label that looks like a key points at the plugin's strings",
      kinds["agent"] == {"key": "plugin.javis-business.k_agent", "text": "k_agent"}, kinds["agent"])
check("a label with spaces or marks is plain text", kinds["app"] == {"key": "", "text": "Ứng dụng"}, kinds["app"])
check("the plugin's own words come with the list, so a plugin with no menu page is translated too",
      d.get("strings", {}).get("vi", {}).get("plugin.javis-business.k_agent") == "Cộng sự"
      and d["strings"]["en"]["plugin.javis-business.k_agent"] == "Assistant", d.get("strings"))
check("words of a plugin with no share source are left out",
      "plugin.other.x" not in d["strings"].get("vi", {}), d.get("strings"))

# A source that hangs (review of 2026-12-21): the call answers within the deadline and the source is not asked again
# while it is still busy, so a hung plugin holds one worker thread, never one per visit.
import threading  # noqa: E402
import time  # noqa: E402
_gate, _asked = threading.Event(), []


def _slow():
    _asked.append(1)
    _gate.wait(10)
    return [{"id": "s1", "kind": "agent", "name": "Late", "to": "Team"}]


share_sources.register("slow", {"agent": "Agent"}, _slow, lambda i: False)
t0 = time.monotonic()
got = share_sources.collect(deadline=0.3)
check("a hung source does not hold the list past the deadline", time.monotonic() - t0 < 2, time.monotonic() - t0)
check("a hung source is reported failed and the others still list",
      "slow" in got["failed"] and "a1" in [x["id"] for x in got["items"]], got["failed"])
got = share_sources.collect(deadline=0.3)
check("a source still busy is not asked again", len(_asked) == 1 and "slow" in got["failed"], len(_asked))
_gate.set()
for _ in range(50):
    if "slow" not in share_sources._busy:
        break
    time.sleep(0.05)
got = share_sources.collect(deadline=2)
check("once it answers it is listed again", "slow" not in got["failed"] and "s1" in [x["id"] for x in got["items"]],
      got["failed"])
share_sources.unregister("slow")

share_sources.register("broken", {"agent": "Agent"}, lambda: 1 / 0, lambda i: 1 / 0)
d = cl.get("/share/others").json()
check("a source that raises is reported and the others still list",
      d["failed"] == ["broken"] and [x["id"] for x in d["items"]][:2] == ["a1", "p1"], d["failed"])

# ---- 3. revoke ----
_loads.clear()
r = cl.post("/share/others/revoke", json={"source": "javis-business", "id": "a1"})
check("revoke loads the plugins first, so it works right after a restart", len(_loads) == 1, len(_loads))
check("revoking an item asks its source and answers ok", r.status_code == 200 and r.json() == {"ok": True}, r.text)
check("the item is gone from the list", "a1" not in [x["id"] for x in cl.get("/share/others").json()["items"]])
r = cl.post("/share/others/revoke", json={"source": "javis-business", "id": "a1"})
check("revoking it again is refused with a reason", r.status_code == 409 and r.json()["ok"] is False and r.json()["error"])
r = cl.post("/share/others/revoke", json={"source": "nobody", "id": "p1"})
check("an unknown source revokes nothing", r.status_code == 409 and "p1" in STORE)
r = cl.post("/share/others/revoke", json={"source": "broken", "id": "q"})
check("a source that raises on revoke answers not revoked", r.status_code == 409)
share_sources.register("loose", {"agent": "Agent"}, lambda: [], lambda i: "yes")
check("only an answer of exactly True counts as revoked", share_sources.revoke("loose", "q") is False)

# ---- 4. turned off ----
plugins_host.ensure_shared_loaded = _real_load
plugins_host._load_all = _real_load_all
for f in reversed(c._on_unload):
    f()
check("the plugin's unload removes its source", "javis-business" not in share_sources.slugs())
c.register_share_source({"agent": "Agent"}, list_items, revoke)
plugins_host._settle_share_sources([], set())
check("a plugin no longer loaded loses its source at the next load", "javis-business" not in share_sources.slugs()
      and "broken" not in share_sources.slugs())
c.register_share_source({"agent": "Agent"}, list_items, revoke)
plugins_host._settle_share_sources([], {"javis-business"})
check("a plugin hidden by a folder of the same name keeps its source", "javis-business" in share_sources.slugs())

# ---- 5. owner-only ----
table = json.loads((SERVER / "route_access.json").read_text(encoding="utf-8"))
check("GET /share/others is owner-only", table.get("GET /share/others") == "owner")
check("POST /share/others/revoke is owner-only", table.get("POST /share/others/revoke") == "owner")

print("\nFAIL: " + ", ".join(_fails) if _fails else "\nALL OK")
sys.exit(1 if _fails else 0)
