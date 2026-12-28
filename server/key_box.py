"""Key box (2026-12-28): the owner's own keys and tokens for coding, asked for outside the chat.

When a job needs a key, the model calls `javis_key` op=ask with the NAME of the key. A box opens over the chat, the
owner pastes the value there, and the value goes straight into this store. The model only ever learns the name.

One list for the whole install, shown on the Apps page. Two ways to use a key, both without the value reaching a model:

- `javis_key` op=run starts a command that has it as an environment variable (key_run.py); whatever the command prints is
  masked before anything reads it (key_mask.py),
- `javis_add_mcp` takes `{{key:NAME}}` where a value belongs and Javis fills it in (`fill`), so a service can also be
  connected. The connection remembers which key it came from: a new value reaches it, deleting the key turns it off.

Rules this module keeps:

- A value is encrypted at rest and is given back by no route, no tool and no event. No working encryption: nothing is
  saved.
- Only the owner's own live chat may use a key (`caller`). A chatbot answering customers, another account, a team step,
  an API token, an outside AI and background work are refused, whatever their permission level, and so is a call that
  cannot say whose turn it belongs to.
- A connection made from a key never serves a chatbot either (`may_connect`), and what it answers is masked.
- The routes need a page the owner is signed in to: an API token can neither list nor add a key.

What it does not promise: a command that was given a key can write it to a file or send it somewhere.
"""
from __future__ import annotations

import asyncio
import contextvars
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Awaitable, Callable, Dict, List, Optional, Tuple

from fastapi import APIRouter, Body, Request
from fastapi.responses import JSONResponse

import key_mask
import localefmt

STORE_NAME = "key_box.sqlite3"
MAX_KEYS = 200
MAX_VALUE = 16_000
MAX_NOTE = 200
MAX_ASK = 6                    # names in one box: more than this is a form nobody fills in on a phone
ASK_TTL_S = 24 * 3600
FOLLOW_S = 6 * 3600            # how long Javis may go on with a key by itself after the owner's own turn used it
PAGE = ("session", "local")    # how a turn or a request of a signed-in page comes in (identity.Principal.via)
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")
_SLOT = re.compile(r"\{\{\s*key:\s*([A-Za-z_][A-Za-z0-9_]{0,63})\s*\}\}")
# Names that change how a command itself runs, not what it signs in with.
_RESERVED = frozenset({
    "PATH", "HOME", "SHELL", "USER", "LOGNAME", "PWD", "OLDPWD", "IFS", "ENV", "BASH_ENV", "SHELLOPTS", "BASHOPTS",
    "PROMPT_COMMAND", "PS1", "PS4", "TERM", "LANG", "TZ", "TMPDIR", "TEMP", "TMP", "EDITOR", "PAGER", "NODE_OPTIONS",
    "NODE_PATH", "PYTHONPATH", "PYTHONSTARTUP", "PYTHONHOME", "PERL5OPT", "PERL5LIB", "RUBYOPT", "RUBYLIB",
    "JAVA_TOOL_OPTIONS", "GIT_SSH", "GIT_SSH_COMMAND", "GIT_EXEC_PATH", "PATHEXT", "COMSPEC", "SYSTEMROOT", "WINDIR"})
_RESERVED_STARTS = ("LD_", "DYLD_", "JAVIS_", "BASH_FUNC_", "LC_", "GIT_CONFIG")
WHERE = ("fields", "headers", "env")

NOT_OWNER = ("ERROR: saved keys work only in the owner's own typed chat. This run is not one (a chatbot, another account, "
             "a group, a team, a workflow, a voice call, an API token, an outside AI or background work), so no key was "
             "used. Say in the result what still needs a key.")
NO_TURN = ("ERROR: Javis cannot tell whose chat this call comes from, so no key was used. Saved keys work in chats that run "
           "on Claude, ChatGPT (Codex), an API model or a current Antigravity, not on Grok Build or an older Antigravity. "
           "Tell the person to switch the model of this chat.")
FOLLOW_UP = ("ERROR: Javis opened this turn by itself after background work, so only keys the owner's own message already used "
             "in this chat work here. Tell the person what is needed and wait for a message.")


