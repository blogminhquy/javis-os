"""Kho gói: tải từ mạng phải không bao giờ trỏ vào trong nhà, và kho hỏng thì hỏng tử tế.

    python tests/run.py kho_goi

Không cần pytest, KHÔNG chạm mạng thật (mọi lần tải đều thay bằng hàm giả).

Đây là đường đầu tiên trong Javis mà SERVER TỰ ĐI GỌI một địa chỉ nó không nghĩ ra, tức bề mặt
SSRF đầu tiên. Rất cụ thể: `mcp_hub` đặt hub ở `http://127.0.0.1:7777/hub/mcp` và hub cầm toàn
bộ khoá của người dùng; trên máy ảo đám mây thì `169.254.169.254` trả credential của chính máy
đó. Nên phần lớn test này canh đúng một câu hỏi: có địa chỉ nào lọt vào trong nhà không.

Ba nhóm:

1. **Chốt địa chỉ.** Chỉ https, chỉ cổng 443, và kiểm theo ĐỊA CHỈ ĐÃ PHÂN GIẢI chứ không theo
   tên máy - một tên công khai vẫn phân giải được về địa chỉ nội bộ.
2. **Chuyển hướng.** Kiểm lại ở MỖI chặng. Một tên miền lành trả 302 sang metadata là đường
   vòng kinh điển, và chốt ở chặng đầu không bảo vệ được gì.
3. **Kho là dữ liệu không tin được.** Cắt độ dài, ép kiểu, bỏ trường lạ; hỏng thì suy biến về
   cache hoặc trạng thái rỗng, không bao giờ ném một cục lỗi.
"""
from _paths import ROOT, SERVER, DASHBOARD  # noqa: E402,F401
import asyncio
import json
import sys
import tempfile
from urllib.parse import urlparse
import time
from pathlib import Path

import packs_fetch
import packs_store

_fails = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        _fails.append(name)


# ─────────────── 1. Chốt địa chỉ ───────────────
CAM = [
    ("http thường", "http://vi-du.dev/x.zip", "https"),
    ("loopback bằng IP", "https://127.0.0.1/x.zip", "nội bộ"),
    ("loopback bằng tên", "https://localhost/x.zip", "nội bộ"),
    ("dải riêng 10.x", "https://10.0.0.1/x.zip", "nội bộ"),
    ("dải riêng 192.168.x", "https://192.168.1.1/x.zip", "nội bộ"),
    ("metadata máy ảo đám mây", "https://169.254.169.254/latest/meta-data", "nội bộ"),
    ("loopback IPv6", "https://[::1]/x.zip", "nội bộ"),
    ("cổng lạ", "https://vi-du.dev:8080/x.zip", "cổng 443"),
    ("thiếu tên máy", "https:///x.zip", "tên máy"),
    ("giao thức file", "file:///etc/passwd", "https"),
]
for ten, url, dau in CAM:
    try:
        packs_fetch.kiem_dia_chi(url)
        check(f"chặn: {ten}", False)
    except packs_fetch.LoiTai as e:
        check(f"chặn: {ten}", dau in str(e))

try:
    packs_fetch.kiem_dia_chi("https://raw.githubusercontent.com/x/y/main/a.json")
    check("cho qua địa chỉ công cộng bình thường", True)
except packs_fetch.LoiTai as e:
    check("cho qua địa chỉ công cộng bình thường: " + str(e), False)

# Địa chỉ IPv4 ánh xạ trong IPv6 phải bị bắt như chính nó, nếu không thì ::ffff:127.0.0.1 lọt.
check("::ffff:127.0.0.1 bị coi là nội bộ", packs_fetch._dia_chi_cam("::ffff:127.0.0.1"))
check("chuỗi không phải IP thì coi như cấm", packs_fetch._dia_chi_cam("khong-phai-ip"))
check("IP công cộng thì cho qua", not packs_fetch._dia_chi_cam("1.1.1.1"))

