"""A Gemini model Google has retired is never asked for again (2026-12-27).

    python tests/run.py gemini_retired_models

`gemini-2.5-flash` was the default of the Gemini card, of the voice call on OpenRouter and of the Gemini ear, typed out in
seven files. Google retired it on 2026-12-01: its own API answers with the successor, OpenRouter has no provider left and
the turn fails. This test keeps the default in one place, moves saved names on from their last day, and leaves every
model that is still served, and every other vendor's model, alone.
"""
from _paths import SERVER  # noqa: E402,F401
import ast
import asyncio
import os
import re
import sys
import tempfile

os.environ["JAVIS_API_STREAM_TOOLS"] = "0"   # the tool loop on its non-stream path: one POST per round
os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-gemini-retired-"))

import engine  # noqa: E402
import gemini_models as gm  # noqa: E402
import config as cfgmod  # noqa: E402
import main  # noqa: E402
import stt  # noqa: E402
import stt_models  # noqa: E402
import transcript_fix  # noqa: E402
import usage_parsers  # noqa: E402
import voice_brain  # noqa: E402

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{extra}]" if not cond and extra != "" else ""))
    if not cond:
        _fails.append(name)


NOW = "2026-12-27"

# ---- 1. names ----
for old, new in (("gemini-2.5-flash", "gemini-3.5-flash-lite"), ("gemini-2.5-pro", "gemini-3.8-flash"),
                 ("gemini-2.0-flash", "gemini-3.5-flash-lite"), ("gemini-2.0-flash-001", "gemini-3.5-flash-lite"),
                 ("GEMINI-2.5-FLASH", "gemini-3.5-flash-lite"), ("models/gemini-2.5-flash", "models/gemini-3.5-flash-lite"),
                 ("google/gemini-2.5-flash", "google/gemini-3.5-flash-lite"),
                 ("google/gemini-2.0-flash-001", "google/gemini-3.5-flash-lite"), ("gemini-4-argon", "gemini-4-carbon")):
    check(f"retired: {old} -> {new}", gm.current_model(old, today=NOW) == new, gm.current_model(old, today=NOW))
for keep in ("gemini-2.5-flash-lite", "google/gemini-2.5-flash-lite", "gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-4-carbon",
             "gemini-flash-latest", "gemma-3-27b-it", "openai/gpt-4o-mini", "anthropic/claude-3.5-sonnet",
             "someone/gemini-2.5-flash", "deepseek/deepseek-chat", "google/gemini-2.5-flash:free"):
    check(f"still served or not ours, kept as picked: {keep}", gm.current_model(keep, today=NOW) == keep, gm.current_model(keep, today=NOW))
check("the day before its last day a model is still the one the owner picked",
      gm.current_model("gemini-2.5-flash", today="2026-11-30") == "gemini-2.5-flash"
      and gm.current_model("gemini-2.5-flash", today="2026-12-01") == gm.DEFAULT_MODEL)
check("an empty name runs the default handed over", gm.current_model("") == gm.DEFAULT_MODEL and gm.current_model(None, "x/y") == "x/y")
check("no successor is itself retired, and neither is the default nor the offline list",
      all(gm.current_model(m, today="2099-01-01") == m for m in [s for _d, s in gm._RETIRED.values()] + gm.CATALOG + [gm.DEFAULT_MODEL]))
check("version numbers", gm.generation("google/gemini-3.5-flash-lite") == (3, 5) and gm.generation("gemini-4-carbon") == (4, 0)
      and gm.generation("gemma-3") == (0, 0) and gm.generation("") == (0, 0))

# ---- 2. one place ----
gone_name = re.compile(r"(?:google/|models/)?gemini-(?:2\.0|2\.5)-(?:flash|pro)(?:-lite|-001)?")
left = []
for f in sorted(SERVER.glob("*.py")):
    if f.name == "gemini_models.py":
        continue
    tree = ast.parse(f.read_text(encoding="utf-8"))
    # The price table keeps old names: past turns are still priced.
    priced = {id(k) for node in ast.walk(tree) if isinstance(node, ast.Dict) and len(node.keys) > 20 for k in node.keys}
    left += [f"{f.name}:{node.lineno}" for node in ast.walk(tree) if isinstance(node, ast.Constant)
             and isinstance(node.value, str) and gone_name.fullmatch(node.value) and id(node) not in priced]
check("no other server file names a retired Gemini as a value", not left, left)
card = next(p for p in main.PROVIDER_DEFS if p["id"] == "gemini")
saved = cfgmod._DEFAULT["model"]["catalog"]
check("the card, the saved catalog and the engine agree", card["default_models"] == saved["gemini"] == gm.CATALOG
      and engine.DEFAULT_MODELS["gemini"] == gm.CATALOG[0] == gm.DEFAULT_MODEL)
