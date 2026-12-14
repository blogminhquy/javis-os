"""The Work board, the team job counts and the team search stay quick however much history there is (2026-12-14).

A load test with 200,000 jobs, 300 teams and 1.5 million team messages found reads that walked everything ever stored:

  - the board's fingerprint (asked every three seconds by an open Work page), its totals and its health each counted
    every job of the brain; the list of the brain's jobs sorted all of them to keep a few thousand, then asked for each
    job's dependencies in a query of its own;
  - the all-time "time saved" figure read, joined and parsed every event ever recorded;
  - counting the jobs of every assistant read each team once per member and opened the team store once per job;
  - a search in a team chat walked the chat by id, which no index serves, so each batch read and sorted the whole chat,
    and folded every message once per word of the query.

The store now keeps the totals in two small tables behind triggers and reads the rest along indexes. This file checks
that each new read answers exactly what the old one answered, that the kept totals follow every kind of write, and
that the work no longer grows with the finished jobs:

1. every board read equals the query it replaced, on two brains with a team lane next to them;
2. the kept totals equal a fresh count after each write path, a write that bypasses this module included, and are
   rebuilt when they were left behind;
3. the fingerprint, the totals and the newest-first reads cost the same on a board four times as old;
4. the mirror file is the same document, one job per line;
5. a team is read once for all of its members, and the result per assistant is unchanged;
6. the team search returns what the walk by id returned, and folds text exactly as before.

    python tests/run.py board_scale
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import random
import sqlite3
import sys
import tempfile
import time
import unicodedata
from pathlib import Path

_STATE = tempfile.mkdtemp(prefix="javis-board-scale-")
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


rnd = random.Random(20261214)
A, B = str(Path(_STATE) / "brains" / "a"), str(Path(_STATE) / "brains" / "b")
store = TS.TaskStore(Path(_STATE) / "kanban.sqlite3")
db = store._db
NOW = time.time()
STATUSES = sorted(TS.VALID_STATUS)
SOURCES = ["user", "chat", "voice", "loop:daily", "bot:shop", "reminder"]


def fill(root, n, start, team=""):
    """`n` jobs written straight into the store, like a board with history: every status, three priorities, distinct
    times, some with dependencies, a completed event for most finished ones."""
    ids = []
    for i in range(n):
        tid = f"t_{start + i:07d}"
        status = rnd.choice(STATUSES) if not team else rnd.choice(["team_queued", "team_running", "done", "cancelled"])
        created = NOW - 90 * 86400 + (start + i) * 7.0 + rnd.random()
        updated = created + rnd.uniform(1, 80 * 86400 if status == "archived" else 3600)
        title = f"{rnd.choice(['Daily revenue report', 'Reply to customers', 'Check the ads', 'Weekly plan'])} {i % 9}/{i % 12 + 1}"
        db.execute(
            """INSERT INTO tasks (id, brain_root, title, normalized_title, intent, priority, status, created_by, result,
                                  metadata_json, created_at, updated_at, lane, team_id, team_seq)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (tid, root, title, TS.norm_title(title), "do " + title, rnd.choice([1, 2, 2, 3]), status,
             rnd.choice(SOURCES), "result " * rnd.randint(0, 5), json.dumps({"n": i}), created, updated,
             "team" if team else "", team, i + 1))
        db.execute("INSERT INTO task_events(task_id, event_type, message, created_at) VALUES (?, 'created', '', ?)",
                   (tid, created))
        if status in ("done", "archived", "review") and i % 5:
            for k in range(1 + (i % 7 == 0)):
                db.execute("INSERT INTO task_events(task_id, event_type, message, metadata_json, created_at) "
                           "VALUES (?, 'completed', 'done', ?, ?)", (tid, json.dumps({"run_seconds": 5 + k}), updated - k))
        if ids and i % 6 == 0:
            for dep in rnd.sample(ids, min(len(ids), rnd.randint(1, 3))):
                db.execute("INSERT OR IGNORE INTO task_dependencies VALUES (?, ?)", (tid, dep))
        ids.append(tid)
    db.commit()
    return ids


for r in (A, B):
    store.ensure_board(r)
