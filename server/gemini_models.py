"""Which Gemini model Javis runs, in one place: the default of the Gemini card, and what a retired name becomes.

The default used to be typed out in seven files (engine, config, main, stt_models, voice_brain...), so when Google
retired Gemini 2.5 Flash every one of them kept asking for it. On Google's own API such a request is answered by the
successor since 2026-12-01, while OpenRouter has no provider for it any more and the turn fails.

Dates and successors: ai.google.dev/gemini-api/docs/deprecations, read 2026-12-27. Google moves those dates (Gemini 2.5
was announced for 2026-10-16 first), so a name counts as retired from its day on, not before.
"""
from __future__ import annotations

import re
import time

# Google's successor of 2.5 Flash at the same price (0.30 / 2.50 USD per 1M tokens). It takes audio and tools, and thinks
# as little as a model of this generation can unless asked to.
DEFAULT_MODEL = "gemini-3.5-flash-lite"
# The list a picker shows until it has asked Google for the live one.
CATALOG = [DEFAULT_MODEL, "gemini-3.8-flash", "gemini-4-carbon"]

# Retired model: (first day it no longer answers under its own name, successor). `gemini-2.5-flash-lite` is NOT here: Google
# still serves it.
_RETIRED = {
    "gemini-2.0-flash": ("2026-06-01", DEFAULT_MODEL),
    "gemini-2.0-flash-lite": ("2026-06-01", DEFAULT_MODEL),
    "gemini-2.5-flash": ("2026-12-01", DEFAULT_MODEL),
    "gemini-2.5-pro": ("2026-12-01", "gemini-3.8-flash"),
    "gemini-4-argon": ("2026-12-15", "gemini-4-carbon"),
}
# Gone from Google's own API only: OpenRouter still runs it through Google Vertex, so "google/gemini-4-argon" stays.
_OWN_API_ONLY = {"gemini-4-argon"}
_REVISION = re.compile(r"-\d{3}$")      # gemini-2.0-flash-001 leaves with gemini-2.0-flash
# "gemini-2.5-flash" -> ("2", "5"), "gemini-4-carbon" -> ("4", None).
_VERSION = re.compile(r"(?:^|/)gemini-(\d+)(?:\.(\d+))?(?![\d.])")


def current_model(model, default: str = DEFAULT_MODEL, today: str = "") -> str:
    """The model to send for a saved name: `default` when it is empty, the successor once Google retired it (UTC day),
    the name itself otherwise. An OpenRouter id ("google/gemini-2.5-flash:nitro") keeps its prefix and its routing suffix;
    ":free" is a catalog entry of its own and stays. Every other vendor's id passes through untouched, so OpenRouter
    callers may hand over any model."""
    m = str(model or "").strip()
    if not m:
        return default
    vendor, _, name = m.rpartition("/")
    if vendor.lower() not in ("", "google", "models"):
        return m
    base, _, route = name.partition(":")
    base = _REVISION.sub("", base.lower())
    gone = _RETIRED.get(base)
    if not gone or route.lower() == "free" or (vendor.lower() == "google" and base in _OWN_API_ONLY):
        return m
    if (today or time.strftime("%Y-%m-%d", time.gmtime())) < gone[0]:
        return m
    return (vendor + "/" if vendor else "") + gone[1] + (":" + route if route else "")


def current_list(models) -> list:
    """A saved list of models with every retired name replaced by its successor, each name once."""
    return list(dict.fromkeys(current_model(m) for m in models or [] if m))


def generation(model) -> tuple:
    """(3, 5) for "gemini-3.5-flash-lite", (4, 0) for "google/gemini-4-carbon", (0, 0) without a version number."""
    v = _VERSION.search(str(model or "").lower())
    return (int(v.group(1)), int(v.group(2) or 0)) if v else (0, 0)


def least_thinking(model) -> dict:
    """`thinkingConfig` of a generateContent call that should spend as little time thinking as the model allows.

    Gemini 2.5 takes a token budget and 0 turns it off. From 3 on it takes a level instead and cannot be turned off:
    "minimal" exists on Flash-Lite, while 3.8 Flash and the larger ones answer 400 to it and start at "low"."""
    if generation(model) >= (3, 0):
        return {"thinkingLevel": "minimal" if "flash-lite" in str(model).lower() else "low"}
    return {"thinkingBudget": 0}
