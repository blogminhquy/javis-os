"""CLI probes never freeze the event loop (2026-12-06 incident).

    python tests/run.py event_loop_cli_probes     (no network, no CLI installed)

On a Windows machine under load the server froze three times, each caught by its own
`[loop] the event loop has been blocked` watchdog:

  1. 92.9 s: next-prompt suggestion -> engine swap -> providers view -> grok_cli.find_grok_cli
     -> claude_cli.tim_binary -> shutil.which, on the loop.
  2. 61.0 s: team turn -> main._cli_do_sau -> claude_cli.co_co -> `claude --help`
     (subprocess.run, timeout=20 did not bound it: a grandchild kept the pipes open).
  3. 26.7 s: mcp_client._initialize -> _discard_process -> winproc.kill_tree (taskkill), on the loop.

Each section fakes the slow part and runs an asyncio heartbeat beside the call: the heartbeat's
largest gap must stay far below the fake's delay.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import subprocess
import sys
import tempfile
import time

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-loop-probes-"))

import claude_cli  # noqa: E402
import mcp_client  # noqa: E402
import winproc     # noqa: E402

_fails = []
SLOW_S = 1.2          # how long each fake stalls
GAP_LIMIT_S = 0.4     # the most the heartbeat may miss while the call runs


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + ((" [" + str(extra) + "]") if extra and not cond else ""))
    if not cond:
        _fails.append(name)


async def _with_heartbeat(coro):
    """Run `coro` beside a 20 ms heartbeat; return (result, largest heartbeat gap in seconds)."""
    gaps = []
    stop = asyncio.Event()

    async def beat():
        last = time.monotonic()
        while not stop.is_set():
            await asyncio.sleep(0.02)
            now = time.monotonic()
            gaps.append(now - last)
            last = now

    hb = asyncio.ensure_future(beat())
    await asyncio.sleep(0.05)
    try:
        res = await coro
    finally:
        stop.set()
        await hb
    return res, max(gaps or [0.0])


# ============================================================
# 1. find_binary: cached, so a slow `which` is paid once
# ============================================================
_real_which = claude_cli.shutil.which
_real_remembered = claude_cli._binary_da_nho
_calls = {"n": 0}
_tmp = tempfile.mkdtemp(prefix="javis-bin-")
_fake_bin = os.path.join(_tmp, "fakecli")
with open(_fake_bin, "w") as f:
    f.write("x")


def _slow_which(name, path=None, mode=None):
    _calls["n"] += 1
    time.sleep(0.2)
    return _fake_bin if name == "fakecli" and os.path.isfile(_fake_bin) else None


try:
    claude_cli.forget_binaries()
    claude_cli.shutil.which = _slow_which
    claude_cli._binary_da_nho = lambda name: None
    first = claude_cli.find_binary("fakecli")
    n_after_first = _calls["n"]
    t0 = time.monotonic()
    second = claude_cli.find_binary("fakecli")
    took = time.monotonic() - t0
    check("find_binary finds the binary", first == _fake_bin, first)
    check("a second lookup is answered from memory (no new which)",
          second == _fake_bin and _calls["n"] == n_after_first and took < 0.05, (_calls["n"], took))

    claude_cli.find_binary("missing-cli")
    n = _calls["n"]
    check("a miss is remembered too", claude_cli.find_binary("missing-cli") is None and _calls["n"] == n)

    os.remove(_fake_bin)
    n = _calls["n"]
    gone = claude_cli.find_binary("fakecli")
    check("a cached path whose file is gone is looked up again", _calls["n"] > n and gone is None, (_calls["n"], gone))

    claude_cli.forget_binaries()
    n = _calls["n"]
    claude_cli.find_binary("missing-cli")
    check("forget_binaries clears the cache", _calls["n"] > n)
finally:
    claude_cli.shutil.which = _real_which
    claude_cli._binary_da_nho = _real_remembered
    claude_cli.forget_binaries()


# ============================================================
# 2. co_co / _help_text: never runs `claude --help` on the loop
# ============================================================
_real_find = claude_cli.find_claude_cli
_real_run_capture = winproc.run_capture
_probe = {"n": 0}


def _slow_help(args, timeout, grace=5.0):
    _probe["n"] += 1
    time.sleep(SLOW_S)
    return 0, "Usage: claude [options]\n  --effort <level>\n"


claude_cli.forget_binaries()
claude_cli._BIN_CACHE.update({("there", "", ""): (time.monotonic(), "/x"), ("missing", "", ""): (time.monotonic(), None)})
claude_cli.forget_binaries(misses_only=True)
check("a status card forgets only the 'not installed' answers", [k[0] for k in claude_cli._BIN_CACHE] == ["there"])
claude_cli.forget_binaries()

try:
    claude_cli.find_claude_cli = lambda: sys.executable   # any real file, for the (path, size, mtime) key
    winproc.run_capture = _slow_help
    claude_cli._CO_CACHE.update(sig=None, help="")

    async def ask_on_loop():
        return claude_cli.co_co("--effort")

    res, gap = asyncio.run(_with_heartbeat(ask_on_loop()))
    check("co_co on the loop with a cold cache answers False at once", res is False, res)
    check(f"co_co on the loop does not block it (largest gap {gap:.2f}s)", gap < GAP_LIMIT_S, gap)

    t = claude_cli._HELP_WARMING["thread"]
    check("a cold cache starts the probe in a background thread", t is not None)
    if t is not None:
        t.join(SLOW_S + 5)
    check("after warming, co_co answers from the cache", claude_cli.co_co("--effort") is True)
    check("the probe ran exactly once", _probe["n"] == 1, _probe["n"])

    # The CLI updated itself (same path, new file): the old text answers until the new one is read.
    claude_cli._CO_CACHE["sig"] = (sys.executable, -1, -1)
    res, gap = asyncio.run(_with_heartbeat(ask_on_loop()))
    check("right after a CLI update --effort is still passed", res is True and gap < GAP_LIMIT_S, (res, gap))
    claude_cli._HELP_WARMING["thread"].join(SLOW_S + 5)
    check("and the new version was asked", _probe["n"] == 2 and claude_cli._CO_CACHE["sig"][1] > 0, _probe["n"])
    _probe["n"] = 1

    # Off the loop (a worker thread, start-up warm), a cold cache is probed right there.
    claude_cli._CO_CACHE.update(sig=None, help="")
    check("off the loop, co_co probes synchronously", claude_cli.co_co("--effort") is True and _probe["n"] == 2)

    # A probe that got no answer is not remembered for good.
    winproc.run_capture = lambda args, timeout, grace=5.0: (None, "Usage: claude")
    claude_cli._CO_CACHE.update(sig=None, help="")
    check("a help text that was cut off says no", claude_cli.co_co("--effort") is False)
    winproc.run_capture = _slow_help
    check("and is not asked again right away", claude_cli.co_co("--effort") is False and _probe["n"] == 2)
    claude_cli._CO_CACHE["ts"] -= claude_cli._HELP_RETRY_S + 1
    check("but is asked again later", claude_cli.co_co("--effort") is True and _probe["n"] == 3)
finally:
    claude_cli.find_claude_cli = _real_find
    winproc.run_capture = _real_run_capture
    claude_cli._CO_CACHE.update(sig=None, help="")


# ============================================================
# 2b. winproc.run_capture: a grandchild holding the pipes cannot stretch the timeout
# ============================================================
# subprocess.run(timeout=1) here waits for the grandchild's 30 s sleep (the 61 s freeze of 2026-12-06).
_child = ("import subprocess, sys, time; "
          "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)']); "
          "print('started', flush=True); time.sleep(30)")
t0 = time.monotonic()
rc, out = winproc.run_capture([sys.executable, "-c", _child], timeout=1.5, grace=3.0)
took = time.monotonic() - t0
check(f"run_capture returns soon after its timeout even with a grandchild ({took:.1f}s)", took < 10, took)
check("run_capture reports the timeout as returncode None", rc is None, rc)
rc, out = winproc.run_capture([sys.executable, "-c", "print('hi')"], timeout=20)
check("run_capture returns output and exit code normally", rc == 0 and "hi" in out, (rc, out))


# ============================================================
# 3. mcp_client: taskkill runs in a worker thread
# ============================================================
_real_kill_tree = winproc.kill_tree
_killed = {"n": 0}


def _slow_kill_tree(pid):
    _killed["n"] += 1
    time.sleep(SLOW_S)
    return True


class _FakeProc:
    pid = 424242
    returncode = -9

    async def wait(self):
        return 0


try:
    winproc.kill_tree = _slow_kill_tree
    for name in ("_discard_process", "close"):
        sess = mcp_client.McpStdioSession("fake-mcp", [], label="fake", key="")
        sess.proc = _FakeProc()
        _, gap = asyncio.run(_with_heartbeat(getattr(sess, name)()))
        check(f"McpStdioSession.{name} kills the tree off the loop (largest gap {gap:.2f}s)", gap < GAP_LIMIT_S, gap)
    check("kill_tree really ran for both", _killed["n"] == 2, _killed["n"])
finally:
    winproc.kill_tree = _real_kill_tree


# A session that replaces another one of the same connection starts its process after the old one ended.
_SERVER = """import json, sys
for line in sys.stdin:
    m = json.loads(line)
    if "id" in m:
        r = {"tools": []} if m["method"] == "tools/list" else {"protocolVersion": "2024-11-05", "capabilities": {},
                                                              "serverInfo": {"name": "x", "version": "1"}}
        print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r}), flush=True)
