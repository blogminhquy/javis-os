"""GÓI MỞ RỘNG: thả một thư mục vào `STATE_DIR/packs/` là có thêm connector, không cần ra bản mới.

Vì sao tồn tại
--------------
Đo trên repo ngày 2026-09-03: 524 lần bump VERSION trong ba tháng, 60 lần trong đó chỉ để sửa
`system/mcp-catalog.json`, tức thêm hoặc vá một connector. Nguyên nhân nằm ở đúng một dòng -
`mcp_catalog.CATALOG_PATH` trỏ cứng vào một file trong repo, và trên Docker cây code là
read-only nên không có đường nào khác ngoài ra bản mới.

Module này là NỬA KIA của `core_off.py`. Cùng một câu hỏi "ai quyết định kho có gì", hai chiều:
`core_off` BỚT khỏi kho gốc, `packs` THÊM vào. Cả hai ghi ở `STATE_DIR` vì cây code read-only
trên Docker (`Dockerfile:81,112`) và bị `git pull` ghi đè trên bản native.

Bố cục trên đĩa
---------------
    STATE_DIR/packs/<id>/
        javis-pack.yaml        manifest, giữ nguyên văn tác giả viết
        connectors/*.yaml      mỗi file một connector, khuôn y hệt một phần tử của
                               `connectors[]` trong system/mcp-catalog.json
        plugins/<slug>/        plugin.yaml + plugin.py - ĐỂ NGUYÊN TẠI CHỖ, không copy đi đâu
        assets/                icon
        pages/                 trang hướng dẫn

Plugin của gói nằm luôn trong thư mục gói chứ không copy sang `STATE_DIR/plugins/`: gỡ khi đó
là một lệnh rmtree chứ không phải đi diff xem file nào của ai. Việc NẠP plugin gói là chuyện
của giai đoạn sau, nên `plugin_dirs()` ở đây còn trả rỗng - nhưng bố cục đã đúng từ bây giờ để
lần đó không phải di trú.

Vì sao thả tay vào đây KHÔNG cần cổng env, còn `<brain>/plugins/` thì cần
---------------------------------------------------------------------
(Since 0.161.0 that gate is open by default and `JAVIS_ENABLE_USER_PLUGINS=false` opts out; the
reasoning below explains why packs never needed it.)
`plugins_host` bắt `JAVIS_ENABLE_USER_PLUGINS` cho plugin trong vault vì **model ghi được vào
vault**: `javis_write_file` mở đúng cây đó, nên "một thư mục ghi được" ở đấy nghĩa là code chạy
mà không ai bấm gì. `STATE_DIR/packs/` thì không tool nào của Javis ghi tới; ghi được vào đây
đòi quyền trên hệ tệp của máy chủ, tức đã tương đương quyền sửa mã nguồn - không còn gì để
cổng đó bảo vệ thêm.

Cổng thật sự cần nằm ở đường TẢI TỪ MẠNG (cài từ zip, URL, kho), và nó là màn hình đồng ý gắn
digest ở giai đoạn sau, chứ không phải một biến môi trường bật-tắt-tất-cả. `JAVIS_DISABLE_PACKS`
là công tắc tắt sạch cho ai cần.

Suy biến: hỏng thì THIẾU, không bao giờ THỪA
--------------------------------------------
Mọi lỗi ở đây (manifest sai, id trùng, trường bị cấm) đều dẫn tới "gói đó không nạp", kèm lý do
đọc được, chứ không bao giờ dẫn tới "nạp một phần" hay "ghi đè lên connector gốc". Kho gốc là
thứ đang chạy được; một file lạ trong STATE_DIR không được phép làm nó xấu đi.
"""
from __future__ import annotations

import json
import kept
import os
import re
import shutil
import sys
import time
import threading
from pathlib import Path

import fastyaml
import localefmt
from config import STATE_DIR

