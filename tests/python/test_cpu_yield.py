"""Engine processes yield the CPU to the web server (2026-12-21, server/cpu_yield.py).

Measured on a 2-core VPS: a dozen engine processes and a build shared the cores with the web server on equal terms,
so the dashboard waited behind background work. Engines now run at a lower CPU priority than the server.

  1. lower(pid) reaches every thread of the engine, every process it already started, and what it starts later.
  2. Only a process this server started is touched: a pid that is not our child, ourselves, pid 1, nonsense, all refused.
  3. The engine's own session group is lowered where the kernel has such groups; the server's own group never is.
  4. JAVIS_ENGINE_NICE: 0 turns it off, a bad value falls back to the default, the value is kept in 1 to 19.
  5. Every engine start calls it; the server's own helpers and the voice call engine do not.
  6. Where the kernel groups sessions, the watcher lowers a session the engine starts later, and retries a group
     write the kernel refused. It never touches a pid whose start time is not the one it was given.

Real processes, no mocks. POSIX only: on Windows the module is a no-op and this file only checks that.

    python tests/run.py cpu_yield
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import re
import subprocess
import sys
import time

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import cpu_yield  # noqa: E402

fails = []


def check(name, cond, extra=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or extra is None else "  " + repr(extra)))
    if not cond:
        fails.append(name)


os.environ.pop("JAVIS_ENGINE_NICE", None)

if os.name != "posix":
    check("off on Windows: no value, nothing lowered", cpu_yield.nice_value() == 0 and cpu_yield.lower(os.getpid()) is False)
else:
    NICE = cpu_yield.nice_value()
    check("the default lowers engines by 10", NICE == 10 == cpu_yield.DEFAULT_NICE)

    # An engine: two threads besides the main one, a child started before we look, one more started on request.
    ENGINE = r'''
import subprocess, sys, threading, time
for _ in range(2):
    threading.Thread(target=time.sleep, args=(60,), daemon=True).start()
first = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
print(first.pid, flush=True)
sys.stdin.readline()
later = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
print(later.pid, flush=True)
sys.stdin.readline()
apart = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], start_new_session=True)
print(apart.pid, flush=True)
time.sleep(60)
'''

    def nice_of(pid):
        return os.getpriority(os.PRIO_PROCESS, pid)

    def threads_of(pid):
        try:
            return [int(x) for x in os.listdir(f"/proc/{pid}/task")]
        except OSError:
            return [pid]

    has_proc = os.path.isdir("/proc/self/task")
    mine_before = nice_of(os.getpid())
    group_before = cpu_yield._autogroup(os.getpid())[0]
    groups_on = cpu_yield._groups_on()

    def group_nice(pid):
        return cpu_yield._autogroup(pid)[1]

    def swept(pid, tries=30):
        """The kernel takes one group write per 100 ms from an unprivileged process, machine-wide, and other test files
        lower processes too: give the watcher's pass the few tries it gets in real life."""
        for _ in range(tries):
            if group_nice(pid) >= NICE:
                return True
            time.sleep(0.12)
            cpu_yield.sweep()
        return group_nice(pid) >= NICE

    def own_group():
        with open("/proc/self/autogroup", encoding="ascii") as f:
            return f.read().split()
    own_before = own_group() if group_before else []
    engine = subprocess.Popen([sys.executable, "-c", ENGINE], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              text=True, start_new_session=True)
    try:
        first = int(engine.stdout.readline())
        check("before: the engine runs at the server's own priority", nice_of(engine.pid) == mine_before)

        if has_proc:
            check("a process started by someone else is refused and left alone",
                  cpu_yield.lower(first) is False and nice_of(first) == mine_before, nice_of(first))

        t0 = time.perf_counter()
        done = cpu_yield.lower(engine.pid)
        took_ms = (time.perf_counter() - t0) * 1000
        check("lower() reports the engine as done", done is True)
        tids = threads_of(engine.pid)
        check("every thread of the engine is lowered", (len(tids) >= 3 or not has_proc)
              and all(nice_of(t) >= NICE for t in tids), [(t, nice_of(t)) for t in tids])
        if has_proc:
            check("a process the engine had already started is lowered too", nice_of(first) >= NICE, nice_of(first))
        engine.stdin.write("go\n")
        engine.stdin.flush()
        later = int(engine.stdout.readline())
        check("what the engine starts afterwards inherits the lower priority", nice_of(later) >= NICE, nice_of(later))
        check("the server itself keeps its priority", nice_of(os.getpid()) == mine_before)
        check("it is cheap enough to call on the event loop (well under a quarter of a second)", took_ms < 250, round(took_ms, 2))
        check("a second call changes nothing and still says done", cpu_yield.lower(engine.pid) is True)

        if group_before:
            # The kernel groups each session: the engine's group carries the value, the server's own group does not.
            check("the engine's session group is lowered", cpu_yield._autogroup(engine.pid)[0] != group_before
                  and swept(engine.pid), cpu_yield._autogroup(engine.pid))
            check("the server's own session group is untouched", own_group() == own_before, own_group())

            same = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])   # same session as us
            try:
                check("an engine in the server's own session is lowered by its threads only", cpu_yield.lower(same.pid) is True
                      and nice_of(same.pid) >= NICE)
                check("...and never by lowering the group the server is in", own_group() == own_before, own_group())
            finally:
                same.kill()
                same.wait()

        if groups_on:
            # A session of its own, started after the engine was lowered: a new group at the normal value. The watcher
            # finds it; the first call could not.
            engine.stdin.write("go\n")
            engine.stdin.flush()
            apart = int(engine.stdout.readline())
            check("the engine is watched, by a thread of its own", engine.pid in cpu_yield._watched
                  and cpu_yield._watcher is not None and cpu_yield._watcher.daemon)
            check("a session the engine starts later begins at the normal group value",
                  cpu_yield._autogroup(apart)[0] not in ("", cpu_yield._autogroup(engine.pid)[0]) and group_nice(apart) < NICE,
                  cpu_yield._autogroup(apart))
            check("the watcher lowers that session's group", swept(apart), cpu_yield._autogroup(apart))
            check("...and the server's own group is still untouched", own_group() == own_before, own_group())
            try:
                os.kill(apart, 9)
            except OSError:
                pass

            # The same pid with another start time is another process: let go, never touched.
            stranger = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], start_new_session=True)
            try:
                with cpu_yield._WATCH_LOCK:
                    cpu_yield._watched[stranger.pid] = "1"
                cpu_yield.sweep()
                check("a watched pid that is no longer the same process is dropped and left alone",
                      stranger.pid not in cpu_yield._watched and nice_of(stranger.pid) == mine_before
                      and group_nice(stranger.pid) < NICE, (nice_of(stranger.pid), cpu_yield._autogroup(stranger.pid)))
            finally:
                stranger.kill()
                stranger.wait()
        else:
            check("no session groups here: nothing is watched and no thread is started",
                  not cpu_yield._watched and cpu_yield._watcher is None)
    finally:
        try:
            os.killpg(engine.pid, 9)
        except OSError:
            pass
        engine.wait()
    if groups_on:
        cpu_yield.sweep()
        check("an engine that ended is no longer watched", engine.pid not in cpu_yield._watched)

        # A machine that refuses a new thread: the engine is still lowered, and the next engine gets its watcher.
        with cpu_yield._WATCH_LOCK:
            cpu_yield._watched.clear()
            cpu_yield._watcher = None
        real_start = cpu_yield.threading.Thread.start

        def no_thread(self):
            raise RuntimeError("can't start new thread")
        a = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], start_new_session=True)
        b = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], start_new_session=True)
        try:
            cpu_yield.threading.Thread.start = no_thread
            try:
                refused = cpu_yield.lower(a.pid)
            finally:
                cpu_yield.threading.Thread.start = real_start
            check("no thread to be had: the engine is lowered all the same, and no dead watcher is kept",
                  refused is True and nice_of(a.pid) >= NICE and cpu_yield._watcher is None, cpu_yield._watcher)
            check("the next engine starts the watcher", cpu_yield.lower(b.pid) is True
                  and cpu_yield._watcher is not None and cpu_yield._watcher.is_alive())
            # Engines started together: a patient pass, as the watcher's own thread makes it, finishes them all.
            cpu_yield.sweep(patient=True)
            check("one patient pass lowers every group, whatever the kernel's write limit",
                  group_nice(a.pid) >= NICE and group_nice(b.pid) >= NICE, (group_nice(a.pid), group_nice(b.pid)))
        finally:
            for pr in (a, b):
                pr.kill()
                pr.wait()

    check("ourselves, pid 1, pid 0 and nonsense are refused",
          not any(cpu_yield.lower(x) for x in (os.getpid(), 1, 0, -5, None, "abc", 10 ** 9)))
    check("the server's priority is still its own after the refusals", nice_of(os.getpid()) == mine_before)

    class _Fake:
        pass
    check("a client with no process behind it is refused quietly", cpu_yield.lower_client(_Fake()) is False
          and cpu_yield.lower_client(None) is False)
    sdk = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        client = _Fake()
        client._transport = _Fake()
        client._transport._process = sdk
        check("the CLI behind an Agent SDK client is lowered", cpu_yield.lower_client(client) is True and nice_of(sdk.pid) >= NICE)
    finally:
        sdk.kill()
        sdk.wait()

    # A Claude turn: the wrapper around ClaudeSDK.query lowers the CLI of the turn's client, once, from the outside.
    import asyncio
    import claude_sdk_engine as eng

    real_query = eng.ClaudeSDK.query
    turn = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    trial = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])

    def client_of(proc):
        c = _Fake()
        c._transport = _Fake()
        c._transport._process = proc
        return c

    async def fake_query(self, prompt):
        yield {"type": "status"}                      # an event before the client exists
        with eng._LOCK:
            eng._ACTIVE[self.client] = (self.tag, None)
        for word in ("a", "b"):
            yield {"type": "text", "text": word}

    async def collect(cli):
        return [ev async for ev in cli.query("hi")]

    try:
        eng.ClaudeSDK.query = fake_query
        check("the wrapper installs, and installing again does not stack it",
              cpu_yield.install() is True and cpu_yield.install() is True
              and eng.ClaudeSDK.query.__wrapped__ is fake_query)
        cli = object.__new__(eng.ClaudeSDK)
        cli.tag, cli.client = "t-yield", client_of(turn)
        events = asyncio.run(collect(cli))
        check("the turn's events pass through unchanged",
              events == [{"type": "status"}, {"type": "text", "text": "a"}, {"type": "text", "text": "b"}], events)
        check("the CLI of the turn is lowered", nice_of(turn.pid) >= NICE, nice_of(turn.pid))
        other = object.__new__(eng.ClaudeSDK)
        other.tag, other.client, other.trial_profile = "t-trial", client_of(trial), object()
        asyncio.run(collect(other))
        check("a qualified trial profile keeps its own process untouched", nice_of(trial.pid) == mine_before, nice_of(trial.pid))
    finally:
        eng.ClaudeSDK.query = real_query
        with eng._LOCK:
            eng._ACTIVE.clear()
        for pr in (turn, trial):
            pr.kill()
            pr.wait()

    # The support switch.
    os.environ["JAVIS_ENGINE_NICE"] = "0"
    off = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        check("JAVIS_ENGINE_NICE=0 turns it off", cpu_yield.nice_value() == 0 and cpu_yield.lower(off.pid) is False
              and nice_of(off.pid) == mine_before)
    finally:
        off.kill()
        off.wait()
    for raw, want in (("5", 5), ("19", 19), ("40", 19), ("-3", 0), ("abc", 10), ("", 10), (" 7 ", 7)):
        os.environ["JAVIS_ENGINE_NICE"] = raw
        check(f"JAVIS_ENGINE_NICE={raw!r} gives {want}", cpu_yield.nice_value() == want, cpu_yield.nice_value())
    os.environ.pop("JAVIS_ENGINE_NICE", None)