check("the OpenRouter starting list offers a Gemini that is served", "google/" + gm.DEFAULT_MODEL in saved["openrouter"])
check("the voice call: both cards", voice_brain.BRAIN_PROVIDERS["gemini"]["default_model"] == gm.DEFAULT_MODEL
      and voice_brain.BRAIN_PROVIDERS["openrouter"]["default_model"] == "google/" + gm.DEFAULT_MODEL)
check("the Gemini ear", stt_models.DEFAULTS["gemini"] == stt.GEMINI_STT_MODEL == gm.DEFAULT_MODEL)
stt_models._VERDICTS, stt_models._LOADED[0] = {"gemini": {"accepted": "gemini-2.5-flash"}}, True
check("the ear does not go back to a retired model it once scored", stt_models.best("gemini", "k") == gm.DEFAULT_MODEL, stt_models.best("gemini", "k"))

# ---- 3. what is really sent ----
SENT = []


class _Resp:
    status_code, headers, text = 200, {}, ""

    def json(self):
        return {"choices": [{"message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}], "usage": {}}


class _Client:
    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def post(self, url, headers=None, json=None, **k):
        SENT.append((url, dict(json or {})))
        return _Resp()


def collect(gen):
    async def go():
        return [ev async for ev in gen]
    return asyncio.run(go())


_real = engine.httpx.AsyncClient
engine.httpx.AsyncClient = _Client
try:
    msgs = [{"role": "user", "content": "hi"}]
    evs = collect(engine.gemini_chat_with_mcp("k", "gemini-2.5-pro", msgs, "off", [], {}))
    check("a card saved on Gemini 2.5 Pro: the successor is sent, and the badge names it", SENT[-1][1]["model"] == "gemini-3.8-flash"
          and evs[0] == {"type": "meta", "model": "gemini-3.8-flash"}, (SENT[-1][1].get("model"), evs[0]))
    evs = collect(engine.openrouter_chat_with_mcp("k", "google/gemini-2.5-flash", msgs, "off", [], {}))
    check("the same on OpenRouter", SENT[-1][1]["model"] == "google/gemini-3.5-flash-lite"
          and evs[0]["model"] == "google/gemini-3.5-flash-lite", (SENT[-1][1].get("model"), evs[0]))
    collect(engine.openrouter_chat_with_mcp("k", "anthropic/claude-sonnet-5", msgs, "off", [], {}))
    check("another vendor's model on OpenRouter is sent as picked", SENT[-1][1]["model"] == "anthropic/claude-sonnet-5", SENT[-1][1].get("model"))
finally:
    engine.httpx.AsyncClient = _real

seen = []
_real_stream = engine._openai_compat_stream


async def fake_stream(url, label, key, model, *a, **k):
    seen.append(model)
    yield {"type": "text", "content": "ok"}


engine._openai_compat_stream = fake_stream
try:
    collect(engine.gemini_stream("k", "gemini-2.5-flash", [], "off"))
    collect(engine.gemini_stream("k", "", [], "off"))
    check("chat without tools: retired and empty names both run the default", seen == [gm.DEFAULT_MODEL] * 2, seen)
finally:
    engine._openai_compat_stream = _real_stream

check("the quick rewrite of a dictated sentence follows a saved name too",
      transcript_fix._model_or_default("gemini", "gemini-2.5-flash") == gm.DEFAULT_MODEL
      and transcript_fix._model_or_default("openrouter", "google/gemini-2.5-pro") == "google/gemini-3.8-flash"
      and transcript_fix._model_or_default("openrouter", "") == transcript_fix._DEFAULT_MODELS["openrouter"]
      and transcript_fix._model_or_default("groq", "") == transcript_fix._DEFAULT_MODELS["groq"])

# ---- 4. as little thinking as the model allows ----
check("Gemini 2.5: a budget of 0", gm.least_thinking("gemini-2.5-flash-lite") == {"thinkingBudget": 0})
check("Flash-Lite from 3 on: minimal", gm.least_thinking(gm.DEFAULT_MODEL) == {"thinkingLevel": "minimal"})
check("the larger ones refuse minimal: low", gm.least_thinking("gemini-3.8-flash") == gm.least_thinking("gemini-4-carbon") == {"thinkingLevel": "low"})

# ---- 5. price ----
prices = usage_parsers.load_prices()
check("Gemini 3.8 Flash has its own price, not Gemini 3 Pro's",
      prices.get(usage_parsers._khoa_gia("gemini-3.8-flash", prices), {}).get("in") == 1.5)

print()
if _fails:
    print("FAIL - test_gemini_retired_models: " + str(len(_fails)))
    sys.exit(1)
print("OK - test_gemini_retired_models: all pass")
