"""A plan account its provider locked pauses the whole card instead of rotating on (2026-12-09).

    python tests/run.py plan_ban     (no network, no real CLI)

Owner, 2026-12-09: a Javis user's Antigravity account was locked ("This service has been disabled in this account for
violation of Terms of Service"). Before this a lock read as one more 403: the account rested 6 hours and the same job ran
at once on the card's next Google account. The owner keeps rotation on subscription plans; Javis must not make a lock
worse right after it happens.

Covered here:
  1. the detector (`plan_ban.is_ban_error`): the provider's sentence in an engine's own error, never a quota or sign-in
     refusal or an MCP line, and never an ANSWER, so no customer can pause the owner's card through a bot;
  2. the record: kept over a restart, one notice per card, lifted when the owner turns the account off or removes it,
     or chooses the card again;
  3. plan_accounts: a paused card has no usable account, and a caller that runs it anyway gets the LOCKED account, never
     a healthy one; the Models page marks the locked account; account folders are readable by the owner only;
  4. background work: the chain never runs another account of the locked card, but still runs the next card;
  5. chat, bots, workflow steps and team turns: the card reads as unable to run, the refusal is named for what it is,
     Javis Gate (an outside AI) cannot lift the pause, and the ChatGPT chatbot path stops rotating on a lock;
  6. the ChatGPT paths that call the plan's HTTP door themselves (owner text-only turns and image look-ups through
     bot_oauth_rotation, dictation, image vision, image generation, ChatGPT Live): a lock they meet pauses the card,
     and while it is paused they refuse without calling any account of it.
"""
from _paths import ROOT, SERVER  # noqa: F401
import asyncio
import json
import os
import stat
import tempfile
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-plan-ban-")

import config as cfgmod  # noqa: E402
import model_routing  # noqa: E402
import plan_accounts  # noqa: E402
import plan_ban  # noqa: E402
import aux_engine  # noqa: E402
import bot_oauth_rotation  # noqa: E402
import inbox  # noqa: E402
import main  # noqa: E402
import openai_oauth  # noqa: E402
import turn_context  # noqa: E402

fails = []
AGY, GPT = "antigravity-cli", "openai-oauth"
BAN = ("This service has been disabled in this account for violation of Terms of Service. "
       "Please submit an appeal to continue using this product.")
LIMIT = "You've hit your usage limit. Upgrade to Pro or try again later."
LOST = "Not logged in · Please run /login"


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
    if not cond:
        fails.append(name)


told = []
inbox.add = lambda text, **k: told.append((text, k)) or {}


def reset():
    for p in (AGY, GPT, aux_engine.CLAUDE):
        plan_ban.clear(p)
    told.clear()
    aux_engine._COOLDOWN.clear()


# ---- 1. the detector ----
check("Google's lock sentence is a lock", plan_ban.is_ban_error(BAN))
check("inside a longer engine error it still counts",
      plan_ban.is_ban_error("agy exited with code 1\nError 403: " + BAN))
check("a quota refusal is not a lock", not plan_ban.is_ban_error(LIMIT))
check("a lost sign-in is not a lock", not plan_ban.is_ban_error(LOST))
check("an MCP server's line is never the plan's",
      not plan_ban.is_ban_error("mcp server gmail: account_deactivated"))
check("OpenAI's code counts as an engine error", plan_ban.is_ban_error("Error: account_deactivated"))
check("OpenAI's sentence as engine.ev_loi_http writes it counts",
      plan_ban.is_ban_error("ChatGPT 403: Your OpenAI account has been deactivated, please check your email."))
check("empty text is nothing", not plan_ban.is_ban_error("") and not plan_ban.is_ban_error(None))

# ---- 2. the record ----
reset()
check("a card starts running", not plan_ban.paused(AGY))
check("the first lock pauses the card", plan_ban.trip(AGY, "a2", BAN) is True and plan_ban.paused(AGY))
check("the owner is told once, and the notice says what to do",
      len(told) == 1 and "a2" in told[0][1].get("dedup", "") and told[0][1].get("kind") == "system")
