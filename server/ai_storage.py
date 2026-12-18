"""Measure local AI storage. Codex maintenance runs separately."""
from __future__ import annotations

import os
from pathlib import Path

import plan_accounts

# Decimal MB. Users who set the existing GB limit keep that setting (including zero).
TARGETS = {"sessions": ("LOG", 1000), "database": ("DB", 2000),
           "images": ("IMAGES", 300), "cache": ("CACHE", 500)}


def limit(key, default):
    try:
        v = float(os.getenv(f"JAVIS_{key}_MB", str(default)))
        if not (0 <= v < 1e10):
            raise ValueError
    except ValueError:
        v = default
    return int(v * 1_000_000)


def log_cap(existing):
    if not existing or os.getenv("JAVIS_CODEX_LOG_MAX_GB", "").strip():
        return existing
    return min(existing, limit("CODEX_LOG", 1000) or existing)


def homes():
    """Only known CLI data roots. Never walk HOME for Antigravity."""
    accounts = plan_accounts.root()
    try:
        extra = [d for d in accounts.iterdir() if not d.is_symlink() and d.is_dir()]
    except OSError:
        extra = []
    seen = set()
    for provider, kind in plan_accounts.KIND.items():
        roots = [plan_accounts.default_home(provider)] + [d / kind for d in extra]
        for root in roots:
            if kind == "agy":
                root = root / ".gemini"
            # docker/entrypoint.sh persists these exact roots outside HOME.
            if kind in ("agy", "grok") and root.is_symlink():
                mapped = Path(os.getenv("JAVIS_HOME_PERSIST") or "/data/home") / root.name
                try:
                    if root.readlink() != mapped:
                        continue
                except OSError:
                    continue
                root = mapped
            if kind == "agy":
                if root.is_symlink():
                    continue
                root = root / "antigravity-cli"
            if root.is_dir() and not root.is_symlink() and root not in seen:
                seen.add(root)
                yield kind, root


def parts(kind, root, walk, special, existing):
    if kind != "codex":
        special.add(root)
        yield "total", walk.size(root)[0], limit(kind.upper(), 2000)
        return
    dirs = {"sessions": ["sessions", "archived_sessions"], "images": ["generated_images"],
            "cache": ["cache"], "database": []}
    try:
        dirs["database"] = [f.name for f in root.iterdir()
                            if f.name.endswith((".sqlite", ".sqlite-wal", ".sqlite-shm"))]
    except OSError:
        walk.partial = True
    for key, names in dirs.items():
        env, default = TARGETS[key]
        cap = log_cap(existing) if key == "sessions" else limit("CODEX_" + env, default)
        paths = [root / name for name in names]
        special.update(paths)  # Extra accounts are already inside STATE_DIR.
        yield key, sum(walk.size(path)[0] for path in paths), cap
    rollbacks = [root / ".javis-codex-rollback", root / ".javis-codex-rollback-previous"]
    special.update(rollbacks)
    yield "rollback", sum(walk.size(path)[0] for path in rollbacks), 0


def measure(walk, special: set[Path], existing):
    """One over-budget account cannot borrow another's allowance."""
    groups = {}
    for kind, root in homes():
        for key, size, cap in parts(kind, root, walk, special, existing):
            if not size:
                continue
            group = groups.setdefault(kind, {"size": 0, "parts": {}, "over": []})
            group["size"] += size
            part = group["parts"].setdefault(key, {"size": 0, "limit": cap, "accounts": 0})
            part["accounts"] += 1
            part["size"] += size
            if cap and size > cap and key not in group["over"]:
                group["over"].append(key)
    return groups
