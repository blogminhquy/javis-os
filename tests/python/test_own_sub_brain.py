"""An account's own Sub Brain (D11 core, 2026-12-18): server/own_sub_brain.py and what it changes in access.py,
sub_brain.readable_parent, accounts removal, the member's default brain, /me/brains and the owner routes.

    python tests/run.py own_sub_brain

Contract:
1. `create` makes a Sub Brain of a main brain for one account, named after the account, unique, idempotent; ownership
   is one `account` key ({id, since}) in the Sub Brain's own Javis/brain.json.
2. The account opens and writes its own Sub Brain with no brain grant, but only while a permission provider is
   installed (D12); it reads the main brain read-only through it. A lock closes it and keeps it.
2b. Privacy (2026-12-20): it is private to its account and the owner. Another account never opens, reads or writes it,
   even when the provider says yes to everything, through access, the brain picker, the chat's brain check or the hub;
   a key that no longer holds still keeps it private; a released one is an ordinary brain the provider may grant. The
   provider's brain questions say whether a brain is a main brain or a Sub Brain and whose own Sub Brain it is.
3. Removal closes it (2026-12-20): the folder stays, private to the owner, under a released marker; no account opens
   it, a later account with the same id never owns it, even when the old key comes back (a backup); only the owner
   hands it out (the owner release route lists it), and then the provider may grant it.
4. A member with an own Sub Brain lands in it: new chats, /me/brains first and marked `own`.
5. Through the hub the account writes notes in it, never skills, plugins or instruction files, and never the main brain.
6. The owner routes make, list and release; an account is refused them.
7. One lock per Javis/brain.json keeps the name, parent and account keys when written at once; find() answers are kept
   briefly and still see a create, a release or a brain.json changed by hand at once.
8. Fail closed (2026-12-20): a corrupt Javis/brain.json, a malformed account key, or a key lost while the record
   outside the brain is there keeps every account but the owner out; the record covers only that very folder; a link
   with an odd name is still checked; a former private Sub Brain left as a main brain is never read through, nor gets a
   new own Sub Brain of another account; a job another account queued on someone's own Sub Brain does not start, and its
   board card says why; deleting a brain, here or by a tombstone, drops its record.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-own-sub-"))
_STATE, _BRAINS = _TMP / "state", _TMP / "brains"
MAIN, SHOP = _BRAINS / "Main", _BRAINS / "Shop"
for d in (_STATE, MAIN / "notes", MAIN / "memory" / "conversations", SHOP / "notes", _BRAINS / "Brain Default"):
    d.mkdir(parents=True)
(MAIN / "notes" / "plan.md").write_text("MAIN-NOTE payroll\n", encoding="utf-8")
(MAIN / "memory" / "conversations" / "2026-12-18.md").write_text("MAIN-PRIVATE chat\n", encoding="utf-8")
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["BRAINS_DIR"] = str(_BRAINS)

import access               # noqa: E402
import accounts             # noqa: E402
import brain_label          # noqa: E402
import config as c          # noqa: E402
import identity             # noqa: E402
import main                 # noqa: E402
import mcp_hub              # noqa: E402
import own_sub_brain        # noqa: E402
import sub_brain            # noqa: E402
import turn_context         # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:300]}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


OWNER_PW, LAN_PW = "matkhau-chu-1", "matkhau-lan-1"
cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password(OWNER_PW)))}
cfg["mcp"] = {**(cfg.get("mcp") or {}), "lazy_tools": False}
c.write_settings(cfg)
accounts.create("lan", "Lan", LAN_PW)
accounts.create("minh", "Minh", "matkhau-minh-1")
access.clear_provider()
access.set_loader(None)

# ---- 1. create ----
try:
    own_sub_brain.create("nobody", "Main")
    check("1. an unknown account gets no Sub Brain", False)
except own_sub_brain.OwnSubBrainError as e:
    check("1. an unknown account gets no Sub Brain", e.code == "unknown_account", e.code)
for bad, code in (("Nope", "missing"), ("../Main", "invalid"), ("", "invalid")):
    try:
        own_sub_brain.create("lan", bad)
        check(f"1. main brain {bad!r} is refused", False)
    except own_sub_brain.OwnSubBrainError as e:
        check(f"1. main brain {bad!r} is refused ({code})", e.code == code, e.code)
(_BRAINS / "Lan").mkdir()          # a folder already named after the account: the Sub Brain takes the next name
made = own_sub_brain.create("lan", "Main")
LANB = Path(made["path"])
check("1. a Sub Brain is made, named after the account, unique", made["created"] and made["folder"] == "Lan 2"
      and LANB.parent == _BRAINS, made)
check("1. it is a Sub Brain of the main brain", sub_brain.parent_root(LANB) == MAIN and made["parent"] == "Main")
stored = json.loads((LANB / brain_label.FILE).read_text(encoding="utf-8"))
check("1. ownership is the account key in its own brain.json, tied to the account record",
      stored.get("account") == {"id": "lan", "since": accounts.get("lan")["created"]} and stored.get("parent") == "Main",
      stored)
check("1. it was seeded like any new brain", (LANB / "memory" / "MEMORY.md").is_file())
again = own_sub_brain.create("lan", "Main")
check("1. asking again hands back the same one", not again["created"] and again["path"] == made["path"], again)
check("1. find lists it", [x["folder"] for x in own_sub_brain.find("lan")] == ["Lan 2"])
check("1. nobody else owns it", own_sub_brain.owner_of(LANB) == "lan" and own_sub_brain.find("minh") == [])
try:
    own_sub_brain.create("lan", "Lan 2")
    check("1. a Sub Brain cannot be a main brain", False)
except own_sub_brain.OwnSubBrainError as e:
    check("1. a Sub Brain cannot be a main brain", e.code == "nested", e.code)
MINHB = Path(own_sub_brain.create("minh", "Main")["path"])
check("1. a second account gets its own", MINHB.name == "Minh" and own_sub_brain.owner_of(MINHB) == "minh")
plain = _BRAINS / "Plain"
plain.mkdir()
(plain / "Javis").mkdir()
(plain / brain_label.FILE).write_text(json.dumps({"account": {"id": "lan", "since": accounts.get("lan")["created"]}}),
                                      encoding="utf-8")
check("1. the key on a main brain owns nothing", own_sub_brain.owner_of(plain) == "")
check("1. the owner's id is never an owner", own_sub_brain.declared(LANB)[0] == "lan"
      and own_sub_brain.find("owner") == [])

# ---- 2. access ----
# D12: with no permission provider installed no account is open, so even its own Sub Brain stays shut.
check("2. no provider: the account is not open", not access.account_open("lan"))
check("2. no provider: it does not open its own Sub Brain", not access.brain_allowed("lan", "Lan 2"))
check("2. no provider: nor writes it", not access.brain_writable("lan", "Lan 2"))
check("2. no provider: nor reads the main brain through it", sub_brain.readable_parent(LANB, "lan") is None)
check("2. no provider: nor is it listed as its own", not own_sub_brain.is_own("lan", "Lan 2")
      and not own_sub_brain.is_own_root("lan", LANB))
GRANT = {"brain": set(), "brain_write": set()}
ALL_YES = [False]       # a provider that says yes to every question (2b)
ASKED = []              # every brain question the provider got


def provider(q):
    """Routes and the socket only: never a brain grant unless a check adds one (or ALL_YES is on)."""
    kind = q.get("kind")
    if kind in GRANT:
        ASKED.append(dict(q))
    if ALL_YES[0]:
        return True
    if kind in GRANT:
        return (q.get("user_id"), q.get("brain")) in GRANT[kind]
    return kind in ("route", "socket")


access.set_provider(provider, "test-own-sub")
check("2. a provider with no brain grant: the account opens its own Sub Brain", access.brain_allowed("lan", "Lan 2"))
check("2. ... and writes it", access.brain_writable("lan", "Lan 2"))
check("2. ... never another account's", not access.brain_allowed("lan", "Minh")
      and not access.brain_writable("lan", "Minh"))
check("2. ... never the main brain itself", not access.brain_allowed("lan", "Main"))
check("2. ... never a folder that only looks like its own", not access.brain_allowed("lan", "Lan")
      and not access.brain_allowed("lan", "Plain"))
check("2. the main brain is read through the Sub Brain view", sub_brain.readable_parent(LANB, "lan") == MAIN)
check("2. ... not by another account", sub_brain.readable_parent(LANB, "minh") is None)
check("2. the owner reads it as before", sub_brain.readable_parent(LANB, "") == MAIN)
GRANT["brain"].add(("minh", "Lan 2"))
GRANT["brain_write"].add(("minh", "Lan 2"))
ASKED.clear()
check("2b. another account given it as a normal brain grant does not open it", not access.brain_allowed("minh", "Lan 2"))
check("2b. ... nor writes it, whatever the provider says", not access.brain_writable("minh", "Lan 2"))
check("2b. ... nor reads the main brain through it", sub_brain.readable_parent(LANB, "minh") is None)
check("2b. ... and the provider is not even asked about it", all(q.get("brain") != "Lan 2" for q in ASKED), ASKED)
GRANT["brain"].clear()
GRANT["brain_write"].clear()
ALL_YES[0] = True
try:
    check("2b. a provider saying yes to everything: another account still does not open it",
          not access.brain_allowed("minh", "Lan 2") and not access.brain_allowed("lan", "Minh"))
    check("2b. ... nor writes it", not access.brain_writable("minh", "Lan 2") and not access.brain_writable("lan", "Minh"))
    check("2b. ... nor gets it in its brain picker", all(b["name"] != "Lan 2" for b in main._member_brains_sync("minh")
                                                         ["brains"]))
    check("2b. ... nor past the chat's brain check", main._member_brain("minh", str(LANB))[1] != "")
    check("2b. ... nor lands in it by default", main._member_default_brain("minh") != str(LANB))
    check("2b. the account itself still opens and writes it", access.brain_allowed("lan", "Lan 2")
          and access.brain_writable("lan", "Lan 2") and main._member_brain("lan", str(LANB))[1] == "")
    check("2b. the owner opens and writes it", access.brain_allowed(identity.OWNER_ID, "Lan 2")
          and access.brain_writable(identity.OWNER_ID, "Lan 2"))
    check("2b. a key on a main brain owns nothing but still keeps other accounts out (in doubt, private)",
          not access.brain_allowed("minh", "Plain") and not access.brain_writable("minh", "Plain")
          and not access.brain_allowed("lan", "Plain"))
    check("2b. a brain with no key is the provider's to grant", access.brain_allowed("minh", "Shop")
          and access.brain_writable("minh", "Shop"))
    ASKED.clear()
    access.brain_allowed("minh", "Main")
    access.brain_writable("minh", "Shop")
    by = {(q["kind"], q["brain"]): q for q in ASKED}
    q_main, q_write = by.get(("brain", "Main")) or {}, by.get(("brain_write", "Shop")) or {}
    check("2b. the brain question says it is a main brain, nobody's own", q_main.get("brain_kind") == "main"
          and q_main.get("sub_brain_of") == "" and q_main.get("version") == access.QUESTION_VERSION, q_main)
    check("2b. ... and so does the write question", q_write.get("brain_kind") == "main"
          and q_write.get("sub_brain_of") == "", q_write)
    check("2b. describe tells an own Sub Brain and whose", own_sub_brain.describe("Lan 2")
          == {"brain_kind": "sub", "sub_brain_of": "lan"} and own_sub_brain.describe("Main")
          == {"brain_kind": "main", "sub_brain_of": ""} and own_sub_brain.describe("Plain")
          == {"brain_kind": "main", "sub_brain_of": "lan"}, own_sub_brain.describe("Lan 2"))
    ordinary = _BRAINS / "Ordinary"
    (ordinary / "Javis").mkdir(parents=True)
    sub_brain.write_parent(ordinary, "Main")
    ASKED.clear()
    check("2b. an ordinary Sub Brain of the owner is the provider's to grant", access.brain_allowed("minh", "Ordinary"))
    q_sub = next((q for q in ASKED if q.get("brain") == "Ordinary"), {})
    check("2b. ... and its question says it is a Sub Brain of nobody", q_sub.get("brain_kind") == "sub"
          and q_sub.get("sub_brain_of") == "", q_sub)
finally:
    ALL_YES[0] = False
accounts.set_status("lan", accounts.LOCKED)
check("2. a locked account opens nothing", not access.brain_allowed("lan", "Lan 2")
      and not access.brain_writable("lan", "Lan 2") and sub_brain.readable_parent(LANB, "lan") is None)
check("2. ... and its Sub Brain stays, still its own", LANB.is_dir() and own_sub_brain.owner_of(LANB) == "lan")
accounts.set_status("lan", accounts.ACTIVE)
check("2. reopened, it opens again", access.brain_allowed("lan", "Lan 2"))

# ---- 4. the member's default brain ----
check("4. a new chat of the account opens in its own Sub Brain", main._member_default_brain("lan") == str(LANB))
listed = main._member_brains_sync("lan")["brains"]
check("4. /me/brains lists it first, marked own and writable",
      listed and listed[0]["name"] == "Lan 2" and listed[0]["own"] and listed[0]["writable"], listed)
check("4. ... and lists no other account's", all(b["name"] != "Minh" for b in listed), [b["name"] for b in listed])
check("4. an account with none lands where it did", main._member_default_brain("nobody") == "brain")

# ---- 5. through the hub ----


def run_sync(make):
    return asyncio.run(make())


def as_turn(user, fn, brain, name):
    p = identity.user(user, "session")
    turn = identity.stamp_turn(turn_context.make("dashboard", session_id="t", chat_id="t"), p, str(brain))
    turn["brain_name"] = name
    tok = turn_context.bind(turn)
    try:
        return fn()
    finally:
        turn_context.reset(tok)


def tools(user, brain, name):
    return as_turn(user, lambda: run_sync(lambda: mcp_hub.discover_all("full", vault_root=str(brain), for_bot=True)),
                   brain, name)[1]


def call(user, brain, name, tool, args):
    route = tools(user, brain, name)
    if tool not in route:
        return f"(no tool {tool})"
    try:
        return str(as_turn(user, lambda: run_sync(lambda: route[tool]["call"](args)), brain, name))
    except Exception as e:  # noqa: BLE001
        return f"RAISED {e}"


got = call("lan", LANB, "Lan 2", "javis_write_file", {"path": "notes/mine.md", "content": "LAN-OWN\n"})
check("5. the account writes a note in its own Sub Brain", (LANB / "notes" / "mine.md").is_file(), got)
check("5. ... and reads it back", "LAN-OWN" in call("lan", LANB, "Lan 2", "javis_read_file", {"path": "notes/mine.md"}))
for rel in ("skills/x/SKILL.md", "plugins/x/plugin.py", "CLAUDE.md", "memory/facts/x.md", "Javis/brain.json",
            "agents/x.md", "notes/AGENTS.md"):
    before = (LANB / rel).read_text(encoding="utf-8") if (LANB / rel).is_file() else None
    call("lan", LANB, "Lan 2", "javis_write_file", {"path": rel, "content": "x\n"})
    after = (LANB / rel).read_text(encoding="utf-8") if (LANB / rel).is_file() else None
    check(f"5. ... but never {rel}", before == after, after)
check("5. its ownership key is untouched", own_sub_brain.owner_of(LANB) == "lan")
built = tools("lan", LANB, "Lan 2")              # a tool list built while the provider is there
access.clear_provider("test-own-sub")
try:
    got = str(as_turn("lan", lambda: run_sync(lambda: built["javis_write_file"]["call"](
        {"path": "notes/after.md", "content": "x\n"})), LANB, "Lan 2"))
finally:
    access.set_provider(provider, "test-own-sub")
check("5. the provider removed mid-turn: the next write is refused (D12)", not (LANB / "notes" / "after.md").exists(),
      got[:160])
got = call("lan", LANB, "Lan 2", "javis_read_file", {"path": str(MAIN / "notes" / "plan.md")})
check("5. it reads the main brain through its Sub Brain", "MAIN-NOTE" in got, got[:160])
got = call("lan", LANB, "Lan 2", "javis_read_file", {"path": str(MAIN / "memory" / "conversations" / "2026-12-18.md")})
check("5. ... never the owner's private folders of it", "MAIN-PRIVATE" not in got, got[:160])
call("lan", LANB, "Lan 2", "javis_write_file", {"path": str(MAIN / "notes" / "lan.md"), "content": "x\n"})
check("5. ... and never writes the main brain", not (MAIN / "notes" / "lan.md").exists())
(MINHB / "notes").mkdir(exist_ok=True)
(MINHB / "notes" / "minh.md").write_text("MINH-OWN\n", encoding="utf-8")
for p in (str(MINHB / "notes" / "minh.md"), "../Minh/notes/minh.md"):
    got = call("lan", LANB, "Lan 2", "javis_read_file", {"path": p})
    check(f"5. it never reaches a sibling Sub Brain ({p})", "MINH-OWN" not in got, got[:160])
got = call("lan", LANB, "Lan 2", "javis_search_files", {"pattern": "MINH-OWN", "path": str(MINHB)})
check("5. ... nor finds it by search", "minh.md" not in got, got[:160])
got = call("lan", MINHB, "Minh", "javis_read_file", {"path": "notes/minh.md"})
check("5. a turn of one account stamped in another's Sub Brain reads nothing", "MINH-OWN" not in got, got[:160])
call("lan", MINHB, "Minh", "javis_write_file", {"path": "notes/lan.md", "content": "x\n"})
check("5. ... and writes nothing", not (MINHB / "notes" / "lan.md").exists())
ALL_YES[0] = True
try:
    got = call("lan", MINHB, "Minh", "javis_read_file", {"path": "notes/minh.md"})
    check("5. 2b: with a provider saying yes to everything, still reads nothing of another's Sub Brain",
          "MINH-OWN" not in got, got[:160])
    got = call("lan", MINHB, "Minh", "javis_search_files", {"pattern": "MINH-OWN"})
    check("5. 2b: ... nor finds it by search", "minh.md" not in got, got[:160])
    call("lan", MINHB, "Minh", "javis_write_file", {"path": "notes/lan2.md", "content": "x\n"})
    check("5. 2b: ... nor writes it", not (MINHB / "notes" / "lan2.md").exists())
    got = call("minh", MINHB, "Minh", "javis_read_file", {"path": "notes/minh.md"})
    check("5. 2b: its own account still reads it", "MINH-OWN" in got, got[:160])
finally:
    ALL_YES[0] = False

# ---- 6. the owner routes ----
LOCAL = {"host": "localhost"}
owner_web, staff = TestClient(main.app), TestClient(main.app)
check("6. the owner signs in", owner_web.post("/auth/login", data={"username": "admin", "password": OWNER_PW},
                                              headers=LOCAL).status_code == 200)
check("6. the account signs in", staff.post("/auth/login", data={"username": "lan", "password": LAN_PW},
                                            headers=LOCAL).status_code == 200)
table = json.loads((Path(SERVER) / "route_access.json").read_text(encoding="utf-8"))
for key in ("POST /accounts/{user_id}/sub-brain", "GET /accounts/{user_id}/sub-brains",
            "POST /accounts/{user_id}/sub-brain/release"):
    check(f"6. {key} is an owner route", table.get(key) == "owner")
for method, path in (("POST", "/accounts/lan/sub-brain"), ("GET", "/accounts/lan/sub-brains"),
                     ("POST", "/accounts/minh/sub-brain/release")):
    r = staff.request(method, path, headers=LOCAL, data={"parent": "Shop", "brain": "Minh"} if method == "POST" else None)
    check(f"6. the account is refused {method} {path}", r.status_code in (401, 403), r.status_code)
check("6. ... and nothing changed", own_sub_brain.owner_of(MINHB) == "minh" and len(own_sub_brain.find("lan")) == 1)
r = owner_web.post("/accounts/lan/sub-brain", data={"parent": "Shop", "name": "Lan shop"}, headers=LOCAL)
check("6. the owner makes one under another main brain", r.status_code == 200 and r.json().get("folder") == "Lan shop"
      and r.json().get("parent") == "Shop", r.text[:200])
r = owner_web.get("/accounts/lan/sub-brains", headers=LOCAL)
check("6. the owner lists them", r.status_code == 200
      and sorted(x["folder"] for x in r.json()["sub_brains"]) == ["Lan 2", "Lan shop"], r.text[:200])
r = owner_web.post("/accounts/nobody/sub-brain", data={"parent": "Main"}, headers=LOCAL)
check("6. an unknown account is a 404", r.status_code == 404, r.status_code)
r = owner_web.post("/accounts/lan/sub-brain/release", data={"brain": "Minh"}, headers=LOCAL)
check("6. releasing another account's Sub Brain under this id is a 404", r.status_code == 404
      and own_sub_brain.owner_of(MINHB) == "minh", r.status_code)
r = owner_web.post("/accounts/lan/sub-brain/release", data={"brain": "Lan shop"}, headers=LOCAL)
check("6. the owner releases one", r.status_code == 200 and own_sub_brain.owner_of(_BRAINS / "Lan shop") == ""
      and (_BRAINS / "Lan shop").is_dir(), r.text[:200])
check("6. ... which the account no longer opens", not access.brain_allowed("lan", "Lan shop"))

# ---- 7. one lock for brain.json, and find() kept briefly ----
import threading            # noqa: E402
race = _BRAINS / "Race"
(race / "Javis").mkdir(parents=True)
check("7. one lock per brain.json, whichever way the folder is named",
      brain_label.file_lock(race) is brain_label.file_lock(_BRAINS / "." / "Race"))
key = {"id": "minh", "since": accounts.get("minh")["created"]}


def hammer(fn):
    for i in range(150):
        fn(i)


writers = [threading.Thread(target=hammer, args=(lambda i: brain_label.write(race, f"Race {i % 7}"),)),
           threading.Thread(target=hammer, args=(lambda i: sub_brain.write_parent(race, "Main" if i % 2 else "Shop"),)),
           threading.Thread(target=hammer, args=(lambda i: own_sub_brain._write_key(race, key),))]
for t in writers:
    t.start()
for t in writers:
    t.join()
final = json.loads((race / brain_label.FILE).read_text(encoding="utf-8"))
check("7. three writers at once keep each other's keys (name, parent, account)",
      final.get("name", "").startswith("Race ") and final.get("parent") in ("Main", "Shop")
      and final.get("account") == key, final)
own_sub_brain.release(race)
calls = []
real_find = own_sub_brain._find


def counting(*a):
    calls.append(a)
    return real_find(*a)


own_sub_brain._find = counting
try:
    own_sub_brain.forget()
    first, second = own_sub_brain.find("lan"), own_sub_brain.find("lan")
    check("7. a second find() right after reads no brain.json again", first == second and len(calls) == 1, len(calls))
    extra = own_sub_brain.create("minh", "Shop")
    check("7. a create is seen at once", [x["folder"] for x in own_sub_brain.find("minh", "Shop")] == [extra["folder"]])
    own_sub_brain.release(extra["path"])
    check("7. a release is seen at once", own_sub_brain.find("minh", "Shop") == [])
    stale = json.loads((LANB / brain_label.FILE).read_text(encoding="utf-8"))
    before = len(calls)
    (LANB / brain_label.FILE).write_text(json.dumps({**stale, "account": {"id": "minh", "since": 1.0}}), encoding="utf-8")
    os.utime(LANB / brain_label.FILE, ns=(1, 1))
    check("7. a brain.json changed by hand is read again", own_sub_brain.find("lan") == [] and len(calls) > before)
    (LANB / brain_label.FILE).write_text(json.dumps(stale), encoding="utf-8")
finally:
    own_sub_brain._find = real_find

# ---- 8. fail closed ----
import tasks                # noqa: E402
import task_store           # noqa: E402
ALL_YES[0] = True
try:
    broken = _BRAINS / "Broken"
    (broken / "Javis").mkdir(parents=True)
    (broken / brain_label.FILE).write_text("{not json", encoding="utf-8")
    check("8. a corrupt brain.json cannot be checked: kept private", own_sub_brain.claimed_by_name("Broken") == "?"
          and not access.brain_allowed("minh", "Broken") and not access.brain_writable("minh", "Broken"))
    check("8. ... the owner still opens it", access.brain_allowed(identity.OWNER_ID, "Broken"))
    for label, raw in (("a string", "lan"), ("no id", {"since": 1}), ("the owner's id", {"id": "owner", "since": 1}),
                       ("a list", ["lan"])):
        (broken / brain_label.FILE).write_text(json.dumps({"name": "Broken", "account": raw}), encoding="utf-8")
        check(f"8. a malformed account key ({label}) keeps it private", own_sub_brain.claimed_by_name("Broken") == "?"
              and not access.brain_allowed("minh", "Broken"))
    (broken / brain_label.FILE).write_text(json.dumps([1, 2]), encoding="utf-8")
    check("8. a brain.json that is not an object keeps it private", not access.brain_allowed("minh", "Broken"))
    (broken / brain_label.FILE).write_text(json.dumps({"name": "Broken"}), encoding="utf-8")
    check("8. ... and fixed by hand it is the provider's again", access.brain_allowed("minh", "Broken"))

    accounts.create("kim", "Kim", "matkhau-kim-1")
    KIMB = Path(own_sub_brain.create("kim", "Shop")["path"])
    check("8. create writes the record outside the brain", json.loads(own_sub_brain._records_path().read_text(
        encoding="utf-8")).get(KIMB.name, {}).get("id") == "kim")
    kim_file = json.loads((KIMB / brain_label.FILE).read_text(encoding="utf-8"))
    (KIMB / brain_label.FILE).write_text(json.dumps({k: v for k, v in kim_file.items() if k != "account"}),
                                         encoding="utf-8")
    check("8. the key lost (a sync, a hand edit): the record keeps it private",
          own_sub_brain.claimed_by_name(KIMB.name) == "kim" and not access.brain_allowed("minh", KIMB.name)
          and not access.brain_writable("minh", KIMB.name))
    check("8. ... the owner still opens it", access.brain_allowed(identity.OWNER_ID, KIMB.name))
    moved = _BRAINS / "Kim moved"
    KIMB.rename(moved)
    (KIMB / "Javis").mkdir(parents=True)
    check("8. the record covers only that very folder: a new folder of the same name is not claimed",
          own_sub_brain.claimed_by_name(KIMB.name) == "" and access.brain_allowed("minh", KIMB.name))
    (KIMB / "Javis").rmdir()
    KIMB.rmdir()
    moved.rename(KIMB)
    check("8. ... and the folder moved back is claimed again", own_sub_brain.claimed_by_name(KIMB.name) == "kim")
    (KIMB / brain_label.FILE).write_text(json.dumps(kim_file), encoding="utf-8")
    check("8. key back: kim opens its own again", access.brain_allowed("kim", KIMB.name)
          and access.brain_writable("kim", KIMB.name))

    try:
        os.symlink(LANB, _BRAINS / " Lan", target_is_directory=True)
        linked = True
    except OSError:
        linked = False
    if linked:
        try:
            check("8. a link the owner named with an odd name (' Lan') is still checked",
                  own_sub_brain.claimed_by_name(" Lan") == "lan" and not access.brain_allowed("minh", " Lan")
                  and not access.brain_writable("minh", " Lan"))
        finally:
            os.unlink(_BRAINS / " Lan")
    check("8. a name that is not one path segment is refused", not access.brain_allowed("minh", "Shop/../Lan 2")
          and not access.brain_allowed("minh", "..") and own_sub_brain.claimed_by_name("a/b") == "?")

    try:
        own_sub_brain.create("minh", "Plain")
        check("8. no own Sub Brain under a main brain that is someone else's private one", False)
    except own_sub_brain.OwnSubBrainError as e:
        check("8. no own Sub Brain under a main brain that is someone else's private one", e.code == "private", e.code)
    r = owner_web.post("/accounts/minh/sub-brain", data={"parent": "Plain"}, headers=LOCAL)
    check("8. ... the owner route says why", r.status_code == 400 and r.json().get("code") == "private", r.text[:200])
    hand = _BRAINS / "Kim hand"
    (hand / "Javis").mkdir(parents=True)
    sub_brain.write_parent(hand, "Plain")
    own_sub_brain._write_key(hand, {"id": "kim", "since": accounts.get("kim")["created"]})
    check("8. an own Sub Brain made by hand under such a main brain is kim's", own_sub_brain.owner_of(hand) == "kim")
    check("8. ... but never reads that main brain through it", sub_brain.readable_parent(hand, "kim") is None
          and sub_brain.readable_parent(KIMB, "kim") == SHOP)

    check("8. a job of another account on someone's own Sub Brain may not start",
          not tasks._account_may_run("minh", str(LANB)) and not tasks._account_may_run("kim", str(MINHB)))
    check("8. ... its own account's may, and so may one on a granted brain",
          tasks._account_may_run("lan", str(LANB)) and tasks._account_may_run("minh", str(SHOP)))
    check("8. ... a job on a folder outside the brain list waits", not tasks._account_may_run("minh", str(_TMP)))
    store = task_store.TaskStore(_STATE / "kanban-own.db")
    try:
        bob = store.enqueue(str(LANB), "Bob job", "read Lan's notes", user_id="minh", priority=1)
        mine = store.enqueue(str(LANB), "Lan job", "do it", user_id="lan", priority=3)
        gate = tasks._scan_gate()
        got = store.next_candidate(str(LANB), allow=lambda u, r=str(LANB): gate(u, r))
        check("8. the queue skips the job Bob queued on Alice's own Sub Brain", (got or {}).get("id") == mine, got)
        check("8. ... it stays queued", store.get_task(bob)["status"] in ("triage", "ready"))
    finally:
        store.close()
    default_dir = _BRAINS / "Brain Default"
    check("8. a job on the default brain is asked as the chat asks (granted here: it runs)",
          tasks._account_may_run("minh", str(default_dir))
          and main._member_brain("minh", "brain")[1] == "")
    check("8. a held job says why", "brain" in tasks._account_hold_reason("minh", str(LANB))
          and tasks._account_hold_reason("lan", str(LANB)) == "")
    feat = main.tasks_feature
    board_root = str(LANB.resolve())
    held_id = feat.store.enqueue(board_root, "Bob board job", "x", user_id="minh", priority=1)
    free_id = feat.store.enqueue(board_root, "Lan board job", "x", user_id="lan", priority=2)
    view = feat.board_view(str(LANB))
    cards = {c["id"]: c for c in view["operations"]["queue"]}
    brain_words = tasks._account_hold_reason("minh", str(LANB))
    check("8. the board card of the held job says why it waits", cards.get(held_id, {}).get("held") == brain_words
          and not cards.get(free_id, {}).get("held"), {k: v.get("held") for k, v in cards.items()})
    before_rev = view["rev"]
    accounts.set_status("lan", accounts.LOCKED)
    try:
        locked_rev = feat.board_rev(str(LANB))
        lan_card = {c["id"]: c for c in feat.board_view(str(LANB))["operations"]["queue"]}[free_id]
        check("8. a lock changes the board's rev, so an open page sees the new hold at once",
              locked_rev != before_rev and lan_card.get("held") and lan_card.get("held") != brain_words,
              (locked_rev, before_rev, lan_card.get("held")))
    finally:
        accounts.set_status("lan", accounts.ACTIVE)

    accounts.create("dao", "Dao", "matkhau-dao-1")
    DAOB = Path(own_sub_brain.create("dao", "Shop")["path"])
    check("8. the record is there before a delete", DAOB.name in own_sub_brain._records())
    r = owner_web.post("/brains/delete", data={"name": DAOB.name, "confirm": DAOB.name}, headers=LOCAL)
    check("8. deleting the brain drops its record", r.status_code == 200 and DAOB.name not in own_sub_brain._records()
          and not DAOB.exists(), r.text[:200])
    import git_brain        # noqa: E402
    DAOB2 = Path(own_sub_brain.create("dao", "Shop")["path"])
    mirror, trash = _TMP / "mirror", _TMP / "trash"
    mirror.mkdir(exist_ok=True)
    git_brain.write_tombstone(str(mirror), DAOB2.name)
    check("8. ... and so does a tombstone from another machine", DAOB2.name in own_sub_brain._records()
          and DAOB2.name in git_brain._apply_tombstones(str(_BRAINS), str(mirror), str(trash), ())["deleted"]
          and DAOB2.name not in own_sub_brain._records() and not DAOB2.exists())
    git_brain.clear_tombstone(str(mirror), DAOB2.name)
    git_brain.clear_tombstone(str(_BRAINS), DAOB.name)
finally:
    ALL_YES[0] = False

# ---- 3. removal ----
old_key = json.loads((LANB / brain_label.FILE).read_text(encoding="utf-8"))
accounts.remove("lan")
check("3. removed: the Sub Brain stays on disk", (LANB / "notes" / "mine.md").is_file())
check("3. ... closed: a released marker, owned by nobody, still claimed", own_sub_brain.owner_of(LANB) == ""
      and own_sub_brain.declared(LANB)[0] == "lan" and own_sub_brain.is_released(LANB)
      and own_sub_brain.claimed_by_name("Lan 2") == "lan" and sub_brain.parent_root(LANB) == MAIN)
GRANT["brain"].add(("minh", "Lan 2"))
GRANT["brain_write"].add(("minh", "Lan 2"))
check("3. ... not grantable: a provider grant opens nothing", not access.brain_allowed("minh", "Lan 2")
      and not access.brain_writable("minh", "Lan 2"))
check("3. ... the owner still opens it", access.brain_allowed(identity.OWNER_ID, "Lan 2"))
accounts.create("lan", "Lan", LAN_PW)
check("3. a new account with the same id owns nothing", own_sub_brain.find("lan") == []
      and not access.brain_allowed("lan", "Lan 2") and not access.brain_writable("lan", "Lan 2"))
(LANB / brain_label.FILE).write_text(json.dumps(old_key), encoding="utf-8")   # a backup brings the old key back
check("3. ... even when the old key comes back", own_sub_brain.owner_of(LANB) == ""
      and not access.brain_allowed("lan", "Lan 2"))
accounts.remove("lan")
accounts.create("lan", "Lan", LAN_PW)
check("3. making the account again closes a stale key, it does not hand it out", own_sub_brain.is_released(LANB)
      and own_sub_brain.claimed_by_name("Lan 2") == "lan" and not access.brain_allowed("minh", "Lan 2"))
r = owner_web.get("/accounts/lan/sub-brains", headers=LOCAL)
closed_now = {x["folder"]: x for x in (r.json().get("closed") or [])} if r.status_code == 200 else {}
check("3. the owner route lists it as closed (and the stray key on Plain, closed too)",
      sorted(closed_now) == ["Lan 2", "Plain"] and closed_now["Lan 2"]["released"] and r.json()["sub_brains"] == [],
      r.text[:300])
r = staff.post("/accounts/lan/sub-brain/release", data={"brain": "Lan 2"}, headers=LOCAL)
check("3. an account cannot hand it out", r.status_code in (401, 403) and own_sub_brain.is_released(LANB),
      r.status_code)
r = owner_web.post("/accounts/lan/sub-brain/release", data={"brain": "Lan 2"}, headers=LOCAL)
check("3. the owner hands it out", r.status_code == 200 and own_sub_brain.declared(LANB)[0] == ""
      and own_sub_brain.claimed_by_name("Lan 2") == "", r.text[:200])
check("3. ... now an ordinary Sub Brain the provider may grant", access.brain_allowed("minh", "Lan 2")
      and access.brain_writable("minh", "Lan 2"))
GRANT["brain"].clear()
GRANT["brain_write"].clear()

print()
if _fails:
    print(f"FAILED ({len(_fails)}): {_fails}")
    raise SystemExit(1)
print("all own sub brain checks passed")
