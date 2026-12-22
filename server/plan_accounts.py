"""Several accounts on one subscription plan card: ChatGPT (Codex), Grok Build and Claude Code (0.353.0).

docs/dev/2026-10-model-routing-spec.md 2.2 and 6.3. Account 1 is the login the machine already has (`~/.codex`,
`~/.grok`, `~/.claude`): nothing about it moves, so a machine with one account behaves exactly as before. Every
EXTRA account gets its own config folder under `STATE_DIR/accounts/<id>/<kind>/`, and a run on that account points
the CLI at it (`CODEX_HOME`, `GROK_HOME`, `CLAUDE_CONFIG_DIR`). The CLI keeps and refreshes its own login there.

Rotation is sequential: the first account switched on, signed in and not resting runs; one out of quota rests
(model_routing.mark_rest) and the next takes over; a rested account comes back first once its reset time passes.
All accounts of a card are used before the next card in the usage order.
Chat turns, background work, team turns and workflow steps all pick the account this way (team turns and workflow
steps since 10/11/2026: before, they always ran on account 1, so a team kept answering "You've hit your weekly limit"
while the card's other account had quota). The ChatGPT model list asks the same account (`current`, 23/11/2026), so the
picker shows the models of the account that will answer.

What an extra account does NOT carry (stated plainly in the guide): the plan usage meters, image generation and
the HTTP-only ChatGPT paths (chat without tools, bots) still read account 1. ChatGPT Live calls DO rotate (06/11/2026):
each account gets its own Codex app-server (codex_realtime) and a call that runs out rests that account. A conversation that switches
account cannot resume the CLI thread of the other account, so that turn starts a fresh thread with the history
rebuilt (the existing resume fallback).
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
from pathlib import Path

import config as cfgmod
import model_routing
import plan_ban

MAIN = "main"
KIND = {"openai-oauth": "codex", "grok-cli": "grok", "anthropic-cli": "claude", "antigravity-cli": "agy"}
ENV = {"codex": "CODEX_HOME", "grok": "GROK_HOME", "claude": "CLAUDE_CONFIG_DIR", "agy": "HOME"}
# Antigravity (owner 05/11/2026: "a way to rotate Antigravity"). `agy` keeps ONE Google login per machine in the OS
# keyring, so an extra account cannot simply get a config folder. On Linux, `GEMINI_FORCE_FILE_STORAGE=true` makes it
# keep the token in a file under its HOME (~/.gemini/antigravity-cli/), which is what community multi-account tools for
# agy rely on; so an extra account runs `agy` with its own HOME and that variable. macOS and Windows still hold one
# keyring login per machine, so the card offers extra Google accounts only on Linux (VPS, Docker). NOT MEASURED on a real
# `agy` in this repo (no binary at build time): the owner checks it on a VPS before relying on it.
AGY_FILE_STORAGE = "GEMINI_FORCE_FILE_STORAGE"
_AGY_TOKEN_DIR = (".gemini", "antigravity-cli")
# Files copied from account 1's folder into an extra account's folder before each run, so the extra account sees
# the same settings and MCP servers (Codex `config.toml` and Javis's hub profile, Grok `config.toml`, Claude
# `settings.json`). Logins and history are never copied.
_SHARED = {"codex": ("*.toml",), "grok": ("config.toml",), "claude": ("settings.json",),
           # agy reads its MCP servers (Javis's hub) from HOME, so an extra account's HOME gets the same files.
           "agy": (".gemini/config/mcp_config.json", ".gemini/antigravity-cli/mcp_config.json")}
# Claude keeps user-scope MCP servers (added through Claude Code's own MCP, `--scope user`) in `.claude.json` NEXT TO the
# config folder, together with that login's account data. Only its `mcpServers` list is carried over (0.355.0).
_MARK = ".javis-signed-in"
# 2026-11-22 (owner): an extra Claude account signs in with a long-lived token from `claude setup-token`, like account 1
# (claude_auth.TOKEN), so its sign-in never runs out midway. The token lives in the account's own folder, encrypted, so
# it goes with the folder when the account is removed.
_CLAUDE_TOKEN = ".javis-claude-token.json"


def supported(provider: str) -> bool:
    return provider in KIND and available(provider)


def available(provider: str) -> bool:
    """Antigravity keeps a file login only on Linux (see AGY_FILE_STORAGE); every other plan card works everywhere."""
    if provider == "antigravity-cli":
        return sys.platform.startswith("linux")
    return provider in KIND


def _home_dir() -> Path:
    h = os.environ.get("USERPROFILE") if os.name == "nt" else os.environ.get("HOME")
    return Path(h) if h else Path.home()


def default_home(provider: str) -> Path:
    """Account 1's folder, where the CLI keeps the login the machine already has."""
    kind = KIND[provider]
    env = (os.environ.get(ENV[kind]) or "").strip()
    if env:
        return Path(env).expanduser()
    if kind == "agy":
        return _home_dir()
    return _home_dir() / (".codex" if kind == "codex" else ".grok" if kind == "grok" else ".claude")


