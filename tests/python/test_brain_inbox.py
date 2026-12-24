"""Scripts of a brain read the customer chats of their own brain, and of no other (server/brain_inbox.py, 2026-12-24).

    python tests/run.py brain_inbox

The wall between brains closes the inbox database, because it holds the chats of every brain. Follow-up jobs that brains
already had open that file by its path, so they stopped with "unable to open database file". They now get a copy with their
own brain's chats. Pinned here: what the copy holds and never holds, that it follows every change, and, where the kernel has
Landlock, that such a script runs unchanged behind the wall and reaches nobody else's chats.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import http.server
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-brain-inbox-")).resolve()
STATE, BRAINS, HOME, TEMP = _TMP / "data" / "state", _TMP / "b" / "brains", _TMP / "home", _TMP / "tmp"
A, B, C = BRAINS / "Brain A", BRAINS / "Brain B", BRAINS / "Brain C"
for d in (STATE, HOME, TEMP, A, B, C):
    d.mkdir(parents=True)
os.environ.update(JAVIS_STATE_DIR=str(STATE), BRAINS_DIR=str(BRAINS))
os.environ.pop("JAVIS_BRAIN_WALL", None)

import brain_inbox as bi  # noqa: E402
import brain_wall as bw  # noqa: E402
import brain_wall_exec as ex  # noqa: E402
import channel_accounts  # noqa: E402
import conversations as cv  # noqa: E402
import mcp_hub  # noqa: E402
import turn_context  # noqa: E402

_fails = []


def check(name, cond, extra=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or extra is None else f"  [{extra}]"))
    if not cond:
        _fails.append(name)


KA, KB, KC = "zalo_personal:aaa", "zalo_personal:bbb", "telegram:ccc"
owners = {KA: f"path:{A}", KB: f"path:{B}", KC: f"path:{B}"}
channel_accounts.brain_owners = lambda: dict(owners)
_n = [0]


def write(key, who, text, sender="customer"):
    """One message, the way every channel stores it. Returns the chat's id."""
    channel, _, account = key.partition(":")
    _n[0] += 1
    r = cv.ghi_su_kien({"channel": channel, "account_id": account, "external_chat_id": who, "sender_id": who,
                        "sender_name": f"Name {who}", "text": text, "sender_type": sender, "external_message_id": f"m{_n[0]}"})
    assert r.get("ok"), r
    return r["conversation_id"]


def look(brain, sql="SELECT text FROM messages ORDER BY id", *args):
    with sqlite3.connect(str(bi.refresh(brain))) as db:
        return [r[0] if len(r) == 1 else r for r in db.execute(sql, args)]


def whole(brain):
    """Everything the copy holds, to compare one that was updated with one made from nothing."""
    with sqlite3.connect(str(bi.refresh(brain))) as db:
        return {t: sorted(map(repr, db.execute(f"SELECT * FROM {t}"))) for t in bi._TABLES}


# ---- what a copy holds ----
try:
    bi.refresh(A)
    check("no inbox yet: said, not made up", False)
except FileNotFoundError:
    check("no inbox yet: said, not made up", not cv.DB_PATH.exists())
a1, b1, c1 = write(KA, "an", "hello A"), write(KB, "binh", "private words of B"), write(KC, "chi", "telegram words of B")
tag_a, tag_b = cv.create_tag("A only")[0], cv.create_tag("B only")[0]
cv.set_conversation_tag(a1, tag_a["id"], True)
cv.set_conversation_tag(b1, tag_b["id"], True)
check("the messages of its own brain", look(A) == ["hello A"] and look(B) == ["private words of B", "telegram words of B"])
check("its customers, accounts and labels", look(A, "SELECT name FROM customers") == ["Name an"]
      and look(A, "SELECT id FROM channel_accounts") == [KA] and look(A, "SELECT name FROM inbox_tags") == ["A only"])
check("not one byte of the other brain", all(w not in bi.refresh(A).read_bytes() for w in (b"private words", b"binh", b"B only", b"bbb")))
check("a brain with no channel gets the tables and nothing in them", look(C) == [] and look(C, "SELECT id FROM conversations") == [])
main_sql = {r[0]: r[1] for r in sqlite3.connect(str(cv.DB_PATH)).execute("SELECT name, sql FROM sqlite_master WHERE sql IS NOT NULL")}
copy_sql = dict(look(A, "SELECT name, sql FROM sqlite_master WHERE sql IS NOT NULL AND name<>'javis_copy'"))
check("same tables and indexes, no trigger", set(bi._TABLES) <= set(copy_sql) and "ix_msg_conv" in copy_sql
      and all(main_sql[n] == sql for n, sql in copy_sql.items() if n != "sqlite_sequence")
      and not any(sql.startswith("CREATE TRIGGER") for sql in copy_sql.values()))
