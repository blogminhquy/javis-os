"""OpenAI Responses API (`/v1/responses`) beside Chat Completions, for provider 'openai' (API key).

Why this exists (owner report 2026-12-13): newer OpenAI reasoning models refuse function tools together with
`reasoning_effort` on Chat Completions:

    OpenAI 400: Function tools with reasoning_effort are not supported for gpt-6.2-astra in /v1/chat/completions.

Javis's default thinking level is "high", so EVERY owner turn with tools broke on those models. The Responses API takes
reasoning, function tools and streaming together, so the fix is to send those turns there.

How it fits in without a second tool loop: `engine._cc_tool_loop` (schedule gates, required tools, loop brake, result
reuse, limit learning, streamed preview) only speaks Chat Completions. `ResponsesTransport` is an httpx transport: the
loop keeps building and reading Chat Completions requests and replies, the transport turns each request into a
Responses request, sends it to `/v1/responses`, and turns the reply (plain JSON or the SSE stream) back into the Chat
Completions shape. One loop, every guard kept, and the conversion lives in one place that can be tested on its own.

What decides the endpoint (`plan`), checked BEFORE the request goes out:
  1. What this machine has learned: a model whose Chat Completions call was refused with "use /v1/responses" is
     remembered (openai_endpoints.json in the state dir), so later turns go straight to Responses.
  2. Model families that only exist on Responses (`-pro`, `codex`, `deep-research`, `computer-use`).
  3. A reasoning model asked to reason WITH tools goes to Responses: that is the combination Chat Completions refuses.
     The same with thinking off, for a model that cannot be told `reasoning_effort: "none"` (Astra).
Everything else (no tools, thinking off, gpt-4o...) stays on Chat Completions.

Thinking off is said out loud (`off_extra`): from GPT 5.6 on a missing effort means "medium", and Chat Completions then
refuses the tools (OpenAI's model page of gpt-6-luna).

Fallbacks during a turn (`Switch`): Chat Completions refusing the combination moves the turn to Responses once; the
Responses endpoint being unavailable (a proxy without it) moves it back. If Chat Completions then still refuses, the
last try answers without thinking: a plain answer is worth more than an error.

`DEFAULT_MODEL` is what the OpenAI card runs when no model was picked, `current_model` replaces a model Javis itself
used to put there once OpenAI has shut it down (issue #2718).

Nothing here logs a header or a key: logs carry the model, endpoint, status and a redacted error excerpt only.
"""
from __future__ import annotations

import asyncio
import json
import os
import random
import re
import sys
import threading
import time
import uuid
from pathlib import Path

import httpx

ENDPOINT_CHAT = "chat"
ENDPOINT_RESPONSES = "responses"

# The model of the OpenAI card when none was picked: small and cheap, takes tools, pictures and "no thinking".
DEFAULT_MODEL = "gpt-6-luna"
# Models that leave the API, and the day (developers.openai.com/api/docs/deprecations). A card that still has one saved
# runs the default from that day on instead of failing every turn. Many cards hold `gpt-4o` without anybody having
# picked it: it was first in this card's list when the model settings were moved to `model.defaults` (0.350.0).
_SHUT_DOWN = {"gpt-4o": "2027-01-14", "gpt-4o-mini": "2027-01-14", "gpt-4.1": "2027-01-14", "gpt-4.1-mini": "2027-01-14"}
_SNAPSHOT = re.compile(r"-\d{4}-\d{2}-\d{2}$")     # gpt-4o-2024-08-06 leaves with gpt-4o

# Model families OpenAI serves only on the Responses API (they answer "only supported in v1/responses" on Chat).
_RESPONSES_ONLY_HINTS = ("-pro", "codex", "deep-research", "computer-use")
# Models that are not text chat models at all: sending them a chat turn only costs a round trip and a confusing 400.
_NOT_CHAT_HINTS = ("embedding", "whisper", "tts", "dall-e", "gpt-image", "moderation", "transcribe",
                   "realtime", "sora", "davinci", "babbage")

# Upstream statuses worth one more try inside the transport, and only once a tool ran in this turn (`_tool_ran`).
# Before that a 429, 502, 503 or 504 has `engine.thu_lai_khi_tam_thoi` run the whole turn again (a 500 is reported at
# once, as on Chat Completions), and two layers would make nine calls out of three. A dropped connection is sent again
# by `engine._vong_stream` and `_gui_vong`, inside the same count of calls per round (`ResponsesTransport._send`).
# 429 is NOT here: limit_learner reads it and waits for the window itself.
_RETRY_5XX = (500, 502, 503, 504)
_TRANSPORT_TRIES = 3
_TIMEOUT = httpx.Timeout(180.0, connect=15.0)
# Responses endpoint answered "not here" (a proxy, an old gateway): skip it for this long instead of paying a refused
# round on every turn.
_DOWN_SECONDS = 600
_NONE_REFUSED = "effort none refused"     # what `remember` keeps for a model that cannot switch thinking off


