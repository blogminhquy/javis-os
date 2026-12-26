"""QR sign-in for a catalog connector that declares its own sign-in command (`auth.login`), so a Store pack can add a
QR-linked account the way personal Zalo works, without a core module per service.

Zalo keeps its own path (`zalo_login.py`): its connector has no `auth.login`, and its duplicate check reads the CLI's
own files. Everything else with `auth.type: qr` goes through here.

The connector contract (checked by `packs._check_qr_login` when it comes from a pack):

    "transport": "stdio", "command": "npx", "isolate_home": true,
    "auth": {"type": "qr", "login": {"args": [...], "timeout_s": 300}, "warnings": ["...", ...]}

`login.args` runs with the connector's own `command`, in a fresh HOME that becomes the connection's `home_dir` (the
MCP later runs in that same HOME, so the session it saved is the one it reads). The process prints JSON lines:

    {"event": "qr", "text": "<payload>"} or {"event": "qr", "dataUrl": "data:image/png;base64,..."}
    {"event": "scanned"}                                   optional: the phone scanned, syncing
    {"event": "login", "id": "<account id>", "name": "<display name>"}
    {"event": "error", "message": "..."}

"Reconnect" on a saved connection (issue #2711) runs the same command with that connection as its target. The scan
fills a fresh HOME as always, and only once it reports the connection's own account does the connection switch to that
folder; until then, and after any failure, cancel or another account, its old session is not touched. `id` must
therefore name the ACCOUNT, not the linked device: it has to be the same every time that account signs in.

Anything else on stdout is ignored. A QR given as text is drawn here with segno, so the helper needs no image library.
"""
from __future__ import annotations

import base64
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid

import localefmt
import mcp_catalog
import mcp_store
import winproc
from config import STATE_DIR

DEFAULT_TIMEOUT_S = 300   # first run includes the package download, so longer than Zalo's 180
MIN_TIMEOUT_S, MAX_TIMEOUT_S = 60, 600
SESSION_TTL_S = 900
RETIRE_WAIT_S = 5         # how long a stopped connector gets to exit before its old session folder is moved away
_sessions: dict = {}      # sid -> {state, qr, label, target, conn_id, error, proc, home, connector_id, ts}
# Every change of a sign-in's state goes through this lock, so a cancel or the timeout can never land in the middle of
# a finish: the session folder would be removed while a connection had just been pointed at it.
_lock = threading.RLock()
_OPEN = ("starting", "qr", "scanned")


def _advance(sess, **changes) -> bool:
    """Update a sign-in that is not over yet. False (nothing changed) once it is done, failed or cancelled."""
    with _lock:
        if sess.get("state") not in _OPEN:
            return False
        sess.update(changes)
        return True


def login_spec(con) -> dict:
    """The connector's `auth.login` when it is usable, else {}."""
    auth = (con or {}).get("auth") or {}
    spec = auth.get("login") if str(auth.get("type") or "") == "qr" else None
    if not isinstance(spec, dict):
        return {}
    args = spec.get("args")
    if not isinstance(args, list) or not args or not all(isinstance(a, str) and a for a in args):
        return {}
    return spec


def _timeout(spec) -> int:
    try:
        t = int(spec.get("timeout_s") or DEFAULT_TIMEOUT_S)
    except (TypeError, ValueError, OverflowError):   # OverflowError: a JSON 1e999 reads as infinity
        t = DEFAULT_TIMEOUT_S
    return max(MIN_TIMEOUT_S, min(MAX_TIMEOUT_S, t))


def _argv(con, spec):
    """Command line for the sign-in: the connector's own command, resolved on PATH, with `login.args`."""
    cmd = str(con.get("command") or "").strip()
    exe = shutil.which(cmd) if cmd else None
    if not exe:
        return None
    argv = [exe] + list(spec["args"])
    if exe.lower().endswith((".cmd", ".bat")):
        argv = ["cmd.exe", "/c"] + argv
    return argv


def qr_png(text: str) -> str:
    """A QR payload as a PNG data URL, or "" if segno is missing or the text is not encodable."""
    try:
        import segno
        buf = io.BytesIO()
        segno.make(text, error="l", micro=False).save(buf, kind="png", scale=6, border=2)
        return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:  # noqa: BLE001 - no picture is better than a crashed sign-in
        return ""


# A picture the helper drew itself. Anything else is refused: the value lands in an <img src="..."> on the dashboard.
_DATA_URL = re.compile(r"^data:image/(png|jpeg|gif|webp);base64,[A-Za-z0-9+/=]{1,400000}$")


