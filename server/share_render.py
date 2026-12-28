"""share_render.py - dựng TRANG XEM cho một file được chia sẻ công khai.

Vì sao dựng ở PHÍA MÁY CHỦ chứ không mượn `dashboard/chat-render.js`: trang chia sẻ chạy trong
hộp cách ly (xem `CSP_*` bên dưới) và người xem KHÔNG đăng nhập. chat-render.js cần cả tá thứ
chỉ có trong app đã đăng nhập (`window.t`, `window.ic`, `JavisHighlight`, `JavisLightbox`...)
và mọi đường dẫn nó sinh ra đều trỏ vào endpoint cần cookie. Dựng bằng Python thì trang .md
thành HTML TĨNH: không cần một dòng script nào, nên nó được cách ly ở mức chặt nhất, lại xem
được cả khi trình duyệt tắt JavaScript, và kiểm thử được bằng hàm thuần.

Đánh đổi đã biết: bộ dựng này KHÔNG bằng chat-render.js (không mermaid, không tô màu mã, không
wikilink thông minh). Nó cố ý nhỏ, chỉ lo đúng thứ người ta cần khi xem một trang chia sẻ.

AN TOÀN: mọi HTML thô trong file .md đều bị escape chứ không cho chạy. Markdown chuẩn cho phép
nhúng HTML thô, nhưng ở đây nội dung sẽ được người lạ mở, và nhiều file .md trong brain do AI
viết ra. Cho chạy HTML thô là mở đúng cái cửa mà lớp cách ly sinh ra để đóng.
"""
import html as _html
import json
import re
from urllib.parse import quote

# Hộp cách ly. `sandbox` không kèm `allow-same-origin` nghĩa là trang nhận một GỐC RỖNG: script
# trong đó không đọc được cookie đăng nhập Javis, không gọi được API của app dưới danh nghĩa
# người đang mở. Đây là điều kiện để dám phục vụ HTML do người dùng viết trên cùng tên miền với
# dashboard - thiếu nó thì chính chủ bấm vào link của mình lúc đang đăng nhập là trao toàn
# quyền cho nội dung file.
#
# Trang .md/.txt do CHÍNH module này dựng ra và không có script, nên nó bị cách ly CHẶT HƠN:
# không allow-scripts luôn.
CSP_HTML = "sandbox allow-scripts allow-forms allow-popups allow-modals allow-downloads"
CSP_TINH = "sandbox"

DUOI_HTML = (".html", ".htm")
# Đuôi FILE DỮ LIỆU một trang .html chia sẻ được đọc từ THƯ MỤC CỦA NÓ (qua `/s/<token>/<đường
# dẫn>`, xem `_share_sibling` trong main.py). Chủ repo báo 2026-09-20: app .html đọc data.json
# bên cạnh, chia sẻ xong mở ra trống trơn. Danh sách CHO PHÉP, chỉ gồm dữ liệu và trang phụ;
# và chỉ mở khi trang .html nằm trong một thư mục riêng, KHÔNG phải gốc brain (gốc brain là cả
# kho ghi chú, xem chú thích DUOI_TAI_NGUYEN).
DUOI_DU_LIEU = (".json", ".geojson", ".jsonl", ".ndjson", ".csv", ".tsv", ".txt", ".xml",
                ".yaml", ".yml", ".md", ".markdown", ".html", ".htm")
# mimetypes của Python không biết vài đuôi dữ liệu (jsonl, geojson, yaml) hoặc trả kiểu không
# charset; app đọc bằng fetch().json() không cần kiểu đúng, nhưng thư viện CSV/XML có kiểm.
KIEU_DU_LIEU = {
    ".json": "application/json; charset=utf-8", ".geojson": "application/geo+json; charset=utf-8",
    ".jsonl": "application/x-ndjson; charset=utf-8", ".ndjson": "application/x-ndjson; charset=utf-8",
    ".csv": "text/csv; charset=utf-8", ".tsv": "text/tab-separated-values; charset=utf-8",
    ".txt": "text/plain; charset=utf-8", ".xml": "application/xml; charset=utf-8",
    ".yaml": "application/yaml; charset=utf-8", ".yml": "application/yaml; charset=utf-8",
    ".md": "text/markdown; charset=utf-8", ".markdown": "text/markdown; charset=utf-8",
    ".html": "text/html; charset=utf-8", ".htm": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8", ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
}
DUOI_MD = (".md", ".markdown")
DUOI_ANH = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".avif", ".bmp", ".ico")
DUOI_XEM_THANG = DUOI_ANH + (".pdf", ".mp4", ".webm", ".mp3", ".wav", ".ogg", ".m4a")

