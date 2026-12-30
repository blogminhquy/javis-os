"""A pack's own pictures in place of Javis's default star (2026-12-31).

An installed pack can bring its own logo and icons (`ctx.register_brand`): Javis Business shows its yellow star while its
licence is open. The pack names a folder of its own with pictures called like the default files they stand in for
(PICTURES), any subset, and a quick `active()`.

Only DEFAULT pictures are ever replaced: a logo the owner uploaded and the mascot's own picture win (main.py). With no
pack, or while `active()` says no or fails, every address answers exactly as before.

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
_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
_TOUCH = '<link rel="apple-touch-icon" href="/brand-logo?v='

_lock = threading.Lock()
_looks: dict = {}            # plugin slug -> Look


class Look:
    """What one pack brings: `pictures` {name: bytes}, `star` the mascot's colours or None, `key` their fingerprint."""

    def __init__(self, pictures: dict, active, star=None):
        self.pictures, self.active, self.star = pictures, active, star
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


def register(slug, plugin_dir, folder, active, star=None) -> None:
    """Raises ValueError for a folder outside the plugin, one with none of PICTURES, or a file that is not a picture."""
    if not callable(active):
        raise ValueError("active must be callable")
    root = Path(plugin_dir).resolve()
    base = (root / str(folder or "")).resolve()
    if root not in base.parents:
        raise ValueError("the pictures must sit in a folder of the plugin")
    pictures = {}
    for name in PICTURES:
        f = base / name
        if not f.is_file():
            continue
        data = f.read_bytes()
        head = b"<svg " if name.endswith(".svg") else b"\x89PNG\r\n\x1a\n"
        if f.is_symlink() or len(data) > MAX_BYTES or not data.startswith(head):
            raise ValueError(f"{name} is not a picture Javis can use")
        pictures[name] = data
    if not pictures:
        raise ValueError(f"no picture in {folder!r}; known names: {', '.join(PICTURES)}")
    look = Look(pictures, active, _star(star))
    with _lock:
        _looks[str(slug or "")] = look


def unregister(slug) -> None:
    with _lock:
        _looks.pop(str(slug or ""), None)


def current():
    """The look to show now, or None (no pack, or it says no)."""
    with _lock:
        looks = sorted(_looks.items())
    for slug, look in looks:
        try:
            if look.active():
                return look
        except Exception as e:  # noqa: BLE001 - a pack that cannot answer never costs the page its logo
            print(f"[brand_look] {slug}: {type(e).__name__}: {e}", file=sys.stderr)
    return None


def _answer(look: Look, name: str):
    data = look.pictures.get(name)
    return None if data is None else (data, "image/svg+xml" if name.endswith(".svg") else "image/png")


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


def page(html: str, look: Look, key: str, own_logo: bool) -> str:
    """index.html while `look` is on. `key` is the page's `?v=` for the brand pictures; with `own_logo` (the owner
    uploaded one) the home-screen icon stays that logo."""
    html = re.sub(r"(/static/manifest\.json\?v=)", lambda m: m.group(1) + look.key + ".", html)
    if not own_logo and "icon-maskable-192.png" in look.pictures:
        # iPhone home screen: it takes no SVG, and fills a see-through picture with black.
        html = html.replace(_TOUCH + key + '"', _TOUCH.replace("/brand-logo", "/static/icon-maskable-192.png") + key + '"')
    extra = ""
    if look.star:
        extra += "<script>window.JAVIS_BRAND_STAR=" + json.dumps(look.star) + "</script>\n"
    if not own_logo and "logo.svg" in look.pictures:
        # The menu's logo carries an orange glow (console.css); the mascot's face there never did, nor does this logo.
        extra += "<style>.rail-brand .brand-mark{filter:none}</style>\n"
    return html.replace("</head>", extra + "</head>", 1)
