"""The customer inbox of ONE brain, for scripts of a coworker or a background job (2026-12-24).

The inbox (conversations.py) keeps the chats of every brain in one database, so the wall between brains closes it
(brain_wall.py). Scripts that brains already had, a follow-up job that looks for customers nobody answered for instance, open
that file directly and stopped with "unable to open database file".

They get a copy that holds their own brain's chats and nothing else, a plain SQLite file with the same tables. Only the owner
adds to it: a brain opened together with its chats (`brain_wall.set_chats`) is in the copies of the others too.

    <state folder>/brain-inbox/<id of the brain>/inbox-<random>.sqlite3

- The wall lets a process read the folder of its own brain and closes the others, so nobody has to be told which brain is
  asking: a process that asks for another brain's copy gets a path it cannot open.
- A copy is made when a script first asks, and brought up to date every time one asks again. `inbox_changes`, the log the live
  inbox keeps by triggers, names the chats that changed, so this costs milliseconds.
- It is in WAL mode, as the inbox itself is: a script in the middle of reading does not hold up the update, and the update does
  not hold up a script. This server keeps it open, because a program that may only read cannot open a WAL database nobody
  else has open.
- Python scripts need no change: brain_lib/javis_inbox.py answers `sqlite3.connect(<the inbox>)` with the copy. Anything else
  asks with POST /hub/inbox-copy, as the variable JAVIS_BRAIN_INBOX says, and opens the path in the answer for reading.

A chatbot that talks to customers gets none: what one customer wrote is not for the next one (`brain_wall._for_a_customer`).
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import secrets
import shutil
import sqlite3
import sys
import threading
import time
from pathlib import Path

FOLDER = "brain-inbox"
KEEP_S = 86400.0              # a copy nobody asked for this long is removed; the next script gets a new one
REBUILD_OVER = 20_000         # more messages than this in the changed chats: a new copy is quicker than the changes
PEOPLE_EVERY_S = 60.0         # how often all customers are compared (see `_people`)
_TABLES = ("channel_accounts", "customers", "conversations", "messages", "conversation_tags", "inbox_tags")

_guard = threading.Lock()
_locks: dict = {}
_copies: dict = {}            # real path of a brain -> its Copy. One left by an earlier run of this server is never used.
_homes: set = set()           # brains the wall was put around, also one the owner keeps outside the folder of brains


class Copy:
    def __init__(self, path: Path, db: sqlite3.Connection):
        self.path, self.db = path, db
        self.asked = time.time()
        self.people_at = time.monotonic()

    def close(self) -> None:
        with contextlib.suppress(sqlite3.Error):
            self.db.close()


def _state() -> Path:
    from config import STATE_DIR
    return Path(os.path.realpath(STATE_DIR))


def _name(home) -> str:
    return hashlib.sha256(os.fsencode(os.path.normcase(os.path.realpath(str(home))))).hexdigest()[:16]


def folder(home) -> Path:
    return _state() / FOLDER / _name(home)


def ready(home) -> Path:
    """The folder of this brain, made when it is not there: the wall opens it by what is on the disk at the start."""
    d = folder(home)
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    _homes.add(os.path.realpath(str(home)))
    return d


def brains() -> set:
    """Real paths of every brain, those kept outside the folder of brains too."""
    import brain_ident
    import brain_wall
    return set(brain_wall.brains()) | {os.path.realpath(brain_ident.default_dir())} | {h for h in list(_homes) if os.path.isdir(h)}


def _there() -> list:
    try:
        return sorted(e.name for e in os.scandir(_state() / FOLDER))
    except OSError:
        return []


def others(home) -> list:
    """The folders of every other brain, also those not made yet: one made a moment later must not be found open."""
    names = set(_there()) | {_name(b) for b in brains()}
    return [str(_state() / FOLDER / n) for n in sorted(names - {_name(home)})]


def owner_files() -> list:
    """The files that say which channel belongs to which brain (`channel_accounts.brain_owners`). Work behind the wall may read
    them and not write them: it would name itself the owner of another brain's channels and be given their chats."""
    import channel_accounts
    import chatbot_store
    import default_brain
    return [os.path.realpath(p) for p in (channel_accounts.STORE_PATH, chatbot_store.STORE_PATH,
                                          default_brain.pointer_path(default_brain.brains_dir_from_env()))]


def source() -> Path:
    import conversations
    return Path(conversations.DB_PATH)


def settings(home) -> dict:
    """What a script needs to know (JAVIS_BRAIN_INBOX). No secret: the wall decides what can be opened."""
    import mcp_hub
    return {"db": os.path.realpath(source()), "brain": os.path.realpath(str(home)),
            "url": f"http://127.0.0.1:{mcp_hub.hub_port()}/hub/inbox-copy"}


# ---- the copy ---------------------------------------------------------------------------------------------------------
def _rows(db, sql: str, args=()) -> list:
    return db.execute(sql, args).fetchall()


