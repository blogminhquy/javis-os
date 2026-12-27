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

import aux_engine  # noqa: E402
import engine  # noqa: E402
import gemini_models as gm  # noqa: E402
import config as cfgmod  # noqa: E402
import agent_model_pick  # noqa: E402
import main  # noqa: E402
import stt  # noqa: E402
import stt_models  # noqa: E402
import transcript_fix  # noqa: E402
import usage_parsers  # noqa: E402
import usage_store  # noqa: E402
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
                 ("google/gemini-2.0-flash-001", "google/gemini-3.5-flash-lite"), ("gemini-4-argon", "gemini-4-carbon"),
                 ("google/gemini-2.5-flash:nitro", "google/gemini-3.5-flash-lite:nitro"),
                 ("google/gemini-2.5-pro:floor", "google/gemini-3.8-flash:floor")):
    check(f"retired: {old} -> {new}", gm.current_model(old, today=NOW) == new, gm.current_model(old, today=NOW))
for keep in ("gemini-2.5-flash-lite", "google/gemini-2.5-flash-lite", "gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-4-carbon",
             "gemini-flash-latest", "gemma-3-27b-it", "openai/gpt-4o-mini", "anthropic/claude-3.5-sonnet",
             "someone/gemini-2.5-flash", "deepseek/deepseek-chat", "google/gemini-2.5-flash:free",
             "google/gemini-4-argon", "google/gemini-4-argon:nitro", "openai/gpt-4o:nitro"):   # OpenRouter runs Argon on Vertex
    check(f"still served or not ours, kept as picked: {keep}", gm.current_model(keep, today=NOW) == keep, gm.current_model(keep, today=NOW))
check("the day before its last day a model is still the one the owner picked",
      gm.current_model("gemini-2.5-flash", today="2026-11-30") == "gemini-2.5-flash"
      and gm.current_model("gemini-2.5-flash", today="2026-12-01") == gm.DEFAULT_MODEL)
check("an empty name runs the default handed over", gm.current_model("") == gm.DEFAULT_MODEL and gm.current_model(None, "x/y") == "x/y")
check("no successor is itself retired, and neither is the default nor the offline list",
      all(gm.current_model(m, today="2099-01-01") == m for m in [s for _d, s in gm._RETIRED.values()] + gm.CATALOG + [gm.DEFAULT_MODEL]))
check("version numbers", gm.generation("google/gemini-3.5-flash-lite") == (3, 5) and gm.generation("gemini-4-carbon") == (4, 0)
      and gm.generation("gemma-3") == (0, 0) and gm.generation("") == (0, 0))

check("a list saved before the retirement: each successor once, the rest kept in order",
      gm.current_list(["gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash", "gemini-2.5-flash-lite", ""])
      == ["gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-2.5-flash-lite"] and gm.current_list(None) == [])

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
    collect(engine.openrouter_chat_with_mcp("k", "google/gemini-4-argon", msgs, "off", [], {}))
    check("a Gemini that OpenRouter still runs is sent as picked", SENT[-1][1]["model"] == "google/gemini-4-argon", SENT[-1][1].get("model"))
    for prov, saved_as, want in (("gemini", "gemini-2.5-pro", "gemini-3.8-flash"), ("openrouter", "google/gemini-2.5-flash", "google/gemini-3.5-flash-lite")):
        spec = {"type": "function", "function": {"name": "pick", "parameters": {"type": "object", "properties": {}}}}
        SENT.clear()
        plan = asyncio.run(engine.single_tool_plan(prov, "k", saved_as, msgs, "low", spec))
        effort = SENT[-1][1].get("reasoning_effort") or (SENT[-1][1].get("reasoning") or {}).get("effort") if SENT else None
        check(f"the structured call on {prov}: the successor is sent, with its thinking level", bool(SENT)
              and SENT[-1][1]["model"] == want and effort == "low", (SENT and SENT[-1][1], plan))
    collect(engine.openrouter_chat_with_mcp("k", "anthropic/claude-sonnet-5", msgs, "off", [], {}))
    check("another vendor's model on OpenRouter is sent as picked", SENT[-1][1]["model"] == "anthropic/claude-sonnet-5", SENT[-1][1].get("model"))