# ─────────────── 2. Rút gọn địa chỉ kho GitHub ───────────────
check("owner/repo@nhánh thành URL tải",
      packs_fetch.url_zip_github("acme/goi@v1").endswith("/zip/refs/heads/v1"))
check("thiếu nhánh thì mặc định main",
      packs_fetch.url_zip_github("acme/goi").endswith("/zip/refs/heads/main"))
check("https giữ nguyên",
      packs_fetch.url_zip_github("https://a.dev/x.zip") == "https://a.dev/x.zip")
for xau in ("", "linh tinh", "ftp://a.dev/x.zip"):
    try:
        packs_fetch.url_zip_github(xau)
        check(f"từ chối địa chỉ vô nghĩa: {xau!r}", False)
    except packs_fetch.LoiTai:
        check(f"từ chối địa chỉ vô nghĩa: {xau!r}", True)

# ─────────────── 3. Kho: làm sạch dữ liệu người khác viết ───────────────
ban = packs_store._lam_sach({
    "id": "acme.x", "name": "Tên trần", "description": {"vi": "a" * 900},
    "version": "1.0.0", "tier": "linh tinh", "verified": "có",
    "download": {"url": "goi.zip", "sha256": "ab", "size": "12"},
    "truong_la": "PHẢI BỊ BỎ", "author": {"name": "A" * 200, "email": "bo@di"},
})
check("bậc lạ bị ép về data (không tin lời khai)", ban["tier"] == "data")
check("verified ép thành bool", ban["verified"] is True)
check("mô tả bị cắt theo trần", len(ban["description"]["vi"]) == packs_store.MAX_MO_TA)
check("tên trần thành map đa ngôn ngữ", ban["name"] == {"en": "Tên trần"})
check("trường lạ bị bỏ", "truong_la" not in ban)
check("trường lạ trong author cũng bị bỏ", set(ban["author"]) == {"name"})
check("size không phải số thì về 0",
      packs_store._lam_sach({"download": {"size": "abc"}})["download"]["size"] == 0)
# Logo trên thẻ: bộ đọc giữ `icon`, còn `lay()` chỉ ghép đường dẫn tương đối cùng host với
# index và chỉ nhận ảnh. Thẻ về ô chữ cái chứ KHÔNG BAO GIỜ vẽ ảnh từ host lạ.
check("bộ đọc giữ lại icon để lưới vẽ logo",
      packs_store._lam_sach({"id": "a", "icon": "packs/a/assets/a.png"})["icon"] == "packs/a/assets/a.png")
# Recommended repos (0.370.0): `upstream` becomes a github.com link on the card, so only a plain owner/name passes.
up = packs_store._lam_sach({"id": "a", "upstream": {"repo": "remotion-dev/skills", "ref": "main",
                                                   "commit": "30d4553ecd46fbc5212fd0ff006ae43af522158b",
                                                   "synced": "2026-10-28", "extra": "x"}})["upstream"]
check("upstream keeps repo, ref, commit and date", up == {"repo": "remotion-dev/skills", "ref": "main",
      "commit": "30d4553ecd46fbc5212fd0ff006ae43af522158b", "synced": "2026-10-28"})
for bad in ("https://evil.dev/x", "a/b/c", "javascript:alert(1)", "../x", "a/..", "", None):
    check(f"upstream with a repo that is not owner/name is dropped: {bad!r}",
          packs_store._lam_sach({"id": "a", "upstream": {"repo": bad}})["upstream"] == {})
odd = packs_store._lam_sach({"id": "a", "upstream": {"repo": "a/b", "commit": "<b>", "synced": "hôm qua",
                                                    "ref": "x y"}})["upstream"]
