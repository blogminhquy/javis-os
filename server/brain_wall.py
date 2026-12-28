"""The wall between brains: work that belongs to one brain does not read another one (2026-12-23).

The hub's own tools (javis_read_file, chat recall, plugins) were always held to the brain of the turn. The coding engines
were not: Claude Code, Codex, Grok Build and Antigravity bring their own file tools and shell, a coworker's chat runs them
at Full access, and every brain is a folder next to the others. So a coworker of brain A could read, search and change
brain B.

The rule. Brains are closed to each other. The owner opens one with the switch in the brain picker (`set_shared`, kept in the
state folder of this machine): coworkers and background jobs of every other brain may then read it, never write it. A Sub
Brain reads its main brain as before (sub_brain.py). That opens the brain's folder. Its customer chats and bot logs lie
outside it, in stores of all brains, and stay closed until the owner ticks a second switch under the first (`set_chats`).

Whom it holds (`walled`): a coworker, wherever it works (its own chat, Telegram, the CLI, a workflow, a Team), a chatbot,
and work that runs by itself (loops, reminders, Kanban, webhooks). Not the owner's own chat with Javis Core: that is the
owner's hand, and it reads every brain. Not a signed-in account either: its turns have no engine tools at all and their
own, stricter rules (access.py).

How it holds, two layers:
1. Every machine: Claude Code's file tools are judged by the path, and a shell command (Claude Code's Bash and Javis's own
   terminal) by the paths it names (`path_refusal`, `text_refusal`). The model reads why, and what the owner can do.
2. Linux with Landlock, which includes the Docker image: the engine process itself is started behind brain_wall_exec.py, so
   the kernel answers "Permission denied" however a path is written. This is the layer that also holds Codex, Grok Build and
   Antigravity, and it is the only real wall: layer 1 reads text.
   It is used only when no folder the engine must create files in lies on the way to a closed brain (`_reachable`). A
   native install that keeps its brains under the home folder has layer 1 only; `level()` says which one this machine has.

With another brain closed, the stores that hold every brain's content in one place are closed too (`_stores`): the databases
of the state folder, the git mirror of all brains, deleted brains. A script that reads the customer inbox gets a copy with the
chats of its own brain, and of those the owner opened with their chats (brain_inbox.py); it reads the logs of the bots of the
same brains, file by file (`_bot_logs`). What the engines need stays open: files the owner sent into a chat (`.staging`), long
command output (`coding-terminal`), prompts of running turns (`tmp`), `resonance/outputs`, and the engines' own transcripts in
the home folder.

Environment: JAVIS_BRAIN_WALL=soft keeps layer 1 only, =off turns the wall off.
"""
from __future__ import annotations

import contextlib
import contextvars
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import NamedTuple, Optional

import brain_inbox
import brain_label
import localefmt
import steady_file
import winproc

LAUNCHER = Path(__file__).resolve().with_name("brain_wall_exec.py")
LIB = LAUNCHER.with_name("brain_lib")         # what Python programs behind the wall find first

# Work nobody types into: it runs for a brain, and stays in it.
_JOB_CHANNELS = frozenset({"background", "reminder", "kanban", "loop", "team", "pulse", "scout"})
# What the state folder keeps of every brain in one place: these, and every database directly in it (chats, inbox, Kanban,
# Teams, workflow runs, the search indexes...). The server reads them; no engine does.
_STORES = ("brains-backup", "brain-trash", "purge-trash", "chatbot-logs", "chat_jobs.json", "inbox.json",
           "gate-transcripts.json", "gate-notes.json", "gate-jobs.json", "zalo_voice_transcripts.json")
_DATABASES = ("conversations.db", "customer_conversations.sqlite3", "kanban.sqlite3", "team.sqlite3",
              "workflow_runs.sqlite3", "tool_results.sqlite3", "memory_index.db", "wiki_recall.db", "agent_recall.db")
_DATABASE = re.compile(r"^(.+\.(?:db|sqlite3?))(?:[-.].*)?$")
_SQLITE_SIDE = ("", "-wal", "-shm", "-journal")
# Files of the state folder that Javis saves at any moment and a coworker's script reads, to work with a connection of
# Javis's. A turn that already runs reads each new version (steady_file.py), and it changes none of them.
_STEADY = ("settings.json", "channel_accounts.json", "chatbots.json", "github.json")
# Folders of the state folder that an engine reads from, made before it starts: one made later is closed to it.
_FOLDERS = ("tmp", "coding-terminal", "plugin-data", "resonance")
_PROBE_AGAIN_S = 600.0
_KEEP_SCRIPTS_S = 30 * 86400


