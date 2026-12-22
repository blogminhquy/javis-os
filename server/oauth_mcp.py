"""
OAuth 2.1 cho remote MCP server (chuẩn MCP Authorization) - Javis TỰ giữ token,
mọi engine dùng chung, KHÔNG cần mở terminal gõ /mcp như trước.
Luồng: discovery (RFC 9728 / .well-known) → DCR (RFC 7591, nếu server hỗ trợ)
→ authorize PKCE S256 → callback → token → tự refresh.

Store: STATE_DIR/.oauth_mcp.json - token mã hoá qua secrets_store.
Không import mcp_client/mcp_hub (tránh vòng import).
"""
import asyncio
import base64
import hashlib
import ipaddress
import json
import os
import re
import secrets as _secrets
import sys
import time
import urllib.parse

import httpx

import mcp_store
import localefmt
import secrets_store
from config import STATE_DIR

_STORE_PATH = STATE_DIR / ".oauth_mcp.json"
_pending = {}    # state -> {conn_id, verifier, token_endpoint, client_id, redirect_uri, ts}
_PENDING_TTL = 600


def _load():
    try:
        if _STORE_PATH.exists():
            return json.loads(_STORE_PATH.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {}


def _save(d):
    _STORE_PATH.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def _conn(conn_id):
    return next((c for c in mcp_store.resolved(enabled_only=False) if c["id"] == conn_id), None)


# ─────────────────────── Scope đã được cấp (chống "xanh mà thiếu quyền") ───────────────────────
# Vì sao tồn tại: Google cấp token theo TỪNG scope, và mỗi tool của server MCP chỉ nhận một
# danh sách scope nhất định. Token thiếu một scope vẫn đăng nhập xanh, tools/list vẫn chạy,
# validate cũng có thể xanh (list_calendars chỉ cần scope danh sách lịch) - nhưng đúng tool cần
# scope đó thì Google trả ACCESS_TOKEN_SCOPE_INSUFFICIENT. Trước đây Javis không lưu scope thật
# nên không phân biệt nổi "chưa đăng nhập" với "đăng nhập rồi mà thiếu quyền", và người dùng xoá
# đi cài lại mãi vẫn dính vì bản thân danh sách scope Javis xin mới là chỗ sai.
_SCOPE_ALIAS = {   # xin bằng tên ngắn, Google trả về dạng URL đầy đủ
    "email": "https://www.googleapis.com/auth/userinfo.email",
    "profile": "https://www.googleapis.com/auth/userinfo.profile",
}
_IDENTITY_SCOPES = {"openid", "https://www.googleapis.com/auth/userinfo.email",
                    "https://www.googleapis.com/auth/userinfo.profile"}


def _norm_scope(s):
    s = (s or "").strip()
    return _SCOPE_ALIAS.get(s, s)


def required_scopes(conn_id):
    """Scope catalog đang xin cho connection này (đã chuẩn hoá tên)."""
    conn = _conn(conn_id) or {}
    auth = (conn.get("connector") or {}).get("auth") or {}
    return [_norm_scope(s) for s in (auth.get("scopes") or []) if str(s).strip()]


def granted_scopes(conn_id):
    """Scope nhà cung cấp THẬT SỰ cấp, đọc từ token response. [] nghĩa là CHƯA BIẾT
    (token lưu trước bản này, hoặc nhà cung cấp không trả trường scope - vd Meta)."""
    ent = _load().get(conn_id) or {}
    return [_norm_scope(s) for s in str(ent.get("scopes") or "").split() if s.strip()]


def scope_report(conn_id):
    """{known, granted, required, missing}. missing = scope catalog xin mà token không có.
    known=False → missing RỖNG: không biết thì không đoán bừa là thiếu (thà bỏ sót còn hơn
    bắt user đăng nhập lại vô cớ). Scope định danh (openid/email) không tính vào missing vì
    chúng chỉ để lấy tên tài khoản, không tool nào chết vì thiếu chúng."""
    granted = granted_scopes(conn_id)
    required = required_scopes(conn_id)
    if not granted:
        return {"known": False, "granted": [], "required": required, "missing": []}
    have = set(granted)
    return {"known": True, "granted": granted, "required": required,
            "missing": [s for s in required if s not in have and s not in _IDENTITY_SCOPES]}


def short_scopes(scopes):
    """Rút gọn scope cho thông báo người đọc: bỏ tiền tố googleapis dài ngoằng."""
    return [str(s).replace("https://www.googleapis.com/auth/", "") for s in (scopes or [])]


# ─────────────────────── Facebook / Meta (BYO app → Graph API) ───────────────────────
# Meta KHÁC OAuth chuẩn: (1) đổi code→token bằng GET (không grant_type), client_secret BẮT BUỘC,
# KHÔNG PKCE ở luồng classic; (2) KHÔNG cấp refresh_token - token dài hạn ~60 ngày lấy bằng
# grant_type=fb_exchange_token; (3) miễn HTTP chỉ cho host 'localhost' (không phải 127.0.0.1).
def _meta_localhost(uri):
    """Ép host redirect về 'localhost' (Meta chỉ miễn HTTP cho localhost, chặn 127.0.0.1)."""
    return (uri or "").replace("://127.0.0.1", "://localhost")


def _meta_token_error(tk, redirect_uri=""):
    e = (tk or {}).get("error") or {}
    msg = e.get("message") or (json.dumps(tk, ensure_ascii=False)[:200] if tk
                               else localefmt.chu("không rõ", "unknown"))
    rd = redirect_uri or "http://localhost:7777/connect/oauth/callback"
    return localefmt.chu(
        f"Facebook từ chối: {msg}. Kiểm tra: (1) 'Valid OAuth Redirect URIs' trong app khớp CHÍNH XÁC "
        f"{rd} (dùng 'localhost' KHÔNG phải 127.0.0.1); (2) App đang ở Development Mode và bạn là "
        f"Admin/Developer/Tester của app; (3) App ID + App Secret dán đúng.",
        f"Facebook refused: {msg}. Check: (1) 'Valid OAuth Redirect URIs' in the app matches EXACTLY "
        f"{rd} (use 'localhost', NOT 127.0.0.1); (2) the app is in Development Mode and you are an "
        f"Admin/Developer/Tester of the app; (3) the App ID + App Secret are pasted correctly.")


async def _meta_longlive_detail(token_endpoint, client_id, client_secret, token):
    """Short-lived token (~1-2 h) to a long-lived one (~60 days) via fb_exchange_token.
    Returns (token dict, "") or (None, Meta's reason) so a failed exchange can be shown, not hidden (#1926)."""
    if not (token_endpoint and client_id and client_secret and token):
        return None, localefmt.chu("thiếu App ID, App secret hoặc mã", "App ID, App secret or token missing")
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            r = await client.get(token_endpoint, params={
                "grant_type": "fb_exchange_token", "client_id": client_id,
                "client_secret": client_secret, "fb_exchange_token": token})
        d = r.json()
        if isinstance(d, dict) and d.get("access_token"):
            return d, ""
        e = (d or {}).get("error") if isinstance(d, dict) else None
        reason = (e or {}).get("message") if isinstance(e, dict) else ""
        return None, str(reason or json.dumps(d, ensure_ascii=False)[:200])
    except Exception as e:
        print(f"[oauth meta longlive] {e}", file=sys.stderr)
        return None, f"{type(e).__name__}: {e}"


async def _meta_longlive(token_endpoint, client_id, client_secret, token):
    """Same exchange, token dict or None (the silent renewal in `_refresh`)."""
    d, _ = await _meta_longlive_detail(token_endpoint, client_id, client_secret, token)
    return d


def _prm_candidates(url):
    """RFC 9728 well-known URIs of a protected resource: the path-inserted one first, then the root one."""
    p = urllib.parse.urlparse(url)
    if p.scheme not in ("http", "https") or not p.netloc:
        return []
    origin = f"{p.scheme}://{p.netloc}"
    path = p.path.rstrip("/")
    return ([origin + "/.well-known/oauth-protected-resource" + path] if path else []) + \
        [origin + "/.well-known/oauth-protected-resource"]


async def _protected_resource(client, metadata_url, **get_kw):
    """(issuer, scopes_supported, resource) from protected resource metadata, or None when there is none. The issuer is
    "" when the metadata names no authorization server. `get_kw` goes to the request (the cross-host hint passes
    follow_redirects=False)."""
    r = await client.get(metadata_url, **get_kw)
    if r.status_code != 200:
        return None
    rm = r.json()
    if not isinstance(rm, dict):
        return None
    servers = rm.get("authorization_servers") or []
    prm_scopes = [str(x) for x in (rm.get("scopes_supported") or []) if str(x).strip()]
    # #939: the canonical resource identifier (RFC 9728) can differ from the transport URL
    # (Spacemail: server https://mcp.spacemail.com/mcp, resource https://mcp.spacemail.com/).
    return (str(servers[0]) if servers else ""), prm_scopes, str(rm.get("resource") or "").strip()


_RESOLVE_TIMEOUT = 10                              # seconds for the address lookup of a cross-host hint
_NAT64 = ipaddress.ip_network("64:ff9b::/96")      # NAT64 well-known prefix: the last 32 bits are an IPv4 address
_DEFAULT_PORTS = {"https": 443, "http": 80}


async def _resolve(host):
    """Addresses `host` resolves to (a seam for tests)."""
    infos = await asyncio.get_running_loop().getaddrinfo(host, 443)
    return {str(i[4][0]) for i in infos}


def _is_public_address(addr):
    """True for a global unicast address. A NAT64 address is judged by the IPv4 address it carries."""
    ip = ipaddress.ip_address(str(addr).split("%", 1)[0])
    if ip.version == 6 and ip in _NAT64:
        ip = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
    return ip.is_global


async def _public_https_url(url):
    """True when `url` is https on the default port, names an ASCII DNS host (no IP literal, no userinfo) and every
    address the host resolves to is public. Guards the fetch of a `resource_metadata` hint on another host (#1343).
    https rules out the plain-http metadata and loopback services an SSRF goes for, and the certificate is checked
    against the name in the hint; the address check covers an internal host with a real certificate. The issuer
    metadata `_discover` fetches next is not checked here (that request predates this change)."""
    try:
        p = urllib.parse.urlsplit(str(url or ""))
        host = p.hostname or ""
        if p.scheme != "https" or not host or not host.isascii() or p.username is not None or p.password is not None:
            return False
        if p.port not in (None, 443):
            return False
        try:
            ipaddress.ip_address(host)
            return False
        except ValueError:
            pass
        addrs = await asyncio.wait_for(_resolve(host), _RESOLVE_TIMEOUT)
        return bool(addrs) and all(_is_public_address(a) for a in addrs)
    except Exception:
        return False


def _same_origin(a, b):
    """Scheme, host and port of two URLs match, default ports filled in."""
    try:
        x, y = urllib.parse.urlsplit(str(a or "")), urllib.parse.urlsplit(str(b or ""))
        return (bool(x.scheme) and x.scheme == y.scheme and bool(x.hostname) and x.hostname == y.hostname
                and (x.port or _DEFAULT_PORTS.get(x.scheme)) == (y.port or _DEFAULT_PORTS.get(y.scheme)))
    except ValueError:
        return False


def _same_resource(a, b):
    """RFC 9728 section 3.3: metadata reached through a `resource_metadata` hint is used only when its `resource` is the
    URL the client called. Scheme and host compare case-insensitively, one trailing slash is ignored, path parameters
    and query must match, the fragment is ignored."""
    try:
        x, y = urllib.parse.urlsplit(str(a or "").strip()), urllib.parse.urlsplit(str(b or "").strip())
    except ValueError:
        return False
    if not (x.scheme and x.netloc and y.scheme and y.netloc):
        return False

    def bare(path):
        return path[:-1] if path.endswith("/") else path
    return ((x.scheme.lower(), x.netloc.lower(), bare(x.path), x.query)
            == (y.scheme.lower(), y.netloc.lower(), bare(y.path), y.query))


def usable_endpoint(endpoint, mcp_url) -> bool:
    """An address from OAuth metadata that Javis may open in the owner's browser or send the grant to: https with a host.
    Plain http only when the endpoint is on this machine or the MCP url itself is plain http (a LAN server the owner
    typed that way). The metadata comes from the MCP server, so any other scheme (`javascript:`, `data:`, `file:`) is
    refused here: the dashboard would open it (2026-12-22)."""
    try:
        e = urllib.parse.urlsplit(str(endpoint or "").strip())
        if not e.hostname or e.scheme not in ("http", "https"):
            return False
        return (e.scheme == "https" or is_loopback(endpoint)
                or urllib.parse.urlsplit(str(mcp_url or "")).scheme == "http")
    except ValueError:
        return False


async def _discover(url):
    """Tìm authorization server metadata cho 1 MCP url. Trả dict metadata hoặc None."""
    async with httpx.AsyncClient(timeout=20, follow_redirects=True) as client:
        issuer = None
        www_scope, prm_scopes, prm_resource = "", [], ""
        try:
            r = await client.post(url, json={"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                             "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                                                        "clientInfo": {"name": "javis-os", "version": "1.0"}}},
                                  headers={"Accept": "application/json, text/event-stream"})
            www = r.headers.get("www-authenticate") or ""
            m = None
            for part in www.split(","):
                if "resource_metadata" in part:
                    m = part.split("=", 1)[-1].strip().strip('"')
            # scope="..." trong WWW-Authenticate: phạm vi máy chủ MCP nói nó CẦN (chuẩn MCP, ưu tiên số một).
            ms = re.search(r'scope="([^"]*)"', www)
            if ms:
                www_scope = ms.group(1).strip()
            # SSRF: a metadata URL the server hands back is fetched as is only on the MCP url's own host. A hint on
            # another host is fetched only under the guards of the branch below (#1343).
            if m:
                mp = urllib.parse.urlparse(m)
                up = urllib.parse.urlparse(url)
                if mp.scheme in ("http", "https") and mp.netloc == up.netloc:
                    prm = await _protected_resource(client, m)
                    if prm:
                        issuer, prm_scopes, prm_resource = prm
                        issuer = issuer or None
                elif (up.scheme == "https" and _same_origin(getattr(r, "url", ""), url)
                      and await _public_https_url(m)):
                    # #1343: the hint may name another host. impact.com serves MCP on mcp.impact.com and its metadata
                    # on app.impact.com, so every candidate on the MCP host is a 404 and the card said there was no
                    # OAuth. RFC 9728 allows this and makes the `resource` value the check: the metadata is used only
                    # when it names the URL called. The 401 must come from the URL the owner typed (a redirect to
                    # another host does not get to pick the sign-in server), and the hint is fetched without
                    # redirects, so it cannot bounce to a host never checked.
                    prm = await _protected_resource(client, m, follow_redirects=False)
                    if prm and _same_resource(prm[2], url):
                        issuer, prm_scopes, prm_resource = prm
                        issuer = issuer or None
        except Exception:
            pass
        if not issuer:
            # No `resource_metadata` hint (CapCut answers `initialize` with 200 and no WWW-Authenticate), or the hint
            # failed: probe the RFC 9728 well-known URIs, as the MCP auth spec (2025-06-18) tells clients to (#1217).
            # Built from the MCP url itself, so the request stays on the origin the owner typed in (same SSRF rule).
            for cand in _prm_candidates(url):
                try:
                    prm = await _protected_resource(client, cand)
                except Exception:
                    continue
                if prm and prm[0]:
                    issuer, prm_scopes, prm_resource = prm
                    break
        def _wk(base):
            """Ứng viên .well-known cho 1 issuer/URL. Issuer CÓ PATH (vd Meta
            https://mcp.facebook.com/ads) thì RFC 8414 đặt metadata dạng CHÈN GIỮA
            host và path (/.well-known/oauth-authorization-server/ads) - thử trước;
            giữ dạng NỐI ĐUÔI làm fallback vì một số server đặt kiểu đó."""
            b = urllib.parse.urlparse(base)
            o = f"{b.scheme}://{b.netloc}"
            path = b.path.rstrip("/")
            if not path:
                return [o + "/.well-known/oauth-authorization-server",
                        o + "/.well-known/openid-configuration"]
            return [o + "/.well-known/oauth-authorization-server" + path,
                    o + "/.well-known/openid-configuration" + path,
                    o + path + "/.well-known/oauth-authorization-server",
                    o + path + "/.well-known/openid-configuration"]

        candidates = []
        if issuer:
            candidates += _wk(issuer)
        p = urllib.parse.urlparse(url)
        origin = f"{p.scheme}://{p.netloc}"
        candidates += _wk(url)          # metadata treo theo path của chính MCP url (không issuer)
        candidates += [origin + "/.well-known/oauth-authorization-server",
                       origin + "/.well-known/openid-configuration"]
        seen = set()
        candidates = [c for c in candidates if not (c in seen or seen.add(c))]
        for c in candidates:
            try:
                r = await client.get(c)
                if r.status_code == 200:
                    md = r.json()
                    if (usable_endpoint(md.get("authorization_endpoint"), url)
                            and usable_endpoint(md.get("token_endpoint"), url)):
                        if not usable_endpoint(md.get("registration_endpoint"), url):
                            md.pop("registration_endpoint", None)
                        md["_www_scope"], md["_prm_scopes"] = www_scope, prm_scopes
                        md["_prm_resource"] = prm_resource
                        return md
            except Exception:
                continue
    return None


