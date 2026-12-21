"""Ready-made gateways for the two "bring your own address" cards (OpenAI Compatible, Claude Compatible).

Owner 29/11/2026: "mở rộng thêm các nhà cung cấp". Most providers worth adding already speak the OpenAI or the
Anthropic format, so they run on the two gateway cards today; the only thing in the way was knowing the right
address. A wrong address is the usual failure (a missing /v1, the chat URL pasted instead of the base, the
consumer endpoint of a provider that sells a separate coding plan). So the card offers these as one-tap choices:
the tap fills the name and the address, the owner pastes the key, and the normal connect check still decides.

Why a list and not new provider cards: each of these is the same engine code as the card it sits on. A card per
seller would multiply the Models page, the routing order and every `prov ==` branch for no new capability.

Rules for an entry:
- `base` is the address the seller documents for its OpenAI or Anthropic endpoint. The addresses were checked
  against the provider catalog of earendil-works/pi (packages/ai/src/providers, 2026-11) where it has them.
- `models` stays empty unless the seller has a stable alias that will not rot. Model names change every few weeks
  and a hand-written list goes wrong silently; the connect check reads the seller's own /models list instead.
  An entry with models only fills the suggestions of the Claude Compatible model box, which opens when a seller
  lists none.
- `console` is where the key is made, the console root rather than a deep link, because deep links move.
- `plan` marks a monthly coding plan (paid by subscription, not per token); the picker lists those first, in their
  own group.
- `session_header` names a header the seller requires on every request, carrying one stable id per conversation.
  OpenCode Go answers 400 MissingSessionID without `x-opencode-session` (enforced from 2026-09). `session_headers()`
  adds it for any request to that seller's address, so every path (chat, tool rounds, background work, the model
  list) sends it without the owner typing a header.
"""
from __future__ import annotations

import hashlib
import uuid
from urllib.parse import urlparse

OPENAI = "openai-compat"
ANTHROPIC = "anthropic-compat"

PRESETS = (
    # ---- OpenAI Compatible ----
    {"id": "kimi-code", "card": OPENAI, "name": "Kimi Code", "plan": True,
     "base": "https://api.kimi.com/coding/v1", "console": "https://www.kimi.com/code", "models": []},
    {"id": "glm-coding", "card": OPENAI, "name": "GLM Coding Plan (Z.ai)", "plan": True,
     "base": "https://api.z.ai/api/coding/paas/v4", "console": "https://z.ai", "models": []},
    {"id": "moonshot", "card": OPENAI, "name": "Moonshot Kimi API",
     "base": "https://api.moonshot.ai/v1", "console": "https://platform.moonshot.ai", "models": []},
    {"id": "minimax", "card": OPENAI, "name": "MiniMax",
     "base": "https://api.minimax.io/v1", "console": "https://platform.minimax.io", "models": []},
    {"id": "qwen", "card": OPENAI, "name": "Qwen (Alibaba Cloud)",
     "base": "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
     "console": "https://modelstudio.console.alibabacloud.com", "models": []},
    {"id": "xai", "card": OPENAI, "name": "xAI Grok API",
     "base": "https://api.x.ai/v1", "console": "https://console.x.ai", "models": []},
    {"id": "mistral", "card": OPENAI, "name": "Mistral",
     "base": "https://api.mistral.ai/v1", "console": "https://console.mistral.ai", "models": []},
    {"id": "cerebras", "card": OPENAI, "name": "Cerebras",
     "base": "https://api.cerebras.ai/v1", "console": "https://cloud.cerebras.ai", "models": []},
    {"id": "together", "card": OPENAI, "name": "Together AI",
     "base": "https://api.together.ai/v1", "console": "https://api.together.ai", "models": []},
    {"id": "fireworks", "card": OPENAI, "name": "Fireworks",
     "base": "https://api.fireworks.ai/inference/v1", "console": "https://fireworks.ai", "models": []},
    {"id": "nvidia", "card": OPENAI, "name": "NVIDIA NIM",
     "base": "https://integrate.api.nvidia.com/v1", "console": "https://build.nvidia.com", "models": []},
    {"id": "huggingface", "card": OPENAI, "name": "Hugging Face",
     "base": "https://router.huggingface.co/v1", "console": "https://huggingface.co/settings/tokens", "models": []},
    {"id": "mimo", "card": OPENAI, "name": "Xiaomi MiMo",
     "base": "https://api.xiaomimimo.com/v1", "console": "https://platform.xiaomimimo.com", "models": []},
    # Chat Completions models of the Go plan (GLM, Kimi, DeepSeek, MiMo...). Its MiniMax and Qwen models speak only the
    # Anthropic format and its GPT/Grok models only the Responses API, so they do not run on this card.
    {"id": "opencode-go", "card": OPENAI, "name": "OpenCode Go", "plan": True,
     "base": "https://opencode.ai/inference/go/openai/v1", "console": "https://opencode.ai", "models": [],
     "session_header": "x-opencode-session"},
    # ---- Claude Compatible ----
    {"id": "kimi-code-a", "card": ANTHROPIC, "name": "Kimi Code", "plan": True,
     "base": "https://api.kimi.com/coding", "console": "https://www.kimi.com/code",
     "models": ["kimi-for-coding"]},
    {"id": "glm-coding-a", "card": ANTHROPIC, "name": "GLM Coding Plan (Z.ai)", "plan": True,
     "base": "https://api.z.ai/api/anthropic", "console": "https://z.ai", "models": []},
    {"id": "minimax-a", "card": ANTHROPIC, "name": "MiniMax",
     "base": "https://api.minimax.io/anthropic", "console": "https://platform.minimax.io", "models": []},
)


