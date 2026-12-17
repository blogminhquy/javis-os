"""A line a model writes right before a tool call never reaches a customer (issue #2255).

A model often opens a turn with a word about the work it is about to do ("Để em kiểm tra lịch còn trống ạ."), calls a
tool, then answers. Claude Code, Grok Build and Antigravity stream every text block of the turn, and a customer bot
joined them all, so the customer got the lead-in glued to the real answer. Codex had the same fault and its own fix
(`claude_cli.codex_answer_text`, 0.429.1); this is that rule for the engines that do not send Codex's messages:
a short stretch of text followed by a tool call in the same turn is a lead-in. Longer text before a tool call is kept,
it may be content, and when the lead-ins are all the turn wrote, all of it is kept: an answer with a lead-in beats an
empty reply.

Issue #2490: the model can also open its LAST message, the one after its last tool call, with a word to nobody about
the work it just did ("Mình đang tra quà kèm cho khách, có đủ thông tin rồi nên trả lời luôn:", a blank line, then the
reply). No tool call follows that paragraph, so the cut above cannot see it. `drop_wrap_up` removes such an opening
paragraph on turns that called a tool, and only when it names the reply itself or narrates the lookup with a closing
"here it is"; a reply that merely mentions a document or a check keeps every word.

Only customer bots use this. The owner's own chat keeps the whole text, as it streamed.
"""
from __future__ import annotations

import re

# The same bound as `claude_cli.CODEX_LEAD_IN_MAX` (tests/python/test_bot_tool_lead_in.py keeps the two equal).
LEAD_IN_MAX = 280

# The paragraph talks about the reply as a thing being written or sent: "Đây là tin trả lời:", "đang soạn tin trả lời
# khách", "giờ gửi câu trả lời luôn ạ", "nên trả lời luôn:", "Here is the reply:".
_NAMES_THE_REPLY = re.compile(
    r"\b(?:đây là|dưới đây là|sau đây là)\s+(?:tin|câu|lời|nội dung|bản)\s+(?:trả lời|nhắn|phản hồi)"
    r"|\b(?:soạn|gửi|viết)\s+(?:tin|câu|lời|bản)\s+(?:trả lời|phản hồi)"
    r"|\btrả lời\s+(?:luôn|ngay)(?:\s+(?:ạ|nhé|nha))?\s*[:.!]?\s*$"
    r"|\bhere(?:'s|\s+is)\s+(?:the|my)\s+(?:reply|answer|response)\b"
    r"|\b(?:drafting|composing|writing)\s+(?:a|the|my)\s+(?:reply|response)\b"
    r"|\b(?:reply|respond)\s+to\s+the\s+customer\b",
    re.IGNORECASE)
# The paragraph narrates the model's own lookup ("Mình đang tra mẫu vest trắng cho anh") AND closes on "here it is"
# ("xong rồi đây.") or a colon: both together, a narrated check alone may open a real answer.
_NARRATES_WORK = re.compile(
    r"\b(?:mình|em|tôi)\s+(?:đang|vừa|đã)\s+(?:tra|tìm|xem|đọc|kiểm tra|soạn)\b"
    r"|\bI(?:'m|\s+am|'ve|\s+have)\s+(?:looking|looked|checking|checked|searching|searched|drafting)\b",
    re.IGNORECASE)
_CLOSES_ON_HANDOVER = re.compile(r"(?::|xong rồi đây\W*|here it is\W*)\s*$", re.IGNORECASE)
_PARAGRAPH_BREAK = re.compile(r"\n[ \t]*\n")


def drop_wrap_up(text: str) -> str:
    """`text` without an opening paragraph that narrates the turn's own work to nobody (issue #2490). Only for a turn
    that called a tool, and only when another paragraph follows: a reply is never emptied."""
    t = str(text or "")
    m = _PARAGRAPH_BREAK.search(t)
    if not m:
        return t
    first, rest = t[:m.start()].strip(), t[m.end():]
    if not rest.strip() or not first or len(first) > LEAD_IN_MAX:
        return t
    if _NAMES_THE_REPLY.search(first) or (_NARRATES_WORK.search(first) and _CLOSES_ON_HANDOVER.search(first)):
        return rest.lstrip("\n")
    return t


class TurnText:
    """One turn's text in the order it came, cut at every tool call."""

    def __init__(self):
        self._parts: list = []   # [{"text": str, "before_step": bool}]
        self._new = True         # the next piece opens a new part
        self.stepped = False     # the turn called a tool

    def add(self, piece: str) -> None:
        if not piece:
            return
        if self._new:
            self._parts.append({"text": "", "before_step": False})
            self._new = False
        self._parts[-1]["text"] += piece

    def step(self) -> None:
        """A tool call: every part so far came before a step."""
        for p in self._parts:
            p["before_step"] = True
        self._new = True
        self.stepped = True

    def whole(self) -> str:
        return "".join(p["text"] for p in self._parts)

    def answer(self, final: str | None = None) -> str:
        """The turn's answer for a customer, lead-ins left out, and on a turn that called a tool, the wrap-up
        paragraph that may open the last message too (`drop_wrap_up`).

        `final`: the engine's own end-of-turn answer, when it has one. Grok Build and Antigravity build it from the
        same pieces (plus a warning they may append), so it gets the same cut. A `final` that is not that text, such
        as Claude Code's result, which holds only its last message, keeps its words but for that wrap-up."""
        out = self._cut(final)
        return drop_wrap_up(out) if self.stepped else out

    def _cut(self, final: str | None) -> str:
        keep = [p for p in self._parts
                if not (p["before_step"] and len(p["text"].strip()) <= LEAD_IN_MAX)]
        clean = "".join(p["text"] for p in keep).strip()
        if len(keep) == len(self._parts) or not clean:
            return self.whole() if final is None else final
        if final is None:
            return clean
        shown = self.whole().strip()
        if final.startswith(shown):
            return clean + final[len(shown):]
        return final
