"""Kênh và tài khoản kênh của Hộp thư hội thoại - một API cho MỌI kênh (0.61.0).

Trước đây trang Hội thoại hỏi `/conversations/channels` và nhận hai danh sách khác khuôn (bot
một kiểu, Zalo cá nhân một kiểu); trang Chatbot hỏi `/chatbots` để biết kênh nào có. Nay:

    GET  /channels                      các LOẠI kênh Javis hỗ trợ (từ sổ đăng ký) + năng lực
    GET  /channels/accounts             MỌI tài khoản kênh, MỘT khuôn, bất kể kênh
    POST /channels/verify-token         hỏi nền tảng token này là bot nào, chặn trùng
    POST /channels/accounts             thêm tài khoản token (kênh kind=bot)
    POST /channels/accounts/{id}/update đổi nhãn / token
    POST /channels/accounts/{id}/rotate-key  new key for a channel whose key Javis generates (internal API, 0.459.0)
    POST /channels/accounts/{id}/watch  bật/tắt ghi vào hộp thư (kênh kind=account)
    POST /channels/accounts/{id}/delete xoá tài khoản token (từ chối khi còn bot trực)
    POST /channels/accounts/{id}/bot    đổi bot trực tài khoản này (Chatbot v5, tab Kênh)
    POST /channels/no-bot               đánh dấu "Không cần bot" cho một tài khoản (Chatbot v5)

Id tài khoản trong API này là id THÔ (`acc_...`, `bot_...` di trú, hoặc id kết nối Zalo). Kho
hội thoại khoá theo `f"{kenh}:{id thô}"`; mỗi bản ghi trả về mang cả hai (`id` và `account_key`).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from fastapi import APIRouter, Form
from fastapi.responses import JSONResponse

import channel_accounts
import channels
import chatbot_store
import conversations
import localefmt
import made_by

router = APIRouter()


@dataclass
class ChannelsDeps:
    bot_status: Callable[[str], dict]      # chatbot_runtime.status
    # Token bot CHỦ (Telegram ở trang Kênh) - để từ chối dán nhầm nó làm bot chuyên trách.
    main_bot_token: Callable[[], str]
    # 2026-11-08: the same for the owner's Zalo Bot (Admin channels page).
    main_zalo_token: Callable[[], str] = None


_DEPS: "ChannelsDeps" = None   # type: ignore


def _reload_bot(b: dict) -> None:
    """A bot whose accounts or tokens changed: an enabled one restarts its pollers, a switched-off one restarts what
    keeps filing its inbox (`chatbot_runtime.start_filing`, wired as `refresh_filing`)."""
    fn = getattr(_DEPS, "restart_bot" if b.get("enabled") else "refresh_filing", None) if _DEPS else None
    if fn:
        fn(b["id"])


def _400(msg: str, **them):
    return JSONResponse({"ok": False, "error": msg, **them}, status_code=400)


def _404(msg: str = channel_accounts.LOI_KHONG_CO):
    if msg == channel_accounts.LOI_KHONG_CO:
        msg = localefmt.chu(msg, "No channel account with that id")
    return JSONResponse({"ok": False, "error": msg}, status_code=404)


def _bat(v) -> bool:
    return str(v or "").strip().lower() not in ("", "0", "false", "off", "no")


def _generated_key(channel: str) -> bool:
    """The channel's account secret is a key Javis generates (`GENERATED_KEY`, internal API 0.459.0)."""
    return bool(getattr(channels.module(str(channel or "").strip().lower()), "GENERATED_KEY", False))


def _create_generated(channel: str, label: str, brain: str):
    """A new account of a generated-key channel. The raw key is in this response and nowhere else: the store keeps only
    its hash, so the owner must copy it now (or rotate later)."""
    kenh = str(channel or "").strip().lower()
    m = channels.module(kenh)
    raw, stored = m.new_key()
    meta = {**m.default_settings(), **m.key_meta(raw)}
    aid, loi = channel_accounts.create_account({"channel": kenh, "token": stored, "label": label, "external_id": "",
                                                "meta": meta, "brain": brain})
    if loi:
        return _400(loi)
    return {"ok": True, "id": aid, "account": channel_accounts.get_account(aid), "secret": raw}


