"""What the rewrite of a dictation may change, and when there is nothing to rewrite (2026-12-31).

The rewrite (transcript_fix.py) is there for words the ear got wrong, above all English words inside a Vietnamese
sentence. A model that is asked to correct a sentence also tidies it: it drops a word, picks a synonym, swaps a name it
knows better. Each of those turns a sentence that was heard right into one that was never said. Two rules, no model:

  - `settled`: the ear and the browser wrote the same words, and every word is one of Vietnamese (or a number, or a name
    from the list). Two recognizers built by different people do not mishear a word the same way often, so nothing is
    asked and the sentence lands at once. A sentence with an English word in it is always asked about: where one is,
    another may be written down by its sound, and both recognizers do that alike.
  - `keep_heard`: of a rewrite, only the changes that can be a mishearing are taken: the new word sounds or is spelled
    like what was heard, or the other recognizer wrote it. Everything else goes back to the words as heard.

Vietnamese only: `keep_heard` compares word by word and by Vietnamese sound, which says nothing about other languages.
Pure functions, no settings and no network. Tested in
`tests/python/test_heard_words.py`.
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
không một mốt hai ba bốn tư năm lăm sáu bảy bẩy tám chín mười mươi chục trăm nghìn ngàn triệu tỷ tỉ lẻ linh rưỡi phẩy chấm
phần giờ phút
""".split())
# Sounds made while thinking. A recognizer writes them down, a rewrite may leave them out.
_FILLERS = frozenset("ừ ừm ờ ờm à ơ ạ ừa hừm um uh uhm er".split())
# How much alike the heard and the new word must sound (or be spelled), 0 to 1.
ALIKE = 0.5
# Both recognizers wrote the Vietnamese word that is changed: only for one that sounds nearly the same.
ALIKE_BOTH_HEARD = 0.75


def _key(word: str) -> str:
    return unicodedata.normalize("NFC", word).casefold()


def _tokens(text) -> list:
    return list(_WORD.finditer(str(text or "")))


def is_syllable(word: str) -> bool:
    """The spelling of a Vietnamese syllable, tone and vowel marks aside. "team" and "link" are none, "top" is one."""
    plain = nghe_sua.bo_dau(word)
    return any(plain.startswith(o) and plain[len(o):] in _RIMES for o in _ONSETS)


def _is_number(words: list) -> bool:
    return bool(words) and all(_key(w) in _NUMBER_WORDS or any(c.isdigit() for c in w) for w in words)


def _changes(a: list, b: list) -> list:
    """(i1, i2, j1, j2) of every place where the words `a` and `b` differ."""
    match = difflib.SequenceMatcher(None, [_key(w) for w in a], [_key(w) for w in b], autojunk=False)
    return [op[1:] for op in match.get_opcodes() if op[0] != "equal"]


def same_words(one: str, two: str) -> bool:
    """The two texts say the same, word for word. A number may be written in its own way ("mười hai", "12", "10%")."""
    a, b = ([m.group() for m in _tokens(t)] for t in (one, two))
    if not a or not b:
        return False
    places = _changes(a, b)
    if any(not (_is_number(a[i1:i2]) and _is_number(b[j1:j2])) for i1, i2, j1, j2 in places):
        return False
    return not places or (keeps_facts(one, two) and keeps_facts(two, one))


def settled(sentence: str, other: str, known=()) -> bool:
    """Nothing left to ask a model: both recognizers wrote these words, and none of them can be an English word written
    down by its sound. `known`: names whose spelling is sure."""
    if not other or not same_words(sentence, other):
        return False
    sure = {_key(w) for term in known for w in str(term).split()}
    return all(is_syllable(w) or _key(w) in sure or any(c.isdigit() for c in w)
               for w in (m.group() for m in _tokens(sentence)))


