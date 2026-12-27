"""Bookmarks of the Browser page (server/browser_bookmarks.py and its endpoints in server/routes/browser.py)."""
from _paths import ROOT, SERVER  # noqa: E402,F401  - puts server/ on sys.path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import browser_bookmarks as bb
from routes import browser as rb

EXPORT = b"""<!DOCTYPE NETSCAPE-Bookmark-file-1>
<META HTTP-EQUIV="Content-Type" CONTENT="text/html; charset=UTF-8">
<TITLE>Bookmarks</TITLE><H1>Bookmarks</H1>
<DL><p>
    <DT><H3 ADD_DATE="1" PERSONAL_TOOLBAR_FOLDER="true">Bookmarks bar</H3>
    <DL><p>
        <DT><A HREF="https://shopee.vn/" ICON="data:image/png;base64,AAAA">Shopee &amp; b\xc3\xa1n h\xc3\xa0ng</A>
        <DT><H3>Work</H3>
        <DL><p>
            <DT><A HREF="https://a.vn/1">One</A>
            <DT><H3>Clients</H3>
            <DL><p>
                <DT><A HREF="https://a.vn/2">Two</A>
            </DL><p>
            <DT><A HREF="https://a.vn/3">Three</A>
        </DL><p>
        <DT><A HREF="javascript:alert(1)">A script</A>
        <DT><A HREF="file:///etc/passwd">A file</A>
    </DL><p>
</DL><p>"""


@pytest.fixture
def store(tmp_path):
    return bb.BookmarkStore(lambda: tmp_path / "browser-panel")


def test_saving_the_same_address_twice_keeps_one(store):
    first = store.add("https://shopee.vn/", "Shopee", "Shop")
    assert store.add("https://shopee.vn/", "Another name")["id"] == first["id"]
    assert [(b["title"], b["folder"]) for b in store.items()] == [("Shopee", "Shop")]


def test_only_web_addresses_are_saved(store):
    for bad in ("javascript:alert(1)", "file:///etc/passwd", "chrome://settings", "about:blank", "", None,
                "https://", "data:text/html,x", "https://a.vn/" + "x" * bb.MAX_URL):
        with pytest.raises(bb.BookmarkError):
            store.add(bad, "x")
    assert store.items() == []


def test_a_bookmark_without_a_title_is_named_after_its_site(store):
    row = store.add("https://banhang.shopee.vn/x", "  \n ")
    assert row["title"] == "banhang.shopee.vn"
    assert store.update(row["id"], {"title": " My \n shop ", "folder": " Work "})["title"] == "My shop"
    assert store.items()[0]["folder"] == "Work"
    with pytest.raises(bb.BookmarkError):
        store.update(row["id"], {"url": "javascript:alert(1)"})
    with pytest.raises(bb.BookmarkError):
        store.update("nope", {"title": "x"})


def test_moving_changes_the_order_on_screen(store):
    a, b, c = (store.add(f"https://{n}.vn", n)["id"] for n in "abc")
    store.move(c, a)
    assert [r["title"] for r in store.items()] == ["c", "a", "b"]
    store.move(c, "")
    assert [r["title"] for r in store.items()] == ["a", "b", "c"]
    store.move(a, a)
    assert [r["title"] for r in store.items()] == ["a", "b", "c"]
    assert store.delete([b, "nope"]) == 1 and [r["title"] for r in store.items()] == ["a", "c"]


def test_importing_what_a_browser_exported(store):
    store.add("https://a.vn/3", "Mine")
    assert store.import_html(EXPORT) == {"added": 3, "skipped": 3}      # one already saved, a script, a file
    assert [(r["title"], r["folder"]) for r in store.items()] == [
        ("Mine", ""), ("Shopee & bán hàng", ""), ("One", "Work"), ("Two", "Work / Clients")]
    assert store.import_html(EXPORT)["added"] == 0, "importing the same file again adds nothing"
    with pytest.raises(bb.BookmarkError):
        store.import_html(b"\x89PNG not bookmarks")


def test_a_damaged_file_is_never_written_over(store, tmp_path):
    file = tmp_path / "browser-panel" / "bookmarks.json"
    file.parent.mkdir()
    file.write_text('{"bookmarks": [{"id": "x", "url": "https://a.', "utf-8")
    with pytest.raises(bb.BookmarkError):
        store.add("https://b.vn", "b")
    assert file.read_text("utf-8").startswith('{"bookmarks": [{"id": "x"')


def test_there_is_a_most(store, monkeypatch):
    monkeypatch.setattr(bb, "MAX_ITEMS", 2)
    store.add("https://a.vn")
    store.add("https://b.vn")
    with pytest.raises(bb.BookmarkError):
        store.add("https://c.vn")


def test_every_answer_carries_the_whole_list(tmp_path):
    app = FastAPI()
    rb.register(app, rb.BrowserDeps(has_session=lambda r: True, brain_root=lambda b: str(tmp_path),
                                    kept_files=lambda root: set(), state_dir=lambda: tmp_path, javis_port=lambda: 1))
    c = TestClient(app)
    r = c.post("/browser/bookmarks", json={"url": "https://a.vn", "title": "A"}).json()
    assert r["ok"] and r["item"]["title"] == "A" and len(r["bookmarks"]) == 1
    bad = c.post("/browser/bookmarks", json={"url": "javascript:1"})
    assert bad.status_code == 400 and bad.json()["error"]
    assert c.post("/browser/bookmarks/update", json={"id": r["item"]["id"], "folder": "F"}).json()["item"]["folder"] == "F"
    r = c.post("/browser/bookmarks/import", files={"file": ("b.html", EXPORT)}).json()
    assert r["added"] == 4 and len(r["bookmarks"]) == 5
    last = r["bookmarks"][-1]["id"]
    r = c.post("/browser/bookmarks/move", json={"id": last, "before": r["bookmarks"][0]["id"]}).json()
    assert r["bookmarks"][0]["id"] == last
    r = c.post("/browser/bookmarks/delete", json={"ids": [last]}).json()
    assert r["deleted"] == 1 and len(c.get("/browser/bookmarks").json()["bookmarks"]) == 4
    assert c.post("/browser/bookmarks/delete", json={"ids": "x"}).json()["deleted"] == 0


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
