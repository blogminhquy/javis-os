"""Keep Codex CLI on this machine up to date, so the ChatGPT plan's newest models show in Javis (2026-12-08).

The ChatGPT plan's model list comes from Codex itself (`codex_models.list_models` asks `codex app-server`), so a Codex
that is a few weeks old either misses the newest models or returns no list at all. The card then says "0 model" and
"Codex is probably too old, run npm i -g @openai/codex@latest", a command most owners have no terminal for. Codex does
not update itself when Javis runs it in the background, exactly like Claude Code (`claude_update`).

So Codex gets what Claude Code has: an update button on its card, a switch to update by itself, and a check against the
npm registry each time the Models page opens, which updates right away when a newer version is out.

How it updates, by where Codex came from:
- Homebrew: `brew upgrade codex`.
- Anything else: `npm install -g @openai/codex@latest`. When the global npm folder is not writable (Linux and macOS with
  Node installed by root, and the Docker image, where Codex sits in root's npm folder and Javis runs as `javis`), the
  same install goes to `~/.local` instead. `claude_cli.find_codex_cli` already looks at `~/.local/bin/codex` and runs
  the newest Codex it finds, so the new copy takes over without touching the old one. In Docker `~/.local` lives on the
  data volume (docker/entrypoint.sh), so the update survives an image update too.

Turned off by the switch on the card, or for good by JAVIS_CODEX_AUTO_UPDATE=0.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

import claude_cli
import claude_update
import config as cfgmod
import deploy_info
import localefmt
import npm_latest
import winproc

PACKAGE = "@openai/codex"
PERIOD_S = 24 * 3600
TIMEOUT_S = 300
TIMED_OUT = -9   # the return code `_run` gives a command that did not finish in time
SETTING_KEY = "codex_auto_update"   # under settings["model"]; the switch on the ChatGPT card of the Models page
_ENV = "JAVIS_CODEX_AUTO_UPDATE"
_OFF_VALUES = ("0", "false", "no", "off")
_STATE_FILE = "codex-update.json"
_RUN_LOCK = threading.Lock()   # one update at a time: the daily loop, the page-open check and the button


def env_off() -> bool:
    """JAVIS_CODEX_AUTO_UPDATE=0 forces the automatic update off, whatever the switch says."""
    return (os.environ.get(_ENV) or "").strip().lower() in _OFF_VALUES


def setting_on(cfg: dict | None = None) -> bool:
    """The saved switch. Missing or unreadable = on, like Claude Code's."""
    try:
        cfg = cfgmod.read_settings() if cfg is None else cfg
        return ((cfg or {}).get("model") or {}).get(SETTING_KEY, True) is not False
    except Exception:  # noqa: BLE001
        return True


def enabled(cfg: dict | None = None) -> bool:
    return not env_off() and setting_on(cfg)


def _state_path() -> Path:
    return Path(cfgmod.STATE_DIR) / _STATE_FILE


def read_state() -> dict:
    try:
        return json.loads(_state_path().read_text(encoding="utf-8")) or {}
    except Exception:  # noqa: BLE001
        return {}


def _write_state(d: dict) -> None:
    try:
        p = _state_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    except Exception:  # noqa: BLE001
        pass


def due(now: float | None = None) -> bool:
    """A day since the last attempt or the last daily look that found nothing newer (a failed attempt counts too, so
    a broken machine is not hammered)."""
    now = time.time() if now is None else now
    st = read_state()
    return (now - max(float(st.get("ts") or 0), float(st.get("checked_ts") or 0))) >= PERIOD_S


def mark_checked(now: float | None = None) -> None:
    """The daily pass looked and npm had nothing newer: remember it, so the next look is a day later, not an hour."""
    st = read_state()
    st["checked_ts"] = time.time() if now is None else now
    _write_state(st)


def installed_version(cli: str | None = None) -> str:
    """The version of the Codex Javis runs, "" when there is none or it cannot be read."""
    cli = cli or claude_cli.find_codex_cli()
    if not cli:
        return ""
    v = claude_cli._codex_version(cli)
    return ".".join(str(x) for x in v) if v else ""