class KeyBoxError(Exception):
    """Message already worded for the owner."""


def check_name(name: str) -> str:
    """The name as saved. Raises KeyBoxError."""
    name = str(name or "").strip()
    if not _NAME.fullmatch(name):
        raise KeyBoxError(localefmt.chu("Tên khoá chỉ gồm chữ không dấu, số và dấu _, ví dụ OPENAI_API_KEY",
                                      "A key name holds only letters, digits and _, for example OPENAI_API_KEY"))
    if name.upper() in _RESERVED or name.upper().startswith(_RESERVED_STARTS):
        raise KeyBoxError(localefmt.chu(f"{name} là tên riêng của máy, hãy đặt tên khác",
                                      f"{name} is a name the system uses, please pick another one"))
    return name


def check_value(value) -> str:
    value = str(value if value is not None else "").strip()
    if "\0" in value or len(key_mask.squeeze(value.encode("utf-8", "replace"))) < key_mask.MIN_VALUE:
        raise KeyBoxError(localefmt.chu(f"Khoá phải có ít nhất {key_mask.MIN_VALUE} ký tự",
                                      f"A key needs at least {key_mask.MIN_VALUE} characters"))
    if len(value) > MAX_VALUE:
        raise KeyBoxError(localefmt.chu("Khoá quá dài", "This key is too long"))
    return value


def names_of(raw) -> List[str]:
    """Names a model passed: a list, or one text with commas or spaces. Raises KeyBoxError on a name that cannot be one."""
    items = raw if isinstance(raw, (list, tuple)) else re.split(r"[\s,;]+", str(raw or ""))
    out: List[str] = []
    for item in items:
        if str(item or "").strip():
            name = check_name(item)
            if name.upper() not in {x.upper() for x in out}:
                out.append(name)
    return out


# ============================================================
# Store
# ============================================================
class Store:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(self.path), check_same_thread=False)
        try:
            os.chmod(self.path, 0o600)     # before the first value is in it
        except OSError:
            pass
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA busy_timeout=5000")
        self._db.execute("PRAGMA secure_delete=ON")
        self._db.executescript(
            """
            CREATE TABLE IF NOT EXISTS keys (
                name TEXT PRIMARY KEY COLLATE NOCASE, value_enc TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
                created_at REAL NOT NULL, updated_at REAL NOT NULL, used_at REAL NOT NULL DEFAULT 0,
                uses INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS links (
                name TEXT NOT NULL COLLATE NOCASE, conn_id TEXT NOT NULL, place TEXT NOT NULL, item TEXT NOT NULL,
                template TEXT NOT NULL, PRIMARY KEY (name, conn_id, place, item)
            );
            """)
        self._db.commit()

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _run(self, sql: str, args=()) -> int:
        with self._lock:
            n = self._db.execute(sql, args).rowcount
            self._db.commit()
        return n

    def _rows(self, sql: str, args=()) -> List[dict]:
        with self._lock:
            return [dict(r) for r in self._db.execute(sql, args).fetchall()]

    def all(self) -> List[dict]:
        return self._rows("SELECT * FROM keys ORDER BY name COLLATE NOCASE")

    def put(self, name: str, value_enc: str, note: Optional[str]) -> None:
        now = time.time()
        self._run("INSERT INTO keys(name, value_enc, note, created_at, updated_at) VALUES (?,?,?,?,?) "
                  "ON CONFLICT(name) DO UPDATE SET value_enc=excluded.value_enc, updated_at=excluded.updated_at, "
                  "note=CASE WHEN ? THEN excluded.note ELSE keys.note END",
                  (name, value_enc, note or "", now, now, note is not None))

    def drop(self, name: str) -> bool:
        self._run("DELETE FROM links WHERE name=?", (name,))
        return bool(self._run("DELETE FROM keys WHERE name=?", (name,)))

    def used(self, names) -> None:
        for name in names:
            self._run("UPDATE keys SET used_at=?, uses=uses+1 WHERE name=?", (time.time(), name))

    def links(self) -> List[dict]:
        return self._rows("SELECT * FROM links")

    def link(self, name: str, conn_id: str, place: str, item: str, template: str) -> None:
        self._run("INSERT OR REPLACE INTO links(name, conn_id, place, item, template) VALUES (?,?,?,?,?)",
                  (name, conn_id, place, item, template))

    def unlink(self, conn_id: str, place: str = "", item: str = "") -> None:
        if place:
            self._run("DELETE FROM links WHERE conn_id=? AND place=? AND item=?", (conn_id, place, item))
        else:
            self._run("DELETE FROM links WHERE conn_id=?", (conn_id,))


