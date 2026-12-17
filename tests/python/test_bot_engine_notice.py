"""A customer bot never sends an engine notice as its reply (issue #2481).

    python tests/run.py bot_engine_notice      (NO network, fake engines)

The API tool loops end a turn they had to stop with a notice written into the answer: the loop guard ("kẹt vòng lặp",
`engine._loi_ket_vong`), the tool-round limit (`engine._het_vong_msg`), and the plain streams a reply cut off at max
tokens, refused or filtered. Those notices are for the owner. A customer bot sent them to customers as its answer,
with an empty `loi`, so nobody on staff heard of it.

This file guards:
  1. engine: every such notice carries a machine-readable `notice` field (no wording match), and the loop guard logs
     the repeated tool and the round;
  2. a customer bot at every level ("suggest", "read_docs", "auto", "full") turns a notice, alone or after partial text,
     in Vietnamese or English, into a failed turn: `_tg_answer_engine` returns the error string (which
     `chatbot_runtime` holds back from the customer, writes to `loi` and rings the on-duty person for), and a tool turn
     is not answered again without its tools;
  3. the owner's own chat still shows the notice.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import re
import sys
import tempfile

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-notice-")
os.environ["BRAINS_DIR"] = tempfile.mkdtemp(prefix="javis-notice-brains-")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import engine  # noqa: E402
import localefmt  # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else f"  [{str(detail)[:300]}]"))
    if not cond:
        _fails.append(name)


# ============================================================
# 1. The engine marks its notices
# ============================================================
esrc = (SERVER / "engine.py").read_text(encoding="utf-8")
check("no loop-guard notice is yielded as plain text",
      not re.search(r'"type":\s*"text",\s*"content":\s*_loi_ket_vong\(\)', esrc))
check("no tool-round notice is yielded as plain text",
      not re.search(r'"type":\s*"text",\s*"content":\s*_het_vong_msg\(\)', esrc))
check("the three tool loops stop through the marked loop notice", esrc.count("yield stuck_loop_notice(") == 3,
      esrc.count("yield stuck_loop_notice("))
check("the three tool loops end on the marked round notice",
      esrc.count("yield notice_event(NOTICE_ROUNDS_USED, _het_vong_msg())") == 3)
check("a reply cut off (max tokens, refusal, filter) is marked in both plain streams",
      esrc.count("yield notice_event(NOTICE_CUT_OFF,") == 2)
check("no other appended stop note is plain text",
      not re.search(r'yield \{"type": "text", "content": "\\n\\n" \+ notes\.get', esrc))

g = engine._LapGuard()
for _ in range(5):
    g.ghi([("javis_docs_read", '{"path":"a.md"}')], ["same"])
ev = engine.stuck_loop_notice(g, 7, "OpenAI")
check("the loop notice is a text event with its mark", ev.get("type") == "text" and ev.get("notice") == "loop_stuck", ev)
check("the loop notice names the repeated tool and the round",
      "javis_docs_read" in ev.get("detail", "") and "round 7" in ev.get("detail", ""), ev.get("detail"))
check("the loop notice keeps its words for the owner", ev.get("content") == engine._loi_ket_vong())
g2 = engine._LapGuard()
for _ in range(4):
    g2.ghi([("a", "{}")], ["x"])
    g2.ghi([("b", "{}")], ["y"])
tok = localefmt.dat_ngon_ngu_yeu_cau("en")
check("the English loop notice is English", "stuck in a loop" in engine._loi_ket_vong())
localefmt.bo_ngon_ngu_yeu_cau(tok)
check("a cycle of calls is described by every tool in it", g2.ket() and g2.describe().startswith("a, b"), g2.describe())

# ============================================================
# 2 and 3. Real bot turns
# ============================================================
import chatbot_runtime  # noqa: E402

chatbot_runtime.wire(answer=None, brain_root=lambda b: tempfile.gettempdir(),
                     read_agent=lambda brain, slug: ({"name": "Sales", "role": "Books slots."}, "Be brief."))
import main  # noqa: E402

main.context_compiler.dong_ho_ngan = lambda *a, **k: "[CLOCK]"
BOT = {"id": "bot_n", "name": "Shop bot", "brain": "brain-bot", "channel": "zalo",
       "agent": {"brain": "brain", "slug": "sales"}, "_tai_lieu": {"co": False, "khoi": "", "nguon": []}}
PARTIAL = "Dạ để em xem mẫu VC-017 ạ."
CALLS = {"plain": 0, "tools": 0, "mcp": 0}
EVENTS = {"events": []}


def notices():
    """Each notice in both languages, as the engine yields it."""
    out = []
    for lang in ("vi", "en"):
        tok = localefmt.dat_ngon_ngu_yeu_cau(lang)
        out.append((f"loop {lang}", engine.notice_event(engine.NOTICE_LOOP_STUCK, engine._loi_ket_vong(),
                                                        detail="javis_docs_read (same call 5 times in a row), round 6")))
        out.append((f"rounds {lang}", engine.notice_event(engine.NOTICE_ROUNDS_USED, engine._het_vong_msg())))
        localefmt.bo_ngon_ngu_yeu_cau(tok)
    out.append(("cut off", engine.notice_event(engine.NOTICE_CUT_OFF, "\n\n⚠️ The reply was cut off at max_tokens.",
                                               detail="finish_reason=length")))
    return out


async def _stream():
    yield {"type": "meta", "model": "m"}
    for ev in EVENTS["events"]:
        yield dict(ev)


def _plain(*a, **k):
    CALLS["plain"] += 1
    return _stream()


def _with_tools(*a, **k):
    CALLS["tools"] += 1
    return _stream()


async def _mcp(*a, **k):
    CALLS["mcp"] += 1
    return _stream()


async def _tools(mode, **kw):
    return [{"name": "javis_docs_read", "description": "", "inputSchema": {"type": "object"}}], {"javis_docs_read": "x"}


main._api_stream = _plain
main._bot_stream_co_tool = _with_tools
main._api_stream_mcp = _mcp
main.mcp_hub.discover_all = _tools


def run(level, events, bot=True):
    EVENTS["events"] = events
    for k in CALLS:
        CALLS[k] = 0
    sess = {"last": None, "sent": set(), "or": None, "cli": None}
    b = {**BOT, "muc_quyen": level} if bot else None
    return asyncio.run(main._tg_answer_engine(
        "mẫu VC-017 còn không?", {"chat_id": "c1", "chat_type": "private", "user_id": "u1"}, None,
        chat_id="c1", sess=sess, brain="brain-bot", mcfg={}, prov="openai", kind="api", api_key="k",
        api_model="gpt-x", bot=b)), sess


for level in ("suggest", "read_docs", "auto", "full"):
    for name, nev in notices():
        for lead in ("", PARTIAL):
            evs = ([{"type": "text", "content": lead}] if lead else []) + (
                [{"type": "tool_call", "name": "javis_docs_read", "input": {}}] if level != "suggest" else []) + [nev]
            out, sess = run(level, evs)
            where = f"bot at '{level}', {name}{', after partial text' if lead else ''}"
            check(f"CANARY: {where}: a failed turn, nothing to send", isinstance(out, str) and out.startswith("⚠"), out)
            check(f"{where}: the notice is the turn's error", isinstance(out, str) and nev["content"].strip()[:30].lstrip(
                "⚠️ ") in out, out)
            if nev.get("detail"):
                check(f"{where}: the error carries the trace detail", isinstance(out, str) and nev["detail"] in out, out)
            if level in ("read_docs", "auto"):
                check(f"{where}: not answered again without tools", CALLS["plain"] == 0, CALLS)
            hist = sess.get("bot") or []
            check(f"{where}: the bot's history keeps no notice",
                  not any("⚠" in str(m.get("content")) for m in hist if m.get("role") == "assistant"), hist)

# A turn with no notice is untouched.
out, _ = run("auto", [{"type": "tool_call", "name": "javis_docs_read", "input": {}},
                      {"type": "text", "content": "Dạ còn ạ."}])
check("a bot turn without a notice answers as before", isinstance(out, dict) and out.get("text") == "Dạ còn ạ.", out)

# The owner's own chat keeps showing the notice.
nev = engine.notice_event(engine.NOTICE_LOOP_STUCK, engine._loi_ket_vong(), detail="x, round 6")
out, _ = run("", [{"type": "text", "content": PARTIAL}, nev], bot=False)
text = out.get("text") if isinstance(out, dict) else out
check("the owner's own chat shows the partial text and the notice",
      isinstance(out, dict) and PARTIAL in text and "⚠" in text, out)

print()
if _fails:
    print(f"FAIL - {len(_fails)} check(s) failed")
    sys.exit(1)
print("ALL PASS")
