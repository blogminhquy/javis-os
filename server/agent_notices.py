"""Owner-requested notices to a private assistant chat. Never enqueue work for the recipient."""
from __future__ import annotations

import asyncio
import hashlib
import re
import unicodedata

import localefmt
import turn_context

PREFIX = "web:agent-dm:"
_register = _deliver = _same_brain = None


def configure(register, deliver, same_brain):
    global _register, _deliver, _same_brain
    _register, _deliver, _same_brain = register, deliver, same_brain


def _plain(text):
    value = unicodedata.normalize("NFD", str(text or "").lower().replace("đ", "d"))
    return " ".join("".join(c for c in value if not unicodedata.combining(c)).split())


def request_text(text, update=False):
    """Recognize a direct request in the owner's own words, before adding memory and tool context."""
    q = _plain(text)
    if not q or len(q) > 1200 or "?" in q:
        return ""
    # Qualify the command, not the content ("tell Mai the order is not paid yet").
    verb = re.search(r"\b(?:bao|nhan|gui|chuyen|notify|tell|send|forward|report)\b", q)
    if not verb or re.search(r"\b(?:dung|khong|chua|neu|vi du|co the|tai sao|sao lai|why|should|never|do not|don't|if|example)\b",
                             q[:verb.start()]):
        return ""
    if update:
        # A reference to a schedule in the message body does not authorize listing or changing jobs.
        job = re.search(r"\b(?:lich|cron|nhac hen|viec lap|viec dinh ky|schedule|reminder|job)\b", q)
        if not job or not re.search(r"\b(?:cho|toi|den|sang|ve|to|notify|tell)\s+\S", q[job.end():]):
            return ""
    return q


def _names_recipient(request, name):
    name = _plain(name)
    if not name:
        return False
    prefix = (r"\b(?:bao|gui|nhan|chuyen|notify|tell|send|forward|report)\b"
              r"(?:.{0,120}?\b(?:cho|toi|den|sang|ve|to|with)\b)?"
              r"\s+(?:(?:tro ly|cong su|agent|assistant|chat|the)\s+)*@?")
    return bool(re.search(prefix + re.escape(name) + r"(?![\w-]|\.\w)", request))


async def address(brain: str, slug: str, display_name="", update=False) -> str:
    """Pin the recipient at creation. A new assistant with a recycled slug cannot receive old reports."""
    turn = turn_context.current() or {}
    if (not _register or turn.get("kenh") != "dashboard" or not turn.get("la_chu") or turn.get("bot_id")
            or not turn.get("session_id") or not turn.get("brain") or not _same_brain(brain, turn["brain"])):
        raise ValueError("Only the owner's dashboard chat in this brain can request an assistant notice.")
    request = request_text(turn.get("notice_request"), update)
    if not any(_names_recipient(request, name) for name in (slug, display_name)):
        raise ValueError("Ask the owner to name the recipient in a direct notification request.")
    key = await asyncio.to_thread(_register, brain, slug)
    if not key:
        raise ValueError("Assistant unavailable.")
    return f"{PREFIX}{slug}:{key}"


def destination(address: str, root: str, current_key, brain_keys, sessions, goals) -> str:
    """Resolve at delivery so closing or archiving a session never redirects the notice to Javis Core."""
    import agent_jobs
    slug, _, key = address[len(PREFIX):].partition(":")
    if (not address.startswith(PREFIX) or not key or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}", slug)
            or ".." in slug or current_key(root, slug) != key):
        raise ValueError("Assistant unavailable or replaced.")
    sid = agent_jobs.report_session(key, slug, brain_keys(root), sessions, goals)
    if not sid:
        sid = sessions.create_session(brain=root, channel=f"agent:{slug}", title=slug)
    if not sid:
        raise ValueError("Assistant chat unavailable.")
    return f"web:{sid}"


async def send(brain: str, target: str, message: str):
    turn = turn_context.current() or {}
    sender = turn.get("assistant") or "Javis"
    text = localefmt.chu(f"Thông báo từ {sender}", f"Notice from {sender}") + "\n\n" + message
    dedup = ""
    if turn.get("message_id"):
        fields = (brain, turn["session_id"], turn["message_id"], target, message)
        dedup = "agent-notice:" + hashlib.sha256(repr(fields).encode()).hexdigest()
    ok, error = await _deliver(target, text, brain=brain, source="agent", group="agent", dedup=dedup)
    if not ok:
        raise ValueError(error or "Assistant notice failed.")
