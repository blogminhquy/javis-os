"""Test tầng cập nhật: update_state (thuần) + endpoint /update/status + updater dry-run.
Chạy:  python tests/run.py update    (KHÔNG mạng)."""
from _paths import ROOT, SERVER  # noqa: E402,F401  - nạp server/ vào sys.path (xem tests/python/_paths.py)
import os, sys, tempfile, json
os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-update-test-")

_fails = []
def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        _fails.append(name)

import update_state as us  # noqa: E402

# --- version compare ---
check("ver_newer 0.9.79 > 0.9.78", us.ver_newer("0.9.79", "0.9.78") is True)
check("ver_newer bằng nhau - False", us.ver_newer("1.0.0", "1.0.0") is False)
check("ver_newer local ahead - False", us.ver_newer("0.9.78", "0.9.79") is False)
check("ver_tuple rác - coi như (0,0,0), không crash", us.ver_tuple("abc") == (0, 0, 0))

# --- state round-trip ---
us.write_state({"phase": "installing", "old_version": "0.9.78"})
st = us.read_state()
check("write/read state giữ phase", st.get("phase") == "installing")
check("write/read state giữ old_version", st.get("old_version") == "0.9.78")
us.write_state({"phase": "done"})
check("write_state merge (không mất field cũ)", us.read_state().get("old_version") == "0.9.78")

# --- record_boot_version ---
us.STATE_FILE.unlink(missing_ok=True)
us.record_boot_version("0.9.78")
check("boot lần đầu: last_good = current", us.read_state().get("last_good_version") == "0.9.78")
check("boot lần đầu: chưa có previous", us.read_state().get("previous_version") is None)
us.record_boot_version("0.9.79")
check("boot lên bản mới: last_good cập nhật", us.read_state().get("last_good_version") == "0.9.79")
check("boot lên bản mới: previous = bản cũ", us.read_state().get("previous_version") == "0.9.78")

# --- update_outcome ---
check("health đỏ - need_rollback", us.update_outcome(False, "0.9.79", "0.9.78", "0.9.79") == "need_rollback")
check("health xanh + đúng target - success", us.update_outcome(True, "0.9.79", "0.9.78", "0.9.79") == "success")
check("health xanh + version tiến (target rỗng) - success", us.update_outcome(True, "0.9.79", "0.9.78", None) == "success")
check("health xanh nhưng version chưa đổi - version_mismatch", us.update_outcome(True, "0.9.78", "0.9.78", "0.9.79") == "version_mismatch")

# --- update_state: phủ thêm hợp đồng hàm ---
check("ver_tuple số hợp lệ -> tuple 3 phần", us.ver_tuple("1.2.3") == (1, 2, 3))
check("ver_tuple bỏ tiền tố v", us.ver_tuple("v2.0.0") == (2, 0, 0))
# health xanh + version tiến qua old nhưng CHƯA tới target (main nhích trong lúc pull):
# vẫn coi là success - KHÔNG rollback một bản đang chạy khoẻ chỉ vì chưa phải bản mới nhất.
check("outcome: khoẻ + tiến qua old dù chưa tới target -> success",
      us.update_outcome(True, "0.9.79", "0.9.78", "0.9.80") == "success")
us.STATE_FILE.unlink(missing_ok=True)
us.record_boot_version("1.0.0")
us.record_boot_version("1.0.0")
check("boot lại cùng phiên bản -> không đặt previous", us.read_state().get("previous_version") is None)
us.STATE_FILE.write_text("{khong-phai-json", encoding="utf-8")
check("read_state gặp JSON hỏng -> trả {}", us.read_state() == {})
us.STATE_FILE.unlink(missing_ok=True)

# --- main.py dùng update_state + /version có previous_version ---
import asyncio  # noqa: E402
import main  # noqa: E402

# Stub httpx để suite KHÔNG chạm mạng: fetch VERSION/CHANGELOG từ GitHub là best-effort,
# ta ép nó "không có" (404) nên version_info -> latest=None, do_update -> latest=None.
import httpx as _httpx  # noqa: E402
class _FakeResp:
    def __init__(self, status_code=404, text=""):
        self.status_code = status_code
        self.text = text
class _FakeClient:
    def __init__(self, *a, **k):
        pass
    async def __aenter__(self):
        return self
    async def __aexit__(self, *a):
        return False
    async def get(self, *a, **k):
        return _FakeResp(404, "")
_httpx.AsyncClient = _FakeClient

