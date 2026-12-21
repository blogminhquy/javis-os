"""Resolve registry connection, profile and explicit, sandbox-verified Cloud scope."""
import json
import os
import re
import shutil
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


def probe(provider, account):
    name = PROVIDERS[provider]
    binary = shutil.which(name)
    if not binary:
        raise Conflict("cli")
    env = profile(provider, account)

    def read(*args):
        p = subprocess.run([binary, *args], env=env, cwd=Path.home(), stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=8, text=True)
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
        return binary, version[-1], flag
    help_text = read("--help")
    if "--cloud" not in help_text.split() or "--environment" not in help_text.split():
        raise Conflict("cli")
    auth = json.loads(read("auth", "status") or "{}")
    if not auth.get("loggedIn") or auth.get("authMethod") != "claude.ai":
        raise Conflict("login")
    return binary, version[0], "--environment"


def verified(provider, account, model, repo, ref, sha=""):
    name = PROVIDERS[provider]
    if not enabled(name):
        raise Conflict("disabled")
    try:
        binary, version, flag = probe(provider, account)
        records = json.loads(os.environ.get("JAVIS_CLOUD_VERIFIED", "[]"))
    except (OSError, ValueError, subprocess.SubprocessError):
        raise Conflict("cli") from None
    for item in records if isinstance(records, list) else []:
        if not isinstance(item, dict):
            continue
        keys = ("provider", "account", "model", "repo", "ref", "version")
        if tuple(item.get(k) for k in keys) != (provider, account, model, repo, ref, version):
            continue
        if sha and item.get("sha") != sha:
            raise Conflict("ref_changed")
        if re.fullmatch(r"[a-zA-Z0-9_-]{1,160}", str(item.get("env") or "")):
            return binary, flag, item["env"]
    raise Conflict("unverified")


def capability(provider, model, mcfg, repo, ref):
    cloud = supports(provider)
    account = plan_accounts.current(mcfg, provider)
    info = dict(cloud=cloud, account_ref=account, env_ref="", reason="", stream=False,
                follow_up=False, cancel=False, steer=False)
    if cloud and repo:
        try:
            _, _, info["env_ref"] = verified(provider, account, model, repo, ref)
            info.update(stream=provider == "openai-oauth", follow_up=True)
        except Conflict as e:
            info["reason"] = str(e)
    return info
