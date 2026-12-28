"""Start a program that the kernel keeps out of some folders (Landlock, Linux 5.13 and later). See brain_wall.py.

    python -I -S brain_wall_exec.py [--closed DIR]... [--read-only DIR]... [--open DIR]... [--read-file FILE]...
                                       [--env NAME=VALUE]... -- program args...

A coding engine (Claude Code, Codex, Grok Build, Antigravity) runs shell commands Javis never sees one by one, and a
command can spell a path in a hundred ways, so reading its text is a tripwire and not a wall. Here the limit is put on
the process itself: it, and everything it starts, gets "Permission denied" on a closed folder however the path is
written, through a link or from a script. A read-only folder can be read and not changed. `--open` gives back one folder
inside a closed or read-only one, `--read-file` one file for reading. A single file can be closed the same way as a folder. `--env` adds a variable for the
program; PYTHONPATH goes in front of what is there.

Landlock only grants: a rule opens a folder and all that is under it, and nothing can be taken out again. So the rules
are made by walking down from "/" to the closed folders and opening every neighbour on the way. What follows from that:
- the folders on the way (for Docker: "/" and "/brains") cannot be listed, and an entry made in them later is closed.
  `brain_wall._reachable` therefore refuses this mode when a folder the program must make files in is on the way;
- a rule holds for the file itself and not for its name: a file on the way that is replaced while the program runs is closed
  from then on. steady_file.py is for those Javis saves meanwhile;
- before Landlock's second version (Linux 5.19) a file cannot be moved from one folder to another, only copied: programs
  get the error they know from moving between two disks;
- `sudo` and other set-uid programs do not gain rights any more (no_new_privs, which Landlock asks for).

The program replaces this process (same pid, same pipes). Exit code 97 with one line on stderr means the wall could not
be put up and the program was NOT started: the caller asked for a wall, so nothing runs without it.

Standard library only, started with -I -S: it runs before every engine process, so it must start fast and must not
import anything from the folder it is started in.
"""
import ctypes
import os
import signal
import stat
import struct
import sys

FAILED = 97

_CREATE, _ADD, _RESTRICT = 444, 445, 446      # the same numbers on every architecture Python runs on
_PR_SET_NO_NEW_PRIVS = 38
_RULE_PATH_BENEATH = 1

_EXECUTE, _WRITE_FILE, _READ_FILE, _READ_DIR = 1 << 0, 1 << 1, 1 << 2, 1 << 3
_CHANGE_DIR = sum(1 << n for n in range(4, 13))       # remove and make entries of every kind
_REFER, _TRUNCATE = 1 << 13, 1 << 14                  # ABI 2, ABI 3

READ = _EXECUTE | _READ_FILE | _READ_DIR
_ON_A_FILE = _EXECUTE | _WRITE_FILE | _READ_FILE | _TRUNCATE


def _libc():
    return ctypes.CDLL(None, use_errno=True)


def abi(libc=None) -> int:
    """The Landlock version of this kernel, 0 when there is none (old kernel, not Linux, blocked by the container)."""
    if not sys.platform.startswith("linux"):
        return 0
    try:
        n = (libc or _libc()).syscall(_CREATE, None, ctypes.c_size_t(0), ctypes.c_uint32(1))
    except Exception:  # noqa: BLE001 - no answer is "no Landlock"
        return 0
    return max(0, int(n))


def handled(version: int) -> int:
    out = READ | _WRITE_FILE | _CHANGE_DIR
    if version >= 2:
        out |= _REFER
    if version >= 3:
        out |= _TRUNCATE
    return out


def _under(p: str, root: str) -> bool:
    return p == root or p.startswith(root.rstrip("/") + "/")


