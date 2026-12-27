"""The OpenRouter card never depends on a model that has ended (2026-12-27).

    python tests/run.py openrouter_default_model

Its default was `openai/gpt-4o-mini`, which OpenAI ends on 2027-01-14. Pinned here: one default for the card, the shipped
settings, the setup wizard and the engine; a card that still has the old default saved moves on by itself that day; a model
the owner picked is left alone; and a card without a model names the one that ran, on every vendor's path without tools.
"""
from _paths import DASHBOARD, SERVER  # noqa: E402,F401
import ast
import asyncio
import json
import os
import re
import tempfile

os.environ["JAVIS_API_STREAM_TOOLS"] = "0"   # the tool loop on its non-stream path: one POST per round
os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-openrouter-default-"))

import aux_engine  # noqa: E402
import config as cfgmod  # noqa: E402
import engine  # noqa: E402
import gemini_models  # noqa: E402
import main  # noqa: E402
import openai_responses as oar  # noqa: E402
import openrouter_models as orm  # noqa: E402
import transcript_fix  # noqa: E402
import usage_store  # noqa: E402

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{extra}]" if not cond and extra != "" else ""))
    if not cond:
        _fails.append(name)


OLD, NEW, DAY = "openai/gpt-4o-mini", "openai/gpt-6-luna", "2027-01-14"

# ---- 1. names ----
check("the default is OpenAI's own default, by its OpenRouter id", orm.DEFAULT_MODEL == NEW == "openai/" + oar.DEFAULT_MODEL)
check("the old default moves on the day OpenAI ends it",
      orm.OLD_DEFAULT == OLD and orm.OLD_DEFAULT_ENDS == DAY == oar._SHUT_DOWN[OLD.split("/")[1]])
for saved, day, want in ((OLD, "2027-01-13", OLD), (OLD, DAY, NEW), (OLD, "2028-01-01", NEW), ("OpenAI/GPT-4o-mini", DAY, NEW),
                         (OLD + ":nitro", DAY, NEW + ":nitro"), (OLD + ":nitro", "2027-01-13", OLD + ":nitro"),
                         ("", DAY, NEW), (None, "2026-12-27", NEW), (f" {OLD} ", DAY, NEW)):
    got = orm.current_model(saved, today=day)
    check(f"{saved!r} on {day} -> {want}", got == want, got)
for keep in ("openai/gpt-4o", "openai/gpt-4.1", "openai/gpt-4.1-mini", "openai/gpt-4o-mini-2024-07-18", "openai/gpt-4o-mini-search-preview",
             "someone/gpt-4o-mini", "gpt-4o-mini", "anthropic/claude-sonnet-5.5", "deepseek/deepseek-chat", "openrouter/auto", NEW):
    check(f"picked by the owner, kept: {keep}", orm.current_model(keep, today="2028-01-01") == keep, orm.current_model(keep, today="2028-01-01"))
check("a Google model still follows Google", orm.current_model("google/gemini-2.5-flash:nitro", today=DAY)
      == "google/" + gemini_models.DEFAULT_MODEL + ":nitro")
check("a default handed over is used for an empty name", orm.current_model("", "x/y") == "x/y")

# ---- 2. one place ----
left = []
for f in sorted(SERVER.glob("*.py")):
    if f.name != "openrouter_models.py":
        left += [f"{f.name}:{n.lineno}" for n in ast.walk(ast.parse(f.read_text(encoding="utf-8")))
                 if isinstance(n, ast.Constant) and n.value == OLD]
check("no other server file names the old default as a value", not left, left)
shown = [f.name for f in (DASHBOARD / "setup.js", DASHBOARD / "index.html", DASHBOARD / "i18n" / "vi.json", DASHBOARD / "i18n" / "en.json")
         if OLD in f.read_text(encoding="utf-8")]
check("and no page offers it", not shown, shown)
wizard = re.search(r'useProvider\(panel, "([^"]+)", \{ openrouter_key: key \}\)', (DASHBOARD / "setup.js").read_text(encoding="utf-8"))
check("the setup wizard saves the server's default", wizard and wizard.group(1) == orm.DEFAULT_MODEL, wizard and wizard.group(1))
shipped = cfgmod._DEFAULT["model"]
card = next(p for p in main.PROVIDER_DEFS if p["id"] == "openrouter")
check("the shipped settings, the card and the engine agree", shipped["openrouter_model"] == orm.DEFAULT_MODEL == orm.CATALOG[0]
      == engine.DEFAULT_MODELS["openrouter"] and shipped["catalog"]["openrouter"] == orm.CATALOG and card["default_models"] == [orm.DEFAULT_MODEL])
check("no name on the starting list has ended", orm.current_list(orm.CATALOG) == orm.CATALOG
      and not [m for m in orm.CATALOG if m.split("/")[1] in oar._SHUT_DOWN], orm.CATALOG)

# ---- 3. what is sent and what is named, before and after the day ----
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
        SENT.append(dict(json or {}).get("model"))
        return _Resp()


def collect(gen):
    async def go():
        return [ev async for ev in gen]
    return asyncio.run(go())


async def fake_once(key, model, *a, **k):
    SENT.append(model)
    yield {"type": "text", "content": "ok"}


async def fake_compat(url, label, key, model, *a, **k):
    SENT.append(model)
    yield {"type": "text", "content": "ok"}


