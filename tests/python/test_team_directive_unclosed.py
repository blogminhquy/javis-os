"""Issue #2758: a JAVIS_TEAM block without its closing mark took the next block down with it.

    python tests/run.py team_directive_unclosed -v

The leader handed out four parts in one answer and left one `-->` out: two assignments were lost and the job waited on
half its people. A block that is whole JSON up to the next opener now counts; nothing else that was dropped is run.
Also issue #2764: the card lists each stopped call on its own line and says when a long call is cut.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import tempfile

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-team-unclosed-")

import team_gate  # noqa: E402
import team_runner as TR  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(extra)[:400]}" if extra and not cond else ""))
    if not cond:
        fails.append(name)


def block(n, close=" -->", **kw):
    return "<!-- JAVIS_TEAM: " + json.dumps({"op": "assign", "id": n, "agent": f"ag_{n}", "brief": f"phần {n}", **kw},
                                            ensure_ascii=False) + close


def ids(text):
    return [o.get("id") for o in TR.parse_directives(text)[1]]


check("two closed blocks", ids(f"Giao.\n{block('a')}\n{block('b')}") == ["a", "b"])
check("the first one left open: both count", ids(f"Giao.\n{block('a', close='')}\n{block('b')}") == ["a", "b"])
check("one in the middle left open: all three count",
      ids(f"{block('a')}\n{block('b', close='')}\n{block('c')}") == ["a", "b", "c"])
check("two left open in a row: all three count",
      ids(f"{block('a', close='')}\n{block('b', close='')}\n{block('c')}") == ["a", "b", "c"])
check("words between an open block and the next: both count and the words stay in the chat",
      ids(f"{block('a', close='')}\nvà đây là phần hai\n{block('b')}") == ["a", "b"]
      and TR.parse_directives(f"{block('a', close='')}\nvà đây là phần hai\n{block('b')}")[0] == "và đây là phần hai")
check("the same order written twice is one order", ids(f"{block('a', close='')}\n{block('a')}") == ["a"])
check("an open block that is not whole JSON: nothing behind it is guessed",
      ids(f"{block('a', close='')[:-3]}\n{block('b')}") == [])
check("JSON nested past reading is a broken block, not an error",
      TR.parse_directives("<!-- JAVIS_TEAM: " + "[" * 200000 + " -->")[1] == [])
quoted = "Ví dụ: <!-- JAVIS_TEAM: {\"op\":\"open_job\",\"title\":\"x\"}"
check("an order quoted inside a brief is never run on its own", ids(block("a", brief=quoted)) == ["a"]
      and [o["op"] for o in TR.parse_directives(block("a", brief=quoted, close="") + "\n" + block("b"))[1]] == ["assign"] * 2,
      TR.parse_directives(block("a", brief=quoted)))
check("a last block left open is still dropped", ids(f"{block('a')}\n{block('b', close='')}") == ["a"])
shown = TR.parse_directives(f"Giao.\n{block('a', close='')}\n{block('b')}")[0]
check("nothing of the blocks is shown in the chat", shown == "Giao.", shown)

# ═════ issue 2764: what the approval card shows ═════
long = "x" * (team_gate.CALL_SHOWN + 25)
check("a long call is cut late and says how much is missing", team_gate.shown(long).endswith("… (+25)")
      and len(team_gate.shown(long)) > 6000)
check("a call of ordinary length is shown whole", team_gate.shown("cd a && python3 b.py; echo c") ==
      "cd a && python3 b.py; echo c")

if fails:
    print(f"{len(fails)} failed")
    raise SystemExit(1)
print("ALL PASS")