def latest(fresh: bool = False) -> str:
    return npm_latest.latest(PACKAGE, fresh=fresh)


def _is_brew(cli: str) -> bool:
    try:
        real = os.path.realpath(cli).replace("\\", "/").lower()
    except Exception:  # noqa: BLE001
        real = str(cli).lower()
    if "/node_modules/" in real:
        return False      # npm installed it: with Homebrew's Node the global npm folder is /opt/homebrew/lib (#2675)
    return "/cellar/" in real or "/caskroom/" in real or "/homebrew/" in real or "/linuxbrew/" in real


def manual_command(cli: str | None = None) -> str:
    """The one command an owner can type when Javis cannot update Codex itself."""
    cli = cli or claude_cli.find_codex_cli()
    if cli and _is_brew(cli):
        return "brew upgrade codex"
    if deploy_info.deploy_mode() == "docker":
        return f"npm install -g --prefix ~/.local {PACKAGE}@latest"   # the image's own npm folder belongs to root
    return f"npm install -g {PACKAGE}@latest"


def _npm_command() -> list | None:
    """How to start npm. Windows runs npm-cli.js through node rather than npm.cmd (no cmd.exe in between)."""
    # claude_cli.tim_binary also looks in Node's usual folders: on Windows a Javis started before Node was installed
    # (the setup wizard installs Node, then starts Javis) keeps a PATH without it.
    npm = claude_cli.tim_binary("npm")
    if not npm:
        return None
    if os.name != "nt":
        return [npm]
    node = claude_cli.tim_binary("node")
    if node:
        cli = Path(node).parent / "node_modules" / "npm" / "bin" / "npm-cli.js"
        if cli.is_file():
            return [node, str(cli)]
    return [npm]


def user_prefix() -> Path:
    """Where Codex goes when the global npm folder is not writable: `~/.local` (bin in `~/.local/bin`)."""
    return Path.home() / ".local"


def _run(cmd: list, timeout: int = TIMEOUT_S) -> tuple:
    """(return code, output). Never raises."""
    env = dict(os.environ)
    env.setdefault("NPM_CONFIG_UPDATE_NOTIFIER", "false")
    env.setdefault("NPM_CONFIG_FUND", "false")
    env.setdefault("NPM_CONFIG_AUDIT", "false")
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, env=env, stdin=subprocess.DEVNULL, **winproc.kwargs_no_window())
        return r.returncode, ((r.stdout or "") + "\n" + (r.stderr or "")).strip()
    except subprocess.TimeoutExpired:
        return TIMED_OUT, localefmt.chu("quá 5 phút chưa xong", "not done after 5 minutes")
    except Exception as e:  # noqa: BLE001
        return -1, f"{type(e).__name__}: {e}"


def _new_copy(cmd: list, cli: str | None) -> str:
    """The Codex this install command wrote, "" when it cannot be told."""
    if "--prefix" in cmd:
        folder = user_prefix()
        for p in (folder / "bin" / "codex", folder / "codex.cmd"):
            if p.exists():
                return str(p)
        return ""
    return cli or claude_cli.find_codex_cli() or ""


def _why_not_running(path: str) -> str:
    """What the copy says when it cannot even print its version, "" when it runs (or there is nothing to ask)."""
    if not path:
        return ""
    rc, out = _run([path, "--version"], 30)
    return "" if rc == 0 or rc == TIMED_OUT else (out or f"exit {rc}")


def _no_permission(out: str) -> bool:
    low = (out or "").lower()
    return any(x in low for x in ("eacces", "eperm", "permission denied", "access is denied"))


def _busy(out: str) -> bool:
    """Windows: the Codex files are in use (a chat turn or a voice call runs Codex right now), npm cannot replace them."""
    low = (out or "").lower()
    return any(x in low for x in ("ebusy", "resource busy or locked", "being used by another process"))


