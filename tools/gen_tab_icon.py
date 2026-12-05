#!/usr/bin/env python3
"""Build the default browser tab icon: the star logo centred on a solid black disc.

    python tools/gen_tab_icon.py

Writes dashboard/tab-icon.png (128x128, transparent corners). The server hands it out at
/brand-icon and /favicon.ico while the owner has neither uploaded a logo nor made the mascot
picture the tab icon; the logo itself (dashboard/logo.png) stays as it is everywhere else.

Why a disc: the bare star has a pale outline and transparent corners, so on a white or a dark
tab strip it reads as a small orange smudge at 16 px. On a black disc the star keeps a fixed,
round silhouette and strong contrast in both light and dark browser themes.

Source is dashboard/logo.png (exported from logo.svg), so a redrawn logo only needs this
script run again. Drawn at 2048 px and scaled down, since Pillow does not antialias shapes.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "dashboard" / "logo.png"
OUT = ROOT / "dashboard" / "tab-icon.png"

WORK = 2048          # drawing size before the final downscale
SIZE = 128           # output size: sharp at 16/32 px and on 2x/3x screens
STAR_WIDTH = 0.78    # star width as a share of the disc; larger and its tips crowd the rim
NUDGE_Y = 0.012      # the star's mass sits low, so move it a touch down to look centred
DISC = (0, 0, 0, 255)


def build() -> Image.Image:
    star = Image.open(SRC).convert("RGBA")
    star = star.crop(star.getbbox())
    canvas = Image.new("RGBA", (WORK, WORK), (0, 0, 0, 0))
    ImageDraw.Draw(canvas).ellipse((0, 0, WORK - 1, WORK - 1), fill=DISC)
    w = int(WORK * STAR_WIDTH)
    h = int(star.height * w / star.width)
    star = star.resize((w, h), Image.LANCZOS)
    canvas.alpha_composite(star, ((WORK - w) // 2, (WORK - h) // 2 + int(WORK * NUDGE_Y)))
    return canvas.resize((SIZE, SIZE), Image.LANCZOS)


def main() -> int:
    build().save(OUT, optimize=True)
    print(f"  {OUT.relative_to(ROOT)}  {SIZE}x{SIZE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