# ── redaction and logging ───────────────────────────────────────────────────────────────────────────────────────────
_KEY_RE = re.compile(r"(sk-[A-Za-z0-9_\-]{6,}|Bearer\s+[A-Za-z0-9_\-\.]{8,})")


def redact(text) -> str:
    """Text with anything that looks like an API key or bearer token masked. Every log line goes through here."""
    return _KEY_RE.sub(lambda m: m.group(0)[:6] + "***", str(text or ""))


def log(event: str, model: str = "", **fields) -> None:
    """One line on stderr for an endpoint decision or an error. Never headers, never request bodies."""
    parts = [f"[openai] {event}"]
    if model:
        parts.append(f"model={model}")
    for k, v in fields.items():
        if v not in (None, ""):
            parts.append(f"{k}={redact(v)[:240]}")
    try:
        print(" ".join(parts), file=sys.stderr)
    except Exception:  # noqa: BLE001 - a closed stderr must never cost a turn
        pass


# ── what this machine learned about each model ──────────────────────────────────────────────────────────────────────
_lock = threading.Lock()
_learned: dict | None = None
_down_until = 0.0


def _store_path() -> Path:
    base = os.environ.get("JAVIS_STATE_DIR") or str(Path(__file__).parent)
    return Path(base) / "openai_endpoints.json"


def _norm(model) -> str:
    return str(model or "").strip().lower()


def _load() -> dict:
    global _learned
    if _learned is None:
        try:
            data = json.loads(_store_path().read_text(encoding="utf-8"))
            _learned = data if isinstance(data, dict) else {}
        except Exception:  # noqa: BLE001 - missing or broken file = nothing learned yet
            _learned = {}
    return _learned


def learned(model) -> str:
    """The endpoint learned for this model, "" when nothing was learned."""
    with _lock:
        e = _load().get(_norm(model)) or {}
    return e.get("endpoint", "") if isinstance(e, dict) else ""


def remember(model, endpoint: str, reason: str = "") -> None:
    """Keep what a provider said about a model, so the next turn chooses right before sending anything."""
    m = _norm(model)
    if not m or endpoint not in (ENDPOINT_CHAT, ENDPOINT_RESPONSES):
        return
    with _lock:
        data = _load()
        data[m] = {"endpoint": endpoint, "reason": redact(reason)[:200], "at": int(time.time())}
        try:
            p = _store_path()
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, p)
        except Exception as e:  # noqa: BLE001 - remembering is an optimisation, never a failure
            log("remember-failed", m, error=type(e).__name__)
    log("learned", m, endpoint=endpoint, reason=reason)


def forget_all() -> None:
    """Drop everything learned (tests, and the owner resetting a wrong guess)."""
    global _learned, _down_until
    with _lock:
        _learned = {}
        _down_until = 0.0
        try:
            _store_path().unlink()
        except Exception:  # noqa: BLE001
            pass


def mark_responses_down() -> None:
    global _down_until
    _down_until = time.time() + _DOWN_SECONDS


def responses_down() -> bool:
    return time.time() < _down_until


# ── capability check ────────────────────────────────────────────────────────────────────────────────────────────────
_GPT_GEN = re.compile(r"gpt-(\d+)(?:\.(\d+))?")


def current_model(model, today: str = "") -> str:
    """The model to send: the default for an empty name, and for a model OpenAI has shut down by `today`."""
    m = str(model or "").strip()
    gone = _SHUT_DOWN.get(_SNAPSHOT.sub("", m.lower()))
    if not m or (gone and (today or time.strftime("%Y-%m-%d", time.gmtime())) >= gone):
        return DEFAULT_MODEL
    return m


def _generation(model) -> tuple:
    """(6, 2) for gpt-6.2-astra, (0, 0) for anything that is not a numbered GPT."""
    g = _GPT_GEN.search(_norm(model).rsplit("/", 1)[-1])
    return (int(g.group(1)), int(g.group(2) or 0)) if g else (0, 0)


def is_reasoning_model(model) -> bool:
    """o-series and every GPT from 5 on take a reasoning effort. The generation is compared as a number, so gpt-7
    and later are covered without editing a list (the list "gpt-5", "gpt-6" is how gpt-6.x once went unnoticed).
    engine._openai_is_reasoning calls this."""
    m = _norm(model).rsplit("/", 1)[-1]
    if m.startswith(("o1", "o3", "o4")):
        return True
    return _generation(m)[0] >= 5


