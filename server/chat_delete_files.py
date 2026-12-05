"""chat_delete_files.py - the files a chat brought in are deleted with the chat (2026-12-05).

A file dropped, pasted or picked into the chat box lands in the staging folder (STATE_DIR/.staging) and the message
carries its absolute path. Deleting the chat removed the messages but left the files there until the staging sweep
(media_gc.sweep_staging, 3 days by default). Deleting a chat cannot be undone, and the owner expects a picture of an
ID card or a contract sent in it to be gone with it, so its files go at once. What stays:
  - a file a kept chat still mentions, or that open background work names (a Kanban task not finished, a reminder,
    a loop): "remind me tomorrow to send this file" must still find the file tomorrow;
  - everything outside the staging folder: a brain file sent from the composer's "+" menu, a file saved to Sources or
    Attachments, a project or team document. Those are the brain's own copies, with a life of their own.
Archiving a chat keeps everything.

Names come back: `_unique_path` hands out `image.jpg` again once the sweep freed it, and iPhone photos all arrive as
`image.jpg`. So a mention only counts for the file it was written about: a message older than the file (by more than
SLACK_S) is about an earlier file of the same name. That holds for the deleted chat's own mentions (an old chat never
takes a new upload waiting in a composer) and for the kept ones (an old mention never shields a new file).

Two steps, because the messages are gone once the chat is deleted: `files_of` reads the chat's files BEFORE the
delete, `remove_unused` runs AFTER it, so "still mentioned" only sees the chats that are kept.

Stdlib only. Never raises out of `remove_unused`: when in doubt every file is kept, and the sweep takes it later.
"""
from __future__ import annotations

import os
import re
import unicodedata
from pathlib import Path

# The characters a staged name can hold (main.py `_sanitize_filename`), at most 255 of them. A space is one of them, so
# a path written inside a sentence may run on into the next words; `_candidates` cuts it back to a real file.
_NAME = re.compile(r"[\w\-. ()À-ỹ]{1,255}", re.UNICODE)
# The file is saved before the message that carries it, so its mtime is a little before the message time. A message
# older than the file by more than this is about an earlier file that had the same name.
SLACK_S = 60.0


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text or "")


def _roots(staging) -> list:
    """The staging folder as a message may spell it: as configured and resolved, each with "/" and "\\"."""
    found = set()
    for root in {str(staging), str(Path(staging).resolve())}:
        root = root.rstrip("/\\")
        if root:
            found.add(_nfc(root) + "/")
            found.add(_nfc(root) + "\\")
    return sorted(found, key=len, reverse=True)


def _entries(staging) -> dict:
    """{name: (path, mtime)} of the regular files directly in staging, read once. A symlink is not a sent file."""
    out = {}
    try:
        with os.scandir(str(staging)) as it:
            for e in it:
                try:
                    if e.is_file(follow_symlinks=False):
                        out[_nfc(e.name)] = (e.path, e.stat(follow_symlinks=False).st_mtime)
                except OSError:
                    continue
    except OSError:
        return {}
    return out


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


def files_of(dated_texts, staging) -> dict:
    """{name: (path, mtime)} of the staged files these (ts, text) messages were written about. Only a regular file
    that exists right now, directly in staging, and is not newer than the message mentioning it."""
    entries = _entries(staging)
    if not entries:
        return {}
    found = {}
    roots = _roots(staging)
    for ts, text in dated_texts or ():
        if not text:
            continue
        text = _nfc(text)
        for mark in roots:
            i = text.find(mark)
            while i >= 0:
                m = _NAME.match(text, i + len(mark))
                if m:
                    for name in _candidates(m.group(0)):
                        hit = entries.get(name)
                        if hit is None:
                            continue
                        if float(ts or 0) >= hit[1] - SLACK_S:
                            found[name] = hit
                        break
                i = text.find(mark, i + 1)
    return found


def still_mentioned(found: dict, dated_texts) -> set:
    """The names of `found` that a kept text still mentions, counting only a text not older than the file. A text with
    no time (open background work) always counts. Matching the bare name keeps a file more often than strictly
    needed: a kept file costs a little disk, a deleted one breaks a chat."""
    left = dict(found or {})
    hit = set()
    for ts, text in dated_texts or ():
        if not left:
            break
        if not text:
            continue
        text = _nfc(text)
        for name, (_path, mtime) in list(left.items()):
            if (ts is None or float(ts) >= mtime - SLACK_S) and name in text:
                hit.add(name)
                del left[name]
    return hit


def remove(found: dict) -> dict:
    """Delete these files, skipping one that changed since it was read (a new upload reusing the name). {"files", "bytes"}."""
    n = b = 0
    for path, mtime in (found or {}).values():
        try:
            st = os.stat(path, follow_symlinks=False)
            if st.st_mtime != mtime:
                continue
            os.unlink(path)
        except OSError:
            continue
        n += 1
        b += st.st_size
    return {"files": n, "bytes": b}


def remove_unused(store, found: dict, staging, pending_texts=None) -> dict:
    """After the chat is deleted: delete its staged files that no kept chat and no open background work names.

    `store` is the SessionStore (`texts_mentioning`). `pending_texts` is a callable returning the texts of open
    background work (Kanban tasks, reminders, loops). Any error keeps every file. Never raises."""
    if not found:
        return {"files": 0, "bytes": 0, "kept": 0}
    try:
        oldest = min(mtime for _path, mtime in found.values())
        marker = Path(str(staging)).name or ".staging"
        others = list(store.texts_mentioning(marker, since=oldest - SLACK_S))
        if pending_texts is not None:
            others.extend((None, t) for t in pending_texts())
        keep = still_mentioned(found, others)
    except Exception:  # noqa: BLE001 - when in doubt keep every file; the sweep takes them later
        return {"files": 0, "bytes": 0, "kept": len(found)}
    gone = remove({n: v for n, v in found.items() if n not in keep})
    gone["kept"] = len(keep)
    return gone
