"""The Browser page: one real Chromium on the machine that runs Javis, shown live on the dashboard.

Spec: docs/dev/2026-12-trinh-duyet-tren-javis-spec.txt. The owner signs in to sites here (OTP, captcha and all), then
saves the session into the Cookies vault, where the AI picks it up (`javis_login`). In short:

- This browser is NOT the one the AI drives (Playwright MCP). The AI neither sees nor drives this one (D1, D2), and
  nothing here is a tool in the MCP Hub. The Cookies vault is the only bridge (D3).
- Every tab lives in one private browser context (Target.createBrowserContext): cookies stay in RAM, never in the
  profile on disk (D4). Sign-ins linked to the vault are saved back to it before the browser stops.
- Javis talks to Chromium over the DevTools protocol itself (cdp_client.py): a pipe on Linux and macOS, so no port is
  open; 127.0.0.1 on Windows (D6).
- One viewer at a time (D7). The browser starts with the first viewer and stops after JAVIS_BROWSER_IDLE_MIN minutes
  with nobody watching (D8), at most JAVIS_BROWSER_MAX_TABS tabs.
- With at least one extension on (browser_extensions.py) the browser is a full Chromium started with --incognito, and
  the tabs live in its incognito profile instead: extensions do not run in a private context. The cookies are in RAM
  either way. browser_ext_host.py holds what differs; here it is `run.ext`.
- A tab's picture is a JPEG screencast. Chromium sends the next frame only once the previous one was acked, and that
  ack is held until the owner's link can take another frame (browser_stream.py), so a slow link gets fewer and
  smaller frames instead of a growing lag.

routes/browser.py holds the WebSocket and the REST endpoints; this module knows nothing about HTTP.
"""
from __future__ import annotations

import asyncio
import base64
import ipaddress
import json
import os
import platform
import re
import secrets
import shutil
import signal
import struct
import subprocess
import sys
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import quote_plus, urlparse

import browser_downloads
import browser_ext_host
import browser_extensions
import browser_stream
import cdp_client
import lang_registry
import localefmt
import login_vault
import winproc
from cdp_client import CdpError

DEFAULT_IDLE_MIN = 10
DEFAULT_MAX_TABS = 6
DEFAULT_MAX_DOWNLOAD_MB = 200
DEFAULT_SEARCH = "https://www.google.com/search?q=%s"
MIN_FREE_MB = 300
DEVTOOLS_WAIT_S = 30
EXT_PROFILE = "ext-profile"     # the one profile that stays: extensions keep their settings in it, no tab's cookies
MAX_URL = 4000
MAX_TEXT = 20000
MAX_BACKSPACE = 200
MAX_COPY = 100_000
SOFT_WAIT_S = 0.3       # a wheel or a pointer move the page has not handled by then no longer holds up the next input
INPUT_WAIT_S = 2.0
QUICK_FRAME_S = 0.1     # a frame this soon after Chromium was told to go on: the page is moving
MOVING_FRAMES = 3       # ... this many times in a row
SETTLE_S = 0.35         # no new frame for this long: the page stands still again
LEVEL_KEEP_S = 2.0
PHONE_DESKTOP_WIDTH = 1280
_INPUT_TYPES = frozenset({"mouse", "wheel", "touch", "key", "text", "backspace"})
_COMMANDS = frozenset({"selectAll", "undo", "redo", "cut"})
_BUTTONS = {"left": 1, "right": 2, "middle": 4, "none": 0}
_PERMISSIONS = ("geolocation", "notifications", "camera", "microphone", "clipboard-read", "midi")
FALLBACK_VERSION = "159.0.0.0"
MIN_FILE_CAP = 1024 * 1024 * 1024
_LOG = "[browser]"


class PanelError(Exception):
    """A refusal worded for the owner, with a code the dashboard can act on."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _env_int(name: str, default: int, low: int, high: int) -> int:
    try:
        v = int(str(os.getenv(name, "")).strip() or default)
    except ValueError:
        v = default
    return max(low, min(high, v))


def enabled() -> bool:
    return str(os.getenv("JAVIS_BROWSER", "1")).strip().lower() not in ("0", "off", "false", "no")


def idle_minutes() -> int:
    return _env_int("JAVIS_BROWSER_IDLE_MIN", DEFAULT_IDLE_MIN, 1, 24 * 60)


def max_tabs() -> int:
    return _env_int("JAVIS_BROWSER_MAX_TABS", DEFAULT_MAX_TABS, 1, 30)


def max_download_bytes() -> int:
    return _env_int("JAVIS_BROWSER_MAX_DOWNLOAD_MB", DEFAULT_MAX_DOWNLOAD_MB, 1, 10_000) * 1024 * 1024


def search_template() -> str:
    t = str(os.getenv("JAVIS_BROWSER_SEARCH", "") or "").strip()
    return t if t.startswith(("https://", "http://")) and "%s" in t else DEFAULT_SEARCH


# ============================================================
# Pure helpers (tested without a browser)
# ============================================================
_SCHEME = re.compile(r"^([a-zA-Z][a-zA-Z0-9+.-]*):")
_HOSTLIKE = re.compile(r"^(localhost|\[[0-9a-fA-F:]+\]|[\w-]+(\.[\w-]+)+)(:\d{1,5})?([/?#].*)?$", re.UNICODE)


def normalize_address(text: str, template: str = DEFAULT_SEARCH) -> str:
    """What the address bar opens for what the owner typed, or "" when it is refused.

    A word with a dot and no space opens as a site (https:// added; http:// for localhost and IP addresses). Other
    text searches. Only http, https and about:blank are opened: file://, javascript:, chrome:// and data: are
    refused, so the address bar cannot read the server's files or run script in a page.
    """
    t = str(text or "").strip()
    if not t or len(t) > MAX_URL:
        return ""
    if t.lower() == "about:blank":
        return "about:blank"
    m = _SCHEME.match(t)
    if m and "://" in t[:len(m.group(0)) + 2]:
        scheme = m.group(1).lower()
        if scheme not in ("http", "https"):
            return ""
        return t if urlparse(t).hostname else ""
    if " " not in t and _HOSTLIKE.match(t):
        host = t.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
        host = host.rsplit(":", 1)[0] if not host.startswith("[") else host
        plain = host == "localhost" or host.startswith("[") or bool(re.fullmatch(r"[\d.]+", host))
        return ("http://" if plain else "https://") + t
    if m:
        # "javascript:alert(1)", "mailto:x" and the like: a scheme without "//" is never a search either.
        if m.group(1).lower() in ("javascript", "data", "file", "chrome", "about", "view-source", "blob",
                                  "filesystem", "devtools", "chrome-extension", "vbscript"):
            return ""
    return template.replace("%s", quote_plus(t))


def viewport_for(w, h, dpr, mode: str, phone: bool) -> dict:
    """The page size Chromium renders for a viewer area of w x h CSS pixels.

    Desktop mode renders at the area's own size, 1x, except on a phone, where the page is 1280 wide (a real desktop
    layout) and the dashboard scales it down to fit. Phone mode renders a mobile page at min(dpr, 2): 1x on a 390px
    wide frame blurs text past reading, 2x costs about what one desktop frame does. There is no sharper option: the
    page is for signing in and basic use (owner, 2026-12-04), so bandwidth wins.
    """
    try:
        w, h, dpr = float(w), float(h), float(dpr)
    except (TypeError, ValueError):
        w, h, dpr = 1280.0, 800.0, 1.0
    w = int(max(200, min(3840, w)))
    h = int(max(200, min(2400, h)))
    dpr = max(1.0, min(4.0, dpr))
    if mode == "mobile":
        # Phone mode on a computer screen: a phone-wide page, which the dashboard centres.
        return {"width": w if phone else min(w, 412), "height": h, "deviceScaleFactor": min(dpr, 2.0),
                "mobile": True}
    if phone:
        return {"width": PHONE_DESKTOP_WIDTH, "height": int(max(400, min(3000, PHONE_DESKTOP_WIDTH * h / w))),
                "deviceScaleFactor": 1, "mobile": False}
    return {"width": w, "height": h, "deviceScaleFactor": 1, "mobile": False}


def block_patterns(javis_port: int, extra_ports=()) -> list:
    """Fetch.enable patterns for the few addresses a page must never reach (spec 5.12): Javis itself and the cloud
    metadata services. Everything else, LAN and localhost on other ports included, stays open."""
    pats = []
    ports = [int(p) for p in (javis_port, *extra_ports) if p]
    for port in ports:
        for host in ("127.*", "localhost", "[::1]", "0.0.0.0", "[::]"):
            pats.append(f"*://{host}:{port}/*")
        if port not in (80, 443):
            # A domain that resolves to 127.0.0.1 would slip past the names above; Javis's own port is unusual
            # enough on the web to block on every host.
            pats.append(f"*://*:{port}/*")
    for host in ("169.254.169.254", "metadata.google.internal", "[fd00:ec2::254]", "100.100.100.200"):
        pats.append(f"*://{host}/*")
    return [{"urlPattern": p, "requestStage": "Request"} for p in pats]


def on_this_machine(url: str) -> bool:
    """Does the address name the machine Javis runs on (localhost, 127.x, ::1)?"""
    try:
        host = (urlparse(url).hostname or "").rstrip(".")
        if host == "localhost" or host.endswith(".localhost"):
            return True
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return ip.is_loopback or ip.is_unspecified


def machine_rules(javis_port: int, proxies: dict) -> str:
    """--host-resolver-rules for a browser that runs extensions: nothing in it reaches what listens on the machine
    Javis runs on, or the cloud metadata services.

    block_patterns() cannot do this for an extension, which reads any address without the site's leave: the profile
    starts its background script before DevTools is connected, a second copy of it runs outside the tabs, and
    Fetch.enable never sees a WebSocket. So the block sits under all of them, and the tabs lose localhost too. The LAN
    stays open, this machine's own address on it included. One more way is left: another name that points to 127.0.0.1,
    public or from the hosts file, on a port other than Javis's. (Behind a proxy on this machine also on Javis's port,
    for a WebSocket: the proxy looks the name up. Javis turns that one away itself, web_security.ws_decision.)

    `proxies`: the system's (urllib.request.getproxies()). One on this machine stays reachable, or no page opens."""
    rules = [f"MAP *:{int(javis_port)} ~NOTFOUND"] if javis_port and int(javis_port) not in (80, 443) else []
    for kind, value in proxies.items():
        if kind not in ("http", "https", "ftp", "all", "socks"):    # any variable that ends in _proxy is in here
            continue
        url = str(value) if "://" in str(value) else f"http://{value}"
        if not on_this_machine(url):
            continue
        try:
            port = urlparse(url).port
        except ValueError:
            continue
        if port:
            host = urlparse(url).hostname
            at = f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
            rules.append(f"MAP {at} {at}")
    # A pattern is matched against names too, so the addresses are written narrowly: 0.gravatar.com is a real site.
    # A name with a dot at its end is the same name to the browser, not to a pattern.
    hosts = ("localhost", "localhost.", "*.localhost", "*.localhost.", "127.*.*.*", "0.0.0.0", "::1", "::", "::ffff:*",
             "169.254.169.254", "metadata.google.internal", "metadata.google.internal.", "100.100.100.200",
             "fd00:ec2::254")
    return ", ".join(dict.fromkeys(rules + [f"MAP {h} ~NOTFOUND" for h in hosts]))      # the first match counts


def frame_packet(header: dict, jpeg: bytes) -> bytes:
    """A screencast frame for the dashboard: 4-byte big-endian header length, JSON header, then the JPEG."""
    hb = json.dumps(header, separators=(",", ":")).encode("utf-8")
    return struct.pack(">I", len(hb)) + hb + jpeg


def desktop_agent(version: str, os_name: str) -> str:
    """What a normal Chrome of this version calls itself (Chrome sends only the major version, and one fixed text for
    each system)."""
    system = {"windows": "Windows NT 10.0; Win64; x64", "darwin": "Macintosh; Intel Mac OS X 10_15_7"}.get(
        os_name, "X11; Linux x86_64")
    return (f"Mozilla/5.0 ({system}) AppleWebKit/537.36 (KHTML, like Gecko) "
            f"Chrome/{version.split('.')[0]}.0.0.0 Safari/537.36")