def accepts_none(model) -> bool:
    """May `reasoning_effort: "none"` be sent? GPT 5.1 onward except the models that always think (Astra, -pro, codex),
    and except one that refused it on this machine."""
    m = _norm(model).rsplit("/", 1)[-1]
    if _generation(m) < (5, 1) or "astra" in m or responses_only(m):
        return False
    return not _learned_reason(model).startswith(_NONE_REFUSED)


def off_extra(model) -> dict:
    """The request fields for "no thinking": the switch itself where the model has one, else nothing."""
    return {"reasoning_effort": "none"} if accepts_none(model) else {}


def short_answer_fields(model, answer_tokens: int) -> dict:
    """Fields of a small one-off request (a dictation fixed, a next message suggested), thinking as low as it goes. A
    reasoning model refuses `temperature` and `max_tokens`, and what it thinks counts against the answer."""
    if not is_reasoning_model(model):
        return {"max_tokens": answer_tokens}
    if accepts_none(model):
        return {"reasoning_effort": "none", "max_completion_tokens": answer_tokens}
    return {"reasoning_effort": "low", "max_completion_tokens": answer_tokens + 1000}


def responses_only(model) -> bool:
    m = _norm(model).rsplit("/", 1)[-1]
    return any(h in m for h in _RESPONSES_ONLY_HINTS)


def not_a_chat_model(model) -> bool:
    """True for audio, image, embedding and other non-text models: they cannot run a chat turn on either endpoint."""
    m = _norm(model).rsplit("/", 1)[-1]
    return bool(m) and any(h in m for h in _NOT_CHAT_HINTS)


def plan(model, *, tools: bool, reasoning_on: bool) -> tuple:
    """(endpoint, reason) for one OpenAI turn. Called before the first request goes out."""
    if responses_down():
        return ENDPOINT_CHAT, "responses-unavailable"
    lm = learned(model)
    if lm:
        # A model learned as Responses-only for tools+reasoning stays on Chat for a plain turn: that combination is
        # the only thing it refused, and Chat Completions is the long-tested path.
        if lm == ENDPOINT_RESPONSES and not tools and not responses_only(model) and learned_reason_is_tools(model):
            return ENDPOINT_CHAT, "learned-tools-only"
        return lm, "learned"
    if responses_only(model):
        return ENDPOINT_RESPONSES, "responses-only-model"
    if tools and is_reasoning_model(model) and (
            reasoning_on or (_generation(model) >= (5, 6) and not accepts_none(model))):
        return ENDPOINT_RESPONSES, "reasoning+tools"
    return ENDPOINT_CHAT, "default"


def _learned_reason(model) -> str:
    with _lock:
        e = _load().get(_norm(model)) or {}
    return str(e.get("reason") or "").lower() if isinstance(e, dict) else ""


def learned_reason_is_tools(model) -> bool:
    r = _learned_reason(model)
    return ("tool" in r and "only supported" not in r) or r.startswith(_NONE_REFUSED)


# ── reading provider errors ─────────────────────────────────────────────────────────────────────────────────────────
def chat_rejects(status, body) -> bool:
    """Chat Completions refused this model or this combination and points at the Responses API."""
    if status not in (400, 404, 422):
        return False
    low = str(body or "").lower()
    if "v1/responses" in low or "responses api" in low or "/responses" in low:
        return True
    return "not supported" in low and "chat/completions" in low and ("tool" in low or "reasoning" in low)


def responses_unavailable(status, body) -> bool:
    """The Responses endpoint itself is missing (proxy, old gateway), as opposed to a bad model or request."""
    low = str(body or "").lower()
    if "does not exist" in low or "model_not_found" in low:
        return False
    return status in (404, 405, 501)


def responses_rejects_reasoning(status, body) -> bool:
    """The Responses API refused the reasoning field for this model (a model wrongly taken for a reasoning one)."""
    low = str(body or "").lower()
    return status in (400, 422) and "reasoning" in low and ("not supported" in low or "unsupported" in low)


def refuses_none(status, body) -> bool:
    """The model does not take `reasoning_effort: "none"` (400 "Unsupported value: 'none' ...")."""
    low = str(body or "").lower()
    return status in (400, 422) and "none" in low and ("reasoning" in low or "effort" in low) and (
        "unsupported" in low or "not support" in low or "invalid" in low)


def responses_url(chat_url: str) -> str:
    """The Responses URL next to a Chat Completions URL: .../v1/chat/completions -> .../v1/responses."""
    u = str(chat_url or "").rstrip("/")
    if u.endswith("/chat/completions"):
        return u[: -len("/chat/completions")] + "/responses"
    return u + "/responses"


