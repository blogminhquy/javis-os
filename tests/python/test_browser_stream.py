"""The Browser page keeps pace with the owner's link (server/browser_stream.py).

What the owner felt before: three pictures a second far from the server, and clicks that showed a second late once a
page had been scrolled. These tests keep the two rules that ended it: several frames travel at once but never more
than the link carries, and a burst of scrolling or pointer moves reaches Chromium as one.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401  - puts server/ on sys.path
import asyncio

import pytest

import browser_stream as bs


class Link:
    """A link with a round trip, a speed and a queue, and a dashboard that acks each frame when it has arrived."""

    def __init__(self, rtt, rate):
        self.rtt, self.rate, self.free = rtt, rate, 0.0
        self.acks = []          # (time the server hears it, seq)
        self.late = []          # how long each frame sat behind others on the link

    def send(self, now, seq, size):
        start = max(now, self.free)
        self.late.append(start - now)
        self.free = start + size / self.rate
        self.acks.append((self.free + self.rtt, seq))


def _run(rtt, rate, size, seconds=6.0, fps=60):
    """Chromium always has a new frame ready. Returns (frames a second, worst wait on the link after the start)."""
    p, link, now, seq = bs.FramePacer(), Link(rtt, rate), 100.0, 0
    p.ping(now)
    pong_at = now + rtt
    sent = 0
    while now < 100.0 + seconds:
        if pong_at and now >= pong_at:
            p.pong(1, now)
            pong_at = 0
        while link.acks and link.acks[0][0] <= now:
            p.acked(link.acks.pop(0)[1], now)
        wait = p.wait(now, 1 / fps)
        if wait is not None and wait <= 0.0005:
            seq += 1
            link.send(now, seq, size)
            p.sent(seq, size, now)
            sent += 1
        now += 0.001
    return sent / seconds, max(link.late[20:] or [0])


@pytest.mark.parametrize("rtt,rate,least", [(0.005, 5e6, 40), (0.06, 5e6, 40), (0.18, 5e6, 30)])
def test_a_long_round_trip_does_not_cap_the_picture(rtt, rate, least):
    fps, late = _run(rtt, rate, 40_000)
    assert fps >= least, "one frame per round trip again"
    assert late < 0.05, "frames pile up on the link, so every click shows late"


def test_a_slow_link_gets_what_it_carries_and_no_queue():
    fps, late = _run(0.06, 400_000, 40_000)
    assert 5 <= fps <= 11 and late < 0.15


def test_until_the_round_trip_is_known_one_frame_travels_at_a_time():
    p = bs.FramePacer()
    assert p.wait(1.0, 0.02) == 0.0
    p.sent(1, 1000, 1.0)
    assert p.wait(5.0, 0.02) is None
    assert p.acked(1, 5.0) and p.wait(5.0, 0.02) == 0.0


def test_a_link_that_stopped_is_waited_for():
    p = bs.FramePacer()
    p.pong(p.ping(1.0), 1.05)
    p.sent(1, 1000, 1.1)
    assert p.wait(1.2, 0.0) == 0.0
    assert p.wait(3.0, 0.0) is None, "nothing more is put on a link that does not answer"


def test_acks_that_are_not_ours_change_nothing():
    p = bs.FramePacer()
    p.sent(4, 1000, 1.0)
    assert not p.acked(9, 2.0) and not p.acked(None, 2.0) and not p.acked("4", 2.0) and p.in_flight == 1
    p.pong("1", 2.0)
    p.pong(77, 2.0)
    assert p.rtt is None


def test_frames_get_lighter_only_while_the_page_moves_on_a_link_that_needs_it():
    best = bs.LEVELS[0]
    assert bs.pick_level(60_000, 5e6, True) == best
    slow = bs.pick_level(150_000, 1e6, True)
    assert slow != best and slow in bs.LEVELS
    assert bs.pick_level(150_000, 1e6, False, slow) == best, "a still page gets its full picture back"
    assert bs.pick_level(400_000, 1e6, False) == bs.STILL_LOW and bs.STILL_LOW[1] == 1.0
    # At the edge the level stays: a frame a little lighter than the limit does not flip it back.
    edge = bs.MOVING_FRAME_S * 0.95 * 1e6
    assert bs.pick_level(edge, 1e6, True, best) == best
    assert bs.pick_level(edge, 1e6, True, bs.LEVELS[1]) == bs.LEVELS[1]


def _queue(*msgs):
    q = bs.InputQueue()
    for m in msgs:
        q.put(m)

    async def drain():
        return [await q.get() for _ in range(len(q))]
    return asyncio.run(drain())


def _wheel(dy, **more):
    return {"type": "wheel", "x": 1, "y": 1, "dx": 0, "dy": dy, "mods": 0, **more}


def _mouse(kind, x, **more):
    return {"type": "mouse", "kind": kind, "x": x, "y": 0, "button": "left", **more}


def test_scrolling_that_piles_up_becomes_one_scroll():
    out = _queue(*[_wheel(10) for _ in range(90)])
    assert len(out) == 1 and out[0]["dy"] == 900
    out = _queue(_wheel(10), _mouse("move", 1), _wheel(10), _mouse("move", 2))
    assert [m["type"] for m in out] == ["wheel", "mouse"] and out[0]["dy"] == 20 and out[1]["x"] == 2


def test_clicks_and_keys_keep_their_order_and_place():
    key = {"type": "key", "kind": "down", "key": "a"}
    out = _queue(_mouse("move", 1), _mouse("down", 1), _mouse("up", 1), _mouse("move", 9), key, _wheel(5), key, _wheel(5))
    assert [(m["type"], m.get("kind")) for m in out] == [
        ("mouse", "move"), ("mouse", "down"), ("mouse", "up"), ("mouse", "move"), ("key", "down"), ("wheel", None),
        ("key", "down"), ("wheel", None)]


def test_a_drag_keeps_only_where_the_pointer_is_now():
    out = _queue(_mouse("down", 0), *[_mouse("move", i, pressed=True) for i in range(5)], _mouse("up", 4))
    assert [m["kind"] for m in out] == ["down", "move", "up"] and out[1]["x"] == 4


def test_scrolling_with_a_key_held_or_in_a_popup_is_kept_apart():
    assert len(_queue(_wheel(5), _wheel(5, mods=2))) == 2        # Ctrl and wheel zooms
    out = _queue(_wheel(5), _wheel(7, to="popup"), _wheel(5))
    assert [(m["dy"], m.get("to")) for m in out] == [(5, None), (7, "popup"), (5, None)]


def test_a_flood_does_not_grow_without_end():
    q = bs.InputQueue()
    for i in range(5000):
        q.put({"type": "text", "text": str(i)})
    assert len(q) == q.MAX


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
