"""
MCP client của Javis - để MỌI bộ não (API/OAuth lẫn hub) dùng được MCP.
v2: SESSION POOL sống lâu giữa các tin nhắn (hết cảnh mỗi tool call mở session mới),
thêm transport stdio (MCP local như javis-zalo, webcake-landing-mcp) và
"internal" (cầu nối Python nội bộ như botcake_mcp).

3 transport:
- http/sse : Streamable HTTP JSON-RPC 2.0, giữ Mcp-Session-Id, httpx client sống lâu.
- stdio    : spawn subprocess, NDJSON JSON-RPC qua stdin/stdout (Windows: .cmd chạy qua cmd.exe /c).
- internal : gọi thẳng module Python trong repo (registry _INTERNAL).

Lỗi 1 lần → đóng session, dựng lại, retry ĐÚNG 1 lần rồi mới trả "ERROR: ...".
"""
import asyncio
import itertools
import hashlib
import importlib
import json
import os
import re
import signal
import shutil
import subprocess
import sys
import time
from collections import deque
from pathlib import Path

import httpx

import child_env
import mcp_orphans
import tool_images
import winproc


def _owner_tz_env(own_env) -> dict:
    """`TZ` for a local MCP server: the timezone the owner picked in Settings (0.443.0).

    A POS or chat MCP that works out "today" by itself reads the process clock, and on a VPS that is UTC, so "orders
    today" asked at 6am in Vietnam returned yesterday's. Handing it the owner's timezone makes the server's own idea
    of a day match Javis's. A connector that sets its own `TZ` keeps it. Not on Windows: its C runtime reads `TZ` in
    the POSIX "EST5EDT" form and would misread an IANA name, which is worse than the machine's local time.
    """
    if os.name == "nt" or "TZ" in (own_env or {}):
        return {}
    try:
        import localefmt
        name = localefmt.valid_tz(localefmt.ten_tz())
    except Exception:       # noqa: BLE001 - a missing setting must never stop an MCP from starting
        return {}
    return {"TZ": name} if name else {}

PROTOCOL = "2025-06-18"
# _IDLE_TTL PHẢI LỚN HƠN connect_health.HEALTH_INTERVAL (600). Khi hai số bằng nhau,
# session vừa bị dọn xong ngay trước mỗi vòng quét sức khoẻ → vòng nào cũng spawn server
# stdio mới (uvx còn đi hỏi PyPI mỗi lần). Đặt TTL > interval thì chính vòng quét giữ
# session ấm: một tiến trình sống lâu thay vì đẻ mới mỗi 10 phút. Vụ VPS Hostinger
# 15/08: 100 tiến trình mcp-google-sheets, ăn 6,9 GB RAM.
_IDLE_TTL = 900          # đóng session không dùng > 15 phút
# A tools/list answer is reused this long on the same live session (2026-11-09). The hub keeps one tool list per mode,
# plugin set, bot or coding session, and each of those refreshed every 60 s by asking EVERY server for its whole tool
# list again and parsing it on the event loop: /health/loop showed `mcp_client _rpc < list_tools` 6 times in half an
# hour, up to 1.37 s. A server's tools change when its process or config changes, both of which give a new session,
# or when it says so (`notifications/tools/list_changed`). The health check and the Test button still ask for real.
_TOOLS_TTL = 600
_DOWN_TTL = 60           # nguồn vừa khởi động hỏng: trả lỗi ngay trong chừng này giây (SessionPool.call_tool)
_INTERNAL = {"botcake": "botcake_mcp", "substack": "substack_mcp",   # transport internal → tên module
             "http_api": "http_api_mcp",
             # Google's own Workspace MCP servers, nine of them behind one sign-in (google_workspace_mcp.py).
             "google_workspace": "google_workspace_mcp"}

_DIAL_SONG_SONG = 8      # số connection dò tool CÙNG LÚC (đừng để npx nổ ra 30 tiến trình)
# The start-up warm pass opens fewer sessions at once than a chat turn's dial (2026-11-13). Nobody waits for that
# pass, and it runs while the server is still starting: eight `npx` / `uvx` processes starting together, each a Node
# or Python runtime plus a package install when its cache is cold, took a small VPS's disk and memory exactly when
# the server had its first requests to answer (owner: "right after an update the hub is flooded and the server
# drops"). JAVIS_MCP_WARM_PARALLEL overrides it.
_WARM_SONG_SONG = "3"
_DIAL_TRAN = "20"        # giây - trần dò tool CHO MỖI connection (0 = không giới hạn)
_WARM_TRAN = "180"       # giây - trần cho vòng LÀM NÓNG lúc khởi động (xem tran_warm)
# Seconds the MCP handshake of a stdio server may take, measured by the session itself (not by
# whoever is waiting for it). A cold start, when npx has no installed copy of the package yet,
# includes the whole download, so it gets the longer budget. See McpStdioSession.ensure_init.
_INIT_TIMEOUT = "90"
_INSTALL_TIMEOUT = "300"


def _env_seconds(name, default):
    try:
        v = float(os.getenv(name, default))
    except (TypeError, ValueError):
        v = float(default)
    return v if v > 0 else float(default)


def _consume_task_error(task):
    """Done-callback: mark a background task's exception as retrieved (no asyncio warning)."""
    if not task.cancelled():
        task.exception()


def sanitize_fn(name):
    """Tên function gửi cho model phải khớp ^[a-zA-Z0-9_-]{1,64}$."""
    return re.sub(r"[^a-zA-Z0-9_-]", "_", name)[:64]


def _mk_fn(ns, tool, route):
    """fn <=64 ký tự nhưng KHÔNG để namespace dài nuốt mất tên tool (cắt thô 64 làm mọi tool
    của 1 connection trùng nhau): giữ nguyên tên tool, cắt namespace + hash 4 ký tự; vẫn trùng
    (đã có trong route) thì thêm hậu tố số."""
    t = re.sub(r"[^a-zA-Z0-9_-]", "_", str(tool))
    n = re.sub(r"[^a-zA-Z0-9_-]", "_", str(ns))
    fn = f"{n}__{t}"
    if len(fn) > 64:
        h = hashlib.md5(n.encode("utf-8")).hexdigest()[:4]
        keep = max(4, 64 - len(t) - 2 - 4)
        fn = f"{n[:keep]}{h}__{t}"[:64]
    base, i = fn, 2
    while fn in route:
        suf = f"_{i}"
        fn = base[:64 - len(suf)] + suf
        i += 1
    return fn


def _format_result(res):
    """Bóc JSON-RPC response thành text kết quả (giữ đúng hành vi bản cũ)."""
    if "error" in (res or {}):
        return "ERROR: " + json.dumps(res["error"], ensure_ascii=False)[:500]
    result = (res or {}).get("result") or {}
    texts = []
    for c in (result.get("content") or []):
        if isinstance(c, dict):
            if c.get("type") == "text":
                texts.append(c.get("text", ""))
            else:
                # An image during a model's call goes into the brain and shows in the chat (tool_images.py).
                note = tool_images.note_for(c)
                texts.append(note if note is not None else json.dumps(c, ensure_ascii=False))
    out = "\n".join(t for t in texts if t)
    if result.get("isError"):
        return "ERROR: " + (out or "tool error")
    return out or json.dumps(result, ensure_ascii=False)[:2000]


class McpHttpError(Exception):
    """Máy chủ MCP trả mã HTTP lỗi (401, 5xx...). Là LỖI THẬT, không phải kết quả rỗng.

    Vì sao phải là ngoại lệ chứ không phải một dict lặng lẽ: cả hệ thống phía trên đọc
    "có ném lỗi không" để quyết định dựng lại phiên, đánh dấu nguồn thiếu, và tô đỏ đèn
    sức khoẻ. Nuốt mã lỗi HTTP rồi trả danh sách tool rỗng là biến một sự cố ồn ào thành
    một sự cố CÂM - xem `_la_phien_chet` để biết cái giá đã trả.
    """


# Máy chủ nói "phiên của anh không còn": chuẩn Streamable HTTP quy định 404 cho phiên đã bị
# xoá, nhưng SDK TypeScript (thứ phần lớn máy chủ MCP dùng) lại trả 400 kèm câu có chữ session.
_PHIEN_CHET_HINTS = ("session not found", "no valid session", "session expired",
                     "invalid session", "session id", "mcp-session-id", "session has expired")