def root() -> Path:
    return Path(cfgmod.STATE_DIR) / "accounts"


def home(provider: str, account_id: str, create: bool = True):
    """Config folder of an extra account; None for account 1 (the CLI's own default)."""
    if not supported(provider) or not account_id or account_id == MAIN:
        return None
    safe = "".join(c for c in str(account_id) if c.isalnum() or c in "_-")[:40]
    if not safe:
        return None
    p = root() / safe / KIND[provider]
    if create:
        try:
            p.mkdir(parents=True, exist_ok=True)
        except OSError:
            return None
        _owner_only(p)
    return p


def _owner_only(folder: Path) -> None:
    """Only the user running Javis may open an account's folder (2026-12-09): it holds that account's login (a Codex
    `auth.json`, a Google token file), and `mkdir` leaves it readable by every user of the machine. Also the folders
    above it, up to `root()`. A no-op on Windows, which has no such bits. Best effort."""
    if os.name == "nt":
        return
    top = root()
    for d in (folder, folder.parent, top):
        try:
            if d == top or top in d.parents:
                os.chmod(d, 0o700)
        except OSError:
            pass


def env_for(provider: str, folder) -> dict:
    """Variables that point the CLI at an account's folder. {} for account 1."""
    if not folder or not supported(provider):
        return {}
    if KIND[provider] == "agy":
        return {"HOME": str(folder), AGY_FILE_STORAGE: "true"}
    return {ENV[KIND[provider]]: str(folder)}


def prepare(provider: str, folder) -> None:
    """Copy account 1's shared settings into an extra account's folder when they are newer. Best effort."""
    if not folder or not supported(provider):
        return
    src = default_home(provider)
    for pat in _SHARED[KIND[provider]]:
        try:
            files = list(src.glob(pat))
        except OSError:
            continue
        for f in files:
            if not f.is_file() or f.name in ("auth.json", ".credentials.json"):
                continue
            # agy's files keep their place under HOME; the others sit at the top of the account's folder.
            dst = Path(folder) / (f.relative_to(src) if KIND[provider] == "agy" else f.name)
            try:
                dst.parent.mkdir(parents=True, exist_ok=True)
            except OSError:
                continue
            try:
                if not dst.exists() or f.stat().st_mtime > dst.stat().st_mtime:
                    shutil.copy2(f, dst)
            except OSError:
                pass
    if KIND[provider] == "claude":
        _share_claude_mcp(src, Path(folder))


def _share_claude_mcp(src_home: Path, folder: Path) -> None:
    """Copy account 1's user-scope MCP servers into an extra Claude account's `.claude.json`, keeping everything else
    that file holds for that account. Best effort."""
    src = (src_home / ".claude.json") if (src_home / ".claude.json").is_file() else (src_home.parent / ".claude.json")
    try:
        servers = (json.loads(src.read_text(encoding="utf-8")) or {}).get("mcpServers")
    except (OSError, ValueError, AttributeError):
        return
    if not isinstance(servers, dict):
        return
    dst = folder / ".claude.json"
    try:
        cur = json.loads(dst.read_text(encoding="utf-8")) if dst.is_file() else {}
        if not isinstance(cur, dict) or cur.get("mcpServers") == servers:
            return
        cur["mcpServers"] = servers
        dst.write_text(json.dumps(cur, ensure_ascii=False, indent=2), encoding="utf-8")
    except (OSError, ValueError):
        pass


