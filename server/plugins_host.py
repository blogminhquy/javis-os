"""
plugins_host.py - Hệ PLUGIN của Javis (port ý tưởng "plugin" của nousresearch/hermes-agent).

Plugin = THƯ MỤC Python thả vào, tự thêm TOOL (ra MỌI engine qua mcp_hub) + HOOK lifecycle,
KHÔNG phải sửa lõi. Mỗi plugin gồm:
    <dir>/plugin.yaml   - manifest (name, slug, description, version, author, enabled, min_mode)
    <dir>/plugin.py     - có def register(ctx): ctx.register_tool(...) / ctx.register_hook(...)

NGUỒN plugin (giống bundled/user của Hermes):
    - BUNDLED  <project>/system/plugins/<slug>/    ship theo app, TIN CẬY (cộng plugin đã ra Store mà máy này còn
               dùng, xem moved_plugins.py)
    - VAULT    <vault>/plugins/<slug>/  (hoặc  <vault>/Javis/plugins/<slug>/)   do user tạo

TOOL plugin đi qua mcp_hub.discover_all → Claude Code / Codex (HTTP /hub/mcp) + engine API
(in-process). TÔN TRỌNG 3 mức quyền của Javis qua `min_mode` (readonly/safe/full), enforce y hệt
tool ghi file builtin. HOOK 'pre_tool_call'/'post_tool_call' được mcp_hub bắn quanh MỌI tool call
khi có plugin đăng ký (0 overhead khi không plugin nào dùng hook).

AN TOÀN (lớp CỨNG - plugin chạy code Python THẬT trong tiến trình server):
    - Bundled: tự nạp khi effective-enabled (mặc định theo manifest `enabled:`).
    - Vault:  loaded when the manifest says enabled:true. Since 0.162.0 (owner decision) user and vault
      plugins load by default; JAVIS_ENABLE_USER_PLUGINS=false opts out (it used to be opt-in, like
      Hermes HERMES_ENABLE_PROJECT_PLUGINS).
    - Enable-state: bundled ở STATE_DIR/plugins.json (override, KHÔNG mutate file app);
      vault ở frontmatter plugin.yaml.
    - 1 plugin lỗi KHÔNG làm sập hub: mọi load/tool/hook đều bọc try/except.
"""
from __future__ import annotations

import asyncio
import copy
import importlib.util
import inspect
import json
import kept
import os
import re
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import yaml
import fastyaml

import mcp_catalog
import localefmt
import moved_plugins
import plugin_api
import plugin_menu
import plugin_tool_calls
import turn_context
from config import STATE_DIR

PROJECT_ROOT = Path(__file__).parent.parent
BUNDLED_DIR = PROJECT_ROOT / "system" / "plugins"
GLOBAL_DIR = STATE_DIR / "plugins"                # plugin TOÀN CỤC do user cài - CHUNG mọi brain
_STATE_PATH = STATE_DIR / "plugins.json"          # override bật/tắt cho bundled
_PLUGIN_DATA_DIR = STATE_DIR / "plugin-data"      # state riêng mỗi plugin (không đụng vault)

VALID_MIN_MODE = ("readonly", "safe", "full")
_ENTRY_FILES = ("plugin.py", "__init__.py")

# slug + tool name: chống traversal / chèn tên tool lạ
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_TOOL_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_HTTP_PATH_RE = re.compile(r"^[A-Za-z0-9._~-]+(/[A-Za-z0-9._~-]+)*$")
_WELL_KNOWN_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_HTTP_METHODS = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE"})
# Nguồn được mở đường HTTP. Thiếu 'vault' là CHỦ Ý: model ghi được vào brain.
_HTTP_NGUON = frozenset({"bundled", "pack", "user"})

# Tên tool builtin/lõi - plugin KHÔNG được trùng (mcp_hub cũng skip lúc merge, đây là lớp 2).
_RESERVED_TOOLS = {"javis_connections", "javis_read_file", "javis_list_dir",
                   "javis_write_file", "javis_use_skill", "javis_edit_file", "javis_search_files",
                   "javis_run_command", "javis_terminal", "javis_process",
                   "javis_web_search", "javis_web_fetch"}

# Name of the in-process plugin MCP server the Claude Agent SDK engine mounts (claude_sdk_engine).
PLUGIN_SERVER = "javis-plugins"


def grant_patterns(names) -> List[str]:
    """Allowlist entries that grant a gated background session exactly these plugin tools.

    Background lanes below Full run with an allowlist (Read/Write/Edit...) and no MCP, which used
    to mean no plugin tool at all: a Kanban job or a workflow step that had to make an image could
    never reach `javis_generate_image` without opening Full access, which also opens posting and
    messaging. Naming the tool here grants that one tool and nothing else. Both server names are
    listed: the SDK engine serves plugins in-process as `javis-plugins`, and when the hub is
    attached the same tool is also reachable as `mcp__javis__<name>`. The tool's own `min_mode`
    is still checked at call time against the session mode, so this never lifts a level."""
    out: List[str] = []
    for n in names or ():
        n = str(n or "").strip()
        if _TOOL_RE.match(n):
            out += [f"mcp__{PLUGIN_SERVER}__{n}", f"mcp__javis__{n}"]
    return list(dict.fromkeys(out))


def granted_plugin_tools(allowed) -> set:
    """Plugin tool names an allowlist grants through the in-process server (see grant_patterns)."""
    pre = f"mcp__{PLUGIN_SERVER}__"
    return {str(p)[len(pre):] for p in (allowed or ()) if str(p).startswith(pre) and "*" not in str(p)}


_lock = threading.Lock()
_holding = threading.local()     # set on the thread that holds _lock (see ensure_shared_loaded)


class _locked:
    """`with _locked():` takes `_lock` and marks this thread as holding it. A plugin's `register` or `on_unload`
    runs under the lock and may ask access.py a question; the mark tells the loader not to take the lock again on
    the same thread, which would wait forever."""

    def __enter__(self):
        _lock.acquire()
        self._was = getattr(_holding, "on", False)
        _holding.on = True
        return self

    def __exit__(self, *exc):
        _holding.on = self._was
        _lock.release()
        return False


_PROVIDER_PLUGINS: set = set()   # slugs that installed a permission provider through their ctx (see _settle_provider)
_AI_HOOK_PLUGINS: set = set()   # slugs that handed AI account hooks through their ctx (see _settle_ai_hooks)
# cache theo vault_root: {sig, plugins:[LoadedPlugin], hooks:{event:[cb]}, errors:{slug:msg}}
_cache: Dict[str, dict] = {}


def valid_slug(s: Any) -> bool:
    return bool(_SLUG_RE.match(str(s or "")))


_OFF_VALUES = ("0", "false", "no", "off")


def _env_user_enabled() -> bool:
    """May user-installed plugins run (global STATE_DIR/plugins + vault/plugins)?

    0.162.0, owner decision: YES BY DEFAULT. Each plugin still runs only when its own manifest says
    `enabled: true` (a plugin created from chat starts at `enabled: false`), and the permission level
    of the caller still decides every tool call. Opt out with JAVIS_ENABLE_USER_PLUGINS=false (or
    the old alias JAVIS_ENABLE_VAULT_PLUGINS=false) and a restart. The new name wins when both are
    set; an empty value counts as not set. Bundled plugins never go through this gate."""
    for k in ("JAVIS_ENABLE_USER_PLUGINS", "JAVIS_ENABLE_VAULT_PLUGINS"):
        v = str(os.getenv(k, "") or "").strip().lower()
        if v:
            return v not in _OFF_VALUES
    return True


# Alias tương thích: main.py + code cũ còn gọi _env_vault_enabled().
_env_vault_enabled = _env_user_enabled


def global_plugins_dir() -> Path:
    """Thư mục plugin TOÀN CỤC (chung mọi brain) - JAVIS_STATE_DIR/plugins."""
    return GLOBAL_DIR


# ============================================================
# State (bundled override) - STATE_DIR/plugins.json
# ============================================================
# Cache đọc file theo (mtime_ns, size) - cùng khuôn với config.read_settings (config.py:136).
# Vì sao cần: describe() chạy trên đường nóng system prompt (mỗi lượt chat, mỗi task Kanban,
# mỗi lần nhắc hẹn nổ, mỗi tick loop). Mỗi lần nó đọc + parse plugin.yaml của MỌI plugin, và
# _effective_enabled còn đọc lại plugins.json cho TỪNG plugin bundled - 8 plugin là 8 lần đọc
# cùng một file. File đổi thì mtime/size đổi nên tự nạp lại; bật/tắt plugin ghi thẳng vào
# manifest hoặc plugins.json nên cũng tự hết hạn.
# Luôn trả BẢN SAO SÂU: cả hai dict đều bị nơi gọi sửa tại chỗ rồi ghi ngược ra file
# (xem toggle ở cuối file), trả thẳng object trong cache là bẩn cache.
_STATE_CACHE = {"sig": None, "data": None}
_MANIFEST_CACHE: dict = {}


_MISSING = "<khong-ton-tai>"


def _stat_sig(p: Path):
    """(mtime_ns, size), hoặc _MISSING khi file chưa có, hoặc None khi lỗi lạ (không cache).

    Phân biệt 'chưa có file' với 'lỗi lạ' là cần thiết: plugins.json chỉ sinh ra khi user
    bật/tắt plugin bundled lần đầu, nên trên phần lớn bản cài nó KHÔNG tồn tại. Gộp nó vào
    None thì _read_state không cache được và mỗi describe() lại ném FileNotFoundError một
    lần cho MỖI plugin bundled - đúng cái đang muốn bỏ.
    """
    try:
        st = p.stat()
        return (st.st_mtime_ns, st.st_size)
    except FileNotFoundError:
        return _MISSING
    except OSError:
        return None


def _read_state() -> dict:
    sig = _stat_sig(_STATE_PATH)
    if sig is not None and sig == _STATE_CACHE["sig"] and _STATE_CACHE["data"] is not None:
        return copy.deepcopy(_STATE_CACHE["data"])
    try:
        d = json.loads(_STATE_PATH.read_text(encoding="utf-8"))
        out = d if isinstance(d, dict) else {}
    except Exception:
        out = {}
    if sig is not None:
        _STATE_CACHE["sig"] = sig
        _STATE_CACHE["data"] = copy.deepcopy(out)
    return out


def _write_state(state: dict) -> None:
    try:
        _STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = _STATE_PATH.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(_STATE_PATH)
    except Exception as e:
        print(f"[plugins] ghi state lỗi: {e}", file=sys.stderr)


# ============================================================
# Discovery (chỉ ĐỌC manifest - KHÔNG chạy code plugin)
# ============================================================
def vault_plugins_dir(vault_root: Optional[str]) -> Optional[Path]:
    """Thư mục plugin của vault: ưu tiên <root>/plugins (cấu trúc phẳng mới),
    fallback <root>/Javis/plugins (cấu trúc cũ). Trả path mặc định (có thể chưa tồn tại)."""
    if not vault_root:
        return None
    root = Path(vault_root)
    flat = root / "plugins"
    if flat.is_dir():
        return flat
    nested = root / "Javis" / "plugins"
    if nested.is_dir():
        return nested
    return flat


def _pack_plugin_dirs() -> List[tuple]:
    """[(slug, dir, pack_id)] cho plugin nằm trong GÓI đang bật. Rỗng nếu module packs lỗi."""
    try:
        import packs
        return [(d.name, d, pid) for pid, d in packs.plugin_dirs()]
    except Exception as e:
        print(f"[plugins] không đọc được plugin của gói: {e}", file=sys.stderr)
        return []


def _iter_plugin_dirs(vault_root: Optional[str]):
    """Yield (source, plugin_dir). source ∈ {'bundled','pack','user','vault'} (dedupe theo slug,
    nguồn SAU đè nguồn TRƯỚC): bundled (ship theo app) → pack (gói cài từ .zip) → user
    (GLOBAL_DIR, chung mọi brain) → vault (riêng 1 brain).
    'user' và 'pack' KHÔNG phụ thuộc vault_root nên nạp được ở MỌI brain và MỌI engine.

    Vì sao 'pack' đứng SAU bundled mà TRƯỚC user: đặt sau bundled thì hành vi cũ
    (user/vault đè bundled) giữ nguyên bit-for-bit, không phá một shadow nào đang chạy. Còn
    việc gói KHÔNG được đè bundled thì chặn ở chỗ khác và chặn sớm hơn - trình cài từ chối
    ngay một gói mang plugin trùng slug bundled, xem `_slug_bundled`."""
    seen: Dict[str, tuple] = {}
    for source, base in (("bundled", BUNDLED_DIR),):
        if not base or not Path(base).is_dir():
            continue
        for d in sorted(Path(base).iterdir()):
            if d.is_dir() and any((d / e).is_file() for e in _ENTRY_FILES):
                seen[d.name] = (source, d)
    for d in moved_plugins.kept_dirs():     # left the app for a Store pack, still in use on this machine
        seen[d.name] = ("bundled", d)
    for slug, d, _pid in _pack_plugin_dirs():
        seen[slug] = ("pack", d)
    for source, base in (("user", GLOBAL_DIR), ("vault", vault_plugins_dir(vault_root))):
        if not base or not Path(base).is_dir():
            continue
        for d in sorted(Path(base).iterdir()):
            if d.is_dir() and any((d / e).is_file() for e in _ENTRY_FILES):
                seen[d.name] = (source, d)   # trùng slug: nguồn sau ghi đè
    for _slug, (source, d) in seen.items():
        yield source, d


def _slug_bundled() -> set:
    """Slug của plugin ĐI KÈM APP. Trình cài từ chối gói mang plugin trùng một trong số này.

    Vì sao chặn ở lúc CÀI chứ không lúc nạp: một gói lặng lẽ thay `javis_task` hay
    `javis_schedule` dưới một màn hình xác nhận chỉ nói "gói này chạy mã" là đúng kiểu bất ngờ
    không nên có. Chặn sớm thì người dùng thấy lý do trước khi có gì rơi xuống đĩa."""
    try:
        return {d.name for d in BUNDLED_DIR.iterdir()
                if d.is_dir() and any((d / e).is_file() for e in _ENTRY_FILES)}
    except OSError:
        return set()