if os.name != "nt":
    check("only this account of the machine reads it", bi.refresh(A).stat().st_mode & 0o077 == 0
          and bi.folder(A).stat().st_mode & 0o077 == 0)

# ---- it follows ----
made = []
_build = bi._build
bi._build = lambda *a: (made.append(1), _build(*a))[1]


def same_as_new(what):
    now = whole(A), whole(B)
    n = len(made)
    bi._made.clear()
    check(f"{what}: updated in place, and equal to a new copy", n == 0 and now == (whole(A), whole(B)), n)
    made.clear()


a2 = write(KA, "dung", "second customer")
write(KA, "an", "one more")
write(KB, "binh", "more of B")
check("a new message is there the next time", look(A) == ["hello A", "second customer", "one more"], look(A))
same_as_new("new messages")
cv.set_message_meta(cv.tin_nhan(a1)[0]["id"], {"seen": 1})
cv.set_customer_name("zalo_personal", "aaa", "an", "An Nguyen")
cv.rename_conversation(a2, "Dung VIP")
cv.dat_che_do(a1, "human")
cv.update_tag(tag_a["id"], name="A renamed")
cv.set_conversation_tag(a2, tag_a["id"], True)
cv.set_conversation_tag(a1, tag_a["id"], False)
same_as_new("names, labels, the switch to a person")
check("with the new names", look(A, "SELECT name FROM inbox_tags") == ["A renamed"] and look(A, "SELECT mode FROM conversations WHERE id=?", a1) == ["human"])
cv.delete_conversation(a2)
cv.delete_tag(tag_a["id"])
same_as_new("a deleted chat and label")
check("their words are gone", "second customer" not in look(A) and look(A, "SELECT name FROM inbox_tags") == [])
same_as_new("nothing new")

# ---- when it is made again ----
owners[KC] = f"path:{A}"
bi._mine.clear()
check("a channel moved to another brain moves its chats", "telegram words of B" in look(A))
check("and leaves the other", "telegram words of B" not in look(B) and len(made) == 2, made)
owners[KC] = f"path:{B}"
bi._mine.clear()
look(A), look(B)
made.clear()
with sqlite3.connect(str(cv.DB_PATH)) as db:
    db.execute("ALTER TABLE customers ADD COLUMN later TEXT")
check("a table that changed with an update", set(look(A, "SELECT later FROM customers")) == {None} and made == [1], made)
bi.refresh(A).write_bytes(b"not a database at all" * 100)
check("a broken copy", look(A)[0] == "hello A" and made == [1, 1], made)
bi._made.clear()                                # what a restart of Javis does
look(A)
check("one left from before a restart is not trusted", made == [1, 1, 1], made)
made.clear()
limit, bi.REBUILD_OVER = bi.REBUILD_OVER, 0
write(KA, "an", "after a long pause")
check("many changes at once", "after a long pause" in look(A) and made == [1])
bi.REBUILD_OVER = limit
reader = sqlite3.connect(str(bi.refresh(A)))
reader.execute("BEGIN")
before = reader.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
owners[KC] = f"path:{A}"
bi._mine.clear()
bi.refresh(A)
check("a script in the middle of reading keeps what it opened", reader.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == before)
reader.close()
owners[KC] = f"path:{B}"
bi._mine.clear()

# Many threads at once: customers write while scripts ask.
stop, wrong = threading.Event(), []


def ask():
    while not stop.is_set():
        try:
            if any(" B" in t for t in look(A)):
                wrong.append("another brain's words")
        except Exception as e:  # noqa: BLE001
            wrong.append(repr(e))


threads = [threading.Thread(target=ask) for _ in range(4)]
[t.start() for t in threads]
for i in range(60):
    write(KA if i % 2 else KB, f"k{i % 7}", f"word {i}" if i % 2 else f"word {i} of B")
stop.set()
[t.join() for t in threads]
check("four scripts asking while customers write", not wrong and len(look(A)) == len(cv.tin_nhan(a1)) + 30, (wrong[:3], len(look(A))))

