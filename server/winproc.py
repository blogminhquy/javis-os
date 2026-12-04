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


# ---- Job object: a child that dies with this process (Windows) ----
_JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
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
    """Windows: put `proc` (a subprocess.Popen) in a new Job object set to kill every process in it when the job's
    last handle closes. That handle lives in THIS process, so the child and everything it starts later go with it
    when this process ends, even by a crash or a kill from Task Manager, where no shutdown hook runs.

    Returns the job handle: keep it for as long as the child should live, then pass it to close_job(). None off
    Windows, or when Windows refuses; the caller then works as before, so a failure here never stops the child.
    A process the child started before this call stays outside the job: call it right after Popen."""
    if os.name != "nt":
        return None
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
            return None
        info = _Extended()
        info.BasicLimitInformation.LimitFlags = _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        ok = k.SetInformationJobObject(job, _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION, ctypes.byref(info),
                                       ctypes.sizeof(info))
        # Popen keeps the process handle in _handle (Windows only); a pid would need OpenProcess and could be reused.
        ok = ok and k.AssignProcessToJobObject(job, int(proc._handle))  # noqa: SLF001
        if not ok:
            k.CloseHandle(job)
            return None
        return job
    except Exception:
        return None


def close_job(job) -> None:
    """Close a handle from job_kill_on_close(). The last handle closing kills whatever is still in the job."""
    if not job or os.name != "nt":
        return
    try:
        _kernel32().CloseHandle(job)
    except Exception:
        pass
