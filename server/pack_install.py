"""Cài và GỠ gói mở rộng: mở file zip, soi, hỏi, rồi mới đặt vào kho.

Vì sao tách khỏi `packs.py`
---------------------------
`packs.py` nằm trên ĐƯỜNG NÓNG: `mcp_catalog.load()` gọi nó mỗi lượt chat, và nó có luật chỉ
được import `config`, `secrets_store`, `fastyaml` và stdlib để không bao giờ vướng vòng import
hay deadlock với `plugins_host`. File này thì ngược lại - cài gói là việc HIẾM, xảy ra vài lần
trong đời một bản cài, và nó cần chạm `purge`, `mcp_hub`, `mcp_store`. Hai nhịp khác nhau thì
để hai chỗ.

Cài hai bước, và bước một KHÔNG đặt gì vào kho
---------------------------------------------
`soi()` mở zip, kiểm mọi luật, giải nén vào `packs-staging/` rồi trả về đúng những gì sắp xảy
ra kèm `sha256` của file. `cai()` chỉ nhận nếu người gọi đưa lại đúng cái sha256 đó. Ràng buộc
này làm **cái đã hiện ra trên màn hình phải chính là cái được cài**: không có khe nào để nội
dung đổi giữa lúc người dùng đọc và lúc họ bấm.

Staging nằm NGOÀI `packs/` có chủ ý: `packs._quet()` chỉ quét `packs/`, nên một gói đang chờ
xác nhận không bao giờ được nạp nửa chừng.

Luật zip: mặc định TỪ CHỐI
--------------------------
Một file zip từ người lạ là dữ liệu thù địch cho tới khi chứng minh ngược lại. Các luật dưới
đây đều từng là lỗ thật ở đâu đó, không phải phòng xa:

- **Traversal** (`../../x`) và **đường dẫn tuyệt đối**: ghi đè file ngoài thư mục gói.
- **Symlink**: một member tên `plugin.py` trỏ tới `.secret_key` sẽ được mọi endpoint đọc file
  phục vụ lại nguyên vẹn. `zipfile` KHÔNG tự chặn, phải soi `external_attr`.
- **Bit thực thi**: không bao giờ nghe mode trong archive, luôn đặt 0o644 / 0o755.
- **Tỉ lệ nén**: 42 KB nở thành 4 GB là một cách làm hết đĩa máy chủ.
- **Tên nhạy cảm** (`.env`, `*.pem`, `id_rsa*`): không phải thứ một gói cần mang theo, mà lại
  đúng thứ trông giống file thật khi lẫn vào cây thư mục.
- **Chỉ zip, không tar**: `TarFile.extractall` trên Python 3.12 vẫn mặc định `filter=None`,
  tức vẫn theo symlink và đường dẫn tuyệt đối. Không mở cửa đó.
- **Trần kích thước manifest** trước khi `safe_load`: `SafeLoader` vẫn nở anchor, và vài MB
  alias là một lần OOM.

Gỡ thì phải sạch, và kết nối theo gói bị xoá THEO
-------------------------------------------------
Không có đường "giữ kết nối lại cho chắc". Một kết nối mồ côi là một hàng vẫn giữ command,
url và secret của nó; `mcp_store.resolved` nay từ chối dựng dial spec cho nó, nhưng để lại một
hàng chết mang credential thì vẫn là để lại credential. Hộp thoại nêu tên từng kết nối và người
dùng xác nhận, chứ không có đường im lặng.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import sys
import threading
import time
import zipfile
from pathlib import Path

import packs
import localefmt
from config import STATE_DIR

LEDGER = STATE_DIR / "packs.json"
STAGING = STATE_DIR / "packs-staging"

# Trần. Con số chọn rộng rãi so với một gói thật (manifest + vài YAML + vài icon), nhưng đủ
# chặt để một file ác ý không làm hết đĩa.
MAX_ZIP = 25 * 1024 * 1024        # file nén tải lên
MAX_GIAI_NEN = 40 * 1024 * 1024   # tổng sau khi giải nén
MAX_MOT_TEP = 5 * 1024 * 1024
MAX_SO_TEP = 500
MAX_TI_LE = 100                   # nén/giải nén, chống zip bomb
MAX_MANIFEST = 256 * 1024
STAGING_TTL = 30 * 60             # dọn thứ soi mà không cài, sau 30 phút

# Thư mục cấp một được phép có trong gói. Cái lạ thì BỎ QUA im lặng (gói có thể mang theo
# README, LICENSE, .github...), nhưng tên nhạy cảm thì TỪ CHỐI cả gói.
_TOP_CHO_PHEP = ("connectors", "plugins", "assets", "pages", "docs")
_TEN_CAM = (".env", ".git", "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519")
_DUOI_CAM = (".pem", ".p12", ".pfx", ".key", ".ppk")
# Compiled or native code, refused in packs and in single plugins: the confirmation screen and the recorded digest read
# `.py` sources, and Python would load a compiled file in place of the source next to it.
BINARY_CODE = (".pyc", ".pyo", ".so", ".pyd", ".dll", ".dylib")


def _now() -> float:
    return time.time()


# E3a: one install, rollback or uninstall at a time. Install runs on the event loop and rollback in a worker thread;
# both move pack folders and rewrite the ledger, and two of them interleaved could lose a row or a folder.
_LOCK = threading.RLock()


# ─────────────────────────── sổ cài đặt ───────────────────────────

def doc_so() -> dict:
    try:
        d = json.loads(LEDGER.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except OSError:
        return {}
    except Exception as e:
        print(f"[packs] sổ cài đặt hỏng: {e}", file=sys.stderr)
        # Sổ hỏng thì thử bản .bak. Mất sổ nghĩa là mất bản ghi ĐỒNG Ý cho gói có mã, và hệ
        # quả đúng hướng an toàn: gói đó sẽ hỏi lại chứ không tự chạy.
        try:
            return json.loads(LEDGER.with_suffix(".json.bak").read_text(encoding="utf-8"))
        except Exception:
            return {}



def companion_packs(catalog: dict, connector_ids) -> list:
    """Connected services whose extra tools live in a store pack (catalog field `companion_pack`).

    0.73.0 moved the three Zalo plugins (send images, tag people, read group images) out of the app into
    the store pack `javis.zalo`, so people who never use Zalo no longer carry them. The Zalo connection
    stays in the app (QR sign-in cannot be declared by a pack). Javis never installs a pack on its own, so
    a machine that already used Zalo would silently lose those tools: this list lets the Connect page say
    so and open the pack's consent screen. `state` is installed | disabled | missing."""
    ledger = doc_so()
    used = set(connector_ids or ())
    out = []
    for cid, con in (catalog or {}).items():
        pid = str((con or {}).get("companion_pack") or "").strip()
        if not pid or cid not in used:
            continue
        row = ledger.get(pid)
        if row:
            state = "disabled" if row.get("enabled") is False else "installed"
        else:
            # Dropped in by hand (no ledger row) counts as installed, same rule as `packs.py`.
            state = "installed" if (packs.PACKS_DIR / pid).is_dir() else "missing"
        out.append({"connector_id": cid, "name": (con or {}).get("name") or cid, "pack": pid, "state": state})
    return out

