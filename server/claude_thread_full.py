"""A Claude Code thread too full to go on is treated like a lost thread (#2272).

Claude Code gives up on a thread whose context refills to the limit right after each auto-compact ("Autocompact is
thrashing: the context refilled to the limit ..."). Resuming that thread fails the same way on every later message,
so a Zalo group bot stayed stuck on it and posted the raw English line to the group three times.

How: claude_sdk_engine.py is pinned by the native qualification evidence (see plan_limits.cai_vao_claude_sdk), so it
is not edited. This wraps its module-level `map_message` the way claude_stream_text and the cache counter do. Such a
ResultMessage becomes what a lost thread already gives: an `error` event with `resume_failed` (both engine loops drop
the session id on it, and the callers prime a new thread from the saved history), and a `final` with no text, so the
notice is never an answer. The events also carry `thread_full`.

A full thread reported after the run already called a tool is not run again from scratch (`after_tools`): the tool
may have sent or written something. The session id still goes; the person sends again.

2026-12-24: the notice also comes as an assistant message Claude Code writes itself, before the result. It is dropped
here, or the raw English line ends up in the chat and is saved as the answer. The error event carries the full session
and the model's real context, so claude_window.carry_on can go on in a wider window before anyone sees the notice.
"""
import localefmt

MARK = "autocompact is thrashing"
REASON = "rapid_refill_breaker"     # the result's `terminal_reason` for it (Claude Code 2.1.357)
SYNTHETIC = "<synthetic>"           # the model name of a message Claude Code wrote itself


def is_thread_full(msg) -> bool:
    """This ResultMessage is Claude Code refusing to go on with an over-full thread. The text must START with the
    notice (or come flagged is_error), so an answer that quotes the notice is not taken for it."""
    try:
        if getattr(msg, "is_error", False) and getattr(msg, "terminal_reason", None) == REASON:
            return True
        text = " ".join(str(x) for x in (getattr(msg, "errors", None) or []))
        text = (text + " " + str(getattr(msg, "result", "") or "")).strip().lower()
        return text.startswith(MARK) or (bool(getattr(msg, "is_error", False)) and MARK in text)
    except Exception:  # noqa: BLE001
        return False


def without_notice(msg, events) -> list:
    """`events` of an assistant message, without the notice Claude Code writes as a message of its own."""
    if getattr(msg, "model", None) != SYNTHETIC:
        return events
    return [e for e in events if not (isinstance(e, dict) and e.get("type") == "text"
                                      and str(e.get("content") or "").strip().lower().startswith(MARK))]


def model_context(msg):
    """The real context of the model that did the work, from the result's usage per model. None when not told."""
    try:
        models = [m for m in (getattr(msg, "model_usage", None) or {}).values() if isinstance(m, dict)]
        main = max(models, key=lambda m: sum(int(m.get(k) or 0) for k in (
            "inputTokens", "cacheReadInputTokens", "cacheCreationInputTokens")))
        return int(main.get("contextWindow") or 0) or None
    except Exception:  # noqa: BLE001 - an older Claude Code: not known
        return None


def after_tools(ev: dict, ran_tool: bool) -> dict:
    """`ev` as the caller should see it: a full thread after a tool already ran is not marked for a rerun, and its
    notice says so. Callers that store the thread id drop it on `thread_full` (the dashboard does), so the next
    message starts a new thread."""
    if ran_tool and isinstance(ev, dict) and ev.get("thread_full") and ev.get("resume_failed"):
        out = {**ev, "resume_failed": False}
        if ev.get("type") == "error":
            out["content"] = localefmt.chu(
                "Việc này phải đọc quá nhiều dữ liệu cùng lúc nên Claude Code hết chỗ giữa chừng. Các bước đã chạy xong "
                "vẫn giữ nguyên, Javis không chạy lại để tránh làm hai lần. Tin nhắn kế tiếp sẽ mở mạch mới từ lịch sử "
                "đã lưu: nhắn \"làm tiếp\", hoặc chia việc thành từng phần nhỏ.",
                "This request had to read too much data at once, so Claude Code ran out of room midway. The steps "
                "already done stay done, and Javis did not run them again. Your next message starts a new thread from "
                "the saved history: say \"carry on\", or split the request into smaller parts.")
        return out
    return ev


def _notice(msg) -> dict:
    return {"type": "error", "resume_failed": True, "thread_full": True,
            "full_session": getattr(msg, "session_id", None), "model_context": model_context(msg),
            "content": localefmt.chu(
                "Mạch hội thoại phía Claude Code đã đầy (tự nén liên tục mà không xuể). Javis mở mạch mới và mồi "
                "lại từ lịch sử đã lưu.",
                "The Claude Code conversation thread is full (it kept compacting without room to spare). Javis "
                "opens a new thread and primes it from the saved history.")}


def mapped(msg, out):
    """`out` (events, session id) of `map_message(msg)`, turned into a lost thread when `msg` is a full one."""
    events, sid = out
    if type(msg).__name__ == "AssistantMessage":
        return without_notice(msg, events), sid
    if type(msg).__name__ != "ResultMessage" or not is_thread_full(msg):
        return out
    finals = [e for e in events if isinstance(e, dict) and e.get("type") == "final"]
    if any(e.get("resume_failed") for e in finals):
        return out      # already a lost thread: its own notice stands
    # The generic "ended with an error, nothing returned" line goes: this notice says what happened.
    kept = [e for e in events if not (isinstance(e, dict) and e.get("type") == "error")]
    for e in finals:
        e.update(content="", resume_failed=True, thread_full=True, session_id=None)
    return [_notice(msg)] + kept, None


def install() -> bool:
    """Wrap claude_sdk_engine.map_message. Idempotent across the whole wrapper chain."""
    import claude_sdk_engine as eng
    f = eng.map_message
    while f is not None:
        if getattr(f, "_thread_full", False):
            return True
        f = getattr(f, "__wrapped__", None)
    inner = eng.map_message

    def map_message(msg):
        out = inner(msg)
        try:
            return mapped(msg, out)
        except Exception:  # noqa: BLE001 - never break a turn over this
            return out
    map_message._thread_full = True
    map_message.__wrapped__ = inner
    eng.map_message = map_message
    return True
