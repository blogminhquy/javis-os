"""
reminders.py - Nhắc hẹn từ chat cho Javis: "30 phút nữa nhắc anh...", "8h30 sáng mai...".

Vá đúng lỗ hổng người dùng nêu: Javis GỬI được Telegram ngay lúc chat, nhưng CHƯA tự
hẹn giờ để thức dậy gửi SAU. Module này thêm hàng đợi nhắc hẹn BỀN (JSON trong vault,
git-backed) + để scheduler nền (main._scheduler_loop, tick 30s) đánh thức đúng giờ:
  - mode "notify" (mặc định): tới giờ bắn thẳng tin nhắc qua Telegram cho ĐÚNG người đã đặt.
  - mode "task"            : tới giờ chạy engine làm việc đã hẹn rồi gửi kết quả về Telegram.
                             Quyền theo `muc_quyen` (suggest | auto | full, mặc định full).
                             Kết quả MỞ ĐẦU hoặc KẾT THÚC bằng [SILENT] → im lặng, vẫn lưu vào bản ghi.
  - mode "script"          : job KHÔNG cần LLM (rẻ, để giám sát) - chạy script có sẵn trong
                             <brain>/Javis/scripts, đẩy stdout về Telegram; exit≠0 → cảnh báo lỗi,
                             stdout rỗng hoặc có cờ [SILENT] → im lặng (port ý no_agent của Hermes).

Lịch: hẹn 1-lần (delay_min|at|due_at) HOẶC định kỳ bằng biểu thức CRON 5 trường (cron_util.py,
tự viết, không phụ thuộc lib). Có cron thì mỗi lần fire xong tự tính due_at kế tiếp.

Tạo nhắc: engine (Javis) tự gọi POST /reminders qua Bash curl từ localhost khi user nói
"nhắc anh ..." (endpoint được khai báo trong channel_context). Dashboard tạo/sửa/huỷ/xoá được
qua /reminders, /reminders/update, /reminders/cancel (giữ lịch sử), /reminders/delete (mất hẳn).

ĐỦ ĐIỀU KIỆN MỚI TẠO: notify/task tồn tại chỉ để BÁO cho người, mà kênh báo duy nhất là
Telegram. Chưa đấu Telegram thì _create ném NotifyNotReady kèm lý do, endpoint trả thêm cờ
can_force để chỗ gọi hỏi lại người dùng (allow_no_channel=true mới tạo tiếp). Trước đây job cứ
tạo, cứ chạy đúng giờ, rồi kết quả rơi vào hư không - người dùng tưởng Javis quên việc.
Thời gian do SERVER tính (giờ VN, UTC+7) từ delay_min | at | due_at → engine chỉ cần map câu
nói của user, KHỎI cần biết "bây giờ" trong prompt (giữ prompt-cache ổn định).

MỨC QUYỀN của mode "task": ba mức như loop (suggest chỉ đọc, auto thêm ghi file, full toàn
quyền), MẶC ĐỊNH `full`. Nhắc hẹn khác loop ở chỗ căn bản - nó làm ĐÚNG một việc người dùng đã
viết ra và hẹn giờ, tức là một câu lệnh trong chat được dời sang giờ khác - nên trói nó chặt
hơn lúc chat là tự mâu thuẫn. Bản 2026-08-07 còn trả kèm một câu cảnh báo `canh_bao` lúc tạo;
chủ repo bỏ hẳn luật "không giao tự động tiền/đơn/đăng bài/nhắn khách" ngày 2026-09-10 nên câu
đó đã gỡ. Xem `MUC_QUYEN_MAC_DINH`.

Module KHÔNG import main (tránh vòng lặp import): mọi helper tiêm qua RemindersDeps.
"""
from __future__ import annotations

import localefmt
import asyncio
import contextvars
import json
import kept
import os
import re
import unicodedata
import sys
import winproc         # lệnh con câm lặng trên Windows
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Callable, List, Optional

from fastapi import APIRouter, Body, Form, Query

import cron_util
import channel_context   # bóc khối JAVIS_* trước khi gửi Telegram - kênh chữ, không phải web
import once_ledger       # outside actions of one firing run once, across retries (0.238.0)
import work_log          # one line per finished run, for the Tasks page stats (0.428.0)
import install_ping   # daily install count (on activity)
import turn_context
import identity
import account_background   # C7: an account's reminders run in its own confined lane
import memory_control   # #1165: background writers are not stamped with a chat source


def _nhan_kw(fn, ten: str) -> bool:
    """Hàm `fn` có nhận tham số từ khoá `ten` không (hoặc **kwargs). Dùng để gửi thêm thông tin
    thẻ cho khung chat mà không làm vỡ những hàm gửi chỉ nhận (chat_id, text)."""
    import inspect
    try:
        ps = inspect.signature(fn).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(p.name == ten or p.kind is p.VAR_KEYWORD for p in ps)
from claude_cli import claude_engine, cancel_all, _empty_mcp_file
import aux_engine   # engine viec nen theo model phu nguoi dung chon
import job_recipes   # a recurring job replays its own read chain before the model starts
import job_scorecard
import notice_text      # a short headline for the bell (owner, 2026-11-19)
import run_failures     # one failure of a script told once, its reason first (#2784)
import inbox

# Múi giờ để tính giờ nhắc hẹn. Đọc từ cấu hình, KHÔNG còn ghim Việt Nam.
#
# Đây là chỗ đổi múi giờ có hệ quả THẤY NGAY: "7h sáng" phải là 7h sáng ở nơi người dùng ngồi,
# không phải 7h sáng ở Hà Nội. Ghim cứng thì người dùng ở múi giờ khác bị đánh thức lệch vài
# tiếng mỗi ngày, và không có gì trên màn hình nói cho họ biết vì sao.
#
# Giữ tên `VN_TZ` để không phải sửa 9 chỗ gọi, nhưng nó là HÀM chứ không phải hằng - đổi múi
# giờ ở trang Cài đặt là các lịch chờ tính lại theo múi mới ngay lượt quét sau.
def VN_TZ():
    return localefmt.tz()
VALID_MODE = {"notify", "task", "script"}
PREFETCH_TIMEOUT_S = 120      # a recipe's read calls, all together, before the model starts (job_recipes.py)
# The recurring job whose recipe `_run_task` may replay; "" for a one-off reminder and for every other caller.
_RECIPE_JOB: contextvars.ContextVar = contextvars.ContextVar("javis_reminder_recipe_job", default="")

# Mức quyền của nhắc hẹn kiểu "task". Cùng bộ từ với loop để người dùng chỉ phải học một lần.
VALID_MUC_QUYEN = {"suggest", "auto", "full"}

# Mặc định TOÀN QUYỀN, và đây là một quyết định có chủ ý chứ không phải bỏ sót.
#
# Nhắc hẹn khác loop ở chỗ căn bản: loop tự nghĩ ra việc để làm mỗi vòng, còn nhắc hẹn làm ĐÚNG
# một việc người dùng đã viết ra và hẹn giờ từ trước. Nó là một câu lệnh trong chat được dời
# sang giờ khác, nên trói nó chặt hơn lúc chat là tự mâu thuẫn: người dùng gõ "10h mai gửi
# link vào nhóm" rồi tới giờ Javis báo về là nó không được phép gửi.
#
# Trước 2026-08-07 mức quyền bị ghim cứng ở chỉ-đọc, nên MỌI nhắc hẹn yêu cầu một hành động ra
# ngoài (gửi tin, đăng bài, đặt lịch, tạo đơn) đều thức dậy đúng giờ, chạy, rồi báo về là không
# làm được - trong khi việc thì vẫn chưa ai làm. Ai muốn mức nhẹ hơn thì đặt muc_quyen="suggest"
# hoặc "auto" cho nhắc hẹn đó.
MUC_QUYEN_MAC_DINH = "full"

NHAN_MUC_QUYEN = {"suggest": "chỉ đọc", "auto": "được ghi file", "full": "toàn quyền"}


def muc_quyen_cua(rem: dict) -> str:
    """Mức quyền một nhắc hẹn SẼ chạy. Bản ghi cũ chưa có trường này thì theo mặc định hiện tại.

    Đọc qua đây thay vì `rem.get("muc_quyen", ...)` rải khắp nơi: chỗ HIỂN THỊ và chỗ CHẠY phải
    nói cùng một con số, không thì thẻ ghi một đằng mà tới giờ nó làm một nẻo.
    """
    mq = str((rem or {}).get("muc_quyen") or "").strip().lower()
    return mq if mq in VALID_MUC_QUYEN else MUC_QUYEN_MAC_DINH
MIN_LEAD_S = 3                 # tối thiểu 3s trong tương lai (tránh bắn ngay/quá khứ)
MAX_DELAY_DAYS = 366           # trần: không hẹn quá ~1 năm (chỉ áp cho hẹn 1-lần, không áp cron)
MAX_FIRE_PER_TICK = 6          # trần số nhắc bắn mỗi nhịp (chống dồn spam khi server vừa bật lại)
# The reminder a task run belongs to, so its engine is tagged "reminder:<id>" and POST /reminders/stop
# can end that one run (a context variable, not a parameter: test stubs replace _run_task).
_RUN_RID: contextvars.ContextVar = contextvars.ContextVar("reminder_run_id", default="")


def _engine_tag() -> str:
    rid = _RUN_RID.get()
    return f"reminder:{rid}" if rid else "reminder"


# A reminder that still has a schedule: "paused" (0.422.0) is skipped by the tick but kept.
LIVE_STATUSES = ("pending", "paused")
MAX_KEEP = 500                 # trần số bản ghi giữ lại mỗi brain
SCRIPT_TIMEOUT_S = 120         # trần thời gian chạy 1 job script
SCRIPT_OUT_CAP = 3500          # trần ký tự stdout đẩy về Telegram
SCRIPT_ERR_CAP = 1500        # of what a failed script printed
# Pictures a `task` run made, sent to the asking chat on channels that need the file itself (#1285).
RUN_IMAGES_MAX = 4
RUN_IMAGE_MAX_BYTES = 10 * 1024 * 1024
RUN_IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif")
# "Remember the last run" (0.198.0, idea from OpenMausBot routines): a task-mode reminder can start from
# its previous result, so a watcher knows what it already reported. Capped so one long report
# cannot eat the next run's context.
PREVIOUS_RESULT_CAP = 2000
# How much of a run's result is kept on the reminder (issue 1563). It used to be 2,000 characters, the same as what the
# next run is shown, so a long report was cut on disk too and nobody could read the rest. The next run still gets only
# PREVIOUS_RESULT_CAP (a long report must not eat the next turn's context), now with a line saying it was cut.
RESULT_KEEP = 20000
# A schedule's text is the whole instruction it runs at its time. Until 2026-12-02 it was cut at 2,000 characters
# without a word (issues 2058 and 2060): a long job lost its last steps and reported "steps 3 and 4 did not run". Up to
# TEXT_MAX it is now kept whole; past it, creating or editing is refused with the length, so the caller shortens it
# or splits it into several schedules instead of running half of it.
TEXT_MAX = 20000


def text_too_long(text) -> str:
    """The refusal for a schedule text over TEXT_MAX, "" when it fits."""
    n = len(str(text or ""))
    if n <= TEXT_MAX:
        return ""
    return localefmt.chu(f"Nội dung lịch dài {n} ký tự, quá giới hạn {TEXT_MAX} ký tự. Rút gọn, hoặc tách thành "
                         f"nhiều lịch nối nhau.",
                         f"The schedule text is {n} characters, over the {TEXT_MAX} limit. Shorten it, or split it "
                         f"into several schedules.")
# A repeating job that fires late skips the slots that passed meanwhile (issue 1480). Counting them stops at this many,
# so a reminder paused for a month does not loop over 40,000 one-minute slots.
MISSED_COUNT_CAP = 10000
NEXT_RUNS_SHOWN = 3            # upcoming firings listed for a cron schedule
LATE_NOTE_AFTER_S = 15 * 60    # a firing this late (server off or busy) tells the model so

# Retry of a task-mode run that died on a NETWORK error (field report 0.270, code 26). The typical
# case: the machine was off at the scheduled time, the catch-up run starts seconds after it wakes,
# and DNS or Wi-Fi is not back yet ("getaddrinfo failed"). The run used to be recorded "done" with
# the error and never tried again. Now it waits and tries again, a bounded number of times; the
# delays are short enough to still be "this morning" and long enough for a network to come back.
RETRY_DELAYS_S = (5 * 60, 10 * 60, 20 * 60)
# Errors that say "the network was not there", not "the task is wrong". Deliberately narrow: a
# plain "timeout" is left out because the background wall-clock cap and long tool calls also
# time out, and re-running an hour-long task three times is worse than reporting it once.
_TRANSIENT_NET_RE = re.compile(
    r"getaddrinfo|name resolution|name or service not known|nodename nor servname|no address associated"
    r"|temporary failure in name|dns (?:error|lookup|resolution|failure)|ENOTFOUND|EAI_AGAIN"
    r"|ECONNREFUSED|ECONNRESET|ENETUNREACH|EHOSTUNREACH"
    r"|ETIMEDOUT|connect(?:ion)?\s*time(?:d)?\s*out|connecttimeout|connecterror|connectionerror"
    r"|connection (?:refused|reset|aborted|error|failed)|network (?:is )?unreachable|network error"
    r"|failed to establish a new connection|cannot connect to host|could not connect|unable to connect"
    r"|no route to host|socket hang up|server ?disconnected|no internet|mạng lỗi|rớt mạng|mất mạng|lỗi mạng",
    re.IGNORECASE)
