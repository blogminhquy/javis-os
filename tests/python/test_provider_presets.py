"""One-tap sellers on the two gateway cards (server/provider_presets.py, owner 29/11/2026).

Checks, without network:
- every preset is well formed: https address, a console link, on one of the two cards, unique id;
- an OpenAI preset address is one the OpenAI card keeps as typed, an Anthropic one is already in the shape the
  Claude card saves (no /v1), so the select and the saved gateway agree;
- `match` finds a preset whatever the owner pasted (trailing slash, /v1, the chat URL);
- the Models page payload carries the presets on both gateway cards and only there;
- a known seller that lists no models gets its own aliases as suggestions on the Claude card, not Claude names.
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
assert pp.suggested_models(AC, "https://api.kimi.com/coding/") == ["kimi-for-coding"]
assert pp.suggested_models(AC, "https://example.com") == []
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


asyncio.run(check_suggest())
print("OK - a known seller suggests its own model names")


# ---- OpenCode Go: x-opencode-session on every request, one stable id per conversation ----
# The gateway answers 400 MissingSessionID without it. The owner should not have to type a header.
import turn_context  # noqa: E402

OCG = "https://opencode.ai/inference/go/openai/v1"
assert pp.match(OA, OCG)["id"] == "opencode-go"
assert any(x["id"] == "opencode-go" and x["plan"] for x in pp.for_card(OA))
for path in ("/chat/completions", "/models", ""):
    h = pp.session_headers(OCG + path)
    assert list(h) == ["x-opencode-session"] and h["x-opencode-session"].startswith("javis-"), (path, h)
for other in ("https://api.kimi.com/coding/v1/chat/completions", "https://opencode.ai.evil.example/v1",
              "https://opencode.ai/inference/gox/openai/v1/chat/completions", ""):
    assert pp.session_headers(other) == {}, other


def sid_in(turn):
    token = turn_context.bind(turn)
    try:
        return pp.session_headers(OCG + "/chat/completions")["x-opencode-session"]
    finally:
        turn_context.reset(token)


a1 = sid_in(turn_context.make("dashboard", session_id="s-111", la_chu=True))
a2 = sid_in(turn_context.make("dashboard", session_id="s-111", la_chu=True))
b = sid_in(turn_context.make("dashboard", session_id="s-222", la_chu=True))
z1 = sid_in(turn_context.make("zalo", sender_id="u1", chat_id="g-9"))
z2 = sid_in(turn_context.make("zalo", sender_id="u2", chat_id="g-9"))
assert a1 == a2, "same chat session must keep one id"
assert a1 != b, "two chat sessions must not share an id"
assert z1 == z2 and z1 != a1, "a channel chat keeps one id whoever speaks"
assert "s-111" not in a1 and "g-9" not in z1, "ids are hashed, no chat id leaves the machine as it is"
loose1 = pp.session_headers(OCG + "/chat/completions")["x-opencode-session"]
loose2 = pp.session_headers(OCG + "/chat/completions")["x-opencode-session"]
assert loose1 != loose2, "no conversation bound: a fresh id per call, never one shared fixed id"
print("OK - OpenCode Go session id: stable per conversation, distinct across, hashed")


class Stop(Exception):
    pass


sent = []


class StreamClient(Client):
    def stream(self, method, url, headers=None, json=None, **kw):
        sent.append((url, dict(headers or {})))
        raise Stop()

    async def post(self, url, headers=None, json=None, **kw):
        sent.append((url, dict(headers or {})))
        return Response(200, {"choices": [{"message": {"content": "pong"}}]})


async def check_engine_sends_header():
    token = turn_context.bind(turn_context.make("dashboard", session_id="s-333", la_chu=True))
    try:
        with patch("httpx.AsyncClient", StreamClient):
            async for _ in engine._openai_compat_stream(OCG + "/chat/completions", "OpenAI Compatible", "k",
                                                        "glm-5.3", [{"role": "user", "content": "hi"}], "off", False):
                pass
            async for _ in engine._openai_compat_stream("https://api.kimi.com/coding/v1/chat/completions", "Kimi",
                                                        "k", "kimi", [{"role": "user", "content": "hi"}], "off", False):
                pass
    finally:
        turn_context.reset(token)
    (u1, h1), (u2, h2) = sent[-2:]
    assert h1.get("x-opencode-session") == sid_in(turn_context.make("dashboard", session_id="s-333", la_chu=True)), h1
    assert h1["Authorization"] == "Bearer k"
    assert "x-opencode-session" not in h2, h2


asyncio.run(check_engine_sends_header())
print("OK - the chat request to OpenCode Go carries x-opencode-session, other sellers do not")

src = (SERVER / "engine.py").read_text(encoding="utf-8")
assert src.count("provider_presets.session_headers(url)") >= 3, "stream, tool loop and forced-tool call"
msrc = (SERVER / "main.py").read_text(encoding="utf-8")
assert msrc.count("provider_presets.session_headers(url)") >= 2, "model list and the connect ping"
print("OK - every OpenAI-format path of the gateway card adds the seller's header")