ids_a = fill(A, 1500, 0)
ids_b = fill(B, 400, 10_000)
fill(A, 300, 20_000, team="tm_one")
fill(B, 120, 30_000, team="tm_two")

# ───────────── the queries the new reads replaced, word for word ─────────────


def old_rev(root):
    row = db.execute("SELECT COUNT(*) AS n, COALESCE(MAX(updated_at), 0) AS u FROM tasks WHERE brain_root=? AND lane<>'team'",
                     (root,)).fetchone()
    board = db.execute("SELECT orchestration, updated_at FROM boards WHERE brain_root=?", (root,)).fetchone()
    b = f"{board['orchestration']}:{board['updated_at']}" if board else ""
    return f"{int(row['n'])}:{float(row['u']):.6f}:{b}"


def old_counts(root):
    return {r["status"]: int(r["n"]) for r in db.execute(
        "SELECT status, COUNT(*) AS n FROM tasks WHERE brain_root=? AND lane<>'team' GROUP BY status", (root,)).fetchall()}


def old_deps(tid):
    return [str(d[0]) for d in db.execute(
        "SELECT depends_on_id FROM task_dependencies WHERE task_id=? ORDER BY depends_on_id", (tid,)).fetchall()]


def old_list(root, include_archived, limit):
    sql = "SELECT id FROM tasks WHERE brain_root=? AND lane<>'team'"
    if not include_archived:
        sql += " AND status <> 'archived'"
    sql += " ORDER BY priority, created_at LIMIT ?"
    return [r[0] for r in db.execute(sql, (root, max(1, min(5000, int(limit))))).fetchall()]


def old_history(root, hist):
    return [r[0] for r in db.execute(
        """SELECT id FROM tasks WHERE brain_root=? AND lane<>'team' AND status IN ('done', 'cancelled')
           ORDER BY updated_at DESC LIMIT ?""", (root, hist + 1)).fetchall()]


def old_health(root=None):
    where = " WHERE lane<>'team'" + (" AND brain_root=?" if root else "")
    args = (root,) if root else ()
    rows = db.execute(f"SELECT status, COUNT(*) AS n FROM tasks{where} GROUP BY status", args).fetchall()
    recent = db.execute(f"SELECT COUNT(*) AS n FROM tasks{where} AND status='done' AND updated_at>=?",
                        (*args, time.time() - 86400)).fetchone()
    counts = {s: 0 for s in TS.VALID_STATUS}
    counts.update({str(r["status"]): int(r["n"]) for r in rows})
    return {"counts": counts, "completed_24h": int(recent["n"])}


def old_open_texts():
    rows = db.execute("SELECT title, intent, metadata_json FROM tasks "
                      "WHERE status NOT IN ('done', 'cancelled', 'archived')").fetchall()
    return sorted(" ".join(str(x or "") for x in r) for r in rows)


def old_done_events(root):
    return int(db.execute(
        """SELECT COUNT(*) FROM task_events e JOIN tasks t ON t.id = e.task_id
           WHERE t.brain_root = ? AND COALESCE(t.lane, '') <> 'team' AND e.event_type = 'completed'""", (root,)).fetchone()[0])


def counts_right(where):
    """The kept totals equal a fresh count of the jobs and of their completed events, for every brain."""
    kept = {(r[0], r[1]): int(r[2]) for r in db.execute("SELECT brain_root, status, n FROM board_counts").fetchall()}
    real = {(r[0], r[1]): int(r[2]) for r in db.execute(
        "SELECT brain_root, status, COUNT(*) FROM tasks WHERE lane<>'team' GROUP BY brain_root, status").fetchall()}
    done = {r[0]: int(r[1]) for r in db.execute("SELECT brain_root, n FROM board_done_events").fetchall()}
    roots = {r[0] for r in db.execute("SELECT DISTINCT brain_root FROM tasks").fetchall()} | set(done)
    bad = [r for r in roots if done.get(r, 0) != old_done_events(r)]
    check(f"the kept totals equal a fresh count after {where}", kept == real and not bad,
          {"counts": {k: (kept.get(k), real.get(k)) for k in set(kept) | set(real) if kept.get(k) != real.get(k)},
           "events": {r: (done.get(r, 0), old_done_events(r)) for r in bad}})


