"""Công cụ TUỲ CHỌN: trình duyệt cài bằng nút bấm, không nhét sẵn vào ảnh (0.57.23).

    python tests/run.py cong_cu_tuy_chon

Chủ dự án 15/09: "về phần trình duyệt lên vps thì anh muốn có nút cài đặt ở trong phần plugin
để khiến đây là 1 lựa chọn, và khởi đầu khi cài đặt hermes agent cũng đưa ra các lựa chọn có
cài các tool hay không, anh nghĩ javis cũng nên như thế".

Ràng buộc không lách được, và nó quyết định cách chia:
  - Trong Docker, Javis chạy bằng user `javis` không phải root, mã nguồn để chỉ đọc. Nên phần
    cần `apt-get` (thư viện hệ thống cho Chromium) BẮT BUỘC nằm trong ảnh - Dockerfile lo, để
    riêng một lớp đo được. CI đo thật: 108 MB trên ảnh 1824 MB.
  - Bản thân trình duyệt thì KHÔNG vào ảnh: tải lúc chạy vào `STATE_DIR/browsers`, tức trên ổ
    gắn ngoài, nên sống qua mỗi lần cập nhật thay vì phải tải lại cả trăm MB.

Và một chốt dễ bỏ sót: máy cá nhân thường đã có sẵn Google Chrome, Playwright lái được luôn.
Mời họ tải thêm một bản Chromium nữa là mời một việc vô nghĩa, nên phải DÒ trước khi mời.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import re
import tempfile

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-congcu-"))

import optional_tools as ct  # noqa: E402

_fails = []


def check(name, cond, extra=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or extra is None else f"  [{extra}]"))
    if not cond:
        _fails.append(name)


# ---- 1. Trạng thái đọc được, và không mời cài thừa ----
d = ct.trang_thai("browser")
check("trả về đủ thứ để vẽ một thẻ",
      all(k in d for k in ("id", "ten", "mo_ta", "trang_thai", "ly_do", "go_duoc", "dung_luong_uoc")))
check("trạng thái là một trong ba giá trị đã định",
      d["trang_thai"] in ("san_sang", "chua_cai", "dang_cai"), d["trang_thai"])
check("có lý do bằng LỜI cho người đọc, không phải mã máy", len(d["ly_do"]) > 15)
check("công cụ lạ thì báo lỗi rõ, không nổ", ct.trang_thai("khong-co-that").get("ok") is False)
# 2026-12-31: two offline ears are declared, a machine is offered one of them (`_listed`, test_tiny_ear.py).
check("danh sách trả về mọi công cụ đang khai, trừ một trong hai bộ nghe offline",
      len(ct.danh_sach()) == len(ct.CONG_CU) - 1 and len({"tiny_ear", "local_ear"} & {d["id"] for d in ct.danh_sach()}) == 1)

# Máy nào có sẵn Chrome/Chromium thì PHẢI báo sẵn sàng, không mời tải.
he_thong = ct._chrome_he_thong()
if he_thong:
    check("máy đã có trình duyệt -> báo sẵn sàng, KHÔNG mời tải",
          d["trang_thai"] == "san_sang" and he_thong in d["ly_do"])
    check("không cho gỡ trình duyệt của HỆ THỐNG (Javis không đặt nó vào đó)", d["go_duoc"] is False)
else:
    check("máy chưa có gì -> mời cài", d["trang_thai"] == "chua_cai")

# ---- 2. Gỡ: chỉ đụng bản Javis tự tải ----
r = ct.go("browser")
check("chưa tải gì mà bấm gỡ thì từ chối kèm lý do",
      r["ok"] is False and "để gỡ" in r["error"])
check("gỡ công cụ lạ cũng từ chối gọn", ct.go("khong-co-that").get("ok") is False)

# ---- 3. Nơi tải phải nằm trên ổ GẮN NGOÀI, không phải cache tạm ----
check("tải vào STATE_DIR/browsers (sống qua mỗi lần cập nhật)",
      ct.BROWSERS_DIR.name == "browsers" and str(ct.BROWSERS_DIR).startswith(os.environ["JAVIS_STATE_DIR"]))
check("dùng đúng biến môi trường Playwright hiểu", ct.ENV_BROWSERS_PATH == "PLAYWRIGHT_BROWSERS_PATH")
check("có trần thời gian, không tải treo vô hạn", ct.TAI_TIMEOUT > 0)

# ---- 4. Trình duyệt mặc định phải ĐÚNG THEO MÁY ----
# Đặt sai chỗ này là connector đi tìm Google Chrome trên một container Debian rồi chết với câu
# lỗi không ai đoán ra.
md = ct.trinh_duyet_mac_dinh()
check("giá trị mặc định là chrome, msedge hoặc chromium", md in ("chrome", "msedge", "chromium"), md)
if he_thong:
    _ten_he_thong = os.path.basename(he_thong).lower()
    _ky_vong = "msedge" if "edge" in _ten_he_thong else ("chromium" if "chromium" in _ten_he_thong else "chrome")
    check("máy có trình duyệt hệ thống -> chọn đúng kênh tương ứng (khỏi tải gì)", md == _ky_vong, (he_thong, md))
else:
    check("máy không có gì -> mặc định chromium (bản Javis tải)", md == "chromium")
# Máy Windows chỉ có Edge (PR 2254): trước đây trả cứng `chrome`, Playwright MCP báo thiếu Chrome.
# Giả lập từng loại trình duyệt hệ thống, chưa tải gì, để không phụ thuộc máy chạy test.
_goc_he_thong, _goc_da_tai = ct._chrome_he_thong, ct._da_tai
try:
    ct._da_tai = lambda: ""
    for _duong, _kenh in (
        (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", "msedge"),
        ("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge", "msedge"),
        ("/usr/bin/microsoft-edge", "msedge"),
        (r"C:\Program Files\Google\Chrome\Application\chrome.exe", "chrome"),
        ("/usr/bin/chromium-browser", "chromium"),
        ("", "chromium"),
    ):
        ct._chrome_he_thong = lambda d=_duong: d
        _ten = _duong.replace("\\", "/").rsplit("/", 1)[-1] or "(không có)"
        check(f"{_ten} -> kênh {_kenh}", ct.trinh_duyet_mac_dinh() == _kenh, ct.trinh_duyet_mac_dinh())
finally:
    ct._chrome_he_thong, ct._da_tai = _goc_he_thong, _goc_da_tai

env = ct.env_playwright()
check("env luôn nói rõ dùng trình duyệt nào", env.get("PLAYWRIGHT_MCP_BROWSER") == md)
check("chưa tải thì KHÔNG đặt đường dẫn kho trình duyệt (để Playwright tự lo)",
      ct.ENV_BROWSERS_PATH not in env or ct._da_tai())

# ---- 5. Hub phải truyền env đó cho tiến trình Playwright ----
ms = open(os.path.join(ROOT, "server", "mcp_store.py"), encoding="utf-8").read()
# `lenh` là lệnh SAU KHI đã đổi lệnh mặc định cũ sang lệnh hiện hành (`lenh_cu`, 0.82.0).
check("mcp_store nhận biết connector Playwright theo LỆNH, không theo id",
      re.search(r'if "playwright" in \(str\(lenh', ms) is not None)
check("và hỏi optional_tools chứ không tự biết tên biến của một connector",
      "optional_tools.env_playwright()" in ms)
check("dùng setdefault: người dùng tự chọn trong form thì KHÔNG bị đè",
      re.search(r"env_playwright\(\)\.items\(\):\s*\n\s*env\.setdefault", ms) is not None)

# ---- 6. Đường HTTP: đòi phiên thật, không nhận API token ----
rt = open(os.path.join(ROOT, "server", "routes", "tools.py"), encoding="utf-8").read()
check("cả ba endpoint đều kiểm phiên đăng nhập", rt.count("_DEPS.co_phien(request)") == 3)
check("cài chạy NỀN rồi trả về ngay (không giữ kết nối HTTP chờ tải cả trăm MB)",
      "bat_dau_cai" in rt and "trả về ngay" in rt)
mn = open(os.path.join(ROOT, "server", "main.py"), encoding="utf-8").read()
check("đăng ký bằng phiên cookie, giống trang Gói",
      re.search(r"tools_routes\.register\(app, tools_routes\.ToolsDeps\(\s*\n\s*co_phien=lambda r: cfgmod\.valid_session", mn) is not None)

# ---- 7. Task tải phải được GIỮ REF (bài học 0.57.18) ----
check("giữ ref mạnh cho task tải, không thả trôi cho bộ gom rác nuốt",
      "_TASKS.add(t)" in open(os.path.join(ROOT, "server", "optional_tools.py"), encoding="utf-8").read())

# ---- 8. Dockerfile: thư viện vào ảnh, TRÌNH DUYỆT thì không ----
df = open(os.path.join(ROOT, "Dockerfile"), encoding="utf-8").read()
check("ảnh có thư viện hệ thống cho Chromium", "playwright@latest install-deps chromium" in df)
check("để RIÊNG một lớp và tắt được bằng build-arg",
      "ARG WITH_BROWSER_DEPS=1" in df and 'if [ "$WITH_BROWSER_DEPS" = "1" ]' in df)
check("CANARY: KHÔNG tải trình duyệt vào ảnh (đó là việc của nút bấm)",
      not re.search(r"playwright.*install\s+(--only-shell\s+)?chromium(?!\s*-deps)", df.replace("install-deps", "install_deps")))

# ---- 9. Giao diện: nút ở trang Công cụ, nhắc ở form Kết nối, hỏi ở trình hướng dẫn ----
# 2026-12-14: the Models page moved from console.js to console-models.js and the Apps page to console-apps.js (lazy groups "models" and "apps").
cs = "\n".join([open(os.path.join(ROOT, "dashboard", "console.js"), encoding="utf-8").read(), open(os.path.join(ROOT, "dashboard", "console-models.js"), encoding="utf-8").read(), open(os.path.join(ROOT, "dashboard", "console-apps.js"), encoding="utf-8").read()])
# 2026-11-20: the block became the "Software on this machine" view of the Plugins page.
check("trang Công cụ có mục phần mềm trên máy", 'k: "machine"' in cs and "function drawMachine(host)" in cs)
check("form đấu Playwright nhắc khi máy còn thiếu", "warnMissingTool" in cs and 'id="ctNhac"' in cs)
check("nhắc cũng nhận biết theo LỆNH, khớp với phía server",
      'cmdText.indexOf("playwright")' in cs)
check("chỉ hỏi lại tiến độ khi ĐANG tải, không quay vòng vô ích",
      re.search(r"if \(installing\) _ctTimer = setTimeout", cs) is not None)

ap = open(os.path.join(ROOT, "dashboard", "app.js"), encoding="utf-8").read()
ix = open(os.path.join(ROOT, "dashboard", "index.html"), encoding="utf-8").read()
# 0.375.0: the server downloads on first start, so the wizard no longer asks (fewer settings).
check("setup wizard no longer asks about the browser",
      "wzCtBrowser" not in ix and "wzCongCu" not in ix and "wzCtBrowser" not in ap)

# ---- 9b. First-start download (0.375.0) ----
import asyncio  # noqa: E402

_orig = (ct.duong_dan_chrome, ct.shutil.which, ct._chay_tai)
os.environ.pop("JAVIS_SKIP_BROWSER", None)
os.environ.pop("JAVIS_BROWSER_DEPS", None)
ct.REMOVED_MARKER.unlink(missing_ok=True)
ct.duong_dan_chrome = lambda: ""
ct.shutil.which = lambda name: "/usr/bin/npx" if name == "npx" else None
check("bare machine with npx: download runs", ct.auto_install_skip_reason() == "")

ct.duong_dan_chrome = lambda: "/opt/google/chrome/chrome"
check("system Chrome present: no download", "already present" in ct.auto_install_skip_reason())
ct.duong_dan_chrome = lambda: ""

os.environ["JAVIS_SKIP_BROWSER"] = "1"
check("JAVIS_SKIP_BROWSER turns it off", "JAVIS_SKIP_BROWSER" in ct.auto_install_skip_reason())
os.environ.pop("JAVIS_SKIP_BROWSER")

os.environ["JAVIS_BROWSER_DEPS"] = "0"
check("image without the system libraries: no download", "libraries" in ct.auto_install_skip_reason())
os.environ.pop("JAVIS_BROWSER_DEPS")

ct.shutil.which = lambda name: None
check("no npx: skipped quietly, the button explains", "npx" in ct.auto_install_skip_reason())
ct.shutil.which = lambda name: "/usr/bin/npx" if name == "npx" else None

# Remove leaves a marker so the next start does not download again; a manual install clears it.
ct.BROWSERS_DIR.mkdir(parents=True, exist_ok=True)
(ct.BROWSERS_DIR / "chromium_headless_shell-1248").mkdir(exist_ok=True)
check("remove succeeds", ct.go("browser").get("ok") is True)
check("remove writes the opt-out marker", ct.REMOVED_MARKER.exists())
check("after remove: no automatic download", "removed" in ct.auto_install_skip_reason())

ran, refreshed = [], []


async def _fake_run(tool):
    ran.append(tool)
    ct._viec[tool] = {"dang_chay": False, "loi": ""}

ct._chay_tai = _fake_run
check("skipped download does not run the installer",
      asyncio.run(ct.auto_install_browser(lambda: refreshed.append(1))).startswith("skipped") and not ran)


async def _manual_then_auto():
    ct.bat_dau_cai("browser")       # manual install clears the marker
    await asyncio.sleep(0)
    return await ct.auto_install_browser(lambda: refreshed.append(1))

ran.clear()
out = asyncio.run(_manual_then_auto())
check("manual install clears the marker", not ct.REMOVED_MARKER.exists())
check("successful download refreshes the hub", out == "installed" and refreshed == [1], out)


async def _fail(tool):
    ct._viec[tool] = {"dang_chay": False, "loi": "network down"}

ct._chay_tai = _fail
refreshed.clear()
out = asyncio.run(ct.auto_install_browser(lambda: refreshed.append(1)))
check("failed download is reported, hub untouched", out.startswith("failed") and not refreshed, out)

ct.duong_dan_chrome, ct.shutil.which, ct._chay_tai = _orig
ct._viec.clear()

tr = open(os.path.join(ROOT, "server", "routes", "tools.py"), encoding="utf-8").read()
check("download starts from a startup hook, never at import (tests import main.py)",
      '@app.on_event("startup")' in tr and "auto_install_browser(on_ready=_DEPS.lam_moi_hub)" in tr)
check("Dockerfile tells the server when the image lacks the libraries",
      "ENV JAVIS_BROWSER_DEPS=${WITH_BROWSER_DEPS}" in df)
pp = open(os.path.join(ROOT, "tests", "python", "_paths.py"), encoding="utf-8").read()
check("tests never download a real browser", '_os.environ["JAVIS_SKIP_BROWSER"] = "1"' in pp)

# ---- 10. Chữ hiện cho người dùng phải có dấu, và không có em dash ----
import json  # noqa: E402
vi = json.load(open(os.path.join(ROOT, "dashboard", "i18n", "vi.json"), encoding="utf-8"))
en = json.load(open(os.path.join(ROOT, "dashboard", "i18n", "en.json"), encoding="utf-8"))
khoa = [k for k in vi if k.startswith("cs.ct_")]
check("có đủ chuỗi cho cả hai ngôn ngữ", len(khoa) >= 10 and all(k in en for k in khoa), len(khoa))
check("chuỗi tiếng Việt CÓ DẤU", any(re.search(r"[ạảãáàâăêôơưđ]", vi[k], re.I) for k in khoa))
check("không có em dash trong chuỗi mới",
      not any("\u2014" in vi[k] or "\u2014" in en[k] for k in khoa))

print(("\n%d FAIL" % len(_fails)) if _fails else "\nTat ca OK")
raise SystemExit(1 if _fails else 0)