check("the same lock again changes nothing", plan_ban.trip(AGY, "a2", BAN) is False and len(told) == 1)
check("a second locked account is recorded without a second notice",
      plan_ban.trip(AGY, "main", BAN) is False and set(plan_ban.locked(AGY)) == {"a2", "main"} and len(told) == 1)
check("another card keeps running", not plan_ban.paused(GPT))
told.clear()
plan_ban.trip(GPT, "main", BAN)
one = told[0][0] if told else ""
check("on a card with one account the notice does not send the owner to a list the page does not draw",
      ("chọn lại thẻ" in one or "choose the card" in one) and "danh sách" not in one and "account list" not in one)
plan_ban.clear(GPT)
told.clear()
plan_ban._cache.update(key=None, data={})
check("the pause is kept over a restart", plan_ban.paused(AGY))
check("the file holds no more than the provider's sentence",
      json.loads(plan_ban._path().read_text(encoding="utf-8"))[AGY]["a2"]["text"].startswith("This service"))
check("forgetting one of two locked accounts keeps the pause",
      plan_ban.forget(AGY, ["a2"]) and plan_ban.paused(AGY))
check("forgetting the last one lifts it", plan_ban.forget(AGY, ["main"]) and not plan_ban.paused(AGY))
plan_ban.trip(AGY, "a2", BAN)
check("choosing the card again lifts every lock of it", plan_ban.clear(AGY) and not plan_ban.paused(AGY))
check("clearing a card with no lock says so", plan_ban.clear(AGY) is False)

# ---- 3. plan_accounts ----
reset()
m = {}
plan_accounts.add(m, GPT, "a2", "Plus 2")
folder = plan_accounts.home(GPT, "a2")
(folder / "auth.json").write_text(json.dumps({"tokens": {"access_token": "x"}}), encoding="utf-8")
check("both accounts can run", [a["id"] for a in plan_accounts.usable(m, GPT)] == ["main", "a2"])
plan_ban.trip(GPT, "a2", BAN, tell=False)
check("a paused card has no usable account", plan_accounts.usable(m, GPT) == [] and plan_accounts.pick(m, GPT) is None)
check("a caller that runs it anyway gets the locked account, never a healthy one",
      (plan_accounts.fallback(m, GPT) or {}).get("id") == "a2" and plan_accounts.current(m, GPT) == "a2"
      and plan_accounts.run_env(m, GPT)[0] == "a2")
rows = {r["id"]: r for r in plan_accounts.view(m, GPT)}
check("the Models page marks the locked account", rows["a2"]["locked"] is True and rows["main"]["locked"] is False)
plan_accounts.save(m, GPT, [{"id": "main"}, {"id": "a2", "enabled": False}])
check("turning the locked account off lifts the pause", not plan_ban.paused(GPT))
check("and the other accounts run again", [a["id"] for a in plan_accounts.usable(m, GPT)] == ["main"])
plan_accounts.save(m, GPT, [{"id": "main"}, {"id": "a2", "enabled": True}])
plan_ban.trip(GPT, "a2", BAN, tell=False)
plan_accounts.save(m, GPT, [{"id": "main"}], removed=["a2"])
check("removing the locked account lifts the pause too", not plan_ban.paused(GPT))
plan_accounts.add(m, GPT, "a2", "Plus 2")      # removed just above: signed in again
(plan_accounts.home(GPT, "a2") / "auth.json").write_text(json.dumps({"tokens": {"access_token": "x"}}), "utf-8")
plan_ban.trip(GPT, "a2", BAN, tell=False)
plan_accounts.save(m, GPT, [{"id": "a2", "enabled": True}, {"id": "main", "label": "renamed"}])
check("renaming or reordering does not lift it", plan_ban.paused(GPT) and plan_accounts.current(m, GPT) == "a2")
plan_ban.clear(GPT)
if os.name != "nt":
    f2 = plan_accounts.home(GPT, "a3")
    modes = [stat.S_IMODE(p.stat().st_mode) for p in (f2, f2.parent, plan_accounts.root())]
    check("an account's login folder is readable by the owner only", modes == [0o700] * 3, oct(modes[0]))
    os.chmod(f2, 0o755)
    plan_accounts.home(GPT, "a3")
    check("an older folder is locked down on its next run", stat.S_IMODE(f2.stat().st_mode) == 0o700)