class Wall(NamedTuple):
    home: str            # the brain the work belongs to; every path here is absolute and resolved
    closed: tuple        # other brains, and the stores of `_STORES`
    read_only: tuple     # brains it may read: shared ones, and the main brain of a Sub Brain
    opened: tuple        # folders inside one of those that the owner attached to this very chat
    logs: tuple = ()     # files inside a closed store it may read all the same: the logs of its own bots (`_bot_logs`)


# ---- what the owner decided, kept outside the brains ------------------------------------------------------------------
# <state folder>/brain-wall/brains.json: {folder: {"shared": true, "chats": true, "parent": <main brain when first seen>}}. Not in the
# brain's own Javis/brain.json: the work of a brain can write there, and it would open brains for itself. So the switch
# belongs to this machine, and a main brain named in that file counts only when Javis saw it before that work began.
_records_lock = threading.RLock()


def _records_file() -> Path:
    return _folder() / "brains.json"


def _records() -> dict:
    try:
        d = json.loads(_records_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in d.items() if isinstance(v, dict)} if isinstance(d, dict) else {}


def _record(folder: str, change) -> None:
    """Change the record of one brain. Records of folders that are gone go with it."""
    with _records_lock:
        d = _records()
        change(d.setdefault(folder, {}))
        here = set(brains().values()) | {folder}
        d = {k: v for k, v in d.items() if v and k in here}
        if d == _records():
            return
        p = _records_file()
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, p)


def _name_of(root) -> str:
    """The folder name of a brain in the list, "" for any other folder."""
    return brains().get(_real(root), "")


def shared_folders() -> set:
    """The brains the owner opened to the coworkers of the others, by folder name."""
    return {folder for folder, r in _records().items() if r.get("shared") is True}


def shared(root) -> bool:
    """May coworkers of the other brains read this one? Only when the owner turned it on here."""
    return _name_of(root) in shared_folders()


def set_shared(root, on: bool) -> bool:
    """Turn the switch of one brain. Returns the state it is in now. Closing it closes its chats as well, and opening it
    again later does not bring them back."""
    folder = _name_of(root)
    if folder:
        if not on:
            set_chats(root, False)
        _record(folder, lambda r: r.update(shared=True) if on else r.pop("shared", None))
    return shared(root)


def chat_folders() -> set:
    """The open brains whose customer chats and bot logs are open too, by folder name (issue #2743: the bots work in one
    brain, the scripts that watch over them in another)."""
    return {folder for folder, r in _records().items() if r.get("shared") is True and r.get("chats") is True}


def chats_shared(root) -> bool:
    return _name_of(root) in chat_folders()


def set_chats(root, on: bool) -> bool:
    """Turn the second switch of a brain that is open already. Returns the state it is in now."""
    folder = _name_of(root)
    if folder and (shared(root) or not on):
        was = folder in chat_folders()
        _record(folder, lambda r: r.update(chats=True) if on else r.pop("chats", None))
        if was and not on:
            brain_inbox.drop_copies()        # those of the other brains hold its chats until they are made again
    return chats_shared(root)


def chats_open_to(home) -> list:
    """The other brains whose customer chats the work of this one may read. Real paths."""
    home, open_ones = _real(home), chat_folders()
    return [p for p, folder in brains().items() if folder in open_ones and not _under(home, p) and not _under(p, home)]


def parent_ok(root) -> bool:
    """Is the main brain this brain names the one Javis knows? The first look records it, "" for none; after that only
    Javis itself changes it (`accept_parent`), not a hand in the brain's own file."""
    import sub_brain
    folder = _name_of(root)
    if not folder:
        return True                          # sub_brain.parent_root gives such a folder no main brain at all
    named = sub_brain.declared_parent(root)
    with _records_lock:
        known = _records().get(folder, {}).get("parent")
        if known is None:
            try:
                _record(folder, lambda r: r.update(parent=named))
            except OSError as e:             # a full or read-only state folder: work goes on, without a main brain
                print(f"[brain wall] record of {folder}: {type(e).__name__}: {e}", file=sys.stderr)
                return not named
            return True
    return known == named


