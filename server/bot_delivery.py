"""Did the answer of a customer bot reach the customer? One record per turn, shared by every channel (issue #2814).

The inbox writes a bot's answer BEFORE the channel sends it, and a channel's `_send` only printed a refusal. A refused
answer therefore stood in the inbox like any other and nobody knew the customer was still waiting. Now the turn carries
one `Delivery`: the runtime attaches the inbox row it just wrote (state "sending"), the transport reports each message
it tried (`note`), and the end of the turn settles the row.

`bot_gateway.HangLuot._turn` opens it, and only for a transport class that says `REPORTS_DELIVERY = True`: a channel
that never calls `note` would leave every answer without an outcome, so it keeps the inbox as it was.

States stored on the row (`conversations.set_delivery`):
- accepted: every message was taken by the channel. Not "read".
- failed: nothing reached the customer.
- partial: some messages went out, the rest did not.
- unknown: the channel did not answer (a timeout), so the customer may or may not have it. Never sent again by itself.

A contextvar, not a parameter: `answer_fn` and `_send` sit on the two sides of code each channel writes in its own way,
Store packs included. Tasks a turn starts copy the context and share the same object.
"""
from __future__ import annotations

import re
import sys
from contextvars import ContextVar
from typing import Callable, Optional

_CURRENT: ContextVar[Optional["Delivery"]] = ContextVar("bot_delivery", default=None)

# A send that broke off, told apart by the exception name every channel puts first in its error ("ReadTimeout: ...").
# The connection never opened: nothing left this machine. It opened and then broke: the message may have arrived.
_NEVER_LEFT = re.compile(r"(?:Connect(?:Error|Timeout)|PoolTimeout|ProxyError|UnsupportedProtocol)\b")
_MAYBE_ARRIVED = re.compile(r"(?:Read|Write)(?:Error|Timeout)\b|RemoteProtocolError\b|(?:asyncio\.)?TimeoutError\b")


class Delivery:
    __slots__ = ("row", "sent", "refused", "unsure", "error", "quiet", "_person", "_on_trouble", "_settled")

    def __init__(self):
        self.row = 0
        self._on_trouble: Optional[Callable[["Delivery", str], None]] = None
        self._settled = False
        self._reset()

    def _reset(self) -> None:
        self.sent = self.refused = self.unsure = 0
        self.error = ""
        self.quiet = True
        self._person = False        # this one person was refused, so the rest of the answer will be too

    def attach(self, row: int, on_trouble: Optional[Callable[["Delivery", str], None]] = None) -> None:
        """The inbox row of the answer about to be sent. What was noted before it belongs to something else (a line sent
        while the turn was still working). `on_trouble(delivery, state)` runs once when the answer did not get through."""
        self._reset()
        self.row, self._on_trouble = int(row or 0), on_trouble

    def note(self, ok: bool, error: str = "", unsure: bool = False, quiet: bool = False) -> None:
        if ok:
            self.sent += 1
            return
        text = str(error or "").strip()
        if _NEVER_LEFT.match(text):
            unsure = False
        elif _MAYBE_ARRIVED.match(text):
            unsure = True
        if unsure:
            self.unsure += 1
        else:
            self.refused += 1
        self.error = self.error or text[:300]
        # Worth the owner's bell unless every failure of the answer is about this one person (they blocked the Page). The
        # photo after a refused text fails for the same reason, though a file send does not say which.
        self._person = self._person or bool(quiet)
        self.quiet = self.quiet and (bool(quiet) or (self._person and not self.sent))

    def state(self, interrupted: bool = False) -> str:
        """The outcome, or "" when the transport reported nothing at all."""
        if self.refused or self.unsure:
            return "partial" if self.sent else ("unknown" if self.unsure else "failed")
        if interrupted:
            return "partial" if self.sent else "unknown"
        return "accepted" if self.sent else ""

    def settle(self, interrupted: bool = False) -> None:
        """Write the outcome on the inbox row, once. Never raises: a record must not cost the turn anything."""
        if not self.row or self._settled:
            return
        self._settled = True
        state = self.state(interrupted)
        try:
            import conversations
            conversations.set_delivery(self.row, state, self.error,
                                       reason="interrupted" if interrupted and not self.error else "")
        except Exception as e:  # noqa: BLE001
            print(f"[bot delivery] {type(e).__name__}: {e}", file=sys.stderr)
        if self._on_trouble and (self.refused or self.unsure) and not self.quiet:
            try:
                self._on_trouble(self, state)
            except Exception as e:  # noqa: BLE001
                print(f"[bot delivery] owner not told: {type(e).__name__}: {e}", file=sys.stderr)


def current() -> Optional[Delivery]:
    """The delivery of the turn running here, None outside one or on a channel that does not report."""
    return _CURRENT.get()


def begin():
    """Open the delivery of one turn: `(delivery, token)`; hand the token back to `end`."""
    d = Delivery()
    return d, _CURRENT.set(d)


def end(token) -> None:
    _CURRENT.reset(token)


def note(ok: bool, error: str = "", unsure: bool = False, quiet: bool = False) -> None:
    """One message of the answer: the channel took it (`ok`), refused it, or never said (`unsure`). `quiet`: a refusal
    that concerns this one person only, marked in the inbox without ringing the owner. Does nothing outside a turn."""
    d = _CURRENT.get()
    if d is not None:
        d.note(ok, error, unsure, quiet)


def note_result(result, quiet: bool = False) -> None:
    """`note` for the channels whose send returns `{"ok", "error", "net_error"}`."""
    r = result if isinstance(result, dict) else {}
    note(bool(r.get("ok")), str(r.get("error") or ""), unsure=bool(r.get("net_error")), quiet=quiet)
