"""Opening a history costs one page, whatever the size of the store (performance, 2026-12-14).

Before: GET /sessions ran ONE query that sorted every chat of the brain, and for each of them probed `messages`
twice (the unread rule, because unread chats sort first, and the preview). With 100,000 chats, opening the history of
one assistant took 130 ms warm and far more on a cold disk, and it grew with every chat ever stored, the customers'
chats of a bot included.

Now a page is read in three bounded parts (SessionStore._list_page): the pinned chats, the unread chats (table
`session_unread`, kept by triggers) and the rest newest first straight off an index. This file checks:

1. the new list returns exactly what the old single query returned, on a random store, for every filter;
2. `session_unread` stays equal to the unread rule through every kind of write;
3. an old database gets the set on its first start, and only then;
4. the work of a page does not grow when the store grows tenfold.

    python tests/run.py history_scale
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import random
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="javis-history-scale-")
os.environ["JAVIS_STATE_DIR"] = _TMP
os.environ["JAVIS_SESSIONS_DB"] = str(Path(_TMP) / "conv.db")

import sessions  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  " + str(extra)) if extra and not cond else ""))
    if not cond:
        fails.append(name)


# ── the list this change replaced, kept here as the reference ──
def old_list(st, limit=50, brain=None, include_archived=False, project=None, channel=None, also_channels=None,
             archived_only=False, unread_first=False):
    where_sql, params = st._list_where(brain, include_archived, project, channel, also_channels, archived_only)
    rule = "(CASE WHEN %s THEN 1 ELSE 0 END)" % sessions.UNREAD_RULE_SQL
    unread_order = ("CASE WHEN s.pinned = 1 THEN 0 ELSE %s END DESC," % rule) if unread_first else ""
    rows = st._read(
        f"""
        SELECT s.id, (SELECT substr(content, 1, 80) FROM messages WHERE session_id = s.id AND role = 'user'
                      ORDER BY ts, id LIMIT 1) AS preview, {rule} AS unread
        FROM sessions s LEFT JOIN pin_order po ON po.session_id = s.id
        {where_sql}
        ORDER BY s.pinned DESC,
                 CASE WHEN s.pinned = 1 THEN (po.pos IS NULL) ELSE 0 END,
                 CASE WHEN s.pinned = 1 THEN po.pos ELSE 0 END,
                 {unread_order}
                 s.updated_at DESC, s.rowid DESC
        LIMIT ?
        """, (*params, limit))
    return [(r["id"], r["preview"], bool(r["unread"])) for r in rows]


def new_list(st, **kw):
    return [(s["id"], s["preview"], s["unread"]) for s in st.list_sessions(**kw)]


def unread_by_rule(st):
    return {r[0] for r in st._read(f"SELECT s.id FROM sessions s WHERE {sessions.UNREAD_RULE_SQL}")}


def unread_set(st):
    return {r[0] for r in st._read("SELECT session_id FROM session_unread")}


# ── 1. a random store, every filter ──
rnd = random.Random(20261214)
st = sessions.SessionStore(Path(_TMP) / "random.db")
BRAINS = ["brain", "/abs/brain", "/other"]
CHANNELS = ["web", "dashboard", "", "telegram", "zalo", "cli", "agent:mia", "agent:leo", "telegram@mia", "bot:shop",
            "bot:shop2", "workflow:w1", "coding:r1", "team:1", "teammate:1:a", "inbox@mia", "Agent:Odd"]
projects = [st.create_project("P%d" % i, brain="brain") for i in range(3)]
chats = []
for i in range(420):
    sid = st.create_session(brain=rnd.choice(BRAINS), engine="cli", channel=rnd.choice(CHANNELS), title="c%d" % i)
    chats.append(sid)
    for k in range(rnd.randint(0, 3)):
        st.append_message(sid, "user", "question %d of chat %d" % (k, i))
        if rnd.random() < 0.8:
            st.append_message(sid, "assistant", "answer")
    roll = rnd.random()
    if roll < 0.55:
        st.mark_read(sid)
    elif roll < 0.65:
        st.mark_read(sid, at=1.0)                 # read long ago: any reply is new
    if rnd.random() < 0.25:
        st.set_project(sid, rnd.choice(projects))
    if rnd.random() < 0.12:
        st.archive(sid, True)
    if rnd.random() < 0.06:
        st.set_pinned(sid, True)
# Ties on updated_at (two writes in one clock tick): the later row must still count as newer.
st._write(lambda c: c.execute("UPDATE sessions SET updated_at = CAST(updated_at * 20 AS INTEGER) / 20.0"))
pinned = [r[0] for r in st._read("SELECT id FROM sessions WHERE pinned = 1")]
st.set_pin_order(pinned[: len(pinned) // 2])

check("the triggers kept the unread set equal to the rule while the store was built",
      unread_set(st) == unread_by_rule(st) and len(unread_set(st)) > 10, len(unread_set(st)))

cases = []
for brain in (["brain", "/abs/brain"], "/other", None):
    for channel, also in ((None, None), ("*", None), ("owner", None), ("agent:mia", None),
                          ("agent:mia", ["telegram@mia", "bot:shop", "inbox@mia"]), ("bot:shop", ["bot:shop"]),
                          ("agent:nobody", None)):
        for project in (None, "none", projects[0]):
            for flags in ({}, {"archived_only": True}, {"include_archived": True}):
                for unread_first in (False, True):
                    for limit in (1, 4, 21, 1000):
                        cases.append(dict(limit=limit, brain=brain, channel=channel, also_channels=also,
                                          project=project, unread_first=unread_first, **flags))
bad = [c for c in cases if new_list(st, **c) != old_list(st, **c)]
check("the page equals the old single query in all %d filter combinations (ids, order, preview, unread)" % len(cases),
      not bad, bad[:2])
check("a page of zero chats is empty, a negative limit means no limit",
      st.list_sessions(limit=0) == [] and new_list(st, limit=-1) == old_list(st, limit=-1))

count_cases = [dict(brain=b, channel=ch, also_channels=al, project=p)
               for b in (["brain", "/abs/brain"], "/other", None)
               for ch, al in ((None, None), ("agent:mia", ["telegram@mia", "bot:shop"]), ("*", None), ("owner", None))
               for p in (None, "none", projects[1])]


def old_count_archived(**kw):
    where_sql, params = st._list_where(kw["brain"], True, kw["project"], kw["channel"], kw["also_channels"], True)
    return st._read(f"SELECT COUNT(*) FROM sessions s {where_sql}", tuple(params))[0][0]


def old_count_unread(skip=None, **kw):
    where_sql, params = st._list_where(kw["brain"], False, kw["project"], kw["channel"], kw["also_channels"], False)
    skip_sql, skip_params = sessions._skip_sql(skip)
    return st._read(f"SELECT COUNT(*) FROM sessions s {where_sql} AND {sessions.UNREAD_RULE_SQL}{skip_sql}",
                    list(params) + skip_params)[0][0]


check("the archived count equals a plain count over the same filter",
      all(st.count_archived(**c) == old_count_archived(**c) for c in count_cases))
some_unread = sorted(unread_set(st))[:3]
check("the unread count equals the rule counted chat by chat, skipped chats left out",
      all(st.count_unread(**c) == old_count_unread(**c) and
          st.count_unread(skip=some_unread, **c) == old_count_unread(skip=some_unread, **c) for c in count_cases))

for ch, also in ((None, None), ("agent:mia", ["telegram@mia"])):
    got = {p["id"]: (p["session_count"], p["unread_count"], p["total_count"]) for p in st.list_projects(
        brain="brain", channel=ch, also_channels=also)}
    want = {}
    for pid in projects:
        base = dict(brain=None, channel=ch, also_channels=also, project=pid)
        where_sql, params = st._list_where(None, False, pid, ch, also, False)
        want[pid] = (st._read(f"SELECT COUNT(*) FROM sessions s {where_sql}", tuple(params))[0][0],
                     old_count_unread(**base),
                     st._read("SELECT COUNT(*) FROM sessions WHERE project_id = ?", (pid,))[0][0])
    check("project counts (chats, unread, total) are unchanged for %s" % (ch or "the Chat page"), got == want,
          (got, want))

summary = st.unread_summary(["brain", "/abs/brain"])
dot = "(%s)" % " OR ".join("s.channel LIKE '%s%%'" % p for p in sessions.KENH_CONG_SU)
want_ws = st._read(f"SELECT COUNT(*) FROM sessions s WHERE s.archived = 0 AND {dot} AND s.brain IN ('brain', '/abs/brain') "
                   f"AND {sessions.UNREAD_RULE_SQL}")[0][0]
check("the rail's unread summary is unchanged",
      summary == {"chat": old_count_unread(brain=["brain", "/abs/brain"], project=None, channel=None, also_channels=None),
                  "workspace": want_ws}, summary)
per_channel = st.channel_unread(["brain", "/abs/brain"])     # its default: assistants and workflows
want_chats = {}
for r in st._read("SELECT s.channel FROM sessions s WHERE s.archived = 0 AND (s.channel LIKE 'agent:%' OR "
                  "s.channel LIKE 'workflow:%') AND s.brain IN ('brain', '/abs/brain') "
                  f"AND {sessions.UNREAD_RULE_SQL}"):
    want_chats[r[0]] = want_chats.get(r[0], 0) + 1
check("unread chats per assistant are unchanged",
      {k: v["chats"] for k, v in per_channel.items()} == want_chats and all(v["n"] >= v["chats"] for v in per_channel.values()))

# The fallback for a database that is not in WAL mode (no per-thread reader, no cursor left open): same pages.
st._wal = False
sample = cases[:: max(1, len(cases) // 150)]
bad = [c for c in sample if new_list(st, **c) != old_list(st, **c)]
check("without WAL (shared connection) the pages are the same", not bad, bad[:2])
st._wal = True

# A page read lazily must not keep a read transaction open: it would stop the WAL from being checkpointed.
st.list_sessions(limit=2, brain=["brain", "/abs/brain"], unread_first=True)
busy = st._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]
check("no read stays open after a page (the WAL can be truncated)", busy == 0, busy)

# ── 2. every kind of write keeps the set right ──
w = sessions.SessionStore(Path(_TMP) / "writes.db")


def same(name):
    check(name, unread_set(w) == unread_by_rule(w), (sorted(unread_set(w)), sorted(unread_by_rule(w))))


a = w.create_session(brain="/b", engine="cli", channel="web", title="a")
w.append_message(a, "user", "hi")
check("a chat with no reply is not unread", a not in unread_set(w))
w.append_message(a, "assistant", "hello")
check("a reply makes the chat unread", a in unread_set(w) and w.is_unread(a))
w.mark_read(a)
check("reading it clears the mark", a not in unread_set(w) and not w.is_unread(a))
w.append_message(a, "user", "more")
check("the owner's own message does not mark it", a not in unread_set(w))
q2 = w.append_message(a, "user", "again")
w.append_message(a, "assistant", "new reply")
check("a reply after the read mark marks it again", a in unread_set(w))
w.rewind_from(a, q2)
check("rewinding past the unread reply clears the mark", a not in unread_set(w))
same("after append, read and rewind the set equals the rule")
w.append_message(a, "assistant", "report")
w.pop_last_message(a, "assistant")
check("a reply taken back (retried turn) clears the mark", a not in unread_set(w))
check("mark as unread brings the dot back", w.mark_unread(a) is True and a in unread_set(w))
w.mark_read(a)
w.mark_read(a, at=time.time() - 3600)
check("an older read mark never moves the mark back", a not in unread_set(w))

tg = w.create_session(brain="/b", engine="cli", channel="telegram", title="tg")
w.append_message(tg, "assistant", "answered on Telegram")
check("a channel read where it happened never enters the set", tg not in unread_set(w))
w.relabel_channel(tg, "telegram", "agent:mia")
check("moved to a channel that shows a dot, the chat enters with its new channel",
      w._read("SELECT channel FROM session_unread WHERE session_id = ?", (tg,))[0][0] == "agent:mia")
w.relabel_channel(tg, "agent:mia", "telegram@mia")
check("moved back out, it leaves", tg not in unread_set(w))

team = w.create_session(brain="/b", engine="cli", channel="team:1", title="team")
w.append_team_message(team, "assistant", "from a member", author_kind="agent", author_ref="mia")
check("a team chat never enters (it has its own unread count)", team not in unread_set(w))

gone = w.create_session(brain="/b", engine="cli", channel="agent:mia", title="gone")
for i in range(4):
    w.append_message(gone, "user", "q")
    w.append_message(gone, "assistant", "r")
check("an assistant's chat with replies is unread", gone in unread_set(w))
w.delete(gone)
check("deleting a chat removes its mark", gone not in unread_set(w))
w._write(lambda c: c.execute("UPDATE messages SET role = 'assistant' WHERE session_id = ? AND role = 'user'", (a,)))
same("a message whose role is rewritten is counted again")
w._write(lambda c: c.execute("DELETE FROM session_read"))
same("read marks removed in bulk: the set follows")
check("the set carries the chat's brain and channel",
      all(tuple(r) == tuple(w._read("SELECT id, brain, channel FROM sessions WHERE id = ?", (r[0],))[0])
          for r in w._read("SELECT session_id, brain, channel FROM session_unread")))

# ── 3. an old database: the set is built once ──
old_db = Path(_TMP) / "old.db"
o = sessions.SessionStore(old_db)
x = o.create_session(brain="/b", engine="cli", channel="web", title="x")
o.append_message(x, "assistant", "unread before the upgrade")
y = o.create_session(brain="/b", engine="cli", channel="web", title="y")
o.append_message(y, "assistant", "read before the upgrade")
o.mark_read(y)
check("a fresh database builds the set on its first start", o.unread_set_rebuilt is True)
o.close()
raw = sqlite3.connect(str(old_db))
for (name,) in raw.execute("SELECT name FROM sqlite_master WHERE type = 'trigger' AND name LIKE 'session_unread%'").fetchall():
    raw.execute("DROP TRIGGER " + name)
raw.execute("DROP TABLE session_unread")
for idx in ("idx_sessions_scope", "idx_sessions_pinned", "idx_sessions_project_count"):
    raw.execute("DROP INDEX " + idx)
raw.commit()
raw.close()
o = sessions.SessionStore(old_db)
check("a database from before this change gets the set, filled from the rule",
      o.unread_set_rebuilt is True and unread_set(o) == {x})
check("and its history lists at once", [s["id"] for s in o.list_sessions(brain="/b", unread_first=True)] == [x, y])
o.close()
o = sessions.SessionStore(old_db)
check("the next start does not build it again", o.unread_set_rebuilt is False and unread_set(o) == {x})
o.close()
raw = sqlite3.connect(str(old_db))
raw.execute("DROP TRIGGER session_unread_msg_ins")
raw.execute("DELETE FROM session_unread")
raw.commit()
raw.close()
o = sessions.SessionStore(old_db)
check("a set whose triggers differ from this version's is rebuilt", o.unread_set_rebuilt is True and unread_set(o) == {x})
names = {r[0] for r in o._read("SELECT name FROM sqlite_master WHERE type = 'trigger' AND name LIKE 'session_unread%'")}
check("every trigger is back", names == set(sessions._unread_triggers()), names)
cols = {r[1] for r in o._read("PRAGMA table_info(sessions)")}
check("no column was added to `sessions` (its column list is pinned elsewhere)",
      not ({"unread", "last_reply_at", "read_at"} & cols))
o.close()

# ── 4. the work of a page does not follow the size of the store ──
big = sessions.SessionStore(Path(_TMP) / "big.db")
BR = ["brain", "/data/brain"]


def grow(n, seed):
    r = random.Random(seed)
    rows, msgs, reads = [], [], []
    now = time.time()
    for i in range(n):
        sid = "g%d-%d" % (seed, i)
        ch = r.choice(["web", "telegram", "agent:mia", "agent:mia", "agent:leo", "bot:shop", "bot:shop", "bot:shop",
                       "team:1", "telegram@mia"])
        upd = now - r.random() * 86400 * 300
        unread = r.random() < 0.01
        rows.append((sid, "t", "/data/brain", "cli", ch, upd, upd, 2, 1 if r.random() < 0.05 else 0,
                     "p1" if r.random() < 0.2 else None))
        msgs += [(sid, "user", "first words", upd - 60), (sid, "assistant", "reply", upd)]
        reads.append((sid, upd - 1 if unread else upd + 1))

    def go(c):
        c.executemany("INSERT INTO sessions(id,title,brain,engine,channel,created_at,updated_at,msg_count,archived,"
                      "project_id) VALUES(?,?,?,?,?,?,?,?,?,?)", rows)
        c.executemany("INSERT INTO messages(session_id,role,content,ts) VALUES(?,?,?,?)", msgs)
        c.executemany("INSERT OR REPLACE INTO session_read(session_id,read_at) VALUES(?,?)", reads)
    big._write(go)


def steps(fn):
    """SQLite virtual-machine steps `fn` spends on this thread's read connection (a measure of work, not of time)."""
    n = [0]

    def tick():
        n[0] += 1

    rc = big._read_conn()
    rc.set_progress_handler(tick, 20)
    try:
        fn()
    finally:
        rc.set_progress_handler(None, 0)
    return n[0] * 20


