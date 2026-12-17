"""Raise the process's soft limit on open files at startup (issue #2512, 2026-12-17).

launchd starts a macOS service with a soft limit of 256 open files. A Javis server with its SQLite stores, logs,
sockets and MCP child pipes came close to that, and past it every open failed with EMFILE ("Too many open files"),
including reads of the JSON stores. The hard limit is far higher, and a process may raise its soft limit up to it
without any privilege, so the server does that before anything else opens files.
"""
import sys

# Enough for a busy server; well under what macOS allows a process (kern.maxfilesperproc, 10240 or more).
WANT = 8192


def raise_soft_limit(want: int = WANT, log=None) -> int:
    """Lift the soft RLIMIT_NOFILE towards `want` (never above the hard limit, never lower). Returns the soft limit
    now in force, 0 where the platform has no such limit (Windows)."""
    log = log or (lambda m: print(m, file=sys.stderr, flush=True))
    try:
        import resource
    except ImportError:
        return 0
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    cap = want if hard == resource.RLIM_INFINITY else min(want, hard)
    for n in (cap, 4096, 2048, 1024):
        if n <= soft:
            break
        try:
            resource.setrlimit(resource.RLIMIT_NOFILE, (n, hard))
        except (ValueError, OSError):
            continue          # macOS refuses more than kern.maxfilesperproc: try a smaller step
        log(f"[fd limit] open files soft limit {soft} -> {n}")
        return n
    return soft
