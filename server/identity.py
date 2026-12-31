"""Who is behind a request or a chat turn.

Javis has one account, the owner. This module gives every request and every dashboard turn a named
principal, so code that needs to know who is acting asks one place instead of assuming the owner.
Today every signed-in principal is the owner, so nothing behaves differently; a later account
store only has to hand out other ids.

Rules this module holds:
- An unknown caller is NOBODY, never the owner. Code that forgets to set a principal fails closed.
- A view (2026-12-31, account_view.py: the owner, or someone the permission provider lets, uses Javis as another
  account sees it) runs as that account: `user_id` is the account looked at, so every check, picture, file and socket
  answers with its rights and never with the viewer's. `viewer` is who is really there. access.py gives a viewer that is
  not the owner the narrower of the two, and account_view.ROUTES says what a view may do at all.
- `acting_as` is part of the plugin API and always empty: no view was ever built that way round.
- The turn dict of `turn_context` is not changed here. `stamp_turn` adds extra keys at the call
  site, the same way the assistant and lane keys are added, and `turn_context._copy` keeps them.
"""
import re
from contextvars import ContextVar
from dataclasses import dataclass

import turn_context

OWNER_ID = "owner"

# How the principal was established. "session" a browser cookie, "token" an API token, "local" a
# request from this machine while no sign-in is required, "system" the server itself (background
# work, the in-process chat socket of the chat API).
VIA = ("session", "token", "local", "system")

_USER_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")


def clean_user_id(value) -> str:
    """A stored user id, or "" when the value is not one. Lowercase ASCII, at most 40 characters."""
    value = str(value or "").strip().lower()
    return value if _USER_ID_RE.match(value) else ""


@dataclass(frozen=True)
class Principal:
    user_id: str = ""
    via: str = ""
    acting_as: str = ""
    viewer: str = ""        # who is really there while `user_id` is only looked at (a view), "" as a rule

    @property
    def known(self) -> bool:
        return bool(self.user_id)

    @property
    def is_owner(self) -> bool:
        return self.user_id == OWNER_ID

    def as_dict(self) -> dict:
        return {"user_id": self.user_id, "via": self.via, "acting_as": self.acting_as,
                **({"viewer": self.viewer} if self.viewer else {})}


NOBODY = Principal()


def owner(via: str = "") -> Principal:
    return Principal(OWNER_ID, via if via in VIA else "")


def user(user_id, via: str = "") -> Principal:
    """The principal of a stored user id. An id that is not valid gives NOBODY."""
    uid = clean_user_id(user_id)
    return Principal(uid, via if via in VIA else "") if uid else NOBODY


def view(user_id, viewer, via: str = "") -> Principal:
    """The principal of a view: `viewer` using Javis as `user_id` sees it. NOBODY unless both are ids, two different
    ones, and the account looked at is not the owner's: a view never gives anyone the owner's rights."""
    uid, by = clean_user_id(user_id), clean_user_id(viewer)
    if not uid or not by or uid == by or uid == OWNER_ID:
        return NOBODY
    return Principal(uid, via if via in VIA else "", viewer=by)


def of(request) -> Principal:
    """The principal the auth guard put on this request. NOBODY when there is none."""
    p = getattr(getattr(request, "state", None), "principal", None)
    return p if isinstance(p, Principal) else NOBODY


def put(request, principal: Principal) -> Principal:
    request.state.principal = principal if isinstance(principal, Principal) else NOBODY
    return request.state.principal


# The principal of the request or WebSocket connection being served, for the code it calls. The auth guard binds
# it for an HTTP request; an HTTP middleware never runs for a WebSocket, so that endpoint binds its own. None means
# nothing bound it: see connection().
_CONNECTION: ContextVar = ContextVar("javis_connection_principal", default=None)


def bind_connection(principal: Principal):
    return _CONNECTION.set(principal if isinstance(principal, Principal) else NOBODY)


