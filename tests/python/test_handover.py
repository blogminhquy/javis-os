"""What an account owns, handing it over, and moving an own Sub Brain (2026-12-22).

    python tests/run.py handover      (no network)

Contract:
1. handover.owned lists an account's agents and workflows (author store, its own record `since` only), loops, live
   reminders and every unfinished Kanban job (no limit; a running one `pending`); inbox chats are named unsupported.
   The owner or a bad id raises unknown_account. A damaged author store or reminder file, or a store not bound in this
   process, is named in `errors[kind]`, never looks empty and never raises.
2. Bad receiver (itself, unknown, locked, not a string) or a kind outside KINDS raises before anything moves.
3. hand_over to an account: authors, loops (off, both report chats cleared, stamped), reminders (paused, chats
   cleared, stamped), jobs. Every moved job loses its chat; a job in review stays in review; every other one waits as
   blocked `handover` with its earlier state in metadata, also for an account receiver, and promote_dependencies does
   not release it. An item in a brain the receiver may not open, or past its caps, stays and is named. One log line
   and one bell notice for the receiver.
4. The receiver reads a job: release_handover (and POST /me/background/switch kind task) gives back what it was;
   the owner's Run does the same; the board counts a handover job as waiting for the owner and the "Javis handles it"
   wipe leaves it.
5. A running job is `pending`; when it stops (finish into review, reclaim) it moves to the receiver, blocked
   `handover` unless in review; a finished one stays and loses the mark. Updates are guarded by status and owner.
6. The reminder store is edited only under its lock: from a thread through the event loop, busy on the loop when
   held, unreachable with no loop, and a wait that times out never applies later.
7. own_sub_brain.transfer: refused for an unknown account, a folder that is nobody's or a main brain, an unreadable
   claim, a claim that changed (`expected_from`), the same owner, a receiver that already has one there, a receiver
   that may not open the main brain; a released folder can be moved; the log line names the source, the receiver and
   the plugin.
8. The plugin context: owned_items and hand_over for a bundled or pack plugin only; own_sub_brains().transfer logs
   the plugin; the contract lists them.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import tempfile
import threading
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-handover-"))
_STATE, _BRAINS = _TMP / "state", _TMP / "brains"
SHOP = _BRAINS / "Shop"
for d in (_STATE, SHOP / "agents", SHOP / "workflows", _BRAINS / "Brain Default", _BRAINS / "Kho"):
    d.mkdir(parents=True)
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["BRAINS_DIR"] = str(_BRAINS)
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"

import access               # noqa: E402
import account_agents       # noqa: E402
import account_background   # noqa: E402
import accounts             # noqa: E402
import config as c          # noqa: E402
import handover             # noqa: E402
import inbox                # noqa: E402
import main                 # noqa: E402
import own_sub_brain        # noqa: E402
import plugin_api           # noqa: E402
import plugins_host         # noqa: E402
import security_log         # noqa: E402
import sub_brain            # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:400]}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


def raises(fn, code):
    try:
        fn()
    except (handover.HandoverError, own_sub_brain.OwnSubBrainError) as e:
        return e.code == code
    return False


def log_lines(event):
    return [x for x in security_log.recent(500) if x.get("event") == event]


cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau-chu-1")))}
c.write_settings(cfg)
for uid, name in (("lan", "Lan"), ("minh", "Minh"), ("hoa", "Hoa"), ("khoa", "Khoa")):
    accounts.create(uid, name, f"matkhau-{uid}-1")
access.clear_provider()
access.set_loader(None)
LANB = Path(own_sub_brain.create("lan", "Shop")["path"])
rf, lf, tf = main.reminders_feature, main.loop_feature, main.tasks_feature
store = tf.store
GRANT = {("minh", "Shop"), ("hoa", "Shop"), ("lan", "Shop")}


def provider(q):
    kind = q.get("kind")
    if kind == "background":
        return True
    if kind in ("brain", "brain_write"):
        return (q.get("user_id"), q.get("brain")) in GRANT
    return kind in ("route", "socket", "channel")


access.set_provider(provider, "test-handover", kinds=["background"])


def make_items():
    """lan owns: an agent and a workflow in Shop, a loop in its Sub Brain, two reminders, four jobs."""
    account_agents.record_author("Shop", "agent", "ban-hang", "lan")
    account_agents.record_author("Shop", "workflow", "chot-don", "lan")
    account_agents.record_author("Shop", "agent", "ke-toan", "minh")
    lf.save_loop(str(LANB), {"name": "Doc tin", "slug": "doc-tin", "enabled": True, "goal": "tom tat",
                             "interval_min": 120, "mode": "auto", "owner_chat": "web:s-lan", "body": "Tom tat tin.",
                             "origin_chat": "web:s-lan", "account": "lan", "account_since": accounts.since("lan")})
    for label in ("Kiem kho", "Goi khach"):
        rf._create(str(SHOP), label, delay_min=60, mode="task", chat_id="web:s-lan", label=label,
                   allow_no_channel=True, origin_chat="web:s-lan", user_id="lan", user_since=accounts.since("lan"))
    rf._create(str(SHOP), "Cua minh", delay_min=60, mode="task", label="Cua minh", allow_no_channel=True,
               user_id="minh", user_since=accounts.since("minh"))
    ids = {}
    for title, status in (("Gom don", "todo"), ("Soan bao gia", "review"), ("Da xong", "done"), ("Goi ncc", "ready")):
        ids[title] = store.enqueue(str(SHOP), title, title, status=status, user_id="lan", dedupe_title=False,
                                   chat_id="web:s-lan")
    ids["Hoi"] = store.enqueue(str(SHOP), "Hoi khach", "x", status="ready", user_id="lan", dedupe_title=False)
    store._db.execute("UPDATE tasks SET status='blocked', block_kind='needs_input', block_reason='Gui cho ai?' "
                      "WHERE id=?", (ids["Hoi"],))
    store._db.commit()
    return ids


def set_running(tid, worker="w1"):
    store._db.execute("UPDATE tasks SET status='running', claimed_by=?, claim_expires_at=1, current_run_id='' "
                      "WHERE id=?", (worker, tid))
    store._db.commit()


async def run():
    ids = make_items()
    main._MAIN_LOOP[0] = asyncio.get_running_loop()

    # ---- 1. owned ----
    got = handover.owned("lan")
    check("1. agents and workflows by author", got["agents"] == [{"brain": "Shop", "slug": "ban-hang"}]
          and got["workflows"] == [{"brain": "Shop", "slug": "chot-don"}], got)
    check("1. its loop", [x["id"] for x in got["loops"]] == ["doc-tin"], got["loops"])
    check("1. its live reminders only", sorted(x["title"] for x in got["reminders"]) == ["Goi khach", "Kiem kho"])
    check("1. its unfinished jobs only", sorted(x["title"] for x in got["tasks"])
          == ["Goi ncc", "Gom don", "Hoi khach", "Soan bao gia"], got["tasks"])
    check("1. inbox chats unsupported, no errors", got["unsupported"] == ["inbox_chats"] and got["errors"] == {}, got)
    check("1. the owner or a bad id raises", raises(lambda: handover.owned("owner"), "unknown_account")
          and raises(lambda: handover.owned("../x"), "unknown_account"))
    many = [store.enqueue(str(SHOP), f"Viec {i}", "x", status="todo", user_id="khoa", dedupe_title=False)
            for i in range(60)]
    check("1. no limit on jobs (60 listed)", len(handover.owned("khoa")["tasks"]) == 60)
    for tid in many:
        store.move(tid, "cancelled")
    # an author record of an earlier account with the same id is not its own
    stale = account_agents._load_records()
    stale.append({"brain": "Shop", "what": "agent", "slug": "cu", "id": "lan", "since": 1.0, "ts": 1.0})
    account_agents._save_records(stale)
    check("1. an author record with another `since` is not listed", [a["slug"] for a in handover.owned("lan")["agents"]]
          == ["ban-hang"])

    authors = account_agents._authors_path()
    keep = authors.read_text(encoding="utf-8")
    authors.write_text("{not json", encoding="utf-8")
    rpath = SHOP / "Javis" / "reminders.json"
    rkeep = rpath.read_text(encoding="utf-8")
    rpath.write_text("[1, 2", encoding="utf-8")
    got = handover.owned("lan")
    check("1. a damaged author store is an error, not an empty list", "agents" in got["errors"]
          and "workflows" in got["errors"], got["errors"])
    check("1. a damaged reminder file is an error", "reminders" in got["errors"] and len(got["loops"]) == 1,
          got["errors"])
    out = handover.hand_over("lan", "minh", ["agents", "reminders"])
    check("1. hand_over names the same errors and moves nothing there", set(out["errors"]) == {"agents", "reminders"}
          and out["moved"]["agents"] == [] and out["moved"]["reminders"] == [], out)
    authors.write_text(keep, encoding="utf-8")
    rpath.write_text(rkeep, encoding="utf-8")
    saved = dict(account_background._FEATURES)
    account_background._FEATURES.clear()
    try:
        got = handover.owned("lan")
    finally:
        account_background._FEATURES.update(saved)
    check("1. stores not bound in this process are errors", {"loops", "reminders", "tasks"} <= set(got["errors"]),
          got["errors"])

    # ---- 2. bad requests ----
    check("2. to itself", raises(lambda: handover.hand_over("lan", "lan"), "bad_receiver"))
    check("2. to an unknown account", raises(lambda: handover.hand_over("lan", "nobody"), "bad_receiver"))
    check("2. to a non-string", raises(lambda: handover.hand_over("lan", 5), "bad_receiver"))
    accounts.set_status("hoa", "locked")
    check("2. to a locked account", raises(lambda: handover.hand_over("lan", "hoa"), "bad_receiver"))
    accounts.set_status("hoa", "active")
    check("2. a bad kind", raises(lambda: handover.hand_over("lan", "minh", ["agents", "inbox_chats"]), "bad_kind"))
    check("2. from the owner", raises(lambda: handover.hand_over("owner", "minh"), "unknown_account"))
    check("2. nothing moved", len(handover.owned("lan")["tasks"]) == 4 and len(handover.owned("lan")["agents"]) == 1)

    # ---- 3. to another account, from a worker thread (the reminder edit goes through the event loop's lock) ----
    before = len(log_lines("handover"))
    set_running(ids["Goi ncc"])
    out = await asyncio.to_thread(handover.hand_over, "lan", "minh")
    check("3. every kind answered", sorted(out["moved"]) == sorted(handover.KINDS) and out["to"] == "minh", out)
    check("3. the loop in lan's own Sub Brain stays: minh may not open it",
          out["moved"]["loops"] == [] and out["skipped"]["loops"][0]["why"] == "brain" and "loops" in out["errors"], out)
    mine = {(a["what"], a["slug"]): a["id"] for a in account_agents.authors()}
    check("3. authors moved, others' and stale ones kept", mine[("agent", "ban-hang")] == "minh"
          and mine[("workflow", "chot-don")] == "minh" and mine[("agent", "ke-toan")] == "minh"
          and mine[("agent", "cu")] == "lan", mine)
    rems = {r["label"]: r for r in rf._load(str(SHOP))["reminders"]}
    k = rems["Kiem kho"]
    check("3. reminders paused, stamped with the receiver, chats cleared", k["user_id"] == "minh"
          and k["user_since"] == accounts.since("minh") and k["status"] == "paused"
          and k["paused_reason"] == handover.REASON and k["chat_id"] == "" and k["origin_chat"] == "", k)
    check("3. another account's reminder untouched", rems["Cua minh"]["status"] == "pending")
    t = store.get_task(ids["Gom don"])
    check("3. a queued job handed to an account waits as handover, chat cleared", t["user_id"] == "minh"
          and t["status"] == "blocked" and t["block_kind"] == "handover" and t["chat_id"] == ""
          and t["metadata"]["handover"]["status"] == "todo", t)
    t = store.get_task(ids["Hoi"])
    check("3. a question keeps its earlier kind in metadata", t["block_kind"] == "handover"
          and t["metadata"]["handover"]["block_kind"] == "needs_input", t["metadata"])
    t = store.get_task(ids["Soan bao gia"])
    check("3. a job in review stays in review, chat cleared", t["status"] == "review" and t["user_id"] == "minh"
          and t["chat_id"] == "", t)
    t = store.get_task(ids["Goi ncc"])
    check("3. a running job stays with lan, marked to move", t["status"] == "running" and t["user_id"] == "lan"
          and t["chat_id"] == "", t)
    check("3. it is listed as pending on both sides", [x["pending"] for x in out["moved"]["tasks"]
                                                      if x["id"] == ids["Goi ncc"]] == [True]
          and [x["pending"] for x in handover.owned("lan")["tasks"]] == [True])
    check("3. a done job stays with the account", store.get_task(ids["Da xong"])["user_id"] == "lan")
    store.promote_dependencies(str(SHOP))
    check("3. promote_dependencies leaves a handover job", store.get_task(ids["Gom don"])["status"] == "blocked")
    check("3. the board counts it as waiting for the owner", store.waits_for_owner(store.get_task(ids["Gom don"])))
    store.archive_attention(str(SHOP), owner=False)
    check("3. the 'Javis handles it' wipe leaves it", store.get_task(ids["Gom don"])["status"] == "blocked")
    check("3. one log line", len(log_lines("handover")) == before + 1)
    bell = [x for x in inbox.danh_sach(50, user="minh") if x.get("source") == "handover"]
    check("3. one bell notice for the receiver", len(bell) == 1, bell)

    # ---- 4. the receiver reads them ----
    check("4. not lan's to release any more", store.release_handover(ids["Gom don"], "lan") is None)
    check("4. minh lets the queued one go on: back to todo", store.release_handover(ids["Gom don"], "minh") == "todo"
          and "handover" not in store.get_task(ids["Gom don"])["metadata"])
    cli = TestClient(main.app)
    r = cli.post("/auth/login", data={"username": "minh", "password": "matkhau-minh-1"}, headers={"host": "localhost"})
    check("4. minh signs in", r.status_code == 200, r.text[:200])
    r = cli.post("/me/background/switch", json={"kind": "task", "brain": "Shop", "id": ids["Hoi"], "on": True})
    check("4. the member switch gives the question back", r.status_code == 200 and r.json().get("status") == "blocked"
          and store.get_task(ids["Hoi"])["block_kind"] == "needs_input", r.text[:300])
    r = cli.post("/me/background/switch", json={"kind": "task", "brain": "Shop", "id": ids["Da xong"], "on": True})
    check("4. not a handed-over job of its own: not found", r.status_code == 404, r.text[:200])
    r = cli.post("/me/background/switch", json={"kind": "task", "brain": "Shop", "id": ids["Hoi"], "on": False})
    check("4. a task switch only turns on", r.status_code == 400)
    r = cli.get("/me/background")
    check("4. the card marks handed-over jobs", r.status_code == 200 and isinstance(r.json().get("tasks"), list)
          and all("handover" in x for x in r.json()["tasks"]), r.text[:300])

    # ---- 5. the running job stops ----
    store._finish(ids["Goi ncc"], "w1", "review", result="xong")
    t = store.get_task(ids["Goi ncc"])
    check("5. finished into review: moved to minh, still review", t["user_id"] == "minh" and t["status"] == "review"
          and not t.get("handover_to"), t)
    a = store.enqueue(str(SHOP), "Chay lau", "x", status="ready", user_id="lan", dedupe_title=False)
    b = store.enqueue(str(SHOP), "Chay xong", "x", status="ready", user_id="lan", dedupe_title=False)
    set_running(a)
    set_running(b, "w2")
    handover.hand_over("lan", "", ["tasks"])
    store._db.execute("UPDATE tasks SET claim_expires_at=0 WHERE id=?", (b,))
    store._db.commit()
    store.reclaim_stale(str(SHOP), set())
    t = store.get_task(a)
    check("5. re-queued after a lost worker: moved to the owner, blocked handover", t["user_id"] == ""
          and t["status"] == "blocked" and t["block_kind"] == "handover"
          and t["metadata"]["handover"]["status"] == "ready", t)
    store._finish(b, "w2", "done", result="ok")
    t = store.get_task(b)
    check("5. finished as done: stays, mark dropped", t["user_id"] == "lan" and t["status"] == "done"
          and not t.get("handover_to"), t)
    store._tx()
    gone = store._move_row({"id": ids["Gom don"], "status": "todo", "user_id": "lan", "block_kind": "",
                            "block_reason": "", "metadata_json": "{}"}, "hoa", 1.0)
    store._db.rollback()
    check("5. an update whose owner changed meanwhile does nothing", gone == "")

    # ---- 3. caps ----
    real = account_background.MAX_QUEUED_JOBS
    account_background.MAX_QUEUED_JOBS = 1
    for title in ("Mot", "Hai"):
        store.enqueue(str(SHOP), title, "x", status="todo", user_id="khoa", dedupe_title=False)
    try:
        out = handover.hand_over("khoa", "hoa", ["tasks"])
    finally:
        account_background.MAX_QUEUED_JOBS = real
    check("3. past the receiver's cap: the rest stays and is named", len(out["moved"]["tasks"]) == 1
          and [x["why"] for x in out["skipped"]["tasks"]] == ["cap"] and "tasks" in out["errors"], out)

    # ---- 6. the reminder lock ----
    rf._create(str(SHOP), "Lock", delay_min=60, mode="task", label="Lock", allow_no_channel=True,
               user_id="khoa", user_since=accounts.since("khoa"))
    main._MAIN_LOOP[0] = None
    out = await asyncio.to_thread(handover.hand_over, "khoa", "hoa", ["reminders"])
    check("6. no event loop: the store is not reached, nothing changes", "reminders" in out["errors"]
          and out["moved"]["reminders"] == [], out)
    main._MAIN_LOOP[0] = asyncio.get_running_loop()
    async with rf._io:
        out = handover.hand_over("khoa", "hoa", ["reminders"])
        check("6. on the loop with the lock held: busy, nothing changes", "busy" in out["errors"].get("reminders", ""),
              out)
        handover.LOCK_WAIT_S = 0.3
        try:
            out = await asyncio.to_thread(handover.hand_over, "khoa", "hoa", ["reminders"])
        finally:
            handover.LOCK_WAIT_S = 30.0
        check("6. a wait that times out is an error", "in time" in out["errors"].get("reminders", ""), out)
    await asyncio.sleep(0.05)
    r = next(x for x in rf._load(str(SHOP))["reminders"] if x.get("label") == "Lock")
    check("6. ... and never applies later", r.get("user_id") == "khoa" and r["status"] == "pending", r)

    # ---- 7. own_sub_brain.transfer ----
    before = len(log_lines("sub_brain_transfer"))
    check("7. unknown receiver", raises(lambda: own_sub_brain.transfer(LANB.name, "nobody"), "unknown_account"))
    check("7. the owner is no receiver", raises(lambda: own_sub_brain.transfer(LANB.name, "owner"), "unknown_account"))
    check("7. no such folder", raises(lambda: own_sub_brain.transfer("Khong co", "minh"), "not_found")
          and raises(lambda: own_sub_brain.transfer("..", "minh"), "not_found"))
    check("7. a main brain", raises(lambda: own_sub_brain.transfer("Shop", "minh"), "not_own_sub_brain"))
    check("7. the same owner", raises(lambda: own_sub_brain.transfer(LANB.name, "lan"), "same"))
    check("7. a claim that changed", raises(lambda: own_sub_brain.transfer(LANB.name, "minh", expected_from="hoa"),
                                            "changed"))
    check("7. a receiver that may not open the main brain", raises(lambda: own_sub_brain.transfer(LANB.name, "khoa"),
                                                                   "main_brain"))
    HOAB = Path(own_sub_brain.create("hoa", "Shop")["path"])
    check("7. a receiver with one there already", raises(lambda: own_sub_brain.transfer(LANB.name, "hoa"), "has_one"))
    pctx = plugins_host.PluginContext("biz", "pack", plugins_host.STATE_DIR, None)
    res = pctx.own_sub_brains().transfer(str(LANB), "minh", expected_from="lan")
    check("7. moved to the receiver", res["from"] == "lan" and res["to"] == "minh"
          and own_sub_brain.owner_of(LANB) == "minh" and own_sub_brain.find("lan") == [], res)
    line = log_lines("sub_brain_transfer")
    check("7. one log line naming the source, the receiver and the plugin", len(line) == before + 1
          and line[0].get("user") == "lan" and "to=minh" in line[0].get("detail", "")
          and "plugin biz" in line[0].get("detail", ""), line[:1])
    out = handover.hand_over("lan", "minh", ["loops"])
    lp = lf.get_loop(str(LANB), "doc-tin")
    check("3. with the Sub Brain moved first, the loop follows: off, both chats cleared", len(out["moved"]["loops"]) == 1
          and lp["account"] == "minh" and lp["account_since"] == accounts.since("minh") and not lp["enabled"]
          and lp["owner_chat"] == "" and not lp.get("origin_chat"), (out, lp))
    own_sub_brain.release_account("hoa")
    check("7. a released folder can be moved", own_sub_brain.transfer(HOAB.name, "lan")["from"] == "hoa"
          and own_sub_brain.owner_of(HOAB) == "lan")
    plain = _BRAINS / "Phu"
    (plain / "Javis").mkdir(parents=True)
    sub_brain.write_parent(plain, "Shop")
    check("7. a Sub Brain nobody owns", raises(lambda: own_sub_brain.transfer("Phu", "minh"), "not_own_sub_brain"))
    bj = HOAB / "Javis" / "brain.json"
    keep = bj.read_text(encoding="utf-8")
    bj.write_text("{broken", encoding="utf-8")
    check("7. a claim that cannot be read", raises(lambda: own_sub_brain.transfer(HOAB.name, "minh"), "unreadable"))
    bj.write_text(keep, encoding="utf-8")

    # ---- 8. the plugin context ----
    user_ctx = plugins_host.PluginContext("biz", "user", plugins_host.STATE_DIR, None)
    for name, call in (("owned_items", lambda x: x.owned_items("lan")),
                       ("hand_over", lambda x: x.hand_over("lan", "minh")),
                       ("own_sub_brains", lambda x: x.own_sub_brains())):
        try:
            call(user_ctx)
            refused = False
        except PermissionError:
            refused = True
        check(f"8. {name}: refused for a user plugin", refused)
    check("8. owned_items for a pack plugin", set(handover.KINDS) <= set(pctx.owned_items("minh")))
    out = pctx.hand_over("minh", "", ["agents"])
    check("8. hand_over for a pack plugin, logged with its name", out["to"] == "owner"
          and "plugin biz" in (log_lines("handover")[0].get("detail") or ""), log_lines("handover")[:1])
    check("8. own_sub_brains keeps the module's names", pctx.own_sub_brains().OwnSubBrainError
          is own_sub_brain.OwnSubBrainError and pctx.own_sub_brains().find is own_sub_brain.find)
    con = plugin_api.contract()
    check("8. the contract lists them", "owned_items" in json.dumps(con) and "hand_over" in json.dumps(con)
          and "transfer" in con.get("own_sub_brains", {}), sorted(con)[:20])


asyncio.run(run())
print(f"\n{len(_fails)} failed" if _fails else "\nall ok")
raise SystemExit(1 if _fails else 0)
