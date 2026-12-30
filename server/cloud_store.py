"""Owner web chat execution. Share SessionStore's WAL, writer and session lifetime."""
import hashlib
import json
import time
import uuid
from urllib.parse import quote

SCHEMA = """
CREATE TABLE IF NOT EXISTS cloud_setup (
 id TEXT PRIMARY KEY, scope TEXT NOT NULL, state TEXT NOT NULL,
 created REAL NOT NULL, remote TEXT, nonce TEXT, sid TEXT REFERENCES sessions(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS cloud_claims (session_hash TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS cloud_tasks (id TEXT PRIMARY KEY, trigger TEXT NOT NULL, updated_at REAL);
CREATE TABLE IF NOT EXISTS cloud_recipes (id TEXT PRIMARY KEY, recipe TEXT NOT NULL, verified_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS cloud_bindings (
 sid TEXT PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
 binding_id TEXT UNIQUE NOT NULL, owner TEXT NOT NULL, brain TEXT NOT NULL,
 revision INTEGER NOT NULL, locked_at REAL, full_name TEXT, repo_id INTEGER,
 base_ref TEXT, base_sha TEXT, provider TEXT, model_id TEXT, account_ref TEXT,
 env_ref TEXT, principal TEXT, target_preference TEXT, effective_target TEXT, github_id INTEGER,
 reasoning TEXT
);
CREATE TABLE IF NOT EXISTS cloud_runs (
 run_id TEXT PRIMARY KEY, binding_id TEXT NOT NULL REFERENCES cloud_bindings(binding_id) ON DELETE CASCADE,
 owner TEXT NOT NULL, sid TEXT NOT NULL, request_id TEXT NOT NULL, turn_id TEXT NOT NULL,
 remote_id TEXT, url TEXT, status TEXT NOT NULL, last_seq INTEGER NOT NULL DEFAULT 0,
 head_sha TEXT, branch TEXT, pr INTEGER, ci TEXT, created_at REAL NOT NULL,
 updated_at REAL NOT NULL, error TEXT, UNIQUE(owner,sid,request_id)
);
CREATE INDEX IF NOT EXISTS cloud_recent ON cloud_runs(binding_id, created_at);
CREATE TABLE IF NOT EXISTS cloud_events (
 run_id TEXT REFERENCES cloud_runs(run_id) ON DELETE CASCADE, seq INTEGER,
 source TEXT NOT NULL, type TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(run_id,seq)
);
"""
FIELDS = "full_name repo_id base_ref base_sha provider model_id account_ref env_ref principal target_preference effective_target github_id reasoning".split()
ACTIVE = ("preparing", "submitted", "running")
BUSY = ACTIVE + ("unknown", "needs_input")
UPDATES = {"remote_id", "url", "head_sha", "branch", "pr", "ci", "status", "error"}


# Turns a Codex thread or a Claude session took, that no later message followed. Older ones are left to the owner.
RESUME_AGE = 24 * 3600
RESUMABLE = (
    "SELECT r.run_id FROM cloud_runs r JOIN cloud_bindings b USING(binding_id) WHERE r.status IN ('submitted','running') "
    "AND r.remote_id IS NOT NULL AND r.updated_at>? AND b.provider IN ('openai-oauth','anthropic-cli') "
    "AND b.env_ref='direct' "
    "AND EXISTS (SELECT 1 FROM cloud_events e WHERE e.run_id=r.run_id AND e.type='turn')")


# Keep public status messages independently of the rolling tool log. Matches chat-steps.js.
PROGRESS_COUNT = 50
PROGRESS_CHARS = 4000


