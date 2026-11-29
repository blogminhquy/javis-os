"""Tailscale's macOS app binary answers as a CLI under launchd (#1921).

    python tests/run.py tailscale_be_cli      (no network)

Report 2026-11-28 (macOS, Javis as LaunchAgent): Remote access showed "Tailscale not signed in or stopped" while
Tailscale.app was running. With no `tailscale` on PATH Javis falls back to
/Applications/Tailscale.app/Contents/MacOS/Tailscale, which only acts as the CLI from a terminal or with
TAILSCALE_BE_CLI=1; under launchd it tried to start the GUI and printed no JSON.

Checks, with a fake binary that behaves like the app (JSON only when TAILSCALE_BE_CLI=1):
  1. tailscale_info reads the real state even though the server's environment lacks the variable.
  2. The server's own environment is not changed.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-ts-be-cli-"))
os.environ.pop("TAILSCALE_BE_CLI", None)

import remote_tunnel as rt  # noqa: E402

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra) + "]") if extra and not cond else ""))
    if not cond:
        _fails.append(name)


work = Path(tempfile.mkdtemp(prefix="javis-ts-app-"))
fake = work / "Tailscale"
fake.write_text(f"""#!{sys.executable}
import json, os, sys
if os.environ.get("TAILSCALE_BE_CLI") != "1":
    print("The Tailscale GUI failed to start: The operation couldn't be completed. (Tailscale.CLIError error 3.)")
    sys.exit(1)
print(json.dumps({{"BackendState": "Running",
                  "Self": {{"DNSName": "mac.tail1234.ts.net.", "TailscaleIPs": ["100.64.0.7"]}}}}))
""")
fake.chmod(0o755)

if os.name == "nt":
    print("skip: the fake binary needs a POSIX shebang")
else:
    info = rt.tailscale_info(str(fake))
    check("the app binary answers as the CLI: backend Running", info.get("backend") == "Running", info)
    check("DNS name and IP read", info.get("dns_name") == "mac.tail1234.ts.net" and info.get("ip") == "100.64.0.7",
          info)
    check("the server's own environment is untouched", "TAILSCALE_BE_CLI" not in os.environ)

print()
if _fails:
    print(f"{len(_fails)} FAILED")
    raise SystemExit(1)
print("all ok")
