"""Did a rewritten sentence keep its numbers and its "không"? (2026-12-27, moved out of transcript_fix.py)

A model that tidies up a dictation writes numbers its own way: "không chín tám bảy..." becomes 0987..., "2 triệu 5"
becomes 2.500.000, "7 giờ 30 tối" becomes 19:30, "không đồng" becomes "0 đồng". Those are the same facts, so every number
of both sentences is read into its value first, and the values are compared. A number that is gone, or a "không" that
came or went, means the rewrite is refused: it changes what is ordered while the sentence reads well, so nobody looks
twice. Where a phrase can be read two ways ("mười năm": 15, or 10 years) both readings count; where a "không" could be a
digit or a no, it is a no. A refusal only costs the polish, the words as heard stay.
"""
from __future__ import annotations

import re
import unicodedata
from typing import NamedTuple

_TOKEN = re.compile(r"(\d+(?:[.,]\d+)*)|[^\W\d_]+(?:['’][^\W\d_]+)?|:")
_THOUSANDS = re.compile(r"[1-9]\d{0,2}(?:[.,]\d{3})+")
_PHONE = re.compile(r"(?<![\d.,])0\d{1,3}(?:[-. ]\d{2,4}){2,4}(?![\d.,]*\d)")
_HALF_DAY_DOTS = re.compile(r"\b([ap])\.\s?m\b\.?")      # "7 p.m."
_POWERS = str.maketrans({"²": " 2", "³": " 3"})
_DIGIT = {"không": 0, "một": 1, "mốt": 1, "hai": 2, "ba": 3, "bốn": 4, "tư": 4, "năm": 5, "lăm": 5, "sáu": 6, "bảy": 7,
          "bẩy": 7, "tám": 8, "chín": 9, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
          "eight": 8, "nine": 9}
_TEN = {"mười": 10, "ten": 10, "eleven": 11, "twelve": 12}
_AFTER_TENS = {"lăm", "mốt", "tư"}
_TENS = {"mươi": 10, "chục": 10, "trăm": 100, "hundred": 100}
_SCALE = {"nghìn": 1000, "ngàn": 1000, "k": 1000, "thousand": 1000, "triệu": 10 ** 6, "tr": 10 ** 6, "million": 10 ** 6,
          "tỷ": 10 ** 9, "tỉ": 10 ** 9, "billion": 10 ** 9}
_POINT = {"phẩy", "chấm", "point"}
_HOUR = {"giờ", "h", "g", ":"}
_HALF_DAY = {"sáng", "am", "trưa", "chiều", "tối", "đêm", "pm"}
_LONGEST = 30      # digits; anything longer is an id, compared as it is written
_CODE_WORDS = 6    # this many digits read out in a row are a phone number or a code, also with a "không" at either end
# "dừng", "đúng", "chừa" become one of these by losing or gaining a mark, so each is listed only as it is written.
_NEGATIONS = {"không", "khong", "ko", "hông", "hong", "hổng", "khum", "đừng", "chưa", "chẳng", "chả", "chớ",
              "not", "never", "cannot", "dont", "without"}
# "không đồng" is a price only when nothing makes it a longer word ("không đồng ý", "không đồng thuận").
_AFTER_PRICE = {"cho", "một", "với", "và", "hay", "hoặc", "thôi", "nhé", "nha", "ạ", "rồi", "đến", "tới", "khi", "nếu"}
_BEFORE_HOUR = {"lúc", "từ", "đến", "tới", "vào", "trước", "sau"}


class _Word(NamedTuple):
    text: str
    number: bool       # written in digits
    joined: bool       # only spaces, or nothing, between it and the word before


class _Number(NamedTuple):
    start: int
    end: int
    values: frozenset  # what it is worth, one entry per way to read it
    parts: frozenset   # or: numbers that only stand next to each other
    sure: bool         # a number for certain, so a rewrite must keep it
    kind: str = ""     # "digits": read out one after the other; "time": on the clock; "half": "2 tiếng rưỡi"


def _words(text) -> list:
    text = unicodedata.normalize("NFC", str(text or "")).translate(_POWERS).lower()
    text = _HALF_DAY_DOTS.sub(r"\1m", text)
    text = _PHONE.sub(lambda m: d if 9 <= len(d := re.sub(r"\D", "", m.group())) <= 11 else m.group(), text)
    out, last = [], 0
    for m in _TOKEN.finditer(text):
        out.append(_Word(m.group(), bool(m.group(1)), not text[last:m.start()].strip()))
        last = m.end()
    return out


def _key(value) -> str:
    return str(int(value)) if value == int(value) else str(round(value, 6))


