"""The large copy of an uploaded avatar, for the zoom view in the agent and team settings (2026-12-05).

    python tests/run.py avatar_full_copy      (no network)

The avatar itself is a 256px square crop. The browser now also sends the whole picture (`full`, at most 2048px on its
long side, redrawn so no EXIF), kept under the avatar's own name in `avatars/full/` and read at `/avatars/full/<name>`.
This file guards:
  1. `save_full` takes only real pictures under its byte cap, for an avatar the store holds; the first copy stays.
  2. `full_path` answers only for a valid avatar name with a copy; an avatar uploaded before has none.
  3. The upload route keeps the copy, and a bad or oversize copy never fails the avatar upload.
  4. The read route serves the copy with the same cache and nosniff headers, 404 for an old avatar or a strange name.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import io
import os
import sys
import tempfile

_state = tempfile.mkdtemp(prefix="javis-avatar-full-")
os.environ["JAVIS_STATE_DIR"] = _state
os.environ["BRAINS_DIR"] = os.path.join(_state, "brains")
os.environ["JAVIS_SESSIONS_DB"] = os.path.join(_state, "sessions.db")
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import avatar_upload  # noqa: E402

assert str(avatar_upload.DIR).startswith(_state), avatar_upload.DIR

_fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra) + "]") if extra and not cond else ""))
    if not cond:
        _fails.append(name)


SMALL = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x01" * 64
BIG = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x02" * 4096
BIG_JPG = b"\xff\xd8\xff\xe0" + b"\x03" * 4096
OLD = b"\x89PNG\r\n\x1a\n" + b"\x04" * 64

# ---- 1 + 2. The store
name = avatar_upload.luu(SMALL)
check("an avatar without a large copy has none", avatar_upload.full_path(name) is None)
check("save_full keeps the copy of a saved avatar", avatar_upload.save_full(name, BIG) is True)
p = avatar_upload.full_path(name)
check("the copy sits in avatars/full under the avatar's hash, with its own type",
      p is not None and p.parent == avatar_upload.FULL_DIR and p.name == name.split(".")[0] + ".webp"
      and p.read_bytes() == BIG, p)
check("the avatar itself is untouched", avatar_upload.duong_dan(name).read_bytes() == SMALL)
check("the first copy stays: a second one is accepted but not written",
      avatar_upload.save_full(name, BIG_JPG) is True and avatar_upload.full_path(name).read_bytes() == BIG
      and not (avatar_upload.FULL_DIR / (name.split(".")[0] + ".jpg")).exists())
other = avatar_upload.luu(b"\xff\xd8\xff\xe0" + b"\x05" * 64)
check("a copy may differ in type from its avatar (JPEG where the browser cannot write WEBP)",
      avatar_upload.save_full(other, BIG_JPG) and avatar_upload.full_path(other).name.endswith(".jpg"))
check("CANARY: no copy for an avatar the store does not hold",
      avatar_upload.save_full("a" * 20 + ".png", BIG) is False and not any(avatar_upload.FULL_DIR.glob("aaaa*")))
check("CANARY: an SVG or HTML copy is refused (it could run script)",
      avatar_upload.save_full(avatar_upload.luu(OLD), b"<svg onload=alert(1)>") is False
      and avatar_upload.save_full(avatar_upload.luu(OLD), b"<html><script>") is False
      and avatar_upload.full_path(avatar_upload.luu(OLD)) is None)
check("an empty or oversize copy is refused",
      avatar_upload.save_full(avatar_upload.luu(OLD), b"") is False
      and avatar_upload.save_full(avatar_upload.luu(OLD), b"\x89PNG\r\n\x1a\n" + b"\x00" * avatar_upload.FULL_MAX_BYTES)
      is False)
check("full_path refuses strange names, path tricks included",
      not any(avatar_upload.full_path(x) for x in ("../settings.json", name.upper(), name + "/..", "full/" + name,
                                                   None, 5, "")))

# ---- 3 + 4. The routes on a bare app (no background jobs or engines of the real app)
import main  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

app = FastAPI()
app.post("/avatars/upload")(main.avatar_upload_post)
app.get("/avatars/full/{name}")(main.avatar_full_get)
app.get("/avatars/{name}")(main.avatar_get)
c = TestClient(app)

NEW_SMALL = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x06" * 64
NEW_BIG = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x07" * 8192
r = c.post("/avatars/upload", files={"file": ("avatar.webp", io.BytesIO(NEW_SMALL), "image/webp"),
                                     "full": ("full.webp", io.BytesIO(NEW_BIG), "image/webp")})
j = r.json()
check("upload with a large copy: the avatar name, and full=true", r.status_code == 200 and j.get("ok")
      and j.get("full") is True and j.get("image", "").endswith(".webp"), j)
g = c.get("/avatars/full/" + j.get("image", "x"))
check("read the copy: its bytes, an image type, long cache, nosniff",
      g.status_code == 200 and g.content == NEW_BIG and g.headers.get("content-type", "").startswith("image/")
      and "immutable" in g.headers.get("cache-control", "") and g.headers.get("x-content-type-options") == "nosniff",
      g.headers)
check("the avatar route still serves the small square", c.get("/avatars/" + j["image"]).content == NEW_SMALL)

r = c.post("/avatars/upload", files={"file": ("avatar.webp", io.BytesIO(SMALL + b"x"), "image/webp")})
j2 = r.json()
check("an old browser that sends no copy still uploads (full=false)", r.status_code == 200 and j2.get("ok")
      and j2.get("full") is False, j2)
check("an avatar with no copy reads 404 at the full route", c.get("/avatars/full/" + j2["image"]).status_code == 404)

for label, data in (("an SVG copy", b"<svg onload=alert(1)>"),
                    ("an oversize copy", b"\x89PNG\r\n\x1a\n" + b"\x00" * (avatar_upload.FULL_MAX_BYTES + 1))):
    r = c.post("/avatars/upload", files={"file": ("avatar.webp", io.BytesIO(SMALL + label.encode()), "image/webp"),
                                         "full": ("full.png", io.BytesIO(data), "image/png")})
    jj = r.json()
    check(label + " never fails the avatar upload, it is only dropped", r.status_code == 200 and jj.get("ok")
          and jj.get("full") is False and c.get("/avatars/full/" + jj["image"]).status_code == 404, jj)
_real_write = avatar_upload._write_atomic
def _disk_full(dest, data):
    if os.path.basename(os.path.dirname(str(dest))) == "full":
        raise OSError(28, "No space left on device")
    return _real_write(dest, data)
avatar_upload._write_atomic = _disk_full
try:
    r = c.post("/avatars/upload", files={"file": ("avatar.webp", io.BytesIO(SMALL + b"disk"), "image/webp"),
                                         "full": ("full.webp", io.BytesIO(NEW_BIG + b"disk"), "image/webp")})
    jd = r.json() if r.status_code == 200 else {}
    check("CANARY: a disk that cannot hold the large copy still saves the avatar (full=false)",
          r.status_code == 200 and jd.get("ok") and jd.get("full") is False
          and c.get("/avatars/" + jd.get("image", "x")).status_code == 200, (r.status_code, r.text[:200]))
finally:
    avatar_upload._write_atomic = _real_write
check("a strange name reads 404 at the full route", c.get("/avatars/full/settings.json").status_code == 404
      and c.get("/avatars/full/" + "f" * 20 + ".png").status_code == 404)

check("no em or en dash in this file", not any(ch in open(__file__, encoding="utf-8").read() for ch in (chr(0x2014), chr(0x2013))))

print()
if _fails:
    print(f"{len(_fails)} FAIL: " + ", ".join(_fails))
    sys.exit(1)
print("ALL PASS")
