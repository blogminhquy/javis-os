"""The number of the plugin API, and what that number promises.

A plugin talks to Javis through a small surface: the `ctx` its `register(ctx)` receives (plugins_host.PluginContext),
the question a permission provider is asked (access.py) and the principal it can read (identity.py). A pack built
against that surface breaks when Javis changes it. This module gives the surface one number, so a pack can say what
it needs and Javis can say what it offers.

- `VERSION` is that number. Adding to the surface (a new method, a new optional parameter at the end, a new key in
  the question) keeps it. Removing or renaming anything, or changing what a parameter means, raises it.
- A plugin states the number it was built against in `plugin.yaml`: `requires_api: 2`. A Javis offers every number
  from `OLDEST` to `VERSION`: raising `VERSION` for a breaking change also raises `OLDEST` once the old surface is
  gone. A plugin asking for a number outside that range is not loaded, and its card says why. A plugin that states
  nothing works with every number.
- Before the core updates, Javis reads the new release's range from its copy of this file (`api_range`) and warns
  the owner about every installed plugin the new core would not load (update_check.py, 2026-12-15).
- `contract()` is the surface, read from the code itself. `tests/python/test_plugin_api_contract.py` compares it with
  a stored copy and goes red when something a plugin may rely on was taken away without raising `VERSION`.
"""
import dataclasses
import inspect
import re

VERSION = 1
# The oldest number this Javis still offers. Only ever raised together with VERSION, for a change that breaks plugins.
OLDEST = 1

# What a plugin may call on `ctx.accounts()`.
# 2026-12-20: `set_temporary_password` and `must_change_password` (Javis Business v4). Invite links are ctx methods
# (`create_invite`, `revoke_invites`, `invite_status`, `set_temporary_password`), read with the rest of ctx below.
ACCOUNT_FUNCTIONS = ("listed", "get", "create", "rename", "set_password", "set_status", "remove",
                     "set_temporary_password", "must_change_password")
# What a plugin may call on `ctx.own_sub_brains()` (own_sub_brain.py).
OWN_SUB_BRAIN_FUNCTIONS = ("create", "find", "release", "release_account", "owner_of", "transfer")


def required_api(manifest) -> int:
    """The API number a plugin manifest asks for. 0 when it asks for none or the value is not a number."""
    try:
        n = int((manifest or {}).get("requires_api") or 0)
    except (TypeError, ValueError, OverflowError):   # OverflowError: `requires_api: .inf`
        return 0
    return n if n > 0 else 0


def supports(manifest, version=None, oldest=None) -> bool:
    """True when this Javis (or a Javis offering `oldest`..`version`) offers the API number the manifest asks for."""
    need = required_api(manifest)
    if not need:
        return True
    top = VERSION if version is None else version
    low = OLDEST if oldest is None else oldest
    return low <= need <= top


_NUMBER = {name: re.compile(rf"^{name}\s*=\s*(\d+)\s*(?:#.*)?$", re.M) for name in ("VERSION", "OLDEST")}


def api_range(source: str):
    """(version, oldest) a copy of this file offers, read from its text without running it (the copy of a release
    not installed yet). None when the text has no VERSION. A release from before OLDEST existed offers 1..VERSION."""
    m = _NUMBER["VERSION"].search(str(source or ""))
    if not m:
        return None
    version = int(m.group(1))
    o = _NUMBER["OLDEST"].search(str(source or ""))
    oldest = int(o.group(1)) if o else 1
    return (version, min(oldest, version))


def _parameters(fn) -> list:
    """Parameter names in order, "=" after one that has a default: what a caller may pass and how."""
    out = []
    for name, p in inspect.signature(fn).parameters.items():
        if name == "self":
            continue
        mark = {p.VAR_POSITIONAL: "*", p.VAR_KEYWORD: "**"}.get(p.kind, "")
        out.append(mark + name + ("=" if p.default is not p.empty else ""))
    return out


