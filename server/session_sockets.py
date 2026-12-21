"""An open WebSocket ends with the sign-in session that opened it (2026-12-21).

Every socket route checks the session once, at the handshake. After that the connection stayed open for as long as
the browser kept it: signing out, removing a device, changing the password, locking an account or plain expiry ended
the session for HTTP, while a tab left open went on chatting, typing into the terminal or driving the browser panel.

`SessionSockets` is an ASGI middleware, so it covers every socket route, present and future, with no change to any
of them. For a handshake that carries a live session it remembers the store key of that session (a hash, never the
token) and watches it: woken at once by `poke()` whenever the session store changes, and every `CHECK_EVERY`
seconds for what changes without a word (expiry, an account store edited some other way). When the session is over
it closes the connection with code 1008, the code a refused handshake gets.

To the route this looks exactly like a client that went away: its pending `receive` gets `websocket.disconnect`
and a later `send` raises OSError, which Starlette turns into WebSocketDisconnect. So each route's own cleanup
runs, and whatever a route keeps alive on purpose after a disconnect (a chat turn in progress) is kept as before.

A connection with no session to follow (sign-in is off, or the route let it in some other way) is passed through
untouched.

A route that ends a session and gives the same device a new one in the same answer (a password change) wraps that
in `handing_over`: the device's open connections move to the new session instead of being cut off.
"""
import asyncio
import contextlib
import threading

CHECK_EVERY = 30.0          # seconds between two looks at a session nobody reported a change for
CLOSE_CODE = 1008           # policy violation: what a handshake without a session gets too
CLOSE_REASON = "session ended"

_lock = threading.Lock()
_open = {}                  # id(entry) -> entry, every watched connection of this process
_held = set()               # session keys being handed over right now: their connections are not judged yet


class _Entry:
    __slots__ = ("key", "loop", "wake", "over", "ended", "pending", "watcher", "receiving")

    def __init__(self, key, loop):
        self.key = key
        self.loop = loop
        self.wake = asyncio.Event()
        self.over = loop.create_future()     # done once the session is over: wakes a `receive` in progress
        self.ended = False
        self.pending = None                  # the route's `receive` still waiting below, kept across calls
        self.watcher = None
        self.receiving = asyncio.Lock()      # one `receive` at a time, so two callers never share a message


def poke():
    """The session store changed: look at every watched connection now. Safe from any thread."""
    with _lock:
        entries = list(_open.values())
    for entry in entries:
        try:
            entry.loop.call_soon_threadsafe(entry.wake.set)
        except RuntimeError:     # that loop is closed: its connections are gone with it
            pass


@contextlib.contextmanager
def handing_over(old_key):
    """For a route that ends the session `old_key` and gives the same device a new one in the same answer.
    Inside the block the connections of `old_key` are not judged; call the yielded function with the new session's
    key and they follow that one from then on. Left without that call (the change failed), they are judged by
    `old_key` again. An empty `old_key` (the caller had no session) does nothing."""
    moved = []
    if old_key:
        with _lock:
            _held.add(old_key)
    try:
        yield moved.append
    finally:
        if old_key:
            with _lock:
                _held.discard(old_key)
                if moved and moved[-1]:
                    for entry in _open.values():
                        if entry.key == old_key:
                            entry.key = moved[-1]
            poke()


def watched() -> int:
    """How many connections are being watched (for tests and diagnostics)."""
    with _lock:
        return len(_open)


class SessionSockets:
    """`session_key(connection)` -> the store key of the live session this handshake carries, or "" for a
    connection that is not followed. `alive(key)` -> is that session still one; it is asked often, so it must
    not change the store. An error in either counts as "not followed" and "over" respectively."""

    def __init__(self, app, session_key, alive):
        self.app = app
        self.session_key = session_key
        self.alive = alive

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "websocket":
            await self.app(scope, receive, send)
            return
        try:
            from starlette.requests import HTTPConnection
            key = self.session_key(HTTPConnection(scope)) or ""
        except Exception:      # noqa: BLE001 - cannot tell: the route's own check still decides the handshake
            key = ""
        if not key:
            await self.app(scope, receive, send)
            return
        loop = asyncio.get_running_loop()
        entry = _Entry(key, loop)
        gone = {"type": "websocket.disconnect", "code": CLOSE_CODE, "reason": CLOSE_REASON}

        async def guarded_receive():
            # The wait below must end when the session does, so it races the route's own `receive`. That one is
            # kept when this call is cancelled (a route waiting with a timeout): the next call picks it up, and no
            # message is lost in between.
            async with entry.receiving:
                if entry.ended:
                    return gone
                task = entry.pending or loop.create_task(receive())
                entry.pending = task
                await asyncio.wait({task, entry.over}, return_when=asyncio.FIRST_COMPLETED)
                if task.done():
                    entry.pending = None
                    return task.result()
                return gone

        async def guarded_send(message):
            kind = message.get("type")
            if entry.ended:
                if kind == "websocket.close":
                    return               # already closed from here
                raise OSError(CLOSE_REASON)
            try:
                await send(message)
            except RuntimeError:
                # A server that makes a send wait (for room in its write buffer) refuses it this way once the
                # close from here went out in between. uvicorn 0.51 never waits there; this is for one that does.
                if entry.ended:
                    raise OSError(CLOSE_REASON) from None
                raise
            if kind == "websocket.accept" and entry.watcher is None:
                with _lock:
                    _open[id(entry)] = entry
                entry.watcher = loop.create_task(self._watch(entry, send))

        try:
            await self.app(scope, guarded_receive, guarded_send)
        finally:
            with _lock:
                _open.pop(id(entry), None)
            for task in (entry.watcher, entry.pending):
                if task is not None and not task.done():
                    task.cancel()
            if entry.pending is not None and entry.pending.done() and not entry.pending.cancelled():
                entry.pending.exception()        # read, so asyncio does not report it as never retrieved
            if not entry.over.done():
                entry.over.cancel()

    async def _watch(self, entry, send):
        while True:
            entry.wake.clear()           # before the look: a change reported during it is not missed
            try:
                ok = entry.key in _held or bool(self.alive(entry.key))
            except Exception:            # noqa: BLE001 - cannot tell whether the session lives: it does not
                ok = False
            if not ok:
                break
            try:
                await asyncio.wait_for(entry.wake.wait(), CHECK_EVERY)
            except asyncio.TimeoutError:
                pass
        entry.ended = True
        if not entry.over.done():
            entry.over.set_result(None)
        try:
            await send({"type": "websocket.close", "code": CLOSE_CODE, "reason": CLOSE_REASON})
        except Exception:                # noqa: BLE001 - the client left first
            pass