def _theo_ngon_ngu(manifest: dict, khoa: str, goc: str) -> str:
    """Tên/mô tả HIỂN THỊ trên trang Plugins theo ngôn ngữ giao diện của thiết bị đang xem.

    Cùng quy ước với SKILL.md: khoá `name_<mã>` / `description_<mã>` nằm cạnh bản gốc
    (`name_en: ...`). Không có bản cho ngôn ngữ đó thì dùng bản tiếng Anh nếu có (cùng luật suy
    biến với dashboard), không nữa thì bản gốc. Chỉ dùng để HIỂN THỊ: mô tả tool gửi cho model
    vẫn lấy bản gốc."""
    try:
        import lang_registry
        import localefmt
        ma = localefmt.ngon_ngu_giao_dien()
        if ma == lang_registry.MAC_DINH:
            return goc
        for m in (ma, lang_registry.DU_PHONG_GIAO_DIEN):
            v = manifest.get(f"{khoa}_{m}")
            if isinstance(v, str) and v.strip():
                return v.strip()
    except Exception:
        pass
    return goc


def _read_manifest(pdir: Path) -> Tuple[dict, str]:
    f = pdir / "plugin.yaml"
    if not f.is_file():
        f = pdir / "plugin.yml"
    if not f.is_file():
        return {}, ""
    sig, key = _stat_sig(f), str(f)
    hit = _MANIFEST_CACHE.get(key)
    if sig is not None and hit is not None and hit["sig"] == sig:
        return copy.deepcopy(hit["manifest"]), hit["err"]
    try:
        m = fastyaml.safe_load(f.read_text(encoding="utf-8")) or {}
        out, err = (m if isinstance(m, dict) else {}), ""
    except Exception as e:
        out, err = {}, f"manifest lỗi: {type(e).__name__}: {e}"
    if sig is not None:
        _MANIFEST_CACHE[key] = {"sig": sig, "manifest": copy.deepcopy(out), "err": err}
    return out, err


def _entry_file(pdir: Path) -> Optional[Path]:
    for e in _ENTRY_FILES:
        p = pdir / e
        if p.is_file():
            return p
    return None


def da_go(slug: str) -> bool:
    """Plugin ĐI KÈM APP mà người dùng đã GỠ.

    "Gỡ" không phải xoá file: cây code read-only trên Docker nên xoá là EACCES, còn trên bản
    native thì lượt `git pull` sau đó mọc lại - một thứ "đã xoá" mà tự quay về thì tệ hơn một
    thứ đang tắt. Nên gỡ nghĩa là biến khỏi danh sách chính, khỏi mọi engine, khỏi prompt; file
    vẫn nằm trong bản cài và cài lại là một cú bấm.

    Khác `disabled` ở Ý ĐỊNH: tắt là "tạm không dùng, vẫn để đó nhìn", gỡ là "tôi không cần
    thứ này". Giao diện đối xử hai trạng thái đó khác nhau nên sổ ghi cũng tách."""
    return slug in (_read_state().get("removed") or [])


def _effective_enabled(source: str, slug: str, manifest: dict) -> bool:
    """Bật/tắt HIỆU LỰC (chưa tính env gate của vault)."""
    if da_go(slug):
        return False
    if source == "bundled":
        st = _read_state()
        if slug in (st.get("disabled") or []):
            return False
        if slug in (st.get("enabled") or []):
            return True
        return bool(manifest.get("enabled", False))
    # user (global) + vault: theo 'enabled' trong manifest (toggle ghi thẳng manifest)
    return bool(manifest.get("enabled", False))


def describe(vault_root: Optional[str] = None) -> List[dict]:
    """Metadata MỌI plugin (KHÔNG chạy code plugin) - cho UI/index/endpoint.
    Kèm trạng thái load lỗi nếu cache đã từng nạp."""
    errors = (_cache.get(_key(vault_root)) or {}).get("errors") or {}
    env_ok = _env_user_enabled()
    out: List[dict] = []
    for source, pdir in _iter_plugin_dirs(vault_root):
        slug = pdir.name
        manifest, merr = _read_manifest(pdir)
        name = manifest.get("name") or slug
        want = _effective_enabled(source, slug, manifest)
        user_src = source in ("user", "vault")
        gated = bool(user_src and want and not env_ok)   # muốn bật nhưng env chặn
        # Nguồn 'pack' KHÔNG chịu cổng env: nó đã đi qua trình cài, tức có người xem rồi bấm
        # đồng ý, và chữ ký mã được đối chiếu lại ở mỗi lần nạp. Thiếu vế này thì thẻ báo
        # "bật (chưa nạp)" trong khi tool của nó đã ra tới mọi engine - nói sai với người dùng.
        loaded = want and (env_ok or source in ("bundled", "pack")) and plugin_api.supports(manifest)
        mm = manifest.get("min_mode", "readonly")
        out.append({
            "slug": slug, "name": _theo_ngon_ngu(manifest, "name", name), "source": source,
            "description": _theo_ngon_ngu(manifest, "description", manifest.get("description", "")),
            "version": str(manifest.get("version", "")), "author": manifest.get("author", ""),
            "enabled": bool(want), "loaded": bool(loaded), "gated": gated,
            "min_mode": mm if mm in VALID_MIN_MODE else "readonly",
            "tools": list(manifest.get("tools") or []),
            "hooks": list(manifest.get("hooks") or []),
            "valid_slug": valid_slug(slug), "removed": da_go(slug),
            "requires_api": plugin_api.required_api(manifest), "api_ok": plugin_api.supports(manifest),
            # Trang riêng của plugin: chỉ đưa ra khi plugin có quyền mở đường HTTP và đang nạp
            # được, không thì nút "Mở trang" trỏ vào một đường 404.
            "page": (f"/ext/{slug}/" + (_trang_cua(manifest) or "")
                     if (_trang_cua(manifest) is not None and loaded
                         and source in _HTTP_NGUON) else ""),
            "error": merr or errors.get(slug, ""),
            "dir": str(pdir),
        })
    return out


# ============================================================
# PluginContext - API cho register(ctx)
# ============================================================
class _OwnSubBrainsFor:
    """own_sub_brain.py as one plugin sees it: every name as the module has it, with `transfer` logging that plugin
    as the caller (2026-12-22)."""

    def __init__(self, module, by: str):
        self._module, self._by = module, by

    def __getattr__(self, name):
        return getattr(self._module, name)

    def transfer(self, folder, to_user, brains_dir=None, expected_from=None):
        return self._module.transfer(folder, to_user, brains_dir, expected_from=expected_from, by=self._by)


