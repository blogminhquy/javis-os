"""Chạy lệnh con trên Windows mà KHÔNG bật cửa sổ console đen.

Vì sao cần một module riêng cho đúng một cái cờ
-----------------------------------------------
Javis trên Windows khởi động qua `start-javis.vbs`, tức tiến trình server chạy **không có
console**. Trong Windows, một tiến trình không console mà sinh ra chương trình dạng console
(git, curl, node, python...) thì hệ điều hành TỰ CẤP cho đứa con một cửa sổ console mới. Người
dùng thấy đúng một cái nháy đen giữa màn hình rồi tắt - chủ repo báo 2026-08-13: "thi thoảng
chuyển tab nó lại nháy đen màn hình terminal xong tắt luôn".

Nó không làm hỏng gì, nhưng nó cướp tiêu điểm bàn phím và trông như phần mềm bị lỗi. Chữa bằng
đúng một cờ: `CREATE_NO_WINDOW`.

Cờ này CHỈ có trên Windows, nên mọi nơi đều phải viết `getattr(subprocess, ...)` hoặc `if
os.name == "nt"`. Trước khi có file này, mỗi module tự viết lại một kiểu và đã sai theo hai
cách khác nhau:

- quên hẳn (curl của Substack, git của luồng cập nhật, script của nhắc hẹn);
- viết đúng hình thức nhưng lấy nhầm chỗ: `getattr(asyncio.subprocess, "CREATE_NO_WINDOW", 0)`
  trong plugin `zalo-image`. Module `asyncio.subprocess` KHÔNG hề export cờ đó, nên biểu thức
  luôn trả 0 và lời gọi trông như đã được bảo vệ trong khi không có gì cả. Đây đúng kiểu lỗi
  chỉ lộ ra trên máy người dùng.

Nên gom về một chỗ, và có canary (`tests/python/test_windows_no_console.py`) canh rằng KHÔNG
lời gọi subprocess nào trong repo quên cờ này.
"""
from __future__ import annotations

import os
import subprocess
import sys

# 0 trên mọi hệ khác Windows, nên truyền vô điều kiện là an toàn.
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# Cửa sổ console MỚI, tách hẳn khỏi tiến trình cha. Dùng cho việc CỐ Ý mở terminal cho người
# dùng nhìn (đăng nhập MCP) hoặc cho tiến trình sống lâu hơn server (trình cập nhật).
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200


def no_window() -> int:
    """Cờ `creationflags` để lệnh con chạy câm trên Windows, 0 ở nơi khác."""
    return CREATE_NO_WINDOW if os.name == "nt" else 0


def kwargs_no_window() -> dict:
    """Dạng `**kwargs` cho `asyncio.create_subprocess_exec` (nó chuyển tiếp xuống subprocess).

    Trả dict RỖNG ngoài Windows: truyền `creationflags=0` vào asyncio trên POSIX là hợp lệ,
    nhưng để rỗng thì đọc log lỗi đỡ phải hỏi "cờ này ở đâu ra".
    """
    return {"creationflags": CREATE_NO_WINDOW} if os.name == "nt" else {}


def kill_tree(pid: int) -> bool:
    """Giết CẢ CÂY tiến trình mang gốc `pid`, không riêng cái launcher.

    Vì sao là hàm dùng chung chứ không phải method: có ít nhất hai chỗ spawn tiến trình con
    sống lâu và cả hai đều phải quét cây, nhưng chúng cầm hai LOẠI đối tượng khác nhau -
    `mcp_client.McpStdioSession` giữ một asyncio subprocess, còn `zalo_login` giữ một
    `subprocess.Popen`. Điểm chung duy nhất là con số pid, nên hàm nhận đúng con số đó.

    Vụ đã cắn (2026-08-15): npx trên Windows chạy qua `cmd.exe /c`, giết launcher thì tiến
    trình node cháu vẫn sống và vẫn giữ khoá trên thư mục home cô lập. Trên POSIX cũng vậy
    khi launcher chết trước mà nhóm vẫn còn thành viên.

    Trả True khi đã quét được cả nhóm; False thì người gọi tự `kill()` cái launcher như cũ.
    Hai chốt an toàn: không bao giờ đụng nhóm của chính server, và pid không phải leader
    (bản cũ chưa đặt session riêng) thì nhóm mang số đó không tồn tại nên rơi về False.
    """
    if os.name == "nt":
        try:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)],
                           capture_output=True, timeout=10, creationflags=no_window())
            return True
        except Exception:
            return False
    try:
        import signal
        if pid != os.getpgid(0):
            os.killpg(pid, signal.SIGKILL)
            return True
    except ProcessLookupError:
        pass   # cả nhóm đã chết sạch, hoặc child không phải leader
    except Exception:
        pass
    return False


_WHICH_CACHE: dict = {}
_WHICH_HIT_TTL = 300.0
_WHICH_MISS_TTL = 30.0


def which_cached(name: str):
    """`shutil.which(name)`, remembered for 5 minutes (a miss for 30 seconds).

    For async code that needs a tool path (curl, ffmpeg, a script runner): one `which` stats every PATH
    folder times every PATHEXT suffix, and on a thrashing machine that stalled the event loop for over a
    minute (2026-12-06). A remembered path is dropped once the file is gone."""
    import shutil
    import time
    now = time.monotonic()
    key = (name, os.environ.get("PATH", ""))
    hit = _WHICH_CACHE.get(key)
    if hit is not None:
        ts, path = hit
        if path is None and now - ts < _WHICH_MISS_TTL:
            return None
        if path is not None and now - ts < _WHICH_HIT_TTL and os.path.isfile(path):
            return path
    path = shutil.which(name)
    _WHICH_CACHE[key] = (now, path)
    return path


