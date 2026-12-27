"""Gemini refuses a tool whose array does not name its items (PR #2311).

    python tests/run.py gemini_array_items      (no network)

A product tool declared `variants` and `images` as `{"type": "array"}`. Gemini answered 400 and the whole turn failed,
because every tool goes out with every request. A Gemini model now gets a filled copy; every other model keeps the
schema as the connector wrote it."""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import copy
import os
import tempfile

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-gemini-items-")
import engine  # noqa: E402
import mcp_hub  # noqa: E402
import tool_schema  # noqa: E402

SCHEMA = {"type": "object", "$defs": {"row": {"type": "array"}}, "properties": {
    "product": {"type": "object", "properties": {
        "variants": {"type": "array"}, "images": {"type": ["array", "null"]}, "empty": {"type": "array", "items": {}},
        "tags": {"type": "array", "items": {"type": "integer"}}, "type": {"type": "string"},
        "grid": {"type": "array", "items": {"type": "array"}}}},
    "rows": {"anyOf": [{"type": "array"}, {"type": "null"}]},
    "sample": {"type": "object", "default": {"type": "array"}}}}
TOOLS = [{"fn": "create_product", "description": "x", "schema": SCHEMA}]
TEXT = {"type": "string"}


def test_every_array_names_its_items():
    before = copy.deepcopy(SCHEMA)
    got = tool_schema.for_gemini(SCHEMA)
    p = got["properties"]["product"]["properties"]
    assert p["variants"]["items"] == p["images"]["items"] == p["empty"]["items"] == TEXT
    assert p["grid"]["items"] == {"type": "array", "items": TEXT}
    assert got["properties"]["rows"]["anyOf"][0]["items"] == got["$defs"]["row"]["items"] == TEXT
    assert p["tags"] == {"type": "array", "items": {"type": "integer"}} and p["type"] == TEXT
    assert got["properties"]["sample"]["default"] == {"type": "array"}       # data, not a schema
    assert SCHEMA == before


def test_only_a_gemini_model_gets_the_filled_copy():
    assert engine._mcp_to_openai_tools(TOOLS)[0]["function"]["parameters"] is SCHEMA
    filled = engine._mcp_to_openai_tools(TOOLS, gemini=True)[0]["function"]["parameters"]
    assert filled["properties"]["product"]["properties"]["variants"]["items"] == TEXT
    assert tool_schema.is_gemini("Gemini", "x") and tool_schema.is_gemini("OpenRouter", "google/gemini-3-pro")
    assert tool_schema.is_gemini("Ollama", "gemini-3-pro-preview")
    assert not tool_schema.is_gemini("OpenRouter", "anthropic/claude-sonnet-5") and not tool_schema.is_gemini("OpenAI", None)


def test_the_hub_fills_them_for_antigravity_only(monkeypatch):
    async def discover(*a, **kw):
        return TOOLS, {"create_product": {}}
    monkeypatch.setattr(mcp_hub, "discover_all", discover)

    def listed(kind):
        ask = mcp_hub._handle_one({"id": 1, "method": "tools/list"}, "full", include_ambient=kind)
        return asyncio.run(ask)["result"]["tools"][0]["inputSchema"]["properties"]["product"]["properties"]["variants"]
    assert listed("antigravity") == {"type": "array", "items": TEXT}
    assert listed("codex") == listed("claude") == listed("") == {"type": "array"}


if __name__ == "__main__":
    import sys
    import pytest
    sys.exit(pytest.main([__file__, "-q"]))
