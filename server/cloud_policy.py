"""Resolve registry connection, profile and explicit, sandbox-verified Cloud scope."""
import hashlib
import json
import os
import winproc
import re
import subprocess
from pathlib import Path

import plan_accounts
from cloud_store import Conflict

PROVIDERS = {"openai-oauth": "codex", "anthropic-cli": "claude"}
# The environment of a chat the owner sends to the cloud from the dashboard. Codex picks the project from the Git origin
# (codex exec --cloud without --env), and Claude gets it with the message (cloud_tasks). So nothing has to be verified
# or renewed before the first message.
DIRECT = "direct"


def enabled(name):
    return os.getenv("JAVIS_CLOUD_" + name.upper(), "1" if name == "picker" else "0") == "1"


def supports(provider):
    return provider in PROVIDERS and plan_accounts.in_use(provider)


def default_preference(provider):
    """Only a new selection gets a Local default when its Cloud adapter is off."""
    if supports(provider) and not enabled(PROVIDERS[provider]):
        return "local"
    return "auto"


def target(provider, preference):
    if preference not in ("auto", "local", "cloud"):
        raise Conflict("preference")
    return "cloud" if supports(provider) and preference != "local" else "local"


def mode(provider):
    """"chat": Javis sends the message to the cloud and shows the answer here. "": no Cloud, or an administrator turned
    it off."""
    if not enabled("picker") or not supports(provider):
        return ""
    flag = os.getenv("JAVIS_CLOUD_" + PROVIDERS[provider].upper())
    return "chat" if flag in (None, "", "1") else ""


def direct(provider):
    """The login of this machine is enough: no administrator's list of verified environments."""
    return mode(provider) == "chat" and not enabled(PROVIDERS[provider])


def native(env, account):
    """The default login in its own layout. Setting CLAUDE_CONFIG_DIR on a default install relocates .claude.json and
    hides the account from the CLI."""
    if (account != plan_accounts.MAIN or os.getenv("CLAUDE_CONFIG_DIR")
            or Path(env["CLAUDE_CONFIG_DIR"]) != (Path.home() / ".claude").resolve()):
        return env
    env = dict(env, HOME=str(Path.home()), USERPROFILE=str(Path.home()))
    del env["CLAUDE_CONFIG_DIR"]
    return env


def account_ref(mcfg, provider):
    """Plan profile or selected API account. Keep raw credentials out of the public binding."""
    import adv_keys
    import model_routing
    if plan_accounts.supported(provider):
        return plan_accounts.current(mcfg, provider)
    if provider in adv_keys.PROVIDERS:
        account = adv_keys.active(mcfg, provider)
    else:
        account = model_routing.active_account(mcfg, provider)
    if account:
        return "api_" + principal(provider, str(account["id"]))[:24]
    return plan_accounts.MAIN


def local_codex_principal(mcfg, account, *, launched=False):
    """Bind the account that Codex reads. The main login may be written to disk just before launch."""
    from codex_steer import _codex_account
    folder = profile("openai-oauth", account)["CODEX_HOME"]
    subject = _codex_account(folder)
    if account == plan_accounts.MAIN:
        configured = (mcfg.get("openai_oauth") or {}).get("account_id")
        if subject == "-" and not launched:
            subject = configured
        if configured and configured != subject:
            raise Conflict("account")
    return principal("openai-oauth", subject)


def check_codex_model(pick, actual):
    if not pick.get("full_name"):
        return
    expected = pick["model_id"]
    if not expected and pick.get("effective_target") == "local":
        launch = pick.get("env_ref") or ""
        if launch.startswith("local-default:"):
            expected = launch.removeprefix("local-default:")
        else:
            raise Conflict("model")
    if actual is None or actual != expected:
        raise Conflict("model")


def local_principal(mcfg, route):
    """Private fingerprint of the resolved credential and endpoint, including single-key cards."""
    provider, kind, key, _ = route
    if provider == "openai-oauth":
        return local_codex_principal(mcfg, account_ref(mcfg, provider))
    mode = kind
    if provider == "anthropic-cli":
        import claude_auth
        settings = {"model": mcfg}
        mode = claude_auth.che_do(settings)
        if mode == claude_auth.API_KEY:
            key = claude_auth.api_key(settings)
        elif mode == "token":
            key = claude_auth.oauth_token(settings)
    endpoint = {"openai-compat": "openai_compat_base", "anthropic-compat": "anthropic_compat_base",
                "ollama-local": "ollama_local_endpoint"}.get(provider)
    return principal(provider, json.dumps([mode, key or "", mcfg.get(endpoint) if endpoint else ""]))


