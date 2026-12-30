"""Trang Gói: xem, cài từ tệp .zip, bật tắt, gỡ.

Bóc thành module riêng ngay từ đầu thay vì viết thẳng vào main.py (đã 14.6k dòng). Theo đúng
hai luật ở `routes/__init__.py`: không bao giờ `import main`, và lời gọi `register` trong
main.py phải nằm đúng vị trí vì `tests/python/route_table.json` khoá cả thứ tự.

Xác thực: mọi endpoint ở đây đòi PHIÊN ĐĂNG NHẬP THẬT
-----------------------------------------------------
Middleware xác thực của main.py chỉ chạy khi `cfgmod.gate_active()` là True, mà hàm đó trả
False trên một bản cài local chưa đặt mật khẩu. Với các trang khác thì đó là lựa chọn thoải mái
có chủ ý; với TRANG NÀY thì không, vì cài một gói là chạy mã lạ trong tiến trình server. Nên
`_doi_phien` kiểm độc lập, không phụ thuộc cổng chung.

Và cài KHÔNG nhận API token: token dành cho tự động hoá, mà "tự động cài một gói" đúng là thứ
không nên có đường tồn tại. Đường cài phải có người ngồi trước màn hình.

Cài hai bước
------------
`POST /packs/inspect` mở tệp, kiểm mọi luật, giải nén vào staging (NGOÀI thư mục kho, nên chưa
gì được nạp) rồi trả về đúng cái sắp xảy ra kèm `sha256`. `POST /packs/install` chỉ nhận nếu
người gọi đưa lại đúng sha256 đó - ràng buộc này làm cái đã hiện ra trên màn hình phải chính là
cái được cài.
"""
import asyncio
import inspect
import sys
from dataclasses import dataclass
from typing import Any, Callable

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse

import pack_details
import pack_install
import pack_signing
import packs
import packs_fetch
import packs_store
import paid_packs
import license_signin
import localefmt
import config as cfgmod

# Chỉ ảnh, và KHÔNG SVG: một SVG phục vụ cùng origin thì trơ trong thẻ <img> nhưng chạy script
# khi người dùng mở thẳng nó ra một tab, tức là XSS trên chính origin của dashboard.
ANH = {".png": "image/png", ".webp": "image/webp", ".jpg": "image/jpeg",
       ".jpeg": "image/jpeg", ".gif": "image/gif"}

MAX_UPLOAD = pack_install.MAX_ZIP


@dataclass
class PacksDeps:
    """Thứ duy nhất cần từ main: cách hỏi "request này có phiên đăng nhập thật không"."""
    co_phien: Callable[[Request], bool]
    lam_moi_hub: Callable[[], None]
    brain_root: Callable[[str], str]
    # 2026-11-11: a pack just placed or removed assistant files in this brain root. main brings the Auto registry in
    # step (agent_presence.sync) and tells the open tabs. May be async. Default: nothing (tests, tools).
    agents_changed: Callable[[str], Any] = lambda root: None


_DEPS: PacksDeps = None


def _nn(v, mac=""):
    """`name`/`description` là map đa ngôn ngữ. Lấy tiếng Việt, rơi về en, rồi về giá trị đầu."""
    if isinstance(v, dict):
        return v.get("vi") or v.get("en") or next(iter(v.values()), mac)
    return str(v or mac)


def _nhom(g: dict) -> str:
    """Tên NHÓM hiển thị của một mục trong kho.

    Gộp theo CHỮ NGƯỜI ĐỌC THẤY chứ không theo mã. Danh mục kho khai `category` là mã máy
    (`ban-hang`) kèm `category_label` để hiện; còn catalog connector đi kèm app từ xưa tới nay
    chỉ có một trường `category` viết thẳng tiếng Việt ("Bán hàng"). Gộp theo mã thì hai thứ
    cùng nghĩa nằm ở hai nhóm rời nhau, và cột nhóm bên trái hiện "Bán hàng" hai lần."""
    return _nn(g.get("category_label")) or str(g.get("category") or "") or "Khác"


def _id_app_dang_cap() -> set:
    """Id connector app đang THẬT SỰ cấp - đã trừ những cái người dùng gỡ đi.

    Trừ phần đã gỡ mới đúng: gỡ xong thì id không còn bị chiếm, nên gói trong kho cấp đúng id
    đó phải hiện ra và cài được. Không trừ thì người dùng gỡ một dịch vụ của app rồi không có
    đường nào lấy lại bản của kho."""
    try:
        import core_off
        import mcp_catalog
        return set(mcp_catalog.tat_ca() or {}) - core_off.da_go("connectors")
    except Exception:
        return set()


