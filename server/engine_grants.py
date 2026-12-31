"""Grok Build's and Antigravity's own tools for an account that is not the owner (2026-12-17, D8).

Every engine answers a signed-in account (D3). Two CLI engines have tools of their own that Javis cannot fence the way
it fences the hub's, so without a grant they run held: Grok Build with no tools at all, Antigravity tripped at the
first step of its own (main._grok_member_stream, main._antigravity_bot_stream). The owner can give one person more,
through the permission provider (`access.engine_allowed`, question kind "engine"):

- Grok Build: its own file read tools, and the account's hub tools through a server keyed to that turn alone
  (GROK_HUB_SERVER, a name of its own so it never shares a name with a server of the owner's Grok config).
  It runs at the read-only level (no write, no shell: `grok_cli.permission_cho_mode("suggest")`) with its own web tools
  refused as well (GROK_WEB_DENY), and a tripwire ends the turn at any step that is neither a read tool Javis knows nor
  one of the account's hub tools (`grok_step_ok`). Grok's read tools reach every file the server can read, so WARNINGS
  says so plainly.
- Antigravity: its own steps inside an empty folder of the account's own, as measured in D9 (agy 1.5.32): inside that
  folder agy reads and writes without asking; anything outside it, and every command, needs a permission Javis always
  refuses (agy_acp.BOT_POLICY), and TMPDIR sits inside the folder (antigravity_cli.bot_temp_env).

The grant is asked at the start of each turn and again while it runs: each time the engine reports something, at most
every RECHECK_SECONDS (`Recheck`). Taken back, the turn stops and its text is dropped. A change of answer seen here is
written to the security log once (`seen`), so a grant leaves a trace even when the provider records nothing of its own.

Grok Build was not measured on a real CLI here (D8): the tool names come from its `available_commands` line. A step
with a name not listed ends the turn and names the step in the server log, so a new name shows up instead of running.

Grok's read tools also reach Javis's own keys (2026-12-17 review): the install's hub token in STATE_DIR is the owner's
full rights through POST /hub/mcp. So the arguments of every step are read too (`grok_args_refusal`): a read step that
names the state folder, a folder above it, a secret file (`secret_guard`) or a key folder of the machine ends the turn,
and so does a read step whose arguments cannot be seen (fail closed). Any step whose arguments carry the hub token
itself ends it as well. This is a tripwire like the rest: Grok may already have run the step when its event arrives,
which is why the held text is also scrubbed before it is released (main._grok_member_granted_stream) and the hub
refuses a call of an account's turn that carries the hub token (mcp_hub.handle_http).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import threading
import time
from pathlib import Path

import grok_cli

GROK = "grok-cli"
ANTIGRAVITY = "antigravity-cli"
ENGINES = (GROK, ANTIGRAVITY)

# How often a running turn asks again whether its account still has the engine's own tools.
RECHECK_SECONDS = 5.0

# Grok Build's own tools that only read files (its `available_commands` line, plus the Claude-style names Grok also
# accepts in --deny rules). Anything else of its own (run_terminal_command, write, search_replace, image_gen, and the
# web tools) ends the turn.
GROK_READ_TOOLS = frozenset({"read_file", "list_dir", "grep", "glob", "read", "ls"})

# Grok's own web tools are refused too (`--deny`, on top of the read-only level): they would fetch any address the
# server can reach, the local network and the cloud metadata address included, and a page they bring back could steer
# the turn. The account has the hub's web tools instead (javis_web_fetch, javis_web_search), which guard against that.
# Not measured: whether Grok's --deny matches its web tools under these names. If not, the tripwire still ends the turn
# at the step and drops its text, but the request itself has gone out by then.
GROK_WEB_DENY = grok_cli.WEB_DENY

# The name of the account's hub server in a granted Grok turn. Not "javis": the owner's own Grok config may hold a
# "javis" (Javis's own endpoint, with the owner's rights), and whether the folder's server of the same name replaces it
# is not measured. With a name of its own, a step of the owner's "javis" never passes as the account's.
GROK_HUB_SERVER = "javis_member"

# The prefixes an MCP tool name may carry in a Grok event, that server only.
_HUB_PREFIXES = tuple(f"{a}{GROK_HUB_SERVER}{b}" for a, b in (("mcp__", "__"), ("", "__"), ("", "/"), ("", "."),
                                                                ("", ":")))

# Shown to the owner next to a person before and after the grant (Javis Team's member screen reads it from here).
# label: the short line on the member's row; text: the warning before the switch is turned on.
WARNINGS = {
    GROK: {
        "label": ("Đọc được toàn máy, kể cả khoá của Javis", "Can read the whole machine, Javis's keys included"),
        "text": (
            "Grok Build đọc được mọi file trên máy chạy Javis bằng công cụ riêng của nó, kể cả Brain chính, Sub Brain"
            " của mọi người, khoá API và khoá của chính Javis. Javis chặn những đường đọc khoá mà nó nhận ra, nhưng "
            "không chắc chặn hết. Người cầm được khoá đó có thể ra lệnh cho Javis với toàn quyền của chủ máy. Vì vậy "
            "chỉ cấp cho người bạn tin như tin chính mình. Ghi file và tìm web vẫn đi qua công cụ của Javis, theo "
            "đúng quyền của người này.",
            "Grok Build can read every file on the machine running Javis with its own tools, the main brain, "
            "everyone's Sub Brain, API keys and Javis's own keys included. Javis blocks the reads of those keys it "
            "can spot, but it cannot promise to catch them all. Whoever holds such a key can command Javis with the "
            "owner's full rights. So give this only to someone you trust as much as yourself. Writing files and "
            "searching the web still go through Javis's tools, with this person's own rights."),
    },
    ANTIGRAVITY: {
        "label": ("Dùng công cụ riêng trong thư mục nháp", "Own tools in a scratch folder"),
        "text": (
            "Antigravity dùng được công cụ riêng của nó (tìm trên web, đọc và ghi file) trong một thư mục nháp trống "
            "của riêng người này. Mỗi lần nó muốn ra ngoài thư mục đó hay chạy lệnh trên máy, agy phải xin phép và "
            "Javis luôn từ chối. Công cụ web của nó chạy từ máy chủ Javis, nên có thể mở được địa chỉ trong mạng nội "
            "bộ của máy đó. Đã đo trên agy 1.5.32 ngày 16/12/2026; bản agy mới có thể khác. Google không hỗ trợ "
            "việc bọc agy trong ứng dụng khác, nên tài khoản Google đang đăng nhập có thể bị khoá.",
            "Antigravity can use its own tools (web search, reading and writing files) in an empty scratch folder of "
            "this person's own. Whenever it tries to reach outside that folder or run a command on the machine, agy "
            "has to ask and Javis always refuses. Its web tools run from the Javis server, so they may open addresses "
            "on that machine's local network. Measured on agy 1.5.32 on 2026-12-16; a newer agy may differ. Google "
            "does not support wrapping agy in another app, so the signed-in Google account may be locked."),
    },
}

_SEEN_NAME = ".engine_grants_seen.json"
_lock = threading.Lock()


def warning(engine, lang=None) -> dict:
    """{"label", "text"} for `engine` in language `lang` (default: the language of the screen being shown), another
    language falling back as every on-screen text does (`lang_registry.chon_ban_dich`); {} for an engine without a
    grant."""
    import lang_registry
    import localefmt
    w = WARNINGS.get(str(engine or ""))
    if not w:
        return {}
    code = str(lang or localefmt.ngon_ngu_giao_dien() or "")
    return {k: lang_registry.chon_ban_dich(code, {"vi": w[k][0], "en": w[k][1]}) for k in ("label", "text")}


def _seen_path() -> Path:
    import config
    return Path(config.STATE_DIR) / _SEEN_NAME


def _key(user_id, engine) -> str:
    return hashlib.sha1(f"{user_id}\0{engine}".encode("utf-8")).hexdigest()[:16]


def seen(user_id, engine, granted: bool, *, source: str = "turn") -> None:
    """Write `engine_granted` / `engine_revoked` to the security log when this answer differs from the last one seen
    for this person and engine. The first answer seen counts as a change only when it is a yes. Never raises."""
    try:
        import security_log
        key, now = _key(user_id, engine), bool(granted)
        with _lock:
            p = _seen_path()
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                if not isinstance(data, dict):
                    data = {}
            except (OSError, ValueError):
                data = {}
            before = data.get(key)
            if before is now or (before is None and not now):
                if before is None:
                    data[key] = now
                    _write(p, data)
                return
            data[key] = now
            _write(p, data)
        security_log.record("engine_granted" if now else "engine_revoked", user=str(user_id), detail=str(engine),
                            source=source)
    except Exception as e:  # noqa: BLE001 - a record must never break the turn it describes
        print(f"[engine grants] {type(e).__name__}: {e}", file=sys.stderr)


def forget(user_id) -> None:
    """An account was removed (accounts.remove): drop what was last seen of its grants, so a later account with the
    same id starts from nothing and its first grant is logged as one. Never raises."""
    try:
        with _lock:
            p = _seen_path()
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return
            if not isinstance(data, dict):
                return
            gone = [_key(user_id, e) for e in ENGINES if _key(user_id, e) in data]
            for k in gone:
                data.pop(k, None)
            if gone:
                _write(p, data)
    except Exception as e:  # noqa: BLE001
        print(f"[engine grants] forget: {type(e).__name__}: {e}", file=sys.stderr)


def _write(p: Path, data: dict) -> None:
    from private_files import write_private_text
    p.parent.mkdir(parents=True, exist_ok=True)
    write_private_text(p, json.dumps(data, sort_keys=True))


def granted(user_id, engine) -> bool:
    """May this account's turn use `engine`'s own tools now. The owner is never asked about here: this is only for
    accounts that are not the owner. Records a change of answer (`seen`)."""
    import access
    import identity
    engine = str(engine or "")
    if engine not in ENGINES or not user_id:
        return False
    yes = access.engine_allowed(user_id, engine)
    if not identity.viewer_of(user_id):     # a view answers for its viewer too (account_view.py): no news of the person
        seen(user_id, engine, yes)
    return yes


class Recheck:
    """Asks again, at most every RECHECK_SECONDS, whether a running turn still has the engine's own tools."""

    def __init__(self, user_id, engine, every: float = RECHECK_SECONDS, clock=time.monotonic):
        self.user_id, self.engine, self.every, self.clock = user_id, engine, every, clock
        self.last = clock()

    def due(self) -> bool:
        """Whether `still_granted` would ask now (cheap: callers on the event loop go to a thread only then)."""
        return self.clock() - self.last >= self.every

    def still_granted(self) -> bool:
        if not self.due():
            return True
        self.last = self.clock()
        return granted(self.user_id, self.engine)


