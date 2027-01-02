"""Real Office and CSV files through the viewer, edit API, forced download and vault tools."""

import asyncio
import base64
import os
import tempfile
import zlib
from pathlib import Path
from unittest.mock import patch

from _paths import moi_route

root = Path(tempfile.mkdtemp())
os.environ["JAVIS_STATE_DIR"] = str(root / "state")
from urllib.parse import quote

import doc_text
import main
import mcp_hub
import sheet_edit
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook

# BIFF8 produced with xlwt. The installed app needs only the reader.
xls = root / "Cũ.XLS"
xls.write_bytes(
    zlib.decompress(
        base64.b64decode(
            "eNrtWE1oE0EU/t4maX5o001NhVYIoWCrtRcpiJd0a0F7slQvigiatkGkZSshB/VQqzVHQfCkeAn24qXqxR/0UG8ehIoeBEFI"
            "9OhJUPDQZvvmdbYkrYcGtFiZb5lv3r55M/N2581bZt8tJcqlJ50VbMAAAqh6UTTV6IhL1L+xwe2ep0S/jnDxDHYUohFeyKYQ"
            "Xra8Das1VOtdgYXHwdfMwBcuZ3EJI9NuLr2NGBIfsqR8yDAT7rMmjg7xqk14XHiX8COxfCU8KJpbwhm2LdMZLDkjvYd1FJ+2"
            "uqQtDjXuM+nzSTQH0Y43Koqv3aY12xCO5C9mp/7NhlSwGfPgdRvOubl8dqqMJC/gPH56aeCHv1MX00a/vXoC63/V68O/0d+x"
            "gsAsvPMS4EXOqYsB1RKkITxIubiAZR3wqgRANpXI5dVHppC7XIipfCz7167bvy0S183ME2gVOSED2Jyhlx9+f398bNQ5J5pZ"
            "ydlrmX2vcgYerqse3DkuLdY69wofEL4ho+4RuVM4yV5x3T3aroVjc2JzU1q7eZ5+wQenp0bex3Lx24nnqeJXZz/LC8OVq8mF"
            "j04JXfylmeD+6ppDH/XRvbsKLxy/Jp0FPgt3bMoIEcvWvnv689WKFcRETAjPWDF59gQOaXuS+3p7EnvFA1YbnsoLGaz5KsZg"
            "YGBgYGBgYGBgsFNA64cLPnZwCekzRFj/11nhUjW/Sf5bnMQ0XwU+mB6Fy3UeVxqKn90IkT8WbbGP/79Q4RTPnsckxsSPyYbj"
            "l8+AVPs8W+5o/7kt1Oj81Ub8/MvzrwJEHr1z"
        )
    )
)
csv = root / "Đơn hàng.CSV"
csv.write_bytes('Tên;Mã\r\n"Quý; An";001\r\n'.encode("utf-16"))
xlsx = root / "Tháng 1.xlsx"
wb = Workbook()
wb.active.title = "Đơn"
wb.active.append(["A", 12, "=B1*2"])
wb.active["B1"].number_format = "#,##0.00"
wb.create_sheet("Khác")["D8"] = "Giữ"
wb.save(xlsx)

app = FastAPI()
app.router.routes.extend(
    r for r in moi_route(main.app) if getattr(r, "path", "").startswith(("/files/", "/upload/raw"))
)
client = TestClient(app)


def view(f):
    return client.get("/files/view", params={"path": f.name}).json()


def change(f, rev, **data):
    data.setdefault("save", "value" in data)
    return client.post("/files/sheet", data={"path": f.name, "version": rev, **data})