class PluginContext:
    """Thứ plugin nhận trong register(ctx). Đăng ký tool + hook, kèm tiện ích state/log."""

    def __init__(self, slug: str, source: str, plugin_dir: Path, vault_root: Optional[str]):
        self.slug = slug
        self.source = source
        self.dir = Path(plugin_dir)
        self.vault_root = vault_root
        self.state_dir = STATE_DIR
        self.api_version = plugin_api.VERSION     # what this Javis offers; see plugin_api.py
        self._tools: List[dict] = []
        self._hooks: Dict[str, List[Callable]] = {}
        self._on_unload: List[Callable] = []
        self._http: List[dict] = []
        self._well_known: Dict[str, Callable] = {}
        self._webhook_handlers: Dict[str, dict] = {}
        self._brand = False              # register_brand was called: its unload is set once, however often it is called

    @property
    def data_dir(self) -> Path:
        """Thư mục state RIÊNG của plugin (tự tạo). KHÔNG nằm trong vault."""
        d = _PLUGIN_DATA_DIR / self.slug
        try:
            d.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
        return d

    def register_tool(self, name: str, description: str, handler: Callable,
                      schema: Optional[dict] = None, parameters: Optional[dict] = None,
                      min_mode: str = "readonly", check_fn: Optional[Callable] = None,
                      emoji: str = "", visible_fn: Optional[Callable] = None,
                      op_modes: Optional[dict] = None, op_key: str = "op", description_en: str = "") -> None:
        """Thêm 1 tool cho MỌI engine. handler(args: dict, ctx: PluginContext) -> str (sync|async).
        min_mode: readonly(mặc định, luôn chạy) | safe(chặn ở chế độ suggest) | full(chỉ chế độ full).
        check_fn(): None nếu sẵn sàng, hoặc str lý do để chặn (vd chưa đăng nhập).
        visible_fn(vault_root) -> bool: tool chỉ có mặt trong danh sách khi hàm trả True cho brain đó.
        Khác check_fn: check_fn chặn lúc GỌI nhưng tool vẫn hiện, visible_fn giấu hẳn tool khỏi brain
        chưa bật tính năng, nên brain đó không thấy, không tốn chỗ trong prompt và không gọi nhầm.

        op_modes: per-operation levels for a tool that multiplexes several operations through one
        argument (`op_key`, default "op"), e.g. {"write": "safe"} on a tool whose other ops only
        read. `min_mode` stays the floor every op needs; an op listed here needs the stronger of the
        two, and an op NOT listed needs the strongest level the tool declares at all, so a typo can
        never slip a write through at the read level. The tool stays listed at every level and the
        gate runs at call time, like any plugin tool."""
        if not _TOOL_RE.match(str(name or "")):
            raise ValueError(f"tên tool không hợp lệ (a-z0-9_): {name!r}")
        if min_mode not in VALID_MIN_MODE:
            min_mode = "readonly"
        ops = {}
        for k, v in (op_modes or {}).items():
            k = str(k or "").strip().lower()
            if k and v in VALID_MIN_MODE:
                ops[k] = v
        self._tools.append({
            "name": name, "description": description or name, "handler": handler,
            "description_en": description_en,
            "schema": schema or parameters or {"type": "object", "properties": {}},
            "min_mode": min_mode, "check_fn": check_fn, "emoji": emoji, "visible_fn": visible_fn,
            "op_modes": ops, "op_key": str(op_key or "op"),
        })

    def on_unload(self, fn: Callable) -> None:
        """Đăng ký việc phải làm khi plugin bị TẮT hoặc GỠ. Chạy ngược thứ tự đăng ký.

        Tool và hook thì Javis tự thu hồi được: chúng chỉ nằm trong danh sách của
        `LoadedPlugin` trong cache, và hub dựng lại bảng route mỗi lần cache hết hạn. Cái Javis
        KHÔNG tự thu hồi được là thứ `register()` mở ra với thế giới bên ngoài - một thread,
        một socket, một watcher hệ tệp, một tiến trình con. Nếu plugin mở thứ như vậy thì phải
        tự đóng ở đây, nếu không nó sống tiếp sau khi người dùng đã bấm Tắt.

        Lỗi trong callback bị nuốt và in ra stderr: một plugin dọn dẹp hỏng không được phép
        chặn việc tắt nó."""
        if callable(fn):
            self._on_unload.append(fn)

    def register_hook(self, event: str, callback: Callable) -> None:
        """Đăng ký callback lifecycle. v1 hỗ trợ: 'pre_tool_call', 'post_tool_call'
        (bắn quanh MỌI tool call). callback(**kwargs) - nhận tool_name, args, result, mode,
        vault_root, turn. Luôn khai `**kwargs` trong callback: các khoá mới được thêm theo thời gian
        (vd `denied` ở post_tool_call), và một callback khai cứng tham số sẽ gãy khi đó.

        **`pre_tool_call` CHẶN ĐƯỢC** (từ 0.63.1 - trước đó nó chỉ quan sát được dù docstring
        này nói "bắn quanh mọi tool call" nên ai cũng tưởng là chốt chặn). Giá trị trả về:

            return {"deny": "lý do"}    -> tool KHÔNG chạy, model nhận đúng câu lý do đó
            return {"args": {...}}      -> thay tham số rồi mới chạy
            return None                 -> không ảnh hưởng (mặc định, plugin cũ giữ nguyên)

        Hook ném lỗi thì tool VẪN CHẠY (fail-open có chủ ý, xem `_fire_pre`). `post_tool_call`
        không chặn được: lúc đó tool đã chạy rồi.

        **`turn`** (cả pre lẫn post): ai đang nói trong lượt gọi tool này, dạng
        `{"kenh", "sender_id", "chat_type", "chat_id", "la_chu"}` - chi tiết ở `turn_context`.
        `None` = không xác định được (việc nền, engine chưa mang được khoá lượt): hook cần danh
        tính thì coi None là "không ai", KHÔNG phải "chủ máy".

        **`chatbot_turn_context`**: fired once per chatbot turn, right before the engine runs. It
        receives `channel, account_id, bot_id, chat_type, chat_id, sender_id, vault_root, trial` and
        may return ONE short line for that turn's system prompt. See `chatbot_turn_context` below.
        """
        self._hooks.setdefault(str(event), []).append(callback)


    # ---- đường HTTP (0.64.26) ----
    #
    # Sinh ra để "Javis trong ChatGPT" rời lõi thành một gói trong kho: gói đó phải mở cửa OAuth
    # và một địa chỉ MCP cho máy chủ OpenAI gọi vào, mà plugin trước đây chỉ đăng ký được tool
    # và hook. Cố ý làm CHUNG chứ không may đo cho một gói: webhook của dịch vụ ngoài là cùng
    # một nhu cầu.
    #
    # Ranh giới (lõi ép, plugin không nới được):
    #   - Mọi đường nằm dưới `/ext/<slug>/`, không chiếm được đường nào của lõi.
    #   - MẶC ĐỊNH đòi phiên đăng nhập dashboard thật (token API không qua).
    #   - `public=True`: không đòi đăng nhập - plugin TỰ xác thực (token OAuth, chữ ký webhook).
    #   - `no_cookie=True` (chỉ đi kèm public): miễn hàng rào CSRF, và lõi GỠ HẲN cookie khỏi
    #     request trước khi giao cho plugin. Miễn CSRF mà vẫn mang cookie là mở đường cho trang
    #     lạ mượn phiên của chủ; gỡ cookie thì đường đó không còn gì để mượn.
    #   - Chỉ plugin đi kèm app, plugin của GÓI đã đồng ý cài, và plugin global (đã qua cổng
    #     env) mới có đường. Plugin trong brain KHÔNG: model ghi được vào brain.

    def register_http(self, path: str, handler: Callable, methods=("GET",),
                      public: bool = False, no_cookie: bool = False) -> None:
        """Mở `/ext/<slug>/<path>`. handler(request, ctx) (sync|async) trả về một Response của
        Starlette, một dict/list (thành JSON) hoặc một chuỗi (thành HTML)."""
        duong = str(path or "").strip("/")
        if duong and (not _HTTP_PATH_RE.match(duong)
                      or any(p in (".", "..") for p in duong.split("/"))):
            raise ValueError(f"đường HTTP không hợp lệ: {path!r}")
        if no_cookie and not public:
            raise ValueError("no_cookie chỉ đi kèm public=True")
        mt = tuple(sorted({str(m).upper() for m in (methods or ("GET",))}))
        if not mt or any(m not in _HTTP_METHODS for m in mt):
            raise ValueError(f"method không hợp lệ: {methods!r}")
        self._http.append({"path": duong, "handler": handler, "methods": mt,
                           "public": bool(public), "no_cookie": bool(no_cookie)})

    def register_event_handler(self, name: str, handler: Callable, schema: Optional[dict] = None,
                               min_mode: str = "full", description: str = "", ai: bool = False,
                               idempotent: bool = True) -> None:
        """Webhook platform (spec §8.2): a handler a webhook can bind as an action
        (`{"kind": "plugin", "plugin": "<slug>", "handler": "<name>"}`). Only the bound plugin + handler receives the
        event: nothing is broadcast to other plugins, and `fire_hook` is never used for business events.

        handler(envelope: dict, ctx) -> {"status": ..., "ref"?: job id, "detail"?: str} (sync or async). `envelope`
        holds `delivery_id` (the SAME on every retry of this delivery: keep it, and answer a second copy with the same
        job id), `event_id`, `hook_id`, `action_id`, `attempt`, `generation`, `source`, `brain`, `revision`,
        `verified`, `fields`, `payload`, `raw_sha256`, `business_key`, `level`. Never the owner's cookie or the
        sender's signing secret. Status:
          completed        done now (a short receipt in `detail`);
          accepted         the plugin committed the work in its OWN store and runs it on its own schedule (a 15-minute
                           wait, an approval list): return its job id in `ref`. Only after the plugin's commit;
          retryable_error  not done, try again later;     permanent_error  not done, never for this event;
          unknown          may have acted, the owner reconciles;     waiting_approval  waits for someone in the plugin.
        `schema` (webhook rules schema format, paths over the envelope: {"fields": {"fields.order_id": {"type":
        "string", "required": true}}}) is checked before the call: an event that does not fit is never handed over.
        `ai=True` declares that the handler calls a model: it then runs only when the owner allowed it in the action,
        and each call counts against the hook's AI budget. `idempotent` (default True: the contract above) lets a
        delivery whose worker died mid-call be handed over again under the same delivery id."""
        if not _TOOL_RE.match(str(name or "")):
            raise ValueError(f"tên handler không hợp lệ (a-z0-9_): {name!r}")
        if min_mode not in VALID_MIN_MODE:
            min_mode = "full"
        sch = None
        if schema:
            import webhook_rules
            sch = webhook_rules._v_schema(schema)
        self._webhook_handlers[str(name)] = {"handler": handler, "min_mode": min_mode,
                                             "description": str(description or "")[:300], "schema": sch,
                                             "ai": bool(ai), "idempotent": bool(idempotent)}

    def register_webhook_handler(self, name: str, handler: Callable, min_mode: str = "full",
                                 description: str = "", schema: Optional[dict] = None, ai: bool = False,
                                 idempotent: bool = True) -> None:
        """Older name of register_event_handler (same contract)."""
        self.register_event_handler(name, handler, schema=schema, min_mode=min_mode, description=description, ai=ai,
                                    idempotent=idempotent)

    async def call_tool(self, name: str, args: Optional[dict] = None) -> str:
        """Call another tool Javis lists, by name (#2103): `await ctx.call_tool("inbox_reply", {...})`. It goes through
        the same permission guard as an AI's call, at this run's level capped by what the running tool or handler
        declared (`min_mode`). Returns the tool's text, or "ERROR: ..." (refused, not listed, or broken)."""
        return await plugin_tool_calls.call(name, args, self.vault_root)

    def call_tool_sync(self, name: str, args: Optional[dict] = None, timeout: float = 150.0) -> str:
        """call_tool for a plain (sync) webhook event handler, which runs in a worker thread."""
        return plugin_tool_calls.call_sync(name, args, self.vault_root, timeout)

    # ---- what accounts did, without what they said (C10, 2026-12-20, account_activity.py) ----
    # For the plugin that manages people: managers and Admins see usage and an action log, never content.

    def connection_audit(self, user_ids=None, since=None, limit: int = 200) -> list:
        """Connection calls from the hub audit, newest first: [{ts, user_id, connection, connector, label, tool, level,
        kind, ok, args_keys}]. `user_ids` a list of account ids ("owner" for the owner; None for all), `since` epoch
        seconds or an ISO time, `limit` 1 to 1000. Never the arguments' values, the error text or the result.
        Only for a bundled plugin or a plugin of an installed pack."""
        if self.source not in ("bundled", "pack"):
            raise PermissionError("only a bundled plugin or a plugin of an installed pack may read the action log")
        import account_activity
        return account_activity.connection_audit(user_ids, since, limit)

    def usage_for(self, user_ids=None, days: int = 7) -> dict:
        """Per account per day model calls, tokens and cost over the last `days` days (1 to 90), with `last_used`:
        {"from", "to", "accounts": {id: {"days": {day: {...}}, "total": {...}, "last_used"}}}. `cost_usd` is Javis's
        estimate from its price table (`estimated`) for API models and 0 for subscription plans (`plan_turns`).
        Only for a bundled plugin or a plugin of an installed pack."""
        if self.source not in ("bundled", "pack"):
            raise PermissionError("only a bundled plugin or a plugin of an installed pack may read usage")
        import account_activity
        return account_activity.usage_for(user_ids, days)

    def cloud_code(self) -> str:
        """The activation code the owner saved on the Javis Store for paid packs (the token of api.javisos.com), or "".
        A paid pack's plugin activates itself with it instead of asking again. Never log it or put it in a URL. After a
        purchase email sign-in (license_signin.py) it is the machine token `JM-...` instead of a `JB-` key.
        Only for a bundled plugin or a plugin of an installed pack."""
        if self.source not in ("bundled", "pack"):
            raise PermissionError("only a bundled plugin or a plugin of an installed pack may read the activation code")
        import packs_fetch
        return packs_fetch.cloud_code()

    def register_permission_provider(self, provider: Callable, kinds=None) -> None:
        """Answer "may this account do this" for accounts that are not the owner (access.py).

        provider(question: dict) -> bool. The question holds `version`, `user_id`, `via`, `need` ("admin", "member"
        or "plugin") and what is being asked about (`kind`, `method`, `path`...). Only an answer of exactly True
        allows; an error counts as no. The owner is never asked, and nothing public is asked about.

        `kinds` (optional, a list of names, or one name) declares which of the newer question kinds
        (access.DECLARED_KINDS: "inbox", "background", "share", "spend") the provider answers. A newer kind it does
        not declare is not put to it: the core answers that kind's fallback (access.FALLBACKS), which keeps what
        accounts could do before. Older kinds are always asked, declared or not. List the kinds by name; never pass
        access.DECLARED_KINDS itself, or a later core's new kinds would be declared for a provider that cannot answer
        them. The spend question wants a number (USD a day; 1 is one dollar) or True (no limit) rather than a yes; see
        access.spend_limit. A pack that must also load on a core without `kinds` calls it as
        `try: ctx.register_permission_provider(fn, kinds=[...])` / `except TypeError: ctx.register_permission_provider(fn)`.

        One plugin holds this at a time, and only a plugin that ships with Javis or came in an installed pack: a
        plugin folder inside a brain can be written by a model, so it may not decide who is allowed. The provider is
        removed when the plugin is turned off or uninstalled."""
        if self.source not in ("bundled", "pack"):
            raise PermissionError("only a bundled plugin or a plugin of an installed pack may answer permission questions")
        import access
        access.set_provider(provider, self.slug, kinds)
        _PROVIDER_PLUGINS.add(self.slug)
        self.on_unload(lambda: access.clear_provider(self.slug))

    def register_share_source(self, kinds, list_items: Callable, revoke: Callable) -> None:
        """Show what this plugin shared with other people on the Sharing page (share_sources.py).

        `kinds`: {kind id: label}, the label a key of this plugin's `strings` or plain text. `list_items()` returns
        dicts with `id`, `kind`, `name`, `to` (whom it is shared with, in words) and optional `created` (epoch
        seconds). `revoke(id)` returns True once the item is no longer shared. Both may block (they run on a worker
        thread). One source per plugin; a second call replaces the first. Removed when the plugin is turned off or
        uninstalled.

        Only for a plugin that ships with Javis or came in an installed pack: a folder inside a brain can be written by
        a model, and this list is where the owner checks what left the install."""
        if self.source not in ("bundled", "pack"):
            raise PermissionError("only a bundled plugin or a plugin of an installed pack may list shared items")
        import share_sources
        share_sources.register(self.slug, kinds, list_items, revoke)
        self.on_unload(lambda: share_sources.unregister(self.slug))

    # ---- AI accounts for staff (2026-12-22, ai_accounts.py) ----
    # The core keeps who holds each AI account of the Models page and asks the provider (kind "ai_account") who may use
    # it; the plugin keeps who else may use it, and hears of every sign-in and removal through these hooks.

    def ai_accounts(self) -> list:
        """Every AI account of the Models page: [{"provider", "account", "holder", "label", "kind", "signed_in",
        "added_at"}]. `holder` is "owner" or the account id that signed it in; `label` the name typed on the Models
        page (never the sign-in's e-mail); `kind` "plan" or "api"; `added_at` a number above 0 naming this one sign-in
        (new for every sign-in, also under an id used before; kept when it is signed in again). Never an e-mail or a
        token. Only for a bundled plugin or a plugin of an installed pack."""
        self._account_manager("read AI accounts")
        import ai_accounts
        return ai_accounts.listing()

    def remove_ai_account(self, provider: str, account: str) -> bool:
        """Sign out and remove one AI account (a person's Gỡ, a locked or removed person's accounts). True once it is
        gone, then it is no longer in `ai_accounts()`; False when it could not be removed (account 1 of a plan card is
        the card's own sign-in, removed with its Disconnect on the Models page)."""
        self._account_manager("remove AI accounts")
        import ai_accounts
        return ai_accounts.remove(provider, account)

    def on_ai_account(self, added: Callable, removed: Callable) -> None:
        """Hear of AI accounts signed in and removed. `added(holder, provider, account, choice, added_at)` once a
        sign-in works and before any turn uses it, the owner's too (`choice` is what the add form sent, {} from the
        core's own forms; a sign-in again of an existing account is not a new one). When it raises for a person's
        sign-in, that sign-in is removed again and the person is told; the owner's stays. `removed(provider, account,
        added_at)` for every account the core removes, a card's Disconnect included; it must not raise.

        One plugin holds these at a time, the plugin that answers the permission questions (kind "ai_account"). Removed
        when the plugin is turned off or uninstalled. Only for a bundled plugin or a plugin of an installed pack."""
        self._account_manager("hear of AI accounts")
        import ai_accounts
        ai_accounts.set_hooks(self.slug, added, removed)
        _AI_HOOK_PLUGINS.add(self.slug)
        self.on_unload(lambda: ai_accounts.clear_hooks(self.slug))

    def on_brain_deleted(self, fn: Callable) -> None:
        """Hear of a brain that was deleted (2026-12-30), for a plugin that keeps something per brain, such as who may
        open it: `fn(name)` gets the brain's folder name, the name the permission questions use, once the brain is gone,
        whether it was deleted here or on another machine of the owner. A brain made later under the same name is a new
        one, so nothing kept for the old name may carry over to it. It may run in a worker thread; an error in it is
        printed and changes nothing.

        One function per plugin, a later one replaces it. Removed when the plugin is turned off, uninstalled or loaded
        again. Only for a bundled plugin or a plugin of an installed pack."""
        self._account_manager("hear of deleted brains")
        import made_by
        made_by.on_brain_deleted(self.slug, fn)
        self.on_unload(lambda: made_by.forget_listener(self.slug))

    def notify_owner(self, title: str, text: str, path: str = "") -> dict:
        """A notice in the owner's bell (level "important"). `path` (optional) is a page of a plugin, "/ext/<slug>/"
        with an optional "#fragment" ("/ext/javis.business/#ai=openai-oauth|acc_1"): tapping the notice opens it.
        Returns the bell item. Raises ValueError for an empty text or another kind of path."""
        self._account_manager("leave notices for the owner")
        import ai_accounts
        return ai_accounts.notify_owner(title, text, path, source=self.slug)

    def accounts(self):
        """The account store (accounts.py), for the plugin that manages who else may use this Javis: `listed`, `get`,
        `create`, `rename`, `set_password`, `set_status`, `remove`, `set_temporary_password`, `must_change_password`,
        and the names `ACTIVE`, `LOCKED`, `AccountError`. Prefer `ctx.set_temporary_password` (it also takes back the
        account's invite links and logs it) and `ctx.create_invite` for a person's way in.
        Javis only keeps the accounts and signs them in; what each may do is the permission provider's answer.

        Only for a plugin that ships with Javis or came in an installed pack, for the reason given in
        `register_permission_provider`."""
        if self.source not in ("bundled", "pack"):
            raise PermissionError("only a bundled plugin or a plugin of an installed pack may manage accounts")
        import accounts
        return accounts

    def own_sub_brains(self):
        """Own Sub Brains of accounts (own_sub_brain.py, 2026-12-18), for the plugin that manages people: `create`,
        `find`, `release`, `release_account`, `owner_of`, `transfer` (2026-12-22, handing one to another account), and
        `OwnSubBrainError`. An account opens and writes its own
        Sub Brain without the permission provider being asked.

        Only for a plugin that ships with Javis or came in an installed pack, as `accounts`."""
        if self.source not in ("bundled", "pack"):
            raise PermissionError("only a bundled plugin or a plugin of an installed pack may manage Sub Brains")
        import own_sub_brain
        return _OwnSubBrainsFor(own_sub_brain, f"plugin {self.slug}")

    # ---- a channel account handed to one person (2026-12-22, channel_holder.py) ----

    def register_channel_holder(self, holder: Callable) -> None:
        """Tell the core who a channel account is handed to: `holder(channel_account) -> account id or ""`, with the
        inbox's id "<channel>:<external account id>". The core then rings that person's bell too for notices about the
        channel's customers (a bot escalating, a message outside its hours). Counted only while this plugin is the
        permission provider and declared the kind "channel_account"; an account that is closed, or that no longer
        sees the channel's chats (access.inbox_level), gets nothing. Must be quick and never block. One holder at a
        time; removed when the plugin is turned off or uninstalled. Only for a bundled plugin or a plugin of an
        installed pack."""
        self._account_manager("say who holds a channel")
        import channel_holder
        channel_holder.register(self.slug, holder)
        self.on_unload(lambda: channel_holder.unregister(self.slug))

    def channel_accounts(self) -> list:
        """Every channel account the core has, with its name: [{"id": "<channel>:<external account id>", "name",
        "channel"}] (bot accounts, personal Zalo accounts, then any account the customer inbox has chats of). Only for
        a bundled plugin or a plugin of an installed pack."""
        self._account_manager("list channel accounts")
        import channel_holder
        return channel_holder.names()

    # ---- what an account owns, and handing it over when it is locked or leaves (2026-12-22, handover.py) ----

    def owned_items(self, account_id: str) -> dict:
        """What an account owns: {"agents": [{"brain", "slug"}], "workflows": [...], "loops": [{"brain", "path", "id",
        "title", "enabled"}], "reminders": [{"brain", "path", "id", "title", "status"}], "tasks": [{"id", "title",
        "status", "brain", "path"}], "unsupported": ["inbox_chats"], "errors": {kind: text}}. Damaged stores land in
        `errors`. Raises handover.HandoverError (`code` unknown_account). Blocking: call it from a thread. Only for a
        bundled plugin or a plugin of an installed pack."""
        self._account_manager("list what an account owns")
        import handover
        return handover.owned(account_id)

    def hand_over(self, account_id: str, to: str = "", kinds=None) -> dict:
        """Hand what an account owns to `to` ("" for the owner, or another account): `kinds` is a list from
        handover.KINDS ("agents", "workflows", "loops", "reminders", "tasks"), None for all. Loops are switched off and
        reminders paused for the receiver to read first; queued jobs handed to the owner are blocked until the owner
        reads them. Returns {"from", "to", "moved": {kind: [...]}, "errors": {kind: text}, "unsupported", "at"}; one
        `handover` security log line. Raises handover.HandoverError (`code` unknown_account, bad_receiver, bad_kind).
        Its own Sub Brain moves with `ctx.own_sub_brains().transfer(folder, to)`. Blocking: call it from a thread. Only
        for a bundled plugin or a plugin of an installed pack."""
        self._account_manager("hand over what an account owns")
        import handover
        return handover.hand_over(account_id, to, kinds, by=f"plugin {self.slug}")

    # ---- a channel account handed to one person (2026-12-22, channel_holder.py) ----

    def register_channel_holder(self, holder: Callable) -> None:
        """Tell the core who a channel account is handed to: `holder(channel_account) -> account id or ""`, with the
        inbox's id "<channel>:<external account id>". The core then rings that person's bell too for notices about the
        channel's customers (a bot escalating, a message outside its hours). Counted only while this plugin is the
        permission provider and declared the kind "channel_account"; an account that is closed, or that no longer
        sees the channel's chats (access.inbox_level), gets nothing. Must be quick and never block. One holder at a
        time; removed when the plugin is turned off or uninstalled. Only for a bundled plugin or a plugin of an
        installed pack."""
        self._account_manager("say who holds a channel")
        import channel_holder
        channel_holder.register(self.slug, holder)
        self.on_unload(lambda: channel_holder.unregister(self.slug))

    def register_page_slot(self, slot: str, script: str, people: bool = False) -> None:
        """Draw a part of a core page: the page loads `script` (a .js file under this plugin's own /ext/<slug>/) once
        and the script registers its drawing function with `window.JavisPageSlots.register(slot, fn)`, called as
        `fn(element, data)`. Slots: "chatbot.channel_account" (one nick or Page on the Chatbot page's Channels tab,
        data {channel_account, name, channel}), "team.settings" (the settings of one team on the Team page, data
        {team_id, name, everywhere, may, owner}). `people` True: drawn for accounts other than the owner too, on the
        pages they have; the script then asks the plugin's own routes, which check who is asking. Removed when the
        plugin is turned off. Only for a bundled plugin or a plugin of an installed pack."""
        self._account_manager("draw on a core page")
        import page_slots
        page_slots.register(self.slug, slot, script, people=people)
        self.on_unload(lambda: page_slots.unregister(self.slug))

    # ---- the Team page's teams and the people in them (2026-12-31, team_links.py) ----

    def teams(self):
        """The teams of the Team page, for a plugin that keeps the people of them: a `team_links.Teams` with
        `listed()`, `get(team_id)`, `ensure(key, name, brain="", everywhere=False)`, `set_people(team_id, {account id:
        joined at}, told)` and `bring(team_id, messages, marks, muted)`. Every call blocks (use a thread) and raises
        `team_links.NotReady` while Javis is still starting. Only for a bundled plugin or a plugin of an installed
        pack."""
        self._account_manager("keep the people of teams")
        import team_links
        return team_links.Teams(self.slug)

    def register_team_people(self, handler: Any) -> None:
        """Keep who is in each team of the Team page (team_links.py says what `handler` answers: `change(actor, team_id,
        user_id, op)`, and the optional `addable`, `removable`, `changed`, `deleting`). It counts only while this plugin
        is the permission provider and declared the kind "team", whose question says what each person may do in a team
        (access.team_rights); from then on the Team page has people in it. One holder at a time; removed when the plugin
        is turned off or uninstalled. Only for a bundled plugin or a plugin of an installed pack."""
        self._account_manager("keep the people of teams")
        import team_links
        team_links.register(self.slug, handler)
        self.on_unload(lambda: team_links.unregister(self.slug))

    def register_brand(self, folder: str, active: Callable, star: Optional[dict] = None,
                       own: Optional[dict] = None) -> None:
        """Show this pack's own logo and icons in place of Javis's default star while `active()` is true (brand_look.py).
        `folder` is a folder of this plugin with pictures named like the default files they stand in for: "logo.svg",
        "tab-icon.png", "icon-192.png", "icon-512.png", "icon-maskable-192.png", "icon-maskable-512.png", any subset, up
        to 512 KB each. `star` gives the default mascot its colours: {"sun": ["#body", "#ring"], "moon": [...]} (light
        and dark theme). A logo the owner uploaded, the mascot's own picture and a mascot the owner changed always win.
        `active` is asked on every page load: quick, never blocking; an error counts as no. Removed when the plugin is
        turned off. Raises ValueError for a wrong folder, file or colour. Only for a bundled plugin or a plugin of an
        installed pack.

        With `own` the pictures are the company's logo, uploaded by the owner in the plugin: `folder` is then a folder of
        `data_dir` holding all six, the logo as "logo.png" (any shape), and `own` names the page where it is changed, in
        words that follow "Đổi ở" and "Change it on": {"vi": "trang Nhân viên", "en": "the Staff page"}. It outranks the
        logo of the Settings page too. Call again after every change, or without `own` to go back to the plugin's look."""
        self._account_manager("bring its own logo")
        import brand_look
        brand_look.register(self.slug, self.data_dir if own is not None else self.dir, folder, active, star, own)
        if not self._brand:
            self._brand = True
            self.on_unload(lambda: brand_look.unregister(self.slug))

    def channel_accounts(self) -> list:
        """Every channel account the core has, with its name: [{"id": "<channel>:<external account id>", "name",
        "channel"}] (bot accounts, personal Zalo accounts, then any account the customer inbox has chats of). Only for
        a bundled plugin or a plugin of an installed pack."""
        self._account_manager("list channel accounts")
        import channel_holder
        return channel_holder.names()

    # ---- an account's way in (2026-12-20, Javis Business v4; invites.py) ----
    # The core owns the security-sensitive part: the token, its hash, expiry and one use, the temporary-password hold.
    # The plugin decides who may ask for these (the owner now, managers and Admins later) before it calls them.

    def _account_manager(self, what: str):
        if self.source not in ("bundled", "pack"):
            raise PermissionError(f"only a bundled plugin or a plugin of an installed pack may {what}")

    def create_invite(self, account_id: str, reset: bool = False, deliver: Optional[str] = None) -> dict:
        """A one-time link for an account to set its own password: {"url_path": "/invite#<token>", "expires": epoch
        seconds, "reset": bool}. Show the link once and do not store it: the token is in `url_path` only, in its
        fragment, so browsers never send it to the server (prefix it with the address people open Javis at). Valid 7
        days.

        Without `reset` the account must have no password yet (one made with `ctx.accounts().create(id, name)`). With
        `reset=True` the account's password and sessions end now, and the link sets a new one. A newer link replaces
        the account's earlier one. Raises invites.InviteError (`code`: unknown, locked, has_password,
        owner_has_no_password). Only for a bundled plugin or a plugin of an installed pack.

        `deliver="linked_chat"` (C11): the core sends the full link to the account's own linked Telegram or Zalo chat
        (`linked_chats`) and the plugin never sees it. Sent: {"delivered": "telegram" | "zalo", "expires", "reset"},
        no `url_path`. Not sent: {"delivered": "", "reason": "no_linked_chat" | "no_public_address" | "send_failed"}
        and nothing changed (no link made, the password of a reset kept, the earlier link still working); the link is
        never handed back instead. With a reset the password and sessions end only once the link was sent.

        With `deliver` this call BLOCKS on the network (up to 15 seconds per chat it tries). From a sync HTTP route
        handler that is fine (it runs in a worker thread). From async code, and from a tool handler (sync tool handlers
        run on the event loop), call it as `await asyncio.to_thread(ctx.create_invite, id, reset, "linked_chat")`."""
        self._account_manager("make invite links")
        if deliver not in (None, "", "linked_chat"):
            raise ValueError("deliver must be None or 'linked_chat'")
        if deliver:
            import invite_delivery
            return invite_delivery.deliver(account_id, reset=bool(reset), source=f"plugin:{self.slug}")
        import invites
        return invites.create(account_id, reset=bool(reset), source=f"plugin:{self.slug}")

    def linked_chats(self, account_id: str) -> list:
        """The channels `create_invite(..., deliver="linked_chat")` would send to for this account, best first:
        [{"channel": "telegram" | "zalo", "label"}]. Only the account's own private chats with the owner's bots that
        still speak for it (not on the owner's list, the channel still allowed for the account, the bot switched on).
        No chat ids or names. Empty when there is none."""
        self._account_manager("read linked chats")
        import invite_delivery
        return invite_delivery.linked_chats(account_id)

    def notify_account(self, account_id: str, title: str, text: str, level: str = "info") -> dict:
        """A notice in one account's own bell, never the owner's: `title` and `text` already in that person's
        language, `level` "info", "important" or "urgent". Returns the bell item. Raises ValueError for the owner, an
        unknown account, another level or an empty text."""
        self._account_manager("leave notices for accounts")
        import invite_delivery
        return invite_delivery.notify_account(account_id, title, text, level=level, source=self.slug)

    def revoke_invites(self, account_id: str) -> int:
        """Take back every invite link of an account. Returns how many there were."""
        self._account_manager("take back invite links")
        import invites
        return invites.revoke(account_id, source=f"plugin:{self.slug}")

    def invite_status(self, account_id: str):
        """The account's live invite link without its token, {"created", "expires", "reset"}, or None."""
        self._account_manager("read invite links")
        import invites
        return invites.pending(account_id)

    def set_temporary_password(self, account_id: str, password: str) -> dict:
        """Give an account a one-time password (at least 8 characters). Its sessions end; at its next sign-in it can do
        nothing but set its own password (`must_change_password` in `ctx.accounts().get(id)` until then). Its invite
        links stop working. Returns the account as `ctx.accounts().get` does. Raises accounts.AccountError."""
        self._account_manager("set temporary passwords")
        import accounts
        import invites
        out = accounts.set_temporary_password(account_id, password)
        invites.revoke(out["id"], why="a temporary password was set", source=f"plugin:{self.slug}")
        try:
            import security_log
            security_log.record("temporary_password_set", user=out["id"], source=f"plugin:{self.slug}")
        except Exception as e:  # noqa: BLE001 - a log line never undoes the change
            print(f"[plugins] temporary password log: {type(e).__name__}: {e}", file=sys.stderr)
        return out

    def register_well_known(self, name: str, handler: Callable) -> None:
        """Phục vụ `GET /.well-known/<name>` và `/.well-known/<name>/<phần sau>` (ví dụ metadata
        OAuth, vốn BẮT BUỘC nằm ở gốc tên miền). Công khai và không cookie. Hai plugin cùng xin
        một tên thì plugin nạp trước giữ tên đó."""
        ten = str(name or "").strip("/")
        if not _WELL_KNOWN_RE.match(ten):
            raise ValueError(f"tên well-known không hợp lệ: {name!r}")
        self._well_known[ten] = handler


