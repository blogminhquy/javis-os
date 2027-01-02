"""Spreadsheet I/O shared by the Files editor and the vault tools. Callers authorize the path."""

from __future__ import annotations

import csv
import datetime as dt
import io
import os
import re
import tempfile
import threading
import warnings
import zipfile
from pathlib import Path

MAX_BYTES = 20 * 1024 * 1024
MAX_CELLS = 500_000
_LOCK = threading.Lock()
OFFICE = (".xlsx", ".xlsm", ".xlxs", ".xls")
UNSUPPORTED = "unsupported"


class SheetError(ValueError):
    """A short code translated by the dashboard."""


def version(st):
    return f"{st.st_mtime_ns}:{st.st_size}:{st.st_ino}"


def _check(p, expected=None):
    st = p.stat()
    if expected is not None and version(st) != expected:
        raise SheetError("changed")
    if st.st_size > MAX_BYTES:
        raise SheetError("too_big")
    return st


def csv_text(p):
    _check(p)
    raw = p.read_bytes()
    encoding = "utf-8"
    for marker, codec in ((b"\xef\xbb\xbf", "utf-8"), (b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be")):
        if raw.startswith(marker):
            return raw[len(marker) :].decode(codec), marker, codec
    try:
        return raw.decode(encoding), b"", encoding
    except UnicodeDecodeError:
        return raw.decode("cp1252"), b"", "cp1252"


def _csv(text):
    try:
        delim = csv.Sniffer().sniff(text[:8192], delimiters=",;\t|").delimiter
    except csv.Error:
        first = text.split("\n", 1)[0]
        delim = max(",;\t|", key=first.count)
    rows = []
    count = 0
    for row in csv.reader(io.StringIO(text, newline=""), delimiter=delim, strict=True):
        count += max(1, len(row))
        if count > MAX_CELLS:
            raise SheetError("too_big")
        rows.append(row)
    return rows, delim


def _legacy(p):
    import xlrd

    _check(p)
    try:
        return xlrd.open_workbook(file_contents=p.read_bytes(), on_demand=True, ragged_rows=True)
    except Exception as exc:
        raise SheetError("old_format") from exc


def _legacy_rows(book, index):
    import xlrd

    sheet = book.sheet_by_index(index)
    count = 0
    for i in range(sheet.nrows):
        count += max(1, sheet.row_len(i))
        if count > MAX_CELLS:
            raise SheetError("too_big")
        row = []
        for c in sheet.row(i):
            v = c.value
            if c.ctype == xlrd.XL_CELL_DATE:
                v = xlrd.xldate_as_datetime(v, book.datemode)
                if v.time() == dt.time():
                    v = v.date()
            elif c.ctype == xlrd.XL_CELL_BOOLEAN:
                v = bool(v)
            elif c.ctype == xlrd.XL_CELL_ERROR:
                v = xlrd.error_text_from_code.get(v, "#ERROR")
            elif isinstance(v, float) and v.is_integer():
                v = int(v)
            row.append(v)
        yield row


def table(p, index, max_rows, max_cols, max_chars):
    def build(names, rows):
        result = {
            "sheets": names,
            "sheet": index,
            "frozen": 0,
            "rows": [],
            "cols": 0,
            "rows_cut": False,
            "cols_cut": False,
        }
        for number, row in enumerate(rows, 1):
            if not row:
                continue
            if len(result["rows"]) == max_rows:
                result["rows_cut"] = True
                break
            if len(row) > max_cols:
                result["cols_cut"] = True
            cells = [str(v)[:max_chars] for v in row[:max_cols]]
            numeric = [i for i, v in enumerate(row[:max_cols]) if type(v) in (int, float)]
            result["rows"].append((number, cells, numeric))
            result["cols"] = max(result["cols"], len(cells))
        return result

    if p.suffix.lower() == ".csv":
        index = 0
        return build([{"id": 0, "name": p.stem}], _csv(csv_text(p)[0])[0])
    with _legacy(p) as book:
        names = [
            {"id": i, "name": name}
            for i, name in enumerate(book.sheet_names())
            if not book.sheet_by_index(i).visibility
        ]
        if not names:
            raise SheetError("empty")
        if index not in [s["id"] for s in names]:
            index = names[0]["id"]
        return build(names, _legacy_rows(book, index))


def legacy_text(p, max_rows, max_chars):
    with _legacy(p) as book:
        out = io.StringIO()
        for index, name in enumerate(book.sheet_names()):
            out.write(f"--- Sheet: {name} ---\n")
            for i, row in enumerate(_legacy_rows(book, index), 1):
                if i > max_rows or out.tell() >= max_chars:
                    return out.getvalue()[:max_chars] + "\n…"
                out.write("\t".join(map(str, row)) + "\n")
            book.unload_sheet(index)
        return out.getvalue()[:max_chars]


def _literal(cell, value):
    if isinstance(value, str) and len(value) > 32767:
        raise SheetError("too_big")
    cell.value = value
    if isinstance(value, str):
        cell.data_type = "s"  # imported text, even if it begins with '='


def _book_bytes(book):
    target = io.BytesIO()
    book.save(target)
    return target.getvalue()


def _create(p, data):
    if len(data) > MAX_BYTES:
        raise SheetError("too_big")
    try:
        out = p.open("xb")
    except FileExistsError as exc:
        raise SheetError("exists") from exc
    try:
        with out:
            out.write(data)
    except BaseException:
        p.unlink(missing_ok=True)
        raise


def create_xlsx(p, content):
    """New workbooks only. Text tools must never overwrite a binary workbook."""
    from openpyxl import Workbook

    if p.suffix.lower() != ".xlsx" or p.exists():
        raise SheetError("exists")
    rows, _ = _csv(content.lstrip("\ufeff"))
    book = Workbook()
    for i, row in enumerate(rows, 1):
        for j, value in enumerate(row, 1):
            _literal(book.active.cell(i, j), _number(value))
    _create(p, _book_bytes(book))


def convert(p, expected):
    """Only the values are available from BIFF. Leave the original and all existing copies alone."""
    from openpyxl import Workbook

    if p.suffix.lower() != ".xls":
        raise SheetError(UNSUPPORTED)
    _check(p, expected)
    with _legacy(p) as source:
        book = Workbook()
        book.remove(book.active)
        count = 0
        for index, name in enumerate(source.sheet_names()):
            sheet = book.create_sheet(name)
            if source.sheet_by_index(index).visibility:
                sheet.sheet_state = "hidden"
            for i, row in enumerate(_legacy_rows(source, index), 1):
                count += len(row)
                if count > MAX_CELLS:
                    raise SheetError("too_big")
                for j, v in enumerate(row, 1):
                    _literal(sheet.cell(i, j), v)
            source.unload_sheet(index)
        data = _book_bytes(book)
    _check(p, expected)
    for n in range(1, 101):
        dest = p.with_name(p.stem + ("" if n == 1 else f" ({n})") + ".xlsx")
        try:
            _create(dest, data)
            return dest
        except SheetError as exc:
            if str(exc) != "exists":
                raise
    raise SheetError("exists")


def _number(value):
    if re.fullmatch(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?", value) and len(value.strip("-").replace(".", "")) <= 15:
        return float(value) if "." in value else int(value)
    return value


def _set(cell, value):
    old = cell.value
    if not value:
        cell.value = None
    elif cell.data_type == "f" and value.startswith("="):
        cell.value = value
    elif isinstance(old, (dt.date, dt.time)):
        cell.value = type(old).fromisoformat(value)
    elif isinstance(old, bool) and value.lower() in ("true", "false"):
        cell.value = value.lower() == "true"
    else:
        _literal(cell, value if cell.data_type in ("s", "inlineStr") else _number(value))


def _cell_count(raw):
    """Bound memory before openpyxl expands merged ranges into cells."""
    from defusedxml.ElementTree import iterparse
    from openpyxl.utils import range_boundaries

    count = 0
    for _, el in iterparse(io.BytesIO(raw), forbid_dtd=True):
        tag = el.tag.rsplit("}", 1)[-1]
        if tag == "c":
            count += 1
        elif tag == "mergeCell":
            left, top, right, bottom = range_boundaries(el.attrib["ref"])
            count += (right - left + 1) * (bottom - top + 1)
        if count > MAX_CELLS:
            raise SheetError("too_big")
        el.clear()
    return count


def _excel(p, sheet, ref, value, old):
    from openpyxl import load_workbook
    from openpyxl.cell.cell import MergedCell
    from openpyxl.worksheet.worksheet import Worksheet

    with zipfile.ZipFile(p) as archive:
        parts = archive.infolist()
        if len(parts) > 4096 or sum(i.file_size for i in parts) > 40 * 1024 * 1024:
            raise SheetError("too_big")
        names = set(archive.namelist())
        if any(n.startswith(("_xmlsignatures/", "xl/drawings/", "xl/activeX/")) for n in names):
            raise SheetError("complex")
        cells = 0
        for name in names:
            if name.endswith((".xml", ".rels")):
                raw = archive.read(name)
                if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
                    raise SheetError("unreadable")
                if name.startswith("xl/worksheets/") and name.endswith(".xml"):
                    cells += _cell_count(raw)
                    if cells > MAX_CELLS:
                        raise SheetError("too_big")
    with warnings.catch_warnings():
        warnings.filterwarnings("error", category=UserWarning, module="openpyxl.*")
        with p.open("rb") as source:
            book = load_workbook(source, keep_vba=p.suffix.lower() == ".xlsm", rich_text=True)
        try:
            if isinstance(sheet, int):
                if not 0 <= sheet < len(book.sheetnames):
                    raise SheetError(UNSUPPORTED)
                sheet = book.sheetnames[sheet]
            ws = book[sheet]
            if not isinstance(ws, Worksheet) or ws.sheet_state != "visible" or ws.protection.sheet:
                raise SheetError("locked")
            cell = ws[ref]
            if isinstance(cell, MergedCell) or cell.data_type == "f" and not isinstance(cell.value, str):
                raise SheetError("complex")
            current = "" if cell.value is None else str(cell.value)
            if value is None:
                return current, None
            if old is not None and old != current:
                raise SheetError("changed")
            _set(cell, value)
            data = _book_bytes(book)
            with zipfile.ZipFile(io.BytesIO(data)) as saved:
                if names - set(saved.namelist()) - {"xl/sharedStrings.xml", "xl/calcChain.xml"}:
                    raise SheetError("complex")
            if any(c.data_type == "f" for tab in book.worksheets for c in tab._cells.values()):
                import sheet_calc
                data = sheet_calc.cache_after_save(data, [tab.title for tab in book.worksheets])
            return current, data
        finally:
            book.close()
            if book.vba_archive:
                book.vba_archive.close()


def _change_csv(p, row, col, value, old):
    text, bom, codec = csv_text(p)
    rows, delim = _csv(text)
    if row > len(rows) + 1 or col > 200:
        raise SheetError(UNSUPPORTED)
    if row > len(rows):
        rows.append([])
    cells = rows[row - 1]
    cells.extend([""] * (col - len(cells)))
    current = cells[col - 1]
    if value is None:
        return current, None
    if old is not None and old != current:
        raise SheetError("changed")
    cells[col - 1] = value
    newline = re.search(r"\r\n|\r|\n", text)
    ending = newline.group() if newline else "\r\n"
    buf = io.StringIO(newline="")
    csv.writer(buf, delimiter=delim, lineterminator=ending).writerows(rows)
    result = buf.getvalue()
    if not text.endswith(("\r", "\n")):
        result = result[: -len(ending)]
    return current, bom + result.encode(codec)


def cell_value(p: Path, sheet, cell, value=None, *, expected=None, old=None):
    """Read the unformatted value, or compare and set one cell. Never write a rendered page back."""
    from openpyxl.utils.cell import coordinate_to_tuple

    ref = cell.upper()
    if not re.fullmatch("[A-Z]{1,3}[1-9][0-9]{0,6}", ref):
        raise SheetError(UNSUPPORTED)
    row, col = coordinate_to_tuple(ref)
    if row > 1048576 or col > 16384 or (value is not None and len(value) > 32767):
        raise SheetError("too_big")
    with _LOCK:
        st = _check(p, expected)
        suffix = p.suffix.lower()
        if suffix == ".csv" and sheet in (0, ""):
            current, data = _change_csv(p, row, col, value, old)
        elif suffix in (".xlsx", ".xlsm", ".xlxs"):
            current, data = _excel(p, sheet, ref, value, old)
        else:
            raise SheetError(UNSUPPORTED)
        if data is not None:
            if len(data) > MAX_BYTES:
                raise SheetError("too_big")
            path = None
            try:
                with tempfile.NamedTemporaryFile(dir=p.parent, delete=False) as tmp:
                    path = Path(tmp.name)
                    tmp.write(data)
                    tmp.flush()
                    os.fsync(tmp.fileno())
                path.chmod(st.st_mode & 0o777)
                _check(p, version(st))
                os.replace(path, p)
                path = None
            finally:
                if path is not None:
                    path.unlink(missing_ok=True)
        return current
