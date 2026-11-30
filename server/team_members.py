"""Team member accounts: the owner signs in people of their team, each with a role (2026-11-30).

Before this Javis had exactly one account, the owner's. A shop of five people shared that password, so everyone had
every power and nobody could tell who did what. Now the owner creates member accounts on the Account page:

  manager  - reads the whole brain (tasks, customer inbox, chatbots, assistants, workflows, skills, files) and answers
             customers in the inbox. Never the machine: accounts, security, models and keys, connections, plugins,
             terminal, backups, updates.
  staff    - the customer inbox (read and reply), the Kanban board and the brain's files, read only.
  viewer   - reads what staff reads and changes nothing.

What no member gets in this first version, whatever the role: anything that makes Javis's AI act. Every AI run today
carries the owner's own powers (a CLI engine has its own shell; a Kanban job, loop, reminder, workflow or agent runs at
`full` by default; an agent or loop file edited in the brain is run as written). A member who could start one could do
whatever the owner can, so these stay the owner's until runs are scoped per account:

  - Javis's chat (/ws, /chat, /sessions): its socket also broadcasts every running turn to every open page.
  - Creating or moving Kanban jobs, loops, reminders, workflows, agents, teams; writing files in the brain.
  - Anything outside the brain: the file browser is held to the brain for a member request.

Answering a customer in the inbox stays open: that is the staff's job, and a chatbot there runs at the level its
owner set for it.

The policy is a list of what may be opened, for every role: reads are open to a manager unless the path belongs to the
machine or to the owner personally; writes are open only where the role lists them. A route added tomorrow is
therefore closed to every member for writing until someone opens it here.

Storage: STATE_DIR/.members.json, chmod 600, passwords hashed with the owner's own hash (config.hash_password). Kept
out of settings.json on purpose: config.auth_guard_check ends every session when the `auth` block changes outside
Javis, and a member edit there would read as an attack. A member's session is an ordinary session tagged with the
member id in config.SESSION_META, so sign-out, device lists and expiry work as for the owner; every session without
that tag is the owner's, which is every session made before this file existed.
"""
from __future__ import annotations

import contextvars
import json
import os
import re
import secrets
import time
from typing import Optional

import config as cfgmod

OWNER = "owner"
ROLES = ("manager", "staff", "viewer")
USERNAME_RE = re.compile(r"^[A-Za-z0-9._-]{3,32}$")
PASSWORD_MIN = 8
MAX_MEMBERS = 50

_PATH = cfgmod.STATE_DIR / ".members.json"

# The member behind the request being served, or None for the owner (and for code with no request: loops, bots).
# Set by main._auth_guard and the WebSocket routes; read by the file browser to hold a member inside the brain.
CURRENT: contextvars.ContextVar = contextvars.ContextVar("javis_member", default=None)


# ---------------------------------------------------------------- storage

def _load() -> list:
    try:
        data = json.loads(_PATH.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [x for x in data if isinstance(x, dict) and x.get("id")]
    except Exception:  # noqa: BLE001 - no file yet, or unreadable: no members
        pass
    return []


def _save(items: list) -> None:
    tmp = _PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, _PATH)
    try:
        os.chmod(_PATH, 0o600)   # password hashes: owner-only, like .sessions.json (no-op on Windows)
    except Exception:  # noqa: BLE001
        pass


def _public(m: dict) -> dict:
    return {"id": m.get("id", ""), "username": m.get("username", ""), "name": m.get("name", ""),
            "role": m.get("role", "viewer"), "disabled": bool(m.get("disabled")),
            "created": float(m.get("created") or 0), "last_login": float(m.get("last_login") or 0)}


def list_members() -> list:
    return [_public(m) for m in _load()]


def get(member_id: str) -> Optional[dict]:
    for m in _load():
        if m.get("id") == str(member_id or ""):
            return _public(m)
    return None


class MemberError(ValueError):
    """A request the owner must fix (bad name, short password...). `vi`/`en` are the two wordings for the screen."""

    def __init__(self, vi: str, en: str):
        super().__init__(en)
        self.vi, self.en = vi, en


def _clean_username(username) -> str:
    name = str(username or "").strip()
    if not USERNAME_RE.match(name):
        raise MemberError("Tên đăng nhập 3-32 ký tự, chỉ chữ không dấu, số và . _ -",
                          "The username must be 3-32 characters: letters, digits and . _ - only")
    return name