def _norm(server) -> str:
    """A server name as Grok might match it: case and separators ignored."""
    return "".join(c if c.isalnum() else "_" for c in str(server or "").lower())


def hub_name(name) -> tuple:
    """(tool, prefixed): the hub tool a Grok step names, without GROK_HUB_SERVER's prefix, and whether it carried
    that prefix. A bare name is returned as it is: it may be the hub's tool or another server's of the same name."""
    n = str(name or "").strip()
    low = n.lower()
    for pre in _HUB_PREFIXES:
        if low.startswith(pre):
            return n[len(pre):], True
    return n, False


def grok_step_ok(name, hub_tools, home_servers=()) -> bool:
    """A Grok step a granted account's turn may take: one of Grok's read tools, or one of this account's hub tools.

    A hub tool named under GROK_HUB_SERVER's prefix passes, unless the owner's Grok config has a server of that very
    name, case and separators ignored, or could not be read (`home_servers` None): then no hub step passes. A hub tool
    named without that prefix is taken as the hub's only while the owner's own Grok config has no MCP server. Otherwise
    a bare name could be the same name on one of the owner's servers, which Grok may load for this turn as well and
    which would answer the account past the hub's rights; that step ends the turn instead. A javis_ name is no
    exception: the owner may have added Javis's own MCP endpoint, with the owner's rights, to that config under another
    name. Not measured: how Grok names an MCP step."""
    n = str(name or "").strip()
    if not n:
        return False
    if n.lower() in GROK_READ_TOOLS:
        return True
    tool, prefixed = hub_name(n)
    if tool not in set(hub_tools or ()):
        return False
    if home_servers is None:        # the owner's Grok config could not be read: its servers are unknown
        return False
    home = tuple(home_servers)
    if _norm(GROK_HUB_SERVER) in {_norm(h) for h in home}:
        return False
    return prefixed or not home


