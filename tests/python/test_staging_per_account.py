"""Each account has its own part of the chat upload area (A2, 2026-12-15).

    python tests/run.py staging_per_account      (no network)

A file dropped into the chat box lands in the staging folder (STATE_DIR/.staging) and the message carries its path.
With a second account one person's upload must never be readable from another person's chat.

Contract:
1. staging_area: the owner's part is the staging folder without `accounts/`, an account's part is
   `accounts/<id>`, anything else has none. `holds` is resolved: "..", a link or another part is refused.
2. /upload and /upload/raw are member routes. An account uploads into its own part and is not told the brain's
   Sources and Attachments folders; /upload/raw finds a name only in the caller's own part. The owner keeps the
   staging folder itself, as before. Nobody signed in gets nothing.
3. The hub: an account's turn reads its own uploads (by path or bare name), never the owner's or another account's;
   the owner's turn never reads an account's. A customer bot's turn (no account) reads none, as before.
4. Deleting a chat removes the files from the part of the account the chat belongs to only.
5. The owner's team documents and project files never pull a file from an account's part.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-staging-acc-"))
_STATE = _TMP / "state"
_BRAINS = _TMP / "brains"
(_BRAINS / "Work").mkdir(parents=True)
_STATE.mkdir()
os.environ["JAVIS_STATE_DIR"] = str(_STATE)
os.environ["BRAINS_DIR"] = str(_BRAINS)
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"

from fastapi.testclient import TestClient     # noqa: E402
import access               # noqa: E402
import accounts             # noqa: E402
import config as c          # noqa: E402
import identity             # noqa: E402
import main                 # noqa: E402
import mcp_hub              # noqa: E402
import staging_area as sa   # noqa: E402
import team_docs            # noqa: E402
import turn_context         # noqa: E402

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


def provider(q):
    if q.get("user_id") not in ("lan", "minh"):
        return False
    if q.get("kind") == "brain":
        return q.get("brain") == "Work"
    return q.get("need") == access.MEMBER


access.clear_provider()
access.set_provider(provider, "test-staging")

STAGE = Path(main.STAGING)
work = _BRAINS / "Work"

# ---- 1. staging_area ----
check("1. the owner's part is the staging folder", sa.area(STAGE, "") == STAGE)
check("1. an account's part is accounts/<id>", sa.area(STAGE, "lan") == STAGE / "accounts" / "lan")
for bad in ("-", "../x", "Lan", "a/b", " lan"):
    check(f"1. {bad!r} has no part", sa.area(STAGE, bad) is None)
(STAGE / "accounts" / "lan").mkdir(parents=True)
(STAGE / "accounts" / "minh").mkdir(parents=True)
owner_file = STAGE / "chu.txt"
lan_file = STAGE / "accounts" / "lan" / "lan.txt"
minh_file = STAGE / "accounts" / "minh" / "minh.txt"
owner_file.write_text("owner secret\n", encoding="utf-8")
lan_file.write_text("lan text\n", encoding="utf-8")
minh_file.write_text("minh text\n", encoding="utf-8")
check("1. the owner holds its own file", sa.holds(STAGE, "", owner_file))
check("1. the owner does not hold an account's file", not sa.holds(STAGE, "", lan_file))
check("1. an account holds its own file", sa.holds(STAGE, "lan", lan_file))
check("1. an account does not hold the owner's file", not sa.holds(STAGE, "lan", owner_file))
check("1. nor another account's", not sa.holds(STAGE, "lan", minh_file))
check("1. '..' out of the part is refused", not sa.holds(STAGE, "lan", STAGE / "accounts" / "lan" / ".." / "minh" / "minh.txt"))
check("1. a folder is not a file", not sa.holds(STAGE, "lan", STAGE / "accounts" / "lan"))
check("1. nobody holds anything", not sa.holds(STAGE, "-", lan_file))
try:
    (STAGE / "accounts" / "lan" / "link.txt").symlink_to(owner_file)
    check("1. a link to the owner's file is refused", not sa.holds(STAGE, "lan", STAGE / "accounts" / "lan" / "link.txt"))
except OSError:
    pass

# ---- 2. the routes ----
check("2. /upload is a member route", access.route_class("POST", "/upload") == access.MEMBER)
check("2. /upload/raw is a member route", access.route_class("GET", "/upload/raw") == access.MEMBER)
_LOCAL = {"host": "localhost"}


def client(user):
    return TestClient(main.app, cookies={"javis_session": c.new_session("", "", user=user)}, headers=_LOCAL)


lan_cl, minh_cl, owner_cl = client("lan"), client("minh"), client("")
r = lan_cl.post("/upload", files={"file": ("ghi-chu.txt", b"lan upload\n")}, data={"brain": "Work"})
j = r.json() if r.status_code == 200 else {}
staged = Path(j.get("staged") or "")
check("2. an account uploads into its own part", j.get("ok") and staged.parent.resolve() == (STAGE / "accounts" / "lan").resolve()
      and staged.read_text(encoding="utf-8") == "lan upload\n", r.text[:300])
check("2. ... and is not told the brain's Sources or Attachments", j.get("sources") == "" and j.get("attachments") == "")
check("2. ... nor are they made in the brain", not any(work.iterdir()), list(work.iterdir()))
r = lan_cl.get("/upload/raw", params={"name": staged.name})
check("2. the account reads its upload back", r.status_code == 200 and r.content == b"lan upload\n", r.status_code)
r = minh_cl.get("/upload/raw", params={"name": staged.name})
check("2. another account does not find it", r.status_code == 404, r.status_code)
r = owner_cl.get("/upload/raw", params={"name": staged.name})
check("2. the owner does not find it either", r.status_code == 404, r.status_code)
r = lan_cl.get("/upload/raw", params={"name": owner_file.name})
check("2. an account does not find the owner's file", r.status_code == 404, r.status_code)
r = lan_cl.get("/upload/raw", params={"name": "../chu.txt"})
check("2. nor by a path", r.status_code == 400, r.status_code)
r = owner_cl.get("/upload/raw", params={"name": owner_file.name})
check("2. the owner reads its own file as before", r.status_code == 200 and r.content == b"owner secret\n", r.status_code)
r = owner_cl.post("/upload", files={"file": ("chu2.txt", b"owner upload\n")}, data={"brain": "Work"})
j = r.json() if r.status_code == 200 else {}
check("2. the owner uploads into the staging folder itself, as before",
      j.get("ok") and Path(j.get("staged") or "").parent.resolve() == STAGE.resolve() and j.get("sources"), r.text[:300])
r = TestClient(main.app, headers=_LOCAL).post("/upload", files={"file": ("x.txt", b"x")})
check("2. nobody signed in may not upload", r.status_code in (401, 403), r.status_code)
access.clear_provider()
r = lan_cl.post("/upload", files={"file": ("y.txt", b"y")})
check("2. with no provider an account may not upload", r.status_code in (401, 403), r.status_code)
access.set_provider(provider, "test-staging")


# ---- 3. the hub ----
def as_turn(principal, fn):
    turn = identity.stamp_turn(turn_context.make("dashboard", session_id="s-a2", chat_id="s-a2"), principal, str(work))
    turn["brain_name"] = "Work"
    tok = turn_context.bind(turn)
    try:
        return fn()
    finally:
        turn_context.reset(tok)


LAN, OWNER = identity.user("lan", "session"), identity.owner("session")


def hub_read(principal, path):
    def go():
        try:
            return str(mcp_hub._safe_read_path(str(work), path, cho_phep_staging=True))
        except ValueError as e:
            return f"ERROR {e}"
    return as_turn(principal, go)


check("3. an account's turn reads its own upload by path",
      hub_read(LAN, str(lan_file)) == str(lan_file.resolve()))
check("3. ... and by bare name", hub_read(LAN, lan_file.name) == str(lan_file.resolve()))
check("3. it never reads the owner's upload by path", hub_read(LAN, str(owner_file)) != str(owner_file.resolve()))
check("3. ... nor by bare name", hub_read(LAN, owner_file.name) != str(owner_file.resolve()))
check("3. nor another account's", hub_read(LAN, str(minh_file)) != str(minh_file.resolve()))
check("3. nor by a relative path into another part", hub_read(LAN, "../minh/minh.txt") != str(minh_file.resolve()))
check("3. the owner's turn reads its own upload", hub_read(OWNER, str(owner_file)) == str(owner_file.resolve()))
check("3. ... and by bare name", hub_read(OWNER, owner_file.name) == str(owner_file.resolve()))
check("3. the owner's turn never reads an account's upload", hub_read(OWNER, str(lan_file)) != str(lan_file.resolve()))
check("3. ... nor by a relative path", hub_read(OWNER, "accounts/lan/lan.txt") != str(lan_file.resolve()))


def bot_read():
    try:
        return str(mcp_hub._safe_read_path(str(work), str(owner_file), cho_phep_staging=False))
    except ValueError as e:
        return f"ERROR {e}"


check("3. a customer bot's turn reads no upload, as before", bot_read() != str(owner_file.resolve()))

tools, route = as_turn(LAN, lambda: asyncio.run(mcp_hub.discover_all("full", vault_root=str(work))))
r = as_turn(LAN, lambda: asyncio.run(route["javis_read_file"]["call"]({"path": str(lan_file)})))
check("3. the account's javis_read_file opens its own upload", "lan text" in str(r), r)
r = as_turn(LAN, lambda: asyncio.run(route["javis_read_file"]["call"]({"path": str(owner_file)})))
check("3. ... but not the owner's", "owner secret" not in str(r), r)
r = as_turn(LAN, lambda: asyncio.run(route["javis_read_file"]["call"]({"path": str(minh_file)})))
check("3. ... nor another account's", "minh text" not in str(r), r)

# ---- 4. deleting a chat ----
store = main.get_store()
lan_sid = store.create_session(brain=str(work), user_id="lan")
store.append_message(lan_sid, "user", f"read this {lan_file} and this {owner_file}")
found = main._chat_files_before_delete(store, lan_sid)
check("4. an account's chat lists its own sent file", any(Path(p).resolve() == lan_file.resolve() for p, _ in found.values()), found)
check("4. ... never the owner's", not any(Path(p).resolve() == owner_file.resolve() for p, _ in found.values()), found)
owner_sid = store.create_session(brain=str(work), user_id=identity.OWNER_ID)
store.append_message(owner_sid, "user", f"read {owner_file} and {lan_file}")
found = main._chat_files_before_delete(store, owner_sid)
check("4. the owner's chat lists the owner's file", any(Path(p).resolve() == owner_file.resolve() for p, _ in found.values()), found)
check("4. ... never an account's", not any(Path(p).resolve() == lan_file.resolve() for p, _ in found.values()), found)

# ---- 5. the owner's team documents and project files ----
dest = work / "team-docs"
kept = team_docs.save([{"path": str(lan_file), "name": "lan.txt"}, {"path": str(owner_file), "name": "chu.txt"}],
                      staging=STAGE, brain_root=work, dest_dir=dest, to_rel=lambda p: p.name,
                      add=lambda rel, name: rel, pin=lambda fid: None, readable=(".txt",))
names = {k["name"] for k in kept}
check("5. a team takes the owner's upload", "chu.txt" in names, kept)
check("5. a team never takes an account's upload", "lan.txt" not in names and not (dest / "lan.txt").exists(), kept)
try:
    got = main._project_attach_target("Work", str(lan_file))
except ValueError:
    got = None
check("5. a project never takes an account's upload", got is None, got)

access.clear_provider()
if _fails:
    print(f"\n{len(_fails)} FAILED")
    raise SystemExit(1)
print("\nALL OK")