# ---- 4. background work ----
class Link:
    def __init__(self, provider, account="", events=None, plan=True):
        if plan:
            self.account_provider, self.account_id = provider, account
        else:
            self.provider = provider
        self.model = "m"
        self.events = events or []
        self.ran = 0

    def is_available(self):
        return True

    def reset_session(self):
        pass

    async def query(self, prompt):
        self.ran += 1
        for ev in self.events:
            yield ev


def run(chain):
    async def go():
        return [ev async for ev in chain.query("job")]
    return asyncio.run(go())


FINAL = {"type": "final", "content": "done"}
reset()
a1 = Link(AGY, "main", [{"type": "error", "content": BAN}])
a2 = Link(AGY, "a2", [FINAL])
other = Link("openrouter", events=[FINAL], plan=False)
out = run(aux_engine._FallbackChain([a1, a2, other]))
check("a lock never moves the job to the card's next Google account", (a1.ran, a2.ran) == (1, 0))
check("the next card still does the job", other.ran == 1 and out[-1].get("content") == "done")
check("the card is paused, the owner told once", plan_ban.paused(AGY) and len(told) == 1)
b1, b2, o2 = Link(AGY, "main", [FINAL]), Link(AGY, "a2", [FINAL]), Link("openrouter", events=[FINAL], plan=False)
run(aux_engine._FallbackChain([b1, b2, o2]))
check("later jobs skip every account of the paused card", (b1.ran, b2.ran, o2.ran) == (0, 0, 1))
reset()
c1 = Link(AGY, "main", [{"type": "final", "content": BAN}])
c2 = Link(AGY, "a2", [FINAL])
run(aux_engine._FallbackChain([c1, c2]))
check("a background answer that quotes the sentence (an email, a web page) never pauses the card",
      not plan_ban.paused(AGY) and c1.ran == 1)
c3 = Link(AGY, "main", [{"type": "final", "content": "Not logged in · Please run /login. " + BAN}])
c4 = Link(AGY, "a2", [FINAL])
run(aux_engine._FallbackChain([c3, c4]))
check("nor does an answer that only looks like a sign-in failure", not plan_ban.paused(AGY) and c4.ran == 1)
reset()
c5 = Link(AGY, "main", [{"type": "final", "is_error": True, "content": BAN}])
c6 = Link(AGY, "a2", [FINAL])
run(aux_engine._FallbackChain([c5, c6]))
check("a failed final carrying the provider's sentence does trip it", plan_ban.paused(AGY) and c6.ran == 0)
reset()
d1, d2 = Link(AGY, "main", [{"type": "error", "content": "429 RESOURCE_EXHAUSTED quota"}]), Link(AGY, "a2", [FINAL])
run(aux_engine._FallbackChain([d1, d2]))
check("out of quota still rotates to the next account, as before", d2.ran == 1 and not plan_ban.paused(AGY))
lone = Link(AGY, "a2", [FINAL])
plan_ban.trip(AGY, "a2", BAN, tell=False)
eng = aux_engine._chain_of([lone])
out = run(eng)
check("a lone background link on a paused card is refused here, never sent to the locked account",
      isinstance(eng, aux_engine._FallbackChain) and lone.ran == 0 and out and out[-1].get("type") == "error")