"""


async def _replace_a_session():
    spec = {"key": "conn-1", "transport": "stdio", "command": sys.executable, "args": ["-c", _SERVER], "label": "x"}
    pool = mcp_client.SessionPool()
    key, first = pool._get(spec)
    await first.list_tools()
    pool.invalidate(key)
    _, second = pool._get(spec)
    await second.list_tools()
    seen = (first is not second, first.proc.returncode is not None)
    await pool.close_all()
    return seen


def _late_kill(pid):
    time.sleep(SLOW_S)
    return _real_kill_tree(pid)


try:
    winproc.kill_tree = _late_kill
    (replaced, old_ended), gap = asyncio.run(_with_heartbeat(_replace_a_session()))
    check("the new process starts once the old one has ended", replaced and old_ended, (replaced, old_ended))
    check(f"and nothing waits on the loop meanwhile (largest gap {gap:.2f}s)", gap < GAP_LIMIT_S, gap)
    check("no session is left in the closing list", not mcp_client._ENDING, mcp_client._ENDING)
finally:
    winproc.kill_tree = _real_kill_tree


# A helper that left the process group keeps the pipes open after the launcher was killed: the restart must not wait for
# the helper (`proc.wait()` does, on Python 3.11 and newer).
_WITH_HELPER = """import subprocess, sys
subprocess.Popen([sys.executable, "-c", "import time; time.sleep(12)"], start_new_session=True)
""" + _SERVER


async def _replace_with_helper():
    spec = {"key": "conn-2", "transport": "stdio", "command": sys.executable, "args": ["-c", _WITH_HELPER], "label": "x"}
    pool = mcp_client.SessionPool()
    key, first = pool._get(spec)
    await first.list_tools()
    pool.invalidate(key)
    _, second = pool._get(spec)
    t0 = time.monotonic()
    await second.list_tools()
    took = time.monotonic() - t0
    await pool.close_all()
    return took


if os.name != "nt":      # on Windows the whole tree goes with taskkill, there is no process group to leave
    took = asyncio.run(_replace_with_helper())
    check(f"a helper holding the pipes does not hold the restart ({took:.1f}s)", took < 8, took)
    check("and that session left the closing list too", not mcp_client._ENDING, mcp_client._ENDING)


# ============================================================
# 4. winproc.which_cached: one `which` per name, then memory
# ============================================================
import shutil  # noqa: E402

_real_shutil_which = shutil.which
_w = {"n": 0}


def _counting_which(name, *a, **k):
    _w["n"] += 1
    return sys.executable if name == "present" else None


try:
    winproc._WHICH_CACHE.clear()
    shutil.which = _counting_which
    a = winproc.which_cached("present")
    b = winproc.which_cached("present")
    winproc.which_cached("absent")
    winproc.which_cached("absent")
    check("which_cached asks shutil.which once per name", a == b == sys.executable and _w["n"] == 2, _w["n"])
finally:
    shutil.which = _real_shutil_which
    winproc._WHICH_CACHE.clear()


# ============================================================
# 5. The call sites keep the fixes
# ============================================================
_main_src = (SERVER / "main.py").read_text(encoding="utf-8")
_i = _main_src.index("async def _next_prompt_ask(")
_body = _main_src[_i:_main_src.index("\nnext_prompt.wire(", _i)]
check("_next_prompt_ask builds its engine in a worker thread", "await asyncio.to_thread(build)" in _body)
check("server start warms the CLI probes", "async def _warm_cli_probes(" in _main_src
      and "claude_cli.warm_help)" in _main_src and "grok_cli._help_text)" in _main_src
      and "antigravity_cli._help_text)" in _main_src)

if _fails:
    print(f"\n{len(_fails)} FAIL")
    sys.exit(1)
print("\nall green")
