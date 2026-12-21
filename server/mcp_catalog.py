"""
Catalog connector MCP - "kho kết nối" đi theo app (system/mcp-catalog.json).
Connector = MẪU (URL/command, cách đăng nhập, phân loại tool đọc/ghi).
Connection (mcp_store) = TÀI KHOẢN cụ thể user đã đấu theo mẫu đó.

Phân quyền: mỗi connection có perm, mỗi lượt chạy có mode (loop nền) - hub lấy mức CHẶT hơn:
  perm : readonly (chỉ tool đọc) | safe (thêm ghi thường, chặn danger) | full (tất cả)
  mode : suggest → ép readonly | auto → ép tối đa safe | full → theo perm
Tool đa hành động kiểu Pancake (1 tool, tham số action=list|create|...) phân loại theo
THAM SỐ qua arg_rules - enforcement thật diễn ra lúc tools/call (có args).
"""
import json
import kept
import re
import sys
from fnmatch import fnmatch
from pathlib import Path

ROOT = Path(__file__).parent.parent
CATALOG_PATH = ROOT / "system" / "mcp-catalog.json"

# Heuristic tên tool → nghi là "ghi" (fallback khi connector không khai tool_meta - vd custom).
# LƯU Ý: đây là denylist heuristic, connector lạ vẫn có thể lọt tool ghi tên khác thường -
# catalog connector chính chủ luôn khai tool_meta tường minh, custom thì khuyến nghị deny_tools.
WRITE_HINTS = ("create", "update", "delete", "add", "remove", "edit", "send", "set",
               "cancel", "refund", "pay", "post", "write", "upsert", "order", "purchase", "transaction",
               "reply", "accept", "invite", "join", "approve", "deploy", "publish", "upload",
               "execute", "submit", "launch", "react", "block", "kick",
               # Vá bảo mật 2026-11-05: những động từ này từng rơi vào "read" nên chạy được ở mức Chỉ đọc
               # (forward mail, share file, trash, chuyển tiền). Thà chặn nhầm một tool đọc của connector
               # tự thêm còn hơn để lọt một hành động; connector trong catalog khai tool_meta nên không bị ảnh hưởng.
               "forward", "share", "trash", "transfer", "move", "archive", "assign", "withdraw", "revoke",
               "grant", "rename", "insert", "patch", "replace", "merge", "subscribe", "enable", "disable",
               "notify", "restore", "import",
               # 2026-11-27 (issue #1865 review): Supabase's apply_migration, reset_branch, rebase_branch,
               # pause_project were read as reads, so a custom connection at Read only could migrate a database.
               "apply", "migrat", "reset", "rebase", "pause", "rollback", "drop", "truncate", "purge", "wipe")

PERM_RANK = {"readonly": 0, "safe": 1, "full": 2}
# "gated" (0.207.0, team_gate.py): a Team step that needs the owner's approval for outside actions. Caps like auto, so
# anything that does not know the gate fails closed; the hub lists the step's tools like full and asks the gate.
_MODE_CAP = {"suggest": "readonly", "auto": "safe", "full": "full", "gated": "safe"}

_cache = {"sig": None, "by_id": {}, "path": None}

# How long a checked catalog is trusted without looking at the disk again (2026-11-09). `load()` runs for every
# connection of every tool list (mcp_hub.discover_all), for every Zalo message and every bot list, and each run used to
# stat the catalog, the removed list and every pack folder. On the owner's VPS the disk sometimes took seconds per stat,
# and all of that ran on the event loop: `packs.signature` under `load()` was the top freeze, 53 s in 15 minutes.
# Changes made through Javis (installing or removing a pack, removing a connector) call `invalidate()` and show at once;
# a hand edit of the files shows within this many seconds.
CHECK_S = 2.0


def invalidate() -> None:
    """Make the next `load()` look at the disk again (a pack or a removed connector just changed)."""
    _LOADED.drop()


def _da_go():
    """Tập connector lõi người dùng đã GỠ. Rỗng nếu chưa gỡ gì, hoặc module lỗi.

    Import lazy và bọc try/except có chủ ý: `mcp_catalog` là module nền mà nửa server phụ
    thuộc vào, nên một file JSON lạ trong STATE_DIR không được phép làm nó ngừng nạp. Suy biến
    nghiêng về "thấy đủ năng lực" chứ không phải "Javis trống rỗng"."""
    try:
        import core_off
        return core_off.da_go("connectors")
    except Exception as e:
        print(f"[catalog] không đọc được danh sách đã gỡ: {e}", file=sys.stderr)
        return set()


def _lop_goi():
    """Connector do GÓI trong STATE_DIR cung cấp. Rỗng nếu chưa cài gói nào, hoặc module lỗi.

    Import lazy và bọc try/except cùng lý do với `_da_go`: `mcp_catalog` là module nền mà nửa
    server phụ thuộc vào, nên một thư mục lạ trong STATE_DIR không được phép làm nó ngừng nạp."""
    try:
        import packs
        return packs.connector_layers()
    except Exception as e:
        print(f"[catalog] không nạp được gói: {e}", file=sys.stderr)
        return {}


def _sig_goi():
    try:
        import packs
        return packs.signature()
    except Exception:
        return None


