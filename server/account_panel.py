"""The account part of the composer's "Plan usage limits" sheet (2026-12-18).

The sheet shows the brain the composer runs on. Picking a model already picked the card (Claude Code, ChatGPT,
OpenRouter...), so the sheet does not repeat the card: it names the ACCOUNT that runs now, and a small drop-down lists
the card's other accounts (a plan card's sign-ins, an API card's keys) to switch to in one tap.

For an API key it also shows money: the balance the provider reports where its API gives one with an ordinary key
(OpenRouter, DeepSeek), and what Javis itself measured spending on that card today and this month (usage_store, an
estimate from the price table for providers that send no bill). Providers with no balance API get a link to their
own billing page instead of a number Javis would have to make up.

Pure parts (reordering, key tails, spending sums, reading the providers' replies) are tested without a network.
"""
import asyncio
import hashlib
import sys
import time

import config as cfgmod
import model_routing
import plan_accounts

PLAN_CARDS = ("anthropic-cli", "openai-oauth", "grok-cli", "antigravity-cli")

# The provider's own billing page, for the cards whose API gives no balance with an ordinary key.
BALANCE_URL = {
    "openrouter": "https://openrouter.ai/settings/credits",
    "anthropic-api": "https://console.anthropic.com/settings/billing",
    "openai": "https://platform.openai.com/settings/organization/billing/overview",
    "gemini": "https://aistudio.google.com/usage",
    "groq": "https://console.groq.com/settings/billing",
    "deepseek": "https://platform.deepseek.com/usage",
    "ollama": "https://ollama.com/settings",
}
# Cards whose balance Javis reads from the provider (see `balance`).
HAS_BALANCE = ("openrouter", "deepseek")

BALANCE_TTL = 60.0          # one read a minute per key at most: the sheet asks each time it opens
_CACHE: dict = {}           # (provider, sha256 of the key) -> (epoch, result); never the key itself


def tail(key: str) -> str:
    """The last four characters of a key, never more: enough to tell two keys apart on a phone."""
    k = str(key or "").strip()
    return "…" + k[-4:] if len(k) >= 8 else ""


def move_first(items: list, account_id: str) -> list:
    """The card's account list with `account_id` first and switched on, the others in their order. A card runs on the
    first account that can, so this is what "use this account" means. The list is returned unchanged when the id is
    not in it."""
    lst = [dict(a) for a in items or [] if isinstance(a, dict)]
    pick = next((a for a in lst if str(a.get("id") or "") == str(account_id or "")), None)
    if not pick:
        return lst
    pick["enabled"] = True
    return [pick] + [a for a in lst if a is not pick]


def spend(days: dict, provider: str, today: str) -> dict:
    """{"today", "month"} in USD that Javis measured on one card. `days` is usage_store's {"YYYY-MM-DD": {"provider|model":
    {"cost"...}}}; a cost it could not price counts as 0."""
    pre = str(provider or "") + "|"
    month = str(today or "")[:7]
    tday = tmonth = 0.0
    for day, bucket in (days or {}).items():
        if not str(day).startswith(month) or not isinstance(bucket, dict):
            continue
        for key, e in bucket.items():
            if not str(key).startswith(pre) or not isinstance(e, dict):
                continue
            c = float(e.get("cost") or 0.0)
            tmonth += c
            if day == today:
                tday += c
    return {"today": round(tday, 4), "month": round(tmonth, 4)}


def _num(x):
    try:
        return None if x is None or x == "" else float(x)
    except (TypeError, ValueError):
        return None


def read_openrouter(key_reply: dict, credits_reply: dict) -> dict:
    """OpenRouter's GET /api/v1/key (this key's own limit and spending) and GET /api/v1/credits (the account's money)
    -> what the sheet draws. Either reply may be missing."""
    out = {"currency": "USD"}
    c = (credits_reply or {}).get("data") or {}
    total, used = _num(c.get("total_credits")), _num(c.get("total_usage"))
    if total is not None and used is not None:
        out.update(total=round(total, 4), remaining=round(total - used, 4))
    k = (key_reply or {}).get("data") or {}
    lim = _num(k.get("limit"))
    if lim:
        left = _num(k.get("limit_remaining"))
        out.update(limit=round(lim, 4), limit_used=round(lim - left, 4) if left is not None else None,
                   limit_reset=str(k.get("limit_reset") or ""))
    if k.get("is_free_tier"):
        out["free_tier"] = True
    return out if len(out) > 1 else {}


def read_deepseek(reply: dict) -> dict:
    """DeepSeek's GET /user/balance -> {"currency", "remaining"}. US dollars first when the account holds both."""
    infos = [i for i in (reply or {}).get("balance_infos") or [] if isinstance(i, dict)]
    if not infos:
        return {}
    pick = next((i for i in infos if str(i.get("currency") or "").upper() == "USD"), infos[0])
    amt = _num(pick.get("total_balance"))
    if amt is None:
        return {}
    out = {"currency": str(pick.get("currency") or "USD").upper(), "remaining": round(amt, 4)}
    if reply.get("is_available") is False:
        out["empty"] = True
    return out