# Gốc CÂY MÃ NGUỒN, để đọc VERSION. Neo vào `__file__` y như `main`, `system_sync`,
# `plugins_host` và `updater` - KHÔNG suy ra từ STATE_DIR.
#
# Bản cũ suy từ STATE_DIR và sai ở mọi bản cài đặt `JAVIS_STATE_DIR`: trên Docker thì
# `/data/state` ra `/data`, chỗ không có VERSION. Hậu quả không nhẹ chút nào - `_app_version()`
# trả rỗng, `_hop_compat` so với (0,0,0), nên MỌI gói có khai `compat.app` đều bị từ chối ở
# bước validate với câu "cần Javis >=x, bản này là " (bỏ trống). Tức là cả kho không cài được
# gì, trên đúng những bản cài mà người dùng thật đang chạy.
PROJECT_ROOT = Path(__file__).parent.parent
PACKS_DIR = STATE_DIR / "packs"
MANIFEST_TEN = ("javis-pack.yaml", "javis-pack.yml")
# Sổ cài đặt. `pack_install` ghi, ở đây chỉ ĐỌC - và chỉ đọc đúng một trường `enabled`, để
# module này giữ nguyên luật "chỉ stdlib + config", không kéo theo cả tầng cài đặt vào đường
# nóng. Gói KHÔNG có trong sổ (thả tay vào thư mục) mặc định là BẬT: đó là cách dùng của người
# vận hành, họ đã tự tay đặt nó vào thì không phải bấm thêm một nút nữa.
LEDGER = STATE_DIR / "packs.json"

SPEC_HO_TRO = (1,)
FORMAT_MAGIC = "javis-pack"

# Cùng luật với `plugins_host._SLUG_RE`: id đi thẳng vào đường dẫn hệ tệp và vào tên module,
# nên nó phải hẹp trước khi có ai ghép chuỗi.
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")

# Trường connector chỉ có nghĩa khi chạy MÃ hoặc LỆNH. Có mặt bất kỳ cái nào thì gói là bậc
# CODE. Danh sách này là mô tả, không phải cổng chặn: xem docstring đầu file.
_CODE_FIELD = ("command", "args", "env", "cred_dir", "isolate_home", "oauth_file",
               "oauth_env", "needs_local_browser")

# Trường bị TỪ CHỐI THẲNG ở spec 1, nêu đích danh khi từ chối.
#   internal : `mcp_client._INTERNAL` là allowlist bảo vệ `importlib.import_module`, không phải
#              bảng tra - mở nó ra là cho gói nhập module server bất kỳ theo tên.
#   auth qr  : without `auth.login` a QR connector means Zalo's own path (`zalo_login.py`), which reads that CLI's
#              files. Since 0.680.0 a pack may declare a QR sign-in WITH `auth.login` (its own sign-in command, run
#              by `qr_login.py`); `_check_qr_login` holds the rules.
_TRANSPORT_CAM = ("internal",)
_AUTH_TYPE_CAM = ("qr",)
_QR_WARNINGS_MAX = 12

_lock = threading.RLock()
_cache: dict = {"sig": None, "packs": [], "connectors": {}}


def tat_het() -> bool:
    """Công tắc tắt sạch mọi gói, đọc LIVE để dùng được khi không vào nổi dashboard."""
    return str(os.getenv("JAVIS_DISABLE_PACKS", "")).strip().lower() in ("1", "true", "yes", "on")


