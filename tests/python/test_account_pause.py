"""With no permission provider only the owner acts, and a locked account stops at once.

    python tests/run.py account_pause      (no network)

An account besides the owner's (accounts.py) may do only what a permission provider allows (access.py). The provider
comes from a plugin, and a plugin can be turned off or removed. This test pins what happens then, and what happens
when one account is locked: everything of that account stops, nothing of it is deleted, and it all works again
when the provider is back or the account is reopened.

Contract:
1. `access.account_open`: the owner always; another account only while it exists, is active and a provider is
   installed; an empty or malformed id never.
2. Sign-in: with no provider the right password gets a clear "paused" answer and no session. With a provider it
   signs in.
3. A session and an API token that already exist are refused everything but public paths while the provider is
   gone, and are not deleted: they work again when the provider is back.
4. Queued Kanban work of an account that is not open does not start and stays queued. The owner's work is never
   held back. It starts again when the account opens.
5. Locking one account stops that account only.
6. The owner's buttons respect the hold: "run now" on a held job says why it waits instead of "the queue is full",
   "nudge" starts the next job that may run instead of stopping at a held one, and a new job of the owner is never
   merged into a held job of another account that has the same title.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import tempfile
from pathlib import Path

_STATE = Path(tempfile.mkdtemp(prefix="javis-account-pause-"))
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"

from fastapi import Request                   # noqa: E402
from fastapi.testclient import TestClient     # noqa: E402
import access               # noqa: E402
import accounts             # noqa: E402
import config as c          # noqa: E402
import identity             # noqa: E402
import task_store           # noqa: E402
import tasks                # noqa: E402
import main                 # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {detail}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


@main.app.get("/_test/member-page")
async def _member_page(request: Request):
    return identity.of(request).as_dict()


# The test route is one a provider may open; every real route keeps its declared class.
access.table()[access.route_key("GET", "/_test/member-page")] = access.MEMBER


def provider(question):
    return question.get("need") == access.MEMBER and question.get("user_id") in ("lan", "minh")


_LOCAL = {"host": "localhost"}
LAN_PW = "matkhau-lan-1"
cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau-chu-1")))}
c.write_settings(cfg)
accounts.create("lan", "Lan", LAN_PW)
accounts.create("minh", "Minh", "matkhau-minh-1")
access.clear_provider()

# 1. account_open
check("the owner is always open, provider or not", access.account_open("owner"))
check("another account is closed with no provider", not access.account_open("lan"))
for bad in ("", None, "../x", "Lan Hương", 7):
    check(f"{bad!r} is nobody's and closed", not access.account_open(bad))
access.set_provider(provider, "team")
check("with a provider the account is open", access.account_open("lan") and access.account_open("minh"))
check("an id with no account stays closed", not access.account_open("ghost"))
check("the owner stays open with a provider installed", access.account_open("owner"))

# 2. Sign-in
access.clear_provider()
cl = TestClient(main.app)
r = cl.post("/auth/login", data={"username": "lan", "password": LAN_PW}, headers=_LOCAL)
check("with no provider the right password is answered 'paused', with no session",
      r.status_code == 403 and r.json().get("paused") is True and not cl.cookies.get("javis_session"), r.text[:200])
r = cl.post("/auth/login", data={"username": "lan", "password": "sai-mat-khau"}, headers=_LOCAL)
check("a wrong password does not learn that the account is paused",
      r.status_code == 401 and "paused" not in r.json(), r.text[:200])
main._LOGIN_FAILS.clear()
r = TestClient(main.app).post("/auth/login", data={"username": "admin", "password": "matkhau-chu-1"}, headers=_LOCAL)
check("the owner signs in with no provider", r.status_code == 200)
access.set_provider(provider, "team")
r = cl.post("/auth/login", data={"username": "lan", "password": LAN_PW}, headers=_LOCAL)
lan_tok = cl.cookies.get("javis_session", "")
check("with a provider the account signs in", r.status_code == 200 and c.session_user(lan_tok) == "lan", r.text[:200])

# 3. What already exists
lan_api = c.create_api_token("lan-cli", "full", user="lan")
bearer = {"Authorization": "Bearer " + lan_api["token"], **_LOCAL}
check("the session opens what the provider allows", cl.get("/_test/member-page", headers=_LOCAL).json().get("user_id") == "lan")
check("and so does the token", TestClient(main.app).get("/_test/member-page", headers=bearer).json().get("user_id") == "lan")
access.clear_provider("team")            # the plugin was turned off or removed
check("with the provider gone the session is refused, as forbidden",
      cl.get("/_test/member-page", headers=_LOCAL).status_code == 403)
check("and the token too", TestClient(main.app).get("/_test/member-page", headers=bearer).status_code == 403)
check("the session was not deleted", c.valid_session(lan_tok) and c.session_user(lan_tok) == "lan")
check("the account still knows who it is", cl.get("/auth/status", headers=_LOCAL).json().get("user") == "lan")
check("nor was the account or its token", accounts.get("lan")["status"] == "active"
      and any(t.get("id") == lan_api["id"] for t in c.list_api_tokens()))
access.set_provider(provider, "team")    # installed again
check("with the provider back the same session works", cl.get("/_test/member-page", headers=_LOCAL).status_code == 200)
check("and the same token", TestClient(main.app).get("/_test/member-page", headers=bearer).status_code == 200)

# 4. Queued work
store = task_store.TaskStore(_STATE / "kanban.db")
brain = str(_STATE / "brain")
t_lan = store.enqueue(brain, "Lan job", "do it", user_id="lan", priority=1)
t_owner = store.enqueue(brain, "Owner job", "do it", priority=3)


def next_id():
    return (store.next_candidate(brain, allow=tasks._account_may_run) or {}).get("id")


check("with the account open its job is next, by priority", next_id() == t_lan)
check("with no gate given the store behaves as before", (store.next_candidate(brain) or {}).get("id") == t_lan)
access.clear_provider("team")
check("with no provider the account's job is skipped and the owner's runs", next_id() == t_owner)
check("the skipped job is still queued", store.get_task(t_lan)["status"] in ("triage", "ready"))
check("the owner's job is never held back", tasks._account_may_run("") and tasks._account_may_run(None))
check("a stored value that is not an id holds the job back, it does not become the owner's",
      not tasks._account_may_run("../x") and not tasks._account_may_run("Lan Hương"))
access.set_provider(provider, "team")
check("with the provider back the job is next again", next_id() == t_lan)

# 5. Locking one account
t_minh = store.enqueue(brain, "Minh job", "do it", user_id="minh", priority=2)
minh_tok = c.new_session("", "", user="minh")
accounts.set_status("lan", accounts.LOCKED)
check("the locked account is closed, the other is not", not access.account_open("lan") and access.account_open("minh"))
check("its session ended and its token is refused",
      not c.valid_session(lan_tok) and TestClient(main.app).get("/_test/member-page", headers=bearer).status_code == 401)
check("its queued job is skipped for the other account's", next_id() == t_minh)
check("the other account's session lives", c.session_user(minh_tok) == "minh")
accounts.set_status("lan", accounts.ACTIVE)
check("reopened: the token works and the job is next again",
      TestClient(main.app).get("/_test/member-page", headers=bearer).status_code == 200 and next_id() == t_lan)
accounts.remove("lan")
check("a removed account's job never starts, and stays on the board",
      next_id() == t_minh and store.get_task(t_lan)["status"] in ("triage", "ready"))

# 6. The owner's buttons and a held job
feature = tasks.current()
kroot = feature._ensure("brain")
access.clear_provider("team")
held = feature.store.enqueue(kroot, "Weekly report", "do it", user_id="minh", priority=1)
check("an owner's job with the same title is its own job, not merged into the held one",
      feature.store.enqueue(kroot, "Weekly report", "do it", user_id="", priority=3) != held)
check("the same account's same title is still merged",
      feature.store.enqueue(kroot, "Weekly report", "again", user_id="minh") == held)
owner_cl = TestClient(main.app)
owner_cl.post("/auth/login", data={"username": "admin", "password": "matkhau-chu-1"}, headers=_LOCAL)
spawned = []


async def _fake_spawn(tid):
    spawned.append(tid)
    return True
feature._claim_and_spawn = _fake_spawn
r = owner_cl.post("/kanban/run", data={"id": held, "brain": "brain"}, headers=_LOCAL).json()
check("'run now' on a held job says it is on hold, not that the queue is full",
      r.get("started") is False and not spawned
      and any(w in r.get("error", "") for w in ("tạm dừng", "on hold"))
      and not any(w in r.get("error", "") for w in ("đầy", "full")), str(r))
check("and the held job stays queued", feature.store.get_task(held)["status"] in ("triage", "ready"))
r = owner_cl.post("/kanban/nudge", data={"brain": "brain"}, headers=_LOCAL).json()
check("'nudge' passes the held job and starts the next one that may run",
      r.get("started") and spawned and spawned[-1] != held, str(r))

access.clear_provider()
if _fails:
    raise SystemExit(f"FAILED: {_fails}")
print("ALL OK")
