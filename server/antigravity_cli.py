"""Bộ não thứ 10: Antigravity CLI (binary `agy`) - bản thay thế chính chủ của Gemini CLI.

**Vì sao có file này.** Ngày 18/06/2026 Google ngừng phục vụ Gemini CLI cho mọi tài khoản cá
nhân (miễn phí, AI Pro, Ultra) với mã `UNSUPPORTED_CLIENT`, và chỉ sang Antigravity. Đường đi
qua `gemini` vẫn giữ trong repo cho ai có giấy phép doanh nghiệp hoặc chạy bằng API key, còn
người dùng cá nhân muốn xài gói Google của mình thì phải qua đây.

Cái được, so với Gemini CLI: `agy` cho chọn ĐÚNG những model hiện trong trình chọn của
Antigravity IDE - gồm cả model không phải của Google (Claude). Nên "đổi model như Antigravity"
làm được thật, không phải hứa.

**KỶ LUẬT CỦA FILE NÀY: ĐO, KHÔNG ĐOÁN.**

Một driver CLI viết được chắc tay khi tác giả có binary trong tay và đọc `--help` thật. Ở đây
KHÔNG có: máy dựng bản này bị chặn mạng nên không tải được `agy`, mà cờ dòng lệnh thì mỗi bản
một khác (xem CHANGELOG của chính nó: `--model` có từ 1.0.5, slug ổn định từ 1.1.5,
`--output-format` cho print mode từ 1.1.8, cho `models`/`agents` từ 1.1.12). Đoán cờ rồi ship
là đúng kiểu sai mà file kia đã cố tránh.

Nên file này KHÔNG cứng hoá gì cả. Nó:

- đọc `agy --help` MỘT LẦN rồi nhớ, và chỉ truyền những cờ mà chính binary trên máy khai;
- lấy danh sách model bằng `agy models`, không giữ bảng model chép tay (bảng chép tay là thứ
  hỏng ngay lần Google đổi tên model, mà họ đổi liên tục);
- ánh xạ sự kiện stream-json theo NHIỀU hình dạng, và cuối cùng luôn có lưới an toàn: dòng nào
  không hiểu thì giữ nguyên làm chữ, chứ tuyệt đối không im lặng trả bong bóng rỗng - đó đúng
  là triệu chứng khiến chủ repo mất buổi tối với Gemini CLI.

Chỗ nào chưa đo được thì ghi thẳng "CHƯA ĐO" trong chú thích thay vì làm ra vẻ chắc chắn.
"""
from __future__ import annotations

import asyncio
import contextlib
import errno
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import AsyncIterator, Optional

import child_env
import localefmt
import own_writes
from claude_cli import _ACTIVE_PROCS, _PROC_LOCK, _home_dir, _kill_tree, _no_window, _yield_cpu, find_binary

# agy looks for a new version of itself behind any call and replaces its own binary. Its lock lives in HOME, and extra
# accounts have a HOME each but share one binary, so two updaters could write it at once and leave a cut file (#2720).
# Set for the whole server, because `agy` is started from several places. agy_update runs the one update a day.
os.environ.setdefault("AGY_CLI_DISABLE_AUTO_UPDATE", "1")

# Model mặc định khi người dùng chưa chọn gì. KHÔNG phải bảng model: chỉ là hạt giống để lượt
# đầu chạy được nếu `agy models` chưa kịp trả lời. Danh sách thật luôn lấy từ CLI.
MODEL_MAC_DINH = ""     # rỗng = không truyền --model, để CLI dùng model nó đang đặt

# Lệnh cài chính chủ, hiện nguyên văn cho người dùng chép.
LENH_CAI = {
    "linux": "curl -fsSL https://antigravity.google/cli/install.sh | bash",
    "mac": "curl -fsSL https://antigravity.google/cli/install.sh | bash",
    "windows": "irm https://antigravity.google/cli/install.ps1 | iex",
}


def lenh_cai() -> str:
    return LENH_CAI["windows"] if os.name == "nt" else LENH_CAI["linux"]


def find_antigravity_cli() -> Optional[str]:
    """Tìm binary `agy`. Cửa thoát JAVIS_AGY_BIN cho máy cài chỗ lạ.

    Trình cài chính chủ thả vào `~/.local/bin/agy`, mà thư mục đó KHÔNG chắc nằm trong PATH của
    tiến trình Javis - dịch vụ systemd và app trên macOS đều được cấp một PATH rất ngắn. Nên
    phải soi tay chỗ đó thay vì tin mỗi `which`.
    """
    envp = (os.environ.get("JAVIS_AGY_BIN") or "").strip()
    if envp:
        try:
            if Path(envp).exists():
                return envp
        except Exception:
            pass
    cli = find_binary("agy")
    if cli:
        return cli
    home = _home_dir()
    ung_vien = [
        home / ".local" / "bin" / "agy",
        home / ".antigravity" / "bin" / "agy",
        Path("/usr/local/bin/agy"),
        Path("/opt/homebrew/bin/agy"),
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "antigravity" / "agy.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "agy" / "bin" / "agy.exe",   # official Windows installer
        Path(os.environ.get("APPDATA", "")) / "npm" / "agy.cmd",
    ]
    for p in ung_vien:
        try:
            if p.exists():
                return str(p)
        except Exception:
            pass
    return None


# ---------------------------------------------------------------------------
# Dò năng lực của binary đang cài (thay cho việc đoán cờ)
# ---------------------------------------------------------------------------
_HELP_CACHE: dict = {"path": None, "text": "", "ts": 0.0}
_HELP_TTL = 300.0     # 5 phút: đủ để một phiên chat không đẻ tiến trình mỗi lượt, mà nâng cấp
                      # bản CLI xong cũng không phải khởi động lại Javis mới nhận cờ mới.
_HELP_TTL_LOI = 120.0  # kết quả RỖNG cũng phải nhớ: binary hỏng mà cứ chạy lại `--help` 20s
                       # mỗi lượt gọi là tự biến một CLI hỏng thành cả app đơ (khách báo
                       # 2026-08-30: mọi trang cùng đứng hình khi `agy` treo).


def _binary_sig(cli: str):
    try:
        st = os.stat(cli)
        return (cli, st.st_size, st.st_mtime_ns)
    except OSError:
        return None


def _help_text() -> str:
    """Nội dung `agy --help`, nhớ trong RAM. Rỗng nếu không chạy được."""
    cli = find_antigravity_cli()
    if not cli:
        return ""
    now = time.time()
    sig = _binary_sig(cli)
    if sig and _HELP_CACHE["text"] and _HELP_CACHE["ts"] and _HELP_CACHE.get("sig") == sig:
        return _HELP_CACHE["text"]     # the same binary says the same: turn code asks on the event loop (PR #2332)
    # Cache CẢ kết quả rỗng (TTL ngắn hơn): điều kiện cũ đòi text khác rỗng nên một binary
    # hỏng là `--help` chạy lại đủ 20s ở MỌI lượt gọi - đúng lỗ đã góp phần treo cả dashboard.
    if _HELP_CACHE["path"] == cli and now - _HELP_CACHE["ts"] < (
            _HELP_TTL if _HELP_CACHE["text"] else _HELP_TTL_LOI):
        return _HELP_CACHE["text"]
    try:
        # stdin=DEVNULL: `agy` chưa đăng nhập (hoặc lần chạy đầu) là mở menu tương tác rồi
        # ngồi chờ bàn phím - cắt stdin thì nó thoát ngay thay vì ăn trọn timeout.
        r = subprocess.run([cli, "--help"], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=20, creationflags=_no_window(),
                           stdin=subprocess.DEVNULL)
        txt = (r.stdout or "") + "\n" + (r.stderr or "")
    except Exception:
        txt = ""
    _HELP_CACHE.update(path=cli, text=txt, ts=now, sig=sig)
    return txt


def co_co(*ten_co: str) -> bool:
    """Binary trên máy CÓ khai cờ này không (`--help` nhắc tới nó).

    Truyền một cờ mà bản CLI chưa có là nó thoát ngay với "unknown flag" - hỏng cả lượt chat
    chỉ vì một tuỳ chọn phụ. Hỏi trước rồi mới truyền thì bản cũ vẫn chạy, chỉ mất tính năng.
    """
    txt = _help_text()
    if not txt:
        return False
    return any(c in txt for c in ten_co)


# ---- Mức effort: chỉ truyền khi CHÍNH `--help` khai cả cờ LẪN giá trị ----
#
# Cùng tinh thần `co_co` nhưng chặt hơn một nấc, vì ở đây sai không chỉ mất một tuỳ chọn: một
# cờ `--effort` có thật mà chỉ nhận `low|high` thì gửi "medium" là CLI thoát ngay, hỏng trọn
# lượt chat. Nên phải thấy TÊN CỜ trong help, và thấy CẢ GIÁ TRỊ định gửi, mới truyền.
#
# Hệ quả thành thật: bản CLI nào không liệt kê giá trị trong help thì Javis không truyền gì
# cả, và độ sâu suy nghĩ rơi về câu nhắc trong prompt. Đó là chủ ý - thà mất một tuỳ chọn còn
# hơn đoán một giá trị rồi làm hỏng lượt chat của người dùng. Khi CLI khai rõ ra thì phần này
# tự chạy, khỏi sửa code.
_CO_EFFORT = ("--effort", "--reasoning-effort")


def co_effort(muc: Optional[str]) -> list:
    """['--effort', '<muc>'] nếu bản CLI này khai đủ cả hai, không thì [] (không truyền gì)."""
    if not muc:
        return []
    txt = _help_text()
    if not txt or not re.search(r"\b" + re.escape(str(muc)) + r"\b", txt):
        return []
    for co in _CO_EFFORT:
        if co in txt:
            return [co, str(muc)]
    return []


# ---- Model TỰ MANG mức nghĩ trong tên: truyền thêm `--effort` là XUNG ĐỘT ----
#
# `agy models` trả về tên model đã gắn sẵn mức nghĩ ở đuôi: `gemini-3.8-flash-medium`,
# `gemini-3.6-flash-high`... Với những model đó, CHỌN MODEL CHÍNH LÀ CHỌN MỨC NGHĨ, nên `agy`
# từ chối chạy khi còn kèm cờ (chủ repo báo 2026-09-08, ảnh chụp màn hình):
#
#     invalid model selection (--model "gemini-3.8-flash-medium" --effort "high"):
#     --model gemini-3.8-flash-medium conflicts with --effort=high
#
# `co_effort` KHÔNG bắt được ca này, và đó là chỗ đáng ghi lại: nó hỏi `--help` xem cờ có tồn
# tại không, mà cờ tồn tại thật, giá trị "high" cũng được khai thật. Cái sai nằm ở chỗ GHÉP cờ
# đúng với một model đã khoá - một điều kiện chỉ đọc được từ TÊN MODEL. Và nó hỏng nặng chứ
# không nhẹ: CLI chết ngay lúc đọc cờ, chưa gọi tới model, nên MỌI lượt chat trên model đó đều
# mất trắng cho tới khi người dùng tự đổi model hoặc hạ độ sâu suy nghĩ.
_DUOI_KHOA_EFFORT = ("low", "medium", "high", "xhigh", "max", "minimal")
_MODEL_XUNG_EFFORT: set = set()   # model bị CHÍNH CLI báo xung đột - nhớ để lượt sau khỏi thử


def nho_model_xung_effort(model) -> None:
    """Nhớ trong phiên: model này bị `agy` từ chối khi kèm `--effort`.

    Để lượt sau đi thẳng đường không cờ thay vì tốn thêm một tiến trình hỏng nữa. Chỉ nhớ trong
    RAM: một bản `agy` mới có thể bỏ luật xung đột, mà ghi ra đĩa thì cái nhớ sai sống dai hơn
    cái sai nó vá.
    """
    ten = str(model or "").strip().lower()
    if ten:
        _MODEL_XUNG_EFFORT.add(ten)


def model_khoa_effort(model) -> bool:
    """Tên model này đã tự mang sẵn mức nghĩ -> KHÔNG được truyền `--effort` nữa.

    Nói thẳng cái giá của cách nhận diện bằng đuôi tên: một model thật sự tên đuôi `-max` mà
    vẫn nhận `--effort` sẽ bị bỏ cờ oan, và độ sâu rơi về câu nhắc trong prompt. Đó là hướng
    sai ĐÚNG - bỏ sót một tuỳ chọn thì người dùng vẫn có câu trả lời, còn ghép sai là mất trọn
    lượt chat kèm một câu lỗi tiếng Anh họ không sửa được gì.
    """
    ten = str(model or "").strip().lower()
    if not ten:
        return False
    if ten in _MODEL_XUNG_EFFORT:
        return True
    duoi = ten.rsplit("-", 1)[-1] if "-" in ten else ""
    return duoi in _DUOI_KHOA_EFFORT


def _la_loi_xung_effort(loi: str) -> bool:
    """Câu lỗi này có phải là "model đã khoá mức nghĩ mà còn kèm --effort" không.

    Lưới an toàn cho những hình dạng xung đột CHƯA ĐO ĐƯỢC (model không hỗ trợ suy nghĩ, bản
    CLI đổi câu chữ, đuôi tên model kiểu mới). Nhận rộng có chủ đích: đoán nhầm thì cùng lắm
    chạy lại một lượt không cờ, còn bỏ sót là người dùng mất câu trả lời.
    """
    l = (loi or "").lower()
    if "effort" not in l:
        return False
    return any(k in l for k in ("conflict", "invalid model selection", "cannot be used with",
                                "incompatible", "not supported", "not compatible"))


# ---- Nhà cung cấp gãy TẠM THỜI: chờ một nhịp rồi hỏi lại, đừng giết cả lượt ----
#
# Chủ repo gửi ảnh (2026-09-08), nguyên văn thứ `agy` in ra rồi thoát mã 1:
#
#     failed to send message: send failed; already reported to the user: Eligibility check
#     failed: failed to get load code assist response: UNAVAILABLE (code 503): The service is
#     currently unavailable.
#
# 503 là phía Google đang trục trặc, KHÔNG phải cấu hình sai và cũng không phải hết hạn mức.
# Việc đúng là chờ rồi hỏi lại - đúng cách `engine.py` đã đối xử với 429/503 của các API từ
# lâu (xem `_RETRY_STATUS`). Đường CLI thì chưa có gì cả: gãy một cái là người dùng lãnh trọn
# một câu tiếng Anh sáu dòng và mất lượt chat, dù chỉ cần đợi vài giây.
_LOI_TAM_THOI = (
    "unavailable", "temporarily", "try again", "timeout", "timed out", "deadline exceeded",
    "connection reset", "connection refused", "eof", "bad gateway", "service unavailable",
    "internal error", "overloaded", "too many requests",
)
_MA_TAM_THOI = ("code 429", "code 500", "code 502", "code 503", "code 504",
                "429", "500 ", "502 ", "503", "504 ")


def _la_het_gio_luot(loi: str) -> bool:
    """`agy` stopped the turn itself because it ran past `--print-timeout` (the cap Javis sets).

    Owner's screenshot 2026-10-18: a 70-step turn ended with "[agy] print timeout after 15m0s
    with turn in progress; returning partial output". The word "timeout" made Javis call it a
    temporary Google outage and claim two retries. It is neither: the turn was simply too long,
    and running it again would redo every step (messages sent, files written).
    """
    l = (loi or "").lower()
    return "print timeout" in l or "returning partial output" in l or (
        "timeout" in l and "turn in progress" in l)


# What Javis hands `agy --print-timeout` when there is no cap. Left unset, agy cuts itself off at minute 5, so
# "no cap" still has to pass a number: 30 days is far past any real turn. Go duration syntax, like "900s".
NO_CAP_PRINT_TIMEOUT = "720h"
# The suggest mode does not auto-approve tools, and nobody has measured whether headless agy then stops to ask (which
# would hang forever), so with no cap set that mode alone keeps the old 15-minute safety net.
SUGGEST_MODE_CAP = 900.0


def turn_cap_seconds() -> float:
    """The time cap for one `agy` turn from JAVIS_AGY_TIMEOUT, in seconds; 0 means no cap (the default).

    Owner, 2026-11-07: heavy tool work kept hitting the old 15-minute default and stopping half way. Claude Code
    and Codex have no wall-clock cap either; the Stop button still ends a turn at any moment.
    """
    try:
        return max(0.0, float(os.environ.get("JAVIS_AGY_TIMEOUT") or 0))
    except ValueError:
        return 0.0


def _la_loi_tam_thoi(loi: str) -> bool:
    """Câu lỗi này có phải kiểu CHỜ MỘT NHỊP LÀ HẾT không (nhà cung cấp gãy, không phải ta sai).

    Nhận theo câu chữ vì `agy` không trả mã máy đọc được: nó gói lỗi upstream thành một chuỗi
    tiếng Anh rồi thoát mã 1. Cố tình KHÔNG nhận những thứ chờ mãi cũng không hết (chưa đăng
    nhập, hết hạn mức, model không tồn tại, xung đột cờ) - thử lại mấy cái đó chỉ tổ chậm gấp
    đôi rồi vẫn hỏng.
    """
    l = (loi or "").lower()
    if not l:
        return False
    if _la_loi_chua_dang_nhap(l) or _la_loi_xung_effort(l) or _la_het_gio_luot(l):
        return False
    if any(k in l for k in ("quota", "exhausted", "rate limit exceeded", "insufficient",
                            "not found", "invalid", "permission denied", "unauthor")):
        # "resource exhausted"/"quota" là hết phần được cấp - chờ vài giây không đổi được gì.
        return False
    return any(k in l for k in _LOI_TAM_THOI) or any(k in l for k in _MA_TAM_THOI)


# Chờ bao lâu trước mỗi lần hỏi lại. Ngắn thôi: người dùng đang ngồi nhìn màn hình chat, chờ
# quá nửa phút thì thà báo lỗi để họ tự quyết còn hơn. Hai nhịp là đủ vượt một cơn 503 chớp
# nhoáng, mà tổng thời gian xấu nhất vẫn dưới 10 giây cộng thời gian chạy.
_NHIP_THU_LAI = (2.0, 6.0)


def _cau_bao_tam_thoi(loi: str, so_lan: int = len(_NHIP_THU_LAI)) -> str:
    """Câu nói cho người dùng khi thử lại hết nhịp mà vẫn gãy. Nói rõ LỖI CỦA AI.

    `so_lan` is the number of retries that really ran: a turn that already used a tool is never
    retried, and the old text claimed "retried 2 times" for it anyway (owner's screenshot 2026-10-18).
    """
    vi_thu = ("Javis đã tự thử lại " + str(so_lan) + " lần, vẫn chưa được.\n\n" if so_lan
              else "Lượt này đã làm được một phần nên Javis không tự chạy lại, tránh làm một việc hai lần.\n\n")
    en_thu = ("Javis retried " + str(so_lan) + " times without success.\n\n" if so_lan
              else "This turn had already done part of the work, so Javis did not run it again (that would repeat it).\n\n")
    return localefmt.chu(
        "Google (Antigravity) đang trục trặc tạm thời nên lượt này không gửi đi được. " + vi_thu +
        "Chờ một lát rồi nhắn lại, hoặc đổi sang bộ não khác ở trang Models. Đây là lỗi "
        "phía Google, không phải cấu hình của bạn.\n\n"
        "_Nguyên văn:_ " + (loi or "")[:400],
        "Google (Antigravity) is having a temporary problem, so this turn could not be sent. " + en_thu +
        "Wait a moment and send again, or switch to another brain on the Models page. This is an error "
        "on Google's side, not your configuration.\n\n"
        "_Raw message:_ " + (loi or "")[:400])


