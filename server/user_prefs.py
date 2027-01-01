"""Personal preferences of each account (2026-12-15): menu order, voice, default brain, main model, since 2026-12-17
the dashboard language (`ui_lang`), since 2026-12-27 the rest of their Models page (`ai`, member_models.py), and since
2026-12-31 the partners and workflows they pinned (`partner_pins`, member_agents.py).

The owner's own choices stay where they always were (settings.json, the Models page, the default-brain pointer): the
owner IS the install. An account other than the owner keeps its own choices here, one entry per account id, in
`STATE_DIR/.user-prefs.json`. Nothing in this file grants anything: a stored brain or model is only a wish, checked
again on every turn against what the account may open and what the install can run (server/main.py
`_member_default_brain`, `_member_model_cfg`). A grant taken back or a key removed later makes the wish fall back to the
install's choice, it never opens anything.

Not under `STATE_DIR/accounts/`: that folder holds extra provider logins (plan_accounts.py, openai_oauth.py).
"""
import json
import os
import re
import threading

import access
import account_agents
import config as cfgmod
import identity
import member_models
import model_routing
import voice_note
from private_files import staged_bytes

KEYS = ("menu_order", "voice", "default_brain", "main_model", "ui_lang", "ai", "partner_pins")
# The shape of a dashboard language code (lang_registry._DICT_NAME). Whether the app offers it is the caller's question
# (main.me_prefs_set asks main._ui_lang_choices), as for a brain or a model.
_UI_LANG = re.compile(r"^[a-z]{2,3}(-[a-z0-9]{2,8})?$")
MENU_MAX = 100                                  # rail items and plugin items, with room to grow
_MENU_ITEM = re.compile(r"^[a-z0-9][a-z0-9_.:-]{0,67}$")   # "ext:" plus a plugin slug of up to 64
_BRAIN_MAX = 200
PINS_MAX = 200                                  # [what, brain name, slug] of each pinned partner or workflow
_CARD = re.compile(r"^[a-z0-9-]{1,40}$")         # a card of the Models page
_ACCOUNT = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_MODEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,119}$")   # passed as one argv item to the plan CLIs

_lock = threading.Lock()


class PrefsError(ValueError):
    """A value that cannot be stored; `args[0]` is a short English reason for the API answer."""


def path():
    return cfgmod.STATE_DIR / ".user-prefs.json"


def _read_all(strict=False) -> dict:
    """Every account's choices. A missing file is {}. A file that cannot be read or parsed is {} for reading, but
    with `strict` (before a write) it raises PrefsError: rewriting it from {} would wipe every other account's
    choices, so it is left as it is for the owner to look at."""
    try:
        data = json.loads(path().read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        if strict:
            raise PrefsError("the saved choices cannot be read, nothing was changed") from e
        return {}
    if not isinstance(data, dict):
        if strict:
            raise PrefsError("the saved choices cannot be read, nothing was changed")
        return {}
    return data


def _write_all(data: dict) -> None:
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True).encode("utf-8")
    with staged_bytes(target, body, sync=True) as tmp:
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass    # a volume without POSIX permissions
        os.replace(tmp, target)


def _uid(user_id) -> str:
    uid = identity.clean_user_id(user_id)
    if not uid or uid == identity.OWNER_ID:
        raise PrefsError("not an account")
    return uid


def get(user_id) -> dict:
    """The stored choices of one account, {} when it has none (or for the owner, whose choices live in settings)."""
    try:
        uid = _uid(user_id)
    except PrefsError:
        return {}
    rec = _read_all().get(uid)
    return {k: rec[k] for k in KEYS if k in rec} if isinstance(rec, dict) else {}


def clean(patch) -> dict:
    """The patch as it will be stored. A key set to None (or "", or []) is removed; anything malformed raises.

    Only the SHAPE is checked here. Whether the account may open that brain, or run on that model, is the caller's
    question (it needs the grants and the install's engines)."""
    if not isinstance(patch, dict):
        raise PrefsError("expected an object")
    out = {}
    for k, v in patch.items():
        if k not in KEYS:
            raise PrefsError(f"unknown preference: {k}")
        if v in (None, "", [], {}):
            out[k] = None
            continue
        if k == "menu_order":
            if not isinstance(v, list) or len(v) > MENU_MAX:
                raise PrefsError("menu_order: a list of at most 60 item ids")
            items = []
            for x in v:
                x = str(x)
                if not _MENU_ITEM.match(x):
                    raise PrefsError("menu_order: bad item id")
                if x not in items:
                    items.append(x)
            out[k] = items
        elif k == "voice":
            if not isinstance(v, dict) or set(v) - {"edge_voice", "rate"}:
                raise PrefsError("voice: only edge_voice and rate")
            voice = {}
            ev, rate = str(v.get("edge_voice") or "").strip(), str(v.get("rate") or "").strip()
            if ev:
                if not voice_note.valid_edge_voice(ev):
                    raise PrefsError("voice: bad edge_voice")
                voice["edge_voice"] = ev
            if rate:
                if not voice_note.valid_rate(rate):
                    raise PrefsError("voice: rate looks like +10% or -20%")
                voice["rate"] = rate
            out[k] = voice or None
        elif k == "default_brain":
            b = str(v).strip()
            if len(b) > _BRAIN_MAX or "\x00" in b:
                raise PrefsError("default_brain: bad name")
            out[k] = b
        elif k == "ui_lang":
            code = str(v).strip().lower()
            if not _UI_LANG.match(code):
                raise PrefsError("ui_lang: a language code like vi or en")
            out[k] = code
        elif k == "main_model":
            if not isinstance(v, dict) or set(v) - {"provider", "model"}:
                raise PrefsError("main_model: only provider and model")
            prov, model = str(v.get("provider") or "").strip(), str(v.get("model") or "").strip()
            if not _CARD.match(prov) or (model and not _MODEL.match(model)):
                raise PrefsError("main_model: bad provider or model")
            out[k] = {"provider": prov, "model": model}
        elif k == "ai":
            out[k] = _clean_ai(v) or None
        elif k == "partner_pins":
            out[k] = _clean_pins(v)
    return out