# Chọn phạm vi (scope) cho nhánh DISCOVERY (0.175.1). Trước đây Javis xin NGUYÊN danh sách `scopes_supported` của máy chủ
# đăng nhập, tức mọi phạm vi máy đó BIẾT, không phải phạm vi ứng dụng được phép xin. Higgsfield đăng nhập qua Clerk: danh sách
# có `private_metadata`, ứng dụng tự đăng ký (DCR) không được xin, Clerk trả invalid_scope và không kết nối được (chủ repo
# 16/10/2026). Thứ tự theo chuẩn MCP: scope trong WWW-Authenticate của máy chủ MCP, rồi `scopes_supported` của protected
# resource metadata (RFC 9728), cuối cùng mới tới danh sách của máy chủ đăng nhập. Phạm vi nhà cung cấp đã từ chối một lần
# (`blocked_scopes`, ghi lúc nhận invalid_scope) bị bỏ ở mọi nguồn; `scope_omit` = không gửi scope nào.
# #1343: a connection set to read-only (`perm` "readonly") does not ask for the write scope the menu offers (impact.com:
# `mcp:read`, `mcp:write`), so the provider itself refuses writes; the hub's tool-name check stays the main guard.
# Two rules drop a scope at read-only, and only when a scope other than a sign-in one (openid, profile, email,
# offline_access) is left, so a server whose only working scope is a write one still signs in:
#   1. its last segment is a write verb (`write`, `trade`, `manage`, `admin`, `delete`, `send`, `publish`, `transfer`,
#      `withdraw`). Telegram Wallet's MCP offers `perps.trade` next to `perps.readonly`; ending in "write" alone let the
#      trading scope through on a read-only connection.
#   2. it shares a prefix with a read-marked scope (`perps.readonly` next to `perps.execute`): the provider named the
#      read flavour of that family, so the other members are its write side.
# Scopes outside both rules (`repo`, `Mail.ReadWrite`, `rewrite_rules`) are kept: guessing wrong would break a tool.
# Raising the connection above read-only later needs a new sign-in for the write scope; nothing flags that yet.
_WRITE_SCOPE = re.compile(
    r"(?:^|[:._/])(?:write|trade|trading|manage|admin|delete|send|publish|transfer|withdraw)$", re.IGNORECASE)
