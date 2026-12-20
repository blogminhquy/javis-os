"""An account's own Sub Brain (D11 core, 2026-12-18): a Sub Brain (sub_brain.py, F1) that belongs to one account.

Every signed-in account that is not the owner can have its own Sub Brain of a main brain. It needs no grant from the
permission provider: the account opens it, writes in it, and reads its main brain read-only through it. Sub Brains are
a core feature, so when the plugin that manages people goes away the folders stay on disk and the owner opens them like
any other brain.

Where ownership is kept. One key in the Sub Brain's own `Javis/brain.json`, next to `parent` (sub_brain.py) and the
display name (brain_label.py):

    "account": {"id": "<account id>", "since": <the account's `created` time in accounts.py>}

- `Javis/` is never written by an account's turn (mcp_hub keeps it for the owner), so only the owner, the owner's own
  work and this module change the key.
- The key travels with the git backup like the rest of the file. `since` ties it to one account record, not to the id
  alone: ids are sign-in names and can be taken again, so an account created later with the same id (here after a
  removal, or on another machine the backup syncs to) never owns it, even if the key was never released.
- Ownership holds only for a Sub Brain of the brain list: a folder in BRAINS_DIR with a main brain
  (sub_brain.parent_root). A key on a main brain, or on a folder whose main brain is gone, owns nothing.

What ownership gives (access.brain_allowed, access.brain_writable, sub_brain.readable_parent):
- the account opens and writes its own Sub Brain while it is open (access.account_open: active, and a permission
  provider installed), without asking the provider for a grant; with no provider installed it opens nothing (D12);
- its main brain is read through the Sub Brain view (notes, distilled memory, wiki, shared agents, skills and
  workflows), never written, and the owner's private folders of it (mcp_hub.account_private_rel) stay closed. Opening
  the main brain itself in a chat still needs the provider's grant. The owner picks the main brain when making the Sub
  Brain, so that choice is the consent to share the main brain's knowledge with that account;
- the protections of every account's turn still apply inside it: no writes to memory/, skills/, agents/, workflows/,
  plugins/, Javis/ or instruction files.

Privacy (owner decision 2026-12-20, replacing the 2026-12-18 rule that let another account read it with a brain grant):
an account's own Sub Brain is private to that account and the install owner. No other account opens, reads or writes
it, whatever the permission provider answers: access.brain_allowed and access.brain_writable refuse it before the
provider is asked, and every read path for an account (its chat and linked channels, the brain picker, teams, the hub's
file, search and wiki tools, reads of a main brain through a Sub Brain) goes through those two. The refusal follows the
key as written (`claimed_by_name`), checked or not: a key that no longer gives its account anything (its main brain
removed, a backup on a machine where that account record is not the same) still keeps everyone but the owner out. In
doubt, private. Releasing the key (`release`, `release_account`) is what makes the folder an ordinary Sub Brain of the
owner that the provider may grant. The provider's brain question says which kind of brain it is about (`describe`), so
a provider rule such as "brains created later are readable" can tell a Sub Brain from a main brain.

Removing an account releases its Sub Brains (`release_account`, from accounts._forget_everywhere): the folders stay and
become ordinary Sub Brains of the owner. A locked account keeps its Sub Brain untouched and simply cannot open it.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Callable, Optional

import brain_label
import sub_brain

KEY = "account"
_NAME_MAX = 60

_lock = threading.Lock()
# Set by main.py: `scaffold(root)` seeds the standard folders of a new brain, `changed()` re-reads the brain folders.
_hooks: dict = {"scaffold": None, "changed": None}


class OwnSubBrainError(ValueError):
    """`code` says what was refused; the caller words it for the screen. One of: unknown_account, invalid (not a main
    brain folder name), missing (no such main brain), nested (that brain is a Sub Brain itself), no_name (no folder
    name could be made)."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def set_hooks(scaffold: Optional[Callable] = None, changed: Optional[Callable] = None) -> None:
    if scaffold is not None:
        _hooks["scaffold"] = scaffold
    if changed is not None:
        _hooks["changed"] = changed


def _brains_dir(brains_dir=None) -> Path:
    return Path(str(brains_dir)) if brains_dir else sub_brain._brains_dir()