def load():
    """Nạp catalog. Trả dict id → connector: kho gốc, TRỪ cái người dùng gỡ, CỘNG cái gói thêm.

    Lọc ở ĐÂY, không ở `public_catalog()`. Lọc ở chỗ hiển thị thì thẻ mất khỏi giao diện nhưng
    tool vẫn đi ra tới engine qua `mcp_store.resolved` -> `mcp_hub.discover_all`, tức là "đã
    gỡ" thành một lời hứa sai. `load()` là nơi duy nhất mọi đường đi qua, nên nó là chỗ duy
    nhất lọc được một lần cho tất cả.

    Cache theo (chữ ký file catalog, chữ ký danh sách đã gỡ). Thiếu vế thứ hai thì gỡ một
    connector sẽ không có hiệu lực cho tới khi ai đó sửa file catalog, tức là không bao giờ.

    A checked catalog is trusted for CHECK_S; past that the event loop still gets it from memory while a helper
    thread does the check (`_LOADED`, kept.py), so no caller on the loop waits for the disk."""
    if _cache["sig"] is None:
        _LOADED.drop()            # never loaded, or the cache was emptied by hand: look at the disk now
    return _LOADED.get()


def _load_now():
    """The check itself: three signatures from the disk, and a re-read only when one of them changed."""
    try:
        st = CATALOG_PATH.stat()
        sig_file = (st.st_mtime_ns, st.st_size)
    except OSError:
        return {}
    go = _da_go()
    sig = (sig_file, tuple(sorted(go)), _sig_goi())
    if _cache["sig"] == sig and _cache["path"] == str(CATALOG_PATH):
        return _cache["by_id"]
    try:
        data = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        by_id = {c["id"]: c for c in data.get("connectors", []) if c.get("id")
                 and c["id"] not in go}
    except Exception as e:
        print(f"[catalog] lỗi đọc {CATALOG_PATH.name}: {e}", file=sys.stderr)
        return _cache["by_id"]   # file hỏng → giữ bản cache cũ
    # Gói PHỦ THÊM, không bao giờ ghi đè: `packs` đã từ chối mọi connector trùng id với kho
    # gốc, nên `setdefault` ở đây chỉ là chốt thứ hai cho chắc. Ghi đè được nghĩa là một gói
    # bẻ hướng được kết nối đang đăng nhập thật - xem `packs._kiem_connector`.
    for cid, con in (_lop_goi() or {}).items():
        by_id.setdefault(cid, con)
    _cache.update(sig=sig, by_id=by_id, path=str(CATALOG_PATH))
    return by_id


_LOADED = kept.Value(lambda: _load_now(), fresh_s=lambda: CHECK_S, key=lambda: str(CATALOG_PATH),
                     name="mcp_catalog.load")


def tat_ca():
    """Catalog ĐẦY ĐỦ, KHÔNG trừ cái đã gỡ. Chỉ dùng cho trang Ứng dụng để vẽ khu "Đã gỡ".

    Tách hẳn khỏi `load()` để không ai vô tình dùng nó ở đường chạy: mọi chỗ quyết định tool
    nào ra tới engine phải đi qua `load()`."""
    try:
        data = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        return {c["id"]: c for c in data.get("connectors", []) if c.get("id")}
    except Exception as e:
        print(f"[catalog] lỗi đọc {CATALOG_PATH.name}: {e}", file=sys.stderr)
        return {}


def get(cid):
    return load().get(cid)


def _icon_goi(con, gia_tri):
    """Icon của connector từ gói: đường dẫn trong gói -> URL tuyệt đối. Khác thì giữ nguyên.

    Chấp nhận cả `assets/x.png` (đúng như manifest mẫu) lẫn `x.png`, và cắt tiền tố `assets/`
    vì endpoint đã neo sẵn vào thư mục đó. Viết lại ở PHÍA SERVER nên `iconInner` trong
    console.js (vốn đã route dấu / sang <img>) không phải biết gói là gì."""
    v = str(gia_tri or "").strip()
    pid = (con or {}).get("_pack")
    if not pid or not v or v.startswith(("http://", "https://", "/")):
        return v
    v = v.lstrip("./")
    if v.startswith("assets/"):
        v = v[len("assets/"):]
    return f"/packs/{pid}/asset/{v}"


def key_family(con):
    """Which connectors may lend each other a sign-in key ("" = none).

    Every Google service signs in with the same kind of key: an OAuth client (client_id + client_secret) or a
    service account file, made once in one Google Cloud project. Google shows a client secret only once, when it
    is created, so a key the owner has lost can only come back from a connection that already holds it. The display
    `group` alone used to decide this, and Google Ads, Analytics, Merchant Center and Search Console sit outside the
    Google card (they are marketing tools), so their keys could neither be lent nor borrowed.

    Order: an explicit `key_family`, then the display group, then "google" for a Google OAuth provider. Other
    providers (Meta, Slack) stay out on purpose: nothing says their app keys carry over between connectors."""
    c = con or {}
    explicit = str(c.get("key_family") or "").strip()
    if explicit:
        return explicit
    group = str(c.get("group") or "").strip()
    if group:
        return group
    return "google" if str((c.get("auth") or {}).get("provider") or "").strip() == "google" else ""


