"""Take the value of a saved key out of text and out of a command's output (key_box.py, key_run.py).

A command that was given a key can print it, whole or in the usual written forms: base64 (also inside a longer
`user:key` as in Basic auth), hex, percent-encoded, JSON, HTML, one line of a private key at a time. Every such form of
every known value is looked for, overlapping finds are joined, and the join is replaced by `[hidden:NAME]`.

The search runs on a squeezed copy of the text: without white space, control characters, colour codes, quotes and
backslashes. So a value is also found when `base64` wrapped it, `grep --color` coloured half of it, a shell quoted it
or it came as UTF-16. A find is then mapped back to where it stands in the real text.

What this is not: a wall. A command may print the value reversed, cut up or encrypted, write it to a file or send it
away. The mask is there so that ordinary output never carries a key into a chat, a log or a model's context.

`Masker.text` is for finished text, `Masker.stream` for output that arrives in pieces: it holds back the tail that could
be the start of a value, so a value split over two reads is found and the log file on disk never holds it either.
"""
from __future__ import annotations

import base64
import html
import json
import re
from bisect import bisect_right
from typing import Dict, List, Optional, Set, Tuple
from urllib.parse import quote, quote_plus

MIN_VALUE = 4          # shorter than this would hide ordinary words
MIN_FORM = 8           # an encoded form shorter than this is not worth looking for
PIECE = 96             # a long value is looked for in pieces of this many characters, so a part of it is hidden too
HOLD_MAX = 262_144     # a possible start of a value followed by this much white space is let go
_LINES = re.compile(r"\\n|\r?\n")
_RUN = re.compile(r"[A-Za-z0-9+/=_-]{32,}")
_IGNORED = bytes(range(0x21)) + b"\x7f\"'\\"
_COLOUR = rb"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[ -/]*[0-Z\\^-~])"
# A run stops before an escape character, so the colour code it opens is skipped whole and not half.
_SKIPPED = re.compile(_COLOUR + rb"|[" + re.escape(_IGNORED.replace(b"\x1b", b"")) + rb"]+|\x1b")
_COLOUR_CUT = re.compile(rb"\x1b(?:\[[0-?]*[ -/]*|\][^\x07\x1b]{0,2048}\x1b?|[ -/]*)?\Z")


def label(name: str) -> str:
    return f"[hidden:{name}]"


def squeeze(data: bytes) -> bytes:
    return _SKIPPED.sub(b"", data) if b"\x1b" in data else data.translate(None, _IGNORED)