ALSO = ["telegram@mia", "bot:shop"]
reads = {
    "an assistant's history, first page": lambda: big.list_sessions(
        limit=21, brain=BR, channel="agent:mia", also_channels=ALSO, unread_first=True),
    "the Chat page's history, first page": lambda: big.list_sessions(limit=21, brain=BR, unread_first=True),
    "one project of an assistant": lambda: big.list_sessions(
        limit=21, brain=BR, channel="agent:mia", project="p1", unread_first=True),
    "chats in no project": lambda: big.list_sessions(limit=21, brain=BR, project="none", unread_first=True),
    "the archived view": lambda: big.list_sessions(limit=21, brain=BR, channel="agent:mia", archived_only=True),
}
grow(1500, 1)
check("the bulk rows went through the triggers too", unread_set(big) == unread_by_rule(big) and len(unread_set(big)) > 2)
small = {k: steps(f) for k, f in reads.items()}
first_page = {k: [s["id"] for s in f()] for k, f in reads.items()}
grow(15000, 2)
large = {k: steps(f) for k, f in reads.items()}
for k in reads:
    # Tenfold the chats. A page that walked the store would cost about ten times more; a bounded one stays close
    # (the unread chats of that history, 1 in 100 here, are the only part that grows).
    check("%s: 10x the chats, the same order of work (%d -> %d steps)" % (k, small[k], large[k]),
          large[k] < small[k] * 3 + 2000, (small[k], large[k]))