_READ_SCOPE = re.compile(r"(?:^|[:._/])(?:read|readonly|read_only|read-only)$", re.IGNORECASE)
_SCOPE_TAIL = re.compile(r"[:._/][^:._/]*$")
_SIGN_IN_SCOPES = {"openid", "profile", "email", "offline_access"}   # sign-in only, no tool works with these alone


def _scope_family(scope):
    """`perps.readonly` -> `perps`; a scope with no separator has no family."""
    return _SCOPE_TAIL.sub("", scope) if _SCOPE_TAIL.search(scope) else ""


def _pick_scopes(md, ent, perm=None):
    ent = ent or {}
    if ent.get("scope_omit"):
        return []
    blocked = {str(x) for x in (ent.get("blocked_scopes") or [])}
    for source in (str(md.get("_www_scope") or "").split(), md.get("_prm_scopes") or [], md.get("scopes_supported") or []):
        if source:
            picked = [str(x) for x in source if str(x).strip() and str(x) not in blocked]
            if perm == "readonly":
                read_families = {_scope_family(x) for x in picked if _READ_SCOPE.search(x)} - {""}
                read_only = [x for x in picked if not _WRITE_SCOPE.search(x)
                             and (_READ_SCOPE.search(x) or x.lower() in _SIGN_IN_SCOPES
                                  or _scope_family(x) not in read_families)]
                if any(x.lower() not in _SIGN_IN_SCOPES for x in read_only):
                    return read_only
            return picked
    return []


