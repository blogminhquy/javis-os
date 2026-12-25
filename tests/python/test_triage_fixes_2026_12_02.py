"""The small bugs confirmed when the open issues were triaged on 2026-12-02, one check group per issue.

    python tests/run.py triage_fixes_2026_12_02

#2058 a scheduled job's hub file tools wrote in the brain of the last chat; #1981 a code loop at Full access could not
write under Javis/; #1953 javis_query refused a long text inside a stored JSON result; #2059 the model-change notice had
no number to undo it with, and a skipped model was blamed for a run; #2036 a customer bot did not know the time; #2049
the inbox draft was squeezed by the phone keyboard; #2061 the memory receipt listed other chats' memories and the Tasks
page threw after leaving it during an undo countdown. #2052 has its own checks in test_cai_windows.py.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import tempfile
import time
import types
from pathlib import Path

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-triage-fixes-"))

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(extra)[:400]}" if extra and not cond else ""))
    if not cond:
        fails.append(name)


MAIN_SRC = (SERVER / "main.py").read_text(encoding="utf-8")

# ---- #2058: the run's brain goes to the hub, so its file tools stay in that brain.
import main  # noqa: E402
import mcp_hub  # noqa: E402

brain = Path(tempfile.mkdtemp(prefix="javis-triage-brain-")).resolve()
saved = (main._hub_enabled, mcp_hub._has_connections)
try:
    main._hub_enabled = lambda: True
    mcp_hub._has_connections = lambda: True
    cli = types.SimpleNamespace()
    main._apply_mcp(cli, "full", brain=str(brain))
    cfg = json.loads(Path(cli.mcp_config).read_text(encoding="utf-8")) if getattr(cli, "mcp_config", None) else {}
    hdr = ((cfg.get("mcpServers") or {}).get("javis") or {}).get("headers") or {}
    check("#2058: the hub config of a run names that run's brain", hdr.get("X-Javis-Vault") == str(brain), hdr)
finally:
    main._hub_enabled, mcp_hub._has_connections = saved

# ---- #1981: a code loop carries its level, so Full access may write.
import claude_write_scope_hook as scope  # noqa: E402

eng = types.SimpleNamespace(allowed_tools=["Read", "Write", "Bash"], team_gate=None, javis_mode="full")
check("#1981: a code loop at Full access is not restricted", scope.restricted(eng) is False)
eng.javis_mode = "auto"
check("#1981: the same loop at auto still is", scope.restricted(eng) is True)
si = (SERVER / "self_improve.py").read_text(encoding="utf-8")
check("#1981: the code branch sets the level (verify stays read-only)",
      'cli.javis_mode = "suggest" if for_verify else mode' in si)

# ---- #1953: a path to one long text or an object is read, not refused.
import tool_result_query as q  # noqa: E402

doc = json.dumps({"status": "done", "answer": "line one\nline two " + "x" * 3000, "meta": {"sources": 3}, "n": 7})
got = q.load(doc, "/answer")
check("#1953: a text at the path reads as text", got["kind"] == "text" and got["text"].startswith("line one"), got.get("kind"))
got = q.load(doc, "/meta")
check("#1953: an object at the path reads as a document", got["kind"] == "document" and got["data"] == {"sources": 3})
try:
    q.load(doc, "/n")
    refused = ""
except q.QueryError as e:
    refused = str(e)
check("#1953: a single number says what it is", "int" in refused and "7" in refused, refused)

# ---- #2059: the notice is sent after the write gave the change its id; a skipped model is not blamed.
import job_scorecard as js  # noqa: E402

seen = {}


async def run_persist():
    box = {}

    def write(c):
        time.sleep(0.05)
        box["id"] = 42

    def after():
        seen["id"] = box.get("id")
    js._persist(write, after=after)
    for _ in range(100):
        if "id" in seen:
            break
        await asyncio.sleep(0.02)

asyncio.run(run_persist())
check("#2059: the notice runs after the write (it carries the change's number)", seen.get("id") == 42, seen)
js_src = (SERVER / "job_scorecard.py").read_text(encoding="utf-8")
check("#2059: another link answering blames the model only when the chosen one failed",
      'outcome, cause = "fail", (r.link_cause or CAUSE_OTHER)' in js_src)

# ---- #2036: a customer bot's message carries the time.
check("#2036: a narrow bot turn gets the clock line", "_clock = _turn_block + context_compiler.dong_ho_ngan()" in MAIN_SRC
      and MAIN_SRC.count("clock=_clock)") == 2)
hist = [{"role": "user", "content": "Hi"}, {"role": "assistant", "content": "Hello"}, {"role": "user", "content": "Giờ?"}]
sent_now = main._bot_turn_messages(hist, main._bot_with_clock("[10:00]", "Giờ?"), None)
check("#2036: the clock rides on this turn's message only", sent_now[-1]["content"] == "[10:00]\nGiờ?"
      and sent_now[:-1] == hist[:-1], sent_now)
check("#2036: the stored history keeps the customer's words (the inbox match needs them)", hist[-1]["content"] == "Giờ?")
check("#2036: no clock given, the message is unchanged", main._bot_with_clock("", "x") == "x")
import context_compiler  # noqa: E402
line = context_compiler.dong_ho_ngan()
check("#2036: the clock line names hour and date", line.startswith("[") and time.strftime("%Y") in line, line)

# ---- #2049: room for the draft while the phone keyboard is up.
css = (ROOT / "dashboard/inbox-v5.css").read_text(encoding="utf-8")
js_chat = (ROOT / "dashboard/inbox-agent-chat.js").read_text(encoding="utf-8")
check("#2049: chips, composer and footer step aside while a draft is edited with the keyboard up",
      "body.kb-open .ht-info.ag-on:has(.ag-edit:focus) .ag-compose" in css)
check("#2049: the draft's buttons are scrolled into view", 'addEventListener("focusin"' in js_chat
      and ".ag-sendc, .ag-copy" in js_chat)

# ---- #2061: the memory receipt lists this turn's memories only.
import memory_receipt as mr  # noqa: E402

mem = Path(tempfile.mkdtemp(prefix="javis-triage-mem-"))
(mem / "facts").mkdir()
(mem / "facts" / "old.md").write_text("---\ntype: user\n---\nAlready there.\n", encoding="utf-8")
snap = mr.snapshot(str(mem))
time.sleep(0.02)
(mem / "facts" / "mine.md").write_text("---\ntype: user\nsource: chat 2026-12-02 (abcd1234)\n---\nMine.\n", encoding="utf-8")
(mem / "facts" / "other.md").write_text("---\ntype: user\nsource: chat 2026-12-02 (zzzz9999)\n---\nOther chat.\n",
                                        encoding="utf-8")
(mem / "facts" / "nosource.md").write_text("---\ntype: user\n---\nNo source yet.\n", encoding="utf-8")
slugs = {x["slug"] for x in mr.facts_diff(snap, str(mem), "abcd1234-5678")}
check("#2061: another chat's new memory is left out of this turn's receipt", "other" not in slugs, slugs)
check("#2061: this chat's memory and one with no source yet are listed", {"mine", "nosource"} <= slugs, slugs)
check("#2061: without a chat id nothing is filtered (old callers)",
      "other" in {x["slug"] for x in mr.facts_diff(snap, str(mem))})
check("#2061: the turn passes its chat id", "memory_receipt.facts_diff, _mem_snap, _brain_memory_dir(brain), conv_sid"
      in MAIN_SRC)

tasks_js = (ROOT / "dashboard/tasks.js").read_text(encoding="utf-8")
check("#2061: an undo countdown keeps its own page state and stops drawing once the page is gone",
      "var st = S;" in tasks_js and "if (S !== st) return;" in tasks_js and "delete st.hidden[id]" in tasks_js)

if fails:
    print(f"\nFAIL - test_triage_fixes_2026_12_02: {len(fails)}")
    raise SystemExit(1)
print("\nOK - test_triage_fixes_2026_12_02: all pass")