def plan(closed, read_only, opened=(), files=()) -> list:
    """[(path, may it be changed)]: what to open so that everything but `closed` is reachable. Real paths only: a link on
    the way is left out, the folder it leads to is opened (or closed) where it really is."""
    closed = [os.path.realpath(p) for p in closed]
    read_only = [os.path.realpath(p) for p in read_only]
    special = closed + read_only
    rules = []

    def walk(folder):
        try:
            entries = sorted(os.scandir(folder), key=lambda e: e.name)
        except OSError:
            return
        for e in entries:
            p = os.path.join(folder, e.name)
            if e.is_symlink() or p in closed:
                continue
            if p in read_only:
                # A closed folder inside a read-only one stays closed: walk it instead of opening it whole.
                if any(_under(c, p) for c in closed):
                    continue
                rules.append((p, False))
            elif any(s != p and _under(s, p) for s in special):
                walk(p)
            else:
                rules.append((p, True))

    if special:
        walk("/")
        # A file named on its own inside a read-only folder is also read under another name it gets later (steady_file.py).
        rules += [(p, False) for p in read_only if os.path.isfile(p) and not any(_under(p, c) for c in closed)
                  and any(r != p and _under(p, r) for r in read_only)]
        rules += [(os.path.realpath(p), True) for p in opened]
        rules += [(p, False) for p in files if os.path.isfile(p) and os.path.realpath(p) == p]
    return rules


def restrict(closed, read_only=(), opened=(), files=()) -> None:
    """Close the folders for this process and everything it starts. Raises OSError when that is not possible."""
    libc = _libc()
    version = abi(libc)
    if version < 1:
        raise OSError("this kernel or container has no Landlock")
    rights = handled(version)
    attr = ctypes.create_string_buffer(struct.pack("=Q", rights))
    ruleset = libc.syscall(_CREATE, attr, ctypes.c_size_t(8), ctypes.c_uint32(0))
    if ruleset < 0:
        raise OSError(ctypes.get_errno(), "landlock_create_ruleset")
    try:
        for path, writable in plan(closed, read_only, opened, files):
            try:
                fd = os.open(path, os.O_PATH | os.O_CLOEXEC | os.O_NOFOLLOW)
            except OSError:
                continue                     # gone meanwhile, or not ours to open: it stays closed
            try:
                allowed = rights if writable else (rights & READ)
                if not stat.S_ISDIR(os.fstat(fd).st_mode):
                    allowed &= _ON_A_FILE
                rule = ctypes.create_string_buffer(struct.pack("=Qi", allowed, fd))
                if libc.syscall(_ADD, ruleset, _RULE_PATH_BENEATH, rule, ctypes.c_uint32(0)) != 0:
                    raise OSError(ctypes.get_errno(), f"landlock_add_rule {path}")
            finally:
                os.close(fd)
        if libc.prctl(_PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) != 0:
            raise OSError(ctypes.get_errno(), "no_new_privs")
        if libc.syscall(_RESTRICT, ruleset, ctypes.c_uint32(0)) != 0:
            raise OSError(ctypes.get_errno(), "landlock_restrict_self")
    finally:
        os.close(ruleset)


def parse(argv) -> tuple:
    """(closed, read only, open, files to read, variables, program and its arguments)."""
    given, i = {"--closed": [], "--read-only": [], "--open": [], "--read-file": [], "--env": []}, 0
    while i < len(argv):
        if argv[i] == "--":
            return (*given.values(), argv[i + 1:])
        if argv[i] not in given or i + 1 >= len(argv):
            raise ValueError(f"unknown argument {argv[i]!r}")
        given[argv[i]].append(argv[i + 1])
        i += 2
    raise ValueError("no program to start")


def add_env(pairs, env=os.environ) -> None:
    for pair in pairs:
        name, _, value = pair.partition("=")
        kept = env.get(name) if name == "PYTHONPATH" else ""
        env[name] = value + os.pathsep + kept if kept else value


def main(argv) -> int:
    try:
        closed, read_only, opened, files, env, program = parse(argv)
        if not program:
            raise ValueError("no program to start")
        restrict(closed, read_only, opened, files)
        add_env(env)
    except Exception as e:  # noqa: BLE001 - said on stderr, and nothing is started
        print(f"[brain wall] {type(e).__name__}: {e}", file=sys.stderr)
        return FAILED
    for name in ("SIGPIPE", "SIGXFSZ"):      # Python ignores these two, and an ignored signal stays ignored: `yes | head`
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), signal.SIG_DFL)
    try:
        os.execvp(program[0], program)
    except OSError as e:
        print(f"[brain wall] cannot start {program[0]}: {e}", file=sys.stderr)
        return 127 if isinstance(e, FileNotFoundError) else 126


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
