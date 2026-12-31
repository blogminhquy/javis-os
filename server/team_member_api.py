"""The Team page for a signed-in person who is not the owner: the `/me/teams` routes (2026-12-31).

One page, one set of shapes. The owner's page calls `/teams...`; for anyone else the same page calls the same path under
`/me`, and the answers here have the same fields with everything taken out that is the owner's (settings, numbers,
engines, prompts, internal keys: a person knows an AI coworker by its slug, sent as `agent_key` too so the page needs
no second way to find it).

Every route below is registered through `twin`, which looks up what it needs in team_access.py: a route nobody decided
on cannot be registered. The need is checked against the person's rights in that very team on every call
(team_people.rights), and a team they may not see is answered exactly like one that does not exist.
"""
from __future__ import annotations

import asyncio
import math
import sys
import time
from pathlib import Path
from typing import Any, Optional

from fastapi import Request
from fastapi.responses import FileResponse, JSONResponse

import avatar_upload
import identity
import localefmt
import team_access
import team_files
import team_links
import team_people
from team_store import TeamError

FINISHED_SHOWN = 30          # finished jobs a person sees, title and time only
TITLE_MAX = 200


class Answer(Exception):
    """An answer that ends the handler early."""

    def __init__(self, status: int, vi: str, en: str, **extra):
        super().__init__(vi)
        self.response = JSONResponse({"ok": False, "error": localefmt.chu(vi, en), **extra}, status_code=status)


def _gone() -> Answer:
    return Answer(404, "Không có nhóm này", "Team not found")


class Call:
    """One call of a person: who, which team, what they may do in it."""
    __slots__ = ("uid", "team", "person", "may", "body", "query", "path")

    def __init__(self, uid: str, body: dict, query, path: dict):
        self.uid, self.body, self.query, self.path = uid, body, query, path
        self.team: Optional[dict] = None
        self.person: Optional[dict] = None
        self.may: dict = dict(team_people.NO_RIGHTS)

    @property
    def since(self) -> float:
        return float((self.person or {}).get("joined_at") or 0)

    def number(self, name: str, default: float = 0.0) -> float:
        try:
            got = float(self.query.get(name) if self.query.get(name) is not None else default)
        except (TypeError, ValueError):
            return default
        return got if math.isfinite(got) and abs(got) < 2 ** 53 else default