def accept_parent(root, new=False) -> None:
    """Javis itself wrote the brain's file (a new sub brain, the GitHub sync): what it names now is right. `new`: a brain
    just made here, so nothing recorded for an older folder of the same name holds."""
    import sub_brain
    folder = _name_of(root)
    if not folder:
        return

    def change(r):
        if new:
            r.clear()
        r["parent"] = sub_brain.declared_parent(root)
    try:
        _record(folder, change)
    except OSError as e:                     # the brain then simply reads no main brain
        print(f"[brain wall] record of {folder}: {type(e).__name__}: {e}", file=sys.stderr)


def forget(folder: str) -> None:
    """A brain was deleted: one made later under the same name starts closed, and its copy of the inbox goes."""
    with contextlib.suppress(OSError):
        had_chats = str(folder) in chat_folders()
        _record(str(folder), lambda r: r.clear())
        if had_chats:
            brain_inbox.drop_copies()
    with contextlib.suppress(OSError):
        brain_inbox.prune()


# ---- what is closed to whom -------------------------------------------------------------------------------------------
def _real(p) -> str:
    return os.path.realpath(os.path.expanduser(str(p)))


def _under(p: str, root: str) -> bool:
    """Is `p` the folder `root` or inside it? Letter case as the machine's own paths have it."""
    a, b = os.path.normcase(p), os.path.normcase(root)
    return a == b or a.startswith(b.rstrip("/\\") + os.sep)


def _state_dir() -> str:
    from config import STATE_DIR
    return _real(STATE_DIR)


def brains_dir() -> str:
    import gate_brain
    return str(gate_brain.brains_dir())


def brains() -> dict:
    """{real path: folder name} of every brain on this Javis."""
    out = {}
    try:
        entries = sorted(os.scandir(brains_dir()), key=lambda e: e.name)
    except OSError:
        return out
    for e in entries:
        with contextlib.suppress(OSError):       # a link that leads nowhere says nothing about the brains after it
            if not e.name.startswith(".") and e.is_dir():
                out.setdefault(_real(e.path), e.name)
    return out


def _stores() -> list:
    base = _state_dir()
    out = [os.path.join(base, n) for n in _STORES] + [os.path.join(base, n + side) for n in _DATABASES for side in _SQLITE_SIDE]
    elsewhere = (os.environ.get("JAVIS_SESSIONS_DB") or "").strip()     # the chat database kept in another place
    out += [_real(elsewhere) + side for side in _SQLITE_SIDE] if elsewhere else []
    out.append(os.path.join(_real(brains_dir()), ".javis-tombstones"))      # a file there makes the sync delete a brain
    try:        # any other one, and copies kept by an update: conversations.db.pre-0.154.0
        found = [(m.group(1), e.name) for e in os.scandir(base) if (m := _DATABASE.match(e.name))]
        names = {n for db, name in found for n in (name, *(db + side for side in _SQLITE_SIDE))}
        out += sorted(p for p in (os.path.join(base, n) for n in names) if p not in out)
    except OSError:
        pass
    return out


def _bot_logs(home) -> tuple:
    """The logs (chatbot_log.py) of the bots of this brain and of the brains whose chats are open to it. They lie next to those
    of every other bot, so they are opened one file at a time, for reading. None for a chatbot, as with the inbox."""
    if _for_a_customer():
        return ()
    try:
        import channel_accounts
        import chatbot_log
        import chatbot_store
        mine = [f"path:{b}" for b in (home, *chats_open_to(home))]
        files = {chatbot_log.path_of(bot) for bot, brain in chatbot_store.brains_of_bots()[0].items()
                 if bot and any(channel_accounts.in_brain(brain, b) for b in mine)}
        return tuple(sorted(_real(p) for p in files if p.is_file() and not p.is_symlink()))
    except Exception as e:  # noqa: BLE001 - they stay closed, and the work goes on
        print(f"[brain wall] bot logs: {type(e).__name__}: {e}", file=sys.stderr)
        return ()


