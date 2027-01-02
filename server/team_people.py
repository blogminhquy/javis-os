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

What people do NOT get: people's messages never reach the prompt of an agent, a judge or a job (TeamRunner reads with
`people=False`): those turns run with the owner's rights, so a person's words must not steer them.

2026-12-31, one Team page for the owner and everyone else:

- `rights(user_id, team, ...)` is what a person may do in one team, asked on every call. A permission provider that
  declared the kind "team" (access.team_rights) decides; for a team it does not keep, and with any other provider, the
  rule above stands: read and write, nothing more.
- A person who names an AI coworker of the team by @ gets an answer (team_answers.py). That turn is the PERSON'S: their
  own rights, tools and AI account, never the owner's. The answer is stored as the person's row with `meta.agent`, so
  every rule that keeps people's words away from the owner's agents keeps it away too.
- A line about someone coming, leaving or leading is a person's row with `meta.event` for the same reason: the name in
  it was typed by somebody.
- `dress(msg, viewer, book)` is what any viewer sees of a person's row, and `clean_message` what a person sees of any row.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Optional

import access
import identity
import localefmt

# A person's message: the longest text taken, and the most people one message may name.
TEXT_MAX = 8000
PEOPLE_MAX = 20
EVERYBODY_MAX = 500           # the owner's @all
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


NO_RIGHTS = dict({a: False for a in access.TEAM_ACTIONS}, role="")


def rights(user_id: str, team: Optional[dict], store: Any,
           brain_check: Optional[Callable[[str, str], str]] = None,
           brain_name: Optional[Callable[[str], str]] = None) -> dict:
    """What `user_id` may do in `team` right now: {every action of access.TEAM_ACTIONS: bool, "role": "lead" | "member" |
    ""}. The owner: everything. Never raises: in doubt, nothing.

    A provider that declared the kind "team" answers for a person (access.team_rights); reading the chat also needs an
    active row in `team_people`, which says from when on they read it. Without such an answer the core's own rule
    stands, as it did before that kind existed: an active row and a brain they may open let them read and write, and
    nothing else is open. An archived team is read only for everyone who does not run it."""
    try:
        if not team:
            return dict(NO_RIGHTS)
        uid = identity.clean_user_id(user_id)
        if uid == identity.OWNER_ID:
            return dict({a: True for a in access.TEAM_ACTIONS}, role="")
        if not uid or uid != str(user_id or "") or not access.account_open(uid):
            return dict(NO_RIGHTS)
        row = store.person(team["team_id"], uid) if store is not None else None
        inside = bool(row) and row.get("status") == "active"
        got = access.team_rights(uid, team["team_id"], str(brain_name(team.get("brain_id") or "") or "")
                                 if brain_name is not None else "")
        if got is None:
            ok = inside and brain_check is not None and brain_check(uid, str(team.get("brain_id") or "")) == ""
            got = dict(NO_RIGHTS, enter=ok, send=ok, role="member" if ok else "")
        else:
            for a in ("enter", "send", "files", "agents", "chat"):
                got[a] = got[a] and inside and got["enter"]
        if team.get("status") == "archived":
            for a in ("send", "files", "agents", "people", "chat"):
                got[a] = False
        by = identity.held_viewer(uid)
        if by:                  # an administrator looks at this person's screen (account_view.py): what both may do
            theirs = rights(by, team, store, brain_check, brain_name)
            got = dict(got, **{a: got[a] and theirs[a] for a in access.TEAM_ACTIONS})
        return got
    except Exception:  # noqa: BLE001
        return dict(NO_RIGHTS)


def person_seen(row: Optional[dict], store: Any) -> Optional[dict]:
    """A person's row in a team as it counts for what is shown now: from when on the chat is read. While an administrator
    looks at that person's screen, from when both were in the team; None when the administrator is not in it."""
    by = identity.held_viewer(row["user_id"]) if row else ""
    if not by:
        return row
    theirs = store.person(row["team_id"], by)
    if not theirs or theirs.get("status") != "active":
        return None
    return dict(row, joined_at=max(float(row["joined_at"] or 0), float(theirs["joined_at"] or 0)))


def may_enter(user_id: str, team: Optional[dict], store: Any,
              brain_check: Optional[Callable[[str, str], str]] = None,
              brain_name: Optional[Callable[[str], str]] = None) -> bool:
    """May `user_id` read `team` right now. Never raises: in doubt, no."""
    return rights(user_id, team, store, brain_check, brain_name)["enter"]


def may_be_added(user_id: str, team: dict, brain_check: Optional[Callable[[str, str], str]]) -> bool:
    """May the owner put `user_id` in `team`: a person whose account is open and who may already open its brain."""
    try:
        uid = str(user_id or "")
        if not is_person(uid) or not access.account_open(uid) or brain_check is None:
            return False
        return brain_check(uid, str(team.get("brain_id") or "")) == ""
    except Exception:  # noqa: BLE001
        return False


