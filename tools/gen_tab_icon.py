#!/usr/bin/env python3
"""Build the default browser tab icon: the logo's star alone, on a transparent background.

    python tools/gen_tab_icon.py

Writes dashboard/tab-icon.png (128x128). The server hands it out at /brand-icon and /favicon.ico while the owner has
neither uploaded a logo nor made the mascot picture the tab icon; the logo itself (dashboard/logo.png) stays as it is
everywhere else.

Why not simply the logo: at 16 px its pale outline turns into a smudge and takes the room the star needs. So the tab gets
the body only, edge to edge, with eyes a touch bigger still. Until 2026-12-31 the star sat on a black disc; the owner
asked for no background.

The shape and the colours are read from dashboard/logo.svg, so a redrawn logo only needs this script run again. Drawn at
2048 px and scaled down, since Pillow does not antialias shapes.
"""

from __future__ import annotations

import re
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "dashboard" / "logo.svg"
OUT = ROOT / "dashboard" / "tab-icon.png"

WORK = 2048                          # drawing size before the final downscale
SIZE = 128                           # output size: sharp at 16/32 px and on 2x/3x screens
VIEW = (70.0, 65.0, 180.0)           # left, top and side of the frame, in the units of logo.svg
EYES = ((148.75, 149.4), (193.75, 149.4))   # centres: glancing up to the right, like the logo
EYE_RX, EYE_RY = 14.0, 31.0
CURVE_STEPS = 24


def star_and_colours(svg: str) -> tuple[list[tuple[float, float]], str, str]:
    """The body's outline as points (its path uses M, L, Q and Z only), its colour and the eyes' colour."""
    path, body = re.search(r'<path d="([^"]+)" fill="(#\w{6})"/>', svg).groups()
    eyes = re.search(r'<g fill="(#\w{6})"><ellipse', svg).group(1)
    points: list[tuple[float, float]] = []
    for letter, rest in re.findall(r"([MLQ])([^MLQZ]*)", path):
        n = [float(v) for v in rest.split()]
        if letter != "Q":
            points.append((n[0], n[1]))
            continue
        (x0, y0), (x1, y1, x2, y2) = points[-1], n
        for i in range(1, CURVE_STEPS + 1):
            t = i / CURVE_STEPS
            a, b, c = (1 - t) ** 2, 2 * t * (1 - t), t * t
            points.append((a * x0 + b * x1 + c * x2, a * y0 + b * y1 + c * y2))
    return points, body, eyes


def build() -> Image.Image:
    points, body, eyes = star_and_colours(SRC.read_text(encoding="utf-8"))
    left, top, side = VIEW
    k = WORK / side

    def at(x: float, y: float) -> tuple[float, float]:
        return (x - left) * k, (y - top) * k

    # The transparent pixels carry the body's colour too, so scaling down leaves no dark fringe around the star.
    canvas = Image.new("RGBA", (WORK, WORK), body + "00")
    draw = ImageDraw.Draw(canvas)
    draw.polygon([at(x, y) for x, y in points], fill=body)
    for x, y in EYES:
        draw.ellipse((*at(x - EYE_RX, y - EYE_RY), *at(x + EYE_RX, y + EYE_RY)), fill=eyes)
    return canvas.resize((SIZE, SIZE), Image.LANCZOS)


def main() -> int:
    build().save(OUT, optimize=True)
    print(f"  {OUT.relative_to(ROOT)}  {SIZE}x{SIZE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