def mark_signed_in(provider: str, folder) -> None:
    """Remember that Javis saw this account finish signing in (Claude on macOS keeps the token in the Keychain,
    so no file in the folder proves it)."""
    if not folder:
        return
    try:
        (Path(folder) / _MARK).write_text(json.dumps({"provider": provider, "at": time.time()}), encoding="utf-8")
    except OSError:
        pass


def claude_token(folder) -> str:
    """The long-lived token an extra Claude account signed in with, "" when it has none (or it cannot be read)."""
    if not folder:
        return ""
    try:
        d = json.loads((Path(folder) / _CLAUDE_TOKEN).read_text(encoding="utf-8")) or {}
        import secrets_store
        return str(secrets_store.decrypt(d.get("token") or "") or "").strip()
    except (OSError, ValueError, AttributeError):
        return ""


def save_claude_token(folder, token: str) -> bool:
    """Keep an extra Claude account's token in its folder, encrypted, readable by this user only. True when saved."""
    if not folder or not token:
        return False
    import secrets_store
    f = Path(folder) / _CLAUDE_TOKEN
    tmp = f.with_name(f.name + ".tmp")
    try:
        tmp.write_text(json.dumps({"token": secrets_store.encrypt(str(token).strip()), "at": int(time.time())}),
                       encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, f)
        return True
    except OSError:
        return False


def claude_token_info(folder, now: float = None) -> dict:
    """The card's view of an extra account's token (never the token): set, saved, expires, days left."""
    tok = claude_token(folder)
    if not tok:
        return {}
    try:
        at = float((json.loads((Path(folder) / _CLAUDE_TOKEN).read_text(encoding="utf-8")) or {}).get("at") or 0)
    except (OSError, ValueError, AttributeError):
        at = 0.0
    import claude_auth
    out = {"token_set": True}
    if at:
        now = time.time() if now is None else now
        exp = at + claude_auth.TOKEN_DAYS * 86400
        out.update(token_expires_at=int(exp), token_days_left=claude_auth.token_days_left(exp, now),
                   token_expired=exp <= now)
    return out


def signed_in(provider: str, account_id: str) -> bool:
    """Whether an account can run. Account 1 counts as signed in: its own card already says when it is not."""
    if account_id == MAIN:
        return True
    folder = home(provider, account_id, create=False)
    if not folder or not folder.exists():
        return False
    kind = KIND[provider]
    if kind == "codex":
        try:
            tok = (json.loads((folder / "auth.json").read_text(encoding="utf-8")) or {}).get("tokens") or {}
            return bool(tok.get("access_token") or tok.get("refresh_token"))
        except (OSError, ValueError, AttributeError):
            return False
    if kind == "grok":
        try:
            import grok_cli
            return bool(grok_cli.auth_status(home=folder).get("connected"))
        except Exception:  # noqa: BLE001
            return False
    if kind == "agy":
        return bool(agy_token_file(folder))
    if claude_token(folder):
        return True
    if (folder / ".credentials.json").exists():
        return True
    # Only macOS keeps the Claude token in the Keychain, where no file proves it; elsewhere a missing credentials
    # file means signed out, whatever Javis remembered (0.355.0).
    return sys.platform == "darwin" and (folder / _MARK).exists()


def agy_token_file(folder):
    """The file an extra Antigravity account keeps its Google token in (file storage), or None."""
    d = Path(folder).joinpath(*_AGY_TOKEN_DIR)
    try:
        return next((f for f in d.iterdir() if f.is_file() and "token" in f.name.lower()), None)
    except OSError:
        return None


def accounts(m: dict, provider: str) -> list:
    """[{'id','label','enabled'}] in the owner's order. Account 1 is always there, even before any list is saved."""
    lst = [dict(a) for a in (((m or {}).get("accounts") or {}).get(provider) or []) if isinstance(a, dict)]
    out, seen = [], set()
    for a in lst:
        aid = str(a.get("id") or "")
        if not aid or aid in seen:
            continue
        seen.add(aid)
        out.append({"id": aid, "label": str(a.get("label") or "")[:60], "enabled": a.get("enabled") is not False})
    if MAIN not in seen:
        out.insert(0, {"id": MAIN, "label": "", "enabled": True})
    return out