class LoadedPlugin:
    __slots__ = ("slug", "source", "name", "description", "min_mode", "tools", "hooks", "ctx",
                 "http", "well_known", "page", "menu", "strings")

    def __init__(self, ctx: PluginContext, manifest: dict):
        self.slug = ctx.slug
        self.source = ctx.source
        self.name = manifest.get("name") or ctx.slug
        # Giữ lại mô tả của manifest để hub có cái mà GIỚI THIỆU plugin này trong thực đơn
        # tool lười. Xem `plugin_tools` bên dưới về lý do nó quan trọng.
        self.description = str(manifest.get("description") or "").strip()
        self.tools = ctx._tools
        self.hooks = ctx._hooks
        self.ctx = ctx
        self.http = ctx._http
        self.well_known = ctx._well_known
        self.page = _trang_cua(manifest)
        # E2 (2026-12-17): its one item in the dashboard menu and its strings (plugin_menu.py). A wrong `menu` only
        # loses the item, never the plugin.
        self.menu, why = plugin_menu.menu_of(manifest)
        if why:
            print(f"[plugins] '{ctx.slug}' menu left out: {why}", file=sys.stderr)
        # 2026-12-21 (locked_slots.py): only a bundled plugin or a plugin of an installed pack may unlock a locked menu
        # item, the same gate as the other privileged ctx calls. Any other plugin keeps its item, not the unlock.
        if self.menu and self.menu.get("unlocks") and ctx.source not in ("bundled", "pack"):
            print(f"[plugins] '{ctx.slug}' menu.unlocks ignored: only a bundled or pack plugin may unlock",
                  file=sys.stderr)
            self.menu = {k: v for k, v in self.menu.items() if k != "unlocks"}
        try:
            import lang_registry
            languages = lang_registry.ma_list()
        except Exception:  # noqa: BLE001
            languages = ()
        self.strings = plugin_menu.strings_of(manifest, languages)


# ============================================================
# Load (CHẠY code plugin) - có cache theo signature
# ============================================================
def _key(vault_root: Optional[str], scope_vault: bool = True) -> str:
    return f"{vault_root or ''}|{scope_vault}"


def _signature(vault_root: Optional[str], scope_vault: bool = True) -> tuple:
    """Chữ ký để biết khi nào phải nạp lại: mtime state + mtime entry/manifest mọi plugin + env flag.

    2026-11-13: computing it walks every plugin folder (bundled, packs, user, vault) and stats four files per
    plugin, a few hundred disk calls with a dozen packs installed, and `_load_all` asks for it on every tool list,
    every tool call that has hooks and every bot turn. On the event loop it now comes from memory (kept.py);
    `invalidate()` drops it, so a plugin changed through Javis is seen at once."""
    return _SIGS.get((vault_root, bool(scope_vault)))


