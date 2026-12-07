"""A bot sending ONE private message to someone who commented on a Facebook Page or Instagram post (2026-11-30).

Until now only the owner could do it, with "Message privately" in the inbox (Meta's Private Replies, see
`routes/conversations.py`). Repo owner decision 2026-11-30: a Page's bot may do it too when that Page turns it on, so
a commenter who asks for details gets them in their inbox, and a bot that says "check your messages" has really sent
one. Off by default: a Page opts in from its card on the Connections page.

How it works:
  - the comment note (`messenger_bot.comment_note`) tells the model it may write one line `[PRIVATE_REPLY: <message>]`;
  - `pick` takes every such marker out of the answer, so none is ever posted publicly, and keeps the first message;
  - the chatbot runtime passes that message on as `private_reply`, only on a comment turn of a Page that allows it;
  - the Messenger transport sends it BEFORE the public answer and records it in the inbox (`messenger_bot`); since
    2026-12-06 first, so a public "check your messages" is only posted once the message is out, and a failure rings
    the owner, who can still message the person from the inbox.

Meta allows one private reply per comment, within 7 days of it. A second try fails with error 10900 (on Instagram
also -1 with an "already replied" message), which the transport treats as "already done" and skips quietly.
"""
from __future__ import annotations

import re
from typing import Any, Optional, Tuple

MARK = "[PRIVATE_REPLY: <message>]"
MAX_LEN = 2000            # Messenger's limit for one text message
_MARK_RE = re.compile(r"\[\s*private[ _-]?reply\s*:\s*(.*?)\]\s*(?=\n|$)", re.I | re.S)
_LOOSE_RE = re.compile(r"\[\s*private[ _-]?reply\s*:[^\]]*\]?", re.I)


def pick(text: Any) -> Tuple[str, Optional[str]]:
    """(answer without any private-reply marker, the private message or None).

    Every marker leaves the answer, kept or not, so none is ever posted under a public comment. A marker ends at the
    `]` that closes its line, so a message may itself hold brackets, e.g. a link label."""
    s = str(text or "")
    if not _LOOSE_RE.search(s):
        return s, None
    chosen = None
    for m in _MARK_RE.finditer(s):
        msg = m.group(1).strip()
        if chosen is None and msg:
            chosen = msg[:MAX_LEN]
    clean = _MARK_RE.sub("", s)
    clean = _LOOSE_RE.sub("", clean)       # a malformed marker still never reaches the public
    clean = re.sub(r"[ \t]+\n", "\n", clean)
    clean = re.sub(r"\n{3,}", "\n\n", clean).strip()
    return clean, chosen


def prompt_note(instagram: bool = False) -> str:
    """What the comment note says when the Page allows private replies. Model prompt: English, one version for every
    language (docs/quy-uoc-dev.md)."""
    inbox = "Instagram direct messages" if instagram else "Messenger"
    return ("You MAY send this person ONE private message in " + inbox + ": add a separate line "
            "`[PRIVATE_REPLY: <the full message>]` to your answer. That line is removed from the public reply and "
            "delivered privately. Use it when your instructions ask you to, or when the person asks for details that "
            "belong in a private chat (links, prices, sign-up steps). It works once per comment. Only when you "
            "include that line may your public reply say you have messaged them; without it, never claim you sent "
            "anything privately.")
