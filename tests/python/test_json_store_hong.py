"""json_store (#2505, #2512): a read error never moves a valid store aside, never writes an empty store over it.

    python tests/run.py json_store_hong

Offline. Reading `channel_accounts.json` / `chatbots.json` failed with EMFILE ("Too many open files") on a macOS
server, and each store renamed its valid file to `.json.hong`, so every bot channel vanished; the next failure
renamed again over the first `.hong`. Here every JSON store that used to do that is read while the read raises
OSError(EMFILE), then fed broken JSON twice.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import contextlib
import errno
import json
import os
import pathlib
import sys
import tempfile
from pathlib import Path

_STATE = tempfile.mkdtemp(prefix="javis-jsonstore-")
os.environ["JAVIS_STATE_DIR"] = _STATE

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

_fails = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        _fails.append(name)


import json_store  # noqa: E402
import channel_accounts  # noqa: E402
import chatbot_store  # noqa: E402
import coding_store  # noqa: E402
import github_repos  # noqa: E402
import mcp_store  # noqa: E402
import my_tasks  # noqa: E402

for mod in (channel_accounts, chatbot_store, coding_store, github_repos):
    if _STATE not in str(mod.STORE_PATH):
        print(f"FAIL {mod.__name__} store is not in the temp folder: {mod.STORE_PATH}. STOP.")
        sys.exit(1)
if _STATE not in str(mcp_store.STORE):
    print(f"FAIL mcp_store is not in the temp folder: {mcp_store.STORE}. STOP.")
    sys.exit(1)

_real_read_text = pathlib.Path.read_text


@contextlib.contextmanager
def emfile(path):
    """Every read of `path` fails the way it did on the reporter's server."""
    target = str(path)

    def fake(self, *a, **k):
        if str(self) == target:
            raise OSError(errno.EMFILE, "Too many open files")
        return _real_read_text(self, *a, **k)
    pathlib.Path.read_text = fake
    try:
        yield
    finally:
        pathlib.Path.read_text = _real_read_text


def quarantined(path):
    return sorted(p.name for p in Path(path).parent.iterdir() if p.name.startswith(Path(path).name + "."))


def fresh_process(path, drop=None):
    """As after a restart: nothing remembered, nothing kept."""
    json_store.forget(path)
    if drop is not None:
        drop()


# ============================================================
# 1. channel_accounts / chatbots: the reported stores, read through kept.Value
# ============================================================
for mod, key, row in ((channel_accounts, "accounts", {"id": "acc_1", "channel": "telegram", "label": "Shop"}),
                      (chatbot_store, "bots", {"id": "bot_1", "name": "CSKH", "accounts": []})):
    n = mod.__name__
    p = mod.STORE_PATH
    good = {"version": 1, key: [row]}
    p.write_text(json.dumps(good), encoding="utf-8")
    fresh_process(p, mod._TEXT.drop)

    # 1a. the very first read fails: the file stays, nothing is written over it
    with emfile(p):
        d = mod._load()
        check(f"{n}: EMFILE on the first read does not move the file aside", p.is_file() and not quarantined(p))
        check(f"{n}: EMFILE with nothing to fall back on gives an Unreadable empty store",
              isinstance(d, json_store.Unreadable) and d.get(key) == [])
        d[key].append({"id": "new"})
        try:
            mod._save(d)
            refused = False
        except json_store.StoreUnreadable:
            refused = True
        check(f"{n}: saving that empty stand-in is refused", refused)
    check(f"{n}: the file still holds the saved row", json.loads(p.read_text(encoding="utf-8")) == good)

    # 1b. a good read, then a failing one: the last good copy is used
    mod._TEXT.drop()
    check(f"{n}: a good read sees the row", [r["id"] for r in mod._load()[key]] == [row["id"]])
    mod._TEXT.drop()
    with emfile(p):
        d = mod._load()
    check(f"{n}: EMFILE after a good read gives the last good copy",
          not isinstance(d, json_store.Unreadable) and [r["id"] for r in d[key]] == [row["id"]])
    check(f"{n}: and the file is still in place", p.is_file() and not quarantined(p))

    # 1c. a save is the newest good copy
    d = mod._load()
    d[key].append(dict(row, id=row["id"] + "b"))
    mod._save(d)
    with emfile(p):
        d = mod._load()
    check(f"{n}: after a save the fallback is what was saved", len(d[key]) == 2)

    # 1d. broken JSON is moved aside, a second break never overwrites the first copy
    p.write_text("{ not json", encoding="utf-8")
    mod._TEXT.drop()
    d = mod._load()
    check(f"{n}: broken JSON is moved to .json.hong", quarantined(p) == [p.name + ".hong"] and not p.exists())
    check(f"{n}: and the store starts empty (a normal store, writable)",
          d.get(key) == [] and not isinstance(d, json_store.Unreadable))
    p.write_text("{ broken again", encoding="utf-8")
    mod._TEXT.drop()
    mod._load()
    q = quarantined(p)
    check(f"{n}: a second break gets its own name", len(q) == 2 and q[0] == p.name + ".hong"
          and q[1].startswith(p.name + ".hong-"))
    check(f"{n}: the first .hong is untouched",
          (p.parent / (p.name + ".hong")).read_text(encoding="utf-8") == "{ not json")

# The public read of channel accounts keeps working through a read error once the store was read.
channel_accounts.STORE_PATH.write_text(json.dumps({"version": 1, "accounts": [
    {"id": "acc_9", "channel": "telegram", "label": "Kept"}]}), encoding="utf-8")