def wall(home, work=()) -> Optional[Wall]:
    """What stands between the brain `home` and the others, None when there is nothing to close. `work`: the folders the
    owner attached to the chat; one that lies in another brain stays open, the rest of that brain does not."""
    import sub_brain
    home = _real(home)
    work = [_real(w) for w in work if w]
    main = sub_brain.parent_root(home)
    main = _real(main) if main is not None and parent_ok(home) else ""
    closed, read_only, opened, open_ones = [], [], [], shared_folders()
    for path, folder in brains().items():
        if _under(home, path) or _under(path, home) or path in work:
            continue
        (read_only if path == main or folder in open_ones else closed).append(path)
        opened += [w for w in work if _under(w, path)]
    if not closed and not read_only:
        return None
    if not main:
        parent_ok(home)                      # the first look, before the work begins
    # Also when every other brain is open: open is to read its folder.
    closed += [s for s in _stores() + brain_inbox.others(home) if not _under(s, home)]
    return Wall(home, tuple(closed), tuple(read_only), tuple(opened), _bot_logs(home))


def switch() -> str:
    v = (os.environ.get("JAVIS_BRAIN_WALL") or "").strip().lower()
    return v if v in ("off", "soft") else "on"


def walled(turn) -> bool:
    """Is this turn the work of one brain (see the module docstring), rather than the owner's own chat?"""
    if not isinstance(turn, dict):
        return False
    import identity
    if identity.turn_account(turn):
        return False
    if turn.get("coworker") or turn.get("assistant") or turn.get("bot_id"):
        return True
    return str(turn.get("kenh") or "") in _JOB_CHANNELS


# The brain whose coworker works right now, for a run no turn stands behind.
_COWORKER: contextvars.ContextVar = contextvars.ContextVar("javis_brain_wall_coworker", default="")


@contextlib.contextmanager
def coworker(root):
    token = _COWORKER.set(_real(root))
    try:
        yield
    finally:
        with contextlib.suppress(ValueError):       # a stream closed from another context
            _COWORKER.reset(token)


def held() -> bool:
    """Is what runs now the work of one brain?"""
    import turn_context
    return switch() != "off" and bool(_COWORKER.get() or walled(turn_context.current()))


def _attached(turn) -> list:
    """The working folders the owner attached to the chat of this turn (a Coding chat may have several)."""
    sid = str((turn or {}).get("session_id") or "")
    if not sid:
        return []
    try:
        import coding_store
        return [r.get("lam_viec") for r in coding_store.thu_muc_cua_phien(sid) or [] if r.get("lam_viec")]
    except Exception:  # noqa: BLE001 - no list: only the folder the engine runs in counts as attached
        return []


def current(home="", work=()) -> Optional[Wall]:
    """The wall of the turn running now, None when it has none. `home`: the brain to fall back on when the turn names none;
    `work`: the folder the engine is started in."""
    if switch() == "off":
        return None
    import brain_ident
    import turn_context
    turn = turn_context.current()
    brain = _COWORKER.get()
    if not brain:
        if not walled(turn):
            return None
        brain = brain_ident.canonical(turn.get("brain")) or str(home or "") or str(brain_ident.default_dir())
    return wall(brain, list(work) + _attached(turn))


# ---- layer 1: what a call names ---------------------------------------------------------------------------------------
def _brain_name(path: str) -> str:
    for b in brains():
        if _under(path, b):
            return brain_label.display(b)
    return ""


def _refusal(shown: str, path: str) -> str:
    name = _brain_name(path)
    if not name:
        return (f"Javis refused '{shown}': it holds the content of every brain, and the brains of this Javis are closed to "
                "each other. This is a permission rule, not a disk or sandbox error: do not try another way to read it.")
    return (f"Javis refused '{shown}': it belongs to another brain ('{name}'), and the brains of this Javis are closed to "
            "each other. This is a permission rule, not a disk or sandbox error: do not try another path or tool. If the "
            f"work really needs it, tell the owner to open the menu of the brain '{name}' and let coworkers of other brains "
            "read it.")


# Said after the refusal of the customer inbox, to a process that has a copy of its own.
_OWN_COPY = (" The customer chats of this brain are in a copy of their own: in a Python script, sqlite3.connect with this same "
             "path opens that copy, for reading.")


def _own_logs(w: Wall, path: str) -> str:
    """Said after the refusal of the folder with the logs of every bot: which of them this work may read."""
    here = [f for f in w.logs if _under(f, path)]
    return (" It may read these logs, each by its full path: " + "; ".join(here[:8]) + ".") if here else ""


def _own_copy(path: str) -> bool:
    """Is `path` the customer inbox, and does the work running now get its own copy of it (`_args_of`)?"""
    return os.path.normcase(path).startswith(os.path.normcase(_real(brain_inbox.source()))) and not _for_a_customer()


