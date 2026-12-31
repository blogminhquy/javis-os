"""Plugin bundled: tool javis_schedule - tạo/liệt kê/huỷ việc định kỳ + nhắc hẹn từ chat.

Trước tool này, chat muốn tạo việc định kỳ phải TỰ GÕ YAML frontmatter vào Javis/loops/<slug>.md,
hoặc shell ra curl POST /reminders (reminders.py:17 mô tả đúng đường đó). Tool này gói cả hai kho
lại sau MỘT tool duy nhất, tự route đúng chỗ theo bản chất lịch:

    - Lịch LẶP + BỀN ("120m", "mỗi 2 tiếng", "2h", "90 phút") -> ghi thẳng file
      <vault_root>/Javis/loops/<slug>.md. Loop VỐN LÀ 1 file .md (self_improve.py) - scheduler
      nền tự đọc thư mục, không cần gọi API nào. KHÔNG dùng POST /loops vì route đó cần đăng
      nhập, plugin (chạy in-process từ mọi engine, kể cả localhost không có session) gọi không
      tới (main.py không liệt /loops vào _AUTH_LOCAL_EXACT).
    - Lịch giờ CỐ ĐỊNH lặp lại (cron 5 trường "0 7 * * *", macro "@daily"...) hoặc MỘT LẦN
      ("30 phút nữa", "8h30", ngày giờ đầy đủ) -> gọi HTTP POST /reminders trên 127.0.0.1 (đường
      này CỐ Ý miễn đăng nhập cho localhost - main.py:70 _AUTH_LOCAL_EXACT).

An toàn (BẮT BUỘC, không nhận tham số để đổi):
    - Loop tạo qua chat LUÔN enabled: false (người dùng bật ở trang Việc) và mặc định mode: full
      (chủ repo bỏ luật "không giao tự động tiền/đơn/đăng bài/nhắn khách" ngày 2026-09-10).
      Muốn nhẹ hơn thì truyền muc_quyen=auto|suggest, áp cho cả loop lẫn nhắc hẹn.
    - ctx.vault_root RỖNG -> báo lỗi rõ, TUYỆT ĐỐI không âm thầm rơi về Brain Default (đây chính
      là bug Task 1 vừa vá ở image_gen/_plugins_server - đừng tái tạo).
    - Trùng slug (đã có việc lặp cùng tên) -> báo lỗi, KHÔNG ghi đè: self_improve.py lấy định
      danh loop theo TÊN FILE, đẻ bản ascii song song thì bản gốc vẫn chạy -> thành 2 loop.
    - op=list PHẢI nhìn CẢ HAI kho (loops + reminders) - nhìn thiếu 1 kho thì model sẽ báo "không
      có việc nào" trong khi việc nằm ở kho kia.
"""
from __future__ import annotations

import asyncio
import os
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import httpx
import json
import yaml

# Múi giờ đọc từ cấu hình; rơi về UTC+7 khi plugin chạy ngoài tiến trình server.
def _tz():
    try:
        import localefmt
        return localefmt.tz()
    except Exception:
        return timezone(timedelta(hours=7))

# Frontmatter loop: ---\n<yaml>\n---\n<body> (khớp _FM_RE của self_improve.py)
_FM_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", re.DOTALL)

# Đơn vị chu kỳ/thời lượng chấp nhận, đã bỏ dấu tiếng Việt -> hệ số quy đổi ra PHÚT. Thứ tự
# trong _UNIT_ALT CÓ Ý NGHĨA: chuỗi dài/cụ thể hơn phải đứng TRƯỚC chuỗi ngắn là tiền tố của nó
# (vd "phut" trước "p", "hour" trước "h", "minute"/"min" trước "m") - regex alternation của
# Python khớp theo THỨ TỰ xuất hiện, không phải khớp dài nhất. "ngay"/"tuan"/"thang" không phải
# tiền tố của token nào khác nên chèn ở đâu cũng an toàn.
_UNIT_MINUTES = {
    "phut": 1, "minute": 1, "min": 1, "p": 1, "m": 1,
    "tieng": 60, "hour": 60, "gio": 60, "h": 60,
    "ngay": 1440, "tuan": 10080, "thang": 43200,
}
_UNIT_ALT = "phut|tieng|gio|hour|ngay|tuan|thang|minute|min|p|h|m"
# Đơn vị đứng MỘT MÌNH không kèm số ("mỗi ngày", "mỗi tuần", "mỗi tháng") -> ngầm định số lượng 1.
_BARE_UNIT_RE = re.compile(rf"\b({_UNIT_ALT})\b")

_CRON_TOKEN_RE = re.compile(r"^[\dA-Za-z*/,\-]+$")
# Chu kỳ THUẦN dạng "<số><đơn vị>" (không khoảng trắng, không chữ thừa) - vd "120m", "2h", "90phut".
_INTERVAL_FULL_RE = re.compile(rf"^\d+(?:[.,]\d+)?(?:{_UNIT_ALT})$")
# Tìm số + đơn vị BẤT KỲ ĐÂU trong chuỗi (cho phép có tiền tố "mỗi", khoảng trắng giữa số/đơn vị).
_INTERVAL_SEARCH_RE = re.compile(rf"(\d+(?:[.,]\d+)?)\s*({_UNIT_ALT})")
# Mốc TƯƠNG ĐỐI kiểu "<số><đơn vị>[nữa|tới|sau]" (hậu tố tuỳ chọn) - dùng khi tạo nhắc một lần.
_RELATIVE_DELAY_RE = re.compile(rf"^(\d+(?:[.,]\d+)?)({_UNIT_ALT})(?:nua|toi|sau)?$")

# Mốc GIỜ CỐ ĐỊNH kiểu "7h", "7h30", "07:00" - dùng để dò lịch "mỗi sáng 7h" cần LẶP HẰNG NGÀY
# ở đúng 1 giờ trong ngày (cron), khác hẳn "mỗi 7 tiếng" (duration thuần, lặp theo khoảng cách).
_CLOCK_RE = re.compile(r"\b(\d{1,2})[h:](\d{2})?\b")
_DAYPART_WORDS = ("sang", "trua", "chieu", "toi")


def _port() -> int:
    try:
        return int(os.getenv("JAVIS_PORT", "7777"))
    except (TypeError, ValueError):
        return 7777


def _today() -> str:
    return datetime.now(_tz()).strftime("%Y-%m-%d")


def _strip_diacritics(s: str) -> str:
    """Bỏ dấu tiếng Việt + hạ chữ thường (khớp cách _ascii_slug của self_improve.py làm)."""
    s = (s or "").lower().replace("đ", "d")
    s = unicodedata.normalize("NFD", s)
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def _slugify_vn(name: str) -> str:
    """Tên tiếng Việt bất kỳ -> slug ascii an toàn cho tên file. Rỗng -> 'viec'."""
    t = _strip_diacritics(name)
    t = re.sub(r"[^a-z0-9]+", "-", t)
    t = t.strip("-")
    return t or "viec"


def _is_cron(schedule: str) -> bool:
    """Cron 5 trường (phút giờ ngày tháng thứ) hoặc macro '@daily'... (cron_util.py)."""
    s = (schedule or "").strip()
    if not s:
        return False
    if s.startswith("@"):
        return True
    parts = s.split()
    return len(parts) == 5 and all(_CRON_TOKEN_RE.match(p) for p in parts)


