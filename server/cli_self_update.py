"""Update buttons and switches for the two plan CLIs that update themselves: Grok Build and Antigravity (2026-12-14).

Claude Code and Codex have a card box on the Models page (version, a daily-update switch, an Update button) since
2026-12-08 (cli_updates.py, codex_update.py). Grok Build and Antigravity had none:

- Grok Build (`grok`) never moved at all. Javis turns the CLI's own updater off for every turn (GROK_DISABLE_AUTOUPDATER,
  grok_cli._grok_env), because an updater cutting in mid-turn corrupts the answer stream on a VPS or in a container. Nothing
  else ever ran `grok update`, so a machine kept the version it was installed with, and new Grok models never reached
  the model picker.
- Antigravity (`agy`) is updated once a day by agy_update.py (0.137.0), but only an environment variable could turn it
  off, the card never said which version runs or what the last try did, and there was no way to update right away when a
  new model is announced.

Both CLIs update themselves with one command, `<cli> update`, and neither has a registry Javis can ask for the newest
version (Claude Code and Codex are on npm). So the card shows the installed version and the last try, the switch turns
the daily try on or off, and the button runs it now. The update runs apart from any chat turn, so the reason the Grok
updater is off during turns does not apply here.

Antigravity keeps agy_update.py for the run itself and its state file (agy-update.json, Vietnamese keys); this module
reads it in the same English shape as Grok's own state (grok-update.json).
"""
from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from pathlib import Path

import config as cfgmod
import localefmt

NAMES = ("grok", "agy")
PERIOD_S = 24 * 3600
TIMEOUT_S = 300
SETTING_KEYS = {"grok": "grok_auto_update", "agy": "agy_auto_update"}   # under settings["model"]
_ENV = {"grok": "JAVIS_GROK_AUTO_UPDATE", "agy": "JAVIS_AGY_AUTO_UPDATE"}
_OFF_VALUES = ("0", "false", "no", "off")
_GROK_STATE = "grok-update.json"
_LOCKS = {n: threading.Lock() for n in NAMES}   # one update at a time per CLI: the daily loop and the button
# Models page provider id of each CLI, for the model list cache the server drops after a version change.
PROVIDER = {"grok": "grok-cli", "agy": "antigravity-cli"}


def env_off(name: str) -> bool:
    """JAVIS_GROK_AUTO_UPDATE=0 / JAVIS_AGY_AUTO_UPDATE=0 force the daily update off, whatever the switch says."""
    return (os.environ.get(_ENV[name]) or "").strip().lower() in _OFF_VALUES


def setting_on(name: str, cfg: dict | None = None) -> bool:
    """The saved switch on the card. Missing or unreadable = on, like Claude Code's and Codex's."""
    try:
        cfg = cfgmod.read_settings() if cfg is None else cfg
        return ((cfg or {}).get("model") or {}).get(SETTING_KEYS[name], True) is not False
    except Exception:  # noqa: BLE001
        return True


def enabled(name: str, cfg: dict | None = None) -> bool:
    return not env_off(name) and setting_on(name, cfg)


def find(name: str) -> str:
    if name == "grok":
        import grok_cli
        return grok_cli.find_grok_cli() or ""
    import antigravity_cli
    return antigravity_cli.find_antigravity_cli() or ""


def version(cli: str) -> str:
    """`<cli> --version` as x.y.z, "" when it cannot be read (the same reader Claude Code and agy_update use)."""
    import claude_update
    return claude_update.phien_ban(cli)


def manual_command(name: str) -> str:
    """The one command an owner can type on the machine when the button cannot update the CLI."""
    return "grok update" if name == "grok" else "agy update"


# ---- State of the last try ----

def _grok_state_path() -> Path:
    return Path(cfgmod.STATE_DIR) / _GROK_STATE


def _write_grok_state(d: dict) -> None:
    try:
        p = _grok_state_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    except Exception:  # noqa: BLE001
        pass


_AGY_REASONS = {"tu_dong": "auto", "tay": "manual"}


