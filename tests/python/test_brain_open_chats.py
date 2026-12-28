"""The owner opens the customer chats and bot logs of one brain to the scripts of the others (issue #2743, 2026-12-28).

    python tests/run.py brain_open_chats

The bots work in one brain and the scripts that watch over them in another. The switch that opens a brain opens its folder;
its customer chats and bot logs lie outside it, in stores of all brains, so those scripts kept failing. Pinned here:
1. The second switch is off until the owner ticks it, works only on a brain that is open, and goes with the first one.
2. With it on, the copy of the inbox of the other brains holds these chats too; off, they are gone at once, from the disk as well.
3. A brain reads the logs of its own bots, and of the brains opened to it: these files, for reading, and no other log.
4. A chatbot that talks to customers gets none of it.
5. POST /brains/share with what=chats, and the list of brains.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-open-chats-")).resolve()
STATE, BRAINS, HOME, TEMP = _TMP / "data" / "state", _TMP / "b" / "brains", _TMP / "home", _TMP / "tmp"
A, B, C = BRAINS / "Brain Default", BRAINS / "Shop", BRAINS / "Other"
for d in (STATE, HOME, TEMP, A, B, C):
    d.mkdir(parents=True)
os.environ.update(JAVIS_STATE_DIR=str(STATE), BRAINS_DIR=str(BRAINS), JAVIS_ALLOWED_HOSTS="testserver")
os.environ.pop("JAVIS_BRAIN_WALL", None)

import brain_inbox as bi  # noqa: E402
import brain_wall as bw  # noqa: E402
import brain_wall_exec as ex  # noqa: E402
import channel_accounts  # noqa: E402
import chatbot_log  # noqa: E402
import chatbot_store  # noqa: E402
import conversations as cv  # noqa: E402
import main  # noqa: E402
import turn_context  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

_fails = []


def check(name, cond, extra=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or extra is None else f"  [{extra}]"))
    if not cond:
        _fails.append(name)


KA, KB, KC = "zalo_personal:aaa", "zalo_personal:bbb", "telegram:ccc"
channel_accounts.brain_owners = lambda: {KA: f"path:{A}", KB: f"path:{B}", KC: f"path:{C}"}
chatbot_store.brains_of_bots = lambda: ({"bota": "", "botb": f"path:{B}", "botc": f"path:{C}", "quiet": f"path:{B}"}, {})
for bot in ("bota", "botb", "botc", "gone"):
    chatbot_log.ghi(bot, {"hoi": f"asked {bot}", "dap": "x"})
for i, (key, text) in enumerate(((KA, "words of A"), (KB, "words of B"), (KC, "words of C"))):
    channel, _, account = key.partition(":")
    assert cv.ghi_su_kien({"channel": channel, "account_id": account, "external_chat_id": f"c{i}", "chat_type": "private",
                           "sender_id": f"c{i}", "sender_name": "N", "text": text, "sender_type": "customer",
                           "external_message_id": f"m{i}"}).get("ok")
LOG = {bot: str(chatbot_log.path_of(bot)) for bot in ("bota", "botb", "botc", "gone", "quiet")}


def look(brain):
    with sqlite3.connect(str(bi.refresh(brain))) as db:
        return [r[0] for r in db.execute("SELECT text FROM messages ORDER BY id")]


def on_disk(brain):
    return b"".join(p.read_bytes() for p in bi.folder(brain).iterdir()) if bi.folder(brain).is_dir() else b""


def as_turn(fn, brain=A, kenh="reminder", **keys):
    t = turn_context.make(kenh)
    t.update(brain=f"path:{brain}", **keys)
    tok = turn_context.bind(t)
    try:
        return fn()
    finally:
        turn_context.reset(tok)


# ---- 1. the switch ----
check("1. off until the owner ticks it", bw.chat_folders() == set() and bw.chats_open_to(A) == [])
check("1. not on a brain that is closed", not bw.set_chats(B, True) and bw.chat_folders() == set())
bw.set_shared(B, True)
check("1. opening the brain alone opens no chats", look(A) == ["words of A"] and not bw.chats_shared(B) and bw.chats_open_to(A) == [])
check("1. on", bw.set_chats(B, True) and bw.chat_folders() == {"Shop"} and bw.chats_open_to(A) == [str(B)] and bw.chats_open_to(B) == [])
bw.set_shared(B, False)
check("1. closing the brain closes them", bw.chats_open_to(A) == [] and not bw.chats_shared(B))
bw.set_shared(B, True)
check("1. and opening it again does not bring them back", bw.chats_open_to(A) == [])

# ---- 2. the copy of the inbox ----
bw.set_chats(B, True)
check("2. the others read its chats next to their own", look(A) == ["words of A", "words of B"] and look(C) == ["words of B", "words of C"], look(A))
check("2. it reads only its own", look(B) == ["words of B"])
check("2. the other brains stay closed", b"words of C" not in on_disk(A))
bw.set_chats(B, False)
check("2. closed: gone from the disk before anyone asks", b"words of B" not in on_disk(A) + on_disk(C))
check("2. and from the next copy", look(A) == ["words of A"] and look(C) == ["words of C"])
bw.set_chats(B, True)
look(A)
bw.set_shared(B, False)
check("2. the same when the whole brain is closed", b"words of B" not in on_disk(A) and look(A) == ["words of A"])
bw.set_shared(B, True)
bw.set_chats(B, True)
look(A)
bw.forget("Shop")
check("2. and when it is deleted", b"words of B" not in on_disk(A) and bw.chat_folders() == set())

# ---- 3. the logs of the bots ----
logs = lambda brain=A, **k: as_turn(lambda: bw.wall(brain).logs, brain, **k)   # noqa: E731
check("3. a brain reads the logs of its own bots", logs() == (LOG["bota"],) and logs(B) == (LOG["botb"],), logs())
bw.set_shared(B, True)
check("3. an open brain does not open its logs", logs() == (LOG["bota"],))
bw.set_chats(B, True)
check("3. the second switch does, for bots that have one", set(logs()) == {LOG["bota"], LOG["botb"]}, logs())
check("3. the folder and the other stores stay closed", {str(STATE / "chatbot-logs"), str(STATE / "conversations.db"),
                                                          str(STATE / "kanban.sqlite3"), str(STATE / "team.sqlite3")} <= set(bw.wall(A).closed))
path = lambda p, **k: as_turn(lambda: bw.path_refusal(bw.wall(A), p, **k))   # noqa: E731
check("3. a file tool reads it", path(LOG["botb"]) == "" and path(LOG["bota"]) == "")
check("3. and does not change it", "reading only" in path(LOG["botb"], writing=True))
check("3. another bot's log is refused, with the ones it may read", "belongs" not in path(LOG["botc"]) and LOG["botb"] in path(LOG["botc"])
      and "botc" not in path(LOG["botc"]).split("may read these logs")[1])
text = lambda cmd, held=False, **k: as_turn(lambda: bw.text_refusal(bw.wall(A), cmd, held), **k)   # noqa: E731
for held in (False, True):
    check(f"3. a command that names it (kernel {held})", text(f"tail -5 {LOG['botb']}", held) == "" and text(f"grep x '{LOG['botb']}' | wc -l", held) == "")
    for cmd in (f"cat {LOG['botc']}", f"cat {STATE}/chatbot-logs/*", f"ls {STATE}/chatbot-logs", f"cat {LOG['botb']}.old",
                f"cat {LOG['botb']} {LOG['botc']}", f"cat {LOG['botb']}/../botc.jsonl"):
        check(f"3. refused (kernel {held}): {cmd.replace(str(STATE), '')}", text(cmd, held) != "")

# ---- 4. a chatbot ----
check("4. a chatbot reads no log", logs(kenh="zalo", bot_id="bota") == () and text(f"cat {LOG['bota']}", bot_id="bota") != "")

# ---- the kernel ----
os.environ.update(HOME=str(HOME), TMPDIR=str(TEMP))
_kept_temp, tempfile.tempdir = tempfile.tempdir, str(TEMP)
for k in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "XDG_CACHE_HOME"):
    os.environ.pop(k, None)
if not ex.abi():
    print("skip the kernel wall: this machine has no Landlock")
else:
    def run(*argv, **k):
        line = as_turn(lambda: bw.command(list(argv), str(A)), **k)
        p = subprocess.run(line, capture_output=True, text=True, cwd=str(A), timeout=60)
        return p.returncode, p.stdout

    check("kernel: its own bot's log and the open one", "asked bota" in run("cat", LOG["bota"])[1] and "asked botb" in run("cat", LOG["botb"])[1])
    check("kernel: no other log, no list of them", run("cat", LOG["botc"])[0] != 0 and run("cat", LOG["gone"])[0] != 0
          and run("ls", str(STATE / "chatbot-logs"))[0] != 0)
    was = Path(LOG["botb"]).read_bytes()
    check("kernel: no change", run("sh", "-c", f"echo x >> '{LOG['botb']}'")[0] != 0 and run("rm", LOG["botb"])[0] != 0
          and Path(LOG["botb"]).read_bytes() == was)
    check("kernel: the stores with every brain's content stay closed", run("cat", str(cv.DB_PATH))[0] != 0)
    check("kernel: a chatbot reads none", run("cat", LOG["bota"], kenh="zalo", bot_id="bota")[0] != 0)
    bw.set_chats(B, False)
    check("kernel: closed again for the next script", run("cat", LOG["botb"])[0] != 0 and run("cat", LOG["bota"])[0] == 0)
    if os.name != "nt":
        real = Path(LOG["bota"])
        real.rename(real.with_suffix(".kept"))
        real.symlink_to(LOG["botc"])
        check("kernel: a log that is a link to another one opens nothing", run("cat", LOG["bota"])[0] != 0)
        real.unlink()
        real.with_suffix(".kept").rename(real)
tempfile.tempdir = _kept_temp
bw.set_shared(B, False)

# ---- 5. the route ----
cl = TestClient(main.app)
row = lambda: next(b for b in cl.get("/brains").json()["brains"] if b["name"] == "Shop")   # noqa: E731
ask = lambda on, what="": cl.post("/brains/share", data={"brain": "Shop", "on": on, "what": what})   # noqa: E731
r = ask("1", "chats")
check("5. chats of a closed brain: open the brain first", r.status_code == 409 and row()["shared_chats"] is False, r.text)
check("5. open the brain", ask("1").json()["shared"] is True and row()["shared"] is True and row()["shared_chats"] is False)
r = ask("1", "chats")
check("5. then its chats", r.json()["shared_chats"] is True and r.json()["shared"] is True and row()["shared_chats"] is True, r.text)
check("5. close only the chats", ask("", "chats").json()["shared"] is True and row()["shared_chats"] is False)
ask("1", "chats")
check("5. close the brain, both are off", ask("").json()["shared_chats"] is False and row()["shared"] is False and row()["shared_chats"] is False)
check("5. the reason a script gets names the box", "ngay bên dưới" in bw.script_hint("unable to open database file", A)
      or "right under it" in bw.script_hint("unable to open database file", A))

print()
if _fails:
    print(f"{len(_fails)} FAILED: " + "; ".join(_fails))
    sys.exit(1)
print("ALL PASS")
