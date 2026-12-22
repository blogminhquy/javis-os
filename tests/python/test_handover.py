"""What an account owns, handing it over, and moving an own Sub Brain (2026-12-22).

    python tests/run.py handover      (no network)

Contract:
1. handover.owned lists an account's agents and workflows (author store), loops (`account` key), live reminders
   (`user_id`, `user_since`) and unfinished Kanban jobs; inbox chats are named as unsupported. The owner or a bad id
   raises unknown_account. A damaged author store or reminder file lists nothing for it, never raises.
2. handover.hand_over to another account: authors, loops (switched off, report chat cleared, stamped with the
   receiver's record), reminders (paused with a reason, chats cleared, stamped), unfinished jobs not running (event
   `handover`). To the owner: the item becomes the owner's; queued jobs are blocked until the owner reads them, a job
   in review keeps its status. `kinds` limits what moves. A store that raises lands in `errors`, the rest moves. One
   `handover` security log line.
3. Bad receiver (itself, unknown, not a string) or a kind outside KINDS raises before anything moves.
4. own_sub_brain.transfer: to another account (key and record), refused for an unknown account, a folder that is
   nobody's or a main brain, a claim that cannot be read, the same owner, or a receiver that already has one there; a
   released folder can be moved; one `sub_brain_transfer` log line.
5. The plugin context: owned_items and hand_over for a bundled or pack plugin only; own_sub_brains() offers transfer;
   the contract lists them.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import tempfile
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
import accounts             # noqa: E402
import config as c          # noqa: E402
import handover             # noqa: E402
import main                 # noqa: E402
import own_sub_brain        # noqa: E402
import plugin_api           # noqa: E402
import plugins_host         # noqa: E402
import security_log         # noqa: E402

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
for uid, name in (("lan", "Lan"), ("minh", "Minh"), ("hoa", "Hoa")):
    accounts.create(uid, name, f"matkhau-{uid}-1")
access.clear_provider()
access.set_loader(None)
LANB = Path(own_sub_brain.create("lan", "Shop")["path"])
rf, lf, tf = main.reminders_feature, main.loop_feature, main.tasks_feature


def make_items():
    """lan owns: an agent and a workflow in Shop, a loop in its Sub Brain, two reminders, three jobs."""
    account_agents.record_author("Shop", "agent", "ban-hang", "lan")
    account_agents.record_author("Shop", "workflow", "chot-don", "lan")
    account_agents.record_author("Shop", "agent", "ke-toan", "minh")
    lf.save_loop(str(LANB), {"name": "Doc tin", "slug": "doc-tin", "enabled": True, "goal": "tom tat",
                             "interval_min": 120, "mode": "auto", "owner_chat": "web:s-lan", "body": "Tom tat tin.",
                             "account": "lan", "account_since": accounts.since("lan")})
    for label in ("Kiem kho", "Goi khach"):
        rf._create(str(SHOP), label, delay_min=60, mode="task", chat_id="web:s-lan", label=label,
                   allow_no_channel=True, origin_chat="web:s-lan", user_id="lan", user_since=accounts.since("lan"))
    rf._create(str(SHOP), "Cua minh", delay_min=60, mode="task", label="Cua minh", allow_no_channel=True,
               user_id="minh", user_since=accounts.since("minh"))
    ids = {}
    for title, status in (("Gom don", "todo"), ("Soan bao gia", "review"), ("Da xong", "done")):
        ids[title] = tf.store.enqueue(str(SHOP), title, title, status=status, user_id="lan", dedupe_title=False)
    return ids


async def run():
    ids = make_items()

    # ---- 1. owned ----
    got = handover.owned("lan")
    check("1. agents and workflows by author", got["agents"] == [{"brain": "Shop", "slug": "ban-hang"}]
          and got["workflows"] == [{"brain": "Shop", "slug": "chot-don"}], got)
    check("1. its loop", [x["id"] for x in got["loops"]] == ["doc-tin"] and got["loops"][0]["enabled"], got["loops"])
    check("1. its live reminders only", sorted(x["title"] for x in got["reminders"]) == ["Goi khach", "Kiem kho"],
          got["reminders"])
    check("1. its unfinished jobs only", sorted(x["title"] for x in got["tasks"]) == ["Gom don", "Soan bao gia"],
          got["tasks"])
    check("1. inbox chats named as unsupported, no errors", got["unsupported"] == ["inbox_chats"]
          and got["errors"] == {}, got)
    check("1. the owner or a bad id raises", raises(lambda: handover.owned("owner"), "unknown_account")
          and raises(lambda: handover.owned("../x"), "unknown_account"))
    check("1. an account with nothing owns nothing", all(handover.owned("hoa")[k] == [] for k in handover.KINDS))

    authors = account_agents._authors_path() if hasattr(account_agents, "_authors_path") else _STATE / ".agent_authors.json"
    keep = authors.read_text(encoding="utf-8")
    authors.write_text("{not json", encoding="utf-8")
    rpath = SHOP / "Javis" / "reminders.json"
    rkeep = rpath.read_text(encoding="utf-8")
    rpath.write_text("[1, 2", encoding="utf-8")
    try:
        got = handover.owned("lan")
        check("1. damaged author store and reminder file: nothing listed for them, no raise",
              got["agents"] == [] and got["reminders"] == [] and len(got["loops"]) == 1, got)
    except Exception as e:  # noqa: BLE001
        check("1. damaged data never raises", False, e)
    authors.write_text(keep, encoding="utf-8")
    rpath.write_text(rkeep, encoding="utf-8")

    # ---- 3. bad requests move nothing ----
    check("3. to itself", raises(lambda: handover.hand_over("lan", "lan"), "bad_receiver"))
    check("3. to an unknown account", raises(lambda: handover.hand_over("lan", "nobody"), "bad_receiver"))
    check("3. to a non-string", raises(lambda: handover.hand_over("lan", 5), "bad_receiver"))
    check("3. a bad kind", raises(lambda: handover.hand_over("lan", "minh", ["agents", "inbox_chats"]), "bad_kind"))
    check("3. from the owner", raises(lambda: handover.hand_over("owner", "minh"), "unknown_account"))
    check("3. nothing moved", len(handover.owned("lan")["tasks"]) == 2 and len(handover.owned("lan")["agents"]) == 1)

    # ---- 2. to another account, part by part, from a worker thread under the reminder lock ----
    main._MAIN_LOOP[0] = asyncio.get_running_loop()
    before = len(log_lines("handover"))
    out = await asyncio.to_thread(handover.hand_over, "lan", "minh", ["agents", "workflows", "loops", "reminders"])
    check("2. kinds limit what moves", sorted(out["moved"]) == ["agents", "loops", "reminders", "workflows"]
          and out["to"] == "minh" and out["errors"] == {}, out)
    mine = {(a["what"], a["slug"]): a["id"] for a in account_agents.authors()}
    check("2. authors moved, others' kept", mine[("agent", "ban-hang")] == "minh"
          and mine[("workflow", "chot-don")] == "minh" and mine[("agent", "ke-toan")] == "minh", mine)
    lp = lf.get_loop(str(LANB), "doc-tin")
    check("2. the loop is the receiver's, off, with no report chat", lp["account"] == "minh"
          and lp["account_since"] == accounts.since("minh") and not lp["enabled"] and lp["owner_chat"] == "", lp)
    rems = {r["label"]: r for r in rf._load(str(SHOP))["reminders"]}
    k = rems["Kiem kho"]
    check("2. reminders paused, stamped with the receiver, chats cleared", k["user_id"] == "minh"
          and k["user_since"] == accounts.since("minh") and k["status"] == "paused"
          and k["paused_reason"] == handover.REASON and k["chat_id"] == "" and k["origin_chat"] == "", k)
    check("2. another account's reminder untouched", rems["Cua minh"]["status"] == "pending", rems["Cua minh"])
    check("2. jobs not asked for stayed", len(handover.owned("lan")["tasks"]) == 2)
    check("2. one log line", len(log_lines("handover")) == before + 1)
    main._MAIN_LOOP[0] = None

    # ---- 2. jobs to the owner ----
    out = handover.hand_over("lan", "", ["tasks"])
    moved = {t["title"]: t["status"] for t in out["moved"]["tasks"]}
    check("2. unfinished jobs moved to the owner", moved == {"Gom don": "blocked", "Soan bao gia": "review"}, moved)
    t = tf.store.get_task(ids["Gom don"])
    check("2. a queued job waits for the owner to read it", t["user_id"] == "" and t["status"] == "blocked"
          and t["block_kind"] == "handover", t)
    check("2. a done job stays with the account", tf.store.get_task(ids["Da xong"])["user_id"] == "lan")
    evs = [e["event_type"] for e in tf.store.list_events(ids["Gom don"])]
    check("2. a handover event on the job", "handover" in evs, evs)

    # ---- 2. a store that raises: the others still move ----
    t2 = tf.store.enqueue(str(SHOP), "Viec cua minh", "x", status="ready", user_id="minh", dedupe_title=False)
    real = tf.store.hand_over_user

    def broken(*a, **k):
        raise RuntimeError("db gone")
    tf.store.hand_over_user = broken
    try:
        out = handover.hand_over("minh", "hoa")
    finally:
        tf.store.hand_over_user = real
    check("2. the broken store is reported", "tasks" in out["errors"] and out["moved"]["tasks"] == [], out)
    check("2. ... the rest moved", len(out["moved"]["agents"]) == 2 and len(out["moved"]["loops"]) == 1
          and len(out["moved"]["reminders"]) == 3, out["moved"])
    check("2. ... and the job is still minh's", tf.store.get_task(t2)["user_id"] == "minh")
    out = handover.hand_over("minh", "hoa", "tasks")
    t = tf.store.get_task(t2)
    check("2. to an account a queued job stays queued", t["user_id"] == "hoa" and t["status"] == "ready", t)

    # ---- 2. to the owner: the loop and reminders become the owner's ----
    handover.hand_over("hoa", "owner")
    lp = lf.get_loop(str(LANB), "doc-tin")
    check("2. a loop handed to the owner names no account", lp["account"] == "" and not lp["enabled"], lp)
    k = {r["label"]: r for r in rf._load(str(SHOP))["reminders"]}["Kiem kho"]
    check("2. a reminder handed to the owner names no account, stays paused", "user_id" not in k
          and k["status"] == "paused", k)
    check("2. the author record is dropped", not [a for a in account_agents.authors() if a["slug"] == "ban-hang"])

    # ---- 4. own_sub_brain.transfer ----
    before = len(log_lines("sub_brain_transfer"))
    check("4. unknown receiver", raises(lambda: own_sub_brain.transfer(LANB.name, "nobody"), "unknown_account"))
    check("4. the owner is no receiver", raises(lambda: own_sub_brain.transfer(LANB.name, "owner"), "unknown_account"))
    check("4. no such folder", raises(lambda: own_sub_brain.transfer("Khong co", "minh"), "not_found")
          and raises(lambda: own_sub_brain.transfer("..", "minh"), "not_found"))
    check("4. a main brain", raises(lambda: own_sub_brain.transfer("Shop", "minh"), "not_own_sub_brain"))
    check("4. the same owner", raises(lambda: own_sub_brain.transfer(LANB.name, "lan"), "same"))
    HOAB = Path(own_sub_brain.create("hoa", "Shop")["path"])
    check("4. a receiver with one there already", raises(lambda: own_sub_brain.transfer(LANB.name, "hoa"), "has_one"))
    res = own_sub_brain.transfer(str(LANB), "minh")
    check("4. moved to the receiver", res["from"] == "lan" and res["to"] == "minh"
          and own_sub_brain.owner_of(LANB) == "minh" and own_sub_brain.find("lan") == []
          and [x["folder"] for x in own_sub_brain.find("minh")] == [LANB.name], res)
    check("4. one log line", len(log_lines("sub_brain_transfer")) == before + 1)
    own_sub_brain.release_account("hoa")
    check("4. a released folder can be moved", own_sub_brain.transfer(HOAB.name, "lan")["from"] == "hoa"
          and own_sub_brain.owner_of(HOAB) == "lan")
    plain = _BRAINS / "Phu"
    (plain / "Javis").mkdir(parents=True)
    import sub_brain
    sub_brain.write_parent(plain, "Shop")
    check("4. a Sub Brain nobody owns", raises(lambda: own_sub_brain.transfer("Phu", "minh"), "not_own_sub_brain"))
    bj = HOAB / "Javis" / "brain.json"
    keep = bj.read_text(encoding="utf-8")
    bj.write_text("{broken", encoding="utf-8")
    check("4. a claim that cannot be read", raises(lambda: own_sub_brain.transfer(HOAB.name, "minh"), "unreadable"))
    bj.write_text(keep, encoding="utf-8")

    # ---- 5. the plugin context ----
    pctx = plugins_host.PluginContext("biz", "pack", plugins_host.STATE_DIR, None)
    user_ctx = plugins_host.PluginContext("biz", "user", plugins_host.STATE_DIR, None)
    for name, call in (("owned_items", lambda x: x.owned_items("lan")),
                       ("hand_over", lambda x: x.hand_over("lan", "minh"))):
        try:
            call(user_ctx)
            refused = False
        except PermissionError:
            refused = True
        check(f"5. {name}: refused for a user plugin", refused)
    check("5. owned_items for a pack plugin", set(handover.KINDS) <= set(pctx.owned_items("minh")))
    out = pctx.hand_over("minh", "", ["agents"])
    check("5. hand_over for a pack plugin, logged with its name", out["to"] == "owner"
          and "plugin biz" in (log_lines("handover")[0].get("detail") or ""), log_lines("handover")[:1])
    check("5. own_sub_brains offers transfer", pctx.own_sub_brains().transfer is own_sub_brain.transfer)
    con = plugin_api.contract()
    check("5. the contract lists them", "owned_items" in json.dumps(con) and "hand_over" in json.dumps(con)
          and "transfer" in con.get("own_sub_brains", {}), sorted(con)[:20])


asyncio.run(run())
print(f"\n{len(_fails)} failed" if _fails else "\nall ok")
raise SystemExit(1 if _fails else 0)