finally:
    engine.httpx.AsyncClient = _real

seen = []
_real_stream = engine._openai_compat_stream


async def fake_stream(url, label, key, model, *a, **k):
    seen.append(model)
    yield {"type": "text", "content": "ok"}


async def fake_openrouter(key, model, *a, **k):
    seen.append(model)
    yield {"type": "text", "content": "ok"}


_real_openrouter = engine._openrouter_stream_once
engine._openai_compat_stream, engine._openrouter_stream_once = fake_stream, fake_openrouter
try:
    named = []
    for saved_as in ("gemini-2.5-flash", "", "gemini-2.5-pro", "gemini-4-argon", "gemini-2.5-flash-lite"):
        named += [ev["model"] for ev in collect(engine.gemini_stream("k", saved_as, [], "off")) if ev["type"] == "meta"]
    check("chat without tools: the successor is sent", seen == [gm.DEFAULT_MODEL] * 2 + ["gemini-3.8-flash", "gemini-4-carbon", "gemini-2.5-flash-lite"], seen)
    check("and the caller is told that name, so usage and the badge are about the model that ran", named == seen, (named, seen))
    seen.clear()
    collect(engine.openrouter_stream("k", "google/gemini-2.5-flash", [], "off"))
    collect(engine.openrouter_stream("k", "google/gemini-4-argon", [], "off"))
    collect(engine.openrouter_stream("k", "", [], "off"))
    check("the same on OpenRouter, the voice call's path", seen == ["google/gemini-3.5-flash-lite", "google/gemini-4-argon",
                                                                    engine.DEFAULT_MODELS["openrouter"]], seen)
finally:
    engine._openai_compat_stream, engine._openrouter_stream_once = _real_stream, _real_openrouter

# ---- 4. what is written down and shown ----
wrote = []
_real_record = usage_store.record
usage_store.record = lambda provider, model, *a, **k: wrote.append((provider, model))
try:
    job = aux_engine._ApiAuxEngine.__new__(aux_engine._ApiAuxEngine)
    for job.provider, job.model in (("gemini", "gemini-2.5-pro"), ("openrouter", "google/gemini-4-argon")):
        job._ghi_muc_dung({"input": 1, "output": 1})
finally:
    usage_store.record = _real_record
check("background work: the usage row names the model that was billed",
      wrote == [("gemini", "gemini-3.8-flash"), ("openrouter", "google/gemini-4-argon")], wrote)
note = main._model_identity_note("Google Gemini", engine.running_model("gemini", "gemini-2.5-pro"))
chat = (SERVER / "main.py").read_text(encoding="utf-8")
check("the web chat tells the model the name that is sent, the same as the badge", "'gemini-3.8-flash'" in note
      and re.search(r"actual_model = engine\.running_model\(prov, api_model\) or .*\n\s+_head = .*_model_identity_note\(label, actual_model\)", chat))
sent = []


async def _heads(prov, key, model, messages, *rest, **kw):
    sent.append(messages[0]["content"])

    async def gen():
        yield {"type": "text", "content": "ok"}
    return gen()


_real_stream, main._api_stream_mcp = main._api_stream_mcp, _heads
try:
    for prov, name in (("gemini", "gemini-2.5-pro"), ("gemini", "gemini-4-argon"), ("openrouter", "google/gemini-2.5-flash"),
                       ("openrouter", "google/gemini-4-argon"), ("groq", "")):
        asyncio.run(main._tg_answer_engine(
            "hi", {"chat_id": "c1", "chat_type": "private", "message_id": name, "user_id": "u1", "user_name": "An"}, None,
            chat_id="c1", sess={"last": None, "sent": set(), "or": None}, brain="brain", mcfg={}, prov=prov, kind="api", api_key="k",
            api_model=name))
finally:
    main._api_stream_mcp = _real_stream
named = [re.search(r"model '([^']*)'", head).group(1) for head in sent]
check("Telegram and Zalo tell the model the name that is sent too",
      named == ["gemini-3.8-flash", "gemini-4-carbon", "google/gemini-3.5-flash-lite", "google/gemini-4-argon",
                engine.DEFAULT_MODELS["groq"]], named)