def recheck_submission(pick, first):
    """A worker may have waited behind another task after socket admission."""
    import config
    import github_repos
    from github_api import GitHubError
    mcfg = config.read_settings().get("model", {})
    if (account_ref(mcfg, pick["provider"]) != pick["account_ref"]
            or github_repos.user_id() != pick["github_id"]):
        raise Conflict("account")
    try:
        gh = github_repos.client()
        name = pick["full_name"]
        if gh.repo(name).get("id") != pick["repo_id"]:
            raise Conflict("repo")
        if first and gh.branch_sha(name, pick["base_ref"]) != pick["base_sha"]:
            raise Conflict("ref_changed")
    except (GitHubError, github_repos.RepoError):
        raise Conflict("repo") from None


def profile(provider, account, *, dashboard=False):
    folder = plan_accounts.home(provider, account, create=False)
    if account != plan_accounts.MAIN and not folder:
        raise Conflict("account")
    if provider == "anthropic-cli":
        import claude_auth
        # The Cloud adapter authenticates with the profile login only. A token may bill another account.
        if not folder:
            mode = claude_auth.che_do()
            use_login = enabled("claude_login") or (dashboard and not os.getenv("JAVIS_CLOUD_CLAUDE_LOGIN"))
            if mode != claude_auth.SUBSCRIPTION and not (mode == claude_auth.TOKEN and use_login):
                raise Conflict("account")
        if plan_accounts.claude_token(folder):
            raise Conflict("account")
    folder = folder or plan_accounts.default_home(provider)
    env = {k: os.environ[k] for k in ("PATH", "SystemRoot", "LANG", "TZ", "SSL_CERT_FILE") if k in os.environ}
    env["CODEX_HOME" if provider == "openai-oauth" else "CLAUDE_CONFIG_DIR"] = str(folder.resolve())
    return env


def principal(provider, subject):
    if not subject or subject in ("-", "api-key"):
        raise Conflict("account")
    return hashlib.sha256((provider + "/" + subject).encode()).hexdigest()


def _cli(name):
    """The program, and what tells this version of it from another."""
    from claude_cli import tim_binary
    binary = os.getenv("JAVIS_CODEX_BIN" if name == "codex" else "JAVIS_CLAUDE_CLI") or tim_binary(name)
    stamp = os.stat(binary) if binary and os.path.isfile(binary) else None
    return binary, (binary, stamp.st_mtime_ns, stamp.st_size) if stamp else None


def probe(provider, account, *, dashboard=False):
    name = PROVIDERS[provider]
    binary, known = _cli(name)
    if not binary:
        raise Conflict("cli")
    env = profile(provider, account, dashboard=dashboard)

    def read(*args):
        cached = known and args[0] != "login" and args[0] != "auth"
        if cached and (known, args) in _help:
            return _help[known, args]
        text = run(*args)
        if cached and text:
            if len(_help) > 32:
                _help.clear()
            _help[known, args] = text
        return text

    def run(*args):
        p = subprocess.run([binary, *args], env=env, cwd=Path.home(), stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=8, text=True, check=False,
                           **winproc.kwargs_no_window())
        return p.stdout if not p.returncode else ""

    version = read("--version").split()
    if not version:
        raise Conflict("cli")
    if name == "codex":
        help_text, resume = read("exec", "--help"), read("exec", "resume", "--help")
        if not all("--cloud" in h.split() and "--json" in h.split() for h in (help_text, resume)):
            raise Conflict("cli")
        flag = next((f for f in ("--env", "--cloud-env") if f in help_text.split()), "")
        if not flag:
            raise Conflict("cli")
        if "chatgpt" not in read("login", "status").lower():
            raise Conflict("login")
        from codex_steer import _codex_account
        subject = _codex_account(env["CODEX_HOME"])
        return binary, version[-1], flag, principal(provider, subject)
    help_text = read("--help")
    if "--cloud" not in help_text.split() or "--environment" not in help_text.split():
        raise Conflict("cli")
    # Use the native layout for this status call only. The worker of an environment set up by an administrator still
    # uses the exact same credentials directory and an isolated HOME.
    if dashboard:
        env = native(env, account)
    auth = json.loads(read("auth", "status") or "{}")
    if not isinstance(auth, dict) or not auth.get("loggedIn") or auth.get("authMethod") != "claude.ai":
        raise Conflict("login")
    email = str(auth.get("email") or "").strip().casefold()
    if not email:
        raise Conflict("account")
    subject = str(auth.get("orgId") or "") + "/" + email
    return binary, version[0], "--environment", principal(provider, subject)


_help = {}  # (binary, mtime, size) -> the CLI's Cloud support. A send asks three times.


def codex_takes_effort():
    """Whether `codex exec --cloud` has an option for the effort (0.180.0 and later). None before the first `probe`."""
    _, known = _cli("codex")
    texts = [_help.get((known, args)) for args in (("exec", "--help"), ("exec", "resume", "--help"))]
    return all("--effort" in text.split() for text in texts) if all(texts) else None