def _daily_cron(schedule: str) -> Optional[str]:
    """Dò lịch dạng MỐC GIỜ CỐ ĐỊNH lặp HẰNG NGÀY ('mỗi sáng 7h', 'mỗi ngày lúc 8h', '7h sáng
    hằng ngày') -> cron 5 trường 'M H * * *'. Trả None nếu KHÔNG phải dạng này (vd 'mỗi 7 tiếng'
    hay 'mỗi 2 tiếng' - duration thuần lặp theo KHOẢNG CÁCH, không có tín hiệu mốc-giờ-trong-ngày).

    Phân biệt bằng 2 tín hiệu PHẢI CÓ CẢ HAI: (a) chuỗi có ý LẶP HẰNG NGÀY - từ "mỗi" + một
    buổi trong ngày (sáng/trưa/chiều/tối) hoặc từ "ngày", hoặc cụm "hằng ngày"; VÀ (b) có một
    mốc giờ đồng hồ (7h, 7h30, 07:00) trong chuỗi. Thiếu 1 trong 2 -> None, để chỗ gọi tự rơi về
    nhánh cũ (duration/relative-delay) - KHÔNG đoán bừa."""
    norm = _strip_diacritics(schedule or "")
    has_moi = bool(re.search(r"\bmoi\b", norm))
    has_hang_ngay = "hang ngay" in norm
    if not (has_moi or has_hang_ngay):
        return None
    has_daypart = any(re.search(rf"\b{w}\b", norm) for w in _DAYPART_WORDS)
    has_ngay = bool(re.search(r"\bngay\b", norm))
    if not (has_daypart or has_ngay):
        return None   # "mỗi 7h"/"mỗi 2 tiếng" - không có tín hiệu HẰNG NGÀY, để nguyên là duration
    m = _CLOCK_RE.search(norm)
    if not m:
        return None   # có ý lặp hằng ngày nhưng KHÔNG có mốc giờ cụ thể ("mỗi sáng") -> chưa đủ để làm cron
    hour = int(m.group(1))
    minute = int(m.group(2)) if m.group(2) else 0
    if re.search(r"\b(chieu|toi)\b", norm) and hour < 12:
        hour += 12   # "7h tối"/"7h chiều" nói theo giờ 12h -> quy về giờ 24h
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return f"{minute} {hour} * * *"


def _route_kind(schedule: str, notify_only: bool = False) -> str:
    """Phân loại 1 chuỗi lịch: 'loop' (lặp + bền, ghi file) hay 'reminder' (kho nhắc hẹn có sẵn).

    notify_only=True luôn ép về reminder (chỉ muốn nhắc 1 lần, dù chuỗi trông giống chu kỳ)."""
    if notify_only:
        return "reminder"
    s = (schedule or "").strip()
    if _is_cron(s):
        return "reminder"          # cron đã có sẵn kho reminders lo, không cần ghi loop
    if _daily_cron(s):
        return "reminder"          # mốc giờ cố định lặp hằng ngày ("mỗi sáng 7h") -> cron ở kho reminders
    norm = _strip_diacritics(s)
    if re.search(r"\bmoi\b", norm):
        return "loop"               # "mỗi 2 tiếng" - từ "mỗi" tự thân đã là dấu hiệu LẶP ĐỊNH KỲ
    compact = norm.replace(" ", "")
    if _INTERVAL_FULL_RE.fullmatch(compact):
        return "loop"               # chu kỳ thuần "120m"/"2h"/"90phut" - không lẫn chữ thừa
    return "reminder"                # còn lại: mốc một lần ("30 phút nữa", "8h30", ISO...)


def _interval_min(schedule: str) -> Optional[int]:
    """Rút số phút từ 1 chuỗi chu kỳ ('120m'->120, '2 tiếng'/'2h'->120, 'mỗi ngày'->1440,
    'mỗi tuần'->10080, 'mỗi tháng'->43200 - đơn vị đứng một mình không kèm số thì ngầm định
    số lượng 1). Tối thiểu 5 phút (khớp trần cứng self_improve.py:257).

    Trả None khi KHÔNG rút được đơn vị/số nào rõ ràng (lịch mơ hồ, vd 'mỗi sáng' không kèm giờ
    hay đơn vị). Nơi gọi BẮT BUỘC coi None là lỗi cần hỏi lại model - TUYỆT ĐỐI không tự rơi về
    một số phút mặc định: chạy nhầm mỗi 5 phút là đốt tiền + spam Telegram thật (fail loudly)."""
    norm = _strip_diacritics(schedule)
    m = _INTERVAL_SEARCH_RE.search(norm)
    if m:
        try:
            num = float(m.group(1).replace(",", "."))
        except ValueError:
            return None
        factor = _UNIT_MINUTES.get(m.group(2), 1)
        return max(5, int(round(num * factor)))
    bare = _BARE_UNIT_RE.search(norm)
    if bare:
        return max(5, _UNIT_MINUTES.get(bare.group(1), 1))
    return None


def _yaml_scalar(s: str) -> str:
    """Trích dẫn 1 giá trị chuỗi thành scalar YAML AN TOÀN TUYỆT ĐỐI, dùng cho MỌI giá trị chuỗi
    do người/model nhập (tên việc, owner_chat...). KHÔNG liệt kê ký tự chỉ-thị cần escape (đó là
    trò đuổi bắt không bao giờ hết - bỏ sót 1 ký tự như '-' đầu chuỗi, '@', '*', '!', '%', '?',
    '|', '&', '>' là ghi ra frontmatter vỡ, yaml.safe_load ném ScannerError/ConstructorError, và
    self_improve.list_loops() nuốt lỗi bằng try/except nên loop CHẾT ÂM THẦM, biến mất khỏi tab
    Việc mà tool vẫn báo "đã tạo thành công").

    Thay vào đó LUÔN trả về chuỗi nháy kép kiểu JSON: YAML 1.2 là superset của JSON nên chuỗi
    nháy kép JSON LUÔN là scalar YAML hợp lệ trong mọi trường hợp, và json.dumps tự lo escape
    dấu ngoặc kép, dấu gạch chéo ngược, xuống dòng - không cần tự viết regex escape."""
    return json.dumps(str(s or ""), ensure_ascii=False)


def _loops_dir(vault_root: str) -> Path:
    return Path(vault_root) / "Javis" / "loops"


_LOOP_MODES = ("suggest", "auto", "full")
# 0.275.0 (customer report, codes 15 and 27; owner kept "full" as the default on 2026-10-22): the reply tells the
# model to say plainly what a full-level job may do, so a user who never opened the form still knows.
FULL_LEVEL_NOTE = (" Nói rõ với user bằng lời thường: việc này ở mức Toàn quyền, tới giờ sẽ tự sửa file, chạy lệnh và"
                   " thao tác ra ngoài (gửi tin, đăng bài, tạo đơn) mà không hỏi lại; muốn nhẹ hơn thì nói để đổi"
                   " sang mức chỉ ghi nháp (auto) hoặc chỉ đọc (suggest).")
_LOOP_MODE_MAC_DINH = "full"


