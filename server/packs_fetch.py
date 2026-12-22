"""Tải gói từ mạng: chỉ HTTPS, chỉ zip, và không bao giờ trỏ được vào bên trong nhà.

Vì sao có một file riêng cho việc "tải một tệp"
-----------------------------------------------
Vì đây là chỗ SERVER TỰ ĐI GỌI một địa chỉ, và địa chỉ đó không phải do server nghĩ ra. Đó là
định nghĩa của SSRF. Javis chạy trên máy của người dùng hoặc trên VPS của họ, tức nó đang đứng
SẴN BÊN TRONG vành đai mạng: một request đi ra từ đây tới `127.0.0.1` hay `10.0.0.5` chạm được
những thứ mà người ngoài không chạm tới.

Rất cụ thể với Javis: `mcp_hub` đặt hub ở `http://127.0.0.1:7777/hub/mcp`, và hub cầm toàn bộ
khoá của người dùng. Trên máy ảo đám mây thì `169.254.169.254` trả về credential của chính máy
đó. Không rào thì "cài gói từ link" thành một cái loa đọc hộ.

Repo đã có một tiền lệ ở `ollama_local.chuan_hoa_endpoint`, nhưng nó chặn theo TÊN MÁY. Chưa
đủ cho đường này, vì tên máy công khai vẫn phân giải được về địa chỉ nội bộ, và một chuyển
hướng có thể đưa từ nơi lành sang nơi không lành. Nên ở đây kiểm theo ĐỊA CHỈ ĐÃ PHÂN GIẢI, và
kiểm lại sau MỖI chặng.

Giới hạn nói thật
-----------------
Vẫn còn một khe hẹp: giữa lúc kiểm địa chỉ và lúc thư viện HTTP tự phân giải lại để kết nối,
một DNS do kẻ tấn công điều khiển có thể đổi câu trả lời (DNS rebinding). Bịt kín khe đó phải
tự nối socket tới đúng IP đã kiểm rồi đặt SNI và Host bằng tay, tức viết lại tầng TLS. Không
làm ở đây, và ghi ra để không ai tưởng chỗ này kín hơn thực tế. Chốt thật cho gói có mã vẫn là
màn hình xác nhận cộng chữ ký nội dung, chứ không phải bộ tải này.
"""
from __future__ import annotations

import ipaddress
import re
import socket
from urllib.parse import urlparse

import localefmt

MAX_TAI = 25 * 1024 * 1024      # khớp trần của pack_install.MAX_ZIP
MAX_CHUYEN_HUONG = 3
TIMEOUT_KET_NOI = 10.0
TIMEOUT_TONG = 60.0


class LoiTai(ValueError):
    """Câu chữ đã sẵn sàng hiện thẳng lên giao diện, không cần dịch lại."""


def _dia_chi_cam(ip: str) -> bool:
    """Địa chỉ này có nằm trong nhà không.

    Gộp mọi dải KHÔNG phải Internet công cộng, chứ không liệt kê từng dải: liệt kê tay là kiểu
    danh sách luôn thiếu một mục. `is_global` của thư viện chuẩn đã biết loopback, riêng tư,
    link-local (gồm 169.254.169.254 của máy ảo đám mây), multicast và các dải để dành."""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return True         # không phân giải ra IP hợp lệ thì coi như cấm
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped     # ::ffff:127.0.0.1 phải bị bắt như 127.0.0.1
    return not addr.is_global


def _with_status(e, status: int, had_token: bool):
    """Attach the HTTP status and whether a token rode along, so `tai` can decide to ask again without it."""
    e.status, e.had_token = status, had_token
    return e


