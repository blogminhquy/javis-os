"""Một `codex app-server` sống lâu cho ChatGPT Live (docs/dev/2026-10-voice-call-spec.md mục 3.2).

ChatGPT Live chạy trên GÓI ChatGPT của người dùng qua giao diện realtime của Codex CLI: Javis nói
JSON-RPC qua stdin/stdout với `codex app-server`, còn âm thanh đi THẲNG trình duyệt tới OpenAI qua
WebRTC. Javis chỉ chuyển gói bắt tay SDP và đọc thông báo chữ, nên không bao giờ cầm token: chính
app-server lo đăng nhập.

Vì sao một tiến trình cho cả máy chủ: khởi động app-server mất cỡ 1 giây và nạp cả cấu hình MCP
của Codex, còn mở thread mới chỉ mất 0,1 giây. Mỗi cuộc gọi (và mỗi lần nối lại sau khi ngắt vì
im lặng) mở một thread RIÊNG: dùng lại thread cho lần `realtime/start` thứ hai thì ICE hỏng.

Luôn chạy với `-c features.realtime_conversation=true`: Codex trước 0.159 (Docker đang ghim
0.153.4) để cờ này "under development" và tắt sẵn, báo "thread does not support realtime
conversation". Từ 0.159 cờ đã ổn định, truyền vào vẫn vô hại.

Luồng đọc stdout là thread daemon (khuôn của codex_models và antigravity_cli), đẩy sang asyncio
bằng `loop.call_soon_threadsafe`. Yêu cầu server gửi về (duyệt lệnh, duyệt file...) bị TỪ CHỐI
ngay: phiên realtime của Javis không bao giờ được để Codex tự làm việc trên máy.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Tuple


def _chu(vi: str, en: str) -> str:
    """Chữ lỗi hiện trên màn hình theo ngôn ngữ giao diện (xem `localefmt.chu`)."""
    import localefmt
    return localefmt.chu(vi, en)


REALTIME_FLAG = ["-c", "features.realtime_conversation=true"]
INIT_TIMEOUT = 20.0


class AppServerError(RuntimeError):
    """Lỗi từ app-server hay tiến trình đã chết. Câu lỗi đọc được, route chuyển thẳng cho người dùng."""


def _no_window() -> int:
    try:
        import codex_models
        return codex_models._no_window()
    except Exception:
        return 0


def _codex_env(codex_home: Optional[str] = None) -> Optional[dict]:
    """CODEX_HOME do Javis dò ra (claude_cli.codex_env). None = kế thừa môi trường như cũ.

    `codex_home`: folder of an extra ChatGPT account (plan_accounts), so a call runs on that account's login."""
    try:
        import claude_cli
        return claude_cli.codex_env(codex_home) if codex_home else claude_cli.codex_env()
    except Exception:
        return None