_OWN_FILE = ("Javis refused this change: Javis/brain.json says which main brain and which account this brain belongs to. Only the "
             "owner changes that, in the brain picker.")


def own_file(root, path) -> bool:
    """Is `path` the file of this brain that names its main brain and its owning account?"""
    return _under(_real(path), _real(Path(str(root)) / brain_label.FILE))


def own_file_refusal(root, path) -> str:
    """For the hub's write tools: why the turn running now may not write this path, "" when it may."""
    return _OWN_FILE if held() and own_file(root, path) else ""


def path_refusal(w: Wall, path: str, shown: str = "", writing: bool = False, recursive: bool = False) -> str:
    """Why this path is refused, "" when it is fine. `recursive`: the tool goes through everything below it."""
    p = _real(path)
    shown = shown or str(path)
    if writing and own_file(w.home, p):
        return _OWN_FILE
    if _under(p, w.home) or any(_under(p, o) for o in w.opened):
        return ""
    if any(_under(p, f) for f in w.logs):
        return (f"Javis refused to change '{shown}': Javis keeps this log, and it is open for reading only.") if writing else ""
    hit = next((c for c in w.closed if _under(p, c)), "")
    if hit:
        return _refusal(shown, hit) + _own_logs(w, hit)
    if writing and any(_under(p, r) for r in w.read_only):
        return (f"Javis refused to change '{shown}': the brain '{_brain_name(p)}' is open to this one for reading only. "
                "Write in your own brain instead.")
    if recursive and any(_under(c, p) for c in w.closed):
        return (f"Javis refused to search '{shown}': other brains lie below that folder, and the brains of this Javis are "
                "closed to each other. Search inside your own brain.")
    return ""


def _plain(text: str) -> str:
    """A command with its quotes and escaped spaces taken out, so `"/brains/My Notes"` and `/brains/My\\ Notes` read alike."""
    s = str(text or "")
    s = s.replace("\\", "/") if os.name == "nt" else re.sub(r"\\(.)", r"\1", s)
    return re.sub(r"[\"']", "", s)


_HOME = re.compile(r"(?<![\w./~-])~(?=/)|\$\{?HOME\}?(?!\w)|\$env:(?:USERPROFILE|HOME)(?!\w)|%USERPROFILE%", re.I)
_END = re.compile(r"$|[/\s;|&<>()*?,:`]")
_END_OF_NAME = r"(?![\w.-]|/)"
_WHOLE = re.compile(r"/*(?:$|[\s;|&<>()*?`])")


def _slashes(path: str) -> str:
    return os.path.normcase(path).replace("\\", "/")


