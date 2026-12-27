"""Background work of an account that is not the owner (C7, Javis Business v4, 2026-12-20).

    python tests/run.py account_background      (no network)

Contract (server/account_background.py):
1. Fallback: a provider that did not declare the "background" kind gives accounts nothing: no tool in their list, the
   tools refused at the call, every create refused. The owner is unchanged.
2. Levels: "reminder" makes reminders and one-off Kanban jobs (a brain it may write); "loop" also makes loops, in its
   own Sub Brain only. A workflow route, a script job and the owner's assistants are refused.
3. Stamping: a reminder stores `user_id` and `user_since`, a loop file `account: {id, since}`, a Kanban job its
   `user_id`. The recipient is the turn's own chat, never the one the model names.
4. Runs: every engine run of that work (reminder job, loop round and its check, Kanban specifier, worker, checker) runs
   in the account's confined lane (main._member_stream through AccountEngine), on a turn stamped with the account, at
   the item's level, with the hub's list for that account; never on the owner's background engine.
5. Results go to the account only: the reminder's report carries the account's user_id and its own chat; the owner's
   incident desk is not told.
6. Held: a level taken back, a locked account, no provider (D12), a removed account (a new one with the same id
   inherits nothing): the reminder or loop is paused with the reason and does not run; queued jobs wait.
7. Own items only: the member routes and the tools list, switch and cancel only the account's own items; the owner
   gets 400 on /me/background.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import tempfile
import time
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-account-bg-"))
_STATE, _BRAINS = _TMP / "state", _TMP / "brains"
SHOP = _BRAINS / "Shop"
for d in (_STATE, SHOP / "notes", _BRAINS / "Brain Default"):
    d.mkdir(parents=True)
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["BRAINS_DIR"] = str(_BRAINS)
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"

import access               # noqa: E402
import account_background   # noqa: E402
import accounts             # noqa: E402
import config as c          # noqa: E402
import identity             # noqa: E402
import main                 # noqa: E402
import mcp_hub              # noqa: E402
import own_sub_brain        # noqa: E402
import plugins_host         # noqa: E402
import tasks                # noqa: E402
import turn_context         # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:400]}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


OWNER_PW = "matkhau-chu-1"
cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password(OWNER_PW)))}
cfg["mcp"] = {**(cfg.get("mcp") or {}), "lazy_tools": False}
c.write_settings(cfg)
accounts.create("lan", "Lan", "matkhau-lan-1")
accounts.create("minh", "Minh", "matkhau-minh-1")
access.clear_provider()
access.set_loader(None)
LANB = Path(own_sub_brain.create("lan", "Shop")["path"])

LEVEL = {"lan": "loop", "minh": "reminder"}
GRANT = {("minh", "Shop")}


def provider(q):
    kind = q.get("kind")
    if kind == "background":
        have = LEVEL.get(q.get("user_id"), "")
        return {"loop": 2, "reminder": 1}.get(have, 0) >= {"loop": 2, "reminder": 1}[q["level"]]
    if kind in ("brain", "brain_write"):
        return (q.get("user_id"), q.get("brain")) in GRANT
    return kind in ("route", "socket", "channel")


# ---- the confined lane, recorded instead of a real engine ----
RUNS = []


def fake_stream(prov, api_key, api_model, messages, reasoning, tools, route, root, tag, engine_grant=None, mode="full"):
    turn = dict(turn_context.current() or {})
    RUNS.append({"prov": prov, "mode": mode, "root": str(root), "tag": tag, "turn": turn,
                 "hub_account": mcp_hub._hub_account(), "system": messages[0]["content"], "prompt": messages[-1]["content"],
                 "tools": sorted(route)})

    async def gen():
        yield {"type": "text", "content": "DONE by " + str(turn.get("user_id"))}
    return gen()


main._member_stream = fake_stream
main._chat_provider = lambda mcfg: ("openrouter", "api", "test-key", "test-model")


def turn_for(user_id, sid="s-1", kenh="dashboard"):
    t = turn_context.make(kenh, session_id=sid, chat_id=sid, la_chu=(user_id == "owner"))
    return identity.stamp_turn(t, identity.user(user_id, "session"), str(LANB if user_id == "lan" else SHOP))


async def as_user(user_id, work, sid="s-1"):
    tok = turn_context.bind(turn_for(user_id, sid))
    try:
        return await work()
    finally:
        turn_context.reset(tok)


def plugin_call(name, root):
    _tools, route = plugins_host.plugin_tools("full", str(root))
    return route[name]["call"]


SENT = []


async def rec_send(chat_id, text, viec=None, web="", brain="", dedup="", notice=None, in_chat=True, buttons=None,
                   user_id=None):
    SENT.append({"chat_id": chat_id, "text": text, "user_id": user_id, "brain": brain})
    return True, ""

INCIDENTS = []


async def run():
    rf, lf, tf = main.reminders_feature, main.loop_feature, main.tasks_feature
    rf.deps.send_telegram = rec_send
    rf.deps.incident_hook = lambda *a, **k: INCIDENTS.append((a, k))
    lf.deps.incident_hook = lambda *a, **k: INCIDENTS.append((a, k))
    reports = []

    async def rec_report(owner_chat, text, *, quiet=False, viec=None, web="", brain="", dedup="", buttons=None,
                         user_id=None):
        reports.append({"chat": owner_chat, "user_id": user_id})
        return True, ""
    lf.deps.report = rec_report
    sid_lan = main.get_store().create_session(brain=str(LANB), engine="", channel="web", user_id="lan")
    sid_minh = main.get_store().create_session(brain=str(SHOP), engine="", channel="web", user_id="minh")
    sched_lan, sched_shop = plugin_call("javis_schedule", LANB), plugin_call("javis_schedule", SHOP)
    task_shop = plugin_call("javis_task", SHOP)

    # ---- 1. fallback: a provider that did not declare "background" ----
    access.set_provider(provider, "test-bg")
    check("1. undeclared: no level for an account", account_background.level("lan") == ""
          and access.background_level("lan") == "")
    out = await as_user("minh", lambda: sched_shop({"op": "create", "name": "Uong nuoc", "prompt": "Uong nuoc",
                                                    "schedule": "30 phut nua", "notify_only": True}), sid_minh)
    check("1. undeclared: the tool is refused at the call", str(out).startswith("ERROR") and "javis_schedule" in str(out), out)
    out = await as_user("minh", lambda: task_shop({"op": "list"}), sid_minh)
    check("1. undeclared: javis_task too", str(out).startswith("ERROR") and "javis_task" in str(out), out)

    async def lan_list():
        _t, route = await mcp_hub.discover_all("full", vault_root=str(LANB), force_lazy=False)
        return {fn for fn, e in route.items() if e.get("source_type") == "plugin"}
    check("1. undeclared: no plugin tool in the account's list", await as_user("lan", lan_list, sid_lan) == set())
    check("1. undeclared: every create is refused", account_background.create_refusal("lan", "reminder", LANB) != "")
    check("1. the owner keeps the most", access.background_level("owner") == "loop")
    check("1. a look-alike tool name from another plugin is never one of them",
          not account_background.is_tool_of_plugin("javis_task", "javis-task", "user")
          and not account_background.is_tool_of_plugin("javis_task", "other", "bundled")
          and account_background.is_tool_of_plugin("javis_schedule", "javis-schedule", "bundled"))

    # ---- 2. levels ----
    access.set_provider(provider, "test-bg", kinds=["background"])
    check("2. declared: the provider's levels", account_background.level("lan") == "loop"
          and account_background.level("minh") == "reminder")
    mcp_hub._cache.clear()
    got = await as_user("lan", lan_list, sid_lan)
    check("2. the account's list holds the two background tools and no other plugin tool",
          got == {"javis_task", "javis_schedule"}, got)
    out = await as_user("minh", lambda: sched_shop({"op": "create", "name": "Bao cao", "prompt": "Viet bao cao",
                                                    "schedule": "mỗi 2 tiếng"}), sid_minh)
    check("2. level reminder: no loop", str(out).startswith("ERROR"), out)
    out = await as_user("minh", lambda: sched_shop({"op": "create", "name": "Kiem kho", "prompt": "Dem hang ton",
                                                    "schedule": "0 7 * * *", "chat_id": "123456"}), sid_minh)
    check("2. level reminder: a reminder is made (a daily one)", "id r_" in str(out), out)
    said = [str(out)]
    out = await as_user("lan", lambda: sched_shop({"op": "create", "name": "Loop shop", "prompt": "x",
                                                   "schedule": "mỗi 2 tiếng"}), sid_lan)
    check("2. level loop: never in a brain that is not its own Sub Brain", str(out).startswith("ERROR"), out)
    out = await as_user("lan", lambda: sched_lan({"op": "create", "name": "Doc tin", "prompt": "Tom tat tin moi",
                                                  "schedule": "mỗi 2 tiếng", "muc_quyen": "auto"}), sid_lan)
    check("2. level loop: a loop in its own Sub Brain", "Javis/loops/doc-tin.md" in str(out), out)
    said.append(str(out))
    for bad in ({"script": "x.py"}, {"agent": "seller"}, {"speak": True}, {"notify_agent": "seller"}):
        out = await as_user("minh", lambda: sched_shop({"op": "create", "name": "B", "prompt": "b",
                                                        "schedule": "30 phut nua", **bad}), sid_minh)
        check(f"2. refused for an account: {sorted(bad)[0]}", str(out).startswith("ERROR"), out)
    out = await as_user("minh", lambda: task_shop({"op": "add", "title": "Gom don", "route": "wf:abc"}), sid_minh)
    check("2. a job on a workflow route is refused", str(out).startswith("ERROR"), out)
    out = await as_user("minh", lambda: task_shop({"op": "add", "title": "Gom don hom nay", "intent": "gom",
                                                   "chat_id": "999"}), sid_minh)
    check("2. a one-off job in a brain it may write", "t_" in str(out) and not str(out).startswith("ERROR"), out)
    said.append(str(out))
    # 2026-12-27: the list is the Tasks item of the account's menu, no card on its Account page any more.
    check("2. each answer sends the account to Tasks in its menu", all(
        "Tasks in" in x or "Nhiệm vụ trong menu" in x for x in said) and not any(
        w in x for x in said for w in ("Account page", "trang Tài khoản", "no Tasks page")), said)
    out = await as_user("lan", lambda: plugin_call("javis_task", SHOP)({"op": "add", "title": "Khong duoc"}), sid_lan)
    check("2. not in a brain it may not write", str(out).startswith("ERROR"), out)

    # ---- 3. stamping ----
    rems = rf._load(str(SHOP)).get("reminders", [])
    mine = [r for r in rems if r.get("label") == "Kiem kho"]
    check("3. the reminder records the account and its record", len(mine) == 1 and mine[0].get("user_id") == "minh"
          and mine[0].get("user_since") == accounts.since("minh"), mine)
    check("3. its recipient is the turn's own chat, not the one the model named",
          mine and mine[0].get("chat_id") == "web:" + sid_minh, mine)
    loop_text = (LANB / "Javis" / "loops" / "doc-tin.md").read_text(encoding="utf-8")
    check("3. the loop file names the account", json.dumps({"id": "lan", "since": accounts.since("lan")}) in loop_text,
          loop_text)
    lp = lf.get_loop(str(LANB), "doc-tin")
    check("3. ... and reads back as the account's, off, at its level", lp["account"] == "lan" and not lp["enabled"]
          and lp["mode"] == "auto" and lp["owner_chat"] == "web:" + sid_lan, lp)
    job = next(t for t in tf.store.user_tasks("minh") if t["title"] == "Gom don hom nay")
    full_job = tf.store.get_task(job["id"])
    check("3. the job records the account and the turn's chat", full_job["user_id"] == "minh"
          and full_job["chat_id"] == "web:" + sid_minh, full_job)

    # ---- 4/5. runs in the confined lane, results to the account ----
    RUNS.clear()
    SENT.clear()
    INCIDENTS.clear()
    await rf._fire(str(SHOP), mine[0])
    check("4. the reminder ran in the account's lane, stamped with it", len(RUNS) == 1
          and RUNS[0]["turn"].get("user_id") == "minh" and RUNS[0]["hub_account"] == "minh", RUNS)
    check("4. ... at its level, in its brain", RUNS and RUNS[0]["mode"] == "full" and RUNS[0]["root"] == str(SHOP), RUNS)
    check("4. ... with the account's prompt (member_chat.HEAD), not the owner's",
          bool(RUNS) and RUNS[0]["system"].startswith(main.member_chat.HEAD), RUNS[0]["system"][:200] if RUNS else "")
    check("5. the result goes to the account's own chat, as the account", len(SENT) == 1
          and SENT[0]["user_id"] == "minh" and SENT[0]["chat_id"] == "web:" + sid_minh
          and "DONE by minh" in SENT[0]["text"], SENT)
    RUNS.clear()
    res = await lf.run_cycle(str(LANB), "doc-tin", "manual")
    check("4. the loop round and its check ran in the account's lane", len(RUNS) == 2
          and all(r["turn"].get("user_id") == "lan" and r["hub_account"] == "lan" for r in RUNS)
          and RUNS[0]["mode"] == "auto" and RUNS[1]["mode"] == "suggest", [(r["mode"], r["turn"].get("user_id")) for r in RUNS])
    await asyncio.sleep(0.05)
    check("5. the loop reports to the account", reports and reports[-1]["user_id"] == "lan"
          and reports[-1]["chat"] == "web:" + sid_lan, reports)
    eng = tf._base_cli(full_job, None, "full", "execute")
    check("4. every engine run of the account's job is the account's lane", isinstance(eng, account_background.AccountEngine)
          and eng.user_id == "minh" and eng.javis_mode == "full", type(eng))
    RUNS.clear()
    out, err, _tools = await tf._query(eng, "do it")
    check("4. ... and runs there", out == "DONE by minh" and RUNS and RUNS[0]["turn"].get("user_id") == "minh", (out, err))
    owner_job = {"id": "t_owner", "brain_root": str(SHOP), "user_id": "", "metadata": {}}
    check("4. the owner's job keeps the owner's engine", not isinstance(
        tf._base_cli(owner_job, [], "suggest", "specifier"), account_background.AccountEngine))
    wf = await tf._execute({**full_job, "route": "wf:abc"})
    check("4. an account's job never runs a workflow", wf[1] != "" and not wf[0], wf)
    tok = turn_context.bind(turn_for("owner"))
    try:
        check("4. the owner's turn builds no account engine", account_background.engine_for_turn(str(SHOP), "full", "x")
              is None)
    finally:
        turn_context.reset(tok)
    check("5. the owner's incident desk heard nothing", INCIDENTS == [], INCIDENTS)

    # ---- 6. held ----
    LEVEL["minh"] = ""
    RUNS.clear()
    SENT.clear()
    rem = next(r for r in rf._load(str(SHOP))["reminders"] if r["id"] == mine[0]["id"])
    await rf._fire(str(SHOP), rem)
    rem = next(r for r in rf._load(str(SHOP))["reminders"] if r["id"] == mine[0]["id"])
    check("6. level taken back: the reminder is paused with the reason and did not run",
          rem["status"] == "paused" and rem.get("paused_reason") and not RUNS and not SENT, rem)
    check("6. ... queued jobs of the account wait", tasks._account_hold_reason("minh", str(SHOP)) != "")
    LEVEL["minh"] = "reminder"
    check("6. given back: queued jobs may start", tasks._account_hold_reason("minh", str(SHOP)) == "")
    accounts.set_status("lan", accounts.LOCKED)
    RUNS.clear()
    res = await lf.run_cycle(str(LANB), "doc-tin", "scheduled")
    st = lf.read_state(str(LANB)).get("doc-tin", {})
    check("6. a locked account's loop is paused with the reason and does not run",
          not RUNS and res.get("auto_paused") and st.get("auto_paused_reason"), (res, st))
    accounts.set_status("lan", accounts.ACTIVE)
    access.clear_provider()
    check("6. D12: no provider, nothing runs or is made", account_background.hold_reason("minh", "reminder", SHOP) != ""
          and account_background.create_refusal("lan", "loop", LANB) != "" and account_background.level("lan") == "")
    access.set_provider(provider, "test-bg", kinds=["background"])

    # ---- 7. own items only ----
    def session_for(user):
        client = TestClient(main.app)
        r = client.post("/auth/login", data={"username": user, "password": f"matkhau-{user}-1"},
                        headers={"host": "localhost"})
        return client, r.status_code
    lan_cl, st_lan = session_for("lan")
    minh_cl, st_minh = session_for("minh")
    check("7. the accounts sign in", st_lan == 200 and st_minh == 200, (st_lan, st_minh))
    got = lan_cl.get("/me/background", headers={"host": "localhost"}).json()
    check("7. lan sees only its own items", got.get("level") == "loop" and [x["id"] for x in got["loops"]] == ["doc-tin"]
          and got["reminders"] == [] and got["tasks"] == [], got)
    check("7. each brain is named as in the brain list, never a folder path",
          got["loops"][0]["brain"] == LANB.name and str(_TMP) not in json.dumps(got), got)
    menu = lan_cl.get("/me/background?menu=1", headers={"host": "localhost"}).json()
    check("7. the menu question: a level shows the page, no item in the answer", menu == {"ok": True, "level": "loop", "shown": True}, menu)
    access.clear_provider()
    access.set_provider(lambda q: False if q.get("kind") == "background" else provider(q), "test-bg",
                        kinds=["background"])
    menu = lan_cl.get("/me/background?menu=1", headers={"host": "localhost"}).json()
    check("7. no level but items left: the page stays in the menu", menu == {"ok": True, "level": "", "shown": True}, menu)
    _items = account_background.own_items
    for status, shown in (("done", False), ("cancelled", False), ("blocked", True)):
        account_background.own_items = lambda uid, s=status: {"reminders": [], "loops": [], "tasks": [{"status": s}]}
        menu = lan_cl.get("/me/background?menu=1", headers={"host": "localhost"}).json()
        check(f"7. no level and only a {status} job: shown {shown}", menu.get("shown") is shown, menu)
    account_background.own_items = _items
    access.set_provider(provider, "test-bg", kinds=["background"])
    got_m = minh_cl.get("/me/background", headers={"host": "localhost"}).json()
    check("7. minh sees its reminder and its job", [x["title"] for x in got_m["reminders"]] == ["Kiem kho"]
          and [x["title"] for x in got_m["tasks"]] == ["Gom don hom nay"], got_m)
    r = lan_cl.post("/me/background/cancel", json={"kind": "reminder", "brain": str(SHOP), "id": mine[0]["id"]},
                    headers={"host": "localhost"})
    check("7. another account's reminder reads as not found", r.status_code == 404, r.text)
    r = lan_cl.post("/me/background/cancel", json={"kind": "task", "brain": str(SHOP), "id": job["id"]},
                    headers={"host": "localhost"})
    check("7. ... and so does its job", r.status_code == 404, r.text)
    out = await as_user("lan", lambda: plugin_call("javis_task", LANB)({"op": "cancel", "id": job["id"]}), sid_lan)
    check("7. the tool cannot cancel another account's job either", str(out).startswith("ERROR"), out)
    r = lan_cl.post("/me/background/switch", json={"kind": "loop", "brain": LANB.name, "id": "doc-tin", "on": True},
                    headers={"host": "localhost"})
    check("7. lan switches its own loop on (the pause cleared)", r.status_code == 200
          and lf.get_loop(str(LANB), "doc-tin")["enabled"]
          and not lf.read_state(str(LANB)).get("doc-tin", {}).get("auto_paused_reason"), r.text)
    r = minh_cl.post("/me/background/switch", json={"kind": "reminder", "brain": str(SHOP), "id": mine[0]["id"],
                                                     "on": True}, headers={"host": "localhost"})
    check("7. minh resumes its paused reminder", r.status_code == 200 and next(
        x for x in rf._load(str(SHOP))["reminders"] if x["id"] == mine[0]["id"])["status"] == "pending", r.text)
    out = await as_user("minh", lambda: sched_shop({"op": "list"}), sid_minh)
    check("7. the tool lists only its own items", "Kiem kho" in str(out) and "doc-tin" not in str(out), out)
    r = minh_cl.post("/me/background/cancel", json={"kind": "task", "brain": str(SHOP), "id": job["id"]},
                     headers={"host": "localhost"})
    check("7. minh cancels its own job", r.status_code == 200 and tf.store.get_task(job["id"])["status"] == "cancelled",
          r.text)
    owner_cl = TestClient(main.app)
    owner_cl.post("/auth/login", data={"username": "admin", "password": OWNER_PW}, headers={"host": "localhost"})
    r = owner_cl.get("/me/background", headers={"host": "localhost"})
    check("7. the owner keeps the Tasks page: 400 here", r.status_code == 400, r.text)

    # ---- 8. results only to the account's own chats (decision 2026-12-20) ----
    import channel_links
    import inbox
    code = channel_links.issue_code("minh", "telegram")["code"]
    channel_links.redeem("telegram", "777001", code, name="Minh TG", private=True)
    r = main._account_report_route("web:" + sid_minh, "", "minh")
    check("8. its own web chat: that chat", r["chat"] == sid_minh and not r.get("note"), r)
    r = main._account_report_route("777001", "", "minh")
    check("8. its own linked Telegram chat: that chat", r["external"] == "777001" and not r.get("note"), r)
    for other in ("web:" + sid_lan, "123456789", "zalo:5555", "web:no-such-session"):
        r = main._account_report_route(other, str(SHOP), "minh")
        check(f"8. not its own ({other[:14]}): the bell only, with a note", r["chat"] == "" and r["external"] == ""
              and r.get("note"), r)
    r = main._account_report_route("777001", "", "lan")
    check("8. another account's linked chat is not lan's", r["external"] == "" and r.get("note"), r)
    SENT_TG = []
    real_send = main._gui_qua_kenh

    async def fake_send(target, text, **kw):
        SENT_TG.append(target)
        return True, ""
    main._gui_qua_kenh = fake_send
    try:
        await main._notify_owner("123456789", "KET-QUA-OWNER-EDITED", kind="report", source="reminder",
                                 brain=str(SHOP), user_id="minh")
    finally:
        main._gui_qua_kenh = real_send
    items = inbox.danh_sach(40, user="minh")
    hit = [it for it in items if "KET-QUA-OWNER-EDITED" in json.dumps(it, ensure_ascii=False)]
    check("8. an owner-edited recipient: nothing is sent there", "123456789" not in SENT_TG, SENT_TG)
    body = str((hit[0] if hit else {}).get("body") or "")
    check("8. ... the result is in the account's bell, with the note after it",
          body.startswith("KET-QUA-OWNER-EDITED") and len(body) > len("KET-QUA-OWNER-EDITED") + 20
          and "KET-QUA" in str(hit[0].get("title")), hit[:1])
    check("8. ... and not in the owner's bell", not [it for it in inbox.danh_sach(80, user=identity.OWNER_ID)
                                                     if "KET-QUA-OWNER-EDITED" in json.dumps(it, ensure_ascii=False)])

    # ---- 9. jobs in its own Sub Brain start without the board's switch (decision 2026-12-20) ----
    out = await as_user("lan", lambda: plugin_call("javis_task", LANB)({"op": "add", "title": "Tom tat tuan"}), sid_lan)
    check("9. lan queues a job in its own Sub Brain", "t_" in str(out) and not str(out).startswith("ERROR"), out)
    check("9. ... and is sent to Tasks in its menu", "Nhiệm vụ trong menu" in str(out) or "Tasks in your menu" in str(out), out)
    lan_job = next(t for t in tf.store.user_tasks("lan") if t["title"] == "Tom tat tuan")
    check("9. ... told it runs there, not that orchestration is off",
          "AI tự vận hành" not in str(out) and "self-driving" not in str(out) and "orchestration" not in str(out), out)
    check("9. its board's switch is off", tf.store.board_mode(tf._ensure(str(LANB))) != "auto")
    shop_root = tf._ensure(str(SHOP))
    minh_shop = tf.store.next_candidate(shop_root)
    picked = {t["id"] for t in tf._scan_candidates(set())}
    check("9. the dispatcher picks the account's job on its own Sub Brain", lan_job["id"] in picked, picked)
    check("9. ... but nothing on a board that is not its own and is switched off", not any(
        tf.store.get_task(i)["brain_root"] == shop_root for i in picked), picked)
    LEVEL["lan"] = ""
    check("9. level taken back: the job no longer starts", lan_job["id"] not in {t["id"] for t in tf._scan_candidates(set())})
    LEVEL["lan"] = "loop"
    accounts.set_status("lan", accounts.LOCKED)
    check("9. a locked account's job does not start", lan_job["id"] not in {t["id"] for t in tf._scan_candidates(set())})
    accounts.set_status("lan", accounts.ACTIVE)
    del minh_shop

    # ---- 10. the item's level holds on every engine path (review 2026-12-20) ----
    seen = {}
    real = (main.grok_cli.co_co, main._hub_enabled, main.grok_cli.hub_entry, main.grok_cli._home_server_names,
            main._grok_member_stream)

    def cap_entry(url, headers):
        seen["headers"] = dict(headers)
        return {"url": url}

    async def no_tools(*a, **k):
        if False:
            yield {}
    main.grok_cli.co_co, main._hub_enabled = (lambda *f: True), (lambda: True)
    main.grok_cli.hub_entry, main.grok_cli._home_server_names = cap_entry, (lambda: None)
    main._grok_member_stream = no_tools
    try:
        for level in ("suggest", "auto"):
            seen.clear()
            [ev async for ev in main._grok_member_granted_stream(
                "m", [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}], root=str(SHOP),
                tag="t", user_id="minh", hub_tools=set(), turn_key="k-1", mode=level)]
            check(f"10. granted Grok carries the item's level ({level}) to the hub",
                  seen.get("headers", {}).get("X-Javis-Mode") == level, seen)
    finally:
        (main.grok_cli.co_co, main._hub_enabled, main.grok_cli.hub_entry, main.grok_cli._home_server_names,
         main._grok_member_stream) = real

    def hub_add(level, title, header="full"):
        t = turn_for("minh", sid_minh)
        t["hub_mode"] = level
        tok = turn_context.bind(t)     # the key lives only while its turn does
        key = turn_context.issue_key()
        body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                "params": {"name": "javis_task", "arguments": {"op": "add", "title": title}}}
        local = TestClient(main.app, base_url="http://127.0.0.1:7777", client=("127.0.0.1", 50000))
        r = local.post("/hub/mcp", json=body, headers={
            "Authorization": f"Bearer {key}", "X-Javis-Mode": header, "X-Javis-Bot": "1",
            "X-Javis-Vault": mcp_hub.vault_header_value(str(SHOP))})
        turn_context.reset(tok)
        return r.json()
    mcp_hub._cache.clear()

    def last_job(title):
        return next((tf.store.get_task(t["id"]) for t in tf.store.user_tasks("minh") if t["title"] == title), None)
    before = tf.store.user_counts("minh")["queued"]
    res = hub_add("suggest", "Ghi qua hub suggest")
    check("10. a turn held at suggest cannot write through a multiplexed tool, even with a 'full' header",
          tf.store.user_counts("minh")["queued"] == before and res.get("result", {}).get("isError"), res)
    res = hub_add("auto", "Ghi qua hub auto")
    job_auto = last_job("Ghi qua hub auto")
    check("10. a turn held at auto never hands out more than auto (the job it queues is capped, full asked)",
          job_auto is not None and job_auto["execution_mode"] == "auto", (res, job_auto and job_auto["execution_mode"]))
    res = hub_add("full", "Ghi qua hub full")
    job_full = last_job("Ghi qua hub full")
    check("10. ... while the same call at full keeps full (the check is the level)",
          job_full is not None and job_full["execution_mode"] == "full", res)
    for j in (job_auto, job_full):
        if j:
            await tf.cancel(j["id"], by="test")

    # ---- 11. whose model: the account's own, else the owner's background model (review 2026-12-20) ----
    st = {"model": {"main": {"provider": "anthropic-cli", "model": "opus"},
                    "auxiliary": {"provider": "grok-cli", "model": "grok-4"}}}
    got = main._member_background_cfg("minh", st, "reminder")
    check("11. no model of its own: the install's background model", got["main"]["provider"] == "grok-cli"
          and got["main"]["model"] == "grok-4", got.get("main"))
    real_own = main._member_model_cfg
    main.user_prefs.update("minh", {"main_model": {"provider": "openrouter", "model": "x/y"}})
    main._member_model_cfg = lambda uid, settings, top="": {"main": {"provider": "openrouter", "model": "x/y"},
                                                                   "openrouter_key": "k"}
    try:
        got = main._member_background_cfg("minh", st, "reminder")
        check("11. its own granted model first", got["main"] == {"provider": "openrouter", "model": "x/y"}, got)
        main._member_model_cfg = lambda uid, settings, top="": settings["model"]     # its pick cannot run: refused
        got = main._member_background_cfg("minh", st, "reminder")
        check("11. its pick refused: the background model again", got["main"]["provider"] == "grok-cli", got)
    finally:
        main._member_model_cfg = real_own
        main.user_prefs.update("minh", {"main_model": None})
    st_bad = {"model": {"main": {"provider": "anthropic-cli", "model": "opus"},
                        "auxiliary": {"provider": "openai", "model": "gpt"}}}
    got = main._member_background_cfg("minh", st_bad, "reminder")
    check("11. a background model with no key: the install's main model", got["main"]["provider"] == "anthropic-cli", got)

    # ---- 12. caps and time limits (review 2026-12-20) ----
    out = await as_user("minh", lambda: sched_shop({"op": "create", "name": "Qua day", "prompt": "x",
                                                    "schedule": "*/5 * * * *"}), sid_minh)
    check("12. a cron under 15 minutes is refused", str(out).startswith("ERROR"), out)
    out = await as_user("lan", lambda: sched_lan({"op": "create", "name": "Loop nhanh", "prompt": "x",
                                                  "schedule": "mỗi 10 phút"}), sid_lan)
    check("12. a loop under 15 minutes is refused", str(out).startswith("ERROR"), out)
    check("12. a hand-written account loop never repeats faster than 15 minutes",
          lf._norm_loop({"account": {"id": "lan", "since": 1}, "interval_min": 5}, "", "x")["interval_min"] == 15
          and lf._norm_loop({"interval_min": 5}, "", "x")["interval_min"] == 5)
    real_max = (account_background.MAX_REMINDERS, account_background.MAX_LOOPS, account_background.MAX_QUEUED_JOBS)
    account_background.MAX_REMINDERS = account_background.MAX_LOOPS = account_background.MAX_QUEUED_JOBS = 1
    try:
        check("12. at most N live reminders", account_background.create_refusal("minh", "reminder", SHOP) != "")
        check("12. at most N loops", account_background.create_refusal("lan", "loop", LANB) != "")
        check("12. at most N queued jobs", account_background.create_refusal("lan", "task", LANB) != "")
    finally:
        account_background.MAX_REMINDERS, account_background.MAX_LOOPS, account_background.MAX_QUEUED_JOBS = real_max
    check("12. the real caps", real_max == (20, 5, 20) and account_background.MIN_REPEAT_MIN == 15)
    await as_user("lan", lambda: plugin_call("javis_task", LANB)({"op": "add", "title": "Viec thu hai"}), sid_lan)
    lan_jobs = [t for t in tf.store.user_tasks("lan") if t["status"] in ("triage", "todo", "ready")]
    check("12. lan has two jobs waiting, and one may start", len(lan_jobs) >= 2 and any(
        tf.store.get_task(t["id"])["user_id"] == "lan" for t in tf._scan_candidates(set())), lan_jobs)
    first = lan_jobs[0]["id"]
    tf.store.claim(first, "w-test", 60)
    check("12. one running job per account: no second job of lan starts",
          not any(tf.store.get_task(t["id"])["user_id"] == "lan" for t in tf._scan_candidates(set())),
          [t["id"] for t in tf._scan_candidates(set())])

    CLEAN, SEEN_USER = [], []

    async def slow(user_id, root, prompt, **k):
        tok = turn_context.bind(identity.stamp_turn(turn_context.make("background"), identity.user(user_id), root))
        try:
            await asyncio.sleep(5)
            yield {"type": "final", "content": "late"}
        finally:
            turn_context.reset(tok)       # raises when run in another context than the bind
            CLEAN.append("reset")

    async def steady(user_id, root, prompt, **k):
        tok = turn_context.bind(identity.stamp_turn(turn_context.make("background"), identity.user(user_id), root))
        try:
            for i in range(3):
                await asyncio.sleep(0.01)
                SEEN_USER.append(identity.turn_user(turn_context.current()))
                yield {"type": "text", "content": f"step {i}"}
            yield {"type": "final", "content": "FINAL ANSWER"}
        finally:
            turn_context.reset(tok)
            CLEAN.append("steady-reset")
    real_runner = account_background._RUNNER
    try:
        account_background.set_runner(slow)
        eng = account_background.AccountEngine("minh", str(SHOP), "suggest", "t")
        eng.max_wall_s = 0.2
        t0 = time.monotonic()
        evs = [ev async for ev in eng.query("x")]
        check("12. a run past the background time cap is stopped", time.monotonic() - t0 < 2
              and evs and evs[-1]["type"] == "error", evs)
        check("12. ... and its own cleanup ran in its own context", CLEAN == ["reset"], CLEAN)
        account_background.set_runner(steady)
        eng = account_background.AccountEngine("minh", str(SHOP), "suggest", "t")
        eng.max_wall_s = 30
        evs = [ev async for ev in eng.query("x")]
        check("12. with a cap set, the final answer is kept and no error follows it",
              evs and evs[-1] == {"type": "final", "content": "FINAL ANSWER"}
              and not any(e["type"] == "error" for e in evs), evs)
        check("12. ... the turn the runner bound is seen in every later step", SEEN_USER == ["minh"] * 3
              and CLEAN[-1] == "steady-reset", (SEEN_USER, CLEAN))
    finally:
        account_background.set_runner(real_runner)

    # two creates at once cannot both pass the cap check (one lock per account around check and write)
    have = account_background.counts("minh")["reminder"]
    real_cap = account_background.MAX_REMINDERS
    account_background.MAX_REMINDERS = have + 1
    try:
        outs = await asyncio.gather(*[as_user("minh", lambda n=n: sched_shop({
            "op": "create", "name": f"Cung luc {n}", "prompt": "x", "schedule": "0 8 * * *"}), sid_minh)
            for n in (1, 2)])
    finally:
        account_background.MAX_REMINDERS = real_cap
    check("12. two creates at once: exactly one passes the cap", account_background.counts("minh")["reminder"] == have + 1
          and sum(1 for o in outs if str(o).startswith("ERROR")) == 1, outs)

    # two brains sharing a list name: cancel and switch find the one that keeps the item
    real_label = account_background._brain_label
    account_background._brain_label = lambda root: "Same" if str(root) in (str(SHOP), str(LANB)) else real_label(root)
    try:
        rem_id = mine[0]["id"]
        res = await account_background.switch_reminder("minh", "Same", rem_id, False)
        check("12. two brains with one name: the item's own brain is found",
              res.get("ok") and next(x for x in rf._load(str(SHOP))["reminders"] if x["id"] == rem_id)["status"]
              == "paused", res)
        res = await account_background.switch_reminder("minh", "Same", rem_id, True)
        check("12. ... both ways", res.get("ok"), res)
        res = await account_background.switch_loop("minh", "Same", "doc-tin", True)
        check("12. ... and never another account's item under the same name", res.get("code") == "not_found", res)
    finally:
        account_background._brain_label = real_label

    # ---- 13. the owner's edits keep the account key (review 2026-12-20) ----
    r = owner_cl.post("/loops", data={"name": "Doc tin", "slug": "doc-tin", "body": "Tom tat tin moi va gui",
                                      "mode": "suggest", "interval_min": "120", "brain": str(LANB)},
                      headers={"host": "localhost"})
    check("13. the owner's /loops save keeps the account", r.json().get("ok")
          and lf.get_loop(str(LANB), "doc-tin")["account"] == "lan", r.text)
    r = owner_cl.post("/loops/toggle", data={"slug": "doc-tin", "brain": str(LANB)}, headers={"host": "localhost"})
    check("13. the owner's toggle keeps the account", r.json().get("ok")
          and lf.get_loop(str(LANB), "doc-tin")["account"] == "lan", r.text)
    out = await as_user("owner", lambda: sched_lan({"op": "update", "id": "doc-tin", "prompt": "Viet lai"}), "s-owner")
    check("13. the owner's javis_schedule op=update keeps the account", not str(out).startswith("ERROR")
          and lf.get_loop(str(LANB), "doc-tin")["account"] == "lan"
          and lf.get_loop(str(LANB), "doc-tin")["account_since"] == accounts.since("lan"), out)

    # ---- 6b. removal: a new account with the same id inherits nothing ----
    accounts.remove("minh")
    time.sleep(0.01)
    accounts.create("minh", "Minh moi", "matkhau-minh-1")
    rem = next(r for r in rf._load(str(SHOP))["reminders"] if r["id"] == mine[0]["id"])
    check("6b. the old reminder is not the new account's", not account_background.mine(rem, "minh"))
    RUNS.clear()
    await rf._fire(str(SHOP), rem)
    rem = next(r for r in rf._load(str(SHOP))["reminders"] if r["id"] == mine[0]["id"])
    check("6b. ... and does not run for it: paused", rem["status"] == "paused" and not RUNS, rem)
    check("6b. the new account does not see it", account_background.own_items("minh")["reminders"] == [])


asyncio.run(run())
if _fails:
    print(f"\nFAILED: {_fails}")
    raise SystemExit(1)
print("\nALL OK")
