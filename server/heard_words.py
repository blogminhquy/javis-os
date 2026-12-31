"""What the rewrite of a dictation may change, and when there is nothing to rewrite (2026-12-31).

The rewrite (transcript_fix.py) is there for words the ear got wrong, above all English words inside a Vietnamese
sentence. A model that is asked to correct a sentence also tidies it: it drops a word, picks a synonym, swaps a name it
knows better. Each of those turns a sentence that was heard right into one that was never said. Three rules, no model:

  - `settled`: the ear and the browser wrote the same words, every one spelled like a Vietnamese syllable (or a
    number), and the ear closed the sentence with its mark. Two recognizers built by different people seldom mishear a
    word the same way, so nothing is asked and the sentence lands at once. One English word or name in it, and the model
    is asked: where one is, another may be written down by its sound, and both recognizers do that alike.
  - `other_helps`: the model only gets to read the other hearing when the ear left words out, or wrote syllables where
    the browser wrote a foreign word. Given two texts of one sentence, a small model mixes them, and wrong words of the
    browser come into a sentence the ear wrote right.
  - `keep_heard`: of a rewrite, only the changes that can be a mishearing are taken: the new word sounds or is spelled
    like what was heard, or the other recognizer wrote it in that place. Everything else goes back to the words as heard.

Vietnamese only: `keep_heard` compares word by word and by Vietnamese sound, which says nothing about other languages.
Pure functions, no settings and no network. Tested in `tests/python/test_heard_words.py`.
"""
from __future__ import annotations

import difflib
import re
import unicodedata

import nghe_sua
from sentence_facts import keeps_facts

_WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)*", re.UNICODE)
# Every rime of a Vietnamese syllable, without its marks, and what can stand in front of it.
_RIMES = frozenset("""
a e i o u y ai ao au ay eo eu ia ie iu oa oe oi oo ua ue ui uo uu uy ye iue oai oao oay oeo uai uao uay uoi uou uya uyu ieu
yeu ac ach am an ang anh ap at ec ech em en eng enh ep et ich im in inh ip it iec iem ien ieng iep iet oc om on ong ooc
oong op ot oac oach oam oan oang oanh oap oat oem oen oeng oet uc um un ung up ut uoc uom uon uong uop uot uac uach uan uang
uanh uat uech uen uenh uet uyt uyen uyet uych uynh uyn uyp yem yen yeng yet ynh ych ym yt oec
""".split())
_ONSETS = ("ngh", "ng", "nh", "ch", "gh", "gi", "kh", "ph", "qu", "th", "tr", "b", "c", "d", "g", "h", "k", "l", "m", "n",
           "p", "r", "s", "t", "v", "x", "")
_NUMBER_WORDS = frozenset("""
không một mốt hai ba bốn tư năm lăm sáu bảy tám chín mười mươi chục trăm nghìn triệu tỷ lẻ rưỡi phẩy chấm
""".split())
# Written with a sign once the number is in digits: "11 giờ 35" is "11:35", "mười phần trăm" is "10%".
_SIGN_WORDS = frozenset("giờ phút phần trăm chấm phẩy".split())
_SAME_NUMBER = {"ngàn": "nghìn", "linh": "lẻ", "tỉ": "tỷ", "bẩy": "bảy"}
# Sounds made while thinking. A recognizer writes them down, a rewrite may leave them out.
_FILLERS = frozenset("ừ ừm ờ ờm à ơ ạ ừa hừm um uh uhm er".split())
# How much alike the heard and the new word must sound (or be spelled), 0 to 1.
ALIKE = 0.5
# From Vietnamese to Vietnamese it must sound nearly the same when both recognizers wrote the word that is changed, or
# when the number of words changes: a syllable is heard wrong as one other syllable.
ALIKE_CLOSE = 0.75
# A changed stretch longer than this (in characters) is not a mishearing, and comparing it letter by letter is slow.
_LONGEST_CHANGE = 200
_END_MARKS = ".!?…"


def _nfc(text) -> str:
    return unicodedata.normalize("NFC", str(text or ""))


def _key(word: str) -> str:
    word = word.casefold()
    return _SAME_NUMBER.get(word, word)


def _keys(words: list) -> list:
    return [_key(w) for w in words]


def _tokens(text: str) -> list:
    return list(_WORD.finditer(text))


def is_syllable(word: str) -> bool:
    """The spelling of a Vietnamese syllable, tone and vowel marks aside. "team" and "link" are none, "top" is one."""
    plain = nghe_sua.bo_dau(word)
    return any(plain.startswith(o) and plain[len(o):] in _RIMES for o in _ONSETS)


