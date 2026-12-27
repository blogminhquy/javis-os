"""Tool gate of a Team Work/Help step (0.207.0): outside actions wait for the owner's approval BEFORE they run.

A team runs at one of two levels (`teams.work_mode`, the owner's switch on the team settings):

- `gated` (default, every team created before 0.207.0 too): the step works freely inside its scope (read, write files in
  the brain and the team folder, read connections); an outside action (a hub tool classed `danger`: send, post, pay,
  order, delete; a plugin tool needing `full`; a shell command outside the read-only list; a Claude account connector
  that is not a read) is refused before it runs unless the owner approved that exact call for this step.
- `full`: the owner lets the team act without asking. Nothing here runs, the step gets the private chat's `full` level.

One gate per tool step, open while the engine runs. The host binds its id into the turn (`turn_context`, key
`team_gate`), so the hub finds it from the turn key a CLI engine sends (`X-Javis-Turn`) or from the ContextVar of an
in-process engine; the Claude engine also gets it directly for its PreToolUse hook. A refused call is recorded (tool,
exact arguments, fingerprint) and becomes the step's approval request: data the host saw, not the model's words.

Fail closed: the hub level of a gated step is `gated`, which caps like `auto` (mcp_catalog). A call that reaches the hub
without a live gate (missing or forged turn key) is simply refused like at `auto`; it never runs at `full`.

What each provider can enforce (`provider_support`): Claude (PreToolUse hook + hub), Codex (own sandbox
`workspace-write`, no network, + hub with the turn key), API engines (every tool goes through the hub in-process). Grok
Build denies its shell at `auto` but cannot carry the turn key to the hub (its MCP entry is a shared file per brain), so a
gated step on Grok works inside scope only and an approved outside action cannot run there. Antigravity has no way to
stop its own tools before they run at that level: a gated tool step on it is refused with an explanation.
"""
from __future__ import annotations

import os
import re
import secrets
import shlex
import threading
from pathlib import Path
from typing import Any, Optional

import own_writes
import team_approval
import turn_context

GATED = "gated"
FULL = "full"
HUB_MODE = "gated"          # X-Javis-Mode of a gated step: lists like full, caps like auto, the gate decides the rest
MAX_BLOCKED = 5             # recorded refusals per step (an approval card lists at most this many actions)

# Claude Code native tools a gated step may use without asking: reading, searching, writing files inside the step's
# folders (checked below), planning and sub-agents (their own tool calls go through this same hook).
NATIVE_FREE = frozenset({"Read", "Glob", "Grep", "LS", "NotebookRead", "TodoWrite", "TodoRead", "WebSearch",
                         "Task", "Agent", "BashOutput", "KillShell", "KillBash", "ExitPlanMode", "ToolSearch",
                         "ListMcpResourcesTool", "ReadMcpResourceTool"})
NATIVE_WRITE = frozenset({"Write", "Edit", "MultiEdit", "NotebookEdit"})
# 0.271.0: Claude Code's shell tools. On Windows the shell is `PowerShell`, not `Bash` (customer report, codes 5 and 22):
# before this its call was fingerprinted with every input field (a different `timeout` on the rerun made the approved
# command "another" command), a declared PowerShell action was fingerprinted as a hub tool, and the card only said
# "PowerShell". Both shells are now one action per exact command text. PowerShell is never read-only here.
SHELL_TOOLS = frozenset({"Bash", "PowerShell"})
# Native tools an `ask_approval` directive may name, fingerprinted like the gate does at call time.
NATIVE_DECLARABLE = NATIVE_WRITE | SHELL_TOOLS | frozenset({"WebFetch"})
LABEL_COMMAND_MAX = 160
# Shell programs that only read. Narrower than run_command's `auto` list on purpose: python, node, npm and make run any
# code, which can reach the network, so in a gated team they are outside actions.
# Review 0.207.0: rg (--pre runs a program), tree (writes an output file), date (-s), file (-C) are out.
# 0.267.0: cd, echo and nl only move around or print; sed only with a print-only script (sed_readonly).
# Issue 2122: sort and uniq only in their reading forms (sort_readonly, uniq_readonly).
BASH_READ = frozenset({"ls", "cat", "head", "tail", "wc", "find", "grep", "stat", "du", "diff", "pwd", "which",
                       "basename", "dirname", "realpath", "cut", "jq", "cd", "echo", "nl"})