def _qr_of(obj) -> str:
    for k in ("dataUrl", "data_url"):
        v = obj.get(k)
        if isinstance(v, str) and _DATA_URL.match(v):
            return v
    text = obj.get("text") or obj.get("qr")
    return qr_png(text) if isinstance(text, str) and text else ""


def _same_account(connector_id: str, account_id: str):
    """A saved connection of this connector already signed in as `account_id`, or None."""
    if not account_id:
        return None
    try:
        conns = mcp_store.resolved(enabled_only=False)
    except Exception:  # noqa: BLE001 - unsure means do not block a sign-in
        return None
    for c in conns:
        if c.get("connector_id") == connector_id and str((c.get("config") or {}).get("account_id") or "") == account_id:
            return c
    return None


def _connection(connector_id: str, conn_id: str):
    """The saved connection `conn_id` of this connector as `mcp_store.resolved` gives it, or None."""
    try:
        return next((c for c in mcp_store.resolved(enabled_only=False)
                     if c.get("id") == conn_id and c.get("connector_id") == connector_id), None)
    except Exception:  # noqa: BLE001
        return None


def _retire_home(conn: dict, new_home: str) -> None:
    """Put the folder of the replaced session into the 30-day trash, once the connector running in it has stopped."""
    old = str(((conn.get("env") or {}).get("HOME")) or ((conn.get("config") or {}).get("home_dir")) or "")
    if not old or os.path.realpath(old) == os.path.realpath(new_home):
        return
    try:
        import mcp_client
        import purge
        end = time.time() + 600       # a first package download can take minutes
        while time.time() < end and (mcp_client.pool.dang_ban_theo_key(conn["id"])
                                     or mcp_client.pool.is_starting_key(conn["id"])):
            time.sleep(1)       # a call in flight, or a slow first start, still uses the old folder (`restart_after_sign_in`)
        time.sleep(RETIRE_WAIT_S)
        purge.trash_home(conn, old)
    except Exception as e:  # noqa: BLE001 - a leftover folder is no reason to fail a sign-in that worked
        print(f"[qr_login] old session folder of {conn['id']}: {type(e).__name__}: {e}", file=sys.stderr)


def _renew(sess, account: str) -> None:
    """Finish a "Reconnect": the saved connection keeps its id, name, permissions and everything attached to it, and
    only its session folder is switched to the one this scan filled.

    A switch instead of a copy, unlike Zalo: the files are the connector's own, so mixing the new session with what is
    left of the old one could corrupt both. The switch is one write, so the connection has the old session or the new
    one, never half of each."""
    conn = _connection(sess["connector_id"], sess["target"])
    if conn is None:
        sess.update(state="error", error=localefmt.chu(
            "Kết nối cần đăng nhập lại không còn nữa (vừa bị xoá?). Mở trang Ứng dụng rồi thử lại.",
            "The connection to sign in again is gone (just deleted?). Open the Apps page and try again."))
        return
    name = str(conn.get("label") or sess["connector_id"])
    config = dict(conn.get("config") or {})
    had = str(config.get("account_id") or "")
    if had and account != had:
        sess.update(state="error", wrong_account=True, error=localefmt.chu(
            f"Tài khoản vừa quét không phải tài khoản của kết nối \"{name}\", nên Javis không đổi gì. Quét lại bằng "
            "đúng tài khoản đó. Muốn nối tài khoản khác thì thêm kết nối mới.",
            f"The account you scanned is not the account of the connection \"{name}\", so Javis changed nothing. Scan "
            "again with that account. To connect another account, add a new connection.") if account else localefmt.chu(
            f"Không xác nhận được tài khoản vừa quét có phải của kết nối \"{name}\" không, nên Javis không đổi gì. "
            "Bấm thử lại.",
            f"Javis could not confirm that the account you scanned belongs to the connection \"{name}\", so it changed "
            "nothing. Press try again."))
        return
    config.update(home_dir=sess["home"], account_id=account)
    if not mcp_store.update_connection(conn["id"], {"config": config}):
        sess.update(state="error", error=localefmt.chu("Đăng nhập được nhưng không lưu được vào kết nối, bấm thử lại.",
                                                       "Signed in, but the connection could not be saved, press try "
                                                       "again."))
        return
    sess.update(state="done", label=name[:60], conn_id=conn["id"], renewed=True)
    try:
        import connect_health
        connect_health.restart_after_sign_in(conn["id"])
    except Exception as e:  # noqa: BLE001
        print(f"[qr_login] restart {conn['id']}: {type(e).__name__}: {e}", file=sys.stderr)
    threading.Thread(target=_retire_home, args=(conn, sess["home"]), daemon=True).start()


