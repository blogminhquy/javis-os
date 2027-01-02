"""Read-only views of Excel, Word and PDF files for the dashboard's file viewer (2026-12-14).

Why it exists. Opening an .xlsx or a .docx in the Files page only offered a download, and a PDF relies on the
browser's own viewer, which a phone on Android does not have inside a page. The owner asked for a basic way to LOOK at
these three kinds of file inside Javis, on a phone first. Nothing here edits a file.

Three shapes come back, all plain JSON the dashboard draws itself:
  sheet  one worksheet as rows of shown text, a page of rows at a time (.xlsx, .xlsm)
  doc    headings, paragraphs, list items and tables in reading order (.docx)
  pages  the text of each page, a few pages at a time (.pdf)

XLSX and Word use the same size and DTD guards as doc_text. Only missing Excel results need the calculator.
The grid reads each sheet as a stream and stops at the row cap. A failure is a short code under "error"; the dashboard owns the wording.
"""
from __future__ import annotations

import datetime as _dt
import re
import threading
import zipfile
import xml.etree.ElementTree as ET
from collections import OrderedDict
from pathlib import Path

import doc_text
import sheet_edit
from doc_text import _local, _sheet_targets, _text_of, _xml_part

SHEET_SUFFIXES = doc_text.XLSX_SUFFIXES + ('.xls', '.csv')
SUFFIXES = SHEET_SUFFIXES + (".docx", ".pdf")

MAX_ROWS = doc_text.MAX_XLSX_ROWS      # rows with data read from one sheet
MAX_COLS = 200                         # columns drawn; a sheet wider than this says so
MAX_CELL_CHARS = 2000                  # one cell's text
PAGE_ROWS = 200                        # rows handed back per request
MAX_PAGE_ROWS = 500
MAX_FROZEN_ROWS = 3                    # top rows a sheet froze, kept in view while scrolling
MAX_DOC_BLOCKS = 4000
MAX_DOC_CHARS = 600_000
PDF_PAGES = 8                          # pages handed back per request
MAX_PDF_PAGES = 20
_CHUNK = 256 * 1024
_OLE_MAGIC = b"\xd0\xcf\x11\xe0"       # an old binary Office file, or one locked with a password

# Languages whose numbers read 1.234,5 (dot for thousands, comma for decimals).
_COMMA_DECIMAL = frozenset({"vi", "de", "fr", "es", "pt", "it", "id", "ru", "nl", "tr", "pl"})
# Languages that write a date as day/month/year with slashes; every other one gets the ISO form, which
# nobody misreads. A table, not a branch on one code (tests/python/test_lang_bat_bien.py).
_DAY_FIRST = frozenset({"vi", "fr", "es", "pt", "it", "id"})
_SWAP_SEPARATORS = str.maketrans({",": ".", ".": ","})

_cache: "OrderedDict[tuple, dict]" = OrderedDict()
_cache_lock = threading.Lock()
_CACHE_SIZE = 4


class _Refused(Exception):
    """A file this viewer will not read; `args[0]` is the code the dashboard shows a sentence for."""


def view(path, sheet: int = -1, offset: int = 0, limit: int = 0, lang: str = "") -> dict:
    """The view of one file. Never raises: a file that cannot be read comes back as {"error": code}."""
    p = Path(path)
    suf = p.suffix.lower()
    lang = (lang or "").split("-")[0].lower()
    try:
        if suf in SHEET_SUFFIXES:
            return _sheet_page(p, sheet, offset, limit, lang)
        if suf == ".docx":
            return _doc(p)
        if suf == ".pdf":
            return _pdf_pages(p, offset, limit)
        if suf == ".doc":
            return {"error": "old_format"}
        return {"error": "unsupported"}
    except (_Refused, sheet_edit.SheetError) as e:
        return {"error": e.args[0]}
    except zipfile.BadZipFile:
        return {"error": "locked_or_old" if _starts_with(p, _OLE_MAGIC) else "unreadable"}
    except Exception:      # noqa: BLE001 - a damaged or odd file must not take the request down
        return {"error": "unreadable"}


