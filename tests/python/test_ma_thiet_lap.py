"""Verify the first-owner flow through the HTTP boundary and the private operator command."""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
from concurrent.futures import ThreadPoolExecutor
import os
import tempfile
from pathlib import Path

state = tempfile.mkdtemp(prefix="javis-setup-")
os.environ["JAVIS_STATE_DIR"] = state
os.environ["BRAINS_DIR"] = str(Path(state) / "brains")
os.environ["JAVIS_SESSIONS_DB"] = str(Path(state) / "sessions.db")
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"      # giả lập deploy public

import admin_setup  # noqa: E402
from starlette.websockets import WebSocketDisconnect  # noqa: E402
import main  # noqa: E402
import config as cfgmod  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

fails = []


def check(ten, dieu_kien, them=""):
    print(("ok   " if dieu_kien else "FAIL ") + ten + (("  [" + str(them) + "]") if not dieu_kien and them else ""))
    if not dieu_kien:
        fails.append(ten)


os.environ.pop("JAVIS_ADMIN_PASSWORD", None)
app = main.app
client = TestClient(app, client=("192.0.2.1", 50001), base_url="https://example.org")
local = TestClient(app, client=("127.0.0.1", 50002), base_url="http://localhost")
form = {"username": "quy", "password": "matkhau-dai-du", "onboarding": "1"}
route = "/auth/setup"
check("public mode without admin", cfgmod.require_login() and not cfgmod.auth_enabled())
check("no remote setup without proof", client.post(route, data=form).status_code == 403)
os.environ["JAVIS_REQUIRE_LOGIN"] = "0"
proxy = {"X-Forwarded-For": "192.0.2.1"}
check("local browser needs no code", not local.get("/auth/status").json()["activation_required"])
for peer, headers in [(client, {}), (local, proxy), (local, {"X-Forwarded-Proto": "https"})]:
    status = peer.get("/auth/status", headers=headers).json()
    check("remote always requires sign-in", status["activation_required"] and not status["authed"])
    check("remote HTTP closed", peer.get("/settings", headers=headers).status_code == 401)
    for socket in ("/ws", "/ws/graph", "/ws/terminal", "/ws/browser", "/ws/voice-live"):
        try:
            with peer.websocket_connect(socket, headers=headers):
                check("remote socket refused " + socket, False)
        except WebSocketDisconnect as exc:
            check("remote socket refused " + socket, exc.code == 1008)
    check("remote setup requires proof even on a local bind", peer.post(route, data=form, headers=headers).status_code == 403)
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"

def attempt(code):
    return client.post(route, data=dict(form, setup_token=code))

old = admin_setup.issue()
code = admin_setup.issue()
if os.name == "posix":
    check("private activation database", (Path(state) / ".admin_setup.sqlite3").stat().st_mode & 0o077 == 0)
check("9 digits", len(code) == 9 and code.isdigit())
check("code absent from status and private storage", code not in client.get("/auth/status").text and
      code.encode() not in (Path(state) / ".admin_setup.sqlite3").read_bytes())
check("rotated", attempt(old).status_code == 403)
with admin_setup.claim() as (db, _):
    db.execute("UPDATE activation SET expires=1")
check("expired", attempt(code).status_code == 403)
code = admin_setup.issue()
wrong = str((int(code) + 1) % 10**9).zfill(9)
for _ in range(5):
    check("refuse wrong code", attempt(wrong).status_code == 403)
check("locked after five failures", attempt(code).status_code == 403)
code = admin_setup.issue()
# ---- 2. Rào mật khẩu vẫn đứng (thử TRƯỚC khi tạo admin) ----
r = client.post("/auth/setup", data={"username": "quy", "password": "ngan"})
check("mật khẩu dưới 8 ký tự vẫn bị chặn", r.status_code == 400 and not cfgmod.auth_enabled(), r.text)

with ThreadPoolExecutor(max_workers=2) as pool:
    results = list(pool.map(attempt, [code, code]))