def _digits(word: str) -> bool:
    return any(c.isdigit() for c in word)


def _is_number(word: str) -> bool:
    return _digits(word) or _key(word) in _NUMBER_WORDS


def _places(a: list, b: list) -> list:
    """difflib's opcodes from the words `a` to the words `b`."""
    return difflib.SequenceMatcher(None, _keys(a), _keys(b), autojunk=False).get_opcodes()


def _same_words(one: str, two: str) -> bool:
    """The two texts say the same, word for word. Only a number may be written in its own way ("mười hai", "12")."""
    a, b = ([m.group() for m in _tokens(t)] for t in (one, two))
    if not a or not b:
        return False
    changed = [(a[i1:i2], b[j1:j2]) for tag, i1, i2, j1, j2 in _places(a, b) if tag != "equal"]
    if not all(x and y and all(map(_is_number, x + y)) and any(map(_digits, x + y)) for x, y in changed):
        return False
    return not changed or (keeps_facts(one, two) and keeps_facts(two, one))


def settled(sentence: str, other: str) -> bool:
    """Nothing left to ask a model: a whole sentence both recognizers wrote with the same Vietnamese words."""
    sentence, other = _nfc(sentence).strip(), _nfc(other)
    if not other or sentence[-1:] not in tuple(_END_MARKS) or not _same_words(sentence, other):
        return False
    return all(is_syllable(w) or _digits(w) for w in (m.group() for m in _tokens(sentence)))


def alike(heard: str, new: str) -> float:
    """How much `new` can be what `heard` was meant to be, 0 to 1: by sound (English read out the Vietnamese way) or by
    letters, whichever is closer."""
    import phien_am
    if max(len(heard), len(new)) > _LONGEST_CHANGE:
        return 0.0
    sounds = [nghe_sua.khoa_am("".join(phien_am.doc_cum(t).split())) for t in (heard, new)]
    letters = [re.sub(r"[^a-z0-9]", "", nghe_sua.bo_dau(t)) for t in (heard, new)]
    return max((difflib.SequenceMatcher(None, x, y, autojunk=False).ratio() if x and y else 0.0)
               for x, y in (sounds, letters))


def other_helps(sentence: str, other: str) -> bool:
    """The other recognizer has something this one lost: two or more words where this one wrote none, far more words in
    one place, or a foreign word where this one wrote syllables that sound like it ("Active" for "át tiếp")."""
    a, b = ([m.group() for m in _tokens(_nfc(t))] for t in (sentence, other))
    for tag, i1, i2, j1, j2 in _places(a, b):
        old, new, more = a[i1:i2], b[j1:j2], (j2 - j1) - (i2 - i1)
        if tag == "insert" and more >= 2 or more >= 4:
            return True
        if tag == "replace" and all(map(is_syllable, old)) and not any(is_syllable(w) or _digits(w) for w in new) \
                and alike(" ".join(old), " ".join(new)) >= ALIKE:
            return True
    return False


class _OtherHearing:
    """What the other recognizer wrote, by the place in the sentence as heard."""

    def __init__(self, heard: list, other: list):
        self.words, self.places = other, _places(heard, other) if other else []

    def at(self, i1: int, i2: int) -> list:
        """Its words where the heard words i1 to i2 stand."""
        spans = []
        for tag, a1, a2, b1, b2 in self.places:
            if tag != "equal":
                if a1 <= i2 and a2 >= i1:
                    spans.append((b1, b2))
            elif max(a1, i1) < min(a2, i2):
                spans.append((b1 + max(a1, i1) - a1, b1 + min(a2, i2) - a1))
        return self.words[min(s[0] for s in spans):max(s[1] for s in spans)] if spans else []


def _says(there: list, words: list) -> bool:
    return f" {' '.join(_keys(words))} " in f" {' '.join(_keys(there))} "