def reset_connection(token) -> None:
    try:
        _CONNECTION.reset(token)
    except (ValueError, LookupError):
        pass


def connection():
    """The principal a WebSocket endpoint bound for this connection, or None when none did."""
    p = _CONNECTION.get()
    return p if isinstance(p, Principal) else None


def acting_user() -> str:
    """The account behind the code running now: the user of the turn in progress, else of the request or connection
    being served. "" when neither says, which is the server working on its own (start-up, a timer)."""
    turn = turn_context.current()
    if isinstance(turn, dict):
        return turn_user(turn)
    p = connection()
    return p.user_id if p is not None else ""


def viewer_of(user_id) -> str:
    """Who is really there when the code running now runs in a view of the account `user_id` (the turn in progress, else
    the request or connection being served), "" otherwise. Asked about any other account it is "" too: only the account
    looked at has its rights narrowed (access.py)."""
    uid = clean_user_id(user_id)
    turn = turn_context.current()
    if isinstance(turn, dict):
        return clean_user_id(turn.get("viewer")) if uid and turn_user(turn) == uid else ""
    p = connection()
    return p.viewer if p is not None and uid and p.user_id == uid else ""


def held_viewer(user_id) -> str:
    """`viewer_of`, but "" for the owner: the viewer who may see less than the account it looks at, so what is listed for
    that account is narrowed to what both may see."""
    by = viewer_of(user_id)
    return "" if by == OWNER_ID else by


def creator(user_id=None) -> str:
    """What a store keeps as the creator of a new row: "" for the owner, the id for anyone else. `None` asks who is
    acting now. A row with no creator is the owner's, so a single-user install stores nothing new and every row made
    before this field existed already reads correctly."""
    uid = clean_user_id(acting_user() if user_id is None else user_id)
    return "" if uid == OWNER_ID else uid


def created_by(stored) -> str:
    """The account a stored creator value names: the owner when it is empty."""
    return clean_user_id(stored) or OWNER_ID


def stamp_turn(turn: dict, principal: Principal, brain: str = "") -> dict:
    """Record who a turn runs for, and in which brain, on the turn dict itself. A turn stamped with anyone but the
    owner loses the owner flag: stamping can take that flag away, never give it."""
    if not isinstance(turn, dict):
        return turn
    p = principal if isinstance(principal, Principal) else NOBODY
    if not p.is_owner and turn.get("la_chu"):
        turn["la_chu"] = False
    turn["user_id"] = p.user_id
    turn["acting_as"] = p.acting_as
    if p.viewer:
        turn["viewer"] = p.viewer
    if brain:
        turn["brain"] = str(brain)
    return turn


def turn_user(turn) -> str:
    """The user id a turn runs for. A turn made before this field existed, or by code that does not
    stamp yet, falls back to the owner flag: such a turn is the owner's or nobody's."""
    if not isinstance(turn, dict):
        return ""
    if "user_id" in turn:
        return clean_user_id(turn.get("user_id"))
    return OWNER_ID if turn.get("la_chu") else ""


def turn_account(turn) -> str:
    """The account a turn runs for when that is someone other than the owner: its id. "" for the owner's turns and
    for turns that name no account (a customer bot's, code that does not stamp yet), which keep the rules they always
    had. A turn stamped with something that is not an account id (NOBODY) gives NO_ACCOUNT, which is never an id, so
    every check made for it fails instead of reading it as the owner's."""
    if not isinstance(turn, dict) or "user_id" not in turn:
        return ""
    uid = clean_user_id(turn.get("user_id"))
    if not uid:
        return NO_ACCOUNT
    return "" if uid == OWNER_ID else uid


# What `turn_account` gives for a turn stamped with nobody. Not an id (`clean_user_id` refuses it).
NO_ACCOUNT = "-"


def turn_is_owner(turn) -> bool:
    """The owner's turn: the owner's id, and an owner flag that does not say otherwise."""
    return turn_user(turn) == OWNER_ID and bool(turn.get("la_chu", True))