check("main alias _ver_newer chạy", main._ver_newer("0.9.79", "0.9.78") is True)
us.STATE_FILE.unlink(missing_ok=True)
us.write_state({"previous_version": "0.9.77"})
_v = asyncio.run(main.version_info())
check("/version có khoá previous_version", "previous_version" in _v)
check("/version previous_version đúng giá trị", _v.get("previous_version") == "0.9.77")

# --- hook boot dùng ĐÚNG cặp hàm (bắt lỗi đổi tên/chữ ký làm hook fail âm thầm) ---
us.STATE_FILE.unlink(missing_ok=True)
_bs = main._record_boot_version(main._read_version())
check("hook boot: _record_boot_version(_read_version()) chạy + đặt last_good = bản hiện tại",
      _bs.get("last_good_version") == main._read_version())

# --- /update/status ---
us.write_state({"phase": "health_check", "result": None})
(us.STATE_DIR / "update.log").write_text("dong 1\ndong 2\ndong 3\n", encoding="utf-8")
_s = main.update_status()   # a plain def since 2026-11-08 (thread pool)
check("/update/status trả state.phase", _s["state"].get("phase") == "health_check")
check("/update/status trả log_tail", "dong 3" in _s["log_tail"])

# --- POST /update chống chạy trùng ---
from fastapi.responses import JSONResponse  # noqa: E402
import datetime as _dtmod  # noqa: E402
_recent_iso = _dtmod.datetime.now().isoformat(timespec="seconds")
us.write_state({"phase": "pulling", "started_at": _recent_iso})
_r = asyncio.run(main._update_core())
check("update đang chạy (started_at gần đây) → 409", isinstance(_r, JSONResponse) and _r.status_code == 409)
us.write_state({"phase": "idle"})  # dọn để không kẹt
check("có hàm _git_head", callable(getattr(main, "_git_head", None)))
check("có hàm _update_recent", callable(getattr(main, "_update_recent", None)))
check("_update_recent: started_at rất cũ → False", main._update_recent("2000-01-01T00:00:00") is False)
check("_update_recent: started_at bây giờ → True", main._update_recent(_dtmod.datetime.now().isoformat(timespec="seconds")) is True)
check("_update_recent: rỗng → False", main._update_recent("") is False)
# phase 'đang dở' NHƯNG started_at rất cũ (docker để restarting mãi / updater chết) -> KHÔNG được kẹt 409:
# dùng mock docker+no-watchtower để chứng minh nó ĐI QUA guard và trả 400 (không 409), không spawn updater.
_om = main._deploy_mode
_ow = main._watchtower_reachable
async def _wt_no():
    return False
main._deploy_mode = lambda: "docker"
main._watchtower_reachable = _wt_no
us.write_state({"phase": "restarting", "started_at": "2000-01-01T00:00:00"})
_rs = asyncio.run(main._update_core())
check("phase cũ kẹt (started_at rất cũ) → KHÔNG 409, cho chạy lại (docker→400)",
      isinstance(_rs, JSONResponse) and _rs.status_code == 400)
main._deploy_mode = _om
main._watchtower_reachable = _ow
us.write_state({"phase": "idle"})

# --- claim rồi nhả: docker không watchtower → 400 + phase reset idle (chống kẹt "preparing") ---
_orig_mode = main._deploy_mode
_orig_wt = main._watchtower_reachable
async def _wt_false():
    return False
main._deploy_mode = lambda: "docker"
main._watchtower_reachable = _wt_false
us.write_state({"phase": "idle"})
_rd = asyncio.run(main._update_core())
check("docker no-watchtower → 400", isinstance(_rd, JSONResponse) and _rd.status_code == 400)
check("early-return nhả claim → phase idle (không kẹt preparing)", us.read_state().get("phase") == "idle")
main._deploy_mode = _orig_mode
main._watchtower_reachable = _orig_wt

# --- 0.65.27: Docker, bản mới đã có trên main mà image chưa đóng gói xong ---
# Chủ dự án gặp 02/10: bấm Cập nhật ngay ngay sau khi gộp 0.65.26, Watchtower kéo `latest` vẫn là
# bản cũ, không thay gì, rồi nút kẹt "Đang cập nhật rồi, chờ chút" 15 phút.
_saved = {k: getattr(main, k) for k in ("_deploy_mode", "_watchtower_reachable", "_latest_remote_version",
                                        "_read_version", "_docker_image_published", "_watchtower_update")}
async def _wt_yes():
    return True
async def _latest_new(cur=""):
    return "0.65.27", None
