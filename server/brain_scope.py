"""Which folders count as a brain: record every folder outside the list, and refuse it to anyone but the owner.

A brain is a folder directly under BRAINS_DIR. Javis has also accepted any existing folder as a brain: the chat
resolver (`main._brain_root`) and the connection hub's vault header (`mcp_hub.resolve_vault`) both take an absolute
path. With one account that is a convenience. With several accounts it is a way around per-brain permissions, because
a permission can only be granted on a brain that has a name in the list.

Step 1 (B2) records every time a folder outside the list is used as a brain, so a lock can be decided on what
installs really do (a pinned folder, a brain kept on another drive, a path a client sends) instead of on a guess.

Step 2 (B3, 2026-12-14) locks it for every account but the owner: `usable` says no to a folder outside the list when
another account is acting, and the chat resolver and the hub's vault header follow it. The owner keeps using any
folder, still recorded, so an install with one owner behaves exactly as before. Pinned working folders of the Coding
page are not brains and are not touched.

An entry of BRAINS_DIR that is a link to a folder kept elsewhere is a brain of the list: the owner put it there.

The record is STATE_DIR/brain_outside.jsonl, one JSON line per folder and entry point, written the first time this
process sees the pair: {"ts", "path", "where", "user"}. It holds paths only, never file contents. One background thread
writes it, so a request on the event loop never waits on the disk, and the file is trimmed by an atomic replace.
"""
import json
import os
import queue
import sys
import threading
import time
from pathlib import Path

LOG_NAME = "brain_outside.jsonl"
MAX_BYTES = 256 * 1024      # past this the older half of the file is dropped
_MAX_KEPT = 512             # answers and sightings remembered per process

_lock = threading.Lock()
_listed: dict = {}          # (folder as given, brains dir) -> (in the list, resolved folder)
_seen: set = set()          # (resolved folder, where) already written by this process
_pending: "queue.Queue" = queue.Queue()   # lines waiting for the writer thread
_writer = None              # the one thread that writes the record, started on the first line


def _resolved(path) -> Path:
    p = Path(str(path)).expanduser()
    try:
        return p.resolve()
    except (OSError, RuntimeError, ValueError):
        return p


def _entry_of(folder, base: Path) -> bool:
    """True when `folder`, read as written, names an entry directly in the resolved brains folder `base`. An entry may
    be a link to a folder kept elsewhere (the owner put it there), so the entry itself is not followed, only the folder
    it sits in. A path that climbs with ".." is left to the resolved check: through a linked brain, "list/link/../x"
    reads as "list/x" but is not."""
    raw = Path(str(folder)).expanduser()
    if ".." in raw.parts:
        return False
    p = Path(os.path.abspath(raw))
    return not p.name.startswith(".") and _resolved(p.parent) == base


def _placed(folder, brains_dir) -> tuple:
    """(is a brain of the list, resolved folder). Resolving walks the disk, so the answer is kept per folder."""
    key = (str(folder), str(brains_dir))
    hit = _listed.get(key)
    if hit is not None:
        return hit
    p, base = _resolved(folder), _resolved(brains_dir)
    inside = p.parent == base and not p.name.startswith(".")
    if not inside:
        inside = _entry_of(folder, base)
    answer = (inside, str(p))
    with _lock:
        if len(_listed) >= _MAX_KEPT:
            _listed.clear()
        _listed[key] = answer
    return answer


def listed(folder, brains_dir) -> bool:
    """True when `folder` is a brain of the list: a visible folder directly under `brains_dir`, or a link there."""
    return _placed(folder, brains_dir)[0]


def usable(folder, brains_dir, account: str) -> bool:
    """May `account` use `folder` as a brain? The owner ("") may use any folder; any other account (NO_ACCOUNT too)
    only a brain of the list. A folder that cannot be read is refused to another account, never let through."""
    if not account:
        return True
    try:
        return _placed(folder, brains_dir)[0]
    except Exception:  # noqa: BLE001 - when in doubt, another account gets no folder
        return False


def forget() -> None:
    """Brains were created, deleted or moved: decide again. Sightings already written stay written."""
    with _lock:
        _listed.clear()


def _log_path() -> Path:
    import config
    return Path(config.STATE_DIR) / LOG_NAME


def _append(line: dict) -> None:
    """Write one line. Only the writer thread calls this, so a rotation never races another write."""
    path = _log_path()
    try:
        if path.exists() and path.stat().st_size > MAX_BYTES:
            rows = path.read_text(encoding="utf-8", errors="replace").splitlines()
            kept_rows = "\n".join(rows[len(rows) // 2:]) + "\n"
            from private_files import staged_bytes
            with staged_bytes(path, kept_rows.encode("utf-8")) as tmp:
                os.replace(tmp, path)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
    except OSError as e:
        print(f"[brain scope] cannot write {LOG_NAME}: {e}", file=sys.stderr)


def _write_loop() -> None:
    while True:
        line = _pending.get()
        try:
            _append(line)
        except Exception as e:  # noqa: BLE001 - the writer must outlive one bad line
            print(f"[brain scope] {type(e).__name__}: {e}", file=sys.stderr)
        finally:
            _pending.task_done()


def _send(line: dict) -> None:
    """Hand a line to the writer thread. The caller is often a request on the event loop, which must not wait on
    the disk."""
    global _writer
    with _lock:
        if _writer is None or not _writer.is_alive():
            _writer = threading.Thread(target=_write_loop, name="brain-scope-record", daemon=True)
            _writer.start()
    _pending.put(line)


def flush(timeout: float = 5.0) -> bool:
    """Wait until every line handed over so far is written. For tests and shutdown; True when nothing is left."""
    end = time.monotonic() + max(0.0, timeout)
    while _pending.unfinished_tasks:
        if time.monotonic() >= end:
            return False
        time.sleep(0.01)
    return True


def note(folder, brains_dir, where: str = "", user: str = "") -> bool:
    """Record that `folder` was used as a brain when it is not one of the list. Returns True when it is outside.

    Never raises and never refuses: the caller goes on exactly as before. Cheap on the usual path, a brain of the
    list is one dict lookup."""
    try:
        inside, resolved = _placed(folder, brains_dir)
        if inside:
            return False
        mark = (resolved, str(where or ""))
        with _lock:
            if mark in _seen:
                return True
            if len(_seen) >= _MAX_KEPT:
                _seen.clear()
            _seen.add(mark)
        _send({"ts": int(time.time()), "path": mark[0], "where": mark[1], "user": str(user or "")})
        return True
    except Exception as e:  # noqa: BLE001 - a record must never break the request it describes
        print(f"[brain scope] {type(e).__name__}: {e}", file=sys.stderr)
        return False


def recorded(limit: int = 200) -> list:
    """The newest records, oldest first. For a diagnostic read; empty when nothing was recorded."""
    flush(1.0)
    try:
        rows = _log_path().read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    out = []
    for row in rows[-max(1, int(limit)):]:
        try:
            item = json.loads(row)
        except ValueError:
            continue
        if isinstance(item, dict):
            out.append(item)
    return out

