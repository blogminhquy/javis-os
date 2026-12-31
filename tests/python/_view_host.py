"""A Javis with accounts and a provider that lets an administrator look at some of them, for the tests of viewing as an
account (test_account_view.py, test_account_view_limits.py). The state folder is made on import: import it first.

The owner; `vy` (works in the brains Shop and Kho), `nam` (Kho), `tam` (Shop), `lan` (runs Shop, may look at vy and at the
test account `thu`). `owner`, `vy`, `lan` and `nam` are browsers signed in as each of them."""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import json
import os
import re
import tempfile
import time
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-account-view-"))
_STATE, _BRAINS = _TMP / "state", _TMP / "brains"
for name in ("Shop", "Kho", "Brain Default"):
    (_BRAINS / name / "agents").mkdir(parents=True)
_STATE.mkdir()
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["BRAINS_DIR"] = str(_BRAINS)
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"

import access               # noqa: E402
import account_view         # noqa: E402
import accounts             # noqa: E402
import config as c          # noqa: E402
import identity             # noqa: E402
import inbox                # noqa: E402
import invites              # noqa: E402
import main                 # noqa: E402
import mcp_hub              # noqa: E402
import security_log         # noqa: E402
import session_sockets      # noqa: E402
import turn_context         # noqa: E402
import usage_store          # noqa: E402
import view_as              # noqa: E402
from fastapi.testclient import TestClient      # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {str(detail)[:500]}" if detail != "" and not cond else ""))
    if not cond:
        _fails.append(name)


cfg = c.read_settings()
cfg["auth"] = {"username": "Quy", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau-chu-1")))}
cfg["ui_lang"] = "vi"
c.write_settings(cfg)
for uid, name in (("vy", "Vy"), ("nam", "Nam"), ("lan", "Lan"), ("tam", "Tâm")):
    accounts.create(uid, name, f"matkhau-{uid}-1")
accounts.create("thu", "Người thử", test=True)
access.clear_provider()
access.set_loader(None)

# lan runs the brain Shop, where vy works; nam works in Kho.
VIEWS = {"lan": {"vy", "thu"}}
BRAINS = {"vy": {"Shop", "Kho"}, "nam": {"Kho"}, "lan": {"Shop"}, "tam": {"Shop"}, "thu": {"Shop"}}
LEVEL = {"vy": "full", "lan": "readonly", "thu": "full", "nam": "full", "tam": "full"}
INBOX = {"vy": {"zalo:1": "reply", "zalo:2": "reply"}, "lan": {"zalo:1": "reply"}, "thu": {"zalo:1": "reply"}}
MODELS = {"vy": {"m1", "m2"}, "lan": {"m1"}, "thu": {"m1"}}
ASKED = []
RANK = {"readonly": 0, "safe": 1, "full": 2, "view": 0, "reply": 1, "reminder": 0, "loop": 1}


def provider(q):
    ASKED.append(dict(q))
    kind, who = q.get("kind"), q.get("user_id")
    if kind == "view_as":
        return q["person"] in VIEWS.get(who, ())
    if kind in ("route", "socket"):
        return True
    if kind in ("brain", "brain_write", "agent"):
        return q.get("brain") in BRAINS.get(who, ())
    if kind == "brain_admin":
        return who in ("lan", "thu") and q.get("brain") == "Shop"
    if kind == "connection":
        return RANK[q["level"]] <= RANK[LEVEL.get(who, "readonly")]
    if kind == "inbox":
        have = INBOX.get(who, {}).get(q["channel_account"])
        return bool(have) and RANK[q["level"]] <= RANK[have]
    if kind == "model":
        return q["model"] in MODELS.get(who, ())
    if kind == "ai_account":
        return q.get("holder") in ("owner", who)
    if kind in ("member_task", "background", "share", "engine", "channel", "channel_account"):
        return True
    if kind == "spend":
        return {"vy": 5, "lan": 2}.get(who, True)
    return False


KINDS = ("inbox", "background", "share", "spend", "agent", "channel_account", "ai_account", "brain_admin", "member_task",
         "view_as")
access.set_provider(provider, "test-account-view", kinds=KINDS)
H = {"host": "localhost"}


def session_for(user, pw):
    cl = TestClient(main.app)
    r = cl.post("/auth/login", data={"username": user, "password": pw}, headers=H)
    assert r.status_code == 200, (user, r.text[:200])
    return cl


def begin(cl, uid, label=""):
    r = cl.post("/view/start", json={"user_id": uid, "label": label}, headers=H)
    return r, (r.json().get("view") or {}).get("id", "") if r.status_code == 200 else ""


def seen(vid):
    return {**H, "X-Javis-View": vid}


owner, vy = session_for("Quy", "matkhau-chu-1"), session_for("vy", "matkhau-vy-1")
lan, nam = session_for("lan", "matkhau-lan-1"), session_for("nam", "matkhau-nam-1")


def done():
    """The last line of a test file."""
    print("ALL OK" if not _fails else f"FAILED: {_fails}")
    raise SystemExit(1 if _fails else 0)


__all__ = [n for n in globals() if not n.startswith("__")]
