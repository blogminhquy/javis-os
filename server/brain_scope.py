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
RECHECK_S = 5.0             # an answer is decided again after this long, so a link added or removed by hand counts

_lock = threading.Lock()
_listed: dict = {}          # (folder as given, brains dir) -> ((in the list, resolved folder), decided at)
_links: dict = {}           # resolved brains dir -> ({resolved target: [names of the entries linking to it]}, read at)
_seen: set = set()          # (resolved folder, where, user) already written by this process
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


# The reparse tag of a Windows junction (stat.IO_REPARSE_TAG_MOUNT_POINT), for Pythons before 3.12.
_JUNCTION_TAG = 0xA0000003


def _is_link(path) -> bool:
    if os.path.islink(path):
        return True
    junction = getattr(os.path, "isjunction", None)    # a Windows junction, Python 3.12 and later
    if junction is not None:
        return bool(junction(path))
    # Python 3.10 and 3.11 on Windows: os.lstat reports the reparse tag (it is 0 or missing elsewhere).
    try:
        return getattr(os.lstat(path), "st_reparse_tag", 0) == _JUNCTION_TAG
    except OSError:
        return False


def _link_names(base: Path) -> dict:
    """{where a visible linked entry of the brains folder `base` really is: the names of the entries linking there}.
    Javis hands a brain on as a resolved path (the hub header it writes, the brain a session or a job keeps), so a
    linked brain reaches it as its target."""
    now = time.monotonic()
    hit = _links.get(base)
    if hit is not None and now - hit[1] < RECHECK_S:
        return hit[0]
    found: dict = {}
    try:
        with os.scandir(base) as entries:
            for entry in entries:
                if entry.name.startswith(".") or not _is_link(entry.path):
                    continue
                target = _resolved(entry.path)
                if target.is_dir():
                    found.setdefault(target, []).append(entry.name)
    except OSError:
        pass
    found = {k: sorted(v) for k, v in found.items()}
    with _lock:
        _links[base] = (found, now)
    return found


def _link_targets(base: Path) -> set:
    """Where the visible linked entries of the brains folder `base` really are (see `_link_names`)."""
    return set(_link_names(base))


def name(folder, brains_dir) -> str:
    """The name of the entry of the brain list that `folder` is: its own name when it sits directly in `brains_dir`,
    the link's name when it is named as a link there, and the name of the link pointing at it when it is named by
    the folder a link points to. "" when it is not a brain of the list, or when two entries link to that folder (a
    grant by name could not tell them apart). Permission providers are asked about this name (member_chat)."""
    try:
        base = _resolved(brains_dir)
        if _entry_of(folder, base):
            return Path(os.path.abspath(Path(str(folder)).expanduser())).name
        p = _resolved(folder)
        if p.parent == base and not p.name.startswith("."):
            return p.name
        names = _link_names(base).get(p) or []
        return names[0] if len(names) == 1 else ""
    except Exception:  # noqa: BLE001
        return ""


def _placed(folder, brains_dir) -> tuple:
    """(is a brain of the list, resolved folder). Resolving walks the disk, so the answer is kept per folder for a few
    seconds."""
    key = (str(folder), str(brains_dir))
    now = time.monotonic()
    hit = _listed.get(key)
    if hit is not None and now - hit[1] < RECHECK_S:
        return hit[0]
    p, base = _resolved(folder), _resolved(brains_dir)
    inside = p.parent == base and not p.name.startswith(".")
    if not inside:
        inside = _entry_of(folder, base) or p in _link_targets(base)
    answer = (inside, str(p))
    with _lock:
        if len(_listed) >= _MAX_KEPT:
            _listed.clear()
        _listed[key] = (answer, now)
    return answer


def listed(folder, brains_dir) -> bool:
    """True when `folder` is a brain of the list: a visible folder directly under `brains_dir`, or a link there (named
    as the link or as the folder it points to)."""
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
        _links.clear()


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
        mark = (resolved, str(where or ""), str(user or ""))
        with _lock:
            if mark in _seen:
                return True
            if len(_seen) >= _MAX_KEPT:
                _seen.clear()
            _seen.add(mark)
        _send({"ts": int(time.time()), "path": mark[0], "where": mark[1], "user": mark[2]})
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