# sort long options that write a file or run a program. GNU accepts any unique prefix (`--out=x`), so a prefix counts.
_SORT_BAD_LONG = ("--output", "--compress-program", "--temporary-directory")
# sort short options that do the same: -o FILE, -T DIR (also inside a cluster such as -uo).
_SORT_BAD_SHORT = frozenset("oT")
# Programs that stay read-only whatever file names a glob turns into options. sed, find, git, sort and uniq are not.
_GLOB_SAFE = BASH_READ - {"find"}
_GIT_READ = frozenset({"status", "diff", "log", "show", "ls-files", "rev-parse", "describe", "blame", "shortlog"})
# git flags that write a file or run a configured program
_GIT_BAD = ("--output", "--ext-diff", "--textconv", "-o")
# Paths inside the step's folders whose content runs or configures code: writing them is never "in scope" (a vault plugin
# loads into the server, Claude/Grok/Codex settings carry hooks, git config runs fsmonitor, Javis/ holds loops and
# reminders that run on their own).
PROTECTED_PARTS = ("plugins", ".claude", ".git", ".grok", ".codex", ".agents", ".gemini", ".antigravity", "Javis",
                   ".javis")
PROTECTED_FILES = (".mcp.json", ".mcp_hub.json", "CLAUDE.md", "AGENTS.md", "GEMINI.md")
_PROTECTED_PARTS_CF = frozenset(x.casefold() for x in PROTECTED_PARTS)
_PROTECTED_FILES_CF = frozenset(x.casefold() for x in PROTECTED_FILES)
# git takes any folder holding HEAD, objects/ and refs/ as a repository and runs commands from its config (fsmonitor,
# diff drivers), so a planted `x/HEAD` plus `x/config` turned `cd x && git status` into running code. git refuses a
# folder without HEAD, so a file named HEAD anywhere is protected like .git itself.
_GIT_DIR_MARKER_CF = "head"
_FIND_ACT = frozenset({"-exec", "-execdir", "-delete", "-ok", "-okdir", "-fprint", "-fprint0", "-fprintf", "-fls"})
_SHELL_CHARS = set(">|&;<`$\n")
# 0.267.0 (a user's team, 21/10/2026): a step that only read three files was stopped for approval, because the command
# chained them (`cd ...; cat -n a; echo ----; sed -n 78,95p b; grep -n "quat\\|gio" c`) and every `;` or `|`, even one
# inside quotes, counted as an outside action. Commands are now split on these separators outside quotes and each part
# is checked on its own. Anything else that is not a word (>, <, &, parentheses) still means outside.
_CHAIN = frozenset({";", "&&", "||", "|"})
# Issue 2122: a line break is refused anywhere; `$` and backticks only where the shell would expand them (_expands).
_LINE_BREAKS = set("\n\r")
# Output thrown away is still read-only: `2>/dev/null`, `>/dev/null`, `2>&1`.
_DISCARD = re.compile(r"(?:(?<=\s)|^)(?:[12]?>\s*/dev/null|2>&1)(?=\s|$|;|&|\|)")
# sed that only prints: `-n 78,95p`, `-n 5p`, `-n '/x/p'`. Anything else (-i, w, e, s///w) can write or run.
_SED_PRINT = re.compile(r"^(?:\d+(?:,\d+)?|/[^/]*/(?:,/[^/]*/)?)p$")
_READ_VERBS = ("get", "list", "search", "read", "fetch", "query", "find", "describe", "lookup", "view", "count",
               "download", "export", "suggest")

BLOCK_NOTE = ("ERROR: Hành động này ra ngoài phạm vi nên cần chủ nhóm duyệt trước (nhóm đang ở quyền 'cần duyệt'). "
              "Javis đã ghi lại ĐÚNG lời gọi này thành yêu cầu duyệt, chưa có gì được thực hiện. Đừng tìm cách khác để làm "
              "cùng việc. Làm xong phần trong phạm vi rồi kết thúc bước, nêu ngắn gọn vì sao cần hành động này.")
NO_GATE_NOTE = ("ERROR: Hành động ra ngoài của nhóm cần chủ nhóm duyệt, mà lời gọi này không gắn với bước nào đang mở nên "
                "Javis không ghi được yêu cầu. Chưa có gì được thực hiện.")


class Gate:
    __slots__ = ("gate_id", "team_id", "task_id", "step_id", "store", "roots", "blocked", "passed", "lock", "snap")

    def __init__(self, store, team_id: str, task_id: str, step_id: str):
        self.gate_id = "tg_" + secrets.token_hex(8)
        self.team_id, self.task_id, self.step_id = team_id, task_id, step_id
        self.store = store
        self.roots: list = []
        self.blocked: list = []
        self.passed: list = []
        self.lock = threading.Lock()
        self.snap: Optional[dict] = None


_GATES: dict = {}
_LOCK = threading.Lock()


def open_gate(store, team_id: str, task_id: str, step_id: str) -> Gate:
    g = Gate(store, team_id, task_id or "", step_id or "")
    with _LOCK:
        _GATES[g.gate_id] = g
    return g