def register(app, api) -> None:
    import team_api
    deps, ops = api.deps, api.ops

    def caller(request: Request) -> str:
        who = identity.of(request)
        return who.user_id if who.known and not who.is_owner else ""

    def enter(call: Call, team_id: str, need: str) -> None:
        """Find the team and check what this person may do in it now; the same 404 for "no such team" and "not yours"."""
        team = api.teams().get(team_id) if api.exists() else None
        may = api.rights(call.uid, team) if team else dict(team_people.NO_RIGHTS)
        if not team or not team_access.holds(may, team_access.SEE):
            raise _gone()
        call.team, call.may = team, may
        call.person = team_people.person_seen(api.teams().person(team_id, call.uid), api.teams())
        if not team_access.holds(may, need):
            raise Answer(403, *DENIED.get(need, DENIED["enter"]))

    DENIED = {
        "enter": ("Bạn chưa ở trong team này", "You are not in this team"),
        "send": ("Bạn chưa được nhắn trong team này", "You may not write in this team"),
        "files": ("Bạn chưa được gửi tệp trong team này", "You may not send files in this team"),
        "agents": ("Bạn chưa được gọi cộng sự AI trong team này", "You may not call AI coworkers in this team"),
        "people": ("Bạn không thêm bớt người trong team này được", "You cannot add or remove people in this team"),
        "chat": ("Bạn không gỡ tin của người khác được", "You cannot take down other people's messages"),
        "manage": ("Phần này do người quản lý team đổi", "Only whoever runs this team changes this"),
    }

    def twin(key: str):
        """Register one `/me/teams` route. `fn(call)` runs in a worker thread and returns the answer."""
        need = team_access.need_for_person(key)
        if need == team_access.CLOSED:
            raise RuntimeError(f"{key} has no decision in team_access.py")
        method, path = key.split(" ", 1)

        def wrap(fn):
            async def handler(request: Request):
                uid = caller(request)
                if not uid:
                    return JSONResponse({"ok": False, "error": localefmt.chu("Chủ máy dùng trang Team.",
                                                                             "The owner uses the Teams page.")},
                                        status_code=400)
                body = await team_api._body(request) if method in ("POST", "PATCH", "PUT") else {}
                call = Call(uid, body, request.query_params, dict(request.path_params))

                def run():
                    if "team_id" in call.path:
                        enter(call, str(call.path["team_id"]), need)
                    return fn(call)
                try:
                    return await api.io(run)
                except Answer as ex:
                    return ex.response
                except team_api.OpError as ex:
                    return team_api._err(ex.code, ex.vi, ex.en, **ex.extra)
                except team_links.Refused as ex:
                    return team_api._err(ex.status, ex.text, ex.text)
                except TeamError as ex:
                    return team_api._team_err(ex)
                except (UnicodeError, OverflowError):      # text or a number no store can hold
                    return team_api._err(400, "Nội dung gửi lên có chỗ không đọc được", "Something sent could not be read")
            app.add_api_route(path, handler, methods=[method], name=f"me_{fn.__name__}", include_in_schema=False)
            return fn
        return wrap

    # ---- shapes ----

    def agents_of(team: dict) -> list:
        """The AI coworkers in a team as a person sees them: who they are, never how they run."""
        out = [{"agent_key": m["slug"], "slug": m["slug"], "name": m["name"], "avatar": m["avatar"],
                "title": m.get("title") or "", "role": m["role"], "status": "active"}
               for m in api.member_views(team) if m["status"] == "active" and m["slug"]]
        return sorted(out, key=lambda m: (m["role"] != "leader", str(m["name"]).casefold()))

    def row(call: Call, team: dict, may: dict, person: Optional[dict]) -> dict:
        """One team of the list: the fields the page draws a row from."""
        book = api.book(team)
        inside = bool(may["enter"] and person)
        last, unread = None, {"n": 0, "at": 0}
        if inside:
            page = deps.session_store().get_team_messages_page(team["session_id"], 1, since_ts=person["joined_at"])
            got = api.person_message(team, (page.get("messages") or [None])[-1], call.uid, book, may)
            last = api.preview(got, got.get("author_name") or "") if got else None
            unread = api.person_unread(team, person)
        ai = agents_of(team)
        lead = next((m["slug"] for m in ai if m["role"] == "leader"), "")
        return {"team_id": team["team_id"], "name": team["name"], "description": team["description"],
                "status": team["status"], "avatar_image": team.get("avatar_image") or "",
                "updated_at": team["updated_at"], "created_at": team["created_at"], "tags": [],
                "everywhere": team_api.company_team(team), "pinned_at": None, "owner_at": None,
                "joined_at": person["joined_at"] if inside else None, "muted": bool(inside and person["muted"]),
                "unread": unread, "last": last, "may": may, "inside": inside, "leader_key": lead,
                "counts": api.counts(team["team_id"]) if inside else {},
                **api.with_people(team, call.uid, [{"slug": m["slug"], "name": m["name"], "avatar": m["avatar"]}
                                                   for m in ai[:4]], len(ai), book)}

    def view(call: Call) -> dict:
        """One team: its row, who is in it, and the AI coworkers."""
        team = call.team
        out = row(call, team, call.may, call.person if call.may["enter"] else None)
        out.update(members=agents_of(team), authors={}, busy={}, running=[], people_on=True, session_id="",
                   people=api.people_view(team["team_id"], call.uid, call.may),
                   leave=bool(out["inside"] and not out["everywhere"]))
        return out

    def mine(call: Call) -> list:
        """The teams this person sees: theirs, and those they run or may add people to. The company's team first."""
        if not api.exists():
            return []
        rows, seen = [], set()
        for got in api.teams().teams_of_person(call.uid):
            team, person = got["team"], team_people.person_seen(got["person"], api.teams())
            may = api.rights(call.uid, team)
            seen.add(team["team_id"])
            if team_access.holds(may, team_access.SEE) and (team["status"] != "archived" or may["manage"]):
                rows.append(row(call, team, may, person))
        if not api.people_on():
            return rows
        for team in api.teams().all_teams():
            if team["team_id"] in seen:
                continue
            may = api.rights(call.uid, team)
            if team_access.holds(may, team_access.SEE):
                rows.append(row(call, team, may, None))
        rows.sort(key=lambda t: (not t["everywhere"], -float((t["last"] or {}).get("ts") or t["updated_at"] or 0)))
        return rows

    # ---- the list and the team ----

    @twin("GET /me/teams")
    def teams(call: Call):
        return {"ok": True, "teams": mine(call), "next": None, "create": bool(brains(call))}

    @twin("GET /me/teams/unread")
    def unread(call: Call):
        if not api.exists():
            return {"ok": True, "teams": 0}
        return {"ok": True, "teams": sum(
            1 for got in api.teams().teams_of_person(call.uid)
            if got["team"]["status"] != "archived" and api.rights(call.uid, got["team"])["enter"]
            and api.person_unread(got["team"], team_people.person_seen(got["person"], api.teams()))["n"])}

    def brains(call: Call) -> list:
        """[{"name", "label", "root"}] of the brains this account runs, where it may make a team of its own."""
        if deps.brains_run is None or not api.people_on():
            return []
        return [b for b in deps.brains_run(call.uid) if b["root"] and Path(b["root"]).is_dir()]

    def run_brain(call: Call, name: Any) -> dict:
        """The brain to make a team in: the one named, or the only one this account runs."""
        have = brains(call)
        for one in have:
            if one["name"] == str(name or ""):
                return one
        if not str(name or "") and len(have) == 1:
            return have[0]
        raise Answer(403, "Bạn chưa được giao quản trị bộ não này", "You do not run this brain")

    @twin("POST /me/teams")
    def create(call: Call):
        root = run_brain(call, call.body.get("brain_name"))["root"]
        got = ops.create(root, ops.root(root), call.body.get("name"), list(call.body.get("members") or []),
                         call.body.get("leader_slug") or "", call.body.get("description") or "",
                         f"{call.uid}:{call.body.get('client_req_id')}" if call.body.get("client_req_id") else "",
                         by=call.uid)
        enter(call, got["team"]["team_id"], team_access.SEE)
        return {"ok": True, "team": view(call), **({"duplicate": True} if got["duplicate"] else {})}

    @twin("GET /me/teams/agents")
    def agents(call: Call):
        """The AI coworkers of a brain this account runs, to put in a team, and the brains it may choose from."""
        have = brains(call)
        if not have:
            return {"ok": True, "agents": [], "brains": []}
        root = run_brain(call, call.query.get("brain_name") or have[0]["name"])["root"]
        return {"ok": True, "brains": [{"name": b["name"], "label": b["label"]} for b in have],
                "agents": [{k: m.get(k) for k in ("slug", "name", "avatar", "title") if m.get(k) is not None}
                           for m in deps.agents_meta(ops.root(root)) or []]}

    @twin("GET /me/teams/{team_id}")
    def team(call: Call):
        pinned = []
        if call.may["enter"]:
            book = api.book(call.team)
            for m in deps.session_store().team_decisions(call.team["session_id"], team_api.PINNED_SHOWN):
                if float(m.get("ts") or 0) < call.since:
                    continue
                seen = api.person_message(call.team, m, call.uid, book, call.may)
                pinned.append({"id": seen["id"], "ts": seen["ts"], "author_kind": seen["author_kind"],
                               "author_ref": seen.get("author_slug") or "", "author_name": seen["author_name"],
                               "content": str(seen["content"])[:400]})
        return {"ok": True, "team": view(call), "pinned": pinned,
                "typing": api.person_typing(call.team) if call.may["enter"] else []}

    @twin("PATCH /me/teams/{team_id}")
    def patch(call: Call):
        # The picture is the owner's: the store it is uploaded to holds the owner's pictures.
        fields = {k: call.body[k] for k in ("name", "description", "status") if k in call.body}
        ops.update(call.team["brain_id"], call.team["team_id"], by=call.uid, **fields)
        enter(call, call.team["team_id"], team_access.SEE)
        return {"ok": True, "team": view(call)}

    @twin("DELETE /me/teams/{team_id}")
    def delete(call: Call):
        return {"ok": True, "deleted": ops.delete(call.team["brain_id"], call.team["team_id"], by=call.uid)["team_id"]}

    def key_of(call: Call, slug: Any) -> str:
        """The agent_key of a coworker of this team, named by its slug."""
        for m in api.member_views(call.team):
            if m["slug"] == str(slug or "") and m["status"] == "active":
                return m["agent_key"]
        raise Answer(404, "Không phải thành viên đang hoạt động", "Not an active member")

    def own_brain(call: Call) -> None:
        """Changing the AI coworkers of a team: only of a brain this account runs itself."""
        if api.brain_name(call.team["brain_id"]) not in {b["name"] for b in brains(call)}:
            raise Answer(403, *DENIED["manage"])

    @twin("POST /me/teams/{team_id}/members")
    def member_add(call: Call):
        own_brain(call)
        ops.add_member(call.team["brain_id"], call.team["team_id"], call.body.get("slug"))
        return {"ok": True, "team": view(call)}

    @twin("DELETE /me/teams/{team_id}/members/{agent_key}")
    def member_remove(call: Call):
        own_brain(call)
        ops.remove_member(call.team["brain_id"], call.team["team_id"], key_of(call, call.path["agent_key"]))
        enter(call, call.team["team_id"], team_access.SEE)
        return {"ok": True, "team": view(call)}

    @twin("POST /me/teams/{team_id}/leader")
    def leader(call: Call):
        own_brain(call)
        slug = call.body.get("agent_key")
        ops.set_leader(call.team["brain_id"], call.team["team_id"], key_of(call, slug) if slug else None,
                       by=call.uid)
        enter(call, call.team["team_id"], team_access.SEE)
        return {"ok": True, "team": view(call)}

    # ---- the chat ----

    @twin("GET /me/teams/{team_id}/messages")
    def messages(call: Call):
        ts, mid = call.query.get("before_ts"), call.query.get("before_id")
        before = (call.number("before_ts"), int(call.number("before_id"))) if ts is not None and mid is not None else None
        page = deps.session_store().get_team_messages_page(call.team["session_id"], int(call.number("limit", 30)), before,
                                                           since_ts=call.since)
        book = api.book(call.team)
        out = [api.person_message(call.team, m, call.uid, book, call.may) for m in page["messages"]]
        return {"ok": True, "messages": [m for m in out if m], "has_more": page["has_more"],
                "read_msg_id": (call.person or {}).get("read_msg_id") or 0,
                "team": {"team_id": call.team["team_id"], "name": call.team["name"], "status": call.team["status"]}}

    @twin("POST /me/teams/{team_id}/messages")
    def send(call: Call):
        body, team = call.body, call.team
        cmid = str(body.get("client_msg_id") or "")
        stored = team_people.stored_client_id(call.uid, cmid)
        done = deps.session_store().message_by_client_id(team["session_id"], stored) if stored else None
        if done is not None:            # sent again after a lost answer: that message, its files already in it
            api.files().carry([f.get("id") for f in (done.get("meta") or {}).get("files") or []
                               if isinstance(f, dict) and f.get("id")], team["team_id"], int(done["id"]))
            return {"ok": True, "message_id": int(done["id"]), "created": False, "notes": []}
        people = body.get("people") if isinstance(body.get("people"), list) else []
        ids = [str(f) for f in body.get("files") or [] if isinstance(f, str)] if isinstance(body.get("files"), list) else []
        files = []
        if ids:
            if not call.may["files"]:
                raise Answer(403, *DENIED["files"])
            if len(ids) > team_files.PER_MESSAGE:
                raise Answer(400, f"Mỗi tin gửi tối đa {team_files.PER_MESSAGE} tệp",
                             f"At most {team_files.PER_MESSAGE} files in one message")
            files = api.files().waiting(ids, team["team_id"], call.uid)
        called = []
        if isinstance(body.get("mentions"), list) and body["mentions"] and deps.member_answer is not None:
            called = api.answers().called(team, body["mentions"])
            if called and not call.may["agents"]:
                raise Answer(403, *DENIED["agents"])
        text = str(body.get("text") or "")
        if len(files) != len(dict.fromkeys(ids)):
            raise Answer(409, "Có tệp không còn ở chỗ tải lên. Chọn lại tệp rồi gửi lại.",
                         "A file is no longer uploaded. Pick it again and resend.")
        _slow_down(call.uid)
        taken = [f["id"] for f in files]
        if not api.files().claim(taken, team["team_id"], call.uid):
            raise Answer(409, "Tệp này đang được gửi trong một tin khác.", "This file is being sent in another message.")
        sub = None
        try:
            sub = api.runner().post_member(team["team_id"], call.uid, text, client_msg_id=cmid,
                                           people=people, files=files, agents=[c[0] for c in called])
        finally:
            if sub is not None and sub["created"]:
                api.files().carry(taken, team["team_id"], sub["message_id"])
            else:
                api.files().release(taken, team["team_id"], call.uid)
        if sub["created"]:
            if sub["people"]:
                api.notify_people(team, call.uid, sub["message_id"], text, sub["people"])
            if called:
                api.answers().start(team, call.uid, sub["message_id"], called)
        return {"ok": True, "message_id": sub["message_id"], "created": sub["created"], "notes": []}

    @twin("POST /me/teams/{team_id}/messages/{message_id}/takedown")
    def takedown(call: Call):
        try:
            mid = int(call.path["message_id"])
        except (TypeError, ValueError):
            raise Answer(404, "Không tìm thấy tin này", "Message not found")
        msg = deps.session_store().team_message(call.team["session_id"], mid)
        if not msg or float(msg.get("ts") or 0) < call.since:
            raise Answer(404, "Không tìm thấy tin này", "Message not found")
        got = ops.take_down(call.team, mid, call.uid, call.may["chat"])
        return {"ok": True, "message": api.person_message(call.team, got, call.uid, may=call.may)}

    @twin("GET /me/teams/{team_id}/search")
    def search(call: Call):
        got = api.runner().search(call.team["team_id"], call.query.get("q") or "", int(call.number("limit", 50)))
        return {"ok": True, "results": api.found(call.team, got, call.uid, call.since)}

    @twin("GET /me/teams/{team_id}/queue")
    def queue(call: Call):
        """The jobs the AI coworkers have: title, who and where it stands. Never what was asked, found or answered."""
        q = deps.task_store().team_queue(call.team["team_id"])
        book = api.book(call.team)

        def title(t: dict) -> str:
            """The start of what the owner wrote, so only for a job given since this person joined."""
            return str(t.get("title") or "")[:TITLE_MAX] if float(t.get("created_at") or 0) >= call.since else localefmt.chu(
                "Việc có từ trước khi bạn vào team", "A job from before you joined")

        def light(t: dict, status: str) -> dict:
            who = []
            if status == "running":
                try:
                    who = [book.agent(x["agent_key"])["slug"] for x in api.teams().steps(t["id"])
                           if x["status"] == "running"]
                except Exception:  # noqa: BLE001 - who works on it is decoration
                    who = []
            return {"id": t["id"], "title": title(t), "status": status,
                    "created_at": t.get("created_at"), "agents": [s for s in dict.fromkeys(who) if s]}
        done = [{"id": t["id"], "title": title(t), "status": t.get("status") or "",
                 "cancelled": t.get("status") == "cancelled", "updated_at": t.get("updated_at")}
                for t in deps.task_store().team_history(call.team["team_id"], FINISHED_SHOWN)
                if float(t.get("updated_at") or 0) >= call.since]
        return {"ok": True, "running": [light(t, "running") for t in q["running"]],
                "waiting": [light(t, "waiting") for t in q["waiting"]],
                "blocked": [light(t, "paused") for t in q["blocked"]], "finished": done, "archived": [], "busy": {}}

    def read_to(call: Call, want: int) -> dict:
        last = deps.session_store().team_last_message_id(call.team["session_id"])
        cur = api.teams().set_person_read(call.team["team_id"], call.uid, min(max(0, want), last))
        api.send_to_person(call.uid, {"type": "team_read", "team_id": call.team["team_id"], "read_msg_id": cur})
        return {"ok": True, "read_msg_id": cur}

    @twin("POST /me/teams/{team_id}/read")
    def read(call: Call):
        try:
            return read_to(call, int(call.body.get("message_id") or 0))
        except (TypeError, ValueError):
            raise Answer(400, "message_id không hợp lệ", "Invalid message_id")

    @twin("POST /me/teams/{team_id}/opened")
    def opened(call: Call):
        """The team is open on screen: everything in it so far is read."""
        return read_to(call, 2 ** 62)

    @twin("POST /me/teams/{team_id}/mute")
    def mute(call: Call):
        on = bool(call.body.get("on"))
        api.teams().set_person_muted(call.team["team_id"], call.uid, on)
        return {"ok": True, "muted": on}

    # ---- files ----

    @twin("GET /me/teams/{team_id}/shared")
    def shared(call: Call):
        """What was shared in the chat since they joined: pictures and files, and the web addresses people wrote."""
        return {"ok": True, "files": api.shared(call.team, call.uid, call.since), "links": api.links(call.team, call.since)}

    @twin("GET /me/teams/{team_id}/shared/{file_id}")
    def shared_file(call: Call):
        f = api.files().file(call.team["team_id"], call.path["file_id"])
        if f and (f["author"] != call.uid or identity.held_viewer(call.uid)):
            # Only what is in a message this person may read: not one from before they joined, not one still unsent.
            msg = deps.session_store().team_message(call.team["session_id"], f["message"]) if f["message"] else None
            if not msg or float(msg.get("ts") or 0) < call.since or (msg.get("meta") or {}).get("gone"):
                f = None
        return team_api.file_answer(f, call.query.get("dl") == "1")

    @twin("GET /me/teams/{team_id}/picture/{name}")
    def picture(call: Call):
        """A picture the page draws in this team: the team's own, or one of its AI coworkers'. No other of the store."""
        name = str(call.path["name"])
        faces = [m.get("avatar") for m in api.member_views(call.team)]
        faces += [a.get("avatar") for a in api.authors(call.team).values()]
        used = {call.team.get("avatar_image")} | {f.get("image") for f in faces if isinstance(f, dict)}
        path = avatar_upload.duong_dan(name) if name in used and avatar_upload.hop_le(name) else None
        if path is None or not Path(path).is_file():
            raise Answer(404, "Không có ảnh này", "Picture not found")
        return FileResponse(str(path), headers={"X-Content-Type-Options": "nosniff",
                                                "Cache-Control": "private, max-age=86400"})

    async def upload(request: Request):
        """One picture or file for a message of this person: the bytes are the body, the name is in the query. Written
        to disk as it arrives (never held in memory) and stopped at the limit, whatever Content-Length said."""
        uid = caller(request)
        if not uid:
            return JSONResponse({"ok": False, "error": "owner"}, status_code=400)
        call = Call(uid, {}, request.query_params, dict(request.path_params))
        files, part = await asyncio.to_thread(api.files), None
        if not files.start(uid):
            return team_api._err(429, "Đang tải nhiều tệp cùng lúc. Đợi xong rồi gửi tiếp nhé.",
                                 "Several files are still going up. Wait for them, then send more.")
        try:
            size = int(request.headers.get("content-length") or 0)
        except ValueError:
            size = 0
        try:
            await api.io(enter, call, str(call.path.get("team_id") or ""),
                         team_access.need_for_person("POST /me/teams/{team_id}/uploads"))
            await asyncio.to_thread(files.sweep, uid)
            fid, part = await asyncio.to_thread(files.part, size, uid)
            got, held = 0, bytearray()
            with await asyncio.to_thread(open, part, "wb") as fh:
                async for chunk in request.stream():
                    got += len(chunk)
                    if got > team_files.FILE_MAX:
                        raise team_files.too_big()
                    held += chunk
                    if len(held) >= 1 << 20:
                        await asyncio.to_thread(fh.write, bytes(held))
                        held.clear()
                await asyncio.to_thread(fh.write, bytes(held))
            if size and got != size:
                raise TeamError(localefmt.chu("Tệp chưa tải lên hết. Gửi lại nhé.",
                                              "The file did not arrive whole. Send it again."))
            out = await asyncio.to_thread(files.keep, fid, call.team["team_id"], uid, request.query_params.get("name"))
            part = None
            return {"ok": True, "file": out}
        except Answer as ex:
            return ex.response
        except TeamError as ex:
            return team_api._team_err(ex)
        except OSError as ex:
            print(f"[team files] {type(ex).__name__}: {ex}", file=sys.stderr)
            return team_api._team_err(team_files.no_room(), 507)
        finally:
            files.end(uid)
            if part is not None:
                await asyncio.to_thread(files.drop, part)
    app.add_api_route("/me/teams/{team_id}/uploads", upload, methods=["POST"], name="me_team_upload",
                      include_in_schema=False)

    # ---- the people ----

    def people_answer(call: Call) -> dict:
        enter(call, call.team["team_id"], team_access.SEE)
        add = team_links.addable(call.uid, call.team["team_id"]) \
            if call.may["people"] and not team_api.company_team(call.team) else []
        by = identity.held_viewer(call.uid) if add else ""
        if by:                  # an administrator looks at this person's screen: only people both may add
            known = {p.get("user_id") for p in team_links.addable(by, call.team["team_id"])}
            add = [p for p in add if p.get("user_id") in known]
        return {"ok": True, "people": api.people_view(call.team["team_id"], call.uid, call.may), "add": add}

    @twin("GET /me/teams/{team_id}/people")
    def people(call: Call):
        return people_answer(call)

    def still_open(call: Call) -> None:
        """An archived team gives nothing, so nobody new comes in and nobody rises in it: what it would give on the day it
        opens again was never checked. People can still be taken out, and leave."""
        if call.team["status"] == "archived":
            raise Answer(409, "Team này đã lưu trữ. Mở lại team rồi thêm người.",
                         "This team is archived. Open it again, then add people.")

    @twin("POST /me/teams/{team_id}/people")
    def people_add(call: Call):
        still_open(call)
        team_links.change(call.uid, call.team["team_id"], str(call.body.get("user_id") or ""), "add")
        return people_answer(call)

    @twin("DELETE /me/teams/{team_id}/people/{user_id}")
    def people_remove(call: Call):
        team_links.change(call.uid, call.team["team_id"], str(call.path["user_id"]), "remove")
        return people_answer(call)

    @twin("POST /me/teams/{team_id}/people/{user_id}/role")
    def people_role(call: Call):
        role = str(call.body.get("role") or "")
        if role not in ("lead", "member"):
            raise Answer(400, "Vai trong team không hợp lệ", "Invalid role")
        if role == "lead":
            still_open(call)
        team_links.change(call.uid, call.team["team_id"], str(call.path["user_id"]), role)
        return people_answer(call)

    @twin("POST /me/teams/{team_id}/join")
    def join(call: Call):
        still_open(call)
        team_links.change(call.uid, call.team["team_id"], call.uid, "add")
        enter(call, call.team["team_id"], team_access.SEE)
        return {"ok": True, "team": view(call)}

    @twin("POST /me/teams/{team_id}/leave")
    def leave(call: Call):
        team_links.change(call.uid, call.team["team_id"], call.uid, "leave")
        return {"ok": True}


# Messages one person may send in a minute, in all teams together: a page left in a loop fills nobody's chat.
PER_MINUTE = 40
_sent: dict = {}


def _slow_down(uid: str) -> None:
    now = time.monotonic()
    times = [t for t in _sent.get(uid, []) if t > now - 60]
    if len(times) >= PER_MINUTE:
        raise Answer(429, "Bạn gửi hơi nhanh. Đợi một chút rồi gửi tiếp nhé.",
                     "You are sending very fast. Wait a moment, then go on.")
    _sent[uid] = times + [now]
    if len(_sent) > 5000:
        _sent.clear()