check("odd commit, date and ref are blanked, the repo stays", odd == {"repo": "a/b", "ref": "", "commit": "", "synced": ""})
check("a pack without upstream has an empty one", packs_store._lam_sach({"id": "a"})["upstream"] == {})
# 2026-12-14: the inbox channels an entry lists reach the page. "Update all" shows them on the pack's row and refuses
# a download with a channel that is not listed, so dropping the field here made it refuse every channel pack.
chan = packs_store._lam_sach({"id": "a", "provides": {"connectors": ["zernio"], "channels": ["zernio"],
                                                     "plugins": ["x"]}})["provides"]
check("provides keeps the connectors and the listed channels, nothing else",
      chan == {"connectors": ["zernio"], "channels": ["zernio"]})
check("an entry that lists no channel says so with an empty list",
      packs_store._lam_sach({"id": "a"})["provides"]["channels"] == [])
check("channel names are plain names only, capped in count",
      packs_store._lam_sach({"id": "a", "provides": {"channels": ["ok_1", "../x", "a b", 7, "<b>"] + ["c"] * 40}}
                            )["provides"]["channels"] == ["ok_1"] + ["c"] * 15)
check("a name with a trailing newline or written as a path is not a channel name",
      packs_store._lam_sach({"id": "a", "provides": {"channels": ["zernio\n", "channels/zernio.py", "zernio"]}}
                            )["provides"]["channels"] == ["zernio"])
check("channels that are not a list are dropped",
      packs_store._lam_sach({"id": "a", "provides": {"channels": "zernio"}})["provides"]["channels"] == [])

# ─────────────── 4. Kho: đọc, cache, và suy biến ───────────────
INDEX_TOT = json.dumps({
    "format": "javis-pack-index", "format_version": 1,
    "store": {"name": "Kho thử"},
    "packs": [
        {"id": "acme.a", "name": {"vi": "Gói A"}, "version": "1.0.0", "category": "sales",
         "icon": "https://a.dev/a.png",                                   # host lạ -> bỏ
         "download": {"url": "https://a.dev/a.zip", "sha256": "aa", "size": 10}},
        {"id": "acme.b", "name": {"vi": "Gói B"}, "version": "2.0.0",
         "icon": "packs/acme.b/assets/b.png",                             # tương đối -> ghép
         "download": {"url": "b.zip"}},
        {"id": "", "download": {"url": "https://a.dev/c.zip"}},          # thiếu id -> bỏ
        {"id": "acme.d"},                                                # thiếu chỗ tải -> bỏ
    ],
}).encode("utf-8")


def gia_tai(noi_dung=None, loi=None):
    async def _f(url, header=None, tran=None):
        if loi:
            raise loi
        return noi_dung
    return _f