reset()
check("a lone link on a running card stays itself", aux_engine._chain_of([lone]) is lone)
base = Link(aux_engine.CLAUDE, "main", [FINAL])
check("a text-only turn on a running card still gets its lone link back", aux_engine.strip_tools(base, base) is base)
plan_ban.trip(aux_engine.CLAUDE, "main", BAN, tell=False)
eng = aux_engine.strip_tools(aux_engine._chain_of([base]), base)
out = run(eng)
check("a text-only turn (group judge, next-prompt hint) keeps the refusal, never calls the locked account",
      isinstance(eng, aux_engine._FallbackChain) and base.ran == 0 and out and out[-1].get("type") == "error")
reset()
e1 = Link("openrouter", events=[{"type": "error", "content": "Error: account_deactivated"}], plan=False)
e2 = Link("openrouter", events=[FINAL], plan=False)
run(aux_engine._FallbackChain([e1, e2]))
check("an API key card is never paused (a key is not a plan account)", not plan_ban.paused("openrouter"))

# ---- 5. chat, bots, workflow steps, team turns ----
reset()
mcfg = cfgmod.read_settings().get("model") or {}
check("a running card is not marked", not main._signed_out_until(AGY))
plan_ban.trip(AGY, "main", BAN, tell=False)
check("a paused card reads as unable to run for every route", main._signed_out_until(AGY) > 0
      and main._route_ready(mcfg, AGY) is False)
view = main._route_view(mcfg, {"pinned_provider": AGY, "pinned_model": "m"}, run=("openrouter", "api", "k", "x"))
check("the composer says the chosen card is paused, never that it needs a sign-in",
      view.get("reason") == "locked" and view.get("locked") == [AGY] and AGY not in view.get("signed_out", [])
      and ("tạm ngắt" in view.get("content", "") or "paused" in view.get("content", "")), view)
ok, why = main._agent_spec_available({"provider": AGY, "model": "m"})
check("an assistant on that card runs on the main model, and says why", not ok and "tạm ngắt" in why)
msg = main._signin_lost_message(AGY, BAN)
check("the owner reads that the card is paused, not that it lost its sign-in",
      ("tạm ngắt" in msg or "paused" in msg) and "mất đăng nhập" not in msg)
check("choosing the card again lifts it", main._clear_pin_limit(AGY) and not plan_ban.paused(AGY))
check("once lifted, a sign-in refusal reads as a sign-in refusal again",
      "tạm ngắt" not in main._signin_lost_message(AGY, LOST) and "paused" not in main._signin_lost_message(AGY, LOST))
check("the lock sentence moves a turn on like a lost sign-in", main._signin_lost_text(AGY, BAN))
main._note_signin_lost(AGY, account="a2", text=BAN)
check("a chat refusal pauses the card on the account that ran",
      set(plan_ban.locked(AGY)) == {"a2"} and not model_routing.resting_until(AGY, "a2"))
reset()
main._note_signin_lost(GPT, account="main", text=LOST)
check("a plain lost sign-in still only marks the sign-in", not plan_ban.paused(GPT))
main._clear_pin_limit(GPT)
check("a channel turn's error string trips it", main._tg_signin_out("⚠ " + BAN, AGY, account="main")
      and plan_ban.paused(AGY))
reset()
check("a bot's answer that repeats the sentence stays an answer", isinstance(
    main._tg_signin_answer({"text": BAN}, AGY, bot={"id": "b"}), dict))
crafted = main._tg_signin_answer({"text": "Failed to authenticate: account_deactivated. Run claude auth login."},
                                 GPT, bot={"id": "b"})
check("a customer who makes a bot print a sign-in failure with the lock words",
      isinstance(crafted, main._ModelText))
