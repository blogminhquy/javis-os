"""Resolve registry connection, profile and explicit, sandbox-verified Cloud scope."""
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

import plan_accounts
from cloud_store import Conflict

PROVIDERS = {"openai-oauth": "codex", "anthropic-cli": "claude"}


def enabled(name):
    return os.getenv("JAVIS_CLOUD_" + name.upper()) == "1"


def supports(provider):
    return provider in PROVIDERS and plan_accounts.in_use(provider)


def target(provider, preference):
    if preference not in ("auto", "local", "cloud"):
        raise Conflict("preference")
    return "cloud" if supports(provider) and preference != "local" else "local"


def profile(provider, account):
    folder = plan_accounts.home(provider, account, create=False) or plan_accounts.default_home(provider)
    env = {k: os.environ[k] for k in ("PATH", "SystemRoot", "LANG", "SSL_CERT_FILE") if k in os.environ}
    env["CODEX_HOME" if provider == "openai-oauth" else "CLAUDE_CONFIG_DIR"] = str(folder.resolve())
    return env


def principal(provider, subject):
    if not subject or subject in ("-", "api-key"):
        raise Conflict("account")
    return hashlib.sha256((provider + "/" + subject).encode()).hexdigest()


def probe(provider, account):
    name = PROVIDERS[provider]
    from claude_cli import tim_binary
    override = "JAVIS_CODEX_BIN" if name == "codex" else "JAVIS_CLAUDE_CLI"
    binary = os.getenv(override) or tim_binary(name)
    if not binary:
        raise Conflict("cli")
    env = profile(provider, account)

    def read(*args):
        p = subprocess.run([binary, *args], env=env, cwd=Path.home(), stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=8, text=True, check=False)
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
    auth = json.loads(read("auth", "status") or "{}")
    if not isinstance(auth, dict) or not auth.get("loggedIn") or auth.get("authMethod") != "claude.ai":
        raise Conflict("login")
    email = str(auth.get("email") or "").strip().casefold()
    if not email:
        raise Conflict("account")
    subject = str(auth.get("orgId") or "") + "/" + email
    return binary, version[0], "--environment", principal(provider, subject)


def verified(provider, account, model, repo, ref, sha=""):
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
        if isinstance(item.get("env"), str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,160}", item["env"]):
            return binary, flag, item["env"], identity
    raise Conflict(reason)


def capability(provider, model, mcfg, repo, ref):
    cloud = supports(provider)
    account = plan_accounts.current(mcfg, provider)
    info = dict(cloud=cloud, account_ref=account, env_ref="", reason="", stream=False,
                follow_up=False, cancel=False, steer=False)
    if cloud and repo:
        try:
            _, _, info["env_ref"], _ = verified(provider, account, model, repo, ref)
            info.update(stream=provider == "openai-oauth", follow_up=True)
        except Conflict as e:
            info["reason"] = str(e)
    return info
