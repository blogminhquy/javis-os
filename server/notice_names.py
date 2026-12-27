"""Which assistants the owner's own words ask to notify (issue #2777).

This is the gate of a direct notice: a page or an email the model read must not make it message someone, so only a name
the owner wrote as the recipient counts. The sentence is read word by word:

    <verb> [... <to>] [titles and small words] <name> [<and> <name>]...

Accents and capitals decide between a name and an ordinary word: "gửi lại 3 lần" asks for nobody called Lan, and "gửi cho
anh kế hoạch" (send me the plan) for no assistant "Kế hoạch". In doubt nobody is asked for, and the owner is told which
sentence to write.
"""
from __future__ import annotations

import re
import unicodedata

VERB = r"\b(?:bao|nhan|gui|chuyen|noi voi|notify|tell|send|forward|report)\b"
_VERBS = {"bao", "nhan", "gui", "chuyen", "notify", "tell", "send", "forward", "report"}
_NO_VERBS = {"nhận", "nhân", "nhãn"}        # "nhắn" without its accents
_TO = {"cho", "tới", "đến", "sang", "về", "to", "with"}
_REACH = 120                    # letters between the verb and its "to"
_TITLES = {"anh", "chị", "em", "cô", "chú", "bạn", "bác", "ông", "bà"}
_NOUNS = {"trợ lý", "trợ lí", "cộng sự", "agent", "agents", "assistant", "assistants"}
_LEAD = _NOUNS | {"chat", "the", "directly", "both", "cả", "các", "mấy", "với", "cho", "tới", "đến", "to", "@"}
# After one of these the next word may as well be the thing to send, so a name needs a capital, or a list that is closed
# by one of `_SO`: "nhắn riêng kho và marketing: họp 9h".
_LOOSE = _TITLES | {"trực tiếp", "riêng", "ngay", "luôn", "giúp", "lại", "tin", "tin nhắn", "thông báo"}
_COUNTS = {"hai", "ba", "bốn", "năm", "both", "two", "three", "four"}
_AND = {",", ";", "&", "+", "/", "và", "với", "cùng", "and"}
_BREAK = set(",;.!?:\n\"“”«»()")
# Names that are also a title, a number or a small word: written without accents they need a capital letter or a colon.
_ORDINARY = _TITLES | _COUNTS | {"tôi", "mình", "cả", "cho", "tin", "ngay", "lại", "chat", "the", "me", "us", "all"}
_DAYS = {"mai", "nay", "kia"}   # "gửi cho anh mai nhé" is "send it to me tomorrow"
_NOT = {"đừng", "không", "chưa", "khỏi", "never", "not"}
_NOT_YET = {"có", "cần", "phải", "nên", "được", "bao", "giờ", "ever", "to", "please"}     # "không cần phải báo cho ..."
# What may open "nói với Mai ..." as a request. "Khách nói với Mai" tells what happened.
_ASKING = {"hãy", "javis", "em", "bạn", "giúp", "nhờ", "vui", "lòng", "làm", "ơn", "rồi", "và", "please"}
_SAY, _BOTH = {"nói với"}, {"cả"}
# After "Mai, Lan" these words show that Lan ends the list. In "báo cho Mai, Lan nghỉ hôm nay" she is the news.
_LIST_ENDS = {"là", "rằng", "that", "nội", "về", "about", "biết", "nhé", ":", "\n", "\"", "“", "«", ".", "!", ")"}
_SO = {"là", "rằng", "that", "biết", ":", "\n", "\"", "“", "«"}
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

    def among(self, words) -> bool:
        """One of these words, typed with its accents or with none: "đúng" is not "đừng"."""
        return (self.plain, self.marks) in _forms(words)

    def verb(self) -> bool:
        return self.plain in _VERBS and self.raw.lower() not in _NO_VERBS


_FORMS: dict = {}