def _worth(token: str):
    """What a number written in digits is worth, or None for something else (a version, an IP address, a long id)."""
    digits = re.sub(r"\D", "", token)
    if len(digits) > _LONGEST:
        return None
    if digits == token or _THOUSANDS.fullmatch(token):
        return int(digits)
    head, *rest = re.split("[.,]", token)
    return float(f"{int(head)}.{int(rest[0]):0{len(rest[0])}d}") if len(rest) == 1 else None


def _single(w: _Word):
    return _worth(w.text) if w.number else _DIGIT.get(w.text)


def _decimals(words: list, i: int):
    """The digits after "phẩy" from `i` on: (them, where they end). "ba phẩy hai lăm" is 3,25."""
    tail = ""
    while i < len(words) and words[i].joined and (words[i].text in _DIGIT or words[i].text.isdecimal()) and len(tail) < 6:
        if tail and i + 1 < len(words) and words[i + 1].text in _TENS:
            break
        tail += words[i].text if words[i].number else str(_DIGIT[words[i].text])
        i += 1
    return tail, i


def _amount(words: list, i: int):
    """The number that starts at `i`, scale words and all ("2 triệu 5", "hai trăm năm mươi nghìn"), or None."""
    total, group, unit, scale, ten, sure, j = 0, 0, None, 0, 0, False, i    # ten: what a digit after `group` may stand for
    while j < len(words) and (j == i or words[j].joined):
        word, one = words[j].text, _single(words[j])
        if one is not None:
            # "hai lăm" is 25, unless more digits follow ("hai lăm sáu bảy..."), and "thứ hai tư vấn" is a Monday.
            if unit and word in _AFTER_TENS and not group and not (i and words[i - 1].text == "thứ") and not (j + 1 < len(words) and words[j + 1].text in _DIGIT):
                group, ten, unit, sure = unit * 10, 1, None, True
            if unit is not None:
                break
            unit, sure = one, sure or words[j].number
        elif word in _POINT and isinstance(group + (unit or 0), int) and (unit is not None or group):     # "hai mươi phẩy ba"
            tail, end = _decimals(words, j + 1)
            if not tail:
                break
            group, unit, ten, sure, j = 0, float(f"{group + (unit or 0)}.{int(tail):0{len(tail)}d}"), 0, True, end - 1
        elif word in _TEN and unit is None:
            group, ten, sure = group + _TEN[word], 1, True
        elif word in _TENS and unit is not None:
            group, unit, ten, sure = group + unit * _TENS[word], None, _TENS[word] // 10, True
        elif word in _SCALE and (group or unit is not None) and not (scale and _SCALE[word] >= scale):
            scale = _SCALE[word]
            total, group, unit, ten, sure = total + (group + (unit or 0)) * scale, 0, None, 0, True
        elif word in ("lẻ", "linh") and (group or total) and unit is None:
            ten = 1                  # "hai trăm lẻ năm" is 205, never 250
        elif word == "rưỡi" and unit is None and (group and ten > 1 or total and not group):
            total, j = total + (ten * 5 if group else scale / 2), j + 1
            break
        else:
            break
        j += 1
    if not (group or total or unit is not None):
        return None
    if words[j - 1].text in ("lẻ", "linh"):
        j -= 1
    base, rest, last = total + group, group + (unit or 0), words[j - 1].text
    values, parts = {base + (unit or 0)}, set()
    if unit is not None and group and ten > 1 and unit < 10:
        values.add(base + unit * ten)                           # "hai trăm năm"
    if total and rest and ten != 1 and isinstance(rest, int):   # "2 triệu 5", "2 triệu 500"
        if rest < 10:
            values.add(total + rest * scale / 10)
        elif rest < 1000 <= scale // 1000:
            values.add(total + rest * scale / 1000)
        parts = {total, rest}
    if unit is not None and base:
        sure = True
        if last in ("năm", "ba", "tư"):                         # "mười năm" is ten years
            values.add(base)
    return _Number(i, j, frozenset(map(_key, values)), frozenset(map(_key, parts)), sure)


def _read_out(words: list, i: int):
    """Digits said or written one after the other from `i` on ("không chín tám", "4 0 4", "7 30"), or None."""
    said, j, number = [], i, words[i].number
    while j < len(words) and (j == i or words[j].joined) and words[j].number == number:
        text = words[j].text
        if not (text.isdecimal() if number else text in _DIGIT):
            break
        if j > i and j + 1 < len(words) and words[j + 1].joined and (words[j + 1].text in _TENS or words[j + 1].text in _SCALE):
            break                                # the next number has begun: "hai ba trăm nghìn"
        said.append(text if number else str(_DIGIT[text]))
        j += 1
    if len(said) < 2:
        return None
    whole, first, last = "".join(said), words[i].text, words[j - 1].text
    readings = {whole} | ({whole[1:]} if first == "năm" else set())      # "năm hai không hai sáu": the year
    if last in ("năm", "không"):                                          # "hai lăm năm", "... ba hai một không"
        readings.add(whole[:-1])
    # Four and more digits are one code, "38 39 40 41" is a list.
    parts = frozenset(_plain(said)) if number and (len(said) < 4 or min(map(len, said)) > 1) else frozenset()
    dotted = {".".join(said)} if len(said) == 2 else set()                # "Claude 4 6" is Claude 4.6
    sure = number or len(said) >= _CODE_WORDS or any(_inner_zero(words, k, i, j) for k in range(i, j))
    return _Number(i, j, frozenset(_plain(readings) | dotted), parts, sure, "digits")