def _connector_cua_app() -> list:
    """Connector ship theo app, đóng gói lại thành mục của kho.

    `tat_ca()` trả về catalog ĐẦY ĐỦ kể cả cái đã gỡ - đúng thứ cần ở đây, vì cái đã gỡ phải
    hiện ra để bấm cài lại được. Cố ý KHÔNG lấy connector do gói cấp: gói đó đã là một mục
    riêng trong kho rồi, liệt kê thêm connector của nó là đếm hai lần."""
    try:
        import core_off
        import mcp_catalog
        # Khoá là "connectors" số NHIỀU (`core_off.LOAI`). Gõ số ít thì `da_go` trả rỗng một
        # cách hoàn toàn im lặng, và mọi connector mãi mãi hiện là "đã cài" - kể cả cái vừa gỡ.
        import catalog_i18n
        import lang_registry
        fallback = lang_registry.DU_PHONG_GIAO_DIEN
        translations = catalog_i18n.lop_phu(fallback)
        da_go = core_off.da_go("connectors")
        ra = []
        for cid, c in (mcp_catalog.tat_ca() or {}).items():
            # Chạy LỆNH thì là bậc code, dù không một dòng Python nào: `transport: stdio` khiến
            # Javis chạy `npx` với toàn bộ biến môi trường của máy chủ.
            code = str(c.get("transport") or "http").lower() == "stdio" or bool(c.get("command"))
            nhom = str(c.get("category") or "Khác")
            labels = {"name": {"vi": c.get("name", cid)}, "description": {"vi": c.get("description", "")}}
            translated = translations.get(cid)
            if isinstance(translated, dict):
                for field, values in labels.items():
                    value = translated.get(field)
                    if isinstance(value, str) and value.strip():
                        values[fallback] = value
            ra.append({
                "id": cid, "kind": "connector", **labels,
                "version": "", "author": {"name": "Javis"},
                "category": nhom, "category_label": {"vi": nhom}, "nhom": nhom,
                "tier": "code" if code else "data",
                "verified": True, "icon": c.get("icon", ""),
                "installed": cid not in da_go, "installed_version": "",
                "nguon": "app",
                "download": {"url": "", "sha256": "", "size": 0},
            })
        return ra
    except Exception as e:
        # Kho vẫn phải vẽ được nếu chỗ này hỏng: mục tải từ kho không dính dáng gì tới catalog.
        print(f"[packs] không gộp được connector của app vào kho: {e}", file=sys.stderr)
        return []


def _gone_from_brain(pid: str, hang: dict, g: dict) -> bool:
    """True when this installed pack is only brain items (no connector, no plugin) and none is left.

    A pack with a connector or a plugin stays installed whatever happens in the brain: those live in the
    pack folder and keep working."""
    if (hang.get("connectors") or []) or (hang.get("plugins") or []):
        return False
    prov = g.get("provides") or {}
    if (prov.get("connectors") or []) or (prov.get("plugins") or []):
        return False
    if not any(prov.get(k) for k in ("agents", "workflows", "skills")):
        return False
    try:
        import pack_vault
        return pack_vault.con_lai(pid)["present"] == 0
    except Exception:
        return False


def _items_brain(pid: str, brain: str) -> dict:
    """pack_vault.brain_of for the brain the dashboard has open (`brain` as the dashboard sends it). Never raises:
    a Store page must not fail over a label."""
    try:
        import pack_vault
        return pack_vault.brain_of(pid, _DEPS.brain_root(str(brain or "brain")) if brain else "")
    except Exception:       # noqa: BLE001
        return {"brain": "", "name": "", "present": 0, "here": 0, "other": False, "names": []}


async def _agents_changed(root: str) -> None:
    """Tell main that the assistant files of brain `root` changed. Never fails the install or uninstall it follows."""
    if not root:
        return
    try:
        res = _DEPS.agents_changed(root)
        if inspect.isawaitable(res):
            await res
    except Exception as e:  # noqa: BLE001
        print(f"[packs] agents_changed: {type(e).__name__}: {e}", file=sys.stderr)


def _pack_brains(pid: str) -> list:
    """The brain roots that hold items pack `pid` placed (one pack can be in several brains), [] when none."""
    try:
        import pack_vault
        return pack_vault.brains(pid)
    except Exception:  # noqa: BLE001
        return []


def _tu_choi():
    # A local install with no password has every other page open, yet no session can exist, so the
    # Store stayed shut with nothing saying why (owner report 2026-11-17). `need_password` lets the page
    # say a sign-in password must be set first and send the user to Account instead of "Sign in".
    no_password = not cfgmod.auth_enabled()
    return JSONResponse({"ok": False, "need_password": no_password,
                         "error": localefmt.chu("Javis Store cần mật khẩu đăng nhập. Đặt mật khẩu ở trang Tài khoản rồi đăng nhập.",
                                                "Javis Store needs a sign-in password. Set one on the Account page, then sign in.")
                         if no_password else
                         localefmt.chu("Cần đăng nhập vào Javis để quản lý gói.",
                                       "Sign in to Javis to manage packs.")},
                        status_code=401)


