"""The customer inbox of ONE brain, for scripts of a coworker or a background job (2026-12-24).

The inbox (conversations.py) keeps the chats of every brain in one database, so the wall between brains closes it
(brain_wall.py). Scripts that brains already had, a follow-up job that looks for customers nobody answered for instance, open
that file directly and stopped with "unable to open database file".

They get a copy that holds their own brain's chats and nothing else, a plain SQLite file with the same tables:

    <state folder>/brain-inbox/<id of the brain>/inbox.sqlite3

- The wall lets a process read the folder of its own brain and closes the others, so nobody has to be told which brain is
  asking: a process that asks for another brain's copy gets a path it cannot open.
- A copy is made when a script first asks, and brought up to date every time one asks again. `inbox_changes`, the log the live
  inbox keeps by triggers, names the chats that changed, so this costs milliseconds.
- Python scripts need no change: brain_lib/javis_inbox.py answers `sqlite3.connect(<the inbox>)` with the copy. Anything else can
  read `copy` from the variable JAVIS_BRAIN_INBOX and ask with POST /hub/inbox-copy.

A chatbot that talks to customers gets none: what one customer wrote is not for the next one (`brain_wall._for_a_customer`).
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import threading
import time
from pathlib import Path

FOLDER = "brain-inbox"
FILE = "inbox.sqlite3"
KEEP_S = 86400.0              # a copy nobody asked for this long is removed; the next script gets a new one
REBUILD_OVER = 5000           # more changed chats than this: a new copy is quicker than the changes
_KEYS_FOR_S = 30.0            # which accounts belong to a brain is looked up again after this
_TABLES = ("channel_accounts", "customers", "conversations", "messages", "conversation_tags", "inbox_tags")

_locks: dict = {}
_guard = threading.Lock()
_mine: dict = {}              # real path of a brain -> (when, its account keys)
_made: set = set()            # copies this server made itself: one left by a crash is never trusted


def _state() -> Path:
    from config import STATE_DIR
    return Path(os.path.realpath(STATE_DIR))


def _name(home) -> str:
    return hashlib.sha256(os.path.normcase(os.path.realpath(str(home))).encode("utf-8")).hexdigest()[:16]


def folder(home) -> Path:
    return _state() / FOLDER / _name(home)


def ready(home) -> Path:
    """The folder of this brain, made when it is not there: the wall opens it by what is on the disk at the start."""
    d = folder(home)
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    return d


def brains() -> set:
    """Real paths of every brain, a default one kept outside the folder of brains too."""
    import brain_ident
    import brain_wall
    return set(brain_wall.brains()) | {os.path.realpath(brain_ident.default_dir())}


def _there() -> list:
    try:
        return sorted(e.name for e in os.scandir(_state() / FOLDER))
    except OSError:
        return []


def others(home) -> list:
    """The folders of every other brain, also those not made yet: one made a moment later must not be found open."""
    names = set(_there()) | {_name(b) for b in brains()}
    return [str(_state() / FOLDER / n) for n in sorted(names - {_name(home)})]


def source() -> Path:
    import conversations
    return Path(conversations.DB_PATH)


def settings(home) -> dict:
    """What a script needs to know (JAVIS_BRAIN_INBOX). No secret: the wall decides what can be opened."""
    import mcp_hub
    return {"db": os.path.realpath(source()), "copy": str(folder(home) / FILE), "brain": os.path.realpath(str(home)),
            "url": f"http://127.0.0.1:{mcp_hub.hub_port()}/hub/inbox-copy"}


def _accounts(home: str) -> list:
    import channel_accounts
    at, keys = _mine.get(home, (0.0, None))
    if keys is None or time.monotonic() - at > _KEYS_FOR_S:
        keys = channel_accounts.keys_of_brain(f"path:{home}")
        _mine[home] = (time.monotonic(), keys)
    return keys


# ---- the copy ---------------------------------------------------------------------------------------------------------
def _open(path: Path, keys: list) -> sqlite3.Connection:
    db = sqlite3.connect(path.as_uri() + "?mode=rwc", timeout=5, isolation_level=None, uri=True)
    try:
        db.execute("PRAGMA temp_store=MEMORY")
        # Made again after a crash (`_made`), so nothing to protect, and no journal file is left next to it.
        db.execute("PRAGMA main.journal_mode=MEMORY")
        db.execute("PRAGMA synchronous=OFF")
        db.execute("ATTACH ? AS src", (Path(os.path.realpath(source())).as_uri() + "?mode=ro",))
        db.execute("CREATE TEMP TABLE mine(k TEXT PRIMARY KEY)")
        db.executemany("INSERT INTO mine VALUES(?)", [(k,) for k in keys])
    except BaseException:
        db.close()
        raise
    return db


def _shape(db) -> dict:
    """{name: CREATE statement} of the tables and indexes to copy, as the inbox has them now."""
    marks = ",".join("?" * len(_TABLES))
    return {r[0]: r[1] for r in db.execute(
        f"SELECT name, sql FROM src.sqlite_master WHERE tbl_name IN ({marks}) AND type IN ('table','index')"
        " AND sql IS NOT NULL ORDER BY type DESC, name", _TABLES)}


def _state_of(db, keys, shape) -> str:
    return hashlib.sha256(json.dumps([keys, shape], sort_keys=True).encode("utf-8")).hexdigest()


def _top(db) -> int:
    return int(db.execute("SELECT COALESCE(MAX(rev), 0) FROM src.inbox_changes").fetchone()[0])


def _note(db, rev: int, state: str) -> None:
    db.execute("INSERT OR REPLACE INTO javis_copy(id, rev, state) VALUES(1, ?, ?)", (rev, state))


def _tags(db) -> None:
    """Only the labels in use here: the list is shared, and its names may say something about another brain's customers."""
    db.execute("DELETE FROM main.inbox_tags")
    db.execute("INSERT INTO main.inbox_tags SELECT * FROM src.inbox_tags"
               " WHERE id IN (SELECT tag_id FROM main.conversation_tags)")


