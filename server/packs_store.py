"""Kho gói: đọc một file index công khai, cache lại, và hỏng thì hỏng cho tử tế.

Kho là gì trong Javis
---------------------
Đúng một file JSON đặt ở đâu đó công khai (mặc định là repo GitHub của người phát hành). Không
có máy chủ nào phải nuôi, không có cơ sở dữ liệu, không có tài khoản. Người phát hành sửa file
đó là kho đổi.

Vì sao đơn giản đến vậy lại đủ: kho chỉ làm MỘT việc là giúp người dùng TÌM RA gói. Việc khó
(mở gói, kiểm, hỏi, cài, gỡ sạch) đã nằm ở `pack_install`, và nó không quan tâm gói đến từ đâu.

Fetch ở PHÍA SERVER, không ở trình duyệt
----------------------------------------
Ba lý do, xếp theo mức quan trọng: chốt SSRF nằm ở server nên đường tải phải đi qua đó mới được
gác; trình duyệt sẽ vướng CORS với phần lớn nơi đặt file; và về sau nếu có kho riêng cần token
thì token không bao giờ nên rơi vào JavaScript.

Index là DỮ LIỆU KHÔNG TIN ĐƯỢC
-------------------------------
`name` và `description` trong index đi thẳng vào giao diện, và mô tả tool của gói thì đi thẳng
vào danh sách tool của những engine đang cầm Bash. Nên: cắt độ dài, ép kiểu, và không bao giờ
để một trường lạ trong index chui vào chỗ nào có ý nghĩa. `_lam_sach` là chỗ duy nhất quyết
định trường nào được đi tiếp.

Hỏng thì hỏng cho tử tế
-----------------------
Ba trạng thái, không cái nào là một cục lỗi ném vào mặt người dùng: còn cache thì vẫn vẽ được
lưới kèm một dòng nói số liệu đã cũ; không cache thì trạng thái rỗng kèm lời nhắc vẫn cài được
từ tệp; `format_version` lạ thì nói thẳng là kho cần bản Javis mới hơn, chứ không đọc nửa vời
rồi hiện sai.
"""
from __future__ import annotations

import json
import re
import time
from urllib.parse import parse_qsl, urljoin, urlparse

from config import STATE_DIR
import localefmt

CACHE = STATE_DIR / "packs-store-cache.json"
TTL = 6 * 3600
FORMAT = "javis-pack-index"
FORMAT_VERSION = 1

# Kho mặc định. Người dùng đổi được trong Cài đặt, nên đây chỉ là điểm khởi đầu.
#
# Kho nằm ở REPO RIÊNG chứ không trong repo Javis OS, và đó là điểm mấu chốt của cả tầng này:
# thêm một gói vào kho không còn dính gì tới việc ra bản mới của app. Người phát hành đẩy một
# commit vào `javis-store`, và mọi máy đang chạy Javis thấy ngay ở lần làm mới danh mục kế tiếp.
#
# Tách repo còn mở được đường đóng góp: người lạ gửi Pull Request vào kho, chủ kho đọc mã rồi mới
# trộn - mà không ai phải có quyền ghi vào mã nguồn Javis.
#
# Read through git.javisos.com (0.685.0): Javis's own address, backed by GitHub, then GitLab, then a Cloudflare R2
# copy, so the store still opens when one provider is down or locks the account.
STORE_MAC_DINH = "https://git.javisos.com/javis-store/raw/index.json"
# Earlier defaults. A machine that saved one of these in Settings still gets the default store, not a dead GitHub URL.
LEGACY_STORE_URLS = ("https://raw.githubusercontent.com/blogminhquy/javis-store/main/index.json",)

# Loại năng lực một mục trong kho mang lại. Đây là thứ chia lưới thành các tab "Trợ lý /
# Kỹ năng / Quy trình / Công cụ", nên nó là trường quan trọng nhất về mặt trưng bày.
#
# Cùng luật với `tier`: LỜI KHAI của người phát hành, chỉ để lọc và hiện nhãn. Sự thật do
# `pack_install.soi` tính từ tệp đã tải về, và màn hình xác nhận nói theo sự thật đó chứ không
# theo dòng này.
#
# Giá trị lạ rơi về "bundle" chứ KHÔNG bị loại: một thẻ lọc không trúng vẫn tốt hơn một thẻ
# biến mất khỏi kho mà không ai hiểu vì sao. Kho là nơi tìm ra thứ mình cần; giấu đi là hỏng
# đúng việc nó sinh ra để làm.
LOAI = ("agent", "skill", "workflow", "tool", "connector", "bundle")

