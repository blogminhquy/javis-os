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

No `preexec_fn` (unsafe in a server with threads) and no wrapper command: the call is made after the process exists.
POSIX only; on Windows every function is a safe no-op. Never raises: failing to lower a priority must not fail a turn.

NOT lowered, on purpose: the server, the tunnel that carries its traffic, MCP servers it runs itself, and the engine
of a voice call (its answer is spoken in real time).

Claude runs through the Agent SDK, which starts the CLI itself, and `claude_sdk_engine.py` is a pinned source (its hash
is part of a qualification record), so nothing can be added inside it. `install()` wraps `ClaudeSDK.query` from the
outside, the way the other Claude wrappers do, and lowers the CLI of the turn as soon as the turn shows its client.

`JAVIS_ENGINE_NICE` sets the value (default 10, range 1 to 19); 0 turns this off. It is a support switch, not a
setting: there is nothing here an owner needs to choose.
"""
from __future__ import annotations

import os
from typing import List

DEFAULT_NICE = 10
MAX_PASSES = 4          # thread sweeps per process before giving up on a process that keeps starting threads
MAX_PROCESSES = 200     # processes handled in one call (the engine plus what it already started)
SCAN_EVENTS = 50        # events of a Claude turn during which its client is still looked for
_MARK = "_cpu_yield"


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


def _is_our_child(pid: int) -> bool:
    """`pid` was started by this process. Without /proc (macOS) there is no cheap way to ask, so it is taken on trust."""
    try:
        with open(f"/proc/{pid}/stat", encoding="ascii", errors="replace") as f:
            return int(f.read().rsplit(")", 1)[1].split()[1]) == os.getpid()
    except FileNotFoundError:
        return not os.path.isdir("/proc/self")
    except (OSError, ValueError, IndexError):
        return False


def _autogroup(pid: int) -> str:
    try:
        with open(f"/proc/{pid}/autogroup", encoding="ascii") as f:
            return f.read().split()[0]
    except (OSError, IndexError):
        return ""


def _lower_autogroup(pid: int, nice: int) -> None:
    """The session group of `pid` at `nice`, unless it is the server's own group (that would lower the server)."""
    group = _autogroup(pid)
    if not group or group == _autogroup(os.getpid()):
        return
    try:
        with open(f"/proc/{pid}/autogroup", "w", encoding="ascii") as f:
            f.write(str(nice))
    except OSError:
        pass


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
        todo, seen, ok = [pid], set(), False
        while todo and len(seen) < MAX_PROCESSES:
            cur = todo.pop()
            if cur in seen:
                continue
            seen.add(cur)
            reached = _lower_threads(cur, nice)
            if cur == pid:
                ok = reached
            _lower_autogroup(cur, nice)
            todo += _children(cur)
        return ok
    except Exception:  # noqa: BLE001 - a priority is never worth a failed turn
        return False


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