def dashboard_check(provider, model, account):
    """Login, account and CLI for a chat the owner starts from the dashboard. No quota, no prompt."""
    import config
    if not enabled("picker") or not supports(provider):
        raise Conflict("disabled")
    if os.getenv("JAVIS_CLOUD_" + PROVIDERS[provider].upper()) not in (None, "", "1"):
        raise Conflict("managed")
    if model and not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_./:-]{0,159}", model):
        raise Conflict("chooseModel")
    m = config.read_settings().get("model", {})
    if not plan_accounts.pick(m, provider):
        raise Conflict("unavailable")
    if account_ref(m, provider) != account:
        raise Conflict("account")
    try:
        result = probe(provider, account, dashboard=True)
    except (OSError, ValueError, subprocess.SubprocessError):
        raise Conflict("cli") from None
    if provider == "openai-oauth" and local_codex_principal(m, account) != result[3]:
        raise Conflict("account")
    return result


def valid_environment(provider, value):
    if not isinstance(value, str):
        return False
    if provider == "anthropic-cli":
        # --environment is reserved for self-hosted pools. Hosted environments use /remote-env.
        return bool(re.fullmatch(r"(?:env|ccpool)_[a-zA-Z0-9_-]{1,150}", value))
    if re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_-]{0,159}", value):
        return True
    return provider == "openai-oauth" and bool(re.fullmatch(
        r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}~asenvcfg_[0-9a-f]{32}", value))


def check_environment(provider, account, value):
    """Never let a missing or changed Claude CLI selection silently choose another environment."""
    if not valid_environment(provider, value):
        raise Conflict("unverified")
    if provider != "anthropic-cli" or not value.startswith("env_"):
        return
    folder = Path(profile(provider, account)["CLAUDE_CONFIG_DIR"])
    try:
        settings = json.loads((folder / "settings.json").read_text(encoding="utf-8"))
        if settings["remote"]["defaultEnvironmentId"] != value:
            raise Conflict("unverified")
    except (KeyError, TypeError, ValueError, OSError):
        raise Conflict("unverified") from None


def verified(provider, account, model, repo, ref, sha="", *, store=None, bound="", sid="", repo_id=None):
    if bound and bound.startswith("ui:"):
        import cloud_setup
        return cloud_setup.resolve(store, bound, provider, account, model, repo, ref, sha, sid, repo_id)
    if bound == DIRECT or (not bound and direct(provider)):
        if not direct(provider):
            raise Conflict("disabled")
        binary, _, flag, identity = dashboard_check(provider, model or "", account)
        return binary, flag, DIRECT, identity
    name = PROVIDERS[provider]
    if not enabled(name):
        raise Conflict("disabled")
    if not supports(provider) or not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_./:-]{0,159}", model or ""):
        raise Conflict("model")
    try:
        binary, version, flag, identity = probe(provider, account)
        records = json.loads(os.environ.get("JAVIS_CLOUD_VERIFIED", "[]"))
    except (OSError, ValueError, subprocess.SubprocessError):
        raise Conflict("cli") from None
    reason = "unverified"
    for item in records if isinstance(records, list) else []:
        if not isinstance(item, dict):
            continue
        keys = ("provider", "account", "model", "repo", "ref", "version")
        if tuple(item.get(k) for k in keys) != (provider, account, model, repo, ref, version):
            continue
        if item.get("principal") != identity:
            reason = "account"
            continue
        if not re.fullmatch("[0-9a-f]{40}", str(item.get("sha"))) or (sha and item["sha"] != sha):
            reason = "ref_changed"
            continue
        # exec --env cannot select a ref. Only allow a sandbox verified to enforce this exact checkout.
        if name == "codex" and item.get("pinned_sha") != item.get("sha"):
            reason = "unverified"
            continue
        try:
            check_environment(provider, account, item.get("env"))
        except Conflict as exc:
            reason = str(exc)
            continue
        environment = item["env"]
        if provider == "anthropic-cli" and environment.startswith("env_"):
            from cloud_claude import SESSION
            remote = item.get("session_id")
            if not isinstance(remote, str) or not re.fullmatch(SESSION, remote):
                reason = "unverified"
                continue
            # The owner has opened and verified a dedicated hosted session in a real terminal.
            # Bind the exact receipt as well as the environment. Never accept it from a chat payload.
            if store is not None and not bound:
                from cloud_store import claimed
                if claimed(store, remote):
                    reason = "unverified"
                    continue
            environment += ":" + remote
        if bound and environment != bound:
            reason = "unverified"
            continue
        return binary, flag, environment, identity
    raise Conflict(reason)


def capability(provider, model, mcfg, repo, ref, *, store=None):
    cloud = supports(provider)
    account = account_ref(mcfg, provider)
    info = dict(cloud=cloud, mode=mode(provider), account_ref=account, env_ref="", reason="", stream=False,
                follow_up=False, cancel=False, steer=False)
    if cloud and not info["mode"]:
        info["reason"] = "managed"
    elif cloud and repo and info["mode"] == "chat":
        try:
            _, _, env, _ = verified(provider, account, model, repo, ref, store=store)
            info["env_ref"] = env.split(":", 1)[0]
            info.update(stream=provider == "openai-oauth", follow_up=True)
        except Conflict as e:
            info["reason"] = str(e)
    return info
