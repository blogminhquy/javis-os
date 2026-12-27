"""Brains are closed to each other for coworkers and background work (server/brain_wall.py, 2026-12-23).

    python tests/run.py brain_wall

A coworker's chat runs a coding engine at Full access, and every brain is a folder next to the others, so a coworker of
one brain could read, search and change another. Two layers close that: what a call names (the Claude Code hook, Javis's
own terminal), and on Linux the kernel (brain_wall_exec.py). The kernel part of this file runs only where Landlock is
there; it says so when it is skipped.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

_TMP = Path(tempfile.mkdtemp(prefix="javis-wall-")).resolve()
STATE, BRAINS = _TMP / "data" / "state", _TMP / "b" / "brains"
HOME, TEMP = _TMP / "home", _TMP / "tmp"
for d in (STATE, BRAINS, HOME, TEMP):
    d.mkdir(parents=True)
os.environ["JAVIS_STATE_DIR"] = str(STATE)
os.environ["BRAINS_DIR"] = str(BRAINS)
os.environ.pop("JAVIS_BRAIN_WALL", None)

A, B, C = BRAINS / "Brain Default", BRAINS / "Brain", BRAINS / "Shop Notes"
for b in (A, B, C):
    (b / "notes").mkdir(parents=True)
    (b / "notes" / "x.md").write_text(f"private words of {b.name}", encoding="utf-8")
COPIES = ("conversations.db.pre-0.154.0", "conversations.db.pre-0.200.0", "team.sqlite3.pre-0.140.0", "team.sqlite3.pre-0.154.0")
for n in ("conversations.db", "later.db", *COPIES):
    (STATE / n).write_text("every chat", encoding="utf-8")

import brain_label  # noqa: E402
import brain_wall as bw  # noqa: E402
import claude_brain_wall as cw  # noqa: E402
import sub_brain  # noqa: E402
import turn_context  # noqa: E402

_fails = []


def check(name, cond, extra=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or extra is None else f"  [{extra}]"))
    if not cond:
        _fails.append(name)


def turn(kenh="dashboard", brain=A, **keys):
    t = turn_context.make(kenh, la_chu=kenh == "dashboard")
    t["brain"] = f"path:{brain}"
    t.update(keys)
    return t


class bound:
    def __init__(self, t):
        self.t = t

    def __enter__(self):
        self.tok = turn_context.bind(self.t)

    def __exit__(self, *a):
        turn_context.reset(self.tok)


# ---- the switch ----
check("a brain is closed until its switch is on", not bw.shared(B))
brain_label.write(B, "Kho 2")
check("on", bw.set_shared(B, True) and bw.shared(B) and bw.shared_folders() == {"Brain"})
check("it is kept outside the brain, so its own work cannot turn it", "shared" not in (B / "Javis/brain.json").read_text("utf-8"))
(C / "Javis").mkdir()
(C / "Javis" / "brain.json").write_text('{"shared": true, "name": "Shop"}', encoding="utf-8")
check("a key written in the brain opens nothing", not bw.shared(C))
check("off", not bw.set_shared(B, False) and not bw.shared(B))
bw.set_shared(B, True)
bw.forget("Brain")
check("a deleted brain leaves nothing for a later one of its name", not bw.shared(B))
_stamp = bw._records_file().stat().st_mtime_ns if bw._records_file().is_file() else 0
bw.forget("Never")
check("nothing to forget, nothing written", (bw._records_file().stat().st_mtime_ns if bw._records_file().is_file() else 0) == _stamp)
check("the folder is no part of the code", "server/brain-wall/" in (Path(__file__).resolve().parents[2] / ".gitignore").read_text("utf-8"))
check("a folder outside the list has no switch", not bw.set_shared(HOME, True))

# ---- the main brain a brain names ----
FORGED = BRAINS / "Forged"
(FORGED / "Javis").mkdir(parents=True)
check("nothing named at the first look", bw.wall(FORGED).read_only == ())
(FORGED / "Javis" / "brain.json").write_text(json.dumps({"parent": B.name}), encoding="utf-8")
check("a main brain written in later by hand opens nothing", bw.wall(FORGED).read_only == () and str(B) in bw.wall(FORGED).closed)
with bound(turn(brain=FORGED, assistant="lan")):
    check("nor for what Javis itself puts into the work's instructions", sub_brain.readable_parent(FORGED) is None)
with bound(turn(brain=FORGED)):
    check("the owner's own chat reads it as before", sub_brain.readable_parent(FORGED) == B)
bw.accept_parent(FORGED)
check("Javis's own change counts", bw.wall(FORGED).read_only == (str(B),))
import shutil  # noqa: E402
shutil.rmtree(FORGED)
bw.set_shared(B, False)
check("records of folders that are gone go", "Forged" not in bw._records())

# ---- a brain another machine deleted ----
import git_brain  # noqa: E402
GONE, MIRROR = BRAINS / "Gone", _TMP / "mirror"
GONE.mkdir()
(MIRROR / ".javis-tombstones").mkdir(parents=True)
(MIRROR / ".javis-tombstones" / "Gone.json").write_text(json.dumps({"name": "Gone", "deleted_at": 4102444800}), encoding="utf-8")
bw.set_shared(GONE, True)
rep = git_brain._apply_tombstones(str(BRAINS), str(MIRROR), str(_TMP / "trash"), [])
GONE.mkdir(exist_ok=True)
check("its open switch goes with it", rep["deleted"] == ["Gone"] and not bw.shared(GONE), rep)
shutil.rmtree(GONE)

# ---- a state folder that takes no write, a link that leads nowhere ----
FULL = BRAINS / "Full"
(FULL / "Javis").mkdir(parents=True)
_replace = os.replace


def _no_room(*a, **k):
    raise OSError(28, "No space left on device")


os.replace = _no_room
try:
    check("work goes on when nothing can be recorded", str(B) in bw.wall(FULL).closed and bw.parent_ok(FULL))
    (FULL / "Javis" / "brain.json").write_text(json.dumps({"parent": B.name}), encoding="utf-8")
    check("and a main brain that cannot be recorded is not read", str(B) in bw.wall(FULL).closed)
finally:
    os.replace = _replace
shutil.rmtree(FULL)
if os.name != "nt":
    (BRAINS / "Aloop").symlink_to(BRAINS / "Aloop")
    check("the brains after a broken link are still closed", {str(B), str(C)} <= set(bw.wall(A).closed))
    (BRAINS / "Aloop").unlink()

# ---- what is closed to whom ----
w = bw.wall(A)
check("the other brains are closed", {str(B), str(C)} <= set(w.closed) and str(A) not in w.closed and not w.read_only)
check("so are the stores of every brain", all(str(STATE / n) in w.closed for n in
                                               ("conversations.db", "conversations.db-wal", "brains-backup", "brain-trash",
                                                "customer_conversations.sqlite3", "later.db", "later.db-wal")))
check("and every copy an update kept of one", all(str(STATE / n) in w.closed for n in COPIES))
check("and the notes that make the sync delete a brain", str(BRAINS / ".javis-tombstones") in w.closed)
check("not the rest of the state folder", str(STATE / "settings.json") not in w.closed and str(STATE / "resonance") not in w.closed)
bw.set_shared(B, True)
w = bw.wall(A)
check("a shared brain is read only", str(B) in w.read_only and str(B) not in w.closed and str(C) in w.closed)
bw.set_shared(B, False)
bw.set_shared(B, True)
bw.set_shared(C, True)
w = bw.wall(A)
check("with every other brain open, what holds them all stays closed", not {str(B), str(C)} & set(w.closed)
      and {str(STATE / "conversations.db"), str(BRAINS / ".javis-tombstones")} <= set(w.closed))
check("and no command is refused for naming the folder of all brains", bw.text_refusal(w, f"ls {BRAINS}") == "")
bw.set_shared(B, False)
bw.set_shared(C, False)
sub_brain.write_parent(C, B.name)
check("a sub brain reads its main brain", str(B) in bw.wall(C).read_only and str(A) in bw.wall(C).closed)
check("a main brain does not read its sub brain", str(C) in bw.wall(B).closed)
sub_brain.write_parent(C, "")
w = bw.wall(A, [str(C / "notes")])
check("a folder the owner attached stays open, the rest of its brain does not",
      bw.path_refusal(w, C / "notes" / "x.md") == "" and bw.path_refusal(w, C / "other.md") != "")
check("a folder that holds every brain opens nothing", str(B) in bw.wall(A, [str(BRAINS)]).closed)

# ---- which work is held ----
check("the owner's chat with Javis Core is not", not bw.walled(turn()) and not bw.walled(turn("telegram", la_chu=True)))
check("no turn is not", not bw.walled(None))
for name, t in (("a coworker's chat", turn(assistant="lan")), ("a coworker on Telegram", turn("telegram", coworker="lan")),
                ("a workflow", turn(coworker="viet-bai")), ("a chatbot", turn("zalo", bot_id="b1")),
                *((k, turn(k)) for k in ("kanban", "loop", "reminder", "background", "team", "pulse", "scout"))):
    check(f"{name} is", bw.walled(t))
check("an account's turn keeps its own rules", not bw.walled(turn(assistant="lan", user_id="u_0123456789abcdef")))
with bound(turn()):
    check("the owner's chat has no wall", bw.current(str(A)) is None and bw.command(["x"], str(A)) == ["x"])
with bound(turn(assistant="lan")):
    check("a coworker's chat has the wall of its brain", bw.current(str(C)).home == str(A))
    os.environ["JAVIS_BRAIN_WALL"] = "off"
    check("the environment turns it off", bw.current(str(A)) is None and bw.prompt_note(A) == "")
    os.environ.pop("JAVIS_BRAIN_WALL")
with bw.coworker(B):
    check("a run no turn stands behind", bw.current("").home == str(B))
check("and only while it runs", bw.current("") is None)

# ---- what a call names ----
w = bw.wall(A)
for cmd in (f"cat {B}/notes/x.md", f'cat "{C}/notes/x.md"', "cat " + str(C).replace(" ", "\\ ") + "/notes/x.md",
            'cat "../Shop Notes/notes/x.md"', "grep -r word ../Brain", f"ls {BRAINS}", f"grep -r word {BRAINS}/*",
            f"sqlite3 {STATE}/conversations.db .dump", f"cat {STATE}/conversations.db-wal", f"cd {STATE}; cat inbox.json",
            "sqlite3 ../../state/conversations.db .dump", "cd ../../state && sqlite3 conversations.db .dump",
            f"cat {STATE}/{COPIES[0]}", f"ls {STATE}/brains-backup", f"ls {BRAINS}/.javis-tombstones"):
    check(f"refused: {cmd.replace(str(_TMP), '')}", bw.text_refusal(w, cmd) != "")
for cmd in (f'cat "{A}/notes/x.md"', "ls notes", "cat ../notes/x.md", 'cat "../Brain Default/notes/x.md"', "git status",
            "python3 tools/brains.py", f"ls {_TMP}/b/other", "cat memory/conversations/today.md", "echo Brainstorm ../Brains",
            "cat Javis/brain.json", f"ls server{BRAINS}", f"curl -s https://my.site{BRAINS}/Brain", f"mkdir -p notes{BRAINS}",
            "grep -rn 'conversations.db' server/", "sqlite3 ./data/kanban.sqlite3", f"cat {STATE}/settings.json"):
    check(f"allowed: {cmd.replace(str(_TMP), '')}", bw.text_refusal(w, cmd) == "", bw.text_refusal(w, cmd))
check("the refusal names the brain and says what the owner can do",
      "Kho 2" in bw.text_refusal(w, f"cat {B}/notes/x.md") and "owner" in bw.text_refusal(w, f"cat {B}/notes/x.md"))
r = lambda name, cwd=str(A), **inp: cw.refusal_for(name, inp, bw.wall(A), cwd)   # noqa: E731
check("what the kernel holds is not guessed from the text", bw.text_refusal(w, "cat ../Brain/readme.md", True) == ""
      and bw.text_refusal(w, f"cat {B}/notes/x.md", True) != ""
      and bw.text_refusal(w, f"tail {STATE}/coding-terminal/s1/out.log | grep inbox.json", True) == "")


def hooked(command, held):
    call = {"tool_name": "Bash", "tool_input": {"command": command}}
    return asyncio.run(cw.make_hook(str(A), str(A), (), held)(call, "t", None)) != {}


check("a process the kernel holds: no guess", not hooked("cat ../Brain/readme.md", w.closed))
check("a brain closed since it started is guessed again", hooked("cat ../Brain/readme.md", [c for c in w.closed if c != str(B)]))
_home = os.environ.get("HOME")
os.environ["HOME"] = str(BRAINS.parent)
if os.name != "nt":
    for cmd in ("cat ~/{0}/Brain/x.md", "cat $HOME/{0}/Brain/x.md", 'cat "${{HOME}}/{0}/Brain/x.md"'):
        check(f"refused: {cmd}", bw.text_refusal(w, cmd.format(BRAINS.name)) != "")
    check("allowed: a folder of that name elsewhere", bw.text_refusal(w, f"cat x~/{BRAINS.name}/Brain/x.md") == "")
os.environ.pop("HOME") if _home is None else os.environ.update(HOME=_home)
check("Read of another brain", r("Read", file_path=str(B / "notes/x.md")) != "")
check("Read through ..", r("Read", file_path="../Brain/notes/x.md") != "")
check("Read in the own brain", r("Read", file_path="notes/x.md") == "" and r("Read", file_path=str(A / "notes/x.md")) == "")
check("Read elsewhere on the machine is not this rule", r("Read", file_path=str(HOME / "x")) == "")
check("Write to another brain", r("Write", file_path=str(B / "new.md"), content="x") != "")
check("Grep over all brains", r("Grep", pattern="word", path=str(BRAINS)) != "" and r("Grep", pattern="word") == "")
check("Glob that leads out", r("Glob", pattern="../*/notes/*.md") != "" and r("Glob", pattern="*/../../*/x.md") != ""
      and r("Glob", pattern=f"{B}/**/*.md") != "" and r("Glob", pattern="**/*.md") == "")
check("Bash", r("Bash", command="cat ../Brain/notes/x.md") != "" and r("Bash", command="ls") == "")
check("PowerShell, the shell of Claude Code on Windows", r("PowerShell", command=f"Get-Content {B}/notes/x.md") != ""
      and r("PowerShell", command="Get-ChildItem") == "")
check("another tool is not judged", r("WebFetch", url=str(B)) == "")
check("the brain's own switch file is the owner's", r("Write", file_path=str(A / "Javis/brain.json"), content="{}") != ""
      and r("Read", file_path=str(A / "Javis/brain.json")) == "")
if os.name != "nt":
    (A / "way").symlink_to(B)
    check("Read through a link", r("Read", file_path=str(A / "way/notes/x.md")) != "")
    (A / "way").unlink()
bw.set_shared(B, True)
check("a shared brain: read and search yes, change no", r("Read", file_path=str(B / "notes/x.md")) == ""
      and r("Grep", pattern="word", path=str(B)) == "" and r("Edit", file_path=str(B / "notes/x.md")) != ""
      and r("Bash", command=f"cat {B}/notes/x.md") == "")
note = bw.prompt_note(A)
check("the instructions name the brain that may be read, not the closed one", "Kho 2" in note and "Shop" not in note)
bw.set_shared(B, False)

# ---- Claude Code's options ----
eng = SimpleNamespace(javis_vault=str(A), cwd=str(A), trial_profile=None)
opts = lambda: SimpleNamespace(hooks={"PostToolUse": ["kept"]}, cli_path=sys.executable)   # noqa: E731
try:
    import claude_agent_sdk  # noqa: F401
    HAVE_SDK = True
except ImportError:
    HAVE_SDK = False
    print("skip the Claude options: claude-agent-sdk is not installed")
if HAVE_SDK:
    with bound(turn()):
        o = cw.add_to_options(eng, opts())
    check("the owner's chat gets no hook", "PreToolUse" not in o.hooks and o.cli_path == sys.executable)
    with bound(turn(assistant="lan")):
        o = cw.add_to_options(eng, opts())
    check("a coworker's chat gets it, next to the others", len(o.hooks["PreToolUse"]) == 1 and o.hooks["PostToolUse"] == ["kept"])
    hook = o.hooks["PreToolUse"][0].hooks[0]
    ask = lambda name, **inp: asyncio.run(hook({"tool_name": name, "tool_input": inp}, None, None))   # noqa: E731
    out = ask("Read", file_path=str(B / "notes/x.md"))
    check("it denies", out.get("hookSpecificOutput", {}).get("permissionDecision") == "deny")
    check("and lets the rest through", ask("Read", file_path=str(A / "notes/x.md")) == {} and ask("Bash", command="ls") == {})
    bw.set_shared(B, True)
    check("a switch turned while the process lives counts at once", ask("Read", file_path=str(B / "notes/x.md")) == {})
    bw.set_shared(B, False)
    real, bw.wall = bw.wall, lambda *a, **k: 1 / 0
    check("a check that breaks refuses a file tool", ask("Read", file_path="notes/x.md") != {} and ask("Bash", command="ls") == {})
    bw.wall = real

    import claude_cli  # noqa: E402
    import claude_warm  # noqa: E402
    engine = claude_cli.claude_engine(system_prompt="x", cwd=str(A), tag="t")
    engine.javis_vault = str(A)
    with bound(turn(assistant="lan")):
        o = engine._options()
    names = lambda o: [h.__name__ for m in (o.hooks or {}).get("PreToolUse", []) for h in m.hooks]   # noqa: E731
    check("the factory installs it, the secret file guard first", names(o)[:2] == ["secret_guard_hook", "brain_wall_hook"], names(o))
    o = claude_warm._warm_options(engine, o, SimpleNamespace(lane=SimpleNamespace(key="k"), steer_hook=None, on_stderr=None))
    check("a kept process keeps both guards", names(o)[:2] == ["secret_guard_hook", "brain_wall_hook"], names(o))

# ---- the kernel ----
os.environ.update(HOME=str(HOME), TMPDIR=str(TEMP))
_kept_temp, tempfile.tempdir = tempfile.tempdir, str(TEMP)
for k in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "XDG_CACHE_HOME"):
    os.environ.pop(k, None)
import brain_wall_exec as ex  # noqa: E402
if not ex.abi():
    print("skip the kernel wall: this machine has no Landlock")
    check("the level says so", bw.level(A) == "soft")
    with bound(turn(assistant="lan")):
        check("and nothing is put in front of the program", bw.command(["x"], str(A)) == ["x"])
else:
    check("this machine can hold a process", bw.available() and bw.level(A) == "hard")

    def run(*argv, t=None, cwd=A):
        with bound(t or turn(assistant="lan")):
            line = bw.command(list(argv), str(cwd))
        p = subprocess.run(line, capture_output=True, text=True, cwd=str(cwd), timeout=60)
        return p.returncode, p.stdout.strip(), p.stderr.strip()

    check("own file", run("cat", "notes/x.md") == (0, "private words of Brain Default", ""))
    check("closed brain", run("cat", str(B / "notes/x.md"))[:2] == (1, ""), run("cat", str(B / "notes/x.md")))
    check("the owner's chat still reads it", run("cat", str(B / "notes/x.md"), t=turn())[0] == 0)
    check("closed store", run("cat", str(STATE / "conversations.db"))[:2] == (1, ""))
    sly = "import os; d='/'.join(['', *" + repr(BRAINS.parts[1:]) + "]); print(open(d + '/Bra' + 'in/notes/x.md').read())"
    p = run("sh", "-c", "yes | head -1; echo done")
    check("a closed pipe ends the program before it, as without the wall", p[1] == "y\ndone" and p[2] == "", p)
    check("a script that hides the path", run(sys.executable, "-c", sly)[1] == "")
    check("a shell it starts, through a link", run("sh", "-c", f"ln -s '{B}' l; cat l/notes/x.md; rm l")[1] == "")
    check("no write, no delete", run("sh", "-c", f"echo x > '{B}/new.md'")[0] != 0 and run("rm", "-rf", str(B / "notes"))[0] != 0
          and (B / "notes/x.md").is_file() and not (B / "new.md").exists())
    check("its own brain, home and temp can be written", run("sh", "-c", "echo 1 > new.md && echo 1 > $HOME/n && echo 1 > $TMPDIR/n "
                                                             "&& mkdir d && mv new.md d/ && rm -r d")[0] == 0)
    bw.set_shared(B, True)
    check("a shared brain is read, not changed", run("cat", str(B / "notes/x.md"))[0] == 0
          and run("sh", "-c", f"echo x > '{B}/new.md'")[0] != 0 and not (B / "new.md").exists())
    bw.set_shared(C, True)
    TOMBS = BRAINS / ".javis-tombstones"
    TOMBS.mkdir(exist_ok=True)
    check("nor deleted through the sync, with every other brain open", run("sh", "-c", f"echo x > '{TOMBS}/Brain.json'")[0] != 0
          and not list(TOMBS.iterdir()) and run("cat", str(STATE / "conversations.db"))[0] != 0)
    bw.set_shared(C, False)
    bw.set_shared(B, False)
    check("a folder the owner attached", run("sh", "-c", "cat x.md && echo 1 > y && rm y", cwd=C / "notes")[0] == 0
          and run("cat", str(C / "Javis" / "brain.json"), cwd=C / "notes")[0] != 0)
    with bound(turn(assistant="lan")):
        prog = bw.program("/bin/cat", str(A))
        again = bw.program("/bin/cat", str(A))
    check("one program file for Claude Code", prog != "/bin/cat" and prog == again
          and subprocess.run([prog, str(A / "notes/x.md")], capture_output=True).returncode == 0
          and subprocess.run([prog, str(B / "notes/x.md")], capture_output=True).returncode == 1)
    bw.set_shared(C, True)
    with bound(turn(assistant="lan")):
        check("another list of brains is another file, so a kept process is not reused", bw.program("/bin/cat", str(A)) != prog)
    bw.set_shared(C, False)
    check("a script cannot be changed from inside", run("sh", "-c", f"echo x >> '{prog}'")[0] != 0)

    # What Javis saves while a turn runs stays readable for that turn (steady_file.py). Before, the first save of
    # settings.json closed it until the turn ended.
    import config  # noqa: E402
    import json_store  # noqa: E402
    import steady_file  # noqa: E402
    shutil.rmtree(STATE / "plugin-data", ignore_errors=True)
    config.update_settings({"workspace_name": "before"})
    loop = ("import sys\nfor line in sys.stdin:\n    try: print(ascii(open(line[1:-1], line[0]).read() if line[0] == 'r' else "
            "open(line[1:-1], 'r+').write('x')), flush=True)\n    except OSError as e: print(type(e).__name__, flush=True)")
    with bound(turn(assistant="lan")):
        line = bw.command([sys.executable, "-c", loop], str(A))
    running = subprocess.Popen(line, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, cwd=str(A))

    def ask(path, how="r"):
        running.stdin.write(f"{how}{path}\n")
        running.stdin.flush()
        return running.stdout.readline().strip()
    SETTINGS = STATE / "settings.json"
    check("a turn reads the settings", "'before'" in ask(SETTINGS).replace('"', "'"))
    if not steady_file.prepare(SETTINGS) or not steady_file.publish(SETTINGS, SETTINGS.read_bytes()):
        print("skip the files that stay readable: this disk has no hard links or no leases")
    else:
        seen = []
        for i in range(2 * steady_file.COUNT):
            config.update_settings({"workspace_name": f"after {i}"})
            seen.append(f"after {i}" in ask(SETTINGS))
        check("and each later version, while it runs", all(seen), seen)
        for i in range(3 * steady_file.COUNT):
            config.update_settings({"workspace_name": f"quick {i}"})
        check("also after many saves at once", f"quick {i}" in ask(SETTINGS))
        seen = []
        for i in range(3):
            json_store.save(STATE / "chatbots.json", {"version": i})
            seen.append(f': {i}' in ask(STATE / "chatbots.json"))
        check("also a file first saved after it started", all(seen), seen)
    (STATE / "plugin-data" / "p").mkdir()
    (STATE / "plugin-data" / "p" / "x").write_text("later", encoding="utf-8")
    check("and what is made later in a folder engines read from", ask(STATE / "plugin-data/p/x") == "'later'")
    (STATE / "later.sqlite3").write_text("every chat", encoding="utf-8")
    (STATE / "else.json").write_text("{}", encoding="utf-8")
    check("a store made later is closed, as is any other new file", ask(STATE / "later.sqlite3") == ask(STATE / "else.json") == "PermissionError")
    check("the other stores and brains too", ask(STATE / "conversations.db") == ask(B / "notes/x.md") == "PermissionError")
    was = SETTINGS.read_bytes()
    check("it writes neither the settings nor their spares", ask(SETTINGS, "w") == "PermissionError" and SETTINGS.read_bytes() == was
          and {ask(s, "w") for s in steady_file.spares(SETTINGS) if s.exists()} <= {"PermissionError"})
    running.stdin.close()
    running.wait(timeout=30)

    os.environ["JAVIS_BRAIN_WALL"] = "soft"
    with bound(turn(assistant="lan")):
        check("soft mode starts the program as it is", bw.command(["x"], str(A)) == ["x"] and bw.level(A) == "soft")
    os.environ.pop("JAVIS_BRAIN_WALL")
    os.environ["HOME"] = str(_TMP / "b")        # brains under the home folder, as on a native install
    check("not used when the home folder is on the way", bw.level(A) == "soft")
    os.environ["HOME"] = str(HOME)
    p = subprocess.run([sys.executable, "-I", "-S", str(SERVER / "brain_wall_exec.py"), "--closed", str(B)], capture_output=True, text=True)
    check("no program, nothing starts", p.returncode == ex.FAILED and "brain wall" in p.stderr)
    # A kernel before 5.19 knows only the first version: files are not moved between folders, everything else works.
    old = ("import sys; sys.path.insert(0, sys.argv[1]); import brain_wall_exec as e, os; e.abi = lambda libc=None: 1; "
           "e.restrict([sys.argv[2]]); os.chdir(sys.argv[3]); os.execvp('sh', ['sh', '-c', sys.argv[4]])")
    first = lambda cmd: subprocess.run([sys.executable, "-c", old, str(SERVER), str(B), str(A), cmd],   # noqa: E731
                                       capture_output=True, text=True, timeout=60)
    check("the first Landlock version closes too", first(f"cat '{B}/notes/x.md'").returncode == 1)
    p = first("echo 1 > f && mkdir -p d1 && mv f d1/ && cat d1/f && rm -r d1")
    check("and mv between folders falls back to a copy", p.returncode == 0 and p.stdout.strip() == "1", p.stderr)

    # A scheduled script that opens the data of another brain: the error says what happened (issue #2743)
    import asyncio  # noqa: E402
    import reminders  # noqa: E402
    scripts = A / "Javis" / "scripts"
    scripts.mkdir(parents=True)
    (scripts / "other.py").write_text(f"import sqlite3; sqlite3.connect('{B}/shop.db').execute('select 1 from t')", encoding="utf-8")
    (scripts / "typo.py").write_text("print('half'); raise ValueError('bad date')", encoding="utf-8")
    jobs = reminders.RemindersFeature(reminders.RemindersDeps(
        brain_root=lambda _b: str(A), atomic_write_text=lambda p, t: None, send_telegram=None, build_system_prompt=lambda _b: "",
        aux_model=lambda: None, safe_tools=[], readonly_tools=[], scheduler_brains=lambda: [str(A)]))
    out, err, code = asyncio.run(jobs._run_script(str(A), "other.py"))
    check("a script kept out of another brain fails with the reason", code == 1 and "unable to open database file" in err
          and "Brain Default" in err.splitlines()[0], err)
    bell = reminders._bell_notice("failed", "Sales", err, {})["summary"]
    (scripts / "deep.py").write_text(f"def f(n):\n    return open('{B}/notes/x.md') if not n else (f(n - 1) or {'0 + ' * 60}0)\nf(9)",
                                     encoding="utf-8")
    out, err, code = asyncio.run(jobs._run_script(str(A), "deep.py"))
    check("a long traceback is cut, the reason never is", "Brain Default" in err.splitlines()[0] and len(err) < 2300
          and "Permission denied" in err.splitlines()[-1], err)
    check("the bell keeps the error itself", "unable to open database file" in bell, bell)
    check("a refusal by a database or a git server is not about the brains", not any(bw.script_hint(e, str(A)) for e in (
        "psycopg2.errors.InsufficientPrivilege: permission denied for table orders",
        "git@github.com: Permission denied (publickey).", "ValueError: bad date", "")))
    check("a refusal worded by a Rust program is", bool(bw.script_hint("rg: /b/data.db: Permission denied (os error 13)", str(A))))
    out, err, code = asyncio.run(jobs._run_script(str(A), "typo.py"))
    check("any other error is what the script printed, nothing added", code == 1 and out.strip() == "half"
          and err.strip().endswith("ValueError: bad date"), err)

    # Javis's own terminal, the shell of the API engines
    import coding_terminal  # noqa: E402
    with bound(turn(assistant="lan")):
        out = coding_terminal.chay(f"cat '{B}/notes/x.md'", "s1", [str(A)], brain_root=str(A))
        check("Javis's terminal says why", out.startswith("ERROR: Javis refused"), out[:120])
        out = coding_terminal.chay("n=in; cat ../Bra$n/notes/x.md; cat notes/x.md", "s1", [str(A)], brain_root=str(A))
        check("and the kernel holds what the text hides", "private words of Brain Default" in out
              and out.count("private words") == 1, out[:300])
    with bound(turn()):
        out = coding_terminal.chay(f"cat '{B}/notes/x.md'", "s2", [str(A)], brain_root=str(A))
        check("the owner's own chat runs as before", "private words of Brain" in out, out[:200])
tempfile.tempdir = _kept_temp

# ---- every engine starts through it ----
src = lambda n: (SERVER / n).read_text(encoding="utf-8")   # noqa: E731
for name, n in (("claude_cli.py", 1), ("codex_steer.py", 1), ("grok_cli.py", 1), ("antigravity_cli.py", 1), ("agy_warm.py", 1),
                ("agy_acp.py", 1), ("coding_terminal.py", 2), ("run_command.py", 1)):
    check(f"{name} starts its program through brain_wall.command", src(name).count("brain_wall.command(") == n)
main = src("main.py")
for what, line in (("a workflow in a chat", '_wf_turn["coworker"] = slug'), ("a coworker on Telegram or the CLI", '_luot["coworker"] = '),
                   ("a Team step", 'ambient["coworker"] = '), ("a workflow from the Studio", "with brain_wall.coworker(")):
    check(f"{what} is marked as a coworker's work", line in main)

check("both ways to run a workflow from the Studio", main.count("with brain_wall.coworker(") == 2)
check("a scheduled script and the learning run are held too", all("with brain_wall.coworker(" in src(n) for n in ("reminders.py", "learn.py")))

print()
if _fails:
    print(f"{len(_fails)} FAILED: " + "; ".join(_fails))
    sys.exit(1)
print("ALL PASS")
