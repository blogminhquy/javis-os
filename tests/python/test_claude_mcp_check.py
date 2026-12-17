"""claude_mcp_check (2026-12-17): `claude`'s `init` message shows a Javis MCP server not connected.

    python tests/run.py claude_mcp_check

Offline: no Claude CLI, no sign-in. The `init` payloads below have the shape Claude Code 2.1.351 sent through
claude-agent-sdk 0.2.172 (measured: a refused hub is listed as failed, the in-process plugin server as connected).
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import hashlib
import json
import os
import tempfile

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-mcpcheck-"))

_fails = []


def check(name, cond):
    print(("ok  " if cond else "FAIL ") + name)
    if not cond:
        _fails.append(name)


import claude_mcp_check as mc  # noqa: E402
from claude_agent_sdk import SystemMessage, ResultMessage  # noqa: E402

INIT_FAILED = {"session_id": "s1", "tools": ["Bash", "mcp__javis-plugins__zalo_send_mention"],
               "mcp_servers": [{"name": "plugin:x:gmail", "status": "failed", "source": "plugin"},
                               {"name": "javis", "status": "failed", "source": "dynamic"},
                               {"name": "javis-plugins", "status": "connected", "source": "sdk"}]}
INIT_OK = {"session_id": "s2", "mcp_servers": [{"name": "javis", "status": "connected"},
                                               {"name": "javis-plugins", "status": "connected"}]}

# ---- 1. problems(): only a Javis server listed with a bad status ----
check("failed hub found, connected plugins and other servers ignored",
      mc.problems(INIT_FAILED) == [("javis", "failed")])
check("all connected: nothing", mc.problems(INIT_OK) == [])
check("pending is not a problem (ToolSearch waits for it)",
      mc.problems({"mcp_servers": [{"name": "javis-plugins", "status": "pending"}]}) == [])
check("needs-auth is a problem",
      mc.problems({"mcp_servers": [{"name": "javis-plugins", "status": "needs-auth"}]})
      == [("javis-plugins", "needs-auth")])
check("a server Javis did not pass (absent) is not a problem", mc.problems({"mcp_servers": []}) == [])
check("junk input never raises", mc.problems(None) == [] and mc.problems({"mcp_servers": [None, 3, {}]}) == [])

# ---- 2. notice(): says which server, no em dash ----
n = mc.notice([("javis", "failed"), ("javis-plugins", "needs-auth")])
check("notice names both servers", ("hub" in n) and ("plugin" in n))
check("notice has no em/en dash", "\u2014" not in n and "\u2013" not in n)

# ---- 3. check(): only the init message, returns the event ----
ev = mc.check(SystemMessage(subtype="init", data=INIT_FAILED))
check("init with a failed hub: one mcp_missing event",
      len(ev) == 1 and ev[0]["type"] == mc.EVENT and ev[0]["servers"] == [["javis", "failed"]] and ev[0]["content"])
check("healthy init: no event", mc.check(SystemMessage(subtype="init", data=INIT_OK)) == [])
check("other system messages: no event", mc.check(SystemMessage(subtype="status", data=INIT_FAILED)) == [])
check("a non-system message: no event", mc.check(object()) == [])

# ---- 4. install(): wraps map_message once, through the factory's whole chain ----
import claude_sdk_engine as eng  # noqa: E402
from claude_cli import claude_engine  # noqa: E402
claude_engine(system_prompt="x", cwd=".", tag="chat:t")
claude_engine(system_prompt="x", cwd=".", tag="chat:t")


def _chain_marks():
    out, f = [], eng.map_message
    while f is not None:
        out.append(bool(getattr(f, "_mcp_check", False)))
        f = getattr(f, "__wrapped__", None)
    return out


check("factory installs the wrapper exactly once (two engines built)", _chain_marks().count(True) == 1)
check("install() again is a no-op", mc.install() and _chain_marks().count(True) == 1)
events, sid = eng.map_message(SystemMessage(subtype="init", data=INIT_FAILED))
check("map_message of a bad init carries the event and keeps the session id",
      any(e.get("type") == mc.EVENT for e in events) and sid == "s1")
events, sid = eng.map_message(SystemMessage(subtype="init", data=INIT_OK))
check("map_message of a healthy init adds nothing", not any(e.get("type") == mc.EVENT for e in events))
res = ResultMessage(subtype="success", duration_ms=1, duration_api_ms=1, is_error=False, num_turns=1,
                    session_id="s3", total_cost_usd=0, usage={}, result="xin chào")
events, sid = eng.map_message(res)
check("a result still maps to its final event", any(e.get("type") == "final" for e in events) and sid == "s3")

# ---- 5. the pinned engine is untouched, the warm path and the chat use the event ----
pin = json.loads((ROOT / "docs/superpowers/evidence/2026-10-25-m5-native-qualification-cli310.json").read_text())
check("claude_sdk_engine.py keeps its qualified source",
      hashlib.sha256((SERVER / "claude_sdk_engine.py").read_bytes()).hexdigest()
      == pin["source_hashes"]["claude_sdk_engine.py"])
warm = (SERVER / "claude_warm.py").read_text(encoding="utf-8")
check("claude_warm: a turn with mcp_missing is not kept warm",
      'ev["type"] == "mcp_missing"' in warm and "and not mcp_broken" in warm)
main_src = (SERVER / "main.py").read_text(encoding="utf-8")
i = main_src.find('if etype == "mcp_missing":')
check("dashboard chat shows mcp_missing as a system line before counting it as output",
      i > 0 and '"type": "system"' in main_src[i:i + 700]
      and main_src.find("_note_first_output(\"claude-code\"", i) > i)

print(f"\n{'FAIL' if _fails else 'OK'}: {len(_fails)} lỗi")
raise SystemExit(1 if _fails else 0)
