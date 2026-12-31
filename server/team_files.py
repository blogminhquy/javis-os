"""Pictures and files people send in a team chat (2026-12-31).

The owner's own attachments become documents of the team inside its brain (team_docs.py), which every AI turn of the
team reads. What other people send must not end up there: it stays out of every brain, in one folder of the state
directory (`team-files/`), and no agent turn ever gets it. When the owner sends a file in a team with people in it, a
copy goes here too, so they can open it without opening the brain.

- Written under a random name, never the one the sender gave; served as a download. Only a picture whose first bytes
  say so opens in the page (never SVG), so nothing sent in a chat runs as a page of this address.
- A file belongs to one team and one sender and waits until a message carries it; one that never got a message goes
  after a day. Taking a message down deletes its files, deleting a team deletes all of its files.

This module keeps and hands out files; who may do either is decided by its callers (team_member_api.py, team_api.py).
"""
from __future__ import annotations

import os
import re
import secrets
import shutil
import sqlite3
import threading
import time
from contextlib import closing
from pathlib import Path
from typing import Optional

import localefmt
from team_store import TeamError

FOLDER = "team-files"
PER_MESSAGE = 10
FILE_MAX = 25 * 1024 * 1024             # one file
TOTAL_MAX = 5 * 1024 * 1024 * 1024      # every file of every team on this machine
DISK_KEPT = 1024 * 1024 * 1024          # left free on the disk whatever the limit above says: Javis itself needs it
PERSON_MAX = 1024 * 1024 * 1024         # the files of one person, so one alone cannot fill the limit above for everybody
AT_ONCE = 3                             # files of one person arriving at the same time
WAITING_MAX = 30                        # files of one person in no message yet; the oldest go first
LOOSE_AFTER = 24 * 3600                 # a file no message carried goes after this long
HELD = -1                               # `message` of a file a message is taking right now
MOVING = -2                             # and of a copy a moved chat has not placed yet
LISTED = 200                            # files of one team listed in its Info tab
NAME_MAX = 120
_ID = re.compile(r"^[a-f0-9]{32}$")
# First bytes of the picture kinds a browser shows on its own and that carry no script.
_IMAGES = ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"), (b"GIF87a", "image/gif"),
           (b"GIF89a", "image/gif"))
_SCHEMA = """
CREATE TABLE IF NOT EXISTS files(
  id TEXT PRIMARY KEY, team_id TEXT NOT NULL, author TEXT NOT NULL, name TEXT NOT NULL, mime TEXT NOT NULL,
  size INTEGER NOT NULL, ts REAL NOT NULL, message INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS files_team ON files(team_id, ts);
CREATE INDEX IF NOT EXISTS files_message ON files(team_id, message);
"""


