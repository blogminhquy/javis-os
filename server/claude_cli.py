"""
Hạ tầng engine CLI: factory claude_engine() (engine Claude - chạy qua claude_sdk_engine),
CodexCLI (ChatGPT subscription, spawn `codex exec` bằng Popen + thread cho tương thích mọi
event loop Windows), auth Claude Code, registry ngắt tiến trình theo tag.
Nhánh ClaudeCLI Popen cũ đã gỡ ở v0.9.37 (engine Claude giờ luôn đi qua Agent SDK -
kế hoạch + nhật ký: docs/dev/2026-07-ke-hoach-agent-sdk.md).
"""
import asyncio
import json
import os
import re
import sys
import shutil
import subprocess
import threading
import time
import traceback
from pathlib import Path
from typing import AsyncIterator, Optional

import child_env
# Chỉ để dùng strip_provider_markers. engine KHÔNG import ngược claude_cli nên không có vòng.
import engine
import localefmt


# Registry các tiến trình Claude đang chạy - để ngắt giữa chừng.
# Map proc -> tag ("chat" | "metrics" | "workflow" | "loop" | ...) để ngắt CÓ CHỌN LỌC.
_ACTIVE_PROCS = {}
_PROC_LOCK = threading.Lock()


def _looks_like_codex_resume_error(message: str) -> bool:
    """Nhận diện lỗi rollout/thread không còn để caller bootstrap từ SQLite đúng một lần.

    Codex 0.161 báo `thread/resume failed: no rollout found for thread id ... (code -32600)` khi
    chuyển máy hay VPS mà rollout cục bộ không đi theo (issue #595). Câu đó không có "not found"
    hay "failed to resume", nên trước 0.88.2 chat cũ cứ báo lỗi mãi thay vì dựng lại ngữ cảnh.
    Lỗi đăng nhập, hạn mức, mạng thì KHÔNG tính, kẻo bootstrap lại một lượt chắc chắn hỏng tiếp."""
    s = (message or "").lower()
    if any(x in s for x in ("unauthorized", "401", "403", "log in", "login", "sign in", "usage limit",
                            "rate limit", "quota", "network", "timed out", "connection")):
        return False
    subject = any(x in s for x in ("resume", "session", "thread", "rollout"))
    failure = any(x in s for x in (
        "not found", "does not exist", "could not find", "failed to load",
        "failed to resume", "unable to resume", "invalid session", "no session",
        "resume failed", "no rollout", "no thread",
    ))
    return subject and failure


def cancel_all(tag=None):
    """Ngắt tiến trình Claude. tag=None → tất cả; có tag → ngắt nhóm khớp.
    Khớp theo HỌ tag: 'chat' ngắt cả 'chat:abc' (tag đa phiên per-kết-nối/per-chat_id);
    'chat:abc' chỉ ngắt đúng phiên đó. Tương tự 'telegram' vs 'telegram:<chat_id>'.
    Ngắt CẢ hai engine: subprocess CLI (Popen) lẫn phiên Agent SDK đang chạy."""
    with _PROC_LOCK:
        procs = [p for p, t in _ACTIVE_PROCS.items()
                 if tag is None or t == tag or str(t).startswith(str(tag) + ":")]
    for p in procs:
        try:
            if os.name == "nt":
                # Kill cả cây tiến trình (claude spawn node con)
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)],
                               capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                # Every registrant starts its child with start_new_session, so the child leads its own process group:
                # signal the whole group so a CLI's own children (agy, codex tools) do not outlive Stop. Checked first,
                # because a child sharing Javis's group would take Javis down with it.
                import signal as _signal
                if os.getpgid(p.pid) == p.pid:
                    os.killpg(p.pid, _signal.SIGTERM)
                else:
                    p.terminate()
        except Exception:
            try:
                p.terminate()
            except Exception:
                pass
    n = len(procs)
    try:
        import claude_sdk_engine
        n += claude_sdk_engine.cancel_all(tag)
    except Exception:
        pass
    return n


def _yield_cpu(p) -> None:
    """An engine process just started runs below the web server's CPU priority (cpu_yield.py, 2026-12-21)."""
    try:
        import cpu_yield
        cpu_yield.lower(p.pid)
    except Exception:  # noqa: BLE001 - never worth a failed turn
        pass


def _kill_tree(p, grace_s: float = 2.0):
    """Giết 1 tiến trình claude/codex VÀ TOÀN BỘ cây con (node) - dùng cho watchdog idle-timeout.
    Tiến trình treo (kẹt auth / flail trên path không tồn tại) nếu không giết sẽ sống mãi, ngốn
    RAM/CPU và làm treo server một-tiến-trình. POSIX dùng killpg (cần start_new_session=True).

    TERM trước, KILL sau (16/08): SIGKILL thẳng tay có thể rơi đúng lúc CLI đang GHI
    ~/.claude/.credentials.json (refresh token OAuth) - file cụt nửa chừng là "tự nhiên bị
    đăng xuất", đúng triệu chứng chủ báo. Cho `grace_s` giây để nó kịp đóng file; vẫn lì
    thì KILL như cũ. Hàm chạy trong THREAD watchdog nên chờ 2 giây không chặn event loop."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)],
                           capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
            return
        import signal as _signal
        try:
            pgid = os.getpgid(p.pid)
        except Exception:
            pgid = None
        try:
            if pgid is not None:
                os.killpg(pgid, _signal.SIGTERM)
            else:
                p.terminate()
        except Exception:
            pass
        het = time.time() + max(0.0, grace_s)
        while time.time() < het:
            if p.poll() is not None:
                return
            time.sleep(0.1)
        try:
            if pgid is not None:
                os.killpg(pgid, _signal.SIGKILL)
            else:
                p.kill()
        except Exception:
            try:
                p.kill()
            except Exception:
                pass
    except Exception:
        pass


# Thư mục cài binary hay gặp mà PATH của TIẾN TRÌNH NỀN thường không có. macOS đau nhất:
# tiến trình chạy qua launchd (hoặc `nohup` do install.sh đẻ ra, hoặc app bật từ Finder) nhận
# PATH tối giản `/usr/bin:/bin:/usr/sbin:/sbin`, nên `claude`/`codex` cài bằng Homebrew - Apple
# Silicon để ở /opt/homebrew/bin - hay bằng nvm đều "không tìm thấy", dù gõ trong Terminal vẫn
# chạy ngon. Triệu chứng ở tầng trên là danh sách model rỗng mà không lý do.
_THU_MUC_BIN_THEM = (
    "/opt/homebrew/bin",          # Homebrew trên Apple Silicon
    "/usr/local/bin",             # Homebrew trên Intel + npm global mặc định
    "/opt/homebrew/opt/node/bin",
    "~/.local/bin",
    "~/.npm-global/bin",
    "~/.bun/bin",
    "~/.volta/bin",
    "~/Library/pnpm",             # pnpm global trên macOS
    "~/.yarn/bin",
)

# WINDOWS: y hệt câu chuyện trên nhưng đau hơn một bậc, vì PATH trên Windows nằm trong
# REGISTRY và bị ghi bởi mọi installer. Ba đường hỏng thật, chủ dự án gặp đủ cả ba khi cài
# mới trên Windows (16/09):
#   1. Server chạy nền (start-javis.vbs / JAVIS OS.bat) giữ PATH của LÚC NÓ BẬT. Cài CLI sau
#      đó thì tiến trình đang chạy không thấy, dù gõ trong terminal mới vẫn chạy ngon.
#   2. `setx PATH ...` CẮT ở 1024 ký tự. Một installer dùng setx trên máy có PATH dài là
#      PATH người dùng bị cắt cụt vĩnh viễn - đúng lúc cài Antigravity CLI xong thì
#      `%APPDATA%\npm` bay khỏi PATH và Javis báo cau_thieu_cli("claude", "Claude") cho một CLI vẫn
#      đang nằm nguyên trên ổ đĩa.
#   3. npm global, nvm-windows, volta, scoop, bun, pnpm mỗi thứ một thư mục khác nhau.
# Nên: soi thêm các thư mục dưới đây, VÀ ghi nhớ chỗ đã từng thấy (xem _nho_binary).
_THU_MUC_BIN_WINDOWS = (
    r"%APPDATA%\npm",                         # npm install -g (mặc định)
    r"%LOCALAPPDATA%\npm",
    r"%ProgramFiles%\nodejs",
    r"%ProgramFiles(x86)%\nodejs",
    r"%USERPROFILE%\.local\bin",              # installer chính chủ của claude / grok / agy
    r"%LOCALAPPDATA%\Programs\antigravity",
    r"%LOCALAPPDATA%\Programs\grok",
    # Where the official Windows installers really put them (seen on a clean windows-latest
    # runner, 0.439.0): agy.exe under %LOCALAPPDATA%\agy\bin, grok.exe under ~\.grok\bin. Both
    # only add themselves to the USER PATH in the registry, which a Javis started right after
    # the install (setup wizard, "Open now") does not have yet.
    r"%LOCALAPPDATA%\agy\bin",
    r"%USERPROFILE%\.grok\bin",
    r"%LOCALAPPDATA%\Volta\bin",
    r"%USERPROFILE%\.bun\bin",
    r"%LOCALAPPDATA%\pnpm",
    r"%USERPROFILE%\scoop\shims",
    r"%ProgramData%\chocolatey\bin",
    r"%NVM_SYMLINK%",                          # nvm-windows: thư mục nối tới bản Node đang dùng
    r"%NVM_HOME%",
)


_RX_BIEN_WIN = re.compile(r"%([^%]+)%")


def _thu_muc_bin_windows() -> list:
    """Các thư mục cài binary trên Windows, đã bung biến môi trường. Bỏ cái nào không có.

    Tự bung `%TEN%` thay vì gọi `os.path.expandvars`: hàm đó chỉ hiểu cú pháp `%TEN%` khi
    CHẠY TRÊN Windows (ntpath), nên trên Linux/mac nó trả về nguyên chuỗi và cả danh sách này
    thành vô dụng - tức là phần code chỉ Windows mới dùng lại là phần không test được ở CI.
    Tự bung thì hành vi giống nhau ở mọi hệ, và test chạy được.
    """
    ra = []
    for mau in _THU_MUC_BIN_WINDOWS:
        try:
            thieu = []

            def _the(m):
                v = os.environ.get(m.group(1), "")
                if not v:
                    thieu.append(m.group(1))
                return v

            d = _RX_BIEN_WIN.sub(_the, mau)
            if thieu or not d:
                continue
            d = d.replace("\\", os.sep) if os.sep != "\\" else d
            if os.path.isdir(d):
                ra.append(d)
        except Exception:
            pass
    return ra


def _duong_dan_tim_binary() -> str:
    """PATH hiện tại CỘNG các thư mục cài quen thuộc. PATH thật đứng trước để không đổi ưu tiên."""
    parts = [os.environ.get("PATH", "")]
    if os.name == "nt":
        parts += _thu_muc_bin_windows()
    for d in _THU_MUC_BIN_THEM:
        try:
            parts.append(str(Path(d).expanduser()))
        except Exception:
            pass
    try:
        # nvm: mỗi bản Node một thư mục bin riêng. Bản mới nhất trước (sort ngược theo tên).
        nvm = sorted((_home_dir() / ".nvm" / "versions" / "node").glob("*/bin"), reverse=True)
        parts += [str(p) for p in nvm[:5]]
    except Exception:
        pass
    if os.name == "nt":
        try:
            # nvm-windows: mỗi bản Node một thư mục riêng dưới %NVM_HOME%\vX.Y.Z.
            nvm_home = os.path.expandvars(r"%NVM_HOME%")
            if "%" not in nvm_home and os.path.isdir(nvm_home):
                ban = sorted(Path(nvm_home).glob("v*"), reverse=True)
                parts += [str(p) for p in ban[:5]]
        except Exception:
            pass
    return os.pathsep.join(p for p in parts if p)


# ---- GHI NHỚ chỗ đã từng thấy binary ----
# Đây là hàng rào cho ca số 2 ở trên: PATH bị cắt cụt hay bị một installer khác ghi đè thì
# binary VẪN nằm nguyên trên ổ đĩa, chỉ là không ai chỉ đường tới nó nữa. Ghi nhớ đường dẫn
# TUYỆT ĐỐI lúc tìm được, rồi lần sau PATH hỏng vẫn còn một chỗ để hỏi lại.
#
# Hai điều kiện cố ý: chỉ dùng bản nhớ khi PATH đã TRƯỢT (không bao giờ đè lên thứ PATH đang
# chỉ tới), và luôn kiểm file còn tồn tại (gỡ CLI thật thì phải báo là chưa cài, không được
# giữ một đường dẫn chết).
_BIN_NHO_FILE = "bin_paths.json"
_BIN_NHO = {"data": None}


def _state_dir() -> Path:
    """Thư mục state của Javis. Đọc env trực tiếp để claude_cli không phải import config."""
    d = os.getenv("JAVIS_STATE_DIR", "").strip()
    return Path(d) if d else Path(__file__).resolve().parent


def _doc_bin_nho() -> dict:
    if _BIN_NHO["data"] is None:
        try:
            f = _state_dir() / _BIN_NHO_FILE
            _BIN_NHO["data"] = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        except Exception:
            _BIN_NHO["data"] = {}
    return _BIN_NHO["data"] if isinstance(_BIN_NHO["data"], dict) else {}


def _nho_binary(ten: str, duong_dan: str) -> None:
    cu = _doc_bin_nho()
    if cu.get(ten) == duong_dan:
        return
    cu[ten] = duong_dan
    _BIN_NHO["data"] = cu
    try:
        d = _state_dir()
        d.mkdir(parents=True, exist_ok=True)
        (d / _BIN_NHO_FILE).write_text(json.dumps(cu, ensure_ascii=False, indent=2),
                                       encoding="utf-8")
    except Exception:
        pass          # không ghi được thì thôi, bản nhớ chỉ là tiện ích


def _binary_da_nho(ten: str) -> Optional[str]:
    p = str(_doc_bin_nho().get(ten) or "")
    if not p:
        return None
    try:
        if not os.path.isfile(p):
            return None
    except Exception:
        return None
    print(f"[tim_binary] PATH không còn '{ten}', dùng lại chỗ đã nhớ: {p}", file=sys.stderr)
    return p


# In-memory answers of `find_binary`, keyed by (name, PATH, home).
#
# Why: `shutil.which` stats every PATH folder times every PATHEXT suffix, twice (real PATH, then the
# widened one), so a lookup is hundreds of filesystem calls. `_providers_view` asks for several binaries
# on hot paths (every GET /settings, every background turn's engine swap), all on the event loop. On
# 2026-12-06 a machine thrashing under memory pressure stalled one such lookup of `grok` for 92.9 s
# and the whole server froze with it. A found path is kept 5 minutes and dropped as soon as the file is
# gone; a miss is kept 30 seconds, so a binary installed meanwhile shows up on the next Re-check.
_BIN_CACHE: dict = {}
_BIN_CACHE_HIT_TTL = 300.0
_BIN_CACHE_MISS_TTL = 30.0
_BIN_CACHE_LOCK = threading.Lock()


def forget_binaries(misses_only: bool = False) -> None:
    """Drop the cached binary lookups (after an install, or from a test). `misses_only`: only the "not installed"
    answers, for the status of a card, which a person reads right after installing the program."""
    with _BIN_CACHE_LOCK:
        for key in [k for k, (_ts, path) in _BIN_CACHE.items() if path is None or not misses_only]:
            del _BIN_CACHE[key]


def tim_binary(ten: str) -> Optional[str]:
    """`shutil.which` nhưng soi thêm thư mục cài quen thuộc, và nhớ chỗ đã từng thấy."""
    p = shutil.which(ten) or shutil.which(ten, path=_duong_dan_tim_binary())
    if p:
        _nho_binary(ten, p)
        return p
    return _binary_da_nho(ten)


def find_binary(ten: str) -> Optional[str]:
    """`tim_binary` with its answers cached in memory (see `_BIN_CACHE`): a hit for 5 minutes while the file
    still exists, a miss for 30 seconds. For callers on hot paths. `tim_binary` itself stays as it is: the
    improvement trials check its source by hash (improvement_trial_selection._DISCOVERY_CODE)."""
    try:
        home = str(_home_dir())
    except Exception:
        home = ""
    key = (ten, os.environ.get("PATH", ""), home)
    now = time.monotonic()
    with _BIN_CACHE_LOCK:
        hit = _BIN_CACHE.get(key)
    if hit is not None:
        ts, path = hit
        if path is None:
            if now - ts < _BIN_CACHE_MISS_TTL:
                return None
        elif now - ts < _BIN_CACHE_HIT_TTL:
            try:
                if os.path.isfile(path):
                    return path
            except Exception:
                pass
    path = tim_binary(ten)
    with _BIN_CACHE_LOCK:
        _BIN_CACHE[key] = (time.monotonic(), path)
    return path


def _sdk_bundled_claude() -> Optional[str]:
    try:
        import importlib.util
        spec = importlib.util.find_spec("claude_agent_sdk")
        exe = Path(spec.origin).parent / "_bundled" / "claude.exe"
        return str(exe) if exe.is_file() else None
    except Exception:
        return None


def _is_windows() -> bool:
    return os.name == "nt"


def is_batch_script(path: str) -> bool:
    """A .cmd/.bat file, which Windows runs through cmd.exe (PATHEXT may hand it back as `.CMD`)."""
    return str(path or "").rstrip(". ").lower().endswith((".cmd", ".bat"))


# A real Claude Code executable is tens of MB. The npm package also ships a tiny placeholder
# `bin/claude.exe` that its postinstall replaces, so anything this small is not the CLI.
_NATIVE_EXE_MIN_BYTES = 1 << 20
_RX_SHIM_EXE = re.compile(r'%~?dp0%?[\\/]([^"\r\n%]*?claude[^"\\/\r\n%]*\.exe)', re.I)


def native_claude_exe(cli: Optional[str]) -> Optional[str]:
    """The native `claude.exe` to run instead of npm's `claude.cmd` shim on Windows, else `cli` unchanged.

    claude-agent-sdk refuses to spawn a .cmd/.bat as the CLI (cmd.exe re-parses the command line,
    so arguments can inject commands: the "BatBadBut" class). Javis handed the SDK whatever PATH
    resolved, and `npm install -g` puts `claude.cmd` there, so once the SDK updated itself every
    Claude turn on such a machine died with "Refusing to execute batch script" (owner, 2026-11-10).
    The executable is nearly always on the machine already: recent npm packages ship it next to
    the shim, and the native installer puts one in ~/.local/bin. Returns the shim itself when no
    executable is found, so callers that spawn it directly keep working as before."""
    if not cli or not _is_windows() or not is_batch_script(cli):
        return cli
    shim = Path(cli)
    cands = []
    try:
        text = shim.read_text(encoding="utf-8", errors="ignore")[:8192]
        for m in _RX_SHIM_EXE.finditer(text):
            cands.append(shim.parent / m.group(1).replace("\\", "/"))
    except Exception:
        pass
    pkg = shim.parent / "node_modules" / "@anthropic-ai"
    cands += [pkg / "claude-code" / "bin" / "claude.exe",
              pkg / "claude-code-win32-x64" / "claude.exe",
              pkg / "claude-code-win32-arm64" / "claude.exe",
              shim.parent / "claude.exe",
              _home_dir() / ".local" / "bin" / "claude.exe"]
    for path in (None, _duong_dan_tim_binary()):
        try:
            hit = shutil.which("claude.exe", path=path)
        except Exception:
            hit = None
        if hit and hit.lower().endswith(".exe"):      # PATHEXT can answer "claude.exe.cmd"
            cands.append(Path(hit))
    for c in cands:
        try:
            if c.is_file() and c.stat().st_size >= _NATIVE_EXE_MIN_BYTES:
                return str(c)
        except Exception:
            pass
    return cli


def claude_cli_for_sdk() -> str:
    """The `cli_path` to hand claude-agent-sdk, or "" to let the SDK pick its own bundled binary.

    Never a .cmd/.bat on Windows: the SDK refuses those, while its Windows wheel bundles a
    claude.exe that works. Never the SDK's own `_bundled` binary either (see claude_sdk_engine)."""
    cli = (os.environ.get("JAVIS_CLAUDE_CLI") or "").strip() or (tim_binary("claude") or "")
    if not cli or "_bundled" in cli.replace("\\", "/"):
        return ""
    cli = native_claude_exe(cli) or ""
    if _is_windows() and is_batch_script(cli):
        return ""
    return cli