with tempfile.TemporaryDirectory() as td:
    goc_cache, goc_tai = packs_store.CACHE, packs_fetch.tai
    packs_store.CACHE = Path(td) / "packs-store-cache.json"
    try:
        packs_fetch.tai = gia_tai(INDEX_TOT)
        d = asyncio.run(packs_store.lay(lam_moi=True))
        check("đọc được danh mục", d["ok"] and len(d["packs"]) == 2)
        check("bỏ mục thiếu id hoặc thiếu chỗ tải",
              {g["id"] for g in d["packs"]} == {"acme.a", "acme.b"})
        b = [g for g in d["packs"] if g["id"] == "acme.b"][0]
        check("địa chỉ tải tương đối được ghép với địa chỉ kho",
              b["download"]["url"].startswith("https://") and b["download"]["url"].endswith("b.zip"))
        a = [g for g in d["packs"] if g["id"] == "acme.a"][0]
        check("logo tương đối được ghép thành URL cùng host với index",
              b["icon"].startswith("https://") and b["icon"].endswith("/packs/acme.b/assets/b.png")
              and urlparse(b["icon"]).netloc == urlparse(packs_store.url_kho()).netloc)
        check("logo trỏ sang host lạ bị bỏ, thẻ về ô chữ cái", a["icon"] == "")
        check("có ghi cache xuống đĩa", packs_store.CACHE.is_file())

        # Lần sau còn hạn thì KHÔNG gọi mạng nữa.
        packs_fetch.tai = gia_tai(loi=RuntimeError("khong duoc goi"))
        d2 = asyncio.run(packs_store.lay())
        check("còn hạn thì dùng cache, không gọi mạng lại", d2["ok"] and not d2["stale"])

        # Hết hạn mà lấy mới thất bại -> vẫn vẽ được, nhưng PHẢI nói là số liệu cũ.
        c = json.loads(packs_store.CACHE.read_text(encoding="utf-8"))
        c["fetched_at"] = time.time() - packs_store.TTL - 10
        packs_store.CACHE.write_text(json.dumps(c), encoding="utf-8")
        d3 = asyncio.run(packs_store.lay())
        check("lấy mới hỏng mà còn cache thì vẫn vẽ được", d3["ok"] and d3["packs"])
        check("và NÓI RÕ là đang xem số liệu cũ", d3["stale"] is True and d3.get("error"))

        # Không cache, không mạng -> trạng thái rỗng, không ném lỗi.
        packs_store.CACHE.unlink()
        d4 = asyncio.run(packs_store.lay())
        check("không cache mà hỏng thì trả trạng thái rỗng, không nổ",
              d4["ok"] is False and d4["packs"] == [] and d4.get("error"))

        # Định dạng lạ.
        for raw, dau in (
            (b'{"format": "cai gi do", "packs": []}', "không phải danh mục"),
            (json.dumps({"format": "javis-pack-index", "format_version": 99,
                         "packs": []}).encode(), "mới hơn"),
            (b"khong phai json", ""),
        ):
            packs_fetch.tai = gia_tai(raw)
            r = asyncio.run(packs_store.lay(lam_moi=True))
            check(f"từ chối tệp không đúng định dạng ({dau or 'json hỏng'})",
                  r["ok"] is False and (not dau or dau in r.get("error", "")))
    finally:
        packs_store.CACHE, packs_fetch.tai = goc_cache, goc_tai

# ─────────────── 5. Canary trên mã nguồn ───────────────
src = (SERVER / "packs_fetch.py").read_text(encoding="utf-8")
check("KHÔNG để thư viện tự đi theo chuyển hướng (mất quyền kiểm giữa chừng)",
      "follow_redirects=False" in src)
check("kiểm lại địa chỉ ở MỖI chặng, không chỉ chặng đầu",
      src.count("kiem_dia_chi(hien)") >= 1 and "for _ in range(MAX_CHUYEN_HUONG" in src)
check("chặn theo địa chỉ ĐÃ PHÂN GIẢI, không theo tên máy",
      "getaddrinfo" in src and "is_global" in src)
check("kiểm MỌI địa chỉ tên máy phân giải ra, không chỉ cái đầu",
      "for x in thong_tin" in src)
check("trần dung lượng áp theo byte thật nhận được, không tin Content-Length",
      "Content-Length" in src and "aiter_bytes" in src)
check("nói thật về giới hạn còn lại (DNS rebinding)", "rebinding" in src.lower())

src_s = (SERVER / "packs_store.py").read_text(encoding="utf-8")
check("kho fetch ở phía server, không ở trình duyệt", "CORS" in src_s)
check("có trần số gói và trần độ dài", "MAX_GOI" in src_s and "MAX_MO_TA" in src_s)

src_r = (SERVER / "routes" / "packs.py").read_text(encoding="utf-8")
check("có endpoint đọc kho", '@router.get("/packs/store")' in src_r)
check("có endpoint tải từ địa chỉ", '@router.post("/packs/install-url")' in src_r)
i = src_r.index("packs_install_url")
than = src_r[i:i + 2200]
check("cài từ kho vẫn dừng ở bước SOI, không cài thẳng",
      "pack_install.soi(" in than and "pack_install.cai(" not in than)
