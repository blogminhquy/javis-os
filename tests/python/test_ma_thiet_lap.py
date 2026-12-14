"""Verify the first-owner flow through the HTTP boundary and the private operator command."""
from _paths import ROOT, SERVER  # noqa: E402,F401
import contextlib
import io
import json
import time
from concurrent.futures import ThreadPoolExecutor
import os
import tempfile
from pathlib import Path

state = tempfile.mkdtemp(prefix="javis-setup-")
os.environ["JAVIS_STATE_DIR"] = state
os.environ["BRAINS_DIR"] = str(Path(state) / "brains")
os.environ["JAVIS_SESSIONS_DB"] = str(Path(state) / "sessions.db")
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"      # giả lập deploy public
# Sections 1-5 test the code itself, which is opt-in since 2026-12-14 (admin_setup.code_required). Section 6 tests the
# default: a first install opens without one.
os.environ["JAVIS_REQUIRE_SETUP_CODE"] = "1"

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

# ---- 1b. The code a new server prints to its log at start (2026-12-14) ----
_log = io.StringIO()
with contextlib.redirect_stdout(_log):
    logged = admin_setup.announce()
check("start prints a code under the fixed label the help names",
      bool(logged) and f"{admin_setup.LOG_LABEL}: {logged}" in _log.getvalue(), _log.getvalue())
with admin_setup.claim() as (db, _):
    _left = db.execute("SELECT expires FROM activation").fetchone()[0] - time.time()
check("the logged code lasts a day, not 15 minutes", _left > 23 * 3600, _left)
check("a wrong code is still refused while the logged one is live",
      logged == "0" * 9 or attempt("0" * 9).status_code == 403)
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
check("no code in the log of an owned server", admin_setup.announce() is None)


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

# ---- 5. The wizard's step 1 (language, timezone, names) comes with the account form (2026-12-14) ----
s = cfgmod.read_settings()
for k in ("auth", "setup_step", "setup_done", "setup_names"):
    s.pop(k, None)
cfgmod.write_settings(s, clear_account=True); cfgmod.release_owner()
_profile = json.dumps({"ui_lang": "en", "tz": "Europe/Berlin", "names": {"user": "Lan", "assistant": "Mia"}})
r = local.post("/auth/setup", data=dict(form, profile=_profile))
s = cfgmod.read_settings()
check("account with profile created", r.status_code == 200 and r.json().get("ok"), r.text)
check("language and timezone stored with the account",
      s.get("locale", {}).get("ui_lang") == "en" and s["locale"].get("tz") == "Europe/Berlin"
      and s["locale"].get("ui_lang_nguon") == "chon", s.get("locale"))
check("names stored for the finish step", s.get("setup_names") == {"user": "Lan", "assistant": "Mia"})
check("the wizard goes on to the AI step", s.get("setup_step") == 3)
s.pop("auth", None); s.pop("setup_step", None); s.pop("setup_names", None)
cfgmod.write_settings(s, clear_account=True); cfgmod.release_owner()
r = local.post("/auth/setup", data=dict(form, profile=json.dumps({"tz": "Not/AZone", "ui_lang": "xx"})))
s = cfgmod.read_settings()
check("a bad timezone or language does not block the account and is not stored",
      r.status_code == 200 and s["locale"].get("tz") == "Europe/Berlin" and s["locale"].get("ui_lang") == "en", r.text)
check("the log code is announced at server start", "admin_setup.announce()" in _main)

# ---- 6. Default since 2026-12-14: a first install needs no code, a lost-password server stays closed ----
os.environ.pop("JAVIS_REQUIRE_SETUP_CODE", None)
s = cfgmod.read_settings()
for k in ("auth", "setup_step", "setup_done", "setup_names"):
    s.pop(k, None)
cfgmod.write_settings(s, clear_account=True); cfgmod.release_owner()
fresh = TestClient(app, client=("192.0.2.9", 50009), base_url="https://example.org")
status = fresh.get("/auth/status").json()
check("a first install asks no code from another device", status["needs_setup"] and not status["activation_required"])
check("another device is not called verified", status["this_device"] is False
      and local.get("/auth/status").json()["this_device"] is True)
_log = io.StringIO()
with contextlib.redirect_stdout(_log):
    check("no code printed to the log by default", admin_setup.announce() is None and "ACTIVATION" not in _log.getvalue())
r = fresh.post(route, data=dict(form, username="moi"))
check("the first account is made from another device without a code", r.status_code == 200 and r.json().get("ok"), r.text)
check("and only once", fresh.post(route, data=dict(form, username="ke-la")).status_code == 400
      and cfgmod.read_settings()["auth"]["username"] == "moi")
s = cfgmod.read_settings(); s.pop("auth", None); cfgmod.write_settings(s, clear_account=True)
check("lost password: the server remembers it had an owner", cfgmod.setup_locked(cfgmod.read_settings()))
r = TestClient(app, client=("192.0.2.10", 50010), base_url="https://example.org").post(route, data=dict(form, username="ke-la"))
check("lost password: another device still cannot make an account", r.status_code == 403 and not cfgmod.auth_enabled(), r.text)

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
