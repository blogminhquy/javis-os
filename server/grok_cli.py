"""Bộ não thứ 11: xAI Grok Build CLI (binary `grok`), chạy bằng GÓI SuperGrok / X Premium+.

Đối xứng với `GeminiCLI` và `CodexCLI`: Javis không giữ token của ai cả, nó gọi đúng binary
`grok` của máy và mượn phiên đăng nhập mà chính CLI đó giữ trong `~/.grok/auth.json`.

**Vì sao module này KHÔNG chép khuôn `antigravity_cli.py`** - hai chỗ đau nhất của `agy` đều
không có ở đây:

- Trạng thái đăng nhập nằm trong FILE ĐỌC ĐƯỢC (`~/.grok/auth.json`, quyền 0600), không phải
  keyring của hệ điều hành. Nên `auth_status()` đọc đĩa, không phải đẻ một tiến trình mỗi lần
  mở trang Models, và trang Models nói được sự thật thay vì "hãy tự gõ lệnh rồi bấm kiểm tra".
- Cấu hình MCP đọc theo THƯ MỤC LÀM VIỆC (`<cwd>/.grok/config.toml`), nên ghi vào trong brain
  là mỗi brain một hub riêng, không giẫm lên cấu hình cá nhân ở `~/.grok/config.toml` và không
  brain nọ đọc header brain kia. Giống hệt `<brain>/.gemini/settings.json` bên Gemini CLI.

Và nó có thêm một thứ Antigravity không có: `grok login --device-auth` in ra URL + mã, tức
ĐĂNG NHẬP ĐƯỢC TỪ VPS qua nút bấm trên dashboard, không bắt người dùng mở terminal.

**GIỮ của `antigravity_cli.py`: `co_co()` - dò cờ trước khi truyền.** Bản CLI này còn rất mới
và đổi cờ liên tục; truyền một cờ nó chưa có là nó thoát ngay với "unknown flag", hỏng cả lượt
chat chỉ vì một tuỳ chọn phụ. Hỏi `--help` trước rồi mới truyền thì bản cũ vẫn chạy, chỉ mất
tính năng. MỌI cờ dưới đây đều đi qua `co_co()`, không có ngoại lệ.

**SƠ ĐỒ SỰ KIỆN ĐÃ ĐO THẬT (29/08/2026), đừng đoán lại.** Bốn bản vá 0.50.2 tới 0.50.5 đi
vòng quanh đúng chỗ này chỉ vì nó được ĐOÁN từ tài liệu chứ chưa ai chạy một lượt. Nguyên văn
`grok -p "chào" --output-format streaming-json | tail -5` trên máy người dùng:

    {"type":"text","data":" nay"}
    {"type":"text","data":"?"}
    {"type":"available_commands","tools":[...],"commands":[...]}
    {"type":"usage","usage":{"input_tokens":9028,"output_tokens":54,
                             "cache_read_input_tokens":4352,"reasoning_tokens":32},
                    "signature":"..."}
    {"type":"end","stopReason":"end_turn","sessionId":"01a04b69-...","usage":{...,
                  "total_tokens":13434},"num_turns":1,"total_cost_usd":0.020556}

Ba chỗ lệch so với bảng đoán, ghi lại để không ai mắc lại:

- Chữ nằm ở khoá **`data`**, không phải `text`. Đây là gốc rễ của "không trả về nội dung nào":
  lượt chạy đúng, model trả lời đúng, mà Javis gom được toàn chuỗi rỗng.
- Sự kiện `usage` **bọc** số liệu trong khoá `usage`, và tên khoá là `input_tokens` /
  `output_tokens` / `cache_read_input_tokens`.
- Có loại `available_commands` (bảng khai báo tool, xuất hiện ở CẢ đầu lẫn cuối luồng) không
  hề nằm trong tài liệu. Nó KHÔNG phải câu trả lời - xem `_LOAI_KHONG_PHAI_TRA_LOI`.

Mẫu vàng này nằm trong `tests/python/test_grok_cli.py` mục 12; sửa phần dịch sự kiện thì chạy
nó trước.

Những gì còn lại đọc từ tài liệu chính chủ (`xai-org/grok-build`, user-guide) và VẪN PHẢI ĐO
trên máy thật trước khi tin - xem `docs/dev/2026-08-grok-cli.md`:

- `-p/--single <PROMPT>` chạy headless, `--prompt-file <PATH>` đọc prompt từ file.
- `--output-format json` trả một cục có `text`/`sessionId`/`usage`.
- Phiên: `-s/--session-id <ID>` mở mới với id tự cấp, `-r/--resume <ID>` nối lại,
  `-c/--continue` nối phiên gần nhất của thư mục.
- Quyền: `--permission-mode bypassPermissions|defaultMode`, `--allow`/`--deny` theo luật
  `Bash(...)`, `Write(...)`, `Edit(...)`, `MCPTool(...)`; `--max-turns N`.
- MCP: `[mcp_servers.<ten>]` trong `config.toml`, entry HTTP dùng khoá `url` + `headers`.
"""
from __future__ import annotations

import asyncio
import errno
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import AsyncIterator, Optional

import child_env
import localefmt
import own_writes
from claude_cli import _home_dir, _no_window, _yield_cpu, find_binary

try:                       # Python 3.11+ có sẵn; đọc TOML, KHÔNG ghi được.
    import tomllib
except ModuleNotFoundError:   # pragma: no cover - Javis yêu cầu 3.11, đây chỉ là lưới đỡ
    tomllib = None            # type: ignore[assignment]

# Model DỰ PHÒNG, chỉ dùng khi chưa hỏi được danh sách live từ CLI. Cố ý để ngắn và cố ý KHÔNG
# đưa vào `PROVIDER_DEFS`: bài học của `agy` là bảng model chép tay thì sai lặng lẽ, mà tên
# model của xAI đổi liên tục.
MODELS_DU_PHONG = ["grok-4.6", "grok-4.5"]

LENH_CAI = "curl -fsSL https://x.ai/cli/install.sh | bash"
LENH_CAI_WIN = "irm https://x.ai/cli/install.ps1 | iex"

# Mức quyền Javis -> luật chặn của Grok. Xem `permission_cho_mode`.
#
# TÊN TOOL Ở ĐÂY PHẢI LÀ TOOL CỦA GROK, KHÔNG PHẢI CỦA CLAUDE CODE. Bản trước chép nguyên
# danh sách của Claude vào đây, kèm `NotebookEdit(*)` - một tool Grok không có. Grok CLI không
# bỏ qua tên lạ mà TỪ CHỐI cả lượt gọi: "unsupported tool prefix: NotebookEdit".
#
# Hậu quả lắt léo đúng kiểu khó truy: chat THẬT của người dùng chạy ở mức full, mà mức full
# không truyền cờ --deny nào, nên chat vẫn chạy ngon. Chỉ lượt chat thử của thẻ Models là
# chạy ở mức suggest - tức lượt DUY NHẤT đụng vào danh sách này - nên thẻ đỏ lè trong khi mọi
# thứ khác bình thường. Người dùng báo 02/09: "vẫn chạy ào ào mà tại hiện lỗi đó tí".
#
# Bỏ NotebookEdit KHÔNG nới lỏng gì: Grok không có tool sửa notebook thì cũng chẳng có gì để
# chặn. Thêm tên mới vào đây phải kiểm là Grok thật sự có tool đó (test_grok_cli canh).
_LUAT_CHAN = {
    # suggest: CHỈ ĐỌC. Chặn cả ghi file lẫn lệnh máy.
    # `**` as well (2026-12-23): Grok's guide says `*` in a path rule may stop at a folder.
    "suggest": ("Write(*)", "Edit(*)", "Bash(*)", "Write(**)", "Edit(**)"),
    # auto: ghi file nháp được, KHÔNG chạy lệnh máy.
    "auto": ("Bash(*)",),
    # full: không chặn gì ở tầng CLI.
    "full": (),
}


def _grok_home(home=None) -> Path:
    """Thư mục cấu hình của `grok`. GROK_HOME thắng, đúng như CLI xử lý.

    `home`: the folder of an extra Grok account (plan_accounts, 0.353.0). None = account 1."""
    if home:
        return Path(home)
    env = (os.environ.get("GROK_HOME") or "").strip()
    if env:
        return Path(env).expanduser()
    return _home_dir() / ".grok"


