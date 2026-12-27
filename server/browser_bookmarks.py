"""Bookmarks of the Browser page: one JSON file in the state folder, shared by every brain like the browser itself.

A bookmark is {id, title, url, folder, added}. A folder is only a name on the bookmark, one level deep, so there is
nothing else to create, rename or leave empty. The order in the file is the order on screen. Blocking: call it
through asyncio.to_thread.
"""
from __future__ import annotations

import json
import os
import secrets
import threading
import time
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import urlparse

import localefmt

MAX_ITEMS = 3000
MAX_TITLE = 200
MAX_FOLDER = 60
MAX_URL = 4000
MAX_IMPORT = 10 * 1024 * 1024


class BookmarkError(Exception):
    """A refusal worded for the owner."""


def _line(value, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def clean_url(value) -> str:
    """An address the browser may open (http, https), "" for anything else."""
    u = str(value or "").strip()
    if not u or len(u) > MAX_URL:
        return ""
    try:
        p = urlparse(u)
        return u if p.scheme.lower() in ("http", "https") and p.hostname else ""
    except ValueError:
        return ""


class _Netscape(HTMLParser):
    """The file every browser exports: <DL> lists, a folder's name in <H3>, a bookmark in <A HREF>. Nested folders
    become one name, "Work / Clients"; the bar's own folder (and other browsers' top folders) add none."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.found: list = []           # [(url, title, folder)]
        self._stack: list = []          # names of the open <DL>s
        self._next = ""                 # name of the folder whose <DL> comes next
        self._text: Optional[list] = None
        self._href = ""
        self._root = False

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if tag == "dl":
            self._stack.append(self._next)
            self._next = ""
        elif tag == "h3":
            self._text = []
            self._root = "personal_toolbar_folder" in a or "unfiled_bookmarks_folder" in a
        elif tag == "a":
            self._text, self._href = [], a.get("href", "")

    def handle_data(self, data):
        if self._text is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag == "h3" and self._text is not None:
            self._next = "" if self._root else _line("".join(self._text), MAX_FOLDER)
            self._text = None
        elif tag == "a" and self._text is not None:
            folder = " / ".join(n for n in self._stack if n)
            self.found.append((self._href, _line("".join(self._text), MAX_TITLE), folder[:MAX_FOLDER].strip(" /")))
            self._text = None
        elif tag == "dl" and self._stack:
            self._stack.pop()


def parse_export(raw: bytes) -> list:
    p = _Netscape()
    p.feed(raw.decode("utf-8-sig", "replace"))
    p.close()
    return p.found


class BookmarkStore:
    def __init__(self, base: Callable[[], Path]):
        self._base = base
        self._lock = threading.RLock()

    @property
    def _file(self) -> Path:
        return Path(self._base()) / "bookmarks.json"

    def items(self) -> list:
        with self._lock:
            try:
                rows = json.loads(self._file.read_text("utf-8")).get("bookmarks") or []
            except FileNotFoundError:
                return []
            except (OSError, ValueError, AttributeError) as e:
                # Never taken for an empty list: the next save would write that over the owner's bookmarks.
                raise BookmarkError(localefmt.chu(f"Không đọc được file dấu trang ({self._file}).",
                                                  f"The bookmarks file ({self._file}) cannot be read.")) from e
            return [r for r in rows if isinstance(r, dict) and r.get("id") and clean_url(r.get("url"))]

    def _save(self, rows: list) -> None:
        f = self._file
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f"bookmarks-{secrets.token_hex(4)}.tmp")
        tmp.write_text(json.dumps({"v": 1, "bookmarks": rows}, ensure_ascii=False, indent=1), "utf-8")
        os.replace(tmp, f)

    @staticmethod
    def _new(url: str, title, folder) -> dict:
        return {"id": secrets.token_hex(6), "title": _line(title, MAX_TITLE) or (urlparse(url).hostname or url)[:MAX_TITLE],
                "url": url, "folder": _line(folder, MAX_FOLDER), "added": int(time.time())}

    def add(self, url, title="", folder="") -> dict:
        """A new bookmark at the end; the one that is there when the address is already saved."""
        u = clean_url(url)
        if not u:
            raise BookmarkError(localefmt.chu("Chỉ lưu được địa chỉ web (http, https).",
                                              "Only web addresses (http, https) can be saved."))
        with self._lock:
            rows = self.items()
            old = next((r for r in rows if r["url"] == u), None)
            if old:
                return old
            if len(rows) >= MAX_ITEMS:
                raise BookmarkError(localefmt.chu(f"Đã đủ {MAX_ITEMS} dấu trang, xoá bớt rồi lưu tiếp.",
                                                  f"There are {MAX_ITEMS} bookmarks, the most allowed. Delete some "
                                                  "first."))
            row = self._new(u, title, folder)
            self._save(rows + [row])
            return row

    def update(self, item_id, change: dict) -> dict:
        with self._lock:
            rows = self.items()
            row = next((r for r in rows if r["id"] == item_id), None)
            if row is None:
                raise BookmarkError(_gone())
            if "url" in change:
                u = clean_url(change["url"])
                if not u:
                    raise BookmarkError(localefmt.chu("Địa chỉ phải là http hoặc https.",
                                                      "The address must be http or https."))
                row["url"] = u
            if "title" in change:
                row["title"] = _line(change["title"], MAX_TITLE) or (urlparse(row["url"]).hostname or row["url"])
            if "folder" in change:
                row["folder"] = _line(change["folder"], MAX_FOLDER)
            self._save(rows)
            return row

    def delete(self, ids: list) -> int:
        with self._lock:
            rows, gone = self.items(), {str(i) for i in ids}
            left = [r for r in rows if r["id"] not in gone]
            if len(left) != len(rows):
                self._save(left)
            return len(rows) - len(left)

    def move(self, item_id, before) -> None:
        """Put a bookmark in front of another one, or last when `before` is empty."""
        with self._lock:
            rows = self.items()
            row = next((r for r in rows if r["id"] == item_id), None)
            if row is None:
                raise BookmarkError(_gone())
            if before == item_id:
                return
            rest = [r for r in rows if r is not row]
            at = next((i for i, r in enumerate(rest) if r["id"] == before), len(rest))
            self._save(rest[:at] + [row] + rest[at:])

    def import_html(self, raw: bytes) -> dict:
        """Add what a browser exported. Addresses that are already saved are left alone."""
        if len(raw) > MAX_IMPORT:
            raise BookmarkError(localefmt.chu("File này quá lớn.", "This file is too large."))
        found = parse_export(raw)
        with self._lock:
            rows = self.items()
            have, fresh, skipped = {r["url"] for r in rows}, [], 0
            for url, title, folder in found:
                u = clean_url(url)
                if not u or u in have or len(rows) + len(fresh) >= MAX_ITEMS:
                    skipped += 1
                    continue
                have.add(u)
                fresh.append(self._new(u, title, folder))
            if not found:
                raise BookmarkError(localefmt.chu(
                    "Không thấy dấu trang nào trong file này. Cần file .html mà Chrome, Edge, Firefox xuất ra.",
                    "No bookmarks were found in this file. It takes the .html file Chrome, Edge or Firefox exports."))
            if fresh:
                self._save(rows + fresh)
            return {"added": len(fresh), "skipped": skipped}


def _gone() -> str:
    return localefmt.chu("Dấu trang này không còn nữa.", "This bookmark no longer exists.")