# ── request: Chat Completions -> Responses ──────────────────────────────────────────────────────────────────────────
def _text_of(content) -> str:
    if isinstance(content, list):
        return "".join(str(p.get("text") or "") for p in content
                       if isinstance(p, dict) and p.get("type") in ("text", "input_text", "output_text"))
    return str(content or "")


def _content_items(content, role: str) -> list:
    """Chat content (a string, or parts with images) -> Responses content parts."""
    ttype = "input_text" if role in ("user", "system", "developer") else "output_text"
    if not isinstance(content, list):
        return [{"type": ttype, "text": str(content or "")}]
    out = []
    for p in content:
        if not isinstance(p, dict):
            continue
        t = p.get("type")
        if t in ("text", "input_text", "output_text"):
            out.append({"type": ttype, "text": str(p.get("text") or "")})
        elif t == "image_url" and ttype == "input_text":
            iu = p.get("image_url")
            url = iu.get("url") if isinstance(iu, dict) else iu
            part = {"type": "input_image", "image_url": str(url or "")}
            if isinstance(iu, dict) and iu.get("detail"):
                part["detail"] = iu["detail"]
            out.append(part)
        elif t == "input_image":
            out.append(p)
    return out or [{"type": ttype, "text": ""}]


def _replayable(items: list) -> list:
    """Output items of an earlier round, ready to go back as input.

    With `store: false` OpenAI keeps nothing, so a reasoning item can only go back with its encrypted content. When one
    lacks it, every reasoning item is dropped and the other items lose their ids: an id that pairs with a missing
    reasoning item is refused ("provided without its required reasoning item")."""
    reasoning = [it for it in items if it.get("type") == "reasoning"]
    keep_ids = all(it.get("encrypted_content") for it in reasoning)
    out = []
    for it in items:
        t = it.get("type")
        if t == "reasoning":
            if keep_ids:
                out.append({k: v for k, v in it.items() if k != "status"})
            continue
        if t not in ("message", "function_call"):
            continue
        x = dict(it)
        x.pop("status", None)
        if not keep_ids:
            x.pop("id", None)
        out.append(x)
    return out


class RoundMemory:
    """Output items of every round in this turn, by tool call id, so the next request sends back the model's own
    reasoning items next to its function calls (reasoning models lose their train of thought without them)."""

    def __init__(self):
        self.by_call: dict = {}

    def keep(self, output: list) -> None:
        items = [it for it in output or [] if isinstance(it, dict)]
        for it in items:
            if it.get("type") == "function_call" and it.get("call_id"):
                self.by_call[it["call_id"]] = items

    def items_for(self, call_ids: list):
        for cid in call_ids:
            if cid in self.by_call:
                return self.by_call[cid]
        return None


def to_responses_request(payload: dict, memory: RoundMemory | None = None) -> dict:
    """A Chat Completions request body -> the same request for the Responses API."""
    memory = memory or RoundMemory()
    msgs = list(payload.get("messages") or [])
    instructions = []
    i = 0
    while i < len(msgs) and isinstance(msgs[i], dict) and msgs[i].get("role") in ("system", "developer"):
        instructions.append(_text_of(msgs[i].get("content")))
        i += 1
    items: list = []
    replayed: set = set()
    for m in msgs[i:]:
        if not isinstance(m, dict):
            continue
        role = m.get("role")
        if role in ("system", "developer"):
            # A note the loop adds mid-turn stays where it was said, as a developer message.
            items.append({"type": "message", "role": "developer",
                          "content": [{"type": "input_text", "text": _text_of(m.get("content"))}]})
        elif role == "user":
            items.append({"type": "message", "role": "user", "content": _content_items(m.get("content"), "user")})
        elif role == "assistant":
            calls = [c for c in (m.get("tool_calls") or []) if isinstance(c, dict)]
            ids = [c.get("id") for c in calls if c.get("id")]
            stored = memory.items_for(ids) if ids else None
            if stored is not None:
                if id(stored) not in replayed:
                    replayed.add(id(stored))
                    items.extend(_replayable(stored))
                continue
            text = _text_of(m.get("content"))
            if text:
                items.append({"type": "message", "role": "assistant",
                              "content": [{"type": "output_text", "text": text}]})
            for c in calls:
                fn = c.get("function") or {}
                args = fn.get("arguments")
                if not isinstance(args, str):
                    args = json.dumps(args or {}, ensure_ascii=False)
                items.append({"type": "function_call", "call_id": c.get("id") or ("call_" + uuid.uuid4().hex[:12]),
                              "name": fn.get("name") or "", "arguments": args or "{}"})
        elif role == "tool":
            out = m.get("content")
            items.append({"type": "function_call_output", "call_id": m.get("tool_call_id") or "",
                          "output": out if isinstance(out, str) else _text_of(out)})
    body: dict = {"model": payload.get("model"), "input": items, "store": False}
    sys_txt = "\n\n".join(s for s in instructions if s)
    if sys_txt:
        body["instructions"] = sys_txt
    tools = []
    for t in payload.get("tools") or []:
        if not isinstance(t, dict):
            continue
        if t.get("type") == "function" and isinstance(t.get("function"), dict):
            f = t["function"]
            # strict defaults to TRUE on the Responses API, which demands every property required and
            # additionalProperties false. MCP schemas are not written that way, so say false out loud.
            tools.append({"type": "function", "name": f.get("name"), "description": f.get("description") or "",
                          "parameters": f.get("parameters") or {"type": "object", "properties": {}},
                          "strict": bool(f.get("strict", False))})
        else:
            tools.append(t)
    if tools:
        body["tools"] = tools
    tc = payload.get("tool_choice")
    if isinstance(tc, dict) and tc.get("type") == "function":
        name = (tc.get("function") or {}).get("name") or tc.get("name")
        body["tool_choice"] = {"type": "function", "name": name}
    elif tc in ("auto", "none", "required"):
        body["tool_choice"] = tc
    if "parallel_tool_calls" in payload:
        body["parallel_tool_calls"] = payload["parallel_tool_calls"]
    effort = payload.get("reasoning_effort")
    if not effort and isinstance(payload.get("reasoning"), dict):
        effort = payload["reasoning"].get("effort")
    if effort:
        body["reasoning"] = {"effort": effort}
        if effort != "none":
            body["include"] = ["reasoning.encrypted_content"]
    mx = payload.get("max_completion_tokens") or payload.get("max_tokens")
    if mx:
        body["max_output_tokens"] = mx
    for k in ("service_tier", "temperature", "top_p", "user", "metadata", "prompt_cache_key", "safety_identifier"):
        if k in payload:
            body[k] = payload[k]
    if payload.get("stream"):
        body["stream"] = True
    return body


