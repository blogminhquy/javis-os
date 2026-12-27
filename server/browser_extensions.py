"""Extensions of the Browser page: checking one, unpacking it, and the list of what is installed.

browser_ext_host.py loads them into the browser; this module never talks to Chromium. Three ways in: a Chrome Web
Store link or ID (downloaded here), a .crx file, a .zip file. Every one becomes a pending copy first, whose name and
powers the owner sees, and only commit() puts it among the installed ones.

What is checked: a .crx must carry a valid signature by the key its ID is made from (so a download is the extension
that was asked for), no file may land outside its folder, sizes are capped, and only manifest version 3 is taken,
because current Chromium runs nothing older. The extension's own files are left as they are, except that a small
starter runs ahead of its background script (_add_starter) and manifest.json changes: `key` is written in, so an
unpacked copy keeps its store ID, and `incognito` becomes "split". This browser's tabs are incognito tabs (their
cookies stay in RAM), and "split" gives them their own copy of the extension, which sees the same sign-ins as the tabs
do; without it the extension would run outside and find every site signed out.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import stat
import struct
import threading
import time
import zipfile
import zlib
from pathlib import Path, PurePosixPath
from typing import Callable, Optional
from urllib.parse import urlparse

import localefmt

MAX_PACKAGE = 100 * 1024 * 1024
MAX_UNPACKED = 300 * 1024 * 1024
MAX_FILES = 20_000
MAX_ICON = 200 * 1024
MAX_INSTALLED = 30
PENDING_S = 3600
STORE_URL = "https://chromewebstore.google.com/"
_DOWNLOAD = ("https://clients2.google.com/service/update2/crx?response=redirect&acceptformat=crx3&prod=chromiumcrx"
             "&prodchannel=stable&prodversion={version}&x=id%3D{id}%26installsource%3Dondemand%26uc")
SHELL_VERSION = "0"     # of the empty shell browser_ext_host loads before an extension's own files
REAL_MANIFEST = "manifest.javis.json"      # where the real manifest waits for that moment
_STARTER, _STARTER_FIRST = "javis-start.js", "javis-first.js"
# The shell makes the first real load look like an update from version 0. Many extensions write their settings only
# when they are told "install", so that is what they hear.
_FIRST_JS = """{
  const event = chrome.runtime.onInstalled, add = event.addListener.bind(event);
  event.addListener = (f, ...rest) => add(d => f(d.previousVersion === '%s' ? {reason: 'install'} : d), ...rest);
}
""" % SHELL_VERSION
_ID = re.compile(r"^[a-p]{32}$")
_ID_IN_PATH = re.compile(r"/([a-p]{32})(?:[/?#]|$)")
_STORE_HOSTS = ("chromewebstore.google.com", "chrome.google.com")
_IMAGES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
           ".gif": "image/gif"}


class ExtensionError(Exception):
    """A refusal worded for the owner, with a code the dashboard can act on."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def parse_ref(text: str) -> str:
    """The extension ID in what the owner pasted (a Chrome Web Store link or the bare ID), "" when there is none."""
    t = str(text or "").strip()
    if _ID.match(t):
        return t
    if len(t) > 2000:
        return ""
    if "://" not in t:
        t = "https://" + t
    try:
        url = urlparse(t)
        host = (url.hostname or "").lower()
    except ValueError:
        return ""
    m = _ID_IN_PATH.search(url.path + "/")
    return m.group(1) if m and host in _STORE_HOSTS else ""


def id_from_key(key: bytes) -> str:
    """Chromium's rule: the first 16 bytes of the key's SHA-256, each half byte as a letter from a to p."""
    return "".join(chr(97 + int(c, 16)) for c in hashlib.sha256(key).hexdigest()[:32])


