"""A provider that says "overloaded" INSIDE its stream is retried, and a channel turn moves on when it stays busy.

    python tests/run.py stream_overload_retry      (no network)

Field report 2026-12-14: the inbox "A.I. reply" button showed "ChatGPT: Our servers are currently overloaded. Please
try again later." at once. ChatGPT sends that sentence as a `response.failed` event of a 200 stream, and only HTTP
errors were marked temporary, so the turn was never tried again. Covered here:
  1. `engine.ev_stream_error`: busy-server sentences and codes are temporary, a usage limit or a plain failure is not;
  2. the retry wrapper runs a turn that hit such an error again and returns the answer of the next try;
  3. the plain ChatGPT stream (no tools) marks the same event temporary;
  4. a channel turn reads the final "overloaded" string as busy, and the next route skips the busy card's own accounts.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import tempfile
from unittest.mock import patch

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-stream-overload-"))

import engine  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra)[:300] + "]") if extra and not cond else ""))
    if not cond:
        fails.append(name)


BUSY = {"code": "server_error", "message": "Our servers are currently overloaded. Please try again later."}

# 1. The detector.
ev = engine.ev_stream_error("ChatGPT", BUSY)
check("overloaded sentence: temporary, with the overload code", ev.get("tam_thoi") is True and ev.get("ma") == 529, ev)
check("the chat line keeps the provider's sentence",
      ev["content"] == "ChatGPT: Our servers are currently overloaded. Please try again later.", ev["content"])
check("a bare server_error code is temporary", engine.ev_stream_error("ChatGPT", {"code": "server_error"}).get("tam_thoi"))
check("a usage limit is NOT retried in place (account rotation and the quota hop handle it)",
      not engine.ev_stream_error("ChatGPT", {"code": "rate_limit_exceeded",
                                             "message": "You've hit your usage limit."}).get("tam_thoi"))
check("a plain failure is not temporary", not engine.ev_stream_error("ChatGPT", {"message": "failed"}).get("tam_thoi"))
check("a string error works too", engine.ev_stream_error("ChatGPT", "currently overloaded").get("tam_thoi"))
check("an empty error still says something", engine.ev_stream_error("ChatGPT", {})["content"].startswith("ChatGPT: "))

# 2. The retry wrapper.
engine._jittered_backoff = lambda attempt, **kw: 0.001
CALLS = []


async def busy_then_answer():
    CALLS.append(1)
    if len(CALLS) < 3:
        yield {"type": "meta", "model": "gpt"}
        yield engine.ev_stream_error("ChatGPT", BUSY)
        return
    yield {"type": "meta", "model": "gpt"}
    yield {"type": "text", "content": "Dạ em lên đơn ạ"}


async def collect(make):
    return [e async for e in engine.thu_lai_khi_tam_thoi(make, so_lan=3, nhan="ChatGPT")]

out = asyncio.run(collect(busy_then_answer))
check("the turn ran again until the provider answered", len(CALLS) == 3, len(CALLS))
check("the answer of the last try comes out, no error", [e for e in out if e["type"] == "text"]
      and not [e for e in out if e["type"] == "error"], out)

CALLS.clear()


async def always_busy():
    CALLS.append(1)
    yield engine.ev_stream_error("ChatGPT", BUSY)

out = asyncio.run(collect(always_busy))
last = out[-1]
check("still busy after every try: one error, no retry invitation left", last["type"] == "error"
      and not last.get("tam_thoi") and len(CALLS) == 3, last)
check("the error says it was retried and that the provider is overloaded",
      ("retried 3" in last["content"] or "đã thử lại 3" in last["content"]) and engine._qua_tai(last), last["content"])


# 3. The plain ChatGPT stream marks the same event.
class _Resp:
    status_code = 200
    headers = {}

    def __init__(self, events):
        self.events = events

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        pass

    async def aiter_lines(self):
        for e in self.events:
            yield "data: " + json.dumps(e)


class _Client:
    def __init__(self, events):
        self.events = events

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        pass

    def stream(self, *a, **kw):
        return _Resp(self.events)


async def plain():
    return [e async for e in engine._openai_responses_stream_once("tok", "", "gpt", [{"role": "user", "content": "hi"}])]

with patch.object(engine.httpx, "AsyncClient", return_value=_Client([{"type": "response.failed",
                                                                       "response": {"error": BUSY}}])):
    out = asyncio.run(plain())
check("plain ChatGPT stream: the overloaded event is temporary", out and out[-1].get("tam_thoi"), out)

# 4. Channel turns.
import main  # noqa: E402

check("a channel turn's final overloaded string reads as busy", main._tg_busy_out("⚠ " + last["content"]))
check("a usage limit string does not read as busy", not main._tg_busy_out("⚠ ChatGPT: You've hit your usage limit."))
check("an answer (not an error string) never reads as busy", not main._tg_busy_out({"text": "overloaded"}))

m = {"order": ["openai-oauth", "groq"], "main": {"provider": "openai-oauth", "model": "gpt-5.5"},
     "groq_api_key": "gsk_test", "profiles": {"groq": {"model": "llama-4", "reasoning": "off"}}}
with patch.object(main.cfgmod, "read_settings", lambda: {"model": m}), \
        patch.object(main, "_routing_connected_ids", lambda _s: ["openai-oauth", "groq"]), \
        patch.object(main.plan_accounts, "has_extra", lambda *_a, **_k: True):
    nxt = main._chat_next_route(m, "openai-oauth", reason="overload")
check("overload: the next CARD takes the turn, not another account of the busy one",
      bool(nxt) and nxt["route"][0] == "groq", nxt)
check("overload: the status line says the card is overloaded",
      bool(nxt) and ("quá tải" in nxt["status"] or "overloaded" in nxt["status"]), (nxt or {}).get("status"))

src = (SERVER / "main.py").read_text(encoding="utf-8")
check("a customer bot hops on overload only when the owner allowed the next model",
      "elif (not bot or chatbot_store.quota_fallback_on(bot)) and _tg_busy_out(out):" in src)
check("no em dash in this file", chr(0x2014) not in open(__file__, encoding="utf-8").read())

print(f"\n{'ALL OK' if not fails else str(len(fails)) + ' FAILED'}")
raise SystemExit(1 if fails else 0)