_SDK_CLI_ENV = {"set": ""}      # the value Javis itself put in JAVIS_CLAUDE_CLI, never the user's


def use_native_claude_for_sdk() -> None:
    """Windows: point JAVIS_CLAUDE_CLI at a native claude.exe when PATH resolves npm's shim.

    Why an environment variable: claude_sdk_engine.py and `tim_binary` are both pinned (the
    native qualification evidence hashes the first, improvement_trial_selection the second), and
    the one thing both read before PATH is JAVIS_CLAUDE_CLI. Setting it keeps the chat engine and
    the trial resolver on the same executable. With only the shim on the machine it is set to the
    SDK's bundled claude.exe: the engine drops a "_bundled" path and the SDK picks that file.
    A value the user set is respected, unless it names a batch script the SDK would refuse."""
    if not _is_windows():
        return
    cur = (os.environ.get("JAVIS_CLAUDE_CLI") or "").strip()
    ours = _SDK_CLI_ENV["set"]
    base = cur if (cur and cur != ours) else (tim_binary("claude") or "")
    if not is_batch_script(base):
        if cur and cur == ours:           # PATH now resolves a real executable: step out of the way
            os.environ.pop("JAVIS_CLAUDE_CLI", None)
            _SDK_CLI_ENV["set"] = ""
        return
    exe = native_claude_exe(base) or ""
    want = exe if (exe and not is_batch_script(exe)) else (_sdk_bundled_claude() or "")
    if want and want != cur:
        os.environ["JAVIS_CLAUDE_CLI"] = want
        _SDK_CLI_ENV["set"] = want
        print(f"[claude] the SDK refuses batch scripts, using {want} instead of {base}", file=sys.stderr)


_NATIVE_EXE_CACHE: dict = {}


def find_claude_cli() -> Optional[str]:
    """Find the claude CLI. On Windows a native claude.exe wins over npm's claude.cmd shim.

    The shim-to-exe step (two more `shutil.which` scans) is cached like `find_binary`, for the same reason."""
    raw = _find_claude_cli_raw()
    if not raw or not _is_windows() or not is_batch_script(raw):
        return native_claude_exe(raw)
    now = time.monotonic()
    hit = _NATIVE_EXE_CACHE.get(raw)
    if hit and now - hit[0] < _BIN_CACHE_HIT_TTL:
        try:
            if os.path.isfile(hit[1]):
                return hit[1]
        except Exception:
            pass
    exe = native_claude_exe(raw)
    _NATIVE_EXE_CACHE[raw] = (now, exe)
    return exe


def _find_claude_cli_raw() -> Optional[str]:
    """Tìm claude CLI trên máy. Cửa thoát JAVIS_CLAUDE_BIN cho máy cài chỗ lạ.

    Có env override để ĐỒNG BỘ với `grok` (JAVIS_GROK_BIN), `agy` (JAVIS_AGY_BIN) và `codex`
    (JAVIS_CODEX_BIN): trước đây đúng cái CLI quan trọng nhất lại là cái duy nhất không có
    đường chỉ tay, nên máy cài vào chỗ lạ thì hết cách ngoài sửa PATH."""
    envp = (os.environ.get("JAVIS_CLAUDE_BIN") or "").strip()
    if envp:
        try:
            if Path(envp).exists():
                return envp
        except Exception:
            pass
    cli = find_binary("claude")
    if cli:
        return cli
    if os.name == "nt":
        # npm global có thể nằm ở APPDATA hoặc LOCALAPPDATA tuỳ cách cài Node; nvm-windows
        # thì mỗi bản Node một thư mục riêng. Liệt kê thẳng vì đây là ca hay gặp nhất khi
        # cài mới trên Windows.
        goc = [os.environ.get("APPDATA", ""), os.environ.get("LOCALAPPDATA", "")]
        candidates = [
            Path(os.environ.get("USERPROFILE", "")) / ".local" / "bin" / "claude.exe",
            Path(os.environ.get("USERPROFILE", "")) / ".local" / "bin" / "claude.EXE",
        ]
        for g in goc:
            if g:
                candidates += [Path(g) / "npm" / "claude.cmd", Path(g) / "npm" / "claude.exe"]
        for d in _thu_muc_bin_windows():
            candidates += [Path(d) / "claude.cmd", Path(d) / "claude.exe"]
        for p in candidates:
            try:
                if p.exists():
                    _nho_binary("claude", str(p))
                    return str(p)
            except Exception:
                pass
    for p in ("/usr/local/bin/claude", "~/.local/bin/claude", "~/.npm-global/bin/claude"):
        path = Path(p).expanduser()
        if path.exists():
            return str(path)
    return _binary_da_nho("claude") or packaged_app_claude()


_PACKAGED_WARNED = {"path": ""}


def packaged_app_claude() -> Optional[str]:
    """Windows: a Claude Code that npm installed from inside a packaged (MSIX) app, such as Claude Desktop.

    Windows redirects %APPDATA% for every process a packaged app starts, so `npm install -g` run from a
    terminal inside that app writes to %LOCALAPPDATA%\\Packages\\<app>\\LocalCache\\Roaming\\npm instead of
    %APPDATA%\\npm. Only processes inside the app see that copy: a Javis started inside it works, the same Javis
    restarted by the watchdog (Task Scheduler) reports Claude Code missing, and reinstalling from the app repeats
    it (2026-12-02). The file itself is an ordinary executable any process of the user can run, so it is the last
    place looked. `claude update` run through it reinstalls into the real %APPDATA%\\npm, which then wins."""
    if not _is_windows():
        return None
    local = (os.environ.get("LOCALAPPDATA") or "").strip()
    if not local:
        return None
    try:
        hits = sorted(Path(local, "Packages").glob(
            "*/LocalCache/Roaming/npm/node_modules/@anthropic-ai/claude-code/bin/claude.exe"))
    except Exception:
        return None
    for exe in hits:
        try:
            if exe.is_file() and exe.stat().st_size >= _NATIVE_EXE_MIN_BYTES:
                if _PACKAGED_WARNED["path"] != str(exe):
                    _PACKAGED_WARNED["path"] = str(exe)
                    print(f"[claude] Claude Code is only in an app's private AppData ({exe}): it was installed from "
                          "inside a packaged app such as Claude Desktop. Using it; install it from a normal "
                          "PowerShell to fix this for good.", file=sys.stderr)
                return str(exe)
        except Exception:
            pass
    return None


# Câu nói khi KHÔNG tìm thấy một CLI. Phải nói ba thứ, vì thiếu thứ nào người dùng cũng tắc:
# cài bằng lệnh nào, PHẢI KHỞI ĐỘNG LẠI JAVIS sau khi cài (tiến trình đang chạy giữ PATH cũ,
# đây là chỗ mọi người mắc đúng một lần rồi tưởng cài hỏng), và cửa thoát khi máy cài chỗ lạ.
_LENH_CAI_CLI = {
    "claude": ("npm install -g @anthropic-ai/claude-code", "JAVIS_CLAUDE_BIN"),
    "codex": ("npm install -g @openai/codex", "JAVIS_CODEX_BIN"),
    "agy": ("irm https://antigravity.google/cli/install.ps1 | iex  (Windows) hoặc "
            "curl -fsSL https://antigravity.google/cli/install.sh | bash", "JAVIS_AGY_BIN"),
    "grok": ("irm https://x.ai/cli/install.ps1 | iex  (Windows) hoặc "
             "curl -fsSL https://x.ai/cli/install.sh | bash", "JAVIS_GROK_BIN"),
}


def cau_thieu_cli(ten: str, nhan: str = "") -> str:
    """Câu báo thiếu CLI, nói đủ để người dùng tự đi tiếp."""
    lenh, env = _LENH_CAI_CLI.get(ten, ("", ""))
    hien = nhan or ten
    cau = f"{hien} CLI chưa cài"
    en = f"{hien} CLI is not installed"
    if lenh:
        cau += f". Cài: {lenh}"
        en += ". Install: " + lenh.replace("  (Windows) hoặc ", "  (Windows) or ")
    cau += (". Cài rồi vẫn thấy dòng này thì KHỞI ĐỘNG LẠI JAVIS: tiến trình đang chạy giữ "
            "PATH của lúc nó bật nên không thấy binary vừa cài")
    en += (". Still seeing this after installing? RESTART JAVIS: the running process keeps the "
           "PATH from when it started, so it cannot see the newly installed binary")
    if os.name == "nt":
        cau += (". Windows: một số installer ghi PATH bằng `setx` và cắt PATH ở 1024 ký tự, "
                "làm biến mất thư mục npm - lúc đó chỉ thẳng đường dẫn bằng biến môi trường "
                f"{env}")
        en += (". Windows: some installers write PATH with `setx`, which cuts PATH at 1024 characters "
               "and drops the npm folder - in that case point to the binary with the environment "
               f"variable {env}")
        # 2026-12-02: a CLI installed from a terminal inside a packaged app (Claude Desktop) lands in that app's
        # private AppData, which Javis outside the app cannot see (see packaged_app_claude).
        cau += (". Cài từ cửa sổ dòng lệnh BÊN TRONG một app (ví dụ Claude Desktop) thì Windows cất CLI vào vùng "
                "riêng của app đó, Javis chạy ngoài app không thấy: hãy cài lại từ PowerShell mở bằng menu Start")
        en += (". Installed from a terminal INSIDE an app (for example Claude Desktop)? Windows keeps the CLI in "
               "that app's private folder, which Javis outside the app cannot see: install it again from a "
               "PowerShell opened from the Start menu")
    return localefmt.chu(cau + ".", en + ".")


# ---- Danh sách model của gói Claude Code, đọc từ CHÍNH BINARY `claude` ----
#
# Vì sao phải có: provider `anthropic-cli` chạy bằng đăng nhập của Claude Code, mà Javis KHÔNG
# được đọc token đó (Anthropic cấm - xem claude_auth.py), nên từ 0.26.17 nó không còn nguồn
# danh sách model nào ngoài `anthropic_api_key`. Phần đông người dùng chạy gói thuê bao và
# không có key, nên trình chọn model rơi về mấy alias ghi cứng trong config.py - và một khi
# `settings.json` đã nhớ một danh sách cũ thì danh sách ĐÓ đè luôn bản mặc định mới, tức là
# nâng cấp Javis cũng không thấy dòng model mới. Đúng lỗi chủ repo báo 05/09: cài xong bản
# mới vẫn không có Fable 5.1.
#
# Nguồn mới ở đây KHÔNG đụng vào bất cứ thứ gì của người dùng: binary `claude` nhúng sẵn danh
# mục model của chính nó (thử `claude --model tên-bậy` là nó tự nói "isn't described by this
# version's model catalog"), nên đọc file binary ra là biết bản CLI đang cài hiểu những model
# nào. Cập nhật Claude Code là danh sách tự mới theo, khỏi sửa code Javis - đúng thứ đường
# mượn token ngày trước làm được, mà lần này không chạm credential của ai.
#
# Đây là HEURISTIC trên dữ liệu nội bộ của CLI, nên nó fail-soft: đọc không ra thì trả None và
# caller giữ nguyên catalog mặc định, chứ không bao giờ làm hỏng trình chọn model.
_RX_MODEL_ID = re.compile(rb'"(claude-[a-z]+-[0-9][0-9a-z-]{0,24})"')
_MAX_QUET_MB = 600            # binary Claude Code ~215MB; quá ngưỡng này là file lạ, không quét
_MODELS_CACHE = {"sig": None, "ids": None}


def tach_phien_ban(mid: str):
    """`claude-opus-4-5-20251101` -> ("opus", (4, 5), 1). None = không phải model id.

    Số thứ ba là cờ "có gắn ngày". Tách ngày ra khỏi số phiên bản là bắt buộc chứ không phải
    làm đẹp: `claude-opus-4-20250514` mà để nguyên thì nó thành phiên bản 4.20250514, tức mới
    hơn cả `claude-opus-4-8` - trình chọn model sẽ bày một bản chụp năm ngoái lên đầu.

    Lọc ở đây cũng là chỗ duy nhất phân biệt model thật với chuỗi trùng khuôn: binary còn chứa
    `claude-code-20250219` (tên client) và `claude-desktop-3p`. Luật: sau `claude-` phải là
    một TÊN DÒNG toàn chữ, rồi tới một số phiên bản tối đa 2 chữ số - ngày tháng 8 chữ số
    không bao giờ là số hiệu dòng.
    """
    parts = (mid or "").split("-")
    if len(parts) < 3 or parts[0] != "claude" or not parts[1].isalpha():
        return None
    if not (parts[2].isdigit() and len(parts[2]) <= 2):
        return None
    so = []
    for x in parts[2:]:
        if not x.isdigit():
            return None
        so.append(int(x))
    ngay = 1 if so[-1] > 9999 else 0
    if ngay:
        so = so[:-1]
    return parts[1], tuple(so), ngay


def bac_phien_ban(ver) -> tuple:
    """Số phiên bản -> khoá sắp xếp MỚI NHẤT TRƯỚC, đệm về đủ 2 cấp.

    Đệm là phần dễ quên: `claude-opus-4` là (4,) còn `claude-opus-4-8` là (4, 8). So thẳng thì
    tuple ngắn thắng, tức bản 4 trần đứng trên 4.8. Đệm số 0 vào rồi mới đổi dấu thì đúng thứ
    tự người ta mong: 5.1 > 5 > 4.8 > 4.
    """
    v = tuple(ver[:2])
    v = v + (0,) * (2 - len(v))
    return tuple(-n for n in v)


def _doc_id_model(path: Path) -> list:
    """Mọi model id nhúng trong một file, đọc theo khối để không nuốt 200MB vào RAM."""
    ra = []
    thay = set()
    with path.open("rb") as f:
        du = b""
        while True:
            khoi = f.read(1 << 22)
            if not khoi:
                break
            buf = du + khoi
            for m in _RX_MODEL_ID.finditer(buf):
                mid = m.group(1).decode("ascii", "ignore")
                if mid not in thay:
                    thay.add(mid)
                    ra.append(mid)
            du = buf[-64:]        # id bị cắt ngang ranh giới khối vẫn bắt được ở vòng sau
    return ra


def _file_co_danh_muc() -> Optional[Path]:
    """File chứa danh mục model: binary native, hoặc `cli.js` khi cài bằng npm.

    Bản npm trên Windows là một file .cmd vài trăm byte trỏ sang cli.js, nên quét thẳng nó thì
    không ra gì - phải lần sang bundle thật.
    """
    cli = find_claude_cli()
    if not cli:
        return None
    try:
        p = Path(os.path.realpath(cli))
    except Exception:
        return None
    try:
        if p.is_file() and p.stat().st_size > (1 << 20):
            return p
    except OSError:
        return None
    goc = p.parent
    for phu in ("node_modules/@anthropic-ai/claude-code/cli.js",
                "../lib/node_modules/@anthropic-ai/claude-code/cli.js",
                "../node_modules/@anthropic-ai/claude-code/cli.js"):
        try:
            q = (goc / phu).resolve()
            if q.is_file():
                return q
        except OSError:
            continue
    return p if p.is_file() else None


def _claude_config_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"))


def _catalog_cache_files() -> list:
    """Claude Code's own model-catalog cache (`<config dir>/cache/model-catalog/*.json`).

    Claude Code downloads the model list from Anthropic and keeps it here, so a model released
    after the installed binary was built appears here first. The file holds model names only,
    no credential, so reading it stays within the rule set in the module header.
    """
    folder = _claude_config_dir() / "cache" / "model-catalog"
    try:
        return sorted(f for f in folder.glob("*.json") if f.is_file())
    except OSError:
        return []


def _catalog_cache_ids(files) -> list:
    """Model ids listed in the catalog cache files. A file that fails to parse is skipped."""
    out = []
    for f in files or []:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            models = (((data.get("catalog") or {}).get("config") or {}).get("models")) or []
        except Exception:  # noqa: BLE001 - a broken cache file must not hide the binary's list
            continue
        for m in models:
            mid = str((m or {}).get("id") or "") if isinstance(m, dict) else ""
            if mid and tach_phien_ban(mid) and mid not in out:
                out.append(mid)
    return out


_FAMILY_TIERS = ("fable", "mythos", "opus", "sonnet", "haiku")


def sort_models(ids) -> list:
    """Full model ids -> family aliases first, then the ids NEWEST first. Anything that is not a model id is dropped.

    Families go strongest tier first; inside a family the newer version comes first, and the
    undated id sits above the dated one (`claude-haiku-4-5` before `claude-haiku-4-5-20251001`) because that is the
    name people type. Aliases in the input are ignored and rebuilt from the ids, so the result has no duplicates.
    """
    hop, seen = [], set()
    for mid in ids or []:
        v = tach_phien_ban(mid)
        if v and mid not in seen:
            seen.add(mid)
            hop.append((v[0], v[1], v[2], mid))
    if not hop:
        return []
    moi_nhat = {}
    for fam, ver, _, _ in hop:
        if ver > moi_nhat.get(fam, ()):
            moi_nhat[fam] = ver
    # Known families go by tier, strongest first: by version alone Haiku 5.5 would sit above Fable 5.2. A family this
    # code has never heard of follows them, newest version first, so a new line still shows without a code change.
    def _tier(fam):
        return _FAMILY_TIERS.index(fam) if fam in _FAMILY_TIERS else len(_FAMILY_TIERS)
    hop.sort(key=lambda x: (_tier(x[0]), bac_phien_ban(moi_nhat[x[0]]), x[0], bac_phien_ban(x[1]), x[2], x[3]))
    alias = []
    for fam, _, _, _ in hop:
        if fam not in alias:
            alias.append(fam)
    return alias + [mid for _, _, _, mid in hop]


def merge_models(live, shipped) -> list:
    """The catalog read from the installed `claude` binary, plus the models this Javis release ships with.

    Owner report 2026-11-10: Fable 5.2 was out and Javis did not list it. The binary's catalog was the ONLY list
    shown, so a machine whose Claude Code had not updated yet (Docker waits for a new image, the daily updater can
    fail) never saw a model that the Javis release already knew. The union means either side can bring a new model.
    """
    return sort_models(list(live or []) + list(shipped or []))