def attach_progress(store, sid, messages):
    """Decorate only the dashboard history page. Live turns already supply their steps over the socket."""
    prompts = {m["id"]: m for m in messages if m.get("role") == "user" and m.get("id")}
    if not prompts:
        return
    rows = store._read(
        "SELECT m.id, json_extract(e.payload,'$.content') AS content FROM cloud_bindings b "
        "JOIN messages m ON m.session_id=b.sid JOIN cloud_runs r ON r.binding_id=b.binding_id "
        "AND r.sid=b.sid AND r.owner=b.owner AND r.request_id=m.client_msg_id "
        "JOIN cloud_events e ON e.run_id=r.run_id AND e.type='progress' "
        "WHERE b.sid=? AND b.owner='owner' AND b.effective_target='cloud' "
        "AND NOT EXISTS (SELECT 1 FROM session_users u WHERE u.session_id=b.sid) "
        "AND r.status NOT IN ('preparing','submitted','running') "
        f"AND m.id IN ({','.join('?' * len(prompts))}) ORDER BY m.id,e.seq", (sid, *prompts))
    for row in rows:
        text = row["content"]
        if isinstance(text, str) and text.strip():
            lines = prompts[row["id"]].setdefault("cloud_progress", [])
            lines.append(text if len(text) <= PROGRESS_CHARS else text[:PROGRESS_CHARS-1] + "…")
            del lines[:-PROGRESS_COUNT]


def supported_channel(channel):
    if channel == "web":
        return True
    import skill_router
    return bool(channel and channel.startswith("agent:") and skill_router.valid_file_slug(channel[6:]))


class Conflict(Exception):
    """Only stable codes, never provider diagnostics."""


def remember_pool_sessions(c):
    # Older versions only recorded pool IDs in runs, which cascade on chat deletion.
    rows = c.execute("SELECT DISTINCT r.remote_id FROM cloud_runs r JOIN cloud_bindings b "
                     "ON r.binding_id=b.binding_id WHERE r.remote_id IS NOT NULL "
                     "AND b.provider='anthropic-cli' AND b.env_ref GLOB 'ccpool_*'")
    c.executemany("INSERT OR IGNORE INTO cloud_claims VALUES(?)",
                  ((hashlib.sha256(remote.encode()).hexdigest(),) for remote, in rows))


def claimed(store, remote):
    # Advisory only. accept() atomically claims the ID together with the first turn.
    digest = hashlib.sha256(remote.encode()).hexdigest()
    return bool(store._read("SELECT 1 FROM cloud_claims WHERE session_hash=?", (digest,)))


def binding(store, sid):
    if not sid:
        return {}
    rows = store._read("SELECT * FROM cloud_bindings WHERE sid=?", (sid,))
    return dict(rows[0]) if rows else {}


def locked(store, sid):
    return bool(binding(store, sid).get("locked_at"))


def fixes_effort(store, sid):
    """A Local chat keeps the effort it began with. On Cloud each turn asks for the one the chat has then."""
    row = binding(store, sid)
    return bool(row.get("locked_at")) and row["effective_target"] != "cloud"


def blocks_local(store, sid):
    row = binding(store, sid)
    return bool(row.get("full_name") and (not row["locked_at"] or row["effective_target"] == "cloud"))


LOST_AGE = 7 * 24 * 3600


