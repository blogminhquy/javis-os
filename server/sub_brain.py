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
- What a turn reads from the main brain goes through `readable_parent` (D10, 2026-12-17): the owner, the owner's
  background work and a customer bot the owner set up read it as before; a signed-in account that is not the owner
  reads it only while it may open the main brain itself (access.brain_allowed). A grant of a sub brain alone never
  opens its main brain; the account's OWN Sub Brain does (own_sub_brain.py, 2026-12-18), read-only, through that
  view. `parent_root` stays the structure (which brain a folder is drawn under), for listing, forks and the checks
  before a brain is created or removed.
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
    brain itself, or is a sub brain in turn).

    Only a brain of the list has a main brain: `root` must sit in BRAINS_DIR, directly or through a link there, and
    the main brain is always `BRAINS_DIR/<name>`. A folder elsewhere that names a parent (a default brain kept outside
    BRAINS_DIR, a copied key) is a main brain, so the key can never make a turn read an unrelated sibling folder."""
    name = declared_parent(root)
    if not name:
        return None
    base = _brains_dir()
    me = Path(str(root))
    try:
        if not _listed(me, base):
            return None
        main = base / name
        if not main.is_dir() or main.resolve() == me.resolve():
            return None
    except OSError:
        return None
    if declared_parent(main):
        return None
    return main


def _brains_dir() -> Path:
    """BRAINS_DIR as main.py reads it."""
    return Path(os.getenv("BRAINS_DIR") or Path(__file__).resolve().parent.parent / "brains")


def _listed(me: Path, base: Path) -> bool:
    """Is `me` a brain of the list: a folder directly in `base` (as written or resolved), or the target of a link there.
    The link scan runs only for a path that is neither, so the usual case costs two comparisons."""
    base_r = base.resolve()
    if me.parent.resolve() == base_r:
        return True
    target = me.resolve()
    if target.parent == base_r:
        return True
    if not base.is_dir():
        return False
    for entry in base.iterdir():
        if entry.is_symlink() and entry.resolve() == target:
            return True
    return False


def _acting_account() -> str:
    """The account acting now when it is not the owner: its id; identity.NO_ACCOUNT for a turn stamped with nobody;
    "" for the owner, for a turn that names no account (a customer bot's) and for the server working on its own. The
    turn the server bound wins over the request or socket being served."""
    import identity
    import turn_context
    turn = turn_context.current()
    if isinstance(turn, dict):
        return identity.turn_account(turn)
    p = identity.connection()
    if p is None or not p.known or p.is_owner:
        return ""
    return p.user_id


def readable_parent(root, account=None) -> Optional[Path]:
    """`parent_root`, for READING the main brain on behalf of whoever is acting (or of `account` when given): None when
    that is an account other than the owner which may not open the main brain. Every read of the main brain from a sub
    brain asks this: its notes, memory, wiki, agents, skills and workflows."""
    main = parent_root(root)
    if main is None:
        return None
    who = _acting_account() if account is None else str(account or "")
    if not who:
        # The work of the brain itself could name another brain as its main brain (brain_wall.py).
        import brain_wall
        return main if not brain_wall.held() or brain_wall.parent_ok(root) else None
    try:
        import access
        import identity
        import own_sub_brain
        # The account's own Sub Brain reads its main brain read-only through the Sub Brain view (own_sub_brain.py,
        # 2026-12-18): the owner chose that main brain when making it. Opening the main brain itself still needs a grant.
        if access.account_open(who) and own_sub_brain.is_own_root(who, root):
            # A main brain that is still someone else's private Sub Brain (own_sub_brain.claimed, 2026-12-20) is never
            # read through, not even from the account's own Sub Brain.
            # An administrator looking at that person's screen (account_view.py) reads it only when it is open to them.
            by = identity.held_viewer(who)
            if by and not access.brain_allowed(by, main.name):
                return None
            return main if own_sub_brain.claimed_by_name(main.name) in ("", who) else None
        return main if access.brain_allowed(who, main.name) else None
    except Exception:  # noqa: BLE001 - a check that cannot answer opens nothing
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
    name = _clean_folder(main_folder)
    with brain_label.file_lock(root):
        d = _read(root)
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
    import brain_wall
    brain_wall.accept_parent(root)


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