def list_models() -> Optional[list]:
    """Model của gói Claude Code: alias đứng trước, rồi id đầy đủ MỚI NHẤT trước.

    None = không đọc được (chưa cài CLI, file lạ, hoặc bản CLI không nhúng danh mục) - caller
    giữ nguyên catalog đang có. Kết quả nhớ theo (đường dẫn, cỡ file, mtime) nên cập nhật
    Claude Code là lần hỏi sau tự quét lại, còn bình thường thì không đụng đĩa.
    """
    p = _file_co_danh_muc()
    catalog_files = _catalog_cache_files()
    if not p and not catalog_files:
        return None
    try:
        sig = []
        if p:
            st = p.stat()
            if st.st_size > _MAX_QUET_MB * (1 << 20):
                p = None
            else:
                sig.append((str(p), st.st_size, st.st_mtime_ns))
        for f in catalog_files:
            st = f.stat()
            sig.append((str(f), st.st_size, st.st_mtime_ns))
        sig = tuple(sig)
    except OSError:
        return None
    if not sig:
        return None
    if _MODELS_CACHE["sig"] == sig:
        return list(_MODELS_CACHE["ids"]) if _MODELS_CACHE["ids"] else None
    tho = []
    if p:
        try:
            tho = _doc_id_model(p)
        except Exception:
            tho = []
    # Models Anthropic ships after the installed CLI was built (Fable 5.2, 2026-11) are not in
    # the binary: Claude Code fetches them into its model-catalog cache. Merge that list in.
    for mid in _catalog_cache_ids(catalog_files):
        if mid not in tho:
            tho.append(mid)
    ket_qua = sort_models(tho)[:40]
    if not ket_qua:
        _MODELS_CACHE.update(sig=sig, ids=None)
        return None
    _MODELS_CACHE.update(sig=sig, ids=list(ket_qua))
    return ket_qua


# ---- Binary `claude` có cờ nào: dò một lần rồi nhớ ----
#
# Cùng bài học với `antigravity_cli.co_co`: truyền một cờ bản CLI chưa có là nó thoát ngay với
# "unknown option", hỏng TRỌN lượt chat chỉ vì một tuỳ chọn phụ. Máy người dùng cài Claude Code
# từ đời nào cũng có, nên mọi cờ mới phải đi qua đây trước.
_CO_CACHE = {"sig": None, "help": ""}


_HELP_TIMEOUT = 20.0
_HELP_RETRY_S = 120.0     # a probe that got no answer (busy machine, broken binary) is asked again after this long
_HELP_WARMING = {"thread": None}
_HELP_LOCK = threading.Lock()


def _on_event_loop() -> bool:
    """True when the caller runs on a thread with a running asyncio loop (the server's loop)."""
    try:
        asyncio.get_running_loop()
        return True
    except RuntimeError:
        return False


def _help_sig():
    cli = find_claude_cli()
    if not cli:
        return None
    try:
        st = Path(cli).stat()
        return (cli, st.st_size, st.st_mtime_ns)
    except OSError:
        return (cli, 0, 0)


def _probe_help(sig) -> str:
    """Run `claude --help` (bounded, whole tree killed on timeout) and cache it under `sig`."""
    import winproc
    try:
        rc, txt = winproc.run_capture([sig[0], "--help"], timeout=_HELP_TIMEOUT)
        if rc is None:
            txt = ""        # cut off: half a help text would say a flag is missing for good
    except Exception:
        txt = ""
    _CO_CACHE.update(sig=sig, help=txt, ts=time.monotonic())
    return txt


def _help_known(sig) -> bool:
    """The cached text still answers for this binary. An empty one only for a while, so a start on a busy machine does
    not switch every newer flag off until the next restart."""
    return _CO_CACHE["sig"] == sig and bool(
        _CO_CACHE["help"] or time.monotonic() - (_CO_CACHE.get("ts") or 0.0) < _HELP_RETRY_S)


def warm_help() -> None:
    """Fill the `--help` cache now. Blocking: call it from a worker thread (server start-up does)."""
    sig = _help_sig()
    if sig and not _help_known(sig):
        _probe_help(sig)


def _warm_help_in_background() -> None:
    with _HELP_LOCK:
        t = _HELP_WARMING["thread"]
        if t is not None and t.is_alive():
            return
        t = threading.Thread(target=warm_help, name="claude-help-warm", daemon=True)
        _HELP_WARMING["thread"] = t
        t.start()


def _help_text() -> str:
    """`claude --help`, nhớ theo (đường dẫn, cỡ file, mtime) nên cập nhật CLI là dò lại.

    Never runs the probe on the event loop: `co_co` is asked from turn code (`main._cli_do_sau`), and on
    2026-12-06 a cold cache there froze the server for 61 s. On the loop with a cold cache it starts the
    probe in a thread and answers "" now (the flag is not passed, the old-CLI fallback is used); the
    server warms the cache at start-up so a turn normally never sees it cold."""
    sig = _help_sig()
    if not sig:
        return ""
    if _help_known(sig):
        return _CO_CACHE["help"]
    if _on_event_loop():
        _warm_help_in_background()
        # The CLI just updated itself: the text of the version before knows nearly every flag, so the turns until the
        # probe is done keep their thinking level instead of losing `--effort`.
        return _CO_CACHE["help"] if _CO_CACHE["sig"] and _CO_CACHE["sig"][0] == sig[0] else ""
    return _probe_help(sig)


def co_co(co: str) -> bool:
    """Bản `claude` trên máy này có cờ đó không. Dò hụt thì trả False (không truyền cho chắc)."""
    return co in _help_text()


# ---- Claude Code auth (đăng nhập Anthropic dùng cho engine CLI) ----
def _no_window():
    return subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


# ---- MCP RỖNG cho fork học (cô lập tuyệt đối) ----
# `--strict-mcp-config` của Claude Code CHỈ có hiệu lực khi đi kèm 1 file --mcp-config.
# Fork học phải chạy với 0 MCP → ta ghi 1 file {"mcpServers":{}} rồi truyền strict.
# Gọi _empty_mcp_file() TRẢ path đã ĐẢM BẢO tồn tại + non-empty (fail-closed: caller phải
# assert path này trước khi spawn; None/rỗng ⇒ TỪ CHỐI spawn, không để fork nuốt MCP máy).
import tempfile as _tempfile

def _empty_mcp_file() -> Optional[str]:
    try:
        p = Path(_tempfile.gettempdir()) / "javis-empty-mcp.json"
        if not (p.exists() and p.stat().st_size > 0):
            p.write_text('{"mcpServers":{}}', encoding="utf-8")
        return str(p) if p.stat().st_size > 0 else None
    except Exception:
        return None


# Trạng thái đăng nhập Claude lần hỏi gần nhất CÒN DÙNG ĐƯỢC, nhớ trong RAM.
#
# Vì sao cần: mỗi lần mở trang Models là một lần đẻ tiến trình Node (`claude auth status`), mất
# cỡ một giây khi máy rảnh. Đổi Main Model sang Antigravity thì trang vẽ lại và CÙNG LÚC còn
# `agy models` + /provider/models cũng đang đẻ tiến trình con - trên VPS nhỏ, lượt hỏi này hết
# 25 giây rồi ném TimeoutExpired. Trước bản này lỗi đó trả `connected: False`, mà thẻ thì vẽ
# `connected False` y hệt "chưa đăng nhập" kèm nút đăng nhập - nên chủ repo đổi model xong lại
# tưởng mình bị đăng xuất và phải nối lại Claude (báo 2026-08-13).
_AUTH_CACHE = {"ts": 0.0, "val": None}
_AUTH_TTL = 90.0
# Mốc lần hỏi HỎNG gần nhất, và trần chờ trước khi cho hỏi lại.
#
# Vì sao phải có: nhánh `except` bên dưới trả bản nhớ cũ nhưng KHÔNG dời `_AUTH_CACHE["ts"]`,
# nên khi binary `claude` hỏng hoặc treo thì MỌI lượt gọi lại đẻ một tiến trình Node và chờ
# đủ 25 giây, lặp mãi. Trang Models gọi endpoint này mỗi lần mở, nên một máy có claude hỏng là
# một máy có trang Models kẹt vĩnh viễn. `antigravity_cli` đã vấp và vá đúng lỗ này (xem chú
# thích _HELP_TTL_LOI bên đó); ở đây trước nay chưa có.
_AUTH_LOI = {"ts": 0.0}
_AUTH_TTL_LOI = 30.0


def _ten_goi_dong(goi: str, email: str = "", folder=None, chi_ten_that: bool = False) -> str:
    """Name a Claude plan the way Anthropic names it now, never from a table Javis keeps.

    `claude auth status` only gives a CODE ("max" covers both Max and the renamed Ultra since
    2026-10-30). The CLI also stores the profile's `plan_display_name` in `.claude.json`; that wins.
    Without it, javis-store's plan-name catalog, then the code tidied ("max" -> "Max"). `chi_ten_that`: return "" rather than the
    tidied code, so a caller can tell a vendor name from a guess."""
    if not goi:
        return ""
    try:
        import plan_limits
        ten = plan_limits.ten_goi_claude(folder, email)
        return ten or ("" if chi_ten_that else plan_limits.ten_goi(goi, "claude"))
    except Exception:  # noqa: BLE001
        return "" if chi_ten_that else goi


def _auth_status_json(r) -> dict:
    """The JSON `claude auth status --json` printed. Raises when it printed none, so the caller reports "unknown",
    never "signed out": a Claude Code older than 2.1.41 has no `auth` command at all and prints only an error, which
    the card used to read as signed out forever, however often the owner signed in (owner's report 2026-11-30)."""
    out = (getattr(r, "stdout", "") or "").strip()
    i = out.find("{")
    if i < 0:
        said = " ".join(((getattr(r, "stderr", "") or "") + " " + out).split())[:200]
        raise ValueError(localefmt.chu("Claude Code không trả lời lệnh kiểm tra đăng nhập (có thể là bản cũ)",
                                       "Claude Code did not answer the sign-in check (it may be an old version)")
                         + (f": {said}" if said else ""))
    d = json.loads(out[i:])
    if not isinstance(d, dict):
        raise ValueError("claude auth status: not a JSON object")
    return d


