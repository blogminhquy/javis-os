"""Which assistants the owner's own words ask to notify (issue #2777).

This is the gate of a direct notice: a page or an email the model read must not make it message someone, so only a name
the owner wrote as the recipient counts. The sentence is read word by word:

    <verb> [... <to>] [titles and small words] <name> [<and> <name>]...

Accents decide between a name and an ordinary word: in "gửi lại 3 lần" nobody asked for the assistant Lan.
"""
from __future__ import annotations

import re
import unicodedata

VERB = r"\b(?:bao|nhan|gui|chuyen|noi voi|notify|tell|send|forward|report)\b"
_VERBS = {"bao", "nhan", "gui", "chuyen", "notify", "tell", "send", "forward", "report"}
_TO = {"cho", "toi", "den", "sang", "ve", "to", "with"}
_REACH = 120                    # letters between the verb and its "to"
_TITLES = {"anh", "chi", "em", "co", "chu", "ban", "bac", "ong", "ba"}
_NOUNS = {"tro ly", "cong su", "agent", "agents", "assistant", "assistants"}
_SMALL = _TITLES | _NOUNS | {"chat", "the", "truc tiep", "rieng", "ngay", "luon", "giup", "lai", "tin", "tin nhan",
                             "thong bao", "directly", "both", "cho", "toi", "den", "to", "@"}
_COUNTS = {"hai", "ba", "bon", "nam", "both", "two", "three", "four"}
_AND = {",", ";", "&", "+", "/", "va", "voi", "cung", "and"}
_BREAK = set(",;.!?:\n\"“”«»()")
# Names that are also a title, a number or a small word: written without accents they need a capital letter or a colon.
_ORDINARY = _TITLES | _COUNTS | {"toi", "minh", "ca", "cho", "tin", "ngay", "lai", "chat", "the", "me", "us", "all"}
_DAYS = {"mai", "nay", "kia"}   # "gửi cho anh mai" is "send it to me tomorrow"
_NOT = re.compile(r"\b(?:dung|khong|chua|never|do not|don'?t)\b")
# What may open "nói với Mai ..." as a request. "Khách nói với Mai" tells what happened.
_ASKING = {"hay", "javis", "em", "ban", "giup", "nho", "vui", "long", "lam", "on", "roi", "va", "please"}
# After "Mai, Lan" these words show that Lan ends the list. In "báo cho Mai, Lan nghỉ hôm nay" she is the news.
_LIST_ENDS = {"la", "rang", "that", "noi", "ve", "about", "biet", "nhe", ":", "\n", "\"", "“", "«", ".", "!", ")"}
_TOKEN = re.compile(r"\w+(?:[-.]\w+)*|[^\w\s]|\n")


def plain(text) -> str:
    value = unicodedata.normalize("NFD", str(text or "").lower().replace("đ", "d"))
    return " ".join("".join(c for c in value if not unicodedata.combining(c)).split())


def _marks(word) -> str:
    """The accents of a word whatever letter they were typed on: "hoà" and "hòa" are one word."""
    word = str(word).lower()
    return "".join(sorted(c for c in unicodedata.normalize("NFD", word) if unicodedata.combining(c))) + "đ" * word.count("đ")


class _Word:
    __slots__ = ("raw", "plain", "marks", "start", "end")

    def __init__(self, m):
        self.raw, self.start, self.end = m.group(), m.start(), m.end()
        self.plain, self.marks = ("\n" if self.raw == "\n" else plain(self.raw)), _marks(self.raw)


def _words(text) -> list:
    return [_Word(m) for m in _TOKEN.finditer(unicodedata.normalize("NFC", str(text or "")))]


def _short(name) -> str:
    """The name without the job after a dash or in brackets."""
    return re.split(r"\s+[-|\u2013\u2014\u2022\u00b7]\s+|\s*[(|:,]", str(name or "").strip(), maxsplit=1)[0]


def _known(team) -> dict:
    """first word -> [(words, accents its slug may be written with, slug)], the longest name first. "Mai - Kế toán" is
    also "Mai" while no other assistant goes by it."""
    out = {}
    for slug, name in team:
        taken = {plain(n) for s, d in team for n in (s, d, _short(d)) if s != slug}
        brief = plain(_short(name))
        names = {str(slug), str(name or "")}
        if brief not in taken and not all(w in _SMALL or w in ("tro", "ly", "cong", "su") for w in brief.split()):
            names.add(_short(name))
        elif brief in _TITLES and brief not in taken:       # "Ánh - Kế toán": the accent tells her from "anh"
            names.add(_short(name))
        written = {(w.plain, w.marks) for w in _words(name)}
        for n in names:
            words = _words(n)
            if words:
                out.setdefault(words[0].plain, []).append((words, written, slug))
    for rows in out.values():
        rows.sort(key=lambda row: -len(row[0]))
    return out