# ============================================================
# HTTP (Streamable HTTP) - client sống lâu, giữ Mcp-Session-Id
# ============================================================
class McpHttpSession:
    def __init__(self, url, headers=None):
        self.url = url
        self.base_headers = dict(headers or {})
        self.session_id = None
        self._id = 0
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(60, connect=10))
        self._init_done = False
        self._lock = asyncio.Lock()

    def _hdr(self):
        h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        h.update(self.base_headers)
        if self.session_id:
            h["Mcp-Session-Id"] = self.session_id
            h["MCP-Protocol-Version"] = PROTOCOL
        return h

    def _la_phien_chet(self, r) -> bool:
        """Mã lỗi này có nghĩa "bắt tay lại đi" chứ không phải "hỏng thật" không?

        Đây là chỗ đã gây ra vụ 03/09/2026 (Pancake POS "Làng Chài Xưa"): máy chủ MCP có
        quyền XOÁ PHIÊN bất cứ lúc nào - hết hạn, họ deploy lại, hoặc bộ cân tải đưa ta
        sang máy khác - và chuẩn quy định lúc đó máy chủ trả 404 còn CLIENT PHẢI TỰ BẮT TAY
        LẠI. Javis trước đây không hề đọc mã HTTP, nên 404 kèm thân JSON-RPC được `r.json()`
        nuốt gọn thành một phản hồi bình thường, `tools/list` trả `[]` mà KHÔNG ném lỗi.

        Hậu quả dây chuyền, không có lấy một dòng lỗi ở đâu:
          - `SessionPool._retry` chỉ dựng lại phiên khi có NGOẠI LỆ → phiên chết nằm lại
            trong pool, và mỗi lần dùng lại được gia hạn `last` nên vòng quét phiên rảnh
            (15 phút) không bao giờ dọn tới, chừng nào người dùng còn thử lại.
          - `discover_resolved` thấy 0 tool thì `continue`, KHÔNG ghi vào `bo_qua` → hub
            tưởng vòng dò đủ, đóng băng danh sách thiếu nguồn suốt 60 giây.
          - `connect_health` thấy không có ngoại lệ → `ok=True, tools=0` → trang Ứng dụng
            chấm XANH ghi "Hoạt động bình thường (0 công cụ)", `javis_connections` báo "ổn".
        Đúng cảnh chủ repo gặp nhiều lần: kết nối xanh, quyền đủ, mà không bộ não nào tìm ra
        một tool POS nào, rồi "để 15-20 phút tự hết" - chính là lúc phiên chết bị dọn.
        """
        if not self.session_id:
            return False          # chưa cầm phiên nào thì 404 là URL sai, không phải phiên chết
        if r.status_code == 404:
            return True
        if r.status_code != 400:
            return False
        return any(h in (r.text or "").lower() for h in _PHIEN_CHET_HINTS)

    @staticmethod
    def _tom_tat_loi(r) -> str:
        """Câu lỗi ngắn cho người đọc: ưu tiên message trong thân JSON-RPC, không thì thân thô."""
        try:
            obj = r.json()
            msg = ((obj or {}).get("error") or {}).get("message")
            if msg:
                return str(msg)[:300]
            # Some servers answer a refused call with an HTTP error code AND a tool result (Google Maps: 400 with
            # {"result": {"isError": true, "content": [{"text": "API key not valid..."}]}}): the sentence is in there.
            res = (obj or {}).get("result")
            if isinstance(res, dict) and res.get("isError"):
                msg = " ".join(str(c.get("text") or "") for c in res.get("content") or []
                               if isinstance(c, dict)).strip()
                if msg:
                    return msg[:300]
        except Exception:
            pass
        return (r.text or "").strip()[:300]

    async def _bat_tay(self):
        """initialize + notifications/initialized. KHÔNG tự giữ khoá, KHÔNG tự làm mới phiên.

        Chỉ đánh dấu `_init_done` khi initialize THẬT SỰ thành công. Bản cũ đánh dấu vô điều
        kiện, nên một lần initialize trả lỗi (key sai, máy chủ 5xx lúc khởi động) là phiên đó
        mang cờ "đã bắt tay" suốt đời và mọi lượt sau đều gửi đi trong vô vọng.
        """
        res = await self._rpc("initialize", {
            "protocolVersion": PROTOCOL, "capabilities": {},
            "clientInfo": {"name": "javis-os", "version": "1.0"},
        }, cho_lam_moi=False)
        if isinstance(res, dict) and res.get("error"):
            raise McpHttpError("initialize lỗi: "
                               + json.dumps(res["error"], ensure_ascii=False)[:300])
        await self._rpc("notifications/initialized", notify=True, cho_lam_moi=False)
        self._init_done = True

    async def _lam_moi_phien(self, sid_cu):
        """Bắt tay lại sau khi máy chủ báo phiên chết.
        `sid_cu` là phiên lúc gặp lỗi: người khác đã làm mới trước thì thôi, khỏi bắt tay hai lần."""
        async with self._lock:
            if self._init_done and self.session_id != sid_cu:
                return
            self.session_id = None
            self._init_done = False
            await self._bat_tay()

    async def _rpc(self, method, params=None, notify=False, cho_lam_moi=True):
        self._id += 1
        msg = {"jsonrpc": "2.0", "method": method}
        if not notify:
            msg["id"] = self._id
        if params is not None:
            msg["params"] = params
        r = await self._client.post(self.url, headers=self._hdr(), json=msg)
        sid = r.headers.get("mcp-session-id")
        if sid:
            self.session_id = sid
        if r.status_code >= 400:
            # `cho_lam_moi` tắt trong lúc đang bắt tay - nếu không thì initialize gặp 404 sẽ
            # gọi lại chính mình, và `_lam_moi_phien` đợi cái khoá mà `ensure_init` đang giữ.
            if cho_lam_moi and self._la_phien_chet(r):
                await self._lam_moi_phien(self.session_id)
                return await self._rpc(method, params, notify=notify, cho_lam_moi=False)
            raise McpHttpError(f"HTTP {r.status_code}: {self._tom_tat_loi(r)}")
        if notify:
            return None
        ct = (r.headers.get("content-type") or "").lower()
        if "text/event-stream" in ct:
            for line in (r.text or "").splitlines():
                line = line.strip()
                if line.startswith("data:"):
                    try:
                        obj = json.loads(line[5:].strip())
                    except json.JSONDecodeError:
                        continue
                    if obj.get("id") == msg.get("id"):
                        return obj
            return {}
        try:
            return r.json()
        except Exception:
            return {"error": {"code": r.status_code, "message": (r.text or "")[:300]}}

    async def ensure_init(self):
        async with self._lock:
            if self._init_done:
                return
            await self._bat_tay()

    async def list_tools(self):
        await self.ensure_init()
        res = await self._rpc("tools/list")
        return ((res or {}).get("result") or {}).get("tools", []) or []

    async def call_tool(self, name, arguments):
        await self.ensure_init()
        res = await self._rpc("tools/call", {"name": name, "arguments": arguments or {}})
        return _format_result(res)

    async def close(self):
        try:
            await self._client.aclose()
        except Exception:
            pass


# ============================================================
# stdio - subprocess NDJSON (Windows-first)
# ============================================================
def npx_node_argv(resolved) -> list | None:
    """`npx.cmd` -> `[node.exe, npx-cli.js]` of the same Node install, so Windows never routes npx through cmd.exe.

    Why (#898, item 2): `cmd.exe /c "C:\\Program Files\\nodejs\\npx.cmd" --user-data-dir "C:\\My Javis\\x"` loses its
    quotes: when the command line after /c starts with a quote, cmd strips the first and the last one, and the
    connector died with "'C:\\Program' is not recognized". The default Node install lives in "Program Files", so
    any argument with a space broke. cmd also expands `% ^ & |` in arguments. zalo_cli.npx_command does the same.
    None when `resolved` is not npx.cmd or the npm CLI is not where Node ships it: the caller keeps cmd.exe.
    """
    p = Path(str(resolved))
    if p.name.lower() not in ("npx.cmd", "npx.bat"):
        return None
    candidates = [p.parent / "node.exe"]
    found = shutil.which("node")
    if found:
        candidates.append(Path(found))
    for node in candidates:
        cli = node.parent / "node_modules" / "npm" / "bin" / "npx-cli.js"
        if node.is_file() and cli.is_file():
            return [str(node), str(cli)]
    return None


# Sessions being closed, by connection id: the session that replaces one waits for its process to end (at most this
# many seconds; killing the tree on a loaded Windows machine was measured at 26.7).
_ENDING: dict = {}
_OLD_PROCESS_WAIT = 30.0


