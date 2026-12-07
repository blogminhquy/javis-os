"""Send more while Javis is working (0.206.0).

Before this, a message typed while a turn was running was silently dropped by the dashboard (and refused by the
server). Claude Code folds a message sent mid-turn into the work at its next step; Codex calls it "steer" (Enter) and
also has "queue" (Tab, runs after). Javis does both, whatever brain is in use:

- A turn that can take input mid-way (Claude Code: after each tool call, through a PostToolUse hook; the API engines:
  before the next model round, appended to the last tool result) reads the pending messages at its next step.
- Anything not read by the end of the turn (a one-shot CLI engine, or the turn was already writing its final answer)
  runs as the next turn of the same chat, right after this one ends. Nothing is lost.

The owner's message is stored as a normal user message when it arrives; this module only holds it until a turn reads
it. In memory only: a restart loses pending notes, but their user messages are already in the chat history.
"""
from __future__ import annotations

import contextvars
import itertools
import threading
import time
from typing import Callable, Dict, List, Optional

MAX_PENDING = 10
MAX_CHARS = 8000

_CURRENT: contextvars.ContextVar[str] = contextvars.ContextVar("javis_steer_sid", default="")


def note_for(texts: List[str], goal: bool = False) -> str:
    """The text a running turn reads: the owner's own words, fenced, and what to do with them. Model prompt: Vietnamese.

    `goal`: the turn is a round of a /goal (2026-11-16), so the message joins the goal instead of standing apart."""
    if not texts:
        return ""
    body = "\n\n".join(f"<<<\n{t}\n>>>" for t in texts)
    goal_line = ("Đây là lời bổ sung cho mục tiêu đang theo đuổi (khối [MỤC TIÊU:] của lượt này): gộp nó vào điều "
                 "kiện mục tiêu, làm tiếp mục tiêu theo hướng đã chỉnh, và khi báo dòng JAVIS_GOAL thì tính cả phần "
                 "bổ sung này.\n") if goal else ""
    return ("\n\n[Javis] Người dùng vừa gửi thêm "
            + ("một tin" if len(texts) == 1 else f"{len(texts)} tin")
            + " trong lúc bạn đang làm. Đây là lời của chính họ:\n" + body + "\n" + goal_line +
            "Nếu đó là sửa hướng hay bổ sung cho việc đang làm, áp dụng ngay từ bước kế tiếp. Nếu là một việc mới, "
            "độc lập, hãy nhận luôn: làm song song (giao việc nền hoặc sub-agent nếu có) hoặc làm ngay sau phần đang dở, "
            "rồi trả lời cả hai trong câu trả lời cuối. Đừng bỏ qua tin này.\n")


def followup_prompt(texts: List[str]) -> str:
    """The message of the turn that runs the leftovers after a turn ended. Model prompt: Vietnamese."""
    body = "\n\n".join(texts)
    if len(texts) == 1:
        return ("[Javis] Tin dưới đây người dùng gửi trong lúc lượt trước còn đang chạy; lượt trước đã xong. "
                "Giờ làm theo tin này:\n\n" + body)
    return (f"[Javis] {len(texts)} tin dưới đây người dùng gửi trong lúc lượt trước còn đang chạy; lượt trước đã xong. "
            "Giờ làm theo các tin này, theo đúng thứ tự:\n\n" + body)


