#!/usr/bin/env python3
"""Build the phone home-screen icons: the star logo whole inside the maskable safe zone, on a solid background.

    python tools/gen_home_icon.py

Writes dashboard/icon-maskable-192.png and dashboard/icon-maskable-512.png, listed in dashboard/manifest.json with
"purpose": "maskable".

Why (06/12/2026): Android draws an installed web app's icon through its own mask, a circle on most phones. The
manifest only listed the plain logo ("purpose": "any"), a star that fills its square edge to edge, so the circle cut
off the two bottom tips. A maskable icon is the one Android uses for that mask: its background fills the whole square
and everything that matters stays inside the safe zone, a centred circle of radius 40% of the side, which every mask
keeps.

The star's own enclosing circle sits lower than its box centre (two tips at the bottom, one at the top), so the star is
placed halfway between "box centred" (looks right) and "enclosing circle centred" (smallest), then scaled until its
farthest tip, outline included, sits just inside SAFE_RADIUS (at FIT_RADIUS).

Source is dashboard/logo.png (exported from logo.svg). After a redrawn logo, run this script again, then bump the `?v=`
of the maskable entries in dashboard/manifest.json and of the manifest link in dashboard/index.html: both URLs are
cached for a year, so without the bump browsers keep the old icon. Composed at 2048 px and scaled down for clean edges.
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "dashboard" / "logo.png"
OUT_DIR = ROOT / "dashboard"
SIZES = (192, 512)

WORK = 2048            # drawing size before the final downscale
SAFE_RADIUS = 0.40     # the maskable safe zone, as a share of the side
FIT_RADIUS = 0.395     # where the farthest tip lands: a hair inside, so resampling never pushes it over
BACKGROUND = (255, 241, 230, 255)   # cream (#FFF1E6), the owner's pick (07/12/2026): the circle stays visible on a
                                    # dark home screen, in a warm tone that matches the orange star
SOLID = 8              # alpha above this counts as part of the star when measuring its tips: the whole visible
                       # fringe, so the safe-zone test (tests/js/test_home_icon_maskable.js) keeps a margin


def _solid_points(star: Image.Image) -> list[tuple[int, int]]:
    alpha = star.getchannel("A").load()
    return [(x, y) for y in range(star.height) for x in range(star.width) if alpha[x, y] > SOLID]


def _farthest(points, cx: float, cy: float) -> float:
    return max(math.hypot(x - cx, y - cy) for x, y in points)


def _centre(points, width: int, height: int) -> tuple[float, float]:
    """Halfway between the box centre and the centre of the smallest circle around the star (searched on the y axis:
    the star is symmetric left to right)."""
    bx, by = width / 2, height / 2
    sample = points[::5]
    best = min((_farthest(sample, bx, by + dy), dy) for dy in range(0, height // 8))
    return bx, by + best[1] / 2


def build(size: int) -> Image.Image:
    star = Image.open(SRC).convert("RGBA")
    star = star.crop(star.getbbox())
    points = _solid_points(star)
    cx, cy = _centre(points, star.width, star.height)
    scale = FIT_RADIUS * WORK / _farthest(points, cx, cy)
    w, h = round(star.width * scale), round(star.height * scale)
    star = star.resize((w, h), Image.LANCZOS)
    canvas = Image.new("RGBA", (WORK, WORK), BACKGROUND)
    canvas.alpha_composite(star, (round(WORK / 2 - cx * scale), round(WORK / 2 - cy * scale)))
    return canvas.resize((size, size), Image.LANCZOS)


def main() -> int:
    for size in SIZES:
        out = OUT_DIR / f"icon-maskable-{size}.png"
        build(size).save(out, optimize=True)
        print(f"  {out.relative_to(ROOT)}  {size}x{size}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
