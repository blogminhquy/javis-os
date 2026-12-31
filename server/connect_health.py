"""Sức khoẻ kết nối - vòng check nền cho trang Ứng dụng.

Mỗi HEALTH_INTERVAL giây, ping từng connection đang bật bằng tools/list qua session
pool (rẻ, không gọi tool thật, không tốn quota dịch vụ). Kết quả giữ IN-MEMORY:
sau restart quét lại sớm (delay ngắn) thay vì persist - trạng thái sống mới có giá trị.

Lỗi được PHÂN LOẠI SANG TIẾNG NGƯỜI ngay tại server (classify_error) để UI chỉ việc
hiển thị, và để nhóm `auth` (hết phiên đăng nhập) kích hoạt nút "Kết nối lại" một chạm.
Bài học vụ 0.9.189: thông điệp lỗi mù mờ làm cả agent lẫn người dùng chẩn đoán sai -
nói thẳng nguyên nhân là một tính năng, không phải trang trí.
"""
import asyncio
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

import key_box
import made_by
import mcp_client
import mcp_store

HEALTH_INTERVAL = 600     # giây giữa hai vòng quét
_STARTUP_DELAY = 25       # chờ server ổn định rồi mới quét vòng đầu
_CHECK_TIMEOUT = 60       # trần một lần ping (stdio spawn nguội trên Windows có thể chậm)

_state: dict = {}         # conn_id -> {ok, kind, message, checked_at, tools}
_task = None
_main_loop = None       # the event loop `start()` ran on; a worker thread hands the owner notice to it (`_send`)

# javis-zalo starts by signing in with the session saved in its folder, and when Zalo turns that session down it says
# nothing about why: the server only stops with "Not logged in. Run: javis-zalo login". Javis can still tell whether a
# session was saved at all, and both cases have one fix, a new QR scan from the card's Reconnect (zalo_login renews the
# connection in place).
ZALO_SIGNED_OUT = ("Zalo đã đăng xuất phiên của tài khoản này (phiên hết hạn, đăng xuất trên điện thoại, hoặc vừa đăng "
                   "nhập Zalo Web/PC ở nơi khác). Bấm Kết nối lại rồi quét mã QR bằng đúng nick này: kết nối và các bot "
                   "đang gắn được giữ nguyên. Máy chạy Javis vừa mất mạng thì bấm Kiểm tra trước.")
ZALO_NO_SESSION = ("Kết nối Zalo này chưa có phiên đăng nhập trên máy chạy Javis (thư mục phiên trống). Bấm Kết nối lại "
                   "rồi quét mã QR: kết nối và các bot đang gắn được giữ nguyên.")

# Bản tiếng Anh của các câu cố định bên dưới. `_state` và `_engines` vẫn GIỮ câu tiếng Việt
# (`javis_connections` của bộ não đọc chúng), chỉ lúc trả ra màn hình (`snapshot`,
# `engines_snapshot`, `check_by_id`) mới chọn theo ngôn ngữ giao diện. Câu có phần động
# (thiếu quyền gì) mang sẵn `message_en` trong bản ghi.
_EN = {
    "Hết phiên đăng nhập - bấm Kết nối lại để đăng nhập lại.":
        "Signed out - click Reconnect to sign in again.",
    "Không khởi động được trình kết nối trên máy chạy Javis.":
        "Could not start the connector on the machine running Javis.",
    "Dịch vụ không phản hồi - có thể do mạng hoặc máy chủ dịch vụ.":
        "The service is not responding - possibly the network or the service's server.",
    "Lỗi không rõ": "Unknown error",
    "Chưa hoàn tất đăng nhập - bấm Kết nối lại để đăng nhập.":
        "Sign-in not completed - click Reconnect to sign in.",
    "Nối được nhưng máy chủ không đưa ra công cụ nào - phiên có thể vừa bị máy chủ xoá. "
    "Bấm Kiểm tra để nối lại.":
        "Connected, but the server offers no tools - the session may have just been dropped "
        "by the server. Click Check to reconnect.",
    "Đang chạy tool nên chưa ping được - không phải lỗi kết nối.":
        "A tool is running so it could not be pinged yet - this is not a connection error.",
    "Không tìm thấy kết nối": "Connection not found",
    "Hết phiên đăng nhập (phát hiện khi chạy).": "Signed out (detected while running).",
    "Chưa đăng nhập Claude Code trên máy này.": "Claude Code is not signed in on this machine.",
    "Không đọc được thông tin đăng nhập Claude Code.": "Could not read the Claude Code sign-in data.",
    "Phiên đăng nhập Claude Code đã hết hạn và không tự làm mới được.":
        "The Claude Code session has expired and could not refresh itself.",
    "Chưa kết nối ChatGPT (OAuth).": "ChatGPT (OAuth) is not connected.",
    "Token dài hạn của Claude đã hết hạn.": "The long-lived Claude token has expired.",
    "Đang khởi động (lần chạy đầu có thể phải tải gói cài đặt) - chưa phải lỗi. Chờ một lát rồi "
    "bấm Kiểm tra.":
        "Still starting (a first run may be downloading its package) - not an error yet. Wait a "
        "moment, then click Check.",
    "Gói cài đặt của trình kết nối bị thiếu file (cài dở). Chờ khoảng hai phút rồi bấm Kiểm tra "
    "để Javis dọn bản hỏng và cài lại.":
        "The connector's installed package is missing files (an interrupted install). Wait about "
        "two minutes, then click Check and Javis removes the broken copy and installs it again.",
    "Bộ nhớ đệm npm của trình kết nối còn danh sách phiên bản cũ. Bấm Kiểm tra để Javis tải "
    "lại danh sách mới.":
        "The connector's npm cache holds an old list of package versions. Click Check and Javis "
        "fetches a fresh one.",
    ZALO_SIGNED_OUT:
        "Zalo signed this account's session out (it ran out, the phone signed it out, or Zalo Web/PC was just signed "
        "in somewhere else). Click Reconnect and scan the QR code with this same account: the connection and the bots "
        "on it stay as they are. If the machine running Javis just lost its network, click Check first.",
    ZALO_NO_SESSION:
        "This Zalo connection has no saved sign-in on the machine running Javis (its session folder is empty). Click "
        "Reconnect and scan the QR code: the connection and the bots on it stay as they are.",
    "Composio từ chối consumer key mà Javis đang dùng. Vào Composio "
    "For You → Connect my agent, lấy key ck_*, nhập vào thẻ Composio "
    "trong Javis rồi bấm Kết nối hoặc Kết nối lại. Kết nối lại riêng "
    "Calendar không thay đổi key này.":
        "Composio rejected the consumer key Javis is using. In Composio go to "
        "For You → Connect my agent, get a ck_* key, enter it on the Composio card "
        "in Javis, then click Connect or Reconnect. Reconnecting only "
        "Calendar does not change this key.",
}


