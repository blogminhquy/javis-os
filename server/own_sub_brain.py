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
provider is asked, and every read path for an account (its chat and linked channels, the brain picker, teams, queued
jobs, the hub's file, search and wiki tools, reads of a main brain through a Sub Brain) goes through those two.

The refusal follows `claimed`, which fails closed:
- the key as written, checked or not, released or not: a key that no longer gives its account anything (its main
  brain removed, a backup on a machine where that account record is not the same) still keeps everyone but the owner
  out;
- a Javis/brain.json that exists but is not a JSON object, or an `account` key that is malformed: UNREADABLE ("?"),
  everyone but the owner kept out, logged once;
- a second record outside the brain (STATE_DIR/.own_sub_brains.json, never synced), written by `create`, dropped when
  the owner hands the folder out or the brain is deleted (here or by a tombstone): a key lost to a sync or a hand edit
  still keeps the folder private. Ownership itself comes only from the key, so while the key is lost the folder is
  closed to its account too, until the owner puts the key back by hand or hands the folder out. The record is not
  turned back into a key on purpose: it is per machine, and on another machine the owner may have handed the folder
  out meanwhile.

Removing an account closes its Sub Brains (`release_account`, from accounts._forget_everywhere): the key becomes a
released marker {id, since, released}, the folders stay, the account no longer owns them, and they stay private to the
owner. A later account with the same id inherits nothing (its `since` differs, and a released marker owns nothing).
Only the owner hands a folder out, with `release` (POST /accounts/{id}/sub-brain/release, which also takes the closed
ones): then it is an ordinary Sub Brain of the owner that the provider may grant. A locked account keeps its Sub Brain
untouched and simply cannot open it.

The provider's brain question says which kind of brain it is about (`brain_kind`, "main" or "sub"), so a provider rule
such as "brains created later are readable" can tell a Sub Brain from a main brain. It also carries `sub_brain_of`,
reserved and always "" for now: a brain someone claims never reaches the provider.
"""
from __future__ import annotations

import json
import os
import re
import sys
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
    brain folder name), missing (no such main brain), nested (that brain is a Sub Brain itself), private (that brain is
    still another account's private Sub Brain, `claimed`, 2026-12-20), no_name (no folder name could be made); for
    `transfer` also not_found, not_own_sub_brain, unreadable, changed, same, has_one, main_brain."""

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


# The claim of a folder that cannot be checked (2026-12-20): its Javis/brain.json exists but is not a JSON object, or
# its `account` key is there but malformed. Every account but the owner is kept out of it.
UNREADABLE = "?"
_warned: set = set()
_warned_lock = threading.Lock()


def _warn_once(root, why) -> None:
    key = (str(root), why)
    with _warned_lock:
        if key in _warned:
            return
        if len(_warned) > 512:
            _warned.clear()
        _warned.add(key)
    print(f"[own sub brain] {Path(str(root)).name}: {why}; kept private to the owner", file=sys.stderr)


def _parse(root) -> tuple:
    """(account id, since, released, malformed) as the brain's own file has them. A missing file or no `account` key:
    ("", 0.0, False, False). A file that exists but cannot be read as a JSON object, or a key that is not an object with
    an account id (the owner's id included): malformed."""
    p = Path(str(root)) / brain_label.FILE
    try:
        text = p.read_text(encoding="utf-8")
    except FileNotFoundError:
        return "", 0.0, False, False
    except OSError:
        return "", 0.0, False, True
    try:
        d = json.loads(text)
    except ValueError:
        return "", 0.0, False, True
    if not isinstance(d, dict):
        return "", 0.0, False, True
    if KEY not in d:
        return "", 0.0, False, False
    import identity
    raw = d.get(KEY)
    if not isinstance(raw, dict):
        return "", 0.0, False, True
    uid = identity.clean_user_id(raw.get("id"))
    if not uid or uid == identity.OWNER_ID:
        return "", 0.0, False, True
    try:
        since = float(raw.get("since") or 0)
    except (TypeError, ValueError):
        since = 0.0
    return uid, since, bool(raw.get("released")), False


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
    """(account id, since) as written in the brain's own file, checked or not, released or not; ("", 0.0) when none or
    malformed."""
    uid, since, _released, _bad = _parse(root)
    return uid, since


def is_released(root) -> bool:
    """The key is a released marker (`release_account`, 2026-12-20): its account was removed, the folder stays private
    to the owner until the owner hands it out with `release`."""
    return _parse(root)[2]


def owner_of(root) -> str:
    """The account that owns this Sub Brain, "" when none: the key names an account that exists now, was created at the
    time the key records, and the folder is a Sub Brain of the brain list. Whether the account is active is the
    caller's question (access.account_open)."""
    try:
        uid, since, released, _bad = _parse(root)
        if not uid or released:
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


# ---- the second record, kept outside the brain (2026-12-20) ----
# STATE_DIR/.own_sub_brains.json: {folder name: {"id", "since", "ino", "released"?}}, written by `create`, marked by
# `release_account`, dropped by `release`. It is never synced with the brains, so a key lost to a sync or a hand edit of
# Javis/brain.json still keeps the folder private here. `ino` ties the line to that very folder: a folder made later
# under the same name is not covered.
_records_lock = threading.Lock()


def _records_path() -> Path:
    import config as cfgmod
    return Path(cfgmod.STATE_DIR) / ".own_sub_brains.json"


def _records() -> dict:
    try:
        d = json.loads(_records_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _write_records(d: dict) -> None:
    from private_files import write_private_text
    path = _records_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    write_private_text(tmp, json.dumps(d, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    os.replace(tmp, path)


def _ino(root) -> int:
    try:
        return int(Path(str(root)).stat().st_ino)
    except OSError:
        return 0


def _set_record(root, value) -> None:
    """Set (or, with None, drop) the line of one folder."""
    name = Path(str(root)).name
    with _records_lock:
        d = _records()
        if value is None:
            if name not in d:
                return
            d.pop(name, None)
        else:
            d[name] = value
        _write_records(d)
    forget()


def forget_folder(root) -> None:
    """Drop the record of a brain folder that is gone (a brain deleted or swept by a tombstone, 2026-12-20), so a folder
    made later under that name, which may even get the same inode back, is never taken for it. Never raises."""
    try:
        _set_record(root, None)
    except Exception as e:  # noqa: BLE001 - the inode check still covers most cases
        print(f"[own sub brain] cannot drop the record of {Path(str(root)).name}: {type(e).__name__}: {e}",
              file=sys.stderr)


def _record_of(root) -> dict:
    """The line of this folder when it is this very folder (same inode), else {}."""
    rec = _records().get(Path(str(root)).name)
    if not isinstance(rec, dict):
        return {}
    ino = _ino(root)
    if not ino or rec.get("ino") != ino:
        return {}
    return rec


def claimed(root) -> str:
    """Whose private Sub Brain this folder is, "" when nobody's (2026-12-20). The account id of the key as written,
    valid or not, released or not; else of the record outside the brain; UNREADABLE ("?") when the key or the file
    cannot be checked. Any non-empty answer keeps every account but its verified owner (and the install owner) out."""
    uid, _since, _released, bad = _parse(root)
    if bad:
        _warn_once(root, "Javis/brain.json or its account key cannot be read")
        return UNREADABLE
    if uid:
        return uid
    rec = _record_of(root)
    if rec:
        import identity
        rid = identity.clean_user_id(rec.get("id"))
        if not rid:
            return UNREADABLE
        _warn_once(root, f"the account key is gone but the record names {rid}")
        return rid
    return ""


def _root_of_listed_name(name, brains_dir=None):
    """BRAINS_DIR/<name> taken as it is written (no stripping, unlike `_root_of_name`), for the privacy check: a link
    the owner named " X" is still checked. None for an empty name; UNREADABLE for a name that is not one path
    segment."""
    s = str(name or "")
    if not s:
        return None
    if s in (".", "..") or "/" in s or "\\" in s or "\x00" in s:
        return UNREADABLE
    return _brains_dir(brains_dir) / s


# Answers of the privacy check, kept briefly: access.brain_allowed asks at every hub read. Key: (brains dir, name). An
# answer holds while the brain's Javis/brain.json and the record file keep their stat, no forget() ran, and never longer
# than FIND_TTL_S.
_facts: dict = {}
_facts_lock = threading.Lock()


def _stamp(path: Path) -> tuple:
    try:
        st = path.stat()
        return (st.st_mtime_ns, st.st_size, st.st_ino)
    except OSError:
        return (0, -1, 0)


def _facts_of(name, brains_dir=None, kind=False, owner=False) -> dict:
    """{"claim": ..., "kind": "main" | "sub" (only when `kind`), "owner": `owner_of` (only when `owner`)} for the brain
    named `name`."""
    root = _root_of_listed_name(name, brains_dir)
    if root is None:
        return {"claim": "", "kind": "main", "owner": ""}
    if root == UNREADABLE:
        return {"claim": UNREADABLE, "kind": "main", "owner": ""}
    key = (str(_brains_dir(brains_dir)), str(name))
    sig = (_stamp(root), _stamp(root / brain_label.FILE), _stamp(_records_path()))
    now = time.monotonic()
    with _found_lock:
        gen = _found_gen[0]
    with _facts_lock:
        hit = _facts.get(key)
    if hit is not None and hit["sig"] == sig and hit["gen"] == gen and 0 <= now - hit["t"] < FIND_TTL_S:
        out = hit
    else:
        try:
            is_dir = root.is_dir()
        except OSError:
            is_dir = False
        out = {"sig": sig, "gen": gen, "t": now, "claim": claimed(root) if is_dir else "", "kind": None,
               "owner": None, "dir": is_dir}
    if kind and out["kind"] is None:
        k = "main"
        try:
            if out["dir"] and sub_brain.parent_root(root) is not None:
                k = "sub"
        except OSError:
            pass
        out = {**out, "kind": k}
    if owner and out["owner"] is None:
        # Only a claimed folder can have an owner, and only the account it names.
        out = {**out, "owner": owner_of(root) if out["dir"] and out["claim"] not in ("", UNREADABLE) else ""}
    with _facts_lock:
        if gen == _found_gen[0]:
            if len(_facts) > 512:
                _facts.clear()
            _facts[key] = out
    return {"claim": out["claim"], "kind": out["kind"] or "main", "owner": out["owner"] or ""}


def claimed_by_name(name, brains_dir=None) -> str:
    """`claimed` for the brain named `name` (its entry in the brain list), "" when there is no such folder. This, not
    `owner_of`, is what keeps other accounts out (access.brain_allowed, 2026-12-20)."""
    return _facts_of(name, brains_dir)["claim"]


def kind_of_name(name, brains_dir=None) -> str:
    """"sub" for a Sub Brain of the brain list (sub_brain.parent_root), else "main"."""
    return _facts_of(name, brains_dir, kind=True)["kind"]


def describe(name, brains_dir=None) -> dict:
    """What is known about the brain named `name` for a permission question (2026-12-20): `brain_kind` ("main" or
    "sub") and `sub_brain_of` (`claimed_by_name`). access.py refuses a brain with a non-empty `sub_brain_of` before any
    question is built, so in a question that reaches a provider `sub_brain_of` is always "" for now: the key is
    reserved, there so a provider can rely on it later."""
    f = _facts_of(name, brains_dir, kind=True)
    return {"brain_kind": f["kind"], "sub_brain_of": f["claim"]}


def _usable(user_id) -> bool:
    """The account is open (access.account_open: active, and a permission provider installed). Without a provider no
    account acts at all (D12), its own Sub Brain included."""
    import access
    import identity
    uid = identity.clean_user_id(user_id)
    return bool(uid) and uid != identity.OWNER_ID and access.account_open(uid)


def is_own(user_id, name, brains_dir=None) -> bool:
    """Is the brain named `name` (its entry in the brain list) the own Sub Brain of this open account. The owner check is
    kept briefly with the privacy check's answers (`_facts_of`); whether the account is open is asked every time."""
    import identity
    uid = identity.clean_user_id(user_id)
    if not uid or _root_of_name(name, brains_dir) is None:
        return False
    return _facts_of(name, brains_dir, owner=True)["owner"] == uid and _usable(uid)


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
    if claimed(base / main) not in ("", uid):
        # A former private Sub Brain left as a main brain: no account reads through it (sub_brain.readable_parent).
        raise OwnSubBrainError("private")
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
            since = float(rec.get("created") or 0)
            _write_key(root, {"id": uid, "since": since})
            _set_record(root, {"id": uid, "since": since, "ino": _ino(root)})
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
    """The owner hands a folder out (owner route, 2026-12-20): drop its ownership key, released marker included, and
    its record outside the brain. It stays, as an ordinary Sub Brain of the owner that a permission provider may grant.
    True when a key or a record was there."""
    with _lock:
        had_key = KEY in _read(root)
        had_record = Path(str(root)).name in _records()
        if not had_key and not had_record:
            return False
        if had_key:
            _write_key(root, None)
        if had_record:
            _set_record(root, None)
        return True


def transfer(folder, to_user, brains_dir=None, expected_from=None, by="") -> dict:
    """Hand an own Sub Brain to another account (2026-12-22, for handover when a person leaves). `folder` is the brain
    folder's name in BRAINS_DIR (or its path there). The folder must be a Sub Brain of the brain list claimed by an
    account, valid, stale or released. The key and the record then name `to_user` (with its own `since`), a released
    marker included.

    An own Sub Brain shows its main brain to its owner (sub_brain.readable_parent), so the receiver must already be
    allowed to open that main brain (access.brain_allowed, which also needs the account open). `expected_from`, when
    given, is the account the caller saw holding it: a folder claimed by anyone else by now is refused. `by` names the
    caller in the log line (ctx.own_sub_brains() fills it with the plugin's name).

    Returns {"folder", "label", "parent", "path", "from", "to"}. Raises OwnSubBrainError: unknown_account (no such
    `to_user`), not_found (no such folder), not_own_sub_brain (nobody's, or not a Sub Brain), unreadable (the claim
    cannot be checked), changed (not held by `expected_from`), same (it already belongs to `to_user`), has_one
    (`to_user` already has one there), main_brain (`to_user` may not open the main brain)."""
    import access
    import accounts
    import identity
    uid = identity.clean_user_id(to_user)
    rec = accounts.get(uid) if uid and uid != identity.OWNER_ID else None
    if not rec:
        raise OwnSubBrainError("unknown_account")
    base = _brains_dir(brains_dir)
    name = Path(str(folder or "")).name
    if not name or name.startswith(".") or name in (".", ".."):
        raise OwnSubBrainError("not_found")
    root = base / name
    try:
        if not root.is_dir():
            raise OwnSubBrainError("not_found")
    except OSError:
        raise OwnSubBrainError("not_found") from None
    with _lock:
        was = claimed(root)
        if was == UNREADABLE:
            raise OwnSubBrainError("unreadable")
        main = sub_brain.parent_root(root)
        if not was or main is None:
            raise OwnSubBrainError("not_own_sub_brain")
        if expected_from is not None and was != identity.clean_user_id(expected_from):
            raise OwnSubBrainError("changed")
        if was == uid and owner_of(root) == uid:
            raise OwnSubBrainError("same")
        if any(x["folder"] != name for x in _find(uid, main.name, base)):
            raise OwnSubBrainError("has_one")
        if not access.brain_allowed(uid, main.name):
            raise OwnSubBrainError("main_brain")
        since = float(rec.get("created") or 0)
        _write_key(root, {"id": uid, "since": since})
        _set_record(root, {"id": uid, "since": since, "ino": _ino(root)})
    forget()
    try:
        import security_log
        security_log.record("sub_brain_transfer", user=was,
                            detail=f"{name}: to={uid}" + (f" by {by}" if by else ""), source="own_sub_brain")
    except Exception as e:  # noqa: BLE001 - the move is done; a full disk must not undo it
        print(f"[own sub brain] cannot log the transfer of {name}: {type(e).__name__}: {e}", file=sys.stderr)
    return {**_entry(root), "from": was, "to": uid}


def _close(root, uid) -> bool:
    """Turn a key and a record naming `uid` into released markers, unless they already are. True when one changed."""
    changed = False
    now = time.time()
    raw = _read(root).get(KEY)
    puid, _since, released, _bad = _parse(root)
    if puid == uid and not released and isinstance(raw, dict):
        _write_key(root, {**raw, "released": now})
        changed = True
    rec = _record_of(root)
    if rec and rec.get("id") == uid and not rec.get("released"):
        _set_record(root, {**rec, "released": now})
        changed = True
    return changed


def release_account(user_id, brains_dir=None) -> list:
    """Close every brain folder whose key or record names this account id, valid or stale (an account removed, or
    created again with the same id). Returns the folder names closed. Called when an account is removed or created.

    Closing is not handing out (2026-12-20): the key becomes a released marker ({id, since, released}) and the record
    is marked too, so the account (and any later account with that id, whose `since` differs) no longer owns it, and
    every account but the owner stays out of it. Only the owner hands it out, with `release` (the owner route)."""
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
        with _lock:
            if _close(p, uid):
                out.append(p.name)
    return out


def closed(user_id, brains_dir=None) -> list:
    """The folders still private under this account id that it no longer owns: a released marker (the account was
    removed), a stale key, or a record whose key is gone. Each {"folder", "label", "parent", "path", "released"}. The
    owner's routes list them, so the owner can hand them out with `release`."""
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
        if claimed(p) != uid or owner_of(p) == uid:
            continue
        out.append({**_entry(p), "released": is_released(p) or bool(_record_of(p).get("released"))})
    return out
