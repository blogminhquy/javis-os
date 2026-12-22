"""What the preview of an .html file may take in from the brain (`/files/raw?page=`, `_page_asset_allowed`).

    python tests/run.py html_preview_assets

The preview (dashboard/html-preview.js) writes the page's pictures, styles and scripts into it, and the page's own
scripts can read them and send them anywhere. The page may come from someone else, so the server only hands over what a
page is drawn with, from inside the brain and outside its private folders. Asked here over HTTP, in both layouts: the
file browser locked to the brain (a server) and reaching above it (a computer).
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import os
import sys
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="javis-preview-")).resolve()
os.environ["JAVIS_STATE_DIR"] = str(_TMP / "state")
os.environ["BRAINS_DIR"] = str(_TMP / "home" / "brains")
BRAIN = _TMP / "home" / "brains" / "b"
for rel in ("site/index.html", "site/sub/p.html", "site/img/a.png", "site/s.css", "site/app.js", "site/app.jsx",
            "site/data.json", "site/note.md", "css/s.css", "attachments/x.jpg", "MEMORY.md", "projects/memory/index.html",
            "projects/memory/card.png", "inbox/c1/page.html", "inbox/c1/own.png", "inbox/c2/photo.jpg",
            "memory/facts/pic.png", ".obsidian/plug.js", "x/.git/h.js", "../../../out/pic.png", "../../../out/site/i.html",
            "../../../out/site/a.png", "../../../out/inbox/i.html", "../../../out/inbox/a.png", "../b2/pic.png"):
    f = BRAIN / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(b"dummy " + rel.encode())

import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

_fails = []


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"  [{detail!r}]"))
    if not ok:
        _fails.append(name)


client = TestClient(main.app, base_url="http://127.0.0.1:7777")


def got(page, path, **more):
    return client.get("/files/raw", params={"brain": str(BRAIN), "path": path, "page": page, **more}).status_code


for layout, ceiling, pre in (("server", "brain", ""), ("computer", str(_TMP), "home/brains/b/")):
    os.environ["JAVIS_FILES_ROOT"] = ceiling
    check(f"{layout}: the browse root is the one under test",
          str(main._files_root(str(BRAIN))) == (str(BRAIN) if ceiling == "brain" else str(_TMP)), main._files_root(str(BRAIN)))
    page = pre + "site/index.html"
    for path in ("site/img/a.png", "site/s.css", "site/app.js", "site/app.jsx", "css/s.css", "attachments/x.jpg"):
        check(f"{layout}: a page gets {path}", got(page, pre + path) == 200, got(page, pre + path))
    check(f"{layout}: a path from the brain's root works", got(page, "attachments/x.jpg") == 200)
    check(f"{layout}: a folder named memory deeper in the brain is an ordinary one",
          got(pre + "projects/memory/index.html", pre + "projects/memory/card.png") == 200)
    for path in ("site/data.json", "site/note.md", "MEMORY.md", "site/sub/p.html"):
        check(f"{layout}: never a note, data or another page ({path})", got(page, pre + path) == 404)
    for path in ("inbox/c2/photo.jpg", "memory/facts/pic.png", ".obsidian/plug.js", "x/.git/h.js"):
        check(f"{layout}: never a private folder ({path})", got(page, pre + path) == 404)
    for path in (pre + "site/../inbox/c2/photo.jpg", " " + pre + "inbox/c2/photo.jpg", pre + "./inbox//c2/photo.jpg",
                 (pre + "inbox/c2/photo.jpg").replace("/", "\\")):
        check(f"{layout}: nor under another spelling of it {path!r}", got(page, path) in (400, 404), got(page, path))
    for path in ("inbox/c1/own.png", "inbox/c2/photo.jpg", "attachments/x.jpg", "site/s.css"):
        check(f"{layout}: a page someone sent gets nothing ({path})", got(pre + "inbox/c1/page.html", pre + path) == 404)
    check(f"{layout}: without `page` the owner still opens every file",
          client.get("/files/raw", params={"brain": str(BRAIN), "path": pre + "inbox/c2/photo.jpg"}).status_code == 200)

# On a computer the browser reaches above the brain; the page does not.
page = "home/brains/b/site/index.html"
for path in ("out/pic.png", "home/brains/b2/pic.png"):
    check(f"computer: nothing outside the brain ({path})", got("", path) == 200 and got(page, path) == 404)
check("computer: a page outside the brain gets its own folder", got("out/site/i.html", "out/site/a.png") == 200)
check("computer: and nothing above it", got("out/site/i.html", "out/pic.png") == 404)
check("computer: nor the brain's files", got("out/site/i.html", "home/brains/b/attachments/x.jpg") == 404)
check("computer: a page in an inbox outside the brain gets nothing", got("out/inbox/i.html", "out/inbox/a.png") == 404)
if os.name != "nt":
    (BRAIN / "site" / "link.png").symlink_to(BRAIN / "inbox" / "c2" / "photo.jpg")
    (BRAIN / "site" / "away").symlink_to(_TMP / "out")
    check("a link into a private folder is judged by where it leads", got(page, "home/brains/b/site/link.png") == 404)
    check("a link out of the brain too", got(page, "home/brains/b/site/away/pic.png") == 404)

print()
if _fails:
    print(f"FAILED {len(_fails)}: " + ", ".join(_fails))
    sys.exit(1)
print("All green.")