# ───────────── 1. every read equals the query it replaced ─────────────
print("\n1. the board reads equal the queries they replaced")
counts_right("the fill")
for root, name in ((A, "A"), (B, "B"), (str(Path(_STATE) / "none"), "an empty brain")):
    check(f"{name}: the fingerprint is the old fingerprint", store.board_rev(root) == old_rev(root),
          (store.board_rev(root), old_rev(root)))
    check(f"{name}: health equals the old count", store.health(root) == old_health(root))
    for hist in (1, 20, 500):
        got = store.board_lists(root, history_limit=hist)
        want_hist = old_history(root, hist)
        check(f"{name}: the newest {hist} finished jobs, and whether more exist",
              [t["id"] for t in got["history"]] == want_hist[:hist] and got["history_more"] == (len(want_hist) > hist))
        check(f"{name}: the board totals (history {hist})", got["counts"] == old_counts(root))
        check(f"{name}: every listed job carries its dependencies (history {hist})",
              all(t["deps"] == old_deps(t["id"]) for t in got["open"] + got["history"]))
    for arch in (False, True):
        for limit in (1, 37, 500, 5000):
            got = store.list_tasks(root, include_archived=arch, limit=limit)
            check(f"{name}: list_tasks(archived={arch}, limit={limit}) is the old list, in the old order",
                  [t["id"] for t in got] == old_list(root, arch, limit), len(got))
            if limit == 500:
                check(f"{name}: each listed job has the dependencies a query per job returned (archived={arch})",
                      all(t["deps"] == old_deps(t["id"]) for t in got))
check("health of every brain together equals the old count", store.health() == old_health())
check("the open job texts are the ones the old read returned, team lane included",
      sorted(store.open_task_texts()) == old_open_texts() and len(old_open_texts()) > 100)
for root in (A, B):
    check("the count of completed events equals the join it stands in for",
          store.done_event_count(root) == old_done_events(root) > 0, (store.done_event_count(root), old_done_events(root)))
    ok_events = [e for e in task_stats.kanban_events(store, root, 0, time.time() + 60) if e["status"] == "ok"]
    check("and equals the number of 'ok' events the stats read builds", store.done_event_count(root) == len(ok_events))
check("a brain with no job has no completed event", store.done_event_count("nowhere") == 0)

# repeat_hints: the same rows as the plain query, read along the new index
HINT_FROM = NOW - 90 * 86400 + 2000   # inside the filled range, so the time bound cuts some jobs off
rows_new = db.execute(
    """SELECT id FROM tasks INDEXED BY idx_tasks_board_created WHERE brain_root=? AND lane<>'team' AND created_at>=?
       AND (created_by IN ('user','chat','voice') OR created_by LIKE 'bot:%') ORDER BY created_at DESC LIMIT 300""",
    (A, HINT_FROM)).fetchall()
rows_old = db.execute(
    """SELECT id FROM tasks NOT INDEXED WHERE brain_root=? AND lane<>'team' AND created_at>=?
       AND (created_by IN ('user','chat','voice') OR created_by LIKE 'bot:%') ORDER BY created_at DESC LIMIT 300""",
    (A, HINT_FROM)).fetchall()
check("the hint scan reads the same 300 newest jobs along its index", [r[0] for r in rows_new] == [r[0] for r in rows_old]
      and len(rows_old) == 300)
check("repeat_hints still answers", isinstance(store.repeat_hints(A), list))