def _from_agy(d: dict) -> dict:
    """agy_update's result or state (Vietnamese keys) in this module's shape."""
    d = d or {}
    out = {"ok": bool(d.get("ok")), "from": str(d.get("truoc") or ""), "to": str(d.get("sau") or ""),
           "changed": bool(d.get("doi")), "ts": float(d.get("ts") or 0),
           "reason": _AGY_REASONS.get(str(d.get("ly_do") or ""), str(d.get("ly_do") or ""))}
    if d.get("error"):
        out["error"] = str(d["error"])
    return out


def read_state(name: str) -> dict:
    """The last try: {ok, from, to, changed, ts, reason, error?}. {} when none ran yet."""
    if name == "agy":
        import agy_update
        st = agy_update.doc_trang_thai()
        return _from_agy(st) if st else {}
    try:
        return json.loads(_grok_state_path().read_text(encoding="utf-8")) or {}
    except Exception:  # noqa: BLE001
        return {}


def due(name: str, now: float | None = None) -> bool:
    """A day since the last try (a failed try counts too, so a broken machine is not hammered)."""
    now = time.time() if now is None else now
    return (now - float(read_state(name).get("ts") or 0)) >= PERIOD_S


# ---- The update itself ----

def _run_grok_update(cli: str) -> tuple:
    """(return code, output) of `grok update`. Never raises.

    The CLI's updater is what this runs, so the variable Javis sets to keep it quiet during turns is left out here."""
    env = dict(os.environ)
    env.pop("GROK_DISABLE_AUTOUPDATER", None)
    try:
        import winproc
        extra = winproc.kwargs_no_window()
    except Exception:  # noqa: BLE001
        extra = {}
    try:
        r = subprocess.run([cli, "update"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=TIMEOUT_S, env=env, stdin=subprocess.DEVNULL, **extra)
        return r.returncode, ((r.stdout or "") + "\n" + (r.stderr or "")).strip()
    except subprocess.TimeoutExpired:
        return -1, localefmt.chu("quá 5 phút chưa xong", "not done after 5 minutes")
    except Exception as e:  # noqa: BLE001
        return -1, f"{type(e).__name__}: {e}"


def _last_line(out: str) -> str:
    lines = [x.strip() for x in (out or "").splitlines() if x.strip()]
    return (lines[-1] if lines else localefmt.chu("không rõ lỗi", "unknown error"))[:300]


def _update_grok(reason: str) -> dict:
    now = time.time()
    cli = find("grok")
    if not cli:
        return {"ok": False, "error": localefmt.chu("Chưa thấy Grok Build CLI trên máy.",
                                                    "Grok Build CLI was not found on this machine."),
                "manual": manual_command("grok")}
    before = version(cli)
    rc, out = _run_grok_update(cli)
    after = version(find("grok") or cli) or before
    res = {"ok": rc == 0, "from": before, "to": after, "changed": bool(after and after != before),
           "ts": now, "reason": reason}
    if rc != 0:
        res["error"] = _last_line(out)
        res["manual"] = manual_command("grok")
    else:
        try:
            import grok_cli
            grok_cli._HELP_CACHE["ts"] = 0.0   # a new version may know new flags: read `grok --help` again
        except Exception:  # noqa: BLE001
            pass
    _write_grok_state(res)
    return res


def run_agy(reason_vi: str) -> dict:
    """agy_update.cap_nhat under this module's lock, so the daily loop and the button never run two `agy update`."""
    import agy_update
    with _LOCKS["agy"]:
        return agy_update.cap_nhat(reason_vi)


def update(name: str, reason: str = "manual") -> dict:
    """Update this CLI now. Never raises: a failure is in `error`, with `manual` (the command to type).

    `changed` = the version really moved, so the caller should read the model list again."""
    if name == "grok":
        with _LOCKS["grok"]:
            return _update_grok(reason)
    res = _from_agy(run_agy({"auto": "tu_dong", "manual": "tay"}.get(reason, reason)))
    if not res["ok"]:
        res["manual"] = manual_command("agy")
    return res


def info(name: str) -> dict:
    """What the card shows: found, installed version, the switch, the last try and the command to type."""
    cli = find(name)
    last = read_state(name)
    if last and last.get("ok") is False and not last.get("manual"):
        last["manual"] = manual_command(name)   # agy_update's state keeps no command: the card shows one to type
    return {"found": bool(cli), "installed": version(cli) if cli else "", "auto": setting_on(name),
            "auto_env_off": env_off(name), "last": last, "manual": manual_command(name)}
