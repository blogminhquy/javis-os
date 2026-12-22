"""
web_security.py - Chống CSRF + DNS-rebinding cho web API cục bộ của Javis.

Vì sao cần: dashboard nghe ở localhost:7777. Khi CHƯA đặt mật khẩu (chạy cá nhân trên máy),
một trang web độc bất kỳ trong trình duyệt của user có thể:
  1. fetch/POST tới http://localhost:7777/... → server VẪN xử lý (CORS chỉ chặn ĐỌC kết quả,
     không chặn request chạy) → hành động có side-effect vẫn xảy ra (CSRF-to-localhost).
  2. Trỏ một tên miền của kẻ tấn công về 127.0.0.1 (DNS-rebinding) để lách kiểm tra origin.

Lớp phòng thủ (tách khỏi main.py để test được mà không nạp cả app):
  - Request GHI (POST/PUT/DELETE/PATCH) có Origin CHÉO (khác Host, không thuộc allowlist) → chặn 403.
    Cùng-origin (Origin==Host) và client không-trình-duyệt (không gửi Origin, vd Claude CLI, curl)
    KHÔNG bị ảnh hưởng → 0 rủi ro khoá nhầm.
  - Header Host méo (có "/", "@", "\\", dấu cách...) → chặn 400, LÚC NÀO CŨNG chặn. Host chỉ
    được là host[:port]; thêm một dấu "/" là request.url.path mọc thêm tiền tố và mọi hàng rào
    đọc url.path sẽ thấy sai đường (PYSEC-2026-161, xem host_hop_le).
  - Khi CHƯA có cổng đăng nhập (no-auth): Host phải là localhost / IP / tên miền cấu hình - tên
    miền lạ (dấu hiệu DNS-rebinding) bị chặn. Khi ĐÃ bật auth thì bỏ qua bước Host (tránh khoá nhầm
    deploy sau reverse-proxy tên miền chưa khai) - lúc đó cookie + Origin-check đã đủ.

Allowlist: localhost/127.0.0.1/::1 + tên miền custom (settings.domain.custom) + env JAVIS_ALLOWED_HOSTS.
"""
from __future__ import annotations

import ipaddress
import os
import time

import config as cfgmod
import localefmt

_LOCALHOST = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}
MUTATING = {"POST", "PUT", "DELETE", "PATCH"}

# GET có TÁC DỤNG PHỤ THẬT: /workflows/run chạy workflow FULL QUYỀN, /workflows/resume duyệt
# một node ghi rồi thực thi (không hoàn tác được). Cả hai là SSE nên buộc phải là GET -
# EventSource không POST được.
#
# Vì sao Origin-check ở csrf_decision KHÔNG cứu được nhóm này: điều hướng top-level bằng GET
# (location.href) KHÔNG gửi Origin, trong khi cookie javis_session đặt SameSite=lax thì VẪN đi
# kèm. Nghĩa là một trang lạ chỉ cần đẩy trình duyệt sang URL này là lệnh chạy trên máy nạn
# nhân, kể cả khi đã bật mật khẩu. Slug workflow lại đoán được (bộ mẫu có sẵn
# 'research-and-write'), nên /workflows/run là đường thật sự hở.
#
# Chốt bằng Sec-Fetch-Site: mọi trình duyệt hiện đại đều gửi header này và trang web KHÔNG đặt
# đè được; client không-trình-duyệt (curl, Claude CLI, Codex) không gửi → không khoá nhầm.
SIDE_EFFECT_GET = frozenset({"/workflows/run", "/workflows/resume"})

_cache = {"hosts": None, "ts": 0.0}
_CACHE_TTL = 5.0