def _cau_bao_het_gio(loi: str, giay: float) -> str:
    """Say what really happened when `agy` stops a turn at its time cap (see `_la_het_gio_luot`)."""
    if giay and giay > 0:
        phut = str(max(1, int(round(giay / 60))))
        vi_luot, en_luot = "Lượt này chạy quá " + phut + " phút", "This turn ran over " + phut + " minutes"
    else:
        vi_luot, en_luot = "Lượt này chạy quá lâu", "This turn ran too long"
    return localefmt.chu(
        vi_luot + " nên Antigravity CLI tự dừng. Đây là trần thời gian "
        "Javis đặt cho một lượt, không phải lỗi của Google hay cấu hình của bạn. Các bước đã chạy xong "
        "vẫn giữ kết quả.\n\n"
        "Nhắn \"làm tiếp\" để làm nốt phần còn lại, hoặc giao việc dài như vậy thành việc nền ở trang "
        "Việc. Trần này đến từ biến môi trường JAVIS_AGY_TIMEOUT (tính bằng giây): xoá biến đó hoặc đặt "
        "bằng 0 để bỏ trần.\n\n"
        "_Nguyên văn:_ " + (loi or "")[:400],
        en_luot + ", so Antigravity CLI stopped it. That is the time "
        "cap Javis sets for one turn, not a Google error or your configuration. Steps that finished keep "
        "their results.\n\n"
        "Send \"continue\" to finish the rest, or give a job this long to the background queue on the "
        "Work page. The cap comes from the environment variable JAVIS_AGY_TIMEOUT (in seconds): remove it "
        "or set it to 0 for no cap.\n\n"
        "_Raw message:_ " + (loi or "")[:400])


def nhan_prompt_qua_stdin() -> bool:
    """`--help` của bản này có TỰ KHAI là đọc prompt từ stdin không.

    ĐỌC KỸ TRƯỚC KHI DÙNG LẠI HÀM NÀY. Nó từng là chốt chặn quyết định đường đi của prompt, và
    đó là một bug im lặng suốt 0.30.0-0.32.2: `agy --help` KHÔNG hề có chữ "stdin" ở bất kỳ bản
    nào (đã đối chiếu hai bản dump help thật), nên hàm này trả False trên mọi máy, mọi phiên
    bản, vĩnh viễn. Nhánh stdin trong `query()` chưa từng chạy một lần nào, mọi lượt rơi hết
    xuống argv rồi đâm vào trần dòng lệnh của Windows.

    Sự thật, theo CHANGELOG CHÍNH CHỦ của `agy` (nguồn cấp 1, không phải suy đoán):
    - 1.1.1: "Fixed `agy -p` hanging when run inside a shell script or subprocess by no longer
      reading stdin when a prompt is provided via a flag."
    - 1.1.2: "... when stdin is consumed by a piped prompt."
    Tức `agy` ĐỌC stdin, với đúng một điều kiện: prompt KHÔNG được cấp qua cờ. Truyền
    `--print ""` (giá trị RỖNG) rồi bơm prompt qua stdin là công thức đúng - `_build_args()` đã
    làm sẵn như vậy từ đầu.

    Vì sao nhiều người đo ra "không nhận stdin": `agy` dùng Go stdlib `flag`, ở đó `--print` là
    cờ chuỗi, nên gõ `agy -p` trần rồi pipe vào sẽ thoát ngay với "flag needs an argument: -p".
    Đo trúng câu lỗi đó rồi kết luận nhầm là CLI không hỗ trợ stdin.

    Nay hàm này chỉ còn là một GỢI Ý cộng thêm, không phải chốt chặn: bản nào tự khai stdin thì
    khỏi cần lưới an toàn ở `query()` nữa.
    """
    txt = (_help_text() or "").lower()
    return "stdin" in txt


def phien_moi() -> str:
    return str(uuid.uuid4())


# ---------------------------------------------------------------------------
# Prompt DÀI: trần dòng lệnh của hệ điều hành, và đường vòng khi argv không đủ chỗ
# ---------------------------------------------------------------------------
# ĐO ngày 2026-08-13, và con số này đảo ngược cả cách hiểu vấn đề: system prompt của Javis trên
# một brain TRỐNG (chưa ký ức, chưa lịch sử) đã là 36.045 ký tự - riêng CLAUDE.md 27.172, cộng
# lớp agentic, chỉ mục năng lực, router skill và khối kênh. Windows chặn TỔNG dòng lệnh của tiến
# trình con ở 32767 (CreateProcess), nên trên Windows đường argv KHÔNG BAO GIỜ đủ chỗ, kể cả khi
# người dùng chỉ gõ "hi em".
#
# Bản 0.31.0 đọc nhầm triệu chứng thành "hội thoại quá dài" rồi dựng một câu báo lỗi khuyên mở
# hội thoại mới. Mở bao nhiêu hội thoại mới cũng vẫn dính, vì phần vượt trần là phần CỐ ĐỊNH.
# Tức bộ não này chết hẳn trên Windows suốt từ đó, mà lời báo lỗi lại chỉ sai hướng.
#
# Linux/macOS không có trần tổng, nhưng có trần cho MỘT tham số: MAX_ARG_STRLEN = 32 trang = 128KB.
# Hội thoại thật sự dài vẫn chạm được, nên chừa luôn.
def _tran_argv() -> int:
    """Quá bao nhiêu ĐƠN VỊ thì phải bỏ đường argv. Đọc `os.name` lúc gọi, không phải lúc import.

    Đơn vị ở đây KHÔNG phải ký tự Python - xem `_do_dai_argv`.
    """
    if os.name == "nt":
        return 30000        # trần thật 32767 (đơn vị UTF-16), chừa chỗ cho binary và các cờ
    return 120000           # Linux: MAX_ARG_STRLEN 131072 BYTE cho MỘT tham số


def _do_dai_argv(s: str) -> int:
    """Độ dài của một tham số theo ĐÚNG đơn vị hệ điều hành đếm khi áp trần.

    Vì sao không dùng thẳng `len()`: `len()` đếm KÝ TỰ Unicode, còn nhân Linux áp
    MAX_ARG_STRLEN theo BYTE của chuỗi đã mã hoá UTF-8. Tiếng Việt tốn ~1.3 byte mỗi ký tự
    (dấu tổ hợp còn hơn), nên một prompt 120.000 ký tự tiếng Việt là ~156.000 byte - vượt
    131.072 mà phép đo cũ vẫn kết luận "vừa argv", rồi Popen nổ
    `OSError: [Errno 7] Argument list too long`. Đúng lỗi người dùng báo 2026-08-30 khi chat
    dài bằng tiếng Việt; hội thoại tiếng Anh cùng độ dài thì lọt, nên nó trông như ngẫu nhiên.

    Windows đếm theo đơn vị mã UTF-16 của dòng lệnh, không phải byte UTF-8 - đo đúng thứ nó
    đếm thay vì quy đổi gần đúng.
    """
    s = str(s or "")
    if os.name == "nt":
        return len(s.encode("utf-16-le", errors="replace")) // 2
    return len(s.encode("utf-8", errors="replace"))


_NHO_DUONG = "antigravity-duong-prompt.json"
_HAN_NHO_AM = 86400.0     # "stdin không ăn" chỉ nhớ 24 giờ, xem `duong_prompt_dai`


def _tep_nho_duong() -> Path:
    """File nhớ đường gửi prompt đã đo được. Nhớ ra ĐĨA vì kết quả đo tốn một lượt gọi model."""
    try:
        import config
        base = Path(config.STATE_DIR)
    except Exception:
        base = Path(os.environ.get("JAVIS_STATE_DIR") or Path(__file__).parent)
    return base / _NHO_DUONG


def _chu_ky_cli(cli: str) -> str:
    """Vân tay của binary. Nâng cấp `agy` là chữ ký đổi -> tự đo lại thay vì tin bản nhớ cũ."""
    try:
        st = os.stat(cli)
        return f"{cli}|{int(st.st_mtime)}|{st.st_size}"
    except Exception:
        return cli or ""


def _doc_nho_duong() -> dict:
    try:
        return json.loads(_tep_nho_duong().read_text(encoding="utf-8")) or {}
    except Exception:
        return {}


def _ghi_nho_duong(d: dict):
    try:
        p = _tep_nho_duong()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        print(f"[antigravity duong prompt] {e}", file=sys.stderr)


# Ba công thức bơm prompt qua stdin, và không công thức nào chắc chắn đúng cho mọi bản `agy`.
# CHANGELOG 1.1.1 của Google nói nó đọc stdin "khi prompt không được cấp qua cờ", nhưng KHÔNG nói
# cú pháp. Ba cách hiểu câu đó, xếp theo mức sát nghĩa:
#   trong - không truyền `-p` gì cả, để CLI tự nhận ra stdin là ống dẫn chứ không phải bàn phím.
#   gach  - `-p -`, dấu gạch là quy ước "đọc stdin" của Unix (dpd-db dùng cách này với agy).
#   rong  - `-p ""`, cách agy2api dùng để chữa đúng lỗi WinError 206.
# Chủ repo ĐO trên máy Windows 2026-08-13: bản của họ CHỐI công thức `rong` bằng
# "Error: empty prompt. Usage: agy --print \"your prompt here\"" rồi thoát mã 1 - tức nó kiểm tra
# giá trị cờ TRƯỚC khi ngó tới stdin. Bài học không phải "đổi sang công thức khác" mà là: chuyện
# này không suy luận từ tài liệu được, phải hỏi thẳng binary trên máy đó. Nên thử lần lượt bằng
# một prompt tí hon có mã canary, cái nào vọng lại canary thì cái đó đúng.
_CT_STDIN = (("trong", []), ("gach", ["-p", "-"]), ("rong", ["-p", ""]))
_MA_CANARY = "JAVIS-STDIN-OK-7413"


def _do_stdin(cli: str, timeout: float = 75.0) -> str:
    """Hỏi thẳng binary: công thức stdin nào ăn. Trả tên công thức, hoặc "" nếu không cái nào.

    Công thức sai thường thoát ngay lập tức với một câu usage (không tốn lượt gọi model nào), nên
    phép đo này rẻ. Chỉ công thức ĐÚNG mới tốn đúng một lượt tí hon, và chỉ tốn một lần cho mỗi
    bản CLI vì kết quả nhớ ra đĩa.
    """
    for ten, co in _CT_STDIN:
        try:
            r = subprocess.run(
                [cli] + co,
                input=f"Trả lời đúng một dòng, chỉ gồm mã này, không thêm chữ nào: {_MA_CANARY}",
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=timeout, creationflags=_no_window())
        except Exception:
            continue
        if _MA_CANARY in ((r.stdout or "") + (r.stderr or "")):
            print(f"[antigravity] công thức stdin dùng được: {ten}", file=sys.stderr)
            return ten
    return ""


# Dấu hiệu "prompt không tới nơi" trong thứ CLI in ra. Nhận ra thì phải đổi đường ngay chứ không
# được đưa nguyên câu tiếng Anh cho người dùng rồi bỏ mặc - họ không sửa được gì với nó.
#
# Chỉ khớp những câu nói về CHÍNH prompt đầu vào. Bản trước khớp "prompt" + "required"/"missing"
# ở bất kỳ đâu trong câu lỗi, nên một lỗi kiểu "permission prompt required" (tool cần duyệt khi
# chạy nền) cũng bị đọc thành "CLI từ chối stdin" - và cả máy bị hạ xuống đường file ngữ cảnh,
# đúng cảnh chủ repo gặp 2026-11-03 trên agy 1.4.12 dù bản đó nhận stdin hoàn toàn bình thường.
def _la_loi_thieu_prompt(loi: str) -> bool:
    l = (loi or "").lower()
    return (("empty prompt" in l) or ("no prompt" in l)
            or ("prompt" in l and "usage:" in l)
            or ("prompt is required" in l) or ("prompt required" in l and "permission" not in l)
            or ("missing prompt" in l) or ("as its prompt" in l)
            or ("flag needs an argument" in l))


def duong_prompt_dai(cli: Optional[str] = None) -> str:
    """Prompt không nhét vừa argv thì đi đường nào: "stdin:<công thức>" hay "file".

    Ưu tiên stdin vì nó là đường TRUNG THỰC: prompt tới model nguyên vẹn, đúng thứ Javis gửi.
    Đường file phải nhờ chính model chịu mở file ra đọc, tức có xác suất trượt. Nhưng "ưu tiên"
    không có nghĩa là "mặc định tin": bản 0.33.1 mặc định stdin theo tài liệu và chủ repo lĩnh
    trọn "Error: empty prompt" ngay lượt đầu. Nên ở đây HỎI BINARY (xem `_do_stdin`), và chỉ khi
    không công thức nào ăn mới xuống đường file.

    Nhớ ra đĩa theo vân tay binary. Bất đối xứng có chủ ý: kết quả dương tính nhớ mãi, âm tính
    chỉ nhớ 24 giờ. Cửa thoát: JAVIS_AGY_PROMPT_DAI=stdin|file|argv.
    """
    ep = (os.environ.get("JAVIS_AGY_PROMPT_DAI") or "").strip().lower()
    if ep in ("file", "argv"):
        return ep
    nho = _doc_nho_duong()
    if ep == "stdin":
        # Ép stdin thì dùng công thức đã đo dương tính nếu có, không thì "trong" (không `-p`):
        # đúng câu CHANGELOG 1.1.1 và đo được trên 1.4.12. "rong" (`-p ""`) thì 1.4.12 chối
        # bằng "Error: empty prompt", nên mặc định cũ "stdin:rong" làm cửa thoát này hỏng hẳn.
        d = str(nho.get("duong") or "")
        return d if d.startswith("stdin:") and d != "stdin:" else "stdin:trong"
    cli = cli or find_antigravity_cli()
    if not cli:
        return "file"
    if nho.get("chu_ky") == _chu_ky_cli(cli):
        duong = str(nho.get("duong") or "")
        if duong.startswith("stdin"):
            return duong        # dương tính: nhớ mãi, bằng chứng chắc chắn rồi
        # Kết quả ÂM TÍNH có hạn, kết quả dương tính thì không. Bất đối xứng này là cố ý: "stdin
        # chạy được" là bằng chứng chắc chắn, còn "không công thức nào ăn" có thể chỉ là một lúc
        # chưa đăng nhập, mạng lỗi, hay quota hết. Nhớ vĩnh viễn theo chiều âm là đóng đinh cả
        # máy vào đường kém trung thực hơn vì đúng một lượt xui, mà chữ ký binary chỉ đổi khi
        # nâng cấp `agy` nên không có gì gỡ ra được.
        if duong == "file" and time.time() - float(nho.get("ts") or 0) <= _HAN_NHO_AM:
            return "file"
    ten = _do_stdin(cli)
    duong = f"stdin:{ten}" if ten else "file"
    _ghi_nho_duong({"chu_ky": _chu_ky_cli(cli), "duong": duong,
                    "vi_sao": "đo bằng mã canary", "ts": time.time()})
    return duong


def nho_duong(cli: Optional[str], duong: str, vi_sao: str = ""):
    """Ghi lại đường đã dùng được cho đúng bản binary này."""
    cli = cli or find_antigravity_cli()
    if not cli:
        return
    _ghi_nho_duong({"chu_ky": _chu_ky_cli(cli), "duong": duong, "vi_sao": vi_sao,
                    "ts": time.time()})


_THU_MUC_NGU_CANH = ".javis-agy"
_HAN_NGU_CANH = 3600.0      # file mồ côi quá một giờ thì dọn


def _don_ngu_canh_cu(thu_muc: Path):
    """Xoá file ngữ cảnh mồ côi. Bình thường mỗi lượt tự dọn file của mình trong `finally`, nhưng
    `kill -9`, mất điện, hay restart container giữa lượt thì không có `finally` nào chạy - mà thứ
    nằm lại là bản sao ký ức của người dùng, không phải một file tạm vô hại."""
    try:
        gio = time.time()
        for f in thu_muc.glob("ngu-canh-*.md"):
            try:
                if gio - f.stat().st_mtime > _HAN_NGU_CANH:
                    f.unlink()
            except Exception:
                pass
    except Exception:
        pass


def _viet_file_ngu_canh(cwd: str, noi_dung: str) -> tuple[str, str]:
    """Ghi cả gói (system prompt + hội thoại + câu hỏi) ra file, trả (đường tuyệt đối, đường nhắc).

    Ghi vào STATE_DIR của Javis chứ KHÔNG vào brain, và đây là chỗ đã suýt sai một cách đắt giá.
    Đặt trong brain thì tiện hơn (agent luôn đọc được file trong cwd của nó), nhưng file này là
    bản sao của system prompt + MEMORY.md + toàn bộ lịch sử hội thoại, mà đường sao lưu git của
    brain (`git_brain._backup_skip`) chỉ chặn theo danh sách cố định rồi cho qua mọi file .md.
    Một lượt đồng bộ chạy trúng lúc `agy` đang chạy là nguyên gói đó được commit và push lên
    remote của người dùng, và git giữ blob vĩnh viễn. Ngay bên cạnh, `Memory/conversations/` bị
    chặn khỏi backup CÓ CHỦ ĐÍCH vì "có thể chứa secret" - đi vòng qua đúng cái rào đó bằng cửa
    sau thì không phải là đánh đổi, mà là lỗi.

    STATE_DIR cũng chữa luôn ca cwd không ghi được: đường fast path gọi engine này với
    `cwd = os.getcwd()`, tức `/app` trong Docker - thư mục của root trong khi tiến trình chạy
    bằng user `javis`.

    Đổi lại phải cho `agy` quyền đọc thư mục đó bằng `--add-dir`, việc của người gọi.
    """
    try:
        import config
        goc = Path(config.STATE_DIR)
    except Exception:
        goc = Path(os.environ.get("JAVIS_STATE_DIR") or Path(__file__).parent)
    thu_muc = goc / _THU_MUC_NGU_CANH
    thu_muc.mkdir(parents=True, exist_ok=True)
    _don_ngu_canh_cu(thu_muc)
    ten = f"ngu-canh-{uuid.uuid4().hex[:12]}.md"
    p = thu_muc / ten
    p.write_text(noi_dung, encoding="utf-8")
    try:
        os.chmod(p, 0o600)      # có thể chứa ký ức riêng của người dùng
    except Exception:
        pass
    # Nhắc bằng đường TUYỆT ĐỐI vì file không còn nằm trong cwd nữa.
    return str(p), str(p)


