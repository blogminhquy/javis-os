"""Thinking blocks stay valid in the Anthropic tool loop after Javis trims old tool results.

    python tests/run.py anthropic_thinking_binding

Reports of 2026-12-02: the Anthropic API brain stopped calling tools a few rounds into a turn with
"Anthropic 400: messages.7.content.0: Invalid signature in thinking block. The block is bound to a different
conversation." On Claude Opus 5.5, Sonnet 5.5 and Fable 5.1 and later a thinking block is bound to everything before
it, and the tool loop trims old tool results in place once they outgrow the budget, an edit that invalidates every
later thinking block. The old rail for a 400 mentioning thinking only dropped the thinking settings and sent the same
history again, which failed the same way.

No network: engine.httpx.AsyncClient is replaced by a fake that records a deep copy of every request.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import copy
import json
import os
import sys
import tempfile

os.environ["JAVIS_API_STREAM_TOOLS"] = "0"
os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-thinkbind-"))
import engine  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra)[:600] + "]") if extra and not cond else ""))
    if not cond:
        fails.append(name)


class _Resp:
    def __init__(self, status, body="", data=None):
        self.status_code = status
        self.text = body if body else json.dumps(data or {})
        self._data = data
        self.headers = {}

    def json(self):
        return self._data if self._data is not None else json.loads(self.text or "{}")


class _Client:
    queue = []
    sent = []

    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def post(self, url, headers=None, json=None, **k):
        _Client.sent.append({"headers": dict(headers or {}), "json": copy.deepcopy(json or {})})
        nxt = _Client.queue.pop(0)
        return nxt(_Client.sent[-1]) if callable(nxt) else nxt


engine.httpx.AsyncClient = _Client


async def _fake_tool(route, name, args):
    return {"content": [{"type": "text", "text": "R" * 9000}]}


engine._call_tool_for_model = _fake_tool


def run(model, reasoning, script, compat=False):
    _Client.queue, _Client.sent = list(script), []
    msgs = [{"role": "system", "content": "sys"}, {"role": "user", "content": "do it"}]
    tools = [{"fn": "read", "description": "read", "schema": {"type": "object", "properties": {}}}]

    async def go():
        return [ev async for ev in engine.anthropic_chat_with_mcp("k", model, msgs, reasoning, tools, {}, compat=compat)]
    return asyncio.run(go()), _Client.sent


def tool_round(i):
    return _Resp(200, data={"stop_reason": "tool_use", "usage": {},
                            "content": [{"type": "thinking", "thinking": "plan %d" % i, "signature": "sig%d" % i},
                                        {"type": "tool_use", "id": "t%d" % i, "name": "read", "input": {"n": i}}]})


DONE = _Resp(200, data={"stop_reason": "end_turn", "usage": {}, "content": [{"type": "text", "text": "done"}]})
BOUND = ("messages.3.content.0: Invalid `signature` in `thinking` block. The block is bound to a different "
         "conversation. Remove the block, or set `thinking.block_binding.prefix_mismatch_behavior` to \"drop_block\". "
         "That setting requires the `thinking-binding-controls-2026-08-01` value in the `anthropic-beta` header.")


def thinking_blocks(req):
    return [b for m in req["json"]["messages"] if m["role"] == "assistant" and isinstance(m["content"], list)
            for b in m["content"] if b.get("type") in ("thinking", "redacted_thinking")]


# 1. Helpers.
p = {"thinking": {"type": "adaptive", "display": "summarized"}}
beta = engine._anthropic_thinking_binding(p, "claude-opus-5-5", False)
check("adaptive thinking asks the API to drop bound blocks, with the beta",
      beta == "thinking-binding-controls-2026-08-01"
      and p["thinking"] == {"type": "adaptive", "display": "summarized",
                            "block_binding": {"prefix_mismatch_behavior": "drop_block"}}, p)
p = {}
check("a model that always thinks gets drop_block even with Effort off",
      engine._anthropic_thinking_binding(p, "claude-sonnet-5-5", False)
      and p["thinking"] == {"type": "adaptive", "block_binding": {"prefix_mismatch_behavior": "drop_block"}}, p)
p = {}
check("a model that does not think unless asked is left alone",
      engine._anthropic_thinking_binding(p, "claude-opus-4-8", False) == "" and p == {}, p)
p = {"thinking": {"type": "enabled", "budget_tokens": 6000}}
check("extended thinking with budget_tokens is left alone (no model takes block_binding with it)",
      engine._anthropic_thinking_binding(p, "claude-haiku-4-5", False) == "" and "block_binding" not in p["thinking"], p)
p = {"thinking": {"type": "adaptive"}}
check("a gateway is left alone (it may not know the beta)",
      engine._anthropic_thinking_binding(p, "claude-opus-5-5", True) == "" and p == {"thinking": {"type": "adaptive"}}, p)
check("the beta joins Fast mode's instead of replacing it",
      engine._with_beta({"anthropic-beta": "fast-mode-2026-02-01"}, "x")["anthropic-beta"] == "fast-mode-2026-02-01,x")
check("the 400 from the reports is recognised", engine._thinking_bound_elsewhere(400, BOUND))
check("an unrelated 400 is not", not engine._thinking_bound_elsewhere(400, "max_tokens: must be at most 128000"))
conv = [{"role": "user", "content": "x"},
        {"role": "assistant", "content": [{"type": "thinking", "thinking": "a", "signature": "s"},
                                          {"type": "redacted_thinking", "data": "d"},
                                          {"type": "text", "text": "t"}, {"type": "tool_use", "id": "1"}]}]
check("stripping keeps text and tool_use, removes both thinking kinds",
      engine._strip_thinking(conv) == 2 and [b["type"] for b in conv[1]["content"]] == ["text", "tool_use"], conv)
check("Haiku 5.5 uses adaptive thinking, not budget_tokens (a 400 on it)",
      engine._anthropic_reasoning("claude-haiku-5-5", "high")["thinking"]["type"] == "adaptive")

# 2. The tool loop on Anthropic's API: every round carries drop_block and the beta, thinking replayed verbatim.
ev, sent = run("claude-opus-5-5", "high", [tool_round(1), tool_round(2), DONE])
check("every round asks for drop_block with the beta header",
      len(sent) == 3 and all(r["json"]["thinking"].get("block_binding") == {"prefix_mismatch_behavior": "drop_block"}
                             and "thinking-binding-controls-2026-08-01" in r["headers"].get("anthropic-beta", "")
                             for r in sent), sent)
check("thinking blocks go back verbatim", [b["signature"] for b in thinking_blocks(sent[2])] == ["sig1", "sig2"], sent[2])
check("the turn finishes", any(e.get("type") == "text" and e.get("content") == "done" for e in ev), ev)

# 3. Where the API still answers 400 for a bound block (a gateway): strip thinking, send the round again once.
# The fake API answers like the real one: 400 while a bound thinking block is still in the history.
ev, sent = run("claude-opus-5-5", "high", [tool_round(1), tool_round(2), _Resp(400, BOUND),
                                           lambda req: _Resp(400, BOUND) if thinking_blocks(req) else DONE], compat=True)
check("a gateway request carries no block_binding and no beta",
      all("block_binding" not in r["json"].get("thinking", {}) and "anthropic-beta" not in r["headers"] for r in sent),
      sent)
check("after the 400 the round goes again without any thinking block, other blocks intact",
      len(sent) == 4 and thinking_blocks(sent[2]) and not thinking_blocks(sent[3])
      and [b["type"] for b in sent[3]["json"]["messages"][1]["content"]] == ["tool_use"], [len(sent)])
check("thinking settings stay on for the retried round (Opus 5.5 cannot turn thinking off)",
      sent[3]["json"].get("thinking", {}).get("type") == "adaptive", sent[3]["json"].get("thinking"))
check("the turn finishes instead of showing the 400", any(e.get("content") == "done" for e in ev)
      and not any(e.get("type") == "error" for e in ev), ev)

# 4. An endpoint that refuses block_binding: drop it for the rest of the process, the turn goes on.
engine._THINKING_BINDING_OFF.clear()
ev, sent = run("claude-opus-5-5", "high",
               [_Resp(400, "thinking.block_binding: Extra inputs are not permitted"), DONE])
check("a refused block_binding is sent again without it and the turn finishes",
      len(sent) == 2 and "block_binding" in sent[0]["json"]["thinking"] and "block_binding" not in sent[1]["json"]["thinking"]
      and "anthropic-beta" not in sent[1]["headers"] and any(e.get("content") == "done" for e in ev), sent)
engine._THINKING_BINDING_OFF.clear()

# 5. The edit that caused it: a trim of old tool results really changes an earlier turn.
conv = [{"role": "user", "content": "q"}]
for i in range(8):
    conv.append({"role": "assistant", "content": [{"type": "tool_use", "id": str(i)}]})
    conv.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": str(i), "content": "x" * 60000}]})
before = copy.deepcopy(conv)
check("the trim edits earlier turns (why later thinking blocks lose their binding)",
      engine._gon_ket_qua_cu(conv) > 0 and conv[2] != before[2])

if fails:
    print("\nFAIL - test_anthropic_thinking_binding: %d" % len(fails))
    sys.exit(1)
print("\nOK - test_anthropic_thinking_binding: all pass")
