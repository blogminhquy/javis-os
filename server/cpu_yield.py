"""Engine processes yield the CPU to the web server (2026-12-21).

Why
===
Measured on a 2-core server under ordinary load: ten Codex processes, one Claude process and a site build
started by one of them shared the two cores with the web server on equal terms. For a third of the time some process
was waiting for a CPU, the web server among them, so every click in the dashboard waited behind work nobody was
watching: pages felt slow, and a chat could fail to open.

An engine turn takes seconds to minutes and nobody notices if it takes 3% longer. A request from the dashboard takes
milliseconds and the owner feels every one of them. So the CLI engines, and everything they start (shell commands,
builds, their own helpers), run at a lower CPU priority than the server. They lose nothing while the server is idle,
which is nearly always: priority only decides who goes first when both want the CPU at the same instant.

How
===
`lower(pid)` raises the nice value of a process that has just been started:

- every thread of it (on Linux nice is per thread, and a runtime such as Node or tokio starts threads at once), in
  passes until a pass finds nothing left, so a thread started while we were looking is caught too;
- every process it has already started. Whatever it starts later inherits the value;
- its autogroup, where the kernel groups each session (the engines run in a session of their own) and shares the CPU
  between groups: there the nice value of a process says nothing against a process of ANOTHER group, only the
  group's own value does. Written only when the engine's group is not the server's own group.

Two things the first call cannot settle where the kernel groups sessions, so a small watcher thread repeats the walk
every few seconds for as long as an engine it lowered is alive (`sweep()`):

- a command the engine starts later in a session of its OWN (a shell tool usually does) gets a new group at the normal
  value, whatever its threads inherited;
- an unprivileged process may write one group value per 100 ms on the whole machine; a second write inside that
  window is refused, so two engines started together would leave the second group as it was.

The watcher only ever looks at processes that are still the very ones it was given (same pid AND same start time).
Without session groups (macOS, a kernel built without them) inheritance covers everything and no thread is started.

No `preexec_fn` (unsafe in a server with threads) and no wrapper command: the call is made after the process exists.
POSIX only; on Windows every function is a safe no-op. Never raises: failing to lower a priority must not fail a turn.

NOT lowered, on purpose: the server, the tunnel that carries its traffic, MCP servers it runs itself, and the engine
of a voice call (its answer is spoken in real time; Grok Build runs a call through the ordinary `GrokCLI`, which
therefore carries a `yield_cpu` switch the call turns off).

Claude runs through the Agent SDK, which starts the CLI itself, and `claude_sdk_engine.py` is a pinned source (its hash
is part of a qualification record), so nothing can be added inside it. `install()` wraps `ClaudeSDK.query` from the
outside, the way the other Claude wrappers do, and lowers the CLI of the turn as soon as the turn shows its client.

`JAVIS_ENGINE_NICE` sets the value (default 10, range 1 to 19); 0 turns this off. It is a support switch, not a
setting: there is nothing here an owner needs to choose.
"""
from __future__ import annotations

import os
import threading
import time
from typing import Dict, List, Optional, Tuple

DEFAULT_NICE = 10
MAX_PASSES = 4          # thread sweeps per process before giving up on a process that keeps starting threads
MAX_PROCESSES = 200     # processes handled in one call (the engine plus what it already started)
SCAN_EVENTS = 50        # events of a Claude turn during which its client is still looked for
_MARK = "_cpu_yield"
GROUP_WRITE_WAIT_S = 0.11   # the kernel takes one group write per 100 ms from an unprivileged process
SWEEP_S = 5.0           # how often the watcher repeats the walk while a lowered engine is alive
MAX_WATCHED = 500       # engines watched at once; beyond that the oldest are let go

_WATCH_LOCK = threading.Lock()
_watched: Dict[int, str] = {}    # engine pid -> its start time, so a reused pid is never mistaken for it
_watcher: Optional[threading.Thread] = None


def nice_value() -> int:
    """The nice value engines get, or 0 when this is off (Windows, or switched off by the environment)."""
    if os.name != "posix" or not hasattr(os, "setpriority"):
        return 0
    raw = os.environ.get("JAVIS_ENGINE_NICE", "").strip()
    if not raw:
        return DEFAULT_NICE
    try:
        return max(0, min(19, int(raw)))
    except ValueError:
        return DEFAULT_NICE


