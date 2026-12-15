"""The number of the plugin API, and what that number promises.

A plugin talks to Javis through a small surface: the `ctx` its `register(ctx)` receives (plugins_host.PluginContext),
the question a permission provider is asked (access.py) and the principal it can read (identity.py). A pack built
against that surface breaks when Javis changes it. This module gives the surface one number, so a pack can say what
it needs and Javis can say what it offers.

- `VERSION` is that number. Adding to the surface (a new method, a new optional parameter at the end, a new key in
  the question) keeps it. Removing or renaming anything, or changing what a parameter means, raises it.
- A plugin states the lowest number it works with in `plugin.yaml`: `requires_api: 2`. A plugin asking for more than
  this Javis offers is not loaded, and its card says why. A plugin that states nothing works with every number.
- `contract()` is the surface, read from the code itself. `tests/python/test_plugin_api_contract.py` compares it with
  a stored copy and goes red when something a plugin may rely on was taken away without raising `VERSION`.
"""
import dataclasses
import inspect

VERSION = 1

# What a plugin may call on `ctx.accounts()`.
ACCOUNT_FUNCTIONS = ("listed", "get", "create", "rename", "set_password", "set_status", "remove")


def required_api(manifest) -> int:
    """The API number a plugin manifest asks for. 0 when it asks for none or the value is not a number."""
    try:
        n = int((manifest or {}).get("requires_api") or 0)
    except (TypeError, ValueError, OverflowError):   # OverflowError: `requires_api: .inf`
        return 0
    return n if n > 0 else 0


def supports(manifest) -> bool:
    """True when this Javis offers the API number the manifest asks for."""
    return required_api(manifest) <= VERSION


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
    import accounts
    import identity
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
        "manifest_keys": ["requires_api"],
        "tool_levels": list(plugins_host.VALID_MIN_MODE),
        "access": {
            "question_version": access.QUESTION_VERSION,
            "question_keys": ["need", "user_id", "version", "via"],
            "classes": list(access.CLASSES),
            "allowed": _parameters(access.allowed),
            # The question about one connection: the keys it adds, and the levels it is asked for.
            "connection_question_keys": ["connection", "kind", "level"],
            "connection_levels": list(access.LEVELS),
            # The question about one brain an account opens in its chat (access.brain_allowed).
            "brain_question_keys": ["brain", "kind"],
            # The question whether an account may write into that brain (access.brain_writable, kind "brain_write").
            "brain_write_question_keys": ["brain", "kind"],
            # The question whether an account may run on an engine and model of its own (access.model_allowed).
            "model_question_keys": ["kind", "model", "provider"],
        },
        "principal_fields": [f.name for f in dataclasses.fields(identity.Principal)],
        "accounts": {name: _parameters(getattr(accounts, name)) for name in ACCOUNT_FUNCTIONS},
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
    for name, before in (stored.get("accounts") or {}).items():
        after = (now.get("accounts") or {}).get(name)
        if after is None:
            out.append(f"accounts.{name} was removed")
        elif after[:len(before)] != before:
            out.append(f"accounts.{name}: parameters changed from {before} to {after}")
    a, b = stored.get("access") or {}, now.get("access") or {}
    gone("access question key", a.get("question_keys"), b.get("question_keys"))
    gone("access class", a.get("classes"), b.get("classes"))
    gone("access connection question key", a.get("connection_question_keys"), b.get("connection_question_keys"))
    gone("access connection level", a.get("connection_levels"), b.get("connection_levels"))
    gone("access brain question key", a.get("brain_question_keys"), b.get("brain_question_keys"))
    gone("access brain write question key", a.get("brain_write_question_keys"), b.get("brain_write_question_keys"))
    gone("access model question key", a.get("model_question_keys"), b.get("model_question_keys"))
    if a.get("question_version") != b.get("question_version"):
        out.append(f"the access question version changed from {a.get('question_version')} to {b.get('question_version')}")
    before, after = a.get("allowed") or [], b.get("allowed") or []
    if after[:len(before)] != before:
        out.append(f"access.allowed: parameters changed from {before} to {after}")
    return out