def cau_hoi_moi_nhat(prompt: str) -> str:
    """Bóc ĐÚNG tin nhắn mới nhất của người dùng ra khỏi gói prompt Javis gửi cho `agy`.

    Vì `agy` không nối lại mạch, mỗi lượt Javis gửi cả lịch sử hội thoại đã gói bằng
    `compaction.bootstrap_prompt`: lịch sử cũ ở trên, rồi một dòng đánh dấu, rồi câu hỏi hiện
    tại ở CUỐI. Chỗ nào cần "câu hỏi thật" (lời nhắc trên dòng lệnh khi đi đường file) phải lấy
    phần SAU dấu đó. Bản trước lấy 1500 ký tự ĐẦU của cả gói, tức là tiêu đề khối lịch sử cộng
    một câu hỏi CŨ, rồi dán lên dòng lệnh dưới nhãn "tin nhắn mới nhất của người dùng". Model
    nào không đọc hết file ngữ cảnh (file dài hàng trăm nghìn ký tự, tool đọc file cắt cụt) là
    trả lời đúng câu hỏi cũ đó - chính cảnh "chat dài thì trả lời không liên quan, mở chat mới
    thì lại bình thường" mà người dùng báo 2026-09-18/19.
    Không có dấu (phiên mới, chưa có lịch sử) thì cả prompt là câu hỏi.
    """
    import bot_turn_block
    raw = bot_turn_block.split(prompt)[1]       # a bot's block in front of the message is not the question
    try:
        import compaction
        dau = compaction.CURRENT_REQUEST_MARKER
    except Exception:
        dau = "[YÊU CẦU HIỆN TẠI]"
    i = raw.rfind(dau)
    if i < 0:
        return raw.strip()
    return raw[i + len(dau):].strip()


# Câu hỏi chép lại trên dòng lệnh khi đi đường file được dài tới đâu. Trần thật là dòng lệnh
# Windows (~30.000 đơn vị, xem `_tran_argv`) trừ đi phần lời nhắc và các cờ, nên 6.000 còn xa
# trần; 1.500 của bản trước quá ít, dán một bài viết là mất luôn câu chốt ở cuối (chủ repo
# 2026-09-20). Dài hơn trần thì giữ đầu + đuôi, lược đoạn giữa.
_TRAN_NHAC_CAU_HOI = 6000
_DAU_NHAC_CAU_HOI = 4000
_DUOI_NHAC_CAU_HOI = 2000


def _clip_request(request: str) -> str:
    """Keep the head and the tail of a long request: the instruction sits in its first or its last sentence."""
    if len(request) <= _TRAN_NHAC_CAU_HOI:
        return request
    return (request[:_DAU_NHAC_CAU_HOI].rstrip()
            + "\n[... middle left out here, the full text is at the end of this message ...]\n"
            + request[-_DUOI_NHAC_CAU_HOI:].lstrip())


# The first message of a new agy thread carries Javis's whole context: no system prompt flag exists, so the
# instructions go in front and the user's message comes LAST. agy cuts the END of a message that is too long and
# leaves "<truncated N bytes>" in its place (owner report 2026-11-27: an assistant with a 52.8 KB memory file, asked
# "can you make images?", saw its memory cut at line 234 and answered "your request was cut off, please resend
# it"). Past this size the latest message is also copied to the TOP, so whatever agy cuts, the question survives.
# Below it nothing changes. JAVIS_AGY_FIRST_MESSAGE_GUARD (bytes) moves the line; 0 copies it on every first message.
FIRST_MESSAGE_GUARD_BYTES = 32000


def _first_message_guard_bytes() -> int:
    try:
        return max(0, int(os.environ.get("JAVIS_AGY_FIRST_MESSAGE_GUARD") or FIRST_MESSAGE_GUARD_BYTES))
    except ValueError:
        return FIRST_MESSAGE_GUARD_BYTES


def first_message(instructions: Optional[str], prompt: str) -> str:
    """The text that opens a new thread: instructions, then the prompt, with the latest message copied on top
    when the whole is long enough for agy to cut its end (see FIRST_MESSAGE_GUARD_BYTES). What Javis prepared for the
    message of a customer bot (bot_turn_block.py: documents, who is writing) moves to the top with it, for the same
    reason: at the end it would be the first thing agy cuts."""
    instr = (instructions or "").strip()
    text = (instr + "\n\n" + prompt) if instr else prompt
    if len(text.encode("utf-8", errors="replace")) <= _first_message_guard_bytes():
        return text
    request = cau_hoi_moi_nhat(prompt)
    if not request:
        return text
    import bot_turn_block
    block, rest = bot_turn_block.split(prompt)
    if block:
        text = (instr + "\n\n" + rest) if instr else rest
    return ("[LATEST USER MESSAGE, copied to the top because this message is long and its end may be cut off. "
            "The same message is at the very end. Read the instructions below, then answer it once. If you see a "
            "'<truncated' marker further down, part of the context is missing: still answer this message as well "
            "as you can, never ask the user to send it again.]\n"
            f"{block}{_clip_request(request)}\n[END OF COPY]\n\n" + text)


def _loi_nhac_file(duong_dan: str, cau_hoi: str) -> str:
    """Prompt NGẮN thay cho cả gói: bảo model tự mở file ngữ cảnh ra đọc.

    Câu hỏi thật vẫn được nhắc lại ở đây (cắt ngắn) chứ không chỉ nằm trong file. Đó là lưới an
    toàn: bản CLI nào bướng không chịu đọc file thì ít ra vẫn trả lời đúng câu người dùng hỏi,
    chỉ thiếu luật riêng của Javis, chứ không trả lời trống trơn. Phải là câu hỏi MỚI NHẤT
    (xem `cau_hoi_moi_nhat`), không phải đoạn đầu của gói lịch sử.
    """
    hoi = cau_hoi_moi_nhat(cau_hoi)
    if len(hoi) > _TRAN_NHAC_CAU_HOI:
        # Giữ CẢ ĐẦU LẪN ĐUÔI chứ không chỉ đầu: người dùng dán một bài dài thì chỉ dẫn hay
        # nằm ở câu mở ("viết lại đoạn sau") hoặc ở câu chốt cuối ("đoạn trên hãy tóm tắt").
        # Cắt đầu là mất câu chốt, cắt đuôi là mất câu mở; đoạn giữa mới là phần ít quan
        # trọng nhất và vẫn có đủ trong file ngữ cảnh.
        hoi = (hoi[:_DAU_NHAC_CAU_HOI].rstrip()
               + "\n[... đoạn giữa đã lược, bản đầy đủ nằm trong file ngữ cảnh ...]\n"
               + hoi[-_DUOI_NHAC_CAU_HOI:].lstrip())
    return (
        f"BẮT BUỘC LÀM TRƯỚC: mở và đọc HẾT file `{duong_dan}`.\n"
        "File đó chứa toàn bộ chỉ dẫn hệ thống, bộ nhớ và lịch sử hội thoại của bạn. Đọc xong "
        "thì hành xử đúng theo nó và trả lời tin nhắn mới nhất của người dùng (nằm ở cuối file, "
        "và được chép lại ở cuối lời nhắc này). Các câu hỏi cũ hơn trong file ĐÃ được trả lời "
        "rồi, không trả lời lại. Không nhắc tới file này trong câu trả lời, không tóm tắt nó.\n"
        "Nếu KHÔNG mở được file (không có quyền, không tìm thấy), đừng im lặng và cũng đừng đoán: "
        "trả lời câu hỏi dưới đây rồi nói thẳng ở cuối là bạn không đọc được file ngữ cảnh.\n"
        "(Phải đi qua file vì hệ điều hành chặn độ dài dòng lệnh, không nhét thẳng vào đây được.)\n\n"
        f"Tin nhắn mới nhất của người dùng:\n{hoi}"
    )


_CANH_BAO_CHUA_DOC = (
    "\n\n_(Lưu ý của Javis: bản `agy` trên máy này không mở file ngữ cảnh, nên lượt vừa rồi trả "
    "lời mà chưa có system prompt và bộ nhớ của Javis. Muốn chuẩn thì nâng cấp `agy` lên bản mới "
    "(nhận prompt qua stdin), hoặc đổi bộ não khác ở trang Models.)_"
)
_CANH_BAO_CHUA_DOC_EN = (
    "\n\n_(Note from Javis: the `agy` version on this machine does not open the context file, so the last "
    "answer was given without Javis's system prompt and memory. To fix this, upgrade `agy` to a newer version "
    "(that takes the prompt over stdin), or switch to another brain on the Models page.)_"
)
# Bơm stdin theo mẩu bao nhiêu byte. 4096 là kích thước một trang ống dẫn: đủ nhỏ để bên đọc
# nhận từng mẩu rời, đủ lớn để không tốn hàng chục nghìn lời gọi ghi.
_MAU_STDIN = 4096


def _ghi_stdin(proc, s: str) -> None:
    """Bơm prompt vào stdin, KHÔNG BAO GIỜ cắt giữa một ký tự UTF-8.

    Vì sao phải cẩn thận tới mức này (chủ repo báo 2026-08-13, kèm ảnh): chat qua Antigravity
    trên Windows ra chữ hỏng kiểu "gm", "hn", "tng" - mỗi ký tự tiếng Việt 3 byte
    biến thành đúng 3 dấu hỏi kim cương (U+FFFD). Đó là chữ ký của một bên đọc gọi
    `buffer.toString("utf8")` trên TỪNG MẨU ống dẫn thay vì dùng bộ giải mã tăng dần: mẩu nào
    kết thúc giữa một ký tự thì mấy byte lẻ thành U+FFFD hết.

    ĐÃ ĐO trên máy này: lớp đọc của Javis KHÔNG dính lỗi đó (test `_gia` cắt byte giữa ký tự,
    chữ vẫn ghép lại nguyên vẹn - `io.TextIOWrapper` dùng bộ giải mã tăng dần đúng chuẩn). Và
    các chữ hỏng chủ repo gửi ("gồm", "hạn", "từng", "đồng bộ") đều là từ trong system prompt
    của Javis, tức chúng hỏng trên đường VÀO chứ không phải đường ra. Nên bên cắt nhầm là bộ
    đọc stdin của `agy`.

    Javis không sửa được `agy`, nhưng chỉnh được chỗ mình ĐẶT ranh giới: ghi từng mẩu kết thúc
    đúng biên ký tự rồi flush. Bên kia đọc bao nhiêu mẩu cũng được, ranh giới nào cũng rơi vào
    giữa hai ký tự trọn vẹn. Ghi thẳng dạng BYTE còn tránh luôn chuyện `\\n` bị dịch thành
    `\\r\\n` trên Windows (chế độ text làm vậy) - prompt tới nơi đúng nguyên văn.
    """
    b = s.encode("utf-8")
    f = getattr(proc.stdin, "buffer", None) or proc.stdin
    nhi_phan = f is not proc.stdin or "b" in getattr(proc.stdin, "mode", "")
    i = 0
    while i < len(b):
        j = min(i + _MAU_STDIN, len(b))
        # Lùi về biên ký tự: byte 10xxxxxx là byte NỐI, không được đứng đầu một mẩu.
        while j < len(b) and (b[j] & 0xC0) == 0x80:
            j -= 1
        mau = b[i:j]
        f.write(mau if nhi_phan else mau.decode("utf-8"))
        try:
            f.flush()
        except Exception:
            pass
        i = j


_CANH_BAO_HONG_DAU = (
    "\n\n_(Lưu ý của Javis: bản `agy` trên máy này làm hỏng dấu tiếng Việt khi nhận prompt dài "
    "(chữ biến thành `�`), và đổi đường gửi cũng không cứu được. Lỗi nằm trong chính CLI, "
    "Javis không vá được - nâng cấp `agy` lên bản mới, hoặc đổi bộ não khác ở trang Models.)_"
)
_CANH_BAO_HONG_DAU_EN = (
    "\n\n_(Note from Javis: the `agy` version on this machine breaks Vietnamese diacritics in long prompts "
    "(letters turn into `�`), and switching the delivery route did not help. The bug is in the CLI itself, "
    "Javis cannot patch it - upgrade `agy`, or switch to another brain on the Models page.)_"
)
_CANH_BAO_DOC_HONG = (
    "\n\n_(Lưu ý của Javis: `agy` có thử mở file ngữ cảnh nhưng KHÔNG đọc được (thường là do mức "
    "quyền hoặc sandbox chặn), nên lượt vừa rồi trả lời mà chưa có system prompt và bộ nhớ của "
    "Javis. `agy` từ bản 1.1.1 nhận prompt qua stdin và Javis tự đo lại đường đó mỗi ngày; muốn "
    "ép ngay thì đặt biến môi trường JAVIS_AGY_PROMPT_DAI=stdin.)_"
)
_CANH_BAO_DOC_HONG_EN = (
    "\n\n_(Note from Javis: `agy` tried to open the context file but could NOT read it (usually blocked by "
    "the permission level or sandbox), so the last answer was given without Javis's system prompt and "
    "memory. `agy` 1.1.1 and later takes the prompt over stdin, and Javis re-measures that route daily; "
    "to force it now, set the environment variable JAVIS_AGY_PROMPT_DAI=stdin.)_"
)


_TU_LOI_DOC = ("error", "fail", "denied", "not found", "no such", "permission",
               "cannot", "can't", "unable")


def _su_kien_doc_file(ev: dict, ten_ngan: str) -> str:
    """Một sự kiện của `agy` nói gì về chuyện đọc file ngữ cảnh: "doc_duoc", "da_thu" hay "".

    Phải nhận HAI hình dạng stream. Bản đầu chỉ biết `{"type": "tool_result", ...}`, còn `agy`
    1.x (đo 2026-11-04 trên 1.4.12) phát mọi thứ dưới dạng
    `{"event": "step_update", "step_update": {"step_type": "tool", "state": "DONE",
    "tool_info": {"name": "read_file", "parameters": {"Path": ...}, "output": "1 lines, 34 bytes"}}}`.
    Không có chữ `tool_result` nào, nên MỌI sự kiện nhắc tên file bị tính là "đã thử mà hỏng" và
    mọi lượt đi đường file bị dán câu "KHÔNG đọc được" - trong khi model đọc trọn file. Người
    dùng thấy cảnh báo, tin rằng Javis quên luật, mà thật ra không quên gì.
    """
    if not ten_ngan or ten_ngan not in str(ev):
        return ""
    su = ev.get("step_update") if isinstance(ev.get("step_update"), dict) else None
    if su is not None:
        if str(su.get("step_type") or "").lower() != "tool":
            return "da_thu"       # câu trả lời nhắc tên file: chưa chứng minh được gì
        ti = su.get("tool_info") if isinstance(su.get("tool_info"), dict) else {}
        if ten_ngan not in str(ti.get("parameters") or ""):
            return "da_thu"
        trang_thai = str(su.get("state") or "").upper()
        if trang_thai != "DONE":
            return "da_thu"       # ACTIVE (đang chạy) hoặc ERROR/CANCELED
        tt = (str(ti.get("output") or "") + " " + str(su.get("error") or ti.get("error") or ""))
        if any(k in tt[:300].lower() for k in _TU_LOI_DOC):
            return "da_thu"
        return "doc_duoc"
    t = str(ev.get("type") or ev.get("event") or "").lower()
    if t in ("tool_result", "tool_output"):
        tt = (str(ev.get("status") or "") + " "
              + str(ev.get("output") or ev.get("content") or "")[:300]).lower()
        return "da_thu" if any(k in tt for k in _TU_LOI_DOC) else "doc_duoc"
    return "da_thu"


# ---------------------------------------------------------------------------
# Mức quyền
# ---------------------------------------------------------------------------
BOT_TEMP_DIR = ".tmp"
_TEMP_VARS = ("TMPDIR", "TMP", "TEMP")


def bot_temp_env(env, cwd) -> dict:
    """`env` with the temp folder moved inside a bot or account turn's own empty folder (`cwd/.tmp`).

    Measured on agy 1.5.32 (D9, 2026-12-16, five rounds on the owner's machine, on the path a bot turn takes): in an
    `agy acp` session without --dangerously-skip-permissions, agy reads and writes inside its working folder without
    asking and asks before any read or write elsewhere (HOME, the state folder, the folder next to its own) and before
    every shell command. The one other place it reads and writes without asking is the system temp folder, and that
    place follows TMPDIR: with TMPDIR on a private folder, a read or write in /tmp asks too. So a turn whose every
    permission request is refused (agy_acp.BOT_POLICY) reaches nothing outside its emptied folder, and the tripwire
    is a second net instead of the only one. TMP and TEMP are the names Windows reads.
    """
    out = dict(env or {})
    tmp = Path(str(cwd)) / BOT_TEMP_DIR
    try:
        tmp.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        print(f"[antigravity bot] {tmp}: {type(e).__name__}: {e}", file=sys.stderr)
    for k in _TEMP_VARS:
        out[k] = str(tmp)
    return out


# What a turn below Full access is told (`AntigravityCLI.hub_only`): its own tools reach the scratch folder only.
# It goes with the message, not with the instructions: a thread keeps those, and its next turn may be at Full access.
HUB_ONLY_RULE = ("# === TOOLS FOR THIS MESSAGE ===\nThis message runs below Full access; a later one may not. For now your "
                 "own file tools only work inside your working folder, an empty scratch folder, and terminal commands are "
                 "refused. For the "
                 "brain's files and every connected service use the tools of the Javis MCP server (its name starts "
                 "with javis): javis_read_file, javis_list_dir, javis_search_files, javis_write_file and the others. A "
                 "refusal is a permission rule, not a broken tool: do not try the same step another way "
                 "now.\n\n")
_scratch_lock = threading.Lock()
_scratch_used: set = set()


def take_scratch(key: str) -> str:
    """An empty folder for one turn below Full access. The same key gets the same folder again (agy keeps a record per
    folder), or the next free one while an earlier turn of that key is still running. Emptied before each turn: what one
    turn left there, an `.agents` config included, never reaches the next. Give it back with `drop_scratch`."""
    import config
    base = Path(config.STATE_DIR) / "agy_scratch"
    name = hashlib.sha1(str(key).encode("utf-8")).hexdigest()[:12]
    with _scratch_lock:
        n = 0
        while str(base / f"{name}-{n}") in _scratch_used:
            n += 1
        p = base / f"{name}-{n}"
        _scratch_used.add(str(p))
    shutil.rmtree(p, ignore_errors=True)
    p.mkdir(parents=True, exist_ok=True)
    if any(p.iterdir()):             # something could not be deleted: never start on top of it
        free_scratch(str(p))
        raise OSError(f"{p.name} could not be emptied")
    return str(p)


class _HeldLaneFailed(Exception):
    """`agy acp` could not open the session of a turn below Full access, and the caller named another lane for it."""


def can_hold() -> bool:
    """Can this machine's agy run a turn below Full access as `hub_only` describes: it has `agy acp`, not switched off."""
    import agy_acp
    return agy_acp.enabled() and agy_acp.available()


def drop_scratch(path: str) -> None:
    """The turn is over: delete its folder and give the name back. What cannot be deleted now goes at the next take."""
    shutil.rmtree(path, ignore_errors=True)
    free_scratch(path)