# Wiring: every engine start, and nothing that must stay as fast as the server.
src = {p.name: p.read_text(encoding="utf-8") for p in (ROOT / "server").glob("*.py")}
check("Codex (one turn): lowered right after it starts",
      re.search(r"proc = codex_rebuild\.launch\([\s\S]{0,500}?_ACTIVE_PROCS\[proc\] = self\.tag\n\s+_yield_cpu\(proc\)", src["claude_cli.py"]))
check("Codex (app-server): lowered right after it starts",
      re.search(r"proc = codex_rebuild\.launch\([\s\S]{0,400}?\n    cc\._yield_cpu\(proc\)\n    return proc", src["codex_steer.py"]))
check("Grok Build: lowered right after it starts",
      re.search(r"self\._proc = proc\n\s+if self\.yield_cpu:\n\s+_yield_cpu\(proc\)", src["grok_cli.py"]))
check("Antigravity (one turn): lowered right after it starts",
      re.search(r"_ACTIVE_PROCS\[proc\] = self\.tag\n\s+_yield_cpu\(proc\)\n\s+held\[\"proc\"\] = proc", src["antigravity_cli.py"]))
check("Antigravity (kept process, also the ACP way): lowered where it is started",
      re.search(r"proc = subprocess\.Popen\([\s\S]{0,300}?\n    _yield_cpu\(proc\)\n    return proc", src["agy_warm.py"])
      and "agy_warm._spawn" in src["agy_acp.py"])