check("and the grown store still pages correctly",
      all(new_list(big, **c) == old_list(big, **c) for c in (
          dict(limit=21, brain=BR, channel="agent:mia", also_channels=ALSO, unread_first=True),
          dict(limit=21, brain=BR, unread_first=True),
          dict(limit=60, brain=BR, channel="agent:mia", project="p1", unread_first=True),
          dict(limit=21, brain=BR, project="none"))) and first_page)

plans = []
orig_read = big._read


def spy(sql, params=()):
    if not sql.lstrip().upper().startswith(("EXPLAIN", "PRAGMA")):
        plans.append(" | ".join(r[3] for r in orig_read("EXPLAIN QUERY PLAN " + sql, params)))
    return orig_read(sql, params)


big._read = spy
big.list_sessions(limit=21, brain=BR, channel="agent:mia", also_channels=ALSO, unread_first=True)
big.count_archived(brain=BR, channel="agent:mia", also_channels=ALSO)
big.count_unread(brain=BR, project="none", channel="agent:mia", also_channels=ALSO)
big.unread_summary(BR)
big._read = orig_read
check("no read of the history column scans the chats table", plans and not any("SCAN s" in p for p in plans),
      [p for p in plans if "SCAN s" in p])
stream_sql, stream_params = big._streams(BR, False, None, "agent:mia", ALSO, False)[0]
plan = " | ".join(r[3] for r in big._read("EXPLAIN QUERY PLAN " + stream_sql, stream_params))
check("the dated part comes out of the index already in order (no sort)",
      "idx_sessions_scope" in plan and "TEMP B-TREE" not in plan, plan)