def free_scratch(path: str) -> None:
    with _scratch_lock:
        _scratch_used.discard(str(path))


def co_quyen_cho_mode(mode: Optional[str]) -> list[str]:
    """Ba mức quyền của Javis -> cờ của `agy`. Giá trị lạ về nấc CHẶT NHẤT (fail-closed).

    Chỉ có `--dangerously-skip-permissions` (tự duyệt mọi tool) và `--sandbox` (siết terminal)
    là thấy trong tài liệu. KHÔNG có nấc "chỉ đọc" tương đương `--approval-mode plan` của Gemini
    CLI, nên `suggest` ở đây được siết bằng SANDBOX cộng với lời dặn trong system prompt, chứ
    không phải một cái chốt cứng của CLI. Khác biệt này phải nói thật ở tài liệu, đừng để người
    dùng tưởng mức Chỉ đọc do CLI chặn như bên Gemini.
    """
    m = str(mode or "").strip().lower()
    co: list[str] = []
    if m in ("full", "auto"):
        # auto = được ghi file nháp trong brain. Headless mà dừng lại hỏi duyệt là treo tới hết
        # giờ, nên vẫn phải tự duyệt; rào tiền/đơn/đăng bài nằm ở MCP Hub chứ không ở đây.
        #
        # auto KHÔNG còn kèm `--sandbox` (đo 2026-09-19 trên agy 1.2.7, task t_305e712a90f4):
        # `agy --sandbox --dangerously-skip-permissions -p "ls"` in "root agent idle; waiting up
        # to 5s for 1 background task(s)" rồi "terminating 1 background task(s) on exit" mà KHÔNG
        # có kết quả nào. Hai cờ đi cùng nhau khiến tool shell của agy chạy như một việc nền, và
        # chế độ in một lượt (-p) tự huỷ nó sau 5 giây trước khi tool kịp trả lời. Bỏ `--sandbox`
        # là chạy đúng (đo 4 lần mỗi bên). Mọi việc Kanban/Loop/Workflow ở mức auto cần shell
        # hay ghi file thật đều chết câm vì tổ hợp này, còn model vẫn trả lời trôi chảy nên log
        # không có lấy một dòng lỗi. Rào hành động ra ngoài vốn nằm ở MCP Hub chứ không ở
        # `--sandbox`, nên bỏ cờ không mất lớp phòng vệ thật nào.
        if co_co("--dangerously-skip-permissions"):
            co.append("--dangerously-skip-permissions")
        return co
    # suggest + mọi giá trị lạ: bật sandbox nếu bản CLI có. suggest không tự duyệt tool nên
    # không dính tổ hợp hỏng ở trên.
    #
    # Đo 2026-12-16 trên agy 1.5.32 (D9): `--help` không còn liệt kê `--sandbox` nên nhánh này không truyền gì, và có
    # truyền thì agy vẫn nhận nhưng không đổi được điều gì đo thấy. Rào thật của suggest là agy hỏi quyền trước mọi
    # việc ngoài thư mục làm việc (lượt bot trả lời "không", agy_acp.BOT_POLICY) cộng TMPDIR riêng (bot_temp_env).
    if co_co("--sandbox"):
        co.append("--sandbox")
    return co


# ---------------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------------
def _tach_model(doc) -> list[str]:
    """Bóc danh sách model từ thứ `agy models` trả về, chấp NHIỀU hình dạng.

    CHƯA ĐO được khoá thật của JSON, nên nhận cả list chuỗi lẫn list dict với các khoá hay gặp.
    Thà rộng còn hơn kén: kén sai một khoá là trình chọn model rỗng trơn.
    """
    if isinstance(doc, dict):
        for k in ("models", "data", "items", "result"):
            if isinstance(doc.get(k), list):
                doc = doc[k]
                break
    if not isinstance(doc, list):
        return []
    ra: list[str] = []
    for m in doc:
        if isinstance(m, str):
            ten = m.strip()
        elif isinstance(m, dict):
            ten = ""
            for k in ("slug", "id", "model", "name", "label", "display_name"):
                v = m.get(k)
                if isinstance(v, str) and v.strip():
                    ten = v.strip()
                    break
        else:
            ten = ""
        if ten and ten not in ra:
            ra.append(ten)
    return ra


# cli path -> the binary signature (`_chu_ky_cli`) that refused `models --output-format json`.
# An upgrade changes the signature, so a newer agy is asked again.
_MODELS_JSON_REFUSED: dict = {}


def list_models(env: Optional[dict] = None) -> Optional[list]:
    """Danh sách model hỏi thẳng CLI. None = chưa cài CLI (phía trên còn biết mà nói lý do).

    `env`: variables of the plan account to ask (`plan_accounts.run_env`), merged over the server's own; None or {}
    asks account 1 (#2193: an extra account may be offered other models than account 1).

    Không giữ bảng model chép tay: Google đổi tên model liên tục, và chính người dùng mới là
    người biết tài khoản mình được cấp những gì. `agy models` trả đúng thứ hiện trong trình
    chọn của Antigravity IDE.
    """
    cli = find_antigravity_cli()
    if not cli:
        return None
    run_env = {**child_env.for_engine(), **env} if env else None   # `agy models` only lists, no agent turn
    # Bản >= 1.1.12 có --output-format cho `models`; bản cũ thì chỉ in chữ. Thử JSON trước.
    # 1.5.15 dropped the flag from `models` again ("flags provided but not defined"), so every
    # refresh paid for a failing process first. A binary that refused it once is not asked again.
    if co_co("--output-format") and _MODELS_JSON_REFUSED.get(cli) != _chu_ky_cli(cli):
        try:
            r = subprocess.run([cli, "models", "--output-format", "json"], capture_output=True,
                               text=True, encoding="utf-8", errors="replace", timeout=30,
                               creationflags=_no_window(), stdin=subprocess.DEVNULL, env=run_env)
            if r.returncode == 0 and (r.stdout or "").strip():
                ds = _tach_model(json.loads(r.stdout))
                if ds:
                    return ds
            elif "not defined" in ((r.stderr or "") + (r.stdout or "")):
                _MODELS_JSON_REFUSED[cli] = _chu_ky_cli(cli)
        except Exception:
            pass
    try:
        # stdin=DEVNULL cùng lý do với _help_text: chưa đăng nhập là `agy` mở menu chờ bàn
        # phím; cắt stdin cho nó thoát nhanh thay vì ngồi đủ 30 giây.
        r = subprocess.run([cli, "models"], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=30, creationflags=_no_window(),
                           stdin=subprocess.DEVNULL, env=run_env)
    except Exception:
        return []
    if r.returncode != 0:
        return []
    # In chữ thuần. Đo trên `agy models` 1.1.12 (người dùng gửi kèm `cat -A`):
    #
    #     Fetching available models...
    #     gemini-3.6-flash-high^IGemini 3.6 Flash (High)$
    #     claude-sonnet-4-6^IClaude Sonnet 4.6 (Thinking)$
    #
    # Hai chỗ bản đầu làm sai, và cả hai đều hỏng LẶNG LẼ:
    #
    # 1. Cắt cột bằng `\s{2,}` - biểu thức đó KHÔNG khớp một tab đơn. Nên cả dòng
    #    "gemini-3.6-flash-high\tGemini 3.6 Flash (High)" bị lấy làm mã model, rồi truyền nguyên
    #    vào `--model`. `agy` không có model tên như vậy nên thoát mã 1 ở MỌI lượt chat - tức
    #    provider này không dùng được ở bất kỳ máy nào.
    # 2. Dòng thông báo "Fetching available models..." không bị lọc nên hiện như một model
    #    trong trình chọn.
    #
    # Lọc theo khoảng trắng là đủ và đúng bản chất: mã model là một slug, không bao giờ có
    # khoảng trắng; còn mọi câu thông báo thì luôn có.
    ra: list[str] = []
    for dong in (r.stdout or "").splitlines():
        d = dong.strip().lstrip("*->•").strip()
        if not d or d.endswith(":"):
            continue
        d = re.split(r"\t|\s{2,}", d)[0].strip()
        if not d or " " in d:
            continue
        if d not in ra:
            ra.append(d)
    return ra


# ---------------------------------------------------------------------------
# Đăng nhập
# ---------------------------------------------------------------------------
_AUTH_CACHE: dict = {"ts": 0.0, "val": None}
_AUTH_TTL = 60.0


# ---- Disconnect from the Models page ----
#
# `agy` keeps its Google session in the OS keyring, which Javis cannot touch. Until 05/11/2026 the card had no Disconnect
# button at all for that reason, so an owner whose Google plan ran out had no way to tell Javis "stop using this one"
# (owner's report, 05/11/2026). Disconnect now does what it honestly can: it runs the CLI's own sign-out when the
# binary on this machine lists one in `--help`, and otherwise switches the card off IN JAVIS (`model.antigravity_off`).
# The keyring session stays; "Connect again" on the card switches it back on.
_OFF_KEY = "antigravity_off"


def javis_off() -> bool:
    """The owner switched this card off in Javis. Read from settings (cached by mtime, so cheap on every call)."""
    try:
        import config as cfgmod
        return bool((cfgmod.read_settings().get("model") or {}).get(_OFF_KEY))
    except Exception:
        return False


def _off_status() -> dict:
    return {"connected": False, "method": "", "email": "", "javis_off": True,
            "error": localefmt.chu("Đã ngắt khỏi Javis. Bấm Kết nối lại để dùng tiếp.",
                                   "Disconnected from Javis. Tap Connect again to use it.")}


def logout_argv() -> Optional[list]:
    """The sign-out command of the `agy` on this machine, or None when its `--help` lists none.

    Measured, not guessed (see the top of this file): a subcommand the binary does not list is never run."""
    cli = find_antigravity_cli()
    txt = _help_text() if cli else ""
    if not txt:
        return None
    for words in (("auth", "logout"), ("logout",), ("signout",), ("sign-out",)):
        if re.search(r"(?m)^\s*" + r"\s+".join(map(re.escape, words)) + r"\b", txt):
            return [cli, *words]
    return None


def forget_status() -> None:
    """Drop the cached sign-in answer so the next look asks again."""
    _AUTH_CACHE.update(ts=0.0, val=None)


def logout() -> dict:
    """Run the CLI's own sign-out when there is one. {ok, cli_logout, error}. Never raises."""
    argv = logout_argv()
    if not argv:
        return {"ok": True, "cli_logout": False}
    try:
        r = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=30, creationflags=_no_window(), stdin=subprocess.DEVNULL)
    except Exception as e:
        return {"ok": True, "cli_logout": False, "error": f"{type(e).__name__}: {e}"}
    forget_status()
    if r.returncode != 0:
        return {"ok": True, "cli_logout": False,
                "error": ((r.stderr or r.stdout or "").strip()[:300] or f"exit {r.returncode}")}
    return {"ok": True, "cli_logout": True}


def auth_status(bo_qua_cache: bool = False) -> dict:
    """Đã đăng nhập chưa: {connected, method, email, error}.

    Khác Gemini CLI ở một điểm quyết định cách viết hàm này: `agy` giữ phiên trong KEYRING của
    hệ điều hành, không có file credential nào để soi. Nên không có đường nào rẻ hơn là hỏi
    chính CLI - và vì trang Models gọi hàm này mỗi lần mở, phải nhớ kết quả một phút, đúng lý
    do mà một `auth_status()` đọc-file cố tránh đẻ tiến trình.

    Dùng `models` làm phép thử vì nó cần tài khoản mới trả được danh sách, lại rẻ hơn nhiều so
    với chạy hẳn một lượt chat.
    """
    cli = find_antigravity_cli()
    if not cli:
        return {"connected": False, "method": "", "email": "",
                "error": _chua_cai()}
    if javis_off():
        return _off_status()
    now = time.time()
    if not bo_qua_cache and _AUTH_CACHE["val"] and now - _AUTH_CACHE["ts"] < _AUTH_TTL:
        return _hien_auth(_AUTH_CACHE["val"])
    ds = list_models()
    if ds:
        d = {"connected": True, "method": _METHOD_KEYRING, "email": "", "error": ""}
    else:
        # Nói rõ chuyện ĐÚNG USER (16/08): nhiều người đã đăng nhập agy thành công qua SSH
        # nhưng bằng user khác (vd root), còn Javis chạy bằng user riêng nên không thấy gì -
        # "đã cài rồi mà Javis không nhận". Trang Code của dashboard mở shell bằng chính user
        # của Javis nên đăng nhập ở đó là chắc ăn nhất.
        d = {"connected": False, "method": "", "email": "",
             "error": "Đã cài Antigravity CLI nhưng phiên của Javis chưa đăng nhập. Mở trang "
                      "Code (Terminal) NGAY TRONG Javis, gõ `agy` rồi làm theo hướng dẫn - "
                      "phải đăng nhập bằng ĐÚNG user đang chạy Javis; SSH bằng user khác "
                      "(vd root) đăng nhập xong Javis vẫn không thấy."}
    _AUTH_CACHE.update(ts=now, val=dict(d))
    return _hien_auth(d)


# Cache trạng thái giữ chữ tiếng Việt (nó được làm mới ở thread nền, không có ai đang nhìn);
# lúc trả ra mới chọn theo ngôn ngữ giao diện của người hỏi.
_METHOD_KEYRING = "google (keyring của máy)"
_AUTH_EN = {
    _METHOD_KEYRING: "google (machine keyring)",
    "Đã cài Antigravity CLI nhưng phiên của Javis chưa đăng nhập. Mở trang "
    "Code (Terminal) NGAY TRONG Javis, gõ `agy` rồi làm theo hướng dẫn - "
    "phải đăng nhập bằng ĐÚNG user đang chạy Javis; SSH bằng user khác "
    "(vd root) đăng nhập xong Javis vẫn không thấy.":
        "Antigravity CLI is installed but Javis's session is not signed in. Open the "
        "Terminal page RIGHT IN Javis, type `agy` and follow the steps - "
        "you must sign in as the SAME user that runs Javis; signing in over SSH as another user "
        "(e.g. root) still leaves Javis unable to see it.",
}


def _chua_cai() -> str:
    return localefmt.chu(f"Chưa cài Antigravity CLI. Cài một lần: {lenh_cai()}",
                         f"Antigravity CLI is not installed. Install it once: {lenh_cai()}")


def _hien_auth(d: dict) -> dict:
    ra = dict(d)
    for k in ("method", "error"):
        v = ra.get(k) or ""
        if v in _AUTH_EN:
            ra[k] = localefmt.chu(v, _AUTH_EN[v])
    return ra


_AUTH_LAM_MOI = {"dang_chay": False}   # single-flight: một thread làm mới là đủ


def auth_status_nen() -> dict:
    """Trạng thái đăng nhập cho HOT PATH (/settings, /providers): trả NGAY từ cache, KHÔNG
    bao giờ đẻ tiến trình trong luồng gọi. Cache hết hạn thì đá một thread nền làm mới
    (single-flight), kết quả dùng cho lượt hỏi sau.

    Vì sao phải có bản riêng thay vì gọi auth_status(): auth_status hỏi chính `agy` (một
    `--help` 20s + hai lượt `models` 30s khi binary treo), mà _providers_view chạy NGAY TRONG
    handler async của GET /settings - tức trên event loop. Một `agy` hỏng là MỌI trang của
    dashboard cùng đứng hình theo: nút xám hết, không đổi được model, trang Cập nhật báo
    "không kiểm tra được phiên bản", và cài đè source mới cũng không hết vì binary hỏng vẫn
    nằm trên PATH (khách báo đúng nguyên văn cảnh này, 2026-08-30).

    Đánh đổi nói thẳng: lần hỏi ĐẦU TIÊN sau khi khởi động trả "chưa rõ, đang kiểm" thay vì
    chặn để chờ câu trả lời thật - thẻ Models có thể hiện "chưa kết nối" vài giây rồi tự đúng
    lại ở lượt vẽ sau. Đó là cái giá đúng để đổi lấy việc app không bao giờ chết theo CLI.
    """
    cli = find_antigravity_cli()
    if not cli:
        return {"connected": False, "method": "", "email": "",
                "error": _chua_cai()}
    if javis_off():
        return _off_status()
    now = time.time()
    cu = _AUTH_CACHE["val"]
    if cu and now - _AUTH_CACHE["ts"] < _AUTH_TTL:
        return _hien_auth(cu)
    if not _AUTH_LAM_MOI["dang_chay"]:
        _AUTH_LAM_MOI["dang_chay"] = True

        def _lam_moi():
            try:
                auth_status(bo_qua_cache=True)
            except Exception as e:   # không để thread nền chết câm mang theo cờ single-flight
                print(f"[antigravity] làm mới auth_status lỗi: {e}", file=sys.stderr)
            finally:
                _AUTH_LAM_MOI["dang_chay"] = False

        threading.Thread(target=_lam_moi, daemon=True, name="agy-auth-refresh").start()
    if cu:
        return _hien_auth(cu)   # cache cũ còn hơn chặn cả app: sai lệch tối đa một vòng làm mới
    return {"connected": False, "method": "", "email": "", "error": "", "dang_kiem": True}


def login_huong_dan() -> dict:
    """Hướng dẫn đăng nhập. KHÔNG có nút bấm trên dashboard, và đó là quyết định có lý do.

    `agy` giữ token trong keyring hệ điều hành chứ không phải file, nên Javis không bắc cầu
    token hộ được như Javis từng làm với Gemini CLI (đường đó đã gỡ). Dựng một nút
    "Đăng nhập" rồi bên dưới không làm gì được thì tệ hơn là nói thẳng phải gõ một lệnh.

    Điểm sáng cho người chạy VPS: `agy` tự nhận biết phiên từ xa và IN RA một đường link để mở
    trên máy có trình duyệt, nên không cần màn hình ở phía máy chủ. Nhận biết đó dựa vào biến
    `SSH_CONNECTION`; terminal của Javis là pty ngay trên máy chủ nên trước 0.55.46 không có
    biến này và `agy` rơi vào luồng "trình duyệt cùng máy" - in link xong nằm chờ một cổng
    loopback mà trình duyệt ở máy khác không với tới, không hỏi mã, không báo lỗi (sự cố
    05/09). Nay `terminal._env` đặt biến đó khi máy chủ không có màn hình, nên luồng dán mã
    chạy đúng; hướng dẫn dưới đây mô tả CHÍNH luồng đó.
    """
    return {
        "cai": lenh_cai(),
        "dang_nhap": "agy",
        "ghi_chu": localefmt.chu(
            "Dùng trang Terminal (nhóm Năng lực) NGAY TRONG Javis - nó mở shell bằng đúng user "
            "đang chạy Javis, đăng nhập ở đó là Javis nhận liền. (SSH bằng user khác, "
            "vd root, đăng nhập xong Javis vẫn không thấy - đây là lý do hay gặp nhất "
            "của cảnh 'cài rồi mà không nhận'.) Gõ `agy`: nó in ra một đường link. Mở "
            "link đó trên máy của bạn, đăng nhập Google xong trình duyệt nhảy sang một "
            "địa chỉ localhost báo không mở được - đó là bước ĐÚNG, copy nguyên địa "
            "chỉ trên thanh URL rồi dán ngược vào terminal và Enter. Chỉ phải làm một "
            "lần.",
            "Use the Terminal page RIGHT IN Javis - it opens a shell as the same user "
            "running Javis, so signing in there is picked up right away. (Signing in over SSH as another user, "
            "e.g. root, still leaves Javis unable to see it - the most common reason "
            "for 'installed but not recognized'.) Type `agy`: it prints a link. Open "
            "that link on your own machine; after the Google sign-in the browser jumps to a "
            "localhost address that fails to load - that is the CORRECT step, copy the whole "
            "address from the URL bar, paste it back into the terminal and press Enter. You only do this "
            "once."),
        "cuu_ho": localefmt.chu(
            "Nếu terminal không hiện chỗ dán (bản `agy` cũ): mở thêm một phiên terminal "
            "rồi chạy curl \"<địa chỉ localhost vừa copy>\" - cổng đó đang mở ngay "
            "trên máy chạy Javis nên mã về đúng chỗ.",
            "If the terminal shows no place to paste (older `agy`): open another terminal session "
            "and run curl \"<the localhost address you copied>\" - that port is open right "
            "on the machine running Javis, so the code lands in the right place."),
    }


