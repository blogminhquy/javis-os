"""Each signed-in person's own profile picture (2026-12-20).

The owner and every other account (accounts.py) may set one picture for themselves on their Account page, and take it
away again to go back to their initials. Nobody sets anyone else's.

Where the picture lives:
- The file goes into its own folder of the avatar store, `STATE_DIR/avatars/people/` (avatar_upload.PEOPLE_DIR), named
  by its content hash, apart from the assistants' and teams' pictures. Only its NAME is kept: on the account record
  (`avatar`, accounts.set_avatar) for an account, in settings.json under `owner_profile.avatar` for the owner, who has
  no record in accounts.py. A name is checked (`avatar_upload.person_ok`) before it is stored and before it is served.
- Every name in that folder is on an account record or the owner's profile, so the set of names in use is small and
  fully known: when a picture is changed or removed, and when an account is removed, its old file is deleted unless
  someone else names the same picture (`drop_if_unused`). A file written for a change that then failed to be stored
  is dropped the same way. So an account holds at most one file, and changes are capped at CHANGES_PER_DAY per account
  (in memory, per server run), so a script cannot churn the disk.
- The browser crops it square, scales it to 256x256 and encodes it as WebP (JPEG where the browser cannot write
  WebP) before sending it (dashboard/profile-picture.js). Redrawing it on a canvas also drops the EXIF block, so the
  place a photo was taken never reaches the server. The server does no image work (Pillow is not a dependency): it
  takes the body only when its first bytes are PNG, JPEG, WEBP or GIF (never SVG, which can carry script), at most
  MAX_BYTES, and stores it as sent.

Routes (all class "member" in route_access.json, so the owner and every open account reach them):
- POST /me/avatar: the raw picture as the body. Sets the CALLER's own picture; there is no user id in the request, so
  an account cannot name someone else.
- POST /me/avatar/remove: clears the caller's own picture; its file goes too unless another person uses the same one.
- GET /accounts/{user_id}/avatar: one person's picture, for the places the dashboard shows people. Who may see whose
  (`may_see`): the owner sees everyone's; another account sees its own, the owner's, and those of the people it is in
  an active team with (team_people). Anything else, and a person with no picture, is the same 404, so the route says
  nothing about which accounts exist. This route serves only the person pictures: the store itself
  (GET /avatars/{name}) stays owner-only, because it also holds the assistants' and teams' pictures and the large
  uncropped copies (`avatars/full/`), which an account has no reason to read.
"""
import asyncio
import re
import threading
import time
from typing import Callable, Optional

from fastapi import Request
from fastapi.responses import FileResponse, JSONResponse

import accounts
import avatar_upload
import config as cfgmod
import identity
import localefmt

# A 256x256 WebP is some 10 to 40 KB; this leaves room for a JPEG from a browser without WebP and stops anything else.
MAX_BYTES = 512 * 1024
CHANGES_PER_DAY = 20
_DAY_S = 24 * 3600
_STEM = re.compile(r"[0-9a-f]{20}")
# One change at a time: a file written for one person must not be deleted as unused by another person's change before
# its name is stored.
_lock = threading.Lock()
_changes: dict = {}     # user id -> times of its recent changes


def _owner_name() -> str:
    prof = cfgmod.read_settings().get("owner_profile")
    name = prof.get("avatar") if isinstance(prof, dict) else ""
    return name if isinstance(name, str) else ""


def current(user_id) -> str:
    """The name of this person's picture, "" when they have none (or its file is gone)."""
    uid = identity.clean_user_id(user_id)
    if not uid:
        return ""
    name = _owner_name() if uid == identity.OWNER_ID else (accounts.get(uid) or {}).get("avatar") or ""
    return name if avatar_upload.person_ok(name) else ""


def url(user_id) -> str:
    """Where the dashboard loads this person's picture from, "" when they have none. The `v` part is the picture's own
    hash, so a new picture is a new address and the old one may be kept by the browser."""
    uid = identity.clean_user_id(user_id)
    name = current(uid)
    return f"/accounts/{uid}/avatar?v={name.split('.', 1)[0]}" if name else ""


def _in_use() -> Optional[set]:
    """Every picture name a person holds now, None when that cannot be known (the account store is unreadable)."""
    if not accounts.readable():
        return None
    names = {a.get("avatar") or "" for a in accounts.listed()}
    names.add(_owner_name())
    names.discard("")
    return names


def drop_if_unused(name) -> None:
    """Delete the person picture `name` unless someone names it. Nothing is deleted while that is unknown."""
    if not name:
        return
    with _lock:
        _drop_locked(name)


def _drop_locked(name) -> None:
    used = _in_use()
    if used is not None and name not in used:
        avatar_upload.person_delete(name)


def _store(user_id: str, name: str) -> None:
    if user_id == identity.OWNER_ID:
        cfgmod.update_settings({"owner_profile": {"avatar": name}})
    else:
        accounts.set_avatar(user_id, name)


def _held(user_id: str) -> str:
    return _owner_name() if user_id == identity.OWNER_ID else (accounts.get(user_id) or {}).get("avatar") or ""


def _take_change(user_id: str) -> None:
    """Count one change, or ValueError("too_many") past CHANGES_PER_DAY in the last day."""
    now = time.time()
    recent = [t for t in _changes.get(user_id, ()) if now - t < _DAY_S]
    if len(recent) >= CHANGES_PER_DAY:
        _changes[user_id] = recent
        raise ValueError("too_many")
    recent.append(now)
    _changes[user_id] = recent
    if len(_changes) > 4096:          # ids of accounts long gone
        for k in [k for k, v in _changes.items() if not v or now - v[-1] >= _DAY_S]:
            _changes.pop(k, None)