def run_capture(args, timeout: float, grace: float = 5.0):
    """Run a short probe (`cli --help`, `cli --version`) and return (returncode, stdout + stderr).

    A plain run-with-timeout does not bound the wait on Windows: on timeout it kills only the
    launcher, then joins the pipe reader threads, and a grandchild that inherited the pipes (npm's
    `claude.cmd` runs node under cmd.exe) keeps them open. On 2026-12-06 that turned a 20 s timeout
    into a 61 s freeze. Here a timeout kills the WHOLE tree (`kill_tree`), then waits `grace` seconds
    at most for the pipes. returncode is None on a timeout; the text is whatever came out. Raises
    OSError when the binary cannot start, like `subprocess.run`."""
    kw = {} if os.name == "nt" else {"start_new_session": True}   # its own group, so kill_tree can reach it
    p = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         text=True, encoding="utf-8", errors="replace", creationflags=no_window(), **kw)
    try:
        out, err = p.communicate(timeout=timeout)
        return p.returncode, (out or "") + (err or "")
    except subprocess.TimeoutExpired:
        if not kill_tree(p.pid):
            try:
                p.kill()
            except Exception:
                pass
        try:
            out, err = p.communicate(timeout=grace)
        except Exception:
            out, err = "", ""   # something still holds the pipes: give up on them, never wait longer
        return None, (out or "") + (err or "")


# ---- Job object: a child that dies with this process (Windows) ----
_JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
_JOB_OBJECT_LIMIT_BREAKAWAY_OK = 0x0800
_JOB_OBJECT_LIMIT_SILENT_BREAKAWAY_OK = 0x1000
_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000


def _kernel32():
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    k.CreateJobObjectW.restype = wintypes.HANDLE
    k.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k.SetInformationJobObject.restype = wintypes.BOOL
    k.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    k.AssignProcessToJobObject.restype = wintypes.BOOL
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    k.CloseHandle.restype = wintypes.BOOL
    return k


def job_kill_on_close(proc) -> "object | None":
    """Windows: put `proc` (a subprocess.Popen) in a new Job object set to kill it when the job's last handle
    closes. That handle lives in THIS process, so the child goes when this process ends, even by a crash or a kill
    from Task Manager, where no shutdown hook runs.

    Only `proc` itself is held: whatever it starts leaves the job at once (silent breakaway). A browser puts its own
    helpers in jobs of its own, with UI limits, and Windows refuses to nest such a job under another one, so holding
    them here would stop its pages from opening. They need no holding: they exit when the browser they serve is gone.

    Returns the job handle: keep it for as long as the child should live, then pass it to close_job(). None off
    Windows, or when Windows refuses (the reason goes to stderr); the caller then works as before."""
    if os.name != "nt":
        return None
    job = None
    try:
        import ctypes

        class _Basic(ctypes.Structure):
            _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                        ("LimitFlags", ctypes.c_uint32), ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", ctypes.c_uint32),
                        ("Affinity", ctypes.c_size_t), ("PriorityClass", ctypes.c_uint32),
                        ("SchedulingClass", ctypes.c_uint32)]

        class _Io(ctypes.Structure):
            _fields_ = [(n, ctypes.c_uint64) for n in ("ReadOperationCount", "WriteOperationCount",
                                                       "OtherOperationCount", "ReadTransferCount",
                                                       "WriteTransferCount", "OtherTransferCount")]

        class _Extended(ctypes.Structure):
            _fields_ = [("BasicLimitInformation", _Basic), ("IoInfo", _Io), ("ProcessMemoryLimit", ctypes.c_size_t),
                        ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                        ("PeakJobMemoryUsed", ctypes.c_size_t)]

        k = _kernel32()
        job = k.CreateJobObjectW(None, None)
        if not job:
            raise OSError(ctypes.get_last_error(), "CreateJobObjectW")
        info = _Extended()
        info.BasicLimitInformation.LimitFlags = (_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | _JOB_OBJECT_LIMIT_BREAKAWAY_OK
                                                 | _JOB_OBJECT_LIMIT_SILENT_BREAKAWAY_OK)
        if not k.SetInformationJobObject(job, _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION, ctypes.byref(info),
                                         ctypes.sizeof(info)):
            raise OSError(ctypes.get_last_error(), "SetInformationJobObject")
        # Popen keeps the process handle in _handle (Windows only); a pid would need OpenProcess and could be reused.
        if not k.AssignProcessToJobObject(job, int(proc._handle)):  # noqa: SLF001
            raise OSError(ctypes.get_last_error(), "AssignProcessToJobObject")
        held, job = job, None
        return held
    except Exception as e:  # noqa: BLE001 - a job is a safety net, never a reason for the child not to run
        print(f"[winproc] no job object: {e}", file=sys.stderr)
        return None
    finally:
        if job:
            close_job(job)


def close_job(job) -> None:
    """Close a handle from job_kill_on_close(), once. The last handle closing kills the process still in the job.
    Windows reuses a closed handle's number at once, so a second close could hit an unrelated handle: callers take
    the job off whatever holds it before calling this."""
    if not job or os.name != "nt":
        return
    try:
        _kernel32().CloseHandle(job)
    except Exception:
        pass
