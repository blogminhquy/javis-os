"""Công cụ TUỲ CHỌN: thứ Javis dùng được nhưng không nhét sẵn vào bản cài.

Vì sao có tầng này
------------------
Trình duyệt để Javis tự kiểm thử giao diện nặng cả trăm MB, mà phần lớn người dùng Javis không
lập trình và không bao giờ cần tới. Nhét sẵn vào ảnh Docker là bắt tất cả mọi người trả tiền
băng thông và ổ đĩa cho một tính năng của thiểu số, mỗi lần cập nhật một lần. Bỏ hẳn thì người
cần lại không có đường nào lấy.

Đường thứ ba, mượn đúng cách Hermes Agent làm (`--skip-browser`, `--ensure browser`): một DANH
SÁCH CÓ TÊN các công cụ tuỳ chọn, bỏ qua lúc đầu được, cài bổ sung sau bằng một nút bấm.

Ranh giới không lách được
-------------------------
Trong Docker, Javis chạy bằng user `javis` (uid 10001), mã nguồn để chỉ đọc. Nên phần nào cần
`apt-get` thì PHẢI nằm sẵn trong ảnh (Dockerfile lo, xem lớp WITH_BROWSER_DEPS); ở đây chỉ làm
được phần tải về thư mục ghi được. Chia đúng như vậy thì ảnh chỉ nặng thêm phần thư viện, còn
bản thân trình duyệt chỉ tải khi có người bấm.

Tải vào `STATE_DIR/browsers` chứ không vào cache mặc định của người dùng: STATE_DIR nằm trên ổ
gắn ngoài, nên bản tải về SỐNG QUA mỗi lần cập nhật. Để trong `~/.cache` thì cứ dựng lại
container là mất, và người dùng phải tải lại cả trăm MB mà không hiểu vì sao.

Default download on first start (0.375.0)
-----------------------------------------
The owner decided on 2026-10-28 that a browser is part of the basic experience (mbasic is gone,
so reading pages and the Facebook plugins need a real one), so the button is no longer the only
way in: `auto_install_browser()` runs once per server start and downloads the same headless
shell in the background when the machine has nothing Javis can drive. It still stays out of the
Docker image: in STATE_DIR it survives updates. The download no longer has to match the Playwright
version the MCP runs: since 16/11/2026 Javis hands the MCP the exact file (`executable_env()`),
because the two drifted apart and broke every Playwright call. It skips when a system Chrome/Edge exists, when the user pressed Remove
(marker file), when JAVIS_SKIP_BROWSER is set, and when the image was built without the system
libraries (JAVIS_BROWSER_DEPS=0), since the download could not run there anyway.

The light offline ear comes the same way (`auto_install_ear`, 2026-12-31, the owner's decision: dictation works on a new
machine without a key), and there the background job also fetches what a Javis update changed.
"""
from __future__ import annotations

import asyncio
import os
import platform
import shutil
import sys
import time
from pathlib import Path


import winproc
import localefmt
from config import STATE_DIR

# Nơi tải trình duyệt về. Playwright đọc biến môi trường này cho cả lúc tải lẫn lúc chạy, nên
# connector Playwright phải được truyền ĐÚNG biến này thì mới tìm thấy bản đã tải.
BROWSERS_DIR = STATE_DIR / "browsers"
ENV_BROWSERS_PATH = "PLAYWRIGHT_BROWSERS_PATH"

# Thư mục thư viện Python mà mục "Thư viện lái trình duyệt (playwright)" từng cài vào, phục vụ
# DUY NHẤT model ChatGPT Web. Model đó gỡ ở 0.64.20, nên thư mục này (chừng 140 MB) thành rác
# trên ổ gắn ngoài. Giữ lại đường dẫn chỉ để `don_thu_vien_cu()` dọn nó.
PYLIBS_DIR = STATE_DIR / "pylibs"

# Written by `go()`, cleared by a manual install. Lives OUTSIDE BROWSERS_DIR because `go()` deletes
# that whole folder. Without it, the next start would download again what the user just removed.
REMOVED_MARKER = STATE_DIR / "browser-removed"
ENV_SKIP = "JAVIS_SKIP_BROWSER"
ENV_DEPS = "JAVIS_BROWSER_DEPS"   # set by the Dockerfile from the WITH_BROWSER_DEPS build-arg

# Trần thời gian tải. Mạng VPS chậm vẫn phải xong trong chừng này, còn treo lâu hơn là hỏng
# thật chứ không phải chậm - và treo im vô hạn là kiểu lỗi tệ nhất (không kết quả, không lỗi).
TAI_TIMEOUT = 900.0

_LOG_TRAN = 4000          # giữ bao nhiêu ký tự log cuối để hiện trên màn hình
_viec: dict = {}          # id công cụ -> trạng thái lần cài đang chạy
_TASKS: set = set()       # giữ ref mạnh, không để bộ gom rác nuốt task đang tải


def _mo_ta_trinh_duyet() -> dict:
    return {
        "id": "browser",
        "ten": localefmt.chu("Trình duyệt (Chromium)", "Browser (Chromium)"),
        "mo_ta": localefmt.chu("Cho Javis tự mở trang, chụp màn hình và kiểm thử giao diện sau khi sửa code. "
                               "Cần cho kết nối Playwright.",
                               "Lets Javis open pages, take screenshots and test the interface after editing code. "
                               "Needed for the Playwright connection."),
        "dung_luong_uoc": localefmt.chu("khoảng 100 MB", "about 100 MB"),
    }


