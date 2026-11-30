"""Giữ Claude Code trên máy luôn ở bản mới, để model mới tự hiện trong Javis.

Danh sách model của gói Claude Code đọc từ CHÍNH binary `claude` (`claude_cli.list_models`),
nên Javis chỉ thấy model mới khi Claude Code đã lên bản biết model đó. Lỗi thật chủ repo báo
29/09/2026: Sonnet 5.5 ra rồi mà Javis không có. Binary trên máy đứng ở 2.1.232 (14/08) suốt
sáu tuần, vì:

- Claude Code chỉ tự cập nhật khi người ta mở nó gõ tay. Javis gọi nó chạy ngầm, nên không
  bao giờ kích hoạt được đường đó. Máy chỉ dùng Claude qua Javis là kẹt vĩnh viễn.
- `~/.claude.json` có thể mang `autoUpdates: false`, và app Claude Desktop đặt
  `DISABLE_AUTOUPDATER=1` cho các tiến trình nó đẻ ra.

Nên Javis tự chạy `claude update` mỗi ngày một lần, và có nút bấm để chạy ngay.

Bản Docker KHÔNG đi đường này: CLI cài bằng `npm -g` dưới quyền root trong ảnh, tiến trình
Javis chạy bằng user `javis` nên không ghi đè được. Ở đó Claude Code mới tới theo ảnh Javis mới
(CI ép lấy bản mới nhất mỗi lần build, xem `.github/workflows/docker-publish.yml`).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import claude_cli
import config as cfgmod
import deploy_info
import localefmt

CHU_KY = 24 * 3600
_TRANG_THAI = "claude-update.json"
_RX_BAN = re.compile(r"(\d+\.\d+\.\d+)")


_ENV = "JAVIS_CLAUDE_AUTO_UPDATE"
_OFF_VALUES = ("0", "false", "no", "off")
SETTING_KEY = "claude_auto_update"   # under settings["model"]; the switch on the Models page


def env_off() -> bool:
    """True when JAVIS_CLAUDE_AUTO_UPDATE=0 (or false/no/off) forces the daily update off.

    The env var only ever turns the updater OFF and then wins over the switch on the Models page,
    so an admin who pinned it off in a service file keeps it off whatever someone clicks.
    """
    return (os.environ.get(_ENV) or "").strip().lower() in _OFF_VALUES


def setting_on(cfg: dict | None = None) -> bool:
    """The saved switch (Models page, Claude Code card). Missing or unreadable = on, the old default."""
    try:
        cfg = cfgmod.read_settings() if cfg is None else cfg
        return ((cfg or {}).get("model") or {}).get(SETTING_KEY, True) is not False
    except Exception:
        return True


def bat(cfg: dict | None = None) -> bool:
    """Is the daily `claude update` on. Read at EVERY run of the loop, so the switch takes
    effect without a restart (customer report 0.270, code 18)."""
    return not env_off() and setting_on(cfg)


def _file_trang_thai() -> Path:
    return Path(cfgmod.STATE_DIR) / _TRANG_THAI


def doc_trang_thai() -> dict:
    try:
        return json.loads(_file_trang_thai().read_text(encoding="utf-8")) or {}
    except Exception:
        return {}


def _ghi_trang_thai(d: dict) -> None:
    try:
        p = _file_trang_thai()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    except Exception:
        pass


def den_han(now: float | None = None) -> bool:
    """Đã quá một chu kỳ kể từ lần THỬ gần nhất chưa (thử hỏng cũng tính, khỏi thử dồn dập)."""
    now = time.time() if now is None else now
    return (now - float(doc_trang_thai().get("ts") or 0)) >= CHU_KY


def _chay(cmd: list, timeout: int):
    env = dict(os.environ)
    # App Claude Desktop đặt biến này cho tiến trình con; để nguyên thì `claude update` từ chối.
    env.pop("DISABLE_AUTOUPDATER", None)
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout, env=env, stdin=subprocess.DEVNULL,
                          creationflags=claude_cli._no_window())


def phien_ban(cli: str, timeout: int = 30) -> str:
    try:
        r = _chay([cli, "--version"], timeout)
        m = _RX_BAN.search((r.stdout or "") + (r.stderr or ""))
        return m.group(1) if m else ""
    except Exception:
        return ""


def cap_nhat(ly_do: str = "tay") -> dict:
    """Chạy `claude update`. Không bao giờ ném lỗi: mọi hỏng hóc trả về trong `error`.

    `doi` = phiên bản thật sự đổi, tức caller nên đọc lại danh sách model.
    """
    now = time.time()
    if deploy_info.deploy_mode() == "docker":
        return {"ok": False, "docker": True,
                "error": localefmt.chu("Bản Docker nhận Claude Code mới theo mỗi bản cập nhật Javis, "
                                       "không cập nhật riêng được.",
                                       "The Docker build gets a new Claude Code with each Javis update; "
                                       "it cannot be updated on its own.")}
    cli = claude_cli.find_claude_cli()
    if not cli:
        return {"ok": False, "error": localefmt.chu("Chưa thấy Claude Code trên máy.",
                                                    "Claude Code was not found on this machine.")}
    truoc = phien_ban(cli)
    try:
        r = _chay([cli, "update"], 300)
        rc, ra = r.returncode, ((r.stdout or "") + (r.stderr or "")).strip()
    except subprocess.TimeoutExpired:
        rc, ra = -1, localefmt.chu("quá 5 phút chưa xong", "not done after 5 minutes")
    except Exception as e:
        rc, ra = -1, f"{type(e).__name__}: {e}"
    sau = phien_ban(cli) or truoc
    _VERSION_CACHE.update(key=None, ver="", ts=0.0)   # the binary may have changed: read its version again
    kq = {"ok": rc == 0, "truoc": truoc, "sau": sau, "doi": bool(sau and sau != truoc),
          "ts": now, "ly_do": ly_do}
    if rc != 0:
        # Dòng cuối là câu CLI tự giải thích (vd "managed by Homebrew"), đủ cho người đọc.
        dong = [x for x in ra.splitlines() if x.strip()]
        kq["error"] = (dong[-1] if dong else localefmt.chu("không rõ lỗi", "unknown error"))[:300]
    _ghi_trang_thai(kq)
    return kq


# ---- A sign-in needs a recent enough Claude Code (2026-11-30) ----
# Owner's report that day: many owners stuck on "Not signed in" after updating Javis. Connect Claude runs
# `claude auth login` (step 1 since 2026-11-28, with the code the sign-in page shows pasted back) and the card asks
# `claude auth status --json`. Claude Code has `claude auth` only since 2.1.41, and its `auth login` takes a pasted code
# only since 2.1.126 (Claude Code's changelog). A machine with the daily update off, or one whose update kept failing,
# sits on an older CLI, and every sign-in there fails. The owner asked for no daily update for this: the sign-in itself
# checks the version and updates an older CLI once, whatever the daily switch says.
MIN_SIGNIN = "2.1.126"
MIN_AUTH_CMD = "2.1.41"
VERSION_TTL = 3600.0
_VERSION_CACHE = {"key": None, "ver": "", "ts": 0.0}
_ENSURE_LOCK = threading.Lock()


def version_tuple(v) -> tuple:
    """"2.1.126" -> (2, 1, 126); () when there is no version in it."""
    m = _RX_BAN.search(str(v or ""))
    return tuple(int(x) for x in m.group(1).split(".")) if m else ()


def older_than(v, floor: str) -> bool:
    """Whether a KNOWN version is older than `floor`. An unknown version is never called old: the sign-in then says
    for itself what is wrong, instead of Javis updating on a guess."""
    have, need = version_tuple(v), version_tuple(floor)
    return bool(have) and have < need


def _binary_key(cli: str):
    try:
        st = os.stat(cli)
        return (cli, st.st_size, st.st_mtime_ns)
    except OSError:
        return (cli, None, None)


def cli_version(cli: str = None, fresh: bool = False, now: float = None) -> str:
    """The installed Claude Code's version, "" when it cannot be read. Remembered per binary (path, size, mtime) for an
    hour, so the Models card can show it on every draw without starting a process each time; `fresh` asks again."""
    cli = cli or claude_cli.find_claude_cli()
    if not cli:
        return ""
    now = time.time() if now is None else now
    key = _binary_key(cli)
    c = _VERSION_CACHE
    if not fresh and c["key"] == key and c["ver"] and now - c["ts"] < VERSION_TTL:
        return c["ver"]
    ver = phien_ban(cli, timeout=15)   # a sign-in waits on it: `claude --version` answers in well under a second
    if ver:
        c.update(key=key, ver=ver, ts=now)
    return ver


def outdated_for_signin(cli: str = None) -> bool:
    """The card's hint: the installed CLI is too old to sign in (from the remembered version, no process when known)."""
    return older_than(cli_version(cli), MIN_SIGNIN)