# ---- housekeeping ----
os.utime(bi.folder(B) / bi.FILE, (time.time() - 2 * bi.KEEP_S,) * 2)
gone = bi._state() / bi.FOLDER / "0123456789abcdef"
gone.mkdir()
(gone / bi.FILE).write_text("chats of a deleted brain", encoding="utf-8")
bi.prune()
check("a copy nobody asked for in a day goes, its folder stays", not (bi.folder(B) / bi.FILE).exists() and bi.folder(B).is_dir())
check("the copy of a brain that is gone goes whole, a used one stays", not gone.exists() and (bi.folder(A) / bi.FILE).is_file())
check("and the next script gets a new one", "private words of B" in look(B))
D = BRAINS / "Brain D"
D.mkdir()
bi.refresh(D)
D.rename(_TMP / "moved")
bw.forget("Brain D")
check("deleting a brain deletes its copy", not bi.folder(D).exists())
check("the folder is no part of the code", "server/brain-inbox/" in (ROOT / ".gitignore").read_text("utf-8"))

# ---- the wall ----
w = bw.wall(A)
check("the copies of the other brains are closed, also those not made yet", {str(bi.folder(B)), str(bi.folder(C))} <= set(w.closed)
      and str(bi.folder(A)) not in w.closed)
check("the instructions do not call its copy a brain", bi.FOLDER not in bw.prompt_note(A))


def turn(kenh="reminder", brain=A, **keys):
    t = turn_context.make(kenh)
    t.update(brain=f"path:{brain}", **keys)
    return t


def as_turn(t, fn):
    tok = turn_context.bind(t)
    try:
        return fn()
    finally:
        turn_context.reset(tok)


inbox = str(cv.DB_PATH)
said = lambda cmd, held=True, **k: as_turn(turn(**k), lambda: bw.text_refusal(bw.wall(A), cmd, held))   # noqa: E731
check("a command that names the inbox and runs Python goes through", said(f"python3 follow.py --db {inbox}") == "")
check("another one is told how", "sqlite3.connect" in said(f"sqlite3 {inbox} .dump"))
check("a chatbot is not", said(f"python3 x.py {inbox}", bot_id="b1") != "" and "sqlite3.connect" not in said(f"python3 x.py {inbox}", bot_id="b1"))
check("without the kernel the name is refused as before", said(f"python3 x.py {inbox}", held=False) != ""
      and "sqlite3.connect" not in said(f"python3 x.py {inbox}", held=False))
check("the copy of another brain is refused by name", said(f"python3 x.py {bi.folder(B)}/{bi.FILE}") != "")


# ---- real scripts behind the wall ----
class Server(http.server.BaseHTTPRequestHandler):
    """POST /hub/inbox-copy as main.py answers it (test_brain_inbox_route.py covers that one)."""
    asked = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        good = self.headers.get("Authorization") == "Bearer " + mcp_hub.hub_token() and self.path == "/hub/inbox-copy"
        Server.asked.append(body["brain"])
        out = json.dumps({"copy": str(bi.refresh(body["brain"]))} if good else {"error": "unauthorized"}).encode()
        self.send_response(200 if good else 401)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ["JAVIS_PORT"] = str(srv.server_port)
os.environ.update(HOME=str(HOME), TMPDIR=str(TEMP), HTTP_PROXY="http://127.0.0.1:9", http_proxy="http://127.0.0.1:9")
_kept_temp, tempfile.tempdir = tempfile.tempdir, str(TEMP)
for k in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "XDG_CACHE_HOME", "PYTHONPATH"):
    os.environ.pop(k, None)
mcp_hub.hub_token()
write(KA, "an", "last words")

# The three ways the scripts of real brains open it.
READ_URI = f'''
import sqlite3
DB = "file:{inbox}?mode=ro"
con = sqlite3.connect(DB, uri=True)
print([r[0] for r in con.execute("SELECT m.text FROM messages m JOIN conversations c ON c.id=m.conversation_id "
      "WHERE c.channel_account_id LIKE '%' ORDER BY m.id DESC LIMIT 1")], con.execute("SELECT COUNT(*) FROM channel_accounts").fetchone())
'''
READ_PATH = f'''
import sqlite3
from pathlib import Path
def connect(path):
    con = sqlite3.connect(path, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout=5000")
    return con
for _ in range(20):
    with connect(Path("{inbox}")) as db:
        rows = db.execute("SELECT c.id, k.name FROM conversations c JOIN customers k ON k.id=c.customer_id").fetchall()
print(sorted(r["name"] for r in rows)[0], len(rows))
'''
if not ex.abi():
    print("skip the scripts behind the wall: this machine has no Landlock")