# ---------------------------------------------------------------------------
# MCP: đấu hub của Javis vào CLI
# ---------------------------------------------------------------------------
# ĐO NGÀY 2026-08-22, bằng nguồn cấp 1 chứ không phải suy từ tài liệu bên thứ ba: tài liệu MCP
# chính chủ của Antigravity, tài liệu di trú Gemini CLI → Antigravity của Google, và hai issue
# trên chính repo `google-antigravity/antigravity-cli` (#60 và #71, cái sau dán nguyên một cấu
# hình CHẠY ĐƯỢC). Vẫn KHÔNG phải đo trên binary: máy dựng bản này bị chặn mạng nên `agy` không
# tải về được - chỗ nào còn phải đoán thì có cửa thoát bằng biến môi trường, ghi rõ ở dưới.
#
# Kết quả lật ngược cả hai bản trước. Bản 0.30.0 đoán
# `.antigravity/mcp.json` + `.antigravity/settings.json`; bản 0.33.x thêm `.agents/mcp_config.json`
# rồi ghi vào CHANGELOG là "Antigravity giờ dùng được tool của Javis". Cả ba lần đều KHÔNG chạy,
# vì có tới hai chỗ sai chồng lên nhau và cả hai đều hỏng lặng lẽ:
#
# 1. SAI TÊN KHOÁ. Javis ghi `{"httpUrl": ...}` - đó là schema của **Gemini CLI**, chép nguyên từ
#    `_apply_gemini_hub`. `agy` đọc khoá `serverUrl` (tài liệu chính chủ, và issue #71 của
#    google-antigravity/antigravity-cli dán đúng cấu hình chạy được). Tài liệu di trú Gemini →
#    Antigravity nói thẳng: `url` được ĐỔI TÊN thành `serverUrl`. Entry không có khoá nào `agy`
#    hiểu = server không có địa chỉ = không bao giờ được khởi động, và không có câu lỗi nào.
#
# 2. SAI CHỖ ĐẶT. `agy` nạp MCP từ cấu hình tầng HOME:
#       ~/.gemini/config/mcp_config.json          (hiện hành, dùng chung với Antigravity 2.0/IDE)
#       ~/.gemini/antigravity-cli/mcp_config.json (đường cũ trước lần dọn thư mục)
#    Tầng workspace `<project>/.agents/mcp_config.json` là đường CÓ THẬT trong tài liệu, nhưng
#    issue #60 ghi nhận `agy` tìm thấy cấu hình project rồi BỎ QUA `mcpServers` trong đó - chỉ
#    tầng HOME mới thật sự dựng server. Nên phải ghi CẢ HAI tầng: HOME để chạy được ngay hôm nay,
#    workspace để bản nào vá xong issue đó thì tự có luôn cách ly theo brain.
#
# Đánh đổi của việc phải ghi vào HOME, nói thẳng ra chứ không giấu: file đó là của NGƯỜI DÙNG và
# dùng chung với Antigravity IDE, nên (a) IDE cũng sẽ nhìn thấy tool của Javis, (b) hai brain
# chạy `agy` cùng lúc thì brain sau ghi đè header `X-Javis-Vault` của brain trước. Bên Codex chỗ
# này chữa bằng override argv (`mcp_hub.codex_vault_override`); ở đây chưa đo được `agy` có cờ
# tương đương nên `_build_args` hỏi `co_co("--mcp-config")` rồi mới truyền - có thì hết race,
# không có thì vẫn chạy như cũ. Ai không muốn Javis đụng HOME thì đặt JAVIS_AGY_MCP_HOME=0.

# Hai đường ĐOÁN của các bản trước. Không còn ghi vào nữa, nhưng phải DỌN: chúng chứa hub token
# và nằm trong brain, mà brain thì có đường sao lưu git đẩy lên remote của người dùng.
_MCP_DUONG_BO = (".antigravity/mcp.json", ".antigravity/settings.json")


def hub_entry(url: str, headers: Optional[dict] = None) -> dict:
    """Một entry `mcpServers` theo ĐÚNG schema của `agy` (không phải của Gemini CLI).

    `serverUrl` là khoá chính chủ: tài liệu hiện hành dùng nó, và issue #71 của
    google-antigravity/antigravity-cli dán một cấu hình chạy được chỉ gồm `serverUrl` + `headers`.
    `url` ghi kèm làm bí danh cho các bản 1.0.x còn nhận tên cũ - JSON thừa khoá thì bộ đọc bỏ
    qua, còn thiếu khoá thì server câm luôn, nên chọn phía thừa.

    KHÔNG có `httpUrl`/`trust`/`timeout`: cả ba là của Gemini CLI, và chính `httpUrl` là thứ đã
    làm bộ não này chạy suốt mấy bản mà không có lấy một tool nào của Javis.

    Cửa thoát `JAVIS_AGY_MCP_KEY=serverUrl|url` cho ai gặp một bản `agy` khó tính từ chối entry
    có khoá lạ. Đây là chỗ KHÔNG đo được trên máy dựng bản này (mạng bị chặn không tải nổi
    binary), nên phải có một cái lẫy thay vì bắt người dùng chờ bản sau - file cấu hình bị Javis
    ghi đè mỗi lượt chat, sửa tay không giữ được.
    """
    khoa = (os.environ.get("JAVIS_AGY_MCP_KEY") or "").strip()
    if khoa == "serverUrl":
        e: dict = {"serverUrl": url}
    elif khoa == "url":
        e = {"url": url}
    else:
        e = {"serverUrl": url, "url": url}
    if headers:
        e["headers"] = dict(headers)
    e["disabled"] = False
    return e


def _duong_mcp_home() -> list[Path]:
    """Cấu hình MCP tầng HOME mà `agy` thật sự nạp. Rỗng nếu người dùng tắt bằng env."""
    if (os.environ.get("JAVIS_AGY_MCP_HOME") or "").strip() in ("0", "false", "no"):
        return []
    rieng = (os.environ.get("JAVIS_AGY_MCP_CONFIG") or "").strip()
    if rieng:
        return [Path(rieng).expanduser()]
    h = _home_dir()
    return [h / ".gemini" / "config" / "mcp_config.json",
            h / ".gemini" / "antigravity-cli" / "mcp_config.json"]


def duong_mcp(vault_root=None) -> list[Path]:
    """Mọi file cấu hình MCP Javis ghi cho `agy`, HOME trước rồi tới workspace."""
    ds = _duong_mcp_home()
    if vault_root:
        try:
            ds.append(Path(vault_root).expanduser() / ".agents" / "mcp_config.json")
        except Exception:
            pass
    return ds


def _ghi_mot_mcp(p: Path, hub: Optional[dict], xoa_khi_rong: bool = False) -> bool:
    """Đặt/gỡ entry `javis` trong MỘT file mcp_config, giữ nguyên phần của người dùng."""
    # Issue 1950: recorded as the server's own write, so a gated team step running meanwhile is not blamed for it.
    with own_writes.server_write(p):
        return _write_one_mcp(p, hub, xoa_khi_rong)


def _write_one_mcp(p: Path, hub: Optional[dict], delete_when_empty: bool) -> bool:
    cu: dict = {}
    if p.exists():
        try:
            cu = json.loads(p.read_text(encoding="utf-8")) or {}
        except Exception:
            cu = {}
    if not isinstance(cu, dict):
        cu = {}
    servers = cu.get("mcpServers")
    if not isinstance(servers, dict):
        servers = {}
    if hub:
        servers["javis"] = hub
    else:
        servers.pop("javis", None)
    if servers:
        cu["mcpServers"] = servers
    else:
        cu.pop("mcpServers", None)
    # Chỉ xoá file khi ĐÓ LÀ FILE CỦA JAVIS (hai đường đoán cũ) và không còn gì trong đó. File
    # HOME là của người dùng, không bao giờ xoá - cùng lắm để lại `{}`, vẫn là JSON hợp lệ.
    if delete_when_empty and not cu:
        try:
            if p.exists():
                p.unlink()
        except Exception:
            return False
        return True
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(cu, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        os.chmod(p, 0o600)   # chứa hub token
    except Exception:
        pass
    return True


def ghi_mcp_settings(vault_root, hub: Optional[dict]) -> Optional[str]:
    """Đấu hub của Javis vào `agy`: ghi entry `javis` vào cấu hình HOME + workspace.

    `hub=None` (hub tắt) → GỠ entry `javis` khỏi mọi chỗ, giữ nguyên MCP người dùng tự thêm.
    Trả về đường dẫn file ĐẦU TIÊN ghi được (file HOME - chỗ `agy` thật sự nạp), None nếu không
    ghi được chỗ nào. Lý do chọn từng đường dẫn: xem khối chú thích dài ngay trên.
    """
    ra = None
    # Thư mục neo: `agy` đi ngược lên từ cwd để tìm gốc project và dừng ở thư mục có
    # `.antigravitycli/`. Không có neo thì nó nhận nhầm một thư mục tổ tiên làm gốc, và
    # `.agents/mcp_config.json` của brain nằm ngoài tầm. Chỉ tạo THƯ MỤC rỗng, không tạo file:
    # `.antigravitycli/mcp_config.json` chính là đường project-local bị bỏ qua ở issue #60, còn
    # file mcp_config rỗng thì làm bộ đọc của bản 1.x nổ (issue #252).
    if vault_root:
        try:
            (Path(vault_root).expanduser() / ".antigravitycli").mkdir(parents=True, exist_ok=True)
        except Exception as e:
            print(f"[antigravity mcp settings] neo project: {e}", file=sys.stderr)
    for p in duong_mcp(vault_root):
        try:
            if _ghi_mot_mcp(p, hub) and ra is None:
                ra = str(p)
        except Exception as e:
            print(f"[antigravity mcp settings] {p}: {e}", file=sys.stderr)
    # Dọn hai đường ĐOÁN của các bản trước. Không chỉ vì gọn: chúng giữ hub token trong brain.
    if vault_root:
        for ten in _MCP_DUONG_BO:
            try:
                p = Path(vault_root).expanduser() / ten
                if p.exists():
                    _ghi_mot_mcp(p, None, xoa_khi_rong=True)
            except Exception as e:
                print(f"[antigravity mcp settings] dọn {ten}: {e}", file=sys.stderr)
    return ra


def trang_thai_mcp(vault_root=None) -> dict:
    """Hub đã thật sự nằm trong cấu hình `agy` chưa - để trang Models nói được sự thật.

    Đọc lại chính file vừa ghi thay vì tin là đã ghi xong. Đây là lớp canh cho đúng hạng lỗi đã
    xảy ra ba lần liên tiếp ở khối trên: file ghi thành công, đường dẫn sai hoặc khoá sai, `agy`
    chạy ngon lành mà không có tool nào, và không ai biết.
    """
    ds, thieu = [], []
    for p in duong_mcp(vault_root):
        try:
            doc = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        except Exception:
            doc = {}
        e = ((doc or {}).get("mcpServers") or {}).get("javis") or {}
        # Nhận cả hai tên khoá: JAVIS_AGY_MCP_KEY=url thì entry chỉ có `url`, soi mỗi
        # `serverUrl` là báo "chưa đấu" cho một cấu hình hoàn toàn đúng.
        dia_chi = str(e.get("serverUrl") or e.get("url") or "")
        ds.append({"path": str(p), "co_javis": bool(dia_chi), "url": dia_chi})
        co = bool(dia_chi)
        if not co:
            thieu.append(str(p))
    return {"ok": any(d["co_javis"] for d in ds), "files": ds, "thieu": thieu}


# ---------------------------------------------------------------------------
# Một lượt chạy
# ---------------------------------------------------------------------------
# How long agy may take to exit on its own once its `result` line is in. It needs 2-3 s to close
# its language server, SQLite and file watchers (agy 1.5.15); a kill in the middle of that could
# leave its conversation database half written.
EXIT_GRACE_S = 20.0


def end_engine_only(held: dict) -> None:
    """Past the exit grace: stop agy itself, never its process group.

    A command agy started in the background (a render, a build) lives in that group, belongs to the
    owner and is adopted after the turn (tien_trinh_nen). `_kill_tree` would take it down with agy.
    """
    proc = held.get("proc") if isinstance(held, dict) else None
    if proc is None or proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=3)
    except Exception:  # noqa: BLE001
        try:
            proc.kill()
        except Exception:  # noqa: BLE001
            pass


def is_success_result(ev) -> bool:
    """A raw agy line that closes the turn without an error (`{"event":"result","result":{"status":"SUCCESS"}}`).

    An error result is not one: its details may still come on stderr and in the exit code, which
    the retry logic in `query()` reads, so that turn waits for the process as before.
    """
    if not isinstance(ev, dict):
        return False
    kind = str(ev.get("type") or ev.get("event") or "").lower()
    if kind != "result":
        return False
    sub = ev.get(kind) if isinstance(ev.get(kind), dict) else ev
    return str(sub.get("status") or "SUCCESS").upper() == "SUCCESS"