def _starts_with(p: Path, magic: bytes) -> bool:
    try:
        with open(p, "rb") as f:
            return f.read(len(magic)) == magic
    except OSError:
        return False


def _stream(z: zipfile.ZipFile, name: str, events=("end",)):
    """Yield (event, element) of one XML part without holding the whole tree. Same guards as doc_text._xml_part: a cap
    on the uncompressed size, and no DTD (entity expansion has no place in an Office file)."""
    try:
        info = z.getinfo(name)
    except KeyError:
        return
    if info.file_size > doc_text.MAX_XLSX_XML_BYTES:
        raise _Refused("too_big")
    parser = ET.XMLPullParser(events=events)
    tail = b""
    with z.open(info) as f:
        first = True
        while True:
            chunk = f.read(_CHUNK)
            if not chunk:
                break
            if first and chunk[:2] in (b"\xff\xfe", b"\xfe\xff"):
                raise _Refused("unreadable")      # not UTF-8: the DTD check below reads bytes
            first = False
            probe = tail + chunk
            if b"<!DOCTYPE" in probe or b"<!ENTITY" in probe:
                raise _Refused("unreadable")
            tail = chunk[-16:]
            parser.feed(chunk)
            yield from parser.read_events()
    parser.close()
    yield from parser.read_events()


# ---- Excel ----

_BUILTIN_NUMBER = {1: "0", 2: "0.00", 3: "#,##0", 4: "#,##0.00", 5: "#,##0", 6: "#,##0", 7: "#,##0.00", 8: "#,##0.00",
                   9: "0%", 10: "0.00%", 37: "#,##0", 38: "#,##0", 39: "#,##0.00", 40: "#,##0.00", 41: "#,##0",
                   42: "#,##0", 43: "#,##0.00", 44: "#,##0.00"}
# Built-in date and time formats (ECMA-376 18.8.30): (shows a date, shows a time).
_BUILTIN_DATE = {**{i: (True, False) for i in (14, 15, 16, 17, 27, 30, 36, 50, 57)},
                 **{i: (False, True) for i in (18, 19, 20, 21, 45, 46, 47)}, 22: (True, True)}
_GENERAL = ("general",)


def _first_section(code: str) -> str:
    """The part of a number format used for positive values (sections are split by ";" outside quotes)."""
    out, quoted, i = [], False, 0
    while i < len(code):
        ch = code[i]
        if ch == "\\" and not quoted:
            out.append(code[i:i + 2])
            i += 2
            continue
        if ch == '"':
            quoted = not quoted
        elif ch == ";" and not quoted:
            break
        out.append(ch)
        i += 1
    return "".join(out)