class _Reader:
    def __init__(self, text, team):
        self.text = unicodedata.normalize("NFC", str(text or ""))
        self.words, self.known = _words(self.text), _known(team)
        self.shouting = self.text.isupper()

    def _is(self, i, *options) -> int:
        """How many words at `i` make one of these one- or two-word expressions."""
        words = self.words
        if i + 1 < len(words) and f"{words[i].plain} {words[i + 1].plain}" in options:
            return 2
        return int(i < len(words) and words[i].plain in options)

    def _name(self, i, titled):
        """`(slugs, next word)` of the longest known name at `i`, or None."""
        if i >= len(self.words):
            return None
        for name, written, _ in self.known.get(self.words[i].plain, ()):
            here = self.words[i:i + len(name)]
            if len(here) == len(name) and all(
                    a.plain == b.plain and (not a.marks or a.marks == b.marks or not b.marks and (a.plain, a.marks) in written)
                    for a, b in zip(here, name)) and self._certain(here, i, titled):
                same = [w.plain for w in name]
                return ({s for n, _w, s in self.known[same[0]] if [w.plain for w in n] == same}, i + len(name))
        return None

    def _certain(self, here, i, titled) -> bool:
        word = here[0]
        if len(here) > 1 or word.marks or not (word.plain in _ORDINARY or titled and word.plain in _DAYS):
            return True
        after = self.words[i + 1].raw if i + 1 < len(self.words) else ""
        return after == ":" or word.raw[0].isupper() and not self.shouting

    def _recipient(self, i):
        """A name at `i`, after the small words people put before it: "trực tiếp chị", "cho cả hai trợ lý"."""
        titled = False
        for _ in range(12):
            found = self._name(i, titled)
            if found or i >= len(self.words):
                return found
            k = i + self._is(i, "ca")
            if k < len(self.words) and (self.words[k].plain in _COUNTS or self.words[k].raw.isdigit()):
                noun = self._is(k + 1, *_NOUNS, *_TITLES)
                if noun:
                    i, titled = k + 1 + noun, False
                    continue
            step = self._is(i, *_SMALL)
            if not step:
                return None
            titled = self.words[i].plain in _TITLES
            i += step
        return None

    def listed(self, i) -> set:
        """Everyone in the list of names at `i`, or nobody when the sentence is a question about them."""
        found, everyone = self._recipient(i), set()
        while found:
            slugs, end = found
            everyone |= slugs
            j = end
            while j < len(self.words) and self.words[j].plain in _AND:
                j += 1
            found = self._recipient(j) if j > end else None
            if found and all(w.raw in ",;" for w in self.words[end:j]) and found[1] < len(self.words):
                after = self.words[found[1]].plain
                if after not in _AND and after not in _LIST_ENDS:
                    found = None
        return everyone if everyone and self._told(end) else set()

    def _told(self, end) -> bool:
        """A question asks about a message, unless it is the message: "Nhắn cho Mai: đơn này xong chưa?"."""
        if "?" not in self.text:
            return True
        at = self.words[end - 1].end
        opening = re.match(r"[ \t]*(?::(?=\s|[\"“«]|$)|\n|([\"“«]))", self.text[at:])
        if not opening or "?" in self.text[:at]:
            return False
        if not opening.group(1):
            return True
        rest = re.split(r"[\"”»]", self.text[at + opening.end():], maxsplit=1)
        return len(rest) == 2 and "?" not in rest[1]

    def _wanted(self, i) -> bool:
        """The clause that leads to word `i` is not a "do not": "nhắn cho Mai, đừng nhắn cho Lan"."""
        start = i
        while start and self.words[start - 1].raw not in _BREAK:
            start -= 1
        first = next((k for k in range(start, i) if self.words[k].plain in _VERBS), i)
        return not _NOT.search(" ".join(w.plain for w in self.words[start:first]).replace(" ' ", "'"))

    def _asks(self, i) -> bool:
        """"nói với" at `i` opens the request."""
        while i and self.words[i - 1].raw not in _BREAK:
            i -= 1
            if self.words[i].plain not in _ASKING:
                return False
        return True

    def recipients(self) -> set:
        out, verb_end = set(), None
        for i, word in enumerate(self.words):
            start = 0
            if word.plain in _VERBS:
                verb_end, start = word.end, i + 1
            elif word.plain == "noi" and self._is(i, "noi voi") and self._asks(i):
                start = i + 2
            elif word.plain in _TO and verb_end is not None and word.start - verb_end <= _REACH:
                start = i + 1
            if start and self._wanted(i):
                out |= self.listed(start)
        return out


def recipients(text, team) -> set:
    """The slugs of the assistants this message asks to notify. `team`: (slug, display name) of everyone in the brain."""
    return _Reader(text, [(str(s), str(n or "")) for s, n in team]).recipients()
