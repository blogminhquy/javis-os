"""Hợp đồng UI cho việc gom Tổng quan/Cài đặt/Cập nhật.

Chạy:
    .venv/Scripts/python.exe server/test_settings_consolidation.py
"""
from _paths import ROOT, SERVER  # noqa: E402,F401  - nạp server/ vào sys.path (xem tests/python/_paths.py)
from pathlib import Path
import re


# 2026-12-13: the Settings, Mascot, Usage and Updates pages moved from console.js to console-settings.js (lazy group
# "settings"); what this test pins about them is read from both files together.
CONSOLE = (ROOT / "dashboard" / "console.js").read_text(encoding="utf-8") + "\n" + (
    ROOT / "dashboard" / "console-settings.js").read_text(encoding="utf-8")
CONSOLE_CSS = (ROOT / "dashboard" / "console.css").read_text(encoding="utf-8")
STYLE = (ROOT / "dashboard" / "style.css").read_text(encoding="utf-8")
MOBILE = (ROOT / "dashboard" / "mobile-chat.js").read_text(encoding="utf-8")

fails = []


def check(name: str, condition: bool) -> None:
    if condition:
        print(f"PASS: {name}")
    else:
        print(f"FAIL: {name}")
        fails.append(name)


rail_block = CONSOLE.split("const RAIL_ITEMS = [", 1)[1].split("];", 1)[0]
# VIEW_META nay dựng từ DANH SÁCH ID (nhãn lấy từ từ điển i18n) chứ không còn là object
# literal kê từng trang. Thứ test này canh - "không còn trang Tổng quan" - vẫn kiểm được, chỉ
# là kiểm trên danh sách id thay vì trên khối object.
meta_block = CONSOLE.split("const VIEW_META = Object.fromEntries(", 1)[1].split("]));", 1)[0]
router_block = CONSOLE.split("function renderPage(id)", 1)[1].split("// Trang Studio", 1)[0]

check("rail không còn tab Tổng quan", '"overview"' not in rail_block)
check("metadata không còn trang Tổng quan", '"overview"' not in meta_block)
check("router không còn render Tổng quan", 'id === "overview"' not in router_block)
boot_block = CONSOLE.split("function boot()", 1)[1]
# Hợp đồng (chủ chốt, 0.9.260): MỞ APP LÀ VÀO MÀN JAVIS, mọi khổ màn hình. 0.9.182 từng cho
# lite-mode/mobile tự nhảy sang Trò chuyện; dùng thật thì rối hơn (mỗi lần tải lại rơi vào một
# trang khác) nên bỏ. Trang Tổng quan cũ cũng không còn chỗ nào trỏ tới.
check("mở app là vào màn Javis, không tự nhảy trang khác",
      'active: "home"' in CONSOLE
      and 'navigateTo("chat")' not in boot_block
      and 'navigateTo("overview")' not in CONSOLE)
# Điều cần canh là deep-link CÒN ĐƯỢC XỬ sau khi vào màn Javis, chứ không phải nó gọi đúng
# hàm nào. Từ 0.30.2 nó gọi openVaultPath: file sửa được thì mở thẳng trình sửa, thư mục mới về
# trang Tệp tin - trước đó thả tất vào thư mục, nên cùng một file .html bấm ở chat thì sửa được
# mà mở tab mới lại không.
check("deep-link file vẫn được ưu tiên sau khi vào Javis",
      'const m = /^#open=(.+)$/' in boot_block and "openVaultPath(decodeURIComponent(m[1]))" in boot_block)
# Soi "wireUpdateManager(el" chứ KHÔNG soi "wireUpdateManager(el)": điều cần canh là trang Cập
# nhật có gọi bộ máy đó hay không, chứ không phải nó truyền mấy tham số. Khoá cả dấu đóng ngoặc
# thì thêm một tham số là test đỏ dù hợp đồng thật không đổi - đúng chuyện xảy ra ở 0.28.1 khi
# nút "Kiểm tra lại" cần thêm hàm nạp lại danh sách.
check("Cập nhật sở hữu khung kiểm tra phiên bản", 'id="updVerUpdate"' in CONSOLE and "wireUpdateManager(el" in CONSOLE)
check("Nhật ký không còn chỉ người dùng sang Tổng quan", "Cập nhật ở mục <b>Tổng quan</b>" not in CONSOLE)
check("Cài đặt có khung đọc giới hạn chiều rộng", ".settings-page { width: min(100%, 960px)" in CONSOLE_CSS)
check("Cài đặt chung có nhóm gập mở", CONSOLE.count('class="settings-group"') >= 3)
check("Trạng thái hệ thống đã vào Cài đặt", 'class="settings-status-grid"' in CONSOLE)
check("Cài đặt có lối tắt Models và Kênh", all(f'data-settings-go="{x}"' in CONSOLE for x in ("models", "channels")))
# 0.58.8: khối này xếp MỘT CỘT. Lưới hai cột cũ làm ô ngắn bị ô dài kéo giãn theo (thẻ giọng
# nói ~1200px cạnh thẻ ảnh đại diện ~150px) nên để lại mảng trống gần một màn hình.
check("quick settings xếp một cột, không còn lưới hai cột",
      ".settings-page .quick-set-body" in STYLE
      and re.search(r"\.settings-page \.quick-set-body \{[^}]*grid-template-columns", STYLE) is None)
check("hàng nhãn + ô chọn xoay thành cột ở màn hẹp",
      re.search(r"@media \(max-width: 700px\) \{\s*\.qs-field \{[^}]*flex-direction: column", STYLE) is not None)
check("mobile không kéo nút cài đặt cũ vào drawer", 'moveEl(document.getElementById("settingsBtn")' not in MOBILE)

if fails:
    raise SystemExit(f"\nFAIL - test_settings_consolidation: {len(fails)} lỗi")
print("\nOK - test_settings_consolidation: tất cả pass")