def _short_error(out: str) -> str:
    """The line of npm or brew output that says what went wrong, not the path of the log file."""
    lines = [x.strip() for x in (out or "").splitlines() if x.strip()]
    useful = [x for x in lines if ("error" in x.lower() or "err!" in x.lower()) and "complete log" not in x.lower()]
    pick = useful[:2] or lines[-1:]
    return (" ".join(pick) or localefmt.chu("không rõ lỗi", "unknown error"))[:300]


def _install_cmds(cli: str | None) -> tuple:
    """([commands to try in order], error text when there is no way)."""
    if cli and _is_brew(cli):
        brew = shutil.which("brew")
        if brew:
            return [[brew, "upgrade", "codex"]], ""
    npm = _npm_command()
    if not npm:
        return [], localefmt.chu(
            "Máy chưa có npm (Node.js) nên Javis không tự cập nhật Codex được.",
            "This machine has no npm (Node.js), so Javis cannot update Codex by itself.")
    pkg = f"{PACKAGE}@latest"
    local = npm + ["install", "-g", "--prefix", str(user_prefix()), pkg]
    if deploy_info.deploy_mode() == "docker":
        return [local], ""   # the image's npm folder belongs to root; ~/.local is ours and on the data volume
    cmds = [npm + ["install", "-g", pkg]]
    if os.name != "nt":
        cmds.append(local)   # tried only when the first one had no permission
    return cmds, ""


def update(reason: str = "manual", target: str = "") -> dict:
    """Update Codex now. Never raises: every failure is in `error`, with `manual` (the command to type).

    `changed` = the version really moved, so the caller should read the model list again. `target` is the npm version
    the update aimed at, remembered so the page-open check does not retry the same version over and over."""
    now = time.time()
    with _RUN_LOCK:
        cli = claude_cli.find_codex_cli()
        before = installed_version(cli)
        cmds, why = _install_cmds(cli)
        rc, out = (-1, why) if not cmds else (0, "")
        for i, cmd in enumerate(cmds):
            rc, out = _run(cmd)
            if rc == 0 or not (i == 0 and len(cmds) > 1 and _no_permission(out)):
                break
        broken = _why_not_running(_new_copy(cmds[i], cli)) if rc == 0 and cmds and cmds[i][1:2] != ["upgrade"] else ""
        if broken:
            # npm calls an install fine when it could not fetch the package that holds the real program (#2706).
            rc, out = _run(cmds[i] + ["--force"])
            broken = _why_not_running(_new_copy(cmds[i], cli)) if rc == 0 else ""
            if broken:
                rc, out = 1, broken
        npm_latest.forget(PACKAGE)
        cli_after = claude_cli.find_codex_cli()
        after = installed_version(cli_after) or before
    res = {"ok": rc == 0, "from": before, "to": after, "changed": bool(after and after != before),
           "ts": now, "reason": reason, "for_latest": target, "path": cli_after or ""}
    if rc != 0:
        res["error"] = why or _short_error(out)
        if broken:
            res["error"] = localefmt.chu(f"Đã cài Codex mới nhưng bản đó không chạy được: {res['error']}",
                                         f"The new Codex was installed but does not run: {res['error']}")
        res["manual"] = manual_command(cli)
        if _busy(out):
            res["error"] = localefmt.chu(
                "Codex đang chạy (một lượt chat hoặc cuộc gọi) nên chưa thay được. Javis sẽ thử lại sau, hoặc bấm "
                "Cập nhật khi Codex rảnh.",
                "Codex is running right now (a chat turn or a call), so it cannot be replaced yet. Javis tries again "
                "later, or press Update once Codex is idle.")
            res["for_latest"] = ""   # in use is not a lasting failure: the page-open check may try this version again
    elif target and not res["changed"] and claude_update.older_than(after, target):
        # The install worked but the Codex Javis runs is still the old one: another copy comes first on this machine.
        res["ok"] = False
        res["error"] = localefmt.chu(
            f"Đã cài Codex mới nhưng Javis vẫn thấy bản {after} ở {cli_after}.",
            f"The new Codex was installed, but Javis still finds version {after} at {cli_after}.")
        res["manual"] = manual_command(cli)
    _write_state(res)
    return res
