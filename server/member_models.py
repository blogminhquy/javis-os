"""The Models page of an account that is not the owner (2026-12-27): what the person chose, and the model settings
their turns run on.

The owner's Models page writes `settings["model"]`, the install's own choices. A person on the team keeps theirs in
user_prefs.py: `main_model` (the card on top) and `ai`:

    order        [card, ...]                    the usage order the person arranged; `main_model` is its first card
    cards        {card: {"model", "reasoning"}} what a card runs for them; a missing part follows the install's card
    background   card                           their background work runs on it; missing = automatic
    accounts     {card: [account id, ...]}      which of the card's AI accounts goes first (ai_accounts.keep)

All of it is a wish. `card()` asks the permission provider on every turn whether the person may pick that model, and
the card the install runs first is always theirs with the install's own model, granted or not: that is what they run on
when nothing else is theirs. Pure functions on plain dicts, `allowed(card, model)` handed in, so main.py keeps the
wiring and tests need no server.
"""
import model_routing

ORDER_MAX = 40
ACCOUNTS_MAX = 100


def ai(prefs) -> dict:
    v = (prefs or {}).get("ai")
    return v if isinstance(v, dict) else {}


def order(prefs) -> list:
    """The person's usage order, [] when they never arranged one. `main_model` alone (set through POST /me/prefs) puts
    that card first."""
    head = str(((prefs or {}).get("main_model") or {}).get("provider") or "")
    if not head:
        return []
    return [head] + [p for p in ai(prefs).get("order") or [] if p != head]


def choice(prefs, prov) -> dict:
    """{"model", "reasoning"} the person picked on one card, "" for a part they left to the install."""
    c = (ai(prefs).get("cards") or {}).get(prov) or {}
    main = (prefs or {}).get("main_model") or {}
    model = str(c.get("model") or "")
    if main.get("provider") == prov and main.get("model"):
        model = str(main["model"])
    return {"model": model, "reasoning": str(c.get("reasoning") or "")}


def background(prefs) -> str:
    return str(ai(prefs).get("background") or "")


def account_order(prefs, prov) -> list:
    return list((ai(prefs).get("accounts") or {}).get(prov) or [])


def card(m, prefs, prov, allowed, first_of, turn=False):
    """What `prov` runs for this person: {"model", "reasoning", "follow", "granted"}, or None when the card is not
    theirs to pick. `follow`: the model is the install's, not one they picked. `granted`: they may pick another.
    `first_of()`: the first of the card's known models they may pick, "" for none; it may ask about hundreds, so it is
    called only when needed. `turn`: asked for a turn, which reads the model and the effort only."""
    want, inst = choice(prefs, prov), model_routing.profile(m, prov)
    level = want["reasoning"] or inst["reasoning"]
    if want["model"] and allowed(prov, want["model"]):
        return {"model": want["model"], "reasoning": level, "follow": False, "granted": True}
    if allowed(prov, "") or (inst["model"] and allowed(prov, inst["model"])):
        return {"model": inst["model"], "reasoning": level, "follow": True, "granted": True}
    main = prov == model_routing.main_provider(m)
    first = "" if main and turn and not want["reasoning"] else first_of()
    if main:
        return {"model": inst["model"], "reasoning": level if first else inst["reasoning"], "follow": True,
                "granted": bool(first)}
    return {"model": first, "reasoning": level, "follow": False, "granted": True} if first else None


def settings_for(m, prefs, card_of, can_lead, top="") -> dict:
    """The `model` section a turn of this person runs on: the install's (`m` itself when they chose nothing), with
    their order and what each card runs for them. `card_of(prov)` is `card`; `can_lead(prov, model)` says the card can
    take a turn here at all (signed in, a confined path for accounts). `top`: a card to put first (background work).

    Cards of the install the person did not place stay behind theirs, as before: a turn that finds none of its own
    cards ready still gets an answer on the install's choice."""
    mine = order(prefs)
    if top:
        mine = [top] + [p for p in mine or model_routing.order(m) if p != top]
    chosen = set(ai(prefs).get("cards") or {})
    if not mine and not chosen:
        return m
    got = {}
    for p in dict.fromkeys(mine + sorted(chosen)):
        c = card_of(p)
        if c and can_lead(p, "" if c["follow"] else c["model"]):
            got[p] = c
    mine = [p for p in mine if p in got]
    if not mine and not got:
        return m
    line = mine + [p for p in model_routing.order(m) if p not in mine]
    out = dict(m)
    # Every card's profile is written down before the order changes: one never edited borrows the old MAIN's fields.
    out["profiles"] = {**(m.get("profiles") or {}), **{p: model_routing.profile(m, p) for p in line},
                       **{p: {"model": c["model"], "reasoning": c["reasoning"]} for p, c in got.items()}}
    out["order"] = line
    model_routing.sync_main(out)
    return out


def for_chat(prefs, pin, level, lead) -> dict:
    """What one chat of this person runs on (2026-12-31): the model picked in it (`pin`, {"provider", "model"} or {})
    ahead of what they set for all of their chats, and the effort picked in it (`level`, "" for none) on that card, or
    on `lead()`, the card the chat runs on, when it has no model of its own. A copy for this chat only: nothing is
    saved, and `card()` still asks about every part of it on every turn."""
    prov, out = str((pin or {}).get("provider") or ""), dict(prefs or {})
    if prov:
        head = out.get("main_model") or {}
        kept = with_card(prefs, head["provider"], head["model"])["ai"] if head.get("model") else ai(prefs)
        out["ai"] = {**kept, "order": [prov] + [p for p in order(prefs) if p != prov]}
        out["main_model"] = {"provider": prov, "model": str(pin.get("model") or "")}
        out.update(with_card(out, prov, out["main_model"]["model"], level or None))
    elif level:
        out.update(with_card(out, lead(), None, level))
    return out


def moved(prefs, line, cards) -> dict:
    """The patch that saves a new usage order. `line`: the cards from the top, `cards(prov)` as `card`."""
    c, was = cards(line[0]) or {}, (prefs or {}).get("main_model") or {}
    kept = with_card(prefs, was["provider"], was["model"])["ai"] if was.get("model") else ai(prefs)
    return {"main_model": {"provider": line[0], "model": "" if c.get("follow") else c.get("model") or ""},
            "ai": {**kept, "order": list(line)}}


def with_card(prefs, prov, model=None, reasoning=None) -> dict:
    """The patch that saves what one card runs. "" gives that part back to the install."""
    a = dict(ai(prefs))
    cards = dict(a.get("cards") or {})
    now = choice(prefs, prov)
    if model is not None:
        now["model"] = str(model or "")
    if reasoning is not None:
        now["reasoning"] = str(reasoning or "")
    cards[prov] = {k: v for k, v in now.items() if v}
    a["cards"] = {p: c for p, c in cards.items() if c}
    out = {"ai": a}
    if ((prefs or {}).get("main_model") or {}).get("provider") == prov:
        out["main_model"] = {"provider": prov, "model": now["model"]}
    return out


def with_background(prefs, prov) -> dict:
    a = {k: v for k, v in ai(prefs).items() if k != "background"}
    return {"ai": {**a, "background": prov} if prov else a}


def with_accounts(prefs, prov, ids) -> dict:
    a = dict(ai(prefs))
    accs = {p: x for p, x in (a.get("accounts") or {}).items() if p != prov}
    if ids:
        accs[prov] = list(ids)
    a["accounts"] = accs
    return {"ai": a}