def is_api_gateway(connector) -> bool:
    """The built-in custom API card (http_api_mcp.py), which has an API map and lets scripts write. A Store pack may
    not use transport internal (packs._TRANSPORT_CAM), so one that copies the `internal` field is not it."""
    return (isinstance(connector, dict) and connector.get("internal") == "http_api"
            and connector.get("transport") == "internal")


def public_catalog():
    """Bản cho UI - đủ vẽ kho + form đăng nhập, không lộ chi tiết nội bộ (validate/arg_rules)."""
    out = []
    for c in load().values():
        auth = c.get("auth") or {}
        out.append({
            "id": c["id"], "name": c.get("name", c["id"]),
            # Icon và trang hướng dẫn của gói là đường dẫn TRONG gói. Viết lại thành URL tuyệt
            # đối ở PHÍA SERVER, nên `iconInner` (console.js, vốn đã route dấu / sang <img>)
            # không phải biết gói là gì.
            "icon": _icon_goi(c, c.get("icon", "🔌")),
            "category": c.get("category", "Khác"), "description": c.get("description", ""),
            "status": c.get("status", "ready"), "transport": c.get("transport", "http"),
            "auth_type": auth.get("type", "apikey"),
            # `default`: giá trị dựng sẵn cho ô KỸ THUẬT mà người thường không tự biết điền
            # (vd URL hồ sơ agent UCP của Shopify). Form điền sẵn để user cứ bấm Kết nối là
            # xong, nhưng vẫn sửa được khi cần trỏ sang hồ sơ riêng.
            "fields": [{"key": f.get("key"), "label": f.get("label", f.get("key")),
                        "placeholder": f.get("placeholder", ""), "optional": bool(f.get("optional")),
                        "default": str(f.get("default", "") or ""),
                        "multiline": bool(f.get("multiline") or f.get("file"))}
                       for f in (auth.get("fields") or [])],
            "guide": auth.get("guide", ""),
            # Trang hướng dẫn NẰM TRONG gói chưa phục vụ được ở bản này: nó phải là markdown
            # render phía server ra HTML đã lọc, vì một trang HTML của tác giả lạ chạy trên
            # origin của dashboard thì chỉ cách endpoint cài gói đúng một lỗ XSS. Trả rỗng còn
            # hơn render một link chết. Phần chữ `guide` vẫn hiện bình thường.
            "guide_url": (auth.get("guide_url", "")
                          if not c.get("_pack") or str(auth.get("guide_url", "")).startswith(
                              ("http://", "https://")) else ""),
            "setup": auth.get("setup") or {},
            # Store pack holding this service's extra tools (0.73.0, Zalo -> javis.zalo): the QR flow offers it right after sign-in.
            "companion_pack": str(c.get("companion_pack") or ""),
            # Nhóm hiển thị (vd mọi dịch vụ Google gom về MỘT card) + wizard từng bước
            # thay guide tường chữ. steps: [{text, link?, link_label?, copy?}] -
            # copy="redirect" chèn ô sao chép Redirect URI ngay tại bước đó;
            # copy="domain" chèn ô sao chép tên miền trần (cho App Domains của Facebook).
            "group": c.get("group", ""), "group_line": c.get("group_line", ""),
            # Connectors of one family may reuse each other's sign-in key (see `key_family`).
            "key_family": key_family(c),
            "steps": [{"text": s.get("text", ""), "link": s.get("link", ""),
                       "link_label": s.get("link_label", ""), "copy": s.get("copy", "")}
                      for s in (auth.get("steps") or [])],
            "risk": c.get("risk", ""), "default_perm": c.get("default_perm", "readonly"),
            # QR sign-in through the connector's own command (0.680.0, qr_login.py), as opposed to Zalo's own path.
            # The dashboard picks the sign-in endpoint from this and shows `warnings` before the QR.
            "qr_login": bool(str(auth.get("type") or "") == "qr" and isinstance(auth.get("login"), dict)),
            "warnings": [str(w) for w in (auth.get("warnings") or []) if isinstance(w, str) and w.strip()][:12],
            # Có kho token riêng ngoài Javis → UI hiện nút "Đăng nhập lại Google (xoá quyền cũ)".
            # Chỉ trả CÓ hay KHÔNG (bool), không lộ tên biến môi trường ra frontend.
            "cred_dir": bool(c.get("cred_dir")),
            # Nguồn: connector do GÓI cấp không bao giờ được trông y hệt hàng chính chủ.
            "pack": c.get("_pack", ""), "pack_name": c.get("_pack_name", ""),
            # A card another card replaces (2026-11-27, the Google cards -> google-workspace-official): the Apps
            # page stops offering it for new connections; connections already made still show and keep running.
            "replaced_by": str(c.get("replaced_by") or ""),
            # The custom API card (http_api_mcp.py): its account menu shows the API map and a refresh button.
            "api_gateway": is_api_gateway(c),
        })
    import catalog_i18n   # lazy: catalog_i18n -> localefmt -> config, tránh vòng import
    return _pack_i18n(catalog_i18n.phu(out))


