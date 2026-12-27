"""QR sign-in declared by a Store pack connector (`auth.login`, 0.680.0, qr_login.py).

    python tests/run.py qr_login_pack      (no network; runs a small Python stand-in for the sign-in helper)

Guarded here:
1. packs: a QR connector from a pack loads only with auth.login.args, transport stdio, isolate_home and warnings.
2. public_catalog: such a connector is marked `qr_login` and carries its warnings; the pack's own English text
   replaces name, risk and warnings for an English UI; Zalo stays on its own path (`qr_login` false).
3. qr_login: the helper's QR text becomes a PNG; a login creates ONE connection whose HOME is the helper's HOME and
   remembers the account id; the same account again is refused (with how to sign in again) and its fresh session
   folder removed; an error event and a cancel end the sign-in and remove the folder; cancel kills the helper's child
   too (npx starts node under it); a data URL that is not a plain base64 image is dropped; a pack nobody consented to,
   with or without Python, cannot start a sign-in.
4. Reconnect (issue #2711): a scan for a saved connection renews THAT connection (id, label, permission, denied tools
   kept, its session folder switched, the old one put in the trash, its process restarted, its health forgotten).
   Another account, no account id, an error, a cancel and a vanished connection leave its session folder as it was.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import sys
import tempfile
import time
from pathlib import Path

STATE = tempfile.mkdtemp(prefix="javis-qr-login-")
os.environ["JAVIS_STATE_DIR"] = STATE
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import localefmt  # noqa: E402
import mcp_catalog  # noqa: E402
import mcp_store  # noqa: E402
import packs  # noqa: E402
import qr_login  # noqa: E402
from plugins_host import _digest_thu_muc  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra)[:400] + "]") if extra and not cond else ""))
    if not cond:
        fails.append(name)


# A stand-in for `javis-whatsapp login --json`: prints the protocol, writes a "session" file into its HOME.
HELPER = Path(STATE) / "fake_login.py"
HELPER.write_text(r'''
import json, os, sys, time
mode = sys.argv[1]
def emit(o):
    print(json.dumps(o), flush=True)
print("npm progress noise", flush=True)
if mode == "error":
    emit({"event": "error", "message": "phone refused"}); sys.exit(1)
if mode == "badurl":
    emit({"event": "qr", "dataUrl": 'data:image/png,"><img src=x onerror=alert(1)>'})
    time.sleep(60); sys.exit(0)
emit({"event": "qr", "text": "2@fake-qr-payload,abc,def"})
if mode == "hang":
    time.sleep(60); sys.exit(0)
if mode == "launcher":
    # like npx: the real helper is a CHILD process that keeps the pipe; this parent only waits for it
    import subprocess
    child = subprocess.Popen([sys.executable, "-c", "import os,time,sys; open(sys.argv[1],'w').write(str(os.getpid())); time.sleep(60)",
                              os.path.join(os.path.expanduser("~"), "child.pid")])
    child.wait(); sys.exit(0)
time.sleep(0.8)
emit({"event": "scanned"})
time.sleep(0.8)
open(os.path.join(os.path.expanduser("~"), "session.json"), "w").write("{}")
who = {"other": "84900000002", "noid": ""}.get(mode, "84900000001")
emit({"event": "login", "id": who, "name": "Thu Test"})
''', encoding="utf-8")


def connector(mode="ok", **over):
    con = {
        "id": "demo-qr", "name": "Demo QR", "category": "Nhắn tin", "description": "Thử", "transport": "stdio",
        "command": sys.executable, "args": [str(HELPER), "mcp"], "isolate_home": True,
        "auth": {"type": "qr", "login": {"args": [str(HELPER), mode], "timeout_s": 60}, "fields": [],
                 "warnings": ["Không chính thức.", "Có thể bị khoá số."]},
        "risk": "Rủi ro gốc",
        "i18n": {"en": {"name": "Demo QR EN", "risk": "Original risk EN", "warnings": ["Unofficial.", "May be banned."]}},
    }
    for k, v in over.items():
        if v is None:
            con.pop(k, None)
        else:
            con[k] = v
    return con


def write_pack(pid, con, consent=True, with_code=False):
    d = Path(STATE) / "packs" / pid
    (d / "connectors").mkdir(parents=True, exist_ok=True)
    (d / "javis-pack.yaml").write_text(
        f"format: javis-pack\nspec: 1\nid: {pid}\nversion: 1.0.0\n"
        f'name: {{vi: "{pid}", en: "{pid}"}}\ndescription: {{vi: "Thử"}}\n'
        f"provides:\n  connectors: [connectors/c.json]\n", encoding="utf-8")
    (d / "connectors" / "c.json").write_text(json.dumps(con), encoding="utf-8")
    if with_code:
        (d / "plugins" / "x").mkdir(parents=True, exist_ok=True)
        (d / "plugins" / "x" / "plugin.py").write_text("X = 1\n", encoding="utf-8")
    so = packs._so_cai_dat()
    if consent:
        so[pid] = {"enabled": True, "code_digest": _digest_thu_muc(d)}
    else:
        so.pop(pid, None)
    packs.LEDGER.write_text(json.dumps(so), encoding="utf-8")
    packs.invalidate()
    try:
        mcp_catalog.invalidate()
    except AttributeError:
        pass
    return d


def pack_error(pid):
    return next((p.get("error") or "" for p in packs._quet()[0] if p["id"] == pid), "")


def wait(sid, states, seconds=15):
    end = time.time() + seconds
    st = qr_login.status(sid)
    while time.time() < end and st["state"] not in states:
        time.sleep(0.1)
        st = qr_login.status(sid)
    return st


# ---- 1. pack rules ---------------------------------------------------------------------------------------------
for label, over in (("no auth.login", {"auth": {"type": "qr", "warnings": ["x"]}}),
                    ("no isolate_home", {"isolate_home": None}),
                    ("http transport", {"transport": "http"}),
                    ("no warnings", {"auth": {"type": "qr", "login": {"args": ["a"]}}})):
    write_pack("bad-qr", connector(**over))
    check(f"pack QR connector refused: {label}", mcp_catalog.get("demo-qr") is None and pack_error("bad-qr"),
          pack_error("bad-qr"))
import shutil  # noqa: E402
shutil.rmtree(Path(STATE) / "packs" / "bad-qr")

write_pack("good-qr", connector())
con = mcp_catalog.get("demo-qr")
check("pack QR connector with auth.login loads", con is not None and con.get("_pack") == "good-qr", pack_error("good-qr"))
check("it starts read-only like every pack connector", (con or {}).get("default_perm") == "readonly")

# ---- 2. what the dashboard gets ---------------------------------------------------------------------------------
ui = {c["id"]: c for c in mcp_catalog.public_catalog()}
check("dashboard: qr_login true and warnings listed", ui["demo-qr"]["qr_login"] is True
      and ui["demo-qr"]["warnings"] == ["Không chính thức.", "Có thể bị khoá số."], ui.get("demo-qr"))
check("dashboard: Zalo keeps its own QR path", ui.get("zalo", {}).get("qr_login") is False)
real_lang = localefmt.ngon_ngu_giao_dien
localefmt.ngon_ngu_giao_dien = lambda: "en"
try:
    ui_en = {c["id"]: c for c in mcp_catalog.public_catalog()}
finally:
    localefmt.ngon_ngu_giao_dien = real_lang
check("English UI: the pack's own translation replaces name, risk and warnings",
      ui_en["demo-qr"]["name"] == "Demo QR EN" and ui_en["demo-qr"]["risk"] == "Original risk EN"
      and ui_en["demo-qr"]["warnings"] == ["Unofficial.", "May be banned."], ui_en.get("demo-qr"))
check("Vietnamese UI keeps the original text", ui["demo-qr"]["name"] == "Demo QR")

# ---- 3. the sign-in ------------------------------------------------------------------------------------------------
png = qr_login.qr_png("2@hello")
check("a QR payload becomes a PNG data URL", png.startswith("data:image/png;base64,") and len(png) > 200)

r = qr_login.start("demo-qr", "")
check("sign-in starts", r.get("ok") is True, r)
st = wait(r["sid"], ("qr", "scanned", "done", "error"))
check("the helper's QR text is shown as a PNG", st["state"] in ("qr", "scanned", "done")
      and (st["state"] != "qr" or st["qr"].startswith("data:image/png")), st)
st = wait(r["sid"], ("done", "error"))
check("login creates the connection", st["state"] == "done" and st["conn_id"], st)
conns = [c for c in mcp_store.resolved(enabled_only=False) if c["connector_id"] == "demo-qr"]
check("exactly one connection", len(conns) == 1, conns)
home = ((conns[0].get("config") or {}).get("home_dir") if conns else "") or ""
check("connection remembers the account id", conns and conns[0]["config"].get("account_id") == "84900000001")
check("the MCP runs in the HOME the helper signed in to", conns and conns[0]["env"].get("HOME") == home
      and (Path(home) / "session.json").is_file(), conns and conns[0]["env"])
check("label falls back to the name the helper reported", conns and conns[0]["label"] == "Thu Test")

r2 = qr_login.start("demo-qr", "again")
st2 = wait(r2["sid"], ("done", "error"))
time.sleep(0.5)
check("the same account again is refused, saying how to sign in again", st2["state"] == "error"
      and ("Ứng dụng" in st2["error"] or "Apps" in st2["error"])   # 2026-12-14: the page is named Apps
      and len([c for c in mcp_store.resolved(enabled_only=False) if c["connector_id"] == "demo-qr"]) == 1, st2)
dup_homes = [p for p in (Path(STATE) / "connector-home").iterdir() if "again" in p.name]
check("the duplicate's fresh session folder is removed", not dup_homes, dup_homes)

# ---- 4. Reconnect: the same connection, a new session ---------------------------------------------------------------
import connect_health  # noqa: E402
import mcp_client  # noqa: E402
qr_login.RETIRE_WAIT_S = 0
cid = conns[0]["id"]
mcp_store.update_connection(cid, {"label": "My shop", "perm": "full", "deny_tools": ["demo_delete"]})
connect_health._state[cid] = {"ok": False, "kind": "auth"}
restarted = []
mcp_client.pool.invalidate = lambda key, **kw: restarted.append((key, kw))


def saved():
    c = next((c for c in mcp_store.resolved(enabled_only=False) if c["id"] == cid), {})
    return {k: v for k, v in c.items() if k != "connector"}   # `connector` is the pack's card, rewritten below per mode


def rescan(mode, conn_id=cid):
    write_pack("good-qr", connector(mode=mode))
    r = qr_login.start("demo-qr", "", conn_id)
    st = wait(r["sid"], ("done", "error")) if r.get("ok") else r
    proc = (qr_login._sessions.get(r.get("sid")) or {}).get("proc")
    if proc:
        proc.wait(10)
    time.sleep(0.5)
    return st


def homes():
    return {p.name for p in (Path(STATE) / "connector-home").iterdir()}


before, folders = saved(), homes()
for mode, why in (("other", "another account"), ("noid", "an account it cannot confirm"), ("error", "a failed sign-in")):
    st = rescan(mode)
    check(f"Reconnect, {why}: refused with a reason", st["state"] == "error" and st["error"], st)
    check(f"Reconnect, {why}: the connection and its session are untouched, the scan's folder is gone",
          saved() == before and (Path(home) / "session.json").is_file() and homes() == folders and not restarted,
          (homes(), restarted))
check("another account: the message names the connection", "My shop" in rescan("other")["error"])

write_pack("good-qr", connector(mode="hang"))
r9 = qr_login.start("demo-qr", "", cid)
wait(r9["sid"], ("qr",))
qr_login.cancel(r9["sid"])
time.sleep(1.0)
check("Reconnect cancelled: the old session stays, the scan's folder is gone",
      saved() == before and (Path(home) / "session.json").is_file() and homes() == folders, homes())
late = {"state": "error", "error": "Cancelled", "target": cid, "connector_id": "demo-qr", "label": "", "home": "/nowhere"}
qr_login._finish_ok(late, {"event": "login", "id": "84900000001"})
check("a login that arrives after the cancel changes nothing", saved() == before and late["state"] == "error", late)

st = rescan("ok")
after = saved()
new_home = after["config"]["home_dir"]
check("Reconnect, same account: the SAME connection is renewed", st["state"] == "done" and st["conn_id"] == cid
      and st["renewed"] is True and st["label"] == "My shop"
      and len([c for c in mcp_store.resolved(enabled_only=False) if c["connector_id"] == "demo-qr"]) == 1, st)
check("its label, permission, denied tools and slug are kept",
      all(after.get(k) == before.get(k) for k in ("label", "perm", "deny_tools", "slug", "enabled", "is_default")), after)
check("it runs on the new session", new_home != home and after["env"].get("HOME") == new_home
      and (Path(new_home) / "session.json").is_file() and after["config"]["account_id"] == "84900000001", after)
check("its process restarts, never in the middle of a tool call",
      any(k == cid and kw.get("defer_if_busy") for k, kw in restarted), restarted)
check("the old health result is forgotten", cid not in connect_health._state)
trash = list((Path(STATE) / "purge-trash").glob(f"conn-{cid}__*/*/session.json"))
check("the replaced session folder went to the trash", not Path(home).exists() and len(trash) == 1, trash)
check("Reconnect on a connection that is gone: refused before any command runs",
      qr_login.start("demo-qr", "", "gone").get("ok") is False)
check("a connection of another connector is not a target", qr_login.start("demo-qr", "", "zalo-1").get("ok") is False)
check("a QR connector that stops because it is logged out offers Reconnect",
      connect_health.classify_error("process closed stdout (Not logged in)", after)[0] == "auth")

write_pack("good-qr", connector(mode="error"))
r3 = qr_login.start("demo-qr", "err")
st3 = wait(r3["sid"], ("done", "error"))
time.sleep(0.3)
check("an error event ends the sign-in with its message", st3["state"] == "error" and "phone refused" in st3["error"], st3)
check("and its session folder is removed", not [p for p in (Path(STATE) / "connector-home").iterdir() if "-err-" in p.name])

write_pack("good-qr", connector(mode="hang"))
r4 = qr_login.start("demo-qr", "hang")
wait(r4["sid"], ("qr",))
qr_login.cancel(r4["sid"])
st4 = wait(r4["sid"], ("error",), 5)
time.sleep(1.0)
check("cancel stops the helper", st4["state"] == "error" and qr_login._sessions[r4["sid"]]["proc"].poll() is not None, st4)
check("and removes its session folder", not [p for p in (Path(STATE) / "connector-home").iterdir() if "-hang-" in p.name])

if os.name != "nt":
    write_pack("good-qr", connector(mode="launcher"))
    r6 = qr_login.start("demo-qr", "launch")
    pidfile = None
    end = time.time() + 10
    while time.time() < end and not pidfile:
        found = [p / "child.pid" for p in (Path(STATE) / "connector-home").iterdir()
                 if "-launch-" in p.name and (p / "child.pid").is_file()]
        pidfile = found[0] if found else None
        time.sleep(0.1)
    child_pid = int(pidfile.read_text()) if pidfile else 0
    qr_login.cancel(r6["sid"])
    time.sleep(1.5)

    def alive(pid):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        try:   # a zombie still answers kill(0); read its state
            return Path(f"/proc/{pid}/stat").read_text().split(")")[-1].split()[0] != "Z"
        except OSError:
            return True
    check("cancel also stops the helper's CHILD (what npx starts), not only the launcher",
          child_pid and not alive(child_pid), child_pid)

write_pack("good-qr", connector(mode="badurl"))
r7 = qr_login.start("demo-qr", "bad")
time.sleep(1.5)
check("a data URL that is not a plain base64 image is ignored (it would land in <img src>)",
      qr_login.status(r7["sid"])["qr"] == "", qr_login.status(r7["sid"]))
qr_login.cancel(r7["sid"])
check("an endless timeout_s falls back to the default", qr_login._timeout({"timeout_s": float("inf")}) == qr_login.DEFAULT_TIMEOUT_S
      and qr_login._timeout({"timeout_s": 5}) == qr_login.MIN_TIMEOUT_S)

shutil.rmtree(Path(STATE) / "packs" / "good-qr")
write_pack("nocode-qr", connector(), consent=False)
r8 = qr_login.start("demo-qr", "x")
check("a pack dropped in by hand (no consent), even with no Python, cannot start a sign-in",
      r8.get("ok") is False and "nocode-qr" in r8.get("error", ""), r8)
shutil.rmtree(Path(STATE) / "packs" / "nocode-qr")
write_pack("code-qr", connector(), consent=False, with_code=True)
r5 = qr_login.start("demo-qr", "x")
check("a pack with code nobody agreed to cannot start a sign-in", r5.get("ok") is False and "code-qr" in r5.get("error", ""), r5)
check("a connector without auth.login is refused by qr_login", qr_login.start("zalo").get("ok") is False)

print()
print(f"{len(fails)} failed" if fails else "all passed")
sys.exit(1 if fails else 0)
