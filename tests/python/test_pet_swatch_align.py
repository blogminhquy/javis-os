"""The custom colour dot sits in line with the other swatches wherever the look editor is drawn.

    python tests/run.py pet_swatch_align      (no network)

Owner, 30/11/2026 (screenshot of "Eye colour" on the agent page): the rainbow dot sat lower than the black and
white swatches. The look editor (pet.js editorHtml) is drawn inside forms that style every <label>: the agent
editor's .editor-box (block, 12px top margin, 13px), .ws-form (8px) and .cb-form (12px). The custom swatch, the
colour-code row and the tab-icon switch are <label>s, so they took those margins and the code row lost its flex.
Measured in Chromium before the fix: 12px lower in .editor-box, 8px in .ws-form; 0px after.

This test keeps the scoped reset in place and checks it outranks each form rule that would move it.
"""
import re

from _paths import ROOT  # noqa: E402,F401

_fails = []


def check(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        _fails.append(name)


CSS = "\n".join((ROOT / "dashboard" / f).read_text(encoding="utf-8") for f in ("style.css", "console.css"))
PET_JS = (ROOT / "dashboard" / "pet.js").read_text(encoding="utf-8")


def rule(selector):
    """Every declaration block whose selector list names `selector`, joined."""
    pat = r"(?:^|\n|,\s*)" + re.escape(selector) + r"\s*(?:,[^{]*)?\{([^}]*)\}"
    return " ".join(re.findall(pat, CSS))


def specificity(selector):
    classes = len(re.findall(r"\.[\w-]+", selector)) + len(re.findall(r"\[[^]]+\]", selector))
    elements = len(re.findall(r"(?:^|[\s>+~])([a-z][a-z0-9]*)", selector))
    return (classes, elements)


check("the custom swatch and the code row are still <label>s (the reason for this reset)",
      '<label class="pet-swatch pet-swatch-custom"' in PET_JS and '<label class="pet-hex">' in PET_JS)

swatch = rule(".pet-editor .pet-swatch-custom")
check("custom swatch inside the editor has no margin", "margin: 0" in swatch)
hexrow = rule(".pet-editor .pet-hex")
check("colour-code row inside the editor stays a flex row with its own margin and 16px text",
      "display: flex" in hexrow and "margin: 10px 0 0" in hexrow and "font-size: 16px" in hexrow)
check("the swatch row centres its items", "align-items: center" in rule(".pet-picker"))

for form in (".editor-box label", ".ws-form label", ".cb-form label"):
    check(f"'.pet-editor .pet-swatch-custom' outranks '{form}'",
          specificity(".pet-editor .pet-swatch-custom") > specificity(form))
    check(f"'.pet-editor .pet-hex' outranks '{form}'",
          specificity(".pet-editor .pet-hex") > specificity(form))

if _fails:
    raise SystemExit(f"\nFAIL - test_pet_swatch_align: {len(_fails)}: {_fails}")
print("\nOK - test_pet_swatch_align: all pass")