def _may_change(old: list, new: list, there: list, two_hearings: bool) -> bool:
    """One changed place, `old` as heard and `new` as rewritten: can it be a mishearing put right? `there`: what the
    other recognizer wrote in that place."""
    if "".join(_keys(old)) == "".join(_keys(new)):
        return True                                     # capitals, words written together or apart
    if new and _says(there, new):
        return True
    if any(map(_digits, old + new)) and any(map(_is_number, old)) and any(map(_is_number, new)):
        # The number itself was checked by keeps_facts before. What stands around it is a change like any other.
        old, new = ([w for w in words if not _is_number(w)] for words in (old, new))
        if not [w for w in old + new if _key(w) not in _SIGN_WORDS] or _keys(old) == _keys(new):
            return True
    if not new:
        return all(_key(w) in _FILLERS for w in old) or two_hearings and not there
    if not old:
        return False
    vietnamese = all(map(is_syllable, old)) and all(map(is_syllable, new))
    close = vietnamese and (len(old) != len(new) or _says(there, old))
    return alike(" ".join(old), " ".join(new)) >= (ALIKE_CLOSE if close else ALIKE)


def _said_twice(words: list, i1: int, i2: int) -> bool:
    """The words i1 to i2 stand right before or right behind themselves: said twice, written once."""
    keys, n = _keys(words), i2 - i1
    return keys[i1:i2] in (keys[max(0, i1 - n):i1], keys[i2:i2 + n])


def _starts_sentence(text: str, at: int) -> bool:
    before = text[:at].rstrip(" \"'“”(")
    return not before or before[-1] in _END_MARKS + ":\n"


def _upper_first(text: str) -> str:
    return text[:1].upper() + text[1:]


def _tidy(text: str) -> str:
    """No mark left standing alone where a word was taken out."""
    text = re.sub(r"\s+([,.;:!?…]+)(?=\s|$)", r"\1", " ".join(text.split()))
    return re.sub(r"[,;:]+([.!?…])", r"\1", re.sub(r"^[,.;:!?…\s]+(?=\s)\s*", "", text))


def keep_heard(heard: str, rewritten: str, other: str = "") -> tuple:
    """(`rewritten` without the changes that cannot be a mishearing, how many places went back to the words as heard).
    `other`: what the other recognizer wrote, also when it wrote the same words."""
    heard, rewritten = _nfc(heard), _nfc(rewritten)
    a, b = _tokens(heard), _tokens(rewritten)
    old_words, new_words = [m.group() for m in a], [m.group() for m in b]
    if not a or not b:
        return heard, 1
    second = _OtherHearing(old_words, [m.group() for m in _tokens(_nfc(other))])
    out, at, back = [], 0, 0
    for tag, i1, i2, j1, j2 in _places(old_words, new_words):
        old, new = old_words[i1:i2], new_words[j1:j2]
        if tag == "equal" or _may_change(old, new, second.at(i1, i2), bool(second.words)):
            continue
        gap = rewritten[b[j1 - 1].end():b[j1].start()] if 0 < j1 < len(b) else " "
        if not new and (_said_twice(old_words, i1, i2)
                        or not gap.isspace() and gap == gap.strip() and all(_key(w) in _SIGN_WORDS for w in old)):
            continue                                    # said twice, or a sign now: "5:30", "javisos.com"
        if not old and _digits(new_words[j1 - 1]) and all(_key(w) in _SIGN_WORDS for w in new):
            continue                                    # "5:30" written "5 giờ 30"
        back += 1
        words = heard[a[i1].start():a[i2 - 1].end()] if old else ""
        if new:
            start, end = b[j1].start(), b[j2 - 1].end()
            if _starts_sentence(rewritten, start):
                words = _upper_first(words)
            elif old and _starts_sentence(heard, a[i1].start()) and new[0][0].islower():
                words = words[:1].lower() + words[1:]   # its capital came from a full stop that is gone
        elif not j1 or j1 < len(b) and _starts_sentence(rewritten, b[j1].start()) \
                and _starts_sentence(heard, a[i1].start()):
            start, end = b[j1].span()                   # dropped at the start: back in front of the word that led
            led = new_words[j1]
            words = f"{_upper_first(words)} {old_words[i2] if led == _upper_first(old_words[i2]) else led}"
        elif j1 < len(b) and gap == gap.strip():        # dropped between two words that are one now ("Facebook/Google")
            start, end = b[j1 - 1].end(), b[j1].start()
            words = f" {words} "
        else:                                           # dropped further on: behind the word before it, and its sign
            start = end = b[j1 - 1].end() + len(re.match(r"[^\s\w.,;:!?…]*", rewritten[b[j1 - 1].end():]).group())
            words = " " + words
        out.append(rewritten[at:start] + words)
        at = end
    if not back:
        return " ".join(rewritten.split()), 0
    text = _tidy("".join(out) + rewritten[at:])
    return (_upper_first(text) if next(filter(str.isalpha, rewritten), "").isupper() else text), back