# ── 5. the Partners page: newest chat and newest message of each assistant ──
# Both were reads of the whole store (a GROUP BY over every chat, a MAX over every message of a channel), asked by
# five requests each time the page opened. The old statements stay here as the reference.
def old_newest_by_channel(store, brain, prefix):
    cond, bparams = sessions.loc_brain(brain)
    sql = "SELECT channel, MAX(updated_at) AS m FROM sessions s WHERE s.channel LIKE ? AND s.msg_count > 0"
    params = [prefix + "%"]
    if cond:
        sql += " AND " + cond
        params += bparams
    return {r["channel"]: float(r["m"] or 0) for r in store._read(sql + " GROUP BY channel", tuple(params))
            if r["channel"].startswith(prefix)}          # channel names are written in lowercase by the app


def old_activity(store, brain, since, cap=99, count=True):
    cond, bparams = sessions.loc_brain(brain)
    extra = (" AND " + cond) if cond else ""
    out = {}
    for slug, ts in since.items():
        ch = "agent:" + str(slug)
        last_sql = f"(SELECT MAX(m.ts) FROM messages m JOIN sessions s ON s.id = m.session_id WHERE s.channel = ?{extra})"
        if not count:
            rows = store._read(f"SELECT 0, {last_sql}", tuple([ch] + list(bparams)))
        else:
            rows = store._read(
                "SELECT (SELECT COUNT(*) FROM (SELECT 1 FROM messages m JOIN sessions s ON s.id = m.session_id "
                f"WHERE s.channel = ?{extra} AND m.role = 'assistant' AND m.ts > ? LIMIT ?)), {last_sql}",
                tuple([ch] + list(bparams) + [float(ts or 0), max(1, int(cap)), ch] + list(bparams)))
        n, last = (rows[0][0], rows[0][1]) if rows else (0, 0)
        out[str(slug)] = {"n": int(n or 0), "last_at": float(last or 0)}
    return out