def _tai_khoan_thong_nhat(brain: str = "") -> list:
    """Mọi tài khoản kênh về MỘT khuôn. Không nhánh theo tên kênh: mỗi loại kênh (kind) cho một
    cách LIỆT KÊ, còn hình dạng bản ghi thì như nhau.

    `brain` rỗng = mọi brain. With a brain, only the accounts of that brain, whatever their kind, by
    `channel_accounts.brain_owners` (#2452): a personal Zalo connection has no brain of its own on the Apps page, so it
    belongs to the brain of the bot serving it; an account nothing assigns belongs to the default brain. Before, a
    personal Zalo and its bot's name showed in every brain.
    """
    br = str(brain or "").strip()
    owners = channel_accounts.brain_owners() if br else {}
    da_co = {a["id"]: a for a in conversations.tai_khoan()}
    bots = chatbot_store.list_bots()
    bot_cua = {}
    for b in bots:
        for aid in chatbot_store.account_ids_of(b):
            bot_cua[aid] = b
    out = []
    for s in channels.danh_sach():
        m = channels.module(s.id)
        nl = dict(s.nang_luc)
        if s.kind == "bot":
            for a in channel_accounts.list_accounts(s.id):
                own = "" if br and made_by.homeless(a) else owners.get(f"{s.id}:{a['id']}", a.get("brain"))
                if br and not channel_accounts.in_brain(own, br):
                    continue
                b = bot_cua.get(a["id"])
                st = {}
                if b:
                    try:
                        st = _DEPS.bot_status(b["id"]) if _DEPS else {}
                    except Exception:
                        st = {}
                    st = next((x for x in (st.get("accounts") or []) if x.get("account_id") == a["id"]), st)
                key = f"{s.id}:{a['id']}"
                tk = da_co.get(key) or {}
                out.append({
                    "id": a["id"], "account_key": key, "kind": "bot",
                    "channel": s.id, "channel_label": s.nhan, "logo": s.logo, "mau": s.mau,
                    "label": a.get("label") or a.get("external_id") or s.nhan,
                    "external_id": a.get("external_id") or "",
                    "tien_to_ten": s.tien_to_ten,
                    "token_set": bool(a.get("token_set")),
                    "meta": a.get("meta") or {},
                    # Bot trực + trạng thái sống của poller trên ĐÚNG tài khoản này.
                    "bot_id": (b or {}).get("id") or "", "bot_name": (b or {}).get("name") or "",
                    "bot_icon": (b or {}).get("icon") or "", "bot_enabled": bool((b or {}).get("enabled")),
                    # BRAIN của con bot đang trực. Tài khoản kênh là TOÀN CỤC (một token là một
                    # tài khoản có thật ngoài đời, không thuộc brain nào), còn bot thì thuộc
                    # đúng một brain - nên danh sách này luôn trộn bot của mọi brain. Không nói
                    # brain ra thì người dùng thấy một cái tên bot mà không biết tìm nó ở đâu,
                    # và trang Chatbot chỉ hiện bot của brain đang mở (chủ repo báo 21/09).
                    "bot_brain": (b or {}).get("brain") or "",
                    # BRAIN CHỦ của chính tài khoản (0.62.4). Khác `bot_brain`: bot có thể chưa
                    # có. Rỗng = chưa gán, thẻ hiện ở mọi brain cho tới khi có bot nhận.
                    "brain": a.get("brain") or "",
                    # Tài khoản này có phải tài khoản DUY NHẤT của bot đó không. Gỡ nó ra là
                    # bot hết token và không bật lên được nữa, nên câu hỏi trước khi xoá phải
                    # nói khác đi.
                    "bot_mot_tk": bool(b) and len(chatbot_store.account_ids_of(b)) <= 1,
                    "state": (st or {}).get("state") or ("off" if b else "chua_gan"),
                    "loi": (st or {}).get("last_error") or "",
                    "lan_cuoi": (st or {}).get("last_at") or 0,
                    # Bot ghi vào hộp thư khi đang bật: không có công tắc riêng.
                    "watch": None, "ghi": bool((b or {}).get("enabled")),
                    "so_hoi_thoai": int(tk.get("so_hoi_thoai") or 0),
                    "chua_doc": int(tk.get("chua_doc") or 0),
                    "nang_luc": nl, "xoa_duoc": not b, "sua_duoc": True,
                    # One an account added in the brain it runs (made_by.py): who, and why it sleeps.
                    **(made_by.shown(a, made_by.account_asleep(a)) if made_by.of(a) is not None else {}),
                })
        elif s.kind == "account" and m and callable(getattr(m, "tai_khoan", None)):
            for a in m.tai_khoan():
                key = f"{s.id}:{a['id']}"
                if br and not channel_accounts.in_brain(owners.get(key) or (bot_cua.get(a["id"]) or {}).get("brain"), br):
                    continue
                tk = da_co.get(key) or {}
                # Bot đang trực tài khoản này (từ 0.64.80 Zalo cá nhân cũng gắn được bot). Có bot
                # bật thì vòng đọc chạy dù công tắc Ghi hội thoại tắt, nên "đang chạy" phải tính cả.
                b = bot_cua.get(a["id"]) or {}
                theo_doi = bool(a.get("theo_doi")) or bool(b.get("enabled"))
                out.append({
                    "id": a["id"], "account_key": key, "kind": "account",
                    "channel": s.id, "channel_label": s.nhan, "logo": s.logo, "mau": s.mau,
                    "label": a.get("label") or s.nhan, "external_id": "", "tien_to_ten": "",
                    "token_set": True, "meta": {},
                    "bot_id": b.get("id") or "", "bot_name": b.get("name") or "",
                    "bot_icon": b.get("icon") or "", "bot_enabled": bool(b.get("enabled")),
                    "bot_brain": b.get("brain") or "",
                    # A connection of the Apps page has no brain of its own: it goes with its bot's (#2452).
                    "brain": owners.get(key) or b.get("brain") or "",
                    "state": ("error" if a.get("loi") else "running" if theo_doi else "off"),
                    "loi": a.get("loi") or "", "lan_cuoi": a.get("lan_cuoi") or 0,
                    "watch": bool(a.get("theo_doi")), "ghi": theo_doi,
                    "so_hoi_thoai": int(tk.get("so_hoi_thoai") or 0),
                    "chua_doc": int(tk.get("chua_doc") or 0),
                    "nang_luc": nl, "xoa_duoc": False, "sua_duoc": False,
                })
        # kind == "webhook": chưa có kênh nào; khi có, module tự liệt kê qua `tai_khoan()`.
    # Chatbot v5: the owner marked it "No bot needed" (Channels tab), so it is not a job to do.
    nb = conversations.no_bot_accounts()
    for a in out:
        a["no_bot"] = a["account_key"] in nb
    return out


