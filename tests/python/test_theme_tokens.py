"""Regression: giao diện phải lật đúng giữa tông tối và tông sáng.

Hai lỗi thật ở 0.9.269, cùng một gốc là "gõ cứng thay vì dùng token":

1. CSS tiêm động cho tab Trò chuyện (`_injectChatCss` trong console.js) gõ cứng
   `rgba(24,24,34,.6)` làm nền khung nhập. Tông tối trông tạm được nên không ai để ý,
   tông sáng thì lòi ra một dải xám đen giữa nền giấy trắng.

2. Năm nút phụ ở trang Model viết `style="background:transparent"` thẳng trên thẻ.
   Style inline thắng mọi rule `:hover`, nên rê chuột vào chỉ nửa hiệu ứng chạy: nền giữ
   nguyên trong suốt còn chữ đã đổi sang `var(--on-accent)` - màu dành cho chữ đặt TRÊN
   nền cam đặc. Tông tối `--on-accent` gần đen trên nền tối, tông sáng nó trắng trên nền
   trắng: cả hai đều mất chữ.

Chạy:
    .venv/Scripts/python.exe tests/python/test_theme_tokens.py
"""
import re

from _paths import ROOT, SERVER  # noqa: E402,F401  - nạp server/ vào sys.path

# 2026-12-14: the Models page moved from console.js to console-models.js and the Apps page to console-apps.js (lazy groups "models" and "apps").
CONSOLE_JS = "\n".join([(ROOT / "dashboard" / "console.js").read_text(encoding="utf-8"), (ROOT / "dashboard" / "console-models.js").read_text(encoding="utf-8"), (ROOT / "dashboard" / "console-apps.js").read_text(encoding="utf-8")])
CONSOLE_CSS = (ROOT / "dashboard" / "console.css").read_text(encoding="utf-8")
STYLE = (ROOT / "dashboard" / "style.css").read_text(encoding="utf-8")

fails = []


def check(name: str, condition: bool) -> None:
    print(("PASS: " if condition else "FAIL: ") + name)
    if not condition:
        fails.append(name)


# --- 1. Khối CSS tiêm động của tab Trò chuyện ---------------------------------
_m = re.search(r"function _injectChatCss\(\)[\s\S]*?const css = `([\s\S]*?)`;", CONSOLE_JS)
check("tìm được khối cp-css trong console.js", _m is not None)
CP_CSS = _m.group(1) if _m else ""
# Bỏ chú thích trước khi soi màu: chú thích có quyền nhắc lại giá trị cũ để giải thích
# vì sao nó sai, đó không phải màu đang chạy.
CP_RULES = re.sub(r"/\*[\s\S]*?\*/", "", CP_CSS)

# Màu gõ cứng (#abc, #aabbcc, rgb(), rgba()) không lật theo tông. Khối này chỉ được
# dùng var(--...) hoặc màu trong suốt hoàn toàn.
_hard = [c for c in re.findall(r"#[0-9a-fA-F]{3,8}\b|rgba?\([^)]*\)", CP_RULES)
         if not re.fullmatch(r"rgba?\(\s*0\s*,\s*0\s*,\s*0\s*,\s*0\s*\)", c)]
check(f"cp-css không gõ cứng màu (còn: {_hard})", not _hard)

check("khung nhập ở tab Trò chuyện dùng đúng nền của thanh nhập màn Javis",
      ".chatpage-slot .hud-voice{ background:var(--bg2);" in CP_CSS)
# 0.153.0: the owner approved a rounder composer (18px -> 24px).
check("the Chat page composer has the same corners as the original (24px)",
      re.search(r"\.chatpage-slot \.hud-voice\{[^}]*border-radius:24px", CP_CSS) is not None)

