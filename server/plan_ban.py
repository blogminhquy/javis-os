"""A plan account its provider LOCKED (terms of service): the breaker that stops Javis moving to the card's next account.

2026-12-09 (owner): a Javis user's Antigravity account was locked, with Google's sentence "This service has been
disabled in this account for violation of Terms of Service. Please submit an appeal to continue using this product."
Google's consumer FAQ calls wrapping `agy` in other apps and automated account rotation unsupported. Until now a lock
read as one more refused run: the account rested 6 hours (aux_engine.cooldown_for, a 403) while the same job ran at
once on the card's next Google account, and the locked one was tried again 6 hours later. The owner keeps rotation on
subscription plans and the people who use it accept that risk; this module does what Javis can: not make a lock worse.

The breaker: the first lock seen on a plan card pauses the WHOLE card (every account of it). Chat turns, customer bots,
workflow steps, team turns and background work then use the next card of the usage order, never another account of
the locked card. The owner is told once, with what to do. The pause is kept over a restart and lifts when the owner
turns off or removes the locked account on the Models page (plan_accounts.save) or chooses the card on purpose
(main._clear_pin_limit), so the remaining accounts only run again after a person has looked.

Only text the PROVIDER prints for a locked account trips it; a quota refusal or a lost sign-in never does. The app is
imported lazily (config, inbox, plan_accounts), so the detector can be tested alone.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

# What a provider says when it locked the account, lower case, matched inside one line. The first two are Google's
# sentence as users quoted it on Google's forum (Antigravity CLI, Gemini CLI, December 2026). OpenAI names a
# deactivated account `account_deactivated`; Anthropic's API says "This organization has been disabled."
_PATTERNS = (
    "disabled in this account for violation of terms of service",
    "submit an appeal to continue using this product",
    "account_deactivated", "account has been deactivated",
    "organization has been disabled",
)
# Printed as the ANSWER (a CLI that writes its refusal as the reply), only the sentences nobody would write to a
# customer: a support bot may well tell one that "your account has been deactivated".
_ANSWER_PATTERNS = _PATTERNS[:3]
# A line about an MCP server is that server's account, never the plan's (as signin_loss._NOT_THE_PLAN).
_NOT_THE_PLAN = ("mcp",)
ANSWER_MAX_CHARS = 400
ERROR_SCAN_CHARS = 2000

_FILE = "plan_bans.json"
_NAMES = {"antigravity-cli": "Antigravity CLI", "openai-oauth": "ChatGPT", "grok-cli": "Grok Build",
          "anthropic-cli": "Claude Code"}
_cache = {"key": None, "data": {}}


def is_ban_error(text, answer: bool = False) -> bool:
    """Whether `text` says the provider locked the plan account.

    `answer=False`: an engine's own error, any line of it may say so. `answer=True`: the text came out as the reply; it
    only counts when it is one short refusal, so an answer that talks about locked accounts is left alone."""
    raw = str(text or "").strip()
    if not raw:
        return False
    if answer and (len(raw) > ANSWER_MAX_CHARS or raw.count("\n") > 2):
        return False
    pats = _ANSWER_PATTERNS if answer else _PATTERNS
    for line in raw[:ERROR_SCAN_CHARS].lower().splitlines():
        if any(skip in line for skip in _NOT_THE_PLAN):
            continue
        if any(p in line for p in pats):
            return True
    return False


def _path() -> Path:
    import config as cfgmod
    return Path(cfgmod.STATE_DIR) / _FILE


def _load() -> dict:
    """{provider: {account_id: {'at': epoch, 'text': str}}}, re-read only when the file changed."""
    p = _path()
    try:
        st = p.stat()
        key = (str(p), st.st_mtime_ns, st.st_size)
    except OSError:
        _cache.update(key=None, data={})
        return {}
    if _cache["key"] != key:
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        _cache.update(key=key, data=d if isinstance(d, dict) else {})
    return _cache["data"]


def _save(d: dict) -> None:
    p = _path()
    tmp = p.with_name(p.name + ".tmp")
    try:
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, p)
    except OSError as e:
        print(f"[plan ban] save: {type(e).__name__}: {e}", file=sys.stderr)
    _cache["key"] = None


def locked(provider: str) -> dict:
    """{account_id: {'at', 'text'}} of the card's accounts known to be locked."""
    d = _load().get(str(provider or ""))
    return dict(d) if isinstance(d, dict) else {}