def _signature_now(vault_root: Optional[str], scope_vault: bool = True) -> tuple:
    sig: List[Any] = [_env_user_enabled()]
    try:
        sig.append(_STATE_PATH.stat().st_mtime)
    except OSError:
        sig.append(0)
    try:
        import packs
        sig.append(packs.signature())      # gói bật/tắt, cài/gỡ -> nạp lại
    except Exception:
        sig.append(None)
    for source, pdir in _iter_plugin_dirs(vault_root if scope_vault else None):
        for fn in ("plugin.yaml", "plugin.yml", "plugin.py", "__init__.py"):
            p = pdir / fn
            try:
                st = p.stat()
                # Thêm SIZE bên cạnh mtime: ghi đè một tệp mà giữ nguyên mtime là chuyện làm
                # được, và chỉ so mtime thì bản mới cưỡi lên cache. Không phải chốt tuyệt đối
                # (đổi nội dung giữ nguyên cả hai vẫn lọt) - chốt thật là chữ ký mã đối chiếu
                # lúc NẠP, xem `_digest_thu_muc`.
                sig.append((source, pdir.name, fn, st.st_mtime, st.st_size))
            except OSError:
                pass
    return tuple(sig)


_SIGS = kept.Keyed(lambda a: _signature_now(a[0], a[1]), name="plugins signature")


def shared_signature() -> tuple:
    """Signature of the plugin sources every brain shares (bundled, packs, global user plugins, plugins.json).
    Stat calls only; ops_index_watch takes it once per sweep instead of once per brain."""
    return _signature(None, scope_vault=False)


def _import_entry(slug: str, source: str, entry: Path):
    """Nạp entry file thành module riêng. Chèn tạm dir vào sys.path để import phụ (nếu có)."""
    mod_name = f"javis_plugin_{source}_{re.sub(r'[^a-z0-9_]', '_', slug.lower())}"
    spec = importlib.util.spec_from_file_location(mod_name, str(entry))
    if not spec or not spec.loader:
        raise ImportError(f"không tạo được spec cho {entry}")
    # Cho module tự tìm được anh em của nó mà KHÔNG chọc sys.path. Cách cũ chèn thư mục
    # plugin vào đầu sys.path suốt lúc chạy thân module, nên một plugin chứa `config.py` hay
    # `mcp_hub.py` sẽ CHE module thật của server cho mọi import nó thực hiện - và cache
    # sys.modules giữ lại thứ nó đã import nhầm. `submodule_search_locations` cho đúng khả
    # năng import anh em mà không đụng đường tìm kiếm toàn cục.
    spec.submodule_search_locations = [str(entry.parent)]
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(mod_name, None)   # nạp hỏng thì đừng để lại xác trong sys.modules
        raise
    return module


def _digest_thu_muc(thu_muc: Path) -> str:
    """SHA256 của mọi tệp .py trong thư mục, theo thứ tự đường dẫn. Rỗng nếu không có tệp nào.

    Phải khớp từng bit với `pack_install._digest_ma`, vì hai hàm này đối chiếu với nhau: một
    cái ghi lúc CÀI, một cái tính lại lúc NẠP."""
    import hashlib
    h = hashlib.sha256()
    co = False
    for f in sorted(thu_muc.rglob("*.py")):
        try:
            h.update(str(f.relative_to(thu_muc)).replace("\\", "/").encode("utf-8"))
            h.update(f.read_bytes())
            co = True
        except OSError:
            continue
    return h.hexdigest() if co else ""


def _pack_cua(pdir: Path) -> str:
    """Gói nào sở hữu thư mục plugin này. Rỗng nếu không phải plugin của gói."""
    for slug, d, pid in _pack_plugin_dirs():
        if d == pdir:
            return pid
    return ""


def _pack_duoc_nap(pdir: Path) -> Tuple[bool, str]:
    """Plugin của GÓI có được chạy mã không. Trả (được, lý do nếu không).

    Hai điều kiện, và cả hai đều nói về CÙNG một thứ: có người đã xem rồi bấm đồng ý.

    1. Gói phải có hàng trong sổ cài đặt, tức đã đi qua trình cài. Gói thả tay vào thư mục
       không có hàng nào, nên mã của nó không tự chạy.
    2. Chữ ký mã tính lại từ đĩa phải khớp cái ghi lúc cài. Kiểm ở đây chứ không chỉ ở trình
       cài, vì ai ghi được `plugin.py` thì cũng ghi được `packs.json` - một chốt chỉ nằm ở
       trình cài thì chỉ gác được trình cài, không gác được lần nạp sau.

    Cổng `JAVIS_ENABLE_USER_PLUGINS` KHÔNG áp ở đây, có chủ ý. Cổng đó bịt lỗ "thư mục ghi
    được nên mã chạy mà không ai bấm gì" - đúng với `<brain>/plugins/` vì model ghi được vào
    vault. Trình cài phá bỏ đúng điều kiện đó: có người bấm, có màn hình liệt kê từng tệp .py,
    và có chữ ký ghi lại để đối chiếu. Cùng loại bảo đảm, chỉ theo TỪNG gói thay vì bật tắt
    tất cả. Xem docs/dev/2026-09-tang-goi-mo-rong-spec.md."""
    pid = _pack_cua(pdir)
    if not pid:
        return False, "không xác định được gói sở hữu"
    try:
        import packs
    except Exception as e:
        return False, f"không đọc được sổ gói: {e}"
    thuc = _digest_thu_muc(pdir.parent.parent)   # digest tính trên CẢ gói, như lúc cài
    if not thuc:
        return True, ""                          # gói không có mã thì không có gì để gác
    if not packs.da_dong_y_ma(pid):
        return False, ("gói này chưa đi qua trình cài nên mã của nó không tự chạy - "
                       "cài lại ở Kho cài đặt để xác nhận")
    ghi = packs.digest_ma(pid)
    if ghi and ghi != thuc:
        return False, ("mã trong gói đã đổi so với lúc bạn đồng ý cài - "
                       "cài lại ở Kho cài đặt để xem và xác nhận lại")
    packs.drop_bytecode(pid)
    return True, ""


def _load_all(vault_root: Optional[str], scope_vault: bool = True) -> dict:
    """Nạp (hoặc lấy cache) mọi plugin effective-enabled cho vault_root này.

    scope_vault=False: KHÔNG duyệt thư mục plugin riêng-của-vault (chỉ bundled + user/global),
    nhưng PluginContext của mọi plugin nạp được vẫn nhận đúng vault_root thật - đây là chỗ
    tách hai nghĩa của tham số vault_root cũ (xem plugin_tools)."""
    k = _key(vault_root, scope_vault)
    sig = _signature(vault_root, scope_vault)
    with _locked():
        ent = _cache.get(k)
        if ent and ent.get("sig") == sig:
            return ent
        plugins: List[LoadedPlugin] = []
        hooks: Dict[str, List[Callable]] = {}
        errors: Dict[str, str] = {}
        env_ok = _env_user_enabled()
        dirs_vault_root = vault_root if scope_vault else None
        shadowed = set()     # slugs whose folder here is a user or brain plugin, over any bundled or pack one
        for source, pdir in _iter_plugin_dirs(dirs_vault_root):
            slug = pdir.name
            if source in ("user", "vault"):
                shadowed.add(slug)
            manifest, merr = _read_manifest(pdir)
            if merr:
                errors[slug] = merr
                continue
            if not _effective_enabled(source, slug, manifest):
                continue
            if source in ("user", "vault"):
                if not env_ok:
                    continue   # opted out on this machine: JAVIS_ENABLE_USER_PLUGINS=false
                if not valid_slug(slug):
                    errors[slug] = "slug không hợp lệ"
                    continue
            if source == "pack":
                if not valid_slug(slug):
                    errors[slug] = "slug không hợp lệ"
                    continue
                duoc, vi_sao = _pack_duoc_nap(pdir)
                if not duoc:
                    errors[slug] = vi_sao
                    continue
            entry = _entry_file(pdir)
            if not entry:
                errors[slug] = "thiếu plugin.py"
                continue
            if not plugin_api.supports(manifest):
                # Built for a plugin API this Javis does not offer: running it would fail somewhere inside.
                need = plugin_api.required_api(manifest)
                if need > plugin_api.VERSION:
                    errors[slug] = localefmt.chu(
                        f"cần Javis mới hơn (plugin API {need}, bản này có {plugin_api.VERSION}). Hãy cập nhật Javis.",
                        f"needs a newer Javis (plugin API {need}, this one offers {plugin_api.VERSION}). "
                        "Update Javis.")
                else:
                    errors[slug] = localefmt.chu(
                        f"viết cho plugin API {need}, bản Javis này chỉ còn {plugin_api.OLDEST}-{plugin_api.VERSION}. "
                        "Hãy cập nhật plugin.",
                        f"built for plugin API {need}, this Javis offers {plugin_api.OLDEST}-{plugin_api.VERSION} "
                        "only. Update the plugin.")
                continue
            try:
                ctx = PluginContext(slug, source, pdir, vault_root)
                module = _import_entry(slug, source, entry)
                reg = getattr(module, "register", None)
                if not callable(reg):
                    raise AttributeError("thiếu hàm register(ctx)")
                reg(ctx)
                lp = LoadedPlugin(ctx, manifest)
                plugins.append(lp)
                for evt, cbs in ctx._hooks.items():
                    hooks.setdefault(evt, []).extend(cbs)
            except Exception as e:
                errors[slug] = f"{type(e).__name__}: {e}"
                print(f"[plugins] nạp '{slug}' lỗi: {e}", file=sys.stderr)
        ent = {"sig": sig, "plugins": plugins, "hooks": hooks, "errors": errors}
        _cache[k] = ent
        if dirs_vault_root is None:
            _settle_provider(plugins, shadowed)
            _settle_share_sources(plugins, shadowed)
            _settle_ai_hooks(plugins, shadowed)
            _settle_brain_listeners(plugins, shadowed)
        return ent


def _settle_provider(plugins: List["LoadedPlugin"], shadowed: set) -> None:
    """Empty the permission provider slot when the plugin holding it was not loaded this time.

    Run after a fresh load of the plugins every brain shares (bundled, packs, global user plugins), never after a
    brain's own load: a folder inside one brain may hide a plugin there and must not decide for the whole install.
    Not loaded there means the plugin was turned off, removed, refused (a changed digest, a too-new
    `requires_api`) or its `register` failed. Its `on_unload` never ran on those paths, and a provider left behind
    would keep answering for a pack the owner switched off. A slug hidden by a global user plugin folder is left as
    it is, so a written folder cannot empty the slot; so is a provider installed straight through
    `access.set_provider`, not by a plugin. Called under `_lock`, right after the load."""
    try:
        import access
        holder = access.provider_name()
        if holder in _PROVIDER_PLUGINS and holder not in shadowed and not any(lp.slug == holder for lp in plugins):
            access.clear_provider(holder)
            print(f"[plugins] '{holder}' is no longer loaded; its permission provider was removed", file=sys.stderr)
    except Exception as e:  # noqa: BLE001
        print(f"[plugins] cannot settle the permission provider: {type(e).__name__}: {e}", file=sys.stderr)


def _settle_ai_hooks(plugins: List["LoadedPlugin"], shadowed: set) -> None:
    """Drop the AI account hooks of a plugin that was not loaded this time, for the reasons `_settle_provider` gives."""
    try:
        import ai_accounts
        holder = ai_accounts.hooks_slug()
        if holder in _AI_HOOK_PLUGINS and holder not in shadowed and not any(lp.slug == holder for lp in plugins):
            ai_accounts.clear_hooks(holder)
            print(f"[plugins] '{holder}' is no longer loaded; its AI account hooks were removed", file=sys.stderr)
    except Exception as e:  # noqa: BLE001
        print(f"[plugins] cannot settle AI account hooks: {type(e).__name__}: {e}", file=sys.stderr)


def _settle_brain_listeners(plugins: List["LoadedPlugin"], shadowed: set) -> None:
    """Drop `ctx.on_brain_deleted` of a plugin that was not loaded this time, for the reasons `_settle_provider` gives."""
    try:
        import made_by
        for slug in made_by.keep_listeners({lp.slug for lp in plugins} | set(shadowed)):
            print(f"[plugins] '{slug}' is no longer loaded; it no longer hears of deleted brains", file=sys.stderr)
    except Exception as e:  # noqa: BLE001
        print(f"[plugins] cannot settle who hears of deleted brains: {type(e).__name__}: {e}", file=sys.stderr)


def _settle_share_sources(plugins: List["LoadedPlugin"], shadowed: set) -> None:
    """Drop the share source of a plugin that was not loaded this time, for the reasons `_settle_provider` gives."""
    try:
        import share_sources
        gone = share_sources.keep_only([lp.slug for lp in plugins], keep=shadowed)
        for slug in gone:
            print(f"[plugins] '{slug}' is no longer loaded; its shared items left the Sharing page", file=sys.stderr)
    except Exception as e:  # noqa: BLE001
        print(f"[plugins] cannot settle share sources: {type(e).__name__}: {e}", file=sys.stderr)


def ensure_shared_loaded() -> None:
    """Load the plugins every brain shares, if they are not loaded yet or changed since. access.py asks for this
    before it reads an empty provider slot as "no provider": plugins load lazily (first hub discovery, first /ext
    request, first chat turn), and until then the slot is empty even with a provider installed.

    On a thread that already holds the plugin lock (a plugin's `register` or `on_unload` asking a question) it does
    nothing: the slot is read as it is."""
    if getattr(_holding, "on", False):
        return
    _load_all(None, scope_vault=False)


# ============================================================
# Đường HTTP của plugin (0.64.26) - lõi tra ở đây, main.py chỉ chuyển request
# ============================================================
def _trang_cua(manifest: dict) -> Optional[str]:
    """Đường tương đối của trang riêng plugin khai trong `plugin.yaml` (`page: ""` là gốc), hoặc
    None nếu không khai. Thẻ trên trang Plugin dùng nó để hiện nút "Mở trang"."""
    if "page" not in (manifest or {}):
        return None
    v = str(manifest.get("page") or "").strip("/")
    if v and (not _HTTP_PATH_RE.match(v) or any(p in (".", "..") for p in v.split("/"))):
        return None
    return v


def _plugin_http() -> List["LoadedPlugin"]:
    """Plugin đang nạp được mở đường HTTP. MỘT bản nạp cố định, không theo brain: cùng một
    đường mà mỗi brain một bản plugin thì trạng thái trong RAM của plugin (yêu cầu đang chờ,
    mã một lần) sẽ nằm ở bản này còn request tới bản kia."""
    ent = _load_all(None, scope_vault=False)
    return [lp for lp in ent["plugins"] if lp.source in _HTTP_NGUON]


