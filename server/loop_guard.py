"""The server never runs on uvloop (issue #2680, 2026-12-25).

uvicorn picks uvloop by itself when it is installed. uvloop starts a child process with a plain fork while it holds the
GIL, then waits on a pipe until the child has replaced itself, and it runs Python code in the child in between. Javis
has dozens of threads: when one of them holds a lock at that moment, the child waits on it forever and so does the
whole server. The port still accepts connections, nothing answers, and even the loop watch cannot print. Asyncio's own
loop starts children without Python code after the fork, and chat turns wait on models, not on the loop.

requirements.txt no longer installs uvloop, but an update leaves the old package in place, and many installs start
uvicorn from a service file no update rewrites. uvicorn imports `main` before it makes its loop, so taking uvloop out
of uvicorn's own list from here covers every way Javis is started, an explicit `--loop uvloop` included.
"""
from __future__ import annotations

import sys


def keep_asyncio() -> bool:
    """Make uvicorn use asyncio's loop whatever it was asked for. True when it applied."""
    config = sys.modules.get("uvicorn.config")
    if config is None:
        return False       # `python main.py` or a test: uvicorn is not the one importing this
    factories = getattr(config, "LOOP_FACTORIES", None)
    if isinstance(factories, dict) and factories.get("asyncio"):
        for name in ("auto", "uvloop"):
            factories[name] = factories["asyncio"]
        return True
    if "uvloop" not in sys.modules:
        sys.modules["uvloop"] = None   # another uvicorn: `import uvloop` fails there, and it falls back to asyncio
    return True