# Errors a retry cannot fix even when a network word shows up in the same text.
_NOT_TRANSIENT_RE = re.compile(
    r"not logged in|unauthori[sz]ed|\b401\b|\b403\b|api[ _-]?key|invalid token|usage limit|limit reached"
    r"|hit your (?:\w+ )?limit|quota|hết lượt|insufficient|billing|not installed|chưa cài",
    re.IGNORECASE)


def is_transient_error(err: str) -> bool:
    """True when a failed run's error looks like the network was briefly away (DNS, refused or
    reset connection, unreachable host), so trying again a few minutes later can succeed."""
    text = str(err or "")
    return bool(_TRANSIENT_NET_RE.search(text)) and not _NOT_TRANSIENT_RE.search(text)


def ledger_job(rid: str, slot) -> str:
    """Once-only ledger key of ONE firing of a reminder (once_ledger.py). Every attempt of the same
    firing (first run, network retries, an incident retry) shares it, so an outside action that
    already went through is not sent again; the next cron slot is a new firing with a new key."""
    try:
        slot_txt = f"{float(slot):.0f}"
    except (TypeError, ValueError):
        slot_txt = str(slot or "")
    return f"reminder:{rid}:{slot_txt}"

# Đuôi file script → trình chạy. Chỉ chạy script CÓ SẴN trong <brain>/Javis/scripts (chủ tự viết),
# KHÔNG nhận lệnh tuỳ ý từ chat → chặn prompt-injection tạo job phá hoại.
_SCRIPT_RUNNERS = {
    ".py": [sys.executable],
    ".sh": ["bash"],
    ".ps1": ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File"],
    ".js": ["node"],
    ".bat": ["cmd", "/c"],
    ".cmd": ["cmd", "/c"],
}



class NotifyNotReady(ValueError):
    """Chưa có đường gửi kết quả (bot Telegram chưa bật / chưa có Chat ID).

    Tách riêng khỏi ValueError thường để endpoint trả thêm cờ can_force: đây KHÔNG phải lỗi cú
    pháp mà là THIẾU ĐIỀU KIỆN, và người dùng có quyền chọn tạo tiếp (kết quả chỉ lưu trong Javis).
    """

    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(localefmt.chu(
            f"Chưa gửi được kết quả về đâu: {reason}. Vào trang Kênh đấu bot Telegram "
            "(dán bot token + Chat ID) rồi tạo lại. Nếu vẫn muốn tạo, đặt allow_no_channel=true - "
            "việc sẽ chạy nhưng không ai được báo.",
            f"There is nowhere to send the result yet: {reason}. Connect a Telegram bot on the "
            "Channels page (paste the bot token + Chat ID), then create it again. To create it "
            "anyway, set allow_no_channel=true - it will run but nobody will be notified."
        ))


SILENT_MARK = "[SILENT]"


def _bell_notice(outcome: str, name: str, text: str, meta: dict, at: str = "") -> dict:
    """What the bell shows for one firing of a scheduled job (owner, 2026-11-19: "the notices are hard to read, people
    skip them, and Javis sends far too many, even when there is nothing to do").

    A job that ran fine is a result, not a reminder: it lands in its chat or channel as before and is filed in the
    bell as already read, without a red dot or a push. It rings only when the run itself says the owner has to act
    (`act` in its JAVIS_NOTIFY block). A failure the owner has to fix rings; a network error that Javis retries by
    itself does not. Only a plain reminder (mode notify) keeps the "reminder" group, urgent by default.

    Returns {"title", "summary", "group", "level"} for `_notify_owner` (main.py)."""
    name = name or localefmt.chu("Việc theo lịch", "Scheduled job")
    meta = meta or {}
    if outcome == "done":
        title = meta.get("title") or notice_text.headline(
            text, localefmt.chu(f"{name}: đã chạy xong", f"{name}: done"))
        line = meta.get("line") or notice_text.summary(text, title)
        return {"title": title, "summary": line, "group": "job", "level": "urgent" if meta.get("act") else "info"}
    if outcome == "retrying":
        return {"title": localefmt.chu(f"{name}: lỗi mạng, tự thử lại lúc {at}", f"{name}: network error, retrying at {at}"),
                "summary": notice_text.clean_line(str(text or "").strip().splitlines()[-1] if text else "")[:160],
                "group": "job", "level": "info"}
    if outcome == "empty":
        return {"title": localefmt.chu(f"{name}: chạy xong nhưng không có kết quả", f"{name}: ran but returned nothing"),
                "summary": "", "group": "job", "level": "important"}
    last = [ln for ln in str(text or "").strip().splitlines() if ln.strip()]
    return {"title": localefmt.chu(f"{name}: chưa chạy được", f"{name}: could not run"),
            "summary": notice_text.clean_line(last[-1] if last else "")[:160], "group": "job", "level": "urgent"}


def _is_silent_task_result(body: str) -> bool:
    """True when a task reminder's answer opens or closes with the [SILENT] flag.

    Script jobs go quiet on [SILENT] anywhere in stdout. A model answer is prose that may
    mention the flag while explaining something, so a task only counts as silent when the
    flag OPENS or CLOSES the answer (0.408.0, `channel_context.is_silent_report`).
    """
    return channel_context.is_silent_report(body)


_QUIET_RE = re.compile(
    r"(\[silent\]|\[im_lang\]"
    # "nothing new ... say nothing", in either order inside one sentence. Silence alone is not enough: "do not report
    # every order" or "write about silence" says nothing about an empty run.
    r"|\b(?:không có|chưa có|không thấy|no new|nothing|(?:is|are) no|there's no)\b[^\n.;]{0,80}?"
    r"(?:im lặng|\b(?:không cần|đừng|khỏi|không) (?:báo|nhắn|gửi)(?! giá)|\bstay (?:silent|quiet)"
    r"|\b(?:do not|don't) (?:notify|report|send))"
    r"|(?:im lặng|\b(?:không cần|đừng|khỏi|không) (?:báo|nhắn|gửi)(?! giá)|\bstay (?:silent|quiet)"
    r"|\b(?:do not|don't) (?:notify|report|send))[^\n.;,]{0,40}?\b(?:nếu|khi|if|when)\b[^\n.;,]{0,20}?"
    r"\b(?:không có|chưa có|no new|nothing|(?:is|are) no|there's no)\b"
    r"|\bchỉ (?:báo|nhắn|gửi)[^\n.;,]{0,20}? (?:khi|nếu) có\b|\bonly (?:notify|report|message)[^\n.;,]{0,20}? (?:if|when)\b)",
    re.IGNORECASE)


def _told_to_stay_quiet(text: str) -> bool:
    """The job's own words say that a run with nothing to report says nothing. An empty answer is then that quiet run,
    not a failed one (#2705)."""
    return bool(_QUIET_RE.search(unicodedata.normalize("NFC", str(text or ""))))


def _now() -> float:
    return time.time()


def _vnow() -> datetime:
    return datetime.now(VN_TZ())


def previous_result_text(result: str, cap: int = PREVIOUS_RESULT_CAP) -> str:
    """The last run's result as the next run sees it: at most `cap` characters, and a line saying how much was cut
    (issue 1563: it used to be cut silently, so the next run took a partial report for the whole one)."""
    text = str(result or "")
    if len(text) <= cap:
        return text
    return text[:cap] + f"\n(... cut here: {len(text) - cap} more characters of the previous result are not shown)"


def missed_slots(rem: dict, slot: float, now: float) -> int:
    """How many regular firings of a repeating reminder fell after `slot` (the firing that just ran) and at or before
    `now`: those are skipped when the next due time is set from now (issue 1480). 0 for a one-shot reminder."""
    if not slot or slot >= now:
        return 0
    cron = rem.get("cron")
    n = 0
    if cron:
        t = slot
        try:
            while n < MISSED_COUNT_CAP:
                t = float(cron_util.cron_next(cron, t, VN_TZ()))
                if t > now:
                    break
                n += 1
        except Exception:
            return 0
        return n
    rep = int(rem.get("repeat_min") or 0)
    if rep <= 0:
        return 0
    return min(int((now - slot) // (rep * 60.0)), MISSED_COUNT_CAP)


def _fmt_vn(ts, tz=None) -> str:
    """`tz`: the timezone already looked up by a caller that formats many times in one request. Each `VN_TZ()` reads
    the settings, which decodes the whole settings file, so a list of reminders passes one in (2026-11-23: GET
    /reminders spent 536 lookups on 500 stored reminders)."""
    try:
        return datetime.fromtimestamp(float(ts), tz or VN_TZ()).strftime("%H:%M %d/%m/%Y")
    except Exception:
        return "?"


# ---- Chuẩn hoá thời điểm: delay_min | at | due_at → epoch (giây) ----
_AT_HHMM = re.compile(r"^(\d{1,2})[:h](\d{2})$")     # 8:30 / 8h30
_AT_HH = re.compile(r"^(\d{1,2})h$")                 # 8h
_AT_DATE = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})[ t](\d{1,2})[:h](\d{2})$")


def _parse_iso_vn(s: str) -> Optional[datetime]:
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M",
                "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=VN_TZ())
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(s)
        return dt.replace(tzinfo=VN_TZ()) if dt.tzinfo is None else dt
    except Exception:
        return None


def resolve_due(delay_min=None, delay_sec=None, at=None, due_at=None) -> float:
    """Trả epoch (giây) của thời điểm nhắc. Ưu tiên: delay_sec/delay_min > due_at > at.
    Ném ValueError nếu không hiểu / thiếu."""
    now = _now()
    # 1) delay tương đối (số phút/giây kể từ bây giờ)
    d = None
    if delay_sec not in (None, ""):
        d = float(delay_sec)
    elif delay_min not in (None, ""):
        d = float(delay_min) * 60.0
    if d is not None:
        if d < 0:
            raise ValueError(localefmt.chu("delay không được âm", "delay cannot be negative"))
        return now + max(d, MIN_LEAD_S)
    # 2) due_at tuyệt đối: epoch hoặc ISO
    if due_at not in (None, ""):
        s = str(due_at).strip()
        if re.fullmatch(r"\d{9,}(\.\d+)?", s):        # epoch giây (>= ~2001)
            return float(s)
        dt = _parse_iso_vn(s)
        if dt:
            return dt.timestamp()
        raise ValueError(localefmt.chu(f"due_at không hiểu: {due_at}", f"due_at not understood: {due_at}"))
    # 3) at: giờ trong ngày (HH:MM) hoặc ngày-giờ cụ thể
    if at not in (None, ""):
        s = str(at).strip().lower().replace("g", "h")   # "8g30" (kiểu VN) → "8h30"
        m = _AT_DATE.match(s)
        if m:
            y, mo, da, hh, mm = (int(x) for x in m.groups())
            try:
                return datetime(y, mo, da, hh, mm, tzinfo=VN_TZ()).timestamp()
            except ValueError as e:
                raise ValueError(localefmt.chu(f"ngày giờ sai: {at}", f"invalid date/time: {at}")) from e
        hh = mm = None
        m = _AT_HHMM.match(s)
        if m:
            hh, mm = int(m.group(1)), int(m.group(2))
        else:
            m = _AT_HH.match(s)
            if m:
                hh, mm = int(m.group(1)), 0
        if hh is None or not (0 <= hh <= 23 and 0 <= mm <= 59):
            raise ValueError(localefmt.chu(f"at không hiểu (dùng HH:MM hoặc YYYY-MM-DD HH:MM): {at}",
                                           f"at not understood (use HH:MM or YYYY-MM-DD HH:MM): {at}"))
        cand = _vnow().replace(hour=hh, minute=mm, second=0, microsecond=0)
        if cand.timestamp() <= now + MIN_LEAD_S:      # giờ đã qua trong hôm nay → sang mai
            cand = cand + timedelta(days=1)
        return cand.timestamp()
    raise ValueError(localefmt.chu("Thiếu thời điểm: cần delay_min HOẶC at HOẶC due_at",
                                   "Missing time: need delay_min OR at OR due_at"))


_AGENT_SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}")


def agent_slug(value) -> str:
    """a stored assistant slug (agents/<slug>.md) or "": one file name, never a path."""
    v = str(value or "").strip()
    return v if _AGENT_SLUG.fullmatch(v) and ".." not in v else ""


