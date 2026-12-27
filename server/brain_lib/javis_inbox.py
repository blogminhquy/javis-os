"""Scripts of a brain that open Javis's customer inbox read the copy of their own brain (server/brain_inbox.py).

On Python's path only inside a process the wall between brains holds (brain_wall.py), where sitecustomize.py calls
`install()`. There the inbox itself cannot be opened, because it holds the chats of every brain. After `install()`,

    sqlite3.connect("/data/state/customer_conversations.sqlite3")

opens the copy instead, brought up to date first: same tables, only this brain's chats, reading only. A connection that is
kept open asks for the news too, at most once a second, before a query. Standard library only: this runs in whatever Python
the script was started with.
"""
import json
import os
import sqlite3
import time
from urllib.parse import quote, unquote

_real = sqlite3.connect
_EVERY_S = 1.0             # one process asks the server at most this often
_PATIENCE_S = 60.0         # a kept connection goes on this long without an answer, or with a copy that was replaced
_last = {"at": None, "path": ""}


def settings():
    try:
        d = json.loads(os.environ.get("JAVIS_BRAIN_INBOX") or "{}")
    except ValueError:
        return {}
    return d if isinstance(d, dict) and all(isinstance(d.get(k), str) for k in ("db", "brain", "url")) else {}


def refresh(now=False):
    """The path of this brain's copy, up to date."""
    if not now and _last["at"] is not None and time.monotonic() - _last["at"] < _EVERY_S:
        return _last["path"]
    s = settings()
    if not s:
        raise sqlite3.OperationalError("Javis gave this program no inbox of its own")
    import http.client
    from urllib.parse import urlsplit
    try:
        with open(os.path.join(os.path.dirname(s["db"]), ".hub_token"), encoding="utf-8") as f:
            token = f.read().strip()
        u = urlsplit(s["url"])
        c = http.client.HTTPConnection(u.hostname, u.port, timeout=120)      # no proxy: this is the same machine
        try:
            c.request("POST", u.path, json.dumps({"brain": s["brain"]}).encode("utf-8"),
                      {"Authorization": "Bearer " + token, "Content-Type": "application/json"})
            r = c.getresponse()
            said = r.read().decode("utf-8", "replace")
        finally:
            c.close()
        if r.status != 200:
            raise ValueError("HTTP %s %s" % (r.status, said[:200]))
        path = str(json.loads(said)["copy"])
    except (OSError, ValueError, KeyError, http.client.HTTPException) as e:
        raise sqlite3.OperationalError("Javis did not give this brain's inbox: %s: %s" % (type(e).__name__, e))
    _last.update(at=time.monotonic(), path=path)
    return path


class _Cursor(sqlite3.Cursor):
    def execute(self, *args):
        self.connection._news()
        return super().execute(*args)


class _Kept:
    """What a connection to the copy does more than a plain one. `Connection.execute` goes through `cursor` as well."""
    _copy, _heard = "", 0.0

    def cursor(self, factory=_Cursor):
        return super().cursor(factory)

    def _news(self):
        if not self._copy or self.in_transaction:
            return
        try:
            now = refresh()
        except sqlite3.OperationalError:
            now = ""
        if now == self._copy:
            self._heard = time.monotonic()
        elif time.monotonic() - self._heard > _PATIENCE_S:
            raise sqlite3.OperationalError("This copy of the inbox is no longer kept up to date: connect again")


def _file_of(database, uri):
    """The path in what a script passed to connect()."""
    p = os.fsdecode(database) if isinstance(database, (str, bytes, os.PathLike)) else ""
    if uri and p.startswith("file:"):
        p = p[5:].partition("#")[0].partition("?")[0]
        if p.startswith("//"):
            p = "/" + p[2:].partition("/")[2]
        return unquote(p)
    return p


class _Connect:
    """`sqlite3.connect`. An object and not a function, so that a class may keep it as an attribute, as it may the real one."""

    def __call__(self, database, *args, **kwargs):
        want = settings().get("db") or ""
        path = _file_of(database, kwargs.get("uri") or (len(args) > 6 and args[6]))
        if not want or not path or path == ":memory:" or os.path.realpath(path) != want:
            return _real(database, *args, **kwargs)
        args, given = list(args), args[4] if len(args) > 4 else kwargs.get("factory", sqlite3.Connection)
        kept = isinstance(given, type) and issubclass(given, sqlite3.Connection) and given.cursor is sqlite3.Connection.cursor
        factory = type(given.__name__, (_Kept, given), {}) if kept else given
        for at, name, value in ((4, "factory", factory), (6, "uri", True)):
            if len(args) > at:
                args[at] = value
            else:
                kwargs[name] = value
        for again in (False, True):
            copy = refresh(now=again)
            con = _real("file:" + quote(copy) + "?mode=ro", *args, **kwargs)
            try:
                sqlite3.Cursor(con).execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()     # its files are open now
                break
            except sqlite3.OperationalError:            # replaced between the answer and the opening
                con.close()
                if again:
                    raise
        if kept:
            con._copy, con._heard = copy, time.monotonic()
        return con


connect = _Connect()


def install():
    if settings():
        sqlite3.connect = sqlite3.dbapi2.connect = connect