_published = {"v": False}
_asked = []
async def _img(version):
    _asked.append(version)
    return _published["v"]
_triggered = []
async def _fake_wu(token, started_at):
    _triggered.append(started_at)
main._deploy_mode = lambda: "docker"
main._watchtower_reachable = _wt_yes
main._latest_remote_version = _latest_new
main._read_version = lambda: "0.65.26"
main._docker_image_published = _img
main._watchtower_update = _fake_wu
_old_src = os.environ.get("JAVIS_IMAGE_SOURCE")
os.environ["JAVIS_IMAGE_SOURCE"] = "git.javisos.com/javis-os"   # official image (stamped by the release workflow)
try:
    us.write_state({"phase": "idle"})
    _ri = asyncio.run(main._update_core())
    _body = json.loads(_ri.body) if isinstance(_ri, JSONResponse) else {}
    check("image chưa lên → báo chờ đóng gói, không gọi Watchtower",
          isinstance(_ri, JSONResponse) and _ri.status_code == 409 and _body.get("retry") is True
          and "đang đóng gói" in _body.get("error", "") and _asked == ["0.65.27"])
    check("image chưa lên → nhả claim, bấm lại được ngay", us.read_state().get("phase") == "idle")
    _published["v"] = True
    _ok = asyncio.run(main._update_core())
    check("image đã lên → gọi Watchtower, phase restarting",
          isinstance(_ok, dict) and _ok.get("ok") is True and us.read_state().get("phase") == "restarting")
    _published["v"] = None
    us.write_state({"phase": "idle"})
    _ok2 = asyncio.run(main._update_core())
    check("không hỏi được GHCR → không chặn oan, vẫn gọi Watchtower", isinstance(_ok2, dict) and _ok2.get("ok") is True)
    # 0.267.0 (a user's VPS stuck on 0.206.0): an image built on a PC and loaded onto the VPS is in no registry.
    os.environ["JAVIS_IMAGE_SOURCE"] = ""
    _triggered.clear()
    us.write_state({"phase": "idle"})
    _sb = asyncio.run(main._update_core())
    _sbb = json.loads(_sb.body) if isinstance(_sb, JSONResponse) else {}
    check("self-built image → says pulling cannot update it, names the official image, never calls Watchtower",
          isinstance(_sb, JSONResponse) and _sb.status_code == 400 and _sbb.get("self_built") is True
          and "git.javisos.com/javis-os:latest" in _sbb.get("error", "") and _triggered == []
          and _sbb.get("manual") == "docker compose up -d --pull always")
    check("self-built image → releases the claim", us.read_state().get("phase") == "idle")
finally:
    for _k, _v in _saved.items():
        setattr(main, _k, _v)
    if _old_src is None:
        os.environ.pop("JAVIS_IMAGE_SOURCE", None)
    else:
        os.environ["JAVIS_IMAGE_SOURCE"] = _old_src
src_df = open(os.path.join(str(ROOT), "Dockerfile"), encoding="utf-8").read()
src_wf = open(os.path.join(str(ROOT), ".github", "workflows", "docker-publish.yml"), encoding="utf-8").read()
check("the release workflow stamps the official image, the Dockerfile carries it into the container",
      "JAVIS_IMAGE_SOURCE=${{ env.IMAGE }}" in src_wf and 'ARG JAVIS_IMAGE_SOURCE=""' in src_df
      and "ENV JAVIS_IMAGE_SOURCE=${JAVIS_IMAGE_SOURCE}" in src_df
      and src_df.index("ARG JAVIS_IMAGE_SOURCE") > src_df.index("ENV JAVIS_CODEX_SANDBOX"))

# --- 0.65.27: Watchtower trả lời mà container còn sống = không thay gì → nhả "restarting" ngay ---
_r = main._watchtower_no_update_reason
check("Watchtower: không có image mới → nói rõ", "chưa thấy image mới" in _r(200, {"summary": {"scanned": 1, "updated": 0, "failed": 0}}))
check("Watchtower: thay hỏng → nói lỗi", "bị lỗi" in _r(200, {"summary": {"scanned": 1, "updated": 0, "failed": 1}}))
check("Watchtower: báo đã thay → im (container mới sắp lên)", _r(200, {"summary": {"updated": 1, "failed": 0}}) == "")
check("Watchtower bản cũ trả thân rỗng → coi như không thay", "chưa thấy image mới" in _r(200, None))
check("Watchtower bận → 429", "bận" in _r(429, None))
check("Watchtower lỗi HTTP → nói mã", "HTTP 503" in _r(503, None))