# ============================================================
# Feature
# ============================================================
@dataclass
class KeyBoxDeps:
    state_dir: Callable[[], Path]
    # Request -> True only for a page the owner is signed in to (API tokens are refused)
    has_session: Callable[[Request], bool]
    # async publish(event): to every open page of the owner, never to another account
    publish: Callable[[dict], Awaitable[None]]
    # (session id, brain root, where to report) -> CodingToolContext of the owner's chat: its working folders and level
    workspace: Optional[Callable] = None


def _encrypt(value: str) -> str:
    import secrets_store
    try:
        return secrets_store.encrypt_required(value)
    except RuntimeError as e:
        raise KeyBoxError(localefmt.chu(
            "Máy này chưa mã hoá được dữ liệu nên Javis không lưu khoá. Cài lại Javis hoặc chạy: pip install cryptography",
            "This machine cannot encrypt data, so Javis does not save keys. Reinstall Javis or run: "
            "pip install cryptography")) from e


class KeyBox:
    def __init__(self, deps: KeyBoxDeps):
        self.deps = deps
        self.store = Store(Path(deps.state_dir()) / STORE_NAME)
        self._lock = threading.RLock()
        self._values: Optional[Dict[str, str]] = None
        self._everywhere: Optional[key_mask.Masker] = None
        self._for_conn: Dict[str, key_mask.Masker] = {}
        self._asks: Dict[str, dict] = {}
        self._used_in: Dict[str, Tuple[float, set]] = {}     # chat -> (when, names) its owner's own turns used
        self.router = self._make_router()

    # ---------- values (never leave the server process) ----------
    def _load(self) -> Dict[str, str]:
        import secrets_store
        with self._lock:
            if self._values is None:
                found = {}
                for row in self.store.all():
                    value = secrets_store.decrypt(row["value_enc"])
                    if value:                  # "" when the encryption key of this machine was lost
                        found[row["name"]] = value
                self._values = found
                self._everywhere = None
            return self._values

    def _changed(self) -> None:
        with self._lock:
            self._values = self._everywhere = None
            self._for_conn = {}

    def _saved_name(self, name: str) -> str:
        return next((n for n in self._load() if n.upper() == str(name).upper()), "")

    def values(self, names) -> Tuple[Dict[str, str], List[str]]:
        """({name as asked: value}, names without a saved value)."""
        have, missing = {}, []
        for name in names:
            saved = self._saved_name(name)
            if saved:
                have[name] = self._load()[saved]
            else:
                missing.append(name)
        return have, missing

    def masker(self, given: Optional[Dict[str, str]] = None) -> key_mask.Masker:
        """Hides every form of the values in `given`, and every other saved value that reads like a key."""
        return key_mask.Masker(given or {}, self._load())

    def hide(self, text: str) -> str:
        """`text` without any saved value: for logs and stored conversations (secret_redact)."""
        with self._lock:
            if self._everywhere is None or self._values is None:
                self._everywhere = self.masker()
            masker = self._everywhere
        return masker.text(text)

    def hide_answer(self, conn_id: str, answer):
        """What a connection made from a key answered, without that key: a service may quote what it was sent."""
        with self._lock:
            masker = self._for_conn.get(conn_id)
            if masker is None:
                names = {ln["name"] for ln in self.store.links() if ln["conn_id"] == conn_id}
                masker = self._for_conn[conn_id] = self.masker(self.values(names)[0])
        return _in_every_text(answer, masker.text)

    # ---------- a turn Javis opened by itself ----------
    def used(self, who: "Caller", names) -> None:
        """This caller uses these keys now."""
        self.store.used(names)
        if who.follow_up:
            return                             # going on is not a new permission
        sid, now = who.sid, time.time()
        with self._lock:
            for old in [k for k, (at, _) in self._used_in.items() if now - at > FOLLOW_S]:
                del self._used_in[old]
            self._used_in[sid] = (now, self._used_in.get(sid, (now, set()))[1] | {str(n).upper() for n in names})

    def refusal(self, who: "Caller", names) -> str:
        """Why this caller may not use these keys, "" when it may."""
        if who.why:
            return who.why
        if who.follow_up:
            at, known = self._used_in.get(who.sid, (0, set()))
            if time.time() - at > FOLLOW_S or not {str(n).upper() for n in names} <= known:
                return FOLLOW_UP
        return ""

    # ---------- reading ----------
    def views(self) -> List[dict]:
        """What a page or a tool may see. Never a value."""
        import mcp_store
        live = {c["id"]: c.get("label") or c["id"] for c in mcp_store.list_connections()}
        used_by: Dict[str, List[str]] = {}
        for ln in self.store.links():
            if ln["conn_id"] in live:
                names = used_by.setdefault(ln["name"].upper(), [])
                if live[ln["conn_id"]] not in names:
                    names.append(live[ln["conn_id"]])
        values = self._load()
        return [{"name": r["name"], "note": r["note"], "created_at": r["created_at"], "updated_at": r["updated_at"],
                 "used_at": r["used_at"], "uses": r["uses"], "used_by": used_by.get(r["name"].upper(), []),
                 "ok": r["name"] in values} for r in self.store.all()]

    # ---------- writing ----------
    def save(self, name: str, value, note: Optional[str] = None, replace: bool = False) -> str:
        """Save one key and hand a new value to the connections made from it. Returns the saved name."""
        name, value = check_name(name), check_value(value)
        with self._lock:
            rows = self.store.all()
            known = next((r["name"] for r in rows if r["name"].upper() == name.upper()), "")
            if known and not replace and self._saved_name(name):
                raise KeyBoxError(localefmt.chu(f"Đã có khoá tên {known}. Bấm Thay ở khoá đó để đổi.",
                                              f"A key named {known} exists. Press Replace on it to change it."))
            if not known and len(rows) >= MAX_KEYS:
                raise KeyBoxError(localefmt.chu(f"Kho đã đủ {MAX_KEYS} khoá, hãy xoá bớt",
                                              f"The box already holds {MAX_KEYS} keys, please delete some"))
            self.store.put(known or name, _encrypt(value), None if note is None else str(note).strip()[:MAX_NOTE])
            self._changed()
            if known:
                self._refill(known)
        return known or name

    def delete(self, name: str) -> bool:
        """Delete a key. A connection made from it loses the value and is switched off."""
        import mcp_store
        with self._lock:
            saved = next((r["name"] for r in self.store.all() if r["name"].upper() == str(name or "").strip().upper()), "")
            if not saved:
                return False
            touched = [ln for ln in self.store.links() if ln["name"].upper() == saved.upper()]
            for conn_id in {ln["conn_id"] for ln in touched}:
                mcp_store.forget_values(conn_id, [(ln["place"], ln["item"]) for ln in touched if ln["conn_id"] == conn_id])
                _connection_changed(conn_id)
            self.store.drop(saved)
            self._changed()
            for conn_id in {ln["conn_id"] for ln in touched} - {ln["conn_id"] for ln in self.store.links()}:
                mcp_store.set_owner_only(conn_id, False)           # nothing of a key is left in it
        return True

    # ---------- connections made from a key ----------
    def fill(self, places: Dict[str, Dict[str, str]]) -> Tuple[Dict[str, Dict[str, str]], List[dict]]:
        """`{"headers": {"Authorization": "Bearer {{key:X}}"}}` with the values in place, and what to remember about it
        (`link`). Raises KeyBoxError naming the keys that are not saved."""
        out, slots, missing = {}, [], []
        for place, items in places.items():
            out[place] = {}
            for item, template in (items or {}).items():
                names = _SLOT.findall(str(template))
                have, gone = self.values(names)
                missing += [n for n in gone if n not in missing]
                out[place][item] = _SLOT.sub(lambda m: have.get(m.group(1), ""), str(template))
                slots += [{"name": n, "place": place, "item": item, "template": str(template)} for n in names]
        if missing:
            raise KeyBoxError("No saved key named " + ", ".join(missing) + ". Ask for it with javis_key op=ask.")
        return out, slots

    def link(self, conn_id: str, slots: List[dict]) -> None:
        """Remember that a connection holds the value of a saved key, and keep that connection away from chatbots."""
        import mcp_store
        for s in slots:
            self.store.link(self._saved_name(s["name"]) or s["name"], conn_id, s["place"], s["item"], s["template"])
        if slots:
            mcp_store.set_owner_only(conn_id)
            with self._lock:
                self._for_conn.pop(conn_id, None)

    def edited_by_hand(self, conn_id: str, patch: dict) -> None:
        """The owner typed a value into a connection on the Apps page: that value is theirs now, no longer the key's. With
        no value of a key left in it the connection is an ordinary one again."""
        import mcp_store
        mine = [ln for ln in self.store.links() if ln["conn_id"] == conn_id]
        for ln in mine:
            given = patch.get(ln["place"])
            if isinstance(given, dict) and (given.get(ln["item"]) or (patch.get("prune") and ln["place"] != "fields"
                                                                      and ln["item"] not in given)):
                self.store.unlink(conn_id, ln["place"], ln["item"])
        if mine and not any(ln["conn_id"] == conn_id for ln in self.store.links()):
            mcp_store.set_owner_only(conn_id, False)
        with self._lock:
            self._for_conn.pop(conn_id, None)

    def _refill(self, name: str) -> None:
        import mcp_store
        wanted: Dict[str, Dict[str, Dict[str, str]]] = {}
        for ln in self.store.links():
            if ln["name"].upper() == name.upper():
                wanted.setdefault(ln["conn_id"], {}).setdefault(ln["place"], {})[ln["item"]] = ln["template"]
        for conn_id, places in wanted.items():
            if not mcp_store.get_connection(conn_id):
                self.store.unlink(conn_id)          # deleted on the Apps page
                continue
            try:
                filled, _ = self.fill(places)
            except KeyBoxError:
                continue
            mcp_store.update_connection(conn_id, filled)
            _connection_changed(conn_id)

    # ---------- asking ----------
    def _fresh_asks(self) -> List[dict]:
        old = time.time() - ASK_TTL_S
        with self._lock:
            for k in [k for k, a in self._asks.items() if a["at"] < old]:
                self._asks.pop(k, None)
            return list(self._asks.values())

    def asks(self) -> List[dict]:
        """Boxes still waiting, for a page that has just connected."""
        return [dict(a) for a in self._fresh_asks()]

    def open_ask(self, session_id: str, names: List[str], why: str = "", again: bool = False) -> Optional[dict]:
        """The box of this chat, None when every name already has a value. One box per chat: a second call adds to it."""
        with self._lock:
            wanted = [n for n in names if again or not self._saved_name(n)]
            if not wanted:
                return None
            old = next((a for a in self._fresh_asks() if a["session_id"] == session_id), None)
            merged = list(old["names"]) if old else []
            merged += [n for n in wanted if n.upper() not in {x.upper() for x in merged}]
            if len(merged) > MAX_ASK:
                raise KeyBoxError(f"At most {MAX_ASK} keys at a time.")
            if old:
                self._asks.pop(old["id"], None)
            ask = {"id": "ka_" + secrets.token_hex(8), "session_id": session_id, "names": merged,
                   "have": [n for n in merged if self._saved_name(n)],
                   "why": " ".join(self.hide(str(why or "")).split())[:300], "at": time.time()}
            self._asks[ask["id"]] = ask
            return dict(ask)

    def answer(self, ask_id: str, given) -> List[str]:
        """Save what the owner typed into a box: the names saved. At least one key; an empty line is left as it is."""
        with self._lock:
            ask = next((a for a in self._fresh_asks() if a["id"] == str(ask_id or "")), None)
            if not ask:
                raise KeyBoxError(localefmt.chu("Ô này đã đóng. Bảo Javis hỏi lại nhé.",
                                              "This box is closed. Tell Javis to ask again."))
            given = given if isinstance(given, dict) else {}
            filled = [(n, check_value(given[n])) for n in ask["names"] if str(given.get(n) or "").strip()]
            if not filled:
                raise KeyBoxError(localefmt.chu("Chưa nhập khoá nào", "No key entered yet"))
            saved = [self.save(n, v, replace=True) for n, v in filled]
            self._asks.pop(ask["id"], None)
            return saved

    def close_ask(self, ask_id: str) -> None:
        with self._lock:
            self._asks.pop(str(ask_id or ""), None)

    async def announce(self, new: str = "") -> None:
        """Tell every open page which boxes wait now, and which one has just been asked for."""
        await self.deps.publish({"type": "key_box", "key_box": self.asks(), "new": new})

    # ---------- routes ----------
    def _make_router(self) -> APIRouter:
        router = APIRouter()

        def denied():
            return JSONResponse({"ok": False, "error": localefmt.chu("cần đăng nhập dashboard",
                                                                     "dashboard sign-in required")}, status_code=401)

        def listing() -> dict:
            import secrets_store
            return {"ok": True, "keys": self.views(), "encryption": secrets_store.encryption_available(),
                    "asks": self.asks()}

        @router.get("/key-box")
        async def key_box_list(request: Request):
            if not self.deps.has_session(request):
                return denied()
            return await asyncio.to_thread(listing)

        @router.post("/key-box")
        async def key_box_save(request: Request, payload: dict = Body(None)):
            if not self.deps.has_session(request):
                return denied()
            p = payload or {}
            try:
                name = await asyncio.to_thread(self.save, p.get("name"), p.get("value"), p.get("note"), bool(p.get("replace")))
                return {**await asyncio.to_thread(listing), "saved": name}
            except KeyBoxError as e:
                return JSONResponse({"ok": False, "error": str(e)}, status_code=400)

        @router.post("/key-box/action")
        async def key_box_action(request: Request, payload: dict = Body(None)):
            if not self.deps.has_session(request):
                return denied()
            p = payload or {}
            action = str(p.get("action") or "")
            try:
                if action == "delete":
                    await asyncio.to_thread(self.delete, p.get("name"))
                    return await asyncio.to_thread(listing)
                if action == "answer":
                    saved = await asyncio.to_thread(self.answer, p.get("id"), p.get("values"))
                    await self.announce()
                    return {"ok": True, "saved": saved}
                if action == "skip":
                    self.close_ask(p.get("id"))
                    await self.announce()
                    return {"ok": True}
                raise KeyBoxError(localefmt.chu("Thao tác không có", "No such action"))
            except KeyBoxError as e:
                return JSONResponse({"ok": False, "error": str(e)}, status_code=400)

        return router


