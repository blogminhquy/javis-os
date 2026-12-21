"""
Đăng nhập Zalo bằng QR ngay trong UI Javis (connector "zalo" - CLI javis-zalo).
Flow: POST /connect/zalo/start → spawn `npx -y --prefer-offline <gói> login --json` với HOME
cô lập riêng cho tài khoản → bắt event {"event":"qr", dataUrl} đưa lên modal →
user quét bằng app Zalo → thành công thì TỰ TẠO connection (config.home_dir trỏ
home cô lập đó, mcp_store.resolved tự set env HOME/USERPROFILE khi chạy MCP).
The session folder is read as well (`_watch_folder`): the QR picture and the account the CLI saves there stand in for
JSON lines that never arrive (issue #2238).

Đã verify (zalo-agent-cli 1.6.2, giữ nguyên ở javis-zalo 1.0.0): account active là TOÀN CỤC theo home dir
(thư mục phiên vẫn tên ~/.zalo-agent-cli để tài khoản đã đăng nhập không bị đăng xuất)
→ mỗi connection 1 home riêng để nhiều tài khoản Zalo chạy song song.
"""
import base64
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import uuid

import mcp_store
import localefmt
import winproc
from config import STATE_DIR

_TIMEOUT = 180        # QR Zalo sống ngắn - quá 3 phút coi như hết hạn
_SESS_TTL = 900
_POLL_S = 1.0         # how often the session folder is read for the QR picture and a saved account
_SAVED_GRACE_S = 3.0  # how long the CLI's own success line may follow the account it saved before the folder decides
_sessions = {}        # sid -> {state, qr, label, target, conn_id, error, proc, home, ts}
# Every move to "done" or "error" goes through this lock, so the stdout reader, the folder watcher, the timeout and a
# cancel never finish one sign-in twice (two connections) or remove a folder a connection was just saved with.
_lock = threading.RLock()

_SUCCESS_EVENTS = {"login", "login_success", "success", "ready", "logged_in", "authenticated"}
_ERROR_EVENTS = {"error", "failed", "login_error"}   # CLI in {"event":"login_error","message":...} khi QR hỏng
_CLI_PACKAGE = "https://git.javisos.com/javis-zalo/archive/v1.16.0.tar.gz"  # trùng zalo_cli.CLI_PACKAGE và catalog


def _sweep():
    now = time.time()
    for sid in [k for k, v in _sessions.items() if now - v["ts"] > _SESS_TTL]:
        cancel(sid)
        _sessions.pop(sid, None)


def _npx_argv():
    npx = shutil.which("npx")
    if not npx:
        return None
    argv = [npx, "-y", "--prefer-offline", _CLI_PACKAGE, "login", "--json"]
    if npx.lower().endswith((".cmd", ".bat")):
        argv = ["cmd.exe", "/c"] + argv
    return argv


def _qr_path(home):
    return os.path.join(str(home or ""), ".zalo-agent-cli", "qr.png")


def _png_data_url(path) -> str:
    """A PNG file as a data URL, or "" while it is missing, too big, not a PNG or still being written (no IEND yet)."""
    try:
        if os.path.getsize(path) > 2_000_000:
            return ""
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return ""
    if not data.startswith(b"\x89PNG\r\n\x1a\n") or b"IEND" not in data[-12:]:
        return ""
    return "data:image/png;base64," + base64.b64encode(data).decode("ascii")


def _qr_from_event(obj, home):
    """Lấy dataUrl QR từ event: ưu tiên dataUrl > image > đọc file png."""
    for k in ("dataUrl", "data_url", "image"):
        v = obj.get(k)
        if isinstance(v, str) and v.startswith("data:image"):
            return v
    f = obj.get("file")
    if isinstance(f, str) and os.path.isfile(f):
        qr = _png_data_url(f)
        if qr:
            return qr
    return _png_data_url(_qr_path(home))   # fallback: file mặc định của CLI trong home cô lập