def kiem_dia_chi(url: str) -> str:
    """Kiểm một URL trước khi gọi. Trả về host đã phân giải được, hoặc ném LoiTai.

    Kiểm MỌI địa chỉ mà tên máy phân giải ra, không chỉ cái đầu tiên: một tên có thể trả về
    nhiều bản ghi, và chỉ cần một cái trỏ vào trong là đủ."""
    p = urlparse(str(url or "").strip())
    if p.scheme != "https":
        raise LoiTai(localefmt.chu("Chỉ tải được qua https://", "Downloads only work over https://"))
    if not p.hostname:
        raise LoiTai(localefmt.chu("Địa chỉ thiếu tên máy", "The address is missing a host name"))
    if p.port not in (None, 443):
        # Cổng lạ gần như luôn là dịch vụ nội bộ. Chặn thẳng thay vì đoán.
        raise LoiTai(localefmt.chu("Chỉ tải được từ cổng 443", "Downloads only work from port 443"))
    try:
        thong_tin = socket.getaddrinfo(p.hostname, 443, proto=socket.IPPROTO_TCP)
    except OSError as e:
        raise LoiTai(localefmt.chu(f"Không phân giải được tên máy: {p.hostname}",
                                   f"Could not resolve the host name: {p.hostname}")) from e
    dia_chi = {x[4][0] for x in thong_tin}
    if not dia_chi:
        raise LoiTai(localefmt.chu(f"Không phân giải được tên máy: {p.hostname}",
                                   f"Could not resolve the host name: {p.hostname}"))
    cam = sorted(a for a in dia_chi if _dia_chi_cam(a))
    if cam:
        raise LoiTai(localefmt.chu(f"Địa chỉ này trỏ vào mạng nội bộ ({cam[0]}), không tải được.",
                                   f"This address points into a private network ({cam[0]}), it cannot be downloaded."))
    return p.hostname


_AUTH_HEADERS = ("Authorization", "PRIVATE-TOKEN")

# The store is public: a 401, 403 or 404 that came back while a saved token rode along is most often the token itself
# (GitHub answers a stale or revoked token with 404, as if the file did not exist), so the same address is asked once
# more without it. Reports of 2026-12-02: "Không tìm thấy tệp ở địa chỉ này (404)" when installing from the store.
_RETRY_WITHOUT_TOKEN = (401, 403, 404)

# The two homes of the official store, same files: git.javisos.com (Cloudflare, which reads GitHub, GitLab and R2) and
# GitHub itself. A download that fails on one is asked from the other; the fingerprint check after it still applies.
_STORE_HOMES = ("https://git.javisos.com/javis-store/raw/",
                "https://raw.githubusercontent.com/blogminhquy/javis-store/main/")


def store_alternates(url: str) -> list:
    """The same store file at the other home of the official store, or [] for any other address."""
    u = str(url or "")
    for i, home in enumerate(_STORE_HOMES):
        if u.startswith(home):
            return [_STORE_HOMES[1 - i] + u[len(home):]]
    return []


# ---- Paid Store packs (2026-12-22) ----
# A paid pack's zip is served by the Javis cloud at https://api.javisos.com/api/packs/<id>/<version>.zip and only with
# `Authorization: Bearer <activation code>`. The core keeps no licence logic: it stores the code the owner pasted as the
# Store token of this one host (settings `packs.tokens`, encrypted at rest like every token there), and the fetcher
# sends it like any other host token, so it never rides to another host and a redirect to another host drops it.
CLOUD_HOST = "api.javisos.com"
CODE_RE = re.compile(r"^JB-[A-Z0-9]{4}-[A-Z0-9]{4}$")


def normalize_code(raw) -> str:
    """The activation code in its one written form (JB-XXXX-XXXX, upper case), or "" when it is not one."""
    s = re.sub(r"\s+", "", str(raw or "")).upper()
    return s if CODE_RE.match(s) else ""


def cloud_code() -> str:
    """The activation code saved for the Javis cloud, or ""."""
    return token_cho("https://" + CLOUD_HOST + "/")


def save_cloud_code(code: str) -> None:
    """Save (or, with "", forget) the activation code as the Store token of CLOUD_HOST only. Never logged."""
    import config as cfgmod
    cfg = cfgmod.read_settings()
    tokens = dict((cfg.get("packs") or {}).get("tokens") or {})
    if code:
        tokens[CLOUD_HOST] = code
    else:
        tokens.pop(CLOUD_HOST, None)
    cfg.setdefault("packs", {})["tokens"] = tokens
    cfgmod.write_settings(cfg)


