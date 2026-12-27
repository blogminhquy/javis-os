"""How the Browser page's picture and input keep pace with the owner's link (used by browser_panel.py).

Three small parts, none of which knows about Chromium or the WebSocket, so each is tested on its own:

- FramePacer says when the next frame may leave. Waiting for each frame to be drawn before sending the next one caps
  the picture at one frame per round trip (3 a second at 180 ms), so several frames travel at once. Sending as fast
  as Chromium draws would fill the link's buffers and every click would show later and later, so a frame leaves only
  when the one before it should have crossed the link. The pacer learns the round trip from small pings and the speed
  from how long each frame took.
- pick_level chooses how heavy a frame may be: full quality on a still page, smaller frames while the page moves on a
  link too slow to carry full ones.
- InputQueue merges what piles up while the page is busy: a second of scrolling becomes one scroll, not ninety.
"""
from __future__ import annotations

import asyncio
from collections import deque
from typing import Optional

MAX_IN_FLIGHT = 8
START_RATE = 2_000_000.0         # bytes a second assumed until the first frames were measured
MIN_FRAME_S = 0.001
STALL_S = 0.25                   # a frame this late means the link stopped: wait for its ack, send nothing more
PING_EVERY_S = 2.0
FPS_ACTIVE = 40                  # while the owner uses the page
FPS_PASSIVE = 24                 # a page that moves by itself (a banner, a video) with nobody touching it
ACTIVE_S = 3.0

# (JPEG quality, share of the page size, size of such a frame next to the first one), best first.
LEVELS = ((60, 1.0, 1.0), (60, 0.75, 0.54), (45, 0.6, 0.33), (35, 0.5, 0.22))
STILL_LOW = (40, 1.0, 0.79)      # a still page on a very slow link: full size, coarser
MOVING_FRAME_S = 0.045           # what one frame may take to cross while the page moves
STILL_FRAME_S = 0.25


class FramePacer:
    """One dashboard connection's link: round trip, speed, and the frames now crossing it."""

    def __init__(self):
        self.rtt: Optional[float] = None
        self.rate = START_RATE
        self._rtts: deque = deque(maxlen=8)
        self._took: deque = deque(maxlen=8)     # (bytes, seconds) of the last frames
        self._flying: deque = deque()           # (seq, bytes, sent at), oldest first
        self._last_ack = 0.0
        self._last_sent = 0.0
        self._pings: dict = {}
        self._ping_id = 0
        self._ping_at = 0.0

    @property
    def in_flight(self) -> int:
        return len(self._flying)

    # ---- round trip ----
    def ping(self, now: float) -> Optional[int]:
        """The id of a ping to send now, or None while the last one is recent."""
        if self._ping_id and now - self._ping_at < PING_EVERY_S:
            return None
        self._ping_id += 1
        self._ping_at = now
        self._pings = {k: v for k, v in self._pings.items() if now - v < 30}
        self._pings[self._ping_id] = now
        return self._ping_id

    def pong(self, ping_id, now: float) -> None:
        sent = self._pings.pop(ping_id, None) if isinstance(ping_id, int) else None
        if sent is None:
            return
        # A ping can sit behind a frame on its way: the shortest recent one is the link itself.
        self._rtts.append(max(0.0005, now - sent))
        self.rtt = min(self._rtts)

    # ---- frames ----
    def sent(self, seq: int, size: int, now: float) -> None:
        self._flying.append((seq, size, now))
        self._last_sent = now

    def acked(self, seq, now: float) -> bool:
        """The dashboard drew (or skipped) frame `seq`. False for a frame that is not out: a stale or forged ack."""
        if not any(f[0] == seq for f in self._flying):
            return False
        while self._flying:
            fseq, size, sent = self._flying.popleft()
            if fseq == seq:
                break
        if self.rtt is not None:
            began = max(self._last_ack, sent + self.rtt)
            self._took.append((size, max(MIN_FRAME_S, now - began)))
            self.rate = sum(b for b, _ in self._took) / sum(s for _, s in self._took)
        self._last_ack = now
        return True

    def wait(self, now: float, gap: float) -> Optional[float]:
        """Seconds until the next frame may leave: 0 is now, None means only the next ack can tell."""
        rest = max(0.0, self._last_sent + gap - now) if self._last_sent else 0.0
        if not self._flying:
            return rest
        if self.rtt is None or len(self._flying) >= MAX_IN_FLIGHT:
            return None         # no ping answered yet: one frame at a time
        done = self._last_ack
        for i, (_, size, sent) in enumerate(self._flying):
            done = max(done, sent + self.rtt) + size / self.rate
            if i == 0:
                if now - done > STALL_S:
                    return None
                done = max(done, now)
        return max(rest, done - self.rtt - now)