def _connection_changed(conn_id: str) -> None:
    """Drop what the hub remembers about a connection whose value has just changed."""
    try:
        import mcp_client
        import mcp_hub
        mcp_client.pool.invalidate(conn_id)
        mcp_hub.invalidate_cache()
    except Exception as e:  # noqa: BLE001 - the saved value is right; the next discovery reads it again
        print(f"[key box] {type(e).__name__}")


def _in_every_text(value, change):
    if isinstance(value, str):
        return change(value)
    if isinstance(value, dict):
        return {k: _in_every_text(v, change) for k, v in value.items()}
    return [_in_every_text(v, change) for v in value] if isinstance(value, (list, tuple)) else value


# ============================================================
# Who is calling
# ============================================================
@dataclass(frozen=True)
class Caller:
    chat: str = ""             # where the chat reports: `web:<session id>` on the page, else its own chat id
    sid: str = ""
    follow_up: bool = False    # Javis opened the turn by itself, after background work or a restart
    why: str = ""              # why no key may be used here


# chat -> id of the last message that joined a running turn there from somewhere else than the owner's page (an outside AI)
_FROM_OUTSIDE: Dict[str, int] = {}


def message_joins(sid: str, message_id, via: str) -> None:
    """A message is put into the running turn of a chat. When it is not from the owner's page, neither that turn nor what
    Javis does after it by itself may use a key. The owner's next message may again."""
    if via not in PAGE:
        _FROM_OUTSIDE[sid] = max(int(message_id or 0), _FROM_OUTSIDE.get(sid, 0))