def _clean_pins(v) -> list:
    """The pinned partners and workflows as stored: [what, brain name, slug] each, never twice. A pin opens nothing:
    the page only orders with it what the account may use."""
    if not isinstance(v, list) or len(v) > PINS_MAX:
        raise PrefsError("partner_pins: a list of at most 200 pins")
    out = []
    for x in v:
        if not (isinstance(x, (list, tuple)) and len(x) == 3 and all(isinstance(p, str) and p for p in x)
                and x[0] in access.AGENT_WHATS and len(x[1]) <= _BRAIN_MAX and account_agents.slug_ok(x[2])):
            raise PrefsError("partner_pins: [what, brain, slug] each")
        if list(x) not in out:
            out.append(list(x))
    return out


def model_ok(name) -> bool:
    """Whether a model name has the shape a choice can be stored in."""
    return bool(_MODEL.match(str(name or "")))


def _clean_ai(v) -> dict:
    """The `ai` choices (member_models.py) with empty parts left out."""
    if not isinstance(v, dict) or set(v) - {"order", "cards", "background", "accounts"}:
        raise PrefsError("ai: only order, cards, background and accounts")
    line, cards, bg, accs = v.get("order") or [], v.get("cards") or {}, v.get("background") or "", v.get("accounts") or {}
    if not isinstance(line, list) or not isinstance(cards, dict) or not isinstance(accs, dict) \
            or max(len(line), len(cards), len(accs)) > member_models.ORDER_MAX:
        raise PrefsError("ai: bad shape")
    if not all(isinstance(p, str) and _CARD.match(p) for p in [*line, *cards, *accs, *([bg] if bg else [])]):
        raise PrefsError("ai: bad card")
    out = {"order": list(dict.fromkeys(line)), "cards": {}, "background": bg, "accounts": {}}
    for p, c in cards.items():
        if not isinstance(c, dict) or set(c) - {"model", "reasoning"}:
            raise PrefsError("ai: only model and reasoning on a card")
        model, level = str(c.get("model") or ""), str(c.get("reasoning") or "")
        if (model and not _MODEL.match(model)) or (level and level not in model_routing.LEVELS):
            raise PrefsError("ai: bad model or reasoning")
        if model or level:
            out["cards"][p] = {a: b for a, b in (("model", model), ("reasoning", level)) if b}
    for p, ids in accs.items():
        if not isinstance(ids, list) or len(ids) > member_models.ACCOUNTS_MAX \
                or not all(isinstance(x, str) and _ACCOUNT.match(x) for x in ids):
            raise PrefsError("ai: bad account list")
        if ids:
            out["accounts"][p] = list(dict.fromkeys(ids))
    return {a: b for a, b in out.items() if b}


def update(user_id, patch) -> dict:
    """Merge a cleaned patch into one account's choices and return them. `patch` may be a function: it is given the
    choices as they are on disk, under the lock, and returns the patch (two taps in a row then both count). Raises
    PrefsError for the owner."""
    uid = _uid(user_id)
    changes = None if callable(patch) else clean(patch)
    with _lock:
        data = _read_all(strict=True)
        rec = dict(data.get(uid) or {})
        if changes is None:
            changes = clean(patch({k: rec[k] for k in KEYS if k in rec}))
        for k, v in changes.items():
            if v is None:
                rec.pop(k, None)
            else:
                rec[k] = v
        if rec:
            data[uid] = rec
        else:
            data.pop(uid, None)
        _write_all(data)
    return {k: rec[k] for k in KEYS if k in rec}


def forget(user_id) -> None:
    """Drop an account's choices (the account was removed; a later account with the same id starts clean)."""
    try:
        uid = _uid(user_id)
    except PrefsError:
        return
    with _lock:
        data = _read_all(strict=True)
        if uid in data:
            del data[uid]
            _write_all(data)


def edge_voice(user_id) -> str:
    return str((get(user_id).get("voice") or {}).get("edge_voice") or "")


def rate(user_id) -> str:
    return str((get(user_id).get("voice") or {}).get("rate") or "")
