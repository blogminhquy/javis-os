"""A pack's own pictures in place of Javis's default star (2026-12-31).

An installed pack can bring its own logo and icons (`ctx.register_brand`): Javis Business shows its yellow star while its
licence is open. The pack names a folder of its own with pictures called like the default files they stand in for
(PICTURES), any subset, and a quick `active()`.

Only DEFAULT pictures are ever replaced: a logo the owner uploaded and the mascot's own picture win (main.py). With no
pack, or while `active()` says no or fails, every address answers exactly as before.

A company's own logo (`own`, 2026-12-31): the owner uploads it in the pack, which keeps the pictures in its data folder
and says where they are changed. It stands in for the picture of the Settings page too, which is kept and back when the
company's logo goes. Its "logo.png" may be wide: LOGO_CSS then gives it room, and a wide one stands alone in the menu.

- "logo.svg": `/brand-logo` (menu, sign-in, start-up screen) and `/static/logo.svg` (chat greeting, tasks).
- "tab-icon.png": `/brand-icon` and `/favicon.ico`.
- "icon-*.png": the same names under /static/: the home-screen app (manifest.json), notifications, the install card.

The pictures are read once, at registration. Their fingerprint (`key`) goes into the page's `?v=`, so a browser that
keeps icons for a year asks again the moment the look comes or goes."""
from __future__ import annotations

import binascii
import json
import re
import sys
import threading
from pathlib import Path

PICTURES = ("logo.svg", "tab-icon.png", "icon-192.png", "icon-512.png", "icon-maskable-192.png",
            "icon-maskable-512.png")
MAX_BYTES = 512 * 1024
PNG = b"\x89PNG\r\n\x1a\n"
OWN_LOGO = "logo.png"         # an own look's file for "logo.svg": the browser that drew it wrote a PNG
WIDE = 1.6                   # width over height from which a logo stands alone, without the words next to it
_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
_TOUCH = '<link rel="apple-touch-icon" href="/brand-logo?v='

_lock = threading.Lock()
_looks: dict = {}            # plugin slug -> Look


class Look:
    """What one pack brings: `pictures` {name: bytes}, `star` the mascot's colours or None, `key` their fingerprint.
    `own` ({"vi", "en"}: the place where the owner changes it) for a company's logo, None for the pack's default look."""

    def __init__(self, pictures: dict, active, star=None, own=None):
        self.pictures, self.active, self.star, self.own = pictures, active, star, own
        self.wide = own is not None and _ratio(pictures["logo.svg"]) >= WIDE
        crc = binascii.crc32(json.dumps(star, sort_keys=True).encode())
        for name in sorted(pictures):
            crc = binascii.crc32(name.encode() + pictures[name], crc)
        self.key = f"{crc:08x}"


def _star(star):
    """{"sun": [body, ring], "moon": [body, ring]} (light and dark theme), as pet.js reads its palettes."""
    if star is None:
        return None
    out = {}
    for tone in ("sun", "moon"):
        colours = list((star or {}).get(tone) or ())
        if len(colours) != 2 or not all(isinstance(c, str) and _HEX.match(c) for c in colours):
            raise ValueError(f"star needs two #rrggbb colours (body, ring) for {tone!r}")
        out[tone] = colours
    return out


def _ratio(png: bytes) -> float:
    """Width over height of a PNG, from its header."""
    w, h = int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")
    if png[12:16] != b"IHDR" or not 0 < w <= 4096 or not 0 < h <= 4096:
        raise ValueError(f"{OWN_LOGO} is not a picture Javis can use")
    return w / h


def _place(own):
    """The two names of the page where a company's logo is changed, or None. Plain words, shown on the Settings page."""
    if own is None:
        return None
    if not isinstance(own, dict) or not all(isinstance(own.get(k), str) and own[k].strip() for k in ("vi", "en")):
        raise ValueError("own needs the name of the page where the logo is changed, in vi and en")
    return {k: own[k].strip()[:80] for k in ("vi", "en")}


def register(slug, plugin_dir, folder, active, star=None, own=None) -> None:
    """`plugin_dir` is the plugin's own folder, or its data folder for a company's logo (`own`), whose folder must hold
    every picture ("logo.png" for the logo). A later call for the same plugin replaces the look. Raises ValueError for a
    folder outside it, one with none of PICTURES (or, with `own`, not all), or a file that is not a picture."""
    if not callable(active):
        raise ValueError("active must be callable")
    own = _place(own)
    root = Path(plugin_dir).resolve()
    base = (root / str(folder or "")).resolve()
    if root not in base.parents:
        raise ValueError("the pictures must sit in a folder of the plugin")
    pictures = {}
    for name in PICTURES:
        file = OWN_LOGO if own and name == "logo.svg" else name
        f = base / file
        if not f.is_file():
            continue
        data = f.read_bytes()
        head = b"<svg " if file.endswith(".svg") else PNG
        if f.is_symlink() or len(data) > MAX_BYTES or not data.startswith(head):
            raise ValueError(f"{file} is not a picture Javis can use")
        pictures[name] = data
    if not pictures or (own and len(pictures) < len(PICTURES)):
        raise ValueError(f"no picture in {folder!r}; known names: {', '.join(PICTURES)}")
    look = Look(pictures, active, _star(star), own)
    with _lock:
        _looks[str(slug or "")] = look