check("exactly one successful claim", sorted(x.status_code for x in results) == [200, 400])
r = next(x for x in results if x.status_code == 200)
client.cookies.update(r.cookies)
check("wizard resumes after login", client.get("/auth/status").json().get("setup_step") == 2)
check("progress is private", local.get("/auth/status").json().get("setup_step") == 0)
try:
    admin_setup.issue()
    check("no activation on an owned server", False)
except ValueError:
    check("no activation on an owned server", True)


def save(patch):
    return client.post("/settings", data={"section": "general", "data": json.dumps(patch)}).json().get("ok")


check("profile saved in progress", save({"setup_step": 3, "setup_names": {"user": "Minh", "assistant": "Javis"}}))
check("reload goes to AI", client.get("/auth/status").json()["setup_step"] == 3)
check("AI optional", save({"setup_step": 4}))
check("finish", save({"setup_done": True}))
check("finished wizard stays closed", client.get("/auth/status").json()["setup_step"] == 0)
check("profile includes names", "Minh" in client.get("/profile").json()["text"])
check("finished wizard cannot be reopened by a stale tab", save({"setup_step": 2})
      and not cfgmod.read_settings().get("setup_step"))
check("admin đã được ghi, đúng tên", cfgmod.auth_enabled() and cfgmod.read_settings()["auth"]["username"] == "quy")
check("tạo xong là có phiên đăng nhập luôn (cookie)", bool(r.cookies) or "set-cookie" in {k.lower() for k in r.headers})

# ---- 2b. Đã có admin thì không ai tạo đè ----
r = client.post("/auth/setup", data={"username": "ke-la", "password": "matkhau-ke-la"})
check("CANARY: đã có admin thì /auth/setup từ chối, không tạo đè",
      r.status_code == 400 and cfgmod.read_settings()["auth"]["username"] == "quy", r.text)

# ---- 3. Client cũ còn gửi setup_token ----
# Như máy mới: không tài khoản, chưa có chủ (từ 2026-11-22 mất mật khẩu của chủ thì form bị khoá với máy khác).
s = cfgmod.read_settings(); s.pop("auth", None); cfgmod.write_settings(s, clear_account=True); cfgmod.release_owner()
check("consumed", attempt(code).status_code == 403)
r = local.post("/auth/setup", data={"username": "cu", "password": "matkhau-client-cu", "setup_token": "gi-cung-duoc"})
check("client cũ gửi kèm setup_token vẫn tạo được, không lỗi", r.status_code == 200 and r.json().get("ok"), r.text)

# ---- 4. Remove the old plaintext token. ----
cu = Path(state) / ".setup_token"
cu.write_text("ma-cu-con-sot\n", encoding="utf-8")
cfgmod.clear_setup_token()
check("file .setup_token cũ bị dọn", not cu.exists())

_cfg = (SERVER / "config.py").read_text(encoding="utf-8")
_main = (SERVER / "main.py").read_text(encoding="utf-8")
check("không dùng lại cơ chế lưu mã cũ",
      "def check_setup_token" not in _cfg and "def get_or_create_setup_token" not in _cfg)
check("lúc khởi động không còn in SETUP TOKEN ra log", "SETUP TOKEN:" not in _main)
check("lúc khởi động dọn file mã cũ", "cfgmod.clear_setup_token()" in _main)

_html = (ROOT / "dashboard" / "index.html").read_text(encoding="utf-8")
_app = (ROOT / "dashboard" / "app.js").read_text(encoding="utf-8")
check("activation code input", 'id="wzToken"' in _html and "setup_token" in _app)
check("account inputs", 'id="wzUser"' in _html and 'id="wzPass"' in _html)
for lang in ("vi", "en"):
    d = json.loads((ROOT / "dashboard" / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))
    check(f"i18n {lang}", bool(d.get("setup.activation")))

print()
if fails:
    print(f"ĐỎ {len(fails)} mục: " + "; ".join(fails))
    raise SystemExit(1)
print("Tất cả xanh.")