def _change(user_id, data: Optional[bytes]) -> str:
    uid = identity.clean_user_id(user_id)
    if not uid or not accounts.usable(uid):
        raise ValueError("no_account")
    if data is not None and len(data) > MAX_BYTES:
        raise ValueError("avatar_too_big")
    with _lock:
        if data is not None:
            # Refusals that come from the bytes (empty, not a picture) are checked before a change is counted.
            if not data:
                raise ValueError("avatar_empty")
            if not avatar_upload.loai_anh(data):
                raise ValueError("avatar_type")
        old = _held(uid)
        if data is None and not old:
            return ""                 # nothing to take away, nothing counted
        _take_change(uid)
        name = avatar_upload.person_save(data, MAX_BYTES) if data is not None else ""
        try:
            _store(uid, name)
        except accounts.AccountError as e:
            if name:
                _drop_locked(name)
            raise ValueError("no_account") from e
        except Exception:
            if name:
                _drop_locked(name)
            raise
        if old and old != name:
            _drop_locked(old)
    return name


def save(user_id, data: bytes) -> str:
    """Store `data` as this person's own picture and return its name. ValueError with one of avatar_empty,
    avatar_too_big, avatar_type, no_account, too_many."""
    return _change(user_id, data if data is not None else b"")


def clear(user_id) -> None:
    """Take this person's picture away. ValueError no_account or too_many."""
    _change(user_id, None)


def may_see(viewer, target_id, shares_team: Optional[Callable[[str, str], bool]] = None) -> bool:
    """May `viewer` (an identity.Principal) see the picture of `target_id`. Never raises: in doubt, no."""
    try:
        target = identity.clean_user_id(target_id)
        if not target or target != str(target_id or "") or not isinstance(viewer, identity.Principal) or not viewer.known:
            return False
        if viewer.is_owner:
            return True
        me = identity.clean_user_id(viewer.user_id)
        if not me or not accounts.usable(me):
            return False
        if target in (me, identity.OWNER_ID):
            return True
        return bool(shares_team and shares_team(me, target))
    except Exception:  # noqa: BLE001
        return False


async def _capped_body(request: Request, limit: int) -> Optional[bytes]:
    """The body, or None when it is larger than `limit`; never holds more than `limit` bytes (the length the client
    declares is checked first, then the stream is cut the moment it passes the cap)."""
    try:
        if int(request.headers.get("content-length") or 0) > limit:
            return None
    except ValueError:
        return None
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > limit:
            return None
    return bytes(raw)


def _refusal(code: str) -> JSONResponse:
    text = {
        "avatar_too_big": localefmt.chu("Ảnh quá lớn (tối đa 512 KB).", "Picture too large (max 512 KB)."),
        "avatar_empty": localefmt.chu("Không có ảnh nào được gửi.", "No picture was sent."),
        "no_account": localefmt.chu("Tài khoản này không đổi được ảnh lúc này.",
                                    "This account cannot change its picture right now."),
        "too_many": localefmt.chu(f"Hôm nay bạn đã đổi ảnh {CHANGES_PER_DAY} lần. Thử lại vào ngày mai.",
                                  f"You changed your picture {CHANGES_PER_DAY} times today. Try again tomorrow."),
    }.get(code, localefmt.chu("Chỉ nhận ảnh PNG, JPG, WEBP hoặc GIF.", "Only PNG, JPG, WEBP or GIF pictures are accepted."))
    status = {"avatar_too_big": 413, "too_many": 429}.get(code, 400)
    return JSONResponse({"ok": False, "code": code, "error": text}, status_code=status)


def register(app, shares_team: Optional[Callable[[str, str], bool]] = None) -> None:
    """Mount the three routes. `shares_team(a, b)`: are accounts a and b both active people of one team now."""

    def _caller(request: Request) -> str:
        who = identity.of(request)
        return identity.clean_user_id(who.user_id) if who.known else ""

    @app.post("/me/avatar")
    async def me_avatar_set(request: Request):
        uid = _caller(request)
        if not uid:
            return JSONResponse({"ok": False, "error": "unauthorized"}, status_code=401)
        data = await _capped_body(request, MAX_BYTES)
        if data is None:
            return _refusal("avatar_too_big")
        try:
            name = await asyncio.to_thread(save, uid, data)
        except ValueError as e:
            return _refusal(str(e))
        return {"ok": True, "avatar": name, "url": await asyncio.to_thread(url, uid)}

    @app.post("/me/avatar/remove")
    async def me_avatar_remove(request: Request):
        uid = _caller(request)
        if not uid:
            return JSONResponse({"ok": False, "error": "unauthorized"}, status_code=401)
        try:
            await asyncio.to_thread(clear, uid)
        except ValueError as e:
            return _refusal(str(e))
        return {"ok": True, "avatar": "", "url": ""}

    @app.get("/accounts/{user_id}/avatar")
    async def account_avatar_get(user_id: str, request: Request, v: str = ""):
        who = identity.of(request)

        def _find():
            if not may_see(who, user_id, shares_team):
                return None
            return avatar_upload.person_path(current(user_id))

        p = await asyncio.to_thread(_find)
        if p is None:
            return JSONResponse({"error": "not found"}, status_code=404)
        # The address carries the picture's hash (`url`): asked with the current one, the answer never changes and the
        # browser may keep it; asked without it (or with an old one), it is checked again each time.
        keep = bool(_STEM.fullmatch(v or "")) and p.name.startswith(v)
        return FileResponse(str(p), headers={
            "Cache-Control": "private, max-age=31536000, immutable" if keep else "private, no-cache",
            "X-Content-Type-Options": "nosniff"})