# Folders of the machine that hold keys, under the home folder of the user the server runs as. A read step inside one,
# or above one (a search from there reaches it), ends a granted Grok turn. GROK_HOME and the state folder are added
# at call time.
_KEY_HOME_DIRS = (".grok", ".codex", ".claude", ".ssh", ".gnupg", ".aws", ".azure", ".config", ".gemini",
                  ".antigravity", ".antigravitycli", ".docker", ".kube", ".javis-sync", ".local/share/keyrings",
                  ".netrc", ".git-credentials", ".pgpass")
# Names of key files wherever they sit: .env files, SSH keys, certificates and key stores, cloud credential files.
_KEY_NAME_RE = re.compile(r"(^|/)(\.env(\.[^/]*)?|id_(rsa|dsa|ecdsa|ed25519)[^/]*|[^/]*\.(pem|key|p12|pfx|jks|keystore)"
                          r"|credentials(\.(json|csv|ini|toml|ya?ml))?|\.netrc|\.pgpass|\.git-credentials)$", re.IGNORECASE)
# The first part of a path that is a pattern rather than a name: the folder before it is what a search walks.
_GLOB_CHARS = set("*?[{")


def _strings(value, out: list, depth: int = 0) -> list:
    """Every string inside a step's arguments (dict values, list items), at most a few levels deep."""
    if depth > 6 or len(out) > 200:
        return out
    if isinstance(value, str):
        out.append(value)
    elif isinstance(value, dict):
        for v in value.values():
            _strings(v, out, depth + 1)
    elif isinstance(value, (list, tuple)):
        for v in value:
            _strings(v, out, depth + 1)
    return out