def _license_error(status: int, had_token: bool) -> LoiTai:
    """A 401 or 403 from the Javis cloud, in words the owner can act on. `license` tells the Store page which button
    to offer: "missing" and "wrong" open the code form, "refused" points to my.javisos.com."""
    if status == 403:
        # The cloud answers 403 for an expired, cancelled or revoked licence alike: the words do not guess which.
        kind = "refused"
        e = LoiTai(localefmt.chu("Mã không dùng được cho gói này nữa, xem ở my.javisos.com",
                                 "The code no longer works for this pack, see my.javisos.com"))
    elif had_token:
        kind = "wrong"
        e = LoiTai(localefmt.chu("Mã chưa đúng. Kiểm lại mã rồi nhập lại.",
                                 "The code is not right. Check it and enter it again."))
    else:
        kind = "missing"
        e = LoiTai(localefmt.chu("Gói này cần mã kích hoạt. Bấm Nhập mã trên thẻ của gói.",
                                 "This pack needs an activation code. Press Enter code on its card."))
    e.license = kind
    return _with_status(e, status, had_token)


async def tai(url: str, *, header: dict = None, tran: int = MAX_TAI) -> bytes:
    """Tải nội dung một URL; gặp 401/403/404 khi có gửi kèm token thì hỏi lại một lần không kèm token."""
    try:
        return await _fetch_once(url, header=header, tran=tran, token=True)
    except LoiTai as e:
        # The Javis cloud never serves a paid pack without its code, so asking it again without the code only hides
        # the reason, whatever the status.
        if (urlparse(str(url or "").strip()).hostname or "").lower() == CLOUD_HOST:
            raise
        if getattr(e, "status", None) in _RETRY_WITHOUT_TOKEN and getattr(e, "had_token", False):
            return await _fetch_once(url, header=header, tran=tran, token=False)
        raise


async def _fetch_once(url: str, *, header: dict = None, tran: int = MAX_TAI, token: bool = True) -> bytes:
    """Tải nội dung một URL. Đi từng chặng chuyển hướng một, kiểm lại địa chỉ ở mỗi chặng.

    KHÔNG dùng `follow_redirects` của thư viện: để nó tự đi là mất quyền kiểm tra giữa chừng,
    mà chuyển hướng chính là đường vòng kinh điển - một tên miền công cộng trả 302 sang
    `169.254.169.254` thì cái kiểm ở chặng đầu chẳng bảo vệ được gì.
    """
    import httpx

    hien = str(url or "").strip()
    hd = {"User-Agent": "Javis-OS pack fetcher", **(header_xac_thuc(hien) if token else {}), **(header or {})}
    if not token:
        hd = {k: v for k, v in hd.items() if k not in _AUTH_HEADERS}
    async with httpx.AsyncClient(follow_redirects=False,
                                 timeout=httpx.Timeout(TIMEOUT_TONG, connect=TIMEOUT_KET_NOI)) as cl:
        for _ in range(MAX_CHUYEN_HUONG + 1):
            kiem_dia_chi(hien)
            try:
                async with cl.stream("GET", hien, headers=hd) as r:
                    if r.status_code in (301, 302, 303, 307, 308):
                        ke = r.headers.get("location")
                        if not ke:
                            raise LoiTai(localefmt.chu("Máy chủ chuyển hướng nhưng không nói đi đâu",
                                                       "The server redirected but did not say where"))
                        truoc = httpx.URL(hien).host
                        hien = str(httpx.URL(hien).join(ke))
                        if httpx.URL(hien).host != truoc:
                            # Chuyển sang host KHÁC thì bỏ header xác thực. Gửi tiếp token của
                            # host cũ sang host mới là cách rò token kinh điển: chỉ cần một
                            # chuyển hướng do bên kia điều khiển là token đi theo.
                            hd = {k: v for k, v in hd.items()
                                  if k not in ("Authorization", "PRIVATE-TOKEN")}
                            if token:
                                hd.update(header_xac_thuc(hien))
                        continue
                    had_token = any(k in hd for k in _AUTH_HEADERS)
                    if r.status_code == 404 and httpx.URL(hien).host == CLOUD_HOST:
                        raise _with_status(LoiTai(localefmt.chu(
                            "Phiên bản này của gói chưa có hoặc không còn trên máy chủ. Làm mới Javis Store rồi thử lại.",
                            "This version of the pack is not available on the server. Refresh the Javis Store and try again.")),
                            404, had_token)
                    if r.status_code == 404:
                        raise _with_status(LoiTai(localefmt.chu("Không tìm thấy tệp ở địa chỉ này (404)",
                                                           "No file found at this address (404)")), 404, had_token)
                    if r.status_code in (401, 403) and httpx.URL(hien).host == CLOUD_HOST:
                        raise _license_error(r.status_code, had_token)
                    if r.status_code in (401, 403):
                        raise _with_status(LoiTai(localefmt.chu("Không có quyền tải tệp này (%d)",
                                                           "No permission to download this file (%d)") % r.status_code),
                                      r.status_code, had_token)
                    if r.status_code >= 400:
                        raise LoiTai(localefmt.chu(f"Máy chủ trả lỗi {r.status_code}", f"The server returned error {r.status_code}"))
                    # Trần áp theo BYTE THẬT NHẬN ĐƯỢC, không tin Content-Length: header đó do
                    # bên kia khai, và khai một đằng gửi một nẻo là chuyện thường.
                    khoi, tong = [], 0
                    async for mieng in r.aiter_bytes(1 << 16):
                        tong += len(mieng)
                        if tong > tran:
                            raise LoiTai(localefmt.chu(f"Tệp quá lớn, trần {tran // 1024 // 1024}MB",
                                                       f"File too large, limit {tran // 1024 // 1024}MB"))
                        khoi.append(mieng)
                    return b"".join(khoi)
            except httpx.HTTPError as e:
                raise LoiTai(localefmt.chu(f"Không tải được: {type(e).__name__}",
                                           f"Download failed: {type(e).__name__}")) from e
    raise LoiTai(localefmt.chu("Chuyển hướng quá nhiều lần", "Too many redirects"))


