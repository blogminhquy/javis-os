"""The routes of an account that runs a brain (2026-12-30): its chatbots, bot accounts, connections and settings.

What opens is the one list `brain_admin.ROUTES`: a route not named there cannot be registered here. Every handler asks
which brain the thing it touches belongs to and whether the account runs it (`brain_admin.Places`), on every request.
The owner keeps its own pages and routes: these answer 400 for the owner, like the other `/me/*` routes, and nothing of
the owner's routes changed. With no permission provider, or one that did not declare "brain_admin", they refuse every
account.

A key pasted here (a bot token, a connection's key) is checked, saved encrypted and never read back.
"""
from __future__ import annotations

import asyncio
import functools
import sys
import time
from dataclasses import dataclass
from typing import Callable

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse

import account_agents
import brain_admin
import brain_label
import channel_accounts
import channels
import chatbot_cuoc_chat
import chatbot_log
import chatbot_runtime
import chatbot_store
import localefmt
import made_by
import mcp_catalog
import mcp_store
import memory_control
from brain_admin import Refused

MAX_BODY = 64 * 1024
_TRYING: set = set()         # accounts with a trial message running: one at a time each
# Lines one account may add to the owner's security log in an hour. The log turns over by size, so a page left in a loop
# would push the owner's own sign-ins out of it.
MAX_NOTES = 40
_NOTES: dict = {}            # account id -> (hour, lines written in it)


@dataclass
class BrainAdminDeps:
    member_only: Callable        # main._member_only: (principal, None) or (None, the refusal)
    read_body: Callable          # main._small_json
    find_brain: Callable         # main._member_brain: (user id, brain) -> (folder, refusal)
    name_of: Callable            # main._member_brain_name: folder -> its entry in the brain list
    brains: Callable             # main._member_brains_sync: the brains an account may open
    brains_dir: Callable         # the folder the brains are in
    memory_dir: Callable         # main._brain_memory_dir
    refresh_connections: Callable    # after a connection was added, changed or removed
    bot_saved: Callable          # main._rp_sau_khi_luu: a bot that judges for itself gets its role written