check("đối chiếu dấu vân tay kho công bố ngay khi tải xong", "expect_sha256" in than)
check("cả hai endpoint đều đòi phiên đăng nhập thật",
      than.count("_DEPS.co_phien(request)") >= 1)

src_js = (DASHBOARD / "packs.js").read_text(encoding="utf-8")
check("lưới kho có ô tìm kiếm", 'id="pkQ"' in src_js)
check("và cột nhóm bấm lọc được", "data-kho-nhom" in src_js)
check("gói đã cài hiện 'Đã cài' thay vì mời cài lại", "Đã cài" in src_js)
check("có bản mới thì đổi nhãn nút", "Có bản mới" in src_js)
# Từ 0.55.54 câu này dời vào từ điển i18n, giao diện chỉ còn gọi tw("store.catalog_failed_hint").
# Soi đủ hai vế: packs.js gọi đúng khoá, VÀ vi.json giữ đúng câu trấn an ("cài từ tệp .zip vẫn
# chạy"). Chỉ kiểm một vế thì gỡ chữ khỏi giao diện, hoặc đổi nội dung khoá, vẫn xanh.
_VI = json.loads((DASHBOARD / "i18n" / "vi.json").read_text(encoding="utf-8"))
check("kho hỏng KHÔNG làm hỏng phần gói đã cài",
      'tw("store.catalog_failed_hint")' in src_js
      and "Bạn vẫn cài được gói từ tệp" in _VI.get("store.catalog_failed_hint", ""))


# ============================================================
# Kho ở REPO RIÊNG, và bản cũ vẫn cài được
# ============================================================
# Tách repo là điểm mấu chốt: thêm một gói không còn dính tới việc ra bản mới của app, và người
# lạ gửi Pull Request vào kho được mà không cần quyền ghi vào mã nguồn Javis.
check("kho mặc định trỏ sang repo riêng, không phải repo Javis OS",
      "javis-store" in packs_store.STORE_MAC_DINH
      and "javis-os" not in packs_store.STORE_MAC_DINH)
check("the store is read as a raw file through git.javisos.com (GitHub, GitLab or R2 behind it), not an HTML page",
      packs_store.STORE_MAC_DINH == "https://git.javisos.com/javis-store/raw/index.json")
import config as _cfg_store  # noqa: E402
_saved_store = _cfg_store.read_settings()
try:
    _cfg_store.write_settings({**_saved_store, "packs": {**(_saved_store.get("packs") or {}),
                               "store_url": packs_store.LEGACY_STORE_URLS[0]}})
    check("a machine that saved the old GitHub default gets the new default store",
          packs_store.url_kho() == packs_store.STORE_MAC_DINH)
    _cfg_store.write_settings({**_saved_store, "packs": {**(_saved_store.get("packs") or {}),
                               "store_url": "https://example.com/my-store/index.json"}})
    check("a custom store the owner chose is kept", packs_store.url_kho() == "https://example.com/my-store/index.json")
finally:
    _cfg_store.write_settings(_saved_store)

idx = json.loads((ROOT / "system" / "pack-index.json").read_text(encoding="utf-8"))
check("repo có sẵn tệp danh mục", idx.get("format") == "javis-pack-index")
check("và nó đọc được bằng chính bộ đọc",
      all(packs_store._lam_sach(x)["id"] for x in idx.get("packs", [])) if idx.get("packs") else True)
check("có tài liệu cách phát hành gói",
      (ROOT / "docs" / "dev" / "pack-store-index.md").is_file())

# Danh mục CŨ trong repo này đã đông lại, nhưng KHÔNG được xoá: bản 0.55.24-0.55.29 trỏ cứng vào
# đó. Xoá đi là mọi máy chưa cập nhật thấy kho rỗng. Nên nó phải còn, và mọi địa chỉ tải trong đó
# phải TUYỆT ĐỐI - đường tương đối sẽ ghép với repo Javis OS, nơi không còn tệp .zip nào.
check("danh mục cũ vẫn còn cho bản chưa cập nhật", bool(idx.get("packs")))
check("và mọi địa chỉ tải trong đó là tuyệt đối, trỏ sang kho mới",
      all((g.get("download") or {}).get("url", "").startswith("https://")
          and "javis-store" in g["download"]["url"] for g in idx.get("packs", [])))
