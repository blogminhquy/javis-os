"""Files the Browser page downloaded into a brain: list them, tell which are in use, clean up, delete.

Downloads land in `<brain>/<attachments>/browser/<YYYY-MM-DD>/<name>` (spec docs/dev/2026-12-trinh-duyet-tren-javis-spec.txt,
D9 and 5.9). Why attachments/: the brain's git backup already ignores it (git_brain.py), so a downloaded .csv full of
customer data never lands in git history. The media sweeper (media_gc) treats attachments/ as a cache and deletes
files older than 30 days; `kept_dirs()` is what tells it to leave this folder alone, because a downloaded report is
the owner's to delete, from the Downloads panel.

Everything here is plain Python on paths, so tests need no browser. Disk work is blocking: call it through
asyncio.to_thread.
"""
from __future__ import annotations

import os
import re
import time
import unicodedata
from pathlib import Path
from typing import Iterable, Optional
from urllib.parse import unquote

from media_gc import _ATTACH_RE

SUBDIR = "browser"
MAX_LIST = 2000
# Reading every note to find which files are in use has a ceiling, so a brain with a huge vault cannot stall the
# panel. Past it every file counts as in use: better to keep too much than to delete a file a note points to.
MAX_MD_FILES = 5000
MAX_MD_BYTES = 50 * 1024 * 1024
MAX_NAME = 150
# Folders whose notes do not count as "using" a file: caches, raw chat logs and machine logs. A file mentioned only
# in yesterday's chat transcript is not kept alive by it. Compared lowercase against the path from the brain root.
_SKIP_REL = ("inbox", "memory/conversations", "javis/loop-log", "javis/learn-log")
_SKIP_NAMES = {"node_modules", "__pycache__"}
_UNSAFE = re.compile(r'[\x00-\x1f\x7f<>:"/\\|?*]')


def attachments_dirs(brain_root) -> list:
    """Every attachments folder at the top of the brain ("attachments", "Attachments", "05 - attachments"), plain
    "attachments" first, then by name, so the choice is the same on every call."""
    root = Path(brain_root)
    out = []
    try:
        with os.scandir(root) as it:
            for d in it:
                try:
                    if d.is_dir(follow_symlinks=False) and re.match(_ATTACH_RE, d.name.strip(), re.IGNORECASE):
                        out.append(Path(d.path))
                except OSError:
                    continue
    except OSError:
        return []
    return sorted(out, key=lambda p: (p.name != "attachments", p.name.lower()))


def downloads_dir(brain_root) -> Path:
    """Where new downloads go: <first attachments folder>/browser. Not created here."""
    dirs = attachments_dirs(brain_root)
    return (dirs[0] if dirs else Path(brain_root) / "attachments") / SUBDIR


def _browser_dirs(brain_root) -> list:
    return [d / SUBDIR for d in attachments_dirs(brain_root)]


def kept_dirs(brain_root) -> list:
    """Folders media_gc must never touch, in its `giu_path` form (absolute, ending in a separator)."""
    return [os.path.abspath(str(d)) + os.sep for d in _browser_dirs(brain_root)]


def safe_name(name: str) -> str:
    """A file name safe to write: no folders, no control or reserved characters, not hidden, not too long."""
    n = unicodedata.normalize("NFC", str(name or "")).replace("\\", "/").split("/")[-1]
    n = _UNSAFE.sub("_", n).strip().strip(".").strip()
    if not n:
        n = "download"
    if len(n) > MAX_NAME:
        stem, dot, ext = n.rpartition(".")
        if dot and 0 < len(ext) <= 12:
            n = stem[:MAX_NAME - len(ext) - 1] + "." + ext
        else:
            n = n[:MAX_NAME]
    return n


def unique_path(folder: Path, name: str) -> Path:
    """folder/name, or folder/name (1).ext, (2)... when taken."""
    p = Path(folder) / name
    if not p.exists():
        return p
    stem, dot, ext = name.rpartition(".")
    if not dot or not stem:
        stem, ext = name, ""
    for i in range(1, 10000):
        cand = Path(folder) / (f"{stem} ({i})" + (f".{ext}" if ext else ""))
        if not cand.exists():
            return cand
    return Path(folder) / f"{int(time.time())}-{name}"


