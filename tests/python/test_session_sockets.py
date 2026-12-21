"""An open WebSocket ends with the sign-in session that opened it (2026-12-21).

    python tests/run.py session_sockets

Contract:
1. The middleware (session_sockets.SessionSockets) leaves alone what it does not follow: a scope that is not a
   socket, and a socket with no session key, get the very `receive` and `send` they came with.
2. A followed socket is watched from its accept. When its session is over the route's pending `receive` gets
   `websocket.disconnect` (1008), the close goes to the client once, a later `send` raises OSError (Starlette's
   "client gone"), the route's own close is swallowed, and nothing stays registered.
3. It is told at once (`poke`, from any thread) and also looks by itself every CHECK_EVERY seconds.
4. A `receive` the route gave up on (a wait with a timeout) loses no message.
5. config: `session_key_alive` answers like `valid_session` but changes nothing; every change of the store calls
   the listeners; `live_session_key` is "" for anything that is not a live session.
6. The real app: sign-out, a removed device, "sign out my other devices", a locked account and expiry each close
   the sockets of that session and only those; a renewed session keeps its socket; with sign-in off nothing is
   followed.
7. A real uvicorn server: the client gets close code 1008, the route sees an ordinary disconnect, a neighbour
   socket of another session stays open.
8. /ws/terminal: a page gone before the first message no longer leaves a viewer attached (that shell was never
   reaped). browser_panel: the idle stop starts with the browser even when a later start-up step fails.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import tempfile
import threading
import time

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-session-sockets-")
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"
os.environ["JAVIS_BROWSER"] = "1"

from fastapi.testclient import TestClient                   # noqa: E402
from starlette.websockets import WebSocketDisconnect        # noqa: E402
import access            # noqa: E402
import accounts          # noqa: E402
import config as c       # noqa: E402
import main              # noqa: E402
import session_sockets as ss   # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {detail}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


ss.CHECK_EVERY = 0.1        # the periodic look, fast enough for a test


# ---------------------------------------------------------------------------------------------------------------
# 1-4. The middleware alone, driven by hand.
# ---------------------------------------------------------------------------------------------------------------
class Wire:
    """The server side below the middleware: a queue of client messages and a list of what was sent."""

    def __init__(self):
        self.inbox = asyncio.Queue()
        self.sent = []
        self.receives = 0
        self.fail_send = None

    async def receive(self):
        self.receives += 1
        return await self.inbox.get()

    async def send(self, message):
        if self.fail_send:
            raise self.fail_send
        self.sent.append(message)


def socket_scope(cookie=""):
    headers = [(b"cookie", f"javis_session={cookie}".encode())] if cookie else []
    return {"type": "websocket", "path": "/ws", "headers": headers, "query_string": b""}


async def idle() -> bool:
    """True when nothing but the caller is still running on this loop."""
    await asyncio.sleep(0.02)
    return not [t for t in asyncio.all_tasks() if t is not asyncio.current_task() and not t.done()]


async def middleware_checks():
    live = {"k1": True}
    seen = {}

    async def passing_app(scope, receive, send):
        seen["receive"], seen["send"] = receive, send

    mw = ss.SessionSockets(passing_app, session_key=lambda conn: conn.cookies.get("javis_session", ""),
                           alive=lambda key: live.get(key, False))
    w = Wire()
    await mw({"type": "http"}, w.receive, w.send)
    check("1. a scope that is not a socket is passed through untouched", seen["receive"] == w.receive
          and seen["send"] == w.send)
    await mw(socket_scope(), w.receive, w.send)
    check("1. a socket with no session is passed through untouched", seen["receive"] == w.receive
          and seen["send"] == w.send and ss.watched() == 0)

    def raising_key(conn):
        raise ValueError("no")
    await ss.SessionSockets(passing_app, session_key=raising_key, alive=lambda k: True)(socket_scope("k1"), w.receive,
                                                                                        w.send)
    check("1. a key that cannot be read means not followed", seen["receive"] == w.receive)

    # 2. A followed socket, ended by a poke. The periodic look is out of reach here, so only the poke can do it.
    ss.CHECK_EVERY = 60
    log = {}

    async def route(scope, receive, send):
        await send({"type": "websocket.accept"})
        log["watched_after_accept"] = ss.watched()
        log["first"] = await receive()
        log["second"] = await receive()             # still waiting when the session ends
        log["second_at"] = time.monotonic()
        try:
            await send({"type": "websocket.send", "text": "late"})
            log["late_send"] = "sent"
        except OSError as e:
            log["late_send"] = type(e).__name__
        await send({"type": "websocket.close", "code": 1000})      # the route closing on its way out
        log["third"] = await receive()

    mw = ss.SessionSockets(route, session_key=lambda conn: conn.cookies.get("javis_session", ""),
                           alive=lambda key: live.get(key, False))
    w = Wire()
    task = asyncio.create_task(mw(socket_scope("k1"), w.receive, w.send))
    await w.inbox.put({"type": "websocket.receive", "text": "hi"})
    await asyncio.sleep(0.05)
    check("2. watched from the accept", log.get("watched_after_accept") == 1 and ss.watched() == 1)
    check("2. messages reach the route", log.get("first") == {"type": "websocket.receive", "text": "hi"})
    ss.poke()
    await asyncio.sleep(0.05)
    check("2. a poke for a live session closes nothing", not task.done() and "second" not in log)
    live["k1"] = False
    poked = {}

    def poke_later():
        time.sleep(0.05)
        poked["at"] = time.monotonic()
        ss.poke()

    threading.Thread(target=poke_later).start()     # 3. from another thread, as a sign-out request does
    await asyncio.sleep(1.0)        # this loop is asleep when the poke comes: only a thread-safe wake-up reaches it
    await asyncio.wait_for(task, 2)
    check("3. a poke from another thread wakes a sleeping loop at once", log["second_at"] - poked["at"] < 0.5,
          str(log.get("second_at", 0) - poked.get("at", 0)))
    check("2. the pending receive gets a disconnect with 1008", (log.get("second") or {}).get("type")
          == "websocket.disconnect" and log["second"].get("code") == 1008, str(log.get("second")))
    closes = [m for m in w.sent if m.get("type") == "websocket.close"]
    check("2. the client is closed once, with 1008", len(closes) == 1 and closes[0].get("code") == 1008, str(w.sent))
    check("2. a later send raises OSError", log.get("late_send") == "OSError", str(log.get("late_send")))
    check("2. nothing is sent after the close", w.sent[-1].get("type") == "websocket.close")
    check("2. a later receive is a disconnect too", (log.get("third") or {}).get("type") == "websocket.disconnect")
    check("2. nothing stays registered", ss.watched() == 0)
    check("2. ... and no task is left running", await idle())

    async def leaving_route(scope, receive, send):
        await send({"type": "websocket.accept"})

    w = Wire()
    await ss.SessionSockets(leaving_route, session_key=lambda conn: "k1", alive=lambda key: True)(
        socket_scope("k1"), w.receive, w.send)
    check("2. a route that ends by itself takes its watcher with it", ss.watched() == 0 and await idle())

    # Two receives at once (no route does it today) each get their own message, as without the middleware.
    pair = {}

    async def double_route(scope, receive, send):
        await send({"type": "websocket.accept"})
        pair["got"] = sorted(m["text"] for m in await asyncio.gather(receive(), receive()))

    w = Wire()
    task = asyncio.create_task(ss.SessionSockets(double_route, session_key=lambda conn: "k1",
                                                 alive=lambda key: True)(socket_scope("k1"), w.receive, w.send))
    await w.inbox.put({"type": "websocket.receive", "text": "one"})
    await w.inbox.put({"type": "websocket.receive", "text": "two"})
    await asyncio.wait_for(task, 2)
    check("2. two receives at once never share a message", pair.get("got") == ["one", "two"], str(pair))

    # A device handed a new session keeps its connections; they follow the new session from then on.
    live.update(old=True, new=False, old2=True)
    held = {}

    async def held_route(scope, receive, send):
        await send({"type": "websocket.accept"})
        held[scope["name"]] = await receive()

    mw = ss.SessionSockets(held_route, session_key=lambda conn: conn.scope["name"],
                           alive=lambda key: live.get(key, False))
    w1, w2 = Wire(), Wire()
    moved_task = asyncio.create_task(mw({**socket_scope(), "name": "old"}, w1.receive, w1.send))
    failed_task = asyncio.create_task(mw({**socket_scope(), "name": "old2"}, w2.receive, w2.send))
    await asyncio.sleep(0.05)
    with ss.handing_over("old") as moved_to:
        live.update(old=False, new=True)
        ss.poke()
        await asyncio.sleep(0.05)
        check("2. a session being handed over is not judged yet", not moved_task.done())
        moved_to("new")
    await asyncio.sleep(0.05)
    check("2. its connection lives on with the new session", not moved_task.done() and ss.watched() == 2)
    with ss.handing_over("old2"):
        await asyncio.sleep(0.02)
    await asyncio.sleep(0.05)
    check("2. a hand-over that moved nothing leaves a live session alone", not failed_task.done())
    with ss.handing_over("old2"):
        live["old2"] = False
        ss.poke()
        await asyncio.sleep(0.05)
        check("2. (held while the change runs)", not failed_task.done())
    await asyncio.wait_for(failed_task, 2)
    check("2. a hand-over that gave no new session ends the connection with the old one",
          held["old2"].get("type") == "websocket.disconnect")
    live["new"] = False
    ss.poke()
    await asyncio.wait_for(moved_task, 2)
    check("2. the moved connection ends with its new session", held["old"].get("type") == "websocket.disconnect"
          and ss.watched() == 0 and await idle())
    with ss.handing_over("") as moved_to:
        moved_to("new")
    check("2. a caller with no session hands nothing over", ss.watched() == 0)

    # 3. No poke at all: the periodic look.
    ss.CHECK_EVERY = 0.1
    live["k2"] = True
    got = {}

    async def waiting_route(scope, receive, send):
        await send({"type": "websocket.accept"})
        got["m"] = await receive()

    mw = ss.SessionSockets(waiting_route, session_key=lambda conn: conn.cookies.get("javis_session", ""),
                           alive=lambda key: live.get(key, False))
    w = Wire()
    task = asyncio.create_task(mw(socket_scope("k2"), w.receive, w.send))
    await asyncio.sleep(0.3)
    check("3. a live session survives several looks", not task.done())
    live["k2"] = False
    await asyncio.wait_for(task, 2)
    check("3. an end nobody reported is found by the periodic look", got["m"].get("type") == "websocket.disconnect"
          and ss.watched() == 0)
    check("3. the receive that was still waiting below is not left running", await idle())

    def broken_alive(key):
        raise RuntimeError("store unreadable")
    w = Wire()
    await asyncio.wait_for(ss.SessionSockets(waiting_route, session_key=lambda conn: "k9", alive=broken_alive)(
        socket_scope("k9"), w.receive, w.send), 2)
    check("3. a session that cannot be asked about counts as over", got["m"].get("type") == "websocket.disconnect")

    # 4. A receive given up on loses nothing.
    live["k3"] = True
    order = []
    gave_up = asyncio.Event()

    async def impatient_route(scope, receive, send):
        await send({"type": "websocket.accept"})
        for _ in range(3):
            try:
                await asyncio.wait_for(receive(), 0.05)
            except asyncio.TimeoutError:
                order.append("timeout")
        gave_up.set()
        order.append((await receive())["text"])
        order.append((await receive())["text"])

    mw = ss.SessionSockets(impatient_route, session_key=lambda conn: "k3", alive=lambda key: live.get(key, False))
    w = Wire()
    task = asyncio.create_task(mw(socket_scope("k3"), w.receive, w.send))
    await asyncio.wait_for(gave_up.wait(), 5)
    await w.inbox.put({"type": "websocket.receive", "text": "one"})
    await w.inbox.put({"type": "websocket.receive", "text": "two"})
    await asyncio.wait_for(task, 2)
    check("4. a receive given up on loses no message", order == ["timeout"] * 3 + ["one", "two"], str(order))
    check("4. ... and asks the server once per message, not once per try", w.receives == 2, str(w.receives))

    # A send that the server refuses for its own reason is not hidden.
    async def sending_route(scope, receive, send):
        await send({"type": "websocket.accept"})
        w.fail_send = RuntimeError("something else")
        await send({"type": "websocket.send", "text": "x"})

    w = Wire()
    try:
        await ss.SessionSockets(sending_route, session_key=lambda conn: "k3", alive=lambda key: True)(
            socket_scope("k3"), w.receive, w.send)
        check("2. an error of the server itself still surfaces", False)
    except RuntimeError as e:
        check("2. an error of the server itself still surfaces", str(e) == "something else" and ss.watched() == 0)


    # A message waiting for room in the write buffer while the session ends: the server refuses it with a
    # RuntimeError ("after sending 'websocket.close'"), which the route must see as the client being gone.
    live["k4"] = True
    room = asyncio.Event()
    late = {}

    class SlowWire(Wire):
        async def send(self, message):
            if message.get("type") == "websocket.send":
                await room.wait()
                raise RuntimeError("Unexpected ASGI message 'websocket.send', after sending 'websocket.close'.")
            self.sent.append(message)

    async def writing_route(scope, receive, send):
        await send({"type": "websocket.accept"})
        try:
            await send({"type": "websocket.send", "text": "big"})
            late["send"] = "sent"
        except OSError:
            late["send"] = "OSError"
        except RuntimeError:
            late["send"] = "RuntimeError"

    w = SlowWire()
    mw = ss.SessionSockets(writing_route, session_key=lambda conn: "k4", alive=lambda key: live.get(key, False))
    task = asyncio.create_task(mw(socket_scope("k4"), w.receive, w.send))
    await asyncio.sleep(0.05)
    live["k4"] = False
    ss.poke()
    await asyncio.sleep(0.05)
    room.set()
    await asyncio.wait_for(task, 2)
    check("2. a message caught in the write buffer by the close reads as the client being gone",
          late.get("send") == "OSError", str(late))


asyncio.run(middleware_checks())

# ---------------------------------------------------------------------------------------------------------------
# 5. config
# ---------------------------------------------------------------------------------------------------------------
cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau123")))}
c.write_settings(cfg)
access.set_provider(lambda q: True, "test")
accounts.create("lan", "Lan", password="riengtu123")

calls = []
c.on_sessions_changed(lambda: calls.append(1))
tok = c.new_session()
key = c.live_session_key(tok)
check("5. a live session has a key, and it is not the token", len(key) == 64 and key != tok and tok not in key)
check("5. ... and is alive", c.session_key_alive(key))
check("5. starting a session tells the listeners", len(calls) >= 1)
check("5. no key for a made-up token or none", c.live_session_key("made-up") == "" and c.live_session_key("") == ""
      and not c.session_key_alive("") and not c.session_key_alive("0" * 64))
n = len(calls)
c.drop_session(tok)
check("5. ending it tells the listeners, and it is no longer alive", len(calls) > n and not c.session_key_alive(key))
tok = c.new_session()
key = c.live_session_key(tok)
c.SESSIONS[key] = time.time() - c._SESSION_TTL - 60
check("5. an expired session is not alive", not c.session_key_alive(key))
check("5. ... and asking removed nothing", key in c.SESSIONS)
c.SESSIONS[key] = time.time()
check("5. (it lives again with a fresh timestamp)", c.session_key_alive(key) and c.valid_session(tok))
lan_tok = c.new_session(user="lan")
lan_key = c.live_session_key(lan_tok)
accounts.set_status("lan", accounts.LOCKED)
check("5. the session of a locked account is not alive", not c.session_key_alive(lan_key))
accounts.set_status("lan", accounts.ACTIVE)
c.drop_session(tok)


# ---------------------------------------------------------------------------------------------------------------
# 6. The real app
# ---------------------------------------------------------------------------------------------------------------
def client(token=""):
    cl = TestClient(main.app)
    if token:
        cl.cookies.set("javis_session", token)
    return cl


def ping(ws) -> bool:
    ws.send_text(json.dumps({"action": "ping"}))
    for _ in range(50):
        if ws.receive_json().get("type") == "pong":
            return True
    return False


def closed_code(ws):
    """The close code the client gets, reading past whatever the route still had to say. None = still open."""
    box = {}

    def read():
        try:
            for _ in range(200):
                m = ws.receive()
                if m.get("type") == "websocket.close":
                    box["code"] = m.get("code")
                    return
        except WebSocketDisconnect as e:
            box["code"] = e.code
        except Exception as e:  # noqa: BLE001
            box["error"] = repr(e)

    t = threading.Thread(target=read, daemon=True)
    t.start()
    t.join(5)
    return box.get("code")


def opened(ws) -> bool:
    return ws.receive_json().get("type") == "hello"


# Sign-out, through the real route. The periodic look is put out of reach for this part, so what closes these
# sockets is the store reporting its change, at once.
ss.CHECK_EVERY = 60
tok = c.new_session()
other_tok = c.new_session()
cl, other = client(tok), client(other_tok)
with cl.websocket_connect("/ws") as ws, other.websocket_connect("/ws") as ws2:
    check("6. both sockets open and are followed", opened(ws) and opened(ws2) and ss.watched() == 2, str(ss.watched()))
    r = cl.post("/auth/logout")
    check("6. sign-out answers", r.status_code == 200, r.text[:200])
    started = time.time()
    check("6. sign-out closes that session's socket with 1008", closed_code(ws) == 1008)
    check("6. ... at once, not at the next periodic look", time.time() - started < 3)
    check("6. ... and leaves the other device's socket working", ping(ws2))
    # A renewed session keeps its key, and its socket.
    okey = c.live_session_key(other_tok)
    c.SESSIONS[okey] = time.time() - c._SESSION_RENEW_AFTER - 60
    check("6. (the other session is renewed)", c.renew_session(other_tok))
    time.sleep(0.3)
    check("6. a renewed session keeps its socket", ping(ws2) and ss.watched() == 1, str(ss.watched()))
    # Its device is removed from the device list.
    c._drop_key(okey)
    check("6. a removed device loses its socket", closed_code(ws2) == 1008)
time.sleep(0.2)
check("6. nothing stays registered afterwards", ss.watched() == 0, str(ss.watched()))
try:
    with client(tok).websocket_connect("/ws") as ws:
        ws.receive_json()
    check("6. the ended session cannot open a new socket", False)
except Exception:  # noqa: BLE001
    check("6. the ended session cannot open a new socket", True)

# "Sign out my other devices" and a locked account, each reported at once too.
keep_tok, gone_tok, lan_tok = c.new_session(), c.new_session(), c.new_session(user="lan")
with client(keep_tok).websocket_connect("/ws") as keep_ws, client(gone_tok).websocket_connect("/ws") as gone_ws, \
        client(lan_tok).websocket_connect("/ws") as lan_ws:
    check("6. three sockets open, one of another account", opened(keep_ws) and opened(gone_ws) and opened(lan_ws)
          and ss.watched() == 3, str(ss.watched()))
    c.clear_sessions(keep=keep_tok, user="owner")
    check("6. signing out the other devices closes their sockets", closed_code(gone_ws) == 1008)
    check("6. ... not the socket of the device that asked", ping(keep_ws))
    check("6. ... nor another account's", ping(lan_ws))
    accounts.set_status("lan", accounts.LOCKED)
    check("6. locking an account closes its socket", closed_code(lan_ws) == 1008)
    check("6. ... and nobody else's", ping(keep_ws))
accounts.set_status("lan", accounts.ACTIVE)
c.drop_session(keep_tok)


def new_cookie(response) -> str:
    for part in response.headers.get("set-cookie", "").split(";"):
        if part.strip().startswith("javis_session="):
            return part.strip().split("=", 1)[1]
    return ""


# The device that changes the password keeps its sockets (they move to its new session); every other device of
# the account loses its own.
me_tok, their_tok = c.new_session(), c.new_session()
me = client(me_tok)
with me.websocket_connect("/ws") as my_ws, client(their_tok).websocket_connect("/ws") as their_ws:
    check("6. two devices of the owner are connected", opened(my_ws) and opened(their_ws))
    r = me.post("/auth/password", data={"current_password": "sai-mat-khau", "password": "matkhau-moi-456"})
    check("6. a wrong current password changes nothing", r.status_code == 401 and c.valid_session(me_tok)
          and ping(my_ws) and ping(their_ws), r.text[:200])
    r = me.post("/auth/password", data={"current_password": "matkhau123", "password": "matkhau-moi-456"})
    fresh = new_cookie(r)
    check("6. the password change ends the old session and gives this device a new one", r.status_code == 200
          and not c.valid_session(me_tok) and c.valid_session(fresh) and fresh != me_tok, r.text[:200])
    check("6. ... the other device loses its socket", closed_code(their_ws) == 1008)
    check("6. ... the device that changed it keeps its own", ping(my_ws))
    c.drop_session(fresh)
    check("6. ... which now ends with the new session", closed_code(my_ws) == 1008)
lan_tok = c.new_session(user="lan")
lan = client(lan_tok)
with lan.websocket_connect("/ws") as lan_ws:
    check("6. the account's socket opens (before its password change)", opened(lan_ws))
    r = lan.post("/me/password", json={"current_password": "riengtu123", "password": "doi-moi-789a"})
    fresh = new_cookie(r)
    check("6. an account changing its own password gets a new session", r.status_code == 200
          and not c.valid_session(lan_tok) and c.valid_session(fresh), r.text[:200])
    time.sleep(0.2)
    check("6. ... and keeps its socket", ping(lan_ws))
    c.drop_session(fresh)
    check("6. ... until that session ends", closed_code(lan_ws) == 1008)

# Expiry: nobody reports it, the periodic look finds it.
ss.CHECK_EVERY = 0.1
old_tok = c.new_session()
with client(old_tok).websocket_connect("/ws") as old_ws:
    check("6. (a socket to let expire)", opened(old_ws))
    c.SESSIONS[c.live_session_key(old_tok)] = time.time() - c._SESSION_TTL - 60
    check("6. an expired session loses its socket without anyone reporting it", closed_code(old_ws) == 1008)
time.sleep(0.2)
check("6. nothing stays registered afterwards (2)", ss.watched() == 0, str(ss.watched()))

# An account store that says no without the session being removed (changed some other way).
lan_tok = c.new_session(user="lan")
with client(lan_tok).websocket_connect("/ws") as lan_ws:
    check("6. the account's socket opens", opened(lan_ws))
    real_usable = accounts.usable
    accounts.usable = lambda user_id: False if str(user_id) == "lan" else real_usable(user_id)
    try:
        check("6. an account that stopped being usable loses its socket", closed_code(lan_ws) == 1008)
    finally:
        accounts.usable = real_usable
c.drop_session(lan_tok)

# Sign-in turned off while a socket is open: it is left alone. And with sign-in off nothing is followed.
tok = c.new_session()
real_gate = c.gate_active
with client(tok).websocket_connect("/ws") as ws:
    check("6. a socket opens with sign-in on", opened(ws) and ss.watched() == 1)
    c.gate_active = lambda: False
    try:
        c.clear_sessions()
        time.sleep(0.4)
        check("6. sign-in turned off: the open socket is left alone", ping(ws))
        conn = type("Conn", (), {"cookies": {"javis_session": c.new_session()}})()
        check("6. with sign-in off a handshake is not followed, live cookie or not",
              main._socket_session_key(conn) == "")
    finally:
        c.gate_active = real_gate


# ---------------------------------------------------------------------------------------------------------------
# 7. A real server
# ---------------------------------------------------------------------------------------------------------------
async def real_server_checks():
    import uvicorn
    import websockets
    from websockets.asyncio.client import connect
    from starlette.applications import Starlette
    from starlette.routing import WebSocketRoute

    live = {"a": True, "b": True}
    seen = {}

    async def echo(ws):
        name = ws.cookies.get("javis_session", "")
        await ws.accept()
        try:
            while True:
                await ws.send_text("echo:" + await ws.receive_text())
        except WebSocketDisconnect as e:
            seen[name] = ("disconnect", e.code)
            try:
                await ws.send_text("after")
                seen[name + ":after"] = "sent"
            except WebSocketDisconnect:
                seen[name + ":after"] = "WebSocketDisconnect"
            except Exception as e2:  # noqa: BLE001
                seen[name + ":after"] = type(e2).__name__

    app = Starlette(routes=[WebSocketRoute("/ws", echo)])
    app.add_middleware(ss.SessionSockets, session_key=lambda conn: conn.cookies.get("javis_session", ""),
                       alive=lambda key: live.get(key, False))
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="critical"))
    serving = asyncio.create_task(server.serve())
    for _ in range(200):
        if server.started:
            break
        await asyncio.sleep(0.02)
    port = server.servers[0].sockets[0].getsockname()[1]
    url = f"ws://127.0.0.1:{port}/ws"
    try:
        a = await connect(url, additional_headers={"Cookie": "javis_session=a"})
        b = await connect(url, additional_headers={"Cookie": "javis_session=b"})
        await a.send("1")
        await b.send("2")
        check("7. both real sockets work", await a.recv() == "echo:1" and await b.recv() == "echo:2"
              and ss.watched() == 2)
        live["a"] = False
        ss.poke()
        try:
            await asyncio.wait_for(a.recv(), 3)
            check("7. the client of the ended session is closed with 1008", False)
        except websockets.ConnectionClosed as e:
            code = e.rcvd.code if e.rcvd else None
            check("7. the client of the ended session is closed with 1008", code == 1008, str(code))
        for _ in range(100):
            if "a:after" in seen:
                break
            await asyncio.sleep(0.02)
        check("7. the route sees an ordinary disconnect", seen.get("a", ("", 0))[0] == "disconnect", str(seen))
        check("7. ... and a later send is a disconnect too, not a server error", seen.get("a:after")
              == "WebSocketDisconnect", str(seen))
        await b.send("3")
        check("7. the neighbour of another session still works", await asyncio.wait_for(b.recv(), 3) == "echo:3")
        await b.close()
        for _ in range(100):
            if ss.watched() == 0:
                break
            await asyncio.sleep(0.02)
        check("7. a client that leaves by itself is forgotten", ss.watched() == 0 and seen.get("b", ("", 0))[0]
              == "disconnect", str(seen))
    finally:
        server.should_exit = True
        await asyncio.wait_for(serving, 10)


try:
    import websockets.asyncio.client  # noqa: F401
    asyncio.run(real_server_checks())
except ImportError:
    print("skip 7. no websockets client library here")


# ---------------------------------------------------------------------------------------------------------------
# 8. What a dropped socket used to leave behind
# ---------------------------------------------------------------------------------------------------------------
class GonePage:
    """A page that is there for the handshake and gone before the first message."""

    def __init__(self, token):
        self.cookies = {"javis_session": token}
        self.closed = False

    async def accept(self):
        pass

    async def send_text(self, text):
        raise WebSocketDisconnect(code=1006)

    async def receive_text(self):
        raise WebSocketDisconnect(code=1006)

    async def close(self, code=1000):
        self.closed = True


async def terminal_checks():
    import terminal
    tok = c.new_session()
    before = set(terminal.KHO._phien)
    try:
        await main.terminal_ws(GonePage(tok), session="", brain="brain", cols=80, rows=24)
    except WebSocketDisconnect:
        pass
    new = [p for sid, p in terminal.KHO._phien.items() if sid not in before]
    check("8. the terminal opened a shell for that page", len(new) == 1, str(len(new)))
    if new:
        p = new[0]
        check("8. a page gone before the first message is no longer counted as watching", p.so_nguoi_xem() == 0
              and p.roi_luc > 0, f"viewers {p.so_nguoi_xem()} left_at {p.roi_luc}")
        p.roi_luc = time.time() - terminal.REAP_GIAY - 5
        terminal.KHO.don()
        check("8. ... so the reaper closes its shell", terminal.KHO.lay(p.id) is None)
    terminal.KHO.dong_het()
    c.drop_session(tok)


if os.name != "nt" and os.path.exists("/bin/sh"):
    asyncio.run(terminal_checks())
else:
    print("skip 8. terminal: no POSIX shell here")


async def panel_checks():
    import types
    from pathlib import Path
    import browser_panel
    from cdp_client import CdpError

    state = Path(os.environ["JAVIS_STATE_DIR"])
    panel = browser_panel.BrowserPanel(browser_panel.PanelDeps(state_dir=lambda: state, javis_port=lambda: 7777))
    kept = (browser_panel.find_executable, browser_panel.mem_available_mb)
    browser_panel.find_executable = lambda: ("/fake/chromium", "chromium")
    browser_panel.mem_available_mb = lambda: 4000

    class Quiet:
        closed = asyncio.Event()

        async def call_quiet(self, *a, **k):
            return None

    async def fake_launch(path, kind):
        return types.SimpleNamespace(proc=types.SimpleNamespace(pid=1), conn=Quiet(), context="c", kind=kind)

    async def no_logins():
        return None

    async def failing_restore():
        raise CdpError("Target.createTarget: no answer in 20s")

    async def never(run):
        await asyncio.sleep(3600)

    panel._launch, panel._preload_logins, panel._restore_tabs, panel._watch = (fake_launch, no_logins,
                                                                             failing_restore, never)
    try:
        try:
            await panel.ensure_started()
            check("8. (the start-up step fails as arranged)", False)
        except CdpError:
            check("8. (the start-up step fails as arranged)", panel._run is not None)
        task = panel._idle_task
        check("8. a browser that started has its idle stop, whatever failed after", task is not None
              and not task.done())
        if task is not None:
            task.cancel()
    finally:
        browser_panel.find_executable, browser_panel.mem_available_mb = kept
        for t in asyncio.all_tasks():
            if t is not asyncio.current_task():
                t.cancel()


asyncio.run(panel_checks())

if _fails:
    raise SystemExit(f"\nFAIL {len(_fails)} test: {_fails}")
print("\nALL OK")
