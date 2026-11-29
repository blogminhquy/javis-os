"""How long a Gate call waits for Javis, and how long the outside AI is told to keep waiting (#1924).

    python tests/run.py gate_wait      (no network)

Owner 29/11/2026: ChatGPT stopped waiting after about 10 minutes, so the owner had to ask it to "check Javis results".
The default wait of one call went from 25 to 45 seconds (fewer calls to sit through a long task), the advice from
10 to 20 minutes. The ceiling of one call stays under the ~60 s many MCP HTTP clients allow.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import tempfile

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-gate-wait-"))

import chat_bridge as CB  # noqa: E402

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra) + "]") if extra and not cond else ""))
    if not cond:
        _fails.append(name)


check("one call waits 45 s by default", CB.DEFAULT_WAIT_S == 45, CB.DEFAULT_WAIT_S)
check("the default never exceeds the ceiling", CB.DEFAULT_WAIT_S <= CB.MAX_WAIT_S)
check("the ceiling stays under the ~60 s MCP clients allow one call", CB.MAX_WAIT_S < 60, CB.MAX_WAIT_S)
check("the outside AI is told to keep waiting about 20 minutes", CB.ADVISED_WAIT_S == 1200, CB.ADVISED_WAIT_S)
descriptions = " ".join(str(t.get("description", "")) + str(t.get("schema", "")) for t in CB.TOOLS.values())
check("the tool descriptions carry the new numbers", "default 45" in descriptions and "20 minutes" in descriptions)

print()
if _fails:
    print(f"{len(_fails)} FAILED")
    raise SystemExit(1)
print("all ok")