# ── reply: Responses -> Chat Completions ────────────────────────────────────────────────────────────────────────────
def usage_to_chat(u) -> dict:
    """Responses usage -> Chat Completions usage (what Javis counts and prices)."""
    if not isinstance(u, dict) or not u:
        return {}
    tin = int(u.get("input_tokens") or 0)
    tout = int(u.get("output_tokens") or 0)
    out = {"prompt_tokens": tin, "completion_tokens": tout, "total_tokens": int(u.get("total_tokens") or tin + tout)}
    cached = (u.get("input_tokens_details") or {}).get("cached_tokens")
    if cached:
        out["prompt_tokens_details"] = {"cached_tokens": cached}
    rt = (u.get("output_tokens_details") or {}).get("reasoning_tokens")
    if rt:
        out["completion_tokens_details"] = {"reasoning_tokens": rt}
    return out


def _finish(resp: dict, has_calls: bool) -> str:
    if has_calls:
        return "tool_calls"
    if resp.get("status") == "incomplete":
        why = str((resp.get("incomplete_details") or {}).get("reason") or "")
        return "content_filter" if "content" in why else "length"
    return "stop"


def to_chat_response(resp: dict, memory: RoundMemory | None = None) -> dict:
    """A finished Responses object -> a Chat Completions reply (`choices[0].message`, `usage`)."""
    output = [it for it in (resp.get("output") or []) if isinstance(it, dict)]
    if memory is not None:
        memory.keep(output)
    text, calls, thought, refusal = [], [], False, []
    for it in output:
        t = it.get("type")
        if t == "message":
            for c in it.get("content") or []:
                if not isinstance(c, dict):
                    continue
                if c.get("type") in ("output_text", "text"):
                    text.append(str(c.get("text") or ""))
                elif c.get("type") == "refusal":
                    refusal.append(str(c.get("refusal") or ""))
        elif t == "function_call":
            calls.append({"id": it.get("call_id") or it.get("id") or ("call_" + uuid.uuid4().hex[:12]),
                          "type": "function",
                          "function": {"name": it.get("name") or "", "arguments": it.get("arguments") or "{}"}})
        elif t == "reasoning":
            thought = True
    content = "".join(text) or "".join(refusal) or resp.get("output_text") or None
    msg: dict = {"role": "assistant", "content": content}
    if calls:
        msg["tool_calls"] = calls
    if thought and not content and not calls:
        msg["reasoning"] = "…"   # engine shows "thought but wrote no answer" instead of "returned nothing"
    return {"id": resp.get("id"), "object": "chat.completion", "model": resp.get("model"),
            "choices": [{"index": 0, "message": msg, "finish_reason": _finish(resp, bool(calls))}],
            "usage": usage_to_chat(resp.get("usage"))}


