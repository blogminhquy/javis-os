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
import npm_latest

CHU_KY = 24 * 3600
NPM_PACKAGE = "@anthropic-ai/claude-code"   # where the "a new version is out" check looks (npm_latest)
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
    if cmd[-1:] == ["update"]:
        env.pop("AGY_CLI_DISABLE_AUTO_UPDATE", None)   # quiet for every other `agy` call (antigravity_cli), not this one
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


def cap_nhat(ly_do: str = "tay", target: str = "") -> dict:
    """Chạy `claude update`. Không bao giờ ném lỗi: mọi hỏng hóc trả về trong `error`.

    `doi` = phiên bản thật sự đổi, tức caller nên đọc lại danh sách model. `target` (2026-12-08): the npm version the
    update aimed at, kept as `for_latest` so the check when the Models page opens does not retry that same version.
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
    with _RUN_LOCK:   # 2026-11-30: a sign-in may update too; two `claude update` at once would fight over the binary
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
    npm_latest.forget(NPM_PACKAGE)
    kq = {"ok": rc == 0, "truoc": truoc, "sau": sau, "doi": bool(sau and sau != truoc),
          "ts": now, "ly_do": ly_do, "for_latest": target}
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
VERSION_FAIL_TTL = 300.0
RETRY_AFTER_S = 600.0   # an update that failed is not tried again by every click for this long
_VERSION_CACHE = {"key": None, "ver": "", "ts": 0.0}
_ENSURE_LOCK = threading.Lock()
_RUN_LOCK = threading.Lock()   # one `claude update` at a time: the daily loop, the button and a sign-in
_SIGNIN_UPDATE = {"thread": None, "from_ver": "", "to_ver": "", "done_at": 0.0, "error": "", "told": False}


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
    hour, so the Models card can show it on every draw without starting a process each time; `fresh` asks again. A
    failed read is remembered for a few minutes too, so a `claude` that hangs on --version does not hold up every
    page draw."""
    cli = cli or claude_cli.find_claude_cli()
    if not cli:
        return ""
    now = time.time() if now is None else now
    key = _binary_key(cli)
    c = _VERSION_CACHE
    if not fresh and c["key"] == key and now - c["ts"] < (VERSION_TTL if c["ver"] else VERSION_FAIL_TTL):
        return c["ver"]
    ver = phien_ban(cli, timeout=15)   # `claude --version` answers in well under a second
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


def _updating(ver: str) -> dict:
    """The answer while `claude update` runs in the background: the card asks again every few seconds."""
    return {"ok": False, "updating": True, "version": ver, "error": localefmt.chu(
        f"Claude Code bản {ver} đã cũ, Javis đang cập nhật lên bản mới rồi mới đăng nhập. Chờ 1-2 phút.",
        f"Claude Code {ver} is too old: Javis is updating it before the sign-in. This takes 1-2 minutes.")}


def _update_worker(cli: str, ver: str) -> None:
    """The sign-in's `claude update`, off the request: it can take minutes, longer than a browser or a tunnel waits."""
    kq = {}
    try:
        kq = cap_nhat("dang-nhap")
    except Exception as e:  # noqa: BLE001
        kq = {"ok": False, "error": f"{type(e).__name__}: {e}"}
    now_ver = cli_version(claude_cli.find_claude_cli() or cli, fresh=True) or kq.get("sau") or ver
    with _ENSURE_LOCK:
        _SIGNIN_UPDATE.update(thread=None, done_at=time.time(), from_ver=ver, to_ver=now_ver,
                              error=kq.get("error") or "", told=False)
    print(f"[claude update] sign-in update: {ver} -> {now_ver}" + (f" ({kq.get('error')})" if kq.get("error") else ""),
          file=sys.stderr)


def ensure_for_signin(cli: str = None, strict: bool = True, now: float = None) -> dict:
    """Run before every Claude sign-in (account 1 and extra accounts). Fast, never raises, never waits on an update.

    `strict`: the sign-in is `claude auth login`, which needs MIN_SIGNIN. `claude setup-token` (strict=False) works on
    older versions too, so there an older CLI is updated when it can be, and the sign-in goes on when it cannot.

    {ok: True, version} - go on (new enough, or the version cannot be read, or not strict);
    {ok: True, updated: True, from, to} - go on, an update just brought the CLI up (said once);
    {ok: False, updating: True, error} - `claude update` runs in the background, ask again in a few seconds;
    {ok: False, outdated: True, error} - strict, and the CLI stays too old: Docker, JAVIS_CLAUDE_AUTO_UPDATE=0, or the
    update failed in the last few minutes (no retry loop)."""
    try:
        cli = cli or claude_cli.find_claude_cli()
        if not cli:
            return {"ok": True}   # the sign-in itself says Claude Code is missing
        now = time.time() if now is None else now
        with _ENSURE_LOCK:
            u = _SIGNIN_UPDATE
            if u["thread"] is not None and u["thread"].is_alive():
                return _updating(u.get("from_ver") or "?")
        ver = cli_version(cli, fresh=True)
        with _ENSURE_LOCK:
            u = _SIGNIN_UPDATE
            if u["thread"] is not None and u["thread"].is_alive():   # another click started it meanwhile
                return _updating(u.get("from_ver") or ver)
            recent = bool(u["done_at"]) and now - u["done_at"] < RETRY_AFTER_S
            if not older_than(ver, MIN_SIGNIN):
                if recent and not u["told"] and older_than(u["from_ver"], MIN_SIGNIN):
                    u["told"] = True
                    return {"ok": True, "updated": True, "from": u["from_ver"], "to": ver, "version": ver}
                return {"ok": True, "version": ver}
            why = ""
            if deploy_info.deploy_mode() == "docker":
                why = localefmt.chu("bản Docker nhận Claude Code mới theo bản Javis, hãy cập nhật Javis",
                                    "the Docker build gets Claude Code with Javis, update Javis")
            elif env_off():
                why = localefmt.chu(f"máy đặt {_ENV}=0", f"this machine sets {_ENV}=0")
            elif recent:
                why = u["error"] or localefmt.chu(f"sau khi cập nhật vẫn là bản {ver}", f"still {ver} after the update")
            if why:
                return _too_old(ver, why) if strict else {"ok": True, "version": ver}
            print(f"[claude update] Claude Code {ver} is older than {MIN_SIGNIN}: updating before the sign-in",
                  file=sys.stderr)
            th = threading.Thread(target=_update_worker, args=(cli, ver), daemon=True, name="claude-signin-update")
            u.update(thread=th, from_ver=ver, done_at=0.0, error="", told=False)
            th.start()
            return _updating(ver)
    except Exception as e:  # noqa: BLE001 - a failed check never blocks a sign-in that may well work
        print(f"[claude update] sign-in version check: {type(e).__name__}: {e}", file=sys.stderr)
        return {"ok": True}