def _for_whom(m: dict, provider: str, accs: list) -> list:
    """The accounts of `accs` the person behind the code running now may run on (ai_accounts.py, 2026-12-22). The
    owner and shared work keep every account of the owner; with no account held by anyone else nothing is asked."""
    import ai_accounts
    return ai_accounts.keep(m, provider, accs)


def usable(m: dict, provider: str, now: float = None) -> list:
    if plan_ban.paused(provider):
        return []           # 2026-12-09: one account was locked, the card waits for the owner (plan_ban)
    return _for_whom(m, provider, [a for a in accounts(m, provider)
                                   if a["enabled"] and not model_routing.resting_until(provider, a["id"], now)
                                   and signed_in(provider, a["id"])])


def has_extra(m: dict, provider: str) -> bool:
    return any(a["id"] != MAIN for a in accounts(m, provider))


def pick(m: dict, provider: str):
    """The account a run uses now, or None when none can run (every one off, resting or signed out)."""
    u = usable(m, provider)
    return u[0] if u else None


def fallback(m: dict, provider: str):
    """The account to run when none is usable: the first switched-on, signed-in one even if resting (the provider then
    says it is out of quota), never an account the owner switched off. None when every account is off.

    While the card is paused because its provider locked an account (plan_ban, 2026-12-09), the LOCKED account: a
    caller that runs the card anyway (the only card left for a chat turn, a lone background link, a voice call) is
    refused by the provider again and never reaches a healthy account of the card, such as the owner's main one."""
    lock = plan_ban.locked(provider)
    if lock:
        return next(iter(_for_whom(m, provider, [a for a in accounts(m, provider) if a["id"] in lock])), None)
    return next(iter(_for_whom(m, provider, [a for a in accounts(m, provider)
                                             if a["enabled"] and signed_in(provider, a["id"])])), None)


def save(m: dict, provider: str, items: list, removed=None) -> None:
    """Write the account list (order, label, on/off). Only accounts named in `removed` are deleted (with their login
    folder); one merely missing from `items`, as from a page drawn before it signed in, stays at the end of the list.
    Account 1 cannot be removed."""
    import ai_accounts
    old = accounts(m, provider)
    before = {a["id"] for a in old}
    gone_ids = {str(x) for x in (removed or []) if str(x) != MAIN} & before
    clean, seen = [], set()
    for a in items or []:
        if not isinstance(a, dict):
            continue
        aid = str(a.get("id") or "")
        if aid not in before or aid in seen or aid in gone_ids:
            continue
        seen.add(aid)
        label = str(a.get("label") or "")[:60]
        if ai_accounts.holder(m, provider, aid) != ai_accounts.OWNER:
            # The page never shows the label of an account someone else holds (view), so it cannot change it.
            label = next((o["label"] for o in old if o["id"] == aid), "")
        clean.append({"id": aid, "label": label, "enabled": a.get("enabled") is not False})
    if MAIN not in seen:
        clean.insert(0, next((dict(a) for a in old if a["id"] == MAIN), {"id": MAIN, "label": "", "enabled": True}))
        seen.add(MAIN)
    for a in old:                      # missing from a stale page, not removed: keep it
        if a["id"] not in seen and a["id"] not in gone_ids:
            clean.append(dict(a))
    m.setdefault("accounts", {})[provider] = clean
    for gone in gone_ids:
        remove_folder(provider, gone)
        model_routing.clear_rest(provider, gone)
        ai_accounts.drop(m, provider, gone)     # its holder entry goes; the plugin is told at ai_accounts.flush
    # A locked account the owner turned off or removed no longer holds the card (plan_ban, 2026-12-09).
    plan_ban.forget(provider, [a["id"] for a in clean if not a["enabled"]] + sorted(gone_ids))


def add(m: dict, provider: str, account_id: str, label: str = "") -> None:
    """Append a freshly signed-in account at the END of the card's list (spec 2.2.6)."""
    lst = accounts(m, provider)
    if any(a["id"] == account_id for a in lst):
        return
    lst.append({"id": account_id, "label": str(label or "")[:60], "enabled": True})
    m.setdefault("accounts", {})[provider] = lst


def remove_folder(provider: str, account_id: str) -> None:
    folder = home(provider, account_id, create=False)
    if not folder:
        return
    try:
        shutil.rmtree(folder.parent if folder.parent.parent == root() else folder, ignore_errors=True)
    except OSError:
        pass


