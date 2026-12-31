"""Owner-requested notices to a private assistant chat. Never enqueue work for the recipient."""
from __future__ import annotations

import asyncio
import hashlib
import re

import identity
import localefmt
import notice_names
import turn_context

PREFIX = "web:agent-dm:"
_register = _deliver = _same_brain = None


def configure(register, deliver, same_brain):
    global _register, _deliver, _same_brain
    _register, _deliver, _same_brain = register, deliver, same_brain


def request_text(text, update=False):
    """The owner's own words, before memory and tool context are added, when they read as a request to tell someone; ""
    otherwise. Who is asked for is `notice_names.recipients`."""
    text = str(text or "").strip()
    q = notice_names.plain(text)
    # A question asks about a message, unless it is the message: "Nhắn cho Mai: đơn này xong chưa?" (issue #2777).
    if not q or len(q) > 1200 or "?" in re.split(r"[:\n\"“«]", text, maxsplit=1)[0]:
        return ""
    # Qualify the command, not the content ("tell Mai the order is not paid yet").
    verb = re.search(notice_names.VERB, q)
    if not verb or re.search(r"\b(?:dung|khong|chua|neu|vi du|co the|tai sao|sao lai|why|should|never|do not|don['’]t|if|example)\b",
                             q[:verb.start()]):
        return ""
    if update:
        # A reference to a schedule in the message body does not authorize listing or changing jobs.
        job = re.search(r"\b(?:lich|cron|nhac hen|viec lap|viec dinh ky|schedule|reminder|job)\b", q)
        if not job or not re.search(r"\b(?:cho|toi|den|sang|ve|to|notify|tell)\s+\S", q[job.end():]):
            return ""
    return text


async def address(brain: str, slug: str, display_name="", update=False, names=()) -> str:
    """Pin the recipient at creation. A new assistant with a recycled slug cannot receive old reports. `names`: (slug,
    display name) of every assistant in the brain."""
    turn = turn_context.current() or {}
    if (not _register or turn.get("kenh") != "dashboard" or not turn.get("la_chu") or turn.get("bot_id")
            or not turn.get("session_id") or not turn.get("brain") or not _same_brain(brain, turn["brain"])):
        raise ValueError("Only the owner's dashboard chat in this brain can request an assistant notice.")
    request = request_text(turn.get("notice_request"), update)
    if slug not in notice_names.recipients(request, dict([*names, (slug, display_name)]).items()):
        raise ValueError("The owner's latest message does not directly ask to notify this assistant. Ask the owner to send one "
                         f"line in this form: \"Nhắn cho {display_name or slug}: <the message>\" (in English \"Tell "
                         f"{display_name or slug}: <the message>\"). Several names may be listed in it.")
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
        sid = sessions.create_session(brain=root, channel=f"agent:{slug}", title=slug, user_id=identity.OWNER_ID)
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