class AntigravityCLI:
    """Một lượt chạy `agy` headless. Cùng hợp đồng sự kiện với ClaudeSDK/CodexCLI/GeminiCLI."""

    def __init__(self, cwd: Optional[str] = None, tag: str = "chat", model: Optional[str] = None,
                 instructions: Optional[str] = None):
        self.cli_path = find_antigravity_cli()
        self.cwd = cwd or os.getcwd()
        self.agy_home = None   # an extra Google account's HOME (plan_accounts); None = the machine's own login
        self.tag = tag
        self.model = model
        self.instructions = instructions
        self.session_id = None          # có giá trị -> nối lại mạch cũ
        self._session_moi = None
        self.mode = "suggest"
        # File mcp_config riêng cho ĐÚNG lượt này. Chỉ dùng được nếu bản `agy` trên máy có cờ
        # nhận file cấu hình (hỏi `co_co` trước khi truyền). Có thì hết cảnh hai brain chạy cùng
        # lúc ghi đè header X-Javis-Vault của nhau trong file HOME dùng chung.
        self.mcp_config: Optional[str] = None
        # The hub entry main wrote for this turn (`_apply_antigravity_hub`). `agy acp` does not read the workspace
        # mcp_config, so agy_acp passes this one to the session itself.
        self.hub_entry: Optional[dict] = None
        self.private_hub = False
        self.extra_args: list[str] = []
        # Độ sâu suy nghĩ (`main._cli_do_sau_khac` đặt). None = không truyền cờ nào.
        # Chỉ tới được dòng lệnh khi `co_effort` thấy bản CLI này khai đủ cờ lẫn giá trị.
        self.effort = None
        self.include_dirs: list[str] = []
        # The stream path (agy_warm.py, 2026-11-24). main sets these for the owner's dashboard chat only:
        #   stream_turns  - run the turn on a long-lived agy that can resume `session_id`;
        #   warm_key      - the conversation, so the process stays in warm_pool for the next turn;
        #   resume_prompt - what to send when the thread really continues (per-turn facts + the new
        #                   message); `query(prompt)` then carries the whole context for a new thread.
        # After the turn `session_id` is the thread agy ran and `resumable` says it may be stored.
        self.stream_turns = False
        self.warm_key = ""
        self.resume_prompt: Optional[str] = None
        self.resumable = False
        self.retry_one_shot = False
        # A customer bot's turn (issue #2314, main._antigravity_bot_stream): `agy acp` only, held to the bot's own
        # access (agy_acp's docstring). `bot_tripped` names the native step that ended the turn, "" when none did.
        self.bot_turn = False
        self.bot_tripped = ""
        # D8: a bot-held turn of an account given Antigravity's own tools (engine_grants.py): no tripwire on its own
        # steps, every permission request still refused unless it calls "javis" (agy_acp.BOT_POLICY).
        self.bot_native_ok = False
        # A turn below Full access (2026-12-23), `hub_only`: started without blanket approval, every permission request
        # refused unless it calls the hub (agy_acp), only this turn's hub as an MCP server, and an empty scratch folder in
        # place of the brain, whose files go through the hub's own file tools at this level.
        # A job that works in a folder other than its brain (`hub_vault`) keeps that folder: the hub does not reach it.
        self.hub_only = False
        self.hub_vault = ""
        # A turn with no brain and no hub (a title, a summary): the scratch folder alone.
        self.scratch_cwd = False
        self._in_scratch = False
        # What to do when that lane cannot open: `usual_lane(cli)` sets the engine up as before it, and the turn is asked
        # there. Set for the owner's own chat (main), where the chosen brain always answers; None = say why and stop.
        self.usual_lane = None
        self._held_one_shot = False      # the same turn on an agy without `agy acp`: nobody answers its questions
        # Time cap for one turn in seconds, 0 = none (the default since 2026-11-07, see `turn_cap_seconds`). The old
        # 900s default stopped heavy tool work half way. Read it through `turn_cap()`, which adds the suggest-mode net.
        self.timeout = turn_cap_seconds()

    def turn_cap(self) -> float:
        """The cap this turn really runs under, in seconds; 0 = none.

        full/auto pass --dangerously-skip-permissions, so agy never stops to ask and an uncapped turn ends on its own,
        on Stop, or on a server restart. suggest keeps SUGGEST_MODE_CAP unless JAVIS_AGY_TIMEOUT sets one.
        """
        if self.timeout and self.timeout > 0:
            return float(self.timeout)
        if getattr(self, "_held_one_shot", False):
            return SUGGEST_MODE_CAP
        return 0.0 if str(self.mode or "").strip().lower() in ("full", "auto") else SUGGEST_MODE_CAP

    def is_available(self) -> bool:
        return self.cli_path is not None

    def engine_env(self):
        """The environment agy starts with: the server's own without Javis's secrets (child_env, after
        Harness2#37), so an `env` agy's shell prints never shows the admin password or a Javis token."""
        base = child_env.for_engine()
        try:   # what agy's shell leaves running is adopted after the turn (tien_trinh_nen.ENV_MARK)
            import tien_trinh_nen
            env = tien_trinh_nen.mark_env(base, self.tag)
        except Exception:  # noqa: BLE001
            env = base
        # An extra Google account (plan_accounts, Linux only): agy runs with that account's own HOME and keeps
        # its token in a file there instead of the machine's one keyring login.
        if getattr(self, "agy_home", None):
            env = dict(env)
            env["HOME"] = self.agy_home
            env["GEMINI_FORCE_FILE_STORAGE"] = "true"
        if self.bot_turn or getattr(self, "_in_scratch", False):
            env = bot_temp_env(env, self.cwd)
        return env

    def stream_args(self, conversation_id: str = "") -> list[str]:
        """argv of an agy that stays up and takes one turn per stdin line (agy_warm.py).

        Same model, permission, effort, MCP and folder flags as `_build_args`, but no `-p` and no
        `--print-timeout`: in this mode the timeout would cap the life of the whole process, so
        agy_warm keeps its own deadline per turn.
        """
        args = [self.cli_path]
        if self.model and co_co("--model"):
            args += ["--model", self.model]
        args += co_quyen_cho_mode(self.mode)
        if not model_khoa_effort(self.model):
            args += co_effort(self.effort)
        if self.mcp_config and co_co("--mcp-config", "--mcp-config-file"):
            args += ["--mcp-config", self.mcp_config]
        args += ["--input-format", "stream-json", "--output-format", "stream-json"]
        if conversation_id:
            args += ["--conversation", conversation_id]
        if co_co("--add-dir"):
            for d in self.include_dirs:
                args += ["--add-dir", str(d)]
        args += list(self.extra_args)
        return args

    def acp_args(self) -> list[str]:
        """argv of `agy acp`, the Agent Client Protocol server (agy_acp.py). It takes no --model or --effort: those
        are set on the session. The permission and folder flags are the same as on the other paths."""
        if self.bot_turn:
            # Never --dangerously-skip-permissions for a customer: every permission request reaches agy_acp's BOT_POLICY.
            return [self.cli_path, "acp"] + co_quyen_cho_mode("suggest")
        args = [self.cli_path, "acp"] + co_quyen_cho_mode("suggest" if self.hub_only else self.mode)
        if co_co("--add-dir"):
            for d in self.include_dirs:
                args += ["--add-dir", str(d)]
        return args

    def _build_args(self, prompt_argv: Optional[str], noi_mach: bool = True,
                    them: Optional[list] = None, ct_stdin: str = "") -> list[str]:
        args = [self.cli_path]
        if self.model and co_co("--model"):
            args += ["--model", self.model]
        args += co_quyen_cho_mode("suggest" if self.hub_only else self.mode)
        # Hai điều kiện, thiếu một là hỏng lượt chat: `co_effort` biết bản CLI này CÓ cờ hay
        # không, `model_khoa_effort` biết model đang chọn đã tự mang mức nghĩ trong tên chưa.
        if not model_khoa_effort(self.model):
            args += co_effort(self.effort)
        if self.mcp_config and co_co("--mcp-config", "--mcp-config-file"):
            args += ["--mcp-config", self.mcp_config]
        if co_co("--output-format"):
            args += ["--output-format", "stream-json"]
        if noi_mach and self.session_id and co_co("--conversation"):
            args += ["--conversation", self.session_id]
        if co_co("--add-dir"):
            for d in self.include_dirs:
                args += ["--add-dir", str(d)]
        args += list(them or [])
        # Trần thời gian của CHÍNH `agy` trong print mode, mặc định 5 phút. Không đặt thì việc
        # nền dài bị chính CLI cắt ở phút thứ 5 trong khi Javis còn ngồi đợi tới 15 - và cắt kiểu
        # đó trả về câu trả lời dở dang chứ không báo lỗi, nên rất khó đoán ra.
        if co_co("--print-timeout"):
            cap = self.turn_cap()
            args += ["--print-timeout", f"{int(cap)}s" if cap > 0 else NO_CAP_PRINT_TIMEOUT]
        args += list(self.extra_args)
        # Cờ prompt PHẢI nằm CUỐI CÙNG. `agy` bỏ qua mọi cờ đứng sau `-p`, nên chèn thêm cờ ở
        # dưới là `--output-format stream-json` bị rơi, CLI in chữ thuần, bộ đọc stream không
        # hiểu và người dùng nhận một bong bóng rỗng - hỏng lặng lẽ, không có lấy một câu lỗi.
        if prompt_argv is not None:
            args += ["-p", prompt_argv]
        else:
            # Đi stdin: cú pháp lấy từ công thức đã ĐO được trên chính máy này, không phải công
            # thức đoán. Xem `_CT_STDIN` và `_do_stdin`.
            args += list(dict(_CT_STDIN).get(ct_stdin or "trong", []))
        return args

    def _chon_duong(self, full: str) -> str:
        """Prompt này đi đường nào: argv, stdin hay file ngữ cảnh.

        Tách hàm riêng vì nó ĐỒNG BỘ và có thể chậm (lần đầu phải chạy `agy --help`, trần 20
        giây), nên `query()` đẩy nó sang worker thay vì gọi thẳng trong event loop.
        """
        ep = (os.environ.get("JAVIS_AGY_PROMPT_DAI") or "").strip().lower()
        if ep in ("stdin", "file", "argv"):
            return duong_prompt_dai(self.cli_path) if ep == "stdin" else ep
        # Đo bằng _do_dai_argv chứ KHÔNG bằng len(): trần của hệ điều hành tính theo byte
        # (Linux) hoặc đơn vị UTF-16 (Windows), mà tiếng Việt tốn ~1.3 byte mỗi ký tự.
        do_dai = _do_dai_argv(full) + sum(_do_dai_argv(a) + 3 for a in self._build_args(""))
        if do_dai <= _tran_argv():
            return "argv"     # vừa dòng lệnh thì cứ đường cũ, đã chạy tốt trên Linux/macOS
        return duong_prompt_dai(self.cli_path)

    async def _bot_query(self, prompt: str) -> AsyncIterator[dict]:
        """A customer bot's turn (issue #2314): `agy acp` only, held to the bot's own access (agy_acp's docstring).
        No stream-json or one-shot way, even with JAVIS_AGY_ACP=0: both load agy's HOME MCP servers as they are."""
        import agy_acp
        import agy_warm
        self.bot_tripped = ""
        if not agy_acp.available():
            yield {"type": "error", "content": localefmt.chu(
                "Bản Antigravity CLI trên máy chưa có lệnh `agy acp`, thứ Javis cần để cho bot trả lời khách mà "
                "không chạm vào công cụ và cấu hình MCP của máy. Cập nhật agy (cài lại bằng lệnh trên trang Models) "
                "rồi nhắn lại.",
                "This Antigravity CLI has no `agy acp` command, which Javis needs so a bot can answer customers "
                "without touching the machine's own tools and MCP config. Update agy (reinstall with the command on "
                "the Models page), then send the message again.")}
            return
        try:
            async for ev in agy_acp.run(self, prompt):
                yield ev
        except agy_warm.Fallback as e:
            yield {"type": "error", "content": localefmt.chu(
                f"Antigravity CLI không mở được phiên riêng cho bot ({str(e)[:200]}).",
                f"Antigravity CLI could not open the bot's own session ({str(e)[:200]}).")}

    def _wants_scratch(self) -> bool:
        if self.bot_turn:
            return False                 # its caller gives it a folder of its own already
        if self.scratch_cwd:
            return True
        if not self.hub_only or not isinstance(getattr(self, "hub_entry", None), dict):
            return False
        try:
            return Path(str(self.cwd)).resolve() == Path(str(self.hub_vault or self.cwd)).resolve()
        except (OSError, ValueError, RuntimeError):
            return True

    async def query(self, prompt: str) -> AsyncIterator[dict]:
        """One turn (`_query`), in a scratch folder of its own when it runs below Full access (`hub_only`)."""
        if not self.cli_path or not self._wants_scratch():
            async for ev in self._query(prompt):
                yield ev
            return
        before, asked, usual = (self.cwd, self.resume_prompt), prompt, False
        try:
            folder = await asyncio.to_thread(take_scratch, f"{self.warm_key or self.tag}\0{self.hub_vault or ''}")
        except OSError as e:
            if self.usual_lane is not None:
                print(f"[antigravity] scratch folder: {e}; the usual lane instead", file=sys.stderr)
                self.usual_lane(self)
                async for ev in self._query(prompt):
                    yield ev
                return
            yield {"type": "error", "content": localefmt.chu(
                f"Không mở được thư mục nháp cho Antigravity CLI ({e}).",
                f"Could not open a scratch folder for Antigravity CLI ({e}).")}
            return
        stream = None
        try:
            self.cwd, self._in_scratch = folder, True
            if self.hub_only:
                prompt = HUB_ONLY_RULE + prompt
                if self.resume_prompt is not None:
                    self.resume_prompt = HUB_ONLY_RULE + self.resume_prompt
            stream = self._query(prompt)
            async for ev in stream:
                yield ev
        except _HeldLaneFailed as e:
            usual = True
            print(f"[antigravity] held lane: {e}; the usual lane instead", file=sys.stderr)
        finally:
            if stream is not None:
                await stream.aclose()       # a reader that stopped early: the process ends before its folder goes
            self.cwd, self.resume_prompt = before
            self._in_scratch = False
            await asyncio.shield(asyncio.to_thread(drop_scratch, folder))
        if usual:
            self.usual_lane(self)
            async for ev in self._query(asked):
                yield ev

    async def _query(self, prompt: str) -> AsyncIterator[dict]:
        """Một lượt chat. Tự chọn đường đưa prompt, và tự thử lại nếu đường đó không tới nơi."""
        if not self.cli_path:
            yield {"type": "error",
                   "content": localefmt.chu(
                       f"Không tìm thấy Antigravity CLI (`agy`). Cài một lần trên máy "
                       f"chạy Javis:\n\n`{lenh_cai()}`\n\nRồi gõ `agy` một lần để đăng "
                       f"nhập Google.",
                       f"Antigravity CLI (`agy`) not found. Install it once on the machine "
                       f"running Javis:\n\n`{lenh_cai()}`\n\nThen type `agy` once to sign "
                       f"in to Google.")}
            return
        self.resumable = self._held_one_shot = False
        if self.bot_turn:
            async for ev in self._bot_query(prompt):
                yield ev
            return
        if self.private_hub:
            # A restricted turn must not fall through to a CLI reading the owner's HOME hub.
            import agy_acp
            why = ""
            if agy_acp.enabled() and agy_acp.available():
                try:
                    async with contextlib.aclosing(agy_acp.run(self, prompt)) as turn:   # ends before its folder goes
                        async for ev in turn:
                            yield ev
                    return
                except agy_acp.Fallback as e:
                    why = str(e)[:200]
                    print(f"[antigravity] private ACP: {e}", file=sys.stderr)
            if not self.mcp_config or not co_co("--mcp-config"):
                if self.usual_lane is not None and self._in_scratch:
                    raise _HeldLaneFailed(why or "no agy acp")
                note = f" ({why})" if why else ""
                yield {"type": "error", "content": localefmt.chu(
                    f"Lượt giới hạn quyền cần agy acp hoặc --mcp-config{note}. Cập nhật agy bằng lệnh trên trang Models rồi thử lại.",
                    f"A restricted turn requires agy acp or --mcp-config{note}. Update agy with the command on the Models "
                    "page, then try again.")}
                return
            self._held_one_shot = bool(self.hub_only)
        import agy_warm
        if not self.private_hub and self.stream_turns and agy_warm.enabled():
            # A warm process that resumes the conversation: `agy acp` first (it streams the model's thinking,
            # agy_acp.py), then the stream-json mode (agy_warm.py). Either one raises Fallback before it yields
            # anything when it cannot start, and the turn moves on to the next way.
            import agy_acp
            ways = []
            if agy_acp.enabled() and agy_acp.available():
                ways.append(("acp", agy_acp.run))
            if co_co("--input-format"):
                ways.append(("stream-json", agy_warm.run))
            self.retry_one_shot = False
            for label, way in ways:
                try:
                    async for ev in way(self, prompt):
                        yield ev
                    if not self.retry_one_shot:
                        return
                    print(f"[antigravity] {label} turn failed before any work, one-shot turn instead",
                          file=sys.stderr)
                    break
                except agy_warm.Fallback as e:
                    print(f"[antigravity] {label} path unavailable ({e})", file=sys.stderr)
            if ways:
                # The one-shot turn opens a new thread carrying the whole context, never stored for a resume.
                self.session_id = None
                self.resumable = False
        full = first_message(self.instructions, prompt)
        # Ba đường đưa prompt cho CLI, xếp theo mức trung thực giảm dần:
        #   argv  - nhét thẳng vào dòng lệnh. Nguyên vẹn, nhưng đụng trần của hệ điều hành.
        #   stdin - bơm qua ống dẫn. Cũng nguyên vẹn, không trần. Đường ĐÚNG khi prompt dài.
        #   file  - ghi ra file rồi bảo model tự đọc. Không trần, nhưng phụ thuộc model chịu mở.
        duong = await asyncio.to_thread(self._chon_duong, full)
        ket: dict = {}
        # Lượt đi stdin là lượt CÓ THỂ HỎNG rồi thử lại, nên giữ lỗi của nó lại thay vì bắn ngay
        # ra màn hình. Chủ repo đã thấy đúng cảnh ngược lại: hai bong bóng đỏ "Error: empty
        # prompt" và "thoát với mã 1" hiện lên, rồi mới tới câu trả lời - người dùng không có
        # cách nào biết cái đỏ đó Javis đã tự xử xong.
        # `giu_loi=True` cho MỌI đường, kể cả đường file. Trước 0.55.x chỗ này truyền
        # `giu_loi=(duong != "file")`, và nó đẻ ra lỗi kép: đường file vừa bắn lỗi ra ngay tại
        # chỗ, vừa gom vào `cac_loi` để nhánh `else` cuối hàm bắn ra LẦN NỮA - người dùng nhận
        # hai bong bóng đỏ y hệt nhau cho cùng một sự cố. Giữ hết ở `cac_loi` thì chỉ còn đúng
        # một chỗ phát lỗi, mà lượt thử lại bên dưới cũng không bị lộ câu lỗi của lượt hỏng.
        async for ev in self._mot_luot(full, prompt, duong, ket, giu_loi=True):
            yield ev
        # Model đã khoá mức nghĩ mà Javis còn kèm `--effort`: `agy` chết ngay lúc đọc cờ (xem
        # `model_khoa_effort`). Bỏ cờ rồi chạy lại NGAY trong lượt này - người dùng vẫn nhận
        # câu trả lời, chỉ mất phần độ sâu mà chính tên model đã ấn định sẵn.
        if self.effort and any(_la_loi_xung_effort(x) for x in ket.get("cac_loi") or []):
            print(f"[antigravity] model {self.model} không nhận --effort, chạy lại không cờ",
                  file=sys.stderr)
            nho_model_xung_effort(self.model)
            self.effort = None
            ket = {}
            async for ev in self._mot_luot(full, prompt, duong, ket, giu_loi=True):
                yield ev
        # Nhà cung cấp gãy TẠM THỜI (503 UNAVAILABLE, timeout, bad gateway...): chờ một nhịp rồi
        # hỏi lại. Ba điều kiện, thiếu một là không thử:
        #   - lỗi thuộc loại chờ-là-hết (xem `_la_loi_tam_thoi`), không phải chưa đăng nhập/hết
        #     hạn mức - mấy cái đó thử lại chỉ tổ chậm gấp đôi rồi vẫn hỏng;
        #   - lượt đó KHÔNG lấy được chữ nào (đã nhả chữ mà chạy lại là câu trả lời hiện hai lần);
        #   - lượt đó KHÔNG chạy tool nào (đã gửi tin, đã ghi file, đã đặt lịch thì chạy lại là
        #     làm hai lần) - cùng luật với đường API trong `engine.py`.
        _da_thu = 0      # retries that really ran, for the message (see `_cau_bao_tam_thoi`)
        for _nhip in _NHIP_THU_LAI:
            if ket.get("text") or ket.get("co_tool"):
                break
            if not any(_la_loi_tam_thoi(x) for x in ket.get("cac_loi") or []):
                break
            _da_thu += 1
            print(f"[antigravity] nhà cung cấp gãy tạm thời, chờ {_nhip}s rồi hỏi lại",
                  file=sys.stderr)
            await asyncio.sleep(_nhip)
            _ket_hong = ket
            ket = {}
            async for ev in self._mot_luot(full, prompt, duong, ket, giu_loi=True):
                yield ev
            if not ket.get("text") and not (ket.get("cac_loi") or []):
                ket = _ket_hong      # lượt sau câm hẳn thì giữ câu lỗi cũ, đừng để trắng tay
        # Vượt trần dòng lệnh: chạy lại NGAY bằng đường không có trần. Không có nhánh này thì
        # người dùng nhận nguyên "OSError: [Errno 7] Argument list too long" - một câu họ không
        # sửa được gì, và lượt chat coi như mất trắng (báo 2026-08-30, chat dài tiếng Việt).
        if ket.get("qua_tran_argv"):
            _duong_lui = await asyncio.to_thread(duong_prompt_dai, self.cli_path)
            if _duong_lui == "argv":      # cửa thoát env đang ép argv, mà argv vừa nổ
                _duong_lui = "file"
            print(f"[antigravity] prompt vượt trần dòng lệnh, chuyển sang {_duong_lui}",
                  file=sys.stderr)
            ket = {}
            async for ev in self._mot_luot(full, prompt, _duong_lui, ket, giu_loi=True):
                yield ev
            duong = _duong_lui
        # Prompt KHÔNG TỚI NƠI có hai hình dạng, và bản trước chỉ bắt được một:
        #   - chạy xong, không lỗi, không lấy một chữ (bản CLI nuốt stdin);
        #   - thoát mã 1 kèm "Error: empty prompt. Usage: agy --print ..." (bản CLI kiểm giá trị
        #     cờ TRƯỚC khi ngó tới stdin - chính là bản của chủ repo, đo 2026-08-13).
        # Ca thứ hai rơi vào nhánh "có lỗi" nên bản trước bỏ mặc, và người dùng lĩnh trọn câu
        # tiếng Anh mà họ không sửa được gì với nó. Cả hai nay đều đổi sang đường file NGAY trong
        # lượt này.
        _loi_thieu_prompt = any(_la_loi_thieu_prompt(x) for x in ket.get("cac_loi") or [])
        # Hình dạng thứ BA của "prompt không tới nơi", tinh vi hơn hai cái trên vì nó vẫn trả lời
        # trôi chảy: prompt tới nơi nhưng HỎNG DẤU. Chủ repo báo 2026-08-13 kèm ảnh - chữ trong
        # câu trả lời thành "gm", "hn", mỗi ký tự tiếng Việt 3 byte hoá 3 dấu U+FFFD.
        # Đó là bên đọc cắt mẩu ống dẫn giữa một ký tự rồi giải mã từng mẩu rời. Javis không sửa
        # được `agy`, nhưng phát hiện được: U+FFFD gần như không bao giờ xuất hiện trong câu trả
        # lời lành lặn.
        _hong_dau = "�" in (ket.get("text") or "")
        _thu_lai = duong.startswith("stdin") and (
            _hong_dau or (not ket.get("text") and (_loi_thieu_prompt or not ket.get("loi"))))
        if _thu_lai:
            _vi_sao = ("stdin làm hỏng dấu tiếng Việt" if _hong_dau
                       else "công thức stdin bị CLI từ chối" if _loi_thieu_prompt
                       else "stdin trả về rỗng")
            print(f"[antigravity] {_vi_sao}, chuyển sang file ngữ cảnh", file=sys.stderr)
            await asyncio.to_thread(nho_duong, self.cli_path, "file", _vi_sao)
            _ket_cu = ket
            ket = {}
            async for ev in self._mot_luot(full, prompt, "file", ket):
                yield ev
            # Đường file cũng hỏng dấu, mà lượt stdin thì có chữ: giữ lượt nào cũng vậy thôi,
            # lấy lượt sau cho nhất quán rồi nói thẳng là lỗi nằm trong CLI.
            if _hong_dau and not ket.get("text"):
                ket = _ket_cu
        elif duong.startswith("stdin") and ket.get("text"):
            await asyncio.to_thread(nho_duong, self.cli_path, duong, "đã chạy được")
        else:
            for _l in ket.get("cac_loi") or []:      # không thử lại thì phải đưa lỗi ra
                # Gãy tạm thời mà thử lại hết nhịp vẫn không xong: người dùng cần biết ĐÂY LÀ
                # LỖI PHÍA GOOGLE và Javis đã tự thử lại rồi, chứ không phải một câu tiếng Anh
                # sáu dòng nghe như mình cấu hình sai (chủ repo gửi đúng ảnh đó, 2026-09-08).
                if _la_het_gio_luot(_l):
                    _noi = _cau_bao_het_gio(_l, self.turn_cap())
                elif _la_loi_tam_thoi(_l):
                    _noi = _cau_bao_tam_thoi(_l, _da_thu)
                else:
                    _noi = _l
                yield {"type": "error", "content": _noi}
        text = ket.get("text") or ""
        if text:
            # Không nuốt chuyện này: trả lời mà thiếu system prompt thì vẫn trôi chảy, người dùng
            # không tài nào nhận ra Javis vừa quên hết luật và bộ nhớ của mình. Đó đúng là kiểu
            # sai âm thầm mà file này viết ra để tránh. Nhưng chỉ nói khi BIẾT CHẮC - dán một câu
            # cảnh báo vào mọi lượt vì không đo được cũng là một kiểu nói sai.
            if ket.get("biet_doc_hay_khong", True) and not ket.get("doc_duoc", True):
                print(f"[antigravity] model không đọc được file ngữ cảnh "
                      f"{ket.get('ten_ngu_canh')} (đã thử: {ket.get('da_thu_doc')})",
                      file=sys.stderr)
                text += (localefmt.chu(_CANH_BAO_DOC_HONG, _CANH_BAO_DOC_HONG_EN) if ket.get("da_thu_doc")
                         else localefmt.chu(_CANH_BAO_CHUA_DOC, _CANH_BAO_CHUA_DOC_EN))
            # Đổi đường rồi mà chữ vẫn hỏng dấu: hết cách trong tầm Javis. Nói thẳng, đừng để
            # người dùng ngồi đoán xem mình gõ sai hay máy hỏng.
            elif "�" in text:
                print("[antigravity] câu trả lời vẫn còn ký tự hỏng sau khi đổi đường",
                      file=sys.stderr)
                text += localefmt.chu(_CANH_BAO_HONG_DAU, _CANH_BAO_HONG_DAU_EN)
            yield {"type": "final", "content": text}
        elif not ket.get("loi") and ket.get("co_tool"):
            # Issue #2314: the CLI ran its own tools, then ended with no answer. Its output arrived, so this is not
            # the old lost-stdout bug below; saying "upgrade the CLI" sent owners the wrong way.
            yield {"type": "error",
                   "content": localefmt.chu(
                       "Antigravity CLI đã dùng công cụ nhưng kết thúc mà không viết câu trả lời nào. Hỏi lại; "
                       "nếu lặp lại, báo nhà phát triển qua GitHub Issues.",
                       "Antigravity CLI used its tools but ended without writing an answer. Ask again; if it "
                       "happens again, tell the developer via GitHub Issues.")}
        elif not ket.get("loi"):
            # Lưới an toàn cuối. Bản 1.0.0 của agy có lỗi nuốt stdout khi chạy qua ống dẫn
            # (issue #76 của google-antigravity/antigravity-cli); im lặng ở đây thì người dùng
            # lại thấy đúng cái bong bóng rỗng như hồi Gemini CLI.
            yield {"type": "error",
                   "content": localefmt.chu(
                       "Antigravity CLI chạy xong nhưng không trả về nội dung nào. Bản "
                       "CLI quá cũ có lỗi mất stdout khi chạy nền - thử nâng cấp: "
                       f"`{lenh_cai()}`",
                       "Antigravity CLI finished but returned nothing. Very old "
                       "CLI versions lose stdout when run in the background - try upgrading: "
                       f"`{lenh_cai()}`")}

    async def _mot_luot(self, full: str, prompt: str, duong: str, ket: dict,
                        giu_loi: bool = False) -> AsyncIterator[dict]:
        """Chạy ĐÚNG một tiến trình `agy` theo đường đã chọn.

        Chỉ phát ra sự kiện dọc đường (tool_call, usage, error). Kết quả tổng của lượt đổ vào
        `ket` để `query()` quyết có phải thử lại đường khác không - phát `final` ở đây thì lượt
        thử lại sẽ đẩy ra hai câu trả lời.

        `giu_loi=True` thì lỗi được gom vào `ket["cac_loi"]` thay vì bắn ra ngay: lượt này còn có
        thể được thử lại bằng đường khác, mà một câu lỗi tiếng Anh hiện lên rồi câu trả lời hiện
        sau chỉ làm người dùng hoang mang.
        """
        tep_ngu_canh = ten_ngu_canh = ""
        prompt_argv = full
        them_args: list[str] = []
        if duong == "file":
            try:
                tep_ngu_canh, ten_ngu_canh = _viet_file_ngu_canh(self.cwd, full)
            except Exception as e:
                ket.update(text="", loi=True, doc_duoc=True, ten_ngu_canh="",
                           cac_loi=[])
                yield {"type": "error",
                       "content": localefmt.chu(
                           f"Không ghi được file ngữ cảnh cho Antigravity CLI "
                           f"({type(e).__name__}: {e}). Prompt của Javis dài hơn trần "
                           f"dòng lệnh của hệ điều hành nên phải đi qua file. Kiểm tra "
                           f"quyền ghi của thư mục state, hoặc đổi bộ não khác ở trang "
                           f"Models.",
                           f"Could not write the context file for Antigravity CLI "
                           f"({type(e).__name__}: {e}). Javis's prompt is longer than the operating "
                           f"system's command-line limit, so it must go through a file. Check "
                           f"write permission on the state folder, or switch to another brain on the "
                           f"Models page.")}
                return
            prompt_argv = _loi_nhac_file(ten_ngu_canh, prompt)
            # File nằm ngoài cwd (xem `_viet_file_ngu_canh`) nên phải mở quyền đọc cho đúng thư
            # mục đó, không thì model nhìn thấy đường dẫn mà mở không được.
            if co_co("--add-dir"):
                them_args = ["--add-dir", str(Path(tep_ngu_canh).parent)]
        # Không nối mạch cũ khi đi đường file: lịch sử phía CLI còn nguyên câu "đọc file X" của
        # lượt trước, mà file đó đã bị xoá cuối lượt trước - model đi mở lại là tốn một vòng tool
        # để nhận lỗi. Nối mạch cũng chẳng tiết kiệm được gì vì Javis gửi lại đủ ngữ cảnh mỗi lượt.
        qua_stdin = duong.startswith("stdin")
        args = self._build_args(None if qua_stdin else prompt_argv,
                                noi_mach=(duong != "file"), them=them_args,
                                ct_stdin=duong.partition(":")[2])
        import brain_wall
        # A coworker's agy does not reach the other brains.
        args = brain_wall.command(args, self.cwd, own_sandbox="--sandbox" in args)
        loop = asyncio.get_running_loop()
        hang: asyncio.Queue = asyncio.Queue()
        HET = object()
        stop_requested = threading.Event()
        reader_finished = threading.Event()
        deadline_expired = threading.Event()
        # Set once agy itself has exited (not its children). Adoption of left-behind work waits on it.
        agy_gone = threading.Event()
        held: dict = {}

        # agy stops itself at --print-timeout and still prints a partial answer; the watchdog only steps in after
        # that, so it does not win the race and lose the partial output (its clock starts earlier, at Popen).
        # No cap means no watchdog deadline: wait(None) returns only when the turn ends or is stopped.
        cap = self.turn_cap()
        deadline = (cap + (60 if co_co("--print-timeout") else 0)) if cap > 0 else None

        def publish(event):
            # Cancellation can close the consumer's loop before the reader exits.
            try:
                loop.call_soon_threadsafe(hang.put_nowait, event)
            except RuntimeError:
                pass

        def doc_luong():
            proc = None
            try:
                _env = self.engine_env()
                proc = subprocess.Popen(
                    args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    cwd=self.cwd, text=True, encoding="utf-8", errors="replace", bufsize=1,
                    creationflags=_no_window(), start_new_session=(os.name != "nt"), env=_env,
                )
                with _PROC_LOCK:
                    _ACTIVE_PROCS[proc] = self.tag
                _yield_cpu(proc)
                held["proc"] = proc

                def watch_exit(p=proc):
                    try:
                        p.wait()
                    except Exception:  # noqa: BLE001
                        pass
                    agy_gone.set()

                threading.Thread(target=watch_exit, daemon=True,
                                 name=f"javis-agy-exit-{self.tag}").start()

                def watch_stop():
                    # Keep cleanup independent of the cancelled asyncio task, including
                    # a cancellation that arrives before Popen returns.
                    # The deadline must run while stdout.readline or stdin.write is
                    # blocked, rather than only after stdout has reached EOF.
                    if not stop_requested.wait(deadline):
                        deadline_expired.set()
                    if proc.poll() is None:
                        _kill_tree(proc)

                threading.Thread(target=watch_stop, daemon=True,
                                 name=f"javis-agy-watch-{self.tag}").start()
                try:   # lệnh chạy ngầm agy bỏ lại sẽ được theo dõi sau lượt (tien_trinh_nen)
                    import tien_trinh_nen
                    tien_trinh_nen.ghi_nhom(self.tag, proc.pid)
                except Exception:
                    pass
                try:
                    if qua_stdin:
                        _ghi_stdin(proc, full)
                    proc.stdin.close()
                except Exception:
                    pass
                # Đọc stderr SONG SONG ở luồng riêng. Bản cũ đọc hết stdout rồi mới đọc stderr:
                # agy mà ghi quá ~64KB vào stderr (log MCP, cảnh báo) thì ống đầy, nó đứng chờ
                # ghi, còn mình đứng chờ stdout đóng - lượt treo tới khi bị cắt.
                phan_loi: list = []

                def _doc_loi():
                    try:
                        for dl in iter(proc.stderr.readline, ""):
                            phan_loi.append(dl)
                    except Exception:
                        pass

                luong_loi = threading.Thread(target=_doc_loi, daemon=True,
                                             name=f"javis-agy-err-{self.tag}")
                luong_loi.start()
                for line in iter(proc.stdout.readline, ""):
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        publish(json.loads(line))
                    except json.JSONDecodeError:
                        publish({"_raw": line})
                ma = proc.wait(timeout=cap or None)
                luong_loi.join(timeout=5)
                err = "".join(phan_loi).strip()
                if deadline_expired.is_set():
                    # Reuse the existing time-cap classification: never retry a turn
                    # that may already have performed outside actions.
                    publish({"_exit": -1, "_err":
                             f"[agy] print timeout after {cap:g}s with turn in progress"})
                elif ma != 0 or err:
                    publish({"_exit": ma, "_err": err})
            except subprocess.TimeoutExpired:
                publish({"_exit": -1, "_err": localefmt.chu(
                        f"Antigravity CLI chạy quá {int(cap)}s nên bị "
                        f"cắt. Nếu việc thật sự dài thì nâng biến môi trường "
                        f"JAVIS_AGY_TIMEOUT.",
                        f"Antigravity CLI ran over {int(cap)}s and was cut off. "
                        f"If the job really is long, raise the environment variable "
                        f"JAVIS_AGY_TIMEOUT.")})
            except OSError as e:
                # E2BIG = prompt vượt trần dòng lệnh của hệ điều hành. Phép đo ở `_chon_duong`
                # có thể vẫn hụt (biến môi trường to chiếm chỗ trong ARG_MAX chung, hoặc bản
                # `agy` nào đó tự nối thêm), nên đây là lưới an toàn CUỐI: đánh dấu để `query()`
                # chạy lại bằng stdin/file thay vì ném "OSError: [Errno 7] Argument list too
                # long" thẳng vào mặt người dùng - câu đó họ không sửa được gì (báo 2026-08-30).
                qua_tran = getattr(e, "errno", None) in (errno.E2BIG, errno.ENAMETOOLONG)
                publish({"_exit": -1, "_err": f"{type(e).__name__}: {e}", "_qua_tran": qua_tran})
            except Exception as e:
                publish({"_exit": -1, "_err": f"{type(e).__name__}: {e}"})
            finally:
                stop_requested.set()
                try:
                    if proc and proc.poll() is None:
                        _kill_tree(proc)
                    if proc:
                        proc.wait(timeout=5)
                except Exception:
                    pass
                if proc:
                    with _PROC_LOCK:
                        _ACTIVE_PROCS.pop(proc, None)
                # Dọn file ngữ cảnh ở ĐÂY chứ không ở vòng đọc sự kiện: luồng này luôn chạy hết,
                # kể cả khi người dùng đóng tab giữa chừng và không ai đọc nốt hàng đợi nữa.
                # Để sót là rác tích dần trong brain của người dùng.
                if tep_ngu_canh and not os.environ.get("JAVIS_AGY_GIU_NGU_CANH"):
                    try:
                        os.unlink(tep_ngu_canh)
                    except Exception:
                        pass
                if proc is None:
                    agy_gone.set()
                reader_finished.set()
                publish(HET)

        threading.Thread(target=doc_luong, name=f"javis-agy-{self.tag}", daemon=True).start()

        cac_manh: list[str] = []
        cac_loi: list[str] = []
        chan: dict = {}          # trạng thái phụ của vòng đọc; hiện giữ "toan_van" (xem _chot_van)
        da_loi = False
        # Đi đường file thì phải biết model có ĐỌC ĐƯỢC file không, và phải phân biệt cho đúng ba
        # trạng thái chứ không phải hai. Bản đầu chỉ dò tên file trong bất kỳ sự kiện nào, và nó
        # sai theo cả hai chiều:
        #   - Sự kiện `tool_call` phát ra TRƯỚC khi biết đọc được hay không. Sandbox chặn, quyền
        #     bị từ chối, file mất - vẫn có tên file trong đó, vẫn bị tính là "đã đọc". Tức lưới
        #     an toàn mù đúng lúc cần nhất.
        #   - Bản CLI cũ không có `--output-format` thì stdout là chữ thuần, không có sự kiện có
        #     cấu trúc nào cả. Lúc đó cờ luôn tắt và MỌI lượt bị dán cảnh báo oan.
        # Nên: chỉ tính "đọc được" khi thấy KẾT QUẢ tool không lỗi có nhắc tên file, và khi không
        # có sự kiện cấu trúc nào thì thành thật ghi nhận là KHÔNG BIẾT, không dán gì.
        ten_ngan = ten_ngu_canh.replace("\\", "/").rsplit("/", 1)[-1]
        doc_duoc = (duong != "file")
        da_thu_doc = False
        # Đo được hay không = có xin `--output-format stream-json` VÀ CLI có trả về JSON thật.
        # Bản cũ không có cờ đó, hoặc bản 1.0.0 dính lỗi nuốt stdout, đều cho ra toàn dòng `_raw`
        # - lúc đó vắng sự kiện tool KHÔNG chứng minh được gì.
        co_stream = co_co("--output-format")
        co_json = False
        qua_tran_argv = False
        co_tool = False
        sau_tool = False   # a tool call came since the last text: the next text starts a new paragraph
        finished_early = False
        import text_breaks
        try:
            while True:
                ev = await hang.get()
                if ev is HET:
                    break
                result_line = is_success_result(ev)
                if ev.get("_qua_tran"):
                    qua_tran_argv = True      # query() sẽ chạy lại bằng stdin/file
                if duong == "file" and not doc_duoc:
                    if "_raw" not in ev and "_exit" not in ev:
                        co_json = True
                    _kq = _su_kien_doc_file(ev, ten_ngan)
                    if _kq == "doc_duoc":
                        doc_duoc = True
                    elif _kq == "da_thu":
                        da_thu_doc = True
                _n = len(cac_manh)
                for ra in self._doi_su_kien(ev, cac_manh, chan):
                    if ra.get("type") == "tool_call":
                        co_tool = True      # đã đụng thế giới bên ngoài -> KHÔNG được chạy lại
                        sau_tool = True
                    if ra.get("type") == "error":
                        da_loi = True
                        cac_loi.append(str(ra.get("content") or ""))
                        if giu_loi:
                            continue      # lượt này còn có thể thử lại bằng đường khác
                    yield ra
                # 2026-11-16: text before and after a tool call used to reach the chat glued together.
                if sau_tool and len(cac_manh) > _n and "_raw" not in ev:
                    text_breaks.break_after_tool(cac_manh, _n)
                    sau_tool = False
                # 0.438.6: chữ xem trước, ra ngay từng mẩu. Câu trả lời thật vẫn là `final` cuối lượt
                # (đã qua `_chot_van`); nơi nào không biết `delta` thì bỏ qua. Dòng `_raw` không hiện trước.
                if len(cac_manh) > _n and "_raw" not in ev:
                    for _m in cac_manh[_n:]:
                        if _m:
                            yield {"type": "delta", "content": _m}
                if result_line:
                    # The answer is complete. agy still spends 2-3 s shutting its language server
                    # down before it exits (measured on 1.5.15), and the chat used to wait for that
                    # with the answer already in hand. Close the turn now; the reader thread lets
                    # agy finish on its own and only steps in after EXIT_GRACE_S.
                    finished_early = True
                    break
        finally:
            if finished_early:
                _t = threading.Timer(EXIT_GRACE_S, end_engine_only, args=(held,))
                _t.daemon = True
                _t.start()
                try:   # adoption of left-behind work waits for agy itself to be gone (tien_trinh_nen)
                    import tien_trinh_nen
                    tien_trinh_nen.note_engine_exiting(self.tag, agy_gone)
                except Exception:  # noqa: BLE001
                    pass
            else:
                stop_requested.set()
                # A second Stop may interrupt this wait; the worker still owns cleanup.
                await asyncio.to_thread(reader_finished.wait, 5)
        ket.update(text=_chot_van("".join(cac_manh).strip(), chan.get("toan_van", "")),
                   loi=da_loi, cac_loi=cac_loi,
                   ten_ngu_canh=ten_ngu_canh, qua_tran_argv=qua_tran_argv,
                   doc_duoc=doc_duoc, da_thu_doc=da_thu_doc, co_tool=co_tool,
                   biet_doc_hay_khong=(duong != "file") or (co_stream and co_json))

    def _doi_su_kien(self, ev: dict, cac_manh: list, chan: Optional[dict] = None) -> list:
        """Một dòng NDJSON của `agy` -> 0..n sự kiện theo hợp đồng của Javis.

        CHƯA ĐO được tên trường thật, nên nhận rộng: gom mọi hình dạng "có chữ để hiện" mà một
        stream sự kiện hay dùng. Dòng lạ hoàn toàn thì giữ nguyên làm chữ ở cuối hàm - mất công
        đẹp còn hơn mất câu trả lời.
        """
        if "_raw" in ev:
            cac_manh.append(str(ev["_raw"]))
            return []
        if "_exit" in ev:
            loi = str(ev.get("_err") or "").strip()
            if ev.get("_exit") == 0 and not loi:
                return []
            if _la_loi_chua_dang_nhap(loi):
                return [{"type": "error",
                         "content": localefmt.chu(
                             "Antigravity CLI chưa đăng nhập. Mở terminal trên máy chạy "
                             "Javis, gõ `agy` rồi làm theo hướng dẫn (qua SSH thì nó in "
                             "ra một link để mở trên máy bạn).",
                             "Antigravity CLI is not signed in. Open a terminal on the machine running "
                             "Javis, type `agy` and follow the steps (over SSH it prints "
                             "a link to open on your own machine).")}]
            if not loi:
                loi = localefmt.chu(f"Antigravity CLI thoát với mã {ev.get('_exit')}.",
                                    f"Antigravity CLI exited with code {ev.get('_exit')}.")
            return [{"type": "error", "content": loi[:1500]}]

        t = str(ev.get("type") or ev.get("event") or "").lower()

        # `agy` gói payload LỒNG dưới đúng tên sự kiện, đo trên 1.1.12:
        #
        #   {"event":"init","conversation_id":"...","init":{"model":"...","cwd":"/app"}}
        #   {"event":"step_update","step_update":{"step_type":"agent_response",
        #                                        "text_delta":"Xin chào!","usage":{...}}}
        #   {"event":"result","result":{"status":"SUCCESS","response":"Xin chào!","usage":{...}}}
        #
        # Bản đầu chỉ đọc tầng NGOÀI CÙNG nên không thấy gì - `agy` chạy thành công mà bong bóng
        # trả lời rỗng. Trải phẳng một tầng để phần dưới đọc như mọi stream phẳng khác. Giữ khoá
        # tầng ngoài khi trùng tên là cố ý: `conversation_id` nằm ở ngoài chứ không ở trong.
        _sub = ev.get(t)
        if isinstance(_sub, dict):
            _gop = dict(_sub)
            _gop.update({k: v for k, v in ev.items() if k != t})
            ev = _gop

        # Usage per model call rides on the agent_response steps (agy 1.5.15): input_tokens leaves the
        # cached part out, so one call's context is input + cache_read. The `result` total is the sum
        # for a one-shot process but the RUNNING TOTAL of the whole process in stream mode, so the
        # turn's own numbers are summed here and the last call gives the thread's size.
        if isinstance(chan, dict) and str(ev.get("step_type") or "").lower() == "agent_response":
            _u = ev.get("usage")
            if isinstance(_u, dict) and _u:
                _tot = chan.setdefault("_turn_usage", {"input_tokens": 0, "output_tokens": 0,
                                                       "cache_read_tokens": 0})
                for _k in _tot:
                    _tot[_k] += int(_u.get(_k) or 0)
                chan["_context_tokens"] = int(_u.get("input_tokens") or 0) + int(_u.get("cache_read_tokens") or 0)

        # LOẠI bước thật nằm ở `step_type`, không phải ở tầng ngoài. Đo trên agy 1.2.8: mọi
        # bước đều đi chung một tên sự kiện `step_update`, và bước gọi công cụ là
        #   {"step_type":"tool","tool_name":"run_command","state":"ACTIVE"|"DONE",
        #    "step_index":2,"tool_info":{"name":...,"parameters":{...}}}
        # Nhánh `tool_use/tool_call/tool` bên dưới chỉ khớp khi loại nằm ở tầng ngoài, hình
        # dạng CLI thật không dùng - nên trước bản này mọi lần agy gọi công cụ đều rơi vào hư
        # không: khung chat không vẽ được tiến trình nào, và `co_tool` không bật lên nên Javis
        # tưởng lượt đó chưa đụng gì bên ngoài và cho phép chạy lại.
        if str(ev.get("step_type") or "").lower() == "tool":
            # `state` đi ACTIVE rồi DONE cho CÙNG một `step_index`, nên phải đếm theo index
            # chứ không theo số dòng - không thì một lần gọi hiện thành hai bước.
            kho = chan if isinstance(chan, dict) else {}
            da_bao = kho.setdefault("_buoc_tool", set())
            idx = str(ev.get("step_index") or ev.get("tool_id") or ev.get("id") or "")
            info = ev.get("tool_info") if isinstance(ev.get("tool_info"), dict) else {}
            name = str(ev.get("tool_name") or info.get("name") or "")
            params = info.get("parameters") if isinstance(info.get("parameters"), dict) else {}
            name, params = unwrap_mcp_call(name, params)
            ra = []
            if idx not in da_bao:
                da_bao.add(idx)
                ra.append({"type": "tool_call", "name": name, "id": idx, "input": params})
            if str(ev.get("state") or "").upper() == "DONE":
                # The DONE line carries the tool's output in tool_info.output (agy 1.5.15). The chat
                # shows a short tail of it under the step, as it does for Claude Code and Codex.
                ra.append({"type": "tool_result", "id": idx, "status": "",
                           "content": str(info.get("output") or "")[:2000]})
            return ra

        # Mở mạch: nhặt id hội thoại để lượt sau nối lại được.
        if t in ("init", "session", "conversation", "start", "system"):
            for k in ("conversation_id", "session_id", "conversationId", "sessionId", "id"):
                v = ev.get(k)
                if isinstance(v, str) and v.strip():
                    self.session_id = v.strip()
                    break
            return []

        if t in ("tool_use", "tool_call", "tool"):
            return [{"type": "tool_call",
                     "name": str(ev.get("tool_name") or ev.get("name") or ""),
                     "id": str(ev.get("tool_id") or ev.get("id") or ""),
                     "input": ev.get("parameters") or ev.get("input") or {}}]
        if t in ("tool_result", "tool_output"):
            return [{"type": "tool_result", "id": str(ev.get("tool_id") or ev.get("id") or ""),
                     "status": str(ev.get("status") or ""),
                     "content": str(ev.get("output") or ev.get("content") or "")[:2000]}]
        if t == "error":
            tin = str(ev.get("message") or ev.get("error")
                      or localefmt.chu("Antigravity CLI lỗi.", "Antigravity CLI error."))
            if _la_loi_chua_dang_nhap(tin):
                return [{"type": "error",
                         "content": localefmt.chu("Antigravity CLI chưa đăng nhập. Gõ `agy` một lần trên máy "
                                                  "chạy Javis.",
                                                  "Antigravity CLI is not signed in. Type `agy` once on the machine "
                                                  "running Javis.")}]
            if str(ev.get("severity") or "error") == "warning":
                return []
            return [{"type": "error", "content": tin[:1500]}]

        ra = []
        if t in ("result", "final", "done", "complete"):
            st = ev.get("stats") or ev.get("usage") or {}
            # Only a stream turn (agy_warm) sums its steps: there `result` is the process's running total. A one-shot
            # process reports the turn's own numbers in `result` already.
            _steps = chan.get("_turn_usage") if isinstance(chan, dict) and chan.get("stream_turn") else None
            if _steps:
                st = dict(_steps, total_tokens=_steps["input_tokens"] + _steps["output_tokens"])
            if isinstance(st, dict) and st:
                _cached = int(st.get("cache_read_tokens") or st.get("cached") or 0)
                ra.append({"type": "usage",
                           # the thread's size at the turn's last model call (0 = not reported)
                           "context_tokens": int((chan or {}).get("_context_tokens") or 0)
                           or int(st.get("input_tokens") or 0) + _cached,
                           "input_tokens": int(st.get("input_tokens")
                                               or st.get("prompt_tokens") or 0),
                           "output_tokens": int(st.get("output_tokens")
                                                or st.get("completion_tokens") or 0),
                           "total_tokens": int(st.get("total_tokens") or 0),
                           # agy names it cache_read_tokens (1.5.15), and its input_tokens leaves
                           # the cached part out.
                           "cached": int(st.get("cache_read_tokens") or st.get("cached") or 0)})
            if str(ev.get("status") or "").lower() == "error":
                e = ev.get("error") or {}
                tin = str(e.get("message") if isinstance(e, dict) else e) or ""
                ra.append({"type": "error",
                           "content": tin[:1500] or localefmt.chu("Antigravity CLI kết thúc với lỗi.",
                                                                  "Antigravity CLI ended with an error.")})
                return ra
            # Sự kiện kết thúc mang LẠI TOÀN VĂN câu trả lời trong `response`, trong khi các
            # `text_delta` trước đó đã gom đủ rồi -> gom tiếp là câu trả lời hiện HAI LẦN.
            #
            # Nhưng cũng KHÔNG được bỏ hẳn: lượt trả lời ngắn có bản chỉ phát mỗi `result`,
            # không có delta nào. Nên chỉ lấy khi tay trắng - đúng một lần, và không bao giờ
            # rỗng vì lý do "đã bỏ qua chỗ duy nhất có chữ".
            if cac_manh:
                # Vẫn GIỮ LẠI toàn văn để `_chot_van` gọt phần chữ thừa đứng trước nó.
                if chan is not None:
                    for k in ("response", "content", "text", "output"):
                        v = ev.get(k)
                        if isinstance(v, str) and v.strip():
                            chan["toan_van"] = v.strip()
                            break
                return ra

        # Còn lại: mọi thứ trông như chữ của trợ lý đều gom vào câu trả lời. Đây là chỗ hứng
        # những hình dạng chưa đo được, nên viết rộng có chủ đích.
        if str(ev.get("role") or "assistant").lower() in ("assistant", "model", "agent", ""):
            for k in ("text_delta", "content", "text", "delta", "message", "response", "output"):
                v = ev.get(k)
                if isinstance(v, str) and v:
                    cac_manh.append(v)
                    break
                if isinstance(v, dict):
                    vv = v.get("text") or v.get("content")
                    if isinstance(vv, str) and vv:
                        cac_manh.append(vv)
                        break
        return ra


