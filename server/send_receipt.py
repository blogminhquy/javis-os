"""What a send to another person or chat really did, in words a model cannot misread (issue #2164).

A customer bot was asked to pass a customer's details on to a staff member and told the customer it "could not pass them
on", although nothing showed that a send had failed; the owner sent the same thing from their own chat a moment later
and it went through. A model read a raw tool result (a JSON blob, a long error, or nothing at all) and guessed.

So every tool that sends a message somewhere (a Zalo `zalo_send_*` tool, a connector's `send_message`, `send_email`,
`forward_*`; "typing..." is not a message) answers a model's turn with one last line it can act on:

    DELIVERY: sent - message id 8567678366792.
    DELIVERY: failed - <the reason the tool gave>. Nothing was delivered.
    DELIVERY: unknown - <why>. ...do not report it as failed or as delivered...

`sent` needs proof from the tool (a message id, or an explicit success flag); a timeout is `unknown`, never `failed`,
since the message may have gone out; a result that proves nothing either way is `unknown` too. The line is added only
when a model reads the result (`tool_result_shaper.audience() == "model"`): internal callers, the permission guard and
plugin hooks keep seeing what the tool really returned. A bot's prompt carries `PROMPT_RULE`, which tells it to report
a failure only after `failed` and a success only after `sent`.

In a dedicated bot's turn the outcome is also kept here (memory only, bounded) so the turn can store it on the bot's
reply in the inbox (`take`), where the owner sees what was passed on and what was not.
"""
from __future__ import annotations

import json
import re
import threading
import time
from collections import deque
from typing import Any, Awaitable, Callable, List

SENT, FAILED, UNKNOWN = "sent", "failed", "unknown"
STATUSES = (SENT, FAILED, UNKNOWN)

MAX_KEPT = 200          # outcomes held for bot turns, all bots together
MAX_PER_TURN = 10       # outcomes stored on one reply
REASON_MAX = 200

_SEND_WORDS = frozenset({"send", "forward"})
_NOT_A_MESSAGE = frozenset({"typing", "seen"})
_TIMEOUT = re.compile(r"timed?\s?out|deadline exceeded|không phản hồi sau", re.I)
_ID_KEYS = ("messageId", "msgId", "message_id", "msg_id", "globalMsgId", "id")
_TO_KEYS = ("threadId", "thread_id", "chatId", "chat_id", "groupId", "group_id", "to", "recipient", "recipient_id",
            "userId", "user_id", "email")

PROMPT_RULE = """
## Passing something on

A tool that sends to another person or chat ends its result with a line `DELIVERY: sent`, `DELIVERY: failed` or
`DELIVERY: unknown`. Tell the customer something was passed on only after `DELIVERY: sent`. Tell them it did not go
through only after `DELIVERY: failed`. After `DELIVERY: unknown`, say neither and do not send it again. Never claim a
send you did not make, and never claim a failure no tool reported.
"""

_lock = threading.Lock()
_kept: deque = deque(maxlen=MAX_KEPT)


def is_send_tool(name: Any) -> bool:
    """True for a tool that puts a message in someone's chat or inbox, judged by the words of its name."""
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", str(name or ""))
    words = set(w for w in re.split(r"[^a-z0-9]+", s.lower()) if w)
    return bool(words & _SEND_WORDS) and not (words & _NOT_A_MESSAGE)


def _parsed(text: str) -> Any:
    try:
        return json.loads(text)
    except ValueError:
        pass
    a, b = text.find("{"), text.rfind("}")
    if 0 <= a < b:
        try:
            return json.loads(text[a:b + 1])
        except ValueError:
            return None
    return None


def _one_line(text: Any) -> str:
    return " ".join(str(text or "").split())[:REASON_MAX]


def _message_id(data: Any, depth: int = 0) -> str:
    if depth > 2:
        return ""
    if isinstance(data, dict):
        for k in _ID_KEYS:
            v = data.get(k)
            if isinstance(v, (str, int)) and not isinstance(v, bool) and str(v).strip():
                return str(v).strip()[:80]
        for v in data.values():
            if isinstance(v, (dict, list)):
                found = _message_id(v, depth + 1)
                if found:
                    return found
    elif isinstance(data, list):
        for v in data[:5]:
            found = _message_id(v, depth + 1)
            if found:
                return found
    return ""


