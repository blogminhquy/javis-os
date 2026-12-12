"""Evidence-backed lessons: the shape a `JAVIS_LESSON` line must have before Javis stores it.

The idea comes from Harness2 (github.com/google-research/harness2: `core/library.py` and the experience prompt in
`core/prompts.py`). A lesson is written for a LATER run to apply, so it must say three things: the situation it applies
to, the operation to perform, and what this run actually showed that supports it. A lesson with no evidence behind it
is a guess, and a guess stored in memory steers every later run the wrong way. So the model proposes and code decides:
a line without all three parts is stripped from the answer and never stored.

Line shape. Labels are matched ignoring case and accents, and the Vietnamese labels are accepted too, because the model
writes in the owner's language:

    JAVIS_LESSON: when: <situation> | do: <what to do> | evidence: <what this run showed>

Two lessons with the same situation and action are the same lesson, whatever their evidence says (`dedup_text`), so a
lesson confirmed again by a new run does not pile up as a near copy.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Iterable, List, Optional

TEXT_MAX = 300          # same cap as a stored lesson (agent_lessons.TEXT_MAX), labels included
_MIN_PART = 3           # a situation or an action shorter than this says nothing
_MIN_EVIDENCE = 6       # "ok", "yes", "seen": not something a later reader can check
_MIN_KEEP = 40          # trimming never cuts a part below this many characters

# Field -> accepted labels, already folded (lower case, no accents, single spaces).
_LABELS = {
    "cue": ("when", "cue", "situation", "khi", "tinh huong", "luc"),
    "action": ("do", "action", "lesson", "lam", "hay lam", "can lam", "nen"),
    "evidence": ("evidence", "proof", "bang chung", "can cu"),
}
_LABEL_OF = {label: field for field, labels in _LABELS.items() for label in labels}
_PART_RE = re.compile(r"^\s*([^:]{1,24}?)\s*:\s*(.*)$", re.DOTALL)
# Evidence that is not evidence: a placeholder the model writes when it has nothing to show.
_EMPTY_EVIDENCE = {
    "none", "n a", "na", "nil", "null", "unknown", "nothing", "no", "not yet", "tbd", "todo",
    "khong", "khong co", "chua co", "chua ro", "khong ro", "chua",
}


def _fold(text: str) -> str:
    """Lower case, accents dropped (đ -> d), punctuation and runs of spaces collapsed to one space."""
    s = unicodedata.normalize("NFD", str(text or "")).lower().replace("đ", "d")
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    s = re.sub(r"[^\w\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().strip("|").strip()


def parse(raw: str) -> Optional[dict]:
    """The three parts of one lesson line (without the `JAVIS_LESSON:` marker), or None when one is missing or empty.

    A `|` inside a part, not followed by a known label, stays in that part: only `| <label>:` starts a new one."""
    fields: dict = {}
    current = None
    for chunk in str(raw or "").split("|"):
        m = _PART_RE.match(chunk)
        field = _LABEL_OF.get(_fold(m.group(1))) if m else None
        if field is not None and field not in fields:
            current = field
            fields[field] = m.group(2)
        elif current is not None:
            fields[current] += " | " + chunk
        else:
            return None   # text before the first label: not this shape
    cue, action, evidence = (_clean(fields.get(k, "")) for k in ("cue", "action", "evidence"))
    if len(cue) < _MIN_PART or len(action) < _MIN_PART:
        return None
    if len(evidence) < _MIN_EVIDENCE or _fold(evidence) in _EMPTY_EVIDENCE:
        return None
    return {"cue": cue, "action": action, "evidence": evidence}


def _cut(text: str, size: int) -> str:
    return text if len(text) <= size else text[: max(size - 1, 1)].rstrip() + "…"


def canonical(parts: dict, limit: int = TEXT_MAX) -> str:
    """The stored form `when: … | do: … | evidence: …`, at most `limit` characters.

    Too long: the situation and the action share a room that leaves `_MIN_KEEP` characters of evidence whatever the
    evidence is, so the same lesson seen again with other evidence keeps the same situation and action (its dedupe
    key, `dedup_text`). Inside that room the situation is shortened first, so what to do survives the longest; the
    evidence then takes what is left. No part is cut below `_MIN_KEEP`."""
    out = dict(parts)

    def build() -> str:
        return f"when: {out['cue']} | do: {out['action']} | evidence: {out['evidence']}"

    room = limit - len("when:  | do:  | evidence: ") - _MIN_KEEP
    for name in ("cue", "action"):
        over = len(out["cue"]) + len(out["action"]) - room
        if over <= 0:
            break
        out[name] = _cut(out[name], max(len(out[name]) - over, _MIN_KEEP))
    over = len(build()) - limit
    if over > 0:
        out["evidence"] = _cut(out["evidence"], max(len(out["evidence"]) - over, _MIN_KEEP))
    return build()[:limit]


def accept(raw_lessons: Iterable[str]) -> List[str]:
    """The lessons worth storing, in their stored form; every line without evidence is dropped."""
    out: List[str] = []
    for raw in raw_lessons or []:
        parts = parse(raw)
        if parts is not None:
            out.append(canonical(parts))
    return out


def dedup_text(text: str) -> str:
    """What makes two lessons the same lesson: situation and action, without the evidence. Text that is not a
    lesson in this shape (an owner's own lesson, an older one-line lesson) is compared whole."""
    parts = parse(text)
    if parts is None:
        return str(text or "")
    return f"when: {parts['cue']} | do: {parts['action']}"