check("Claude (a kept process): lowered where it connects",
      re.search(r"client\.connect\(\)\)\n    try:[^\n]*\n        import cpu_yield\n        cpu_yield\.lower_client\(client\)", src["claude_warm.py"]))
check("Claude (one turn): the wrapper is installed with the others, below the exit reason wrapper",
      0 < src["claude_cli.py"].find("cpu_yield.install()") < src["claude_cli.py"].find("claude_exit_reason.install()"))
check("claude_sdk_engine.py is a pinned source and is not touched",
      "cpu_yield" not in src["claude_sdk_engine.py"] and "_yield_cpu" not in src["claude_sdk_engine.py"])
try:
    import inspect
    from claude_agent_sdk import ClaudeSDKClient
    from claude_agent_sdk._internal.transport.subprocess_cli import SubprocessCLITransport
    check("the installed Agent SDK still keeps the CLI where lower_client looks (client._transport._process)",
          "self._transport" in inspect.getsource(ClaudeSDKClient) and "self._process" in inspect.getsource(SubprocessCLITransport))
except ImportError:
    print("skip the Agent SDK is not installed here")
check("Grok Build: a voice call's GrokCLI opts out, every other one yields",
      re.search(r"\n    yield_cpu = True\n", src["grok_cli.py"]) and "self.cli.yield_cpu = False" in src["voice_brain.py"])
