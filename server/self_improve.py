"""
Vòng tự cải thiện MULTI-LOOP - nhiều loop cấu hình song song, THỰC THI TUẦN TỰ.

Nâng cấp từ loop ĐƠN (loop_config.json) thành hệ N loop:
  - ĐỊNH NGHĨA loop = file markdown trong vault: <vault>/Javis/loops/<slug>.md
    (frontmatter YAML: name/slug/enabled/goal/mode/interval_min/workspace/tools_profile/
     quiet_hours/max_runs_per_day/updated; thân file = prompt mục tiêu khi goal=custom,
     goal khác thì thân file là ghi chú). Người / chat / Studio đều sửa được file này.
  - STATE runtime tách riêng, server sở hữu: <vault>/Javis/loop-state.json, key theo slug:
    {last_run, last_summary, last_status, runs_today, day, fail_streak, auto_paused_reason}.
    KHÔNG ghi state vào frontmatter - tránh giẫm chân user đang mở file trong Obsidian.
  - THỰC THI TUẦN TỰ: 1 lock toàn cục, tại 1 thời điểm chỉ 1 vòng chạy. Scheduler mỗi tick
    chọn TỐI ĐA 1 loop: enabled, ngoài quiet_hours, chưa vượt max_runs_per_day, không
    auto-paused, và QUÁ HẠN LÂU NHẤT (now - last_run - interval lớn nhất).
  - TỰ BẢO VỆ: fail_streak >= 3 (CLI lỗi hoặc kiểm chứng ✗ liên tiếp) → tự set
    auto_paused_reason trong state (không sửa file .md của user) + ghi log + báo Telegram
    nếu deps.notify được tiêm. Bật lại / bấm Run now sẽ xoá pause.

Triết lý MỖI VÒNG giữ nguyên bản gốc: Javis tự thức theo lịch, làm ĐÚNG MỘT việc cụ thể,
tự kiểm chứng độc lập (mode=auto, giả định kết quả SAI), ghi log Javis/loop-log/.

An toàn theo tools_profile:
  - "vault-safe" (MẶC ĐỊNH): file tools + MCP do Javis quản lý (POS/ads/lịch...) - loop ĐỌC
    được dữ liệu thật để làm việc. cwd ghim vault. Bash/WebFetch/WebSearch/Task NGOÀI allowlist
    → bị chặn. Ở hai mức nhẹ (suggest/auto) hành động ra ngoài qua MCP bị chặn bằng 3 lớp:
    (a) deny_tools per-server của MCP (apply_mcp gắn --disallowedTools), (b) chỉ dẫn trong
    prompt (_MCP_SAFETY: nói rõ mức này chỉ đọc/ghi nháp), (c) mode suggest = chỉ tool đọc, và
    kiểm chứng độc lập (mode auto) fail nếu phát hiện hành động ghi ra ngoài qua MCP. Mức
    full (MẶC ĐỊNH từ 2026-09-10) không có lớp nào trong ba lớp đó.
  - "code" (CHỈ đặt qua .md, nâng cao): mở Bash/WebFetch/WebSearch, cwd = workspace, VẪN 0 MCP
    (fail-closed: không tạo được file MCP rỗng thì từ chối chạy) → cho loop sửa mã repo an toàn.
    Kiểm chứng thêm tiêu chí: diff nhỏ, py_compile / node --check phải sạch.

3 mức quyền (mode) - chủ chọn ở UI:
  - "full" (TOÀN QUYỀN, MẶC ĐỊNH): allowlist = None → MỌI tool + mọi MCP (trừ deny_tools
    per-server). Loop tự thao tác THẬT ra ngoài (tạo đơn/quảng cáo/gửi tin/đăng bài) không hỏi
    lại. Kiểm chứng chỉ soi 'đúng phạm vi nhiệm vụ', KHÔNG fail vì có hành động ghi.
    Chủ repo bỏ luật "không giao tự động tiền/đơn/đăng bài/nhắn khách" ngày 2026-09-10, nên
    mặc định chuyển từ suggest sang full và các hộp xác nhận rủi ro ở UI được gỡ.
  - "auto": mức nhẹ chủ tự chọn - file tools ghi được + đọc MCP, hub chặn hành động ra ngoài
    (allowlist + prompt + kiểm chứng fail nếu phát hiện ghi ra ngoài).
  - "suggest": mức nhẹ nhất chủ tự chọn - chỉ tool ĐỌC (+ đọc MCP), không ghi.

Tương thích ngược: /loop/* cũ là shim trỏ về loop legacy slug "vong-lap-goc" (migrate
một lần từ loop_config.json - giữ nguyên toàn bộ custom_goal vào thân file, không xoá
json cũ). read_config()/write_config() giữ nguyên chữ ký cho shim của main.py
(_read_loop_config/_write_loop_config; Telegram vẫn đọc field "brain" từ đây).

Thiết kế "register(app, deps)" + LoopDeps: module KHÔNG import main.py (tránh vòng).
"""
from __future__ import annotations

import localefmt   # múi giờ theo cấu hình, thay UTC+7 nhúng cứng
import asyncio
import sys
import json
import kept
import re
import time
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Callable, List, Optional, Tuple

import yaml
import fastyaml
from fastapi import APIRouter, Form, Query

from claude_cli import claude_engine, cancel_all, _empty_mcp_file
import aux_engine   # engine viec nen theo model phu nguoi dung chon
import job_scorecard
import install_ping   # daily install count (on activity)
import turn_context
import identity
import account_background   # C7: an account's loop runs in its own confined lane
import verify_rubric   # the six criteria of every independent check (after Harness2)
import memory_control   # #1165: background writers are not stamped with a chat source
import channel_context   # bóc khối JAVIS_* trước khi báo Telegram - kênh chữ, không phải web

LEGACY_SLUG = "vong-lap-goc"
# Dấu "đã migrate loop_config.json" ghi thẳng vào chính file đó. Có dấu này thì KHÔNG dựng lại
# loop legacy nữa, kể cả khi người dùng đã xoá nó (xem ensure_migrated).
MIGRATED_KEY = "loops_migrated"
GOALS = ("business", "brain", "product", "custom")
# Tail of earlier rounds handed to the next round (see LoopFeature._previous_rounds_block).
PREV_ROUNDS_MAX = 5
PREV_ROUND_CHARS = 600
PREV_ROUNDS_TOTAL_CHARS = 2000

# Chỉ dẫn cho loop chạy ở hai mức NHẸ (suggest/auto) mà chủ tự chọn: mức này chỉ đọc MCP và
# ghi nháp, hub chặn hành động ra ngoài nên nói thẳng cho model biết để nó không gọi rồi hỏng.
# Đây KHÔNG còn là luật an toàn chung: mặc định của loop là full (xem docstring đầu file).
_MCP_SAFETY = (
    "MỨC QUYỀN CỦA LOOP NÀY LÀ MỨC NHẸ (chủ tự chọn): bạn dùng MCP để ĐỌC dữ liệu thật (POS, "
    "quảng cáo, lịch, analytics...) phục vụ nhiệm vụ. Các tool hành động ra ngoài (tạo/sửa đơn, "
    "bật/tắt quảng cáo, thanh toán, gửi tin nhắn/email, đăng bài) bị hub chặn ở mức này, nên "
    "đừng gọi chúng: việc nào cần hành động thì ghi thành NHÁP trong vault và nêu rõ để chủ "
    "nâng mức quyền của loop nếu muốn nó tự làm.\n"
)

# Chế độ TOÀN QUYỀN (mode="full") - mặc định. Loop thao tác thật ra ngoài qua MCP, không hỏi lại.
_MCP_FULL = (
    "CHẾ ĐỘ TOÀN QUYỀN: Bạn được DÙNG MỌI công cụ và MCP để HOÀN THÀNH nhiệm vụ, KỂ CẢ hành động "
    "THẬT ra bên ngoài (tạo/sửa đơn, chạy/sửa quảng cáo, gửi tin nhắn/email, đăng bài, thao tác "
    "file). Không có ai ngồi cạnh để duyệt: làm được thì làm rồi thuật lại đã làm gì. Hành động "
    "thật không hoàn tác được, nên chỉ làm ĐÚNG phạm vi nhiệm vụ được giao, không làm quá, không "
    "đụng thứ ngoài ý định của chủ.\n"
)


def _now_vn() -> datetime:
    return localefmt.now()


def _today() -> str:
    return _now_vn().strftime("%Y-%m-%d")


def _ascii_slug(s: str) -> str:
    """Slug ASCII không dấu (bản local, không import main): 'Vòng lặp Hermes' → 'vong-lap-hermes'."""
    t = unicodedata.normalize("NFD", (s or "").lower().replace("đ", "d"))
    t = "".join(c for c in t if unicodedata.category(c) != "Mn")
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    return t[:60] or "loop"


def _isolate(cli):
    """Cô lập fork nền (profile vault-safe): 0 MCP (file rỗng + strict) + chặn Bash/Web/Task.
    Vá lỗ hổng cũ: trước đây loop chỉ giới hạn allowed_tools nhưng vẫn 'thấy' MCP ambient."""
    mcpf = _empty_mcp_file()
    if mcpf:
        cli.mcp_config = mcpf
        cli.mcp_strict = True
    cli.disallowed_tools = ["Bash", "WebFetch", "WebSearch", "Task"]
    return cli


# Frontmatter: ---\n<yaml>\n---\n<body>
_FM_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", re.DOTALL)
_QH_RE = re.compile(r"^\s*(\d{1,2})\s*-\s*(\d{1,2})\s*$")


def _in_quiet_hours(spec: str, hour: int) -> bool:
    """'23-07' = im lặng 23h..7h (giờ VN). Sai format / rỗng / a==b → không im lặng."""
    m = _QH_RE.match(spec or "")
    if not m:
        return False
    a, b = int(m.group(1)) % 24, int(m.group(2)) % 24
    if a == b:
        return False
    return (a <= hour < b) if a < b else (hour >= a or hour < b)


def _accepts(fn, name: str) -> bool:
    """`fn` takes keyword `name` (or **kwargs). Lets a report hook gain fields without breaking test fakes."""
    import inspect
    try:
        ps = inspect.signature(fn).parameters.values()
    except (TypeError, ValueError):
        return False
    return any(p.name == name or p.kind is p.VAR_KEYWORD for p in ps)