def _norm(base: str) -> str:
    """The comparable form of an address: lower-case host, no trailing slash, no /v1 suffix.

    The two cards normalise differently on save (Claude Compatible drops /v1, OpenAI Compatible keeps it), so a
    preset is matched on this neutral form, not on the exact string."""
    base = str(base or "").strip().rstrip("/")
    for tail in ("/chat/completions", "/messages"):
        if base.endswith(tail):
            base = base[: -len(tail)].rstrip("/")
    if base.endswith("/v1"):
        base = base[: -len("/v1")].rstrip("/")
    try:
        u = urlparse(base)
        if u.netloc:
            return f"{u.netloc.lower()}{u.path}"
    except Exception:
        pass
    return base.lower()


def for_card(card: str) -> list:
    """The presets of one card, in display order, as plain dicts the page can draw."""
    return [{"id": p["id"], "name": p["name"], "base": p["base"], "console": p["console"],
             "models": list(p["models"]), "plan": bool(p.get("plan"))}
            for p in PRESETS if p["card"] == card]


def match(card: str, base: str) -> dict | None:
    """The preset of `card` whose address is `base`, or None (an address the owner typed by hand)."""
    want = _norm(base)
    if not want:
        return None
    for p in PRESETS:
        if p["card"] == card and _norm(p["base"]) == want:
            return p
    return None


def suggested_models(card: str, base: str) -> list:
    """Model names to offer when the gateway at `base` lists none: the preset's stable aliases, else []."""
    p = match(card, base)
    return list(p["models"]) if p else []


def _conversation_key() -> str:
    """The conversation the current request belongs to, from the turn the host bound (never from model output):
    the dashboard chat session, else the channel chat, else the background job. "" when nothing is bound."""
    try:
        import turn_context
        turn = turn_context.current() or {}
    except Exception:
        turn = {}
    if turn.get("session_id"):
        return "session:" + str(turn["session_id"])
    if turn.get("chat_id"):
        return "chat:" + str(turn.get("kenh") or "") + ":" + str(turn["chat_id"])
    if turn.get("job"):
        return "job:" + str(turn["job"])
    return ""


def session_value() -> str:
    """One stable, opaque id per conversation. Hashed, so no chat or user id leaves the machine as it is. With no
    conversation bound (a one-off background call) a fresh id per call: a shared fixed id would lump unrelated
    work into one session on the seller's side."""
    key = _conversation_key()
    if not key:
        return "javis-" + uuid.uuid4().hex
    return "javis-" + hashlib.sha256(("javis-session:" + key).encode("utf-8")).hexdigest()[:32]


def session_headers(url: str) -> dict:
    """Extra headers a seller requires for a request to `url` (its chat, models or any other path), else {}."""
    target = _norm(url)
    if not target:
        return {}
    for p in PRESETS:
        name = p.get("session_header")
        if not name:
            continue
        base = _norm(p["base"])
        if target == base or target.startswith(base + "/"):
            return {name: session_value()}
    return {}
