"""Deleting a chat deletes the files sent in it (2026-12-05).

    python tests/run.py chat_delete_files      (no network, no model call)

A file dropped into a chat box lands in the staging folder and the message carries its path. Deleting the chat used to
leave the file there until the staging sweep (3 days). Now:

  1. The pure part: which staged files a chat's text points at. The main chat's "[File đính kèm ...]" block, a path
     with spaces, one inside a sentence or a tool call, a very long run of words after it. Never a file outside
     staging, a path trick, a symlink, or a file that is not there.
  2. Names come back: an old message never takes a newer file of the same name, and an old mention never shields one.
  3. Deleting a chat deletes its sent files, keeps one another chat still mentions, keeps one an open Kanban task, a
     reminder or a loop names, keeps every brain file it mentions, and keeps everything when the chat is only
     archived. A failure anywhere keeps the files and never fails the delete.
  4. The delete confirmation says the files go too, in both languages.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import tempfile
import time
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-chat-delete-files-")
BRAINS = Path(tempfile.mkdtemp(prefix="javis-chat-delete-files-brains-")).resolve()
os.environ["BRAINS_DIR"] = str(BRAINS)
BR = BRAINS / "Brain Default"
(BR / "Javis" / "loops").mkdir(parents=True)

import main  # noqa: E402
import chat_delete_files as C  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  [{str(extra)[:400]}]" if extra and not cond else ""))
    if not cond:
        fails.append(name)


STG = Path(main.STAGING)
STG.mkdir(parents=True, exist_ok=True)
NOW = time.time()


def staged(name, data=b"x" * 10, age=0.0):
    p = STG / name
    p.write_bytes(data)
    os.utime(p, (NOW - age, NOW - age))
    return p


def block(*paths):
    """The block the main chat puts in front of a message with files (dashboard/app.js tinDocFile)."""
    return "[File đính kèm để ĐỌC (đường dẫn):\n" + "\n".join("- " + str(p) for p in paths) + "\nMặc định: chỉ đọc]\n\nxem giúp"


# ---- 1. Which staged files a text points at
a = staged("ảnh căn cước (1).png")
b = staged("hop dong.pdf")
c = staged("note.txt")
outside = BR / "Sources" / "goc.pdf"
outside.parent.mkdir(parents=True)
outside.write_bytes(b"brain file")
secret = Path(tempfile.mkdtemp(prefix="javis-chat-delete-files-out-")) / "secret.txt"
secret.write_text("keep me", encoding="utf-8")
try:
    os.symlink(secret, STG / "link.txt")
    have_link = True
except OSError:
    have_link = False

got = C.files_of([(NOW, block(a, b, outside))], STG)
check("the attached-file block: both staged files, names with spaces and accents", set(got) == {a.name, b.name}, got)
check("a brain file named in the same block is not a sent file", all(str(outside) != v[0] for v in got.values()))
got = C.files_of([(NOW, "đã đọc xong " + str(c) + ". Còn gì nữa không?")], STG)
check("a path inside a sentence is cut back to the real file", set(got) == {"note.txt"}, got)
got = C.files_of([(NOW, '{"name": "javis_read_file", "input": {"path": "' + str(b) + '"}}')], STG)
check("a path inside a tool call", set(got) == {"hop dong.pdf"}, got)
long_tail = str(c) + " " + " ".join(["chữ"] * 30000)
t0 = time.time()
got = C.files_of([(NOW, long_tail)], STG)
check("CANARY: a path followed by a very long sentence neither raises nor stalls", set(got) == {"note.txt"}
      and time.time() - t0 < 2.0, (got, time.time() - t0))
check("a Windows separator after the folder is read too", any(m.endswith("\\") for m in C._roots(STG)))
got = C.files_of([(NOW, str(STG) + "/../" + secret.name), (NOW, str(STG) + "/missing.png")], STG)
check("CANARY: a path trick or a file that is not there is never taken", got == {}, got)
if have_link:
    check("CANARY: a symlink in staging is never taken", C.files_of([(NOW, str(STG / "link.txt"))], STG) == {})
check("no text, nothing", C.files_of([(NOW, None), (NOW, "")], STG) == {})

# ---- 2. Names come back
fresh = staged("image.jpg")                                     # a new upload, still waiting in some composer
got = C.files_of([(NOW - 4 * 86400, block(fresh))], STG)
check("CANARY: a message older than the file never takes it (an earlier image.jpg)", got == {}, got)
found = C.files_of([(NOW, block(fresh))], STG)
check("a message written after the upload takes it", set(found) == {"image.jpg"}, found)
check("an older mention elsewhere does not shield it", C.still_mentioned(found, [(NOW - 4 * 86400, "image.jpg")]) == set())
check("a newer mention elsewhere does", C.still_mentioned(found, [(NOW + 5, "xem image.jpg")]) == {"image.jpg"})
check("open background work (no time) always does", C.still_mentioned(found, [(None, "gửi image.jpg")]) == {"image.jpg"})

# ---- 3. Deleting a chat through the route
client = TestClient(main.app, base_url="http://127.0.0.1:8080")
H = {"origin": "http://127.0.0.1:8080"}
store = main.get_store()


def chat(*texts):
    sid = store.create_session(brain=str(BR))
    for t in texts:
        store.append_message(sid, "user", t)
    return sid


def delete(sid):
    r = client.post(f"/sessions/{sid}/delete", headers=H)
    return r.status_code, (r.json() if r.status_code == 200 else r.text)


only = staged("chi-o-day.jpg", b"y" * 2048, age=5)
shared = staged("dung-chung.png", age=5)
s1 = chat(block(only, shared, outside), "ok")
s2 = chat(block(shared))
code, j = delete(s1)
check("the route answers ok and counts the files it removed", code == 200 and j.get("ok") and j.get("files_removed") == 1, j)
check("the file sent only in this chat is gone", not only.exists())
check("CANARY: a file another chat still mentions stays", shared.exists())
check("CANARY: a brain file the chat mentioned stays", outside.exists())
check("the chat itself is gone", store.get_session(s1) is None)
code, j = delete(s2)
check("deleting the last chat that mentions it removes the shared file", not shared.exists() and j.get("files_removed") == 1, j)

waiting = staged("image.jpg", age=0)
os.utime(waiting, (NOW + 3600, NOW + 3600))                     # uploaded later than the old chat below
old_chat = chat(block(waiting))
code, j = delete(old_chat)
check("CANARY: deleting an old chat leaves a newer upload of the same name", waiting.exists() and j.get("files_removed") == 0, j)

kept = staged("luu-tru.png", age=5)
s3 = chat(block(kept))
client.post(f"/sessions/{s3}/archive", data={"archived": "1"}, headers=H)
check("archiving keeps the files", kept.exists())

for label, make in (
        ("an open Kanban task", lambda name: main.tasks_feature.store.enqueue(str(BR), "Gửi file cho khách",
                                                                               "Gửi " + name + " cho khách lúc 9h")),
        ("a reminder", lambda name: (BR / "Javis" / "reminders.json").write_text(
            json.dumps([{"text": "nhắc gửi " + name}], ensure_ascii=False), encoding="utf-8")),
        ("a loop", lambda name: (BR / "Javis" / "loops" / "gui-file.md").write_text(
            "---\nenabled: false\n---\nMỗi sáng gửi " + name + "\n", encoding="utf-8"))):
    name = "cho-" + label.split()[-1].lower() + ".pdf"
    f = staged(name, age=5)
    sid = chat(block(f))
    make(name)
    code, j = delete(sid)
    check(f"CANARY: a file {label} still names stays", code == 200 and f.exists() and store.get_session(sid) is None, j)

orig_files_of = C.files_of
C.files_of = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
try:
    left = staged("loi-doc.png", age=5)
    s4 = chat(block(left))
    code, j = delete(s4)
    check("a failure reading the files never fails the delete, and keeps them", code == 200 and j.get("ok")
          and left.exists() and store.get_session(s4) is None, j)
finally:
    C.files_of = orig_files_of

orig_pending = main._pending_work_texts
main._pending_work_texts = lambda: (_ for _ in ()).throw(OSError("unreadable"))
try:
    left = staged("loi-viec-nen.png", age=5)
    s5 = chat(block(left))
    code, j = delete(s5)
    check("background work that cannot be read keeps every file", code == 200 and left.exists(), j)
finally:
    main._pending_work_texts = orig_pending

swap = staged("doi-giua-chung.png", age=5)
got = C.files_of([(NOW, block(swap))], STG)
os.utime(swap, (NOW + 10, NOW + 10))                           # replaced by a new upload between the two steps
check("a file replaced between the two steps is kept", C.remove(got)["files"] == 0 and swap.exists())

# ---- 4. The words
for lang, word in (("vi", "file đã gửi"), ("en", "files sent")):
    d = json.loads((ROOT / "dashboard" / "i18n" / (lang + ".json")).read_text(encoding="utf-8"))
    check(lang + ": the delete confirmation says the sent files go too", word in d.get("sess.del_ask", ""), d.get("sess.del_ask"))

check("no em or en dash in the new files", not any(ch in (Path(SERVER) / "chat_delete_files.py").read_text(encoding="utf-8")
                                                    + Path(__file__).read_text(encoding="utf-8")
                                                    for ch in (chr(0x2014), chr(0x2013))))

print()
if fails:
    print(f"FAIL - test_chat_delete_files: {len(fails)}")
    raise SystemExit(1)
print("ALL PASS")