def retire_links(c):
    """Once, on the first start after an update from before 2026-12-28. Until then a project could be linked to Claude by
    hand, and its sessions had to report to Javis. Now every session is read (cloud_tasks), those included."""
    if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='cloud_links'").fetchone():
        return []
    for key, trigger in c.execute("SELECT id,trigger FROM cloud_links").fetchall():
        kind, _, name = key.rpartition(":")
        # The task Javis made may run in the environment of the link, see cloud_tasks.environment. The next chat makes a
        # new one. The old ones still tell whether a session of theirs is at work.
        c.execute("UPDATE cloud_tasks SET id='old/'||id WHERE substr(id,-length(?))=? AND id NOT GLOB 'old/*'",
                  ("/" + name, "/" + name))
        if not kind:
            c.execute("INSERT OR REPLACE INTO cloud_tasks VALUES(?,?,?)", (f"old/link/{name}", trigger, time.time()))
    c.execute("DROP TABLE cloud_links")  # With the tokens.
    # Claude got these messages, but its session never managed to report. The answer is in there.
    c.execute("UPDATE cloud_runs SET status='running',error=NULL,updated_at=? WHERE (status='unknown' "
              "AND error IN ('noReport','silent') OR status='needs_input') AND remote_id IS NOT NULL AND created_at>? "
              "AND binding_id IN (SELECT binding_id FROM cloud_bindings WHERE provider='anthropic-cli' AND env_ref='direct') "
              "AND EXISTS (SELECT 1 FROM cloud_events e WHERE e.run_id=cloud_runs.run_id AND e.type='turn') "
              "AND NOT EXISTS (SELECT 1 FROM cloud_runs n WHERE n.binding_id=cloud_runs.binding_id "
              "AND n.created_at>cloud_runs.created_at)", (time.time(), time.time() - LOST_AGE))
    c.execute("UPDATE cloud_runs SET error=CASE error WHEN 'noReport' THEN 'silent' WHEN 'taskModel' THEN 'chooseModel' "
              "ELSE 'notStarted' END WHERE error IN ('noReport','taskModel','unlinked','linkToken','linkGone',"
              "'linkBranch','linkFile')")
    # Stop reached such a session with its next report. Those that may still not know of it are told now.
    halting = [row["run_id"] for row in c.execute(
        "SELECT r.run_id FROM cloud_runs r JOIN cloud_bindings b USING(binding_id) WHERE r.remote_id IS NOT NULL "
        "AND b.provider='anthropic-cli' AND b.env_ref='direct' AND r.created_at>? AND (r.error='stopUnsure' OR "
        "r.status IN ('submitted','running') AND (SELECT json_extract(e.payload,'$.stopping') FROM cloud_events e "
        "WHERE e.run_id=r.run_id AND e.type='status' ORDER BY e.seq DESC LIMIT 1)) "
        "AND EXISTS (SELECT 1 FROM cloud_events e WHERE e.run_id=r.run_id AND e.type='turn' "
        "AND json_extract(e.payload,'$.via') IS NULL) "
        "AND NOT EXISTS (SELECT 1 FROM cloud_runs n WHERE n.binding_id=r.binding_id AND n.created_at>r.created_at)",
        (time.time() - RESUME_AGE,))]
    c.executemany("UPDATE cloud_runs SET status='running',error=NULL,updated_at=? WHERE run_id=?",
                  [(time.time(), run_id) for run_id in halting])
    return halting


def recover(store):
    # Run once at server startup, never when a client reconnects.
    def save(c):
        halting = retire_links(c)
        told = ",".join("?" * len(halting)) or "''"
        # No thread or session yet: nothing was sent, so the chat is free again. A Claude session may have been started
        # in the last moment, and then its address is lost.
        lost = c.execute("SELECT r.run_id,b.sid,b.provider='anthropic-cli' AND r.status<>'preparing' "
                         "FROM cloud_runs r JOIN cloud_bindings b ON r.binding_id=b.binding_id WHERE r.status "
                         "IN ('preparing','submitted','running') AND r.remote_id IS NULL AND b.env_ref='direct' AND b.effective_target='cloud'").fetchall()
        for run_id, sid, unsure in lost:
            c.execute("UPDATE cloud_runs SET status='failed',error=?,updated_at=? WHERE run_id=?",
                      ("claudeUnsure" if unsure else "notStarted", time.time(), run_id))
            c.execute("UPDATE cloud_bindings SET locked_at=NULL,revision=revision+1 WHERE sid=?", (sid,))
        # Stop was pressed and Javis ended before the CLI confirmed it. Asking for the answer could start the work again.
        c.execute("UPDATE cloud_runs SET status='unknown',error='stopUnsure',updated_at=? WHERE status IN "
                  "('preparing','submitted','running') AND run_id IN (SELECT e.run_id FROM cloud_events e WHERE "
                  "e.type='status' AND json_extract(e.payload,'$.stopping') AND e.seq=(SELECT MAX(l.seq) FROM "
                  "cloud_events l WHERE l.run_id=e.run_id AND l.type='status')) "
                  f"AND run_id NOT IN ({told})", (time.time(), *halting))
        # A thread that confirmed the turn works on without Javis: its answer is fetched later (cloud_runner.resume).
        # Without that word the message may never have arrived.
        for run_id in [row["run_id"] for row in c.execute(RESUMABLE, (time.time() - RESUME_AGE,))]:
            c.execute("UPDATE cloud_runs SET status='running' WHERE run_id=?", (run_id,))
            kept.append(run_id)
        marks = ",".join("?" * len(kept)) or "''"
        c.execute("UPDATE cloud_runs SET status='unknown',updated_at=?,error=CASE WHEN binding_id IN (SELECT binding_id "
                  "FROM cloud_bindings WHERE env_ref='direct') THEN 'unconfirmed' ELSE error END "
                  f"WHERE status IN ('preparing','submitted','running') AND run_id NOT IN ({marks})",
                  (time.time(), *kept))
    kept = []
    store._write(save)
    return kept


