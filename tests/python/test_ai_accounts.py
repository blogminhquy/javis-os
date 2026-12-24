"""AI accounts for staff, the core's side (2026-12-22, server/ai_accounts.py).

    python tests/run.py ai_accounts

Locks:
1. With no plugin nothing changes: every account is the owner's, the owner and shared work use all of them, a
   rotation asks nobody.
2. The list a plugin reads: provider, account, holder, label, kind, signed_in, added_at; never an e-mail or a token.
   `added_at` is above 0, stays the same while the account stays, and is new for a new sign-in under a reused id.
3. The question kind "ai_account" ("use" and "add"): asked as the plugin expects; a provider that did not declare it
   keeps the owner's accounts for a person and nothing else; an error is no; the owner's own accounts never ask.
4. Rotation follows the answer: a person refused every key of a card never gets the old single key field either.
5. Removing: `remove` takes the account off and tells the plugin, account 1 of a plan card is refused, the hooks have
   one holder at a time.
6. The bell: `notify_owner` takes only a plugin page as its path, and the notice opens it.
7. Usage: a person's turn notes its AI account, and `usage_for` counts it per day under `ai_accounts`.
8. The plan sign-in routes: a person signs in only while a plugin runs AI accounts for staff and says yes to `add`,
   never Antigravity, and never goes on with someone else's sign-in.
9. The real Javis Business pack (when its repository is next to this one, or JAVIS_BUSINESS_DIR names it): it sees the
   core as supporting AI accounts, refuses a staff member the owner's private account and allows it once shared.
"""
from _paths import ROOT, SERVER  # noqa: F401
import importlib.util
import io
import json
import time
import os
import sys
import tempfile
import zipfile
from pathlib import Path

_STATE = Path(tempfile.mkdtemp(prefix="javis-ai-accounts-"))
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"

import config as cfgmod   # noqa: E402

OWNER_NAME, OWNER_PW = "admin", "matkhau-chu-1"
_s = cfgmod.read_settings()
_s["auth"] = {"username": OWNER_NAME, **dict(zip(("password_hash", "salt"), cfgmod.hash_password(OWNER_PW)))}
cfgmod.write_settings(_s)

import main               # noqa: E402,F401
import access             # noqa: E402
import accounts           # noqa: E402
import ai_accounts        # noqa: E402
import identity           # noqa: E402
import model_routing      # noqa: E402
import plan_accounts      # noqa: E402
import turn_context       # noqa: E402
import usage_store        # noqa: E402
import account_activity   # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


def model():
    return cfgmod.read_settings().get("model") or {}


def put_keys(provider, items):
    with cfgmod._SETTINGS_LOCK:
        cfg = cfgmod.read_settings()
        model_routing.save_accounts(cfg["model"], provider, items, ai_accounts.API_CARDS[provider])
        model_routing.add_to_order(cfg["model"], provider)
        cfgmod.write_settings(cfg)


def row(provider, account):
    return next((r for r in ai_accounts.listing() if (r["provider"], r["account"]) == (provider, account)), None)


# ---- 1. no plugin ----
check("API cards come from main", ai_accounts.API_CARDS.get("openrouter") == "openrouter_key"
      and "openai-compat" not in ai_accounts.API_CARDS and "ollama-local" not in ai_accounts.API_CARDS)
put_keys("openrouter", [{"id": "acc_aaaa", "label": "Gói chính", "enabled": True, "key": "sk-or-v1-aaaaaaaaaaaa"},
                        {"id": "acc_bbbb", "label": "", "enabled": True, "key": "sk-or-v1-bbbbbbbbbbbb"}])
m = model()
check("a new key is the owner's, stamped in the same save",
      ai_accounts.meta(m, "openrouter", "acc_aaaa")["holder"] == "owner"
      and ai_accounts.meta(m, "openrouter", "acc_aaaa")["added_at"] > 0)
check("no plugin: the owner and shared work use every key, nobody is asked",
      [a["id"] for a in ai_accounts.keep(m, "openrouter", [{"id": "acc_aaaa"}, {"id": "acc_bbbb"}], "owner")]
      == ["acc_aaaa", "acc_bbbb"]
      and len(ai_accounts.keep(m, "openrouter", [{"id": "acc_aaaa"}, {"id": "acc_bbbb"}], "")) == 2)
check("no plugin: the rotation is as before", [a["id"] for a in model_routing.usable_accounts(
    m, "openrouter", "openrouter_key")] == ["acc_aaaa", "acc_bbbb"])
