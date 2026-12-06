"""Who opened the current chat turn: the owner writing, or Javis itself.

True while Javis opens a chat turn by itself: the follow-up after background work (GitHub fix rounds included), a rerun
at the plan's reset or after a restart. Self-learning (learn.py) queues such a turn with its conversation but starts no
learning batch from it and does not move the owner's clock: only the owner writing does that (2026-12-06).

A module of its own, with no imports beyond the standard library, because the code that opens a turn is run on its own
in tests, without main's globals, and imports it locally.
"""
from __future__ import annotations

import contextvars

SELF_STARTED_TURN: contextvars.ContextVar[bool] = contextvars.ContextVar("javis_self_started_turn", default=False)