check("danh mục cũ tự nói là đã đông lại, để không ai thêm nhầm vào đó",
      "ĐÔNG LẠI" in (idx.get("_doc") or ""))
# Gói thật đã dọn sang repo kho, nên repo này không còn ôm tệp .zip nào nữa.
check("repo Javis OS không còn giữ tệp gói", not (ROOT / "system" / "packs").exists())

# ============================================================
# 4. Kho là MỘT kho, vào được từ tab của bốn trang năng lực
# ============================================================
# Người dùng không đi tìm "gói", họ đi tìm một trợ lý hay một kỹ năng. Nên lưới phải chia
# được theo LOẠI, và bốn trang năng lực phải có đường sang đúng lát cắt của nó.

check("bộ đọc giữ lại loại năng lực hợp lệ",
      packs_store._lam_sach({"id": "a", "kind": "skill"})["kind"] == "skill")
check("loại lạ rơi về 'bundle' chứ không bị loại khỏi kho",
      packs_store._lam_sach({"id": "a", "kind": "khong-co-that"})["kind"] == "bundle")
check("thiếu loại cũng ra 'bundle', không ra rỗng",
      packs_store._lam_sach({"id": "a"})["kind"] == "bundle")
check("năm loại năng lực đều khai được",
      all(packs_store._lam_sach({"id": "a", "kind": k})["kind"] == k
          for k in ("agent", "skill", "workflow", "tool", "connector")))

check("lưới chia theo loại năng lực", "data-kho-loai" in src_js and "data-loai" in src_js)
check("có phân trang khi kho dài ra", "data-kho-trang" in src_js and "MOI_TRANG" in src_js)
# Connector đi kèm app hiện trong kho, và gỡ chúng phải đi qua `core_off` chứ KHÔNG qua trình
# gỡ gói: tệp trong system/ không được đụng vào, vì cây code read-only trên Docker.
check("gỡ connector của app đi đúng đường core-toggle",
      "/connect/core-toggle" in src_js and 'nguon === "app"' in src_js)
check("mỗi thẻ đeo nhãn loại của nó", "LOAI[g.kind]" in src_js)
check("kho mở được kèm loại lọc sẵn", "function moKho(" in src_js and "moKho: moKho" in src_js)
# Bộ lọc mở sẵn là Ý ĐỊNH CỦA MỘT LẦN BẤM. Không xoá đi thì lần sau vào kho từ thanh bên vẫn
# thấy lưới bị cắt còn một loại, mà không có gì trên màn hình giải thích vì sao.
check("loại lọc sẵn bị XOÁ ngay sau khi dùng, không dính lại lần sau",
      '_loaiCho = "";' in src_js.split("const loaiDau = _loaiCho;")[-1][:200])

src_con = (DASHBOARD / "console.js").read_text(encoding="utf-8")
src_ws = (DASHBOARD / "workspace.js").read_text(encoding="utf-8")
check("mọi loại năng lực có đường sang kho, trợ lý và quy trình đi qua Cộng sự",
      all(x in src_con for x in ('skills: "skill"', 'plugins: "tool"', 'mcp: "connector"'))
      and 'window.JavisPacks.moKho(S.loai, "workspace",' in src_ws
      and 'data-loai="agent"' in src_ws and 'data-loai="workflow"' in src_ws)
# Năm bản sao của lưới kho là năm thứ sẽ lệch nhau sau vài tháng. Tab chỉ ĐIỀU HƯỚNG.
check("tab kho điều hướng sang kho chứ không nhúng bản sao lưới",
      "JavisPacks.moKho(kind" in src_con and "veKho" not in src_con)
