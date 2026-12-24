"""Scripts of a brain that open Javis's customer inbox read the copy of their own brain (server/brain_inbox.py).

On Python's path only inside a process the wall between brains holds (brain_wall.py), where sitecustomize.py calls
`install()`. There the inbox itself cannot be opened, because it holds the chats of every brain. After `install()`,

    sqlite3.connect("/data/state/customer_conversations.sqlite3")

opens the copy instead, brought up to date first: same tables, only this brain's chats, reading only.
Standard library only: this runs in whatever Python the script was started with.
"""
import json
import os
import sqlite3
import time
from urllib.parse import quote, unquote

_real = sqlite3.connect
_asked = [None]            # when this process last asked for an update


def settings():
    try:
        d = json.loads(os.environ.get("JAVIS_BRAIN_INBOX") or "{}")
    except ValueError:
        return {}
    return d if isinstance(d, dict) and all(isinstance(d.get(k), str) for k in ("db", "copy", "brain", "url")) else {}


def refresh(every=1.0):
    """The path of this brain's copy, up to date. A script that connects in a loop asks the server once a second."""
    s = settings()
    if not s:
        raise sqlite3.OperationalError("Javis gave this program no inbox of its own")
    if _asked[0] is not None and time.monotonic() - _asked[0] < every and os.path.isfile(s["copy"]):
        return s["copy"]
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
    except (OSError, ValueError, http.client.HTTPException) as e:
        raise sqlite3.OperationalError("Javis did not give this brain's inbox: %s: %s" % (type(e).__name__, e))
    if r.status != 200:
        raise sqlite3.OperationalError("Javis did not give this brain's inbox: HTTP %s %s" % (r.status, said[:200]))
    _asked[0] = time.monotonic()
    return s["copy"]


def _file_of(database, uri):
    """(path, what follows "?") of what a script passed to connect()."""
    p = os.fsdecode(database) if isinstance(database, (str, bytes, os.PathLike)) else ""
    if uri and p.startswith("file:"):
        p, _, query = p[5:].partition("#")[0].partition("?")
        if p.startswith("//"):
            p = "/" + p[2:].partition("/")[2]
        return unquote(p), query
    return p, None


def connect(database, *args, **kwargs):
    want = (settings().get("db") or "")
    path, query = _file_of(database, kwargs.get("uri") or (len(args) > 6 and args[6]))
    if not want or not path or path == ":memory:" or os.path.realpath(path) != want:
        return _real(database, *args, **kwargs)
    copy = refresh()
    return _real(copy if query is None else "file:" + quote(copy) + ("?" + query if query else ""), *args, **kwargs)


def install():
    if settings():
        sqlite3.connect = sqlite3.dbapi2.connect = connect