class McpStdioSession:
    def __init__(self, command, args=None, env=None, label="", key=""):
        self.command = command
        # Pool key (connection id): the process is written down under it (mcp_orphans), so the
        # next server lifetime can reap it if this one dies without closing it.
        self.key = str(key or "")
        self._closed = False
        self._gone = asyncio.Event()  # set once `close()` has seen the process end
        self.args = list(args or [])
        self.env = {k: str(v) for k, v in (env or {}).items() if v is not None}
        self.label = label or command
        self.proc = None
        self._id = 0
        self.tools_changed = False    # the server sent notifications/tools/list_changed since the last tools/list
        self._lock = asyncio.Lock()   # NDJSON tuần tự - serialize request/response
        # 50 dòng: traceback Python lồng nhau (uvx crash lúc import) dễ vượt 20 dòng,
        # mà dòng NGUYÊN NHÂN nằm cuối cùng - thiếu chỗ chứa là mất đúng dòng đó.
        self._stderr = deque(maxlen=50)
        self._stderr_task = None
        self._init_done = False
        self._init_task = None
        self._cold_start = False
        # Result of the npx cache check before the last spawn (npx_cache.prepare): decides the
        # handshake budget and which npx folder this session claims while it starts.
        self.npx_check = {}
        # Why the last handshake of this session failed ("" = none failed). A later attempt that
        # is still starting is then not a first download, and health reports this error instead.
        self.last_init_error = ""

    def is_starting(self):
        """The handshake is still running: process spawned, `initialize` not answered yet."""
        return self._init_task is not None and not self._init_task.done()

    def _argv(self):
        # Tìm cả trong Scripts/bin của venv Javis: uvx/uv cài theo requirements nằm ở đó
        # (PATH hệ thống thường không có) → connector PyPI (uvx ...) chạy được out-of-the-box.
        venv_bin = str(Path(sys.executable).parent)
        search = venv_bin + os.pathsep + os.environ.get("PATH", "")
        resolved = shutil.which(self.command, path=search) or self.command
        args = self.args
        import npx_cache
        if npx_cache.online_pending(self._online_key()):
            # The last start failed on npm's stale cached package list (#2273): this one asks the registry again.
            args = npx_cache.online_args(args)
        # CreateProcess không chạy .cmd/.bat trực tiếp (npx trên Windows là npx.cmd)
        if str(resolved).lower().endswith((".cmd", ".bat")):
            direct = npx_node_argv(resolved)
            if direct:
                return direct + args
            return ["cmd.exe", "/c", resolved] + args
        return [resolved] + args

    def _online_key(self) -> str:
        """Who `npx_cache.want_online` remembers: the connection, or the command line when there is none. Kept on the
        module, not on this object: the pool replaces a session whose handshake failed."""
        return getattr(self, "key", "") or (str(self.command) + " " + " ".join(str(a) for a in self.args))

    async def _drain_stderr(self):
        try:
            while self.proc and self.proc.stderr:
                line = await self.proc.stderr.readline()
                if not line:
                    return
                self._stderr.append(line.decode("utf-8", "replace").rstrip())
        except Exception:
            pass
        finally:
            # The pipe closed: the process ended (or was closed by us). Whoever keeps state per process is told now
            # instead of finding out at its next call (2026-11-10: the Zalo read loop restarts javis-zalo at once).
            for fn in list(STDIO_EXIT_LISTENERS):
                try:
                    fn(self.key)
                except Exception as e:      # noqa: BLE001 - a listener must never break the session
                    print(f"[mcp stdio exit] listener: {type(e).__name__}: {e}", file=sys.stderr)

    def alive(self):
        return self.proc is not None and self.proc.returncode is None

    def single_socket_home(self) -> str:
        """The isolated HOME of a Zalo `mcp start` session ("" for every other server): one account, one socket."""
        home = str(self.env.get("HOME") or "")
        words = [str(a) for a in self.args]
        if not home or "zalo" not in " ".join(words).lower():
            return ""
        return home if any(words[i] == "mcp" and words[i + 1] == "start" for i in range(len(words) - 1)) else ""

    def stderr_lines(self) -> list:
        return list(self._stderr)

    # asyncio mặc định trần StreamReader 64KB MỖI DÒNG - tools/list của workspace-mcp là MỘT
    # dòng NDJSON vài trăm KB nên readline() nổ LimitOverrun (đội lốt ValueError). Nới hẳn 16MB.
    _STREAM_LIMIT = 16 * 1024 * 1024

    async def _wait_for_the_old_process(self):
        """When this session replaces another one of the same connection, let that process end first. The kill runs in a
        worker thread (it can take half a minute on Windows), so without this both would run side by side: two
        processes on one Zalo sign-in, or on one browser profile, push each other out."""
        old = [s for s in _ENDING.get(self.key, ()) if s is not self] if self.key else []
        if old:
            waits = [asyncio.ensure_future(s._gone.wait()) for s in old]
            _, late = await asyncio.wait(waits, timeout=_OLD_PROCESS_WAIT)
            for w in late:
                w.cancel()

    async def start(self):
        if self._closed:
            raise ConnectionError("phiên đã đóng")
        await self._wait_for_the_old_process()
        # First stdio start of this server lifetime: kill what an earlier lifetime left running
        # (crash, kill -9, updater). Two live `mcp start` for one Zalo account and Zalo feeds only
        # one of them - the bot reads the other and goes silent (2026-10-13). See mcp_orphans.
        try:
            await asyncio.to_thread(mcp_orphans.reap_all)
        except Exception as e:      # noqa: BLE001 - cleanup must never block a session
            print(f"[mcp orphans] {type(e).__name__}: {e}", file=sys.stderr)
        # A Zalo account allows ONE live socket: any other `mcp start` on this connection's own HOME, from whatever
        # lifetime, would evict the one we are about to start (0.283.0, see mcp_orphans.reap_same_home).
        if self.single_socket_home():
            try:
                await asyncio.to_thread(mcp_orphans.reap_same_home, self.single_socket_home())
            except Exception as e:      # noqa: BLE001
                print(f"[mcp orphans] {type(e).__name__}: {e}", file=sys.stderr)
        # No credential from the server's environment reaches a third-party server (child_env, after Harness2#37);
        # a key this connection needs is in its own env, added back here.
        env = child_env.for_mcp()
        env.update(_owner_tz_env(self.env))
        env.update(self.env)
        _withheld = child_env.withheld_from_mcp(given=self.env)
        if _withheld:
            print(f"[mcp] {self.label}: not passing {', '.join(_withheld[:8])} from the server's environment; set it "
                  "in this connection's env if the server needs it", file=sys.stderr)
        kwargs = {}
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        else:
            # Nhóm tiến trình RIÊNG cho cả cây con - xem docstring _kill_tree (vụ 15/08:
            # uvx bị kill nhưng server thật thành mồ côi, 96 tiến trình ăn hết RAM VPS).
            kwargs["start_new_session"] = True
        self.proc = await asyncio.create_subprocess_exec(
            *self._argv(), stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE, env=env, limit=self._STREAM_LIMIT, **kwargs)
        self._stderr_task = asyncio.ensure_future(self._drain_stderr())
        if self._closed:
            # Closed WHILE the process was being created: `close()` saw no process to kill, and
            # the pool has already dropped this object, so nobody would ever close it again.
            await asyncio.to_thread(self._kill_tree)
            raise ConnectionError("phiên đã đóng")
        mcp_orphans.record(self.key, self.proc.pid, self.args)

    def _err_tail(self, n=8, cap=900):
        lines = [l for l in self._stderr if l.strip()]
        if not lines:
            return ""
        tail = " | ".join(lines[-n:])
        # Traceback Python để NGUYÊN NHÂN ở dòng CUỐI (vd "ModuleNotFoundError: ...").
        # Cắt từ đầu như trước là giữ đúng phần vô dụng (đường dẫn cache dài của uv)
        # và vứt đúng dòng người ta cần → phải giữ ĐUÔI.
        return tail if len(tail) <= cap else "..." + tail[-cap:]

    async def _doi_stderr_xong(self):
        # Process vừa chết: _drain_stderr chạy bất đồng bộ nên tại thời điểm này có thể
        # CHƯA đọc hết traceback. Đợi nó tới EOF (process chết thì EOF tới ngay) rồi hãy
        # dựng thông báo lỗi, không thì chụp được log dở dang.
        try:
            await asyncio.wait_for(self.proc.wait(), timeout=1.0)
        except Exception:
            pass
        if self._stderr_task:
            try:
                await asyncio.wait_for(asyncio.shield(self._stderr_task), timeout=0.5)
            except Exception:
                pass

    async def _rpc(self, method, params=None, notify=False, timeout=120):
        if not self.alive():
            # ConnectionError = lỗi TRƯỚC khi gửi request → pool được phép retry cả tool ghi
            raise ConnectionError(f"process chết ({self._err_tail() or 'không rõ lý do'})")
        self._id += 1
        msg = {"jsonrpc": "2.0", "method": method}
        if not notify:
            msg["id"] = self._id
        if params is not None:
            msg["params"] = params
        line = (json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8")
        self.proc.stdin.write(line)
        await self.proc.stdin.drain()
        if notify:
            return None
        deadline = time.time() + timeout
        while True:
            remain = deadline - time.time()
            if remain <= 0:
                raise TimeoutError(f"tool không phản hồi sau {timeout}s")
            raw = await asyncio.wait_for(self.proc.stdout.readline(), timeout=remain)
            if not raw:
                await self._doi_stderr_xong()
                raise RuntimeError(f"process đóng stdout ({self._err_tail() or 'exit?'})")
            raw = raw.decode("utf-8", "replace").strip()
            if not raw:
                continue
            try:
                obj = json.loads(raw)
            except json.JSONDecodeError:
                continue   # noise (log npx...) → bỏ qua
            if obj.get("id") == msg["id"]:
                return obj
            if obj.get("method") == "notifications/tools/list_changed":
                self.tools_changed = True   # the pool's cached tool list is stale (SessionPool.cached_tools)
            # notification/request từ server → bỏ qua (Javis không hỗ trợ sampling)

    async def ensure_init(self):
        """Run the MCP handshake once per process, in a task of its own.

        The first start of an `npx -y` / `uvx` server includes the package download, which can
        take longer than the 20 s a chat turn waits for one source (`tran_dial`). The handshake
        used to run inside the caller's coroutine: a caller that gave up cancelled it, and the
        discovery timeout then closed the session, which is a SIGKILL on the whole process tree
        in the middle of `npm install`. That left a half-extracted npx folder that npx later
        treats as installed (2026-10-13, mcp-server-gsc: MODULE_NOT_FOUND on every start).
        In its own task the handshake survives a caller that stops waiting, the next caller
        waits on the same task, and the session's own timeout still bounds a server that
        never answers.
        """
        if self._init_done:
            return
        task = self._init_task
        if task is None or task.done():
            task = self._init_task = asyncio.ensure_future(self._initialize())
            task.add_done_callback(_consume_task_error)
        await asyncio.shield(task)

    async def _initialize(self):
        async with self._lock:
            if self._init_done:
                return
            import npx_cache
            guarded = npx_cache.package_specs(self.command, self.args) is not None
            if not self.alive():
                left = npx_cache.start_wait(self._online_key()) if guarded else 0
                if left > 0:
                    # The last starts of this npx connector failed: do not run npx (and download the package) again
                    # on every caller's retry. See npx_cache.START_WAITS.
                    import localefmt
                    mins = int(left // 60) + 1
                    self.last_init_error = localefmt.chu(
                        f"Kết nối này vừa khởi động hỏng; Javis tự thử lại sau {mins} phút. Bấm kiểm tra, lưu lại kết "
                        "nối hoặc đăng nhập lại để thử ngay.",
                        f"This connection failed to start; next automatic try in {mins} min. Press test, save the "
                        "connection or sign in again to try now.")
                    raise RuntimeError(self.last_init_error)
                await self._check_npx_folder()
                await self.start()
            folder = self.npx_check.get("dir") if self._cold_start else None
            npx_cache.claim(folder)
            try:
                timeout = (_env_seconds("JAVIS_MCP_INSTALL_TIMEOUT", _INSTALL_TIMEOUT) if self._cold_start
                           else _env_seconds("JAVIS_MCP_INIT_TIMEOUT", _INIT_TIMEOUT))
                await self._rpc("initialize", {
                    "protocolVersion": PROTOCOL, "capabilities": {},
                    "clientInfo": {"name": "javis-os", "version": "1.0"},
                }, timeout=timeout)
                await self._rpc("notifications/initialized", notify=True)
                self._init_done = True
                self.last_init_error = ""
                npx_cache.online_done(self._online_key())
                npx_cache.start_reset(self._online_key())
            except Exception as e:
                # Never reuse a process whose handshake failed. A second `initialize` sent to the
                # same pid would keep a server that hangs at startup alive for good, reading as
                # "starting" on every discovery round. Kill it now; the next ensure_init spawns a
                # fresh process through start(), which also checks the npx folder again.
                self.last_init_error = f"{type(e).__name__}: {e}"[:300]
                await self._discard_process()
                if npx_cache.stale_metadata(" ".join(self._stderr) + " " + str(e)):
                    npx_cache.want_online(self._online_key())
                if guarded:
                    npx_cache.start_failed(self._online_key())
                raise
            finally:
                npx_cache.release(folder)

    async def _check_npx_folder(self):
        """Before a (re)start: an `npx -y` package whose first install was cut short leaves a
        folder npx reuses forever (MODULE_NOT_FOUND on every start); move it aside so npx
        installs again. Also clears the stderr tail of an earlier failed run of this session."""
        import npx_cache
        self._stderr.clear()
        env = child_env.for_mcp()
        env.update(self.env)
        try:
            self.npx_check = await asyncio.to_thread(npx_cache.prepare, self.command, self.args, env)
        except Exception as e:      # noqa: BLE001 - the check must never block a session
            self.npx_check = {"state": "error", "error": f"{type(e).__name__}: {e}"}
        self._cold_start = self.npx_check.get("state") in ("absent", "repaired")

    async def _discard_process(self):
        """Kill this session's process tree but keep the session usable for a fresh start."""
        if not self.proc:
            return
        try:
            # In a worker thread: on Windows this kills the whole process tree, which took 26.7 s on the event loop
            # of a machine under load (2026-12-06) and froze every request meanwhile.
            await asyncio.to_thread(self._kill_tree)
            await asyncio.wait_for(self.proc.wait(), timeout=5)
        except Exception:      # noqa: BLE001 - best effort, close() repeats it
            pass
        mcp_orphans.forget(self.key, self.proc.pid)

    async def list_tools(self):
        await self.ensure_init()
        async with self._lock:
            self.tools_changed = False   # a list_changed read during this request sets it again
            res = await self._rpc("tools/list", timeout=60)
        return ((res or {}).get("result") or {}).get("tools", []) or []

    async def call_tool(self, name, arguments):
        await self.ensure_init()
        async with self._lock:
            res = await self._rpc("tools/call", {"name": name, "arguments": arguments or {}}, timeout=120)
        return _format_result(res)

    def _kill_tree(self):
        """Giết CẢ CÂY tiến trình, không riêng launcher.

        start() đặt start_new_session=True nên trên POSIX pgid của nhóm == pid của child;
        killpg theo số đó quét được cả cháu, KỂ CẢ khi launcher đã chết trước (nhóm còn
        tồn tại chừng nào còn thành viên). Chốt an toàn hai lớp: không bao giờ đụng nhóm
        của chính server, và nếu child không phải leader (bản cũ chưa có session riêng)
        thì nhóm mang id đó không tồn tại → ProcessLookupError → rơi về kill() như cũ."""
        if winproc.kill_tree(self.proc.pid):
            return
        try:
            self.proc.kill()   # fallback: ít nhất giết launcher như cũ
        except Exception:
            pass

    async def _process_ended(self, limit: float = 5.0):
        """Wait until the killed launcher is gone, at most `limit` seconds. `proc.wait()` also waits for its pipes to
        close, and a helper that left the process group keeps them open for as long as it lives: every restart of that
        connection would then wait the full `_OLD_PROCESS_WAIT`. Our own ends of such pipes are closed here."""
        end = time.monotonic() + limit
        while self.proc.returncode is None and time.monotonic() < end:
            await asyncio.sleep(0.05)
        transport = getattr(self.proc, "_transport", None)
        if transport is not None:
            transport.close()
            await asyncio.sleep(0)

    async def close(self):
        # KHÔNG canh alive() ở đây: launcher chết trước (crash lúc import...) thì cháu
        # của nó vẫn sống mồ côi - vẫn phải quét nhóm.
        self._closed = True
        if self.proc:
            _ENDING.setdefault(self.key, set()).add(self)
        try:
            if self.proc:
                await asyncio.to_thread(self._kill_tree)   # tree kill off the event loop, see _discard_process
                await self._process_ended()
        except Exception:
            pass
        finally:
            self._gone.set()
            _ENDING.get(self.key, set()).discard(self)
            if not _ENDING.get(self.key):
                _ENDING.pop(self.key, None)
        if self.proc:
            mcp_orphans.forget(self.key, self.proc.pid)


# ============================================================
# internal - module Python trong repo (vd botcake_mcp)
# ============================================================
class McpInternalSession:
    def __init__(self, name, spec):
        self.mod = importlib.import_module(_INTERNAL[name])
        self.spec = spec

    async def list_tools(self):
        return await self.mod.list_tools(self.spec)

    async def call_tool(self, name, arguments):
        return await self.mod.call(name, arguments or {}, self.spec)

    async def close(self):
        pass


# ============================================================
# Session pool
# ============================================================
def _spec_hash(spec):
    t = spec.get("transport") or "http"
    if t == "stdio":
        core = (spec.get("command"), tuple(spec.get("args") or []),
                tuple(sorted((spec.get("env") or {}).items())))
    elif t == "internal":
        core = (spec.get("internal"), tuple(sorted((spec.get("secrets") or {}).items())))
    else:
        hdr = dict(spec.get("headers") or {})
        if spec.get("oauth_conn_id"):
            # 0.400.0: the bearer of an OAuth connection changes at every refresh. Hashing it closed the live session
            # each time, a tool call running on it included (a Canva design mid-generation). `_get` puts the new
            # token on the session that is already open instead.
            hdr.pop("Authorization", None)
        core = (spec.get("url"), tuple(sorted(hdr.items())))
    return hash(core)


# Callables told when a stdio MCP process ends, each called with the session key (the connection id). Plain
# functions, called on the event loop; they must return fast and not raise.
STDIO_EXIT_LISTENERS: list = []

# Số hiệu phiên MCP, tăng dần và KHÔNG bao giờ tái dùng (khác `id(obj)`, bị tái dùng sau khi GC).
_EPOCH = itertools.count(1)


class SessionPool:
    """Giữ session MCP sống giữa các tin nhắn. key = định danh connection."""

    def __init__(self):
        self._sessions = {}   # key -> {"obj", "hash", "last"}
        self._down = {}       # key -> (thời điểm, spec hash, lỗi): nguồn vừa KHỞI ĐỘNG hỏng, xem `call_tool`
        # key -> why the last handshake failed. Kept here, not only on the session: `_retry` replaces
        # a session whose handshake failed under a waiter, and the new one must not read as a first
        # start. Cleared by the next successful tools/list.
        self._init_errors = {}
        # The event loop the sessions run on, learned at each `_get`. A session dropped from a worker thread is
        # closed there (see `_close_later`).
        self._loop = None
        self._closing = set()   # close tasks in flight: the loop only keeps a weak reference to a task

    def _close_later(self, obj):
        """Close a session the pool just dropped, without waiting for it.

        Field reports 19-20/11/2026: two Zalo accounts in two brains, and signing in the second one cut the first one
        off for good ("another session of this account keeps taking the connection"). The QR sign-in saves its
        connection from a worker thread (`zalo_login._reader`), and `mcp_hub.invalidate_cache` dropped every session
        from there. With no running loop in that thread this method used to do nothing, so the first account's
        `javis-zalo mcp start` kept running outside the pool while the read loop started a second one on the same
        HOME: two sessions of one account evicting each other. Windows and macOS never reaped the orphan
        (`mcp_orphans.reap_same_home` needs /proc). Now the close runs on the sessions' own loop, and with no loop
        known the process tree is killed right here."""
        try:
            here = asyncio.get_running_loop()
        except RuntimeError:
            here = None
        home = self._loop
        if here is not None and (home is None or home is here or home.is_closed()):
            t = here.create_task(obj.close())
            self._closing.add(t)
            t.add_done_callback(self._closing.discard)
            return
        if home is not None and not home.is_closed() and home.is_running():
            try:
                asyncio.run_coroutine_threadsafe(obj.close(), home)
                return
            except RuntimeError:
                pass        # the loop shut down between the check and the call: kill below
        kill = getattr(obj, "_kill_tree", None)
        if callable(kill) and getattr(obj, "proc", None) is not None:
            try:
                kill()
            except Exception as e:      # noqa: BLE001 - closing must never raise into the caller
                print(f"[mcp_client] close from a thread: {type(e).__name__}: {e}", file=sys.stderr)

    def _sweep(self):
        now = time.time()
        # `not v.get("ban")`: phiên đang chạy dở một tool call thì TUYỆT ĐỐI không đóng. Đóng
        # phiên stdio là SIGKILL cả cây tiến trình (xem `McpStdioSession.close`), tức là giết
        # luôn cái đơn/tin đang gửi dở. Một tool call dài hơn _IDLE_TTL là hiếm nhưng có thật.
        # A session marked stale while it was still starting (see `invalidate`) is closed as
        # soon as its handshake is over, used or not (a disabled connection is never used again).
        for key in [k for k, v in self._sessions.items()
                    if not v.get("ban") and (now - v["last"] > _IDLE_TTL
                                             or (v.get("stale") and not self.is_starting_key(k)))]:
            ent = self._sessions.pop(key, None)
            if ent:
                self._close_later(ent["obj"])

    def _make(self, spec):
        t = spec.get("transport") or "http"
        if t == "stdio":
            return McpStdioSession(spec.get("command", ""), spec.get("args"), spec.get("env"),
                                   label=spec.get("label", ""), key=spec.get("key") or "")
        if t == "internal":
            return McpInternalSession(spec.get("internal", ""), spec)
        return McpHttpSession(spec.get("url", ""), spec.get("headers"))

    def _get(self, spec):
        try:
            self._loop = asyncio.get_running_loop()
        except RuntimeError:
            pass
        self._sweep()
        key = spec.get("key") or _spec_hash(spec)
        h = _spec_hash(spec)
        ent = self._sessions.get(key)
        # đổi key/URL/env → session cũ vô hiệu; same for a session marked stale while starting,
        # once its handshake is over (`invalidate(defer_if_starting=True)`) and no tool call is
        # running on it (`ban`, as in `_sweep`): closing it would kill that call mid-flight.
        # Changing env/token during a first install still closes the starting process here; the
        # npx repair (`npx_cache`) catches the half-installed folder on a later start.
        if ent and (ent["hash"] != h
                    or (ent.get("stale") and not ent.get("ban")
                        and not self.is_starting_key(key))):
            self._close_later(ent["obj"])
            ent = None
            self._sessions.pop(key, None)
        if not ent:
            ent = {"obj": self._make(spec), "hash": h, "last": time.time(), "epoch": next(_EPOCH)}
            self._sessions[key] = ent
        elif isinstance(ent["obj"], McpHttpSession):
            ent["obj"].base_headers = dict(spec.get("headers") or {})   # the current OAuth bearer
        ent["last"] = time.time()
        return key, ent["obj"]

    def stderr_lines(self, key) -> list:
        """The last stderr lines of the live stdio session under `key` ([] when none)."""
        fn = getattr((self._sessions.get(key) or {}).get("obj"), "stderr_lines", None)
        return list(fn()) if callable(fn) else []

    def session_pid(self, key) -> int:
        """Pid (= process group, POSIX) of the live stdio session under `key`, 0 when none."""
        proc = getattr((self._sessions.get(key) or {}).get("obj"), "proc", None)
        return int(getattr(proc, "pid", 0) or 0) if proc is not None and proc.returncode is None else 0

    def epoch(self, spec) -> int:
        """Số hiệu của phiên MCP đang sống cho spec này, 0 nếu chưa có phiên nào.

        Đổi mỗi khi phiên bị dựng lại (tiến trình chết, đổi cấu hình, đóng vì rảnh). Cần cho những
        MCP giữ trạng thái TRONG tiến trình, ví dụ bộ đệm tin của javis-zalo đánh số thứ tự từ
        1 sau mỗi lần khởi động: con trỏ đọc giữ qua một lần dựng lại phiên là bỏ qua tin mới.
        """
        ent = self._sessions.get(spec.get("key") or _spec_hash(spec))
        return int(ent.get("epoch") or 0) if ent else 0

    def _danh_dau_ban(self, key, delta):
        ent = self._sessions.get(key)
        if ent is not None:
            ent["ban"] = max(0, int(ent.get("ban", 0)) + delta)
            ent["last"] = time.time()

    def dang_goi_tool(self, spec) -> bool:
        """Phiên của spec này có đang chạy dở một tool call không.

        Dùng ở chỗ DÒ TOOL: `tools/list` quá hạn trong lúc phiên đang bận nghĩa là nó mới chỉ
        XẾP HÀNG chờ khoá chứ chưa gửi đi byte nào - khác hẳn "server treo giữa request"."""
        ent = self._sessions.get(spec.get("key") or _spec_hash(spec))
        return bool(ent and ent.get("ban"))

    def cached_tools(self, spec):
        """The last tools/list answer of the live session for this spec while it is recent, else None.

        None when there is no session, it was replaced or marked stale, its config changed, its process died, it
        said its tools changed, or the answer is older than _TOOLS_TTL. A hit counts as use of the session, as the
        real tools/list it replaces did, so the idle sweep keeps treating discovery as activity."""
        ent = self._sessions.get(spec.get("key") or _spec_hash(spec))
        if not ent or ent.get("stale") or ent["hash"] != _spec_hash(spec):
            return None
        tools = ent.get("tools")
        if not tools or time.time() - ent.get("tools_at", 0) > _TOOLS_TTL:
            return None
        obj = ent["obj"]
        alive = getattr(obj, "alive", None)
        if getattr(obj, "tools_changed", False) or (callable(alive) and not alive()):
            return None
        ent["last"] = time.time()
        return tools

    def tool_da_biet(self, spec):
        """Danh sách tool của lần dò gần nhất trên phiên này (None nếu chưa dò được lần nào)."""
        ent = self._sessions.get(spec.get("key") or _spec_hash(spec))
        return (ent or {}).get("tools")

    def is_starting(self, spec) -> bool:
        """The session for this spec is still in its handshake (often a first package download).

        A discovery or health check that gives up on it must leave it running: closing it kills
        `npx`/`uvx` in the middle of an install. See McpStdioSession.ensure_init."""
        return self.is_starting_key(spec.get("key") or _spec_hash(spec))

    def holds_spec(self, spec) -> bool:
        """A session is open for this spec's key, with this very spec, and not marked stale."""
        ent = self._sessions.get(spec.get("key") or _spec_hash(spec))
        return bool(ent and not ent.get("stale") and ent["hash"] == _spec_hash(spec))

    def is_starting_key(self, key) -> bool:
        """`is_starting` by pool key (the connection id), for callers that have no spec."""
        starting = getattr((self._sessions.get(key) or {}).get("obj"), "is_starting", None)
        return bool(callable(starting) and starting())

    def init_error(self, spec) -> str:
        """Why the last handshake for this spec failed, "" if none did since the last success."""
        key = spec.get("key") or _spec_hash(spec)
        own = str(getattr((self._sessions.get(key) or {}).get("obj"), "last_init_error", "") or "")
        return own or str(self._init_errors.get(key) or "")

    def invalidate(self, key, defer_if_starting=False, defer_if_busy=False):
        """Close the session under `key`. With `defer_if_starting`, a session still in its
        handshake (often a first package download) is only marked stale: killing it would leave
        a half-installed npx folder, and starting a second one now would race it in the same
        folder. `_get` and `_sweep` close it as soon as the handshake is over.
        With `defer_if_busy`, a session in the middle of a tool call is only marked stale too, and closed once the
        call is over: closing kills the whole process tree, and with it a message half sent."""
        if (defer_if_starting and self.is_starting_key(key)) or (defer_if_busy and self.dang_ban_theo_key(key)):
            self._sessions[key]["stale"] = True
            return
        ent = self._sessions.pop(key, None)
        if ent:
            self._close_later(ent["obj"])

    def dang_ban_theo_key(self, key) -> bool:
        """Như `dang_goi_tool` nhưng tra theo KEY thay vì spec.

        Chỗ xoá kết nối chỉ cầm mỗi conn_id: nó không dựng lại được spec (spec cần secret đã
        giải mã, mà kết nối thì sắp bị xoá). Key của phiên chính là conn_id, nên tra thẳng."""
        ent = self._sessions.get(key)
        return bool(ent and ent.get("ban"))

    async def close_now(self, key) -> bool:
        """Đóng phiên và CHỜ tiến trình con chết hẳn, khác `invalidate` là bắn-rồi-quên.

        Vì sao cần cả hai: `invalidate` dùng khi đổi cấu hình, ở đó chờ hay không cũng thế.
        Còn trước khi `rmtree` thư mục home của một kết nối thì phải chờ thật - tiến trình
        stdio còn sống là còn giữ khoá trên file trong đó, xoá sẽ trượt trên Windows và tệ hơn
        là xoá NỬA VỜI trên POSIX. Trả True nếu có phiên để đóng."""
        ent = self._sessions.pop(key, None)
        if not ent:
            return False
        try:
            await ent["obj"].close()
        except Exception as e:
            print(f"[mcp_client] close_now {key}: {type(e).__name__}: {e}", file=sys.stderr)
        return True

    async def close_all(self):
        for key in list(self._sessions):
            ent = self._sessions.pop(key, None)
            if ent:
                try:
                    await ent["obj"].close()
                except Exception:
                    pass

    @staticmethod
    def _pre_send_error(e):
        """Lỗi CHẮC CHẮN xảy ra trước khi request chạm server → retry không gây side-effect đôi."""
        return isinstance(e, (httpx.ConnectError, httpx.ConnectTimeout, ConnectionError))

    async def _retry(self, spec, op, idempotent=True, ban=False):
        """Chạy op(session); lỗi → dựng session mới, thử lại ĐÚNG 1 lần.
        Tool KHÔNG idempotent (tools/call - có thể là gửi tin/tạo đơn): CHỈ retry khi lỗi
        thuộc pha kết nối (chưa gửi được request) - timeout giữa chừng KHÔNG gọi lại,
        tránh người thật nhận tin 2 lần / tạo đơn trùng.

        `ban=True` bật cờ "phiên đang chạy tool" suốt lúc op chạy, để vòng dò tool và vòng
        quét phiên rảnh biết mà TRÁNH giết phiên này."""
        key, sess = self._get(spec)
        try:
            return await self._chay(key, sess, op, ban)
        except Exception as e:
            # Drop the session that failed, not whichever one sits under the key by now. Several
            # callers share one handshake task, so they fail together, and the first one's retry
            # has already put a fresh session (often mid-install) under that key.
            if (self._sessions.get(key) or {}).get("obj") is sess:
                if getattr(sess, "last_init_error", ""):
                    self._init_errors[key] = sess.last_init_error
                self.invalidate(key)
            if not (idempotent or self._pre_send_error(e)):
                raise
            key, sess = self._get(spec)
            return await self._chay(key, sess, op, ban)   # lần 2 lỗi thì raise cho caller

    async def _chay(self, key, sess, op, ban):
        if not ban:
            return await op(sess)
        self._danh_dau_ban(key, 1)
        try:
            return await op(sess)
        finally:
            self._danh_dau_ban(key, -1)

    @staticmethod
    async def _oauth_fresh(spec, force=False, rejected=""):
        """The spec with the CURRENT bearer of its OAuth connection (0.400.0), or the spec itself.

        The hub keeps the spec of a route for up to 15 minutes (mcp_hub `_CACHE_STALE_MAX`) with the header it had at
        discovery, so a call made after that token expired went out with it and got 401. Asking oauth_mcp here, right
        before the request, costs nothing while the token is fresh and refreshes it when it is not."""
        cid = spec.get("oauth_conn_id")
        if not cid:
            return spec
        try:
            import oauth_mcp
            fresh = await oauth_mcp.auth_headers(cid, force=force, rejected=rejected)
        except Exception as e:
            print(f"[mcp oauth] {spec.get('label') or cid}: {type(e).__name__}: {e}", file=sys.stderr)
            return spec
        if not fresh:
            return spec
        return dict(spec, headers={**(spec.get("headers") or {}), **fresh})

    @staticmethod
    def _is_401(e) -> bool:
        return isinstance(e, McpHttpError) and str(e).startswith("HTTP 401")

    async def _with_oauth(self, spec, run):
        """Run `run(spec)` with a fresh bearer; on 401, refresh once more and run again. A 401 means the server turned
        the request down before doing anything, so running a tool call again cannot do it twice."""
        spec = await self._oauth_fresh(spec)
        try:
            return await run(spec)
        except Exception as e:
            if not (spec.get("oauth_conn_id") and self._is_401(e)):
                raise
            sent = (spec.get("headers") or {}).get("Authorization", "")
            again = await self._oauth_fresh(spec, force=True, rejected=sent)
            if (again.get("headers") or {}).get("Authorization", "") == sent:
                raise                      # no new token (refresh token revoked): sign in again
            return await run(again)

    async def list_tools(self, spec, fresh=False):
        """Tool list of the server behind `spec`. Reuses the live session's recent answer (`cached_tools`) unless
        `fresh`: a health check or the Test button must reach the server, not a copy."""
        if not fresh:
            cached = self.cached_tools(spec)
            if cached is not None:
                return cached
        tools = await self._with_oauth(
            spec, lambda sp: self._retry(sp, lambda s: s.list_tools(), idempotent=True))
        # Dò được là nguồn đã sống lại (nút Kiểm tra, vòng quét sức khoẻ): bỏ dấu "vừa hỏng" ngay.
        self._down.pop(spec.get("key") or _spec_hash(spec), None)
        self._init_errors.pop(spec.get("key") or _spec_hash(spec), None)
        # Nhớ lại để vòng dò sau còn thứ mà dùng khi phiên đang bận (xem `tool_da_biet`).
        ent = self._sessions.get(spec.get("key") or _spec_hash(spec))
        if ent is not None and tools:
            ent["tools"] = tools
            ent["tools_at"] = time.time()
        return tools

    async def call_tool(self, spec, tool, arguments):
        # Chèn tham số kỹ thuật BẮT BUỘC của connector (catalog `inject_args`) vào đây - đây là
        # chốt DUY NHẤT mọi đường gọi đi qua: hub `_guard`, nút Test ở `validate_connection`,
        # meta-tool `run` của lớp lazy, và cả route legacy. Đặt ở `_guard` thôi là nút Test đi
        # đường vòng rồi báo đỏ trong khi kết nối vẫn tốt. Model đưa gì thì giữ nguyên cái đó.
        args = arguments or {}
        inject = spec.get("inject_args") or {}
        if inject:
            try:
                import mcp_catalog
                args = mcp_catalog.merge_inject_args(args, inject)
            except Exception as e:
                print(f"[mcp] inject_args {spec.get('label')}: {type(e).__name__}: {e}",
                      file=sys.stderr)
        # Zalo tag markup never goes out as text (0.309.0): the model may call a Zalo send tool directly (owner chat,
        # reminders, loops), outside the bot's own send path that already strips it.
        if str(tool or "").startswith("zalo_send"):
            try:
                import zalo_markup
                args = zalo_markup.clean_send_args(tool, args)
            except Exception as e:
                print(f"[mcp] zalo markup: {type(e).__name__}: {e}", file=sys.stderr)
        # Nguồn vừa KHỞI ĐỘNG hỏng thì trả lỗi ngay, không dựng phiên mới (0.83.2). Trước đây mỗi lần gọi
        # vào một nguồn chết là một lần spawn lại: server stdio treo chờ tới 90 giây ở `initialize`, model
        # còn gọi lại 2-3 lần, một vòng loop kẹt vài phút và tốn token vô ích. Chỉ nhớ lỗi KHỞI ĐỘNG
        # (request chưa đi): lỗi giữa chừng có thể chỉ là server chậm. Dấu gắn với spec hash nên đổi
        # token/cấu hình là thử lại ngay, và `list_tools` thành công thì xoá dấu.
        key, h = spec.get("key") or _spec_hash(spec), _spec_hash(spec)
        down = self._down.get(key)
        if down and down[1] == h and time.time() - down[0] < _DOWN_TTL:
            return (f"ERROR: nguồn {spec.get('label') or key} vừa không khởi động được "
                    f"({down[2]}). Javis tạm ngừng gọi nguồn này {_DOWN_TTL} giây, đừng gọi lại "
                    "liên tục: báo người dùng bấm Kiểm tra ở trang Ứng dụng.")
        started = [False]

        async def _op(s):
            started[0] = False
            init = getattr(s, "ensure_init", None)
            if init:
                await init()          # đã khởi động thì là no-op
            started[0] = True
            return await s.call_tool(tool, args)

        try:
            res = await self._with_oauth(spec, lambda sp: self._retry(sp, _op, idempotent=False, ban=True))
            self._down.pop(key, None)
            return res
        except Exception as e:
            if not started[0]:
                self._down[key] = (time.time(), h, f"{type(e).__name__}: {str(e)[-300:]}")
            return f"ERROR: gọi tool lỗi: {type(e).__name__}: {e}"


pool = SessionPool()


# ============================================================
# Discover + route
# ============================================================
def _legacy_spec(s):
    return {"key": f"legacy:{s.get('name')}:{s.get('url')}", "transport": s.get("transport") or "http",
            "url": s.get("url"), "headers": s.get("headers") or {}, "label": s.get("name", "")}


def _conn_spec(conn):
    return {"key": conn["id"], "transport": conn.get("transport") or "http",
            "url": conn.get("url"), "headers": dict(conn.get("headers") or {}),
            "command": conn.get("command"), "args": conn.get("args") or [],
            "env": conn.get("env") or {}, "internal": conn.get("internal") or "",
            "secrets": conn.get("secrets") or {}, "config": conn.get("config") or {},
            "inject_args": conn.get("inject_args") or {},
            "oauth_conn_id": conn["id"] if conn.get("auth") == "oauth" else "",
            # The hub's prefix for this connection's tools, so an internal module can name one of its own tools in
            # what it tells the model (google_workspace_mcp: "call <namespace>__confirm_google_action").
            "namespace": conn.get("namespace", ""),
            "label": conn.get("label", "")}


def co_server_de_dial(conn) -> bool:
    """Connection này có thứ gì để MỞ PHIÊN không. Nhận cả bản `resolved()` lẫn `_conn_spec()`.

    Ba dạng CÓ: http (`url`), stdio (`command`), và **internal** (module Python trong repo,
    xem `_INTERNAL`). Dạng KHÔNG có là connection chỉ giữ token OAuth cho một plugin dùng
    (vd Meta Ads Graph API): trang Ứng dụng vẫn hiện nó, nhưng không có MCP server nào để dial.

    Vì sao phải là một hàm dùng chung chứ không viết tay ở từng chỗ: câu hỏi này được hỏi ở
    BA nơi (dò tool ở `discover_resolved`, nút Test ở `mcp_hub.validate_connection`, vòng kiểm
    sức khoẻ ở `connect_health`) và cả ba từng viết tay `not (url or command)`. Transport
    internal không có url cũng không có command, nên **Substack và Botcake rơi hết vào nhánh
    "không có server"**: vòng dò quét sạch chúng nên không bộ não nào gọi được tool, trong khi
    hai chỗ kia lại trả về "ổn" mà chưa hề gọi thử. Kết quả là trang Ứng dụng báo xanh, hộp
    công cụ thì trống, và không có một dòng lỗi nào ở đâu cả.
    """
    if (conn.get("url") or "").strip() or (conn.get("command") or "").strip():
        return True
    # Có tên module thì mới tính. Transport internal mà tên rỗng là bản ghi hỏng: cho đi tiếp
    # chỉ đổi một lỗi im lặng thành một KeyError mỗi vòng dò.
    return ((conn.get("transport") or "") == "internal"
            and (conn.get("internal") or "").strip() in _INTERNAL)


async def _oauth_headers(conn):
    """Connection auth=oauth → hub/oauth_mcp giữ token, merge vào headers (lazy import tránh vòng)."""
    if conn.get("auth") != "oauth":
        return {}
    try:
        import oauth_mcp
        return await oauth_mcp.auth_headers(conn["id"])
    except ImportError:
        return {}
    except Exception as e:
        print(f"[mcp oauth] {e}", file=sys.stderr)
        return {}


async def discover(servers):
    """LEGACY: servers [{name,url,headers,transport,deny_tools}] → (tools_spec, route).
    Giữ nguyên shape cũ; chạy qua pool nên nhanh hơn (session tái dùng)."""
    tools_spec, route = [], {}
    for s in servers:
        deny = set(s.get("deny_tools") or [])
        spec = _legacy_spec(s)
        try:
            tools = await pool.list_tools(spec)
        except Exception:
            continue
        for t in tools:
            tname = t.get("name")
            if not tname or tname in deny:
                continue
            fn = _mk_fn(s["name"], tname, route)
            route[fn] = {"server": s, "tool": tname}
            tools_spec.append({
                "fn": fn, "server": s["name"], "name": tname,
                "description": (t.get("description") or tname),
                "schema": t.get("inputSchema") or {"type": "object", "properties": {}},
            })
    return tools_spec, route


def tran_dial():
    """Trần dò tool cho MỘT connection (giây). Trả None = không giới hạn.

    Vì sao phải có trần: danh sách tool của hub nằm trên ĐƯỜNG GĂNG của mọi lượt chat qua
    Claude Code. Lúc khởi động, `claude` đấu xong MCP rồi mới nhận việc, mà SDK chỉ chờ
    `initialize` 60 giây. Một connection chết mà cứ để nó chạy hết trần riêng của transport
    (http 60s, stdio 90s lúc init) là một mình nó thổi bay cả lượt chat - lỗi người dùng thật
    gặp ngày 2026-08-11: "chạy rất lâu rồi báo Control request timeout: initialize".

    Bỏ nguồn chậm ở vòng này KHÔNG mất gì lâu dài: cache hub hết hạn sau 60s là dò lại, và
    nguồn khoẻ vẫn lên tool đầy đủ ngay lượt đó.
    """
    raw = os.getenv("JAVIS_MCP_DISCOVER_TIMEOUT", _DIAL_TRAN)
    try:
        v = float(raw)
    except (TypeError, ValueError):
        v = float(_DIAL_TRAN)
    return v if v > 0 else None


def tran_warm():
    """Trần MỘT connection ở vòng LÀM NÓNG lúc khởi động (giây). None = không giới hạn.

    Phải RỘNG HƠN HẲN `tran_dial()` vì hai vòng trả lời hai câu hỏi khác nhau. Vòng dò của
    một lượt chat có người đang ngồi chờ, nên 20 giây là đúng: thà thiếu một nguồn còn hơn
    treo cả lượt. Vòng làm nóng thì KHÔNG AI CHỜ - nó chạy vài giây sau khi server lên, chỉ
    để mở sẵn phiên. Cắt nó ở 20 giây là cắt đúng thứ nó sinh ra để làm, vì mọi việc nặng
    của một phiên nguội đều nằm quá mốc đó: `npx -y` / `uvx` phải TẢI package lần đầu (bản
    Docker mất sạch cache npm/uv sau mỗi lần đổi ảnh), và máy chủ HTTP phía dịch vụ cũng
    phải dựng lại phiên từ đầu.
    """
    raw = os.getenv("JAVIS_MCP_WARM_TIMEOUT", _WARM_TRAN)
    try:
        v = float(raw)
    except (TypeError, ValueError):
        v = float(_WARM_TRAN)
    return v if v > 0 else None


def warm_parallel() -> int:
    """How many connections the start-up warm pass opens at the same time (see `_WARM_SONG_SONG`)."""
    try:
        v = int(os.getenv("JAVIS_MCP_WARM_PARALLEL", _WARM_SONG_SONG))
    except (TypeError, ValueError):
        v = int(_WARM_SONG_SONG)
    return max(1, min(v, _DIAL_SONG_SONG))


def _error_text(conn, e) -> str:
    """An error of a connection for the server log. One made from a saved key may quote that key (key_box.clean)."""
    text = f"{type(e).__name__}: {e}"
    if not conn.get("owner_only"):
        return text
    import key_box
    return key_box.clean(conn, text)


async def warm_pool(conns):
    """Mở sẵn phiên MCP cho từng connection. Trả (id đã nóng, id còn nguội). Không bao giờ raise.

    Đây là vòng chạy NỀN lúc khởi động, không phải đường găng của lượt chat, nên nó khác
    `discover_resolved` ở đúng hai chỗ: chờ theo `tran_warm()` (rộng gấp nhiều lần) và không
    quan tâm tool là gì - chỉ cần phiên nằm sẵn trong pool để vòng dò kế tiếp trả lời tức thì.

    Vì sao cần (báo cáo 31/08: "khi update rất hay bị mất kết nối với các MCP"): sau mỗi lần
    cập nhật, pool rỗng và cache npm/uv trong ảnh Docker cũng mất theo. Nguồn nào nguội quá 20
    giây là rơi khỏi vòng dò đầu tiên, mà danh sách tool của vòng đó lại được cache và được
    CLI engine đọc đúng một lần lúc mở phiên - nên nguồn đó biến mất khỏi hộp công cụ suốt cả
    phiên chat, dù kết nối chẳng hỏng gì.
    """
    tran = tran_warm()
    sem = asyncio.Semaphore(warm_parallel())
    nong, con_lanh = [], []

    async def _mo(conn):
        spec = _conn_spec(conn)
        if not co_server_de_dial(spec):
            return                      # connector ảo: không có phiên nào để mở

        async def _lay():
            spec["headers"].update(await _oauth_headers(conn))
            return await pool.list_tools(spec)

        async with sem:
            try:
                if tran is None:
                    await _lay()
                else:
                    await asyncio.wait_for(_lay(), timeout=tran)
                nong.append(conn["id"])
                return
            except (asyncio.TimeoutError, TimeoutError):
                # Cùng lý do như `discover_resolved`: huỷ từ ngoài giữa một request NDJSON là
                # ống stdio lệch pha vĩnh viễn - vứt phiên chứ đừng tái dùng. TRỪ khi phiên
                # đang chạy dở một tool call: lúc đó `tools/list` mới chỉ chờ khoá, chưa gửi
                # gì, mà giết phiên là giết luôn việc đang chạy.
                if pool.dang_goi_tool(spec):
                    print(f"[mcp warm] {conn.get('label')}: đang chạy tool - để nguyên phiên",
                          file=sys.stderr)
                elif pool.is_starting(spec):
                    # Still in its handshake, usually a package download: the handshake runs in
                    # its own task, so no request is half read. Keep the process installing.
                    print(f"[mcp warm] {conn.get('label')}: still starting - keep the process",
                          file=sys.stderr)
                else:
                    pool.invalidate(spec.get("key") or _spec_hash(spec))
                    print(f"[mcp warm] {conn.get('label')}: quá hạn làm nóng", file=sys.stderr)
            except Exception as e:
                print(f"[mcp warm] {conn.get('label')}: {_error_text(conn, e)}", file=sys.stderr)
        con_lanh.append(conn["id"])

    if conns:
        await asyncio.gather(*(_mo(c) for c in conns))
    return nong, con_lanh


async def discover_resolved(conns, bo_qua=None):
    """conns = mcp_store.resolved() → (tools_spec, route) namespaced theo connection.
    Conn nào không kết nối được thì BỎ QUA (không raise) để nguồn khác vẫn chạy.

    `bo_qua`: truyền vào một set để NHẬN LẠI id những connection đã bị bỏ ở vòng này. Caller
    cần nó để biết danh sách tool vừa dựng là bản THIẾU chứ không phải bản đủ - `mcp_hub` dùng
    đúng chỗ đó để cache ngắn hạn thay vì đóng băng một danh sách thiếu nguồn trong 60 giây.

    Dò SONG SONG (trước 0.26.18 là tuần tự): tổng thời gian nay xấp xỉ nguồn CHẬM NHẤT chứ
    không còn là tổng của mọi nguồn. Máy đấu chục connector thì đây là khác biệt giữa vài giây
    và vài phút. Thứ tự kết quả vẫn theo đúng thứ tự `conns` để tên tool (`_mk_fn` chống trùng
    bằng hậu tố) không đổi giữa hai lần dò.
    """
    tran = tran_dial()
    sem = asyncio.Semaphore(_DIAL_SONG_SONG)

    async def _dial(conn):
        """(spec, tools|None) cho 1 connection. Không bao giờ raise."""
        spec = _conn_spec(conn)
        # Connection OAuth-only (giữ token, tool đến từ plugin - vd Meta Ads Graph API): không có
        # MCP server để discover → bỏ qua sạch, không thử kết nối (khỏi log lỗi mỗi vòng).
        # Transport `internal` KHÔNG thuộc nhóm này dù cũng không có url/command - xem
        # `co_server_de_dial`, và xem cả cái giá đã trả khi nhầm hai thứ đó với nhau.
        if not co_server_de_dial(spec):
            return spec, None

        async def _lay():
            spec["headers"].update(await _oauth_headers(conn))
            return await pool.list_tools(spec)

        async with sem:
            try:
                if tran is None:
                    return spec, await _lay()
                return spec, await asyncio.wait_for(_lay(), timeout=tran)
            except (asyncio.TimeoutError, TimeoutError):
                # Quá hạn ở đây có HAI nghĩa khác hẳn nhau, và trước 0.52.8 cả hai bị xử như một.
                #
                # (a) Phiên ĐANG CHẠY DỞ một tool call thật (tạo đơn POS, gửi tin...). Khoá
                #     phiên đang bị cái đó giữ, nên `tools/list` mới chỉ XẾP HÀNG chứ chưa gửi
                #     đi byte nào: ống stdio không hề lệch pha. Giết phiên lúc này là SIGKILL cả
                #     cây tiến trình, tức là giết luôn cái đơn đang lên dở - đúng lỗi "lên đơn
                #     thứ 2 là rớt kết nối" khách của chủ repo báo 01/09/2026. Giữ phiên, và trả
                #     lại danh sách tool lần dò trước để nguồn KHÔNG biến mất khỏi hộp công cụ
                #     chỉ vì nó đang bận (biến mất là Javis nói "chưa đấu POS", cũng sai nốt).
                # (b) Server thật sự treo giữa một request: huỷ từ ngoài để lại nửa câu trả lời
                #     trong ống, lần sau đọc là lệch pha vĩnh viễn - vứt phiên, đừng tái dùng.
                if pool.dang_goi_tool(spec):
                    cu = pool.tool_da_biet(spec)
                    print(f"[mcp discover] {conn.get('label')}: đang chạy tool - giữ phiên, "
                          f"dùng lại danh sách tool lần trước ({len(cu or [])} tool)",
                          file=sys.stderr)
                    if cu:
                        return spec, cu
                elif pool.is_starting(spec):
                    # (c) Still in its handshake: `npx -y` / `uvx` downloading the package on a
                    #     first start often needs more than this cap. The handshake runs in its
                    #     own task (McpStdioSession.ensure_init), so nothing is half read; killing
                    #     it here is what left half-installed npx folders behind (2026-10-13).
                    #     Skip the source this round and let the install finish.
                    print(f"[mcp discover] {conn.get('label')}: still starting - keep the "
                          "process, skip this round", file=sys.stderr)
                else:
                    pool.invalidate(spec.get("key") or _spec_hash(spec))
                    print(f"[mcp discover] {conn.get('label')}: quá hạn dò tool - bỏ qua vòng này",
                          file=sys.stderr)
            except Exception as e:
                print(f"[mcp discover] {conn.get('label')}: {_error_text(conn, e)}", file=sys.stderr)
        if bo_qua is not None:
            bo_qua.add(conn["id"])
        return spec, None

    ket = await asyncio.gather(*(_dial(c) for c in conns)) if conns else []

    tools_spec, route = [], {}
    for conn, (spec, tools) in zip(conns, ket):
        if not tools:
            # Dial được mà KHÔNG có tool nào là một dạng hỏng, không phải một trạng thái bình
            # thường: nguồn có máy chủ thật thì nó phải có tool, bằng không nó vô dụng. Ghi vào
            # `bo_qua` để hub biết vòng dò này THIẾU và chỉ cache 10 giây (thay vì đóng băng 60
            # giây một danh sách vắng nguồn), và để `javis_connections` nói thật với model thay
            # vì im lặng. Connector ảo (không có gì để dial) không tính - nó vốn không có tool.
            if bo_qua is not None and co_server_de_dial(spec):
                bo_qua.add(conn["id"])
            continue
        deny = set(conn.get("deny_tools") or [])
        ns = conn.get("namespace") or conn.get("slug") or conn["id"]
        for t in tools:
            tname = t.get("name")
            if not tname or tname in deny:
                continue
            fn = _mk_fn(ns, tname, route)
            route[fn] = {"spec": spec, "tool": tname,
                         "conn": {"id": conn["id"], "namespace": ns, "perm": conn.get("perm") or "full",
                                  "deny_tools": conn.get("deny_tools") or [], "label": conn.get("label", ""),
                                  "connector_id": conn.get("connector_id", "custom"),
                                  "owner_only": bool(conn.get("owner_only"))}}
            tools_spec.append({
                "fn": fn, "server": ns, "name": tname,
                "description": (t.get("description") or tname),
                "schema": t.get("inputSchema") or {"type": "object", "properties": {}},
                "conn_id": conn["id"], "connector_id": conn.get("connector_id", "custom"),
                "namespace": ns, "label": conn.get("label", ""),
            })
    return tools_spec, route


async def call_route(route, fn, arguments):
    """Gọi 1 tool theo fn. Entry: {"call"} (hub bọc sẵn) | {"spec","tool"} (pool) | {"server","tool"} (legacy)."""
    ent = route.get(fn)
    if not ent:
        lazy = route.get("javis_run_tool")
        if lazy and lazy.get("call") and fn not in ("javis_run_tool", "javis_search_tools"):
            # 2026-11-19: with the hub's lazy tier on, most tools (javis_team, javis_task...) sit behind
            # javis_search_tools. The prompt names them, so a model calls them by name, and that answered
            # "tool không tồn tại" although the tool is there. Hand the call to javis_run_tool: it dispatches
            # through the full guarded route (same permission, audit, owner-only filter), and a name that
            # really is missing still gets its hint to search first.
            return await lazy["call"]({"name": fn, "args": arguments or {}})
        return f"ERROR: tool '{fn}' không tồn tại"
    try:
        if ent.get("call"):
            return await ent["call"](arguments or {})
        if ent.get("spec") is not None:
            return await pool.call_tool(ent["spec"], ent["tool"], arguments or {})
        if ent.get("server") is not None:
            return await pool.call_tool(_legacy_spec(ent["server"]), ent["tool"], arguments or {})
    except Exception as e:
        return f"ERROR: gọi tool lỗi: {type(e).__name__}: {e}"
    return f"ERROR: route entry hỏng cho '{fn}'"
