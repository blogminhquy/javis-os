"""A customer bot never sends the line its model wrote right before a tool call (issue #2255).

    python tests/run.py bot_tool_lead_in      (NO network, fake engines)

A model often writes "Để em kiểm tra lịch còn trống ạ.", calls a tool, then answers. Claude Code, Grok Build and
Antigravity stream every text block of the turn, and a customer bot joined them all, so the customer got the lead-in
glued to the answer. Codex already left it out (test_codex_lead_in.py); API engines send only the last round's text.

This file guards, through the real assembly of a bot turn (`main._tg_answer_engine`):
  1. the rule (`turn_lead_in.TurnText`), the same as Codex's;
  2. a bot with tools below "full" on Claude Code (`_bot_tra_loi_co_tool` -> `_claude_sub_stream_tools` ->
     `_claude_sub_doc` -> `_bot_doc_stream`): the reply and the bot's history have no lead-in;
  3. a bot at "full" on Grok Build, Antigravity and Claude Code (the owner's engine branches): no lead-in;
  4. the owner's own chat keeps the whole text, and a turn without a tool call is unchanged.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import sys
import tempfile

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-lead-in-")
os.environ["BRAINS_DIR"] = tempfile.mkdtemp(prefix="javis-lead-in-brains-")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import claude_cli  # noqa: E402
import turn_lead_in  # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else f"  [{str(detail)[:300]}]"))
    if not cond:
        _fails.append(name)


LEAD = "Để em kiểm tra lịch còn trống ạ."
ANSWER = "Dạ chiều mai 15h còn trống ạ. Anh muốn em giữ chỗ không ạ?"


def turn_of(*items):
    t = turn_lead_in.TurnText()
    for it in items:
        if it is None:
            t.step()
        else:
            t.add(it)
    return t


# ============================================================
# 1. The rule
# ============================================================
check("the bound is Codex's", turn_lead_in.LEAD_IN_MAX == claude_cli.CODEX_LEAD_IN_MAX)
check("a lead-in before a tool call is left out", turn_of(LEAD, None, "\n\n", ANSWER).answer() == ANSWER,
      turn_of(LEAD, None, "\n\n", ANSWER).answer())
check("two lead-ins around two tool calls are left out",
      turn_of("Em xem ạ.", None, "Em xem tiếp ạ.", None, ANSWER).answer() == ANSWER)
check("a turn without a tool call is returned exactly as it came",
      turn_of("Dạ ", "còn ạ.\n").answer() == "Dạ còn ạ.\n")
long_text = "Dạ. " + "x" * (turn_lead_in.LEAD_IN_MAX + 5)
check("long text before a tool call is content, kept",
      turn_of(long_text, None, "Đã lưu.").answer() == long_text + "Đã lưu.")
check("lead-ins only (the turn ended on a tool call): all kept", turn_of(LEAD, None).answer() == LEAD)
check("an engine's own final built from the same pieces gets the same cut, its added tail kept",
      turn_of(LEAD, None, "\n\n" + ANSWER).answer(LEAD + "\n\n" + ANSWER + "\n\n(note)") == ANSWER + "\n\n(note)")
check("a final that is not that text (Claude Code's last message) is kept as it is",
      turn_of(LEAD, None, "\n\n" + ANSWER).answer(ANSWER) == ANSWER)
check("nothing streamed: the final as it is", turn_lead_in.TurnText().answer("Dạ") == "Dạ")

# ============================================================
# 2 and 3. Real bot turns
# ============================================================
import chatbot_runtime  # noqa: E402

chatbot_runtime.wire(answer=None, brain_root=lambda b: tempfile.gettempdir(),
                     read_agent=lambda brain, slug: ({"name": "Sales", "role": "Books slots."}, "Be brief."))
import main  # noqa: E402

main.context_compiler.dong_ho_ngan = lambda *a, **k: "[CLOCK]"
BOT = {"id": "bot_l", "name": "Shop bot", "brain": "brain-bot", "channel": "zalo",
       "agent": {"brain": "brain", "slug": "sales"}, "_tai_lieu": {"co": False, "khoi": "", "nguon": []}}

# What each fake engine sends this turn, in its own event shape.
CLAUDE_EVENTS = [{"type": "text", "content": LEAD},
                 {"type": "tool_call", "name": "mcp__javis__javis_calendar", "input": {}},
                 {"type": "tool_result", "content": "15h free"},
                 {"type": "text", "content": "\n\n" + ANSWER},
                 {"type": "final", "content": ANSWER, "tokens_in": 9, "tokens_out": 4}]
CLI_EVENTS = [{"type": "delta", "content": LEAD},
              {"type": "tool_call", "name": "calendar", "input": {}},
              {"type": "tool_result", "content": "15h free"},
              {"type": "delta", "content": "\n\n" + ANSWER},
              {"type": "final", "content": LEAD + "\n\n" + ANSWER}]
EVENTS = {"events": CLAUDE_EVENTS}


class FakeEngine:
    def __init__(self, *a, **kw):
        self.session_id = None
        self.cwd = kw.get("cwd")
        self.model = kw.get("model")
        self.instructions = kw.get("instructions", "")
        self.system_prompt = kw.get("system_prompt", "")
        self.tag = kw.get("tag", "")
        self.extra_config = []
        self.effort = None

    def _options(self, *a, **k):
        return type("Opts", (), {})()

    def is_available(self):
        return True

    async def query(self, prompt):
        for ev in EVENTS["events"]:
            yield dict(ev)


async def _tools(mode, **kw):
    return [{"name": "javis_calendar", "description": "", "inputSchema": {"type": "object"}}], {"javis_calendar": "x"}


main.claude_engine = lambda **kw: FakeEngine(**kw)
main.grok_cli.GrokCLI = FakeEngine
main.antigravity_cli.AntigravityCLI = FakeEngine
main.mcp_hub.discover_all = _tools
main.claude_warm.cold_query = lambda cli, prompt: cli.query(prompt)
for _f in ("_apply_grok_hub", "_apply_antigravity_hub", "_apply_mcp", "_plan_account_apply"):
    setattr(main, _f, lambda *a, **kw: None)


def run(prov, level, events, bot=True, sess=None):
    EVENTS["events"] = events
    sess = sess if sess is not None else {"last": None, "sent": set(), "or": None, "cli": None}
    b = {**BOT, "muc_quyen": level} if bot else None
    kind = "cli" if prov in ("anthropic-cli", "grok-cli", "antigravity-cli") else "api"
    out = asyncio.run(main._tg_answer_engine(
        "chiều mai còn lịch không?", {"chat_id": "c1", "chat_type": "private", "user_id": "u1"}, None,
        chat_id="c1", sess=sess, brain="brain-bot", mcfg={}, prov=prov, kind=kind, api_key="", api_model="",
        bot=b))
    return out, sess


# 2. A bot with tools below "full", on Claude Code
for level in ("auto", "read_docs"):
    out, sess = run("anthropic-cli", level, CLAUDE_EVENTS)
    text = out.get("text") if isinstance(out, dict) else out
    check(f"CANARY: Claude Code bot at '{level}': the customer gets the answer only", text == ANSWER, text)
    hist = sess.get("bot") or [{}]
    check(f"Claude Code bot at '{level}': the bot's history keeps the answer only",
          hist[-1].get("content") == ANSWER, hist[-1])

# 3. A bot at "full", on the owner's engine branches
for prov in ("grok-cli", "antigravity-cli"):
    out, _ = run(prov, "full", CLI_EVENTS)
    text = out.get("text") if isinstance(out, dict) else out
    check(f"CANARY: {prov} bot at 'full': the customer gets the answer only", text == ANSWER, text)
out, _ = run("anthropic-cli", "full", CLAUDE_EVENTS)
check("Claude Code bot at 'full': its final (the last message) is the reply",
      isinstance(out, dict) and out.get("text") == ANSWER, out)
out, _ = run("anthropic-cli", "full", CLAUDE_EVENTS[:-1])
check("Claude Code bot at 'full', no final event: the streamed fallback has no lead-in",
      isinstance(out, dict) and out.get("text") == ANSWER, out)

# 4. The owner's own chat and a turn without a tool call
out, _ = run("grok-cli", "", CLI_EVENTS, bot=False)
check("the owner's own chat keeps the whole text", isinstance(out, dict) and out.get("text") == LEAD + "\n\n" + ANSWER,
      out)
plain = [{"type": "delta", "content": "Dạ còn ạ."}, {"type": "final", "content": "Dạ còn ạ."}]
out, _ = run("grok-cli", "full", plain)
check("a full bot turn without a tool call is unchanged", isinstance(out, dict) and out.get("text") == "Dạ còn ạ.", out)

print()
if _fails:
    print(f"FAIL - {len(_fails)} check(s) failed")
    sys.exit(1)
print("ALL PASS")