check("no plugin: a person uses nothing (no provider, no person)",
      access.ai_account_allowed("lan", "use", provider="openrouter", account="acc_aaaa", holder="owner",
                                added_at=1.0) is False)

# ---- 2. the list ----
rows = ai_accounts.listing()
r = row("openrouter", "acc_aaaa")
check("the list has the keys the plugin reads", r is not None and set(r) == {
    "provider", "account", "holder", "label", "kind", "signed_in", "added_at"}, r)
check("label is the name typed, kind api, signed in", r and r["label"] == "Gói chính" and r["kind"] == "api"
      and r["signed_in"] is True)
check("never a token in the list", "sk-or" not in json.dumps(rows))
first = r["added_at"] if r else 0
check("added_at stays while the account stays", row("openrouter", "acc_aaaa")["added_at"] == first > 0)
put_keys("openrouter", [{"id": "acc_bbbb", "label": "", "enabled": True, "key": "sk-or-v1-bbbbbbbbbbbb"}])
check("a removed account is gone from the list", row("openrouter", "acc_aaaa") is None)
put_keys("openrouter", [{"id": "acc_aaaa", "label": "Gói chính", "enabled": True, "key": "sk-or-v1-aaaaaaaaaaaa"},
                        {"id": "acc_bbbb", "label": "", "enabled": True, "key": "sk-or-v1-bbbbbbbbbbbb"}])
again = row("openrouter", "acc_aaaa")["added_at"]
check("signed in again under the same id: a new added_at", again > first, (first, again))
put_keys("openrouter", [{"id": "acc_aaaa", "label": "Gói chính", "enabled": True, "key": "sk-or-v1-cccccccccccc"},
                        {"id": "acc_bbbb", "label": "", "enabled": True, "key": "sk-or-v1-bbbbbbbbbbbb"}])
check("another key under the same id is a new sign-in", row("openrouter", "acc_aaaa")["added_at"] > again)
moved = row("openrouter", "acc_aaaa")["added_at"]
put_keys("openrouter", [{"id": "acc_bbbb", "label": "", "enabled": True, "key": "sk-or-v1-bbbbbbbbbbbb"},
                        {"id": "acc_aaaa", "label": "Đổi tên", "enabled": True, "key": "sk-or-v1-cccccccccccc"}])
check("a reorder or a new name is the same sign-in", row("openrouter", "acc_aaaa")["added_at"] == moved)
with cfgmod._SETTINGS_LOCK:
    cfg = cfgmod.read_settings()
    cfg["model"].setdefault("accounts", {})["groq"] = [{"id": "acc_old", "label": "", "enabled": True}]
    cfg["model"].setdefault("account_keys", {})["acc_old"] = "gsk_old"
    cfgmod.write_settings(cfg)
check("an account from before holders gets an entry when first listed", (row("groq", "acc_old") or {}).get(
    "added_at", 0) > 0 and row("groq", "acc_old")["holder"] == "owner")
check("account 1 of a plan card is listed only while its card is signed in",
      (row("anthropic-cli", "main") is not None) == ("anthropic-cli" in ai_accounts._connected(cfgmod.read_settings())))

# ---- 3. the question ----
asked = []


def provider_says(answer, kinds=("ai_account",)):
    def fn(q):
        asked.append(dict(q))
        if isinstance(answer, Exception):
            raise answer
        return answer(q) if callable(answer) else answer
    access.set_provider(fn, name="fake", kinds=kinds)


accounts.create("lan", "Lan")
accounts.set_password("lan", "matkhau-lan-1")
provider_says(True)
ok = access.ai_account_allowed("lan", "use", provider="openrouter", account="acc_aaaa", holder="owner", added_at=5.0)
q = asked[-1] if asked else {}
check("a person's use is asked with the fields the plugin reads", ok is True and q.get("kind") == "ai_account"
      and q.get("action") == "use" and q.get("need") == "member" and q.get("user_id") == "lan"
      and q.get("provider") == "openrouter" and q.get("account") == "acc_aaaa" and q.get("holder") == "owner"
      and q.get("added_at") == 5.0 and q.get("version") == access.QUESTION_VERSION, q)
asked.clear()
check("add is asked with the card only", access.ai_account_allowed("lan", "add", provider="grok-cli") is True
      and asked and asked[-1].get("action") == "add" and asked[-1].get("provider") == "grok-cli"
      and "account" not in asked[-1], asked[-1:])
asked.clear()
check("the owner's own account never asks", access.ai_account_allowed(
    "owner", "use", provider="openrouter", account="acc_aaaa", holder="owner", added_at=5.0) is True and not asked)
