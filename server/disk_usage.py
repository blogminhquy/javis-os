"""What fills the disk that holds Javis's data: sizes by group for the Storage tab of the Resources page (2026-12-15).

Every folder measured here is chosen by the server; a client never sends a path. Groups:

- ``cache``: Javis caches and temp files, plus the pip, npm and uv download caches of the account running Javis.
- ``logs``: Javis logs; ``old`` is the part not written for 14 days.
- ``backups``: the copies kept before each self-improvement, so it can be undone.
- ``trash``: deleted brain items and purged data that can still be restored.
- ``docker``: images, containers, volumes and build cache, read from ``docker system df`` when Docker is there and
  keeps its data on this disk; ``reclaimable`` is what Docker itself reports as unused.
- ``brain``: every brain folder.
- ``javis``: the rest of Javis's state (chats, tasks, settings, databases).
- ``system``: what the disk uses beyond all of the above.

Each group carries a ``tag`` matching what the "Ask AI to clean up" request lets the model do: ``ok`` (safe to remove
without asking), ``ask`` (list and wait for the owner) or ``keep``. Walking never follows a link and never leaves the
disk, and the whole measurement stops after ``BUDGET`` seconds, marking the result ``partial``.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import threading
import time
from pathlib import Path

import config

BUDGET = 25.0          # seconds for one whole measurement
KEEP_FOR = 600         # seconds a measurement is reused
MIN_GAP = 30           # seconds: "Measure again" pressed sooner reuses the last one
OLD_LOG = 14 * 86400   # a log not written for this long is "old"
TAGS = {"cache": "ok", "logs": "ok", "docker": "ask", "backups": "ask", "trash": "ask", "brain": "keep", "javis": "keep"}
LOG_FILE = re.compile(r".*\.log(\.\d+)?$")
NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0   # no console flashing up on Windows

_lock = threading.Lock()
_latest: dict | None = None
_at = 0.0


def brains_dir() -> Path:
    return Path(os.getenv("BRAINS_DIR", str(Path(__file__).resolve().parent.parent / "brains")))


def _usage(info: os.stat_result) -> int:
    blocks = getattr(info, "st_blocks", None)
    return blocks * 512 if blocks is not None else info.st_size


class _Walk:
    """Sizes of folders on one device, never following a link, within one deadline."""

    def __init__(self, device: int, deadline: float):
        self.device, self.deadline, self.partial = device, deadline, False

    def size(self, root: Path, skip: set[Path] = frozenset(), skip_file=None, old_before: float | None = None):
        total = old = 0
        try:
            info = root.lstat()
        except OSError:
            return 0, 0
        if info.st_dev != self.device:
            return 0, 0
        if not stat.S_ISDIR(info.st_mode):
            n = _usage(info) if stat.S_ISREG(info.st_mode) else 0
            return n, (n if old_before is not None and info.st_mtime < old_before else 0)
        stack = [root]
        while stack:
            if time.monotonic() > self.deadline:
                self.partial = True
                break
            folder = stack.pop()
            try:
                entries = list(os.scandir(folder))
            except OSError:
                continue
            for entry in entries:
                path = Path(entry.path)
                if path in skip:
                    continue
                try:
                    st = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                if st.st_dev != self.device:
                    continue
                if stat.S_ISDIR(st.st_mode):
                    stack.append(path)
                elif stat.S_ISREG(st.st_mode):
                    if skip_file and folder == root and skip_file(entry.name):
                        continue
                    n = _usage(st)
                    total += n
                    if old_before is not None and st.st_mtime < old_before:
                        old += n
        return total, old


_UNITS = {"b": 1, "kb": 1e3, "mb": 1e6, "gb": 1e9, "tb": 1e12}


def _docker_bytes(text: str) -> int:
    m = re.match(r"\s*([\d.]+)\s*([kmgt]?b)", str(text or "").lower())
    return int(float(m.group(1)) * _UNITS[m.group(2)]) if m else 0


def docker(device: int, timeout: float) -> dict | None:
    """Docker's own figures, only when its data lives on this disk. None when Docker is absent or does not answer."""
    exe = shutil.which("docker")
    if not exe or timeout <= 1:
        return None
    try:
        root = subprocess.run([exe, "info", "--format", "{{.DockerRootDir}}"], capture_output=True, text=True,
                              timeout=min(5, timeout), creationflags=NO_WINDOW).stdout.strip()
        if not root or os.stat(root).st_dev != device:
            return None
        out = subprocess.run([exe, "system", "df", "--format", "{{json .}}"], capture_output=True, text=True,
                             timeout=min(15, timeout), creationflags=NO_WINDOW).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    size = reclaimable = 0
    for line in out.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        size += _docker_bytes(row.get("Size"))
        reclaimable += _docker_bytes(row.get("Reclaimable"))
    return {"size": size, "reclaimable": min(reclaimable, size)} if size else None