def _pack_i18n(entries: list) -> list:
    """Overlay a pack connector's own translations (`i18n: {"en": {...}}` in its connector file) for the UI language.

    The core catalog keeps its translations in `system/mcp-catalog.<lang>.json`, a file a pack cannot write. A pack
    carries them inside its connector instead. Only display text is taken (name, description, guide, risk, warnings),
    and a language the pack does not have falls back to the dashboard's fallback language (the catalog's own language
    keeps the original)."""
    try:
        import lang_registry
        import localefmt
        lang = lang_registry.chuan_hoa(str(localefmt.ngon_ngu_giao_dien() or "")) or lang_registry.MAC_DINH
        source, fallback = lang_registry.MAC_DINH, lang_registry.DU_PHONG_GIAO_DIEN
    except Exception:  # noqa: BLE001
        return entries
    import catalog_i18n
    cat = load()
    for e in entries:
        src = cat.get(e.get("id")) or {}
        if not src.get("_pack"):
            continue
        if src.get("_pack_names"):
            e["pack_name"] = lang_registry.chon_ban_dich(lang, src["_pack_names"])
        tr = src.get("i18n")
        if not isinstance(tr, dict):
            continue
        # Store packs write the catalog's own language first (lang_registry.MAC_DINH): that language without its own
        # entry keeps the original; any other falls back to the dashboard's fallback language.
        ov = tr.get(lang) or (tr.get(fallback) if lang != source else None)
        if not isinstance(ov, dict):
            continue
        catalog_i18n.apply_translation(e, ov)
        w = ov.get("warnings")
        if isinstance(w, list) and [x for x in w if isinstance(x, str) and x.strip()]:
            e["warnings"] = [str(x) for x in w if isinstance(x, str) and x.strip()][:12]
    return entries


def match_url(url):
    """Đoán connector từ URL (dùng khi migrate registry cũ). So sánh prefix sau khi bỏ '/' cuối."""
    u = (url or "").strip().rstrip("/")
    if not u:
        return None
    for c in load().values():
        cu = (c.get("url") or "").strip().rstrip("/")
        if cu and (u == cu or u.startswith(cu + "/")):
            return c["id"]
    return None


def build_headers(connector, secrets):
    """Dựng headers thật từ template auth.fields (vd 'Authorization: Bearer {api_key}')."""
    headers = {}
    for f in ((connector or {}).get("auth") or {}).get("fields", []):
        tpl = f.get("header")
        key = f.get("key")
        if not tpl or not key:
            continue
        name, _, val = tpl.partition(":")
        if not name.strip():
            continue
        headers[name.strip()] = val.strip().replace("{" + key + "}", str((secrets or {}).get(key, "")))
    return headers


def build_url(connector, secrets):
    """Dựng URL thật cho connector khai `url_template` (vd '{base_url}/mcp-server/http').

    Vì sao cần: hầu hết MCP có MỘT địa chỉ dùng chung nên catalog ghi cứng `url` là đủ. Nhưng
    loại TỰ DỰNG (n8n, và mọi thứ self-host sau này) thì server nằm trên tên miền của chính
    người dùng - địa chỉ là một phần THÔNG TIN ĐĂNG NHẬP, không phải hằng số của app. Cho khai
    template rồi ghép từ ô người dùng gõ, thay vì bắt họ rơi sang connector "custom" (mất hướng
    dẫn, mất phân loại quyền đọc/ghi, mất cảnh báo rủi ro).

    Trả "" khi connector không khai template hoặc ô nguồn còn trống - caller tự rơi về url tĩnh.
    """
    tpl = (connector or {}).get("url_template") or ""
    if not tpl:
        return ""
    out = tpl
    for f in ((connector or {}).get("auth") or {}).get("fields", []):
        key = f.get("key")
        if not key or ("{" + key + "}") not in out:
            continue
        val = str((secrets or {}).get(key, "")).strip()
        if not val:
            return ""                      # thiếu ô nguồn thì đừng đẻ ra URL cụt
        if f.get("url_base"):
            val = normalize_base_url(val)
            if not val:
                return ""
        out = out.replace("{" + key + "}", val)
    return "" if "{" in out else out


def normalize_base_url(raw):
    """Chuẩn hoá địa chỉ instance người dùng gõ. Trả "" nếu không dùng được.

    Người ta gõ đủ kiểu: thiếu scheme ("cty.app.n8n.cloud"), thừa gạch chéo cuối, hoặc dán
    nguyên URL đang mở trên trình duyệt kèm đường dẫn và tham số. Cắt về đúng scheme + host
    (+ cổng) thì ghép template mới ra địa chỉ đúng, thay vì để người dùng tự mò khi Test đỏ.
    """
    u = (raw or "").strip()
    if not u or re.search(r"\s", u):
        return ""                          # có khoảng trắng thì chắc chắn không phải địa chỉ
    if "://" not in u:
        u = "https://" + u
    try:
        from urllib.parse import urlsplit
        p = urlsplit(u)
    except Exception:
        return ""
    if p.scheme not in ("http", "https") or not p.hostname:
        return ""
    # urlsplit rất dễ dãi, gần như chuỗi nào cũng ra được "hostname". Siết bằng bộ ký tự hợp lệ
    # của tên miền/IP (ngoặc vuông cho IPv6), nếu không thì chữ gõ nhầm lọt thành URL rồi tới
    # lúc Test mới báo lỗi khó hiểu.
    if not re.fullmatch(r"[A-Za-z0-9._\-\[\]:%]+", p.netloc):
        return ""
    return f"{p.scheme}://{p.netloc.lower()}"


