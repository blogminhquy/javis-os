"""ChatGPT Live when OpenAI answers 404 on the address Codex opens calls at.

    python tests/run.py voice_live_call_routes      (no network, no Codex)

Report 28/12/2026: a call failed with `unexpected status 404 Not Found: {"detail":"Not Found"}, url:
https://chatgpt.com/backend-api/codex/realtime/calls...` and the whole raw line was shown to the person calling. Pins:
  - Codex's own address is tried first and, when it works, the request is exactly what it was before;
  - after a 404 (and only a 404) the same offer goes to the next known route, on a fresh thread, while the events()
    loop that is already reading keeps running and late notices of the old thread are dropped;
  - the route that worked is used first by the next call on the same app-server;
  - no route works after a 404 (more 404s, another refusal, no answer at all): the page gets code "refused", calls skip that account for a while (next ChatGPT account,
    then Live with an API key, then Basic) and chat on the account is not touched;
  - the screen shows the code in plain words, never the address, the body or the request ids.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-live-routes-"))
os.environ.setdefault("JAVIS_STATE_DIR", str(_TMP / "state"))
_FAKE_HOME = _TMP / "home"
(_FAKE_HOME / ".codex").mkdir(parents=True, exist_ok=True)
os.environ["HOME"] = str(_FAKE_HOME)
os.environ["USERPROFILE"] = str(_FAKE_HOME)
os.environ.pop("CODEX_HOME", None)
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import codex_realtime  # noqa: E402
import model_routing  # noqa: E402
import plan_accounts  # noqa: E402
import voice_call  # noqa: E402
import voice_live  # noqa: E402

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra) + "]") if extra and not cond else ""))
    if not cond:
        _fails.append(name)


PROV = "openai-oauth"
NOT_FOUND = ('unexpected status 404 Not Found: {"detail":"Not Found"}, url: https://chatgpt.com/backend-api/codex/'
             'realtime/calls?intent=quicksilver&architecture=avas, cf-ray: a1b2c3-SIN, request id: 0000-1111')
BUSY = ('unexpected status 503 Service Unavailable: upstream, url: https://chatgpt.com/backend-api/codex/realtime/'
        'calls, cf-ray: a1b2c3-SIN')
FORBIDDEN = NOT_FOUND.replace("404 Not Found", "403 Forbidden")
RETRIED = "exceeded retry limit, last status: 429 Too Many Requests, request id: 0000-1111"
BAD_REQUEST = '{"error": {"message": "Unknown model.", "type": "invalid_request_error", "param": null}}'
SILENT = object()
QUOTA = "You've hit your usage limit. Upgrade to Pro or try again at 8:42 AM."


class FakeServer:
    """One Codex app-server: `answers[i]` is what the i-th realtime/start gets, an error text or None for an answer."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.threads, self.starts, self.unsubscribed = [], [], []
        self.queues = {}
        self.call_route = ""

    async def request(self, method, params=None, timeout=30.0):
        params = params or {}
        if method == "thread/start":
            self.threads.append(params)
            return {"thread": {"id": f"th-{len(self.threads)}"}}
        if method == "thread/realtime/start":
            self.starts.append(params)
            error = self.answers.pop(0)
            tid = params["threadId"]
            if error is SILENT:
                pass
            elif error is None:
                self.push(tid, "thread/realtime/sdp", sdp="v=0 answer " + tid)
            else:
                self.push(tid, "thread/realtime/error", message=error)
                self.push(tid, "thread/realtime/closed", reason="error")   # the old thread's last word
        return {}

    def push(self, thread_id, method, **params):
        self.queues[thread_id].put_nowait({"method": method, "params": dict(params, threadId=thread_id)})

    def subscribe(self, thread_id, queue=None):
        self.queues[thread_id] = queue if queue is not None else asyncio.Queue()
        return self.queues[thread_id]

    def unsubscribe(self, thread_id):
        self.unsubscribed.append(thread_id)


async def open_call(srv, account="main"):
    """(provider, answer or None, error or None, events the page would get)."""
    async def getter(home=None):
        return srv

    prov = voice_live.ChatGPTLive(app_server_getter=getter, account=account)
    await prov.connect()
    events = []

    async def read():
        async for ev in prov.events():
            events.append(ev)

    reader = asyncio.ensure_future(read())
    answer = error = None
    try:
        answer = await asyncio.wait_for(prov.start_webrtc("v=0 offer"), 5)
    except Exception as e:  # noqa: BLE001 - the test looks at it
        error = e
    await asyncio.sleep(0.02)
    reader.cancel()
    return prov, answer, error, events