# update(agent=AGENT_CLEAR) takes a job off its assistant, so it runs as Javis again. An empty form field cannot say this:
# FastAPI turns "" into the field's default (None = keep). "-" can never be a slug (agent_slug needs a letter or digit
# first), so an assistant cannot be shadowed by it.
AGENT_CLEAR = "-"


@dataclass
class RemindersDeps:
    brain_root: Callable[[str], str]
    atomic_write_text: Callable[[Any, str], None]
    send_telegram: Callable                    # async send_telegram(chat_id, text) -> (ok, err)
    build_system_prompt: Callable[[str], str]
    aux_model: Callable[[], Optional[str]]
    safe_tools: List[str]
    readonly_tools: List[str]
    scheduler_brains: Callable[[], List[str]]  # () -> danh sách brain scheduler quét
    apply_mcp: Optional[Callable] = None       # apply_mcp(cli, mode): gắn MCP Javis-quản-lý (đọc thật)
    mcp_allow_patterns: Optional[Callable] = None  # () -> ["mcp__<server>", ...] cho allowlist
    # Đổi engine việc nền theo model phụ người dùng chọn (Claude / Codex / API rẻ).
    # None = giữ nguyên Claude như trước (test dựng deps tối giản không cần tiêm).
    aux_swap: Optional[Callable] = None
    # () -> (sẵn_sàng, lý_do): có đường gửi kết quả cho người dùng chưa (bot Telegram bật +
    # token + Chat ID). None = bỏ qua kiểm tra (test dựng deps tối giản).
    notify_ready: Optional[Callable[[], tuple]] = None
    # 0.199.0: (source, ref, brain=, title=, error=, request=) -> report a broken run to Javis Core (incident_desk.py).
    # also chat= (the reminder's chat_id), so the incident is told where the job came from.
    incident_hook: Optional[Callable] = None
    # (brain, agent slug) -> that Partners-page assistant's system prompt for a background run; raises when the
    # assistant is gone. None = every task reminder runs on the brain's plain Javis prompt, as before.
    build_agent_prompt: Optional[Callable[[str, str], str]] = None
    # (brain, agent slug, task, output) -> output without the JAVIS_LESSON lines, written to that assistant's
    # memory and run log like a workflow step. None = the output is posted as is.
    finish_agent_run: Optional[Callable[[str, str, str, str], str]] = None
    # A reminder run as an assistant runs on that assistant's own model and effort, like a Kanban job given to it
    # (ported from PR #1847). agent_job_spec(brain, slug) -> {provider, model, reasoning}, or None to keep the background
    # model; aux_swap_spec(cli, mode, tag, spec) -> the background chain with that spec as its first link. Both are
    # needed; None = the background model, as before.
    agent_job_spec: Optional[Callable[[str, str], Optional[dict]]] = None
    aux_swap_spec: Optional[Callable] = None
    # 0.202.0: async make_voice(brain, text) -> vault-relative mp3 path ("" on failure), and
    # async send_file(chat_id, abs_path, brain) -> (ok, err) for channels that need the file itself.
    make_voice: Optional[Callable] = None
    send_file: Optional[Callable] = None
    # register_brain(brain): remember a brain that now holds a reminder so `scheduler_brains`
    # keeps returning it (needed for folders outside BRAINS_DIR). None = nothing to register.
    register_brain: Optional[Callable[[str], None]] = None


