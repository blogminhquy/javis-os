"""A small Chrome DevTools Protocol client for the Browser page (browser_panel.py).

Why not Playwright: the Browser page needs only a handful of CDP commands (tabs, screencast, input, cookies), the
Python Playwright package is not a dependency of Javis, and the Playwright MCP the AI drives is a separate browser
on purpose (docs/dev/2026-12-trinh-duyet-tren-javis-spec.txt, D1 and D6).

Two transports:
- PipeTransport (Linux, macOS): `--remote-debugging-pipe`. Chromium reads commands on fd 3 and writes replies on
  fd 4, each message a JSON text ended by a NUL byte. No network port is opened, so no other process on the
  machine can attach to the browser and read its cookies.
- WebSocketTransport (Windows, where fd 3/4 cannot be handed to a child): `--remote-debugging-port=0` on
  127.0.0.1, the port read from DevToolsActivePort in the profile folder.

One CdpConnection carries every session in "flat" mode: a command or event for a tab carries its sessionId.
"""
from __future__ import annotations

import asyncio
import itertools
import json
import os
import sys
from typing import Awaitable, Callable, Optional

# A screencast frame of a 2x phone screen is a few hundred KB of base64; a cookie dump of a busy profile a few MB.
MAX_MESSAGE = 64 * 1024 * 1024
DEFAULT_TIMEOUT = 20.0


class CdpError(Exception):
    """A command failed: Chromium answered with an error, timed out, or the connection is gone."""

    def __init__(self, message: str, code: int = 0):
        super().__init__(message)
        self.code = code


class _PipeReader(asyncio.Protocol):
    def __init__(self, on_message: Callable[[bytes], None], on_close: Callable[[], None]):
        self._buf = bytearray()
        self._on_message = on_message
        self._on_close = on_close

    def data_received(self, data: bytes) -> None:
        self._buf += data
        while True:
            end = self._buf.find(b"\0")
            if end < 0:
                break
            msg = bytes(self._buf[:end])
            del self._buf[:end + 1]
            if msg:
                self._on_message(msg)
        if len(self._buf) > MAX_MESSAGE:
            # A message that never ends is a broken peer, not a big frame. Drop it rather than grow forever.
            self._buf.clear()

    def connection_lost(self, exc) -> None:
        self._on_close()


class PipeTransport:
    """Talks to a Chromium started with --remote-debugging-pipe through two OS pipes."""

    def __init__(self, read_fd: int, write_fd: int):
        self._read_fd = read_fd
        self._write_fd = write_fd
        self._writer = None
        self._read_transport = None
        self.on_message: Callable[[bytes], None] = lambda m: None
        self.on_close: Callable[[], None] = lambda: None

    async def start(self) -> None:
        loop = asyncio.get_running_loop()
        rf = os.fdopen(self._read_fd, "rb", buffering=0)
        wf = os.fdopen(self._write_fd, "wb", buffering=0)
        self._read_transport, _ = await loop.connect_read_pipe(
            lambda: _PipeReader(lambda m: self.on_message(m), lambda: self.on_close()), rf)
        self._writer, _ = await loop.connect_write_pipe(asyncio.Protocol, wf)

    async def send(self, text: str) -> None:
        if self._writer is None or self._writer.is_closing():
            raise CdpError("connection closed")
        self._writer.write(text.encode("utf-8") + b"\0")

    async def close(self) -> None:
        for t in (self._writer, self._read_transport):
            try:
                if t is not None:
                    t.close()
            except Exception:  # noqa: BLE001 - closing a pipe the child already closed
                pass


class WebSocketTransport:
    """Talks to a Chromium started with --remote-debugging-port=0 (Windows)."""

    def __init__(self, url: str):
        self._url = url
        self._ws = None
        self._task: Optional[asyncio.Task] = None
        self.on_message: Callable[[bytes], None] = lambda m: None
        self.on_close: Callable[[], None] = lambda: None

    async def start(self) -> None:
        import websockets
        self._ws = await websockets.connect(self._url, max_size=MAX_MESSAGE, ping_interval=None,
                                            open_timeout=10)
        self._task = asyncio.create_task(self._pump())

    async def _pump(self) -> None:
        try:
            async for raw in self._ws:
                self.on_message(raw.encode("utf-8") if isinstance(raw, str) else raw)
        except Exception:  # noqa: BLE001 - any end of the socket is the end of the browser
            pass
        finally:
            self.on_close()

    async def send(self, text: str) -> None:
        if self._ws is None:
            raise CdpError("connection closed")
        try:
            await self._ws.send(text)
        except Exception as e:  # noqa: BLE001
            raise CdpError(f"connection closed: {type(e).__name__}") from e

    async def close(self) -> None:
        try:
            if self._ws is not None:
                await self._ws.close()
        except Exception:  # noqa: BLE001
            pass
        if self._task is not None:
            self._task.cancel()


EventHandler = Callable[[str, dict, str], Optional[Awaitable[None]]]