def canonical_resource(url, prm_resource=""):
    """RFC 8707 `resource` for an MCP server (#939).

    The official MCP SDK sends the `resource` its protected-resource metadata (RFC 9728) declares, not the transport URL.
    Spacemail serves https://mcp.spacemail.com/mcp but declares https://mcp.spacemail.com/, and its authorization server
    answers invalid_target to the transport URL. The declared value is used only when it covers the MCP URL the owner
    entered, the same check the SDK makes (same scheme and host, the URL's path under the declared path); anything else
    falls back to the URL itself, so a server cannot point the grant at another site."""
    url = str(url or "")
    prm_resource = str(prm_resource or "").strip()
    if not prm_resource:
        return url
    try:
        a, r = urllib.parse.urlparse(url), urllib.parse.urlparse(prm_resource)
    except Exception:
        return url
    if r.scheme not in ("http", "https") or r.scheme != a.scheme or r.netloc.lower() != a.netloc.lower():
        return url
    rp = r.path if r.path.endswith("/") else (r.path or "") + "/"
    ap = a.path if a.path.endswith("/") else (a.path or "") + "/"
    if not ap.startswith(rp):
        return url
    return urllib.parse.urlunparse(r._replace(fragment=""))


def _dcr_redirect_mismatch(reg, redirect_uri):
    """True when a registration answer lists its callbacks and Javis's is not among them (#939).

    Some providers answer DCR with a shared, pre-registered client (Spacemail: client_id "starlight.mcp") whose
    allowlist does not hold the callback Javis asked for. Their sign-in page then fails with a generic error and never
    returns to Javis, so the only honest place to say so is here, before sending the owner there."""
    uris = (reg or {}).get("redirect_uris")
    if not isinstance(uris, list) or not uris:
        return False
    return str(redirect_uri) not in {str(u) for u in uris}


def is_loopback(uri) -> bool:
    """The redirect address points at the machine the browser runs on (http://localhost, 127.0.0.1 or [::1])."""
    try:
        host = (urllib.parse.urlsplit(str(uri or "")).hostname or "").lower()
    except ValueError:
        return False
    return host in ("localhost", "127.0.0.1", "::1")


def _lands_here(redirect_uri, loop) -> bool:
    """A browser whose own callback is `redirect_uri` also reaches the loopback callback `loop`: it runs on the Javis
    machine at the same port. A dashboard reached through a tunnel on another port (ssh -L 8080:localhost:7777) is
    loopback too, but nothing answers on 127.0.0.1:7777 there, so it still needs the paste box."""
    if not (is_loopback(redirect_uri) and is_loopback(loop)):
        return False
    try:
        a, b = urllib.parse.urlsplit(str(redirect_uri)), urllib.parse.urlsplit(str(loop))
        return (a.port or 80) == (b.port or 80)
    except ValueError:
        return False


def loopback_redirect() -> str:
    """The callback on this machine's own loopback address, for a server that refuses Javis's public one.

    Issue #2289: the Webcake Landing web sign-in (a third-party MCP server) answers DCR with invalid_redirect_uri for
    https://<the VPS domain>/connect/oauth/callback: "redirect_uris must be a known MCP client callback (claude.ai,
    chatgpt.com, gemini.google.com, ...) or an http loopback URI". Every OAuth server for native apps has to take a
    loopback address (RFC 8252 section 7.3), so Javis registers that one instead. In a browser on the machine running
    Javis the provider sends it straight back here; anywhere else the page fails to load and the owner pastes its
    address into Javis (`finish_from_url`)."""
    port = str(os.getenv("JAVIS_PORT", "7777") or "7777").strip()
    return f"http://127.0.0.1:{port}/connect/oauth/callback"


def short_callback_allowed(state, peer, headers):
    """Only a local browser completing an opt-in, still pending loopback flow."""
    uri = loopback_redirect().replace("/connect/oauth/callback", "/callback")
    pending = _pending.get(state) or {}
    return (peer == "127.0.0.1" and headers.get("host") == urllib.parse.urlsplit(uri).netloc
            and not any(h.lower().startswith(("forwarded", "x-forwarded-", "x-real-ip")) for h in headers)
            and pending.get("redirect_uri") == uri and time.time() - pending["ts"] <= _PENDING_TTL)


def _redirect_refused(error: str, detail: str) -> bool:
    """A DCR refusal about the callback address itself, not about Javis registering at all."""
    return str(error or "").lower() == "invalid_redirect_uri" or "redirect" in str(detail or "").lower()


async def _register(endpoint, redirect_uri):
    """One dynamic client registration (RFC 7591) for `redirect_uri`.
    Returns (client_id, error, error_description, mismatch); client_id is "" when refused."""
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            r = await client.post(endpoint, json={
                "client_name": "Javis OS", "redirect_uris": [redirect_uri],
                "grant_types": ["authorization_code", "refresh_token"],
                "response_types": ["code"], "token_endpoint_auth_method": "none",
            })
    except Exception as e:
        print(f"[oauth dcr] {e}", file=sys.stderr)
        return "", "", "", False
    try:
        body = r.json()
    except Exception:
        body = None
    body = body if isinstance(body, dict) else {}
    if r.status_code in (200, 201):
        if _dcr_redirect_mismatch(body, redirect_uri):
            return "", "", "", True
        return str(body.get("client_id") or ""), "", "", False
    return "", str(body.get("error") or ""), str(body.get("error_description") or ""), False


def _other_ways(conn) -> list:
    """Names of the other cards of the same service that sign in without a browser (a key or JWT pasted in), from
    the catalog `group` both cards share (the two Webcake Landing cards: "webcake")."""
    con = (conn or {}).get("connector") or {}
    group = str(con.get("group") or "").strip()
    if not group:
        return []
    try:
        import mcp_catalog
        cards = mcp_catalog.load().values()
    except Exception:
        return []
    return [str(c.get("name") or c.get("id")) for c in cards
            if c.get("group") == group and c.get("id") != con.get("id")
            and str((c.get("auth") or {}).get("type") or "").lower() != "oauth"]


def _sign_in_refused(conn, redirect_uri, redirect_refused, detail):
    """What to tell the owner when the server registers no client for Javis. Meta Ads is named only for Meta Ads:
    before #2289 every connector was told Meta was rolling out its beta, Webcake included."""
    if redirect_refused:
        msg = localefmt.chu(
            "Máy chủ đăng nhập này không nhận địa chỉ quay về của Javis (" + redirect_uri + "), kể cả địa chỉ trên "
            "chính máy: nó chỉ nhận ứng dụng của một số hãng đã được duyệt. Đây là giới hạn phía nhà cung cấp, không "
            "phải lỗi máy bạn.",
            "This sign-in server does not accept Javis's return address (" + redirect_uri + "), not even one on the "
            "machine itself: it only accepts the apps of a few approved vendors. This is a provider-side limit, not a "
            "problem with your machine.")
    else:
        msg = localefmt.chu(
            "Máy chủ này chưa cho phép kết nối tự phục vụ: nó chỉ chấp nhận các ứng dụng được nhà cung cấp cấp phép "
            "sẵn và đã TẮT tự đăng ký ứng dụng (DCR). Đây là giới hạn phía nhà cung cấp, không phải lỗi máy bạn.",
            "This server does not allow self-service connections yet: it only accepts apps pre-approved by the "
            "provider and has TURNED OFF dynamic client registration (DCR). This is a provider-side limit, not a "
            "problem with your machine.")
        if "meta" in str((conn or {}).get("connector_id") or "").lower():
            msg += localefmt.chu(" Meta Ads đang mở beta dần theo tài khoản: thử lại sau khi tài khoản được mở.",
                                 " Meta Ads is rolling out its beta account by account: try again once your account "
                                 "is enabled.")
    ways = _other_ways(conn)
    if ways:
        names = ", ".join(ways)
        msg += localefmt.chu(f" Dùng thẻ {names} thay thế: cách đó chạy trên máy và dán key, không cần bước này.",
                             f" Use the {names} card instead: it runs on the machine with a pasted key and does not "
                             "need this step.")
    if detail:
        msg += localefmt.chu(f" (máy chủ báo: {detail})", f" (server says: {detail})")
    return msg