# ============================================================
# The .crx container
# ============================================================
def _fields(buf: bytes):
    """(field number, bytes) of every length-delimited field of a protobuf message; other kinds are skipped."""
    i = 0

    def varint():
        nonlocal i
        value = shift = 0
        while True:
            b = buf[i]
            i += 1
            value |= (b & 0x7F) << shift
            if not b & 0x80:
                return value
            shift += 7
            if shift > 63:
                raise ValueError("varint")
    while i < len(buf):
        tag = varint()
        kind = tag & 7
        if kind == 2:
            n = varint()
            if i + n > len(buf):
                raise ValueError("truncated field")
            yield tag >> 3, buf[i:i + n]
            i += n
        elif kind == 0:
            varint()
        elif kind in (1, 5):
            i += 8 if kind == 1 else 4
        else:
            raise ValueError("field kind")


def _signed_by(key: bytes, signature: bytes, data: bytes) -> bool:
    from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
    try:
        public = serialization.load_der_public_key(key)
        if isinstance(public, rsa.RSAPublicKey):
            public.verify(signature, data, padding.PKCS1v15(), hashes.SHA256())
        elif isinstance(public, ec.EllipticCurvePublicKey):
            public.verify(signature, data, ec.ECDSA(hashes.SHA256()))
        else:
            return False
        return True
    except (InvalidSignature, UnsupportedAlgorithm, ValueError, TypeError):
        return False


def read_crx(data: bytes) -> tuple:
    """(extension ID, public key, zip bytes) of a CRX3 file whose signature by the ID's own key holds."""
    broken = ExtensionError("bad_package", localefmt.chu(
        "File tiện ích bị hỏng hoặc không đúng chữ ký, nên không cài.",
        "The extension file is damaged or its signature does not match, so it was not installed."))
    if len(data) < 16 or data[:4] != b"Cr24":
        raise broken
    version, size = struct.unpack("<II", data[4:12])
    if version != 3:
        raise ExtensionError("old_package", localefmt.chu(
            "File .crx này theo định dạng cũ, Chromium không nhận nữa.",
            "This .crx file uses an old format that Chromium no longer accepts."))
    header, archive = data[12:12 + size], data[12 + size:]
    if size <= 0 or len(header) != size or not archive:
        raise broken
    try:
        top = list(_fields(header))
        signed = next((v for n, v in top if n == 10000), b"")
        crx_id = next((v for n, v in _fields(signed) if n == 1), b"")
        covered = b"CRX3 SignedData\x00" + struct.pack("<I", len(signed)) + signed + archive
        for number, proof in top:
            if number not in (2, 3):        # sha256_with_rsa, sha256_with_ecdsa
                continue
            parts = dict(_fields(proof))
            key, signature = parts.get(1, b""), parts.get(2, b"")
            if key and hashlib.sha256(key).digest()[:16] == crx_id and _signed_by(key, signature, covered):
                return id_from_key(key), key, archive
    except (ValueError, IndexError) as e:
        raise broken from e
    raise broken