def identity(provider: str, account_id: str) -> dict:
    """{'email', 'plan'} of an EXTRA account, as its own CLI recorded them in its folder; a value is "" when unknown.

    The card's status line names the account a turn runs on now. It used to show account 1's e-mail and plan whatever
    account was in use, so a card running on a Max account still read "Pro" (owner's video, 10/11/2026). Account 1 is
    the card's own login, which the card already reads, so it gets {}. No CLI is started and nothing is guessed."""
    out = {"email": "", "plan": ""}
    if account_id == MAIN:
        return {}
    folder = home(provider, account_id, create=False)
    if not folder or not folder.exists():
        return out
    try:
        import plan_limits
        kind = KIND[provider]
        if kind == "claude":
            # `.claude.json` holds the profile Claude Code fetched for this login (no token in it).
            for f in plan_limits._file_claude_json(folder):
                try:
                    acc = (json.loads(f.read_text(encoding="utf-8")) or {}).get("oauthAccount") or {}
                except (OSError, ValueError, AttributeError):
                    continue
                if isinstance(acc, dict) and acc.get("emailAddress"):
                    out["email"] = str(acc["emailAddress"]).strip()[:120]
                    break
            out["plan"] = plan_limits.ten_goi_claude(folder, out["email"])
        elif kind == "codex":
            import openai_oauth
            tok = (json.loads((folder / "auth.json").read_text(encoding="utf-8")) or {}).get("tokens") or {}
            claims = openai_oauth._decode_jwt_claims(str(tok.get("id_token") or ""))
            out["email"] = str(claims.get("email") or "").strip()[:120]
            code = (claims.get("https://api.openai.com/auth") or {}).get("chatgpt_plan_type") or ""
            out["plan"] = plan_limits.ten_goi(str(code), "codex")
        elif kind == "grok":
            import grok_cli
            st = grok_cli.auth_status(home=folder)
            out["email"] = str(st.get("account") or "").strip()[:120]
            out["plan"] = plan_limits.ten_goi(str(st.get("plan") or ""), "grok")
    except Exception as e:  # noqa: BLE001 - a missing name only shortens the status line
        print(f"[plan accounts] identity {provider}: {type(e).__name__}: {e}", file=sys.stderr)
    return out


def view(m: dict, provider: str) -> list:
    """What the Models page draws for a plan card's account list. `locked`: the provider locked it (plan_ban)."""
    import ai_accounts
    out, lock = [], plan_ban.locked(provider)
    for a in accounts(m, provider):
        row = {"id": a["id"], "label": a["label"], "enabled": a["enabled"], "main": a["id"] == MAIN,
               "signed_in": signed_in(provider, a["id"]),
               "resting_until": model_routing.resting_until(provider, a["id"]),
               "locked": a["id"] in lock}
        if a["id"] != MAIN and ai_accounts.holder(m, provider, a["id"]) != ai_accounts.OWNER:
            # 2026-12-22 (Javis Business DESIGN, "What a viewer sees"): an account a person on the team signed in is
            # theirs. The owner's page shows only that it is there: no label (often an e-mail), plan, token, sign-in
            # or removal. Sharing it is the plugin's business.
            row.update(label="", held=True)
            out.append(row)
            continue
        if row["signed_in"]:
            row.update(identity(provider, a["id"]))
        if KIND.get(provider) == "claude":
            # The token's dates (2026-11-22): account 1's from the card's own token, an extra one's from its folder.
            if a["id"] == MAIN:
                try:
                    import claude_auth
                    if claude_auth.che_do() == claude_auth.TOKEN:
                        ti = claude_auth.token_info()
                        if ti.get("set") and ti.get("expires_at"):
                            row.update(token_set=True, token_expires_at=ti["expires_at"],
                                       token_days_left=ti.get("days_left", 0), token_expired=bool(ti.get("expired")))
                except Exception:  # noqa: BLE001
                    pass
            else:
                row.update(claude_token_info(home(provider, a["id"], create=False)))
        out.append(row)
    return out


# ---------------------------------------------------------------- engines

