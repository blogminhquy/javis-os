"""Astra 6.3 sends reasoning effort and has a nonzero, published API-equivalent estimate.

No network or model calls: capture the actual OpenAI tool-loop request.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import ast
import asyncio
import math
import os
import tempfile
from unittest.mock import patch

os.environ["JAVIS_API_STREAM_TOOLS"] = "0"
os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-astra-"))

import engine  # noqa: E402
import usage_parsers  # noqa: E402


class Response:
    status_code = 200
    headers = {}
    text = ""

    def json(self):
        return {"choices": [{"message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}],
                "usage": {}}


class Client:
    sent = []

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def post(self, url, headers=None, json=None, **kwargs):
        self.sent.append(dict(json or {}))
        return Response()


def payload_for(model, effort):
    Client.sent.clear()

    async def collect():
        async for _ in engine.openai_chat_with_mcp("test-key", model,
                                                 [{"role": "user", "content": "hi"}], effort, [], {}):
            pass

    with patch.object(engine.httpx, "AsyncClient", Client):
        asyncio.run(collect())
    assert len(Client.sent) == 1
    return Client.sent[0]


for model in ("gpt-6.3-astra", "gpt-6.2-astra", "gpt-6.2-sol", "gpt-5.5", "o3"):
    payload = payload_for(model, "low")
    assert payload["model"] == model
    assert payload.get("reasoning_effort") == "low", payload
assert "reasoning_effort" not in payload_for("gpt-4o-mini", "high")
assert "reasoning_effort" not in payload_for("gpt-6.3-astra", "off")

prices = usage_parsers.load_prices()
for model in ("gpt-6.3-astra", "gpt-6.3-astra-2026-12-11", "openai/gpt-6.3-astra", "gpt-6.2-astra"):
    assert usage_parsers.cost_or_none(model, 1_000_000, 1_000_000, prices) == 48.0
    assert math.isclose(usage_parsers.estimate_cost({"model": model, "cache_read": 1_000_000}, prices), 0.4)
    assert usage_parsers.estimate_cost({"model": model, "cache_create": 1_000_000}, prices) == 10.0
assert usage_parsers.cost_or_none("gpt-6.3-unknown", 1_000_000, 1_000_000, prices) is None
assert usage_parsers.cost_or_none("gpt-4o-mini", 1_000_000, 1_000_000, prices) == 0.75

# The savings card must use the same input rate as the Usage page.
table = next(ast.literal_eval(node.value) for node in ast.parse((SERVER / "main.py").read_text()).body
             if isinstance(node, ast.Assign) and any(getattr(target, "id", "") == "_GIA_INPUT_1M"
                                                     for target in node.targets))
assert table["gpt-6.3-astra"] == table["gpt-6.2-astra"] == 8.0
print("PASS: Astra reasoning payloads, cached costs, unknown prices and savings estimates")