def _ghi_so(d: dict) -> None:
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    if LEDGER.is_file():
        try:
            shutil.copy2(LEDGER, LEDGER.with_suffix(".json.bak"))
        except OSError:
            pass
    tmp = LEDGER.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(LEDGER)
    packs.invalidate()


# ─────────────────────────── luật zip ───────────────────────────

def _la_symlink(info: zipfile.ZipInfo) -> bool:
    return stat.S_ISLNK((info.external_attr >> 16) & 0o170000)


def _ten_xau(ten: str) -> str:
    """Lý do từ chối một member, hoặc chuỗi rỗng nếu member đó ổn."""
    t = ten.replace("\\", "/")
    if t.startswith("/") or (len(t) > 1 and t[1] == ":"):
        return localefmt.chu("đường dẫn tuyệt đối", "absolute path")
    phan = [x for x in t.split("/") if x]
    if any(x == ".." for x in phan):
        return localefmt.chu("đường dẫn leo ra ngoài", "path escapes the folder")
    for x in phan:
        thap = x.lower()
        if thap in _TEN_CAM or thap.startswith("id_rsa"):
            return localefmt.chu(f"tên tệp không cho phép: {x}", f"file name not allowed: {x}")
        if any(thap.endswith(d) for d in _DUOI_CAM):
            return localefmt.chu(f"tệp khoá riêng không cho phép: {x}", f"private key file not allowed: {x}")
    return ""


def _goc_chung(ten_list) -> str:
    """Thư mục gốc chung nếu zip được nén kèm một lớp thư mục bọc ngoài.

    GitHub zipball và cách nén tay phổ biến đều gói mọi thứ trong một thư mục
    `<repo>-<sha>/`. Nhận ra và bóc nó ra, nếu không thì manifest nằm sâu một tầng và gói nào
    cũng bị báo là thiếu manifest."""
    goc = set()
    for t in ten_list:
        phan = [x for x in t.replace("\\", "/").split("/") if x]
        if len(phan) < 2:
            return ""      # có file ở cấp một -> không có lớp bọc
        goc.add(phan[0])
    return goc.pop() if len(goc) == 1 else ""


def _kiem_zip(zf: zipfile.ZipFile) -> tuple[list, str, str]:
    """Duyệt mọi member, áp mọi luật. Trả (danh sách member giữ lại, gốc chung, lý do từ chối)."""
    infos = [i for i in zf.infolist() if not i.is_dir()]
    if not infos:
        return [], "", localefmt.chu("tệp nén rỗng", "the archive is empty")
    if len(infos) > MAX_SO_TEP:
        return [], "", localefmt.chu(f"quá nhiều tệp ({len(infos)} > {MAX_SO_TEP})", f"too many files ({len(infos)} > {MAX_SO_TEP})")
    tong = 0
    for i in infos:
        if _la_symlink(i):
            return [], "", localefmt.chu(f"chứa liên kết tượng trưng: {i.filename}", f"contains a symbolic link: {i.filename}")
        vs = _ten_xau(i.filename)
        if vs:
            return [], "", f"{vs} ({i.filename})"
        if i.file_size > MAX_MOT_TEP:
            return [], "", localefmt.chu(f"tệp quá lớn: {i.filename}", f"file too large: {i.filename}")
        if i.compress_size and i.file_size / max(i.compress_size, 1) > MAX_TI_LE:
            return [], "", localefmt.chu(f"tỉ lệ nén bất thường ở {i.filename}", f"abnormal compression ratio in {i.filename}")
        tong += i.file_size
        if tong > MAX_GIAI_NEN:
            return [], "", localefmt.chu("tổng dung lượng sau giải nén vượt trần", "total size after extraction exceeds the limit")
    return infos, _goc_chung([i.filename for i in infos]), ""


def compiled_file(d: Path) -> str:
    """The first compiled or native code file of an extracted tree (path relative to it), "" when there is none."""
    for f in sorted(d.rglob("*")):
        if f.is_file():
            rel = f.relative_to(d)
            if f.suffix.lower() in BINARY_CODE or any(x.lower() == "__pycache__" for x in rel.parts):
                return rel.as_posix()
    return ""


def compiled_refusal(d: Path) -> dict:
    """{} when `d` holds readable sources only, else the refusal that names the file."""
    rel = compiled_file(d)
    if not rel:
        return {}
    return {"ok": False, "stage": "validate", "error": localefmt.chu(f"không nhận mã đã biên dịch: {rel}",
                                                                     f"compiled code is not accepted: {rel}")}


def _giai_nen(zf, infos, goc, dich: Path) -> None:
    """Giải nén thủ công, không dùng extractall: mode do MÌNH đặt, không nghe archive."""
    for i in infos:
        ten = i.filename.replace("\\", "/")
        if goc:
            ten = ten[len(goc) + 1:] if ten.startswith(goc + "/") else ten
        if not ten:
            continue
        ra = (dich / ten).resolve()
        if dich.resolve() not in ra.parents:
            raise ValueError(f"member thoát khỏi thư mục đích: {i.filename}")
        ra.parent.mkdir(parents=True, exist_ok=True)
        with zf.open(i) as src, open(ra, "wb") as f:
            shutil.copyfileobj(src, f, 64 * 1024)
        try:
            os.chmod(ra, 0o644)
        except OSError:
            pass


# ─────────────────────────── soi rồi cài ───────────────────────────

def zip_too_large(du_lieu: bytes) -> dict:
    """The upload size cap, as the error dict both installers return; {} when it fits."""
    if len(du_lieu) <= MAX_ZIP:
        return {}
    return {"ok": False, "stage": "verify",
            "error": localefmt.chu(f"tệp quá lớn ({len(du_lieu) // 1024 // 1024}MB, trần "
                                   f"{MAX_ZIP // 1024 // 1024}MB)",
                                   f"file too large ({len(du_lieu) // 1024 // 1024}MB, limit "
                                   f"{MAX_ZIP // 1024 // 1024}MB)")}


def extract_checked(du_lieu: bytes, kho: Path, tam_zip: Path) -> dict:
    """Apply every zip rule above, then extract into `kho` with modes WE set.

    Shared by the pack installer and the plugin-zip installer (`plugin_install.py`) so there is
    exactly one zip extractor to keep safe. Returns {"ok": True, "root": <stripped wrapper
    folder or "">} or the error dict to hand straight back to the caller."""
    tam_zip.parent.mkdir(parents=True, exist_ok=True)
    tam_zip.write_bytes(du_lieu)
    try:
        with zipfile.ZipFile(tam_zip) as zf:
            infos, goc, vs = _kiem_zip(zf)
            if vs:
                return {"ok": False, "stage": "verify", "error": vs}
            kho.mkdir(parents=True, exist_ok=True)
            _giai_nen(zf, infos, goc, kho)
    except zipfile.BadZipFile:
        return {"ok": False, "stage": "verify", "error": localefmt.chu("không phải tệp .zip hợp lệ", "not a valid .zip file")}
    except Exception as e:
        shutil.rmtree(kho, ignore_errors=True)
        return {"ok": False, "stage": "extract", "error": f"{type(e).__name__}: {e}"}
    finally:
        try:
            tam_zip.unlink()
        except OSError:
            pass
    return {"ok": True, "root": goc}


