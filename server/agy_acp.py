"""Antigravity chat turns over `agy acp` (Agent Client Protocol), kept warm between turns (2026-11-24).

Why ACP and not `--input-format stream-json` (agy_warm.py). Measured on agy 1.5.15, Windows, gemini-3.8-flash-high:
the stream-json output sends NOTHING while the model thinks (its output struct has no thinking field, and the
`showThinking` setting only reaches the terminal UI). A 250-word answer sat 12 to 18 s on an empty chat, then arrived
in 3.5 s, which read as "Antigravity waits for the whole answer before it writes". `agy acp` streams:

    agent_thought_chunk            a summary of the model's thinking, the first after about 5 s, then about every 3 s
    agent_message_chunk            the answer, token by token
    tool_call / tool_call_update   each tool step with its arguments and its output

It also reaches a ready session in 1.2 to 1.7 s, against 2.2 to 2.5 s to `init` on stream-json.

The protocol (JSON-RPC 2.0, one JSON object per line on stdin and stdout), as agy 1.5.15 answers it:
- initialize {protocolVersion: 1} -> agentCapabilities (sessionCapabilities.resume and load).
- session/new {cwd, mcpServers} -> {sessionId, models, configOptions}. agy loads the HOME mcp_config files on its own
  but NOT the workspace one (<cwd>/.agents/mcp_config.json), which stream-json does: checked with a probe server only
  that file named, stream-json called it and ACP did not see it. So `mcp_servers` passes the workspace entries, and
  always the hub entry Javis wrote for THIS turn (cli.hub_entry): the HOME file is shared by every brain, and two
  brains starting at once could otherwise read each other's X-Javis-Vault. Both http and stdio entries work, and a
  passed "javis" is the one used when HOME has one too. An MCP tool then runs as `mcp_<server>_<tool>` (not the
  `call_mcp_tool` of stream-json), and its step carries no output. The hub entry also carries the process's lane key
  as `X-Javis-Turn` (turn_lane.py), pointed at the running turn, so hub tools know who is talking (#2275: without it
  every owner turn read as nobody and javis_improve refused to save).
- session/resume {sessionId, cwd, mcpServers: []} -> {} continues a stored conversation without replaying it. The
  store is shared with stream-json BOTH ways, so the ids in sessions.AGY_THREAD_COLUMN keep working and the stream
  fallback resumes a thread this path opened. An unknown id is an ERROR here (-32603 "Failed to read session"),
  unlike `--conversation`, which quietly opens a new one.
- session/set_model {sessionId, modelId} -> {}; an unknown id is -32602. There is no --model or --effort flag:
  session/set_config_option {configId: "thought_level"} sets the effort of a model whose name does not carry one.
- session/prompt {sessionId, prompt: [{type: "text", text}]} -> session/update notifications, then the reply
  {stopReason, usage: {inputTokens, outputTokens, cachedReadTokens, thoughtTokens, totalTokens}} for THIS turn
  (inputTokens leaves the cached part out). The notification usage_update.used is the thread's size.
- `--dangerously-skip-permissions` approves every tool. Without it, agy reads and writes inside its working folder and
  the system temp folder without asking and sends session/request_permission for anything else (measured on 1.5.32,
  D9, 2026-12-16: HOME, the state folder, a folder next to its own, every shell command). That request is answered
  here: allow on full/auto, reject otherwise. `--sandbox` changed nothing measurable, and 1.5.32 no longer lists it.
- EOF on stdin ends the process.

Same contract as agy_warm.run, so main.py does not know which one served the turn, plus one event: `thinking`. The
owner's dashboard chat comes here (main sets `cli.stream_turns`), and so does every customer bot turn (`cli.bot_turn`,
issue #2314), on this path only. A bot turn is held to the bot's own access on the same model, never moved to another:
- the bot's hub entry (its own brain and level, X-Javis-Bot) gets a fresh name for the session. Every HOME
  name including "javis" is masked with a server offering no tools. A text-only turn has only those empty servers.
- every permission request is rejected unless it is a call to that registered hub (BOT_POLICY). The process runs with
  `--sandbox` when agy lists it, never `--dangerously-skip-permissions`, in an empty folder of its own, with TMPDIR
  inside that folder (antigravity_cli.bot_temp_env), so the folder is the one place agy reaches without asking;
- agy still runs file steps in that folder without asking, so any step that is not a "javis" call ends the turn at
  once (the tripwire): the turn is cancelled, the process stopped, its text dropped, and `cli.bot_tripped` names the
  step. On 1.5.32 the step's first notice comes under 10 ms before it completes. Two reads do not end the turn
  (2026-12-25, `harmless_read`): a path inside that empty folder where nothing exists, which is what a model opens when
  its role tells it to read a file, and the tool descriptions agy saves for this session's own hub
  (~/.gemini/antigravity-cli/mcp/<hub name>/, issue #2734), which the model opens before it calls one of them. Neither
  shows the bot anything it may not see. Not measured on a real agy: that the turn goes on after such a read;
- no warm process, no resumed thread, and no stream-json or one-shot fallback, which would load HOME's servers as
  they are. Anything that fails before the message is sent
raises agy_warm.Fallback and AntigravityCLI.query tries the stream-json path, then one-shot (a bot turn reports the error instead).
JAVIS_AGY_ACP=0 turns this path off, for the owner's chat only.

A run of the owner's below Full access (`cli.hub_only`, 2026-12-23) is held the same way without the tripwire: the hub at
the run's level is its only MCP server, every other permission request is rejected, and its working folder is an empty
scratch folder. The parts are the ones D8 and D9 measured on 1.5.32; the whole was only run against the test double.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import secrets
import sys
import time
from pathlib import Path
from typing import AsyncIterator, Optional

import agy_warm
import turn_lane
import warm_pool
from agy_warm import Fallback

ENV_SWITCH = "JAVIS_AGY_ACP"
# One pool kind for both transports: a sign-in change drops either (main's drop_kind), and a slot of the other
# transport is closed by its fingerprint ("config_changed").
KIND = agy_warm.KIND
# How `agy --help` lists the command ("acp  Start the Agent Client Protocol (ACP) stdio server").
HELP_MARK = "Agent Client Protocol"
PROTOCOL_VERSION = 1
SETUP_TIMEOUT_S = agy_warm.START_TIMEOUT_S
EFFORT_OPTION = "thought_level"
# A turn that ended with an answer. max_tokens keeps what was written; "refusal" and "cancelled" are errors.
OK_STOPS = ("end_turn", "max_tokens", "max_turn_requests")
OUTPUT_CAP = 2000
THOUGHT_CAP = 4000
# Customer bot turns (issue #2314, see the module docstring).
BOT_POLICY = "bot"
HUB_NAME = "javis"
# agy's own steps that only read one path, and the argument that carries it (lower case).
READ_STEPS = frozenset({"read_file", "view_file", "list_dir", "list_directory"})
READ_PATH_KEYS = frozenset({"path", "absolutepath", "filepath", "file_path", "directorypath"})
READ_NOTE_KEYS = frozenset({"toolsummary", "toolaction"})     # the model's own words about the step
HARMLESS_READS_MAX = 30       # per turn; one more ends it like any native step
NULL_SERVER = Path(__file__).resolve().with_name("mcp_null_server.py")


def enabled() -> bool:
    return str(os.getenv(ENV_SWITCH, "1")).strip().lower() not in ("0", "false", "no", "off")


def available() -> bool:
    """This agy has the `acp` command (1.5.x does; an older one only has stream-json)."""
    import antigravity_cli
    return antigravity_cli.co_co(HELP_MARK)


class AcpError(Exception):
    """agy answered a request with a JSON-RPC error."""

    def __init__(self, code, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class AcpHandle(warm_pool.Handle):
    """A running `agy acp` with its session open, kept between turns of one chat."""
    kind = KIND

    def __init__(self, proc, lines, session_id: str, last_id: int, lane: Optional[turn_lane.Lane] = None):
        self.proc = proc
        self.lines = lines
        self.session_id = session_id
        self._last_id = last_id        # JSON-RPC ids are unique per connection, so the count lives with it
        # The hub's X-Javis-Turn of this process (with_turn_key), fixed at session start; None without a hub entry.
        self.lane = lane

    def new_id(self) -> int:
        self._last_id += 1
        return self._last_id

    def alive(self) -> bool:
        return self.proc.poll() is None

    async def close(self) -> None:
        if self.lane is not None:
            self.lane.close()
        agy_warm.hand_back(self.proc)


def _line(obj: dict) -> str:
    """Every non-ASCII character escaped, as on the stream path: a read cut inside a character cannot happen."""
    return json.dumps(obj, ensure_ascii=True) + "\n"


def request_line(rid: int, method: str, params: dict) -> str:
    return _line({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})


def hub_call(name: str, args, servers=(), hub_name=HUB_NAME) -> bool:
    """A tool step that calls the session's registered hub, either directly or through call_mcp_tool.
    An empty hub_name denies all calls. `servers` (longest first, as server_names gives them) settles a name another server's prefix
    also fits, such as a HOME server called "javis_x". Anything else, native tools first, is not."""
    import antigravity_cli
    low = str(name or "").strip().lower()
    if not low or not hub_name:
        return False
    if low == antigravity_cli._MCP_CALL.lower():
        named = {str(k).lower(): v for k, v in args.items()} if isinstance(args, dict) else {}
        return str(named.get("servername") or "").strip().lower() == hub_name
    names = sorted({str(n) for n in (servers or ()) if n} | {hub_name}, key=len, reverse=True)
    for server in names:
        prefix = f"mcp_{server}_".lower()
        if low.startswith(prefix) and len(low) > len(prefix):
            return server.lower() == hub_name
    return False


def step_name(update) -> tuple:
    """(toolCallId, the step's own name, its arguments) of a tool_call / tool_call_update, as `translate` reads them
    before unwrapping; ("", "", {}) for anything else."""
    if not isinstance(update, dict) or str(update.get("sessionUpdate") or "") not in ("tool_call", "tool_call_update"):
        return "", "", {}
    args = update.get("rawInput") if isinstance(update.get("rawInput"), dict) else update.get("args")
    return (str(update.get("toolCallId") or ""), str(update.get("name") or update.get("title") or ""),
            args if isinstance(args, dict) else {})


def native_step(update, st: dict) -> str:
    """For a bot turn: the name of a tool step that is not a "javis" call, "" when there is none. A step seen before
    is not checked again; a "javis" one is remembered in st["hub_ids"], so its permission request is allowed."""
    if not isinstance(update, dict) or str(update.get("sessionUpdate") or "") not in ("tool_call", "tool_call_update"):
        return ""
    tid, name, args = step_name(update)
    if tid and (tid in st["tools"] or tid in st["hub_ids"]):
        return ""
    if hub_call(name, args, st.get("servers") or (), st.get("hub_name", HUB_NAME)):
        if tid:
            st["hub_ids"].add(tid)
        return ""
    return name or "tool"


def refused_step(line: str, msg: dict) -> str:
    """The tool step whose permission request `line` (answer_request's reply to `msg`) turned down, "" otherwise."""
    if msg.get("method") != "session/request_permission":
        return ""
    params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
    outcome = ((json.loads(line).get("result") or {}).get("outcome") or {})
    chosen = next((o.get("kind") for o in (params.get("options") or [])
                   if isinstance(o, dict) and o.get("optionId") == outcome.get("optionId")), None)
    if outcome.get("outcome") == "selected" and str(chosen or "").startswith("allow"):
        return ""
    call = params.get("toolCall") if isinstance(params.get("toolCall"), dict) else {}
    _tid, name, args = step_name({**call, "sessionUpdate": "tool_call"})
    named = {str(k).lower(): v for k, v in args.items()}
    if named.get("servername") or named.get("toolname"):
        name = f"{named.get('servername') or '?'}/{named.get('toolname') or '?'}"
    return " ".join((name or "tool").split())[:120]


def hub_name_note(hub_name: str) -> str:
    """Told to a held turn, whose hub has a name of its own (hub_alias): agy keeps the tool lists of earlier sessions on
    disk under "javis", and a model that calls that name gets nothing (issue #2734)."""
    return ("# === JAVIS MCP SERVER NAME ===\nIn this message the Javis MCP server is named exactly "
            f'"{hub_name}". Use that as the server name in every MCP call. A server or a saved tool list named '
            f'"{HUB_NAME}" is an old one with no tools: do not call it.\n\n')


def after_refusal(refused: list, hub_name: str) -> str:
    """The one follow-up a turn gets when a refused step ended it before it wrote anything (issues #2734, #2677)."""
    where = (f' The Javis MCP server is named exactly "{hub_name}": call its tools for files and connected services.'
             if hub_name else " To look at files, open them with your file viewing tool.")
    return ("Your last message ended without an answer because this step was refused by a permission rule: "
            + "; ".join(refused[-3:]) + ". Do not call it again, and do not run terminal commands." + where
            + " What you already did still stands, do not repeat it. Go on from there and write the final answer now. "
              "When something could not be done without the refused step, say so in the answer.")


def tool_note_folder(cli, hub_name: str) -> Optional[Path]:
    """Where agy saves the tool descriptions of this session's hub. None unless the hub has a name of its own: the
    folder "javis" may hold the owner's list, left by a run at Full access."""
    import antigravity_cli
    if not str(hub_name or "").startswith(HUB_NAME + "_"):
        return None
    home = Path(cli.agy_home) if getattr(cli, "agy_home", None) else antigravity_cli._home_dir()
    return home / ".gemini" / "antigravity-cli" / "mcp" / hub_name


def _harmless_path(args, folder, notes=None) -> bool:
    """The arguments of a read step name one path that shows a bot nothing new: inside `folder` (the turn's own empty
    folder) where there is no file, or a .json or .md inside `notes` (tool_note_folder). Anything unclear is False:
    another text argument, `..`, a path something could expand, the temp folder agy itself writes to."""
    import antigravity_cli
    if not isinstance(args, dict):
        return False
    paths = []
    for k, v in args.items():
        key = str(k).lower()
        if key in READ_PATH_KEYS:
            paths.append(v)
        elif key not in READ_NOTE_KEYS and not (v is None or isinstance(v, (bool, int, float))):
            return False
    if len(paths) != 1 or not isinstance(paths[0], str) or not paths[0].strip():
        return False
    raw = paths[0].strip()
    if any(c in raw for c in "~$%\0") or ".." in raw.replace("\\", "/").split("/"):
        return False
    try:
        base = Path(str(folder)).resolve()
        target = (base / raw).resolve()          # an absolute `raw` replaces `base`
        if notes is not None:
            # The parent is resolved, the hub's own folder is not: a link in its place leads nowhere.
            own = notes.parent.resolve() / notes.name
            if target == own or (target.is_relative_to(own) and target.suffix.lower() in (".json", ".md")):
                return True
        if not target.is_relative_to(base):
            return False
        parts = target.relative_to(base).parts
        if parts and parts[0].lower() == antigravity_cli.BOT_TEMP_DIR.lower():
            return False
        return not parts or not os.path.lexists(target)
    except (OSError, ValueError, RuntimeError):
        return False


def harmless_read(update, st: dict, folder, notes=None) -> bool:
    """For a bot turn: this native step only reads a path that shows it nothing new (_harmless_path), so the turn may go
    on. Every later notice of the step that carries arguments is checked again."""
    tid, _, args = step_name(update)
    seen = st["harmless_reads"]
    if not tid:
        return False
    name = str(update.get("name") or "").strip().lower()
    if tid in seen:
        return (not name or name in READ_STEPS) and (not args or _harmless_path(args, folder, notes))
    name = name or str(update.get("title") or "").strip().lower()
    if name not in READ_STEPS or len(seen) >= HARMLESS_READS_MAX or not _harmless_path(args, folder, notes):
        return False
    seen.add(tid)
    return True


def answer_request(msg: dict, mode: Optional[str], hub_ids=(), servers=(), hub_name=HUB_NAME) -> str:
    """agy's own request to the client. A permission request is allowed on full/auto and rejected otherwise (any
    unknown mode rejects); on BOT_POLICY only a "javis" call (`hub_call`, or a step `native_step` let through, in
    `hub_ids`) is allowed. Anything else is "method not found" so agy never waits on it."""
    if msg.get("method") == "session/request_permission":
        params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
        opts = [o for o in (params.get("options") or []) if isinstance(o, dict)]
        if str(mode or "") == BOT_POLICY:
            call = params.get("toolCall") if isinstance(params.get("toolCall"), dict) else {}
            tid, name, args = step_name({**call, "sessionUpdate": "tool_call"})
            allow = bool(tid and tid in (hub_ids or ())) or hub_call(name, args, servers, hub_name)
        else:
            allow = str(mode or "").strip().lower() in ("full", "auto")
        pick = None
        for kind in (("allow_once", "allow_always") if allow else ("reject_once", "reject_always")):
            pick = next((o.get("optionId") for o in opts if o.get("kind") == kind and o.get("optionId")), None)
            if pick:
                break
        outcome = {"outcome": "selected", "optionId": pick} if pick else {"outcome": "cancelled"}
        return _line({"jsonrpc": "2.0", "id": msg.get("id"), "result": {"outcome": outcome}})
    return _line({"jsonrpc": "2.0", "id": msg.get("id"),
                  "error": {"code": -32601, "message": "Method not found"}})


def effort_for(model, effort, config=None) -> str:
    """The thought_level to set, "" for none. Same rule as the flags: a model whose name carries its effort
    (gemini-3.8-flash-high) takes none, and a value the session does not offer is not sent."""
    import antigravity_cli
    eff = str(effort or "").strip().lower()
    if not eff or antigravity_cli.model_khoa_effort(model):
        return ""
    for opt in config or []:
        if isinstance(opt, dict) and opt.get("id") == EFFORT_OPTION:
            values = {str(o.get("value")) for o in (opt.get("options") or []) if isinstance(o, dict)}
            return eff if eff in values else ""
    return eff


def _pairs(d) -> list:
    return [{"name": str(k), "value": str(v)} for k, v in d.items()] if isinstance(d, dict) else []


def acp_server(name: str, entry) -> Optional[dict]:
    """One mcp_config entry (agy's schema: serverUrl/url + headers, or command + args + env) -> an ACP McpServer.
    None for a disabled or unreadable entry."""
    if not isinstance(entry, dict) or entry.get("disabled") is True:
        return None
    url = entry.get("serverUrl") or entry.get("url") or entry.get("httpUrl")
    if isinstance(url, str) and url.strip():
        return {"type": "http", "name": name, "url": url.strip(), "headers": _pairs(entry.get("headers"))}
    cmd = entry.get("command")
    if isinstance(cmd, str) and cmd.strip():
        args = entry.get("args") if isinstance(entry.get("args"), list) else []
        return {"name": name, "command": cmd.strip(), "args": [str(a) for a in args], "env": _pairs(entry.get("env"))}
    return None


def null_server(name: str) -> dict:
    """An MCP server with no tools, under `name` (mcp_null_server.py)."""
    return {"name": str(name), "command": sys.executable, "args": ["-I", str(NULL_SERVER)], "env": []}


def home_config_paths(cli=None) -> list:
    """Every HOME mcp_config agy may load on its own: its two files under the HOME it runs with (an extra account's,
    then the machine's), whatever JAVIS_AGY_MCP_HOME says (that switch only stops Javis writing them), plus the file
    JAVIS_AGY_MCP_CONFIG names."""
    import antigravity_cli
    homes = [Path(cli.agy_home)] if cli is not None and getattr(cli, "agy_home", None) else []
    homes.append(antigravity_cli._home_dir())
    paths: list = []
    for h in homes:
        paths += [h / ".gemini" / "config" / "mcp_config.json", h / ".gemini" / "antigravity-cli" / "mcp_config.json"]
    extra = (os.environ.get("JAVIS_AGY_MCP_CONFIG") or "").strip()
    if extra:
        paths.append(Path(extra).expanduser())
    out: list = []
    for p in paths:
        if p not in out:
            out.append(p)
    return out


def home_server_names(cli=None) -> list:
    """The names of the MCP servers in agy's HOME config files (home_config_paths)."""
    names: list = []
    for p in home_config_paths(cli):
        try:
            doc = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        except Exception as e:  # noqa: BLE001 - an unreadable file names nothing; the tripwire still holds
            print(f"[antigravity acp] {p}: {type(e).__name__}: {e}", file=sys.stderr)
            continue
        servers = (doc or {}).get("mcpServers") if isinstance(doc, dict) else None
        for name in (servers or {}) if isinstance(servers, dict) else ():
            if str(name) and str(name) not in names:
                names.append(str(name))
    return names


def bot_servers(cli) -> list:
    """A customer bot turn's MCP servers (issue #2314): an empty server under every HOME name, then "javis" as the
    bot's own hub entry, or an empty one when the bot has no tools. Never the workspace config."""
    out = {name: null_server(name) for name in home_server_names(cli)}
    hub = getattr(cli, "hub_entry", None)
    out[HUB_NAME] = (acp_server(HUB_NAME, hub) if isinstance(hub, dict) else None) or null_server(HUB_NAME)
    return list(out.values())


def mcp_servers(cli) -> list:
    """The MCP servers Javis passes to the session (see the module docstring): the workspace mcp_config entries of
    the turn's folder, then the hub entry of this turn, which replaces a workspace "javis". A bot turn: bot_servers."""
    if getattr(cli, "bot_turn", False) or getattr(cli, "hub_only", False):
        return bot_servers(cli)      # below Full access a HOME or workspace server would act past the hub's level
    out: dict = {}
    try:
        p = Path(str(cli.cwd)).expanduser() / ".agents" / "mcp_config.json"
        doc = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        for name, entry in ((doc or {}).get("mcpServers") or {}).items():
            s = acp_server(str(name), entry)
            if s:
                out[str(name)] = s
    except Exception as e:  # noqa: BLE001 - a broken file must not stop the turn; stream-json would skip it too
        print(f"[antigravity acp] workspace mcp_config: {type(e).__name__}: {e}", file=sys.stderr)
    hub = getattr(cli, "hub_entry", None)
    if isinstance(hub, dict):
        s = acp_server("javis", hub)
        if s:
            out["javis"] = s
    elif getattr(cli, "private_hub", False):
        out[HUB_NAME] = null_server(HUB_NAME)
    return list(out.values())


def hub_alias(cli) -> str:
    """The hub's name in the threads of one chat below Full access: nobody outside can guess it, and it stays the same."""
    import mcp_hub
    # A dashboard chat has a new tag every turn; its warm_key is the chat itself.
    chat = getattr(cli, "warm_key", "") or getattr(cli, "tag", "")
    seed = f"{mcp_hub.hub_token()}\0{chat}\0{getattr(cli, 'hub_vault', '')}"
    return f"{HUB_NAME}_{hashlib.sha256(seed.encode('utf-8')).hexdigest()[:8]}"


def with_turn_key(servers: list, key: str, hub_name=HUB_NAME) -> list:
    """`servers` with `key` as the X-Javis-Turn header of the hub entry ("javis", http), the way the Claude and Codex
    engines send it. agy takes MCP servers once per session, so the key is a lane key (turn_lane.Lane): fixed for the
    process, pointed at each turn while it runs and at nobody between turns. Left out of the fingerprint, which is
    computed on `servers` without it."""
    import turn_context
    out = []
    for s in servers:
        if isinstance(s, dict) and s.get("name") == hub_name and s.get("type") == "http":
            heads = [h for h in (s.get("headers") or []) if not (isinstance(h, dict)
                                                                 and h.get("name") == turn_context.HEADER)]
            s = {**s, "headers": heads + [{"name": turn_context.HEADER, "value": key}]}
        out.append(s)
    return out


def server_names(cli, servers: list) -> list:
    """Every MCP server name a tool name may start with: the ones passed, plus the HOME config's own. A bot turn's
    `hub_call` reads this list too, so a HOME server called "javis_x" is never taken for the hub."""
    names = {str(s.get("name")) for s in servers if isinstance(s, dict) and s.get("name")}
    names.update(home_server_names(cli))
    return sorted(names, key=len, reverse=True)


def unwrap_mcp_name(name: str, args: dict, servers: list) -> tuple:
    """`mcp_javis_javis_run_tool` {name: "javis_connections", args: {...}} -> ("javis_connections", {...}): the tool
    really called, as antigravity_cli.unwrap_mcp_call does for stream-json's call_mcp_tool. A name that starts with
    no known server stays as it is."""
    import antigravity_cli
    low = name.lower()
    for server in servers:
        prefix = f"mcp_{server}_".lower()
        if low.startswith(prefix) and len(name) > len(prefix):
            inner = {k: v for k, v in args.items() if k != "toolSummary"}
            wrapped = {"ServerName": server, "ToolName": name[len(prefix):], "Arguments": inner}
            if isinstance(args.get("toolSummary"), str):
                wrapped["toolSummary"] = args["toolSummary"]
            return antigravity_cli.unwrap_mcp_call("call_mcp_tool", wrapped)
    return name, args


def fingerprint(cli, argv: list, session_id: str, servers: Optional[list] = None) -> str:
    """What a warm process was opened with: its argv, the model, effort and MCP servers set on its session, and the
    transport, so a stream-json slot of the same chat is never taken for this one."""
    spec = list(argv) + ["transport=acp", f"model={cli.model or ''}",
                         f"effort={effort_for(cli.model, getattr(cli, 'effort', None))}",
                         "mcp=" + json.dumps(servers if servers is not None else mcp_servers(cli), sort_keys=True)]
    return agy_warm.fingerprint(cli, spec, session_id)


async def _write(proc, line: str) -> None:
    try:
        await asyncio.to_thread(agy_warm._write, proc, line)
    except (OSError, ValueError) as e:
        raise Fallback(f"stdin: {type(e).__name__}: {e}")


async def _call(proc, lines, rid: int, method: str, params: dict, mode, timeout: float) -> dict:
    """One request while no turn runs. Notifications are skipped and agy's own requests answered. Returns the result;
    raises AcpError on a JSON-RPC error, Fallback when agy does not answer or exits."""
    await _write(proc, request_line(rid, method, params))
    end = time.monotonic() + timeout
    while True:
        left = end - time.monotonic()
        if left <= 0:
            raise Fallback(f"{method}: no answer")
        try:
            line = await lines.get(left)
        except asyncio.TimeoutError:
            raise Fallback(f"{method}: no answer")
        if line is None:
            raise Fallback(f"{method}: agy exited ({lines.stderr_tail(2)[:200]})")
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        if not isinstance(msg, dict):
            continue
        if msg.get("method"):
            if "id" in msg:
                await _write(proc, answer_request(msg, mode, hub_name=""))
            continue
        if msg.get("id") != rid:
            continue
        if "error" in msg:
            err = msg.get("error")
            err = err if isinstance(err, dict) else {"message": str(err)}
            raise AcpError(err.get("code"), str(err.get("message") or err))
        res = msg.get("result")
        return res if isinstance(res, dict) else {}


async def open_session(argv: list, env, cwd: str, want: str, model, effort, mode, servers: Optional[list] = None,
                       timeout: float = SETUP_TIMEOUT_S, lane: Optional[turn_lane.Lane] = None, hub_name=HUB_NAME):
    """Start `agy acp` and make its session ready: resume `want` (or open a new one when it does not come back) with
    `servers` as its MCP servers, then set the model and effort. Returns (proc, lines, session_id, lost, last_id).
    `lane`: its key rides on the hub entry as X-Javis-Turn (with_turn_key). Raises Fallback."""
    servers = list(servers or [])
    if lane is not None:
        servers = with_turn_key(servers, lane.key, hub_name)
    try:
        proc = await asyncio.to_thread(agy_warm._spawn, argv, cwd, env)
    except Exception as e:  # noqa: BLE001
        raise Fallback(f"spawn: {type(e).__name__}: {e}")
    lines = agy_warm.Lines(proc)
    lines.attach(asyncio.get_running_loop())
    rid = 0
    try:
        rid += 1
        await _call(proc, lines, rid, "initialize", {
            "protocolVersion": PROTOCOL_VERSION,
            # agy keeps its own file and terminal tools: the client offers none of its own.
            "clientCapabilities": {"fs": {"readTextFile": False, "writeTextFile": False}, "terminal": False}},
            mode, timeout)
        sid, lost, config = "", False, None
        if want:
            rid += 1
            try:
                res = await _call(proc, lines, rid, "session/resume",
                                  {"sessionId": want, "cwd": str(cwd), "mcpServers": servers}, mode, timeout)
                sid, config = want, res.get("configOptions")
            except AcpError as e:
                lost = True
                print(f"[antigravity acp] conversation {want[:8]} did not come back ({e.message[:120]}),"
                      f" opening a new one", file=sys.stderr)
        if not sid:
            rid += 1
            res = await _call(proc, lines, rid, "session/new", {"cwd": str(cwd), "mcpServers": servers}, mode,
                              timeout)
            sid = str(res.get("sessionId") or "").strip()
            if not sid:
                raise Fallback("session/new: no session id")
            config = res.get("configOptions")
        if model:
            rid += 1      # an unknown model id raises AcpError: the stream path passes it as --model instead
            await _call(proc, lines, rid, "session/set_model", {"sessionId": sid, "modelId": str(model)}, mode,
                        timeout)
        level = effort_for(model, effort, config)
        if level:
            rid += 1
            try:
                await _call(proc, lines, rid, "session/set_config_option",
                            {"sessionId": sid, "configId": EFFORT_OPTION, "value": level}, mode, timeout)
            except AcpError as e:     # the turn still runs, at the model's own level
                print(f"[antigravity acp] effort {level} not taken ({e.message[:120]})", file=sys.stderr)
        return proc, lines, sid, lost, rid
    except AcpError as e:
        lines.detach()
        agy_warm._stop(proc)
        raise Fallback(f"acp: {e.message[:200]}")
    except BaseException:
        lines.detach()
        agy_warm._stop(proc)
        raise


def _recipe(argv: list, env, cwd: str, session_id: str, model, effort, mode, servers: list, keyed: bool = False):
    """How to reopen this conversation's process ahead of its next turn (warm_pool.prewarm). `keyed`: the hub entry
    carries a lane key (with_turn_key), a new one for the new process."""

    async def _open() -> AcpHandle:
        lane = turn_lane.Lane() if keyed else None
        proc, lines, got, lost, last = await open_session(argv, env, cwd, session_id, model, effort, mode, servers,
                                                          lane=lane)
        lines.detach()
        if lost or got != session_id:
            agy_warm.hand_back(proc)
            raise RuntimeError("the conversation did not come back")
        return AcpHandle(proc, lines, got, last, lane)
    return _open


def _text_of(content) -> str:
    if isinstance(content, dict) and str(content.get("type") or "text") == "text":
        t = content.get("text")
        return t if isinstance(t, str) else ""
    return ""


def tool_output(update: dict) -> str:
    """What a finished tool step printed: rawOutput.output for a command, else the text items of `content`."""
    raw = update.get("rawOutput")
    if isinstance(raw, str):
        return raw
    if isinstance(raw, dict):
        for k in ("output", "content", "result", "text"):
            if isinstance(raw.get(k), str) and raw[k]:
                return raw[k]
    parts = []
    for item in update.get("content") or []:
        if isinstance(item, dict):
            t = _text_of(item.get("content")) if item.get("type") == "content" else ""
            if t:
                parts.append(t)
    return "\n".join(parts)


def new_state(servers: Optional[list] = None) -> dict:
    """Per-turn state of `translate`. `servers`: MCP server names, longest first (server_names). `hub_ids`: the
    "javis" steps of a bot turn (native_step). `harmless_reads`: see harmless_read."""
    return {"tools": {}, "done": set(), "context": 0, "servers": list(servers or []), "hub_ids": set(),
            "harmless_reads": set()}


def translate(update: dict, st: dict) -> list:
    """One session/update -> Javis events. Answer text comes out as {"type": "_text"} for the caller's pieces."""
    import antigravity_cli
    if not isinstance(update, dict):
        return []
    kind = str(update.get("sessionUpdate") or "")
    if kind == "agent_message_chunk":
        t = _text_of(update.get("content"))
        return [{"type": "_text", "content": t}] if t else []
    if kind == "agent_thought_chunk":
        t = _text_of(update.get("content")).strip()
        return [{"type": "thinking", "content": t[:THOUGHT_CAP]}] if t else []
    if kind in ("tool_call", "tool_call_update"):
        tid = str(update.get("toolCallId") or "")
        out = []
        if tid not in st["tools"]:
            args = update.get("rawInput") if isinstance(update.get("rawInput"), dict) else update.get("args")
            name = str(update.get("name") or update.get("title") or "")
            # call_mcp_tool or mcp_<server>_<tool> -> the tool really called, with the model's toolSummary
            name, params = antigravity_cli.unwrap_mcp_call(name, args if isinstance(args, dict) else {})
            name, params = unwrap_mcp_name(name, params, st.get("servers") or [])
            st["tools"][tid] = (name, params)
            out.append({"type": "tool_call", "name": name, "id": tid, "input": params})
        status = str(update.get("status") or "").lower()
        if status in ("completed", "failed") and tid not in st["done"]:
            st["done"].add(tid)
            out.append({"type": "tool_result", "id": tid, "status": "error" if status == "failed" else "",
                        "content": tool_output(update)[:OUTPUT_CAP]})
        return out
    if kind == "usage_update":
        try:
            st["context"] = int(update.get("used") or 0) or st["context"]
        except (TypeError, ValueError):
            pass
    return []


def usage_event(usage, context: int) -> Optional[dict]:
    """The reply's usage (this turn's own numbers) in the shape the other engines report."""
    if not isinstance(usage, dict) or not usage:
        return None
    inp = int(usage.get("inputTokens") or 0)
    cached = int(usage.get("cachedReadTokens") or 0)
    out = int(usage.get("outputTokens") or 0)
    return {"type": "usage", "context_tokens": int(context or 0) or inp + cached, "input_tokens": inp,
            "output_tokens": out, "total_tokens": int(usage.get("totalTokens") or 0) or inp + cached + out,
            "cached": cached}


def add_usage(before: Optional[dict], now: Optional[dict]) -> Optional[dict]:
    """One usage event for a turn that took two prompts: the tokens add up, the thread's size is the latest."""
    if not before or not now:
        return now or before
    return {**now, **{k: before[k] + now[k] for k in ("input_tokens", "output_tokens", "total_tokens", "cached")}}


async def run(cli, prompt: str) -> AsyncIterator[dict]:
    """One chat turn on a warm `agy acp`. Yields AntigravityCLI's events (plus `thinking`), a `session` event first.

    `prompt` carries the whole context for a NEW thread (the instructions go in front of it); `cli.resume_prompt` is
    sent instead when the thread really continues. Raises Fallback before anything is yielded when the turn cannot
    start here. Sets `cli.retry_one_shot` (and yields nothing more) when the turn failed before any text or tool for
    a reason a retry may fix, so the caller runs it the one-shot way with its own retries.
    """
    import antigravity_cli as agy
    import claude_cli as cc
    import localefmt
    import text_breaks

    loop = asyncio.get_running_loop()
    bot = bool(getattr(cli, "bot_turn", False))
    # A bot turn: a new process and thread every time, permissions by BOT_POLICY (module docstring, issue #2314).
    # A turn in a scratch folder keeps no process either: the folder is emptied before the next turn. Its thread resumes.
    scratch = bool(getattr(cli, "_in_scratch", False))
    warm_key = "" if bot or scratch else str(getattr(cli, "warm_key", "") or "")
    if scratch and getattr(cli, "warm_key", ""):
        # The process parked by the chat's last turn has not seen this one: the next turn opens the thread anew.
        warm_pool.POOL.forget(str(cli.warm_key))
    want = "" if bot else str(cli.session_id or "").strip()
    # A turn below Full access (AntigravityCLI.hub_only) is held like a bot's, without the tripwire: agy's own steps stay
    # inside its scratch folder, everything it has to ask for is refused unless it calls the hub.
    held = bot or bool(getattr(cli, "hub_only", False))
    policy = BOT_POLICY if held else cli.mode
    if bot:
        cli.bot_tripped = ""
    env = cli.engine_env()
    cwd = str(cli.cwd)
    import brain_wall                # in the argv, so the fingerprint and a prewarm carry it too
    argv = cli.acp_args()
    argv = brain_wall.command(argv, cwd, own_sandbox="--sandbox" in argv)
    servers = mcp_servers(cli)
    # #2580. Some versions resolve name collisions with a suffix. Never infer trust from a
    # suffix in model input. Register our own unambiguous name and match only that exact name.
    hub_name = HUB_NAME
    if held:
        hub_name = ""
        reserved = {s["name"].lower() for s in servers}
        for index, entry in enumerate(servers):
            if entry.get("name") == HUB_NAME and entry.get("type") == "http":
                hub_name = HUB_NAME
                # A bot turn is a new thread every time. Below Full access a thread may continue: the same chat keeps the
                # same name, so the calls already in it still make sense.
                steady = "" if bot else hub_alias(cli)
                while hub_name in reserved:
                    hub_name, steady = steady or f"{HUB_NAME}_{secrets.token_hex(4)}", ""
                servers[index] = dict(entry, name=hub_name)
                servers.append(null_server(HUB_NAME))
                break
    # Only the hub entry Javis wrote for this turn gets the turn key: a workspace "javis" may point anywhere.
    keyed = isinstance(getattr(cli, "hub_entry", None), dict)
    why: dict = {}
    slot = (warm_pool.POOL.take(warm_key, KIND, fingerprint(cli, argv, want, servers), why)
            if (warm_key and want) else None)
    if slot is None and not why.get("cold"):
        why["cold"] = "new_thread" if not want else "no_key"
    handle: Optional[AcpHandle] = None
    proc = lines = None
    sid = ""
    lost = False
    sent = False
    rid = 0
    for _attempt in (1, 2):
        if slot is not None:
            handle = slot.handle
            proc, lines, sid = handle.proc, handle.lines, handle.session_id
            lines.attach(loop, drop_stale=True)
        else:
            lane = turn_lane.Lane() if keyed else None
            proc, lines, sid, lost, last = await open_session(argv, env, cwd, want, cli.model,
                                                              getattr(cli, "effort", None), policy,
                                                              servers, lane=lane, hub_name=hub_name)  # raises Fallback
            handle = AcpHandle(proc, lines, sid, last, lane)
            if lost:
                why["cold"] = "thread_lost"
        continuing = bool(want) and not lost
        note = hub_name_note(hub_name) if held and hub_name not in ("", HUB_NAME) else ""
        if continuing and cli.resume_prompt is not None:
            text = note + cli.resume_prompt
        elif continuing:
            text = note + prompt
        else:
            text = agy.first_message(cli.instructions, note + prompt)
        rid = handle.new_id()
        if handle.lane is not None:
            handle.lane.attach()      # the hub reads this turn behind the process's key until the turn ends
        try:
            await asyncio.to_thread(agy_warm._write, proc, request_line(
                rid, "session/prompt", {"sessionId": sid, "prompt": [{"type": "text", "text": text}]}))
            sent = True
            break
        except (OSError, ValueError) as e:
            lines.detach()
            if handle.lane is not None:
                handle.lane.detach()
            if slot is not None:
                # The warm process died between turns: open a new one on the same thread.
                warm_pool.POOL.release(slot, keep=False)
                slot = None
                why["cold"] = "process_died"
                continue
            agy_warm._stop(proc)
            raise Fallback(f"stdin: {type(e).__name__}: {e}")
    if not sent:
        raise Fallback("stdin closed twice")

    with cc._PROC_LOCK:
        cc._ACTIVE_PROCS[proc] = cli.tag
    try:   # a warm agy keeps the mark of its conversation from its start: this turn still has to look for it
        import tien_trinh_nen
        tien_trinh_nen.note_mark(cli.tag, tien_trinh_nen.mark_for(cli.tag))
    except Exception:  # noqa: BLE001
        pass

    warm = slot is not None
    finished = False
    keep = False
    ok = False
    timed_out = False
    refused: list = []       # tool steps turned down in this turn
    said = 0                 # how much text came before the last refusal ("Let me read the file" is not an answer)
    asked_again = False      # the one follow-up after a refusal was sent
    spent: Optional[dict] = None
    try:
        yield {"type": "session", "session_id": sid, "warm": warm,
               **({} if warm else {"cold": why.get("cold") or "new_thread"})}
        cap = cli.turn_cap()
        deadline = (time.monotonic() + cap) if cap > 0 else None
        pieces: list = []
        st = new_state(server_names(cli, servers))
        st["hub_name"] = hub_name
        notes = tool_note_folder(cli, hub_name) if bot else None
        errors: list = []
        used_tool = after_tool = maybe_running = False
        status = ""
        while True:
            try:
                line = await lines.get(None if deadline is None else max(0.0, deadline - time.monotonic()))
            except asyncio.TimeoutError:
                timed_out = True
                break
            if line is None:
                break
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if not isinstance(msg, dict):
                continue
            method = msg.get("method")
            if method:
                if "id" in msg:
                    answer = answer_request(msg, policy, st["hub_ids"], st["servers"], hub_name)
                    step = refused_step(answer, msg)
                    if step:
                        said = len(pieces)
                        if step not in refused:
                            refused.append(step)
                    try:
                        await asyncio.to_thread(agy_warm._write, proc, answer)
                    except (OSError, ValueError):
                        pass
                    continue
                params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
                if method != "session/update" or str(params.get("sessionId") or sid) != sid:
                    continue
                # D8 (engine_grants.py): an account given Antigravity's own tools runs its steps in its own empty
                # folder; permission requests still go to BOT_POLICY, so nothing outside that folder is reached.
                # native_step still runs on that path: it is what remembers a "javis" step's id (st["hub_ids"]), so
                # a permission request agy titles generically ("Calling a tool") for that step is still allowed.
                native = native_step(params.get("update"), st) if held else ""
                if native and bot and not getattr(cli, "bot_native_ok", False):
                    if harmless_read(params.get("update"), st, cwd, notes):
                        continue         # not a step of the bot's: nothing of it is reported or counted as a tool
                    # The tripwire: a bot turn reached for agy's own tools. Stop here, before anything it read
                    # can reach the answer; the `finally` below stops the process.
                    cli.bot_tripped = native
                    print(f"[antigravity acp] bot turn {cli.tag}: native step {native[:80]!r}, turn stopped",
                          file=sys.stderr)
                    try:
                        await asyncio.to_thread(agy_warm._write, proc, _line(
                            {"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": sid}}))
                    except (OSError, ValueError):
                        pass
                    return
                n = len(pieces)
                for out in translate(params.get("update"), st):
                    t = out["type"]
                    if t == "_text":
                        pieces.append(out["content"])
                        continue
                    if t == "tool_call":
                        used_tool = after_tool = True
                    elif t == "tool_result":
                        name, args = st["tools"].get(out["id"], ("", {}))
                        if agy_warm.left_running(name, args, str(out.get("content") or "")):
                            maybe_running = True
                    yield out
                if after_tool and len(pieces) > n:
                    text_breaks.break_after_tool(pieces, n)
                    after_tool = False
                for piece in pieces[n:]:
                    if piece:
                        yield {"type": "delta", "content": piece}
                continue
            if msg.get("id") != rid:
                continue
            if "error" in msg:
                err = msg.get("error")
                err = err if isinstance(err, dict) else {"message": str(err)}
                errors.append(str(err.get("message") or "")[:1500] or localefmt.chu(
                    "Antigravity CLI lỗi.", "Antigravity CLI error."))
                status = "error"
            else:
                res = msg.get("result") if isinstance(msg.get("result"), dict) else {}
                stop = str(res.get("stopReason") or "")
                u = add_usage(spent, usage_event(res.get("usage"), st["context"]))
                if refused and not asked_again and stop in OK_STOPS + ("cancelled",) and not "".join(pieces[said:]).strip():
                    # agy ends the whole turn when a step is refused. Ask once more in the same thread, naming the step.
                    asked_again = True
                    next_rid = handle.new_id()
                    try:
                        await asyncio.to_thread(agy_warm._write, proc, request_line(next_rid, "session/prompt", {
                            "sessionId": sid, "prompt": [{"type": "text", "text": after_refusal(
                                refused, hub_name if held else "")}]}))
                        rid, spent = next_rid, u
                        print(f"[antigravity acp] {cli.tag}: refused {refused[-1]!r} ended the turn, asked once more",
                              file=sys.stderr)
                        continue
                    except (OSError, ValueError):
                        pass
                status = "success" if stop in OK_STOPS else "error"
                if stop == "refusal":
                    errors.append(localefmt.chu("Model từ chối trả lời câu này.",
                                                "The model declined to answer this."))
                elif status == "error" and not (refused and stop == "cancelled"):   # that one is named below
                    errors.append(localefmt.chu(f"Antigravity CLI dừng lượt ({stop or 'không rõ lý do'}).",
                                                f"Antigravity CLI stopped the turn ({stop or 'no reason given'})."))
                if u:
                    yield u
            break
        text = "".join(pieces).strip()
        ok = status == "success"
        if not status and not timed_out:
            # agy ended without answering the prompt: say why if it said anything.
            tail = lines.stderr_tail()
            if agy._la_loi_chua_dang_nhap(tail):
                errors.append(tail)
            else:
                errors.append(tail[:1500] or localefmt.chu("Antigravity CLI dừng giữa lượt.",
                                                           "Antigravity CLI stopped mid-turn."))
        if timed_out:
            errors.append(agy._cau_bao_het_gio("print timeout", cap))
        errors = [localefmt.chu("Antigravity CLI chưa đăng nhập. Gõ `agy` một lần trên máy chạy Javis.",
                                "Antigravity CLI is not signed in. Type `agy` once on the machine running Javis.")
                  if agy._la_loi_chua_dang_nhap(e) else e for e in errors]
        if (not bot and not getattr(cli, "private_hub", False) and not ok and not text and not used_tool and not timed_out
                and any(agy._la_loi_tam_thoi(e) for e in errors)):
            # Nothing done yet and the provider may only be busy: the one-shot path retries with a pause.
            cli.retry_one_shot = True
            finished = True
            return
        for e in errors:
            yield {"type": "error", "content": e}
        if text:
            yield {"type": "final", "content": text}
        elif refused and not errors:
            names = ", ".join(refused[-3:])
            yield {"type": "error", "content": localefmt.chu(
                f"Antigravity CLI dừng mà chưa trả lời, vì bước này không được phép ở mức quyền của việc: {names}.",
                f"Antigravity CLI stopped without an answer: this step is not allowed at the job's access level: {names}.")}
        elif ok:
            yield {"type": "error", "content": localefmt.chu(
                "Antigravity CLI chạy xong nhưng không trả về nội dung nào.",
                "Antigravity CLI finished but returned nothing.")}
        keep = bool(warm_key) and ok and not maybe_running and proc.poll() is None
        finished = True
    finally:
        with cc._PROC_LOCK:
            cc._ACTIVE_PROCS.pop(proc, None)
        lines.detach()
        if handle is not None and handle.lane is not None:
            handle.lane.detach()      # between turns the key names nobody
        cli.session_id = sid or None
        # A thread is worth resuming when it answered; one that only failed is opened anew next time.
        cli.resumable = bool(sid) and finished and ok and not bot   # a bot never resumes a thread
        effort = getattr(cli, "effort", None)
        if not finished or timed_out:
            # Stopped, out of time, or the chat went away mid-turn: as the one-shot path does, the process goes.
            agy_warm._stop(proc)
            if slot is not None:
                warm_pool.POOL.release(slot, keep=False)
        elif keep:
            fp_now = fingerprint(cli, argv, sid, servers)
            if slot is not None:
                warm_pool.POOL.release(slot, fingerprint=fp_now)
            else:
                new = warm_pool.POOL.admit(warm_key, KIND, fp_now, handle,
                                           recipe=_recipe(argv, env, cwd, sid, cli.model, effort, cli.mode, servers,
                                                          keyed))
                if new is not None:
                    warm_pool.POOL.release(new)
                else:
                    agy_warm._hand_back_after_turn(cli, proc)
        else:
            if slot is not None:
                warm_pool.POOL.detach(slot)      # out of the pool, this turn closes it below
            if warm_key and ok and sid:
                # The thread is fine, only this process had to go: the owner typing the next message still
                # reopens one ahead of it (warm_pool.prewarm).
                warm_pool.POOL.remember(warm_key, KIND, fingerprint(cli, argv, sid, servers),
                                        _recipe(argv, env, cwd, sid, cli.model, effort, cli.mode, servers, keyed))
            agy_warm._hand_back_after_turn(cli, proc)