def too_big() -> TeamError:
    return TeamError(localefmt.chu("File lớn hơn {n} MB.", "The file is larger than {n} MB.", n=FILE_MAX // 1048576))


def no_room() -> TeamError:
    return TeamError(localefmt.chu("Máy không còn chỗ cho file mới. Báo chủ máy giúp.",
                                   "This machine has no room for new files. Tell the owner."))


def clean_name(value) -> str:
    """The name a file is shown and saved under: its last path part, without control characters or the marks a file
    system refuses. "file" when nothing is left."""
    s = str(value or "").replace("\\", "/").rsplit("/", 1)[-1]
    s = "".join(c for c in s if ord(c) >= 32 and c not in '<>:"|?*\x7f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069')
    s = " ".join(s.split()).strip(". ")
    if len(s) > NAME_MAX:
        stem, dot, ext = s.rpartition(".")
        s = stem[:NAME_MAX - len(ext) - 1] + dot + ext if dot and len(ext) <= 10 else s[:NAME_MAX]
    return s or "file"


def image_kind(head: bytes) -> str:
    """The picture type these first bytes are, "" when a browser should only offer the file for download."""
    for mark, mime in _IMAGES:
        if head.startswith(mark):
            return mime
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    return ""


def _shown(r) -> dict:
    return {"id": r["id"], "name": r["name"], "size": int(r["size"]), "image": r["mime"].startswith("image/")}


class TeamFiles:
    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.path = self.folder / "files.sqlite3"
        self._ready = False
        self._lock = threading.Lock()
        self._arriving: dict = {}        # {part file name: bytes set aside for it}
        self._sending: dict = {}         # {author: files on their way in}

    def exists(self) -> bool:
        return self._ready or self.path.is_file()

    def _db(self) -> sqlite3.Connection:
        with self._lock:
            if not self._ready or not self.path.exists():
                self.folder.mkdir(parents=True, exist_ok=True)
                with closing(sqlite3.connect(str(self.path), timeout=10)) as c, c:
                    c.executescript(_SCHEMA)
                for p, mode in ((self.folder, 0o700), (self.path, 0o600)):
                    try:
                        os.chmod(p, mode)
                    except OSError:
                        pass
                self._ready = True
        c = sqlite3.connect(str(self.path), timeout=10, isolation_level=None)
        c.row_factory = sqlite3.Row
        return c

    # ---- a new file ----

    def room(self) -> int:
        """Bytes left for files: of the limit above, and of the disk without its last DISK_KEPT. What is still arriving
        counts as if it were here."""
        with closing(self._db()) as c:
            left = TOTAL_MAX - int(c.execute("SELECT COALESCE(SUM(size), 0) FROM files").fetchone()[0])
        with self._lock:
            coming = sum(self._arriving.values())
        try:
            return min(left, shutil.disk_usage(self.folder).free - DISK_KEPT) - coming
        except OSError:
            return left - coming

    def start(self, author: str) -> bool:
        """One more file of this person is on its way in; False when AT_ONCE are already. `end` when it is over."""
        with self._lock:
            n = self._sending.get(author, 0)
            if n >= AT_ONCE:
                return False
            self._sending[author] = n + 1
            return True

    def end(self, author: str) -> None:
        with self._lock:
            n = self._sending.get(author, 0) - 1
            if n > 0:
                self._sending[author] = n
            else:
                self._sending.pop(author, None)

    def part(self, size: int = 0, author: str = "") -> tuple:
        """(a new file id, the path to write its bytes to). `keep` puts it in place, `drop` throws it away. The room for it
        is set aside until then: the size it said, else the most a file may have. `author`: whose limit it counts for."""
        if size > FILE_MAX:
            raise too_big()
        want = size if size > 0 else FILE_MAX
        if self.room() < want:
            raise no_room()
        if author:
            with closing(self._db()) as c:
                has = int(c.execute("SELECT COALESCE(SUM(size), 0) FROM files WHERE author=?", (author,)).fetchone()[0])
            if has + want > PERSON_MAX:
                raise TeamError(localefmt.chu("Bạn đã gửi đủ {n} MB tệp. Gỡ bớt tin có tệp cũ rồi gửi tiếp.",
                                              "You have sent {n} MB of files, the most there is. Take down older messages "
                                              "with files first.", n=PERSON_MAX // 1048576))
        fid = secrets.token_hex(16)
        with self._lock:
            self._arriving[fid + ".part"] = want
        return fid, self.folder / (fid + ".part")

    def drop(self, path) -> None:
        with self._lock:
            self._arriving.pop(Path(path).name, None)
        try:
            Path(path).unlink()
        except OSError:
            pass

    def keep(self, fid: str, team_id: str, author: str, name: str, message: int = 0, ts: Optional[float] = None) -> dict:
        """A file that was fully written at `part`: named, typed by its first bytes, waiting for its message."""
        part = self.folder / (fid + ".part")
        size = part.stat().st_size
        if not size or size > FILE_MAX:
            self.drop(part)
            raise too_big() if size else TeamError(localefmt.chu("File trống.", "The file is empty."))
        with open(part, "rb") as fh:
            mime = image_kind(fh.read(16)) or "application/octet-stream"
        try:
            os.chmod(part, 0o600)
        except OSError:
            pass
        os.replace(part, self.folder / fid)
        with self._lock:
            self._arriving.pop(part.name, None)
        with closing(self._db()) as c:
            c.execute("INSERT INTO files(id, team_id, author, name, mime, size, ts, message) VALUES(?,?,?,?,?,?,?,?)",
                      (fid, str(team_id), str(author), clean_name(name), mime, size, float(ts or time.time()),
                       int(message or 0)))
            return _shown(c.execute("SELECT * FROM files WHERE id=?", (fid,)).fetchone())

    def add_copy(self, source: Path, team_id: str, author: str, name: str, message: int = 0,
                 ts: Optional[float] = None) -> Optional[dict]:
        """A copy of a file already on this machine; None when it is too big, gone, or there is no room."""
        try:
            return self._copy(source, team_id, author, name, message, ts)
        except (OSError, TeamError):
            return None

    def move_in(self, source: Path, team_id: str, author: str, name: str, ts: Optional[float] = None) -> Optional[dict]:
        """`add_copy` for a chat being moved here (its message takes it with `carry`): None for a file that cannot be
        read (gone, empty, too big, closed to this program), which stays where it is. No room, or a disk that does not
        take it, is an error, and the move is tried again later."""
        return self._copy(source, team_id, author, name, MOVING, ts)

    def _copy(self, source: Path, team_id: str, author: str, name: str, message: int, ts: Optional[float]) -> Optional[dict]:
        try:
            src = open(source, "rb")
        except OSError:
            return None
        with src:
            size = os.fstat(src.fileno()).st_size
            if not size or size > FILE_MAX:
                return None
            fid, part = self.part(size)
            try:
                with open(part, "wb") as out:
                    shutil.copyfileobj(src, out, 1 << 20)
                return self.keep(fid, team_id, author, name, message, ts)
            except BaseException:
                self.drop(part)
                raise

    def sweep(self, author: str) -> None:
        """Before someone sends a file: throw away files no message carried (after a day, and this person's oldest past
        WAITING_MAX, so nobody fills the disk that way), and halves left by a crash."""
        old = time.time() - LOOSE_AFTER
        with closing(self._db()) as c:
            loose = [r["id"] for r in c.execute("SELECT id FROM files WHERE message=0 AND ts<?", (old,))]
            loose += [r["id"] for r in c.execute("SELECT id FROM files WHERE message=0 AND author=? ORDER BY ts DESC "
                                                 "LIMIT -1 OFFSET ?", (str(author), WAITING_MAX - 1))
                      if r["id"] not in loose]
            # Only what this delete took out: a file put in a message a moment ago stays.
            gone = [f for f in loose if c.execute("DELETE FROM files WHERE id=? AND message=0", (f,)).rowcount == 1]
            # Taken for a message that never came: a crash between the two. Told by the file, not by `ts`, which for a
            # moved chat is the day the message was written.
            for r in c.execute("SELECT id FROM files WHERE message<0").fetchall():
                try:
                    late = (self.folder / r["id"]).stat().st_mtime < old
                except OSError:
                    late = True
                if late and c.execute("DELETE FROM files WHERE id=? AND message<0", (r["id"],)).rowcount == 1:
                    gone.append(r["id"])
        for f in gone:
            self._unlink(f)
        for p in self.folder.glob("*.part"):
            try:
                if p.stat().st_mtime < old:
                    p.unlink()
            except OSError:
                pass

    # ---- in a message ----

    def waiting(self, ids, team_id: str, author: str) -> list:
        """The files of `ids` this person sent up to this team and no message carries yet, in the order given."""
        ids = [f for f in dict.fromkeys(ids or ()) if isinstance(f, str) and _ID.match(f)]
        if not ids:
            return []
        with closing(self._db()) as c:
            rows = {r["id"]: _shown(r) for r in c.execute(
                f"SELECT * FROM files WHERE team_id=? AND author=? AND message=0 AND id IN ({','.join('?' * len(ids))})",
                (str(team_id), str(author), *ids))}
        return [rows[f] for f in ids if f in rows]

    def claim(self, ids, team_id: str, author: str) -> bool:
        """Take these waiting files for one message, all or none: another message sent at the same moment gets none."""
        ids = list(ids or ())
        if not ids:
            return True
        with closing(self._db()) as c:
            c.execute("BEGIN IMMEDIATE")
            n = sum(c.execute("UPDATE files SET message=? WHERE id=? AND team_id=? AND author=? AND message=0",
                              (HELD, f, str(team_id), str(author))).rowcount for f in ids)
            c.execute("COMMIT" if n == len(ids) else "ROLLBACK")
        return n == len(ids)

    def release(self, ids, team_id: str, author: str) -> None:
        """The message was not sent: its files wait again."""
        with closing(self._db()) as c:
            c.executemany("UPDATE files SET message=0 WHERE id=? AND team_id=? AND author=? AND message=?",
                          [(f, str(team_id), str(author), HELD) for f in ids or ()])

    def drop_moving(self, team_id: str) -> None:
        """Copies of a moved chat that no message took (the move was cut short between the two)."""
        self._delete("team_id=? AND message=?", (str(team_id), MOVING))

    def carry(self, ids, team_id: str, message: int) -> None:
        """These files are in message `message` now."""
        ids = [f for f in ids or () if isinstance(f, str) and _ID.match(f)]
        if not ids:
            return
        with closing(self._db()) as c:
            c.executemany("UPDATE files SET message=? WHERE id=? AND team_id=? AND message<=0",
                          [(int(message), f, str(team_id)) for f in ids])

    # ---- reading ----

    def file(self, team_id: str, fid) -> Optional[dict]:
        """{"id", "name", "size", "image", "mime", "ts", "author", "message", "path"} of a file of this team, or None."""
        if not isinstance(fid, str) or not _ID.match(fid) or not self.exists():
            return None
        with closing(self._db()) as c:
            r = c.execute("SELECT * FROM files WHERE id=? AND team_id=?", (fid, str(team_id))).fetchone()
        path = self.folder / fid
        if r is None or not path.is_file():
            return None
        return dict(_shown(r), mime=r["mime"], ts=r["ts"], author=r["author"], message=int(r["message"]), path=path)

    def listed(self, team_id: str, since: float = 0.0, limit: int = LISTED) -> list:
        """The files messages of this team carry, newest first."""
        if not self.exists():
            return []
        with closing(self._db()) as c:
            rows = c.execute("SELECT * FROM files WHERE team_id=? AND message>0 AND ts>=? ORDER BY ts DESC, id LIMIT ?",
                             (str(team_id), float(since or 0), max(1, min(int(limit), LISTED)))).fetchall()
        return [dict(_shown(r), ts=r["ts"], author=r["author"], message=int(r["message"])) for r in rows]

    # ---- going away ----

    def _unlink(self, fid) -> None:
        if _ID.match(str(fid)):
            self.drop(self.folder / fid)

    def drop_message(self, team_id: str, message: int) -> None:
        if not message or not self.exists():
            return
        self._delete("team_id=? AND message=?", (str(team_id), int(message)))

    def purge(self, team_id: str) -> None:
        if self.exists():
            self._delete("team_id=?", (str(team_id),))

    def _delete(self, where: str, args: tuple) -> None:
        with closing(self._db()) as c:
            ids = [r["id"] for r in c.execute(f"SELECT id FROM files WHERE {where}", args)]
            c.execute(f"DELETE FROM files WHERE {where}", args)
        for f in ids:
            self._unlink(f)
