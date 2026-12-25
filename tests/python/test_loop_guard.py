"""The server never runs on uvloop, whose fork can freeze it for good (issue #2680).

    python tests/run.py loop_guard      (no network)

A stand-in `uvloop` package is put on the path, so the real uvicorn picks it here as it does on an old install.
"""
from _paths import ROOT, SERVER  # noqa: F401

import os
import re
import subprocess
import sys

import pytest

FAKE_UVLOOP = "import asyncio\nclass Loop(asyncio.SelectorEventLoop):\n    pass\ndef new_event_loop():\n    return Loop()\n"
MINI = """
import asyncio, os, sys
if os.environ.get("GUARD") == "1":
    import loop_guard
    loop_guard.keep_asyncio()
async def app(scope, receive, send):
    print("LOOP", type(asyncio.get_running_loop()).__module__, flush=True)
    os._exit(0)
"""


@pytest.mark.parametrize("guard, extra, expected", [
    ("0", [], "uvloop"), ("1", [], "asyncio"), ("1", ["--loop", "uvloop"], "asyncio")])
def test_a_real_uvicorn_that_would_pick_uvloop(tmp_path, guard, extra, expected):
    (tmp_path / "uvloop.py").write_text(FAKE_UVLOOP, encoding="utf-8")
    (tmp_path / "mini.py").write_text(MINI, encoding="utf-8")
    env = dict(os.environ, GUARD=guard, PYTHONPATH=os.pathsep.join([str(tmp_path), str(SERVER)]))
    r = subprocess.run([sys.executable, "-m", "uvicorn", "mini:app", "--port", "0", *extra], capture_output=True,
                       text=True, env=env, cwd=tmp_path, timeout=60)
    got = re.search(r"LOOP (\w+)", r.stdout)
    assert got and got.group(1) == expected, r.stdout + r.stderr


def test_main_asks_first_and_starts_uvicorn_itself_on_asyncio():
    src = (SERVER / "main.py").read_text(encoding="utf-8")
    assert 0 < src.index("loop_guard.keep_asyncio()") < src.index("port_guard.claim_port()")


def test_a_fresh_install_has_no_uvloop():
    lines = [x.split("#")[0].strip() for x in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()]
    assert not [x for x in lines if re.match(r"uvicorn\[|uvloop", x)]
    assert {"httptools", "watchfiles", "websockets"} <= {re.split(r"[=<>\[]", x)[0] for x in lines if x}


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