def _cards(db) -> None:
    db.execute("DELETE FROM main.channel_accounts")
    db.execute("INSERT INTO main.channel_accounts SELECT * FROM src.channel_accounts WHERE id IN mine")


def _build(path: Path, keys: list) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    _drop(tmp)
    try:
        with contextlib.closing(_open(tmp, keys)) as db:
            os.chmod(tmp, 0o600)
            db.execute("BEGIN")
            shape, rev = _shape(db), _top(db)               # the first read holds one moment of the inbox for all below
            for sql in (s for s in shape.values() if s.lstrip().upper().startswith("CREATE TABLE")):
                db.execute(sql)
            db.execute("CREATE TABLE javis_copy(id INTEGER PRIMARY KEY, rev INTEGER, state TEXT)")
            _cards(db)
            db.execute("INSERT INTO main.customers SELECT * FROM src.customers WHERE channel_account_id IN mine")
            db.execute("INSERT INTO main.conversations SELECT * FROM src.conversations WHERE channel_account_id IN mine")
            for t in ("messages", "conversation_tags"):
                db.execute(f"INSERT INTO main.{t} SELECT * FROM src.{t}"
                           " WHERE conversation_id IN (SELECT id FROM main.conversations)")
            _tags(db)
            for sql in (s for s in shape.values() if not s.lstrip().upper().startswith("CREATE TABLE")):
                db.execute(sql)
            _note(db, rev, _state_of(db, keys, shape))
            db.execute("COMMIT")
        os.replace(tmp, path)
    finally:
        _drop(tmp)