check("the shell of the API engines: a command and a background process are both lowered",
      len(re.findall(r"creationflags=_co_tao_tien_trinh\(\)\)\n\s+_yield_cpu\(p\)", src["coding_terminal.py"])) == 2)
check("a scheduled script is lowered", "cpu_yield.lower(proc.pid)" in src["reminders.py"])
check("the helpers only ever call cpu_yield and swallow its errors",
      all(re.search(r"def _yield_cpu\([^)]*\)[^\n]*:\n    \"\"\"[^\n]*\n    try:\n        import cpu_yield\n        cpu_yield\.lower(_client)?\([^\n]*\n    except Exception:", src[f])
          for f in ("claude_cli.py", "coding_terminal.py")))
KEEP_FAST = ("voice_brain.py", "voice_live.py", "codex_realtime.py", "remote_tunnel.py", "mcp_client.py", "terminal.py",
             "local_stt.py", "stt.py", "browser_panel.py")
check("the voice call engine, the tunnel, the server's own MCP servers and the owner's terminal are not lowered",
      not [f for f in KEEP_FAST if "cpu_yield" in src[f] or "_yield_cpu" in src[f]],
      [f for f in KEEP_FAST if "cpu_yield" in src[f] or "_yield_cpu" in src[f]])
check("no preexec_fn: the priority is set after the process exists", "preexec_fn=" not in src["cpu_yield.py"])
for name in ("server/cpu_yield.py", "tests/python/test_cpu_yield.py"):
    s = (ROOT / name).read_text(encoding="utf-8")
    check(f"{name} has no long dash", chr(0x2014) not in s and chr(0x2013) not in s)

print()
print(("FAIL - " + str(len(fails)) + " check(s)") if fails else "PASS - test_cpu_yield")
raise SystemExit(1 if fails else 0)