def clean_files(files: Any) -> list:
    """The files of a message as anyone but the owner sees them: names, never where they are on the machine. `id`: the
    copy they may open (team_files.py); a file without one shows its name only."""
    out = []
    for f in files if isinstance(files, list) else []:
        if isinstance(f, dict):
            one = {"name": str(f.get("name") or ""), "image": bool(f.get("image"))}
            if f.get("id"):
                one.update(id=str(f["id"]), size=int(f.get("size") or 0))
            out.append(one)
    return out[:10]


def clean_meta(meta: Any) -> dict:
    meta = meta if isinstance(meta, dict) else {}
    out = {k: meta[k] for k in _SAFE_META if k in meta}
    if isinstance(meta.get("files"), list):
        out["files"] = clean_files(meta["files"])
    return out


# ---- lines about people (2026-12-31) ----
# What happened, kept as a code and the names it had then, and worded for whoever reads it. `event` is always the first
# key of the meta: sessions._NOT_EVENT finds these rows by it and never counts them as unread messages.
EVENTS = ("created", "renamed", "joined", "left", "removed", "lead", "member")


def event_meta(event: str, who: str, who_name: str = "", by: str = "", by_name: str = "", name: str = "") -> dict:
    out = {"event": str(event), "who": str(who or ""), "who_name": _one_line(who_name)}
    for k, v in (("by", by), ("by_name", by_name), ("name", name)):
        if v:
            out[k] = _one_line(v)
    return out


def _one_line(value: Any, limit: int = 120) -> str:
    return " ".join(str(value or "").split())[:limit]


def event_text(meta: dict) -> str:
    who = str(meta.get("who_name") or "") or localefmt.chu("Một người", "Someone")
    name = str(meta.get("name") or "")
    words = {"created": ("{ai} đã tạo team", "{ai} made this team"),
             "renamed": ("{ai} đổi tên team thành {ten}", "{ai} renamed the team to {ten}"),
             "joined": ("{ai} đã vào team", "{ai} joined the team"),
             "left": ("{ai} đã rời team", "{ai} left the team"),
             "removed": ("{ai} không còn trong team", "{ai} is no longer in the team"),
             "lead": ("{ai} là trưởng nhóm", "{ai} now leads the team"),
             "member": ("{ai} không còn là trưởng nhóm", "{ai} no longer leads the team")}
    vi, en = words.get(str(meta.get("event") or ""), ("{ai} vừa đổi team", "{ai} changed the team"))
    return localefmt.chu(vi, en, ai=who, ten=name)


class Book:
    """Who is who in one team, looked up once per answer: people, the owner and AI coworkers with name, picture and
    badge. `roles(user_id)` gives "lead", "member" or ""; `agent(agent_key)` {"slug", "name", "avatar"}."""

    def __init__(self, roles: Callable[[str], str], agent: Callable[[str], dict], owner_name: str = ""):
        self._roles, self._agent, self.owner_name = roles, agent, str(owner_name or "")
        self._people: dict = {}
        self._agents: dict = {}

    def person(self, uid: str) -> dict:
        uid = str(uid or "")
        if uid not in self._people:
            if uid == identity.OWNER_ID:
                self._people[uid] = {"name": self.owner_name, "avatar": avatar_url(uid), "role": identity.OWNER_ID}
            else:
                try:
                    role = str(self._roles(uid) or "")
                except Exception:  # noqa: BLE001 - a badge is decoration
                    role = ""
                self._people[uid] = {"name": display_name(uid), "avatar": avatar_url(uid), "role": role}
        return self._people[uid]

    def agent(self, key: str) -> dict:
        key = str(key or "")
        if key not in self._agents:
            try:
                got = self._agent(key) or {}
            except Exception:  # noqa: BLE001
                got = {}
            self._agents[key] = {"slug": str(got.get("slug") or ""), "name": str(got.get("name") or ""),
                                 "avatar": got.get("avatar")}
        return self._agents[key]


def taken_down(msg: Optional[dict], viewer: str) -> Optional[dict]:
    """A message that was taken down as the page draws it: no words, and who took it down. Any other comes back as it
    is."""
    meta = (msg or {}).get("meta")
    if not isinstance(meta, dict) or not meta.get("gone"):
        return msg
    ref = identity.OWNER_ID if msg.get("author_kind") == "owner" else str(msg.get("author_ref") or "")
    by = str(meta.get("gone_by") or "")
    return dict(msg, content="", gone={"mine": by == viewer, "own": by == ref, "name": str(meta.get("gone_name") or "")})