def alike(heard: str, new: str) -> float:
    """How much `new` can be what `heard` was meant to be, 0 to 1: by sound (English read out the Vietnamese way) or by
    letters, whichever is closer."""
    import phien_am
    sounds = [nghe_sua.khoa_am("".join(phien_am.doc_cum(t).split())) for t in (heard, new)]
    letters = [re.sub(r"[^a-z0-9]", "", nghe_sua.bo_dau(t)) for t in (heard, new)]
    return max((difflib.SequenceMatcher(None, x, y, autojunk=False).ratio() if x and y else 0.0)
               for x, y in (sounds, letters))


def _says(text_keys: str, words: list) -> bool:
    return bool(words) and f" {' '.join(map(_key, words))} " in text_keys


def _may_change(old: list, new: list, other_keys: str) -> bool:
    """One changed place, `old` as heard and `new` as rewritten: can it be a mishearing put right?"""
    if "".join(map(_key, old)) == "".join(map(_key, new)):
        return True                                     # capitals, words written together or apart
    if any(c.isdigit() for w in old + new for c in w) or _is_number(old) and _is_number(new):
        return True                                     # keeps_facts has read every number already
    if _says(other_keys, new):
        return True
    if not new:
        return all(_key(w) in _FILLERS for w in old) or bool(other_keys) and not _says(other_keys, old)
    if not old:
        return False
    vietnamese = all(map(is_syllable, old)) and all(map(is_syllable, new))
    both = vietnamese and _says(other_keys, old)
    return alike(" ".join(old), " ".join(new)) >= (ALIKE_BOTH_HEARD if both else ALIKE)


def _fit_case(words: str, starts_here: bool, started_there: bool) -> str:
    """Words put back into a sentence that is cut differently: a capital at its start, none left over in the middle."""
    if starts_here:
        return words[:1].upper() + words[1:]
    first = words.split(" ", 1)[0]
    return words[:1].lower() + words[1:] if started_there and first[1:].islower() and is_syllable(first) else words


def _starts_sentence(text: str, at: int) -> bool:
    before = text[:at].rstrip(" \"'“”(")
    return not before or before[-1] in ".!?…:\n"


def _said_twice(words: list, i1: int, i2: int) -> bool:
    """The words i1 to i2 stand right before or right behind themselves: said twice, written once."""
    keys, n = [_key(w) for w in words], i2 - i1
    return keys[i1:i2] in (keys[max(0, i1 - n):i1], keys[i2:i2 + n])


def keep_heard(heard: str, rewritten: str, other: str = "") -> tuple:
    """(`rewritten` without the changes that cannot be a mishearing, how many places went back to the words as heard)."""
    a, b = _tokens(heard), _tokens(rewritten)
    old_words, new_words = [m.group() for m in a], [m.group() for m in b]
    other_keys = " " + " ".join(_key(m.group()) for m in _tokens(other)) + " " if other else ""
    out, at, back = [], 0, 0
    for i1, i2, j1, j2 in _changes(old_words, new_words):
        old, new = old_words[i1:i2], new_words[j1:j2]
        if _may_change(old, new, other_keys) or not new and _said_twice(old_words, i1, i2):
            continue
        back += 1
        words = heard[a[i1].start():a[i2 - 1].end()] if old else ""
        first_heard = bool(old) and _starts_sentence(heard, a[i1].start())
        if new:
            start, end = b[j1].start(), b[j2 - 1].end()
            words = _fit_case(words, _starts_sentence(rewritten, start), first_heard)
        elif j1 < len(b) and _starts_sentence(rewritten, b[j1].start()) and (first_heard or not j1):
            start, end = b[j1].span()                   # dropped at the start: back in front of the word that led
            words = f"{_fit_case(words, True, True)} {old_words[i2]}"
        else:                                           # dropped further on: back behind the word before it
            start = end = b[j1 - 1].end()
            words = " " + _fit_case(words, False, first_heard)
        out.append(rewritten[at:start] + words)
        at = end
    text = " ".join(("".join(out) + rewritten[at:]).split())
    return (text[:1].upper() + text[1:] if rewritten[:1].isupper() else text), back
