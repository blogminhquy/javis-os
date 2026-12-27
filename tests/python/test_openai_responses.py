"""OpenAI: Responses API beside Chat Completions, chosen per model (2026-12-13).

    python tests/run.py openai_responses     (no network: a fake server runs on localhost)

Owner report: "OpenAI 400: Function tools with reasoning_effort are not supported for gpt-6.2-astra in
/v1/chat/completions". Javis's default thinking level is "high", so every owner turn with tools broke on that model.
This test keeps:
- conversion: Chat Completions request -> Responses request (instructions, images, tool calls and results, strict
  false, tool_choice, reasoning + encrypted reasoning, max tokens) and Responses reply/stream -> Chat Completions;
- the endpoint choice before sending (reasoning + tools -> Responses; plain turns stay on Chat; learned models win;
  non-chat models refused without a request);
- the multi-step tool loop on Responses, streamed and not, with the model's reasoning items sent back each round;
- thinking off is said out loud (`reasoning_effort: "none"`) where the model has that switch; one that refuses it is
  remembered (#2718);
- fallbacks: Chat refusing -> Responses (and remembered), Responses missing -> Chat, without thinking as the last try;
- the card's default model, and a saved model replaced on the day OpenAI shuts it down (#2718);
- a failure costs as many calls as on Chat Completions (3, never 9), and what the stream says about it is kept;
- usage summed over rounds, 5xx retried, stream errors reported, no key in any log line;
- Gemini, Groq and plain OpenAI turns without tools unchanged.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import contextlib
import io
import json
import os
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-oar-")
os.environ.pop("JAVIS_API_STREAM_TOOLS", None)

import engine  # noqa: E402
import openai_responses as oar  # noqa: E402

fails = []
KEY = "sk-test-SECRETKEY1234567890"


def check(name, ok, extra=None):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok or extra is None else f"  [{extra}]"))
    if not ok:
        fails.append(name)


SEEN = []     # (path, body, headers)
PLAN = []     # one handler per request: fn(handler, path, body)


def sse(h, events, done=False):
    h.send_response(200)
    h.send_header("Content-Type", "text/event-stream")
    h.end_headers()
    for ev in events:
        h.wfile.write(f"event: {ev.get('type')}\n".encode())
        h.wfile.write(b"data: " + json.dumps(ev, ensure_ascii=False).encode() + b"\n\n")
    if done:
        h.wfile.write(b"data: [DONE]\n\n")


def js(h, code, obj):
    raw = json.dumps(obj, ensure_ascii=False).encode()
    h.send_response(code)
    h.send_header("Content-Type", "application/json")
    h.send_header("Content-Length", str(len(raw)))
    h.end_headers()
    h.wfile.write(raw)


class _Fake(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        SEEN.append((self.path, body, dict(self.headers)))
        PLAN.pop(0)(self, self.path, body)


_srv = ThreadingHTTPServer(("127.0.0.1", 0), _Fake)
threading.Thread(target=_srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{_srv.server_address[1]}"
engine.OPENAI_URL = BASE + "/v1/chat/completions"
engine.GEMINI_URL = BASE + "/gemini/chat/completions"
engine.GROQ_URL = BASE + "/groq/chat/completions"

TOOLS = [{"fn": "tra_doanh_thu", "server": "javis", "name": "tra_doanh_thu", "description": "tra doanh thu",
          "schema": {"type": "object", "properties": {"ky": {"type": "string"}}}}]
CALLS = []


async def _call(args):
    CALLS.append(args)
    return "Doanh thu tuần: 12 triệu"


ROUTE = {"tra_doanh_thu": {"call": _call}}
ASK = [{"role": "system", "content": "Bạn là Javis."}, {"role": "user", "content": "tuần này bán sao rồi"}]
REJECT = {"error": {"message": "Function tools with reasoning_effort are not supported for gpt-6.2-astra in "
                               "/v1/chat/completions. Please use /v1/responses instead.",
                    "type": "invalid_request_error", "param": "reasoning_effort", "code": None}}


def run(gen):
    async def go():
        return [ev async for ev in gen]
    return asyncio.run(go())


def reset():
    SEEN.clear()
    PLAN.clear()
    CALLS.clear()
    oar.forget_all()


def resp_call(call_id="call_1", enc="ENC-1"):
    return {"id": "resp_1", "model": "gpt-6.2-astra", "status": "completed",
            "output": [{"type": "reasoning", "id": "rs_1", "summary": [], "encrypted_content": enc},
                       {"type": "function_call", "id": "fc_1", "call_id": call_id, "name": "tra_doanh_thu",
                        "arguments": "{\"ky\": \"tuan\"}", "status": "completed"}],
            "usage": {"input_tokens": 100, "output_tokens": 20,
                      "input_tokens_details": {"cached_tokens": 40}, "output_tokens_details": {"reasoning_tokens": 15}}}


def resp_text(text="Tuần này 12 triệu."):
    return {"id": "resp_2", "model": "gpt-6.2-astra", "status": "completed",
            "output": [{"type": "message", "id": "msg_2", "role": "assistant", "status": "completed",
                        "content": [{"type": "output_text", "text": text, "annotations": []}]}],
            "usage": {"input_tokens": 150, "output_tokens": 10}}


def stream_of(resp, pieces=None):
    evs = [{"type": "response.created", "response": {"id": resp["id"], "model": resp["model"]}}]
    for p in pieces or []:
        evs.append({"type": "response.output_text.delta", "delta": p})
    evs.append({"type": "response.completed", "response": resp})
    return evs


def by_type(evs, t):
    return [e for e in evs if e.get("type") == t]


# ── 1. conversion ───────────────────────────────────────────────────────────────────────────────────────────────────
mem = oar.RoundMemory()
mem.keep(resp_call()["output"])
req = oar.to_responses_request({
    "model": "gpt-6.2-astra", "stream": True, "stream_options": {"include_usage": True},
    "messages": [
        {"role": "system", "content": "SYS"},
        {"role": "user", "content": [{"type": "text", "text": "xem ảnh"},
                                     {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAA"}}]},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "call_1", "type": "function",
                                                             "function": {"name": "tra_doanh_thu", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "call_1", "content": "12 triệu"},
        {"role": "system", "content": "NHẮC"},
        {"role": "assistant", "content": "cũ", "tool_calls": [{"id": "call_x", "type": "function",
                                                               "function": {"name": "a", "arguments": {"b": 1}}}]},
    ],
    "tools": engine._mcp_to_openai_tools(TOOLS),
    "tool_choice": {"type": "function", "function": {"name": "tra_doanh_thu"}},
    "reasoning_effort": "high", "max_tokens": 900, "service_tier": "priority", "parallel_tool_calls": False,
}, mem)
check("system -> instructions", req.get("instructions") == "SYS")
check("user image -> input_image", req["input"][0]["content"][1] == {"type": "input_image",
                                                                     "image_url": "data:image/png;base64,AAA"})
check("earlier round replays reasoning + call", [i["type"] for i in req["input"][1:3]] == ["reasoning", "function_call"]
      and req["input"][1]["encrypted_content"] == "ENC-1" and "status" not in req["input"][2])
check("tool result -> function_call_output", req["input"][3] == {"type": "function_call_output", "call_id": "call_1",
                                                                 "output": "12 triệu"})
check("mid-turn note -> developer message", req["input"][4]["role"] == "developer")
check("unknown call is rebuilt", req["input"][5]["content"][0]["text"] == "cũ"
      and req["input"][6] == {"type": "function_call", "call_id": "call_x", "name": "a", "arguments": "{\"b\": 1}"})
check("tool strict false, flat shape", req["tools"][0] == {"type": "function", "name": "tra_doanh_thu",
                                                           "description": "tra doanh thu", "strict": False,
                                                           "parameters": TOOLS[0]["schema"]})
check("named tool_choice", req["tool_choice"] == {"type": "function", "name": "tra_doanh_thu"})
check("reasoning + encrypted include", req["reasoning"] == {"effort": "high"}
      and req["include"] == ["reasoning.encrypted_content"])
check("max tokens, tier, parallel, stream, store", req["max_output_tokens"] == 900 and req["service_tier"] == "priority"
      and req["parallel_tool_calls"] is False and req["stream"] is True and req["store"] is False)
check("no chat-only fields leak", not ({"messages", "stream_options", "reasoning_effort", "max_tokens"} & set(req)))
req2 = oar.to_responses_request({"model": "m", "messages": [{"role": "user", "content": "hi"}],
                                 "reasoning_effort": "none", "tool_choice": "required"})
check("effort none: no encrypted include", req2["reasoning"] == {"effort": "none"} and "include" not in req2
      and req2["tool_choice"] == "required")
# A reasoning item without encrypted content cannot go back with store=false: drop it and the paired ids.
mem2 = oar.RoundMemory()
mem2.keep([{"type": "reasoning", "id": "rs_9", "summary": []},
           {"type": "function_call", "id": "fc_9", "call_id": "c9", "name": "a", "arguments": "{}"}])
r3 = oar.to_responses_request({"model": "m", "messages": [
    {"role": "assistant", "tool_calls": [{"id": "c9", "type": "function", "function": {"name": "a", "arguments": "{}"}}]},
    {"role": "tool", "tool_call_id": "c9", "content": "x"}]}, mem2)
check("unreplayable reasoning dropped, ids stripped", [i["type"] for i in r3["input"]] == ["function_call",
                                                                                          "function_call_output"]
      and "id" not in r3["input"][0])

chat = oar.to_chat_response(resp_call(), oar.RoundMemory())
m = chat["choices"][0]["message"]
check("function_call -> tool_calls", m["tool_calls"][0] == {"id": "call_1", "type": "function", "function": {
    "name": "tra_doanh_thu", "arguments": "{\"ky\": \"tuan\"}"}} and chat["choices"][0]["finish_reason"] == "tool_calls")
check("usage mapped with cache and reasoning", chat["usage"] == {
    "prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120,
    "prompt_tokens_details": {"cached_tokens": 40}, "completion_tokens_details": {"reasoning_tokens": 15}})
t = oar.to_chat_response(resp_text("xin chào"))
check("message -> content, stop", t["choices"][0]["message"]["content"] == "xin chào"
      and t["choices"][0]["finish_reason"] == "stop")
inc = oar.to_chat_response({"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"},
                            "output": [{"type": "reasoning", "id": "r"}]})
check("incomplete -> length, thought-only marked", inc["choices"][0]["finish_reason"] == "length"
      and inc["choices"][0]["message"].get("reasoning"))
check("responses url", oar.responses_url("https://api.openai.com/v1/chat/completions")
      == "https://api.openai.com/v1/responses")
check("redact keys", "SECRETKEY" not in oar.redact(f"Authorization: Bearer {KEY} and {KEY}"))

# ── 2. endpoint choice before sending ───────────────────────────────────────────────────────────────────────────────
reset()
check("astra + tools + reasoning -> responses", oar.plan("gpt-6.2-astra", tools=True, reasoning_on=True)[0] == "responses")
check("astra no tools -> chat", oar.plan("gpt-6.2-astra", tools=False, reasoning_on=True)[0] == "chat")
check("astra cannot switch thinking off: tools go to responses", not oar.accepts_none("gpt-6.2-astra")
      and oar.plan("gpt-6.2-astra", tools=True, reasoning_on=False)[0] == "responses")
check("luna with thinking off: tools stay on chat, off said out loud", oar.off_extra("gpt-6-luna") == {"reasoning_effort": "none"}
      and oar.plan("gpt-6-luna", tools=True, reasoning_on=False)[0] == "chat")
check("no off switch before GPT 5.1", not oar.off_extra("gpt-5") and not oar.off_extra("gpt-5-mini-2025-08-07")
      and not oar.off_extra("o4-mini") and not oar.off_extra("gpt-4o") and oar.off_extra("gpt-5.1"))
check("the card's default for an empty name", oar.current_model("") == "gpt-6-luna")
LEAVING = ("gpt-4o", "gpt-4o-mini", "gpt-4.1", "gpt-4.1-mini", "gpt-4o-2024-08-06", "gpt-4o-mini-2024-07-18")
check("a model runs until OpenAI shuts it down, then the default does",
      [oar.current_model(m, "2027-01-13") for m in LEAVING] == list(LEAVING)
      and {oar.current_model(m, "2027-01-14") for m in LEAVING} == {"gpt-6-luna"})
check("models that stay are never replaced", all(oar.current_model(m, "2030-01-01") == m for m in
                                                 ("gpt-6.2-astra", "gpt-5-mini", "gpt-4o-audio", "my-own-model")))
check("small one-off requests", oar.short_answer_fields("gpt-6-luna", 80) == {"reasoning_effort": "none", "max_completion_tokens": 80}
      and oar.short_answer_fields("gpt-6.3-astra", 80) == {"reasoning_effort": "low", "max_completion_tokens": 1080}
      and oar.short_answer_fields("gpt-4o", 80) == {"max_tokens": 80})
check("later generations count as reasoning", oar.is_reasoning_model("gpt-7-nova") and oar.is_reasoning_model("gpt-12")
      and oar.is_reasoning_model("o4-mini") and not oar.is_reasoning_model("gpt-4.1") and not oar.is_reasoning_model("gpt-4o")
      and engine._openai_is_reasoning("gpt-7-nova") and not engine._openai_is_reasoning("gpt-4o-mini"))
check("gpt-4o-mini tools -> chat", oar.plan("gpt-4o-mini", tools=True, reasoning_on=False)[0] == "chat")
check("codex / pro -> responses", oar.plan("gpt-5.1-codex", tools=False, reasoning_on=False)[0] == "responses"
      and oar.plan("o3-pro", tools=False, reasoning_on=False)[0] == "responses")
check("non-chat models spotted", oar.not_a_chat_model("text-embedding-3-small") and oar.not_a_chat_model("gpt-image-1")
      and not oar.not_a_chat_model("gpt-6.2-astra"))
ev = run(engine.openai_chat_with_mcp(KEY, "tts-1", ASK, "high", TOOLS, ROUTE))
check("non-chat model refused without a request", by_type(ev, "error") and not SEEN)

# ── 3. the tool loop on Responses, streamed ─────────────────────────────────────────────────────────────────────────
reset()
PLAN += [lambda h, p, b: sse(h, stream_of(resp_call())),
         lambda h, p, b: sse(h, stream_of(resp_text("Tuần này 12 triệu."), ["Tuần này ", "12 triệu."]))]
err = io.StringIO()
with contextlib.redirect_stderr(err):
    ev = run(engine.openai_chat_with_mcp(KEY, "gpt-6.2-astra", ASK, "high", TOOLS, ROUTE))
paths = [s[0] for s in SEEN]
check("both rounds on /v1/responses", paths == ["/v1/responses", "/v1/responses"], paths)
b1 = SEEN[0][1]
check("round 1: reasoning + tools together", b1.get("reasoning") == {"effort": "high"} and b1["tools"][0]["strict"] is False
      and b1.get("stream") is True and b1.get("instructions") == "Bạn là Javis.")
check("bearer forwarded", {k.lower(): v for k, v in SEEN[0][2].items()}.get("authorization") == f"Bearer {KEY}")
check("tool ran with model args", CALLS == [{"ky": "tuan"}])
b2 = SEEN[1][1]
types2 = [i.get("type") for i in b2["input"]]
check("round 2 sends reasoning, call, result back", types2[-3:] == ["reasoning", "function_call", "function_call_output"]
      and b2["input"][-3]["encrypted_content"] == "ENC-1" and b2["input"][-1]["call_id"] == "call_1"
      and "12 triệu" in b2["input"][-1]["output"], types2)
check("answer streamed as deltas", [e["content"] for e in by_type(ev, "delta")] == ["Tuần này ", "12 triệu."])
txt = by_type(ev, "text")
check("final text marked streamed", txt and txt[-1]["content"] == "Tuần này 12 triệu." and txt[-1].get("streamed"))
check("tool_call event shown", [e.get("name") for e in by_type(ev, "tool_call")] == ["tra_doanh_thu"])
use = by_type(ev, "usage")
check("usage summed over rounds", use and use[-1] == {"type": "usage", "input": 250, "output": 30}, use)
check("no error", not by_type(ev, "error"), by_type(ev, "error"))
check("no key in logs", KEY not in err.getvalue() and "SECRETKEY" not in err.getvalue())
check("decision logged", "[openai] endpoint model=gpt-6.2-astra endpoint=responses" in err.getvalue())

# ── 4. same loop, non-streamed rounds ───────────────────────────────────────────────────────────────────────────────
reset()
os.environ["JAVIS_API_STREAM_TOOLS"] = "0"
PLAN += [lambda h, p, b: js(h, 200, resp_call("call_A")), lambda h, p, b: js(h, 200, resp_text("Xong."))]
ev = run(engine.openai_chat_with_mcp(KEY, "gpt-6.2-astra", ASK, "medium", TOOLS, ROUTE))
check("non-stream rounds on responses", [s[0] for s in SEEN] == ["/v1/responses"] * 2 and "stream" not in SEEN[0][1])
check("non-stream answer", [e["content"] for e in by_type(ev, "text")] == ["Xong."] and CALLS == [{"ky": "tuan"}])
os.environ.pop("JAVIS_API_STREAM_TOOLS")

# ── 5. Chat refuses -> Responses, and remembered ────────────────────────────────────────────────────────────────────
reset()
os.environ["JAVIS_API_STREAM_TOOLS"] = "0"
# A model name Javis knows nothing about: the plan keeps Chat, the refusal says where it lives.
PLAN += [lambda h, p, b: js(h, 400, REJECT), lambda h, p, b: js(h, 200, resp_text("Ok từ Responses."))]
ev = run(engine.openai_chat_with_mcp(KEY, "luna-next", ASK, "off", TOOLS, ROUTE))
check("chat refusal moves the round to responses", [s[0] for s in SEEN] == ["/v1/chat/completions", "/v1/responses"])
check("answer after the move, no error", [e["content"] for e in by_type(ev, "text")] == ["Ok từ Responses."]
      and not by_type(ev, "error"))
check("model remembered", oar.learned("luna-next") == "responses"
      and oar.plan("luna-next", tools=True, reasoning_on=False)[0] == "responses")
check("remembered on disk", os.path.exists(os.path.join(os.environ["JAVIS_STATE_DIR"], "openai_endpoints.json")))

# Thinking off on a model that has no such switch after all: asked again without the field, on Responses, remembered.
reset()
NO_OFF = {"error": {"message": "Unsupported value: 'none' is not supported with the 'gpt-7-nova' model. Supported values are: "
                               "'low', 'medium', and 'high'.", "param": "reasoning_effort"}}
PLAN += [lambda h, p, b: js(h, 400, NO_OFF), lambda h, p, b: js(h, 200, resp_text("Ok."))]
ev = run(engine.openai_chat_with_mcp(KEY, "gpt-7-nova", ASK, "off", TOOLS, ROUTE))
check("'none' refused: again without it, on responses", [s[0] for s in SEEN] == ["/v1/chat/completions", "/v1/responses"]
      and SEEN[0][1].get("reasoning_effort") == "none" and "reasoning" not in SEEN[1][1] and not by_type(ev, "error"), ev)
check("'none' refused: remembered", not oar.accepts_none("gpt-7-nova") and oar.plan("gpt-7-nova", tools=True, reasoning_on=False)[0] == "responses"
      and oar.plan("gpt-7-nova", tools=False, reasoning_on=False)[0] == "chat")
reset()
PLAN += [lambda h, p, b: js(h, 400, NO_OFF),
         lambda h, p, b: js(h, 200, {"choices": [{"message": {"role": "assistant", "content": "chào"}}], "usage": {}})]
os.environ["JAVIS_API_STREAM_TOOLS"] = "1"
ev = run(engine.openai_stream(KEY, "gpt-7-nova", ASK, "off"))
check("'none' refused on a plain turn: chat again without it", [s[0] for s in SEEN] == ["/v1/chat/completions"] * 2
      and "reasoning_effort" not in SEEN[1][1], [s[0] for s in SEEN])
os.environ["JAVIS_API_STREAM_TOOLS"] = "0"
reset()
PLAN += [lambda h, p, b: js(h, 200, {"choices": [{"message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}],
                                     "usage": {}})]
ev = run(engine.openai_chat_with_mcp(KEY, "", ASK, "off", TOOLS, ROUTE))
check("no model picked: luna, tools, thinking switched off", SEEN[0][1]["model"] == "gpt-6-luna" and "tools" in SEEN[0][1]
      and SEEN[0][1].get("reasoning_effort") == "none" and SEEN[0][0] == "/v1/chat/completions")

# ── 6. Responses missing -> Chat; without thinking as the last try ──────────────────────────────────────────────────
reset()
PLAN += [lambda h, p, b: js(h, 404, {"error": {"message": "Unknown URL /v1/responses"}}),
         lambda h, p, b: js(h, 400, REJECT)]
ev = run(engine.openai_chat_with_mcp(KEY, "gpt-6.2-astra", ASK, "high", TOOLS, ROUTE))
check("responses missing -> chat as is", [s[0] for s in SEEN] == ["/v1/responses", "/v1/chat/completions"]
      and SEEN[1][1].get("reasoning_effort") == "high")
check("astra has no off switch: the provider's error is shown", len(SEEN) == 2 and by_type(ev, "error")
      and "reasoning_effort" in by_type(ev, "error")[0]["content"])
reset()
PLAN += [lambda h, p, b: js(h, 404, {"error": {"message": "Unknown URL /v1/responses"}}),
         lambda h, p, b: js(h, 400, REJECT),
         lambda h, p, b: js(h, 200, {"choices": [{"message": {"role": "assistant", "content": "Trả lời nhanh."},
                                                  "finish_reason": "stop"}], "usage": {}})]
ev = run(engine.openai_chat_with_mcp(KEY, "gpt-6-luna", ASK, "high", TOOLS, ROUTE))
check("luna: answered without thinking on chat", [s[0] for s in SEEN] == ["/v1/responses"] + ["/v1/chat/completions"] * 2
      and SEEN[2][1].get("reasoning_effort") == "none" and by_type(ev, "text")[0]["content"] == "Trả lời nhanh.")
os.environ.pop("JAVIS_API_STREAM_TOOLS")
check("responses marked down for a while", oar.responses_down())
reset()

# ── 7. stream error, 5xx retry ──────────────────────────────────────────────────────────────────────────────────────
reset()
PLAN += [lambda h, p, b: sse(h, [{"type": "response.created", "response": {"id": "r", "model": "m"}},
                                 {"type": "response.failed", "response": {"error": {
                                     "code": "server_error", "message": "boom"}}}])]
ev = run(engine.openai_chat_with_mcp(KEY, "gpt-6.2-astra", ASK, "high", TOOLS, ROUTE))
errs = by_type(ev, "error")
check("response.failed -> error event", errs and "boom" in errs[0]["content"], errs)


def busy(h, p, b):
    js(h, 503, {"error": {"message": "overloaded"}})


def drop(h, p, b):
    h.connection.close()


def turn(make, preview=True):
    """A turn as the web chat runs it: with the retry of a whole turn around it, the pieces shown as they come."""
    return run(engine.thu_lai_khi_tam_thoi(make, preview=preview))


LOOP = lambda: engine.openai_chat_with_mcp(KEY, "gpt-6.2-astra", ASK, "high", TOOLS, ROUTE)
CODEX = lambda: engine.openai_stream(KEY, "gpt-5.1-codex", ASK, "high")
real_sleep = asyncio.sleep
asyncio.sleep = lambda s, *a: real_sleep(0)      # the waits between tries are not what is measured here
reset()
PLAN += [lambda h, p, b: sse(h, stream_of(resp_call())), busy, busy,
         lambda h, p, b: sse(h, stream_of(resp_text("Đã ổn."), ["Đã ổn."]))]
ev = turn(LOOP)
check("503 once a tool ran: the round is sent again, the tool is not", len(SEEN) == 4 and len(CALLS) == 1
      and by_type(ev, "text")[-1]["content"] == "Đã ổn.", [len(SEEN), CALLS])
for name, make in (("tool turn", LOOP), ("plain turn", CODEX)):
    for what, fail in (("503", busy), ("dropped connection", drop)):
        reset()
        PLAN += [fail] * 12
        ev = turn(make)
        check(f"{name}, {what} every time: 3 requests, not 9", len(SEEN) == 3 and by_type(ev, "error"), len(SEEN))


def failing(code, message, text=""):
    evs = [{"type": "response.created", "response": {"id": "r", "model": "m"}}]
    if text:
        evs.append({"type": "response.output_text.delta", "delta": text})
    return lambda h, p, b: sse(h, evs + [{"type": "response.failed", "response": {"error": {"code": code, "message": message}}}])


for name, make in (("tool turn", LOOP), ("plain turn", CODEX)):
    reset()
    PLAN += [failing("server_error", "boom", "Nửa câu")] * 4
    ev = turn(make)
    shown = "".join(e["content"] for e in ev if e["type"] == ("delta" if make is LOOP else "text"))
    check(f"{name}: a failure after text went out shows that text once", shown == "Nửa câu" and len(SEEN) == 1
          and "boom" in by_type(ev, "error")[0]["content"], [shown, len(SEEN)])
    reset()
    PLAN += [failing("context_length_exceeded", "Your input exceeds the context window of this model.")] * 4
    ev = turn(make)
    check(f"{name}: 'too long' inside the stream is a size limit, not a hiccup", by_type(ev, "limit_exceeded")
          and len(SEEN) == 1, [len(SEEN), ev])
# A customer bot, Telegram or a background job never showed the pieces: a hiccup after them still gets its next try.
reset()
PLAN += [failing("server_error", "boom", "Nửa câu"), lambda h, p, b: sse(h, stream_of(resp_text("Đủ câu."), ["Đủ câu."]))]
ev = turn(LOOP, preview=False)
check("bot turn: a failure after hidden pieces is tried again", len(SEEN) == 2 and not by_type(ev, "error")
      and [e["content"] for e in by_type(ev, "text")] == ["Đủ câu."], [len(SEEN), ev])
# After a tool ran, a round whose tries mix 503 and dropped connections shares one count.
reset()
PLAN += [lambda h, p, b: sse(h, stream_of(resp_call()))] + [busy, busy, drop] * 4
ev = turn(LOOP)
check("503, 503, dropped, over and over: 3 requests for that round, not 9", len(SEEN) == 4 and by_type(ev, "error"), len(SEEN))
reset()
PLAN += [lambda h, p, b: sse(h, stream_of(resp_call())), lambda h, p, b: js(h, 400, NO_OFF), busy, busy,
         lambda h, p, b: sse(h, stream_of(resp_text("Xong."), ["Xong."]))]
ev = turn(LOOP)
check("a body refused and corrected does not use up a try of the round", len(SEEN) == 5 and not by_type(ev, "error"), [len(SEEN), ev])
for code in ("invalid_image", "image_too_large", "unsupported_image_media_type"):
    reset()
    PLAN += [failing(code, "The image could not be read.")] * 4
    ev = turn(LOOP)
    check(f"{code}: a bad picture is not sent again", len(SEEN) == 1 and by_type(ev, "error"), len(SEEN))
reset()
os.environ["JAVIS_API_STREAM_TOOLS"] = "0"
PLAN += [lambda h, p, b: js(h, 200, {"id": "r", "status": "failed", "output": [],
                                     "error": {"code": "invalid_prompt", "message": "prompt was flagged"}})]
ev = turn(LOOP)
os.environ.pop("JAVIS_API_STREAM_TOOLS")
check("a failed reply without streaming keeps the provider's words", "prompt was flagged" in by_type(ev, "error")[0]["content"]
      and len(SEEN) == 1, ev)
asyncio.sleep = real_sleep

# ── 8. no tools: plain OpenAI turns ─────────────────────────────────────────────────────────────────────────────────
reset()
PLAN += [lambda h, p, b: sse(h, [{"choices": [{"index": 0, "delta": {"content": "chào"}}]},
                                 {"choices": [], "usage": {"prompt_tokens": 3, "completion_tokens": 1}}], done=True)]
ev = run(engine.openai_stream(KEY, "gpt-6.2-astra", ASK, "low"))
check("plain astra turn stays on chat with effort", SEEN[0][0] == "/v1/chat/completions"
      and SEEN[0][1].get("reasoning_effort") == "low" and by_type(ev, "text")[0]["content"] == "chào")
reset()
PLAN += [lambda h, p, b: sse(h, stream_of(resp_text("codex trả lời"), ["codex ", "trả lời"]))]
ev = run(engine.openai_stream(KEY, "gpt-5.1-codex", ASK, "high"))
check("codex plain turn on responses, streamed", SEEN[0][0] == "/v1/responses"
      and [e["content"] for e in by_type(ev, "text")] == ["codex ", "trả lời"]
      and by_type(ev, "usage")[0] == {"type": "usage", "input": 150, "output": 10})
reset()
PLAN += [lambda h, p, b: sse(h, [{"type": "response.created", "response": {"id": "r", "model": "gpt-5.1-codex"}},
                                 {"type": "response.output_text.delta", "delta": "nửa câu "},
                                 {"type": "response.failed", "response": {"error": {"code": "server_error",
                                                                                    "message": "boom giữa chừng"}}}])]
ev = run(engine.openai_stream(KEY, "gpt-5.1-codex", ASK, "off"))
errs = by_type(ev, "error")
check("plain turn: failure after text is reported, not shown as finished",
      [e["content"] for e in by_type(ev, "text")] == ["nửa câu "] and errs and "boom giữa chừng" in errs[0]["content"], ev)
reset()
PLAN += [lambda h, p, b: sse(h, [{"type": "response.created", "response": {"id": "r", "model": "gpt-5.1-codex"}},
                                 {"type": "response.output_text.delta", "delta": "bị cắt"}])]
ev = run(engine.openai_stream(KEY, "gpt-5.1-codex", ASK, "off"))
check("plain turn: cut stream is an error", by_type(ev, "error") and by_type(ev, "error")[0].get("tam_thoi"), ev)
_req = engine.httpx.Request("POST", "http://x", extensions={"timeout": {"connect": 15.0, "read": 120.0,
                                                                      "write": 120.0, "pool": 120.0}})
check("transport keeps the caller's timeout", oar._caller_timeout(_req).read == 120.0
      and oar._caller_timeout(engine.httpx.Request("POST", "http://x")).read == 180.0)
reset()
PLAN += [lambda h, p, b: js(h, 400, {"error": {"message": "This model is only supported in v1/responses and not in "
                                                          "v1/chat/completions."}}),
         lambda h, p, b: sse(h, stream_of(resp_text("ok"), ["ok"]))]
ev = run(engine.openai_stream(KEY, "gpt-9-newthing", ASK, "off"))
check("plain turn moves after refusal", [s[0] for s in SEEN] == ["/v1/chat/completions", "/v1/responses"]
      and [e["content"] for e in by_type(ev, "text")] == ["ok"] and not by_type(ev, "error"))

# ── 9. single forced tool call (planner) ────────────────────────────────────────────────────────────────────────────
reset()
spec = engine._mcp_to_openai_tools(TOOLS)[0]
PLAN += [lambda h, p, b: js(h, 200, resp_call("call_P"))]
res = asyncio.run(engine.single_tool_plan("openai", KEY, "gpt-6.2-astra", ASK, "high", spec))
check("planner on responses with forced tool", SEEN[0][0] == "/v1/responses"
      and SEEN[0][1]["tool_choice"] == {"type": "function", "name": "tra_doanh_thu"}
      and SEEN[0][1]["parallel_tool_calls"] is False and SEEN[0][1]["reasoning"] == {"effort": "high"})
check("planner arguments", res.get("status") == "ok" and res["arguments"] == {"ky": "tuan"}
      and res["input"] == 100 and res["output"] == 20, res)

# ── 10. other providers untouched ───────────────────────────────────────────────────────────────────────────────────
reset()
os.environ["JAVIS_API_STREAM_TOOLS"] = "0"
ok_chat = lambda h, p, b: js(h, 200, {"choices": [{"message": {"role": "assistant", "content": "ok"},
                                                   "finish_reason": "stop"}], "usage": {}})
PLAN += [ok_chat, ok_chat, ok_chat]
run(engine.gemini_chat_with_mcp(KEY, "gemini-2.5-flash", ASK, "high", TOOLS, ROUTE))
run(engine.groq_chat_with_mcp(KEY, "openai/gpt-oss-120b", ASK, "high", TOOLS, ROUTE))
run(engine.openai_chat_with_mcp(KEY, "gpt-4o-mini", ASK, "high", TOOLS, ROUTE))
check("gemini still chat + reasoning_effort", SEEN[0][0] == "/gemini/chat/completions"
      and SEEN[0][1].get("reasoning_effort") == "high" and "tools" in SEEN[0][1])
check("groq still chat", SEEN[1][0] == "/groq/chat/completions" and SEEN[1][1].get("reasoning_effort") == "high")
check("gpt-4o-mini still chat, no effort", SEEN[2][0] == "/v1/chat/completions" and "reasoning_effort" not in SEEN[2][1])
os.environ.pop("JAVIS_API_STREAM_TOOLS")
check("no learning from other providers", oar.learned("gemini-2.5-flash") == "")

_srv.shutdown()
if fails:
    print(f"\n{len(fails)} FAIL: {fails}")
    raise SystemExit(1)
print("\nPASS: OpenAI Responses API, endpoint choice, conversion, tool loop and fallbacks")