check("the owner on a person's account asks (user_id owner)", access.ai_account_allowed(
    "owner", "use", provider="openrouter", account="acc_x", holder="lan", added_at=5.0) is True
      and asked and asked[-1]["user_id"] == "owner" and asked[-1]["holder"] == "lan")
provider_says(lambda q: q["user_id"] == "owner")
check("the owner on a person's account follows the answer", access.ai_account_allowed(
    "owner", "use", provider="openrouter", account="acc_x", holder="lan", added_at=5.0) is True
      and access.ai_account_allowed("lan", "use", provider="openrouter", account="acc_aaaa", holder="owner",
                                    added_at=5.0) is False)
provider_says(RuntimeError("boom"))
check("a provider that raises is no", access.ai_account_allowed(
    "lan", "use", provider="openrouter", account="acc_aaaa", holder="owner", added_at=5.0) is False)
provider_says("yes")
check("an answer that is not True is no", access.ai_account_allowed(
    "lan", "use", provider="openrouter", account="acc_aaaa", holder="owner", added_at=5.0) is False)
provider_says(True)
check("missing fields, an unknown action or NOBODY: no", not access.ai_account_allowed(
    "lan", "use", provider="openrouter", holder="owner") and not access.ai_account_allowed(
    "lan", "steal", provider="openrouter") and not access.ai_account_allowed(
    identity.NOBODY, "add", provider="openrouter"))
accounts.create("hung", "Hùng")
check("an account held by someone not open is nobody's", access.ai_account_allowed(
    "owner", "use", provider="openrouter", account="acc_x", holder="ghost", added_at=5.0) is False)
provider_says(True, kinds=())
asked.clear()
check("a provider without the kind: a person keeps the owner's accounts, not asked",
      access.ai_account_allowed("lan", "use", provider="openrouter", account="acc_aaaa", holder="owner",
                                added_at=5.0) is True and not asked)
check("a provider without the kind: no one else's account, no own sign-in", not access.ai_account_allowed(
    "lan", "use", provider="openrouter", account="acc_x", holder="hung", added_at=5.0)
      and not access.ai_account_allowed("lan", "add", provider="openrouter")
      and not access.ai_account_allowed("owner", "use", provider="openrouter", account="acc_x", holder="lan",
                                        added_at=5.0))

# ---- 4. rotation follows the answer ----
provider_says(lambda q: q.get("account") == "acc_bbbb")
m = model()
with ai_accounts.acting_as("lan"):
    lan_keys = [a["id"] for a in model_routing.usable_accounts(m, "openrouter", "openrouter_key")]
    lan_key = main._provider_key(m, main._provider_def("openrouter"))
check("a person rotates over what it may use", lan_keys == ["acc_bbbb"], lan_keys)
check("the turn's key is that account's", lan_key == "sk-or-v1-bbbbbbbbbbbb")
with ai_accounts.acting_as("owner"):
    own = [a["id"] for a in model_routing.usable_accounts(m, "openrouter", "openrouter_key")]
check("the owner keeps every key", own == ["acc_bbbb", "acc_aaaa"], own)
provider_says(False)
with ai_accounts.acting_as("lan"):
    none_key = main._provider_key(m, main._provider_def("openrouter"))
    ready = main._route_ready(m, "openrouter")
    why = main._member_account_refusal(m, "openrouter")
check("refused every key: no key at all, never the old single field", none_key == "", none_key)
check("refused every key: the card is not ready and the turn is told why", ready is False and why)
with ai_accounts.acting_as("lan"):
    try:
        plan_accounts.current(m, "openai-oauth") if plan_accounts.in_use("openai-oauth") else None
        plan_raise = not plan_accounts.in_use("openai-oauth")
    except ai_accounts.NoAccount:
        plan_raise = True
check("a plan card with no account for the person raises NoAccount (never account 1)", plan_raise)

# A person's own key: held by it, the owner and shared work keep off it unless the provider says yes.
with cfgmod._SETTINGS_LOCK:
    cfg = cfgmod.read_settings()
    ai_accounts.put(cfg["model"], "openrouter", "acc_bbbb", "lan")
    cfgmod.write_settings(cfg)
m = model()
provider_says(lambda q: q["user_id"] == "lan")
check("shared work never runs on a person's account", [a["id"] for a in ai_accounts.keep(
    m, "openrouter", [{"id": "acc_aaaa"}, {"id": "acc_bbbb"}], "")] == ["acc_aaaa"])