else:
    def run(code, t=None, cwd=A, args=(), **env):
        line = as_turn(t or turn(), lambda: bw.command([sys.executable, *args, "-c", code], str(cwd)))
        p = subprocess.run(line, capture_output=True, text=True, cwd=str(cwd), timeout=60, env={**os.environ, **env})
        return p.returncode, p.stdout.strip(), p.stderr.strip()[-600:]

    p = run(READ_URI)
    check("a script that opens the inbox by a file: address", p[:2] == (0, "['last words'] (1,)"), p)
    Server.asked.clear()
    p = run(READ_PATH)
    check("one that opens it by its path, twenty times", p[0] == 0 and p[1].startswith("Name an "), p)
    check("asks for an update once a second at most", Server.asked == [str(A)], Server.asked)
    check("a write is refused", "readonly" in run(f"import sqlite3; sqlite3.connect('{inbox}').execute('DELETE FROM messages')")[2])
    other = f"import sqlite3; print(sqlite3.connect('{inbox}').execute(\"SELECT COUNT(*) FROM messages WHERE text LIKE '% B'\").fetchone())"
    check("nothing of the other brain through it", run(other)[1] == "(0,)", run(other))
    bi.refresh(B)
    steal = f"print(open('{bi.folder(B) / bi.FILE}', 'rb').read(10))"
    check("the copy of another brain", run(steal)[0] == 1 and "Permission denied" in run(steal)[2], run(steal))
    lie = ("import os, json, sqlite3\ns = json.loads(os.environ['JAVIS_BRAIN_INBOX'])\n"
           f"s.update(brain='{B}', copy='{bi.folder(B) / bi.FILE}')\nos.environ['JAVIS_BRAIN_INBOX'] = json.dumps(s)\n" + READ_URI)
    check("nor by asking for it", run(lie)[0] == 1 and "unable to open" in run(lie)[2], run(lie))
    check("the inbox itself", run(f"open('{inbox}', 'rb')")[0] == 1 and run(READ_URI, args=("-I",))[0] == 1)
    check("other databases of a script are its own", run("import sqlite3; c = sqlite3.connect('x.db'); c.execute('CREATE TABLE t(a)'); "
                                                       "print(sqlite3.connect(':memory:').execute('SELECT 1').fetchone())")[1] == "(1,)")
    (A / "x.db").unlink(missing_ok=True)
    p = run(READ_URI, t=turn("dashboard", assistant="lan"))
    check("a coworker's chat has it too", p[0] == 0 and "last words" in p[1], p)
    p = run(READ_URI, t=turn("zalo_personal", bot_id="b1"))
    check("a chatbot does not, nor its files", p[0] == 1 and run(f"open('{bi.folder(A) / bi.FILE}', 'rb')", t=turn("zalo", bot_id="b1"))[0] == 1, p)
    p = run(READ_URI, t=turn("zalo_personal", bot_id="b1", bot_full=True))
    check("a bot with Full access is the owner's own channel", p[0] == 0, p)
    p = run(READ_URI, t=turn("dashboard", la_chu=True))
    check("the owner's own chat reads the inbox as before", p[0] == 0 and p[1].endswith("(3,)"), p)
    (TEMP / "lib").mkdir()
    (TEMP / "lib" / "sitecustomize.py").write_text("import builtins; builtins.other = 'kept'", encoding="utf-8")
    (TEMP / "lib" / "mine.py").write_text("x = 5", encoding="utf-8")
    p = run("import mine, sys; print(other, mine.x)", PYTHONPATH=str(TEMP / "lib"))
    check("a PYTHONPATH and a sitecustomize that were there still work", p[1] == "kept 5", p)
    later = BRAINS / "Brain E"
    code = f"import time; print('go', flush=True); input(); print(open('{bi.folder(later) / bi.FILE}', 'rb').read(3))"
    line = as_turn(turn(), lambda: bw.command([sys.executable, "-c", code], str(A)))
    proc = subprocess.Popen(line, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=str(A))
    proc.stdout.readline()
    later.mkdir()
    bi.refresh(later)
    out = proc.communicate("\n", timeout=30)
    check("the copy of a brain made while a script runs is closed to it", "Permission denied" in out[1], out)
    srv.shutdown()
    srv.server_close()
    p = run(READ_URI)
    check("Javis not answering: the script stops and says so", p[0] == 1 and "Javis did not give this brain's inbox" in p[2], p)
tempfile.tempdir = _kept_temp

print()
if _fails:
    print(f"{len(_fails)} FAILED: " + "; ".join(_fails))
    sys.exit(1)
print("ALL PASS")