# HAI chỗ đặt chat phải cùng một bộ mặt, nếu không lật tông là thấy ngay chỗ vênh.
# (Trước 0.12.4 có ba: cockpit, tab Trò chuyện, và lớp nổi "phóng to". Lớp nổi đã bỏ - phóng
# to nay là chuyển hẳn sang tab Trò chuyện, xem tests/js/test_chat_zoom_sang_trang.js.)
check("the cockpit composer is still --bg2 with 24px corners",
      re.search(r"\.hud-voice \{[^}]*border-radius: 24px;[^}]*background: var\(--bg2\)", STYLE) is not None)
check("không còn bộ mặt thứ ba đi lạc (lớp nổi đã bỏ)",
      ".chat-stage-body" not in STYLE)


# --- 2. Nút: style inline không được chặn hiệu ứng hover ----------------------
# `background` gõ inline thắng cả `:hover`, nên nút đứng im nền cũ mà chữ vẫn đổi màu
# theo hover -> chữ tàng hình. Nút phụ phải dùng class .ghost (có rule hover riêng).
# Chỉ soi thẻ <button>: div/iframe gõ nền inline thì không có hover nên vô hại.
_inline_bg = re.findall(r'<button[^>]*style="[^"]*background\s*:[^"]*"', CONSOLE_JS)
check(f"không nút nào gõ background inline (còn: {_inline_bg})", not _inline_bg)

check("class .ghost có rule hover riêng, đủ đè lên .gcard-btn:hover",
      ".gcard-btn.ghost:hover" in CONSOLE_CSS)
check("class .ghost để chữ ở màu đọc được, không mượn --on-accent",
      re.search(r"\.gcard-btn\.ghost \{[^}]*color: var\(--text2\)", CONSOLE_CSS) is not None
      and re.search(r"\.gcard-btn\.ghost:hover \{[^}]*color: var\(--text\)", CONSOLE_CSS) is not None)

# Năm nút từng dính lỗi - chốt lại là chúng đi đường .ghost.
for marker in ('data-oauth-browser="1"', 'data-oauth-disc="1"', 'id="cliLogout"', 'id="cliRecheck"'):
    _line = next((l for l in CONSOLE_JS.splitlines() if marker in l and "<button" in l), "")
    check(f"nút {marker} dùng class ghost", "gcard-btn ghost" in _line)
check('nút "Ngắt" của provider dùng key cũng dùng class ghost',
      'class="gcard-btn ghost" data-disc=' in CONSOLE_JS)

# Nút disabled: rê chuột vào không được tô cam (tô cam xong chữ đổi màu trong khi
# opacity hạ xuống là đọc không ra).
check("nút disabled giữ nguyên bộ mặt khi rê chuột", ".gcard-btn:disabled:hover" in CONSOLE_CSS)


# --- 3. Token phải CÓ THẬT trong bảng màu ------------------------------------
# Lỗi thật 0.63.2, chủ dự án báo 2026-09-22 ("chữ phân quyền hơi bị chìm"): chip Toàn quyền
# viết `color: var(--warn)`, mà bảng màu chỉ có --warn-ink / --warn-line / --warn-wash, không
# có --warn trần. Trình duyệt gặp giá trị không giải được thì BỎ LUÔN cả dòng khai báo, nên
# chip nguy hiểm nhất trông y hệt chip thường - hỏng trong im lặng, không lỗi, không cảnh báo.
# Cùng kiểu đó, `var(--danger)` cũng không tồn tại.
#
# Quét phần giao diện của trang Coding và hộp chọn thư mục (mã của chính nhóm lỗi này). Cả kho
# CSS còn vài token chưa khai nữa, nhưng phần lớn có giá trị lui `var(--x, #abc)` nên vẫn ra
# màu; dọn hết là một việc riêng, không gộp vào đây.
_KHAI = set(re.findall(r"(--[a-zA-Z0-9_-]+)\s*:", STYLE + CONSOLE_CSS))
_KHOI = re.sub(r"/\*[\s\S]*?\*/", "", CONSOLE_CSS + STYLE)
for _ten, _mau in (("chip trang Coding", r"\.cd-[a-z-]+[^{}]*\{[^}]*\}"),
                   ("hộp chọn thư mục", r"\.(?:fm|fp)-[a-z-]+[^{}]*\{[^}]*\}")):
    _dung = set()
    for _r in re.findall(_mau, _KHOI):
        # Bỏ qua var() có giá trị lui (var(--x, #abc)): thiếu token thì vẫn ra đúng màu.
        _dung |= set(re.findall(r"var\((--[a-zA-Z0-9_-]+)\s*\)", _r))
    _thieu = sorted(_dung - _KHAI)
    check(f"{_ten}: mọi token màu đều có thật trong bảng màu (thiếu: {_thieu})", not _thieu)
    check(f"{_ten}: vòng quét THẬT SỰ thấy token (regex chưa hỏng)", len(_dung) > 5)