def set_roots(gate_id: str, roots: list) -> None:
    """Folders a gated step may write natively (the team folder, the brain). Set by the host that built the engine."""
    g = get(gate_id)
    if g is not None:
        out = []
        for r in roots or []:
            if r:
                try:
                    out.append(str(Path(r).expanduser().resolve()))
                except Exception:  # noqa: BLE001
                    continue
        g.roots = out
        g.snap = protect_snapshot(out)


def close_gate(gate_id: str) -> dict:
    with _LOCK:
        g = _GATES.pop(gate_id, None)
    if g is None:
        return {"blocked": [], "passed": []}
    changed = protect_changes(g.roots, g.snap) if g.snap is not None else []
    with g.lock:
        for path in changed[:MAX_BLOCKED]:
            fp = team_approval.fingerprint("protected", "write", {"path": path})
            if not any(b["fp"] == fp for b in g.blocked):
                g.blocked.append({"fp": fp, "kind": "protected", "name": "write", "args": {"path": path},
                                  "label": f"đã sửa file chạy mã hay cấu hình: {path} (kiểm tra trước khi cho làm tiếp)"})
        return {"blocked": list(g.blocked), "passed": list(g.passed), "protected_changed": changed}


def get(gate_id: Optional[str]) -> Optional[Gate]:
    if not gate_id:
        return None
    with _LOCK:
        return _GATES.get(gate_id)


def current() -> Optional[Gate]:
    """The gate of the turn this call belongs to, or None (no turn, not a team step, or the turn key was not sent)."""
    t = turn_context.current()
    return get((t or {}).get("team_gate"))


def audit_fields() -> dict:
    """For the hub's audit line (0.210.0): which Team step a call came from, so the pilot can match every outside call
    to its approval. Empty outside a gated step."""
    g = current()
    if g is None:
        return {}
    return {"team_gate": g.gate_id, "team_id": g.team_id, "task_id": g.task_id, "step_id": g.step_id}


CALL_SHOWN = 6000


def shown(text: str, limit: int = CALL_SHOWN) -> str:
    """A call as the approval card lists it. The owner approves what they read, so a cut is long and says it is one
    (issue #2764: a command stopped in the middle with nothing to tell)."""
    t = str(text)
    return t if len(t) <= limit else t[:limit] + f"… (+{len(t) - limit})"


def _trim(args: Any) -> Any:
    if isinstance(args, dict):
        return {str(k)[:80]: (v if isinstance(v, (int, float, bool)) or v is None else shown(v, 4000))
                for k, v in list(args.items())[:20]}
    return shown(args, 4000)


def decide(g: Gate, kind: str, name: str, args: Any, label: str) -> tuple:
    """(True, "") when the owner approved this exact call for this step (the approval's fingerprint is consumed now, so
    the effect can never happen twice), or approved it as a read for this whole job (`job_wide_read`), else
    (False, note) and the call is recorded for the approval card."""
    fp = team_approval.fingerprint(kind, name, args)
    aid = g.store.consume_fingerprint(g.step_id, fp) if (g.store is not None and g.step_id) else None
    if not aid and g.store is not None and g.task_id and job_wide_read(kind, name, args):
        # A read the owner approved in another step (or earlier in this one) of the same job: no new card.
        aid = g.store.reuse_job_read(g.team_id, g.task_id, fp, g.step_id)
    with g.lock:
        if aid:
            g.passed.append({"fp": fp, "approval_id": aid, "kind": kind, "name": name})
            return True, ""
        if not any(b["fp"] == fp for b in g.blocked) and len(g.blocked) < MAX_BLOCKED:
            g.blocked.append({"fp": fp, "kind": kind, "name": str(name)[:120], "args": _trim(args),
                              "label": str(label or name)[:300]})
    return False, BLOCK_NOTE


def hub_check(name: str, args: Any, label: str = "") -> tuple:
    """For the hub and plugin host, on a call the `gated` level refuses but `full` would allow."""
    g = current()
    if g is None:
        return False, NO_GATE_NOTE
    return decide(g, "hub", name, args, label or name)


# ---- Claude native tools (PreToolUse hook) ----

def sed_readonly(args: list) -> bool:
    """sed with print-only scripts and no in-place edit. args: the words after `sed`."""
    script, files, expect = [], [], False
    for a in args:
        if expect:
            script.append(a)
            expect = False
        elif a in ("-n", "--quiet", "--silent", "-E", "-r", "--regexp-extended"):
            continue
        elif a in ("-e", "--expression"):
            expect = True
        elif a.startswith("-"):
            return False            # -i, --in-place, -f script files, -s ... are out
        elif not script:
            script.append(a)
        else:
            files.append(a)
    return bool(script) and not expect and all(_SED_PRINT.match(x.strip()) for x in script)