def user_agents(version: str, os_name: str) -> dict:
    """Desktop and phone user agents, without the "HeadlessChrome" of the real one: several sign-in pages refuse a
    browser that calls itself headless."""
    full = re.sub(r"[^\d.]", "", version.split("/")[-1]) or "120.0.0.0"
    major = full.split(".")[0]
    desk = desktop_agent(full, os_name)
    phone = (f"Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) "
             f"Chrome/{major}.0.0.0 Mobile Safari/537.36")
    brands = [{"brand": "Chromium", "version": major}, {"brand": "Google Chrome", "version": major},
              {"brand": "Not-A.Brand", "version": "99"}]
    full_list = [{"brand": "Chromium", "version": full}, {"brand": "Google Chrome", "version": full},
                 {"brand": "Not-A.Brand", "version": "99.0.0.0"}]
    plat = {"windows": "Windows", "darwin": "macOS"}.get(os_name, "Linux")

    def meta(mobile, platform_name):
        return {"brands": brands, "fullVersionList": full_list, "fullVersion": full, "platform": platform_name,
                "platformVersion": "", "architecture": "" if mobile else "x86", "model": "", "mobile": mobile}
    return {"desktop": (desk, meta(False, plat)), "mobile": (phone, meta(True, "Android"))}


def _windows() -> bool:
    """Windows starts the browser differently (DevTools on a port, a Job object). A function so tests can ask for it."""
    return os.name == "nt"


def _remove_dir(path: Path) -> None:
    """rmtree that waits a little on Windows (blocking: run it in a thread from async code). Chrome's crash handler
    inherits the browser's stderr handle and outlives the browser for a moment, and while it holds stderr.txt the
    profile cannot be deleted. Elsewhere one try is enough; a leftover is still swept by cleanup_leftovers()."""
    for _ in range(30 if _windows() else 1):
        shutil.rmtree(path, ignore_errors=True)
        if not os.path.exists(path):
            return
        time.sleep(0.1)


def accept_language(lang: str) -> str:
    """The UI language's locale, its bare code, then English, with falling q values. Asks the language
    registry, so a new language needs no change here."""
    info = lang_registry.get(lang)
    tags: list = []
    for tag in (info.number_locale, info.code, "en-US", "en"):
        if tag and tag not in tags:
            tags.append(tag)
    return ",".join(t if i == 0 else f"{t};q={1 - i / 10:.1f}" for i, t in enumerate(tags))


def mem_available_mb() -> Optional[int]:
    """MemAvailable from /proc/meminfo, None where it cannot be read (not Linux)."""
    try:
        with open("/proc/meminfo", "r", encoding="ascii") as fh:
            for line in fh:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        return None
    return None


def tree_memory_mb(pid: int) -> Optional[int]:
    """PSS of a process group (the browser and its children), in MB. Linux only; None elsewhere."""
    if not pid or not os.path.isdir("/proc"):
        return None
    total = 0
    try:
        names = os.listdir("/proc")
    except OSError:
        return None
    for n in names:
        if not n.isdigit():
            continue
        try:
            with open(f"/proc/{n}/stat", "r", encoding="utf-8", errors="replace") as fh:
                st = fh.read()
            pgrp = int(st.rsplit(")", 1)[1].split()[2])
        except (OSError, ValueError, IndexError):
            continue
        if pgrp != pid:
            continue
        kb = 0
        try:
            with open(f"/proc/{n}/smaps_rollup", "r", encoding="ascii") as fh:
                for line in fh:
                    if line.startswith("Pss:"):
                        kb = int(line.split()[1])
                        break
        except (OSError, ValueError):
            try:
                with open(f"/proc/{n}/statm", "r", encoding="ascii") as fh:
                    kb = int(fh.read().split()[1]) * (os.sysconf("SC_PAGE_SIZE") // 1024)
            except (OSError, ValueError, IndexError):
                kb = 0
        total += kb
    return total // 1024


def find_executable(full: bool = False) -> tuple:
    """(path, kind) of the browser to run: kind is custom, downloaded or system; ("", "missing") when none.

    Order (spec 5.2): JAVIS_BROWSER_PATH; the build Javis downloaded on the Tools page, headless shell first (half
    the RAM of a full Chromium); the system Chrome or Edge, run with --headless=new. `full`: only a browser that can
    run extensions, which the headless shell cannot.
    """
    custom = str(os.getenv("JAVIS_BROWSER_PATH", "") or "").strip()
    if custom and os.path.isfile(custom) and os.access(custom, os.X_OK) and not (full and _is_shell(custom)):
        return custom, "custom"
    import optional_tools
    builds = optional_tools._cac_ban_da_tai()
    builds = sorted(builds, key=lambda d: not d.name.startswith("chromium_headless_shell"))
    for d in builds:
        path = optional_tools._binary_trong(d)
        if path and not (full and _is_shell(path)):
            return path, "downloaded"
    system = optional_tools._chrome_he_thong()
    if system:
        return system, "system"
    return "", "missing"


def missing_reason() -> str:
    """Why there is no browser, for the page: no libraries in this Docker image, or nothing downloaded yet."""
    import optional_tools
    if str(os.getenv(optional_tools.ENV_DEPS, "")).strip() == "0":
        return localefmt.chu(
            "Bản Docker này được build không kèm thư viện cho Chromium (WITH_BROWSER_DEPS=0), nên trình duyệt "
            "không chạy được ở đây.",
            "This Docker image was built without Chromium's libraries (WITH_BROWSER_DEPS=0), so the browser "
            "cannot run here.")
    return localefmt.chu("Máy này chưa có trình duyệt. Tải bản Chromium ở trang Công cụ.",
                         "This machine has no browser yet. Download Chromium on the Tools page.")


def _version_of(path: str) -> str:
    """The version a browser file says it is, "" when it does not say (blocking). Not asked on Windows, where
    chrome.exe --version opens a window instead of answering; there a folder or file next to it carries the version."""
    if _windows():
        try:
            found = [m.group(0) for x in Path(path).parent.iterdir() if (m := re.match(r"\d+\.\d+\.\d+\.\d+", x.name))]
        except OSError:
            return ""
        return max(found, key=lambda v: [int(n) for n in v.split(".")], default="")
    try:
        out = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=10,
                             **winproc.kwargs_no_window()).stdout
    except (OSError, subprocess.SubprocessError):
        return ""
    m = re.search(r"\d+\.\d+\.\d+\.\d+", out or "")
    return m.group(0) if m else ""


def _is_shell(path: str) -> bool:
    return "headless" in Path(path).name.lower() or "headless_shell" in path.replace("\\", "/").lower()


# ============================================================
# State
# ============================================================
@dataclass
class Tab:
    id: str
    url: str = "about:blank"
    title: str = ""
    session: str = ""
    loading: bool = False
    crashed: bool = False
    sleeping: bool = False
    can_back: bool = False
    can_forward: bool = False
    mode: str = ""            # the UA mode applied to this tab ("desktop" or "mobile")
    metrics: tuple = ()
    casting: bool = False
    cast_turn: int = 0        # counts starts and stops of its picture: a start that had to wait gives way to a newer one
    own: bool = False         # Javis opened it (New tab, the first tab, a woken tab), not a page's window.open

    def public(self) -> dict:
        # `own` decides the dashboard's start page: only a blank tab Javis opened gets it. A page can open a blank
        # window and write into it (a receipt, a print preview); that window keeps about:blank and must stay seen.
        return {"id": self.id, "title": self.title, "url": self.url, "loading": self.loading,
                "crashed": self.crashed, "sleeping": self.sleeping, "own": self.own}


class Viewer:
    """One dashboard connection. The route drains `outbox` into the WebSocket; None in it means "close"."""

    def __init__(self, brain_root: str = ""):
        self.id = secrets.token_hex(4)
        self.brain_root = brain_root
        self.outbox: asyncio.Queue = asyncio.Queue()
        self.inputs = browser_stream.InputQueue()
        self.pacer = browser_stream.FramePacer()
        self.used_at = time.monotonic()      # when the owner last did something here
        self.paused = False
        self.gone = False
        self.input_task: Optional[asyncio.Task] = None

    def send(self, obj) -> None:
        if self.gone:
            return
        if self.outbox.qsize() > 300:
            # The socket is not draining: a dead viewer. Drop it rather than grow without end.
            self.close()
            return
        self.outbox.put_nowait(obj)

    def close(self) -> None:
        if not self.gone:
            self.gone = True
            self.outbox.put_nowait(None)


@dataclass
class PanelDeps:
    state_dir: Callable[[], Path]
    javis_port: Callable[[], int]
    vault: Callable[[], Optional[object]] = lambda: login_vault.current()
    ui_lang: Callable[[], str] = lambda: localefmt.ngon_ngu_giao_dien()


@dataclass
class _Cast:
    """The picture of the shown tab, between Chromium and the viewer."""
    seq: int = 0
    held: Optional[tuple] = None         # (header, jpeg): the newest frame, waiting for its turn
    owed: Optional[tuple] = None         # (cdp session, frame session id): Chromium waits for this ack
    fed_at: float = 0.0                  # when Chromium was last told to go on
    timer: Optional[asyncio.TimerHandle] = None       # sends the held frame
    fresh_timer: Optional[asyncio.TimerHandle] = None  # lets Chromium draw a newer one just before that
    still_timer: Optional[asyncio.TimerHandle] = None  # the page stopped moving
    level: tuple = browser_stream.LEVELS[0]
    level_at: float = 0.0
    full_bytes: float = 0.0              # what a frame of this page weighs at the best level
    quick: int = 0                       # frames in a row that came as soon as Chromium could send one
    moving: bool = False

    def cancel(self) -> None:
        for t in (self.timer, self.fresh_timer, self.still_timer):
            if t is not None:
                t.cancel()
        self.timer = self.fresh_timer = self.still_timer = None


@dataclass
class _Run:
    """Everything that exists only while a browser process runs."""
    proc: subprocess.Popen
    conn: cdp_client.CdpConnection
    context: str
    profile: Path
    download_dir: Path
    kind: str
    agents: dict
    started_at: float = field(default_factory=time.time)
    extra_ports: tuple = ()
    job: object = None      # Windows: the Job object that takes the browser down with Javis (winproc.job_kill_on_close)
    ext: Optional[browser_ext_host.ExtensionHost] = None       # set when this browser runs extensions


@dataclass
class _Carry:
    """What a restart takes from one browser to the next, in RAM."""
    cookies: Optional[list]     # None: they went with the old browser
    site_login: dict
    site_state: dict
    relogin: dict