def _describe_full_browser() -> dict:
    return {
        "id": "browser_full",
        "ten": localefmt.chu("Chromium bản đầy đủ", "Full Chromium"),
        "mo_ta": localefmt.chu("Để cài tiện ích vào trang Trình duyệt, việc bản nhẹ không làm được.",
                               "Lets the Browser page run extensions, which the light version cannot."),
        "dung_luong_uoc": localefmt.chu("tải khoảng 210 MB, chiếm khoảng 430 MB", "about 210 MB to download, 430 MB on disk"),
    }


def _mo_ta_tai_offline() -> dict:
    import local_stt
    return local_stt.describe()


def _describe_tiny_ear() -> dict:
    import tiny_ear
    return tiny_ear.describe()


# 0.435.0: the offline ear (`local_stt`) is the second optional tool. Its own module says how it is checked, installed
# and removed; the branches below only route to it.
# `browser_full`: the whole Chromium, for extensions on the Browser page. It sits next to the headless shell of `browser`
# in BROWSERS_DIR; removing it leaves the shell alone.
# `tiny_ear` (2026-12-31): the light offline ear that took the place of `local_ear` (Whisper) for people who speak
# Vietnamese. `_listed` says who still sees Whisper.
CONG_CU = {"browser": _mo_ta_trinh_duyet, "browser_full": _describe_full_browser, "tiny_ear": _describe_tiny_ear,
           "local_ear": _mo_ta_tai_offline}


def _listed(tool: str) -> bool:
    """Whether the page offers this tool on this machine."""
    if tool not in ("tiny_ear", "local_ear"):
        return True
    import local_stt
    import tiny_ear
    if tool == "tiny_ear":
        return tiny_ear.supported()
    # Whisper: where the owner has it already, where the light ear has no build, and with an interface that is not Vietnamese,
    # because its reader may speak any of the languages only Whisper hears.
    return local_stt.ROOT.exists() or not tiny_ear.supported() or localefmt.ngon_ngu_giao_dien() != "vi"


# ─────────────────────────── dò xem đã có gì chưa ───────────────────────────