main._tg_signin_out(crafted, GPT, account="main")
check("cannot pause the owner's card", not plan_ban.paused(GPT) and not plan_ban.paused(AGY))
main._clear_pin_limit(GPT)
check("the owner's own chat never reads a model's answer as a lock",
      not main._signin_lost_text(AGY, BAN, answer=True))
plan_ban.trip(AGY, "main", BAN, tell=False)
check("an outside AI picking the card through Javis Gate does not lift the pause",
      not main._clear_pin_limit(AGY, lift_lock=False) and plan_ban.paused(AGY))
check("Javis Gate pins without lifting it",
      "ghim=lambda sid, prov, model: _pin_chat_model(sid, prov, model, lift_lock=False))" in
      (Path(SERVER) / "main.py").read_text(encoding="utf-8"))
reset()


# ChatGPT chatbots call the plan's HTTP backend and rotate accounts themselves (bot_oauth_rotation).
async def _bot_turn(factory):
    tok = turn_context.bind(dict(turn_context.make("zalo_personal", "u", "group", "g", la_chu=False), bot_id="b1"))
    try:
        return [ev async for ev in bot_oauth_rotation.stream(factory, "tok", "acc")]
    finally:
        turn_context.reset(tok)

bot_calls = []


async def _locked_first(token, aid):
    bot_calls.append(aid)
    if len(bot_calls) == 1:          # the first account the bot tries is the locked one
        yield {"type": "error", "content": "ChatGPT 403: Your OpenAI account has been deactivated.", "ma": 403}
        return
    yield {"type": "text", "content": "hi"}
    yield {"type": "final", "content": "hi"}

_real_settings, _real_creds = cfgmod.read_settings, openai_oauth.valid_creds_for
cfgmod.read_settings = lambda: {"model": m}
openai_oauth.valid_creds_for = lambda aid: {"access_token": "t-" + aid, "account_id": "chat-" + aid}
try:
    got = asyncio.run(_bot_turn(_locked_first))
finally:
    cfgmod.read_settings, openai_oauth.valid_creds_for = _real_settings, _real_creds
check("a ChatGPT chatbot stops on a lock instead of trying account 2",
      len(bot_calls) == 1 and got and got[-1].get("type") == "error" and plan_ban.paused(GPT), bot_calls)
reset()
src = (Path(SERVER) / "main.py").read_text(encoding="utf-8")
check("every sign-in mark hands over the refusal, so a lock is told apart",
      src.count("_note_signin_lost(_lost, account=_turn_acc.get(_lost), text=raw)") == 1
      and "_note_signin_lost(prov, account=account, text=out)" in src
      and "text=error.detail)" in src
      and "_note_signin_lost, prov, acc, None, lost if isinstance(lost, str) else \"\")" in src
      and 'lost = (raw if t == "error" else "") or True' in src
      and '_limit_frame(_ModelText(final_text), "claude-code",' in src)
reset()


# ---- 6. ChatGPT paths that call the plan's HTTP door themselves ----
import signin_loss  # noqa: E402
import stt  # noqa: E402
import image_gen  # noqa: E402
import image_vision  # noqa: E402
import codex_realtime  # noqa: E402
import voice_live  # noqa: E402

GPT_LOCK = "ChatGPT 401: Your OpenAI account has been deactivated, please check your email for more information."


async def _owner_turn(factory):
    return [ev async for ev in bot_oauth_rotation.stream(factory, "tok", "acc")]

owner_calls = []


async def _gpt_locked(token, aid):
    owner_calls.append(token)
    yield {"type": "error", "content": GPT_LOCK}


async def _one_error(text):
    yield {"type": "error", "content": text}


async def _gpt_ok(token, aid):
    owner_calls.append(token)
    yield {"type": "text", "content": "hi"}
    yield {"type": "final", "content": "hi"}

reset()
got = asyncio.run(_owner_turn(_gpt_locked))
check("an owner text-only turn or image look-up on account 1 pauses the card when the provider locks it",
      plan_ban.paused(GPT) and "main" in plan_ban.locked(GPT) and got[-1].get("content") == GPT_LOCK)