def external_base(url_scheme, host, xf_proto="", xf_host="") -> str:
    """Địa chỉ gốc NHƯ NGƯỜI DÙNG THẤY, dùng để dựng OAuth redirect_uri.

    Chạy sau reverse proxy (Traefik/Caddy trên VPS) thì uvicorn thấy http nội bộ trong khi
    trình duyệt đang https - dựng redirect từ request.base_url ra http://... là Meta/Google
    từ chối ("không dùng kết nối bảo mật", vụ Hostinger 2026-07-27). Ưu tiên header
    X-Forwarded-Proto/Host do proxy đặt; thiếu thì rơi về scheme/host của chính request.

    AN TOÀN: giá trị này CHỈ được nhét vào redirect_uri gửi cho nhà cung cấp OAuth - kẻ tự
    đặt header chỉ phá được luồng đăng nhập của CHÍNH request đó, và provider còn đối chiếu
    whitelist redirect của app. TUYỆT ĐỐI không dùng hàm này cho quyết định quyền/địa chỉ
    client (đường _AUTH_LOCAL_EXACT vẫn phải dựa vào request.client.host thật)."""
    scheme = (xf_proto or "").split(",")[0].strip().lower() or (url_scheme or "http")
    h = (xf_host or "").split(",")[0].strip() or (host or "")
    return f"{scheme}://{h}"


def host_only(v) -> str:
    """Bóc hostname (bỏ scheme + path + port). Giữ IPv6 trong ngoặc: '[::1]:7777' → '::1'."""
    v = (v or "").strip().lower()
    if "://" in v:
        v = v.split("://", 1)[1]
    v = v.split("/", 1)[0]
    if v.startswith("["):            # [::1]:7777 hoặc [::1]
        return v[1:].split("]", 1)[0]
    if v.count(":") == 1:            # host:port
        return v.split(":", 1)[0]
    return v                          # bare host / bare IPv6 (hiếm)


def _cong(v, co_scheme: bool) -> str:
    """Port of an Origin ("http://h:p") or a Host header ("h:p"), "" when it is the default for the scheme or absent."""
    v = (v or "").strip().lower()
    scheme = v.split("://", 1)[0] if "://" in v else ""
    hp = v.split("://", 1)[1] if "://" in v else v
    hp = hp.split("/", 1)[0]
    if hp.startswith("["):
        port = hp.split("]", 1)[1].lstrip(":") if "]" in hp else ""
    else:
        port = hp.split(":", 1)[1] if hp.count(":") == 1 else ""
    if co_scheme and ((scheme == "http" and port == "80") or (scheme == "https" and port == "443")):
        return ""
    return port


def _local_khac_cong(origin_header, host_header) -> bool:
    """A loopback page on ANOTHER port than this server (security fix, 2026-11-05 audit).

    The Origin check compared host names only and always trusted localhost, so a page on localhost:3000 (a dev server,
    another app) could POST to localhost:7777 or open /ws/terminal: on a machine with no password nothing else stands in
    the way, and with one the Lax cookie still goes along (a different port is the same site). Same host, same port is
    the dashboard itself; localhost vs 127.0.0.1 on the same port is still this server and stays allowed."""
    oh, h = host_only(origin_header), host_only(host_header)
    if oh not in _LOCALHOST or h not in _LOCALHOST:
        return False
    return _cong(origin_header, True) != _cong(host_header, False)


def _is_ip(h: str) -> bool:
    try:
        ipaddress.ip_address(h)
        return True
    except ValueError:
        return False


def host_kieu_local(h: str) -> bool:
    """Host NHƯ NGƯỜI DÙNG THẤY có vẻ là máy gần họ không: loopback, hoặc IP private/link-local
    (nhà/LAN). Dùng cho cảnh báo connector cần trình duyệt TRÊN MÁY CHẠY JAVIS (vd
    workspace-mcp với callback localhost:8000): domain public thì luồng đăng nhập đó chắc chắn
    đứt, còn LAN thì máy chạy Javis thường là desktop có màn hình nên vẫn đi được.

    CHỈ dùng cho cảnh báo/UX - đây là suy đoán từ header client gửi lên, không phải căn cứ
    cấp quyền (quyết định quyền vẫn phải theo request.client.host thật, xem external_base)."""
    h = host_only(h)
    if h in _LOCALHOST or h.endswith(".local"):
        return True
    try:
        ip = ipaddress.ip_address(h)
        return ip.is_private or ip.is_loopback or ip.is_link_local
    except ValueError:
        return False