def _parse_format(code: str) -> tuple:
    """One number format as a small tuple the cell formatter understands:
    ("general",) | ("text",) | ("date", has_date, has_time) | ("elapsed",)
    | ("num", min_decimals, max_decimals, grouped, percent, thousands_scale, prefix, suffix)."""
    section = _first_section(code or "")
    if not section.strip() or section.strip().lower() == "general":
        return _GENERAL
    if re.search(r"\[h+\]|\[m+\]|\[s+\]", section.lower()):
        return ("elapsed",)
    bare = re.sub(r'"[^"]*"|\[[^\]]*\]|\\.|_.|\*.', "", section).lower()
    if re.search(r"[dyhs]", bare) or (re.search(r"m", bare) and not re.search(r"[0#?]", bare)):
        has_time = bool(re.search(r"[hs]", bare))
        return ("date", bool(re.search(r"[dy]", bare)) or not has_time, has_time)
    if "@" in bare and not re.search(r"[0#?]", bare):
        return ("text",)
    digits, before, after, i = [], [], [], 0
    while i < len(section):
        ch = section[i]
        if ch == '"':
            j = section.find('"', i + 1)
            j = len(section) if j < 0 else j
            lit, i = section[i + 1:j], j + 1
        elif ch == "\\":
            lit, i = section[i + 1:i + 2], i + 2
        elif ch == "[":
            j = section.find("]", i)
            j = len(section) - 1 if j < 0 else j
            inner = section[i + 1:j]
            lit, i = (inner[1:].split("-")[0] if inner.startswith("$") else ""), j + 1
        elif ch in "_*":
            lit, i = "", i + 2            # a blank as wide as the next character, or a fill character
        elif ch in "0#?.,%":
            digits.append(ch)
            i += 1
            continue
        elif ch in "Ee" and section[i + 1:i + 2] in ("+", "-"):
            return _GENERAL               # scientific notation: shown the way General shows it
        else:
            lit, i = ("" if ch in "()" else ch), i + 1
        (after if digits else before).append(lit)
    mask = "".join(digits)
    if not re.search(r"[0#?]", mask):
        return _GENERAL
    percent = "%" in mask
    whole, _, frac = mask.replace("%", "").partition(".")
    scale = len(whole) - len(whole.rstrip(","))
    lo = frac.count("0")
    hi = lo + frac.count("#") + frac.count("?")
    grouped = bool(re.search(r"[0#?],[0#?]", whole))
    prefix = re.sub(r"\s+", " ", "".join(before)).lstrip()
    suffix = re.sub(r"\s+", " ", "".join(after)).rstrip()
    return ("num", lo, hi, grouped, percent, scale, prefix, suffix)


def _cell_formats(z: zipfile.ZipFile) -> list:
    """The format of every cell style, indexed by the `s` attribute of a cell."""
    root = _xml_part(z, "xl/styles.xml")
    if root is None:
        return []
    custom = {}
    for el in root.iter():
        if _local(el.tag) == "numFmt":
            try:
                custom[int(el.get("numFmtId"))] = el.get("formatCode") or ""
            except (TypeError, ValueError):
                continue
    out = []
    for el in root:
        if _local(el.tag) != "cellXfs":
            continue
        for xf in (x for x in el if _local(x.tag) == "xf"):
            try:
                fid = int(xf.get("numFmtId") or 0)
            except ValueError:
                fid = 0
            if fid in custom:
                out.append(_parse_format(custom[fid]))
            elif fid in _BUILTIN_DATE:
                out.append(("date",) + _BUILTIN_DATE[fid])
            elif fid in _BUILTIN_NUMBER:
                out.append(_parse_format(_BUILTIN_NUMBER[fid]))
            else:
                out.append(("text",) if fid == 49 else _GENERAL)
    return out


def _localise(s: str, lang: str) -> str:
    return s.translate(_SWAP_SEPARATORS) if lang in _COMMA_DECIMAL else s


def _show_general(raw: str, lang: str) -> str:
    try:
        f = float(raw)
    except ValueError:
        return raw
    if f != f or f in (float("inf"), float("-inf")):
        return raw
    if f == int(f) and abs(f) < 1e15:
        return str(int(f))
    s = format(f, ".10g")            # drops the float noise of 0.1 + 0.2
    return s if "e" in s else _localise(s, lang)


def _show_number(raw: str, fmt: tuple, lang: str) -> str:
    _, lo, hi, grouped, percent, scale, prefix, suffix = fmt
    try:
        f = float(raw)
    except ValueError:
        return raw
    if percent:
        f *= 100
    if scale:
        f /= 1000 ** scale
    s = f"{abs(f):.{min(hi, 12)}f}"
    whole, _, frac = s.partition(".")
    while len(frac) > lo and frac.endswith("0"):
        frac = frac[:-1]
    if grouped:
        whole = f"{int(whole):,}"
    body = _localise(whole + ("." + frac if frac else ""), lang)
    negative = f < 0 and (whole.strip("0,") or frac.strip("0"))
    return ("-" if negative else "") + prefix + body + ("%" if percent else "") + suffix


