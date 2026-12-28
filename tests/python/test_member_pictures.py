"""An account that is not the owner sees the pictures of a brain it may read, and nothing else of /files/raw (#2763).

    python tests/run.py member_pictures

An answer shows a picture as `![](attachments/x.png)` and the page asks GET /files/raw for it. That route was the owner's
alone, so every such picture was a "not available" box in an invited account's chat. Contract:
1. A picture of a brain the account was granted is served, by the path the answer writes, and the grant is asked each time.
2. Not a picture, not that brain, one of the owner's private folders, a dot folder, a path or a link that leads out: refused.
   A closed brain, a closed picture and a missing one answer the same.
3. The owner's route is as it was, and nobody signed in gets nothing.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import sys
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-member-pic-")).resolve()
WORK, SECRET = _TMP / "brains" / "Work", _TMP / "brains" / "Secret"
os.environ["JAVIS_STATE_DIR"] = str(_TMP / "state")
os.environ["BRAINS_DIR"] = str(_TMP / "brains")
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 16
for rel in ("attachments/a.png", "exports/Ảnh mới.JPG", "inbox/khach/customer.png", "memory/conversations/c.png",
            ".git/x.png", "notes/note.md", "exports/page.html", "exports/draw.svg", "exports/report.pdf"):
    f = WORK / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(PNG)
(SECRET / "attachments").mkdir(parents=True)
(SECRET / "attachments" / "s.png").write_bytes(PNG)
(_TMP / "outside.png").write_bytes(PNG)

from fastapi.testclient import TestClient      # noqa: E402
import access           # noqa: E402
import accounts         # noqa: E402
import config as c      # noqa: E402
import main             # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {detail}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau123")))}
c.write_settings(cfg)
accounts.create("lan", "Lan")
GRANTED = {"Work"}
access.set_provider(lambda q: q.get("need") == "member" and (q.get("kind") != "brain" or q.get("brain") in GRANTED), "test")


def client(user=None):
    cl = TestClient(main.app)
    if user is not None:
        cl.cookies.set("javis_session", c.new_session("", "", **({"user": user} if user != "owner" else {})))
    return cl


lan, owner, anon = client("lan"), client("owner"), client()
get = lambda cl, path, brain=WORK, **more: cl.get("/files/raw", params={"brain": str(brain), "path": path, **more})   # noqa: E731

# 1.
r = get(lan, "attachments/a.png")
check("1. a picture of a granted brain", r.status_code == 200 and r.content == PNG and r.headers["content-type"] == "image/png", r.text[:200])
check("1. it is asked for again each time", "no-cache" in r.headers.get("cache-control", ""), r.headers.get("cache-control"))
check("1. an accented name, a capital extension", get(lan, "exports/Ảnh mới.JPG").status_code == 200)
check("1. with a version of the message", get(lan, "attachments/a.png", v="3").status_code == 200)
check("1. saved with dl=1", get(lan, "attachments/a.png", dl=1).headers.get("content-disposition", "").startswith("attachment"))

# 2.
missing = get(lan, "attachments/none.png")
check("2. a missing picture", missing.status_code == 404)
for rel in ("inbox/khach/customer.png", "Inbox/khach/customer.png", "memory/conversations/c.png", ".git/x.png", "notes/note.md",
            "exports/page.html", "exports/draw.svg", "exports/report.pdf", "attachments", "../Secret/attachments/s.png",
            "../../outside.png", str(SECRET / "attachments" / "s.png"), str(_TMP / "outside.png"), "a\x00.png"):
    r = get(lan, rel)
    check(f"2. refused like a missing one: {rel.replace(str(_TMP), '')!r}", (r.status_code, r.text) == (404, missing.text), (r.status_code, r.text[:200]))
r = get(lan, "attachments/s.png", brain=SECRET)
check("2. a brain not granted", (r.status_code, r.text) == (404, missing.text), r.text)
check("2. a folder that is no brain", get(lan, "outside.png", brain=_TMP).status_code == 404)
if os.name != "nt":
    (WORK / "attachments" / "link.png").symlink_to(_TMP / "outside.png")
    (WORK / "attachments" / "customer.png").symlink_to(WORK / "inbox" / "khach" / "customer.png")
    check("2. a link that leads out", get(lan, "attachments/link.png").status_code == 404)
    check("2. a link into a private folder", get(lan, "attachments/customer.png").status_code == 404)
GRANTED.clear()
check("2. a brain taken back", get(lan, "attachments/a.png").status_code == 404)
GRANTED.add("Work")
accounts.set_status("lan", accounts.LOCKED)
check("2. a locked account", get(client("lan"), "attachments/a.png").status_code in (401, 403))
accounts.set_status("lan", accounts.ACTIVE)
lan = client("lan")          # locking ended its sign-in
check("2. unlocked, it sees them again", get(lan, "attachments/a.png").status_code == 200)

# 3.
check("3. the owner reads any file, as before", all(get(owner, p).status_code == 200 for p in
                                                    ("attachments/a.png", "inbox/khach/customer.png", "exports/report.pdf")))
check("3. nobody signed in", get(anon, "attachments/a.png", brain=WORK).status_code in (401, 403))
check("3. the file browser stays the owner's", lan.get("/files/list", params={"brain": str(WORK)}).status_code == 403
      and lan.get("/files/read", params={"brain": str(WORK), "path": "notes/note.md"}).status_code == 403)

print()
if _fails:
    print(f"{len(_fails)} FAILED: " + "; ".join(_fails))
    sys.exit(1)
print("ALL PASS")
