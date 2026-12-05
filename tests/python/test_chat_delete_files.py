"""Deleting a chat deletes the files sent in it (2026-12-05).

    python tests/run.py chat_delete_files      (no network, no model call)

A file dropped into a chat box lands in the staging folder and the message carries its path. Deleting the chat used to
leave the file there until the staging sweep (3 days). Now:

  1. The pure part: which staged files a chat's text points at. The main chat's "[File đính kèm ...]" block, a path
     with spaces, one inside a sentence or a tool call, the resolved and the configured spelling of the folder, a
     Windows separator. Never a file outside staging, a path trick, a symlink out, or a file that is not there.
  2. Deleting a chat deletes its sent files, keeps one another chat still mentions, keeps every brain file it
     mentions, and keeps everything when the chat is only archived.
  3. Deleting a team deletes the files sent in the team's chat.
  4. The delete confirmation says the files go too, in both languages.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import tempfile
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-chat-delete-files-")
BR = Path(tempfile.mkdtemp(prefix="javis-chat-delete-files-brain-")).resolve()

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


def staged(name, data=b"x" * 10):
    p = STG / name
    p.write_bytes(data)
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
link = STG / "link.txt"
try:
    os.symlink(secret, link)
    have_link = True
except OSError:
    have_link = False

got = C.files_of([block(a, b, outside)], STG)
check("the attached-file block: both staged files, names with spaces and accents", set(got) == {a.name, b.name}, got)
check("a brain file named in the same block is not a sent file", str(outside) not in map(str, got.values()))
got = C.files_of(["đã đọc xong " + str(c) + ". Còn gì nữa không?"], STG)
check("a path inside a sentence is cut back to the real file", set(got) == {"note.txt"}, got)
got = C.files_of(['{"name": "javis_read_file", "input": {"path": "' + str(b) + '"}}'], STG)
check("a path inside a tool call", set(got) == {"hop dong.pdf"}, got)
check("a Windows separator after the folder is read too", any(m.endswith("\\") for m in C._roots(STG)))
got = C.files_of([str(STG) + "/../" + secret.name, str(STG) + "/missing.png"], STG)
check("CANARY: a path trick or a file that is not there is never taken", got == {}, got)
if have_link:
    check("CANARY: a symlink pointing out of staging is never taken", C.files_of([str(link)], STG) == {})
check("no text, nothing", C.files_of([None, ""], STG) == {})
check("still_mentioned matches the bare name", C.still_mentioned({"a.png", "b.png"}, ["xem a.png nhé"]) == {"a.png"})

# ---- 2. Deleting a chat through the route
client = TestClient(main.app, base_url="http://127.0.0.1:8080")
H = {"origin": "http://127.0.0.1:8080"}
store = main.get_store()


def chat(*texts):
    sid = store.create_session(brain=str(BR))
    for t in texts:
        store.append_message(sid, "user", t)
    return sid


only = staged("chi-o-day.jpg", b"y" * 2048)
shared = staged("dung-chung.png")
s1 = chat(block(only, shared, outside), "ok")
s2 = chat(block(shared))
r = client.post(f"/sessions/{s1}/delete", headers=H)
j = r.json()
check("the route answers ok and counts the files it removed", r.status_code == 200 and j.get("ok")
      and j.get("files_removed") == 1, j)
check("the file sent only in this chat is gone", not only.exists())
check("CANARY: a file another chat still mentions stays", shared.exists())
check("CANARY: a brain file the chat mentioned stays", outside.exists())
check("the chat itself is gone", store.get_session(s1) is None)
r = client.post(f"/sessions/{s2}/delete", headers=H)
check("deleting the last chat that mentions it removes the shared file", not shared.exists() and r.json().get("files_removed") == 1)

kept = staged("luu-tru.png")
s3 = chat(block(kept))
client.post(f"/sessions/{s3}/archive", data={"archived": "1"}, headers=H)
check("archiving keeps the files", kept.exists())
r = client.post(f"/sessions/{s3}/delete", headers=H)
check("a chat with no file left to remove still deletes", r.status_code == 200 and r.json().get("ok"))

orig = C.files_of
C.files_of = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
try:
    left = staged("loi-doc.png")
    s4 = chat(block(left))
    r = client.post(f"/sessions/{s4}/delete", headers=H)
    check("a failure reading the files never fails the delete, and keeps them", r.status_code == 200
          and r.json().get("ok") and left.exists() and store.get_session(s4) is None, r.text)
finally:
    C.files_of = orig

# ---- 3. A team's chat
import team_api  # noqa: E402

tf = staged("tai-lieu-nhom.pdf")
s5 = chat(block(tf))


class _Deps:
    def session_store(self):
        return store


drop = None
for name in dir(team_api):
    obj = getattr(team_api, name)
    if isinstance(obj, type) and hasattr(obj, "_drop_session"):
        drop = obj
        break
check("the team service that deletes a team's chat is found", drop is not None)
if drop is not None:
    svc = drop.__new__(drop)
    svc.deps = _Deps()
    svc._drop_session(s5)
    check("deleting a team removes the files sent in its chat", not tf.exists() and store.get_session(s5) is None)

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