def _compute_hosts() -> set:
    hosts = set(_LOCALHOST)
    try:
        dom = ((cfgmod.read_settings().get("domain") or {}).get("custom") or "").strip().lower()
        dom = host_only(dom)
        if dom:
            hosts.add(dom)
    except Exception:
        pass
    for h in (os.getenv("JAVIS_ALLOWED_HOSTS", "") or "").split(","):
        h = host_only(h)
        if h:
            hosts.add(h)
    return hosts


def allowed_web_hosts(_now=None) -> set:
    """Allowlist hostname (cache ngắn để khỏi đọc settings mỗi request)."""
    now = _now if _now is not None else time.time()
    if _cache["hosts"] is None or (now - _cache["ts"]) > _CACHE_TTL:
        _cache["hosts"] = _compute_hosts()
        _cache["ts"] = now
    return _cache["hosts"]


def invalidate():
    _cache["hosts"] = None


def started_elsewhere(sec_fetch_site) -> bool:
    """True when another page started this request: Sec-Fetch-Site "cross-site" or "same-site" (any other value but
    "none" and "same-origin"). Missing is a client that is not a browser (curl, a CLI), "none" a typed address or a
    bookmark. For a templated route with a side effect (view_as.py) that `navigation_decision` cannot list by path."""
    return (sec_fetch_site or "").strip().lower() not in ("", "none", "same-origin")


def navigation_decision(path: str, sec_fetch_site, sec_fetch_dest=None):
    """Chặn GET có tác dụng phụ khi bị TRANG KHÁC kích hoạt. Hàm THUẦN - dễ test.

    Cho qua khi Sec-Fetch-Site là:
      - thiếu hẳn  → client không-trình-duyệt (curl, Claude CLI, Codex, plugin in-process)
      - 'none'     → user tự gõ URL / mở bookmark, tức là chính chủ chủ động
      - 'same-origin' → chính dashboard gọi (studio.js dùng URL tương đối)
    Chặn 'cross-site' và 'same-site': cả hai đều nghĩa là một trang khác khởi xướng.

    2026-12-22: a link or a picture INSIDE the dashboard is 'same-origin' too, and its address can come from text the
    owner only reads (a note, a customer's message). The dashboard starts these routes from its own code (EventSource),
    which sends Sec-Fetch-Dest 'empty'; 'same-origin' with any other destination is refused. Header missing: let through,
    as above.

    Đánh đổi đã biết: trình duyệt quá cũ không gửi Sec-Fetch-Site sẽ lọt. Chấp nhận, vì siết
    hơn nữa (bắt buộc phải có header) sẽ khoá luôn curl/CLI - thứ mà cả hệ đang dựa vào.
    """
    if path not in SIDE_EFFECT_GET:
        return None
    site, dest = (str(x or "").strip().lower() for x in (sec_fetch_site, sec_fetch_dest))
    if not started_elsewhere(site) and not (site == "same-origin" and dest not in ("", "empty")):
        return None
    return 403, localefmt.chu("lệnh có tác dụng phụ chỉ chạy được từ chính dashboard",
                              "commands with side effects can only run from the dashboard itself")


# Ký tự KHÔNG bao giờ hợp lệ trong header Host (RFC 9110: chỉ host[:port]). Có mặt một cái
# là request được dựng bằng tay để bẻ khoá, không phải trình duyệt hay proxy thật.
_HOST_KY_TU_CAM = ("/", "\\", "@", " ", "\t", "?", "#")


def host_hop_le(host_header) -> bool:
    """Header Host có đúng hình dạng host[:port] không.

    Vì sao cần: Starlette dựng request.url bằng cách nối header Host vào giữa scheme và
    path, nên một dấu "/" trong Host làm url.path mọc thêm tiền tố (PYSEC-2026-161). Chỗ
    quyết định quyền đã chuyển sang scope["path"] (xem duong_dan_router trong main.py) nên
    lỗ đã bịt ở gốc; hàm này là LỚP HAI, chặn luôn cái Host méo để nó không lọt vào log,
    vào redirect_uri của OAuth, hay vào một đoạn code nào viết sau này lại đọc url.path."""
    return not any(c in (host_header or "") for c in _HOST_KY_TU_CAM)


