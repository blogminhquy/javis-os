"""javis_wiki: the brain's wiki/ and sources/ searched instead of read whole (2026-12-03).

    python tests/python/test_wiki_recall.py      (no network, no engine)

A question about the wiki used to read wiki/index.md (about 20,000 characters for 200 pages) and then whole pages.
The tool searches an index of both folders, follows [[links]] one hop, reads one section of a page, gives a compact
map, and says what a budget cut left out.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import asyncio
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-wiki-state-")
os.environ["BRAINS_DIR"] = tempfile.mkdtemp(prefix="javis-wiki-brains-")
os.environ.pop("JAVIS_WIKI_RECALL", None)

import wiki_recall as wr  # noqa: E402

fails = []


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond else f"\n     {str(detail)[:400]}"))
    if not cond:
        fails.append(name)


def write(root: Path, rel: str, text: str):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


BRAIN = Path(tempfile.mkdtemp(prefix="javis-wiki-brain-"))
STATE = Path(tempfile.mkdtemp(prefix="javis-wiki-db-"))

write(BRAIN, "07 - Wiki/Pareto.md",
      "---\ntype: wiki\n---\n# Pareto\n\nNguyên lý 80/20 trong bán hàng.\n\n"
      "## Áp dụng\n\n80% doanh thu đến từ 20% khách. Chăm kỹ nhóm khách này.\n\n"
      "## Giới hạn\n\nKhông phải lúc nào cũng đúng tỉ lệ 80/20.\n")
write(BRAIN, "07 - Wiki/marketing/Phễu 8+2.md",
      "# Phễu 8+2\n\nPhễu gồm 8 bước nuôi dưỡng và 2 bước chốt đơn hàng. Liên quan [[Pareto]], "
      "[[07 - Wiki/marketing/Email nuôi dưỡng|chuỗi email]] và [[Trang chưa có]].\n")
write(BRAIN, "07 - Wiki/marketing/Email nuôi dưỡng.md",
      "# Email nuôi dưỡng\n\nMỗi email một ý, gửi cách nhau 2 ngày. Xem [[Phễu 8+2#Bước chốt]].\n")
write(BRAIN, "07 - Wiki/Mồ côi.md", "# Mồ côi\n\nTrang này không link tới đâu về chủ đề quạt trần.\n")
write(BRAIN, "07 - Wiki/index.md", "# Index\n\n- [[Pareto]] nước mắm đặc biệt\n")
write(BRAIN, "07 - Wiki/log.md", "## [2026-12-01] ingest | nước mắm đặc biệt\n")
write(BRAIN, "07 - Wiki/_open-questions.md", "- nước mắm đặc biệt?\n")
write(BRAIN, "07 - Wiki/.hidden/Ẩn.md", "# Ẩn\n\nnước mắm đặc biệt\n")
write(BRAIN, "sources/sach-80-20.md",
      "---\ntype: source\n---\n# Sách 80/20\n\nTóm tắt sách về nguyên lý Pareto: 80% kết quả từ 20% nguyên nhân. "
      "Ghi chú thêm [[Pareto]] và [[2026-12-01]].\n")
write(BRAIN, "01 - Daily Log/2026-12-01.md", "# Nhật ký\n\nnước mắm đặc biệt trong nhật ký\n")
write(BRAIN, "07 - Wiki/notes.txt", "nước mắm đặc biệt\n")


def tool(args, root=BRAIN, state=STATE):
    return wr.run_tool(str(root), args, state)


# ============================================================
# 1. What gets indexed
# ============================================================
files, truncated = wr.scan(BRAIN)
rels = {f.rel for f in files}
check("wiki pages and sources are indexed, with their kind",
      {f.rel: f.kind for f in files}.get("07 - Wiki/Pareto.md") == "wiki"
      and {f.rel: f.kind for f in files}.get("sources/sach-80-20.md") == "source", sorted(rels))
check("index.md, log.md, _-prefixed, hidden and non-.md files are not indexed",
      not any(r.endswith(("index.md", "log.md", "_open-questions.md", "notes.txt")) or "/.hidden/" in r for r in rels),
      sorted(rels))
check("notes outside wiki/ and sources/ are not indexed", not any(r.startswith("01 - Daily Log") for r in rels))
check("a brain with no wiki/ or sources/ folder is not given one",
      not wr.layer_dirs(Path(tempfile.mkdtemp())) and not truncated)

s = tool({"op": "search", "query": "nước mắm đặc biệt"})
check("text only in skipped files is never found", "Nothing in wiki/ or sources/" in s, s)

outside = Path(tempfile.mkdtemp(prefix="javis-wiki-outside-")) / "secret.md"
outside.write_text("# Secret\n\nmật khẩu ngân hàng 123456\n", encoding="utf-8")
try:
    os.symlink(outside, BRAIN / "07 - Wiki" / "Liên kết.md")
    linked = True
except (OSError, NotImplementedError):   # Windows without the symlink right
    linked = False
if linked:
    check("a note that is a symlink out of the brain is never indexed",
          "07 - Wiki/Liên kết.md" not in {f.rel for f in wr.scan(BRAIN)[0]})
    check("nor found by a search", "123456" not in tool({"op": "search", "query": "mật khẩu ngân hàng"}))
    check("nor read by name", tool({"op": "read", "page": "Liên kết"}).startswith("ERROR"))
    (BRAIN / "07 - Wiki" / "Liên kết.md").unlink()

# One odd file skips that file only; the tool keeps working for the rest of the brain.
odd = []
try:
    os.symlink(BRAIN / "07 - Wiki" / "Vòng B.md", BRAIN / "07 - Wiki" / "Vòng A.md")
    os.symlink(BRAIN / "07 - Wiki" / "Vòng A.md", BRAIN / "07 - Wiki" / "Vòng B.md")
    odd += [BRAIN / "07 - Wiki" / "Vòng A.md", BRAIN / "07 - Wiki" / "Vòng B.md"]
except (OSError, NotImplementedError):
    pass
if os.name != "nt":   # a name that is not UTF-8, as unzipped from a legacy-encoded archive on Linux
    raw = os.path.join(os.fsencode(BRAIN / "07 - Wiki"), b"cu\xe1 ma\xff.md")
    with open(raw, "wb") as fh:
        fh.write("# Cũ\n\nghi chú tên lạ\n".encode("utf-8"))
    odd.append(raw)
if odd:
    check("a symlink loop or a name that is not UTF-8 does not break the tool",
          tool({"op": "map"}).startswith("Knowledge map:") and "passages" in tool({"op": "search", "query": "Pareto"}))
    for x in odd:
        os.unlink(x)

# ============================================================
# 2. op=search
# ============================================================
s = tool({"op": "search", "query": "Pareto 80/20"})
lines = s.splitlines()
check("search lists passages best first", "passages from wiki/ and sources/" in lines[0], s[:300])
first_hit = next((ln for ln in lines if ln.startswith("[")), "")
check("a wiki page ranks ahead of the source saying the same thing", "Pareto" in first_hit
      and "Sách" not in first_hit, first_hit)
check("each passage carries an id and its line range", first_hit.split("]")[0][1:].isdigit() and "(lines " in first_hit)
check("related pages come one [[link]] hop away", "Linked to these notes" in s and "Phễu 8+2" in s, s[-300:])

s = tool({"op": "search", "query": "don hang chot"})
check("a query typed without accents finds accented words, đ included", "Phễu 8+2" in s, s[:200])

s = tool({"op": "search", "query": "zzqx khôngcó"})
check("a miss says the wiki does not cover it", "does not cover it" in s, s)
check("an empty query is an error", tool({"op": "search", "query": " "}).startswith("ERROR"))
check("an unknown op is an error", tool({"op": "delete"}).startswith("ERROR"))
check("no brain folder is an error", wr.run_tool("", {"op": "map"}, STATE).startswith("ERROR"))

# ============================================================
# 3. The budget cut is honest
# ============================================================
items = [("first", "A" * 900), ("second", "B" * 900), ("third", "C" * 900)]
cut = wr.render_budget("Head:", items, 1500)
check("the best item is always kept, even past the budget", "A" * 900 in cut and "B" * 900 not in cut, cut[:200])
check("the cut names what it left out and the size that fetches it all",
      "second" in cut and "third" in cut and "max_chars=" in cut, cut[-300:])
whole = wr.render_budget("Head:", items, 24000)
check("nothing is cut when it fits", all(x * 900 in whole for x in "ABC") and "max_chars=" not in whole)

big = Path(tempfile.mkdtemp(prefix="javis-wiki-big-"))
for i in range(40):
    write(big, f"wiki/Trang {i}.md", f"# Trang {i}\n\n" + f"quạt trần tiết kiệm điện mẫu {i}. " * 40 + "\n")
s = tool({"op": "search", "query": "quạt trần tiết kiệm điện", "limit": 20}, root=big)
check("a search answer stays inside its default budget", len(s) <= wr.SEARCH_MAX + 400, len(s))
check("and says what it cut", "max_chars=" in s or "narrow" in s, s[-300:])

# ============================================================
# 4. op=read
# ============================================================
s = tool({"op": "read", "page": "[[Pareto#Áp dụng]]"})
check("a [[Page#Section]] link reads just that section", "80% doanh thu" in s and "Không phải lúc nào" not in s, s)
check("the section answer says where it sits in the file", "lines " in s and "07 - Wiki/Pareto.md" in s)
s = tool({"op": "read", "page": "Pareto", "section": "gioi han"})
check("a section is matched without accents", "Không phải lúc nào" in s and "80% doanh thu" not in s, s)
s = tool({"op": "read", "page": "Pareto", "section": "Không có mục này"})
check("an unknown section lists the headings", s.startswith("ERROR") and "Áp dụng" in s, s)
s = tool({"op": "read", "page": "Pareto"})
check("a short page reads whole, with its links both ways", "Nguyên lý 80/20" in s and "Linked from:" in s, s)
s = tool({"op": "read", "page": "07 - Wiki/marketing/Phễu 8+2.md"})
check("a page is found by its path too", "8 bước nuôi dưỡng" in s and "Links to:" in s, s)
s = tool({"op": "read", "page": "Không tồn tại"})
check("an unknown page is an error, not a guess", s.startswith("ERROR") and "no note" in s, s)

long_page = "# Dài\n\nMở đầu ngắn.\n\n" + "".join(
    f"## Mục {i}\n\n" + f"Nội dung mục {i} rất dài. " * 120 + "\n\n" for i in range(12))
write(BRAIN, "07 - Wiki/Dài.md", long_page)
s = tool({"op": "read", "page": "Dài"})
check("a long page with no section named gives its outline instead", "outline" in s and "## Mục 3" in s
      and "Nội dung mục 3" not in s, s[:400])
check("the outline keeps the opening text under the H1 title", "Mở đầu ngắn." in s, s[:400])
s = tool({"op": "read", "page": "Dài", "section": "Mục 3"})
check("then one part of it reads alone", "Nội dung mục 3" in s and "Nội dung mục 4" not in s)

write(BRAIN, "sources/băng ghi âm.md", "băng ghi âm cuộc họp " * 5000)   # one 100,000-character line
s = tool({"op": "read", "page": "băng ghi âm", "max_chars": 1500})
check("a first line longer than the budget is cut inside, not returned whole",
      len(s) <= 1500 + 300 and "Cut inside line 1" in s, (len(s), s[-300:]))
(BRAIN / "sources/băng ghi âm.md").unlink()

hit = tool({"op": "search", "query": "chăm kỹ nhóm khách"})
cid = next((ln.split("]")[0][1:] for ln in hit.splitlines() if ln.startswith("[")), "")
s = tool({"op": "read", "id": cid})
check("a passage reads by its id with the text around it", f"Passage {cid}" in s and "Chăm kỹ" in s, s[:300])
check("a wrong id says to search again", "search again" in tool({"op": "read", "id": 999999}))

# ============================================================
# 5. op=map
# ============================================================
(BRAIN / "attachments").mkdir()
(BRAIN / "attachments" / "anh-1.jpg").write_bytes(b"\xff\xd8")
(BRAIN / "attachments" / "bao-cao.pdf").write_bytes(b"%PDF")
write(BRAIN, "sources/ảnh chụp.md", "# Ảnh chụp\n\n![[anh-1.jpg]] và [[bao-cao.pdf]] và ![[khong-co.png]]\n")
s = tool({"op": "map"})
check("the map counts pages, sources and links", s.startswith("Knowledge map:") and "wiki pages" in s, s)
check("the map stays compact", len(s) <= wr.MAP_MAX, len(s))
check("the map names the most linked page first, by its short name", "Most linked: Phễu 8+2 (3), Pareto (2)" in s, s)
check("the map lists orphan wiki pages", "Orphans" in s and "Mồ côi" in s, s)
check("the map lists broken links", "Broken links" in s and "[[trang chưa có]]" in s, s)
check("a link to a note elsewhere in the brain is not broken", "2026-12-01" not in s, s)
check("an embed of an image or a PDF that exists is not broken", "anh-1.jpg" not in s and "bao-cao.pdf" not in s, s)
check("an embed of a file that does not exist is broken", "[[khong-co.png]]" in s, s)
check("folders are grouped two levels deep", "07 - Wiki/marketing 2" in s, s)

empty = Path(tempfile.mkdtemp(prefix="javis-wiki-empty-"))
check("a brain with no notes says so", tool({"op": "map"}, root=empty) == wr.NO_NOTES)

# ============================================================
# 6. Incremental sync
# ============================================================
e = wr.engine(STATE)
t = time.time()
e.sync(BRAIN)
check("an unchanged brain syncs fast", time.time() - t < 1.0)
write(BRAIN, "07 - Wiki/Mồ côi.md", "# Mồ côi\n\nGiờ có nhắc [[Pareto]] và chuyện máy lọc nước.\n")
s = tool({"op": "search", "query": "máy lọc nước"})
check("an edited page is searched with its new text", "Mồ côi" in s, s[:200])
s = tool({"op": "map"})
check("an edited page's links are updated", "Pareto (3)" in s, s)
check("a page that links out but that no note links to is still an orphan",
      "Mồ côi" in s.split("Orphans", 1)[-1].split("\n", 1)[0], s)
(BRAIN / "07 - Wiki/Mồ côi.md").unlink()
check("a deleted page is gone from search", "Nothing" in tool({"op": "search", "query": "máy lọc nước"}))

# ============================================================
# 7. Wiring: hub, engine clip, switch, skills
# ============================================================
os.environ["JAVIS_WIKI_RECALL"] = "0"
check("JAVIS_WIKI_RECALL=0 turns the tool off", not wr.tool_available())
os.environ.pop("JAVIS_WIKI_RECALL", None)
check("the tool is on by default", wr.tool_available())

spec, entry = wr.build(str(BRAIN), STATE)
check("the tool is read-only", entry["effect"] == "read" and entry["required_mode"] == "readonly")
check("the tool is not a core tool", not entry.get("hat_nhan") and not spec.get("hat_nhan"))
out = asyncio.run(entry["call"]({"op": "map"}))
check("the route entry answers through a thread", out.startswith("Knowledge map:"), out[:100])

import mcp_hub  # noqa: E402


def reachable(mode, **kw):
    """javis_wiki is in the brain's tool list: shown directly, or in the pool the tool search finds it in."""
    _t, route = asyncio.run(mcp_hub.discover_all(mode, vault_root=str(BRAIN), force_refresh=True, **kw))
    if "javis_wiki" in route:
        return True
    search = route.get("javis_search_tools")
    return bool(search) and '"javis_wiki"' in str(asyncio.run(search["call"]({"query": "wiki"})))