SCOPES = [None, "brain", ["brain", "/abs/brain"], ["/other"], ["/nowhere"]]
bad = [(b, pre) for b in SCOPES for pre in ("agent:", "bot:", "team", "agent:m", "zz", "")
       if st.moc_cap_nhat_theo_kenh(b, pre) != old_newest_by_channel(st, b, pre)]
check("the newest chat of each channel under a prefix equals the old GROUP BY (random store, every scope)", not bad, bad[:3])
check("a chat without a message is still not 'just written to'",
      all(v > 0 for v in st.moc_cap_nhat_theo_kenh(None, "agent:").values()))

# A store written the normal way: several chats per assistant, two brains, archived chats, a chat whose last write is
# not a message (renamed after its last reply), an assistant with only an empty chat.
pa = sessions.SessionStore(Path(_TMP) / "partners.db")
made = {}
for i in range(60):
    slug = rnd.choice(["mia", "leo", "kim"])
    sid = pa.create_session(brain=rnd.choice(["brain", "/abs/brain", "/other"]), engine="cli", channel="agent:" + slug)
    made.setdefault(slug, []).append(sid)
    for _k in range(rnd.randint(0, 4)):
        pa.append_message(sid, rnd.choice(["user", "assistant"]), "words")
    if rnd.random() < 0.2:
        pa.archive(sid, True)
    if rnd.random() < 0.3:
        pa.rename(sid, "renamed %d" % i)