class BrowserPanel:
    def __init__(self, deps: PanelDeps):
        self.deps = deps
        self.extensions = browser_extensions.ExtensionStore(
            lambda: Path(deps.state_dir()) / "browser-panel", deps.ui_lang)
        self._version = ("", "")       # (browser file, its version)
        self.extension_error = ""      # why the browser could not start with extensions, "" when it did
        self._lock = asyncio.Lock()
        self._run: Optional[_Run] = None
        self._stopping = False
        self._tabs: dict = {}          # id -> Tab, in strip order
        self._sessions: dict = {}      # CDP session id -> tab id, for page sessions
        self._child_sessions: set = set()
        self._active = ""
        self._viewer: Optional[Viewer] = None
        self._last_brain = ""
        self._sleepers: list = []      # [(url, title)] kept across an idle stop
        self._sleep_active = 0
        self._mode = "desktop"
        self._view = {"w": 1280, "h": 800, "dpr": 1, "phone": False}
        self._theme = "dark"
        self._cast = _Cast()
        self._idle_since: Optional[float] = time.time()
        self._idle_task: Optional[asyncio.Task] = None
        self._dialogs: dict = {}       # dialog id -> (tab id, session, payload)
        self._downloads: dict = {}     # guid -> {name, url, brain_root, total}
        self._site_login: dict = {}    # site -> {"id", "name"}: the vault sign-in this site is linked to
        self._site_state: dict = {}    # site -> "in" | "out": what page loads in this run showed
        self._relogin: dict = {}       # site -> login id the owner is signing in again for (Cookies page button)
        self._seq_tab = 0
        self._waking = 0               # sleeping tabs being loaded: their slot is already counted
        self._opening = 0              # Javis's own Target.createTarget calls still waiting for their answer
        self._tasks: set = set()       # work running on its own (_background)

    def _background(self, coro) -> None:
        """Run something the caller does not wait for, holding a reference so it is not collected half way."""
        task = asyncio.ensure_future(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    # ---------------- status ----------------
    @property
    def running(self) -> bool:
        return self._run is not None

    def tab_count(self) -> int:
        return len(self._tabs)

    def status(self) -> dict:
        path, kind = find_executable() if enabled() else ("", "missing")
        out = {"enabled": enabled(), "executable_kind": kind, "running": self.running, "tabs": len(self._tabs),
               "max_tabs": max_tabs(), "idle_min": idle_minutes(), "viewer": self._viewer is not None,
               "mem_mb": None, "reason": ""}
        if not enabled():
            out["reason"] = localefmt.chu("Trình duyệt đang tắt trên máy này (biến môi trường JAVIS_BROWSER=0).",
                                          "The browser is turned off on this machine (environment variable "
                                          "JAVIS_BROWSER=0).")
        elif kind == "missing":
            out["reason"] = missing_reason()
        if self._run:
            out["mem_mb"] = tree_memory_mb(self._run.proc.pid)
        return out

    # ---------------- viewers ----------------
    async def connect(self, viewer: Viewer) -> None:
        """A dashboard opened the page: start the browser if needed, take over from any earlier viewer."""
        old = self._viewer
        if old is not None and old is not viewer:
            old.send({"type": "taken_over"})
            old.close()
            self._stop_inputs(old)
        self._viewer = viewer
        self._idle_since = None
        await self.close_popup()        # an extension's popup belongs to the viewer that opened it
        if viewer.brain_root:
            self._last_brain = viewer.brain_root
        viewer.input_task = asyncio.create_task(self._input_loop(viewer))
        await self.ensure_started()
        if self._viewer is not viewer:
            return
        self._send_hello(viewer)
        self._ensure_idle_task()

    async def disconnect(self, viewer: Viewer) -> None:
        self._stop_inputs(viewer)
        if self._viewer is viewer:
            self._viewer = None
            self._idle_since = time.time()
            tab = self._tabs.get(self._active)
            if tab is not None and tab.casting and self._run:
                await self._stop_cast(tab)
            await self.close_popup()

    def _stop_inputs(self, viewer: Viewer) -> None:
        if viewer.input_task is not None:
            viewer.input_task.cancel()
            viewer.input_task = None

    def _send(self, obj) -> None:
        if self._viewer is not None:
            self._viewer.send(obj)

    def _send_hello(self, viewer: Viewer) -> None:
        # No memory figure here: adding it up reads /proc for every process, and the menu asks for it when it opens.
        viewer.send({"type": "hello", "tabs": [t.public() for t in self._tabs.values()], "active": self._active,
                     "mode": self._mode, "executable_kind": self._run.kind if self._run else "",
                     "max_tabs": max_tabs(), "idle_min": idle_minutes(),
                     "extensions": bool(self._run and self._run.ext)})
        tab = self._tabs.get(self._active)
        if tab:
            viewer.send(self._nav_msg(tab))
            viewer.send(self._login_msg(tab))
        for _, (_, _, payload) in self._dialogs.items():
            viewer.send(payload)
        self._ping(viewer)

    # ---------------- start and stop ----------------
    async def ensure_started(self) -> None:
        async with self._lock:
            if self._run is None:
                await self._start()

    async def _start(self, carry: Optional[_Carry] = None) -> None:
        """Start the browser with its sign-ins and tabs. The caller holds the lock."""
        if not enabled():
            raise PanelError("disabled", self.status()["reason"])
        free = mem_available_mb()
        if free is not None and free < MIN_FREE_MB:
            raise PanelError("low_memory", localefmt.chu(
                f"Máy chỉ còn khoảng {free} MB RAM trống, chưa đủ để bật trình duyệt (cần {MIN_FREE_MB} MB). "
                "Tắt bớt việc đang chạy rồi mở lại trang.",
                f"Only about {free} MB of RAM is free, not enough to start the browser (it needs {MIN_FREE_MB} "
                "MB). Stop something that is running, then open the page again."))
        path, kind = find_executable()
        if not path:
            raise PanelError("missing", missing_reason())
        self._run = await self._launch_with_extensions() or await self._launch(path, kind)
        # The idle stop starts with the browser, not after this function returns: a later step that failed
        # (tabs that could not be restored) left a running browser that nothing ever stopped (2026-12-21).
        self._ensure_idle_task()
        print(f"{_LOG} started ({self._run.kind}{', extensions' if self._run.ext else ''}, pid {self._run.proc.pid})",
              file=sys.stderr)
        asyncio.create_task(self._watch(self._run))
        try:
            if carry is not None:
                self._relogin = carry.relogin
            if carry is None or carry.cookies is None:
                # With the cookies gone the sites are signed out. Calling them signed in, as they were, would let the
                # next save put that empty session over the good one in the vault.
                await self._preload_logins()
            else:
                self._site_login, self._site_state = carry.site_login, carry.site_state
                await self._set_cookies(login_vault.to_browser(carry.cookies))
        except Exception as e:  # noqa: BLE001 - browsing still works without the preloaded sign-ins
            print(f"{_LOG} preload failed: {type(e).__name__}: {e}", file=sys.stderr)
        await self._restore_tabs()

    async def _launch_with_extensions(self) -> Optional[_Run]:
        """The browser with its extensions, None when none is on or it does not start that way: the page then still
        gets a browser, and the list of extensions says why they are off."""
        self.extension_error = ""
        if not await asyncio.to_thread(self.extensions.enabled_ids):
            return None
        path, kind = find_executable(full=True)
        if not path:
            return None
        try:
            return await self._launch(path, kind, ext=True)
        except PanelError as e:
            self.extension_error = str(e)
            print(f"{_LOG} start with extensions failed: {e}", file=sys.stderr)
            return None

    async def _restart(self) -> None:
        """The same tabs and sign-ins in a new browser (the first extension came, or the anchor page went)."""
        async with self._lock:
            run = self._run
            if run is None:
                return
            self._send({"type": "restarting"})
            self._stopping = True
            try:
                try:
                    cookies = login_vault.from_browser(await self._context_cookies())
                except CdpError:
                    cookies = None
                carry = _Carry(cookies, dict(self._site_login), dict(self._site_state), dict(self._relogin))
                self._remember_tabs()
                await self._end(run)
            finally:
                self._stopping = False
            try:
                await self._start(carry)
            except PanelError as e:
                self._send({"type": "error", "code": e.code, "message": str(e)})
                return
            if self._viewer is not None:
                self._send_hello(self._viewer)

    async def _launch(self, path: str, kind: str, ext: bool = False) -> _Run:
        proc, profile, downloads, fds, job = await asyncio.to_thread(self._spawn, path, ext)
        try:
            if fds is None:
                url, port = await self._devtools_url(profile, proc)
                transport = cdp_client.WebSocketTransport(url)
                extra = (port,)
            else:
                transport = cdp_client.PipeTransport(*fds)
                extra = ()
        except Exception as e:
            raise await self._start_failed(e, proc, profile, downloads, job) from e
        conn = cdp_client.CdpConnection(transport, self._on_event)
        try:
            await conn.start()
            version = await conn.call("Browser.getVersion", timeout=15)
            ctx = "" if ext else (await conn.call("Target.createBrowserContext",
                                                  {"disposeOnDetach": True}))["browserContextId"]
        except Exception as e:
            await conn.close()
            raise await self._start_failed(e, proc, profile, downloads, job) from e
        agents = user_agents(version.get("product", ""), platform.system().lower())
        run = _Run(proc=proc, conn=conn, context=ctx, profile=profile, download_dir=downloads, kind=kind,
                   agents=agents, extra_ports=extra, job=job)
        if ext:
            run.ext = browser_ext_host.ExtensionHost(conn, self.extensions, self._patterns)
            run.ext.on_popup = self._popup_opened
        self._run = run
        await conn.call_quiet("Target.setDiscoverTargets", {"discover": True})
        await conn.call_quiet("Target.setAutoAttach", {"autoAttach": True, "waitForDebuggerOnStart": True,
                                                       "flatten": True})
        if ext:
            # Downloads and permissions of the incognito profile: seed_profile() and the anchor's own session.
            try:
                await run.ext.begin(await asyncio.to_thread(browser_ext_host.remembered, profile))
                run.context = run.ext.context
                await conn.call("Page.setDownloadBehavior", {"behavior": "allowAndName",
                                                             "downloadPath": str(downloads)},
                                session=run.ext.anchor_session)
            except Exception as e:
                self._run = None
                self._tabs.clear()
                self._sessions.clear()
                self._child_sessions.clear()
                await conn.close()
                raise await self._start_failed(e, proc, profile, downloads, job) from e
            return run
        await conn.call_quiet("Browser.setDownloadBehavior", {"behavior": "allowAndName", "browserContextId": ctx,
                                                              "downloadPath": str(downloads), "eventsEnabled": True})
        for perm in _PERMISSIONS:
            await conn.call_quiet("Browser.setPermission", {"permission": {"name": perm}, "setting": "denied",
                                                            "browserContextId": ctx})
        # The page the browser opened at start lives outside our private context: close it.
        targets = await conn.call_quiet("Target.getTargets") or {}
        for info in targets.get("targetInfos", []):
            if info.get("type") == "page" and info.get("browserContextId") != ctx:
                await conn.call_quiet("Target.closeTarget", {"targetId": info["targetId"]})
        return run

    def _spawn(self, path: str, ext: bool = False) -> tuple:
        """Start the browser process (blocking work, run in a thread). Returns (proc, profile, downloads, fds, job):
        fds is the parent's end of the DevTools pipe, None on Windows, where DevTools listens on a port instead.
        job is the Windows Job object holding the browser (None elsewhere, or when Windows refused one).
        `ext`: with extensions, on the profile that keeps their settings."""
        base = Path(self.deps.state_dir()) / "browser-panel"
        base.mkdir(parents=True, exist_ok=True)
        token = secrets.token_hex(6)
        profile = base / (EXT_PROFILE if ext else f"profile-{token}")
        downloads = base / f"downloads-{token}"
        profile.mkdir(mode=0o700, exist_ok=ext)
        downloads.mkdir(mode=0o700)
        lang = accept_language(self.deps.ui_lang()).split(",")[0]
        flags = [f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check",
                 "--disable-dev-shm-usage", "--disable-background-networking", "--disable-component-update",
                 "--disable-sync", "--mute-audio", "--password-store=basic", "--use-mock-keychain",
                 "--disable-blink-features=AutomationControlled", f"--lang={lang}", "--window-size=1280,800"]
        if not _is_shell(path):
            flags.insert(0, "--headless=new")
        cap = 0
        if ext:
            browser_ext_host.seed_profile(profile, downloads)
            # The per-session override does not reach an extension's background script. One that reads "HeadlessChrome"
            # there takes this for some other browser: Bitwarden took it for Safari and looped at full CPU.
            agent = desktop_agent(self.chromium_version(), platform.system().lower())
            flags += ["--incognito", "--enable-unsafe-extension-debugging", "--disk-cache-size=1",
                      f"--user-agent={agent}",
                      f"--host-resolver-rules={machine_rules(self.deps.javis_port(), urllib.request.getproxies())}"]
            # DevTools cannot cancel a download of the incognito profile, so one past the limit runs into this.
            cap = max(max_download_bytes(), MIN_FILE_CAP)
        if sys.platform.startswith("linux"):
            flags.append("--no-sandbox")
        fds = job = None
        try:
            with open(profile / "stderr.txt", "wb") as stderr:
                if _windows():
                    flags += ["--remote-debugging-port=0", "about:blank"]
                    proc = subprocess.Popen([path, *flags], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                            stderr=stderr,
                                            creationflags=winproc.no_window() | winproc.CREATE_NEW_PROCESS_GROUP)
                    # On Linux and macOS the browser exits when its DevTools pipe closes, so a Javis that crashes
                    # takes it along. On Windows DevTools is a port that outlives Javis, and the browser would keep
                    # running with every preloaded sign-in. The job kills it as soon as Javis's handle to it closes;
                    # its helpers stay out of the job and exit once the browser is gone (winproc.job_kill_on_close).
                    job = winproc.job_kill_on_close(proc)
                    if job is None:
                        print(f"{_LOG} no Windows job object: the browser may outlive a crash of Javis",
                              file=sys.stderr)
                else:
                    flags += ["--remote-debugging-pipe", "about:blank"]
                    argv, child_r, child_w, parent_r, parent_w = cdp_client.pipe_launch_args(path, flags, cap)
                    fds = (parent_r, parent_w)
                    try:
                        proc = subprocess.Popen(argv, pass_fds=(child_r, child_w), stdin=subprocess.DEVNULL,
                                                stdout=subprocess.DEVNULL, stderr=stderr, start_new_session=True,
                                                **winproc.kwargs_no_window())
                    finally:
                        os.close(child_r)
                        os.close(child_w)
        except BaseException:
            for fd in fds or ():
                try:
                    os.close(fd)
                except OSError:
                    pass
            if not ext:
                shutil.rmtree(profile, ignore_errors=True)
            shutil.rmtree(downloads, ignore_errors=True)
            raise
        return proc, profile, downloads, fds, job

    async def _start_failed(self, e: Exception, proc: subprocess.Popen, profile: Path, downloads: Path,
                            job: object) -> PanelError:
        """Clean up a start that failed and word it for the owner, with the end of the browser's stderr."""
        tail = await asyncio.to_thread(self._discard, proc, profile, downloads, job)
        return PanelError("start_failed", localefmt.chu(
            f"Không bật được trình duyệt ({type(e).__name__}: {e}). {tail}",
            f"The browser did not start ({type(e).__name__}: {e}). {tail}").strip())

    def _discard(self, proc: subprocess.Popen, profile: Path, downloads: Path, job: object = None) -> str:
        """A start that failed: kill the browser, remove its folders, and return the end of its stderr for the
        error message (blocking work, run in a thread)."""
        tail = ""
        try:
            tail = (profile / "stderr.txt").read_text("utf-8", "replace")[-400:].strip()
        except OSError:
            pass
        self._kill(proc)
        winproc.close_job(job)
        if profile.name != EXT_PROFILE:
            _remove_dir(profile)
        _remove_dir(downloads)
        return tail

    async def _devtools_url(self, profile: Path, proc: subprocess.Popen) -> tuple:
        """Windows: the browser writes its port and path to DevToolsActivePort in the profile. A first start on a
        fresh profile, with an antivirus scanning every new file, can take well over ten seconds (seen on a CI
        runner), so the wait is by the clock, not by a count of tries."""
        f = profile / "DevToolsActivePort"
        deadline = time.monotonic() + DEVTOOLS_WAIT_S
        while time.monotonic() < deadline:
            code = proc.poll()
            if code is not None:
                raise CdpError(localefmt.chu(f"trình duyệt tự tắt khi đang bật, mã {code}",
                                             f"the browser exited while starting, code {code}"))
            try:
                lines = (await asyncio.to_thread(f.read_text, "ascii")).split()
                if len(lines) >= 2:
                    return f"ws://127.0.0.1:{int(lines[0])}{lines[1]}", int(lines[0])
            except (OSError, ValueError):
                pass
            await asyncio.sleep(0.1)
        raise CdpError(localefmt.chu(
            f"sau {DEVTOOLS_WAIT_S} giây trình duyệt vẫn chưa mở cổng DevTools, có thể trình diệt virus đang giữ nó",
            f"no DevTools port after {DEVTOOLS_WAIT_S} s, an antivirus may be holding the browser"))

    @staticmethod
    def _kill(proc: subprocess.Popen) -> None:
        """Kill the browser and every helper it started. On POSIX the whole process group goes, even once the main
        process has exited: its zygote and renderers can outlive it for a moment."""
        if os.name != "nt":
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (OSError, ProcessLookupError):
                pass
            return
        if proc.poll() is not None:
            return
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, timeout=10,
                               **winproc.kwargs_no_window())
            else:
                os.killpg(proc.pid, signal.SIGKILL)
        except (OSError, subprocess.SubprocessError):
            try:
                proc.kill()
            except OSError:
                pass

    async def _watch(self, run: _Run) -> None:
        """The browser process went away without stop(): tell the viewer, keep the tabs as sleepers."""
        await run.conn.closed.wait()
        if self._run is not run or self._stopping:
            return
        print(f"{_LOG} the browser exited unexpectedly", file=sys.stderr)
        self._remember_tabs()
        await self._teardown(run)
        self._send({"type": "closed", "reason": "crashed"})

    def _remember_tabs(self) -> None:
        # An extension's own page is not kept: the extension may be gone by the next start.
        order = [t for t in self._tabs.values()
                 if t.url and t.url != "about:blank" and not t.url.startswith("chrome-extension:")]
        self._sleepers = [(t.url, t.title) for t in order][:max_tabs()]
        ids = [t.id for t in order]
        self._sleep_active = ids.index(self._active) if self._active in ids else 0

    async def stop(self, reason: str = "manual", save_back: bool = True) -> None:
        async with self._lock:
            run = self._run
            if run is None:
                return
            self._stopping = True
            try:
                if save_back:
                    try:
                        await self._save_back()
                    except Exception as e:  # noqa: BLE001 - never keep the browser alive over a save
                        print(f"{_LOG} save back failed: {type(e).__name__}: {e}", file=sys.stderr)
                self._remember_tabs()
                await self._end(run)
            finally:
                self._stopping = False
            print(f"{_LOG} stopped ({reason})", file=sys.stderr)
            self._send({"type": "closed", "reason": reason})

    async def _end(self, run: _Run) -> None:
        """Ask the browser to close, then make sure of it."""
        await run.conn.call_quiet("Browser.close", timeout=3)
        try:
            await asyncio.wait_for(asyncio.to_thread(run.proc.wait), 3)
        except asyncio.TimeoutError:
            await asyncio.to_thread(self._kill, run.proc)   # taskkill off the event loop
        await self._teardown(run)

    async def _teardown(self, run: _Run) -> None:
        await run.conn.close()
        await asyncio.to_thread(self._kill, run.proc)   # taskkill off the event loop
        try:
            await asyncio.to_thread(run.proc.wait, 5)
        except subprocess.TimeoutExpired:
            pass
        # Taken off the run first: a crash seen by _watch and a stop can tear the same run down twice, and closing a
        # handle number twice could close an unrelated handle Windows has handed out in between.
        job, run.job = run.job, None
        winproc.close_job(job)
        if run.ext is None:
            await asyncio.to_thread(_remove_dir, run.profile)
        await asyncio.to_thread(_remove_dir, run.download_dir)
        if self._run is run:
            self._run = None
        self._tabs.clear()
        self._sessions.clear()
        self._child_sessions.clear()
        self._dialogs.clear()
        self._downloads.clear()
        self._site_login, self._site_state, self._relogin = {}, {}, {}
        self._active = ""
        self._cast.cancel()
        self._cast = _Cast()

    def cleanup_leftovers(self) -> None:
        """Server start: profiles of a browser that died with an earlier server process (spec 5.3)."""
        base = Path(self.deps.state_dir()) / "browser-panel"
        try:
            for d in base.iterdir():
                if d.is_dir() and d.name.startswith(("profile-", "downloads-")):
                    shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass
        self.extensions.sweep_pending(every=True)

    def _ensure_idle_task(self) -> None:
        if self._idle_task is None or self._idle_task.done():
            self._idle_task = asyncio.create_task(self._idle_loop())

    async def _idle_loop(self) -> None:
        while True:
            await asyncio.sleep(20)
            if self._run is None:
                return
            watching = self._viewer is not None and not self._viewer.paused
            if watching:
                self._idle_since = None
                continue
            if self._idle_since is None:
                self._idle_since = time.time()
            if time.time() - self._idle_since >= idle_minutes() * 60:
                await self.stop("idle")
                return

    # ---------------- tabs ----------------
    def _new_sleeper_id(self) -> str:
        self._seq_tab += 1
        return f"s{self._seq_tab}"

    async def _restore_tabs(self) -> None:
        sleepers, active = self._sleepers, self._sleep_active
        self._sleepers = []
        if not sleepers:
            await self._create_tab("about:blank")
            return
        ids = []
        for url, title in sleepers:
            t = Tab(id=self._new_sleeper_id(), url=url, title=title, sleeping=True)
            self._tabs[t.id] = t
            ids.append(t.id)
        self._active = ids[min(active, len(ids) - 1)]
        await self._wake(self._tabs[self._active])

    async def _new_target(self, run: _Run, url: str) -> str:
        if run.ext is None:
            return (await run.conn.call("Target.createTarget", {"url": url,
                                                                "browserContextId": run.context}))["targetId"]
        tid = await run.ext.open_tab(url)
        tab = self._tabs.get(tid)
        if tab is not None and tab.session and url != "about:blank":
            tab.url = url
            self._background(self._navigate_call(tab.session, url))
        return tid

    async def _create_tab(self, url: str, activate: bool = True) -> Optional[Tab]:
        run = self._run
        if run is None:
            return None
        self._opening += 1
        try:
            tid = await self._new_target(run, url)
        finally:
            self._opening -= 1
        tab = self._tabs.get(tid)
        if tab is None:
            tab = Tab(id=tid, url=url)
            self._tabs[tid] = tab
        tab.own = True          # the attach event may have built the Tab first, as for a page's popup
        if activate:
            await self._activate(tid)
        self._send_tabs()
        return tab

    async def _wake(self, sleeper: Tab) -> None:
        """Load a sleeping tab: a real target takes its place in the strip."""
        run = self._run
        if run is None:
            return
        self._waking += 1
        try:
            tid = await self._new_target(run, sleeper.url or "about:blank")
        finally:
            self._waking -= 1
        live = self._tabs.pop(tid, None) or Tab(id=tid, url=sleeper.url)
        live.title = live.title or sleeper.title
        live.own = True
        rebuilt = {}
        for k, v in self._tabs.items():
            rebuilt[tid if k == sleeper.id else k] = live if k == sleeper.id else v
        if sleeper.id not in self._tabs:
            rebuilt[tid] = live
        self._tabs = rebuilt
        if self._active == sleeper.id:
            self._active = ""
        await self._activate(tid)
        self._send_tabs()

    async def _activate(self, tab_id: str) -> None:
        tab = self._tabs.get(tab_id)
        if tab is None:
            return
        if tab.sleeping:
            self._active = tab_id
            await self._wake(tab)
            return
        old = self._tabs.get(self._active)
        if old is not None and old is not tab and old.casting:
            await self._stop_cast(old)
            if tab_id not in self._tabs:
                # It closed meanwhile, as the tab of a download does: stay where the owner was.
                await self._activate(self._active)
                return
        self._active = tab_id
        if tab.session:
            if self._run is not None and self._run.ext is not None:
                await self.close_popup()
                # The tab in front is the one an extension sees as active.
                await self._run.conn.call_quiet("Page.bringToFront", session=tab.session)
            await self._apply_view(tab)
            await self._start_cast(tab)
        if self._active == tab_id:
            self._send(self._nav_msg(tab))
            self._send(self._login_msg(tab))

    def _send_tabs(self) -> None:
        self._send({"type": "tabs", "list": [t.public() for t in self._tabs.values()], "active": self._active})

    def _nav_msg(self, tab: Tab) -> dict:
        return {"type": "nav", "tab": tab.id, "url": tab.url, "title": tab.title, "loading": tab.loading,
                "can_back": tab.can_back, "can_forward": tab.can_forward, "crashed": tab.crashed,
                "secure": tab.url.startswith("https://"), "own": tab.own}

    def _site(self, tab: Optional[Tab]) -> str:
        if tab is None:
            return ""
        p = urlparse(tab.url or "")
        return login_vault.site_of(p.hostname or "") if p.scheme in ("http", "https") else ""

    def _login_msg(self, tab: Tab) -> dict:
        site = self._site(tab)
        return {"type": "login", "tab": tab.id, "site": site, "login": self._site_login.get(site)}

    async def _close_tab(self, tab_id: str) -> None:
        tab = self._tabs.get(tab_id)
        if tab is None:
            return
        if tab.sleeping or not self._run:
            self._drop_tab(tab_id)
            return
        await self._run.conn.call_quiet("Target.closeTarget", {"targetId": tab_id})

    def _drop_tab(self, tab_id: str) -> None:
        ids = list(self._tabs)
        if tab_id not in ids:
            return
        idx = ids.index(tab_id)
        tab = self._tabs.pop(tab_id)
        if tab.session:
            self._sessions.pop(tab.session, None)
        for did in [d for d, v in self._dialogs.items() if v[0] == tab_id]:
            self._dialogs.pop(did, None)
        if self._active == tab_id:
            self._active = ""
            rest = list(self._tabs)
            if rest:
                nxt = rest[min(idx, len(rest) - 1)]
                asyncio.ensure_future(self._activate(nxt))
            elif self._run is not None and not self._stopping:
                asyncio.ensure_future(self._create_tab("about:blank"))
        self._send_tabs()

    # ---------------- CDP events ----------------
    def _on_event(self, method: str, params: dict, session: str):
        if method == "Target.attachedToTarget":
            return self._on_attached(params, session)
        if method == "Target.detachedFromTarget":
            sid = params.get("sessionId", "")
            self._child_sessions.discard(sid)
            for guid in [g for g, d in self._downloads.items() if sid and d["session"] == sid]:
                self._background(self._follow_download(guid))
            tid = self._sessions.pop(sid, None)
            if tid and tid in self._tabs:
                self._tabs[tid].session = ""
            return None
        if method == "Target.targetInfoChanged":
            info = params.get("targetInfo") or {}
            tab = self._tabs.get(info.get("targetId", ""))
            if tab is not None:
                changed = (tab.url, tab.title) != (info.get("url", tab.url), info.get("title", tab.title))
                tab.url = info.get("url") or tab.url
                tab.title = info.get("title") or ""
                if changed:
                    self._send_tabs()
                    if tab.id == self._active:
                        self._send(self._nav_msg(tab))
                        self._send(self._login_msg(tab))
            return None
        ext = self._run.ext if self._run else None
        if method == "Target.targetDestroyed":
            if params.get("targetId") in self._tabs:
                self._drop_tab(params["targetId"])
            what = ext.gone(params.get("targetId", "")) if ext is not None else ""
            if what == "popup":
                self._popup_closed(ext)
            elif what == "anchor" and not self._stopping:
                # An extension closed every tab: no new one could be opened from here. Not returned as this event's
                # own work, which ends with the connection the restart closes.
                self._background(self._restart())
            return None
        if method == "Target.targetCrashed":
            return self._crashed(params.get("targetId", ""))
        if method.startswith("Browser.download") or (ext is not None and method.startswith("Page.download")):
            return self._on_download(method.partition(".")[2], params, session)
        if ext is not None and ext.popup is not None and session == ext.popup.session:
            return self._on_popup_event(ext.popup, method, params)
        tid = self._sessions.get(session)
        if tid is None:
            if method == "Fetch.requestPaused":
                return self._block(params, session)
            return None
        tab = self._tabs.get(tid)
        if tab is None:
            return None
        if method == "Page.screencastFrame":
            return self._on_frame(tab, params)
        if method == "Fetch.requestPaused":
            return self._block(params, session)
        if method in ("Page.frameStartedLoading", "Page.frameStoppedLoading"):
            if params.get("frameId") == tab.id:
                tab.loading = method.endswith("StartedLoading")
                if tab.id == self._active:
                    self._send(self._nav_msg(tab))
                if not tab.loading:
                    self._send_tabs()
                    return self._after_load(tab)
                if tab.id == self._active:
                    self._send_tabs()
            return None
        if method == "Page.navigatedWithinDocument":
            if params.get("frameId") == tab.id:
                return self._refresh_history(tab)
            return None
        if method == "Page.frameNavigated":
            frame = params.get("frame") or {}
            if not frame.get("parentId"):
                tab.url = frame.get("url") or tab.url
                tab.crashed = False
            return None
        if method == "Page.javascriptDialogOpening":
            return self._on_dialog(tab, params)
        if method == "Page.javascriptDialogClosed":
            for did in [d for d, v in self._dialogs.items() if v[0] == tab.id]:
                self._dialogs.pop(did, None)
            self._send({"type": "dialog_closed", "tab": tab.id})
            return None
        if method == "Inspector.targetCrashed":
            return self._crashed(tab.id)
        return None

    def _crashed(self, target_id: str):
        tab = self._tabs.get(target_id)
        if tab is None:
            return None
        tab.crashed, tab.loading, tab.casting = True, False, False
        self._send_tabs()
        if tab.id == self._active:
            self._send(self._nav_msg(tab))
        return None

    async def _on_attached(self, params: dict, parent: str) -> None:
        """A new target waits for us before it runs a line (waitForDebuggerOnStart). The block list goes in first and
        is awaited; everything else is sent together with the go-ahead and awaited as one batch, because some
        commands (Page.enable on a popup) only answer once the page runs: awaiting them one by one deadlocks."""
        run = self._run
        sid = params.get("sessionId", "")
        info = params.get("targetInfo") or {}
        kind = info.get("type", "")
        if run is None or not sid:
            return
        go = run.conn.call_quiet
        url = str(info.get("url") or "")
        if run.ext is not None:
            if await run.ext.claim(sid, info, parent):
                return
            run.context = run.ext.context
            await run.ext.hold(url)
        if kind == "page" and not parent:
            tid = info.get("targetId", "")
            if info.get("browserContextId") != run.context:
                await go("Runtime.runIfWaitingForDebugger", session=sid)
                await go("Target.closeTarget", {"targetId": tid})
                return
            if tid not in self._tabs and len(self._tabs) - self._waking >= max_tabs():
                # A page opened a popup or a new tab past the limit (spec 4.10).
                await go("Target.closeTarget", {"targetId": tid})
                self._send({"type": "notice", "code": "tab_limit", "message": self._tab_limit_text()})
                return
            tab = self._tabs.get(tid)
            if tab is None:
                # Javis's own new tab attaches before Target.createTarget answers, and its first nav must already
                # say `own`, or the dashboard's start page blinks. A page's window.open names its opener.
                opener = info.get("openerId") or ""
                tab = Tab(id=tid, url=url or "about:blank", title=info.get("title") or "",
                          own=bool(self._opening or self._waking) and opener == (run.ext.anchor if run.ext else ""))
                self._tabs[tid] = tab
            tab.session = sid
            self._sessions[sid] = tid
            await go("Fetch.enable", {"patterns": self._patterns()}, session=sid)
            await asyncio.gather(
                go("Target.setAutoAttach", {"autoAttach": True, "waitForDebuggerOnStart": True, "flatten": True},
                   session=sid),
                go("Page.enable", session=sid), go("Inspector.enable", session=sid),
                *self._view_calls(tab), go("Runtime.runIfWaitingForDebugger", session=sid))
            if run.ext is not None:
                run.ext.born(info, sid)
            if tid != self._active and not self._waking and not tab.own:
                # A tab a page opened (a target=_blank link, a window.open): show it. Javis's own new tab is shown by
                # _create_tab; showing it here as well could pull the view back to it after a second New tab.
                await self._activate(tid)
            elif tid == self._active:
                await self._start_cast(tab)
            self._send_tabs()
            return
        # Frames in another process, workers, service workers: the same block list, then let them run.
        self._child_sessions.add(sid)
        await go("Fetch.enable", {"patterns": self._patterns()}, session=sid)
        calls = [go("Target.setAutoAttach", {"autoAttach": True, "waitForDebuggerOnStart": True, "flatten": True},
                    session=sid)]
        if kind not in ("iframe", "page"):
            ua, _ = run.agents["mobile" if self._mode == "mobile" else "desktop"]
            calls.append(go("Network.setUserAgentOverride", {
                "userAgent": ua, "acceptLanguage": accept_language(self.deps.ui_lang())}, session=sid))
        await asyncio.gather(*calls, go("Runtime.runIfWaitingForDebugger", session=sid))

    def _patterns(self) -> list:
        return block_patterns(self.deps.javis_port(), self._run.extra_ports if self._run else ())

    async def _block(self, params: dict, session: str) -> None:
        if self._run is None:
            return
        await self._run.conn.call_quiet("Fetch.failRequest", {"requestId": params.get("requestId", ""),
                                                              "errorReason": "BlockedByClient"}, session=session)

    async def _after_load(self, tab: Tab) -> None:
        await self._refresh_history(tab)
        # Late titles set by script: look once more a moment later.
        asyncio.get_running_loop().call_later(1.5, lambda: asyncio.ensure_future(self._refresh_history(tab)))
        site = self._site(tab)
        if site:
            # Spec 4.6: did this load show the site signed in? Decides whether the vault gets this session back.
            if login_vault.looks_signed_out(tab.url, tab.title):
                self._site_state[site] = "out"
            elif self._site_state.get(site) != "out":
                self._site_state[site] = "in"
        if tab.id == self._active:
            self._send(self._login_msg(tab))

    async def _refresh_history(self, tab: Tab) -> None:
        if self._run is None or not tab.session:
            return
        h = await self._run.conn.call_quiet("Page.getNavigationHistory", session=tab.session)
        if h:
            idx, entries = h.get("currentIndex", 0), h.get("entries") or []
            tab.can_back = idx > 0
            tab.can_forward = idx < len(entries) - 1
            if entries and 0 <= idx < len(entries):
                tab.url = entries[idx].get("url") or tab.url
                # The history entry follows document.title; Target.targetInfoChanged does not always.
                title = entries[idx].get("title") or ""
                if title and title != tab.title:
                    tab.title = title
                    self._send_tabs()
        if tab.id == self._active:
            self._send(self._nav_msg(tab))

    def _on_dialog(self, tab: Tab, params: dict, session: str = ""):
        did = secrets.token_hex(4)
        kind = params.get("type") or "alert"
        payload = {"type": "dialog", "tab": tab.id, "id": did,
                   "kind": kind if kind in ("alert", "confirm", "prompt", "beforeunload") else "alert",
                   "message": str(params.get("message") or "")[:2000],
                   "default_text": str(params.get("defaultPrompt") or "")[:2000]}
        self._dialogs[did] = (tab.id, session or tab.session, payload)
        self._send(payload)
        return None

    # ---------------- screencast ----------------
    async def _start_cast(self, tab: Tab) -> None:
        """Start the picture of a tab, or start it over at another level or size: Chromium then always sends a frame."""
        def wanted():
            return bool(self._run is not None and tab.session and tab.id == self._active and self._viewer is not None
                        and not self._viewer.paused)
        if not wanted():
            return
        tab.cast_turn = turn = tab.cast_turn + 1
        v = viewport_for(self._view["w"], self._view["h"], self._view["dpr"], self._mode, self._view["phone"])
        c = self._cast
        quality, share, _ = c.level
        side = v["deviceScaleFactor"] * share
        if tab.casting:
            await self._run.conn.call_quiet("Page.stopScreencast", session=tab.session)
            if tab.cast_turn != turn or not wanted():       # the owner went to another tab meanwhile
                return
        c.cancel()
        c.held = c.owed = None
        c.quick, c.fed_at = 0, 0.0
        tab.casting = True
        # maxFramesInFlight and sendLastFrame: newer Chromium sends one frame at a time, and after the ack the newest
        # picture even if nothing changed since. An older one ignores both and keeps two frames out.
        await self._run.conn.call_quiet("Page.startScreencast", {
            "format": "jpeg", "quality": quality, "maxWidth": int(v["width"] * side),
            "maxHeight": int(v["height"] * side), "everyNthFrame": 1, "maxFramesInFlight": 1,
            "sendLastFrame": True}, session=tab.session)

    async def _stop_cast(self, tab: Tab) -> None:
        tab.casting = False
        tab.cast_turn += 1
        if tab.id == self._active:      # else what is waiting belongs to the tab shown now, whose picture would stop
            c = self._cast
            c.cancel()
            c.held = c.owed = None
            c.quick, c.moving, c.level = 0, False, browser_stream.LEVELS[0]
        if self._run is not None and tab.session:
            await self._run.conn.call_quiet("Page.stopScreencast", session=tab.session)

    def _on_frame(self, tab: Tab, params: dict):
        frame_sid = params.get("sessionId")
        viewer = self._viewer
        if tab.id != self._active or viewer is None or viewer.paused:
            # Not wanted: ack so Chromium is not left waiting, then stop the stream.
            async def drop():
                if self._run is not None:
                    await self._run.conn.call_quiet("Page.screencastFrameAck", {"sessionId": frame_sid},
                                                    session=tab.session)
                if tab.casting and (tab.id != self._active or viewer is None):
                    await self._stop_cast(tab)
            return drop()
        try:
            jpeg = base64.b64decode(params.get("data") or "")
        except ValueError:
            return None
        md = params.get("metadata") or {}
        header = {"tab": tab.id, "w": md.get("deviceWidth"), "h": md.get("deviceHeight"),
                  "offset_top": md.get("offsetTop", 0), "scale": md.get("pageScaleFactor", 1)}
        c, now = self._cast, time.monotonic()
        weight = len(jpeg) / c.level[2]
        c.full_bytes = weight if not c.full_bytes else c.full_bytes * 0.7 + weight * 0.3
        c.quick = c.quick + 1 if c.fed_at and now - c.fed_at < QUICK_FRAME_S else 0
        # The newest frame replaces one still waiting. Chromium counts every frame it sent until it is acked, so the
        # one replaced is acked here, or the stream would stop for good.
        self._feed()
        c.held, c.owed = (header, jpeg), (tab.session, frame_sid)
        began = c.quick >= MOVING_FRAMES and not c.moving
        if began:
            c.moving = True
        if c.moving:
            self._settle_later(tab)
        self._push()
        self._adapt(tab, at_once=began)
        return None

    def _feed(self) -> None:
        """Tell Chromium its last frame was taken: it goes on with the next one."""
        c = self._cast
        owed, c.owed = c.owed, None
        if owed is None or self._run is None:
            return
        c.fed_at = time.monotonic()
        self._background(self._run.conn.call_quiet("Page.screencastFrameAck", {"sessionId": owed[1]},
                                                   session=owed[0]))

    def _push(self) -> None:
        """Send the waiting frame if the link can take it, else come back when it can (or when the next ack comes)."""
        c, viewer = self._cast, self._viewer
        for t in (c.timer, c.fresh_timer):
            if t is not None:
                t.cancel()
        c.timer = c.fresh_timer = None
        if c.held is None:
            return
        if viewer is None or viewer.paused or c.held[0]["tab"] != self._active:
            c.held = None
            self._feed()
            return
        now = time.monotonic()
        wait = viewer.pacer.wait(now, browser_stream.frame_gap(now, viewer.used_at))
        if wait is None:
            return
        if wait > 0.001:
            loop = asyncio.get_running_loop()
            c.timer = loop.call_later(wait, self._push)
            if wait > 0.05 and c.owed is not None:
                # A long wait: let Chromium draw a newer picture shortly before this frame's turn.
                c.fresh_timer = loop.call_later(wait - 0.035, self._feed)
            return
        header, jpeg = c.held
        c.held = None
        c.seq += 1
        packet = frame_packet({"seq": c.seq, **header}, jpeg)
        self._ping(viewer)
        viewer.send(packet)
        viewer.pacer.sent(c.seq, len(packet), now)
        self._feed()

    def _ping(self, viewer: Viewer) -> None:
        pid = viewer.pacer.ping(time.monotonic())
        if pid is not None:
            viewer.send({"type": "ping", "id": pid})

    def _ack(self, viewer: Viewer, seq) -> None:
        if viewer.pacer.acked(seq, time.monotonic()):
            self._push()

    def _adapt(self, tab: Tab, at_once: bool) -> None:
        """Lighter frames while the page moves on a slow link; _settle brings the full ones back."""
        c, viewer, now = self._cast, self._viewer, time.monotonic()
        if viewer is None:
            return
        level = browser_stream.pick_level(c.full_bytes, viewer.pacer.rate, c.moving, c.level)
        if level != c.level and (at_once or now - c.level_at >= LEVEL_KEEP_S):
            self._set_level(tab, level)

    def _set_level(self, tab: Tab, level: tuple) -> None:
        self._cast.level, self._cast.level_at = level, time.monotonic()
        self._background(self._start_cast(tab))

    def _settle_later(self, tab: Tab) -> None:
        c = self._cast
        if c.still_timer is not None:
            c.still_timer.cancel()
        c.still_timer = asyncio.get_running_loop().call_later(SETTLE_S, self._settle, tab)

    def _settle(self, tab: Tab) -> None:
        c, viewer = self._cast, self._viewer
        c.still_timer = None
        if tab.id != self._active or viewer is None or not tab.casting:
            return
        if c.held is not None:              # still waiting for the link: the page may be moving yet
            self._settle_later(tab)
            return
        c.moving, c.quick = False, 0
        level = browser_stream.pick_level(c.full_bytes, viewer.pacer.rate, False, c.level)
        if level != c.level:
            self._set_level(tab, level)

    # ---------------- extensions ----------------
    def extension_state(self) -> dict:
        """What the dashboard's list shows (blocking: reads the store)."""
        run = self._run
        failed = run.ext.failed if run is not None and run.ext is not None else {}
        items = self.extensions.public()
        for x in items:
            x["error"] = failed.get(x["id"], "") if x["enabled"] else ""
        return {"extensions": items, "full": bool(find_executable(full=True)[0]), "error": self.extension_error,
                "running": self.running, "ready": bool(run is not None and run.ext is not None)}

    def chromium_version(self) -> str:
        """The version told to the Chrome Web Store, which only hands out what that version can run."""
        path = find_executable(full=True)[0]
        if path and path != self._version[0]:
            self._version = (path, _version_of(path))
        return self._version[1] or FALLBACK_VERSION

    async def apply_extensions(self, reload: str = "") -> None:
        """The installed set changed: bring a running browser in line. One that was started without extensions starts
        again with them, tabs and sign-ins kept."""
        run = self._run
        if run is None:
            return
        if run.ext is not None:
            await run.ext.sync(reload)
        elif await asyncio.to_thread(self.extensions.enabled_ids) and find_executable(full=True)[0]:
            await self._restart()

    async def remove_extension(self, ext_id: str) -> None:
        await asyncio.to_thread(self.extensions.remove, ext_id)
        await self.apply_extensions()
        async with self._lock:
            if self._run is None or self._run.ext is None:      # no browser is using that profile: nobody else cleans it
                profile = Path(self.deps.state_dir()) / "browser-panel" / EXT_PROFILE
                left = await asyncio.to_thread(self.extensions.rows)
                await asyncio.to_thread(browser_ext_host.forget, profile, ext_id, not left)

    async def press_extension(self, ext_id: str) -> None:
        tab, run = self._active_tab(), self._run
        if run is None or run.ext is None or tab is None:
            raise PanelError("no_extensions", localefmt.chu("Tiện ích chưa chạy trong trình duyệt này.",
                                                            "Extensions are not running in this browser."))
        try:
            await run.ext.press(ext_id, tab.id)
        except CdpError as e:
            raise PanelError("extension_failed", localefmt.chu(
                f"Không mở được tiện ích ({e}).", f"The extension did not open ({e}).")) from e

    async def open_extension_options(self, ext_id: str) -> None:
        row = await asyncio.to_thread(self.extensions.get, ext_id)
        if self._run is None or self._run.ext is None or not row.get("options"):
            raise PanelError("no_extensions", localefmt.chu("Tiện ích chưa chạy trong trình duyệt này.",
                                                            "Extensions are not running in this browser."))
        if len(self._tabs) >= max_tabs():
            raise PanelError("tab_limit", self._tab_limit_text())
        await self._create_tab(f"chrome-extension://{ext_id}/{row['options'].lstrip('/')}")

    async def close_popup(self) -> None:
        if self._run is not None and self._run.ext is not None:
            await self._run.ext.close_popup()

    def _popup_opened(self, popup) -> None:
        if self._viewer is None or self._viewer.paused:
            self._background(self.close_popup())
            return
        self._send({"type": "popup", "id": popup.id, "ext": popup.ext})
        self._background(self._popup_cast(popup))

    async def _popup_cast(self, popup) -> None:
        go = self._run.conn.call_quiet
        await go("Emulation.setEmulatedMedia", {"features": [
            {"name": "prefers-color-scheme", "value": "light" if self._theme == "light" else "dark"}]},
            session=popup.session)
        # Asked before the popup is on screen, Chromium sometimes never sends a picture: ask again until one came.
        for _ in range(12):
            run = self._run
            if run is None or run.ext is None or run.ext.popup is not popup or popup.seq:
                return
            await go("Page.stopScreencast", session=popup.session)
            await go("Page.startScreencast", {"format": "jpeg", "quality": 80, "maxWidth": 1600, "maxHeight": 1200,
                                              "everyNthFrame": 1, "maxFramesInFlight": 1, "sendLastFrame": True},
                     session=popup.session)
            await asyncio.sleep(0.4)

    def _popup_closed(self, ext) -> None:
        popup, ext.popup = ext.popup, None
        for did in [d for d, v in self._dialogs.items() if v[1] == popup.session]:
            self._dialogs.pop(did, None)
        self._send({"type": "popup_closed", "id": popup.id})

    def _on_popup_event(self, popup, method: str, params: dict):
        if method == "Page.screencastFrame":
            try:
                jpeg = base64.b64decode(params.get("data") or "")
            except ValueError:
                return None
            md = params.get("metadata") or {}
            popup.seq += 1
            popup.owed = params.get("sessionId")
            # One popup frame on its way at a time: the next is drawn once the dashboard has this one.
            self._send(frame_packet({"popup": popup.id, "seq": popup.seq, "w": md.get("deviceWidth"),
                                     "h": md.get("deviceHeight")}, jpeg))
        elif method == "Page.javascriptDialogOpening":
            tab = self._tabs.get(self._active)
            if tab is not None:
                self._on_dialog(tab, params, popup.session)
        elif method == "Fetch.requestPaused":
            return self._block(params, popup.session)
        return None

    def _popup_ack(self, msg: dict) -> None:
        popup = self._run.ext.popup if self._run is not None and self._run.ext is not None else None
        if popup is None or msg.get("popup") != popup.id or msg.get("seq") != popup.seq or popup.owed is None:
            return
        owed, popup.owed = popup.owed, None
        self._background(self._run.conn.call_quiet("Page.screencastFrameAck", {"sessionId": owed},
                                                   session=popup.session))

    # ---------------- page size, mode, theme ----------------
    def _view_calls(self, tab: Tab) -> list:
        """The commands that give a tab the viewer's size, mode and theme; only what changed since last time."""
        run = self._run
        if run is None or not tab.session:
            return []
        v = viewport_for(self._view["w"], self._view["h"], self._view["dpr"], self._mode, self._view["phone"])
        key = (v["width"], v["height"], v["deviceScaleFactor"], v["mobile"], self._theme)
        go, sid = run.conn.call_quiet, tab.session
        calls = []
        if tab.metrics != key:
            tab.metrics = key
            calls += [
                go("Emulation.setDeviceMetricsOverride", {**v, "screenWidth": v["width"], "screenHeight": v["height"]},
                   session=sid),
                go("Emulation.setTouchEmulationEnabled", {"enabled": v["mobile"],
                                                          "maxTouchPoints": 5 if v["mobile"] else 1}, session=sid),
                go("Emulation.setEmulatedMedia", {"features": [
                    {"name": "prefers-color-scheme", "value": "light" if self._theme == "light" else "dark"}]},
                    session=sid)]
        if tab.mode != self._mode:
            tab.mode = self._mode
            ua, meta = run.agents["mobile" if self._mode == "mobile" else "desktop"]
            calls.append(go("Emulation.setUserAgentOverride", {
                "userAgent": ua, "acceptLanguage": accept_language(self.deps.ui_lang()),
                "platform": "Linux armv8l" if self._mode == "mobile" else "", "userAgentMetadata": meta},
                session=sid))
        return calls

    async def _apply_view(self, tab: Tab) -> None:
        if self._run is None or not tab.session:
            return
        mode_changed = bool(tab.mode) and tab.mode != self._mode
        await asyncio.gather(*self._view_calls(tab))
        if mode_changed and tab.url not in ("", "about:blank"):
            # A site picks its mobile or desktop layout from the user agent when it serves the page.
            await self._run.conn.call_quiet("Page.reload", session=tab.session)

    # ---------------- logins (spec 5.8) ----------------
    async def _preload_logins(self) -> None:
        vault = self.deps.vault()
        run = self._run
        if vault is None or run is None:
            return
        per_site = await asyncio.to_thread(vault.pick_per_site)
        params = []
        for site, (row, ck) in per_site.items():
            self._site_login[site] = {"id": row["id"], "name": row["name"]}
            # Only this site's cookies: the same sign-in may hold another site that a different sign-in was
            # picked for, and loading both would leave whichever came last in the browser under the other's name.
            params += login_vault.to_browser([c for c in ck if login_vault.site_of(c.get("domain", "")) == site])
        if not params:
            return
        await self._set_cookies(params)

    def _jar(self, run: _Run) -> tuple:
        """(command prefix, params, session) of the cookies the tabs use. The incognito profile has no context id
        DevTools knows, so there they are reached through one of its pages."""
        if run.ext is None:
            return "Storage", {"browserContextId": run.context}, ""
        live = next((t.session for t in self._tabs.values() if t.session), "")
        return "Network", {}, run.ext.anchor_session or live

    async def _set_cookies(self, params: list) -> None:
        run = self._run
        if run is None or not params:
            return
        domain, where, session = self._jar(run)
        try:
            await run.conn.call(f"{domain}.setCookies", {"cookies": params, **where}, session=session)
        except CdpError:
            # One malformed cookie fails the whole batch: put the rest in one by one.
            for p in params:
                await run.conn.call_quiet(f"{domain}.setCookies", {"cookies": [p], **where}, session=session)

    async def _context_cookies(self) -> list:
        run = self._run
        if run is None:
            return []
        domain, where, session = self._jar(run)
        res = await run.conn.call("Storage.getCookies" if domain == "Storage" else "Network.getAllCookies", where,
                                  session=session)
        return res.get("cookies") or []

    async def _clear_cookies(self) -> None:
        run = self._run
        if run is not None:
            domain, where, session = self._jar(run)
            await run.conn.call("Storage.clearCookies" if domain == "Storage" else "Network.clearBrowserCookies",
                                where, session=session)

    async def save_back(self) -> int:
        async with self._lock:
            return await self._save_back()

    async def _save_back(self) -> int:
        """Before the browser stops: give the vault the renewed session of each linked site the owner used signed
        in. A site never opened in this run, or seen on its sign-in page, is left alone: the owner signed out or the
        session ended, and writing that over the vault would throw away a session the AI still uses."""
        vault = self.deps.vault()
        if vault is None or self._run is None or not self._site_login:
            return 0
        linked: dict = {}
        for site, info in self._site_login.items():
            linked.setdefault(info["id"], set()).add(site)
        cookies = None
        saved = 0
        for lid, sites in sorted(linked.items()):
            # Every site linked to this sign-in must have loaded signed in, and none signed out.
            states = {self._site_state.get(s) for s in sites}
            if "out" in states or "in" not in states:
                continue
            if cookies is None:
                cookies = login_vault.from_browser(await self._context_cookies())
            # Only the sites linked to THIS sign-in: another site in the jar may hold a different account.
            mine = [c for c in cookies if login_vault.site_of(c["domain"]) in sites]
            if mine and await asyncio.to_thread(vault.store.get, lid):
                if await asyncio.to_thread(vault.save_browser_cookies, lid, mine, sites):
                    saved += 1
                else:
                    print(f"{_LOG} kept the stored copy of {lid}: with its other sites it would pass the cookie limit",
                          file=sys.stderr)
        return saved

    async def save_preview(self, tab_id: str = "") -> dict:
        tab = self._tabs.get(tab_id) or self._tabs.get(self._active)
        site = self._site(tab)
        if self._run is None or tab is None:
            raise PanelError("not_running", localefmt.chu("Trình duyệt chưa bật.", "The browser is not running."))
        if not site:
            raise PanelError("no_site", localefmt.chu("Mở một trang web trước rồi mới lưu đăng nhập.",
                                                      "Open a website first, then save the sign-in."))
        counts: dict = {}
        for c in login_vault.from_browser(await self._context_cookies()):
            s = login_vault.site_of(c["domain"])
            counts[s] = counts.get(s, 0) + 1
        vault = self.deps.vault()
        matches = []
        if vault is not None:
            for row in await asyncio.to_thread(vault.store.list):
                row_sites = sorted({login_vault.site_of(d) for d in json.loads(row.get("domains") or "[]")})
                if site in row_sites:
                    matches.append({"id": row["id"], "name": row["name"], "sites": row_sites})
        linked = self._relogin.get(site) or (self._site_login.get(site) or {}).get("id", "")
        sites = [{"site": s, "count": n, "checked": s == site} for s, n in sorted(counts.items(),
                                                                                  key=lambda kv: (kv[0] != site, kv[0]))]
        if site not in counts:
            sites.insert(0, {"site": site, "count": 0, "checked": True})
        return {"site": site, "url": tab.url, "title": tab.title, "sites": sites, "matches": matches,
                "selected": linked if any(m["id"] == linked for m in matches) else "",
                "encryption": _encryption_available()}

    async def save_login(self, tab_id: str, sites: list, login_id: str = "", name: str = "") -> dict:
        tab = self._tabs.get(tab_id) or self._tabs.get(self._active)
        site = self._site(tab)
        vault = self.deps.vault()
        if self._run is None or tab is None or not site or vault is None:
            raise PanelError("not_running", localefmt.chu("Trình duyệt chưa bật.", "The browser is not running."))
        chosen = {str(s).strip().lower() for s in (sites or []) if str(s).strip()} | {site}
        cookies = [c for c in login_vault.from_browser(await self._context_cookies())
                   if login_vault.site_of(c["domain"]) in chosen]
        if login_id:
            view = await asyncio.to_thread(vault.replace_from_cookies, login_id, cookies, chosen)
        else:
            test_url = tab.url
            if login_vault.looks_signed_out(tab.url, tab.title) or not tab.url.startswith(("https://", "http://")):
                test_url = f"https://{site}/"
            view = await asyncio.to_thread(vault.create_from_cookies, name or site, cookies, test_url)
        for s in chosen:
            self._site_login[s] = {"id": view["id"], "name": view["name"]}
            self._site_state[s] = "in"
            self._relogin.pop(s, None)
        print(f"{_LOG} saved a sign-in ({len(cookies)} cookies, {len(chosen)} sites)", file=sys.stderr)
        if self._active in self._tabs:
            self._send(self._login_msg(self._tabs[self._active]))
        return view

    async def open_for_login(self, url: str, login_id: str, fresh: bool) -> None:
        """The Cookies page's "Sign in again in the Browser": drop that sign-in's cookies here, open its page."""
        vault = self.deps.vault()
        row = await asyncio.to_thread(vault.store.get, login_id) if (vault and login_id) else None
        domains = json.loads((row or {}).get("domains") or "[]")
        # No address given and no test page set: the sign-in's first site, so the button always opens something.
        first = str(domains[0]).lstrip(".") if domains else ""
        target = normalize_address(url or (row or {}).get("test_url", "") or first, search_template())
        if row and fresh and self._run is not None:
            sites = {login_vault.site_of(d) for d in domains}
            all_ck = await self._context_cookies()
            keep = [c for c in login_vault.from_browser(all_ck) if login_vault.site_of(c["domain"]) not in sites]
            await self._clear_cookies()
            await self._set_cookies(login_vault.to_browser(keep))
            for s in sites:
                self._site_login.pop(s, None)
                self._site_state.pop(s, None)
                self._relogin[s] = row["id"]
        if target:
            tab = self._tabs.get(self._active)
            if tab is not None and not tab.sleeping and tab.url in ("", "about:blank"):
                await self._navigate(tab, target)
            elif len(self._tabs) < max_tabs():
                await self._create_tab(target)
            elif tab is not None:
                await self._navigate(tab, target)

    # ---------------- downloads (spec 5.9) ----------------
    def _on_download(self, method: str, params: dict, session: str = ""):
        guid = params.get("guid", "")
        if method == "downloadWillBegin":
            self._downloads[guid] = {"name": params.get("suggestedFilename") or "download", "session": session,
                                     "brain_root": (self._viewer.brain_root if self._viewer else "") or self._last_brain}
            return None
        if method != "downloadProgress" or guid not in self._downloads:
            return None
        d = self._downloads[guid]
        state = params.get("state")
        size = max(params.get("totalBytes") or 0, params.get("receivedBytes") or 0)
        if state == "inProgress" and size > max_download_bytes() and not d.get("cancelled"):
            d["cancelled"] = True
            self._send({"type": "download", "name": d["name"], "size": int(size), "state": "too_big",
                        "limit_mb": max_download_bytes() // (1024 * 1024)})
            if self._run is not None and self._run.ext is None:
                return self._run.conn.call_quiet("Browser.cancelDownload", {"guid": guid,
                                                                            "browserContextId": self._run.context})
            return None
        if state == "canceled":
            self._downloads.pop(guid, None)
            if not d.get("cancelled"):
                self._send({"type": "download", "name": d["name"], "size": 0, "state": "cancelled"})
            return None
        if state == "completed":
            self._downloads.pop(guid, None)
            if d.get("cancelled"):          # over the limit, but it could not be stopped in time
                if self._run is not None:
                    (self._run.download_dir / guid).unlink(missing_ok=True)
                return None
            return self._store_download(guid, d)
        return None

    async def _follow_download(self, guid: str) -> None:
        """With extensions only the tab a download started in reports on it, and a link that opens a new tab closes
        that tab as the download starts. From then on the file itself says how far it is."""
        run, missing = self._run, 0
        while run is not None and self._run is run and guid in self._downloads and missing < 10:
            def look():
                for name, state in ((guid, "completed"), (f"{guid}.crdownload", "inProgress")):
                    try:
                        return state, (run.download_dir / name).stat().st_size
                    except OSError:
                        pass
                return "", 0
            state, size = await asyncio.to_thread(look)
            missing = 0 if state else missing + 1
            for step in ("inProgress", "completed") if state == "completed" else (state,):      # first the size check
                work = self._on_download("downloadProgress", {"guid": guid, "state": step, "receivedBytes": size})
                if work is not None:
                    await work
            await asyncio.sleep(0.5)
        if missing and self._run is run:
            self._on_download("downloadProgress", {"guid": guid, "state": "canceled"})

    async def _store_download(self, guid: str, d: dict) -> None:
        run = self._run
        if run is None:
            return
        src = run.download_dir / guid
        brain_root = d.get("brain_root") or ""
        if not brain_root:
            return

        def move():
            folder = browser_downloads.downloads_dir(brain_root) / localefmt.today_str()
            folder.mkdir(parents=True, exist_ok=True)
            dest = browser_downloads.unique_path(folder, browser_downloads.safe_name(d["name"]))
            shutil.move(str(src), str(dest))
            return dest, dest.stat().st_size
        try:
            dest, size = await asyncio.to_thread(move)
        except OSError as e:
            self._send({"type": "error", "code": "download_failed", "message": localefmt.chu(
                f"Không lưu được file tải về: {e}", f"Could not save the download: {e}")})
            return
        rel = Path(os.path.relpath(dest, brain_root)).as_posix()
        self._send({"type": "download", "name": dest.name, "size": size, "path": rel, "state": "done"})

    # ---------------- messages from the dashboard ----------------
    async def handle(self, viewer: Viewer, msg: dict) -> None:
        """One packet from the dashboard. Input goes through the viewer's own queue, in order; the rest runs at
        once, so answering a page dialog is never stuck behind a click the dialog is blocking."""
        if viewer is not self._viewer or not isinstance(msg, dict):
            return
        kind = msg.get("type")
        if kind == "ack":
            if msg.get("popup"):
                self._popup_ack(msg)
            else:
                self._ack(viewer, msg.get("seq"))
            return
        if kind == "pong":
            viewer.pacer.pong(msg.get("id"), time.monotonic())
            self._push()
            return
        viewer.used_at = time.monotonic()
        if kind in _INPUT_TYPES:
            viewer.inputs.put(msg)
            return
        try:
            await self._control(viewer, kind, msg)
        except PanelError as e:
            viewer.send({"type": "error", "code": e.code, "message": str(e)})
        except CdpError as e:
            viewer.send({"type": "error", "code": "cdp", "message": str(e)})

    async def _input_loop(self, viewer: Viewer) -> None:
        while True:
            msg = await viewer.inputs.get()
            try:
                await self._input(msg)
            except (CdpError, ValueError, TypeError, KeyError, OverflowError):
                continue        # a bad packet is dropped, the next one still goes through

    def _active_tab(self) -> Optional[Tab]:
        tab = self._tabs.get(self._active)
        return tab if tab is not None and tab.session and not tab.sleeping else None

    async def _input(self, msg: dict) -> None:
        tab = self._active_tab()
        if tab is None or self._run is None:
            return
        c, sid, kind = self._run.conn, tab.session, msg["type"]
        if msg.get("to") == "popup":
            popup = self._run.ext.popup if self._run.ext else None
            if popup is None:
                return
            sid = popup.session
        mods = _int(msg.get("mods"), 0, 15)
        if kind == "mouse":
            x, y = _coord(msg.get("x")), _coord(msg.get("y"))
            button = msg.get("button") if msg.get("button") in _BUTTONS else "left"
            act = {"down": "mousePressed", "up": "mouseReleased", "move": "mouseMoved"}.get(msg.get("kind"))
            if not act:
                return
            p = {"type": act, "x": x, "y": y, "modifiers": mods, "button": button if act != "mouseMoved" else
                 (button if msg.get("pressed") else "none"),
                 "buttons": _BUTTONS[button] if (act == "mousePressed" or msg.get("pressed")) else 0,
                 "clickCount": _int(msg.get("clicks"), 1, 3) if act != "mouseMoved" else 0}
            await c.call("Input.dispatchMouseEvent", p, session=sid,
                         timeout=SOFT_WAIT_S if act == "mouseMoved" else INPUT_WAIT_S)
            if act == "mouseReleased":
                self._report_focus_soon(tab)
        elif kind == "wheel":
            await c.call("Input.dispatchMouseEvent", {
                "type": "mouseWheel", "x": _coord(msg.get("x")), "y": _coord(msg.get("y")),
                "deltaX": _delta(msg.get("dx")), "deltaY": _delta(msg.get("dy")), "modifiers": mods},
                session=sid, timeout=SOFT_WAIT_S)
        elif kind == "touch":
            act = {"start": "touchStart", "move": "touchMove", "end": "touchEnd"}.get(msg.get("kind"))
            if not act:
                return
            pts = [{"x": _coord(p.get("x")), "y": _coord(p.get("y"))}
                   for p in (msg.get("points") or [])[:5] if isinstance(p, dict)]
            await c.call("Input.dispatchTouchEvent", {"type": act, "touchPoints": [] if act == "touchEnd" else pts,
                                                      "modifiers": mods}, session=sid,
                         timeout=SOFT_WAIT_S if act == "touchMove" else INPUT_WAIT_S)
            if act == "touchEnd":
                self._report_focus_soon(tab)
        elif kind == "key":
            act = {"down": "keyDown", "up": "keyUp"}.get(msg.get("kind"))
            key = str(msg.get("key") or "")[:40]
            if not act or not key:
                return
            p = {"type": act, "key": key, "code": str(msg.get("code") or "")[:40], "modifiers": mods,
                 "windowsVirtualKeyCode": _int(msg.get("key_code"), 0, 255),
                 "nativeVirtualKeyCode": _int(msg.get("key_code"), 0, 255)}
            cmds = [x for x in (msg.get("commands") or []) if x in _COMMANDS] if isinstance(msg.get("commands"), list) else []
            if cmds:
                p["commands"] = cmds
            if act == "keyDown":
                if key == "Enter" and not (mods & ~8):
                    p["text"] = p["unmodifiedText"] = "\r"
                else:
                    p["type"] = "rawKeyDown"
            await c.call("Input.dispatchKeyEvent", p, session=sid, timeout=INPUT_WAIT_S)
        elif kind == "text":
            text = str(msg.get("text") or "")[:MAX_TEXT]
            if text:
                await c.call("Input.insertText", {"text": text}, session=sid, timeout=INPUT_WAIT_S)
        elif kind == "backspace":
            for _ in range(_int(msg.get("count"), 1, MAX_BACKSPACE)):
                for act in ("rawKeyDown", "keyUp"):
                    await c.call("Input.dispatchKeyEvent", {"type": act, "key": "Backspace", "code": "Backspace",
                                                            "windowsVirtualKeyCode": 8, "nativeVirtualKeyCode": 8},
                                 session=sid, timeout=INPUT_WAIT_S)

    def _report_focus_soon(self, tab: Tab) -> None:
        """Only a phone needs it (to raise its keyboard), and never in the way of the next input."""
        if self._view["phone"]:
            self._background(self._report_focus(tab))

    async def _report_focus(self, tab: Tab) -> None:
        """Phones: after a tap, tell the dashboard whether a text field took focus, so it can raise the keyboard."""
        if self._run is None:
            return
        await asyncio.sleep(0.05)
        res = await self._run.conn.call_quiet("Runtime.evaluate", {"expression": _FOCUS_JS, "returnByValue": True},
                                              session=tab.session, timeout=3)
        value = ((res or {}).get("result") or {}).get("value")
        self._send({"type": "focus_editable", "editable": bool(value)})

    async def _control(self, viewer: Viewer, kind: str, msg: dict) -> None:
        if kind == "pause":
            viewer.paused = True
            self._idle_since = time.time()
            tab = self._tabs.get(self._active)
            if tab is not None and tab.casting:
                await self._stop_cast(tab)
            await self.close_popup()
            return
        if kind == "resume":
            viewer.paused = False
            self._idle_since = None
            if self._run is None:
                await self.ensure_started()
                self._send_hello(viewer)
                self._ensure_idle_task()
                return
            tab = self._active_tab()
            if tab is not None:
                await self._start_cast(tab)
            return
        if kind == "resize":
            mode = "mobile" if msg.get("mode") == "mobile" else "desktop"
            self._view = {"w": msg.get("w"), "h": msg.get("h"), "dpr": msg.get("dpr") or 1,
                          "phone": bool(msg.get("phone"))}
            self._mode = mode
            self._theme = "light" if msg.get("theme") == "light" else "dark"
            tab = self._active_tab()
            if tab is not None:
                await self._apply_view(tab)
                await self._start_cast(tab)
            return
        if kind == "start":
            await self.ensure_started()
            self._send_hello(viewer)
            self._ensure_idle_task()
            return
        if self._run is None:
            raise PanelError("not_running", localefmt.chu("Trình duyệt chưa bật.", "The browser is not running."))
        tab = self._tabs.get(self._active)
        if kind == "navigate":
            url = normalize_address(msg.get("url"), search_template())
            if not url:
                raise PanelError("bad_url", localefmt.chu(
                    "Chỉ mở được địa chỉ web (http, https).", "Only web addresses (http, https) can be opened."))
            if self._run.ext is not None and on_this_machine(url):
                raise PanelError("this_machine", localefmt.chu(
                    "Khi có tiện ích đang bật, trình duyệt không mở địa chỉ trên chính máy chạy Javis, để tiện ích "
                    "không với tới được. Cần mở thì tắt hết tiện ích, tắt trình duyệt rồi bật lại.",
                    "While an extension is on, the browser does not open addresses on the machine that runs Javis, so "
                    "that no extension can reach them. To open one, turn every extension off, then stop the browser "
                    "and start it again."))
            if tab is None:
                await self._create_tab(url)
            else:
                await self._navigate(tab, url)
        elif kind in ("back", "forward") and tab is not None and tab.session:
            h = await self._run.conn.call("Page.getNavigationHistory", session=tab.session)
            idx = h.get("currentIndex", 0) + (-1 if kind == "back" else 1)
            entries = h.get("entries") or []
            if 0 <= idx < len(entries):
                await self._run.conn.call("Page.navigateToHistoryEntry", {"entryId": entries[idx]["id"]},
                                          session=tab.session)
        elif kind == "reload" and tab is not None:
            if tab.crashed or not tab.session:
                await self._replace_crashed(tab)
            else:
                await self._run.conn.call("Page.reload", session=tab.session)
        elif kind == "stop" and tab is not None and tab.session:
            await self._run.conn.call_quiet("Page.stopLoading", session=tab.session)
        elif kind == "tab_new":
            if len(self._tabs) >= max_tabs():
                raise PanelError("tab_limit", self._tab_limit_text())
            free = mem_available_mb()
            if free is not None and free < MIN_FREE_MB:
                raise PanelError("low_memory", localefmt.chu(
                    f"Máy chỉ còn khoảng {free} MB RAM trống, không mở thêm tab.",
                    f"Only about {free} MB of RAM is free; no new tab."))
            url = normalize_address(msg.get("url") or "about:blank", search_template()) or "about:blank"
            await self._create_tab(url)
        elif kind == "tab_close":
            await self._close_tab(str(msg.get("tab") or ""))
        elif kind == "tab_switch":
            tid = str(msg.get("tab") or "")
            if tid in self._tabs and tid != self._active:
                await self._activate(tid)
                self._send_tabs()
        elif kind == "dialog_answer":
            entry = self._dialogs.pop(str(msg.get("id") or ""), None)
            if entry is not None:
                await self._run.conn.call_quiet("Page.handleJavaScriptDialog", {
                    "accept": bool(msg.get("accept")), "promptText": str(msg.get("text") or "")[:MAX_TEXT]},
                    session=entry[1])
        elif kind == "extension_press":
            await self.press_extension(str(msg.get("id") or ""))
        elif kind == "popup_close":
            await self.close_popup()
        elif kind == "copy_request" and tab is not None and tab.session:
            res = await self._run.conn.call_quiet("Runtime.evaluate", {"expression": _SELECTION_JS,
                                                                       "returnByValue": True}, session=tab.session)
            text = str(((res or {}).get("result") or {}).get("value") or "")[:MAX_COPY]
            viewer.send({"type": "copy", "text": text})
        elif kind == "open":
            await self.open_for_login(str(msg.get("url") or "")[:MAX_URL], str(msg.get("login_id") or ""),
                                      bool(msg.get("fresh")))

    async def _navigate(self, tab: Tab, url: str) -> None:
        if tab.sleeping:
            tab.url = url
            await self._wake(tab)
            return
        if not tab.session:
            return
        tab.crashed = False
        # Page.navigate answers only once the site responds. Awaited here it would hold up the viewer's packets
        # behind a slow site (frame acks, Stop, tab switches, dialog answers), so it runs on its own.
        self._background(self._navigate_call(tab.session, url))

    async def _navigate_call(self, session: str, url: str) -> None:
        run = self._run
        if run is None:
            return
        try:
            res = await run.conn.call("Page.navigate", {"url": url}, session=session)
        except CdpError:
            return      # the tab closed or the site never answered: the page's own loading state says enough
        err = str(res.get("errorText") or "")
        if err and err != "net::ERR_ABORTED":
            self._send({"type": "notice", "code": "nav_error", "message": localefmt.chu(
                f"Không mở được trang ({err}).", f"The page did not open ({err}).")})

    async def _replace_crashed(self, tab: Tab) -> None:
        """A tab whose renderer died: open its address in a fresh target at the same place in the strip."""
        sleeper = Tab(id=self._new_sleeper_id(), url=tab.url or "about:blank", title=tab.title, sleeping=True)
        # Swap first, close after: the close event then finds nothing to drop.
        self._tabs = {(sleeper.id if k == tab.id else k): (sleeper if k == tab.id else v)
                      for k, v in self._tabs.items()}
        if tab.session:
            self._sessions.pop(tab.session, None)
        self._active = sleeper.id
        await self._run.conn.call_quiet("Target.closeTarget", {"targetId": tab.id})
        await self._wake(sleeper)

    def _tab_limit_text(self) -> str:
        n = max_tabs()
        return localefmt.chu(f"Đã đủ {n} tab, đóng bớt rồi mở lại.", f"{n} tabs are open, the most allowed. "
                                                                     "Close one, then try again.")


def _encryption_available() -> bool:
    try:
        import secrets_store
        return bool(secrets_store.encryption_available())
    except Exception:  # noqa: BLE001
        return False


def _int(v, low: int, high: int) -> int:
    try:
        return max(low, min(high, int(v)))
    except (TypeError, ValueError, OverflowError):     # OverflowError: 1e999 in the packet parses as infinity
        return low


def _coord(v) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise ValueError("coordinate") from None
    if not (0 <= f <= 20000):
        raise ValueError("coordinate out of range")
    return f


def _delta(v) -> float:
    try:
        return max(-5000.0, min(5000.0, float(v)))
    except (TypeError, ValueError):
        return 0.0


# The element with focus, through shadow roots: is it somewhere the owner can type? A frame from another site
# answers for itself only through its own session, so a focused <iframe> counts as "maybe" (raise the keyboard).
_FOCUS_JS = r"""(() => {
  let e = document.activeElement;
  while (e && e.shadowRoot && e.shadowRoot.activeElement) e = e.shadowRoot.activeElement;
  if (!e) return false;
  if (e.isContentEditable || e.tagName === 'TEXTAREA' || e.tagName === 'IFRAME') return true;
  if (e.tagName !== 'INPUT') return false;
  const t = (e.type || 'text').toLowerCase();
  return !['button','checkbox','radio','submit','reset','file','image','range','color','hidden'].includes(t);
})()"""

# What the owner selected: text in a field (never a password field), else the page selection.
_SELECTION_JS = r"""(() => {
  let e = document.activeElement;
  while (e && e.shadowRoot && e.shadowRoot.activeElement) e = e.shadowRoot.activeElement;
  if (e && (e.tagName === 'TEXTAREA' || e.tagName === 'INPUT') && (e.type || '').toLowerCase() !== 'password'
      && typeof e.selectionStart === 'number' && e.selectionEnd > e.selectionStart)
    return e.value.slice(e.selectionStart, e.selectionEnd);
  return String(window.getSelection() || '');
})()"""


PANEL: Optional[BrowserPanel] = None


def current() -> Optional[BrowserPanel]:
    return PANEL