_MCP_CALL = "call_mcp_tool"
_HUB_RUN_TOOL = "javis_run_tool"


def unwrap_mcp_call(name: str, params: dict) -> tuple[str, dict]:
    """agy's `call_mcp_tool` step -> the tool really called, with its own arguments.

    agy reaches every MCP tool through one native tool (measured on agy 1.5.15):

        {"ServerName": "javis", "ToolName": "javis_run_tool",
         "Arguments": {"name": "javis_workflow", "args": {"op": "runs"}},
         "toolAction": "Calling javis_workflow", "toolSummary": "List workflow runs"}

    and Javis's hub wraps once more behind `javis_run_tool` (the lazy tool tier). Shown as is, the
    chat read "call_mcp_tool" for every hub call and nothing else. The model's own `toolSummary`
    rides along so the step label stays readable. Anything else comes back untouched.
    """
    if name != _MCP_CALL or not isinstance(params, dict):
        return name, params if isinstance(params, dict) else {}
    lowered = {str(k).lower(): v for k, v in params.items()}
    tool = lowered.get("toolname")
    args = lowered.get("arguments")
    if isinstance(args, str) and args.strip()[:1] == "{":
        try:
            args = json.loads(args)
        except Exception:  # noqa: BLE001 - a label must never break a turn
            args = None
    if not isinstance(tool, str) or not tool.strip():
        return name, params
    tool = tool.strip()
    args = args if isinstance(args, dict) else {}
    if tool == _HUB_RUN_TOOL and isinstance(args.get("name"), str) and args["name"].strip():
        tool = args["name"].strip()
        args = args.get("args") if isinstance(args.get("args"), dict) else {}
    summary = lowered.get("toolsummary")
    if isinstance(summary, str) and summary.strip() and "toolSummary" not in args:
        args = {**args, "toolSummary": summary.strip()}
    return tool, args


