"""Child processes do not inherit Javis's secrets (child_env, after Harness2's fix #37).

    python tests/run.py child_env     (no network, no engine installed)

1. The rules: Javis's own secrets never reach a child; other credential-looking names are kept from stdio MCP
   servers but not from CLI engines, which may run on a provider key the owner put in the environment.
2. Every launcher goes through them: a real stdio MCP process, Grok, Codex, Antigravity and the Claude SDK options.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import sys
import tempfile
import subprocess
import time
from pathlib import Path

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-childenv-"))
# The secrets a Docker install or Javis itself puts in the server's environment, plus provider keys of the owner.
os.environ.update({
    "JAVIS_ADMIN_PASSWORD": "admin-secret-1",
    "WATCHTOWER_TOKEN": "watch-secret-2",
    "ELEVENLABS_API_KEY": "eleven-secret-3",
    "JAVIS_WH_MASTER_KEY": "webhook-secret-4",
    "GITHUB_TOKEN": "gh-secret-5",
    "OPENAI_API_KEY": "owner-openai-6",
    "XAI_API_KEY": "owner-xai-7",
    "ANTHROPIC_API_KEY": "owner-anthropic-8",
    "JAVIS_STATE_DIR_CHECK": "kept",
})

import child_env as CE      # noqa: E402

fails = []


def _chain(f):
    while f is not None:
        yield f
        f = getattr(f, "__wrapped__", None)


def _has_mark_here(f, mark):
    return bool(getattr(f, mark, False))


def _has_mark(f, mark):
    return any(_has_mark_here(x, mark) for x in _chain(f))


def check(name, cond, detail=""):
    print(("  ok   " if cond else "  FAIL ") + name + ("" if cond else f"  [{detail}]"))
    if not cond:
        fails.append(name)


OWN = ("JAVIS_ADMIN_PASSWORD", "WATCHTOWER_TOKEN", "JAVIS_WH_MASTER_KEY")
PROVIDER = ("OPENAI_API_KEY", "XAI_API_KEY", "ANTHROPIC_API_KEY")
# config.apply_tool_env puts the Settings > Voice key here on purpose, for the engines' shell children (video-use).
TOOL_KEY = "ELEVENLABS_API_KEY"


def no_own_secret(env):
    return not any(env.get(k) for k in OWN)


# ---- 1. the rules ----
check("own secrets: the deploy and Javis names", all(CE.is_own_secret(k) for k in OWN))
check("own secrets: any JAVIS_ name that reads like a credential",
      CE.is_own_secret("JAVIS_PUSH_TOKEN") and CE.is_own_secret("javis_token") and CE.is_own_secret("JAVIS_SECURE_COOKIE"))
check("own secrets: other JAVIS_ settings are not", not CE.is_own_secret("JAVIS_STATE_DIR")
      and not CE.is_own_secret("JAVIS_PORT") and not CE.is_own_secret("JAVIS_ZALO_OA_OAUTH"))
check("credentials: keys, tokens, passwords, cookies",
      all(CE.is_credential(k) for k in ("GITHUB_TOKEN", "OPENAI_API_KEY", "STRIPE_SECRET", "DB_PASSWORD", "AWS_ACCESS_KEY_ID",
                                        "AWS_SECRET_ACCESS_KEY", "NODE_AUTH_TOKEN", "HF_TOKEN", "SESSION_COOKIE")))
check("credentials: ordinary names are not",
      not any(CE.is_credential(k) for k in ("PATH", "HOME", "PWD", "OLDPWD", "LANG", "TERM", "HTTPS_PROXY", "NO_PROXY",
                                            "SSH_AUTH_SOCK", "XAUTHORITY", "KEYCHAIN_PATH", "TZ", "GROK_HOME")))
check("engine env: no own secret, provider keys and PATH kept",
      no_own_secret(CE.for_engine()) and all(CE.for_engine().get(k) for k in PROVIDER)
      and CE.for_engine().get("PATH") == os.environ.get("PATH") and CE.for_engine().get("JAVIS_STATE_DIR_CHECK") == "kept")
check("engine env: the ElevenLabs key Javis shares with tools still reaches the engines",
      not CE.is_own_secret(TOOL_KEY) and CE.for_engine().get(TOOL_KEY) == "eleven-secret-3")
check("mcp env: no credential at all, the rest kept",
      not any(CE.is_credential(k) for k in CE.for_mcp()) and CE.for_mcp().get("PATH") == os.environ.get("PATH")
      and CE.for_mcp().get("JAVIS_STATE_DIR_CHECK") == "kept")
check("for_engine/for_mcp take a given base and never change it",
      CE.for_mcp({"A_TOKEN": "x", "B": "y"}) == {"B": "y"} and os.environ.get("GITHUB_TOKEN") == "gh-secret-5")
check("withheld names: credentials the connection does not set, own secrets left out",
      CE.withheld_from_mcp({"GITHUB_TOKEN": "a", "JAVIS_ADMIN_PASSWORD": "b", "MY_API_KEY": "c", "PATH": "/bin"},
                           given={"MY_API_KEY": "mine"}) == ["GITHUB_TOKEN"])
check("blanked: each own secret as an empty string, nothing else",
      CE.blanked() == {k: "" for k in os.environ if CE.is_own_secret(k)} and set(OWN) <= set(CE.blanked()))

# ---- 2. a real stdio MCP process ----
import mcp_client   # noqa: E402

DUMP = Path(tempfile.mkdtemp(prefix="javis-childenv-dump-")) / "env.json"
CHILD = ("import json, os, sys, time; json.dump(dict(os.environ), open(sys.argv[1], 'w')); time.sleep(60)")


async def _stdio_env():
    s = mcp_client.McpStdioSession(sys.executable, ["-c", CHILD, str(DUMP)],
                                   env={"MY_API_KEY": "configured-for-this-connection"}, label="envtest")
    await s.start()
    try:
        for _ in range(100):
            if DUMP.is_file() and DUMP.stat().st_size:
                break
            await asyncio.sleep(0.05)
        time.sleep(0.05)
        return json.loads(DUMP.read_text(encoding="utf-8"))
    finally:
        await s.close()

seen = asyncio.run(_stdio_env())
check("stdio MCP: no Javis secret reaches the server", no_own_secret(seen), sorted(k for k in OWN if k in seen))
check("stdio MCP: no other credential from the server's environment either",
      "GITHUB_TOKEN" not in seen and TOOL_KEY not in seen and not any(k in seen for k in PROVIDER))
check("stdio MCP: a key the connection sets itself still arrives",
      seen.get("MY_API_KEY") == "configured-for-this-connection")
check("stdio MCP: the rest of the environment is kept", seen.get("PATH") == os.environ.get("PATH")
      and seen.get("JAVIS_STATE_DIR_CHECK") == "kept")

# ---- 3. CLI engines ----
import grok_cli          # noqa: E402
import claude_cli        # noqa: E402
import antigravity_cli   # noqa: E402

g = grok_cli._grok_env()
check("Grok: no Javis secret, its own key and settings kept",
      no_own_secret(g) and g.get("XAI_API_KEY") == "owner-xai-7" and g.get("GROK_DISABLE_AUTOUPDATER") == "1")
check("Grok: an extra account's folder still set", grok_cli._grok_env("/tmp/g").get("GROK_HOME") == "/tmp/g")
c = claude_cli.codex_env()
check("Codex: no Javis secret, the owner's OpenAI key kept", no_own_secret(c) and c.get("OPENAI_API_KEY") == "owner-openai-6")
check("Codex: an extra account's folder still set", claude_cli.codex_env("/tmp/c").get("CODEX_HOME") == "/tmp/c")


class _Agy:
    tag = "chat:childenv"
    agy_home = None
    bot_turn = False
    cwd = None


a = antigravity_cli.AntigravityCLI.engine_env(_Agy())
check("Antigravity: no Javis secret, the rest kept", isinstance(a, dict) and no_own_secret(a)
      and a.get("PATH") == os.environ.get("PATH"))
_Agy.agy_home = "/tmp/agy-two"
a2 = antigravity_cli.AntigravityCLI.engine_env(_Agy())
check("Antigravity: an extra account still gets its HOME", a2.get("HOME") == "/tmp/agy-two" and no_own_secret(a2))
_Agy.bot_turn, _Agy.cwd = True, tempfile.mkdtemp()
a3 = antigravity_cli.AntigravityCLI.engine_env(_Agy())
check("Antigravity: a bot turn has no Javis secret and its own temp folder",
      no_own_secret(a3) and a3.get("TMPDIR") == str(Path(_Agy.cwd) / ".tmp"))

# The voice `agy` (a long-lived agent) and the Models page re-check (a real `agy -p` turn) start the same way.
import voice_brain   # noqa: E402

_spawned = {}


async def _fake_exec(*argv, **kw):
    _spawned["env"] = kw.get("env")

    class _P:
        returncode = None
    return _P()

_real_exec = voice_brain.asyncio.create_subprocess_exec
voice_brain.asyncio.create_subprocess_exec = _fake_exec
try:
    asyncio.run(voice_brain.AntigravityVoiceBrain(cli_path="/bin/agy-fake")._ensure())
finally:
    voice_brain.asyncio.create_subprocess_exec = _real_exec
v = _spawned.get("env")
check("Antigravity voice: no Javis secret, the rest kept", isinstance(v, dict) and no_own_secret(v)
      and v.get("PATH") == os.environ.get("PATH"), sorted(k for k in OWN if (v or {}).get(k)))

_ran = {}


def _fake_run(argv, **kw):
    _ran["env"] = kw.get("env")
    return subprocess.CompletedProcess(argv, 0, "ok", "")

_saved = (antigravity_cli.find_antigravity_cli, antigravity_cli.subprocess.run, antigravity_cli.co_co)
antigravity_cli.find_antigravity_cli = lambda: "/bin/agy-fake"
antigravity_cli.subprocess.run = _fake_run
antigravity_cli.co_co = lambda flag: False
try:
    antigravity_cli.kiem_tra_nhanh(timeout=5)
finally:
    antigravity_cli.find_antigravity_cli, antigravity_cli.subprocess.run, antigravity_cli.co_co = _saved
r = _ran.get("env")
check("Antigravity re-check turn: no Javis secret, the rest kept", isinstance(r, dict) and no_own_secret(r)
      and r.get("PATH") == os.environ.get("PATH"))

# ---- 4. Claude SDK options: the SDK copies os.environ itself, so the secrets go down empty ----
# claude_sdk_engine.py is pinned byte for byte (test_claude_cho_viec_nen_0453.py), so the blanking wraps
# ClaudeSDK._options from outside (claude_env_scrub), installed by the one factory every Claude engine comes from.
import claude_env_scrub   # noqa: E402
from claude_sdk_engine import ClaudeSDK   # noqa: E402

eng = claude_cli.claude_engine(tag="chat")
check("Claude SDK: the factory installs the scrub", getattr(ClaudeSDK._options, "__wrapped__", None) is not None
      and _has_mark(ClaudeSDK._options, "_javis_env_scrub"))
opts = eng._options()
env = getattr(opts, "env", None) or {}
check("Claude SDK: each Javis secret is overridden with an empty string",
      all(env.get(k) == "" for k in OWN), {k: env.get(k) for k in OWN})
check("Claude SDK: the ElevenLabs key Javis shares with tools is not blanked", TOOL_KEY not in env)
check("Claude SDK: the owner's Anthropic key is not touched", "ANTHROPIC_API_KEY" not in env
      or env.get("ANTHROPIC_API_KEY") == "owner-anthropic-8")
check("Claude SDK: the merged child environment the SDK builds has no secret",
      no_own_secret({**os.environ, **env}))
check("Claude SDK: installing twice wraps once", claude_env_scrub.install()
      and sum(_has_mark_here(f, "_javis_env_scrub") for f in _chain(ClaudeSDK._options)) == 1)


class _Opts:
    env = {"CLAUDE_CONFIG_DIR": "/tmp/acc-two"}


o = claude_env_scrub.add_to_options(_Opts())
check("Claude SDK: an override already there (an extra account) is kept next to the blanks",
      o.env.get("CLAUDE_CONFIG_DIR") == "/tmp/acc-two" and all(o.env.get(k) == "" for k in OWN))
check("Claude SDK: options without env are left alone", claude_env_scrub.add_to_options(None) is None)

if fails:
    raise SystemExit(f"\nFAIL - test_child_env: {len(fails)}")
print("\nOK - test_child_env")
