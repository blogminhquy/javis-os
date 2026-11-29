"""The hub profile is written into the Codex home Codex really reads (#1939).

    python tests/run.py codex_profile_home      (no network)

Report 2026-11-28 (Windows): the server runs with CODEX_HOME=<install>/engines/data/codex-home, Codex reads
profiles from $CODEX_HOME, but Javis wrote `javis.config.toml` to ~/.codex. `codex exec -p javis` then had no hub,
so Codex turns and team jobs saw none of Javis's tools.

Checks:
  1. Without CODEX_HOME the profile goes to <home>/.codex, as before.
  2. With CODEX_HOME set, the profile goes there, and codex_profile() really writes it there.
  3. The folder matches claude_cli.codex_env (what every Codex spawn gets) and plan_accounts.default_home (the
     folder an extra ChatGPT account copies its profile from).
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="javis-codex-profile-home-"))
os.environ.setdefault("JAVIS_STATE_DIR", str(TMP / "state"))
os.environ.pop("CODEX_HOME", None)
HOME = TMP / "home"
HOME.mkdir()
os.environ["USERPROFILE"] = str(HOME)
os.environ["HOME"] = str(HOME)

import claude_cli  # noqa: E402
import mcp_hub  # noqa: E402
import plan_accounts  # noqa: E402

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra) + "]") if extra and not cond else ""))
    if not cond:
        _fails.append(name)


name = mcp_hub.codex_profile_name() + ".config.toml"

# ---- 1. default: <home>/.codex ----
check("no CODEX_HOME: profile in <home>/.codex", mcp_hub.codex_profile_path() == HOME / ".codex" / name,
      mcp_hub.codex_profile_path())

# ---- 2. CODEX_HOME set: profile follows it ----
custom = TMP / "install" / "engines" / "data" / "codex-home"
os.environ["CODEX_HOME"] = str(custom)
check("CODEX_HOME set: profile in CODEX_HOME", mcp_hub.codex_profile_path() == custom / name,
      mcp_hub.codex_profile_path())
written = mcp_hub.codex_profile("full")
check("codex_profile() writes the file into CODEX_HOME", written and (custom / name).is_file())
check("nothing is written to ~/.codex any more", not (HOME / ".codex" / name).exists())
text = (custom / name).read_text(encoding="utf-8") if (custom / name).is_file() else ""
check("the written profile carries the hub entry", "[mcp_servers.javis]" in text)

# ---- 3. same folder as every Codex spawn and as the extra-account copy source ----
check("same folder as codex_env", Path(claude_cli.codex_env()["CODEX_HOME"]) == mcp_hub.codex_home_dir())
check("same folder as plan_accounts.default_home",
      plan_accounts.default_home("openai-oauth") == mcp_hub.codex_home_dir(),
      plan_accounts.default_home("openai-oauth"))
os.environ["CODEX_HOME"] = "  "
check("a blank CODEX_HOME is ignored", mcp_hub.codex_home_dir() == HOME / ".codex", mcp_hub.codex_home_dir())
os.environ.pop("CODEX_HOME", None)

print()
if _fails:
    print(f"{len(_fails)} FAILED")
    raise SystemExit(1)
print("all ok")
