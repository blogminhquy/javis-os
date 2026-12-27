"""Safe load and save for the small JSON store files (bot list, channel accounts, coding sessions, tasks...).

Issues #2505 and #2512 (2026-12): each store renamed its file to `<name>.hong` whenever reading it failed, for ANY
reason. On a macOS server that ran out of file descriptors (EMFILE, "Too many open files") a perfectly valid
`channel_accounts.json` / `chatbots.json` was moved aside and every bot channel vanished; the next failure renamed
again over the first `.hong`, so one account was lost for good. The rules here, shared by every store:

- Only content that is not JSON (or not UTF-8) is broken. That file is moved aside as `<name>.hong`, or as
  `<name>.hong-<time>` when that name is taken, never over an earlier copy.
- An OSError while reading (EMFILE, permission, a disk hiccup) is not about the content: the file stays where it is.
  The caller gets the last copy this process read or wrote, or, with nothing to fall back on, an empty `Unreadable`
  store that `save` / `guard` refuse to write. One failed read never puts an empty store over the real file.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, Optional

import localefmt
import steady_file

_last: Dict[str, str] = {}          # str(path) -> the last text read or written successfully
_lock = threading.Lock()


class Unreadable(dict):
    """An empty store handed out because the file could not be read. Writing it would wipe the real file."""


class StoreUnreadable(OSError):
    """Raised instead of writing an `Unreadable` store."""


def _log(msg: str) -> None:
    print(f"[json_store] {msg}", file=sys.stderr)


def quarantine(path: Path, tag: str = "hong") -> Optional[Path]:
    """Move a broken store file aside without overwriting an earlier one. Returns where it went, None on failure."""
    path = Path(path)
    target = path.with_name(f"{path.name}.{tag}")
    if target.exists():
        stamp = time.strftime("%Y%m%d-%H%M%S")
        target = path.with_name(f"{path.name}.{tag}-{stamp}")
        n = 1
        while target.exists():
            n += 1
            target = path.with_name(f"{path.name}.{tag}-{stamp}-{n}")
    try:
        path.rename(target)
    except FileNotFoundError:
        return None
    except OSError as e:
        _log(f"could not move broken {path} aside: {type(e).__name__}: {e}")
        return None
    _log(f"{path} is not valid JSON, moved to {target.name}")
    return target


def remember(path: Path, text: str) -> None:
    """Record `text` as the last good content of `path` (for a store that writes the file itself)."""
    with _lock:
        _last[str(path)] = text


def forget(path: Path) -> None:
    with _lock:
        _last.pop(str(path), None)


def _read_file(path: Path) -> Optional[str]:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None


def load(path: Path, read: Optional[Callable[[], Optional[str]]] = None,
         empty: Callable[[], Any] = dict, drop: Optional[Callable[[], None]] = None, tag: str = "hong") -> Any:
    """Parse the store at `path`. `read` returns its text (None when there is no file; default: read the file).

    No file: `empty()`. Not JSON: the file is moved aside (see `quarantine`), `drop` is called so a kept copy of the
    old text is forgotten, and `empty()` is returned. Read error: the last good copy, else `Unreadable(empty())`."""
    path = Path(path)
    try:
        text = read() if read is not None else _read_file(path)
    except OSError as e:
        with _lock:
            last = _last.get(str(path))
        if last is not None:
            _log(f"could not read {path.name} ({type(e).__name__}: {e}), using the last good copy")
            return json.loads(last)
        _log(f"could not read {path.name} ({type(e).__name__}: {e}), the file is left as it is")
        return Unreadable(empty())
    except ValueError:            # UnicodeDecodeError: the bytes on disk are not text
        text = ""
        bad = True
    else:
        bad = False
    if text is None:
        forget(path)
        return empty()
    if not bad:
        try:
            d = json.loads(text)
        except ValueError:
            bad = True
        else:
            remember(path, text)
            return d
    forget(path)
    quarantine(path, tag)
    if drop is not None:
        drop()
    return empty()


def guard(data: Any, path: Any = "") -> None:
    """Raise `StoreUnreadable` when `data` is the empty stand-in for a store that could not be read."""
    if isinstance(data, Unreadable):
        name = Path(str(path)).name if path else "store"
        raise StoreUnreadable(localefmt.chu(
            f"Chưa đọc được {name} (lỗi đọc tệp), không ghi để khỏi xoá dữ liệu cũ. Thử lại sau giây lát.",
            f"Could not read {name} (file read error); not writing, so the saved data is kept. Try again shortly."))


def save(path: Path, data: Any, indent: Optional[int] = 2) -> str:
    """Write the store atomically (temp file, then replace; steady_file.py for a store that programs behind the wall between
    brains read). Refuses an `Unreadable` store. Returns the text."""
    path = Path(path)
    guard(data, path)
    text = json.dumps(data, ensure_ascii=False, indent=indent) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not steady_file.publish(path, text.encode("utf-8")):
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    remember(path, text)
    return text