def contract() -> dict:
    """The plugin surface as the code has it now."""
    import access
    import account_activity
    import accounts
    import own_sub_brain
    import identity
    import locked_slots
    import plugins_host
    ctx = plugins_host.PluginContext
    methods = {name: _parameters(fn) for name, fn in vars(ctx).items()
               if callable(fn) and not name.startswith("_")}
    properties = sorted(name for name, v in vars(ctx).items() if isinstance(v, property) and not name.startswith("_"))
    made = plugins_host.PluginContext("contract", "bundled", plugins_host.STATE_DIR, None)
    attributes = sorted(k for k in vars(made) if not k.startswith("_"))
    return {
        "version": VERSION,
        "context_methods": dict(sorted(methods.items())),
        "context_attributes": sorted(set(attributes) | set(properties)),
        # E2 (2026-12-17): `menu` (one dashboard menu item opening the plugin's page) and `strings` (vi/en words for it),
        # checked by plugin_menu.py.
        "manifest_keys": ["requires_api", "menu", "strings"],
        # 2026-12-21: the keys of `menu`, and the locked slots a bundled or pack plugin may name in `menu.unlocks`
        # (locked_slots.py). A plugin that unlocks a slot needs a Javis whose list holds that slot.
        "menu_keys": ["label", "icon", "group", "page", "unlocks"],
        "menu_unlocks": sorted(locked_slots.SLOTS),
        "tool_levels": list(plugins_host.VALID_MIN_MODE),
        "access": {
            "question_version": access.QUESTION_VERSION,
            "question_keys": ["need", "user_id", "version", "via"],
            "classes": list(access.CLASSES),
            "allowed": _parameters(access.allowed),
            # The question about one connection: the keys it adds, and the levels it is asked for.
            "connection_question_keys": ["connection", "kind", "level"],
            "connection_levels": list(access.LEVELS),
            # The question about one brain an account opens in its chat (access.brain_allowed). `brain_kind` ("main" or
            # "sub") and `sub_brain_of` (reserved, always "" for now) were added 2026-12-20
            # (own_sub_brain.describe): another account's own Sub Brain is refused before the provider is asked.
            "brain_question_keys": ["brain", "brain_kind", "kind", "sub_brain_of"],
            # The question whether an account may write into that brain (access.brain_writable, kind "brain_write").
            "brain_write_question_keys": ["brain", "brain_kind", "kind", "sub_brain_of"],
            # The question whether an account may run on an engine and model of its own (access.model_allowed).
            "model_question_keys": ["kind", "model", "provider"],
            # The question whether an account may use the owner's bot on a channel from its linked chat
            # (access.channel_allowed, D6).
            "channel_question_keys": ["channel", "kind"],
            # Declared kinds (2026-12-20, Javis Business v4): a provider is asked these only when its
            # register_permission_provider(..., kinds=[...]) names them; otherwise the core answers the fallback.
            "declared_kinds": list(access.DECLARED_KINDS),
            # The customer chats of one channel account (access.inbox_level), asked from the top level down.
            "inbox_question_keys": ["channel_account", "kind", "level"],
            "inbox_levels": list(access.INBOX_LEVELS),
            # Background work an account may create (access.background_level), asked from the top level down.
            "background_question_keys": ["kind", "level"],
            "background_levels": list(access.BACKGROUND_LEVELS),
            # A share link or an exported file (access.share_allowed): one kind, "share", with `what`.
            "share_question_keys": ["kind", "what"],
            "share_whats": list(access.SHARE_WHATS),
            # The daily spend limit (access.spend_limit): the answer is a number of USD a day, or True for none.
            "spend_question_keys": ["kind"],
            # 2026-12-22: an agent or a workflow of a brain (access.agent_allowed) and the bot of a channel account
            # (access.channel_account_allowed), both declared kinds.
            "agent_question_keys": ["action", "brain", "brain_kind", "item", "kind", "what"],
            "agent_whats": list(access.AGENT_WHATS),
            "agent_actions": list(access.AGENT_ACTIONS),
            "channel_account_question_keys": ["action", "channel_account", "kind"],
            "channel_account_actions": list(access.CHANNEL_ACCOUNT_ACTIONS),
            # 2026-12-30: whether an account sets up a brain (access.brain_admin), a declared kind.
            "brain_admin_question_keys": ["brain", "brain_kind", "kind", "sub_brain_of"],
        },
        "principal_fields": [f.name for f in dataclasses.fields(identity.Principal)],
        "accounts": {name: _parameters(getattr(accounts, name)) for name in ACCOUNT_FUNCTIONS},
        "own_sub_brains": {name: _parameters(getattr(own_sub_brain, name)) for name in OWN_SUB_BRAIN_FUNCTIONS},
        # C10 (2026-12-20): what `ctx.connection_audit` and `ctx.usage_for` return (account_activity.py).
        "activity": {"audit_keys": list(account_activity.AUDIT_KEYS),
                     "usage_keys": list(account_activity.USAGE_KEYS),
                     "usage_account_keys": list(account_activity.USAGE_ACCOUNT_KEYS)},
    }