pa.create_session(brain="brain", engine="cli", channel="agent:empty")
slugs = {"mia": 0, "leo": 0, "kim": time.time() - 1, "empty": 0, "nobody": 0}
bad = [(b, c) for b in SCOPES for c in (True, False)
       if pa.agent_activity(b, dict(slugs), count=c) != old_activity(pa, b, dict(slugs), count=c)]
check("each assistant's unread replies and newest message equal the old reads, every scope", not bad, bad[:3])
check("...with a small cap too", pa.agent_activity(["brain"], dict(slugs), cap=2) == old_activity(pa, ["brain"], dict(slugs), cap=2))
bad = [b for b in SCOPES if pa.moc_cap_nhat_theo_kenh(b, "agent:") != old_newest_by_channel(pa, b, "agent:")]
check("...and so does the newest chat of each assistant", not bad, bad)
was = pa.agent_activity(None, {"mia": 0}, count=False)["mia"]["last_at"]
pa.append_message(made["mia"][0], "assistant", "a late reply in an old chat")
now_ = pa.agent_activity(None, {"mia": 0}, count=False)
check("a reply in an old chat moves the assistant's newest message",
      now_ == old_activity(pa, None, {"mia": 0}, count=False) and now_["mia"]["last_at"] > was)
pa.close()

partner_reads = {
    "newest chat per assistant": lambda: big.moc_cap_nhat_theo_kenh(BR, "agent:"),
    "newest message per assistant": lambda: big.agent_activity(BR, {"mia": 0, "leo": 0}, count=False),
}
check("on the grown store both still answer as before",
      big.moc_cap_nhat_theo_kenh(BR, "agent:") == old_newest_by_channel(big, BR, "agent:")
      and big.agent_activity(BR, {"mia": 0, "leo": 0, "x": 0}, count=False)
      == old_activity(big, BR, {"mia": 0, "leo": 0, "x": 0}, count=False))
before = {k: steps(f) for k, f in partner_reads.items()}
grow(30000, 3)
after = {k: steps(f) for k, f in partner_reads.items()}
for k in partner_reads:
    check("%s: three times the chats, the same work (%d -> %d steps)" % (k, before[k], after[k]),
          after[k] < before[k] * 1.5 + 400, (before[k], after[k]))

print("\nFAIL:" if fails else "\nOK - history_scale", fails or "")
sys.exit(1 if fails else 0)
