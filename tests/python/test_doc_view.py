"""The basic viewer for Excel, Word and PDF files in the dashboard (2026-12-14).

    python tests/python/test_doc_view.py      (no network, no model)

Owner request: opening an .xlsx or a .docx in the Files page only offered a download, and a PDF needs a viewer the
browser of an Android phone does not have inside a page. `server/doc_view.py` turns each of the three into plain JSON
the dashboard draws: a sheet a page of rows at a time, a document as headings, paragraphs, lists and tables, a PDF as
the text of its pages. View only, standard library for Excel and Word, the same guards as doc_text.py.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import io
import os
import sys
import tempfile
import zipfile
from pathlib import Path

os.environ.setdefault("JAVIS_STATE_DIR", tempfile.mkdtemp(prefix="javis-doc-view-"))
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import doc_text  # noqa: E402
import doc_view  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (("  [" + str(extra)[:500] + "]") if extra and not cond else ""))
    if not cond:
        fails.append(name)


TMP = Path(tempfile.mkdtemp(prefix="javis-doc-view-files-"))
NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" ' \
     'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
WNS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" ' \
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'


def write_zip(path: Path, parts: dict) -> None:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, body in parts.items():
            z.writestr(name, body)


def workbook(sheet1: str, extra: dict = None, sheets: str = None, styles: str = "") -> dict:
    parts = {
        "xl/workbook.xml": f'<workbook {NS}><workbookPr/><sheets>'
                           + (sheets or '<sheet name="Doanh thu" sheetId="1" r:id="rId1"/>'
                                        '<sheet name="Chi phí" sheetId="2" r:id="rId2"/>'
                                        '<sheet name="Nháp" sheetId="3" state="hidden" r:id="rId3"/>')
                           + '</sheets></workbook>',
        "xl/_rels/workbook.xml.rels": '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/'
                                      'relationships">'
                                      '<Relationship Id="rId1" Type="ws" Target="worksheets/sheet1.xml"/>'
                                      '<Relationship Id="rId2" Type="ws" Target="worksheets/sheet2.xml"/>'
                                      '<Relationship Id="rId3" Type="ws" Target="worksheets/sheet3.xml"/>'
                                      '</Relationships>',
        "xl/sharedStrings.xml": f'<sst {NS}><si><t>Tháng</t></si><si><t>Doanh thu</t></si><si><t>Tỷ lệ</t></si>'
                                '<si><r><t>Kênh </t></r><r><t>lẻ</t></r></si></sst>',
        "xl/styles.xml": f'<styleSheet {NS}><numFmts count="4">'
                         '<numFmt numFmtId="164" formatCode="dd/mm/yyyy"/>'
                         '<numFmt numFmtId="165" formatCode="#,##0 &quot;đ&quot;"/>'
                         '<numFmt numFmtId="166" formatCode="[h]:mm"/>'
                         '<numFmt numFmtId="167" formatCode="_-[$$-409]* #,##0.00_-;-[$$-409]* #,##0.00_-"/>'
                         '</numFmts><cellXfs count="9">'
                         '<xf numFmtId="0"/><xf numFmtId="164"/><xf numFmtId="4"/><xf numFmtId="10"/>'
                         '<xf numFmtId="165"/><xf numFmtId="166"/><xf numFmtId="167"/><xf numFmtId="20"/>'
                         '<xf numFmtId="22"/></cellXfs></styleSheet>' if not styles else styles,
        "xl/worksheets/sheet1.xml": sheet1,
        "xl/worksheets/sheet2.xml": f'<worksheet {NS}><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>Thuê nhà'
                                    '</t></is></c><c r="B1"><v>15000000</v></c></row></sheetData></worksheet>',
        "xl/worksheets/sheet3.xml": f'<worksheet {NS}><sheetData><row r="1"><c r="A1"><v>7</v></c></row></sheetData>'
                                    '</worksheet>',
    }
    parts.update(extra or {})
    return parts


SHEET1 = (f'<worksheet {NS}><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" '
          'state="frozen"/></sheetView></sheetViews><sheetData>'
          '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="C1" t="s"><v>2</v></c></row>'
          '<row r="2"><c r="A2" s="1"><v>45580</v></c><c r="B2" s="2"><v>1250000.5</v></c><c r="C2" s="3"><v>0.1234</v></c>'
          '<c r="E2" t="s"><v>3</v></c></row>'
          '<row r="3"><c r="A3" s="4"><v>2500000</v></c><c r="B3" s="5"><v>1.5</v></c><c r="C3" s="6"><v>-1234.5</v></c>'
          '<c r="D3" s="7"><v>0.5625</v></c><c r="E3" s="8"><v>45580.75</v></c></row>'
          '<row r="5"><c r="A5"><v>0.30000000000000004</v></c><c r="B5"><v>84901234567</v></c>'
          '<c r="C5" t="b"><v>1</v></c><c r="D5" t="e"><f>A5/0</f><v>#DIV/0!</v></c><c r="E5"><f>A5+1</f></c>'
          '<c r="F5" t="str"><f>"x"&amp;"y"</f><v>xy</v></c></row>'
          '</sheetData></worksheet>')

# ---- 1. Excel ----
write_zip(TMP / "bao-cao.xlsx", workbook(SHEET1))
d = doc_view.view(TMP / "bao-cao.xlsx", lang="vi")
rows = {r["r"]: r for r in d.get("rows", [])}
check("sheet: comes back as a sheet with its visible tabs only, the hidden one left out",
      d.get("kind") == "sheet" and [s["name"] for s in d["sheets"]] == ["Doanh thu", "Chi phí"]
      and [s["id"] for s in d["sheets"]] == [0, 1] and d["sheet"] == 0, d)
check("sheet: shared strings are shown, rich text joined", rows[1]["c"] == ["Tháng", "Doanh thu", "Tỷ lệ"]
      and rows[2]["c"][4] == "Kênh lẻ", rows)
check("sheet: a date style shows a date, day first in Vietnamese", rows[2]["c"][0] == "15/10/2024", rows[2])
check("sheet: thousands and decimals follow the language", rows[2]["c"][1] == "1.250.000,50", rows[2])
check("sheet: a percent style shows a percentage", rows[2]["c"][2] == "12,34%", rows[2])
check("sheet: a text suffix in the format is kept", rows[3]["c"][0] == "2.500.000 đ", rows[3])
check("sheet: an elapsed-hours format counts past 24 hours", rows[3]["c"][1] == "36:00", rows[3])
check("sheet: a currency format keeps its symbol and the minus sign", rows[3]["c"][2] == "-$1.234,50", rows[3])
check("sheet: a time and a date with a time", rows[3]["c"][3] == "13:30" and rows[3]["c"][4] == "15/10/2024 18:00", rows[3])
check("sheet: float noise is dropped, a long whole number is not grouped or rounded",
      rows[5]["c"][0] == "0,3" and rows[5]["c"][1] == "84901234567", rows[5])
check("sheet: boolean, error, a formula nobody calculated, a string formula",
      rows[5]["c"][2:6] == ["TRUE", "#DIV/0!", "=A5+1", "xy"], rows[5])
check("sheet: numbers and dates are marked for right alignment, text is not",
      rows[2].get("n") == [0, 1, 2] and "n" not in rows[1] and rows[5].get("n") == [0, 1], rows)
check("sheet: an empty row is skipped and the real row numbers are kept", sorted(rows) == [1, 2, 3, 5] and d["total"] == 4, d)
check("sheet: the widest row sets the column count", d["cols"] == 6, d["cols"])
check("sheet: a frozen first row is reported", d["frozen"] == 1, d["frozen"])

d_en = doc_view.view(TMP / "bao-cao.xlsx", lang="en")
r2 = {r["r"]: r for r in d_en["rows"]}[2]
check("sheet: English keeps the ISO date and a decimal point", r2["c"][:3] == ["2024-10-15", "1,250,000.50", "12.34%"], r2)
r2_de = {r["r"]: r for r in doc_view.view(TMP / "bao-cao.xlsx", lang="de")["rows"]}[2]
check("sheet: the date order and the decimal mark are two separate tables (German: ISO date, comma)",
      r2_de["c"][:2] == ["2024-10-15", "1.250.000,50"], r2_de)

d2 = doc_view.view(TMP / "bao-cao.xlsx", sheet=1, lang="vi")
check("sheet: another tab is read by its id", d2["sheet"] == 1 and d2["rows"][0]["c"] == ["Thuê nhà", "15000000"], d2)
check("sheet: asking for the hidden tab falls back to the first visible one",
      doc_view.view(TMP / "bao-cao.xlsx", sheet=2)["sheet"] == 0)
check("sheet: a tab id that does not exist falls back as well", doc_view.view(TMP / "bao-cao.xlsx", sheet=99)["sheet"] == 0)

big = "".join(f'<row r="{i}"><c r="A{i}"><v>{i}</v></c><c r="B{i}" t="inlineStr"><is><t>dòng {i}</t></is></c></row>'
              for i in range(1, 451))
write_zip(TMP / "dai.xlsx", workbook(f'<worksheet {NS}><sheetData>{big}</sheetData></worksheet>'))
p1 = doc_view.view(TMP / "dai.xlsx")
p2 = doc_view.view(TMP / "dai.xlsx", offset=200)
p3 = doc_view.view(TMP / "dai.xlsx", offset=400)
check("sheet: rows come a page at a time", len(p1["rows"]) == doc_view.PAGE_ROWS and p1["more"] and p1["total"] == 450, p1["total"])
check("sheet: the next page continues where the last stopped",
      p2["rows"][0]["r"] == 201 and p2["more"] and p3["rows"][-1]["r"] == 450 and not p3["more"], (p2["offset"], p3["more"]))
check("sheet: a frozen pane that is not the first rows is ignored", p1["frozen"] == 0)
check("sheet: a request cannot ask for more rows than the page cap",
      len(doc_view.view(TMP / "dai.xlsx", limit=99999)["rows"]) == 450
      and doc_view.MAX_PAGE_ROWS >= 450 or len(doc_view.view(TMP / "dai.xlsx", limit=99999)["rows"]) == doc_view.MAX_PAGE_ROWS)

old_rows, old_cols = doc_view.MAX_ROWS, doc_view.MAX_COLS
doc_view.MAX_ROWS, doc_view.MAX_COLS = 100, 1
doc_view._cache.clear()
try:
    cut = doc_view.view(TMP / "dai.xlsx")
    check("sheet: reading stops at the row cap and says so", cut["total"] == 100 and cut["rows_cut"] is True, cut["total"])
    check("sheet: a sheet wider than the column cap says so", cut["cols"] == 1 and cut["cols_cut"] is True, cut["cols"])
finally:
    doc_view.MAX_ROWS, doc_view.MAX_COLS = old_rows, old_cols
    doc_view._cache.clear()

write_zip(TMP / "doi.xlsx", workbook(f'<worksheet {NS}><sheetData><row r="1"><c r="A1"><v>1</v></c></row></sheetData>'
                                     '</worksheet>'))
first = doc_view.view(TMP / "doi.xlsx")["rows"][0]["c"]
write_zip(TMP / "doi.xlsx", workbook(f'<worksheet {NS}><sheetData><row r="1"><c r="A1"><v>22222</v></c></row>'
                                     '</sheetData></worksheet>'))
os.utime(TMP / "doi.xlsx", (1_900_000_000, 1_900_000_000))
check("sheet: a file saved again is read again, not served from the copy kept in memory",
      first == ["1"] and doc_view.view(TMP / "doi.xlsx")["rows"][0]["c"] == ["22222"])
check("sheet: only a few sheets are kept in memory", len(doc_view._cache) <= doc_view._CACHE_SIZE, len(doc_view._cache))

write_zip(TMP / "bomb.xlsx", workbook(SHEET1, extra={
    "xl/sharedStrings.xml": '<!DOCTYPE x [<!ENTITY a "aaaa">]><sst><si><t>&a;</t></si></sst>'}))
check("sheet: a part with a DTD is refused, never expanded", doc_view.view(TMP / "bomb.xlsx") == {"error": "unreadable"},
      doc_view.view(TMP / "bomb.xlsx"))
write_zip(TMP / "bomb2.xlsx", workbook('<!DOCTYPE x [<!ENTITY a "aaaa">]>' + SHEET1))
check("sheet: a DTD in the sheet itself is refused too", doc_view.view(TMP / "bomb2.xlsx") == {"error": "unreadable"})
old = doc_text.MAX_XLSX_XML_BYTES
doc_text.MAX_XLSX_XML_BYTES = 50
try:
    check("sheet: a part too large once uncompressed is refused with its own code",
          doc_view.view(TMP / "dai.xlsx", sheet=0, lang="x") == {"error": "too_big"})
finally:
    doc_text.MAX_XLSX_XML_BYTES = old
write_zip(TMP / "khong-phai.xlsx", {"hello.txt": "hi"})
check("sheet: a zip without a workbook is unreadable, not an exception",
      doc_view.view(TMP / "khong-phai.xlsx") == {"error": "unreadable"})
(TMP / "khoa.xlsx").write_bytes(b"\xd0\xcf\x11\xe0" + b"\x00" * 100)
check("sheet: a password-locked or old binary file under a new name is named as such",
      doc_view.view(TMP / "khoa.xlsx") == {"error": "locked_or_old"})
(TMP / "cu.xls").write_bytes(b"\xd0\xcf\x11\xe0" + b"\x00" * 100)
check("old .xls and .doc: the answer says the format is old", doc_view.view(TMP / "cu.xls") == {"error": "old_format"}
      and doc_view.view(TMP / "cu.doc") == {"error": "old_format"})
check("a file type the viewer does not know", doc_view.view(TMP / "a.pptx") == {"error": "unsupported"})

fmt = doc_view._parse_format
check("format: General and an empty code", fmt("General") == ("general",) and fmt("") == ("general",))
check("format: text", fmt("@") == ("text",))
check("format: month names without a day are still a date", fmt("mmm-yy")[0] == "date" and fmt("mm:ss") == ("date", False, True))
check("format: a quoted word with date letters does not make a number a date", fmt('0 "days"')[0] == "num", fmt('0 "days"'))
check("format: optional decimals", fmt("0.0##")[1:3] == (1, 3))
check("format: a trailing comma scales by a thousand", doc_view._show_number("1234567", fmt("#,##0,"), "en") == "1,235")
check("format: scientific notation falls back to General", fmt("0.00E+00") == ("general",))

# ---- 2. Word ----
DOC = (f'<w:document {WNS}><w:body>'
       '<w:p><w:pPr><w:pStyle w:val="Tiu1"/></w:pPr><w:r><w:t>Hợp đồng dịch vụ</w:t></w:r></w:p>'
       '<w:p><w:pPr><w:jc w:val="center"/></w:pPr><w:r><w:rPr><w:b/></w:rPr><w:t>Bên A</w:t></w:r>'
       '<w:r><w:rPr><w:b/></w:rPr><w:t xml:space="preserve"> và </w:t></w:r>'
       '<w:r><w:rPr><w:i/><w:b w:val="0"/></w:rPr><w:t>Bên B</w:t></w:r></w:p>'
       '<w:p></w:p>'
       '<w:p><w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr></w:pPr><w:r><w:t>Điều một</w:t></w:r></w:p>'
       '<w:p><w:pPr><w:numPr><w:ilvl w:val="1"/><w:numId w:val="1"/></w:numPr></w:pPr><w:r><w:t>Khoản a</w:t></w:r></w:p>'
       '<w:p><w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr></w:pPr><w:r><w:t>Điều hai</w:t></w:r></w:p>'
       '<w:p><w:pPr><w:numPr><w:ilvl w:val="1"/><w:numId w:val="1"/></w:numPr></w:pPr><w:r><w:t>Khoản a mới</w:t></w:r></w:p>'
       '<w:p><w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="2"/></w:numPr></w:pPr><w:r><w:t>Gạch đầu dòng</w:t></w:r></w:p>'
       '<w:p><w:r><w:t>Xem </w:t></w:r><w:hyperlink r:id="rId5"><w:r><w:t>trang chủ</w:t></w:r></w:hyperlink>'
       '<w:hyperlink r:id="rId6"><w:r><w:t> và chỗ này</w:t></w:r></w:hyperlink>'
       '<w:del><w:r><w:t>chữ đã xoá</w:t></w:r></w:del><w:ins><w:r><w:t> chữ mới thêm</w:t></w:r></w:ins></w:p>'
       '<w:p><w:r><w:t>Dòng một</w:t><w:br/><w:t>Dòng hai</w:t><w:tab/><w:t>cột</w:t></w:r></w:p>'
       '<w:p><w:r><w:drawing/></w:r></w:p>'
       '<w:tbl><w:tr><w:tc><w:p><w:r><w:rPr><w:b/></w:rPr><w:t>Hạng mục</w:t></w:r></w:p></w:tc>'
       '<w:tc><w:tcPr><w:gridSpan w:val="2"/></w:tcPr><w:p><w:r><w:rPr><w:b/></w:rPr><w:t>Giá</w:t></w:r></w:p></w:tc></w:tr>'
       '<w:tr><w:tc><w:p><w:r><w:t>Thiết kế</w:t></w:r></w:p><w:p><w:r><w:t>2 vòng sửa</w:t></w:r></w:p></w:tc>'
       '<w:tc><w:p><w:r><w:t>5.000.000</w:t></w:r></w:p></w:tc><w:tc><w:p/></w:tc></w:tr></w:tbl>'
       '<w:sdt><w:sdtContent><w:p><w:r><w:t>Trong khung nội dung</w:t></w:r></w:p></w:sdtContent></w:sdt>'
       '<w:sectPr/></w:body></w:document>')
DOC_PARTS = {
    "word/document.xml": DOC,
    "word/styles.xml": f'<w:styles {WNS}><w:style w:type="paragraph" w:styleId="Tiu1"><w:name w:val="heading 1"/>'
                       '</w:style></w:styles>',
    "word/numbering.xml": f'<w:numbering {WNS}><w:abstractNum w:abstractNumId="0">'
                          '<w:lvl w:ilvl="0"><w:numFmt w:val="decimal"/></w:lvl>'
                          '<w:lvl w:ilvl="1"><w:numFmt w:val="lowerLetter"/></w:lvl></w:abstractNum>'
                          '<w:abstractNum w:abstractNumId="1"><w:lvl w:ilvl="0"><w:numFmt w:val="bullet"/></w:lvl>'
                          '</w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>'
                          '<w:num w:numId="2"><w:abstractNumId w:val="1"/></w:num></w:numbering>',
    "word/_rels/document.xml.rels": '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                                    '<Relationship Id="rId5" Type="h" Target="https://example.com/" TargetMode="External"/>'
                                    '<Relationship Id="rId6" Type="h" Target="javascript:alert(1)" TargetMode="External"/>'
                                    '</Relationships>',
}
write_zip(TMP / "hop-dong.docx", DOC_PARTS)
d = doc_view.view(TMP / "hop-dong.docx")
b = d.get("blocks", [])
kinds = [x["t"] for x in b]
check("doc: blocks come in reading order, the empty paragraph dropped",
      d.get("kind") == "doc" and kinds == ["h", "p", "li", "li", "li", "li", "li", "p", "p", "p", "table", "p"], kinds)
check("doc: a heading is found through the style's name, whatever its id", b[0]["level"] == 1
      and b[0]["runs"] == [{"s": "Hợp đồng dịch vụ"}], b[0])
check("doc: runs with the same look are joined, bold switched off is honoured, alignment kept",
      b[1]["runs"] == [{"s": "Bên A và ", "b": 1}, {"s": "Bên B", "i": 1}] and b[1]["align"] == "center", b[1])
check("doc: a numbered list counts, a deeper level restarts under each parent",
      [(x["mark"], x["level"]) for x in b[2:6]] == [("1.", 0), ("a.", 1), ("2.", 0), ("a.", 1)], b[2:6])
check("doc: a bullet has no number", b[6]["mark"] == "" and b[6]["runs"][0]["s"] == "Gạch đầu dòng", b[6])
check("doc: a web link is kept, a script address is not, deleted text is gone, inserted text stays",
      b[7]["runs"] == [{"s": "Xem "}, {"s": "trang chủ", "href": "https://example.com/"},
                       {"s": " và chỗ này chữ mới thêm"}], b[7])
check("doc: a line break and a tab stay inside the run", b[8]["runs"] == [{"s": "Dòng một\nDòng hai\tcột"}], b[8])
check("doc: a picture is a marker, not silence", b[9]["runs"] == [{"img": 1}], b[9])
check("doc: a table keeps its rows, cell paragraphs, merged width and bold heads",
      b[10]["rows"] == [[{"s": "Hạng mục", "b": 1}, {"s": "Giá", "span": 2, "b": 1}],
                        [{"s": "Thiết kế\n2 vòng sửa"}, {"s": "5.000.000"}, {"s": ""}]], b[10])
check("doc: a content control is read through", b[11]["runs"] == [{"s": "Trong khung nội dung"}], b[11])
check("doc: a short file is not marked as cut", d["cut"] is False)

old = doc_view.MAX_DOC_BLOCKS
doc_view.MAX_DOC_BLOCKS = 3
try:
    cut = doc_view.view(TMP / "hop-dong.docx")
    check("doc: a very long file stops at the cap and says so", len(cut["blocks"]) == 3 and cut["cut"] is True, cut)
finally:
    doc_view.MAX_DOC_BLOCKS = old
write_zip(TMP / "tran.docx", {"word/document.xml": '<w:document><w:body><w:p><w:r><w:t>Chỉ có thân bài</w:t></w:r></w:p>'
                                                   '</w:body></w:document>'.replace("<w:document>", f"<w:document {WNS}>")})
check("doc: a file with no styles, numbering or links still opens",
      doc_view.view(TMP / "tran.docx")["blocks"] == [{"t": "p", "runs": [{"s": "Chỉ có thân bài"}]}])
write_zip(TMP / "dtd.docx", {"word/document.xml": '<!DOCTYPE x [<!ENTITY a "aaaa">]>' + DOC})
check("doc: a DTD is refused", doc_view.view(TMP / "dtd.docx") == {"error": "unreadable"})
write_zip(TMP / "rong.docx", {"hello.txt": "hi"})
check("doc: a zip without a document is unreadable", doc_view.view(TMP / "rong.docx") == {"error": "unreadable"})
old = doc_text.MAX_DOCX_XML_BYTES
doc_text.MAX_DOCX_XML_BYTES = 50
try:
    check("doc: a document too large once uncompressed is refused", doc_view.view(TMP / "hop-dong.docx") == {"error": "too_big"})
finally:
    doc_text.MAX_DOCX_XML_BYTES = old

# ---- 3. PDF ----
long_a = "Doanh thu quy ba tang muoi hai phan tram so voi quy hai nho kenh ban le moi mo o mien Trung"
text = "\n".join([long_a, long_a, "va ket thuc o day.", "", "- Muc mot", "- Muc hai", long_a, "het."])
flowed = doc_view._reflow(text).split("\n")
check("pdf: lines of one paragraph are joined, the short last line ends it",
      flowed[0] == f"{long_a} {long_a} va ket thuc o day.", flowed)
check("pdf: a blank line stays a paragraph break and list items stay on their own lines",
      flowed[1:4] == ["", "- Muc mot", "- Muc hai"] and flowed[4] == f"{long_a} het.", flowed)
check("pdf: a page of short lines (a table, a form) is left as it is",
      doc_view._reflow("Ten\nSo luong\nGia\nA\n1\n2") == "Ten\nSo luong\nGia\nA\n1\n2")
check("pdf: an empty page gives an empty text", doc_view._reflow("  \n \n") == "")

try:
    import pypdf
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    def text_page(writer, line):
        page = writer.add_blank_page(612, 792)
        font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                                 NameObject("/BaseFont"): NameObject("/Helvetica")})
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject(
            {NameObject("/F1"): writer._add_object(font)})})
        s = DecodedStreamObject()
        s.set_data(f"BT /F1 12 Tf 72 720 Td ({line}) Tj ET".encode())
        page[NameObject("/Contents")] = writer._add_object(s)

    w = pypdf.PdfWriter()
    for i in range(1, 12):
        if i == 2:
            w.add_blank_page(612, 792)
        else:
            text_page(w, f"Trang so {i}: bien ban tham dinh tai san ngay 15 thang 10")
    buf = io.BytesIO()
    w.write(buf)
    (TMP / "bien-ban.pdf").write_bytes(buf.getvalue())
    d = doc_view.view(TMP / "bien-ban.pdf")
    check("pdf: the first pages come back with their text and the page count",
          d.get("kind") == "pages" and d["total"] == 11 and len(d["pages"]) == doc_view.PDF_PAGES and d["more"]
          and d["pages"][0] == {"n": 1, "text": "Trang so 1: bien ban tham dinh tai san ngay 15 thang 10"}, d)
    check("pdf: a page with no text layer is marked as a picture", d["pages"][1] == {"n": 2, "text": "", "image_only": True},
          d["pages"][1])
    rest = doc_view.view(TMP / "bien-ban.pdf", offset=8)
    check("pdf: the next request continues to the last page",
          [p["n"] for p in rest["pages"]] == [9, 10, 11] and rest["more"] is False, rest)
    check("pdf: an offset past the end gives no pages, not an error",
          doc_view.view(TMP / "bien-ban.pdf", offset=500)["pages"] == [])

    w = pypdf.PdfWriter()
    text_page(w, "Tai lieu mat")
    w.encrypt("mat-khau")
    buf = io.BytesIO()
    w.write(buf)
    (TMP / "khoa.pdf").write_bytes(buf.getvalue())
    check("pdf: a file locked with a password says so", doc_view.view(TMP / "khoa.pdf") == {"error": "locked"},
          doc_view.view(TMP / "khoa.pdf"))
except ImportError:
    print("skip pdf file checks: pypdf missing")
(TMP / "hong.pdf").write_bytes(b"%PDF-1.4 rac")
check("pdf: a damaged file is unreadable, not an exception", doc_view.view(TMP / "hong.pdf") == {"error": "unreadable"})

# ---- 4. The route ----
main_src = (SERVER / "main.py").read_text(encoding="utf-8")
at = main_src.find('@app.get("/files/view")')
route = main_src[at:at + 1400]
check("route: GET /files/view exists", at > 0)
check("route: the path goes through the same read-only guard as /files/raw", "_safe_serve_path(brain, path)" in route, route)
check("route: a missing file is a 404, so the dashboard can say the link is wrong", "status_code=404" in route, route)
check("route: the view itself comes from doc_view", "doc_view.view(" in route, route)

print()
if fails:
    print(f"FAIL - {len(fails)} check(s)")
    raise SystemExit(1)
print("OK - test_doc_view: all pass")