with (
    patch.object(main, "_files_root", return_value=root),
    patch.object(main, "_brain_root", return_value=str(root)),
    patch.object(main.identity, "of", return_value=type("Owner", (), {"is_owner": True})()),
):
    with patch.object(main, "STAGING", root / "uploads"):
        main.STAGING.mkdir()
        staged = main.STAGING / csv.name
        staged.write_bytes(b"price,count\n45,2")
        params = {"path": staged.name, "staged": 1}
        data = client.get("/files/view", params=params).json()
        assert data["rows"][0]["c"] == ["price", "count"] and "abs" not in data
        assert change(staged, data["version"], cell="A2", value="99", staged=1).is_success
        assert client.get("/upload/raw", params={"name": staged.name, "dl": 1}).content == b"price,count\n99,2"
        assert client.get("/files/view", params={"path": "../" + csv.name, "staged": 1}).is_error
        with patch.object(
            main.identity,
            "of",
            return_value=type("Member", (), {"known": True, "is_owner": False, "user_id": "peer"})(),
        ):
            assert client.get("/files/view", params=params).is_error
            assert change(staged, data["version"], cell="A2", value="10", staged=1).is_error
    for f in (csv, xls, xlsx):
        page = view(f)
        assert page.get("kind") == "sheet", (f, page)
        assert page["version"]
        print("ok view", f.name)
    assert view(csv)["rows"][1]["c"] == ["Quý; An", "001"]
    assert "Đơn" in doc_text.extract(xls) and "Quý; An" in doc_text.extract(csv)
    rv = view(csv)["version"]
    resp = change(csv, rv, cell="A2", value='Anh; "B"')
    assert resp.status_code == 200, resp.text
    assert csv.read_bytes().decode("utf-16") == 'Tên;Mã\r\n"Anh; ""B""";001\r\n'
    assert change(csv, rv, cell="B2", value="9").status_code == 409
    rv = view(xlsx)["version"]
    assert change(xlsx, rv, cell="C1").json()["value"] == "=B1*2"
    assert change(xlsx, rv, cell="B1", value="discard", save=False).json()["value"] == "12"
    assert view(xlsx)["version"] == rv
    assert change(xlsx, rv, cell="B1", value="23").status_code == 200
    assert view(xlsx)["version"] != rv
    book = load_workbook(xlsx)
    assert book.active["B1"].value == 23 and book.active["B1"].number_format == "#,##0.00"
    assert book.active["C1"].value == "=B1*2" and book["Khác"]["D8"].value == "Giữ"
    locked = root / "protected.xlsx"
    book.active.protection.sheet = True
    book.save(locked)
    locked_bytes = locked.read_bytes()
    assert change(locked, view(locked)["version"], cell="B1", value="0").json()["error"] == "locked"
    assert locked.read_bytes() == locked_bytes
    with patch.object(sheet_edit, "MAX_CELLS", 2):
        assert change(xlsx, view(xlsx)["version"], cell="A1", value="0").json()["error"] == "too_big"
    before = xls.read_bytes()
    copy = change(xls, view(xls)["version"], convert="1").json()
    new = root / copy["path"]
    assert new.suffix == ".xlsx" and xls.read_bytes() == before
    assert load_workbook(new).active["A2"].data_type == "s"
    assert change(new, view(new)["version"], cell="A1", value="Mới").is_success
    assert load_workbook(new).active["A1"].value == "Mới"
    assert change(new, view(new)["version"], cell="A1", value="").is_success
    assert load_workbook(new).active["A1"].value is None
    assert change(Path("bad.txt"), rv, cell="A1", value="oops").is_error
    assert client.post(
        "/files/sheet", data={"path": "../outside.xlsx", "version": rv, "cell": "A1", "value": "X"}
    ).is_error
    for f in (csv, xls, xlsx, new):
        r = client.get("/files/raw", params={"path": f.name, "dl": 1})
        assert r.content == f.read_bytes() and quote(f.name) in r.headers["content-disposition"]
        assert r.headers["content-disposition"].startswith("attachment")
        print("ok download", f.name)


def call(mode, tool, **args):
    route = mcp_hub._builtin_tools(mode, str(root))[1]
    return asyncio.run(route["javis_" + tool + "_file"]["call"](args))


assert "Đơn" in call("auto", "read", path=xls.name)
assert not call("auto", "write", path="new.xlsx", content="Name,Code\nAn,001").startswith("ERROR")
assert load_workbook(root / "new.xlsx").active["B2"].value == "001"
assert call("auto", "write", path=xlsx.name, content="garbage").startswith("ERROR")
args = {"path": xlsx.name, "sheet": "Đơn", "cell": "A1", "old_string": "A", "new_string": "B"}
assert call("suggest", "edit", **args).startswith("ERROR")
assert not call("auto", "edit", **args).startswith("ERROR")
assert call("auto", "edit", **args).startswith("ERROR")
assert load_workbook(xlsx).active["A1"].value == "B"
print("ok vault edits")
