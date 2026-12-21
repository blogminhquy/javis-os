"""Bản mới nhất lấy số LỚN HƠN giữa VERSION và CHANGELOG.md trên GitHub (main._latest_remote_version).

    python tests/run.py phien_ban_moi_nhat

Vì sao file này tồn tại (0.64.69): raw.githubusercontent.com đệm MỖI FILE riêng 5 phút. Ngay
sau khi phát hành 0.64.67, chủ dự án mở trang Cập nhật trên VPS: khung trên (đọc VERSION, còn
số cũ) báo "Đang dùng bản mới nhất (v0.64.66)" và KHÔNG có nút cập nhật, trong khi danh sách
bên dưới (đọc CHANGELOG.md, đã mới) báo "Có bản mới: v0.64.67".

Từ 2026-12-21 hai nguồn đó là bản release_feed.py giữ trên đĩa (VERSION hỏi 6 tiếng một lần, nhật ký chỉ tải khi
VERSION đổi): `/version` không bao giờ tự ra mạng. httpx giả ở đây đếm, và phải đếm ra 0.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import tempfile

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-banmoi-"))

import httpx  # noqa: E402
import main  # noqa: E402

_fails = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        _fails.append(name)


import release_feed  # noqa: E402

DEM = {"mang": 0}


def _changelog(*ver):
    return "# Nhật ký\n\n" + "".join(f"## [{v}] - 2026-09-27\n### Sửa lỗi\n- Sửa {v}.\n\n" for v in ver)


class _Resp:
    status_code, text, content, headers = 404, "", b"", {}


class _FakeClient:
    """Counts requests for the release files. Other callers (the Store's own six-hour check) just get a 404."""
    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def get(self, url, **k):
        if any(x in str(url) for x in ("/VERSION", "CHANGELOG", "ANNOUNCEMENTS")):
            DEM["mang"] += 1
        return _Resp()

    head = post = get


_goc_client, _goc_ver = httpx.AsyncClient, main._read_version


def kept(version, changelog, error=""):
    """What release_feed.py holds on disk after its last check: VERSION, the changelog (None = none), the error."""
    release_feed.forget()
    st = release_feed._load()
    st["version"], st["error"] = version or "", error
    f = release_feed.folder() / "CHANGELOG.md"
    f.parent.mkdir(parents=True, exist_ok=True)
    if changelog is None:
        f.unlink(missing_ok=True)
    else:
        f.write_text(changelog, encoding="utf-8")
    main._CL_REMOTE.update({"at": 0.0, "stamp": None, "releases": [], "err": None})


try:
    httpx.AsyncClient = _FakeClient
    main._read_version = lambda: "0.64.66"

    # ---- 1. Đúng cảnh 27/09: VERSION còn cũ, CHANGELOG đã mới ----
    kept("0.64.66", _changelog("0.64.67", "0.64.66"))
    d = asyncio.run(main.version_info())
    check("VERSION cũ + CHANGELOG mới: có bản mới 0.64.67", d["update_available"] and d["latest"] == "0.64.67")
    check("không báo lỗi khi đã có số từ CHANGELOG", d["error"] is None)

    # ---- 2. Ngược lại: VERSION mới, CHANGELOG còn bản cũ ----
    kept("0.64.67", _changelog("0.64.66"))
    d = asyncio.run(main.version_info())
    check("VERSION mới + CHANGELOG cũ: vẫn có bản mới 0.64.67", d["update_available"] and d["latest"] == "0.64.67")

    # ---- 3. Hai nguồn cùng bằng bản đang cài: không có gì mới ----
    kept("0.64.66", _changelog("0.64.66", "0.64.65"))
    d = asyncio.run(main.version_info())
    check("hai nguồn bằng bản đang cài: không báo bản mới", not d["update_available"] and d["latest"] == "0.64.66")

    # ---- 4. Chưa đọc được VERSION, CHANGELOG có: vẫn biết bản mới ----
    kept("", _changelog("0.64.67"), error="ConnectError: mất mạng")
    d = asyncio.run(main.version_info())
    check("VERSION lỗi mạng: lấy từ CHANGELOG, bỏ lỗi", d["latest"] == "0.64.67" and d["error"] is None)

    # ---- 5. Chưa có gì: trả lỗi, không báo bản mới ----
    kept("", None, error="ConnectError: mất mạng")
    d = asyncio.run(main.version_info())
    check("cả hai hỏng: không có bản mới, có lỗi", not d["update_available"] and d["latest"] is None and d["error"])

    # ---- 6. Máy đã ở bản mới nhất và chưa tải file nào: không lỗi, không bản mới ----
    kept("0.64.66", None)
    d = asyncio.run(main.version_info())
    check("chỉ có VERSION bằng bản đang cài: không báo bản mới, không lỗi",
          not d["update_available"] and d["latest"] == "0.64.66" and d["error"] is None)

    # ---- 7. Gọi dồn dập cũng không ra mạng ----
    kept("0.64.67", _changelog("0.64.67", "0.64.66"))
    for _ in range(30):
        asyncio.run(main.version_info())
    check("30 lần /version liền nhau: không một yêu cầu nào ra mạng", DEM["mang"] == 0)

    # ---- 8. Nút cập nhật dùng CÙNG nguồn khi ghi phiên bản đích ----
    src = (SERVER / "main.py").read_text(encoding="utf-8")
    check("main.py không còn tự tải VERSION: chỉ release_feed.py hỏi",
          "{RELEASE_RAW}/VERSION" not in src and "/main/VERSION" not in src)
finally:
    httpx.AsyncClient, main._read_version = _goc_client, _goc_ver

if _fails:
    print("\nFAIL:", len(_fails), _fails)
    raise SystemExit(1)