# ───────────── 2. the totals follow every write ─────────────
print("\n2. the kept totals follow every kind of write")
C = str(Path(_STATE) / "brains" / "c")
t1 = store.enqueue(C, "First job", "do it")
t2 = store.enqueue(C, "Second job", "do it", deps=[t1], status="todo")
t3 = store.enqueue(C, "Third job", "do it")
counts_right("enqueue")
job = store.claim(t1, "w1")
counts_right("claim")
check("a job was claimed", bool(job))
store.complete(job["id"], "w1", "the result")
counts_right("complete")
check("one completed event is counted for the brain", store.done_event_count(C) == 1)
store.promote_dependencies(C)
counts_right("promote_dependencies")
job2 = store.claim(t3, "w1")
store.block(job2["id"], "w1", "needs_input", "which week?")
counts_right("block")
store.answer(job2["id"], "this week")
counts_right("answer")
t4 = store.enqueue(C, "Fourth job", "do it")
store.move(t4, "cancelled")
counts_right("move")
job3 = store.claim(t2, "w1")
check("the job whose parent finished was promoted and claimed", bool(job3))
store.cancel_running(t2)
counts_right("cancel_running")
team_job, _made = store.enqueue_team(C, "tm_c", "A team job", "do it", source_ref="m1")
counts_right("a team job (never counted on the board)")
check("the team job is not in the board totals", "team_queued" not in store.board_lists(C)["counts"])
db.execute("UPDATE tasks SET updated_at=? WHERE brain_root=? AND status IN ('done','cancelled')", (NOW - 10 * 86400, C))
db.commit()
archived = store.archive_old_terminal(C, 3.0)
counts_right(f"archive_old_terminal ({archived} archived)")
check("the finished jobs past the cutoff were archived", archived >= 2 and store.board_lists(C)["counts"].get("archived") == archived)
check("the completed event is still counted after its job was archived", store.done_event_count(C) == 1)
# writes that do not go through this module
db.execute("UPDATE tasks SET brain_root=? WHERE id=?", (B, job["id"]))
db.commit()
counts_right("a job moved to another brain by plain SQL")
check("its completed event moved with it", store.done_event_count(C) == 0)
db.execute("UPDATE tasks SET lane='team' WHERE id=?", (job["id"],))
db.commit()
counts_right("a job moved into the team lane by plain SQL")
db.execute("UPDATE tasks SET lane='', brain_root=? WHERE id=?", (C, job["id"]))
db.execute("INSERT INTO task_events(task_id, event_type, created_at) VALUES (?, 'completed', ?)", (job["id"], NOW))
db.execute("INSERT INTO task_events(task_id, event_type, created_at) VALUES ('t_gone', 'completed', ?)", (NOW,))
db.commit()
counts_right("events added by plain SQL, one of them for a job that does not exist")
db.execute("UPDATE task_events SET event_type='progress' WHERE id=(SELECT MAX(id) FROM task_events WHERE task_id=?)",
           (job["id"],))
db.commit()
counts_right("an event that stopped being a completed one")
db.execute("DELETE FROM tasks WHERE id=?", (job["id"],))       # its events are left behind
db.commit()
counts_right("a job deleted with its events left behind")
db.execute("DELETE FROM task_events WHERE task_id=?", (job["id"],))
db.commit()
counts_right("those events deleted afterwards")
purged = store.purge_terminal(A, statuses=("archived", "cancelled"))
counts_right(f"purge_terminal ({purged} jobs)")
check("the fingerprint follows the purge", store.board_rev(A) == old_rev(A))
cleared = store.clear_board(B)
counts_right(f"clear_board ({cleared} jobs)")
check("list_tasks after the clear is the old list", [t["id"] for t in store.list_tasks(B, True, 5000)] == old_list(B, True, 5000))

# left behind, then rebuilt on the next open
store.close()
raw = sqlite3.connect(str(Path(_STATE) / "kanban.sqlite3"))
raw.execute("DROP TRIGGER board_counts_ins")
raw.execute("INSERT INTO tasks (id, brain_root, title, normalized_title, created_at, updated_at) VALUES ('t_raw', ?, 'x', 'x', 1, 1)", (C,))
raw.commit()
raw.close()
store = TS.TaskStore(Path(_STATE) / "kanban.sqlite3")
db = store._db
counts_right("a start that found a trigger missing (rebuilt)")
check("a second start leaves the totals alone", store._board_count_schema() is False)
db.execute("UPDATE board_counts SET n=n+5 WHERE brain_root=? AND status='archived'", (A,))
db.execute("INSERT INTO board_counts VALUES ('ghost', 'done', 4)")
db.commit()
check("totals that no longer add up are rebuilt", store._board_count_schema() is True)
db.commit()
counts_right("that rebuild")

