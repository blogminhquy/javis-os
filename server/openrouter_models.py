"""Which model the OpenRouter card runs, in one place: its default, the list it offers before it has read OpenRouter's own,
and what a saved name becomes once its vendor ends it.

The default was `openai/gpt-4o-mini`. OpenAI ends that model on 2027-01-14 (openai_responses._SHUT_DOWN) and names
gpt-6-luna as its successor, which costs less. OpenRouter may keep the old one alive on Azure for a while, but Javis put
that name on the card, in the shipped settings and in the setup wizard, so the card must not depend on it. Every other
OpenAI model on OpenRouter was picked by the owner and stays. The Google ones follow gemini_models.

Light on purpose: config.py imports it. The two OpenAI names are checked against openai_responses by a test.
"""
from __future__ import annotations

import time

import gemini_models

DEFAULT_MODEL = "openai/gpt-6-luna"
CATALOG = [DEFAULT_MODEL, "anthropic/claude-sonnet-5.5", "google/" + gemini_models.DEFAULT_MODEL, "deepseek/deepseek-chat"]

# The default Javis shipped until 2026-12-27, and the first day (UTC) it moves on.
OLD_DEFAULT, OLD_DEFAULT_ENDS = "openai/gpt-4o-mini", "2027-01-14"


def current_model(model, default: str = DEFAULT_MODEL, today: str = "") -> str:
    """The id to send for a saved one: `default` when it is empty, the successor of a model that ended, with its routing
    suffix (":nitro"), the id itself otherwise."""
    m = str(model or "").strip()
    base, colon, route = m.partition(":")
    if base.lower() == OLD_DEFAULT:
        ended = (today or time.strftime("%Y-%m-%d", time.gmtime())) >= OLD_DEFAULT_ENDS
        return DEFAULT_MODEL + colon + route if ended else m
    return gemini_models.current_model(m, default, today)


def current_list(models) -> list:
    """A saved list of models with every ended name replaced by its successor, each name once."""
    return list(dict.fromkeys(current_model(m) for m in models or [] if m))
