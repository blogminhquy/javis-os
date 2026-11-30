"""Auto jobs stuck on a dead end: the card says what to do, Retry really retries, and a job left stuck closes by itself.

    python tests/run.py resonance_stuck_jobs -v

Since 30/11/2026 an engine block names its fix and has a Change engine button and a working Retry; "Ask for a re-check"
shows only on finished jobs; dead-end blocks close after 3 days with a notice. Real SQLite store, no model call.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import tempfile
import time
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-resonance-stuck-")

import agent_jobs  # noqa: E402
import resonance as R  # noqa: E402
import resonance_heartbeat as HB  # noqa: E402
import resonance_store as RS  # noqa: E402
import _resonance_agent as RA  # noqa: E402

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(extra)[:400]}" if extra and not cond else ""))
    if not cond:
        _fails.append(name)


FIX = json.loads((Path(ROOT) / "tests" / "fixtures" / "resonance" / "mvp_cases.json").read_text(encoding="utf-8"))
BRAIN = str(Path(tempfile.mkdtemp(prefix="brain-stuck-")).resolve())
(Path(BRAIN) / "Javis").mkdir(parents=True)
P = RS.Principal("agent", "javis", BRAIN)
OWNER = RS.Principal("owner", "owner", BRAIN)
store = RS.GoalStore()
RA.preapprove()
RA.enable(store, BRAIN)
AGENT = store.agent(BRAIN, RA.SLUG)
_n = {"mid": 0}


def make_goal():
    _n["mid"] += 1
    d0 = R.GoalDeps(engine_factory=lambda s, t: (None, {"blocked": "no call"}), budget=R.CallBudget(0), store=store)
    return asyncio.run(R.form_goal(R.message_ref("s1", _n["mid"]), {
        "principal": P, "brain_root": BRAIN, "session_id": "s1", "message_id": _n["mid"],
        "user_text": FIX["goal"]["user_text"], "constraints": [], "budget_calls": 12,
        "proposal": dict(FIX["goal"]["proposal"]), **RA.ctx(AGENT)}, d0))


def job(gid):
    rows = agent_jobs._auto_jobs(AGENT["agent_key"], store, OWNER)
    return next((x for x in rows if x["id"] == f"goal:{gid}"), None)


def age(gid, days):
    with store._conn() as c:
        c.execute("UPDATE goals SET updated_at=? WHERE id=?", (time.time() - days * 86400, gid))


def pending_codes(gid):
    with store._conn() as c:
        return [r[0] for r in c.execute("SELECT code FROM wake_reasons WHERE goal_id=? AND state='pending'", (gid,))]


# The copies in agent_jobs stay equal to the source of truth.
check("agent_jobs constants match the store and resonance",
      agent_jobs.ENGINE_BLOCKS == R.ENGINE_BLOCKS and agent_jobs.STUCK_REASONS == RS.GoalStore.STUCK_REASONS
      and agent_jobs.STUCK_CLOSE_DAYS * 86400 == RS.GoalStore.STUCK_CLOSE_S)
check("Retry is new input from the owner: it opens a work turn", HB.classify("user_retry") == HB.NEW)

# ───────────── the card of a goal stuck on the background engine ─────────────
g = make_goal()
store.set_run_state(P, g.id, "blocked", "engine_blocked")
j = job(g.id)
check("stuck on the engine: needs you, names the fix, not the raw reason",
      j and j["bucket"] == "needs_you" and j["next"] == {"code": "engine"}, j)
check("card offers Change engine (Models page) and Retry",
      j["fix"] == "models" and j["resume"] == {"goal_id": g.id, "revision": g.revision, "label": "retry"}, j)
check("card says it closes by itself", j["auto_close_days"] == 3, j)

# ───────────── Retry ─────────────
res = R.apply_command(store, OWNER, g.id, "resume", {}, BRAIN, lambda: "engine openai-oauth has native tools")
st = store.run_state(OWNER, g.id) or {}
check("Retry while the engine is still unfit: refused with a plain reason, still blocked",
      res["ok"] is False and res["error"] and "Mô hình" in res["error"] + R._t("Mô hình", "Models")
      and st.get("block_reason") == "engine_blocked", (res, st))
check("refused Retry queues no work turn", "user_retry" not in pending_codes(g.id), pending_codes(g.id))

res = R.apply_command(store, OWNER, g.id, "resume", {}, BRAIN, lambda: "")
st = store.run_state(OWNER, g.id) or {}
check("Retry after fixing the engine: unblocked", res == {"ok": True, "status": "retried"}
      and st.get("block_reason") == "" and st.get("run_state") == "ready", (res, st))
check("Retry queues a real work turn (user_retry), not a bare re-check", "user_retry" in pending_codes(g.id),
      pending_codes(g.id))
check("unblocked goal no longer waits for the owner", job(g.id)["bucket"] != "needs_you", job(g.id))

# ───────────── closes by itself ─────────────
g_old = make_goal()
store.set_run_state(P, g_old.id, "blocked", "engine_blocked")
g_new = make_goal()
store.set_run_state(P, g_new.id, "blocked", "engine_blocked")
g_paused = make_goal()
store.set_run_state(P, g_paused.id, "blocked", "budget")
store.set_paused(OWNER, g_paused.id, True)
g_human = make_goal()
store.set_run_state(P, g_human.id, "blocked", "human_confirmation")
for gid in (g_old.id, g_paused.id, g_human.id):
    age(gid, 4)
age(g_new.id, 1)

closed = store.close_stuck()
check("only the dead end older than 3 days closes", closed == [g_old.id], closed)
check("closed goal is cancelled", store.get(OWNER, g_old.id).status == "cancelled")
check("a paused goal (owner's choice) and one waiting for the owner's review stay open",
      store.get(OWNER, g_paused.id).status == "active" and store.get(OWNER, g_human.id).status == "active")
check("a younger stuck goal stays open", store.get(OWNER, g_new.id).status == "active")
check("second sweep closes nothing more", store.close_stuck() == [])

with store._conn() as c:
    ob = [r["kind"] for r in c.execute("SELECT kind FROM outbox WHERE goal_id=?", (g_old.id,))]
check("the close sends the owner one notice", ob.count("goal.expired") == 1, ob)
check("goal.expired is a notice kind the outbox delivers", "goal.expired" in R.NOTIFY_KINDS)
text = R.notice_text(store.get(OWNER, g_old.id), "goal.expired", {"days": 3})
check("notice says Javis closed it and how to try again", "3" in text and ("chat" in text), text)
jo = job(g_old.id)
check("closed card shows why, in the Done bucket", jo["bucket"] == "done" and jo["reason_code"] == "stuck_closed", jo)

# The engine notice now names the fix instead of the mechanism.
blk = R.notice_text(store.get(OWNER, g_new.id), "goal.blocked", {"code": "engine_blocked", "detail": "x"})
check("engine notice tells the owner what to do", ("Mô hình" in blk or "Models" in blk) and "provider" not in blk, blk)

if _fails:
    raise SystemExit(f"{len(_fails)} FAIL: {_fails}")
print("all ok")