channel_accounts._TEXT.drop()
channel_accounts.list_accounts()
channel_accounts._TEXT.drop()
with emfile(channel_accounts.STORE_PATH):
    ids = [a["id"] for a in channel_accounts.list_accounts()]
check("list_accounts under EMFILE still lists the account", ids == ["acc_9"])

# ============================================================
# 2. coding.json, github.json, mcp_servers.json: plain file reads
# ============================================================
for name, p, load, save, empty_key, good in (
        ("coding_store", coding_store.STORE_PATH, coding_store._load, coding_store._save, "thu_muc",
         {"version": 2, "thu_muc": [{"id": "r1", "path": "/x"}], "phien": {}}),
        ("github_repos", github_repos.STORE_PATH, github_repos._load, github_repos._save, "repos",
         {"version": 1, "repos": [{"full_name": "a/b"}], "bases": {}}),
        ("mcp_store", mcp_store.STORE, mcp_store._load, mcp_store._save, "connections",
         {"version": 2, "connections": [{"id": "c1", "connector_id": "custom", "label": "POS"}]})):
    p.write_text(json.dumps(good), encoding="utf-8")
    fresh_process(p)
    with emfile(p):
        d = load()
        check(f"{name}: EMFILE keeps the file", p.is_file() and not quarantined(p))
        check(f"{name}: EMFILE gives an empty store marked Unreadable",
              isinstance(d, json_store.Unreadable) and d.get(empty_key) == [])
        try:
            save(d)
            refused = False
        except json_store.StoreUnreadable:
            refused = True
        check(f"{name}: saving it is refused", refused)
    check(f"{name}: file content unchanged", json.loads(p.read_text(encoding="utf-8")) == good)
    load()
    with emfile(p):
        check(f"{name}: EMFILE after a good read gives the last good copy", len(load()[empty_key]) == 1)
    p.write_text("{ nope", encoding="utf-8")
    load()
    tag = "broken" if name == "github_repos" else "hong"
    check(f"{name}: broken JSON moved aside as .{tag}", quarantined(p) == [f"{p.name}.{tag}"])

# ============================================================
# 3. my-tasks.json in a brain
# ============================================================
root = Path(tempfile.mkdtemp(prefix="javis-jsonstore-brain-"))


def _write(path, text):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(text, encoding="utf-8")


mt = my_tasks.MyTasks(my_tasks.MyTasksDeps(brain_root=lambda b: str(root), atomic_write_text=_write))
mt.create("b", {"title": "Call Lan"})
tp = mt._path("b")
fresh_process(tp)
with emfile(tp):
    d = mt.load("b")
    check("my_tasks: EMFILE keeps the task file", tp.is_file() and not quarantined(tp))
    try:
        mt.create("b", {"title": "Second"})
        refused = False
    except json_store.StoreUnreadable:
        refused = True
    check("my_tasks: creating a task while the file cannot be read is refused, not written over", refused)
check("my_tasks: the first task survived", [t["title"] for t in mt.load("b")["tasks"]] == ["Call Lan"])
with emfile(tp):
    check("my_tasks: EMFILE after a good read gives the last good copy",
          [t["title"] for t in mt.load("b")["tasks"]] == ["Call Lan"])
tp.write_text("[1, 2", encoding="utf-8")
check("my_tasks: broken JSON starts empty", mt.load("b")["tasks"] == [])
check("my_tasks: and the broken file is kept aside", quarantined(tp) == [tp.name + ".hong"])

# ============================================================
# 4. No store renames its file on any exception any more
# ============================================================
for f in ("channel_accounts.py", "chatbot_store.py", "coding_store.py", "github_repos.py", "my_tasks.py",
          "mcp_store.py"):
    src = (SERVER / f).read_text(encoding="utf-8")
    check(f"{f}: no own rename to a quarantine name", ".json.hong" not in src and ".json.broken" not in src
          and ".broken-" not in src)

# ============================================================
# 5. The server lifts launchd's 256 open-file soft limit at startup
# ============================================================
import fd_limit  # noqa: E402
try:
    import resource
except ImportError:
    resource = None
if resource is not None:
    soft0, hard0 = resource.getrlimit(resource.RLIMIT_NOFILE)
    if hard0 == resource.RLIM_INFINITY or hard0 >= 2048:
        resource.setrlimit(resource.RLIMIT_NOFILE, (256, hard0))
        got = fd_limit.raise_soft_limit(log=lambda m: None)
        check("a 256 soft limit is lifted to at least 1024", got >= 1024
              and resource.getrlimit(resource.RLIMIT_NOFILE)[0] == got)
        check("never above the hard limit", hard0 == resource.RLIM_INFINITY or got <= hard0)
        check("a limit already high enough is left alone", fd_limit.raise_soft_limit(want=512, log=lambda m: None) == got)
        resource.setrlimit(resource.RLIMIT_NOFILE, (soft0, hard0))
main_head = (SERVER / "main.py").read_text(encoding="utf-8")[:3000]
check("main.py raises the limit early, after the port guard",
      0 < main_head.find("port_guard.claim_port()") < main_head.find("fd_limit.raise_soft_limit()"))

print(f"\n{'FAIL' if _fails else 'OK'}: {len(_fails)} failures")
raise SystemExit(1 if _fails else 0)