def _threads(pid: int) -> List[int]:
    try:
        return [int(x) for x in os.listdir(f"/proc/{pid}/task") if x.isdigit()]
    except OSError:
        return [pid]   # no /proc (macOS): nice is per process there, the pid itself is enough


def _children(pid: int) -> List[int]:
    found: List[int] = []
    for tid in _threads(pid):
        try:
            with open(f"/proc/{pid}/task/{tid}/children", encoding="ascii") as f:
                found += [int(x) for x in f.read().split() if x.isdigit()]
        except (OSError, ValueError):
            continue
    return found


def _lower_threads(pid: int, nice: int) -> bool:
    """Every thread of `pid` at `nice` or lower priority. True when the process itself was reached."""
    reached = False
    for _ in range(MAX_PASSES):
        changed = False
        for tid in _threads(pid):
            try:
                if os.getpriority(os.PRIO_PROCESS, tid) < nice:
                    os.setpriority(os.PRIO_PROCESS, tid, nice)
                    changed = True
                if tid == pid:
                    reached = True
            except OSError:
                continue   # the thread ended, or it is not ours to change
        if not changed:
            break
    return reached


def _identity(pid: int) -> Tuple[int, str]:
    """(parent pid, start time) of `pid` from /proc. Raises OSError, ValueError or IndexError when it cannot be read."""
    with open(f"/proc/{pid}/stat", encoding="ascii", errors="replace") as f:
        rest = f.read().rsplit(")", 1)[1].split()
    return int(rest[1]), rest[19]


def _is_our_child(pid: int) -> bool:
    """`pid` was started by this process. Without /proc (macOS) there is no cheap way to ask, so it is taken on trust."""
    try:
        return _identity(pid)[0] == os.getpid()
    except FileNotFoundError:
        return not os.path.isdir("/proc/self")
    except (OSError, ValueError, IndexError, TypeError):
        return False


def _autogroup(pid: int) -> Tuple[str, int]:
    """(group name, group nice) of `pid`, or ("", 0) where the kernel has no session groups."""
    try:
        with open(f"/proc/{pid}/autogroup", encoding="ascii") as f:
            parts = f.read().split()          # "/autogroup-123 nice 0"
        return parts[0], int(parts[-1])
    except (OSError, IndexError, ValueError):
        return "", 0


def _groups_on() -> bool:
    """The kernel shares the CPU between session groups here, so a group value has to be kept up (see the watcher)."""
    try:
        with open("/proc/sys/kernel/sched_autogroup_enabled", encoding="ascii") as f:
            return f.read().strip() == "1" and bool(_autogroup(os.getpid())[0])
    except OSError:
        return False


def _lower_autogroup(pid: int, nice: int, own: str) -> bool:
    """The session group of `pid` at `nice`, unless it is the server's own group `own` (that would lower the server).

    False when the kernel refused the write (one per 100 ms for an unprivileged process) or the process is gone.
    """
    group, now = _autogroup(pid)
    if not group or group == own or now >= nice:
        return True
    try:
        with open(f"/proc/{pid}/autogroup", "w", encoding="ascii") as f:
            f.write(str(nice))
        return True
    except OSError:
        return False


def _lower_tree(pid: int, nice: int, patient: bool = False) -> bool:
    """`pid` and everything it has started so far. True when the process itself was reached.

    `patient` (the watcher's own thread only, never the event loop): a refused group write is tried once more after
    the kernel's 100 ms, so engines started together are all done in one pass and not one per pass.
    """
    own = _autogroup(os.getpid())[0]
    todo, seen, ok = [pid], set(), False
    while todo and len(seen) < MAX_PROCESSES:
        cur = todo.pop()
        if cur in seen:
            continue
        seen.add(cur)
        reached = _lower_threads(cur, nice)
        if cur == pid:
            ok = reached
        if not _lower_autogroup(cur, nice, own) and patient:
            time.sleep(GROUP_WRITE_WAIT_S)
            _lower_autogroup(cur, nice, own)
        todo += _children(cur)
    return ok