# ───────────── 3. the work does not grow with the history ─────────────
print("\n3. the cost does not follow the finished jobs")


def steps(fn):
    """How many virtual-machine steps SQLite ran inside `fn` (thousands)."""
    n = [0]
    db.set_progress_handler(lambda: n.__setitem__(0, n[0] + 1) or 0, 1000)
    try:
        fn()
    finally:
        db.set_progress_handler(None, 0)
    return n[0]


D = str(Path(_STATE) / "brains" / "d")
store.ensure_board(D)


def add_old(n, start):
    db.executemany(
        """INSERT INTO tasks (id, brain_root, title, normalized_title, priority, status, created_by, created_at, updated_at)
           VALUES (?, ?, ?, ?, 2, 'archived', 'loop:x', ?, ?)""",
        [(f"t_old{start + i:07d}", D, f"Old job {start + i}", f"old job {start + i}", NOW - 86400 * 200 + start + i,
          NOW - 86400 * 100 + start + i) for i in range(n)])
    db.commit()


for i in range(60):
    store.enqueue(D, f"Open job number {i}", "do it", dedupe_title=False)
for tid in [r[0] for r in db.execute("SELECT id FROM tasks WHERE brain_root=? LIMIT 25", (D,)).fetchall()]:
    store.move(tid, "done")
add_old(5000, 0)
reads = {
    "the fingerprint": lambda: store.board_rev(D),
    "the board lists": lambda: store.board_lists(D, history_limit=20),
    "health": lambda: store.health(D),
    "the hint scan": lambda: store.repeat_hints(D),
    "the jobs still shown": lambda: store.list_tasks(D),
    "the open job texts": lambda: store.open_task_texts(),
    "a new job (the title check)": lambda: store.enqueue(D, f"Fresh job {time.time()}", "x"),
    "the archive pass": lambda: store.archive_old_terminal(D, 3.0),
}
small = {k: steps(fn) for k, fn in reads.items()}
before = store.board_rev(D)
add_old(15000, 5000)
big = {k: steps(fn) for k, fn in reads.items()}
for k in reads:
    check(f"{k}: no more work with four times the archived jobs ({small[k]}k -> {big[k]}k steps)", big[k] <= small[k] + 3)
check("the fingerprint did change when jobs were added", store.board_rev(D) != before and store.board_rev(D) == old_rev(D))
plan = " ".join(r[3] for r in db.execute(
    """EXPLAIN QUERY PLAN SELECT id FROM tasks INDEXED BY idx_tasks_board_status
       WHERE brain_root=? AND normalized_title=? AND lane<>'team' AND status IN ('todo','triage') ORDER BY created_at LIMIT 1""",
    (D, "x")).fetchall())
check("the title check stays on the status index", "idx_tasks_board_status" in plan, plan)

# ───────────── 4. the mirror file ─────────────
print("\n4. the mirror file is the same document")
import tasks as tasks_mod  # noqa: E402


class _Deps:
    @staticmethod
    def atomic_write_text(path, text):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(text, encoding="utf-8")


feat = tasks_mod.TasksFeature.__new__(tasks_mod.TasksFeature)
feat.store, feat.deps = store, _Deps()
feat._legacy_path = lambda root: Path(root) / "Javis" / "kanban.json"


def old_log(task_ids):
    """The log lines of the mirror as they were built from whole events (list_events_bulk)."""
    events = store.list_events_bulk(task_ids, 20)
    return {tid: [{"ts": time.strftime("%Y-%m-%d %H:%M", time.localtime(float(e.get("created_at") or 0))),
                   "msg": e.get("message") or e.get("event_type") or ""} for e in events.get(tid, [])]
            for tid in task_ids}


# A board under the mirror's limit: every job, as list_tasks gives them.
feat._snapshot_locked(A)
text = (Path(A) / "Javis" / "kanban.json").read_text(encoding="utf-8")
doc = json.loads(text)
check("the mirror parses, with the same keys in the same order",
      list(doc) == ["schema", "source", "orchestration", "tasks", "updated"] and doc["schema"] == 2
      and doc["source"] == "kanban.sqlite3" and isinstance(doc["updated"], float))