def broken_promises(stored: dict, now: dict) -> list:
    """What `stored` promised that `now` no longer keeps. Empty when a plugin built against `stored` still works."""
    out = []

    def gone(label, before, after):
        for item in before or []:
            if item not in (after or []):
                out.append(f"{label}: {item} was removed")

    for name, before in (stored.get("context_methods") or {}).items():
        after = (now.get("context_methods") or {}).get(name)
        if after is None:
            out.append(f"ctx.{name} was removed")
            continue
        if after[:len(before)] != before:
            out.append(f"ctx.{name}: parameters changed from {before} to {after}")
        elif any(not p.endswith("=") and not p.startswith("*") for p in after[len(before):]):
            out.append(f"ctx.{name}: a new parameter without a default was added: {after[len(before):]}")
    gone("ctx attribute", stored.get("context_attributes"), now.get("context_attributes"))
    gone("manifest key", stored.get("manifest_keys"), now.get("manifest_keys"))
    gone("tool level", stored.get("tool_levels"), now.get("tool_levels"))
    gone("principal field", stored.get("principal_fields"), now.get("principal_fields"))
    for group in ("accounts", "own_sub_brains"):
        for name, before in (stored.get(group) or {}).items():
            after = (now.get(group) or {}).get(name)
            if after is None:
                out.append(f"{group}.{name} was removed")
            elif after[:len(before)] != before:
                out.append(f"{group}.{name}: parameters changed from {before} to {after}")
    act, act_now = stored.get("activity") or {}, now.get("activity") or {}
    for key in ("audit_keys", "usage_keys", "usage_account_keys"):
        gone("activity " + key[:-1].replace("_", " "), act.get(key), act_now.get(key))
    a, b = stored.get("access") or {}, now.get("access") or {}
    gone("access question key", a.get("question_keys"), b.get("question_keys"))
    gone("access class", a.get("classes"), b.get("classes"))
    gone("access connection question key", a.get("connection_question_keys"), b.get("connection_question_keys"))
    gone("access connection level", a.get("connection_levels"), b.get("connection_levels"))
    gone("access brain question key", a.get("brain_question_keys"), b.get("brain_question_keys"))
    gone("access brain write question key", a.get("brain_write_question_keys"), b.get("brain_write_question_keys"))
    gone("access model question key", a.get("model_question_keys"), b.get("model_question_keys"))
    gone("access channel question key", a.get("channel_question_keys"), b.get("channel_question_keys"))
    gone("access declared kind", a.get("declared_kinds"), b.get("declared_kinds"))
    gone("access inbox question key", a.get("inbox_question_keys"), b.get("inbox_question_keys"))
    gone("access inbox level", a.get("inbox_levels"), b.get("inbox_levels"))
    gone("access background question key", a.get("background_question_keys"), b.get("background_question_keys"))
    gone("access background level", a.get("background_levels"), b.get("background_levels"))
    gone("access share question key", a.get("share_question_keys"), b.get("share_question_keys"))
    gone("access share what", a.get("share_whats"), b.get("share_whats"))
    gone("access spend question key", a.get("spend_question_keys"), b.get("spend_question_keys"))
    gone("access agent question key", a.get("agent_question_keys"), b.get("agent_question_keys"))
    gone("access agent what", a.get("agent_whats"), b.get("agent_whats"))
    gone("access agent action", a.get("agent_actions"), b.get("agent_actions"))
    gone("access channel account question key", a.get("channel_account_question_keys"),
         b.get("channel_account_question_keys"))
    gone("access channel account action", a.get("channel_account_actions"), b.get("channel_account_actions"))
    gone("access brain admin question key", a.get("brain_admin_question_keys"), b.get("brain_admin_question_keys"))
    if a.get("question_version") != b.get("question_version"):
        out.append(f"the access question version changed from {a.get('question_version')} to {b.get('question_version')}")
    before, after = a.get("allowed") or [], b.get("allowed") or []
    if after[:len(before)] != before:
        out.append(f"access.allowed: parameters changed from {before} to {after}")
    return out
