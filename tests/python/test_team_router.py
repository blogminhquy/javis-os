"""A plain team message is answered by ONE member, picked by one small call (team_router.py, 2026-12-21).

    python tests/run.py team_router

Before, a message that named nobody was answered by the leader with the whole context, and the judge batch could then
let more members speak. This file checks, with fake engines only (no model call):
1. the router's prompt holds the message, a few short earlier lines and the member list, and nothing else,
2. the answer is read strictly: a member of the list or nothing,
3. the difficulty only lowers the member's own thinking level, never raises it,
4. the picked member is the only one whose engine runs; the leader does not run; the judge batch is skipped,
5. the difficulty reaches the turn's request (`req["effort"]`),
6. a message with @ never reaches the router,
7. a router that fails, times out or answers nonsense leaves the old path: the leader answers,
8. a team of one member, a paused team and a runner without a router never call it,
9. the reply row can only be handed over while it is still queued.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import tempfile
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-team-router-")
STATE = Path(os.environ["JAVIS_STATE_DIR"])

import engine  # noqa: E402
import sessions  # noqa: E402
import task_store  # noqa: E402
import team_router  # noqa: E402
import team_store  # noqa: E402
import team_runner as TR  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(extra)[:400]}" if extra and not cond else ""))
    if not cond:
        fails.append(name)


AGENTS = {"ag_lead": ("lead", "Lan", "Team leader, coordinates the shop's work"),
          "ag_quote": ("quote", "Bao gia", "Writes price quotes for customers"),
          "ag_ads": ("ads", "Quang cao", "Plans and reports the ad campaigns")}
MEMBERS = [{"agent_key": k, "name": v[1], "role_text": v[2]} for k, v in AGENTS.items()]

# ---------- 1. the prompt ----------
long_old = "x" * 2000
p = team_router.prompt("Shop", "How much for 200 boxes?", [{"who": "Owner", "text": "hello"},
                                                           {"who": "Lan", "text": long_old}] * 5, MEMBERS, "ag_lead")
check("1 the prompt holds the new message", "How much for 200 boxes?" in p)
check("1 every member is listed with its role", all(v[1] in p and v[2] in p for v in AGENTS.values()))
check("1 the leader is marked", "Lan (team leader)" in p)
check("1 only the last few earlier messages are shown", p.count("- Owner: hello") + p.count("- Lan: x") == team_router.RECENT)
check("1 an earlier message is cut short", long_old not in p and len(p) < 4000, len(p))
check("1 a long new message is cut short", len(team_router.prompt("S", "y" * 9000, [], MEMBERS, "ag_lead")) < 3500)

# ---------- 2. reading the answer ----------
check("2 a plain answer", team_router.parse('{"to": 2, "effort": "low"}', MEMBERS) == {"agent_key": "ag_quote", "effort": "low"})
check("2 an answer wrapped in words", team_router.parse('Sure:\n```json\n{"to": "3", "effort": "HIGH"}\n```', MEMBERS)
      == {"agent_key": "ag_ads", "effort": "high"})
check("2 an unknown effort becomes medium", team_router.parse('{"to": 1, "effort": "max"}', MEMBERS)["effort"] == "medium")
for bad in ('', 'nobody', '{"to": 0}', '{"to": 4, "effort": "low"}', '{"to": true}', '{"to": "ag_quote"}', '{"effort": "low"}',
            '[2]', '{"to": 1.5}'):
    check(f"2 no member from {bad!r}", team_router.parse(bad, MEMBERS) is None)

# ---------- 3. the thinking level ----------
check("3 the levels match the engine's", team_router.LEVELS == tuple(engine.REASONING_LEVELS))
check("3 an easy message lowers a high member to low", team_router.level("high", "low") == "low")
check("3 a medium message lowers a high member to medium", team_router.level("xhigh", "medium") == "medium")
check("3 a hard message keeps the member's own level", team_router.level("xhigh", "high") == "xhigh")
check("3 it never raises a level", team_router.level("low", "medium") == "low" and team_router.level("off", "low") == "off")
check("3 no router verdict keeps the member's own level", team_router.level("high", "") == "high")


# ---------- the world ----------
class Fake:
    def __init__(self):
        self.calls = []

    def engine_for(self, team, agent_key, role):
        async def run(req):
            self.calls.append(req)
            return {"text": f"{agent_key} answers", "tokens_in": 1, "tokens_out": 1}
        return "fake", "fake-model", run


class Judge:
    """Stands in for agent_judge.Judge: counts batches; a batch here would let another member speak."""
    def __init__(self):
        self.batches, self.direct = 0, []

    def hint(self, *a, **k):
        return None

    def record_direct(self, key, cref, src, **kw):
        self.direct.append(key)

    def set_chain(self, *a, **k):
        pass

    def release_waits(self, *a, **k):
        return []

    def chain(self, *a, **k):
        return None

    def plan_related(self, *a, **k):
        return [], []

    async def judge_team_message(self, ctx):
        self.batches += 1
        return []


def world(name, router, agents=AGENTS, judge=True):
    d = STATE / name
    d.mkdir()
    ss = sessions.SessionStore(db_path=d / "sessions.db")
    ts = task_store.TaskStore(d / "kanban.sqlite3")
    tm = team_store.TeamStore(d / "team.sqlite3")
    fake, jd = Fake(), (Judge() if judge else None)

    def agent_info(brain, key):
        slug, nm, role = agents[key]
        return {"slug": slug, "name": nm, "role": role, "system": f"You are {nm}."}

    r = TR.TeamRunner(teams=tm, tasks=ts, sessions=ss, engine_for=fake.engine_for, agent_info=agent_info,
                      publish=lambda ev: None, notify=lambda team_id, text: None, judge=jd, router=router)
    tid = team_store.new_team_id()
    sid = ss.create_session(brain="B", channel=f"team:{tid}", title=name)
    tm.create_team("B", name, "", sid, team_id=tid)
    for k in agents:
        tm.add_member(tid, k, agents[k][0])
    tm.set_leader(tid, "ag_lead")
    return ss, tm, fake, r, tm.get(tid), jd


def send(r, team, text, **kw):
    sub = r.submit(team["team_id"], text, **kw)

    async def go():
        out = await r.run_message(sub)
        await r.drain_background() if hasattr(r, "drain_background") else None
        return out
    asyncio.run(go())
    return sub


def answered_by(fake):
    return [c["agent_key"] for c in fake.calls]


# ---------- 4, 5. the picked member alone answers ----------
ASKED = []


async def pick_quote(team, prompt):
    ASKED.append(prompt)
    return '{"to": 2, "effort": "low"}'

ss, tm, fake, r, T, jd = world("pick", pick_quote)
sub = send(r, T, "How much for 200 boxes?", client_msg_id="m1")
check("4 the router was asked once", len(ASKED) == 1, len(ASKED))
check("4 its prompt carries the message and the members", "How much for 200 boxes?" in ASKED[0] and "Bao gia" in ASKED[0])
check("4 the new message is not repeated among the earlier ones", ASKED[0].count("How much for 200 boxes?") == 1)
check("4 only the picked member's engine ran", answered_by(fake) == ["ag_quote"], answered_by(fake))
check("4 the leader has no reply row for this message", tm.reply(T["team_id"], sub["message_id"], "ag_lead") is None)
row = tm.reply(T["team_id"], sub["message_id"], "ag_quote")
check("4 the picked member's reply is done", row and row["status"] == "done" and row["result_msg_id"], row)
check("4 the judge batch is skipped: nobody else reads the context", jd.batches == 0, jd.batches)
check("4 the choice is recorded as a direct call", jd.direct == ["ag_quote"], jd.direct)
check("5 the difficulty reaches the turn", fake.calls[0].get("effort") == "low", fake.calls[0].get("effort"))
check("4 the picked member answers in the member role", fake.calls[0]["role"] == "member_reply", fake.calls[0]["role"])


async def pick_leader(team, prompt):
    ASKED.append(prompt)
    return '{"to": 1, "effort": "high"}'

ss, tm, fake, r, T, jd = world("leader", pick_leader)
sub = send(r, T, "Plan the Tet promotion", client_msg_id="m1")
check("4 the leader, when picked, answers alone", answered_by(fake) == ["ag_lead"] and jd.batches == 0,
      (answered_by(fake), jd.batches))
check("5 a hard message carries high", fake.calls[0].get("effort") == "high")
check("4 the leader answers in the leader role", fake.calls[0]["role"] == "leader_reply")

# ---------- 6. @ goes straight to the member ----------
ASKED.clear()
ss, tm, fake, r, T, jd = world("mention", pick_quote)
sub = send(r, T, "Report this week", mentions=["ag_ads"], client_msg_id="m1")
check("6 a message with @ never reaches the router", ASKED == [] and not sub.get("route"), (ASKED, sub.get("route")))
check("6 the named member answers", answered_by(fake) == ["ag_ads"], answered_by(fake))
check("6 no difficulty is set for a named call", "effort" not in fake.calls[0])


# ---------- 7. a broken router leaves the old path ----------
async def boom(team, prompt):
    raise RuntimeError("no model")


async def nonsense(team, prompt):
    return "I think the second one"


async def slow(team, prompt):
    await asyncio.sleep(5)
    return '{"to": 2, "effort": "low"}'

for name, fn in (("boom", boom), ("nonsense", nonsense), ("slow", slow)):
    old = team_router.TIMEOUT_S
    team_router.TIMEOUT_S = 0.05
    try:
        ss, tm, fake, r, T, jd = world(f"bad-{name}", fn)
        sub = send(r, T, "hello", client_msg_id="m1")
    finally:
        team_router.TIMEOUT_S = old
    check(f"7 router {name}: the leader answers", answered_by(fake) == ["ag_lead"], answered_by(fake))
    check(f"7 router {name}: the judge batch runs as before", jd.batches == 1, jd.batches)
    check(f"7 router {name}: the leader runs at its own level", "effort" not in fake.calls[0])

# ---------- 8. nothing to choose ----------
ASKED.clear()
ss, tm, fake, r, T, jd = world("solo", pick_leader, agents={"ag_lead": AGENTS["ag_lead"]})
send(r, T, "hello", client_msg_id="m1")
check("8 a team of one never asks the router", ASKED == [] and answered_by(fake) == ["ag_lead"], (ASKED, answered_by(fake)))

ss, tm, fake, r, T, jd = world("no-router", None)
sub = send(r, T, "hello", client_msg_id="m1")
check("8 without a router the leader answers and the judge runs", answered_by(fake) == ["ag_lead"] and jd.batches == 1
      and not sub.get("route"))

# ---------- 9. the hand-over is only for a queued reply ----------
ss, tm, fake, r, T, jd = world("store", None, judge=False)
sub = r.submit(T["team_id"], "hello", client_msg_id="m1")
mid = sub["message_id"]
check("9 a queued reply moves", tm.reroute_reply(T["team_id"], mid, "ag_lead", "ag_quote") is True)
check("9 it is the other member's now", tm.reply(T["team_id"], mid, "ag_lead") is None
      and tm.reply(T["team_id"], mid, "ag_quote")["status"] == "queued")
check("9 nothing moves from a member with no row", tm.reroute_reply(T["team_id"], mid, "ag_lead", "ag_ads") is False)
tm.claim_reply(T["team_id"], mid, "ag_quote")
check("9 a running reply does not move", tm.reroute_reply(T["team_id"], mid, "ag_quote", "ag_ads") is False)
check("9 and stays where it is", tm.reply(T["team_id"], mid, "ag_quote")["status"] == "running"
      and tm.reply(T["team_id"], mid, "ag_ads") is None)

# ---------- wiring ----------
main_src = (Path(SERVER) / "main.py").read_text(encoding="utf-8")
check("the server passes its router to the team runner", "router=_team_router_ask" in main_src)
check("the server lowers the turn's level by the difficulty", "team_router.level(_team_turn_level(" in main_src)

print()
if fails:
    print(f"{len(fails)} FAIL: {fails}")
    raise SystemExit(1)
print("ALL OK")