picks = {"model": {"main": {"provider": "gemini", "model": "gemini-2.5-pro"}, "gemini_api_key": "k",
                   "catalog": {"gemini": ["gemini-2.5-pro", "gemini-2.5-flash", "gemini-2.0-flash"]},
                   "auto_background": {"gemini": {"light": "gemini-2.0-flash", "mid": "gemini-2.5-flash", "at": 1}}}}
card = next(c for c in main._agent_model_cards(picks) if c["provider"] == "gemini")
check("a new light assistant still gets the light pick when the picks were saved under retired names",
      card["model"] == "gemini-3.8-flash" and set(card["picks"].values()) == {"gemini-3.5-flash-lite"}
      and agent_model_pick.pick("light", [card])["model"] == "gemini-3.5-flash-lite", card)
OLD = ["gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"]
cfg = {"model": {"openrouter_model": "google/gemini-2.5-flash",
                 "catalog": {"gemini": OLD, "openrouter": ["openai/gpt-4o-mini", "google/gemini-2.0-flash-001"]}}}
cards = {p["id"]: p["models"] for p in main._providers_view(cfg)}
check("the cards of an existing install list the successors", cards["gemini"] == ["gemini-3.5-flash-lite", "gemini-3.8-flash"]
      and cards["openrouter"] == ["openai/gpt-4o-mini", "google/gemini-3.5-flash-lite"], (cards["gemini"], cards["openrouter"]))
check("and the name beside \"default\"", main._default_model_name(cfg["model"], "openrouter") == "google/gemini-3.5-flash-lite")
_real_settings, _real_fetch = cfgmod.read_settings, main._fetch_provider_models


async def no_list(*a, **k):
    raise RuntimeError("offline")


cfgmod.read_settings, main._fetch_provider_models = lambda *a, **k: cfg, no_list
try:
    got = asyncio.run(main.provider_models_index("gemini", refresh=True))
finally:
    cfgmod.read_settings, main._fetch_provider_models = _real_settings, _real_fetch
check("the picker while Google cannot be asked: the current list, no retired name", got["models"] == gm.CATALOG and not got["live"], got)

check("the quick rewrite of a dictated sentence follows a saved name too",
      transcript_fix._model_or_default("gemini", "gemini-2.5-flash") == gm.DEFAULT_MODEL
      and transcript_fix._model_or_default("openrouter", "google/gemini-2.5-pro") == "google/gemini-3.8-flash"
      and transcript_fix._model_or_default("openrouter", "") == transcript_fix._DEFAULT_MODELS["openrouter"]
      and transcript_fix._model_or_default("groq", "") == transcript_fix._DEFAULT_MODELS["groq"])

# ---- 5. as little thinking as the model allows ----
check("Gemini 2.5: a budget of 0", gm.least_thinking("gemini-2.5-flash-lite") == {"thinkingBudget": 0})
check("Flash-Lite from 3 on: minimal", gm.least_thinking(gm.DEFAULT_MODEL) == {"thinkingLevel": "minimal"})
check("the larger ones refuse minimal: low", gm.least_thinking("gemini-3.8-flash") == gm.least_thinking("gemini-4-carbon") == {"thinkingLevel": "low"})

body = {m: transcript_fix.short_api_body("gemini", m, "s", "p", 100) for m in ("gemini-2.5-flash-lite", gm.DEFAULT_MODEL, "gemini-4-carbon")}
check("a short job: thinking off on 2.5, low with room to think from 3 on",
      [(b["reasoning_effort"], b["max_tokens"]) for b in body.values()] == [("none", 100), ("low", 1100), ("low", 1100)], body)

# ---- 6. price ----
prices = usage_parsers.load_prices()
check("Gemini 3.8 Flash has its own price, not Gemini 3 Pro's",
      prices.get(usage_parsers._khoa_gia("gemini-3.8-flash", prices), {}).get("in") == 1.5
      and main._gia_input_1m("gemini-3.8-flash")[0] == 1.5 and main._gia_input_1m("google/gemini-3.5-flash-lite")[0] == 0.30)

print()
if _fails:
    print("FAIL - test_gemini_retired_models: " + str(len(_fails)))
    sys.exit(1)
print("OK - test_gemini_retired_models: all pass")