# Kho không nằm trên thanh bên, nên vào rồi mà không có nút quay lại là người dùng thấy mình
# bị lạc. Tab phải truyền cả trang gốc, và kho phải vẽ nút đó.
check("tab truyền cả trang gốc để kho vẽ được nút quay lại",
      "moKho(kind, id," in src_con)
check("kho vẽ nút quay lại khi vào từ một trang",
      'id="pkQuayLai"' in src_js and "_veTrang" in src_js)
# Đường về được chốt MỘT LẦN lúc điều hướng vào trang (`render`), rồi cả lượt vẽ lại đọc
# `_veLuot`. Hai lỗi bị chặn cùng lúc bởi cách tách này:
#   - Xoá trong lúc vẽ lại: cài xong một món là nút biến mất, đúng lúc cần nó nhất.
#   - Không xoá gì cả: bấm tab từ trang Kỹ năng, rời đi, vào lại kho TỪ THANH BÊN, và thấy
#     nút "Quay lại Kỹ năng" trỏ về nơi mình không hề đi ra. Ca này chỉ xảy ra được từ
#     0.55.37, khi kho có mặt trên thanh bên.
_than_render = src_js[src_js.index("async function render(el)"):]
_than_render = _than_render[:_than_render.index("function moKho(")]
check("đường về chốt một lần lúc vào trang, rồi mới vẽ",
      "_veLuot = _veTrang;" in _than_render and "_veTrang = null;" in _than_render)
_than_ve = src_js[src_js.index("async function veLai(el)"):]
_than_ve = _than_ve[:_than_ve.index("function moKho(")]
check("và lần vẽ lại đọc đường về của LƯỢT, không đọc ý định của lần bấm tab",
      "const veTrang = _veLuot;" in _than_ve and '_loaiCho = "";' in _than_ve)
check("CANARY: vẽ lại sau khi cài/gỡ KHÔNG đi qua render (đường về sẽ mất)",
      "veLai(el);" in src_js and src_js.count("      render(el);") == 0)

# Kho có mặt trên thanh bên từ 0.55.37. Lý do ẩn nó trước đây - "đường vào đúng là cái tab
# trên chính trang bạn đang đứng" - sai ngay khi kho thành chỗ chứa phần lớn kết nối của
# Javis: người mới cài chưa đấu gì thì không có trang nào để mà bấm tab.
# 0.61.0: RAIL_AN không còn rỗng (id trang cũ "chatbots" ẩn đi vì đã gộp vào trang Hội thoại),
# nên canh đúng ý: "packs" KHÔNG nằm trong tập ẩn.
import re as _re
_an = _re.search(r"const RAIL_AN = new Set\((.*?)\);", src_con)
check("kho hiện trên thanh bên", _an is not None and '"packs"' not in _an.group(1))
# 0.251.0: the Login vault joined the same group, between Channels and Models.
check("và nằm trong nhóm Kết nối", '"mcp", "packs", "channels", "logins"' in src_con)
check("vẫn giữ trong danh sách trang (nguồn icon và nhãn)",
      '"packs", "logs", "account", "usage",' in src_con)
# VIEW_META thiếu "packs" từ đầu nên header trang kho ghi nhầm là tiêu đề Trang chủ.
check("trang kho có tiêu đề riêng, không mượn tiêu đề Trang chủ",
      '"plugins", "packs", "logs"' in src_con)

# Khối "Đã cài" ở cuối trang bỏ hẳn ở 0.55.34: nó lặp lại đúng những gì lưới đã hiện, chỉ
# khác cách bày.
check("không còn khối 'Đã cài' lặp lại ở cuối trang", "◆ Đã cài" not in src_js)
# 2026-12-20: thẻ không còn nút bật/tắt. Cài là bật, không dùng thì gỡ. Chỉ gói đang tắt sẵn (tắt từ
# trước, bản thay gói của kho khác, bản Javis gói không hỗ trợ) có nút Bật, để không kẹt; không có nút Tắt.
# 2026-12-28: nút trên thẻ do `cardButton` dựng từ tên việc; tests/js/test_store_pack_details.js bấm thử trên thẻ thật.
check("thẻ không còn nút Tắt", 'data-kho-act="tat"' not in src_js and '"tat"' not in src_js
      and 'tw("cb.tat")' not in src_js)