def _show_date(raw: str, fmt: tuple, date1904: bool, lang: str) -> str:
    try:
        f = float(raw)
    except ValueError:
        return raw
    base = _dt.datetime(1904, 1, 1) if date1904 else _dt.datetime(1899, 12, 30)
    try:
        d = base + _dt.timedelta(seconds=round(f * 86400))
    except (OverflowError, ValueError):
        return raw
    if fmt[0] == "elapsed":
        total = round(f * 86400)
        sign, total = ("-" if total < 0 else ""), abs(total)
        return f"{sign}{total // 3600}:{total % 3600 // 60:02d}" + (f":{total % 60:02d}" if total % 60 else "")
    has_date, has_time = fmt[1], fmt[2]
    parts = []
    if has_date:
        parts.append(d.strftime("%d/%m/%Y" if lang in _DAY_FIRST else "%Y-%m-%d"))
    if has_time:
        parts.append(d.strftime("%H:%M:%S" if d.second else "%H:%M"))
    return " ".join(parts)


def _column_index(ref: str) -> int:
    """Zero-based column of a cell reference such as "AB12", or -1 when it has none."""
    n = 0
    for ch in ref or "":
        if "A" <= ch <= "Z":
            n = n * 26 + ord(ch) - 64
        elif "a" <= ch <= "z":
            n = n * 26 + ord(ch) - 96
        else:
            break
    return n - 1


def _shown(c, shared: list, formats: list, date1904: bool, lang: str) -> tuple:
    """(text a person sees in the cell, True when it is a number or a date) of one <c> element."""
    kind = c.get("t") or "n"
    raw, formula, inline = "", "", None
    for ch in c:
        tag = _local(ch.tag)
        if tag == "v":
            raw = ch.text or ""
        elif tag == "f":
            formula = "=" + ch.text if ch.text else ""
        elif tag == "is":
            inline = ch
    if kind == "s":
        try:
            return shared[int(raw)], False
        except (ValueError, IndexError):
            return raw, False
    if kind == "inlineStr":
        return (_text_of(inline) if inline is not None else ""), False
    if kind == "b":
        return ("TRUE" if raw == "1" else "FALSE" if raw == "0" else raw), False
    if kind in ("e", "str"):
        return raw, False
    if not raw:
        return formula, False          # a formula no program has calculated yet: show what the cell holds
    try:
        fmt = formats[int(c.get("s") or 0)]
    except (ValueError, IndexError):
        fmt = _GENERAL
    if fmt[0] == "num":
        return _show_number(raw, fmt, lang), True
    if fmt[0] in ("date", "elapsed"):
        return _show_date(raw, fmt, date1904, lang), True
    return _show_general(raw, lang), fmt[0] != "text"