def _hien(rec: dict) -> dict:
    """Bản ghi cho MÀN HÌNH: `message` theo ngôn ngữ giao diện, bỏ trường phụ `message_en`."""
    d = dict(rec)
    d.pop("key_failed", None)          # internal: which key a failed key check was made with
    en = d.pop("message_en", "")
    vi = d.get("message") or ""
    if vi:
        import localefmt
        d["message"] = localefmt.chu(vi, en or _EN.get(vi) or vi)
    if d.get("expires_at"):
        import oauth_expiry
        d["expiry_note"] = oauth_expiry.card_note(d["expires_at"], bool(d.get("expires_soon")))
    return d


# Thứ tự các nhánh CÓ Ý NGHĨA: auth soi trước (chuỗi 401/unauthorized đặc trưng),
# spawn trước net (lỗi spawn stdio hay kèm chữ chung chung như "connection closed").
_AUTH_HINTS = ("unauthorized", "invalid_grant", "oauth session expired",
               "token expired", "invalid token", "invalid_token", "authentication",
               "hết phiên đăng nhập")
_QR_SIGNED_OUT_HINTS = ("not logged in", "logged out", "not signed in", "signed out")
_SPAWN_HINTS = ("filenotfounderror", "no such file", "not recognized", "enoent",
                "spawn", "exited with", "exit code", "notimplementederror")
_BROKEN_INSTALL_HINTS = ("module_not_found", "cannot find module", "err_module_not_found")
_NET_HINTS = ("timeout", "timed out", "getaddrinfo", "connection refused",
              "connecterror", "connectionerror", "ssl", "network", "unreachable",
              "connection closed", "server disconnected")
_NET_STATUS = ("502", "503", "504")


def shown(vi: str) -> str:
    """One of the fixed sentences below in the interface language."""
    import localefmt
    return localefmt.chu(vi, _EN.get(vi) or vi)


def zalo_signed_out(err: str, conn=None) -> str:
    """The sentence for a personal Zalo connection whose javis-zalo stopped because it is not signed in, else ""."""
    c = conn or {}
    if c.get("connector_id") != "zalo" or "not logged in" not in (err or "").lower():
        return ""
    import zalo_login
    return ZALO_SIGNED_OUT if zalo_login.account_ids(zalo_login.conn_home(c)) else ZALO_NO_SESSION


def _has_status(low: str, *codes: str) -> bool:
    """One of these HTTP status codes stands in the error text AS a code, not as digits inside something else.

    The codes used to be plain substrings. An error text often carries a path, and a path can hold any digits: a
    missing binary under `/tmp/jt-24013-x/` read as "401", so "could not start" was shown as "sign-in expired, click
    Reconnect" (found 2026-11-10 through a CI run whose runner pid contained 401; the same happens to a user whose
    install path does). A code counts only when no letter, digit, path separator, dot, dash or underscore touches it:
    "HTTP 401", "(401)", "status_code=401" and "401 Unauthorized" still match."""
    return any(re.search(r"(?<![\w/\\.\-])" + c + r"(?![\w/\\.\-])", low) for c in codes)


def _is_npx(conn) -> bool:
    """The connection runs `npx ...`: only then can Check repair a broken install (npx_cache)."""
    import npx_cache
    c = conn or {}
    return npx_cache.package_specs(c.get("command") or "", c.get("args") or []) is not None


def classify_error(err: str, conn=None) -> tuple[str, str]:
    """Chuỗi lỗi kỹ thuật -> (kind, thông điệp tiếng người).

    kind: auth | install | spawn | net | unknown (check_one adds `starting` for a server still
    in its first download). Nhóm `auth` là nhóm duy nhất UI gắn hành động
    (nút Kết nối lại) nên thà bỏ sót (rơi vào unknown) còn hơn bắt nhầm."""
    low = (err or "").lower()
    if (conn or {}).get("connector_id") == "composio" and (
            _has_status(low, "401") or "bearer token rejected" in low):
        message = ("Composio từ chối consumer key mà Javis đang dùng. Vào Composio "
                   "For You → Connect my agent, lấy key ck_*, nhập vào thẻ Composio "
                   "trong Javis rồi bấm Kết nối hoặc Kết nối lại. Kết nối lại riêng "
                   "Calendar không thay đổi key này.")
        return "auth", message
    zalo = zalo_signed_out(err, conn)
    if zalo:
        return "auth", zalo
    # A QR sign-in connector (a Store pack) whose server stops because its linked session is gone (issue #2711).
    if (conn or {}).get("auth") == "qr" and any(s in low for s in _QR_SIGNED_OUT_HINTS):
        return "auth", "Hết phiên đăng nhập - bấm Kết nối lại để đăng nhập lại."
    if _has_status(low, "401") or any(s in low for s in _AUTH_HINTS):
        return "auth", "Hết phiên đăng nhập - bấm Kết nối lại để đăng nhập lại."
    # Node cannot load a module of the connector's own package: an install that was cut short
    # (see npx_cache). Checked before the generic spawn hints, which would only say "could not
    # start" and send people looking at the wrong thing.
    if any(s in low for s in _BROKEN_INSTALL_HINTS) and _is_npx(conn):
        # "Wait about two minutes": npx_cache leaves a folder touched in the last QUIET_SECONDS
        # alone (it may still be mid-install), so a Check right away would repair nothing.
        return "install", ("Gói cài đặt của trình kết nối bị thiếu file (cài dở). Chờ khoảng hai "
                           "phút rồi bấm Kiểm tra để Javis dọn bản hỏng và cài lại.")
    # npm trusted an old cached package list (`--prefer-offline`) and found no version for a range the package now
    # asks for (#2273). The failed start already made the next one fetch fresh metadata (npx_cache.want_online).
    import npx_cache
    # Only a connection started with `--prefer-offline` gets the fresh start; elsewhere ETARGET means the version is gone.
    if npx_cache.stale_metadata(low) and _is_npx(conn) and "--prefer-offline" in ((conn or {}).get("args") or []):
        return "install", ("Bộ nhớ đệm npm của trình kết nối còn danh sách phiên bản cũ. Bấm Kiểm tra để Javis tải "
                           "lại danh sách mới.")
    if any(s in low for s in _SPAWN_HINTS):
        return "spawn", "Không khởi động được trình kết nối trên máy chạy Javis."
    if _has_status(low, *_NET_STATUS) or any(s in low for s in _NET_HINTS):
        return "net", "Dịch vụ không phản hồi - có thể do mạng hoặc máy chủ dịch vụ."
    return "unknown", (err or "Lỗi không rõ").strip()[:160]