def _update(path: Path, keys: list) -> bool:
    """Bring the copy up to date. False when it has to be made again: another set of accounts, a table that changed with an
    update of Javis, an inbox put back from a backup, or a copy that does not add up."""
    with contextlib.closing(_open(path, keys)) as db:
        db.execute("BEGIN IMMEDIATE")
        rev, state = db.execute("SELECT rev, state FROM main.javis_copy").fetchone()
        top = _top(db)
        if state != _state_of(db, keys, _shape(db)) or top < rev:
            return False
        if top == rev:
            return True
        db.execute("CREATE TEMP TABLE changed AS SELECT conversation_id AS id FROM src.inbox_changes WHERE rev>?", (rev,))
        if db.execute("SELECT COUNT(*) FROM changed").fetchone()[0] > REBUILD_OVER:
            return False
        for t in ("messages", "conversation_tags"):
            db.execute(f"DELETE FROM main.{t} WHERE conversation_id IN (SELECT id FROM changed)")
        db.execute("DELETE FROM main.conversations WHERE id IN (SELECT id FROM changed)")
        db.execute("INSERT INTO main.conversations SELECT * FROM src.conversations"
                   " WHERE id IN (SELECT id FROM changed) AND channel_account_id IN mine")
        for t in ("messages", "conversation_tags"):
            db.execute(f"INSERT INTO main.{t} SELECT * FROM src.{t} WHERE conversation_id IN"
                       " (SELECT id FROM main.conversations WHERE id IN (SELECT id FROM changed))")
        db.execute("INSERT OR REPLACE INTO main.customers SELECT * FROM src.customers WHERE channel_account_id IN mine"
                   " AND id IN (SELECT customer_id FROM main.conversations WHERE id IN (SELECT id FROM changed))")
        if db.execute("SELECT 1 FROM changed WHERE id<>0 AND id NOT IN (SELECT id FROM src.conversations) LIMIT 1").fetchone():
            db.execute("DELETE FROM main.customers WHERE id NOT IN (SELECT id FROM src.customers)")     # a chat was deleted
        _cards(db)
        _tags(db)
        count = "SELECT COUNT(*) FROM {}.conversations WHERE channel_account_id IN mine"
        if db.execute(count.format("main")).fetchone()[0] != db.execute(count.format("src")).fetchone()[0]:
            return False
        _note(db, top, state)
        db.execute("COMMIT")
        return True


def refresh(home) -> Path:
    """The copy of this brain, as the inbox is now. Blocking: call it from a worker thread."""
    home = os.path.realpath(str(home))
    if not source().is_file():
        raise FileNotFoundError("this Javis has no inbox yet")
    import conversations
    conversations.change_rev()               # opened by this version once: its tables and its log are there
    with _guard:
        lock = _locks.setdefault(home, threading.Lock())
    with lock:
        keys, path = _accounts(home), ready(home) / FILE
        if str(path) in _made and path.is_file():
            try:
                if _update(path, keys):
                    os.utime(path)
                    return path
            except (sqlite3.Error, TypeError) as e:          # TypeError: the row that says what it holds is gone
                print(f"[brain inbox] {path.parent.name}: {type(e).__name__}: {e}; making it again", file=sys.stderr)
        _build(path, keys)
        _made.add(str(path))
        return path


# ---- housekeeping -----------------------------------------------------------------------------------------------------
def _drop(path: Path) -> None:
    with contextlib.suppress(OSError):
        path.unlink()


def prune(max_age: float = KEEP_S) -> int:
    """Remove copies nobody asked for lately, and the folders of brains that are gone. The folder of a brain that is still
    here stays, empty: a running process was let into that very folder."""
    here, gone = {_name(p) for p in brains()}, 0
    for d in (_state() / FOLDER / n for n in _there()):
        if d.name not in here:
            shutil.rmtree(d, ignore_errors=True)
            gone += 1
            continue
        with contextlib.suppress(OSError):
            if time.time() - (d / FILE).stat().st_mtime > max_age:
                _drop(d / FILE)
                gone += 1
    return gone