def dress(msg: dict, viewer: str, book: Book, takes_down: bool = False) -> dict:
    """A person's row (`author_kind` "member") as the page draws it, for any viewer: the name, picture and badge of who
    wrote it; the words of a line about people; who took a message down; the AI coworker that answered and for whom.
    `takes_down`: the viewer may take other people's messages down. Any other row comes back as it is."""
    if (msg or {}).get("author_kind") != "member":
        return msg
    meta = msg.get("meta") if isinstance(msg.get("meta"), dict) else {}
    ref = str(msg.get("author_ref") or "")
    who = book.person(ref)
    out = dict(msg, author_name=str(meta.get("was") or "") or who["name"], author_avatar=who["avatar"], author_role=who["role"],
               mine=ref == viewer, down=False)
    if meta.get("event"):
        out.update(event=str(meta["event"]), content=event_text(meta), mine=False)
        return out
    if meta.get("gone"):
        return taken_down(out, viewer)
    out["down"] = takes_down or ref == viewer
    if meta.get("agent"):
        got = book.agent(str(meta["agent"]))
        out["agent"] = {"slug": got["slug"], "avatar": got["avatar"],
                        "name": got["name"] or str(meta.get("agent_name") or "")}
        out["asked_by"] = {"name": who["name"], "you": ref == viewer}
        out["mine"] = False
        if meta.get("failed"):
            out["failed"] = str(meta.get("why") or "") if ref == viewer or viewer == identity.OWNER_ID else ""
    return out


def clean_message(msg: Optional[dict], viewer: str, name_of_agent: Optional[Callable[[str], str]] = None,
                  owner_name: str = "", book: Optional[Book] = None, takes_down: bool = False) -> Optional[dict]:
    """What a person (`viewer`) sees of one team message, or None for no message."""
    if not msg:
        return None
    if book is None:
        book = Book(lambda _uid: "", lambda key: {"name": name_of_agent(key) if name_of_agent else ""}, owner_name)
    kind = str(msg.get("author_kind") or "")
    ref = str(msg.get("author_ref") or "")
    out = {"id": int(msg.get("id") or 0), "ts": msg.get("ts") or 0, "content": str(msg.get("content") or ""),
           "author_kind": kind if kind in ("member", "agent", "owner") else "system", "author_ref": "",
           "author_name": "", "reply_to": msg.get("reply_to"), "meta": clean_meta(msg.get("meta"))}
    if kind == "member":
        got = dress(msg, viewer, book, takes_down)
        out.update({k: got[k] for k in ("content", "author_name", "author_avatar", "author_role", "event", "gone", "down",
                                        "agent", "asked_by", "failed") if k in got})
        out["author_ref"] = ref
        if got.get("event"):
            out["author_kind"], out["author_ref"], out["author_name"] = "system", "", ""
        elif got.get("mine"):
            out["mine"] = True
            cmid = own_client_id(viewer, msg.get("client_msg_id"))
            if cmid:
                out["client_msg_id"] = cmid
    elif kind == "agent":
        got = book.agent(ref) if ref else {}
        out.update(author_name=str(got.get("name") or ""), author_slug=str(got.get("slug") or ""),
                   agent={"slug": str(got.get("slug") or ""), "name": str(got.get("name") or ""),
                          "avatar": got.get("avatar")})
    elif kind == "owner":
        who = book.person(identity.OWNER_ID)
        out.update(author_name=who["name"] or owner_name, author_avatar=who["avatar"], author_role=identity.OWNER_ID)
        out["content"] = with_quote(msg)["content"] or ""
        # The names line stored for the AI turns ("📎 a.pdf") is not shown twice: the files show as chips.
        if out["meta"].get("files"):
            out["content"] = FILES_LINE.sub("", out["content"])
        got = taken_down(msg, viewer)
        if got.get("gone"):
            out.update(content="", gone=got["gone"])
    else:
        out["content"] = system_text(msg)
    return out


# A reply starts with the words it answers, as lines behind ">" (chat-quote.js), after the skill it may call.
_SKILL = re.compile(r"^\[SKILL: [A-Za-z0-9_-]+\n[^\]]*\]\n\n")
_QUOTE = re.compile(r"^((?:\[SKILL: [A-Za-z0-9_-]+\n[^\]]*\]\n\n)?)((?:>[^\n]*(?:\n|$))+)\s*")


def lift_quote(text: str) -> tuple:
    """(the quoted block, the message without it) of a reply; ("", text) when it quotes nothing."""
    m = _QUOTE.match(str(text or ""))
    return (m.group(2).strip(), (m.group(1) + text[m.end():]).strip()) if m else ("", str(text or ""))


def with_quote(msg: Optional[dict]) -> Optional[dict]:
    """The owner's reply to a person as the page shows it: the words it answers on top. They are kept beside the message
    (`meta.quote`) and not in it, because the message is read by the owner's AI coworkers and a person's words are not
    for them, quoted or not."""
    quote = ((msg or {}).get("meta") or {}).get("quote")
    if not isinstance(quote, str) or not quote:
        return msg
    text = str(msg.get("content") or "")
    skill = _SKILL.match(text)               # the page reads a skill call only at the very start
    head = skill.group(0) if skill else ""
    return dict(msg, content=head + quote + "\n\n" + text[len(head):])


# The line POST /teams/{id}/messages adds under the owner's words for the AI turns: the paperclip and the file names.
FILES_LINE = re.compile("(?:\n\n)?\U0001F4CE [^\n]*$")