def _chot_van(gom: str, toan_van: str) -> str:
    """Bỏ phần chữ TRUNG GIAN lọt vào TRƯỚC câu trả lời cuối.

    Sự cố 13/09/2026: bản tin giá vàng gửi ra Telegram mở đầu bằng "The task has been started
    in the background. Waiting for results." Không phải lỗi dữ liệu - đó là câu model tự nói
    ở bước chờ tác vụ nền, và vòng đọc sự kiện dưới kia cố ý gom RỘNG ("mọi thứ trông như chữ
    của trợ lý"), nên câu trạng thái đó bị nối thẳng vào đầu câu trả lời thật.

    Trọng tài là `response` của sự kiện `result`: `agy` mang TOÀN VĂN câu trả lời cuối ở đó.
    Chỗ gom mà KẾT THÚC bằng đúng toàn văn ấy nhưng dài hơn thì phần dôi ra nằm ở ĐẦU, và
    theo định nghĩa nó không thuộc câu trả lời -> cắt.

    Cố ý chỉ xét `endswith`, KHÔNG xét "toàn văn nằm đâu đó trong chỗ gom": bản `agy` nào cắt
    ngắn `response` cho câu trả lời dài thì bản cắt ngắn ấy vẫn là chuỗi con, và tin theo nó
    là tự tay xén mất phần đuôi. Không khớp thì giữ nguyên chỗ gom - thà thừa một dòng lạ
    người đọc nhận ra ngay, còn hơn thiếu một đoạn không ai biết là đã mất.
    """
    if not toan_van or not gom or gom == toan_van:
        return gom
    if gom.endswith(toan_van):
        return toan_van
    return gom


def _la_loi_chua_dang_nhap(loi: str) -> bool:
    """Câu này có phải chuyện chưa đăng nhập không.

    "select login method" nằm trong danh sách vì bản `agy` chưa có phiên KHÔNG báo lỗi - nó mở
    thẳng menu chọn cách đăng nhập rồi ngồi chờ bàn phím (ảnh chủ repo 2026-08-13). Với một
    lượt chạy nền thì đó chính là "chưa đăng nhập", chỉ khác cách nói.
    """
    l = (loi or "").lower()
    return any(k in l for k in ("not signed in", "not logged in", "sign in", "login required",
                                "unauthenticated", "no active session", "authentication",
                                "select login method"))


def kiem_tra_nhanh(timeout: float = 60.0) -> dict:
    """Chạy thử một lượt cực ngắn cho nút "Kiểm tra lại" ở trang Models.

    Chỉ đọc trạng thái từ `models` thì mới biết tài khoản còn sống, chưa biết luồng chat có
    chạy không - mà đúng chỗ đó là chỗ Gemini CLI gãy. Nên ở đây chạy thật một lượt.
    """
    cli = find_antigravity_cli()
    if not cli:
        return {"ok": False, "error": localefmt.chu(f"Chưa cài Antigravity CLI. {lenh_cai()}",
                                                    f"Antigravity CLI is not installed. {lenh_cai()}")}
    args = [cli]
    if co_co("--output-format"):
        args += ["--output-format", "json"]
    args += ["-p", "Trả lời đúng một chữ: ok"]
    try:
        # stdin=DEVNULL: chưa đăng nhập thì `agy` mở menu "Select login method" chờ bàn phím
        # (xem chú thích dưới) - cắt stdin để nó thoát ngay với mã lỗi thay vì treo đủ timeout.
        r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout, creationflags=_no_window(),
                           stdin=subprocess.DEVNULL, env=child_env.for_engine())   # a real agent turn
    except subprocess.TimeoutExpired as e:
        # Hết giờ ở đây gần như LUÔN là "chưa đăng nhập" chứ không phải máy chậm: chưa có phiên
        # thì `agy` mở menu "Select login method" rồi ngồi chờ bàn phím, mà ở đây không có ai
        # gõ. Câu "không trả lời kịp" đúng về mặt kỹ thuật nhưng chỉ sai đường - chủ repo bấm
        # Kiểm tra lại và ngồi nhìn "Đang thử..." mà không biết việc phải làm là đăng nhập
        # (ảnh 2026-08-13). Soi thứ nó kịp in ra để nói cho đúng.
        _ra = ""
        for _t in (getattr(e, "stdout", None), getattr(e, "stderr", None), getattr(e, "output", None)):
            if isinstance(_t, bytes):
                _t = _t.decode("utf-8", "replace")
            if _t:
                _ra += _t
        if _la_loi_chua_dang_nhap(_ra) or "select login method" in _ra.lower():
            return {"ok": False,
                    "error": localefmt.chu("Chưa đăng nhập - CLI đang đứng ở màn chọn cách đăng nhập. Mở "
                                           "terminal trên máy chạy Javis, gõ `agy` rồi làm theo hướng dẫn.",
                                           "Not signed in - the CLI is waiting at the sign-in method menu. Open a "
                                           "terminal on the machine running Javis, type `agy` and follow the steps.")}
        return {"ok": False, "error": localefmt.chu("Antigravity CLI không trả lời kịp.",
                                                    "Antigravity CLI did not answer in time.")}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    out = (r.stdout or "").strip()
    if r.returncode != 0:
        loi = (r.stderr or out or "").strip()
        if _la_loi_chua_dang_nhap(loi):
            return {"ok": False, "error": localefmt.chu("Chưa đăng nhập. Gõ `agy` một lần trên máy chạy Javis.",
                                                        "Not signed in. Type `agy` once on the machine running Javis.")}
        return {"ok": False, "error": loi[:400] or localefmt.chu(f"Thoát mã {r.returncode}",
                                                                 f"Exit code {r.returncode}")}
    if not out:
        return {"ok": False,
                "error": localefmt.chu("CLI chạy xong nhưng không in ra gì. Bản cũ có lỗi mất stdout khi chạy "
                                       f"nền - nâng cấp bằng: {lenh_cai()}",
                                       "The CLI finished but printed nothing. Old versions lose stdout when run in "
                                       f"the background - upgrade with: {lenh_cai()}")}
    try:
        d = json.loads(out)
    except json.JSONDecodeError:
        return {"ok": True, "reply": out[:200]}
    if isinstance(d, dict) and d.get("error"):
        e = d["error"]
        return {"ok": False,
                "error": str(e.get("message") if isinstance(e, dict) else e)[:400]}
    tra = ""
    if isinstance(d, dict):
        for k in ("response", "result", "content", "text", "output"):
            if isinstance(d.get(k), str):
                tra = d[k]
                break
    return {"ok": True, "reply": (tra or out)[:200]}