def _read(root) -> dict:
    try:
        d = json.loads((Path(str(root)) / brain_label.FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _write_key(root, value) -> None:
    """Set (or, with None, remove) the ownership key, keeping every other key of the file."""
    p = Path(str(root)) / brain_label.FILE
    with brain_label.file_lock(root):
        d = _read(root)
        if value is None:
            if KEY not in d:
                return
            d.pop(KEY, None)
        else:
            d[KEY] = value
        if d:
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_name(p.name + ".tmp")
            tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            os.replace(tmp, p)
        elif p.exists():
            p.unlink()
    forget()


def declared(root) -> tuple:
    """(account id, since) as written in the brain's own file, checked or not; ("", 0.0) when none."""
    import identity
    raw = _read(root).get(KEY)
    if not isinstance(raw, dict):
        return "", 0.0
    uid = identity.clean_user_id(raw.get("id"))
    try:
        since = float(raw.get("since") or 0)
    except (TypeError, ValueError):
        since = 0.0
    if not uid or uid == identity.OWNER_ID:
        return "", 0.0
    return uid, since


def owner_of(root) -> str:
    """The account that owns this Sub Brain, "" when none: the key names an account that exists now, was created at the
    time the key records, and the folder is a Sub Brain of the brain list. Whether the account is active is the
    caller's question (access.account_open)."""
    try:
        uid, since = declared(root)
        if not uid:
            return ""
        import accounts
        rec = accounts.get(uid)
        if not rec or float(rec.get("created") or 0) != since:
            return ""
        if sub_brain.parent_root(root) is None:
            return ""
        return uid
    except Exception:  # noqa: BLE001 - in doubt, nobody owns it
        return ""


def _root_of_name(name, brains_dir=None) -> Optional[Path]:
    """BRAINS_DIR/<name> for a brain list entry name, None for anything that is not a plain folder name."""
    clean = sub_brain._clean_folder(name)
    if not clean or clean != str(name or ""):
        return None
    return _brains_dir(brains_dir) / clean


def owner_of_name(name, brains_dir=None) -> str:
    """`owner_of` for a brain named by its entry in the brain list (the name grants are asked by)."""
    root = _root_of_name(name, brains_dir)
    if root is None:
        return ""
    try:
        if not root.is_dir():
            return ""
    except OSError:
        return ""
    return owner_of(root)


def claimed_by_name(name, brains_dir=None) -> str:
    """The account id the ownership key of the brain named `name` (its entry in the brain list) declares, checked or
    not; "" when none. This, not `owner_of`, is what keeps other accounts out (access.brain_allowed, 2026-12-20): a key
    that no longer holds still marks the folder as someone's private Sub Brain until it is released."""
    root = _root_of_name(name, brains_dir)
    if root is None:
        return ""
    try:
        if not root.is_dir():
            return ""
    except OSError:
        return ""
    return declared(root)[0]


def describe(name, brains_dir=None) -> dict:
    """What a permission provider is told about the brain named `name` besides its name (2026-12-20):
    `brain_kind`: "sub" for a Sub Brain of the brain list (sub_brain.parent_root), else "main";
    `sub_brain_of`: the account whose own Sub Brain it is (`claimed_by_name`), "" for every other brain."""
    root = _root_of_name(name, brains_dir)
    kind = "main"
    try:
        if root is not None and root.is_dir() and sub_brain.parent_root(root) is not None:
            kind = "sub"
    except OSError:
        pass
    return {"brain_kind": kind, "sub_brain_of": claimed_by_name(name, brains_dir)}


def _usable(user_id) -> bool:
    """The account is open (access.account_open: active, and a permission provider installed). Without a provider no
    account acts at all (D12), its own Sub Brain included."""
    import access
    import identity
    uid = identity.clean_user_id(user_id)
    return bool(uid) and uid != identity.OWNER_ID and access.account_open(uid)


def is_own(user_id, name, brains_dir=None) -> bool:
    """Is the brain named `name` (its entry in the brain list) the own Sub Brain of this open account."""
    import identity
    uid = identity.clean_user_id(user_id)
    return bool(uid) and owner_of_name(name, brains_dir) == uid and _usable(uid)


def is_own_root(user_id, root) -> bool:
    """`is_own` for a brain folder given as a path (as written, a link, or resolved)."""
    import identity
    uid = identity.clean_user_id(user_id)
    return bool(uid) and owner_of(root) == uid and _usable(uid)


def _entry(p: Path) -> dict:
    main = sub_brain.parent_root(p)
    return {"folder": p.name, "label": brain_label.display(p), "parent": main.name if main is not None else "",
            "path": str(p)}


# find() answers, kept briefly (a new chat of an account asks, and without this every brain.json is parsed each time).
# Key: (brains dir, account, main brain). An answer holds while the brains folder and every brain.json in it keep their
# mtimes, and never longer than FIND_TTL_S (an account record changed by hand). Writes here call `forget`.
FIND_TTL_S = 5.0
_found: dict = {}
_found_lock = threading.Lock()


_found_gen = [0]   # bumped by forget(): an answer computed across a forget() is never kept


def forget() -> None:
    """Drop every kept find() answer (after a write of an ownership key, a create, a release)."""
    with _found_lock:
        _found.clear()
        _found_gen[0] += 1


def _signature(base: Path) -> tuple:
    """What a kept answer depends on: the brains folder's mtime and each visible entry's brain.json mtime."""
    try:
        parts = [base.stat().st_mtime_ns]
        with os.scandir(base) as it:
            for e in it:
                if e.name.startswith("."):
                    continue
                try:
                    parts.append((e.name, (Path(e.path) / brain_label.FILE).stat().st_mtime_ns))
                except OSError:
                    parts.append((e.name, 0))
    except OSError:
        return ()
    return tuple(sorted(parts[1:], key=lambda x: x[0])) + (parts[0],)


def find(user_id, parent=None, brains_dir=None) -> list:
    """The own Sub Brains of an account, by folder name, each {"folder", "label", "parent", "path"}. With `parent`, only
    those under that main brain. The account need not be active (the owner looks at a locked account's too)."""
    import identity
    uid = identity.clean_user_id(user_id)
    if not uid or uid == identity.OWNER_ID:
        return []
    want = sub_brain._clean_folder(parent) if parent else ""
    base = _brains_dir(brains_dir)
    key = (str(base), uid, want)
    sig = _signature(base)
    now = time.monotonic()
    with _found_lock:
        hit = _found.get(key)
        gen = _found_gen[0]
    if hit is not None and hit[0] == sig and 0 <= now - hit[1] < FIND_TTL_S:
        return [dict(x) for x in hit[2]]
    out = _find(uid, want, base)
    with _found_lock:
        # A key written while this answer was computed (same mtime tick) would leave it stale: keep it only when no
        # forget() ran in between.
        if gen == _found_gen[0]:
            if len(_found) > 256:
                _found.clear()
            _found[key] = (sig, now, [dict(x) for x in out])
    return out


def _find(uid, want, base: Path) -> list:
    out = []
    try:
        entries = sorted(base.iterdir(), key=lambda x: x.name.lower())
    except OSError:
        return out
    for p in entries:
        try:
            if p.name.startswith(".") or not p.is_dir():
                continue
        except OSError:
            continue
        if declared(p)[0] != uid or owner_of(p) != uid:
            continue
        item = _entry(p)
        if want and item["parent"] != want:
            continue
        out.append(item)
    return out


def _folder_name(name) -> str:
    """A folder name for a new brain made from a display name, as main._safe_brain_name makes one."""
    s = str(name or "").strip().strip(".")
    s = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "", s)
    s = s[:_NAME_MAX].strip()
    return sub_brain._clean_folder(s)


def _free_folder(base: Path, wanted: str) -> str:
    """`wanted`, or `wanted 2`, `wanted 3`... : the first that is neither a folder nor another brain's display name."""
    for n in range(1, 1000):
        cand = wanted if n == 1 else f"{wanted[:_NAME_MAX - 1 - len(str(n))]} {n}"
        cand = sub_brain._clean_folder(cand.strip())
        if not cand:
            continue
        if os.path.lexists(base / cand) or brain_label.taken_by(base, cand):
            continue
        return cand
    return ""


def create(user_id, parent, name="", brains_dir=None) -> dict:
    """Make the own Sub Brain of an account under the main brain `parent` (a folder name in BRAINS_DIR), or hand back
    the one it already has there. Returns {"folder", "label", "parent", "path", "created"}.

    The folder is named after the account (`name` when given, else its display name, else its id), made unique among
    the brain folders and the brains' display names. The account must exist; a locked one may get one too (it waits).
    Raises OwnSubBrainError."""
    import accounts
    import identity
    uid = identity.clean_user_id(user_id)
    rec = accounts.get(uid) if uid and uid != identity.OWNER_ID else None
    if not rec:
        raise OwnSubBrainError("unknown_account")
    base = _brains_dir(brains_dir)
    why = sub_brain.check_parent(base, parent)
    if why:
        raise OwnSubBrainError(why)
    main = sub_brain._clean_folder(parent)
    with _lock:
        have = find(uid, main, base)
        if have:
            return {**have[0], "created": False}
        wanted = _folder_name(name) or _folder_name(rec.get("name")) or _folder_name(uid)
        folder = _free_folder(base, wanted) if wanted else ""
        if not folder:
            raise OwnSubBrainError("no_name")
        root = base / folder
        root.mkdir(parents=True)
        try:
            scaffold = _hooks.get("scaffold")
            if scaffold is not None:
                scaffold(root)
            else:
                (root / "Javis").mkdir(parents=True, exist_ok=True)
            sub_brain.write_parent(root, main)
            _write_key(root, {"id": uid, "since": float(rec.get("created") or 0)})
        finally:
            changed = _hooks.get("changed")
            if changed is not None:
                try:
                    changed()
                except Exception:  # noqa: BLE001 - the folders are read again within seconds anyway
                    pass
    forget()
    return {**_entry(root), "created": True}


def release(root) -> bool:
    """Drop the ownership key of one brain folder: it stays, as an ordinary Sub Brain of the owner. True when a key
    was there."""
    with _lock:
        if not declared(root)[0] and KEY not in _read(root):
            return False
        _write_key(root, None)
        return True


def release_account(user_id, brains_dir=None) -> list:
    """Release every brain folder whose key names this account id, valid or stale (an account removed, or created
    again with the same id). Returns the folder names released. Called when an account is removed or created."""
    import identity
    uid = identity.clean_user_id(user_id)
    out = []
    if not uid or uid == identity.OWNER_ID:
        return out
    base = _brains_dir(brains_dir)
    try:
        entries = sorted(base.iterdir(), key=lambda x: x.name.lower())
    except OSError:
        return out
    for p in entries:
        try:
            if p.name.startswith(".") or not p.is_dir():
                continue
        except OSError:
            continue
        if declared(p)[0] == uid and release(p):
            out.append(p.name)
    return out