def register(app, deps: BrainAdminDeps) -> None:
    router = APIRouter()

    def opens(key: str):
        """The decorator of one route of the list. A key outside brain_admin.ROUTES stops the start of the server."""
        if key not in brain_admin.ROUTES:
            raise RuntimeError(f"{key} is not in brain_admin.ROUTES")
        method, path = key.split(" ", 1)
        add = router.get if method == "GET" else router.post

        def wrap(fn):
            @add(path)
            @functools.wraps(fn)
            async def answer(*a, **k):
                try:
                    return await fn(*a, **k)
                except _Answer as e:
                    return e.response
                except Refused as e:
                    return JSONResponse({"ok": False, "error": e.text, **({"code": e.code} if e.code else {}),
                                         **e.extra}, status_code=e.status)
            return answer
        return wrap

    async def places(request: Request) -> brain_admin.Places:
        who, refusal = await asyncio.to_thread(deps.member_only, request)
        if refusal is not None:
            raise _Answer(refusal)
        return brain_admin.Places(who.user_id, deps.find_brain, deps.name_of, deps.brains_dir)

    async def body_of(request: Request) -> dict:
        body = await deps.read_body(request, MAX_BODY)
        if body is None:
            raise Refused(400, localefmt.chu("Yêu cầu không đọc được.", "The request could not be read."), "bad_request")
        return body

    def note(uid, event_detail):
        """A line in the owner's security log. Only for a change that was made, never for a save of what was there."""
        hour, n = _NOTES.get(uid, (0, 0))
        now = int(time.time() // 3600)
        n = n + 1 if hour == now else 1
        _NOTES[uid] = (now, n)
        if n > MAX_NOTES:
            return
        if n == MAX_NOTES:
            event_detail = f"{event_detail} (more changes this hour are not listed)"
        try:
            import security_log
            security_log.record("brain_changed_by_account", user=uid, detail=str(event_detail)[:300],
                                source="me/brain")
        except Exception as e:  # noqa: BLE001 - the change is made either way
            print(f"[me/brain] log: {type(e).__name__}: {e}", file=sys.stderr)

    # ---- which brains ----

    @opens("GET /me/brain/managed")
    async def managed(request: Request):
        """The brains the account runs, as its brain picker names them ([] for none): what the menu and the pages of
        this file start from."""
        at = await places(request)

        def read():
            out = []
            for b in (deps.brains(at.uid) or {}).get("brains") or []:
                p = at.brain("brain" if b.get("is_default") else b.get("path"))
                if p is not None:
                    out.append({"path": p.root, "name": brain_label.display(p.root) or p.name,
                                "default": bool(b.get("is_default")), "sub": bool(b.get("parent"))})
            return out
        return {"ok": True, "brains": await asyncio.to_thread(read)}

    # ---- chatbots ----

    def partner_of(bot, place) -> dict:
        slug = str((bot.get("agent") or {}).get("slug") or "")
        path = account_agents.agent_file(place.root, slug) if slug else None
        return {"missing": path is None,
                "name": account_agents.display_name(place.root, slug) if path is not None else ""}

    def view(bot, place, inboxes) -> dict:
        waiting = []
        if not brain_admin.bot_kept(bot, place):
            for w in inboxes.waiting(chatbot_runtime.nhom_cho(bot["id"])[:50]):
                waiting.append({"id": str(w.get("chat_id") or w.get("id") or ""),
                                "name": str(w.get("ten") or w.get("title") or "")[:120],
                                "group": w.get("loai") != "private"})
            bot = brain_admin.without(bot, inboxes.hidden(bot))
        out = brain_admin.bot_view(bot, place, chatbot_runtime.status(bot["id"]), partner_of(bot, place), waiting)
        if not out["kept"]:
            # Whether the last turn failed, never the engine's text: it can name the owner's keys and plans.
            out["last_failed"] = bool(chatbot_log.loi_gan_nhat(bot["id"]))
            return out
        # The owner's to keep: enough to recognise it, none of its settings.
        return {k: out[k] for k in ("id", "name", "icon", "enabled", "channel", "agent_name", "agent_missing", "state",
                                    "failed", "kept")}

    @opens("GET /me/brain/bots")
    async def bots(request: Request, brain: str = Query("")):
        """The chatbots of one brain the account runs, and what the bot form offers: the partners it may give a bot
        (approved ones of this brain, never a draft), the bot accounts of the brain, the levels, the channels."""
        at = await places(request)

        def read():
            place = at.need(brain)
            partners = account_agents.items(at.uid, place.root, drafts=False)["agents"]
            inboxes = brain_admin.Inboxes(at.uid)
            return {"ok": True, "brain": place.root,
                    "bots": [view(b, place, inboxes) for b in brain_admin.bots_of(place)],
                    "partners": [{"slug": a["slug"], "name": a["name"]} for a in partners],
                    "accounts": [brain_admin.account_view(a, place) for a in brain_admin.accounts_of(place)],
                    "levels": [{"id": m, "label": chatbot_store.nhan_muc(m)} for m in brain_admin.LEVELS],
                    "system_tz": localefmt.ten_tz()}
        return await asyncio.to_thread(read)

    def check_partner(uid, place, slug) -> None:
        ok = isinstance(slug, str) and account_agents.slug_ok(slug) \
            and account_agents.agent_file(place.root, slug, uid, drafts=False) is not None \
            and account_agents.allowed_in(uid, account_agents.AGENT, account_agents.USE, place.root, slug)
        if not ok:
            raise Refused(403, localefmt.chu("Bạn chưa dùng được cộng sự này.", "You cannot use this partner."),
                          "partner")

    def reload_bot(bot_id) -> None:
        """A running bot takes its new settings by starting again, as after the owner's own save."""
        if bot_id in chatbot_runtime._RUNNING:
            chatbot_runtime.start_bot(bot_id)
        elif bot_id in chatbot_runtime._FILING:
            chatbot_runtime.start_filing(bot_id)
        else:
            chatbot_runtime.check_makers(bot_id)      # one that slept starts now

    @opens("POST /me/brain/bots/new")
    async def bot_new(request: Request):
        """Make a chatbot in one brain (JSON {"brain", ...brain_admin.BOT_FIELDS}). It starts switched off."""
        at, body = await places(request), await body_of(request)

        def make():
            place = at.need(body.pop("brain", ""))
            data = brain_admin.clean_bot(body, place)
            check_partner(at.uid, place, data.get("agent_slug"))
            with chatbot_store._lock:
                if len(brain_admin.bots_of(place)) >= brain_admin.MAX_BOTS:
                    raise Refused(409, localefmt.chu("Bộ não này đã đủ số chatbot.", "This brain has all the chatbots "
                                                     "it may hold."), "full")
                bid, err = chatbot_store.create_bot({**data, "brain": place.root, "agent_brain": place.root,
                                                     "agent_slug": data["agent_slug"],
                                                     made_by.KEY: made_by.stamp(at.uid)})
            if err:
                raise Refused(400, err, "not_saved")
            note(at.uid, f"bot {bid} made in {place.name}")
            return bid
        bid = await asyncio.to_thread(make)
        deps.bot_saved(bid)
        return {"ok": True, "id": bid}

    @opens("POST /me/brain/bots/{bot_id}/update")
    async def bot_update(bot_id: str, request: Request):
        """Change a chatbot of a brain the account runs: only brain_admin.BOT_FIELDS, or the whole request is refused."""
        at, body = await places(request), await body_of(request)

        def change():
            if "agent_slug" in body:
                bot = chatbot_store.get_bot(bot_id)
                place = at.of_bot(bot)
                if place is None:
                    raise brain_admin.not_here()
                if body["agent_slug"] != (bot.get("agent") or {}).get("slug"):    # keeping the one it has asks nothing
                    check_partner(at.uid, place, body["agent_slug"])

            def save(bot, place):
                data = brain_admin.clean_bot(body, place, bot)
                if any(k in data for k in brain_admin.CHAT_LISTS):
                    data = brain_admin.with_hidden(data, bot, brain_admin.Inboxes(at.uid).hidden(bot))
                ok, err = chatbot_store.update_bot(bot["id"], data)
                if not ok:
                    raise Refused(400, err, "not_saved")
                now = chatbot_store.get_bot(bot["id"]) or {}
                made_by.wake("bot", now, at.uid)
                return place, any(now.get(k) != v for k, v in bot.items() if k != "updated_at")
            place, changed = brain_admin.change_bot(bot_id, at, save)
            for cid in set(map(str, (body.get("groups") or []) if isinstance(body.get("groups"), list) else [])) | \
                    set(map(str, (body.get("people") or []) if isinstance(body.get("people"), list) else [])) | \
                    set(map(str, (body.get("blocked") or []) if isinstance(body.get("blocked"), list) else [])):
                chatbot_runtime.bo_nhom_cho(bot_id, cid)      # decided: no longer waiting
            if changed:
                note(at.uid, f"bot {bot_id} of {place.name}: {', '.join(sorted(body))}")
        await asyncio.to_thread(change)
        reload_bot(bot_id)
        if "reply_when" in body or "agent_slug" in body:
            deps.bot_saved(bot_id)
        return {"ok": True}

    @opens("POST /me/brain/bots/{bot_id}/enable")
    async def bot_enable(bot_id: str, request: Request):
        """Switch a chatbot on or off (JSON {"on"})."""
        at, body = await places(request), await body_of(request)
        on = brain_admin._flag(body.get("on"))

        def switch():
            def save(bot, place):
                ok, err = chatbot_store.set_enabled(bot["id"], on)
                if not ok:
                    raise Refused(400, err, "not_saved")
                if on:
                    made_by.wake("bot", bot, at.uid)
                return place, bool(bot.get("enabled")) != on
            place, changed = brain_admin.change_bot(bot_id, at, save)
            if changed:
                note(at.uid, f"bot {bot_id} of {place.name}: {'on' if on else 'off'}")
        await asyncio.to_thread(switch)
        if on:
            started, why = chatbot_runtime.start_bot(bot_id)
            if not started:
                await asyncio.to_thread(chatbot_store.set_enabled, bot_id, False)
                raise Refused(400, why, "not_started")
        else:
            chatbot_runtime.stop_bot(bot_id)
            chatbot_runtime.start_filing(bot_id)
        return {"ok": True, "state": chatbot_runtime.status(bot_id).get("state") or "off"}

    @opens("POST /me/brain/bots/{bot_id}/delete")
    async def bot_delete(bot_id: str, request: Request):
        """Delete a chatbot. Its brain, its partner and its bot accounts stay."""
        at = await places(request)

        def drop():
            def save(bot, place):
                ok, err = chatbot_store.delete_bot(bot["id"])
                if not ok:
                    raise Refused(400, err, "not_saved")
                return place
            place = brain_admin.change_bot(bot_id, at, save)
            chatbot_log.xoa(bot_id)
            note(at.uid, f"bot {bot_id} of {place.name}: deleted")
        await asyncio.to_thread(drop)
        chatbot_runtime.quen_bot(bot_id)
        return {"ok": True}

    def readable(at, bot_id):
        """(bot, the inboxes the account may see) for reading what customers wrote to a bot of its brain that is not the
        owner's to keep. What is read is then filtered by the channel account of each row (`brain_admin.Inboxes`): the
        bot's accounts of today say nothing about the rows of yesterday."""
        bot = chatbot_store.get_bot(bot_id)
        place = at.of_bot(bot)
        if place is None:
            raise brain_admin.not_here()
        if brain_admin.bot_kept(bot, place):
            raise brain_admin.kept()
        inboxes, keys = brain_admin.Inboxes(at.uid), {key_of(a) for a in bot.get("accounts") or []}
        if keys and not inboxes.may(keys):
            raise Refused(403, localefmt.chu("Bạn chưa được xem hội thoại của tài khoản bot này.",
                                             "You may not see the chats of this bot account."), "inbox")
        return bot, inboxes

    def key_of(acc) -> str:
        return f"{acc.get('channel')}:{acc.get('id')}"

    @opens("POST /me/brain/bots/{bot_id}/try")
    async def bot_try(bot_id: str, request: Request):
        """Send a made-up message through the bot (JSON {"text", "group", "mentioned"}): what it would answer. Nothing
        is sent to a channel. One at a time per account: each runs a turn on the model the owner pays for."""
        at, body = await places(request), await body_of(request)

        def look():
            bot = chatbot_store.get_bot(bot_id)
            place = at.of_bot(bot)
            if place is None:
                raise brain_admin.not_here()
            if brain_admin.bot_kept(bot, place):
                raise brain_admin.kept()
        await asyncio.to_thread(look)
        if at.uid in _TRYING:
            raise Refused(409, localefmt.chu("Đang thử một tin khác, chờ chút.", "Another try is running, wait a "
                                             "moment."), "busy")
        _TRYING.add(at.uid)
        try:
            res = await chatbot_runtime.try_message(bot_id, str(body.get("text") or ""),
                                                    chat_type="group" if brain_admin._flag(body.get("group"))
                                                    else "private", mentioned=brain_admin._flag(body.get("mentioned")))
        finally:
            _TRYING.discard(at.uid)
        if not res.get("ok"):
            own = res.get("code") in ("no_message", "busy", "asleep")
            raise Refused(400, str(res.get("error") or "") if own else localefmt.chu(
                "Bot chưa trả lời được lúc này. Nhờ chủ máy xem trang Models.",
                "The bot cannot answer right now. Ask the owner to check the Models page."), res.get("code") or "failed")
        return {k: res.get(k) for k in ("ok", "would_reply", "stage", "code", "reason", "score", "threshold", "text",
                                        "notes")}

    @opens("GET /me/brain/bots/{bot_id}/log")
    async def bot_log(bot_id: str, request: Request, limit: int = Query(50)):
        """What customers asked a chatbot and what it answered, newest first, and the questions it could not answer."""
        at = await places(request)

        def read():
            _bot, inboxes = readable(at, bot_id)
            only = inboxes.may(chatbot_log.accounts_in(bot_id))
            keep = ("ts", "chat_type", "user_name", "hoi", "dap", "co_tai_lieu", "nguon", "chuyen_nguoi", "bi", "bo_qua")
            rows = chatbot_log.doc(bot_id, max(1, min(int(limit or 50), 200)), only)
            return {"ok": True, "turns": [{**{k: r.get(k) for k in keep}, "failed": bool(r.get("loi"))} for r in rows],
                    "gaps": [{"q": g.get("hoi") or "", "times": g.get("lan") or 0}
                             for g in chatbot_log.lo_hong(bot_id, only=only)],
                    "sums": chatbot_log.tom_tat(bot_id, only)}
        return await asyncio.to_thread(read)

    @opens("GET /me/brain/bots/{bot_id}/chats")
    async def bot_chats(bot_id: str, request: Request, q: str = Query(""), kind: str = Query("")):
        """The people and groups that wrote to a chatbot's accounts, by name, for "who the bot answers"."""
        at = await places(request)

        def read():
            bot, inboxes = readable(at, bot_id)
            accs = [a for a in bot.get("accounts") or [] if inboxes.may([key_of(a)])]
            bot = brain_admin.without(bot, inboxes.hidden(bot))
            rows = chatbot_cuoc_chat.danh_sach(accs, str(q or "")[:80], 60,
                                               inboxes.waiting(chatbot_runtime.nhom_cho(bot_id)), bot, chat_type=kind)
            chosen = [str(x) for x in list(bot.get("groups") or []) + list(bot.get("people") or [])]
            return {"ok": True, "names": chatbot_cuoc_chat.ten_da_chon(accs, chosen),
                    "chats": [{"id": r["id"], "group": r["loai"] == "group", "name": r.get("ten") or "",
                               "channel": r.get("kenh") or "", "waiting": bool(r.get("cho"))} for r in rows]}
        return await asyncio.to_thread(read)

    # ---- bot accounts ----

    @opens("GET /me/brain/channels")
    async def channel_list(request: Request, brain: str = Query("")):
        """The bot accounts made for one brain (never their key), and the channels the account may add one of."""
        at = await places(request)

        def read():
            place = at.need(brain)
            return {"ok": True, "brain": place.root, "channels": brain_admin.channel_choices(),
                    "accounts": [brain_admin.account_view(a, place) for a in brain_admin.accounts_of(place)]}
        return await asyncio.to_thread(read)

    def redact(text, fields) -> str:
        """A service's own words about a key, short and without the key."""
        out = str(text or "")
        for v in (fields or {}).values():
            if len(str(v)) >= 6:
                out = out.replace(str(v), "***")
        return out[:300]

    async def ask_platform(channel: str, token: str, keep_id: str = "") -> dict:
        """Which bot a pasted token is, asked of the platform: {"external_id", "name", "meta"}. Refused when it is the
        owner's own admin bot or is already in Javis: said without naming where."""
        import routes.channels as channel_routes
        token = str(token or "").strip()
        if not token or len(token) > 4000 or any(ch.isspace() and ch != " " for ch in token):
            raise Refused(400, localefmt.chu("Dán token của bot vào.", "Paste the bot's token."), "missing")
        used = Refused(409, localefmt.chu("Bot này đã nối vào Javis ở chỗ khác. Tạo một bot mới, hoặc nhờ chủ máy.",
                                          "This bot is already connected to Javis elsewhere. Make a new bot, or ask the "
                                          "owner."), "taken")
        main_bots = channel_routes._DEPS
        if channel == "telegram" and main_bots and main_bots.main_bot_token() == token \
                or channel == "zalo" and main_bots and main_bots.main_zalo_token and main_bots.main_zalo_token() == token:
            raise used
        got = await channels.module(channel).verify_token(token)
        if not got.get("ok"):
            raise Refused(400, redact(got.get("error"), dict(enumerate(token.split())))
                          or localefmt.chu("Token không đúng.", "The token is wrong."), "bad_token")
        name = str(got.get("username") or "")
        if not name:
            raise Refused(400, localefmt.chu("Token không đúng.", "The token is wrong."), "bad_token")
        if await asyncio.to_thread(channel_accounts.owner_of, name, channel, keep_id):
            raise used
        return {"external_id": name, "name": str(got.get("bot_name") or ""),
                "meta": {k: got[k] for k in ("vao_duoc_nhom", "account_type", "bot_name") if k in got}}

    @opens("POST /me/brain/channels/new")
    async def channel_new(request: Request):
        """Add a bot account to one brain (JSON {"brain", "channel", "token", "label"}), its token checked first."""
        at, body = await places(request), await body_of(request)
        place = await asyncio.to_thread(at.need, body.get("brain"))
        channel = str(body.get("channel") or "").strip().lower()
        if channel not in brain_admin.CHANNELS:
            raise brain_admin.kept(localefmt.chu("Kênh này chỉ chủ máy nối được.", "Only the owner connects this channel."))
        def room(at_place):
            if len(brain_admin.accounts_of(at_place)) >= brain_admin.MAX_ACCOUNTS:
                raise Refused(409, localefmt.chu("Bộ não này đã đủ số tài khoản bot.",
                                                 "This brain has all the bot accounts it may hold."), "full")
        await asyncio.to_thread(room, place)
        token = str(body.get("token") or "").strip()
        got = await ask_platform(channel, token)

        def save():
            fresh = brain_admin.Places(at.uid, deps.find_brain, deps.name_of, deps.brains_dir).need(place.root)
            with channel_accounts._lock:      # counted and added as one step: requests sent together stay under the limit
                room(fresh)
                aid, err = channel_accounts.create_account({
                    "channel": channel, "token": token, "external_id": got["external_id"], "meta": got["meta"],
                    "label": brain_admin.clean_label(body.get("label")) or got["name"], "brain": fresh.root,
                    made_by.KEY: made_by.stamp(at.uid)})
            if err:
                raise Refused(409, localefmt.chu("Bot này đã nối vào Javis ở chỗ khác.",
                                                 "This bot is already connected to Javis elsewhere."), "taken")
            return aid
        aid = await asyncio.to_thread(save)
        note(at.uid, f"bot account {aid} ({channel}) added to {place.name}")
        return {"ok": True, "id": aid}

    def account_of(at, account_id):
        acc = channel_accounts.get_account(account_id)
        place = at.of_account(acc)
        if place is None:
            raise brain_admin.not_here()
        return acc, place

    @opens("POST /me/brain/channels/{account_id}/update")
    async def channel_update(account_id: str, request: Request):
        """Rename a bot account of the brain, or give it a new token (JSON {"label", "token"}). Its brain never moves."""
        at, body = await places(request), await body_of(request)
        if any(k not in ("label", "token") for k in body):
            raise brain_admin.kept()
        acc, place = await asyncio.to_thread(account_of, at, account_id)
        patch, token = {}, str(body.get("token") or "").strip()
        if brain_admin.clean_label(body.get("label")):
            patch["label"] = brain_admin.clean_label(body.get("label"))
        if token:
            if await asyncio.to_thread(brain_admin.account_held, acc, place):
                raise brain_admin.kept(localefmt.chu("Khoá của tài khoản này chỉ chủ máy đổi được.",
                                                     "Only the owner changes the key of this account."))
            got = await ask_platform(acc["channel"], token, account_id)
            patch.update(token=token, external_id=got["external_id"], meta=got["meta"])
        if not patch:
            raise Refused(400, localefmt.chu("Chưa có gì để lưu.", "Nothing to save."), "nothing")

        def save():
            # Asked again: checking the token took a while, and the account may have moved or been taken back.
            fresh = brain_admin.Places(at.uid, deps.find_brain, deps.name_of, deps.brains_dir)
            now, here = account_of(fresh, account_id)
            if token and brain_admin.account_held(now, here):
                raise brain_admin.kept()
            slept = bool(made_by.account_asleep(now))
            ok, err = channel_accounts.update_account(account_id, patch)
            if not ok:
                raise Refused(400, err, "not_saved")
            if token:
                made_by.give("account", account_id, at.uid)      # its own key is in it now, whoever added the account
            else:
                made_by.wake("account", now, at.uid)
            if token or patch["label"] != now.get("label"):
                note(at.uid, f"bot account {account_id} of {place.name}: {', '.join(sorted(patch))}")
            return [b["id"] for b in chatbot_store.bots_using_account(account_id)] if token or slept else []
        for bid in await asyncio.to_thread(save):
            reload_bot(bid)
        return {"ok": True}

    @opens("POST /me/brain/channels/{account_id}/delete")
    async def channel_delete(account_id: str, request: Request):
        """Remove a bot account of the brain. One a chatbot serves is taken off that bot first, by hand."""
        at = await places(request)

        def drop():
            acc, place = account_of(at, account_id)
            if acc.get("channel") not in brain_admin.CHANNELS:
                raise brain_admin.kept(localefmt.chu("Tài khoản này do chủ máy nối, chỉ chủ máy gỡ được.",
                                                     "The owner connected this account, so only the owner removes it."))
            if chatbot_store.bots_using_account(account_id):
                raise Refused(409, localefmt.chu("Có chatbot đang trực tài khoản này. Bỏ chọn nó trong chatbot trước.",
                                                 "A chatbot serves this account. Untick it in the chatbot first."),
                              "in_use")
            ok, err = channel_accounts.delete_account(account_id)
            if not ok:
                raise brain_admin.not_here()
            note(at.uid, f"bot account {account_id} removed from {place.name}")
        await asyncio.to_thread(drop)
        return {"ok": True}

    # ---- connections ----

    def connection_of(at, conn_id):
        conn = mcp_store.get_connection(conn_id)
        place = at.of_connection(conn)
        if place is None:
            raise brain_admin.not_here()
        return conn, place

    @opens("GET /me/brain/connections")
    async def connection_list(request: Request, brain: str = Query("")):
        """The connections made for one brain (never a key), and the services the account may connect."""
        at = await places(request)

        def read():
            import connect_health
            place, health = at.need(brain), connect_health.snapshot()
            return {"ok": True, "brain": place.root, "catalog": brain_admin.connectors_open(),
                    "connections": [brain_admin.connection_view(c, health.get(c.get("id")))
                                    for c in brain_admin.connections_of(place)]}
        return await asyncio.to_thread(read)

    @opens("POST /me/brain/connections/new")
    async def connection_new(request: Request):
        """Connect a service to one brain (JSON {"brain", "connector_id", "fields", "label", "perm"}). It is saved
        switched off, its key is tried, and only a key that works switches it on; a wrong one is dropped."""
        import mcp_hub
        at, body = await places(request), await body_of(request)
        place = await asyncio.to_thread(at.need, body.get("brain"))

        def save():
            con = mcp_catalog.get(str(body.get("connector_id") or ""))
            if not brain_admin.connector_open(con):
                raise brain_admin.kept(localefmt.chu("Dịch vụ này chỉ chủ máy nối được.",
                                                     "Only the owner connects this service."))
            fields = brain_admin.clean_fields(con, body.get("fields"), need_all=True)
            perm = str(body.get("perm") or con.get("default_perm") or "readonly")
            if perm not in mcp_catalog.PERM_RANK:
                raise Refused(400, localefmt.chu("Mức quyền không đúng.", "The level is wrong."), "bad_request")
            with mcp_store._LOCK:      # counted and added as one step, as for a bot account
                if len(brain_admin.connections_of(place)) >= brain_admin.MAX_CONNECTIONS:
                    raise Refused(409, localefmt.chu("Bộ não này đã đủ số kết nối.", "This brain has all the "
                                                     "connections it may hold."), "full")
                cid, err = mcp_store.add_connection(con["id"], {
                    "label": brain_admin.clean_label(body.get("label")) or con.get("name"), "fields": fields,
                    "perm": perm, "brains": [place.name], made_by.KEY: made_by.stamp(at.uid)}, enabled=False)
            if err:
                raise Refused(400, err, "not_saved")
            return cid, fields
        cid, fields = await asyncio.to_thread(save)
        try:
            res = await mcp_hub.validate_connection(cid)
        except Exception as e:  # noqa: BLE001 - the key was not tried: nothing half saved stays
            print(f"[me/brain] connection check: {type(e).__name__}: {redact(e, fields)}", file=sys.stderr)
            res = {"ok": False}
        if not res.get("ok"):
            await asyncio.to_thread(mcp_store.delete_connection, cid)
            raise Refused(400, redact(res.get("error"), fields)
                          or localefmt.chu("Không kết nối được.", "Could not connect."), "bad_key")

        def turn_on():
            patch = {"enabled": True}
            if res.get("label") and not brain_admin.clean_label(body.get("label")):
                patch["label"] = brain_admin.clean_label(res["label"])
            # Asked again: trying the key took a while, and the brain may have been taken back meanwhile.
            fresh = brain_admin.Places(at.uid, deps.find_brain, deps.name_of, deps.brains_dir)
            if fresh.of_connection(mcp_store.get_connection(cid)) is None:
                mcp_store.delete_connection(cid)
                raise brain_admin.no_brain()
            mcp_store.update_connection(cid, patch)
        await asyncio.to_thread(turn_on)
        deps.refresh_connections()
        note(at.uid, f"connection {cid} ({body.get('connector_id')}) added to {place.name}")
        return {"ok": True, "id": cid, "tools": int(res.get("tools") or 0)}

    async def try_key(conn_id) -> dict:
        """The connection tried for real, its light kept: {"ok", "error"}."""
        import connect_health
        import mcp_hub
        res = await mcp_hub.validate_connection(conn_id)
        try:
            if not await connect_health.note_key_check(conn_id, res):
                await connect_health.check_by_id(conn_id)
        except Exception as e:  # noqa: BLE001 - the light is a hint
            print(f"[me/brain] connection light: {type(e).__name__}", file=sys.stderr)
        secrets = await asyncio.to_thread(mcp_store.connection_secrets, conn_id)
        return {"ok": bool(res.get("ok")), "error": "" if res.get("ok") else redact(res.get("error"), secrets)}

    @opens("POST /me/brain/connections/{conn_id}/update")
    async def connection_update(conn_id: str, request: Request):
        """Change a connection of the brain (JSON {"label", "perm", "enabled", "fields"}): a blank key keeps the saved
        one. New keys are tried at once and the answer says whether they work."""
        at, body = await places(request), await body_of(request)
        if any(k not in ("label", "perm", "enabled", "fields") for k in body):
            raise brain_admin.kept()

        def save():
            conn, place = connection_of(at, conn_id)
            patch = {}
            if brain_admin.clean_label(body.get("label")):
                patch["label"] = brain_admin.clean_label(body.get("label"))
            if "perm" in body:
                if body["perm"] not in mcp_catalog.PERM_RANK:
                    raise Refused(400, localefmt.chu("Mức quyền không đúng.", "The level is wrong."), "bad_request")
                patch["perm"] = body["perm"]
            if "enabled" in body:
                patch["enabled"] = brain_admin._flag(body["enabled"])
            if body.get("fields"):
                con = mcp_catalog.get(conn.get("connector_id"))
                if not brain_admin.connector_open(con):
                    raise brain_admin.kept()
                patch["fields"] = brain_admin.clean_fields(con, body["fields"], need_all=False)
            if not patch:
                raise Refused(400, localefmt.chu("Chưa có gì để lưu.", "Nothing to save."), "nothing")
            if not mcp_store.update_connection(conn_id, patch):
                raise brain_admin.not_here()
            if patch.get("fields") or any(k in patch and patch[k] != conn.get(k) for k in ("perm", "label")):
                made_by.give("connection", conn_id, at.uid)      # no longer what the owner took over
            elif patch.get("enabled") or "label" in patch:
                made_by.wake("connection", conn, at.uid)
            if patch.get("fields") or any(conn.get(k) != v for k, v in patch.items() if k != "fields"):
                note(at.uid, f"connection {conn_id} of {place.name}: {', '.join(sorted(patch))}")
            return bool(patch.get("fields"))
        new_key = await asyncio.to_thread(save)
        deps.refresh_connections()
        return {"ok": True, **({"test": await try_key(conn_id)} if new_key else {})}

    @opens("POST /me/brain/connections/{conn_id}/test")
    async def connection_test(conn_id: str, request: Request):
        """Try a connection of the brain now."""
        at = await places(request)
        await asyncio.to_thread(connection_of, at, conn_id)
        return {**await try_key(conn_id)}

    @opens("POST /me/brain/connections/{conn_id}/delete")
    async def connection_delete(conn_id: str, request: Request):
        """Remove a connection of the brain and what it left on this machine."""
        import purge
        at = await places(request)
        _conn, place = await asyncio.to_thread(connection_of, at, conn_id)
        res = await purge.purge_connection(conn_id)
        if not res.get("ok"):
            raise Refused(409, str(res.get("error") or ""), "busy" if res.get("busy") else "not_removed")
        deps.refresh_connections()
        note(at.uid, f"connection {conn_id} removed from {place.name}")
        return {"ok": True}

    # ---- the brain itself ----

    def settings_of(place) -> dict:
        mem = deps.memory_dir(place.root)
        try:
            facts = len(list((mem / "facts").glob("*.md")))
        except OSError:
            facts = 0
        return {"ok": True, "brain": place.root, "name": brain_label.display(place.root) or place.name,
                "keeps_memories": memory_control.learning_enabled(mem), "memories": facts}

    @opens("GET /me/brain/settings")
    async def settings_get(request: Request, brain: str = Query("")):
        """The settings of one brain the account may change, and how many memories it holds."""
        at = await places(request)
        return await asyncio.to_thread(lambda: settings_of(at.need(brain)))

    @opens("POST /me/brain/settings")
    async def settings_set(request: Request):
        """Rename a brain (the folder never moves), or switch keeping new memories (JSON {"brain", "name",
        "keeps_memories"}). Everything else about a brain is the owner's."""
        at, body = await places(request), await body_of(request)
        if any(k not in ("brain", "name", "keeps_memories") for k in body):
            raise brain_admin.kept()

        def save():
            place = at.need(body.get("brain"))
            before = settings_of(place)
            if "name" in body:
                name = brain_label.clean(body.get("name"))
                if name and name != before["name"] and not brain_label.free_for_account(deps.brains_dir(), name, place.root):
                    raise Refused(409, localefmt.chu("Không dùng được tên này. Chọn tên khác.",
                                                     "This name cannot be used. Pick another one."), "name")
                brain_label.write(place.root, name)
            if "keeps_memories" in body:
                memory_control.set_learning(deps.memory_dir(place.root), brain_admin._flag(body["keeps_memories"]))
            after = settings_of(place)
            changed = [k for k in ("name", "keeps_memories") if after[k] != before[k]]
            if changed:
                note(at.uid, f"settings of {place.name}: {', '.join(changed)}")
            return after
        return await asyncio.to_thread(save)

    app.include_router(router)


class _Answer(Refused):
    """A refusal another module already worded, passed through as it is."""

    def __init__(self, response):
        super().__init__(getattr(response, "status_code", 403), "", "")
        self.response = response
