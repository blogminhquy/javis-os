"""The Auto registry never marks an assistant `missing` while its file is on the disk (issue #2500).

    python tests/run.py agent_presence_disk

No network, no model. Through the real registry, `agent_presence.sync`, the gate and the Partners route.

The report: the same three assistants were marked `missing` together several times a day, their files untouched, and
the owner had to answer "same assistant?" each time; Javis Core stayed `missing` while switched on. Guarded here:

1. `sync` checks the disk before it marks a key: a list that leaves out a file that is there marks nothing.
2. A key marked `missing` whose file was not replaced or edited since comes back by itself (`file_unchanged`);
   a file put there after the mark still asks.
3. Javis Core: always in the Partners list (a failed read of its card no longer drops it), and a `missing` Core that
   is switched on is repaired on every call, not once per process.
4. The registry's file rule matches the lists the owner sees: an assistant a sub brain inherits from its main brain,
   and an accented file name in the other Unicode form, are there (gate, turn, toggle).
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import sqlite3
import tempfile
import time
import unicodedata
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="jv-presence-state-")
BRS = Path(tempfile.mkdtemp(prefix="jv-presence-brains-")).resolve()
os.environ["BRAINS_DIR"] = str(BRS)

import main  # noqa: E402
import agent_presence  # noqa: E402
import javis_core  # noqa: E402
import resonance  # noqa: E402
import resonance_store as RS  # noqa: E402
import sub_brain  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra)[:400] + "]") if extra and not cond else ""))
    if not cond:
        fails.append(name)


async def _quiet(ev):
    return None


main._CHAT_RUNTIME.publish = _quiet
main.BRAINS_DIR = str(BRS)
(BRS / "Brain Default").mkdir()
BR = BRS / "Home"
(BR / "agents").mkdir(parents=True)
store = main._resonance_store()
OWNER = RS.Principal("owner", "owner", str(BR))
c = TestClient(main.app, base_url="http://127.0.0.1:8080")


def write_agent(root: Path, slug: str, body: str = "You help.") -> Path:
    f = root / "agents" / f"{slug}.md"
    f.write_text(f"---\ntype: agent\nname: {slug}\n---\n{body}\n", encoding="utf-8")
    return f


def shift_last_missing(key: str, by_s: float) -> None:
    """Move the latest `missing` mark of `key` in time (the file's ctime cannot be set back, the mark can)."""
    db = sqlite3.connect(str(Path(os.environ["JAVIS_STATE_DIR"]) / "resonance.sqlite3"))
    try:
        db.execute("UPDATE resonance_agent_events SET created_at=created_at+? WHERE id=(SELECT MAX(id) FROM "
                   "resonance_agent_events WHERE agent_key=? AND kind='missing')", (by_s, key))
        db.commit()
    finally:
        db.close()


for s in ("thu-ky-kim", "lan-ngoc", "bao-quan"):
    write_agent(BR, s)
    store.agent_set_enabled(OWNER, s, True)
keys = {s: store.agent(str(BR), s)["agent_key"] for s in ("thu-ky-kim", "lan-ngoc", "bao-quan")}

# 1. A short list (here: empty, as a reader that looked in the wrong folder) marks nothing while the files are there.
res = agent_presence.sync(store, str(BR), [], packs={})
check("a list missing files that are on disk marks nothing", res["missing"] == [], res)
check("every key is still active", all(store.agent(str(BR), s)["status"] == "active" for s in keys))

# A file really gone is still marked.
(BR / "agents" / "bao-quan.md").unlink()
res = agent_presence.sync(store, str(BR), ["thu-ky-kim", "lan-ngoc"], packs={})
check("a file really gone is marked missing", res["missing"] == ["bao-quan"], res)

# 2a. A key marked by mistake, file untouched since: back by itself, no question, goals woken as for the owner's yes.
store.agent_mark_missing(str(BR), keys["thu-ky-kim"])
shift_last_missing(keys["thu-ky-kim"], 30)        # the mark came well after the file's last change
res = agent_presence.sync(store, str(BR), ["thu-ky-kim", "lan-ngoc"], packs={})
row = store.agent(str(BR), "thu-ky-kim")
check("an untouched file restores its key without asking", "thu-ky-kim" in res["restored"] and
      row["status"] == "active" and row["enabled"], (res, row))
ev = store.agent_events(str(BR), keys["thu-ky-kim"])
check("the restore says why: file_unchanged",
      any(e["kind"] == "restored" and e["payload"].get("reason") == "file_unchanged" for e in ev), ev[-3:])

# 2b. A file put there after the mark (Auto on): the owner still decides.
shift_last_missing(keys["bao-quan"], -30)         # marked a while ago, then a file appears under the old name
write_agent(BR, "bao-quan", "A different assistant.")
res = agent_presence.sync(store, str(BR), ["thu-ky-kim", "lan-ngoc", "bao-quan"], packs={})
check("a file written after the mark still asks", store.agent(str(BR), "bao-quan")["status"] == "missing", res)

# A missing key whose file is on disk is offered back even when the list leaves it out.
store.agent_mark_missing(str(BR), keys["lan-ngoc"])
shift_last_missing(keys["lan-ngoc"], 30)
res = agent_presence.sync(store, str(BR), [], packs={})
check("restore looks at the disk, not only the list", "lan-ngoc" in res["restored"], res)

# Store level: a file changed within the clock slack of the mark is never read as older than it.
store.agent_mark_missing(str(BR), keys["lan-ngoc"])
now = time.time()
check("a change in the same moment as the mark does not restore",
      store.agent_restore(str(BR), keys["lan-ngoc"], file_changed_at=now + 0.2) is None)
check("a change long before the mark restores",
      store.agent_restore(str(BR), keys["lan-ngoc"], file_changed_at=now - 3600) is not None)

# 3. Javis Core.
javis_core.ensure_file(BR)
main._core_auto_on(str(BR))
core = store.agent(str(BR), javis_core.SLUG)
check("Javis Core is registered and on", core is not None and core["status"] == "active" and core["enabled"], core)
store.agent_mark_missing(str(BR), core["agent_key"])
main._core_auto_on(str(BR))
core = store.agent(str(BR), javis_core.SLUG)
check("a missing Core that is switched on is confirmed back", core["status"] == "active" and core["enabled"], core)
store.agent_mark_missing(str(BR), core["agent_key"])
main._core_auto_on(str(BR))
check("and again later in the same process (no once-per-process cache)",
      store.agent(str(BR), javis_core.SLUG)["status"] == "active")

_real_read_core = javis_core.read_core


def _broken_read_core(root):
    raise ValueError("card unreadable")


javis_core.read_core = _broken_read_core
try:
    metas = main._resonance_agents_meta_core(str(BR))
finally:
    javis_core.read_core = _real_read_core
check("a failed read of Core's card keeps Core in the Partners list",
      any(m["slug"] == javis_core.SLUG for m in metas), [m["slug"] for m in metas])

store.agent_mark_missing(str(BR), core["agent_key"])
res = agent_presence.sync(store, str(BR), [m["slug"] for m in metas], packs={})
check("sync puts a missing Core back (system assistant)", javis_core.SLUG in res["restored"] and
      store.agent(str(BR), javis_core.SLUG)["status"] == "active", res)

# The Partners route, end to end: listing does not knock anything over.
r = c.get("/resonance/agents", params={"brain": str(BR)})
check("GET /resonance/agents answers", r.status_code == 200, r.text[:300])
st = {a["slug"]: a["status"] for a in r.json().get("agents", [])}
check("thu-ky-kim and Core stay active after the Partners list",
      st.get("thu-ky-kim") == "active" and st.get(javis_core.SLUG) == "active", st)

# 4a. Unicode forms: registry holds the composed slug, the disk the decomposed name (macOS).
nfc = unicodedata.normalize("NFC", "thư-ký")
nfd = unicodedata.normalize("NFD", nfc)
write_agent(BR, nfd)
store.agent_set_enabled(OWNER, nfc, True)
check("the file rule finds the other Unicode form", resonance.agent_file_exists(str(BR), nfc))
res = agent_presence.sync(store, str(BR), [nfd, "thu-ky-kim", "lan-ngoc"], packs={})
check("a decomposed file name keeps the composed key active", store.agent(str(BR), nfc)["status"] == "active", res)
a, why = resonance.agent_gate(store, str(BR), store.agent(str(BR), nfc)["agent_key"])
check("the gate agrees", why == "", why)

# 4b. Sub brain: an assistant inherited from the main brain is there for the registry too.
company, shop = BRS / "Company", BRS / "Shop"
for d in (company, shop):
    (d / "agents").mkdir(parents=True)
sub_brain.write_parent(shop, "Company")
write_agent(company, "writer")
SHOP = RS.Principal("owner", "owner", str(shop))
check("the inherited assistant is in the sub brain's list",
      any(m["slug"] == "writer" for m in main._resonance_agents_meta_core(str(shop))))
check("the file rule sees the inherited assistant", resonance.agent_file_exists(str(shop), "writer"))
r = c.post("/resonance/agents/toggle", params={"brain": str(shop)}, json={"slug": "writer", "enabled": True})
check("Auto can be switched on for an inherited assistant", r.status_code == 200 and (r.json().get("agent") or {})
      .get("enabled"), r.text[:300])
wkey = store.agent(str(shop), "writer")["agent_key"]
a, why = resonance.agent_gate(store, str(shop), wkey)
check("the gate does not mark the inherited assistant missing", why == "" and
      store.agent(str(shop), "writer")["status"] == "active", why)
check("a brain with no main brain does not see another brain's assistant",
      not resonance.agent_file_exists(str(BR), "writer"))

# Bad slugs never resolve.
check("a path-like slug has no file", not resonance.agent_file_exists(str(BR), "../Home/agents/lan-ngoc"))

print()
if fails:
    print(f"{len(fails)} FAIL: {fails}")
    raise SystemExit(1)
print("all ok")
