"""A Windows Job object takes a child, and what the child starts later, down with Javis (server/winproc.py).

    python tests/run.py winproc_job        (real processes on Windows; elsewhere only the no-op half)

Why (2026-12): the Browser page starts Chromium with DevTools on a 127.0.0.1 port on Windows. On Linux and macOS the
browser exits when its DevTools pipe closes, so a Javis that crashes takes it along; on Windows nothing did, and the
browser kept running with every sign-in it had loaded and its DevTools port open. browser_panel.py now holds it in a
job set to kill on close. The handle lives in Javis, so Windows closes it when Javis dies, however it dies.

The CI job "Windows, newest Python (server starts)" runs this file on a real Windows.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import subprocess
import sys
import time

import winproc  # noqa: E402

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra) + "]") if extra and not cond else ""))
    if not cond:
        _fails.append(name)


def _gone(pid: int, wait_s: float) -> bool:
    """True once process `pid` has exited (Windows), waiting up to wait_s."""
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.OpenProcess.restype = wintypes.HANDLE
    k.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    k.WaitForSingleObject.restype = wintypes.DWORD
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    h = k.OpenProcess(0x00100000, False, pid)        # SYNCHRONIZE
    if not h:
        return True                                  # no such process any more
    try:
        return k.WaitForSingleObject(h, int(wait_s * 1000)) == 0     # WAIT_OBJECT_0: it exited
    finally:
        k.CloseHandle(h)


if os.name != "nt":
    check("off Windows the job helper is a no-op", winproc.job_kill_on_close(object()) is None)
    winproc.close_job(None)
    check("closing no job is a no-op", True)
else:
    # The parent waits a second before starting its child, so the child is born inside the job: that is the
    # browser's case, whose helpers (GPU, network, renderers) all start after Popen returns.
    parent_src = ("import subprocess, sys, time; time.sleep(1); "
                  "c = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)']); "
                  "print(c.pid, flush=True); time.sleep(120)")
    parent = subprocess.Popen([sys.executable, "-c", parent_src], stdout=subprocess.PIPE, text=True,
                              creationflags=winproc.no_window() | winproc.CREATE_NEW_PROCESS_GROUP)
    job = None
    try:
        job = winproc.job_kill_on_close(parent)
        check("Windows gives a job for the child", job is not None)
        child_pid = int(parent.stdout.readline().strip() or 0)
        check("the child started its own child", child_pid > 0)
        time.sleep(0.3)
        check("the job does not kill anything while its handle is open", parent.poll() is None
              and child_pid > 0 and not _gone(child_pid, 0))
        winproc.close_job(job)
        job = None
        try:
            parent.wait(10)
            parent_gone = True
        except subprocess.TimeoutExpired:
            parent_gone = False
        check("closing the job kills the child", parent_gone)
        check("and the process the child started after joining", child_pid > 0 and _gone(child_pid, 10))
    finally:
        if job is not None:
            winproc.close_job(job)
        if parent.poll() is None:
            winproc.kill_tree(parent.pid)

print()
print(("FAIL - " + str(len(_fails)) + " check(s)") if _fails else "PASS - test_winproc_job")
raise SystemExit(1 if _fails else 0)