async def route_checks():
    srv = FakeServer([None])
    prov, answer, error, events = await open_call(srv)
    check("Codex's own address works: one thread, one start", answer == "v=0 answer th-1" and len(srv.threads) == 1)
    check("the first request is what it was before: no config, model or voice session id",
          "config" not in srv.threads[0] and "model" not in srv.starts[0] and "voiceSessionId" not in srv.starts[0])
    check("a call that opened leaves nothing refused", not codex_realtime.refused("main"))

    srv = FakeServer([NOT_FOUND, None, None])
    prov, answer, error, events = await open_call(srv)
    check("404: the same offer goes to the next route and the call opens",
          answer == "v=0 answer th-2" and [s["transport"]["sdp"] for s in srv.starts] == ["v=0 offer", "v=0 offer"], error)
    check("404: the next route is the desktop app's address, set through Codex's config on a fresh thread",
          srv.threads[1].get("config") == {
              "experimental_realtime_webrtc_call_base_url": "https://chatgpt.com/backend-api/wham"}, srv.threads)
    check("404: that route sends a voice session id", bool(srv.starts[1].get("voiceSessionId")))
    check("404: the page sees no error, not even the old thread's close notice", events == [], events)
    check("404: the old thread is left, the call goes on with the new one",
          srv.unsubscribed == ["th-1"] and prov.thread_id == "th-2")
    prov, answer, error, events = await open_call(srv)
    check("the next call starts at the route that worked",
          answer == "v=0 answer th-3" and bool(srv.threads[2].get("config")) and len(srv.starts) == 3)

    srv = FakeServer([NOT_FOUND, NOT_FOUND, None])
    prov, answer, error, events = await open_call(srv)
    check("two 404s: Codex's address with the model it used before",
          answer == "v=0 answer th-3" and srv.starts[2].get("model") == "gpt-live-1-codex"
          and "config" not in srv.threads[2], error)

    srv = FakeServer([BUSY])
    prov, answer, error, events = await open_call(srv)
    check("another status is not retried and refuses nothing",
          isinstance(error, voice_live.CallOpenError) and len(srv.starts) == 1 and error.frame_code == ""
          and not codex_realtime.refused("main"), error)
    check("a busy service reads as busy", "503" in str(error) and "http" not in str(error) and "cf-ray" not in str(error), error)

    srv = FakeServer([QUOTA])
    prov, answer, error, events = await open_call(srv)
    check("out of quota is not a refusal: no second route", prov.quota is not None and len(srv.starts) == 1
          and error.frame_code == "")

    srv = FakeServer([NOT_FOUND] * 3)
    prov, answer, error, events = await open_call(srv)
    text = str(error)
    check("404 on every route: the error frame carries code refused",
          getattr(error, "frame_code", "") == "refused" and len(srv.starts) == 3, error)
    check("the screen shows the code, not the address, the body or the request ids",
          "404" in text and not any(x in text for x in ("http", "detail", "cf-ray", "request id", "unexpected")), text)
    check("the account is skipped by calls for a while", codex_realtime.refused("main"))
    check("chat on the account is not resting", not model_routing.resting_until(PROV, plan_accounts.MAIN))


    codex_realtime.clear_refused("main")
    for name, answers in (("404 then 403", [NOT_FOUND, FORBIDDEN, None]), ("404 then a 400", [NOT_FOUND, BAD_REQUEST, None])):
        srv = FakeServer(answers)
        prov, answer, error, events = await open_call(srv)
        check(f"{name}: the third route is still tried", answer == "v=0 answer th-3", error)
    srv = FakeServer([NOT_FOUND, NOT_FOUND, FORBIDDEN])
    prov, answer, error, events = await open_call(srv)
    check("404 and no route left: refused, whatever the last answer was",
          getattr(error, "frame_code", "") == "refused" and codex_realtime.refused("main"), error)
    codex_realtime.clear_refused("main")
    srv = FakeServer([NOT_FOUND, QUOTA, None])
    prov, answer, error, events = await open_call(srv)
    check("404 then out of quota: the quota wins, no third route",
          prov.quota is not None and len(srv.starts) == 2 and not codex_realtime.refused("main"), error)
    wait_for, voice_live.asyncio.wait_for = asyncio.wait_for, lambda fut, t: wait_for(fut, 0.05 if t == 25 else t)
    try:
        srv = FakeServer([NOT_FOUND, SILENT, None])
        prov, answer, error, events = await open_call(srv)
        check("404 then no answer: refused at once, no third wait",
              isinstance(error, voice_live.CallTimeout) and error.frame_code == "refused" and len(srv.starts) == 2, error)
        codex_realtime.clear_refused("main")
        srv = FakeServer([SILENT, None])
        prov, answer, error, events = await open_call(srv)
        check("no answer on the first route: as before, nothing refused",
              isinstance(error, voice_live.CallTimeout) and len(srv.starts) == 1 and not codex_realtime.refused("main"), error)
    finally:
        voice_live.asyncio.wait_for = wait_for
    codex_realtime.mark_refused("main")
    model_routing.clear_rest(PROV, plan_accounts.MAIN)
    check("signing in again lifts the rest", not codex_realtime.refused("main"))
    codex_realtime.mark_refused("main")