# `error.code` of a failed response -> the `type` a refused HTTP request carries for the same thing, so the engine tells
# "too long" and "out of credit" from a hiccup worth another try.
_ERROR_TYPES = {"context_length_exceeded": "invalid_request_error", "invalid_prompt": "invalid_request_error",
                "insufficient_quota": "insufficient_quota", "rate_limit_exceeded": "rate_limit_error"}
_ERROR_STATUS = {"invalid_request_error": 400, "insufficient_quota": 429, "rate_limit_error": 429}


def _error_of(obj: dict) -> dict:
    """The error of a failed response or an error event, in Chat Completions shape: message, type, code."""
    err = obj.get("error") or obj
    if not isinstance(err, dict):
        err = {"message": str(err)}
    code = err.get("code")
    kind = str(err.get("type") or "")
    if kind in ("", "error") or code in _ERROR_TYPES:      # an `error` event's own type is just "error"
        bad = str(code or "").startswith("invalid_") or "image" in str(code or "")     # invalid_image, image_too_large...
        kind = _ERROR_TYPES.get(code) or ("invalid_request_error" if bad else "server_error")
    return {"message": err.get("message") or "Responses API error", "type": kind, "code": code}


def _status_of(err: dict) -> int:
    return _ERROR_STATUS.get(err.get("type"), 502)


def _tool_ran(payload: dict) -> bool:
    """True when this request carries the result of a tool that ran in this very turn (after the last user message)."""
    for m in reversed(payload.get("messages") or []):
        role = m.get("role") if isinstance(m, dict) else ""
        if role == "tool":
            return True
        if role == "user":
            return False
    return False


def _sse(obj) -> bytes:
    return b"data: " + json.dumps(obj, ensure_ascii=False).encode("utf-8") + b"\n\n"


def _chunk(rid, model, delta=None, finish=None) -> dict:
    ch = {"index": 0, "delta": delta or {}}
    if finish:
        ch["finish_reason"] = finish
    return {"id": rid, "object": "chat.completion.chunk", "model": model, "choices": [ch]}


async def stream_to_chat_sse(lines, memory: RoundMemory | None = None):
    """Responses SSE lines -> Chat Completions SSE bytes (`data: {chunk}` ... `data: [DONE]`).

    Answer text goes out as it arrives. Function calls go out whole once the response is complete (the loop runs
    tools only after the round anyway). An error event becomes `{"error": {...}}`, the shape engine._vong_stream
    already reads; a stream that ends without `response.completed` is reported the same way, never as an answer."""
    rid, model, sent_text, done = None, None, False, False
    async for line in lines:
        line = (line or "").strip()
        if not line.startswith("data:"):
            continue
        raw = line[5:].strip()
        if not raw or raw == "[DONE]":
            continue
        try:
            obj = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(obj, dict):
            continue
        et = obj.get("type") or ""
        if et == "response.created":
            r = obj.get("response") or {}
            rid, model = r.get("id") or rid, r.get("model") or model
        elif et == "response.output_text.delta":
            d = obj.get("delta") or ""
            if d:
                sent_text = True
                yield _sse(_chunk(rid, model, {"content": d}))
        elif et in ("response.reasoning_summary_text.delta", "response.reasoning_text.delta"):
            d = obj.get("delta") or ""
            if d:
                yield _sse(_chunk(rid, model, {"reasoning": d}))
        elif et in ("response.completed", "response.incomplete"):
            resp = obj.get("response") or {}
            data = to_chat_response(resp, memory)
            msg = data["choices"][0]["message"]
            rid, model = data.get("id") or rid, data.get("model") or model
            if not sent_text and msg.get("content"):
                yield _sse(_chunk(rid, model, {"content": msg["content"]}))
            if msg.get("reasoning") and not msg.get("content"):
                yield _sse(_chunk(rid, model, {"reasoning": msg["reasoning"]}))
            calls = msg.get("tool_calls") or []
            if calls:
                yield _sse(_chunk(rid, model, {"tool_calls": [dict(c, index=i) for i, c in enumerate(calls)]}))
            yield _sse(_chunk(rid, model, {}, data["choices"][0]["finish_reason"]))
            if data.get("usage"):
                yield _sse({"id": rid, "object": "chat.completion.chunk", "model": model, "choices": [],
                            "usage": data["usage"]})
            done = True
            break
        elif et in ("response.failed", "error", "response.error"):
            err = _error_of(obj.get("response") or obj)
            log("stream-error", model or "", type=err["type"], code=err["code"], message=err["message"])
            yield _sse({"error": err})
            done = True
            break
    if not done:
        log("stream-cut", model or "")
        yield _sse({"error": {"message": "OpenAI Responses stream ended before the response completed.",
                              "type": "server_error", "code": 502}})
    yield b"data: [DONE]\n\n"