def _create_loop_file(vault_root: str, name: str, prompt: str, schedule: str,
                      owner_chat: str = "", brain_name: str = "", mode: str = "", bot_id: str = "",
                      agent: str = "", origin_chat: str = "", account: tuple = ()) -> str:
    """Ghi 1 loop mới vào <vault_root>/Javis/loops/<slug>.md. enabled luôn false (người dùng bật
    ở trang Việc); mode mặc định full, hạ xuống auto/suggest khi model truyền. Trùng slug (việc đã có) -> báo lỗi rõ, KHÔNG
    ghi đè - self_improve.py lấy định danh loop theo TÊN FILE nên đẻ bản ascii song song sẽ để
    bản gốc vẫn chạy, thành 2 loop làm cùng 1 việc."""
    if not vault_root:
        return "ERROR: không xác định được brain đang làm việc"
    name = (name or "").strip() or "Việc mới"
    prompt = (prompt or "").strip()
    if not prompt:
        return "ERROR: thiếu 'prompt' - mỗi vòng loop cần biết làm gì (viết tự-đủ, không phụ thuộc chat)"
    slug = _slugify_vn(name)
    d = _loops_dir(vault_root)
    fp = d / f"{slug}.md"
    if fp.exists():
        return (f"ERROR: đã có việc tên '{name}' (Javis/loops/{slug}.md) - "
                 f"sửa nó thay vì tạo bản sao (vd đổi lịch/nội dung của file đó)")
    mode = str(mode or "").strip().lower() or _LOOP_MODE_MAC_DINH
    if mode not in _LOOP_MODES:
        mode = _LOOP_MODE_MAC_DINH
    interval = _interval_min(schedule)
    if interval is None:
        return (f"ERROR: không rõ chu kỳ '{schedule}' - nói rõ số + đơn vị (vd '120m', '2 tiếng', "
                 f"'mỗi ngày', 'mỗi tuần', 'mỗi tháng'), hoặc nếu là mốc giờ cố định thì dùng cron "
                 f"5 trường (vd '0 7 * * *' = 7h sáng mỗi ngày). TUYỆT ĐỐI không tự đoán 5 phút.")
    frontmatter = (
        "---\n"
        "type: loop\n"
        f"name: {_yaml_scalar(name)}\n"
        f"slug: {slug}\n"
        "enabled: false\n"
        f"mode: {mode}\n"
        # goal: custom - BẮT BUỘC, KHÔNG được để self_improve.py mặc định 'business' (đọc
        # self_improve.py:250,546). goal='business' bỏ qua HOÀN TOÀN loop["body"] (chỉ đọc số
        # liệu MCP), nên nếu thiếu dòng này, prompt user vừa gõ (thân file dưới đây) không bao
        # giờ được loop đọc tới - loop tạo ra "thành công" nhưng KHÔNG làm đúng việc user yêu cầu.
        "goal: custom\n"
        f"interval_min: {interval}\n"
        f"owner_chat: {_yaml_scalar((owner_chat or '').strip())}\n"
        + (f"origin_chat: {_yaml_scalar(origin_chat)}\n" if origin_chat else "")
        + (f"bot_id: {_yaml_scalar(bot_id)}\n" if bot_id else "")
        # made in a partner chat -> each round runs as that assistant (self_improve.py reads `agent`).
        + (f"agent: {_yaml_scalar(agent)}\n" if agent else "")
        # C7: made in the turn of an account that is not the owner: each round runs as that account (self_improve.py).
        + (f"account: {json.dumps({'id': account[0], 'since': float(account[1] or 0)})}\n" if account else "")
        + f"updated: {_today()}\n"
        "---\n"
        "\n"
        f"{prompt}\n"
    )
    try:
        d.mkdir(parents=True, exist_ok=True)
        tmp = fp.with_suffix(".md.tmp")
        tmp.write_text(frontmatter, encoding="utf-8")
        tmp.replace(fp)
    except Exception as e:
        return f"ERROR: ghi file loop lỗi: {type(e).__name__}: {e}"
    where = f" trong brain {brain_name}" if brain_name else ""
    ten_mode = {"full": "toàn quyền, tự thao tác ra ngoài", "auto": "chỉ ghi file nháp",
                "suggest": "chỉ đọc rồi đề xuất"}[mode]
    return (f"Đã tạo việc lặp '{name}'{where} (Javis/loops/{slug}.md), chạy mỗi {interval} phút, "
             f"mức quyền {mode} ({ten_mode}). Đang TẮT (enabled: false): người dùng vào tab Việc "
             f"trong dashboard bấm Bật thì nó mới chạy." + (FULL_LEVEL_NOTE if mode == "full" else ""))


def _list_loops(vault_root: str) -> list:
    """Đọc rút gọn mọi loop trong <vault_root>/Javis/loops. Không import self_improve.py (tránh
    kéo theo main.py) - tự đọc frontmatter tối giản, đủ để liệt kê cho model đọc lại."""
    out = []
    if not vault_root:
        return out
    d = _loops_dir(vault_root)
    if not d.is_dir():
        return out
    for fp in sorted(d.glob("*.md")):
        try:
            text = fp.read_text(encoding="utf-8")
        except Exception:
            continue
        m = _FM_RE.match(text)
        if not m:
            continue
        try:
            fm = yaml.safe_load(m.group(1)) or {}
        except Exception:
            fm = {}
        if not isinstance(fm, dict):
            fm = {}
        out.append({
            "id": fp.stem,
            "name": str(fm.get("name") or fp.stem),
            "enabled": bool(fm.get("enabled", False)),
            "mode": str(fm.get("mode", "full") or "full"),
            "interval_min": fm.get("interval_min", 0),
            "agent": str(fm.get("agent") or "").strip(),
            "owner_chat": str(fm.get("owner_chat") or "").strip(),
        })
    return out


# Words that hand a job back to Javis itself instead of an assistant. Javis Core's own file (agents/javis-core.md)
# counts too: a job with no assistant already runs as Javis Core.
_AGENT_BACK_TO_JAVIS = {"javis", "javis-core", "core", "none", "-"}
_AGENT_CLEAR = "-"        # reminders.AGENT_CLEAR, the value /reminders/update reads as "back to Javis"
# The slug shape both runners accept (reminders.agent_slug, self_improve._agent_slug). A file stem outside it would be
# stored and then dropped at run time, so the job would quietly run as Javis.
_AGENT_SLUG_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}")


def _agents_dir(vault_root: str) -> Path:
    """Where the brain keeps its assistants: flat agents/ at the root, else the old Javis/agents (main._agents_dir)."""
    root = Path(vault_root)
    new = root / "agents"
    if new.is_dir():
        return new
    old = root / "Javis" / "agents"
    return old if old.is_dir() else new


def _list_agents(vault_root: str) -> list:
    """[(slug, display name)] of every assistant file in the brain, Javis Core's own file left out."""
    d = _agents_dir(vault_root)
    out = []
    if not d.is_dir():
        return out
    for fp in sorted(d.glob("*.md")):
        if fp.stem == "javis-core" or not _AGENT_SLUG_RE.fullmatch(fp.stem) or ".." in fp.stem:
            continue
        name = ""
        try:
            m = _FM_RE.match(fp.read_text(encoding="utf-8"))
            fm = yaml.safe_load(m.group(1)) if m else {}
            if isinstance(fm, dict):
                name = str(fm.get("name") or "").strip()
        except Exception:
            pass
        out.append((fp.stem, name or fp.stem))
    return out


def _resolve_agent(vault_root: str, value: str, agents=None) -> tuple:
    """(slug, error) for op=update's `agent`. slug is _AGENT_CLEAR to give the job back to Javis. Takes a slug, or an
    assistant's display name when exactly one assistant carries it; two assistants with the same name are an error
    that lists both slugs, so the model asks instead of guessing."""
    raw = str(value or "").strip()
    if agents is None:
        agents = _list_agents(vault_root)
    slugs = {slug for slug, _ in agents}
    if raw in slugs:
        return raw, ""
    if raw.lower() in _AGENT_BACK_TO_JAVIS:
        return _AGENT_CLEAR, ""
    key = _strip_diacritics(raw).lower()
    by_slug = [slug for slug in slugs if slug.lower() == key]
    if len(by_slug) == 1:
        return by_slug[0], ""
    by_name = [slug for slug, name in agents if _strip_diacritics(name).lower() == key]
    if len(by_name) == 1:
        return by_name[0], ""
    known = ", ".join(f"{slug} ({name})" for slug, name in agents) or "none"
    if len(by_name) > 1:
        return "", (f"ERROR: {len(by_name)} assistants are named '{raw}': " + ", ".join(sorted(by_name))
                    + ". Ask the owner which one and pass its slug. Nothing was changed.")
    return "", (f"ERROR: no assistant '{raw}' in this brain. Assistants: {known}. Pass 'javis' to give the job back "
                "to Javis. Nothing was changed.")


def _cancel_loop_file(vault_root: str, slug: str) -> str:
    d = _loops_dir(vault_root)
    fp = d / f"{slug}.md"
    try:
        if fp.resolve().parent != d.resolve():
            return "ERROR: id không hợp lệ"
    except Exception:
        return "ERROR: id không hợp lệ"
    if not fp.is_file():
        return f"ERROR: không thấy việc lặp '{slug}' trong Javis/loops"
    try:
        fp.unlink()
    except Exception as e:
        return f"ERROR: xoá file lỗi: {type(e).__name__}: {e}"
    return f"Đã xoá việc lặp '{slug}'."


def _reminder_time_payload(schedule: str) -> dict:
    """Suy tham số thời gian cho POST /reminders từ 1 chuỗi lịch. Cron -> {'cron'}. Mốc giờ cố
    định lặp hằng ngày ('mỗi sáng 7h') -> {'cron'} suy từ _daily_cron. Mốc tương đối kiểu
    '<n> <đơn vị> [nữa|tới|sau]' -> {'delay_min'}. Còn lại (HH:MM, '8h30', ngày giờ đầy đủ) ->
    {'at': schedule nguyên văn}, để reminders.resolve_due tự hiểu (cùng định dạng nó vốn chấp
    nhận khi engine gọi curl trực tiếp)."""
    s = (schedule or "").strip()
    if _is_cron(s):
        return {"cron": s}
    cron = _daily_cron(s)
    if cron:
        return {"cron": cron}
    norm = _strip_diacritics(s).replace(" ", "")
    m = _RELATIVE_DELAY_RE.match(norm)
    if m:
        try:
            num = float(m.group(1).replace(",", "."))
        except ValueError:
            num = None
        if num is not None:
            factor = _UNIT_MINUTES.get(m.group(2), 1)
            return {"delay_min": num * factor}
    return {"at": s}


