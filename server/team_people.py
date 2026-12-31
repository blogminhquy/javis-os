"""Signed-in people in a team chat (G1, 2026-12-17): who may enter a team, and what of a message they see.

A team chat used to hold only the owner and agents. A person (a signed-in account that is not the owner) can now be put
in a team by the owner and write in it. Three rules live here, kept apart from the routes so they are asked the same way
everywhere:

- `may_enter(user_id, team, store, brain_check)`: the owner always. A person only while their account is open
  (access.account_open), they have an active row in `team_people`, and they may open the team's brain
  (`brain_check(user_id, brain_id) == ""`, main.py wires member_chat.brain_refusal through `_member_brain`). Asked on
  every call of a person's route and for every live frame sent to them, so taking any of the three back works at once.
  No brain check given: no.
- `clean_message(msg, ...)`: what a person sees of one message. Content, author name and time, nothing the owner's own
  page adds (reactions, reply outcomes, job titles, judge hints, notes) and no file paths. An agent's internal key stays
  out (`author_ref` is kept only for a person, their account id). A system line keeps its stored text only for a kind
  in SAFE_SYSTEM_KINDS; any other kind, an unknown one included, becomes a short generic line: system lines can carry
  engine errors, plan names, paths and checker output, which belong to the owner and the server log only.
- `display_name(user_id)`: the account's display name for the owner's page and for people's pages.

What people do NOT get: an agent never answers a person's message, and people's messages never reach an agent or judge
prompt (TeamRunner reads with `people=False`): agent turns run with the owner's rights, so a person's words must not
steer them. Calling agents with the caller's rights is later work.
"""
from __future__ import annotations

from typing import Any, Callable, Optional

import access
import identity
import localefmt

# A person's message: the longest text taken, and the most people one message may name.
TEXT_MAX = 8000
PEOPLE_MAX = 20
CLIENT_ID_MAX = 100
# Meta keys a person's page may see, all harmless: what kind of system line it is, who a person's message names,
# whether the leader asked the owner, whether the owner pinned it.
# "task": which tasks a "gave a task" line stands for (member_tasks.py), account and task ids; the card asks for the rest.
_SAFE_META = ("kind", "people", "asks_owner", "decision", "task")
# System line kinds whose stored text is safe for a person, each checked against what writes it: job titles, member and
# assistant names, the owner's switches and their numbers. Nothing here carries an error, a path, a plan or a key.
SAFE_SYSTEM_KINDS = frozenset({"job_opened", "member_added", "member_removed", "agent_created", "work_mode",
                               "authority_granted", "authority_revoked", "job_resumed", "caps_changed", "caps_extended",
                               "task"})
# Kinds that say a job stopped: a person reads that it is paused, not why.
PAUSED_SYSTEM_KINDS = frozenset({"job_blocked", "job_retry_wait", "job_interrupted"})


def system_text(msg: dict) -> str:
    """The text a person reads for a system line: the stored one for a safe kind, else a generic line (default deny)."""
    kind = str((msg.get("meta") or {}).get("kind") or "") if isinstance(msg.get("meta"), dict) else ""
    if kind in SAFE_SYSTEM_KINDS:
        return str(msg.get("content") or "")
    if kind in PAUSED_SYSTEM_KINDS:
        return localefmt.chu("Một việc của nhóm đang tạm dừng.", "A team job is paused.")
    return localefmt.chu("Javis đang xử lý một việc của nhóm.", "Javis is working on a team job.")


def stored_client_id(user_id: str, client_msg_id: str) -> str:
    """The `client_msg_id` a person's message is stored under: their id in front, so two people (or a person and the
    owner) never share one and a resend can only ever find the sender's own message."""
    cmid = str(client_msg_id or "").strip()[:CLIENT_ID_MAX]
    return f"u:{user_id}:{cmid}" if cmid else ""


def own_client_id(user_id: str, stored: Any) -> str:
    """The id the person's page sent, read back from a stored one; "" for anyone else's message."""
    head = f"u:{user_id}:"
    s = str(stored or "")
    return s[len(head):] if s.startswith(head) else ""