def _finish_ok(sess, obj):
    with _lock:
        if sess.get("state") in _OPEN:
            _finish(sess, obj)


def _finish(sess, obj):
    account = str(obj.get("id") or "").strip()[:80]
    dup = _same_account(sess["connector_id"], account)
    if sess.get("target") and (dup is None or dup.get("id") == sess["target"]):
        _renew(sess, account)
        return
    if dup:
        name = str(dup.get("label") or account)
        sess.update(state="error", duplicate=True, error=localefmt.chu(
            f"Tài khoản vừa quét đã kết nối sẵn ở \"{name}\", nên Javis không thêm lần nữa. Nếu kết nối đó đã bị "
            "đăng xuất (không còn chạy), bấm Kết nối lại trên thẻ của nó ở trang Ứng dụng.",
            f"The account you scanned is already connected as \"{name}\", so Javis did not add it again. If that "
            "connection was logged out (it no longer works), press Reconnect on its card on the Apps page."))
        return
    label = str(obj.get("name") or account or sess["label"] or sess["connector_id"]).strip()[:60]
    if sess["label"]:
        label = sess["label"][:60]
    cid, err = mcp_store.add_connection(sess["connector_id"], {
        "label": label,
        "config": {"home_dir": sess["home"], "account_id": account},
    })
    if err:
        sess.update(state="error", error=localefmt.chu(f"Đăng nhập được nhưng không lưu được kết nối: {err}",
                                                       f"Signed in, but the connection could not be saved: {err}"))
        return
    sess.update(state="done", label=label, conn_id=cid)
    try:
        import mcp_hub
        mcp_hub.invalidate_cache()
    except Exception:  # noqa: BLE001
        pass


def _reader(sid):
    sess = _sessions.get(sid)
    if not sess:
        return
    proc = sess["proc"]
    try:
        for raw in iter(proc.stdout.readline, ""):
            if sess.get("state") in ("done", "error"):
                break
            raw = (raw or "").strip()
            if not raw.startswith("{"):
                continue   # npx progress and other noise
            try:
                obj = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if not isinstance(obj, dict):
                continue
            ev = str(obj.get("event") or "").lower()
            if ev == "qr":
                qr = _qr_of(obj)
                if qr:
                    _advance(sess, state="qr", qr=qr)
            elif ev == "scanned":
                _advance(sess, state="scanned", qr="")
            elif ev == "login":
                _finish_ok(sess, obj)
                break
            elif ev == "error":
                _advance(sess, state="error", error=str(obj.get("message") or "")[:500]
                         or localefmt.chu("Đăng nhập thất bại", "Sign-in failed"))
                break
    except Exception as e:  # noqa: BLE001
        _advance(sess, state="error", error=f"{type(e).__name__}: {e}")
    finally:
        try:
            rc = proc.wait(timeout=15)
        except Exception:  # noqa: BLE001
            cancel(sid, keep=True)
            rc = None
        if sess.get("state") not in ("done", "error"):
            tail = ""
            try:
                tail = (proc.stderr.read() or "")[-300:].strip()
            except Exception:  # noqa: BLE001
                pass
            _advance(sess, state="error", error=localefmt.chu("Đăng nhập chưa xong", "Sign-in did not complete")
                     + (f" (exit {rc})" if rc else "") + (f": {tail}" if tail else ""))
        if sess.get("state") != "done":
            # A half-linked or duplicate session folder holds credentials nobody would ever use or close.
            shutil.rmtree(sess["home"], ignore_errors=True)


def _watchdog(sid, seconds):
    time.sleep(seconds)
    sess = _sessions.get(sid)
    if sess and _advance(sess, state="error", error=localefmt.chu("Hết giờ đăng nhập, bấm thử lại",
                                                                  "The sign-in timed out, press try again")):
        cancel(sid, keep=True)


def _sweep():
    now = time.time()
    for sid in [k for k, v in list(_sessions.items()) if now - v["ts"] > SESSION_TTL_S]:
        cancel(sid)
        _sessions.pop(sid, None)