@dataclass
class LoopDeps:
    """Các helper của main.py được tiêm vào (tránh import vòng)."""
    build_system_prompt: Callable[[str], str]
    brain_root: Callable[[str], str]
    aux_model: Callable[[], Optional[str]]
    atomic_write_text: Callable[[Any, str], None]
    project_root: Path
    state_dir: Path
    safe_tools: List[str]
    readonly_tools: List[str]
    notify: Optional[Callable] = None        # async notify(text) - broadcast Telegram khi auto-pause (mọi admin)
    # async report(owner_chat, text, *, quiet=False) - báo NGƯỜI YÊU CẦU loop mỗi vòng.
    # `quiet` bỏ chuông + thông báo đẩy (vòng chạy trót lọt), tin vẫn về kênh và hòm thư.
    report: Optional[Callable] = None
    apply_mcp: Optional[Callable] = None      # apply_mcp(cli): gắn MCP Javis-quản-lý (config+strict+deny) - loop ĐỌC được dữ liệu thật
    mcp_allow_patterns: Optional[Callable] = None  # () -> ["mcp__<server>", ...] để thêm vào allowlist (MCP mới gọi được)
    # Đổi engine việc nền theo model phụ người dùng chọn (Claude / Codex / API rẻ).
    # None = giữ nguyên Claude như trước (test dựng deps tối giản không cần tiêm).
    aux_swap: Optional[Callable] = None
    # 0.199.0: (source, ref, brain=, title=, error=, request=) -> report a broken run to Javis Core (incident_desk.py).
    # also chat= (the loop's owner_chat), so the incident is told where the job came from.
    incident_hook: Optional[Callable] = None
    # a loop made in a partner chat (`agent:` in its frontmatter) runs as that assistant.
    # build_agent_prompt(brain, slug) -> system prompt, raises when the assistant is gone (the loop then runs as Javis);
    # finish_agent_run(brain, slug, task, output) -> output without the JAVIS_LESSON lines (written to its memory).
    build_agent_prompt: Optional[Callable[[str, str], str]] = None
    finish_agent_run: Optional[Callable[[str, str, str, str], str]] = None
    # ...and on that assistant's own model and effort, like a Kanban job given to it (ported from PR #1847).
    # agent_job_spec(brain, slug) -> {provider, model, reasoning}, or None to keep the background model;
    # aux_swap_spec(cli, mode, tag, spec) -> the background chain with that spec as its first link. The independent
    # verification run stays on the background model. None = the background model, as before.
    agent_job_spec: Optional[Callable[[str, str], Optional[dict]]] = None
    aux_swap_spec: Optional[Callable] = None


_AGENT_SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}")


def _loop_account(fm: dict) -> Tuple[str, float]:
    """(account id, since) a loop file names (`account: {id, since}`, or the normalized `account` and
    `account_since` of a loop dict handed back to save_loop); ("", 0.0) for the owner's loops. A key that names no
    valid account id is not an account: such a loop reads as the owner's only if the key is absent altogether, so a
    malformed key holds the loop (an unknown id fails every check) instead of handing it to the owner."""
    raw = fm.get("account")
    if raw in (None, "", {}):
        return "", 0.0
    if isinstance(raw, dict):
        uid, since = raw.get("id"), raw.get("since")
    else:
        uid, since = raw, fm.get("account_since")
    try:
        since = float(since or 0)
    except (TypeError, ValueError):
        since = 0.0
    return (identity.clean_user_id(uid) or identity.NO_ACCOUNT), since


def _agent_slug(value) -> str:
    """an assistant slug from a loop file (agents/<slug>.md) or "": one file name, never a path."""
    v = str(value or "").strip()
    return v if _AGENT_SLUG.fullmatch(v) and ".." not in v else ""