def _scope_bi_tu_choi(desc):
    """Tên phạm vi trong lời báo invalid_scope, vd Clerk: "... not allowed to request scope 'private_metadata'"."""
    return [x for x in re.findall(r"""['"`]([A-Za-z0-9_.:/-]+)['"`]""", str(desc or "")) if x.lower() != "scope"]


_SCOPE_THU_LAI = 2   # tự bỏ phạm vi bị từ chối rồi mở lại trang đăng nhập tối đa ngần ấy lần, tránh vòng lặp


async def start_auth(conn_id, redirect_uri, _retry=0, after=None):
    """Bắt đầu OAuth cho 1 connection. Trả {ok, url?} hoặc {ok:False, error}.

    2 nhánh:
    - EXPLICIT (connector.auth khai authorize_url + token_url, vd Google): dùng cấu hình khai
      sẵn + client_id/secret user tự tạo (BYO). Dành cho provider KHÔNG hỗ trợ DCR như Google.
    - DISCOVERY (còn lại, vd Meta): tự tìm metadata + tự đăng ký client (DCR) như chuẩn MCP.

    `after`: what the callback does once the token is in, `{"enable": bool, "chat": "web:<sid>", "brain": str}`. A
    sign-in link sent in chat carries it, so the connection switches itself on and the chat that asked hears back."""
    conn = _conn(conn_id)
    if not conn:
        return {"ok": False, "error": localefmt.chu("Kết nối không tồn tại", "Connection does not exist")}
    auth = (conn.get("connector") or {}).get("auth") or {}
    store = _load()
    ent = store.get(conn_id) or {}
    explicit = bool(auth.get("authorize_url") and auth.get("token_url"))
    # The provider sends the browser back to a loopback address Javis does not serve here: the owner pastes the
    # address of that page into Javis to finish (see loopback_redirect).
    paste = False

    if explicit:
        creds = mcp_store.connection_secrets(conn_id)
        client_id = (creds.get("client_id") or "").strip()
        client_secret = creds.get("client_secret") or ""
        if not client_id:
            return {"ok": False, "error": localefmt.chu(
                "Chưa có Client ID. Dán Client ID + Client Secret bạn tạo "
                "ở nhà cung cấp (Google Cloud / Slack app) rồi bấm Kết nối lại.",
                "No Client ID yet. Paste the Client ID + Client Secret you created "
                "at the provider (Google Cloud / Slack app), then press Connect again.")}
        authorize_endpoint = auth["authorize_url"]
        token_endpoint = auth["token_url"]
        scopes = auth.get("scopes") or []
        # Tên param mang scope + dấu ngăn khác nhau theo hãng: Google dùng scope + dấu cách (mặc định),
        # Slack dùng user_scope + dấu phẩy (token người dùng).
        scope_param = auth.get("scope_param") or "scope"
        scope_sep = auth.get("scope_sep") or " "
        extra_params = dict(auth.get("authorize_params") or {})
        # `auth.resource` (RFC 8707): some providers with a pre-registered client still bind the token to a fixed
        # resource that is NOT the transport URL (Asana V2: server /v2/mcp, resource /v2). Declared in the catalog
        # because it cannot be discovered here; authorize, code exchange and refresh all send the same value.
        resource = str(auth.get("resource") or "").strip()
        add_resource = bool(resource)
        provider = (auth.get("provider") or "").strip().lower()
    else:
        if not conn.get("url"):
            return {"ok": False, "error": localefmt.chu("Kết nối không có URL", "The connection has no URL")}
        md = await _discover(conn["url"])
        if not md:
            return {"ok": False, "error": localefmt.chu(
                "Server này không khai OAuth chuẩn MCP (không tìm thấy "
                ".well-known metadata). Dùng API key nếu nhà cung cấp có.",
                "This server does not declare standard MCP OAuth (no "
                ".well-known metadata found). Use an API key if the provider offers one.")}
        authorize_endpoint = md["authorization_endpoint"]
        token_endpoint = md["token_endpoint"]
        client_id = ent.get("client_id", "")
        client_secret = ""
        dcr_detail = ""      # error_description máy chủ trả về khi DCR bị từ chối (để báo minh bạch)
        dcr_mismatch = False
        redirect_refused = False
        # Native MCP only. Never infer a short callback from a provider's response.
        hosts = {s.strip().lower() for s in os.getenv("JAVIS_MCP_SHORT_CALLBACK_HOSTS", "").split(",") if s.strip()}
        short = urllib.parse.urlsplit(conn["url"]).hostname in hosts and _lands_here(redirect_uri, loopback_redirect())
        if short:
            redirect_uri = loopback_redirect().replace("/connect/oauth/callback", "/callback")
        previous = ent.get("loopback_redirect", "")
        was_short = urllib.parse.urlsplit(previous or "").path == "/callback"
        if (short and previous != redirect_uri) or (not short and was_short):
            client_id = ""
        if client_id and ent.get("loopback_redirect"):
            # A client registered for the loopback callback (#2289) only ever gets its code there.
            paste = not _lands_here(redirect_uri, ent["loopback_redirect"])
            redirect_uri = ent["loopback_redirect"]
        if not client_id and md.get("registration_endpoint"):
            client_id, dcr_error, dcr_detail, dcr_mismatch = await _register(md["registration_endpoint"], redirect_uri)
            ent.pop("loopback_redirect", None)
            if client_id and short:
                ent["loopback_redirect"] = redirect_uri
            redirect_refused = not client_id and not dcr_mismatch and _redirect_refused(dcr_error, dcr_detail)
            if redirect_refused and not is_loopback(redirect_uri):
                loop = loopback_redirect()
                loop_id, _, loop_detail, _ = await _register(md["registration_endpoint"], loop)
                if loop_id:
                    client_id, redirect_uri, paste, redirect_refused = loop_id, loop, True, False
                    ent["loopback_redirect"] = loop
                else:
                    dcr_detail = loop_detail or dcr_detail
        if dcr_mismatch:
            return {"ok": False, "error": localefmt.chu(
                "Nhà cung cấp trả về một ứng dụng đăng nhập dùng chung không chấp nhận địa chỉ quay về của Javis ("
                + redirect_uri + "). Trang đăng nhập của họ sẽ báo lỗi dù bạn nhập đúng mật khẩu, nên đừng thử lại "
                "mật khẩu. Đây là giới hạn phía nhà cung cấp: cần họ cho tự đăng ký đúng địa chỉ này. Trong lúc chờ, "
                "dùng API key hoặc cách kết nối khác nếu nhà cung cấp có.",
                "The provider answered with a shared sign-in app that does not accept Javis's return address ("
                + redirect_uri + "). Their sign-in page will fail even with the right password, so retrying the "
                "password will not help. This is a provider-side limit: they need to allow registering this address. "
                "Meanwhile, use an API key or another way to connect if the provider offers one.")}
        if not client_id:
            # Máy chủ MCP chỉ nhận ứng dụng được cấp phép sẵn + tắt tự đăng ký (DCR). Với Meta Ads
            # đây là beta giới hạn (allowlist client như ChatGPT/Claude/Perplexity) - không phải lỗi
            # máy user, và dán client_id thủ công cũng không qua được resource server. Báo trung thực.
            return {"ok": False, "error": _sign_in_refused(conn, redirect_uri, redirect_refused, dcr_detail)}
        scopes = _pick_scopes(md, ent, conn.get("perm"))
        scope_param, scope_sep = "scope", " "
        extra_params = {}
        add_resource = True
        resource = canonical_resource(conn["url"], md.get("_prm_resource"))
        provider = ""

    is_meta = provider == "meta"
    if is_meta:
        redirect_uri = _meta_localhost(redirect_uri)   # Meta chỉ miễn HTTP cho 'localhost'
    verifier = _secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = _secrets.token_urlsafe(24)
    now = time.time()
    for k in [k for k, v in _pending.items() if now - v["ts"] > _PENDING_TTL]:
        _pending.pop(k, None)
    _pending[state] = {"conn_id": conn_id, "verifier": verifier, "token_endpoint": token_endpoint,
                       "client_id": client_id, "client_secret": client_secret,
                       "redirect_uri": redirect_uri, "provider": provider, "ts": now,
                       "discovery": not explicit, "retry": _retry, "resource": resource,
                       "after": dict(after or {})}
    q = {"response_type": "code", "client_id": client_id, "redirect_uri": redirect_uri, "state": state}
    if not is_meta:                   # Meta classic flow KHÔNG dùng PKCE (client_secret đủ)
        q["code_challenge"] = challenge
        q["code_challenge_method"] = "S256"
    if is_meta:
        # Đã cấp quyền một lần rồi thì Facebook đi đường tắt "Tiếp tục với tên X" và KHÔNG hiện
        # lại màn "Chọn nội dung bạn cho phép" - tức là không tick thêm được Trang/tài khoản mới.
        # auth_type=rerequest là cách Meta khai để ép hiện lại đầy đủ hộp thoại quyền.
        # https://developers.facebook.com/docs/facebook-login/guides/advanced/manual-flow/
        q["auth_type"] = "rerequest"
    if scopes:
        q[scope_param] = scope_sep.join(scopes)
    if add_resource:
        q["resource"] = resource      # RFC 8707 - server bỏ qua nếu không dùng; giá trị chuẩn ở canonical_resource
    q.update(extra_params)            # vd Google: access_type=offline, prompt=consent (để có refresh_token)
    ent.update(client_id=client_id, token_endpoint=token_endpoint, provider=provider)
    if resource:
        ent["resource"] = resource    # the token and refresh requests name the same resource (MCP authorization spec)
    else:
        ent.pop("resource", None)
    store[conn_id] = ent
    _save(store)
    out = {"ok": True, "url": authorize_endpoint + "?" + urllib.parse.urlencode(q)}
    if paste:
        out["paste"] = True
    return out