def _inner_zero(words: list, k: int, start: int, end: int) -> bool:
    """A "không" between two digits. Not "hai năm không một lần": two years, not once."""
    return words[k].text == "không" and start < k < end - 1 and words[k - 1].text != "năm"


def _plain(digits) -> set:
    """Digits by what they are worth, but a code by how it is written: 0987 is not 987."""
    return {d if len(d) > _LONGEST or (d[0] == "0" and len(d) > 2) else _key(int(d)) for d in digits}


def _numbers(words: list) -> list:
    out, i = [], 0
    while i < len(words):
        n, text = _amount(words, i), words[i].text
        if n is None and words[i].number:        # a version, an IP address, a long id
            n = _Number(i, i + 1, frozenset({text.replace(",", "."), re.sub(r"\D", "", text)}), frozenset(), True)
        elif n is not None and n.end == i + 1:
            n = _read_out(words, i) or n
            if n.end == i + 1 and text.isdecimal():
                n = n._replace(values=frozenset(_plain({text})))
            elif text == "không" and _zero(words, i, []):
                n = n._replace(sure=True)
        if n is not None:
            out.append(n)
        i = n.end if n is not None else i + 1
    return out


def _nearest(marks: list, start: int, end: int) -> str:
    """Of the "sáng", "tối", "pm"... at `marks`, the one nearest to the hour between `start` and `end`, or ""."""
    return min(((start - i if i < start else i - end + 1), text) for i, text in marks)[1] if marks else ""


def _minutes(words: list, n) -> int:
    """`n` as the minutes after an hour, or -1: "7 giờ 30" and "7 giờ 5 phút", not "7 giờ 2 người" or "6 giờ 12 giờ"."""
    after = words[n.end].text if n.end < len(words) and words[n.end].joined else ""
    found = [int(v) for v in n.values if len(v) <= 2 and v.isdecimal() and int(v) < 60]
    long_enough = after == "phút" or words[n.start - 1].text in ("h", ":") or any(v > 9 for v in found) or words[n.start].text[0] == "0"
    return found[0] if found and long_enough and after not in _HOUR and words[n.start].joined and not n.kind else -1


def _clock(hour: int, minute: int, half: str) -> int:
    """Minutes since midnight of an hour said with `half`."""
    if hour == 12:
        hour = 0 if half in ("am", "sáng", "đêm", "tối") else 12
    elif hour < 12 and (half in ("chiều", "tối", "pm") or half == "trưa" and hour < 10 or half == "đêm" and hour > 5):
        hour += 12
    return (hour * 60 + minute) % 1440


def _and_a_half(n, end: int):
    """`n` of something and a half: "2 tiếng rưỡi", also written "2,5 tiếng" or "2 tiếng 30 phút"."""
    worth = sorted(v for v in n.values if v.replace(".", "", 1).isdecimal() and len(v) <= _LONGEST)
    return _Number(n.start, end, frozenset(_key(float(v) + 0.5) for v in worth), frozenset({*worth[:1], "half"}), True, "half") \
        if worth else n


def _facts(words: list, rewritten: bool) -> list:
    """The numbers of the sentence, with the clock times put together from theirs."""
    numbers, out, i = _numbers(words), [], 0
    marks = [(k, w.text) for k, w in enumerate(words) if w.text in _HALF_DAY]
    while i < len(numbers):
        n, at = numbers[i], numbers[i].end
        i += 1
        hours = [int(v) for v in n.values if len(v) <= 2 and v.isdecimal() and int(v) <= 24]
        mark = words[at].text if at < len(words) and words[at].joined else ""
        if n.kind or not hours or not (mark in _HOUR or mark in ("am", "pm", "rưỡi")):
            after = words[at + 1].text if mark and at + 1 < len(words) and words[at + 1].joined else ""
            out.append(_and_a_half(n, at + 1 + (mark != "rưỡi")) if not n.kind and "rưỡi" in (mark, after) else n)
            continue
        hour, minute, end = max(hours), 30 if mark == "rưỡi" else 0, at + 1
        after = words[end].text if end < len(words) and words[end].joined and mark in _HOUR else ""
        follows = numbers[i] if i < len(numbers) and numbers[i].start == end + (after == "kém") and after else None
        if after == "rưỡi":
            minute, end = 30, end + 1
        elif follows and _minutes(words, follows) >= 0:
            minute, end, i = _minutes(words, follows) * (-1 if after == "kém" else 1), follows.end, i + 1
        half, said = _nearest(marks, n.start, end), hour * 60 + minute
        # "7 giờ 30" may come back as "7 giờ 30 tối", but a "tối" that was said is never lost or changed.
        keys = {f"t{_clock(hour, minute, half) if half else said}"} | ({f"any{said}"} if bool(half) == rewritten else set())
        if mark == "rưỡi" and not half:
            keys.add(_key(hour + 0.5))       # "2 rưỡi" may be no hour at all
        parts = {_key(hour)} | ({_key(abs(minute))} if minute else set()) if rewritten or not half else set()
        out.append(_Number(n.start, end, frozenset(keys), frozenset(parts), True, "time"))
    return out