want = store.list_tasks(A, include_archived=True, limit=5000)
check("it holds the jobs list_tasks returns, in that order, each with its log",
      [t["id"] for t in doc["tasks"]] == [t["id"] for t in want] and len(want) > 500
      and all("log" in t and "normalized_title" not in t for t in doc["tasks"]))
check("one job per line", len(text.splitlines()) == len(doc["tasks"]) + 2)
logs = old_log([t["id"] for t in want])
check("each job's log lines are the ones built from whole events",
      all(t["log"] == logs[t["id"]] for t in doc["tasks"]) and sum(len(t["log"]) for t in doc["tasks"]) > len(want))
check("apart from the log, each job is the job list_tasks returns",
      [{k: v for k, v in t.items() if k != "log"} for t in doc["tasks"]]
      == json.loads(json.dumps([{k: v for k, v in t.items() if k != "normalized_title"} for t in want])))

# 2026-12-14 (second round): a board with more jobs than the mirror holds. The list by priority then age is then the
# OLDEST jobs, so the mirror of a brain with a long history held thousands of archived jobs and none of the work in
# hand. It now holds every job not archived, and fills what is left with the most recently archived ones.
feat.MIRROR_LIMIT = 300
feat._snapshot_locked(D)
big_doc = json.loads((Path(D) / "Javis" / "kanban.json").read_text(encoding="utf-8"))
got_ids = [t["id"] for t in big_doc["tasks"]]
shown = [t["id"] for t in store.list_tasks(D, include_archived=False, limit=300)]
newest_archived = [r[0] for r in db.execute(
    "SELECT id FROM tasks WHERE brain_root=? AND status='archived' AND lane<>'team' ORDER BY updated_at DESC LIMIT ?",
    (D, 300 - len(shown))).fetchall()]
check("a board past the limit: the mirror is full, and no larger", len(got_ids) == 300 == len(set(got_ids)))
check("it holds every job not archived", 0 < len(shown) < 300 and set(shown) <= set(got_ids))
check("and fills the rest with the most recently archived jobs", set(got_ids) - set(shown) == set(newest_archived))
check("still by priority, then age",
      [(t["priority"], t["created_at"]) for t in big_doc["tasks"]]
      == sorted((t["priority"], t["created_at"]) for t in big_doc["tasks"]))
check("the oldest jobs of the board, which the list by age starts with, are not what it holds",
      got_ids != [t["id"] for t in store.list_tasks(D, include_archived=True, limit=300)])
feat.MIRROR_LIMIT = 2
feat._snapshot_locked(D)
check("a limit below the jobs not archived keeps the first of those, as the board orders them",
      [t["id"] for t in json.loads((Path(D) / "Javis" / "kanban.json").read_text(encoding="utf-8"))["tasks"]]
      == shown[:2])
del feat.MIRROR_LIMIT

# ───────────── 5. a team is read once for all of its members ─────────────
print("\n5. the jobs of every assistant: one read per team")
teams = team_store.TeamStore(Path(_STATE) / "team.sqlite3")
ROOT = C
members = [("ag_1", "one"), ("ag_2", "two"), ("ag_3", "three")]
made = []
for n in range(4):
    team = teams.create_team(ROOT, f"Team {n}", "", f"sess{n}", members=members[: 2 + n % 2], leader_key="ag_1")
    made.append(team["team_id"])
    for j in range(6):
        tid, _ = store.enqueue_team(ROOT, team["team_id"], f"Team {n} job {j}", "do it", source_ref=f"m{n}{j}",
                                    assignee_key=members[j % 2][0], coordinator_key="ag_1")
        for seq, kind in enumerate(("plan", "work", "help")[: 1 + j % 3]):
            teams.add_step(tid, team["team_id"], kind, members[(j + seq) % 3][0], 1, "b", [])
        if j < 3:
            claimed = store.claim_team_next(team["team_id"], "w", max_running=None)
            if claimed and j < 2:
                store.team_finish(claimed["id"], "done")
