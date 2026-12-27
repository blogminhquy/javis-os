"""Did a rewritten sentence keep its numbers and its "không"? (2026-12-27, moved out of transcript_fix.py)

A model that tidies up a dictation writes numbers its own way: "không chín tám bảy" becomes 0987, "15 phút" becomes
"mười lăm phút", "7 giờ 30 tối" becomes 19:30, "không đồng" becomes "0 đồng". Those are the same facts, so both
sentences are read into values before they are compared. A number that is gone, or a "không" that came or went, still
means the rewrite is refused: it changes what is ordered while the sentence reads well, so nobody looks twice.
"""
from __future__ import annotations

import re
import unicodedata

_TOKEN = re.compile(r"\d+(?:[.,]\d+)*|[^\W\d_]+(?:['’][^\W\d_]+)?|:")
_DIGIT_WORDS = {"không": 0, "một": 1, "mốt": 1, "hai": 2, "ba": 3, "bốn": 4, "tư": 4, "năm": 5, "lăm": 5, "sáu": 6,
                "bảy": 7, "bẩy": 7, "tám": 8, "chín": 9}
_SCALES = {"trăm": 100, "nghìn": 1000, "ngàn": 1000, "k": 1000, "triệu": 10 ** 6, "tr": 10 ** 6, "tỷ": 10 ** 9, "tỉ": 10 ** 9}
_NUMBER_WORDS = set(_DIGIT_WORDS) | {"mười", "mươi", "trăm", "nghìn", "ngàn", "triệu", "tỷ", "tỉ", "lẻ", "linh", "rưỡi"}
_LATE = {"chiều", "tối", "đêm", "trưa", "pm"}
_HOUR = {"giờ", "h", "g", ":", "pm"}
# "dừng", "đúng", "chừa" become one of these by losing or gaining a mark, so each is listed only as it is written.
_NEGATIONS = {"không", "khong", "hông", "hong", "hổng", "khum", "đừng", "chưa", "chẳng", "chả", "chớ",
              "not", "never", "cannot", "without"}
# "không đồng" is a price of zero, "không đồng ý" is a no.
_NO_WORDS_NEXT = {"ý", "tình", "bộ", "thời", "nhất", "hành", "đều", "nghĩa", "cảm", "loạt"}


def _tokens(text) -> list:
    return _TOKEN.findall(unicodedata.normalize("NFC", str(text or "")).lower())


_THOUSANDS = re.compile(r"\d{1,3}(?:[.,]\d{3})+")


def _amount(token: str) -> float:
    """What a number written in digits is worth: 1.500.000, 1,5 and 200 the Vietnamese or the English way."""
    if _THOUSANDS.fullmatch(token):
        return float(re.sub(r"\D", "", token))
    head, _, tail = token.replace(",", ".").partition(".")
    return float(f"{head}.{tail}") if tail.isdigit() else float(re.sub(r"\D", "", token))


def _parts(token: str) -> set:
    """3,5 may come back as "ba phẩy năm" or "3 phẩy 5": its two halves. A number with thousands is one number."""
    return set() if _THOUSANDS.fullmatch(token) else set(re.findall(r"\d+", token))


def _scaled(value: float, rest: list) -> float:
    """`value` times the scale words that follow it: 1,5 "triệu", 2 "triệu" "rưỡi"."""
    if rest and rest[0] in _SCALES:
        scale = _SCALES[rest[0]]
        value *= scale
        if rest[1:2] == ["rưỡi"]:
            value += scale / 2
    return value


def _key(value: float) -> str:
    return str(int(round(value)) if abs(value - round(value)) < 1e-6 else round(value, 6))


def _spoken_value(run: list) -> float:
    """"hai trăm nghìn" is 200000, "mười lăm" 15, "hai triệu rưỡi" and "hai triệu năm" 2500000."""
    total, group, digit, scale = 0.0, 0, None, 0
    for word in run:
        if word in _DIGIT_WORDS:
            digit = _DIGIT_WORDS[word]
        elif word == "mười":
            group, digit = group + 10, None
        elif word == "mươi":
            group, digit = group + 10 * (digit or 1), None
        elif word == "trăm":
            group, digit, scale = group + 100 * (1 if digit is None else digit), None, 100
        elif word == "rưỡi":
            total, digit = total + scale / 2, None
        elif word in _SCALES:
            total += (group + (digit or 0) or 1) * _SCALES[word]
            group, digit, scale = 0, None, _SCALES[word]
    if digit is not None and scale and len(run) > 1 and run[-2] in _SCALES:
        return total + group + digit * scale / 10
    return total + group + (digit or 0)


