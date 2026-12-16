"""Sub Brains (F1, 2026-12-16): a brain that lives under a main brain.

On disk a sub brain is an ordinary brain folder in BRAINS_DIR, next to its main brain, so every address built on a
brain folder (sessions, loops, reminders, bots, git backup, `/brains/<folder>/...` links) works for it unchanged. What
makes it a sub brain is one key in its own `Javis/brain.json` (the file that holds its display name, brain_label.py):
`"parent": "<folder of the main brain>"`. The key travels with the git backup, so every synced machine nests it the
same way, and the dashboard only draws it under its main brain.

What a sub brain gets from its main brain is read-only: the main brain's notes and its memory are read when a turn needs
them, its agents, skills and workflows are shared. Everything written in a sub brain lands in the sub brain.

The rules kept here, so every caller agrees on them:
- One level only. A main brain is a brain without a parent; a brain that names a parent which is itself a sub brain,
  or a folder that does not exist, is treated as a main brain (`parent_root` gives None), never as a chain.
- The parent is a sibling folder named by its folder name, never a path, so a key copied from another machine cannot
  point outside BRAINS_DIR.
- The default brain is never a sub brain, and a main brain that still has sub brains is never made one.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

import brain_label

KEY = "parent"


def _read(root) -> dict:
    try:
        d = json.loads((Path(root) / brain_label.FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _clean_folder(name) -> str:
    """A folder name that can only be a sibling: no separator, no '.' or '..', nothing hidden."""
    s = str(name or "").strip()
    if not s or s in (".", "..") or s.startswith(".") or "/" in s or "\\" in s or ":" in s or "\x00" in s:
        return ""
    return s


def declared_parent(root) -> str:
    """The parent folder name written in the brain's own file, checked or not ("" when none)."""
    return _clean_folder(_read(root).get(KEY))


def parent_root(root) -> Optional[Path]:
    """The main brain of `root`, or None when `root` is a main brain (no parent, or a parent that is missing, is the
    brain itself, or is a sub brain in turn)."""
    name = declared_parent(root)
    if not name:
        return None
    # Built next to `root` as written, not resolved: a brain in the list may be a link to another drive, and its main
    # brain is still the folder of that name beside it in BRAINS_DIR. A caller that resolved such a root first gets
    # the main brain from BRAINS_DIR instead (`_listed_main`), never a folder of that name beside the link target.
    me = Path(str(root))
    main = me.parent / name
    try:
        if not main.is_dir():
            main = _listed_main(me, name)
            if main is None:
                return None
        if main.resolve() == me.resolve():
            return None
    except OSError:
        return None
    if declared_parent(main):
        return None
    return main


def _brains_dir() -> Path:
    """BRAINS_DIR as main.py reads it."""
    return Path(os.getenv("BRAINS_DIR") or Path(__file__).resolve().parent.parent / "brains")


def _listed_main(me: Path, name: str) -> Optional[Path]:
    """`BRAINS_DIR/<name>` when `me` is a resolved brain that is listed in BRAINS_DIR through a link, else None."""
    base = _brains_dir()
    main = base / name
    if not main.is_dir():
        return None
    try:
        target = me.resolve()
        for entry in base.iterdir():
            if entry.is_symlink() and entry.resolve() == target:
                return main
    except OSError:
        return None
    return None


def is_sub(root) -> bool:
    return parent_root(root) is not None


def children(brains_dir, main_folder) -> list:
    """Folder names of the sub brains whose main brain is `main_folder`, by folder name."""
    want = _clean_folder(main_folder)
    out = []
    if not want:
        return out
    try:
        entries = sorted(Path(brains_dir).iterdir(), key=lambda x: x.name.lower())
    except OSError:
        return out
    for p in entries:
        if not p.is_dir() or p.name.startswith(".") or p.name == want:
            continue
        if declared_parent(p) == want and parent_root(p) is not None:
            out.append(p.name)
    return out


def write_parent(root, main_folder) -> None:
    """Record (or, with "", remove) the main brain in the brain's own file. Other keys, such as the display name, are
    kept. The caller checks the rules first (`check_parent`)."""
    p = Path(str(root)) / brain_label.FILE
    d = _read(root)
    name = _clean_folder(main_folder)
    if name:
        d[KEY] = name
    else:
        d.pop(KEY, None)
    if d:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, p)
    elif p.exists():
        p.unlink()


def check_parent(brains_dir, main_folder) -> str:
    """Why `main_folder` cannot be a main brain for a new sub brain ("" when it can): "invalid" (not a folder name),
    "missing" (no such brain) or "nested" (it is a sub brain itself)."""
    name = _clean_folder(main_folder)
    if not name:
        return "invalid"
    main = Path(brains_dir) / name
    if not main.is_dir():
        return "missing"
    if parent_root(main) is not None:
        return "nested"
    return ""


def main_memory_text(main) -> str:
    """The MEMORY.md index of a main brain, read as it is (the canonical `memory/`, else the legacy `Memory/`). Never
    creates anything there: a sub brain only reads its main brain."""
    for folder in ("memory", "Memory"):
        try:
            return (Path(str(main)) / folder / "MEMORY.md").read_text(encoding="utf-8")
        except OSError:
            continue
    return ""
