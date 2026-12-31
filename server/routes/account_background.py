"""Background work of an account that is not the owner, on its own page (C7, Javis Business v4, 2026-12-20).

Three narrow member routes for the member's own Tasks page (member-background.js; a card on its Account page until
2026-12-27), instead of opening the owner's Tasks page routes (`/reminders`, `/loops`, `/kanban/*`) to accounts:

- `GET /me/background`: the account's level ("", "reminder" or "loop") and its own reminders, loops and Kanban jobs,
  every brain (account_background.own_items), each brain named as in the brain list (no folder path). `?menu=1`:
  only {level, shown}, whether the menu shows the page (it holds a level, or still has items to pause or cancel, or
  keeps tasks of its own, member_tasks.py: then `tasks` is true too).
- `POST /me/background/cancel` {kind, brain, id}: cancel one of its own items ("reminder", "loop", "task").
- `POST /me/background/switch` {kind, brain, id, on}: switch one of its own loops on or off, pause or resume one of
  its own reminders, or (kind "task", on true, 2026-12-22) let a job handed over to it run once it read it. Switching
  on asks the hold check first.

Anything that is not its own answers 404, as if it did not exist. The owner answers 400, like the other `/me/*`
routes: the owner keeps the Tasks page.
"""
from __future__ import annotations

import asyncio
import json

from fastapi import Request
from fastapi.responses import JSONResponse

import access
import account_background
import identity
import localefmt
import member_chat
import member_tasks
import task_store

MAX_BODY = 8 * 1024
KINDS = ("reminder", "loop", "task")


def _member(request: Request):
    """(principal, None) for an open account that is not the owner, else (None, the refusal to return)."""
    who = identity.of(request)
    if who.known and not who.is_owner and access.account_open(who.user_id):
        return who, None
    if who.is_owner:
        return None, JSONResponse({"ok": False, "error": localefmt.chu(
            "Việc nền của chủ máy nằm ở trang Nhiệm vụ.", "The owner's background work lives on the Tasks page.")},
            status_code=400)
    return None, JSONResponse({"ok": False, "error": member_chat.closed()}, status_code=403)


async def _body(request: Request):
    raw = await request.body()
    if len(raw) > MAX_BODY:
        return None
    try:
        body = json.loads(raw or b"{}")
    except (ValueError, UnicodeDecodeError):
        return None
    return body if isinstance(body, dict) else None


def _status(res: dict) -> int:
    if res.get("ok"):
        return 200
    return {"not_found": 404, "held": 409}.get(str(res.get("code") or ""), 400)


def register(app) -> None:
    @app.get("/me/background")
    async def me_background(request: Request):
        who, refusal = _member(request)
        if refusal is not None:
            return refusal
        level = await asyncio.to_thread(account_background.level, who.user_id)
        if request.query_params.get("menu") == "1":
            tasks = await asyncio.to_thread(member_tasks.has_own, who.user_id)
            if level or tasks:                                      # asked often: no need to read every brain
                return {"ok": True, "level": level, "shown": True, **({"tasks": True} if tasks else {})}
        items = await asyncio.to_thread(account_background.own_items, who.user_id)
        if request.query_params.get("menu") == "1":
            # A finished job is no reason to keep the page: there is nothing left to pause or cancel on it.
            return {"ok": True, "level": level, "shown": bool(items["loops"] or items["reminders"] or any(
                t["status"] not in task_store.TERMINAL_STATUS for t in items["tasks"]))}
        # The page gets each brain by its name in the brain list, never a folder path of the server.
        for rows in items.values():
            for row in rows:
                row["brain"] = row.pop("brain_name", "") or ""
        return {"ok": True, "level": level, **items}

    @app.post("/me/background/cancel")
    async def me_background_cancel(request: Request):
        who, refusal = _member(request)
        if refusal is not None:
            return refusal
        body = await _body(request)
        if body is None or body.get("kind") not in KINDS:
            return JSONResponse({"ok": False, "error": "bad request"}, status_code=400)
        res = await account_background.cancel(who.user_id, body["kind"], str(body.get("brain") or ""),
                                              str(body.get("id") or ""))
        return JSONResponse(res, status_code=_status(res))

    @app.post("/me/background/switch")
    async def me_background_switch(request: Request):
        who, refusal = _member(request)
        if refusal is not None:
            return refusal
        body = await _body(request)
        if body is None or body.get("kind") not in ("reminder", "loop", "task") or not isinstance(body.get("on"), bool):
            return JSONResponse({"ok": False, "error": "bad request"}, status_code=400)
        brain, item = str(body.get("brain") or ""), str(body.get("id") or "")
        if body["kind"] == "task":
            # Only a job handed over to it (handover.py), switched on once read; nothing else is a switch.
            if not body["on"]:
                return JSONResponse({"ok": False, "error": "bad request"}, status_code=400)
            res = await account_background.release_task(who.user_id, brain, item)
        elif body["kind"] == "loop":
            res = await account_background.switch_loop(who.user_id, brain, item, body["on"])
        else:
            res = await account_background.switch_reminder(who.user_id, brain, item, body["on"])
        return JSONResponse(res, status_code=_status(res))