def _fill_tpl(node, vals):
    """Thay {key} trong MỌI chuỗi của một cây dict/list. Trả (cây_mới, thiếu_ô_nào)."""
    thieu = []
    if isinstance(node, dict):
        out = {}
        for k, v in node.items():
            sub, t = _fill_tpl(v, vals)
            thieu += t
            if sub is not None:
                out[k] = sub
        return (out or None), thieu
    if isinstance(node, list):
        out = []
        for v in node:
            sub, t = _fill_tpl(v, vals)
            thieu += t
            if sub is not None:
                out.append(sub)
        return (out or None), thieu
    if not isinstance(node, str):
        return node, thieu
    out = node
    for key in re.findall(r"\{([A-Za-z0-9_]+)\}", node):
        val = str(vals.get(key, "") or "").strip()
        if not val:
            thieu.append(key)
            return None, thieu      # thiếu ô nguồn thì BỎ HẲN nhánh, đừng gửi "{profile}" thô
        out = out.replace("{" + key + "}", val)
    return out, thieu


def build_inject_args(connector, secrets):
    """Tham số MẶC ĐỊNH connector tự chèn vào MỌI tools/call (catalog khai `inject_args`).

    Vì sao cần: đa số MCP nhận tham số thuần từ model. Nhưng có giao thức bắt MỖI lời gọi
    phải kèm một khối kỹ thuật CỐ ĐỊNH mà model không có cách nào biết - Shopify/UCP đòi
    `meta["ucp-agent"].profile` là URL hồ sơ agent, thiếu là 400 ở mọi tool. Bắt model tự
    điền thì (a) nó không biết điền gì, (b) sai một lần là hỏng cả phiên, (c) tốn token lặp
    lại ở từng lời gọi. Khai một lần trong catalog rồi để tầng client ghép vào thì mọi bộ
    não - Claude Code, Codex, engine API - đều gọi được mà không phải biết chuyện này.

    Giá trị lấy từ ô đăng nhập user gõ; ô để trống thì rơi về `default` khai trong catalog.
    Placeholder không có nguồn -> BỎ nhánh đó (đừng gửi "{...}" thô cho server).
    """
    tpl = (connector or {}).get("inject_args") or {}
    if not tpl:
        return {}
    vals = {}
    for f in ((connector or {}).get("auth") or {}).get("fields", []):
        key = f.get("key")
        if not key:
            continue
        vals[key] = (str((secrets or {}).get(key, "") or "").strip()
                     or str(f.get("default", "") or "").strip())
    out, _ = _fill_tpl(tpl, vals)
    return out or {}


def merge_inject_args(base, extra):
    """Ghép `extra` (mặc định của connector) XUỐNG DƯỚI `base` (model đưa) - base luôn thắng.

    Deep-merge theo dict để model ghi đè được đúng một nhánh con (vd tự đặt meta khác) mà
    không xoá mất phần còn lại. Không đụng list: thay cả list là ý định rõ ràng của model.
    """
    if not isinstance(extra, dict):
        return base
    out = dict(base or {})
    for k, v in extra.items():
        if k in out:
            if isinstance(out[k], dict) and isinstance(v, dict):
                out[k] = merge_inject_args(out[k], v)
            continue                    # model đã đưa giá trị -> giữ nguyên
        out[k] = v
    return out


def build_env(connector, secrets):
    """Dựng env thật từ auth.fields có khai 'env' (vd WEBCAKE_JWT). Bỏ qua giá trị rỗng.
    Field 'file' (dán nội dung file, vd service account JSON) KHÔNG map ở đây -
    mcp_store.resolved ghi ra file rồi mới gán env = đường dẫn.

    Connector còn khai được khối `env` TĨNH (hằng số kỹ thuật, KHÔNG phải secret) làm
    MẶC ĐỊNH - vd webcake-landing cần WEBCAKE_ENV=prod để package tự điền base URL API.
    Thứ hạng: ô đăng nhập user gõ > env tĩnh catalog; và env user tự đặt ở connection
    thắng cả hai (mcp_store.resolved đặt env connection trước rồi mới setdefault).
    Có khối này để KHỎI đẻ thêm ô nhập bắt user gõ URL kỹ thuật, cũng khỏi bắt user chạy
    lệnh login ngoài Javis."""
    env = {}
    for k, v in ((connector or {}).get("env") or {}).items():
        if k and v not in (None, ""):
            env[str(k)] = str(v)
    for f in ((connector or {}).get("auth") or {}).get("fields", []):
        ev = f.get("env")
        key = f.get("key")
        if not ev or not key or f.get("file"):
            continue
        val = str((secrets or {}).get(key, "") or "")
        if val:
            env[ev] = val
    return env


_MUC = {"read": 0, "write": 1, "danger": 2}


def _join_words(words, joined):
    """Merge each multi-word app name of `joined` (e.g. "SHARE_POINT") into one word, left to right.

    A tool slug is "<APP>_<VERB>_...", and an app name split on "_" can contain a verb: SharePoint
    tools start with SHARE, a write verb, so every SharePoint read was classed danger. Merged, the
    app name ("SHAREPOINT") matches no verb list. Only the exact consecutive words merge, so
    SHARE_POINT_SHARE_FILE still keeps its own SHARE.
    """
    phrases = []
    for j in joined or []:
        parts = [w for w in re.split(r"[^A-Za-z0-9]+", str(j).upper()) if w]
        if len(parts) > 1:
            phrases.append(parts)
    if not phrases:
        return words
    out, i = [], 0
    while i < len(words):
        for parts in phrases:
            if words[i:i + len(parts)] == parts:
                out.append("".join(parts))
                i += len(parts)
                break
        else:
            out.append(words[i])
            i += 1
    return out


