"""A Windows Job object takes a child down with Javis, and leaves what the child starts outside (server/winproc.py).

    python tests/run.py winproc_job        (real processes on Windows; elsewhere only the no-op half)

Why (2026-12): the Browser page starts Chromium with DevTools on a 127.0.0.1 port on Windows. On Linux and macOS the
browser exits when its DevTools pipe closes, so a Javis that crashes takes it along; on Windows nothing did, and the
browser kept running with every sign-in it had loaded and its DevTools port open. browser_panel.py now holds it in a
job set to kill on close. The handle lives in Javis, so Windows closes it when Javis dies, however it dies. The job
lets the browser's own helpers break away (Chromium jails them in jobs Windows will not nest under ours); they exit
once the browser is gone. test_browser_panel_smoke.py, also run on Windows in CI, shows pages still open.

The CI job "Windows, newest Python (server starts)" runs this file on a real Windows.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import subprocess
import sys

import winproc  # noqa: E402

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra) + "]") if extra and not cond else ""))
    if not cond:
        _fails.append(name)


def _k32():
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.OpenProcess.restype = wintypes.HANDLE
    k.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    k.WaitForSingleObject.restype = wintypes.DWORD
    k.IsProcessInJob.argtypes = [wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)]
    k.IsProcessInJob.restype = wintypes.BOOL
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    return k


def _in_job(k, handle, job) -> bool:
    import ctypes
    from ctypes import wintypes
    res = wintypes.BOOL()
    if not k.IsProcessInJob(handle, job, ctypes.byref(res)):
        # A failed call is not an answer: "not in the job" must never pass on an API error.
        raise OSError(ctypes.get_last_error(), "IsProcessInJob")
    return bool(res.value)


if os.name != "nt":
    check("off Windows the job helper is a no-op", winproc.job_kill_on_close(object()) is None)
    winproc.close_job(None)
    check("closing no job is a no-op", True)
else:
    k = _k32()
    # The child waits a second before starting a grandchild, so the grandchild is born after the child joined:
    # the browser's case, whose helpers (GPU, network, renderers) all start after Popen returns.
    parent_src = ("import subprocess, sys, time; time.sleep(1); "
                  "c = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)']); "
                  "print(c.pid, flush=True); time.sleep(120)")
    parent = subprocess.Popen([sys.executable, "-c", parent_src], stdout=subprocess.PIPE, text=True,
                              creationflags=winproc.no_window() | winproc.CREATE_NEW_PROCESS_GROUP)
    job = grand = None
    try:
        job = winproc.job_kill_on_close(parent)
        check("Windows gives a job for the child", job is not None)
        check("the child is in the job", job is not None and _in_job(k, int(parent._handle), job))
        grand_pid = int(parent.stdout.readline().strip() or 0)
        # A handle opened now, not a pid looked up later: Windows hands a freed pid out again quickly.
        # SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION
        grand = k.OpenProcess(0x00100000 | 0x1000, False, grand_pid) if grand_pid else None
        check("the child started a process of its own", bool(grand))
        # Silent breakaway: a browser puts its helpers in jobs of its own with UI limits, which Windows will not nest
        # under ours. So nothing the child starts may stay in our job.
        check("what the child starts is outside the job", bool(grand) and not _in_job(k, grand, job))
        check("the job kills nothing while its handle is open", parent.poll() is None)
        winproc.close_job(job)
        job = None
        try:
            parent.wait(10)
            parent_gone = True
        except subprocess.TimeoutExpired:
            parent_gone = False
        check("closing the job kills the child", parent_gone)
    finally:
        if job is not None:
            winproc.close_job(job)
        if parent.poll() is None:
            winproc.kill_tree(parent.pid)
        if grand:
            if k.WaitForSingleObject(grand, 0) != 0:
                winproc.kill_tree(grand_pid)
            k.CloseHandle(grand)

print()
print(("FAIL - " + str(len(_fails)) + " check(s)") if _fails else "PASS - test_winproc_job")
raise SystemExit(1 if _fails else 0)