def measure(budget: float = BUDGET) -> dict:
    state = config.STATE_DIR
    disk = shutil.disk_usage(state)
    device = os.stat(state).st_dev
    started = time.monotonic()
    walk = _Walk(device, started + budget)
    home = Path.home()
    brains = brains_dir()
    special = {state / n for n in ("cache", "tmp", "logs", "self_upgrade", "brain-trash", "purge-trash")}
    groups: dict[str, dict] = {}

    def add(gid, size, **extra):
        if size > 0:
            groups[gid] = {"id": gid, "size": size, "tag": TAGS.get(gid, ""), **extra}

    import ai_storage
    import codex_log_janitor
    for kind, group in ai_storage.measure(walk, special, codex_log_janitor.max_bytes()).items():
        add(kind, tag="keep", **group)
    found = docker(device, budget - 2)
    if found:
        add("docker", found["size"], reclaimable=found["reclaimable"])
    cache = sum(walk.size(p)[0] for p in (state / "cache", state / "tmp", home / ".cache" / "pip",
                                          home / ".npm" / "_cacache", home / ".cache" / "uv"))
    add("cache", cache)
    old_before = time.time() - OLD_LOG
    logs, old = walk.size(state / "logs", old_before=old_before)
    try:
        for entry in os.scandir(state):
            if entry.is_file(follow_symlinks=False) and LOG_FILE.fullmatch(entry.name):
                n, o = walk.size(Path(entry.path), old_before=old_before)
                logs, old = logs + n, old + o
    except OSError:
        pass
    add("logs", logs, old=old)
    add("backups", walk.size(state / "self_upgrade")[0])
    add("trash", walk.size(state / "brain-trash")[0] + walk.size(state / "purge-trash")[0])
    add("brain", walk.size(brains)[0])
    # A brain folder inside the state folder is counted once, as brain.
    add("javis", walk.size(state, skip=special | {brains}, skip_file=LOG_FILE.fullmatch)[0])
    counted = sum(g["size"] for g in groups.values())
    add("system", max(0, disk.used - counted))
    ordered = sorted(groups.values(), key=lambda g: -g["size"])
    safe = groups.get("cache", {}).get("size", 0) + old
    ask = sum(groups.get(g, {}).get("size", 0) for g in ("backups", "trash")) + (found or {}).get("reclaimable", 0)
    return {"measured_at": int(time.time()), "partial": walk.partial, "disk": disk.total, "used": disk.used,
            "free": disk.free, "groups": ordered, "safe": safe, "ask": ask}


def latest(fresh: bool = False) -> dict:
    """The last measurement while it is recent, otherwise a new one. One measurement at a time."""
    global _latest, _at
    with _lock:
        age = time.monotonic() - _at
        if _latest is None or age > KEEP_FOR or (fresh and age > MIN_GAP):
            _latest = measure()
            _at = time.monotonic()
        return _latest