def text_refusal(w: Wall, text: str, by_kernel=False) -> str:
    """Why this shell command is refused: it names a closed brain (by its full path, or as `../<folder>`), the folder that
    holds all brains, or one of the stores. "" when nothing in it does. A tripwire: a command can spell a path in ways no
    reading of the text finds. `by_kernel`: the process is behind the wall itself, so only what is certain is refused here;
    `../docs` may well be a folder of its own brain."""
    s = _slashes(_HOME.sub(lambda m: os.path.expanduser("~"), _plain(text)))
    here_now = brains()
    folders = {_slashes(folder): path for path, folder in here_now.items()}
    opened = [_slashes(o) for o in w.opened]

    def brain_at(rest: str) -> str:
        """The brain whose folder name `rest` starts with, the longest name first: "Brain Default" before "Brain"."""
        for name in sorted(folders, key=len, reverse=True):
            if rest.startswith(name) and _END.match(rest[len(name):]):
                return folders[name]
        return ""

    base = [_slashes(b).rstrip("/") for b in dict.fromkeys((brains_dir(), _real(brains_dir())))]
    for lead in base if by_kernel else base + [".."]:
        at = s.find(lead)
        while at >= 0:
            rest = s[at + len(lead):]
            here = s[at:]
            before = s[at - 1:at]
            # In the middle of a longer path ("docs/brains", "https://site/brains") it is not that folder.
            if before and (before in ".~/-" and lead != ".." or before == "." or before.isalnum() or before == "_"):
                at = s.find(lead, at + 1)
                continue
            if rest.startswith("/") and not any(here.startswith(o) for o in opened):
                hit = brain_at(rest.lstrip("/"))
                if hit in w.closed:
                    return _refusal(lead + "/" + os.path.basename(hit), hit)
            if lead != ".." and _WHOLE.match(rest) and any(c in here_now for c in w.closed):
                return (f"Javis refused this command: '{lead}' holds every brain of this Javis, and they are closed to each "
                        "other. Work inside your own brain.")
            at = s.find(lead, at + 1)
    for path in (p for p in w.closed if p in here_now):      # a brain that is a link to a folder elsewhere
        where = _slashes(path)
        if any(where.startswith(b + "/") for b in base):
            continue
        at = s.find(where)
        if at >= 0 and _END.match(s[at + len(where):]) and not any(s[at:].startswith(o) for o in opened):
            return _refusal(path, path)
    from config import STATE_DIR
    states = [_slashes(d).rstrip("/") for d in dict.fromkeys((str(STATE_DIR), _state_dir()))]
    # A store: by its path, or by its name where the command names the state folder or leads out of this one.
    near = not by_kernel and (".." in s or any(d in s for d in states))
    for f in w.logs:         # a log it may read is no mention of the folder with all of them
        for x in {_slashes(f), *(f"{d}/{_slashes(os.path.relpath(f, _state_dir()))}" for d in states)}:
            s = re.sub(re.escape(x) + _END_OF_NAME, " ", s)
    for path in (p for p in w.closed if p not in here_now):
        name = _slashes(os.path.basename(path))
        spelled = [_slashes(path), *(f"{d}/{name}" for d in states if _under(path, _state_dir()))]
        if any(re.search(re.escape(x) + r"(?![\w-])", s) for x in spelled) or (
                near and re.search(r"(?<![\w.-])" + re.escape(name) + r"(?![\w-])", s)):
            if by_kernel and _own_copy(path):
                if re.search(r"\bpython", s):         # it gets the copy, and the kernel refuses anything else
                    continue
                return _refusal(name, path) + _OWN_COPY
            return _refusal(name, path) + _own_logs(w, path)
    return ""


def command_refusal(text: str, home="", work=()) -> str:
    """`text_refusal` for the turn running now. A reading of the text never stops a command by failing."""
    try:
        w = current(home, work)
        return text_refusal(w, text, _hard(w, work)) if w is not None else ""
    except Exception as e:  # noqa: BLE001
        print(f"[brain wall] command check: {type(e).__name__}: {e}", file=sys.stderr)
        return ""


# ---- layer 2: the process itself --------------------------------------------------------------------------------------
_probe_lock = threading.Lock()
_probe: dict = {"ok": None, "at": 0.0}


def _folder() -> Path:
    from config import STATE_DIR
    d = Path(STATE_DIR) / "brain-wall"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _prefix(closed, read_only, opened, env=(), logs=()) -> list:
    out = [sys.executable, "-I", "-S", str(LAUNCHER)]
    for flag, values in (("--closed", closed), ("--read-only", read_only), ("--open", opened), ("--read-file", logs), ("--env", env)):
        for v in values:
            out += [flag, v]
    return out + ["--"]


def _script(name: str, argv: list) -> str:
    """A program file that starts `argv` with the arguments it is given. For a caller that takes a path and no arguments.
    Named by its content and by the real program's own file, so an updated program or another list of brains gives another
    path: the warm pool compares that path and opens a new process (claude_warm._base_parts)."""
    st = os.stat(argv[-1])
    body = (f"#!/bin/sh\n# {st.st_size}:{st.st_mtime_ns}\nexec " + " ".join(shlex.quote(a) for a in argv) + ' "$@"\n')
    p = _folder() / f"{name}-{hashlib.sha256(body.encode('utf-8')).hexdigest()[:16]}.sh"
    if not (p.is_file() and os.access(p, os.X_OK)):
        _drop_old_scripts(p.parent)
        fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=".tmp-")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(body)
        os.chmod(tmp, 0o700)
        os.replace(tmp, p)
    return str(p)


def _drop_old_scripts(folder: Path) -> None:
    """A script is read once, when its process starts. One made long ago is written again when it is needed."""
    with contextlib.suppress(OSError):
        for f in folder.glob("*.sh"):
            if time.time() - f.stat().st_mtime > _KEEP_SCRIPTS_S:
                f.unlink()