MAX_MO_TA = 300
MAX_TEN = 120
MAX_GOI = 500


def _chuoi(v, tran=MAX_TEN) -> str:
    return str(v if v is not None else "")[:tran]


def _map_nn(v, tran=MAX_TEN) -> dict:
    """`name`/`description` nhận chuỗi trần hoặc map đa ngôn ngữ. Chuẩn hoá và cắt độ dài."""
    if isinstance(v, dict):
        return {_chuoi(k, 8): _chuoi(x, tran) for k, x in list(v.items())[:12] if x}
    s = _chuoi(v, tran)
    return {"en": s} if s else {}


_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}$")
_REF_RE = re.compile(r"^[A-Za-z0-9._/-]{1,100}$")


def _upstream(v) -> dict:
    """Recommended repos (0.370.0): an entry that follows its author's GitHub repo says so in `upstream`.

    The Store shows it as a "Follows the source repo" line with a link to github.com/<repo>, so the repo
    has to be a plain owner/name before it becomes a link: anything else drops the field and the card
    shows as an ordinary pack. The store refreshes these packs from the source daily
    (javis-store `tools/theo-goc.py`); updating still goes through the usual confirm screen."""
    if not isinstance(v, dict):
        return {}
    repo = _chuoi(v.get("repo"), 201)
    if not _REPO_RE.match(repo) or ".." in repo:
        return {}
    ref = _chuoi(v.get("ref"), 100)
    commit = _chuoi(v.get("commit"), 40).lower()
    synced = _chuoi(v.get("synced"), 10)
    return {"repo": repo,
            "ref": ref if _REF_RE.match(ref) else "",
            "commit": commit if re.match(r"^[0-9a-f]{7,40}$", commit) else "",
            "synced": synced if re.match(r"^\d{4}-\d{2}-\d{2}$", synced) else ""}