_saved_post = main._watchtower_post
_started = _dtmod.datetime.now().isoformat(timespec="seconds")
async def _post_none(token):
    return 200, {"summary": {"scanned": 1, "updated": 0, "failed": 0}}
main._watchtower_post = _post_none
try:
    us.write_state({"phase": "restarting", "started_at": _started, "result": None, "error": None})
    asyncio.run(main._watchtower_update("tok", _started))
    _st = us.read_state()
    check("không thay gì → phase idle + result error kèm lý do (trang hiện lý do, nút bấm lại được)",
          _st.get("phase") == "idle" and _st.get("result") == "error" and "chưa thấy image mới" in (_st.get("error") or ""))
    check("không thay gì → guard 409 không còn chặn (phase không thuộc nhóm đang chạy)",
          _st.get("phase") not in main._UPDATE_ACTIVE)
    us.write_state({"phase": "restarting", "started_at": "2026-10-02T01:02:03", "result": None, "error": None})
    asyncio.run(main._watchtower_update("tok", _started))
    check("lần cập nhật khác đã bắt đầu → không đè trạng thái của nó", us.read_state().get("phase") == "restarting")
    async def _post_cut(token):
        raise ConnectionError("container đang bị thay")
    main._watchtower_post = _post_cut
    us.write_state({"phase": "restarting", "started_at": _started, "result": None, "error": None})
    asyncio.run(main._watchtower_update("tok", _started))
    check("mất kết nối (đang bị thay) → giữ restarting", us.read_state().get("phase") == "restarting")
finally:
    main._watchtower_post = _saved_post
    us.write_state({"phase": "idle", "result": None, "error": None})

# --- #2514: a Docker container that boots on the version the update started from = the update did not take ---
_dnt = us.docker_update_did_not_take
_rs = {"phase": "restarting", "old_version": "0.632.2", "target_version": "0.749.2", "result": None}
check("docker boot on the old version while restarting toward a newer one -> did not take", _dnt(_rs, "0.632.2"))
check("docker boot on the target -> took", not _dnt(_rs, "0.749.2"))
check("docker boot on a version past the old one but short of the target -> took", not _dnt(_rs, "0.700.0"))
check("no update running -> nothing to say", not _dnt({**_rs, "phase": "idle"}, "0.632.2"))
check("result already written -> left alone", not _dnt({**_rs, "result": "error"}, "0.632.2"))
check("no target recorded -> left alone", not _dnt({**_rs, "target_version": None}, "0.632.2"))
check("junk state -> no crash", not _dnt(None, "0.632.2") and not _dnt({}, "0.632.2"))
_saved_mode, _saved_ver = main._deploy_mode, main._read_version
try:
    main._read_version = lambda: "0.632.2"
    main._deploy_mode = lambda: "native"
    us.write_state(dict(_rs, started_at=_started, error=None))
    check("native boot: the git updater owns the outcome, boot writes nothing",
          main._note_docker_update_not_taken() is False and us.read_state().get("phase") == "restarting")
    main._deploy_mode = lambda: "docker"
    check("docker boot on the old version: writes the outcome", main._note_docker_update_not_taken() is True)
    _st = us.read_state()
    check("docker boot on the old version: idle + error naming both versions and the logs to read",
          _st.get("phase") == "idle" and _st.get("result") == "error" and "0.749.2" in (_st.get("error") or "")
          and "0.632.2" in _st["error"] and "javis-watchtower" in _st["error"] and "javis-guard" in _st["error"]
          and _st.get("phase") not in main._UPDATE_ACTIVE)
    main._read_version = lambda: "0.749.2"
    us.write_state(dict(_rs, started_at=_started, error=None))
    check("docker boot on the new version: nothing written",
          main._note_docker_update_not_taken() is False and us.read_state().get("phase") == "restarting")
finally:
    main._deploy_mode, main._read_version = _saved_mode, _saved_ver
    us.write_state({"phase": "idle", "result": None, "error": None})
_boot_src = main._start_scheduler.__code__.co_names
check("the startup sequence calls the Docker boot check", "_note_docker_update_not_taken" in _boot_src)
_cs_js = (main.DASHBOARD_PATH / "console-settings.js").read_text(encoding="utf-8")
check("the Updates page does not send a Docker owner to update.log",
      'root.dataset.updateMode === "docker" ? "" : " " + window.t("cs.upd_see")' in _cs_js)