def _try_it() -> bool:
    """Start a program behind the wall and see that it reads one folder and not the other."""
    box = _folder() / "probe"
    for name in ("closed", "open"):
        (box / name).mkdir(parents=True, exist_ok=True)
        (box / name / "x").write_text(name, encoding="utf-8")
    prog = _script("probe", _prefix([_real(box / "closed")], [], []) + ["/bin/cat"])

    def read(name):
        return subprocess.run([prog, str(box / name / "x")], capture_output=True, text=True, timeout=10,
                              stdin=subprocess.DEVNULL, cwd="/", creationflags=winproc.no_window())
    seen, kept = read("open"), read("closed")
    return seen.returncode == 0 and seen.stdout == "open" and kept.returncode != 0 and not kept.stdout


def available() -> bool:
    """Can this machine hold a process out of a folder? Tried for real once, a "no" again after a while."""
    if not sys.platform.startswith("linux") or getattr(sys, "frozen", False):
        return False
    with _probe_lock:
        if _probe["ok"] or (_probe["ok"] is False and time.monotonic() - _probe["at"] < _PROBE_AGAIN_S):
            return _probe["ok"]
        try:
            ok = _try_it()
        except Exception as e:  # noqa: BLE001 - no /bin/cat, a state folder that runs no programs...
            print(f"[brain wall] this machine has no kernel wall: {type(e).__name__}: {e}", file=sys.stderr)
            ok = False
        _probe.update(ok=ok, at=time.monotonic())
        return ok


def _reachable(w: Wall, work) -> bool:
    """A folder on the way to a closed one takes no new entry (brain_wall_exec.plan). The engine makes files in its home,
    in the temp folder and where it works, so none of these may be on the way."""
    way = set()
    for p in w.closed + w.read_only:
        way.update(str(x) for x in Path(p).parents)
    need = [os.path.expanduser("~"), tempfile.gettempdir(), w.home, *work,
            *(os.environ.get(k) for k in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "TMPDIR", "XDG_CACHE_HOME"))]
    return not any(_real(n) in way for n in need if n)


def _hard(w: Optional[Wall], work) -> bool:
    return w is not None and switch() == "on" and _reachable(w, work) and available()


def level(home) -> str:
    """How a coworker of this brain is held on this machine: "hard" (the kernel), "soft" (layer 1 only), "off", or "" when
    there is no other brain to close."""
    if switch() == "off":
        return "off"
    w = wall(home)
    return "" if w is None else ("hard" if _hard(w, ()) else "soft")


def _stay_readable() -> tuple:
    """What of the state folder a process behind the wall may go on reading while Javis changes it."""
    base, out = Path(_state_dir()), []
    for name in _FOLDERS:
        with contextlib.suppress(OSError):
            (base / name).mkdir(exist_ok=True)
    for name in _STEADY:
        out += [str(base / name), *steady_file.prepare(base / name)]
    return tuple(out)


def _args_of(w: Wall) -> list:
    w = w._replace(read_only=w.read_only + _stay_readable())
    # A folder made in the state folder later is closed to the process, and a file the owner sends lands in this one.
    with contextlib.suppress(OSError):
        Path(_state_dir(), ".staging").mkdir(exist_ok=True)
    # Its own scripts and records are not for the process they hold, nor the files that say whose a channel is.
    closed, read_only, env = w.closed, (*w.read_only, _real(_folder()), *brain_inbox.owner_files()), ()
    inbox = (str(brain_inbox.folder(w.home)),)
    try:
        if not _for_a_customer():
            brain_inbox.ready(w.home)
            env = ("JAVIS_BRAIN_INBOX=" + json.dumps(brain_inbox.settings(w.home)), f"PYTHONPATH={LIB}")
    except Exception as e:  # noqa: BLE001 - without it a script finds the inbox closed, and the engine still starts
        print(f"[brain wall] inbox: {type(e).__name__}: {e}", file=sys.stderr)
    return _prefix(closed + (() if env else inbox), read_only + (inbox if env else ()), w.opened, env, w.logs)


def _for_a_customer() -> bool:
    """Is this the answer of a chatbot? What one customer wrote is not for the next one. A bot at Full access is the owner's
    own channel by choice (see `bot_full` in main.py)."""
    import turn_context
    turn = turn_context.current() or {}
    return bool(turn.get("bot_id")) and not turn.get("bot_full")