class CdpConnection:
    """Request/response matching and event fan-out over one transport.

    `on_event(method, params, session_id)` is called for every event in arrival order. A handler may return a
    coroutine; it then runs as its own task so a slow handler never stalls the reader.
    """

    def __init__(self, transport, on_event: Optional[EventHandler] = None):
        self._t = transport
        self._ids = itertools.count(1)
        self._wait: dict = {}       # message id -> (future, session)
        self._on_event = on_event
        self.closed = asyncio.Event()
        self._tasks: set = set()
        transport.on_message = self._receive
        transport.on_close = self._closed

    async def start(self) -> None:
        await self._t.start()

    def _receive(self, raw: bytes) -> None:
        try:
            msg = json.loads(raw)
        except ValueError:
            return
        mid = msg.get("id")
        if mid is not None:
            fut, _ = self._wait.pop(mid, (None, ""))
            if fut is not None and not fut.done():
                fut.set_result(msg)
            return
        method = msg.get("method")
        if method == "Target.detachedFromTarget":
            self._fail("the page closed", (msg.get("params") or {}).get("sessionId") or "")
        if not method or self._on_event is None:
            return
        try:
            res = self._on_event(method, msg.get("params") or {}, msg.get("sessionId") or "")
        except Exception as e:  # noqa: BLE001 - one bad event must not kill the reader
            print(f"[browser] event {method} failed: {type(e).__name__}: {e}", file=sys.stderr)
            return
        if asyncio.iscoroutine(res):
            task = asyncio.ensure_future(res)
            self._tasks.add(task)
            task.add_done_callback(self._task_done)

    def _task_done(self, task: asyncio.Task) -> None:
        self._tasks.discard(task)
        if not task.cancelled() and task.exception() is not None:
            e = task.exception()
            if not isinstance(e, CdpError):
                print(f"[browser] event handler failed: {type(e).__name__}: {e}", file=sys.stderr)

    def _closed(self) -> None:
        if self.closed.is_set():
            return
        self.closed.set()
        self._fail("connection closed")

    def _fail(self, why: str, session: Optional[str] = None) -> None:
        """Nobody will answer what still waits (on one session, or at all): Chromium drops a command whose page closes."""
        for fut, at in list(self._wait.values()):
            if (session is None or at == session) and not fut.done():
                fut.set_exception(CdpError(why))

    async def call(self, method: str, params: Optional[dict] = None, session: str = "",
                   timeout: float = DEFAULT_TIMEOUT) -> dict:
        if self.closed.is_set():
            raise CdpError("connection closed")
        mid = next(self._ids)
        msg = {"id": mid, "method": method, "params": params or {}}
        if session:
            msg["sessionId"] = session
        fut = asyncio.get_running_loop().create_future()
        self._wait[mid] = (fut, session)
        try:
            await self._t.send(json.dumps(msg, ensure_ascii=False))
            reply = await asyncio.wait_for(fut, timeout)
        except asyncio.TimeoutError as e:
            raise CdpError(f"{method}: no answer in {timeout:g}s") from e
        finally:
            self._wait.pop(mid, None)
        err = reply.get("error")
        if err:
            raise CdpError(f"{method}: {err.get('message') or err}", int(err.get("code") or 0))
        return reply.get("result") or {}

    async def call_quiet(self, method: str, params: Optional[dict] = None, session: str = "",
                         timeout: float = DEFAULT_TIMEOUT) -> Optional[dict]:
        """Like call(), but a failure is None: for commands whose failure only means the tab is already gone."""
        try:
            return await self.call(method, params, session, timeout)
        except CdpError:
            return None

    async def close(self) -> None:
        await self._t.close()
        self._closed()
        for task in list(self._tasks):
            task.cancel()


# Run in a fresh interpreter between fork and Chromium: move the two pipe ends onto fd 3 and fd 4, close the
# originals, then exec the browser. Raised above 10 first so neither end is overwritten on its way to 3 or 4.
# argv[3] caps the size of any one file the browser writes, 0 for no cap. Python ignores SIGXFSZ and the browser
# inherits that, so a write past the cap is an error to it, not a signal that kills it.
_TRAMPOLINE = (
    "import fcntl, os, sys\n"
    "r, w, cap = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])\n"
    "if cap:\n"
    "    import resource\n"
    "    resource.setrlimit(resource.RLIMIT_FSIZE, (cap, cap))\n"
    "r2, w2 = fcntl.fcntl(r, fcntl.F_DUPFD, 10), fcntl.fcntl(w, fcntl.F_DUPFD, 10)\n"
    "os.dup2(r2, 3)\n"
    "os.dup2(w2, 4)\n"
    "for fd in {r, w, r2, w2} - {3, 4}:\n"
    "    os.close(fd)\n"
    "os.execv(sys.argv[4], sys.argv[4:])\n"
)


def pipe_launch_args(executable: str, flags: list, max_file: int = 0) -> tuple[list, int, int, int, int]:
    """argv plus the four pipe ends for a --remote-debugging-pipe launch without preexec_fn.

    Chromium wants the pipes exactly on fd 3 and fd 4. Python cannot map fds onto fixed numbers in the child except
    through preexec_fn, which is unsafe in a server with threads. A tiny Python trampoline does the mapping and then
    execs Chromium, so the browser keeps that pid and gets nothing else from it. (A shell would do it in one line,
    but dash, /bin/sh on Debian and Ubuntu, rejects fd numbers above 9: "Bad fd number" once the server has a few
    files open.)

    Returns (argv, child_read, child_write, parent_read, parent_write). The caller passes child_read and
    child_write in pass_fds and closes them after the launch.
    """
    cmd_r, cmd_w = os.pipe()     # parent writes commands -> child reads on fd 3
    res_r, res_w = os.pipe()     # child writes replies on fd 4 -> parent reads
    argv = [sys.executable, "-I", "-S", "-c", _TRAMPOLINE, str(cmd_r), str(res_w), str(int(max_file)),
            executable, *flags]
    return argv, cmd_r, res_w, res_r, cmd_w