# While Javis opens a turn by itself because a background command has ended: `way_in` of the turn that started that command.
_GOES_ON: contextvars.ContextVar[Optional[dict]] = contextvars.ContextVar("javis_key_goes_on", default=None)


def goes_on_from(started: Optional[dict]) -> None:
    """The turn opened next in this context finishes the work of that turn (its `way_in`), whoever wrote here since."""
    _GOES_ON.set(dict(started or {}))


def way_in(via: str, message_id=0, self_started: bool = False) -> dict:
    """How a dashboard turn came in, two keys of the turn for `caller`: `via` of the connection it belongs to
    (identity.Principal) and the message it answers. A turn Javis opened by itself answers no new message. It is the
    owner's only when what it goes on from was: the same message run again, or a command whose turn is known."""
    if not self_started:
        return {"via": via, "key_mid": int(message_id or 0)}
    before = {"via": via, "key_mid": message_id} if message_id else (_GOES_ON.get() or {})
    owners = via in PAGE and before.get("via") in (*PAGE, "follow-up")
    return {"via": "follow-up" if owners else "", "key_mid": int(before.get("key_mid") or 0)}


def caller() -> Caller:
    """The owner's own typed chat, or why this is not one. Read from what the host knows about the turn (turn_context),
    never from an argument, and a call without a turn is nobody's."""
    import identity
    import turn_context
    turn = turn_context.current()
    if turn is None:
        return Caller(why=NO_TURN)
    if (not turn.get("la_chu") or identity.turn_account(turn) or turn.get("chat_type") == "group"
            or any(turn.get(k) for k in ("bot_id", "by_bot", "job", "team_gate", "coworker"))):
        return Caller(why=NOT_OWNER)
    channel, via = str(turn.get("kenh") or ""), str(turn.get("via") or "")
    if channel == "dashboard":
        sid = str(turn.get("session_id") or "").strip()
        if not sid or via not in (*PAGE, "follow-up") or int(turn.get("key_mid") or 0) <= _FROM_OUTSIDE.get(sid, -1):
            return Caller(why=NOT_OWNER)
        return Caller(f"web:{sid}", sid, via == "follow-up")
    who = str(turn.get("chat_id") or "").strip()
    if not channel or channel == "cli" or not who:       # "cli": the /chat routes, which take an API token, and voice calls
        return Caller(why=NOT_OWNER)
    return Caller(who, f"{channel}-{who}")