# A self-added (custom) connection that answers 401 is usually an OAuth server: the form and the chat tool both used to
# stop at "check your key". These two pieces let both offer the sign-in instead.
async def offers_sign_in(url):
    """True when the MCP `url` publishes OAuth metadata Javis can sign in with (mcp_probe)."""
    try:
        return bool(await _discover(url))
    except Exception:
        return False


_UNAUTHORIZED = re.compile(r"\b401\b|unauthori[sz]ed", re.IGNORECASE)


def looks_unauthorized(error):
    """True when a connection test failed because the server wants credentials (HTTP 401)."""
    return bool(_UNAUTHORIZED.search(str(error or "")))


async def begin_custom_sign_in(conn_id, redirect_uri, after=None):
    """Switch a self-added connection to OAuth and return start_auth's answer ({ok, url} or {ok: False, error}).

    On failure the connection goes back to header auth unless it already holds a token, so the owner's URL and headers
    stay as typed and the edit form opens again (same rule as /connect/oauth/start)."""
    conn = mcp_store.get_connection(conn_id) or {}
    if not conn:
        return {"ok": False, "error": localefmt.chu("Kết nối không tồn tại", "Connection does not exist")}
    previous = conn.get("auth") or "header"
    mcp_store.update_connection(conn_id, {"auth": "oauth"})
    res = await start_auth(conn_id, redirect_uri, after=after)
    if not res.get("ok") and not status(conn_id).get("connected"):
        mcp_store.update_connection(conn_id, {"auth": previous if previous != "oauth" else "header"})
    return res


def _email_from_id_token(idt):
    """Bóc email từ id_token (JWT) Google trả về khi scope có openid+email - để tự đặt tên
    tài khoản. Chỉ đọc payload hiển thị, không cần verify chữ ký (token lấy trực tiếp qua TLS)."""
    try:
        payload = (idt or "").split(".")[1]
        payload += "=" * (-len(payload) % 4)
        data = json.loads(base64.urlsafe_b64decode(payload.encode()))
        return data.get("email") or ""
    except Exception:
        return ""


def parse_return_address(text):
    """(state, code, error, error_description) from the address the owner pasted after a loopback sign-in: the whole
    URL from the address bar, or only its query string."""
    t = str(text or "").strip()
    if "://" in t or t.startswith("/"):
        t = urllib.parse.urlsplit(t).query
    params = urllib.parse.parse_qs(t.lstrip("?"))

    def one(k):
        return str((params.get(k) or [""])[0]).strip()
    return one("state"), one("code"), one("error"), one("error_description")


def awaits_paste(state) -> bool:
    """A sign-in started here whose provider returns to the loopback address (`loopback_redirect`) and has not
    finished. Only such a sign-in can be finished from a pasted address."""
    p = _pending.get(str(state or ""))
    return bool(p and is_loopback(p.get("redirect_uri")))


