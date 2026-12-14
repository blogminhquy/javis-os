"""Nhờ Javis qua chat thêm một MCP thì nó phải HIỆN ở trang Ứng dụng.

    python tests/run.py them_mcp_qua_chat

Bug gốc (người dùng báo 2026-08-06): "yêu cầu Javis thêm mcp nào đó thì nó đang không hiện ra
phần kết nối". Nguyên nhân: Javis không có tool nào ghi được vào kho kết nối, nên đường duy nhất
là `claude mcp add` - thứ rơi vào config riêng của Claude Code, không nằm ở khu "Đã kết nối" của
trang Ứng dụng mà lọt xuống khu gập "Kết nối sẵn của Claude Code và Codex" (mặc định ĐÓNG).

Test này canh plugin bundled `javis-connect`, và canh mạnh nhất đúng cái người dùng cần: kể cả khi
thử kết nối THẤT BẠI, mục đó vẫn phải nằm lại kho để họ nhìn thấy và biết vì sao chưa chạy - khác
hẳn `/connect/add` (xoá sạch khi validate lỗi, hợp lý cho form nhưng sai cho chat).
"""
from _paths import ROOT, SERVER  # noqa: E402,F401  - nạp server/ vào sys.path
import asyncio
import importlib.util
import json
import sys
import tempfile
from pathlib import Path

import mcp_store

PLUGIN_DIR = ROOT / "system" / "plugins" / "javis-connect"

_fails = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        _fails.append(name)


