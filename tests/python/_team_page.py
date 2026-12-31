"""One install for the tests of the Team page with people in it: two brains, two AI coworkers, four accounts, and a fake
pack that keeps who is in each team the way Javis Business does. No network, no model."""
from _paths import ROOT, SERVER  # noqa: F401
import asyncio
import json
import os
import tempfile
import threading
import time
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-team-page-"))
_STATE, _BRAINS = _TMP / "state", _TMP / "brains"
_STATE.mkdir()
SHARED, OTHER = _BRAINS / "Shared", _BRAINS / "Other"
for d in (SHARED / "agents", OTHER / "agents"):
    d.mkdir(parents=True)
for slug, name in (("bao-cao", "Bao Cao"), ("kho", "Kho")):
    (SHARED / "agents" / f"{slug}.md").write_text(f"---\nname: {name}\nrole: Reports\n---\nSECRET-INSTRUCTION {name}.\n",
                                                  encoding="utf-8", newline="\n")
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["BRAINS_DIR"] = str(_BRAINS)

import access               # noqa: E402
import accounts             # noqa: E402
import config as c          # noqa: E402
import main                 # noqa: E402
import team_api             # noqa: E402
import team_links           # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:500]}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


api, ops, ss = main._TEAM_API, main._TEAM_API.ops, main.get_store()
RUN = {"_fan_out", "go", "_capture", "_noop", "_team_person_notify", "_team_owner_named", "_answer", "_tell_owner"}
spawned, answering = [], []


def _spawn(coro):
    name = getattr(getattr(coro, "cr_code", None), "co_name", "")
    spawned.append(name)
    if name not in RUN:
        coro.close()
        return None
    t = threading.Thread(target=lambda: asyncio.run(coro))
    t.start()
    if name == "_answer":       # runs beside the page, as it does on a real loop; `asks` waits for it
        answering.append(t)
    else:
        t.join()
    return None


async def _noop():
    return None


owner_frames, frames = [], []
# The test client gives every request a loop of its own, so nothing here may wait for "the" loop.
api._spawn = _spawn
api.runner()._on_loop = lambda fn, *a: fn(*a)
team_api.FAN_OUT_WAIT_S = 0.0
api.deps.broadcast = lambda ev: (owner_frames.append(ev), _noop())[1]


async def _capture(uid, frame):
    frames.append((uid, frame))


api.deps.member_publish = _capture

B, B2 = str(SHARED), str(OTHER)
OWNER_PW = "matkhau-chu-1"
cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password(OWNER_PW)))}
c.write_settings(cfg)
for uid in ("lan", "mai", "minh", "khoa"):
    accounts.create(uid, uid.title(), f"matkhau-{uid}-1")
LOCAL = {"host": "localhost", "origin": "http://localhost"}


def signed_in(name, pw):
    cl = TestClient(main.app, base_url="http://localhost")
    r = cl.post("/auth/login", data={"username": name, "password": pw}, headers=LOCAL)
    check(f"setup: {name} signs in", r.status_code == 200, r.text[:200])
    return cl


owner = signed_in("admin", OWNER_PW)
P = {}


def own(method, path, body=None, brain=B):
    return owner.request(method, path, params={"brain": brain}, headers=LOCAL, json=body)


def me(uid, method, path, body=None, **params):
    return P[uid].request(method, "/me" + path, params=params, headers=LOCAL, json=body)


def asks(uid, tid, body):
    """A message that calls AI coworkers, and everything they had to say."""
    r = me(uid, "POST", f"/teams/{tid}/messages", body)
    while answering:
        answering.pop().join()
    return r


# ---- the fake pack ----
class Pack:
    """Who is in which team and what they may do, kept as the pack would."""

    def __init__(self):
        self.people, self.lead, self.off, self.calls, self.stuck = {}, {}, set(), [], False
        self.teams = team_links.Teams("pack")

    def answer(self, q):
        kind, uid = q.get("kind"), q.get("user_id")
        if kind in ("route", "socket"):
            return q.get("need") == access.MEMBER
        if kind == "brain":
            return q.get("brain") == "Shared" and uid in ("lan", "khoa")
        if kind in ("brain_admin", "brain_write"):
            return uid == "khoa" and q.get("brain") == "Shared"
        if kind != "team":
            return False
        runs = uid == "khoa" and q.get("brain") == "Shared"
        if not q["team"]:
            return {"manage": runs}
        inside = uid in self.people.get(q["team"], {})
        lead = self.lead.get(q["team"]) == uid
        may = {a: inside and (uid, a) not in self.off for a in ("enter", "send", "files", "agents")}
        may.update(chat=lead or runs, people=lead or runs, manage=runs, role="lead" if lead else "member" if inside else "")
        return may

    def sync(self, tid, told=None):
        self.teams.set_people(tid, self.people.get(tid, {}), told)

    def change(self, actor, tid, uid, op):
        self.calls.append((actor, tid, uid, op))
        if uid == "minh":
            raise team_links.Refused("Minh is locked", 409)
        here = self.people.setdefault(tid, {})
        told = {}
        if op == "add":
            here[uid] = time.time()
            told[uid] = {"event": "joined", "by": actor}
        elif op in ("remove", "leave"):
            here.pop(uid, None)
            told[uid] = {"event": "left" if op == "leave" else "removed", "by": actor}
        else:
            self.lead[tid] = uid if op == "lead" else ""
        self.sync(tid, told)

    def addable(self, actor, tid):
        return [{"user_id": u, "name": u.title()} for u in ("lan", "mai") if u not in self.people.get(tid, {})]

    def removable(self, actor, tid):
        return {u for u in self.people.get(tid, {}) if u != self.lead.get(tid)}

    def changed(self, tid, what, actor):
        self.calls.append(("changed", tid, what, actor))

    def deleting(self, tid, actor):
        if self.stuck:
            raise RuntimeError("disk full")
        self.people.pop(tid, None)
        self.calls.append(("deleting", tid, actor))


pack = Pack()


def people_on():
    """The pack is on: its people sign in."""
    team_links.register("pack", pack)
    access.set_provider(pack.answer, "pack", kinds=["brain_admin", "team"])
    P.update({uid: signed_in(uid, f"matkhau-{uid}-1") for uid in ("lan", "mai", "minh", "khoa")})


def done():
    print()
    if _fails:
        print(f"{len(_fails)} FAILED: {_fails}")
        raise SystemExit(1)
    print("ALL OK")