def frame_gap(now: float, last_used: float) -> float:
    return 1.0 / (FPS_ACTIVE if now - last_used < ACTIVE_S else FPS_PASSIVE)


def pick_level(full_bytes: float, rate: float, moving: bool, current: tuple = LEVELS[0]) -> tuple:
    """The level for the next frames. `full_bytes`: what a frame of this page weighs at LEVELS[0]. A heavier level
    than the current one needs a quarter to spare, so a link at the edge does not flip back and forth."""
    if not full_bytes or rate <= 0:
        return current
    if not moving:
        limit = STILL_FRAME_S * (0.75 if current == STILL_LOW else 1.0)
        return LEVELS[0] if full_bytes / rate <= limit else STILL_LOW
    for level in LEVELS:
        limit = MOVING_FRAME_S * (0.75 if level[2] > current[2] and current in LEVELS else 1.0)
        if full_bytes * level[2] / rate <= limit:
            return level
    return LEVELS[-1]


def _soft(msg: dict) -> str:
    """The kind of a packet that a later one of the same kind may replace, "" for one that must arrive as sent."""
    kind = msg.get("type")
    if kind == "wheel":
        return "wheel"
    if kind == "mouse" and msg.get("kind") == "move" and not msg.get("pressed"):
        return "move"
    return ""


def _number(v) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return 0.0
    return f if -1e6 < f < 1e6 else 0.0


class InputQueue:
    """The owner's input for one viewer, in order. A wheel adds to the wheel still waiting, a pointer move replaces
    the one still waiting; clicks, keys and text are never merged and nothing moves past them."""

    MAX = 500

    def __init__(self):
        self._items: deque = deque()
        self._ready = asyncio.Event()

    def __len__(self) -> int:
        return len(self._items)

    def put(self, msg: dict) -> None:
        if not self._merge(msg) and len(self._items) < self.MAX:
            self._items.append(msg)
        self._ready.set()

    def _merge(self, msg: dict) -> bool:
        if not self._items:
            return False
        last = self._items[-1]
        if msg.get("to") != last.get("to"):
            return False                # the page and an extension's popup: two places
        if msg.get("type") == last.get("type") and msg.get("kind") == last.get("kind") == "move" and (
                msg.get("type") == "touch" or (msg.get("pressed") and last.get("pressed")
                                               and msg.get("button") == last.get("button"))):
            self._items[-1] = msg       # a drag or a finger: only where it is now matters
            return True
        soft = _soft(msg)
        if not soft:
            return False
        for i in range(len(self._items) - 1, -1, -1):
            old = self._items[i]
            kind = _soft(old)
            if not kind or old.get("to") != msg.get("to"):
                return False
            if kind != soft:
                continue
            if soft == "wheel":
                if msg.get("mods") != old.get("mods"):
                    return False
                msg = {**msg, "dx": _number(old.get("dx")) + _number(msg.get("dx")),
                       "dy": _number(old.get("dy")) + _number(msg.get("dy"))}
            self._items[i] = msg
            return True
        return False

    async def get(self) -> dict:
        while not self._items:
            self._ready.clear()
            await self._ready.wait()
        return self._items.popleft()
