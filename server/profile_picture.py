"""Each signed-in person's own profile picture (2026-12-20).

The owner and every other account (accounts.py) may set one picture for themselves on their Account page, and take it
away again to go back to their initials. Nobody sets anyone else's.

Where the picture lives:
- The file goes into the shared, content-addressed avatar store (avatar_upload.py, `STATE_DIR/avatars/`), the same
  store the assistants' and teams' pictures use. Only its NAME is kept: on the account record (`avatar`,
  accounts.set_avatar) for an account, in settings.json under `owner_profile.avatar` for the owner, who has no record
  in accounts.py. A name is checked by `avatar_upload.hop_le` before it is stored and again before it is served.
- The browser crops it square, scales it to 256x256 and encodes it as WebP (JPEG where the browser cannot write
  WebP) before sending it (dashboard/profile-picture.js). Redrawing it on a canvas also drops the EXIF block, so the
  place a photo was taken never reaches the server. The server does no image work (Pillow is not a dependency): it
  takes the body only when its first bytes are PNG, JPEG, WEBP or GIF (never SVG, which can carry script), at most
  MAX_BYTES, and stores it as sent.

Routes (all class "member" in route_access.json, so the owner and every open account reach them):
- POST /me/avatar: the raw picture as the body. Sets the CALLER's own picture; there is no user id in the request, so
  an account cannot name someone else.
- POST /me/avatar/remove: clears the caller's own picture. The file stays in the store (another assistant, team or
  person may use the same picture, as names are content hashes).
- GET /accounts/{user_id}/avatar: one person's picture, for the places the dashboard shows people. Who may see whose
  (`may_see`): the owner sees everyone's; another account sees its own, the owner's, and those of the people it is in
  an active team with (team_people). Anything else, and a person with no picture, is the same 404, so the route says
  nothing about which accounts exist. This route serves only the person pictures: the store itself
  (GET /avatars/{name}) stays owner-only, because it also holds the assistants' and teams' pictures and the large
  uncropped copies (`avatars/full/`), which an account has no reason to read.
"""
import asyncio
import re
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
_STEM = re.compile(r"[0-9a-f]{20}")


def current(user_id) -> str:
    """The name of this person's picture in the avatar store, "" when they have none (or its file is gone)."""
    uid = identity.clean_user_id(user_id)
    if not uid:
        return ""
    if uid == identity.OWNER_ID:
        name = ((cfgmod.read_settings().get("owner_profile") or {}).get("avatar")) or ""
    else:
        name = (accounts.get(uid) or {}).get("avatar") or ""
    return name if avatar_upload.hop_le(name) else ""


def url(user_id) -> str:
    """Where the dashboard loads this person's picture from, "" when they have none. The `v` part is the picture's own
    hash, so a new picture is a new address and the old one may be kept by the browser."""
    uid = identity.clean_user_id(user_id)
    name = current(uid)
    return f"/accounts/{uid}/avatar?v={name.split('.', 1)[0]}" if name else ""


def _store(user_id: str, name: str) -> None:
    if user_id == identity.OWNER_ID:
        cfgmod.update_settings({"owner_profile": {"avatar": name}})
    else:
        accounts.set_avatar(user_id, name)


def save(user_id, data: bytes) -> str:
    """Store `data` as this person's own picture and return its name. ValueError with one of avatar_empty,
    avatar_too_big, avatar_type, no_account."""
    uid = identity.clean_user_id(user_id)
    if not uid or not accounts.usable(uid):
        raise ValueError("no_account")
    if data is not None and len(data) > MAX_BYTES:
        raise ValueError("avatar_too_big")
    name = avatar_upload.luu(data or b"")
    try:
        _store(uid, name)
    except accounts.AccountError as e:
        raise ValueError("no_account") from e
    return name


def clear(user_id) -> None:
    uid = identity.clean_user_id(user_id)
    if not uid or not accounts.usable(uid):
        raise ValueError("no_account")
    try:
        _store(uid, "")
    except accounts.AccountError as e:
        raise ValueError("no_account") from e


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
    }.get(code, localefmt.chu("Chỉ nhận ảnh PNG, JPG, WEBP hoặc GIF.", "Only PNG, JPG, WEBP or GIF pictures are accepted."))
    return JSONResponse({"ok": False, "code": code, "error": text},
                        status_code=413 if code == "avatar_too_big" else 400)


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
            return avatar_upload.duong_dan(current(user_id))

        p = await asyncio.to_thread(_find)
        if p is None:
            return JSONResponse({"error": "not found"}, status_code=404)
        # The address carries the picture's hash (`url`): asked with the current one, the answer never changes and the
        # browser may keep it; asked without it (or with an old one), it is checked again each time.
        keep = bool(_STEM.fullmatch(v or "")) and p.name.startswith(v)
        return FileResponse(str(p), headers={
            "Cache-Control": "private, max-age=31536000, immutable" if keep else "private, no-cache",
            "X-Content-Type-Options": "nosniff"})