def _clean_password(password) -> str:
    pw = cfgmod.clean_password(password)
    if len(pw) < PASSWORD_MIN:
        raise MemberError(f"Mật khẩu tối thiểu {PASSWORD_MIN} ký tự", f"The password needs at least {PASSWORD_MIN} characters")
    return pw


def _clean_role(role) -> str:
    r = str(role or "").strip().lower()
    if r not in ROLES:
        raise MemberError("Vai trò không hợp lệ", "Unknown role")
    return r


def _taken(name: str, items: list, skip_id: str = "") -> bool:
    low = name.casefold()
    if cfgmod.username_matches(name):
        return True   # the owner's own name
    return any(str(m.get("username") or "").casefold() == low and m.get("id") != skip_id for m in items)


def create_member(username, password, role, name: str = "") -> dict:
    items = _load()
    if len(items) >= MAX_MEMBERS:
        raise MemberError(f"Tối đa {MAX_MEMBERS} thành viên", f"At most {MAX_MEMBERS} members")
    uname = _clean_username(username)
    if _taken(uname, items):
        raise MemberError("Tên đăng nhập này đã có người dùng", "This username is already taken")
    pw = _clean_password(password)
    h, salt = cfgmod.hash_password(pw)
    m = {"id": "mem_" + secrets.token_hex(6), "username": uname, "name": str(name or "").strip()[:60],
         "role": _clean_role(role), "password_hash": h, "salt": salt, "disabled": False,
         "created": time.time(), "last_login": 0.0}
    items.append(m)
    _save(items)
    return _public(m)


def update_member(member_id, role=None, disabled=None, password=None, name=None) -> dict:
    """Change one member. A new role, a lock or a new password ends that member's sessions on every device."""
    items = _load()
    for m in items:
        if m.get("id") != str(member_id or ""):
            continue
        end_sessions = False
        if role is not None:
            new_role = _clean_role(role)
            end_sessions = end_sessions or new_role != m.get("role")
            m["role"] = new_role
        if disabled is not None:
            end_sessions = end_sessions or bool(disabled)
            m["disabled"] = bool(disabled)
        if password is not None and str(password) != "":
            m["password_hash"], m["salt"] = cfgmod.hash_password(_clean_password(password))
            end_sessions = True
        if name is not None:
            m["name"] = str(name or "").strip()[:60]
        _save(items)
        if end_sessions:
            drop_sessions(m["id"])
        return _public(m)
    raise MemberError("Không tìm thấy thành viên", "Member not found")


def delete_member(member_id) -> bool:
    items = _load()
    rest = [m for m in items if m.get("id") != str(member_id or "")]
    if len(rest) == len(items):
        return False
    _save(rest)
    drop_sessions(str(member_id))
    return True


def authenticate(username, password) -> Optional[dict]:
    """The member this name and password open, or None. A locked member never opens."""
    want = str(username or "").strip().casefold()
    if not want or not cfgmod.clean_password(password):
        return None
    items = _load()
    for m in items:
        if str(m.get("username") or "").casefold() != want:
            continue
        ok = False
        for cand in dict.fromkeys((str(password), cfgmod.clean_password(password))):
            h, _ = cfgmod.hash_password(cand, m.get("salt"))
            if secrets.compare_digest(h, str(m.get("password_hash") or "")):
                ok = True
        if not ok or m.get("disabled"):
            return None
        m["last_login"] = time.time()
        _save(items)
        return _public(m)
    return None


def change_own_password(member_id, current, new) -> None:
    items = _load()
    for m in items:
        if m.get("id") != str(member_id or ""):
            continue
        h, _ = cfgmod.hash_password(cfgmod.clean_password(current), m.get("salt"))
        h_raw, _ = cfgmod.hash_password(str(current or ""), m.get("salt"))
        stored = str(m.get("password_hash") or "")
        if not (secrets.compare_digest(h, stored) or secrets.compare_digest(h_raw, stored)):
            raise MemberError("Mật khẩu hiện tại không đúng", "The current password is wrong")
        m["password_hash"], m["salt"] = cfgmod.hash_password(_clean_password(new))
        _save(items)
        return
    raise MemberError("Không tìm thấy thành viên", "Member not found")


# ---------------------------------------------------------------- sessions

def tag_session(token: str, member_id: str) -> None:
    meta = cfgmod.SESSION_META.setdefault(token, {})
    meta["member"] = str(member_id)
    cfgmod._save_session_meta()