def in_use(provider: str) -> bool:
    """Whether the plan account list drives this provider now. False for Claude Code running on an Anthropic API
    key: the key pays, there is no plan account to pick or to move on to."""
    if not supported(provider):
        return False
    if provider == "anthropic-cli":
        try:
            import claude_auth
            if claude_auth.che_do() == claude_auth.API_KEY:
                return False
        except Exception:  # noqa: BLE001
            pass
    return True


def current(m: dict, provider: str) -> str:
    """The account a run on this provider uses now: MAIN when account 1 runs, when the card has no extra account, or
    when no account can run (the turn then reports the provider's own error, as before). For a person who may use none
    of the card's accounts (ai_accounts.py, 2026-12-22) it raises ai_accounts.NoAccount instead of falling back to
    account 1, which is the owner's.

    `apply` points engines with it and the ChatGPT model list asks the same account (2026-11-23), so the picker always
    shows the models of the account that will answer. Before, the list always came from account 1: with account 1
    (Free) switched off and a Plus account on, the picker offered 3 models while the turns ran on the Plus account."""
    if not in_use(provider):
        return MAIN
    if has_extra(m, provider):
        acc = pick(m, provider) or fallback(m, provider)
        if acc:
            return acc["id"]
        import ai_accounts
        if plan_ban.locked(provider) and ai_accounts.member_turn():
            # Paused, and no locked account is this person's to run: the card's pause answers, never account 1
            # (2026-12-22). The owner and shared work fall through as before (their paths read the pause themselves).
            raise ai_accounts.NoAccount(provider, plan_ban.refusal(provider))
    # 2026-12-22: account 1 is the owner's; a person the permission provider does not let use it gets no account at
    # all (ai_accounts.NoAccount), never account 1 by default.
    if _for_whom(m, provider, [{"id": MAIN}]):
        return MAIN
    import ai_accounts
    raise ai_accounts.NoAccount(provider)


def run_env(m: dict, provider: str) -> tuple:
    """(account id, variables) for a direct CLI run, such as a model list, on the account a run uses now (`current`).
    The variables point the CLI at that account's folder; {} for account 1, which runs as before."""
    aid = current(m or {}, provider)
    folder = home(provider, aid) if aid != MAIN else None
    prepare(provider, folder)
    return aid, env_for(provider, folder)


def apply(engine, provider: str, m: dict):
    """Point one engine at the account that should run now. Returns the account id (see `current`)."""
    if engine is None or not in_use(provider):
        return MAIN
    aid = current(m, provider)
    use(engine, provider, aid)
    return aid


def claude_env(m: dict, base_env: dict) -> dict:
    """The environment a direct `claude` run (one that builds its own SDK options, such as a voice call) gets for the
    Claude account that should run now. Account 1: `base_env` as given (it already carries claude_auth.env_cho_cli()).
    An extra account: its own config folder and long-lived token, never account 1's token (customer report
    2026-12-02: with account 1 switched off, a voice call still ran on it)."""
    aid = current(m or {}, "anthropic-cli")
    folder = home("anthropic-cli", aid) if aid != MAIN else None
    if not folder:
        return base_env
    env = dict(base_env)
    env.pop("CLAUDE_CODE_OAUTH_TOKEN", None)
    env["CLAUDE_CONFIG_DIR"] = str(folder)
    tok = claude_token(folder)
    if tok:
        env["CLAUDE_CODE_OAUTH_TOKEN"] = tok
    return env


def use(engine, provider: str, account_id: str):
    """Point `engine` at one given account. Background work builds one link per account with this."""
    folder = home(provider, account_id)
    if folder is None and account_id != MAIN:
        # No folder for an extra account: the engine would run on account 1's own login. For a person's turn that is
        # the owner's account, so it is refused (2026-12-22); the owner and shared work keep the old fallback.
        import ai_accounts
        if ai_accounts.acting() not in ("", ai_accounts.OWNER):
            raise ai_accounts.NoAccount(provider)
    prepare(provider, folder)
    engine.account_provider = provider
    engine.account_id = account_id
    try:
        import ai_accounts
        ai_accounts.note(provider, account_id)     # the account a person's turn ran on, for its usage
    except Exception:  # noqa: BLE001
        pass
    kind = KIND[provider]
    if kind == "codex":
        engine.codex_home = str(folder) if folder else None
    elif kind == "grok":
        engine.grok_home = str(folder) if folder else None
    elif kind == "agy":
        engine.agy_home = str(folder) if folder else None
    else:
        _claude_use(engine, folder)
        _claude_drop_foreign_thread(engine, folder)
    return engine