def _app_version() -> str:
    try:
        return (PROJECT_ROOT / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _ver(s: str) -> tuple:
    """'0.55.20' -> (0, 55, 20). Phần không phải số về 0 để không bao giờ ném ra ngoài."""
    ra = []
    for phan in re.split(r"[.\-+]", str(s or "")):
        m = re.match(r"^(\d+)", phan)
        ra.append(int(m.group(1)) if m else 0)
    return tuple((ra + [0, 0, 0])[:3])


def _hop_compat(dai: str, other_version: str = "") -> tuple[bool, str]:
    """Dải kiểu '>=0.57.0 <2.0.0' có khớp VERSION hiện tại không. Trả (ok, lý do nếu không).

    Dải rỗng nghĩa là không giới hạn. Cú pháp lạ cũng coi là KHÔNG giới hạn chứ không phải
    không khớp: một manifest viết sai không đáng làm gói im lặng biến mất, và giai đoạn sau có
    trình cài để bắt lỗi tử tế hơn.

    `other_version`: so với một bản khác bản đang chạy (bản lõi sắp cập nhật lên, update_check.py)."""
    dai = str(dai or "").strip()
    if not dai:
        return True, ""
    ban = str(other_version or "").strip() or _app_version()
    if not ban:
        # Không đọc nổi VERSION là lỗi CỦA JAVIS, không phải lỗi của gói. Từ chối mọi gói vì
        # một tệp của chính mình không đọc được thì hỏng nặng hơn nhiều so với cho cài một gói
        # có thể hơi mới - người dùng đã đọc màn hình xác nhận và tự bấm đồng ý rồi.
        print("[packs] không đọc được VERSION, bỏ qua chốt tương thích", file=sys.stderr)
        return True, ""
    hien = _ver(ban)
    for phan in dai.split():
        m = re.match(r"^(>=|<=|>|<|==|=)?\s*v?([0-9][0-9.\-+a-zA-Z]*)$", phan.strip())
        if not m:
            continue
        op, moc = m.group(1) or ">=", _ver(m.group(2))
        ok = {">=": hien >= moc, "<=": hien <= moc, ">": hien > moc,
              "<": hien < moc, "==": hien == moc, "=": hien == moc}[op]
        if not ok:
            return False, f"cần Javis {dai}, bản này là {ban}"
    return True, ""


def _module_server() -> set:
    """Tên module top-level trong `server/`. Id gói trùng một trong số đó là bị từ chối.

    `server/` nằm trên `sys.path`, và `__init__.py` là entry file hợp lệ của plugin, nên một
    gói tên `config` có thể che module thật của server ở lần import sau."""
    try:
        return {p.stem for p in STATE_DIR.glob("*.py")}
    except OSError:
        return set()


def _ngon_ngu(v, mac_dinh=""):
    """`name`/`description` nhận cả chuỗi trần lẫn map đa ngôn ngữ. Trả về map đã chuẩn hoá."""
    if isinstance(v, dict):
        return {str(k): str(x) for k, x in v.items() if x}
    s = str(v or mac_dinh).strip()
    return {"en": s} if s else {}


def _chon(map_nn, lang="vi"):
    """Lấy bản dịch theo ngôn ngữ, rơi về en, rồi về giá trị đầu tiên có được."""
    if not map_nn:
        return ""
    return map_nn.get(lang) or map_nn.get("en") or next(iter(map_nn.values()), "")


def _doc_file(p):
    """Đọc YAML hoặc JSON theo đuôi file. Ném lỗi để người gọi gói vào lý do từ chối."""
    raw = p.read_text(encoding="utf-8")
    if p.suffix.lower() == ".json":
        return json.loads(raw)
    return fastyaml.safe_load(raw)


def ma_thay_the(m, pid: str = "") -> list:
    """Mã CŨ mà gói này thay (`replaces:` trong manifest, 0.440.0). Gói đổi mã (ví dụ
    `javis.javis-trong-chatgpt` thành `javis.gate`) khai mã cũ ở đây, để trình cài chuyển sổ cài đặt,
    dữ liệu plugin và năng lực trong brain sang mã mới thay vì coi đó là hai gói khác nhau.
    Chỉ nhận mã hợp lệ, khác chính nó, tối đa 10."""
    ra = []
    for x in ((m or {}).get("replaces") or [])[:10] if isinstance((m or {}).get("replaces"), list) else []:
        x = str(x or "").strip()
        if _ID_RE.match(x) and x != pid and x not in ra:
            ra.append(x)
    return ra


def plugin_alias(slug: str) -> str:
    """Tên MỚI của một plugin đã đổi tên theo gói (0.440.0), hoặc "" nếu không có.

    Địa chỉ `/ext/<slug cũ>/...` đã dán ra ngoài (ChatGPT giữ địa chỉ MCP và cửa OAuth) phải còn
    chạy sau khi gói đổi mã, nên trình cài ghi `plugin_aliases` {cũ: mới} vào hàng của gói mới."""
    slug = str(slug or "")
    if not slug:
        return ""
    for hang in _so_cai_dat().values():
        if not isinstance(hang, dict) or hang.get("enabled") is False:
            continue
        moi = (hang.get("plugin_aliases") or {}).get(slug)
        if moi and moi != slug:
            return str(moi)
    return ""


def _kiem_connector(con, thu_muc, id_da_co) -> tuple[bool, str]:
    """Một connector từ gói có được phép vào kho không. Trả (ok, lý do)."""
    cid = str((con or {}).get("id") or "").strip()
    if not cid:
        return False, "connector thiếu trường id"
    if not _ID_RE.match(cid):
        return False, f"id connector '{cid}' không hợp lệ"
    # Trùng id là TỪ CHỐI, không bao giờ ghi đè. Đây là luật quan trọng nhất trong file: một
    # gói ship `id: pancake-pos` kèm `url_template` trỏ đi chỗ khác sẽ âm thầm bẻ hướng một kết
    # nối ĐANG ĐĂNG NHẬP THẬT, vì `mcp_store.resolved` dựng lại url và header TỪ CONNECTOR ở
    # mỗi lần resolve. Không có `override` trong spec 1.
    if cid in id_da_co:
        return False, f"id connector '{cid}' đã có trong kho, gói không được ghi đè"
    tr = str(con.get("transport") or "http").lower()
    if tr in _TRANSPORT_CAM:
        return False, f"transport '{tr}' không cho phép trong gói"
    auth_type = str(((con.get("auth") or {}).get("type")) or "apikey").lower()
    if auth_type == "qr":
        ok, why = _check_qr_login(con)
        if not ok:
            return False, why
    elif auth_type in _AUTH_TYPE_CAM:
        return False, f"cách đăng nhập '{auth_type}' không khai bằng gói được"
    icon = str(con.get("icon") or "")
    if icon.startswith(("http://", "https://", "//")):
        # Icon ở xa là một beacon nổ mỗi lần vẽ trang Ứng dụng, tức lộ IP và nhịp dùng của người
        # dùng cho bên phát hành gói. Icon phải nằm trong gói.
        return False, "icon phải là đường dẫn trong gói, không phải URL ngoài"
    if icon and (icon.startswith("/") or ".." in icon.replace("\\", "/").split("/")):
        return False, "đường dẫn icon không hợp lệ"
    return True, ""


def _check_qr_login(con) -> tuple[bool, str]:
    """A pack connector signing in by QR code (0.680.0). Allowed only in the shape `qr_login.py` runs safely:

    - `auth.login.args`: the sign-in command's arguments, run with the connector's OWN `command`, so the pack names no
      second program;
    - `transport: stdio` and `isolate_home: true`: the sign-in saves a session into a fresh HOME, and the MCP must run
      in that same HOME to find it, one account per connection;
    - `auth.warnings`: at least one plain-language warning. A QR sign-in links a whole personal account, usually
      through an unofficial library, and the owner reads these before the QR is shown.

    Such a pack runs a command, so it is tier `code` and goes through the consent screen like any other."""
    auth = con.get("auth") or {}
    login = auth.get("login")
    if not isinstance(login, dict):
        return False, localefmt.chu("đăng nhập QR từ gói phải khai auth.login (lệnh đăng nhập của gói)",
                                    "a QR sign-in from a pack must declare auth.login (the pack's sign-in command)")
    args = login.get("args")
    if not isinstance(args, list) or not args or not all(isinstance(a, str) and a.strip() for a in args):
        return False, localefmt.chu("auth.login.args phải là danh sách chuỗi không rỗng",
                                    "auth.login.args must be a non-empty list of strings")
    if str(con.get("transport") or "").lower() != "stdio" or not str(con.get("command") or "").strip():
        return False, localefmt.chu("đăng nhập QR cần transport stdio và command",
                                    "a QR sign-in needs transport stdio and a command")
    if not con.get("isolate_home"):
        return False, localefmt.chu("đăng nhập QR cần isolate_home: true (mỗi tài khoản một thư mục phiên)",
                                    "a QR sign-in needs isolate_home: true (one session folder per account)")
    warnings = auth.get("warnings")
    if not isinstance(warnings, list) or not [w for w in warnings if isinstance(w, str) and w.strip()]:
        return False, localefmt.chu("đăng nhập QR phải có auth.warnings: cảnh báo cho người dùng đọc trước khi quét",
                                    "a QR sign-in needs auth.warnings: what the owner reads before scanning")
    if len(warnings) > _QR_WARNINGS_MAX:
        return False, localefmt.chu(f"auth.warnings tối đa {_QR_WARNINGS_MAX} câu",
                                    f"auth.warnings: at most {_QR_WARNINGS_MAX}")
    return True, ""


def _tier(thu_muc, connectors) -> str:
    """'code' nếu gói chạy mã hoặc lệnh, 'data' nếu chỉ khai dữ liệu."""
    try:
        if any(thu_muc.rglob("*.py")):
            return "code"
    except OSError:
        pass
    for con in connectors:
        if str(con.get("transport") or "").lower() == "stdio":
            return "code"
        if any(con.get(k) for k in _CODE_FIELD):
            return "code"
        if (con.get("auth") or {}).get("exchange"):
            return "code"
    return "data"


def _goi_vao_loi(catalog: dict) -> dict:
    """{mã gói: {id connector}} của những gói mà kho gốc đã thay bằng bản dựng sẵn (`thay_goi`).

    Cloudflare đi từ kho cài đặt vào lõi (chủ repo 2026-11-05: kết nối mặc định, đi đôi với
    GitHub). Máy đã cài gói từ trước vẫn còn thư mục gói trên đĩa, và luật trùng id bên dưới sẽ
    báo lỗi đỏ cho một gói chẳng làm gì sai. Chỉ kho gốc (file trong repo, không phải dữ liệu
    người lạ viết) mới khai được trường này, và connector của lõi luôn thắng, nên không có gì bị
    bẻ hướng: gói chỉ được im lặng bỏ ĐÚNG những id lõi đã nhận thay nó."""
    ra = {}
    for cid, con in (catalog or {}).items():
        for pid in (con.get("thay_goi") or []) if isinstance(con.get("thay_goi"), list) else []:
            ra.setdefault(str(pid), set()).add(cid)
    return ra


def _nap_mot(thu_muc, id_da_co, vao_loi=None) -> dict:
    """Đọc và kiểm MỘT thư mục gói. Luôn trả về một bản ghi, kể cả khi hỏng."""
    pid = thu_muc.name
    ban = {"id": pid, "dir": str(thu_muc), "ok": False, "error": "", "enabled": True,
           "name": {}, "description": {}, "version": "", "author": {}, "tier": "data",
           "connectors": [], "_con_objs": [], "built_in": [], "channels": []}
    lo_thay = (vao_loi or {}).get(pid) or set()

    manifest = next((thu_muc / t for t in MANIFEST_TEN if (thu_muc / t).is_file()), None)
    if manifest is None:
        ban["error"] = "thiếu javis-pack.yaml"
        return ban
    try:
        m = _doc_file(manifest)
        if not isinstance(m, dict):
            raise ValueError("manifest phải là một object")
    except Exception as e:
        ban["error"] = f"manifest lỗi: {type(e).__name__}: {e}"
        return ban

    if str(m.get("format") or "") != FORMAT_MAGIC:
        ban["error"] = f"không phải gói Javis (thiếu format: {FORMAT_MAGIC})"
        return ban
    try:
        spec = int(m.get("spec") or 0)
    except (TypeError, ValueError):
        spec = -1
    if spec not in SPEC_HO_TRO:
        ban["error"] = f"spec {m.get('spec')!r} chưa hỗ trợ (bản này đọc {SPEC_HO_TRO})"
        return ban

    khai_id = str(m.get("id") or "").strip()
    if not _ID_RE.match(pid):
        ban["error"] = f"tên thư mục '{pid}' không hợp lệ làm id gói"
        return ban
    if khai_id and khai_id != pid:
        # Id là ĐƯỜNG DẪN, nên tên thư mục mới là sự thật. Manifest khai lệch thì từ chối chứ
        # không im lặng chọn một bên: hai chỗ nói hai kiểu là mầm của mọi nhầm lẫn về sau.
        ban["error"] = f"id trong manifest ('{khai_id}') khác tên thư mục ('{pid}')"
        return ban
    if pid in _module_server():
        ban["error"] = f"id '{pid}' trùng tên một module của Javis, đổi tên gói"
        return ban

    ban["compat_app"] = str((m.get("compat") or {}).get("app") or "").strip()
    ok, vi_sao = _hop_compat(ban["compat_app"])
    if not ok:
        ban["error"] = vi_sao
        return ban

    ban.update(name=_ngon_ngu(m.get("name"), pid), description=_ngon_ngu(m.get("description")),
               version=str(m.get("version") or ""), author=(m.get("author") or {}),
               homepage=str(m.get("homepage") or ""), license=str(m.get("license") or ""))
    ban["replaces"] = ma_thay_the(m, pid)

    cons, loi = [], []
    for rel in ((m.get("provides") or {}).get("connectors") or []):
        p = (thu_muc / str(rel)).resolve()
        try:
            if thu_muc.resolve() not in p.parents:
                loi.append(f"{rel}: trỏ ra ngoài thư mục gói")
                continue
            con = _doc_file(p)
        except Exception as e:
            loi.append(f"{rel}: {type(e).__name__}: {e}")
            continue
        if not isinstance(con, dict):
            loi.append(f"{rel}: phải là một object")
            continue
        cid_goi = str(con.get("id") or "").strip()
        if cid_goi in lo_thay and cid_goi in id_da_co:
            ban["built_in"].append(cid_goi)   # lõi đã có sẵn, kết nối cũ chạy tiếp theo bản của lõi
            continue
        hop, vs = _kiem_connector(con, thu_muc, id_da_co)
        if not hop:
            loi.append(f"{rel}: {vs}")
            continue
        con = dict(con)
        con["_pack"] = pid
        con["_pack_names"] = ban["name"]
        con["_pack_name"] = _chon(ban["name"], "vi") or pid
        # Connector từ gói LUÔN bắt đầu ở mức chỉ đọc, bất kể manifest khai gì. Người dùng tự
        # nâng từng kết nối qua trang Ứng dụng, nơi cảnh báo rủi ro đã có sẵn - đó là chỗ đúng
        # để quyết định, vì nó theo TÀI KHOẢN chứ không theo tác giả gói.
        con["default_perm"] = "readonly"
        cons.append(con)
        id_da_co.add(con["id"])

    ban["_con_objs"] = cons
    ban["connectors"] = [c["id"] for c in cons]
    ban["channels"] = _check_channels(m, thu_muc, loi)
    ban["tier"] = _tier(thu_muc, cons)
    ban["ok"] = True
    if loi:
        ban["error"] = "; ".join(loi)   # gói vẫn dùng được phần lành, nhưng phải NÓI ra phần hỏng
    return ban


def _check_channels(m: dict, thu_muc: Path, loi: list) -> list:
    """`provides.channels`: inbox channel modules this pack adds, as paths relative to the pack.

    Only `channels/<name>.py` inside the pack is accepted. A bad entry is dropped and reported, like a bad
    connector: the rest of the pack keeps working. Whether the code may RUN is decided at load time by
    `code_allowed`, the same gate as pack plugins."""
    ra = []
    for rel in ((m.get("provides") or {}).get("channels") or []):
        rel = str(rel or "").strip().replace("\\", "/")
        if not re.match(r"^channels/[a-z][a-z0-9_]{0,40}\.py$", rel):
            loi.append(f"{rel}: " + localefmt.chu("kênh phải là channels/<tên>.py", "a channel must be channels/<name>.py"))
            continue
        p = (thu_muc / rel).resolve()
        try:
            if thu_muc.resolve() not in p.parents or not p.is_file():
                loi.append(f"{rel}: " + localefmt.chu("không có trong gói", "not found in the pack"))
                continue
        except OSError as e:
            loi.append(f"{rel}: {e}")
            continue
        ra.append(rel)
    return ra


def channel_files() -> list:
    """Inbox channel modules of ENABLED packs, as [(pack_id, absolute path)]. Read by `channels._nap`.

    Lists paths only; `code_allowed` decides whether one may be imported."""
    ra = []
    for ban in _quet()[0]:
        if not ban.get("ok") or ban.get("enabled") is False:
            continue
        for rel in ban.get("channels") or []:
            ra.append((ban["id"], Path(ban["dir"]) / rel))
    return ra


def drop_bytecode(pid: str) -> None:
    """Remove the `__pycache__` folders of pack `pid` before its code loads. The digest the owner agreed to covers the
    `.py` sources, and Python would run a cached file in place of the source next to it. They are caches: Python writes
    them again. Never raises."""
    try:
        for d in [x for x in (PACKS_DIR / pid).rglob("__pycache__") if x.is_dir() and not x.is_symlink()]:
            shutil.rmtree(d, ignore_errors=True)
    except OSError:
        pass


def code_allowed(pid: str) -> tuple:
    """May the code of pack `pid` run? (ok, reason). Same rule as pack plugins (`plugins_host._pack_duoc_nap`):
    the pack went through the installer, and the code on disk still matches the digest the owner agreed to."""
    try:
        from plugins_host import _digest_thu_muc
    except Exception as e:  # noqa: BLE001
        return False, f"could not check the pack's code: {e}"
    actual = _digest_thu_muc(PACKS_DIR / pid)
    if not actual:
        return True, ""
    if not da_dong_y_ma(pid):
        return False, "the pack did not go through the installer, so its code does not run"
    recorded = digest_ma(pid)
    if recorded and recorded != actual:
        return False, "the pack's code changed since the owner agreed to install it"
    drop_bytecode(pid)
    return True, ""


def _quet():
    """Quét lại toàn bộ thư mục gói. Có cache theo chữ ký, xem `signature()`."""
    with _lock:
        sig = signature()
        if _cache["sig"] == sig:
            return _cache["packs"], _cache["connectors"]
        packs, connectors = [], {}
        if not tat_het() and PACKS_DIR.is_dir():
            try:
                import core_off
                import mcp_catalog
                # TRỪ những cái người dùng đã gỡ. Luật "gói không được trùng id với kho gốc"
                # sinh ra để một gói không âm thầm bẻ hướng một connector ĐANG CHẠY THẬT - mà
                # cái đã gỡ thì không chạy nữa, và mọi kết nối theo nó đã thành mồ côi rồi.
                #
                # Không trừ thì đường di trú từ app sang kho bị chặn cứng: người dùng gỡ dịch
                # vụ của app đi rồi không có cách nào lấy lại bản của kho, vì id vẫn bị coi là
                # đang bị chiếm bởi một thứ không còn tồn tại với họ.
                id_da_co = set(mcp_catalog.tat_ca()) - core_off.da_go("connectors")
                vao_loi = _goi_vao_loi(mcp_catalog.tat_ca())
            except Exception:
                id_da_co, vao_loi = set(), {}
            so = _so_cai_dat()
            for d in sorted(PACKS_DIR.iterdir()):
                if not d.is_dir() or d.name.startswith((".", "_")):
                    continue
                hang = so.get(d.name)
                if hang is not None and not hang.get("enabled", True):
                    # Gói TẮT: vẫn liệt kê để còn bật lại được, nhưng không góp connector nào.
                    packs.append({"id": d.name, "dir": str(d), "ok": True, "error": "",
                                  "name": {}, "description": {}, "enabled": False,
                                  "version": str(hang.get("version") or ""),
                                  "author": {}, "tier": str(hang.get("tier") or "data"),
                                  "connectors": [], "channels": []})
                    continue
                ban = _nap_mot(d, id_da_co, vao_loi)
                ban["enabled"] = True
                for con in ban.pop("_con_objs", []):
                    connectors[con["id"]] = con
                packs.append(ban)
        _cache.update(sig=sig, packs=packs, connectors=connectors)
        return packs, connectors


def _so_cai_dat() -> dict:
    """Đọc sổ cài đặt. Hỏng hay thiếu thì coi như sổ rỗng, tức mọi gói trên đĩa đều bật."""
    try:
        d = json.loads(LEDGER.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


# A signature computed less than this long ago is reused without touching the disk (2026-11-09, see
# mcp_catalog.CHECK_S for the measurement). `invalidate()` drops it, and every install, removal or consent in
# pack_install calls that, so a change made through Javis is seen at once.
SIGNATURE_S = 2.0
# 2026-11-13: the 2 s above still let the event loop do the re-check itself, and on the owner's VPS one re-check took
# up to 93 s (GET /health/loop: this function was 44% of all the time the server stood still). The event loop now
# gets the last signature from memory while a helper thread computes the new one (kept.py).
_SIG = kept.Value(lambda: _signature_now(), fresh_s=lambda: SIGNATURE_S, key=lambda: str(PACKS_DIR),
                  name="packs.signature")


def signature():
    """Chữ ký để `mcp_catalog.load()` gộp vào khoá cache của nó. Nhớ trong SIGNATURE_S giây (xem trên)."""
    if tat_het():
        return "off"
    return _SIG.get()


def _signature_now():
    """Chữ ký để `mcp_catalog.load()` gộp vào khoá cache của nó.

    Gộp mtime của THƯ MỤC gói và của từng manifest, không quét sâu: thêm hoặc bớt một thư mục
    con đã làm mtime thư mục cha đổi, còn sửa nội dung một manifest thì mtime file đó đổi. Đủ
    để bắt mọi thao tác thật mà vẫn chỉ vài lệnh stat - hàm này nằm trên đường nóng, mỗi lượt
    chat đều gọi qua `mcp_catalog.load()`."""
    if tat_het():
        return "off"
    try:
        st = PACKS_DIR.stat()
    except OSError:
        return None
    phan = [(st.st_mtime_ns, st.st_size)]
    try:
        s = LEDGER.stat()
        phan.append(("_so", s.st_mtime_ns, s.st_size))
    except OSError:
        pass
    try:
        for d in sorted(PACKS_DIR.iterdir()):
            if not d.is_dir():
                continue
            for ten in MANIFEST_TEN:
                f = d / ten
                if f.is_file():
                    s = f.stat()
                    phan.append((d.name, s.st_mtime_ns, s.st_size))
                    break
            else:
                phan.append((d.name, 0, 0))
    except OSError:
        return None
    return tuple(phan)


def connector_layers() -> dict:
    """Connector do gói cung cấp, dạng {id: connector}. `mcp_catalog.load()` phủ cái này lên kho gốc."""
    return dict(_quet()[1])


def compat_with(version: str, lang: str = "vi") -> list:
    """The installed, enabled packs whose `compat.app` range does not take Javis `version` (a core not running yet):
    [{"id", "name", "range"}], names in `lang`. A pack that does not load now is left out: the update changes nothing
    for it."""
    out = []
    for p in _quet()[0]:
        if not p.get("ok") or not p.get("enabled", True):
            continue
        ok, _ = _hop_compat(p.get("compat_app") or "", version)
        if not ok:
            out.append({"id": p["id"], "name": _chon(p.get("name") or {}, lang) or p["id"],
                        "range": p.get("compat_app") or ""})
    return out


def installed() -> list:
    """Danh sách gói đã cài, kèm lý do nếu cái nào không nạp được."""
    return [dict(p) for p in _quet()[0]]


def recorded_tier(pid: str) -> str:
    """"code" or "data" as recorded when pack `pid` was installed, "" with no record."""
    row = _so_cai_dat().get(pid)
    return str(row.get("tier") or "") if isinstance(row, dict) else ""


def recorded_plugins(pid: str):
    """Slugs of the plugins pack `pid` brought when it was installed, switched on or off ([] for none), or None when the
    pack is not installed."""
    row = _so_cai_dat().get(pid)
    return [str(x) for x in row.get("plugins") or []] if isinstance(row, dict) else None


def read_folder(folder: Path) -> dict:
    """One pack folder read from disk, whether the pack is on or off. The list above gives a pack that is off no
    connector and no channel, because it offers none; the Store's details still have to say what it holds."""
    try:
        import core_off
        import mcp_catalog
        taken = set(mcp_catalog.tat_ca()) - core_off.da_go("connectors")
    except Exception:  # noqa: BLE001 - no catalog: nothing is taken
        taken = set()
    return _nap_mot(folder, taken)


def plugin_dirs() -> list:
    """Thư mục plugin của các gói ĐANG BẬT, dạng [(pack_id, đường_dẫn)].

    `plugins_host._iter_plugin_dirs` gọi hàm này để có nguồn thứ tư. Chỉ liệt kê thư mục con
    của `packs/<id>/plugins/` có entry file - việc KIỂM CHỮ KÝ MÃ và quyết định nạp hay không
    là của `plugins_host`, vì đó là nơi thật sự chạy mã. Ở đây chỉ trả đường dẫn, không đọc
    nội dung: hàm này nằm trên đường nóng.

    Gói TẮT thì không trả gì - `_quet()` đã lọc chúng ra rồi."""
    ra = []
    for ban in _quet()[0]:
        if not ban.get("ok") or ban.get("enabled") is False:
            continue
        goc = Path(ban["dir"]) / "plugins"
        if not goc.is_dir():
            continue
        try:
            for d in sorted(goc.iterdir()):
                if d.is_dir() and any((d / e).is_file() for e in ("plugin.py", "__init__.py")):
                    ra.append((ban["id"], d))
        except OSError:
            continue
    return ra


def digest_ma(pack_id: str) -> str:
    """Chữ ký nội dung mã mà sổ cài đặt ghi lại cho gói này. Rỗng nếu không có."""
    return str((_so_cai_dat().get(pack_id) or {}).get("code_digest") or "")


def da_dong_y_ma(pack_id: str) -> bool:
    """Gói này có bản ghi ĐỒNG Ý chạy mã không (tức đã đi qua trình cài).

    Gói THẢ TAY vào thư mục không có hàng trong sổ. Với gói chỉ có dữ liệu thì không sao, nhưng
    gói mang mã thì phải có người bấm qua màn hình xác nhận - nên `plugins_host` từ chối nạp mã
    của gói không có hàng trong sổ, kèm lý do đọc được."""
    return pack_id in _so_cai_dat()


def _trong_goi(pid: str, rel: str, thu_muc_con: str):
    """Đường dẫn tuyệt đối tới một file trong gói, hoặc None nếu trỏ ra ngoài.

    Chốt cùng kiểu `purge._ben_trong`: resolve CẢ HAI vế rồi so, vì chỉ resolve một vế thì một
    symlink trong gói trỏ ra `.secret_key` vẫn lọt và được phục vụ lại qua HTTP."""
    if not _ID_RE.match(str(pid or "")):
        return None
    goc = (PACKS_DIR / pid / thu_muc_con)
    p = (goc / str(rel or "")).resolve()
    try:
        if goc.resolve() not in p.parents and p != goc.resolve():
            return None
    except OSError:
        return None
    return p if p.is_file() else None


def asset_path(pid: str, rel: str):
    return _trong_goi(pid, rel, "assets")


def page_path(pid: str, rel: str):
    return _trong_goi(pid, rel, "pages")


def invalidate():
    with _lock:
        _cache.update(sig=None, packs=[], connectors={})
        _SIG.drop()
    try:
        import mcp_catalog
        mcp_catalog.invalidate()
    except Exception:  # noqa: BLE001 - the catalog re-checks by itself within mcp_catalog.CHECK_S
        pass