# ============================================================
# Unpacking and the manifest
# ============================================================
def _loads_lenient(raw: bytes) -> dict:
    """manifest.json as Chromium reads it: a BOM and // or /* */ comments are allowed."""
    text = raw.decode("utf-8-sig", "strict")
    try:
        return json.loads(text)
    except ValueError:
        bare = re.sub(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*.*?\*/', lambda m: m.group(1) or "", text, flags=re.S)
        return json.loads(bare)


def unpack(archive: bytes, dest: Path) -> None:
    """The archive's files under `dest`. A folder wrapped around everything (a repository's zip) is taken off."""
    bad = ExtensionError("bad_package", localefmt.chu("File này không phải một tiện ích Chrome đọc được.",
                                                      "This file is not a Chrome extension that can be read."))
    try:
        zf = zipfile.ZipFile(io.BytesIO(archive))
        infos = [i for i in zf.infolist() if not i.is_dir()]
    except (zipfile.BadZipFile, ValueError, OSError) as e:
        raise bad from e
    too_big = ExtensionError("too_big", localefmt.chu("Tiện ích này quá lớn.", "This extension is too large."))
    if len(infos) > MAX_FILES:
        raise too_big
    names = {i.filename.replace("\\", "/"): i for i in infos}
    manifests = sorted((n for n in names if PurePosixPath(n).name == "manifest.json"), key=lambda n: n.count("/"))
    if not manifests:
        raise bad
    prefix = manifests[0][:-len("manifest.json")]
    total = 0
    for name, info in names.items():
        if not name.startswith(prefix):
            continue
        rel = name[len(prefix):]
        parts = rel.split("/")
        if rel.startswith("/") or ":" in rel or any(p in ("", ".", "..") for p in parts) or "\x00" in rel:
            raise bad
        if stat.S_ISLNK(info.external_attr >> 16):
            raise bad
        if parts[0] == "_metadata":
            continue        # the store's own hashes: an unpacked extension may not carry them
        target = dest.joinpath(*parts)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, open(target, "wb") as out:
                while chunk := src.read(1 << 16):
                    total += len(chunk)
                    if total > MAX_UNPACKED:
                        raise too_big
                    out.write(chunk)
        except (zipfile.BadZipFile, zlib.error, RuntimeError, NotImplementedError, EOFError) as e:
            raise bad from e


def read_manifest(folder: Path) -> dict:
    try:
        m = _loads_lenient((folder / "manifest.json").read_bytes())
    except (OSError, ValueError) as e:
        raise ExtensionError("bad_package", localefmt.chu("Không đọc được manifest.json của tiện ích này.",
                                                          "This extension's manifest.json cannot be read.")) from e
    if not isinstance(m, dict) or not str(m.get("name") or "").strip() or not str(m.get("version") or "").strip():
        raise ExtensionError("bad_package", localefmt.chu("manifest.json của tiện ích này thiếu tên hoặc phiên bản.",
                                                          "This extension's manifest.json has no name or version."))
    if m.get("theme") or m.get("app"):
        raise ExtensionError("not_extension", localefmt.chu("Đây là giao diện hoặc ứng dụng Chrome, không phải tiện ích.",
                                                            "This is a Chrome theme or app, not an extension."))
    if m.get("manifest_version") != 3:
        raise ExtensionError("old_manifest", localefmt.chu(
            "Tiện ích này làm theo chuẩn cũ (Manifest V2), Chromium hiện nay không chạy được. Tìm bản mới hơn của nó.",
            "This extension uses the old standard (Manifest V2), which current Chromium does not run. Look for a "
            "newer version of it."))
    return m


def _add_starter(folder: Path, manifest: dict) -> None:
    """Run _FIRST_JS ahead of the extension's own background script. The starter sits next to that script, so what
    the script loads by relative path is still found."""
    background = manifest.get("background")
    script = str(background.get("service_worker") or "").lstrip("/") if isinstance(background, dict) else ""
    home = _inside(folder, script) if script else None
    if home is None:
        return      # none, or one that is not there: Chromium says so itself
    name = home.name.replace("\\", "\\\\").replace("'", "\\'")
    module = background.get("type") == "module"
    (home.parent / _STARTER_FIRST).write_text(_FIRST_JS, "utf-8")
    (home.parent / _STARTER).write_text(
        f"import './{_STARTER_FIRST}';\nimport './{name}';\n" if module
        else f"importScripts('{_STARTER_FIRST}', '{name}');\n", "utf-8")
    background["service_worker"] = str(PurePosixPath(script).with_name(_STARTER))


def _message(folder: Path, manifest: dict, value: str, lang: str) -> str:
    """A manifest text, with __MSG_name__ looked up in the extension's own translations."""
    text = str(value or "")
    m = re.fullmatch(r"__MSG_([A-Za-z0-9_@]+)__", text.strip())
    if not m:
        return text.strip()
    for loc in (lang, lang.replace("-", "_"), str(manifest.get("default_locale") or ""), "en", "en_US"):
        if not re.fullmatch(r"[A-Za-z0-9_]{2,12}", loc or ""):
            continue
        try:
            table = _loads_lenient((folder / "_locales" / loc / "messages.json").read_bytes())
            found = {str(k).lower(): v for k, v in table.items()}.get(m.group(1).lower())
            if isinstance(found, dict) and found.get("message"):
                return str(found["message"]).strip()
        except (OSError, ValueError, AttributeError):
            continue
    return ""


def put_shell(folder: Path, name: str) -> None:
    """Swap the manifest for one with the same key and nothing else. manifest.json exists the whole time."""
    file = folder / "manifest.json"
    real = file.read_bytes()
    manifest = json.loads(real)
    shell = {"manifest_version": 3, "name": name, "version": SHELL_VERSION, "key": manifest["key"], "incognito": "split"}
    if manifest.get("default_locale"):      # Chromium refuses a folder with _locales whose manifest does not name one
        shell["default_locale"] = manifest["default_locale"]
    for text, dest in ((real, folder / REAL_MANIFEST), (json.dumps(shell).encode("utf-8"), file)):
        tmp = folder / "manifest.javis.tmp"
        tmp.write_bytes(text)
        os.replace(tmp, dest)


def restore_manifest(folder: Path) -> bool:
    """Put the real manifest back in place of the shell's. True when there was one to put back."""
    real = folder / REAL_MANIFEST
    if not real.is_file():
        return False
    os.replace(real, folder / "manifest.json")
    return True


def _strings(value) -> list:
    return [str(v) for v in value if isinstance(v, str)] if isinstance(value, list) else []


def _icon_path(manifest: dict) -> str:
    """The icon closest above 48 pixels, or the largest there is."""
    sizes: dict = {}
    for source in (manifest.get("icons"), (manifest.get("action") or {}).get("default_icon")):
        if isinstance(source, str):
            sizes.setdefault(48, source)
        elif isinstance(source, dict):
            for k, v in source.items():
                if str(k).isdigit() and isinstance(v, str):
                    sizes.setdefault(int(k), v)
    big = sorted(s for s in sizes if s >= 48)
    return sizes[big[0]] if big else (sizes[max(sizes)] if sizes else "")


def _inside(folder: Path, rel: str) -> Optional[Path]:
    try:
        p = (folder / str(rel).lstrip("/")).resolve()
        return p if p.is_relative_to(folder.resolve()) and p.is_file() else None
    except (OSError, ValueError):
        return None


def icon_data(folder: Path, rel: str) -> str:
    """The icon as a data: address for the dashboard, "" when it is missing, too big or not a plain picture."""
    p = _inside(folder, rel) if rel else None
    kind = _IMAGES.get(p.suffix.lower()) if p else None
    if not kind:
        return ""
    try:
        if p.stat().st_size > MAX_ICON:
            return ""
        return f"data:{kind};base64," + base64.b64encode(p.read_bytes()).decode("ascii")
    except OSError:
        return ""


def describe(folder: Path, manifest: dict, ext_id: str, source: str, lang: str) -> dict:
    """What the list keeps about an extension."""
    action = manifest.get("action") if isinstance(manifest.get("action"), dict) else None
    options = str((manifest.get("options_ui") or {}).get("page") or manifest.get("options_page") or "")
    hosts = _strings(manifest.get("host_permissions"))
    for script in manifest.get("content_scripts") or []:
        if isinstance(script, dict):
            hosts += _strings(script.get("matches"))
    permissions = [p for p in _strings(manifest.get("permissions"))]
    hosts += [p for p in permissions if "://" in p or p == "<all_urls>"]
    return {"id": ext_id, "name": (_message(folder, manifest, manifest["name"], lang) or ext_id)[:120],
            "version": str(manifest["version"])[:40],
            "description": _message(folder, manifest, manifest.get("description") or "", lang)[:300],
            "source": source, "action": action is not None, "options": options[:300],
            "icon": _icon_path(manifest)[:300],
            "permissions": sorted({p for p in permissions if "://" not in p and p != "<all_urls>"}),
            "hosts": sorted(set(hosts))}


_QUIET = frozenset({"storage", "unlimitedStorage", "activeTab", "scripting", "alarms", "contextMenus", "offscreen",
                    "notifications", "idle", "favicon", "fontSettings", "sidePanel", "gcm", "power", "tts",
                    "declarativeNetRequestFeedback", "system.display", "system.cpu", "system.memory", "wallpaper",
                    "webNavigation", "tabGroups", "search", "userScripts", "background", "printerProvider"})


def powers(ext: dict) -> list:
    """What this extension can do to the owner, in plain words, heaviest first: [{"text", "heavy"}]."""
    say = localefmt.chu
    out = []
    wide = [h for h in ext["hosts"] if h == "<all_urls>" or re.match(r"^[a-z*]+://(\*|\*\.[a-z]{2,6})(:[\d*]+)?/", h)]
    if wide:
        out.append((say("Đọc và sửa mọi trang mở trong trình duyệt này, kể cả trang đang đăng nhập",
                        "Read and change every page opened in this browser, signed-in pages included"), True))
    elif ext["hosts"]:
        names = []
        for h in ext["hosts"]:
            n = re.sub(r"^\*\.", "", re.sub(r"^[a-z*]+://", "", h).split("/")[0])
            if n and n not in names:
                names.append(n)
        shown = ", ".join(names[:5]) + (say(f" và {len(names) - 5} trang khác", f" and {len(names) - 5} more")
                                        if len(names) > 5 else "")
        out.append((say(f"Đọc và sửa trang: {shown}", f"Read and change pages on: {shown}"), False))
    named = {
        "debugger": (say("Điều khiển toàn bộ các tab như công cụ lập trình", "Control every tab the way developer tools do"), True),
        "cookies": (say("Đọc và sửa cookie đăng nhập", "Read and change sign-in cookies"), True),
        "proxy": (say("Đổi đường mạng (proxy) của trình duyệt", "Change the browser's network path (proxy)"), True),
        "webRequest": (say("Xem các yêu cầu mạng của trang", "See the network requests pages make"), True),
        "management": (say("Quản lý các tiện ích khác", "Manage other extensions"), True),
        "privacy": (say("Đổi cài đặt riêng tư", "Change privacy settings"), True),
        "browsingData": (say("Xoá dữ liệu duyệt web", "Clear browsing data"), True),
        "contentSettings": (say("Đổi quyền của từng trang", "Change what sites are allowed to do"), True),
        "tabs": (say("Xem địa chỉ và tiêu đề các tab", "See the address and title of tabs"), False),
        "history": (say("Đọc lịch sử duyệt web", "Read browsing history"), False),
        "bookmarks": (say("Đọc và sửa dấu trang", "Read and change bookmarks"), False),
        "clipboardRead": (say("Đọc bộ nhớ tạm của máy chạy Javis", "Read the clipboard of the machine that runs Javis"), False),
        "clipboardWrite": (say("Ghi vào bộ nhớ tạm của máy chạy Javis", "Write to the clipboard of the machine that runs Javis"), False),
        "downloads": (say("Tải file về máy chạy Javis", "Download files to the machine that runs Javis"), False),
        "geolocation": (say("Xem vị trí", "See the location"), False),
        "tabCapture": (say("Ghi hình và tiếng của tab", "Record a tab's picture and sound"), False),
        "desktopCapture": (say("Ghi hình màn hình", "Record the screen"), False),
        "identity": (say("Xin đăng nhập bằng tài khoản Google", "Ask to sign in with a Google account"), False),
        "nativeMessaging": (say("Nói chuyện với chương trình cài trên máy (ở đây không có, phần này sẽ không chạy)",
                                "Talk to a program on the machine (there is none here, so that part will not work)"), False),
    }
    for block in ("declarativeNetRequest", "declarativeNetRequestWithHostAccess"):
        named[block] = (say("Chặn hoặc đổi hướng nội dung trên trang", "Block or redirect content on pages"), False)
    other = []
    for p in ext["permissions"]:
        if p in named:
            if named[p] not in out:
                out.append(named[p])
        elif p not in _QUIET:
            other.append(p)
    if other:
        out.append((say("Quyền khác: ", "Other permissions: ") + ", ".join(other[:12]), False))
    out.sort(key=lambda x: not x[1])
    return [{"text": t, "heavy": heavy} for t, heavy in out]


def gained(old: dict, new: dict) -> bool:
    """Does the new version ask for more than the installed one? Then the owner is asked again."""
    return bool(set(new["permissions"]) - set(old.get("permissions") or [])
                or set(new["hosts"]) - set(old.get("hosts") or []))


# ============================================================
# What is installed
# ============================================================
class ExtensionStore:
    """The installed extensions, on disk under `<state>/browser-panel/extensions`. Blocking: call it in a thread."""

    def __init__(self, base: Callable[[], Path], lang: Callable[[], str] = lambda: "vi",
                 fetch: Optional[Callable[[str, str], bytes]] = None):
        self._base = base
        self._lang = lang
        self._fetch = fetch or download
        self._lock = threading.RLock()

    @property
    def root(self) -> Path:
        return Path(self._base()) / "extensions"

    def folder(self, ext_id: str) -> Path:
        if not _ID.match(str(ext_id or "")):
            raise ExtensionError("not_found", _not_found())
        return self.root / ext_id

    # ---- the list ----
    def _read(self) -> list:
        try:
            rows = json.loads((self.root / "index.json").read_text("utf-8")).get("extensions") or []
        except (OSError, ValueError, AttributeError):
            return []
        return [r for r in rows if isinstance(r, dict) and _ID.match(str(r.get("id") or ""))
                and (self.root / r["id"] / "manifest.json").is_file()]

    def _write(self, rows: list) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        tmp = self.root / f"index-{secrets.token_hex(4)}.tmp"
        tmp.write_text(json.dumps({"v": 1, "extensions": rows}, ensure_ascii=False, indent=1), "utf-8")
        os.replace(tmp, self.root / "index.json")

    def rows(self) -> list:
        with self._lock:
            return self._read()

    def enabled_ids(self) -> list:
        return [r["id"] for r in self.rows() if r.get("enabled")]

    def get(self, ext_id: str) -> dict:
        row = next((r for r in self.rows() if r["id"] == ext_id), None)
        if row is None:
            raise ExtensionError("not_found", _not_found())
        return row

    def public(self) -> list:
        """The list as the dashboard draws it."""
        return [self._public(r, self.root / r["id"]) for r in self.rows()]

    def _public(self, row: dict, folder: Path) -> dict:
        return {"id": row["id"], "name": row["name"], "version": row["version"], "description": row["description"],
                "enabled": bool(row.get("enabled")), "source": row["source"], "action": bool(row.get("action")),
                "options": bool(row.get("options")), "icon": icon_data(folder, row.get("icon") or ""),
                "powers": powers(row)}

    # ---- installing ----
    def prepare_ref(self, ref: str, version: str) -> dict:
        ext_id = parse_ref(ref)
        if not ext_id:
            raise ExtensionError("bad_ref", localefmt.chu(
                "Dán link của tiện ích trên Chrome Web Store, hoặc ID 32 chữ cái của nó.",
                "Paste the extension's Chrome Web Store link, or its 32-letter ID."))
        return self._prepare(self._fetch(ext_id, version), ext_id, "store")

    def prepare_file(self, data: bytes) -> dict:
        return self._prepare(data, "", "file")

    def _prepare(self, data: bytes, expect: str, source: str) -> dict:
        """Check and unpack into a pending folder. Returns what the owner is asked to agree to."""
        if len(data) > MAX_PACKAGE:
            raise ExtensionError("too_big", localefmt.chu("Tiện ích này quá lớn.", "This extension is too large."))
        ext_id, key, archive = read_crx(data) if data[:4] == b"Cr24" else ("", b"", data)
        if expect and ext_id != expect:
            raise ExtensionError("bad_package", localefmt.chu(
                "File tải về không phải tiện ích đã chọn, nên không cài.",
                "The download is not the extension that was asked for, so it was not installed."))
        self.sweep_pending()
        token = secrets.token_hex(8)
        pending = self.root / f"pending-{token}"
        files = pending / "files"
        try:
            files.mkdir(parents=True)
            unpack(archive, files)
            manifest = read_manifest(files)
            if not key:
                key = self._zip_key(manifest)
                ext_id = id_from_key(key)
            manifest["key"] = base64.b64encode(key).decode("ascii")
            manifest["incognito"] = "split"
            _add_starter(files, manifest)
            for name in ("update_url", "differential_fingerprint"):
                manifest.pop(name, None)
            (files / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), "utf-8")
            row = describe(files, manifest, ext_id, source, self._lang())
            (pending / "row.json").write_text(json.dumps(row, ensure_ascii=False), "utf-8")
        except ExtensionError:
            shutil.rmtree(pending, ignore_errors=True)
            raise
        except OSError as e:
            shutil.rmtree(pending, ignore_errors=True)
            raise ExtensionError("disk", localefmt.chu(f"Không ghi được tiện ích xuống đĩa: {e.strerror or e}",
                                                       f"The extension could not be written to disk: {e.strerror or e}")) from e
        except (ValueError, TypeError, AttributeError, KeyError, RecursionError) as e:
            # Fields of the wrong kind, a name that is no real text: nothing a proper package has.
            shutil.rmtree(pending, ignore_errors=True)
            raise ExtensionError("bad_package", localefmt.chu(
                f"manifest.json của tiện ích này bị hỏng ({type(e).__name__}).",
                f"This extension's manifest.json is broken ({type(e).__name__}).")) from e
        old = next((r for r in self.rows() if r["id"] == ext_id), None)
        return {"token": token, **self._public(row, files), "installed_version": old["version"] if old else "",
                "asks_more": gained(old, row) if old else True}

    def _zip_key(self, manifest: dict) -> bytes:
        """The key a .zip without a signature gets its ID from. One that carries its own keeps it; otherwise the name
        decides, so a newer zip of the same extension replaces the old one and finds its settings again."""
        try:
            key = base64.b64decode(str(manifest.get("key") or ""), validate=True)
        except ValueError:
            key = b""
        return key or hashlib.sha512(b"javis-zip-extension\0" + str(manifest["name"]).encode("utf-8")).digest()

    def commit(self, token: str) -> dict:
        """Put a pending extension among the installed ones (on, or as it was when it replaces an older version)."""
        if not re.fullmatch(r"[0-9a-f]{16}", str(token or "")):
            raise ExtensionError("expired", _expired())
        pending = self.root / f"pending-{token}"
        with self._lock:
            try:
                row = json.loads((pending / "row.json").read_text("utf-8"))
            except (OSError, ValueError) as e:
                raise ExtensionError("expired", _expired()) from e
            rows = self._read()
            old = next((r for r in rows if r["id"] == row["id"]), None)
            if old is None and len(rows) >= MAX_INSTALLED:
                raise ExtensionError("too_many", localefmt.chu(
                    f"Đã có {MAX_INSTALLED} tiện ích, gỡ bớt rồi cài tiếp.",
                    f"{MAX_INSTALLED} extensions are installed, the most allowed. Remove one first."))
            now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            row.update({"enabled": old["enabled"] if old else True, "added": old["added"] if old else now,
                        "updated": now})
            dest = self.root / row["id"]
            try:
                if dest.exists():
                    os.replace(dest, pending / "old")
                os.replace(pending / "files", dest)
            except OSError as e:
                if not dest.exists() and (pending / "old").exists():
                    os.replace(pending / "old", dest)
                raise ExtensionError("disk", localefmt.chu(
                    f"Không ghi được tiện ích xuống đĩa: {e.strerror or e}",
                    f"The extension could not be written to disk: {e.strerror or e}")) from e
            shutil.rmtree(pending, ignore_errors=True)
            self._write([row if r["id"] == row["id"] else r for r in rows] if old else rows + [row])
        return {**self._public(row, dest), "fresh": old is None}

    def discard(self, token: str) -> None:
        if re.fullmatch(r"[0-9a-f]{16}", str(token or "")):
            shutil.rmtree(self.root / f"pending-{token}", ignore_errors=True)

    def set_enabled(self, ext_id: str, on: bool) -> dict:
        with self._lock:
            row = self.get(ext_id)
            row["enabled"] = bool(on)
            self._write([row if r["id"] == ext_id else r for r in self._read()])
            return row

    def remove(self, ext_id: str) -> None:
        with self._lock:
            folder = self.folder(ext_id)
            self._write([r for r in self._read() if r["id"] != ext_id])
            shutil.rmtree(folder, ignore_errors=True)

    def sweep_pending(self, every: bool = False) -> None:
        """Pending copies nobody agreed to: older ones, or all of them at server start."""
        try:
            for d in self.root.iterdir():
                if d.name.startswith("pending-") and (every or time.time() - d.stat().st_mtime > PENDING_S):
                    shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass


def _not_found() -> str:
    return localefmt.chu("Không thấy tiện ích này trong danh sách.", "This extension is not in the list.")


def _expired() -> str:
    return localefmt.chu("Lượt cài này đã hết hạn, bấm cài lại.", "This install has expired. Start it again.")


def download(ext_id: str, version: str) -> bytes:
    """The extension's package from the Chrome Web Store (blocking)."""
    import httpx
    url = _DOWNLOAD.format(id=ext_id, version=re.sub(r"[^\d.]", "", version) or "150.0.0.0")
    try:
        with httpx.stream("GET", url, follow_redirects=True, timeout=60) as r:
            if r.status_code in (204, 404):
                raise ExtensionError("not_in_store", localefmt.chu(
                    "Chrome Web Store không có tiện ích này, hoặc nó không còn chạy với Chromium hiện nay.",
                    "The Chrome Web Store does not have this extension, or it no longer runs on current Chromium."))
            if r.status_code != 200:
                raise ExtensionError("store_error", localefmt.chu(
                    f"Chrome Web Store trả lỗi {r.status_code}. Thử lại sau, hoặc tải file .crx/.zip rồi cài từ file.",
                    f"The Chrome Web Store answered with error {r.status_code}. Try again later, or install from a "
                    ".crx/.zip file."))
            chunks, size = [], 0
            for chunk in r.iter_bytes(1 << 16):
                size += len(chunk)
                if size > MAX_PACKAGE:
                    raise ExtensionError("too_big", localefmt.chu("Tiện ích này quá lớn.",
                                                                  "This extension is too large."))
                chunks.append(chunk)
            return b"".join(chunks)
    except httpx.HTTPError as e:
        raise ExtensionError("store_error", localefmt.chu(
            f"Máy chạy Javis không nối được Chrome Web Store ({type(e).__name__}). Tải file .crx/.zip rồi cài từ file.",
            f"The machine that runs Javis could not reach the Chrome Web Store ({type(e).__name__}). Install from a "
            ".crx/.zip file instead.")) from e
