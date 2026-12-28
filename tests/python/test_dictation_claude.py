"""A dictation is rewritten by the model of the chat it goes into; a chat on Claude asks the Claude plan (2026-12-27).

    python tests/run.py dictation_claude      (no network, no program started: the Claude client is a fake)

Before, a machine with no API key had the ChatGPT plan rewrite every dictation, also in a chat on Claude. Pinned here:
  - the chat's own vendor goes first, and a chat on Claude never asks the ChatGPT plan; that plan stands in only where
    the chat's vendor has no quick way at all;
  - POST /stt/fix finds that vendor from the chat's `session`; a page from before (no session) means the main brain, a
    chat with no message yet names what it will run on;
  - POST /stt starts the Claude program while the ear listens, for a dictation in a chat on Claude and nothing else;
  - one program per sentence, closed after it, also when nobody asks for the rewrite;
  - no tools, no MCP, the rewrite's own system prompt;
  - out of quota, locked, signed out or not installed: another way is asked, no error text becomes the dictation, and
    the account rests (or the card is paused) for the chat too;
  - a program that hangs while starting does not hold the sentence longer than its own limit.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import tempfile
import time

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-dictation-claude-"))

import aux_engine  # noqa: E402
import claude_cli  # noqa: E402
import config as cfgmod  # noqa: E402
import dictation_claude as dc  # noqa: E402
import main  # noqa: E402
import model_routing  # noqa: E402
import plain_prompt  # noqa: E402
import plan_ban  # noqa: E402
import transcript_fix as fix  # noqa: E402
import voice_brain  # noqa: E402
import voice_ear  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

_fails = []


def check(name, cond, got=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{got}]" if got != "" and not cond else ""))
    if not cond:
        _fails.append(name)


SIGNED = {"access_token": "t", "refresh_token": "r"}
CLAUDE = {"model": {"main": {"provider": "anthropic-cli"}, "openai_oauth": SIGNED}}
CHATGPT = {"model": {"main": {"provider": "openai-oauth"}, "openai_oauth": SIGNED}}
HEARD = "đừng gửi email này cho khách vội"
MEANT = "Đừng gửi email này cho khách vội."

# ---- 1. Who is asked, and in which order ----
real_available = voice_brain.plan_brain_available
voice_brain.plan_brain_available = lambda pid, cfg: True


async def cli(prompt):
    return MEANT


fix._ASK = cli


def with_key(cfg, **keys):
    return {"model": {**cfg["model"], **keys}}


def order(cfg, brain="", quick=True):
    return fix.rewrite_tries(cfg, quick, brain)


check("a chat on Claude: the Claude plan, never the ChatGPT plan", order(CLAUDE) == ["claude"], order(CLAUDE))
check("a chat on ChatGPT: the ChatGPT plan, never the Claude plan", order(CHATGPT) == ["chatgpt"], order(CHATGPT))
check("a partner on Claude while the main brain is ChatGPT", order(CHATGPT, "anthropic-cli") == ["claude"])
check("... and its full rewrite does not start the ChatGPT program either",
      order(CHATGPT, "anthropic-cli", quick=False) == ["claude"], order(CHATGPT, "anthropic-cli", quick=False))
check("a partner on ChatGPT while the main brain is Claude", order(CLAUDE, "openai-oauth", quick=False) == ["chatgpt"])
check("the main brain's own program stays the last resort of its own chats",
      order(CLAUDE, quick=False) == ["claude", "main"], order(CLAUDE, quick=False))
keyed = with_key(CLAUDE, groq_api_key="g", gemini_api_key="k")
check("the chat's vendor goes before an API key on the machine", order(keyed) == ["claude", "groq"], order(keyed))
check("a partner on an API key is rewritten on that key first", order(keyed, "gemini") == ["gemini", "groq"], order(keyed, "gemini"))
for vendor in ("grok-cli", "antigravity-cli", "anthropic-api", "ollama"):
    check(f"{vendor} never has a quick way: the ChatGPT plan stands in, as before",
          order(CHATGPT, vendor) == ["chatgpt"] and order(CHATGPT, vendor, quick=False) == ["chatgpt", "main"],
          order(CHATGPT, vendor, quick=False))
check("... after an API key on the machine", order(with_key(CHATGPT, groq_api_key="g"), "grok-cli") == ["groq", "chatgpt"])
API_MAIN = {"model": {"main": {"provider": "anthropic-api"}, "anthropic_api_key": "a", "openai_oauth": SIGNED}}
check("... and a main brain on an API key rewrites its own chats", order(API_MAIN) == ["main"], order(API_MAIN))

# ---- 2. When the Claude plan is not asked ----
check("ready: account 1", dc.account(CLAUDE) == "main", dc.account(CLAUDE))
model_routing.mark_rest("anthropic-cli", "main", seconds=60)
check("out of quota: not asked, and the ChatGPT plan is not spent instead",
      dc.account(CLAUDE) is None and order(CLAUDE) == [] and order(CLAUDE, quick=False) == ["main"], order(CLAUDE))
check("... nor for a chat pinned to Claude while the main brain is ChatGPT, whoever heard the sentence",
      order(CHATGPT, "anthropic-cli") == order(CHATGPT, "anthropic-cli", quick=False) == [],
      order(CHATGPT, "anthropic-cli", quick=False))
model_routing.clear_rest("anthropic-cli", "main")
real_paused = plan_ban.paused
plan_ban.paused = lambda provider="", *a, **k: provider == "anthropic-cli"
check("paused after a lock: not asked", dc.account(CLAUDE) is None)
plan_ban.paused = real_paused
voice_brain.plan_brain_available = lambda pid, cfg: False
check("Claude Code not installed: not asked, the full rewrite is as before",
      dc.account(CLAUDE) is None and order(CLAUDE) == [] and order(CLAUDE, quick=False) == ["main"])
voice_brain.plan_brain_available = lambda pid, cfg: True


# ---- 3. One program per sentence ----
class TextBlock:
    def __init__(self, text):
        self.text = text


class AssistantMessage:
    def __init__(self, text):
        self.content = [TextBlock(text)]


class ResultMessage:
    def __init__(self, is_error=False, result=""):
        self.is_error, self.result = is_error, result


made, says = [], {"text": MEANT, "error": ""}


class Client:
    def __init__(self):
        self.asked, self.closed = [], False
        made.append(self)

    async def query(self, content):
        self.asked.append(content)

    async def receive_response(self):
        if says["text"]:
            yield AssistantMessage(says["text"])
        yield ResultMessage(bool(says["error"]), says["error"])

    async def disconnect(self):
        self.closed = True


starts = {"fail": 0}


async def factory():
    if starts["fail"]:
        starts["fail"] -= 1
        raise RuntimeError("did not start")
    return Client()


def fake_new(system):
    brain = dc._OneAnswer(dc.MODEL, client_factory=factory)
    brain.system = system
    return brain


real_new, dc._new = dc._new, fake_new


def play(coro_fn):
    """Run one scene in its own loop, and let the closing tasks finish."""
    made.clear()
    dc._ready.clear()
    dc._silent["until"] = 0.0
    fix._rewrite_cache.clear()

    async def scene():
        out = await coro_fn()
        for _ in range(5):
            await asyncio.sleep(0)
        return out
    return asyncio.run(scene())


async def full():
    return await fix.rewrite_transcript(CLAUDE, HEARD, ["ngữ cảnh"], quick=True, brain="anthropic-cli")


res = play(full)
check("the Claude plan rewrites the sentence", res == {"text": MEANT, "source": "claude", "ai": True}, res)
check("... with the rewrite's own question and nothing around it", len(made) == 1 and len(made[0].asked) == 1
      and made[0].asked[0].startswith(fix.REWRITE_RULES) and made[0].asked[0].endswith("</transcript>"))
check("... and its program is closed", made[0].closed)


async def warmed():
    check("started ahead", dc.warm(CLAUDE, fix.REWRITE_SYSTEM) and dc.warm(CLAUDE, fix.REWRITE_SYSTEM))
    await asyncio.sleep(0)
    return len(made), await full(), await full_again()


async def full_again():
    fix._rewrite_cache.clear()
    return await full()


n, first, second = play(warmed)
check("two presses at once start one program", n == 1, n)
check("the sentence is answered by the program started ahead, the next one by a new one",
      len(made) == 2 and [len(c.asked) for c in made] == [1, 1] and first["source"] == second["source"] == "claude")
check("both are closed", all(c.closed for c in made))


async def unused():
    kept, dc.IDLE_S = dc.IDLE_S, 0.02
    try:
        dc.warm(CLAUDE, fix.REWRITE_SYSTEM)
        await asyncio.sleep(0.08)
    finally:
        dc.IDLE_S = kept


play(unused)
check("started ahead and never asked: closed after a while", len(made) == 1 and made[0].closed and not dc._ready)


async def bad_start():
    starts["fail"] = 1
    dc.warm(CLAUDE, fix.REWRITE_SYSTEM)
    await asyncio.sleep(0)
    return await full()


check("a program that failed to start ahead is started again", play(bad_start)["source"] == "claude")


async def hangs():
    """Every start hangs, and what hangs also takes its time to be cancelled."""
    async def stuck():
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            await asyncio.sleep(1.5)
            raise
    global factory
    kept, factory = factory, stuck
    limit, fix.PLAN_TIMEOUT_S, short = fix.PLAN_TIMEOUT_S, 0.2, fix.quick_timeout
    fix.quick_timeout = lambda s: 0.2
    try:
        t0 = time.monotonic()
        out = await full()
        took, again = time.monotonic() - t0, await full_again()
        return out["source"], took, again["source"], time.monotonic() - t0 - took, dc.warm(CLAUDE, "s"), dc._silent["until"]
    finally:
        factory, fix.PLAN_TIMEOUT_S, fix.quick_timeout = kept, limit, short


async def slow_talker():
    """The answer is on its way when the time runs out."""
    async def talks(self):
        yield AssistantMessage("Gửi")
        await asyncio.sleep(30)
    real, Client.receive_response = Client.receive_response, talks
    limit, fix.PLAN_TIMEOUT_S, short = fix.PLAN_TIMEOUT_S, 0.2, fix.quick_timeout
    fix.quick_timeout = lambda s: 0.2
    try:
        return (await full())["source"], dc._silent["until"], made[0].closed
    finally:
        Client.receive_response, fix.PLAN_TIMEOUT_S, fix.quick_timeout = real, limit, short


check("a long dictation that ran out of time half way does not count as silence", play(slow_talker)[:2] == ("rules", 0.0))
source, took, again, took_again, warmed_again, until = play(hangs)
check("a program that hangs while starting: the words as heard, on time", source == "rules" and took < 1.0, took)
check("... and the next sentence does not wait for it again", again == "rules" and took_again < 0.1 and not warmed_again,
      took_again)
check("... for two minutes", 100 < until - time.monotonic() <= dc.SILENT_S, until)

whose = {"now": "main"}
real_account, dc.account = dc.account, lambda cfg: whose["now"]


async def moved():
    dc.warm(CLAUDE, fix.REWRITE_SYSTEM)
    await asyncio.sleep(0)
    whose["now"] = "acc2"
    return await full()


async def moved_twice():
    whose["now"] = "main"
    dc.warm(CLAUDE, fix.REWRITE_SYSTEM)
    await asyncio.sleep(0)
    whose["now"] = "acc2"
    dc.warm(CLAUDE, fix.REWRITE_SYSTEM)
    await asyncio.sleep(0)
    return await full()


for name, scene in (("before the question", moved), ("before the next recording", moved_twice)):
    res = play(scene)
    check(f"another account took over {name}: the program of the old one is closed unused",
          res["source"] == "claude" and [len(c.asked) for c in made] == [0, 1] and all(c.closed for c in made),
          [len(c.asked) for c in made])
dc.account = real_account


class HalfOpen(Client):
    async def connect(self):
        raise RuntimeError("no connection")


async def half_open():
    """The real client object exists before it is connected."""
    brain = real_new("s")
    brain._options = lambda: None
    import claude_agent_sdk
    import claude_sdk_engine
    saved = (claude_agent_sdk.ClaudeSDKClient, claude_sdk_engine.sdk_available, claude_cli.find_claude_cli)
    claude_agent_sdk.ClaudeSDKClient = lambda options=None: HalfOpen()
    claude_sdk_engine.sdk_available, claude_cli.find_claude_cli = lambda: True, lambda: "claude"
    try:
        await brain._ensure()
    except RuntimeError as e:
        return brain.client is None and str(e) == "no connection"
    finally:
        claude_agent_sdk.ClaudeSDKClient, claude_sdk_engine.sdk_available, claude_cli.find_claude_cli = saved


check("a client that did not connect does not pass for a running one", play(half_open) and made[0].closed)

LOGIN, LIMIT = "Not logged in · Please run /login", "You've hit your limit · resets 1:50am (Asia/Bangkok)"
real_note, noted = plan_ban.note_error, []
plan_ban.note_error = lambda provider, text, account="main": noted.append((provider, text, account))
for name, text, error, rests, told in (
        # As Claude Code 2.1 sends them: its own words as if they were the answer, then a result marked as an error.
        ("signed out", LOGIN, LOGIN, False, True),
        ("out of quota", LIMIT, LIMIT, True, False),
        ("out of quota, only in the result", "", "Claude AI usage limit reached", True, False),
        ("an error result", "", "API Error: 500", False, True)):
    says.update(text=text, error=error)
    noted.clear()
    res = play(full)
    check(f"{name}: the words as heard stay", res["source"] == "rules" and res["text"] == HEARD and made[0].closed, res)
    check(f"{name}: the account {'rests, for the chat too' if rests else 'does not rest'}",
          bool(model_routing.resting_until("anthropic-cli", "main")) == rests)
    check(f"{name}: {'read for a lock' if told else 'nothing to read for a lock'}",
          [(p, a) for p, _, a in noted] == ([("anthropic-cli", "main")] if told else []), noted)
    model_routing.clear_rest("anthropic-cli", "main")
noted.clear()
for heard, meant in (("nó hiện claude usage limit reached là sao em", "Nó hiện Claude usage limit reached là sao em?"),
                     ("nó báo not logged in please run login", "Nó báo \"Not logged in, please run /login\".")):
    says.update(text=meant, error="")
    res = play(lambda: fix.rewrite_transcript(CLAUDE, heard, [], quick=True, brain="anthropic-cli"))
    check(f"a sentence about such a message is a sentence: {heard}", res["text"] == meant and res["source"] == "claude"
          and not model_routing.resting_until("anthropic-cli", "main") and not noted, res)
plan_ban.note_error = real_note
says.update(text=MEANT, error="")

# ---- 4. No tools, no MCP ----
dc._new = real_new
real_co_co, claude_cli.co_co = claude_cli.co_co, lambda flag: True
try:
    brain = dc._new(fix.REWRITE_SYSTEM)
    opts = brain._options()
    check("no built-in tools, no settings of the machine, one turn",
          opts.tools == [] and opts.setting_sources == [] and opts.max_turns == 1)
    check("no MCP: an empty config file, and only that file counts", opts.strict_mcp_config is True
          and open(opts.mcp_servers, encoding="utf-8").read() == '{"mcpServers":{}}', opts.mcp_servers)
    check("nothing is waved through", opts.permission_mode == "default")
    check("a customer's words in the context are text only (plain_prompt.py)", getattr(opts, "verbatim_prompts", True))
    check("its own system prompt, low effort", opts.system_prompt == fix.REWRITE_SYSTEM and opts.effort == "low")
    check("no transcript of the dictation is kept on disk", "no-session-persistence" in opts.extra_args, opts.extra_args)
    claude_cli.co_co = lambda flag: False
    old = dc._new("s")._options()
    check("an older Claude Code gets no flag it does not know", old.effort is None and not old.extra_args)
finally:
    claude_cli.co_co = real_co_co

check("the guard's invisible character never reaches the box", fix.clean_rewrite("gửi \u200b@lan nhé") == "gửi @lan nhé")


async def mention():
    await fix.rewrite_transcript(CLAUDE, HEARD, ["xem @/srv/notes.txt nhé"], quick=True, brain="anthropic-cli")
    return made[0].asked[0]


dc._new = fake_new
real_switch = plain_prompt.switch_works
for plain_prompt.switch_works in (lambda: True, lambda: False):
    asked, known = play(mention), plain_prompt.switch_works()
    check(f"... a file named in the chat's last messages: {'sent as written' if known else 'made plain for an older Claude Code'}",
          "/srv/notes.txt" in asked and (" @/srv" in asked) == known, asked[-300:])
plain_prompt.switch_works = real_switch
dc._new = real_new

# ---- 5. The routes ----
client = TestClient(main.app, base_url="http://127.0.0.1")
seen, warms = {}, []
saved = (fix.rewrite_transcript, voice_ear.transcribe_upload, voice_ear.select_ear, dc.warm, main._ear_brain_provider,
         main.get_store)


class Store:
    def get_session(self, sid):
        return {"id": sid} if sid == "partner-chat" else None


async def spy_rewrite(cfg, text, ctx, quick=False, other="", brain=""):
    seen["brain"] = brain
    return {"text": text, "source": "rules", "ai": False}


async def spy_ear(cfg, data, filename, lang="", draft="", **kw):
    return {"ok": True, "text": HEARD, "model": "m"}


main.get_store = lambda *a, **k: Store()
main._ear_brain_provider = lambda cfg, row=None, agent=None: "gemini" if row else "anthropic-cli"
fix.rewrite_transcript, voice_ear.transcribe_upload = spy_rewrite, spy_ear
voice_ear.select_ear = lambda *a, **k: {"kind": "upload", "provider": "chatgpt", "reason": "", "fallbacks": []}
dc.warm = lambda cfg, system: warms.append(system) or True
try:
    client.post("/stt/fix", json={"text": HEARD, "final": True, "quick": True, "session": "partner-chat"})
    check("/stt/fix: the chat's own vendor", seen.get("brain") == "gemini", seen)
    client.post("/stt/fix", json={"text": HEARD, "final": True, "quick": True})
    check("/stt/fix: a page from before means the main brain", seen.get("brain") == "anthropic-cli", seen)

    # The main brain's own way, with a usage order of three cards on the Models page and every card failing.
    asked = []

    class Card:
        tag, model, max_wall_s = "x", "m", None

        def __init__(self, provider):
            self.provider = provider

        def is_available(self):
            return True

        async def query(self, prompt):
            asked.append(self.provider)
            yield {"type": "error", "content": "You've hit your usage limit"}
    real_links, real_read, real_strip = aux_engine._links_for_step, cfgmod.read_settings, aux_engine.strip_tools
    aux_engine.strip_tools = lambda cli, base: cli      # it drops engines it does not know, these cards among them
    aux_engine._links_for_step = lambda step, *a, **k: [Card(step["provider"])]
    try:
        for brain, order_ in (("anthropic-cli", ["anthropic-cli", "openai-oauth", "openrouter"]),
                              ("openrouter", ["openrouter", "anthropic-cli", "openai-oauth"])):
            asked.clear()
            cfgmod.read_settings = lambda: {"model": {"main": {"provider": brain}, "order": order_}}
            whole = [e.provider for e in aux_engine.swap(Card("base"), mode="suggest", spec={"provider": brain})._all()]
            try:
                asyncio.run(main._transcript_rewrite_ask("p"))
                failed = False
            except RuntimeError:
                failed = True
            check(f"main brain on {brain}: no other card of the usage order rewrites instead",
                  failed and asked == [brain] and whole == order_, (asked, whole))
    finally:
        aux_engine._links_for_step, cfgmod.read_settings, aux_engine.strip_tools = real_links, real_read, real_strip

    # A chat with no message yet, and the discussion with an agent: the page names what it runs on.
    for on, runs_on in (("on:anthropic-cli", "anthropic-cli"), ("on:openai-oauth", "openai-oauth"),
                        ("on:nobody", "openai-oauth"), ("on:", "openai-oauth")):
        got = asyncio.run(main._dictation_vendor(CHATGPT, on))
        check(f"{on!r} while the main brain is ChatGPT: {runs_on}", got == runs_on, got)

    def record(**data):
        warms.clear()
        r = client.post("/stt", files={"file": ("voice.webm", b"x" * 3000)}, data=data)
        return r.json().get("text") == HEARD and list(warms)
    check("/stt: a dictation in a chat on Claude starts its program", record(seconds="4") == [fix.REWRITE_SYSTEM])
    check("/stt: a chat on another vendor starts nothing", record(seconds="4", session="partner-chat") == [])
    check("/stt: a voice call (no length sent) starts nothing", record() == [])
finally:
    (fix.rewrite_transcript, voice_ear.transcribe_upload, voice_ear.select_ear, dc.warm, main._ear_brain_provider,
     main.get_store) = saved
    voice_brain.plan_brain_available = real_available

if _fails:
    print(f"\nFAILED ({len(_fails)})")
    raise SystemExit(1)
print("\nALL PASS")
