"""The sign-in session store keeps a hash of each token, never the token.

    python tests/run.py session_store_hashed      (no network)

Until 2026-12-14 `.sessions.json` was {token: timestamp}. Anything able to read that file (an engine with file
access, a backup, a copied state folder) could put a token in a cookie and be signed in as the owner. The store now
keys every session by the SHA-256 of its token.

Contract:
1. A file written by an older version (raw tokens, in both files) is converted when this version starts: the device
   stays signed in, its device details and its "keep me signed in" choice survive, and the raw tokens are off the disk
   right away, not at the next sign-in.
2. After a sign-in neither file holds the token.
3. What the file holds cannot be used to sign in.
4. The id the dashboard shows for a session is the same as before the change.
5. Ending sessions by token, by id and "all but this one" still work.
6. The callers in main.py no longer reach into the store with a token.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import hashlib
import json
import os
import tempfile
import time
from pathlib import Path

_STATE = Path(tempfile.mkdtemp(prefix="javis-session-hash-"))
os.environ["JAVIS_STATE_DIR"] = str(_STATE)

# A state folder left by an older version: raw tokens as keys in both files.
OLD = "old-device-token-AbC_123-xyz"
OLD_SHORT = "old-short-session-token-456"
_now = time.time()
(_STATE / ".sessions.json").write_text(json.dumps({OLD: _now - 3600, OLD_SHORT: _now - 60}), encoding="utf-8")
(_STATE / ".sessions_meta.json").write_text(json.dumps({
    OLD: {"ip": "203.0.113.5", "ua": "Mozilla/5.0 (old)", "last": _now - 120, "last_ip": "203.0.113.5"},
    OLD_SHORT: {"ip": "198.51.100.9", "ua": "Mozilla/5.0 (short)", "last": _now - 30, "remember": False},
}), encoding="utf-8")

import config as c   # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {detail}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


def sha(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def on_disk():
    return ((_STATE / ".sessions.json").read_text(encoding="utf-8")
            + (_STATE / ".sessions_meta.json").read_text(encoding="utf-8"))


# 1. Conversion of an older file
check("an older session is still signed in after the upgrade", c.valid_session(OLD))
check("its device details came along",
      [r for r in c.list_sessions() if r["id"] == sha(OLD)[:16] and r["ip"] == "203.0.113.5"
       and r["ua"] == "Mozilla/5.0 (old)"] != [])
check("an unticked sign-in stays a short session", c.valid_session(OLD_SHORT) and not c.session_remembered(OLD_SHORT))
check("the raw tokens left the disk at startup", OLD not in on_disk() and OLD_SHORT not in on_disk())
stored = json.loads((_STATE / ".sessions.json").read_text(encoding="utf-8"))
check("the file now holds the hashes", set(stored) == {sha(OLD), sha(OLD_SHORT)}, sorted(stored))
check("a second load changes nothing", c._load_sessions() == c.SESSIONS)

# The oldest format was a bare list of tokens.
(_STATE / ".sessions.json").write_text(json.dumps(["list-token-1"]), encoding="utf-8")
check("the bare-list format is converted too", list(c._load_sessions()) == [sha("list-token-1")])
c._save_sessions()

# 2. A new sign-in
t = c.new_session("192.0.2.1", "Mozilla/5.0 (new)", remember=False)
check("a new session is valid", c.valid_session(t))
check("the token of a new sign-in is in neither file", t not in on_disk())
check("the store is keyed by the hash of the token", sha(t) in c.SESSIONS and t not in c.SESSIONS)
check("the device details are keyed the same way", sha(t) in c.SESSION_META and t not in c.SESSION_META)

# 3. The stored value is not a credential
check("the stored key does not sign anyone in", not c.valid_session(sha(t)))
check("nor does the id the dashboard shows", not c.valid_session(c.session_id(t)))
check("a key cannot renew, touch or end a session",
      not c.renew_session(sha(t)) and (c.touch_session(sha(t)), c.drop_session(sha(t)), c.valid_session(t))[2])
check("an empty token is never valid", not c.valid_session("") and c._session_key("") == "")

# 4. The public id is unchanged
check("session_id is the first 16 characters of the SHA-256, as before", c.session_id(t) == sha(t)[:16])
row = [r for r in c.list_sessions(t) if r["current"]]
check("the device list marks the current session by token", len(row) == 1 and row[0]["id"] == c.session_id(t)
      and row[0]["remember"] is False)

# 5. Ending sessions
a, b = c.new_session(), c.new_session()
check("other_session_count leaves out the asking device", c.other_session_count(a) == len(c.SESSIONS) - 1)
check("other_session_count of an unknown token counts every session", c.other_session_count("nope") == len(c.SESSIONS))
check("live_session_keys lists every valid session by key", {sha(a), sha(b), sha(t)} <= set(c.live_session_keys()))
c.SESSIONS[sha(b)] = time.time() - c._SESSION_TTL - 10
check("and leaves out an expired one", sha(b) not in c.live_session_keys())
check("a session ends by its public id", c.drop_session_by_id(c.session_id(a)) and not c.valid_session(a))
c.clear_sessions(keep=t)
check("'sign out my other devices' keeps only the asking device", list(c.SESSIONS) == [sha(t)] and c.valid_session(t))
c.drop_session(t)
check("a session ends by its token", not c.valid_session(t) and not c.SESSIONS)

# 6. main.py goes through config, never into the store with a token
src = open(os.path.join(SERVER, "main.py"), encoding="utf-8").read()
check("main.py does not index the session store itself", "cfgmod.SESSIONS" not in src and "cfgmod.SESSION_META" not in src)
check("the push filter matches sessions by key prefix", "cfgmod.live_session_keys(user)" in src)
push = src[src.index("def _phien_bam("):src.index("def _phien_con_hieu_luc(")]
check("and that prefix is the hash a push subscription keeps",
      "hashlib.sha256(str(token).encode()).hexdigest()[:_PUSH_SESSION_HASH_LEN]" in push)

if _fails:
    raise SystemExit(f"{len(_fails)} check(s) failed")
print("all ok")
