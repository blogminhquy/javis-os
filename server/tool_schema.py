"""Tool schemas in the shape Gemini accepts.

Gemini answers 400 for the WHOLE turn ("...items: missing field") when any array of any tool says nothing about its
items, and every tool goes out with every request, so one connector is enough to break every answer. Many MCP servers
leave `items` out. Found and first fixed in PR #2311 by Linh Nguyen.

Only a Gemini model gets the filled copy: there `items` becomes a string, the one shape it always takes. Every other
model keeps the schema as the connector wrote it, because "a list of anything" says more than "a list of strings".
"""
from __future__ import annotations

from typing import Any

# Where a JSON schema holds other schemas. Anything else (`default`, `enum`, `examples`) is data, never touched.
_ONE = ("items", "additionalProperties", "not", "if", "then", "else", "contains", "propertyNames")
_LIST = ("anyOf", "oneOf", "allOf", "prefixItems")
_MAP = ("properties", "patternProperties", "$defs", "definitions", "dependentSchemas")


def for_gemini(schema: Any) -> Any:
    """A copy of one JSON schema in which every array names its items."""
    if not isinstance(schema, dict):
        return schema
    out = dict(schema)
    for key in _ONE:
        if isinstance(out.get(key), dict):
            out[key] = for_gemini(out[key])
    for key in _LIST:
        if isinstance(out.get(key), list):
            out[key] = [for_gemini(x) for x in out[key]]
    for key in _MAP:
        if isinstance(out.get(key), dict):
            out[key] = {name: for_gemini(x) for name, x in out[key].items()}
    kinds = out.get("type")
    kinds = kinds if isinstance(kinds, list) else [kinds]
    if any(isinstance(k, str) and k.lower() == "array" for k in kinds) and not (isinstance(out.get("items"), dict) and out["items"]):
        out["items"] = {"type": "string"}
    return out


def is_gemini(label: Any, model: Any) -> bool:
    """Does this request end at Google's Gemini: its own API, or a Gemini model behind another provider (OpenRouter,
    Ollama Cloud, a custom endpoint), which passes the schema through?"""
    return str(label or "") == "Gemini" or "gemini" in str(model or "").lower()