def shared_plugins() -> Dict[str, "LoadedPlugin"]:
    """{slug: LoadedPlugin} of the plugins every brain shares, as loaded now (pack_details.py reads what the plugins of
    one pack registered)."""
    return {lp.slug: lp for lp in _load_all(None, scope_vault=False)["plugins"]}


def share_strings(slugs) -> dict:
    """{language: {"plugin.<slug>.<key>": text}} of the loaded plugins named in `slugs`, for the labels of their share
    kinds (share_sources.py). A plugin with no menu page has no other way to put its words in the dashboard."""
    want = {str(x) for x in (slugs or ())}
    out: dict = {}
    for lp in _load_all(None, scope_vault=False)["plugins"]:
        if lp.slug not in want:
            continue
        for lang, table in (getattr(lp, "strings", None) or {}).items():
            out.setdefault(lang, {}).update({plugin_menu.STRING_PREFIX + lp.slug + "." + k: v for k, v in table.items()})
    return out


def ui_menu() -> List[dict]:
    """The dashboard menu items of the loaded plugins that may serve pages (plugin_menu.item), one per plugin at most,
    ordered by slug. Who may see each one is the caller's question (main.py, GET /ui/plugin-menu)."""
    out = []
    for lp in _plugin_http():
        try:
            it = plugin_menu.item(lp.slug, lp.menu, lp.strings, lp.http)
        except Exception as e:  # noqa: BLE001 - one plugin's item never hides the others
            print(f"[plugins] '{lp.slug}' menu item: {type(e).__name__}: {e}", file=sys.stderr)
            it = None
        if it:
            out.append(it)
    return sorted(out, key=lambda x: x["slug"])


def tim_http(slug: str, duong: str, method: str = ""):
    """(plugin, route) phục vụ `/ext/<slug>/<duong>`, hoặc None.
    `method` rỗng = khớp theo đường thôi (hàng rào cần biết đường có tồn tại, chưa cần method)."""
    duong = str(duong or "").strip("/")
    for lp in _plugin_http():
        if lp.slug != slug:
            continue
        for r in lp.http:
            if r["path"] == duong and (not method or method.upper() in r["methods"]):
                return lp, r
    # 0.440.0: plugin đổi tên theo gói (gói khai `replaces`): địa chỉ cũ đã dán ra ngoài vẫn tới
    # plugin mới. Chỉ một bước, và chỉ khi slug cũ không còn plugin nào giữ.
    try:
        import packs
        moi = packs.plugin_alias(slug)
    except Exception:
        moi = ""
    if moi and moi != slug and not any(lp.slug == slug for lp in _plugin_http()):
        for lp in _plugin_http():
            if lp.slug != moi:
                continue
            for r in lp.http:
                if r["path"] == duong and (not method or method.upper() in r["methods"]):
                    return lp, r
    return None


def find_webhook_handler(vault_root: Optional[str], slug: str, name: str) -> Optional[dict]:
    """The webhook handler `name` of the ENABLED plugin `slug` visible to this brain (its own vault plugins, plus
    bundled, pack and global ones), as {"handler", "ctx", "min_mode"}; None if absent or off. Another brain's vault
    plugin is never found here."""
    ent = _load_all(vault_root)
    for lp in ent["plugins"]:
        if lp.slug == slug:
            h = getattr(lp.ctx, "_webhook_handlers", {}).get(name)
            if h:
                return {"handler": h["handler"], "ctx": lp.ctx, "min_mode": h["min_mode"], "schema": h.get("schema"),
                        "ai": h.get("ai", False), "idempotent": h.get("idempotent", True)}
    return None


def webhook_handlers(vault_root: Optional[str] = None) -> List[dict]:
    """Handlers a webhook of this brain can choose (for the dashboard)."""
    out = []
    for lp in _load_all(vault_root)["plugins"]:
        for n, h in getattr(lp.ctx, "_webhook_handlers", {}).items():
            out.append({"plugin": lp.slug, "handler": n, "label": lp.name, "min_mode": h["min_mode"],
                        "description": h["description"], "ai": h.get("ai", False),
                        "schema": h.get("schema") or {}})
    return out


def tim_well_known(ten: str):
    """(plugin, handler) phục vụ `/.well-known/<ten>`, hoặc None. Plugin nạp trước giữ tên."""
    for lp in _plugin_http():
        h = lp.well_known.get(ten)
        if h:
            return lp, h
    return None


def _tach_ext(path: str):
    """'/ext/<slug>/<phần sau>' -> (slug, phần sau), hoặc None."""
    if not path.startswith("/ext/"):
        return None
    con = path[len("/ext/"):]
    slug, _, sau = con.partition("/")
    return (slug, sau) if valid_slug(slug) else None


def _ten_well_known(path: str) -> str:
    if not path.startswith("/.well-known/"):
        return ""
    return path[len("/.well-known/"):].split("/", 1)[0]


def http_cong_khai(path: str, method: str) -> bool:
    """Hàng rào đăng nhập hỏi: đường này của plugin có được vào KHÔNG cần đăng nhập không.
    Xét theo CẶP (đường, method): một plugin có thể để GET công khai mà POST cùng đường thì không."""
    try:
        ten = _ten_well_known(path)
        if ten:
            return method.upper() == "GET" and tim_well_known(ten) is not None
        t = _tach_ext(path)
        if not t:
            return False
        tr = tim_http(t[0], t[1], method or "?")
        return bool(tr and tr[1]["public"])
    except Exception:
        return False


def http_khong_cookie(path: str, method: str) -> bool:
    """Hàng rào CSRF hỏi: đường này có được miễn không. Chỉ đường KHÔNG dùng cookie (lõi gỡ
    cookie trước khi giao cho plugin), nên miễn CSRF không cho ai mượn được phiên của chủ."""
    try:
        ten = _ten_well_known(path)
        if ten:
            return method.upper() == "GET" and tim_well_known(ten) is not None
        t = _tach_ext(path)
        if not t:
            return False
        tr = tim_http(t[0], t[1], method or "?")
        return bool(tr and tr[1]["no_cookie"])
    except Exception:
        return False


def invalidate() -> None:
    """Xoá cache load - gọi sau khi bật/tắt/sửa plugin.

    Dọn luôn cache đọc file. Về lý thuyết thừa (ghi file làm mtime đổi nên cache tự hết hạn),
    nhưng mtime trên vài hệ tệp chỉ chính xác tới giây, mà bật rồi tắt liền nhau trong cùng
    một giây lại đúng là thao tác user hay làm nhất trên trang Plugin.
    """
    with _locked():
        _cache.clear()
    _SIGS.drop()
    _STATE_CACHE["sig"] = None
    _STATE_CACHE["data"] = None
    _MANIFEST_CACHE.clear()


# ============================================================
# Tool specs cho mcp_hub (build tươi mỗi discover_all theo mode)
# ============================================================
def _min_mode_ok(min_mode: str, mode: str) -> bool:
    eff = mcp_catalog.effective_perm("full", mode)   # readonly | safe | full (đã cap theo mode)
    rank = mcp_catalog.PERM_RANK
    return rank.get(eff, 2) >= rank.get(min_mode, 0)


def _strongest(*modes: str) -> str:
    """The strongest of the given levels (readonly < safe < full)."""
    rank = mcp_catalog.PERM_RANK
    return max((m for m in modes if m in VALID_MIN_MODE), key=lambda m: rank.get(m, 0), default="readonly")


def _required_mode(tool: dict, args) -> str:
    """Level one call of this tool needs. Plain tools: `min_mode`. A tool with `op_modes`: the op's
    level (never below `min_mode`); an op it does not list needs the strongest level it declares."""
    min_mode = tool.get("min_mode") or "readonly"
    ops = tool.get("op_modes") or {}
    if not ops:
        return min_mode
    op = str((args or {}).get(tool.get("op_key") or "op") or "").strip().lower()
    if op in ops:
        return _strongest(min_mode, ops[op])
    return _strongest(min_mode, *ops.values())


async def _maybe_await(v):
    if inspect.isawaitable(v):
        return await v
    return v


# Tools that queue work which runs LATER, and the argument holding that work's level (security fix, 2026-11-05 audit).
# Both are `safe`, so an "auto" run (a customer bot, a loop reading untrusted text) could call them, and the work they
# queued ran at Full access by default: shell, every connection. The level a run hands on is now capped at its own.
_JOB_LEVEL_ARG = {"javis_schedule": "muc_quyen", "javis_task": "mode"}
_JOB_LEVEL_RANK = {"suggest": 0, "auto": 1, "full": 2}


# Tools through which a turn leaves work for LATER (security fix, 2026-11-10).
_QUEUE_TOOLS = frozenset({"javis_schedule", "javis_task", "javis_job"})


def _chatbot_turn() -> bool:
    """True when the turn being served belongs to a dedicated chatbot, i.e. somebody who is not the owner is steering
    the model. The host stamps `bot_id` on the turn (main.py), the model never does."""
    try:
        import turn_context
        return bool(str((turn_context.current() or {}).get("bot_id") or "").strip())
    except Exception:  # noqa: BLE001
        return False


# With one of these set, `notify_only` no longer means "only says its text": a script of the owner's runs, or the text
# goes into the owner's private chat with an assistant.
_NOT_A_PLAIN_REMINDER = ("script", "notify_agent")
_PLAIN_REMINDER_ARGS = ("op", "name", "prompt", "schedule", "notify_only", "allow_no_channel")


def _plain_reminder(args: dict) -> dict:
    """The reminder a customer bot below Full access may leave: a name, a text and a time. Who receives it, a ringing
    call and a voice note are the owner's to choose, so those options are dropped (the chat being answered stays), and
    the text carries no control block (a button in it would be tapped by the owner)."""
    import channel_context
    out = {k: args[k] for k in _PLAIN_REMINDER_ARGS if k in args}
    for k in ("name", "prompt"):
        if k in out:
            out[k] = channel_context.strip_control_blocks(str(out[k] or ""))
    chat = str((turn_context.current() or {}).get("chat_id") or "").strip()
    if chat and str(args.get("chat_id") or args.get("owner_chat") or "").strip() == chat:
        out["chat_id"] = chat
    return out


def _chatbot_queue_refusal(name: str, args: dict, mode: str) -> str:
    """Refusal text when a chatbot below Full access tries to leave AI-run work for later, "" otherwise.

    Capping the level of that work (`_cap_job_level`) was not enough. The job a customer queued through a "can write"
    bot ran later as one of the OWNER's background jobs: Claude Code's own Read / Write / Edit (not confined to the
    bot's brain), and every tool a bot never sees (the login vault, web fetch, memory). One message was a way out of the
    bot's sandbox. A bot below Full access now leaves exactly one kind of thing for later: a reminder that only SAYS
    its text at the set time (`notify_only`), with no model and no tool behind it. A bot the owner raised to Full access
    keeps queueing work as before, and so does every turn of the owner."""
    if name not in _QUEUE_TOOLS or not _chatbot_turn():
        return ""
    m = str(mode or "").strip().lower()
    if m == "gated":
        return ""
    try:
        import mcp_catalog
        if mcp_catalog.effective_perm("full", m) == "full":
            return ""
    except Exception:  # noqa: BLE001
        if m in ("", "full"):
            return ""
    a = args or {}
    op = str(a.get("op") or ("create" if name == "javis_schedule" else "")).strip().lower()
    if op == "list" and name == "javis_schedule":
        return ""       # it names only the reminders of this chat (javis-schedule `_list_for_customer`)
    if op == "list":
        return ("ERROR: the background jobs of this brain belong to the owner, and this chat is with a customer. Answer "
                "without them, and do not tell the customer about them.")
    if (name == "javis_schedule" and op == "create" and a.get("notify_only") in (True, "true", "True", 1, "1")
            and not any(str(a.get(k) or "").strip() for k in _NOT_A_PLAIN_REMINDER)):
        return ""       # `_plain_reminder` then drops every other option
    return ("ERROR: chatbot trả lời khách ở mức dưới Toàn quyền không được giao việc cho AI chạy sau (việc nền, loop, "
            "nhắc hẹn có AI làm hộ) và không được sửa, huỷ hay trả lời việc đã có. Đây là rào bảo mật: việc đó sẽ chạy "
            "bằng quyền của chủ, ngoài phạm vi của bot. Vẫn làm được: tạo lời nhắc CHỈ NHẮC bằng javis_schedule với "
            "notify_only=true. Việc cần AI làm thì ghi lại để chủ tự giao, hoặc chủ nâng bot này lên Toàn quyền.")


def _cap_job_level(name: str, args: dict, mode: str):
    """(args, refusal). A run below Full access may only queue work at its own level or lighter.

    Full-access runs and gated Team steps (they go through the owner's approval) pass unchanged. Below Full, the level
    argument is set to the weaker of what was asked (missing = the tool's default, Full) and the run's own level, and
    `javis_schedule op=update` is refused: it would rewrite the prompt of a job the owner may have made at Full."""
    why = _chatbot_queue_refusal(name, args, mode)
    if why:
        return args, why
    field = _JOB_LEVEL_ARG.get(name)
    m = str(mode or "").strip().lower()
    if not field or m == "gated":
        return args, ""
    try:
        import mcp_catalog
        eff = mcp_catalog.effective_perm("full", m)
    except Exception:  # noqa: BLE001
        eff = "full" if m in ("", "full") else "readonly"
    if eff == "full":
        return args, ""
    tran = "auto" if eff == "safe" else "suggest"
    a = dict(args or {})
    op = str(a.get("op") or ("create" if name == "javis_schedule" else "")).strip().lower()
    if name == "javis_schedule" and op == "update":
        return a, ("ERROR: việc chạy dưới mức Toàn quyền không được sửa việc đã lên lịch (việc đó có thể đang chạy "
                   "toàn quyền). Nhờ chủ sửa ở trang Việc, hoặc tạo việc mới.")
    if name == "javis_task" and op != "add":
        return a, ""
    if name == "javis_schedule" and op == "create" and _chatbot_turn():
        a = _plain_reminder(a)
    xin = str(a.get(field) or "full").strip().lower()
    if _JOB_LEVEL_RANK.get(xin, 2) > _JOB_LEVEL_RANK[tran]:
        a[field] = tran
    return a, ""