def sort_readonly(args: list) -> bool:
    """sort without an output file, a temporary folder or a compress program. args: the words after `sort`."""
    for a in args:
        if a.startswith("--"):
            name = a.split("=", 1)[0]
            if len(name) > 2 and any(bad.startswith(name) for bad in _SORT_BAD_LONG):
                return False
        elif a.startswith("-") and _SORT_BAD_SHORT & set(a[1:]):
            return False            # -o, -T, -uo, -oFILE; also -to (separator 'o'): stricter than needed
        elif a[:1] == "/" and "/" not in a[1:] and a[1:2].lower() in ("o", "t"):
            return False            # Windows sort.exe /O[UTPUT] and /T[EMPORARY], should a shell reach it first
    return True


def uniq_readonly(args: list) -> bool:
    """uniq with at most one file: a second one is its output file. args: the words after `uniq`."""
    files, only_files = 0, False
    for a in args:
        if only_files or a == "-" or not a.startswith("-"):
            files += 1              # a number after -f/-s/-w counts too: stricter than needed
        elif a == "--":
            only_files = True
    return files <= 1


def _scan(cmd: str):
    """Read cmd the way bash quotes it. Return (expands, globs): expands is True for a backtick, a `$` outside single
    quotes or an unquoted `{` (brace expansion turns one word into options such as `{-o,x}`); globs is True for an
    unquoted `*`, `?` or `[`. The one `$` accepted outside single quotes is a `$` right before the closing double quote
    (`grep "^$" f`), which bash keeps as is. A backslash outside single quotes escapes the next character, so `\\'`
    does not open single quotes (shlex drops quotes, and bash, not shlex, runs the command)."""
    quote, i, n, globs = "", 0, len(cmd), False
    while i < n:
        ch = cmd[i]
        if quote == "'":
            if ch == "'":
                quote = ""
        elif ch == "\\":
            i += 1
            if i < n and cmd[i] in "$`":
                return True, globs  # an escaped `$` is literal in bash; refused anyway to keep this simple
        elif ch == "`":
            return True, globs
        elif ch == "$":
            if not (quote == '"' and cmd[i + 1:i + 2] == '"'):
                return True, globs
        elif ch == '"':
            quote = "" if quote else '"'
        elif not quote:
            if ch == "'":
                quote = "'"
            elif ch == "{":
                return True, globs
            elif ch in "*?[":
                globs = True
        i += 1
    return False, globs


def _expands(cmd: str) -> bool:
    return _scan(cmd)[0]


def _one_readonly(argv: list) -> bool:
    # The program must be a bare name. `A=/cat touch x` is an assignment then `touch` for bash, and `./cat` or
    # `x/cat` may be a file the step wrote itself; basename turned both into `cat`.
    if any(ch in argv[0] for ch in "/\\="):
        return False
    prog = argv[0].lower()
    if prog == "sed":
        return sed_readonly(argv[1:])
    if prog == "sort":
        return sort_readonly(argv[1:])
    if prog == "uniq":
        return uniq_readonly(argv[1:])
    if prog not in BASH_READ and prog != "git":
        return False
    if prog == "git":
        return (len(argv) > 1 and argv[1].lower() in _GIT_READ
                and not any(a.startswith(_GIT_BAD) for a in argv[2:]))
    if prog == "find" and any(a in _FIND_ACT for a in argv[1:]):
        return False
    return True