# Đuôi được phép lấy qua `/s/<token>/asset`. DANH SÁCH CHO PHÉP chứ không phải danh sách cấm,
# và cố ý CHỈ có tài nguyên trình bày: ảnh, kiểu dáng, mã trang, phông, âm thanh, phim.
#
# Vì sao không cho tài liệu (.md, .txt, .html, .json, .csv...): phạm vi của asset là thư mục
# chứa file được chia sẻ. Khi file ấy nằm ngay GỐC BRAIN thì "thư mục chứa nó" chính là cả
# brain, và một token lẻ sẽ đọc được mọi ghi chú khác. Bó theo LOẠI FILE đóng đúng cửa đó mà
# không làm hỏng hai nhu cầu thật: .md cần ảnh, và trang .html cần css/js của nó.
DUOI_TAI_NGUYEN = DUOI_ANH + (
    ".css", ".js", ".mjs", ".map",
    ".woff", ".woff2", ".ttf", ".otf", ".eot",
    ".mp4", ".webm", ".mp3", ".wav", ".ogg", ".m4a",
)


def esc(s) -> str:
    """Escape HTML. Công khai vì main.py cũng cần khi dựng dòng chân trang."""
    return _html.escape(str(s if s is not None else ""), quote=True)


# ---- Tên của link (0.65.30) ----
# Chủ dự án chọn 01/10: link mới tự lấy tên theo TIÊU ĐỀ file, sửa được ở trang Chia sẻ. Mỗi app
# nhỏ nằm trong thư mục riêng nên tên file gần như luôn là "index.html": nhìn danh sách không
# biết link nào là app nào.
TEN_TOI_DA = 120
_DOC_DAU = 65536          # chỉ đọc đầu file: tiêu đề luôn nằm ở đó, file lớn không làm chậm
_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title\s*>", re.I | re.S)
_FM_TITLE_RE = re.compile(r"^title\s*:\s*(.+?)\s*$", re.M | re.I)
_H1_RE = re.compile(r"^\s{0,3}#\s+(.+?)\s*#*\s*$", re.M)