# Staging folders are named by the first 16 hex characters of the zip's sha256, not all 64.
# Windows caps a path at 260 characters unless long paths are switched on, and a pack with a
# deeply nested skill already came to about 262 under a 93-character data folder: the full sha
# alone spent 48 of them and extraction failed with FileNotFoundError. 16 hex digits (64 bits)
# still never collide in practice; staging_id and sha256 stay the full hash, so the consent check
# in cai() and plugin_install.install() is unchanged.
STAGING_NAME_LEN = 16


def is_sha256(value: str) -> bool:
    """A full lowercase sha256 hex digest, the only staging_id cai() accepts."""
    return len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def staging_dir(root: Path, sha: str) -> Path:
    """The wrapper folder a staged zip with this sha256 lives in, under `root`."""
    return root / sha[:STAGING_NAME_LEN]


def don_staging(ttl: int = STAGING_TTL, root: Path = None) -> int:
    """Dọn thứ đã soi mà không cài. Trả về số mục đã dọn.

    `root` lets the plugin-zip installer (`plugin_install.py`) clean its own staging folder with
    the same rule; omitted, it is the pack staging folder."""
    base = root if root is not None else STAGING
    if not base.is_dir():
        return 0
    # ttl <= 0 nghĩa là "không giữ gì", nên phải dọn CẢ thứ vừa tạo xong. So sánh chặt với
    # `_now() - 0` thì một thư mục tạo cùng nhịp đồng hồ lại thoát - đúng ca mà người gọi
    # `don_staging(0)` muốn dọn nhất.
    han, n = (_now() + 1 if ttl <= 0 else _now() - ttl), 0
    for p in list(base.iterdir()):
        try:
            if p.stat().st_mtime < han:
                shutil.rmtree(p, ignore_errors=True) if p.is_dir() else p.unlink()
                n += 1
        except OSError:
            continue
    return n


def soi(du_lieu: bytes, ten_tep: str = "") -> dict:
    """Mở zip, kiểm mọi luật, giải nén vào staging. KHÔNG đặt gì vào kho.

    Trả về đúng cái sẽ hiện lên màn hình xác nhận, kèm `sha256` để `cai()` đối chiếu."""
    don_staging()
    qua = zip_too_large(du_lieu)
    if qua:
        return qua
    sha = hashlib.sha256(du_lieu).hexdigest()
    # Bố cục staging: STAGING/<sha16>/<pid>/. Lớp <sha16> là thư mục BỌC, còn <pid> mới là thư mục
    # gói - `packs._nap_mot` lấy TÊN THƯ MỤC làm id, nên nó phải đúng bằng id trong manifest,
    # y hệt lúc đã cài thật. Thiếu lớp bọc thì tên thư mục thành `<sha>` và mọi gói đều bị báo
    # "tên thư mục không hợp lệ làm id". The wrapper takes a short sha prefix: see staging_dir().
    boc = staging_dir(STAGING, sha)
    kho = boc / "_giai-nen"
    STAGING.mkdir(parents=True, exist_ok=True)
    if boc.is_dir():
        shutil.rmtree(boc, ignore_errors=True)

    ra = extract_checked(du_lieu, kho, STAGING / f"{boc.name}.zip")
    if not ra.get("ok"):
        return ra
    bad = compiled_refusal(kho)
    if bad:
        shutil.rmtree(kho, ignore_errors=True)
        return bad

    manifest = next((kho / t for t in packs.MANIFEST_TEN if (kho / t).is_file()), None)
    if manifest is None:
        shutil.rmtree(kho, ignore_errors=True)
        return {"ok": False, "stage": "validate", "error": localefmt.chu("trong gói không có javis-pack.yaml", "the pack has no javis-pack.yaml")}
    if manifest.stat().st_size > MAX_MANIFEST:
        shutil.rmtree(kho, ignore_errors=True)
        return {"ok": False, "stage": "validate", "error": localefmt.chu("manifest quá lớn", "manifest too large")}

    # Id là TÊN THƯ MỤC, mà zip thì chưa có thư mục nào - nên lấy từ manifest rồi đổi tên thư
    # mục staging cho khớp, để `packs._nap_mot` kiểm được đúng như lúc đã cài thật.
    try:
        m = packs._doc_file(manifest)
        pid = str((m or {}).get("id") or "").strip()
    except Exception as e:
        shutil.rmtree(kho, ignore_errors=True)
        return {"ok": False, "stage": "validate", "error": localefmt.chu(f"manifest lỗi: {e}", f"manifest error: {e}")}
    if not packs._ID_RE.match(pid):
        shutil.rmtree(kho, ignore_errors=True)
        return {"ok": False, "stage": "validate", "error": localefmt.chu(f"id gói không hợp lệ: {pid!r}", f"invalid pack id: {pid!r}")}

    tam = boc / pid
    if tam.is_dir():
        shutil.rmtree(tam, ignore_errors=True)
    kho.replace(tam)

    try:
        import mcp_catalog
        da_co = set(mcp_catalog.tat_ca()) | set(packs.connector_layers())
    except Exception:
        da_co = set()
    so_hien = doc_so()
    da_cai = so_hien.get(pid)
    if da_cai:
        # Nâng cấp chính gói này: connector cũ của nó không tính là "đã có", nếu không thì
        # mọi bản nâng cấp đều tự báo trùng với chính mình.
        da_co -= set(da_cai.get("connectors") or [])
    # 0.440.0: gói đổi mã thay gói cũ (`replaces`). Connector của gói cũ cũng là của chính nó.
    thay = [o for o in packs.ma_thay_the(m, pid) if o in so_hien]
    for o in thay:
        da_co -= set((so_hien.get(o) or {}).get("connectors") or [])

    ban = packs._nap_mot(tam, da_co)
    py = sorted(str(p.relative_to(tam)).replace("\\", "/") for p in tam.rglob("*.py"))

    # Plugin trong gói: liệt kê để hiện lên màn hình xác nhận, và TỪ CHỐI nếu trùng tên một
    # plugin đi kèm app. Chặn ở đây chứ không lúc nạp, vì một gói lặng lẽ thay `javis_task`
    # hay `javis_schedule` dưới một màn hình chỉ nói "gói này chạy mã" là đúng kiểu bất ngờ
    # không nên có - người dùng phải thấy lý do TRƯỚC khi có gì rơi xuống đĩa.
    plugin_slugs = []
    goc_pl = tam / "plugins"
    if goc_pl.is_dir():
        for d in sorted(goc_pl.iterdir()):
            if d.is_dir() and any((d / e).is_file() for e in ("plugin.py", "__init__.py")):
                plugin_slugs.append(d.name)
    try:
        import plugins_host
        trung = sorted(set(plugin_slugs) & plugins_host._slug_bundled())
    except Exception:
        trung = []
    if trung:
        shutil.rmtree(boc, ignore_errors=True)
        return {"ok": False, "stage": "validate",
                "error": localefmt.chu("gói mang plugin trùng tên plugin có sẵn của Javis: "
                                       + ", ".join(trung) + ". Đổi tên trong gói rồi thử lại.",
                                       "the pack carries a plugin with the same name as a built-in Javis plugin: "
                                       + ", ".join(trung) + ". Rename it in the pack and try again.")}
    return {
        "ok": bool(ban["ok"]), "stage": "" if ban["ok"] else "validate",
        "error": ban["error"] if not ban["ok"] else "",
        "warning": ban["error"] if ban["ok"] else "",
        "staging_id": sha, "sha256": sha, "filename": ten_tep,
        "id": pid, "name": ban["name"], "description": ban["description"],
        "version": ban["version"], "author": ban.get("author") or {},
        "tier": ban["tier"], "connectors": ban["connectors"], "plugins": plugin_slugs,
        # Inbox channels the pack adds (`provides.channels`). The consent screen spells out what a channel may do:
        # it talks to customers under the shop's name and opens a public webhook, which "runs code" alone does not say.
        "channels": list(ban.get("channels") or []),
        # Agent, workflow và skill ghi vào BRAIN của người dùng chứ không nằm trong thư mục
        # gói, nên chúng phải hiện lên màn hình xác nhận rõ ràng hơn cả connector: đây là thứ
        # duy nhất trong gói đụng tới nơi người dùng tự viết.
        "vault": _liet_ke_vault(tam),
        "py_files": py, "size": len(du_lieu),
        "da_cai": ({"version": da_cai.get("version")} if da_cai else
                   {"version": (so_hien.get(thay[0]) or {}).get("version"), "replaces": thay} if thay else None),
        # Gói đã cài mà gói này thay (đổi mã). Màn hình xác nhận nói ra: cài xong gói cũ được gỡ.
        "replaces": thay,
    }


