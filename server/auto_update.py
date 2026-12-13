"""Opt-in automatic Javis update for git installs (2026-12-12).

Off by default: the Update button stays the only way an update starts until the owner turns the switch on in
Settings. When on, main.py asks `should_start` every half hour and, on a yes, runs the same code as the button
(stash, merge, install, restart, health check, automatic rollback).

Each release is tried automatically ONCE. A release whose merge fails on this machine (local commits, a file in the
way) would otherwise restart Javis every half hour for nothing; after one failed try it waits for the owner to press
Update, or for the next release.

Docker installs are not handled here: they have JAVIS_AUTO_UPDATE (Watchtower), see docs/16-cau-hinh-env.md.
"""
import json
import time
from pathlib import Path

FILE_NAME = "auto_update.json"
CHECK_EVERY_S = 1800
FIRST_CHECK_S = 600
GIT_MODES = ("native", "windows")


def _path(state_dir) -> Path:
    return Path(state_dir) / FILE_NAME


def read(state_dir) -> dict:
    """{"enabled": bool, "tried": version or "", "tried_at": epoch or 0}. A missing or broken file reads as off."""
    try:
        data = json.loads(_path(state_dir).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    return {"enabled": data.get("enabled") is True,
            "tried": str(data.get("tried") or ""),
            "tried_at": int(data.get("tried_at") or 0)}


def _write(state_dir, data: dict) -> None:
    path = _path(state_dir)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as f:
        f.write(json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"))
    tmp.replace(path)


def set_enabled(state_dir, on: bool) -> dict:
    """Save the switch. Turning it on forgets the last tried release, so that release gets one fresh try."""
    data = read(state_dir)
    data["enabled"] = bool(on)
    if on:
        data["tried"], data["tried_at"] = "", 0
    _write(state_dir, data)
    return data


def mark_tried(state_dir, version: str) -> None:
    data = read(state_dir)
    data["tried"], data["tried_at"] = str(version or ""), int(time.time())
    _write(state_dir, data)


def should_start(state: dict, mode: str, newer: bool, latest: str, busy: bool = False) -> tuple:
    """(start now, reason code). Reason: off | not_git | no_update | tried | busy | go."""
    if not state.get("enabled"):
        return False, "off"
    if mode not in GIT_MODES:
        return False, "not_git"
    if not latest or not newer:
        return False, "no_update"
    if state.get("tried") == latest:
        return False, "tried"
    if busy:
        return False, "busy"
    return True, "go"
