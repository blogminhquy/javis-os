"""chat_delete_files.py - the files a chat brought in are deleted with the chat (2026-12-05).

A file dropped, pasted or picked into a chat box (main chat, team chat, a chatbot's agent chat) lands in the staging
folder (STATE_DIR/.staging) and the message carries its absolute path. Deleting the chat removed the messages but
left the files there until the staging sweep (media_gc.sweep_staging, 3 days by default). Deleting a chat cannot be
undone, and the owner expects a picture of an ID card or a contract sent in it to be gone with it, so its files go
at once. What stays:
  - a file another chat still mentions (its name appears in a message of a chat that is kept);
  - everything outside the staging folder: a brain file sent from the composer's "+" menu, a file saved to Sources or
    Attachments, a project or team document. Those are the brain's own copies, with a life of their own.
Archiving a chat keeps everything.

Two steps, because the messages are gone once the chat is deleted: `files_of` reads the chat's files BEFORE the
delete, `remove_unused` runs AFTER it, so "still mentioned" only sees the chats that are kept.

Stdlib only. Never raises: a file that cannot be deleted is left for the sweep.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

# The characters a staged name can hold (main.py `_sanitize_filename`). A space is one of them, so a path written
# inside a sentence may run on into the next word; the candidates below cut it back until a real file is found.
_NAME = re.compile(r"[\w\-. ()À-ỹ]+", re.UNICODE)
_LONGEST_NAME = 255


def _roots(staging) -> list:
    """The staging folder as a message may spell it: as configured and resolved, each with "/" and "\\"."""
    found = set()
    for root in {str(staging), str(Path(staging).resolve())}:
        root = root.rstrip("/\\")
        if root:
            found.add(root + "/")
            found.add(root + "\\")
    return sorted(found, key=len, reverse=True)


def _candidates(raw: str) -> list:
    """Names a path that ran on into prose could mean, longest first: as read, without trailing dots, brackets or
    spaces, then cut at each space from the right."""
    out = []

    def add(name):
        name = name.strip()
        if name and name not in out:
            out.append(name)

    add(raw)
    add(raw.rstrip(" .)"))
    cut = raw
    while " " in cut:
        cut = cut.rsplit(" ", 1)[0]
        add(cut)
        add(cut.rstrip(" .)"))
    return out


def _staged_file(staging, name: str):
    """The file `name` directly inside the staging folder, or None (a name, never a path; symlinks out refused)."""
    if not name or name in (".", "..") or "/" in name or "\\" in name or "\x00" in name or len(name) > _LONGEST_NAME:
        return None
    try:
        root = Path(staging).resolve()
        f = (root / name).resolve()
    except (OSError, ValueError):
        return None
    if f.parent != root or not f.is_file():
        return None
    return f


def files_of(texts, staging) -> dict:
    """{name: path} of the staged files these message texts point at. Only files that exist right now count."""
    found = {}
    roots = _roots(staging)
    for text in texts or ():
        if not text:
            continue
        for mark in roots:
            i = text.find(mark)
            while i >= 0:
                m = _NAME.match(text, i + len(mark))
                if m:
                    for name in _candidates(m.group(0)):
                        f = _staged_file(staging, name)
                        if f is not None:
                            found.setdefault(name, f)
                            break
                i = text.find(mark, i + 1)
    return found


def still_mentioned(names, texts) -> set:
    """The names that still appear in some kept message. Matching the bare name, with or without the folder in
    front, keeps a file more often than strictly needed: a kept file costs a little disk, a deleted one breaks a chat."""
    left = set(names or ())
    hit = set()
    for text in texts or ():
        if not left:
            break
        if not text:
            continue
        for name in list(left):
            if name in text:
                hit.add(name)
                left.discard(name)
    return hit


def remove(paths) -> dict:
    """Delete these files. {"files": n, "bytes": b}; a file already gone or locked is skipped."""
    n = b = 0
    for p in paths or ():
        try:
            size = os.path.getsize(p)
            os.unlink(p)
        except OSError:
            continue
        n += 1
        b += size
    return {"files": n, "bytes": b}


def remove_unused(store, found: dict, staging) -> dict:
    """After the chat is deleted: delete its staged files that no kept chat mentions. `store` is the SessionStore
    (`texts_mentioning`). Never raises."""
    if not found:
        return {"files": 0, "bytes": 0, "kept": 0}
    try:
        names = list(found)
        others = []
        for needle in sorted({os.path.basename(str(Path(staging))) or ".staging"}):
            others.extend(store.texts_mentioning(needle))
        keep = still_mentioned(names, others)
    except Exception:  # noqa: BLE001 - when in doubt keep every file; the sweep takes them later
        return {"files": 0, "bytes": 0, "kept": len(found)}
    gone = remove([found[n] for n in names if n not in keep])
    gone["kept"] = len(keep)
    return gone