def bash_readonly(command: str) -> bool:
    cmd = str(command or "").strip()
    if not cmd or any(ch in _LINE_BREAKS for ch in cmd):
        return False
    expands, globs = _scan(cmd)
    if expands:
        return False
    cmd = _DISCARD.sub(" ", cmd)
    try:
        lex = shlex.shlex(cmd, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        lex.commenters = ""         # `cat x# ; touch y`: bash runs the part shlex would drop as a comment
        words = list(lex)
    except ValueError:
        return False
    parts, cur = [], []
    for w in words:
        if w in _CHAIN:
            parts.append(cur)
            cur = []
        elif w and all(ch in "();<>|&" for ch in w):
            return False            # >, >>, <, &, (, ): writes, input tricks, background or subshells
        else:
            cur.append(w)
    parts.append(cur)
    if globs and not all(p and os.path.basename(p[0]).lower() in _GLOB_SAFE for p in parts):
        return False                # a file named `-i`, `-delete` or `--output=x` would become an option
    return all(p and _one_readonly(p) for p in parts)


def protected_rel(rel: Any) -> bool:
    """A path (relative to a step folder) that runs or configures code: plugins/, .claude/, .git/, Javis/..."""
    # Compared without case and without trailing dots or spaces (2026-11-10): macOS and Windows open `Plugins/`,
    # `javis/loops` and `claude.md` as the protected folders and file, so an exact match let those spellings through.
    parts = [x.rstrip(". ").casefold() for x in Path(str(rel or "")).parts if x not in ("", ".")]
    parts = [x for x in parts if x]
    if not parts:
        return False
    return (parts[0] in _PROTECTED_PARTS_CF or parts[-1] in _PROTECTED_FILES_CF or ".git" in parts
            or parts[-1] == _GIT_DIR_MARKER_CF)


def _inside(path: str, roots: list) -> bool:
    """Inside one of the step folders AND not a protected path there."""
    if not path or not roots:
        return False
    try:
        p = Path(path).expanduser().resolve()
    except Exception:  # noqa: BLE001
        return False
    for r in roots:
        try:
            rel = p.relative_to(r)
        except ValueError:
            continue
        return not protected_rel(rel)
    return False


def webfetch_free(url: Any) -> bool:
    """Reading a page is in scope; a URL with a query string or a token-looking path may act (a bot's sendMessage)."""
    from urllib.parse import urlparse
    try:
        u = urlparse(str(url or ""))
    except Exception:  # noqa: BLE001
        return False
    if u.scheme not in ("http", "https") or u.query or "@" in u.netloc:
        return False
    low = u.path.lower()
    return not any(w in low for w in ("/bot", "send", "token", "webhook", "hook", "api/"))


def _native_args(tool: str, inp: dict) -> Any:
    """What makes two native calls the same action. Shell tools: the command alone (the description, timeout and
    background flag vary between runs of the same command)."""
    if tool in SHELL_TOOLS:
        return {"command": str((inp or {}).get("command") or "")}
    if tool == "WebFetch":
        # Issue 1950: the question asked about a page changes from one step to the next, the page fetched does not.
        return {"url": str((inp or {}).get("url") or "")}
    return {k: v for k, v in (inp or {}).items() if k not in ("description",)}


# Issue 1950: words in an address that may make a GET act (a bot's sendMessage, a delete link, an Apps Script /exec,
# an ntfy publish, a key in the query). Only a fetch of an address with none of them is approved for the whole job.
# Matching is on the fully percent-decoded, lower-cased path and query; a false match only means the approval stays
# bound to its step, as before, so the list errs on the side of matching.
_ACTION_WORDS = ("bot", "send", "token", "webhook", "hook", "delete", "remove", "post", "publish", "order", "pay",
                 "charge", "update", "create", "write", "upload", "submit", "key", "secret", "auth", "password",
                 "login", "logout", "subscribe", "confirm", "approve", "cancel", "reset", "exec", "run", "trigger",
                 "macro", "invoke", "rpc", "graphql", "mutat", "notify", "alert", "message", "mail", "sms", "push",
                 "deploy", "start", "stop", "kill", "fire", "action", "command", "cmd", "callback", "redirect")
# The only query keys a job-wide read may carry: paging, search and display. Any other key (message=, chat_id=,
# row=, job=...) is what makes a GET endpoint act, so such a fetch stays approved per step.
_NAV_QUERY_KEYS = frozenset({"page", "p", "q", "query", "search", "s", "lang", "hl", "locale", "tab", "sort",
                             "order_by", "limit", "offset", "per_page", "version", "v", "view", "section", "format"})


def _fully_unquoted(text: str) -> str:
    from urllib.parse import unquote
    for _ in range(5):
        nxt = unquote(text)
        if nxt == text:
            break
        text = nxt
    return text


def job_wide_read(kind: str, name: str, args: Any) -> bool:
    """True for an outside call that only reads, so the owner's approval of it holds for every step of the same job
    (issue 1950: a public page approved in one step was stopped again in the next). Only a native WebFetch of a plain
    http(s) address qualifies: WebFetch only GETs, the decoded path has no action word, and the query has only paging,
    search or display keys. Every other call that reaches the gate (hub tools classed write or danger, plugin tools
    above read-only, shell commands outside the read-only list, file writes, connector actions) may act, so its
    approval stays bound to its step and is used once."""
    if kind != "native" or name != "WebFetch" or not isinstance(args, dict):
        return False
    from urllib.parse import parse_qsl, urlparse
    try:
        u = urlparse(str(args.get("url") or ""))
    except Exception:  # noqa: BLE001
        return False
    if u.scheme not in ("http", "https") or not u.netloc or "@" in u.netloc or u.params or u.fragment:
        return False
    path = _fully_unquoted(u.path).lower()
    query = _fully_unquoted(u.query).lower()
    if any(w in path or w in query for w in _ACTION_WORDS):
        return False
    try:
        keys = [k for k, _ in parse_qsl(query, keep_blank_values=True, strict_parsing=bool(query))]
    except ValueError:
        return False
    return all(k in _NAV_QUERY_KEYS for k in keys)


def is_native(tool: str) -> bool:
    """A tool name an approval request declares that the PreToolUse hook (not the hub) will see at call time."""
    t = str(tool or "")
    return t in NATIVE_DECLARABLE or (t.startswith("mcp__") and not t.startswith("mcp__javis__"))


def short_text(text: Any, n: int = LABEL_COMMAND_MAX) -> str:
    """One line, whitespace collapsed, cut at `n` characters with an ellipsis."""
    one = " ".join(str(text or "").split())
    return one if len(one) <= n else one[:n - 1].rstrip() + "…"


def native_label(tool: str, inp: Any) -> str:
    """What the card's summary line says about one native call: the tool and the command, file or address it acts on,
    shortened. The full call is kept separately (`call`) for the card's list of exact calls."""
    d = inp if isinstance(inp, dict) else {}
    what = d.get("command") if tool in SHELL_TOOLS else (d.get("file_path") or d.get("notebook_path") or d.get("url") or "")
    what = short_text(what)
    return f"{tool}: {what}" if what else str(tool or "")


def classify_native(tool: str, inp: dict, roots: list) -> str:
    """'free' (runs) or 'outside' (needs approval)."""
    name = str(tool or "")
    if name.startswith("mcp__javis__") or name.startswith("mcp__javis-plugins__"):
        return "free"           # the hub and the plugin host apply the gate themselves
    if name in NATIVE_FREE:
        return "free"
    if name in NATIVE_WRITE:
        path = (inp or {}).get("file_path") or (inp or {}).get("notebook_path") or ""
        return "free" if _inside(str(path), roots) else "outside"
    if name == "Bash":
        return "free" if bash_readonly((inp or {}).get("command")) else "outside"
    if name == "WebFetch":
        return "free" if webfetch_free((inp or {}).get("url")) else "outside"
    if name.startswith("mcp__"):
        last = name.rsplit("__", 1)[-1].lower()
        return "free" if last.startswith(_READ_VERBS) else "outside"
    return "outside"


def native_check(gate_id: Optional[str], tool: str, inp: dict) -> tuple:
    g = get(gate_id)
    if g is None:
        return False, NO_GATE_NOTE
    if classify_native(tool, inp, g.roots) == "free":
        return True, ""
    args = _native_args(tool, inp)
    return decide(g, "native", tool, args, native_label(tool, inp))


# ---- protected files: fingerprint before a gated step, report what it changed ----
# Defense in depth for engines whose own file tools are not hooked (Codex in its workspace sandbox): a gated step that
# changed a file that runs or configures code is stopped for the owner, like a refused action. Javis/ (written by the
# server itself all the time) and .claude/skills (the server's skill mirror) are left out so the server's own writes
# never look like the step's.

PROTECT_MAX_FILES = 2000
_PROTECT_SKIP = ("Javis", ".javis")
# Issue 1950: the server commits the brain on its own (auto-learn, GitHub sync), so files git rewrites on every commit
# (index, HEAD, refs, logs, COMMIT_EDITMSG...) stopped steps for changes nobody in the team made. Those are left out.
# Everything else in a git dir stays watched: config and hooks run code, and so can a planted `commondir` or `gitdir`
# (git then reads config and hooks from the folder it names). The rule is "watch all, skip known noise", never the
# other way round, so a file git learns to read tomorrow is watched by default. It applies to every git dir inside
# .git: the main one, each submodule (.git/modules/<x>/) and each linked worktree (.git/worktrees/<x>/).
_GIT_NOISE_DIRS = frozenset({"objects", "lfs", "logs", "refs", "rr-cache"})
_GIT_NOISE_FILES = frozenset({
    "index", "HEAD", "ORIG_HEAD", "FETCH_HEAD", "MERGE_HEAD", "MERGE_MSG", "MERGE_MODE", "MERGE_RR", "AUTO_MERGE",
    "CHERRY_PICK_HEAD", "REVERT_HEAD", "BISECT_LOG", "COMMIT_EDITMSG", "packed-refs", "description", "shallow",
    "gc.log", "gc.pid"})
_GIT_NESTED = ("modules", "worktrees")


def _git_inner(parts: tuple) -> tuple:
    """Path parts below `.git/` -> the parts below the innermost git dir they sit in (a submodule's or a worktree's)."""
    i = 0
    while len(parts) - i > 2 and parts[i] in _GIT_NESTED:
        nested = parts[i]
        i += 2
        if nested == "worktrees":
            break
    return parts[i:]


def _git_noise_dir(rel_parts: tuple) -> bool:
    """rel_parts: a folder below `.git/`. True for objects/, refs/, logs/... directly in a git dir."""
    inner = _git_inner(rel_parts)
    return len(inner) == 1 and inner[0] in _GIT_NOISE_DIRS


def _git_watched(rel_parts: tuple) -> bool:
    """rel_parts: a file below `.git/`. False only for files git rewrites on every commit."""
    inner = _git_inner(rel_parts)
    if len(inner) == 1 and (inner[0] in _GIT_NOISE_FILES or inner[0].endswith(".lock")):
        return False
    return True


def _protected_files(root: Path) -> list:
    out = []
    root = Path(root)
    if not root.is_dir():
        return out
    for name in PROTECTED_PARTS:
        if name in _PROTECT_SKIP:
            continue
        base = root / name
        if base.is_dir():
            is_git = name == ".git"
            for dp, dns, fns in os.walk(base):
                rel = Path(dp).relative_to(root)
                if is_git:
                    dns[:] = [d for d in dns if not _git_noise_dir(rel.parts[1:] + (d,))]
                else:
                    dns[:] = [d for d in dns if d not in ("node_modules", "__pycache__", "objects", "lfs", "logs")
                              and not (rel == Path(".claude") and d == "skills")]
                for fn in fns:
                    if is_git and not _git_watched(rel.parts[1:] + (fn,)):
                        continue
                    out.append(Path(dp) / fn)
                    if len(out) >= PROTECT_MAX_FILES:
                        return out
        elif base.is_file():
            out.append(base)
    for name in PROTECTED_FILES:
        if (root / name).is_file():
            out.append(root / name)
    out.extend(_git_dirs_below(root, PROTECT_MAX_FILES))
    return out


# A step whose writes are not hooked (Codex) can plant a git repository anywhere in its folders: a folder holding HEAD,
# objects/ and refs/, with a config whose fsmonitor or diff driver runs a command, or a nested `.git`. A later step's
# read-only `git status` there would run it. The whole tree is walked for those, .git folders included (a git dir can
# hide inside refs/ or objects/, whose churn is not watched), and nothing is skipped by name, so node_modules/ or
# Javis/ is no hiding place. A symlinked folder is watched as such: os.walk does not follow it and git does.
# The walk stops after this many entries, which a brain or a project without its build output stays well under.
PLANT_SCAN_MAX = 200000
_GIT_CONTROL = ("head", "config", "commondir", "gitdir")


def _git_dirs_below(root: Path, limit: int) -> list:
    out, seen = [], 0

    def control(here: Path, files_cf: dict, names) -> None:
        out.extend(here / files_cf[n] for n in names if n in files_cf)
        for sub in ("hooks", "info"):
            for sp, _sd, sf in os.walk(here / sub):
                out.extend(Path(sp) / f for f in sf)

    for dp, dns, fns in os.walk(root):
        seen += len(dns) + len(fns)
        here = Path(dp)
        rel = here.relative_to(root).parts
        files_cf = {f.casefold(): f for f in fns}
        dirs_cf = {d.casefold() for d in dns}
        # A symlinked folder, or a dangling link that may become one. Links to files (node_modules/.bin) are not git's
        # way in and change with every install.
        out.extend(here / x for x in dns + fns
                   if os.path.islink(here / x) and (x in dns or not os.path.exists(here / x)))
        git_at = next((i for i, x in enumerate(rel) if x.casefold() == ".git"), None)
        if git_at is None:
            if "head" in files_cf:
                # A folder git could take as a repository: watch the files it reads commands from.
                control(here, files_cf, _GIT_CONTROL)
            if ".git" in files_cf and here != root:
                out.append(here / files_cf[".git"])
        else:
            below = rel[git_at + 1:]
            if "head" in files_cf and ("commondir" in files_cf or {"objects", "refs"} <= dirs_cf):
                # A git dir inside a .git: a submodule's, a worktree's, or one hidden in refs/ or objects/. Its HEAD
                # moves with every commit, so only the files that run commands are watched.
                control(here, files_cf, _GIT_CONTROL[1:])
            in_noise = any(_git_noise_dir(below[:i]) for i in range(1, len(below) + 1))
            if rel[0] != ".git" and not in_noise:
                # A nested .git (the root one is watched by _protected_files): everything but commit churn.
                out.extend(here / f for f in fns if _git_watched(below + (f,)))
        if len(out) >= limit or seen >= PLANT_SCAN_MAX:
            break
    return out[:limit]


def protect_snapshot(roots: list) -> dict:
    snap = {}
    for r in roots or []:
        for p in _protected_files(Path(r)):
            try:
                st = p.stat()
            except OSError:
                try:
                    st = p.lstat()       # a symlink whose target is missing still counts as there
                except OSError:
                    continue
            snap[str(p)] = (st.st_size, st.st_mtime_ns)
    return snap


def protect_changes(roots: list, snap: dict) -> list:
    """Watched files that changed since `snap`. A file the server itself rewrote (an engine's MCP config, see
    own_writes.py) is left out, unless someone else changed it as well."""
    now = protect_snapshot(roots)
    return sorted(p for p in set(now) | set(snap)
                  if now.get(p) != snap.get(p) and not own_writes.settled(p, snap.get(p), now.get(p)))


# ---- providers ----

# Same ids as aux_engine (kept literal so this module imports nothing heavy).
CLAUDE = "anthropic-cli"
CODEX = "openai-oauth"
GROK = "grok-cli"
ANTIGRAVITY = "antigravity-cli"


def provider_support(provider: str, *, codex_sandbox: Optional[str] = "workspace-write", grok_deny: bool = True,
                     api_providers: tuple = ()) -> dict:
    """{"ok": can run a gated tool step, "approved_actions": an approved outside action can run on it, "reason": ...}."""
    p = str(provider or CLAUDE)
    if p == CLAUDE:
        return {"ok": True, "approved_actions": True, "reason": ""}
    if p == CODEX:
        if codex_sandbox != "workspace-write":
            # Issue 1551: the stock Docker image sets JAVIS_CODEX_SANDBOX=off, and the old text gave a Docker + ChatGPT
            # owner no way to keep Codex. It now names the setting that turns the sandbox back on.
            from localefmt import chu  # lazy: this module keeps its imports light
            return {"ok": False, "approved_actions": False,
                    "reason": chu("Codex đang chạy không có sandbox riêng (JAVIS_CODEX_SANDBOX=off, mặc định của ảnh "
                                  "Docker) nên Javis không chặn được lệnh máy của nó trước khi chạy. Muốn giữ Codex "
                                  "trên Docker: đặt JAVIS_CODEX_SANDBOX=auto và cho container chạy được sandbox, xem "
                                  "tài liệu Cấu hình env",
                                  "Codex runs without its own sandbox (JAVIS_CODEX_SANDBOX=off, the Docker image "
                                  "default), so Javis cannot stop its shell commands before they run. To keep Codex on "
                                  "Docker, set JAVIS_CODEX_SANDBOX=auto and let the container run the sandbox, see the "
                                  "env configuration guide")}
        return {"ok": True, "approved_actions": True, "reason": ""}
    if p in api_providers:
        return {"ok": True, "approved_actions": True, "reason": ""}
    if p == GROK:
        # Review 0.207.0: Grok reads its hub level from a config file shared by the whole brain, which another Grok
        # turn can rewrite to full while this step runs, and its own Write is not limited to the step folders.
        return {"ok": False, "approved_actions": False,
                "reason": ("Grok Build đọc mức quyền từ một file cấu hình dùng chung cho cả bộ não và ghi file không giới "
                           "hạn thư mục, nên Javis không bảo đảm chặn được trước khi chạy")}
    if p == ANTIGRAVITY:
        return {"ok": False, "approved_actions": False,
                "reason": "Antigravity CLI không có cách chặn công cụ của chính nó trước khi chạy ở mức này"}
    return {"ok": False, "approved_actions": False, "reason": f"{p} chưa được kiểm là chặn được công cụ trước khi chạy"}


def unsupported_text(reason: str, *, assistant: str = "", choices: tuple = ()) -> str:
    """Why a gated step was refused, recovery FIRST: the runner keeps 300 characters of it, the job list 200, and the
    reasons above run long (PR #904: on Docker the "Try again" part was cut off). `choices`: labels of the connected
    providers this machine can gate, never the refused one (main._team_gate_choices). Never suggests full mode: that
    drops the approvals instead of fixing the provider."""
    from localefmt import chu  # lazy: this module keeps its imports light
    names = [str(c) for c in choices if c][:3]
    if names:
        vi_or, en_or = (names[0], names[0]) if len(names) == 1 else (
            ", ".join(names[:-1]) + " hoặc " + names[-1], ", ".join(names[:-1]) + " or " + names[-1])
        return chu(
            "Bước này chưa chạy. Ở trang Cộng sự, đổi model của {vi_who} sang {vi_or} rồi bấm Thử lại. "
            "Lý do: nhóm ở quyền 'cần duyệt' mà {reason}.",
            "This step did not run. On the Partners page, switch {en_who} to {en_or}, then press Try again. "
            "Why: the team needs approvals and {reason}.",
            vi_who=assistant or "trợ lý làm bước này", en_who=assistant or "the assistant of this step",
            vi_or=vi_or, en_or=en_or, reason=reason)
    return chu(
        "Bước này chưa chạy. Chưa có model nào đã kết nối chạy được quyền này: kết nối Claude Code hoặc một API key ở "
        "trang Models, rồi đổi model của {vi_who} ở trang Cộng sự và bấm Thử lại. "
        "Lý do: nhóm ở quyền 'cần duyệt' mà {reason}.",
        "This step did not run. No connected model can run it with approvals: connect Claude Code or an API key on the "
        "Models page, switch {en_who} on the Partners page, then press Try again. "
        "Why: the team needs approvals and {reason}.",
        vi_who=assistant or "trợ lý làm bước này", en_who=assistant or "the assistant of this step", reason=reason)