def ws_decision(host_header: str, origin_header, gate_active: bool):
    """Same idea as `csrf_decision`, for a WebSocket handshake. None = let it through.

    The HTTP middleware never sees WebSockets (Starlette's `@app.middleware("http")` only wraps
    http scopes), and the WebSocket routes only check a session when a password is set. On a
    default install (127.0.0.1, no password) any web page could open `/ws/terminal` or `/ws`
    from the user's own browser. A browser always sends Origin on a WebSocket, and a page cannot
    forge it, so a cross-origin Origin is refused in EVERY gate state (unlike HTTP, there is no
    "not mutating" exception: opening the socket is the action). No Origin = not a browser, so
    not a page acting through the user: let it through, as for HTTP. The DNS-rebinding Host
    check applies exactly as for HTTP."""
    if not host_hop_le(host_header):
        return 400, "invalid host header"
    host = host_only(host_header)
    allowed = None
    if origin_header:
        oh = host_only(origin_header)
        if _local_khac_cong(origin_header, host_header):
            return 403, "cross-origin websocket blocked"
        if not oh or oh != host:
            allowed = allowed_web_hosts()
            if not oh or oh not in allowed:
                return 403, "cross-origin websocket blocked"
    if not gate_active and host and not _is_ip(host):
        if allowed is None:
            allowed = allowed_web_hosts()
        if host not in allowed:
            return 403, "host not allowed"
    return None


class WebSocketGuard:
    """ASGI middleware applying `ws_decision` to every WebSocket before any route sees it,
    including routes added later. `gate_active` is a callable read per connection."""

    def __init__(self, app, gate_active, network_request=None, permit=None):
        self.network_request = network_request
        # permit(connection) -> bool: the last word on a handshake that passed the rules below (which account may
        # open which socket). An error counts as a refusal.
        self.permit = permit
        self.app = app
        self.gate_active = gate_active

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "websocket":
            headers = {k.decode("latin-1").lower(): v.decode("latin-1")
                       for k, v in scope.get("headers") or []}
            try:
                gate = bool(self.gate_active())
            except Exception:      # noqa: BLE001 - unknown gate state: treat as open, the stricter case
                gate = False
            # In passwordless mode only a local connection may reach any dashboard socket.
            # With a password, routes enforce the normal session checks.
            if not gate and self.network_request:
                from starlette.requests import HTTPConnection
                if self.network_request(HTTPConnection(scope)):
                    await send({"type": "websocket.close", "code": 1008})
                    return
            if ws_decision(headers.get("host", ""), headers.get("origin"), gate):
                # Closing before accept makes the server answer the handshake with HTTP 403.
                await send({"type": "websocket.close", "code": 1008})
                return
            if self.permit:
                from starlette.requests import HTTPConnection
                try:
                    ok = bool(self.permit(HTTPConnection(scope)))
                except Exception:      # noqa: BLE001 - cannot tell who this is: refuse
                    ok = False
                if not ok:
                    await send({"type": "websocket.close", "code": 1008})
                    return
        await self.app(scope, receive, send)


def csrf_decision(method: str, host_header: str, origin_header, gate_active: bool):
    """Trả None nếu CHO QUA, hoặc (status_code, message) nếu CHẶN. Hàm THUẦN - dễ test."""
    if not host_hop_le(host_header):
        return 400, localefmt.chu("host header không hợp lệ", "invalid host header")
    host = host_only(host_header)
    allowed = None
    # 1) CSRF: ghi + có Origin chéo (khác host, ngoài allowlist) → chặn.
    if method.upper() in MUTATING and origin_header:
        oh = host_only(origin_header)
        if _local_khac_cong(origin_header, host_header):
            return 403, localefmt.chu("cross-origin request bị chặn", "cross-origin request blocked")
        if oh != host:
            allowed = allowed_web_hosts()
            if oh not in allowed:
                return 403, localefmt.chu("cross-origin request bị chặn", "cross-origin request blocked")
    # 2) DNS-rebinding: chỉ siết Host khi CHƯA có cổng đăng nhập (trường hợp hở thật sự).
    if not gate_active and host:
        if not _is_ip(host):
            if allowed is None:
                allowed = allowed_web_hosts()
            if host not in allowed:
                return 403, localefmt.chu("host không được phép", "host not allowed")
    return None