def _load_sheet(p: Path, index: int, lang: str) -> dict:
    with zipfile.ZipFile(p) as z:
        for info in z.infolist():
            if info.filename.startswith("xl/") and info.filename.endswith(".xml") \
                    and "/worksheets/" not in info.filename and info.file_size > doc_text.MAX_XLSX_XML_BYTES:
                raise _Refused("too_big")      # the workbook's own parts; a sheet is checked when it is opened
        try:
            sheets = _sheet_targets(z)
        except ValueError:
            raise _Refused("unreadable") from None
        if not sheets:
            raise _Refused("empty")
        shown = [i for i, s in enumerate(sheets) if not s[2]] or list(range(len(sheets)))
        if index not in shown:
            index = shown[0]
        shared = []
        for _, el in _stream(z, "xl/sharedStrings.xml"):
            if _local(el.tag) == "si":
                shared.append(_text_of(el)[:MAX_CELL_CHARS])
                el.clear()
        formats = _cell_formats(z)
        wb = _xml_part(z, "xl/workbook.xml")
        date1904 = any(_local(el.tag) == "workbookPr" and (el.get("date1904") or "").lower() in ("1", "true")
                       for el in wb.iter())
        rows, ncols, frozen, last = [], 0, 0, 0
        formulas, resolve = {}, doc_text._formula_results(p)
        rows_cut = cols_cut = False
        for _, el in _stream(z, sheets[index][1]):
            tag = _local(el.tag)
            if tag == "pane":
                if (el.get("state") or "").startswith("frozen"):
                    try:
                        frozen = min(MAX_FROZEN_ROWS, max(0, int(float(el.get("ySplit") or 0))))
                    except ValueError:
                        frozen = 0
                continue
            if tag != "row":
                continue
            try:
                number = int(el.get("r") or last + 1)
            except ValueError:
                number = last + 1
            last = number
            cells, numeric, col = [], [], -1
            for c in el:
                if _local(c.tag) != "c":
                    continue
                at = _column_index(c.get("r"))
                col = at if at >= 0 else col + 1
                if col >= MAX_COLS:
                    cols_cut = True
                    break
                f = resolve(c, sheets[index][0])
                if f is not None and f.text:
                    formulas.setdefault(number, {})[str(col)] = "=" + f.text[:MAX_CELL_CHARS]
                text, is_number = _shown(c, shared, formats, date1904, lang)
                if text == "" and f is None:
                    continue
                if len(cells) <= col:
                    cells.extend([""] * (col + 1 - len(cells)))
                cells[col] = text[:MAX_CELL_CHARS]
                if is_number:
                    numeric.append(col)
            el.clear()
            if not cells:
                continue
            if len(rows) >= MAX_ROWS:
                rows_cut = True
                break
            ncols = max(ncols, len(cells))
            rows.append((number, cells, numeric))
    # Rows a sheet froze are only kept in view when they are its first rows, the usual header.
    if frozen and [r[0] for r in rows[:frozen]] != list(range(1, frozen + 1)):
        frozen = 0
    return {"sheets": [{"id": i, "name": sheets[i][0]} for i in shown], "sheet": index, "rows": rows, "cols": ncols,
            "frozen": frozen, "formulas": formulas, "rows_cut": rows_cut, "cols_cut": cols_cut}


def _sheet_page(p: Path, index: int, offset: int, limit: int, lang: str) -> dict:
    st = p.stat()
    key = (str(p), sheet_edit.version(st), index, lang)
    with _cache_lock:
        data = _cache.get(key)
        if data is not None:
            _cache.move_to_end(key)
    if data is None:
        if p.suffix.lower() in (".csv", ".xls"):
            data = sheet_edit.table(p, index, MAX_ROWS, MAX_COLS, MAX_CELL_CHARS)
        else:
            data = _load_sheet(p, index, lang)
        with _cache_lock:
            _cache[key] = data
            _cache[(str(p), sheet_edit.version(st), data["sheet"], lang)] = data
            while len(_cache) > _CACHE_SIZE:
                _cache.popitem(last=False)
    offset = max(0, offset)
    limit = min(MAX_PAGE_ROWS, limit) if limit > 0 else PAGE_ROWS
    part = data["rows"][offset:offset + limit]
    rows = []
    for number, cells, numeric in part:
        row = {"r": number, "c": cells}
        if numeric:
            row["n"] = numeric
        if number in data.get("formulas", {}):
            row["f"] = data["formulas"][number]
        rows.append(row)
    total = len(data["rows"])
    return {"kind": "sheet", "version": sheet_edit.version(st), "sheets": data["sheets"], "sheet": data["sheet"], "cols": data["cols"], "total": total,
            "offset": offset, "rows": rows, "more": offset + len(part) < total, "frozen": data["frozen"],
            "rows_cut": data["rows_cut"], "cols_cut": data["cols_cut"]}