def register(app, deps: ChannelsDeps):
    global _DEPS
    _DEPS = deps

    @router.get("/channels")
    async def channels_list():
        """Các loại kênh Javis hỗ trợ, kèm năng lực và cách nối. Giao diện vẽ từ đây."""
        return {"ok": True, "channels": channels.cho_giao_dien()}

    @router.get("/channels/accounts")
    async def channels_accounts(channel: str = "", brain: str = "", tat_ca: str = ""):
        """`brain` = chỉ tài khoản bot của brain đó; `tat_ca=1` = bỏ lọc, xem của mọi brain.

        Mặc định (không truyền gì) vẫn là MỌI brain: mã nội bộ và lời gọi cũ dựa vào đó.
        """
        br = "" if _bat(tat_ca) else str(brain or "").strip()
        ds = _tai_khoan_thong_nhat(brain=br)
        k = str(channel or "").strip().lower()
        if k:
            ds = [a for a in ds if a["channel"] == k]
        return {"ok": True, "accounts": ds, "channels": channels.cho_giao_dien(),
                "brain": br, "tat_ca": bool(_bat(tat_ca))}

    @router.post("/channels/verify-token")
    async def channels_verify_token(channel: str = Form(...), token: str = Form(...),
                                    account_id: str = Form(""), bot_id: str = Form("")):
        """Hỏi nền tảng token này là bot nào (getMe) và chặn trùng, theo module của kênh."""
        return await verify_token(channel, token, account_id=account_id, bot_id=bot_id)

    @router.post("/channels/accounts")
    async def channels_account_create(channel: str = Form(...), token: str = Form(""),
                                      label: str = Form(""), bot_username: str = Form(""),
                                      brain: str = Form(""), dup_ack: str = Form("")):
        """Thêm tài khoản token. Chưa kiểm (không có bot_username) thì kiểm luôn ở đây."""
        channel = str(channel or "").strip().lower()
        if _generated_key(channel):
            return _create_generated(channel, label, brain)
        ext = str(bot_username or "").strip()
        meta = {}
        p = _prepare_token(channel, token, None)
        if p is not None:
            if not p.get("ok"):
                return _400(p.get("error") or localefmt.chu("Token không hợp lệ", "Invalid token"),
                            code=p.get("code") or "invalid_credentials")
            # A channel that rewrites its credential is always verified here, whatever the form sent as username.
            token, ext = p["token"], ""
        if not ext:
            r = await verify_token(channel, token)
            if isinstance(r, JSONResponse) or not r.get("ok"):
                return r if isinstance(r, JSONResponse) else _400(
                    r.get("error") or localefmt.chu("Token không hợp lệ", "Invalid token"),
                    code=r.get("code") or "invalid_credentials")
            ext = r.get("username") or ""
            meta = {k: r[k] for k in ("vao_duoc_nhom", "account_type", "bot_name") if k in r}
            meta.update(r.get("meta") or {})
            refused = _covered_network_refusal(channel, r.get("network"), dup_ack)
            if refused:
                return refused
            if r.get("network"):
                meta["network"] = r["network"]
        aid, loi = channel_accounts.create_account({
            "channel": channel, "token": token, "label": label, "external_id": ext, "meta": meta,
            # Thêm từ brain nào thì thuộc brain đó (0.62.4). Không truyền = chưa gán chủ, thẻ
            # hiện ở mọi brain cho tới khi có bot nhận.
            "brain": brain})
        if loi:
            return _400(loi)
        return {"ok": True, "id": aid, "account": channel_accounts.get_account(aid)}

    @router.post("/channels/accounts/{account_id}/rotate-key")
    async def channels_account_rotate_key(account_id: str):
        """A new key for an account whose key Javis generates (internal API, 0.459.0). The old key stops working at once:
        the route hashes every call against the stored hash, so no restart is needed. The new key is shown once."""
        a = channel_accounts.get_account(account_id)
        if not a:
            return _404()
        m = channels.module(a.get("channel") or "")
        if not _generated_key(a.get("channel") or ""):
            return _400(localefmt.chu("Kênh này không có khoá do Javis sinh.", "This channel has no key generated by Javis."))
        raw, stored = m.new_key()
        ok, loi = channel_accounts.update_account(account_id, {
            "token": stored, "meta": {**(a.get("meta") or {}), **m.key_meta(raw)}})
        if not ok:
            return _400(loi)
        return {"ok": True, "account": channel_accounts.get_account(account_id), "secret": raw}

    @router.post("/channels/accounts/{account_id}/update")
    async def channels_account_update(account_id: str, label: str = Form(""), token: str = Form(""),
                                      bot_username: str = Form(""), brain: str = Form(None),
                                      settings: str = Form(None), dup_ack: str = Form("")):
        patch = {}
        cur = channel_accounts.get_account(account_id)
        cur_channel = (cur or {}).get("channel") or ""
        m = channels.module(cur_channel)
        if cur and _generated_key(cur_channel) and token.strip():
            # The stored secret is the HASH of a generated key: a pasted value would never match any call.
            return _400(localefmt.chu("Khoá của kênh này do Javis sinh: dùng nút Xoay khoá.",
                                      "Javis generates this channel's key: use Rotate key."))
        # Numeric account settings, for any channel module that declares them (not only generated-key ones).
        if cur and isinstance(settings, str) and callable(getattr(m, "clean_settings", None)):
            st, loi = m.clean_settings(settings)
            if loi:
                return _400(loi)
            patch["meta"] = {**(cur.get("meta") or {}), **st}
        p = _prepare_token(cur_channel, token, channel_accounts.get_token(account_id)) if cur and token.strip() else None
        if p is not None:
            if not p.get("ok"):
                return _400(p.get("error") or localefmt.chu("Token không hợp lệ", "Invalid token"),
                            code=p.get("code") or "invalid_credentials")
            token = p["token"]
            r = await verify_token(cur_channel, token, account_id=account_id)
            if isinstance(r, JSONResponse):
                return r
            if not r.get("ok"):
                return _400(r.get("error") or localefmt.chu("Token không hợp lệ", "Invalid token"),
                            code=r.get("code") or "invalid_credentials")
            bot_username = r.get("username") or ""
            # An edit that keeps the network the account already had is not asked again. An account saved before
            # this check (no recorded network) is let through only when its identity is unchanged: it can be
            # re-saved, never repointed to another account on a covered network without the acknowledgement.
            recorded = str((cur.get("meta") or {}).get("network") or "")
            same_identity = bool(cur.get("external_id")) and str(r.get("username") or "") == str(cur.get("external_id"))
            if r.get("network") and r["network"] != recorded:
                refused = _covered_network_refusal(cur_channel, r["network"], dup_ack,
                                                   legacy=not recorded and same_identity)
                if refused:
                    return refused
            if r.get("meta"):
                patch["meta"] = {**(patch.get("meta") or cur.get("meta") or {}), **r["meta"]}
            if r.get("network"):
                patch["meta"] = {**(patch.get("meta") or cur.get("meta") or {}), "network": r["network"]}
        if label.strip():
            patch["label"] = label
        # `brain` không gửi = KHÔNG đụng (client cũ giữ nguyên hành vi). Gửi chuỗi rỗng = gỡ
        # chủ, tài khoản quay về trạng thái hiện ở mọi brain.
        if isinstance(brain, str):
            patch["brain"] = brain.strip()
        if token.strip():
            patch["token"] = token
            if bot_username.strip():
                patch["external_id"] = bot_username
        ok, loi = channel_accounts.update_account(account_id, patch)
        if not ok:
            return _404(loi) if loi == channel_accounts.LOI_KHONG_CO else _400(loi)
        # The owner saved it: one an account added is the owner's from now on (made_by.py).
        slept = bool(made_by.account_asleep(cur))
        if made_by.of(cur) is not None or made_by.past(cur):
            made_by.take_over("account", account_id)
        # Token đổi thì poller đang chạy phải khởi động lại mới ăn.
        if token.strip() or slept:
            for b in chatbot_store.bots_using_account(account_id):
                _reload_bot(b)
        return {"ok": True, "account": channel_accounts.get_account(account_id)}

    @router.post("/channels/accounts/{account_id}/watch")
    async def channels_account_watch(account_id: str, on: str = Form("1"), channel: str = Form("")):
        """Bật/tắt ghi vào hộp thư cho tài khoản kênh kind=account. Kênh bot không có công tắc
        này (bot ghi khi đang bật) và trả 400 nói rõ."""
        k = str(channel or "").strip().lower()
        ung = []
        for s in channels.danh_sach():
            if k and s.id != k:
                continue
            m = channels.module(s.id)
            if s.kind == "account" and m and callable(getattr(m, "bat", None)):
                ung.append((s, m))
        for s, m in ung:
            r = m.bat(account_id, _bat(on))
            if r.get("ok"):
                return r
        if channel_accounts.get_account(account_id):
            return _400(localefmt.chu("Tài khoản bot ghi vào hộp thư khi bot đang bật; không có công tắc riêng.",
                                       "A bot account writes to the inbox while its bot is on; it has no separate switch."))
        return _404(localefmt.chu("không có tài khoản kênh nào id đó (hoặc đang tắt ở trang Ứng dụng)",
                                  "no channel account with that id (or it is off on the Apps page)"))

    @router.post("/channels/accounts/{account_id}/import-history")
    async def channels_account_import_history(account_id: str, channel: str = Form("")):
        """Nhập tin cũ của tài khoản kênh vào hộp thư (0.174.0, hiện chỉ Zalo cá nhân). Chủ bấm mới chạy, không tự động."""
        k = str(channel or "").strip().lower()
        for s in channels.danh_sach():
            if k and s.id != k:
                continue
            m = channels.module(s.id)
            fn = getattr(m, "nhap_lich_su", None) if m else None
            if not callable(fn):
                continue
            r = await fn(account_id)
            if r.get("ok") or k:
                return r if r.get("ok") else _400(r.get("loi") or "")
        return _404(localefmt.chu("kênh này không nhập được tin cũ, hoặc không có tài khoản id đó",
                                  "this channel cannot import old messages, or there is no account with that id"))

    def _go_khoi_bot(account_id: str):
        """Take the account off every bot that serves it. A bot left with other accounts reloads its poller; a bot left
        with none is switched off (no token, nothing to serve). Returns (name of the bot switched off, error)."""
        bot_tat = ""
        for b in chatbot_store.bots_using_account(account_id):
            con = [x for x in chatbot_store.account_ids_of(b) if x != account_id]
            ok, loi = chatbot_store.update_bot(b["id"], {"account_ids": con})
            if not ok:
                return bot_tat, loi
            if con:
                # Bot còn tài khoản khác: poller đang chạy phải nạp lại, không thì nó vẫn ôm
                # cái tài khoản vừa bị gỡ cho tới lần khởi động sau.
                _reload_bot(b)
                continue
            # Hết sạch tài khoản: bot không có token thì không bật lên được nữa. TẮT HẲN nó cho
            # cấu hình nói thật, thay vì để một con bot khoe "đang bật" mà không trực gì.
            chatbot_store.set_enabled(b["id"], False)
            if _DEPS and getattr(_DEPS, "stop_bot", None):
                _DEPS.stop_bot(b["id"])
            bot_tat = b.get("name") or ""
        return bot_tat, ""

    @router.post("/channels/accounts/{account_id}/bot")
    async def channels_account_bot(account_id: str, bot_id: str = Form("")):
        """Chatbot v5 Channels tab: put bot `bot_id` on duty for this account, or no bot (`bot_id` empty). The account
        leaves the bot that had it first (one bot per account), with the same rules as deleting it from that bot."""
        if not channel_accounts.get_account(account_id):
            return _404()
        moi = chatbot_store.get_bot(bot_id) if bot_id else None
        if bot_id and not moi:
            return JSONResponse({"ok": False, "error": localefmt.chu("Không có bot này", "No such bot")}, status_code=404)
        dang = chatbot_store.bots_using_account(account_id)
        if moi and [b["id"] for b in dang] == [bot_id]:
            return {"ok": True, "bot_tat": ""}
        if moi:
            # The cap is per channel (100 Facebook Pages, 20 for a channel that polls), see chatbot_store.
            loi = chatbot_store.account_limit_error(chatbot_store.account_ids_of(moi) + [account_id])
            if loi:
                return _400(loi)
        bot_tat, loi = _go_khoi_bot(account_id)
        if loi:
            return _400(loi)
        key = f"{(channel_accounts.get_account(account_id) or {}).get('channel') or ''}:{account_id}"
        conversations.set_account_bot(key, "")
        if moi:
            ok, loi = chatbot_store.update_bot(bot_id, {"account_ids": chatbot_store.account_ids_of(moi) + [account_id]})
            if not ok:
                return _400(loi)
            if made_by.to_settle(chatbot_store.get_bot(bot_id)):
                made_by.take_over("bot", bot_id)      # the owner chose this bot for this account (made_by.py)
            _reload_bot(moi)
            conversations.set_account_bot(key, bot_id)
            conversations.set_no_bot(key, False)
        return {"ok": True, "bot_tat": bot_tat}

    @router.post("/channels/no-bot")
    async def channels_no_bot(account_key: str = Form(...), on: str = Form("1")):
        """Mark a nick or Page "No bot needed" (Chatbot v5): its chats are only logged and it stops counting as a job on
        the Channels tab. `account_key` is "<channel>:<raw id>" as GET /channels/accounts gives it."""
        key = str(account_key or "").strip()
        if not any(a.get("account_key") == key for a in _tai_khoan_thong_nhat()):
            return _404()
        conversations.set_no_bot(key, _bat(on))
        return {"ok": True, "account_key": key, "no_bot": _bat(on)}

    async def _meta_unsubscribe(account_id: str) -> dict:
        """A Facebook Page being removed (0.446.0): tell Meta to stop sending its messages and comments to this app's
        webhook, or Meta keeps calling and, with the last app secret gone, every call fails the signature check.
        Best effort; the Page is removed from Javis whatever Meta answers. {"meta_unsubscribed": bool} for Messenger."""
        a = channel_accounts.get_account(account_id) or {}
        if a.get("channel") != "messenger":
            return {}
        try:
            import httpx
            import messenger_bot
            cr = messenger_bot.split_credentials(channel_accounts.get_token(account_id))
            if not (cr.get("page_id") and cr.get("access_token")):
                return {"meta_unsubscribed": False}
            async with httpx.AsyncClient(timeout=15) as c:
                r = await messenger_bot.unsubscribe_page(c, cr["page_id"], cr["access_token"])
            return {"meta_unsubscribed": bool(r.get("ok"))}
        except Exception as e:      # noqa: BLE001 - the local removal must not depend on Meta answering
            print(f"[messenger unsubscribe] {type(e).__name__}: {e}")
            return {"meta_unsubscribed": False}

    @router.post("/channels/accounts/{account_id}/delete")
    async def channels_account_delete(account_id: str, go_khoi_bot: str = Form("")):
        """Xoá một tài khoản kênh. `go_khoi_bot=1` thì GỠ nó khỏi bot đang trực rồi xoá luôn.

        Vì sao cần cờ đó thay vì bắt người dùng tự đi gỡ: tài khoản kênh là TOÀN CỤC còn bot
        thuộc một brain, nên con bot đang giữ tài khoản này rất hay nằm ở brain KHÁC brain
        đang mở. Đường cũ (từ chối, rồi giao diện nhảy sang tab Chatbot mở form bot đó) đi vào
        ngõ cụt đúng trong trường hợp ấy: tab Chatbot chỉ nạp bot của brain đang mở, không
        thấy nó, và người dùng nhận một câu bảo "đổi brain rồi thử lại" mà không biết đổi sang
        brain nào. Cả hai bản ghi đều nằm ở kho toàn cục, nên server làm gọn trong một lượt là
        đúng chỗ nhất (chủ repo báo 21/09).
        """
        dang = chatbot_store.bots_using_account(account_id)
        if dang and not _bat(go_khoi_bot):
            b = dang[0]
            # Trả kèm dữ liệu để giao diện dựng câu hỏi ĐÚNG (tên bot, brain của nó, có phải
            # tài khoản cuối cùng của bot không) mà không phải hỏi thêm một vòng nữa.
            return _400(localefmt.chu(f"Tài khoản đang do bot \"{b.get('name')}\" trực. Gỡ khỏi bot trước "
                                      "(sửa bot, bỏ chọn tài khoản này) rồi mới xoá được.",
                                      f"This account is served by bot \"{b.get('name')}\". Remove it from the bot first "
                                      "(edit the bot, untick this account) before deleting it."),
                        bot_id=b.get("id") or "", bot_name=b.get("name") or "",
                        bot_brain=b.get("brain") or "",
                        bot_mot_tk=len(chatbot_store.account_ids_of(b)) <= 1)
        bot_tat, loi = _go_khoi_bot(account_id)
        if loi:
            return _400(loi)
        meta_off = await _meta_unsubscribe(account_id)
        ok, loi = channel_accounts.delete_account(account_id)
        return {"ok": True, "bot_tat": bot_tat, **meta_off} if ok else _404(loi)

    app.include_router(router)