# --- updater.py --dry-run (không thực thi git/pip) ---
import subprocess as _sp  # noqa: E402
_upd = os.path.join(str(SERVER), "updater.py")
_p = _sp.run([sys.executable, _upd, "--dry-run", "--port", "7777", "--server-pid", "123"],
             capture_output=True, text=True, env={**os.environ})
check("updater --dry-run (kèm --server-pid) thoát 0", _p.returncode == 0)
check("updater --dry-run in PLAN", "PLAN:" in (_p.stdout or ""))

# --- updater: 4 chế độ restart (bug thật: Mac không có systemd bị chặn cứng không update được;
# rồi 14/08/2026 Mac CÓ launchd mà updater kill PID + nohup → launchd respawn giành cổng 7777) ---
import updater as _updmod  # noqa: E402
check("service_mode: Windows -> windows", _updmod.service_mode("nt") == "windows")
check("service_mode: Linux có systemd -> systemd",
      _updmod.service_mode("posix", systemd=True, launchd=False) == "systemd")
check("service_mode: Mac/không launchd, không systemd -> nohup (KHÔNG bail lỗi)",
      _updmod.service_mode("posix", systemd=False, launchd=False) == "nohup")
check("service_mode: Mac có launchd job -> launchd (ưu tiên trước cả systemd)",
      _updmod.service_mode("posix", systemd=True, launchd=True) == "launchd")
_upd_src = open(_upd, encoding="utf-8").read()
check("updater không còn nhánh chặn 'Không có systemd service'",
      "Không có systemd service" not in _upd_src)
check("chế độ launchd đổi ca bằng kickstart -k, KHÔNG kill PID + nohup (hết đua bind cổng)",
      "kickstart" in _upd_src and 'mode == "launchd"' in _upd_src)
check("has_launchd_job không bao giờ bật ngoài Mac (Linux CI không được gọi launchctl)",
      sys.platform == "darwin" or _updmod.has_launchd_job() is False)

# --- /version báo platform để UI ghi đúng nhãn (Mac từng bị dán 'Linux (systemd)') ---
_v2 = asyncio.run(main.version_info())
check("/version có khoá platform", _v2.get("platform") in ("windows", "mac", "linux"))
_console_src = (main.DASHBOARD_PATH / "console.js").read_text(encoding="utf-8")
check("console.js hết hardcode nhãn 'Linux (systemd)'", "Linux (systemd)" not in _console_src)
check("console.js có nhãn macOS theo platform", "macOS" in _console_src)
check("main.py truyền --server-pid cho updater",
      "--server-pid" in open(os.path.join(str(SERVER), "main.py"), encoding="utf-8").read())

# Khoá cache tĩnh phải do SERVER tính, không phải số gõ tay. Bug thật: console.js?v=72 đứng
# yên suốt hàng chục bản nên trình duyệt dùng bản CŨ trong cache, mọi sửa frontend vô hình.
#
# 06/09 đổi khoá từ <phiên bản app> sang <vân tay crc32 từng file>. Lý do: khoá theo phiên bản
# làm cả 42 file đổi URL mỗi lần bump VERSION, cache immutable trượt sạch, trình duyệt kéo lại
# trọn 1,6 MB - đúng câu người dùng báo "update xong app vào chậm". Bất biến cần giữ vẫn thế
# (không file nào mang khoá chết), chỉ mạnh thêm: khoá bám NỘI DUNG chứ không bám số phiên bản.
import asyncio as _aio  # noqa: E402
_html = _aio.run(main.root()).body.decode("utf-8")
_ver = main._app_version()
import re as _re2  # noqa: E402
_khoa = dict(_re2.findall(r'/static/(\S+?\.(?:js|css))\?v=([\w.]+)', _html))
check("mọi file .js/.css đều được gắn khoá cache, không sót cái nào",
      len(_khoa) > 30 and all(v for v in _khoa.values()))
# So NGUYÊN khoá, không so chuỗi con: vân tay crc32 hợp lệ có thể bắt đầu bằng "72" (nhánh A4: style.css?v=72de33ed).
check("KHÔNG còn khoá cache gõ tay ?v=72 (đã thay bằng khoá server tính)",
      not _re2.search(r"\?v=72(?![\w.])", _html))
_fps = main._asset_fps(_html)
check("khoá là VÂN TAY nội dung của chính file đó",
      _khoa.get("console.js") == _fps.get("console.js") != None)
