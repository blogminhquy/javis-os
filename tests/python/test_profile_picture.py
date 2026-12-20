"""Each signed-in person's own profile picture (2026-12-20, server/profile_picture.py).

    python tests/run.py profile_picture      (no network)

Contract, through the real app:
1. POST /me/avatar sets the CALLER's own picture, owner and member alike: a member's on its account record, the
   owner's in settings.json (`owner_profile.avatar`). Nothing in the request can name another account.
2. POST /me/avatar/remove clears only the caller's own picture.
3. Only PNG, JPEG, WEBP or GIF by their first bytes, never SVG or text, never empty, at most 512 KB.
4. A stored name is the avatar store's form and its file must be there: anything else is refused or read as none.
5. GET /accounts/{id}/avatar: the owner sees everyone's; a member its own, the owner's and those of people it shares
   an active team with; anything else is the same 404 as no picture. The whole store (GET /avatars/{name}) stays
   owner-only. With the current `v` the answer may be kept by the browser.
6. Signed out: 401. A provider that refuses the route: 403.
7. The page served to a person carries `me_avatar` when they have a picture; the owner's Teams page gets
   `author_avatar` on a person's message.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import re
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-profile-pic-"))
os.environ["JAVIS_STATE_DIR"] = str(_TMP / "state")
os.environ["BRAINS_DIR"] = str(_TMP / "brains")
os.environ["JAVIS_REQUIRE_LOGIN"] = "1"
(_TMP / "brains").mkdir(parents=True)

from fastapi.testclient import TestClient      # noqa: E402
import access           # noqa: E402
import accounts         # noqa: E402
import avatar_upload    # noqa: E402
import config as c      # noqa: E402
import identity         # noqa: E402
import main             # noqa: E402
import profile_picture  # noqa: E402
import team_people      # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {detail}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


cfg = c.read_settings()
cfg["auth"] = {"username": "admin", **dict(zip(("password_hash", "salt"), c.hash_password("matkhau123")))}
c.write_settings(cfg)
accounts.create("lan", "Lan")
accounts.create("minh", "Minh")
DENY = set()
access.set_provider(lambda q: not (q.get("kind") == "route" and q.get("path") in DENY), "test")


def client(user=None):
    cl = TestClient(main.app)
    if user is not None:
        cl.cookies.set("javis_session", c.new_session("", "", **({"user": user} if user != "owner" else {})))
    return cl


def webp(tag: bytes) -> bytes:
    return b"RIFF\x40\x00\x00\x00WEBPVP8 " + tag + b"\x00" * 40


def post_pic(cl, data, ctype="image/webp", url="/me/avatar"):
    return cl.post(url, content=data, headers={"Content-Type": ctype})


lan, minh, owner, anon = client("lan"), client("minh"), client("owner"), client()
LAN_PIC, OWNER_PIC = webp(b"lan"), webp(b"owner")

# 1. Setting one's own picture.
r = post_pic(lan, LAN_PIC)
j = r.json()
check("a member sets its own picture", r.status_code == 200 and j.get("ok") and avatar_upload.person_ok(j.get("avatar")), j)
check("the answer carries the address with the picture's hash",
      j.get("url") == f"/accounts/lan/avatar?v={j['avatar'].split('.')[0]}", j)
check("the name is on the account record", accounts.get("lan")["avatar"] == j["avatar"])
check("the record keeps it through a fresh read", (accounts.forget() or accounts.get("lan"))["avatar"] == j["avatar"])
lan_name = j["avatar"]
check("the stored file is the bytes as sent, in the people folder",
      (avatar_upload.PEOPLE_DIR / lan_name).read_bytes() == LAN_PIC and not (avatar_upload.DIR / lan_name).exists())

r = post_pic(owner, OWNER_PIC)
owner_name = r.json().get("avatar")
check("the owner sets its own picture", r.status_code == 200 and avatar_upload.person_ok(owner_name), r.text)
check("the owner's is kept in settings.json", (c.read_settings().get("owner_profile") or {}).get("avatar") == owner_name)
check("no account record is made for the owner", accounts.get("owner") is None)

# Nothing in the request names another account.
r = post_pic(lan, webp(b"lan-2"), url="/me/avatar?user_id=minh")
check("a user id in the query is ignored: lan's own picture changes", r.status_code == 200
      and accounts.get("lan")["avatar"] == r.json()["avatar"])
check("and minh still has none", accounts.get("minh")["avatar"] == "" and profile_picture.current("minh") == "")
lan_name = accounts.get("lan")["avatar"]
r = lan.post("/me/avatar/remove?user_id=owner")
check("removing clears only the caller's picture", r.status_code == 200 and accounts.get("lan")["avatar"] == ""
      and profile_picture.current("owner") == owner_name, r.text)
check("the removed picture's file is deleted (nobody else uses it)", not (avatar_upload.PEOPLE_DIR / lan_name).exists())
r = post_pic(lan, LAN_PIC)
lan_name = r.json()["avatar"]

# 1b. The disk: one file per person, a shared picture kept while someone still uses it, a daily cap.
people_files = lambda: sorted(p.name for p in avatar_upload.PEOPLE_DIR.iterdir())  # noqa: E731
for i in range(5):
    post_pic(minh, webp(b"minh-%d" % i))
minh_name = accounts.get("minh")["avatar"]
check("repeated uploads by one member leave one file for it", people_files() == sorted({lan_name, owner_name, minh_name}),
      people_files())
r = post_pic(minh, LAN_PIC)
check("the same picture as lan's is the same file", r.json()["avatar"] == lan_name and minh_name not in people_files())
minh.post("/me/avatar/remove")
check("minh dropping it keeps the file while lan still uses it", (avatar_upload.PEOPLE_DIR / lan_name).is_file()
      and accounts.get("lan")["avatar"] == lan_name)
post_pic(minh, LAN_PIC)
accounts.forget()
store_before = accounts.path().read_text(encoding="utf-8")
accounts.path().write_text("{not json", encoding="utf-8")
accounts.forget()
profile_picture.drop_if_unused(lan_name)
check("nothing is deleted while the account store cannot be read", (avatar_upload.PEOPLE_DIR / lan_name).is_file())
accounts.path().write_text(store_before, encoding="utf-8")
accounts.forget()
orig_store = profile_picture._store


def broken_store(uid, name):
    raise RuntimeError("disk full")


profile_picture._store = broken_store
try:
    profile_picture.save("minh", webp(b"never-stored"))
except RuntimeError:
    pass
profile_picture._store = orig_store
check("a file written for a change that was not stored is dropped", people_files() == sorted({lan_name, owner_name}),
      people_files())
check("and minh keeps the picture it had", accounts.get("minh")["avatar"] == lan_name)
minh.post("/me/avatar/remove")
profile_picture._changes.clear()
codes = [post_pic(minh, webp(b"churn-%d" % i)).status_code for i in range(profile_picture.CHANGES_PER_DAY + 1)]
r = post_pic(minh, webp(b"one-more"))
check("changes are capped per day: 429 with a message", codes[:-1] == [200] * profile_picture.CHANGES_PER_DAY
      and codes[-1] == 429 and r.status_code == 429 and r.json().get("code") == "too_many" and r.json().get("error"), codes)
check("removing is a change too", minh.post("/me/avatar/remove").status_code == 429)
check("the cap is per account: lan still changes", post_pic(lan, webp(b"lan-again")).status_code == 200)
check("churning left one file for minh", len(people_files()) == 3, people_files())
profile_picture._changes.clear()
minh.post("/me/avatar/remove")
post_pic(lan, LAN_PIC)
check("lan's previous file went when lan changed back", people_files() == sorted({lan_name, owner_name}), people_files())

# 3. What is accepted.
svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
r = post_pic(lan, svg, "image/svg+xml")
check("SVG is refused", r.status_code == 400 and r.json().get("code") == "avatar_type", r.text)
r = post_pic(lan, b"just some text", "image/png")
check("text with an image type is refused (the bytes decide)", r.status_code == 400 and r.json().get("code") == "avatar_type")
r = post_pic(lan, b"")
check("an empty body is refused", r.status_code == 400 and r.json().get("code") == "avatar_empty", r.text)
big = webp(b"big") + b"\x00" * (profile_picture.MAX_BYTES + 10)
r = post_pic(lan, big)
check("over 512 KB is refused", r.status_code == 413 and r.json().get("code") == "avatar_too_big", r.text)
check("a refused upload leaves the picture as it was", accounts.get("lan")["avatar"] == lan_name)
png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40
r = post_pic(minh, png, "image/png")
check("a PNG is taken as well (a browser without a WebP encoder)", r.status_code == 200 and r.json()["avatar"].endswith(".png"))
minh.post("/me/avatar/remove")

# 4. Name validation.
for bad in ("../../settings.json", "abc.webp", "0" * 20 + ".svg", "f" * 20 + ".webp", "people/" + lan_name):
    try:
        accounts.set_avatar("lan", bad)
        check(f"set_avatar refuses {bad!r}", False)
    except accounts.AccountError as e:
        check(f"set_avatar refuses {bad!r}", e.code == "bad_avatar")
store = json.loads(accounts.path().read_text(encoding="utf-8"))
for rec in store["accounts"]:
    if rec["id"] == "minh":
        rec["avatar"] = "../../../etc/passwd"
accounts.path().write_text(json.dumps(store), encoding="utf-8")
accounts.forget()
check("a stray name in the file reads as no picture", accounts.get("minh")["avatar"] == "")
check("lan's picture survives the hand edit", accounts.get("lan")["avatar"] == lan_name)
c.update_settings({"owner_profile": {"avatar": "0123456789abcdef0123.webp"}})
check("an owner name whose file is gone reads as none", profile_picture.current("owner") == "")
for odd in ("a string", ["a", "list"], 7, {"avatar": ["x"]}):
    cfg2 = c.read_settings()
    cfg2["owner_profile"] = odd
    c.write_settings(cfg2)
    check(f"an owner_profile of {odd!r} reads as no picture", profile_picture.current("owner") == ""
          and owner.get("/accounts/owner/avatar").status_code == 404)
cfg2 = c.read_settings()
cfg2["owner_profile"] = {"avatar": owner_name}
c.write_settings(cfg2)

# 5. Who sees whose.
r = lan.get(f"/accounts/lan/avatar?v={lan_name.split('.')[0]}")
check("a member sees its own picture", r.status_code == 200 and r.content == LAN_PIC)
check("with the current hash it may be kept", "immutable" in r.headers.get("cache-control", ""))
check("served as a picture only", r.headers.get("x-content-type-options") == "nosniff")
r = lan.get("/accounts/lan/avatar")
check("without the hash it is checked again", r.status_code == 200 and "no-cache" in r.headers.get("cache-control", ""))
check("a member sees the owner's picture", minh.get("/accounts/owner/avatar").content == OWNER_PIC)
check("the owner sees a member's picture", owner.get("/accounts/lan/avatar").content == LAN_PIC)
r = minh.get("/accounts/lan/avatar")
check("a member does not see another member it shares no team with", r.status_code == 404, r.status_code)
check("which reads exactly like a person with no picture",
      r.json() == lan.get("/accounts/minh/avatar").json() == minh.get("/accounts/nobody-here/avatar").json())
check("an id that is not one is 404", owner.get("/accounts/LAN/avatar").status_code == 404)
check("the whole store stays owner-only for a member", lan.get(f"/avatars/{lan_name}").status_code == 403)
check("and person pictures are not in it: /avatars/ never serves the people folder",
      owner.get(f"/avatars/{lan_name}").status_code == 404 and owner.get(f"/avatars/people/{lan_name}").status_code == 404)

lan_p, minh_p = identity.user("lan", "session"), identity.user("minh", "session")
check("may_see: shared team opens a picture", profile_picture.may_see(minh_p, "lan", lambda a, b: (a, b) == ("minh", "lan")))
check("may_see: and only the pair it names", not profile_picture.may_see(lan_p, "minh", lambda a, b: (a, b) == ("minh", "lan")))
check("may_see: nobody sees nothing", not profile_picture.may_see(identity.NOBODY, "owner"))
check("may_see: a broken team check is a no", not profile_picture.may_see(minh_p, "lan", lambda a, b: 1 / 0))
accounts.set_status("minh", accounts.LOCKED)
check("may_see: a locked account sees nothing", not profile_picture.may_see(minh_p, "owner"))
try:
    profile_picture.save("minh", webp(b"locked"))
    check("a locked account cannot set a picture", False)
except ValueError as e:
    check("a locked account cannot set a picture", str(e) == "no_account")
accounts.set_status("minh", accounts.ACTIVE)
minh = client("minh")

# 6. Signed out, refused by the provider.
check("signed out: 401", post_pic(anon, LAN_PIC).status_code == 401 and anon.get("/accounts/owner/avatar").status_code == 401)
DENY.add("/me/avatar")
check("a provider that refuses the route: 403", post_pic(lan, LAN_PIC).status_code == 403)
DENY.clear()
table = json.loads((SERVER / "route_access.json").read_text(encoding="utf-8"))
check("the three routes are class member", all(table.get(k) == "member" for k in
      ("POST /me/avatar", "POST /me/avatar/remove", "GET /accounts/{user_id}/avatar")))

# 7. Where the picture shows.
page = lan.get("/").text
fresh = json.loads(re.search(r'<script id="javis-fresh" type="application/json">(.*?)</script>', page, re.S).group(1))
check("a member's page carries its own picture address", fresh.get("me_avatar") == profile_picture.url("lan"), fresh)
fresh_m = json.loads(re.search(r'<script id="javis-fresh" type="application/json">(.*?)</script>', minh.get("/").text,
                               re.S).group(1))
check("a person with no picture gets no key", "me_avatar" not in fresh_m, fresh_m)
check("the owner's Teams page gets a person's picture", team_people.avatar_url("lan") == profile_picture.url("lan"))
check("and nothing for a person without one", team_people.avatar_url("minh") == "")

# Removing an account takes its picture name with it; a new account of the same id starts with none.
post_pic(minh, OWNER_PIC)
accounts.remove("lan")
check("removing an account deletes its picture file", not (avatar_upload.PEOPLE_DIR / lan_name).exists())
accounts.remove("minh")
check("but not one the owner still uses", (avatar_upload.PEOPLE_DIR / owner_name).is_file()
      and owner.get("/accounts/owner/avatar").status_code == 200)
accounts.create("lan", "Lan 2")
check("a new account with a removed one's id has no picture", accounts.get("lan")["avatar"] == ""
      and owner.get("/accounts/lan/avatar").status_code == 404)

print("ALL OK" if not _fails else f"{len(_fails)} FAILED: {_fails}")
raise SystemExit(1 if _fails else 0)