def auth_status(bo_qua_cache: bool = False):
    """Trạng thái đăng nhập Claude Code: {connected, email, plan, org}.

    Hai thứ KHÁC NHAU mà bản cũ trộn làm một, nay tách bằng cờ `unknown`:

    - `connected: False` = chính CLI nói chưa đăng nhập. Bày nút đăng nhập là đúng.
    - `unknown: True`    = KHÔNG hỏi được (hết giờ, CLI lỗi, JSON hỏng). Không biết gì hết,
      nên tuyệt đối đừng nói "chưa đăng nhập" - đó là dựng chuyện, và người dùng sẽ đi đăng
      nhập lại một tài khoản vốn chưa hề mất.

    Hỏi hỏng mà trước đó từng hỏi được thì trả lại bản nhớ kèm `stale: True`: trạng thái cũ vài
    chục giây gần sự thật hơn nhiều so với một câu đoán bừa.
    """
    cli = find_claude_cli()
    if not cli:
        # `cli_missing` lets the Models card show one install step instead of a login button
        # that can only fail; `error` stays for callers that print it.
        return {"connected": False, "cli_missing": True, "error": cau_thieu_cli("claude", "Claude")}
    now = time.time()
    if not bo_qua_cache and _AUTH_CACHE["val"] and now - _AUTH_CACHE["ts"] < _AUTH_TTL:
        return dict(_AUTH_CACHE["val"])
    # Vừa hỏi hỏng cách đây chưa lâu thì ĐỪNG đẻ tiến trình lần nữa. Không có cổng này, một
    # `claude` treo biến mỗi lượt mở trang Models thành 25 giây chờ.
    if not bo_qua_cache and now - _AUTH_LOI["ts"] < _AUTH_TTL_LOI:
        cu = _AUTH_CACHE["val"]
        if cu:
            ra = dict(cu)
            ra["stale"] = True
            return ra
        return {"connected": False, "unknown": True,
                "error": localefmt.chu("vừa hỏi hỏng, tạm nghỉ vài giây rồi thử lại",
                                       "the last check failed, wait a few seconds and try again")}
    try:
        # 8 giây cho đường VẼ TRANG, 25 giây cho nút "Kiểm tra lại" (bo_qua_cache=True). Người
        # bấm nút thì sẵn lòng chờ; người chỉ mở trang thì không, và họ không có cách nào biết
        # mình đang chờ cái gì.
        # The same credentials the turns run with (claude_auth.env_cho_cli): with a long-lived token saved
        # (2026-11-22) the CLI reports "oauth_token" and is signed in whatever its own login file says.
        try:
            import claude_auth
            _env = claude_auth.env_cho_cli()
        except Exception:  # noqa: BLE001 - an unreadable setting only means the plain check
            _env = {}
        r = subprocess.run([cli, "auth", "status", "--json"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace",
                           timeout=25 if bo_qua_cache else 8, creationflags=_no_window(),
                           env=({**os.environ, **_env} if _env else None))
        d = _auth_status_json(r)
        goi = d.get("subscriptionType", "") or ""
        am = str(d.get("authMethod", "") or "")
        ra = {"connected": bool(d.get("loggedIn")), "email": d.get("email", ""),
              # "oauth_token" is how the CLI names a long-lived token: a method, not a plan name to show.
              "plan": _ten_goi_dong(goi, d.get("email", "")) or ("" if am == "oauth_token" else am),
              "org": d.get("orgName", ""), "auth_method": am,
              # The plan CODE alone (pro, max...), never the auth method: the usage ring names the plan (0.329.0).
              "goi": goi,
              # The plan's name as Anthropic names it today ("Ultra"), read from the CLI's own profile copy.
              "goi_ten": _ten_goi_dong(goi, d.get("email", ""), chi_ten_that=True)}
        cu = _AUTH_CACHE["val"] or {}
        if cu.get("connected") and not ra["connected"]:
            # Đang đăng nhập mà CLI báo mất - in dấu vết CÓ GIỜ để lần sau chủ báo "thi thoảng
            # bị đăng xuất" thì log nói được nó xảy ra lúc nào, cạnh sự kiện gì.
            print(f"[claude auth] CLI báo ĐÃ ĐĂNG XUẤT (trước đó đang đăng nhập) lúc "
                  f"{time.strftime('%Y-%m-%d %H:%M:%S')}", file=sys.stderr)
        _AUTH_CACHE.update(ts=now, val=dict(ra))
        return ra
    except Exception as e:
        _AUTH_LOI["ts"] = now      # đóng cổng, khỏi lặp vòng chờ ở lượt kế tiếp
        cu = _AUTH_CACHE["val"]
        if cu:
            ra = dict(cu)
            ra["stale"] = True
            ra["error"] = f"{type(e).__name__}: {e}"
            return ra
        return {"connected": False, "unknown": True, "error": f"{type(e).__name__}: {e}"}


def auth_status_folder(folder) -> dict:
    """Sign-in state of an extra Claude account (its own CLAUDE_CONFIG_DIR). No cache: called only while
    that account is signing in, and by the Models page through plan_accounts (which reads the folder first)."""
    cli = find_claude_cli()
    if not cli or not folder:
        return {"connected": False}
    env = {**os.environ, "CLAUDE_CONFIG_DIR": str(folder)}
    # Ask with the account's own long-lived token (2026-11-22), never account 1's from the server's environment.
    env.pop("CLAUDE_CODE_OAUTH_TOKEN", None)
    try:
        import plan_accounts
        own = plan_accounts.claude_token(folder)
    except Exception:  # noqa: BLE001
        own = ""
    if own:
        env["CLAUDE_CODE_OAUTH_TOKEN"] = own
    try:
        r = subprocess.run([cli, "auth", "status", "--json"], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=15, creationflags=_no_window(), env=env)
        d = _auth_status_json(r)
        return {"connected": bool(d.get("loggedIn")), "email": d.get("email", ""),
                "plan": _ten_goi_dong(d.get("subscriptionType", "") or "", d.get("email", ""), folder=folder)}
    except Exception as e:  # noqa: BLE001
        return {"connected": False, "unknown": True, "error": f"{type(e).__name__}: {e}"}


def auth_quen_cache():
    """Xoá bản nhớ - gọi sau khi đăng nhập/ngắt để thẻ hiện trạng thái mới ngay.

    Xoá CẢ mốc lỗi: vừa đăng nhập xong mà cổng nghỉ-vì-lỗi còn hiệu lực thì thẻ vẫn bày trạng
    thái cũ thêm 30 giây, đúng vào lúc người dùng đang nhìn để xem đăng nhập có ăn không.
    """
    _AUTH_CACHE.update(ts=0.0, val=None)
    _AUTH_LOI["ts"] = 0.0


# How long the CLI's last answer about account 1's sign-in counts for routing. The health round asks again when it
# matters (main._claude_word_worth_asking); a Claude Code that stood aside stays not signed in past this age.
SIGNIN_WORD_MAX_AGE = 1800.0


def last_signed_in(now: float = None, max_age: float = SIGNIN_WORD_MAX_AGE) -> Optional[bool]:
    """Account 1's sign-in as the CLI itself last reported it (`claude auth status`), or None when nobody asked yet,
    the answer is older than `max_age`, or the CLI could not be asked (2026-12-03).

    Only the CLI's own word counts here, never a guess from the login file: Claude Code also signs in with an API key
    kept in its own config, an `apiKeyHelper`, or Bedrock and Vertex variables, and routing must never take a working
    Claude Code for a signed-out one. A sign-in or a sign-out on the Models page clears the word (`auth_quen_cache`)."""
    val = _AUTH_CACHE.get("val")
    if not isinstance(val, dict) or val.get("unknown"):
        return None
    now = time.time() if now is None else now
    if now - float(_AUTH_CACHE.get("ts") or 0.0) > max_age:
        return None
    return bool(val.get("connected"))


# ---- Vệ sĩ credentials (16/08): chống "tự nhiên bị đăng xuất" ----
# Claude CLI TỰ quản token trong ~/.claude/.credentials.json và tự ghi lại file đó mỗi lần
# refresh OAuth. Javis chạy nhiều tiến trình claude song song và có watchdog giết tiến trình
# treo - kill rơi đúng lúc CLI đang ghi là file cụt nửa chừng, lượt sau CLI đọc không ra và
# coi như chưa đăng nhập. Codex không bao giờ bị vì token ChatGPT do CHÍNH JAVIS giữ và ghi
# nguyên tử. Vệ sĩ: thấy bản lành thì sao lưu; thấy file HỎNG/MẤT mà có bản sao lưu thì phục
# hồi + hô to. Đăng xuất CHỦ ĐỘNG (file lành nhưng không còn token, hoặc bấm Ngắt trên UI)
# thì xoá bản sao lưu - tôn trọng ý người dùng, không "hồi sinh" phiên họ vừa ngắt.
def _cred_path() -> Path:
    return _home_dir() / ".claude" / ".credentials.json"


def _cred_bak_path() -> Path:
    return _cred_path().with_name(".credentials.json.javis-bak")


def _cred_co_token(raw: str) -> bool:
    try:
        oa = (json.loads(raw) or {}).get("claudeAiOauth") or {}
        return bool(oa.get("accessToken") or oa.get("refreshToken"))
    except Exception:
        return False


def giu_credentials() -> str:
    """Một vòng vệ sĩ. Trả nhãn việc đã làm: backup | restore | logout | hong | '' (yên)."""
    p, b = _cred_path(), _cred_bak_path()
    try:
        raw = None
        try:
            raw = p.read_text(encoding="utf-8")
        except FileNotFoundError:
            raw = None
        except Exception:
            return ""                      # đọc lỗi lạ (quyền...) → không kết luận, không đụng
        if raw is not None:
            try:
                json.loads(raw)
                hop_le = True
            except Exception:
                hop_le = False
            if hop_le and _cred_co_token(raw):
                # Bản lành → sao lưu (chỉ ghi khi khác, ghi nguyên tử, quyền 600 như bản gốc).
                try:
                    if not b.exists() or b.read_text(encoding="utf-8") != raw:
                        tmp = b.with_name(b.name + ".tmp")
                        tmp.write_text(raw, encoding="utf-8")
                        try:
                            os.chmod(tmp, 0o600)
                        except Exception:
                            pass
                        os.replace(tmp, b)
                        return "backup"
                except Exception:
                    pass
                return ""
            if hop_le:
                # JSON lành nhưng KHÔNG còn token = CLI đã đăng xuất tử tế → xoá bản sao lưu.
                try:
                    b.unlink(missing_ok=True)
                except Exception:
                    pass
                return "logout"
        # Tới đây: file MẤT hoặc JSON HỎNG. Có bản sao lưu lành thì phục hồi.
        # macOS (token trong Keychain, file không bao giờ tồn tại) tự an toàn: không có file
        # lành thì bản sao lưu chưa từng được tạo, nhánh này không bao giờ chạy.
        try:
            bak = b.read_text(encoding="utf-8")
        except Exception:
            if raw is not None:
                print("[claude auth] .credentials.json HỎNG (JSON không đọc được) và không có "
                      "bản sao lưu - phải đăng nhập lại.", file=sys.stderr)
                return "hong"
            return ""
        if not _cred_co_token(bak):
            return ""
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(bak, encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except Exception:
            pass
        os.replace(tmp, p)
        auth_quen_cache()
        print("[claude auth] .credentials.json "
              + ("hỏng" if raw is not None else "biến mất")
              + " - đã PHỤC HỒI từ bản sao lưu. Đây là dấu vết của một tiến trình claude bị "
              "giết giữa lúc ghi file token.", file=sys.stderr)
        return "restore"
    except Exception as e:
        print(f"[claude auth] vệ sĩ credentials lỗi: {type(e).__name__}: {e}", file=sys.stderr)
        return ""


def auth_logout():
    cli = find_claude_cli()
    if not cli:
        return {"ok": False, "error": cau_thieu_cli("claude", "Claude")}
    try:
        subprocess.run([cli, "auth", "logout"], capture_output=True, text=True, timeout=25, creationflags=_no_window())
        auth_quen_cache()   # ngắt xong thẻ phải đổi NGAY, không chờ hết 90 giây nhớ
        try:
            # Ngắt CHỦ ĐỘNG thì xoá luôn bản sao lưu của vệ sĩ credentials - không thì vòng
            # vệ sĩ kế tiếp "hồi sinh" đúng phiên người dùng vừa cố tình ngắt.
            _cred_bak_path().unlink(missing_ok=True)
        except Exception:
            pass
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def auth_login():
    """Mở luồng đăng nhập (browser) ở tiến trình nền - tự hoàn tất qua localhost callback rồi thoát.
    Chạy được trên máy có trình duyệt (local). Frontend poll auth_status tới khi connected."""
    cli = find_claude_cli()
    if not cli:
        return {"ok": False, "error": cau_thieu_cli("claude", "Claude")}
    try:
        subprocess.Popen([cli, "auth", "login", "--claudeai"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=_no_window())
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


# ---- Đăng nhập Claude NGAY TRÊN UI (chạy được cả VPS headless) ----
# Chạy `claude auth login --claudeai` với pipe: đọc LINK nó in cho user mở, nhận CODE user dán rồi
# ghi vào stdin. Trạng thái giữ ở _LOGIN (1 phiên 1 lúc là đủ). KHÔNG mở browser trên server.
import re as _re_login
_LOGIN = {"proc": None, "url": "", "done": False, "error": "", "lines": [], "env": None, "verified": None,
          "finalized": False, "who": "", "claim": None, "born": 0.0}
# 2026-12-22: `who` is the sign-in the process belongs to ("" for the card's account 1, else an extra account id);
# `claim` holds the slot for a start still launching (taken under _LOGIN_LOCK before the process runs); `born` is when
# that sign-in first started, kept by its restarts, so it holds the slot LOGIN_MAX_S at most.
_LOGIN_LOCK = threading.Lock()
LOGIN_MAX_S = 15 * 60


def login_live() -> bool:
    """A `claude auth login` runs (or is being launched) and its sign-in has not outlived LOGIN_MAX_S."""
    proc = _LOGIN.get("proc")
    alive = bool(proc and proc.poll() is None) or _LOGIN.get("claim") is not None
    return alive and time.time() - float(_LOGIN.get("born") or 0) <= LOGIN_MAX_S


def login_holder() -> str:
    """`who` of the LIVE `claude auth login`, None when none runs: for starting, busy checks and taking the slot over."""
    with _LOGIN_LOCK:
        return _LOGIN.get("who", "") if login_live() else None


def login_owner():
    """Whose sign-in the slot's state (link, lines, done, error) belongs to: `who` while a process or a launch is in
    the slot, running or not; None when the slot is empty. `claude auth login` exits once the sign-in is saved, and
    that sign-in must still finish then, so polls and codes ask this, not `login_holder` (2026-12-22)."""
    with _LOGIN_LOCK:
        if _LOGIN.get("proc") is None and _LOGIN.get("claim") is None:
            return None
        return _LOGIN.get("who", "")


def _login_take(who):
    """The process in the slot, when it is the sign-in `who`'s (any, with None); else None."""
    with _LOGIN_LOCK:
        proc = _LOGIN.get("proc")
        if proc is None or (who is not None and _LOGIN.get("who", "") != str(who or "")):
            return None
        return proc


def _login_busy() -> dict:
    return {"ok": False, "busy": True, "connected": False, "error": localefmt.chu(
        "Đang có người khác đăng nhập Claude trên máy này. Đợi vài phút rồi thử lại.",
        "Someone else is signing in to Claude on this machine. Wait a few minutes and try again.")}


def login_stop(who=None) -> bool:
    """Kill the `claude auth login` of the sign-in `who` (any, with None). True when one was stopped."""
    with _LOGIN_LOCK:
        if who is not None and _LOGIN.get("who", "") != str(who or ""):
            return False
        proc = _LOGIN.get("proc")
        had = bool(proc and proc.poll() is None) or _LOGIN.get("claim") is not None
        _LOGIN.update(proc=None, claim=None, who="", born=0.0, url="", done=False, error="", lines=[])
    if proc is not None and proc.poll() is None:
        try:
            _kill_tree(proc)
        except Exception:  # noqa: BLE001
            pass
    return had
_LOGIN_URL_RE = _re_login.compile(r"https?://\S+")
# Lines the CLI prints for a code it will not take. It keeps waiting after them, so the user can paste again.
_LOGIN_BAD_CODE = ("invalid code", "wasn't accepted", "login failed", "oauth error")


def _login_line_done(low: str) -> bool:
    """Only the CLI's own success line counts. Matching a bare "logged in" (as before 0.383.0) also matched
    "you are not logged in"."""
    return "login successful" in low


def _login_line_error(low: str) -> bool:
    return any(x in low for x in _LOGIN_BAD_CODE) or low.startswith("error")


def _login_tail(n: int = 3) -> str:
    """The last lines the CLI printed, minus the sign-in link: the real reason when it says no."""
    keep = [x for x in _LOGIN.get("lines", []) if not _LOGIN_URL_RE.search(x)
            and not x.lower().startswith("opening browser") and not _login_line_done(x.lower())]
    return " ".join(keep[-n:])[:400]


def _login_verify(env=None) -> dict:
    """Ask `claude auth status` whether the sign-in really landed.

    `claude auth login` prints "Login successful." and exits 0 even when it could not SAVE the credentials (it
    only fails on a transient storage error). On a Mac the store is the Keychain; a locked or unreachable one
    leaves the CLI signed out while the login flow said yes, and the Models card went straight back to
    "Not signed in" with no word of why (customer report 28/10/2026, MacBook, 4-5 attempts).
    """
    env = (_LOGIN.get("env") if env is None else env) or {}
    folder = env.get("CLAUDE_CONFIG_DIR")
    if folder:
        st = auth_status_folder(folder)
    else:
        auth_quen_cache()
        st = auth_status(bo_qua_cache=True)
    if st.get("connected") or st.get("unknown"):
        # Unknown (the check timed out) is not a no: the CLI said yes, the card's own check will settle it.
        return {"ok": True}
    print("[claude auth] login flow said success but `claude auth status` reports signed out. CLI output: "
          + " | ".join(_LOGIN.get("lines", [])[-6:]), file=sys.stderr)
    if sys.platform == "darwin":
        msg = localefmt.chu(
            "Claude báo đăng nhập xong nhưng không lưu được phiên vào Keychain của Mac, nên máy vẫn chưa đăng nhập. "
            "Mở Terminal trên máy chạy Javis, gõ: claude auth login (nếu Keychain đang khoá thì mở khoá trước: "
            "security unlock-keychain), xong bấm Kiểm tra lại.",
            "Claude said the sign-in worked but could not save it to the Mac Keychain, so this machine is still "
            "signed out. Open Terminal on the machine running Javis and run: claude auth login (if the Keychain is "
            "locked, unlock it first: security unlock-keychain), then click Check again.")
    else:
        msg = localefmt.chu(
            "Claude báo đăng nhập xong nhưng không lưu được phiên đăng nhập, nên máy vẫn chưa đăng nhập. Mở terminal "
            "trên máy chạy Javis, gõ: claude auth login, xong bấm Kiểm tra lại.",
            "Claude said the sign-in worked but could not save it, so this machine is still signed out. Open a "
            "terminal on the machine running Javis and run: claude auth login, then click Check again.")
    tail = _login_tail()
    return {"ok": False, "error": msg + (f" ({tail})" if tail else "")}



def _may_take(preempt, holder) -> bool:
    """May a start take the slot from the live sign-in `holder`: `preempt` True, or a function saying yes for it (the
    owner's start over a team member's sign-in, 2026-12-22)."""
    try:
        return preempt is True or (callable(preempt) and bool(preempt(holder)))
    except Exception:  # noqa: BLE001
        return False

def auth_login_ui_start(env: Optional[dict] = None, who: str = "", preempt: bool = False):
    """`env`: extra variables for the login process; an extra Claude account passes its CLAUDE_CONFIG_DIR
    (plan_accounts, 0.353.0) so the login lands in that account's folder. `who`: the sign-in it belongs to; a
    start is refused while another sign-in's process runs, and that process is left alone, unless `preempt` (the
    owner's start over a team member's, which the caller cancels)."""
    cli = find_claude_cli()
    if not cli:
        return {"ok": False, "error": cau_thieu_cli("claude", "Claude")}
    who = str(who or "")
    busy = {"ok": False, "busy": True, "error": localefmt.chu(
        "Đang có người khác đăng nhập Claude trên máy này. Đợi vài phút rồi thử lại.",
        "Someone else is signing in to Claude on this machine. Wait a few minutes and try again.")}
    claim = object()
    with _LOGIN_LOCK:
        live = login_live()
        if live and _LOGIN.get("who", "") != who and not _may_take(preempt, _LOGIN.get("who", "")):
            return busy
        old = _LOGIN.get("proc")
        born = float(_LOGIN.get("born") or 0) if live and _LOGIN.get("who", "") == who else time.time()
        _LOGIN.update({"proc": None, "url": "", "done": False, "error": "", "lines": [], "env": dict(env or {}),
                       "verified": None, "finalized": False, "who": who, "claim": claim, "born": born})
    try:
        if old and old.poll() is None:
            _kill_tree(old)
    except Exception:
        pass
    # Everything from here to the process running releases the slot if it fails (2026-12-22). There is no flag to
    # keep `claude auth login` from opening a browser on this machine; an extra account's caller passes an
    # environment that stops it on Linux only (main._signin_env).
    proc, err = None, None
    try:
        penv = {**os.environ, **env} if env else None
        proc = subprocess.Popen(
            [cli, "auth", "login", "--claudeai"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", bufsize=1,
            creationflags=_no_window(), start_new_session=(os.name != "nt"),
            env=penv,
        )
    except Exception as e:  # noqa: BLE001
        err = e
    finally:
        if proc is None:
            with _LOGIN_LOCK:
                if _LOGIN.get("claim") is claim:
                    _LOGIN.update(claim=None, who="", born=0.0)
    if proc is None:
        return {"ok": False, "error": f"{type(err).__name__}: {err}"}
    with _LOGIN_LOCK:
        raced = _LOGIN.get("claim") is not claim
        if not raced:
            _LOGIN.update(proc=proc, claim=None)
    if raced:
        try:
            _kill_tree(proc)
        except Exception:
            pass
        return busy

    def _reader():
        try:
            for line in proc.stdout:
                # The prompt "Paste code here if prompted > " has no newline, so the CLI's answer lands on the
                # same line after it. Drop the prompt so the line reads as the answer.
                line = line.replace("Paste code here if prompted >", "").strip()
                if not line:
                    continue
                with _LOGIN_LOCK:      # checked and written together: a sign-in that took the slot gets none of it
                    if _LOGIN.get("proc") is not proc:
                        continue
                    _LOGIN["lines"].append(line)
                    if not _LOGIN["url"]:
                        m = _LOGIN_URL_RE.search(line)
                        if m:
                            _LOGIN["url"] = m.group(0)
                            continue
                    low = line.lower()
                    if _login_line_done(low):
                        _LOGIN["done"] = True
                    elif _login_line_error(low):
                        _LOGIN["error"] = line
        except Exception as e:
            with _LOGIN_LOCK:
                if _LOGIN.get("proc") is proc:
                    _LOGIN["error"] = f"{type(e).__name__}: {e}"
        finally:
            try:
                if proc.poll() is None:
                    proc.wait(timeout=5)
            except Exception:
                pass
            try:
                with _LOGIN_LOCK:
                    if proc.poll() is not None and proc.returncode == 0 and _LOGIN.get("proc") is proc:
                        _LOGIN["done"] = True
            except Exception:
                pass
    threading.Thread(target=_reader, daemon=True).start()
    for _ in range(60):   # đợi tối đa ~12s để có URL / xong sớm / lỗi
        if _LOGIN.get("proc") is not proc:
            return busy
        if _LOGIN["url"] or _LOGIN["done"] or _LOGIN["error"]:
            break
        time.sleep(0.2)
    with _LOGIN_LOCK:
        if _LOGIN.get("proc") is not proc:
            return busy
        got = {"ok": True, "url": _LOGIN["url"], "done": _LOGIN["done"], "error": _LOGIN["error"]}
        failed = not (got["url"] or got["done"] or got["error"])
        if failed:
            # 2026-12-22: a start that failed stops its own process and frees the slot, so it never holds the slot
            # for LOGIN_MAX_S with no one able to use or take it.
            _LOGIN.update(proc=None, claim=None, who="", born=0.0, url="", done=False, error="", lines=[])
    if failed:
        try:
            _kill_tree(proc)
        except Exception:  # noqa: BLE001
            pass
        return {"ok": False, "error": localefmt.chu("Không lấy được link đăng nhập (claude CLI không in URL).",
                                                    "Could not get the sign-in link (the claude CLI printed no URL).")}
    return got


def auth_login_ui_poll(who=None) -> dict:
    """Has the sign-in started by auth_login_ui_start finished WITHOUT a pasted code?

    `claude auth login` opens the browser itself on a machine that has one, with a link whose answer goes back to
    the CLI over localhost. Signing in there ends on platform.claude.com/oauth/code/success ("You're all set up"),
    which shows NO code, and the CLI saves the login and exits. The card used to wait for a code that never comes
    and asked `/claude/status`, whose 90 s cache kept saying "signed out" (owner report 02/11/2026, Windows: success
    page in Edge, the card in Chrome still asking for a code until the page was reloaded).

    Returns {connected: True} once (it verifies with a fresh `claude auth status`), {waiting: True} while the CLI
    is still waiting, or {ended: True, error} when it exited without signing in.

    `who` (2026-12-22): only the sign-in `who`'s process answers; another's, or one that takes the slot meanwhile,
    gives {busy: True}. None: whatever runs (older callers).
    """
    if who is not None and _LOGIN.get("proc") is not None and login_owner() != str(who or ""):
        return _login_busy()
    proc = _login_take(who)
    if not proc:
        return {"ok": True, "waiting": False, "connected": False}
    env = dict(_LOGIN.get("env") or {})
    if _LOGIN.get("verified"):
        return dict(_LOGIN["verified"]) if _LOGIN.get("proc") is proc else _login_busy()
    if not _LOGIN["done"] and proc.poll() is not None:
        time.sleep(0.3)   # let the reader take the last line
        with _LOGIN_LOCK:
            if _LOGIN.get("proc") is not proc:
                return _login_busy()
            if proc.returncode == 0:
                _LOGIN["done"] = True
    if _LOGIN.get("proc") is not proc:
        return _login_busy()
    if _LOGIN["done"]:
        v = _login_verify(env)
        res = ({"ok": True, "connected": True} if v.get("ok")
               else {"ok": False, "connected": False, "ended": True, "error": v.get("error", "")})
        with _LOGIN_LOCK:
            if _LOGIN.get("proc") is not proc:
                return _login_busy()
            _LOGIN["verified"] = res
        return dict(res)
    if proc.poll() is not None:
        tail = _login_tail()
        if _LOGIN.get("proc") is not proc:
            return _login_busy()
        return {"ok": False, "connected": False, "ended": True,
                "error": localefmt.chu("Phiên đăng nhập này đã kết thúc. Bấm Đăng nhập Claude để lấy link mới.",
                                       "This sign-in has ended. Click Sign in to Claude for a new link.")
                + (f" ({tail})" if tail else "")}
    return {"ok": True, "waiting": True, "connected": False}


def auth_login_ui_code(code, who=None):
    """Type the code the sign-in page showed into the running `claude auth login`. `who` (2026-12-22): only into the
    process of the sign-in `who`; another sign-in's process, or one that takes the slot meanwhile, gives {busy: True}
    and is left alone (its error is not touched). None: whatever runs (older callers)."""
    if who is not None and _LOGIN.get("proc") is not None and login_owner() != str(who or ""):
        return _login_busy()
    proc = _login_take(who)
    if not proc:
        return {"ok": False, "error": localefmt.chu("Chưa bắt đầu đăng nhập (bấm Đăng nhập trước).",
                                                    "Sign-in has not started (click Sign in first).")}
    env = dict(_LOGIN.get("env") or {})
    if proc.poll() is not None and not _LOGIN["done"]:
        return {"ok": False, "error": localefmt.chu(
            "Phiên đăng nhập này đã kết thúc. Bấm Đăng nhập Claude để lấy link mới.",
            "This sign-in has ended. Click Sign in to Claude for a new link.")
            + (f" ({_login_tail()})" if _login_tail() else "")}
    # A wrong code leaves the CLI waiting for another one; the old error must not answer the new code.
    with _LOGIN_LOCK:
        if _LOGIN.get("proc") is not proc:
            return _login_busy()
        _LOGIN["error"] = ""
        done = _LOGIN["done"]
    if not done:
        try:
            proc.stdin.write((code or "").strip() + "\n")
            proc.stdin.flush()
        except Exception as e:
            return {"ok": False, "error": localefmt.chu(f"Không gửi được code: {e}", f"Could not send the code: {e}")}
    for _ in range(120):   # ~24s
        if _LOGIN.get("proc") is not proc:
            return _login_busy()
        if _LOGIN["done"]:
            return _login_verify(env)
        if _LOGIN["error"]:
            return {"ok": False, "error": _LOGIN["error"]}
        if proc.poll() is not None:
            time.sleep(0.3)   # let the reader take the last line
            if _LOGIN.get("proc") is not proc:
                return _login_busy()
            if proc.returncode == 0 or _LOGIN["done"]:
                return _login_verify(env)
            tail = _login_tail()
            return {"ok": False, "error": localefmt.chu("Đăng nhập thất bại - thử lại.", "Sign-in failed - try again.")
                    + (f" ({tail})" if tail else "")}
        time.sleep(0.2)
    if _LOGIN.get("proc") is not proc:
        return _login_busy()
    return {"ok": False, "error": _LOGIN.get("error") or localefmt.chu(
        "Claude chưa trả lời sau 24 giây. Bấm Kiểm tra lại, hoặc lấy link mới.",
        "Claude has not answered after 24 seconds. Click Check again, or get a new link.")}


# ---- MCP native (cho server OAuth - Claude Code tự lo OAuth; scope user = dùng chung mọi cwd) ----
def mcp_native_add(name, url, transport="http", header=None, client_id=None):
    cli = find_claude_cli()
    if not cli:
        return {"ok": False, "error": cau_thieu_cli("claude", "Claude")}
    args = [cli, "mcp", "add", "--scope", "user", "--transport", transport]
    if header:
        args += ["--header", header]
    if client_id:
        args += ["--client-id", client_id]
    args += [name, url]
    try:
        r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=30, creationflags=_no_window())
        ok = r.returncode == 0
        return {"ok": ok, "out": (r.stdout or r.stderr or "").strip()[:300]}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def mcp_native_remove(name):
    cli = find_claude_cli()
    if not cli:
        return {"ok": False, "error": cau_thieu_cli("claude", "Claude")}
    try:
        subprocess.run([cli, "mcp", "remove", "--scope", "user", name], capture_output=True,
                       text=True, timeout=30, creationflags=_no_window())
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def mcp_native_status(name):
    """Trạng thái server OAuth native: {authenticated, status} qua `claude mcp get` (parse 'Needs authentication')."""
    cli = find_claude_cli()
    if not cli:
        return {"authenticated": False, "status": "no_cli"}
    try:
        r = subprocess.run([cli, "mcp", "get", name], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=30, creationflags=_no_window())
        out = ((r.stdout or "") + (r.stderr or "")).lower()
        if "needs authentication" in out:
            return {"authenticated": False, "status": "needs_auth"}
        if r.returncode != 0 or "not found" in out or "no mcp server" in out:
            return {"authenticated": False, "status": "not_found"}
        return {"authenticated": True, "status": "ok"}
    except Exception as e:
        return {"authenticated": False, "status": "error", "error": f"{type(e).__name__}: {e}"}


# Where the status starts on a `claude mcp list` line: " - " then a status mark ("✓ Connected", "√ Connected" on
# Windows consoles, "× Failed to connect", "! Needs authentication", "- Not configured") or a bare status word.
_MCP_LIST_STATUS = re.compile(r" - (?=[✓✔√×✗✘!⚠] |- |(?:Connected|Failed|Needs|Not |Disabled|Pending)\b)")
# The transport Claude prints after a URL: "https://x/mcp (HTTP)", "(SSE)".
_MCP_LIST_MARK = re.compile(r"^[✓✔√×✗✘!⚠-]\s+")
_MCP_LIST_TRANSPORT = re.compile(r"(?:^|\s+)\((HTTP|SSE|WS|stdio)\)\s*$", re.IGNORECASE)


def parse_mcp_list(out):
    """Parse the output of `claude mcp list` into [{name, url, command, status, connected}]. PURE.

    A line is `<name>: <target> - <status>`. 2026-12-14: the target is a URL for a remote server and a COMMAND for a
    local one (`plugin:x:y: npx -y pkg - ✓ Connected`). Only lines holding "http(s)://" were read before, so every
    stdio server, most of them from Claude Code plugins, was missing from the Apps page and from what the hub tells
    the model. Names may hold ":" and spaces ("plugin:design:google calendar"), never ": "."""
    servers = []
    for line in (out or "").splitlines():
        line = line.strip()
        head, sep, rest = line.partition(": ")
        if not sep or not head.strip():
            continue
        m = _MCP_LIST_STATUS.search(rest)
        if m:
            target, status = rest[:m.start()].strip(), rest[m.end():].strip()
        else:
            dash = rest.rfind(" - ")
            if dash < 0:
                continue
            target, status = rest[:dash].strip(), rest[dash + 3:].strip()
        status = _MCP_LIST_MARK.sub("", status)
        target = _MCP_LIST_TRANSPORT.sub("", target).strip()
        is_url = target.startswith(("http://", "https://", "ws://", "wss://"))
        low = status.lower()
        connected = low.startswith("connected") or low == "ok"
        servers.append({"name": head.strip(), "url": target if is_url else "", "command": "" if is_url else target,
                        "status": status, "connected": connected})
    return servers


def mcp_native_list():
    """Liệt kê MCP sẵn trong Claude Code (đồng bộ từ claude.ai, plugin, `claude mcp add`) - chỉ để hiển thị.
    Health check nên hơi lâu; format dòng xem `parse_mcp_list`."""
    cli = find_claude_cli()
    if not cli:
        return []
    try:
        r = subprocess.run([cli, "mcp", "list"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=90, creationflags=_no_window())
        out = r.stdout or ""
    except Exception:
        return []
    return parse_mcp_list(out)


def mcp_open_auth_terminal():
    """Mở 1 cửa sổ terminal chạy `claude` để user gõ /mcp xác thực OAuth MCP (chỉ máy local có màn hình)."""
    cli = find_claude_cli()
    if not cli:
        return {"ok": False, "error": cau_thieu_cli("claude", "Claude")}
    try:
        if os.name == "nt":
            subprocess.Popen('start "Javis - Xac thuc MCP (go /mcp)" cmd /k claude', shell=True)
        else:
            for term in ("x-terminal-emulator", "gnome-terminal", "konsole", "xterm"):
                if shutil.which(term):
                    subprocess.Popen([term, "-e", "claude"])
                    break
            else:
                return {"ok": False, "error": localefmt.chu("Không tìm thấy terminal", "No terminal found")}
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


_engine_env_warned = False


def claude_engine(system_prompt=None, cwd=None, tag="chat", allowed_tools=None, model=None):
    """FACTORY engine Claude - mọi call site tạo engine qua đây. Từ v0.9.37 engine Claude
    CHỈ chạy qua claude-agent-sdk (claude_sdk_engine.ClaudeSDK); nhánh Popen ClaudeCLI cũ
    đã gỡ sau khi bake ổn (nhật ký ở docs/dev/2026-07-ke-hoach-agent-sdk.md mục 8).
    SDK chưa cài thì ClaudeSDK tự báo lỗi rõ trong .query() (hướng dẫn pip install).
    Env JAVIS_CLAUDE_ENGINE=cli|sdk-loops chỉ còn giá trị lịch sử - bị bỏ qua kèm log 1 lần."""
    global _engine_env_warned
    mode = os.getenv("JAVIS_CLAUDE_ENGINE", "sdk").strip().lower()
    if mode in ("cli", "sdk-loops") and not _engine_env_warned:
        _engine_env_warned = True
        print(f"[claude engine] JAVIS_CLAUDE_ENGINE={mode} đã gỡ từ v0.9.37 - engine Claude "
              "luôn chạy Agent SDK. Gặp lỗi hãy báo issue kèm log.", file=sys.stderr)
    from claude_sdk_engine import ClaudeSDK
    try:
        # 2026-12-27: outside the owner's own chat a prompt is text only for Claude Code. The first wrapper of `query`, so
        # the prompts the later ones build pass it too.
        import plain_prompt
        plain_prompt.install()
    except Exception as e:  # noqa: BLE001 - reported, never a broken turn
        print(f"[plain prompt] Claude wrapper not installed: {type(e).__name__}: {e}", file=sys.stderr)
    # 0.329.0: Claude Code's rate_limit_event -> the plan usage ring. Hooked here, when the SDK is loaded
    # anyway, not at server import (that would load the whole SDK at startup; test_khoi_dong_nhe).
    # 0.345.0: token cache count on the turn's final event. Installed BEFORE plan_limits so its
    # own "already wrapped?" check keeps seeing itself on top (no stacked wrappers per turn).
    # 0.438.4: answer text streams piece by piece (StreamEvent text_delta), like Codex. Lowest in the chain,
    # installed first, so the two wrappers below keep their own "already wrapped?" checks on top.
    try:
        import claude_stream_text
        claude_stream_text.cai_vao_claude_sdk()
    except Exception:  # noqa: BLE001 - streaming must never stop a turn
        pass
    try:
        # #2272: "Autocompact is thrashing" becomes a lost thread. Below the two wrappers that follow, for the same reason.
        import claude_thread_full
        claude_thread_full.install()
    except Exception:  # noqa: BLE001 - never stop a turn over this
        pass
    try:
        # 2026-12-17: `init` shows a Javis MCP server not connected -> a log line and a `mcp_missing` event.
        # Below the two wrappers that follow, for the same reason.
        import claude_mcp_check
        claude_mcp_check.install()
    except Exception:  # noqa: BLE001 - never stop a turn over this
        pass
    try:
        _cai_dem_cache()
    except Exception:  # noqa: BLE001 - a counter must never stop a turn
        pass
    try:
        import plan_limits
        plan_limits.cai_vao_claude_sdk()
    except Exception:  # noqa: BLE001 - a meter must never stop a turn
        pass
    try:
        # 2026-11-10: a whitelisted run below Full access writes only ordinary files inside its brain. Installed BEFORE
        # the secret hook: that one must stay the outermost wrapper of _options, it looks for its mark only there.
        import claude_write_scope_hook
        claude_write_scope_hook.install()
    except Exception as e:  # noqa: BLE001 - reported, never a broken turn
        print(f"[write scope] Claude hook not installed: {type(e).__name__}: {e}", file=sys.stderr)
    try:
        # 2026-12-23: a coworker's Claude Code does not reach the other brains (brain_wall.py). Before the secret hook too.
        import claude_brain_wall
        if not claude_brain_wall.install():
            print("[brain wall] the installed claude-agent-sdk has no PreToolUse hooks", file=sys.stderr)
    except Exception as e:  # noqa: BLE001 - reported, never a broken turn
        print(f"[brain wall] Claude wrapper not installed: {type(e).__name__}: {e}", file=sys.stderr)
    try:
        # 2026-11-17: Claude Code compacting its conversation drops the turn's record of repeated tool results
        # (tool_result_reuse). Installed BEFORE the secret hook, which must stay the outermost wrapper of _options.
        import claude_result_reuse
        claude_result_reuse.install()
    except Exception as e:  # noqa: BLE001 - reported, never a broken turn
        print(f"[result reuse] Claude hook not installed: {type(e).__name__}: {e}", file=sys.stderr)
    try:
        # 2026-12-24: more room to a run whose own system prompt is long. Before the secret hook (outermost wrapper).
        import claude_window
        claude_window.install_options()
    except Exception as e:  # noqa: BLE001 - reported, never a broken turn
        print(f"[claude window] options wrapper not installed: {type(e).__name__}: {e}", file=sys.stderr)
    try:
        # #2137: --chrome for an owner chat that turned on Claude in Chrome. Before the secret hook (outermost wrapper).
        import claude_chrome
        claude_chrome.install()
    except Exception as e:  # noqa: BLE001 - reported, never a broken turn
        print(f"[chrome] Claude wrapper not installed: {type(e).__name__}: {e}", file=sys.stderr)
    try:
        # Javis's own secrets (admin password, its tokens) reach `claude` empty (child_env). Before the secret hook.
        import claude_env_scrub
        claude_env_scrub.install()
    except Exception as e:  # noqa: BLE001 - reported, never a broken turn
        print(f"[env scrub] Claude wrapper not installed: {type(e).__name__}: {e}", file=sys.stderr)
    try:
        # 2026-11-09 (owner incident): every Claude turn refuses tool calls on Javis' secret files (secret_guard.py).
        import claude_secret_hook
        claude_secret_hook.install()
    except Exception as e:  # noqa: BLE001 - the guard must never stop a turn
        print(f"[secret guard] Claude hook not installed: {type(e).__name__}: {e}", file=sys.stderr)
    try:
        # 2026-12-21: the CLI of a Claude turn runs below the web server's CPU priority. Before the exit reason wrapper,
        # which checks only the top of the `query` chain for its own mark.
        import cpu_yield
        cpu_yield.install()
    except Exception as e:  # noqa: BLE001 - reported, never a broken turn
        print(f"[cpu yield] Claude wrapper not installed: {type(e).__name__}: {e}", file=sys.stderr)
    try:
        # 2026-12-24: a thread that fills up goes on in the same session with a wider window. Over cpu_yield (each run
        # gets its priority), under the exit reason wrapper for the reason above.
        import claude_window
        claude_window.install_query()
    except Exception as e:  # noqa: BLE001 - reported, never a broken turn
        print(f"[claude window] query wrapper not installed: {type(e).__name__}: {e}", file=sys.stderr)
    try:
        # 2026-11-12 (customer report): a `claude` that exits before answering names the reason it printed, in place
        # of the SDK's "Check stderr output for details".
        import claude_exit_reason
        claude_exit_reason.install()
    except Exception as e:  # noqa: BLE001 - reported, never a broken turn
        print(f"[claude] exit reason wrapper not installed: {type(e).__name__}: {e}", file=sys.stderr)
    try:
        # 2026-11-10 (owner incident): the SDK refuses npm's claude.cmd on Windows; hand it a native claude.exe.
        use_native_claude_for_sdk()
    except Exception as e:  # noqa: BLE001 - reported, never a broken turn
        print(f"[claude] native CLI lookup failed: {type(e).__name__}: {e}", file=sys.stderr)
    eng = ClaudeSDK(system_prompt=system_prompt, cwd=cwd, tag=tag,
                    allowed_tools=allowed_tools, model=model)
    # Every run (chat, loops, reminders, bots) skips the repo CLAUDE.md and compacts at ~180k;
    # main._cli_fast keeps both.
    eng.fast_settings = javis_claude_settings()
    # Customer report 2026-12-02: the dashboard chat, Telegram and background work picked the account from the card's
    # order, but other runs (the no-tool shortcut, titles, bots with tools, the wiki lint, workflow steps) ran on
    # account 1 even when it was switched off, and refilled the usage ring with its plan. Every engine now starts on
    # the account that should run; a caller that picks another one (background work, a chat turn) still overrides it.
    try:
        import config as _cfg
        import plan_accounts
        plan_accounts.apply(eng, "anthropic-cli", _cfg.read_settings().get("model") or {})
    except Exception as e:  # noqa: BLE001 - account 1 runs as before, reported
        print(f"[plan accounts] claude engine: {type(e).__name__}: {e}", file=sys.stderr)
    return eng


def _claude_md_repo() -> list:
    """The repo's own CLAUDE.md, in both spellings Claude Code may compare against."""
    p = Path(__file__).resolve().parent.parent / "CLAUDE.md"
    return list(dict.fromkeys([str(p), p.as_posix()]))


# 0.345.0: Claude Code compacts a thread natively once it nears this many tokens. Its "auto" default
# follows the model's context window, which measured 980,000 on a 1M-context model: a long chat then
# re-reads close to a million tokens on every turn. 200k is the classic Claude window, so a 200k
# model behaves exactly as before and a 1M model compacts at ~180k (Claude Code keeps a 20k buffer)
# with its own summary, keeping the thread. `JAVIS_CLAUDE_COMPACT_WINDOW=auto` restores the default.
# 2026-12-24: claude_window.py adds what a long system prompt takes, and widens a thread that still fills up.
CLAUDE_COMPACT_WINDOW = 200_000


def _compact_window():
    v = os.getenv("JAVIS_CLAUDE_COMPACT_WINDOW", "").strip().lower()
    if v in ("auto", "0", "off"):
        return None
    try:
        n = int(v.rstrip("k")) * (1000 if v.endswith("k") else 1) if v else CLAUDE_COMPACT_WINDOW
    except ValueError:
        return CLAUDE_COMPACT_WINDOW
    # Claude Code accepts 100k to 1M and rejects anything else.
    return max(100_000, min(n, 1_000_000))


def javis_claude_settings(settings: str = None) -> str:
    """Claude Code settings JSON for every Javis run (0.345.0), merged over `settings`.

    - `claudeMdExcludes`: a native install keeps brains under the repo (BRAINS_DIR defaults to
      <repo>/brains), and Claude Code walks up from its cwd loading every CLAUDE.md it meets. The
      repo one IS the Javis system prompt, which Javis already appends, so each turn paid for it
      twice (about 12k tokens, measured on a plain "chào em").
    - `autoCompactWindow`: see CLAUDE_COMPACT_WINDOW. Must be a number: "200k" is ignored here.
    - `fastMode` stays explicit false unless the caller set it.
    Older Claude Code versions ignore keys they do not know."""
    try:
        d = json.loads(settings) if settings else {}
    except (TypeError, ValueError):
        d = {}
    if not isinstance(d, dict):
        d = {}
    d.setdefault("fastMode", False)
    cu = d.get("claudeMdExcludes")
    cu = cu if isinstance(cu, list) else []
    d["claudeMdExcludes"] = list(dict.fromkeys([*cu, *_claude_md_repo()]))
    w = _compact_window()
    if w:
        d.setdefault("autoCompactWindow", w)
    return json.dumps(d, ensure_ascii=False)


def _cai_dem_cache() -> bool:
    """Add `tokens_cache_read` to Claude Code's final event without editing claude_sdk_engine.py.

    That file is pinned by the native qualification evidence (see plan_limits.cai_vao_claude_sdk),
    so this wraps its module-level `map_message` the same way. Idempotent across the whole wrapper
    chain, whichever order the wrappers went on."""
    import claude_sdk_engine as eng
    f = eng.map_message
    while f is not None:
        if getattr(f, "_dem_cache", False):
            return True
        f = getattr(f, "__wrapped__", None)
    goc = eng.map_message

    def map_message(msg):
        out = goc(msg)
        if type(msg).__name__ == "AssistantMessage" and not getattr(msg, "parent_tool_use_id", None):
            usage = getattr(msg, "usage", None)
            keys = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
            if isinstance(usage, dict) and all(type(usage.get(k, 0)) is int and usage.get(k, 0) >= 0 for k in keys):
                count = sum(usage.get(k, 0) for k in keys)
            else:
                count = 0
            out[0].insert(0, {"type": "request_context", "input_tokens": count})
        if type(msg).__name__ == "ResultMessage":
            try:
                n = int((getattr(msg, "usage", None) or {}).get("cache_read_input_tokens") or 0)
                for ev in out[0]:
                    if isinstance(ev, dict) and ev.get("type") == "final":
                        ev.setdefault("tokens_cache_read", n)
            except Exception:  # noqa: BLE001 - a counter must never break a turn
                pass
        return out
    map_message._dem_cache = True
    map_message.__wrapped__ = goc
    eng.map_message = map_message
    return True


# ============================================================
# Codex CLI - chạy `codex exec --json` cho provider ChatGPT OAuth (gói subscription).
# Giống cách Hermes spawn codex (app-server); ta dùng `exec` gọn hơn. codex tự lo
# subscription auth (~/.codex/auth.json) + MCP (~/.codex/config.toml) + tool NATIVE
# → ChatGPT subscription DÙNG ĐƯỢC MCP (điều mà raw HTTP endpoint không làm được).
# ============================================================
def _home_dir() -> Path:
    """Thư mục home đáng tin trên MỌI cách khởi động server.

    Không dựa mỗi USERPROFILE: khi server được bật lại bởi tự-cập-nhật, dịch vụ Windows
    hay tác vụ nền, biến này có thể trống - lúc đó home thành Path("") nên mọi đường dẫn
    ~/.codex/... hoá ra tương đối và không tồn tại, khiến Javis báo nhầm "chưa cài Codex CLI"
    dù binary vẫn nằm đó. Thử lần lượt các nguồn rồi mới chịu thua.
    """
    cands = [os.environ.get("USERPROFILE"), os.environ.get("HOME")]
    drive, path = os.environ.get("HOMEDRIVE", ""), os.environ.get("HOMEPATH", "")
    if drive and path:
        cands.append(drive + path)
    for c in cands:
        try:
            if c and Path(c).exists():
                return Path(c)
        except Exception:
            pass
    try:
        h = Path.home()          # dự phòng cuối: pathlib tự suy ra (pwd trên POSIX)
        if h.exists():
            return h
    except Exception:
        pass
    return Path("")


_CODEX_VERSIONS: dict = {}


def _codex_version(path: str) -> Optional[tuple]:
    """(major, minor, patch) của một binary Codex, nhớ theo (đường dẫn, mtime) để chỉ tốn một
    tiến trình `--version` mỗi bản, và tự đo lại khi bản đó được cập nhật."""
    try:
        key = (path, os.stat(path).st_mtime)
    except OSError:
        return None
    if key not in _CODEX_VERSIONS:
        try:
            out = subprocess.run([path, "--version"], capture_output=True, text=True,
                                 timeout=15, creationflags=_no_window()).stdout
            m = re.search(r"(\d+)\.(\d+)\.(\d+)", out or "")
            _CODEX_VERSIONS[key] = tuple(int(x) for x in m.groups()) if m else None
        except Exception:
            _CODEX_VERSIONS[key] = None
    return _CODEX_VERSIONS[key]


def find_codex_cli() -> Optional[str]:
    envp = os.environ.get("JAVIS_CODEX_BIN")     # cửa thoát: chỉ thẳng chỗ cài lạ
    if envp:
        try:
            if Path(envp).exists():
                return envp
        except Exception:
            pass
    home = _home_dir()
    cands = [
        home / ".codex" / ".sandbox-bin" / "codex.exe",
        home / ".codex" / "plugins" / ".plugin-appserver" / "codex.exe",
        Path(os.environ.get("APPDATA", "")) / "npm" / "codex.cmd",
        Path(os.environ.get("APPDATA", "")) / "npm" / "codex.exe",
        home / ".codex" / ".sandbox-bin" / "codex",
        home / ".local" / "bin" / "codex",
    ]
    # Windows Store có thể đặt app-execution alias ``codex.exe`` lên PATH nhưng service/tiến trình nền không được
    # quyền chạy alias đó (WinError 5), nên alias đó chỉ là đường lui cuối. Since PR 1608 the PATH binary on
    # Mac/Linux no longer wins outright either: it joins the candidates below and the newest one is asked.
    cli = find_binary("codex")
    co = []
    if cli and "windowsapps" not in cli.lower():
        co.append(cli)
    for p in cands:
        try:
            if p.exists():
                co.append(str(p))
        except Exception:
            pass
    # Một máy hay có NHIỀU bản Codex cùng lúc: Codex Desktop xuất một bản vào ~/.codex/.sandbox-bin và không phải lúc
    # nào cũng cập nhật nó, npm đặt bản khác. Trước 0.71.1 bản đứng đầu danh sách thắng, và chủ repo đo 03/10/2026:
    # sandbox-bin kẹt ở 0.147 (tháng 8) trong khi npm đã 0.160, nên `model/list` chỉ trả đời GPT-5.6 và trang Models
    # không có GPT-6.1-Sol. Danh sách model là lời của CHÍNH binary được hỏi, nên phải hỏi bản MỚI NHẤT. PR 1608
    # (2026-11-19): the same holds on Mac/Linux (PATH, npm, ~/.local/bin). A binary whose version cannot be read is
    # skipped; when none can be read, the old search order stands.
    if len(co) > 1:
        versioned = [(p, _codex_version(p)) for p in co]
        versioned = [(p, version) for p, version in versioned if version is not None]
        if versioned:
            return max(versioned, key=lambda item: item[1])[0]
    if co:
        return co[0]
    if cli:
        return cli
    for p in ("/usr/local/bin/codex", "~/.local/bin/codex"):
        pp = Path(p).expanduser()
        if pp.exists():
            return str(pp)
    return None


# ---- MCP NATIVE của Codex (kho gốc ~/.codex/config.toml, quản bằng `codex mcp ...`) ----
# Đối xứng với bộ mcp_native_* của Claude ở trên: Codex cũng có kho MCP gốc riêng (user tự
# `codex mcp add`, hoặc app khác ghi vào config.toml). Javis chạy `codex exec -p javis` mà
# profile chỉ PHỦ THÊM lên config gốc nên kho này vẫn được engine ChatGPT nạp - các hàm dưới
# cho Javis liệt kê/thêm/gỡ/kiểm tra nó, và mở `codex mcp login <tên>` cho server OAuth.
def _codex_run(sub_args, timeout=30):
    """Chạy `codex <sub_args...>` trả CompletedProcess; None nếu chưa cài Codex CLI."""
    cli = find_codex_cli()
    if not cli:
        return None
    return subprocess.run([cli] + list(sub_args), capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout,
                          creationflags=_no_window(), env=codex_env())


def codex_mcp_parse_list(out):
    """Parse output `codex mcp list --json` → list chuẩn hoá [{name, url, command, transport,
    status, connected}]. PURE (test được không cần codex). Format --json từng đổi giữa các bản
    Codex nên chấp nhận nhiều hình dạng: list phẳng, bọc {"servers": [...]}, hay map tên→cấu
    hình; parse hụt trả [] chứ không nổ."""
    out = (out or "").strip()
    if not out:
        return []
    try:
        data = json.loads(out)
    except json.JSONDecodeError:
        return []
    if isinstance(data, dict):
        inner = data.get("servers") or data.get("mcp_servers") or data
        if isinstance(inner, list):
            data = inner
        elif isinstance(inner, dict):
            data = [dict(v, name=v.get("name") or k) if isinstance(v, dict) else {"name": str(k)}
                    for k, v in inner.items()]
        else:
            return []
    if not isinstance(data, list):
        return []
    servers = []
    for it in data:
        if not isinstance(it, dict):
            continue
        name = str(it.get("name") or "").strip()
        if not name:
            continue
        tr = it.get("transport") if isinstance(it.get("transport"), dict) else {}
        url = str(it.get("url") or tr.get("url") or "")
        cmd = it.get("command") or tr.get("command") or ""
        if not isinstance(cmd, str):
            cmd = " ".join(str(x) for x in cmd)
        args = it.get("args") or tr.get("args") or []
        if cmd and args:
            cmd = (cmd + " " + " ".join(str(a) for a in args)).strip()
        ttype = str((it.get("transport") if isinstance(it.get("transport"), str) else tr.get("type"))
                    or ("http" if url else ("stdio" if cmd else "")))
        enabled = it.get("enabled")
        auth = str(it.get("auth_status") or it.get("auth") or "").lower()
        needs_login = auth in ("unauthenticated", "needs_login", "not_logged_in", "logged_out")
        status = (localefmt.chu("tắt", "off") if enabled is False
                  else localefmt.chu("cần đăng nhập (codex mcp login)", "sign-in needed (codex mcp login)")
                  if needs_login else localefmt.chu("đã khai báo", "declared"))
        servers.append({"name": name, "url": url, "command": cmd, "transport": ttype,
                        "status": status, "connected": enabled is not False and not needs_login})
    return servers


def codex_mcp_parse_list_text(out):
    """Fallback cho bản codex cũ không có `mcp list --json`: parse bảng text, lấy cột tên.
    PURE. Bỏ dòng header/kẻ bảng/'No MCP servers configured'."""
    servers = []
    for line in (out or "").splitlines():
        line = line.strip().strip("│|").strip()
        if not line or "no mcp servers" in line.lower():
            continue
        if not set(line) - set("-─┼┤├┌┐└┘│| "):   # dòng kẻ bảng
            continue
        first = line.split()[0]
        if first.lower() in ("name", "server"):    # dòng header bảng
            continue
        servers.append({"name": first, "url": "", "command": "", "transport": "",
                        "status": localefmt.chu("đã khai báo", "declared"), "connected": True})
    return servers


def codex_mcp_native_list():
    """Liệt kê MCP gốc của Codex (~/.codex/config.toml) - chỉ hiển thị, như mcp_native_list
    bên Claude. Ưu tiên `codex mcp list --json`; bản cũ fallback parse bảng text."""
    try:
        r = _codex_run(["mcp", "list", "--json"], timeout=30)
    except Exception:
        return []
    if r is None:
        return []
    if r.returncode == 0:
        servers = codex_mcp_parse_list(r.stdout)
        if servers:
            return servers
    try:
        r2 = _codex_run(["mcp", "list"], timeout=30)
    except Exception:
        return []
    if r2 is None or r2.returncode != 0:
        return []
    return codex_mcp_parse_list_text(r2.stdout)


def _codex_mcp_add_args(name, url=None, command=None, bearer_env=None):
    """Dựng argv sau `codex` cho `mcp add` (PURE để test). url → server HTTP (bearer_env =
    TÊN biến env chứa token, không phải token); command (str hoặc list) → server stdio sau '--'."""
    args = ["mcp", "add", name]
    if url:
        args += ["--url", url]
        if bearer_env:
            args += ["--bearer-token-env-var", bearer_env]
    elif command:
        cmd = command if isinstance(command, list) else str(command).split()
        args += ["--"] + [str(c) for c in cmd]
    return args


def codex_mcp_native_add(name, url=None, command=None, bearer_env=None):
    """Đăng ký 1 server vào kho MCP gốc của Codex (`codex mcp add`). Server OAuth: thêm bằng
    url rồi user chạy `codex mcp login <tên>` MỘT lần (như claude → /mcp bên Claude)."""
    if not find_codex_cli():
        return {"ok": False, "error": cau_thieu_cli("codex", "Codex")}
    if not (url or command):
        return {"ok": False, "error": localefmt.chu("Thiếu url hoặc command", "Missing url or command")}
    try:
        r = _codex_run(_codex_mcp_add_args(name, url, command, bearer_env), timeout=30)
        ok = r is not None and r.returncode == 0
        return {"ok": ok, "out": ((r.stdout or "") + (r.stderr or "")).strip()[:300] if r else ""}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def codex_mcp_native_remove(name):
    if not find_codex_cli():
        return {"ok": False, "error": cau_thieu_cli("codex", "Codex")}
    try:
        _codex_run(["mcp", "remove", name], timeout=30)
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def codex_mcp_native_status(name):
    """Trạng thái 1 server trong kho gốc Codex qua `codex mcp get` (parse chuỗi cần đăng nhập) -
    đối xứng mcp_native_status bên Claude."""
    if not find_codex_cli():
        return {"authenticated": False, "status": "no_cli"}
    try:
        r = _codex_run(["mcp", "get", name], timeout=30)
        out = (((r.stdout or "") + (r.stderr or "")) if r else "").lower()
        if r is None or r.returncode != 0 or "not found" in out or "no mcp server" in out:
            return {"authenticated": False, "status": "not_found"}
        if ("not logged in" in out or "needs login" in out or "unauthenticated" in out
                or "login required" in out):
            return {"authenticated": False, "status": "needs_auth"}
        return {"authenticated": True, "status": "ok"}
    except Exception as e:
        return {"authenticated": False, "status": "error", "error": f"{type(e).__name__}: {e}"}


def codex_mcp_open_login_terminal(name):
    """Mở 1 cửa sổ terminal chạy `codex mcp login <tên>` để user xác thực OAuth cho MCP gốc
    của Codex (chỉ máy local có màn hình - như mcp_open_auth_terminal bên Claude)."""
    cli = find_codex_cli()
    if not cli:
        return {"ok": False, "error": cau_thieu_cli("codex", "Codex")}
    # Tên đi vào chuỗi shell trên Windows → chỉ nhận chữ/số/_/- để khỏi tiêm lệnh.
    safe = "".join(ch for ch in str(name or "") if ch.isalnum() or ch in "_-")
    if not safe or safe != str(name):
        return {"ok": False, "error": localefmt.chu("Tên server không hợp lệ", "Invalid server name")}
    try:
        if os.name == "nt":
            subprocess.Popen(f'start "Javis - Dang nhap MCP Codex" cmd /k codex mcp login {safe}',
                             shell=True, env=codex_env())
        else:
            for term in ("x-terminal-emulator", "gnome-terminal", "konsole", "xterm"):
                if shutil.which(term):
                    subprocess.Popen([term, "-e", cli, "mcp", "login", safe], env=codex_env())
                    break
            else:
                return {"ok": False, "error": localefmt.chu("Không tìm thấy terminal", "No terminal found")}
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


# Dấu vết "sandbox của Codex không khởi động nổi trong môi trường này".
#
# Chủ repo báo 2026-08-07 kèm ảnh: loop nền chạy bằng ChatGPT, mọi lệnh đọc/ghi file đều trả
# `bwrap: Failed to make / slave: Permission denied`, và bản báo cáo gửi về Telegram là một
# bài dài model tự kể lại nỗi bối rối của nó. Nguyên nhân nằm ngoài Javis: bubblewrap cần tạo
# được user namespace + đổi propagation của `/`, mà container Javis chạy user thường, không có
# CAP_SYS_ADMIN, và Ubuntu 24.04 còn chặn user namespace không đặc quyền bằng AppArmor.
#
# Hệ quả: TRONG DOCKER, hai mức sandbox `read-only` (mode suggest) và `workspace-write` (mode
# auto) của Codex không bao giờ chạy được. Mà loop tạo từ chat mặc định là suggest, nên mọi
# việc nền chạy bằng ChatGPT trong Docker đều câm theo đúng kiểu này.
_SANDBOX_HONG = re.compile(r"bwrap:|Failed to make / slave", re.I)


def _codex_sandbox_failed(event: dict) -> bool:
    item = event.get("item") or {}
    if (event.get("type") != "item.completed" or item.get("type") != "command_execution"
            or item.get("exit_code") == 0):
        return False
    return bool(_SANDBOX_HONG.search(str(item.get("aggregated_output") or item.get("error") or "")))


_NOTE_SANDBOX_HONG = (
    "⚠ Javis tự kiểm: rào sandbox riêng của Codex (ChatGPT) KHÔNG khởi động được trên máy này (hệ "
    "điều hành chặn user namespace, hay gặp trong container và trên Ubuntu 24.04), nên mọi lệnh đọc/ghi "
    "file của nó đều bị chặn ngay từ đầu. Đây là giới hạn của máy chứ không phải lỗi của lượt chạy, và "
    "thử lại bao nhiêu lần cũng vậy. Hai lối ra: thêm dòng JAVIS_CODEX_SANDBOX=off vào tệp .env trong "
    "thư mục Javis (bản Docker tự dựng: vào mục environment của compose) rồi khởi động lại Javis, hoặc "
    "chuyển việc nền này sang bộ não Claude. Tắt rào thì việc nền ChatGPT ở mức chỉ đọc không còn bị "
    "chặn ghi file; rào tiền, đơn, đăng bài, gửi tin nằm ở MCP Hub nên vẫn giữ nguyên."
)
_NOTE_SANDBOX_HONG_EN = (
    "⚠ Javis self-check: Codex's own sandbox (ChatGPT) CANNOT start on this machine (the system "
    "blocks user namespaces, common inside a container and on Ubuntu 24.04), so every file read/write "
    "command it runs is blocked from the start. This is a limit of the machine, not a failure of this run, "
    "and retrying will not change it. Two ways out: add the line JAVIS_CODEX_SANDBOX=off to the .env file "
    "in the Javis folder (a self-built Docker setup: under environment in compose), then restart Javis, or "
    "move this background work to the Claude brain. With the sandbox off, a ChatGPT background job at the "
    "read-only level is no longer stopped from writing files; the money, order, posting and messaging "
    "guards live in the MCP Hub and stay in place."
)


def codex_sandbox_cho_mode(mode: str) -> Optional[str]:
    """Cờ `--sandbox` của Codex cho một mức quyền của Javis. None = không đặt rào riêng.

    `JAVIS_CODEX_SANDBOX=off` bỏ hẳn rào của Codex ở MỌI mức. Cần cho Docker, nơi bubblewrap
    không chạy nổi nên rào đó không phải là "chặt hơn" mà là "chết hẳn". Đánh đổi phải nói rõ:
    lúc đó mức `suggest` không còn thứ gì chặn Codex ghi file, vì Codex không có allowlist
    per-call như Claude. Ai đặt cờ này là đang chọn "container là rào duy nhất".
    """
    if str(os.getenv("JAVIS_CODEX_SANDBOX", "auto")).strip().lower() in ("off", "0", "false", "none"):
        return None
    return {"suggest": "read-only", "auto": "workspace-write", "full": None}.get(mode or "full")


# Đường truyền của Codex tới ChatGPT (bug 2026-09-28 trên VPS). Codex mặc định mở WebSocket
# `wss://chatgpt.com/backend-api/codex/responses`. Ở môi trường mà WebSocket bị đóng giữa chừng
# ("websocket closed by server before response.completed"), MỖI lượt Codex thử lại 5 lần rồi
# mới tự lùi về HTTPS, và mỗi lần thử lại in một sự kiện `error` "Reconnecting... n/5". Mà
# `codex exec` là tiến trình mới mỗi lượt, nên nó không nhớ đã lùi: lượt nào cũng chịu lại.
#
# Không có cờ nào tắt được: `features.responses_websockets` đã bị gỡ, `prefer_websockets` do máy
# chủ OpenAI khai theo model, còn provider dựng sẵn `openai` thì cấm ghi đè. Lối ra là khai một
# provider RIÊNG cùng địa chỉ ChatGPT, cùng đăng nhập (requires_openai_auth) nhưng
# supports_websockets=false. Đã thử thật với 0.147: trả lời được, resume thread tạo từ provider
# `openai` vẫn giữ đủ ngữ cảnh.
#
# JAVIS_CODEX_TRANSPORT: auto (mặc định) = WebSocket như Codex, trừ khi máy này vừa thấy
# WebSocket hỏng thì đi HTTPS một thời gian; http = luôn HTTPS; ws = luôn để Codex tự quyết.
CODEX_HTTP_PROVIDER = "javis-chatgpt-http"
_WS_HONG_FILE = "codex_ws_hong.json"
_WS_HONG_TTL = 3 * 86400        # hết hạn thì thử lại WebSocket: lỗi phía mạng hay phía OpenAI đều có lúc hết
_RECONNECT_RE = re.compile(r"^\s*(Reconnecting\.\.\.|Falling back from WebSockets)", re.I)


def _codex_home() -> Path:
    home = os.getenv("CODEX_HOME")
    return Path(home) if home else _home_dir() / ".codex"


def _windows() -> bool:
    return os.name == "nt"


def codex_windows_sandbox_config(sandbox: Optional[str], codex_home=None) -> list:
    """`-c` overrides that make `--sandbox` mean what it says on Windows (#1133).

    On Windows, with no `[windows] sandbox` in config.toml, Codex quietly downgrades `workspace-write` to `read-only`:
    every background job at `auto` could read but not write, and stopped as if waiting for the owner. Javis asks for the
    unelevated Windows sandbox (no admin prompt) whenever it sets a sandbox. A choice already made in config.toml of
    that Codex home (for example `elevated`) is kept: an override would beat it. Nothing on other systems, nothing when
    no sandbox is set (full access)."""
    if not sandbox or not _windows():
        return []
    try:
        import tomllib
        cfg = Path(codex_home or _codex_home()) / "config.toml"
        if cfg.is_file():
            with open(cfg, "rb") as f:
                if ((tomllib.load(f) or {}).get("windows") or {}).get("sandbox"):
                    return []
    except Exception:  # noqa: BLE001 - an unreadable config: still ask for the sandbox that makes writes work
        pass
    return ['windows.sandbox="unelevated"']


# Báo lỗi khách 04/10/2026 (Windows, 0.71.0): mọi lượt chat ChatGPT chết với "Codex lỗi (exit 1):
# WARNING: proceeding, even though we could not create PATH aliases: Could not find home
# directory". Codex tự tìm home bằng `dirs::home_dir()`: trên Windows hàm đó hỏi thẳng hồ sơ người
# dùng của Windows (SHGetKnownFolderPath), KHÔNG đọc USERPROFILE, nên hồ sơ hỏng, hồ sơ tạm hay
# tài khoản không có hồ sơ là Codex mù home, không thấy auth.json, trong khi Javis (đọc
# USERPROFILE/HOME qua `_home_dir`) vẫn thấy đăng nhập ChatGPT đầy đủ. Đặt CODEX_HOME thì Codex
# bỏ qua hẳn bước hỏi Windows, và cả hai bên nhìn cùng một thư mục.
def _mark_env(env, tag):
    """`env` plus the background-work mark of turn `tag` (tien_trinh_nen.mark_env). Never fails a turn."""
    try:
        import tien_trinh_nen
        return tien_trinh_nen.mark_env(env, tag)
    except Exception:  # noqa: BLE001
        return env


def codex_env(codex_home: Optional[str] = None) -> dict:
    """Biến môi trường cho MỌI tiến trình Codex mà Javis bật.

    `codex_home`: the folder of an extra ChatGPT account (plan_accounts, 0.353.0). None = account 1, as before.
    The server's environment without Javis's own secrets (child_env, after Harness2#37): Codex runs model-chosen
    commands, and an `env` it prints lands in the transcript."""
    env = child_env.for_engine()
    if codex_home:
        env["CODEX_HOME"] = str(codex_home)
        return env
    if str(env.get("CODEX_HOME") or "").strip():
        return env                      # người dùng tự trỏ chỗ khác: tôn trọng
    home = _home_dir()
    if str(home) in ("", "."):
        return env                      # Javis cũng không biết home: để Codex tự xoay như cũ
    codex_home = home / ".codex"
    try:
        # Codex bắt CODEX_HOME phải tồn tại sẵn (nó canonicalize), máy chưa từng đăng nhập thì chưa có.
        codex_home.mkdir(parents=True, exist_ok=True)
    except OSError:
        return env
    env["CODEX_HOME"] = str(codex_home)
    if os.name == "nt":
        if not env.get("USERPROFILE"):
            env["USERPROFILE"] = str(home)
    elif not env.get("HOME"):
        env["HOME"] = str(home)
    return env


# Câu Codex in khi một server MCP `required` không lên (codex-mcp/src/connection_manager/required.rs).
# Việc nền theo lịch đặt hub là server bắt buộc (mcp_hub.CODEX_REQUIRED_KEY).
CODEX_REQUIRED_FAIL = "required MCP servers failed to initialize"


def codex_loi_hub_bat_buoc(text) -> bool:
    """Lỗi engine này có phải "hub bắt buộc không lên" của Codex không."""
    return CODEX_REQUIRED_FAIL in str(text or "")


def codex_error_text(returncode, stderr_lines) -> str:
    """Câu lỗi khi Codex thoát giữa chừng. Lỗi không tìm thấy home thì nói bằng lời người
    dùng hiểu và chỉ cách xử lý, dòng gốc của Codex vẫn giữ ở dưới để chẩn đoán."""
    raw = "\n".join(stderr_lines[-5:])
    # Hub bắt buộc không lên: lý do đứng ĐẦU. stderr của Codex mở đầu bằng vài dòng log rmcp dài
    # (thử với codex-cli 0.161.0), mà thẻ chat chỉ giữ 300 ký tự và reminders.json 400, nên để
    # nguyên thì đúng dòng nói lý do bị cắt mất.
    hub = next((str(l).strip() for l in stderr_lines if CODEX_REQUIRED_FAIL in str(l)), "")
    if hub:
        return localefmt.chu(
            "Cổng công cụ của Javis (hub) không lên kịp nên Codex không mở phiên, việc chưa chạy. "
            "Chi tiết từ Codex (exit {code}): {ly_do}",
            "The Javis tool hub did not come up in time, so Codex did not open a session and the job "
            "did not run. Details from Codex (exit {code}): {ly_do}",
            code=returncode, ly_do=hub[hub.find(CODEX_REQUIRED_FAIL):][:240])
    if any("could not find home directory" in str(l).lower() for l in stderr_lines):
        return localefmt.chu(
            "Codex không tìm thấy thư mục người dùng trên máy này nên không đọc được đăng nhập "
            "ChatGPT. Hay gặp khi Windows đang dùng hồ sơ tạm hoặc Javis được bật bằng một tài "
            "khoản khác. Đăng xuất Windows rồi đăng nhập lại (hoặc khởi động lại máy), sau đó bật "
            "lại Javis bằng chính tài khoản đó.\n\nChi tiết từ Codex (exit "
            + str(returncode) + "):\n" + raw,
            "Codex could not find the user folder on this computer, so it cannot read the ChatGPT "
            "sign-in. This usually happens when Windows is on a temporary profile or Javis was "
            "started under another account. Sign out of Windows and back in (or restart), then "
            "start Javis again from that same account.\n\nDetails from Codex (exit "
            + str(returncode) + "):\n" + raw)
    return "Codex lỗi (exit " + str(returncode) + "):\n" + raw


def _codex_dung_provider_rieng() -> bool:
    """Người dùng tự trỏ Codex sang provider khác (proxy, Ollama...) trong config.toml thì
    Javis không được giành lấy: provider HTTPS của Javis chỉ thay cho `openai` mặc định."""
    try:
        import tomllib
        with open(_codex_home() / "config.toml", "rb") as f:
            prov = str((tomllib.load(f) or {}).get("model_provider") or "").strip()
    except Exception:
        return False
    return bool(prov) and prov not in ("openai", CODEX_HTTP_PROVIDER)


def ghi_codex_ws_hong(ly_do: str = "") -> None:
    """Nhớ rằng WebSocket của Codex vừa hỏng trên máy này (ghi đè mốc cũ)."""
    try:
        f = _state_dir() / _WS_HONG_FILE
        f.write_text(json.dumps({"ts": time.time(), "ly_do": str(ly_do)[:300]},
                                ensure_ascii=False), encoding="utf-8")
    except Exception as e:
        print(f"[codex ws] không ghi được dấu hỏng: {e}", file=sys.stderr)


def codex_transport() -> str:
    """'http' hoặc 'ws' cho lượt Codex sắp chạy."""
    chon = str(os.getenv("JAVIS_CODEX_TRANSPORT", "auto")).strip().lower()
    if chon in ("http", "https", "sse"):
        return "http" if not _codex_dung_provider_rieng() else "ws"
    if chon in ("ws", "websocket", "websockets", "off"):
        return "ws"
    try:
        d = json.loads((_state_dir() / _WS_HONG_FILE).read_text(encoding="utf-8"))
        moi = time.time() - float(d.get("ts") or 0) < _WS_HONG_TTL
    except Exception:
        moi = False
    return "http" if moi and not _codex_dung_provider_rieng() else "ws"


def codex_http_config() -> list:
    """Các `-c` khai provider HTTPS của Javis và chọn nó."""
    p = f"model_providers.{CODEX_HTTP_PROVIDER}"
    return [f'{p}.name="OpenAI"',
            f'{p}.base_url="https://chatgpt.com/backend-api/codex"',
            f'{p}.wire_api="responses"',
            f"{p}.requires_openai_auth=true",
            f"{p}.supports_websockets=false",
            f'model_provider="{CODEX_HTTP_PROVIDER}"']


def la_thong_bao_ket_noi_lai(msg: str) -> bool:
    """Dòng Codex tự thử lại / tự lùi đường truyền: tin tạm thời, KHÔNG phải lỗi của lượt."""
    return bool(_RECONNECT_RE.match(str(msg or "")))


def cau_ket_noi_lai(msg: str) -> str:
    """Dòng trạng thái tiếng Việt cho một tin thử lại của Codex (hiện tạm, không thành bong bóng)."""
    s = str(msg or "")
    if s.lower().lstrip().startswith("falling back"):
        return localefmt.chu("Codex chuyển sang đường HTTPS để tới ChatGPT…",
                             "Codex is switching to HTTPS to reach ChatGPT…")
    m = re.search(r"(\d+)\s*/\s*(\d+)", s)
    lan = f" (lần {m.group(1)}/{m.group(2)})" if m else ""
    lan_en = f" (attempt {m.group(1)}/{m.group(2)})" if m else ""
    return localefmt.chu(f"Kết nối tới ChatGPT bị ngắt, Codex đang tự kết nối lại{lan}…",
                         f"The connection to ChatGPT dropped, Codex is reconnecting{lan_en}…")


# Loại item của Codex là một BƯỚC LÀM VIỆC (lệnh máy, gọi tool, tìm web), hiện thành bước trong chat.
_CODEX_TOOL_ITEMS = ("mcp_tool_call", "command_execution", "function_call",
                     "tool_call", "local_shell_call", "web_search_call")


# A message Codex writes right before it works ("Let me check the class list.") is a lead-in, not part of the answer.
# Codex sends it as its own agent message, and both readers used to join every message of the turn into the answer, so
# a customer bot sent the lead-in too (LDA report, 31/10/2026). Longer text before a step is kept: it may be content.
CODEX_LEAD_IN_MAX = 280


def codex_answer_text(messages: list) -> str:
    """The turn's answer from its agent messages, lead-ins left out. Each message: {"text", "phase", "before_step"}.

    `phase` comes from app-server ("commentary" / "final_answer"); `codex exec` and some models send none, and then a
    short message followed by a work step in the same turn counts as a lead-in. If that would leave nothing, every
    message is kept: an answer with a lead-in beats an empty reply."""
    def lead_in(m):
        if m.get("phase") == "final_answer":
            return False
        if m.get("phase") == "commentary":
            return True
        return bool(m.get("before_step")) and len(str(m.get("text") or "").strip()) <= CODEX_LEAD_IN_MAX
    keep = [m for m in messages if not lead_in(m)] or list(messages)
    return "\n".join(str(m.get("text") or "") for m in keep)


def codex_mark_step(messages: list) -> None:
    """A work step started: every message so far came before a step."""
    for m in messages:
        m["before_step"] = True


def _codex_tool_name(it: dict) -> str:
    """Tên bước: LOẠI việc, không phải nguyên câu lệnh. Trước 0.64.77 lệnh shell lấy `command` làm
    tên, nên Telegram in nguyên `/bin/sh -lc "sed -n ..."` lên dòng vết. mcp_tool_call của Codex
    có `server` + `tool`: tên tool mới nói việc gì."""
    return str(it.get("tool") or it.get("name") or it.get("server") or it.get("type") or "")[:80]


# Text-only Codex (moved here from team_engine on 2026-11-30 so every text-only caller shares ONE recipe: the group
# turn, `aux_engine.strip_tools` and the Auto goal turn). Native tools are switched off with `-c features.<name>=false`.
# A name a given Codex does not know is ignored (tested), so the list may be longer than what one build has.
# 23/11/2026 (field report, GPT-6 astra): with only `code_mode_host` off, Codex 0.171 still handed the model code
# mode's run-code tool; the model called it, got "code-mode host is disabled", and told the team it "could not read the
# config". `code_mode` and `code_mode_only` go off too.
CODEX_TEXT_ONLY_OFF_FEATURES = (
    "shell_tool", "unified_exec", "view_image", "goals", "apps", "multi_agent", "multi_agent_v2", "image_generation",
    "browser_use", "browser_use_external", "computer_use", "plugins", "tool_suggest", "skill_search", "sleep_tool",
    "code_mode", "code_mode_only", "code_mode_host", "in_app_browser", "shell_snapshot", "js_repl", "memories")
_CODEX_TEXT_ONLY_PREFIXES = ("mcp_servers", "features.", "web_search", "service_tier=")


def codex_text_only(cc):
    """Put a CodexCLI in text-only mode: no profile (`-p` is where the hub lives), no hub turn key, no live steering,
    `mcp_servers={}`, web search off, every native tool feature off, and ALWAYS `--sandbox read-only`, also when the
    machine sets `JAVIS_CODEX_SANDBOX=off`: a text-only turn runs no command, so a sandbox that cannot start in Docker
    does not hurt the answer, while a leftover tool (`apply_patch`) is refused at the policy layer.

    Checked on 2026-11-30 with Codex 0.172.0 against a fake Responses server: gpt-5.5 is offered only
    `request_user_input` and `apply_patch` (without these flags: exec_command, web_search, view_image, goals and more);
    an `apply_patch` to an absolute or a relative path answers "patch rejected: writing is blocked by read-only
    sandbox", and `exec_command`/`shell` answer "unsupported call". gpt-6-astra still lists code mode and the agent
    tools, but `exec` answers "code-mode host is disabled" and `spawn_agent` "unsupported call". No file was written."""
    cc.profile = None
    cc.hub_turn = False
    cc.steer = False
    cc.sandbox = "read-only"
    cfg = [c for c in (cc.extra_config or []) if not str(c).startswith(_CODEX_TEXT_ONLY_PREFIXES)]
    cfg.append("mcp_servers={}")
    cfg.append('web_search="disabled"')
    cfg += [f"features.{f}=false" for f in CODEX_TEXT_ONLY_OFF_FEATURES]
    # Fast mode (0.164.0): text-only turns run at the normal tier whatever config.toml says.
    cfg.append('service_tier="default"')
    cc.extra_config = cfg
    cc.text_only = True
    return cc


def codex_is_text_only(cc) -> bool:
    """True only when `cc` still holds exactly what `codex_text_only` set: a later `-c` that re-adds an MCP server,
    turns a feature back on, or a profile, hub key, steering or a looser sandbox makes it False."""
    if getattr(cc, "text_only", False) is not True:
        return False
    if getattr(cc, "profile", None) or getattr(cc, "hub_turn", False) or getattr(cc, "steer", False):
        return False
    if getattr(cc, "sandbox", None) != "read-only":
        return False
    cfg = [str(c) for c in (getattr(cc, "extra_config", None) or [])]
    want = {"mcp_servers={}", 'web_search="disabled"'} | {f"features.{f}=false" for f in CODEX_TEXT_ONLY_OFF_FEATURES}
    if not want.issubset(cfg):
        return False
    # Nothing else may touch MCP, features or web search (the last `-c` for a key wins in Codex).
    return all(c in want for c in cfg if c.startswith(("mcp_servers", "features.", "web_search")))


# Only jobs whose callers consume a single answer. Team, chat, workflow and
# arbitrary text-only engines can keep a thread between queries.
def _codex_one_shot(cli) -> bool:
    if os.getenv("JAVIS_CODEX_EPHEMERAL", "1").strip().lower() in ("0", "no", "false", "off"):
        return False
    tag = str(cli.tag or "")
    return codex_is_text_only(cli) and (
        tag in {"next-prompt", "customer-profile", "reply-policy", "reply-policy-review",
                "agent-judge", "learn-agent-recall", "transcript-rewrite", "habit-coach", "incident-triage"}
        or tag.startswith(("improvement-loop-solve-", "improvement-loop-improve-", "auto-learning-"))
    )


class CodexCLI:
    def __init__(self, cwd: Optional[str] = None, tag: str = "chat", model: Optional[str] = None,
                 instructions: Optional[str] = None):
        self.cli_path = find_codex_cli()
        self.cwd = cwd or os.getcwd()
        self.tag = tag
        self.model = model              # gpt-5.5 / gpt-5.4 ...
        self.instructions = instructions
        self.extra_config = []          # list '-c key=value' (override config, vd thêm mcp_servers)
        self.profile = None             # tên profile codex (-p) - Javis ghi javis.config.toml để thêm MCP
        self.session_id = None          # Codex thread_id; có giá trị → `codex exec resume <id>`
        # Sandbox của Codex: None = toàn quyền (mặc định, giữ nguyên hành vi cũ của chat/workflow).
        # Việc nền đặt 'read-only' / 'workspace-write' để khớp mode suggest/auto của loop -
        # Codex KHÔNG có allowlist per-call như Claude nên đây là lớp chặn thật sự duy nhất.
        self.sandbox = None
        # Brain nhận ảnh Codex tự vẽ (anh_codex). None = dùng cwd. Phiên trang Coding có cwd là
        # repo nên caller phải đặt rõ, kẻo ảnh rơi vào cây mã nguồn thay vì brain.
        self.vault_root = None
        # 'http' / 'ws' ép đường truyền; None = codex_transport() tự chọn mỗi lượt.
        self.transport = None
        # True only when the profile's `javis` entry is the hub (main._apply_codex_hub): then each
        # query carries the current turn's key so hub hooks know who is talking (turn_context).
        # Off otherwise, because an override under mcp_servers.javis with no hub entry would
        # create a broken half-entry.
        self.hub_turn = False
        # True only on the main engine of a chat turn (web or chat channel, set by main.py): the turn then runs on
        # `codex app-server` and takes the owner's messages mid-way (codex_steer.py, 0.213.0).
        self.steer = False
        # Folder of an extra ChatGPT account (plan_accounts.use, 0.353.0). None = account 1 (~/.codex).
        self.codex_home = None
        # The part of `instructions` a resumed thread must still follow when it changes (issue #2468): a bot's role and
        # rules, rebuilt every turn. Empty = the thread keeps its first turn's instructions (codex_steer.py).
        self.refresh_instructions = ""

    def is_available(self) -> bool:
        return self.cli_path is not None

    def _build_args(self) -> list[str]:
        """Dựng argv cho lượt mới/resume.

        Cờ sandbox/approval/model/profile/config là GLOBAL của Codex CLI. Một số bản CLI
        chấp nhận chúng sau ``exec``, nhưng bản trên VPS không nhận
        ``exec --ask-for-approval`` và thoát exit 2. Đặt tất cả global flag trước
        subcommand để tương thích cả bản cũ lẫn mới.
        """
        args = [self.cli_path]
        if self.sandbox:
            args += ["--sandbox", self.sandbox, "--ask-for-approval", "never"]
        else:
            args += ["--dangerously-bypass-approvals-and-sandbox"]
        if self.model:
            args += ["-m", self.model]
        if self.profile:
            args += ["-p", self.profile]
        for c in (self.extra_config or []):
            args += ["-c", c]
        for c in codex_windows_sandbox_config(self.sandbox, self.codex_home):
            args += ["-c", c]
        if self.hub_turn:
            # Built per query, inside the turn: the same CodexCLI serves many turns (and several
            # people in one group chat), so the key can never live in extra_config.
            try:
                import turn_context
                luot = turn_context.codex_override()
            except Exception as e:   # noqa: BLE001 - no key means "nobody", never a broken turn
                print(f"[codex] khoá lượt lỗi: {type(e).__name__}: {e}", file=sys.stderr)
                luot = None
            if luot:
                args += ["-c", luot]
        if (self.transport or codex_transport()) == "http":
            for c in codex_http_config():
                args += ["-c", c]
        args += ["exec", "--json", "--skip-git-repo-check"]
        if self.session_id:
            args += ["resume", self.session_id]
        elif _codex_one_shot(self):
            args.append("--ephemeral")
        args.append("-")
        return args

    async def query(self, prompt: str) -> AsyncIterator[dict]:
        if self.cli_path:
            import codex_steer
            if codex_steer.wanted(self):
                agen = codex_steer.run(self, prompt)
                try:
                    first = await agen.__anext__()
                except StopAsyncIteration:
                    return
                except codex_steer.Fallback:
                    first = None   # could not start on app-server: the exec path below, as before 0.213.0
                if first is not None:
                    try:
                        yield first
                        async for ev in agen:
                            yield ev
                    finally:
                        await agen.aclose()   # Stop or an abandoned turn: close app-server now, not at GC
                    return
        async for ev in self._query_exec(prompt):
            yield ev

    async def _query_exec(self, prompt: str) -> AsyncIterator[dict]:
        if not self.cli_path:
            yield {"type": "error", "content": localefmt.chu("Không tìm thấy Codex CLI (cần ChatGPT login qua codex).",
                                                             "Codex CLI not found (ChatGPT sign-in through codex is needed).")}
            return
        resume_requested = bool(self.session_id)
        t_bat_dau = time.time()
        import brain_wall
        # A coworker's Codex does not reach the other brains.
        args = brain_wall.command(self._build_args(), self.cwd, own_sandbox=bool(self.sandbox))
        # Codex exec không nhận system-prompt riêng → gộp instructions (vai trò agent) vào đầu prompt.
        # Prompt bơm qua STDIN (positional "-") thay vì argv - né trần command line 32767 ký tự
        # của Windows (WinError 206 khi dán bài dài).
        full_prompt = (self.instructions.strip() + "\n\n" + prompt) if self.instructions else prompt
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue = asyncio.Queue()
        SENTINEL = object()
        exit_info = {"rc": None}   # the process's exit code, read when the stream ends (25/11/2026)

        def reader_thread():
            proc = None
            tinfo = {"timed_out": False}
            last = {"t": time.time()}
            from claude_sdk_engine import tran_watchdog
            # Ba trần, None = không giới hạn. Parity với engine Claude SDK, kể cả mặc định: cả ba
            # đều bỏ trần. Trần chờ TOOL (1 tiếng) cũng bỏ từ 2026-11-07 theo lời chủ repo ("bỏ hết
            # các trần của các model"); muốn có lại thì đặt JAVIS_CLAUDE_TOOL_TIMEOUT.
            IDLE = tran_watchdog("JAVIS_CLAUDE_IDLE_TIMEOUT", "0")
            TOOL_IDLE = tran_watchdog("JAVIS_CLAUDE_TOOL_TIMEOUT", "0")
            FIRST_IDLE = tran_watchdog("JAVIS_CLAUDE_FIRST_TIMEOUT", "0")
            busy = {"n": 0}   # số item tool/lệnh đã started mà chưa completed
            seen = {"dong_dau": False}   # đã có dòng đầu tiên chưa (quyết định dùng trần nào)
            _TOOL_ITEMS = ("command_execution", "mcp_tool_call", "function_call",
                           "tool_call", "local_shell_call", "web_search_call")
            try:
                creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                import codex_rebuild
                proc = codex_rebuild.launch(
                    subprocess.Popen, args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    cwd=self.cwd, text=True, encoding="utf-8", errors="replace", bufsize=1,
                    creationflags=creationflags, start_new_session=(os.name != "nt"),
                    env=_mark_env(codex_env(getattr(self, "codex_home", None)), self.tag),
                )
                with _PROC_LOCK:
                    _ACTIVE_PROCS[proc] = self.tag
                _yield_cpu(proc)
                # Nhớ pid (= mã nhóm tiến trình) theo tag lượt: hết lượt mà nhóm còn sống là Codex
                # đã bỏ lại lệnh chạy ngầm, Javis nhận theo dõi (tien_trinh_nen, 0.64.66).
                try:
                    import tien_trinh_nen
                    tien_trinh_nen.ghi_nhom(self.tag, proc.pid)
                except Exception:
                    pass

                def _feed_stdin():
                    try:
                        proc.stdin.write(full_prompt)
                        proc.stdin.close()
                    except Exception:
                        pass
                threading.Thread(target=_feed_stdin, daemon=True).start()

                def _watchdog(p):
                    while p.poll() is None:
                        if busy["n"] > 0:
                            limit, ly_do = TOOL_IDLE, "tool"
                        elif seen["dong_dau"]:
                            limit, ly_do = IDLE, "im"
                        else:
                            limit, ly_do = FIRST_IDLE, "dau"
                        # limit None = trần đó bị tắt: cứ để codex chạy, người dùng bấm Dừng
                        # được và việc nền vẫn có trần wall-clock riêng.
                        if limit and time.time() - last["t"] > limit:
                            tinfo["timed_out"] = True
                            _kill_tree(p)
                            if ly_do == "tool":
                                err = localefmt.chu(
                                    f"Tool chạy quá {int(TOOL_IDLE)}s chưa xong - đã dừng để tránh treo "
                                    f"server. (tăng JAVIS_CLAUDE_TOOL_TIMEOUT nếu tác vụ thật sự dài hơn, "
                                    f"đặt 0 để bỏ hẳn trần)",
                                    f"A tool ran over {int(TOOL_IDLE)}s without finishing - stopped to avoid hanging the "
                                    f"server. (raise JAVIS_CLAUDE_TOOL_TIMEOUT if the job really takes longer, "
                                    f"set 0 to remove the limit)")
                            elif ly_do == "dau":
                                err = localefmt.chu(
                                    f"Codex chưa trả lời gì sau {int(FIRST_IDLE)}s - đã dừng để tránh treo "
                                    f"server. Hay gặp khi hội thoại đã rất dài: lượt đầu phải nạp lại toàn "
                                    f"bộ ngữ cảnh nên lâu. Mở hội thoại mới thường hết ngay. "
                                    f"(JAVIS_CLAUDE_FIRST_TIMEOUT=0 để bỏ hẳn trần này)",
                                    f"Codex had not answered after {int(FIRST_IDLE)}s - stopped to avoid hanging the "
                                    f"server. Common when the conversation is very long: the first turn must reload the whole "
                                    f"context, which is slow. A new conversation usually fixes it. "
                                    f"(JAVIS_CLAUDE_FIRST_TIMEOUT=0 removes this limit)")
                            else:
                                err = localefmt.chu(
                                    f"Codex đang trả lời rồi im {int(IDLE)}s - đã dừng để tránh treo server. "
                                    f"(JAVIS_CLAUDE_IDLE_TIMEOUT=0 để bỏ hẳn trần này)",
                                    f"Codex went silent for {int(IDLE)}s mid-answer - stopped to avoid hanging the server. "
                                    f"(JAVIS_CLAUDE_IDLE_TIMEOUT=0 removes this limit)")
                            asyncio.run_coroutine_threadsafe(queue.put({"__error__": err}), loop)
                            return
                        time.sleep(5)
                threading.Thread(target=_watchdog, args=(proc,), daemon=True).start()

                stderr_lines = []

                def read_stderr():
                    for line in proc.stderr:
                        line = line.rstrip()
                        if line:
                            stderr_lines.append(line)
                st = threading.Thread(target=read_stderr, daemon=True)
                st.start()
                for line in proc.stdout:
                    last["t"] = time.time()
                    seen["dong_dau"] = True   # có chữ rồi → từ đây dùng trần ngắn IDLE
                    line = line.strip()
                    if line:
                        # Theo dõi tool/lệnh đang chạy dở để watchdog nới trần đúng lúc
                        if '"item.started"' in line and any(t in line for t in _TOOL_ITEMS):
                            busy["n"] += 1
                        elif '"item.completed"' in line and any(t in line for t in _TOOL_ITEMS):
                            busy["n"] = max(0, busy["n"] - 1)
                        asyncio.run_coroutine_threadsafe(queue.put(line), loop)
                proc.wait()
                st.join(timeout=2)
                exit_info["rc"] = proc.returncode
                # 25/11/2026: a non-zero exit is an error also with nothing on stderr (before, the chat then showed
                # "(no content returned)"). A process killed by a signal (Stop, a cancelled turn) stays quiet as before.
                if proc.returncode not in (0, None) and not tinfo["timed_out"] \
                        and (stderr_lines or proc.returncode > 0):
                    asyncio.run_coroutine_threadsafe(
                        queue.put({"__error__": codex_error_text(proc.returncode, stderr_lines or ["(no output)"])}),
                        loop)
            except Exception as e:
                traceback.print_exc()
                asyncio.run_coroutine_threadsafe(queue.put({"__error__": f"Codex subprocess: {type(e).__name__}: {e}"}), loop)
            finally:
                try:
                    if proc is not None:
                        with _PROC_LOCK:
                            _ACTIVE_PROCS.pop(proc, None)
                except Exception:
                    pass
                asyncio.run_coroutine_threadsafe(queue.put(SENTINEL), loop)

        threading.Thread(target=reader_thread, daemon=True).start()

        final_text = ""
        messages = []   # this turn's agent messages, joined into `final_text` when the turn ends (codex_answer_text)
        sandbox_hong = False
        # 2026-11-16: each agent message is its own paragraph in the live chat, as on the app-server path
        # (codex_steer); they used to reach the chat glued together ("...xong.Bước tiếp...").
        import text_breaks
        shown = text_breaks.Joiner()
        ended = False   # the turn ended (finished or failed): it has an outcome
        while True:
            item = await queue.get()
            if item is SENTINEL:
                if not ended and (exit_info["rc"] or 0) >= 0:
                    # 25/11/2026: Codex went away without ending the turn and without an error (exit 0 before the
                    # end event). Say so instead of leaving an empty bubble.
                    yield {"type": "error", "content": localefmt.chu(
                        "Codex dừng giữa chừng, chưa trả lời và không báo lỗi. Thử gửi lại; vẫn vậy thì đổi model "
                        "khác (model này có thể chưa dùng được với gói ChatGPT đang đăng nhập).",
                        "Codex stopped before answering and reported no error. Send again; if it repeats, pick "
                        "another model (this one may not be available on the ChatGPT plan signed in).")}
                break
            if isinstance(item, dict) and "__error__" in item:
                ended = True
                # Lỗi chỉ có trên stderr (Codex thoát trước khi phát sự kiện JSON nào) vẫn có thể là mất
                # rollout: gắn cờ để caller dựng lại ngữ cảnh từ lịch sử, như nhánh sự kiện JSON ở dưới.
                yield {"type": "error", "content": item["__error__"],
                       "resume_failed": resume_requested and _looks_like_codex_resume_error(item["__error__"])}
                continue
            try:
                ev = json.loads(item)
            except json.JSONDecodeError:
                continue
            t = ev.get("type")
            # A model quoting a bwrap error (or a successful command reading one
            # from a log) is not evidence that this turn failed to start a sandbox.
            if self.sandbox and not sandbox_hong and _codex_sandbox_failed(ev):
                sandbox_hong = True
                print(f"[codex sandbox] sandbox={self.sandbox} failed to start", file=sys.stderr)
            if t == "thread.started":
                thread_id = ev.get("thread_id") or ""
                if thread_id and "--ephemeral" not in args:
                    self.session_id = thread_id
                    # Phát ngay để caller lưu trước cả khi lượt bị ngắt giữa chừng.
                    yield {"type": "session", "session_id": thread_id}
            elif t in ("item.started", "item.updated", "item.completed") \
                    and (ev.get("item") or {}).get("type") == "todo_list":
                # Codex's plan for this turn (update_plan). Each update carries the whole list; the chat draws it as a
                # checklist (turn_plan.py). It used to fall through every branch and be dropped.
                it = ev.get("item") or {}
                yield {"type": "tool_call", "name": "todo_list", "item": it}
            elif t == "item.started":
                # Codex báo lúc một bước BẮT ĐẦU (đo 08/10, Codex 0.160: lệnh `ping` 5 giây có
                # item.started ở giây 8,8, item.completed ở giây 14). Trước 0.86.1 Javis chỉ nghe
                # item.completed, nên suốt lúc một lệnh dài chạy, khung chat im hẳn và người dùng
                # tưởng treo (khách báo 08/10). Phát `progress` để trang hiện ngay bước đang chạy;
                # nơi nào không biết loại này thì bỏ qua, `tool_call` lúc xong vẫn y như cũ.
                it = ev.get("item") or {}
                itype = it.get("type")
                if itype in _CODEX_TOOL_ITEMS:
                    codex_mark_step(messages)
                    yield {"type": "progress", "name": _codex_tool_name(it), "item": it,
                           "id": str(it.get("id") or "")}
            elif t == "item.completed":
                it = ev.get("item") or {}
                itype = it.get("type")
                if itype in ("context_compaction", "contextCompaction"):
                    # Codex summarised the thread: earlier tool results may be gone (tool_result_reuse).
                    import tool_result_reuse
                    tool_result_reuse.forget_current_turn()
                if itype == "agent_message":
                    # Bóc dấu trích dẫn nội bộ của OpenAI TRƯỚC khi text đi bất cứ đâu. Nếu
                    # để lọt, ba ký tự vô hình đó hiện thành ô vuông giữa câu trả lời, VÀ đi
                    # thẳng vào lịch sử hội thoại - lượt sau model đọc lại rồi tưởng
                    # "turn4view0" là một nguồn có thật để trích dẫn tiếp.
                    txt = engine.strip_provider_markers(it.get("text") or "")
                    if txt.strip():
                        # Shown live as before; the answer (`final`) leaves lead-ins out (codex_answer_text).
                        messages.append({"text": txt, "phase": it.get("phase")})
                        shown.tool()   # a new message: a new paragraph after earlier text
                        yield {"type": "text", "content": shown.text(txt)}
                elif itype in _CODEX_TOOL_ITEMS:
                    codex_mark_step(messages)
                    # Câu lệnh đi kèm trong `item` để tool_label.chi_tiet rút ra khi cần.
                    name = _codex_tool_name(it)
                    # Kèm `item` THÔ. Codex không có trường file_path chuẩn hoá như Claude:
                    # đường dẫn nằm rải trong changes[]/arguments/command tuỳ loại item, và
                    # khuôn còn đổi theo bản CLI. Caller tự moi (channel_context
                    # .candidate_paths_from_tool) thay vì tầng này đoán một khuôn cố định.
                    yield {"type": "tool_call", "name": name, "item": it, "id": str(it.get("id") or "")}
                elif itype == "error" and la_thong_bao_ket_noi_lai(it.get("message")):
                    # Cùng loại tin với nhánh `error` ở dưới, chỉ khác khuôn (bản CLI in cảnh báo
                    # dạng item). Không đẩy lên thành bước tool.
                    msg = str(it.get("message") or "")
                    if "websocket" in msg.lower():
                        ghi_codex_ws_hong(msg)
                    yield {"type": "retry", "content": msg}
                elif itype:
                    if itype == "file_change":
                        codex_mark_step(messages)
                    # Item lạ (vd bản vá file) - KHÔNG dựng thành "đang gọi tool" để khỏi ồn,
                    # nhưng vẫn đẩy payload lên cho caller moi đường dẫn file vừa ghi.
                    yield {"type": "item", "item": it}
            elif t == "turn.completed":
                ended = True
                u = ev.get("usage") or {}
                final_text = codex_answer_text(messages)
                # Dán lời giải thích vào chính bản báo cáo. Không dán thì thứ tới tay chủ là
                # một bài dài model tự kể lại nỗi bối rối của nó, và không ai đọc ra được là
                # phải đi sửa ở tầng container.
                if sandbox_hong:
                    note = localefmt.chu(_NOTE_SANDBOX_HONG, _NOTE_SANDBOX_HONG_EN)
                    if self.sandbox == "read-only":
                        note = localefmt.chu(
                            "⚠ Codex không chạy được lệnh cục bộ trong sandbox chỉ đọc. Câu trả lời vẫn có thể "
                            "dựa trên nội dung đã cung cấp. Những tệp cần đọc bằng lệnh đó chưa được kiểm tra.",
                            "⚠ Codex could not run a local command in the read-only sandbox. The answer can "
                            "still use the supplied context. Files that required that command remain unchecked.")
                    final_text = (final_text + "\n\n" if final_text else "") + note
                if "--ephemeral" in args:
                    try:
                        import usage_index
                        await asyncio.to_thread(usage_index.record_codex_ephemeral, self.model, u)
                    except Exception as exc:
                        print(f"[codex usage] {type(exc).__name__}", file=sys.stderr)
                else:
                    # Ảnh Codex vẽ bằng skill imagegen riêng nằm ở ~/.codex/generated_images, ngoài
                    # brain: chép về attachments/ và nhúng lại để khung chat, Telegram hiện được.
                    # Làm ở đây thì mọi đường gọi Codex (chat, Telegram, workflow, việc nền) cùng có.
                    try:
                        import anh_codex
                        final_text, _ = anh_codex.dua_anh_ve_brain(
                            final_text, self.session_id or "", t_bat_dau,
                            self.vault_root or self.cwd)
                    except Exception as e:
                        print(f"[anh codex] {type(e).__name__}: {e}", file=sys.stderr)
                yield {"type": "final", "content": final_text, "session_id": self.session_id,
                       # Codex đã tính cached_input_tokens trong input_tokens.
                       "tokens_in": u.get("input_tokens") or 0,
                       "tokens_cache_read": u.get("cached_input_tokens") or 0,
                       "tokens_out": u.get("output_tokens") or 0}
            elif t in ("error", "stream.error") and la_thong_bao_ket_noi_lai(ev.get("message")):
                # "Reconnecting... 2/5 (...)": Codex đang tự thử lại, lượt CHƯA hỏng. Đẩy lên thành
                # lỗi là người dùng thấy năm bong bóng đỏ cho một lượt rồi vẫn có câu trả lời.
                # WebSocket hỏng thì nhớ lại để lượt sau đi thẳng HTTPS (codex_transport).
                msg = str(ev.get("message") or "")
                if "websocket" in msg.lower():
                    ghi_codex_ws_hong(msg)
                yield {"type": "retry", "content": msg}
            elif t in ("error", "turn.failed", "thread.error", "stream.error"):
                ended = True
                msg = ev.get("message") or (ev.get("error") or {}).get("message") or json.dumps(ev)[:200]
                yield {"type": "error", "content": "Codex: " + str(msg),
                       "resume_failed": resume_requested and _looks_like_codex_resume_error(str(msg))}