check("the owner's chats get javis_wiki", reachable("full"))
check("the read-only level gets it too", reachable("suggest"))
check("a customer bot never gets it", not reachable("full", for_bot=True))

import engine  # noqa: E402
check("API engines do not clip it at 8,000 characters (it cuts itself)", "javis_wiki" in engine.CAT_RONG)

qw = (ROOT / ".claude/skills/query-wiki/SKILL.md").read_text(encoding="utf-8")
check("query-wiki searches with javis_wiki before reading files",
      qw.index("javis_wiki") < qw.index("Không có tool `javis_wiki`"))
lw = (ROOT / ".claude/skills/lint-wiki/SKILL.md").read_text(encoding="utf-8")
check("lint-wiki starts from the map", "javis_wiki` op=map" in lw)
DASHES = (chr(0x2014), chr(0x2013))   # em and en dash, never in this repo
for p in ("server/wiki_recall.py", ".claude/skills/query-wiki/SKILL.md", ".claude/skills/lint-wiki/SKILL.md"):
    check(f"no em or en dash in {p}", not any(ch in (ROOT / p).read_text(encoding="utf-8") for ch in DASHES))

e.close()
print(f"\n{'ALL OK' if not fails else str(len(fails)) + ' FAIL'}")
sys.exit(1 if fails else 0)