def outcome(result: Any) -> dict:
    """{"status": sent | failed | unknown, "message_id": str, "reason": str} of one send tool result."""
    text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, default=str)
    s = str(text or "").strip()
    if s.startswith("ERROR:"):
        reason = _one_line(s[len("ERROR:"):])
        return {"status": UNKNOWN if _TIMEOUT.search(s) else FAILED, "message_id": "", "reason": reason}
    data = _parsed(s) if s else None
    if isinstance(data, dict):
        refused = data.get("success") is False or data.get("ok") is False or (
            bool(data.get("error")) and data.get("success") is not True and data.get("ok") is not True)
        if refused:
            reason = _one_line(data.get("error") or data.get("message") or data.get("description") or "refused")
            return {"status": UNKNOWN if _TIMEOUT.search(reason) else FAILED, "message_id": "", "reason": reason}
        if data.get("success") is True and "messageId" in data and not data.get("messageId"):
            # javis-zalo's success without the id Zalo gives a message: Zalo never confirmed it (as the bot's own reply
            # path reads it, channels/zalo_personal.py).
            return {"status": FAILED, "message_id": "", "reason": "the platform did not confirm the message (no message id)"}
        mid = _message_id(data)
        if mid or data.get("success") is True or data.get("ok") is True:
            return {"status": SENT, "message_id": mid, "reason": ""}
    return {"status": UNKNOWN, "message_id": "",
            "reason": "the tool returned no message id and no success flag, so delivery is not confirmed"}


def line(o: dict) -> str:
    """The one line a model reads under the result."""
    if o.get("status") == SENT:
        return "DELIVERY: sent" + (f" - message id {o['message_id']}." if o.get("message_id") else ".")
    if o.get("status") == FAILED:
        return f"DELIVERY: failed - {o.get('reason') or 'refused'}. Nothing was delivered."
    return (f"DELIVERY: unknown - {o.get('reason') or 'no confirmation'}. It may or may not have arrived: do not report "
            "it as failed or as delivered, and do not send it again.")


def recipient(args: Any) -> str:
    if not isinstance(args, dict):
        return ""
    for k in _TO_KEYS:
        v = args.get(k)
        if isinstance(v, (str, int)) and not isinstance(v, bool) and str(v).strip():
            return str(v).strip()[:120]
    return ""


def _note(tool: str, args: Any, o: dict) -> None:
    """Keep the outcome for the bot turn that made the call (nothing is kept outside a bot's turn)."""
    try:
        import turn_context
        turn = turn_context.current() or {}
    except Exception:      # noqa: BLE001 - the record must never cost the send its result
        return
    bot = str(turn.get("bot_id") or "")
    if not bot:
        return
    with _lock:
        _kept.append({"at": time.time(), "bot_id": bot, "chat_id": str(turn.get("chat_id") or ""),
                      "status": o["status"], "tool": str(tool or "")[:80], "to": recipient(args),
                      "message_id": o.get("message_id") or "", "reason": o.get("reason") or ""})


def take(bot_id: Any, chat_id: Any, since: float) -> List[dict]:
    """The sends a bot's turn made in `chat_id` since `since`, oldest first, and forget them."""
    bot, chat = str(bot_id or ""), str(chat_id or "")
    out, rest = [], []
    with _lock:
        for e in _kept:
            if e["bot_id"] == bot and e["chat_id"] == chat and e["at"] >= since:
                out.append({k: e[k] for k in ("status", "tool", "to", "message_id", "reason")})
            else:
                rest.append(e)
        _kept.clear()
        _kept.extend(rest)
    return out[-MAX_PER_TURN:]


def attach(tool: str, args: Any, result: Any) -> Any:
    """`result` with its DELIVERY line under it. Never raises: a broken receipt returns the result as it was."""
    try:
        o = outcome(result)
        _note(tool, args, o)
        text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, default=str)
        return f"{text}\n\n{line(o)}"
    except Exception:      # noqa: BLE001
        return result


def wrap(call: Callable[[Any], Awaitable[Any]], tool: str) -> Callable[[Any], Awaitable[Any]]:
    """A route's `call` that adds the receipt when a model reads the result. Any other reader gets it untouched."""
    async def _call(args):
        result = await call(args)
        try:
            import tool_result_shaper
            if tool_result_shaper.audience() != "model":
                return result
        except Exception:      # noqa: BLE001
            return result
        return attach(tool, args, result)
    return _call