class LoopFeature:
    def __init__(self, deps: LoopDeps):
        self.deps = deps
        # loop_config.json cũ GIỮ NGUYÊN vị trí: nguồn migrate + nơi lưu field "brain" legacy
        # (Telegram đọc) + danh sách "brains" mà scheduler quét.
        self.config_path = Path(deps.state_dir) / "loop_config.json"
        self.DEFAULT = {
            "enabled": False, "brain": "brain", "mode": "full",
            "goal": "business", "custom_goal": "",
            "interval_min": 60, "last_run": 0.0, "last_summary": "", "last_status": "",
        }
        self.lock = asyncio.Lock()           # THỰC THI TUẦN TỰ: 1 vòng/lúc trên toàn hệ
        self._viec_nen: set = set()   # vòng loop đang chạy nền (xem _chay_nen)
        self._running: Optional[Tuple[str, str]] = None   # (brain_root_resolved, slug) đang chạy
        self._migrated = False
        self.router = self._make_router()

    # ══════════════════════ legacy config I/O (giữ chữ ký cho shim main.py) ══════════════════════

    def _read_legacy_raw(self) -> dict:
        cfg = dict(self.DEFAULT)
        try:
            if self.config_path.exists():
                cfg.update(json.loads(self.config_path.read_text(encoding="utf-8")))
        except Exception:
            pass
        return cfg

    @staticmethod
    def _has_legacy_content(cfg: dict) -> bool:
        """Config cũ có gì ĐÁNG migrate không? register_brain() cũng ghi ra file này chỉ để nhớ
        danh sách brain, nên "file tồn tại" KHÔNG đồng nghĩa "có loop cũ cần chuyển"."""
        return bool(str(cfg.get("custom_goal") or "").strip()
                    or cfg.get("enabled")
                    or float(cfg.get("last_run") or 0) > 0)

    def read_config(self) -> dict:
        """Legacy shape (Telegram đọc 'brain'; /loop/config cũ đọc cả cụm). Field loop
        (enabled/mode/goal/interval/custom_goal/last_*) overlay LIVE từ loop vong-lap-goc."""
        cfg = self._read_legacy_raw()
        try:
            brain = cfg.get("brain") or "brain"
            lp = self.get_loop(brain, LEGACY_SLUG)
            if lp:
                st = self.read_state(brain).get(LEGACY_SLUG, {})
                cfg.update({
                    "enabled": lp["enabled"], "mode": lp["mode"], "goal": lp["goal"],
                    "interval_min": lp["interval_min"], "custom_goal": lp["body"],
                    "last_run": float(st.get("last_run", 0)),
                    "last_summary": st.get("last_summary", ""),
                    "last_status": st.get("last_status", ""),
                })
        except Exception:
            pass
        return cfg

    def write_config(self, cfg: dict) -> None:
        """Legacy write: ghi json cũ (backup + giữ 'brain') RỒI đồng bộ field loop vào
        vong-lap-goc.md để 2 nguồn không lệch nhau."""
        try:
            self.deps.atomic_write_text(self.config_path, json.dumps(cfg, ensure_ascii=False, indent=2))
        except Exception as e:
            print(f"[loop config write] {e}", file=__import__('sys').stderr)
        try:
            brain = cfg.get("brain") or "brain"
            self.ensure_migrated()
            old = self.get_loop(brain, LEGACY_SLUG)
            # Loop legacy KHÔNG còn (người dùng đã xoá) và lệnh ghi này cũng rỗng → đừng dựng lại
            # một loop trắng. Client cũ bật thật (enabled) hay có nội dung thì mới tạo.
            if old is None and not self._has_legacy_content(cfg):
                return
            old = old or {"slug": LEGACY_SLUG, "name": "Vòng lặp tự cải thiện",
                          "workspace": "vault", "tools_profile": "vault-safe",
                          "quiet_hours": "", "max_runs_per_day": 0, "body": ""}
            old.update({
                "enabled": bool(cfg.get("enabled")), "mode": cfg.get("mode", "full"),
                "goal": cfg.get("goal", "business"),
                "interval_min": max(5, int(cfg.get("interval_min", 60) or 60)),
                "body": cfg.get("custom_goal", old.get("body", "")),
            })
            self.save_loop(brain, old)
        except Exception as e:
            print(f"[loop legacy sync] {e}", file=__import__('sys').stderr)

    def _sync_legacy_state(self, patch: dict) -> None:
        """Sau mỗi vòng của loop legacy: giữ last_* trong json cũ khớp (backup coherent)."""
        try:
            raw = self._read_legacy_raw()
            raw.update({k: patch[k] for k in ("last_run", "last_summary", "last_status") if k in patch})
            self.deps.atomic_write_text(self.config_path, json.dumps(raw, ensure_ascii=False, indent=2))
        except Exception:
            pass

    # ══════════════════════ registry: Javis/loops/<slug>.md ══════════════════════

    def _loops_dir(self, brain: str) -> Path:
        return Path(self.deps.brain_root(brain)) / "Javis" / "loops"

    def _loop_path(self, brain: str, slug: str) -> Optional[Path]:
        """Path file loop AN TOÀN theo slug tuỳ ý (kể cả stem tiếng Việt user tự đặt):
        file PHẢI nằm NGAY TRONG Javis/loops - chặn '../' traversal. None = slug không hợp lệ."""
        d = self._loops_dir(brain)
        fp = d / f"{slug}.md"
        try:
            if fp.resolve().parent != d.resolve():
                return None
        except Exception:
            return None
        return fp

    def _state_path(self, brain: str) -> Path:
        return Path(self.deps.brain_root(brain)) / "Javis" / "loop-state.json"

    def _norm_loop(self, fm: dict, body: str, stem: str) -> dict:
        # MẶC ĐỊNH 'custom' (thân file = việc loop làm mỗi vòng) - đúng "format ĐƠN GIẢN" ở
        # CLAUDE.md và khớp cả 2 đường tạo loop (plugin javis_schedule ép 'goal: custom';
        # form web /loops mặc định 'custom'). TRƯỚC ĐÂY rơi về 'business' → _build_prompt BỎ
        # HOÀN TOÀN thân file, chỉ bơm số liệu MCP: loop thiếu dòng 'goal:' (viết tay trong
        # Obsidian hay tạo bằng bản cũ) chạy sai việc - vd loop "nhắc uống thuốc" lại đi đọc
        # POS. 'business' giờ phải KHAI TƯỜNG MINH mới bật.
        goal = str(fm.get("goal", "custom") or "custom").strip().lower()
        if goal not in GOALS:
            goal = "custom"
        mode = str(fm.get("mode", "full") or "").strip().lower()
        if mode not in ("suggest", "auto", "full"):
            mode = "full"
        try:
            interval = max(5, int(fm.get("interval_min", 60)))
        except (TypeError, ValueError):
            interval = 60
        try:
            maxr = max(0, int(fm.get("max_runs_per_day", 0)))
        except (TypeError, ValueError):
            maxr = 0
        prof = "code" if str(fm.get("tools_profile", "") or "").strip().lower() == "code" else "vault-safe"
        # notify: mặc định BẬT (báo Telegram mỗi vòng cho chủ loop). Chỉ tắt khi ghi rõ false/0/no.
        notify_raw = fm.get("notify", True)
        notify = str(notify_raw).strip().lower() not in ("false", "0", "no", "off", "")
        # ambient_mcp: OPT-IN cho loop THẤY LẠI connector của máy (claude.ai: Gmail/Drive/lịch...)
        # như thời engine Popen cũ. MẶC ĐỊNH TẮT - bản fork sạch, không lộ kết nối của ai. Chỉ bật
        # khi ghi rõ true. Bật = loop chạy nhánh không-gated (nạp cấu hình máy), vẫn chặn Bash/Web/Task.
        ambient_mcp = str(fm.get("ambient_mcp", False)).strip().lower() in ("true", "1", "yes", "on")
        # C7 (2026-12-20): a loop an account made (javis_schedule in its turn) names it, `account: {id, since}`.
        # Accounts never write Javis/, so only that tool and the owner put the key there. Such a loop runs in the
        # account's confined lane (account_background.AccountEngine), so the advanced fields that widen a run are
        # held at their plain values: the loop's own text, the brain as workspace, no ambient connectors, no assistant.
        account, account_since = _loop_account(fm)
        if account:
            goal, prof, ambient_mcp = "custom", "vault-safe", False
            interval = max(account_background.MIN_REPEAT_MIN, interval)   # the shortest repeat an account may set
        return {
            # identity = TÊN FILE (stem) - frontmatter slug chỉ để hiển thị, tránh lệch nhau
            "slug": stem,
            "name": str(fm.get("name") or stem),
            "enabled": bool(fm.get("enabled", False)),
            "goal": goal, "mode": mode, "interval_min": interval,
            "workspace": "vault" if account else (str(fm.get("workspace", "vault") or "vault").strip() or "vault"),
            "tools_profile": prof,
            "quiet_hours": str(fm.get("quiet_hours", "") or "").strip(),
            "max_runs_per_day": maxr,
            # owner_chat = chat_id người YÊU CẦU loop (để báo về đúng người). Rỗng = web → ID đầu.
            "owner_chat": str(fm.get("owner_chat", "") or "").strip(),
            "origin_chat": str(fm.get("origin_chat") or "").strip(),
            # 0.429.0: the chatbot whose turn created the loop ("" = the owner or Javis Core), for the Tasks page.
            "bot_id": str(fm.get("bot_id", "") or "").strip(),
            # the Partners-page assistant this loop runs as ("" = Javis), set when a partner chat made it.
            "agent": "" if account else _agent_slug(fm.get("agent", "")),
            "account": account,
            "account_since": account_since,
            "notify": notify,
            "ambient_mcp": ambient_mcp,
            "updated": str(fm.get("updated", "") or ""),
            "body": (body or "").strip(),
        }

    def list_loops(self, brain: str) -> List[dict]:
        """Đọc mọi loop của brain. Chịu lỗi tốt: file hỏng → bỏ qua + log stderr, không crash."""
        d = self._loops_dir(brain)
        out: List[dict] = []
        if not d.is_dir():
            return out
        for fp in sorted(d.glob("*.md")):
            try:
                m = _FM_RE.match(fp.read_text(encoding="utf-8"))
                if not m:
                    print(f"[loops] bỏ qua {fp.name}: không có frontmatter", file=__import__('sys').stderr)
                    continue
                fm = fastyaml.safe_load(m.group(1))
                if not isinstance(fm, dict):
                    print(f"[loops] bỏ qua {fp.name}: frontmatter không phải mapping", file=__import__('sys').stderr)
                    continue
                out.append(self._norm_loop(fm, m.group(2), fp.stem))
            except Exception as e:
                print(f"[loops] bỏ qua {fp.name}: {type(e).__name__}: {e}", file=__import__('sys').stderr)
        return out

    def get_loop(self, brain: str, slug: str) -> Optional[dict]:
        for lp in self.list_loops(brain):
            if lp["slug"] == slug:
                return lp
        return None

    def save_loop(self, brain: str, loop: dict) -> dict:
        """Ghi file định nghĩa (server là người render frontmatter - format ổn định).
        Identity = TÊN FILE: nếu slug trỏ đúng file ĐANG CÓ (kể cả stem tiếng Việt user tự
        đặt trong Obsidian) → ghi đè CHÍNH file đó; chỉ loop MỚI mới sinh slug ascii.
        (Không thì toggle/sửa loop tên tự do sẽ fork bản sao ascii, bản gốc vẫn chạy.)"""
        raw = str(loop.get("slug") or loop.get("name") or "loop").strip()
        fp = self._loop_path(brain, raw)
        if fp is not None and fp.exists():
            slug = raw
        else:
            slug = _ascii_slug(raw)
        loop = self._norm_loop({**loop, "slug": slug}, loop.get("body", ""), slug)
        fm = {
            "type": "loop", "name": loop["name"], "slug": loop["slug"],
            "enabled": bool(loop["enabled"]), "goal": loop["goal"], "mode": loop["mode"],
            "interval_min": int(loop["interval_min"]), "workspace": loop["workspace"],
            "tools_profile": loop["tools_profile"], "quiet_hours": loop["quiet_hours"],
            "max_runs_per_day": int(loop["max_runs_per_day"]),
            "owner_chat": loop.get("owner_chat", ""), "notify": bool(loop.get("notify", True)),
            "updated": _today(),
        }
        # Chỉ ghi ambient_mcp khi BẬT - giữ file loop mặc định sạch (fork không thấy cờ lạ).
        if loop.get("ambient_mcp"):
            fm["ambient_mcp"] = True
        if loop.get("bot_id"):   # 0.429.0: keep which chatbot made it across edits and toggles
            fm["bot_id"] = loop["bot_id"]
        if loop.get("origin_chat"):
            fm["origin_chat"] = loop["origin_chat"]
        if loop.get("agent"):    # same for the assistant it runs as
            fm["agent"] = loop["agent"]
        if loop.get("account"):  # C7: the account that made it, kept across edits and toggles
            fm["account"] = {"id": loop["account"], "since": float(loop.get("account_since") or 0)}
        y = yaml.safe_dump(fm, allow_unicode=True, sort_keys=False, default_flow_style=False, width=1000).strip()
        d = self._loops_dir(brain)
        d.mkdir(parents=True, exist_ok=True)
        body = loop["body"].replace("\r\n", "\n")   # chuẩn hoá CRLF (textarea/config cũ) → file .md thuần LF
        self.deps.atomic_write_text(d / f"{slug}.md", f"---\n{y}\n---\n\n{body}\n")
        return loop

    def delete_loop(self, brain: str, slug: str) -> bool:
        fp = self._loop_path(brain, slug)   # chặn traversal: chỉ xoá file NGAY TRONG loops/
        if fp is None or not fp.exists():
            return False
        fp.unlink()
        st = self.read_state(brain)
        if slug in st:
            st.pop(slug, None)
            self._write_state(brain, st)
        return True

    def move_loop(self, from_brain: str, to_brain: str, slug: str) -> dict:
        """Dời 1 loop (file .md) sang brain khác, giữ NGUYÊN tên file + nội dung + trạng thái.

        Copy nguyên byte file (KHÔNG round-trip qua save_loop - nó chỉ render lại các field
        chuẩn nên sẽ nuốt mọi frontmatter lạ user tự thêm trong Obsidian). Định danh loop = TÊN
        FILE, nên đích đã có file cùng slug thì TỪ CHỐI, không ghi đè (2 brain có loop trùng
        slug -> đây là va chạm thật sẽ gặp). Trả {"ok":bool, "error":str}."""
        src_fp = self._loop_path(from_brain, slug)
        if src_fp is None or not src_fp.exists():
            return {"ok": False, "error": localefmt.chu("không thấy việc ở brain nguồn", "job not found in the source brain")}
        dst_fp = self._loop_path(to_brain, slug)
        if dst_fp is None:
            return {"ok": False, "error": localefmt.chu("tên việc không hợp lệ", "invalid job name")}
        try:
            src_root = str(Path(self.deps.brain_root(from_brain)).resolve())
            dst_root = str(Path(self.deps.brain_root(to_brain)).resolve())
        except Exception:
            return {"ok": False, "error": localefmt.chu("brain không hợp lệ", "invalid brain")}
        if src_root == dst_root:
            return {"ok": False, "error": localefmt.chu("brain nguồn và đích trùng nhau", "source and target brain are the same")}
        # Đang chạy đúng loop này -> để yên, tránh dời file dưới chân vòng đang thực thi.
        if self._running and self._running[1] == slug and self._running[0] == src_root:
            return {"ok": False, "error": localefmt.chu("việc đang chạy, thử lại sau", "job is running, try again later")}
        if dst_fp.exists():
            return {"ok": False,
                    "error": localefmt.chu(f"brain đích đã có việc '{slug}' - đổi tên hoặc xoá bên đó trước",
                                           f"the target brain already has a job '{slug}' - rename or delete it there first")}
        try:
            content = src_fp.read_text(encoding="utf-8")
            dst_fp.parent.mkdir(parents=True, exist_ok=True)
            self.deps.atomic_write_text(dst_fp, content)   # ghi ĐÍCH trước (mất điện = còn nguồn)
        except Exception as e:
            return {"ok": False, "error": localefmt.chu(f"ghi file đích lỗi: {type(e).__name__}: {e}",
                                                        f"could not write the target file: {type(e).__name__}: {e}")}
        # Dời entry state runtime (last_run/runs_today/fail_streak) để đích không nổ lại ngay.
        try:
            src_state = self.read_state(from_brain)
            entry = src_state.get(slug)
            if entry is not None:
                dst_state = self.read_state(to_brain)
                dst_state[slug] = entry
                self._write_state(to_brain, dst_state)
        except Exception:
            pass   # state phù du: dời không được thì đích chạy như loop mới, không sao
        self.delete_loop(from_brain, slug)   # xoá file + entry state nguồn (đích đã ghi xong)
        self.register_brain(to_brain)
        return {"ok": True}

    # ══════════════════════ state runtime: Javis/loop-state.json ══════════════════════

    def read_state(self, brain: str) -> dict:
        try:
            p = self._state_path(brain)
            if p.exists():
                data = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data
        except Exception:
            pass
        return {}

    def _write_state(self, brain: str, state: dict) -> None:
        try:
            self.deps.atomic_write_text(self._state_path(brain), json.dumps(state, ensure_ascii=False, indent=2))
        except Exception as e:
            print(f"[loop state write] {e}", file=__import__('sys').stderr)

    def _update_state(self, brain: str, slug: str, **patch) -> dict:
        state = self.read_state(brain)
        st = state.setdefault(slug, {})
        st.update(patch)
        self._write_state(brain, state)
        return st

    # ══════════════════════ migration 1 lần từ loop_config.json ══════════════════════

    def _mark_migrated(self, cfg: dict) -> None:
        """Đóng dấu ĐÃ MIGRATE vào loop_config.json - chạy một lần là xong VĨNH VIỄN."""
        try:
            cfg[MIGRATED_KEY] = True
            self.deps.atomic_write_text(self.config_path, json.dumps(cfg, ensure_ascii=False, indent=2))
        except Exception as e:
            print(f"[loops migrate mark] {e}", file=__import__('sys').stderr)

    def ensure_migrated(self) -> None:
        """Idempotent: loop_config.json còn nội dung THẬT của bản cũ → sinh vong-lap-goc.md
        (giữ nguyên goal/mode/interval/enabled; TOÀN BỘ custom_goal vào thân file - không mất
        quy trình Hermes). Không xoá json cũ (giữ backup).

        Hai rào chống HỒI SINH - trước đây thiếu nên "Vòng lặp tự cải thiện" mọc lại mãi:
          1. Đóng dấu MIGRATED_KEY sau lần đầu. Điều kiện cũ là "thư mục loops chưa có .md nào",
             mà người dùng XOÁ loop cuối cùng là thư mục rỗng lại → lần khởi động sau nó dựng lại,
             xoá bao nhiêu lần cũng vô ích.
          2. Config rỗng thì KHÔNG có gì để migrate. loop_config.json được register_brain() tạo ra
             chỉ để nhớ danh sách brain cho scheduler, nên bản mới hoàn toàn sạch vẫn có file này -
             và bản cũ đã dựng ra một loop trắng tên "Vòng lặp tự cải thiện" trên MỌI máy fork về.
        """
        if self._migrated:
            return
        self._migrated = True
        try:
            if not self.config_path.exists():
                return
            cfg = self._read_legacy_raw()
            if cfg.get(MIGRATED_KEY):
                return
            if not self._has_legacy_content(cfg):
                self._mark_migrated(cfg)
                return
            brain = cfg.get("brain") or "brain"
            # Vault cũ ghi trong config KHÔNG còn trên máy này (đổi máy, dọn ổ đĩa, fork sang chỗ
            # khác) → không có gì migrate một cách trung thực. Cứ migrate thì brain_root() rơi về
            # brain MẶC ĐỊNH và loop cũ mọc ra ở một brain chẳng liên quan - đúng cái "Vòng lặp tự
            # cải thiện" lạ mà người dùng thấy trong Brain Default rồi xoá mãi không hết.
            if brain != "brain" and not Path(brain).is_dir():
                print(f"[loops] bỏ qua migrate: vault cũ '{brain}' không còn trên máy này",
                      file=__import__('sys').stderr)
                self._mark_migrated(cfg)
                return
            d = self._loops_dir(brain)
            if d.is_dir() and any(d.glob("*.md")):
                self._mark_migrated(cfg)
                return
            self.save_loop(brain, {
                "slug": LEGACY_SLUG, "name": "Vòng lặp tự cải thiện",
                "enabled": bool(cfg.get("enabled")), "goal": cfg.get("goal", "business"),
                "mode": cfg.get("mode", "full"),
                "interval_min": cfg.get("interval_min", 60),
                "workspace": "vault", "tools_profile": "vault-safe",
                "quiet_hours": "", "max_runs_per_day": 0,
                "body": cfg.get("custom_goal", ""),
            })
            self._update_state(brain, LEGACY_SLUG,
                               last_run=float(cfg.get("last_run", 0) or 0),
                               last_summary=cfg.get("last_summary", ""),
                               last_status=cfg.get("last_status", ""),
                               runs_today=0, day="", fail_streak=0, auto_paused_reason="")
            self._mark_migrated(cfg)
            print(f"[loops] đã migrate loop_config.json → Javis/loops/{LEGACY_SLUG}.md",
                  file=__import__('sys').stderr)
        except Exception as e:
            print(f"[loops migrate] {type(e).__name__}: {e}", file=__import__('sys').stderr)

    # ══════════════════════ scheduler ══════════════════════

    def scheduler_brains(self) -> List[str]:
        """Các brain mà scheduler quét loop: legacy brain + brain đã đăng ký (khi user
        tạo/toggle loop trên brain khác) + brain mặc định. Dedup theo root đã resolve."""
        cfg = self._read_legacy_raw()
        cands = list(cfg.get("brains") or []) + [cfg.get("brain") or "brain", "brain"]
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

    def register_brain(self, brain: str) -> None:
        """Ghi nhớ brain có loop để scheduler quét (gọi khi tạo/toggle/run-now)."""
        try:
            root = str(Path(self.deps.brain_root(brain)).resolve())
            cfg = self._read_legacy_raw()
            known = {str(Path(self.deps.brain_root(b)).resolve()) for b in self.scheduler_brains()}
            if root in known:
                return
            brains = list(cfg.get("brains") or [])
            brains.append(brain)
            cfg["brains"] = brains
            self.deps.atomic_write_text(self.config_path, json.dumps(cfg, ensure_ascii=False, indent=2))
        except Exception:
            pass

    def _eligible_overdue(self, loop: dict, st: dict, now_ts: float, hour: int) -> Optional[float]:
        """None = không đủ điều kiện; số >= 0 = đã quá hạn bấy nhiêu giây."""
        if not loop["enabled"] or st.get("auto_paused_reason"):
            return None
        if _in_quiet_hours(loop["quiet_hours"], hour):
            return None
        if loop["max_runs_per_day"] > 0:
            runs = int(st.get("runs_today", 0)) if st.get("day") == _today() else 0
            if runs >= loop["max_runs_per_day"]:
                return None
        overdue = now_ts - float(st.get("last_run", 0)) - loop["interval_min"] * 60
        return overdue if overdue >= 0 else None

    def _pick_due(self) -> Optional[Tuple[str, dict]]:
        now, hour = time.time(), _now_vn().hour
        best = None
        for brain in self.scheduler_brains():
            try:
                loops = self.list_loops(brain)
                if not loops:
                    continue
                st_all = self.read_state(brain)
            except Exception:
                continue
            for lp in loops:
                ov = self._eligible_overdue(lp, st_all.get(lp["slug"], {}), now, hour)
                if ov is not None and (best is None or ov > best[2]):
                    best = (brain, lp, ov)
        return (best[0], best[1]) if best else None

    async def tick(self) -> None:
        """Scheduler gọi mỗi ~30s: chọn TỐI ĐA 1 loop quá hạn lâu nhất rồi chạy (tuần tự)."""
        self.ensure_migrated()
        if self.lock.locked():
            return
        target = self._pick_due()
        if target:
            # Chạy NỀN: một vòng loop có thể mất 20-30 phút (chạy + kiểm chứng). Await ngay
            # trong tick là cả vòng scheduler (nhắc hẹn 7h, Kanban) đứng chờ nó. `self.lock`
            # trong run_cycle vẫn giữ đúng một vòng một lúc; tick sau thấy khoá bận thì bỏ qua.
            self._chay_nen(target[0], target[1]["slug"], "scheduled")

    async def run_due(self, reason: str = "scheduled") -> dict:
        """Shim run_loop_cycle của main.py: chạy loop đến hạn nhất (nếu có)."""
        self.ensure_migrated()
        if self.lock.locked():
            return {"ok": False, "error": localefmt.chu("Đang chạy một vòng khác", "Another cycle is running")}
        target = self._pick_due()
        if not target:
            return {"ok": True, "summary": localefmt.chu("Không có loop nào đến hạn.", "No loop is due.")}
        return await self.run_cycle(target[0], target[1]["slug"], reason)

    # ══════════════════════ log ══════════════════════

    def _log_append(self, brain: str, entry: dict) -> None:
        try:
            d = Path(self.deps.brain_root(brain)) / "Javis" / "loop-log"
            d.mkdir(parents=True, exist_ok=True)
            now = _now_vn()
            with open(d / f"{now.strftime('%Y-%m-%d')}.md", "a", encoding="utf-8") as fh:
                fh.write(f"\n## [{now.strftime('%Y-%m-%d %H:%M')}] {entry['title']}\n{entry['body']}\n")
        except Exception as e:
            print(f"[loop log] {e}", file=__import__('sys').stderr)

    def _read_log_entries(self, brain: str, slug: str = "", limit: int = 10) -> List[str]:
        d = Path(self.deps.brain_root(brain)) / "Javis" / "loop-log"
        entries: List[str] = []
        if d.is_dir():
            # Đọc file mới nhất trước; trong mỗi file entry mới nằm DƯỚI (ghi nối) nên đảo lại để
            # nhật ký xếp MỚI NHẤT TRƯỚC. Đọc tiếp file cho tới khi gom đủ 'limit' (dashboard phân
            # trang nên có thể xin nhiều), thay vì cứng 3 file như trước.
            for f in sorted(d.glob("*.md"), reverse=True):
                if len(entries) >= limit:
                    break
                try:
                    txt = f.read_text(encoding="utf-8")
                except Exception:
                    continue
                chunks: List[str] = []
                for chunk in re.split(r"(?=^## \[)", txt, flags=re.MULTILINE):
                    chunk = chunk.strip()
                    if not chunk.startswith("## ["):
                        continue
                    # entry mới có "] <slug> · loop (...)"; entry cũ (trước multi-loop) không slug
                    if slug and f"] {slug} · " not in chunk.split("\n", 1)[0]:
                        continue
                    chunks.append(chunk)
                entries.extend(reversed(chunks))
        return entries[:limit]

    def _previous_rounds_block(self, brain: str, slug: str) -> str:
        """A short tail of this loop's earlier rounds, appended to the next round's prompt.

        Each round runs in a fresh, isolated session, so until this fix a loop told "suggest 1 new
        page, do not repeat earlier rounds" had no way to know what earlier rounds said: two
        manual runs one minute apart suggested the same wiki page, and the model wrote that it
        "found no record of previous rounds" (customer report 0.270, Code 16). The rounds are
        already logged in Javis/loop-log/ (the Recurring work page reads the same entries), so
        the tail comes from there, with the state's last_summary as a fallback when the log is
        missing. Bounded: at most PREV_ROUNDS_MAX entries, each cut to PREV_ROUND_CHARS, the
        whole block to PREV_ROUNDS_TOTAL_CHARS. Failed rounds are left out: an error line says
        nothing about what was already suggested or done.
        """
        picked: List[str] = []
        used = 0
        try:
            entries = self._read_log_entries(brain, slug, PREV_ROUNDS_MAX * 3)
        except Exception:
            entries = []
        for chunk in entries:
            head, _, body = chunk.partition("\n")
            body = body.strip()
            if not body or body.startswith("Lỗi:"):
                continue
            m = re.match(r"## \[([^\]]+)\]", head)
            stamp = m.group(1) if m else ""
            if len(body) > PREV_ROUND_CHARS:
                body = body[:PREV_ROUND_CHARS].rstrip() + " [...]"
            item = f"### Vòng {stamp}\n{body}"
            if used + len(item) > PREV_ROUNDS_TOTAL_CHARS:
                break
            picked.append(item)
            used += len(item)
            if len(picked) >= PREV_ROUNDS_MAX:
                break
        if not picked:
            st = (self.read_state(brain).get(slug) or {})
            last = str(st.get("last_summary") or "").strip()
            if last and not last.startswith("Lỗi:") and st.get("last_status") != "no-data":
                picked.append("### Vòng gần nhất\n" + last[:PREV_ROUND_CHARS])
        if not picked:
            return ("\n\nNHẬT KÝ CÁC VÒNG TRƯỚC: chưa có vòng nào của loop này được ghi lại, "
                    "đây là vòng đầu tiên.\n")
        return (
            "\n\nNHẬT KÝ CÁC VÒNG TRƯỚC CỦA LOOP NÀY (mới nhất trước, đã rút gọn). Đây là kết quả "
            "THẬT của các vòng đã chạy: nếu nhiệm vụ bảo không lặp lại thì KHÔNG đề xuất hay làm lại "
            "đúng thứ đã có dưới đây, chọn cái khác.\n" + "\n\n".join(picked) + "\n"
        )

    # ══════════════════════ 1 vòng (giữ khung 4 bước bản gốc) ══════════════════════

    async def _build_prompt(self, loop: dict) -> Tuple[str, str]:
        """Trả (prompt, skip_reason). skip_reason != '' → bỏ qua vòng này (vd business chưa có số)."""
        goal, mode = loop["goal"], loop["mode"]
        is_write = mode in ("auto", "full")   # auto/full = được ghi; suggest = chỉ đọc
        # Chỉ dẫn theo mode: full = toàn quyền (mặc định); suggest/auto = mức nhẹ, hub chặn ra ngoài.
        if loop["tools_profile"] == "code":
            safety = ("PHẠM VI: profile code không có MCP. Chỉ thao tác file trong workspace được giao.\n")
        else:
            safety = _MCP_FULL if mode == "full" else _MCP_SAFETY
        if goal == "business":
            # Trước đây vòng này mồi sẵn số liệu từ job thẻ dashboard (/metrics). Job đó đã gỡ
            # vì tự spawn agent kèm MCP mỗi lần mở dashboard, tốn hạn mức cho một bảng không ai
            # xem. Giờ loop tự lấy số qua MCP ngay trong vòng - đúng nguồn, đúng lúc cần.
            base = (
                "VÒNG TỰ CẢI THIỆN - MỤC TIÊU: CẢI THIỆN CHỈ SỐ KINH DOANH.\n"
                "BƯỚC 1 - lấy số thật: xem các MCP đang kết nối rồi lấy 3-6 chỉ số kinh doanh quan trọng nhất "
                "của kỳ hiện tại, có so kỳ trước nếu lấy được. Ưu tiên nguồn theo thứ tự: Pancake POS (tool pos_*) "
                "→ kênh bán / mạng xã hội → quảng cáo → bất kỳ nguồn kinh doanh nào khác. Dùng số THẬT, KHÔNG bịa. "
                "Nếu KHÔNG có nguồn kinh doanh nào đang đấu thì dừng vòng và báo đúng một câu là chưa có nguồn dữ liệu.\n"
                "BƯỚC 2 - phân tích: "
                "Đọc thêm context trong vault (Wiki marketing/sales/funnel/content, data cache, projects) để hiểu bối cảnh. "
                "Xác định CHỈ SỐ YẾU NHẤT hoặc đòn bẩy lớn nhất, rồi đề ra 1 hành động khả thi TUẦN NÀY để cải thiện nó "
                "(vd: ý tưởng + caption content nháp, khung email, kịch bản khuyến mãi, điểm tối ưu funnel, danh sách lead cần gọi lại).\n"
                "Báo cáo phải NÊU RÕ các con số đã lấy được ở bước 1, kèm nguồn.\n"
                + safety
            )
            if is_write:
                return base + (
                    "GHI kết quả vào vault: tạo/cập nhật 1 note kế hoạch trong '05 - Projects' (đặt tên rõ, vd "
                    "'Cải thiện [chỉ số] - <ngày>'), kèm vật liệu nháp. Nếu cần hành động → thêm task vào Daily Log hôm nay.\n"
                    "Báo cáo NGẮN: nhắm chỉ số nào, hành động gì, đã ghi file nào."
                ), ""
            return base + (
                "CHẾ ĐỘ ĐỀ XUẤT - chỉ phân tích, KHÔNG ghi file. Nêu chỉ số yếu nhất + 2-3 đề xuất hành động cụ thể để cải thiện."
            ), ""
        if goal == "product":
            base = (
                "MỤC TIÊU: TỰ CẢI THIỆN JAVIS hữu dụng hơn với người dùng.\n"
                "Đọc log hội thoại gần đây (Memory/conversations) + các agent/workflow trong Javis/ + ghi chú phản hồi. "
                "Nhận diện: người dùng hay vướng gì, yêu cầu lặp lại gì, thiếu agent/workflow/skill nào, chỗ nào gây khó. "
                "KHÔNG sửa code server.\n"
                + safety
            )
            if is_write:
                return base + (
                    "Thực hiện 1 cải tiến cụ thể: tạo/cải thiện 1 agent hoặc workflow trong Javis/ (đúng format frontmatter), "
                    "hoặc ghi 1 note đề xuất cải tiến UX/tính năng vào '05 - Projects'. Báo cáo NGẮN: cải tiến gì, file nào, vì sao."
                ), ""
            return base + (
                "CHẾ ĐỘ ĐỀ XUẤT - chỉ đọc, không ghi. Liệt kê 3-5 cải tiến giá trị nhất để Javis hữu dụng hơn (mỗi cái 1 dòng + lý do)."
            ), ""
        if goal == "custom":
            objective = (loop.get("body") or "").strip() or "Cải thiện vault theo cách hữu ích nhất bạn thấy."
            base = f"NHIỆM VỤ CỦA LOOP NÀY (làm ĐÚNG 1 lần mỗi vòng rồi dừng):\n{objective}\n{safety}"
            return base + ("Thực hiện 1 bước cụ thể cho nhiệm vụ trên rồi báo cáo ngắn (làm gì, chạm file nào)." if is_write
                           else "CHẾ ĐỘ ĐỀ XUẤT - chỉ đọc, không ghi file. Đề xuất 2-3 hành động cụ thể cho nhiệm vụ trên."), ""
        # goal == brain - làm dày bộ não
        if is_write:
            return (
                "VÒNG TỰ CẢI THIỆN (làm dày bộ não, chế độ TỰ LÀM).\n"
                "Chọn ĐÚNG 1 việc giá trị nhất: (1) INGEST 1 source unprocessed, (2) trả lời 1 _open-question, "
                "(3) sửa 1 lỗi Wiki (broken link/thiếu citation/orphan/trùng). TUÂN THỦ quy ước CLAUDE.md + cập nhật index.md & log.md.\n"
                + safety +
                "Báo cáo NGẮN: làm gì, chạm file nào. Nếu không có việc → 'Không có việc mới'."
            ), ""
        return (
            "VÒNG TỰ CẢI THIỆN (làm dày bộ não, chế độ ĐỀ XUẤT - chỉ đọc).\n"
            "Quét vault, liệt kê 3-5 việc giá trị nhất: source unprocessed, _open-questions mở, lỗi Wiki, task quá hạn. "
            "Mỗi việc 1 dòng '- [loại] mô tả → hành động'. Không có gì → 'Không có việc mới'."
        ), ""

    def _make_cli(self, loop: dict, cwd: str, sysprompt: Optional[str], for_verify: bool = False,
                  brain: str = "", agent_spec: Optional[dict] = None):
        """Dựng CLI cho 1 vòng loop.
        `agent_spec`: the model and effort of the assistant this round runs as (`_agent_model`); never for the
        verification run, which stays on the background model.
        - profile 'code' (nâng cao, chỉ đặt qua .md): Bash/Web + file, cwd=workspace, VẪN 0 MCP
          (fail-closed nếu không tạo được file MCP rỗng) - cho loop sửa mã repo.
        - MẶC ĐỊNH (mọi loop tạo qua form): file tools + MCP do Javis quản lý (POS/ads/lịch...).
          Loop ĐỌC được dữ liệu thật; ghi allowlist kèm 'mcp__<server>' để tool MCP gọi được.
          An toàn tiền/đơn dựa vào: (a) deny_tools per-server (apply_mcp gắn --disallowedTools),
          (b) chỉ dẫn cứng trong prompt, (c) mode suggest = chỉ tool đọc.
        - mode 'full' (TOÀN QUYỀN, chủ chủ động bật + đã đọc cảnh báo): allowlist = None
          → MỌI tool (file + Bash/Web + mọi tool MCP, trừ deny_tools per-server) để tự thao
          tác thật. Bước KIỂM CHỨNG (for_verify) LUÔN chạy readonly, không nới quyền."""
        mode = loop["mode"]
        if loop.get("account"):
            # C7: the account's own confined lane, at the loop's mode (the hub caps it at the account's levels too).
            # The verifier keeps its role and reads only.
            return account_background.AccountEngine(
                loop["account"], self.deps.brain_root(brain) if brain else cwd,
                "suggest" if for_verify else mode, "loop", role=sysprompt if for_verify else "")
        if loop["tools_profile"] == "code":
            mcpf = _empty_mcp_file()
            if not mcpf:
                return None   # không có file MCP rỗng → Bash + MCP ambient quá nguy hiểm, từ chối
            if for_verify:
                tools = list(self.deps.readonly_tools) + ["Bash"]   # Bash để chạy py_compile / node --check
            else:
                base = self.deps.safe_tools if mode in ("auto", "full") else self.deps.readonly_tools
                tools = list(base) + ["Bash", "WebFetch", "WebSearch"]
            cli = claude_engine(system_prompt=sysprompt, cwd=cwd, tag="loop", allowed_tools=tools)
            cli.mcp_config = mcpf
            cli.mcp_strict = True
            cli.disallowed_tools = ["Task"]
            # Issue 1981 (2026-12-02): the write-scope hook reads this level. Left unset, a code loop at Full access
            # counted as "a whitelist with no level" and could not write under Javis/. The verify step stays read-only.
            cli.javis_mode = "suggest" if for_verify else mode
        elif mode == "full" and not for_verify:
            # TOÀN QUYỀN: không giới hạn allowlist → mọi tool + mọi MCP. Vẫn tôn trọng
            # deny_tools per-server (apply_mcp đặt --disallowedTools) - chặn user đã chủ ý.
            cli = claude_engine(system_prompt=sysprompt, cwd=cwd, tag="loop", allowed_tools=None)
            if self.deps.apply_mcp:
                # allowed_tools=None ở NHÁNH NÀY = ungated = plugin in-process CÓ nạp
                # (claude_sdk_engine._mcp_servers: allowed_tools rỗng mới gọi _plugins_server()).
                # PHẢI truyền brain để cli.javis_vault đúng brain đang chạy - thiếu brain thì
                # plugin (vd javis_generate_image) không suy được vault, rơi về Brain Default.
                try:
                    self.deps.apply_mcp(cli, mode="full", brain=brain)   # hub nhận mode qua header X-Javis-Mode
                except TypeError:
                    self.deps.apply_mcp(cli)
            # KHÔNG _isolate: full mode chủ đích mở MCP + Bash. Không có apply_mcp (test) → vẫn None allowlist.
        elif loop.get("ambient_mcp") and not for_verify:
            # OPT-IN (frontmatter ambient_mcp: true, mode suggest/auto): loop THẤY LẠI connector
            # của máy (claude.ai: Gmail/Drive/lịch) như bản Popen cũ. Dùng nhánh KHÔNG gated
            # (allowed_tools=None) → engine SDK nạp setting_sources → connector ambient xuất hiện.
            # An toàn giữ nguyên: chặn CỨNG Bash/Web/Task; tool tiền/đơn đi qua hub vẫn khoá theo
            # mode (suggest = chỉ đọc). Connector gọi TRỰC TIẾP (ngoài hub) dựa vào kỷ luật prompt
            # như bản cũ - đây là đánh đổi user CHỦ ĐỘNG bật, không phải mặc định.
            cli = claude_engine(system_prompt=sysprompt, cwd=cwd, tag="loop", allowed_tools=None)
            if self.deps.apply_mcp:
                # Cũng ungated (allowed_tools=None) như nhánh full ở trên - PHẢI truyền brain
                # cùng lý do (plugin in-process cần javis_vault đúng).
                hub_mode = "auto" if mode == "auto" else "suggest"
                try:
                    self.deps.apply_mcp(cli, mode=hub_mode, brain=brain)
                except TypeError:
                    self.deps.apply_mcp(cli)
            base_deny = ["Bash", "WebFetch", "WebSearch", "Task"]
            cur = list(cli.disallowed_tools or [])
            cli.disallowed_tools = base_deny + [d for d in cur if d not in base_deny]
        else:
            base = self.deps.readonly_tools if for_verify else (
                self.deps.safe_tools if mode in ("auto", "full") else self.deps.readonly_tools)
            tools = list(base)
            # Thêm pattern MCP vào allowlist để loop GỌI được tool MCP (Bash/Web/Task vẫn ngoài list → chặn)
            if self.deps.mcp_allow_patterns:
                try:
                    tools += list(self.deps.mcp_allow_patterns() or [])
                except Exception:
                    pass
            cli = claude_engine(system_prompt=sysprompt, cwd=cwd, tag="loop", allowed_tools=tools)
            if self.deps.apply_mcp:
                # Hub ENFORCE quyền theo mode: suggest → chỉ đọc, auto → chặn danger (lớp cứng,
                # cộng thêm allowlist + prompt sẵn có). for_verify luôn coi như suggest.
                # Nhánh này GATED (allowed_tools=tools) nên plugin in-process KHÔNG nạp (_mcp_servers
                # trả sớm khi allowed_tools có giá trị) - truyền brain vẫn AN TOÀN + nhất quán,
                # phòng trường hợp allowlist sau này mở thêm pattern plugin.
                hub_mode = "suggest" if (for_verify or mode not in ("auto",)) else "auto"
                try:
                    self.deps.apply_mcp(cli, mode=hub_mode, brain=brain)
                except TypeError:
                    self.deps.apply_mcp(cli)   # deps cũ (test) không nhận mode
            else:
                _isolate(cli)              # không có hook (vd unit test) → giữ 0-MCP như cũ
        if for_verify and mode == "full":
            cli.javis_reads_free = True      # a Full-access round may leave its work outside the brain
        if agent_spec and not for_verify and self.deps.aux_swap_spec:
            # The assistant's own model at its own effort first, then the usage order's fallbacks at their own settings.
            return self.deps.aux_swap_spec(cli, mode, "loop", agent_spec)
        cli = aux_engine.apply(self.deps, cli, mode=("suggest" if for_verify else mode), tag="loop")
        return cli

    async def _agent_model(self, brain: str, slug: str) -> Optional[dict]:
        """{provider, model, reasoning} of the assistant a loop round runs as, None to keep the background model."""
        if not (slug and self.deps.agent_job_spec and self.deps.aux_swap_spec):
            return None
        try:
            # Worker thread: it reads the assistant's file, like build_agent_prompt (2026-11-09).
            spec = await asyncio.to_thread(self.deps.agent_job_spec, brain, slug)
        except Exception as e:  # noqa: BLE001 - the round still runs, on the background model
            print(f"[loops] assistant '{slug}' model unreadable, background model: {type(e).__name__}: {e}",
                  file=sys.stderr)
            return None
        return spec if isinstance(spec, dict) and spec.get("provider") else None

    def _chay_nen(self, brain: str, slug: str, reason: str) -> None:
        async def _run():
            try:
                await self.run_cycle(brain, slug, reason)
            except Exception as e:
                print(f"[loop] {slug} chạy nền lỗi: {type(e).__name__}: {e}", file=sys.stderr)

        t = asyncio.get_running_loop().create_task(_run())
        self._viec_nen.add(t)
        t.add_done_callback(self._viec_nen.discard)

    async def cho_viec_nen(self) -> None:
        """Đợi vòng loop đang chạy nền xong (test và lúc tắt máy chủ)."""
        while self._viec_nen:
            await asyncio.gather(*list(self._viec_nen), return_exceptions=True)

    async def run_cycle(self, brain: str, slug: str, reason: str = "manual") -> dict:
        """1 vòng của 1 loop: dựng prompt theo goal → chạy CLI cô lập → (mode auto) kiểm chứng
        độc lập 'giả định SAI' → ghi log + cập nhật state. Giữ nguyên khung bản gốc."""
        if self.lock.locked():
            return {"ok": False, "error": localefmt.chu("Đang chạy một vòng khác", "Another cycle is running")}
        async with self.lock:
            loop = self.get_loop(brain, slug)
            if not loop:
                return {"ok": False, "error": localefmt.chu(f"Không tìm thấy loop '{slug}'", f"Loop '{slug}' not found")}
            self._running = (str(Path(self.deps.brain_root(brain)).resolve()), slug)
            try:
                # #1165: memories this loop writes are not stamped with a chat open at the same time.
                with memory_control.background_writer(self.deps.brain_root(brain), loop.get("mode") or "full"):
                    # Scored per loop (job_scorecard.py): its verify run is what tells a model that is too
                    # weak for THIS loop from one that is enough.
                    with job_scorecard.run(f"loop:{slug}@{brain}", "loop", str(loop.get("name") or slug)[:80]):
                        # A loop is background work, never the owner's chat, even when "Run now" starts it from the
                        # dashboard: owner-only tools such as the Mine tab read the turn (29/11/2026).
                        _turn = turn_context.make("loop")
                        _turn["brain"] = str(brain or "")   # E4a: usage lines name the brain the loop ran in
                        _turn.update(assistant=loop.get("agent", ""), job_chat=loop.get("owner_chat", ""),
                                     origin_chat=loop.get("origin_chat", ""), by_bot=loop.get("bot_id", ""))
                        if loop.get("account"):
                            # C7: an account's loop runs as that account, after the hold check of every round
                            # (open, same account record, level "loop", its own Sub Brain). Held: paused with the
                            # reason, never run with the owner's reach.
                            held = await asyncio.to_thread(account_background.hold_reason, loop["account"], "loop",
                                                           self.deps.brain_root(brain), loop.get("account_since"))
                            if held:
                                self._update_state(brain, slug, auto_paused_reason=held)
                                return {"ok": False, "error": held, "auto_paused": True}
                            identity.stamp_turn(_turn, identity.user(loop["account"], "system"),
                                                self.deps.brain_root(brain))
                        install_ping.poke("activity")   # a turn begins: real activity for the daily install count
                        tok = turn_context.bind(_turn)
                        try:
                            return await self._run_cycle_inner(brain, slug, loop, reason)
                        finally:
                            turn_context.reset(tok)
            finally:
                self._running = None

    async def _run_cycle_inner(self, brain: str, slug: str, loop: dict, reason: str) -> dict:
        vault_root = self.deps.brain_root(brain)
        goal, mode = loop["goal"], loop["mode"]
        today = _today()

        # Run now thủ công = user chủ động → xoá auto-pause + reset chuỗi lỗi
        st0 = self.read_state(brain).get(slug, {})
        if reason == "manual" and (st0.get("auto_paused_reason") or st0.get("fail_streak")):
            self._update_state(brain, slug, auto_paused_reason="", fail_streak=0)

        def _finish(summary: str, verify_line: str, failed: bool) -> dict:
            st = self.read_state(brain).get(slug, {})
            runs = (int(st.get("runs_today", 0)) if st.get("day") == today else 0) + 1
            streak = (int(st.get("fail_streak", 0)) + 1) if failed else 0
            patch = {
                "last_run": time.time(), "last_summary": summary[:1000],
                "last_status": verify_line or ("lỗi" if failed else "ok"),
                "runs_today": runs, "day": today, "fail_streak": streak,
            }
            paused_now = False
            if streak >= 3 and not st.get("auto_paused_reason"):
                patch["auto_paused_reason"] = (f"Tự tạm dừng {_now_vn().strftime('%d/%m %H:%M')}: "
                                               "3 lần lỗi/kiểm chứng không đạt liên tiếp")
                paused_now = True
            self._update_state(brain, slug, **patch)
            if slug == LEGACY_SLUG:
                self._sync_legacy_state(patch)
            title = f"{slug} · loop ({goal}/{mode}) - {reason}"
            body = summary + (f"\n\n**Kiểm chứng:** {verify_line}" if verify_line else "")
            if paused_now:
                body += f"\n\n⚠ **{patch['auto_paused_reason']}** - bật lại hoặc bấm Chạy ngay để tiếp tục."
            self._log_append(brain, {"title": title, "body": body})
            # BÁO CÁO mỗi vòng cho NGƯỜI YÊU CẦU loop (mặc định của Javis; đặt notify: false
            # trong frontmatter để tắt loop nào quá ồn). owner_chat rỗng → Javis Core của brain loop
            # (0.186.0; trước đây là ID Telegram đầu tiên).
            report_sent = False
            # Thẻ cho khung chat web (dashboard/chat-viec.js, 0.64.49): dòng đầu thẻ đã nói
            # trạng thái và tên loop, nên bản web bỏ câu đầu có emoji.
            viec = {"kind": "loop", "id": slug, "title": str(loop.get("name") or slug)[:160],
                    "status": "blocked" if paused_now else ("failed" if failed else "done")}
            bat_lai = localefmt.chu(" - bật lại hoặc bấm Chạy ngay để tiếp tục.",
                                    " - turn it back on or press Run now to continue.")
            # C7: an account's loop reports to that account only (its chat and bell), never to the owner.
            to_acct = ({"user_id": loop["account"]} if loop.get("account") and self.deps.report
                       and _accepts(self.deps.report, "user_id") else {})
            if loop.get("notify", True) and self.deps.report:
                head = "⚠" if failed else "✅"
                parts = [localefmt.chu(f"{head} Loop '{loop['name']}' vừa chạy ({reason}).",
                                      f"{head} Loop '{loop['name']}' just ran ({reason}).")]
                if summary:
                    parts.append(summary[:1500])
                if verify_line:
                    parts.append(localefmt.chu("Kiểm chứng: ", "Verification: ") + verify_line)
                if paused_now:
                    parts.append("⚠ " + patch["auto_paused_reason"] + bat_lai)
                try:
                    # Telegram là kênh chữ thuần: lọc khối JAVIS_METRICS/JAVIS_ASK trước khi báo,
                    # kẻo lộ nguyên cụm "<!-- JAVIS_...: ... -->" (system prompt loop dùng chung
                    # CLAUDE.md nên có thể sinh các khối này).
                    #
                    # `quiet` cho vòng chạy TRÓT LỌT: tin vẫn về đủ kênh (khung chat đã giao
                    # việc, Telegram/Zalo) và vẫn vào hòm thư, chỉ không nổi chấm đỏ trên
                    # chuông và không rung thông báo đẩy. Một loop chạy 15 phút một lần mà
                    # vòng nào cũng đẩy một thông báo lên điện thoại thì người dùng tắt hẳn
                    # thông báo - lúc đó cái đáng báo (loop hỏng, loop tự tạm dừng) cũng mất
                    # theo. Đây đúng luật việc Kanban đã theo từ 01/09/2026: chỉ thứ CẦN
                    # người dùng ra tay mới được kêu.
                    # 0.186.0: the loop's own brain (an empty owner_chat lands in that brain's Javis Core) and a key
                    # per run, so a retried report is filed once.
                    kw = {}
                    if _accepts(self.deps.report, "brain"):
                        kw = {"brain": vault_root, "dedup": f"loop:{vault_root}:{slug}:{patch['last_run']}"}
                    # #2184: a JAVIS_ASK / JAVIS_CARD buttons block becomes tap buttons on the owner's Telegram.
                    btns = channel_context.reply_buttons("\n\n".join(parts))
                    if btns and _accepts(self.deps.report, "buttons"):
                        kw["buttons"] = btns
                    asyncio.create_task(self.deps.report(
                        loop.get("owner_chat", ""),
                        channel_context.strip_control_blocks("\n\n".join(parts)),
                        quiet=not (failed or paused_now), viec=viec,
                        web=channel_context.strip_control_blocks("\n\n".join(parts[1:]) or parts[0]), **kw, **to_acct))
                    report_sent = True
                except Exception:
                    pass
            # Auto-pause: broadcast tới MỌI admin (sự kiện an toàn hiếm). Bỏ nếu báo-mỗi-vòng đã
            # gửi chủ loop rồi (tránh nhắn trùng ở setup 1 người dùng).
            # C7: an account's loop is not handed to the owner's incident desk or broadcast to admins: its report
            # above already went to the account.
            if paused_now and self.deps.incident_hook and not loop.get("account"):
                try:
                    self.deps.incident_hook("loop", f"{vault_root}::{slug}", brain=vault_root,
                                            title=str(loop.get("name") or slug), error=summary[:1500],
                                            request=str(loop.get("body") or "")[:1500],
                                            chat=str(loop.get("owner_chat") or ""))
                except Exception:
                    pass
            if paused_now and self.deps.notify and not report_sent and not loop.get("account"):
                try:
                    asyncio.create_task(self.deps.notify(
                        localefmt.chu(f"⚠ Loop '{loop['name']}' ({slug}) đã tự tạm dừng sau 3 lần lỗi liên tiếp. "
                                      "Mở trang Việc định kỳ để xem log.",
                                      f"⚠ Loop '{loop['name']}' ({slug}) paused itself after 3 failures in a row. "
                                      "Open the Recurring work page to see the log.")))
                except Exception:
                    pass
            return {"ok": not failed, "summary": summary, "verify": verify_line,
                    "auto_paused": bool(patch.get("auto_paused_reason") or (st.get("auto_paused_reason") and not paused_now))}

        # Workspace: vault (mặc định) | đường dẫn tuyệt đối (loop code)
        if loop["workspace"] and loop["workspace"] != "vault":
            ws = Path(loop["workspace"])
            if not ws.is_dir():
                return _finish(f"Lỗi: workspace '{loop['workspace']}' không tồn tại", "", True)
            cwd = str(ws)
        else:
            cwd = vault_root

        prompt, skip = await self._build_prompt(loop)
        if skip:
            self._log_append(brain, {"title": f"{slug} · loop ({goal}/{mode}) - {reason}", "body": skip})
            # KHÔNG ghi day (skip không tiêu quota ngày): ghi day mà không reset runs_today
            # sẽ gán số đếm hôm QUA cho hôm nay → chặn nhầm max_runs_per_day cả ngày.
            self._update_state(brain, slug, last_run=time.time(), last_summary=skip[:200],
                               last_status="no-data")
            return {"ok": True, "summary": skip}
        # Read the tail BEFORE this round is logged, so it holds earlier rounds only.
        prompt += self._previous_rounds_block(brain, slug)

        sysprompt, as_agent = None, ""
        if loop.get("agent") and self.deps.build_agent_prompt:
            # made in a partner chat -> this round runs as that assistant. Assistant gone -> plain Javis.
            try:
                sysprompt = await asyncio.to_thread(self.deps.build_agent_prompt, brain, loop["agent"])
                as_agent = loop["agent"]
            except Exception as _e:
                print(f"[loops] {slug}: assistant '{loop['agent']}' unavailable, running as Javis: "
                      f"{type(_e).__name__}: {_e}", file=sys.stderr)
        if sysprompt is None:
            # 2026-11-09: built on a worker thread. It reads every skill, agent and plugin of the brain; on the event loop it
            # froze the whole server for 2 to 5 s on the owner's VPS (GET /health/loop).
            sysprompt = await asyncio.to_thread(self.deps.build_system_prompt, brain)
        agent_spec = await self._agent_model(brain, as_agent) if as_agent else None
        if agent_spec:
            gcli = self._make_cli(loop, cwd, sysprompt, brain=brain, agent_spec=agent_spec)
        else:
            gcli = self._make_cli(loop, cwd, sysprompt, brain=brain)
        if gcli is None:
            return _finish("Lỗi: không tạo được file MCP rỗng để cô lập (profile code từ chối chạy)", "", True)
        if not gcli.is_available():
            return {"ok": False, "error": localefmt.chu("Claude CLI chưa cài", "Claude CLI is not installed")}
        # Trần thời gian như mọi việc nền khác (Kanban, nhắc hẹn): không có thì một vòng treo
        # là treo tới khi tắt máy chủ.
        try:
            gcli.max_wall_s = aux_engine.bg_max_wall_s()
        except Exception:
            pass
        summary = ""
        # Engine nổ giữa chừng (mất mạng, CLI chết) phải thành một vòng "Lỗi:" có ghi log và
        # tính vào fail_streak. Bản trước để exception thoát ra khỏi run_cycle: state không được
        # cập nhật, `_pick_due` chọn lại đúng loop này ở tick kế tiếp, lặp vô hạn, không báo ai.
        try:
            async for ev in gcli.query(prompt):
                if ev["type"] == "final":
                    summary = ev.get("content", "") or summary
                elif ev["type"] == "error":
                    summary = "Lỗi: " + ev["content"][:200]
        except Exception as _e:
            summary = f"Lỗi: {type(_e).__name__}: {_e}"[:200]
        if as_agent and summary and not summary.startswith("Lỗi:") and self.deps.finish_agent_run:
            try:
                summary = self.deps.finish_agent_run(brain, as_agent, str(loop.get("body") or ""), summary)
            except Exception as _e:
                print(f"[loops] {slug}: assistant run log failed: {type(_e).__name__}: {_e}", file=sys.stderr)

        verify_line, verify_failed = "", False
        if mode in ("auto", "full") and summary and not summary.startswith("Lỗi:") \
                and "không có việc mới" not in summary.lower():
            # Independent, read-only check of the round against the six criteria (verify_rubric.py) and this loop's focus.
            vcli = self._make_cli(loop, cwd, verify_rubric.LOOP_VERIFIER_ROLE, for_verify=True, brain=brain)
            if vcli is not None:
                focus = verify_rubric.loop_focus(loop["tools_profile"], goal, mode)
                vprompt = verify_rubric.loop_verifier(summary, focus)
                v_out = ""
                async for ev in vcli.query(vprompt):
                    if ev["type"] == "final":
                        v_out = ev.get("content", "") or v_out
                vm = re.search(r"\{.*\}", v_out, re.DOTALL)
                if vm:
                    try:
                        vj = json.loads(vm.group(0))
                        verify_failed = not vj.get("pass")
                        verify_line = ("✓ Đạt" if vj.get("pass") else "✗ Chưa đạt") + ": " + str(vj.get("reason", ""))
                    except json.JSONDecodeError:
                        verify_line = "Kiểm chứng: không parse được"

        failed = (not summary) or summary.startswith("Lỗi:") or verify_failed
        _score = job_scorecard.active()
        if _score:
            if verify_failed:
                _score.fail(job_scorecard.CAUSE_MODEL, verify_line[:120])      # the work did not pass its own check
            elif failed:
                _score.fail(job_scorecard.CAUSE_OTHER, (summary or "không phản hồi")[:120])
            else:
                _score.ok()
        return _finish(summary or "Lỗi: fork không phản hồi", verify_line, failed)

    # ══════════════════════ helpers cho API/automations ══════════════════════

    def loop_view(self, brain: str, lp: dict, st_all: Optional[dict] = None) -> dict:
        """Định nghĩa + state + next_run + running - cho GET /loops và tab Lịch."""
        st = (st_all if st_all is not None else self.read_state(brain)).get(lp["slug"], {})
        today = _today()
        last_run = float(st.get("last_run", 0))
        running = bool(self._running and self._running[1] == lp["slug"]
                       and self._running[0] == str(Path(self.deps.brain_root(brain)).resolve()))
        return {
            **lp,
            "last_run": last_run,
            "last_summary": st.get("last_summary", ""),
            "last_status": st.get("last_status", ""),
            "runs_today": int(st.get("runs_today", 0)) if st.get("day") == today else 0,
            "fail_streak": int(st.get("fail_streak", 0)),
            "auto_paused_reason": st.get("auto_paused_reason", ""),
            "next_run": (last_run + lp["interval_min"] * 60) if (lp["enabled"] and not st.get("auto_paused_reason")) else 0,
            "running": running,
        }

    def toggle(self, brain: str, slug: str) -> Optional[dict]:
        lp = self.get_loop(brain, slug)
        if not lp:
            return None
        lp["enabled"] = not lp["enabled"]
        if lp["enabled"]:   # bật lại = user chủ động → xoá auto-pause
            self._update_state(brain, slug, auto_paused_reason="", fail_streak=0)
        self.save_loop(brain, lp)
        self.register_brain(brain)
        return lp

    # ══════════════════════ API router ══════════════════════

    def _make_router(self) -> APIRouter:
        router = APIRouter()

        # ---------- API mới /loops/* ----------

        @router.get("/loops")
        def loops_list(brain: str = Query("brain")):
            self.ensure_migrated()
            st_all = self.read_state(brain)
            loops = [self.loop_view(brain, lp, st_all) for lp in self.list_loops(brain)]
            if loops:
                # brain có loop (kể cả loop do CHAT ghi file trực tiếp) → đăng ký cho scheduler
                self.register_brain(brain)
            return {"loops": loops, "running": self.lock.locked(),
                    "running_slug": self._running[1] if self._running else ""}

        @router.post("/loops")
        async def loops_save(
            name: str = Form(...), slug: str = Form(""), enabled: str = Form(None),
            goal: str = Form(None), mode: str = Form("full"), interval_min: str = Form("60"),
            workspace: str = Form(None), tools_profile: str = Form(None),
            quiet_hours: str = Form(None), max_runs_per_day: str = Form(None),
            owner_chat: str = Form(None), notify: str = Form(None),
            body: str = Form(""), brain: str = Form("brain"),
        ):
            self.ensure_migrated()
            if mode not in ("suggest", "auto", "full"):
                return {"ok": False, "error": localefmt.chu("mode phải là suggest, auto hoặc full", "mode must be suggest, auto or full")}
            # Tra loop cũ theo slug NGUYÊN VĂN trước (stem tự do, vd tiếng Việt user tự đặt),
            # rồi mới thử bản ascii - để "Sửa" ghi đè đúng file gốc thay vì fork bản sao.
            raw = (slug or name).strip()
            old = self.get_loop(brain, raw) or self.get_loop(brain, _ascii_slug(raw))
            s = old["slug"] if old else _ascii_slug(raw)
            # Form đơn giản (Tên + Mô tả) KHÔNG gửi goal/workspace/tools_profile/quiet/maxruns →
            # giữ giá trị loop cũ (sửa), hoặc mặc định an toàn (tạo mới: goal=custom = freeform).
            goal = goal or (old["goal"] if old else "custom")
            if goal not in GOALS:
                return {"ok": False, "error": localefmt.chu(f"goal phải là 1 trong {'/'.join(GOALS)}", f"goal must be one of {'/'.join(GOALS)}")}
            tools_profile = tools_profile or (old["tools_profile"] if old else "vault-safe")
            if tools_profile not in ("vault-safe", "code"):
                return {"ok": False, "error": localefmt.chu("tools_profile phải là vault-safe hoặc code", "tools_profile must be vault-safe or code")}
            workspace = workspace if workspace is not None else (old["workspace"] if old else "vault")
            ws = (workspace or "vault").strip() or "vault"
            if ws != "vault" and not Path(ws).is_dir():
                return {"ok": False, "error": localefmt.chu(f"workspace '{ws}' không tồn tại", f"workspace '{ws}' does not exist")}
            if quiet_hours is None:
                quiet_hours = old["quiet_hours"] if old else ""
            if max_runs_per_day is None:
                max_runs_per_day = str(old["max_runs_per_day"]) if old else "0"
            try:
                iv = max(5, int(interval_min or 60))
            except ValueError:
                iv = 60
            try:
                mr = max(0, int(max_runs_per_day or 0))
            except ValueError:
                mr = 0
            en = (enabled in ("1", "true", "True", "on")) if enabled is not None \
                else bool(old and old["enabled"])
            # owner_chat: web KHÔNG gửi → giữ của loop cũ, hoặc rỗng (→ báo ID Telegram đầu tiên).
            oc = owner_chat if owner_chat is not None else (old["owner_chat"] if old else "")
            nf = (notify in ("1", "true", "True", "on", "yes")) if notify is not None \
                else (bool(old["notify"]) if old else True)
            loop = self.save_loop(brain, {
                "slug": s, "name": name.strip() or s, "enabled": en, "goal": goal, "mode": mode,
                "interval_min": iv, "workspace": ws, "tools_profile": tools_profile,
                "quiet_hours": quiet_hours.strip(), "max_runs_per_day": mr,
                "owner_chat": (oc or "").strip(), "notify": nf, "body": body,
                "bot_id": old["bot_id"] if old else "",
                "agent": old["agent"] if old else "",
                "origin_chat": old.get("origin_chat", "") if old else "",
                # C7: an account's loop stays the account's when the owner edits it (it never becomes the owner's).
                "account": old.get("account", "") if old else "",
                "account_since": old.get("account_since", 0) if old else 0,
            })
            self.register_brain(brain)
            return {"ok": True, "loop": self.loop_view(brain, loop)}

        @router.post("/loops/toggle")
        async def loops_toggle(slug: str = Form(...), brain: str = Form("brain")):
            self.ensure_migrated()
            lp = self.toggle(brain, slug)
            if not lp:
                return {"ok": False, "error": "not found"}
            return {"ok": True, "enabled": lp["enabled"],
                    "status": "active" if lp["enabled"] else "paused"}

        @router.post("/loops/delete")
        async def loops_delete(slug: str = Form(...), brain: str = Form("brain")):
            if not self.delete_loop(brain, slug):
                return {"ok": False, "error": "not found"}
            return {"ok": True}

        @router.post("/loops/move")
        async def loops_move(slug: str = Form(...), from_brain: str = Form(...),
                             to_brain: str = Form(...)):
            self.ensure_migrated()
            return self.move_loop(from_brain, to_brain, slug)

        @router.post("/loops/run-now")
        async def loops_run_now(slug: str = Form(...), brain: str = Form("brain")):
            if self.lock.locked():
                return {"ok": False, "error": localefmt.chu("Đang chạy một vòng khác", "Another cycle is running")}
            if not self.get_loop(brain, slug):
                return {"ok": False, "error": "not found"}
            self.register_brain(brain)
            asyncio.create_task(self.run_cycle(brain, slug, "manual"))
            return {"ok": True, "started": True}

        @router.get("/loops/log")
        async def loops_log(brain: str = Query("brain"), slug: str = Query(""), limit: int = Query(10)):
            # Performance (2026-11-05): reading the log files runs in a worker thread, not on the event loop.
            entries = await asyncio.to_thread(self._read_log_entries, brain, slug, limit)
            return {"entries": entries,
                    "running": self.lock.locked(),
                    "running_slug": self._running[1] if self._running else ""}

        @router.post("/loops/stop")
        async def loops_stop():
            return {"ok": True, "cancelled": cancel_all("loop")}

        # ---------- Shim /loop/* cũ (trỏ về loop legacy vong-lap-goc) ----------

        @router.get("/loop/config")
        async def loop_config_get():
            self.ensure_migrated()
            cfg = self.read_config()
            nxt = cfg["last_run"] + max(5, int(cfg.get("interval_min", 60))) * 60 if cfg.get("enabled") else 0
            cfg["next_run"] = nxt
            cfg["running"] = self.lock.locked()
            return cfg

        @router.post("/loop/config")
        async def loop_config_set(
            enabled: str = Form(None), mode: str = Form(None), goal: str = Form(None),
            interval_min: str = Form(None), brain: str = Form(None), custom_goal: str = Form(None),
        ):
            cfg = self.read_config()
            if custom_goal is not None:
                cfg["custom_goal"] = custom_goal
            if enabled is not None:
                cfg["enabled"] = enabled in ("1", "true", "True", "on")
            if mode in ("suggest", "auto", "full"):
                cfg["mode"] = mode
            if goal in GOALS:
                cfg["goal"] = goal
            if interval_min is not None:
                try:
                    cfg["interval_min"] = max(5, int(interval_min))
                except ValueError:
                    pass
            if brain:
                cfg["brain"] = brain
            self.write_config(cfg)
            return {"ok": True, "config": cfg}

        @router.post("/loop/run-now")
        async def loop_run_now():
            if self.lock.locked():
                return {"ok": False, "error": localefmt.chu("Đang chạy", "Already running")}
            self.ensure_migrated()
            brain = self._read_legacy_raw().get("brain") or "brain"
            if not self.get_loop(brain, LEGACY_SLUG):
                return {"ok": False, "error": localefmt.chu(f"Chưa có loop {LEGACY_SLUG}", f"Loop {LEGACY_SLUG} does not exist yet")}
            asyncio.create_task(self.run_cycle(brain, LEGACY_SLUG, "manual"))
            return {"ok": True, "started": True}

        @router.post("/loop/stop")
        async def loop_stop():
            return {"ok": True, "cancelled": cancel_all("loop")}

        @router.get("/loop/log")
        async def loop_log(brain: str = Query("brain"), limit: int = Query(10)):
            return {"entries": self._read_log_entries(brain, "", limit), "running": self.lock.locked()}

        return router


def register(app, deps: LoopDeps) -> LoopFeature:
    """Tạo LoopFeature, gắn router /loops/* + shim /loop/* vào app, trả feature cho main giữ shim."""
    feat = LoopFeature(deps)
    app.include_router(feat.router)
    return feat
