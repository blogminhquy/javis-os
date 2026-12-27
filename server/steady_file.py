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
  links) and no program has it open. The kernel answers the second question: it gives a write lease only then.
- The spares take turns, so the one written is the one that was in use longest ago. A program that has found the file and
  not opened it yet still opens the version it found.
- With no free spare, or on a disk without hard links or leases, `publish` returns False and the caller replaces the file
  the way it always did.
- After a save the version before it stays, for a program that is reading it just now. The next save or the next start of a
  program behind the wall empties it, so an old key does not stay on the disk.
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

COUNT = 8               # one in use, the others for the saves after it
REST_S = 0.2            # a version is emptied, or written again as the only one left, no sooner than this after its use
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
            with contextlib.suppress(FileExistsError):
                os.close(os.open(spare, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC, 0o600))
    except OSError as e:
        print(f"[steady file] {Path(path).name}: {type(e).__name__}: {e}", file=sys.stderr)
        return []
    _empty(names)
    return [str(s) for s in names]


def _second_name(spare: Path) -> Path:
    return spare.with_name(spare.name + ".tmp")


def _open(spare: Path) -> int:
    how = os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
    try:
        return os.open(spare, how)
    except PermissionError:             # a program changed its rights
        os.chmod(spare, 0o600)
        return os.open(spare, how)


def _take(spare: Path) -> int:
    """This spare opened for writing, or -1 when something else uses it. Until it is closed no other save takes it."""
    import fcntl
    try:
        fd = _open(spare)
    except OSError:
        return -1
    with contextlib.suppress(OSError):
        # A program that opens it while the lease stands would send SIGIO, which ends a process. SIGURG is ignored.
        fcntl.fcntl(fd, fcntl.F_SETSIG, signal.SIGURG)
        fcntl.fcntl(fd, fcntl.F_SETLEASE, fcntl.F_WRLCK)
        fcntl.fcntl(fd, fcntl.F_SETLEASE, fcntl.F_UNLCK)
        # It was its only open file, so whoever left this name is gone, and nobody gives it a new one from here on.
        _second_name(spare).unlink(missing_ok=True)
        st = os.fstat(fd)
        if stat.S_ISREG(st.st_mode) and st.st_nlink == 1:
            return fd
    os.close(fd)
    return -1


def _rested(fd: int) -> bool:
    st = os.fstat(fd)
    return not st.st_size or time.time() - st.st_ctime >= REST_S        # losing its name was its last change


def _empty(names) -> None:
    """Empty the versions nobody needs any more."""
    for spare in names:
        with contextlib.suppress(OSError):
            if not os.stat(spare).st_size:
                continue
            fd = _take(spare)
            if fd >= 0:
                try:
                    if _rested(fd):
                        os.ftruncate(fd, 0)
                finally:
                    os.close(fd)


def _put(spare: Path, fd: int, path: Path, data: bytes, sync: bool) -> bool:
    tmp = _second_name(spare)
    try:
        os.ftruncate(fd, 0)
        with open(fd, "wb", closefd=False) as f:
            f.write(data)
        os.fchmod(fd, 0o600)
        if sync:
            os.fsync(fd)
        os.link(spare, tmp)
        if os.fstat(fd).st_nlink != 2:
            raise OSError("this disk does not count the names of a file")
        os.replace(tmp, path)
        return True
    except OSError as e:
        print(f"[steady file] {path.name}: {type(e).__name__}: {e}", file=sys.stderr)
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)
        with contextlib.suppress(OSError):
            os.ftruncate(fd, 0)
        return False


def publish(path, data: bytes, sync=False) -> bool:
    """Give this file new content in one step, in a spare. `sync`: wait until the disk has it. False when it was not done:
    the caller replaces the file itself, and a program behind the wall reads it again after a later save."""
    path = Path(path)
    names = spares(path)
    if not sys.platform.startswith("linux") or not names[0].is_file():
        return False
    with contextlib.suppress(OSError):          # take turns: the one after the file in use comes first, the one before it last
        used = os.stat(path).st_ino
        at = next((i for i, s in enumerate(names) if os.stat(s).st_ino == used), -1)
        names = names[at + 1:] + names[:at + 1]
    done = False
    for i, spare in enumerate(names):
        fd = _take(spare)
        if fd < 0:
            continue
        try:
            if i < COUNT - 2 or _rested(fd):
                done = _put(spare, fd, path, data, sync)
                break
        finally:
            os.close(fd)
    else:
        if path.name not in _told:
            _told.add(path.name)
            print(f"[steady file] {path.name}: no spare is free, replacing the file", file=sys.stderr)
    if done:
        _empty(names[:-1])                      # the last one is the version just replaced
    return done