def _keeps_numbers(a: list, b: list) -> bool:
    said, written = _facts(a, False), _facts(b, True)
    offered = [n.values | (n.parts if n.kind in ("digits", "half") else frozenset()) for n in written]
    plain = set().union(*(o for o, n in zip(offered, written) if n.kind != "time"))
    if "30" in plain:
        plain.add("half")
    everything = plain.union(*(n.values | n.parts for n in written if n.kind == "time"))
    known = set().union(*(n.values | n.parts for n in said))
    left, used_up, vanished, seen, place = list(written), False, set(), set(), 0
    for n in said:
        parts = n.parts and n.parts <= (plain if n.kind == "time" else everything)      # "5 giờ" may become "5 tiếng"
        if not n.values & everything and not parts:
            if n.sure:
                return False
            vanished |= {str(_DIGIT[w.text]) for w in a[n.start:n.end] if w.text in _DIGIT}
            continue
        twin = next((w for w in left if w.sure == n.sure and n.values & w.values), None) or \
            next((w for w in left if n.values & w.values), None)
        if twin:
            left.remove(twin)
        used_up = used_up or (n.sure and not parts and not (twin and twin.sure))
        # The first time each is said, in the order they were said: "ngày 5 tháng 3" is not "ngày 3 tháng 5".
        if not n.values & seen and (n.sure or "1" not in n.values):
            seen |= n.values
            spots = [i for i, o in enumerate(offered) if o & n.values]
            if spots and spots[-1] < place:
                return False
            place = next((i for i in spots if i >= place), place)
    # A number is short ("1 đơn hoàn, 1 đơn mới" turned into "4 đơn hoàn, 1 đơn mới", "năm đơn" into "sáu đơn"), and one
    # that nobody said is there. "hai ba trăm nghìn" written as 200-300 nghìn did say its 2.
    strangers = [w for w in left if not (w.values | w.parts) & known]
    return not (used_up and any(w.sure for w in strangers) or
                vanished and any(not {v.rstrip("0") for v in w.values | w.parts} & vanished for w in strangers))


def _zero(words: list, i: int, numbers: list) -> bool:
    """The "không" at `i` is the digit 0, not a no."""
    after = [w.text if w.joined else "" for w in words[i + 1:i + 3]] + ["", ""]
    if after[0] == "đồng":
        return after[1] == "" or after[1] in _AFTER_PRICE
    if after[0] in _POINT:
        return after[1] in _DIGIT or after[1][:1].isdecimal()
    if after[0] == "phần":
        return after[1] == "trăm"
    if after[0] == "giờ":
        return i > 0 and words[i - 1].text in _BEFORE_HOUR
    run = next((n for n in numbers if n.start <= i < n.end), None)
    if run is None or run.kind != "digits":
        return run is not None and run.start < i and after[0] == "trăm"         # "hai nghìn không trăm lẻ năm"
    return run.end - run.start >= _CODE_WORDS or _inner_zero(words, i, run.start, run.end)


def _negations(words: list) -> int:
    """How many times the sentence says no. A stuttered "không không" is one."""
    numbers = _numbers(words)
    return sum(1 for i, w in enumerate(words) if not (i and words[i - 1].text == w.text) and
               (w.text.endswith(("n't", "n’t")) or (w.text in _NEGATIONS and not (w.text == "không" and _zero(words, i, numbers)))))


def words_without_spelling(text: str) -> int:
    """How many words the sentence has when every number is one: ten digits read out become one phone number."""
    words = _words(text)
    return len(words) - sum(n.end - n.start - 1 for n in _numbers(words))


def keeps_facts(original: str, rewritten: str, other: str = "") -> bool:
    """False when a rewrite lost a number, or lost or made up a "không". `other`: a second hearing of the sentence,
    where a "không" the first one missed may come from."""
    a, b = _words(original), _words(rewritten)
    said, has = _negations(a), _negations(b)
    if said != has and not (has > said and _negations(_words(other)) >= has):
        return False
    return _keeps_numbers(a, b)