def _loai_hanh_dong_con(rule, item):
    """Phân loại MỘT hành động con bên trong tool cổng (xem `call_rules`). Fail-closed: không
    nhận ra là đọc thì trả mức `else` của luật (mặc định danger)."""
    tren_loi = str(rule.get("else") or "danger")
    if not isinstance(item, dict):
        return tren_loi
    key = rule.get("key") or ""
    v = item.get(key)
    if v is None:
        v = rule.get("default")
    if v is None:
        return tren_loi
    v = str(v).strip()
    if [x for x in rule.get("read_values", []) if str(x).lower() == v.lower()]:
        return "read"
    # Tool gộp nhiều lệnh theo một tham số (GitHub `label_write`: method create/update/delete):
    # khai lệnh nào là ghi, lệnh nào nguy hiểm, để tạo nhãn chạy ở Ghi nháp mà xoá nhãn vẫn cần
    # Toàn quyền. Lệnh lạ (bên thứ 3 thêm sau) không có trong danh sách nào thì rơi về `else`.
    if [x for x in rule.get("danger_values", []) if str(x).lower() == v.lower()]:
        return "danger"
    if [x for x in rule.get("write_values", []) if str(x).lower() == v.lower()]:
        return "write"
    tu = set(_join_words([w for w in re.split(r"[^A-Za-z0-9]+", v.upper()) if w], rule.get("joined_words")))
    doc = {str(x).upper() for x in rule.get("read_tokens", [])}
    ghi = {str(x).upper() for x in rule.get("write_tokens", [])}
    # Đọc chỉ khi có động từ đọc VÀ không dính một động từ ghi nào: `GMAIL_FETCH_EMAILS` là đọc,
    # `GMAIL_LIST_AND_DELETE` thì không. Tên lạ không có động từ nào quen cũng không phải đọc.
    if doc and (tu & doc) and not (tu & ghi):
        return "read"
    return tren_loi


def _loai_theo_call_rule(rule, args):
    """Mức NẶNG NHẤT trong danh sách hành động con của một lời gọi tool cổng. Danh sách rỗng,
    sai kiểu hoặc vắng hẳn đều fail-closed về mức `else`."""
    tren_loi = str(rule.get("else") or "danger")
    # Luật KHÔNG khai `items`: tool cổng chạy MỘT hành động con, tên nằm ngay ở cấp ngoài của
    # args (Hostinger 2.x `execute`: {"operation": ..., "params": ...}), nên chính args là món.
    items = _call_rule_items(rule, args)
    if items is None:
        return tren_loi
    muc = "read"
    for it in items:
        loai = _loai_hanh_dong_con(rule, it)
        if _MUC.get(loai, 2) > _MUC.get(muc, 0):
            muc = loai
    return muc


def _call_rule_items(rule, args):
    """Danh sách hành động con của một lời gọi theo luật, hoặc None khi args sai kiểu."""
    items = args.get(rule["items"]) if rule.get("items") else [args]
    return items if isinstance(items, list) and items else None


def call_rule_floor(rule):
    """Mức NHẸ NHẤT mà một luật `call_rules` có thể cho ra. Dùng lúc LIỆT KÊ tool (chưa có args):
    tool có lệnh đọc thì hiện ở mức Chỉ đọc, tool chỉ có lệnh ghi (vd `label_write`) thì chỉ hiện
    từ mức Ghi nháp. Hiện nó ở mức Chỉ đọc là mời model gọi một tool chắc chắn bị chặn."""
    if rule.get("read_values") or rule.get("read_tokens"):
        return "read"
    if rule.get("write_values") or str(rule.get("else") or "danger") == "write":
        return "write"
    if str(rule.get("else") or "danger") == "read":
        return "read"
    return "danger"


def call_rule(connector, tool):
    """Luật phân loại theo hành động con của tool cổng, hoặc None."""
    rules = (connector or {}).get("call_rules") or {}
    t = (tool or "").lower()
    for ten, rule in rules.items():
        if fnmatch(t, str(ten).lower()):
            return rule
    return None


# ---- SQL reads on a server that enforces read-only itself (issue #1865, 2026-11-27) --------------------------------
# Supabase's official MCP server, opened with `read_only=true` on its URL, runs every query in a read-only Postgres
# transaction. Its one SQL tool is `execute_sql`, which the name heuristic files as a write ("execute"), so a
# connection set to Read only could not even SELECT. A tool listed in `sql_read_tools` is a read when its query is ONE
# plain SELECT (checked below); anything else keeps the old class. Both locks stay: the server's read-only transaction,
# and this parse. Only a URL that proves the lock (`with_server_read_only`) gets the list; no other connector changes.
SUPABASE_MCP_HOSTS = ("mcp.supabase.com",)
_SQL_WRITE_WORDS = __import__("re").compile(
    r"\b(insert|update|delete|merge|upsert|truncate|drop|alter|create|grant|revoke|copy|into|vacuum|analyze|"
    r"reindex|cluster|refresh|listen|notify|unlisten|prepare|deallocate|discard|reset|security\s+definer|"
    r"comment\s+on|lock\s+table|for\s+(update|share|no\s+key\s+update|key\s+share))\b", __import__("re").I)
