"""Offline compaction for the Codex state_5 / thread_history_1 pair.

Work on private copies only. A verified compressed rollback generation must
exist before either replacement. A second rebuild never overwrites it.
See docs/dev/codex-storage.md for the maintenance procedure.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import shutil
import sqlite3
import stat
import sys
import tempfile
import time
import uuid
from contextlib import closing, contextmanager
from pathlib import Path

FILES = ("state_5.sqlite", "thread_history_1.sqlite")
BACKUP = ".javis-codex-rollback"
DAY = 86400


def busy():
    import psutil
    for proc in psutil.process_iter(["name"], ad_value="unknown"):
        name = (proc.info["name"] or "unknown").lower()
        if "codex" in name or name == "unknown":
            return True
    return False


def _check(home, *, offline=False):
    if home.is_symlink() or not home.is_dir():
        raise RuntimeError("Invalid Codex home")
    for name in FILES:
        path = home / name
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise RuntimeError("Unexpected SQLite file")
        if offline and any(os.path.lexists(home / (name + suffix)) for suffix in ("-wal", "-shm", "-journal")):
            raise RuntimeError("SQLite sidecar present. Close Codex cleanly first.")
    if offline and busy():
        raise RuntimeError("Codex is running or its status is unknown")


def _connect(path, write=False):
    # Without WAL or a rollback journal the self-contained snapshot can be
    # opened immutable. A read-only WAL open otherwise creates new sidecars.
    clean = not any(os.path.lexists(str(path) + suffix) for suffix in ("-wal", "-shm", "-journal"))
    mode = "rw" if write else ("ro&immutable=1" if clean else "ro")
    db = sqlite3.connect(path.absolute().as_uri() + "?mode=" + mode, uri=True, timeout=1)
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA foreign_keys=ON")
    return db


def _tables(db):
    return {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def _eligible(home, state, history):
    # Refuse unfamiliar history tables. Extra references in the state DB
    # protect a thread, even if a future version declares a cascading FK.
    if not _tables(history) <= {"_sqlx_migrations", "thread_turns", "thread_items",
                                 "thread_history_projection_state", "thread_realtime_items", "sqlite_sequence"}:
        raise RuntimeError("Unknown history schema")
    if "thread_items" not in _tables(history):
        raise RuntimeError("Missing history table")
    for db in (state, history):
        for name, sql in db.execute("SELECT name, sql FROM sqlite_master WHERE type='trigger'"):
            statement = " ".join(sql.lower().split())
            if db is state and name.startswith("threads_") and statement.startswith(
                    (f"create trigger {name} after insert on threads ", f"create trigger {name} after update of ")):
                continue
            if db is history and statement == (
                    "create trigger thread_realtime_items_projection_cleanup after delete on thread_history_projection_state "
                    "begin delete from thread_realtime_items where thread_id = old.thread_id; end"):
                continue
            raise RuntimeError("Unexpected database triggers")
    protected = set()
    for table in _tables(state) - {"threads", "thread_read_receipts"}:
        if not table.isidentifier():
            raise RuntimeError("Unexpected table name")
        for _, col, *_ in state.execute(f'PRAGMA table_info("{table}")'):
            if col.isidentifier() and (col.endswith("thread_id") or col == "session_id"):
                protected.update(r[0] for r in state.execute(f'SELECT "{col}" FROM "{table}"'))
    protected.update(r[0] for r in state.execute("SELECT attached_thread_parent_id FROM threads "
                                                 "WHERE attached_thread_parent_id IS NOT NULL"))
    if "thread_realtime_items" in _tables(history):
        protected.update(r[0] for r in history.execute("SELECT DISTINCT thread_id FROM thread_realtime_items"))
    done = {r[0] for r in history.execute("SELECT thread_id FROM thread_turns GROUP BY thread_id "
                                         "HAVING min(status IS 'completed')=1")}
    # Require both session trees to be readable, including archives and moved logs.
    def fail(err):
        raise err
    present = set()
    for folder in ("sessions", "archived_sessions"):
        base = home / folder
        if base.is_symlink():
            raise RuntimeError("Linked session directory")
        try:
            base.stat()
        except FileNotFoundError:
            continue
        for root, dirs, files in os.walk(base, onerror=fail):
            if any((Path(root) / d).is_symlink() for d in dirs):
                raise RuntimeError("Linked session directory")
            present.update(f[-42:-6] for f in files if f.startswith("rollout-") and f.endswith(".jsonl"))
    if not present:
        return set()
    cutoff = time.time() - 7 * DAY
    sql = ("SELECT id, rollout_path FROM threads WHERE updated_at < ? AND is_pinned=0 "
           "AND project_id IS NULL AND thread_section_id IS NULL AND attached_thread_parent_id IS NULL "
           "AND source='exec' AND archived=0")
    candidates = set()
    for tid, ref in state.execute(sql, (cutoff,)):
        if tid not in done or tid in present or tid in protected or not ref:
            continue
        path = Path(ref)
        if (not path.is_relative_to(home / "sessions") or ".." in path.parts
                or not path.name.startswith("rollout-") or not path.name.endswith("-" + tid + ".jsonl")
                or str(uuid.UUID(tid)) != tid):
            continue
        try:
            path.lstat()
        except FileNotFoundError:
            candidates.add(tid)
    return candidates


def _plan(home):
    _check(home)
    with closing(_connect(home / FILES[0])) as state, closing(_connect(home / FILES[1])) as history:
        return _eligible(home, state, history)


def inspect_home(home):
    return {"eligible": len(_plan(home)), "backup": (home / BACKUP).exists()}


def _hash(path, packed=False):
    with (gzip.open if packed else open)(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _compact(path, keys, state):
    with closing(_connect(path, write=True)) as db:
        journal = db.execute("PRAGMA journal_mode").fetchone()[0]
        if db.execute("PRAGMA journal_mode=DELETE").fetchone()[0] != "delete":
            raise RuntimeError("Cannot isolate SQLite journal")
        db.execute("CREATE TEMP TABLE gone(id TEXT PRIMARY KEY)")
        db.executemany("INSERT INTO gone VALUES(?)", ((k,) for k in keys))
        tables = {"threads"} if state else _tables(db) & {
            "thread_history_projection_state", "thread_items", "thread_turns"}
        if state and "thread_read_receipts" in _tables(db):
            db.execute("DELETE FROM thread_read_receipts WHERE thread_id IN (SELECT id FROM gone)")
        for table in sorted(tables):
            col = "id" if state else "thread_id"
            count = db.execute(f"DELETE FROM {table} WHERE {col} IN (SELECT id FROM gone)").rowcount
            if state and count != len(keys):
                raise RuntimeError("State changed")
        db.commit()
        db.execute("VACUUM")
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)] or db.execute("PRAGMA foreign_key_check").fetchone():
            raise RuntimeError("Invalid compacted database")
        if journal == "wal" and db.execute("PRAGMA journal_mode=WAL").fetchone()[0] != "wal":
            raise RuntimeError("Could not retain WAL mode")


@contextmanager
def _maintenance(home):
    _check(home, offline=True)
    lock = home / ".javis-codex-maintenance"
    lock.mkdir(mode=0o700)
    try:
        with tempfile.TemporaryDirectory(dir=home, prefix=".javis-stage-") as stage:
            yield Path(stage)
    finally:
        lock.rmdir()


def _switch(home, stage, expected, target):
    for name in FILES:
        if _hash(home / name) != expected[name] or _hash(stage / name) != target[name]:
            raise RuntimeError("Database changed or checksum mismatch")
    _check(home, offline=True)
    # Only the first replacement needs undo if the second fails. A hard
    # link left by a power cut would prevent a subsequent restore.
    first, second = FILES
    undo = stage / "undo"
    shutil.copyfile(home / first, undo)
    if _hash(undo) != expected[first]:
        raise RuntimeError("Original changed while preparing rollback")
    undo.chmod(0o600)
    _check(home, offline=True)
    os.replace(stage / first, home / first)
    try:
        os.replace(stage / second, home / second)
    except BaseException:
        os.replace(undo, home / first)
        raise


def rebuild(home):
    with _maintenance(home) as stage:
        backup = home / BACKUP
        if os.path.lexists(backup):
            raise RuntimeError("Keep or export the existing rollback generation first")
        before = sum((home / f).stat().st_size for f in FILES)
        if shutil.disk_usage(home).free < 3 * before + 64_000_000:
            raise RuntimeError("Insufficient space for verified rebuild")
        original = {f: _hash(home / f) for f in FILES}
        keys = _plan(home)
        if not keys:
            return {"removed": 0}
        archive = stage / "rollback"
        archive.mkdir(mode=0o700)
        for name in FILES:
            src = home / name
            dest = stage / name
            shutil.copyfile(src, dest)
            dest.chmod(0o600)
            packed = archive / (name + ".gz")
            with dest.open("rb") as reader, gzip.open(packed, "wb", compresslevel=1) as writer:
                shutil.copyfileobj(reader, writer)
            if _hash(packed, True) != original[name]:
                raise RuntimeError("Backup validation failed")
            _compact(dest, keys, name == FILES[0])
        after = sum((stage / f).stat().st_size for f in FILES)
        if after + sum(f.stat().st_size for f in archive.iterdir()) >= before:
            return {"removed": 0}
        compact = {f: _hash(stage / f) for f in FILES}
        (archive / "manifest.json").write_text(json.dumps({"before": original, "after": compact}), encoding="utf8")
        for path in archive.iterdir():
            with path.open("rb") as f:
                os.fsync(f.fileno())
        if keys != _plan(home):
            raise RuntimeError("Session inventory changed")
        archive.rename(backup)
        if os.name != "nt":
            for folder in (backup, home):
                fd = os.open(folder, os.O_RDONLY)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
        _switch(home, stage, original, compact)
        return {"removed": len(keys), "before": before, "after": after,
                "backup_bytes": sum(f.stat().st_size for f in backup.iterdir())}


def restore(home):
    with _maintenance(home) as stage:
        archive = home / BACKUP
        if archive.is_symlink() or any(p.is_symlink() for p in archive.iterdir()):
            raise RuntimeError("Unsafe backup path")
        hashes = json.loads((archive / "manifest.json").read_text(encoding="utf8"))
        current = {f: _hash(home / f) for f in FILES}
        for name in FILES:
            if current[name] not in (hashes["after"][name], hashes["before"][name]):
                raise RuntimeError("Refusing to overwrite newer data")
            with gzip.open(archive / (name + ".gz"), "rb") as reader, (stage / name).open("xb") as writer:
                shutil.copyfileobj(reader, writer)
            (stage / name).chmod(0o600)
        _switch(home, stage, current, hashes["before"])
        return {"restored": True}


def maintenance(homes, *, startup=False):
    """Daily inspection only. An opted-in rebuild runs before any Javis jobs start."""
    import ai_storage
    cap = ai_storage.limit("CODEX_DB", 2000)
    results = []
    for number, home in enumerate(homes, 1):
        try:
            if not cap or not all((home / f).is_file() for f in FILES):
                continue
            if sum((home / f).stat().st_size for f in FILES) <= cap:
                continue
            if (home / BACKUP).exists():
                result = {"backup": True}
            elif startup and os.getenv("JAVIS_CODEX_REBUILD") == "1":
                result = rebuild(home)
            else:
                result = inspect_home(home)
        except (ValueError, OSError, sqlite3.Error, RuntimeError) as exc:
            result = {"skipped": str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__}
        results.append({"account": number, **result})
        print(f"[codex storage] account {number}: {result}", file=sys.stderr)
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("home", type=Path)
    parser.add_argument("action", choices=("inspect", "rebuild", "restore"), nargs="?", default="inspect")
    args = parser.parse_args()
    print({"inspect": inspect_home, "rebuild": rebuild, "restore": restore}[args.action](args.home.absolute()))