class RemindersFeature:
    def __init__(self, deps: RemindersDeps):
        self.deps = deps
        self.lock = asyncio.Lock()   # serialize: 1 nhắc mode 'task' chạy engine/lần
        # Script jobs get their OWN lock. They call no model and finish within SCRIPT_TIMEOUT_S,
        # but sharing `self.lock` meant every script was skipped while one task-mode reminder
        # ran (up to an hour): a "follow up after 10 minutes" script with a 10-25 minute window
        # could miss customers right in business hours (field report 2026-10-13). Scripts still
        # run one at a time among themselves, since two of them may share state files.
        self.script_lock = asyncio.Lock()
        self._io = asyncio.Lock()    # serialize ghi file reminders.json
        # Nhắc mode task/script đang chạy NỀN (id) + các task asyncio đang sống, để tick sau
        # không bắn lại cùng một nhắc và để tắt máy chủ đợi được chúng.
        self._dang_chay: set = set()
        self._viec_nen: set = set()
        # Ids the owner stopped mid-run (POST /reminders/stop): _fire ends that run quietly.
        self._stopped: set = set()
        self.router = self._make_router()

    # ── store (JSON trong brain) ──
    def _path(self, brain: str) -> Path:
        return Path(self.deps.brain_root(brain)) / "Javis" / "reminders.json"

    def _load(self, brain: str) -> dict:
        data = {"reminders": [], "updated": 0.0}
        try:
            p = self._path(brain)
            if p.exists():
                d = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(d, dict) and isinstance(d.get("reminders"), list):
                    data = d
        except Exception:
            pass
        return data

    def _save(self, brain: str, data: dict) -> None:
        data["updated"] = _now()
        self.deps.atomic_write_text(self._path(brain), json.dumps(data, ensure_ascii=False, indent=2))

    def _scripts_dir(self, brain: str) -> Path:
        return Path(self.deps.brain_root(brain)) / "Javis" / "scripts"

    def _resolve_script(self, brain: str, script: str) -> Path:
        """script CHỈ nhận TÊN FILE nằm trong <brain>/Javis/scripts (không path, không '..').
        Trả path thật đã kiểm tra tồn tại. Ném ValueError nếu không hợp lệ."""
        name = str(script or "").strip().replace("\\", "/")
        if not name:
            raise ValueError(localefmt.chu("mode 'script' cần tên file trong Javis/scripts",
                                           "mode 'script' needs a file name in Javis/scripts"))
        if "/" in name or name.startswith("."):
            raise ValueError(localefmt.chu("script chỉ nhận TÊN FILE trong Javis/scripts (không đường dẫn)",
                                           "script only takes a FILE NAME in Javis/scripts (no path)"))
        base = self._scripts_dir(brain)
        p = base / name
        try:
            rp, rbase = p.resolve(), base.resolve()
        except Exception:
            raise ValueError(localefmt.chu("đường dẫn script không hợp lệ", "invalid script path"))
        if rp.parent != rbase or not rp.is_file():
            raise ValueError(localefmt.chu(f"không thấy script '{name}' trong Javis/scripts",
                                           f"script '{name}' not found in Javis/scripts"))
        if rp.suffix.lower() not in _SCRIPT_RUNNERS and not os.access(rp, os.X_OK):
            raise ValueError(localefmt.chu(f"đuôi '{rp.suffix}' chưa hỗ trợ (dùng .py/.sh/.ps1/.js/.bat)",
                                           f"extension '{rp.suffix}' is not supported (use .py/.sh/.ps1/.js/.bat)"))
        return rp

    def notify_status(self) -> tuple:
        """(sẵn_sàng, lý_do) - có đường gửi kết quả cho người dùng hay không. Thiếu dep thì coi
        như sẵn sàng (test/embed tối giản), không tự dựng rào ở nơi không biết cấu hình."""
        if not self.deps.notify_ready:
            return True, ""
        try:
            ok, why = self.deps.notify_ready()
            return bool(ok), str(why or "")
        except Exception:
            return True, ""

    async def create(self, brain: str, text: str, **kw) -> dict:
        """`_create` under the store's write lock, for a caller in the same process (the inbox panel's action cards,
        2026-12-13), as `POST /reminders` runs it. Raises what `_create` raises (ValueError, NotifyNotReady)."""
        async with self._io:
            return self._create(brain, text, **kw)

    # ── tạo (sync; caller async giữ self._io) ──
    # (hàm module-level `muc_quyen_cua` ở cuối file - dùng chung cho _view và _run_task)
    def _create(self, brain: str, text: str, *, delay_min=None, at=None, due_at=None,
                chat_id="", mode="notify", repeat_min=0, label="", cron=None, script="",
                created_by="user", allow_no_channel=False, muc_quyen=None,
                remember_last=False, speak=False, call=False, bot_id="", agent="", origin_chat="",
                user_id="", user_since=0.0, bot_chat="") -> dict:
        mode = mode if mode in VALID_MODE else "notify"
        mq = str(muc_quyen or "").strip().lower()
        mq = mq if mq in VALID_MUC_QUYEN else MUC_QUYEN_MAC_DINH
        # ĐỦ ĐIỀU KIỆN MỚI TẠO. notify/task tồn tại chỉ để BÁO cho người - chưa đấu Telegram thì
        # tới giờ nó chạy xong rồi ném kết quả vào hư không, người dùng tưởng Javis quên việc.
        # Thà chặn ngay lúc tạo và nói thiếu gì. (script = job giám sát, im lặng là bình thường.)
        if mode in ("notify", "task") and not allow_no_channel:
            ready, why = self.notify_status()
            if not ready:
                raise NotifyNotReady(why or localefmt.chu("chưa có kênh gửi", "no delivery channel yet"))
        text = (text or "").strip()
        too_long = text_too_long(text)
        if too_long:
            raise ValueError(too_long)
        script_name = ""
        if mode == "script":
            rp = self._resolve_script(brain, script)   # xác thực ngay lúc tạo (fail fast)
            script_name = rp.name
            if not text:
                text = f"chạy script {script_name}"
        elif not text:
            raise ValueError(localefmt.chu("Thiếu nội dung nhắc (text)", "Missing reminder content (text)"))
        cron_expr = (str(cron).strip() if cron not in (None, "") else "")
        if cron_expr:
            cron_expr = cron_util.validate_cron(cron_expr)     # chuẩn hoá + bắt lỗi
            due = cron_util.cron_next(cron_expr, _now(), VN_TZ())
            rep = 0                                            # cron thay cho repeat_min
        else:
            due = resolve_due(delay_min=delay_min, at=at, due_at=due_at)
            if due > _now() + MAX_DELAY_DAYS * 86400:
                raise ValueError(localefmt.chu("Hẹn quá xa (giới hạn ~1 năm)", "Too far ahead (limit ~1 year)"))
            try:
                rep = max(0, int(float(repeat_min or 0)))
            except (TypeError, ValueError):
                rep = 0
        rem = {
            "id": "r_" + uuid.uuid4().hex[:10],
            "text": text, "mode": mode, "due_at": float(due),
            "chat_id": str(chat_id or ""), "repeat_min": rep, "cron": cron_expr,
            "script": script_name, "label": (label or "")[:120], "status": "pending",
            "muc_quyen": mq,
            "remember_last": bool(remember_last),
            "speak": bool(speak) and mode != "script",
            # 0.203.0: ring the open dashboard as an incoming call at its time (dashboard/incoming-call.js).
            "call": bool(call) and mode != "script",
            "created_by": created_by, "created_at": _now(),
            "fired_at": 0.0, "result": "", "error": "",
        }
        # 0.429.0: made in a dedicated chatbot's turn -> the Tasks page shows it under that bot's assistant.
        bid = str(bot_id or "").strip()
        if re.fullmatch(r"bot_[A-Za-z0-9_-]{1,64}", bid):
            rem["bot_id"] = bid
            # The chat that bot was answering: only there may the bot name this reminder again (javis-schedule op=list).
            if str(bot_chat or "").strip():
                rem["bot_chat"] = str(bot_chat).strip()[:200]
        # made in a partner chat -> it runs as that assistant and the Tasks page files it under it.
        if origin_chat:
            rem["origin_chat"] = str(origin_chat).strip()
        ag = agent_slug(agent)
        if ag:
            rem["agent"] = ag
        # C7 (2026-12-20): made by an account that is not the owner (account_background.py). Every firing checks the
        # account again and runs stamped with it; `user_since` ties it to that account record.
        uid = identity.creator(user_id) if user_id else ""
        if uid:
            if mode == "script":
                raise ValueError(localefmt.chu("Tài khoản không đặt được việc chạy script.",
                                               "An account cannot schedule a script job."))
            rem.update(user_id=uid, user_since=float(user_since or 0), speak=False, call=False)
            rem.pop("agent", None)
            rem.pop("bot_id", None)
            rem.pop("bot_chat", None)
        data = self._load(brain)
        data.setdefault("reminders", []).append(rem)
        # Giữ gọn: quá trần thì bỏ bớt bản ghi đã đóng (pending luôn được giữ)
        rems = data["reminders"]
        if len(rems) > MAX_KEEP:
            rems.sort(key=lambda r: (r.get("status") not in LIVE_STATUSES, float(r.get("created_at", 0))))
            data["reminders"] = ([r for r in rems if r.get("status") in LIVE_STATUSES]
                                 + [r for r in rems if r.get("status") not in LIVE_STATUSES])[:MAX_KEEP]
        self._save(brain, data)
        self._register(brain)
        return rem

    def _view(self, r: dict, tz=None) -> dict:
        """`tz`: the timezone, looked up once by a caller that renders a whole list (see `_fmt_vn`)."""
        cron = r.get("cron", "") or ""
        tz = tz or VN_TZ()
        return {"id": r.get("id"), "text": r.get("text"), "label": r.get("label"),
                "mode": r.get("mode"), "status": r.get("status"),
                "due_at": r.get("due_at"), "due_human": _fmt_vn(r.get("due_at", 0), tz),
                "chat_id": r.get("chat_id"), "repeat_min": r.get("repeat_min", 0),
                # cron_human: "0 7 * * *" đọc thành "7:00 mỗi ngày". Thẻ việc chỉ hiện biểu thức
                # thô thì người dùng không biết lịch chạy lúc nào - đúng lỗi khách báo.
                "cron": cron, "cron_human": cron_util.describe_cron(cron) if cron else "",
                "script": r.get("script", ""), "fired_at": r.get("fired_at", 0),
                # Bản ghi cũ (tạo trước khi có mức quyền) không có trường này → hiện đúng mức
                # nó SẼ chạy, chứ không phải để trống rồi người dùng tự đoán.
                "muc_quyen": muc_quyen_cua(r),
                "remember_last": bool(r.get("remember_last")),
                "speak": bool(r.get("speak")),
                "call": bool(r.get("call")),
                # 0.429.0: who made it. bot_id names the chatbot whose turn created it ("" = the owner or Javis Core).
                "created_by": r.get("created_by", ""), "bot_id": r.get("bot_id", ""),
                "bot_chat": r.get("bot_chat", ""),
                # the Partners-page assistant it runs as ("" = Javis).
                "agent": r.get("agent", ""),
                # C7: the account that made it ("" = the owner), and why it is paused when its account was held.
                "user_id": r.get("user_id", ""), "paused_reason": r.get("paused_reason", ""),
                "next_runs": next_runs(cron, tz=tz) if cron and r.get("status") == "pending" else [],
                "result": (r.get("result") or "")[:500], "error": r.get("error", ""),
                # issue 1480: slots skipped because an earlier run was late or long (0 = none so far).
                "missed_total": int(r.get("missed_total") or 0), "missed_last": int(r.get("missed_last") or 0),
                # A pending network retry (code 26): which retry the next run is, out of how many.
                "retry_count": int(r.get("retry_count") or 0), "retry_max": len(RETRY_DELAYS_S),
                # The Tasks page (0.422.0) turns its run button into a stop button while this is true.
                "running": r.get("id") in self._dang_chay}

    def update(self, brain: str, rid: str, *, text=None, label=None, mode=None, chat_id=None,
               cron=None, at=None, delay_min=None, due_at=None, muc_quyen=None,
               remember_last=None, speak=None, call=None, agent=None) -> dict:
        """Sửa 1 nhắc/lịch ĐANG CHỜ: nội dung, tên, kiểu, và thời điểm. Trả {"ok", "error",
        "reminder"}. Chỉ nhận tham số được truyền (None = giữ nguyên) nên gọi sửa một phần
        được. Đổi lịch thì tính lại due_at ngay để người dùng thấy lần chạy kế tiếp mới.

        `agent` hands the job to another Partners-page assistant (a slug from agents/<slug>.md); AGENT_CLEAR gives it
        back to Javis itself. Whether the assistant file exists is checked by the caller, which knows the brain layout."""
        data = self._load(brain)
        cur = next((r for r in data.get("reminders", []) if r.get("id") == rid), None)
        if cur is None:
            return {"ok": False, "error": localefmt.chu("không thấy nhắc hẹn này", "reminder not found")}
        if cur.get("status") not in LIVE_STATUSES:
            return {"ok": False, "error": localefmt.chu("chỉ sửa được nhắc đang chờ (mục đã xong/đã huỷ thì tạo mới)",
                                                        "only pending reminders can be edited (create a new one for done/cancelled items)")}
        if text not in (None, ""):
            too_long = text_too_long(text)
            if too_long:
                return {"ok": False, "error": too_long}
            cur["text"] = str(text)
        if label is not None:
            cur["label"] = str(label)[:120]
        if mode not in (None, ""):
            m = str(mode).strip().lower()
            if m not in VALID_MODE:
                return {"ok": False, "error": localefmt.chu(f"kiểu không hợp lệ: {mode}", f"invalid type: {mode}")}
            if cur.get("mode") == "script":
                pass   # job script GIỮ NGUYÊN kiểu (đổi là mất tên file script) - vẫn sửa được
                       # tên/nội dung/lịch, nên bỏ qua trường mode thay vì chặn cả lệnh sửa
            elif m == "script":
                return {"ok": False, "error": localefmt.chu("đổi sang job script thì tạo mới (cần chọn file script)",
                                                            "to switch to a script job, create a new one (a script file must be chosen)")}
            else:
                cur["mode"] = m
        if chat_id is not None:
            cur["chat_id"] = str(chat_id)
        if muc_quyen not in (None, ""):
            mq = str(muc_quyen).strip().lower()
            if mq not in VALID_MUC_QUYEN:
                return {"ok": False, "error": localefmt.chu(f"mức quyền không hợp lệ: {muc_quyen}", f"invalid permission level: {muc_quyen}")}
            cur["muc_quyen"] = mq
        if agent not in (None, ""):
            raw = str(agent).strip()
            if raw == AGENT_CLEAR:
                cur.pop("agent", None)
            else:
                ag = agent_slug(raw)
                if not ag:
                    return {"ok": False, "error": localefmt.chu(f"tên trợ lý không hợp lệ: {raw}",
                                                                f"invalid assistant slug: {raw}")}
                cur["agent"] = ag
        if remember_last is not None:
            cur["remember_last"] = _truthy(remember_last)
        if speak is not None:
            cur["speak"] = _truthy(speak) and cur.get("mode") != "script"
        if call is not None:
            cur["call"] = _truthy(call) and cur.get("mode") != "script"
        has_when = any(v not in (None, "") for v in (cron, at, delay_min, due_at))
        if has_when:
            try:
                if cron not in (None, ""):
                    expr = cron_util.validate_cron(str(cron))
                    cur["cron"] = expr
                    cur["repeat_min"] = 0
                    cur["due_at"] = cron_util.cron_next(expr, _now(), VN_TZ())
                else:
                    due = resolve_due(delay_min=delay_min, at=at, due_at=due_at)
                    if due > _now() + MAX_DELAY_DAYS * 86400:
                        return {"ok": False, "error": localefmt.chu("Hẹn quá xa (giới hạn ~1 năm)", "Too far ahead (limit ~1 year)")}
                    cur["cron"] = ""          # chuyển lịch lặp → một lần: bỏ cron kẻo nó tự hồi sinh
                    cur["due_at"] = float(due)
            except ValueError as e:
                return {"ok": False, "error": str(e)}
        cur["error"] = ""                      # đã sửa thì lỗi lần chạy trước không còn đúng nữa
        if has_when:
            # A new time replaces a pending network retry: the next run is a fresh firing.
            cur.pop("retry_of", None)
            cur.pop("retry_count", None)
        self._save(brain, data)
        return {"ok": True, "error": "", "reminder": self._view(cur)}

    def delete(self, brain: str, rid: str) -> bool:
        """Xoá HẲN 1 bản ghi (khác cancel: cancel chỉ đổi trạng thái, mục vẫn nằm trong lịch sử).
        Trả True nếu có xoá."""
        data = self._load(brain)
        rems = data.get("reminders", [])
        left = [r for r in rems if r.get("id") != rid]
        if len(left) == len(rems):
            return False
        data["reminders"] = left
        self._save(brain, data)
        return True

    def cancel(self, brain: str, rid: str) -> bool:
        """Huỷ 1 nhắc (đồng bộ). Trả True nếu có đổi."""
        data = self._load(brain)
        hit = False
        for r in data.get("reminders", []):
            if r.get("id") == rid and r.get("status") in LIVE_STATUSES:
                r["status"] = "cancelled"
                hit = True
        if hit:
            self._save(brain, data)
        return hit

    def live_views(self, brain: str) -> list:
        """Pending AND paused reminders of one brain, by next run (the Tasks page lists both;
        a paused one shows its switch off instead of vanishing)."""
        rems = [r for r in self._load(brain).get("reminders", []) if r.get("status") in LIVE_STATUSES]
        rems.sort(key=lambda r: float(r.get("due_at") or 0))
        tz = VN_TZ()                # once for the whole list, not once per reminder
        return [self._view(r, tz) for r in rems]

    def _find(self, data: dict, rid: str):
        return next((r for r in data.get("reminders", []) if r.get("id") == rid), None)

    def pause(self, brain: str, rid: str, paused: bool) -> dict:
        """Pause (status "paused": the tick skips it) or resume a reminder. Resuming moves a due
        time that went by while paused to the next regular run from now, so it does not fire at
        once for a slot the user chose to skip; a one-shot whose time passed fires on the next tick."""
        data = self._load(brain)
        cur = self._find(data, rid)
        if cur is None or cur.get("status") not in LIVE_STATUSES:
            return {"ok": False, "error": localefmt.chu("không thấy nhắc hẹn đang chờ", "no live reminder with that id")}
        if paused:
            cur["status"] = "paused"
        else:
            cur["status"] = "pending"
            cur.pop("paused_reason", None)
            now = _now()
            if float(cur.get("due_at") or 0) <= now:
                nxt = self._next_regular(cur, now)
                if nxt:
                    cur["due_at"] = nxt
        self._save(brain, data)
        return {"ok": True, "reminder": self._view(cur)}

    def skip(self, brain: str, rid: str) -> dict:
        """Skip the next run of a repeating reminder: its due time moves to the run after it."""
        data = self._load(brain)
        cur = self._find(data, rid)
        if cur is None or cur.get("status") not in LIVE_STATUSES:
            return {"ok": False, "error": localefmt.chu("không thấy nhắc hẹn đang chờ", "no live reminder with that id")}
        due = float(cur.get("due_at") or _now())
        nxt = self._next_regular(dict(cur, retry_of=None, due_at=due), max(due, _now()))
        if not nxt:
            return {"ok": False, "error": localefmt.chu("nhắc một lần không có lần sau để bỏ qua, hãy huỷ", "a one-time reminder has no next run to skip; cancel it instead")}
        cur["due_at"] = nxt
        cur.pop("retry_of", None)
        cur.pop("retry_count", None)
        self._save(brain, data)
        return {"ok": True, "reminder": self._view(cur)}

    async def run_now(self, brain: str, rid: str) -> dict:
        """Fire a live reminder now, outside its schedule. The copy carries `due_at = now` as its
        slot, so the once-only ledger of the next scheduled run stays untouched and a repeating
        schedule is recomputed from this run."""
        async with self._io:
            cur = self._find(self._load(brain), rid)
        if cur is None or cur.get("status") not in LIVE_STATUSES:
            return {"ok": False, "error": localefmt.chu("không thấy nhắc hẹn đang chờ", "no live reminder with that id")}
        if rid in self._dang_chay:
            return {"ok": False, "error": localefmt.chu("nhắc này đang chạy", "this reminder is already running")}
        rem = dict(cur, due_at=_now(), by_hand=True)
        rem.pop("retry_of", None)
        rem.pop("retry_count", None)
        if rem.get("mode") in ("task", "script"):
            self._chay_nen(brain, rem)
        else:
            await self._fire(brain, rem)
        return {"ok": True}

    def stop(self, rid: str) -> dict:
        """Stop the run of one reminder that is going now. That run is not retried and posts
        nothing; a repeating reminder keeps its schedule, a one-shot one ends as cancelled."""
        if rid not in self._dang_chay:
            return {"ok": False, "error": localefmt.chu("nhắc này không đang chạy", "this reminder is not running")}
        self._stopped.add(rid)
        return {"ok": True, "cancelled": cancel_all(f"reminder:{rid}")}

    def pending_views(self, brain: str) -> list:
        """View các nhắc ĐANG CHỜ của 1 brain, sắp theo giờ tới. Dùng cho trang Việc gộp mọi
        brain (/viec/all) - tránh main.py thò vào _load/_view riêng tư."""
        rems = [r for r in self._load(brain).get("reminders", []) if r.get("status") == "pending"]
        rems.sort(key=lambda r: float(r.get("due_at") or 0))
        tz = VN_TZ()                # once for the whole list, not once per reminder
        return [self._view(r, tz) for r in rems]

    def move(self, from_brain: str, to_brain: str, rid: str) -> dict:
        """Dời 1 nhắc hẹn sang brain khác, giữ nguyên id + mọi field (cron/due_at/chat_id...).
        Trả {"ok":bool, "error":str}. Ghi ĐÍCH trước rồi mới xoá nguồn: sự cố giữa chừng để lại
        bản trùng (khôi phục được) chứ không mất record."""
        try:
            src_root = str(Path(self.deps.brain_root(from_brain)).resolve())
            dst_root = str(Path(self.deps.brain_root(to_brain)).resolve())
        except Exception:
            return {"ok": False, "error": localefmt.chu("brain không hợp lệ", "invalid brain")}
        if src_root == dst_root:
            return {"ok": False, "error": localefmt.chu("brain nguồn và đích trùng nhau", "source and target brain are the same")}
        src = self._load(from_brain)
        rec = next((r for r in src.get("reminders", []) if r.get("id") == rid), None)
        if rec is None:
            return {"ok": False, "error": localefmt.chu("không thấy nhắc hẹn ở brain nguồn", "reminder not found in the source brain")}
        dst = self._load(to_brain)
        dst.setdefault("reminders", []).append(rec)
        self._save(to_brain, dst)
        src["reminders"] = [r for r in src.get("reminders", []) if r.get("id") != rid]
        self._save(from_brain, src)
        self._register(to_brain)
        return {"ok": True}

    def _register(self, brain: str) -> None:
        if self.deps.register_brain:
            try:
                self.deps.register_brain(brain)
            except Exception as e:
                print(f"[reminders] register brain {brain}: {type(e).__name__}: {e}", file=sys.stderr)

    def _tick_brains(self) -> list:
        """The brains one tick visits, deduplicated by resolved root: "brain" and the default
        brain's path name the same folder, and visiting it twice would read its store twice."""
        try:
            cands = list(self.deps.scheduler_brains() or []) + ["brain"]
        except Exception:
            cands = ["brain"]
        out, seen = [], set()
        for b in cands:
            try:
                root = kept.resolved(self.deps.brain_root(b))   # from memory on the event loop (kept.py)
            except Exception:
                continue
            if root in seen:
                continue
            seen.add(root)
            out.append(b)
        return out

    # ── scheduler gọi mỗi nhịp ──
    async def tick(self) -> None:
        for brain in self._tick_brains():
            try:
                await self._tick_brain(brain)
            except Exception as e:
                print(f"[reminders tick {brain}] {type(e).__name__}: {e}", file=sys.stderr)

    async def _tick_brain(self, brain: str) -> None:
        now = _now()
        async with self._io:
            due = [r for r in self._load(brain).get("reminders", [])
                   if r.get("status") == "pending" and float(r.get("due_at", 0)) <= now]
        if not due:
            return
        due.sort(key=lambda r: float(r.get("due_at", 0)))
        fired = 0
        for rem in due:
            if fired >= MAX_FIRE_PER_TICK:
                break
            if rem.get("mode") in ("task", "script"):
                if self._khoa(rem.get("mode")).locked() or rem.get("id") in self._dang_chay:
                    continue   # đang có 1 job chạy → để nhịp sau, không xếp hàng chờ trong tick
                # Chạy NỀN chứ không await ngay trong tick: một nhắc mode task có thể chạy tới
                # 1 giờ, await ở đây là mọi nhắc "notify" đến hạn sau nó (và cả loop, Kanban
                # trong cùng vòng scheduler) bị dời theo. Khoá `self.lock` bên trong _fire vẫn
                # giữ đúng một job engine một lúc.
                self._chay_nen(brain, rem)
            else:
                await self._fire(brain, rem)
            fired += 1

    def _khoa(self, mode) -> asyncio.Lock:
        """The lock a background reminder of this mode waits on (see `script_lock`)."""
        return self.script_lock if mode == "script" else self.lock

    def _chay_nen(self, brain: str, rem: dict) -> None:
        rid = rem.get("id")
        self._dang_chay.add(rid)

        async def _run():
            try:
                await self._fire(brain, rem)
            except Exception as e:
                print(f"[reminders] nhắc {rid} chạy nền lỗi: {type(e).__name__}: {e}", file=sys.stderr)
            finally:
                self._dang_chay.discard(rid)

        t = asyncio.get_running_loop().create_task(_run())
        self._viec_nen.add(t)
        t.add_done_callback(self._viec_nen.discard)

    async def cho_viec_nen(self) -> None:
        """Đợi các nhắc đang chạy nền xong (test và lúc tắt máy chủ)."""
        while self._viec_nen:
            await asyncio.gather(*list(self._viec_nen), return_exceptions=True)

    async def _hold_account(self, brain: str, rem: dict) -> str:
        """C7: why an account's reminder may not fire now ("" when it may, and always for the owner's). A held
        reminder is paused with the reason, never run for the owner and never moved to them."""
        uid = str(rem.get("user_id") or "")
        if not uid:
            return ""
        if rem.get("mode") == "script":
            why = localefmt.chu("Tạm dừng: tài khoản không chạy được việc script.", "Paused: an account cannot run a script job.")
        else:
            why = await asyncio.to_thread(account_background.hold_reason, uid, "reminder",
                                          self.deps.brain_root(brain), rem.get("user_since") or 0)
        if why:
            async with self._io:
                data = self._load(brain)
                cur = self._find(data, rem.get("id"))
                if cur is not None and cur.get("status") == "pending":
                    cur["status"] = "paused"
                    cur["paused_reason"] = why[:300]
                    self._save(brain, data)
            print(f"[reminders] {rem.get('id')} of {uid} paused: {why}", file=sys.stderr)
        return why

    async def _fire(self, brain: str, rem: dict) -> None:
        account = str(rem.get("user_id") or "")
        if account and await self._hold_account(brain, rem):
            return
        mode = rem.get("mode", "notify")
        text = rem.get("text", "")
        head = rem.get("label") or text
        body, err = "", ""
        deliver, msg = True, ""
        # Which firing this is: a network retry keeps the slot of the run it repeats (`retry_of`).
        slot = rem.get("retry_of") or rem.get("due_at") or ""
        attempt = int(rem.get("retry_count") or 0)
        retry_at = 0.0           # > 0: this failed run is tried again at that time
        run_failed = False       # the run itself produced nothing usable (set per mode below)
        stopped = False          # the owner stopped this run (POST /reminders/stop)
        t0 = _now()
        meta = {}
        # What the bell shows for this firing (owner, 2026-11-19): set per outcome below, see `_bell_notice`.
        notice = {}
        cause = tail = details = version = ""      # why a script failed, what it printed, which script (run_failures.py)
        name = notice_text.short_name(rem.get("label") or (rem.get("script") if mode == "script" else text))
        if mode == "task":
            previous = ""
            if rem.get("remember_last") and rem.get("result") and float(rem.get("fired_at") or 0) > 0:
                previous = (f"[{_fmt_vn(rem.get('fired_at'))}] "
                            + previous_result_text(str(rem.get("result") or "")))
            late_s = _now() - float(rem.get("due_at") or _now())
            extra = {}
            if previous:
                extra["previous"] = previous
            if late_s >= LATE_NOTE_AFTER_S:
                extra["late_s"] = late_s
            if agent_slug(rem.get("agent")) and not account:
                extra["agent"] = agent_slug(rem.get("agent"))   # runs as the partner it was made with
            job = ledger_job(str(rem.get("id") or ""), slot)
            async with self.lock:
                # Same once-only protection as a Kanban job (once_ledger.py): an outside action
                # (send, post, order) that went through in an earlier attempt of THIS firing is
                # not repeated by a retry, and one whose outcome is unknown is not repeated either.
                _turn = turn_context.make("reminder", chat_id=str(rem.get("chat_id") or ""), job=job)
                _turn["brain"] = str(brain or "")   # E4a: usage lines name the brain the work ran in
                _turn.update(assistant=extra.get("agent", ""), job_chat=_turn["chat_id"],
                             origin_chat=rem.get("origin_chat", ""))
                if account:
                    # C7: runs as the account that made it, in its confined lane (`_run_task`).
                    identity.stamp_turn(_turn, identity.user(account, "system"), self.deps.brain_root(brain))
                install_ping.poke("activity")   # a turn begins: real activity for the daily install count
                tok = turn_context.bind(_turn)
                try:
                    rid_tok = _RUN_RID.set(str(rem.get("id") or ""))
                    try:
                        # #1165: memories this reminder writes are not stamped with a chat open at the same time.
                        # The scorecard (job_scorecard.py): this reminder finds, from its own runs, the lightest
                        # model that gets it done. "Ran and returned nothing" counts against the model; an engine or
                        # connection error does not; a run the owner stopped says nothing either way.
                        with memory_control.background_writer(self.deps.brain_root(brain), muc_quyen_cua(rem)), \
                                job_scorecard.run(f"reminder:{rem.get('id') or ''}", "reminder",
                                                  " ".join(str(text or "").split())[:80]) as _score:
                            # A RECURRING job learns its read chain and replays it before the model starts
                            # (job_recipes.py). A one-off reminder has nothing to learn from.
                            recurring = bool(rem.get("cron") or float(rem.get("repeat_min") or 0) > 0)
                            # Passed through the context, not as an argument: `_run_task` has other callers and
                            # stand-ins with the old signature, and none of them must learn a new keyword.
                            recipe_tok = _RECIPE_JOB.set(job if recurring else "")
                            try:
                                body, err = await self._run_task(brain, text, muc_quyen_cua(rem), **extra)
                            finally:
                                _RECIPE_JOB.reset(recipe_tok)
                            if recurring:
                                try:
                                    learned = await asyncio.to_thread(
                                        job_recipes.finish, self.deps.brain_root(brain), job,
                                        ok=bool((body or "").strip()) and rem.get("id") not in self._stopped,
                                        task=text, mode=muc_quyen_cua(rem))
                                    if learned:
                                        print(f"[recipes] {job_recipes.base_job(job)}: {learned}", file=sys.stderr)
                                except Exception as e:  # noqa: BLE001 - a recipe is an optimisation, never a failure
                                    print(f"[recipes] finish failed: {type(e).__name__}: {e}", file=sys.stderr)
                            if rem.get("id") in self._stopped:
                                pass
                            elif (body or "").strip() or (not err and _told_to_stay_quiet(text)):
                                _score.ok()
                            elif err:
                                _score.fail(job_scorecard.CAUSE_OTHER, str(err)[:120])
                            else:
                                _score.fail(job_scorecard.CAUSE_MODEL, "chạy xong mà không trả gì")
                    finally:
                        _RUN_RID.reset(rid_tok)
                finally:
                    turn_context.reset(tok)
            body, meta = notice_text.split_block(body)
            if not (body or "").strip() and (meta.get("line") or meta.get("title")):
                body = meta.get("line") or meta["title"]     # the run wrote its bell line and nothing else: that is its report
            quiet = (not (body or "").strip() and not err and rem.get("id") not in self._stopped
                     and _told_to_stay_quiet(rem.get("text")))
            run_failed = not (body or "").strip() and not quiet
            if rem.get("id") in self._stopped:
                # The owner pressed stop on the Tasks page: no retry, nothing posted.
                self._stopped.discard(rem.get("id"))
                stopped = True
                err = localefmt.chu("đã dừng theo lệnh của bạn", "stopped by you")
            elif err and run_failed:
                retry_at, why_not = self._retry_plan(rem, err, attempt, job)
                if why_not:
                    err = f"{why_not} | {err}"
            if quiet or (body and _is_silent_task_result(body)):
                # Same quiet rule as script jobs: a watcher that found nothing to do answers
                # "[SILENT] ..." and must not post to the channel. The result is still saved
                # on the reminder below so the run can be reviewed.
                deliver = False
            elif body:
                # `text`/`head` là prompt nội bộ để agent làm việc, có thể dài và chứa đường dẫn,
                # vai trò, quy trình. Telegram chỉ cần KẾT QUẢ cuối; ghép prompt vào đây vừa rối
                # vừa làm lộ chỉ dẫn máy như ca Coach Mục Tiêu & Kỷ Luật.
                msg = body.strip()
                notice = _bell_notice("done", name, body, meta)
            elif err and retry_at:
                # The network will likely be back in a few minutes: say so once, on the first
                # failure, and stay quiet on the retries in between. The final outcome (an answer,
                # or the last error) is always posted.
                if attempt == 0:
                    luc = _fmt_vn(retry_at)[:5]
                    msg = (localefmt.chu("⚠ Nhắc hẹn chưa chạy được nhiệm vụ: ", "⚠ The reminder could not run its task: ")
                           + err[:300] + "\n\n"
                           + localefmt.chu(f"Có vẻ là lỗi mạng. Javis tự thử lại lúc {luc} "
                                           f"(lần 1/{len(RETRY_DELAYS_S)}), việc đã gửi đi rồi thì không gửi lại.",
                                           f"This looks like a network error. Javis will try again at {luc} "
                                           f"(attempt 1 of {len(RETRY_DELAYS_S)}); anything already sent is not sent again."))
                    notice = _bell_notice("retrying", name, err, meta, at=luc)
                else:
                    deliver = False
            elif err:
                msg = localefmt.chu("⚠ Nhắc hẹn chưa chạy được nhiệm vụ: ", "⚠ The reminder could not run its task: ") + err[:300]
                notice = _bell_notice("failed", name, err, meta)
                if 0 < attempt <= len(RETRY_DELAYS_S):
                    msg += "\n\n" + localefmt.chu(f"Đã thử lại {attempt} lần vẫn lỗi.",
                                                  f"Still failing after {attempt} retries.")
                if self.deps.incident_hook and not account:   # C7: an account's failure is reported to it alone
                    try:
                        self.deps.incident_hook("reminder", str(rem.get("id") or ""), brain=brain,
                                                title=str(head or "")[:160], error=err, request=text[:1500],
                                                chat=str(rem.get("chat_id") or ""))
                    except Exception:
                        pass
            else:
                msg = localefmt.chu("⚠ Nhắc hẹn đã chạy nhưng không trả về nội dung.", "⚠ The reminder ran but returned nothing.")
                notice = _bell_notice("empty", name, "", meta)
        elif mode == "script":
            async with self.script_lock:
                out, serr, code = await self._run_script(brain, rem.get("script", ""))
            body = out
            run_failed = code != 0
            if code != 0:
                tail = (serr or (out or "").strip()[-SCRIPT_ERR_CAP:]).strip()
                import brain_wall
                msg, cause, details = run_failures.script_message(
                    str(rem.get("script") or ""), tail, code,
                    brain_wall.script_hint("Permission denied", self.deps.brain_root(brain)))   # `_run_script` may open with it
                err = cause
                try:
                    version = str(self._resolve_script(brain, rem.get("script", "")).stat().st_mtime_ns)
                except (OSError, ValueError):
                    pass
                notice = _bell_notice("failed", name, cause, {})
            else:
                clean = (out or "").strip()
                if clean == "" or "[SILENT]" in out:
                    deliver = False       # stdout rỗng / cờ [SILENT] → im lặng (giống Hermes)
                else:
                    msg = clean[:SCRIPT_OUT_CAP]
                    msg, meta = notice_text.split_block(msg)
                    notice = _bell_notice("done", name, msg, meta)
        else:   # notify
            msg = localefmt.chu("⏰ Nhắc bạn: ", "⏰ Reminder: ") + text
            notice = {"title": notice_text.clean_line(msg)[:notice_text.TITLE_MAX], "group": "reminder"}

        ok, send_err = True, ""
        voice_rel = ""
        if stopped:
            deliver = False
        # The key of this firing, so a send repeated after a crash is filed once. A network retry is a new message about
        # the same firing: its own key, or the inbox would drop the answer as a duplicate of the error posted before it.
        dedup = f"rem:{rem.get('id', '')}:{slot}" + (f":r{attempt}" if attempt else "")
        failing = rem.get("failing")
        if cause and deliver:
            failing, deliver, again = await asyncio.to_thread(
                run_failures.failed, failing, cause, tail, dedup, VN_TZ(), version, bool(rem.get("by_hand")))
            msg = "\n\n".join(part for part in (msg, again, details) if part)
        elif failing and not run_failed and not stopped:
            await asyncio.to_thread(run_failures.worked, failing, name, VN_TZ())
            failing = None
        if deliver and rem.get("speak") and msg and not msg.startswith("⚠") and self.deps.make_voice and not account:
            # 0.202.0: "read it to me": the same text as a voice note, linked under the message (a player on the web)
            # and sent as an audio file where the channel needs the file itself (Telegram).
            try:
                voice_rel = await self.deps.make_voice(brain, text if mode == "notify" else msg) or ""
            except Exception as e:
                print(f"[reminders] voice note failed: {type(e).__name__}: {e}", file=sys.stderr)
            if voice_rel:
                msg = msg + f"\n\n[🔊 Tin thoại]({voice_rel})"
        if deliver:
            # Thẻ nhắc hẹn cho khung chat web (dashboard/chat-viec.js, 0.64.49): khung chat vẽ
            # dòng đầu có icon, nhãn và tên, nên bản web bỏ emoji và câu dẫn "Nhắc bạn:".
            loi = bool(err) or msg.startswith("⚠")
            viec = {"kind": "reminder", "status": "failed" if loi else "done",
                    "title": str(head or "")[:160], "id": str(rem.get("id") or "")}
            if rem.get("call") and not loi:
                # 0.203.0: the open dashboard rings with this message as an incoming call (dashboard/incoming-call.js).
                viec["call"] = "1"
            web = msg
            if mode == "notify":
                web = text + (f"\n\n[🔊 Tin thoại]({voice_rel})" if voice_rel else "")
            elif msg.startswith("⚠ "):
                web = msg[2:]
            try:
                # Telegram là kênh chữ thuần: mode "task" chạy chung system prompt/CLAUDE.md với
                # chat nên body có thể mang khối JAVIS_METRICS/JAVIS_ASK - lọc trước khi gửi, kẻo
                # lộ nguyên cụm "<!-- JAVIS_...: ... -->".
                kw = {}
                if _nhan_kw(self.deps.send_telegram, "viec"):
                    kw = {"viec": viec, "web": channel_context.strip_control_blocks(web)}
                if _nhan_kw(self.deps.send_telegram, "brain"):
                    # 0.186.0: the reminder's own brain (an empty chat_id lands in its Javis Core) and one key per
                    # firing, so a send repeated after a crash is filed once.
                    kw["brain"] = brain
                    kw["dedup"] = dedup
                if notice and _nhan_kw(self.deps.send_telegram, "notice"):
                    kw["notice"] = notice
                if account and _nhan_kw(self.deps.send_telegram, "user_id"):
                    # C7: the account's own chat and bell only; an empty chat never lands in the owner's Javis Core.
                    kw["user_id"] = account
                # #2184: a JAVIS_ASK / JAVIS_CARD buttons block becomes tap buttons on the owner's Telegram.
                btns = channel_context.reply_buttons(msg)
                if btns and _nhan_kw(self.deps.send_telegram, "buttons"):
                    kw["buttons"] = btns
                # Owner, 2026-12-02: a plain reminder ("drink water") goes to the bell, the push and Telegram only.
                # It has nothing to talk over afterwards, so a copy in the chat only made the chat longer. A job's
                # result (task, script) stays in the chat, where the assistant can read it on the next turn. One
                # that rings the dashboard or reads itself aloud keeps its chat copy: the call and the player live there.
                if mode == "notify" and not rem.get("call") and not voice_rel and _nhan_kw(self.deps.send_telegram, "in_chat"):
                    kw["in_chat"] = False
                ok, send_err = await self.deps.send_telegram(
                    rem.get("chat_id", ""), channel_context.strip_control_blocks(msg), **kw)
            except Exception as e:
                ok, send_err = False, f"{type(e).__name__}: {e}"
            if cause and not ok and not await asyncio.to_thread(inbox.restate, dedup):
                failing = {**failing, "told": 0}        # not even the bell has it: the next run says it again
            if voice_rel and self.deps.send_file:
                try:
                    await self.deps.send_file(rem.get("chat_id", ""),
                                              str(Path(self.deps.brain_root(brain)) / voice_rel), brain)
                except Exception as e:
                    print(f"[reminders] voice note not sent: {type(e).__name__}: {e}", file=sys.stderr)
            if mode == "task" and ok and not loi and self.deps.send_file and not account:
                await self._send_run_images(brain, rem, body, t0)

        work_log.append(str(self.deps.brain_root(brain)), "reminder", str(rem.get("id") or ""), head,
                        "stopped" if stopped else "retry" if retry_at else "fail" if (run_failed or not ok) else "ok",
                        seconds=_now() - t0, mode=mode)
        # Cập nhật trạng thái: cron → lần kế · repeat_min → dời hạn · else done/failed.
        async with self._io:
            data = self._load(brain)
            cur = next((r for r in data.get("reminders", []) if r.get("id") == rem.get("id")), None)
            if cur is not None:         # a paused one too, "run now" fires it
                cur.pop("failing", None)
                if failing:
                    cur["failing"] = failing
            if cur is not None and cur.get("status") != "pending":
                # Người dùng đã HUỶ/tạm dừng nhắc này trong lúc nó đang chạy (mode task chạy
                # tới cả giờ): chỉ ghi kết quả, KHÔNG dựng lại lịch cron/repeat - bản trước ghi
                # đè status về "pending" nên nhắc đã huỷ sống lại.
                cur["fired_at"] = _now()
                cur["result"] = (body or "")[:RESULT_KEEP]
                cur["error"] = (err or ("" if ok else send_err) or "")[:400]
                if cur.get("status") == "failed" and rem.get("retry_of") and ok and not run_failed:
                    cur["status"] = "done"   # a retry of the failed firing (Javis Core) worked
            elif cur is not None:
                cur["fired_at"] = _now()
                cur["result"] = (body or "")[:RESULT_KEEP]
                cur["error"] = (err or ("" if ok else send_err) or "")[:400]
                cron = cur.get("cron")
                rep = int(cur.get("repeat_min") or 0)
                if retry_at:
                    # Network retry of THIS firing: stays pending, remembers which slot it repeats
                    # (same once-only ledger key) and how many retries it has used.
                    cur["retry_of"] = slot
                    cur["retry_count"] = attempt + 1
                    cur["due_at"] = float(retry_at)
                    cur["status"] = "pending"
                    self._save(brain, data)
                    return
                cur.pop("retry_of", None)
                cur.pop("retry_count", None)
                cur["last_slot"] = slot      # an incident retry reuses this firing's ledger key
                # Slots that passed while this firing waited or ran (issue 1480): they are skipped, as before, but now
                # counted on the reminder and logged, so "every minute" turning into every few minutes is visible.
                missed = missed_slots(cur, float(slot or 0), _now())
                if missed:
                    cur["missed_last"] = missed
                    cur["missed_total"] = int(cur.get("missed_total") or 0) + missed
                    cur["missed_at"] = _now()
                    print(f"[reminders] {cur.get('id')}: {missed} lần chạy bị lỡ vì lượt trước trễ/chạy lâu",
                          file=sys.stderr)
                if cron:
                    try:
                        cur["due_at"] = cron_util.cron_next(cron, _now(), VN_TZ())
                        cur["status"] = "pending"
                    except Exception as ce:
                        cur["status"] = "failed"
                        cur["error"] = (cur.get("error", "") + f" | cron lỗi: {ce}")[:400]
                elif rep > 0:
                    step = rep * 60.0
                    # From the firing's own slot, not a retry's time, so retries do not shift the cycle.
                    nxt = float(slot or cur.get("due_at") or _now())
                    while nxt <= _now():
                        nxt += step
                    cur["due_at"] = nxt
                    cur["status"] = "pending"
                else:
                    # A run that produced no answer (engine error, nothing returned, script exit
                    # code) is "failed" even when the warning about it was delivered fine. Only the
                    # delivery used to count, so a dead run showed "done" (field report, code 26).
                    cur["status"] = ("cancelled" if stopped
                                     else "done" if ok and not run_failed else "failed")
            self._save(brain, data)

    def _next_regular(self, rem: dict, now: float) -> float:
        """Next regular firing of a repeating reminder after `now` (0 for a one-shot one)."""
        cron = rem.get("cron")
        if cron:
            try:
                return float(cron_util.cron_next(cron, now, VN_TZ()))
            except Exception:
                return 0.0
        rep = int(rem.get("repeat_min") or 0)
        if rep > 0:
            step = rep * 60.0
            nxt = float(rem.get("retry_of") or rem.get("due_at") or now)
            while nxt <= now:
                nxt += step
            return nxt
        return 0.0

    def _retry_plan(self, rem: dict, err: str, attempt: int, job: str) -> tuple:
        """(retry_at, note) for a task run that failed with `err` and no answer.

        retry_at > 0 schedules the next attempt of the same firing. No retry when the error is not
        a network one, the retries are used up, the next regular firing comes first anyway, or an
        outside action of this firing has an unknown outcome (the ledger could not tell whether it
        went through; nobody is there to ask, so the owner checks). `note` explains that last case.
        """
        if rem.get("mode") != "task" or attempt >= len(RETRY_DELAYS_S) or not is_transient_error(err):
            return 0.0, ""
        try:
            unsure = once_ledger.unknowns(job)
        except Exception as e:
            print(f"[reminders] once ledger unreadable: {type(e).__name__}: {e}", file=sys.stderr)
            unsure = []
        if unsure:
            what = "; ".join(str(u.get("target") or u.get("tool") or "") for u in unsure)[:300]
            return 0.0, localefmt.chu(
                f"Không tự thử lại vì một thao tác ra ngoài có thể đã chạy ({what}). Kiểm tra rồi chạy lại bằng tay",
                f"Not retried automatically: an outside action may already have gone through ({what}). "
                "Check it, then run it again by hand")
        now = _now()
        at = now + RETRY_DELAYS_S[attempt]
        nxt = self._next_regular(rem, now)
        if nxt and nxt <= at + 60:
            return 0.0, ""       # the next scheduled run is about as soon: let it do the work
        return at, ""

    async def _run_script(self, brain: str, script: str):
        """Job không-LLM: chạy script CÓ SẴN trong Javis/scripts, trả (stdout, stderr, exit_code).
        exit_code=-1 nếu không chạy được (thiếu trình chạy / timeout / lỗi khởi tạo)."""
        try:
            rp = self._resolve_script(brain, script)
        except ValueError as e:
            return "", str(e), -1
        runner = list(_SCRIPT_RUNNERS.get(rp.suffix.lower(), []))
        if runner:
            found = winproc.which_cached(runner[0])   # cached: this runs on the event loop
            exe = found or runner[0]
            if not (found or Path(runner[0]).exists()):
                return "", localefmt.chu(f"thiếu trình chạy '{runner[0]}' cho {rp.suffix}",
                                         f"missing runner '{runner[0]}' for {rp.suffix}"), -1
            argv = [exe] + runner[1:] + [str(rp)]
        else:
            argv = [str(rp)]   # file thực thi có shebang (đã kiểm tra os.X_OK lúc tạo)
        env = dict(os.environ)
        env["JAVIS_BRAIN_ROOT"] = str(self.deps.brain_root(brain))
        import brain_wall                # a script of one brain is that brain's work, whoever scheduled it
        root = str(self.deps.brain_root(brain))
        plain = argv
        with brain_wall.coworker(root):
            argv = await asyncio.to_thread(brain_wall.command, argv, root, root)
        try:
            proc = await asyncio.create_subprocess_exec(
                *argv, cwd=self.deps.brain_root(brain), env=env,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                **winproc.kwargs_no_window())
        except Exception as e:
            return "", localefmt.chu(f"không chạy được script: {type(e).__name__}: {e}",
                                     f"could not run the script: {type(e).__name__}: {e}"), -1
        try:   # a scheduled script is background work: below the web server's CPU priority (cpu_yield.py)
            import cpu_yield
            cpu_yield.lower(proc.pid)
        except Exception:  # noqa: BLE001
            pass
        try:
            out_b, err_b = await asyncio.wait_for(proc.communicate(), timeout=SCRIPT_TIMEOUT_S)
        except asyncio.TimeoutError:
            try:
                proc.kill()
            except Exception:
                pass
            return "", localefmt.chu(f"script quá {SCRIPT_TIMEOUT_S}s → đã kill",
                                     f"script exceeded {SCRIPT_TIMEOUT_S}s → killed"), -1
        out = (out_b or b"").decode("utf-8", "replace")
        err = (err_b or b"").decode("utf-8", "replace")
        if proc.returncode:
            # Only the end of a long traceback, and last: the bell shows the last line. What may explain it, that the
            # script ran behind the wall between brains, comes first and is never cut.
            hint = brain_wall.script_hint(err or out, root) if argv != plain else ""
            err = (err.strip() or out.strip())[-SCRIPT_ERR_CAP:]
            err = f"{hint}\n\n{err}" if hint else err
        return out, err, (proc.returncode if proc.returncode is not None else -1)

    async def _send_run_images(self, brain: str, rem: dict, body: str, t0: float) -> int:
        """Send the pictures a `task` run made to the chat that asked, where the channel needs the file itself
        (#1285: a scheduled ads report drawn as an image reached Zalo as text only, the picture stayed in the brain).

        Only images the answer itself names and that were written during THIS run, so an old picture mentioned in
        passing is not sent again; at most RUN_IMAGES_MAX of them, each under RUN_IMAGE_MAX_BYTES. The web chat shows
        the embedded image already and `send_file` answers "no file channel" for it. A failed image never fails the
        reminder: the text has gone out, the reason goes to the log. Returns how many were sent."""
        try:
            root = str(self.deps.brain_root(brain))
            files = channel_context.collect_turn_files(body or "", [], t0, cwd=root, vault_root=root)
        except Exception as e:  # noqa: BLE001
            print(f"[reminders] collecting run images failed: {type(e).__name__}: {e}", file=sys.stderr)
            return 0
        sent = 0
        for f in files:
            path = str((f.get("path") if isinstance(f, dict) else f) or "")
            if sent >= RUN_IMAGES_MAX or Path(path).suffix.lower() not in RUN_IMAGE_EXTS:
                continue
            try:
                if Path(path).stat().st_size > RUN_IMAGE_MAX_BYTES:
                    continue
                res = await self.deps.send_file(rem.get("chat_id", ""), path, brain)
                if isinstance(res, tuple) and res and res[0]:
                    sent += 1
                elif isinstance(res, tuple) and len(res) > 1 and res[1] not in ("no file channel", "no Telegram chat"):
                    print(f"[reminders] image {Path(path).name} not sent: {res[1]}", file=sys.stderr)
            except Exception as e:  # noqa: BLE001
                print(f"[reminders] image {Path(path).name} not sent: {type(e).__name__}: {e}", file=sys.stderr)
        return sent

    async def _prefetch(self, brain: str, text: str, mq: str, job: str) -> str:
        """Replay the recipe of a recurring job (job_recipes.py). Returns the block to add to the prompt, "" when
        there is no usable recipe today or any step failed (the run then goes the normal way, recorded afresh)."""
        try:
            root = self.deps.brain_root(brain)
            job_recipes.begin(job)
            steps = job_recipes.plan(await asyncio.to_thread(job_recipes.load, root, job), text, mq)
            if not steps:
                return ""
            import mcp_hub
            job_recipes.pause(job)
            results, reason = None, "failed"
            try:
                _tools, route = await mcp_hub.discover_all(mq, vault_root=root)
                results, reason = await asyncio.wait_for(job_recipes.replay(steps, route), timeout=PREFETCH_TIMEOUT_S)
            except Exception as e:  # noqa: BLE001 - any trouble: run the normal way
                print(f"[recipes] replay failed for {job_recipes.base_job(job)}: {type(e).__name__}: {e}",
                      file=sys.stderr)
            await asyncio.to_thread(job_recipes.replay_done, root, job, bool(results), reason, steps)
            return job_recipes.prompt_block(results) if results else ""
        except Exception as e:  # noqa: BLE001 - a recipe is an optimisation, never a reason to fail the job
            print(f"[recipes] prefetch skipped: {type(e).__name__}: {e}", file=sys.stderr)
            return ""

    async def _agent_model(self, brain: str, agent: str) -> Optional[dict]:
        """{provider, model, reasoning} of the assistant a reminder runs as, None to keep the background model."""
        if not (agent and self.deps.agent_job_spec and self.deps.aux_swap_spec):
            return None
        try:
            # Worker thread: it reads the assistant's file, like build_agent_prompt (2026-11-09).
            spec = await asyncio.to_thread(self.deps.agent_job_spec, brain, agent)
        except Exception as e:  # noqa: BLE001 - the job still runs, on the background model
            print(f"[reminders] assistant '{agent}' model unreadable, background model: {type(e).__name__}: {e}",
                  file=sys.stderr)
            return None
        return spec if isinstance(spec, dict) and spec.get("provider") else None

    async def _run_task(self, brain: str, text: str, muc_quyen: str = "", previous: str = "",
                        late_s: float = 0.0, intro: str = "", agent: str = ""):
        """mode 'task': tới giờ chạy engine làm việc user đã hẹn. Trả (kết_quả, lỗi).

        Mức quyền quyết định nó được chạm tới đâu, khớp với ba mức của loop:
          suggest - chỉ đọc (đọc file, đọc kết nối trong trang Ứng dụng của Javis), không ghi gì. Connector gắn
                    vào tài khoản Claude (mcp__claude_ai_*) chỉ dùng được ở Toàn quyền (issue 2061, 2026-12-02)
          auto    - thêm quyền ghi file trong vault, hub vẫn chặn nhóm tool nguy hiểm
          full    - toàn quyền: mọi tool, mọi MCP đã đấu, gồm cả nhóm hành động ra ngoài
        """
        if turn_context.current() is None:
            # A webhook event (and any other caller with no turn of its own) runs as a background job, never as the
            # owner's chat: owner-only tools such as the Mine tab tell the two apart by the turn (29/11/2026).
            _turn = turn_context.make("background")
            _turn["brain"] = str(brain or "")   # E4a: usage lines name the brain the work ran in
            install_ping.poke("activity")   # a turn begins: real activity for the daily install count
            tok = turn_context.bind(_turn)
            try:
                return await self._run_task(brain, text, muc_quyen, previous, late_s, intro, agent)
            finally:
                turn_context.reset(tok)
        mq = str(muc_quyen or "").strip().lower()
        if mq not in VALID_MUC_QUYEN:
            mq = MUC_QUYEN_MAC_DINH
        account_cli = (account_background.engine_for_turn(self.deps.brain_root(brain), mq, "reminder")
                       if account_background.turn_account() else None)
        if account_cli is not None:
            agent = ""     # C7: an account's reminder runs as the account, never as one of the owner's assistants
        sysprompt = None
        as_agent = False
        if agent and self.deps.build_agent_prompt:
            # a reminder made in a partner chat does its job as that assistant (role, file body, memory,
            # owner rules). The assistant deleted since -> plain Javis, so the job still runs.
            try:
                # Worker thread, like build_system_prompt below (2026-11-09).
                sysprompt = await asyncio.to_thread(self.deps.build_agent_prompt, brain, agent)
                as_agent = True
            except Exception as e:
                print(f"[reminders] assistant '{agent}' unavailable, running as Javis: {type(e).__name__}: {e}",
                      file=sys.stderr)
                sysprompt = None
        if sysprompt is None and account_cli is None:
            try:
                # 2026-11-09: built on a worker thread. It reads every skill, agent and plugin of the brain; on the event loop it
                # froze the whole server for 2 to 5 s on the owner's VPS (GET /health/loop).
                sysprompt = await asyncio.to_thread(self.deps.build_system_prompt, brain)
            except Exception:
                sysprompt = ""
        if account_cli is not None:
            # C7: the account's confined lane (hub tools only, its model, its connection levels), at this level.
            cli = account_cli
        elif mq == "full":
            # TOÀN QUYỀN: không allowlist → mọi tool + mọi MCP đã đấu (mirror nhánh full của
            # loop). Đây là mức DUY NHẤT làm được việc user hẹn kiểu "tới giờ thì gửi/đăng/đặt":
            # nhóm tool hành động ra ngoài bị hub xếp loại nguy hiểm nên hai mức dưới không
            # những gọi không được mà còn KHÔNG NHÌN THẤY nó.
            cli = claude_engine(system_prompt=sysprompt, cwd=self.deps.brain_root(brain),
                                tag=_engine_tag(), allowed_tools=None)
            if self.deps.apply_mcp:
                try:
                    # brain BẮT BUỘC ở nhánh ungated: plugin in-process nạp ở đây và cần biết
                    # vault nào, thiếu thì nó rơi về brain mặc định.
                    self.deps.apply_mcp(cli, mode="full", brain=brain)
                except TypeError:
                    self.deps.apply_mcp(cli)
        else:
            # allowlist = file tools + pattern MCP. Bash/Web/Task KHÔNG có trong list → tự bị
            # chặn (mirror nhánh suggest/auto của loop).
            base = self.deps.safe_tools if mq == "auto" else self.deps.readonly_tools
            tools = list(base)
            if self.deps.mcp_allow_patterns:
                try:
                    tools += list(self.deps.mcp_allow_patterns() or [])
                except Exception:
                    pass
            cli = claude_engine(system_prompt=sysprompt, cwd=self.deps.brain_root(brain),
                                tag=_engine_tag(), allowed_tools=tools)
            if self.deps.apply_mcp:
                try:
                    self.deps.apply_mcp(cli, mode=mq, brain=brain)   # hub ENFORCE theo mức
                except TypeError:
                    self.deps.apply_mcp(cli)
            else:
                mcpf = _empty_mcp_file()
                if mcpf:
                    cli.mcp_config = mcpf
                    cli.mcp_strict = True
        spec = await self._agent_model(brain, agent) if as_agent else None
        if account_cli is not None:
            pass
        elif spec:
            # The assistant's own model at its own effort first, then the usage order's fallbacks at their own settings.
            cli = self.deps.aux_swap_spec(cli, mq, "reminder", spec)
        else:
            cli = aux_engine.apply(self.deps, cli, mode=mq, tag="reminder")
        # Trần chung cho fork nền (mặc định không giới hạn từ 2026-11-07, env JAVIS_BG_MAX_WALL_S). Số cứng 300s cũ
        # từng giết việc lịch thật đang chạy dở - xem doc tại aux_engine.bg_max_wall_s.
        cli.max_wall_s = aux_engine.bg_max_wall_s()
        if not cli.is_available():
            return "", localefmt.chu("Claude CLI chưa cài", "Claude CLI is not installed")
        limits = {
            "suggest": ("Permission level of this scheduled job: READ ONLY. You may read real data through MCP "
                        "and read files; do NOT write files and do NOT act outside. Anything that needs an "
                        "action, describe it for the owner to do."),
            "auto": ("Permission level of this scheduled job: MAY WRITE FILES. Read real data through MCP and "
                     "write draft files in the vault, but do NOT create orders, spend money, run ads, publish "
                     "posts or send messages outside."),
            # No "be careful" speech: the owner was warned when creating it and chose this level. Say the one thing the
            # model cannot infer: nobody sits next to this run, so asking back is asking into the void.
            "full": ("Permission level of this scheduled job: FULL. The owner granted it, so do the job with the "
                     "connected tools, outside actions included. Nobody is there to approve or answer a question "
                     "at this step: if you can do it, do it and report what you did; if you cannot, say plainly "
                     "it was not done and why. Never ask back and wait."),
        }[mq]
        # Owner, 2026-11-19 (bell redesign): the bell reads the headline this run writes, and a run that repeats and
        # found nothing new stays out of the chat (`[SILENT]`, same rule as script jobs).
        recurring = bool(_RECIPE_JOB.get())
        silent = ("\n\nThis job repeats. If its task is to watch or check for something and this run found "
                  "nothing new and nothing that needs the owner, answer only [SILENT]. A job whose task is to "
                  "send a report always reports.") if recurring else ""
        if _told_to_stay_quiet(text):
            silent += ("\n\nWhen the job says to stay silent and that is the case now, answer exactly [SILENT]: never an "
                       "empty answer, and no other flag.")
        # `intro` (0.198.0): another caller of this runner, such as a webhook, says what woke it.
        prompt = (
            (intro or "SCHEDULED JOB - the time the owner set has come.")
            + " Do the work below, then WRITE a SHORT answer like a chat message to the owner "
            "(in the language the job is written in, no tables, no long dashes). Report what came out, "
            "not what you are about to do. "
            + limits + silent + "\n\n" + notice_text.PROMPT + "\n\n"
            "Job:\n" + text
            + task_context_note(previous, late_s)
        )
        recipe_job = _RECIPE_JOB.get()
        if recipe_job and account_cli is None:
            prompt += await self._prefetch(brain, text, mq, recipe_job)
        out, err = "", ""
        try:
            async for ev in cli.query(prompt):
                if ev["type"] == "final":
                    out = ev.get("content", "") or out
                elif ev["type"] == "error":
                    err = ev.get("content", "") or err
        except Exception as e:
            err = f"{type(e).__name__}: {e}"
        if as_agent and out and self.deps.finish_agent_run:
            try:
                out = self.deps.finish_agent_run(brain, agent, text, out)
            except Exception as e:
                print(f"[reminders] assistant run log failed: {type(e).__name__}: {e}", file=sys.stderr)
        return out, err

    # ── router ──
    def _make_router(self) -> APIRouter:
        router = APIRouter()

        @router.get("/reminders")
        def reminders_list(brain: str = Query("brain")):
            rems = sorted(self._load(brain).get("reminders", []),
                          key=lambda r: float(r.get("due_at", 0)))
            tz = VN_TZ()            # once for the whole request, not once per reminder
            pending = [self._view(r, tz) for r in rems if r.get("status") == "pending"]
            paused = [self._view(r, tz) for r in rems if r.get("status") == "paused"]
            # Cut to the 30 that are returned BEFORE rendering: the store keeps hundreds of finished reminders.
            history = [self._view(r, tz) for r in [r for r in rems if r.get("status") not in LIVE_STATUSES][-30:]]
            ready, why = self.notify_status()
            return {"pending": pending, "paused": paused, "history": history,
                    "counts": {"pending": len(pending)},
                    "notify": {"ok": ready, "error": why}}

        @router.post("/reminders")
        async def reminders_add(payload: dict = Body(None)):
            """Tạo nhắc hẹn / job. Agent gọi bằng curl JSON từ localhost (miễn đăng nhập qua
            _AUTH_LOCAL_EXACT). Body: {"text", (một trong) "delay_min"|"at"|"due_at"|"cron",
            ["chat_id","mode"(notify|task|script),"script","repeat_min","label","brain"]}."""
            p = payload or {}
            brain = str(p.get("brain") or "brain")
            # Body thiếu 'brain' → rơi Brain Default. Sau khi recipe curl (channel_context) và tool
            # javis_schedule đều gắn brain, thiếu brain là BẤT THƯỜNG (model quên) → log để soi chứ
            # KHÔNG chặn (giữ tương thích caller cũ/thủ công cố ý dùng default). Đây từng là bug câm
            # "chat brain khác nhưng nhắc hẹn vẫn vào default".
            if not str(p.get("brain") or "").strip():
                print(f"[reminders] POST thiếu 'brain' → Brain Default (created_by="
                      f"{p.get('created_by') or 'user'}, text={str(p.get('text'))[:40]!r})", file=sys.stderr)
            try:
                async with self._io:
                    rem = self._create(
                        brain, p.get("text"),
                        delay_min=p.get("delay_min"), at=p.get("at"), due_at=p.get("due_at"),
                        cron=p.get("cron"), script=p.get("script", ""),
                        chat_id=p.get("chat_id", ""), mode=p.get("mode", "notify"),
                        repeat_min=p.get("repeat_min", 0), label=p.get("label", ""),
                        created_by=str(p.get("created_by") or "user"),
                        allow_no_channel=bool(p.get("allow_no_channel") or False),
                        muc_quyen=p.get("muc_quyen"),
                        remember_last=_truthy(p.get("remember_last")),
                        speak=_truthy(p.get("speak")),
                        call=_truthy(p.get("call")),
                        bot_id=str(p.get("bot_id") or ""),
                        bot_chat=str(p.get("bot_chat") or ""),
                        agent=str(p.get("agent") or ""),
                        origin_chat=p.get("origin_chat") or "",
                    )
            except NotifyNotReady as e:
                # can_force: chỗ gọi (dashboard/chat) hỏi lại người dùng rồi tạo tiếp với
                # allow_no_channel=true. KHÔNG tự bỏ qua hộ - thiếu kênh là điều người dùng cần biết.
                return {"ok": False, "error": str(e), "need": "telegram", "can_force": True}
            except ValueError as e:
                return {"ok": False, "error": str(e)}
            except Exception as e:
                return {"ok": False, "error": f"{type(e).__name__}: {e}"}
            return {"ok": True, "id": rem["id"], "mode": rem["mode"],
                    "due_at": rem["due_at"], "due_human": _fmt_vn(rem["due_at"]),
                    "cron": rem["cron"], "repeat_min": rem["repeat_min"],
                    "muc_quyen": rem.get("muc_quyen"),
                    "remember_last": rem.get("remember_last", False),
                    "speak": rem.get("speak", False),
                    "call": rem.get("call", False),
                    "next_runs": next_runs(rem["cron"]) if rem["cron"] else [],
                    # Kèm lời đọc để chỗ gọi (chat) nhắc lại lịch bằng tiếng Việt, khỏi bắt user
                    # tự dịch "0 7 * * *".
                    "cron_human": cron_util.describe_cron(rem["cron"]) if rem["cron"] else ""}

        @router.get("/reminders/scripts")
        def reminders_scripts(brain: str = Query("brain")):
            """Liệt kê script chạy được (job không-LLM) đặt trong <brain>/Javis/scripts.
            Tự tạo thư mục nếu chưa có để user biết chỗ bỏ file vào."""
            d = self._scripts_dir(brain)
            try:
                d.mkdir(parents=True, exist_ok=True)
            except Exception:
                pass
            out = []
            try:
                for f in sorted(d.iterdir()):
                    if f.is_file() and (f.suffix.lower() in _SCRIPT_RUNNERS or os.access(f, os.X_OK)):
                        out.append({"name": f.name, "size": f.stat().st_size,
                                    "runner": f.suffix.lower().lstrip(".") or "exec"})
            except Exception:
                pass
            return {"dir": str(d), "scripts": out}

        @router.post("/reminders/cancel")
        async def reminders_cancel(id: str = Form(...), brain: str = Form("brain")):
            async with self._io:
                hit = self.cancel(brain, id)
            return {"ok": hit, "error": ("" if hit else "not found")}

        @router.post("/reminders/update")
        async def reminders_update(id: str = Form(...), brain: str = Form("brain"),
                                   text: str = Form(None), label: str = Form(None),
                                   mode: str = Form(None), chat_id: str = Form(None),
                                   cron: str = Form(None), at: str = Form(None),
                                   delay_min: str = Form(None), due_at: str = Form(None),
                                   muc_quyen: str = Form(None), remember_last: str = Form(None),
                                   speak: str = Form(None), call: str = Form(None),
                                   agent: str = Form(None)):
            """Sửa nhắc/lịch đang chờ (trang Việc định kỳ: nút Sửa). Bỏ trống trường nào thì giữ
            nguyên trường đó; truyền cron HOẶC at/delay_min/due_at để đổi thời điểm."""
            async with self._io:
                return self.update(brain, id, text=text, label=label, mode=mode, chat_id=chat_id,
                                   cron=cron, at=at, delay_min=delay_min, due_at=due_at,
                                   muc_quyen=muc_quyen, remember_last=remember_last, speak=speak, call=call,
                                   agent=agent)

        @router.post("/reminders/pause")
        async def reminders_pause(id: str = Form(...), brain: str = Form("brain"), paused: str = Form("1")):
            """Pause (paused=1) or resume (paused=0) a live reminder (Tasks page switch)."""
            async with self._io:
                return self.pause(brain, id, _truthy(paused))

        @router.post("/reminders/skip")
        async def reminders_skip(id: str = Form(...), brain: str = Form("brain")):
            """Skip the next run of a repeating reminder (Tasks page menu)."""
            async with self._io:
                return self.skip(brain, id)

        @router.post("/reminders/run-now")
        async def reminders_run_now(id: str = Form(...), brain: str = Form("brain")):
            """Run a reminder now, outside its schedule (Tasks page run button)."""
            return await self.run_now(brain, id)

        @router.post("/reminders/stop")
        async def reminders_stop(id: str = Form(...)):
            """Stop the run of one reminder that is going now (Tasks page stop button)."""
            return self.stop(id)

        @router.post("/reminders/delete")
        async def reminders_delete(id: str = Form(...), brain: str = Form("brain")):
            """Xoá HẲN một mục (khác /reminders/cancel: cancel giữ lại trong lịch sử)."""
            async with self._io:
                hit = self.delete(brain, id)
            return {"ok": hit, "error": ("" if hit else "not found")}

        @router.post("/reminders/move")
        async def reminders_move(id: str = Form(...), from_brain: str = Form(...),
                                 to_brain: str = Form(...)):
            async with self._io:
                return self.move(from_brain, to_brain, id)

        @router.post("/reminders/clear")
        async def reminders_clear(brain: str = Form("brain")):
            """Dọn lịch sử (giữ lại các nhắc đang chờ)."""
            async with self._io:
                data = self._load(brain)
                data["reminders"] = [r for r in data.get("reminders", [])
                                     if r.get("status") in LIVE_STATUSES]
                self._save(brain, data)
            return {"ok": True}

        return router


