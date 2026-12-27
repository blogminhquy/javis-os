"""What the owner is told when a scheduled script fails, and how often (issue #2784).

A script job that failed used to post its whole traceback, the reason on the last line, and to do it again on every run:
eight red cards in 70 minutes for one mistake, each cut in the bell before the reason. Now the reason comes first and the
traceback after it, and a script that keeps failing for the same reason stays ONE card in the bell, with how many times and
when last. The chat and the outside channels hear it once, then again after REPEAT_S, so a daily one still reports every
day. A run that works closes the card.

The state lives on the reminder under `failing`: {"cause", "kind", "version", "count", "since", "last", "told", "key"}, where
`key` is the bell card's.
"""
from __future__ import annotations

import re
import time
import zlib

import inbox
import localefmt

REPEAT_S = 20 * 3600        # under a day, so a daily job is told on each run
# Lines that never say why: Node's version and how to trace it, PowerShell's ids, the second half of cmd's sentence, npm's
# log file, curl's progress meter, and lines of marks only ("^^^^").
_NOISE = re.compile(r"Node\.js v|\(Use `node |\+ (?:CategoryInfo|FullyQualifiedErrorId)\b|operable program or batch file"
                    r"|(?:npm \S+ )?A complete log of this run|% Total |Dload +Upload|\d+ +[\d.]+[kMG]? +\d+ +[\d.]+[kMG]? "
                    r"|\W*$")
_FRAME = re.compile(r"\s+at \S")                                    # Node lists where it was below the reason
_LISTED = re.compile(r"\s|- |Require stack:|Call log:")             # and what it was doing, between the two
_PLACE = re.compile(r"At .+:\d+ char:\d+$")                         # Windows PowerShell: the place follows the reason
_TRACE = "Traceback (most recent call last):"                       # Python: the calls come first, indented
_REJECTED = re.compile(r'The promise rejected with the reason "([^#].*)"')      # Node, after two sentences about promises
_CLEANUP = "Exception ignored in:"                                  # Python again, while it shuts down
# Uuids, times, ids and long numbers differ on every run of one failure. An HTTP code does not.
_VARIES = re.compile(r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b|\d{1,4}(?:[-/:.,T_]\d+)+"
                     r"|\b(?=[0-9a-f]*\d)[0-9a-f]{4,}\b|\b(?=\w*\d)\w{8,}\b", re.I)


def _lines(text) -> list:
    out = [re.sub(r"^\s*\| ?", "", ln.rstrip()) for ln in str(text or "").splitlines()]
    end = next((i for i, ln in enumerate(out) if i and ln.startswith(_CLEANUP)), len(out))
    return [ln for ln in out[:end] if not _NOISE.match(ln.strip())]


def error_line(text: str) -> str:
    """The one line of an error output that says why, as Python, Node, PowerShell, cmd and the shell write it."""
    why = _pick(text)
    rejected = _REJECTED.search(why)
    if rejected:
        return rejected[1]
    if why.endswith(":"):                                   # "Could not read the orders:" goes on below
        lines = [ln.strip() for ln in _lines(text) if ln.strip()]
        at = max((i for i, ln in enumerate(lines[:-1]) if ln == why), default=None)
        if at is not None:
            return f"{why} {lines[at + 1]}"
    return why


def _pick(text: str) -> str:
    raw = [ln.strip() for ln in str(text or "").splitlines()]
    place = max((i for i, ln in enumerate(raw) if _PLACE.match(ln)), default=0)
    first = place
    while first and not _NOISE.match(raw[first - 1]):       # a long sentence is broken over several lines
        first -= 1
    if first < place:
        return " ".join(raw[first:place])
    lines = _lines(text)
    inner = [ln[:1].isspace() for ln in lines]
    start = max((i for i, ln in enumerate(lines) if ln.strip() == _TRACE), default=None)
    if start is None:
        above = max((i for i, ln in enumerate(lines) if _FRAME.match(ln)), default=0)
        while above and _LISTED.match(lines[above]):
            above -= 1
        if above or any(_FRAME.match(ln) for ln in lines[1:2]):
            return lines[above].strip()
        start = max((i for i in range(len(lines) - 1) if inner[i] and not inner[i + 1]), default=None)
    if start is not None:
        return next((ln for i, ln in enumerate(lines) if i > start and not inner[i]), lines[-1]).strip()
    return next((ln for i, ln in reversed(list(enumerate(lines))) if not inner[i]), lines[-1] if lines else "").strip()