def _values(tokens: list) -> set:
    """Every number of the sentence, as digits: as written, with its scale, and read out of words."""
    out, i = set(), 0
    while i < len(tokens):
        if tokens[i][0].isdigit():
            out |= {re.sub(r"\D", "", tokens[i]), _key(_scaled(_amount(tokens[i]), tokens[i + 1:i + 3]))} | _parts(tokens[i])
            i += 1
        elif tokens[i] in _NUMBER_WORDS:
            j = i
            while j < len(tokens) and tokens[j] in _NUMBER_WORDS:
                j += 1
            run = tokens[i:j]
            out.add(_key(_spoken_value(run)))
            if run[-1] == "năm" and len(run) > 1:     # "mười năm" is ten years, not fifteen
                out.add(_key(_spoken_value(run[:-1])))
            for digits in re.findall(r"\d+", "".join(str(_DIGIT_WORDS[w]) if w in _DIGIT_WORDS else " " for w in run)):
                out |= {digits, *digits}              # a phone number read out, "hai lăm", or one digit by itself
            if "rưỡi" in run:
                out.add("30")                         # "bảy giờ rưỡi"
            i = j
        else:
            i += 1
    return out


def _keeps_numbers(a: list, b: list) -> bool:
    have, late_a, late_b = _values(b), bool(_LATE & set(a)), bool(_LATE & set(b))
    written = [re.sub(r"\D", "", t) for t in b if t[0].isdigit()]
    joined, long_one = "".join(written), any(len(w) >= 5 for w in written)
    for i, token in enumerate(a):
        if not token[0].isdigit():
            continue
        digits = re.sub(r"\D", "", token)
        same = {digits, _key(_scaled(_amount(token), a[i + 1:i + 3]))}
        if a[i + 1:i + 2] and a[i + 1] in _HOUR and len(digits) <= 2:
            hour = int(digits)
            if late_a and hour <= 12:
                same |= {str(hour + 12)} if hour < 12 else {"0", "00"}
            if late_b and 12 < hour < 24:
                same.add(str(hour - 12))
            same |= {str(hour), f"{hour:02d}"}
        if same & have or (_parts(token) and _parts(token) <= have):
            continue
        # The groups of a phone number come back joined or split another way; "2 trăm 50 nghìn" becomes 250.000.
        if not ((len(digits) >= 3 or long_one) and digits in joined):
            return False
    return True


def _negations(tokens: list) -> tuple:
    """(a real "no" in the sentence, a "không" that reads as the digit 0)."""
    real = zero = False
    for i, word in enumerate(tokens):
        if word == "không":
            after = next((t for t in tokens[i + 1:] if t != "không"), "")
            before = tokens[max(0, i - 2):i]
            follows = tokens[i + 2:i + 3]
            if (after and (after[0].isdigit() or after in _NUMBER_WORDS or after == "phẩy")) \
                    or (tokens[i + 1:i + 2] == ["đồng"] and not (follows and follows[0] in _NO_WORDS_NEXT)) \
                    or (len(before) == 2 and all(t in _DIGIT_WORDS for t in before)):
                zero = True
                continue
        if word in _NEGATIONS or word.endswith(("n't", "n’t")):
            real = True
    return real, zero


def _zeros(tokens: list) -> int:
    return sum(t.count("0") for t in tokens if t[0].isdigit())


def keeps_facts(original: str, rewritten: str, other: str = "") -> bool:
    """False when a rewrite lost a number, or lost or made up a "không". `other`: a second hearing of the sentence,
    where a "không" the first one missed may come from."""
    a, b = _tokens(original), _tokens(rewritten)
    if not _keeps_numbers(a, b):
        return False
    said, said_zero = _negations(a)
    has, has_zero = _negations(b)
    if said and not has:
        return False
    if said_zero and not (has or has_zero or _zeros(b) > _zeros(a)):
        return False
    return said or said_zero or not has or any(_negations(_tokens(other)))