class SteerInbox:
    def __init__(self, clock: Callable[[], float] = time.time):
        self._lock = threading.Lock()
        self._pending: Dict[str, List[dict]] = {}
        self._live: Dict[str, bool] = {}
        self._tags: Dict[str, str] = {}
        self._ids = itertools.count(1)
        self._clock = clock
        self.on_read: Optional[Callable[[str, List[int]], None]] = None
        # Per-turn: where a read message is written into the chat history (0.213.0, chat channels). The web dashboard
        # stores the owner's message when it arrives; a channel turn only knows its stored session once it has started.
        self._sinks: Dict[str, Callable[[List[str]], None]] = {}
        # Per-turn: who hears which held messages the turn read (2026-12-06, the inbox agent panel's own stream).
        self._watchers: Dict[str, Callable[[List[int]], None]] = {}

    # -- one turn's lifetime --
    def open(self, sid: str, tag: str = "") -> contextvars.Token:
        """A turn of this chat starts: it can take input mid-way until an engine says otherwise (set_live)."""
        with self._lock:
            self._live[sid] = True
            if tag:
                self._tags[tag] = sid
        return _CURRENT.set(sid)

    def attach_tag(self, sid: str, tag: str) -> None:
        """Name the engine tag of the turn of `sid` once the engine is built (a Team step, 18/11/2026): the Claude Code
        hook finds the turn by its tag. Forgotten when the turn closes."""
        with self._lock:
            if sid in self._live and tag:
                self._tags[tag] = sid

    def has_tag(self, tag: str) -> bool:
        with self._lock:
            return bool(tag) and self._tags.get(tag, "") in self._live

    def set_live(self, sid: str, live: bool) -> None:
        with self._lock:
            if sid in self._live:
                self._live[sid] = bool(live)

    def close(self, sid: str, tag: str = "", token: Optional[contextvars.Token] = None) -> List[dict]:
        """The turn ended: returns what it never read (to run as the next turn) and forgets the turn."""
        with self._lock:
            self._live.pop(sid, None)
            self._sinks.pop(sid, None)
            self._watchers.pop(sid, None)
            if tag:
                self._tags.pop(tag, None)
            for t in [t for t, s in self._tags.items() if s == sid]:
                self._tags.pop(t, None)   # tags attached later (attach_tag)
            # A message sent to a /goal round (put goal=True) is never returned: the dashboard folds it into the
            # goal's next round, so running it as its own turn would do it twice and race that round.
            left = [i for i in self._pending.pop(sid, []) if not i.get("goal")]
        if token is not None:
            try:
                _CURRENT.reset(token)
            except ValueError:
                pass
        return left

    def set_sink(self, sid: str, sink: Optional[Callable[[List[str]], None]]) -> None:
        """While the turn of `sid` runs, `sink(texts)` gets every message it reads (0.213.0)."""
        with self._lock:
            if sid in self._live and sink is not None:
                self._sinks[sid] = sink

    def watch(self, sid: str, fn: Optional[Callable[[List[int]], None]]) -> None:
        """While the turn of `sid` runs, `fn(ids)` hears the ids of the held messages it reads. Called from whatever
        thread the engine reads in; forgotten when the turn closes."""
        with self._lock:
            if sid in self._live and fn is not None:
                self._watchers[sid] = fn

    def drop(self, sid: str) -> List[dict]:
        """Forget what is waiting for the turn of `sid` without ending it (a /stop on a chat channel)."""
        with self._lock:
            return self._pending.pop(sid, [])

    def requeue(self, sid: str, items: List[dict]) -> bool:
        """Put back messages an engine took but could not hand over (Codex refused a steer because its turn had just
        ended): ahead of anything newer, so the next turn runs them in order. False once the turn is over."""
        with self._lock:
            if sid not in self._live or not items:
                return False
            self._pending[sid] = list(items) + self._pending.get(sid, [])
            return True

    def running(self, sid: str) -> bool:
        with self._lock:
            return sid in self._live

    def live(self, sid: str) -> bool:
        with self._lock:
            return bool(self._live.get(sid))

    # -- the owner sends --
    def put(self, sid: str, text: str, goal: bool = False) -> Optional[dict]:
        """Hold one message for the running turn of `sid`. None when no turn is running or too many are waiting.

        `goal`: typed while a /goal runs; the turn reads it as part of the goal and it never becomes its own turn."""
        text = str(text or "").strip()[:MAX_CHARS]
        if not text:
            return None
        with self._lock:
            if sid not in self._live:
                return None
            q = self._pending.setdefault(sid, [])
            if len(q) >= MAX_PENDING:
                return None
            item = {"id": next(self._ids), "text": text, "at": self._clock()}
            if goal:
                item["goal"] = True
            q.append(item)
            return dict(item)

    # -- a running turn reads --
    def take(self, sid: str) -> List[dict]:
        with self._lock:
            items = self._pending.pop(sid, [])
            sink = self._sinks.get(sid) if items else None
            watcher = self._watchers.get(sid) if items else None
        if sink is not None:
            try:
                sink([i["text"] for i in items])
            except Exception:
                pass
        if watcher is not None:
            try:
                watcher([i["id"] for i in items])
            except Exception:
                pass
        if items and self.on_read:
            try:
                self.on_read(sid, [i["id"] for i in items])
            except Exception:
                pass
        return items

    def take_note(self, sid: str) -> str:
        if not sid:
            return ""
        items = self.take(sid)
        return note_for([i["text"] for i in items], goal=any(i.get("goal") for i in items))

    def take_note_current(self) -> str:
        """For the API engines' tool loops: the note for the chat turn running in this context, "" outside one."""
        return self.take_note(_CURRENT.get())

    def take_note_for_tag(self, tag: str) -> str:
        """For the Claude Code hook: the engine knows its turn tag, not the chat id."""
        with self._lock:
            sid = self._tags.get(tag or "", "")
        return self.take_note(sid)


def current_sid() -> str:
    """The chat whose turn runs in this context ("" outside one)."""
    return _CURRENT.get()


INBOX = SteerInbox()
