"""One-tap sellers on the two gateway cards (server/provider_presets.py, owner 29/11/2026).

Checks, without network:
- every preset is well formed: https address, a console link, on one of the two cards, unique id;
- an OpenAI preset address is one the OpenAI card keeps as typed, an Anthropic one is already in the shape the
  Claude card saves (no /v1), so the select and the saved gateway agree;
- `match` finds a preset whatever the owner pasted (trailing slash, /v1, the chat URL);
- the Models page payload carries the presets on both gateway cards and only there;
- a known seller that lists no models gets its own aliases as suggestions, not Claude names.
"""
from _paths import ROOT, SERVER  # noqa: F401
import asyncio
import os
import tempfile
from unittest.mock import patch

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-presets-")

import adv_keys  # noqa: E402
import engine  # noqa: E402
import provider_presets as pp  # noqa: E402

OA, AC = pp.OPENAI, pp.ANTHROPIC
assert (OA, AC) == (adv_keys.OPENAI, adv_keys.ANTHROPIC)

ids = [p["id"] for p in pp.PRESETS]
assert len(ids) == len(set(ids)), "duplicate preset id"
for p in pp.PRESETS:
    assert p["card"] in (OA, AC), p
    assert p["base"].startswith("https://"), p
    assert p["console"].startswith("https://"), p
    assert p["name"].strip(), p
    assert isinstance(p["models"], list), p
    for ch in ("—", "–"):
        assert ch not in p["name"], p
    if p["card"] == OA:
        assert adv_keys.norm_base(OA, p["base"]) == p["base"], p
    else:
        assert engine.normalize_anthropic_compat_base(p["base"]) == p["base"], p
assert pp.for_card(OA) and pp.for_card(AC)
assert all(x["base"] for x in pp.for_card(OA))
print(f"OK - {len(ids)} presets well formed")

kimi = "https://api.kimi.com/coding/v1"
for typed in (kimi, kimi + "/", kimi + "/chat/completions", "https://API.kimi.com/coding/v1"):
    m = pp.match(OA, typed)
    assert m and m["id"] == "kimi-code", (typed, m)
for typed in ("https://api.kimi.com/coding", "https://api.kimi.com/coding/v1/messages"):
    m = pp.match(AC, typed)
    assert m and m["id"] == "kimi-code-a", (typed, m)
assert pp.match(OA, "https://example.com/v1") is None
assert pp.match(OA, "") is None
assert pp.suggested_models(OA, kimi) == ["kimi-for-coding"]
assert pp.suggested_models(OA, "https://example.com/v1") == []
print("OK - match ignores slash, /v1 and the chat URL")

import main  # noqa: E402


import config as cfgmod  # noqa: E402

by = {x["id"]: x for x in main._providers_view(cfgmod.read_settings())}
assert by[OA]["presets"] == pp.for_card(OA)
assert by[AC]["presets"] == pp.for_card(AC)
assert "presets" not in by["openrouter"] and "presets" not in by["anthropic-cli"]
print("OK - presets ride on the gateway cards")


class Request:
    def __init__(self, body):
        self.body = body

    async def json(self):
        return self.body


class Response:
    def __init__(self, status_code=200, body=None):
        self.status_code = status_code
        self._body = body if body is not None else {"data": []}
        self.headers = {"content-type": "application/json"}
        self.text = ""

    def json(self):
        return self._body


class Client:
    def __init__(self, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def get(self, url, headers=None, **kw):
        return Response(200, {"data": []})   # a seller that lists no models

    async def post(self, url, headers=None, json=None, **kw):
        return Response(200, {})


async def check_suggest():
    with patch("httpx.AsyncClient", Client):
        r = await main.anthropic_compat_connect(Request({"base": "https://api.kimi.com/coding", "key": "k"}))
        assert not r["ok"] and r["need_models"], r
        assert r["suggest"] == ["kimi-for-coding"], r
        r = await main.anthropic_compat_connect(Request({"base": "https://gw.example.com", "key": "k"}))
        assert r["need_models"] and "claude-opus-5-5" in r["suggest"], r
        r = await main.openai_compat_connect(Request({"base": "https://api.kimi.com/coding/v1", "key": "k"}))
        assert not r["ok"] and r.get("need_models"), r
        assert r["suggest"] == ["kimi-for-coding"], r


asyncio.run(check_suggest())
print("OK - a known seller suggests its own model names")