def github_icons(store, sids):
    """Use the same latest turn as the Cloud dialog. Only a verified push has a GitHub destination."""
    if not sids:
        return {}
    rows = store._read(
        "SELECT b.sid,b.full_name,b.base_ref,s.channel,r.branch,r.pr,r.ci FROM cloud_bindings b "
        "JOIN sessions s ON s.id=b.sid AND s.brain=b.brain LEFT JOIN session_users u ON u.session_id=s.id "
        "JOIN cloud_runs r ON r.rowid=(SELECT rowid FROM cloud_runs WHERE binding_id=b.binding_id "
        "ORDER BY created_at DESC,rowid DESC LIMIT 1) "
        f"WHERE b.sid IN ({','.join('?' * len(sids))}) AND b.locked_at IS NOT NULL AND b.effective_target='cloud' "
        "AND b.owner='owner' AND COALESCE(u.user_id,'owner')=b.owner AND r.owner=b.owner AND r.sid=b.sid "
        "AND r.head_sha IS NOT NULL AND r.branch IS NOT NULL", tuple(sids))
    icons = {}
    for row in rows:
        if not supported_channel(row["channel"]):
            continue
        pr, branch = row["pr"], row["branch"]
        path = (f"pull/{pr}" if pr else
                "compare/" + quote(row["base_ref"], safe="") + "..." + quote(branch, safe=""))
        icons[row["sid"]] = dict(github_path=row["full_name"] + "/" + path, branch=branch, pr=pr, ci=row["ci"] or "none")
    return icons


def latest(store):
    """The last turn of each Cloud chat where one ended lately. A message may have waited behind it."""
    return [row["run_id"] for row in store._read(
        "SELECT r.run_id FROM cloud_runs r JOIN cloud_bindings b USING(binding_id) WHERE b.env_ref='direct' "
        "AND b.effective_target='cloud' AND r.updated_at>? AND NOT EXISTS (SELECT 1 FROM cloud_runs n "
        "WHERE n.sid=r.sid AND n.created_at>r.created_at)", (time.time() - RESUME_AGE,))]