# C1 (bảo mật/ổn định server): 3 hàm gọi HTTP dưới đây BẮT BUỘC là async + httpx.AsyncClient.
# Handler plugin chạy TRÊN event loop chính của uvicorn (plugins_host._make_call gọi
# `res = handler(args, ctx)` rồi mới await - KHÔNG bọc asyncio.to_thread). httpx.post ĐỒNG BỘ ở
# đây gọi vào CHÍNH server đang chạy nó (127.0.0.1:_port()) -> khoá luôn event loop đang cần
# rảnh để tự trả lời request đó -> deadlock/ReadTimeout, treo TOÀN BỘ server (mọi user, mọi tool)
# cho tới khi hết timeout. Xem mẫu async đúng: system/plugins/meta-pages-graph/plugin.py `_get()`,
# system/plugins/image-chatgpt/plugin.py `_gen()`. test_javis_schedule.py có lưới hồi quy
# (inspect.iscoroutinefunction) chặn ai đó quay lại lối sync.
async def _post_reminder(payload: dict, brain_name: str = "") -> str:
    """Tạo 1 nhắc hẹn/job qua HTTP POST /reminders trên localhost (miễn đăng nhập -
    main.py:70 _AUTH_LOCAL_EXACT, đúng đường agent vốn gọi bằng curl - reminders.py:17)."""
    try:
        async with httpx.AsyncClient(timeout=10) as c:
            r = await c.post(f"http://127.0.0.1:{_port()}/reminders", json=payload)
        data = r.json()
    except Exception as e:
        return f"ERROR: gọi kho nhắc hẹn lỗi: {type(e).__name__}: {e}"
    if not data.get("ok"):
        if data.get("can_force"):
            # THIẾU ĐIỀU KIỆN, không phải lỗi cú pháp. Model TUYỆT ĐỐI không được tự vượt rào:
            # phải nói thiếu gì rồi để user quyết. Đây đúng cái khách phàn nàn - Javis dựng cron
            # "báo qua Telegram" trong khi Telegram còn chưa đấu, rồi im lặng không nói gì.
            return (f"ERROR: {data.get('error')}\n"
                    "→ BÁO LẠI CHO USER đúng thứ còn thiếu ở trên và HỎI: đấu Telegram trước, "
                    "hay vẫn tạo dù chưa ai nhận được báo? User đồng ý tạo tiếp thì gọi lại tool "
                    "với allow_no_channel=true. KHÔNG tự quyết hộ.")
        return f"ERROR: {data.get('error') or 'tạo nhắc hẹn thất bại'}"
    where = f" (brain {brain_name})" if brain_name else ""
    if data.get("cron"):
        lich = data.get("cron_human") or data["cron"]
        ra = (f"Đã đặt lịch lặp {lich} (cron {data['cron']}){where} (id {data.get('id')}), "
              f"lần chạy kế tiếp {data.get('due_human') or '?'}.")
        ra += _next_runs_line(data.get("next_runs"))
    else:
        ra = f"Đã đặt nhắc hẹn lúc {data.get('due_human') or '?'}{where} (id {data.get('id')})."
    mq = str(data.get("muc_quyen") or "").strip().lower()
    if data.get("mode") == "task" and mq:
        ten = {"full": "toàn quyền, tự thao tác ra ngoài", "auto": "chỉ ghi file nháp",
               "suggest": "chỉ đọc rồi báo lại"}.get(mq, mq)
        ra += f" Mức quyền {mq} ({ten})." + (FULL_LEVEL_NOTE if mq == "full" else "")
    if data.get("remember_last"):
        ra += " Mỗi lần chạy sẽ nhận lại kết quả lần trước."
    if data.get("speak"):
        ra += " Kết quả sẽ kèm tin thoại đọc thành tiếng."
    if data.get("call"):
        ra += (" Tới giờ Javis sẽ GỌI ĐẾN trên trang Javis đang mở: bấm Nghe là vào cuộc gọi và Javis đọc"
               " kết quả; không mở Javis thì kết quả vẫn tới như tin nhắn thường.")
    return ra


def _next_runs_line(runs) -> str:
    """Three upcoming dates, so the reply confirms the schedule in dates rather than cron syntax."""
    days = [str(r.get("human") or "") for r in (runs or []) if isinstance(r, dict) and r.get("human")]
    return (" Ba lần chạy tới: " + "; ".join(days) + ". Đọc lại các ngày này cho user xác nhận.") if days else ""


async def _get_reminders(vault_root: str) -> dict:
    try:
        async with httpx.AsyncClient(timeout=10) as c:
            r = await c.get(f"http://127.0.0.1:{_port()}/reminders", params={"brain": vault_root})
        d = r.json()
        return d if isinstance(d, dict) else {"pending": [], "history": []}
    except Exception as e:
        return {"pending": [], "history": [], "error": f"{type(e).__name__}: {e}"}


async def _cancel_reminder(vault_root: str, rid: str) -> str:
    try:
        async with httpx.AsyncClient(timeout=10) as c:
            r = await c.post(f"http://127.0.0.1:{_port()}/reminders/cancel",
                             data={"id": rid, "brain": vault_root})
        data = r.json()
    except Exception as e:
        return f"ERROR: huỷ nhắc hẹn lỗi: {type(e).__name__}: {e}"
    if data.get("ok"):
        return f"Đã huỷ nhắc hẹn {rid}."
    return f"ERROR: không huỷ được ({data.get('error') or 'không rõ lý do (có thể id sai/đã xong)'})."


def _turn_bot() -> str:
    """0.429.0: id of the dedicated chatbot answering this turn, or whose turn made the job that runs now (set by the host
    in turn_context, never by the model), "" on the owner's own turns or when the plugin runs outside the server."""
    try:
        import turn_context
        t = turn_context.current() or {}
    except Exception:
        return ""
    return str(t.get("bot_id") or t.get("by_bot") or "").strip()


def _bot_fields() -> dict:
    """`bot_id` and `bot_chat` of the job created in a chatbot's turn, {} on every other turn. Set by the host."""
    bot = _turn_bot()
    if not bot:
        return {}
    import turn_context
    return {"bot_id": bot, "bot_chat": str((turn_context.current() or {}).get("chat_id") or "").strip()}


def _turn_origin(vault_root: str) -> tuple:
    """(chat, assistant) of the turn creating the job, read from what the host set, never from the model.

    `chat` is `web:<session id>` on a dashboard turn, so the result goes back to the chat that asked. A partner chat
    never sees the channel block that teaches the model this id, and the job used to land in Javis Core, success and
    failure alike. With no turn at all (an engine that cannot carry it yet), the running-turn ledger names the chat
    when exactly one chat of this brain is running and no background work runs there (same rule as javis_task,
    0.64.49; owner 27/11/2026: an order flow's reminder landed in an unrelated chat that happened to be running).
    Any other turn (Kanban, a chatbot, Telegram) keeps what the model passed. `assistant` is the slug of the Partners-page assistant of that
    chat, "" elsewhere: the job then runs as that assistant and the Tasks page files it under it."""
    try:
        import turn_context
        t = turn_context.current()
    except Exception:
        t = None
    if t:
        chat = ""
        if t.get("kenh") == "dashboard" and str(t.get("session_id") or "").strip():
            chat = "web:" + str(t["session_id"]).strip()
        elif str(t.get("job_chat") or "").startswith("web:"):
            # A report handoff applies only to that job. Child jobs still belong to the origin.
            chat = t["job_chat"]
            if chat.startswith("web:agent-dm:"):
                origin = str(t.get("origin_chat") or "")
                chat = origin if origin.startswith("web:") else ""
        return chat, str(t.get("assistant") or "").strip()
    try:
        import luot_dang_chay
        return luot_dang_chay.doan_chat_id(vault_root) or "", ""
    except Exception:
        return "", ""


def _receipt_origin(chat: str) -> str:
    """Only a dashboard request gets a chat receipt, even if a worker reports to a dashboard."""
    try:
        import turn_context
        turn = turn_context.current()
    except ImportError:
        turn = None
    if turn and turn.get("kenh") != "dashboard":
        return "background"
    return chat or "background"


