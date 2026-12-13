"""Gemini rejects a tool array with no `items` (owner's report, 25/11/2026).

An MCP product tool declared `product.variants` and `product.images` as `{"type": "array"}` with no
`items`. Gemini answered 400 INVALID_ARGUMENT "...items: missing field" and the whole turn failed,
because every tool goes out with every request. The Gemini path now fills a missing `items`;
other providers keep the schema as the MCP server wrote it.

    python tests/run.py gemini_array_items
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import sys
import tempfile

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-gemini-items-"))
import engine  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra) + "]") if extra and not cond else ""))
    if not cond:
        fails.append(name)


schema = {"type": "object", "properties": {
    "product": {"type": "object", "properties": {
        "variants": {"type": "array"},
        "images": {"type": ["array", "null"]},
        "tags": {"type": "array", "items": {"type": "integer"}},
        "type": {"type": "string"},
    }},
    "rows": {"anyOf": [{"type": "array"}, {"type": "null"}]},
}}
tools = [{"fn": "create_product", "description": "x", "schema": schema}]

g = engine._mcp_to_openai_tools(tools, gemini=True)[0]["function"]["parameters"]
p = g["properties"]["product"]["properties"]
check("array without items gets one", p["variants"].get("items") == {"type": "string"}, p["variants"])
check("nullable array gets one too", p["images"].get("items") == {"type": "string"}, p["images"])
check("existing items stay", p["tags"]["items"] == {"type": "integer"})
check("a property named type is untouched", p["type"] == {"type": "string"})
check("array inside anyOf is fixed", g["properties"]["rows"]["anyOf"][0].get("items") == {"type": "string"})
check("the MCP's own schema is not mutated", "items" not in schema["properties"]["product"]["properties"]["variants"])

o = engine._mcp_to_openai_tools(tools)[0]["function"]["parameters"]
check("other providers get the schema as written", o is schema)

# A Gemini model behind another provider reaches the same Google validator.
check("Gemini engine is a Gemini target", engine._is_gemini_target("Gemini", "gemini-2.5-flash"))
check("OpenRouter google/gemini-* is a Gemini target",
      engine._is_gemini_target("OpenRouter", "google/gemini-2.5-pro"))
check("Ollama Cloud gemini-* is a Gemini target", engine._is_gemini_target("Ollama", "gemini-3-pro-preview"))
check("OpenRouter Claude is not", not engine._is_gemini_target("OpenRouter", "anthropic/claude-sonnet-4.5"))
check("OpenAI is not", not engine._is_gemini_target("OpenAI", "gpt-4o-mini"))

# Antigravity CLI reaches Gemini through the hub's tools/list, not the engine loop.
import mcp_hub  # noqa: E402
h = mcp_hub._safe_tool_schema(schema)["properties"]["product"]["properties"]
check("hub tools/list fills variants", h["variants"].get("items") == {"type": "string"}, h["variants"])
check("hub tools/list fills nullable images", h["images"].get("items") == {"type": "string"}, h["images"])
check("hub keeps existing items", h["tags"]["items"] == {"type": "integer"})
e = engine._gemini_safe_schema({"type": "array", "items": {}})
check("an empty items dict counts as missing", e["items"] == {"type": "string"}, e)

sys.exit(1 if fails else 0)