def _liet_ke_vault(thu_muc):
    """Năng lực ghi vào brain mà gói mang theo. Rỗng nếu module lỗi - không chặn việc cài."""
    try:
        import pack_vault
        return pack_vault.liet_ke(thu_muc)
    except Exception as e:
        print(f"[packs] không đọc được năng lực brain của gói: {e}", file=sys.stderr)
        return {}


def cai(staging_id: str, consent_sha256: str, *, enable: bool = False,
        nguon: dict = None, brain_root: str = "") -> dict:
    """Đặt gói đã soi vào kho. Nguyên tử, hỏng ở bước nào cũng trả lại nguyên trạng."""
    with _LOCK:
        return _install(staging_id, consent_sha256, enable=enable, nguon=nguon, brain_root=brain_root)


def _install(staging_id: str, consent_sha256: str, *, enable: bool, nguon, brain_root: str) -> dict:
    sha = str(staging_id or "").strip()
    boc = staging_dir(STAGING, sha)
    if not is_sha256(sha) or not boc.is_dir() or STAGING.resolve() not in boc.resolve().parents:
        return {"ok": False, "stage": "commit", "error": localefmt.chu("bản soi đã hết hạn, hãy chọn lại tệp", "the preview has expired, please choose the file again")}
    if not consent_sha256 or consent_sha256 != sha:
        # Ràng buộc cốt lõi của luồng hai bước: cái đã hiện ra phải chính là cái được cài.
        return {"ok": False, "stage": "commit",
                "error": localefmt.chu("nội dung gói đã đổi so với lúc xem, hãy xem lại", "the pack changed since you previewed it, please review it again")}
    con = [d for d in boc.iterdir() if d.is_dir()]
    if len(con) != 1:
        return {"ok": False, "stage": "commit", "error": localefmt.chu("bản soi hỏng, hãy chọn lại tệp", "the preview is broken, please choose the file again")}
    tam, pid = con[0], con[0].name
    if not packs._ID_RE.match(pid):
        return {"ok": False, "stage": "commit", "error": localefmt.chu("id gói không hợp lệ", "invalid pack id")}
    # Từ chối cài lại đúng thứ bản soi đã báo hỏng. Không có nó thì một gói manifest sai vẫn
    # vào được kho chỉ vì người dùng bấm qua màn hình cảnh báo.
    kiem = packs._nap_mot(tam, set())
    if not kiem["ok"]:
        return {"ok": False, "stage": "validate", "error": kiem["error"]}
    bad = compiled_refusal(tam)
    if bad:
        return bad
    verdict = _signature_note(boc)

    packs.PACKS_DIR.mkdir(parents=True, exist_ok=True)
    dich = packs.PACKS_DIR / pid
    rac = packs.PACKS_DIR / f".trash-{pid}-{int(_now())}"
    # E3a: an update keeps the version it replaces. Its ledger row and whether it loaded are read BEFORE anything
    # moves, so a failed update can put both back, and a good one files them under PREVIOUS (see `_keep_previous`).
    so_cu = doc_so()
    hang_cu = dict(so_cu[pid]) if isinstance(so_cu.get(pid), dict) else None
    old_loaded = any(p["id"] == pid and p.get("ok") for p in packs.installed()) if dich.exists() else False
    # What `_thay_the` moved, in order, as (from, to): a failed install moves each back, a good one empties the trash.
    undo = []
    da_doi = False
    try:
        if dich.exists():
            # os.replace lên một thư mục KHÔNG rỗng ném lỗi trên cả Windows lẫn POSIX, nên
            # phải dời bản cũ đi trước rồi mới đặt bản mới vào.
            dich.replace(rac)
            da_doi = True
        shutil.move(str(tam), str(dich))
        shutil.rmtree(boc, ignore_errors=True)
    except Exception as e:
        if da_doi and not dich.exists():
            try:
                rac.replace(dich)
            except OSError:
                pass
        return {"ok": False, "stage": "commit", "error": f"{type(e).__name__}: {e}"}

    def _restore(error: str) -> dict:
        """A failed update: the new folder goes, the old one comes back with its ledger row, as if nothing ran."""
        if da_doi and rac.exists():
            shutil.rmtree(dich, ignore_errors=True)
            try:
                rac.replace(dich)
            except OSError as e2:
                print(f"[packs] could not restore the previous version of {pid}: {e2}", file=sys.stderr)
        elif not da_doi:
            shutil.rmtree(dich, ignore_errors=True)
        # A pack this one replaces (`replaces`) comes back too: its folder, plugin data and brain ledger.
        for src, dst in reversed(undo):
            try:
                if Path(dst).exists() and not Path(src).exists():
                    Path(dst).replace(src)
            except OSError as e2:
                print(f"[packs] could not move {dst} back: {e2}", file=sys.stderr)
        try:
            # The whole ledger as it was: rows of replaced packs are dropped only at the final write.
            _ghi_so(so_cu)
        except Exception as e2:  # noqa: BLE001
            print(f"[packs] could not restore the ledger row of {pid}: {e2}", file=sys.stderr)
        try:
            import plugins_host
            plugins_host.invalidate()
        except Exception:  # noqa: BLE001
            pass
        packs.invalidate()
        if brain_root and da_doi:
            try:
                import pack_vault
                pack_vault.cai_moi_brain(pid, dich, brain_root)
            except Exception as e2:  # noqa: BLE001
                print(f"[packs] could not restore the brain items of {pid}: {e2}", file=sys.stderr)
        return {"ok": False, "stage": "commit", "restored": da_doi or bool(undo),
                "error": (localefmt.chu("Cập nhật không thành, đã trả lại bản đang chạy: ",
                                        "The update failed, the version that was running is back: ") + error)
                if da_doi else error}

    try:
        # 0.440.0: gói này THAY gói cũ (đổi mã). Chuyển những gì gói cũ để lại sang mã mới rồi gỡ
        # nó. Làm TRƯỚC khi đọc lại danh sách gói (connector của gói cũ còn nằm đó thì connector cùng
        # tên của gói mới bị coi là trùng) và trước khi ghi năng lực vào brain (sổ năng lực của gói cũ
        # phải về tên mới trước, không thì mọi skill nó đã đặt bị coi là "của người khác").
        thay = _thay_the(packs.ma_thay_the(_manifest(dich), pid), pid, dich, undo)

        packs.invalidate()
        ban = next((p for p in packs.installed() if p["id"] == pid), None)
        if da_doi and old_loaded and (ban is None or not ban.get("ok")):
            # The old version loaded and the new one does not (a connector id taken meanwhile, for one): an update
            # must not trade a working pack for a broken one.
            return _restore((ban or {}).get("error") or localefmt.chu("bản mới không nạp được",
                                                                      "the new version does not load"))

        # Ghi agent/workflow/skill vào brain. Làm SAU khi thư mục gói đã yên vị, để nếu bước này
        # hỏng thì gói vẫn ở trạng thái cài được chứ không nửa vời.
        bao_vault = {}
        if brain_root:
            try:
                import pack_vault
                bao_vault = pack_vault.cai_moi_brain(pid, dich, brain_root)
            except Exception as e:
                print(f"[packs] ghi năng lực vào brain: {e}", file=sys.stderr)
                bao_vault = {"loi": [str(e)]}

        # A pack that is switched off is listed from its OLD ledger row (`packs._quet` does not read its manifest), so
        # its version and tier come from the check of the new files above. Before E3a an update installed while the
        # pack was off recorded the old version, and the Store kept offering the same update.
        # Its connectors too: the old row lists none (an "off" pack offers none) or the old version's.
        fresh = kiem if (ban is None or ban.get("enabled") is False) else ban
        so = doc_so()
        for o in thay["ids"]:
            so.pop(o, None)
        so[pid] = {
            "version": str(fresh.get("version") or ""),
            # Gói cũ đang bật thì bản thay nó cũng bật: cập nhật không được lặng lẽ tắt thứ đang chạy.
            # NHƯNG chỉ khi đúng là bản của kho chính thức (vá bảo mật 2026-11-05): `replaces` do chính
            # gói tự khai, nên một gói lạ khai `replaces: ["javis.zalo"]` từng được bật luôn dù chủ để
            # công tắc tắt, và chạy plugin.py trong máy chủ với dữ liệu Zalo của gói cũ.
            "enabled": _bat_sau_cai(enable, thay, pid, sha),
            "tier": fresh.get("tier") or "data",
            "installed_at": _now(),
            "sha256": sha,
            "source": nguon or {"kind": "zip"},
            # Chữ ký nội dung mã: giai đoạn sau đối chiếu lại lúc NẠP, không chỉ lúc cài. Ai ghi
            # được plugin.py thì cũng ghi được sổ này, nên chốt phải nằm ở chỗ nạp.
            "code_digest": _digest_ma(dich),
            "connectors": list(fresh.get("connectors") or []),
            "plugins": sorted(d.name for d in (dich / "plugins").iterdir()
                              if d.is_dir()) if (dich / "plugins").is_dir() else [],
        }
        if thay["aliases"]:
            so[pid]["plugin_aliases"] = thay["aliases"]
        if thay["ids"]:
            so[pid]["replaced"] = thay["ids"]
        if verdict.get("state") in ("verified", "unverified"):
            # E3a: what the signature check said when this zip was inspected (only recorded once keys exist).
            so[pid]["signature"] = verdict["state"]
            if verdict.get("key_id"):
                so[pid]["key_id"] = str(verdict["key_id"])[:64]
        _ghi_so(so)
    except Exception as e:  # noqa: BLE001
        return _restore(f"{type(e).__name__}: {e}")

    # The install stands: replaced packs are gone for good, with any version kept for them.
    for src, dst in undo:
        if Path(dst).name.startswith(".trash-"):
            shutil.rmtree(dst, ignore_errors=True)
    for o in thay["ids"]:
        _drop_previous(o)
    if da_doi:
        _keep_previous(pid, rac, hang_cu, so[pid].get("version", ""))
    return {"ok": True, "id": pid, "enabled": _bat_sau_cai(enable, thay, pid, sha),
            "replaced": thay["ids"],
            "tier": so[pid]["tier"],
            "connectors": so[pid]["connectors"],
            "vault": bao_vault,
            "warning": (ban or {}).get("error") or ""}