def display_name(user_id: str) -> str:
    """The account's display name, its id when it has none or is gone. Never raises."""
    uid = identity.clean_user_id(user_id)
    if not uid:
        return ""
    try:
        import accounts
        rec = accounts.get(uid) or {}
        return str(rec.get("name") or uid)
    except Exception:  # noqa: BLE001 - a name is decoration
        return uid


def avatar_url(user_id: str) -> str:
    """Where the owner's Teams page loads this person's own profile picture from (profile_picture.url), "" when they
    have none. Never raises."""
    try:
        import profile_picture
        return profile_picture.url(user_id)
    except Exception:  # noqa: BLE001 - a picture is decoration
        return ""


def is_person(user_id: str) -> bool:
    """A real account that is not the owner (it exists in accounts.py, locked or not)."""
    uid = identity.clean_user_id(user_id)
    if not uid or uid == identity.OWNER_ID or uid != str(user_id or ""):
        return False
    try:
        import accounts
        return accounts.get(uid) is not None
    except Exception:  # noqa: BLE001
        return False


def may_enter(user_id: str, team: Optional[dict], store: Any,
              brain_check: Optional[Callable[[str, str], str]] = None) -> bool:
    """May `user_id` read and write in `team` right now. Never raises: in doubt, no."""
    try:
        if not team:
            return False
        uid = identity.clean_user_id(user_id)
        if uid == identity.OWNER_ID:
            return True
        if not uid or uid != str(user_id or ""):
            return False
        if not access.account_open(uid):
            return False
        row = store.person(team["team_id"], uid) if store is not None else None
        if not row or row.get("status") != "active":
            return False
        if brain_check is None:
            return False
        return brain_check(uid, str(team.get("brain_id") or "")) == ""
    except Exception:  # noqa: BLE001
        return False


def may_be_added(user_id: str, team: dict, brain_check: Optional[Callable[[str, str], str]]) -> bool:
    """May the owner put `user_id` in `team`: a person whose account is open and who may already open its brain."""
    try:
        uid = str(user_id or "")
        if not is_person(uid) or not access.account_open(uid) or brain_check is None:
            return False
        return brain_check(uid, str(team.get("brain_id") or "")) == ""
    except Exception:  # noqa: BLE001
        return False


def clean_meta(meta: Any) -> dict:
    meta = meta if isinstance(meta, dict) else {}
    out = {k: meta[k] for k in _SAFE_META if k in meta}
    if isinstance(meta.get("files"), list):
        # The names of attached files, never where they are on the machine.
        out["files"] = [{"name": str((f or {}).get("name") or ""), "image": bool((f or {}).get("image"))}
                        for f in meta["files"] if isinstance(f, dict)][:10]
    return out


def clean_message(msg: Optional[dict], viewer: str, name_of_agent: Optional[Callable[[str], str]] = None,
                  owner_name: str = "") -> Optional[dict]:
    """What a person (`viewer`) sees of one team message, or None for no message."""
    if not msg:
        return None
    kind = str(msg.get("author_kind") or "")
    ref = str(msg.get("author_ref") or "")
    if kind == "member":
        name = display_name(ref)
    elif kind == "agent":
        try:
            name = name_of_agent(ref) if name_of_agent and ref else ""
        except Exception:  # noqa: BLE001
            name = ""
    elif kind == "owner":
        name = owner_name
    else:
        name = ""
    content = system_text(msg) if kind not in ("member", "agent", "owner") else str(msg.get("content") or "")
    out = {"id": int(msg.get("id") or 0), "ts": msg.get("ts") or 0, "content": content,
           "author_kind": kind if kind in ("member", "agent", "owner") else "system",
           "author_ref": ref if kind == "member" else "", "author_name": name,
           "reply_to": msg.get("reply_to"), "meta": clean_meta(msg.get("meta"))}
    if kind == "member" and ref == viewer:
        out["mine"] = True
        cmid = own_client_id(viewer, msg.get("client_msg_id"))
        if cmid:
            out["client_msg_id"] = cmid
    return out