def _make_call(tool: dict, ctx: PluginContext, mode: str):
    """Bọc 1 handler plugin thành async call(args) có gate min_mode + check_fn + chống crash."""
    handler = tool["handler"]
    check_fn = tool.get("check_fn")
    name = tool["name"]

    async def _call(args):
        # A turn of an account that is not the owner calls no plugin tool yet: what plugins create (reminders, loops,
        # team jobs) does not record who made it and would later run with the owner's reach. Checked at the call,
        # because an engine can wire plugin tools in-process without the hub's list.
        # C6 (2026-12-20): the two customer inbox tools of the bundled inbox-reply plugin. They create nothing that runs
        # later, and the plugin asks per call what the account may see and answer (account_inbox.py).
        # C7 (2026-12-20): the background tools of the bundled javis-task and javis-schedule plugins, for an account whose
        # provider grants background work: what they create records the account and every run is stamped with it
        # (account_background.py); the plugin asks per call what the account may create.
        # A look-alike name from another plugin stays refused.
        import identity
        import account_inbox
        import account_background
        who = identity.turn_account(turn_context.current())
        slug, source = getattr(ctx, "slug", ""), getattr(ctx, "source", "")
        opened = bool(who) and who != identity.NO_ACCOUNT and account_inbox.is_tool_of_plugin(name, slug, source)
        if who and who != identity.NO_ACCOUNT and not opened and account_background.is_tool_of_plugin(name, slug, source):
            import asyncio
            opened = await asyncio.to_thread(account_background.may_create_any, who)
        if who and who != identity.NO_ACCOUNT and not opened:
            # 2026-12-22: the workflow runs tool, while the account may use the workflows of its turn's brain.
            import account_agents
            if account_agents.is_tool_of_plugin(name, slug, source):
                import asyncio
                opened = await asyncio.to_thread(account_agents.workflow_tool_open, who)
        if who and not opened:
            return "ERROR: " + localefmt.chu(
                f"Tài khoản của bạn chưa dùng được công cụ '{name}'. Nhờ chủ máy làm việc này.",
                f"Your account cannot use the tool '{name}' yet. Ask the owner to do this.")
        min_mode = _required_mode(tool, args)
        if str(mode or "").strip().lower() == "gated" and min_mode != "readonly":
            # 0.207.0: a gated Team step. A plugin that writes or acts (review: `javis_task` and `javis_schedule` are
            # `safe` yet queue work that runs at full later) needs the owner's approval of this exact call
            # (team_gate.py). Read-only plugin tools run.
            import asyncio
            import team_gate
            ok, why = await asyncio.to_thread(team_gate.hub_check, name, args or {}, f"plugin: {name}")
            if not ok:
                return why
        elif not _min_mode_ok(min_mode, mode):
            loai = "ghi/hành động" if min_mode == "safe" else "nguy hiểm (chỉ chế độ full)"
            return (f"ERROR: tool '{name}' cần mức quyền cao hơn ({min_mode}) - thao tác {loai} "
                    f"bị chặn ở chế độ hiện tại. Nâng chế độ chạy nếu thật sự cần.")
        if check_fn:
            try:
                why = check_fn()
                why = await _maybe_await(why)
            except Exception as e:
                return f"ERROR: kiểm tra điều kiện tool '{name}' lỗi: {type(e).__name__}: {e}"
            if why:
                return f"ERROR: {why}"
        args, tu_choi = _cap_job_level(name, args, mode)
        if tu_choi:
            return tu_choi

        async def _run(a):
            # ctx.call_tool inside this handler runs at this call's level, capped by what the tool declared (#2103).
            tok = plugin_tool_calls.bind(mode, min_mode)
            try:
                res = handler(a or {}, ctx)
                res = await _maybe_await(res)
                return res if isinstance(res, str) else json.dumps(res, ensure_ascii=False, default=str)
            except Exception as e:
                return f"ERROR: tool plugin '{name}' lỗi: {type(e).__name__}: {e}"
            finally:
                plugin_tool_calls.reset(tok)

        run = _run
        if name.startswith("zalo_send"):
            # Issue #1775: a pack tool that sends into a personal Zalo chat (`zalo_send_image`, `zalo_send_mention`):
            # its echo is Javis's work, not the owner typing. The account is not known here, so it matches the chat.
            import zalo_sent_ledger

            async def run(a):
                return await zalo_sent_ledger.sending("", name, a or {}, _run)

        if min_mode == "full":
            # 0.238.0: an outside action (send, post, order) runs once per Kanban job, even when the job runs again.
            import once_ledger
            result = await once_ledger.run(name, args or {}, run)
        else:
            result = await run(args)
        if min_mode != "readonly":
            # Issues #1846, #1851: whatever this call delivered to a chat (a photo, a file, a text) is not sent there
            # again by the end of the turn. Known by what the arguments name, never by the tool's name.
            import delivery_ledger
            delivery_ledger.note_call(args or {}, result, base_dir=getattr(ctx, "vault_root", None))
        if min_mode == "readonly" and not str(result).startswith("ERROR:"):
            # A product photo a read-only plugin tool (a POS pack) returns to a bot's turn may be sent to that chat
            # (bot_images); never a link that was in the arguments.
            import bot_images
            bot_images.note_tool_result(result, args)
        return result

    return _call


def unload(slug: str) -> dict:
    """Dừng một plugin cho THẬT: chạy on_unload, bỏ khỏi cache, và pop khỏi sys.modules.

    Vì sao phải pop sys.modules: `_import_entry` đặt module vào đó và trước bản này không ai
    bỏ ra. Nạp lại sẽ ghi đè khoá cũ nên không sai kết quả, nhưng module cũ vẫn sống trong bộ
    nhớ cùng mọi thứ nó giữ tham chiếu - và với plugin của gói thì "gói đã gỡ mà mã của nó còn
    trong tiến trình" là một câu khó nói cho xuôi.

    Trả về số callback đã chạy và số module đã bỏ. Không ném lỗi ra ngoài bao giờ: đây là
    đường DỌN, mà một đường dọn tự ném lỗi thì để lại đúng cái tình trạng nửa vời nó sinh ra để
    chấm dứt."""
    slug = str(slug or "").strip()
    ra = {"ok": True, "callbacks": 0, "modules": 0}
    if not slug:
        return ra
    with _locked():
        for k, ent in list(_cache.items()):
            for lp in list(ent.get("plugins") or []):
                if lp.ctx.slug != slug:
                    continue
                # Ngược thứ tự đăng ký: thứ mở sau đóng trước, đúng như một khối try/finally
                # lồng nhau sẽ làm.
                for fn in reversed(getattr(lp.ctx, "_on_unload", []) or []):
                    try:
                        fn()
                        ra["callbacks"] += 1
                    except Exception as e:
                        print(f"[plugins] on_unload '{slug}': {type(e).__name__}: {e}",
                              file=sys.stderr)
                ent["plugins"] = [x for x in ent["plugins"] if x.ctx.slug != slug]
                ent["sig"] = None      # buộc dựng lại ở lần gọi sau
        an = f"_{re.sub(r'[^a-z0-9_]', '_', slug.lower())}"
        for mod in [m for m in list(sys.modules)
                    if m.startswith("javis_plugin_") and m.endswith(an)]:
            sys.modules.pop(mod, None)
            ra["modules"] += 1
    return ra


def set_removed(slug: str, removed: bool) -> dict:
    """Gỡ hoặc cài lại một plugin. Ghi vào `STATE_DIR/plugins.json`, không đụng cây code.

    Áp cho MỌI nguồn, kể cả bundled - đó chính là điểm: người dùng dọn được bộ mặc định mà bản
    cập nhật sau không làm nó mọc lại."""
    slug = str(slug or "").strip()
    if not slug:
        return {"ok": False, "error": localefmt.chu("thiếu slug", "missing slug")}
    st = _read_state()
    ds = set(st.get("removed") or [])
    ds.add(slug) if removed else ds.discard(slug)
    st["removed"] = sorted(ds)
    _write_state(st)
    if removed:
        unload(slug)      # gỡ thì dừng THẬT, không chỉ biến khỏi danh sách
    invalidate()
    return {"ok": True, "removed": bool(removed)}


def plugin_tools(mode: str = "full", vault_root: Optional[str] = None, *,
                 scope_vault: bool = True) -> Tuple[List[dict], Dict[str, dict]]:
    """(tools_spec, route) từ MỌI plugin đã nạp. mcp_hub merge vào discover_all.
    tools_spec: [{fn, server:'javis', name, description, schema}]. route: {fn: {'call': async fn}}.

    mode: mức quyền lượt chạy. vault_root: brain để ctx của plugin biết đang ở đâu.
    scope_vault=False: KHÔNG nạp plugin riêng-của-vault (chỉ bundled + global) nhưng ctx VẪN
    thấy vault_root. Tách hai nghĩa vì trước đây một chữ None gánh cả hai, làm ctx mù brain."""
    # Plugin registrations are shared. Choose the translation when building the language-specific tool list.
    import localefmt
    ent = _load_all(vault_root, scope_vault)
    tools: List[dict] = []
    route: Dict[str, dict] = {}
    seen = set()
    for lp in ent["plugins"]:
        for t in lp.tools:
            fn = t["name"]
            if fn in _RESERVED_TOOLS or fn in seen:
                print(f"[plugins] tool '{fn}' ({lp.slug}) trùng tên - bỏ qua", file=sys.stderr)
                continue
            vis = t.get("visible_fn")
            if vis is not None:
                try:
                    if not vis(vault_root):
                        continue
                except Exception as e:  # noqa: BLE001 - không chắc thì giấu, đừng lộ tool chưa bật
                    print(f"[plugins] visible_fn của '{fn}' lỗi: {type(e).__name__}: {e}", file=sys.stderr)
                    continue
            seen.add(fn)
            desc = localefmt.reply_text(t["description"], t.get("description_en"))
            if lp.source == "vault":
                desc = f"[plugin {lp.slug}] {desc}"
            # `namespace` + `label` + `group_desc`: để hub xếp tool của MỖI plugin thành một
            # nhóm RIÊNG trong thực đơn tool lười, thay vì gộp chung vào "javis".
            #
            # Vì sao đây không phải chuyện thẩm mỹ: khi lazy bật, thực đơn là thứ DUY NHẤT
            # model đọc được về những gì nó với tới. Thiếu ba trường này thì 20 tool của gói
            # TTS Dropship nằm lẫn trong dòng "javis (javis, 45 tool): skill của brain, danh
            # sách nguồn đang đấu, tiện ích nội bộ" - không một chữ nào nhắc tới sàn, đơn hàng
            # hay dropship. Model không có lý do gì để đoán là nên tìm, nên nó kết luận thẳng
            # rằng gói chưa kết nối, dù tool vẫn gọi được qua javis_run_tool. Đúng vụ ngày
            # 05/09/2026: người dùng báo "không lên đơn được" trong khi hub vẫn phục vụ đủ.
            tools.append({"fn": fn, "server": "javis", "name": fn,
                          "description": desc, "schema": t["schema"],
                          "namespace": lp.slug, "label": lp.name,
                          "group_desc": lp.description})
            # A tool with per-op levels is described by its strongest op: the registry and the fast
            # paths must never take a tool that can write for a read-only one.
            top = _strongest(t["min_mode"], *(t.get("op_modes") or {}).values())
            effect = "read" if top == "readonly" else (
                "write" if top == "safe" else "danger"
            )
            route[fn] = {
                "call": _make_call(t, lp.ctx, mode),
                # Metadata dẫn xuất cho Capability Registry Phase 2; dispatcher chỉ đọc `call`.
                "source_type": "plugin",
                "source_id": f"{lp.source}:{lp.slug}",
                "effect": effect,
                "required_mode": top,
                "health": "healthy",
            }
            if t.get("op_modes"):
                route[fn]["op_modes"] = dict(t["op_modes"])
    return tools, route


# ============================================================
# Hooks - mcp_hub bắn quanh mọi tool call (khi có hook)
# ============================================================
def has_tool_hooks(vault_root: Optional[str] = None) -> bool:
    ent = _load_all(vault_root)
    h = ent["hooks"]
    return bool(h.get("pre_tool_call") or h.get("post_tool_call"))


async def _fire(event: str, vault_root: Optional[str], payload: dict) -> None:
    """Bắn hook và BỎ QUA thứ nó trả về. Dùng cho hook chỉ để quan sát (post_tool_call).

    Muốn hook CHẶN được thì dùng `_fire_pre` - xem chú thích dài ở đó.
    """
    ent = _load_all(vault_root)
    for cb in ent["hooks"].get(event, []):
        try:
            await _maybe_await(cb(**payload))
        except Exception as e:
            print(f"[plugins] hook {event} lỗi: {type(e).__name__}: {e}", file=sys.stderr)


async def _fire_pre(vault_root: Optional[str], payload: dict) -> dict:
    """Bắn `pre_tool_call` và ĐỌC thứ hook trả về. Trả {"deny": str} hoặc {"args": dict} hoặc {}.

    **Vì sao hàm này tồn tại.** Tới 0.63.0, `wrap_with_hooks` gọi `await _fire("pre_tool_call")`
    rồi vứt giá trị trả về, và `_fire` còn nuốt cả exception. Nghĩa là hook CHỈ QUAN SÁT được:
    nó không chặn nổi một lời gọi tool nào, dù docstring của `register_hook` hứa "bắn quanh
    MỌI tool call" nên ai đọc cũng tưởng đó là chốt chặn. Một lớp bảo vệ mà không bảo vệ được
    gì thì nguy hiểm hơn là không có, vì người ta tin vào nó.

    **Hợp đồng với plugin** (giữ nguyên chữ ký cũ, plugin cũ không phải sửa gì):
      - trả `{"deny": "lý do"}`  -> tool KHÔNG chạy, model nhận đúng câu lý do đó
      - trả `{"args": {...}}`    -> thay tham số rồi mới chạy (vd nắn đường dẫn về đúng thư mục)
      - trả None / bất cứ gì khác -> không ảnh hưởng, y như trước

    **FAIL-OPEN là cố ý.** Hook ném lỗi thì tool VẪN CHẠY, chỉ ghi một dòng stderr. Hook là
    thứ người dùng tự cài; để một plugin hỏng khoá được mọi tool của Javis là đổi một lỗi nhỏ
    lấy một hệ thống chết. Ai cần fail-closed thì tự bắt lỗi trong hook rồi trả `deny`.

    Nhiều hook cùng đăng ký thì hook ĐẦU TIÊN nói `deny` thắng và dừng luôn vòng lặp: đã có
    một lý do từ chối rõ ràng thì chạy tiếp mấy hook sau chỉ tổ sinh tác dụng phụ.
    """
    ent = _load_all(vault_root)
    ra: dict = {}
    for cb in ent["hooks"].get("pre_tool_call", []):
        try:
            out = await _maybe_await(cb(**payload))
        except Exception as e:
            print(f"[plugins] hook pre_tool_call lỗi: {type(e).__name__}: {e}", file=sys.stderr)
            continue
        if not isinstance(out, dict):
            continue
        ly_do = str(out.get("deny") or "").strip()
        if ly_do:
            return {"deny": ly_do[:2000]}
        moi = out.get("args")
        if isinstance(moi, dict):
            payload = {**payload, "args": moi}
            ra["args"] = moi
    return ra