def unregister(slug) -> None:
    with _lock:
        _looks.pop(str(slug or ""), None)


def current():
    """The look to show now, or None (no pack, or it says no). A company's own logo before any pack's default look."""
    with _lock:
        looks = sorted(_looks.items(), key=lambda item: (item[1].own is None, item[0]))
    for slug, look in looks:
        try:
            if look.active():
                return look
        except Exception as e:  # noqa: BLE001 - a pack that cannot answer never costs the page its logo
            print(f"[brand_look] {slug}: {type(e).__name__}: {e}", file=sys.stderr)
    return None


def own_place():
    """{"vi", "en"} of the page where the company's logo shown now is changed, or None when none is shown."""
    look = current() if _looks else None
    return look.own if look else None


def _answer(look: Look, name: str):
    data = look.pictures.get(name)
    return None if data is None else (data, "image/png" if data.startswith(PNG) else "image/svg+xml")


def picture(name: str):
    """(bytes, media type) of the picture that stands in for the default file `name` now, or None."""
    look = current() if _looks else None
    return _answer(look, name) if look else None


def static_answer(rel: str, folder, query: bytes = b""):
    """(bytes, media type) for `/static/<rel>` while a look is on, or None for the file itself. manifest.json keeps its
    words; only its icon addresses change, so an installed app fetches the new ones. An address stamped `?v=` without the
    look's key is the default picture's own and stays so: browsers keep it for a year."""
    if not _looks or rel not in PICTURES + ("manifest.json",):
        return None
    look = current()
    if look is None or (b"v=" in query and look.key.encode() not in query):
        return None
    if rel != "manifest.json":
        return _answer(look, rel)
    text = (Path(folder) / rel).read_text(encoding="utf-8")
    for name in look.pictures:
        text = text.replace(f'"/static/{name}?v=', f'"/static/{name}?v={look.key}.')
    return text.encode("utf-8"), "application/json"


# Every spot of the logo is drawn for a square star, cropped to fill. A company's logo keeps its height there and takes
# the width it needs, whole. !important beats the sizes written on the <img> tags.
LOGO_CSS = (".rail-brand .brand-mark{filter:none}"
            ".rail-brand .brand-mark img{width:auto!important;max-width:150px;height:32px!important}"
            ".rail.collapsed .rail-brand .brand-mark img{max-width:44px}"
            "#authOverlay .fm-head{justify-content:flex-start;gap:10px}"
            "#authOverlay .fm-head img{width:auto!important;max-width:150px;height:30px!important;margin:0!important}"
            ".boot-logo{width:auto;max-width:min(240px,70vw)}"
            ".chat-hello img{width:auto;max-width:min(240px,70vw)}"
            ".ts-logo{width:auto!important;max-width:120px}"
            ".sp-brand img{width:auto;max-width:180px;height:36px}"
            ".rail-brand .brand-mark img,#authOverlay .fm-head img,.boot-logo,.chat-hello img,.ts-logo,.sp-brand img,"
            "#brandLogoPreview{object-fit:contain!important;border-radius:0!important}")
# A wide logo carries the company's name: in the menu and on the set-password page it stands without "JAVIS OS".
WIDE_CSS = ".rail:not(.collapsed) .rail-brand-text,.sp-brand span{display:none}"


def style(look: Look) -> str:
    """The <style> a page needs to show a company's logo whole, or "" for a look that is not one. In the folded menu,
    a strip as wide as an icon, a wide logo gives way to the company's square icon."""
    if not look.own:
        return ""
    wide = (WIDE_CSS + ".rail.collapsed .rail-brand .brand-mark img{content:url(/static/icon-192.png?v=" + look.key
            + ")}") if look.wide else ""
    return f"<style>{LOGO_CSS}{wide}</style>\n"


def page(html: str, look: Look, key: str, own_logo: bool) -> str:
    """index.html while `look` is on. `key` is the page's `?v=` for the brand pictures; with `own_logo` (the owner
    uploaded one on the Settings page) the home-screen icon stays that logo. A company's logo outranks that one: the
    caller passes False, and the flag keeps the mascot's face out of the menu (pet.js)."""
    html = re.sub(r"(/static/manifest\.json\?v=)", lambda m: m.group(1) + look.key + ".", html)
    if not own_logo and "icon-maskable-192.png" in look.pictures:
        # iPhone home screen: it takes no SVG, and fills a see-through picture with black.
        html = html.replace(_TOUCH + key + '"', _TOUCH.replace("/brand-logo", "/static/icon-maskable-192.png") + key + '"')
    extra = ""
    if look.star:
        extra += "<script>window.JAVIS_BRAND_STAR=" + json.dumps(look.star) + "</script>\n"
    if look.own:
        extra += "<script>window.JAVIS_OWN_LOGO=1</script>\n" + style(look)
    elif not own_logo and "logo.svg" in look.pictures:
        # The menu's logo carries an orange glow (console.css); the mascot's face there never did, nor does this logo.
        extra += "<style>.rail-brand .brand-mark{filter:none}</style>\n"
    return html.replace("</head>", extra + "</head>", 1)