def _base64_cores(raw: bytes) -> List[str]:
    """The characters that `raw` alone decides wherever it stands inside a longer base64 text (three alignments)."""
    out = []
    for shift in range(3):
        text = base64.b64encode(b"\0" * shift + raw).decode("ascii")
        out.append(text[(shift * 8 + 5) // 6:(shift + len(raw)) * 8 // 6])
    return out


def _pieces(form: bytes) -> List[bytes]:
    """A long form cut into pieces. The last piece keeps the full length, so no short tail is looked for on its own."""
    if len(form) <= PIECE * 2:
        return [form]
    cuts = list(range(0, len(form) - PIECE, PIECE)) + [len(form) - PIECE]
    return [form[i:i + PIECE] for i in cuts]


def random_looking(text: str) -> bool:
    """Whether `text` reads like a generated key and not like a word, a region or a host name. Only such a value may be
    hidden in every text: a saved `ap-southeast-1` must not disappear from all the code that names that region."""
    if "://" in text and "@" in text:
        return True                          # an address with a password in it
    if len(text) < 10:
        return False
    kinds = ["a" if c.isalpha() else "1" if c.isdigit() else "" if c in "-_./:@, " else "#" for c in text]
    turns = sum(1 for x, y in zip(kinds, kinds[1:]) if {x, y} == {"a", "1"})
    if len(text) >= 16 and set(kinds) == {"a", "1"} and text.isupper():
        return True                          # capitals and digits only, as in AKIA...
    mixed = any(c.isupper() for c in text) and any(c.islower() for c in text)
    return turns >= 3 or ("#" in kinds and "1" in kinds and "a" in kinds) or (mixed and "1" in kinds and len(text) >= 20)


def forms(value: str, everywhere: bool = False) -> Set[bytes]:
    """Every written form of `value` that is looked for, squeezed. `everywhere`: only what is safe to hide in a text that
    has nothing to do with the key."""
    value = str(value or "").strip()
    raw = value.encode("utf-8", "surrogatepass")
    if len(squeeze(raw)) < MIN_VALUE:
        return set()
    lines = [x.strip() for x in _LINES.split(value)]
    if everywhere and len(lines) == 1 and not random_looking(value):
        return set()
    plain = json.dumps(value)[1:-1]
    written = {plain, json.dumps(value, ensure_ascii=False)[1:-1], raw.hex(), raw.hex().upper(),
               plain.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e"),
               html.escape(value, quote=False), html.escape(value), html.escape(value).replace("&#x27;", "&#39;"),
               html.escape(value).replace("&#x27;", "&#39;").replace("&quot;", "&#34;")}
    for safe in ("", "/", "!~*'()"):
        percent = quote(value, safe=safe, errors="surrogatepass")
        written.update((percent, re.sub(r"%[0-9A-F]{2}", lambda m: m.group(0).lower(), percent)))
    written.add(quote_plus(value, errors="surrogatepass"))
    for core in _base64_cores(raw):
        written.update((core, core.replace("+", "-").replace("/", "_")))
    found = {squeeze(raw)} | {f for f in (squeeze(x.encode("utf-8", "surrogatepass")) for x in written) if len(f) >= MIN_FORM}
    # A private key or a JSON file of credentials: each long line counts by itself, its frame lines do not.
    if len(lines) > 1:
        part = [r for x in lines for r in _RUN.findall(x) if not everywhere or random_looking(r)]
        if not everywhere:
            part += [x for x in lines if len(x) >= 16 and not x.startswith("-----")]
        found.update(squeeze(x.encode("utf-8", "surrogatepass")) for x in part)
    return {p for f in found for p in _pieces(f)}


class Masker:
    """Hides the values of `{name: value}`: `given` in every form, `known` only where it cannot be mistaken for
    something else."""

    def __init__(self, given: Dict[str, str], known: Optional[Dict[str, str]] = None):
        self._needles: Dict[bytes, str] = {}
        for values, everywhere in ((given or {}, False), (known or {}, True)):
            for name, value in values.items():
                for form in forms(value, everywhere):
                    self._needles.setdefault(form, name)

    def __bool__(self) -> bool:
        return bool(self._needles)

    def _spans(self, data: bytes) -> List[list]:
        """[start, end, name] of everything to hide in `data`, joined where they touch or overlap."""
        flat, spans = squeeze(data), []
        for form, name in self._needles.items():
            at = 0
            while (at := flat.find(form, at)) != -1:
                spans.append([at, at + len(form), name])
                at += 1
        if not spans:
            return []
        back = _Back(data)
        spans = [[back(start), back(end - 1) + 1, name] for start, end, name in spans]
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
        data = text.encode("utf-8", "surrogatepass")
        spans = self._spans(data)
        if not spans:
            return text
        out, at = [], 0
        for start, end, name in spans:
            out += [data[at:start], label(name).encode("utf-8")]
            at = end
        out.append(data[at:])
        return b"".join(out).decode("utf-8", "surrogatepass")

    def stream(self) -> "Stream":
        return Stream(self)


class _Back:
    """Position in the squeezed copy -> position in the real bytes."""

    def __init__(self, data: bytes):
        self._at: List[int] = []         # squeezed position from which on `_gone` bytes were skipped before it
        self._gone: List[int] = []
        gone = 0
        for m in _SKIPPED.finditer(data):
            at = m.start() - gone
            gone += m.end() - m.start()
            self._at.append(at)
            self._gone.append(gone)

    def __call__(self, i: int) -> int:
        k = bisect_right(self._at, i)
        return i + (self._gone[k - 1] if k else 0)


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

    def waiting(self) -> bytes:
        """What is held back but too short to be a value: for a look at a command that has gone quiet, so that it does not
        read `port 51` while `73` waits as the possible start of a key in hex."""
        held, covered = self._held, self._covered
        return held if not covered and len(squeeze(held)) < MIN_VALUE else b""

    def _held_from(self, data: bytes) -> int:
        """Where the longest tail starts that could still grow into a value (or into a colour code)."""
        cut = _COLOUR_CUT.search(data, max(0, len(data) - 2100))
        end = cut.start() if cut else len(data)
        flat = squeeze(data[:end])
        first = len(flat)
        for form in self._masker._needles:
            at = flat.find(form[:1], max(0, len(flat) - len(form) + 1), first)
            while at != -1:
                if form.startswith(flat[at:]):
                    first = at
                    break
                at = flat.find(form[:1], at + 1, first)
        held = _Back(data[:end])(first) if first < len(flat) else end
        return held if len(data) - held <= HOLD_MAX else len(data)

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
