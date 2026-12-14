"""Zalo QR sign-in with a CLI whose JSON lines never reach Javis (issue #2238).

    python tests/run.py zalo_qr_login      (no network; runs a small fake CLI written by this test)

Field report 09/12/2026, Docker on a VPS: the dialog stayed on "starting" for ten minutes while
`.zalo-agent-cli/qr.png` sat complete in the session folder, every reopen started one more CLI with one more folder,
and closing the dialog left the CLI running until the 3 minute timeout. Checks:
  1. the QR shows from the saved picture when stdout says nothing, never from a half written one;
  2. starting again while a sign-in waits for its scan hands back the same one (one CLI, one folder);
  3. an account the CLI saved finishes the sign-in, once, with the name the CLI saved;
  4. a cancel stops the CLI and removes its folder;
  5. no QR at all ends in an error that says so, with the CLI's last stderr line, not "the QR expired";
  6. a JSON line with noise in front of it still counts;
  7. a CLI that prints its success line AND saved its account adds one connection, not two;
  8. closing the dialog cancels the sign-in (it only did for the other QR sign-ins).
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import base64
import os
import struct
import sys
import tempfile
import time
import zlib

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-zaloqr-")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import localefmt  # noqa: E402
import mcp_hub  # noqa: E402
import mcp_store  # noqa: E402
import zalo_login  # noqa: E402
from config import STATE_DIR  # noqa: E402

_fails = []


def check(name, cond, them=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(them)[:300] + "]") if them and not cond else ""))
    if not cond:
        _fails.append(name)


def _png():
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\x00\x00")) + chunk(b"IEND", b""))


PNG = _png()
tmp = tempfile.mkdtemp(prefix="fake-cli-")
png_file = os.path.join(tmp, "qr.png")
with open(png_file, "wb") as f:
    f.write(PNG)
fake = os.path.join(tmp, "fake_cli.py")
with open(fake, "w", encoding="utf-8") as f:
    f.write(r'''
import json, os, sys, time
mode, home = os.environ["FAKE_MODE"], os.environ["HOME"]
base = os.path.join(home, ".zalo-agent-cli")
os.makedirs(base, exist_ok=True)
png = open(os.environ["FAKE_PNG"], "rb").read()

def save_qr():
    with open(os.path.join(base, "qr.png"), "wb") as f:   # written in two steps, like a file still being written
        f.write(png[:20]); f.flush(); time.sleep(1.5); f.write(png[20:])

def wait_scan():
    while not os.path.exists(os.path.join(home, "scan")):
        time.sleep(0.1)

def save_account(own, name):
    os.makedirs(os.path.join(base, "credentials"), exist_ok=True)
    open(os.path.join(base, "credentials", "cred_%s.json" % own), "w").write("{}")
    open(os.path.join(base, "accounts.json"), "w").write(json.dumps([{"ownId": own, "name": name, "active": True}]))

if mode == "silent":            # saves everything, prints nothing on stdout and never exits
    save_qr(); wait_scan(); save_account("333", "Shop C")
elif mode == "noqr":
    sys.stderr.write("Login failed: getaddrinfo ENOTFOUND id.zalo.me\n"); sys.stderr.flush()
elif mode == "noise":
    sys.stdout.write("\x1b[2K" + json.dumps({"event": "qr", "dataUrl": "data:image/png;base64,QUFB"}) + "\n")
    sys.stdout.flush()
elif mode == "both":
    save_qr(); wait_scan(); save_account("444", "Shop D")
    print(json.dumps({"event": "login_success", "ownId": "444", "name": "Shop D"}), flush=True)
    sys.exit(0)
time.sleep(120)
''')

os.environ["FAKE_PNG"] = png_file
zalo_login._npx_argv = lambda: [sys.executable, fake]
zalo_login._POLL_S = 0.2
zalo_login._SAVED_GRACE_S = 0.5
localefmt.ngon_ngu_giao_dien = lambda: "en"
mcp_hub.invalidate_cache = lambda: None
mcp_store.resolved = lambda enabled_only=True: []
saved = []
mcp_store.add_connection = lambda cid, data: (saved.append(data) or ("conn-%d" % len(saved), None))


def wait_for(pred, seconds=8.0):
    end = time.time() + seconds
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.1)
    return pred()


def homes():
    root = STATE_DIR / "connector-home"
    return sorted(p.name for p in root.iterdir()) if root.is_dir() else []


def start(mode, timeout=180):
    os.environ["FAKE_MODE"] = mode
    zalo_login._TIMEOUT = timeout
    r = zalo_login.start(label="Shop")
    assert r.get("ok"), r
    return r["sid"]


def state(sid):
    return zalo_login.status(sid)


try:
    # 1-3: silent CLI
    sid = start("silent")
    home = zalo_login._sessions[sid]["home"]
    time.sleep(1.0)
    check("a half written qr.png is not shown", state(sid)["state"] == "starting", state(sid)["state"])
    check("the QR shows from the saved picture although the CLI printed nothing",
          wait_for(lambda: state(sid)["state"] == "qr")
          and state(sid)["qr"] == "data:image/png;base64," + base64.b64encode(PNG).decode(),
          state(sid)["state"])
    again = zalo_login.start(label="Shop 2")
    check("starting again while the QR waits hands back the same sign-in", again.get("sid") == sid, again)
    check("one session folder, not one per try", len(homes()) == 1, homes())
    open(os.path.join(home, "scan"), "w").close()
    check("an account the CLI saved finishes the sign-in", wait_for(lambda: state(sid)["state"] == "done"), state(sid))
    check("one connection, named as the CLI saved it, in that folder",
          len(saved) == 1 and saved[0]["label"] == "Shop C" and saved[0]["config"]["home_dir"] == home, saved)
    proc = zalo_login._sessions[sid]["proc"]
    zalo_login.cancel(sid, keep=True)
    check("the folder of a finished sign-in is kept", wait_for(lambda: proc.poll() is not None) and os.path.isdir(home))

    # 4: cancel
    sid = start("silent")
    home = zalo_login._sessions[sid]["home"]
    check("a new sign-in after the last one finished", len(homes()) == 2 and wait_for(lambda: state(sid)["state"] == "qr"),
          homes())
    proc = zalo_login._sessions[sid]["proc"]
    zalo_login.cancel(sid)
    check("cancel stops the CLI and removes its folder",
          wait_for(lambda: proc.poll() is not None and not os.path.exists(home)), (proc.poll(), os.path.exists(home)))
    check("a cancelled sign-in reads as cancelled", state(sid)["state"] == "error" and state(sid)["error"] == "Cancelled",
          state(sid))

    # 5: no QR at all
    sid = start("noqr", timeout=2)
    home = zalo_login._sessions[sid]["home"]
    check("no QR in time: an error that says no QR came, with the CLI's own reason",
          wait_for(lambda: state(sid)["state"] == "error")
          and "no QR code" in state(sid)["error"] and "ENOTFOUND" in state(sid)["error"]
          and "expired" not in state(sid)["error"], state(sid))
    check("no QR in time: the folder is removed", wait_for(lambda: not os.path.exists(home)))

    # 6: noise before the JSON
    sid = start("noise")
    check("a JSON line with a terminal code in front still shows the QR",
          wait_for(lambda: state(sid)["state"] == "qr") and state(sid)["qr"].endswith("QUFB"), state(sid))
    zalo_login.cancel(sid)

    # 7: stdout and the folder both report the success
    del saved[:]
    sid = start("both")
    home = zalo_login._sessions[sid]["home"]
    wait_for(lambda: state(sid)["state"] == "qr")
    open(os.path.join(home, "scan"), "w").close()
    check("success line and saved account: done", wait_for(lambda: state(sid)["state"] == "done"), state(sid))
    time.sleep(1.5)
    check("success line and saved account: one connection, not two", len(saved) == 1, saved)
    # 8: the dialog stops the Zalo sign-in when it closes, as it already did for the other QR sign-ins
    # 2026-12-14: the Apps page moved to console-apps.js. It hands the cancel to the dialog through the kit (K.qrCancel);
    # the dialog, which stays in console.js, calls it when it closes.
    apps_js = (ROOT / "dashboard" / "console-apps.js").read_text(encoding="utf-8")
    console_js = (ROOT / "dashboard" / "console.js").read_text(encoding="utf-8")
    check("closing the QR dialog cancels the Zalo sign-in too",
          '\n      K.qrCancel = () => postJson(base + "/cancel", { sid: r.sid });' in apps_js
          and "set qrCancel(v) { _qrCancel = v; }" in console_js
          and "if (_qrCancel) { const stop = _qrCancel; _qrCancel = null; try { stop(); } catch (e) {} }" in console_js)
finally:
    for s in list(zalo_login._sessions):
        zalo_login.cancel(s, keep=True)

print()
if _fails:
    print(f"{len(_fails)} FAIL")
    sys.exit(1)
print("all ok")