async def _get_json(client, url: str, key: str):
    try:
        r = await client.get(url, headers={"Authorization": f"Bearer {key}"})
        return r.json() if r.status_code == 200 else None
    except Exception as e:  # noqa: BLE001 - no number is better than a broken sheet
        print(f"[account panel] {url.split('/')[2]}: {type(e).__name__}", file=sys.stderr)
        return None


async def balance(provider: str, key: str, now: float = None) -> dict:
    """The money the provider reports for this key, {} when it gives none (or the call failed)."""
    if provider not in HAS_BALANCE or not key:
        return {}
    now = time.time() if now is None else now
    ck = (provider, hashlib.sha256(key.encode("utf-8")).hexdigest())
    hit = _CACHE.get(ck)
    if hit and now - hit[0] < BALANCE_TTL:
        return hit[1]
    import httpx
    async with httpx.AsyncClient(timeout=8) as client:
        if provider == "openrouter":
            kr, cr = await asyncio.gather(_get_json(client, "https://openrouter.ai/api/v1/key", key),
                                          _get_json(client, "https://openrouter.ai/api/v1/credits", key))
            res = read_openrouter(kr or {}, cr or {})
        else:
            res = read_deepseek(await _get_json(client, "https://api.deepseek.com/user/balance", key) or {})
    if res:
        res["at"] = int(now)
    _CACHE[ck] = (now, res)
    return res


# ------------------------------------------------------------------ plan cards

def _main_identity(provider: str) -> dict:
    """{'email', 'plan'} of account 1, the card's own sign-in. Read from what the card already keeps; no CLI call
    beyond the cached `claude auth status`."""
    import plan_limits
    try:
        if provider == "anthropic-cli":
            from claude_cli import auth_status
            st = auth_status() or {}
            return {"email": str(st.get("email") or ""), "plan": str(st.get("goi_ten") or st.get("plan") or "")}
        if provider == "openai-oauth":
            import openai_oauth
            o = (cfgmod.read_settings().get("model") or {}).get("openai_oauth") or {}
            claims = openai_oauth._decode_jwt_claims(str(o.get("id_token") or ""))
            return {"email": str(claims.get("email") or ""), "plan": plan_limits.ten_goi(o.get("plan") or "", "codex")}
        if provider == "grok-cli":
            import grok_cli
            st = grok_cli.auth_status() or {}
            return {"email": str(st.get("account") or ""), "plan": plan_limits.ten_goi(st.get("plan") or "", "grok")}
    except Exception as e:  # noqa: BLE001 - a missing name only shortens the row
        print(f"[account panel] identity {provider}: {type(e).__name__}: {e}", file=sys.stderr)
    return {"email": "", "plan": ""}


def plan_view(m: dict, provider: str) -> dict:
    """A plan card's accounts for the sheet: the one running now first-class, the others to switch to."""
    cur = plan_accounts.current(m, provider)
    rows = []
    for a in plan_accounts.view(m, provider):
        if a.get("main"):
            a.update({k: v for k, v in _main_identity(provider).items() if v})
        rows.append({"id": a["id"], "label": a.get("label") or "", "email": a.get("email") or "",
                     "plan": a.get("plan") or "", "enabled": a.get("enabled", True),
                     "signed_in": a.get("signed_in", True), "resting_until": a.get("resting_until") or 0,
                     "locked": bool(a.get("locked")), "current": a["id"] == cur, "held": bool(a.get("held"))})
    return {"kind": "plan", "accounts": rows, "current": cur}


# ------------------------------------------------------------------- API cards

def api_view(m: dict, provider: str, key_field: str, multi: bool) -> dict:
    """An API card's keys for the sheet (tails only, never a key) and the key that runs now."""
    rows, cur, key = [], "", ""
    if multi:
        act = model_routing.active_account(m, provider, key_field)
        cur = act["id"] if act else ""
        key = act["key"] if act else ""
        for a in model_routing.accounts(m, provider, key_field):
            if not a["key"]:
                continue
            rows.append({"id": a["id"], "label": a["label"], "tail": tail(a["key"]), "enabled": a["enabled"],
                         "resting_until": model_routing.resting_until(provider, a["id"]), "current": a["id"] == cur})
    elif key_field and m.get(key_field):
        key = str(m[key_field])
        rows.append({"id": "", "label": "", "tail": tail(key), "enabled": True, "resting_until": 0, "current": True})
    return {"kind": "api", "accounts": rows, "current": cur, "_key": key}