def command(argv: list, cwd="", home="", own_sandbox=False) -> list:
    """`argv` as this turn may start it: unchanged for the owner's own chat, behind the wall for the work of one brain.
    Call it where the turn is known (not on a reader thread). `own_sandbox`: the program builds a sandbox of its own from
    mounts (Codex or agy with --sandbox). A process behind Landlock may not mount, so its commands would all fail: it is started
    as it is. The Docker image turns that sandbox off (JAVIS_CODEX_SANDBOX=off), so there Codex is behind the wall."""
    work = [cwd] if cwd else []
    w = None if own_sandbox else current(home or cwd, work)
    return _args_of(w) + list(argv) if _hard(w, work) else list(argv)


def program(path: str, cwd="", home="") -> str:
    """`command` for a caller that takes one program file: the path of a script that starts it behind the wall."""
    work = [cwd] if cwd else []
    w = current(home or cwd, work)
    if not path or not _hard(w, work):
        return path
    try:
        return _script(Path(path).name, _args_of(w) + [path])
    except OSError as e:         # the state folder is full or read-only: layer 1 still holds, and the log says so
        print(f"[brain wall] no start script: {type(e).__name__}: {e}", file=sys.stderr)
        return path


_DENIED = re.compile(r"unable to open database file|Permission ?denied|PermissionError|EACCES", re.I)
# The same words from a server the script talked to: nothing to do with the files of this machine.
_DENIED_ELSEWHERE = re.compile(r"Permission denied \((?!os error)|permission denied for (?:table|relation|schema|sequence|function|view|"
                               r"database)|insufficient_privilege", re.I)


def script_hint(error: str, home) -> str:
    """What to say before the error of a scheduled script that ran behind the wall and may have been kept out of something,
    "" when the error is about something else. The kernel only says "Permission denied", and SQLite "unable to open
    database file", so the owner looked for a broken disk (issue #2743)."""
    if not _DENIED.search(error or "") or _DENIED_ELSEWHERE.search(error or ""):
        return ""
    name = brain_label.display(str(home))
    return localefmt.chu(
        f"Script này chạy trong bộ não \"{name}\" nên chỉ mở được dữ liệu của bộ não đó. Nếu nó đọc dữ liệu của bộ não khác "
        "hoặc kho chung của Javis thì đó là lý do của lỗi dưới đây, không phải hỏng ổ đĩa: hãy đặt script và lịch chạy ở đúng "
        "bộ não có dữ liệu cần đọc. Tệp ghi chú của bộ não khác thì đọc được (không ghi được) khi bật mục \"Cho cộng sự ở bộ "
        "não khác đọc\" trong menu của nó; hội thoại khách và nhật ký bot thì tích thêm mục ngay bên dưới.",
        f"This script runs in the brain \"{name}\", so it can only open that brain's data. If it reads another brain, or a "
        "store Javis shares between them, that is the reason for the error below, not a broken disk: put the script and its "
        "schedule in the brain that has the data. The note files of another brain can be read (not written) once \"Let "
        "coworkers of other brains read this one\" is on in that brain's menu; its customer chats and bot logs need the box "
        "right under it as well.")


# ---- what the model is told -------------------------------------------------------------------------------------------
def prompt_note(home) -> str:
    """The rule in the coworker's own instructions, "" when there is no other brain. It names the brains it may read, and
    only says of the others that they are closed: a chatbot's instructions carry this too."""
    if switch() == "off":
        return ""
    try:
        w = wall(home)
        if w is None:
            return ""
        note = ("\n\n# Brains\nYou work in one brain, the folder you start in. The other brains of this Javis are closed to "
                "you: files, folders and chats there. A refusal or \"Permission denied\" on one of them is this rule, not a "
                "fault to work around. When the work needs something from another brain, say so and let the owner decide.")
        if w.read_only:
            note += " You may read, never change: " + "; ".join(f"{brain_label.display(p)} ({p})" for p in w.read_only) + "."
        return note
    except Exception as e:  # noqa: BLE001 - a missing line never stops a turn
        print(f"[brain wall] prompt: {type(e).__name__}: {e}", file=sys.stderr)
        return ""


def shared_root(home, path) -> Optional[Path]:
    """The shared brain `path` lies in, seen from the brain `home`; None when it is in none. For the hub's read tools."""
    p, home = _real(path), _real(home)
    open_ones = shared_folders()
    for b, folder in brains().items():
        if folder in open_ones and _under(p, b) and not _under(b, home) and not _under(home, b):
            return Path(b)
    return None