def _rel(brain_root, path) -> str:
    return Path(os.path.relpath(path, brain_root)).as_posix()


def list_downloads(brain_root) -> list:
    """[{path, name, size, mtime}] of every downloaded file, newest first, at most MAX_LIST. `path` is relative to
    the brain root, with forward slashes (the form the file viewer and notes use)."""
    out = []
    for base in _browser_dirs(brain_root):
        stack = [str(base)]
        while stack:
            cur = stack.pop()
            try:
                with os.scandir(cur) as it:
                    for x in it:
                        try:
                            if x.is_dir(follow_symlinks=False):
                                stack.append(x.path)
                            elif x.is_file(follow_symlinks=False):
                                st = x.stat(follow_symlinks=False)
                                out.append({"path": _rel(brain_root, x.path), "name": x.name,
                                            "size": st.st_size, "mtime": st.st_mtime})
                        except OSError:
                            continue
            except OSError:
                continue
    out.sort(key=lambda e: (-e["mtime"], e["path"]))
    return out[:MAX_LIST]


def _skip_dir(rel_lower: str, name: str) -> bool:
    if name.startswith(".") or name in _SKIP_NAMES:
        return True
    if "/" not in rel_lower and re.match(_ATTACH_RE, name.strip(), re.IGNORECASE):
        return True
    return rel_lower in _SKIP_REL


def _note_texts(brain_root):
    """Yield the text of every note that may point to a download; ends with a final None when the ceiling was hit."""
    files = read = 0
    for cur, dirs, names in os.walk(brain_root):
        rel_dir = os.path.relpath(cur, brain_root)
        rel_dir = "" if rel_dir == "." else Path(rel_dir).as_posix().lower()
        dirs[:] = [d for d in dirs if not _skip_dir((rel_dir + "/" if rel_dir else "") + d.lower(), d)]
        for n in names:
            if not n.lower().endswith(".md"):
                continue
            files += 1
            if files > MAX_MD_FILES or read > MAX_MD_BYTES:
                yield None
                return
            try:
                with open(os.path.join(cur, n), "rb") as fh:
                    raw = fh.read(MAX_MD_BYTES - read + 1)
            except OSError:
                continue
            read += len(raw)
            yield raw.decode("utf-8", "replace")


def in_use_paths(brain_root, files: list, kept: Iterable = ()) -> tuple:
    """(set of `path` values in use, scan_complete).

    In use = attached to a project or a chat (`kept`: absolute paths, the same set the media sweeper keeps), or named
    by a note: `![[name]]`, `[x](attachments/browser/.../name)`, a URL-encoded link, or the bare name. Matching is by
    name and case-insensitive, so it errs toward keeping. A ceiling hit means "could not read every note": then every
    file is in use and scan_complete is False.
    """
    kept_norm = {os.path.normcase(os.path.abspath(str(k))) for k in kept or ()}
    used = set()
    by_ext: dict = {}
    plain = []
    for f in files:
        full = os.path.normcase(os.path.abspath(os.path.join(str(brain_root), f["path"])))
        if full in kept_norm:
            used.add(f["path"])
            continue
        name = f["name"].lower()
        stem, dot, ext = name.rpartition(".")
        if dot and stem and re.fullmatch(r"[a-z0-9]{1,10}", ext):
            by_ext.setdefault(ext, []).append((name, f["path"]))
        else:
            plain.append((name, f["path"]))
    if not by_ext and not plain:
        return used, True
    ext_re = re.compile(r"\.(" + "|".join(sorted(map(re.escape, by_ext), key=len, reverse=True)) + r")(?![a-z0-9])") \
        if by_ext else None
    for text in _note_texts(brain_root):
        if text is None:
            return {f["path"] for f in files}, False
        low = text.lower()
        if ext_re is not None:
            # Look only where a known extension ends, then compare the text right before it with each name of that
            # extension: one pass over the note instead of one per downloaded file.
            for m in ext_re.finditer(low):
                window = low[max(0, m.start() - 600):m.end()]
                decoded = unquote(window) if "%" in window else window
                for name, path in by_ext[m.group(1)]:
                    if path not in used and (window.endswith(name) or decoded.endswith(name)):
                        used.add(path)
        for name, path in plain:
            if path not in used and name in low:
                used.add(path)
        if len(used) == len(files):
            break
    return used, True