async def verify_token(channel: str, token: str, account_id: str = "", bot_id: str = ""):
    """Dùng chung cho /channels/verify-token và /chatbots/verify-token (đường cũ)."""
    tok = (token or "").strip()
    if not tok:
        return _400(localefmt.chu("Thiếu token", "Missing token"))
    kenh = str(channel or "").strip().lower() or chatbot_store.KENH_DEFAULT
    s = channels.spec(kenh)
    m = channels.module(kenh)
    if not s or s.kind != "bot" or not m or not callable(getattr(m, "verify_token", None)):
        return _400(localefmt.chu(f"Kênh '{kenh}' không nhận token bot. Kênh có: ",
                                  f"Channel '{kenh}' does not take a bot token. Available channels: ")
                    + ", ".join(channels.bot_token_ids()))
    if kenh == "telegram" and _DEPS and _DEPS.main_bot_token() and _DEPS.main_bot_token() == tok:
        return {"ok": False, "error": localefmt.chu("Đây là token bot chính của bạn. Bot chuyên trách phải "
                                                    "dùng một bot Telegram RIÊNG (tạo thêm ở BotFather).",
                                                    "This is your main bot token. A dedicated bot must use "
                                                    "a SEPARATE Telegram bot (create another one in BotFather).")}
    # 2026-11-08: one Zalo Bot token on both the Admin channels page and a dedicated bot meant two pollers splitting the
    # messages, and the owner's admin chat went missing into the bot's customer inbox.
    if kenh == "zalo" and _DEPS and _DEPS.main_zalo_token and _DEPS.main_zalo_token() == tok:
        return {"ok": False, "error": localefmt.chu(
            "Đây là token bot Zalo của Kênh Admin. Bot chuyên trách phải dùng một bot Zalo RIÊNG. Muốn cộng sự "
            "trả lời trong chat admin thì gõ /agent <tên> ngay trong Zalo.",
            "This is the Admin channel's Zalo bot token. A dedicated bot must use a SEPARATE Zalo bot. To have a "
            "partner answer in the admin chat, type /agent <name> right in Zalo.")}
    r = await m.verify_token(tok)
    if not r.get("ok"):
        return {"ok": False, "code": r.get("code") or "invalid_credentials",
                "error": r.get("error") or localefmt.chu(f"Token không hợp lệ ({s.nhan} từ chối).",
                                                                  f"Invalid token ({s.nhan} rejected it).")}
    username = r.get("username") or ""
    # Trùng: tài khoản nào đã giữ đúng con bot này (theo kênh). Sửa chính nó thì bỏ qua.
    loai_tru = account_id
    if not loai_tru and bot_id:
        ids = chatbot_store.account_ids_of(chatbot_store.get_bot(bot_id) or {})
        loai_tru = next((a for a in ids if (channel_accounts.get_account(a) or {}).get("channel") == kenh), "")
    trung = channel_accounts.owner_of(username, kenh, exclude_id=loai_tru)
    if trung:
        bots = chatbot_store.bots_using_account(trung["id"])
        if bots:
            return {"ok": False, "error": localefmt.chu(
                f"Bot {s.nhan} \"{username}\" đã được bot "
                f"\"{bots[0]['name']}\" dùng rồi. Mỗi bot phải một token riêng.",
                f"{s.nhan} bot \"{username}\" is already used by bot "
                f"\"{bots[0]['name']}\". Each bot needs its own token.")}
        return {"ok": False, "error": localefmt.chu(
                    f"Bot {s.nhan} \"{username}\" đã là tài khoản "
                    f"\"{trung.get('label')}\" ở tab Bot. Chọn tài khoản đó thay vì dán lại token.",
                    f"{s.nhan} bot \"{username}\" is already account "
                    f"\"{trung.get('label')}\" in the Bot tab. Pick that account instead of pasting the token again."),
                "account_id": trung["id"]}
    ra = {"ok": True, "username": username, "bot_name": r.get("bot_name") or "", "channel": kenh}
    for k in ("vao_duoc_nhom", "account_type"):
        if k in r:
            ra[k] = r[k]
    # Optional account meta a channel module wants stored (pack channels); shown only through PUBLIC_META.
    if isinstance(r.get("meta"), dict):
        ra["meta"] = r["meta"]
    # The social network behind the account (a pack channel that bridges several), see `_covered_network_refusal`.
    net = channels.clean_network(r.get("network"))
    if net:
        ra["network"] = net
    return ra