def script_message(script: str, tail: str, code: int, hint: str = "") -> tuple:
    """(message, cause, details) for a script that ended with `code`: what to say, why in one line, and the error output
    to put last ("" when the reason was all of it). `hint` is what brain_wall put before the error. A negative
    code is Javis's own words (no runner, over the time limit), so nothing is said about the script then."""
    detail = tail[len(hint):].strip() if hint and tail.startswith(hint) else tail.strip()
    cause = error_line(detail) or localefmt.chu(f"thoát với mã {code}, không in ra lý do",
                                                f"exit code {code}, no reason printed")
    if len(cause) > 300:
        cause = cause[:299] + "…"
    msg = localefmt.chu(f"⚠ Script {script} chạy lỗi: {cause}", f"⚠ Script {script} failed: {cause}")
    if hint and tail.startswith(hint):
        msg += "\n\n" + hint
    elif code > 0:
        msg += "\n\n" + localefmt.chu("Lỗi nằm trong script này, Javis vẫn chạy bình thường.",
                                      "The error is in this script; Javis itself is running fine.")
    if not detail or detail == cause:
        return msg, cause, ""
    head = localefmt.chu("Chi tiết kỹ thuật:", "Technical details:")
    return msg, cause, f"{head}\n\n```\n" + detail.replace("```", "'''") + "\n```"


def _kind(cause: str, output: str) -> int:
    """The same number for two runs that failed the same way. The whole output counts, not only the line shown as the
    reason: a wrong pick there must never keep a new failure from the owner."""
    lines = _lines(output)
    if len(output) > 1400:
        lines = lines[1:]               # the start of a long output was cut off, maybe in the middle of a line
    alike = re.sub(r"\d+", "#", _VARIES.sub("#", "\n".join(lines)))
    return zlib.crc32((_VARIES.sub("#", cause) + "\n" + alike).encode("utf-8", "replace"))


def _clock(ts: float, tz) -> str:
    from datetime import datetime
    at = datetime.fromtimestamp(ts, tz)
    return at.strftime("%H:%M" if at.date() == datetime.now(tz).date() else "%H:%M %d/%m")


def _times(state: dict, tz) -> str:
    n, last = state["count"], _clock(state["last"], tz)
    if n == 1:
        return localefmt.chu(f"1 lần, lúc {last}", f"once, at {last}")
    return localefmt.chu(f"{n} lần, gần nhất {last}", f"{n} times, last at {last}")


def failed(state, cause: str, output: str, key: str, tz, version: str = "", by_hand: bool = False) -> tuple:
    """(new state, tell, note) for a run that failed with `cause` and printed `output`. `tell` False: the card in the bell was brought up to
    date and nothing else is sent. `note` is what to add to a message about a reason already told. A run the owner
    started by hand always answers, and so does the first run after the script changed (`version`)."""
    now, old = time.time(), state if isinstance(state, dict) else {}
    kind = _kind(cause, output)
    same = (old.get("kind"), old.get("version")) == (kind, version)
    new = {"cause": cause, "kind": kind, "version": version, "count": int(old.get("count") or 1) + 1 if same else 1,
           "since": float(old.get("since") or now) if same else now, "last": now}
    if same and not by_hand and now - float(old.get("told") or 0) < REPEAT_S:
        inbox.restate(old.get("key"), summary=_with(cause, _times(new, tz)))
        return {**new, "told": old["told"], "key": old.get("key")}, False, ""
    inbox.read_by_dedup(old.get("key"))         # one open card per job
    n, since = new["count"], _clock(new["since"], tz)
    note = localefmt.chu(f"Đã lỗi như vậy {n} lần từ {since}.", f"It has failed this way {n} times since {since}.") if same else ""
    return {**new, "told": now, "key": key}, True, note


def worked(state, name: str, tz) -> None:
    """The job ran: its open card says so and stops asking."""
    if isinstance(state, dict) and state.get("key"):
        inbox.restate(state["key"], title=localefmt.chu(f"{name}: đã chạy lại được", f"{name}: works again"),
                      summary=_with(localefmt.chu("Lỗi trước đó: ", "Before: ") + str(state.get("cause") or ""),
                                    _times(state, tz)), closed=True)


def _with(line: str, times: str) -> str:
    """The card's line, the count kept whole when the reason is long."""
    room = inbox.MAX_SUMMARY - len(times) - 3
    return (line if len(line) <= room else line[:room - 1] + "…") + " · " + times
