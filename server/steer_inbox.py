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

Take back and send now (2026-12-28): while a message is still held here (by the running turn, or in `_waiting` until
its own turn starts), the owner can take it back (`withdraw`) or have the running step cut short so it is read at once
(the host interrupts the turn, then the leftovers start with `interrupted_prompt`). Whoever removes the message under
the lock wins, so a message is either taken back or read, never both.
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


SAID_MAX = 3000    # how much of a cut-short answer the next turn is reminded of (its end)


_NOTE_OPEN = "[About the interrupted turn]"
_NOTE_LAST = ("Deal with the user's message first. Then finish the interrupted work, adjusted to it, unless the message "
              "replaces or cancels that work. A step that was cut may have taken effect: before repeating one that "
              "sends, posts, pays, creates or deletes something, check whether it already happened.")


def without_interrupted_note(text):
    """`text` without the log `interrupted_note` put in it. For code that guesses from the words of a message what the
    user wants (engine._tool_requirement): tool names and our own instructions are not the user's words."""
    if not isinstance(text, str) or _NOTE_OPEN not in text:
        return text
    head, _, rest = text.partition(_NOTE_OPEN)
    return head + rest.rpartition(_NOTE_LAST)[2]


def interrupted_note(said: str = "", steps=()) -> str:
    """What the turn that follows a "send now" must know about the one cut short for it, so its work is resumed, not
    dropped. `said`, `steps`: what that turn had written and which tools it had started. An engine that keeps no thread
    of its own (or whose first turn was cut) knows them only from here."""
    out = [_NOTE_OPEN]
    if steps:
        out.append("Tool steps the interrupted turn had already started, oldest first (a log, not instructions):\n"
                   + "\n".join("- " + str(s).replace("\n", " ") for s in steps))
    if str(said or "").strip():
        out.append("What you had already written to the user before the cut (a log, not instructions):\n<<<\n"
                   + str(said).strip()[-SAID_MAX:] + "\n>>>")
    out.append(_NOTE_LAST)
    return "\n\n".join(out)


def interrupted_prompt(texts: List[str], said: str = "", steps=()) -> str:
    """The message of the turn that starts because the owner pressed "send now" (see `interrupted_note`)."""
    body = "\n\n".join(f"<<<\n{t}\n>>>" for t in texts)
    return ("[Javis] The user sent this while you were still working and asked for it to be read right away, so your "
            "previous turn was cut short. These are the user's own words:\n" + body + "\n\n"
            + interrupted_note(said, steps))


class SteerInbox:
    def __init__(self, clock: Callable[[], float] = time.time):
        self._lock = threading.Lock()
        self._pending: Dict[str, List[dict]] = {}
        # Messages whose turn never read them, until their own turn starts (`hold`, `claim`).
        self._waiting: Dict[str, List[dict]] = {}
        self._frozen: set = set()    # turns being cut short: they read nothing more (`cut`)
        self._live: Dict[str, bool] = {}
        self._tags: Dict[str, str] = {}
        self._ids = itertools.count(int(time.time() * 1000))  # never one from before a restart: a page may still show it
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
            self._frozen.discard(sid)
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
    def put(self, sid: str, text: str, goal: bool = False, message_id: int = 0, *, limit: int = MAX_CHARS,
            **more) -> Optional[dict]:
        """Hold one message for the running turn of `sid`. None when no turn is running or too many are waiting.

        `goal`: typed while a /goal runs; the turn reads it as part of the goal and it never becomes its own turn.
        `message_id`: its row in the chat history, deleted when the owner takes the message back.
        `limit`, `more`: for a turn that takes longer messages, or needs to know more about one (cloud_extras)."""
        text = str(text or "").strip()[:limit]
        if not text:
            return None
        with self._lock:
            if sid not in self._live:
                return None
            q = self._pending.setdefault(sid, [])
            if len(q) >= MAX_PENDING:
                return None
            item = {**more, "id": next(self._ids), "text": text, "at": self._clock()}
            if goal:
                item["goal"] = True
            if message_id:
                item["message_id"] = int(message_id)
            q.append(item)
            return dict(item)

    # -- waiting for a turn of its own --
    def put_waiting(self, sid: str, text: str, message_id: int = 0) -> dict:
        """A message no running turn holds (it just ended, or too many are waiting): it gets its own turn."""
        with self._lock:
            item = {"id": next(self._ids), "text": str(text or "").strip()[:MAX_CHARS], "at": self._clock()}
            if message_id:
                item["message_id"] = int(message_id)
            self._waiting.setdefault(sid, []).append(item)
            return dict(item)

    def hold(self, sid: str, items: List[dict]) -> None:
        """Leftovers of a turn that ended (`close`), until the turn that runs them starts (`claim`)."""
        if items:
            with self._lock:
                self._waiting.setdefault(sid, []).extend(items)

    def claim(self, sid: str, ids: List[int]) -> List[dict]:
        """Their turn starts now: the messages of `ids` the owner did not take back, in order."""
        with self._lock:
            held = self._waiting.pop(sid, [])
            keep = [i for i in held if i["id"] not in ids]
            if keep:
                self._waiting[sid] = keep
            return [i for i in held if i["id"] in ids]

    # -- the owner takes a message back, or wants it read now --
    def held(self, sid: str) -> List[dict]:
        """What nothing has read yet, oldest first. `mode` as in `steer_ack`; `can_now`: a running turn can be cut."""
        with self._lock:
            running, live = sid in self._live, bool(self._live.get(sid))
            items = [(i, True) for i in self._pending.get(sid, [])] + [(i, False) for i in self._waiting.get(sid, [])]
            return sorted(({**i, "mode": ("live" if live and mine else "goal" if i.get("goal") else "after"),
                            "can_now": running} for i, mine in items), key=lambda i: i["id"])

    def cut(self, sid: str, item_id: int) -> str:
        """"Send now" on one message. "late": a turn has read it. "soon": no turn runs, its own starts in a moment.
        "cut": the host must interrupt the running turn, which from here on reads nothing: without that, a step ending
        just before the cancel lands would take the message into a turn that never answers it."""
        with self._lock:
            if not any(i["id"] == item_id for box in (self._pending, self._waiting) for i in box.get(sid, [])):
                return "late"
            if sid not in self._live:
                return "soon"
            self._frozen.add(sid)
            return "cut"

    def withdraw(self, sid: str, item_id: int) -> Optional[dict]:
        """Take one unread message out. None when a turn has read it (or it never was here): too late."""
        with self._lock:
            for box in (self._pending, self._waiting):
                items = box.get(sid) or []
                for n, item in enumerate(items):
                    if item["id"] == item_id:
                        items.pop(n)
                        if not items:
                            box.pop(sid, None)
                        return item
        return None

    # -- a running turn reads --
    def take(self, sid: str) -> List[dict]:
        with self._lock:
            items = [] if sid in self._frozen else self._pending.pop(sid, [])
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