def _script_time_payload(schedule: str):
    """Time fields of a SCRIPT job (issue 1563): a plain interval ('1m', 'mỗi 5 phút', '2h') repeats with `repeat_min`,
    with no 5-minute floor (a script runs no model, so a one-minute watch is cheap); a cron or a daily time is a cron;
    anything else fires once. Returns (payload, error)."""
    if _route_kind(schedule) == "loop":
        norm = _strip_diacritics(schedule)
        m = _INTERVAL_SEARCH_RE.search(norm)
        if m:
            try:
                n = float(m.group(1).replace(",", ".")) * _UNIT_MINUTES.get(m.group(2), 1)
            except ValueError:
                n = 0
        else:
            bare = _BARE_UNIT_RE.search(norm)
            n = _UNIT_MINUTES.get(bare.group(1), 1) if bare else 0
        if n <= 0:
            return None, f"ERROR: cannot read the interval '{schedule}' for a script job. Examples: '1m', '5 minutes', '2h'."
        n = max(1, int(round(n)))
        # The store needs a first time too: one interval from now, then every `n` minutes.
        return {"repeat_min": n, "delay_min": n}, ""
    return _reminder_time_payload(schedule), ""


async def _create_script_job(vault_root: str, args: dict, name: str, script: str, schedule: str) -> str:
    """A job that runs a script from Javis/scripts on schedule, no model involved (issue 1563: before, the model had to
    call POST /reminders by hand). The server checks the file name (only a file in Javis/scripts, no path) on create."""
    time_payload, err = _script_time_payload(schedule)
    if err:
        return err
    origin, assistant = _turn_origin(vault_root)
    payload = {"text": str(args.get("prompt") or "").strip(), "label": name, "mode": "script", "script": script,
               "brain": vault_root, "chat_id": str(args.get("chat_id") or args.get("owner_chat") or origin).strip(),
               "origin_chat": _receipt_origin(origin), "agent": assistant, "bot_id": _turn_bot(),
               "created_by": "javis_schedule"}
    payload.update(time_payload)
    return await _post_reminder(payload, brain_name=Path(vault_root).name)


async def _do_create(vault_root: str, args: dict) -> str:
    name = str(args.get("name") or "").strip()
    prompt = str(args.get("prompt") or "").strip()
    schedule = str(args.get("schedule") or "").strip()
    script = str(args.get("script") or "").strip()
    if script:
        if not name or not schedule:
            return "ERROR: a script job needs 'name', 'script' (a file name in Javis/scripts) and 'schedule'."
        return await _create_script_job(vault_root, args, name, script, schedule)
    if not name or not prompt or not schedule:
        return "ERROR: cần đủ 'name', 'prompt' và 'schedule' để tạo việc."
    notify_only = bool(args.get("notify_only") or False)
    chat_id = str(args.get("chat_id") or args.get("owner_chat") or "").strip()
    origin_chat, assistant = _turn_origin(vault_root)
    auto_chat = not chat_id and bool(origin_chat)
    if auto_chat:
        chat_id = origin_chat
    brain_name = Path(vault_root).name   # tên brain phiên → nói cho user biết việc rơi vào đâu
    kind = _route_kind(schedule, notify_only)
    if kind == "loop":
        ra = _create_loop_file(vault_root, name=name, prompt=prompt, schedule=schedule,
                               owner_chat=chat_id, brain_name=brain_name, origin_chat=_receipt_origin(origin_chat),
                               mode=str(args.get("muc_quyen") or ""), bot_id=_turn_bot(), agent=assistant)
        return ra + _origin_note(ra, chat_id if auto_chat else "", assistant)
    # I2: notify_only=True nghĩa là CHỈ nhắc bằng lời (mode "notify" - reminders.py:342 "⏰ Nhắc
    # anh: ..."), KHÔNG dựng nguyên engine Claude + MCP để "làm hộ" (mode "task" - reminders.py:
    # 418 _run_task, tốn tới max_wall_s=300). Trước đây hard-code "task" nên notify_only vô nghĩa -
    # mọi nhắc đều chạy LLM dù model chỉ được yêu cầu NHẮC.
    payload = {"text": prompt, "label": name, "mode": ("notify" if notify_only else "task"),
               "brain": vault_root, "chat_id": chat_id, "created_by": "javis_schedule",
               "origin_chat": _receipt_origin(origin_chat),
               "allow_no_channel": bool(args.get("allow_no_channel") or False)}
    # Bỏ trống thì máy chủ tự đặt mặc định; chỉ gửi khi model có ý hạ/nâng mức rõ ràng.
    if str(args.get("muc_quyen") or "").strip():
        payload["muc_quyen"] = str(args["muc_quyen"]).strip().lower()
    if args.get("remember_last") and not notify_only:
        payload["remember_last"] = True
    if args.get("speak"):
        payload["speak"] = True
    if args.get("call"):
        payload["call"] = True
    payload.update(_bot_fields())
    if assistant:
        payload["agent"] = assistant
    payload.update(_reminder_time_payload(schedule))
    ra = await _post_reminder(payload, brain_name=brain_name)
    return ra + _origin_note(ra, chat_id if auto_chat else "", assistant)


def _origin_note(result: str, auto_chat: str, assistant: str) -> str:
    """One closing line on a created job: who gets the result when the tool picked the chat itself, and which assistant
    runs it. Nothing after an error."""
    if str(result or "").startswith("ERROR"):
        return ""
    out = ""
    if auto_chat:
        out += f" Kết quả báo về khung chat đang hỏi ({auto_chat})."
    if assistant:
        out += f" Tới giờ việc chạy bằng vai trợ lý '{assistant}' (prompt, bộ nhớ và luật của trợ lý đó)."
    return out


async def _update_reminder(vault_root: str, rid: str, fields: dict) -> str:
    try:
        async with httpx.AsyncClient(timeout=10) as c:
            r = await c.post(f"http://127.0.0.1:{_port()}/reminders/update",
                             data=dict({"id": rid, "brain": vault_root}, **fields))
        data = r.json()
    except Exception as e:
        return f"ERROR: sửa lịch lỗi: {type(e).__name__}: {e}"
    if not data.get("ok"):
        return f"ERROR: {data.get('error') or 'không sửa được'}"
    rem = data.get("reminder") or {}
    when = rem.get("cron_human") or rem.get("cron") or ""
    return (f"Đã sửa lịch {rid}" + (f" thành '{when}'" if when else "")
            + f", lần chạy kế tiếp {rem.get('due_human') or '?'}."
            + _next_runs_line(rem.get("next_runs")) + _agent_note(fields.get("agent"), str(rem.get("mode") or "")))


def _update_loop_file(vault_root: str, slug: str, fields: dict) -> str:
    """Sửa loop bằng cách ghi lại frontmatter. Chỉ nhận name/prompt/schedule - enabled/mode đổi
    trên dashboard, nơi người dùng nhìn thấy cả danh sách loop."""
    fp = _loops_dir(vault_root) / f"{slug}.md"
    try:
        if fp.resolve().parent != _loops_dir(vault_root).resolve() or not fp.is_file():
            return f"ERROR: không thấy việc lặp '{slug}'"
        text = fp.read_text(encoding="utf-8")
    except Exception as e:
        return f"ERROR: đọc file loop lỗi: {type(e).__name__}: {e}"
    m = _FM_RE.match(text)
    if not m:
        return f"ERROR: file loop '{slug}' không có frontmatter hợp lệ"
    try:
        fm = yaml.safe_load(m.group(1)) or {}
    except Exception as e:
        return f"ERROR: frontmatter lỗi: {e}"
    if not isinstance(fm, dict):
        return "ERROR: frontmatter lỗi"
    body = m.group(2)
    if fields.get("name"):
        fm["name"] = str(fields["name"])
    if fields.get("prompt"):
        body = str(fields["prompt"]).strip() + "\n"
    if fields.get("owner_chat"):
        fm["owner_chat"] = fields["owner_chat"]
    if fields.get("agent"):
        if fields["agent"] == _AGENT_CLEAR:
            fm.pop("agent", None)
        else:
            fm["agent"] = str(fields["agent"])
    if fields.get("schedule"):
        interval = _interval_min(str(fields["schedule"]))
        if interval is None:
            return (f"ERROR: không rõ chu kỳ '{fields['schedule']}' - nói rõ số + đơn vị "
                    f"(vd '120m', '2 tiếng', 'mỗi ngày')")
        fm["interval_min"] = interval
    fm["updated"] = _today()
    lines = ["---"]
    for k, v in fm.items():
        lines.append(f"{k}: " + (_yaml_scalar(v) if isinstance(v, str) else json.dumps(v)))
    lines += ["---", "", body.strip(), ""]
    try:
        tmp = fp.with_suffix(".md.tmp")
        tmp.write_text("\n".join(lines), encoding="utf-8")
        tmp.replace(fp)
    except Exception as e:
        return f"ERROR: ghi file loop lỗi: {type(e).__name__}: {e}"
    return (f"Đã sửa việc lặp '{fm.get('name') or slug}' (mỗi {fm.get('interval_min')} phút). "
            f"Trạng thái bật/tắt giữ nguyên." + _agent_note(fields.get("agent")))