def sweep(patient: bool = False) -> int:
    """One pass of the watcher: the walk again for every engine still alive. Returns how many are still watched."""
    nice = nice_value()
    with _WATCH_LOCK:
        items = list(_watched.items())
    for pid, started in items:
        try:
            who = _identity(pid)
            alive = who[0] == os.getpid() and who[1] == started
        except (OSError, ValueError, IndexError):
            alive = False
        if alive and nice:
            try:
                _lower_tree(pid, nice, patient)
            except Exception:  # noqa: BLE001
                pass
        else:
            with _WATCH_LOCK:
                if _watched.get(pid) == started:
                    del _watched[pid]
    with _WATCH_LOCK:
        return len(_watched)


def _watch_loop() -> None:
    global _watcher
    while True:
        time.sleep(SWEEP_S)
        try:
            left = sweep(patient=True)
        except Exception:  # noqa: BLE001
            left = 0
        with _WATCH_LOCK:
            if not left and not _watched:
                _watcher = None
                return


def _watch(pid: int) -> None:
    """Keep an engine's later sessions and refused group writes in step, where the kernel groups sessions."""
    global _watcher
    if not _groups_on():
        return
    try:
        started = _identity(pid)[1]
    except (OSError, ValueError, IndexError, TypeError):
        return
    with _WATCH_LOCK:
        _watched.pop(pid, None)
        _watched[pid] = started
        for old in list(_watched)[:max(0, len(_watched) - MAX_WATCHED)]:
            del _watched[old]
        if _watcher is None or not _watcher.is_alive():
            thread = threading.Thread(target=_watch_loop, name="cpu-yield", daemon=True)
            try:
                thread.start()
            except RuntimeError:   # the machine refuses a new thread right now: the next engine tries again
                return
            _watcher = thread


def lower(pid) -> bool:
    """Lower the CPU priority of the engine process `pid` and of what it has already started. True when done."""
    nice = nice_value()
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if not nice or pid <= 1 or pid == os.getpid():
        return False
    try:
        if not _is_our_child(pid):
            return False   # a pid that is not ours (it ended and the number was reused) is never touched
        ok = _lower_tree(pid, nice)
    except Exception:  # noqa: BLE001 - a priority is never worth a failed turn
        return False
    if ok:
        try:
            _watch(pid)
        except Exception:  # noqa: BLE001 - the engine is lowered whether or not it can be watched
            pass
    return ok


def lower_client(client) -> bool:
    """The same for the CLI process behind a Claude Agent SDK client (its pid is not part of the SDK's own surface)."""
    try:
        return lower(client._transport._process.pid)
    except Exception:  # noqa: BLE001 - another transport, or an SDK that keeps its process elsewhere
        return False


def _lower_tagged(eng, tag) -> bool:
    """Lower the CLI of every live Claude client of the turn `tag`. True once a client was there to lower."""
    with eng._LOCK:
        clients = [c for c, entry in eng._ACTIVE.items() if entry[0] == tag]
    for client in clients:
        lower_client(client)
    return bool(clients)


def install() -> bool:
    """Wrap `ClaudeSDK.query` once: the CLI of a turn is lowered when the turn's first events arrive. Idempotent.

    The engine registers its client right after `connect()`, before the first event of the turn, so the first event
    normally finds it; the look is repeated for a few events in case one is sent before that. A qualified trial
    profile owns its process and is left alone.
    """
    import claude_sdk_engine as eng
    cls = eng.ClaudeSDK
    f = cls.query
    while f is not None:
        if getattr(f, _MARK, False):
            return True
        f = getattr(f, "__wrapped__", None)
    original = cls.query

    async def query(self, prompt):
        stream = original(self, prompt)
        left = SCAN_EVENTS if getattr(self, "trial_profile", None) is None else 0
        try:
            async for ev in stream:
                if left:
                    left -= 1
                    try:
                        if _lower_tagged(eng, self.tag):
                            left = 0
                    except Exception:  # noqa: BLE001 - a priority is never worth a failed turn
                        left = 0
                yield ev
        finally:
            await stream.aclose()

    setattr(query, _MARK, True)
    query.__wrapped__ = original
    cls.query = query
    return True
