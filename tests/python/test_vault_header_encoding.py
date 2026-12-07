"""Issue #2116: a brain with an accented name keeps the hub's tools on every engine.

Every place that writes the X-Javis-Vault header must send an ASCII value that the hub maps back to that brain. HTTP
header values are ASCII: with a raw accented path ("Công việc IEG") Claude Code dropped the whole javis MCP server, so
the owner's chats and background runs lost every hub tool. Only the Codex override encoded the value; the Claude and
Antigravity config files, the Grok and Antigravity hub entries of owner chats, and the Grok and Antigravity background
engines all sent it raw. The last check stops a new writer from skipping the shared helper.

    python tests/run.py vault_header_encoding
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import re
import tempfile
import types
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-vault-header-"))
os.environ.setdefault("JAVIS_STATE_DIR", str(_TMP / "state"))
os.environ.setdefault("JAVIS_SESSIONS_DB", str(_TMP / "conversations.db"))
(_TMP / "state").mkdir(parents=True, exist_ok=True)

import main  # noqa: E402
import mcp_hub  # noqa: E402
import aux_engine  # noqa: E402
import grok_cli  # noqa: E402
import antigravity_cli  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{str(extra)[:300]}]" if extra and not cond else ""))
    if not cond:
        fails.append(name)


accented = _TMP / "brains" / "Công việc IEG"
plain = _TMP / "brains" / "My Journal"
for folder in (accented, plain):
    folder.mkdir(parents=True, exist_ok=True)


def check_header(where, value, folder=accented):
    check(f"{where}: the header value is ASCII", isinstance(value, str) and value.isascii(), value)
    root, source, broken = mcp_hub.resolve_vault(value)
    check(f"{where}: the hub maps it back to the brain",
          root == str(folder.resolve()) and source == "header" and not broken, (root, source, broken))


# ---- The helper itself.
check("an ASCII brain path is sent unchanged",
      mcp_hub.vault_header_value(str(plain)) == str(plain.resolve()))
check("CANARY: the accented brain path really is not ASCII", not str(accented.resolve()).isascii())
check_header("vault_header_value", mcp_hub.vault_header_value(str(accented)))

captured = {}
saved = (mcp_hub._has_connections, main._hub_enabled, grok_cli.ghi_mcp_settings, antigravity_cli.ghi_mcp_settings)
try:
    mcp_hub._has_connections = lambda: True
    main._hub_enabled = lambda: True
    grok_cli.ghi_mcp_settings = lambda root, hub: captured.__setitem__("grok", hub)
    antigravity_cli.ghi_mcp_settings = lambda root, hub: captured.__setitem__("agy", hub)

    # ---- Claude Code config file (owner chats, bots, background runs on the Claude engine).
    p = mcp_hub.claude_config_path("full", str(accented))
    hdr = json.loads(Path(p).read_text(encoding="utf-8"))["mcpServers"]["javis"]["headers"]
    check_header("claude_config_path", hdr.get("X-Javis-Vault"))
    p_plain = mcp_hub.claude_config_path("full", str(plain))
    check("claude_config_path: each brain still gets its own file", p != p_plain)

    # ---- Antigravity per-brain config file.
    p = mcp_hub.antigravity_config_path("full", str(accented))
    entry = json.loads(Path(p).read_text(encoding="utf-8"))["mcpServers"]["javis"]
    check_header("antigravity_config_path", (entry.get("headers") or {}).get("X-Javis-Vault"))

    # ---- Grok and Antigravity hub entries of owner chats.
    main._apply_grok_hub(types.SimpleNamespace(cwd=None), str(accented), "full")
    check_header("_apply_grok_hub", ((captured.get("grok") or {}).get("headers") or {}).get("X-Javis-Vault"))
    cli = types.SimpleNamespace(cwd=None)
    main._apply_antigravity_hub(cli, str(accented), "full")
    check_header("_apply_antigravity_hub", ((captured.get("agy") or {}).get("headers") or {}).get("X-Javis-Vault"))
    check_header("_apply_antigravity_hub: the entry handed to agy acp",
                 ((getattr(cli, "hub_entry", None) or {}).get("headers") or {}).get("X-Javis-Vault"))

    # ---- Grok and Antigravity background engines.
    captured.clear()
    owner = types.SimpleNamespace(javis_vault=str(accented), cwd=str(accented), tag="aux", system_prompt=None,
                                  javis_mode="full")
    aux_engine._build_grok({}, owner, "full", "aux")
    check_header("aux_engine._build_grok", ((captured.get("grok") or {}).get("headers") or {}).get("X-Javis-Vault"))
    aux_engine._build_antigravity({}, owner, "full", "aux")
    check_header("aux_engine._build_antigravity",
                 ((captured.get("agy") or {}).get("headers") or {}).get("X-Javis-Vault"))
finally:
    (mcp_hub._has_connections, main._hub_enabled, grok_cli.ghi_mcp_settings,
     antigravity_cli.ghi_mcp_settings) = saved

# ---- Codex override (already encoded before #2116; it now shares the helper).
override = mcp_hub.codex_vault_override(str(accented))
value = override.split("=", 1)[1].strip().strip('"').replace("\\\\", "\\")
check_header("codex_vault_override", value)

# ---- No writer of the header bypasses the helper.
writer = re.compile(r"""["']X-Javis-Vault["'](?:\]\s*=(?!=)|\s*:)\s*(.+)""")
raw_writers = []
for path in sorted(SERVER.rglob("*.py")):
    for no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        m = writer.search(line)
        if m and "vault_header_value(" not in m.group(1) and "encode_vault_header(" not in m.group(1):
            raw_writers.append(f"{path.relative_to(SERVER)}:{no}")
check("every X-Javis-Vault writer in server/ goes through vault_header_value or encode_vault_header",
      not raw_writers, raw_writers)

print()
if fails:
    print(f"FAILED: {len(fails)}")
    raise SystemExit(1)
print("ALL PASS")
