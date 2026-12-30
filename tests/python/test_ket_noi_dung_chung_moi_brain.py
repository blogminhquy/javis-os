"""Kết nối MCP là của CẢ Javis, dùng chung cho mọi brain - và model phải được nói vậy. Một ngoại lệ: kết nối do người
quản trị một brain tạo cho brain đó (khoá `brains` trong bản ghi) chỉ dùng trong brain ấy.

    python tests/run.py ket_noi_dung_chung_moi_brain      (KHÔNG mạng)

Vụ 02/09: ở brain "Ngọc Thu Phạm", Javis không thấy tool POS Làng Chài Xưa rồi kết luận
"nguồn có trong kho chung nhưng chưa được gắn vào brain này", còn bảo người dùng vào trang Kết
nối tìm mục "gắn nguồn có sẵn cho brain" - một mục không tồn tại. Nó còn ghi kết luận sai đó
vào bộ nhớ dài hạn, nên lần sau càng tin.

Sự thật trong code: hub dựng tool từ mcp_store.resolved() cho MỌI vault như nhau. Kết nối của chủ
máy không mang khoá `brains`, nên không thấy tool chỉ có hai lý do: nguồn đang tắt, hoặc nguồn hỏng
lúc dò. File này canh (1) kết nối không có `brains` tới mọi brain y như trước, không một việc thừa,
(2) javis_connections nói ra hai lý do đó thay vì để model tự bịa lý do thứ ba, (3) từ 2026-12-30:
kết nối có `brains` chỉ tới đúng brain đó, không đổi tên tool của kết nối chung, và một bản ghi hỏng
thì không tới đâu cả chứ không tới mọi nơi.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import sys
import tempfile

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-mcpchung-"))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import mcp_hub  # noqa: E402
import mcp_store  # noqa: E402

_fails = []


def check(name, cond, them=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(them) + "]") if them and not cond else ""))
    if not cond:
        _fails.append(name)


# ---- 1. Kiến trúc: kết nối chung không bị lọc theo brain ----------------------
_hub = (SERVER / "mcp_hub.py").read_text(encoding="utf-8")
_disc = _hub.split("async def discover_all(", 1)[1].split("\ndef registry_inventory(", 1)[0]
check("CANARY: hub lấy MỌI kết nối đang bật cho mọi vault (không lọc theo brain)",
      # 0.64.16: lời gọi chạy qua asyncio.to_thread (không chặn loop), nên nhận cả hai dạng.
      ("mcp_store.resolved(enabled_only=True)" in _disc
       or "asyncio.to_thread(mcp_store.resolved, enabled_only=True)" in _disc)
      and "brain" not in _disc.split("conns = ")[1].split("\n")[0])
check("CANARY: bộ lọc duy nhất theo brain là mcp_store.for_brain, ngay sau đó",
      _disc.count("asyncio.to_thread(mcp_store.for_brain, conns,") == 1)


def _khong_duoc_goi():
    raise AssertionError("kết nối chung thì không ai được hỏi tên brain")


_chung = [{"id": "a", "label": "Chung"}, {"id": "b", "label": "Chung 2", "enabled": False}]
check("CANARY: toàn kết nối chung thì for_brain trả lại đúng danh sách đó, không hỏi gì thêm",
      mcp_store.for_brain(_chung, _khong_duoc_goi) is _chung and mcp_store.brains_of(_chung[0]) is None)
check("sửa kết nối không bao giờ đổi được brain của nó",
      "brains" not in (SERVER / "mcp_store.py").read_text(encoding="utf-8").split("def update_connection", 1)[1].split("\ndef ", 1)[0])
check("CANARY: trang Ứng dụng không có mục 'gắn nguồn cho brain' (mục đó không tồn tại)",
      "gắn nguồn" not in (ROOT / "dashboard" / "console.js").read_text(encoding="utf-8"))

# ---- 2. javis_connections nói đúng bệnh ----------------------------------------
cid, err = mcp_store.add_connection("custom", {"label": "POS Thử", "url": "http://127.0.0.1:1/mcp"})
check("dựng được một kết nối thử", bool(cid), err)
check("kết nối tạo như trước nay không mang khoá brains, ở bản ghi lẫn ở danh sách",
      "brains" not in mcp_store.get_connection(cid) and "brains" not in mcp_store._load()["connections"][-1])
ra = json.loads(mcp_hub._connections_json())
check("phần tử đầu là ghi chú cho model", "ghi_chu" in ra[0])
check("ghi chú nói kết nối dùng chung cho MỌI brain", "MỌI brain" in ra[0]["ghi_chu"])
check("và cấm nói 'gắn nguồn vào brain'", "gắn nguồn vào brain" in ra[0]["ghi_chu"])
rec = next(r for r in ra if r.get("label") == "POS Thử")
check("kết nối đang bật, chưa có lỗi thì không bị dán trạng thái xấu",
      rec.get("trang_thai") in (None, "ổn"), rec.get("trang_thai"))
# Nguồn không dò được: phải nói THẲNG là nguồn hỏng, kèm việc cần làm.
ra2 = json.loads(mcp_hub._connections_json(bo_qua={cid}))
rec2 = next(r for r in ra2 if r.get("label") == "POS Thử")
check("CANARY: nguồn dò hụt thì trạng thái nói nguồn đang hỏng, không phải chưa gắn brain",
      "KHÔNG DÒ ĐƯỢC" in rec2.get("trang_thai", "") and "Ứng dụng" in rec2.get("trang_thai", ""),   # 2026-12-14: the page is named Apps
      rec2.get("trang_thai"))
mcp_store.toggle_connection(cid)
ra3 = json.loads(mcp_hub._connections_json())
rec3 = next(r for r in ra3 if r.get("label") == "POS Thử")
check("nguồn đang tắt thì nói đang tắt và bật lại là mọi brain dùng được",
      "ĐANG TẮT" in rec3.get("trang_thai", "") and "mọi brain" in rec3.get("trang_thai", ""))
mcp_store.toggle_connection(cid)

# ---- 3. Kết nối làm riêng cho một brain (2026-12-30) ---------------------------
mcp_hub._vault_brain = lambda root: {"/b/shop": "Shop", "/b/kho": "Kho"}.get(str(root or ""), "")
truoc = [(r["id"], r["namespace"]) for r in mcp_store.resolved()]
rieng, err = mcp_store.add_connection("custom", {"label": "Kho riêng", "url": "http://127.0.0.1:1/mcp",
                                                "brains": ["Shop"]})
check("dựng được một kết nối riêng", bool(rieng), err)
hong, _ = mcp_store.add_connection("custom", {"label": "Hỏng", "url": "http://127.0.0.1:1/mcp", "brains": []})


def _thay(root):
    return [r.get("label") for r in json.loads(mcp_hub._connections_json(vault_root=root))[1:]]


check("CANARY: brain của nó thấy, brain khác và việc không có brain thì không",
      "Kho riêng" in _thay("/b/shop") and "Kho riêng" not in _thay("/b/kho") and "Kho riêng" not in _thay(None))
check("kết nối chung vẫn thấy ở mọi nơi", all("POS Thử" in _thay(x) for x in ("/b/shop", "/b/kho", None)))
check("CANARY: khoá brains rỗng là không brain nào, không phải mọi brain",
      all("Hỏng" not in _thay(x) for x in ("/b/shop", "/b/kho", None)))
check("ids_of_brain chỉ kể kết nối riêng của brain đó", mcp_store.ids_of_brain("Shop") == [rieng]
      and mcp_store.ids_of_brain("Kho") == [] and mcp_store.ids_of_brain("") == [])
check("kết nối riêng không đổi tên tool của kết nối chung",
      [(r["id"], r["namespace"]) for r in mcp_store.resolved() if "brains" not in r] == truoc)
check("nó nói rõ mình là của riêng brain này",
      any(r.get("label") == "Kho riêng" and "riêng" in r.get("pham_vi", "")
          for r in json.loads(mcp_hub._connections_json(vault_root="/b/shop"))[1:]))
check("file cấu hình chung cho mọi brain không có nó", "Kho riêng" not in str(mcp_store.servers_for_client()))

check("mô tả tool javis_connections cũng nói dùng chung cho mọi brain",
      "DÙNG CHUNG cho mọi brain" in _hub)
check("danh sách nguồn dò hụt được đưa vào javis_connections",
      "_connections_json(include_ambient, hidden, bo_qua," in _hub)

print()
if _fails:
    print(f"ĐỎ {len(_fails)} mục: " + "; ".join(_fails))
    raise SystemExit(1)
print("Tất cả xanh.")