def _agent_note(agent, mode: str = "") -> str:
    """Closing line of an update that changed who runs the job. `mode` is the reminder's kind: a plain notify or a
    script job runs no model, so the assistant only files it on the Tasks page."""
    if not agent:
        return ""
    if agent == _AGENT_CLEAR:
        return " From the next run the job runs as Javis itself, under no assistant."
    if mode in ("notify", "script"):
        return (f" The job is now filed under assistant '{agent}' on the Tasks page. It runs no model, so nothing "
                "else changes; results go to the same recipient as before.")
    return (f" From the next run the job runs as assistant '{agent}' (its prompt, memory and rules); results go to "
            "the same recipient as before.")


async def _do_update(vault_root: str, args: dict) -> str:
    rid = str(args.get("id") or "").strip()
    if not rid:
        return "ERROR: cần 'id' để sửa (lấy từ op=list)."
    fields = {}
    if str(args.get("name") or "").strip():
        fields["name"] = str(args["name"]).strip()
    if str(args.get("prompt") or "").strip():
        fields["prompt"] = str(args["prompt"]).strip()
    if str(args.get("schedule") or "").strip():
        fields["schedule"] = str(args["schedule"]).strip()
    if isinstance(args.get("remember_last"), bool):
        fields["remember_last"] = args["remember_last"]
    if str(args.get("agent") or "").strip():
        # Hand the job to another assistant (or back to Javis). Checked against the brain's assistant files first, so
        # a typo never leaves a job pointing at nobody (it would quietly run as Javis).
        agent, err = _resolve_agent(vault_root, str(args["agent"]))
        if err:
            return err
        fields["agent"] = agent
    call = args.get("call") if isinstance(args.get("call"), bool) else None
    # Issue 1482: muc_quyen, chat_id and speak are in the schema for every op, but update used to drop them and still
    # answer "Đã sửa", so the model told the owner a level had changed when it had not. They now reach the reminder
    # store; a field this kind of job cannot take is an error and nothing changes.
    level = str(args.get("muc_quyen") or "").strip().lower()
    if level and level not in ("suggest", "auto", "full"):
        return f"ERROR: invalid muc_quyen '{level}' (use suggest, auto or full). Nothing was changed."
    chat = str(args.get("chat_id") or "").strip()
    speak = args.get("speak") if isinstance(args.get("speak"), bool) else None
    if args.get("notify_agent") and chat and (_loops_dir(vault_root) / f"{rid}.md").is_file():
        fields["owner_chat"] = chat
        chat = ""
    reminder_only = [k for k, v in (("muc_quyen", level), ("chat_id", chat), ("speak", speak), ("call", call))
                     if v not in (None, "")]
    if not fields and not reminder_only:
        return ("ERROR: nothing to change - pass at least one of name / prompt / schedule / agent / remember_last / "
                "muc_quyen / chat_id / speak / call.")
    if (_loops_dir(vault_root) / f"{rid}.md").is_file():
        not_for_loop = reminder_only + (["remember_last"] if "remember_last" in fields else [])
        if not_for_loop:
            return ("ERROR: a loop takes only name / prompt / schedule / agent here; " + ", ".join(not_for_loop)
                    + " of a loop is changed on the Tasks page. Nothing was changed.")
        return _update_loop_file(vault_root, rid, fields)
    # Kho nhắc hẹn: đổi lịch thì dịch chuỗi lịch sang tham số thời gian như lúc tạo.
    payload = {}
    if "name" in fields:
        payload["label"] = fields["name"]
    if "prompt" in fields:
        payload["text"] = fields["prompt"]
    if "schedule" in fields:
        payload.update(_reminder_time_payload(fields["schedule"]))
    if "remember_last" in fields:
        payload["remember_last"] = "true" if fields["remember_last"] else "false"
    if call is not None:
        payload["call"] = "true" if call else "false"
    if level:
        payload["muc_quyen"] = level
    if chat:
        payload["chat_id"] = chat
    if speak is not None:
        payload["speak"] = "true" if speak else "false"
    if "agent" in fields:
        payload["agent"] = fields["agent"]
    return await _update_reminder(vault_root, rid, payload)


def _recipient_note(chat):
    parts = str(chat or "").split(":", 3)
    return f", reports to {parts[2]}" if len(parts) == 4 and parts[:2] == ["web", "agent-dm"] else ""


def _customer_chat():
    """(bot id, chat id) of a customer bot's turn below Full access, None for every other turn."""
    try:
        import bot_paths
        import turn_context
    except ImportError:     # outside the server (tests of the plugin alone)
        return None
    if not bot_paths.limited_turn():
        return None
    return _turn_bot(), str((turn_context.current() or {}).get("chat_id") or "").strip()


async def _list_for_customer(vault_root: str, bot: str, chat: str) -> str:
    """op=list in a customer's chat: the reminders this bot set for this very chat. The owner's jobs and the reminders
    of other customers are not named."""
    rem = await _get_reminders(vault_root)
    mine = [r for r in rem.get("pending") or []
            if chat and str(r.get("bot_id") or "") == bot and str(r.get("bot_chat") or r.get("chat_id") or "") == chat]
    if not mine:
        return "No reminder is set for this chat."
    return "Reminders set for this chat:\n" + "\n".join(
        f"- {r.get('label') or r.get('text')} - {r.get('due_human')}" for r in mine)


async def _do_list(vault_root: str) -> str:
    customer = _customer_chat()
    if customer:
        return await _list_for_customer(vault_root, *customer)
    lines = []
    loops = _list_loops(vault_root)
    if loops:
        lines.append("Việc LẶP (Javis/loops):")
        for lp in loops:
            trang = "bật" if lp["enabled"] else "tắt"
            lines.append(f"- [{lp['id']}] {lp['name']} - mỗi {lp['interval_min']} phút, "
                         f"đang {trang}, mode {lp['mode']}"
                         + (f", assistant {lp['agent']}" if lp.get("agent") else ", runs as Javis")
                         + _recipient_note(lp.get("owner_chat")))
    rem = await _get_reminders(vault_root)
    pending = rem.get("pending") or []
    if pending:
        lines.append("Nhắc hẹn / lịch (kho reminders):")
        for r in pending:
            # Nói lịch bằng LỜI ("7:00 mỗi ngày") kèm biểu thức thô - model kể lại cho user thì
            # user hiểu ngay, không phải tự dịch "0 7 * * *".
            extra = (f" (lặp {r.get('cron_human') or r.get('cron')} - cron {r.get('cron')})"
                     if r.get("cron") else "")
            if r.get("mode") == "script" and r.get("script"):
                extra += f" (script {r.get('script')})"
            extra += f", assistant {r.get('agent')}" if r.get("agent") else ", runs as Javis"
            extra += _recipient_note(r.get("chat_id"))
            if int(r.get("missed_total") or 0):
                # issue 1480: runs skipped because an earlier one was late or long
                extra += f" - {int(r.get('missed_total'))} runs skipped because an earlier run was late"
            lines.append(f"- [{r.get('id')}] {r.get('label') or r.get('text')} - "
                         f"kế tiếp {r.get('due_human')}{extra}")
    if rem.get("error"):
        lines.append(f"(không đọc được kho nhắc hẹn: {rem['error']})")
    if not lines:
        return "Chưa có việc định kỳ hay nhắc hẹn nào (cả kho loop lẫn kho reminders đều trống)."
    return "\n".join(lines)