def _too_old(ver: str, why: str = "") -> dict:
    """The answer when the CLI is too old and Javis could not bring it up: the version, and the one command to run."""
    why = f" ({why})" if why else ""
    return {"ok": False, "outdated": True, "version": ver, "error": localefmt.chu(
        f"Claude Code trên máy là bản {ver}, quá cũ để đăng nhập (cần {MIN_SIGNIN} trở lên). Javis chưa tự cập nhật "
        f"được{why}. Mở terminal trên máy chạy Javis (Windows: PowerShell), gõ: claude update (cài bằng npm thì gõ: "
        "npm install -g @anthropic-ai/claude-code@latest), xong bấm Kết nối Claude lại.",
        f"Claude Code on this machine is version {ver}, too old to sign in ({MIN_SIGNIN} or newer is needed). Javis "
        f"could not update it{why}. Open a terminal on the machine running Javis (Windows: PowerShell), run: claude "
        "update (installed with npm: npm install -g @anthropic-ai/claude-code@latest), then click Connect Claude "
        "again.")}


def ensure_for_signin(cli: str = None) -> dict:
    """Run before every Claude sign-in (account 1 and extra accounts). Never raises.

    {ok: True, version} when the CLI is new enough, or its version cannot be read; {ok: True, updated: True, from, to}
    after `claude update` brought it up; {ok: False, outdated: True, error} when it is too old and stays so: the
    environment pins it (JAVIS_CLAUDE_AUTO_UPDATE=0), the Docker image ships it, or the update failed."""
    try:
        cli = cli or claude_cli.find_claude_cli()
        if not cli:
            return {"ok": True}   # the sign-in itself says Claude Code is missing
        with _ENSURE_LOCK:   # two clicks never run two updates: the second finds the new version
            ver = cli_version(cli, fresh=True)
            if not older_than(ver, MIN_SIGNIN):
                return {"ok": True, "version": ver}
            print(f"[claude update] Claude Code {ver} is older than {MIN_SIGNIN}, which a sign-in needs",
                  file=sys.stderr)
            if deploy_info.deploy_mode() == "docker":
                return _too_old(ver, localefmt.chu("bản Docker nhận Claude Code mới theo bản Javis, hãy cập nhật Javis",
                                                   "the Docker build gets Claude Code with Javis, update Javis"))
            if env_off():
                return _too_old(ver, localefmt.chu(f"máy đặt {_ENV}=0", f"this machine sets {_ENV}=0"))
            kq = cap_nhat("dang-nhap")
            now_ver = cli_version(claude_cli.find_claude_cli() or cli, fresh=True) or kq.get("sau") or ver
            if older_than(now_ver, MIN_SIGNIN):
                return _too_old(now_ver, kq.get("error") or "")
            return {"ok": True, "updated": True, "from": ver, "to": now_ver, "version": now_ver}
    except Exception as e:  # noqa: BLE001 - a failed check never blocks a sign-in that may well work
        print(f"[claude update] sign-in version check: {type(e).__name__}: {e}", file=sys.stderr)
        return {"ok": True}