class AppServer:
    def __init__(self, cli: str, popen_factory=subprocess.Popen, codex_home: Optional[str] = None):
        self.cli = cli
        self.codex_home = codex_home or None
        self._popen = popen_factory
        self.proc = None
        self._lock = threading.Lock()
        self._next_id = 0
        self._pending: Dict[int, tuple] = {}
        self._subs: Dict[str, tuple] = {}
        self._dead = False
        self._started = False
        self._start_lock: Optional[asyncio.Lock] = None
        self.call_route = ""          # name of the CallRoute the last call on this account opened with

    # ---- vòng đời ----
    @property
    def alive(self) -> bool:
        if self.proc is None or self._dead:
            return False
        try:
            return self.proc.poll() is None
        except Exception:
            return False

    async def ensure_started(self):
        if self._start_lock is None:
            self._start_lock = asyncio.Lock()
        async with self._start_lock:
            if self._started and self.alive:
                return
            self._spawn()
            await self.request("initialize", {
                "clientInfo": {"name": "javis_os", "title": "Javis OS", "version": "1.0"},
                "capabilities": {"experimentalApi": True},
            }, timeout=INIT_TIMEOUT)
            self._write({"method": "initialized", "params": {}})
            self._started = True

    def _spawn(self):
        self._dead = False
        import codex_rebuild
        self.proc = codex_rebuild.launch(
            self._popen,
            [self.cli, *REALTIME_FLAG, "app-server"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", errors="replace", bufsize=1,
            creationflags=_no_window(), env=_codex_env(self.codex_home),
        )
        threading.Thread(target=self._reader, name="javis-codex-realtime", daemon=True).start()

    def close(self):
        proc, self.proc = self.proc, None
        self._dead = True
        if proc is not None:
            try:
                proc.kill()
            except Exception:
                pass

    # ---- gửi / nhận ----
    def _write(self, msg: dict):
        line = json.dumps(msg, ensure_ascii=False) + "\n"
        with self._lock:
            if self.proc is None or self._dead:
                raise AppServerError(_chu("Codex app-server không chạy.", "The Codex app-server is not running."))
            try:
                self.proc.stdin.write(line)
                self.proc.stdin.flush()
            except Exception as e:
                self._dead = True
                raise AppServerError(_chu(f"Không gửi được cho Codex app-server: {e}",
                                          f"Could not send to the Codex app-server: {e}"))

    async def request(self, method: str, params: Optional[dict] = None, timeout: float = 30.0) -> dict:
        loop = asyncio.get_running_loop()
        fut = loop.create_future()
        with self._lock:
            self._next_id += 1
            rid = self._next_id
            self._pending[rid] = (loop, fut)
        try:
            self._write({"method": method, "id": rid, "params": params or {}})
            msg = await asyncio.wait_for(fut, timeout)
        except asyncio.TimeoutError:
            raise AppServerError(_chu(f"Codex app-server không trả lời {method} sau {int(timeout)} giây.",
                                      f"The Codex app-server did not answer {method} within {int(timeout)} seconds."))
        finally:
            with self._lock:
                self._pending.pop(rid, None)
        if msg.get("error"):
            err = msg["error"]
            raise AppServerError(str(err.get("message") if isinstance(err, dict) else err))
        return msg.get("result") or {}

    def subscribe(self, thread_id: str, queue: Optional[asyncio.Queue] = None) -> asyncio.Queue:
        """Hàng đợi nhận mọi thông báo có `params.threadId == thread_id` (và `_exit` khi chết).

        `queue`: keep feeding this queue, for a call that moves to a new thread while its reader is running."""
        q: asyncio.Queue = queue if queue is not None else asyncio.Queue()
        with self._lock:
            self._subs[str(thread_id)] = (asyncio.get_running_loop(), q)
        return q

    def unsubscribe(self, thread_id: str):
        with self._lock:
            self._subs.pop(str(thread_id), None)

    @staticmethod
    def _deliver(loop, fn, *args):
        try:
            loop.call_soon_threadsafe(fn, *args)
        except RuntimeError:
            pass   # vòng lặp đã đóng (phiên đã kết thúc)

    def _reader(self):
        proc = self.proc
        try:
            for line in iter(proc.stdout.readline, ""):
                try:
                    msg = json.loads(line)
                except Exception:
                    continue
                if not isinstance(msg, dict):
                    continue
                if "id" in msg and "method" not in msg:
                    with self._lock:
                        item = self._pending.get(msg["id"])
                    if item:
                        loop, fut = item
                        self._deliver(loop, lambda f=fut, m=msg: f.done() or f.set_result(m))
                    continue
                if "id" in msg and "method" in msg:
                    # Yêu cầu từ server (duyệt lệnh, duyệt file, gọi tool động): luôn từ chối.
                    try:
                        self._write({"id": msg["id"], "error": {"code": -32000,
                                     "message": "Javis không cho phiên realtime tự làm việc trên máy."}})
                    except AppServerError:
                        pass
                    continue
                tid = str(((msg.get("params") or {}).get("threadId")) or "")
                with self._lock:
                    sub = self._subs.get(tid)
                if sub:
                    loop, q = sub
                    self._deliver(loop, q.put_nowait, msg)
        except Exception as e:  # pragma: no cover - ống đọc vỡ bất thường
            print(f"[codex realtime] đọc stdout lỗi: {e}", file=sys.stderr)
        finally:
            if proc is self.proc:
                self._dead = True
            with self._lock:
                pending = list(self._pending.values())
                subs = list(self._subs.values())
            for loop, fut in pending:
                self._deliver(loop, lambda f=fut: f.done() or f.set_exception(
                    AppServerError(_chu("Codex app-server đã thoát.", "The Codex app-server exited."))))
            for loop, q in subs:
                self._deliver(loop, q.put_nowait, {"method": "_exit", "params": {}})


# ---- một tiến trình cho cả máy chủ (mỗi tài khoản ChatGPT một tiến trình) ----
_SERVER: Optional[AppServer] = None          # tài khoản 1 (~/.codex)
# Extra ChatGPT accounts (plan_accounts, owner 06/11/2026): a call moves to the next account once one runs out,
# and the app-server holds the login of the CODEX_HOME it started with, so each account gets its own process.
_EXTRA: Dict[str, AppServer] = {}
_popen_factory = subprocess.Popen

# Bản Codex thấp nhất chạy được ChatGPT Live. Đo 01/10/2026: 0.147 gửi thừa `session.model` và bị
# OpenAI từ chối ("Field session.model is not allowed for this Codex realtime session"); 0.153.4
# (Docker đang ghim) và 0.159.3 chạy tốt.
MIN_VERSION = (0, 153, 0)
_VERSIONS: Dict[tuple, Optional[tuple]] = {}
_LAST_CLI_REASON = "no_cli"


def _version_of(path: str) -> Optional[tuple]:
    """(major, minor, patch) của một binary Codex, nhớ theo (đường dẫn, mtime)."""
    try:
        key = (path, os.stat(path).st_mtime)
    except OSError:
        return None
    if key not in _VERSIONS:
        try:
            out = subprocess.run([path, "--version"], capture_output=True, text=True, timeout=15,
                                 creationflags=_no_window()).stdout
            m = re.search(r"(\d+)\.(\d+)\.(\d+)", out or "")
            _VERSIONS[key] = tuple(int(x) for x in m.groups()) if m else None
        except Exception:
            _VERSIONS[key] = None
    return _VERSIONS[key]


def _candidate_clis() -> List[str]:
    """Mọi bản Codex trên máy. Một máy Windows hay có nhiều bản cùng lúc (Codex Desktop đặt bản
    riêng trong ~/.codex, npm đặt bản khác), và bản `find_codex_cli` ưu tiên chưa chắc là bản mới."""
    out: List[str] = []
    try:
        import claude_cli
        p = claude_cli.find_codex_cli()
        if p:
            out.append(p)
        found = claude_cli.tim_binary("codex")
        if found and "windowsapps" not in found.lower():
            out.append(found)
    except Exception:
        pass
    home = Path.home()
    appdata = Path(os.environ.get("APPDATA", "") or home)
    for c in (home / ".codex" / ".sandbox-bin" / "codex.exe",
              home / ".codex" / "plugins" / ".plugin-appserver" / "codex.exe",
              appdata / "npm" / "codex.cmd", appdata / "npm" / "codex.exe",
              home / ".codex" / ".sandbox-bin" / "codex"):
        try:
            if c.exists():
                out.append(str(c))
        except Exception:
            pass
    seen, uniq = set(), []
    for p in out:
        k = os.path.normcase(os.path.abspath(p))
        if k not in seen:
            seen.add(k)
            uniq.append(p)
    return uniq


def _find_cli() -> Optional[str]:
    """Bản Codex MỚI NHẤT trên máy đủ điều kiện chạy ChatGPT Live, hoặc None (lý do ở _LAST_CLI_REASON)."""
    global _LAST_CLI_REASON
    best = None
    cands = _candidate_clis()
    for p in cands:
        v = _version_of(p)
        if v and v >= MIN_VERSION and (best is None or v > best[1]):
            best = (p, v)
    _LAST_CLI_REASON = "" if best else ("old_cli" if cands else "no_cli")
    return best[0] if best else None


async def get_app_server(codex_home: Optional[str] = None) -> AppServer:
    """App-server đang sống, hoặc dựng mới khi chưa có / đã chết. `codex_home`: tài khoản ChatGPT phụ."""
    global _SERVER
    home = str(codex_home or "")
    cur = _EXTRA.get(home) if home else _SERVER
    if cur is not None and cur.alive and cur._started:
        return cur
    cli = _find_cli()
    if not cli:
        if _LAST_CLI_REASON == "old_cli":
            raise AppServerError(_chu(
                "Codex CLI trên máy đã cũ (cần bản 0.153 trở lên) nên chưa dùng được ChatGPT Live. Cập nhật Codex rồi thử lại.",
                "The Codex CLI on this machine is too old (0.153 or newer is needed) for ChatGPT Live. Update Codex and try again."))
        raise AppServerError(_chu(
            "Chưa cài Codex CLI nên chưa dùng được ChatGPT Live. Cài Codex rồi nối ChatGPT ở trang Models.",
            "Codex CLI is not installed, so ChatGPT Live is unavailable. Install Codex, then connect ChatGPT on the Models page."))
    if cur is not None:
        cur.close()
    srv = AppServer(cli, popen_factory=_popen_factory, codex_home=home or None)
    await srv.ensure_started()
    if home:
        _EXTRA[home] = srv
    else:
        _SERVER = srv
    return srv


def _codex_logged_in() -> bool:
    try:
        import openai_oauth
        p = openai_oauth._codex_auth_path()
        return p.exists() and p.stat().st_size > 20
    except Exception:
        return False


# ---- which address a call is opened at ----
class CallRoute(NamedTuple):
    """One way to ask OpenAI for a ChatGPT Live call: `config` goes into thread/start, `params` into realtime/start."""
    name: str
    config: dict
    params: dict


# Report 28/12/2026: opening a call answered 404 {"detail":"Not Found"} at /backend-api/codex/realtime/calls, the
# address built into Codex. OpenAI documents none of this, so the routes come from what is known to have worked:
#   codex          - Codex's own address and model, tried first: unchanged for every account it still serves;
#   app            - the address the ChatGPT desktop app calls, reached through Codex's own config key. Same request,
#                    same sign-in, same host (chatgpt.com);
#   previous_model - Codex's address with the model it used before 0.171 (0.170 opened calls with it, issue 2180).
# The next route is tried ONLY after a 404: the call was never created then, so nothing is opened or charged twice.
# Each account remembers the route that worked (AppServer.call_route) and starts there next time.
CALL_ROUTES = (
    CallRoute("codex", {}, {}),
    CallRoute("app", {"experimental_realtime_webrtc_call_base_url": "https://chatgpt.com/backend-api/wham"}, {}),
    CallRoute("previous_model", {}, {"model": "gpt-live-1-codex"}),
)

# Every route answered 404: calls skip this account for a while and take the next path at once, instead of failing on
# the same address at every press of the mic. Memory only, so restarting Javis (every update does) tries again.
REFUSED_REST_S = 30 * 60.0
_REFUSED: Dict[str, float] = {}


def call_routes(srv) -> List[CallRoute]:
    """The routes in the order to try them: the one that worked last on this app-server first."""
    last = getattr(srv, "call_route", "")
    return sorted(CALL_ROUTES, key=lambda r: r.name != last)


def mark_refused(account: str = "main"):
    _REFUSED[str(account or "main")] = time.time() + REFUSED_REST_S


def clear_refused(account: str = "main"):
    _REFUSED.pop(str(account or "main"), None)


def refused(account: str = "main") -> bool:
    return _REFUSED.get(str(account or "main"), 0.0) > time.time()


def live_account(model_cfg: dict) -> Optional[dict]:
    """The ChatGPT account a call runs on: the first usable one that OpenAI did not just refuse a call. None = none."""
    import plan_accounts
    return next((a for a in plan_accounts.usable(model_cfg or {}, "openai-oauth") if not refused(a["id"])), None)


def realtime_available(cfg: dict) -> Tuple[bool, str]:
    """ChatGPT Live dùng được chưa: (True, "") hoặc (False, "no_cli" | "no_login" | "locked").

    Không hỏi mạng: chỉ xem có Codex CLI và có đăng nhập ChatGPT (token Javis đã nối ở trang Models,
    hoặc phiên `codex login` sẵn trên máy). Codex quá cũ hay gói không cho realtime thì lỗi hiện ra
    lúc mở cuộc gọi, và cuộc gọi rơi xuống đường kế tiếp.
    """
    if not _find_cli():
        return False, _LAST_CLI_REASON or "no_cli"
    import plan_ban
    if plan_ban.paused("openai-oauth"):
        # 2026-12-09: the ChatGPT card is paused after a lock. A call must not open on any account of it (Live picks
        # the card's next account), so it takes the next path and the settings card says why.
        return False, "locked"
    o = ((cfg or {}).get("model") or {}).get("openai_oauth") or {}
    if o.get("access_token") or o.get("refresh_token") or _codex_logged_in():
        return True, ""
    return False, "no_login"
