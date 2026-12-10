"""A line a model writes right before a tool call never reaches a customer (issue #2255).

A model often opens a turn with a word about the work it is about to do ("Để em kiểm tra lịch còn trống ạ."), calls a
tool, then answers. Claude Code, Grok Build and Antigravity stream every text block of the turn, and a customer bot
joined them all, so the customer got the lead-in glued to the real answer. Codex had the same fault and its own fix
(`claude_cli.codex_answer_text`, 0.429.1); this is that rule for the engines that do not send Codex's messages:
a short stretch of text followed by a tool call in the same turn is a lead-in. Longer text before a tool call is kept,
it may be content, and when the lead-ins are all the turn wrote, all of it is kept: an answer with a lead-in beats an
empty reply.

Only customer bots use this. The owner's own chat keeps the whole text, as it streamed.
"""
from __future__ import annotations

# The same bound as `claude_cli.CODEX_LEAD_IN_MAX` (tests/python/test_bot_tool_lead_in.py keeps the two equal).
LEAD_IN_MAX = 280


class TurnText:
    """One turn's text in the order it came, cut at every tool call."""

    def __init__(self):
        self._parts: list = []   # [{"text": str, "before_step": bool}]
        self._new = True         # the next piece opens a new part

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

    def whole(self) -> str:
        return "".join(p["text"] for p in self._parts)

    def answer(self, final: str | None = None) -> str:
        """The turn's answer for a customer, lead-ins left out.

        `final`: the engine's own end-of-turn answer, when it has one. Grok Build and Antigravity build it from the
        same pieces (plus a warning they may append), so it gets the same cut. A `final` that is not that text, such
        as Claude Code's result, which holds only its last message, is returned as it is."""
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