@contextlib.contextmanager
def _inbox(db, home: str):
    """One look at the inbox, as `src`: a single moment of it for everything inside. The accounts of the brain, and of those
    whose chats the owner opened to it, are in `mine`, asked anew each time: a channel that moved to another brain takes its
    chats along at once, and a brain that is closed again is gone from the next copy."""
    import brain_wall
    import channel_accounts
    keys = sorted({k for b in (home, *brain_wall.chats_open_to(home)) for k in channel_accounts.keys_of_brain(f"path:{b}")})
    db.execute("ATTACH ? AS src", (Path(os.path.realpath(source())).as_uri() + "?mode=ro",))
    try:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TEMP TABLE IF NOT EXISTS mine(k TEXT PRIMARY KEY)")
        db.execute("DELETE FROM mine")
        db.executemany("INSERT INTO mine VALUES(?)", [(k,) for k in keys])
        shape = dict(_rows(db, f"SELECT name, sql FROM src.sqlite_master WHERE tbl_name IN ({','.join('?' * len(_TABLES))})"
                               " AND type IN ('table','index') AND sql IS NOT NULL ORDER BY type DESC, name", _TABLES))
        state = hashlib.sha256(json.dumps([keys, shape], sort_keys=True).encode("utf-8")).hexdigest()
        yield _rows(db, "SELECT COALESCE(MAX(rev), 0) FROM src.inbox_changes")[0][0], state, shape
        if db.in_transaction:
            db.execute("COMMIT")
    finally:
        if db.in_transaction:
            db.execute("ROLLBACK")
        db.execute("DETACH src")


def _note(db, rev: int, state: str) -> None:
    db.execute("INSERT OR REPLACE INTO main.javis_copy(id, rev, state) VALUES(1, ?, ?)", (rev, state))


def _cards(db) -> None:
    """Accounts, and only the labels in use here: the list of labels is shared, and a name may say something about another
    brain's customers."""
    db.execute("DELETE FROM main.channel_accounts")
    db.execute("INSERT INTO main.channel_accounts SELECT * FROM src.channel_accounts WHERE id IN mine")
    db.execute("DELETE FROM main.inbox_tags")
    db.execute("INSERT INTO main.inbox_tags SELECT * FROM src.inbox_tags"
               " WHERE id IN (SELECT tag_id FROM main.conversation_tags)")


def _people(db) -> None:
    """Every customer of the brain. The log names chats, and the members of a group have none of their own, so what changes
    about them alone is only found by comparing."""
    db.execute("INSERT OR REPLACE INTO main.customers SELECT * FROM src.customers WHERE channel_account_id IN mine"
               " EXCEPT SELECT * FROM main.customers")
    db.execute("DELETE FROM main.customers WHERE id NOT IN (SELECT id FROM src.customers WHERE channel_account_id IN mine)")


def _build(home: str) -> Copy:
    d = ready(home)
    path = d / f"inbox-{secrets.token_hex(4)}.sqlite3"
    os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    db = sqlite3.connect(path.as_uri(), timeout=5, isolation_level=None, uri=True, check_same_thread=False)
    try:
        db.execute("PRAGMA temp_store=MEMORY")
        db.execute("PRAGMA synchronous=OFF")
        db.execute("PRAGMA main.journal_mode=OFF")     # half a copy is thrown away
        with _inbox(db, home) as (rev, state, shape):
            tables = [sql for sql in shape.values() if sql.lstrip().upper().startswith("CREATE TABLE")]
            for sql in tables:
                db.execute(sql)
            db.execute("CREATE TABLE main.javis_copy(id INTEGER PRIMARY KEY, rev INTEGER, state TEXT)")
            db.execute("INSERT INTO main.customers SELECT * FROM src.customers WHERE channel_account_id IN mine")
            db.execute("INSERT INTO main.conversations SELECT * FROM src.conversations WHERE channel_account_id IN mine")
            for t in ("messages", "conversation_tags"):
                db.execute(f"INSERT INTO main.{t} SELECT * FROM src.{t}"
                           " WHERE conversation_id IN (SELECT id FROM main.conversations)")
            _cards(db)
            for sql in shape.values():
                if sql not in tables:
                    db.execute(sql)
        db.execute("PRAGMA main.journal_mode=WAL")
        _note(db, rev, state)                          # the first write in WAL mode, so its files are there for the scripts
        return Copy(path, db)
    except BaseException:
        db.close()
        _drop(path)
        raise