def _registry(home) -> dict:
    """ownId -> display name from the CLI's `accounts.json` in one session folder; {} when absent or half written."""
    try:
        with open(os.path.join(str(home or ""), ".zalo-agent-cli", "accounts.json"), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    rows = data.get("accounts") if isinstance(data, dict) else data
    return {str(a["ownId"]).strip(): str(a.get("name") or "").strip()
            for a in (rows if isinstance(rows, list) else [])
            if isinstance(a, dict) and str(a.get("ownId") or "").strip()}


def account_ids(home) -> set:
    """Zalo account ids (ownId) signed in under one session folder: the CLI's `accounts.json` registry plus its
    `credentials/cred_<ownId>.json` files. Empty when the folder holds neither."""
    base = os.path.join(str(home or ""), ".zalo-agent-cli")
    ids = set(_registry(home))
    try:
        for name in os.listdir(os.path.join(base, "credentials")):
            if name.startswith("cred_") and name.endswith(".json") and len(name) > 10:
                ids.add(name[5:-5])
    except OSError:
        pass
    return ids


def conn_home(c) -> str:
    """The session folder (HOME) a saved Zalo connection runs javis-zalo with, "" when it has none."""
    c = c or {}
    return str(((c.get("env") or {}).get("HOME")) or ((c.get("config") or {}).get("home_dir")) or "")


def _same_folder(a: str, b: str) -> bool:
    return bool(a and b) and os.path.realpath(a) == os.path.realpath(b)


def _same_account(own_ids: set, home: str, skip: str = ""):
    """The saved Zalo connection already signed in as one of `own_ids`, in another folder than `home` (and `skip`),
    or None.

    Field reports 19-20/11/2026: a second Zalo connection is only safe when it is another account. Zalo keeps one live
    socket per account, so two connections of the same nick evict each other and both bots miss most messages. The
    phone that scans the QR decides the account, and nothing on the page showed it was the nick already connected."""
    if not own_ids:
        return None
    try:
        conns = mcp_store.resolved(enabled_only=False)
    except Exception:       # noqa: BLE001 - unsure means do not block a sign-in
        return None
    for c in conns:
        if c.get("connector_id") != "zalo":
            continue
        h = conn_home(c)
        if not h or _same_folder(h, home) or _same_folder(h, skip):
            continue
        if own_ids & account_ids(h):
            return c
    return None


def _connection(conn_id: str):
    """The saved Zalo connection `conn_id` as `mcp_store.resolved` gives it, or None."""
    try:
        return next((c for c in mcp_store.resolved(enabled_only=False)
                     if c.get("id") == conn_id and c.get("connector_id") == "zalo"), None)
    except Exception:       # noqa: BLE001
        return None


def _read_registry_raw(home):
    """The CLI's `accounts.json` in one folder as (rows, wrapped): its account list, and whether the file keeps it under
    an "accounts" key. ([], False) when absent or unreadable."""
    try:
        with open(os.path.join(str(home or ""), ".zalo-agent-cli", "accounts.json"), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return [], False
    if isinstance(data, dict):
        rows = data.get("accounts")
        return ([r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []), True
    return ([r for r in data if isinstance(r, dict)] if isinstance(data, list) else []), False


def _write_private(path: str, text: str) -> None:
    """Write a file only its owner can read, whole: written next to it, created owner-only from the start (the session
    cookie is never readable by others, not even for a moment), then moved over it. A failed write leaves no copy."""
    tmp = path + ".tmp"
    try:
        try:
            os.remove(tmp)           # a .tmp left by an older run would keep its own mode through O_CREAT
        except FileNotFoundError:
            pass
        fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def copy_sign_in(src_home: str, dst_home: str, own_ids: set) -> bool:
    """Put the sign-in the QR just made (in the sign-in folder `src_home`) into a connection's own folder `dst_home`,
    and make that account the active one there. Returns False when the sign-in folder holds no saved session.

    Only the session files move: the folder keeps its message history, group joins and settings, which javis-zalo
    stores next to them and which a fresh folder would lose."""
    src = os.path.join(src_home, ".zalo-agent-cli")
    dst = os.path.join(dst_home, ".zalo-agent-cli")
    ids = sorted(i for i in (set(own_ids or ()) | account_ids(src_home))
                 if os.path.isfile(os.path.join(src, "credentials", f"cred_{i}.json")))
    if not ids:
        return False
    os.makedirs(os.path.join(dst, "credentials"), exist_ok=True)
    for i in ids:
        with open(os.path.join(src, "credentials", f"cred_{i}.json"), encoding="utf-8") as f:
            _write_private(os.path.join(dst, "credentials", f"cred_{i}.json"), f.read())
    fresh, _ = _read_registry_raw(src_home)
    rows, wrapped = _read_registry_raw(dst_home)
    by_id = {str(r.get("ownId") or "").strip(): r for r in fresh}
    active = next((i for i in ids if (by_id.get(i) or {}).get("active")), ids[0])
    known = set()
    for r in rows:
        oid = str(r.get("ownId") or "").strip()
        known.add(oid)
        if oid in by_id and by_id[oid].get("name"):
            r["name"] = by_id[oid]["name"]
        r["active"] = oid == active
    for i in ids:
        if i not in known:
            row = dict(by_id.get(i) or {"ownId": i, "name": "", "proxy": None})
            row["active"] = i == active
            rows.append(row)
    _write_private(os.path.join(dst, "accounts.json"),
                   json.dumps({"accounts": rows} if wrapped else rows, ensure_ascii=False, indent=2))
    return True


def _renew(sess, conn, own_ids):
    """Finish a sign-in as a NEW SESSION of the saved connection `conn`: its id, name, brains and bots stay, only the
    Zalo session is replaced, and javis-zalo restarts on it."""
    name = str(conn.get("label") or "Zalo")
    home = conn_home(conn)
    try:
        ok = bool(home) and copy_sign_in(sess["home"], home, own_ids)
    except OSError as e:
        sess.update(state="error", error=localefmt.chu(
            f"Đăng nhập được nhưng không chép được phiên vào kết nối \"{name}\": {e}",
            f"Signed in, but the session could not be copied into the connection \"{name}\": {e}"))
        return
    if not ok:
        sess.update(state="error", error=localefmt.chu(
            "Đăng nhập được nhưng Zalo chưa lưu phiên nào, nên kết nối chưa được làm mới. Bấm thử lại.",
            "Signed in, but Zalo saved no session, so the connection was not renewed. Press try again."))
        return
    try:
        import mcp_client
        # The running javis-zalo still holds the old session in memory. One in the middle of a send is closed when
        # the send is over; the next call starts it again on the new session.
        mcp_client.pool.invalidate(conn["id"], defer_if_starting=True, defer_if_busy=True)
        import npx_cache
        npx_cache.start_reset(conn["id"])    # signed in again: start now, whatever failed before
    except Exception as e:  # noqa: BLE001
        print(f"[zalo_login] restart {conn['id']}: {type(e).__name__}: {e}", file=sys.stderr)
    try:
        import connect_health
        connect_health.forget(conn["id"])
    except Exception:       # noqa: BLE001
        pass
    # The sign-in folder only carried the session over: removed when the CLI has exited (`_reader`).
    sess.update(state="done", label=name[:60], conn_id=conn["id"], renewed=True, drop_home=True)
    try:
        import mcp_hub
        mcp_hub.invalidate_cache()
    except Exception:
        pass


def _finish_ok(sess, obj):
    own = {str(obj.get(k)).strip() for k in ("ownId", "own_id") if str(obj.get(k) or "").strip()}
    own |= account_ids(sess["home"])
    target = None
    if sess.get("target"):
        # "Reconnect" on a Zalo card: this sign-in renews that connection instead of adding one.
        target = _connection(sess["target"])
        if target is None:
            sess.update(state="error", error=localefmt.chu(
                "Kết nối Zalo cần đăng nhập lại không còn nữa (vừa bị xoá?). Mở trang Ứng dụng rồi thử lại.",
                "The Zalo connection to sign in again is gone (just deleted?). Open the Apps page and try "
                "again."))
            return
        had = account_ids(conn_home(target))
        if had and own and not (own & had):
            name = str(target.get("label") or "Zalo")
            sess.update(state="error", wrong_account=True, error=localefmt.chu(
                f"Nick vừa quét không phải nick của kết nối \"{name}\", nên Javis không đổi gì. Mở app Zalo bằng đúng "
                "nick đó rồi quét lại. Muốn nối nick khác thì dùng nút thêm kết nối Zalo.",
                f"The account you scanned is not the account of the connection \"{name}\", so Javis changed nothing. "
                "Open the Zalo app signed in as that account and scan again. To connect another account, add a new "
                "Zalo connection."))
            return
    dup = _same_account(own, sess["home"], skip=conn_home(target) if target else "")
    if dup is not None and target is None:
        # The account is already connected: scanning it again is a new sign-in of that connection (its session ran
        # out, or the phone signed it out), not a second connection. Refusing it used to leave the owner stuck: the
        # card could not show a QR, and the new scan was turned away as "already connected".
        target = dup
    elif dup is not None:
        name = str(dup.get("label") or "Zalo")
        sess.update(state="error", duplicate=True, error=localefmt.chu(
            f"Nick Zalo vừa quét đã kết nối sẵn ở \"{name}\". Hai kết nối cùng một nick sẽ giành nhau và bot lỡ tin, nên "
            f"Javis không đổi gì. Muốn đăng nhập lại nick này thì bấm Kết nối lại trên thẻ \"{name}\".",
            f"The Zalo account you scanned is already connected as \"{name}\". Two connections of one account take the "
            f"connection from each other and the bots miss messages, so Javis changed nothing. To sign this account in "
            f"again, press Reconnect on the \"{name}\" card."))
        return
    if target is not None:
        _renew(sess, target, own)
        return
    label = (obj.get("displayName") or obj.get("display_name") or obj.get("name")
             or obj.get("ownId") or obj.get("own_id") or sess["label"] or "Zalo")
    cid, err = mcp_store.add_connection("zalo", {
        "label": str(label)[:60],
        "config": {"home_dir": sess["home"]},
    })
    if err:
        sess.update(state="error", error=localefmt.chu(f"Đăng nhập được nhưng không lưu kết nối: {err}",
                                                       f"Signed in, but the connection could not be saved: {err}"))
        return
    sess.update(state="done", label=str(label)[:60], conn_id=cid)
    try:
        import mcp_hub
        mcp_hub.invalidate_cache()
    except Exception:
        pass


def _finish_once(sess, obj):
    """`_finish_ok` for a sign-in that is not over yet, at most once (the reader and the folder watcher both may)."""
    with _lock:
        if sess.get("finishing") or sess.get("state") in ("done", "error"):
            return
        sess["finishing"] = True
        _finish_ok(sess, obj)


def _fail(sess, msg):
    with _lock:
        if sess.get("state") not in ("done", "error"):
            sess.update(state="error", error=msg)


def _stderr_tail(sess) -> str:
    return str(sess.get("stderr_tail") or "")[-300:].strip()


def _drain_stderr(sess):
    """Reads the CLI's stderr while it runs: a full pipe would stall it, and the last lines explain a failure."""
    try:
        for line in iter(sess["proc"].stderr.readline, ""):
            sess["stderr_tail"] = (str(sess.get("stderr_tail") or "") + line)[-1000:]
    except Exception:  # noqa: BLE001
        pass


def _watch_folder(sid):
    """What the CLI leaves in the session folder, for when its JSON lines never reach Javis (issue #2238: the dialog
    stayed on "starting" while qr.png sat in the folder). The saved QR picture shows as soon as it is complete, and an
    account the CLI saved finishes the sign-in."""
    saved_at = 0.0
    while True:
        time.sleep(_POLL_S)
        sess = _sessions.get(sid)
        if not sess or sess.get("state") not in ("starting", "qr"):
            return
        path = _qr_path(sess["home"])
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            mtime = 0
        if mtime and mtime != sess.get("qr_mtime"):
            qr = _png_data_url(path)
            if qr:
                with _lock:
                    if sess.get("state") in ("starting", "qr"):
                        sess.update(state="qr", qr=qr, qr_mtime=mtime)
        accounts = _registry(sess["home"])
        if not accounts:
            continue
        saved_at = saved_at or time.time()
        if time.time() - saved_at < _SAVED_GRACE_S:
            continue
        own, name = next(iter(accounts.items()))
        _finish_once(sess, {"ownId": own, "displayName": name})
        # The CLI has nothing left to do. Give it a moment to exit, then stop it, which also ends the reader.
        deadline = time.time() + 10
        while sess["proc"].poll() is None and time.time() < deadline:
            time.sleep(0.2)
        cancel(sid, keep=True)
        return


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
            if "{" not in raw:
                continue
            try:
                obj = json.loads(raw[raw.index("{"):])   # npx progress or a terminal code may sit before the JSON
            except json.JSONDecodeError:
                continue   # noise npx/log thường → bỏ qua
            if not isinstance(obj, dict):
                continue
            ev = str(obj.get("event") or "").lower()
            if ev == "qr":
                qr = _qr_from_event(obj, sess["home"])
                if qr:
                    with _lock:
                        if sess.get("state") in ("starting", "qr"):
                            sess.update(state="qr", qr=qr)
                continue
            if ev in _SUCCESS_EVENTS or (not ev and (obj.get("ownId") or obj.get("own_id"))):
                _finish_once(sess, obj)
                break
            if ev in _ERROR_EVENTS:
                _fail(sess, str(obj.get("message") or obj.get("error")
                                or localefmt.chu("Đăng nhập thất bại", "Sign-in failed")))
                break
    except Exception as e:
        _fail(sess, f"{type(e).__name__}: {e}")
    finally:
        try:
            rc = proc.wait(timeout=5)
        except Exception:
            # Still running after its last line: stop the whole tree before its session folder may be removed below.
            cancel(sid, keep=True)
            try:
                proc.wait(timeout=5)
            except Exception:
                pass
            rc = None
        with _lock:
            # CLI thoát êm sau khi đã hiện QR mà chưa bắt được event success → coi là thành công
            if sess.get("state") not in ("done", "error") and rc == 0 and sess.get("qr"):
                _finish_once(sess, {})
            tail = _stderr_tail(sess)
            _fail(sess, localefmt.chu("Đăng nhập chưa hoàn tất", "Sign-in did not complete")
                  + (f" (exit {rc})" if rc else "") + (f": {tail}" if tail else ""))
        if sess.get("state") != "done" or sess.get("drop_home"):
            # A failed, cancelled, expired or duplicate sign-in leaves a session folder nobody will use; a duplicate one
            # even holds a working login of an account that is already connected. Before #2238 every try left one.
            # A sign-in that renewed a saved connection copied its session over (`_renew`): its folder is spent too.
            shutil.rmtree(sess["home"], ignore_errors=True)


def _watchdog(sid):
    time.sleep(_TIMEOUT)
    sess = _sessions.get(sid)
    if not sess or sess.get("state") not in ("starting", "qr"):
        return
    if sess.get("state") == "qr":
        msg = localefmt.chu("Mã QR hết hạn, bấm thử lại", "The QR code expired, press try again")
    else:
        mins, tail = max(1, _TIMEOUT // 60), _stderr_tail(sess)
        msg = localefmt.chu(
            f"Sau {mins} phút Zalo vẫn chưa gửi mã QR. Xem máy chạy Javis có vào được mạng không, rồi bấm thử lại.",
            f"Zalo sent no QR code within {mins} minutes. Check that the machine running Javis is online, then press "
            "try again.") + (f" ({tail})" if tail else "")
    _fail(sess, msg)
    if sess.get("state") == "error":
        cancel(sid, keep=True)


def start(label=None, conn_id=None):
    """Bắt đầu 1 phiên đăng nhập QR. Trả {ok, sid} hoặc {ok:False, error}.

    `conn_id`: a saved Zalo connection to sign in again ("Reconnect" on its card). The scan then renews that
    connection's session instead of adding a connection (`_finish_ok`).

    A sign-in still waiting for its scan is handed back instead of a new one (issue #2238: reopening the dialog, or the
    page after F5, started one more CLI and one more session folder each time, all showing different QR codes)."""
    _sweep()
    conn_id = (conn_id or "").strip()
    if conn_id and _connection(conn_id) is None:
        return {"ok": False, "error": localefmt.chu("Không tìm thấy kết nối Zalo này", "This Zalo connection was not found")}
    with _lock:
        for other_sid, other in list(_sessions.items()):
            if other.get("state") in ("starting", "qr") and other["proc"].poll() is None:
                if (label or "").strip():
                    other["label"] = label.strip()
                # The dialog opened last says what the scan is for.
                other["target"] = conn_id
                return {"ok": True, "sid": other_sid}
    argv = _npx_argv()
    if not argv:
        return {"ok": False, "error": localefmt.chu("Cần cài Node.js 20+ (lệnh npx) trên máy chạy Javis - tải tại nodejs.org",
                                                    "Node.js 20+ (the npx command) must be installed on the machine running Javis - download it at nodejs.org")}
    sid = uuid.uuid4().hex[:10]
    slug = mcp_store._slugify(label or "zalo")
    # Kèm sid: 2 tài khoản đặt CÙNG tên gợi nhớ vẫn phải 2 home riêng (account active của
    # zalo-agent-cli là toàn cục theo home - trùng home = tài khoản sau đè tài khoản trước).
    home = str(STATE_DIR / "connector-home" / f"zalo-{slug}-{sid[:6]}")
    os.makedirs(home, exist_ok=True)
    env = dict(os.environ)
    env["HOME"] = home
    env["USERPROFILE"] = home
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    else:
        # Own process group (0.680.0), so `cancel` and the QR timeout take npx AND the node CLI under it through
        # `winproc.kill_tree`. Before, only npx died and the CLI kept running with the fresh session folder.
        kwargs["start_new_session"] = True
    try:
        proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                stdin=subprocess.DEVNULL, text=True, encoding="utf-8",
                                errors="replace", env=env, **kwargs)
    except OSError as e:
        shutil.rmtree(home, ignore_errors=True)
        return {"ok": False, "error": localefmt.chu(f"Không chạy được npx: {e}", f"Could not run npx: {e}")}
    sess = {"state": "starting", "qr": "", "label": (label or "").strip(), "target": conn_id,
            "conn_id": "", "error": "", "proc": proc, "home": home, "ts": time.time()}
    with _lock:
        _sessions[sid] = sess
    for target, arg in ((_reader, sid), (_watch_folder, sid), (_watchdog, sid), (_drain_stderr, sess)):
        threading.Thread(target=target, args=(arg,), daemon=True).start()
    return {"ok": True, "sid": sid}


def status(sid):
    sess = _sessions.get(sid)
    if not sess:
        return {"state": "error", "error": localefmt.chu("Phiên đăng nhập không tồn tại (hết hạn?)",
                                                       "The sign-in session does not exist (expired?)")}
    return {"state": sess["state"], "qr": sess.get("qr", ""), "label": sess.get("label", ""),
            "conn_id": sess.get("conn_id", ""), "error": sess.get("error", ""),
            "renewed": bool(sess.get("renewed"))}


def cancel(sid, keep=False):
    sess = _sessions.get(sid)
    if not sess:
        return {"ok": True}
    if not keep:
        _fail(sess, localefmt.chu("Đã huỷ", "Cancelled"))
    try:
        if sess["proc"].poll() is None:
            # Giết CẢ CÂY, không riêng launcher. Trên Windows npx chạy qua `cmd.exe /c`, nên
            # kill() chỉ hạ cái vỏ còn tiến trình node cháu vẫn sống và vẫn giữ khoá trên thư
            # mục home cô lập - lần xoá kết nối sau đó sẽ trượt mà không báo gì.
            if not winproc.kill_tree(sess["proc"].pid):
                sess["proc"].kill()
    except Exception:
        pass
    return {"ok": True}
