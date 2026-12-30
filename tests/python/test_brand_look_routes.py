"""A pack's own logo and icons on the real routes (server/brand_look.py through main.py and ctx.register_brand).

    python tests/run.py brand_look_routes

- With no pack, or while it says no, every icon address and the page answer byte for byte as before.
- While it is on, the sign-in page, the tab, the menu and the home-screen icons show the pack's pictures with no sign-in.
- A logo the owner uploaded and the mascot's own picture win. Only a bundled plugin or an installed pack may do this.
- A company's own logo from the pack's data folder outranks the logo of the Settings page, which waits untouched; the
  Settings page then says where to change it. It is on the page where staff set their password too.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import re
import tempfile
from pathlib import Path

state = tempfile.mkdtemp(prefix="javis-brand-look-routes-")
os.environ["JAVIS_STATE_DIR"] = state
os.environ["BRAINS_DIR"] = str(Path(state) / "brains")
os.environ["JAVIS_SESSIONS_DB"] = str(Path(state) / "sessions.db")

import main            # noqa: E402
import avatar_upload   # noqa: E402
import brand_look      # noqa: E402
import config as cfgmod  # noqa: E402
import plugins_host    # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {detail}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


client = TestClient(main.app, base_url="http://localhost")
PNG = b"\x89PNG\r\n\x1a\n"
DASH = main.DASHBOARD_PATH
ADDRESSES = ("/brand-logo", "/brand-icon", "/favicon.ico", "/pet-icon", "/static/logo.svg", "/static/icon-192.png",
             "/static/icon-512.png", "/static/icon-maskable-192.png?v=2", "/static/manifest.json?v=7")


def snapshot():
    """Every icon address as anyone sees it, signed in or not, and the page without its clock."""
    out = {a: (r.status_code, r.headers["content-type"], r.content) for a in ADDRESSES for r in (client.get(a),)}
    out["/"] = re.sub(r'"up": \d+', '"up": 0', client.get("/").text)
    return out


plugin = Path(state) / "plugin"
(plugin / "brand").mkdir(parents=True)
for name in brand_look.PICTURES:
    (plugin / "brand" / name).write_bytes(b'<svg xmlns="x"/>' if name.endswith(".svg") else PNG + name.encode())
STAR = {"sun": ["#FBB03B", "#FFD595"], "moon": ["#FBBB4F", "#FFD9A0"]}
on = {"now": False}

before = snapshot()
check("the default tab icon and logo", before["/brand-icon"][2] == (DASH / "tab-icon.png").read_bytes()
      and before["/brand-logo"][2] == (DASH / "logo.png").read_bytes())

for source in ("user", "vault"):
    try:
        plugins_host.PluginContext("biz", source, plugin, None).register_brand("brand", lambda: True, STAR)
        check(f"refused for a plugin from {source}", False)
    except PermissionError:
        check(f"refused for a plugin from {source}", brand_look.current() is None)

ctx = plugins_host.PluginContext("biz", "pack", plugin, None)
ctx.register_brand("brand", lambda: on["now"], STAR)
check("registered but off: byte for byte as before", snapshot() == before)

on["now"] = True
key = brand_look.current().key
for address, name in (("/brand-logo", "logo.svg"), ("/brand-icon", "tab-icon.png"), ("/favicon.ico", "tab-icon.png"),
                      ("/pet-icon", "tab-icon.png"), ("/static/logo.svg", "logo.svg"),
                      ("/static/icon-192.png", "icon-192.png"), (f"/static/icon-512.png?v={key}.3", "icon-512.png")):
    r = client.get(address)
    check(f"on: {address} is the pack's {name}", r.status_code == 200 and r.content == (plugin / "brand" / name).read_bytes(),
          r.status_code)
check("on: the logo is served as an SVG", client.get("/brand-logo").headers["content-type"].startswith("image/svg+xml"))
check("on: a picture asked with no stamp is asked again next time",
      client.get("/static/logo.svg").headers.get("cache-control") == "no-cache")
check("on: a default address stays the default picture",
      client.get("/static/icon-maskable-192.png?v=1").content == (DASH / "icon-maskable-192.png").read_bytes())
page = client.get("/").text
ver = main._app_version()
check("on: tab icon link", f'<link rel="icon" href="/brand-icon?v={ver}.{key}">' in page)
check("on: logo in the menu and at sign-in", page.count(f'src="/brand-logo?v={ver}.{key}"') >= 4 and 'src="/brand-logo"' not in page)
check("on: iPhone icon link", f'<link rel="apple-touch-icon" href="/static/icon-maskable-192.png?v={ver}.{key}">' in page)
m = re.search(r'href="(/static/manifest\.json\?v=[\w.]+)"', page)
icons = client.get(m.group(1)).json()["icons"]
check("on: the installed app's icons", key in m.group(1)
      and all(client.get(i["src"]).content.startswith(PNG + b"icon-") for i in icons), icons)
check("on: the mascot's colours", "window.JAVIS_BRAND_STAR=" + json.dumps(STAR) in page)

# The mascot's own picture, then a logo of the owner's.
picture = PNG + b"\x00" * 64
stored = avatar_upload.luu(picture)
settings = cfgmod.read_settings()
settings.setdefault("dashboard", {})["pet"] = {"image": stored, "favicon": True}
cfgmod.write_settings(settings)
page = client.get("/").text
check("the mascot's own picture wins on the tab", client.get("/brand-icon").content == picture
      and client.get("/favicon.ico").content == picture and f'<link rel="icon" href="/pet-icon?v={stored.split(".")[0]}">' in page
      and f'<link rel="apple-touch-icon" href="/pet-icon?v={stored.split(".")[0]}">' in page)
settings["dashboard"]["pet"] = {}
cfgmod.BRANDING_DIR.mkdir(parents=True, exist_ok=True)
(cfgmod.BRANDING_DIR / "logo.png").write_bytes(PNG + b"own")
settings["branding"] = {"logo_ext": ".png"}
cfgmod.write_settings(settings)
page = client.get("/").text
check("a logo of the owner's wins everywhere it did", all(client.get(a).content == PNG + b"own"
      for a in ("/brand-logo", "/brand-icon", "/favicon.ico", "/pet-icon"))
      and f'<link rel="apple-touch-icon" href="/brand-logo?v={ver}.{key}">' in page)

# A company's own logo, over that uploaded one.
def png(w, h, tail):
    return PNG + b"\x00\x00\x00\rIHDR" + w.to_bytes(4, "big") + h.to_bytes(4, "big") + tail


folder = ctx.data_dir / "logo"
folder.mkdir(parents=True)
for name in ("logo.png", *brand_look.PICTURES[1:]):
    (folder / name).write_bytes(png(300 if name == "logo.png" else 8, 100 if name == "logo.png" else 8, name.encode()))
ctx.register_brand("logo", lambda: on["now"], STAR, own={"vi": "trang Nhân viên", "en": "the Staff page"})
own_key = brand_look.current().key
for address, name in (("/brand-logo", "logo.png"), ("/static/logo.svg", "logo.png"), ("/brand-icon", "tab-icon.png"),
                      ("/favicon.ico", "tab-icon.png"), ("/pet-icon", "tab-icon.png"), ("/static/icon-192.png", "icon-192.png")):
    r = client.get(address)
    check(f"own: {address} is the company's {name}", r.content == (folder / name).read_bytes()
          and r.headers["content-type"] == "image/png", r.headers["content-type"])
page = client.get("/").text
check("own: the page asks for it anew and gives it room", f'src="/brand-logo?v={ver}.{own_key}"' in page
      and "window.JAVIS_OWN_LOGO=1" in page and brand_look.WIDE_CSS in page
      and f'<link rel="apple-touch-icon" href="/static/icon-maskable-192.png?v={ver}.{own_key}">' in page)
check("own: Settings reads it as a custom image", client.get("/settings").json()["branding"]["logo_ext"] == ".png")
invite = client.get("/invite").text
check("own: the set-password page too", f"/brand-icon?v={ver}.{own_key}" in invite and brand_look.WIDE_CSS in invite)
for r in (client.post("/branding/logo", files={"file": ("a.png", PNG + b"new", "image/png")}), client.post("/branding/logo/reset")):
    check("own: Settings refuses to change what nobody would see, and says where to go", r.status_code == 409
          and ("trang Nhân viên" in r.json()["error"] or "the Staff page" in r.json()["error"]), r.text)
check("own: the uploaded logo is untouched", (cfgmod.BRANDING_DIR / "logo.png").read_bytes() == PNG + b"own")
on["now"] = False
check("own: the pack says no: the uploaded logo is back, and Settings takes changes", client.get("/brand-logo").content == PNG + b"own"
      and client.post("/branding/logo/reset").json() == {"ok": True})
on["now"] = True
ctx.register_brand("brand", lambda: on["now"], STAR)
check("own: back to the pack's look", client.get("/brand-logo").content == (plugin / "brand" / "logo.svg").read_bytes()
      and "JAVIS_OWN_LOGO" not in client.get("/").text and len(ctx._on_unload) == 1)
settings["branding"] = {}
cfgmod.write_settings(settings)

for fn in reversed(ctx._on_unload):
    fn()
check("the pack turned off: byte for byte as before", snapshot() == before)

if _fails:
    print(f"\nFAILED: {_fails}")
    raise SystemExit(1)
print("\nALL OK")