def paused(provider: str) -> bool:
    """Whether the breaker holds the card: one of its accounts is locked and the owner has not acted yet."""
    return bool(locked(provider))


def trip(provider: str, account: str, text, now: float = None, tell: bool = True) -> bool:
    """Record that `account` of plan card `provider` was locked; the card pauses. True when the card was running until
    now (the owner is then told once). Never raises: a mark must not turn one failure into two."""
    prov, acc = str(provider or ""), str(account or "") or "main"
    if not prov:
        return False
    try:
        d = {k: dict(v) for k, v in _load().items() if isinstance(v, dict)}
        first = not d.get(prov)
        if acc in d.get(prov, {}):
            return False
        d.setdefault(prov, {})[acc] = {"at": float(time.time() if now is None else now),
                                       "text": " ".join(str(text or "").split())[:300]}
        _save(d)
        print(f"[plan ban] {prov} account {acc} was locked by its provider: the card is paused", file=sys.stderr)
        if tell and first:
            _tell(prov, acc, d[prov][acc]["text"])
        return first
    except Exception as e:  # noqa: BLE001
        print(f"[plan ban] trip {prov}: {type(e).__name__}: {e}", file=sys.stderr)
        return False


def forget(provider: str, account_ids) -> bool:
    """The owner turned off or removed these accounts: their locks go, and the card runs again once none is left."""
    prov = str(provider or "")
    ids = {str(a) for a in (account_ids or ())}
    d = _load()
    cur = d.get(prov)
    if not isinstance(cur, dict) or not ids & set(cur):
        return False
    d = {k: dict(v) for k, v in d.items() if isinstance(v, dict)}
    for a in ids:
        d[prov].pop(a, None)
    if not d[prov]:
        d.pop(prov)
    _save(d)
    return True


def clear(provider: str) -> bool:
    """The owner chose the card on purpose: every lock of it goes. True when there was one."""
    prov = str(provider or "")
    d = _load()
    if not d.get(prov):
        return False
    _save({k: v for k, v in d.items() if k != prov})
    return True


def _account_name(provider: str, account: str) -> tuple:
    """(vi, en) name of an account as the Models page shows it: its label, or its place in the card's list."""
    try:
        import config as cfgmod
        import plan_accounts
        lst = plan_accounts.accounts(cfgmod.read_settings().get("model") or {}, provider)
        for i, a in enumerate(lst):
            if a["id"] == account:
                if a["label"]:
                    return a["label"], a["label"]
                return f"tài khoản {i + 1}", f"account {i + 1}"
    except Exception:  # noqa: BLE001 - a plain name only
        pass
    return ("tài khoản 1", "account 1") if account == "main" else ("một tài khoản", "one account")


def _tell(provider: str, account: str, detail: str) -> None:
    name = _NAMES.get(provider, provider)
    vi_acc, en_acc = _account_name(provider, account)
    try:
        import inbox
        import localefmt
        inbox.add(localefmt.chu(
            f"{name}: {vi_acc} vừa bị nhà cung cấp khoá (báo vi phạm điều khoản). Javis đã tạm ngắt cả thẻ {name} và "
            "KHÔNG tự chuyển sang tài khoản khác của thẻ này; việc mới chạy bằng model kế tiếp trong thứ tự (nếu có). "
            f"Nên làm: kháng nghị theo email của nhà cung cấp. Ở trang Models, Tắt hoặc Xoá {vi_acc} trong danh sách "
            "tài khoản của thẻ thì thẻ chạy lại bằng các tài khoản còn lại; chọn lại thẻ làm model chính cũng mở lại."
            + (f" Chi tiết: {detail}" if detail else ""),
            f"{name}: {en_acc} was just locked by its provider (a terms of service violation). Javis paused the whole "
            f"{name} card and will NOT move to another account of it; new work runs on the next model in the order "
            f"(if any). What to do: appeal through the provider's email. On the Models page, turn off or remove "
            f"{en_acc} in the card's account list and the card runs again on the other accounts; choosing the card "
            "as the main model again also reopens it." + (f" Details: {detail}" if detail else "")),
            kind="system", dedup=f"plan-ban:{provider}:{account}")
    except Exception as e:  # noqa: BLE001 - a missed notice never fails the turn
        print(f"[plan ban] notice {provider}: {type(e).__name__}: {e}", file=sys.stderr)
