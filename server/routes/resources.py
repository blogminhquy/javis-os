"""Owner dashboard measurements. Never accept a filesystem path or a PID from a client."""
from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import platform
import re
import sqlite3
import stat
import threading
import time
from contextlib import ExitStack, closing
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

import config
import localefmt


def owner(request: Request, response: Response):
    if config.session_user(request.cookies.get("javis_session", "")) != config.OWNER_USER:
        raise HTTPException(403)
    if request.method == "POST" and request.headers.get("x-javis-resources") != "1":
        raise HTTPException(403)
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/resources", dependencies=[Depends(owner)])
log = logging.getLogger(__name__)
DAY = 86400
CACHE = {"graph": r"[0-9a-f]{20}\.json", "static-min": r"[0-9a-f]{32}\.(js|css)"}
clean_lock = threading.Lock()


class Limits(BaseModel):
    cpu: int = Field(default=85, ge=1, le=100)
    ram: int = Field(default=85, ge=1, le=100)
    disk: int = Field(default=10, ge=1, le=100)
    notify: bool = False


class Cleanup(BaseModel):
    groups: list[Literal["graph", "static-min"]] = Field(min_length=1, max_length=2)
    revision: str


def candidates():
    root = config.STATE_DIR / "cache"
    if root.is_symlink() or getattr(root, "is_junction", lambda: False)():
        return
    cutoff = time.time() - 7 * DAY
    for group, pattern in CACHE.items():
        folder = root / group
        if folder.is_symlink() or getattr(folder, "is_junction", lambda: False)():
            continue
        try:
            for path in folder.iterdir():
                if not re.fullmatch(pattern, path.name):
                    continue
                try:
                    info = path.lstat()
                except OSError:
                    continue
                if stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_mtime < cutoff:
                    yield group, path, info
        except FileNotFoundError:
            continue


def inventory(files):
    sizes = dict.fromkeys(CACHE, 0)
    digest = hashlib.sha256()
    for group, path, info in sorted(files):
        sizes[group] += info.st_size
        digest.update(f"{group}/{path.name}:{info.st_ino}:{info.st_size}:{info.st_mtime_ns};".encode())
    return {"sizes": sizes, "revision": digest.hexdigest()}


@router.get("/cache")
def preview():
    return inventory(candidates())


def pin_windows_folder(folder, stack):
    """Prevent a directory rename during deletion. Reject all reparse points."""
    import ctypes
    from ctypes import wintypes as wt

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, wt.LPVOID, wt.DWORD, wt.DWORD, wt.HANDLE]
    create.restype = wt.HANDLE
    close = kernel.CloseHandle
    close.argtypes = [wt.HANDLE]
    close.restype = wt.BOOL
    # OPEN_EXISTING, BACKUP_SEMANTICS | OPEN_REPARSE_POINT, no FILE_SHARE_DELETE.
    handle = create(str(folder), 0, 3, None, 3, 0x02200000, None)
    if handle == wt.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    stack.callback(close, handle)
    info = folder.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise OSError("Unsafe cache directory")


def remove_cached_file(group, path, expected):
    # Pin both levels, so an exchanged directory cannot redirect a subsequent unlink.
    root = config.STATE_DIR / "cache"
    with ExitStack() as stack:
        if os.name == "nt":
            pin_windows_folder(root, stack)
            pin_windows_folder(root / group, stack)
            if path.lstat() != expected:
                raise OSError("Changed cache entry")
            path.unlink()
        else:
            flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
            parent = os.open(root, flags)
            stack.callback(os.close, parent)
            folder = os.open(group, flags, dir_fd=parent)
            stack.callback(os.close, folder)
            if os.stat(path.name, dir_fd=folder, follow_symlinks=False) != expected:
                raise OSError("Changed cache entry")
            os.unlink(path.name, dir_fd=folder)


@router.post("/cleanup")
def cleanup(data: Cleanup):
    with clean_lock:
        files = list(candidates())
        if inventory(files)["revision"] != data.revision:
            raise HTTPException(409)
        removed = failed = 0
        for group, path, old in files:
            if group not in data.groups:
                continue
            try:
                remove_cached_file(group, path, old)
                removed += old.st_size
            except OSError:
                failed += 1
        return {"removed": removed, "failed": failed}


@router.get("/usage")
def usage(fresh: Literal["0", "1"] = "0"):
    """What fills the disk, by group (disk_usage.py). Measured at most every few minutes; fresh=1 measures again."""
    import disk_usage

    return disk_usage.latest(fresh == "1")


def db():
    conn = sqlite3.connect(config.STATE_DIR / "machine-resources.sqlite3", timeout=2)
    conn.execute("CREATE TABLE IF NOT EXISTS samples (minute INTEGER PRIMARY KEY, cpu REAL, ram REAL, free REAL)")
    conn.execute("CREATE TABLE IF NOT EXISTS preferences (id INTEGER PRIMARY KEY, value TEXT)")
    return conn


def limits(conn):
    row = conn.execute("SELECT value FROM preferences WHERE id=1").fetchone()
    return Limits.model_validate_json(row[0]) if row else Limits()


@router.post("/limits")
def save_limits(data: Limits):
    with closing(db()) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO preferences VALUES(1, ?)", (data.model_dump_json(),))
    return data


def counters():
    import psutil

    # CPU times across all cores. Exclude guest time, already included in user/nice.
    c = psutil.cpu_times()._asdict()
    total = sum(v for k, v in c.items() if k not in ("guest", "guest_nice"))
    try:
        net = psutil.net_io_counters()
    except (OSError, psutil.Error):
        net = None
    return time.monotonic(), total, c["idle"] + c.get("iowait", 0), net