async def _do_cancel(vault_root: str, args: dict) -> str:
    rid = str(args.get("id") or "").strip()
    if not rid:
        return "ERROR: cần 'id' để huỷ (lấy từ kết quả op=list)."
    if (_loops_dir(vault_root) / f"{rid}.md").is_file():
        return _cancel_loop_file(vault_root, rid)
    return await _cancel_reminder(vault_root, rid)


async def _agent_notice(vault_root, op, args, recipient):
    if op not in ("create", "update", "notify") or not recipient:
        return "ERROR: notify_agent needs an assistant name or slug and op=notify, create or update."
    if args.get("chat_id") or args.get("owner_chat") or args.get("agent"):
        return "ERROR: use notify_agent alone for the recipient. Change the job's runner separately."
    if op == "update" and (not args.get("id") or set(args) - {"op", "id", "notify_agent"}):
        return "ERROR: use only id and notify_agent to redirect an existing schedule."
    message = str(args.get("prompt") or "").strip()
    if op == "notify" and (not message or args.get("schedule") or args.get("script") or args.get("id")):
        return "ERROR: op=notify sends prompt now. Use create or update for a schedule."
    agents = _list_agents(vault_root)
    slug, err = _resolve_agent(vault_root, recipient, agents)
    if err or slug == _AGENT_CLEAR:
        return err or "ERROR: name a private assistant in this brain."
    try:
        import agent_notices
        display = dict(agents).get(slug, "")
        if _resolve_agent(vault_root, display, agents)[0] != slug:
            display = ""
        address = await agent_notices.address(vault_root, slug, display, update=op == "update", names=agents)
        if op == "notify":
            await agent_notices.send(vault_root, address, message)
            return f"Đã gửi thông báo vào chat riêng của '{slug}'."
    except Exception as exc:
        return f"ERROR: cannot notify assistant '{slug}': {exc}"
    handler = _do_create if op == "create" else _do_update
    result = await handler(vault_root, dict(args, chat_id=address))
    if result.startswith("ERROR"):
        return result
    return result + f" Kết quả gửi tới chat riêng của '{slug}'."


def _account_loop_note() -> str:
    return " The loop is under Tasks in the account's own menu, where the account switches it on."


async def _account_schedule(op: str, args: dict, vault_root: str, who: str) -> str:
    """C7 (Javis Business v4, 2026-12-20): javis_schedule in the turn of an account that is not the owner.

    Reminders at background level "reminder" or more, loops at level "loop" in the account's own Sub Brain only
    (account_background.create_refusal). Every item records the account; its result goes to the chat it was made from
    (the host's, never one the model names). No script job, no assistant, no voice or call, no notify_agent. It lists
    and cancels only its own items; changing one is cancelling it and making a new one."""
    import account_background
    import identity
    if who == identity.NO_ACCOUNT:
        return "ERROR: this turn belongs to no account."
    if op == "list":
        mine = await asyncio.to_thread(account_background.own_in_brain, who, vault_root)
        lines = []
        for lp in mine["loops"]:
            lines.append(f"- loop [{lp['id']}] {lp['title']} - every {lp['interval_min']} min, "
                         + ("on" if lp["enabled"] else "off") + f", mode {lp['mode']}"
                         + (f" ({lp['paused_reason']})" if lp.get("paused_reason") else ""))
        for r in mine["reminders"]:
            lines.append(f"- reminder [{r['id']}] {r['title']} - next {r.get('due_human') or '?'}"
                         + (f" (repeats {r['cron_human']})" if r.get("cron_human") else "")
                         + (f", paused: {r['paused_reason']}" if r.get("paused_reason") else
                            (", paused" if r.get("status") == "paused" else "")))
        return "\n".join(lines) if lines else "You have no reminders or loops in this brain."
    if op == "cancel":
        rid = str(args.get("id") or "").strip()
        if not rid:
            return "ERROR: 'id' is required (from op=list)."
        kind = "loop" if (_loops_dir(vault_root) / f"{rid}.md").is_file() else "reminder"
        res = await account_background.cancel(who, kind, vault_root, rid)
        if not res.get("ok"):
            return f"ERROR: you have no item '{rid}' here. Use op=list."
        return f"Cancelled {kind} '{rid}'."
    if op != "create":
        return "ERROR: an account can create, list and cancel here. To change an item, cancel it and create a new one."
    for k in ("script", "agent", "notify_agent"):
        if str(args.get(k) or "").strip():
            return f"ERROR: an account cannot use '{k}'. Nothing was created."
    if args.get("speak") or args.get("call"):
        return "ERROR: an account cannot use speak or call. Nothing was created."
    name = str(args.get("name") or "").strip()
    prompt = str(args.get("prompt") or "").strip()
    schedule = str(args.get("schedule") or "").strip()
    if not name or not prompt or not schedule:
        return "ERROR: 'name', 'prompt' and 'schedule' are required."
    chat, _sid = account_background.origin_chat()
    if not chat:
        return "ERROR: no chat to report the result to, so nothing was created."
    notify_only = bool(args.get("notify_only") or False)
    kind = _route_kind(schedule, notify_only)
    async with account_background.create_lock(who):     # the cap check and the write, one at a time per account
        return await _account_create(args, vault_root, who, kind, name, prompt, schedule, chat, notify_only)


async def _account_create(args, vault_root, who, kind, name, prompt, schedule, chat, notify_only) -> str:
    """The write of an account's op=create (C7), under its create lock (`_account_schedule`)."""
    import account_background
    why = await asyncio.to_thread(account_background.create_refusal, who, kind, vault_root)
    if why:
        return "ERROR: " + why
    if kind == "loop":
        why = account_background.repeat_refusal(interval_min=_interval_min(schedule) or 0)
        if why:
            return "ERROR: " + why
        out = _create_loop_file(vault_root, name=name, prompt=prompt, schedule=schedule, owner_chat=chat,
                                brain_name=Path(vault_root).name, mode=str(args.get("muc_quyen") or ""),
                                origin_chat=chat, account=(who, account_background.since(who)))
        return out if out.startswith("ERROR") else out + _account_loop_note()
    view = await account_background.create_reminder(
        who, vault_root, prompt, label=name, mode="notify" if notify_only else "task", chat_id=chat,
        job_level=str(args.get("muc_quyen") or "").strip().lower(), remember_last=bool(args.get("remember_last")),
        time_fields=_reminder_time_payload(schedule))
    if view.get("error"):
        return f"ERROR: {view['error']}"
    when = view.get("cron_human") or view.get("due_human") or "?"
    out = f"Reminder set (id {view.get('id')}): {when}"
    if view.get("cron"):
        out += f", next run {view.get('due_human') or '?'}." + _next_runs_line(view.get("next_runs"))
    else:
        out += "."
    if view.get("mode") == "task":
        out += f" Level {view.get('muc_quyen')}."
    return out + " The result comes back to this chat. It is listed under Tasks in the account's own menu."


async def javis_schedule(args: dict, cctx) -> str:
    args = args or {}
    vault_root = getattr(cctx, "vault_root", None)
    # An toàn CỨNG: đây chính là bug Task 1 vừa vá ở nơi khác (image_gen._resolve_vault rơi về
    # Brain Default khi vault_root rỗng, lưu nhầm brain suốt mà không ai biết). Không tái tạo.
    if not vault_root:
        return "ERROR: không xác định được brain đang làm việc"
    op = str(args.get("op") or "create").strip().lower()
    try:
        import account_background
        who = account_background.turn_account()
    except ImportError:
        who = ""
    if who:
        return await _account_schedule(op, args, vault_root, who)
    recipient = str(args.get("notify_agent") or "").strip()
    if "notify_agent" in args or op == "notify":
        return await _agent_notice(vault_root, op, args, recipient)
    if any(str(args.get(k) or "").strip().startswith("web:agent-dm:") for k in ("chat_id", "owner_chat")):
        return "ERROR: use notify_agent to select a private assistant."
    if op == "create":
        return await _do_create(vault_root, args)
    if op == "list":
        return await _do_list(vault_root)
    if op == "update":
        return await _do_update(vault_root, args)
    if op == "cancel":
        return await _do_cancel(vault_root, args)
    return f"ERROR: op không hợp lệ: {op!r} (dùng create|list|update|cancel|notify)"