# ── the transport ───────────────────────────────────────────────────────────────────────────────────────────────────
class _Bytes(httpx.AsyncByteStream):
    def __init__(self, gen, closer):
        self._gen, self._closer = gen, closer

    async def __aiter__(self):
        async for b in self._gen:
            yield b

    async def aclose(self):
        # Close the converting generator first: a consumer that stops early (a round broken off mid-stream) must
        # not leave it suspended over a closed response.
        try:
            await self._gen.aclose()
        finally:
            await self._closer()


_FORWARD = ("authorization", "openai-organization", "openai-project", "user-agent")


class ResponsesTransport(httpx.AsyncBaseTransport):
    """Takes Chat Completions requests, sends them to the Responses API, answers in Chat Completions shape.

    `streams = True` tells engine._cc_tool_loop that a streamed round works through this transport (Muse's text
    transport cannot stream). One instance lives for one turn: it remembers each round's output items."""

    streams = True

    def __init__(self, url: str, model: str = "", upstream: httpx.AsyncBaseTransport | None = None):
        self.url = url
        self.model = model
        self.upstream = upstream
        self.memory = RoundMemory()
        self._round, self._used, self._dropped = 0, 0, None

    def _headers(self, request: httpx.Request, stream: bool) -> dict:
        h = {k: v for k, v in request.headers.items() if k.lower() in _FORWARD}
        h["Content-Type"] = "application/json"
        h["Accept"] = "text/event-stream" if stream else "application/json"
        return h

    async def _send(self, client, body, headers, stream, tries):
        """Send, up to `tries` times when the provider answers 5xx. `engine._vong_stream` calls again after a dropped
        connection: those calls share the round's `_TRANSPORT_TRIES`, so one round never makes 3 x 3 requests."""
        attempt = 0
        while True:
            if self._dropped is not None and self._used >= _TRANSPORT_TRIES:
                raise self._dropped
            attempt += 1
            self._used += 1
            try:
                r = await client.send(client.build_request("POST", self.url, headers=headers, json=body), stream=stream)
            except httpx.TransportError as e:
                self._dropped = e
                raise
            self._dropped = None
            if r.status_code != 200 and r.status_code not in _RETRY_5XX:
                self._used -= 1        # refused for what it said: the corrected body that follows has all its tries
            if r.status_code not in _RETRY_5XX or attempt >= tries or self._used >= _TRANSPORT_TRIES:
                return r
            txt = (await r.aread()).decode("utf-8", "replace")
            await r.aclose()
            log("retry", self.model, attempt=attempt, status=r.status_code, error=txt[:160])
            await asyncio.sleep(_retry_after(r.headers) or _backoff(attempt))

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        raw = await request.aread()
        try:
            payload = json.loads(raw or b"{}")
        except ValueError:
            payload = {}
        stream = bool(payload.get("stream"))
        size = len(payload.get("messages") or [])
        if size != self._round:         # a new round of the turn: the last one's calls no longer count
            self._round, self._used, self._dropped = size, 0, None
        body = to_responses_request(payload, self.memory)
        headers = self._headers(request, stream)
        client = httpx.AsyncClient(timeout=_caller_timeout(request), transport=self.upstream)
        started = time.monotonic()
        try:
            r = await self._send(client, body, headers, stream, _TRANSPORT_TRIES if _tool_ran(payload) else 1)
        except BaseException:
            await client.aclose()
            raise
        if r.status_code != 200:
            text = (await r.aread()).decode("utf-8", "replace")
            await r.aclose()
            await client.aclose()
            log("http-error", self.model, endpoint="responses", status=r.status_code, error=text[:240])
            return httpx.Response(r.status_code, headers={"content-type": "application/json",
                                                          **{k: v for k, v in r.headers.items()
                                                             if k.lower() in ("retry-after", "x-request-id")}},
                                  content=text.encode("utf-8"), request=request)
        if stream and "event-stream" in (r.headers.get("content-type") or "").lower():
            async def close():
                await r.aclose()
                await client.aclose()
            gen = stream_to_chat_sse(r.aiter_lines(), self.memory)
            return httpx.Response(200, headers={"content-type": "text/event-stream"},
                                  stream=_Bytes(gen, close), request=request)
        try:
            text = (await r.aread()).decode("utf-8", "replace")
        finally:
            await r.aclose()
            await client.aclose()
        try:
            data = json.loads(text)
        except ValueError:
            return httpx.Response(502, headers={"content-type": "application/json"}, request=request,
                                  content=json.dumps({"error": {"message": "OpenAI Responses returned no JSON.",
                                                                "type": "server_error"}}).encode())
        if isinstance(data, dict) and data.get("status") == "failed":
            err = _error_of(data)
            return httpx.Response(_status_of(err), headers={"content-type": "application/json"}, request=request,
                                  content=json.dumps({"error": err}, ensure_ascii=False).encode())
        chat = to_chat_response(data, self.memory)
        u = chat.get("usage") or {}
        log("round", self.model, endpoint="responses", ms=int((time.monotonic() - started) * 1000),
            input=u.get("prompt_tokens"), output=u.get("completion_tokens"))
        return httpx.Response(200, headers={"content-type": "application/json"}, request=request,
                              content=json.dumps(chat, ensure_ascii=False).encode("utf-8"))