some = [r[0] for r in db.execute("SELECT id FROM tasks WHERE lane='team' AND brain_root=?", (ROOT,)).fetchall()]
bulk = teams.steps_of(some + ["t_none", some[0]])
check("steps_of returns for each job what steps returns, in order",
      all(bulk[t] == teams.steps(t) for t in some) and bulk["t_none"] == [] and sum(map(len, bulk.values())) > 20)


class Counting:
    def __init__(self, inner):
        self.inner, self.calls = inner, {}

    def __getattr__(self, name):
        fn = getattr(self.inner, name)

        def call(*a, **k):
            self.calls[name] = self.calls.get(name, 0) + 1
            return fn(*a, **k)
        return call


agents = {"one": "ag_1", "two": "ag_2", "three": "ag_3"}
plain = {slug: agent_jobs.collect(key, slug, ROOT, teams=teams, tasks=store, limit=100, resolve=False, now=NOW)
         for slug, key in agents.items()}
ct, cs = Counting(teams), Counting(store)
memo = {}
shared = {slug: agent_jobs.collect(key, slug, ROOT, teams=ct, tasks=cs, limit=100, resolve=False, now=NOW, team_memo=memo)
          for slug, key in agents.items()}
check("the jobs of each assistant are the same with the shared read",
      plain == shared and sum(p["total"] for p in plain.values()) > 20, {s: (plain[s]["total"], shared[s]["total"]) for s in agents})
check("each team's queue and history were read once, not once per member",
      cs.calls.get("team_queue") == len(made) and cs.calls.get("team_history") == len(made), cs.calls)
check("the steps of every job of every team came in one read, not one per team or per job",
      ct.calls.get("steps_of") == 1 and "steps" not in ct.calls, ct.calls)
counts = agent_jobs.active_counts(agents, ROOT, teams=teams, tasks=store, now=NOW)
want_counts = {}
for slug, key in agents.items():
    got = agent_jobs.collect(key, slug, ROOT, teams=teams, tasks=store, history=False, limit=1, resolve=False,
                             done_since=NOW - agent_jobs.DONE_FRESH, kanban_rows=[])["counts"]
    if got["running"] or got["needs_you"] or got["waiting"] or got["done"]:
        want_counts[slug] = {k: got[k] for k in ("running", "needs_you", "waiting")}
check("active_counts gives each assistant the counts of its own page",
      {s: {k: c[k] for k in ("running", "needs_you", "waiting")} for s, c in counts.items()} == want_counts
      and want_counts, (counts, want_counts))


class OneByOne:
    """A team store without the bulk read (an older double): the per-job read still serves."""

    def __init__(self, inner):
        self.inner = inner

    def __getattr__(self, name):
        if name == "steps_of":
            raise AttributeError(name)
        return getattr(self.inner, name)


check("a team store that only has the per-job read gives the same jobs",
      agent_jobs.collect("ag_1", "one", ROOT, teams=OneByOne(teams), tasks=store, limit=100, resolve=False, now=NOW)
      == plain["one"])

# ───────────── 6. the team search ─────────────
print("\n6. the team search")
ss = sessions_mod.SessionStore(os.environ["JAVIS_SESSIONS_DB"])


def old_fold(text):
    s = unicodedata.normalize("NFD", str(text or ""))
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return s.replace("đ", "d").replace("Đ", "D").casefold()


def old_search(session_id, query, limit=50, scan_max=20000, batch=2000):
    """The search as it was: a walk by id, every message folded for every word."""
    words = [w for w in old_fold(query).split() if w]
    if not words:
        return []
    want = max(1, min(int(limit), 200))
    hits, cursor, scanned = [], None, 0
    conn = sqlite3.connect(os.environ["JAVIS_SESSIONS_DB"])
    while len(hits) < want and scanned < scan_max:
        n = max(1, min(int(batch), int(scan_max) - scanned))
        if cursor is None:
            rows = conn.execute("SELECT id, content FROM messages WHERE session_id = ? ORDER BY id DESC LIMIT ?",
                                (session_id, n)).fetchall()
        else:
            rows = conn.execute("SELECT id, content FROM messages WHERE session_id = ? AND id < ? ORDER BY id DESC LIMIT ?",
                                (session_id, cursor, n)).fetchall()
        if not rows:
            break
        for r in rows:
            if all(w in old_fold(r[1] or "") for w in words):
                hits.append(int(r[0]))
                if len(hits) >= want:
                    break
        scanned += len(rows)
        cursor = int(rows[-1][0])
    conn.close()
    return hits