def _oauth_facts(oauth_mcp, conn_id) -> tuple:
    """(signed in, missing scopes) of one OAuth connection. The missing scopes are only asked for when signed in."""
    if not oauth_mcp.status(conn_id).get("connected"):
        return False, []
    return True, list(oauth_mcp.scope_report(conn_id).get("missing") or [])


async def check_one(conn, pool=None) -> dict:
    """Ping MỘT connection, cập nhật _state và trả bản ghi kết quả."""
    pool = pool or mcp_client.pool
    rec = {"ok": False, "kind": "", "message": "", "checked_at": time.time(), "tools": 0}
    # Connection OAuth CHƯA TỪNG có token (đăng nhập bỏ dở giữa chừng) → đỏ với lý do
    # thật, khỏi dial cho tốn công. Soi TRƯỚC nhánh connector ảo: meta-ads-graph/facebook-
    # pages cũng là oauth ảo, chưa đăng nhập mà báo xanh là nói dối.
    if (conn.get("auth") == "oauth"):
        try:
            import oauth_mcp
            # Both calls read the token store: on a worker thread (2026-11-13, see `_loop`).
            connected, missing = await asyncio.to_thread(_oauth_facts, oauth_mcp, conn["id"])
            if not connected:
                rec.update(kind="auth",
                           message="Chưa hoàn tất đăng nhập - bấm Kết nối lại để đăng nhập.")
                _state[conn["id"]] = rec
                return rec
            # A sign-in Javis cannot renew (Meta's ~60-day token): its end date goes on the card, and the owner is
            # reminded in the bell before it runs out (issue #1926 follow-up, oauth_expiry.py).
            import oauth_expiry
            rec.update(await oauth_expiry.review(conn["id"], conn.get("label") or "", oauth_mcp))
            # Đăng nhập rồi nhưng token THIẾU PHẠM VI QUYỀN: tools/list của Google không cần
            # token nên ping bên dưới vẫn xanh, chỉ tool thật mới chết. Không soi ở đây thì
            # trang Ứng dụng nói dối là mọi thứ ổn (vụ Lịch thiếu calendar.events.freebusy).
            if missing:
                rec.update(kind="auth",
                           message="Thiếu quyền: " + ", ".join(oauth_mcp.short_scopes(missing))
                                   + " - bấm Kết nối lại và tick đủ mọi ô quyền. Google không"
                                   " hiện ô tick nào (quyền cũ đã cấp) thì gỡ Javis tại"
                                   " myaccount.google.com/permissions rồi kết nối lại.",
                           message_en="Missing permissions: "
                                      + ", ".join(oauth_mcp.short_scopes(missing))
                                      + " - click Reconnect and tick every permission box. If Google"
                                      " shows no boxes (old permissions already granted), remove Javis at"
                                      " myaccount.google.com/permissions and reconnect.")
                _state[conn["id"]] = rec
                return rec
        except Exception:
            pass
    # Connector ẢO (không URL, không command, không phải internal): tool do plugin phục vụ (vd
    # Meta Ads Graph), không có server nào để dial - coi là sống, khỏi báo đỏ oan.
    #
    # Connector `internal` (Substack, Botcake) có module Python thật để gọi nên KHÔNG đi lối
    # này: nó phải được dial như mọi connector khác, không thì đèn sức khoẻ xanh vĩnh viễn kể
    # cả lúc tool chết hẳn.
    if not mcp_client.co_server_de_dial(conn):
        rec["ok"] = True
        _state[conn["id"]] = rec
        return rec
    spec = mcp_client._conn_spec(conn)
    try:
        spec["headers"].update(await mcp_client._oauth_headers(conn))
        tools = await asyncio.wait_for(pool.list_tools(spec, fresh=True), timeout=_CHECK_TIMEOUT)
        rec.update(ok=True, tools=len(tools))
        # Nối được nhưng hộp công cụ RỖNG thì không được tô xanh. Đèn xanh ghi "Hoạt động
        # bình thường (0 công cụ)" là câu nói dối tai hại nhất trang này: người dùng tin là
        # nguồn ổn nên đi tìm lỗi ở chỗ khác, còn bộ não thì đọc `javis_connections` thấy
        # "ổn" rồi kết luận bừa (vụ 03/09: "POS ổn nhưng không có tool nào" - model quay ra
        # đổ cho brain chưa gắn nguồn). Máy chủ có thật mà không có tool là hỏng, nói thẳng.
        if not tools:
            rec.update(ok=False, kind="empty",
                       message="Nối được nhưng máy chủ không đưa ra công cụ nào - phiên có "
                               "thể vừa bị máy chủ xoá. Bấm Kiểm tra để nối lại.")
        # A real call already turned this key down (see `note_key_check`): listing tools proves nothing about the key on
        # a server that lists them to anyone (Google Maps), so the sweep keeps the red until the key changes or a person
        # runs Test again and it passes.
        prev = _state.get(conn["id"]) or {}
        if rec.get("ok") and prev.get("key_failed") and prev["key_failed"] == _key_sig(conn):
            rec = dict(prev, checked_at=rec["checked_at"])
    except Exception as e:
        # Quá hạn TRONG LÚC phiên đang chạy dở một tool call thật (lên đơn POS, gửi tin): ping
        # chỉ đang xếp hàng chờ khoá chứ nguồn không hề hỏng. Báo đỏ ở đây là trang Ứng dụng nói
        # dối đúng lúc nguồn đang LÀM VIỆC, rồi người dùng đi sửa một thứ không hỏng.
        timed_out = isinstance(e, (asyncio.TimeoutError, TimeoutError))
        ban = timed_out and pool.dang_goi_tool(spec)
        if ban:
            rec.update(ok=True, kind="ban",
                       message="Đang chạy tool nên chưa ping được - không phải lỗi kết nối.")
        elif timed_out and pool.is_starting(spec) and not pool.init_error(spec):
            # Still in its first handshake, often an `npx -y` / `uvx` download. The process is
            # left running (the handshake has its own task), so a later check finds it ready.
            # An earlier handshake of this session that already failed means it is not a first
            # download: that error is reported instead (the branch below).
            rec.update(kind="starting",
                       message="Đang khởi động (lần chạy đầu có thể phải tải gói cài đặt) - chưa "
                               "phải lỗi. Chờ một lát rồi bấm Kiểm tra.")
        elif timed_out and pool.init_error(spec):
            kind, msg = classify_error(key_box.clean(conn, pool.init_error(spec)), conn)
            rec.update(kind=kind, message=msg)
        else:
            kind, msg = classify_error(key_box.clean(conn, f"{type(e).__name__}: {e}"), conn)
            rec.update(kind=kind, message=msg)
    _state[conn["id"]] = rec
    return rec


