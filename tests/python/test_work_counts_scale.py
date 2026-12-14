"""The stats, the assistants' job counts and a team's history read what they show, not everything stored (2026-12-14).

Second round of the load test behind test_board_scale.py (200,000 jobs, 300 teams, 1.5 million team messages). What
was still slow, and what this file holds each new read to:

1. the stats counted the finished Kanban jobs of twelve weeks by reading every one of their events with its metadata;
   the weeks before the compared range are now counted by the store. `compute` must return exactly what it returned;
2. the badge on every assistant's card built the whole board to keep the few jobs in hand: `live_tasks` must be that
   list, filtered the same way, in the same order;
3. a team's newest finished jobs read and sorted every job the team ever finished: `team_history` must return the
   same jobs along the new index, at the same cost on a team four times as old;
4. counting the jobs of every assistant read each team in turn, idle or not: `team_live_rows` must give, for the
   busy teams, what the per-team reads gave, and the counts must be the ones of the per-team path;
5. squeezing the whitespace of every result with a pattern: `_excerpt` must cut exactly as before;
6. the messages of one team job were found by reading the whole chat: same messages, by a seek.

    python tests/run.py work_counts_scale
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import random
import re
import sqlite3
import sys
import tempfile
import time
from datetime import date, timedelta, timezone
from pathlib import Path

_STATE = tempfile.mkdtemp(prefix="javis-work-counts-")
os.environ["JAVIS_STATE_DIR"] = _STATE
os.environ["JAVIS_SESSIONS_DB"] = str(Path(_STATE) / "sessions.db")
os.environ["BRAINS_DIR"] = str(Path(_STATE) / "brains")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import agent_jobs  # noqa: E402
import sessions as sessions_mod  # noqa: E402
import task_stats  # noqa: E402
import task_store as TS  # noqa: E402
import team_store  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  " + str(extra)[:600]) if extra and not cond else ""))
    if not cond:
        fails.append(name)


rnd = random.Random(2026121402)
A = str(Path(_STATE) / "brains" / "a")
B = str(Path(_STATE) / "brains" / "b")
for root in (A, B):
    (Path(root) / "Javis").mkdir(parents=True)
store = TS.TaskStore(Path(_STATE) / "kanban.sqlite3")
db = store._db
NOW = time.time()
MARK = "[[NEEDS_INPUT]]"
STATUSES = sorted(TS.VALID_STATUS)


def steps(fn):
    """How many virtual-machine steps SQLite ran inside `fn` (thousands)."""
    n = [0]
    db.set_progress_handler(lambda: n.__setitem__(0, n[0] + 1) or 0, 1000)
    try:
        fn()
    finally:
        db.set_progress_handler(None, 0)
    return n[0]


def fill(root, n, start):
    """A board with a history spread over the last hundred days: every status, finished, stopped and retried jobs."""
    for i in range(n):
        tid = f"t_{start + i:07d}"
        status = rnd.choice(STATUSES)
        created = NOW - rnd.uniform(0, 100 * 86400)
        updated = min(NOW - 1, created + rnd.uniform(1, 5 * 86400))
        result = rnd.choice(["", "done " * 4, "see the file", f"which week? {MARK}", MARK + " which shop?"])
        db.execute(
            """INSERT INTO tasks (id, brain_root, title, normalized_title, intent, priority, status, created_by, result,
                                  idempotency_key, block_kind, metadata_json, created_at, updated_at)
               VALUES (?, ?, ?, ?, 'do it', ?, ?, 'user', ?, ?, ?, ?, ?, ?)""",
            (tid, root, f"Job {i}", f"job {i}", rnd.choice([1, 2, 2, 3]), status, result,
             rnd.choice(["", f"agent:writer:{tid}", f"agent:planner:{tid}"]), rnd.choice(["", "needs_input", "error"]),
             json.dumps({"n": i}), created, updated))
        db.execute("INSERT INTO task_events(task_id, event_type, message, created_at) VALUES (?, 'created', 'made', ?)",
                   (tid, created))
        for k in range(rnd.choice([0, 1, 1, 2])):
            kind = rnd.choice(["completed", "completed", "completed", "blocked", "retry_scheduled", "progress"])
            meta = {"run_seconds": rnd.choice([0, 12, 340])}
            if kind == "blocked" and rnd.random() < .5:
                meta["qa"] = [{"asked_at": updated - k * 3600}]
            if rnd.random() < .3:
                meta["agent"] = {"slug": "writer", "name": "The writer"}
            db.execute("INSERT INTO task_events(task_id, event_type, message, metadata_json, created_at) "
                       "VALUES (?, ?, ?, ?, ?)", (tid, kind, kind, json.dumps(meta), updated - k * 3600))
        if i % 7 == 0 and i:
            db.execute("INSERT OR IGNORE INTO task_dependencies VALUES (?, ?)", (tid, f"t_{start + i - 1:07d}"))
    db.commit()


for root in (A, B):
    store.ensure_board(root)
fill(A, 2400, 0)
fill(B, 300, 50_000)

# ───────────── 1. the stats ─────────────
print("\n1. the stats are the ones built from every event")


class _MyTasks:
    @staticmethod
    def load(brain):
        return {"tasks": [], "projects": [], "prefs": {"minutes": {"kanban": 17}}, "log": {}}


# Other things Javis did, in old weeks as well: they still come through the event list.
(Path(A) / "Javis" / "reminders.json").write_text(json.dumps({"reminders": [
    {"id": f"r{i}", "title": "A reminder", "fired_at": NOW - i * 5 * 86400 - 3600} for i in range(18)]}), encoding="utf-8")


def stats_for(tz):
    return task_stats.TaskStats(task_stats.TaskStatsDeps(
        brain_root=lambda b: {"a": A, "b": B}[b], my_tasks=lambda: _MyTasks, task_store=lambda: store, tz=lambda: tz))


def compute_old(st, brain, d_from, d_to, now):
    """`compute` as it was: every Kanban event of the whole span through `kanban_events`, nothing counted apart."""
    real_events, real_count = st.ai_events, task_stats.kanban_done_count
    st.ai_events = lambda brain, since, until, kanban=True, kanban_from=None: real_events(brain, since, until, kanban)
    task_stats.kanban_done_count = lambda *a, **k: 0
    try:
        return st.compute(brain, d_from, d_to, now)
    finally:
        del st.ai_events
        task_stats.kanban_done_count = real_count


today = date.fromtimestamp(NOW)
for tz in (timezone(timedelta(hours=7)), timezone(timedelta(hours=5, minutes=30)), timezone(timedelta(hours=-8))):
    st = stats_for(tz)
    for back, days in ((0, 7), (0, 1), (0, 30), (0, 90), (20, 7), (45, 14), (3, 60), (0, 365)):
        d_to = (today - timedelta(days=back)).isoformat()
        d_from = (today - timedelta(days=back + days - 1)).isoformat()
        got, want = st.compute("a", d_from, d_to, NOW), compute_old(st, "a", d_from, d_to, NOW)
        if got != want:
            check(f"stats of {days} days ending {back} days ago ({tz}) are the old stats", False,
                  [k for k in want if got.get(k) != want[k]])
            break
    else:
        check(f"the stats of eight ranges equal the stats built from every event ({tz})", True)
st = stats_for(timezone(timedelta(hours=7)))
week = st.compute("a", (today - timedelta(days=6)).isoformat(), today.isoformat(), NOW)
check("the weekly bars count jobs in the weeks before the compared range",
      sum(w["ai"] for w in week["weeks"][:5]) > 50 and week["ai"]["done"] > 5, week["weeks"])
early_week = week["weeks"][2]
early_jobs = task_stats.kanban_done_count(store, A, *[time.mktime(date.fromisoformat(early_week[k]).timetuple())
                                                      for k in ("from", "to")])
check("each job counted by the store is worth the brain's own minutes per job (17 here)",
      early_jobs > 3 and early_week["saved"] >= 17 * early_jobs and early_week["ai"] >= early_jobs, (early_week, early_jobs))
seen_sql = []
db.set_trace_callback(lambda sql: seen_sql.append(sql) if "task_events" in sql else None)
try:
    st.compute("a", (today - timedelta(days=6)).isoformat(), today.isoformat(), NOW)
finally:
    db.set_trace_callback(None)
detail = [q for q in seen_sql if "metadata_json" in q]
check("only one read brings events with their metadata, the others count", len(detail) == 1 and len(seen_sql) > 1
      and all("COUNT(*)" in q for q in seen_sql if q not in detail), seen_sql[:3])
check("a store that cannot be read counts as no job, as before",
      task_stats.kanban_done_count(None, A, 0, NOW) == 0 and task_stats.kanban_done_count(store, A, NOW, NOW - 5) == 0)
check("the count equals the `ok` events of the same span",
      task_stats.kanban_done_count(store, A, NOW - 40 * 86400, NOW - 9 * 86400)
      == sum(1 for e in task_stats.kanban_events(store, A, NOW - 40 * 86400, NOW - 9 * 86400) if e["status"] == "ok") > 20)

# ───────────── 2. the jobs in hand of a board ─────────────
print("\n2. the jobs in hand are the board's list, filtered the same way")


def old_live(root, since, limit=5000):
    rows = store.list_tasks(root, include_archived=False, limit=limit)
    return [t for t in rows if t.get("status") not in ("done", "cancelled", "archived")
            or MARK in str(t.get("result") or "")
            or (t.get("status") == "done" and float(t.get("updated_at") or 0) >= since)]


for root, name in ((A, "A"), (B, "B"), (str(Path(_STATE) / "none"), "an empty brain")):
    for since in (NOW - 86400, NOW - 30 * 86400, 0, NOW + 60):
        got, want = store.live_tasks(root, since, MARK, 5000), old_live(root, since)
        if got != want:
            check(f"{name}: live_tasks since {since - NOW:.0f}s is the filtered list", False,
                  (len(got), len(want), [t["id"] for t in got][:4], [t["id"] for t in want][:4]))
            break
    else:
        check(f"{name}: live_tasks equals the filtered list for four cut-off times, dependencies included", True)
kept = store.live_tasks(A, NOW - 86400, MARK, 5000)
check("it keeps open jobs, jobs done in the last day and finished jobs that left a question",
      {t["status"] for t in kept} >= {"triage", "todo", "ready", "running", "review", "blocked", "done", "cancelled"}
      and any(t["status"] == "cancelled" and MARK in t["result"] for t in kept)
      and not any(t["status"] == "archived" for t in kept) and any(t["deps"] for t in kept))
check("a board with more jobs than the limit is cut where the list was cut",
      store.live_tasks(A, NOW - 86400, MARK, 150) == old_live(A, NOW - 86400, 150) and len(old_live(A, NOW - 86400, 150)) > 20)

# ───────────── 3. a team's finished jobs ─────────────
print("\n3. a team's newest finished jobs")
teams = team_store.TeamStore(Path(_STATE) / "team.sqlite3")
members = [("ag_1", "one"), ("ag_2", "two"), ("ag_3", "three")]
AGENTS = {"one": "ag_1", "two": "ag_2", "three": "ag_3", "nobody": ""}


def make_team(n, people=members):
    return teams.create_team(A, f"Team {n}", "", f"sess{n}", members=people, leader_key="ag_1")["team_id"]


def add_finished(team_id, n, start, newest_age=0.0):
    """`n` finished jobs of a team written straight into the store, the newest `newest_age` seconds old."""
    db.executemany(
        """INSERT INTO tasks (id, brain_root, title, normalized_title, intent, status, result, lane, team_id, team_seq,
                              assignee_key, coordinator_key, created_at, updated_at)
           VALUES (?, ?, ?, ?, 'do it', ?, ?, 'team', ?, ?, ?, 'ag_1', ?, ?)""",
        [(f"tt_{team_id}_{start + i}", A, f"Old {i}", f"old {i}", "cancelled" if i % 5 == 0 else "done",
          "word  \n\t word " * (i % 9), team_id, start + i, members[i % 3][0], NOW - 9e6,
          NOW - newest_age - (start + i) * 61.0 - rnd.random()) for i in range(n)])
    db.commit()


def old_history(team_id, limit):
    return [r[0] for r in db.execute(
        """SELECT id FROM tasks NOT INDEXED WHERE lane='team' AND team_id=? AND status IN ('done','cancelled')
           ORDER BY updated_at DESC LIMIT ?""", (team_id, max(1, min(500, int(limit))))).fetchall()]


old_team = make_team(0)
add_finished(old_team, 700, 0)
for limit in (1, 4, 31, 500, 9999):
    got = store.team_history(old_team, limit)
    check(f"team_history({limit}) is the old newest-first list", [t["id"] for t in got] == old_history(old_team, limit)
          and all("metadata" in t for t in got), len(got))
check("a team with no finished job has no history", store.team_history("tm_none", 5) == [])
last = store.team_last_done(old_team)
check("team_last_done is the newest job that is done, not a cancelled one",
      last and last["id"] == db.execute(
          "SELECT id FROM tasks NOT INDEXED WHERE lane='team' AND team_id=? AND status='done' ORDER BY updated_at DESC LIMIT 1",
          (old_team,)).fetchone()[0])
small = steps(lambda: store.team_history(old_team, 31))
add_finished(old_team, 2800, 700)
big = steps(lambda: store.team_history(old_team, 31))
check(f"no more work on a team with five times the finished jobs ({small}k -> {big}k steps)", big <= small + 2)
check("and still the old list", [t["id"] for t in store.team_history(old_team, 31)] == old_history(old_team, 31))

# ───────────── 4. the jobs of every assistant ─────────────
print("\n4. the jobs of every assistant, with most teams idle")
busy_teams = []
for n in range(1, 7):
    team_id = make_team(n, members[: 2 + n % 2])
    busy_teams.append(team_id)
    for j in range(7):
        tid, _ = store.enqueue_team(A, team_id, f"Team {n} job {j}", "do it", source_ref=f"m{n}{j}",
                                    assignee_key=members[j % 3][0], coordinator_key="ag_1")
        for seq, kind in enumerate(("plan", "work", "help")[: 1 + j % 3]):
            teams.add_step(tid, team_id, kind, members[(j + seq) % 3][0], 1, "b", [])
        if j < 4:
            claimed = store.claim_team_next(team_id, "w", max_running=None)
            if claimed and j < 3:
                store.team_finish(claimed["id"], "the  result\n of it " * 40)
    blocked = store.team_queue(team_id)["waiting"][:1]
    if blocked and n % 2:
        db.execute("UPDATE tasks SET status='team_blocked', block_kind='needs_input', block_reason='which one?' WHERE id=?",
                   (blocked[0]["id"],))
        db.commit()
# Finished jobs of different ages: some teams finished nothing lately, one finished only before the cut-off.
db.execute("UPDATE tasks SET updated_at=? WHERE lane='team' AND team_id=? AND status='done'", (NOW - 3 * 86400, busy_teams[1]))
db.execute("UPDATE tasks SET status='cancelled' WHERE id=(SELECT id FROM tasks WHERE lane='team' AND team_id=? AND status='done' LIMIT 1)",
           (busy_teams[2],))
db.commit()
quiet = make_team(50)
add_finished(quiet, 12, 0, newest_age=5 * 86400)                # finished long ago, nothing open
fresh_only = make_team(51)
add_finished(fresh_only, 9, 0, newest_age=600)                  # nothing open, a few finished in the last day
idle = [make_team(100 + n, members[:2]) for n in range(40)]     # never had a job
every = [old_team] + busy_teams + [quiet, fresh_only] + idle


def old_live_rows(team_ids, since, per_team):
    """What the per-team reads gave for a count: the queue, and the newest `per_team` finished jobs cut to `since`."""
    out = {}
    for team_id in team_ids:
        q = store.team_queue(team_id)
        hist = [t for t in store.team_history(team_id, per_team) if float(t["updated_at"]) >= since]
        if q["running"] or q["waiting"] or q["blocked"] or hist:
            out[team_id] = {"queue": q, "history": hist}
    return out


for since, label in ((NOW - 86400, "the last day"), (NOW - 4 * 86400, "four days"), (0, "ever"), (NOW + 60, "the future")):
    for per_team in (3, 1, 50):
        got, want = store.team_live_rows(every + ["tm_none", every[1]], since, per_team), old_live_rows(every, since, per_team)
        if got != want:
            check(f"team_live_rows since {label}, {per_team} per team, equals the per-team reads", False,
                  (sorted(got) == sorted(want), [k for k in want if got.get(k) != want[k]][:3]))
            break
    else:
        check(f"team_live_rows since {label} equals the queue and history of each team read alone", True)
day = store.team_live_rows(every, NOW - 86400, 3)
check("idle teams and teams that finished long ago are left out; a team with only fresh results is kept",
      not (set(idle) | {quiet}) & set(day) and {fresh_only, old_team} | set(busy_teams) == set(day)
      and len(day[fresh_only]["history"]) == 3 and not day[fresh_only]["queue"]["running"])
check("a queue comes with its version", all(g["queue"]["version"] == store.team_queue(t)["version"] for t, g in day.items())
      and any(g["queue"]["version"] for g in day.values()))


class Counting:
    def __init__(self, inner):
        self.inner, self.calls = inner, {}

    def __getattr__(self, name):
        fn = getattr(self.inner, name)

        def call(*a, **k):
            self.calls[name] = self.calls.get(name, 0) + 1
            return fn(*a, **k)
        return call


class PerTeam:
    """A store without the bulk reads this round added: the path the counts took before."""

    def __init__(self, inner, hide):
        self.inner, self.hide = inner, hide

    def __getattr__(self, name):
        if name in self.hide:
            raise AttributeError(name)
        return getattr(self.inner, name)


def counts(tasks, team_side):
    return agent_jobs.active_counts(AGENTS, A, teams=team_side, tasks=tasks, now=NOW)


want_counts = counts(PerTeam(store, {"team_live_rows", "live_tasks"}), teams)
ct, cs = Counting(teams), Counting(store)
got_counts = counts(cs, ct)
check("the counts of every assistant equal the counts read one team at a time", got_counts == want_counts
      and len(want_counts) == 3 and all(c["running"] or c["waiting"] for c in want_counts.values())
      and any(c["needs_you"] for c in want_counts.values()) and any(c["done"] for c in want_counts.values()),
      (got_counts, want_counts))
check("no team was read alone: one read for the queues, one for the steps",
      cs.calls.get("team_live_rows") == 1 and ct.calls.get("steps_of") == 1 and "team_queue" not in cs.calls
      and "team_history" not in cs.calls and "steps" not in ct.calls and "list_tasks" not in cs.calls, (cs.calls, ct.calls))
check("the teams of every assistant were listed in one read",
      ct.calls.get("teams_of_agents") == 1 and "teams_of_agent" not in ct.calls, ct.calls)
check("teams_of_agents is teams_of_agent for each member",
      teams.teams_of_agents(["ag_1", "ag_3", "ag_none", "", "ag_1"])
      == {k: teams.teams_of_agent(k) for k in ("ag_1", "ag_3", "ag_none")} and len(teams.teams_of_agent("ag_3")) > 3)
for slug, key in AGENTS.items():
    if not key:
        continue
    page = agent_jobs.collect(key, slug, A, teams=teams, tasks=store, history=False, limit=1, resolve=False,
                              done_since=NOW - agent_jobs.DONE_FRESH, kanban_rows=store.live_tasks(
                                  A, NOW - agent_jobs.DONE_FRESH, MARK, agent_jobs.KANBAN_LIMIT), now=NOW)["counts"]
    check(f"{slug}: the card shows the counts of the assistant's own page",
          {k: got_counts[slug][k] for k in ("running", "needs_you", "waiting")}
          == {k: page[k] for k in ("running", "needs_you", "waiting")})
without_steps = counts(store, PerTeam(teams, {"steps_of", "teams_of_agents"}))
check("a team store with only the per-job and per-member reads gives the same counts", without_steps == want_counts)


class Broken(PerTeam):
    def team_live_rows(self, *a, **k):
        raise sqlite3.OperationalError("database is locked")


check("when the bulk read fails the teams are read one at a time, same counts",
      counts(Broken(store, set()), teams) == want_counts)
full = {slug: agent_jobs.collect(key, slug, A, teams=teams, tasks=store, limit=100, resolve=False, now=NOW)
        for slug, key in AGENTS.items() if key}
ahead = agent_jobs.team_live(AGENTS, A, teams, store, NOW - agent_jobs.DONE_FRESH)
same = {slug: agent_jobs.collect(key, slug, A, teams=teams, tasks=store, limit=100, resolve=False, now=NOW,
                                 team_live=ahead) for slug, key in AGENTS.items() if key}
check("a page with its history never uses the rows read ahead for a count", full == same
      and sum(p["counts"]["done"] for p in full.values()) > 20)
c2 = Counting(teams)
agent_jobs.collect("ag_1", "one", A, teams=c2, tasks=store, limit=100, resolve=False, now=NOW)
check("a page reads the steps of all its teams in one read", c2.calls.get("steps_of") == 1 and "steps" not in c2.calls,
      c2.calls)
check("active_team_ids is is_active_member for every team at once",
      teams.active_team_ids("ag_3") == {t for t in every if teams.is_active_member(t, "ag_3")}
      and 0 < len(teams.active_team_ids("ag_3")) < len(every) and teams.active_team_ids("ag_none") == set())

# ───────────── 5. the cut of a long text ─────────────
print("\n5. the excerpt of a text")


def old_excerpt(text, n=agent_jobs.RESULT_CHARS):
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


space = [chr(i) for i in range(sys.maxunicode + 1) if chr(i).isspace() or re.fullmatch(r"\s", chr(i))]
check("split and the pattern agree on which characters are whitespace",
      all(c.isspace() and re.fullmatch(r"\s", c) and not ("a" + c + "b").split()[0].endswith(c) for c in space)
      and len(space) > 20)
texts = ["", None, 0, 12.5, "   ", "a", " a  b\n\nc\t", "x" * 279, "x" * 280, "x" * 281, "x " * 300, "   ".join("abc"),
         "một kết quả\r\n\r\n- dòng 1 - dòng 2\x1c\x1dhết", ("word " * 55 + " " * 400 + "tail")]
for _ in range(4000):
    texts.append("".join(rnd.choice(space + list("abcdefghij kết quả 😀…")) for _ in range(rnd.randint(0, 420))))
bad = [t for t in texts for n in (280, 200, 1, 2) if agent_jobs._excerpt(t, n) != old_excerpt(t, n)]
check(f"_excerpt cuts {len(texts)} texts exactly as the pattern did, at four lengths", not bad, repr(bad[:1]))
check("with its default length too", all(agent_jobs._excerpt(t) == old_excerpt(t) for t in texts[:200]))

# ───────────── 6. the messages of one team job ─────────────
print("\n6. the messages of one team job")
ss = sessions_mod.SessionStore(os.environ["JAVIS_SESSIONS_DB"])
sid = ss.create_session(brain="brain", channel="team:tm_s", title="Team chat")
other = ss.create_session(brain="brain", channel="team:tm_o", title="Other team")
for i in range(1200):
    task = None if i % 3 == 0 else f"job{i % 7}"
    ss.append_team_message(sid, "assistant", f"message {i}", author_kind="agent", author_ref="ag_1", task_id=task)
    if i % 5 == 0:
        ss.append_team_message(other, "assistant", f"other {i}", author_kind="agent", author_ref="ag_2", task_id="job1")
raw = sqlite3.connect(os.environ["JAVIS_SESSIONS_DB"])
for task, limit in (("job1", 200), ("job1", 7), ("job6", 500), ("job0", 99999), ("none", 50)):
    want = [r[0] for r in reversed(raw.execute(
        "SELECT id FROM messages NOT INDEXED WHERE session_id=? AND task_id=? ORDER BY id DESC LIMIT ?",
        (sid, task, max(1, min(limit, 500)))).fetchall())]
    got = ss.team_messages_of_task(sid, task, limit)
    check(f"the messages of {task} (limit {limit}) are the same, oldest first",
          [m["id"] for m in got] == want and (task == "none" or len(want) > 5))
plan = " ".join(r[3] for r in raw.execute(
    "EXPLAIN QUERY PLAN SELECT id FROM messages WHERE session_id = ? AND task_id = ? ORDER BY id DESC LIMIT ?",
    (sid, "job1", 200)).fetchall())
check("they are found along the index of messages tied to a job, with no sort",
      "idx_messages_team_task" in plan and "TEMP B-TREE" not in plan, plan)
indexed = raw.execute("SELECT COUNT(*) FROM messages INDEXED BY idx_messages_team_task WHERE task_id IS NOT NULL").fetchone()[0]
check("the index holds only messages tied to a job",
      indexed == raw.execute("SELECT COUNT(*) FROM messages NOT INDEXED WHERE task_id IS NOT NULL").fetchone()[0]
      < raw.execute("SELECT COUNT(*) FROM messages").fetchone()[0])
raw.close()

print()
if fails:
    print(f"{len(fails)} FAILED:")
    for f in fails:
        print("  - " + f)
    sys.exit(1)
print("ALL OK")