samples = ["", None, 123, "abc DEF", "Việt Nam ĐẶNG đường", "é ấ ß İ straße", "tiếng Việṭ̀ 😀 ｆｕｌｌ",
           "́ͅa-]\\^", "a\U000e0100b\U0001e130c", "한국어 कि", "x́\U0001f600ỳ"]
for _ in range(3000):
    samples.append("".join(chr(rnd.choice([rnd.randint(32, 0x24f), rnd.randint(0x300, 0x36f), rnd.randint(0x1e00, 0x1eff),
                                             rnd.randint(0x590, 0xfff), rnd.randint(0xac00, 0xd7a3),
                                             rnd.randint(0x10000, 0x1ffff) if rnd.random() < .2 else rnd.randint(97, 122),
                                             rnd.randint(0xe0100, 0xe01ef) if rnd.random() < .05 else 32]))
                           for _ in range(rnd.randint(1, 50))))
wrong = [s for s in samples if sessions_mod.SessionStore.fold_text(s) != old_fold(s)]
check(f"fold_text gives the old result on {len(samples)} texts (accents, other scripts, emoji, marks past the BMP)",
      not wrong, repr(wrong[:2]))

WORDS = ["doanh thu", "quảng cáo", "khách hàng", "Đơn hàng", "báo cáo", "tuần này", "ngân sách", "Zalo", "kế hoạch", "😀"]
sid = ss.create_session(brain="brain", channel="team:tm_s", title="Search")
other = ss.create_session(brain="brain", channel="team:tm_o", title="Other")
for i in range(900):
    text = " ".join(rnd.choice(WORDS) for _ in range(rnd.randint(2, 7))) + (f" mã{i}" if i % 50 == 0 else "")
    ss.append_team_message(sid, "assistant" if i % 3 else "user", text, author_kind="agent" if i % 3 else "owner",
                           author_ref="ag_1" if i % 3 else "")
    if i % 4 == 0:
        ss.append_team_message(other, "user", "doanh thu " + text, author_kind="owner")
for q in ("doanh thu", "DOANH THU", "don hang", "đơn hàng zalo", "bao cao tuan nay ngan sach", "mã50", "ma50", "😀 zalo",
          "khongcotunay", "ke hoach quang cao khach hang", "   ", "z"):
    for limit, scan, batch in ((50, 20000, 2000), (5, 20000, 7), (200, 300, 64), (3, 10, 4)):
        got = [m["id"] for m in ss.team_search(sid, q, limit=limit, scan_max=scan, batch=batch)]
        want_ids = old_search(sid, q, limit=limit, scan_max=scan, batch=batch)
        if got != want_ids:
            check(f"search {q!r} (limit {limit}, scan {scan}, batch {batch}) returns the old hits in the old order", False,
                  (got[:5], want_ids[:5]))
            break
    else:
        check(f"search {q!r} returns the old hits in the old order, under four limits", True)
check("a search finds something", len(ss.team_search(sid, "doanh thu")) == 50)
plan = " ".join(r[3] for r in sqlite3.connect(os.environ["JAVIS_SESSIONS_DB"]).execute(
    "EXPLAIN QUERY PLAN SELECT id, content, ts FROM messages WHERE session_id = ? AND (ts < ? OR (ts = ? AND id < ?)) "
    "ORDER BY ts DESC, id DESC LIMIT ?", (sid, 1.0, 1.0, 1, 10)).fetchall())
check("a batch of the walk follows the index, with no sort of the whole chat",
      "idx_messages_session" in plan and "TEMP B-TREE" not in plan, plan)

print()
if fails:
    print(f"{len(fails)} FAILED:")
    for f in fails:
        print("  - " + f)
    sys.exit(1)
print("ALL OK")