# ---- Word ----

_W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_R_ID = f"{{{doc_text._REL_NS}}}id"
_SAFE_LINK = re.compile(r"^(https?://|mailto:)", re.I)
_ROMAN = ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"), (40, "xl"), (10, "x"),
          (9, "ix"), (5, "v"), (4, "iv"), (1, "i"))


def _w(el, name: str):
    """A direct child of `el` by local name (Word files do not always bind the usual prefix)."""
    for ch in el:
        if _local(ch.tag) == name:
            return ch
    return None


def _val(el) -> str:
    if el is None:
        return ""
    return el.get(f"{{{_W}}}val") or next((v for k, v in el.attrib.items() if _local(k) == "val"), "")


def _on(props, name: str) -> bool:
    """True when a run property such as <w:b/> is present and not switched off."""
    el = _w(props, name) if props is not None else None
    return el is not None and _val(el).lower() not in ("0", "false", "none")


def _roman(n: int) -> str:
    out = []
    for value, mark in _ROMAN:
        while n >= value:
            out.append(mark)
            n -= value
    return "".join(out)


def _letters(n: int) -> str:
    out = ""
    while n > 0:
        n, rem = divmod(n - 1, 26)
        out = chr(97 + rem) + out
    return out


def _list_mark(kind: str, n: int) -> str:
    if kind == "bullet":
        return ""
    if kind in ("lowerLetter", "upperLetter"):
        s = _letters(n)
        return (s.upper() if kind == "upperLetter" else s) + "."
    if kind in ("lowerRoman", "upperRoman"):
        s = _roman(n)
        return (s.upper() if kind == "upperRoman" else s) + "."
    return f"{n}."


