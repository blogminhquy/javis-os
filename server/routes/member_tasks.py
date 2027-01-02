"""Tasks of the people on this Javis, on the Tasks page and in the team chat (2026-12-31). Rules in member_tasks.py.

- `GET /me/tasks`: an account's own list, as `GET /my-tasks` gives the owner's, with `state`, `given` and who is who.
- `POST /me/tasks/{op}`: one change to its own list (OWN_OPS).
- `GET /team-tasks`: the tab "Of the team": the people the caller sees and their tasks it may see; {"on": false} on a Javis
  without a permission provider that knows people's tasks.
- `POST /team-tasks/{op}`: give a task to one person or several, and what a giver does with it after (TEAM_OPS).
- `GET /team-tasks/cards?team=&refs=<account>:<task>,...`: the state of the tasks given in one team chat, for its cards,
  and whom of that team the caller may give one.

All are class "member" (route_access.json): the owner and accounts may call them, and every answer is worked out for the
caller again here. `/me/*` answers the owner 400, like the other `/me/*` routes.
"""
from __future__ import annotations

import asyncio
from typing import Callable

from fastapi import Request
from fastapi.responses import JSONResponse

import access
import account_view
import identity
import localefmt
import member_chat
import member_tasks

MAX_BODY = 32 * 1024
OWN_OPS = ("new", "update", "check", "uncheck", "delete", "restore", "tag", "tag_delete", "over_clear", "state", "reply",
           "back")
TEAM_OPS = ("give", "update", "reply", "check", "uncheck", "again", "move", "delete")


def _answer(res: dict):
    status = res.pop("status", 200 if res.get("ok") else 400)
    return JSONResponse(res, status_code=status)


def _bad():
    return JSONResponse({"ok": False, "error": localefmt.chu("Yêu cầu không đọc được.", "The request could not be read.")},
                        status_code=400)


def register(app, feature: "member_tasks.MemberTasks", member_only: Callable, read_body: Callable) -> None:
    def closed():
        return JSONResponse({"ok": False, "error": member_chat.closed()}, status_code=403)

    async def own(request: Request):
        """(account id, None) for an account that keeps tasks of its own, else (None, the refusal)."""
        who, refusal = await asyncio.to_thread(member_only, request)
        if refusal is not None:
            return None, refusal
        if not await asyncio.to_thread(member_tasks.has_own, who.user_id):
            return None, JSONResponse({"ok": False, "code": "off", "error": localefmt.chu(
                "Tài khoản này chưa có danh sách việc.", "This account has no task list.")}, status_code=404)
        return who.user_id, None

    def caller(request: Request):
        who = identity.of(request)
        return who.user_id if who.known and (who.is_owner or access.account_open(who.user_id)) else None

    @app.get("/me/tasks")
    async def me_tasks(request: Request):
        uid, refusal = await own(request)
        if refusal is not None:
            return refusal
        return _answer(await feature.own_list(uid, account_view.of_person(identity.of(request))))

    @app.post("/me/tasks/{op}")
    async def me_tasks_change(request: Request, op: str):
        uid, refusal = await own(request)
        if refusal is not None:
            return refusal
        body = await read_body(request, MAX_BODY)
        if body is None or op not in OWN_OPS:
            return _bad()
        return _answer(await feature.own_op(op, uid, body))

    @app.get("/team-tasks")
    async def team_tasks(request: Request):
        uid = await asyncio.to_thread(caller, request)
        return _answer(await feature.board_for(uid)) if uid else closed()

    @app.get("/team-tasks/cards")
    async def team_task_cards(request: Request, team: str = "", refs: str = ""):
        uid = await asyncio.to_thread(caller, request)
        if not uid:
            return closed()
        pairs = [x.split(":", 1) for x in refs[:8000].split(",") if ":" in x]
        return _answer(await feature.cards_for(uid, team, pairs))

    @app.post("/team-tasks/{op}")
    async def team_tasks_change(request: Request, op: str):
        uid = await asyncio.to_thread(caller, request)
        if not uid:
            return closed()
        body = await read_body(request, MAX_BODY)
        if body is None or op not in TEAM_OPS:
            return _bad()
        return _answer(await feature.board_op(op, uid, body))