def _forms(words) -> set:
    key = id(words)         # the module's own constants only
    if key not in _FORMS:
        _FORMS[key] = {(plain(w) if w.strip() else w, m) for w in words for m in (_marks(w), "")}
    return _FORMS[key]


def _words(text) -> list:
    return [_Word(m) for m in _TOKEN.finditer(unicodedata.normalize("NFC", str(text or "")))]


def _short(name) -> str:
    """The name without the job after a dash or in brackets."""
    return re.split(r"\s+[-|\u2013\u2014\u2022\u00b7]\s+|\s*[(|:,]", str(name or "").strip(), maxsplit=1)[0]


def _known(team) -> dict:
    """first word -> [(words, accents its slug may be written with, slug)], the longest name first. "Mai - Kế toán" is
    also "Mai" while no other assistant goes by it, but "Trợ lý - Kho" is no "trợ lý"."""
    out = {}
    for slug, name in team:
        taken = {plain(n) for s, d in team for n in (s, d, _short(d)) if s != slug}
        brief = _short(name)
        names = {str(slug), str(name or "")}
        if plain(brief) not in taken and plain(brief) not in {plain(w) for w in _NOUNS}:
            names.add(brief)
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
        self.text = re.sub(r"n['’]t\b", " not", unicodedata.normalize("NFC", str(text or "")))
        self.words, self.known = _words(self.text), _known(team)
        self.shouting = self.text.isupper()
        self.accented = any(w.marks for w in self.words)

    def _is(self, i, options) -> int:
        """How many words at `i` make one of these one- or two-word expressions."""
        words, forms = self.words, _forms(options)
        if i + 1 < len(words):
            a, b = words[i], words[i + 1]
            if (f"{a.plain} {b.plain}", "".join(sorted(a.marks + b.marks))) in forms:
                return 2
        return int(i < len(words) and words[i].among(options))

    def _name(self, i, loose):
        """`(slugs, next word, sure)` of the longest known name at `i`, or None. Not `sure`: the words may mean what they
        say, as in "gửi anh kế hoạch"."""
        if i >= len(self.words):
            return None
        for name, written, _ in self.known.get(self.words[i].plain, ()):
            here = self.words[i:i + len(name)]
            if len(here) == len(name) and all(
                    a.plain == b.plain and (not a.marks or a.marks == b.marks or not b.marks and (a.plain, a.marks) in written)
                    for a, b in zip(here, name)):
                sure = self._sure(here, name[0], i + len(name), loose)
                if sure is not False:
                    same = [w.plain for w in name]
                    return {s for n, _w, s in self.known[same[0]] if [w.plain for w in n] == same}, i + len(name), bool(sure)
        return None

    def _sure(self, here, name, end, loose):
        """True: a name. False: an ordinary word. None: only the end of the list can tell."""
        word, after = here[0], self.words[end] if end < len(self.words) else None
        capital = word.raw[0].isupper() and not self.shouting
        colon = after is not None and after.raw == ":"
        if len(here) == 1 and word.raw.lower() in _ORDINARY and self.accented:
            # "cho Anh Hùng", "cả hai": someone who types accents would write Ánh and Hải with theirs
            return colon or capital and not name.marks and not (after is not None and after.raw[0].isupper())
        if len(here) == 1 and word.among(_ORDINARY) and not self.accented:
            return colon or capital and not (after is not None and after.raw[0].isupper())
        if not loose or capital or colon or "-" in word.raw:
            return True
        return False if len(here) == 1 and word.plain in _DAYS else None

    def _recipient(self, i, loose=False):
        """A name at `i`, after the small words people put before it: "trực tiếp chị", "cho cả hai trợ lý"."""
        for _ in range(12):
            found = self._name(i, loose)
            if found or i >= len(self.words):
                return found
            k = i + int(self.words[i].among(_BOTH))
            if k < len(self.words) and (self.words[k].among(_COUNTS) or self.words[k].raw.isdigit()):
                noun = self._is(k + 1, _NOUNS) or self._is(k + 1, _TITLES)
                if noun:
                    i, loose = k + 1 + noun, loose or not self._is(k + 1, _NOUNS)
                    continue
            step = self._is(i, _LEAD)
            if not step or self.words[i].raw.lower() == "toi":
                step, loose = step or self._is(i, _LOOSE), True
            if not step:
                return None
            i += step
        return None

    def listed(self, i, loose=False) -> set:
        """Everyone in the list of names at `i`, or nobody when the sentence is a question about them."""
        found, everyone, unsure, end = self._recipient(i, loose), set(), set(), i
        while found:
            slugs, end, sure = found
            (everyone if sure else unsure).update(slugs)
            j = end
            while j < len(self.words) and (self.words[j].among(_AND) or self.words[j].raw == "lẫn"):   # never "Lan"
                j += 1
            found = self._recipient(j, not sure) if j > end else None
            if found and all(w.raw in ",;" for w in self.words[end:j]) and found[1] < len(self.words):
                after = self.words[found[1]]
                if not after.among(_AND) and not after.among(_LIST_ENDS):
                    found = None
        if unsure and end < len(self.words) and self.words[end].among(_SO):
            everyone |= unsure
        return everyone if everyone and self._told(end) else set()

    def _told(self, end) -> bool:
        """A question asks about a message, unless it is the message: "Nhắn cho Mai: đơn này xong chưa?"."""
        if "?" not in self.text:
            return True
        at = self.words[end - 1].end
        opening = re.match(r"(?:\s+(?:là|rằng|hỏi|(?:với\s+)?nội dung(?:\s+sau)?))?[ \t]*(?::(?=\s|[\"“«]|$)|\n|([\"“«]))", self.text[at:])
        if not opening or "?" in self.text[:at]:
            return False
        if not opening.group(1):
            return True
        rest = re.split(r"[\"”»]", self.text[at + opening.end():], maxsplit=1)
        return len(rest) == 2 and "?" not in rest[1]

    def _denied(self, i, start) -> bool:
        """A "not" right before word `i`: "đừng nhắn", "không cần phải báo". "Đừng quên nhắn" is a yes."""
        while i > start and self.words[i - 1].among(_NOT_YET):
            i -= 1
        return i > start and self.words[i - 1].among(_NOT)

    def _wanted(self, i) -> bool:
        """The clause that leads to word `i` says to do it: "nhắn cho Mai, đừng nhắn cho Lan" leaves Lan out."""
        start = i
        while start and self.words[start - 1].raw not in _BREAK:
            start -= 1
        if self._denied(i, start):
            return False
        verbs = [k for k in range(start, i) if self.words[k].verb()]
        # The nouns "báo cáo", "thông báo" and "tin nhắn" are what is sent.
        real = [k for k in verbs if self.words[k + 1].plain != "cao" and (k == 0 or self.words[k - 1].plain not in ("thong", "tin"))]
        return not any(self._denied(k, start) for k in (real[-1:] or verbs))

    def _asks(self, i) -> bool:
        """"nói với" at `i` opens the request."""
        while i and self.words[i - 1].raw not in _BREAK:
            i -= 1
            if not self.words[i].among(_ASKING):
                return False
        return True

    def recipients(self) -> set:
        out, verb_end = set(), None
        for i, word in enumerate(self.words):
            start = 0
            if word.verb():
                verb_end, start = word.end, i + 1
            elif self._is(i, _SAY) and self._asks(i):
                start = i + 2
            elif word.among(_TO) and verb_end is not None and word.start - verb_end <= _REACH:
                start = i + 1
            if start and self._wanted(i):
                out |= self.listed(start, word.raw.lower() == "toi")      # typed without accents: "to" or "me"
        return out


def recipients(text, team) -> set:
    """The slugs of the assistants this message asks to notify. `team`: (slug, display name) of everyone in the brain."""
    return _Reader(text, [(str(s), str(n or "")) for s, n in team]).recipients()