check("the owner runs on it only when the provider says yes", [a["id"] for a in ai_accounts.keep(
    m, "openrouter", [{"id": "acc_aaaa"}, {"id": "acc_bbbb"}], "owner")] == ["acc_aaaa"])
check("its holder runs on it when the provider says yes", ai_accounts.allowed(m, "openrouter", "acc_bbbb", "lan"))
check("the list names its holder", row("openrouter", "acc_bbbb")["holder"] == "lan")

# ---- 5. removing and the hooks ----
access.clear_provider() if hasattr(access, "clear_provider") else access.set_provider(None)
heard = {"added": [], "removed": []}
ai_accounts.set_hooks("javis.business", lambda *a: heard["added"].append(a),
                      lambda *a: heard["removed"].append(a))
try:
    ai_accounts.set_hooks("other", lambda *a: None, lambda *a: None)
    second = True
except ValueError:
    second = False
check("one plugin holds the hooks", second is False and ai_accounts.hooks_slug() == "javis.business")
held = row("openrouter", "acc_aaaa")["added_at"]
check("remove takes an account off", ai_accounts.remove("openrouter", "acc_aaaa") is True
      and row("openrouter", "acc_aaaa") is None and "acc_aaaa" not in model().get("account_keys", {}))
check("the plugin hears of it with its added_at", ("openrouter", "acc_aaaa", held) in heard["removed"],
      heard["removed"])
check("removing what is gone is done", ai_accounts.remove("openrouter", "acc_aaaa") is True)
check("account 1 of a plan card is refused (its Disconnect removes it)",
      ai_accounts.remove("anthropic-cli", "main") is False)
check("an unknown card is refused", ai_accounts.remove("nope", "acc_1") is False)
put_keys("openrouter", [{"id": "acc_bbbb", "label": "", "enabled": True, "key": "sk-or-v1-bbbbbbbbbbbb"},
                        {"id": "acc_dddd", "label": "", "enabled": True, "key": "sk-or-v1-dddddddddddd"}])
ai_accounts.flush_added()
check("an owner's new key: the plugin hears of it after the save",
      any(a[0] == "owner" and a[1:3] == ("openrouter", "acc_dddd") and a[4] > 0 for a in heard["added"]),
      heard["added"])
check("the hooks leave with their plugin", ai_accounts.clear_hooks("other") is False
      and ai_accounts.clear_hooks("javis.business") is True and ai_accounts.hooks_slug() == "")


def boom(*a):
    raise RuntimeError("refused")


ai_accounts.set_hooks("javis.business", boom, lambda *a: None)
with cfgmod._SETTINGS_LOCK:
    cfg = cfgmod.read_settings()
    model_routing.save_accounts(cfg["model"], "groq", [{"id": "acc_lan", "label": "", "enabled": True,
                                                       "key": "gsk_lan"}], "groq_key")
    cfgmod.write_settings(cfg)
ai_accounts._PENDING.clear()
got = ai_accounts.signed_in("groq", "acc_lan", "lan")
check("a person's sign-in the plugin refuses is removed again", got.get("ok") is False and got.get("error")
      and row("groq", "acc_lan") is None)
with cfgmod._SETTINGS_LOCK:
    cfg = cfgmod.read_settings()
    model_routing.save_accounts(cfg["model"], "groq", [{"id": "acc_own", "label": "", "enabled": True,
                                                       "key": "gsk_own"}], "groq_key")
    cfgmod.write_settings(cfg)
ai_accounts._PENDING.clear()
got = ai_accounts.signed_in("groq", "acc_own", "owner", {"mode": "shared"})
check("the owner's sign-in stays whatever the plugin says", got.get("ok") is True and row("groq", "acc_own"))
ai_accounts.clear_hooks("javis.business")

# ---- 6. the bell ----
item = ai_accounts.notify_owner("Tài khoản AI", "Lan góp một tài khoản", "/ext/javis.business/#ai=openrouter|acc_1")
check("a notice for the owner opens the plugin page", item.get("channel") == "ext:/ext/javis.business/#ai=openrouter|acc_1"
      and item.get("body") == "Lan góp một tài khoản" and item.get("level") == "important", item)
for bad in ("https://evil.example/", "/settings", "/ext/../x", "javascript:alert(1)"):
    try:
        ai_accounts.notify_owner("x", "y", bad)
        refused = False
    except ValueError:
        refused = True
    check(f"a notice path that is not a plugin page is refused: {bad}", refused)
