"""The bot says it needs a person, in its own words (issue #2167).

A bot turn used to count as "stuck" (the "Bot bí" tab, the "needs a human" bell) only when its reply held one of a
fixed list of phrases (`chatbot_runtime._DAU_BI`). A shop that let its Agent word it differently ("Mình sẽ gửi cho
quản lý") lost both the tab and the bell. Decided 2026-12-09: the bot's own model decides, in the same turn, on the
same engine and model as the reply, with no extra call and no new setting.

How it works:
  - every bot prompt carries `PROMPT_HINT`: when a person must step in, the model still writes its reply to the
    customer and adds one hidden line at the end, `<!-- JAVIS_NEED_HUMAN: <message to the owner> -->`;
  - `pick` takes every such marker out of the reply on every channel, so none reaches a customer, and keeps the
    first message for the owner;
  - the chatbot runtime flags the turn as stuck and rings the owner's bell with that message.

The phrase list stays as a quiet fallback for Agents that never write the marker.
"""
from __future__ import annotations

import re
from typing import Any, Optional, Tuple

TAG = "JAVIS_NEED_HUMAN"
NOTE_MAX = 500
# A well-formed marker: `<!-- JAVIS_NEED_HUMAN: message -->`, any case, the colon and the opener optional. It closes
# only at `-->`, so a message holding "size M -> L" is not cut in two.
_MARK_RE = re.compile(r"`?(?:<!-{1,3}\s*)?JAVIS[ _-]?NEED[ _-]?HUMAN\s*:?(.*?)-{2,3}>`?", re.I | re.S)
# What is left after the well-formed ones: a marker never closed. Everything from it to the end goes, since the
# rest is the owner's message the model forgot to close, and the instructions put the marker last.
_OPEN_RE = re.compile(r"`?(?:<!-{1,3}\s*)?JAVIS[ _-]?NEED[ _-]?HUMAN.*\Z", re.I | re.S)
_HEAD_RE = re.compile(r"^`?(?:<!-{1,3}\s*)?JAVIS[ _-]?NEED[ _-]?HUMAN\s*:?", re.I)

PROMPT_HINT = f"""
## When a person must step in

If you cannot fully handle this message yourself and someone from the business has to step in (information you do
not have, a decision only the owner can make such as a special price, a refund, a complaint or a booking, or the
customer asks for a person), still write your reply to the customer the way your instructions say, then add ONE
hidden line at the very end:
<!-- {TAG}: <a short message to the owner: who the customer is, what they need, what you already told them> -->
The customer never sees that line: Javis removes it and passes your message to the owner. Leave it out when you
answered the message fully, and do not add it again for later messages about the same matter.
"""


def _note(raw: str) -> str:
    t = re.sub(r"-{1,3}>`?\s*\Z", "", str(raw or "").strip())
    return " ".join(t.split())[:NOTE_MAX]


def pick(text: Any) -> Tuple[str, Optional[str]]:
    """(reply without any need-human marker, the owner's message or None when there is no marker).

    "" = a marker without a message. Every marker leaves the reply, well-formed or not, so none reaches a customer."""
    s = str(text or "")
    if not re.search(r"JAVIS[ _-]?NEED[ _-]?HUMAN", s, re.I):
        return s, None
    notes = [_note(m.group(1)) for m in _MARK_RE.finditer(s)]
    clean = _MARK_RE.sub("", s)
    rest = _OPEN_RE.search(clean)
    if rest:
        notes.append(_note(_HEAD_RE.sub("", rest.group(0).strip())))
        clean = clean[:rest.start()]
    clean = re.sub(r"<!-{1,3}\s*\Z", "", clean.rstrip())      # an opener left alone at the end
    clean = re.sub(r"[ \t]+\n", "\n", clean)
    clean = re.sub(r"\n{3,}", "\n\n", clean).strip()
    return clean, next((n for n in notes if n), "")