# Functions that act although a SELECT calls them: end sessions, change settings, sleep, touch files or the network.
_SQL_ACTING_FUNCS = __import__("re").compile(
    r"\b(pg_terminate_backend|pg_cancel_backend|pg_reload_conf|pg_rotate_logfile|pg_switch_wal|"
    r"pg_create_restore_point|set_config|pg_sleep\w*|lo_import|lo_export|lo_unlink|lo_create|dblink\w*|"
    r"pg_read_file|pg_read_binary_file|pg_ls_\w+|pg_stat_file|nextval|setval|pg_advisory\w*|pg_notify|"
    r"pg_logical_emit_message|http\w*|net\.\w+|query_to_xml\w*)\s*\(", __import__("re").I)
_SQL_START = __import__("re").compile(r"^\(*\s*(select|with|explain|values|table)\b", __import__("re").I)


def _sql_strip(sql: str) -> str:
    """The query without comments, string literals, dollar-quoted bodies and quoted identifiers (so 'delete' inside a
    string or a column named "update" is not read as a statement). Unterminated quoting returns "" (refused)."""
    import re
    s = str(sql or "")
    out, i, n = [], 0, len(s)
    while i < n:
        c = s[i]
        if s.startswith("--", i):
            j = s.find("\n", i)
            i = n if j < 0 else j
            out.append(" ")
            continue
        if s.startswith("/*", i):
            j = s.find("*/", i + 2)
            if j < 0:
                return ""
            i = j + 2
            out.append(" ")
            continue
        if c in ("'", '"'):
            j = i + 1
            while True:
                j = s.find(c, j)
                if j < 0:
                    return ""
                if j + 1 < n and s[j + 1] == c:
                    j += 2
                    continue
                break
            i = j + 1
            out.append(" x ")
            continue
        m = re.match(r"\$([A-Za-z_][A-Za-z0-9_]*)?\$", s[i:])
        if c == "$" and m:
            tag = m.group(0)
            j = s.find(tag, i + len(tag))
            if j < 0:
                return ""
            i = j + len(tag)
            out.append(" x ")
            continue
        out.append(c)
        i += 1
    return "".join(out)


def is_read_only_sql(sql) -> bool:
    """True only for ONE statement that reads: SELECT / WITH ... SELECT / EXPLAIN (not ANALYZE) / VALUES / TABLE, with
    no data-modifying CTE, SELECT INTO, row lock or acting function. Anything unclear is False (fail closed)."""
    body = _sql_strip(sql).strip()
    while body.endswith(";"):
        body = body[:-1].rstrip()
    if not body or ";" in body or len(body) > 20000:
        return False
    if not _SQL_START.match(body):
        return False
    return not (_SQL_WRITE_WORDS.search(body) or _SQL_ACTING_FUNCS.search(body))


def supabase_read_only(url) -> bool:
    """The URL is Supabase's official MCP server locked to read-only and to one project."""
    from urllib.parse import parse_qs, urlsplit
    try:
        u = urlsplit(str(url or "").strip())
    except ValueError:
        return False
    if u.scheme != "https" or (u.hostname or "").lower() not in SUPABASE_MCP_HOSTS:
        return False
    q = {k.lower(): v for k, v in parse_qs(u.query).items()}
    ro = [str(v).strip().lower() for v in q.get("read_only", [])]
    return ro == ["true"] and bool([v for v in q.get("project_ref", []) if str(v).strip()])


def with_server_read_only(connector, conn):
    """`connector` plus `sql_read_tools` when this connection's server enforces read-only itself; else unchanged."""
    if not supabase_read_only((conn or {}).get("url")):
        return connector
    return {**(connector or {}), "sql_read_tools": ["execute_sql"]}