class _DocReader:
    def __init__(self, z: zipfile.ZipFile):
        self.blocks, self.chars, self.cut = [], 0, False
        self.heading = {}        # paragraph style id -> heading level
        self.numbering = {}      # numId -> {level: number format}
        self.counters = {}       # (numId, level) -> last number given out
        self.links = {}          # relationship id -> address
        self._styles(z)
        self._numbering(z)
        rels = _xml_part(z, "word/_rels/document.xml.rels")
        for el in (rels if rels is not None else ()):
            target = el.get("Target") or ""
            if (el.get("TargetMode") or "") == "External" and _SAFE_LINK.match(target):
                self.links[el.get("Id")] = target

    def _styles(self, z):
        root = _xml_part(z, "word/styles.xml")
        for st in (root if root is not None else ()):
            if _local(st.tag) != "style":
                continue
            sid = next((v for k, v in st.attrib.items() if _local(k) == "styleId"), "")
            name = _val(_w(st, "name")).lower()
            m = re.match(r"heading (\d)", name)
            level = int(m.group(1)) if m else 1 if name == "title" else 2 if name == "subtitle" else 0
            if not level:
                ppr = _w(st, "pPr")
                outline = _val(_w(ppr, "outlineLvl")) if ppr is not None else ""
                level = int(outline) + 1 if outline.isdigit() and int(outline) < 6 else 0
            if level and sid:
                self.heading[sid] = min(level, 4)

    def _numbering(self, z):
        root = _xml_part(z, "word/numbering.xml")
        if root is None:
            return
        abstract = {}
        for el in root:
            if _local(el.tag) != "abstractNum":
                continue
            aid = next((v for k, v in el.attrib.items() if _local(k) == "abstractNumId"), "")
            levels = {}
            for lvl in el:
                if _local(lvl.tag) == "lvl":
                    at = next((v for k, v in lvl.attrib.items() if _local(k) == "ilvl"), "0")
                    levels[at] = _val(_w(lvl, "numFmt")) or "decimal"
            abstract[aid] = levels
        for el in root:
            if _local(el.tag) == "num":
                nid = next((v for k, v in el.attrib.items() if _local(k) == "numId"), "")
                self.numbering[nid] = abstract.get(_val(_w(el, "abstractNumId")), {})

    def _runs(self, node, out: list, href: str = ""):
        for ch in node:
            tag = _local(ch.tag)
            if tag == "r":
                props = _w(ch, "rPr")
                style = {}
                if _on(props, "b"):
                    style["b"] = 1
                if _on(props, "i"):
                    style["i"] = 1
                if _on(props, "u"):
                    style["u"] = 1
                if _on(props, "strike"):
                    style["x"] = 1
                if href:
                    style["href"] = href
                for part in ch:
                    kind = _local(part.tag)
                    text = None
                    if kind == "t":
                        text = part.text or ""
                    elif kind == "tab":
                        text = "\t"
                    elif kind in ("br", "cr"):
                        text = "\n"
                    elif kind in ("drawing", "pict", "object"):
                        out.append({"img": 1})
                    if text:
                        same = out and "img" not in out[-1] and {k: v for k, v in out[-1].items() if k != "s"} == style
                        if same:
                            out[-1]["s"] += text
                        else:
                            out.append({"s": text, **style})
            elif tag == "hyperlink":
                self._runs(ch, out, self.links.get(ch.get(_R_ID) or "", ""))
            elif tag in ("ins", "smartTag", "sdt", "sdtContent", "fldSimple"):
                self._runs(ch, out, href)

    def _add(self, block: dict, chars: int) -> bool:
        if len(self.blocks) >= MAX_DOC_BLOCKS or self.chars + chars > MAX_DOC_CHARS:
            self.cut = True
            return False
        self.blocks.append(block)
        self.chars += chars
        return True

    def _paragraph(self, p):
        ppr = _w(p, "pPr")
        runs = []
        self._runs(p, runs)
        if not any(r.get("img") or r.get("s", "").strip() for r in runs):
            return
        chars = sum(len(r.get("s", "")) for r in runs)
        style = _val(_w(ppr, "pStyle")) if ppr is not None else ""
        num = _w(ppr, "numPr") if ppr is not None else None
        level = self.heading.get(style, 0)
        if level:
            self._add({"t": "h", "level": level, "runs": runs}, chars)
            return
        if num is not None and _val(_w(num, "numId")) not in ("", "0"):
            nid, depth = _val(_w(num, "numId")), _val(_w(num, "ilvl")) or "0"
            kind = self.numbering.get(nid, {}).get(depth, "bullet")
            n = self.counters.get((nid, depth), 0) + 1
            self.counters[(nid, depth)] = n
            for key in [k for k in self.counters if k[0] == nid and k[1].isdigit() and depth.isdigit()
                        and int(k[1]) > int(depth)]:
                del self.counters[key]
            self._add({"t": "li", "level": min(int(depth), 6) if depth.isdigit() else 0, "mark": _list_mark(kind, n),
                       "runs": runs}, chars)
            return
        block = {"t": "p", "runs": runs}
        align = _val(_w(ppr, "jc")) if ppr is not None else ""
        if align in ("center", "right", "end"):
            block["align"] = "right" if align == "end" else align
        self._add(block, chars)

    def _cell_text(self, cell) -> tuple:
        lines, bold = [], True
        for el in cell.iter():
            if _local(el.tag) != "p":
                continue
            runs = []
            self._runs(el, runs)
            text = "".join(r.get("s", "") for r in runs).strip()
            if text:
                lines.append(text)
                bold = bold and all(r.get("b") for r in runs if r.get("s", "").strip())
        return "\n".join(lines), bool(lines) and bold

    def _table(self, tbl):
        rows, chars = [], 0
        for tr in tbl:
            if _local(tr.tag) != "tr":
                continue
            cells = []
            for tc in tr:
                if _local(tc.tag) != "tc":
                    continue
                text, bold = self._cell_text(tc)
                cell = {"s": text}
                props = _w(tc, "tcPr")
                span = _val(_w(props, "gridSpan")) if props is not None else ""
                if span.isdigit() and int(span) > 1:
                    cell["span"] = min(int(span), 50)
                if bold:
                    cell["b"] = 1
                chars += len(text)
                cells.append(cell)
            if cells:
                rows.append(cells)
        if rows:
            self._add({"t": "table", "rows": rows}, chars)

    def body(self, node):
        for el in node:
            if self.cut:
                return
            tag = _local(el.tag)
            if tag == "p":
                self._paragraph(el)
            elif tag == "tbl":
                self._table(el)
            elif tag in ("sdt", "sdtContent"):
                self.body(el)


