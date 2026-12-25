"""A state file that Javis saves while programs behind the wall between brains go on reading it.

The kernel wall (brain_wall_exec.py) cannot open the state folder as a whole, because the stores that hold every brain's
content lie in it. It opens the files there one by one when a program starts, and Landlock ties that to the file itself
(the inode), not to its name. Javis saves a file by writing a new one and renaming it over the old one, so for a
coworker's turn that was already running the file was closed from the next save until the turn ended: "Permission denied"
on settings.json (2026-12-25).

Such a file therefore has spares: a few files made before the program starts (`prepare`), which the wall opens with it. A
save (`publish`) writes into a spare nobody uses, then gives it the file's name with a hard link and a rename. The name
moves in one step, as before, so a reader sees the old text or the new one and never half of one. A program that runs
since before the save reads the new text, because that spare was open to it from the start.

What keeps this safe:
- A spare is written only when it has no second name (so it is not the file in use, nor part of a backup made of hard
  links), when no program has it open (the kernel answers that: it gives a write lease only then), and when it was not in
  use a moment ago, for a program that has found the file and not opened it yet.
- With no free spare, or on a disk without hard links or leases, `publish` returns False and the caller replaces the file
  the way it always did.
- After a save the version before it stays, for a program that is reading it just now, and older ones are emptied: an old
  key does not outlive settings.json.bak by much.
- Only a machine where the kernel wall was put up has spares. Anywhere else nothing changes.
"""
from __future__ import annotations

import contextlib
import os
import signal
import stat
import sys
import time
from pathlib import Path

COUNT = 8               # the file in use, and enough for several saves within REST_S
REST_S = 0.2
_told: set = set()


def spares(path) -> list:
    path = Path(path)
    return [path.parent / "brain-wall" / "steady" / f"{path.name}.{n}" for n in range(COUNT)]


def prepare(path) -> list:
    """Make the spares of this file and return their paths, [] where that is not possible. The file itself need not exist
    yet: its first save lands in a spare as well."""
    names = spares(path)
    if not sys.platform.startswith("linux"):
        return []
    try:
        names[0].parent.mkdir(parents=True, exist_ok=True)
        for spare in names:
            os.close(os.open(spare, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK, 0o600))
    except OSError as e:
        print(f"[steady file] {Path(path).name}: {type(e).__name__}: {e}", file=sys.stderr)
        return []
    return [str(s) for s in names]


def _take(spare: Path) -> int:
    """This spare opened for writing, or -1 when something else uses it."""
    import fcntl
    try:
        fd = os.open(spare, os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    except OSError:
        return -1
    with contextlib.suppress(OSError):
        # A program that opens it while the lease stands would send SIGIO, which ends a process. SIGURG is ignored.
        fcntl.fcntl(fd, fcntl.F_SETSIG, signal.SIGURG)
        fcntl.fcntl(fd, fcntl.F_SETLEASE, fcntl.F_WRLCK)
        fcntl.fcntl(fd, fcntl.F_SETLEASE, fcntl.F_UNLCK)
        # Asked while this is its only open file: another save cannot give it a name from here on.
        st = os.fstat(fd)
        rested = not st.st_size or time.time() - st.st_ctime >= REST_S      # losing its name was its last change
        if stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and rested:
            return fd
    os.close(fd)
    return -1


def _put(spare: Path, fd: int, path: Path, data: bytes) -> bool:
    tmp = path.with_name(f".{path.name}.{spare.name.rpartition('.')[2]}.tmp")     # this spare is ours, so this name is too
    try:
        os.ftruncate(fd, 0)
        with open(fd, "wb", closefd=False) as f:
            f.write(data)
        os.fsync(fd)
        with contextlib.suppress(OSError):
            os.fchmod(fd, stat.S_IMODE(os.stat(path).st_mode))
        tmp.unlink(missing_ok=True)
        os.link(spare, tmp)
        os.replace(tmp, path)
        return True
    except OSError as e:
        print(f"[steady file] {path.name}: {type(e).__name__}: {e}", file=sys.stderr)
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)
        with contextlib.suppress(OSError):
            os.ftruncate(fd, 0)
        return False


def publish(path, data: bytes) -> bool:
    """Give this file new content in one step, in a spare. False when it was not done: the caller replaces the file itself,
    and a program behind the wall reads it again after a later save that finds a spare."""
    path = Path(path)
    names = spares(path)
    if not sys.platform.startswith("linux") or not names[0].is_file():
        return False
    held = [(spare, fd) for spare in names if (fd := _take(spare)) >= 0]
    try:
        if not held:
            if path.name not in _told:
                _told.add(path.name)
                print(f"[steady file] {path.name}: no spare is free, replacing the file", file=sys.stderr)
            return False

        def age(h):             # an empty one first, then the one that was replaced longest ago
            st = os.fstat(h[1])
            return st.st_size > 0, st.st_mtime_ns
        held.sort(key=age)
        if not _put(*held[0], path, data):
            return False
        for _, fd in held[1:]:
            with contextlib.suppress(OSError):
                os.ftruncate(fd, 0)
        return True
    finally:
        for _, fd in held:
            os.close(fd)