def listing(brain_root, kept: Iterable = ()) -> dict:
    """What the Downloads panel shows: {files: [{path, name, size, mtime, in_use}], total_bytes, scan_complete}."""
    files = list_downloads(brain_root)
    used, complete = in_use_paths(brain_root, files, kept)
    for f in files:
        f["in_use"] = f["path"] in used
    return {"files": files, "total_bytes": sum(f["size"] for f in files), "scan_complete": complete}


def plan_cleanup(entries: list, now: float, older_than_days: int) -> tuple:
    """(files to delete, number kept because in use). Pure. 0 days = every file. A file in use is never picked."""
    cutoff = None if not older_than_days or older_than_days <= 0 else now - older_than_days * 86400.0
    pick, kept = [], 0
    for e in entries:
        if cutoff is not None and e["mtime"] >= cutoff:
            continue
        if e.get("in_use"):
            kept += 1
            continue
        pick.append(e)
    return pick, kept


def _allowed(brain_root, rel: str) -> Optional[Path]:
    """The real file behind `rel` when it is a plain file under some attachments/browser/, else None."""
    rel = str(rel or "").replace("\\", "/")
    if not rel or rel.startswith("/") or re.match(r"^[A-Za-z]:", rel) or ".." in rel.split("/"):
        return None
    root = Path(brain_root)
    p = root / rel
    try:
        if p.is_symlink() or not p.is_file():
            return None
        real = p.resolve(strict=True)
    except (OSError, RuntimeError):
        return None
    for base in _browser_dirs(root):
        try:
            b = base.resolve(strict=True)
        except (OSError, RuntimeError):
            continue
        if real != b and real.is_relative_to(b):
            return real
    return None


def delete_paths(brain_root, paths: Iterable) -> dict:
    """Delete downloaded files. Only plain files under attachments/browser/ are accepted, after resolving symlinks
    and `..`; anything else is refused. An emptied date folder goes too. {deleted, freed_bytes, refused}."""
    deleted, refused, freed = [], [], 0
    bases = []
    for b in _browser_dirs(brain_root):
        try:
            bases.append(b.resolve(strict=True))
        except (OSError, RuntimeError):
            pass
    for rel in paths or ():
        real = _allowed(brain_root, rel)
        if real is None:
            refused.append(str(rel))
            continue
        try:
            size = real.stat().st_size
            real.unlink()
        except OSError:
            refused.append(str(rel))
            continue
        deleted.append(str(rel))
        freed += size
        parent = real.parent
        while parent not in bases and any(parent.is_relative_to(b) for b in bases):
            try:
                parent.rmdir()          # only succeeds when empty
            except OSError:
                break
            parent = parent.parent
    return {"deleted": deleted, "freed_bytes": freed, "refused": refused}


def cleanup(brain_root, older_than_days: int, kept: Iterable = (), dry_run: bool = True,
            now: Optional[float] = None, only: Optional[Iterable] = None) -> dict:
    """The Clean up button and the daily auto clean. The list is always worked out here, never taken from a client.
    `only` (the paths the owner saw in the preview) can only narrow it: a file that arrived after the preview stays.
    {files: [{path, name, size}], freed_bytes, kept_in_use, scan_complete, deleted?}."""
    info = listing(brain_root, kept)
    pick, kept_n = plan_cleanup(info["files"], time.time() if now is None else now, older_than_days)
    if only is not None:
        seen = {str(x) for x in only}
        pick = [f for f in pick if f["path"] in seen]
    out = {"files": [{"path": f["path"], "name": f["name"], "size": f["size"]} for f in pick],
           "freed_bytes": sum(f["size"] for f in pick), "kept_in_use": kept_n,
           "scan_complete": info["scan_complete"]}
    if not dry_run and pick:
        res = delete_paths(brain_root, [f["path"] for f in pick])
        out["deleted"] = len(res["deleted"])
        out["freed_bytes"] = res["freed_bytes"]
    return out
