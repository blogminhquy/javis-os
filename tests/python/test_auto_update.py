"""Opt-in automatic Javis update (2026-12-12). Run by hand or in CI:

    python tests/run.py auto_update

Checks the switch file and the decision on its own, then one pass through main.py with the release lookup and the
updater replaced: off by default, starts once per release, never on Docker, never while background work runs.

No network, no git, no restart. No em dash.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import tempfile
from pathlib import Path

STATE = tempfile.mkdtemp(prefix="javis-autoupd-state-")
os.environ.setdefault("JAVIS_STATE_DIR", STATE)

import auto_update  # noqa: E402
import main  # noqa: E402

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra)[:300] + "]") if extra and not cond else ""))
    if not cond:
        _fails.append(name)


# ---------- the switch file ----------
box = Path(tempfile.mkdtemp(prefix="javis-autoupd-box-"))
check("no file reads as off", auto_update.read(box) == {"enabled": False, "tried": "", "tried_at": 0})
(box / auto_update.FILE_NAME).write_bytes(b"{not json")
check("a broken file reads as off", auto_update.read(box)["enabled"] is False)
(box / auto_update.FILE_NAME).write_bytes(b'{"enabled": "yes"}')
check("only a real true turns it on", auto_update.read(box)["enabled"] is False)
check("set_enabled saves on", auto_update.set_enabled(box, True)["enabled"] and auto_update.read(box)["enabled"])
auto_update.mark_tried(box, "9.9.9")
st = auto_update.read(box)
check("mark_tried keeps the version and the switch", st["tried"] == "9.9.9" and st["enabled"] and st["tried_at"] > 0)
check("turning off keeps what was tried", auto_update.set_enabled(box, False)["tried"] == "9.9.9")
check("turning on again gives that release a fresh try", auto_update.set_enabled(box, True)["tried"] == "")

# ---------- the decision ----------
on = {"enabled": True, "tried": ""}
check("off: no", auto_update.should_start({"enabled": False}, "windows", True, "2.0.0") == (False, "off"))
check("docker: no", auto_update.should_start(on, "docker", True, "2.0.0") == (False, "not_git"))
check("nothing newer: no", auto_update.should_start(on, "windows", False, "2.0.0") == (False, "no_update"))
check("no version known: no", auto_update.should_start(on, "native", True, "") == (False, "no_update"))
check("already tried this release: no",
      auto_update.should_start({"enabled": True, "tried": "2.0.0"}, "windows", True, "2.0.0") == (False, "tried"))
check("a later release after a failed one: yes",
      auto_update.should_start({"enabled": True, "tried": "2.0.0"}, "windows", True, "2.0.1") == (True, "go"))
check("background work running: wait", auto_update.should_start(on, "windows", True, "2.0.0", busy=True) == (False, "busy"))
check("on, git install, new release: yes", auto_update.should_start(on, "native", True, "2.0.0") == (True, "go"))

# ---------- one pass through main.py ----------
calls = []


async def fake_latest(cur=""):
    return "999.0.0", None


async def fake_core():
    calls.append("update")
    return {"ok": True}


main._latest_remote_version = fake_latest
main._update_core = fake_core
main._deploy_mode = lambda: "windows"
main._AUTO_BG_BUSY[0] = False
sd = main.cfgmod.STATE_DIR


def one_pass():
    return asyncio.run(main._auto_update_pass())


auto_update.set_enabled(sd, False)
check("pass: off starts nothing", one_pass() == "off" and calls == [])
auto_update.set_enabled(sd, True)
main._AUTO_BG_BUSY[0] = True
check("pass: waits while background work runs", one_pass() == "busy" and calls == [])
main._AUTO_BG_BUSY[0] = False
check("pass: on with a new release starts the update", one_pass() == "started" and calls == ["update"])
check("pass: the release is remembered as tried", auto_update.read(sd)["tried"] == "999.0.0")
check("pass: the same release is not started twice", one_pass() == "tried" and calls == ["update"])
main._deploy_mode = lambda: "docker"
auto_update.set_enabled(sd, True)
check("pass: Docker starts nothing", one_pass() == "not_git" and calls == ["update"])

# ---------- the routes ----------
from starlette.testclient import TestClient  # noqa: E402

client = TestClient(main.app, base_url="http://127.0.0.1")
r = client.post("/update/auto", data={"enabled": "1"})
check("route: Docker cannot turn it on", r.status_code in (400, 401), r.text)
main._deploy_mode = lambda: "windows"
r = client.post("/update/auto", data={"enabled": "1"})
if r.status_code == 200:
    check("route: git install turns it on", r.json() == {"ok": True, "enabled": True}, r.text)
    g = client.get("/update/auto").json()
    check("route: GET shows the switch", g["enabled"] is True and g["supported"] is True, g)
    client.post("/update/auto", data={"enabled": "0"})
    check("route: off again", client.get("/update/auto").json()["enabled"] is False)
else:
    check("route: answers behind the login gate", r.status_code == 401, r.text)

src = (ROOT / "server" / "team_members.py").read_text(encoding="utf-8")
check("team members stay out of every /update route", '"/update"' in src)

print("\n" + ("ALL OK" if not _fails else "FAILED: " + "; ".join(_fails)))
raise SystemExit(1 if _fails else 0)