def _update(home: str, c: Copy) -> bool:
    """Bring the copy up to date. False when it has to be made again: another set of accounts, a table that changed with an
    update of Javis, an inbox put back from a backup, very many changes, or a copy that does not add up."""
    db = c.db
    with _inbox(db, home) as (top, state, _):
        was, had = _rows(db, "SELECT rev, state FROM main.javis_copy")[0]
        compare = time.monotonic() - c.people_at >= PEOPLE_EVERY_S
        if had != state or top < was:
            db.execute("ROLLBACK")
            return False
        if compare:
            _people(db)
        if top != was:
            db.execute("DROP TABLE IF EXISTS temp.changed")
            db.execute("CREATE TEMP TABLE changed AS SELECT conversation_id AS id FROM src.inbox_changes WHERE rev>?", (was,))
            many = _rows(db, "SELECT COUNT(*) FROM (SELECT 1 FROM src.messages WHERE conversation_id IN changed LIMIT ?)",
                         (REBUILD_OVER + 1,))[0][0] > REBUILD_OVER
            if many:
                db.execute("ROLLBACK")
                return False
            _changes(db)
            count = "SELECT COUNT(*) FROM {}.conversations WHERE channel_account_id IN mine"
            if _rows(db, count.format("main")) != _rows(db, count.format("src")):
                db.execute("ROLLBACK")
                return False
            _note(db, top, state)
    if compare:
        c.people_at = time.monotonic()
    return True


def _changes(db) -> None:
    for t in ("messages", "conversation_tags"):
        db.execute(f"DELETE FROM main.{t} WHERE conversation_id IN changed")
    db.execute("DELETE FROM main.conversations WHERE id IN changed")
    db.execute("INSERT INTO main.conversations SELECT * FROM src.conversations WHERE id IN changed AND channel_account_id IN mine")
    for t in ("messages", "conversation_tags"):
        db.execute(f"INSERT INTO main.{t} SELECT * FROM src.{t} WHERE conversation_id IN changed"
                   " AND conversation_id IN (SELECT id FROM main.conversations)")
    # The customer of each changed chat, and everyone new: a group has more people than its chat names.
    db.execute("INSERT OR REPLACE INTO main.customers SELECT * FROM src.customers WHERE channel_account_id IN mine"
               " AND (id IN (SELECT customer_id FROM main.conversations WHERE id IN changed)"
               " OR id > (SELECT COALESCE(MAX(id), 0) FROM main.customers))")
    _cards(db)


def refresh(home) -> Path:
    """The copy of this brain, as the inbox is now. Blocking: call it from a worker thread."""
    home = os.path.realpath(str(home))
    if not source().is_file():
        raise FileNotFoundError("this Javis has no inbox yet")
    import conversations
    conversations.change_rev()               # opened by this version once: its tables and its log are there
    with _lock(home):
        c = _copies.get(home)
        if c and c.path.is_file():
            try:
                if _update(home, c):
                    c.asked = time.time()
                    return c.path
            except (sqlite3.Error, IndexError) as e:         # IndexError: the row that says what it holds is gone
                print(f"[brain inbox] {c.path.parent.name}: {type(e).__name__}: {e}; making it again", file=sys.stderr)
        new = _copies[home] = _build(home)
        # The one before stays a while: a script may have been given its path a moment ago.
        _clean(new.path.parent, (new.path.name, c.path.name) if c else (new.path.name,))
        if c:
            c.close()
        return new.path


def drop_copies() -> None:
    """Remove every copy now: a brain whose chats were in them is closed again. The next script that asks gets a new one."""
    for home in brains() | set(_copies):         # also one that is being made just now: its lock is waited for
        with _lock(home):
            c = _copies.pop(home, None)
            if c:
                c.close()
            _clean(folder(home))


# ---- housekeeping -----------------------------------------------------------------------------------------------------
def _lock(home: str) -> threading.Lock:
    with _guard:
        return _locks.setdefault(home, threading.Lock())


def _drop(path: Path) -> None:
    for side in ("", "-journal", "-wal", "-shm"):
        with contextlib.suppress(OSError):
            os.unlink(str(path) + side)


def _clean(d: Path, keep=()) -> int:
    """Remove the files of a brain's folder but those of the copies `keep`: older ones, and what a stopped server left."""
    gone = 0
    with contextlib.suppress(OSError):
        for f in list(os.scandir(d)):
            if not any(f.name.startswith(k) for k in keep):
                with contextlib.suppress(OSError):
                    os.unlink(f.path)
                    gone += 1
    return gone


def prune(max_age: float = KEEP_S) -> int:
    """Remove copies nobody asked for lately, and the folders of brains that are gone. The folder of a brain that is still
    here stays, empty: a running process was let into that very folder."""
    import brain_wall
    if not brain_wall.brains():              # the folder of brains cannot be read now: that says nothing about any brain
        return 0
    here, gone = {_name(b): b for b in brains()}, 0
    for n in _there():
        home = here.get(n)
        if home is None:
            for h in [h for h in list(_copies) if _name(h) == n]:
                _copies.pop(h).close()
            shutil.rmtree(_state() / FOLDER / n, ignore_errors=True)
            gone += 1
            continue
        with _lock(home):
            c = _copies.get(home)
            if c and time.time() - c.asked <= max_age:
                _clean(c.path.parent, (c.path.name,))
                continue
            if c:
                _copies.pop(home).close()
            gone += bool(_clean(_state() / FOLDER / n))
    return gone