def _chrome_he_thong() -> str:
    """Đường dẫn Google Chrome / Edge có sẵn trên máy, rỗng nếu không có.

    Máy cá nhân (Windows, macOS) gần như luôn có sẵn Chrome, và Playwright lái được nó qua
    `channel: chrome` mà KHÔNG phải tải gì. Máy chủ Linux thì gần như không bao giờ có. Dò
    trước khi mời tải là để người dùng máy cá nhân không phải tải thừa cả trăm MB.
    """
    he = platform.system().lower()
    ung_vien = []
    if he == "windows":
        for goc in (os.getenv("PROGRAMFILES"), os.getenv("PROGRAMFILES(X86)"),
                    os.getenv("LOCALAPPDATA")):
            if goc:
                ung_vien += [Path(goc) / "Google/Chrome/Application/chrome.exe",
                             Path(goc) / "Microsoft/Edge/Application/msedge.exe"]
    elif he == "darwin":
        ung_vien = [Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
                    Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")]
    else:
        for ten in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge"):
            p = shutil.which(ten)
            if p:
                return p
        return ""
    for p in ung_vien:
        try:
            if p.is_file():
                return str(p)
        except OSError:
            pass
    return ""


# Một lần `playwright install chromium` để lại HAI thư mục, không phải một, và hai file chạy
# mang TÊN KHÁC NHAU:
#
#     browsers/chromium-1194/chrome-linux/chrome
#     browsers/chromium_headless_shell-1194/chrome-linux/headless_shell
#
# Đây là gốc của lỗi chủ repo báo 22/09: `_da_tai()` cũ trả về thư mục ĐẦU TIÊN mà `iterdir()`
# đưa ra (thứ tự trên đĩa, không đoán trước được), rồi chỗ dò file chạy chỉ tìm mỗi tên
# `chrome`. Rơi vào thư mục headless_shell là không thấy gì, nên trang Công cụ báo "Sẵn sàng"
# còn chỗ dùng thật báo "Chưa có trình duyệt nào Javis lái được" - cùng một máy, hai câu trả
# lời ngược nhau.
# Đường dẫn QUEN, thử trước vì nó nhanh (vài lần `is_file`). Bản đầy đủ trước, bản headless
# rút gọn sau, ba hệ điều hành trong cùng một danh sách - một thư mục build chỉ chứa đúng một
# trong số này nên không cần hỏi đang chạy hệ nào.
_BINARY_TRONG_BUILD = (
    "chrome-linux/chrome",
    "chrome-win/chrome.exe",
    "chrome-mac/Chromium.app/Contents/MacOS/Chromium",
    "chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing",
    "chrome-mac-x64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing",
    "chrome-linux/headless_shell",
    "chrome-win/headless_shell.exe",
    "chrome-mac/headless_shell",
    # Playwright 1.57+ tải bản headless của Chrome for Testing: thư mục và file đổi tên hẳn
    # (`chromium_headless_shell-1248/chrome-headless-shell-linux64/chrome-headless-shell`).
    "chrome-headless-shell-linux64/chrome-headless-shell",
    "chrome-headless-shell-linux-arm64/chrome-headless-shell",
    "chrome-headless-shell-win64/chrome-headless-shell.exe",
    "chrome-headless-shell-mac-arm64/chrome-headless-shell",
    "chrome-headless-shell-mac-x64/chrome-headless-shell",
)

# TÊN file chạy. Đây mới là thứ bền: thư mục bọc ngoài đổi theo bản Playwright và theo kiến
# trúc máy (`chrome-linux`, `chrome-linux64`, `chrome-linux-arm64`... - đọc thẳng trong
# playwright-core mới thấy đủ). Tên file thì bền hơn nhưng KHÔNG bất biến: Playwright 1.57+ đổi
# `headless_shell` thành `chrome-headless-shell`, và thiếu tên đó trong danh sách là trang Công cụ
# báo "thiếu file chạy, bản tải về hỏng dở" trên một bản cài đầy đủ chạy được (báo lỗi 14/10/2026,
# Playwright 1.64, headless shell 1248). Thêm tên mới khi Playwright đổi, đừng thay tên cũ: máy
# còn bản cài cũ vẫn phải nhận ra.
_TEN_FILE_CHAY = ("chrome", "chrome.exe", "headless_shell", "headless_shell.exe", "Chromium",
                  "chrome-headless-shell", "chrome-headless-shell.exe", "Google Chrome for Testing")

# Trần độ sâu khi quét. Bố cục sâu nhất đang biết là bản macOS:
# chrome-mac/Chromium.app/Contents/MacOS/Chromium = 5 cấp. Có trần để một thư mục rác khổng lồ
# nằm nhầm chỗ không kéo cả trang Models đứng hình.
_SAU_QUET = 6


def _binary_trong(thu_muc: Path) -> str:
    """File chạy được bên trong MỘT thư mục build của Playwright, rỗng nếu không có.

    HAI vòng, và vòng thứ hai là lý do 0.64.10 tồn tại. 0.64.9 chỉ có vòng một - một danh sách
    đường dẫn gõ cứng - nên chủ repo cập nhật xong vẫn thấy y nguyên câu "chưa có trình duyệt":
    máy họ để file chạy ở một bố cục không nằm trong danh sách đó. Gõ cứng đường dẫn của một
    thứ người khác sinh ra là cược rằng họ không bao giờ đổi, mà Playwright thì đã đổi vài lần
    (thêm bản headless_shell, tách thư mục theo kiến trúc máy).

    Nên khi vòng một không thấy gì, quét thật thư mục tìm ĐÚNG TÊN file chạy. Chậm hơn, nhưng
    chỉ chạy đúng lúc cách nhanh đã thất bại, và nó không phụ thuộc vào việc đoán đúng tương lai.
    """
    for ten in _BINARY_TRONG_BUILD:
        try:
            p = thu_muc / ten
            if p.is_file():
                return str(p)
        except OSError:
            pass

    goc = len(thu_muc.parts)
    tim_thay = ""
    try:
        for p in thu_muc.rglob("*"):
            if len(p.parts) - goc > _SAU_QUET:
                continue
            if p.name not in _TEN_FILE_CHAY:
                continue
            try:
                if not p.is_file():
                    continue
            except OSError:
                continue
            # `chrome` được ưu tiên hơn `headless_shell`: bản đầy đủ chạy được cả có cửa sổ lẫn
            # ẩn, bản rút gọn chỉ chạy ẩn. Thấy bản đầy đủ thì lấy luôn, còn bản rút gọn thì
            # giữ lại rồi tìm tiếp.
            if p.name in ("chrome", "chrome.exe", "Chromium", "Google Chrome for Testing"):
                return str(p)
            tim_thay = tim_thay or str(p)
    except OSError:
        pass
    return tim_thay


def chan_doan_trinh_duyet() -> str:
    """Một câu nói Javis đã tìm Ở ĐÂU và thấy GÌ. Rỗng khi không có gì đáng nói.

    Vì sao đáng có: "Chưa có trình duyệt nào Javis lái được" là câu cụt - người đọc đã bấm tải
    và thấy báo xong rồi, nên câu đó chỉ nói họ sai mà không nói sai ở đâu. Chủ repo mắc kẹt ở
    đúng câu này qua hai phiên bản (22/09), và mỗi vòng hỏi lại tốn một lần cập nhật. Câu chẩn
    đoán biến một ảnh chụp màn hình thành đủ dữ kiện để sửa.
    """
    try:
        if not BROWSERS_DIR.exists():
            return localefmt.chu(f"Javis đã tìm trong {BROWSERS_DIR} nhưng thư mục đó chưa có.",
                                 f"Javis looked in {BROWSERS_DIR} but that folder does not exist.")
        ten = sorted(d.name for d in BROWSERS_DIR.iterdir() if d.is_dir())
        if not ten:
            return localefmt.chu(f"Javis đã tìm trong {BROWSERS_DIR} nhưng thư mục đó rỗng.",
                                 f"Javis looked in {BROWSERS_DIR} but that folder is empty.")
        return localefmt.chu(f"Javis đã tìm trong {BROWSERS_DIR}, thấy {', '.join(ten[:6])} "
                             f"nhưng không có file chạy nào bên trong.",
                             f"Javis looked in {BROWSERS_DIR}, found {', '.join(ten[:6])} "
                             f"but no executable inside.")
    except OSError as e:
        return localefmt.chu(f"Javis không đọc được {BROWSERS_DIR}: {e}", f"Javis could not read {BROWSERS_DIR}: {e}")


def _so_ban(ten: str) -> int:
    """Số bản dựng ở đuôi tên thư mục (`chromium-1194` -> 1194). 0 khi không có."""
    duoi = ten.rsplit("-", 1)[-1]
    return int(duoi) if duoi.isdigit() else 0


def _cac_ban_da_tai() -> list:
    """Mọi thư mục build Chromium trong BROWSERS_DIR, theo thứ tự ƯU TIÊN.

    Bản ĐẦY ĐỦ đứng trước bản headless rút gọn (xem `_binary_trong`), bản mới đứng trước bản
    cũ. Thứ tự phải CỐ ĐỊNH chứ
    không phải thứ tự `iterdir()` trả về: cùng một máy mà mỗi lần gọi ra một kết quả khác là
    kiểu lỗi không ai dựng lại được.
    """
    try:
        ds = [d for d in BROWSERS_DIR.iterdir()
              if d.is_dir() and d.name.startswith("chromium")]
    except OSError:
        return []
    return sorted(ds, key=lambda d: (d.name.startswith("chromium_headless_shell"),
                                     -_so_ban(d.name), d.name))


def duong_dan_chrome() -> str:
    """Đường dẫn FILE CHẠY ĐƯỢC của trình duyệt trên máy này, rỗng nếu máy không có.

    MỘT nguồn sự thật cho trang Công cụ và mọi chỗ dùng trình duyệt. Trước 0.64.9 mỗi bên tự
    dò một kiểu, nên hai trang nói ngược nhau mà không bên nào sai theo logic của chính nó. Gộp
    lại đây thì cảnh đó không dựng lại được nữa: thẻ báo "Sẵn sàng" đúng khi và chỉ khi có một
    file chạy được thật.
    """
    for d in _cac_ban_da_tai():
        if (duong := _binary_trong(d)):
            return duong
    return _chrome_he_thong()


def _da_tai() -> str:
    """Thư mục bản Chromium Javis đã tải, rỗng nếu chưa có.

    CỐ Ý không đòi thư mục phải có file chạy: hàm này còn trả lời câu "có gì để gỡ không" và
    "tính dung lượng ở đâu". Một lần tải hỏng dở dang vẫn phải gỡ được bằng nút, không thì
    người dùng mắc kẹt với một thư mục rác mà giao diện coi như không tồn tại.
    """
    ds = _cac_ban_da_tai()
    return str(ds[0]) if ds else ""


def don_thu_vien_cu() -> bool:
    """Xoá thư mục thư viện playwright do model ChatGPT Web (đã gỡ ở 0.64.20) để lại.

    An toàn để xoá thẳng: CHỈ nút "Thư viện lái trình duyệt (playwright)" từng ghi vào đây
    (`pip install --target`), và thứ duy nhất dùng thư viện đó là model đã gỡ. Không dọn thì
    ai từng bấm cài mang theo chừng 140 MB rác trên ổ gắn ngoài mãi mãi, mà giao diện không
    còn nút nào để gỡ. Trả True khi có dọn.
    """
    try:
        if PYLIBS_DIR.is_dir():
            shutil.rmtree(PYLIBS_DIR, ignore_errors=True)
            print(f"[cong-cu] đã dọn {PYLIBS_DIR} (thư viện của model ChatGPT Web đã gỡ)",
                  file=sys.stderr)
            return True
    except OSError:
        pass
    return False


def _dung_luong(p: Path) -> int:
    tong = 0
    try:
        for goc, _thu_muc, tep in os.walk(p):
            for t in tep:
                try:
                    tong += os.path.getsize(os.path.join(goc, t))
                except OSError:
                    pass
    except OSError:
        pass
    return tong


def doc_mb(so_byte: int) -> str:
    return f"{so_byte / 1024 / 1024:.0f} MB" if so_byte else ""


def _trang_thai_browser(d: dict, viec: dict) -> dict:
    dang_chay = bool(viec.get("dang_chay"))
    tai_ve = _da_tai()
    # "Sẵn sàng" phải nghĩa là CÓ FILE CHẠY ĐƯỢC, không phải "có thư mục". Thẻ này nói đúng
    # một điều người dùng quan tâm: bấm tiếp được chưa. Đọc thư mục rồi báo xong là đúng chữ
    # mà sai việc, và chỗ dùng thật ở trang Models sẽ cãi lại ngay.
    chay_duoc = duong_dan_chrome()
    tu_tai = bool(tai_ve and chay_duoc and chay_duoc.startswith(str(BROWSERS_DIR)))
    if dang_chay:
        tt, ly_do = "dang_cai", localefmt.chu("Đang tải trình duyệt về, việc này mất vài phút.",
                                               "Downloading the browser, this takes a few minutes.")
    elif tu_tai:
        tt, ly_do = "san_sang", localefmt.chu("Javis đã tải sẵn một bản Chromium riêng.",
                                               "Javis has downloaded its own copy of Chromium.")
    elif chay_duoc:
        tt, ly_do = "san_sang", localefmt.chu(f"Dùng trình duyệt có sẵn trên máy: {chay_duoc}",
                                               f"Using the browser already on this machine: {chay_duoc}")
    elif tai_ve:
        tt, ly_do = "chua_cai", (localefmt.chu("Có thư mục trình duyệt nhưng thiếu file chạy, bản tải về "
                                               "hỏng dở. Bấm Gỡ rồi tải lại. ",
                                               "There is a browser folder but no executable, the download "
                                               "broke midway. Press Remove, then download again. ")
                                 + chan_doan_trinh_duyet())
    else:
        tt, ly_do = "chua_cai", localefmt.chu("Máy này chưa có trình duyệt nào Javis lái được.",
                                               "This machine has no browser Javis can drive yet.")
    d.update({
        "trang_thai": tt, "ly_do": ly_do,
        "go_duoc": bool(tai_ve),           # chỉ gỡ được thứ CHÍNH JAVIS tải về
        "duong_dan": chay_duoc or tai_ve,
        "dung_luong": doc_mb(_dung_luong(BROWSERS_DIR)) if tai_ve else "",
    })
    return d


def _full_builds() -> list:
    return [d for d in _cac_ban_da_tai() if not d.name.startswith("chromium_headless_shell")]


def full_browser() -> str:
    """A browser on this machine that can run extensions: the full Chromium Javis downloaded, else the machine's own
    Chrome or Edge. "" when there is none."""
    return next((p for p in map(_binary_trong, _full_builds()) if p), "") or _chrome_he_thong()


def _status_full_browser(d: dict, job: dict) -> dict:
    builds, path = _full_builds(), full_browser()
    if job.get("dang_chay"):
        state, why = "dang_cai", localefmt.chu("Đang tải về, việc này mất vài phút.",
                                               "Downloading, this takes a few minutes.")
    elif path and path.startswith(str(BROWSERS_DIR)):
        state, why = "san_sang", localefmt.chu("Javis đã tải sẵn một bản riêng.", "Javis has downloaded its own copy.")
    elif path:
        state, why = "san_sang", localefmt.chu(f"Dùng trình duyệt có sẵn trên máy: {path}",
                                               f"Using the browser already on this machine: {path}")
    elif builds:
        state, why = "chua_cai", localefmt.chu("Bản tải về hỏng dở. Bấm Gỡ rồi tải lại.",
                                               "The download broke midway. Press Remove, then download again.")
    else:
        state, why = "chua_cai", localefmt.chu("Chưa có thì trang Trình duyệt vẫn chạy, chỉ không cài được tiện ích.",
                                               "Without it the Browser page still works, it just cannot take extensions.")
    d.update({"trang_thai": state, "ly_do": why, "go_duoc": bool(builds), "duong_dan": path,
              "dung_luong": doc_mb(sum(_dung_luong(b) for b in builds)) if builds else ""})
    return d


def trang_thai(cong_cu: str = "browser") -> dict:
    """Trạng thái một công cụ tuỳ chọn, đủ để vẽ thẻ trên màn hình."""
    if cong_cu not in CONG_CU:
        return {"ok": False, "error": localefmt.chu(f"không có công cụ tên {cong_cu!r}", f"no tool named {cong_cu!r}")}
    d = dict(CONG_CU[cong_cu]())
    viec = _viec.get(cong_cu) or {}
    d["ok"] = True
    if cong_cu == "local_ear":
        import local_stt
        d = local_stt.status(d, viec)
    elif cong_cu == "tiny_ear":
        import tiny_ear
        d = tiny_ear.status(d, viec)
    elif cong_cu == "browser_full":
        d = _status_full_browser(d, viec)
    else:
        d = _trang_thai_browser(d, viec)
    d.update({
        "tien_do": viec.get("tien_do", ""),
        "log": viec.get("log", ""),
        "loi": viec.get("loi", ""),
    })
    return d


def danh_sach() -> list:
    return [trang_thai(k) for k in CONG_CU if _listed(k)]


# ─────────────────────────── cài và gỡ ───────────────────────────

def _ghi_log(cong_cu: str, dong: str) -> None:
    v = _viec.setdefault(cong_cu, {})
    v["log"] = ((v.get("log", "") + dong)[-_LOG_TRAN:])
    # Dòng tiến độ của Playwright có dạng "Downloading Chromium 141.0 (playwright build v1243)"
    # hoặc "|████ | 45% of 158.2 MiB". Lấy dòng cuối có chữ để hiện cho người dùng.
    for d in reversed(dong.splitlines()):
        if d.strip():
            v["tien_do"] = d.strip()[:160]
            break


def _lenh_cai(cong_cu: str) -> tuple:
    """(lệnh, thư mục chạy, env, trần giờ, câu lỗi khi không tìm thấy chương trình).

    Gom ở đây để `_chay_tai` chỉ còn phần CHẠY: đọc log, đếm giờ, ghi trạng thái. Thêm công cụ
    thứ ba sau này chỉ phải viết thêm một nhánh ở đây.
    """
    if cong_cu == "local_ear":
        import local_stt
        return local_stt.install_command()
    if cong_cu == "tiny_ear":
        import tiny_ear
        return tiny_ear.install_command()
    BROWSERS_DIR.mkdir(parents=True, exist_ok=True)
    moi_truong = dict(os.environ)
    moi_truong[ENV_BROWSERS_PATH] = str(BROWSERS_DIR)
    # `--only-shell`: chỉ tải bản headless shell, nhỏ hơn hẳn bản đầy đủ, và đủ cho Playwright
    # MCP chạy ẩn trên máy chủ. 0.64.18 từng đổi sang bản đầy đủ để model ChatGPT Web có cửa
    # qua Cloudflare; model đó gỡ ở 0.64.20 nên quay về bản nhẹ. Máy nào đã tải bản đầy đủ thì
    # vẫn dùng được, `duong_dan_chrome()` còn ưu tiên nó.
    which = "--no-shell" if cong_cu == "browser_full" else "--only-shell"
    return (
        ["npx", "-y", "playwright@latest", "install", which, "chromium"],
        str(BROWSERS_DIR), moi_truong, TAI_TIMEOUT,
        localefmt.chu("Máy này không có Node (npx), không tải được trình duyệt.",
                      "This machine has no Node (npx), so the browser cannot be downloaded."),
    )


async def _chay_tai(cong_cu: str) -> None:
    """Cài một công cụ tuỳ chọn. Chạy nền, mọi đường ra đều ghi lại trạng thái."""
    v = _viec.setdefault(cong_cu, {})
    v.update({"dang_chay": True, "loi": "", "log": "", "tien_do": localefmt.chu("Đang chuẩn bị...", "Preparing..."),
              "bat_dau": time.time()})
    loi_thieu = ""
    try:
        lenh, thu_muc, moi_truong, tran_gio, loi_thieu = _lenh_cai(cong_cu)
        tt = await asyncio.create_subprocess_exec(
            *lenh, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
            env=moi_truong, cwd=thu_muc, **winproc.kwargs_no_window())
    except FileNotFoundError as e:
        v.update({"dang_chay": False, "loi": loi_thieu or str(e)})
        return
    except Exception as e:
        v.update({"dang_chay": False, "loi": f"{type(e).__name__}: {e}"})
        return

    async def _doc():
        while True:
            khuc = await tt.stdout.read(4096)
            if not khuc:
                break
            _ghi_log(cong_cu, khuc.decode("utf-8", "replace"))

    try:
        await asyncio.wait_for(asyncio.gather(_doc(), tt.wait()), timeout=tran_gio)
        ma = tt.returncode
    except asyncio.TimeoutError:
        try:
            tt.kill()
        except Exception:
            pass
        v.update({"dang_chay": False,
                  "loi": localefmt.chu(f"Chạy quá {int(tran_gio // 60)} phút chưa xong nên đã dừng. Thử lại khi mạng rảnh hơn.",
                                      f"Still not done after {int(tran_gio // 60)} minutes, so it was stopped. Try again when the network is less busy.")})
        return
    except asyncio.CancelledError:
        try:
            tt.kill()
        except Exception:
            pass
        v.update({"dang_chay": False, "loi": localefmt.chu("Đã dừng giữa chừng.", "Stopped midway.")})
        raise
    except Exception as e:
        v.update({"dang_chay": False, "loi": f"{type(e).__name__}: {e}"})
        return

    v["dang_chay"] = False
    if ma != 0:
        v["loi"] = localefmt.chu(f"Lệnh cài trả mã lỗi {ma}. Xem log bên dưới.",
                                 f"The install command returned error code {ma}. See the log below.")
    elif not _cai_xong(cong_cu):
        v["loi"] = localefmt.chu("Lệnh chạy xong nhưng không thấy thứ vừa cài đâu.",
                                 "The command finished but what it installed cannot be found.")
    else:
        v["tien_do"] = localefmt.chu("Xong.", "Done.")
    print(f"[cong-cu] tải {cong_cu}: mã {ma}, lỗi={v.get('loi') or 'không'}", file=sys.stderr)


def _cai_xong(cong_cu: str) -> bool:
    """What the install was for is now on disk and usable."""
    if cong_cu == "local_ear":
        import local_stt
        return local_stt.installed()
    if cong_cu == "tiny_ear":
        import tiny_ear
        return tiny_ear.installed()
    return bool(full_browser() if cong_cu == "browser_full" else duong_dan_chrome())


def bat_dau_cai(cong_cu: str = "browser") -> dict:
    """Khởi động việc tải ở NỀN rồi trả về ngay. Màn hình hỏi tiến độ qua `trang_thai`."""
    if cong_cu not in CONG_CU:
        return {"ok": False, "error": localefmt.chu(f"không có công cụ tên {cong_cu!r}", f"no tool named {cong_cu!r}")}
    if (_viec.get(cong_cu) or {}).get("dang_chay"):
        return {"ok": True, "dang_chay": True, "note": localefmt.chu("đang tải rồi", "already downloading")}
    # A manual install undoes an earlier Remove, so the automatic download may run again later.
    if cong_cu == "browser":
        REMOVED_MARKER.unlink(missing_ok=True)
    if cong_cu == "tiny_ear":
        import tiny_ear
        tiny_ear.REMOVED.unlink(missing_ok=True)
    t = asyncio.get_event_loop().create_task(_chay_tai(cong_cu))
    _TASKS.add(t)
    t.add_done_callback(_TASKS.discard)
    return {"ok": True, "dang_chay": True}


def go(cong_cu: str = "browser") -> dict:
    """Xoá bản Javis tự tải. KHÔNG bao giờ đụng tới trình duyệt có sẵn của máy."""
    if cong_cu not in CONG_CU:
        return {"ok": False, "error": localefmt.chu(f"không có công cụ tên {cong_cu!r}", f"no tool named {cong_cu!r}")}
    if cong_cu in ("local_ear", "tiny_ear"):
        if (_viec.get(cong_cu) or {}).get("dang_chay"):
            return {"ok": False, "error": localefmt.chu("Đang cài, chờ xong rồi gỡ.", "Installing, wait until it finishes.")}
        import local_stt
        import tiny_ear
        _viec.pop(cong_cu, None)
        return (local_stt if cong_cu == "local_ear" else tiny_ear).remove()
    if cong_cu == "browser_full":
        return _remove_full_browser()
    goc = BROWSERS_DIR
    if not _da_tai():
        return {"ok": False, "error": localefmt.chu("Không có bản nào do Javis cài để gỡ.",
                                                    "There is no copy installed by Javis to remove.")}
    try:
        shutil.rmtree(goc, ignore_errors=True)
        _viec.pop(cong_cu, None)
        try:
            REMOVED_MARKER.write_text(time.strftime("%Y-%m-%d %H:%M:%S"), encoding="utf-8")
        except OSError:
            pass
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def _remove_full_browser() -> dict:
    """Only the full build goes: the light one next to it is what everything else uses."""
    if (_viec.get("browser_full") or {}).get("dang_chay"):
        return {"ok": False, "error": localefmt.chu("Đang tải, chờ xong rồi gỡ.", "Downloading, wait until it finishes.")}
    builds = _full_builds()
    if not builds:
        return {"ok": False, "error": localefmt.chu("Không có bản nào do Javis cài để gỡ.",
                                                    "There is no copy installed by Javis to remove.")}
    for b in builds:
        shutil.rmtree(b, ignore_errors=True)
    _viec.pop("browser_full", None)
    if _full_builds():
        return {"ok": False, "error": localefmt.chu("Chưa gỡ hết: tắt trình duyệt ở trang Trình duyệt rồi thử lại.",
                                                    "Not all of it could be removed: turn the browser off on the "
                                                    "Browser page and try again.")}
    return {"ok": True}


def _env_on(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in ("1", "true", "yes", "on")


def auto_install_skip_reason() -> str:
    """Why the first-start download should NOT run on this machine, empty when it should.

    A reason rather than a bool so the startup log says which gate held it back.
    """
    if _env_on(ENV_SKIP):
        return f"{ENV_SKIP} is set"
    if os.getenv(ENV_DEPS, "").strip() == "0":
        return "image built without the Chromium system libraries"
    if REMOVED_MARKER.exists():
        return "the user removed the browser"
    if (_viec.get("browser") or {}).get("dang_chay"):
        return "already downloading"
    if (found := duong_dan_chrome()):
        return f"browser already present: {found}"
    if not shutil.which("npx"):
        return "no npx on PATH"
    return ""


async def auto_install_browser(on_ready=None) -> str:
    """Download the browser once in the background if this machine needs one.

    Awaits the same `_chay_tai` the Tools button uses, so the Tools card shows the progress and
    a button press during the download only gets "already downloading". `on_ready` runs after a
    successful download: an MCP hub built before it has no PLAYWRIGHT_BROWSERS_PATH and must be
    rebuilt to find the new copy. Returns what happened, for the log.
    """
    if (reason := auto_install_skip_reason()):
        return f"skipped: {reason}"
    await _chay_tai("browser")
    err = (_viec.get("browser") or {}).get("loi")
    if err:
        # Not retried in this run: the next start tries again, and the Tools button still works.
        return f"failed: {err}"
    if on_ready:
        try:
            on_ready()
        except Exception as e:  # noqa: BLE001 - the download itself succeeded
            print(f"[cong-cu] hub refresh after browser download failed: {type(e).__name__}: {e}",
                  file=sys.stderr)
    return "installed"


ENV_SKIP_EAR = "JAVIS_SKIP_EAR"
EAR_FREE_BYTES = 500 * 1024 * 1024      # an almost full disk hurts the brain more than a missing ear hurts dictation


def auto_ear_skip_reason() -> str:
    """Why `auto_install_ear` should not download now, empty when it should."""
    import config
    import tiny_ear
    if _env_on(ENV_SKIP_EAR):
        return f"{ENV_SKIP_EAR} is set"
    if tiny_ear.REMOVED.exists():
        return "the user removed the ear"
    if not tiny_ear.supported():
        return "no build for this machine"
    if (_viec.get("tiny_ear") or {}).get("dang_chay"):
        return "already downloading"
    cfg = config.read_settings()
    if tiny_ear.up_to_date(cfg):
        return "up to date"
    # An install the owner made with another interface language is kept up to date too, it is only never started unasked.
    # Before the first setup there is no language yet; a machine from before that question existed reads Vietnamese.
    ui = (cfg.get("locale") or {}).get("ui_lang") or ("vi" if config.owner_known(cfg) else "")
    if ui != "vi" and not tiny_ear.installed(cfg):
        return "not a Vietnamese interface"
    if shutil.disk_usage(STATE_DIR).free < EAR_FREE_BYTES:
        return "not enough free disk"
    return ""


async def auto_install_ear() -> str:
    """Download the light offline ear, or what is new of it, in the background. Shows on its card like a pressed Install.
    Returns what happened, for the log."""
    import tiny_ear
    reason = await asyncio.to_thread(auto_ear_skip_reason)
    # Again, because Remove or Install may have been pressed while that looked around.
    if reason or tiny_ear.REMOVED.exists() or (_viec.get("tiny_ear") or {}).get("dang_chay"):
        return f"skipped: {reason or 'the card was used just now'}"
    await _chay_tai("tiny_ear")
    err = (_viec.get("tiny_ear") or {}).get("loi")
    return f"failed: {err}" if err else "installed"


def env_cho_connector() -> dict:
    """Biến môi trường phải truyền cho tiến trình Playwright MCP để nó thấy bản đã tải."""
    return {ENV_BROWSERS_PATH: str(BROWSERS_DIR)} if _da_tai() else {}


def env_playwright() -> dict:
    """Toàn bộ biến môi trường một tiến trình Playwright MCP cần trên MÁY NÀY.

    Gom ở đây để hiểu biết riêng về Playwright nằm đúng MỘT chỗ: `mcp_store` chỉ việc hỏi chứ
    không phải tự biết tên biến của một connector cụ thể. Người dùng đã tự chọn trình duyệt
    trong form thì giá trị đó đã nằm sẵn trong env và `setdefault` bên kia không đè lên.
    """
    e = dict(env_cho_connector())
    e["PLAYWRIGHT_MCP_BROWSER"] = trinh_duyet_mac_dinh()
    return e


ENV_EXECUTABLE = "PLAYWRIGHT_MCP_EXECUTABLE_PATH"
# Ways a user points the Playwright MCP at a browser of their own choosing. Any one of them present
# means Javis keeps its hands off: a CDP endpoint, the browser extension or a config file all make
# an executable path meaningless or wrong.
_OWN_BROWSER_ENV = (ENV_EXECUTABLE, "PLAYWRIGHT_MCP_CDP_ENDPOINT", "PLAYWRIGHT_MCP_ENDPOINT",
                    "PLAYWRIGHT_MCP_EXTENSION", "PLAYWRIGHT_MCP_CONFIG")
_OWN_BROWSER_FLAGS = ("--browser", "--executable-path", "--cdp", "--cdp-endpoint", "--endpoint",
                      "--extension", "--config")
_SHELL_NAMES = ("headless_shell", "headless_shell.exe", "chrome-headless-shell",
                "chrome-headless-shell.exe")


def downloaded_executable() -> str:
    """Runnable file of the browser Javis downloaded into BROWSERS_DIR, empty when there is none.

    Unlike `duong_dan_chrome()` this never falls back to a system Chrome: it answers "what did
    Javis itself put on this machine", which is the only file Javis may hand to the MCP unasked.
    """
    for d in _cac_ban_da_tai():
        if (path := _binary_trong(d)):
            return path
    return ""


def _flag_in(args, flags) -> bool:
    for a in args or ():
        a = str(a)
        if any(a == f or a.startswith(f + "=") for f in flags):
            return True
    return False


def executable_env(env: dict, args=()) -> dict:
    """`{PLAYWRIGHT_MCP_EXECUTABLE_PATH: <file>}` when the Playwright MCP should run Javis's download.

    Why this exists (16/11/2026, a team chat where every Playwright call failed): the connector runs
    `@playwright/mcp@latest` and Javis's download button runs `playwright@latest install
    --only-shell chromium`. Two packages on their own release schedule: that day the MCP (0.0.85,
    playwright-core 1.66.0-alpha) wanted the full build `chromium-1254`, the button fetched
    `chromium_headless_shell-1255` with Playwright 1.65.1, and that install garbage-collected
    1254. The MCP looks only for its own revision and never falls back to a headless shell, so
    it died with "Browser chrome-for-testing is not installed". Matching the two versions is a race
    Javis cannot win for good; naming the file is not. With this variable the same MCP navigated
    and took screenshots on the 1255 headless shell.

    `env` is the connection's env as already resolved (the user's values first), `args` its
    command arguments. Returns `{}` whenever the user chose a browser themselves (another
    browser, their own path, a CDP endpoint, the extension, a config file, a flag in the args),
    when Javis downloaded nothing, and when the only download is a headless shell but the user
    asked to see the window, which a headless shell cannot show.
    """
    if any(str(env.get(k) or "").strip() for k in _OWN_BROWSER_ENV):
        return {}
    if _flag_in(args, _OWN_BROWSER_FLAGS):
        return {}
    if (str(env.get("PLAYWRIGHT_MCP_BROWSER") or "chromium").strip().lower()) != "chromium":
        return {}
    path = downloaded_executable()
    if not path:
        return {}
    headed = str(env.get("PLAYWRIGHT_MCP_HEADLESS") or "").strip().lower() in ("false", "0", "no", "off")
    if headed and Path(path).name in _SHELL_NAMES:
        return {}
    return {ENV_EXECUTABLE: path}


def trinh_duyet_mac_dinh() -> str:
    """Giá trị `browser` hợp lý cho connector Playwright trên máy này.

    Máy cá nhân có Chrome hoặc Edge thì dùng đúng kênh tương ứng (`chrome` hoặc `msedge`, không
    phải tải gì). Máy chủ Linux hoặc bản Chromium hệ thống thì dùng `chromium`. Nếu chỉ kiểm tra
    `_chrome_he_thong()` khác rỗng rồi trả cứng `chrome` thì máy Windows chỉ cài Edge bị Playwright
    MCP báo thiếu Chrome.
    """
    if _da_tai():
        return "chromium"
    sys_browser = _chrome_he_thong()
    if not sys_browser:
        return "chromium"
    name = Path(sys_browser).name.lower()
    if "edge" in name:
        return "msedge"
    if "chromium" in name:
        return "chromium"
    return "chrome"