def _listed_channels(v) -> list:
    """`provides.channels` of an index entry: plain names only (the stem of `channels/<name>.py`), capped in count
    and length like every other field a stranger writes."""
    if not isinstance(v, list):
        return []
    return [str(x) for x in v[:20] if isinstance(x, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", x)]


# Paid packs (2026-12-22). `paid: {"product": "javis.business", "buy_url": "https://my.javisos.com/buy?..."}` marks a
# pack sold through the Javis cloud: its card offers Buy and Enter code instead of Install until a code is saved. The
# Buy link must be https on my.javisos.com exactly (the shop), anything else is dropped and the card keeps only Enter
# code. Other keys are dropped. The download itself stays an ordinary `download.url` (api.javisos.com), sent the saved
# code as its Bearer token by packs_fetch.
PAID_BUY_HOST = "my.javisos.com"
_PRODUCT_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_URL_BAD = re.compile(r"[\s\"'<>\\`\x00-\x1f\x7f]")


def _buy_url(v) -> str:
    url = v.strip() if isinstance(v, str) else ""
    if not url.startswith("https://") or len(url) > 300 or _URL_BAD.search(url) or "#" in url:
        return ""
    try:
        p = urlparse(url)
        port = p.port
    except ValueError:
        return ""
    if p.username or p.password or port not in (None, 443) or (p.hostname or "").lower() != PAID_BUY_HOST:
        return ""
    # The page adds `install` and `return` itself. A link that already carries one of them, or any key twice, could
    # make the shop read another install id or send the code to another page: dropped.
    pairs = parse_qsl(p.query, keep_blank_values=True)
    keys = [k for k, _ in pairs]
    if len(keys) != len(set(keys)) or {"install", "return"} & set(keys):
        return ""
    return url


def _paid(v) -> dict:
    """`paid` of an index entry: {} for a free pack, else {product, buy_url} with buy_url "" when it was not safe."""
    if not isinstance(v, dict):
        return {}
    product = v.get("product") if isinstance(v.get("product"), str) else ""
    if not _PRODUCT_RE.match(product):
        return {}
    return {"product": product, "buy_url": _buy_url(v.get("buy_url"))}


def _lam_sach(m: dict) -> dict:
    """Giữ đúng những trường Javis biết dùng. Trường lạ bị bỏ, không bao giờ đi tiếp.

    Đây là ranh giới giữa "dữ liệu người khác viết" và "thứ Javis hiển thị"."""
    tai = m.get("download") or {}
    return {
        "id": _chuoi(m.get("id"), 64),
        "name": _map_nn(m.get("name")),
        "description": _map_nn(m.get("description"), MAX_MO_TA),
        "version": _chuoi(m.get("version"), 32),
        "author": {"name": _chuoi((m.get("author") or {}).get("name"), 64)},
        "kind": _chuoi(m.get("kind"), 16) if _chuoi(m.get("kind"), 16) in LOAI else "bundle",
        # Id connector gói này cấp. Kho dùng nó để không hiện HAI thẻ cho cùng một dịch vụ khi
        # app vẫn còn bản của mình. Cắt cả số lượng lẫn độ dài như mọi trường khác: đây vẫn là
        # dữ liệu người lạ viết.
        # `channels` (2026-12-14): the inbox channels the entry lists, by file stem. "Update all" shows them on the
        # pack's row and refuses a download with a channel that is not listed here (packs.js `updateGuard`). Always a
        # list, so the page can tell "lists none" from an entry cached before this field existed.
        "provides": {"connectors": [_chuoi(x, 64) for x in
                                    ((m.get("provides") or {}).get("connectors") or [])[:50]
                                    if _chuoi(x, 64)],
                     "channels": _listed_channels((m.get("provides") or {}).get("channels"))},
        # 0.440.0: mã cũ gói này thay (gói đổi mã). Máy đang cài mã cũ thấy gói mới như một bản cập nhật.
        "replaces": [_chuoi(x, 64) for x in (m.get("replaces") or [])[:10]
                     if isinstance(m.get("replaces"), list) and _chuoi(x, 64)],
        "category": _chuoi(m.get("category"), 32),
        "category_label": _map_nn(m.get("category_label"), 40),
        # `tier` là thứ người phát hành KHAI, chỉ để lọc và để hiện nhãn. Bậc THẬT do trình cài
        # tự tính từ tệp đã tải về - xem `pack_install.soi`. Khai một đằng đóng gói một nẻo thì
        # màn hình xác nhận vẫn nói đúng sự thật.
        "tier": "code" if str(m.get("tier")) == "code" else "data",
        "verified": bool(m.get("verified")),
        "updated": _chuoi(m.get("updated"), 32),
        "homepage": _chuoi(m.get("homepage"), 300),
        "upstream": _upstream(m.get("upstream")),
        "paid": _paid(m.get("paid")),
        # Logo trên thẻ. Đường dẫn TƯƠNG ĐỐI so với file index (như `download.url`), ghép ở
        # `lay()`. Không nhận URL tuyệt đối: logo phải nằm CÙNG nơi với index, để một mục trong
        # kho không thành beacon gõ về máy chủ của bên thứ ba mỗi lần vẽ lưới. `veAvatar`
        # (packs.js) vẽ <img> khi giá trị bắt đầu bằng https:, còn lại rơi về ô chữ cái.
        "icon": _chuoi(m.get("icon"), 300),
        "download": {"url": _chuoi(tai.get("url"), 500),
                     "sha256": _chuoi(tai.get("sha256"), 64),
                     "size": int(tai.get("size") or 0) if str(tai.get("size") or "0").isdigit() else 0,
                     # E3a: the publisher's Ed25519 signature over this zip (`pack_signing.signed_message`) and the
                     # name of the key that made it. Checked only once Javis trusts a key (`pack_signing.enforced`).
                     "sig": _chuoi(tai.get("sig"), 200),
                     "key_id": _chuoi(tai.get("key_id"), 64)},
        # Để dành cho gói bán tiền sau này: có mặt từ v1 để lúc đó chỉ là một nút, không phải
        # một lần phá định dạng.
        "listing": {"price": (m.get("listing") or {}).get("price") or {},
                    "purchase_url": _chuoi((m.get("listing") or {}).get("purchase_url"), 300)},
    }


def _doc_cache() -> dict:
    try:
        d = json.loads(CACHE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _ghi_cache(d: dict) -> None:
    try:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        tmp = CACHE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        tmp.replace(CACHE)
    except OSError:
        pass


def url_kho() -> str:
    try:
        import config as cfgmod
        u = ((cfgmod.read_settings().get("packs") or {}).get("store_url") or "").strip()
        return STORE_MAC_DINH if (not u or u in LEGACY_STORE_URLS) else u
    except Exception:
        return STORE_MAC_DINH


async def lay(lam_moi: bool = False) -> dict:
    """Danh sách gói trong kho. Trả {ok, packs, store, stale, error, fetched_at}.

    `stale=True` nghĩa là đang vẽ bằng số liệu cũ vì lần lấy mới thất bại. Phải nói ra chứ
    không im lặng vẽ như thường: người dùng cần biết mình đang nhìn cái gì."""
    cache = _doc_cache()
    con_han = (time.time() - float(cache.get("fetched_at") or 0)) < TTL
    if cache.get("packs") and con_han and not lam_moi:
        return {"ok": True, "packs": cache["packs"], "store": cache.get("store") or {},
                "stale": False, "fetched_at": cache.get("fetched_at"), "url": url_kho()}

    import packs_fetch
    u = url_kho()
    try:
        raw = await packs_fetch.tai(u, tran=4 * 1024 * 1024)
        d = json.loads(raw.decode("utf-8"))
        if not isinstance(d, dict):
            raise ValueError(localefmt.chu("gốc phải là object", "the root must be an object"))
        if str(d.get("format")) != FORMAT:
            raise ValueError(localefmt.chu("tệp này không phải danh mục gói của Javis", "this file is not a Javis pack catalog"))
        fv = int(d.get("format_version") or 0)
        if fv > FORMAT_VERSION:
            # Đọc nửa vời một định dạng mới hơn là cách chắc chắn để hiện sai. Nói thẳng.
            raise ValueError(localefmt.chu(f"kho này cần bản Javis mới hơn (định dạng v{fv})",
                                           f"this store needs a newer Javis (format v{fv})"))
        goi = [_lam_sach(x) for x in (d.get("packs") or [])[:MAX_GOI] if isinstance(x, dict)]
        # Mục thiếu id hoặc thiếu chỗ tải thì bỏ: hiện một thẻ bấm vào không cài được thì tệ
        # hơn là không hiện.
        goi = [g for g in goi if g["id"] and g["download"]["url"]]
        for g in goi:
            if not g["download"]["url"].startswith("https://"):
                g["download"]["url"] = urljoin(u, g["download"]["url"])
            # Logo: chỉ đường dẫn tương đối, chỉ ảnh, và phải ghép ra cùng host với index.
            # Khai gì khác thì bỏ, thẻ về ô chữ cái - không bao giờ vẽ ảnh từ host lạ.
            ic = g.get("icon") or ""
            if (not ic or ic.startswith(("http:", "https:", "//", "/", "data:"))
                    or not ic.lower().endswith((".png", ".webp", ".jpg", ".jpeg", ".gif"))):
                g["icon"] = ""
            else:
                tuyet_doi = urljoin(u, ic)
                g["icon"] = tuyet_doi if urlparse(tuyet_doi).netloc == urlparse(u).netloc else ""
        store = {"name": _chuoi((d.get("store") or {}).get("name"), 80),
                 "url": _chuoi((d.get("store") or {}).get("url"), 300)}
        _ghi_cache({"fetched_at": time.time(), "packs": goi, "store": store, "url": u})
        return {"ok": True, "packs": goi, "store": store, "stale": False,
                "fetched_at": time.time(), "url": u}
    except Exception as e:
        loi = str(e) or type(e).__name__
        if cache.get("packs"):
            return {"ok": True, "packs": cache["packs"], "store": cache.get("store") or {},
                    "stale": True, "error": loi, "fetched_at": cache.get("fetched_at"), "url": u}
        return {"ok": False, "packs": [], "store": {}, "stale": False, "error": loi, "url": u}