# Câu báo khi hook chặn. Đi thẳng vào chỗ model đọc kết quả tool, nên phải nói ĐƯỢC GÌ TIẾP
# THEO chứ không chỉ nói "bị chặn" - model nhận một câu cụt thì nó thử lại y hệt.
def _cau_bi_chan(fn: str, ly_do: str) -> str:
    return (f"ERROR: lời gọi `{fn}` bị chặn bởi một hook đang bật trên máy này.\n"
            f"Lý do: {ly_do}\n"
            f"Đọc kỹ lý do rồi làm lại theo đúng cách nó chỉ. Đừng gọi lại y nguyên.")


def wrap_with_hooks(fn: str, base_call: Callable, mode: str, vault_root: Optional[str]) -> Callable:
    """Bọc 1 route call để bắn pre/post_tool_call. base_call(args) -> result (async).

    `pre_tool_call` CHẶN được và SỬA được tham số (xem `_fire_pre`). `post_tool_call` thì
    không: lúc đó tool đã chạy rồi, thứ nó trả về không còn đổi được gì.
    """
    async def _wrapped(args):
        # Read at CALL time, never when the route is built: routes are cached and shared by every
        # turn (mcp_hub.discover_all), so a turn captured at build time would be someone else's.
        turn = turn_context.current()
        quyet = await _fire_pre(vault_root,
                                {"tool_name": fn, "args": args, "mode": mode,
                                 "vault_root": vault_root, "turn": turn})
        if quyet.get("deny"):
            ket = _cau_bi_chan(fn, quyet["deny"])
            # Vẫn bắn post_tool_call: hook kiểm toán cần thấy CẢ lời gọi bị chặn, không thì
            # nhật ký chỉ có phần trôi lọt và đó là loại nhật ký tệ nhất.
            await _fire("post_tool_call", vault_root,
                        {"tool_name": fn, "args": args, "result": ket, "mode": mode,
                         "vault_root": vault_root, "denied": True,
                         "turn": dict(turn) if turn else None})
            return ket
        if isinstance(quyet.get("args"), dict):
            args = quyet["args"]
        result = await base_call(args)
        await _fire("post_tool_call", vault_root,
                    {"tool_name": fn, "args": args, "result": result, "mode": mode, "vault_root": vault_root,
                     "turn": dict(turn) if turn else None})
        return result
    return _wrapped


# ============================================================
# chatbot_turn_context - one line of operator context per chatbot turn
# ============================================================
# Why this hook exists: a chatbot turn only shows the model "[Display name] text", and a display name
# is something anyone can type. The channel layer does know which platform account sent the message,
# but no plugin could see it, so any rule of the form "this account gets X" had to be baked into the
# core (PR #659, closed: one tutoring centre's roster). This is the generic seam instead: a plugin
# hears who sent the turn and may hand back ONE short line of context for the bot's system prompt.
#
# Contract (callback(**kwargs), always declare **kwargs):
#     channel, account_id, bot_id, chat_type ("private" | "group"), chat_id, sender_id,
#     vault_root (the bot's brain), trial (True on the "Try bot" turn)
#   returns a str (one line) or None. Anything else is ignored.
#
# What the core guarantees, so a careless plugin cannot hurt a reply:
#   - no plugin registered -> nothing runs and the prompt is byte-for-byte the same as before;
#   - a raising or slow callback (CHATBOT_CONTEXT_TIMEOUT_S) is logged and skipped, the turn goes on;
#   - each line is flattened to one line without control characters and cut at CHATBOT_CONTEXT_LINE_MAX,
#     all lines together at CHATBOT_CONTEXT_TOTAL_MAX; a cut is logged (`_log_context_cut`), never silent;
#   - the core never writes the sender id into the prompt itself: only what a plugin chose to return.
#
# Why the two caps exist, and why these numbers (issue #2489, 2026-12-17):
#   - prompt size: this block goes into the system prompt of EVERY bot turn, so it is paid on every reply;
#   - injection surface: a plugin may echo text a customer controls (a name or a note from a CRM). The block is
#     fenced as <operator_context> and flattened to one line per plugin, and the caps bound how much such text
#     can ride along. They are a size bound, not the safety rail itself (that is the fence plus the flattening);
#   - fairness: the per-line cap stops the first plugin in load order from eating the whole budget.
# The first values (300 / 900) were sized for a verdict line such as "verified customer". Plugins now hand over
# a live lookup (order, refund status, wallet, lead): one real support bot measured p99 1,183 and max 1,191
# characters over 218 turns, and the refund status, which sits last, was the part cut. 1,200 per line holds such
# a lookup whole in one line; 1,600 in total still leaves a second plugin 400 characters. Worst case is about
# 400 tokens, and only on a turn where a plugin really returns that much (no plugin = no block at all).
CHATBOT_TURN_CONTEXT = "chatbot_turn_context"
CHATBOT_CONTEXT_LINE_MAX = 1200
CHATBOT_CONTEXT_TOTAL_MAX = 1600
CHATBOT_CONTEXT_TIMEOUT_S = 2.0
# A plugin that overflows usually does so on many turns: log a cut at most once per callback per this many seconds.
CHATBOT_CONTEXT_CUT_LOG_EVERY_S = 3600.0
_context_cut_logged: Dict[str, float] = {}
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]+")


def clean_context_line(value: Any, limit: int = CHATBOT_CONTEXT_LINE_MAX) -> str:
    """A hook's return value as one safe prompt line, or "" (not a string, or nothing left).
    Newlines and every control / bidi / zero-width character become one space, so a line can never
    start a new block of the prompt; the result is cut at `limit` characters."""
    if not isinstance(value, str):
        return ""
    s = re.sub(r"\s+", " ", _CTRL_RE.sub(" ", value)).strip()
    return s[:max(0, int(limit))].rstrip()


def has_chatbot_context_hooks(vault_root: Optional[str] = None) -> bool:
    return bool(_load_all(vault_root)["hooks"].get(CHATBOT_TURN_CONTEXT))


async def _call_with_timeout(cb: Callable, payload: dict, timeout: float):
    """Run one callback within `timeout` seconds. A sync callback runs in a worker thread so it cannot
    block the event loop that serves every other chat; past the deadline its thread is abandoned (Python
    cannot kill it) and its answer, if it ever comes, is dropped."""
    if inspect.iscoroutinefunction(cb):
        return await asyncio.wait_for(cb(**payload), timeout)
    loop = asyncio.get_running_loop()
    t0 = loop.time()
    out = await asyncio.wait_for(asyncio.to_thread(cb, **payload), timeout)
    if inspect.isawaitable(out):
        out = await asyncio.wait_for(out, max(0.01, timeout - (loop.time() - t0)))
    return out


def _log_context_cut(cb: Callable, dropped: Optional[int], room: int) -> None:
    """One stderr line when a callback's context is cut (`dropped` characters past `room`) or, `dropped`=None, not
    called at all because earlier plugins used the whole budget. Throttled per callback, so a plugin that overflows
    on every turn writes one line an hour, not one per reply."""
    name = f"{getattr(cb, '__module__', '') or ''}.{getattr(cb, '__qualname__', None) or cb!r}"
    now = time.monotonic()
    last = _context_cut_logged.get(name)
    if last is not None and now - last < CHATBOT_CONTEXT_CUT_LOG_EVERY_S:
        return
    _context_cut_logged[name] = now
    if dropped is None:
        msg = f"skipped: the {CHATBOT_CONTEXT_TOTAL_MAX}-character budget was used up by earlier plugins"
    else:
        msg = f"cut {dropped} characters past {room} (caps: {CHATBOT_CONTEXT_LINE_MAX} per line, " \
              f"{CHATBOT_CONTEXT_TOTAL_MAX} in total)"
    print(f"[plugins] hook {CHATBOT_TURN_CONTEXT}: {name} {msg}; the bot did not see that part. "
          f"Shorten what the plugin returns. Logged at most once an hour per plugin.", file=sys.stderr)


async def chatbot_turn_context(vault_root: Optional[str], payload: dict,
                               timeout: Optional[float] = None) -> List[str]:
    """Fire `chatbot_turn_context` and return the cleaned lines, in plugin load order. [] when no plugin
    listens, which is the common case. Never raises. `timeout` per callback, default
    CHATBOT_CONTEXT_TIMEOUT_S (read at call time)."""
    timeout = CHATBOT_CONTEXT_TIMEOUT_S if timeout is None else float(timeout)
    try:
        # On a worker thread, as mcp_hub reads plugin_tools: the first call imports every plugin and reads their folders
        # (about 0.2 s), and on the event loop that held every other bot and channel for as long. Since 2026-12-14 the
        # bot turn runs this beside its document search (chatbot_runtime asyncio.gather), which it also blocked.
        cbs = list((await asyncio.to_thread(_load_all, vault_root))["hooks"].get(CHATBOT_TURN_CONTEXT) or [])
    except Exception as e:      # noqa: BLE001 - a broken plugin host must not cost a reply
        print(f"[plugins] hook {CHATBOT_TURN_CONTEXT}: load failed: {type(e).__name__}: {e}", file=sys.stderr)
        return []
    lines: List[str] = []
    used = 0
    for i, cb in enumerate(cbs):
        if used >= CHATBOT_CONTEXT_TOTAL_MAX:
            for rest in cbs[i:]:
                _log_context_cut(rest, None, CHATBOT_CONTEXT_TOTAL_MAX)
            break
        try:
            out = await _call_with_timeout(cb, dict(payload), timeout)   # a fresh copy: one hook cannot edit the next one's view
        except asyncio.TimeoutError:
            print(f"[plugins] hook {CHATBOT_TURN_CONTEXT}: {getattr(cb, '__qualname__', cb)} "
                  f"timed out after {timeout}s, skipped", file=sys.stderr)
            continue
        except Exception as e:      # noqa: BLE001
            print(f"[plugins] hook {CHATBOT_TURN_CONTEXT} failed: {type(e).__name__}: {e}", file=sys.stderr)
            continue
        room = min(CHATBOT_CONTEXT_LINE_MAX, CHATBOT_CONTEXT_TOTAL_MAX - used)
        full = clean_context_line(out, len(out) if isinstance(out, str) else 0)
        line = full[:room].rstrip()
        if len(full) > room:
            _log_context_cut(cb, len(full) - room, room)
        if line:
            lines.append(line)
            used += len(line)
    return lines


def fire_hook(event: str, vault_root: Optional[str] = None, **payload) -> None:
    """Bắn 1 hook đồng bộ từ code không-async (tasks/loops sau này). Best-effort."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None
    if loop and loop.is_running():
        loop.create_task(_fire(event, vault_root, payload))
    else:
        try:
            asyncio.run(_fire(event, vault_root, payload))
        except Exception:
            pass


# ============================================================
# Bật/tắt plugin
# ============================================================
def set_enabled(slug: str, enabled: bool, vault_root: Optional[str] = None) -> dict:
    """Bật/tắt 1 plugin. Bundled → ghi STATE_DIR/plugins.json (không đụng file app);
    vault → ghi enabled vào frontmatter plugin.yaml. Trả {ok, source, gated, note}."""
    if not valid_slug(slug):
        return {"ok": False, "error": localefmt.chu("slug không hợp lệ", "invalid slug")}
    # xác định plugin thuộc nguồn nào
    found = None
    for source, pdir in _iter_plugin_dirs(vault_root):
        if pdir.name == slug:
            found = (source, pdir)
            break
    if not found:
        return {"ok": False, "error": localefmt.chu("không tìm thấy plugin", "plugin not found")}
    source, pdir = found
    if not enabled:
        # "Tắt" phải là DỪNG, không phải "biến khỏi danh sách". Thiếu bước này thì thread hay
        # socket mà plugin mở ra vẫn sống sau khi người dùng bấm Tắt.
        unload(slug)
    if source == "pack":
        # Plugin của gói KHÔNG bật/tắt riêng lẻ: nó đi theo gói, và Kho cài đặt mới là chỗ bật
        # tắt. Ghi `enabled` vào manifest trong thư mục gói sẽ làm chữ ký mã lệch ngay lần nạp
        # sau, tức tự tay biến gói thành "đã đổi so với lúc đồng ý".
        return {"ok": False, "source": source,
                "error": localefmt.chu("Plugin này đến từ một gói. Bật hoặc tắt cả gói ở Kho cài đặt.",
                                       "This plugin comes from a pack. Turn the whole pack on or off in the Store.")}
    if source == "bundled":
        st = _read_state()
        en = set(st.get("enabled") or [])
        dis = set(st.get("disabled") or [])
        if enabled:
            en.add(slug); dis.discard(slug)
        else:
            dis.add(slug); en.discard(slug)
        st["enabled"] = sorted(en); st["disabled"] = sorted(dis)
        _write_state(st)
        invalidate()
        return {"ok": True, "source": source, "gated": False, "note": ""}
    # user (global) + vault: ghi 'enabled' thẳng vào manifest của plugin
    f = pdir / "plugin.yaml"
    if not f.is_file():
        f = pdir / "plugin.yml"
    manifest, merr = _read_manifest(pdir)
    if merr:
        return {"ok": False, "error": merr}
    manifest["enabled"] = bool(enabled)
    try:
        f.write_text(yaml.safe_dump(manifest, allow_unicode=True, sort_keys=False), encoding="utf-8")
    except Exception as e:
        return {"ok": False, "error": localefmt.chu(f"ghi manifest lỗi: {e}", f"could not write the manifest: {e}")}
    invalidate()
    gated = bool(enabled and not _env_user_enabled())
    note = localefmt.chu(
        "Đã bật trong manifest NHƯNG máy này đang tắt plugin do người dùng cài bằng "
        "JAVIS_ENABLE_USER_PLUGINS=false. Bỏ biến đó (hoặc đặt true) rồi khởi động lại để chạy.",
        "Enabled in the manifest, BUT this machine turns user-installed plugins off with "
        "JAVIS_ENABLE_USER_PLUGINS=false. Remove it (or set it to true) and restart to run it.") if gated else ""
    return {"ok": True, "source": source, "gated": gated, "note": note}


def _install_loader() -> None:
    import access
    access.set_loader(ensure_shared_loaded)


_install_loader()