def _caller_timeout(request: httpx.Request) -> httpx.Timeout:
    """The timeout the caller set on its own client (120 s for a plain turn, 180 s for a tool round), so the Responses
    path waits exactly as long as the Chat Completions path would."""
    t = (request.extensions or {}).get("timeout")
    if isinstance(t, dict):
        try:
            return httpx.Timeout(**{k: t.get(k) for k in ("connect", "read", "write", "pool")})
        except Exception:  # noqa: BLE001 - a strange value keeps the default
            pass
    return _TIMEOUT


def _backoff(attempt: int) -> float:
    d = min(1.0 * (2 ** (attempt - 1)), 8.0)
    return d + random.uniform(0, 0.3 * d)


def _retry_after(headers):
    try:
        v = float((headers or {}).get("retry-after") or "")
    except (TypeError, ValueError):
        return None
    return min(max(v, 0.0), 10.0)


# ── one turn's endpoint, and how it moves when a provider refuses ───────────────────────────────────────────────────
class Switch:
    """The endpoint of one OpenAI turn, and the step to take when a round is refused.

    `on_error` returns (transport, extra) to retry the round with, or None to let the loop report the error. At most
    three moves per turn, so two endpoints refusing each other can never loop."""

    MAX_MOVES = 3

    def __init__(self, chat_url: str, model: str, *, tools: bool, reasoning_on: bool,
                 upstream: httpx.AsyncBaseTransport | None = None):
        self.chat_url = chat_url
        self.model = model
        self.upstream = upstream
        self.tools = bool(tools)
        self.endpoint, self.reason = plan(model, tools=tools, reasoning_on=reasoning_on)
        self.moves = 0
        self.tried_responses = self.endpoint == ENDPOINT_RESPONSES
        self._t: ResponsesTransport | None = None
        log("endpoint", model, endpoint=self.endpoint, reason=self.reason, tools=int(bool(tools)),
            reasoning=int(bool(reasoning_on)))

    def transport(self) -> ResponsesTransport:
        if self._t is None:
            self._t = ResponsesTransport(responses_url(self.chat_url), self.model, self.upstream)
        return self._t

    def initial(self):
        return self.transport() if self.endpoint == ENDPOINT_RESPONSES else None

    def on_error(self, status, body, *, on_responses: bool, extra: dict | None):
        if self.moves >= self.MAX_MOVES:
            return None
        extra = dict(extra or {})
        effort = extra.get("reasoning_effort")
        step = None
        if effort == "none" and refuses_none(status, body) and not (not on_responses and chat_rejects(status, body)):
            # Asked before the endpoint question: without the field this model thinks, so tools need Responses.
            remember(self.model, ENDPOINT_RESPONSES, _NONE_REFUSED + ": " + provider_text(body))
            self.tried_responses = True
            step = (self.transport() if self.tools and not responses_down() else self._t if on_responses else None,
                    {k: v for k, v in extra.items() if k != "reasoning_effort"}, "drop-none")
        elif not on_responses and chat_rejects(status, body):
            if not self.tried_responses and not responses_down():
                self.tried_responses = True
                remember(self.model, ENDPOINT_RESPONSES, provider_text(body))
                step = (self.transport(), extra, "chat->responses")
            elif effort != "none" and accepts_none(self.model):
                step = (None, dict(extra, reasoning_effort="none"), "effort-none")
        elif on_responses and effort and responses_rejects_reasoning(status, body):
            step = (self.transport(), {k: v for k, v in extra.items() if k != "reasoning_effort"}, "drop-reasoning")
        elif on_responses and responses_unavailable(status, body):
            mark_responses_down()
            step = (None, extra, "responses-down->chat")
        if step is None:
            return None
        self.moves += 1
        log("switch", self.model, step=step[2], status=status, error=provider_text(body)[:200])
        return step[0], step[1]


def provider_text(body) -> str:
    """The provider's error sentence, for logs and for what is remembered."""
    raw = str(body or "").strip()
    try:
        d = json.loads(raw)
        err = d.get("error") if isinstance(d, dict) else None
        if isinstance(err, dict) and err.get("message"):
            return str(err["message"])
    except ValueError:
        pass
    return raw[:300]
