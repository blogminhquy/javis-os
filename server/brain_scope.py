"""Which folders count as a brain, step 1 of 2: record, lock nothing.

A brain is a folder directly under BRAINS_DIR. Javis has also accepted any existing folder as a brain: the chat
resolver (`main._brain_root`) and the connection hub's vault header (`mcp_hub.resolve_vault`) both take an absolute
path. With one account that is a convenience. With several accounts it is a way around per-brain permissions, because
a permission can only be granted on a brain that has a name in the list.

Before any of that is locked, this module records every time a folder outside the list is used as a brain, so the
lock is decided on what installs really do (a pinned folder, a brain kept on another drive, a path a client sends)
instead of on a guess. Nothing is refused here and no caller behaves differently.

The record is STATE_DIR/brain_outside.jsonl, one JSON line per folder and entry point, written the first time this
process sees the pair: {"ts", "path", "where", "user"}. It holds paths only, never file contents.
"""
import json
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


def _resolved(path) -> Path:
    p = Path(str(path)).expanduser()
    try:
        return p.resolve()
    except (OSError, RuntimeError, ValueError):
        return p


def _placed(folder, brains_dir) -> tuple:
    """(is a brain of the list, resolved folder). Resolving walks the disk, so the answer is kept per folder."""
    key = (str(folder), str(brains_dir))
    hit = _listed.get(key)
    if hit is not None:
        return hit
    p, base = _resolved(folder), _resolved(brains_dir)
    answer = (p.parent == base and not p.name.startswith("."), str(p))
    with _lock:
        if len(_listed) >= _MAX_KEPT:
            _listed.clear()
        _listed[key] = answer
    return answer


def listed(folder, brains_dir) -> bool:
    """True when `folder` is a brain of the list: a visible folder directly under `brains_dir`."""
    return _placed(folder, brains_dir)[0]


def forget() -> None:
    """Brains were created, deleted or moved: decide again. Sightings already written stay written."""
    with _lock:
        _listed.clear()


def _log_path() -> Path:
    import config
    return Path(config.STATE_DIR) / LOG_NAME


def _append(line: dict) -> None:
    path = _log_path()
    try:
        if path.exists() and path.stat().st_size > MAX_BYTES:
            rows = path.read_text(encoding="utf-8", errors="replace").splitlines()
            path.write_text("\n".join(rows[len(rows) // 2:]) + "\n", encoding="utf-8")
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(line, ensure_ascii=False) + "\n")
    except OSError as e:
        print(f"[brain scope] cannot write {LOG_NAME}: {e}", file=sys.stderr)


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
        _append({"ts": int(time.time()), "path": mark[0], "where": mark[1], "user": str(user or "")})
        return True
    except Exception as e:  # noqa: BLE001 - a record must never break the request it describes
        print(f"[brain scope] {type(e).__name__}: {e}", file=sys.stderr)
        return False


def recorded(limit: int = 200) -> list:
    """The newest records, oldest first. For a diagnostic read; empty when nothing was recorded."""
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