class Execution:
    def __init__(self, store, sid, brain, owner="owner"):
        self.store, self.sid, self.brain, self.owner = store, sid, brain, owner

    def get(self):
        row = self.store.get_session(self.sid)
        if (not row or row["brain"] != self.brain or not supported_channel(row["channel"])
                or self.owner != "owner" or self.store.session_user(self.sid) != self.owner):
            raise Conflict("scope")
        b = binding(self.store, self.sid)
        if b and (b["owner"], b["brain"]) != (self.owner, self.brain):
            raise Conflict("scope")
        return b

    def _check(self, c, revision):
        session = c.execute("SELECT s.brain,s.channel,u.user_id FROM sessions s LEFT JOIN session_users u "
                            "ON s.id=u.session_id WHERE s.id=?", (self.sid,)).fetchone()
        if (not session or session["brain"] != self.brain or not supported_channel(session["channel"])
                or (session["user_id"] or "owner") != self.owner):
            raise Conflict("scope")
        row = c.execute("SELECT * FROM cloud_bindings WHERE sid=?", (self.sid,)).fetchone()
        if (row["revision"] if row else 0) != revision:
            raise Conflict("stale")
        if row and (row["owner"], row["brain"]) != (self.owner, self.brain):
            raise Conflict("scope")
        return row

    def select(self, pick, revision):
        self.get()

        def save(c):
            row = self._check(c, revision)
            if row and row["locked_at"]:
                raise Conflict("locked")
            if pick and pick.get("effective_target") not in ("cloud", "local"):
                raise Conflict("preference")
            if not row:
                c.execute("INSERT INTO cloud_bindings(sid,binding_id,owner,brain,revision) VALUES(?,?,?,?,0)",
                          (self.sid, uuid.uuid4().hex, self.owner, self.brain))
            # Retain the revision on detach so a stale tab cannot resurrect its draft.
            values = [(pick or {}).get(k) for k in FIELDS]
            c.execute("UPDATE cloud_bindings SET revision=revision+1," + ",".join(k+"=?" for k in FIELDS)
                      + " WHERE sid=?", (*values, self.sid))
            return dict(self._check(c, revision+1))
        return self.store._write(save)

    def unlock(self, rid, refused=False):
        """The first Cloud turn did nothing, so nothing ties the chat to Cloud yet. Let the owner fix
        the access and send again, or pick Local, in the same chat.

        An earlier turn that reached the thread may still be running there, so the chat then stays with it. `refused`
        is the exception: the thread itself answered that it has no such project or branch."""
        def save(c):
            row = c.execute("SELECT * FROM cloud_bindings WHERE sid=? AND owner=?", (self.sid, self.owner)).fetchone()
            if not row or not row["locked_at"] or row["effective_target"] != "cloud":
                return False
            earlier = not refused and c.execute(
                "SELECT 1 FROM cloud_runs WHERE binding_id=? AND run_id<>? AND created_at>=? AND remote_id IS NOT NULL",
                (row["binding_id"], rid, row["locked_at"])).fetchone()
            run = c.execute("SELECT status FROM cloud_runs WHERE run_id=? AND binding_id=?",
                            (rid, row["binding_id"])).fetchone()
            if earlier or not run or run["status"] not in ("failed", "canceled"):
                return False
            c.execute("UPDATE cloud_bindings SET locked_at=NULL, revision=revision+1 WHERE sid=?", (self.sid,))
            return True
        return self.store._write(save)

    def confirmed(self, remote):
        """Did a turn of this provider thread certainly start? Until then it may not know the project yet."""
        return bool(remote and self.store._read(
            "SELECT 1 FROM cloud_runs r JOIN cloud_events e USING(run_id) WHERE r.sid=? AND r.remote_id=? "
            "AND e.type='turn' LIMIT 1", (self.sid, remote)))

    def answered(self, remote):
        return bool(remote and self.store._read(
            "SELECT 1 FROM cloud_runs WHERE sid=? AND remote_id=? AND status='completed' LIMIT 1", (self.sid, remote)))

    def accept(self, pick, revision, request_id, *, prompt=None):
        self.get()
        if not isinstance(request_id, str) or not request_id.strip() or len(request_id) > 64:
            raise Conflict("request")

        def save(c):
            row = self._check(c, revision)
            if not row or not row["full_name"] or any(row[k] != pick.get(k) for k in FIELDS):
                raise Conflict("stale")
            previous = c.execute("SELECT * FROM cloud_runs WHERE binding_id=? ORDER BY created_at DESC LIMIT 1",
                                 (row["binding_id"],)).fetchone()
            dup = c.execute("SELECT * FROM cloud_runs WHERE binding_id=? AND request_id=?",
                            (row["binding_id"], request_id)).fetchone()
            if dup:
                return dict(dup, duplicate=True)
            if not row["locked_at"]:
                previous = None  # An unlocked chat starts a new provider thread (see `unlock`).
            if previous and previous["status"] in BUSY:
                # A lost connection or a pending question ends the CLI, not the thread. Codex refuses a second turn by
                # itself while one is active, so the owner may always send the next message there.
                # A Claude session queues it.
                env = row["env_ref"] or ""
                resumable = previous["remote_id"] and (env == "direct" or row["provider"] == "openai-oauth"
                                                       and env.startswith("ui:"))
                if previous["status"] in ACTIVE or not (row["effective_target"] == "local" or resumable):
                    raise Conflict(previous["status"])
            if previous and row["effective_target"] == "cloud" and not previous["remote_id"]:
                # Only an explicit new request after a proven pre-submit failure may start a session.
                if previous["status"] not in ("failed", "canceled") or not c.execute(
                        "SELECT 1 FROM cloud_events WHERE run_id=? AND seq=? AND source='preflight'",
                        (previous["run_id"], previous["last_seq"])).fetchone():
                    raise Conflict("missing_session")
            current = c.execute("SELECT s.*,p.pinned_reasoning,p.pinned_by_owner FROM sessions s LEFT JOIN session_prefs p "
                                "ON p.session_id=s.id WHERE s.id=?", (self.sid,)).fetchone()
            # An assistant's initial model stamp may predate its chat preference. Only a window
            # pin or a locked binding overrides the live route verified before this transaction.
            if not current or current["brain"] != self.brain or not supported_channel(current["channel"]):
                raise Conflict("stale")
            pinned = current["channel"] == "web" or current["pinned_by_owner"] or row["locked_at"]
            if ((pinned and current["pinned_provider"] and current["pinned_provider"] != row["provider"])
                    or (pinned and current["pinned_model"] and current["pinned_model"] != row["model_id"])
                    or row["effective_target"] != "cloud"
                    and (current["pinned_reasoning"] or "") != (row["reasoning"] or "")):
                raise Conflict("stale")
            now = time.time()
            if not row["locked_at"]:
                env = row["env_ref"] or ""
                if row["effective_target"] == "cloud" and env.startswith("ui:"):
                    raise Conflict("stale")  # A draft of the removed setup step. The page selects again.
                if row["provider"] == "anthropic-cli" and row["effective_target"] == "cloud" and env.startswith("env_"):
                    # Keep only a digest after deletion so the same hosted session cannot leak into a new chat.
                    remote = env.partition(":")[2]
                    digest = hashlib.sha256(remote.encode()).hexdigest()
                    if not remote or not c.execute("INSERT OR IGNORE INTO cloud_claims VALUES(?)", (digest,)).rowcount:
                        raise Conflict("unverified")
                c.execute("UPDATE sessions SET pinned_provider=?,pinned_model=? WHERE id=?",
                          (row["provider"], row["model_id"], self.sid))
                c.execute("UPDATE cloud_bindings SET locked_at=? WHERE sid=?", (now, self.sid))
            rid = uuid.uuid4().hex
            # The branch a thread already pushed stays on screen while the next turns run.
            results = previous and row["env_ref"] == "direct"
            kept = [previous and previous[k] for k in ("remote_id", "url")]
            kept += [previous[k] if results else None for k in ("branch", "head_sha", "pr", "ci")]
            c.execute("INSERT INTO cloud_runs(run_id,binding_id,owner,sid,request_id,turn_id,status,created_at,"
                      "updated_at,remote_id,url,branch,head_sha,pr,ci) VALUES(?,?,?,?,?,?,'preparing',?,?,?,?,?,?,?,?)",
                      (rid, row["binding_id"], self.owner, self.sid, request_id, uuid.uuid4().hex, now, now, *kept))
            if row["effective_target"] == "cloud" and prompt is not None:
                self.store._insert_message(c, self.sid, "user", prompt, now, client_msg_id=request_id)
            return dict(c.execute("SELECT * FROM cloud_runs WHERE run_id=?", (rid,)).fetchone())
        return self.store._write(save)

    def reject_local(self, revision, request_id, original):
        """Undo only the initial reservation when no folder was attached or message sent."""
        def save(c):
            row = self._check(c, revision)
            if not row or row["effective_target"] != "local" or not row["locked_at"]:
                raise Conflict("stale")
            removed = c.execute("DELETE FROM cloud_runs WHERE binding_id=? AND request_id=? "
                                "AND status='preparing' AND remote_id IS NULL AND last_seq=0",
                                (row["binding_id"], request_id)).rowcount
            if removed != 1:
                raise Conflict("stale")
            c.execute("UPDATE cloud_bindings SET locked_at=NULL, revision=revision+1 WHERE sid=?", (self.sid,))
            c.execute("UPDATE sessions SET pinned_provider=?,pinned_model=? WHERE id=?",
                      (original.get("pinned_provider"), original.get("pinned_model"), self.sid))
        self.store._write(save)

    def recent(self):
        b = self.get()
        rows = self.store._read("SELECT * FROM cloud_runs WHERE binding_id=? ORDER BY created_at DESC LIMIT 1",
                                (b.get("binding_id"),))
        return dict(rows[0]) if rows else {}

    def record(self, rid, kind, payload, source="provider", **fields):
        if not fields.keys() <= UPDATES:
            raise Conflict("fields")
        data = json.dumps(payload, ensure_ascii=False)
        if len(data) > 65536:
            raise Conflict("size")

        self.get()

        def save(c):
            run = c.execute("SELECT * FROM cloud_runs WHERE sid=? AND owner=? AND run_id=?",
                            (self.sid, self.owner, rid)).fetchone()
            if not run or (run["remote_id"] and fields.get("remote_id", run["remote_id"]) != run["remote_id"]):
                raise Conflict("scope")
            if not run["remote_id"] and fields.get("remote_id"):
                pool = c.execute("SELECT 1 FROM cloud_bindings WHERE binding_id=? "
                                 "AND provider='anthropic-cli' AND env_ref GLOB 'ccpool_*'",
                                 (run["binding_id"],)).fetchone()
                if pool:
                    digest = hashlib.sha256(fields["remote_id"].encode()).hexdigest()
                    if not c.execute("INSERT OR IGNORE INTO cloud_claims VALUES(?)", (digest,)).rowcount:
                        raise Conflict("sessionUsed")
            seq = run["last_seq"]+1
            values = dict(fields, updated_at=time.time(), last_seq=seq)
            c.execute("UPDATE cloud_runs SET " + ",".join(k+"=?" for k in values) + " WHERE run_id=?",
                      (*values.values(), rid))
            c.execute("INSERT INTO cloud_events VALUES(?,?,?,?,?)", (rid, seq, source, kind, data))
            c.execute("DELETE FROM cloud_events WHERE run_id=? AND seq<=? AND type NOT IN "
                      "('turn','steer','effort','progress')", (rid, seq-256))
            if kind == "progress":
                c.execute("DELETE FROM cloud_events WHERE run_id=? AND type='progress' AND seq<="
                          "(SELECT seq FROM cloud_events WHERE run_id=? AND type='progress' "
                          "ORDER BY seq DESC LIMIT 1 OFFSET ?)", (rid, rid, PROGRESS_COUNT))
            return dict(sid=self.sid, run_id=rid, seq=seq, source=source, type=kind, payload=payload)
        return self.store._write(save)

    def note(self, rid, payload):
        """A `steer` event, also after the end of a turn (cloud_extras). It keeps the source of the last event, which
        `accept` asks for."""
        last = self.store._read("SELECT source FROM cloud_events WHERE run_id=? ORDER BY seq DESC LIMIT 1", (rid,))
        return self.record(rid, "steer", payload, source=last[0]["source"] if last else "provider")

    def events(self, rid, after=0):
        self.get()
        rows = self.store._read("SELECT e.* FROM cloud_events e JOIN cloud_runs r USING(run_id) "
                                "WHERE sid=? AND owner=? AND run_id=? AND seq>? ORDER BY seq LIMIT 64",
                                (self.sid, self.owner, rid, after))
        return [dict(r, sid=self.sid, payload=json.loads(r["payload"])) for r in rows]