async def handle_callback(state, code, error="", error_description=""):
    p = _pending.pop(state or "", None)
    if not p:
        return {"ok": False, "error": localefmt.chu("Phiên OAuth không hợp lệ hoặc đã hết hạn - thử lại từ đầu",
                                                    "The OAuth session is invalid or has expired - start again")}
    if error:
        # Nhà cung cấp báo lỗi ngay ở bước xin quyền: KHÔNG có code để đổi. Trước 0.175.1 Javis vẫn đem chuỗi rỗng đi đổi
        # và chỉ hiện "invalid_grant", che mất lỗi thật.
        if error == "invalid_scope" and p.get("discovery") and p.get("retry", 0) < _SCOPE_THU_LAI:
            store = _load()
            ent = store.get(p["conn_id"]) or {}
            bad = _scope_bi_tu_choi(error_description)
            if bad:
                cu = list(ent.get("blocked_scopes") or [])
                ent["blocked_scopes"] = cu + [x for x in bad if x not in cu]
            else:
                ent["scope_omit"] = True   # không biết phạm vi nào sai: thử lại không xin phạm vi nào
            store[p["conn_id"]] = ent
            _save(store)
            again = await start_auth(p["conn_id"], p["redirect_uri"], _retry=p.get("retry", 0) + 1,
                                     after=p.get("after"))
            if again.get("ok"):
                return {"ok": False, "retry_url": again["url"], "conn_id": p["conn_id"]}
        detail = f"{error}: {error_description}" if error_description else error
        return {"ok": False, "conn_id": p["conn_id"], "error": localefmt.chu(
            "Nhà cung cấp từ chối đăng nhập (" + detail[:300] + "). Bấm Kết nối lại để thử từ đầu.",
            "The provider refused the sign-in (" + detail[:300] + "). Press Connect again to start over.")}
    is_meta = (p.get("provider") == "meta")
    try:
        if is_meta:
            # Facebook: đổi code→token bằng GET, KHÔNG grant_type/PKCE, client_secret bắt buộc.
            async with httpx.AsyncClient(timeout=20) as client:
                r = await client.get(p["token_endpoint"], params={
                    "client_id": p["client_id"], "client_secret": p.get("client_secret", ""),
                    "redirect_uri": p["redirect_uri"], "code": code})
            tk = r.json()
            if not (isinstance(tk, dict) and tk.get("access_token")):
                return {"ok": False, "error": _meta_token_error(tk, p["redirect_uri"])}
            # Upgrade to the ~60-day token right away. A short-lived one lasts 1-2 h, and the Page tokens read with it
            # die with it, so falling back to it silently made Page tools stop a few hours later with "Session has
            # expired" (#1926). Refuse the sign-in with Meta's reason instead.
            ll, why = await _meta_longlive_detail(p["token_endpoint"], p["client_id"], p.get("client_secret", ""),
                                                  tk["access_token"])
            if not ll:
                return {"ok": False, "error": localefmt.chu(
                    f"Facebook không cấp mã dài hạn ({why}). Mã ngắn hạn chỉ dùng được 1-2 giờ nên Javis không "
                    f"lưu nó. Kiểm tra App secret khớp đúng app, rồi bấm Kết nối lại.",
                    f"Facebook did not issue a long-lived token ({why}). A short-lived one lasts only 1-2 hours, so "
                    f"Javis does not keep it. Check the App secret belongs to this app, then press Connect again.")}
            tk = ll
        else:
            data = {"grant_type": "authorization_code", "code": code, "redirect_uri": p["redirect_uri"],
                    "client_id": p["client_id"], "code_verifier": p["verifier"]}
            if p.get("client_secret"):   # client bảo mật (vd Google Web app) cần secret khi đổi token
                data["client_secret"] = p["client_secret"]
            if p.get("resource"):
                data["resource"] = p["resource"]
            async with httpx.AsyncClient(timeout=20) as client:
                r = await client.post(p["token_endpoint"], data=data, headers={"Accept": "application/json"})
            tk = r.json()
            if "access_token" not in tk:
                return {"ok": False, "error": localefmt.chu("Đổi code thất bại: ", "Code exchange failed: ")
                        + json.dumps(tk, ensure_ascii=False)[:200]}
    except Exception as e:
        return {"ok": False, "error": localefmt.chu(f"Đổi code thất bại: {type(e).__name__}: {e}",
                                                    f"Code exchange failed: {type(e).__name__}: {e}")}
    store = _load()
    ent = store.get(p["conn_id"]) or {}
    first_auth = not ent.get("access_token")   # lần đăng nhập ĐẦU (chưa từng có token) mới tự đặt tên
    # Facebook không cấp refresh_token; long-lived ~60 ngày, gia hạn bằng fb_exchange_token (xem _refresh).
    ent.update(access_token=secrets_store.encrypt(tk["access_token"]),
               refresh_token=secrets_store.encrypt(tk.get("refresh_token", "")),
               provider=p.get("provider", ""),
               # scope THẬT được cấp (không phải scope đã xin): dùng để phát hiện "đăng nhập
               # xanh nhưng thiếu quyền" mà không phải chờ một tool cụ thể chết. Không phải bí
               # mật (chỉ là danh sách phạm vi) nên lưu thẳng, khỏi mã hoá.
               scopes=str(tk.get("scope") or ""),
               expires_at=time.time() + float(tk.get("expires_in") or (5184000 if is_meta else 3600)))
    store[p["conn_id"]] = ent
    _save(store)
    return {"ok": True, "conn_id": p["conn_id"], "first_auth": first_auth,
            "email": _email_from_id_token(tk.get("id_token", "")), "after": p.get("after") or {}}


async def _refresh(conn_id, ent):
    # Facebook: KHÔNG có refresh_token - gia hạn bằng cách re-exchange chính access_token hiện tại
    # qua fb_exchange_token. Hết hạn (~60 ngày) hoặc bị thu hồi thì phải đăng nhập lại.
    if ent.get("provider") == "meta":
        cur = secrets_store.decrypt(ent.get("access_token", ""))
        cs = mcp_store.connection_secrets(conn_id).get("client_secret")
        ll = await _meta_longlive(ent.get("token_endpoint"), ent.get("client_id"), cs, cur)
        if not ll:
            return None
        ent.update(access_token=secrets_store.encrypt(ll["access_token"]),
                   expires_at=time.time() + float(ll.get("expires_in") or 5184000))
        store = _load()
        store[conn_id] = ent
        _save(store)
        return ent
    rt = secrets_store.decrypt(ent.get("refresh_token", ""))
    if not (rt and ent.get("token_endpoint") and ent.get("client_id")):
        return None
    try:
        data = {"grant_type": "refresh_token", "refresh_token": rt, "client_id": ent["client_id"]}
        cs = mcp_store.connection_secrets(conn_id).get("client_secret")
        if cs:   # BYO client bảo mật (Google) - refresh cũng cần client_secret
            data["client_secret"] = cs
        if ent.get("resource"):
            data["resource"] = ent["resource"]
        async with httpx.AsyncClient(timeout=20) as client:
            r = await client.post(ent["token_endpoint"], data=data, headers={"Accept": "application/json"})
        tk = r.json()
        if "access_token" not in tk:
            return None
    except Exception as e:
        print(f"[oauth refresh] {e}", file=sys.stderr)
        return None
    ent.update(access_token=secrets_store.encrypt(tk["access_token"]),
               expires_at=time.time() + float(tk.get("expires_in") or 3600))
    if tk.get("scope"):   # Google trả lại scope mỗi lần refresh - giữ bản mới nhất
        ent["scopes"] = str(tk["scope"])
    if tk.get("refresh_token"):
        ent["refresh_token"] = secrets_store.encrypt(tk["refresh_token"])
    store = _load()
    store[conn_id] = ent
    _save(store)
    return ent


# One refresh at a time per connection (0.400.0). Discovery, the health sweep and parallel tool calls all ask for
# headers, and near expiry each of them used to refresh on its own with the SAME refresh token. Providers that rotate
# refresh tokens (Canva: single use) reject the second use, and OAuth 2.1 lets them revoke the whole grant on reuse,
# which is the "Canva lost its connection mid-session" report (owner, 2026-10-29). Callers that queue behind a refresh
# read the token it saved instead of refreshing again.
_refresh_locks: dict = {}