# ─────────────────────────── chữ ký và bản trước (E3a) ───────────────────────────

SIGNATURE_NOTE = "signature.json"


def _signature_note(boc: Path) -> dict:
    """The signature verdict the route left beside a staged zip (`note_signature`), {} when none."""
    try:
        d = json.loads((boc / SIGNATURE_NOTE).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def note_signature(sha: str, verdict: dict) -> None:
    """Remember what the signature check said about staged zip `sha`, so `cai` records it in the ledger row."""
    if not is_sha256(str(sha or "")) or not isinstance(verdict, dict) or verdict.get("state") in (None, "", "off"):
        return
    boc = staging_dir(STAGING, sha)
    if boc.is_dir():
        try:
            (boc / SIGNATURE_NOTE).write_text(json.dumps({"state": str(verdict.get("state"))[:16],
                                                          "key_id": str(verdict.get("key_id") or "")[:64]}),
                                              encoding="utf-8")
        except OSError as e:
            print(f"[packs] could not note the signature verdict: {e}", file=sys.stderr)


def mark_local_signature(inspected: dict) -> dict:
    """A zip the owner uploaded by hand (Store page or Plugins page): once Javis trusts a signing key, add the
    signature verdict (`pack_signing.check_local`, "verified" or "unverified") to the inspect result and note it beside
    the staged zip so the ledger records it. With no key, or a failed inspect, the result is returned unchanged."""
    if not isinstance(inspected, dict) or not inspected.get("ok"):
        return inspected
    try:
        import pack_signing
        import packs_store
        v = pack_signing.check_local(inspected, packs_store._doc_cache().get("packs") or [])
    except Exception as e:  # noqa: BLE001 - a broken check never marks a pack verified
        print(f"[packs] signature check of a local zip: {e}", file=sys.stderr)
        v = {"state": "unverified"} if _keys_exist() else {"state": "off"}
    if v.get("state") not in (None, "", "off"):
        inspected["signature"] = v
        note_signature(inspected.get("sha256"), v)
    return inspected


def _keys_exist() -> bool:
    try:
        import pack_signing
        return pack_signing.enforced()
    except Exception:  # noqa: BLE001
        return True


def drop_staging(sha: str) -> None:
    """Throw a staged zip away (a refused signature), so `cai` cannot be called on it afterwards."""
    if is_sha256(str(sha or "")):
        boc = staging_dir(STAGING, sha)
        if boc.is_dir() and STAGING.resolve() in boc.resolve().parents:
            shutil.rmtree(boc, ignore_errors=True)


def previous_root() -> Path:
    """Where the version an update replaced is kept: `packs-previous/` NEXT TO the live `packs/` folder, never inside
    it, so `packs._quet` and the plugin host never load it. One folder per pack: `<id>/pack/` (the files as they
    were) and `<id>/ledger.json` (its install ledger row, consent digest included)."""
    return packs.PACKS_DIR.parent / "packs-previous"


def _previous_row(pid: str) -> dict:
    try:
        d = json.loads((previous_root() / pid / "ledger.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def previous_version(pid: str) -> str:
    """Version of the kept previous copy of pack `pid`, "" when nothing is kept."""
    if not packs._ID_RE.match(str(pid or "")) or not (previous_root() / pid / "pack").is_dir():
        return ""
    row = _previous_row(pid)
    return str(row.get("version") or "?") if row else ""


def previous_versions() -> dict:
    """{pack id: kept previous version} for every pack that has one."""
    root = previous_root()
    if not root.is_dir():
        return {}
    out = {}
    for d in sorted(root.iterdir()):
        if d.is_dir() and not d.name.startswith("."):
            v = previous_version(d.name)
            if v:
                out[d.name] = v
    return out


def _drop_previous(pid: str) -> None:
    base = previous_root() / pid
    if packs._ID_RE.match(str(pid or "")) and base.is_dir() and previous_root().resolve() in base.resolve().parents:
        shutil.rmtree(base, ignore_errors=True)


def _keep_previous(pid: str, old_folder: Path, old_row, new_version: str) -> None:
    """After a good update: file the replaced folder and its ledger row as the ONE kept previous version of `pid`.

    Not kept (the folder is deleted, as before E3a): a pack dropped in by hand (no ledger row, its code never ran) and
    a reinstall of the same version, which would only push out an older copy worth more. The pack's data
    (`plugin-data/`, its brain items ledger) is shared by every version and never copied or touched here."""
    try:
        if not isinstance(old_row, dict) or str(old_row.get("version") or "") == str(new_version or ""):
            return
        root = previous_root()
        root.mkdir(parents=True, exist_ok=True)
        tmp = root / f".new-{pid}-{int(_now() * 1000)}"
        tmp.mkdir()
        shutil.move(str(old_folder), str(tmp / "pack"))
        (tmp / "ledger.json").write_text(json.dumps(old_row, ensure_ascii=False, indent=1), encoding="utf-8")
        base = root / pid
        if base.exists():
            gone = root / f".old-{pid}-{int(_now() * 1000)}"
            base.replace(gone)
            shutil.rmtree(gone, ignore_errors=True)
        tmp.replace(base)
    except Exception as e:  # noqa: BLE001 - the update itself succeeded; only the kept copy is lost
        print(f"[packs] could not keep the previous version of {pid}: {e}", file=sys.stderr)
    finally:
        if old_folder.exists():
            shutil.rmtree(old_folder, ignore_errors=True)
        for p in previous_root().glob(f".new-{pid}-*") if previous_root().is_dir() else []:
            shutil.rmtree(p, ignore_errors=True)


def rollback(pid: str) -> dict:
    """Swap pack `pid` back to its kept previous version (see `_rollback`), one pack operation at a time."""
    with _LOCK:
        return _rollback(pid)


def _rollback(pid: str) -> dict:
    """Swap pack `pid` back to its kept previous version. The version running now becomes the kept one, so the owner
    can go forward again the same way. The pack's data is not touched; its enabled switch stays as it is now.

    The restored ledger row keeps the code digest recorded when that version was installed: if its files changed on
    disk while they were kept, the plugin host refuses its code exactly as for a live pack."""
    pid = str(pid or "").strip()
    if not packs._ID_RE.match(pid):
        return {"ok": False, "error": localefmt.chu("id gói không hợp lệ", "invalid pack id")}
    base = previous_root() / pid
    prev, prev_row = base / "pack", _previous_row(pid)
    if not prev.is_dir() or not prev_row:
        return {"ok": False, "nothing_kept": True,
                "error": localefmt.chu("Gói này không còn giữ bản trước nào.", "No previous version is kept for this pack.")}
    so = doc_so()
    cur_row, cur = so.get(pid), packs.PACKS_DIR / pid
    if not isinstance(cur_row, dict) or not cur.is_dir():
        return {"ok": False, "error": localefmt.chu("Gói này chưa được cài trên máy.", "This pack is not installed on this machine.")}
    try:
        import plugins_host
        for slug in cur_row.get("plugins") or []:
            plugins_host.unload(slug)
    except Exception as e:  # noqa: BLE001
        print(f"[packs] rollback {pid}: stopping plugins: {e}", file=sys.stderr)

    hold = packs.PACKS_DIR / f".trash-{pid}-{int(_now() * 1000)}"
    try:
        cur.replace(hold)
    except OSError as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    try:
        shutil.move(str(prev), str(cur))
    except Exception as e:  # noqa: BLE001
        shutil.rmtree(cur, ignore_errors=True)
        hold.replace(cur)
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    new_row = dict(prev_row)
    new_row["enabled"] = bool(cur_row.get("enabled", True))
    new_row["rolled_back_at"] = _now()
    so[pid] = new_row
    try:
        _ghi_so(so)
    except Exception as e:  # noqa: BLE001 - put the files back as they were
        shutil.move(str(cur), str(prev))
        hold.replace(cur)
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    try:
        shutil.move(str(hold), str(prev))
        (base / "ledger.json").write_text(json.dumps(cur_row, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception as e:  # noqa: BLE001 - the rollback stands; the newer copy is just not kept
        print(f"[packs] rollback {pid}: could not keep the newer version: {e}", file=sys.stderr)
        shutil.rmtree(hold, ignore_errors=True)
        _drop_previous(pid)
    try:
        import plugins_host
        plugins_host.invalidate()
    except Exception:  # noqa: BLE001
        pass
    packs.invalidate()
    # The pack's assistants, workflows and skills follow its version in every brain that holds them, by the same
    # rule as an update: only items the owner left unchanged are rewritten.
    roots = []
    try:
        import pack_vault
        for root in pack_vault.brains(pid):
            if Path(root).is_dir():
                pack_vault.cai(pid, cur, root)
                roots.append(root)
    except Exception as e:  # noqa: BLE001
        print(f"[packs] rollback {pid}: brain items: {e}", file=sys.stderr)
    return {"ok": True, "id": pid, "version": str(new_row.get("version") or ""),
            "previous_version": previous_version(pid), "brains": roots}


def _manifest(thu_muc: Path) -> dict:
    m = next((thu_muc / t for t in packs.MANIFEST_TEN if (thu_muc / t).is_file()), None)
    try:
        d = packs._doc_file(m) if m else {}
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _ban_kho_chinh_thuc(pid: str, sha: str) -> bool:
    """The zip with this sha256 is the one the OFFICIAL store index lists for this pack id.

    The index is fetched over HTTPS from the default store URL (a custom `store_url` does not count), so a pack id and
    hash found there were published by the Javis store, not chosen by whoever built the zip."""
    try:
        import packs_store
        if packs_store.url_kho() != packs_store.STORE_MAC_DINH:
            return False
        for m in (packs_store._doc_cache().get("packs") or []):
            if isinstance(m, dict) and m.get("id") == pid:
                if not sha or str((m.get("download") or {}).get("sha256") or "").lower() != sha.lower():
                    return False
                # E3a: once Javis trusts a signing key, the index hash alone is not enough; the store's signature over
                # this id, version and hash must verify too (the same check as a store install).
                import pack_signing
                if pack_signing.enforced():
                    dl = m.get("download") or {}
                    return pack_signing.verify(pid, str(m.get("version") or ""), sha, str(dl.get("sig") or ""),
                                               str(dl.get("key_id") or "")) == ""
                return True
    except Exception:  # noqa: BLE001
        return False
    return False


def _bat_sau_cai(enable, thay: dict, pid: str, sha: str) -> bool:
    """On/off state of a freshly installed pack: what the owner chose, or the replaced pack's state when (and only when)
    this zip is the official store's release of that pack id."""
    if bool(enable):
        return True
    return bool(thay.get("enabled")) and _ban_kho_chinh_thuc(pid, sha)


def _thay_the(ma_cu: list, pid: str, dich: Path, undo: list = None) -> dict:
    """Gói `pid` thay các gói `ma_cu` (đổi mã, 0.440.0). Chuyển phần gói cũ để lại sang tên mới rồi gỡ gói cũ.

    Chuyển: dữ liệu riêng của plugin (`plugin-data/<slug>`: token, cài đặt), sổ năng lực trong brain
    (`packs-state/<id>.json`), và ghi `plugin_aliases` để địa chỉ `/ext/<slug cũ>/` đã dán ra ngoài
    vẫn tới plugin mới. KHÔNG xoá kết nối hay năng lực trong brain của gói cũ: chúng đi theo gói mới.
    Hỏng ở bước nào thì ghi lỗi rồi đi tiếp: gói mới đã yên vị, thiếu một mảnh dữ liệu cũ không đáng
    làm hỏng cả lần cài.

    E3a: every move is appended to `undo` as (from, to), and the old folder goes to a `.trash-` folder instead of
    being deleted, so a failed install (`cai`) can put the replaced pack back; a good one deletes the trash."""
    undo = [] if undo is None else undo
    so = doc_so()
    ra = {"ids": [], "enabled": False, "aliases": {}, "errors": []}
    moi_pl = sorted(d.name for d in (dich / "plugins").iterdir() if d.is_dir()) \
        if (dich / "plugins").is_dir() else []
    du_lieu = STATE_DIR / "plugin-data"
    for o in ma_cu:
        hang = so.get(o)
        if not isinstance(hang, dict) or o == pid:
            continue
        ra["ids"].append(o)
        ra["enabled"] = ra["enabled"] or bool(hang.get("enabled", True))
        cu_pl = [str(x) for x in (hang.get("plugins") or [])]
        # Ghép plugin cũ với plugin mới: cùng tên thì là một; mỗi bên đúng một plugin thì là một.
        cap = {x: x for x in cu_pl if x in moi_pl}
        if len(cu_pl) == 1 and len(moi_pl) == 1 and not cap:
            cap = {cu_pl[0]: moi_pl[0]}
        # Bí danh cũ hơn nữa (gói từng đổi tên một lần) đi tiếp theo về tên mới.
        for c, m in (hang.get("plugin_aliases") or {}).items():
            if m in cap:
                ra["aliases"][str(c)] = cap[m]
        for c, m in cap.items():
            if c != m:
                ra["aliases"][c] = m
                a, b = du_lieu / c, du_lieu / m
                try:
                    if a.is_dir() and not b.exists():
                        a.replace(b)
                        undo.append((a, b))
                except OSError as e:
                    ra["errors"].append(f"plugin-data {c}: {e}")
        try:
            import plugins_host
            for slug in cu_pl:
                plugins_host.unload(slug)
        except Exception as e:
            ra["errors"].append(f"unload {o}: {e}")
        try:
            import pack_vault
            a, b = pack_vault._so_path(o), pack_vault._so_path(pid)
            if a.is_file() and not b.exists():
                a.replace(b)
                undo.append((a, b))
        except OSError as e:
            ra["errors"].append(f"packs-state {o}: {e}")
        thu_muc = packs.PACKS_DIR / o
        if thu_muc.is_dir() and packs.PACKS_DIR.resolve() in thu_muc.resolve().parents:
            rac = packs.PACKS_DIR / f".trash-{o}-{int(_now() * 1000)}"
            try:
                thu_muc.replace(rac)
                undo.append((thu_muc, rac))
            except OSError as e:
                ra["errors"].append(f"{o}: {e}")
    for loi in ra["errors"]:
        print(f"[packs] thay gói cũ bằng {pid}: {loi}", file=sys.stderr)
    if ra["ids"]:
        try:
            import plugins_host
            plugins_host.invalidate()
        except Exception:
            pass
        packs.invalidate()
    return ra


def _digest_ma(thu_muc: Path) -> str:
    """SHA256 của mọi file .py trong gói, theo thứ tự đường dẫn. Rỗng nếu gói không có mã."""
    h = hashlib.sha256()
    co = False
    for p in sorted(thu_muc.rglob("*.py")):
        try:
            h.update(str(p.relative_to(thu_muc)).replace("\\", "/").encode("utf-8"))
            h.update(p.read_bytes())
            co = True
        except OSError:
            continue
    return h.hexdigest() if co else ""


def dat_bat_tat(pid: str, bat: bool) -> dict:
    so = doc_so()
    if pid not in so:
        return {"ok": False, "error": localefmt.chu("gói này không có trong sổ cài đặt", "this pack is not in the install ledger")}
    so[pid]["enabled"] = bool(bat)
    _ghi_so(so)
    return {"ok": True, "enabled": bool(bat)}


# ─────────────────────────── gỡ ───────────────────────────

def quet_tuong_thich() -> list:
    """Lúc khởi động: TẮT gói có dải `compat.app` không còn khớp phiên bản Javis hiện tại.

    Vì sao cần dù trình cài đã kiểm: `update.sh` chạy `git pull` và `updater.py` chạy
    `git reset --hard`, không cái nào chạy lại trình cài. Không có lượt quét này thì dải
    `compat` chỉ có tác dụng đúng một lần, ở lần cài đầu tiên - tức là trang trí.

    TẮT chứ không xoá, và ghi lý do: hạ cấp Javis rồi nâng lại là gói tự chạy tiếp."""
    ra = []
    so = doc_so()
    doi = False
    for ban in packs.installed():
        pid = ban["id"]
        hang = so.get(pid)
        if not hang or not hang.get("enabled", True):
            continue
        mf = Path(ban["dir"])
        m = next((mf / x for x in packs.MANIFEST_TEN if (mf / x).is_file()), None)
        if m is None:
            continue
        try:
            dai = ((packs._doc_file(m) or {}).get("compat") or {}).get("app")
        except Exception:
            continue
        ok, vi_sao = packs._hop_compat(dai)
        if not ok:
            hang["enabled"] = False
            hang["disabled_reason"] = vi_sao
            doi = True
            ra.append({"id": pid, "reason": vi_sao})
            print(f"[packs] tắt '{pid}': {vi_sao}", file=sys.stderr)
    if doi:
        _ghi_so(so)
    return ra


def ke_hoach_go(pid: str) -> dict:
    """Gỡ gói này thì mất những gì. Hộp thoại vẽ từ đúng kết quả này."""
    ban = next((p for p in packs.installed() if p["id"] == pid), None)
    if ban is None:
        return {"ok": False, "error": localefmt.chu("không tìm thấy gói", "pack not found")}
    try:
        import mcp_store
        ket_noi = [{"id": c["id"], "label": c.get("label") or c["id"]}
                   for c in mcp_store.list_connections()
                   if c.get("connector_id") in set(ban["connectors"])]
    except Exception:
        ket_noi = []
    thu_muc = Path(ban["dir"])
    try:
        co = sum(f.stat().st_size for f in thu_muc.rglob("*") if f.is_file())
    except OSError:
        co = 0
    du_lieu = STATE_DIR / "plugin-data"
    co_du_lieu = [d.name for d in du_lieu.iterdir()
                  if d.is_dir() and (thu_muc / "plugins" / d.name).is_dir()] \
        if du_lieu.is_dir() else []
    try:
        import pack_vault
        vault = pack_vault.ke_hoach_go(pid)
    except Exception:
        vault = {"xoa": [], "giu": []}
    return {"ok": True, "id": pid, "name": ban["name"], "tier": ban["tier"],
            "connectors": ban["connectors"], "connections": ket_noi,
            "bytes": co, "plugin_data": co_du_lieu, "vault": vault}


async def go(pid: str, *, purge_data: bool = False, purge_audit: bool = False) -> dict:
    """Gỡ gói và dọn theo. Kết nối tạo từ connector của gói bị xoá THEO, không có đường giữ lại.

    Vì sao không cho giữ: một kết nối mồ côi vẫn là một hàng mang command, url và secret của
    nó. `mcp_store.resolved` nay từ chối dựng dial spec cho nó, nên nó không chạy - nhưng để
    lại một hàng chết mang credential thì vẫn là để lại credential. Hộp thoại nêu tên từng cái
    và người dùng xác nhận trước; đó là chỗ để quyết định, không phải một ô tick ẩn."""
    ke = ke_hoach_go(pid)
    if not ke.get("ok"):
        return ke
    bao = {"ok": True, "id": pid, "connections_purged": [], "errors": []}

    import purge
    for kn in ke["connections"]:
        try:
            r = await purge.purge_connection(kn["id"], mode="trash", purge_audit=purge_audit)
            if r.get("busy"):
                return {"ok": False, "busy": True,
                        "error": localefmt.chu(f"Kết nối '{kn['label']}' đang chạy dở một việc. "
                                               f"Chờ nó xong rồi gỡ.",
                                               f"Connection '{kn['label']}' is in the middle of a job. "
                                               f"Wait for it to finish, then uninstall.")}
            bao["connections_purged"].append(kn["label"])
        except Exception as e:
            bao["errors"].append(f"{kn['label']}: {e}")

    # E3a: the folder and ledger part under the pack lock (no await inside), so a rollback or install cannot
    # interleave with it.
    with _LOCK:
        # DỪNG plugin của gói trước khi đụng tới thư mục: `unload` chạy on_unload rồi pop module
        # khỏi sys.modules. Thiếu bước này thì gói đã gỡ mà mã của nó còn sống trong tiến trình,
        # cùng mọi thread hay socket nó mở ra - một câu khó nói cho xuôi.
        try:
            import plugins_host
            for slug in (doc_so().get(pid) or {}).get("plugins") or []:
                plugins_host.unload(slug)
            plugins_host.invalidate()
        except Exception as e:
            bao["errors"].append(localefmt.chu(f"dừng plugin của gói: {e}", f"stopping the pack plugins: {e}"))

        thu_muc = packs.PACKS_DIR / pid
        if thu_muc.is_dir() and packs.PACKS_DIR.resolve() in thu_muc.resolve().parents:
            rac = packs.PACKS_DIR / f".trash-{pid}-{int(_now())}"
            try:
                thu_muc.replace(rac)
                shutil.rmtree(rac, ignore_errors=True)
            except OSError as e:
                bao["errors"].append(localefmt.chu(f"xoá thư mục gói: {e}", f"deleting the pack folder: {e}"))

        if purge_data:
            for slug in ke.get("plugin_data") or []:
                d = STATE_DIR / "plugin-data" / slug
                if d.is_dir() and (STATE_DIR / "plugin-data").resolve() in d.resolve().parents:
                    shutil.rmtree(d, ignore_errors=True)

        # Xoá năng lực trong brain, và CHỈ thứ còn y nguyên. Người dùng đã sửa thì giữ lại và
        # nói ra - gói cài lại được trong ba giây, còn thứ họ viết thì không.
        try:
            import pack_vault
            bao["vault"] = pack_vault.go(pid)
        except Exception as e:
            bao["errors"].append(localefmt.chu(f"dọn năng lực trong brain: {e}", f"cleaning capabilities in the brain: {e}"))

        so = doc_so()
        row = so.pop(pid, None)
        _ghi_so(so)
        if isinstance(row, dict) and row.get("plugins"):
            import moved_plugins
            moved_plugins.pack_removed(pid)
        # E3a: an uninstall is clean, so the kept previous version goes with the pack.
        _drop_previous(pid)

    try:
        import mcp_hub
        mcp_hub.invalidate_cache()
    except Exception as e:
        bao["errors"].append(localefmt.chu(f"làm mới cache: {e}", f"refreshing the cache: {e}"))
    return bao