_SID_CHARS = set("0123456789abcdefABCDEF-")


def _claude_thread_in(folder: Path, session_id: str) -> bool:
    """Whether a Claude config folder keeps the transcript of `session_id` (projects/<cwd>/<id>.jsonl)."""
    try:
        return any(Path(folder, "projects").glob(f"*/{session_id}.jsonl"))
    except OSError:
        return False


def claude_thread_owner(session_id: str, folder=None):
    """Which account folder keeps a Claude thread: `folder` itself when it does (None = account 1), another account's
    folder when only that one does, or "" when no folder has it (left to Claude Code to report)."""
    sid = str(session_id or "")
    if not sid or len(sid) > 80 or not set(sid) <= _SID_CHARS:
        return ""
    here = Path(folder) if folder else default_home("anthropic-cli")
    if _claude_thread_in(here, sid):
        return here
    others = [default_home("anthropic-cli")]
    try:
        others += [d / "claude" for d in root().iterdir() if d.is_dir()]
    except OSError:
        pass
    for f in others:
        if f != here and _claude_thread_in(f, sid):
            return f
    return ""


def _claude_drop_foreign_thread(engine, folder) -> None:
    """A chat moving to another Claude account must not resume the thread of the account it ran on before.

    Claude Code keeps a thread in the config folder of the account that wrote it, so `--resume` from another account
    finds nothing and exits 1 at once (owner's report, 07/11/2026: account 1 ran out, the chat moved to account 2 and
    every turn died with "SDK engine: ProcessError: Command failed with exit code 1"). Dropping the id here sends the
    turn down the usual "no thread" path, which primes the new thread from the saved history. Only dropped on positive
    evidence: the transcript sits in another account's folder and not in this one."""
    sid = getattr(engine, "session_id", None)
    if not sid:
        return
    try:
        owner = claude_thread_owner(sid, folder)
        here = Path(folder) if folder else default_home("anthropic-cli")
        if owner and owner != here:
            engine.session_id = None
            print(f"[plan accounts] claude: thread {str(sid)[:8]} belongs to another account, priming a new one",
                  file=sys.stderr)
    except Exception as e:  # noqa: BLE001 - choosing an account must never stop a turn
        print(f"[plan accounts] claude thread check: {type(e).__name__}: {e}", file=sys.stderr)


def _claude_use(engine, folder) -> None:
    """Claude runs through claude-agent-sdk; its options are built per run, so the account's folder is added to
    the environment the SDK hands the `claude` process. The engine file itself is pinned (improvement profile),
    so this wraps the built options instead of editing it. An extra account signed in with a long-lived token
    (2026-11-22) gets that token, never account 1's."""
    engine.claude_config_dir = str(folder) if folder else None
    engine.claude_account_token = claude_token(folder) if folder else ""
    # Wrapped once PER INSTANCE: background work copies the chat's engine (copy.copy) for a second account, and the
    # copy must build options from its own attributes, not through the original's closure.
    if getattr(engine, "_javis_wrap_owner", None) is engine:
        return
    cls_opts = getattr(type(engine), "_options", None)
    if cls_opts is None:
        return
    orig = cls_opts.__get__(engine, type(engine))

    def _options(*a, **k):
        o = orig(*a, **k)
        d = getattr(engine, "claude_config_dir", None)
        if d and hasattr(o, "env"):
            env = dict(getattr(o, "env", None) or {}) or dict(os.environ)
            env["CLAUDE_CONFIG_DIR"] = d
            # 2026-11-22: the CLI reads CLAUDE_CODE_OAUTH_TOKEN before its config folder, so account 1's long-lived
            # token (claude_auth.TOKEN) would run every extra account on account 1's plan. An extra account's own
            # token takes its place.
            env.pop("CLAUDE_CODE_OAUTH_TOKEN", None)
            own = getattr(engine, "claude_account_token", "") or ""
            if own:
                env["CLAUDE_CODE_OAUTH_TOKEN"] = own
            o.env = env
        return o

    engine._options = _options
    engine._javis_wrap_owner = engine