def may_connect() -> bool:
    """Whether this turn may use a connection made from a saved key: the owner's chats and the owner's own background
    work. Never a chatbot, not even one at Full access, nor a job made in its turn, a group, or a call that cannot say
    whose turn it is."""
    import identity
    import turn_context
    turn = turn_context.current()
    return bool(turn) and not (identity.turn_account(turn) or turn.get("bot_id") or turn.get("by_bot")
                               or turn.get("chat_type") == "group")


def edited_by_hand(conn_id: str, patch: dict) -> None:
    if _CURRENT:
        _CURRENT.edited_by_hand(conn_id, patch)


def clean(conn: dict, said):
    """What a connection answered, or the text of its error. One made from a saved key may be quoting that key."""
    return _CURRENT.hide_answer(conn["id"], said) if conn.get("owner_only") and _CURRENT else said


def has_slot(*values) -> bool:
    """Whether any of these (texts, dicts, lists) names a saved key as `{{key:NAME}}`."""
    return bool(_SLOT.search(json.dumps(values, ensure_ascii=False, default=str)))


_CURRENT: Optional[KeyBox] = None


def current() -> Optional[KeyBox]:
    return _CURRENT


def register(app, deps: KeyBoxDeps) -> KeyBox:
    global _CURRENT
    import secret_redact
    feat = KeyBox(deps)
    app.include_router(feat.router)
    _CURRENT = feat
    secret_redact.hide_saved_keys(feat.hide)
    return feat