def _truthy(v) -> bool:
    """Form fields arrive as strings ("true", "1", "on"); JSON as booleans."""
    if isinstance(v, bool):
        return v
    return str(v or "").strip().lower() in ("1", "true", "yes", "on")


def next_runs(cron: str, count: int = NEXT_RUNS_SHOWN, after: Optional[float] = None, tz=None) -> list:
    """The next `count` firings of a cron schedule as [{"at", "human"}], so a person confirms a
    schedule by its dates instead of decoding "0 9 1 * *". Empty on a bad expression.
    `tz`: a timezone the caller already looked up (see `_fmt_vn`); looked up once here otherwise."""
    out = []
    t = _now() if after is None else float(after)
    try:
        tz = tz or VN_TZ()
        for _ in range(max(0, int(count))):
            t = cron_util.cron_next(cron, t, tz)
            out.append({"at": t, "human": _fmt_vn(t, tz)})
    except Exception:
        return []
    return out


def task_context_note(previous: str, late_s: float) -> str:
    """Extra context appended to a task-mode prompt: the previous run's report (when the reminder
    remembers it) and a line saying this run fired late. Prompt text, so Vietnamese (see
    docs/dev/them-mot-ngon-ngu.md)."""
    parts = []
    if late_s >= LATE_NOTE_AFTER_S:
        mins = int(late_s // 60)
        parts.append(f"Lưu ý: lần chạy này TRỄ khoảng {mins} phút so với giờ hẹn (máy chủ tắt hoặc "
                     "đang bận). Nếu việc phụ thuộc giờ giấc thì tính theo thời điểm hiện tại.")
    if previous:
        parts.append("Kết quả LẦN CHẠY TRƯỚC của chính việc này (để biết đã báo gì, chỉ báo cái "
                     "mới hoặc cái thay đổi, đừng lặp lại y nguyên):\n<<<\n"
                     + previous.replace(">>>", "> > >") + "\n>>>")
    return ("\n\n" + "\n\n".join(parts)) if parts else ""


def register(app, deps: RemindersDeps) -> RemindersFeature:
    feat = RemindersFeature(deps)
    app.include_router(feat.router)
    return feat