check("gói đang tắt sẵn có nút Bật để không kẹt",
      '"bat", g, tw("cb.bat")' in src_js and 'n.bat && g.enabled === false' in src_js
      and '"/packs/toggle", { id: g.id, enabled: true }' in src_js)
# Nút chọn tệp nằm TRONG thanh công cụ của lưới, tức trên đầu - không phải cuối trang.
check("nút cài từ tệp .zip nằm trên thanh công cụ của lưới",
      src_js.index('data-kho-zip="1"') < src_js.index('id="pkGrid"'))
# 0.384.0: the page header (VIEW_META) already reads "Javis Store", so the page body must not
# repeat it as a second heading (owner, 2026-10-28).
check("không lặp tiêu đề Javis Store trong thân trang", "◆ Javis Store" not in src_js)
check("thanh tab của kho cố định khi cuộn",
      ".kho-thanh { position: sticky;" in (DASHBOARD / "console.css").read_text(encoding="utf-8"))
check("phân trang 18 mục một trang", "const MOI_TRANG = 18;" in src_js)
# 0.386.0 (owner): on phones the kind tabs are a dropdown, in the pinned bar next to the group one.
# 0.390.0 (owner): at most three card columns, and the card keeps only the "runs code" chip.
_css = (DASHBOARD / "console.css").read_text(encoding="utf-8")
check("lưới kho tối đa 3 cột", "calc((100% - 24px) / 3)" in _css)
check("thẻ kho không còn nhãn loại, chỉ chip chạy mã", "kho-chip-ma" in src_js
      and "' <span class=\"prov-kind\">' + esc(tw(lo.nhan))" not in src_js)
check("điện thoại chọn loại bằng ô thả xuống", 'id="pkLoai"' in src_js and "sl.onchange" in src_js
      and src_js.index('id="pkLoai"') < src_js.index('id="pkNhom"') < src_js.index('class="kho-than"'))

# Mục trong danh mục trỏ vào tệp NGAY TRONG REPO thì tệp đó phải có thật và đúng dấu vân tay.
# Đây là lỗi khó thấy nhất của một kho: index đã trỏ sang bản mới mà tệp thì quên chưa đẩy,
# và người dùng nhận một lỗi tải mà không ai ở đây biết.
import hashlib

for _g in idx.get("packs", []):
    _u = (_g.get("download") or {}).get("url", "")
    if _u.startswith("https://"):
        continue
    _p = ROOT / "system" / _u
    check(f"tệp của '{_g.get('id')}' có thật trong repo", _p.is_file())
    if _p.is_file():
        _b = _p.read_bytes()
        check(f"dấu vân tay của '{_g.get('id')}' khớp danh mục",
              hashlib.sha256(_b).hexdigest() == (_g.get("download") or {}).get("sha256"))
        check(f"kích thước của '{_g.get('id')}' khớp danh mục",
              len(_b) == (_g.get("download") or {}).get("size"))
    check(f"'{_g.get('id')}' khai loại năng lực để lọc được",
          packs_store._lam_sach(_g)["kind"] != "bundle")
    check(f"'{_g.get('id')}' khai lĩnh vực và tên lĩnh vực đọc được",
          bool(_g.get("category")) and bool(_g.get("category_label")))

if _fails:
    print(f"\nFAIL - test_kho_goi: {len(_fails)} lỗi: {_fails}")
    sys.exit(1)
print("\nOK - test_kho_goi: tất cả pass")
