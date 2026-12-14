"""Store packs with a newer version ring the bell (0.335.0).

    python tests/run.py pack_updates      (no network: fake catalog, temporary state)

Guards: only installed packs, a real newer number (numeric compare), one notice per new version, a stale catalog never
used, no timer of its own (the check rides on the dashboard: its opening and the rail's poll), the notice still rings
when the "Updates" group is on "Important and up", and the bell item opens the Store.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import tempfile

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-pack-updates-")

import pack_install  # noqa: E402
import pack_updates as PU  # noqa: E402
import packs_store  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra)[:300] + "]") if extra and not cond else ""))
    if not cond:
        fails.append(name)


STORE = [
    {"id": "javis.zalo", "name": {"vi": "Zalo cá nhân", "en": "Personal Zalo"}, "version": "1.4.0"},
    {"id": "javis.crm", "name": {"en": "Customer CRM"}, "version": "1.10.0"},
    {"id": "javis.old", "name": {"en": "Old"}, "version": "0.9.0"},
    {"id": "javis.not-installed", "name": {"en": "Other"}, "version": "2.0.0"},
]
INSTALLED = {"javis.zalo": {"version": "1.3.0"}, "javis.crm": {"version": "1.9.0"}, "javis.old": {"version": "1.0.0"}}

ups = PU.find_updates(STORE, INSTALLED)
ids = {u["id"]: u for u in ups}
check("an installed pack with a newer Store version is an update", "javis.zalo" in ids
      and ids["javis.zalo"]["from"] == "1.3.0" and ids["javis.zalo"]["to"] == "1.4.0", ups)
check("versions compare as numbers: 1.10.0 is newer than 1.9.0", "javis.crm" in ids)
check("an older Store number is never an update", "javis.old" not in ids)
check("a pack that is not installed is not an update", "javis.not-installed" not in ids)

item = PU.notify(ups)
check("one bell notice for all new versions", item and item.get("kind") == "system" and item.get("channel") == PU.CHANNEL,
      item)
check("it names each pack with old and new version", item and "1.3.0 → 1.4.0" in item["body"]
      and "1.9.0 → 1.10.0" in item["body"], item and item["body"])
check("2026-11-23: the notice rings by default (not filed under Filtered)",
      item and not item.get("filtered") and not item.get("read"), item)
check("it says Javis never updates on its own", item and ("không tự cập nhật" in item["body"]
                                                       or "never updates on its own" in item["body"]))
check("the same versions do not ring again", PU.notify(ups) is None)
again = PU.notify([dict(ids["javis.zalo"], to="1.5.0")])
check("the next version of a pack rings again", again is not None and "1.5.0" in again["body"], again)

# The scheduler rhythm and the stale-catalog rule.
CALLS = []


async def fake_lay(lam_moi=False):
    CALLS.append(1)
    return {"ok": True, "stale": STALE[0], "packs": [dict(STORE[0], version=VER[0])]}


STALE, VER = [False], ["1.6.0"]
packs_store.lay = fake_lay
pack_install.doc_so = lambda: {"javis.zalo": {"version": "1.3.0"}}
t0 = 1_900_000_000.0
asyncio.run(PU.on_open(t0))
check("opening the dashboard checks and announces", len(CALLS) == 1 and PU._load().get("javis.zalo") == "1.6.0",
      PU._load())
asyncio.run(PU.on_open(t0 + 60))
check("opening it again within six hours does nothing", len(CALLS) == 1)
STALE[0], VER[0] = True, "1.7.0"
asyncio.run(PU.on_open(t0 + PU.INTERVAL + 5))
check("a stale catalog is read but never announced", len(CALLS) == 2 and PU._load().get("javis.zalo") == "1.6.0",
      (len(CALLS), PU._load()))

# 0.340.0, owner 2026-10-26: no background scan. Nothing on the scheduler loop; the dashboard opening drives it.
src = (ROOT / "server" / "main.py").read_text(encoding="utf-8")
check("no timer runs the Store check any more", "pack_updates.tick" not in src and not hasattr(PU, "tick"))
check("the check rides on the dashboard opening (/version)",
      "asyncio.create_task(pack_updates.on_open())" in src[src.index('@app.get("/version")'):][:800])
nj = (ROOT / "dashboard" / "notifications.js").read_text(encoding="utf-8")
check("pressing the notice opens the Javis Store on the packs with an update",
      'item.channel === "store:updates"' in nj and 'window.JavisPacks.moKho("all", "", "", "", true)' in nj)
pj = (ROOT / "dashboard" / "packs.js").read_text(encoding="utf-8")
check("moKho can open on the 'has an update' group", "function moKho(loai, tuTrang, nhanTrang, tim, onlyUpdates)" in pj
      and "_openUpdatesNext = !!onlyUpdates" in pj and '_kho.nhom = onlyUpdates ? "Có bản mới" : "Tất cả"' in pj)
import json  # noqa: E402
vi = json.loads((ROOT / "dashboard" / "i18n" / "vi.json").read_text(encoding="utf-8"))
en = json.loads((ROOT / "dashboard" / "i18n" / "en.json").read_text(encoding="utf-8"))
check("noti.open_store in vi and en", vi.get("noti.open_store") and en.get("noti.open_store"))
check("no em dash in the new files", all(chr(0x2014) not in p.read_text(encoding="utf-8")
                                         for p in (ROOT / "server" / "pack_updates.py", ROOT / "tests" / "python" / "test_pack_updates.py")))

# 2026-12-14: the notice is "important". As "info" it was filed under Filtered on a Javis whose "Updates" group was on
# "Important and up", so the owner never saw a Store update.
import inbox  # noqa: E402
import notify_policy as NP  # noqa: E402

NP.set_mode("update", "important")
check("with the Updates group on 'Important and up' the notice still rings",
      NP.decide("update", PU.LEVEL, "Store update", record=False)["verdict"] == "loud")
check("an 'info' notice would have been filtered there (the bug)",
      NP.decide("update", "info", "Store update", record=False)["verdict"] != "loud")
loud = PU.notify([{"id": "javis.crm", "name": "Customer CRM", "from": "1.10.0", "to": "1.11.0"}])
check("so a new version reaches the bell unread", loud and not loud.get("filtered") and not loud.get("read")
      and loud.get("level") == "important", loud)
check("the notice says a pack or all of them can be updated", loud and ("tất cả một lần" in loud["body"]
                                                                    or "all of them at once" in loud["body"]))

# A state file written while the notice was "info": what was filed under Filtered is announced once more, what rang
# is not repeated. (Group back on "all": there only the inbox can tell which notices were filtered.)
NP.set_mode("update", "all")
inbox.add("- Old quiet: 1.0.0 → 1.1.0", kind="system", title="quiet", source="store", channel=PU.CHANNEL,
          dedup=PU.OLD_DEDUP + "javis.quiet@1.1.0", group="update", level="info", filtered=True, why="mode")
inbox.add("- Old loud: 2.0.0 → 2.1.0", kind="system", title="loud", source="store", channel=PU.CHANNEL,
          dedup=PU.OLD_DEDUP + "javis.loud@2.1.0", group="update", level="info")
PU._save({"javis.quiet": "1.1.0", "javis.loud": "2.1.0"})
pending = [{"id": "javis.quiet", "name": "Quiet", "from": "1.0.0", "to": "1.1.0"},
           {"id": "javis.loud", "name": "Loud", "from": "2.0.0", "to": "2.1.0"}]
back = PU.notify(pending)
check("a version whose old notice was filtered away is announced once at the new level",
      back and "Quiet" in back["title"] + back["body"] and "Loud" not in back["title"] + back["body"]
      and not back.get("filtered"), back)
check("and only once", PU.notify(pending) is None and PU._load().get(PU.RULE_KEY) == PU.RULE, PU._load())

# With the group on "Important and up" every "info" notice was filtered, and the old notice may be long gone from the
# inbox (it trims read items first): the pending versions are announced once without needing to find it.
NP.set_mode("update", "important")
PU._save({"javis.trimmed": "3.1.0"})
gone = [{"id": "javis.trimmed", "name": "Trimmed", "from": "3.0.0", "to": "3.1.0"}]
late = PU.notify(gone)
check("on 'Important and up' a version told only by a filtered notice is announced, even with that notice gone",
      late and "Trimmed" in late["title"] + late["body"] and not late.get("filtered"), late)
check("and that too only once", PU.notify(gone) is None)

# A dashboard left open never asks /version again: the rail's once-a-minute poll carries the check too.
import threading  # noqa: E402

STALE[0], VER[0] = False, "1.8.0"
PU._LAST[0], PU._BUSY[0] = 0.0, False


async def poll_from_thread():
    loop = asyncio.get_running_loop()
    got = []
    th = threading.Thread(target=lambda: got.extend([PU.on_poll(loop, t0), PU.on_poll(loop, t0 + 60)]))
    th.start()
    while th.is_alive():
        await asyncio.sleep(0.01)
    for _ in range(50):
        if PU._load().get("javis.zalo") == "1.8.0":
            break
        await asyncio.sleep(0.01)
    return got


n_before = len(CALLS)
got = asyncio.run(poll_from_thread())
check("the rail poll starts a check when one is due", got[:1] == [True] and len(CALLS) == n_before + 1
      and PU._load().get("javis.zalo") == "1.8.0", (got, len(CALLS) - n_before, PU._load()))
check("a poll with no server loop does nothing", PU.on_poll(None, t0 + 10 * PU.INTERVAL) is False)
rs = src[src.index('@app.get("/rail/summary")'):]
check("the rail summary route calls it", "pack_updates.on_poll(_MAIN_LOOP[0])" in rs[:rs.index("\n@app.")])

if fails:
    print(f"\nFAIL - test_pack_updates: {len(fails)}: " + "; ".join(fails))
    raise SystemExit(1)
print("\nOK - test_pack_updates: all pass")