def start(connector_id: str, label: str | None = None, conn_id: str = "") -> dict:
    """Start one QR sign-in. {ok, sid} or {ok: False, error}.

    `conn_id`: the saved connection of this connector to sign in again ("Reconnect" on its card) instead of adding one."""
    _sweep()
    conn_id = (conn_id or "").strip()
    if conn_id and _connection(connector_id, conn_id) is None:
        return {"ok": False, "error": localefmt.chu("Không tìm thấy kết nối này", "This connection was not found")}
    con = mcp_catalog.get(connector_id)
    spec = login_spec(con)
    if not con or not spec:
        return {"ok": False, "error": localefmt.chu("Kết nối này không đăng nhập bằng QR",
                                                    "This connector does not sign in by QR code")}
    pack = str(con.get("_pack") or "")
    if pack:
        # The sign-in runs the pack's command, so the pack must have gone through the installer's consent screen
        # (a ledger row), even when it ships no Python of its own, and its code must still be what was agreed to.
        try:
            import packs
            consented = packs.da_dong_y_ma(pack)
            allowed, why = packs.code_allowed(pack) if consented else (False, "")
        except Exception as e:  # noqa: BLE001
            consented, allowed, why = True, False, str(e)
        if not consented:
            return {"ok": False, "error": localefmt.chu(
                f"Gói {pack} chưa được cài qua Kho (chưa ai đồng ý cho nó chạy lệnh), nên chưa đăng nhập được.",
                f"The pack {pack} was not installed through the store (nobody agreed to let it run commands), "
                "so it cannot sign in.")}
        if not allowed:
            return {"ok": False, "error": localefmt.chu(
                f"Mã của gói {pack} đã đổi sau khi bạn đồng ý cài, hoặc không kiểm được ({why}). Cài lại gói rồi thử.",
                f"The code of the pack {pack} changed after you agreed to install it, or could not be checked "
                f"({why}). Reinstall the pack and try again.")}
    argv = _argv(con, spec)
    if not argv:
        return {"ok": False, "error": localefmt.chu(
            "Cần cài Node.js 20+ (lệnh npx) trên máy chạy Javis, tải tại nodejs.org",
            "Node.js 20+ (the npx command) must be installed on the machine running Javis, from nodejs.org")}
    sid = uuid.uuid4().hex[:10]
    # A reconnect names the folder after the connection id. `config.home_dir` points at it, and `purge` sweeps other
    # folders by connector and slug, so a slug here could match a sibling's.
    slug = conn_id or mcp_store._slugify(label or connector_id)
    home = str(STATE_DIR / "connector-home" / f"{connector_id}-{slug}-{sid[:6]}")
    os.makedirs(home, exist_ok=True)
    env = dict(os.environ)
    env["HOME"] = home
    env["USERPROFILE"] = home
    timeout_s = _timeout(spec)
    try:
        # No console window on Windows. Elsewhere its own process group, so `winproc.kill_tree` takes npx AND the
        # node helper under it: without it a cancel only killed npx, the helper kept the pipe open, could still
        # finish linking the device into a folder being deleted, and every retry left one more running.
        proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
                                text=True, encoding="utf-8", errors="replace", env=env,
                                creationflags=winproc.no_window(), start_new_session=os.name != "nt")
    except OSError as e:
        shutil.rmtree(home, ignore_errors=True)
        return {"ok": False, "error": localefmt.chu(f"Không chạy được lệnh đăng nhập: {e}",
                                                    f"Could not run the sign-in command: {e}")}
    with _lock:
        _sessions[sid] = {"state": "starting", "qr": "", "label": (label or "").strip(), "target": conn_id,
                          "conn_id": "", "error": "", "proc": proc, "home": home, "connector_id": connector_id, "ts": time.time()}
    threading.Thread(target=_reader, args=(sid,), daemon=True).start()
    threading.Thread(target=_watchdog, args=(sid, timeout_s), daemon=True).start()
    return {"ok": True, "sid": sid}


def status(sid: str) -> dict:
    sess = _sessions.get(sid)
    if not sess:
        return {"state": "error", "error": localefmt.chu("Phiên đăng nhập không còn (hết hạn?)",
                                                       "The sign-in session is gone (expired?)")}
    return {"state": sess["state"], "qr": sess.get("qr", ""), "label": sess.get("label", ""),
            "conn_id": sess.get("conn_id", ""), "error": sess.get("error", ""),
            "renewed": bool(sess.get("renewed"))}


def cancel(sid: str, keep: bool = False) -> dict:
    sess = _sessions.get(sid)
    if not sess:
        return {"ok": True}
    if not keep:
        _advance(sess, state="error", error=localefmt.chu("Đã huỷ", "Cancelled"))
    try:
        if sess["proc"].poll() is None:
            # The whole tree: on Windows npx runs under `cmd.exe /c`, and the node grandchild would keep the session
            # folder locked.
            if not winproc.kill_tree(sess["proc"].pid):
                sess["proc"].kill()
    except Exception:  # noqa: BLE001
        pass
    return {"ok": True}
