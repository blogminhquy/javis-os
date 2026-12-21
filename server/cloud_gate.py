"""One-shot owner consent for a local, fixed HTTP status counter. No text or command channel."""
import json
import os
import re
import secrets
import socket
import stat
import threading
import time
from collections import Counter
from pathlib import Path

from cloud_policy import enabled
from cloud_store import Conflict

_pending: dict[str, tuple[float, tuple, str, str, Path]] = {}
_guard = threading.Lock()


def source():
    service = os.environ.get("JAVIS_CLOUD_SERVICE", "")
    path = Path(os.environ.get("JAVIS_CLOUD_LOG", ""))
    if not (enabled("gate_read") and path.is_absolute() and path.suffix == ".jsonl"
            and re.fullmatch("[a-zA-Z0-9_-]{1,48}", service)):
        raise Conflict("disabled")
    return socket.gethostname(), service, path


def request(scope):
    host, service, path = source()
    if scope[0] != "owner":
        raise Conflict("scope")
    nonce = secrets.token_urlsafe(24)
    now = time.monotonic()
    with _guard:
        for key in list(_pending):
            if _pending[key][0] <= now or _pending[key][1] == scope:
                del _pending[key]
        if len(_pending) >= 128:
            raise Conflict("running")
        _pending[nonce] = (now + 60, scope, host, service, path)
    return dict(nonce=nonce, service=service, seconds=300, lines=100, ttl=60)


def consume(scope, nonce, allow):
    with _guard:
        entry = _pending.pop(nonce, None)
    if not entry or entry[0] <= time.monotonic() or entry[1:] != (scope, *source()):
        raise Conflict("scope")
    if not allow:
        return {}
    counts: Counter[str] = Counter()
    now = time.time()
    fd = os.open(entry[-1], os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(fd, "rb") as f:
        info = os.fstat(f.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise Conflict("scope")
        offset = max(0, info.st_size - 32768)
        f.seek(offset)
        lines = f.read(32768).splitlines()
        if offset:
            lines = lines[1:]
        for line in lines[-100:]:
            try:
                data = json.loads(line)
                if (isinstance(data, dict) and type(data.get("status")) is int and 100 <= data["status"] < 600
                        and type(data.get("timestamp")) in (int, float) and now-300 <= data["timestamp"] <= now):
                    counts[str(data["status"])] += 1
            except (ValueError, RecursionError):
                continue
    return dict(counts)