MSGS = [{"role": "user", "content": "hi"}]
CFG = {"model": {"openrouter_model": OLD, "catalog": {"openrouter": [OLD, "openai/gpt-4o", NEW]}}}
_client, _once, _compat, _record = (engine.httpx.AsyncClient, engine._openrouter_stream_once, engine._openai_compat_stream,
                                    usage_store.record)


class _Clock:
    """`time` as openrouter_models sees it, on a chosen day."""
    gmtime = staticmethod(orm.time.gmtime)

    def __init__(self, day):
        self.day = day

    def strftime(self, *a):
        return self.day


_time = orm.time
engine.httpx.AsyncClient, engine._openrouter_stream_once, engine._openai_compat_stream = _Client, fake_once, fake_compat
try:
    for day, runs in (("2027-01-13", OLD), (DAY, NEW)):
        orm.time = _Clock(day)
        SENT.clear()
        evs = collect(engine.openrouter_chat_with_mcp("k", OLD, MSGS, "off", [], {}))
        check(f"{day}: a chat with tools on the saved default sends and names {runs}", SENT == [runs]
              and evs[0] == {"type": "meta", "model": runs}, (SENT, evs[:1]))
        SENT.clear()
        collect(engine.openrouter_stream("k", OLD, MSGS, "off"))
        check(f"{day}: so does a chat without tools", SENT == [runs], SENT)
        check(f"{day}: and the name beside \"default\"", main._default_model_name(CFG["model"], "openrouter") == runs)
        listed = next(p["models"] for p in main._providers_view(CFG) if p["id"] == "openrouter")
        check(f"{day}: and the card's list, each name once", listed == list(dict.fromkeys([runs, "openai/gpt-4o", NEW])), listed)
        check(f"{day}: and the quick rewrite of a dictated sentence", transcript_fix._model_or_default("openrouter", OLD) == runs)
        wrote = []
        usage_store.record = lambda provider, model, *a, **k: wrote.append(model)
        job = aux_engine._ApiAuxEngine.__new__(aux_engine._ApiAuxEngine)
        job.provider, job.model = "openrouter", OLD
        job._ghi_muc_dung({"input": 1, "output": 1})
        usage_store.record = _record
        check(f"{day}: and the usage row of background work", wrote == [runs], wrote)
    orm.time = _time

    # A card with no model picked: the stream itself says which one runs.
    for name, stream, want in (("OpenAI", engine.openai_stream, engine.OPENAI_DEFAULT_MODEL), ("Groq", engine.groq_stream, engine.GROQ_DEFAULT_MODEL),
                               ("DeepSeek", engine.deepseek_stream, engine.DEEPSEEK_DEFAULT_MODEL),
                               ("Gemini", engine.gemini_stream, gemini_models.DEFAULT_MODEL)):
        SENT.clear()
        evs = collect(stream("k", "", MSGS, "off"))
        check(f"{name} without a picked model: sent and named the same", SENT == [want] and evs[0] == {"type": "meta", "model": want}
              and sum(ev["type"] == "meta" for ev in evs) == 1, (SENT, evs))
finally:
    orm.time, usage_store.record = _time, _record
    engine.httpx.AsyncClient, engine._openrouter_stream_once, engine._openai_compat_stream = _client, _once, _compat

# ---- 4. thinking switched off is said to a model that would think by itself ----
BODIES = []


class _Refused:
    """A refused stream: the request is all this section looks at."""
    status_code, headers = 400, {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def aread(self):
        return b'{"error": {"message": "no"}}'


class _Bodies(_Client):
    async def post(self, url, headers=None, json=None, **k):
        BODIES.append(dict(json or {}))
        return _Resp()

    def stream(self, method, url, headers=None, json=None, **k):
        BODIES.append(dict(json or {}))
        return _Refused()


TOOL = {"type": "function", "function": {"name": "t", "description": "d", "parameters": {"type": "object", "properties": {}}}}
WAYS = (("a chat", lambda m, level: collect(engine.openrouter_stream("k", m, MSGS, level))),
        ("a chat with tools", lambda m, level: collect(engine.openrouter_chat_with_mcp("k", m, MSGS, level, [], {}))),
        ("a planned call", lambda m, level: asyncio.run(engine.single_tool_plan("openrouter", "k", m, MSGS, level, TOOL))))
engine.httpx.AsyncClient = _Bodies
try:
    for way, send in WAYS:
        for m, level, want in ((NEW, "off", {"effort": "none"}), (NEW, "high", {"effort": "high"}),
                               ("anthropic/claude-sonnet-5.5", "off", None), ("anthropic/claude-sonnet-5.5", "high", {"effort": "high"}),
                               ("openai/gpt-4-turbo", "off", None), ("openai/o3", "off", None)):
            BODIES.clear()
            send(m, level)
            check(f"{way}, {m}, thinking {level}: {want}", BODIES and all(b.get("reasoning") == want for b in BODIES),
                  [b.get("reasoning") for b in BODIES])
finally:
    engine.httpx.AsyncClient = _client

for lang in ("vi", "en"):
    words = json.loads((DASHBOARD / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))
    check(f"the example in the {lang} settings is the default", orm.DEFAULT_MODEL in words["setm.or_model_ph"])

print("\n" + ("GREEN" if not _fails else f"RED: {len(_fails)} failed"))
raise SystemExit(1 if _fails else 0)
