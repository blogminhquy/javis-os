"""A personal Zalo account whose session Zalo turned down: say so, and let the card sign it in again.

    python tests/run.py zalo_signed_out      (no network)

Field report 12/12/2026: the Test button answered "Could not connect (RuntimeError: process closed stdout ([mcp] ...
Failed to start MCP server: Not logged in. Run: javis-zalo login)). Check the key/URL or try again." javis-zalo starts
by signing in with the session saved in its folder and, when Zalo refuses it, only says "Not logged in". There is no
key or URL to check, the card's Reconnect opened a key form with no field, and scanning the same account again from
Add was turned away as "already connected". Checks:
  1. the health check and the Test button name the real cause, split by whether a session was saved at all;
  2. other connectors and other errors are classified as before;
  3. a sign-in can target a saved Zalo connection, and an unknown one is refused before any CLI starts;
  4. the pool can restart a session after the tool call it is running instead of killing that call;
  5. the card's Reconnect (and "sign in again" in its menu) opens the QR for THAT connection.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import sys
import tempfile

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-zalo-out-")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import connect_health  # noqa: E402
import localefmt  # noqa: E402
import mcp_client  # noqa: E402
import mcp_hub  # noqa: E402
import mcp_store  # noqa: E402
import zalo_login  # noqa: E402

_fails = []


def check(name, cond, them=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(them) + "]") if them and not cond else ""))
    if not cond:
        _fails.append(name)


RAW = ('RuntimeError: process đóng stdout ([mcp] Config loaded: {"maxMessagesPerPoll":20} | [mcp] Thread name cache '
       'init failed (non-fatal): Not logged in. Run: javis-zalo login | [mcp] Failed to start MCP server: Not logged '
       'in. Run: javis-zalo login)')

base = tempfile.mkdtemp(prefix="zalo-out-homes-")
saved_home, empty_home = os.path.join(base, "saved"), os.path.join(base, "empty")
os.makedirs(os.path.join(saved_home, ".zalo-agent-cli", "credentials"))
open(os.path.join(saved_home, ".zalo-agent-cli", "credentials", "cred_111.json"), "w").close()
os.makedirs(empty_home)
saved_conn = {"id": "z1", "connector_id": "zalo", "label": "Shop", "env": {"HOME": saved_home}}
empty_conn = {"id": "z2", "connector_id": "zalo", "label": "Shop 2", "config": {"home_dir": empty_home}}

# ---- 1. the cause, in words ----------------------------------------------------------------------------
kind, msg = connect_health.classify_error(RAW, saved_conn)
check("saved session turned down: a sign-in problem, so the card offers Reconnect", kind == "auth", kind)
check("saved session turned down: says Zalo signed it out and to scan again", msg == connect_health.ZALO_SIGNED_OUT, msg)
kind, msg = connect_health.classify_error(RAW, empty_conn)
check("no session in the folder: says so (folder read from config.home_dir too)",
      kind == "auth" and msg == connect_health.ZALO_NO_SESSION, (kind, msg))
for vi in (connect_health.ZALO_SIGNED_OUT, connect_health.ZALO_NO_SESSION):
    check("message has an English version", vi in connect_health._EN and connect_health._EN[vi] != vi)
    check("message never sends the owner to a key or URL", "key" not in vi.lower() and "url" not in vi.lower())
    check("no em dash or en dash", "\u2014" not in vi + connect_health._EN[vi] and "\u2013" not in vi + connect_health._EN[vi])
localefmt_lang = localefmt.chu
try:
    localefmt.chu = lambda vi, en: en
    check("shown() picks the interface language", connect_health.shown(connect_health.ZALO_SIGNED_OUT)
          == connect_health._EN[connect_health.ZALO_SIGNED_OUT])
finally:
    localefmt.chu = localefmt_lang

# ---- 2. nothing else changes ---------------------------------------------------------------------------
kind, _ = connect_health.classify_error(RAW, {"id": "g", "connector_id": "github"})
check("the same words from another connector are not read as Zalo", kind != "auth" or _ != connect_health.ZALO_SIGNED_OUT)
check("another Zalo error keeps its own class", connect_health.classify_error("ConnectError: timed out", saved_conn)[0]
      == "net")


async def _test_button():
    real_resolved, real_list = mcp_store.resolved, mcp_client.pool.list_tools

    async def fail(spec, fresh=False):
        raise RuntimeError(RAW[len("RuntimeError: "):])
    mcp_store.resolved = lambda enabled_only=True: [dict(saved_conn, transport="stdio", command="npx",
                                                         args=["-y", "javis-zalo", "mcp", "start"], headers={})]
    mcp_client.pool.list_tools = fail
    try:
        return await mcp_hub.validate_connection("z1")
    finally:
        mcp_store.resolved, mcp_client.pool.list_tools = real_resolved, real_list

res = asyncio.run(_test_button())
check("Test button: names the sign-out instead of 'check the key/URL'",
      not res["ok"] and res["error"] == connect_health.shown(connect_health.ZALO_SIGNED_OUT), res)

# ---- 3. a sign-in for a saved connection ---------------------------------------------------------------
real_resolved = mcp_store.resolved
mcp_store.resolved = lambda enabled_only=True: [saved_conn]
try:
    r = zalo_login.start(conn_id="nope")
    check("unknown connection: refused before any CLI starts", not r.get("ok") and not zalo_login._sessions, r)
    check("the connection is looked up among Zalo ones only", zalo_login._connection("z1") == saved_conn
          and zalo_login._connection("g") is None)
finally:
    mcp_store.resolved = real_resolved
src = open(os.path.join(SERVER, "main.py"), encoding="utf-8").read()
check("the start endpoint passes the connection on", 'conn_id=(data.get("conn_id") or "").strip() or None' in src)

# ---- 4. restart after the running call -----------------------------------------------------------------
pool = mcp_client.SessionPool()


class Obj:
    async def close(self):
        pass

pool._sessions["busy"] = {"obj": Obj(), "hash": 1, "last": 0, "ban": 1}
pool.invalidate("busy", defer_if_starting=True, defer_if_busy=True)
check("a session mid tool call is only marked, not killed", "busy" in pool._sessions and pool._sessions["busy"]["stale"])
pool._sessions["idle"] = {"obj": Obj(), "hash": 1, "last": 0}
pool.invalidate("idle", defer_if_starting=True, defer_if_busy=True)
check("an idle session is closed at once", "idle" not in pool._sessions)
pool._sessions["busy2"] = {"obj": Obj(), "hash": 1, "last": 0, "ban": 1}
pool.invalidate("busy2")
check("without the flag invalidate behaves as before", "busy2" not in pool._sessions)

# The renewal and the status poll both refresh the hub afterwards (`invalidate_cache`). A stale session is not "the
# same spec" any more, so the hub used to close it there, mid call, undoing the deferral above.
real_pool, closed = mcp_client.pool, []
saved_store = (mcp_store.list_connections, mcp_store.resolved)
mcp_client.pool = hub_pool = mcp_client.SessionPool()
hub_pool._close_later = lambda obj: closed.append(obj)
mcp_store.list_connections = lambda *a, **k: [{"id": "z1"}, {"id": "z2"}]
mcp_store.resolved = lambda *a, **k: []
try:
    hub_pool._sessions["z1"] = {"obj": Obj(), "hash": 1, "last": 0, "ban": 1, "stale": True}
    hub_pool._sessions["z2"] = {"obj": Obj(), "hash": 1, "last": 0}
    mcp_hub.invalidate_cache()
    check("the hub refresh leaves a session mid tool call running (marked)",
          "z1" in hub_pool._sessions and hub_pool._sessions["z1"].get("stale") and len(closed) == 1, closed)
    check("the hub refresh still closes an idle session", "z2" not in hub_pool._sessions)
    hub_pool._sessions["z1"]["ban"] = 0
    hub_pool._sweep()
    check("the marked session closes once its call is over", "z1" not in hub_pool._sessions and len(closed) == 2)
finally:
    mcp_client.pool = real_pool
    mcp_store.list_connections, mcp_store.resolved = saved_store

# The session file is owner-only even when a crashed earlier run left a readable .tmp next to it.
if os.name == "posix":
    d = tempfile.mkdtemp(prefix="javis-zalo-tmp-")
    cred = os.path.join(d, "cred_1.json")
    with open(cred + ".tmp", "w") as f:
        f.write("old")
    os.chmod(cred + ".tmp", 0o644)
    zalo_login._write_private(cred, '{"cookie": "x"}')
    check("a leftover .tmp does not make the session file readable by others",
          (os.stat(cred).st_mode & 0o777) == 0o600 and not os.path.exists(cred + ".tmp"), oct(os.stat(cred).st_mode))

# ---- 5. the card -----------------------------------------------------------------------------------------
# 2026-12-14: the Models page moved from console.js to console-models.js and the Apps page to console-apps.js (lazy groups "models" and "apps").
js = open(os.path.join(ROOT, "dashboard", "console-apps.js"), encoding="utf-8").read()
fn = js[js.index("function reconnectAccount("):]
fn = fn[:fn.index("\n  }\n")]
check("Reconnect on any QR card (Zalo or a Store pack) opens the QR for that connection",
      'if (con && con.auth_type === "qr") {' in fn and "openQrFlow(el, con, false, c)" in fn)
qr = js[js.index("function openQrFlow("):]
qr = qr[:qr.index("\n  function ")]
check("the QR dialog sends the connection id", "{ conn_id: again.id }" in qr)
check("a renewed connection is not offered its store pack again", "if (!st.renewed) offerCompanionPack" in qr)
for lang in ("vi", "en"):
    d = json.load(open(os.path.join(ROOT, "dashboard", "i18n", f"{lang}.json"), encoding="utf-8"))
    check(f"{lang}: dialog strings exist", all(d.get(k) for k in ("cs.cn_qr_relogin_head", "cs.cn_renewed",
                                                                   "cs.cn_qr_relogin_note")))

print()
if _fails:
    print(f"{len(_fails)} FAIL")
    sys.exit(1)
print("all ok")