def _bearer(ent) -> dict:
    tok = secrets_store.decrypt((ent or {}).get("access_token", ""))
    return {"Authorization": f"Bearer {tok}"} if tok else {}


async def auth_headers(conn_id, force=False, rejected=""):
    """{"Authorization": "Bearer ..."} cho connection oauth; tự refresh khi sắp hết hạn.

    `force` (0.400.0): the server just answered 401 to the header `rejected` (the full "Bearer ..." value). Refresh
    even though `expires_at` says the token is fresh, unless another caller already replaced that token."""
    ent = _load().get(conn_id)
    if not ent or not ent.get("access_token"):
        return {}
    if not force and time.time() <= float(ent.get("expires_at") or 0) - 60:
        return _bearer(ent)
    lock = _refresh_locks.setdefault(conn_id, asyncio.Lock())
    async with lock:
        ent = _load().get(conn_id) or ent          # someone may have refreshed while we waited
        due = time.time() > float(ent.get("expires_at") or 0) - 60
        replaced = force and _bearer(ent).get("Authorization", "") != rejected
        if due or (force and not replaced):
            ent = await _refresh(conn_id, ent) or ent
    return _bearer(ent)


def credentials_file(conn_id, fmt):
    """Nội dung file credential cho connector STDIO dùng OAuth. Trả chuỗi JSON, hoặc "" nếu chưa
    đăng nhập / thiếu dữ kiện / format không biết.

    Vì sao cần: auth_headers() ở trên phục vụ connector transport=http (nhét Bearer vào header).
    Connector stdio (vd google-ads) chạy tiến trình con và chỉ nhận credential qua FILE + biến môi
    trường. Hàm này bắc cầu giữa hai kiểu đó.

    ĐỒNG BỘ, không gọi mạng: file ADC chứa refresh_token, chính tiến trình con sẽ tự đổi lấy
    access token khi cần. Nên KHÔNG refresh ở đây."""
    if fmt != "google_adc":
        return ""
    ent = _load().get(conn_id) or {}
    rt = secrets_store.decrypt(ent.get("refresh_token", ""))
    if not rt:
        return ""
    sec = mcp_store.connection_secrets(conn_id) or {}
    cid = sec.get("client_id") or ent.get("client_id") or ""
    cs = sec.get("client_secret") or ""
    if not (cid and cs):
        return ""
    # Đúng khuôn file gcloud sinh ra ở ~/.config/gcloud/application_default_credentials.json
    return json.dumps({"type": "authorized_user", "client_id": cid,
                       "client_secret": cs, "refresh_token": rt}, ensure_ascii=False, indent=2)


# What a connector's `oauth_env` may hand to its process. A closed list: the access token is left out on purpose,
# because it dies within the hour and a process given only that would fail an hour after every start.
OAUTH_ENV_PARTS = ("client_id", "client_secret", "refresh_token")


def credentials_env(conn_id, mapping):
    """{ENV_NAME: value} for a STDIO connector that reads its Google sign-in from variables, not from a file.

    `mapping` is the connector's `oauth_env`, e.g. {"refresh_token": "GOOGLE_REFRESH_TOKEN", "client_id":
    "GOOGLE_CLIENT_ID", "client_secret": "GOOGLE_CLIENT_SECRET"}. Why it exists: `credentials_file` covers servers
    that read an ADC file (Google Ads, Analytics), while some servers (Stape's Tag Manager MCP) take the same three
    values as variables and never look at a file.

    All or nothing: without a refresh token (not signed in yet) or without the client pair, it returns {} so the
    process starts unconfigured and says so, instead of half-signed-in. No network: the process refreshes the access
    token itself."""
    if not isinstance(mapping, dict) or not mapping:
        return {}
    ent = _load().get(conn_id) or {}
    rt = secrets_store.decrypt(ent.get("refresh_token", ""))
    if not rt:
        return {}
    sec = mcp_store.connection_secrets(conn_id) or {}
    parts = {"client_id": sec.get("client_id") or ent.get("client_id") or "",
             "client_secret": sec.get("client_secret") or "",
             "refresh_token": rt}
    if not (parts["client_id"] and parts["client_secret"]):
        return {}
    out = {}
    for part, env_name in mapping.items():
        if part in OAUTH_ENV_PARTS and isinstance(env_name, str) and env_name.strip():
            out[env_name.strip()] = parts[part]
    return out


def renewable(ent) -> bool:
    """Whether the end date of this sign-in should be left alone (True) or shown and reminded (False). Only Meta is
    reminded: its ~60-day token can only be re-exchanged while still valid, often with the same end date (issue #1926
    follow-up). Other providers either hold a refresh token or store a guessed one-hour `expires_at` (no `expires_in`
    in their reply) that says nothing about when the sign-in really stops, so reminding them raised false alarms."""
    return (ent or {}).get("provider") != "meta"


def expiry_info(conn_id) -> dict:
    """{"expires_at": seconds, "renewable": bool} of a signed-in OAuth connection, {} when not signed in. Never holds a
    token. A renewable sign-in's `expires_at` is only its short access token (often one hour), not a date to show."""
    ent = _load().get(conn_id) or {}
    if not ent.get("access_token"):
        return {}
    return {"expires_at": float(ent.get("expires_at") or 0), "renewable": renewable(ent)}


async def try_extend(conn_id) -> dict:
    """Try once to push back a non-renewable expiry (Meta: fb_exchange_token while the token is still valid). Returns
    expiry_info afterwards. Shares the per-connection lock with auth_headers so it never races a refresh."""
    ent = _load().get(conn_id)
    if not ent or not ent.get("access_token"):
        return {}
    lock = _refresh_locks.setdefault(conn_id, asyncio.Lock())
    async with lock:
        ent = _load().get(conn_id) or ent
        old_end = float(ent.get("expires_at") or 0)
        if ent.get("provider") == "meta" and time.time() < old_end:
            try:
                cur = secrets_store.decrypt(ent.get("access_token", ""))
                cs = mcp_store.connection_secrets(conn_id).get("client_secret")
                ll = await _meta_longlive(ent.get("token_endpoint"), ent.get("client_id"), cs, cur)
                # Move the end date only when Meta states a real, later one. Without `expires_in` the old code guessed
                # 60 days, which silenced the reminder while the token still died on its old date; and the same
                # remaining time measured again each day would shift the date by seconds and ring the bell daily.
                new_end = time.time() + float(ll["expires_in"]) if ll and ll.get("expires_in") else 0
                if ll and ll.get("access_token") and new_end > old_end + 86400:
                    ent.update(access_token=secrets_store.encrypt(ll["access_token"]), expires_at=new_end)
                    store = _load()
                    store[conn_id] = ent
                    _save(store)
            except Exception as e:  # noqa: BLE001
                print(f"[oauth extend] {type(e).__name__}", file=sys.stderr)
    return expiry_info(conn_id)


def status(conn_id):
    ent = _load().get(conn_id) or {}
    rep = scope_report(conn_id)
    return {"connected": bool(ent.get("access_token")), "expires_at": float(ent.get("expires_at") or 0),
            "scopes_known": rep["known"], "scopes_missing": short_scopes(rep["missing"])}


def forget(conn_id):
    store = _load()
    if conn_id in store:
        store.pop(conn_id)
        _save(store)
    return {"ok": True}