def delta(a, b):
    elapsed = max(.001, b[0] - a[0])
    cpu = 100 * (1 - (b[2] - a[2]) / max(.001, b[1] - a[1]))
    def rate(key):
        if a[3] and b[3]:
            return max(0, round((getattr(b[3], key) - getattr(a[3], key)) / elapsed))
    return round(max(0, min(cpu, 100)), 1), rate("bytes_recv"), rate("bytes_sent")


def processes():
    import psutil

    rows = {}
    for p in psutil.process_iter():
        try:
            with p.oneshot():
                times = p.cpu_times()
                # Linux names may include bytes that cannot be serialized as UTF-8 JSON.
                name = (p.name() or "?").encode("utf-8", "replace").decode("utf-8")
                rows[p.pid, p.create_time()] = (name, p.memory_info().rss, times.user + times.system)
        except (psutil.Error, OSError):
            continue
    return rows


def measure():
    import psutil

    first = processes()
    a = counters()
    time.sleep(.25)
    second = processes()
    b = counters()
    cpu, down, up = delta(a, b)
    cores = psutil.cpu_count() or 1
    rows = []
    for key, (name, rss, seconds) in second.items():
        if key in first and key[0] and name != "System Idle Process":
            load = (seconds - first[key][2]) * 100 / (cores * (b[0] - a[0]))
            rows.append(dict(pid=key[0], name=name, ram=rss, cpu=round(min(100, max(0, load)), 1)))
    ram = psutil.virtual_memory()
    disk = psutil.disk_usage(str(config.STATE_DIR))
    container = Path("/.dockerenv").exists() or Path("/run/.containerenv").exists() or bool(os.getenv("KUBERNETES_SERVICE_HOST"))
    return dict(cpu=cpu, cores=cores, down=down, up=up, ram=ram.percent, available=ram.available,
                memory=ram.total, disk=disk.total, free=disk.free, used=disk.used, processes=rows,
                system=platform.system(), container=container, uptime=int(time.time()-psutil.boot_time()))


_lock = threading.Lock()
_latest = None
_sampled = 0


@router.get("/live")
def live():
    global _latest, _sampled
    with _lock:
        if _latest is None or time.monotonic() - _sampled >= 4:
            _latest = measure()
            _sampled = time.monotonic()
        return _latest


def alerts(conn, minute, cfg):
    # Require consecutive samples. A short CPU spike is normal.
    rows = conn.execute("SELECT cpu, ram, free, minute FROM samples WHERE minute BETWEEN ? AND ? ORDER BY minute DESC LIMIT 5",
                        (minute - 5, minute)).fetchall()
    result = []
    if not rows or minute - rows[0][3] > 1:
        return result
    if len(rows) == 5 and rows[0][3] - rows[-1][3] == 4 and all(r[0] >= cfg.cpu for r in rows):
        result.append("cpu")
    if (len(rows) >= 2 and rows[0][3] - rows[1][3] == 1
            and all(r[1] >= cfg.ram for r in rows[:2])):
        result.append("ram")
    if rows[0][2] < cfg.disk:
        result.append("disk")
    return result


@router.get("/history")
def history(hours: Literal["1", "24", "168", "720"] = "1"):
    minute = int(time.time() // 60)
    step = max(1, int(hours) // 2)
    with closing(db()) as conn:
        cfg = limits(conn)
        points = conn.execute("SELECT MAX(minute), AVG(cpu), AVG(ram) FROM samples "
                              "WHERE minute BETWEEN ? AND ? GROUP BY minute / ? ORDER BY MAX(minute)",
                              (minute - int(hours) * 60, minute, step)).fetchall()
        return dict(points=points, limits=cfg, alerts=alerts(conn, minute, cfg), step=step)


def record(cpu):
    import psutil

    minute = int(time.time() // 60)
    disk = psutil.disk_usage(str(config.STATE_DIR))
    with closing(db()) as conn, conn:
        conn.execute("INSERT OR REPLACE INTO samples VALUES(?,?,?,?)",
                     (minute, cpu, psutil.virtual_memory().percent, disk.free * 100 / disk.total))
        conn.execute("DELETE FROM samples WHERE minute < ?", (minute - 30 * 1440,))
        cfg = limits(conn)
        return alerts(conn, minute, cfg) if cfg.notify else []


async def monitor(notify):
    previous = None
    sent = {}
    while True:
        started = time.monotonic()
        try:
            now = await asyncio.to_thread(counters)
            if previous:
                active = await asyncio.to_thread(record, delta(previous, now)[0])
                for key in active:
                    if time.monotonic() - sent.get(key, -DAY) < 3600:
                        continue
                    name = {"cpu": "CPU", "ram": "RAM", "disk": localefmt.chu("Ổ lưu trữ", "Disk")}[key]
                    text = localefmt.chu("Cảnh báo {name}. Xem Hệ thống → Tài nguyên máy.",
                                         "{name} alert. See System → Resources.", name=name)
                    await notify("", text, kind="system", source="resources", group="incident",
                                 level="important", dedup=f"resources:{key}:{int(time.time() // 3600)}")
                    sent[key] = time.monotonic()
            previous = now
        except Exception:
            log.warning("Resource monitoring unavailable", exc_info=True)
        await asyncio.sleep(max(1, 60 - (time.monotonic() - started)))
