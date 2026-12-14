"""The Windows watchdog follows the autostart switch, so machines installed before it get it too (PR #1868 follow-up).

    python tests/run.py windows_watchdog_sync      (no Windows needed: the task and the script calls are faked)

Checks: autostart on and no task registers it; a task already there or a hand-made opt-out is left alone; a task whose
action is not the current runner (made before `//B`, or for a moved folder) is registered again, an unreadable one is
not; autostart off removes it without opting out; off Windows nothing runs; the script knows `remove` and the opt-out
marker and gives the task the same arguments the server expects; the uninstaller removes the task; the server wires
the switch and a start-up catch-up a minute after start.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import sys
import tempfile
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-wd-")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import windows_watchdog as ww  # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(detail) + "]") if detail and not cond else ""))
    if not cond:
        _fails.append(name)


RUNS, STATE = [], {"installed": False, "args": None}
real_task_arguments = ww.task_arguments


def _fake_run(action):
    RUNS.append(action)
    STATE["installed"] = action == "install"
    STATE["args"] = ww.expected_arguments() if action == "install" else None
    return True


ww._run = _fake_run
ww.installed = lambda: STATE["installed"]
ww.task_arguments = lambda: STATE["args"]
real_os_name = ww.os.name


class _Os:
    name = "nt"

    def __getattr__(self, k):
        return getattr(os, k)


ww.os = _Os()
check("autostart on, no task: registered", ww.sync(True) == "installed" and RUNS == ["install"], RUNS)
RUNS.clear()
check("task already there: left alone", ww.sync(True) == "kept" and RUNS == [])
runner = str(ROOT / "javis-watchdog.vbs")
STATE["args"] = f'//nologo "{runner}"'
check("task made before //B: registered again", ww.sync(True) == "repaired" and RUNS == ["install"], RUNS)
RUNS.clear()
STATE["args"] = '//B //nologo "C:\\Users\\someone\\OldJavis\\javis-watchdog.vbs"'
check("task pointing at another folder: registered again", ww.sync(True) == "repaired" and RUNS == ["install"], RUNS)
RUNS.clear()
STATE["args"] = ww.expected_arguments().upper().replace(" ", "  ")
check("same action in other case or spacing: left alone", ww.sync(True) == "kept" and RUNS == [])
STATE["args"] = None
check("task arguments unreadable: left alone, never re-registered on every start", ww.sync(True) == "kept" and RUNS == [])
STATE["args"] = ww.expected_arguments()
check("expected arguments run the runner in batch mode (no error box when it is missing)",
      ww.expected_arguments().startswith("//B //nologo ") and ww.expected_arguments().endswith('javis-watchdog.vbs"'))
check("XML arguments decode from UTF-16 and unescape",
      ww._decode('<Arguments>//B &quot;x&quot;</Arguments>'.encode("utf-16")).find("&quot;x&quot;") > 0)
check("autostart off: removed, not opted out", ww.sync(False) == "removed" and RUNS == ["remove"] and not ww.opted_out())
RUNS.clear()
(Path(os.environ["JAVIS_STATE_DIR"]) / ww.OFF_MARKER).write_text("x")
check("removed by hand: never registered again", ww.opted_out() and ww.sync(True) == "kept" and RUNS == [])
ww.os = os
check("off Windows nothing runs", ww.sync(True) == "skipped" and ww.sync(False) == "skipped" and RUNS == [])
ww.task_arguments = real_task_arguments
check("off Windows the task query is not attempted", os.name == "nt" or ww.task_arguments() is None)

ps1 = (ROOT / "javis-watchdog.ps1").read_text(encoding="utf-8")
check("script: uninstall leaves the opt-out marker, install clears it, remove does neither",
      '$OffMarker = Join-Path $StateDir "watchdog-off"' in ps1 and '"remove" {' in ps1
      and "Set-Content -Path $OffMarker" in ps1 and "Remove-Item $OffMarker" in ps1)
check("script stays plain ASCII", all(b < 128 for b in (ROOT / "javis-watchdog.ps1").read_bytes()))
check("script registers the task with the arguments the server expects",
      '-Argument "//B //nologo `"$RunnerVbs`""' in ps1)
iss = (ROOT / "packaging" / "windows" / "javis-setup.iss").read_text(encoding="utf-8")
uninstall = iss[iss.index("procedure CurUninstallStepChanged"):]
check("the uninstaller removes the watchdog task", f'/Delete /TN "{ww.TASK_NAME}" /F' in uninstall)
main_src = (SERVER / "main.py").read_text(encoding="utf-8")
check("the autostart switch syncs the watchdog", "target=windows_watchdog.sync, args=(enabled,)" in main_src)
check("a start-up catch-up a minute after start, only with autostart on",
      "async def _windows_watchdog_catch_up" in main_src and "await asyncio.sleep(60)" in main_src
      and "windows_watchdog.sync, True" in main_src)
check(".gitignore keeps the marker out of git", "server/watchdog-off" in (ROOT / ".gitignore").read_text(encoding="utf-8"))
check("no em dash in this file", chr(0x2014) not in open(__file__, encoding="utf-8").read())

if _fails:
    print(f"\n{len(_fails)} FAIL")
    sys.exit(1)
print("\nPASS")