def _doc_json(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def find_grok_cli() -> Optional[str]:
    """Tìm binary `grok`. Cửa thoát JAVIS_GROK_BIN cho máy cài chỗ lạ."""
    envp = (os.environ.get("JAVIS_GROK_BIN") or "").strip()
    if envp:
        try:
            if Path(envp).exists():
                return envp
        except Exception:
            pass
    cli = find_binary("grok")
    if cli:
        return cli
    home = _home_dir()
    # Installer chính chủ thả binary vào ~/.local/bin (Unix) hoặc %LOCALAPPDATA% (Windows).
    for p in (home / ".local" / "bin" / "grok",
              home / ".grok" / "bin" / "grok",
              home / ".grok" / "bin" / "grok.exe",   # official Windows installer
              Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "grok" / "grok.exe"):
        try:
            if p.exists():
                return str(p)
        except Exception:
            pass
    return None


def lenh_cai() -> str:
    return LENH_CAI_WIN if os.name == "nt" else LENH_CAI


def _mark_env(env, tag):
    """`env` plus the background-work mark of turn `tag` (tien_trinh_nen.mark_env). Never fails a turn."""
    try:
        import tien_trinh_nen
        return tien_trinh_nen.mark_env(env, tag)
    except Exception:  # noqa: BLE001
        return env


def _grok_env(home=None) -> dict:
    """Môi trường cho một lượt chạy `grok`: kế thừa của server, tắt bộ tự cập nhật.

    Vì sao phải tắt: Javis chạy `grok` headless trên VPS và trong container. Bộ tự cập nhật của
    CLI có thể xen vào giữa lượt - tải bản mới, ghi vào chỗ chỉ đọc, hoặc in thêm chữ vào
    stdout làm hỏng dòng NDJSON đang đọc. Tài liệu chính chủ khuyên đúng điều này cho container.

    Đặt CẢ biến môi trường lẫn cờ `--no-auto-update` (xem `_build_args`) là có chủ ý, không
    phải thừa: cờ đi qua `co_co()` nên bản CLI chưa khai nó thì không được truyền, còn biến môi
    trường thì bản nào cũng nhận hoặc lặng lẽ bỏ qua - không bao giờ làm CLI thoát lỗi. Hai lớp
    phủ cho nhau.
    """
    env = child_env.for_engine()   # the server's environment without Javis's own secrets (after Harness2#37)
    env.setdefault("GROK_DISABLE_AUTOUPDATER", "1")
    if home:
        env["GROK_HOME"] = str(home)   # an extra Grok account's folder (plan_accounts, 0.353.0)
    return env


# ---------------------------------------------------------------------------
# Dò cờ: hỏi `--help` trước, đừng đoán
# ---------------------------------------------------------------------------
_HELP_CACHE: dict = {"path": None, "text": "", "ts": 0.0}
_HELP_TTL = 300.0     # 5 phút: một phiên chat không đẻ tiến trình mỗi lượt, mà nâng cấp bản
                      # CLI xong cũng không phải khởi động lại Javis mới nhận cờ mới.
_HELP_TTL_LOI = 120.0  # kết quả RỖNG cũng nhớ (TTL ngắn hơn): binary hỏng mà chạy lại `--help`
                       # 20s mỗi lượt là biến một CLI hỏng thành cả app chậm theo.


def _binary_sig(cli: str):
    try:
        st = os.stat(cli)
        return (cli, st.st_size, st.st_mtime_ns)
    except OSError:
        return None


def _help_text() -> str:
    """Nội dung `grok --help`, nhớ trong RAM. Rỗng nếu không chạy được."""
    cli = find_grok_cli()
    if not cli:
        return ""
    now = time.time()
    sig = _binary_sig(cli)
    if sig and _HELP_CACHE["text"] and _HELP_CACHE["ts"] and _HELP_CACHE.get("sig") == sig:
        return _HELP_CACHE["text"]     # the same binary says the same: turn code asks on the event loop (PR #2332)
    if _HELP_CACHE["path"] == cli and now - _HELP_CACHE["ts"] < (
            _HELP_TTL if _HELP_CACHE["text"] else _HELP_TTL_LOI):
        return _HELP_CACHE["text"]
    try:
        # stdin=DEVNULL: CLI nào rơi vào màn hỏi tương tác cũng thoát ngay thay vì ngồi chờ
        # bàn phím vô hình ăn trọn timeout (cùng bài học với `agy`, 2026-08-30).
        r = subprocess.run([cli, "--help"], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=20, creationflags=_no_window(),
                           env=_grok_env(), stdin=subprocess.DEVNULL)
        txt = (r.stdout or "") + "\n" + (r.stderr or "")
    except Exception:
        txt = ""
    _HELP_CACHE.update(path=cli, text=txt, ts=now, sig=sig)
    return txt


def co_co(*ten_co: str) -> bool:
    """Binary trên máy CÓ khai cờ này không (`--help` nhắc tới nó).

    Fail-closed: không đọc được `--help` thì coi như KHÔNG có cờ. Chạy thiếu một tuỳ chọn phụ
    còn hơn thoát ngay vì "unknown flag".
    """
    txt = _help_text()
    if not txt:
        return False
    return any(c in txt for c in ten_co)


# ---- Mức effort: chỉ truyền khi CHÍNH `--help` khai cả cờ LẪN giá trị ----
#
# Cùng tinh thần `co_co` nhưng chặt hơn một nấc, vì ở đây sai không chỉ mất một tuỳ chọn: một
# cờ `--effort` có thật mà chỉ nhận `low|high` thì gửi "medium" là CLI thoát ngay, hỏng trọn
# lượt chat. Nên phải thấy TÊN CỜ trong help, và thấy CẢ GIÁ TRỊ định gửi, mới truyền.
#
# Hệ quả thành thật: bản CLI nào không liệt kê giá trị trong help thì Javis không truyền gì
# cả, và độ sâu suy nghĩ rơi về câu nhắc trong prompt. Đó là chủ ý - thà mất một tuỳ chọn còn
# hơn đoán một giá trị rồi làm hỏng lượt chat của người dùng. Khi CLI khai rõ ra thì phần này
# tự chạy, khỏi sửa code.
_CO_EFFORT = ("--effort", "--reasoning-effort")


def co_effort(muc: Optional[str]) -> list:
    """['--effort', '<muc>'] nếu bản CLI này khai đủ cả hai, không thì [] (không truyền gì)."""
    if not muc:
        return []
    txt = _help_text()
    if not txt or not re.search(r"\b" + re.escape(str(muc)) + r"\b", txt):
        return []
    for co in _CO_EFFORT:
        if co in txt:
            return [co, str(muc)]
    return []


def phien_moi() -> str:
    return str(uuid.uuid4())


def permission_cho_mode(mode: Optional[str]) -> list:
    """Mức quyền của Javis -> cờ quyền của Grok. Giá trị lạ về nấc CHẶT NHẤT.

    Fail-closed cố ý: một chuỗi mode gõ sai không được
    phép biến thành toàn quyền ghi file và chạy lệnh máy.

    HÀNG RÀO THẬT nằm ở header `X-Javis-Mode` mà MCP hub áp cho mọi tool đi qua nó - cái đó
    chặn được cả tool của MCP đã đấu. Cờ ở đây chỉ là lớp thứ hai, chặn tool NATIVE của chính
    Grok (Bash/Write/Edit), thứ hub không nhìn thấy.
    """
    m = str(mode or "").strip().lower()
    luat = _LUAT_CHAN.get(m)
    if luat is None:            # mode lạ -> nấc chặt nhất
        luat = _LUAT_CHAN["suggest"]
        m = "suggest"
    args: list = []
    if co_co("--permission-mode"):
        # headless mà để CLI dừng lại hỏi duyệt là treo tới hết giờ, nên luôn đặt tường minh.
        args += ["--permission-mode", "bypassPermissions"]
    if co_co("--deny"):
        for r in luat:
            args += ["--deny", r]
    return args


# A run of the owner's below Full access with the hub at hand (2026-12-23, `hub_only`): its file work goes through the hub
# (javis_read_file, javis_write_file...) at the level of the run. The rule names and `**` come from Grok's
# published guide (permissions, headless mode), where `*` alone may not cross a folder; they were not run on a real CLI.
# A build that does not know the Read rule says so and refuses the whole turn: `query` then drops that rule and asks again.
HUB_ONLY_DENY = ("Read(*)", "Read(**)", "Write(*)", "Write(**)", "Edit(*)", "Edit(**)")
HUB_ONLY_RULE = ("\n\n# === TOOLS FOR THIS MESSAGE ===\nThis message runs below Full access (a later one may not): "
                 "your own file tools and terminal are refused. For the brain's files use the tools of the Javis MCP server: javis_read_file, "
                 "javis_list_dir, javis_search_files, javis_write_file. A refusal is a permission rule, not a broken "
                 "tool: do not try the same step another way now.")
_UNKNOWN_RULE_RE = re.compile(r"unsupported tool prefix:?\s*[\"'`]?(\w+)", re.I)
_unknown_rules: set = set()          # rule names this machine's Grok refused, for the life of the server


def hub_only(g, on: bool = True):
    """Turn the restricted level above on or off for this GrokCLI. Call it after `extra_deny` is set."""
    g.hub_only = bool(on)
    kept = tuple(r for r in (getattr(g, "extra_deny", ()) or ()) if r not in HUB_ONLY_DENY)
    g.extra_deny = kept + (HUB_ONLY_DENY if on else ())
    return g


def permission_no_tools() -> list:
    """Flags for a turn that must run no native tool at all (the member chat, 2026-12-15).

    `permission_cho_mode` passes `bypassPermissions` whenever the build has `--permission-mode`, but the deny rules only
    when it also has `--deny`; on a build with the first and not the second that approves every native tool, Bash
    included. Here bypass goes only together with the full read-only deny list. Without `--deny` no approval flag is
    passed: the CLI then asks before a native tool, which a headless run cannot answer, so nothing runs; the turn waits
    until `GrokCLI.turn_cap` and the caller's tripwire stops it at the first tool call. Not measured on a real CLI
    build without `--deny` (none is known to exist): whether it reports the tool call before it asks."""
    if co_co("--deny"):
        return permission_cho_mode("suggest")
    return []


# Kept when the CLI build lacks `--permission-mode`, and for a no-tools turn on a build without `--deny`
# (see `GrokCLI.turn_cap`).
NO_PERMISSION_FLAG_CAP = 900.0


# Grok's own web tools, refused on top of the read-only level in a turn that may not reach the web.
WEB_DENY = ("WebFetch(*)", "WebSearch(*)")


# Event types that mean a tool ran or is about to. The lists a CLI prints at start (`available_commands`, `tools`) are not.
_TOOL_EVENT_RE = re.compile(r"^tool(?!s)|tool.?(call|use|result|output|start|exec)|(function|mcp).?call|command.?exec", re.I)
# Told to the model of a background turn that `aux_engine.strip_tools` makes text-only.
NO_TOOLS_RULE = "\n\nYou have no tools in this turn. Do not call anything: answer with text only."


def text_only(g):
    """Put a GrokCLI in text-only mode: the read-only deny list, its web tools refused, and the tripwire of
    `GrokCLI.query`. For a turn that carries a stranger's words (a customer bot, another account, the judge of a group).
    Grok has no measured switch that takes ALL its tools away: a read may still run before the tripwire stops the turn,
    but nothing the turn wrote is kept."""
    hub_only(g, False)          # the tripwire holds the turn, and it has no second ask for a build without the Read rule
    g.mode = "suggest"
    g.no_tools = True
    g.extra_deny = tuple(dict.fromkeys(tuple(getattr(g, "extra_deny", ()) or ()) + WEB_DENY))
    return g


def tripped_error(tool: str) -> str:
    return f"Grok Build reached for a tool ({str(tool)[:60]}); the turn was stopped."


def turn_cap_seconds() -> float:
    """JAVIS_GROK_TIMEOUT in seconds; unset, 0, negative or garbage = no cap (the default since 2026-11-07)."""
    try:
        return max(0.0, float(os.environ.get("JAVIS_GROK_TIMEOUT") or 0))
    except ValueError:
        return 0.0


# ---------------------------------------------------------------------------
# TOML tối thiểu: đủ để round-trip `config.toml` của Grok
# ---------------------------------------------------------------------------
def _toml_gia_tri(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return json.dumps(v)
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(_toml_gia_tri(x) for x in v) + "]"
    return json.dumps(str(v), ensure_ascii=False)   # JSON string escape == TOML basic string


def _toml_khoa(k: str) -> str:
    """Khoá TOML: để trần nếu hợp lệ, quote nếu không.

    Bare key của TOML nhận A-Za-z0-9_- nên `mcp_servers`, `javis` lẫn `X-Javis-Mode` đều để
    trần được. Quote hết thì vẫn ĐÚNG nhưng ra một file đầy dấu nháy mà người mở lên đọc phải
    dụi mắt - file này nằm trong brain, người dùng có mở ra xem.
    """
    k = str(k)
    if k and all(c.isascii() and (c.isalnum() or c in "_-") for c in k):
        return k
    return json.dumps(k, ensure_ascii=False)


def _toml_dump(d: dict, duong: tuple = ()) -> str:
    """Serializer TOML tối thiểu: str/bool/số/list/dict lồng nhau.

    Vì sao tự viết thay vì thêm `tomli-w` vào requirements: repo cố ý giữ danh sách phụ thuộc
    gọn (xem lý do chọn `segno` trong requirements.txt), mà thứ cần ghi ở đây là đúng một bảng
    hai tầng. `tomllib` của stdlib chỉ ĐỌC được, nên phần ghi phải tự lo.

    HẠN CHẾ ĐÃ BIẾT: round-trip qua đây làm MẤT CHÚ THÍCH trong file. Chấp nhận được vì file
    này nằm trong `<brain>/.grok/` - thư mục do chính Javis dựng trong brain, không phải
    `~/.grok/config.toml` cá nhân của người dùng.
    """
    dong: list = []
    bang_con: list = []
    for k, v in d.items():
        if isinstance(v, dict):
            bang_con.append((k, v))
        else:
            dong.append(f"{_toml_khoa(k)} = {_toml_gia_tri(v)}")
    ra = ""
    if duong and dong:
        ra += "[" + ".".join(_toml_khoa(x) for x in duong) + "]\n"
    ra += "\n".join(dong)
    if dong:
        ra += "\n"
    for k, v in bang_con:
        con = _toml_dump(v, duong + (k,))
        if con.strip():
            ra += ("\n" if ra.strip() else "") + con
        else:
            ra += ("\n" if ra.strip() else "") + "[" + ".".join(
                _toml_khoa(x) for x in duong + (k,)) + "]\n"
    return ra


def _doc_toml(p: Path) -> dict:
    """Đọc TOML, KHÔNG phân biệt được 'không có file' với 'file hỏng'. Chỉ dùng khi đọc hỏng
    cũng không sao (liệt kê model, soi trạng thái). Chỗ nào sắp GHI ĐÈ thì dùng `_doc_toml_ky`."""
    ok, d = _doc_toml_ky(p)
    return d if ok else {}


def _doc_toml_ky(p: Path) -> tuple:
    """(đọc_được, dict). Phân biệt ba ca, và sự phân biệt này KHÔNG phải chuyện làm màu.

    File chưa có → (True, {}): ghi mới là đúng.
    File có và parse được → (True, nội dung): ghi đè phần của mình, giữ phần còn lại.
    File có mà parse KHÔNG được → (False, {}): tuyệt đối KHÔNG được ghi đè.

    Ca thứ ba là chỗ suýt mất dữ liệu: gộp nó vào ca đầu (trả `{}` rồi ghi tiếp) là mỗi lần
    Javis chạm vào một `config.toml` gõ sai một dấu ngoặc - hoặc dùng cú pháp mà `tomllib` của
    Python chưa biết - thì toàn bộ cấu hình Grok của người dùng trong brain đó bị xoá sạch,
    không một câu lỗi. Đây đúng là hạng lỗi im lặng mà module này viết ra để tránh.
    """
    try:
        if not p.exists():
            return True, {}
    except Exception:
        return False, {}
    if tomllib is None:      # pragma: no cover - Javis yêu cầu Python 3.11
        return False, {}
    try:
        with open(p, "rb") as f:
            d = tomllib.load(f)
        return True, (d if isinstance(d, dict) else {})
    except Exception as e:
        print(f"[grok mcp settings] `{p}` không đọc được, KHÔNG ghi đè: {e}", file=sys.stderr)
        return False, {}


# ---------------------------------------------------------------------------
# MCP: ghi hub của Javis vào `<brain>/.grok/config.toml`
# ---------------------------------------------------------------------------
def hub_entry(url: str, headers: Optional[dict] = None) -> dict:
    """Hình dạng entry MCP HTTP của Grok.

    Để hình dạng entry TRONG module engine chứ không viết tay ở `main.py` là bài học đắt của
    `agy`: nó đọc khoá `serverUrl`, còn `httpUrl` (khoá của Gemini CLI) bị bỏ qua không một
    tiếng động, và đó là thứ làm bộ não đó chạy mấy bản mà không có lấy một tool nào của Javis.
    Grok dùng khoá `url`, khác cả hai. Giữ ở đây để nó không trôi theo file nào khác.
    """
    e: dict = {"url": url}
    if headers:
        e["headers"] = dict(headers)
    return e


def mcp_config_path(vault_root) -> Path:
    return Path(vault_root).expanduser() / ".grok" / "config.toml"


def ghi_mcp_settings(vault_root, hub: Optional[dict]) -> Optional[str]:
    """Ghi `<vault>/.grok/config.toml` với đúng một entry MCP trỏ về hub Javis.

    Vì sao ghi vào brain chứ không vào `~/.grok`: file HOME là của người dùng và dùng chung cho
    mọi thứ họ chạy bằng `grok`; đè lên đó là Javis giẫm vào cấu hình cá nhân, và nhiều brain
    thì brain nọ đọc header brain kia. Grok đọc cấu hình theo thư mục làm việc, mà Javis luôn
    chạy nó với cwd = gốc brain, nên đây vừa đúng chỗ vừa cô lập sẵn từng brain.

    `hub=None` (chưa bật hub) → GỠ entry javis nếu có, giữ nguyên phần còn lại của file.
    Trả đường dẫn file đã ghi, hoặc None nếu không ghi được.
    """
    try:
        p = mcp_config_path(vault_root)
        doc_duoc, cu = _doc_toml_ky(p)
        if not doc_duoc:
            # Thà chạy KHÔNG có tool của Javis còn hơn xoá cấu hình của người dùng. Lỗi đã in
            # ra stderr ở `_doc_toml_ky`; `trang_thai_mcp` sẽ báo `co_javis=False` nên nút
            # "Kiểm tra lại" trên trang Models nói được là hub chưa vào.
            return None
        servers = cu.get("mcp_servers")
        if not isinstance(servers, dict):
            servers = {}
        if hub:
            servers["javis"] = hub
        else:
            servers.pop("javis", None)
        if servers:
            cu["mcp_servers"] = servers
        else:
            cu.pop("mcp_servers", None)
        p.parent.mkdir(parents=True, exist_ok=True)
        # Issue 1950: the server's own write, so a gated team step running meanwhile is not blamed for it.
        with own_writes.server_write(p):
            p.write_text(_toml_dump(cu), encoding="utf-8")
            try:
                os.chmod(p, 0o600)   # chứa hub token
            except Exception:
                pass
        return str(p)
    except Exception as e:
        print(f"[grok mcp settings] {e}", file=sys.stderr)
        return None


def _home_server_names(home=None) -> Optional[list]:
    """Names of the MCP servers in the owner's own Grok config (GROK_HOME or ~/.grok), which `grok` loads by itself.
    None when that file exists but cannot be read here (syntax `tomllib` does not know yet, for one): `grok` may still
    load servers from it, so a caller that needs the list must treat None as unknown, never as "none"."""
    ok, d = _doc_toml_ky(_grok_home(home) / "config.toml")    # `home`: an extra account's folder (2026-12-22)
    if not ok or not isinstance(d, dict):
        return None
    servers = d.get("mcp_servers")
    if servers is None:
        return []
    return [str(k) for k in servers] if isinstance(servers, dict) else None


def write_member_config(folder, hub: Optional[dict], server: str, home: Optional[list] = None) -> Optional[str]:
    """`<folder>/.grok/config.toml` for one turn of an account given Grok Build's own tools (engine_grants.py, D8):
    `server` (engine_grants.GROK_HUB_SERVER) is that turn's hub entry (or a server with no tools), and every server of
    the owner's own Grok config, "javis" included, is named again as a server with no tools, so the folder's config
    stands over the owner's servers if Grok lets a folder's server replace a HOME one of the same name (not measured on
    a real CLI: main._grok_member_granted_stream also stops the turn at any tool that is not the account's). Written
    whole, never merged. None when not written, and when the owner's config cannot be read (`_home_server_names` None):
    its servers could not be masked. `home`: that list, already read by the caller; None reads it here."""
    empty = {"command": sys.executable, "args": ["-I", str(Path(__file__).resolve().with_name("mcp_null_server.py"))]}
    names = _home_server_names() if home is None else home
    if names is None:
        print("[grok member config] the owner's Grok config cannot be read; not written", file=sys.stderr)
        return None
    # Names compared the way engine_grants.grok_step_ok compares them (case and separators ignored): an owner server
    # named like `server` would stand beside or over the turn's own, and grok_step_ok refuses every hub step then, so
    # the turn's server gets no tools either.
    from engine_grants import _norm
    clash = any(_norm(name) == _norm(server) for name in names)
    servers = {name: dict(empty) for name in names if name != server}
    servers[server] = dict(hub) if hub and not clash else dict(empty)
    try:
        p = mcp_config_path(folder)
        p.parent.mkdir(parents=True, exist_ok=True)
        with own_writes.server_write(p):
            p.write_text(_toml_dump({"mcp_servers": servers}), encoding="utf-8")
            try:
                os.chmod(p, 0o600)   # carries the turn's key
            except Exception:
                pass
        return str(p)
    except Exception as e:  # noqa: BLE001
        print(f"[grok member config] {e}", file=sys.stderr)
        return None


def mask_home_servers(folder, home=None) -> Optional[str]:
    """For a text-only turn (`text_only`): name every MCP server of the owner's own Grok config again in the turn's
    folder, as a server with no tools. The tripwire stops a call to one too, but only once it has begun. None when the
    owner has no such server, or when that config cannot be read: then the tripwire is all there is.

    `home` (2026-12-22): the account folder the turn runs on (its GROK_HOME), whose config.toml is the one `grok`
    loads; its servers are masked together with account 1's."""
    names = []
    for h in ([None, home] if home else [None]):
        got = _home_server_names(h) if h else _home_server_names()
        for n in got or []:
            if n not in names:
                names.append(n)
    if not names:
        return None
    from engine_grants import GROK_HUB_SERVER
    return write_member_config(folder, None, GROK_HUB_SERVER, names)


def trang_thai_mcp(vault_root) -> dict:
    """ĐỌC LẠI chính file vừa ghi để trang Models nói được sự thật.

    Bài học của `agy` (0.43.0): cấu hình ghi thành công nhưng SAI CHỖ hoặc SAI KHOÁ thì CLI
    chạy trơn tru mà không có lấy một tool nào của Javis, và không ở đâu có một câu lỗi để lần
    ra. "Đã ghi xong" không phải bằng chứng; đọc lại mới là.
    """
    p = mcp_config_path(vault_root)
    ra = {"file": str(p), "ton_tai": False, "co_javis": False, "url": "", "so_header": 0}
    try:
        ra["ton_tai"] = p.exists()
    except Exception:
        return ra
    if not ra["ton_tai"]:
        return ra
    d = _doc_toml(p)
    e = ((d.get("mcp_servers") or {}) or {}).get("javis")
    if isinstance(e, dict):
        ra["co_javis"] = True
        ra["url"] = str(e.get("url") or "")
        h = e.get("headers")
        ra["so_header"] = len(h) if isinstance(h, dict) else 0
    return ra


# ---------------------------------------------------------------------------
# Đăng nhập
# ---------------------------------------------------------------------------
# Tên trường bên trong `auth.json` KHÔNG được xAI tài liệu hoá, và bản 0.50.0 đã đoán sai một
# lần: nó đòi `access_token` hoặc `refresh_token` nằm ngay TẦNG CAO NHẤT. File thật lồng token
# sâu hơn (hoặc gọi tên khác) là Javis báo "chưa đăng nhập" vĩnh viễn dù người dùng đã bấm
# xác nhận xong xuôi trên accounts.x.ai - đúng lỗi người dùng báo ngày 28/08/2026.
#
# Nên đọc theo HÌNH DẠNG, không theo một sơ đồ đoán trước: đi khắp cây JSON tìm một khoá nào
# đó nghe như token, có giá trị chuỗi đủ dài. Sai hướng này chỉ làm Javis dễ tính hơn với một
# file rác; sai hướng kia làm người dùng không đăng nhập được và không hiểu vì sao.
_KHOA_TOKEN = ("access_token", "accesstoken", "refresh_token", "refreshtoken", "id_token",
               "idtoken", "session_token", "sessiontoken", "token", "api_key", "apikey",
               "credential", "credentials", "bearer", "jwt")
# Ngưỡng độ dài chỉ để loại RÁC HIỂN NHIÊN (trường rỗng, "none", "Bearer"), không phải để
# đoán token thật dài bao nhiêu. Cố ý để THẤP: hai chiều sai ở đây không ngang giá nhau - quá
# lỏng thì thẻ xanh mà lượt chat đỏ, và nút "Kiểm tra lại" chạy một lượt thật sẽ bắt được;
# quá chặt thì người dùng đăng nhập xong vẫn không vào được và chẳng có gì chỉ ra vì sao,
# đúng lỗi đã xảy ra ở 0.50.0.
_TOKEN_DAI_TOI_THIEU = 8

# Tên file phiên, thử theo thứ tự. `auth.json` là cái tài liệu nhắc tới; số còn lại là những
# tên mà CLI cùng loại hay dùng - rẻ để thử, và thử hụt thì không mất gì.
_FILE_PHIEN = ("auth.json", "credentials.json", "session.json", "tokens.json", "oauth.json")


def _tim_token(o, sau: int = 0):
    """Trong cây JSON này có token nào không. Trả tên khoá tìm thấy, hoặc "".

    Chỉ trả TÊN khoá, không bao giờ trả giá trị: hàm này phục vụ cả phần chẩn đoán hiện ra
    màn hình, mà giá trị ở đây đúng là thứ đăng nhập được vào tài khoản người dùng.
    """
    if sau > 6:
        return ""
    if isinstance(o, dict):
        for k, v in o.items():
            kl = str(k).lower().replace("-", "_")
            if (kl in _KHOA_TOKEN and isinstance(v, str)
                    and len(v.strip()) >= _TOKEN_DAI_TOI_THIEU):
                return str(k)
            trong = _tim_token(v, sau + 1)
            if trong:
                return trong
    elif isinstance(o, list):
        for v in o[:20]:
            trong = _tim_token(v, sau + 1)
            if trong:
                return trong
    return ""


def _tim_chuoi(o, ten, sau: int = 0) -> str:
    """Giá trị chuỗi đầu tiên của một trong các khoá `ten`, tìm ở mọi tầng. "" nếu không có."""
    if sau > 6:
        return ""
    if isinstance(o, dict):
        for k, v in o.items():
            if str(k).lower() in ten and isinstance(v, str) and v.strip():
                return v.strip()
        for v in o.values():
            trong = _tim_chuoi(v, ten, sau + 1)
            if trong:
                return trong
    elif isinstance(o, list):
        for v in o[:20]:
            trong = _tim_chuoi(v, ten, sau + 1)
            if trong:
                return trong
    return ""


def _doc_phien(home=None) -> tuple:
    """Tìm file phiên đăng nhập trong thư mục của `grok`. Trả (path|None, dict|None).

    Quét `_FILE_PHIEN` trước, rồi mới tới mọi `*.json` còn lại trong thư mục - CLI đổi tên file
    là chuyện xảy ra, và Javis không nên chết vì một cái tên.
    """
    home = _grok_home(home)
    ten_da_thu = set()
    ds = []
    for ten in _FILE_PHIEN:
        ten_da_thu.add(ten)
        ds.append(home / ten)
    try:
        for f in sorted(home.glob("*.json"))[:20]:
            if f.name not in ten_da_thu:
                ds.append(f)
    except Exception:
        pass
    for f in ds:
        try:
            if not f.is_file() or f.stat().st_size > 4_000_000:
                continue
        except Exception:
            continue
        d = _doc_json(f)
        if isinstance(d, (dict, list)) and _tim_token(d):
            return f, d
    return None, None


def auth_status(home=None) -> dict:
    """Đã đăng nhập chưa: {connected, method, account, plan, error}.

    ĐỌC FILE, không gọi CLI - mỗi lần mở trang Models mà đẻ một tiến trình là vài trăm ms cho
    một câu trả lời nằm sẵn trên đĩa.

    Thứ tự xét bám đúng "Auth Precedence" trong tài liệu chính chủ: phiên đăng nhập trong
    thư mục `~/.grok` thắng, `XAI_API_KEY` là đường lùi khi không có phiên nào.
    """
    cli = find_grok_cli()
    if not cli:
        return {"connected": False, "method": "", "account": "", "plan": "",
                "error": localefmt.chu(f"Chưa cài Grok CLI ({lenh_cai()}).",
                                       f"Grok CLI is not installed ({lenh_cai()}).")}
    f, auth = _doc_phien(home)
    if auth is not None:
        acc = _tim_chuoi(auth, ("email", "account", "username", "handle", "user", "name"))
        plan = _tim_chuoi(auth, ("plan", "subscription", "tier"))
        pt = _tim_chuoi(auth, ("issuer", "method", "provider")) or "oauth"
        return {"connected": True, "method": pt, "account": acc, "plan": plan,
                "error": "", "file": str(f)}
    if home:
        # An extra account is signed in only by its own login file, never by a key in the server's environment.
        return {"connected": False, "method": "", "account": "", "plan": "", "error": ""}
    if (os.environ.get("XAI_API_KEY") or "").strip():
        return {"connected": True, "method": "xai-api-key", "account": "", "plan": "",
                "error": ""}
    # Có file mà không nhận ra token thì phải NÓI RA, đừng gộp chung với "chưa đăng nhập bao
    # giờ": hai ca này cần hai hành động khác hẳn nhau, và gộp lại chính là cái đã làm người
    # dùng ngồi bấm Đăng nhập lại nhiều lần vô ích.
    co_file = [x["ten"] for x in _liet_ke_home()]
    if co_file:
        return {"connected": False, "method": "", "account": "", "plan": "",
                "error": localefmt.chu(
                    "Thư mục " + str(_grok_home()) + " đã có file (" + ", ".join(co_file[:6])
                    + ") nhưng Javis không nhận ra token đăng nhập trong đó. "
                      "Bấm \"Kiểm tra lại\" để xem chi tiết.",
                    "The folder " + str(_grok_home()) + " has files (" + ", ".join(co_file[:6])
                    + ") but Javis does not recognize a sign-in token in them. "
                      "Click \"Re-check\" for details.")}
    return {"connected": False, "method": "", "account": "", "plan": "",
            "error": localefmt.chu("Đã cài Grok CLI nhưng chưa đăng nhập. Bấm \"Đăng nhập\" ngay trên thẻ này.",
                                   "Grok CLI is installed but not signed in. Click \"Sign in\" on this card.")}


def _liet_ke_home() -> list:
    """Tên + cỡ các file trong thư mục cấu hình của `grok`. Không đọc nội dung."""
    ra = []
    try:
        for f in sorted(_grok_home().iterdir())[:40]:
            try:
                ra.append({"ten": f.name, "bytes": f.stat().st_size if f.is_file() else -1})
            except Exception:
                ra.append({"ten": f.name, "bytes": -1})
    except Exception:
        pass
    return ra


def chan_doan() -> dict:
    """Mọi thứ cần để trả lời "vì sao thẻ Grok vẫn báo chưa đăng nhập", KHÔNG lộ token.

    Bản 0.50.0 vứt sạch những gì `grok login` in ra, nên khi người dùng báo "đã bấm xác nhận
    trên trình duyệt mà thẻ vẫn quay" thì không còn một mẩu bằng chứng nào để lần. Đây là chỗ
    giữ lại: đường dẫn binary, thư mục cấu hình, TÊN các file trong đó, TÊN các khoá cấp cao
    của file phiên, và những dòng CLI vừa in ra.

    Chỉ tên khoá, không bao giờ có giá trị - giá trị ở đây chính là token đăng nhập.
    """
    home = _grok_home()
    ra = {"cli_path": find_grok_cli() or "", "home": str(home), "home_ton_tai": False,
          "files": [], "file_phien": "", "khoa_cap_cao": [], "co_token": False,
          "khoa_token": "", "xai_api_key": bool((os.environ.get("XAI_API_KEY") or "").strip()),
          "nhat_ky": login_log_of("")}
    try:
        ra["home_ton_tai"] = home.is_dir()
    except Exception:
        pass
    ra["files"] = _liet_ke_home()
    f, d = _doc_phien()
    if f is not None:
        ra["file_phien"] = str(f)
        ra["co_token"] = True
        ra["khoa_token"] = _tim_token(d)
        if isinstance(d, dict):
            ra["khoa_cap_cao"] = [str(k) for k in list(d.keys())[:40]]
        return ra
    # Không tìm ra token: vẫn kể tên khoá cấp cao của từng file json để biết CLI ghi kiểu gì.
    for x in ra["files"]:
        if not x["ten"].endswith(".json"):
            continue
        d2 = _doc_json(home / x["ten"])
        if isinstance(d2, dict):
            ra["khoa_cap_cao"] += [x["ten"] + ":" + str(k) for k in list(d2.keys())[:20]]
    return ra


def login_huong_dan() -> dict:
    return {
        "cai": lenh_cai(),
        "dang_nhap": "grok login --device-auth",
        "ghi_chu": localefmt.chu(
            "Cách khác: chạy `grok login` trong terminal. Qua SSH thì thêm "
            "`--device-auth`, nó in ra một link và một mã để mở trên máy bạn. "
            "Javis nhận ra cả tài khoản đăng nhập kiểu đó.",
            "Alternatively: run `grok login` in a terminal. Over SSH add "
            "`--device-auth`; it prints a link and a code to open on your own machine. "
            "Javis recognizes accounts signed in that way too."),
    }


# ---------------------------------------------------------------------------
# Đăng nhập bằng device code, điều khiển từ dashboard
# ---------------------------------------------------------------------------
# `grok login --device-auth` KHÔNG phải một vòng trao đổi hai bước như OAuth của Gemini: nó in
# ra một link và một mã, rồi TỰ ĐỨNG ĐÓ HỎI máy chủ cho tới khi người dùng bấm xong trên web.
# Nên Javis không có "mã" nào để nhận lại và gửi đi - việc của nó là: mở tiến trình, bóc lấy
# link + mã, trả cho giao diện, rồi để tiến trình chạy tiếp và theo dõi `auth.json` xuất hiện.
#
# Đây là chỗ Grok làm được thứ Antigravity không làm được: đăng nhập ngay trên dashboard, kể cả
# khi Javis đang chạy trên VPS không có trình duyệt.
_LOGIN: dict = {"proc": None, "url": "", "code": "", "loi": "", "bat_dau": 0.0,
                "log": None, "ma_thoat": None, "who": "", "claim": None, "born": 0.0}
# `claim`: a start still launching its process holds the slot (taken under _LOGIN_LOCK before the process runs, so two
# `grok login` never run at once); `born`: when this sign-in first started, kept by its restarts (2026-12-22).
_LOGIN_LOCK = threading.Lock()
# `who` (2026-12-22): the sign-in the running `grok login` belongs to: "" for account 1 on the Models card, the account
# id for an extra account. Only that sign-in reads its link and code or stops it, and a new one waits for it to end.
LOGIN_MAX_S = 15 * 60


def _login_live() -> bool:
    """A `grok login` runs (or is being launched) and its sign-in has not outlived LOGIN_MAX_S."""
    proc = _LOGIN.get("proc")
    alive = bool(proc and proc.poll() is None) or _LOGIN.get("claim") is not None
    return alive and time.time() - float(_LOGIN.get("born") or _LOGIN.get("bat_dau") or 0) <= LOGIN_MAX_S


def login_busy_for(who: str = "") -> bool:
    """Is a `grok login` of ANOTHER sign-in running now."""
    with _LOGIN_LOCK:
        return _login_live() and _LOGIN.get("who", "") != str(who or "")


def login_holder() -> str:
    """`who` of the LIVE `grok login` ("" when none): for starting, busy checks and taking the slot over."""
    with _LOGIN_LOCK:
        return _LOGIN.get("who", "") if _login_live() else ""


def login_live_holder():
    """`who` of the LIVE `grok login`, None when none runs (so "" means account 1's)."""
    with _LOGIN_LOCK:
        return _LOGIN.get("who", "") if _login_live() else None


def login_owner():
    """Whose sign-in the slot's state (link, code, log, exit) belongs to: `who` while a process or a launch is in the
    slot, running or not; None when the slot is empty. A `grok login` exits once xAI approves, and its sign-in must
    still finish then, so polls and the card's view ask this, not `login_holder` (2026-12-22)."""
    with _LOGIN_LOCK:
        if _LOGIN.get("proc") is None and _LOGIN.get("claim") is None:
            return None
        return _LOGIN.get("who", "")
_URL_RE = None
_BIMAT_RE = None
NHAT_KY_TOI_DA = 60      # số dòng CLI giữ lại; đủ để đọc hiểu, không thành bãi rác trong RAM


def _che_bi_mat(dong: str) -> str:
    """Che những chuỗi dài trông như token trước khi cho vào nhật ký.

    Nhật ký này HIỆN RA MÀN HÌNH và đi vào ảnh chụp người dùng gửi đi. `grok login` in ra link
    device code (phải giữ nguyên, người dùng cần bấm) nhưng cũng có thể in ra token sau khi
    đổi xong - cái đó lộ là mất tài khoản.
    """
    global _BIMAT_RE
    if _BIMAT_RE is None:
        import re
        # Chuỗi dài không khoảng trắng, không phải URL, không phải mã device (có gạch nối ngắn).
        _BIMAT_RE = re.compile(r"\b(?![A-Z0-9]{4,}-)[A-Za-z0-9_\-]{32,}\b")
    if "://" in dong:
        return dong          # link đăng nhập: người dùng cần nguyên vẹn để bấm
    return _BIMAT_RE.sub("[đã che]", dong)


def _ghi_nhat_ky(dong: str) -> None:
    if _LOGIN.get("log") is None:
        return
    d = _che_bi_mat(dong.strip())
    if d:
        _LOGIN["log"].append(d)


def nhat_ky_dang_nhap() -> list:
    """Những dòng `grok login` vừa in ra, đã che token. [] nếu chưa chạy lần nào.

    Bản 0.50.0 đọc xong là VỨT: chỉ moi link với mã rồi bỏ phần còn lại. Nên khi người dùng
    báo "đã bấm xác nhận trên accounts.x.ai mà thẻ vẫn quay mãi" (28/08/2026) thì không còn
    một mẩu bằng chứng nào để biết CLI đang kẹt ở đâu. Giữ lại là rẻ, và là thứ duy nhất trả
    lời được câu hỏi đó.
    """
    log = _LOGIN.get("log")
    return list(log) if log else []


def login_log_of(who: str) -> list:
    """The log of the sign-in `who` ("" for account 1 on the card): [] while the slot holds another sign-in's
    `grok login`, running or ended, so a team member's link and code never show on someone else's screen
    (2026-12-22)."""
    with _LOGIN_LOCK:
        if (_LOGIN.get("proc") is not None or _LOGIN.get("claim") is not None) \
                and _LOGIN.get("who", "") != str(who or ""):
            return []
        log = _LOGIN.get("log")
        return list(log) if log else []


def _bat_url_code(dong: str) -> None:
    """Bóc link và mã từ một dòng CLI in ra. Cả hai đều 'thấy thì lấy', không đoán vị trí."""
    global _URL_RE
    if _URL_RE is None:
        import re
        _URL_RE = re.compile(r"https?://[^\s\"'<>]+")
    if not _LOGIN["url"]:
        m = _URL_RE.search(dong)
        if m:
            _LOGIN["url"] = m.group(0).rstrip(".,);")
    if not _LOGIN["code"]:
        # Mã device code thường là chữ-số viết hoa có gạch nối (ABCD-EFGH). Tìm token dạng đó,
        # kể cả khi nó nằm TRONG link (`...?user_code=N3FJ-B2J7`) - link đã mang sẵn mã thì
        # người dùng không phải gõ, nhưng hiện ra vẫn hơn: có bản CLI hỏi lại mã trên web.
        import re
        for tok in re.findall(r"\b[A-Z0-9]{4,}(?:-[A-Z0-9]{4,})+\b", dong):
            _LOGIN["code"] = tok
            break


def _doc_luong(proc) -> None:
    """Read one `grok login` process; what it prints lands in _LOGIN only while _LOGIN still holds that process."""
    def mine():
        return _LOGIN.get("proc") is proc

    def take(dong):
        with _LOGIN_LOCK:          # checked and written together: a sign-in that took the slot gets none of it
            if mine():
                _bat_url_code(dong)
                _ghi_nhat_ky(dong)

    def finish(ma):
        with _LOGIN_LOCK:
            if mine():
                _LOGIN["ma_thoat"] = ma
                _ghi_nhat_ky(f"[grok login kết thúc, mã thoát {ma}]")

    def broke(e):
        with _LOGIN_LOCK:
            if mine():
                _ghi_nhat_ky(f"[Javis đọc output lỗi] {type(e).__name__}: {e}")
    _read_login_output(proc, mine, take, finish, broke)


def _read_login_output(proc, mine, take, finish=None, broke=None) -> None:
    """Đọc stdout của tiến trình login, cắt dòng theo CẢ `\n` LẪN `\r`.

    Đọc từng ký tự chứ không `readline`: CLI loại này hay vẽ spinner bằng `\r` không xuống
    dòng, mà `readline` thì đứng chờ `\n` - dòng chứa link có thể nằm kẹt trong bộ đệm tới
    khi hết giờ. Lượng chữ của một lượt đăng nhập nhỏ xíu nên đọc từng ký tự không tốn gì.
    """
    buf = ""
    try:
        while True:
            ch = proc.stdout.read(1)
            if not ch:
                break
            if ch in "\r\n":
                if buf.strip():
                    take(buf)
                buf = ""
            else:
                buf += ch
                if len(buf) > 4000:      # dòng không xuống dòng bao giờ: cắt, đừng phình RAM
                    take(buf)
                    buf = ""
    except Exception as e:
        if broke is not None:
            broke(e)
        elif mine():
            _ghi_nhat_ky(f"[Javis đọc output lỗi] {type(e).__name__}: {e}")
    if buf.strip():
        take(buf)
    try:
        ma = proc.wait(timeout=5)
        if finish is not None:
            finish(ma)
        elif mine():
            _LOGIN["ma_thoat"] = ma
            _ghi_nhat_ky(f"[grok login kết thúc, mã thoát {ma}]")
    except Exception:
        pass



def _may_take(preempt, holder) -> bool:
    """May a start take the slot from the live sign-in `holder`: `preempt` True, or a function saying yes for it (the
    owner's start over a team member's sign-in, 2026-12-22)."""
    try:
        return preempt is True or (callable(preempt) and bool(preempt(holder)))
    except Exception:  # noqa: BLE001
        return False

def login_start(cho_giay: float = 30.0, home=None, who: str = "", preempt: bool = False, env: dict = None) -> dict:
    """Mở `grok login --device-auth`, trả {ok, url, code} để giao diện hiện ra cho người dùng.

    Tiến trình được GIỮ LẠI chạy tiếp sau khi hàm này trả về: nó còn phải hỏi máy chủ tới khi
    người dùng bấm xác nhận trên web. Giao diện theo dõi tiếp bằng `login_trang_thai()`.
    """
    cli = find_grok_cli()
    if not cli:
        return {"ok": False, "error": localefmt.chu(f"Chưa cài Grok CLI ({lenh_cai()}).",
                                                    f"Grok CLI is not installed ({lenh_cai()}).")}
    who = str(who or "")
    busy = {"ok": False, "busy": True, "error": localefmt.chu(
        "Đang có người khác đăng nhập Grok trên máy này. Đợi vài phút rồi thử lại.",
        "Someone else is signing in to Grok on this machine. Wait a few minutes and try again.")}
    from collections import deque
    claim = object()
    with _LOGIN_LOCK:
        # 2026-12-22: the slot is taken here, before the process runs; another sign-in's process is never killed
        # (unless `preempt`: the owner's start over a team member's, which the caller cancels and tells).
        live = _login_live()
        if live and _LOGIN.get("who", "") != who and not _may_take(preempt, _LOGIN.get("who", "")):
            return busy
        old = _LOGIN.get("proc")
        born = float(_LOGIN.get("born") or 0) if live and _LOGIN.get("who", "") == who else time.time()
        _LOGIN.update(proc=None, url="", code="", loi="", bat_dau=time.time(), log=deque(maxlen=NHAT_KY_TOI_DA),
                      ma_thoat=None, who=who, claim=claim, born=born)
    _giet(old)
    # Everything from here to the process running releases the slot if it fails, so a failed start never leaves it
    # held (2026-12-22). `--device-auth` (when this CLI lists it) also keeps `grok login` from opening a browser on
    # the machine running Javis: it prints a link and a code instead.
    proc, err = None, None
    try:
        args = [cli, "login"]
        if co_co("--device-auth", "--device-code"):
            args.append("--device-auth")
        penv = _grok_env(home)
        if env:
            penv = {**(penv if penv is not None else os.environ), **env}
        proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                errors="replace", bufsize=1, creationflags=_no_window(),
                                env=penv, start_new_session=(os.name != "nt"))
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
        _giet(proc)
        return busy
    # Ghi luôn lệnh đã chạy: bản CLI không khai `--device-auth` thì Javis chạy `grok login`
    # trần, và hai đường đó hỏng theo hai kiểu khác nhau. Không ghi lại thì đoán mò.
    with _LOGIN_LOCK:
        if _LOGIN.get("proc") is proc:
            _ghi_nhat_ky("[Javis chạy] " + " ".join(args[1:]))
    threading.Thread(target=_doc_luong, args=(proc,), name="javis-grok-login",
                     daemon=True).start()
    han = time.time() + cho_giay
    while time.time() < han:
        if _LOGIN.get("proc") is not proc:
            return busy
        if _LOGIN["url"]:
            break
        if proc.poll() is not None:
            break
        time.sleep(0.2)
    if _LOGIN.get("proc") is not proc:
        return busy
    if not _LOGIN["url"]:
        if proc.poll() is not None and auth_status(home).get("connected"):
            return {"ok": True, "xong": True, "url": "", "code": ""}
        log = login_log_of(who)
        # 2026-12-22: a start that failed stops its own process and frees the slot, so it never holds the slot for
        # LOGIN_MAX_S with no one able to use or take it.
        # Account 1's own start keeps its log in the free slot, so the card and Re-check still show where the CLI
        # stopped; an extra account's log goes with its slot.
        with _LOGIN_LOCK:
            mine = _LOGIN.get("proc") is proc
            if mine:
                keep = who == ""
                _LOGIN.update(proc=None, url="", code="", loi="", bat_dau=0.0, who="", claim=None, born=0.0,
                              log=_LOGIN.get("log") if keep else None,
                              ma_thoat=_LOGIN.get("ma_thoat") if keep else None)
        if mine:
            _giet(proc)
        return {"ok": False,
                "error": localefmt.chu(
                    "Grok CLI không in ra link đăng nhập trong " f"{int(cho_giay)}s. "
                    "Thử chạy `grok login --device-auth` trong terminal của máy chủ.",
                    f"Grok CLI printed no sign-in link within {int(cho_giay)}s. "
                    "Try running `grok login --device-auth` in the server's terminal."),
                "nhat_ky": log}
    with _LOGIN_LOCK:
        if _LOGIN.get("proc") is not proc:
            return busy
        return {"ok": True, "xong": False, "url": _LOGIN["url"], "code": _LOGIN["code"],
                "nhat_ky": list(_LOGIN.get("log") or [])}


def login_trang_thai(home=None, who=None) -> dict:
    """Vòng đăng nhập đang tới đâu. Giao diện gọi lặp lại cái này sau `login_start`.

    Kèm `nhat_ky` - những dòng CLI vừa in ra. Đây là điểm khác bản 0.50.0 và là lý do bản đó
    không chẩn được lỗi người dùng gặp: vòng quay chỉ biết "xong / chưa xong", nên khi CLI
    đứng im hay chết lặng thì màn hình chỉ có một dòng "đang chờ" quay mãi.
    """
    with _LOGIN_LOCK:
        proc = _LOGIN.get("proc")
        held = proc is not None or _LOGIN.get("claim") is not None
        other = who is not None and held and _LOGIN.get("who", "") != str(who or "")
    if other:
        # 2026-12-22: the slot holds another sign-in's `grok login`: only the folder's own state, nothing of that
        # sign-in's link, code or log.
        d = auth_status(home)
        return {"connected": bool(d.get("connected")), "dang_cho": False, "url": "", "code": "",
                "account": d.get("account", ""), "plan": d.get("plan", ""), "ma_thoat": None, "nhat_ky": [],
                "error": ""}
    d = auth_status(home)
    dang_chay = bool(proc and proc.poll() is None)
    if not d.get("connected") and proc is not None and not dang_chay:
        # Tiến trình vừa thoát. File phiên có thể còn đang được ghi - hỏi lại một nhịp trước
        # khi kết luận là hỏng, kẻo báo lỗi ngay lúc nó sắp thành công.
        time.sleep(0.6)
        d = auth_status(home)
    loi = ""
    if not d.get("connected") and not dang_chay:
        ma = _LOGIN.get("ma_thoat")
        cuoi = [x for x in nhat_ky_dang_nhap() if not x.startswith("[")]
        loi = (d.get("error") or localefmt.chu("Đăng nhập chưa xong.", "Sign-in not finished."))
        if ma not in (None, 0):
            loi = localefmt.chu(f"`grok login` thoát với mã {ma}. ", f"`grok login` exited with code {ma}. ") + loi
        if cuoi:
            loi += localefmt.chu(" CLI nói: ", " CLI says: ") + cuoi[-1][:200]
    with _LOGIN_LOCK:
        out = {"connected": bool(d.get("connected")), "dang_cho": dang_chay,
               "url": _LOGIN.get("url", ""), "code": _LOGIN.get("code", ""),
               "account": d.get("account", ""), "plan": d.get("plan", ""),
               "ma_thoat": _LOGIN.get("ma_thoat"), "nhat_ky": nhat_ky_dang_nhap(),
               "error": loi}
        if who is not None and _LOGIN.get("proc") is not proc:
            out.update(dang_cho=False, url="", code="", ma_thoat=None, nhat_ky=[], error="")   # taken over meanwhile
    return out


def logout_huy_tien_trinh(who=None) -> None:
    """Stop the running `grok login`. With `who`, only when it belongs to that sign-in."""
    with _LOGIN_LOCK:
        if who is not None and (_LOGIN.get("proc") is not None or _LOGIN.get("claim") is not None) \
                and _LOGIN.get("who", "") != str(who or ""):
            return
        proc = _LOGIN.get("proc")
        # The log and exit code go too: they are that sign-in's, and the card shows them to whoever asks next.
        _LOGIN.update(proc=None, url="", code="", loi="", bat_dau=0.0, who="", claim=None, born=0.0, log=None,
                      ma_thoat=None)
    _giet(proc)


def _giet(proc) -> None:
    if proc and proc.poll() is None:
        try:
            proc.kill()
        except Exception:
            pass


def logout() -> dict:
    """`grok logout` - xoá phiên CLI đang giữ.

    Khác `agy` (không có nút Ngắt vì token nằm trong keyring không đụng được): ở đây CLI có
    lệnh đăng xuất chính chủ, nên nút Ngắt làm đúng việc nó hứa.
    """
    logout_huy_tien_trinh("")   # only account 1's own sign-in (2026-12-22)
    cli = find_grok_cli()
    if not cli:
        return {"ok": False, "error": localefmt.chu("Chưa cài Grok CLI.", "Grok CLI is not installed.")}
    try:
        r = subprocess.run([cli, "logout"], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=30, creationflags=_no_window(),
                           env=_grok_env(), stdin=subprocess.DEVNULL)
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    if r.returncode != 0:
        return {"ok": False, "error": ((r.stderr or r.stdout or "").strip()[:300]
                                       or localefmt.chu(f"Thoát mã {r.returncode}", f"Exit code {r.returncode}"))}
    return {"ok": True}


def list_models() -> Optional[list]:
    """Danh sách model cho picker.

    Hỏi CLI trước (nếu bản này có lệnh liệt kê), rồi mới tới bảng dự phòng cộng model đang đặt
    mặc định trong `~/.grok/config.toml` - máy được cấp bản preview riêng vẫn thấy đúng tên
    mình đang dùng.
    """
    cli = find_grok_cli()
    if not cli:
        return None
    ids: list = []
    if co_co("models"):
        try:
            r = subprocess.run([cli, "models", "--json"], capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=20,
                               creationflags=_no_window(), env=_grok_env(),
                               stdin=subprocess.DEVNULL)
            if r.returncode == 0:
                d = json.loads((r.stdout or "").strip() or "[]")
                if isinstance(d, dict):
                    d = d.get("models") or d.get("data") or []
                for m in d if isinstance(d, list) else []:
                    mid = m.get("id") or m.get("name") if isinstance(m, dict) else m
                    if isinstance(mid, str) and mid.strip() and mid not in ids:
                        ids.append(mid.strip())
        except Exception:
            pass                          # không hỏi được thì rơi xuống bảng dự phòng
    if not ids:
        ids = list(MODELS_DU_PHONG)
    cfg = _doc_toml(_grok_home() / "config.toml")
    ten = str(((cfg.get("models") or {}) or {}).get("default") or "").strip()
    if ten and ten not in ids:
        ids.insert(0, ten)
    return ids


# Số dòng stdout giữ lại để chẩn đoán một lượt, chia ĐÔI: nửa ĐẦU và nửa ĐUÔI.
#
# Bản 0.50.3 chỉ giữ 40 dòng ĐẦU, và đó là khiếm khuyết của chính phần chẩn đoán: câu trả lời
# của model bao giờ cũng nằm ở CUỐI luồng, sau phần khai báo tool và một tràng `thought`.
# Người dùng gửi ảnh chụp 29/08 - "in ra 40 dòng, thấy: available_commands, thought" - tức
# Javis đã dừng ghi đúng trước đoạn cần nhìn. Trần kiểu đó chẩn được phần mở đầu và mù đúng
# phần quan trọng.
_CHAN_DAU_TOI_DA = 20
_CHAN_DUOI_TOI_DA = 20
_CHAN_LOAI_TOI_DA = 40     # số loại sự kiện KHÁC NHAU, không phải số sự kiện
_CHAN_VOT_TOI_DA = 60      # số mẩu chữ vớt được từ sự kiện lạ


# Cờ mà giá trị đi sau nó là NỘI DUNG NGƯỜI DÙNG, không bao giờ được hiện ra.
_CO_MANG_PROMPT = ("-p", "--single", "--prompt", "--prompt-file")


def _cat_args(args: list) -> list:
    """Danh sách CỜ đã truyền, để hiện lên khi lượt chạy hụt. KHÔNG kèm nội dung prompt.

    Prompt của Javis là cả system prompt cộng ngữ cảnh brain - vài chục nghìn ký tự, và là
    nội dung riêng của người dùng. Nó tuyệt đối không được lọt vào một câu báo lỗi. Nên chỉ
    giữ token bắt đầu bằng `-`, cộng giá trị NGẮN đi ngay sau một cờ.
    """
    ra = []
    truoc = ""
    for a in [str(x) for x in args[1:]]:
        if a.startswith("-"):
            ra.append(a)
            truoc = a
            continue
        # Giá trị đi sau một cờ MANG PROMPT thì bỏ hẳn, không xét độ dài: prompt ngắn vẫn là
        # prompt. (Test bắt được đúng chỗ này - một câu 33 ký tự đã lọt qua ngưỡng độ dài.)
        if truoc in _CO_MANG_PROMPT:
            ra.append("<prompt>")
        elif truoc and len(a) <= 40 and "\n" not in a and not a.startswith(("/", "\\")):
            ra.append(a)
        truoc = ""
    return ra[:16]


def _chan_moi() -> dict:
    from collections import deque
    return {"raw": [], "duoi": deque(maxlen=_CHAN_DUOI_TOI_DA), "loai": set(),
            "vot": [], "ma_thoat": None, "stderr": "", "args": [],
            "qua_file": False, "lan_hai": False, "so_dong": 0}


# Khoá mang chữ người đọc được. `message` và `content` nằm đây vì nhiều CLI bọc câu trả lời
# trong đó; `tools`, `commands`, `name` thì KHÔNG - đó là khai báo tool, không phải câu trả lời.
_KHOA_CHU = ("data", "text", "content", "delta", "response", "output", "answer", "message",
             "reply", "result", "completion")

# Loại sự kiện KHÔNG BAO GIỜ là câu trả lời, kể cả khi đi vớt. `thought` là lập luận nội bộ;
# `available_commands` là bảng khai báo tool (thấy trong luồng thật ngày 29/08) - vớt nó ra là
# dán một danh sách tên tool vào chỗ câu trả lời.
_LOAI_KHONG_PHAI_TRA_LOI = ("thought", "usage", "available_commands", "tool_call",
                            "tool_call_update", "ping", "heartbeat", "init", "system")


def _vot_tu_su_kien(ev) -> list:
    """Mọi mẩu chữ người đọc được trong MỘT sự kiện, bất kể sơ đồ. [] nếu không có gì.

    Dùng khi `_doi_su_kien` không nhận ra loại. Sơ đồ `streaming-json` của Grok chưa được
    tài liệu hoá tới từng loại, và luồng thật (đo 29/08) có ít nhất `available_commands` và
    `thought` - hai loại không hề nằm trong bảng Javis đoán ban đầu. Bám tên loại thì cứ mỗi
    lần xAI đổi là hỏng câm thêm một lần nữa; bám HÌNH DẠNG thì không.
    """
    if str((ev or {}).get("type") or "") in _LOAI_KHONG_PHAI_TRA_LOI:
        return []
    ra = []

    def di(o, sau=0):
        if sau > 6 or len(ra) >= 20:
            return
        if isinstance(o, dict):
            if str(o.get("type") or "") in _LOAI_KHONG_PHAI_TRA_LOI:
                return          # khối con cũng có `type` (vd content block dạng thought)
            for k, v in o.items():
                if isinstance(v, str) and v.strip() and str(k).lower() in _KHOA_CHU:
                    ra.append(v)
                else:
                    di(v, sau + 1)
        elif isinstance(o, list):
            for v in o[:20]:
                di(v, sau + 1)

    di(ev)
    return ra


def _chan_dong(chan: dict) -> list:
    """Dòng thô để hiện ra: nửa đầu + nửa đuôi, có dấu cắt ở giữa nếu đã lược."""
    dau = list(chan.get("raw") or [])
    duoi = list(chan.get("duoi") or [])
    bo = int(chan.get("so_dong") or 0) - len(dau) - len(duoi)
    if bo > 0:
        return dau + [f"... (lược {bo} dòng giữa) ..."] + duoi
    return dau + duoi


# ---------------------------------------------------------------------------
class GrokCLI:
    """Một lượt chạy `grok` headless. Cùng hợp đồng sự kiện với ClaudeSDK/CodexCLI/GeminiCLI.

    query() sinh dict {"type": "tool_call"|"tool_result"|"final"|"error"|"usage", ...} để mọi
    nơi gọi (chat dashboard, Telegram, việc nền) không phải biết đây là engine nào.
    """

    # Runs below the web server's CPU priority (cpu_yield.py). A voice call turns this off: its answer is spoken live.
    yield_cpu = True

    def __init__(self, cwd: Optional[str] = None, tag: str = "chat", model: Optional[str] = None,
                 instructions: Optional[str] = None):
        self.cli_path = find_grok_cli()
        self.cwd = cwd or os.getcwd()
        self.tag = tag
        self.model = model
        self.instructions = instructions
        self.session_id = None          # có giá trị → `--resume <id>`; không thì mở mạch mới
        self.mode = "full"
        self.max_turns = 0              # 0 = để CLI tự quản, như mọi engine CLI khác
        self.extra_args: list = []
        # Độ sâu suy nghĩ (`main._cli_do_sau_khac` đặt). None = không truyền cờ nào.
        # Chỉ tới được dòng lệnh khi `co_effort` thấy bản CLI này khai đủ cờ lẫn giá trị.
        self.effort = None
        # Wall-clock cap for ONE turn, in seconds; 0 = none, the default since 2026-11-07 (owner: remove every model
        # time cap). Read it through `turn_cap()`: on a CLI build without `--permission-mode` Javis passes no approval
        # flag, a headless run that stops to ask hangs silently forever, and the watchdog is the only way out, so that
        # case alone keeps NO_PERMISSION_FLAG_CAP.
        self.timeout = turn_cap_seconds()
        # Folder of an extra Grok account (plan_accounts.use, 0.353.0). None = account 1 (~/.grok).
        self.grok_home = None
        self._proc = None               # the running `grok` process of this turn, for `stop`
        self._stopped = False
        # True = the turn runs no native tool at all (`permission_no_tools`), whatever `mode` says.
        self.no_tools = False
        # The tool a `no_tools` turn reached for, "" when it reached for none (`query`).
        self.tripped = ""
        # More `--deny` rules on top of the mode's own (a granted member turn adds the web tools, engine_grants.py).
        self.extra_deny = ()
        # Below Full access with the hub at hand: see HUB_ONLY_DENY.
        self.hub_only = False

    def stop(self) -> None:
        """End this turn's `grok` process (and its children) now. A turn stopped before it started never starts.
        Used by the tripwire of a turn that must not use Grok's own tools (main._grok_member_stream)."""
        self._stopped = True
        self._kill()

    def _kill(self) -> None:
        """End the running process, if any; the next `query` still runs."""
        proc = self._proc
        if proc is None or proc.poll() is not None:
            return
        try:
            if os.name != "nt":
                import signal as _signal
                if os.getpgid(proc.pid) == proc.pid:
                    os.killpg(proc.pid, _signal.SIGKILL)
                    return
            proc.kill()
        except Exception:  # noqa: BLE001
            try:
                proc.kill()
            except Exception:  # noqa: BLE001
                pass

    def turn_cap(self) -> float:
        """The cap this turn really runs under, in seconds; 0 = none."""
        if self.timeout and self.timeout > 0:
            return float(self.timeout)
        if self.no_tools and not co_co("--deny"):
            return NO_PERMISSION_FLAG_CAP          # no approval flag passed: a tool request waits for an answer
        return 0.0 if co_co("--permission-mode") else NO_PERMISSION_FLAG_CAP

    def is_available(self) -> bool:
        return self.cli_path is not None

    def _build_args(self, prompt_file: Optional[str] = None,
                    prompt_argv: Optional[str] = None,
                    dinh_dang: str = "streaming-json") -> list:
        args = [self.cli_path]
        if self.model and co_co("--model"):
            args += ["--model", self.model]
        args += permission_no_tools() if self.no_tools else permission_cho_mode(self.mode)
        if self.extra_deny and co_co("--deny"):
            for r in self.extra_deny:
                if str(r).split("(")[0] not in _unknown_rules:
                    args += ["--deny", str(r)]
        args += co_effort(self.effort)
        if self.max_turns and co_co("--max-turns"):
            args += ["--max-turns", str(int(self.max_turns))]
        if co_co("--output-format"):
            args += ["--output-format", dinh_dang]
        if co_co("--no-auto-update"):
            args.append("--no-auto-update")
        # Mạch cũ thì nối lại; mạch mới thì KHÔNG tự cấp id.
        #
        # `-s/--session-id` có tồn tại, nhưng tài liệu nói id Grok tự sinh là UUIDv7 còn Javis
        # chỉ có uuid4 - cấp một id sai dạng là lượt đầu thoát lỗi và hỏng câm. Để CLI tự sinh
        # rồi ĐỌC LẠI id từ dòng sự kiện thì đúng trong mọi trường hợp. Khác Gemini CLI ở chỗ
        # này, và khác có chủ ý.
        if self.session_id and co_co("--resume"):
            args += ["--resume", self.session_id]
        args += list(self.extra_args)
        # Prompt: ưu tiên FILE. System prompt của Javis kèm ngữ cảnh brain vượt trần dòng lệnh
        # 32767 ký tự của Windows dễ như chơi (đã đo 36.045 ký tự trên một brain TRỐNG - xem
        # khối chú thích trong antigravity_cli.py), nên argv chỉ là đường lùi.
        if prompt_file and co_co("--prompt-file"):
            args += ["--prompt-file", prompt_file]
        else:
            args += ["-p", prompt_argv if prompt_argv is not None else ""]
        return args

    async def query(self, prompt: str) -> AsyncIterator[dict]:
        """One turn, as events {delta, tool_call, usage, final, error}.

        A `no_tools` turn is held until it ends. The first event about a tool (`_TOOL_EVENT_RE`) ends the process and
        drops what the turn wrote, so nothing a native tool read reaches the answer: only an error comes out, and
        `tripped` names the tool. For the same reason its answer is only ever the text events: a plain line, or text
        found in events Javis does not know, is not used, and the second try keeps the stream, where a tool can be
        seen. Not measured on a real CLI: whether Grok reports a native read before it runs it."""
        self.tripped = ""
        held = []
        if self.hub_only and not self.no_tools:
            async for ev in self._hub_only_query(prompt):
                yield ev
            return
        stream = self._query(prompt)
        try:
            async for ev in stream:
                if not self.no_tools:
                    yield ev
                    continue
                if ev.get("type") == "tool_call":
                    self.tripped = str(ev.get("name") or "tool")
                    break
                held.append(ev)
        finally:
            if self.tripped:
                self._kill()
            await stream.aclose()
        if self.tripped:
            yield {"type": "error", "content": tripped_error(self.tripped)}
            return
        for ev in held:
            yield ev

    async def _hub_only_query(self, prompt: str) -> AsyncIterator[dict]:
        """A turn below Full access. A Grok build that does not know the Read rule stops before the model is asked: the
        rule is dropped for this machine and the turn asked once more. Only that rule: Write, Edit and Bash stay."""
        before = self.instructions
        self.instructions = str(before or "") + (getattr(self, "hub_only_rule", "") or HUB_ONLY_RULE)
        try:
            for last in (False, True):
                again = started = False
                stream = self._query(prompt)
                try:
                    async for ev in stream:
                        m = _UNKNOWN_RULE_RE.search(str(ev.get("content") or "")) if ev.get("type") == "error" else None
                        if m and m.group(1) == "Read" and not started and not last:
                            _unknown_rules.add("Read")
                            print("[grok] this build has no Read rule: its own reads stay open below Full access. "
                                  "Update Grok Build to close them.", file=sys.stderr)
                            again = True
                            break
                        started = started or ev.get("type") != "error"
                        yield ev
                finally:
                    await stream.aclose()
                if not again:
                    return
        finally:
            self.instructions = before

    async def _query(self, prompt: str) -> AsyncIterator[dict]:
        if not self.cli_path:
            yield {"type": "error",
                   "content": localefmt.chu(f"Không tìm thấy Grok CLI. Cài bằng `{lenh_cai()}` rồi chạy "
                                            "`grok login` một lần để đăng nhập.",
                                            f"Grok CLI not found. Install it with `{lenh_cai()}`, then run "
                                            "`grok login` once to sign in.")}
            return
        # Grok không nhận system prompt riêng ở chế độ headless → gộp vào đầu prompt, đúng cách
        # CodexCLI và GeminiCLI đang làm.
        full = (self.instructions.strip() + "\n\n" + prompt) if self.instructions else prompt
        tep = None
        try:
            fd, tep = tempfile.mkstemp(prefix="javis-grok-", suffix=".txt")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(full)
        except Exception:
            tep = None
        # Warm the `--help` cache in a worker thread: `_build_args` asks it for every flag, and a cold cache
        # runs `grok --help` right here, which froze the event loop for seconds (2026-11-25).
        await asyncio.to_thread(_help_text)
        args = self._build_args(prompt_file=tep, prompt_argv=full)
        chan = _chan_moi()
        chan["qua_file"] = bool(tep and "--prompt-file" in args)
        cac_manh: list = []
        da_loi = False
        async for ra in self._mot_lan(args, cac_manh, chan, xoa_tep=tep):
            if ra.get("type") == "error":
                da_loi = True
            yield ra
        text = "".join(cac_manh).strip()

        # ---- Không ra chữ nào: đừng bỏ cuộc bằng một câu trống rỗng ----
        # Người dùng báo 28/08/2026: đăng nhập xong, chat "chào grok" thì chỉ nhận được
        # "Grok CLI chạy xong nhưng không trả về nội dung nào." Câu đó không nói được điều gì
        # và không có đường nào đi tiếp. Hai ca hoàn toàn khác nhau nấp sau nó:
        #
        #   a) CLI CÓ in JSON, nhưng toàn loại sự kiện Javis chưa biết -> `_doi_su_kien` bỏ
        #      im lặng. Sơ đồ `streaming-json` là ĐOÁN từ tài liệu, chưa từng đo trên máy thật
        #      (Giai đoạn 0 bước 2), nên đây là ca rất dễ xảy ra. Chữa: vớt chữ ở mọi tầng.
        #   b) CLI in ra ĐÚNG KHÔNG GÌ CẢ và thoát 0. Nhiều CLI loại này coi `-p/--single` là
        #      cờ BẬT chế độ headless, còn `--prompt-file` chỉ là chỗ lấy nội dung - thiếu `-p`
        #      thì nó vào chế độ tương tác, gặp stdin rỗng, thoát ngay không nói gì. Chữa:
        #      thử lại đúng một lần với prompt đưa thẳng qua argv.
        if not text and not da_loi and not self.no_tools:
            text = self._vot_chu(chan)
        if not text and not da_loi:
            # Lượt hai: prompt qua argv VÀ `--output-format json`.
            #
            # Bản 0.50.3 chỉ thử lại khi stdout RỖNG, nên ca thật của người dùng (40 dòng
            # toàn `available_commands` + `thought`, đo 29/08) không hề chạm tới đường này.
            # Điều kiện đúng là "chưa ra chữ", không phải "chưa in gì".
            #
            # Đổi sang `json` chứ không lặp lại `streaming-json`: nó trả về MỘT cục kết quả
            # thay vì một luồng sự kiện, nên phần vớt chỉ phải hiểu một hình dạng duy nhất.
            # Đây cũng đúng định dạng `kiem_tra_nhanh` vẫn dùng để trả lời "chat được chưa".
            # A `no_tools` turn keeps `streaming-json`: one lump of result says nothing about the tools behind it.
            args2 = self._build_args(prompt_file=None, prompt_argv=full,
                                     dinh_dang="streaming-json" if self.no_tools else "json")
            chan2 = _chan_moi()
            chan2["lan_hai"] = True
            manh2: list = []
            async for ra in self._mot_lan(args2, manh2, chan2):
                if ra.get("type") == "error":
                    da_loi = True
                yield ra
            text = "".join(manh2).strip() or ("" if self.no_tools else self._vot_chu(chan2))
            if text and not self.no_tools:
                # Ghi lại để còn biết mà đổi hẳn định dạng mặc định nếu đường kia luôn hụt.
                print("[grok] `--output-format streaming-json` không ra nội dung, `json` qua "
                      "argv thì được. Sơ đồ sự kiện của bản CLI này khác bảng Javis đang đoán.",
                      file=sys.stderr)
            elif not text:
                # Giữ cả hai để câu lỗi kể được cả hai lần, không chỉ lần sau.
                chan2["loai"] |= set(chan.get("loai") or ())
            chan = chan2

        if text:
            yield {"type": "final", "content": text}
        elif not da_loi:
            yield {"type": "error", "content": self._loi_trong(chan)}

    async def _mot_lan(self, args: list, cac_manh: list, chan: dict,
                       xoa_tep: Optional[str] = None) -> AsyncIterator[dict]:
        """Chạy MỘT tiến trình `grok` và sinh sự kiện theo hợp đồng chung.

        Tách khỏi `query` để chạy được lần hai với bộ tham số khác mà không chép lại cả khối
        quản tiến trình. `chan` được điền dần: dòng thô, loại sự kiện đã thấy, mã thoát,
        stderr - đó là những gì `_loi_trong` cần để nói ra sự thật thay vì một câu chung chung.
        """
        tep = xoa_tep
        chan["args"] = _cat_args(args)
        import brain_wall
        args = brain_wall.command(args, self.cwd)   # a coworker's Grok does not reach the other brains
        loop = asyncio.get_running_loop()
        hang: asyncio.Queue = asyncio.Queue()
        HET = object()

        qua_gio = threading.Event()

        def doc_luong():
            proc = None
            canh = None
            try:
                proc = subprocess.Popen(
                    args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE, cwd=self.cwd, text=True, encoding="utf-8",
                    errors="replace", bufsize=1, creationflags=_no_window(),
                    env=_mark_env(_grok_env(getattr(self, "grok_home", None)), self.tag),
                    start_new_session=(os.name != "nt"),
                )
                self._proc = proc
                if self.yield_cpu:
                    _yield_cpu(proc)
                if self._stopped:
                    self.stop()
                try:   # lệnh chạy ngầm Grok bỏ lại sẽ được theo dõi sau lượt (tien_trinh_nen)
                    import tien_trinh_nen
                    tien_trinh_nen.ghi_nhom(self.tag, proc.pid)
                except Exception:
                    pass

                def cat():
                    """Giết tiến trình khi quá giờ, để vòng readline dưới kia thoát ra được.

                    `proc.wait(timeout=...)` KHÔNG cứu được ca này: nó chỉ chặn ở bước chờ
                    thoát, còn lúc CLI treo im không in gì thì luồng đang đứng trong
                    `readline()` chứ chưa tới đó.
                    """
                    if proc.poll() is None:
                        qua_gio.set()
                        try:
                            proc.kill()
                        except Exception:
                            pass

                cap = self.turn_cap()
                if cap > 0:
                    canh = threading.Timer(cap, cat)
                    canh.daemon = True
                    canh.start()
                for line in iter(proc.stdout.readline, ""):
                    line = line.strip()
                    if not line:
                        continue
                    chan["so_dong"] += 1
                    if len(chan["raw"]) < _CHAN_DAU_TOI_DA:
                        chan["raw"].append(line[:1000])
                    else:
                        chan["duoi"].append(line[:1000])
                    try:
                        loop.call_soon_threadsafe(hang.put_nowait, json.loads(line))
                    except json.JSONDecodeError:
                        # Không phải JSON: bản CLI cũ chưa có streaming-json, hoặc một dòng
                        # cảnh báo lọt ra stdout. Giữ nguyên làm chữ thay vì vứt đi im lặng.
                        loop.call_soon_threadsafe(hang.put_nowait, {"_raw": line})
                err = ""
                try:
                    err = (proc.stderr.read() or "").strip()
                except Exception:
                    pass
                ma = proc.wait()
                chan["ma_thoat"] = ma
                chan["stderr"] = err[:1000]
                if qua_gio.is_set():
                    loop.call_soon_threadsafe(
                        hang.put_nowait,
                        {"_exit": -1, "_err": localefmt.chu(
                            f"Grok CLI chạy quá {int(cap)}s nên bị "
                            f"cắt. Nếu việc thật sự dài thì nâng biến môi "
                            f"trường JAVIS_GROK_TIMEOUT, hoặc đặt 0 để bỏ trần.",
                            f"Grok CLI ran over {int(cap)}s and was cut off. "
                            f"If the job really is long, raise the environment variable JAVIS_GROK_TIMEOUT, "
                            f"or set it to 0 for no cap.")})
                elif ma != 0:
                    loop.call_soon_threadsafe(hang.put_nowait, {"_exit": ma, "_err": err})
                elif err:
                    # Thoát 0 mà stderr có chữ KHÔNG phải lỗi. Tài liệu chính chủ nói rõ: ở
                    # chế độ headless log đi ra stderr, và ai đặt `RUST_LOG` trong môi trường
                    # là mỗi lượt lại có vài dòng. Coi đó là lỗi thì lượt nào cũng đỏ trong khi
                    # câu trả lời vẫn về đủ. Giữ lại ở nhật ký máy chủ để còn lần ra khi cần.
                    print(f"[grok stderr] {err[:2000]}", file=sys.stderr)
            except OSError as e:
                # E2BIG: prompt vượt trần dòng lệnh. Grok thường đi `--prompt-file` nên hiếm
                # gặp, nhưng bản CLI cũ thiếu cờ đó thì prompt rơi vào argv và nổ - lúc đó
                # KHÔNG có đường lùi nào khác, nên nói thẳng bằng câu người dùng làm theo được
                # thay vì ném "OSError: [Errno 7] Argument list too long" ra màn hình.
                if getattr(e, "errno", None) in (errno.E2BIG, errno.ENAMETOOLONG):
                    _t = localefmt.chu(
                        "Hội thoại đã quá dài so với trần dòng lệnh của hệ điều hành, mà bản "
                        "Grok CLI trên máy này chưa có `--prompt-file` để đi đường khác. "
                        "Nâng cấp Grok CLI (" + lenh_cai() + ") hoặc mở một hội thoại mới.",
                        "The conversation is longer than the operating system's command-line limit, and the "
                        "Grok CLI on this machine has no `--prompt-file` to take another route. "
                        "Upgrade Grok CLI (" + lenh_cai() + ") or start a new conversation.")
                    loop.call_soon_threadsafe(hang.put_nowait, {"_exit": -1, "_err": _t})
                else:
                    loop.call_soon_threadsafe(
                        hang.put_nowait, {"_exit": -1, "_err": f"{type(e).__name__}: {e}"})
            except Exception as e:
                loop.call_soon_threadsafe(hang.put_nowait,
                                          {"_exit": -1, "_err": f"{type(e).__name__}: {e}"})
            finally:
                if canh:
                    canh.cancel()
                try:
                    if proc and proc.poll() is None:
                        proc.terminate()
                except Exception:
                    pass
                # Dọn file prompt ở ĐÂY chứ không ở vòng đọc sự kiện: luồng này luôn chạy hết,
                # kể cả khi người dùng đóng tab giữa chừng và không ai đọc nốt hàng đợi nữa.
                # Để sót là rác tích dần trong thư mục tạm. (Bài học của antigravity_cli.)
                if tep:
                    try:
                        os.unlink(tep)
                    except Exception:
                        pass
                loop.call_soon_threadsafe(hang.put_nowait, HET)

        threading.Thread(target=doc_luong, name=f"javis-grok-{self.tag}", daemon=True).start()

        import text_breaks
        sau_tool = False   # a tool call came since the last text: the next text starts a new paragraph
        while True:
            ev = await hang.get()
            if ev is HET:
                break
            _n = len(cac_manh)
            for ra in self._doi_su_kien(ev, cac_manh, chan):
                if ra.get("type") == "tool_call":
                    sau_tool = True
                yield ra
            # 2026-11-16: text before and after a tool call used to reach the chat glued together.
            if sau_tool and len(cac_manh) > _n and "_raw" not in ev:
                text_breaks.break_after_tool(cac_manh, _n)
                sau_tool = False
            # 0.438.6: chữ xem trước, ra ngay từng mẩu như Codex/Claude Code. Câu trả lời thật vẫn
            # là sự kiện `final` cuối lượt; nơi nào không biết `delta` thì bỏ qua (bot, việc nền).
            # Dòng không phải JSON (`_raw`) có thể là log lọt ra stdout nên không hiện trước.
            if len(cac_manh) > _n and "_raw" not in ev:
                for _m in cac_manh[_n:]:
                    if _m:
                        yield {"type": "delta", "content": _m}

    # -- khi lượt chạy KHÔNG ra chữ nào -------------------------------------
    @staticmethod
    def _vot_chu(chan: dict) -> str:
        """Chữ vớt được từ những sự kiện `_doi_su_kien` không nhận ra loại.

        Chạy CHỈ khi đường chính đã ra rỗng, nên không có nguy cơ đếm chữ hai lần: lượt bình
        thường không bao giờ vào đây. Cái giá của hai hướng sai rất lệch nhau - vớt nhầm một
        dòng log thì người dùng thấy một câu lạ và biết ngay là lạ; bỏ sót thì họ thấy một ô
        trống và không có đường nào đi tiếp.

        Ưu tiên phần đã vớt SẴN trong luồng (`chan["vot"]`), vì bộ đệm dòng thô có trần và câu
        trả lời nằm ở cuối. Quét lại dòng thô chỉ là đường lùi cho nơi gọi dựng `chan` bằng tay
        (`kiem_tra_nhanh` đưa vào một cục JSON duy nhất của `--output-format json`).
        """
        san = [x for x in (chan.get("vot") or []) if str(x).strip()]
        if san:
            return "\n".join(san).strip()
        ra = []
        for dong in list(chan.get("raw") or []) + list(chan.get("duoi") or []):
            try:
                d = json.loads(dong)
            except Exception:
                continue
            ra += _vot_tu_su_kien(d)
        return "\n".join(ra).strip()

    @staticmethod
    def _loi_trong(chan: dict) -> str:
        """Câu báo lỗi cho lượt không ra chữ nào - NÓI RA thứ Javis thật sự thấy.

        Bản 0.50.2 chỉ có đúng một câu "Grok CLI chạy xong nhưng không trả về nội dung nào",
        không phân biệt "CLI im hoàn toàn" với "CLI nói cả tràng bằng thứ Javis chưa hiểu".
        Hai ca đó cần hai cách chữa khác nhau, mà câu kia thì không dẫn tới cách nào cả.
        """
        loai = sorted(x for x in (chan.get("loai") or []) if x)
        dong = _chan_dong(chan)
        n = int(chan.get("so_dong") or 0) or len(dong)
        # Dựng song song hai bản (vi, en); câu cuối chọn theo ngôn ngữ giao diện.
        if not n:
            noi = ("Grok CLI chạy xong (mã thoát "
                   f"{chan.get('ma_thoat')}) nhưng KHÔNG in ra gì cả")
            en = f"Grok CLI finished (exit code {chan.get('ma_thoat')}) but printed NOTHING"
            if chan.get("lan_hai"):
                noi += ", kể cả khi thử lại với prompt đưa thẳng qua dòng lệnh"
                en += ", even when retried with the prompt passed directly on the command line"
            noi += (". Thử chạy tay trên máy chủ để xem nó nói gì:\n"
                    "`grok -p \"chào\" --output-format streaming-json`")
            en += (". Try running it by hand on the server to see what it says:\n"
                   "`grok -p \"hello\" --output-format streaming-json`")
        else:
            noi = (f"Grok CLI in ra {n} dòng nhưng Javis không nhận ra loại sự kiện nào là "
                   "câu trả lời")
            en = f"Grok CLI printed {n} lines but Javis recognized no event type as the answer"
            if loai:
                noi += " (thấy: " + ", ".join(loai[:12]) + ")"
                en += " (seen: " + ", ".join(loai[:12]) + ")"
            noi += "."
            en += "."
            # Dòng ĐẦU và dòng CUỐI. Chỉ in dòng đầu là bản 0.50.3, và nó đã dẫn sai hướng:
            # dòng đầu luôn là bảng khai báo tool, còn câu trả lời thì nằm ở cuối.
            if dong:
                noi += "\nDòng đầu: " + dong[0][:250]
                en += "\nFirst line: " + dong[0][:250]
            if len(dong) > 1:
                noi += "\nDòng cuối: " + dong[-1][:400]
                en += "\nLast line: " + dong[-1][:400]
        if chan.get("stderr"):
            noi += "\nCLI báo ở stderr: " + chan["stderr"][:300]
            en += "\nCLI stderr: " + chan["stderr"][:300]
        if chan.get("args"):
            noi += "\nCờ đã truyền: " + " ".join(chan["args"])
            en += "\nFlags passed: " + " ".join(chan["args"])
        return localefmt.chu(noi, en)

    # -- dịch sự kiện -------------------------------------------------------
    @staticmethod
    def _lay(ev: dict, *ten, mac_dinh=""):
        """Lấy giá trị đầu tiên tìm thấy trong vài tên khoá hợp lý.

        Tên trường của `streaming-json` chưa được tài liệu hoá tới mức từng khoá, và đây là bản
        CLI mới đổi liên tục. Dò vài tên là chấp nhận được ở đây vì cái giá của việc đoán sai
        rất khác nhau: sai tên khoá tool thì mất một nhãn hiển thị, còn nuốt mất chữ trả lời
        thì người dùng thấy "không có nội dung trả về" trơ trọi.
        """
        for k in ten:
            v = ev.get(k)
            if v not in (None, ""):
                return v
        return mac_dinh

    def _doi_su_kien(self, ev: dict, cac_manh: list, chan: Optional[dict] = None) -> list:
        """Một dòng NDJSON của Grok -> 0..n sự kiện theo hợp đồng của Javis."""
        if "_raw" in ev:
            if not self.no_tools:       # a plain line does not say whether a tool wrote it
                cac_manh.append(str(ev["_raw"]))
            return []
        if "_exit" in ev:
            loi = str(ev.get("_err") or "").strip()
            if ev.get("_exit") == 0 and not loi:
                return []
            l = loi.lower()
            if "xai_api_key" in l or "not authenticated" in l or "unauthorized" in l:
                return [{"type": "error",
                         "content": localefmt.chu(
                             "Grok CLI chưa đăng nhập. Mở trang Models bấm \"Đăng nhập\", "
                             "hoặc chạy `grok login --device-auth` trong terminal.",
                             "Grok CLI is not signed in. Open the Models page and click \"Sign in\", "
                             "or run `grok login --device-auth` in a terminal.")}]
            if not loi:
                loi = localefmt.chu(f"Grok CLI thoát với mã {ev.get('_exit')}.",
                                    f"Grok CLI exited with code {ev.get('_exit')}.")
            return [{"type": "error", "content": loi[:1500]}]

        t = str(ev.get("type") or "")
        if chan is not None and t:
            loai = chan.setdefault("loai", set())
            if len(loai) < _CHAN_LOAI_TOI_DA:
                loai.add(t)
        # Id phiên có thể đi kèm nhiều loại sự kiện; nhặt ở đâu thấy cũng được, vì lượt sau chỉ
        # cần đúng một id để `--resume`.
        sid = str(self._lay(ev, "sessionId", "session_id") or "").strip()
        if not sid:
            meta = ev.get("metadata")
            if isinstance(meta, dict):
                sid = str(meta.get("sessionId") or meta.get("session_id") or "").strip()
        if sid:
            self.session_id = sid

        # An update with no call before it, or a tool event under a name Javis does not know, counts as a call.
        if self.no_tools and _TOOL_EVENT_RE.search(t):
            return [{"type": "tool_call", "id": "", "input": {},
                     "name": str(self._lay(ev, "name", "tool_name", "tool") or t)}]
        if t == "text":
            # `data` ĐỨNG ĐẦU vì đó là khoá THẬT, đo trên máy người dùng ngày 29/08:
            #
            #     {"type":"text","data":" nay"}
            #     {"type":"text","data":"?"}
            #
            # Bản 0.50.0 tới 0.50.5 chỉ dò `text`/`content`/`delta` nên mọi sự kiện text trả
            # về chuỗi rỗng: lượt chạy đúng, model trả lời đúng, mà người dùng thấy một ô
            # trống. Đây là gốc rễ thật của "không trả về nội dung nào", và ba bản vá trước
            # đều đi vòng quanh nó vì chưa ai đo luồng thật.
            cac_manh.append(str(self._lay(ev, "data", "text", "content", "delta", "value")))
            return []
        if t == "thought":
            return []          # lập luận nội bộ, KHÔNG phải câu trả lời - không gộp vào final
        if t == "tool_call":
            return [{"type": "tool_call",
                     "name": str(self._lay(ev, "name", "tool_name", "tool")),
                     "id": str(self._lay(ev, "id", "tool_call_id", "toolCallId")),
                     "input": self._lay(ev, "input", "parameters", "arguments", mac_dinh={})}]
        if t == "tool_call_update":
            tt = str(self._lay(ev, "status", "state"))
            if tt not in ("completed", "success", "failed", "error"):
                return []      # tiến độ chạy dở, không phải kết quả
            return [{"type": "tool_result",
                     "id": str(self._lay(ev, "id", "tool_call_id", "toolCallId")),
                     "status": tt,
                     "content": str(self._lay(ev, "output", "result", "content"))[:2000]}]
        if t == "usage":
            # Luồng thật bọc số liệu trong khoá `usage`, không để phẳng ở tầng ngoài:
            #   {"type":"usage","usage":{"input_tokens":9028,...},"signature":"..."}
            # Đọc tầng ngoài là mọi lượt Grok vào bảng Mức dùng với 0 token.
            u = ev.get("usage")
            return [self._usage(u if isinstance(u, dict) else ev)]
        if t == "end":
            ra: list = []
            u = ev.get("usage")
            if isinstance(u, dict):
                ra.append(self._usage(u))
            # Có bản CLI gói cả câu trả lời vào sự kiện kết thúc. Để dành vào phần vớt (KHÔNG
            # đưa thẳng vào câu trả lời): nếu các sự kiện `text` đã chạy đủ thì phần này không
            # bao giờ được dùng tới, còn nếu chúng vắng mặt thì đây là thứ cứu cả lượt.
            if chan is not None and len(chan.setdefault("vot", [])) < _CHAN_VOT_TOI_DA:
                chan["vot"] += _vot_tu_su_kien(ev)
            ly_do = str(self._lay(ev, "stopReason", "stop_reason"))
            if ly_do in ("error", "max_turns"):
                tin = str(self._lay(ev, "error", "message"))
                ra.append({"type": "error",
                           "content": tin or localefmt.chu(f"Grok CLI kết thúc sớm ({ly_do}).",
                                                           f"Grok CLI ended early ({ly_do}).")})
            return ra
        if t == "error":
            tin = str(self._lay(ev, "message", "error", "content"))
            return [{"type": "error", "content": tin or localefmt.chu("Grok CLI lỗi.", "Grok CLI error.")}]
        # Loại KHÔNG BIẾT. Vẫn KHÔNG đưa vào câu trả lời ở đường chính - đoán bừa một loại lạ
        # là câu trả lời thì lượt nào cũng dính rác. Nhưng để dành lại hai thứ: tên loại (đã
        # ghi ở trên) và phần chữ vớt được, để nếu hết lượt mà không ra chữ nào thì còn cái mà
        # dùng thay vì trả về một ô trống.
        #
        # Vớt NGAY TẠI ĐÂY chứ không đọc lại `chan["raw"]` lúc cuối: bộ đệm đó có trần, mà câu
        # trả lời nằm ở cuối luồng - đúng chỗ trần cũ đã cắt mất (ảnh chụp 29/08).
        if chan is not None and len(chan.setdefault("vot", [])) < _CHAN_VOT_TOI_DA:
            chan["vot"] += _vot_tu_su_kien(ev)
        return []

    @staticmethod
    def _usage(u: dict) -> dict:
        """Số token của một lượt. Tên khoá lấy từ luồng THẬT (đo 29/08), giữ cả tên đoán cũ.

        Mẫu thật:
            {"input_tokens":9028,"output_tokens":54,"cache_read_input_tokens":4352,
             "cache_creation_input_tokens":0,"reasoning_tokens":32,"total_tokens":13434}
        """
        vao = int(u.get("input_tokens") or u.get("input") or u.get("inputTokens") or 0)
        ra = int(u.get("output_tokens") or u.get("output") or u.get("outputTokens") or 0)
        cache = int(u.get("cache_read_input_tokens") or u.get("cache_read")
                    or u.get("cacheRead") or u.get("cached") or 0)
        return {"type": "usage", "input_tokens": vao, "output_tokens": ra,
                "total_tokens": int(u.get("total_tokens") or u.get("total") or (vao + ra)),
                "cached": cache}


# ---------------------------------------------------------------------------
def kiem_tra_nhanh(timeout: float = 30.0) -> dict:
    """Chạy thử một lượt cực ngắn để biết CLI + đăng nhập có THẬT SỰ dùng được không.

    Trang Models cần một câu trả lời DỨT KHOÁT chứ không phải suy đoán từ file: token hết hạn
    mà refresh hỏng thì `auth.json` vẫn nằm đó nguyên vẹn. Đây đúng là chỗ Gemini CLI đã gãy
    khi Google ngắt hạng cá nhân, và Grok Build cũng gắn quyền dùng vào GÓI chứ không vào
    binary - nên câu hỏi "chat được chưa" chỉ trả lời được bằng cách chat thật một lượt.
    """
    cli = find_grok_cli()
    if not cli:
        return {"ok": False, "error": localefmt.chu(f"Chưa cài Grok CLI ({lenh_cai()}).",
                                                    f"Grok CLI is not installed ({lenh_cai()}).")}
    args = [cli]
    args += permission_cho_mode("suggest")
    if co_co("--output-format"):
        args += ["--output-format", "json"]
    if co_co("--no-auto-update"):
        args.append("--no-auto-update")
    args += ["-p", "Trả lời đúng một chữ: ok"]
    try:
        r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout, creationflags=_no_window(),
                           env=_grok_env(), cwd=str(Path.home()),
                           stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": localefmt.chu("Grok CLI không trả lời kịp.", "Grok CLI did not answer in time.")}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    if r.returncode != 0:
        loi = (r.stderr or r.stdout or "").strip()
        l = loi.lower()
        if "xai_api_key" in l or "not authenticated" in l or "unauthorized" in l:
            loi = localefmt.chu("Chưa đăng nhập. Bấm \"Đăng nhập\" trên thẻ này, hoặc chạy "
                                "`grok login --device-auth`.",
                                "Not signed in. Click \"Sign in\" on this card, or run "
                                "`grok login --device-auth`.")
        elif "subscription" in l or "not eligible" in l or "forbidden" in l:
            loi = localefmt.chu("Tài khoản đăng nhập không có quyền dùng Grok Build. Nó đi kèm gói SuperGrok "
                                "hoặc X Premium+, không phải cứ có API key là chạy được.",
                                "The signed-in account has no access to Grok Build. It comes with a SuperGrok "
                                "or X Premium+ plan; an API key alone is not enough.")
        return {"ok": False, "error": loi[:400] or localefmt.chu(f"Thoát mã {r.returncode}", f"Exit code {r.returncode}")}
    tho = (r.stdout or "").strip()
    try:
        d = json.loads(tho or "{}")
    except json.JSONDecodeError:
        # Không phải JSON nhưng CÓ chữ: bản CLI cũ chưa có `--output-format`. Vẫn là chạy được.
        return {"ok": True, "reply": tho[:200]} if tho else {
            "ok": False,
            "error": localefmt.chu("Grok CLI thoát 0 nhưng không in ra gì cả. Thử chạy tay trên máy chủ: "
                                   "`grok -p \"chào\" --output-format json`",
                                   "Grok CLI exited 0 but printed nothing. Try running it by hand on the server: "
                                   "`grok -p \"hello\" --output-format json`")}
    tra = str(d.get("text") or d.get("response") or "").strip()
    if not tra:
        # Sơ đồ JSON khác cái Javis đoán. Vớt ở mọi tầng đã, rồi mới chịu thua - và nếu chịu
        # thua thì NÓI RA nguyên văn, đừng báo "dùng được" trong khi chat vẫn ra ô trống.
        tra = GrokCLI._vot_chu({"raw": [tho]}).strip()
    if tra:
        return {"ok": True, "reply": tra[:200]}
    return {"ok": False,
            "error": localefmt.chu("Grok CLI chạy xong nhưng Javis không đọc ra câu trả lời trong thứ nó "
                                   "in ra. Nguyên văn: " + tho[:300],
                                   "Grok CLI finished but Javis could not read an answer from its "
                                   "output. Raw output: " + tho[:300])}
