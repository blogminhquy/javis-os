"""A pack's own logo and icons (server/brand_look.py), without the web server.

    python tests/run.py brand_look

1. What a pack may register: a folder of its own, known names, real pictures, two colours per theme.
2. Nothing registered, `active()` saying no, or failing: every question answers "the default".
3. While it is on: the pictures, the manifest's icon addresses, the page's links; a default address stamped `?v=` stays
   the default picture's own.
4. A company's own logo (`own`): all six pictures from the plugin's data folder, the logo a PNG of any shape. It takes the
   place of the pack's default look, the page gives a wide one room, and going back brings the default look again.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import tempfile
from pathlib import Path

import brand_look  # noqa: E402

_fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  {detail}" if detail and not cond else ""))
    if not cond:
        _fails.append(name)


PNG = b"\x89PNG\r\n\x1a\n"
plugin = Path(tempfile.mkdtemp(prefix="javis-brand-look-")) / "biz"
brand = plugin / "brand"
brand.mkdir(parents=True)
for name in brand_look.PICTURES:
    (brand / name).write_bytes(b'<svg xmlns="x"/>' if name.endswith(".svg") else PNG + name.encode())
STAR = {"sun": ["#FBB03B", "#FFD595"], "moon": ["#FBBB4F", "#FFD9A0"]}
on = {"now": True}


def active():
    if on["now"] is None:
        raise RuntimeError("licence file unreadable")
    return on["now"]


# ---- 1. what may be registered ----
def refused(why, *args):
    try:
        brand_look.register("biz", plugin, *args)
        check(f"1. refused: {why}", False)
    except ValueError:
        check(f"1. refused: {why}", brand_look.current() is None)


refused("a folder outside the plugin", "../biz2", active)
refused("the plugin folder itself", "", active)
refused("a folder with none of the names", "empty", active)
refused("active that cannot be asked", "brand", True)
refused("one colour only", "brand", active, {"sun": ["#FBB03B"], "moon": STAR["moon"]})
refused("a colour that is not #rrggbb", "brand", active, {"sun": ["red", "#FFD595"], "moon": STAR["moon"]})
(plugin / "bad").mkdir()
(plugin / "bad" / "icon-192.png").write_bytes(b"<html>")
refused("a .png that is not a picture", "bad", active)
(plugin / "bad" / "icon-192.png").write_bytes(PNG + b"\x00" * brand_look.MAX_BYTES)
refused("a picture over the size limit", "bad", active)

# ---- 2. off ----
HTML = (ROOT / "dashboard" / "index.html").read_text(encoding="utf-8")
check("2. no pack: no look, no picture, no static answer", brand_look.current() is None
      and brand_look.picture("logo.svg") is None and brand_look.static_answer("manifest.json", ROOT / "dashboard") is None)
brand_look.register("biz", plugin, "brand", active, STAR)
for state, why in ((False, "the pack says no"), (None, "the pack fails")):
    on["now"] = state
    check(f"2. {why}: the defaults", brand_look.current() is None and brand_look.picture("tab-icon.png") is None
          and brand_look.static_answer("icon-192.png", ROOT / "dashboard") is None)

# ---- 3. on ----
on["now"] = True
look = brand_look.current()
check("3. on", look is not None and len(look.key) == 8)
check("3. the logo is an SVG, the icons PNG", brand_look.picture("logo.svg") == (b'<svg xmlns="x"/>', "image/svg+xml")
      and brand_look.picture("tab-icon.png") == (PNG + b"tab-icon.png", "image/png"))
check("3. a name that is no default picture has no answer", brand_look.picture("app.js") is None
      and brand_look.static_answer("app.js", ROOT / "dashboard") is None
      and brand_look.static_answer("tab-icon.png/../app.js", ROOT / "dashboard") is None)
S = ROOT / "dashboard"
check("3. asked with no stamp or the look's own: the pack's picture",
      brand_look.static_answer("icon-192.png", S)[0] == PNG + b"icon-192.png"
      and brand_look.static_answer("icon-192.png", S, b"v=" + look.key.encode() + b".3")[0] == PNG + b"icon-192.png")
check("3. a default address (kept a year by browsers) stays the default picture",
      brand_look.static_answer("icon-192.png", S, b"v=3") is None and brand_look.static_answer("manifest.json", S, b"v=6") is None)
data, media = brand_look.static_answer("manifest.json", S, b"v=" + look.key.encode() + b".6")
now, was = json.loads(data), json.loads((S / "manifest.json").read_text(encoding="utf-8"))
check("3. the manifest: every icon address carries the look", media == "application/json"
      and all(f"?v={look.key}." in i["src"] for i in now["icons"]) and len(now["icons"]) == len(was["icons"]))
for m in (now, was):
    for i in m["icons"]:
        i["src"] = i["src"].split("?")[0]
check("3. ... and nothing else in it changed", now == was)

KEY = "1.2.3." + look.key
served = HTML.replace("/brand-logo?v=5", "/brand-logo?v=" + KEY)
page = brand_look.page(served, look, KEY, False)
check("3. page: the manifest link carries the look", f'href="/static/manifest.json?v={look.key}.' in page)
check("3. page: the iPhone home-screen icon is a PNG", f'<link rel="apple-touch-icon" href="/static/icon-maskable-192.png?v={KEY}">' in page)
check("3. page: the mascot's colours, before the scripts",
      0 < page.find("window.JAVIS_BRAND_STAR=" + json.dumps(STAR)) < page.find("<body>"))
own = brand_look.page(served, look, KEY, True)
check("3. page: with a logo of the owner's the home-screen icon stays that logo",
      f'<link rel="apple-touch-icon" href="/brand-logo?v={KEY}">' in own and ".brand-mark{filter:none}" not in own)
check("3. page: with no pack nothing calls this, and index.html has no trace of it", "JAVIS_BRAND_STAR" not in HTML)

key = look.key
(brand / "logo.svg").write_bytes(b'<svg xmlns="y"/>')
check("3. the pictures are the ones read at registration", brand_look.picture("logo.svg")[0] == b'<svg xmlns="x"/>')
brand_look.register("biz", plugin, "brand", active, STAR)
check("3. a new version of the pack changes the address", brand_look.current().key != key)

# ---- 4. a company's own logo ----
def png(w, h, tail=b""):
    return PNG + b"\x00\x00\x00\rIHDR" + w.to_bytes(4, "big") + h.to_bytes(4, "big") + tail


data = Path(tempfile.mkdtemp(prefix="javis-brand-look-data-")) / "biz"
own_dir = data / "logo"
own_dir.mkdir(parents=True)
for name in brand_look.PICTURES[1:]:
    (own_dir / name).write_bytes(png(8, 8, name.encode()))
PLACE = {"vi": "trang Nhân viên", "en": "the Staff page"}
default_key = brand_look.current().key


def own_refused(why, own=PLACE):
    try:
        brand_look.register("biz", data, "logo", active, STAR, own)
        check(f"4. refused: {why}", False)
    except ValueError:
        check(f"4. refused: {why}", brand_look.current().key == default_key and brand_look.own_place() is None)


own_refused("no logo among the pictures")
(own_dir / "logo.png").write_bytes(b'<svg onload="x()"/>')
own_refused("a logo that is not a PNG")
(own_dir / "logo.png").write_bytes(png(0, 20))
own_refused("a logo with no size")
(own_dir / "logo.png").write_bytes(png(200, 100, b"wide"))
own_refused("no word for where it is changed", {"vi": "trang Nhân viên"})
brand_look.register("biz", data, "logo", active, STAR, PLACE)
look = brand_look.current()
check("4. it takes the place of the pack's look, under a new address", look.own == PLACE and look.key != default_key
      and brand_look.own_place() == PLACE)
check("4. the logo is a PNG at every address of the logo", brand_look.picture("logo.svg") == (png(200, 100, b"wide"), "image/png")
      and brand_look.static_answer("logo.svg", S)[1] == "image/png")
KEY = "1.2.3." + look.key
served = HTML.replace("/brand-logo?v=5", "/brand-logo?v=" + KEY)
page = brand_look.page(served, look, KEY, False)
check("4. page: the mascot stays out of the logo's place and keeps the pack's colours",
      "window.JAVIS_OWN_LOGO=1" in page and "JAVIS_BRAND_STAR" in page)
check("4. page: the logo is shown whole, a wide one without the words", brand_look.LOGO_CSS + brand_look.WIDE_CSS in page)
check("4. page: the folded menu shows the square icon in place of a wide logo",
      f"content:url(/static/icon-192.png?v={brand_look.current().key})" in page)
(own_dir / "logo.png").write_bytes(png(120, 100, b"near square"))
brand_look.register("biz", data, "logo", active, STAR, PLACE)
square = brand_look.style(brand_look.current())
check("4. a square one stands next to the words", brand_look.LOGO_CSS in square and brand_look.WIDE_CSS not in square
      and "content:url" not in square)
on["now"] = False
check("4. the pack says no: no logo of its, and Settings takes uploads again", brand_look.current() is None
      and brand_look.own_place() is None and brand_look.picture("logo.svg") is None)
on["now"] = True
brand_look.register("abc", plugin, "brand", active, STAR)
check("4. it stands before the default look of another pack", brand_look.current().own == PLACE)
brand_look.unregister("abc")
brand_look.register("biz", plugin, "brand", active, STAR)
check("4. back to the pack's look", brand_look.current().key == default_key and brand_look.style(brand_look.current()) == "")
SPOTS = {".rail-brand .brand-mark img": 'class="brand-mark"><img src="/brand-logo"', "#authOverlay .fm-head img": 'class="fm-head"><img src="/brand-logo"',
         ".boot-logo": 'class="boot-logo" src="/brand-logo', ".chat-hello img": 'id="chatHello"><img src="/static/logo.svg"',
         ".ts-logo": 'class="ts-logo" src="/static/logo.svg"', ".sp-brand img": '{ class: "sp-brand" }, [el("img", { src: "/brand-logo"',
         "#brandLogoPreview": 'id="brandLogoPreview" src="/brand-logo"', ".rail-brand-text": 'class="rail-brand-text"'}
drawn = "".join(f.read_text(encoding="utf-8") for f in sorted((ROOT / "dashboard").iterdir()) if f.suffix in (".js", ".html"))
for spot, tag in SPOTS.items():
    check(f"4. the dashboard still draws {spot}, and the style names it", tag in drawn and spot in brand_look.LOGO_CSS + brand_look.WIDE_CSS)
brand_look.unregister("biz")
check("3. the pack turned off: the defaults again", brand_look.current() is None and not brand_look._looks)

if _fails:
    print(f"\nFAILED: {_fails}")
    raise SystemExit(1)
print("\nALL OK")