def _covered_network_refusal(channel: str, network, ack: str, legacy: bool = False):
    """400 when a channel account would answer a network a CORE channel already answers, without the owner's ack.

    Messenger already answers Facebook and Instagram. A pack channel bridging many networks could connect
    the same Instagram account again: one customer message would arrive twice and could get two replies under the
    shop's name. The account form shows that warning and sends `dup_ack=<network>` once the owner ticks it; this check
    makes the warning impossible to skip from outside the form. `legacy`: an account saved before the core recorded a
    network, edited without a change of identity (same `external_id`), is let through so it is never locked; the
    caller decides that, a repointed account is never legacy."""
    net = channels.clean_network(network)
    covered = channels.covered_networks()
    if not net or net not in covered or covered[net] == channel or legacy:
        return None
    if str(ack or "").strip().lower() == net:
        return None
    s = channels.spec(covered[net])
    by = s.nhan if s else covered[net]
    return _400(localefmt.chu(
        f"{net.capitalize()} đã nối qua kênh {by}. Nối thêm ở đây thì khách nhắn một lần, bot thấy hai lần và có thể "
        "trả lời hai lần. Hãy xác nhận trên form nếu vẫn muốn nối.",
        f"{net.capitalize()} is already connected through the {by} channel. Connecting it here too means one customer "
        "message arrives twice and may be answered twice. Confirm on the form if you still want it."),
        code="network_covered_by_core")


def _prepare_token(channel: str, new: str, old):
    """Optional channel hook `prepare_token(new, old) -> {"ok", "token"} | {"ok": False, "error", "code"}`.

    Lets a channel turn what the form sent into the credential it stores (merge a partial edit into the stored one,
    refuse a change of provider identity) before it is verified. None when the channel has no such hook."""
    fn = getattr(channels.module(channel), "prepare_token", None)
    if not callable(fn):
        return None
    try:
        r = fn(str(new or ""), old)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}", "code": "invalid_credentials"}
    return r if isinstance(r, dict) else {"ok": False, "code": "invalid_credentials"}