check("a notice with no path is fine", ai_accounts.notify_owner("x", "y").get("channel", "") == "")
js = (ROOT / "dashboard" / "notifications.js").read_text(encoding="utf-8")
check("the bell opens a plugin page notice", "ext:" in js and "JavisExtHash" in js)

# ---- 7. usage ----
turn = turn_context.make("dashboard", session_id="s1")
identity.stamp_turn(turn, identity.user("lan", "session"))
tok = turn_context.bind(turn)
box = ai_accounts.track()
ai_accounts.note("openrouter", "acc_bbbb")
check("a person's turn names its AI account in usage", usage_store.who().get("ai_account") == "openrouter|acc_bbbb")
usage_store.record("openrouter", "x/y", 10, 5)
usage_store.record("openrouter", "x/y", 10, 5)     # a second call (tool round) of the same turn
ai_accounts.untrack(box)
box = ai_accounts.track()                           # a second turn on the same account
ai_accounts.note("openrouter", "acc_bbbb")
usage_store.record("openrouter", "x/y", 10, 5)
ai_accounts.untrack(box)
check("outside a tracked turn no account is named", "ai_account" not in usage_store.who())
turn_context.reset(tok)
u = account_activity.usage_for(["lan"], days=2)
days = (u.get("accounts", {}).get("lan") or {}).get("days") or {}
counts = [d.get("ai_accounts") for d in days.values() if d.get("ai_accounts")]
# Review 2026-12-22: the plugin reads these as turns; the two calls of one turn count once, so 3 calls are 2 turns.
check("usage counts turns per AI account per day, not calls", counts and counts[0].get("openrouter|acc_bbbb") == 2, u)

# ---- 8. the plan sign-in routes ----
from fastapi.testclient import TestClient  # noqa: E402


def login(name, pw):
    c = TestClient(main.app)
    r = c.post("/auth/login", data={"username": name, "password": pw})
    assert r.json().get("ok"), r.text[:200]
    return c


provider_says(True, kinds=())
lan_c = login("lan", "matkhau-lan-1")
r = lan_c.post("/plan-accounts/login-start", json={"provider": "grok-cli", "label": "Của Lan"})
check("a provider without AI accounts: a person cannot start a sign-in", r.status_code == 403, r.text[:200])
r = lan_c.get("/me/ai-accounts")
check("the slot is off without a plugin running AI accounts", r.status_code == 200 and r.json().get("on") is False
      and r.json().get("script") == "", r.text[:200])
provider_says(True)
ai_accounts.set_hooks("fake", lambda *a: None, lambda *a: None)
check("ready only while the hooks and the kind come from one plugin", ai_accounts.ready() is True)
r = lan_c.get("/me/ai-accounts")
d = r.json() if r.status_code == 200 else {}
check("the slot names the plugin's script and the cards", d.get("on") is True and d.get("script") == "/ext/fake/ai.js"
      and any(c["id"] == "openrouter" and c["signin"] is False for c in d.get("cards", []))
      and not any(c["id"] == "antigravity-cli" and c["signin"] for c in d.get("cards", [])), d)
r = lan_c.post("/plan-accounts/login-start", json={"provider": "antigravity-cli"})
check("never Antigravity for a person", r.status_code == 403, r.text[:200])
provider_says(lambda q: q.get("action") != "add")
r = lan_c.post("/plan-accounts/login-start", json={"provider": "grok-cli"})
check("a provider that says no to add: refused", r.status_code == 403, r.text[:200])
provider_says(True)
main._PLAN_LOGIN["acc_someone"] = {"provider": "grok-cli", "holder": "hung", "ts": time.time()}
r = lan_c.get("/plan-accounts/login-poll", params={"provider": "grok-cli", "account_id": "acc_someone"})
check("a person never polls someone else's sign-in", r.json().get("connected") is False and r.json().get("error"))
r = lan_c.post("/plan-accounts/login-cancel", json={"provider": "grok-cli", "account_id": "acc_someone"})
check("nor stops it", "acc_someone" in main._PLAN_LOGIN)
main._PLAN_LOGIN.pop("acc_someone", None)
ra = json.loads((ROOT / "server" / "route_access.json").read_text(encoding="utf-8"))
check("the sign-in routes are open to members", all(ra.get(k) == "member" for k in (
    "POST /plan-accounts/login-start", "POST /plan-accounts/login-code", "GET /plan-accounts/login-poll",
    "POST /plan-accounts/login-cancel", "GET /me/ai-accounts")))
