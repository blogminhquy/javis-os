"""Each account has its own part of the chat upload area (A2, 2026-12-15).

    python tests/run.py staging_per_account      (no network)

A file dropped into the chat box lands in the staging folder (STATE_DIR/.staging) and the message carries its path.
With a second account one person's upload must never be readable from another person's chat.

Contract:
1. staging_area: the owner's part is the staging folder without `accounts/`, an account's part is
   `accounts/<id>`, anything else has none. `holds` is resolved: "..", a link or another part is refused.
2. /upload and /upload/raw are member routes. An account uploads into its own part and is not told the brain's
   Sources and Attachments folders; /upload/raw finds a name only in the caller's own part. An account's upload is
   capped (one file, and its whole part) before the body is read, and again while it is written. The owner keeps the
   staging folder itself with no cap, as before. Nobody signed in gets nothing.
3. The hub's file tools: an account's turn reads its own uploads (by path or bare name), never the owner's or another
   account's; the owner's turn never reads an account's through them (the owner's own shell still can: the owner runs
   the machine). A customer bot's turn (no account) reads none, as before.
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
(STAGE / "Accounts").mkdir()
(STAGE / "Accounts" / "x.txt").write_text("x\n", encoding="utf-8")
check("1. the owner's exclusion of accounts/ ignores case (on a case-insensitive disk it is the same folder)",
      not sa.holds(STAGE, "", STAGE / "Accounts" / "x.txt"))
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
# An account's upload is capped; the owner's is not.
check("2. size_refusal: a file over the cap", sa.size_refusal(sa.ACCOUNT_FILE_MAX + 1) == "file_too_large")
check("2. size_refusal: past the account's total", sa.size_refusal(10, sa.ACCOUNT_TOTAL_MAX - 5) == "quota_full")
check("2. size_refusal: no length", sa.size_refusal(None) == "length_required" and sa.size_refusal("x") == "length_required")
check("2. size_refusal: a small file goes", sa.size_refusal(10, 0) == "")
_file_max, _total_max = sa.ACCOUNT_FILE_MAX, sa.ACCOUNT_TOTAL_MAX
sa.ACCOUNT_FILE_MAX = 4000
before = set((STAGE / "accounts" / "lan").iterdir())
_real_save, _saves = main._save_upload_stream, []


async def _counting_save(*a, **kw):
    _saves.append(a)
    return await _real_save(*a, **kw)


main._save_upload_stream = _counting_save
r = lan_cl.post("/upload", files={"file": ("big.bin", b"x" * 8000)})
check("2. an account's file over the cap is refused before its body is read",
      r.status_code == 413 and r.json().get("blocked") == "file_too_large" and not _saves
      and set((STAGE / "accounts" / "lan").iterdir()) == before, (r.text[:200], len(_saves)))


def _chunks():
    yield b"--x\r\nContent-Disposition: form-data; name=\"file\"; filename=\"c.txt\"\r\n\r\n"
    yield b"y" * 100
    yield b"\r\n--x--\r\n"


r = lan_cl.post("/upload", content=_chunks(), headers={"content-type": "multipart/form-data; boundary=x"})
check("2. an account's upload with no Content-Length (chunked) is refused",
      r.status_code == 411 and r.json().get("blocked") == "length_required" and not _saves, (r.status_code, r.text[:200]))
r = lan_cl.post("/upload", content=b"--x--\r\n", headers={"content-type": "multipart/form-data; boundary=x",
                                                          "transfer-encoding": "chunked"})
check("2. ... and so is one that names a Transfer-Encoding", r.status_code == 411, (r.status_code, r.text[:200]))
main._save_upload_stream = _real_save
r = owner_cl.post("/upload", files={"file": ("big.bin", b"x" * 8000)})
check("2. the owner's upload has no cap, as before", r.status_code == 200 and r.json().get("ok"), r.text[:200])
sa.ACCOUNT_FILE_MAX = _file_max
sa.ACCOUNT_TOTAL_MAX = max(sa.used(STAGE, "lan"), sa.used(STAGE, "minh")) + 400
r = lan_cl.post("/upload", files={"file": ("more.txt", b"y" * 500)})
check("2. an account past its total is refused", r.status_code == 413 and r.json().get("blocked") == "quota_full",
      r.text[:200])
r = minh_cl.post("/upload", files={"file": ("minh2.txt", b"z" * 5)})
check("2. ... while another account still uploads", r.status_code == 200 and r.json().get("ok"), r.text[:200])
sa.ACCOUNT_TOTAL_MAX = _total_max

# Many uploads sent at once: each is held against the account's total while in flight.
import httpx  # noqa: E402


async def _parallel(n, size):
    jar = {"javis_session": c.new_session("", "", user="minh")}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://localhost",
                                 cookies=jar, headers=_LOCAL) as ac:
        return await asyncio.gather(*(ac.post("/upload", files={"file": (f"p{i}.bin", b"p" * size)})
                                      for i in range(n)))


sa.ACCOUNT_TOTAL_MAX = sa.used(STAGE, "minh") + 6000
rs = asyncio.run(_parallel(20, 2000))
codes = sorted(r.status_code for r in rs)
check("2. uploads sent at once cannot each use the same free room",
      codes.count(200) <= 2 and sa.used(STAGE, "minh") <= sa.ACCOUNT_TOTAL_MAX, codes)
check("2. nothing stays held once they are over", sa.reserved("minh") == 0, sa.reserved("minh"))
sa.ACCOUNT_TOTAL_MAX = _total_max


class _Body:
    def __init__(self, data):
        self.data, self.at = data, 0

    async def read(self, n):
        part = self.data[self.at:self.at + n]
        self.at += n
        return part


cut = STAGE / "accounts" / "lan" / "cut.bin"
body = _Body(b"x" * 50000)
try:
    asyncio.run(main._save_upload_stream(body, str(cut), chunk=1000, limit=3000))
    cut_err = ""
except ValueError as e:
    cut_err = str(e)
check("2. a body longer than its declared size stops at the cap and leaves nothing",
      cut_err == "file_too_large" and not cut.exists() and body.at <= 3000 + 1000, (cut_err, body.at))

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


def bot_turn(fn):
    turn = turn_context.make("chatbot", session_id="bot-1", chat_id="bot-1")    # a customer bot's: no account
    tok = turn_context.bind(turn)
    try:
        return fn()
    finally:
        turn_context.reset(tok)


_bt, bot_route = bot_turn(lambda: asyncio.run(mcp_hub.discover_all("full", vault_root=str(work), for_bot=True)))
r = bot_turn(lambda: asyncio.run(bot_route["javis_read_file"]["call"]({"path": str(owner_file)})))
check("3. a customer bot's turn reads no upload, as before", "owner secret" not in str(r), r)
r = bot_turn(lambda: asyncio.run(bot_route["javis_read_file"]["call"]({"path": str(lan_file)})))
check("3. ... not an account's either", "lan text" not in str(r), r)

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