async def check_by_id(conn_id, pool=None) -> dict:
    """Ép check ngay một connection theo id (nút test trên UI)."""
    conn = next((c for c in await asyncio.to_thread(mcp_store.resolved, False)
                 if c["id"] == conn_id), None)
    if not conn:
        return _hien({"ok": False, "kind": "unknown", "message": "Không tìm thấy kết nối",
                      "checked_at": time.time(), "tools": 0})
    import npx_cache
    npx_cache.start_reset(conn_id)    # a person pressed the test button: no wait left over from failed starts
    return _hien(await check_one(conn, pool))


async def sweep(pool=None) -> int:
    """Quét mọi connection đang bật. Trả số connection đã check."""
    n = 0
    for conn in await asyncio.to_thread(mcp_store.resolved, True):
        if made_by.of(conn) is not None and await asyncio.to_thread(made_by.connection_asleep, conn):
            continue            # its maker no longer runs its brain: not used, so its key is not tried either
        try:
            await check_one(conn, pool)
            n += 1
        except Exception as e:   # lỗi 1 connection không được giết cả vòng
            print(f"[connect health] {conn.get('label')}: {type(e).__name__}: {e}",
                  file=sys.stderr)
    return n


def snapshot() -> dict:
    """Trạng thái hiện có cho GET /connect/health. Connection chưa check thì vắng mặt
    (UI hiểu là 'chưa rõ' - chấm vàng)."""
    return {cid: _hien(rec) for cid, rec in _state.items()}


def forget(conn_id) -> None:
    """Xoá trạng thái khi connection bị xoá (khỏi hiện ma)."""
    _state.pop(conn_id, None)


def restart_after_sign_in(conn_id) -> None:
    """A saved connection was signed in again in place (a QR scan): its running process still holds the old session in
    memory, so it restarts on the new one, and what the last health check said no longer counts.

    A process in the middle of a tool call is closed when the call is over; the next call starts it again."""
    mcp_client.pool.invalidate(conn_id, defer_if_starting=True, defer_if_busy=True)
    import npx_cache
    npx_cache.start_reset(conn_id)    # signed in again: start now, whatever failed before
    forget(conn_id)
    import mcp_hub
    mcp_hub.invalidate_cache()


