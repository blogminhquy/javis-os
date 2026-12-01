"""
Đăng nhập WhatsApp bằng QR ngay trong UI Javis (connector "whatsapp" - CLI javis-whatsapp).

Flow: POST /connect/whatsapp/start → spawn `node <cli> login --json` với HOME cô lập riêng cho
tài khoản → bắt event {"event":"qr", dataUrl} đưa lên modal → user quét bằng app WhatsApp
(Thiết bị đã liên kết) → thành công thì TỰ TẠO connection (config.home_dir trỏ home cô lập đó,
mcp_store.resolved tự set env HOME/USERPROFILE khi chạy MCP vì connector khai isolate_home).

Đây là bản song song của `zalo_login.py`, CỐ Ý tách riêng chứ không gộp: hai CLI khác nhau về
cách cài (Zalo chạy qua npx theo tarball tag, WhatsApp chạy node trên bản cài tại máy), khác
thư mục phiên, và khác vòng đời phiên QR. Gộp lại thì mỗi lần một bên đổi là bên kia gãy.

KHÔNG liên quan tới cầu nối Baileys HTTP ở cổng 7781 (projects/whatsapp-bridge): đó là
transport riêng của Sophia/Thảo, chạy số khác, không dùng chung thư mục phiên nào với CLI này.

Chỉ hỗ trợ QUÉT QR. Luồng "mã ghép theo số điện thoại" (requestPairingCode) cố ý không làm:
chủ repo chốt 2026-11-03 là thẻ này đi đúng một cách như Zalo cho đỡ rối.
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
from pathlib import Path

import mcp_store
import localefmt
import winproc
from config import STATE_DIR

_TIMEOUT = 180        # QR WhatsApp xoay vòng ~20s/lần, quá 3 phút coi như user bỏ cuộc
_SESS_TTL = 900
_sessions = {}        # sid -> {state, qr, label, conn_id, error, proc, home, ts}

_SUCCESS_EVENTS = {"login", "login_success", "success", "ready", "logged_in", "authenticated"}
_ERROR_EVENTS = {"error", "failed", "login_error"}

# Thư mục phiên CLI tạo bên trong HOME cô lập - phải trùng với hằng trong javis-whatsapp-cli.
_CLI_HOME_DIR = ".whatsapp-agent-cli"

# Biến môi trường cho phép trỏ tay khi cài CLI ở chỗ khác (vd VPS, hoặc user đổi thư mục).
_ENV_CLI = "JAVIS_WHATSAPP_CLI"

# Lệnh toàn cục do `npm i -g` của CLI tạo ra. Ưu tiên nó vì catalog KHÔNG nở `~` hay biến môi
# trường trong `args` (mcp_client dựng argv thô), nên connector phải gọi được bằng tên lệnh
# trần thay vì một đường dẫn tuyệt đối chỉ đúng trên một máy.
_CLI_BIN = "javis-whatsapp"


def cli_entry():
    """Đường dẫn tới bin/javis-whatsapp.js. Trả None nếu chưa cài ở đâu cả.

    Ưu tiên biến môi trường để máy nào cài chỗ nào cũng khai được, không ghi cứng path của
    một máy vào code dùng chung.
    """
    raw = (os.getenv(_ENV_CLI) or "").strip()
    if raw:
        p = Path(raw).expanduser()
        if p.is_file():
            return p
    home = Path.home()
    ung_vien = [
        home / "Documents" / "01-Work" / "Antigravity-Projects" / "whatsapp-agent-cli" / "bin" / "javis-whatsapp.js",
        home / "whatsapp-agent-cli" / "bin" / "javis-whatsapp.js",
        Path(STATE_DIR) / "whatsapp-agent-cli" / "bin" / "javis-whatsapp.js",
    ]
    for p in ung_vien:
        if p.is_file():
            return p
    return None


def _node_argv(extra):
    """Dựng argv chạy CLI: ưu tiên lệnh toàn cục, rơi về `node <entry>` nếu chưa cài global."""
    extra = list(extra)
    cmd = shutil.which(_CLI_BIN)
    if cmd:
        argv = [cmd] + extra
        if cmd.lower().endswith((".cmd", ".bat")):
            argv = ["cmd.exe", "/c"] + argv
        return argv, ""
    entry = cli_entry()
    if not entry:
        return None, localefmt.chu(
            f"Chưa cài CLI javis-whatsapp. Chạy `npm i -g` trong thư mục whatsapp-agent-cli, "
            f"hoặc trỏ biến {_ENV_CLI} vào bin/javis-whatsapp.js.",
            f"The javis-whatsapp CLI is not installed. Run `npm i -g` inside the whatsapp-agent-cli "
            f"folder, or point {_ENV_CLI} at bin/javis-whatsapp.js.")
    node = shutil.which("node")
    if not node:
        return None, localefmt.chu(
            "Cần cài Node.js 22+ trên máy chạy Javis - tải tại nodejs.org",
            "Node.js 22+ must be installed on the machine running Javis - download it at nodejs.org")
    return [node, str(entry)] + extra, ""


def _qr_from_event(obj, home):
    """Lấy dataUrl QR từ event: ưu tiên dataUrl > image > đọc file png."""
    for k in ("dataUrl", "data_url", "image"):
        v = obj.get(k)
        if isinstance(v, str) and v.startswith("data:image"):
            return v
    f = obj.get("file")
    if isinstance(f, str) and os.path.isfile(f):
        try:
            return "data:image/png;base64," + base64.b64encode(open(f, "rb").read()).decode("ascii")
        except OSError:
            pass
    p = os.path.join(home, _CLI_HOME_DIR, "qr.png")
    if os.path.isfile(p):
        try:
            return "data:image/png;base64," + base64.b64encode(open(p, "rb").read()).decode("ascii")
        except OSError:
            pass
    return ""


def _finish_ok(sess, obj):
    label = (obj.get("displayName") or obj.get("display_name") or obj.get("name")
             or obj.get("ownId") or obj.get("own_id") or sess["label"] or "WhatsApp")
    cid, err = mcp_store.add_connection("whatsapp", {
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


def _reader(sid):
    sess = _sessions.get(sid)
    if not sess:
        return
    proc = sess["proc"]
    got_qr = False
    try:
        for raw in iter(proc.stdout.readline, ""):
            if sess.get("state") in ("done", "error"):
                break
            raw = (raw or "").strip()
            if not raw:
                continue
            try:
                obj = json.loads(raw)
            except json.JSONDecodeError:
                continue   # log lạc ra stdout → bỏ qua
            if not isinstance(obj, dict):
                continue
            ev = str(obj.get("event") or "").lower()
            if ev == "qr":
                qr = _qr_from_event(obj, sess["home"])
                if qr:
                    got_qr = True
                    sess.update(state="qr", qr=qr)
                continue
            if ev in _SUCCESS_EVENTS or (not ev and (obj.get("ownId") or obj.get("own_id"))):
                _finish_ok(sess, obj)
                break
            if ev in _ERROR_EVENTS:
                sess.update(state="error", error=str(obj.get("message") or obj.get("error")
                                                     or localefmt.chu("Đăng nhập thất bại", "Sign-in failed")))
                break
    except Exception as e:
        if sess.get("state") not in ("done", "error"):
            sess.update(state="error", error=f"{type(e).__name__}: {e}")
    finally:
        try:
            rc = proc.wait(timeout=5)
        except Exception:
            rc = None
        # CLI thoát êm sau khi đã hiện QR mà chưa bắt được event success → coi là thành công
        if sess.get("state") not in ("done", "error"):
            if rc == 0 and got_qr:
                _finish_ok(sess, {})
            else:
                err_tail = ""
                try:
                    err_tail = (proc.stderr.read() or "")[-300:]
                except Exception:
                    pass
                sess.update(state="error",
                            error=localefmt.chu("Đăng nhập chưa hoàn tất", "Sign-in did not complete")
                            + (f" (exit {rc}): {err_tail}" if rc else ""))


def _watchdog(sid):
    time.sleep(_TIMEOUT)
    sess = _sessions.get(sid)
    if sess and sess.get("state") in ("starting", "qr"):
        sess.update(state="error", error=localefmt.chu("Mã QR hết hạn, bấm thử lại",
                                                       "The QR code expired, press try again"))
        cancel(sid, keep=True)


def _sweep():
    now = time.time()
    for sid in [k for k, v in _sessions.items() if now - v["ts"] > _SESS_TTL]:
        cancel(sid)
        _sessions.pop(sid, None)


def start(label=None):
    """Bắt đầu 1 phiên đăng nhập QR. Trả {ok, sid} hoặc {ok:False, error}."""
    _sweep()
    argv, err = _node_argv(["login", "--json"])
    if not argv:
        return {"ok": False, "error": err}
    sid = uuid.uuid4().hex[:10]
    slug = mcp_store._slugify(label or "whatsapp")
    # Kèm sid: 2 tài khoản đặt CÙNG tên gợi nhớ vẫn phải 2 home riêng, vì phiên đăng nhập của
    # CLI là toàn cục theo home dir - trùng home là tài khoản sau đè tài khoản trước.
    home = str(STATE_DIR / "connector-home" / f"whatsapp-{slug}-{sid[:6]}")
    os.makedirs(home, exist_ok=True)
    env = dict(os.environ)
    env["HOME"] = home
    env["USERPROFILE"] = home
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                stdin=subprocess.DEVNULL, text=True, encoding="utf-8",
                                errors="replace", env=env, **kwargs)
    except OSError as e:
        return {"ok": False, "error": localefmt.chu(f"Không chạy được node: {e}", f"Could not run node: {e}")}
    _sessions[sid] = {"state": "starting", "qr": "", "label": (label or "").strip(),
                      "conn_id": "", "error": "", "proc": proc, "home": home, "ts": time.time()}
    threading.Thread(target=_reader, args=(sid,), daemon=True).start()
    threading.Thread(target=_watchdog, args=(sid,), daemon=True).start()
    return {"ok": True, "sid": sid}


def status(sid):
    sess = _sessions.get(sid)
    if not sess:
        return {"state": "error", "error": localefmt.chu("Phiên đăng nhập không tồn tại (hết hạn?)",
                                                         "The sign-in session does not exist (expired?)")}
    return {"state": sess["state"], "qr": sess.get("qr", ""), "label": sess.get("label", ""),
            "conn_id": sess.get("conn_id", ""), "error": sess.get("error", "")}


def cancel(sid, keep=False):
    sess = _sessions.get(sid)
    if not sess:
        return {"ok": True}
    try:
        if sess["proc"].poll() is None:
            # Giết CẢ CÂY: node có thể đã đẻ tiến trình con, hạ mỗi cái vỏ thì cháu vẫn giữ
            # khoá trên thư mục home cô lập và lần xoá kết nối sau sẽ trượt mà không báo gì.
            if not winproc.kill_tree(sess["proc"].pid):
                sess["proc"].kill()
    except Exception:
        pass
    if not keep:
        if sess.get("state") not in ("done",):
            sess["state"] = "error"
            sess.setdefault("error", localefmt.chu("Đã huỷ", "Cancelled"))
    return {"ok": True}
