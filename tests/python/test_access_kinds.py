"""The question kinds of Javis Business v4 and the kinds a permission provider declares (2026-12-20).

    python tests/run.py access_kinds      (no network)

Four question kinds were added to the permission protocol: "inbox" (customer chats of one channel account),
"background" (reminders and loops an account may create), "share" (a share link or an export) and "spend" (a daily
limit in USD). A provider written before them answers no to anything it does not know, so asking it would suddenly
block what worked; it is asked a new kind only when it declared that kind.

Contract:
1. With no provider (D12) only the owner gets anything: "" / "" / no / limit 0 for every account.
2. A provider that declared nothing gets none of the new questions: the core answers the fallback of each kind
   ("" / "" / no / no limit), whether the provider would have said yes or no. The older kinds are asked as before.
3. A provider that declared a kind is asked exactly that kind, with the same question fields as the older kinds
   (version, user_id, via, need "member", kind) plus the kind's own; levels are asked from the top down; only True
   allows. A kind it left out still gets the fallback.
4. NOBODY, an id that is not valid, and a closed (locked) account get nothing even from a provider that says yes.
   Inputs are checked before the owner: an empty channel account or an unknown `what` is nothing even for the owner.
5. Spend answers: True or infinity is no limit, a real number at or above 0 (Decimal, Fraction, numpy too) is the
   limit in USD (1 is one dollar), anything else, NaN, negative or an overflow is 0. A provider that raises gives the
   safe answer: "" / "" / no, and limit 0 for a declared spend. An error inside the
   core gives limit 0 only when spend was declared, else no limit.
6. spend_state: ok below 80% of the limit, warn from 80%, stop at the limit; no limit is always ok.
7. Declaring: `kinds` is a list of names (one string is one name; a name this core does not know is kept with one
   warning); installing again replaces the set; emptying the slot forgets it; the slot is one (fn, name, kinds)
   tuple; a plugin declares through ctx.register_permission_provider(fn, kinds=[...]) and its unload forgets it.
8. The plugin contract lists the new kinds, keys and levels, and taking one away is a broken promise. The question
   version is unchanged.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import contextlib
import io
import os
from decimal import Decimal
from fractions import Fraction
import tempfile
from pathlib import Path

_STATE = Path(tempfile.mkdtemp(prefix="javis-access-kinds-"))
os.environ["JAVIS_STATE_DIR"] = str(_STATE)

import access           # noqa: E402
import accounts         # noqa: E402
import config as c      # noqa: E402
import identity         # noqa: E402
import plugin_api       # noqa: E402
import plugins_host     # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:300]}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau-chu-1")))}
c.write_settings(cfg)
accounts.create("lan", "Lan")
accounts.create("minh", "Minh")

# The shared plugins are loaded once (none here), as in a running Javis, so a question does not reload them.
plugins_host.BUNDLED_DIR = _STATE / "bundled"
plugins_host.BUNDLED_DIR.mkdir(parents=True, exist_ok=True)
plugins_host._load_all(None, scope_vault=False)

OWNER = identity.owner("session")
LAN = identity.user("lan", "session")
ASKED = []


def answers(who):
    return (access.inbox_level(who, "acc1"), access.background_level(who), access.share_allowed(who, "link"),
            access.share_allowed(who, "export"), access.spend_limit(who))


NOTHING = ("", "", False, False, 0.0)
FALLBACK = ("", "", False, False, None)
EVERYTHING = ("reply", "loop", True, True, None)

check("the question version is unchanged", access.QUESTION_VERSION == 1)
ALL_KINDS = ["inbox", "background", "share", "spend"]   # by name, never access.DECLARED_KINDS itself
# 2026-12-22: "agent" and "channel_account" joined them (test_account_agents.py), and "ai_account" has its own tests
# (tests/python/test_ai_accounts.py). 2026-12-30: "brain_admin" (tests/python/test_brain_admin.py).
# 2026-12-31: "member_task" (tests/python/test_member_tasks.py), "team" (tests/python/test_team_page_people.py) and
# "view_as" (tests/python/test_account_view.py).
check("the declared kinds are the four new ones, then agent, channel_account, ai_account, brain_admin, member_task, team, view_as",
      access.DECLARED_KINDS == ("inbox", "background", "share", "spend", "agent", "channel_account", "ai_account",
                                "brain_admin", "member_task", "team", "view_as")
      and set(access.FALLBACKS) == set(access.DECLARED_KINDS))

# 1. No provider
access.clear_provider()
check("no provider: the owner gets everything", answers(OWNER) == EVERYTHING and answers("owner") == EVERYTHING)
check("no provider: an account gets nothing (D12)", answers("lan") == NOTHING, answers("lan"))
check("no provider: the account's spend stops", access.spend_state("lan", 0) == access.SPEND_STOP)
check("no provider: no declared kinds", access.provider_kinds() == frozenset())


# 2. A provider that declared nothing
def recorder(answer):
    def ask(q):
        ASKED.append(dict(q))
        return answer(q) if callable(answer) else answer
    return ask


for label, answer in (("says yes to everything", True), ("says no to everything", False)):
    access.clear_provider()
    ASKED.clear()
    access.set_provider(recorder(answer), "old-pack")
    check(f"an old provider that {label}: the new kinds get their fallbacks", answers(LAN) == FALLBACK, answers(LAN))
    check(f"an old provider that {label}: it is never asked a new kind",
          not [q for q in ASKED if q.get("kind") in access.DECLARED_KINDS], ASKED)
    check(f"an old provider that {label}: its spend is no limit, so chats are never stopped",
          access.spend_state(LAN, 1000.0) == access.SPEND_OK)
    ASKED.clear()
    level = access.connection_level("lan", "c-shop")
    channel = access.channel_allowed("lan", "telegram")
    model = access.model_allowed("lan", "openai-api", "")
    engine = access.engine_allowed("lan", "grok-cli")
    kinds_asked = {q.get("kind") for q in ASKED}
    check(f"an old provider that {label}: the older kinds are still asked",
          {"connection", "channel", "model", "engine"} <= kinds_asked, kinds_asked)
    check(f"an old provider that {label}: the older kinds keep its answer",
          (level, channel, model, engine) == (("full", True, True, True) if answer else ("", False, False, False)))
    check(f"an old provider that {label}: the owner still gets everything", answers(OWNER) == EVERYTHING)

# Declaring a kind does not change the older kinds either.
access.clear_provider()
ASKED.clear()
access.set_provider(recorder(True), "new-pack", kinds=["spend"])
check("a provider that declared a new kind is still asked the older kinds",
      access.channel_allowed("lan", "zalo") is True and [q["kind"] for q in ASKED] == ["channel"])

# 3. A provider that declared the kinds
GRANTS = {
    ("lan", "inbox", "acc1", "reply"): True,
    ("lan", "inbox", "acc2", "view"): True,
    ("lan", "background", "reminder"): True,
    ("lan", "share", "link"): True,
}
LIMITS = {"lan": 5, "minh": None}


def provider(q):
    ASKED.append(dict(q))
    kind, uid = q.get("kind"), q.get("user_id")
    if kind == "inbox":
        return GRANTS.get((uid, "inbox", q.get("channel_account"), q.get("level")), False)
    if kind == "background":
        return GRANTS.get((uid, "background", q.get("level")), False)
    if kind == "share":
        return GRANTS.get((uid, "share", q.get("what")), False)
    if kind == "spend":
        return LIMITS.get(uid)
    return False


access.clear_provider()
access.set_provider(provider, "team", kinds=["inbox", "background", "share", "spend"])
check("the declared set is exposed", access.provider_kinds() == frozenset({"inbox", "background", "share", "spend"}))
ASKED.clear()
check("inbox: reply on the account granted reply", access.inbox_level("lan", "acc1") == "reply")
check("inbox: levels are asked from the top down, the question is complete",
      ASKED == [{"version": 1, "user_id": "lan", "via": "", "need": "member", "kind": "inbox",
                 "channel_account": "acc1", "level": "reply"}], ASKED)
ASKED.clear()
check("inbox: view on the account granted view", access.inbox_level(LAN, "acc2") == "view")
check("inbox: a principal keeps its via, and view is asked after reply",
      [q["level"] for q in ASKED] == ["reply", "view"] and all(q["via"] == "session" for q in ASKED), ASKED)
check("inbox: nothing on an account not granted", access.inbox_level("lan", "acc3") == "")
check("inbox: nothing for an empty channel account", access.inbox_level("lan", "") == "")
ASKED.clear()
check("background: reminder when only reminders are granted", access.background_level("lan") == "reminder")
check("background: the question is complete",
      ASKED[0] == {"version": 1, "user_id": "lan", "via": "", "need": "member", "kind": "background",
                   "level": "loop"} and [q["level"] for q in ASKED] == ["loop", "reminder"], ASKED)
ASKED.clear()
check("share: the link granted, the export not",
      access.share_allowed("lan", "link") is True and access.share_allowed("lan", "export") is False)
check("share: one kind with `what`",
      ASKED[0] == {"version": 1, "user_id": "lan", "via": "", "need": "member", "kind": "share", "what": "link"},
      ASKED)
ASKED.clear()
check("share: an unknown `what` is no and asks nothing",
      access.share_allowed("lan", "print") is False and access.share_allowed("lan", "") is False and not ASKED)
check("share: the owner may share a link or an export",
      access.share_allowed("owner", "link") and access.share_allowed(OWNER, "export"))
check("share: an unknown `what` is no even for the owner",
      access.share_allowed("owner", "print") is False and access.share_allowed(OWNER, "") is False
      and access.share_allowed(OWNER, None) is False)
check("inbox: an empty channel account is nothing even for the owner",
      access.inbox_level("owner", "") == "" and access.inbox_level(OWNER, None) == ""
      and access.inbox_level(OWNER, "telegram:123456") == "reply")
ASKED.clear()
check("spend: the provider's number is the limit", access.spend_limit("lan") == 5.0)
check("spend: the question is complete",
      ASKED == [{"version": 1, "user_id": "lan", "via": "", "need": "member", "kind": "spend"}], ASKED)
check("spend: a provider that returns nothing means nothing may be spent", access.spend_limit("minh") == 0.0)
check("spend: minh gets nothing else either", answers("minh") == NOTHING, answers("minh"))
ASKED.clear()
access.inbox_level("lan", "acc1", kind="route", user_id="owner", level="loop", need="admin", note="from-test")
check("extra details reach the provider but never override the question's own keys",
      ASKED and all(q["kind"] == "inbox" and q["user_id"] == "lan" and q["need"] == "member"
                    and q["note"] == "from-test" for q in ASKED) and ASKED[0]["level"] == "reply", ASKED)
check("a provider answering something truthy but not True allows nothing",
      (access.clear_provider() or True) and (access.set_provider(lambda q: "yes", "team", kinds=ALL_KINDS)
                                             or True)
      and answers("lan") == NOTHING, answers("lan"))

# Partly declared
access.clear_provider()
ASKED.clear()
access.set_provider(recorder(True), "team", kinds=["inbox"])
check("partly declared: the declared kind is asked, the rest get their fallbacks",
      answers("lan") == ("reply", "", False, False, None), answers("lan"))
check("partly declared: only the declared kind was asked",
      {q["kind"] for q in ASKED} == {"inbox"}, ASKED)

# spend_state against a provider's limit
access.clear_provider()
access.set_provider(provider, "team", kinds=["spend"])
check("spend_state: below 80% is ok", access.spend_state("lan", 1.0) == access.SPEND_OK)
check("spend_state: from 80% it warns", access.spend_state("lan", 4.0) == access.SPEND_WARN)
check("spend_state: at the limit it stops", access.spend_state("lan", 5.0) == access.SPEND_STOP)
check("spend_state: the owner is always ok", access.spend_state("owner", 10 ** 6) == access.SPEND_OK)

# 4. NOBODY, invalid ids, a closed account
access.clear_provider()
access.set_provider(recorder(True), "team", kinds=ALL_KINDS)
for label, who in (("NOBODY", identity.NOBODY), ("an empty id", ""), ("an invalid id", "Bad Id!"),
                   ("None", None), ("an unknown account", "nobody-here")):
    ASKED.clear()
    check(f"{label} gets nothing and the provider is not asked", answers(who) == NOTHING and not ASKED,
          (answers(who), ASKED))
check("an open account gets what the provider says", answers("lan") == EVERYTHING, answers("lan"))
accounts.set_status("lan", accounts.LOCKED)
ASKED.clear()
check("a locked account gets nothing, even from a provider that says yes", answers("lan") == NOTHING and not ASKED,
      answers("lan"))
access.clear_provider()
access.set_provider(recorder(True), "old-pack")
check("a locked account gets nothing from an old provider either (no fallback for a closed account)",
      answers("lan") == NOTHING, answers("lan"))
accounts.set_status("lan", accounts.ACTIVE)
check("unlocked, the fallbacks are back", answers("lan") == FALLBACK, answers("lan"))


# 5. A provider that raises, and an error inside the core
def broken(q):
    raise RuntimeError("provider down")


access.clear_provider()
access.set_provider(broken, "team", kinds=ALL_KINDS)
check("a declared provider that raises gives the safe answers (spend: 0)", answers("lan") == NOTHING, answers("lan"))
check("and its spend stops", access.spend_state("lan", 0) == access.SPEND_STOP)
access.clear_provider()
access.set_provider(broken, "team")
check("an undeclared provider that raises is never asked: the fallbacks", answers("lan") == FALLBACK, answers("lan"))
_usable = accounts.usable


def _broken_usable(uid):
    raise OSError("store unreadable")


accounts.usable = _broken_usable
try:
    access.clear_provider()
    access.set_provider(recorder(True), "team")
    check("a core error, spend not declared: no limit, so chats are not stopped", access.spend_limit("lan") is None)
    check("a core error: the other kinds answer no", answers("lan")[:4] == ("", "", False, False))
    access.clear_provider()
    access.set_provider(recorder(True), "team", kinds=["spend"])
    check("a core error, spend declared: limit 0", access.spend_limit("lan") == 0.0)
finally:
    accounts.usable = _usable

# The provider's spend answer
for value, want in ((True, None), (5, 5.0), (2.5, 2.5), (0, 0.0), (-1, 0.0), (float("nan"), 0.0),
                    (float("inf"), None), ("5", 0.0), (None, 0.0), (False, 0.0), (10 ** 400, 0.0), ([], 0.0),
                    (1, 1.0), (b"5", 0.0), (Decimal("2.5"), 2.5), (Decimal("-1"), 0.0), (Decimal("NaN"), 0.0),
                    (Decimal("sNaN"), 0.0), (Decimal("Infinity"), None), (Decimal("1e400"), 0.0),
                    (Fraction(3, 4), 0.75), (Fraction(-1, 2), 0.0), (Fraction(10 ** 400, 1), 0.0),
                    (complex(1, 0), 0.0)):
    got = access._spend_answer(value)
    check(f"a spend answer of {value!r:.24} is {want!r}", got == want, got)
check("1 means one dollar, True means no limit", access._spend_answer(1) == 1.0 and access._spend_answer(True) is None)
try:
    import numpy
    check("numpy numbers are read as numbers",
          access._spend_answer(numpy.int64(3)) == 3.0 and access._spend_answer(numpy.float32(1.5)) == 1.5
          and access._spend_answer(numpy.float64("nan")) == 0.0)
except ImportError:
    print("skip numpy is not installed here")

# 6. spend_verdict
for limit, spent, want in ((None, 10 ** 9, "ok"), (10, 0, "ok"), (10, 7.99, "ok"), (10, 8, "warn"), (10, 9.99, "warn"),
                           (10, 10, "stop"), (10, 11, "stop"), (0, 0, "stop"), (0.0, 0.0, "stop"),
                           (10, "x", "stop"), (10, None, "stop"), (10, float("nan"), "stop"), (10, -5, "ok"),
                           (float("nan"), 1, "stop")):
    check(f"spend_verdict(limit {limit!r}, spent {spent!r}) is {want}", access.spend_verdict(limit, spent) == want,
          access.spend_verdict(limit, spent))
check("the warn threshold is 80%", access.SPEND_WARN_RATIO == 0.8)

# 7. Declaring
access.clear_provider()
access.set_provider(recorder(True), "team", kinds=["inbox", " spend "])
check("declared names are kept trimmed", access.provider_kinds() == frozenset({"inbox", "spend"}))
for bad in (b"spend", [""], ["inbox", 3], [None], [" "]):
    try:
        access.set_provider(recorder(True), "team", kinds=bad)
        check(f"kinds={bad!r} is refused", False)
    except TypeError:
        check(f"kinds={bad!r} is refused and the slot keeps what it had",
              access.provider_name() == "team" and access.provider_kinds() == frozenset({"inbox", "spend"}))
try:
    access.set_provider(recorder(True), "other", kinds=["share"])
    check("another provider cannot take the slot by declaring kinds", False)
except ValueError:
    check("another provider cannot take the slot, nor change its declared kinds",
          access.provider_name() == "team" and access.provider_kinds() == frozenset({"inbox", "spend"}))
access.set_provider(recorder(True), "team")
check("installing again replaces the declared set", access.provider_kinds() == frozenset())
access.set_provider(recorder(True), "team", kinds="spend")
check("a single string declares that one kind, not its letters", access.provider_kinds() == frozenset({"spend"}))
_err = io.StringIO()
with contextlib.redirect_stderr(_err):
    access.set_provider(recorder(True), "team", kinds=["inbox", "inbxo", "future-kind"])
check("a name this core does not know is kept, with one warning naming it",
      access.provider_kinds() == frozenset({"inbox", "inbxo", "future-kind"})
      and _err.getvalue().count("[access]") == 1 and "inbxo" in _err.getvalue()
      and "future-kind" in _err.getvalue(), _err.getvalue())
_err = io.StringIO()
with contextlib.redirect_stderr(_err):
    access.set_provider(recorder(True), "team", kinds=["inbox", "spend"])
check("known names warn about nothing", "[access]" not in _err.getvalue(), _err.getvalue())
check("the slot is one tuple: fn, name and kinds of the same install",
      isinstance(access._slot, tuple) and len(access._slot) == 3 and access._slot[1] == "team"
      and access._slot[2] == frozenset({"inbox", "spend"}) and access._current_slot() is access._slot)
access.clear_provider()
check("an emptied slot is the empty tuple", access._slot == (None, "", frozenset()))
access.set_provider(recorder(True), "team", kinds=("share",))
check("any iterable of names declares", access.provider_kinds() == frozenset({"share"}))
access.clear_provider()
check("emptying the slot forgets the declared kinds", access.provider_kinds() == frozenset())

ctx = plugins_host.PluginContext("team", "pack", _STATE, None)
ctx.register_permission_provider(recorder(True), kinds=["background"])
check("a plugin declares through ctx.register_permission_provider",
      access.provider_name() == "team" and access.provider_kinds() == frozenset({"background"})
      and access.background_level("lan") == "loop" and access.inbox_level("lan", "acc1") == "")
ctx.register_permission_provider(recorder(True))
check("the old one-argument call still works and declares nothing",
      access.provider_name() == "team" and access.provider_kinds() == frozenset())
ctx.register_permission_provider(recorder(True), ["spend"])
check("kinds may be passed by position", access.provider_kinds() == frozenset({"spend"}))
for fn in reversed(ctx._on_unload):
    fn()
check("turning the plugin off forgets the declared kinds", access.provider_name() == ""
      and access.provider_kinds() == frozenset())

# 8. The plugin contract
now = plugin_api.contract()
a = now["access"]
check("the contract lists the declared kinds", a.get("declared_kinds") == list(access.DECLARED_KINDS))
check("the contract lists the new question keys",
      a.get("inbox_question_keys") == ["channel_account", "kind", "level"]
      and a.get("background_question_keys") == ["kind", "level"]
      and a.get("share_question_keys") == ["kind", "what"] and a.get("spend_question_keys") == ["kind"], a)
check("the contract lists the new levels",
      a.get("inbox_levels") == ["view", "reply"] and a.get("background_levels") == ["reminder", "loop"]
      and a.get("share_whats") == ["link", "export"])
check("register_permission_provider takes an optional kinds after the provider",
      now["context_methods"]["register_permission_provider"] == ["provider", "kinds="])
check("the question version in the contract is unchanged", a["question_version"] == 1)
for key, keep in (("declared_kinds", ["inbox", "background", "share"]), ("inbox_levels", ["view"]),
                  ("inbox_question_keys", ["kind", "level"]), ("background_levels", ["reminder"]),
                  ("share_whats", ["link"]), ("spend_question_keys", [])):
    later = {**now, "access": {**a, key: keep}}
    check(f"taking something out of {key} is a broken promise", plugin_api.broken_promises(now, later) != [])
check("the current contract keeps every promise of itself", plugin_api.broken_promises(now, now) == [])

if _fails:
    raise SystemExit(f"{len(_fails)} FAILED: " + "; ".join(_fails[:6]))
print("ALL OK")