def classify(connector, tool, args=None, unknown="read"):
    """'read' | 'write' | 'danger' cho MỘT lời gọi tool (tên GỐC, không namespace).
    args=None (lúc tools/list) → tool đa hành động tạm coi 'read' để còn LIỆT KÊ được;
    chặn thật diễn ra lúc tools/call khi đã có args.
    `unknown`: the class of a tool nothing declares and whose name holds no write verb. "read" for the owner, as
    always; the hub passes "write" for an account that is not the owner, so an undeclared tool is never a read."""
    c = connector or {}
    meta = c.get("tool_meta") or {}
    t = (tool or "").lower()

    def _in(patterns):
        return any(fnmatch(t, str(p).lower()) for p in (patterns or []))

    if _in(meta.get("read")):
        return "read"
    if t in [str(x).lower() for x in (c.get("sql_read_tools") or [])]:
        # Listed only when the server itself runs read-only (see `with_server_read_only`): listing it is safe, and a
        # call is a read only for one plain SELECT. Any other query keeps the old class, so Read only still blocks it.
        if not isinstance(args, dict):
            return "read"
        if is_read_only_sql(args.get("query", args.get("sql"))):
            return "read"
        return "write"

    # TOOL CỔNG (vd COMPOSIO_MULTI_EXECUTE_TOOL): một tool chạy HÀNG LOẠT hành động con, mỗi cái
    # một tên riêng nằm trong args (tools[].tool_slug). Phân loại theo tên tool cổng thì chỉ có
    # hai lựa chọn tệ: coi là nguy hiểm (mức Chỉ đọc không đọc được gì, vụ 24/09: Javis chỉ còn
    # công cụ tìm kiếm của Composio nên không đọc nổi lịch dù đã nối) hoặc coi là đọc (lọt lệnh
    # gửi mail). Luật `call_rules` phân loại TỪNG hành động con rồi lấy mức nặng nhất.
    cr = call_rule(c, tool)
    if cr is not None:
        if not isinstance(args, dict):
            return call_rule_floor(cr)   # lúc LIỆT KÊ: mức nhẹ nhất có thể, chặn thật lúc gọi
        return _loai_theo_call_rule(cr, args)

    rules = c.get("arg_rules") or {}
    param = rules.get("param")
    # args=None (lúc tools/list) → rơi xuống phân loại TĨNH (danger/write list + heuristic).
    # Tool đa hành động muốn được liệt kê ở mức readonly thì hub tự kiểm schema (xem discover_all).
    # args là dict nhưng THIẾU param → cũng rơi xuống tĩnh (fail-closed: pos_order thiếu action = danger).
    if param and isinstance(args, dict) and args.get(param) is not None:
        v = str(args.get(param)).lower()
        if v in [str(x).lower() for x in rules.get("read_values", [])]:
            return "read"
        if any(v == p or v.startswith(p) for p in [str(x).lower() for x in rules.get("read_prefixes", [])]):
            return "read"
        return "danger" if _in(meta.get("danger")) else "write"

    if _in(meta.get("danger")):
        return "danger"
    if _in(meta.get("write")):
        return "write"
    if param and not isinstance(args, dict):
        return "read"   # đa hành động, chưa có args → xem ghi chú docstring
    if any(h in t for h in WRITE_HINTS):
        return "write"
    return unknown if unknown in ("read", "write", "danger") else "read"


def stricter(perm, other):
    """The lower of two connection levels. A level this version does not know counts as full, as elsewhere."""
    perm = perm if perm in PERM_RANK else "full"
    other = other if other in PERM_RANK else "full"
    return perm if PERM_RANK[perm] <= PERM_RANK[other] else other


def effective_perm(perm, mode):
    """Mức quyền HIỆU LỰC = chặt hơn giữa perm của connection và trần của mode."""
    perm = perm if perm in PERM_RANK else "full"
    cap = _MODE_CAP.get((mode or "full").strip().lower(), "full")
    return perm if PERM_RANK[perm] <= PERM_RANK[cap] else cap


def allowed(connector, perm, mode, tool, args=None, unknown="read"):
    """(ok, lý_do_chặn_tiếng_Việt). Lớp CỨNG - không phụ thuộc prompt. `unknown`: see classify."""
    eff = effective_perm(perm, mode)
    if eff == "full":
        return True, ""
    cls = classify(connector, tool, args) if unknown == "read" else classify(connector, tool, args, unknown)
    if cls == "read":
        return True, ""
    if eff == "safe" and cls == "write":
        return True, ""
    vi_sao = ("loop/chạy nền đang ở chế độ giới hạn" if (mode or "full") in ("suggest", "auto")
              else "kết nối đang đặt mức quyền hạn chế")
    loai = "NGUY HIỂM (tiền/đơn/gửi tin)" if cls == "danger" else "ghi"
    # Tool cổng: nêu đúng lệnh con bị chặn. Chỉ nói "COMPOSIO_MULTI_EXECUTE_TOOL bị chặn" thì
    # model tưởng cả cổng hỏng, trong khi các lệnh đọc đi cùng cổng đó vẫn chạy được.
    cr = call_rule(connector, tool)
    if cr is not None and isinstance(args, dict):
        # Lệnh con VƯỢT mức hiệu lực: ở Chỉ đọc là mọi lệnh không đọc, ở Ghi nháp là lệnh nguy hiểm.
        tran = _MUC["read"] if eff == "readonly" else _MUC["write"]
        ten = [str((it or {}).get(cr.get("key") or "") or cr.get("default") or "?")
               for it in (_call_rule_items(cr, args) or [])
               if _MUC.get(_loai_hanh_dong_con(cr, it), 2) > tran]
        if ten:
            con_chay = ("Lệnh đọc vẫn chạy được ở mức này" if eff == "readonly"
                        else "Lệnh đọc và lệnh ghi thường vẫn chạy được ở mức này")
            if cr.get("items") and eff == "readonly":
                con_chay = "Lệnh đọc (LIST, GET, FETCH, SEARCH...) vẫn chạy được ở mức này"
            return False, (f"Lệnh {', '.join(ten[:8])} qua '{tool}' bị chặn: thao tác {loai} trong khi "
                           f"{vi_sao} (mức hiệu lực: {eff}). {con_chay}. Muốn sửa/gửi/xoá thì bảo "
                           f"người dùng nâng quyền ở trang Ứng dụng.")
    return False, (f"Tool '{tool}' bị chặn: thao tác {loai} trong khi {vi_sao} (mức hiệu lực: {eff}). "
                   f"Nâng quyền ở trang Ứng dụng nếu thật sự cần.")