asyncio.run(route_checks())

for raw, want in ((RETRIED, "429"), (BAD_REQUEST, "Unknown model")):
    text = voice_live.plain_call_error(raw)
    check(f"plain words for: {raw[:30]}", want in text and not any(x in text for x in ("request id", "{", "type")), text)

ev = voice_live.ChatGPTLive(app_server_getter=lambda: None).translate(
    {"method": "thread/realtime/error", "params": {"message": BUSY}})
check("mid-call: the same plain words", len(ev) == 1 and "503" in ev[0]["message"] and "http" not in ev[0]["message"], ev)
ev = voice_live.ChatGPTLive(app_server_getter=lambda: None).translate(
    {"method": "thread/realtime/error", "params": {"message": "boom"}})
check("an error with no status is shown as it is", "boom" in ev[0]["message"])

# ---- the call path while an account is refused ----
codex_realtime.realtime_available = lambda cfg: (True, "")
signed_in = {"openai_oauth": {"refresh_token": "r"}}
r = voice_call.select_call_engine({"model": signed_in, "voice": {}})
check("refused, no API key: Basic, detail refused", r["engine"] == "basic" and r["detail"] == "refused", r)
r = voice_call.select_call_engine({"model": dict(signed_in, gemini_api_key="g"), "voice": {}})
check("refused, a Gemini key: Live with the API key", r["engine"] == "api" and r["live_provider"] == "gemini", r)
two = dict(signed_in, accounts={PROV: [{"id": "main", "enabled": True}, {"id": "acc2", "label": "Work", "enabled": True}]})
folder = plan_accounts.home(PROV, "acc2")
(folder / "auth.json").write_text(json.dumps({"tokens": {"refresh_token": "r2"}}), encoding="utf-8")
r = voice_call.select_call_engine({"model": two, "voice": {}})
check("refused on account 1, account 2 signed in: still ChatGPT Live", r["engine"] == "chatgpt", r)
check("and the call runs on account 2", voice_live._chatgpt_account({"model": two}).get("account") == "acc2")
codex_realtime._REFUSED["main"] -= codex_realtime.REFUSED_REST_S + 1
r = voice_call.select_call_engine({"model": signed_in, "voice": {}})
check("after the rest ChatGPT Live is tried again", r["engine"] == "chatgpt", r)

# ---- the wiring ----
main_src = (SERVER / "main.py").read_text(encoding="utf-8")
seg = main_src[main_src.index("async def _answer_webrtc"):]
seg = seg[:seg.index("async def _run_tool")]
check("the route passes the error's code on to the page", 'frame["code"] = e.frame_code' in seg)
app = (ROOT / "dashboard" / "app.js").read_text(encoding="utf-8")
check("the page takes the next path on code refused", 'code === "refused"' in app)
settings_js = (ROOT / "dashboard" / "console-settings.js").read_text(encoding="utf-8")
check("the voice settings say why", 'refused: "settings.vc_detail_refused"' in settings_js)
for name in ("vi", "en"):
    words = json.loads((ROOT / "dashboard" / "i18n" / f"{name}.json").read_text(encoding="utf-8"))
    check(f"{name}: the reason has a text", bool(words.get("settings.vc_detail_refused")))

if _fails:
    print(f"\n{len(_fails)} FAIL")
    sys.exit(1)
print("\nall ok")