def _gon(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()[:TEN_TOI_DA]


def tieu_de_file(f) -> str:
    """Tiêu đề của file để đặt tên link: <title> của .html; `title:` trong frontmatter hoặc dòng
    `# ` đầu tiên của .md. Rỗng khi không có, đuôi khác hay đọc hỏng (không bao giờ ném lỗi)."""
    try:
        duoi = f.suffix.lower()
        if duoi not in DUOI_HTML + DUOI_MD:
            return ""
        with open(f, "r", encoding="utf-8", errors="replace") as fh:
            dau = fh.read(_DOC_DAU)
    except Exception:
        return ""
    if duoi in DUOI_HTML:
        m = _TITLE_RE.search(dau)
        return _gon(_html.unescape(m.group(1))) if m else ""
    than = dau
    if dau.startswith("---"):
        het = dau.find("\n---", 3)
        if het > 0:
            m = _FM_TITLE_RE.search(dau[3:het])
            if m:
                return _gon(m.group(1).strip().strip("\"'"))
            than = dau[het + 4:]
    m = _H1_RE.search(than)
    return _gon(m.group(1)) if m else ""


def ten_du_phong(path: str) -> str:
    """Tên khi file không có tiêu đề: tên file; riêng index.html lấy tên thư mục chứa nó."""
    phan = [x for x in str(path or "").replace("\\", "/").split("/") if x]
    if not phan:
        return ""
    if phan[-1].lower() in ("index.html", "index.htm") and len(phan) > 1:
        return phan[-2]
    return phan[-1]


_esc = esc


def _la_lien_ket_ngoai(u: str) -> bool:
    u = (u or "").strip().lower()
    return u.startswith(("http://", "https://", "mailto:", "tel:", "#", "data:image/"))


def _url_tai_nguyen(duong_dan: str, goc_asset: str) -> str:
    """Đường dẫn tương đối trong file -> URL công khai đi qua chính token đang xem.

    Người xem không đăng nhập nên không với được /files/raw. Ảnh kèm theo phải đi qua
    `/s/<token>/asset`, và endpoint đó tự khoá phạm vi quanh file được chia sẻ.
    """
    d = (duong_dan or "").strip()
    if not d or _la_lien_ket_ngoai(d):
        return d
    return goc_asset + "?p=" + quote(d.replace("\\", "/").lstrip("/"), safe="")


# ---------------------------------------------------------------- markdown -> html
_FENCE = re.compile(r"^```([^\n]*)\n(.*?)(?:^```\s*$|\Z)", re.S | re.M)


def _inline(s: str, goc_asset: str) -> str:
    """Phần trong MỘT dòng: mã, ảnh, link, đậm, nghiêng, gạch ngang.

    Thứ tự quan trọng. `code` được rút ra TRƯỚC và cất vào chỗ giữ, vì bên trong dấu nháy
    ngược thì dấu sao không còn là cú pháp - không cất trước thì `*` trong một đoạn mã bị
    hiểu thành in nghiêng và đoạn mã vỡ.
    """
    # Security (2026-11-10): \x00 is this function's own placeholder mark. A note that carried it literally could have a
    # stored <code>/<img>/<a> fragment swapped into the middle of an attribute value on the last line. Never text: drop it.
    s = s.replace("\x00", "")
    giu = []
    code_words = {}     # placeholder of a piece of code -> its escaped words

    def _cat(hm):
        giu.append(hm)
        return "\x00%d\x00" % (len(giu) - 1)

    def _code(m):
        k = _cat("<code>" + _esc(m.group(1)) + "</code>")
        code_words[k] = _esc(m.group(1))
        return k

    def _plain(x):
        """An attribute (an address, an image's name) with code in it takes the code's words, never its tags."""
        return re.sub("\x00\\d+\x00", lambda m: code_words.get(m.group(0), ""), x)

    s = re.sub(r"`([^`\n]+)`", _code, s)
    s = _esc(s)                                   # escape SAU khi cất mã, TRƯỚC khi sinh thẻ

    # ![[ảnh.png]] và [[ghi chú]] - quy ước wikilink của vault.
    s = re.sub(r"!\[\[([^\]\|]+?)(?:\|[^\]]*)?\]\]",
               lambda m: _cat('<img src="%s" alt="%s" loading="lazy">'
                              % (_esc(_url_tai_nguyen(_plain(m.group(1)), goc_asset)), _esc(_plain(m.group(1))))), s)
    s = re.sub(r"\[\[([^\]\|]+?)(?:\|([^\]]*))?\]\]",
               lambda m: _cat("<span class=\"wk\">" + _esc(m.group(2) or m.group(1)) + "</span>"), s)
    # ![alt](src)
    s = re.sub(r"!\[([^\]]*)\]\(([^)\s]+)[^)]*\)",
               lambda m: _cat('<img src="%s" alt="%s" loading="lazy">'
                              % (_esc(_url_tai_nguyen(_plain(m.group(2)), goc_asset)), _esc(_plain(m.group(1))))), s)
    # [chữ](đích) - chỉ nhận đích an toàn; javascript: bị bỏ hẳn, chỉ còn lại chữ.
    def _link(m):
        dich = _plain(m.group(2))
        if _la_lien_ket_ngoai(dich):
            return _cat('<a href="%s" target="_blank" rel="noopener noreferrer nofollow">%s</a>'
                        % (_esc(dich), m.group(1)))
        if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", dich):     # scheme lạ (javascript:, vbscript:...)
            return m.group(1)
        return _cat('<a href="%s">%s</a>' % (_esc(_url_tai_nguyen(dich, goc_asset)), m.group(1)))

    s = re.sub(r"\[([^\]]*)\]\(([^)\s]+)[^)]*\)", _link, s)
    s = re.sub(r"\*\*\*(.+?)\*\*\*", r"<strong><em>\1</em></strong>", s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"__(.+?)__", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![\w*])\*([^*\n]+?)\*(?![\w*])", r"<em>\1</em>", s)
    s = re.sub(r"(?<![\w_])_([^_\n]+?)_(?![\w_])", r"<em>\1</em>", s)
    s = re.sub(r"~~(.+?)~~", r"<del>\1</del>", s)
    # Newest first: a link stored late holds the placeholder of the code or image in its label (issue #2849).
    for i in reversed(range(len(giu))):
        s = s.replace("\x00%d\x00" % i, giu[i])
    return s


def _bang(khoi: list, goc_asset: str) -> str:
    """Bảng markdown. `khoi` là các dòng, dòng thứ hai là dòng gạch ngăn."""
    def o(dong):
        d = dong.strip()
        if d.startswith("|"):
            d = d[1:]
        if d.endswith("|"):
            d = d[:-1]
        return [c.strip() for c in d.split("|")]

    dau = o(khoi[0])
    than = [o(x) for x in khoi[2:]]
    ra = ["<table><thead><tr>"]
    ra += ["<th>%s</th>" % _inline(c, goc_asset) for c in dau]
    ra.append("</tr></thead><tbody>")
    for h in than:
        ra.append("<tr>" + "".join("<td>%s</td>" % _inline(c, goc_asset) for c in h) + "</tr>")
    ra.append("</tbody></table>")
    return "".join(ra)


def md_to_html(src: str, goc_asset: str = "") -> str:
    """Markdown -> HTML (chỉ phần thân, không kèm khung trang)."""
    src = str(src or "").replace("\r\n", "\n").replace("\r", "\n")
    # \x00 and \x01 are the placeholder marks of this renderer (see _inline); a note must not be able to write one.
    src = src.replace("\x00", "").replace("\x01", "")
    giu_khoi = []

    def _cat_khoi(hm):
        giu_khoi.append(hm)
        return "\n\x01%d\x01\n" % (len(giu_khoi) - 1)

    # Frontmatter YAML ở đầu file: giấu đi, đó là dữ liệu quản trị chứ không phải nội dung.
    src = re.sub(r"\A---\n.*?\n---\n", "", src, flags=re.S)
    # Khối mã rút trước mọi thứ, giữ nguyên từng ký tự.
    src = _FENCE.sub(lambda m: _cat_khoi(
        '<pre class="code"><code>%s</code></pre>' % _esc(m.group(2))), src)

    ra, dong, i = [], src.split("\n"), 0
    dsach = None       # ("ul"|"ol", [các mục])

    def dong_ds():
        nonlocal dsach
        if dsach:
            the, muc = dsach
            ra.append("<%s>%s</%s>" % (the, "".join("<li>%s</li>" % m for m in muc), the))
            dsach = None

    while i < len(dong):
        d = dong[i]
        t = d.strip()
        if not t:
            dong_ds()
            i += 1
            continue
        if re.match(r"^\x01\d+\x01$", t):                       # chỗ giữ khối mã
            dong_ds()
            ra.append(t)
            i += 1
            continue
        if re.match(r"^(-{3,}|\*{3,}|_{3,})$", t):
            dong_ds()
            ra.append("<hr>")
            i += 1
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", t)
        if m:
            dong_ds()
            c = len(m.group(1))
            ra.append("<h%d>%s</h%d>" % (c, _inline(m.group(2), goc_asset), c))
            i += 1
            continue
        if t.startswith(">"):
            dong_ds()
            gom = []
            while i < len(dong) and dong[i].strip().startswith(">"):
                gom.append(re.sub(r"^\s*>\s?", "", dong[i]))
                i += 1
            ra.append("<blockquote>%s</blockquote>" % md_to_html("\n".join(gom), goc_asset))
            continue
        if (t.startswith("|") and i + 1 < len(dong)
                and re.match(r"^\s*\|?[\s:\-|]+\|[\s:\-|]*$", dong[i + 1])):
            dong_ds()
            gom = []
            while i < len(dong) and dong[i].strip().startswith("|"):
                gom.append(dong[i])
                i += 1
            if len(gom) >= 2:
                ra.append(_bang(gom, goc_asset))
                continue
            i -= len(gom)
        m = re.match(r"^\s*[-*+]\s+(.*)$", d)
        if m:
            if not dsach or dsach[0] != "ul":
                dong_ds()
                dsach = ("ul", [])
            dsach[1].append(_inline(m.group(1), goc_asset))
            i += 1
            continue
        m = re.match(r"^\s*\d+[.)]\s+(.*)$", d)
        if m:
            if not dsach or dsach[0] != "ol":
                dong_ds()
                dsach = ("ol", [])
            dsach[1].append(_inline(m.group(1), goc_asset))
            i += 1
            continue
        dong_ds()
        gom = []                                                 # đoạn văn: gộp các dòng liền nhau
        while i < len(dong) and dong[i].strip() and not re.match(
                r"^\s*(#{1,6}\s|[-*+]\s|\d+[.)]\s|>|\||\x01\d+\x01$|-{3,}$|\*{3,}$)", dong[i]):
            gom.append(dong[i].strip())
            i += 1
        ra.append("<p>%s</p>" % _inline("\n".join(gom), goc_asset).replace("\n", "<br>"))
    dong_ds()

    than = "\n".join(ra)
    for idx, hm in enumerate(giu_khoi):
        than = than.replace("\x01%d\x01" % idx, hm)
    return than


# ---------------------------------------------------------------- khung trang
_CSS = """*{box-sizing:border-box}
:root{--bg:#faf8f5;--fg:#221f1c;--mo:#6b625a;--vien:#e7e0d6;--ma:#f3efe8;--nhan:#c2610f}
@media(prefers-color-scheme:dark){:root{--bg:#141210;--fg:#ece5dc;--mo:#9d948a;
 --vien:#332c25;--ma:#1e1a17;--nhan:#e8973f}}
html{-webkit-text-size-adjust:100%}
body{margin:0;padding:28px 18px 64px;background:var(--bg);color:var(--fg);
 font:17px/1.7 system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",sans-serif;
 overflow-wrap:break-word}
main{max-width:760px;margin:0 auto}
h1,h2,h3,h4,h5,h6{line-height:1.3;margin:1.6em 0 .5em;font-weight:700}
h1{font-size:1.75em;margin-top:0}h2{font-size:1.4em}h3{font-size:1.18em}
p,ul,ol,blockquote,table,pre{margin:0 0 1em}
ul,ol{padding-left:1.4em}li{margin:.3em 0}
a{color:var(--nhan)}
img{max-width:100%;height:auto;border-radius:10px;display:block;margin:1em 0}
code{background:var(--ma);padding:.15em .4em;border-radius:5px;font-size:.92em;
 font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
pre.code{background:var(--ma);border:1px solid var(--vien);border-radius:12px;
 padding:14px 16px;overflow:auto}
pre.code code{background:none;padding:0;font-size:.88em;line-height:1.55}
blockquote{border-left:3px solid var(--nhan);padding:.1em 0 .1em 14px;color:var(--mo)}
hr{border:0;border-top:1px solid var(--vien);margin:2em 0}
table{border-collapse:collapse;width:100%;display:block;overflow-x:auto}
th,td{border:1px solid var(--vien);padding:8px 11px;text-align:left}
th{background:var(--ma)}
.wk{color:var(--nhan)}
footer{max-width:760px;margin:40px auto 0;padding-top:16px;border-top:1px solid var(--vien);
 color:var(--mo);font-size:14px}
.ht-meta{color:var(--mo);font-size:15px;margin:-.4em 0 1.6em}
.tin{margin:0 0 22px}
.tin-ai{font-size:14px;font-weight:700;color:var(--mo);margin:0 0 6px;letter-spacing:.02em}
.tin-nguoi .tin-than{background:var(--ma);border:1px solid var(--vien);border-radius:14px;
 padding:12px 16px}
.tin-javis .tin-ai{color:var(--nhan)}
.tin-than>:last-child{margin-bottom:0}
"""


def trang(tieu_de: str, than: str, chan: str = "") -> str:
    """Khung HTML hoàn chỉnh, tự chứa: không script, không tải gì từ bên ngoài.

    Cỡ chữ thân 17px và bề ngang tối đa 760px: trang này hay được mở trên điện thoại vì nó
    được gửi qua tin nhắn. Có sẵn cả tông sáng lẫn tối theo cài đặt máy người xem.
    """
    return (
        "<!DOCTYPE html>\n<html lang=\"vi\"><head><meta charset=\"utf-8\">\n"
        "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">\n"
        "<meta name=\"robots\" content=\"noindex,nofollow\">\n"
        "<title>" + _esc(tieu_de) + "</title>\n<style>" + _CSS + "</style></head>\n"
        "<body><main>" + than + "</main>"
        + ("<footer>" + chan + "</footer>" if chan else "")
        + "</body></html>\n")


def trang_van_ban(tieu_de: str, noi_dung: str, chan: str = "") -> str:
    """File .txt và mã nguồn: giữ NGUYÊN từng ký tự trong một khối, không diễn giải gì."""
    return trang(tieu_de, "<h1>" + _esc(tieu_de) + "</h1><pre class=\"code\"><code>"
                 + _esc(noi_dung) + "</code></pre>", chan)


def trang_markdown(tieu_de: str, src: str, goc_asset: str, chan: str = "") -> str:
    return trang(tieu_de, md_to_html(src, goc_asset), chan)


def trang_loi(thong_diep: str) -> str:
    import localefmt   # lười: trang chia sẻ dựng bằng stdlib, chỉ trang lỗi cần chữ theo ngôn ngữ
    tieu_de = localefmt.chu("Không mở được", "Cannot open")
    return trang(tieu_de, "<h1>" + _esc(tieu_de) + "</h1><p>" + _esc(thong_diep) + "</p>")


# ── Vá kho lưu trữ cho trang .html chia sẻ ───────────────────────────────────
#
# CSP_HTML cố ý KHÔNG có `allow-same-origin` (xem chú thích của nó: đó là chốt chặn chính).
# Cái giá của chốt ấy: trang nhận gốc "null", và theo đúng chuẩn thì một tài liệu gốc null
# KHÔNG có kho lưu trữ - chạm vào `window.localStorage` là trình duyệt ném thẳng
# SecurityError: "Access is denied for this document".
#
# Vì sao phải vá chứ không bảo người ta đừng dùng localStorage: lỗi này ném ngay tại DÒNG
# ĐẦU chạm vào kho, nên nó GIẾT CẢ SCRIPT chứ không chỉ hỏng cái tính năng nhớ tông màu.
# Người dùng thấy trang trắng hoặc đơ, trong khi tab Network xanh hết (chủ repo báo 21/09:
# app đọc data.json xong vẫn trắng trang). Mà lưu một bộ lọc hay một tông màu là thứ gần như
# mọi trang dashboard do AI viết đều làm.
#
# Bản vá là một kho TRONG BỘ NHỚ: đủ để script chạy hết, mất khi đóng tab. Đúng ngữ nghĩa
# người xem một link chia sẻ mong đợi, và KHÔNG nới một chút nào lớp cách ly - không cần
# `allow-same-origin`, không chạm tới kho thật của tên miền.
#
# Chỉ vá khi kho THẬT SỰ không dùng được: thử ghi một khoá rồi xoá đi. Trang mở ở nơi có kho
# thật (người ta tải file về mở bằng file://, hay mai này lớp cách ly đổi) thì giữ nguyên kho
# thật, không thì dữ liệu họ đã lưu bỗng biến mất.
POLYFILL_LUU_TRU = """<script>/* javis: kho lưu trữ tạm cho trang chia sẻ (gốc null) */
(function(){function kho(){var m=Object.create(null);function ks(){return Object.keys(m);}
return{getItem:function(k){k=String(k);return k in m?m[k]:null;},
setItem:function(k,v){m[String(k)]=String(v);},removeItem:function(k){delete m[String(k)];},
clear:function(){m=Object.create(null);},
key:function(i){var a=ks();i=Number(i);return i>=0&&i<a.length?a[i]:null;},
get length(){return ks().length;}};}
["localStorage","sessionStorage"].forEach(function(ten){
try{var s=window[ten];s.setItem("__javis_thu__","1");s.removeItem("__javis_thu__");return;}catch(e){}
try{Object.defineProperty(window,ten,{value:kho(),configurable:true});}catch(e){}});})();
</script>
"""

# Chèn NGAY SAU <head> nếu có, không thì sau <html>, không nữa thì sau khai báo doctype. Thứ tự
# này quan trọng: bản vá phải chạy TRƯỚC mọi script của trang, mà nhét trước doctype thì trình
# duyệt rơi vào chế độ quirks và bố cục của người ta vỡ.
_RE_HEAD = re.compile(r"<head\b[^>]*>", re.I)
_RE_HTML = re.compile(r"<html\b[^>]*>", re.I)
_RE_DOCTYPE = re.compile(r"<!doctype[^>]*>", re.I)


def chen_polyfill_luu_tru(html: str) -> str:
    """Trả về HTML đã gắn bản vá kho lưu trữ. Xem POLYFILL_LUU_TRU vì sao cần."""
    for re_moc in (_RE_HEAD, _RE_HTML, _RE_DOCTYPE):
        m = re_moc.search(html)
        if m:
            return html[:m.end()] + "\n" + POLYFILL_LUU_TRU + html[m.end():]
    return POLYFILL_LUU_TRU + html


def json_an_toan(o) -> str:
    return json.dumps(o, ensure_ascii=False)


# ---------------------------------------------------------------- trang HỘI THOẠI (0.171.0)
#
# Một đoạn chat được chia sẻ công khai. Server tự dựng, KHÔNG có script, cùng khung với trang
# markdown nên cùng CSP_TINH. Chỉ hiện câu người hỏi và câu Javis trả lời: tool, khối ngữ cảnh
# máy chèn vào đầu tin (file đính kèm, file đang ghim, ngữ cảnh giao diện, lệnh /plan) và khối
# điều khiển ẩn của Javis đều bị gỡ. Đó là chữ của máy, người đọc link không cần, và khối file
# đính kèm còn chứa đường dẫn trên máy chủ.

# Khớp `_KHOI_NGU_CANH` của dashboard/app.js (chuNguoiGo): khối đầu tin do giao diện tự chèn.
KHOI_NGU_CANH = ("[FILE ĐANG MỞ trong trình sửa của Javis:", "[File đính kèm", "[NGỮ CẢNH GIAO DIỆN:",
                 "[SKILL: ", "[CHẾ ĐỘ KẾ HOẠCH:", "[MỤC TIÊU:",
                 # 2026-11-30: the customer chat a "Talk to the agent" turn carries (inbox_agent_chat.CONTEXT_PREFIX).
                 "[CUSTOMER CHAT:",
                 "[GỬI QUA JAVIS GATE:")
_COMMENT_RE = re.compile(r"<!--[\s\S]*?-->")


def chu_nguoi_go(text: str) -> str:
    """Câu người dùng thật sự gõ: gỡ các khối ngữ cảnh ở đầu tin (cùng luật với chuNguoiGo)."""
    s = str(text or "")
    for _ in range(6):
        t = s.lstrip()
        if not any(t.startswith(k) for k in KHOI_NGU_CANH):
            break
        i = t.find("]\n\n")
        if i < 0:
            break
        s = t[i + 3:]
    return s.strip()


def chu_javis_hien(text: str) -> str:
    """Câu Javis hiện ra: bỏ HTML comment (khối điều khiển JAVIS_* luôn vô hình)."""
    return _COMMENT_RE.sub("", str(text or "")).strip()


def tin_cong_khai(tin: list) -> list:
    """Lọc danh sách tin của kho phiên thành [(vai, chữ)] để hiện công khai. Bỏ tin rỗng."""
    ra = []
    for m in tin or []:
        vai = m.get("role")
        if vai == "user":
            chu = chu_nguoi_go(m.get("content"))
        elif vai == "assistant":
            chu = chu_javis_hien(m.get("content"))
        else:
            continue
        if chu:
            ra.append((vai, chu))
    return ra


def trang_hoi_thoai(tieu_de: str, tin: list, goc_asset: str, meta: str = "", chan: str = "",
                    nhan_nguoi: str = "", nhan_javis: str = "Javis") -> str:
    """`tin` = [(vai, chữ)] đã lọc bằng tin_cong_khai. Chữ cả hai phía là markdown: câu người hỏi
    có trích dẫn (`> ...`) thì hiện thành khối trích dẫn như trong khung chat."""
    khoi = ["<h1>" + _esc(tieu_de) + "</h1>"]
    if meta:
        khoi.append('<p class="ht-meta">' + _esc(meta) + "</p>")
    for vai, chu in tin:
        lop, ai = ("tin-nguoi", nhan_nguoi) if vai == "user" else ("tin-javis", nhan_javis)
        khoi.append('<section class="tin %s"><div class="tin-ai">%s</div><div class="tin-than">%s</div></section>'
                    % (lop, _esc(ai), md_to_html(chu, goc_asset)))
    return trang(tieu_de, "\n".join(khoi), chan)