def _step_args(raw) -> tuple:
    """(strings, seen): the strings of a step's arguments as an engine event carries them (a dict, or a JSON text),
    and whether any argument was there at all."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return ([raw] if raw.strip() else []), bool(raw.strip())
    strings = _strings(raw, [])
    return strings, bool(strings)


def _resolved(text, cwd) -> "Path | None":
    """The folder or file a path argument points at, resolved against the turn's folder; for a pattern, the folder
    before its first pattern part. None when it is not a path at all."""
    t = str(text or "").strip().strip("\"'`").replace("\\", "/")
    for pre in ("//?/", "//./"):           # Windows long-path and device prefixes name the same file
        if t.startswith(pre):
            t = t[len(pre):]
    if not t:
        return None
    try:
        t = os.path.expanduser(t)
        parts = Path(t).parts
        cut = next((i for i, x in enumerate(parts) if _GLOB_CHARS & set(x)), len(parts))
        base = Path(*parts[:cut]) if cut else Path(".")
        if not base.is_absolute():
            base = Path(cwd or ".") / base
        return base.resolve()
    except (OSError, ValueError, RuntimeError):
        return None


def _fold(p: Path) -> str:
    """A path as the file system compares it: case folded where names are not case sensitive (Windows, macOS)."""
    s = p.as_posix()
    return s.casefold() if sys.platform in ("win32", "darwin") else s


def _inside(p: Path, root: Path) -> bool:
    a, b = _fold(p), _fold(root).rstrip("/")
    return a == b or a.startswith(b + "/")


def _key_roots() -> list:
    """The resolved folders a granted Grok turn may not read in or above: the state folder (secret_guard's list),
    GROK_HOME, the key folders of the home folder, and /proc (every process's environment)."""
    import secret_guard
    roots = [Path(d) for d in secret_guard._state_dirs()]
    try:
        home = Path.home()
        roots += [home / d for d in _KEY_HOME_DIRS]
    except (OSError, RuntimeError, KeyError):
        pass
    env = (os.environ.get("GROK_HOME") or "").strip()
    if env:
        roots.append(Path(env).expanduser())
    roots.append(Path("/proc"))
    out = []
    for r in roots:
        try:
            out.append(r.resolve())
        except (OSError, RuntimeError):
            continue
    return out


def grok_args_refusal(name, args, cwd, secrets=()) -> str:
    """Why a step of a granted Grok turn must end the turn by its arguments, "" when it may run.

    - Any step: an argument that carries one of `secrets` (the install's hub token, the turn's key).
    - A read step (GROK_READ_TOOLS): no argument seen at all (the event may simply not carry them: fail closed); an
      argument that names a secret file (`secret_guard.check_text`) or a key file (`_KEY_NAME_RE`); a path in or above
      the state folder or a key folder of the machine (`_key_roots`), except the turn's own folder `cwd`, which sits
      inside the state folder, and not its `.grok` (the turn's key). Paths are resolved against `cwd` with links
      followed, and a pattern is judged by the folder before its first pattern part.
    Every string of a read step is judged as a path, a search pattern too: a pattern rarely looks like a path above
    the state folder, and when it does the turn ends rather than guess."""
    strings, seen = _step_args(args)
    for s in strings:
        for secret in secrets:
            if secret and len(str(secret)) >= 8 and str(secret) in s:
                return "an argument carries a key of Javis"
    if str(name or "").strip().lower() not in GROK_READ_TOOLS:
        return ""
    if not seen:
        return "a read step without visible arguments"
    import secret_guard
    roots = _key_roots()
    here = None
    try:
        here = Path(cwd).resolve() if cwd else None
    except (OSError, RuntimeError):
        here = None
    for s in strings:
        hit = secret_guard.check_text(s)
        if hit:
            return f"a read of {hit}"
        if _KEY_NAME_RE.search(str(s).strip().strip("\"'`").replace("\\", "/").rstrip("/")):
            return "a read of a key file"
        if "\x00" in s or ("\n" in s and "/" in s) or len(s) > 4096:
            return "a read step with an argument Javis cannot judge"
        p = _resolved(s, cwd)
        if p is None:
            continue
        if _KEY_NAME_RE.search(p.as_posix()):
            return "a read of a key file"
        own = here is not None and _inside(p, here) and not _inside(p, here / ".grok")
        for root in roots:
            if _inside(p, root) and not own:
                return "a read inside a folder that holds Javis's keys"
            if p != root and _inside(root, p):
                return "a read of a folder above one that holds Javis's keys"
    return ""
