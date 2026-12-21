"""#2551. Offline Ollama Local reminder through the real background adapter and HTTP decoder."""
from _paths import SERVER  # noqa: F401
import asyncio
import json
import os
import tempfile

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-local-reminder-")

import httpx
import pytest

import aux_engine
import engine
import mcp_hub


@pytest.mark.parametrize("response", ["stream", "empty_stream", "always_empty", "thinking", "filtered", "refusal"])
def test_after_tool(response, monkeypatch):
    bodies, calls = [], []

    async def discover(*args, **kwargs):
        return [{"fn": "lookup", "description": "read result", "schema": {"type": "object"}}], {}

    async def lookup(route, fn, args):
        calls.append((fn, args))
        return "42"

    def handler(req):
        body = json.loads(req.content)
        bodies.append(body)
        if len(bodies) == 1:
            delta = {"tool_calls": [{"id": "call_1", "index": 0, "type": "function",
                                      "function": {"name": "lookup", "arguments": '{"item":"x"}'}}]}
            finish = "tool_calls"
        elif body["stream"]:
            delta = {"content": "answer 42"} if response == "stream" else {}
            if response == "thinking":
                delta["reasoning"] = "internal"
            if response == "refusal":
                delta["refusal"] = "declined"
            finish = "content_filter" if response == "filtered" else "stop"
        else:
            msg = {"role": "assistant", "content": "" if response == "always_empty" else "answer 42"}
            return httpx.Response(200, json={"choices": [{"message": msg, "finish_reason": "stop"}]})
        chunks = [{"choices": [{"delta": delta}]}, {"choices": [{"delta": {}, "finish_reason": finish}]}]
        text = "".join("data: " + json.dumps(c) + "\r\n\r\n" for c in chunks) + "data: [DONE]\r\n\r\n"
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=text)

    real = httpx.AsyncClient

    def client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real(*args, **kwargs)

    monkeypatch.setattr(engine.httpx, "AsyncClient", client)
    monkeypatch.setattr(engine, "ollama_local_url", lambda: "http://localhost:11434/v1/chat/completions")
    monkeypatch.setattr(engine, "ollama_local_reasoning", lambda: "off")
    monkeypatch.setattr(engine, "_call_tool_for_model", lookup)
    monkeypatch.setattr(mcp_hub, "discover_all", discover)
    monkeypatch.setenv("JAVIS_API_STREAM_TOOLS", "1")

    async def run():
        e = aux_engine._ApiAuxEngine("ollama-local", "qwen3:32b", api_key="local", tag="reminder:test")
        return [event async for event in e.query("look up x")]

    events = asyncio.run(run())
    assert calls == [("lookup", {"item": "x"})]
    assert all(b["reasoning_effort"] == "none" for b in bodies)
    assert bodies[-1]["messages"][-1]["tool_call_id"] == "call_1"
    if response in ("empty_stream", "always_empty"):
        assert [b["stream"] for b in bodies] == [True, True, False]
        assert bodies[1]["messages"] == bodies[2]["messages"]
    else:
        assert len(bodies) == 2
    if response in ("stream", "empty_stream"):
        assert [e["content"] for e in events if e["type"] == "final"] == ["answer 42"], events
    else:
        assert any(e["type"] == "error" for e in events), events


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