# Đây mới là điều bản vá đánh đổi để lấy: sửa MỘT file thì chỉ file đó bể cache.
_truoc = dict(_khoa)
_cjs = main.DASHBOARD_PATH / "console.js"
_goc = _cjs.read_bytes()
try:
    # Một dòng CODE, không phải chú thích: từ 0.416.0 khoá băm bản đã nén gọn, mà chú thích bị bỏ khi nén nên sửa riêng
    # chú thích (cố ý) không đổi khoá.
    _cjs.write_bytes(_goc + b"\n;window.__canary = 1;\n")
    _sau = dict(_re2.findall(r'/static/(\S+?\.(?:js|css))\?v=([\w.]+)',
                             _aio.run(main.root()).body.decode("utf-8")))
    check("sửa console.js thì RIÊNG nó đổi khoá",
          _sau.get("console.js") != _truoc.get("console.js"))
    # 2026-11-09: the startup scripts also ship as one bundle (static_bundle.py), whose key follows any file in it; the
    # bundle is one gzip download, and every file keeps its own key for the fallback and the lazily loaded pages.
    _lay = [k for k in _truoc if k != "console.js" and not k.startswith("_bundle/") and _sau.get(k) != _truoc[k]]
    check("và mọi file khác GIỮ NGUYÊN khoá (cache vẫn ăn qua bản cập nhật)", not _lay)
finally:
    _cjs.write_bytes(_goc)

# --- Hộp thư thông báo: dữ liệu cộng đồng + release hợp nhất ---
_ann_raw = json.dumps({
    "announcements": [
        {
            "id": "tin-hop-le",
            "kind": "marketing",
            "title": "Tin hợp lệ",
            "summary": "Nội dung",
            "published_at": "2099-01-01",
            "priority": "high",
            "cta": {"label": "Xem", "url": "https://javisos.com"},
        },
        {
            "id": "tin-het-han",
            "kind": "community",
            "title": "Tin hết hạn",
            "expires_at": "2000-01-01",
        },
        {
            "id": "tin-url-xau",
            "kind": "marketing",
            "title": "Không chạy javascript URL",
            "cta": {"label": "Xấu", "url": "javascript:alert(1)"},
        },
    ]
}, ensure_ascii=False)
_anns = main._parse_announcements(_ann_raw)
check("announcement hợp lệ được parse", any(x["id"] == "tin-hop-le" for x in _anns))
check("announcement hết hạn bị lọc", not any(x["id"] == "tin-het-han" for x in _anns))
_bad_url = next((x for x in _anns if x["id"] == "tin-url-xau"), {})
check("announcement chặn javascript URL", not (_bad_url.get("cta") or {}).get("url"))

main._NOTIFICATION_CACHE.update({"at": 0.0, "data": None})
_notifications = _aio.run(main.notifications_info())
check("/notifications hợp nhất dữ liệu", _notifications.get("unified") is True)
check("/notifications có tin cộng đồng local", any(
    x.get("id") == "community-notification-inbox-launch"
    for x in _notifications.get("items", [])
))
check("/notifications có release tự động", any(
    x.get("kind") == "update" and x.get("id", "").startswith("release:")
    for x in _notifications.get("items", [])
))
_index_text = (main.DASHBOARD_PATH / "index.html").read_text(encoding="utf-8")
_noti_js = (main.DASHBOARD_PATH / "notifications.js").read_text(encoding="utf-8")
# 2026-11-29: bell-panel.js draws the bell's list (one list with a filter).
_panel_js = (main.DASHBOARD_PATH / "bell-panel.js").read_text(encoding="utf-8")
_mobile_js = (main.DASHBOARD_PATH / "mobile-chat.js").read_text(encoding="utf-8")
check("navbar có nút chuông và panel thông báo",
      'id="notificationTrigger"' in _index_text and 'id="notificationPanel"' in _index_text)
check("frontend ghi nhớ đã đọc", "javis.notifications.read" in _noti_js)
check("hộp thư mỗi lần 20 tin và có tải thêm",
      "PAGE_SIZE = 20" in _panel_js and "notificationLoadMore" in _panel_js)
check("tin tức chỉ hiện tóm tắt, không render toàn bộ body trong thẻ",
      'var sub = news ? (it.summary || "")' in _panel_js and "it.body" not in _panel_js)
check("nút chuông được dời lên header mobile", "origNotificationParent" in _mobile_js)

print()
if _fails:
    print(f"{len(_fails)} FAIL: {_fails}"); sys.exit(1)
print("TẤT CẢ PASS")
