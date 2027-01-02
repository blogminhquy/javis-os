"""Uncached Excel formulas show computed values and survive a mobile edit/download."""

from pathlib import Path
from tempfile import TemporaryDirectory

import _paths  # noqa: F401 - configure isolated test paths before server imports
import doc_text
import doc_view
import sheet_edit
from openpyxl import Workbook, load_workbook

with TemporaryDirectory() as tmp:
    p = Path(tmp) / "Báo cáo.xlsx"
    book = Workbook()
    sheet = book.active
    sheet.title = "Kết quả"
    sheet.append([2, 5, "=SUM(A1:B1)", "=C1*3", '=IF(D1>10,"Có","Không")', "=A1/B1", "=A1/0"])
    sheet["F1"].number_format = "0.00%"
    sheet["A2"] = "='Đơn giá'!A1*B1"
    sheet["B2"] = "=MISSINGFUNC(B1)"
    sheet["C2"] = "=A1>B1"
    book.create_sheet("Đơn giá")["A1"] = 12
    book.save(p)
    original = p.read_bytes()
    view = doc_view.view(p, lang="vi")
    row, second = view["rows"]
    assert row["c"][2:] == ["7", "21", "Có", "40,00%", "#DIV/0!"], row
    assert second["c"] == ["60", "=MISSINGFUNC(B1)", "FALSE"], second
    assert row["f"]["2"] == "=SUM(A1:B1)"
    assert "C1=7.0 [=SUM(A1:B1)]" in doc_text.extract(p)
    assert p.read_bytes() == original
    sheet_edit.cell_value(p, 0, "B1", "8", expected=view["version"])
    assert load_workbook(p).active["C1"].value == "=SUM(A1:B1)"
    values = load_workbook(p, data_only=True).active
    assert [values[x].value for x in ("C1", "D1", "E1", "F1", "A2", "C2")] == [10, 30, "Có", 0.25, 96, False]
    assert values["B2"].value is None
    assert doc_view.view(p, lang="vi")["rows"][0]["c"][5] == "25,00%"
    print("OK calculated cells, edits, cache, preserved formulas and original")
    typo = p.with_suffix(".xlxs")
    typo.write_bytes(original)
    assert doc_view.view(typo)["rows"][0]["c"][2] == "7"
    sheet_edit.cell_value(typo, 0, "B1", "3", old="5")
    with typo.open("rb") as f:
        assert load_workbook(f, data_only=True).active["D1"].value == 15
