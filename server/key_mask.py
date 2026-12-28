"""Take the value of a saved key out of text and out of a command's output (key_box.py, key_run.py).

A command that was given a key can print it, whole or in the usual written forms: base64 (also inside a longer
`user:key` as in Basic auth), hex, percent-encoded, JSON-escaped, one line of a private key at a time. Every such form of
every known value is looked for, overlapping finds are joined, and the join is replaced by `[hidden:NAME]`.

What this is not: a wall. A command may print the value reversed, cut up or encrypted, write it to a file or send it
away. The mask is there so that ordinary output never carries a key into a chat, a log or a model's context.

`Masker.text` is for finished text, `Masker.stream` for output that arrives in pieces: it holds back the tail that could
be the start of a value, so a value split over two reads is found and the log file on disk never holds it either.
"""
from __future__ import annotations

import base64
import json
import re
from typing import Dict, List, Tuple
from urllib.parse import quote, quote_plus

MIN_VALUE = 4          # shorter than this would hide ordinary words everywhere
MIN_FORM = 8           # an encoded form shorter than this is not worth looking for
PIECE = 96             # a long value is looked for in pieces of this many characters, so a part of it is hidden too
_LINES = re.compile(r"\\n|\r?\n")


def label(name: str) -> str:
    return f"[hidden:{name}]"


def _base64_cores(raw: bytes) -> List[str]:
    """The characters that `raw` alone decides wherever it stands inside a longer base64 text (three alignments)."""
    out = []
    for shift in range(3):
        text = base64.b64encode(b"\0" * shift + raw).decode("ascii")
        out.append(text[(shift * 8 + 5) // 6:(shift + len(raw)) * 8 // 6])
    return out


def _pieces(text: str) -> List[str]:
    """A long form cut into pieces. The last piece keeps the full length, so no short tail is looked for on its own."""
    if len(text) <= PIECE * 2:
        return [text]
    cuts = list(range(0, len(text) - PIECE, PIECE)) + [len(text) - PIECE]
    return [text[i:i + PIECE] for i in cuts]


def forms(value: str) -> List[str]:
    """Every written form of `value` that is looked for."""
    value = str(value or "").strip()
    if len(value) < MIN_VALUE:
        return []
    raw = value.encode("utf-8")
    found = {value}
    encoded = {quote(value, safe=""), quote_plus(value), json.dumps(value)[1:-1], json.dumps(value, ensure_ascii=False)[1:-1],
               raw.hex(), raw.hex().upper()}
    encoded.add(re.sub(r"%[0-9A-F]{2}", lambda m: m.group(0).lower(), quote(value, safe="")))
    for core in _base64_cores(raw):
        encoded.update((core, core.replace("+", "-").replace("/", "_")))
    found.update(x for x in encoded if len(x) >= MIN_FORM)
    # A private key or a JSON file of credentials: each long line counts by itself, its frame lines do not.
    lines = [x.strip() for x in _LINES.split(value)]
    if len(lines) > 1:
        found.update(x for x in lines if len(x) >= 16 and not x.startswith("-----"))
    return sorted({p for x in found for p in _pieces(x)}, key=len, reverse=True)


class Masker:
    """Hides the values of `{name: value}`."""

    def __init__(self, values: Dict[str, str]):
        self._needles: List[Tuple[str, bytes, str]] = []
        seen = set()
        for name, value in (values or {}).items():
            for form in forms(value):
                if form not in seen:
                    seen.add(form)
                    self._needles.append((form, form.encode("utf-8"), name))

    def __bool__(self) -> bool:
        return bool(self._needles)

    def _spans(self, text) -> List[list]:
        """[start, end, name] of everything to hide in `text` (str or bytes), joined where they touch or overlap."""
        which = 1 if isinstance(text, bytes) else 0
        spans = []
        for needle in self._needles:
            form, at = needle[which], 0
            while (at := text.find(form, at)) != -1:
                spans.append([at, at + len(form), needle[2]])
                at += 1
        spans.sort(key=lambda s: (s[0], -s[1]))
        joined: List[list] = []
        for span in spans:
            if joined and span[0] <= joined[-1][1]:
                joined[-1][1] = max(joined[-1][1], span[1])
            else:
                joined.append(span)
        return joined

    def text(self, text: str) -> str:
        if not text or not self._needles or not isinstance(text, str):
            return text
        spans = self._spans(text)
        if not spans:
            return text
        out, at = [], 0
        for start, end, name in spans:
            out += [text[at:start], label(name)]
            at = end
        out.append(text[at:])
        return "".join(out)

    def stream(self) -> "Stream":
        return Stream(self)


class Stream:
    """`feed(bytes)` gives what may be shown so far, `finish()` the rest."""

    def __init__(self, masker: Masker):
        self._masker = masker
        self._held = b""
        self._covered = 0      # how many held bytes at the front belong to a value already replaced by its label
        self._after = False    # the last thing given was a label: a find right behind it goes on under that label

    def feed(self, chunk: bytes) -> bytes:
        return self._take(self._held + chunk, final=False)

    def finish(self) -> bytes:
        return self._take(self._held, final=True)

    def _held_from(self, data: bytes) -> int:
        """Where the longest tail starts that could still grow into a value."""
        first = len(data)
        for _, form, _ in self._masker._needles:
            at = data.find(form[:1], max(0, len(data) - len(form) + 1), first)
            while at != -1:
                if form.startswith(data[at:]):
                    first = at
                    break
                at = data.find(form[:1], at + 1, first)
        return first

    def _take(self, data: bytes, final: bool) -> bytes:
        cut = len(data) if final else self._held_from(data)
        spans = self._masker._spans(data)
        if self._covered:
            while spans and spans[0][0] <= self._covered:
                self._covered = max(self._covered, spans.pop(0)[1])
            spans.insert(0, [0, self._covered, ""])
        out, at, over, after = [], 0, max(0, self._covered - cut), self._after
        for start, end, name in spans:
            if start >= cut:
                break
            out.append(data[at:start])
            if start > at or not after:
                out.append(label(name).encode("utf-8"))
            at, over, after = min(end, cut), max(0, end - cut), True
        out.append(data[at:cut])
        self._held, self._covered, self._after = data[cut:], over, after and at == cut
        return b"".join(out)
