"""Compute missing formula values without letting a second writer rewrite the workbook."""

from __future__ import annotations

import io
import json
import math
import re
import subprocess
import sys
import threading
import zipfile
from xml.sax.saxutils import escape

import winproc

_LIMIT = 20 * 1024 * 1024
_slots = threading.BoundedSemaphore(2)


def _worker():
    # An untrusted workbook can have very expensive dependencies or large array formulas.
    if sys.platform.startswith("linux"):
        import resource

        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        resource.setrlimit(resource.RLIMIT_AS, (512 << 20, 512 << 20))
    import ironcalc

    model = ironcalc.load_from_xlsx_bytes(sys.stdin.buffer.read(_LIMIT + 1))
    model.evaluate()
    names = [s["name"] for s in model.get_worksheets_properties()]
    result = {}
    budget = 4 << 20
    for sheet, row, col in model.get_all_cells():
        if not model.get_cell_formula(sheet, row, col):
            continue
        value = model.get_cell_value(sheet, row, col)
        if model.get_cell_type(sheet, row, col) == ironcalc.CellType.ErrorValue:
            # A function the engine doesn't know must not turn into a made-up result.
            if value not in ("#DIV/0!", "#NUM!", "#N/A", "#NULL!", "#VALUE!", "#REF!"):
                continue
            kind = "e"
        elif isinstance(value, bool):
            kind, value = "b", str(int(value))
        elif isinstance(value, (int, float)) and math.isfinite(value):
            kind, value = "n", str(value)
        elif isinstance(value, str) and len(value) <= 32767:
            kind = "str"
        else:
            continue
        budget -= len(value.encode("utf-8")) + 48
        if budget < 0:
            break
        ref = ironcalc.column_name_from_number(col) + str(row)
        result.setdefault(names[sheet], {})[ref] = (kind, value)
    sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False).encode("utf-8"))


def results(data):
    """Keep the original formulas if the calculator is unavailable or the workbook exceeds limits."""
    if len(data) > _LIMIT:
        return {}
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if (
                "[Content_Types].xml" not in z.namelist()
                or len(z.infolist()) > 4096
                or sum(i.file_size for i in z.infolist()) > (40 << 20)
            ):
                return {}
            if any(n.startswith("xl/externalLinks/") for n in z.namelist()):
                return {}
        if not _slots.acquire(timeout=1):
            return {}
        try:
            proc = subprocess.run(
                [sys.executable, __file__],
                input=data,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=6,
                check=True,
                creationflags=winproc.no_window(),
            )
        finally:
            _slots.release()
        return json.loads(proc.stdout)
    except (OSError, zipfile.BadZipFile, subprocess.SubprocessError, ValueError):
        return {}


# Only match openpyxl's own output after a save. Other XML, styles, macros and formulas
# stay byte-for-byte intact. Do not touch array formulas, existing results or text cells.
# lxml writes <v></v>, while openpyxl's standard library writer emits <v />.
_PLACEHOLDER = re.compile(rb'<c r="([A-Z]+[0-9]+)"((?: s="[0-9]+")?)>(<f>[^<]*</f>)(?:<v></v>|<v\s*/>)</c>')


def cache_after_save(data, sheets):
    """Restore Excel's <v> caches that openpyxl clears on every save."""
    values = results(data)
    if not values:
        return data
    dest = io.BytesIO()
    by_part = {f"xl/worksheets/sheet{i}.xml": values[name] for i, name in enumerate(sheets, 1) if name in values}

    def fill(match, cells):
        entry = cells.get(match[1].decode("ascii"))
        if not entry:
            return match[0]
        kind, text = entry
        if any(ord(c) < 32 and c not in "\t\r\n" for c in text):
            return match[0]
        return b'<c r="%s"%s t="%s">%s<v>%s</v></c>' % (
            match[1],
            match[2],
            kind.encode(),
            match[3],
            escape(text).encode("utf-8"),
        )

    with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(dest, "w") as out:
        for part in src.infolist():
            raw = src.read(part)
            if part.filename in by_part:
                cells = by_part[part.filename]
                raw = _PLACEHOLDER.sub(lambda m, cells=cells: fill(m, cells), raw)
            out.writestr(part, raw)
    return dest.getvalue() if dest.tell() <= _LIMIT else data


if __name__ == "__main__":
    _worker()