def nap_plugin():
    spec = importlib.util.spec_from_file_location("javis_connect_plugin", PLUGIN_DIR / "plugin.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


plugin = nap_plugin()

# Kho riêng cho test: KHÔNG đụng mcp_servers.json thật. Phải chặn cả _LEGACY_STORE, vì _load()
# rơi về vị trí cũ (server/mcp_servers.json) khi STORE chưa tồn tại - trên máy dev file đó có thật.
_tmp = Path(tempfile.mkdtemp(prefix="javis-mcp-test-"))
mcp_store.STORE = _tmp / "mcp_servers.json"
mcp_store._LEGACY_STORE = _tmp / "khong-co.json"
mcp_store.CONFIG = _tmp / ".mcp_config.json"


def chay(**kw):
    return asyncio.run(plugin._chay(kw, None))


def so_luong():
    return len(mcp_store.list_connections())


def tim_theo_ten(ten):
    return next((c for c in mcp_store.list_connections() if c.get("label") == ten), None)


# ---- manifest ----
raw_yaml = (PLUGIN_DIR / "plugin.yaml").read_text(encoding="utf-8")
raw_py = (PLUGIN_DIR / "plugin.py").read_text(encoding="utf-8")
check("manifest khai đúng tool javis_add_mcp", "javis_add_mcp" in raw_yaml)
check("manifest min_mode: safe (chế độ chỉ đọc không đấu được nguồn)", "min_mode: safe" in raw_yaml)
check("plugin không có em dash (U+2014)", "—" not in raw_yaml and "—" not in raw_py)

# ---- đọc header/env model gõ ra ----
check("headers dạng dict", plugin._cap_key_value({"Authorization": "Bearer x"}, ":") == {"Authorization": "Bearer x"})
check("headers dạng dòng 'Khoá: giá trị'",
      plugin._cap_key_value("Authorization: Bearer abc\nX-Shop: 12", ":")
      == {"Authorization": "Bearer abc", "X-Shop": "12"})
check("headers dạng chuỗi JSON",
      plugin._cap_key_value('{"X-Key":"abc"}', ":") == {"X-Key": "abc"})
check("env dạng dòng 'KHOA=giá trị'", plugin._cap_key_value("API_KEY=abc\nMODE=live", "=")
      == {"API_KEY": "abc", "MODE": "live"})
check("args dạng chuỗi dòng lệnh", plugin._tham_so("-y @abc/mcp-server") == ["-y", "@abc/mcp-server"])
check("args dạng mảng", plugin._tham_so(["-y", "abc"]) == ["-y", "abc"])

# ---- op sai / thiếu tham số ----
check("op lạ bị từ chối", chay(op="xoa").startswith("ERROR"))
check("thiếu name thì báo lỗi", chay(op="add", url="https://a.b/mcp").startswith("ERROR"))
r = chay(op="add", name="Nguồn lạ chưa từng có")
check("thiếu cả url lẫn command thì báo lỗi", r.startswith("ERROR"))
check("kho vẫn trống sau các lượt lỗi", so_luong() == 0)

# ---- dịch vụ ĐÃ CÓ trong Kho kết nối thì chỉ sang card, không đẻ bản custom song song ----
r = chay(op="add", name="Gmail")
check("Gmail (có sẵn trong kho) không bị thêm kiểu tự khai", "Kho kết nối" in r)
check("Gmail không tạo connection rỗng token", so_luong() == 0)
r = chay(op="find", name="gmail")
check("op=find tra được kho", "Gmail" in r)

# ---- stdio: thêm được nhưng ĐỂ TẮT (dial thử là chạy lệnh trên máy chủ) ----
r = chay(op="add", name="Máy chủ thử", command="npx -y @abc/mcp-server")
c = tim_theo_ten("Máy chủ thử")
check("stdio được thêm vào kho", c is not None)
check("stdio để TẮT, chờ người dùng duyệt", bool(c) and c.get("enabled") is False)
check("lệnh gõ nguyên cụm được tách đúng",
      bool(c) and c.get("command") == "npx" and list(c.get("args") or []) == ["-y", "@abc/mcp-server"])
check("câu trả lời chỉ đường tới trang Ứng dụng", "trang Ứng dụng" in r)

# ---- http: thử kết nối OK thì bật, và mức quyền mặc định là chỉ đọc ----
import mcp_hub  # noqa: E402  - nạp sau khi đã trỏ kho sang thư mục tạm


async def _val_ok(cid):
    return {"ok": True, "label": "", "tools": 7, "error": ""}


async def _val_fail(cid):
    return {"ok": False, "label": "", "tools": 0, "error": "Không kết nối được (ConnectError)"}


mcp_hub.validate_connection = _val_ok
r = chay(op="add", name="Context7", url="https://mcp.context7.com/mcp",
         headers="Authorization: Bearer abc")
c = tim_theo_ten("Context7")
check("MCP qua mạng đấu được từ chat", c is not None)
check("thử kết nối OK thì để BẬT", bool(c) and c.get("enabled") is True)
check("mức quyền mặc định là chỉ đọc (Javis không tự nâng quyền)", bool(c) and c.get("perm") == "readonly")
check("header xác thực có được lưu", bool(c) and "Authorization" in (c.get("header_keys") or []))
check("báo lại số tool tìm thấy", "7 tool" in r)

# ---- ĐIỂM MẤU CHỐT: thử kết nối HỎNG thì vẫn phải nằm lại kho cho người dùng thấy ----
mcp_hub.validate_connection = _val_fail
truoc = so_luong()
r = chay(op="add", name="Nguồn hỏng", url="https://khong-ton-tai.example/mcp")
c = tim_theo_ten("Nguồn hỏng")
check("kết nối lỗi vẫn được giữ lại trong kho (không xoá như form web)", c is not None)
check("kho tăng đúng 1 mục", so_luong() == truoc + 1)
check("mục lỗi để TẮT", bool(c) and c.get("enabled") is False)
check("câu trả lời nêu nguyên văn lỗi", "ConnectError" in r)

# ---- không đẻ bản sao khi nhờ thêm lần nữa ----
mcp_hub.validate_connection = _val_ok
truoc = so_luong()
r = chay(op="add", name="Context7 lần hai", url="https://mcp.context7.com/mcp/")
check("URL trùng thì không thêm nữa", so_luong() == truoc)
check("nói rõ là đã có sẵn", "Đã có sẵn" in r)
truoc = so_luong()
chay(op="add", name="stdio lần hai", command="npx", args="-y @abc/mcp-server")
check("lệnh stdio trùng thì không thêm nữa", so_luong() == truoc)

# ---- perm chỉ nâng khi được truyền rõ ----
r = chay(op="add", name="Nguồn full quyền", url="https://x.example/mcp", perm="full")
c = tim_theo_ten("Nguồn full quyền")
check("perm truyền rõ thì tôn trọng", bool(c) and c.get("perm") == "full")

# ---- 401 from a server that speaks OAuth: chat hands back the sign-in link (no dead end) ----
import connect_health  # noqa: E402
import mcp_probe  # noqa: E402
import oauth_mcp  # noqa: E402
import routes.domain as domain_routes  # noqa: E402


async def _val_401(cid):
    return {"ok": False, "label": "", "tools": 0, "error": "HTTP 401 Unauthorized"}


_orig_probe = mcp_probe.probe_mcp
_verdict = {"kind": "oauth"}
_started = {}


async def _fake_probe(url, key=""):
    return {"ok": True, "kind": _verdict["kind"], "name": "", "status": 401, "error": ""}


async def _fake_begin(cid, redirect_uri, after=None):
    _started.update(cid=cid, redirect=redirect_uri, after=after)
    return {"ok": True, "url": "https://auth.example/authorize?state=abc"}


async def _fake_check(cid):
    return {}


mcp_hub.validate_connection = _val_401
mcp_probe.probe_mcp = _fake_probe
oauth_mcp.begin_custom_sign_in = _fake_begin
connect_health.check_by_id = _fake_check
domain_routes.public_base_url = lambda: "https://javis.example"

r = chay(op="add", name="Ví OAuth", url="https://wallet.example/mcp")
c = tim_theo_ten("Ví OAuth")
check("401 + OAuth: still saved, kept OFF until sign-in", bool(c) and c.get("enabled") is False)
check("401 + OAuth: reply carries the sign-in link", "https://auth.example/authorize?state=abc" in r)
check("401 + OAuth: callback goes to the public address",
      _started.get("redirect") == "https://javis.example/connect/oauth/callback")
check("401 + OAuth: callback is told to switch it on", (_started.get("after") or {}).get("enable") is True)
check("401 + OAuth: reply names the permission level", "readonly" in r)

_verdict["kind"] = "key"
r = chay(op="add", name="Nguồn đòi key", url="https://key.example/mcp")
check("401 without OAuth: asks for an API key", "API key" in r and "Bearer" in r)

_verdict["kind"] = "oauth"
_started.clear()
r = chay(op="add", name="Nguồn có key sai", url="https://badkey.example/mcp", headers="Authorization: Bearer x")
check("401 with a key already given: no sign-in link, generic error", not _started and "401" in r)

async def _fake_begin_paste(cid, redirect_uri, after=None):
    _started.update(cid=cid, redirect=redirect_uri, after=after)
    return {"ok": True, "url": "https://auth.example/authorize?state=loop", "paste": True}


# #2289: a server that only returns to 127.0.0.1 needs the card's paste box; a chat link would end on a dead page.
oauth_mcp.begin_custom_sign_in = _fake_begin_paste
r = chay(op="add", name="Loopback only", url="https://loop.example/mcp")
check("loopback-only sign-in: no link in chat, points to the card's Sign in and the paste box",
      "authorize" not in r and "Sign in" in r and "paste" in r)
oauth_mcp.begin_custom_sign_in = _fake_begin
_started.clear()

domain_routes.public_base_url = lambda: ""
r = chay(op="add", name="Không tên miền", url="https://nodomain.example/mcp")
check("no public address: points to the card's Sign in button", "nút Đăng nhập" in r and "authorize" not in r)
check("no public address: no link started", not _started)

# ---- probe helpers ----
check("bearer_value adds the prefix", mcp_probe.bearer_value("abc") == "Bearer abc")
check("bearer_value keeps a pasted prefix once", mcp_probe.bearer_value(" bearer  abc ") == "Bearer abc")
check("bearer_value empty stays empty", mcp_probe.bearer_value("") == "")
check("name_from_url strips mcp.", mcp_probe.name_from_url("https://mcp.context7.com/mcp") == "context7.com")
check("name_from_url keeps a bare domain", mcp_probe.name_from_url("https://api.com/x") == "api.com")
check("probe refuses a non-http link", asyncio.run(_orig_probe("ftp://x")).get("ok") is False)

# ---- luật trong system prompt: engine phải biết dùng tool này thay cho claude mcp add ----
rule = (SERVER / "channel_context.py").read_text(encoding="utf-8")
check("system prompt dặn dùng javis_add_mcp", "javis_add_mcp" in rule)
check("system prompt cấm claude mcp add", "claude mcp add" in rule)

# ---- kho ghi ra đúng file JSON v2 ----
d = json.loads(mcp_store.STORE.read_text(encoding="utf-8"))
check("file kho đúng định dạng v2", d.get("version") == 2 and isinstance(d.get("connections"), list))

print()
if _fails:
    print(f"{len(_fails)} lỗi: " + ", ".join(_fails))
    sys.exit(1)
print("Tất cả OK")