def _doc(p: Path) -> dict:
    with zipfile.ZipFile(p) as z:
        try:
            info = z.getinfo("word/document.xml")
        except KeyError:
            raise _Refused("unreadable") from None
        if info.file_size > doc_text.MAX_DOCX_XML_BYTES:
            raise _Refused("too_big")
        try:
            root = _xml_part(z, "word/document.xml")
            reader = _DocReader(z)
        except ValueError:
            raise _Refused("unreadable") from None
    body = _w(root, "body")
    if body is None:
        raise _Refused("unreadable")
    reader.body(body)
    return {"kind": "doc", "blocks": reader.blocks, "cut": reader.cut}


# ---- PDF ----

_LIST_START = re.compile(r"^\s*([-*•▪◦·]|\(?\d{1,3}[.)]|\(?[a-zA-Z][.)])\s")


def _reflow(text: str) -> str:
    """Join the lines of one paragraph. A PDF breaks a line at the width of its page; kept as they are those lines wrap
    a second time on a phone and read ragged. A line counts as the end of a paragraph when it stops well short of the
    page's long lines, or when the next line starts a list item."""
    lines = [ln.rstrip() for ln in text.replace("\r", "").split("\n")]
    lengths = sorted(len(ln) for ln in lines if ln.strip())
    if not lengths:
        return ""
    full = lengths[min(len(lengths) - 1, int(len(lengths) * 0.9))]
    if full < 40:
        return "\n".join(lines).strip()           # short lines throughout: a table, a form, a poem
    out, cur = [], ""
    for i, ln in enumerate(lines):
        if not ln.strip():
            if cur:
                out.append(cur)
                cur = ""
            if out and out[-1] != "":
                out.append("")
            continue
        cur = (cur + " " + ln.strip()) if cur else ln.strip()
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        if len(ln) < full * 0.75 or not nxt.strip() or _LIST_START.match(nxt):
            out.append(cur)
            cur = ""
    if cur:
        out.append(cur)
    return "\n".join(out).strip()


def _pdf_pages(p: Path, offset: int, limit: int) -> dict:
    try:
        import pypdf
    except ImportError:
        raise _Refused("no_pdf_reader") from None
    reader = pypdf.PdfReader(str(p))
    if reader.is_encrypted:
        try:
            if not reader.decrypt(""):
                raise _Refused("locked")
        except _Refused:
            raise
        except Exception:      # noqa: BLE001 - an encryption this build cannot open
            raise _Refused("locked") from None
    total = len(reader.pages)
    offset = max(0, min(offset, total))
    limit = min(MAX_PDF_PAGES, limit) if limit > 0 else PDF_PAGES
    pages = []
    for n in range(offset, min(total, offset + limit)):
        try:
            text = reader.pages[n].extract_text() or ""
        except Exception:      # noqa: BLE001 - one bad page must not hide the others
            text = ""
        page = {"n": n + 1, "text": _reflow(text)}
        if len(re.sub(r"\s", "", text)) < doc_text.PDF_PAGE_MIN_CHARS:
            page["image_only"] = True
        pages.append(page)
    return {"kind": "pages", "total": total, "offset": offset, "pages": pages, "more": offset + len(pages) < total}
