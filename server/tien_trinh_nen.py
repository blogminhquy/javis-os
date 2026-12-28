"""Tiến trình nền do engine bỏ lại: Javis nhận theo dõi, xong thì tự báo và tự làm tiếp (0.64.66).

Vì sao có file này
==================
Chủ repo báo 2026-09-27, kèm nguyên đoạn chat: nhờ Javis làm video, Javis trả lời "Đang render
nền, xong mình ghép tiếng và gửi video" rồi im. Video render xong lúc 14:57 mà phải tới 16:14,
khi chủ hỏi "xong video chưa", Javis mới biết.

Gốc rễ: engine có shell (Codex, Grok Build, Antigravity) tự bật lệnh dài chạy ngầm (`cmd &`,
`nohup cmd &`) rồi kết thúc lượt. Javis chỉ biết tự báo về cho việc Kanban, loop và nhắc hẹn.
Một tiến trình do engine tự bật thì Javis không hề biết nó tồn tại, nên không có gì đánh thức
khung chat khi nó xong. Còn lời hứa "xong mình gửi" là lời của model, không có cơ chế nào đứng
sau.

Cách làm
========
Engine CLI được chạy với `start_new_session=True`, nên mọi tiến trình con của nó, kể cả con
chạy ngầm bằng `&` hay `nohup`, nằm chung NHÓM tiến trình có mã bằng pid của engine. Engine
thoát rồi mà nhóm đó còn sống nghĩa là engine đã bỏ lại việc chạy ngầm. Không cần đoán qua lời
model, không cần model nhớ gọi tool nào: đây là sự thật đọc từ hệ điều hành.

  1. Engine ghi pid của mình theo tag lượt (`ghi_nhom`).
  2. Hết lượt, `nhan_nuoi_theo_tag` xem nhóm nào còn sống và nhận theo dõi.
  3. Một vòng lặp nền (`_vong_theo_doi`) hỏi hệ điều hành mỗi vài giây; nhóm chết hết là việc
     xong. Gọi `_KHI_XONG` do main đặt: báo về đúng khung chat + hòm thư + thông báo đẩy, và nếu
     cần thì mở một lượt nối tiếp trong cùng phiên để làm nốt (ghép tiếng, kiểm tra, gửi file).

Lượt nối tiếp chạy khi: model đã dặn rõ bằng tool `javis_job` op=then, HOẶC câu trả lời của
lượt vừa rồi có hứa "xong em làm tiếp/gửi" (bộ bắt lời hứa của background_status). Nhờ vậy lời
hứa của model thành sự thật, thay vì chỉ bị dán nhãn là hứa suông.

Giới hạn có chủ ý
=================
- Chỉ POSIX. Windows không có nhóm tiến trình kiểu này; ở đó mọi hàm là no-op an toàn.
- Tiến trình tự `setsid` thoát khỏi nhóm thì không theo dõi được. Hiếm với lệnh render/build.
- Không biết mã thoát của tiến trình nhận nuôi (nó không phải con của máy chủ). Thay vào đó
  liệt kê file mới sinh trong thư mục làm việc, là thứ người dùng thật sự cần thấy.
- Theo dõi tối đa `TRAN_THEO_DOI` giây. Quá đó thì báo "vẫn chạy, ngừng theo dõi" chứ không
  treo mãi (một dev server bị bỏ lại sẽ không bao giờ tự thoát). Việc đó vẫn dừng được (issue
  2139): lúc ngừng theo dõi, sổ ghi dấu các tiến trình của nhóm (pid kèm thời điểm khởi động),
  nên sau này chỉ dừng đúng nhóm đó, không dừng nhầm nhóm khác mượn lại mã nhóm cũ.
- Lượt nối tiếp có trần độ sâu `TRAN_NOI_TIEP`: lượt nối tiếp lại bỏ việc nền mới là bình thường
  (render xong thì ghép tiếng), nhưng không được thành vòng lặp vô tận.

Module KHÔNG import main hay FastAPI: chỉ os/asyncio, để test được bằng tiến trình thật.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import signal
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional

import localefmt
import turn_context

try:
    import config as _cfg
    _STATE_DIR = Path(_cfg.STATE_DIR)
except Exception:          # chạy lẻ trong test
    _STATE_DIR = Path(os.getenv("JAVIS_STATE_DIR", str(Path(__file__).parent)))

POSIX = os.name != "nt"

# Nhịp hỏi hệ điều hành. Vài giây là đủ: người dùng chờ phút, không chờ mili giây.
NHIP_GIAY = 3.0
# Theo dõi tối đa bao lâu cho một việc (render dài nhất thường vài chục phút).
TRAN_THEO_DOI = 6 * 3600
# Độ sâu tối đa của chuỗi lượt nối tiếp.
TRAN_NOI_TIEP = 3
# Lời dặn "khi xong thì làm gì" đặt trong lượt mà hết lượt không có việc nào để gắn thì bỏ.
TUOI_LOI_DAN = 3600
# Số file mới liệt kê trong báo cáo.
TRAN_FILE_MOI = 6

_FILE = _STATE_DIR / "tien_trinh_nen.json"
_KHOA = threading.Lock()

_NHOM_THEO_TAG: Dict[str, List[int]] = {}      # tag lượt -> pid engine (= mã nhóm)
_VIEC: Dict[str, dict] = {}                     # mã việc -> bản ghi
_LOI_DAN: Dict[str, dict] = {}                  # chat_id -> {"text", "ts"} (javis_job op=then)
_KHI_XONG: Optional[Callable[[dict], Any]] = None
_VONG: Optional[asyncio.Task] = None
# The server's event loop, where the watcher runs. Remembered so a job registered from a worker
# thread (javis_terminal background=true runs in asyncio.to_thread) can still start the watcher.
_LOOP: Optional[asyncio.AbstractEventLoop] = None


# ---------------------------------------------------------------------------------------
# Hệ điều hành
# ---------------------------------------------------------------------------------------
def nhom_con_song(pgid: int) -> bool:
    """Còn ÍT NHẤT MỘT tiến trình ĐANG CHẠY trong nhóm không. Tín hiệu 0 không gửi gì, chỉ hỏi.

    Tiến trình đã chết mà chưa ai dọn (zombie, trạng thái Z) vẫn làm killpg(0) thành công. Máy
    thật có tiến trình số 1 dọn chúng (tini trong Docker, systemd, launchd), nhưng một container
    chạy thẳng uvicorn làm PID 1 thì không: khi đó việc đã xong mà Javis tưởng còn chạy mãi. Nên
    có /proc thì hỏi thêm trạng thái từng thành viên, chỉ tính người còn sống thật.
    """
    if not POSIX or not pgid:
        return False
    try:
        os.killpg(int(pgid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass                 # có tiến trình, chỉ là không phải của mình để gửi tín hiệu
    except Exception:
        return False
    if not Path("/proc").is_dir():
        return True
    tv = _thanh_vien(pgid)
    return (not tv) or any(m.get("state") != "Z" for m in tv)


def _thanh_vien(pgid: int) -> List[dict]:
    """Các tiến trình còn sống của nhóm: pid, lệnh, thư mục làm việc. Best-effort.

    Đọc /proc khi có (Linux, kể cả container slim không có `ps`), không có thì hỏi `ps`
    (macOS). Hỏng cả hai thì trả rỗng: mô tả là để đọc cho dễ, không phải điều kiện theo dõi.
    """
    out: List[dict] = []
    proc = Path("/proc")
    if proc.is_dir():
        for d in proc.iterdir():
            if not d.name.isdigit():
                continue
            try:
                stat = (d / "stat").read_text()
                # "pid (comm) state ppid pgrp ..." - comm có thể chứa dấu cách và ngoặc.
                sau = stat[stat.rindex(")") + 2:].split()
                if int(sau[2]) != int(pgid):
                    continue
                cmd = (d / "cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace").strip()
                # Tiến trình vừa fork chưa kịp exec thì cmdline rỗng: lấy tên trong ngoặc của stat.
                if not cmd:
                    cmd = stat[stat.index("(") + 1:stat.rindex(")")]
                try:
                    cwd = os.readlink(str(d / "cwd"))
                except Exception:
                    cwd = ""
                out.append({"pid": int(d.name), "cmd": cmd, "cwd": cwd, "state": sau[0],
                            "ppid": int(sau[1]), "start": sau[19]})
            except Exception:
                continue
        return out
    try:
        # ppid too (#2446): without it every member counts as a root in is_engine_helper, so a tool helper's own
        # plain child (a `sleep`, a `cat` the wrapper waits on) made the whole group look like the owner's work.
        r = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,pgid=,stat=,command="], capture_output=True,
                           text=True, timeout=5,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        for dong in r.stdout.splitlines():
            parts = dong.split(None, 4)
            if len(parts) >= 4 and parts[2].isdigit() and int(parts[2]) == int(pgid):
                out.append({"pid": int(parts[0]), "ppid": int(parts[1]) if parts[1].isdigit() else 0,
                            "state": parts[3][:1], "cmd": parts[4] if len(parts) > 4 else "", "cwd": ""})
    except Exception:
        pass
    return out


_VO_VI = re.compile(r"^(/\S*/)?(sh|bash|zsh|dash|nohup|env|timeout|sleep)$")


def mo_ta_lenh(members: List[dict]) -> str:
    """Một dòng người đọc hiểu được: lệnh "thật" nhất của nhóm, bỏ qua lớp vỏ sh/nohup."""
    tot = ""
    for m in members:
        cmd = str(m.get("cmd") or "").strip()
        # Claude Code's Bash tool wraps the command ("bash -c source <snapshot> ... eval '<cmd>' ..."): show <cmd>.
        inner = _EVAL_INNER.search(cmd) if _CLAUDE_SHELL.search(cmd) else None
        if inner and inner.group(1).strip():
            cmd = inner.group(1).strip()
        if not cmd:
            continue
        dau = cmd.split()[0]
        if not tot or (_VO_VI.match(tot.split()[0]) and not _VO_VI.match(dau)):
            tot = cmd
    tot = re.sub(r"\s+", " ", tot)
    return (tot[:157] + "...") if len(tot) > 160 else tot


def file_moi(thu_muc: str, tu_luc: float, tran: int = TRAN_FILE_MOI) -> List[str]:
    """File được ghi SAU `tu_luc` trong thư mục làm việc (sâu 2 tầng), mới nhất trước.

    Bỏ file ẩn, thư mục ẩn và file tạm hay gặp của trình render. Đây là thứ người dùng cần:
    "video ra ở đâu", không phải mã thoát.
    """
    goc = Path(str(thu_muc or ""))
    if not thu_muc or not goc.is_dir():
        return []
    ds = []
    try:
        for p in list(goc.iterdir()) + [q for d in goc.iterdir() if d.is_dir() and not d.name.startswith(".")
                                        for q in d.iterdir()]:
            if p.name.startswith(".") or not p.is_file():
                continue
            if re.search(r"\.(tmp|part|lock|log)$", p.name, re.I):
                continue
            try:
                mt = p.stat().st_mtime
            except Exception:
                continue
            if mt >= tu_luc - 1:
                ds.append((mt, str(p)))
    except Exception:
        return []
    ds.sort(reverse=True)
    return [x[1] for x in ds[:tran]]


# ---------------------------------------------------------------------------------------
# Sổ
# ---------------------------------------------------------------------------------------
def _luu() -> None:
    try:
        _FILE.parent.mkdir(parents=True, exist_ok=True)
        tam = _FILE.with_suffix(".tmp")
        tam.write_text(json.dumps(list(_VIEC.values()), ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tam, _FILE)
    except Exception:
        pass


def _nap() -> None:
    try:
        ds = json.loads(_FILE.read_text(encoding="utf-8"))
    except Exception:
        return
    for v in ds if isinstance(ds, list) else []:
        if isinstance(v, dict) and v.get("id"):
            _VIEC[str(v["id"])] = v


def ghi_nhom(tag: str, pid: int) -> None:
    """Engine CLI vừa chạy: nhớ pid (cũng là mã nhóm) theo tag của lượt."""
    if not POSIX or not tag or not pid:
        return
    with _KHOA:
        ds = _NHOM_THEO_TAG.setdefault(str(tag), [])
        if int(pid) not in ds:
            ds.append(int(pid))
        # Tag của việc Kanban, quy trình... không bao giờ đi qua bước nhận nuôi của khung chat.
        # Không có trần thì sổ phình mãi theo thời gian chạy máy chủ.
        while len(_NHOM_THEO_TAG) > 200:
            _NHOM_THEO_TAG.pop(next(iter(_NHOM_THEO_TAG)))


# ---------------------------------------------------------------------------------------
# Engines that do not exit at the end of a turn (Claude Code)
# ---------------------------------------------------------------------------------------
# The owner reported on 2026-11-04 that a long video render or edit started from the chat never
# reported back, neither in the chat nor in the bell. The process group test above cannot see
# Claude Code's work: Javis keeps its `claude` process warm between turns (it does not exit), the
# SDK starts it without a session of its own, and its Bash tool runs every command in a NEW
# session. So `nohup ffmpeg ... &` left behind by Claude Code was never adopted, and
# `javis_job op=then` silently dropped its instruction at the end of the turn.
#
# Instead the engine starts with ENV_MARK=<mark> in its environment. Every process it starts
# inherits it (Claude Code filters only its own CLAUDE_CODE_* and BUN_* variables from its shell),
# so at the end of a turn the processes carrying the mark are that conversation's work. A group is
# "left behind" when one of its root processes is an orphan (its parent no longer carries the
# mark: the shell that started it has exited), or when the root is a command Claude Code's Bash
# tool is still running in the background (a turn that ended with its background tasks running).
# The engine itself, its MCP servers and anything else still owned by a live engine process are
# not orphans and are left alone.
ENV_MARK = "JAVIS_BG_MARK"
_MARKS_BY_TAG: Dict[str, List[str]] = {}
_CLAUDE_SHELL = re.compile(r"shell-snapshots/snapshot-|pwd -P >\| \S*claude-[0-9a-f]+-cwd")
_EVAL_INNER = re.compile(r"\beval '(.*?)'(?: < /dev/null)?(?: && pwd -P|$)", re.S)


_SHELL_C = re.compile(r"^(/\S*/)?(sh|bash|zsh|dash)\s+(-\S+\s+)*-c\b")


def _engine_shell(cmd: str) -> bool:
    """A command the engine's shell tool is still running (Claude Code's background task), not one of its servers."""
    return bool(_CLAUDE_SHELL.search(cmd) or _SHELL_C.match(cmd))


def _clean_mark(mark) -> str:
    return re.sub(r"[^\w:.-]", "_", str(mark or ""))[:120]


def env_mark(mark) -> dict:
    """The environment entry an engine process is started with so its work can be found later."""
    m = _clean_mark(mark)
    return {ENV_MARK: m} if POSIX and m else {}


def mark_for(tag) -> str:
    """The mark of a turn's conversation: a dashboard tag "chat:<sid>:<turn>" -> "chat:<sid>" (an engine process kept
    warm between turns keeps the mark it started with), any other tag (telegram:<id>, a job) as it is."""
    parts = str(tag or "").split(":")
    if parts[0] == "chat" and len(parts) >= 3:
        return ":".join(parts[:2])
    return str(tag or "")


def mark_env(env, tag):
    """The environment to start an engine process of turn `tag` with: `env` (None = the server's) plus the mark of
    its conversation, noted for the turn so what the engine leaves running is adopted (see ENV_MARK). Every CLI
    engine goes through here, not only Claude Code: a shell tool that starts commands in a session of their own hides
    them from the process group check. Off POSIX, `env` comes back untouched."""
    m = mark_for(tag)
    extra = env_mark(m)
    if not extra:
        return env
    note_mark(tag, m)
    return {**(os.environ if env is None else env), **extra}


def note_mark(tag: str, mark) -> None:
    """This turn runs on an engine started with env_mark(mark): adopt what it leaves behind."""
    m = _clean_mark(mark)
    if not POSIX or not tag or not m:
        return
    with _KHOA:
        ds = _MARKS_BY_TAG.setdefault(str(tag), [])
        if m not in ds:
            ds.append(m)
        while len(_MARKS_BY_TAG) > 200:
            _MARKS_BY_TAG.pop(next(iter(_MARKS_BY_TAG)))


def _proc_entry(d: Path) -> Optional[dict]:
    try:
        stat = (d / "stat").read_text()
        rest = stat[stat.rindex(")") + 2:].split()
        cmd = (d / "cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", "replace").strip()
        if not cmd:
            cmd = stat[stat.index("(") + 1:stat.rindex(")")]
        try:
            cwd = os.readlink(str(d / "cwd"))
        except Exception:
            cwd = ""
        return {"pid": int(d.name), "state": rest[0], "ppid": int(rest[1]), "pgid": int(rest[2]),
                "cmd": cmd, "cwd": cwd}
    except Exception:
        return None


def _marked(mark: str) -> List[dict]:
    """Live processes whose environment carries ENV_MARK=mark. /proc on Linux, `ps -E` on macOS."""
    needle = f"{ENV_MARK}={mark}"
    out: List[dict] = []
    proc = Path("/proc")
    if proc.is_dir():
        want = needle.encode("utf-8")
        for d in proc.iterdir():
            if not d.name.isdigit():
                continue
            try:
                if want not in (d / "environ").read_bytes().split(b"\0"):
                    continue
            except Exception:
                continue
            e = _proc_entry(d)
            if e:
                out.append(e)
        return out
    try:
        r = subprocess.run(["ps", "-A", "-E", "-ww", "-o", "pid=,ppid=,pgid=,stat=,command="],
                           capture_output=True, text=True, timeout=5,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        for line in r.stdout.splitlines():
            parts = line.split(None, 4)
            if len(parts) < 5 or needle not in parts[4].split():
                continue
            cmd = parts[4].split(f" {ENV_MARK}=")[0]
            out.append({"pid": int(parts[0]), "ppid": int(parts[1]), "pgid": int(parts[2]),
                        "state": parts[3][:1], "cmd": cmd, "cwd": ""})
    except Exception:
        pass
    return out


def groups_left_by_mark(mark) -> List[int]:
    """Process groups the engine marked `mark` left running (see ENV_MARK). Groups Javis already
    tracks, the server's own group and groups holding an engine the server started are skipped."""
    m = _clean_mark(mark)
    if not POSIX or not m:
        return []
    procs = [p for p in _marked(m) if p.get("state") != "Z"]
    if not procs:
        return []
    marked = {p["pid"] for p in procs}
    try:
        own = os.getpgrp()
    except Exception:
        own = -1
    me = os.getpid()
    with _KHOA:
        taken = {int(v.get("pgid") or 0) for v in _VIEC.values()
                 if v.get("trang_thai") in ("run", "bo_theo_doi")}
    groups: Dict[int, List[dict]] = {}
    for p in procs:
        groups.setdefault(int(p["pgid"]), []).append(p)
    out = []
    for pgid, members in groups.items():
        if pgid <= 1 or pgid == own or pgid in taken or any(p["ppid"] == me for p in members):
            continue
        pids = {p["pid"] for p in members}
        roots = [p for p in members if p["ppid"] not in pids]
        if any(r["ppid"] not in marked or _engine_shell(str(r.get("cmd") or "")) for r in roots):
            out.append(pgid)
    return sorted(out)


def dat_loi_dan(chat_id: str, text: str) -> None:
    """Model dặn "khi việc nền của lượt này xong thì làm tiếp X" (tool javis_job op=then)."""
    cid = str(chat_id or "").strip()
    t = str(text or "").strip()
    if not cid or not t:
        return
    with _KHOA:
        _LOI_DAN[cid] = {"text": t[:2000], "ts": time.time()}


def _lay_loi_dan(chat_id: str) -> str:
    with _KHOA:
        d = _LOI_DAN.pop(str(chat_id or ""), None)
    if not d or time.time() - float(d.get("ts") or 0) > TUOI_LOI_DAN:
        return ""
    return str(d.get("text") or "")


def gan_loi_dan_cho_viec_dang_chay(chat_id: str, text: str) -> Optional[dict]:
    """Model dặn "khi xong thì..." cho việc ĐÃ đang theo dõi (lượt sau mới nhớ ra). Gắn vào việc
    mới nhất còn chạy của khung chat này; không có thì trả None để người gọi giữ làm lời dặn."""
    cid = str(chat_id or "")
    with _KHOA:
        ds = [v for v in _VIEC.values() if v.get("chat_id") == cid and v.get("trang_thai") == "run"]
        if not ds:
            return None
        v = max(ds, key=lambda x: float(x.get("bat_dau") or 0))
        v["sau_khi_xong"] = str(text or "")[:2000]
        v["noi_tiep"] = True
    _luu()
    return dict(v)


def drop_stopped_followups(chat_id: str, since: Optional[float] = None) -> int:
    """The owner pressed Stop in this chat: what the stopped turn asked to do after its background work no longer
    starts a turn by itself. Two things only:

    - the pending instruction (javis_job op=then) of this chat, which a stopped turn never hands to a job because it
      never reaches the adoption step; left there it would attach to a later turn's job for up to TUOI_LOI_DAN;
    - the follow-up of a job of this chat that is still running and was started during the stopped turn
      (`bat_dau >= since`, `since` = when that turn started; None = no turn was running, so no job qualifies).

    A job started in an earlier turn keeps its follow-up, and every job keeps running and still reports when it ends:
    Stop stops the turn, not the background work. Returns how many follow-ups were dropped."""
    cid = str(chat_id or "").strip()
    if not cid:
        return 0
    dropped, changed = 0, False
    with _KHOA:
        if _LOI_DAN.pop(cid, None) is not None:
            dropped += 1
        if since is not None:
            for v in _VIEC.values():
                if (v.get("chat_id") == cid and v.get("trang_thai") == "run"
                        and float(v.get("bat_dau") or 0) >= float(since)
                        and (v.get("noi_tiep") or v.get("sau_khi_xong"))):
                    v["noi_tiep"], v["sau_khi_xong"] = False, ""
                    dropped += 1
                    changed = True
    if changed:
        _luu()
    return dropped


def _way_in() -> dict:
    """How the turn that leaves a command behind came in (key_box.way_in), for the turn that goes on when it ends."""
    turn = turn_context.current() or {}
    return {"via": str(turn.get("via") or ""), "key_mid": int(turn.get("key_mid") or 0)}


def nhan_nuoi_theo_tag(tag: str, brain_root: str, chat_id: str, *, hua: bool = False,
                       do_sau: int = 0) -> List[dict]:
    """Hết lượt: nhóm tiến trình nào của engine còn sống thì nhận theo dõi.

    `hua` = câu trả lời của lượt có hứa "xong em làm tiếp/gửi". Khi đó xong việc nền là mở
    lượt nối tiếp dù model không dặn gì, để lời hứa thành thật.
    Trả về các bản ghi vừa nhận (rỗng = không có gì chạy ngầm). Lời dặn đang chờ của khung chat
    luôn được lấy ra khỏi hàng: không có việc thì nó không còn nghĩa gì.
    """
    with _KHOA:
        pids = list(_NHOM_THEO_TAG.pop(str(tag or ""), []))
        marks = _MARKS_BY_TAG.pop(str(tag or ""), [])
    loi_dan = _lay_loi_dan(chat_id)
    moi: List[dict] = []
    if not POSIX:
        return moi
    for mark in marks:
        pids.extend(g for g in groups_left_by_mark(mark) if g not in pids)
    for pgid in pids:
        if not nhom_con_song(pgid):
            continue
        tv = _thanh_vien(pgid)
        if is_engine_helper(tv):
            continue
        if not mo_ta_lenh(tv) or all(_VO_VI.match(str(m.get("cmd") or "x").split()[0]) for m in tv):
            time.sleep(0.15)          # vừa fork chưa kịp exec: đợi một nhịp ngắn rồi đọc lại
            tv = _thanh_vien(pgid) or tv
            if is_engine_helper(tv):  # what it exec'd into may be a helper too
                continue
        cwd = next((m["cwd"] for m in tv if m.get("cwd")), "") or str(brain_root or "")
        v = {
            "id": "j" + uuid.uuid4().hex[:8],
            "pgid": int(pgid),
            "mo_ta": mo_ta_lenh(tv) or "tiến trình nền",
            "cwd": cwd,
            "brain_root": str(brain_root or ""),
            "chat_id": str(chat_id or ""),
            "bat_dau": time.time(),
            "trang_thai": "run",
            "sau_khi_xong": loi_dan,
            "noi_tiep": bool(loi_dan) or bool(hua),
            "do_sau": int(do_sau or 0),
            "helper_checked": True,   # is_engine_helper ran just above
            "way_in": _way_in(),
        }
        moi.append(v)
    if moi:
        with _KHOA:
            for v in moi:
                _VIEC[v["id"]] = v
        _luu()
        _dam_bao_vong()
    return [dict(v) for v in moi]


def theo_doi_nhom(pgid: int, mo_ta: str, cwd: str, brain_root: str, chat_id: str, keep_text: bool = False) -> str:
    """Nhận theo dõi NGAY một nhóm tiến trình Javis tự bật (terminal của engine API, 0.256.0).

    Khác `nhan_nuoi_theo_tag`: không cần đợi hết lượt rồi dò nhóm còn sống, vì chính Javis bật
    tiến trình và biết chắc mã nhóm. Trả mã việc (rỗng nếu không theo dõi được).

    `keep_text`: `mo_ta` stays as given and is never replaced by the command line read from the process. A command that
    was given a saved key (key_run.py) carries that key there in plain text.
    """
    if not POSIX or not pgid or not chat_id:
        return ""
    v = {
        "id": "j" + uuid.uuid4().hex[:8],
        "pgid": int(pgid),
        "mo_ta": str(mo_ta or "tiến trình nền")[:200],
        "cwd": str(cwd or ""),
        "brain_root": str(brain_root or ""),
        "chat_id": str(chat_id or ""),
        "bat_dau": time.time(),
        "trang_thai": "run",
        "sau_khi_xong": _lay_loi_dan(chat_id),
        "noi_tiep": False,
        "do_sau": 0,
        "helper_checked": True,   # Javis started it on request: the owner's work by definition
        "keep_text": bool(keep_text),
        "way_in": _way_in(),
    }
    v["noi_tiep"] = bool(v["sau_khi_xong"])
    with _KHOA:
        _VIEC[v["id"]] = v
    _luu()
    _dam_bao_vong()
    return v["id"]


def ngung_theo_doi(job_id: str) -> None:
    """Bỏ một việc khỏi sổ, KHÔNG báo gì. Dùng khi chính model vừa dừng tiến trình đó: báo lại
    "đã dừng việc chạy nền" cho thứ model vừa tự tay dừng là tin nhắn thừa."""
    with _KHOA:
        _VIEC.pop(str(job_id or ""), None)
    _luu()


# Tiến trình phụ của chính engine (máy chủ MCP chạy stdio) có khi nán lại một nhịp sau khi
# engine thoát. Đó không phải "việc chạy nền" của người dùng: nhận nuôi là báo nhầm một cái
# "việc đã xong sau 3 giây: node mcp-server...". Nhóm chỉ gồm những tiến trình kiểu này thì bỏ.
_ENGINE_HELPER = re.compile(r"(\bmcp\b|mcp-server|modelcontextprotocol|mcp_hub|codex mcp)", re.I)

# Helpers a TOOL leaves running for itself once its own command is done (#2279): HyperFrames keeps the browser warm
# for 5 minutes (`node .../hyperframes/dist/warmCheck.js 300000`), and build tools keep a daemon for the next build
# (esbuild's service, the Gradle and Kotlin daemons, MSBuild's reusable nodes). They are not the owner's work: adopting
# one opened a follow-up turn about nothing ("[Background job finished] warmCheck.js 300000") or kept a job "running"
# until the watch limit. Matched on a ROOT process only (see is_engine_helper), so `gradle build` itself is still work.
# #2446: git's file-system monitor daemon (`git ... fsmonitor--daemon run`), which the Claude Code CLI starts itself
# for its own git calls. Its root is a `sh -c 'exec 3<&0; "$@" & ...' sh git ...` wrapper whose command line still
# holds the git arguments, so the root-only match sees it; the wrapper ends the daemon when the CLI goes away.
_TOOL_HELPER = re.compile(
    r"(hyperframes[/\\]dist[/\\]warmCheck\.js"
    r"|\besbuild\b.*\s--service="
    r"|org\.gradle\.launcher\.daemon\.bootstrap\.GradleDaemon"
    r"|KotlinCompileDaemon"
    r"|MSBuild\.dll\b.*[/-]nodemode:"
    r"|\bfsmonitor--daemon\s+run\b)", re.I)


def is_tool_helper(command: str) -> bool:
    """A command line that is a tool's own helper (_TOOL_HELPER), never the owner's work."""
    return bool(_TOOL_HELPER.search(str(command or "")))


def is_engine_helper(members: List[dict]) -> bool:
    """The group is helpers only: every ROOT process (its parent is not in the group, i.e. what was left behind when
    the engine or the tool exited) is an MCP server or a tool's own helper. Their children may be named anything."""
    alive = [m for m in members if m.get("state") != "Z"]
    if not alive:
        return False
    pids = {m.get("pid") for m in alive}
    roots = [m for m in alive if m.get("ppid") not in pids]
    return bool(roots) and all(_ENGINE_HELPER.search(str(m.get("cmd") or ""))
                               or is_tool_helper(str(m.get("cmd") or "")) for m in roots)


def co_nhom_song(tag: str) -> bool:
    """Tag này còn nhóm tiến trình nào sống không (KHÔNG lấy ra khỏi sổ). Để người gọi quyết
    định có cần đợi một nhịp ân hạn trước khi nhận nuôi hay không."""
    with _KHOA:
        pids = list(_NHOM_THEO_TAG.get(str(tag or ""), []))
        marks = list(_MARKS_BY_TAG.get(str(tag or ""), []))
    return any(nhom_con_song(p) for p in pids) or any(groups_left_by_mark(m) for m in marks)


def bo_tag(tag: str) -> None:
    """Lượt không đi tới bước nhận nuôi (lỗi, bị dừng): bỏ ghi nhớ để sổ không phình."""
    with _KHOA:
        _NHOM_THEO_TAG.pop(str(tag or ""), None)
        _MARKS_BY_TAG.pop(str(tag or ""), None)
        _EXITING_BY_TAG.pop(str(tag or ""), None)


# ---------------------------------------------------------------------------------------
# Engines that answer before they exit (Antigravity)
# ---------------------------------------------------------------------------------------
# 2026-11-24: Javis closes an Antigravity turn as soon as agy prints its result line, while agy
# still spends 2-3 s shutting its own language server down. Adopted at that moment, agy's own
# process group would pass for work the turn left behind. So the turn notes the event its reader
# sets once agy is gone, and adoption waits for it first.
_EXITING_BY_TAG: Dict[str, List[threading.Event]] = {}


def note_engine_exiting(tag: str, gone: threading.Event) -> None:
    """The engine of turn `tag` has answered and is still exiting; `gone` is set once it has."""
    if not POSIX or not tag or gone is None:
        return
    with _KHOA:
        _EXITING_BY_TAG.setdefault(str(tag), []).append(gone)
        while len(_EXITING_BY_TAG) > 200:
            _EXITING_BY_TAG.pop(next(iter(_EXITING_BY_TAG)))


def wait_engine_exit(tag: str, timeout: float = 30.0) -> None:
    """Block until every engine noted for `tag` has exited, at most `timeout` seconds in all."""
    with _KHOA:
        events = _EXITING_BY_TAG.pop(str(tag or ""), [])
    end = time.monotonic() + max(0.0, timeout)
    for gone in events:
        gone.wait(max(0.0, end - time.monotonic()))


def dang_chay(chat_id: str = "", brain_root: str = "") -> List[dict]:
    with _KHOA:
        ds = [dict(v) for v in _VIEC.values() if v.get("trang_thai") == "run"]
    if chat_id:
        ds = [v for v in ds if v.get("chat_id") == chat_id]
    if brain_root:
        ds = [v for v in ds if v.get("brain_root") == brain_root]
    return sorted(ds, key=lambda v: float(v.get("bat_dau") or 0))


def gan_day(chat_id: str = "", tran: int = 10) -> List[dict]:
    with _KHOA:
        ds = [v for v in _VIEC.values() if not chat_id or v.get("chat_id") == chat_id]
        ds = sorted(ds, key=lambda v: -float(v.get("bat_dau") or 0))[:tran]
        changed = _settle_unwatched(ds)
        ds = [dict(v) for v in ds]
    if changed:
        _luu()
    return ds


def _member_ids(members: List[dict]) -> List[str]:
    """Fingerprint of a group: "pid:start time" of its live members (start time is empty without /proc)."""
    return sorted({f"{m.get('pid')}:{m.get('start') or ''}" for m in members if m.get("state") != "Z"})


def _unwatched_state(v: dict) -> str:
    """A job past its watch time: "ours" while its group is still the one Javis watched, "gone" once it is not,
    "unknown" for a live group with no fingerprint (unwatched before the fingerprint existed). Once unwatched, a
    pgid can die and be reused by an unrelated group (a container restart resets pids), so a live pgid is not
    enough: a member fingerprinted when watching stopped must still be there. Refreshes the fingerprint."""
    pgid = int(v.get("pgid") or 0)
    if not nhom_con_song(pgid):
        return "gone"
    if not any(not i.endswith(":") for i in v.get("ids") or ()):
        # No start time (no /proc, as on macOS) means "pid:" only, and a reused pgid's own leader would match it.
        return "unknown"
    now_ids = _member_ids(_thanh_vien(pgid))
    if not set(v["ids"]) & set(now_ids):
        return "gone"
    v["ids"] = now_ids
    return "ours"


def _settle_unwatched(ds: List[dict]) -> bool:
    """Jobs past their watch time whose group is gone are marked "gone", so a list never says they still run."""
    changed = False
    for v in ds:
        if v.get("trang_thai") == "bo_theo_doi" and _unwatched_state(v) == "gone":
            v["trang_thai"] = "gone"
            changed = True
    return changed


def huy(job_id: str) -> Optional[dict]:
    """Dừng một việc: TERM cả nhóm. Vòng theo dõi sẽ thấy nhóm chết và báo như thường.

    A job past its watch time (bo_theo_doi) can still be stopped while its own group is alive: it is watched
    again from now, so the stop is reported like any other."""
    with _KHOA:
        v = _VIEC.get(str(job_id or ""))
        if not v or v.get("trang_thai") not in ("run", "bo_theo_doi"):
            return None
        if v["trang_thai"] == "bo_theo_doi":
            state = _unwatched_state(v)
            if state != "ours":
                if state == "gone":
                    v["trang_thai"] = "gone"
                    _luu()
                return None
            v.update(trang_thai="run", watch_from=time.time())
            v.pop("ket_thuc", None)
        v["huy"] = True
    try:
        os.killpg(int(v["pgid"]), signal.SIGTERM)
    except Exception:
        pass
    _luu()
    _dam_bao_vong()
    return dict(v)


def thoi_luong(giay: float) -> str:
    """A duration for an owner notice, in the language of the screen it lands on (#2446)."""
    g = max(0, int(giay))
    if g < 60:
        return localefmt.chu("{g} giây", "{g} s", g=g)
    if g < 3600:
        m, sec = g // 60, g % 60
        if sec and g < 600:
            return localefmt.chu("{m} phút {s} giây", "{m} min {s} s", m=m, s=sec)
        return localefmt.chu("{m} phút", "{m} min", m=m)
    return localefmt.chu("{h} giờ {m} phút", "{h} h {m} min", h=g // 3600, m=(g % 3600) // 60)


# ---------------------------------------------------------------------------------------
# Vòng theo dõi
# ---------------------------------------------------------------------------------------
def dat_khi_xong(cb: Callable[[dict], Any]) -> None:
    global _KHI_XONG
    _KHI_XONG = cb


def kiem_mot_luot(now: float = 0.0) -> List[dict]:
    """Một nhịp của vòng theo dõi, tách ra để test gọi thẳng. Trả các việc vừa KẾT THÚC."""
    moc = float(now) or time.time()
    xong: List[dict] = []
    with _KHOA:
        chay = [v for v in _VIEC.values() if v.get("trang_thai") == "run"]
    dropped = False
    for v in chay:
        if is_tool_helper(v.get("mo_ta")):
            # A tool's own helper (#2279), adopted before it exec'd or by a version without this check: stop watching
            # it without a word, whether it still runs or not. Reporting it would open a follow-up turn about nothing.
            with _KHOA:
                _VIEC.pop(v.get("id"), None)
            dropped = True
            continue
        if nhom_con_song(v.get("pgid") or 0):
            if not v.get("helper_checked"):
                # Once per record: its description is cut at 160 characters, so a helper whose telling part comes
                # late in a long command line (git's fsmonitor daemon, #2446) is only seen on the full root command.
                # Covers records a version without that pattern adopted; new ones are already skipped on adoption.
                v["helper_checked"] = True
                if is_engine_helper(_thanh_vien(v.get("pgid") or 0)):
                    with _KHOA:
                        _VIEC.pop(v.get("id"), None)
                    dropped = True
                    continue
            # Lúc nhận nuôi, lệnh ngầm có khi mới fork xong (chỉ thấy vỏ "sh"). Nhịp sau đã exec
            # thành lệnh thật: cập nhật mô tả và thư mục làm việc cho báo cáo cuối dễ đọc.
            if not v.get("keep_text") and (
                    v.get("mo_ta") in ("", "tiến trình nền") or _VO_VI.match(str(v.get("mo_ta") or "").split(" ")[0])):
                tv = _thanh_vien(v.get("pgid") or 0)
                if is_engine_helper(tv):
                    with _KHOA:
                        _VIEC.pop(v.get("id"), None)
                    dropped = True
                    continue
                moi = mo_ta_lenh(tv)
                if moi and moi != v.get("mo_ta"):
                    v["mo_ta"] = moi
                    cwd = next((m["cwd"] for m in tv if m.get("cwd")), "")
                    if cwd:
                        v["cwd"] = cwd
            if moc - float(v.get("watch_from") or v.get("bat_dau") or moc) > TRAN_THEO_DOI:
                v["trang_thai"] = "bo_theo_doi"
                v["ket_thuc"] = moc
                v["ids"] = _member_ids(_thanh_vien(v.get("pgid") or 0))   # so it can still be stopped later
                xong.append(v)
            continue
        v["trang_thai"] = "huy" if v.get("huy") else "xong"
        v["ket_thuc"] = moc
        v["file_moi"] = file_moi(v.get("cwd") or v.get("brain_root") or "", float(v.get("bat_dau") or moc))
        xong.append(v)
    if xong or dropped:
        _luu()
    return [dict(v) for v in xong]


async def _goi_khi_xong(v: dict) -> None:
    cb = _KHI_XONG
    if cb is None:
        return
    try:
        r = cb(v)
        if asyncio.iscoroutine(r):
            await r
    except Exception as e:
        print(f"[tien trinh nen] báo xong lỗi: {type(e).__name__}: {e}")


async def _vong_theo_doi() -> None:
    while True:
        try:
            for v in kiem_mot_luot():
                await _goi_khi_xong(v)
        except Exception as e:
            print(f"[tien trinh nen] vòng theo dõi lỗi: {type(e).__name__}: {e}")
        if not dang_chay():
            return          # hết việc thì nghỉ; việc mới sẽ đánh thức lại
        await asyncio.sleep(NHIP_GIAY)


def _remember_loop() -> Optional[asyncio.AbstractEventLoop]:
    """Return the running loop of this thread (None in a worker thread), and remember it as the
    server loop when no live server loop is known yet."""
    global _LOOP
    try:
        here = asyncio.get_running_loop()
    except RuntimeError:
        return None
    if _LOOP is None or not _LOOP.is_running():
        _LOOP = here
    return here


def _dam_bao_vong() -> None:
    """Make sure exactly one watcher runs, on the server loop, whichever thread calls this.

    Issue 1392: `theo_doi_nhom` is reached from `coding_terminal.chay_nen`, which the hub runs in
    `asyncio.to_thread`. That thread has no running loop, so the watcher was never started and
    the job stayed "running" until the next server restart. Now the start is handed to the
    server loop with `call_soon_threadsafe`; this function runs again there and starts it.
    """
    global _VONG
    here = _remember_loop()
    loop = _LOOP
    if loop is None or loop.is_closed() or not loop.is_running():
        return          # no live server loop: khoi_dong() picks the job up at the next start
    if here is not loop:
        try:
            loop.call_soon_threadsafe(_dam_bao_vong)
        except RuntimeError:
            pass        # the loop closed in between: same as above
        return
    if _VONG is None or _VONG.done() or _VONG.get_loop() is not loop:
        _VONG = loop.create_task(_vong_theo_doi())


def khoi_dong() -> None:
    """Máy chủ vừa bật: nạp sổ cũ. Việc còn "run" mà nhóm vẫn sống thì theo dõi tiếp (engine
    chạy với session riêng nên việc nền sống sót qua lần khởi động lại máy chủ). Nhóm đã chết
    thì vòng theo dõi sẽ báo "xong" ở nhịp đầu tiên, kèm file mới như thường."""
    _remember_loop()     # runs on the server loop at startup: worker threads hand the watcher to it
    _nap()
    if dang_chay():
        _dam_bao_vong()
