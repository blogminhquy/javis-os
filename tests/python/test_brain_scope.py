"""A folder outside the brain list used as a brain is recorded, and still accepted.

    python tests/run.py brain_scope      (no network)

A brain is a folder directly under BRAINS_DIR, yet the chat resolver and the hub's vault header accept any existing
folder. Before that is locked (step 2), `server/brain_scope.py` records where it happens.

Contract:
1. A folder directly under BRAINS_DIR is a brain of the list. BRAINS_DIR itself, a hidden folder in it, a folder
   deeper inside a brain and a folder elsewhere are not.
2. Using a brain of the list records nothing.
3. Using a folder outside the list records one line per folder and entry point, with the path, the entry point and
   the user, and records it once however often it is used.
4. Nothing is refused: `main._brain_root` and `mcp_hub.resolve_vault` return what they returned before.
5. The record never grows without bound, and a record that cannot be written does not break the caller.
6. An entry of BRAINS_DIR that is a link to a folder elsewhere is a brain of the list, by the chat and by the hub. A
   path that climbs out through such a link with ".." is not.
7. The record is written off the caller's thread, the hub records the user of the turn, and lines handed over while
   the file is trimmed are all kept, whole.
8. Step 2 (B3): the turn of an account other than the owner uses only brains of the list, a linked one named by
   its link or by the folder it points to (how Javis hands it on). Asking for an outside folder gets the default
   brain from the chat resolver, memory included, and no brain from the hub, never a silent swap to another brain;
   the refusal is recorded, once per folder, entry point and user. A turn stamped with nobody is refused too. The
   owner's turn, a customer bot's turn and a request with no turn (gated by its route class) keep the old rules.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import tempfile
import threading
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-brain-scope-"))
_STATE = _TMP / "state"
_BRAINS = _TMP / "brains"
_OUTSIDE = _TMP / "elsewhere" / "My Vault"
for d in (_STATE, _BRAINS / "Work", _BRAINS / "Work" / "notes", _BRAINS / ".trash", _OUTSIDE):
    d.mkdir(parents=True)
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["BRAINS_DIR"] = str(_BRAINS)

import brain_scope as bs   # noqa: E402
import main                # noqa: E402
import mcp_hub             # noqa: E402
import turn_context        # noqa: E402
import identity            # noqa: E402

_fails = []
LOG = _STATE / bs.LOG_NAME


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {detail}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


def rows():
    bs.flush()
    return [json.loads(x) for x in LOG.read_text(encoding="utf-8").splitlines()] if LOG.exists() else []


# 1. What is in the list
check("a folder under BRAINS_DIR is a brain", bs.listed(_BRAINS / "Work", _BRAINS))
check("so is the default brain", bs.listed(main._default_brain_dir(), _BRAINS))
check("BRAINS_DIR itself is not", not bs.listed(_BRAINS, _BRAINS))
check("a hidden folder in it is not", not bs.listed(_BRAINS / ".trash", _BRAINS))
check("a folder inside a brain is not", not bs.listed(_BRAINS / "Work" / "notes", _BRAINS))
check("a folder elsewhere is not", not bs.listed(_OUTSIDE, _BRAINS))
check("a path written another way is the same brain", bs.listed(str(_BRAINS / "Work" / "notes" / ".."), _BRAINS))

# 2. A brain of the list records nothing
check("the listed brain is returned as given", main._brain_root(str(_BRAINS / "Work")) == str(_BRAINS / "Work"))
check("the default brain by its short name", main._brain_root("brain") == str(main._default_brain_dir()))
check("a folder that is gone falls back to the default",
      main._brain_root(str(_TMP / "gone")) == str(main._default_brain_dir()))
check("none of these is recorded", rows() == [])

# 3 and 4. A folder outside the list: accepted as before, recorded once
check("an outside folder is still accepted", main._brain_root(str(_OUTSIDE)) == str(_OUTSIDE))
got = rows()
check("and recorded with its path", len(got) == 1 and got[0]["path"] == str(_OUTSIDE.resolve()), str(got))
check("with the entry point", got and got[0]["where"].startswith("chat:"), str(got))
check("with a user field and a time", got and "user" in got[0] and got[0]["ts"] > 0)
for _ in range(50):
    main._brain_root(str(_OUTSIDE))
check("used again from the same place: still one line", len(rows()) == 1)

root, source, bad = mcp_hub.resolve_vault(str(_OUTSIDE))
check("the hub still accepts an outside vault header", (root, source, bad) == (str(_OUTSIDE.resolve()), "header", ""))
got = rows()
check("the hub records it as its own entry point",
      len(got) == 2 and got[1]["where"] == "hub:vault-header" and got[1]["path"] == str(_OUTSIDE.resolve()), str(got))
mcp_hub.resolve_vault(str(_BRAINS / "Work"))
check("a listed brain through the hub records nothing", len(rows()) == 2)
check("recorded() reads the lines back", [r["where"] for r in bs.recorded()] == [r["where"] for r in got])

# 5. Bounded, and never in the way
LOG.write_text("\n".join(json.dumps({"ts": 1, "path": "/x/%d" % i, "where": "old", "user": ""})
                         for i in range(6000)) + "\n", encoding="utf-8")
check("the test file is past the limit", LOG.stat().st_size > bs.MAX_BYTES)
bs.note(_TMP / "elsewhere", _BRAINS, "test:rotate")
bs.flush()
check("past the limit the older half is dropped", LOG.stat().st_size < bs.MAX_BYTES and rows()[-1]["where"] == "test:rotate")
_real = bs._log_path
try:
    bs._log_path = lambda: _TMP / "no-such-folder" / "x.jsonl"
    check("a record that cannot be written does not raise", bs.note(_TMP, _BRAINS, "test:unwritable") is True)
    check("and the writer goes on after it", bs.flush())
finally:
    bs._log_path = _real
check("a value that is not a path does not raise", bs.note("\0bad", _BRAINS, "test:bad") in (True, False))
main._brain_paths_changed()
check("after brains change the answer is decided again", bs._listed == {})

# 6. A brain of the list kept on another drive, through a link in BRAINS_DIR
_FAR = _TMP / "other-drive" / "Shop"
(_FAR / "notes").mkdir(parents=True)
(_TMP / "other-drive" / "Secret").mkdir()
try:
    os.symlink(_FAR, _BRAINS / "Shop", target_is_directory=True)
    _links = True
except (OSError, NotImplementedError):
    _links = False
    print("skip links: this system cannot make one")
if _links:
    main._brain_paths_changed()
    before = len(rows())
    check("a linked entry of BRAINS_DIR is a brain of the list", bs.listed(_BRAINS / "Shop", _BRAINS))
    check("the chat accepts it and records nothing",
          main._brain_root(str(_BRAINS / "Shop")) == str(_BRAINS / "Shop") and len(rows()) == before)
    mcp_hub.resolve_vault(str(_BRAINS / "Shop"))
    check("the hub records nothing for it either", len(rows()) == before, str(rows()[before:]))
    check("climbing out through the link is not a brain of the list",
          not bs.listed(str(_BRAINS / "Shop" / ".." / "Secret"), _BRAINS))
    check("a folder inside the linked brain is not one", not bs.listed(_BRAINS / "Shop" / "notes", _BRAINS))
    check("the far folder named directly is the same brain", bs.listed(_FAR, _BRAINS))
    check("a folder beside it is not", not bs.listed(_TMP / "other-drive" / "Secret", _BRAINS))
    hidden = _BRAINS / ".old"
    os.symlink(_TMP / "other-drive" / "Secret", hidden, target_is_directory=True)
    main._brain_paths_changed()
    check("a hidden link is not a brain of the list", not bs.listed(hidden, _BRAINS))
    check("nor is the folder it points to", not bs.listed(_TMP / "other-drive" / "Secret", _BRAINS))
    # A brains folder written with ".." after a link: the real folder is where the system goes, not the text.
    _deep = _TMP / "data" / "deep"
    _deep.mkdir(parents=True)
    (_TMP / "data" / "brains" / "Real").mkdir(parents=True)
    (_TMP / "x" / "brains" / "Other").mkdir(parents=True)
    os.symlink(_deep, _TMP / "x" / "link", target_is_directory=True)
    _odd = str(_TMP / "x" / "link" / ".." / "brains")
    check("with a brains folder written through a link and '..', its real entries are brains of the list",
          bs.listed(_TMP / "data" / "brains" / "Real", _odd))
    check("and a folder the text alone points at is not",
          not bs.listed(_TMP / "x" / "brains" / "Other", _odd))
    os.symlink(_BRAINS, _TMP / "brains-link", target_is_directory=True)
    check("an entry named through a link to the brains folder is a brain of the list",
          bs.listed(_TMP / "brains-link" / "Work", _BRAINS))

# 7. Off the caller's thread, with the user, and whole across a trim
_threads = []
_real_append = bs._append
bs._append = lambda line: (_threads.append(threading.current_thread()), _real_append(line))
try:
    bs.note(_TMP / "elsewhere" / "x1", _BRAINS, "test:thread")
    bs.flush()
finally:
    bs._append = _real_append
check("the line is written by another thread", _threads and _threads[0] is not threading.current_thread())
_UHUB = _TMP / "hub-vault"
_UHUB.mkdir()
_tok = turn_context.bind({"user_id": "tam"})
try:
    mcp_hub.resolve_vault(str(_UHUB))
finally:
    turn_context.reset(_tok)
got = [r for r in rows() if r["path"] == str(_UHUB.resolve())]
check("the hub records the user of the turn", got and got[0]["user"] == "tam", str(got))
LOG.write_text("\n".join(json.dumps({"ts": 1, "path": "/y/%d" % i, "where": "old", "user": ""})
                         for i in range(6000)) + "\n", encoding="utf-8")
_many = [_TMP / "burst" / str(i) for i in range(300)]
_ts = [threading.Thread(target=bs.note, args=(m, _BRAINS, "test:burst")) for m in _many]
for t in _ts:
    t.start()
for t in _ts:
    t.join()
burst = [r for r in rows() if r["where"] == "test:burst"]
check("every line handed over during a trim is kept", len(burst) == len(_many), str(len(burst)))
check("no stray file is left beside the record",
      [x.name for x in _STATE.iterdir() if x.name.startswith("." + bs.LOG_NAME)] == [])

# 8. Step 2: brains of the list only, for anyone but the owner
_B3 = _TMP / "b3-outside"
_B3.mkdir()
_default = str(main._default_brain_dir())


def as_turn(turn, fn, *a):
    tok = turn_context.bind(turn)
    try:
        return fn(*a)
    finally:
        turn_context.reset(tok)


check("another account's turn asking for an outside folder gets the default brain",
      as_turn({"user_id": "tam"}, main._brain_root, str(_B3)) == _default)
got = [r for r in rows() if r["path"] == str(_B3.resolve())]
check("and the refusal is recorded with its user",
      got and got[-1]["where"].startswith("refused:chat:") and got[-1]["user"] == "tam", str(got))
check("it still gets a brain of the list it names",
      as_turn({"user_id": "tam"}, main._brain_root, str(_BRAINS / "Work")) == str(_BRAINS / "Work"))
if _links:
    check("a linked brain of the list too",
          as_turn({"user_id": "tam"}, main._brain_root, str(_BRAINS / "Shop")) == str(_BRAINS / "Shop"))
check("a turn stamped with nobody is refused as well",
      as_turn({"user_id": ""}, main._brain_root, str(_B3)) == _default)
check("the owner's turn keeps any folder", as_turn({"user_id": "owner"}, main._brain_root, str(_B3)) == str(_B3))
check("so does a customer bot's turn, which names no account",
      as_turn({"la_chu": False}, main._brain_root, str(_B3)) == str(_B3))
_ctok = identity.bind_connection(identity.user("lan"))
try:
    # A public route (a shared file) serves records the owner made; a route opened to accounts checks its own brain.
    check("a request with no turn is left to its route class, whoever is signed in",
          main._brain_root(str(_B3)) == str(_B3))
finally:
    identity.reset_connection(_ctok)
_mem = as_turn({"user_id": "tam"}, main._brain_memory_dir, str(_B3))
check("the refused turn's memory is the default brain's, and nothing is made in the outside folder",
      str(_mem).startswith(_default) and not (_B3 / "memory").exists(), str(_mem))
check("the owner's turn keeps the outside folder's memory",
      str(as_turn({"user_id": "owner"}, main._brain_memory_dir, str(_B3))).startswith(str(_B3)))
_B3b = _TMP / "b3-twice"
_B3b.mkdir()
for _who in ("tam", "lan", "tam"):
    as_turn({"user_id": _who}, main._brain_root, str(_B3b))
got = [(r["where"], r["user"]) for r in rows() if r["path"] == str(_B3b.resolve())]
check("a second account refused on the same folder from the same place is recorded too, each once",
      sorted(got) == [("refused:chat:as_turn", "lan"), ("refused:chat:as_turn", "tam")], str(got))

check("through the hub, another account naming an outside folder gets no brain at all",
      as_turn({"user_id": "tam"}, mcp_hub.resolve_vault, str(_B3)) == (None, mcp_hub.REFUSED, str(_B3)))
_why = mcp_hub._chan_doan_thieu_brain(str(_B3), True)
check("and is told the folder is not one it may use, not that it does not exist",
      "only the brain its chat is in" in _why and "không có thật" not in _why and str(_B3) not in _why, _why)
# D10 (2026-12-17): another account's hub call uses only the brain its turn was stamped with, and only while the
# account is given that brain: the grant is asked by the brain list's name for the folder when the turn has none.
_WORK_TURN = {"user_id": "tam", "brain": str(_BRAINS / "Work")}
check("D10: a turn in a brain its account was never given gets none",
      as_turn(_WORK_TURN, mcp_hub.resolve_vault, str(_BRAINS / "Work"))[1] == mcp_hub.REFUSED)
import access              # noqa: E402
import accounts            # noqa: E402
import config as _c        # noqa: E402
_cfg = _c.read_settings()
_cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), _c.hash_password("owner-pass-1")))}
_c.write_settings(_cfg)
accounts.create("tam", "Tam")
access.set_provider(lambda q: q.get("kind") == "brain" and q.get("brain") in ("Work", "Shop"), "test-brain-scope")
check("and the brain of the list its turn is in is used",
      as_turn(_WORK_TURN, mcp_hub.resolve_vault, str(_BRAINS / "Work"))[:2]
      == (str((_BRAINS / "Work").resolve()), "header"))
check("D10: a turn with no brain gets none, even naming a brain of the list",
      as_turn({"user_id": "tam"}, mcp_hub.resolve_vault, str(_BRAINS / "Work"))[1] == mcp_hub.REFUSED)
if _links:
    _SHOP_TURN = {"user_id": "tam", "brain": str(_BRAINS / "Shop")}
    check("a linked brain of the list too, through the hub",
          as_turn(_SHOP_TURN, mcp_hub.resolve_vault, str(_BRAINS / "Shop"))[1] == "header")
    _sent = mcp_hub.vault_header_value(str(_BRAINS / "Shop"))
    check("and in the form Javis writes into the header, which is the folder the link points to",
          as_turn(_SHOP_TURN, mcp_hub.resolve_vault, _sent)[1] == "header", _sent)
    check("the chat resolver takes that form too",
          as_turn({"user_id": "tam"}, main._brain_root, str(_FAR)) == str(_FAR))
    os.unlink(_BRAINS / "Shop")
    main._brain_paths_changed()
    check("once the link is gone, the folder it pointed to is outside again",
          as_turn({"user_id": "tam"}, main._brain_root, str(_FAR)) == _default)
    os.symlink(_FAR, _BRAINS / "Shop", target_is_directory=True)
    main._brain_paths_changed()
_real_open = mcp_hub._brain_dang_mo
mcp_hub._brain_dang_mo = lambda: (str(_B3), "phien")
try:
    check("with no header, an outside brain used last is not handed to another account",
          as_turn({"user_id": "tam"}, mcp_hub.resolve_vault, None)[0] is None)
    check("D10: with no header, the account's turn uses its own brain, never the brain used last",
          as_turn(_WORK_TURN, mcp_hub.resolve_vault, None)[0] == str((_BRAINS / "Work").resolve()))
    check("but is to the owner, as before", as_turn({"user_id": "owner"}, mcp_hub.resolve_vault, None)[:2]
          == (str(_B3), "phien"))
finally:
    mcp_hub._brain_dang_mo = _real_open
check("the owner naming an outside folder through the hub is served as before",
      as_turn({"user_id": "owner"}, mcp_hub.resolve_vault, str(_B3))[:2] == (str(_B3.resolve()), "header"))
check("usable() refuses another account when the folder cannot even be read",
      bs.usable("\0bad", _BRAINS, "tam") is False and bs.usable("\0bad", _BRAINS, "") is True)

# A link added or removed by hand counts within RECHECK_S, and not before: the answer is kept that long.
_clock = [1000.0]
_real_time = bs.time


class _Clock:
    @staticmethod
    def monotonic():
        return _clock[0]


bs.time = _Clock
try:
    bs.forget()
    _LATE = _TMP / "late-target"
    _LATE.mkdir()
    check("recheck: a far folder is outside", not bs.listed(_LATE, _BRAINS))
    try:
        os.symlink(_LATE, _BRAINS / "Late", target_is_directory=True)
        _clock[0] += bs.RECHECK_S / 2
        check("recheck: a link made by hand is not seen while the answer is kept", not bs.listed(_LATE, _BRAINS))
        _clock[0] += bs.RECHECK_S
        check("recheck: it is seen once RECHECK_S has passed", bs.listed(_LATE, _BRAINS))
        os.unlink(_BRAINS / "Late")
        _clock[0] += bs.RECHECK_S + 1
        check("recheck: and a link removed by hand stops counting the same way", not bs.listed(_LATE, _BRAINS))
    except (OSError, NotImplementedError) as e:
        print(f"skip recheck links: {e}")
finally:
    bs.time = _real_time
    bs.forget()


class _Stat:
    st_mode = 0o040755      # a folder to os.path.islink, which reads os.lstat too
    st_reparse_tag = bs._JUNCTION_TAG


_real_isjunction = getattr(os.path, "isjunction", None)
_real_lstat = bs.os.lstat
try:
    if _real_isjunction is not None:
        del os.path.isjunction
    bs.os.lstat = lambda p: _Stat()
    check("a Windows junction on Python before 3.12 is a link (reparse tag)", bs._is_link(str(_TMP)))
    bs.os.lstat = lambda p: type("S", (), {"st_mode": 0o040755, "st_reparse_tag": 0})()
    check("a plain folder there is not", not bs._is_link(str(_TMP)))
finally:
    bs.os.lstat = _real_lstat
    if _real_isjunction is not None:
        os.path.isjunction = _real_isjunction

if _fails:
    raise SystemExit(f"FAILED: {_fails}")
print("ALL OK")