def token_cho(url: str) -> str:
    """Token đã lưu cho host của URL này, hoặc chuỗi rỗng.

    Lưu theo HOST chứ không theo từng URL: một token GitHub dùng được cho mọi repo mà nó có
    quyền, nên bắt người dùng dán lại cho từng gói là hành hạ vô ích.

    Token đi bằng HEADER, không bao giờ nhét vào URL. Nhét vào URL thì nó nằm trong argv của
    tiến trình con, trong log của proxy, và trong `Referer` khi có chuyển hướng - đó chính là
    lý do `git_brain._redact` phải tồn tại cho đường git."""
    try:
        import config as cfgmod
        from urllib.parse import urlparse
        host = (urlparse(str(url or "")).hostname or "").lower()
        if not host:
            return ""
        kho = (cfgmod.read_settings().get("packs") or {}).get("tokens") or {}
        return str(kho.get(host) or "")
    except Exception:
        return ""


def header_xac_thuc(url: str) -> dict:
    """Header xác thực cho host này. Rỗng nếu chưa lưu token nào.

    GitHub và GitLab nhận hai kiểu header khác nhau, nên nhận diện theo host. Host lạ thì dùng
    `Authorization: Bearer` vì đó là kiểu phổ biến nhất."""
    tk = token_cho(url)
    if not tk:
        return {}
    from urllib.parse import urlparse
    host = (urlparse(url).hostname or "").lower()
    if "gitlab" in host:
        return {"PRIVATE-TOKEN": tk}
    return {"Authorization": "Bearer " + tk}


def url_zip_github(raw: str) -> str:
    """Đổi vài cách viết quen thuộc thành URL tải thẳng. Không đoán bừa, chỉ nhận dạng rõ ràng.

    Nhận `owner/repo@ref` và link Release của GitHub, vì đó là hai cách người ta hay đưa link
    nhất. Mọi thứ khác giữ nguyên và để `kiem_dia_chi` phán."""
    s = str(raw or "").strip()
    if not s:
        raise LoiTai(localefmt.chu("Chưa nhập địa chỉ", "No address entered"))
    if s.startswith("https://"):
        return s
    if "/" in s and "://" not in s and " " not in s:
        kho, _, ref = s.partition("@")
        if kho.count("/") == 1:
            return f"https://codeload.github.com/{kho}/zip/refs/heads/{ref or 'main'}"
    raise LoiTai(localefmt.chu("Địa chỉ phải là https://, hoặc dạng owner/repository@nhánh",
                               "The address must be https://, or of the form owner/repository@branch"))