def session_member_id(token: str) -> str:
    return str((cfgmod.SESSION_META.get(token or "") or {}).get("member") or "")


def member_for_session(token: str):
    """(is_member, member). (False, None) = the owner's session. (True, None) = a member session whose account is gone
    or locked: the caller ends it. (True, member) = a live member session."""
    mid = session_member_id(token)
    if not mid:
        return False, None
    m = get(mid)
    if not m or m.get("disabled"):
        return True, None
    return True, m


def drop_sessions(member_id: str) -> int:
    n = 0
    for tok in [t for t, meta in list(cfgmod.SESSION_META.items()) if (meta or {}).get("member") == member_id]:
        cfgmod.drop_session(tok)
        n += 1
    return n


# ---------------------------------------------------------------- what each role may open

def _match(path: str, prefixes) -> bool:
    """`path` is one of `prefixes` or lies under it. "/chat" matches "/chat/x", never "/chatbots"."""
    return any(path == p or path.startswith(p.rstrip("/") + "/") for p in prefixes)


# Every member, any method: their own account and reads every page batches on load (read_batch.py runs each batched
# read back through the auth guard with the caller's cookie, so /batch opens nothing by itself).
_COMMON_ANY = ("/auth/logout", "/auth/me", "/client-errors", "/batch")
# Every member, reads: the app shell.
_COMMON_GET = ("/health", "/version", "/app-version", "/favicon.ico", "/sw.js", "/robots.txt", "/brand-theme.css",
               "/brand-logo", "/branding", "/avatars", "/pet-icon", "/changelog", "/auth/status", "/ui", "/brains")

# Staff and viewer read these pages.
_READ_PAGES = ("/kanban", "/tasks", "/viec", "/conversations", "/files", "/channels/accounts")
# Answering customers: the one thing a member changes.
_INBOX_WRITE = ("/conversations",)   # /inbox is the owner's own bell of notifications, not the customer inbox

# A manager reads everything in the brain except these: the machine, its accounts and secrets, and the owner's own
# chats and personal pages.
_MANAGER_READ_DENY = (
    "/auth", "/settings", "/config", "/provider", "/providers", "/model", "/plan-accounts", "/plan-limits",
    "/claude", "/grok", "/antigravity", "/ollama-local", "/openrouter", "/routing", "/runtime", "/plugins", "/packs",
    "/tools", "/terminal", "/ws", "/coding", "/chat", "/sessions", "/projects", "/voice", "/stt", "/tts",
    "/javis-core", "/backup", "/export", "/import", "/update", "/remote-access", "/domain", "/tls-check", "/oauth",
    "/connect", "/logins", "/mcp", "/hub", "/webhooks", "/hooks", "/github", "/gate", "/autostart", "/diag",
    "/cache-keepwarm", "/channels", "/telegram", "/zalo-bot", "/zalo-oa", "/messenger", "/whatsapp", "/wechat",
    "/threads", "/ext", "/.well-known", "/browse", "/path", "/vault", "/push", "/notify", "/notifications", "/memory",
    "/my-tasks", "/inbox", "/teams", "/usage", "/incidents", "/studio", "/brain", "/image", "/s", "/share",
)
_MANAGER_READ_ALLOW = ("/channels/accounts",)


def allowed(role: str, method: str, path: str) -> bool:
    """May a member with `role` make this request? The owner never asks: this is for members only."""
    method = str(method or "GET").upper()
    read = method in ("GET", "HEAD")
    path = str(path or "/")
    if _match(path, _COMMON_ANY):
        return True
    if read and (path == "/" or _match(path, _COMMON_GET)):
        return True
    if role not in ROLES:
        return False
    if not read:
        return role in ("manager", "staff") and _match(path, _INBOX_WRITE)
    if role == "manager":
        import web_security   # GETs that run something (a workflow) are writes in disguise
        if path in web_security.SIDE_EFFECT_GET:
            return False
        return _match(path, _MANAGER_READ_ALLOW) or not _match(path, _MANAGER_READ_DENY)
    return _match(path, _READ_PAGES)


# Rail pages each role sees (dashboard/team-members.js keeps the same lists).
PAGES = {
    "manager": ("conversations", "tasks", "files", "skills", "account"),
    "staff": ("conversations", "tasks", "files", "account"),
    "viewer": ("conversations", "tasks", "files", "account"),
}