def _key_sig(conn) -> str:
    """What a key check vouches for: the connection's own address and credentials. Not an OAuth bearer, which is renewed
    every hour; a changed key or address gives a new signature, so an old failure never sticks to a new key."""
    import hashlib
    raw = json.dumps([conn.get("url") or "", conn.get("command") or "", list(conn.get("args") or []),
                      sorted((conn.get("headers") or {}).items()), sorted((conn.get("env") or {}).items()),
                      sorted((conn.get("secrets") or {}).items())], default=str, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


async def note_key_check(conn_id, res) -> dict | None:
    """Record what a real call of the connector's `validate` tool said (`mcp_hub.validate_connection`, run by Test and
    by a manual check). Some servers list their tools to anyone (Google Maps answers tools/list with no key), so the
    ping alone stays green on a wrong key. A failure of that call is kept as the connection's state, flagged with the
    key it was made with, and returned for display. A pass clears an earlier failure. Any other outcome (the server
    could not be reached at all) is left to `check_one`, which tells a network fault from a sign-in one."""
    conn_id = (conn_id or "").strip()
    conn = next((c for c in await asyncio.to_thread(mcp_store.resolved, False) if c["id"] == conn_id), None)
    if not conn:
        return None
    if (res or {}).get("ok"):
        if (_state.get(conn_id) or {}).get("key_failed"):
            _state.pop(conn_id, None)
        return None
    if (res or {}).get("stage") != "validate":
        return None
    msg = key_box.clean(conn, str(res.get("error") or ""))
    rec = {"ok": False, "kind": "auth", "message": msg, "message_en": msg, "checked_at": time.time(),
           "tools": int(res.get("tools") or 0), "key_failed": _key_sig(conn)}
    _state[conn_id] = rec
    return _hien(rec)


# ─────────────── Đèn báo não (engine health) ───────────────
# Não chết thì chính não KHÔNG tự báo được (mọi thông báo thông minh đều đi qua engine),
# nên tín hiệu phải do server tự thắp: (1) probe hạn token định kỳ trong sweep,
# (2) cờ phản ứng khi một lượt chạy engine trả lỗi đăng nhập (flag_engine_auth_error).

_engines: dict = {}       # name -> {ok, message, source, ts, notified}
on_engine_down = None     # main.py gắn: async fn(text) gửi Telegram MỘT lần khi não chuyển chết
# main.py sets it (2026-11-22): fn(token_info) when the long-lived Claude token has TOKEN_REMIND_DAYS or fewer days left.
# Called on every probe in that window; the receiver keeps it to one notice a day.
on_claude_token_soon = None
TOKEN_REMIND_DAYS = 7
# main.py sets it: fn() run on every probe, for checks of their own (the tokens of extra Claude accounts). Never raises.
on_probe = None
# main.py sets it (2026-12-03): fn() -> the provider id a chat turn runs on right now (MAIN, or the first card of the
# usage order that can run when MAIN cannot). The light that counts is that card's, see engines_in_use.
chat_route = None
# main.py sets it (2026-12-03): fn() run on a worker thread before every round's probe, for checks slow enough to spawn
# a CLI. on_probe also runs from request handlers (engine_reconnected), so it must stay quick. Never raises.
on_round = None

# Mẫu lỗi đăng nhập trong OUTPUT một lượt chạy engine (vụ 2026-07-27: Claude CLI hết phiên,
# mọi task trả "Failed to authenticate: OAuth session expired and could not be refreshed").
# Vụ 2026-07-30: Codex CLI trả "Your access token could not be refreshed because your
# refresh token was already used. Please log out and sign in again." Không câu nào khớp
# mẫu cũ, nên đèn không sáng và user chỉ thấy ba bong bóng lỗi khó hiểu liên tiếp - đúng
# thứ tính năng này sinh ra để tránh. Thêm cả ba cách nói của Codex.
_ENGINE_AUTH_PATTERNS = ("failed to authenticate", "oauth session expired",
                         "oauth token has expired", "please run /login",
                         "api key not found", "not logged in", "invalid api key",
                         "could not be refreshed", "refresh token was already used",
                         "log out and sign in again")

# Việc người dùng CẦN LÀM khi một bộ não hỏng. Mọi đường đều dẫn về trang Models: đó là chỗ
# kết nối duy nhất giờ đây, kể cả Claude (trước đây phải mở terminal gõ /login - hướng dẫn đó
# đã sai và từng làm người dùng đi nhầm đường).
ENGINE_FIX = {
    "claude": "Vào trang Models để kết nối lại.",
    "codex": "Vào trang Models để kết nối lại ChatGPT.",
}
ENGINE_FIX_DEFAULT = "Vào trang Models để kết nối và sử dụng Javis."
ENGINE_FIX_EN = {
    "claude": "Go to the Models page to reconnect.",
    "codex": "Go to the Models page to reconnect ChatGPT.",
}
ENGINE_FIX_DEFAULT_EN = "Go to the Models page to connect and use Javis."


_ENGINE_NOTICE_FILE = "engine_down_notified.json"   # in STATE_DIR (0.402.0)
_notice_lock = threading.Lock()


def _engine_notice_path():
    import config
    return Path(config.STATE_DIR) / _ENGINE_NOTICE_FILE


def _engine_notified_saved() -> dict:
    """{engine name: time} of the down notices already sent and not yet followed by a recovery (0.402.0). Kept on disk
    so a restart while an engine is still down does not send the same "Javis is not usable" notice again."""
    try:
        d = json.loads(_engine_notice_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _engine_notified_set(name: str, on: bool) -> None:
    # Under a lock and written whole (2026-11-13): the periodic probe now runs on a worker thread while a chat turn
    # can report an engine on the event loop, and a half-written file read by the other one would send the same
    # "Javis is not usable" notice twice.
    with _notice_lock:
        d = _engine_notified_saved()
        if bool(d.get(name)) == on:
            return
        if on:
            d[name] = time.time()
        else:
            d.pop(name, None)
        try:
            path = _engine_notice_path()
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_text(json.dumps(d), encoding="utf-8")
            os.replace(tmp, path)
        except OSError as e:
            print(f"[engine health] cannot save notice state: {e}", file=sys.stderr)


def looks_like_error_line(text) -> bool:
    """A result short enough to be an error line rather than an answer (0.402.0). A real sign-in failure comes back as
    one short line ("Invalid API key · Please run /login"); an answer that merely mentions those words is longer."""
    t = str(text or "").strip()
    return bool(t) and len(t) <= 300 and t.count("\n") <= 2


def _set_engine(name, ok, message="", source="probe"):
    prev = _engines.get(name) or {}
    rec = {"ok": ok, "message": message, "source": source, "ts": time.time(),
           "notified": bool(prev.get("notified")) or bool(_engine_notified_saved().get(name))}
    if ok:
        rec["notified"] = False   # hồi sinh → lần chết sau lại được báo
        _engine_notified_set(name, False)
    _engines[name] = rec
    if not ok and not rec["notified"] and on_engine_down:
        # Chỉ báo Telegram khi bộ não này ĐANG là Main Model. Đèn của bộ não khác (vd lượt
        # chạy việc nền bằng Claude phát hiện mất đăng nhập trên máy Main Codex) vẫn được
        # ghi lại, nhưng câu "Javis chưa dùng được" là SAI với người dùng đó - việc nền đã
        # tự chạy tiếp bằng bộ não chat (_FallbackChain, 0.43.3).
        try:
            if name not in engines_in_use():
                return
        except Exception:
            pass
        rec["notified"] = True
        _engine_notified_set(name, True)
        try:
            # Nói theo góc NGƯỜI DÙNG: với họ chỉ có một sự thật là chưa dùng được Javis,
            # và một việc phải làm. Tên engine để trong ngoặc cho ai cần đi tra, không đặt
            # lên đầu câu.
            import localefmt
            coro = on_engine_down(localefmt.chu(
                "⚠ Javis chưa dùng được: chưa kết nối được Model AI. "
                + ENGINE_FIX.get(name, ENGINE_FIX_DEFAULT)
                + f" (chi tiết: {name} - {message})",
                "⚠ Javis is not usable yet: no AI model is connected. "
                + ENGINE_FIX_EN.get(name, ENGINE_FIX_DEFAULT_EN)
                + f" (details: {name} - {_EN.get(message) or message})"))
            if asyncio.iscoroutine(coro):
                _send(coro)
        except Exception as e:
            print(f"[engine health] notify lỗi: {e}", file=sys.stderr)


def _send(coro) -> None:
    """Start the owner notice. `_set_engine` runs on the event loop for a chat turn and on a worker thread for the
    periodic probe (`_loop`), and only the loop can start a coroutine: from a thread it is handed to the loop that
    `start()` saw."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        if _main_loop is not None and not _main_loop.is_closed():
            asyncio.run_coroutine_threadsafe(coro, _main_loop)
        else:
            coro.close()
            print("[engine health] notice not sent: no event loop to send it from", file=sys.stderr)
        return
    asyncio.ensure_future(coro)


def flag_engine_auth_error(name, raw) -> bool:
    """Gọi từ engine khi một lượt chạy kết thúc: text khớp mẫu lỗi đăng nhập thì bật đèn đỏ.
    Trả True nếu đã bật (caller khỏi phân tích lại).

    0.402.0: only a short error line counts (`looks_like_error_line`). The engine passes the result of every turn, so
    a normal answer that quoted "not logged in" or "invalid api key" used to light the red light and tell the owner
    that Javis is not usable. The check lives here, not in the engine: `claude_sdk_engine.py` is part of the pinned
    improvement profile (`improvement_claude.PROFILE_SOURCES`)."""
    if not looks_like_error_line(raw):
        return False
    low = (raw or "").lower()
    if not any(p in low for p in _ENGINE_AUTH_PATTERNS):
        return False
    if name == "claude":
        # 2026-11-26: the machine's login ran this turn with the long-lived token as backup (claude_auth.login_first):
        # the token takes the next turns, chat and background alike, so the light stays green.
        try:
            import claude_auth
            if claude_auth.note_login_failed(claim=False):
                print("[engine health] Claude Code's login is gone: the long-lived token takes over", file=sys.stderr)
                return True
        except Exception as e:  # noqa: BLE001 - the light below still tells the owner
            print(f"[engine health] login to token: {type(e).__name__}: {e}", file=sys.stderr)
    _set_engine(name, False, "Hết phiên đăng nhập (phát hiện khi chạy).", "run")
    return True


def engine_run_ok(name) -> None:
    """Một lượt chạy thành công → não sống, tắt đèn (rẻ, chỉ ghi khi đang đỏ)."""
    rec = _engines.get(name)
    if rec and not rec.get("ok"):
        _set_engine(name, True, "", "run")


def _mac_keychain_creds() -> tuple[dict | None, bool]:
    """macOS: Claude Code KHÔNG ghi ~/.claude/.credentials.json mà cất OAuth trong Keychain
    (generic password, service 'Claude Code-credentials'). Đọc CHỈ-ĐỌC qua CLI `security`.
    Trả (creds, known): known=False = KHÔNG XÁC ĐỊNH ĐƯỢC (security bị chặn/treo/JSON hỏng)
    - caller phải coi như não sống, thà bỏ sót còn hơn báo đỏ oan (vụ Mac 0.9.229: banner
    'mất đăng nhập' treo vĩnh viễn dù đã đăng nhập)."""
    import json as _json
    import subprocess
    try:
        import winproc
        r = subprocess.run(
            ["security", "find-generic-password", "-s", "Claude Code-credentials", "-w"],
            capture_output=True, text=True, timeout=5, creationflags=winproc.no_window())
    except Exception:
        return None, False
    if r.returncode != 0:
        # errSecItemNotFound: keychain khẳng định KHÔNG có item → thật sự chưa đăng nhập.
        if "could not be found" in (r.stderr or "").lower():
            return None, True
        return None, False   # bị từ chối quyền / lỗi lạ → không kết luận
    try:
        return _json.loads(r.stdout.strip()), True
    except Exception:
        return None, False


def probe_claude_credentials(path=None) -> tuple[bool, str]:
    """Đọc hạn token Claude CLI (~/.claude/.credentials.json; macOS rơi về Keychain).
    CHỈ ĐỌC - tuyệt đối không tự refresh (tự refresh làm user bị đăng xuất, xem bài học cũ).
    Có refreshToken → CLI tự làm mới được, coi là sống dù access token đã quá hạn."""
    from pathlib import Path
    p = Path(path) if path else Path.home() / ".claude" / ".credentials.json"
    data = None
    try:
        import json as _json
        data = _json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        if sys.platform == "darwin":
            creds, known = _mac_keychain_creds()
            if not known:
                return True, ""   # không xác định được → coi là sống; đèn do lượt chạy thật lo
            if not creds:
                return False, "Chưa đăng nhập Claude Code trên máy này."
            data = creds
        else:
            return False, "Chưa đăng nhập Claude Code trên máy này."
    except Exception:
        return False, "Không đọc được thông tin đăng nhập Claude Code."
    oa = (data or {}).get("claudeAiOauth") or {}
    if not oa:
        return False, "Chưa đăng nhập Claude Code trên máy này."
    if oa.get("refreshToken"):
        return True, ""
    exp = oa.get("expiresAt") or 0
    if exp / 1000 > time.time():
        return True, ""
    return False, "Phiên đăng nhập Claude Code đã hết hạn và không tự làm mới được."


# Provider nào có "phiên đăng nhập CLI" để mà mất. Các provider API (openrouter, openai,
# anthropic-api, gemini) chạy bằng API key: key sai thì lượt chạy báo lỗi ngay tại chỗ,
# không có phiên nào hết hạn ngầm, nên chúng KHÔNG có đèn báo não.
_PROVIDER_ENGINE = {"anthropic-cli": "claude", "openai-oauth": "codex",
                    "grok-cli": "grok-cli"}


def engines_in_use() -> set:
    """Tên đèn của bộ não MAIN MODEL - thứ DUY NHẤT banner 'Chưa kết nối Model AI' nói về.

    Model việc nền KHÔNG soi ở đây nữa (0.47.4). Từ 0.43.3 việc nền có _FallbackChain:
    Claude không sẵn sàng thì nó tự chạy bằng chính bộ não chat - tức 'model việc nền
    chưa đăng nhập' KHÔNG còn nghĩa là 'Javis chưa dùng được'. Trong khi đó banner đọc
    đúng nghĩa đen như vậy, và trong một ngày (27/08) đã hai lần bắt oan máy Main Model
    Codex chỉ vì cấu hình việc nền còn trỏ một model Claude (bản đầu lọc mỗi ca
    'anthropic-cli + model rỗng' của nút Về mặc định - vẫn sót ca chọn hẳn haiku theo
    gợi ý 'model rẻ đỡ hạn mức' của chính UI). Sức khoẻ việc nền có chỗ riêng của nó:
    thẻ Model việc nền ở trang Models.

    2026-12-03: the card a chat turn RUNS on, not the card saved as MAIN (`chat_route`). A machine with OpenRouter
    connected and Claude Code installed but never signed in had Claude Code as MAIN (the app's default): the bar said
    "No AI model connected" and the owner was told Javis was not usable, while every turn ran on OpenRouter. The light
    now means what the bar says: no card can take a chat turn."""
    try:
        import config as _cfg
        m = (_cfg.read_settings().get("model") or {})
    except Exception:
        return {"claude"}
    prov = (m.get("main") or {}).get("provider") or "anthropic-cli"
    if chat_route:
        try:
            prov = chat_route() or prov
        except Exception as e:  # noqa: BLE001 - MAIN then decides, as before
            print(f"[engine health] chat route: {type(e).__name__}: {e}", file=sys.stderr)
    return {_PROVIDER_ENGINE[prov]} if prov in _PROVIDER_ENGINE else set()


def probe_engines() -> None:
    """Probe định kỳ (gọi trong sweep). Chỉ soi bộ não người dùng đang giao việc, và
    XOÁ đèn của bộ não không còn được giao việc nữa.

    Xoá là phần quan trọng: _engines nằm trong RAM và không ai dọn, nên đèn đỏ thắp hồi
    Claude còn là Main Model sẽ treo vĩnh viễn sau khi người dùng đổi sang OpenRouter -
    đúng lỗi khách gặp (banner đỏ 'bộ não claude mất đăng nhập' trên máy chưa từng cài
    Claude). Đèn do lượt chạy bật (source=run) không bị probe đè sang xanh - lỗi lúc
    chạy là bằng chứng mạnh hơn suy đoán từ file token."""
    if on_probe:
        try:
            on_probe()
        except Exception as e:  # noqa: BLE001 - a side check never touches the lights
            print(f"[engine health] probe hook: {type(e).__name__}: {e}", file=sys.stderr)
    live = engines_in_use()
    for name in [n for n in _engines if n not in live]:
        _engines.pop(name, None)
    # Đèn Codex (Main Model là gói ChatGPT): trước 0.47.4 đèn này KHÔNG TỒN TẠI - không
    # probe, và flag_engine_auth_error("codex") không có ai gọi - nên ngắt ChatGPT thật
    # cũng không banner nào báo. Probe rẻ: status() chỉ đọc settings (có token hay không),
    # không gọi mạng, nên không có ca báo đỏ oan vì mạng chập chờn.
    if "codex" in live:
        try:
            import openai_oauth
            ok = bool(openai_oauth.status().get("connected"))
            cur = _engines.get("codex") or {}
            if not (ok and cur.get("source") == "run" and not cur.get("ok")):
                _set_engine("codex", ok,
                            "" if ok else "Chưa kết nối ChatGPT (OAuth).", "probe")
        except Exception:
            pass
    if "claude" not in live:
        return
    # Gói Claude Code chạy bằng API KEY (chọn ở trang Models) thì không có "phiên đăng nhập
    # CLI" nào để mà mất - probe file token lúc này là soi nhầm chỗ, và nó từng làm banner
    # 'chưa kết nối' treo mãi trên máy đã dán key đầy đủ. Key sai thì lượt chạy báo tại chỗ
    # (flag_engine_auth_error có mẫu "invalid api key"), giống mọi provider API khác.
    try:
        import claude_auth
        mode = claude_auth.che_do()
        if mode == claude_auth.API_KEY and claude_auth.api_key():
            ok, msg = True, ""
        elif mode == claude_auth.TOKEN and claude_auth.oauth_token():
            # 2026-11-22: a long-lived token has no login file to read; it is good until its year is up. A token
            # Anthropic refused before then is caught by the run itself (flag_engine_auth_error).
            info = claude_auth.token_info()
            ok = not info.get("expired")
            msg = "" if ok else "Token dài hạn của Claude đã hết hạn."
            # Anthropic ends the token after a year and only a new sign-in makes another: a week before, the owner
            # hears it in the bell, so the bots never stop over it.
            if ok and info.get("expires_at") and int(info.get("days_left", 999)) <= TOKEN_REMIND_DAYS \
                    and on_claude_token_soon:
                try:
                    on_claude_token_soon(info)
                except Exception as e:  # noqa: BLE001 - a missed reminder never touches the light
                    print(f"[engine health] token reminder: {type(e).__name__}: {e}", file=sys.stderr)
        else:
            ok, msg = probe_claude_credentials()
    except Exception:
        ok, msg = probe_claude_credentials()
    cur = _engines.get("claude") or {}
    if ok and cur.get("source") == "run" and not cur.get("ok"):
        return   # đèn đỏ do lượt chạy thật - chờ engine_run_ok tắt, probe không đè
    _set_engine("claude", ok, msg, "probe")


def engine_reconnected(name) -> None:
    """Người dùng vừa đăng nhập lại / đổi cấu hình bộ não này ở trang Models: mọi bằng
    chứng cũ (kể cả đèn đỏ do lượt chạy bật) đã lỗi thời, xoá đi rồi probe lại ngay.

    Không có hàm này thì banner 'chưa kết nối Model AI' treo thêm tới 10 phút sau khi
    người dùng ĐÃ kết nối xong (probe chỉ chạy mỗi HEALTH_INTERVAL), và đèn đỏ
    source=run còn treo vô hạn vì probe không được đè nó."""
    _engines.pop(name, None)
    try:
        probe_engines()
    except Exception as e:
        print(f"[engine health] probe sau kết nối lỗi: {e}", file=sys.stderr)


def engines_snapshot() -> dict:
    """Lọc lại theo bộ não ĐANG dùng ngay lúc hỏi, không chờ vòng quét kế tiếp.

    probe_engines() cũng dọn, nhưng nó chạy mỗi HEALTH_INTERVAL (10 phút): đổi Main Model
    xong mà banner đỏ còn treo thêm 10 phút thì người dùng tưởng đổi không ăn. read_settings
    có cache theo mtime nên lọc ở đây gần như không tốn gì."""
    live = engines_in_use()
    return {n: _hien(r) for n, r in _engines.items() if n in live}


async def _loop():
    await asyncio.sleep(_STARTUP_DELAY)
    first = True
    while True:
        try:
            # 2026-11-13: the probe reads the sign-in files and the notice state, and the rounds below read the
            # connection store, the token store and the smoke state. All of it ran on the event loop, and the
            # first round starts 25 s after a restart, when the disk is busiest: GET /health/loop on the owner's
            # VPS named this module among the five that froze the server. Now on worker threads.
            if on_round:
                try:
                    await asyncio.to_thread(on_round)
                except Exception as e:  # noqa: BLE001 - the probe and the sweep still run
                    print(f"[engine health] round hook: {type(e).__name__}: {e}", file=sys.stderr)
            await asyncio.to_thread(probe_engines)
            # The first round after a restart or an update is the smoke test (it pings every
            # source like a sweep, then retries and reports); the next ones are plain sweeps.
            if first:
                await startup_smoke(await asyncio.to_thread(_app_version))
            else:
                await sweep()
        except Exception as e:
            print(f"[connect health] vòng quét lỗi: {type(e).__name__}: {e}",
                  file=sys.stderr)
        first = False
        await asyncio.sleep(HEALTH_INTERVAL)


def start() -> None:
    """Gọi từ startup của app. Idempotent."""
    global _task, _main_loop
    _main_loop = asyncio.get_running_loop()
    if _task is None or _task.done():
        _task = asyncio.create_task(_loop())


# ─────────────── Smoke test after a restart or an update ───────────────
# The periodic sweep only paints the Apps page, and nobody opens that page right after an
# update. A connector that died at boot then stays broken without a word: 2026-10-13 to 10-16, a
# Google Search Console connector failed on every start for three and a half days.

# async fn(text) for the owner notice. Left None, the notice goes through `on_engine_down`,
# which main.py already wires to the owner's system notice (`_loop_notify`).
on_connections_down = None
_SMOKE_RETRY_AFTER = 30      # seconds before failed or still-starting sources get a second ping
_SMOKE_FILE = "connect_smoke.json"   # in STATE_DIR: what the last notice reported
_smoke: dict = {}


def _smoke_state_path():
    import config
    return Path(config.STATE_DIR) / _SMOKE_FILE


def _last_notified() -> list:
    try:
        return list(json.loads(_smoke_state_path().read_text(encoding="utf-8")).get("notified") or [])
    except (OSError, ValueError, AttributeError):
        return []


def _save_notified(fingerprint: list) -> None:
    try:
        _smoke_state_path().write_text(json.dumps({"notified": fingerprint, "at": time.time()}),
                                       encoding="utf-8")
    except OSError as e:
        print(f"[connect smoke] cannot save state: {e}", file=sys.stderr)


def last_smoke() -> dict:
    """Result of the last startup smoke test ({} before the first one)."""
    return dict(_smoke)


def _app_version() -> str:
    try:
        return (Path(__file__).resolve().parent.parent / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


async def startup_smoke(version: str = "", pool=None, retry_after: float | None = None) -> dict:
    """Ping every enabled connection once after boot, retry the failures once, tell the owner.

    Runs as the first round of the health loop, `_STARTUP_DELAY` after boot, next to the boot
    warm-up. A second ping goes to sources that failed or were still starting: the first ping may
    have found a half-installed npx folder and moved it aside (npx_cache), so the retry is the
    one that sees the fresh install. A source still in its first download gets until the end of
    its handshake budget before that second ping. Only sources that still fail after that are reported, and a
    set of failures already reported after an earlier restart is not reported again (a source
    that stays broken would otherwise send a notice on every restart or crash loop).
    """
    global _smoke
    wait = _SMOKE_RETRY_AFTER if retry_after is None else retry_after
    conns = [c for c in await asyncio.to_thread(mcp_store.resolved, True)
             if mcp_client.co_server_de_dial(c) and not made_by.connection_asleep(c)]
    results = {}
    for conn in conns:
        try:
            results[conn["id"]] = await check_one(conn, pool)
        except Exception as e:      # noqa: BLE001 - one source must not stop the test
            results[conn["id"]] = {"ok": False, "kind": "unknown", "message": f"{type(e).__name__}: {e}"}
    again = [c for c in conns if not results[c["id"]].get("ok")]
    if again:
        await asyncio.sleep(wait)
        p = pool or mcp_client.pool
        budget = mcp_client._env_seconds("JAVIS_MCP_INSTALL_TIMEOUT", mcp_client._INSTALL_TIMEOUT)
        deadline = time.time() + budget
        while time.time() < deadline and any(p.is_starting(mcp_client._conn_spec(c)) for c in again):
            await asyncio.sleep(min(5.0, max(0.1, wait)))
        for conn in again:
            try:
                results[conn["id"]] = await check_one(conn, pool)
            except Exception as e:  # noqa: BLE001
                results[conn["id"]] = {"ok": False, "kind": "unknown", "message": f"{type(e).__name__}: {e}"}
    labels = {c["id"]: c.get("label") or c["id"] for c in conns}
    # 0.402.0: a source still in its first download ("starting") is not broken; it used to be reported as one.
    failed = [{"id": cid, "label": labels[cid], "kind": rec.get("kind") or "",
               "message": rec.get("message") or "", "message_en": rec.get("message_en") or ""}
              for cid, rec in results.items() if not rec.get("ok") and rec.get("kind") != "starting"]
    fingerprint = sorted(f"{f['id']}:{f['kind']}" for f in failed)
    already = fingerprint == await asyncio.to_thread(_last_notified)
    _smoke = {"version": version, "at": time.time(), "checked": len(conns),
              "ok": len(conns) - len(failed), "failed": failed, "notified": False}
    sent = False
    if failed:
        print(f"[connect smoke] {len(failed)}/{len(conns)} connections fail after start: "
              + ", ".join(f"{f['label']} ({f['kind']})" for f in failed)
              + (" (same as the last notice, not sent again)" if already else ""), file=sys.stderr)
        notify = on_connections_down or on_engine_down
        if notify and not already:
            import localefmt
            ban = f" (bản {version})" if version else ""
            ver = f" (version {version})" if version else ""
            vi = "; ".join(f"{f['label']}: {f['message']}" for f in failed[:5])
            en = "; ".join(f"{f['label']}: {f['message_en'] or _EN.get(f['message']) or f['message']}"
                           for f in failed[:5])
            try:
                coro = notify(localefmt.chu(
                    f"⚠ Sau khi Javis khởi động lại{ban}, {len(failed)} kết nối chưa chạy: {vi}. "
                    "Mở trang Ứng dụng và bấm Kiểm tra.",
                    f"⚠ After Javis restarted{ver}, {len(failed)} connection(s) are not working: "
                    f"{en}. Open the Apps page and click Check."))
                if asyncio.iscoroutine(coro):
                    await coro
                sent = True
            except Exception as e:  # noqa: BLE001 - a failed notice must not break the boot
                print(f"[connect smoke] notify failed: {type(e).__name__}: {e}", file=sys.stderr)
    # Remember a failure set only once the owner was actually told (or there is nothing to
    # report): saved while no notifier is wired yet, or after a notice that failed, that set
    # would never be reported on a later restart.
    if sent or not failed:
        await asyncio.to_thread(_save_notified, fingerprint)
    _smoke["notified"] = sent
    return last_smoke()