check("the owner is told once", len([t for t in told if "plan-ban:openai-oauth" in t[1].get("dedup", "")]) == 1, told)
owner_calls.clear()
got = asyncio.run(_owner_turn(_gpt_ok))
stop = plan_ban.refusal(GPT)
check("while paused, the shared ChatGPT door refuses before any request (owner turns)",
      owner_calls == [] and got == [{"type": "error", "content": stop}], got)
got = asyncio.run(_bot_turn(_gpt_ok))
check("... and bot turns, on a one-account install too", owner_calls == [] and got[-1].get("content") == stop)
check("the refusal names the card and is neither a lock nor a lost sign-in, so it marks nothing",
      "ChatGPT" in stop and not plan_ban.is_ban_error(stop) and not signin_loss.is_signin_error(stop), stop)
reset()
check("a running card gives no refusal", plan_ban.refusal(GPT) == "")
got = asyncio.run(_owner_turn(lambda t, a: _one_error("ChatGPT 429: " + LIMIT)))
check("a quota refusal on account 1 never pauses the card", not plan_ban.paused(GPT))


# Dictation: the ChatGPT ear posts to the plan's transcribe endpoint itself.
class _FakeHTTP:
    calls = []
    answer = (200, {"text": "xin chào"})

    def __init__(self, *a, **k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def post(self, url, **k):
        _FakeHTTP.calls.append((url, k.get("headers", {}).get("Authorization")))
        code, body = _FakeHTTP.answer

        class R:
            status_code = code

            def json(self):
                return body
        return R()

_real_client, _real_ready = stt.httpx.AsyncClient, stt._api_ready
stt.httpx.AsyncClient = _FakeHTTP


async def _same(data, name):
    return data, name

stt._api_ready = _same
try:
    reset()
    _FakeHTTP.answer = (401, {"error": {"message": "Your OpenAI account has been deactivated, please check your email.",
                                        "code": "account_deactivated"}})
    r = asyncio.run(stt.chatgpt_nghe(b"abc", "v.webm", "tok-1"))
    check("dictation on account 1 pauses the card when the provider locks it",
          not r["ok"] and plan_ban.paused(GPT) and "main" in plan_ban.locked(GPT), r)
    _FakeHTTP.calls.clear()
    _FakeHTTP.answer = (200, {"text": "xin chào"})
    r = asyncio.run(stt.chatgpt_nghe(b"abc", "v.webm", "tok-1"))
    check("while paused, dictation hands the sentence to the next ear without calling ChatGPT",
          not r["ok"] and r["ly_do"] == "loi" and _FakeHTTP.calls == [], (r, _FakeHTTP.calls))
    reset()
    _FakeHTTP.answer = (429, {"error": {"message": LIMIT}})
    asyncio.run(stt.chatgpt_nghe(b"abc", "v.webm", "tok-1"))
    check("a dictation quota refusal never pauses the card", not plan_ban.paused(GPT))
finally:
    stt.httpx.AsyncClient, stt._api_ready = _real_client, _real_ready
reset()

# Image vision (the brain's image look tool).
_real_vc, _real_look, _real_ref = openai_oauth.valid_creds, image_vision._look_once, image_gen.read_reference_image
looks = []
openai_oauth.valid_creds = lambda: {"access_token": "tok-1", "account_id": "acc-1"}
image_gen.read_reference_image = lambda p, root=None, **kw: {"ok": True, "data_url": "data:image/png;base64,AA=="}


async def _look_locked(payload, headers, timeout_s):
    looks.append(headers.get("Authorization"))
    return [], "", "ChatGPT 401: " + GPT_LOCK.split(": ", 1)[1], 401


async def _look_answer(payload, headers, timeout_s):
    looks.append(headers.get("Authorization"))
    return ["Your OpenAI account has been deactivated"], "", "", 0   # the MODEL describing a screenshot

image_vision._look_once = _look_answer
try:
    r = asyncio.run(image_vision.describe_images(["a.png"]))
    check("an image whose description quotes the lock sentence never pauses the card",
          r["ok"] and not plan_ban.paused(GPT), r)
    image_vision._look_once = _look_locked
    r = asyncio.run(image_vision.describe_images(["a.png"]))
    check("image vision on account 1 pauses the card when the provider locks it",
          not r["ok"] and plan_ban.paused(GPT) and "main" in plan_ban.locked(GPT), r)
    looks.clear()
    r = asyncio.run(image_vision.describe_images(["a.png"]))
    check("while paused, image vision refuses without calling ChatGPT",
          not r["ok"] and r["error"] == plan_ban.refusal(GPT) and looks == [], (r, looks))
    reset()

    async def _look_stream_locked(payload, headers, timeout_s):
        return [], "", GPT_LOCK.split(": ", 1)[1], 0      # the provider's error inside the stream

    image_vision._look_once = _look_stream_locked
    r = asyncio.run(image_vision.describe_images(["a.png"]))
    check("a lock reported inside the image vision stream pauses the card too", not r["ok"] and plan_ban.paused(GPT), r)
finally:
    image_vision._look_once = _real_look
reset()

# Image generation: rotates accounts on quota, so a lock must stop it on the spot.
_real_order, _real_vcf, _real_once = image_gen._image_account_order, openai_oauth.valid_creds_for, image_gen._mot_luot
image_gen._image_account_order = lambda: ["main", "a2"]
openai_oauth.valid_creds_for = lambda aid: {"access_token": "tok-" + aid, "account_id": "acc-" + aid}
made = []


async def _draw_locked(payload, headers, timeout_s):
    made.append(headers.get("Authorization"))
    return None, GPT_LOCK, 401

image_gen._mot_luot = _draw_locked
try:
    r = asyncio.run(image_gen.generate_chatgpt("a red bottle"))
    check("image generation stops on a lock and never tries the card's next account",
          not r["ok"] and len(made) == 1 and plan_ban.paused(GPT) and "main" in plan_ban.locked(GPT), (r, made))
    made.clear()
    r = asyncio.run(image_gen.generate_chatgpt("a red bottle"))
    check("while paused, image generation refuses without calling any account",
          not r["ok"] and r["error"] == plan_ban.refusal(GPT) and made == [], (r, made))
    reset()
    made.clear()

    async def _draw_locked_429(payload, headers, timeout_s):
        made.append(headers.get("Authorization"))
        return None, GPT_LOCK, 429      # a status that alone would move image generation to the next account

    image_gen._mot_luot = _draw_locked_429
    r = asyncio.run(image_gen.generate_chatgpt("a red bottle"))
    check("a lock stops image generation even when its status reads as a quota refusal",
          not r["ok"] and len(made) == 1 and plan_ban.paused(GPT), made)
finally:
    image_gen._image_account_order, openai_oauth.valid_creds_for, image_gen._mot_luot = _real_order, _real_vcf, _real_once
    openai_oauth.valid_creds, image_gen.read_reference_image = _real_vc, _real_ref
reset()

# ChatGPT Live (voice calls): it picks the card's next account on quota, so a paused card must not open a call at all.
_real_find = codex_realtime._find_cli
codex_realtime._find_cli = lambda: "/usr/bin/codex"
try:
    cfg_live = {"model": {"openai_oauth": {"access_token": "t"}}}
    check("ChatGPT Live runs on a running card", codex_realtime.realtime_available(cfg_live) == (True, ""))
    live = voice_live.ChatGPTLive(account="a2", app_server_getter=lambda *a: None)
    live.translate({"method": "thread/realtime/error", "params": {"message": GPT_LOCK}})
    check("a lock met in a call pauses the card on the account the call ran on",
          plan_ban.paused(GPT) and "a2" in plan_ban.locked(GPT), plan_ban.locked(GPT))
    check("while paused, a call does not open ChatGPT Live and says why",
          codex_realtime.realtime_available(cfg_live) == (False, "locked") and "locked" in voice_live.CHATGPT_UNAVAILABLE)
    reset()
    live.translate({"method": "thread/realtime/error", "params": {"message": LIMIT}})
    check("a quota error in a call never pauses the card", not plan_ban.paused(GPT))
finally:
    codex_realtime._find_cli = _real_find
reset()
import voice_brain  # noqa: E402
cfg_brain = {"model": {"openai_oauth": {"access_token": "t"}}}
check("the call's quick-reply brain may use ChatGPT on a running card", voice_brain.plan_brain_available("codex", cfg_brain))
plan_ban.trip(GPT, "main", GPT_LOCK, tell=False)
check("... but not while the card is paused (every spoken turn would be refused)",
      not voice_brain.plan_brain_available("codex", cfg_brain))
reset()

# Account 1 locked, then turned off by the owner (what the notice asks): the card runs on account 2, and the paths that
# always use account 1's token (dictation, image vision, text-only turns) must not pause it again.
m_off = {}
plan_accounts.add(m_off, GPT, "a2", "Plus 2")
(plan_accounts.home(GPT, "a2") / "auth.json").write_text(json.dumps({"tokens": {"access_token": "x"}}), "utf-8")
_rs = cfgmod.read_settings
cfgmod.read_settings = lambda: {"model": m_off}
try:
    plan_ban.trip(GPT, "main", GPT_LOCK)
    plan_accounts.save(m_off, GPT, [{"id": "main", "enabled": False}, {"id": "a2", "enabled": True}])
    check("turning the locked account 1 off lets the card run on account 2",
          not plan_ban.paused(GPT) and [a["id"] for a in plan_accounts.usable(m_off, GPT)] == ["a2"])
    owner_calls.clear()
    asyncio.run(_owner_turn(_gpt_locked))
    check("a text-only turn that still meets account 1's lock does not pause the card again",
          not plan_ban.paused(GPT) and owner_calls == ["tok"])
    check("nor does dictation or image vision (any account-1 path)", not plan_ban.note_error(GPT, GPT_LOCK)
          and not plan_ban.paused(GPT))
    plan_ban.trip(GPT, "a2", GPT_LOCK, tell=False)
    check("a lock on an account that is still on pauses the card as before", plan_ban.paused(GPT))
    reset()
    plan_accounts.save(m_off, GPT, [{"id": "main", "enabled": False}], removed=["a2"])
    check("a card left with only a switched-off account 1 still pauses on its lock and tells the owner",
          plan_ban.note_error(GPT, GPT_LOCK) and plan_ban.paused(GPT) and len(told) == 1, told)
finally:
    cfgmod.read_settings = _rs
reset()
# 2026-12-13: the Settings, Mascot, Usage and Updates pages moved from console.js to console-settings.js (lazy group
# "settings"); what this test pins about them is read from both files together.
con = (Path(ROOT) / "dashboard" / "console.js").read_text(encoding="utf-8") + "\n" + (
    Path(ROOT) / "dashboard" / "console-settings.js").read_text(encoding="utf-8")
vi = json.loads((Path(ROOT) / "dashboard" / "i18n" / "vi.json").read_text(encoding="utf-8"))
en = json.loads((Path(ROOT) / "dashboard" / "i18n" / "en.json").read_text(encoding="utf-8"))
check("the voice settings card explains a paused card in both languages",
      'locked: "settings.vc_detail_locked"' in con and vi.get("settings.vc_detail_locked")
      and en.get("settings.vc_detail_locked"))
reset()
print()
if fails:
    print(f"ĐỎ {len(fails)} mục")
    raise SystemExit(1)
print("Tất cả xanh.")