async def _signature_verdict(inspected: dict, url: str, from_store: bool) -> dict:
    """Signature verdict of a downloaded pack (`pack_signing.check_download`) against the store index.

    The index comes from the cache when fresh. When the verdict is a refusal, the index is fetched once more before
    it stands: an index cached before the store started signing (or before this Javis kept `sig`) must not refuse a
    pack the store has signed since."""
    alts = packs_fetch.store_alternates(url)
    d = await packs_store.lay()
    v = pack_signing.check_download(inspected, url, d.get("packs") or [], from_store, alts)
    if v["state"] == pack_signing.REFUSED:
        d = await packs_store.lay(lam_moi=True)
        v = pack_signing.check_download(inspected, url, d.get("packs") or [], from_store, alts)
    return v


async def _paid_install_entry(inspected: dict, url: str) -> tuple:
    """(is_paid, entry) of a downloaded pack, from the index (cache when fresh) and the built-in paid catalog."""
    # Only a download from the Javis cloud or a built-in paid id may wait on the network; any other install reads the
    # cached index as it is, so a free install never blocks on the Store.
    if paid_packs.is_api_url(url) or str((inspected or {}).get("id") or "") in paid_packs.CATALOG:
        index = (await packs_store.lay()).get("packs") or []
    else:
        index = packs_store._doc_cache().get("packs") or []
    return await paid_packs.install_entry(inspected, url, index)


async def _paid_signature_verdict(inspected: dict, url: str, entry) -> dict:
    """pack_signing.check_paid, asked once more with a fresh index and a fresh latest.json before a refusal stands:
    a release published after the cached answer must not be refused."""
    d = await packs_store.lay()
    v = pack_signing.check_paid(inspected, entry, url, d.get("packs") or [])
    if v["state"] != pack_signing.REFUSED:
        return v
    d = await packs_store.lay(lam_moi=True)
    index = d.get("packs") or []
    paid, entry = await paid_packs.install_entry(inspected, url, index)
    if not paid:    # the fresh index lists it as a free pack now: the free rules apply
        return await _signature_verdict(inspected, url, False) if pack_signing.enforced() else {"state": pack_signing.OFF}
    pid = str(inspected.get("id") or "")
    if isinstance(entry, dict) and entry.get("catalog") == "builtin":
        entry = paid_packs.entry(pid, await paid_packs.latest(pid, force=True))
    return pack_signing.check_paid(inspected, entry, url, index)