check("a member never reaches the owner's own account list", access.route_class("POST", "/settings") != "member")
ai_accounts.clear_hooks("fake")

# ---- 9. the real Javis Business pack ----
access.set_provider(None) if not hasattr(access, "clear_provider") else access.clear_provider()
BIZ = Path(os.environ.get("JAVIS_BUSINESS_DIR") or (ROOT.parent / "w-biz-license"))
if not (BIZ / "packs" / "javis.business").is_dir():
    BIZ = ROOT.parent / "javis-business"
PACK = BIZ / "packs" / "javis.business"
if not PACK.is_dir():
    print("skip the real pack: no Javis Business checkout next to this repo (set JAVIS_BUSINESS_DIR)")
else:
    spec = importlib.util.spec_from_file_location("_biz_license", BIZ / "tests" / "javis.business" / "_license.py")
    lic = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lic)
    key = lic.Key("test-core-ai")
    lic.trust(key)
    lic.seed(_STATE, key)
    import pack_install    # noqa: E402
    import plugins_host    # noqa: E402
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for f in sorted(PACK.rglob("*")):
            if f.is_file() and "__pycache__" not in f.parts:
                z.writestr(f.relative_to(PACK).as_posix(), f.read_bytes())
    s = pack_install.soi(buf.getvalue(), "javis-business.zip")
    r = pack_install.cai(s["staging_id"], s["sha256"], enable=True) if s.get("ok") else s
    check("the pack installs", bool(r.get("ok")), r)
    plugins_host.invalidate()
    ent = plugins_host._load_all(None, scope_vault=False)
    biz = next((getattr(lp.ctx, "business", None) for lp in ent["plugins"] if lp.slug == "javis.business"), None)
    check("the pack loads", biz is not None, ent.get("errors"))
    if biz is not None:
        ai = biz.ai
        check("the pack sees AI accounts as supported", ai.supported() is True
              and ai.kind_declared is True and ai.hooks_ready is True)
        check("the core runs AI accounts for staff with it", ai_accounts.ready() is True
              and ai_accounts.hooks_slug() == "javis.business")
        biz.set_settings("owner", {"sub_brain_parent": "Shop"})
        biz.create_person("owner", "mai", password="matkhau-mai-1", level="staff")
        accounts.set_password("mai", "matkhau-mai-1")
        m = model()
        key_d = "openrouter|acc_dddd"
        added = row("openrouter", "acc_dddd")["added_at"]
        check("staff are refused the owner's private account", access.ai_account_allowed(
            "mai", "use", provider="openrouter", account="acc_dddd", holder="owner", added_at=added) is False
              and not ai_accounts.allowed(m, "openrouter", "acc_dddd", "mai"))
        with ai_accounts.acting_as("mai"):
            refused_all = main._member_account_refusal(m, "openrouter")
        check("so a staff turn on that card is refused with a reason", bool(refused_all))
        ai.set_share("owner", key_d, mode="shared", people=["mai"])
        check("allowed once the owner shares it", access.ai_account_allowed(
            "mai", "use", provider="openrouter", account="acc_dddd", holder="owner", added_at=added) is True
              and ai_accounts.allowed(model(), "openrouter", "acc_dddd", "mai"))
        with ai_accounts.acting_as("mai"):
            mine = [a["id"] for a in model_routing.usable_accounts(model(), "openrouter", "openrouter_key")]
        check("staff then rotate over just that account", mine == ["acc_dddd"], mine)
        check("the owner still uses its own", ai_accounts.allowed(model(), "openrouter", "acc_dddd", "owner"))
        check("the plugin removes an account through the core", biz.ai.core.remove_ai_account(
            "openrouter", "acc_dddd") is True and row("openrouter", "acc_dddd") is None)
        put_keys("openrouter", [{"id": "acc_bbbb", "label": "", "enabled": True, "key": "sk-or-v1-bbbbbbbbbbbb"},
                                {"id": "acc_dddd", "label": "", "enabled": True, "key": "sk-or-v1-dddddddddddd"}])
        ai_accounts.flush_added()
        again = row("openrouter", "acc_dddd")["added_at"]
        check("signed in again under the reused id, it is private again", again > added and access.ai_account_allowed(
            "mai", "use", provider="openrouter", account="acc_dddd", holder="owner", added_at=again) is False)
        check("staff may not sign in their own without the right", access.ai_account_allowed(
            "mai", "add", provider="openai-oauth") is False)

if _fails:
    print(f"\n{len(_fails)} FAILED")
    sys.exit(1)
print("\nALL OK")
