"""The Partners page of an account that is not the owner, beside GET /me/agents (2026-12-31). Rules in member_agents.py.

- `GET /me/agents/get?brain=&slug=`: what the settings column shows of one partner; no `slug`, the form of a new one.
- `POST /me/agents/save` {brain, slug, name, role, prompt, skills, avatar}: make one, or change one it made (a draft).
- `POST /me/agents/pin` {brain, what, slug, on}: its own pin.
- `GET /me/agents/avatar/{name}`: the uploaded picture of a partner it may use.
- `GET /me/chat-search?q=&brain=&channel=`: its own chats whose words match, in the shape of GET /sessions/search.
- `POST /me/sessions/{session_id}/read`: it has this chat of its own on screen; a reply after now shows as unread.

Class "member" (route_access.json). The brain is one it may open, asked on every call; anything it may not have answers
404 like a thing that is not there. The owner answers 400: the owner has the routes these stand beside."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Callable

from fastapi import Request
from fastapi.responses import FileResponse, JSONResponse

import avatar_upload
import localefmt
import member_agents

MAX_BODY = 256 * 1024
HIT_KEYS = ("session_id", "role", "ts", "snippet", "title", "updated_at", "channel")
WORDS = {
    "no_name": ("Đặt tên cho cộng sự đã nhé.", "Give the partner a name first."),
    "bad_name": ("Tên này không dùng được. Đặt tên có chữ cái hoặc số.",
                 "This name cannot be used. Use a name with letters or numbers."),
    "name_taken": ("Bộ não này đã có một cộng sự mang tên đó. Đặt tên khác nhé.",
                   "This brain already has a partner of that name. Pick another name."),
    "too_long": ("Nội dung dài quá, chỉ dẫn tối đa 12.000 ký tự. Rút ngắn lại rồi lưu.",
                 "The text is too long, instructions take at most 12,000 characters. Shorten it, then save."),
    "no_right": ("Bạn chưa được tạo hay sửa cộng sự trong bộ não này. Cần thì nhờ chủ máy cấp quyền.",
                 "You may not create or edit partners in this brain yet. Ask the owner if you need it."),
    "not_found": ("Mục này không còn, hoặc bạn không còn quyền với nó. Cần thì nhờ chủ máy cấp lại.",
                  "This item is gone, or you no longer have access to it. Ask the owner if you need it."),
    "bad_request": ("Yêu cầu không đọc được. Tải lại trang rồi thử lại.",
                    "The request could not be read. Reload the page, then try again."),
}


@dataclass
class Deps:
    member_only: Callable      # request -> (principal, None) or (None, refusal)
    read_body: Callable        # async (request, limit) -> dict or None
    find_brain: Callable       # (user id, brain as sent) -> (folder, "") or ("", refusal)
    default_brain: Callable    # user id -> the brain of a new chat
    roots: Callable            # user id -> every brain folder it may open
    chat_row: Callable         # (user id, session id) -> its own chat, else None
    store: Callable            # -> SessionStore
    announce: Callable         # async (user id, frame): to every open page of that account
    brain_keys: Callable       # brain folder -> its spellings in the chat store
    slug_of: Callable          # name -> file name of a new partner
    language: Callable         # -> language code of the page
    searched: Callable         # (request): its chats were searched, for the log of a look at its screen


def _refusal(e: "member_agents.Refused") -> JSONResponse:
    return JSONResponse({"ok": False, "code": e.code, "error": localefmt.chu(*WORDS.get(e.code, WORDS["bad_request"]))},
                        status_code=e.status)


def register(app, deps: Deps) -> None:
    async def run(request: Request, work, brain=None):
        """work(user id, brain folder) in a worker thread, for an account and a brain it may open now."""
        who, refusal = await asyncio.to_thread(deps.member_only, request)
        if refusal is not None:
            return refusal

        def go():
            uid = who.user_id
            root, why = deps.find_brain(uid, str(brain or "").strip()[:400] or deps.default_brain(uid))
            if why:
                raise member_agents.Refused("not_found", 404)
            return work(uid, root)

        try:
            return {"ok": True, **(await asyncio.to_thread(go) or {})}
        except member_agents.Refused as e:
            return _refusal(e)

    async def body_of(request: Request):
        body = await deps.read_body(request, MAX_BODY)
        return body if isinstance(body, dict) and isinstance(body.get("brain", ""), str) else None

    @app.get("/me/agents/get")
    async def me_agents_get(request: Request, brain: str = "", slug: str = ""):
        return await run(request, lambda uid, root: member_agents.detail(uid, root, slug, deps.language()), brain)

    @app.post("/me/agents/save")
    async def me_agents_save(request: Request):
        body = await body_of(request)
        if body is None:
            return _refusal(member_agents.Refused("bad_request"))
        form = {k: v for k, v in body.items() if k != "brain"}
        return await run(request, lambda uid, root: member_agents.save(uid, root, form, deps.slug_of), body.get("brain"))

    @app.post("/me/agents/pin")
    async def me_agents_pin(request: Request):
        body = await body_of(request)
        if body is None:
            return _refusal(member_agents.Refused("bad_request"))
        return await run(request, lambda uid, root: member_agents.pin(
            uid, root, body.get("what"), body.get("slug"), body.get("on") is True), body.get("brain"))

    @app.get("/me/agents/avatar/{name}")
    async def me_agents_avatar(request: Request, name: str):
        who, refusal = await asyncio.to_thread(deps.member_only, request)
        if refusal is not None:
            return refusal

        def find():
            path = avatar_upload.duong_dan(name)
            return path if path is not None and member_agents.image_open(who.user_id, deps.roots(who.user_id), name) else None

        path = await asyncio.to_thread(find)
        if path is None:
            return _refusal(member_agents.Refused("not_found", 404))
        return FileResponse(str(path), headers={"Cache-Control": "private, max-age=86400",
                                                "X-Content-Type-Options": "nosniff"})

    @app.get("/me/chat-search")
    async def me_chat_search(request: Request, q: str = "", brain: str = "", channel: str = "", limit: int = 40):
        def find(uid, root):
            deps.searched(request)
            hits = deps.store().search(q[:200], limit=max(1, min(int(limit or 40), 100)), brain=deps.brain_keys(root),
                                       channel=channel[:200] or None, user_id=uid)
            return {"results": [{k: h.get(k) for k in HIT_KEYS} for h in hits]}

        return await run(request, find, brain)

    @app.post("/me/sessions/{session_id}/read")
    async def me_session_read(request: Request, session_id: str):
        who, refusal = await asyncio.to_thread(deps.member_only, request)
        if refusal is not None:
            return refusal

        def mark():
            row = deps.chat_row(who.user_id, session_id)
            return (row["id"], deps.store().mark_user_read(row["id"])) if row else ("", False)

        sid, was = await asyncio.to_thread(mark)
        if not sid:
            return _refusal(member_agents.Refused("not_found", 404))
        if was:      # the dots and counts of its lists go out, in this tab and the others, as the owner's do
            await deps.announce(who.user_id, {"type": "session_read", "session_id": sid})
        return {"ok": True, "was_unread": was}