def _make_router() -> APIRouter:
    router = APIRouter()

    @router.get("/packs")
    async def packs_list(request: Request):
        if not _DEPS.co_phien(request):
            return _tu_choi()
        return {"packs": packs.installed(), "dir": str(packs.PACKS_DIR),
                "disabled": packs.tat_het(), "ledger": pack_install.doc_so(),
                "previous": pack_install.previous_versions(),
                "max_mb": MAX_UPLOAD // 1024 // 1024}

    @router.post("/packs/inspect")
    async def packs_inspect(request: Request, file: UploadFile = File(...)):
        """Soi tệp .zip rồi trả về đúng cái sắp xảy ra. Chưa đặt gì vào kho."""
        if not _DEPS.co_phien(request):
            return _tu_choi()
        # Đọc theo KHỐI và bỏ ngay khi vượt trần: `await file.read()` nạp cả tệp vào RAM rồi
        # mới kiểm, tức một tệp 2GB làm hết bộ nhớ máy chủ trước khi tới được dòng kiểm.
        khoi, tong = [], 0
        while True:
            b = await file.read(1 << 20)
            if not b:
                break
            tong += len(b)
            if tong > MAX_UPLOAD:
                return JSONResponse({"ok": False, "stage": "verify",
                                     "error": localefmt.chu(f"tệp quá lớn, trần {MAX_UPLOAD // 1024 // 1024}MB",
                                                            f"file too large, limit {MAX_UPLOAD // 1024 // 1024}MB")},
                                    status_code=413)
            khoi.append(b)
        # E3a: a zip uploaded by hand is never refused for its signature. Once Javis trusts a key it is marked
        # "unverified" (the consent screen says so) unless it is exactly a signed store release.
        return pack_install.mark_local_signature(pack_install.soi(b"".join(khoi), (file.filename or "").strip()))

    @router.post("/packs/install")
    async def packs_install(request: Request):
        if not _DEPS.co_phien(request):
            return _tu_choi()
        d = await request.json()
        # `source` do client gửi lại nguyên văn từ kết quả soi, chỉ để GHI VÀO SỔ cho biết gói
        # này đến từ đâu. Không có gì trong hệ thống tin vào nó, nên nó chỉ là ghi chú.
        ng = d.get("source") if isinstance(d.get("source"), dict) else None
        if ng:
            ng = {"kind": str(ng.get("kind") or "")[:16], "url": str(ng.get("url") or "")[:500]}
        # Brain ĐANG MỞ lúc bấm Cài. Agent/workflow/skill thuộc về một brain cụ thể (khác
        # connector và plugin vốn dùng chung mọi brain), nên "cài vào tất cả" là áp đặt: người
        # dùng có brain việc và brain cá nhân, và họ không muốn mọi thứ ở cả hai nơi.
        root = _DEPS.brain_root(str(d.get("brain") or "brain"))
        r = pack_install.cai(str(d.get("staging_id") or ""),
                             str(d.get("consent_sha256") or ""),
                             enable=bool(d.get("enable")), nguon=ng,
                             brain_root=root)
        if r.get("ok"):
            _DEPS.lam_moi_hub()
            # The pack's assistants are back in the brain: the Auto registry takes its own back at once, so nobody
            # has to open the Partners page (or confirm 17 cards) before a team or a goal can use them again.
            await _agents_changed(root)
        return r if r.get("ok") else JSONResponse(r, status_code=400)

    @router.post("/packs/toggle")
    async def packs_toggle(request: Request):
        if not _DEPS.co_phien(request):
            return _tu_choi()
        d = await request.json()
        r = pack_install.dat_bat_tat(str(d.get("id") or ""), bool(d.get("enabled")))
        if r.get("ok"):
            _DEPS.lam_moi_hub()
        return r if r.get("ok") else JSONResponse(r, status_code=400)

    @router.post("/packs/add-to-brain")
    async def packs_add_to_brain(request: Request):
        """Put an installed pack's assistants, workflows and skills into the brain open now (16/11/2026).

        The pack is already on the machine (checked and consented to when it was installed), so this copies from its
        folder and downloads nothing. The same rules as an install apply: the user's own files are never
        overwritten, a name clash puts the pack's copy in under a free name."""
        if not _DEPS.co_phien(request):
            return _tu_choi()
        d = await request.json()
        pid = str(d.get("id") or "").strip()
        thu_muc = packs.PACKS_DIR / pid
        if (not packs._ID_RE.match(pid) or pid not in pack_install.doc_so() or not thu_muc.is_dir()
                or packs.PACKS_DIR.resolve() not in thu_muc.resolve().parents):
            return JSONResponse({"ok": False, "error": localefmt.chu("Gói này chưa được cài trên máy.",
                                                                 "This pack is not installed on this machine.")},
                                status_code=404)
        root = _DEPS.brain_root(str(d.get("brain") or "brain"))
        import pack_vault
        bao = await asyncio.to_thread(pack_vault.cai, pid, thu_muc, root)
        if not any(bao.get(k) for k in ("them", "cap_nhat", "doi_ten")):
            loi = "; ".join(bao.get("loi") or []) or localefmt.chu(
                "Gói không có trợ lý, quy trình hay skill nào để đặt vào brain này.",
                "The pack has no assistants, workflows or skills to put in this brain.")
            return JSONResponse({"ok": False, "error": loi, "vault": bao}, status_code=400)
        _DEPS.lam_moi_hub()
        await _agents_changed(root)
        return {"ok": True, "vault": bao}

    @router.get("/packs/uninstall-plan")
    async def packs_uninstall_plan(request: Request, id: str = "", brain: str = ""):
        if not _DEPS.co_phien(request):
            return _tu_choi()
        plan = pack_install.ke_hoach_go(id.strip())
        # #1308: the items sit in the brain that was open at install time. Name it, and say when that is not the
        # brain open now, so nobody removes assistants from a brain they are not looking at without being told.
        # Since 16/11/2026 a pack can be in several brains: uninstalling it clears all of them, so name them all.
        if isinstance(plan, dict) and plan.get("ok") and isinstance(plan.get("vault"), dict):
            w = _items_brain(id.strip(), brain)
            plan["vault"]["brain_name"] = ", ".join(w.get("names") or []) or w["name"]
            plan["vault"]["other_brain"] = bool(brain) and len(w.get("names") or []) > (1 if w.get("here") else 0)
        return plan

    @router.post("/packs/uninstall")
    async def packs_uninstall(request: Request):
        if not _DEPS.co_phien(request):
            return _tu_choi()
        d = await request.json()
        # BEFORE the files go: the registry records that these assistants are this pack's own (their origin), which
        # is what lets it take them back without asking when the pack is installed again. AFTER: it sees them gone.
        roots = _pack_brains(str(d.get("id") or "").strip())
        for root in roots:
            await _agents_changed(root)
        r = await pack_install.go(str(d.get("id") or ""),
                                  purge_data=bool(d.get("purge_data")),
                                  purge_audit=bool(d.get("purge_audit")))
        if r.get("ok"):
            _DEPS.lam_moi_hub()
            for root in roots:
                await _agents_changed(root)
        return r if r.get("ok") else JSONResponse(r, status_code=409)

    @router.get("/packs/store")
    async def packs_store_list(request: Request, refresh: int = 0, brain: str = ""):
        """Danh mục gói trong kho. Fetch ở PHÍA SERVER, không ở trình duyệt.

        Ba lý do: chốt SSRF nằm ở server nên đường tải phải đi qua đó mới được gác; trình
        duyệt sẽ vướng CORS với phần lớn nơi đặt tệp; và nếu về sau có kho riêng cần token thì
        token không bao giờ nên rơi vào JavaScript."""
        if not _DEPS.co_phien(request):
            return _tu_choi()
        d = await packs_store.lay(lam_moi=bool(refresh))
        # 2026-12-24: paid packs the public index does not list (paid_packs.CATALOG) get their card from the core, with
        # the newest release for the saved code once there is one. An index entry with the same id wins.
        d["packs"] = await paid_packs.merge(d.get("packs") or [], refresh=bool(refresh))
        # Dịch vụ mà APP đang cấp. Gói trong kho cấp đúng id đó thì BỎ thẻ của kho đi: `packs.py`
        # từ chối cài một connector trùng id với kho gốc (một gói ship `id: pancake-pos` kèm
        # url khác sẽ âm thầm bẻ hướng một kết nối đang đăng nhập thật), nên thẻ đó bấm cũng
        # không cài được. Hiện hai thẻ cho cùng một dịch vụ, một cái vô dụng, là tệ hơn hẳn.
        #
        # Người dùng gỡ dịch vụ của app đi thì id thôi bị chiếm, thẻ của kho hiện ra và cài
        # được - đó chính là đường di trú dần từ app sang kho.
        app_dang_cap = _id_app_dang_cap()
        d["packs"] = [g for g in (d.get("packs") or [])
                      if not (set((g.get("provides") or {}).get("connectors") or [])
                              & app_dang_cap)]
        # Gói nào đã cài rồi thì đánh dấu, để lưới hiện "Đã cài" thay vì mời cài lại.
        da_cai = pack_install.doc_so()
        # 0.440.0: gói đổi mã khai `replaces`. Thẻ của mã cũ thôi hiện (gói mới đứng thay), và máy
        # đang cài mã cũ thấy thẻ mới ở trạng thái "đã cài, có bản mới": bấm cập nhật là trình cài
        # chuyển dữ liệu sang mã mới (pack_install._thay_the).
        bi_thay = {o for g in d.get("packs") or [] for o in (g.get("replaces") or [])}
        d["packs"] = [g for g in d.get("packs") or [] if g["id"] not in bi_thay]
        for g in d.get("packs") or []:
            hang = da_cai.get(g["id"])
            if not hang:
                cu = next((o for o in (g.get("replaces") or []) if o in da_cai), "")
                if cu:
                    hang = da_cai[cu]
                    g["replaces_installed"] = cu
            g["installed"] = bool(hang)
            g["installed_version"] = (hang or {}).get("version", "")
            # E3a: the version the last update replaced, kept on disk; the card offers to go back to it.
            g["previous_version"] = pack_install.previous_version(g.get("replaces_installed") or g["id"]) if hang else ""
            # Owner report 2026-11-04: a pack that only brings agents/workflows/skills, whose items the
            # user deleted from the app, kept saying "Installed" with only an Uninstall button. Nothing of
            # it is left in the brain, so it is not installed: the card offers Install again.
            if hang and _gone_from_brain(g.get("replaces_installed") or g["id"], hang, g):
                g["installed"] = False
                g["removed_from_brain"] = True
            elif hang:
                # #1308: installed for the machine, but its assistants and skills are in another brain than the
                # one open now. The card says which, and (16/11/2026) offers to install it in this brain too.
                w = _items_brain(g.get("replaces_installed") or g["id"], brain)
                if w["other"]:
                    g["items_brain"] = w["name"]
                    g["add_to_brain"] = True
            # Thẻ cần biết gói đang bật hay tắt để vẽ đúng nút. Gói thả tay vào thư mục (không
            # có hàng trong sổ) mặc định là BẬT - người vận hành đã tự đặt nó vào rồi.
            g["enabled"] = bool(hang.get("enabled", True)) if hang else True
            g["nguon"] = "kho"
            g["nhom"] = _nhom(g)
        # Connector đi kèm app cũng hiện TRONG kho, đánh dấu sẵn là đã cài. Người dùng không
        # phân biệt "thứ ship theo app" với "thứ tải từ kho" - họ chỉ muốn một chỗ để nhìn xem
        # Javis nối được với cái gì. Trộn vào đây thì lưới Kết nối của kho có đủ mặt hàng ngay
        # từ ngày đầu, thay vì trống trơn cho tới khi ai đó phát hành gói connector.
        #
        # Chúng KHÔNG tải về từ đâu cả (`download.url` rỗng), và gỡ chúng đi qua `core_off`
        # chứ không qua trình gỡ gói - nên phải có `nguon` để giao diện biết bấm nút nào.
        (d.setdefault("packs", [])).extend(_connector_cua_app())
        # Paid packs (2026-12-22): whether an activation code is saved (never the code itself), and, only when the
        # catalog lists a paid pack, the install id the Buy link carries so the shop binds the licence to this install.
        d["license"] = {"code_saved": bool(packs_fetch.cloud_code())}
        if any((g.get("paid") or {}).get("product") for g in d["packs"]):
            try:
                import install_ping
                d["install_id"] = install_ping.install_id()
            except Exception as e:  # noqa: BLE001 - the card then offers Enter code only
                print(f"[packs] install id: {type(e).__name__}", file=sys.stderr)
        return d

    @router.get("/packs/details")
    async def packs_details(request: Request, id: str = "", app: int = 0):
        """What one item of the Store brings: its tools with their levels, connections, channels, brain items and what
        it may do (pack_details.py). `app=1`: a service that ships with Javis. A pack that is not on this machine
        answers `installed: false`, and the page then shows what the catalog says."""
        if not _DEPS.co_phien(request):
            return _tu_choi()
        pid = id.strip()
        # A worker thread: it reads the pack folder, and may load the plugins for the first time.
        got = await asyncio.to_thread(pack_details.app_connector if app else pack_details.installed, pid)
        return {"ok": True, "installed": got is not None, **(got or {"id": pid})}

    @router.post("/packs/install-url")
    async def packs_install_url(request: Request):
        """Tải một gói từ địa chỉ rồi SOI như tệp tải lên. Chưa cài gì cả.

        Cố ý dừng ở bước soi: đường từ kho về máy không được phép ngắn hơn đường từ tệp. Cùng
        một màn hình xác nhận, cùng một chốt dấu vân tay - chỉ khác chỗ lấy byte."""
        if not _DEPS.co_phien(request):
            return _tu_choi()
        d = await request.json()
        try:
            url = packs_fetch.url_zip_github(str(d.get("url") or ""))
        except packs_fetch.LoiTai as e:
            return JSONResponse({"ok": False, "stage": "download", "error": str(e)},
                                status_code=400)
        # The official store lives at two homes (git.javisos.com and GitHub): a download that fails on one is asked from
        # the other, and the fingerprint check below still decides whether the bytes are the ones the store published.
        first_error = None
        for candidate in [url] + packs_fetch.store_alternates(url):
            try:
                du_lieu = await packs_fetch.tai(candidate)
                url = candidate
                first_error = None
                break
            except packs_fetch.LoiTai as e:
                first_error = first_error or e
        if first_error is not None:
            # `license` ("missing", "wrong", "refused"): the Javis cloud refused a paid pack, so the page offers the
            # code form or the renewal page instead of a bare error.
            return JSONResponse({"ok": False, "stage": "download", "error": str(first_error),
                                 "license": getattr(first_error, "license", "")},
                                status_code=400)
        r = pack_install.soi(du_lieu, url.rsplit("/", 1)[-1] or "goi.zip")
        # Kho khai sẵn dấu vân tay thì đối chiếu NGAY: một tệp khác cái kho nói là dấu hiệu
        # đường tải bị chen ngang, và đó là lúc phải dừng chứ không phải lúc hỏi người dùng.
        mong = str(d.get("expect_sha256") or "").strip()
        if mong and r.get("ok") and r.get("sha256") != mong:
            return JSONResponse(
                {"ok": False, "stage": "verify",
                 "error": localefmt.chu("Tệp tải về không khớp dấu vân tay mà kho công bố. Đã dừng.",
                                         "The downloaded file does not match the fingerprint the store published. Stopped.")},
                status_code=400)
        paid, paid_entry = (await _paid_install_entry(r, url)) if r.get("ok") else (False, None)
        if paid:
            # 2026-12-24: a paid pack (paid index entry, built-in catalog, or a download from the Javis cloud) must be
            # signed by a paid-pack key, whatever enforced() says for free packs.
            verdict = await _paid_signature_verdict(r, url, paid_entry)
            if verdict["state"] == pack_signing.REFUSED:
                pack_install.drop_staging(r.get("sha256"))
                import security_log
                ip, ua = security_log.request_meta(request)
                security_log.record("pack_signature_refused", ip=ip, ua=ua, source="store",
                                    detail=f"{r.get('id')} {r.get('version')}: paid {verdict.get('reason')}")
                return JSONResponse({"ok": False, "stage": "verify", "signature": verdict,
                                     "error": pack_signing.refusal_text(verdict.get("reason"))}, status_code=400)
            r["signature"] = verdict
            pack_install.note_signature(r.get("sha256"), verdict)
        elif r.get("ok") and pack_signing.enforced():
            verdict = await _signature_verdict(r, url, bool(mong))
            if verdict["state"] == pack_signing.REFUSED:
                pack_install.drop_staging(r.get("sha256"))
                import security_log
                ip, ua = security_log.request_meta(request)
                security_log.record("pack_signature_refused", ip=ip, ua=ua, source="store",
                                    detail=f"{r.get('id')} {r.get('version')}: {verdict.get('reason')}")
                return JSONResponse({"ok": False, "stage": "verify", "signature": verdict,
                                     "error": pack_signing.refusal_text(verdict.get("reason"))}, status_code=400)
            r["signature"] = verdict
            pack_install.note_signature(r.get("sha256"), verdict)
        r["source"] = {"kind": "url", "url": url}
        return r if r.get("ok") else JSONResponse(r, status_code=400)

    @router.post("/packs/rollback")
    async def packs_rollback(request: Request):
        """Swap an installed pack back to the version its last update replaced (E3a). The newer one is kept in its
        place, so the same button goes forward again. Refused when nothing is kept."""
        if not _DEPS.co_phien(request):
            return _tu_choi()
        d = await request.json()
        pid = str(d.get("id") or "").strip()
        before = str((pack_install.doc_so().get(pid) or {}).get("version") or "")
        r = await asyncio.to_thread(pack_install.rollback, pid)
        if not r.get("ok"):
            return JSONResponse(r, status_code=404 if r.get("nothing_kept") else 400)
        import security_log
        ip, ua = security_log.request_meta(request)
        security_log.record("pack_rolled_back", ip=ip, ua=ua, source="store",
                            detail=f"{pid} {before} -> {r.get('version')}")
        _DEPS.lam_moi_hub()
        for brain_dir in r.get("brains") or []:
            await _agents_changed(brain_dir)
        return r

    @router.get("/packs/token")
    async def packs_token_list(request: Request):
        """Danh sách host đã lưu token. KHÔNG bao giờ trả giá trị token."""
        if not _DEPS.co_phien(request):
            return _tu_choi()
        kho = (cfgmod.read_settings().get("packs") or {}).get("tokens") or {}
        return {"hosts": sorted(kho)}

    @router.post("/packs/token")
    async def packs_token_set(request: Request):
        """Lưu hoặc xoá token cho một host. Token được mã hoá khi ghi xuống đĩa."""
        if not _DEPS.co_phien(request):
            return _tu_choi()
        d = await request.json()
        host = str(d.get("host") or "").strip().lower()
        if not host or "/" in host or " " in host:
            return JSONResponse({"ok": False, "error": localefmt.chu("Tên máy không hợp lệ", "Invalid host name")}, status_code=400)
        tk = str(d.get("token") or "").strip()
        cfg = cfgmod.read_settings()
        kho = dict((cfg.get("packs") or {}).get("tokens") or {})
        if tk:
            kho[host] = tk
        else:
            kho.pop(host, None)
        cfg.setdefault("packs", {})["tokens"] = kho
        cfgmod.write_settings(cfg)
        return {"ok": True, "hosts": sorted(kho)}

    @router.post("/packs/license-code")
    async def packs_license_code(request: Request):
        """Save or clear the activation code of paid Store packs (2026-12-22). Owner only (route_access.json).

        The code becomes the Store token of api.javisos.com and of no other host (packs_fetch.CLOUD_HOST). The answer
        says only whether one is saved: the code never goes back to the browser, into a log or into a URL."""
        if not _DEPS.co_phien(request):
            return _tu_choi()
        try:
            d = await request.json()
        except ValueError:
            d = None
        if not isinstance(d, dict):
            return JSONResponse({"ok": False, "error": localefmt.chu("Yêu cầu không hợp lệ", "Invalid request")},
                                status_code=400)
        raw = str(d.get("code") or "").strip()
        code = packs_fetch.normalize_code(raw)
        if raw and not code:
            return JSONResponse({"ok": False, "error": localefmt.chu("Mã có dạng JB-XXXX-XXXX",
                                                                    "The code looks like JB-XXXX-XXXX")},
                                status_code=400)
        packs_fetch.save_cloud_code(code)
        return {"ok": True, "code_saved": bool(code)}

    # ---- Sign in with the purchase email (2026-12-22, server/license_signin.py) ----
    # Four owner-only steps (route_access.json). The page sends what the owner typed; this server checks its shape,
    # calls api.javisos.com itself and keeps the token it gets back. Replies carry `kind`, never the token.
    async def _signin_body(request: Request):
        try:
            d = await request.json()
        except ValueError:
            d = None
        return d if isinstance(d, dict) else None

    def _signin_reply(r: dict):
        if r.get("ok"):
            return r
        status = {"throttled": 429, "network": 502}.get(r.get("kind"), 200)
        return JSONResponse(r, status_code=status)

    def _signin_bad(kind: str):
        return JSONResponse({"ok": False, "kind": kind}, status_code=400)

    def _signin_fields(d: dict, fields: dict):
        """`fields` with the gift code when one was typed, or None when it does not look like one."""
        if d.get("gift") in (None, ""):
            return fields
        gift = license_signin.normalize_gift(d.get("gift"))
        return dict(fields, gift=gift) if gift else None

    @router.post("/packs/license-signin/start")
    async def packs_license_signin_start(request: Request):
        """Ask the Javis cloud to mail a 6-digit code to the purchase email (with `gift`: to the email the gift is for)."""
        if not _DEPS.co_phien(request):
            return _tu_choi()
        d = await _signin_body(request)
        if d is None:
            return _signin_bad("bad_request")
        email = license_signin.normalize_email(d.get("email"))
        if not email:
            return _signin_bad("bad_email")
        fields = _signin_fields(d, {"email": email})
        if fields is None:
            return _signin_bad("bad_gift")
        return _signin_reply(await license_signin.call("start", fields))

    @router.post("/packs/license-signin/verify")
    async def packs_license_signin_verify(request: Request):
        """The email and the 6-digit code: on success the machine token is saved here and never sent back."""
        if not _DEPS.co_phien(request):
            return _tu_choi()
        d = await _signin_body(request)
        if d is None:
            return _signin_bad("bad_request")
        email = license_signin.normalize_email(d.get("email"))
        if not email:
            return _signin_bad("bad_email")
        code = license_signin.normalize_code(d.get("code"))
        if not code:
            return _signin_bad("bad_code")
        fields = _signin_fields(d, {"email": email, "code": code})
        if fields is None:
            return _signin_bad("bad_gift")
        return _signin_reply(await license_signin.call("verify", fields))

    @router.post("/packs/license-signin/move")
    async def packs_license_signin_move(request: Request):
        """Move the plan from the install it runs on to this one, after the owner said yes."""
        if not _DEPS.co_phien(request):
            return _tu_choi()
        d = await _signin_body(request)
        if d is None:
            return _signin_bad("bad_request")
        token = license_signin.normalize_nonce(d.get("move_token"))
        if not token:
            return _signin_bad("bad_token")
        return _signin_reply(await license_signin.call("move", {"move_token": token}))

    @router.post("/packs/license-signin/handoff")
    async def packs_license_signin_handoff(request: Request):
        """The shop's way back (`#license-handoff=<nonce>`): the nonce for a token, after the owner said yes."""
        if not _DEPS.co_phien(request):
            return _tu_choi()
        d = await _signin_body(request)
        if d is None:
            return _signin_bad("bad_request")
        nonce = license_signin.normalize_nonce(d.get("nonce"))
        if not nonce:
            return _signin_bad("bad_token")
        return _signin_reply(await license_signin.call("handoff", {"nonce": nonce}))

    @router.get("/packs/{pid}/asset/{duong:path}")
    async def packs_asset(pid: str, duong: str):
        """Ảnh của gói. KHÔNG đòi phiên: nó đi vào thẻ <img> của trang Ứng dụng như mọi logo
        khác, và nội dung là thứ chính người dùng vừa cài. Bù lại thì chặt về KIỂU tệp."""
        f = packs.asset_path(pid, duong)
        if f is None or f.suffix.lower() not in ANH:
            return JSONResponse({"error": "not found"}, status_code=404)
        return FileResponse(str(f), media_type=ANH[f.suffix.lower()], headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "Cache-Control": "public, max-age=300",
        })

    return router


def register(app, deps: PacksDeps):
    """Gắn router vào app. Gọi ĐÚNG vị trí dòng cũ trong main.py - xem routes/__init__.py."""
    global _DEPS
    _DEPS = deps
    router = _make_router()
    app.include_router(router)
    return router