def register(ctx) -> None:
    ctx.register_tool(
        name="javis_schedule",
        description=(
            "Tạo/liệt kê/sửa/huỷ việc chạy ĐỊNH KỲ hoặc NHẮC HẸN ngay từ chat - thay vì tự gõ YAML "
            "vào Javis/loops hay tự curl POST /reminders. GỌI khi user nói kiểu: 'tạo cho tôi "
            "việc mỗi 2 tiếng quét đơn' (op=create, schedule='120m' hoặc 'mỗi 2 tiếng'), '7h "
            "sáng nào cũng nhắc tôi doanh thu' (schedule='0 7 * * *'), '30 phút nữa nhắc tôi "
            "gọi khách' (schedule='30 phút nữa'), 'còn việc gì đang chạy không' (op=list), hoặc "
            "'đổi giờ việc đó sang 8h' (op=update, id lấy từ op=list, schedule='0 8 * * *'), hoặc "
            "'huỷ việc quét đơn đi' (op=cancel, id lấy từ op=list trước). "
            "Chỉ khi chủ yêu cầu báo cho trợ lý khác, dùng notify_agent với tên hoặc slug. "
            "op=notify gửi ngay nội dung prompt vào chat riêng, không giao việc hay tạo lịch. "
            "op=create hoặc update kèm notify_agent chuyển nơi nhận kết quả, giữ nguyên trợ lý chạy. "
            "To hand existing jobs to another assistant ('let the sales assistant run these jobs'): op=update with id and agent, "
            "one call per job. "
            "ĐỦ ĐIỀU KIỆN MỚI TẠO: trước khi op=create, tự hỏi việc này tới giờ chạy có ĐỦ thứ "
            "cần không (nguồn dữ liệu đã đấu chưa, kênh báo kết quả đã có chưa). Thiếu thì NÓI "
            "THẲNG thiếu gì và hỏi user, KHÔNG tạo trước rồi im lặng để nó chạy thất bại mỗi ngày. "
            "CHỈ GỌI khi user ra lệnh rõ ràng với lịch tự động của Javis; KHÔNG gọi chỉ vì câu có "
            "'đặt lịch', booking, tư vấn 1-1, cuộc hẹn, hoặc đang bàn về sản phẩm/UX/marketing. "
            "Trong các trường hợp đó phải trả lời hội thoại bình thường, không op=list/create/cancel. "
            "Tool TỰ CHỌN kho: lịch "
            "LẶP+BỀN ('120m'/'2h'/'mỗi X tiếng'/'90 phút') ghi file Javis/loops/<slug>.md (sửa "
            "được trong Obsidian, mặc định TẮT + chỉ-gợi-ý, phải vào tab Việc bật tay); lịch giờ "
            "cố định lặp lại (cron 5 trường '0 7 * * *', macro '@daily') hoặc một lần ('30 phút "
            "nữa', '8h30', '2026-07-20 09:00') vào kho nhắc hẹn có sẵn."
        ),
        handler=javis_schedule,
        min_mode="safe",
        schema={
            "type": "object",
            "properties": {
                "op": {"type": "string", "enum": ["create", "list", "update", "cancel", "notify"],
                       "description": ("create = tạo việc mới (cần name/prompt/schedule); "
                                       "list = liệt kê MỌI việc đang có, cả loop lẫn nhắc hẹn; "
                                       "update = sửa việc đã có theo id (truyền name/prompt/"
                                       "schedule/agent - trường nào không truyền thì giữ nguyên); "
                                       "cancel = huỷ 1 việc theo id (lấy từ op=list).")},
                "name": {"type": "string",
                         "description": "Tên ngắn của việc, vd 'Quét đơn mỗi 2 tiếng' (op=create)."},
                "prompt": {"type": "string",
                           "description": ("Nội dung cần làm mỗi lần chạy/nhắc (op=create) - viết "
                                           "TỰ ĐỦ, không phụ thuộc ngữ cảnh chat hiện tại vì sẽ "
                                           "chạy lúc không ai hỏi.")},
                "schedule": {"type": "string",
                             "description": ("Lịch (op=create). Lặp+bền: '120m' (mỗi 120 phút), "
                                             "'2h', 'mỗi 2 tiếng', '90 phút'. Cố định lặp lại: "
                                             "cron 5 trường '0 7 * * *', macro '@daily'. Một lần: "
                                             "'30 phút nữa', '8h30' (qua giờ hôm nay -> tự sang "
                                             "mai), hoặc đủ ngày giờ '2026-07-20 09:00'.")},
                "script": {"type": "string",
                           "description": ("op=create: a script FILE NAME in Javis/scripts (e.g. 'check_shop.py'; "
                                           ".py/.sh/.ps1/.js/.bat). With it the job runs that script on schedule "
                                           "and no model at all (cheap, fits a check every minute); 'prompt' is "
                                           "optional; an interval like '1m' is fine, no 5-minute floor.")},
                "notify_only": {"type": "boolean",
                                 "description": ("true = CHỈ nhắc bằng lời, MỘT LẦN (kho reminders, dù "
                                                 "schedule trông giống chu kỳ lặp): tới giờ dán nguyên văn "
                                                 "prompt vào chat người đặt, KHÔNG chạy model hay tool nào "
                                                 "(không gửi Zalo, không đọc MCP). Việc cần LÀM gì đó lúc "
                                                 "tới giờ thì để false. Mặc định false.")},
                "muc_quyen": {"type": "string", "enum": ["suggest", "auto", "full"],
                              "description": ("Quyền của việc lúc chạy, áp cho cả loop lẫn nhắc "
                                              "hẹn. 'full' (mặc định) = dùng được mọi công cụ đã "
                                              "đấu, gồm cả hành động ra ngoài (gửi tin, đăng bài, "
                                              "tạo đơn, thanh toán). 'auto' = đọc + ghi file, "
                                              "không hành động ra ngoài. 'suggest' = chỉ đọc rồi "
                                              "báo lại. Chỉ hạ mức khi user muốn vậy.")},
                "speak": {"type": "boolean",
                          "description": "true = tới giờ gửi kèm TIN THOẠI đọc kết quả thành tiếng (user muốn nghe)."},
                "call": {"type": "boolean",
                         "description": ("true = tới giờ Javis GỌI ĐẾN như cuộc gọi trên trang Javis đang mở, user bấm "
                                         "Nghe thì Javis đọc kết quả và nói chuyện tiếp (\"7h gọi đọc báo cáo cho anh\").")},
                "remember_last": {"type": "boolean",
                                  "description": ("true = mỗi lần chạy nhận lại kết quả lần trước (theo dõi, "
                                                  "báo cái mới). Chỉ cho nhắc hẹn tự làm, không cho loop.")},
                "chat_id": {"type": "string",
                             "description": ("Người nhận kết quả: `web:<id phiên>` (dashboard) hoặc chat_id Telegram. "
                                             "Bỏ trống thì tool tự gắn khung chat đang hỏi.")},
                "allow_no_channel": {"type": "boolean",
                                      "description": ("Chỉ đặt true khi tool đã báo THIẾU KÊNH GỬI, "
                                                      "bạn đã nói với user thiếu gì, và user vẫn "
                                                      "muốn tạo. TUYỆT ĐỐI không tự đặt true ngay "
                                                      "lần gọi đầu.")},
                "notify_agent": {"type": "string",
                                 "description": ("Only on the owner's explicit request. Recipient assistant slug or "
                                                 "unique name in this brain. op=notify sends prompt now. On create "
                                                 "or update only the job result goes there. Omit chat_id and agent.")},
                "agent": {"type": "string",
                          "description": ("op=update: hand the job to another assistant from the Partners page, by "
                                          "slug (agents/<slug>.md) or by its name when only one assistant has it; "
                                          "'javis' gives it back to Javis. From the next run the job runs as that "
                                          "assistant (its prompt, memory and rules) and the Tasks page files it "
                                          "under it. op=list shows who runs each job. One call per job id.")},
                "id": {"type": "string",
                       "description": "id việc cần sửa/huỷ (op=update|cancel) - lấy từ kết quả op=list."},
            },
            "required": ["op"],
        },
    )