# 2026-11-30 (owner, dark-theme screenshot of the Chatbot channel picker): --panel-solid on the dark theme was
# rgba(..., 0.97), so the page below showed through every popup, drawer and bottom sheet. A "solid" panel has to be
# solid on BOTH themes: no rgba/hsla with alpha under 1, no #RGBA/#RRGGBBAA under full, no `transparent`.
_SOLID = re.findall(r"--panel-solid:\s*([^;]+);", re.sub(r"/\*[\s\S]*?\*/", "", STYLE))
check(f"--panel-solid is declared on the dark and the light theme (found {len(_SOLID)})", len(_SOLID) >= 2)


def _alpha_below_one(alpha: str) -> bool:
    """An alpha written as 0.97, .97 or 97%. One that is not a plain number (var(), calc()) counts as see-through: the
    check cannot prove it solid, so it fails loudly instead of passing quietly."""
    a = alpha.strip()
    try:
        return (float(a[:-1]) / 100 if a.endswith("%") else float(a)) < 1
    except ValueError:
        return True


def _see_through(value: str) -> bool:
    v = value.strip().lower()
    if v == "transparent":
        return True
    if v.startswith("color-mix("):
        return "transparent" in v           # a colour mixed with transparent lets the page through
    m = re.match(r"(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch)\(([^)]*)\)", v)
    if m:
        inner = m.group(1)
        if "/" in inner:                    # modern syntax: rgb(10 14 26 / .97)
            return _alpha_below_one(inner.split("/", 1)[1])
        parts = [x.strip() for x in inner.split(",") if x.strip()]
        return len(parts) == 4 and _alpha_below_one(parts[3])
    if re.fullmatch(r"#[0-9a-f]{8}", v):
        return v[-2:] != "ff"
    if re.fullmatch(r"#[0-9a-f]{4}", v):
        return v[-1] != "f"
    return False


check(f"--panel-solid is really solid on every theme (values: {_SOLID})",
      bool(_SOLID) and not any(_see_through(v) for v in _SOLID))
check("CANARY: the opacity check catches every way of writing a see-through colour and lets solid ones pass",
      all(_see_through(x) for x in ("rgba(10, 14, 26, 0.97)", "rgb(10 14 26 / .97)", "rgba(10 14 26 / 97%)",
                                    "hsl(225 44% 7% / 0.9)", "color-mix(in srgb, #0a0e1a 97%, transparent)",
                                    "rgba(10, 14, 26, var(--a))", "#0a0e1a7f", "#0a08", "transparent"))
      and not any(_see_through(x) for x in ("#0a0e1a", "#ffffff", "#0a0e1aff", "#fff", "rgb(10, 14, 26)",
                                             "rgb(10 14 26 / 1)", "rgba(10, 14, 26, 100%)",
                                             "color-mix(in srgb, #0a0e1a 90%, #ffffff)")))

if fails:
    raise SystemExit(f"\nFAIL - test_theme_tokens: {len(fails)} lỗi")
print("\nOK - test_theme_tokens: tất cả pass")
