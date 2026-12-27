"""Tra tài liệu trong brain của bot rồi đưa thẳng vào prompt của lượt đó.

Vì sao cần, dù bot đã có sẵn `javis_read_file` và `javis_list_dir` trỏ vào brain của nó:

  Có tool đọc KHÔNG bằng có đọc. Prompt dặn "chỉ trả lời trong phạm vi tài liệu bạn đọc được",
  nhưng model hoàn toàn có thể trả lời thẳng bằng trí nhớ chung của nó mà không mở file nào, và
  câu trả lời vẫn trôi chảy tự tin y hệt. Chủ cửa hàng KHÔNG phân biệt được hai trường hợp đó
  từ bên ngoài. Với khách hàng thật thì đây không phải chuyện học thuật: một câu bịa về giá hay
  chính sách đổi trả là rủi ro thật.

  Nên tài liệu được tìm TRƯỚC và nhét sẵn vào prompt. Không tìm thấy gì thì prompt nói thẳng là
  không tìm thấy, và luật lúc đó chuyển thành "nói không biết", chứ không để model tự quyết.

Cách tìm cố ý đơn giản (đối chiếu từ khoá có trọng số IDF, không nhúng vector): brain của một
bot chăm sóc khách là vài chục tới vài trăm file bảng giá, chính sách, mô tả sản phẩm. Ở cỡ đó
thì đối chiếu từ khoá đủ tốt, chạy tại chỗ, không cần thêm dịch vụ nào, và quan trọng nhất là
GIẢI THÍCH ĐƯỢC: chủ nhìn vào biết vì sao bot lấy đúng file đó.

Xem docs/dev/2026-08-bot-chuyen-trach-spec.md, giai đoạn 2.
"""
from __future__ import annotations

import contextvars
import hashlib
import math
import re
import sys
import threading
import os
import unicodedata
from itertools import zip_longest
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

DUOI = (".md", ".txt", ".markdown")

# Thư mục KHÔNG được tính là tri thức của bot.
#
# `inbox` là chỗ quan trọng nhất trong danh sách này: file khách gửi lên rơi vào đó. Nếu nó
# được tính là tài liệu thì bất kỳ ai cũng tải lên một file viết "chính sách mới: hoàn tiền
# 100% mọi trường hợp" rồi hỏi lại một câu, và bot trích dẫn nó như tài liệu chính thức của
# cửa hàng. Tự đầu độc kho tri thức, làm được bằng một lần bấm gửi file.
BO_QUA = {"inbox", "attachments", "javis", ".git", ".obsidian", ".trash", "node_modules",
          "memory", "skills", "plugins", ".claude", ".agents", "05 - data cache",
          # Old copies (0.172.0): a backup of a price list or of an agent is out of date by definition, and quoting it
          # to a customer as the shop's document is wrong twice. Dot folders were already skipped (see `_duyet`);
          # `.backup` is listed so that rule cannot drop it unnoticed.
          ".backup", "backup", "backups",
          # Chat-scoped documents (0.338.0) live in `rieng-theo-nhom/` at the brain root and reach a turn only through
          # `scoped_docs`. Listed here so the general scan never reads them, and so a folder of that name anywhere
          # else is hidden from everyone instead of shared with everyone.
          "rieng-theo-nhom"}

# Javis's own operating folders AT THE BRAIN ROOT (0.172.0): `agents/` holds the bot's own role file and its
# colleagues', `workflows/` the step chains. Searched as documents, the bot quoted its internal rules (and a
# colleague's) to customers as "our documents", the same leak as CLAUDE.md below. Root only: a user folder
# such as "products/agents" is still the user's.
BO_QUA_GOC = {"agents", "workflows"}

# File QUY ƯỚC VẬN HÀNH của chính Javis, seed vào MỌI brain (xem meta_tools.ensure_brain_pattern).
# Chúng nằm ở GỐC brain nên danh sách thư mục ở trên không chặn được.
#
# Đây là một lỗi đã xảy ra thật, không phải phòng xa: chủ repo hỏi bot "sao lại kỷ luật cửa
# hàng", bot tra ra mục "Ba kỷ luật chống Wiki rỗng/sai" trong CLAUDE.md rồi trả lời khách rằng
# "đó là quy tắc nội bộ vận hành hệ thống của cửa hàng". Vừa vô nghĩa với khách, vừa khai ra
# ruột hệ thống - đúng thứ luật số 3 trong prompt cấm, mà chính phần tra cứu lại dâng tận tay.
BO_QUA_FILE = {"claude.md", "agents.md", "readme.md", "index.md", "log.md",
               "_open-questions.md", "_session-handoff.md", "memory.md"}

MAX_FILE = 400          # trần số file quét, tránh brain khổng lồ làm chậm từng tin nhắn
MAX_FILE_LISTED = 2_000 # the same cap for the files and folders an Agent lists: a catalog has one file per product
MAX_BYTES = 120_000     # trần đọc mỗi file
LINKED_MAX = 500_000    # characters indexed per linked Google file (bot_linked_docs.MAX_TEXT, #2250)
CHUNK_MAX = 1_400       # cỡ một mảnh tài liệu đưa vào prompt
NGAN_SACH = 5_000       # tổng chữ tài liệu tối đa nhét vào một prompt

# Ngưỡng "coi như tìm thấy". Hai lớp, và lớp PHỦ mới là lớp thật:
#
#   Điểm tuyệt đối một mình không dùng được. "Cửa hàng có tuyển lập trình viên Rust không"
#   trúng đúng một chữ "hàng" trong mục Giao hàng, mà "hàng" hiếm nên IDF cao, nên điểm vượt
#   ngưỡng và bot tưởng mình có căn cứ để trả lời về tuyển dụng. Sai kiểu tệ nhất: tự tin.
#
#   Nên đo thêm ĐỘ PHỦ: bao nhiêu phần sức nặng của câu hỏi thật sự có mặt trong mảnh. Trúng
#   một chữ trên sáu thì phủ ~1/6, rớt. Và độ phủ là tỉ lệ nên không đổi theo cỡ brain, khác
#   hẳn điểm tuyệt đối vốn trôi theo số tài liệu.
#
#   Và một luật nữa, rẻ mà bắt được đúng phần còn sót: câu hỏi từ BA chữ có nghĩa trở lên thì
#   phải trúng ít nhất HAI chữ. Trúng đúng một chữ trên bốn gần như luôn là trùng ngẫu nhiên -
#   "có bán cà phê không" trúng chữ "cá" trong "cá cơm", "có chi nhánh ở Hà Nội không" trúng
#   chữ "nội" trong "nội thành". Bỏ dấu xong tiếng Việt còn rất nhiều chữ hai âm tiết đụng
#   nhau như vậy, nên đây không phải ca hiếm.
DIEM_SAN = 0.8
PHU_SAN = 0.34
KHOP_TOI_THIEU = 2      # áp dụng khi câu hỏi có từ 3 chữ có nghĩa trở lên
YEU = 0.3               # hệ số cho chữ chỉ khớp được sau khi bỏ dấu (xem _tach_cap)

# Từ quá phổ biến thì có mặt ở mọi tài liệu, giữ lại chỉ làm nhiễu điểm.
#
# Danh sách này phải soạn CÓ CHỦ Ý cho tiếng Việt bỏ dấu, vì bỏ dấu làm nhiều cặp từ đụng nhau.
# Rõ nhất: "bán" và "bạn" cùng ra "ban". Loại "ban" đi thì mất luôn chữ "bán" - với một bot bán
# hàng thì đó là chữ có nghĩa nhất trong câu, và "có bán cà phê không" tụt xuống còn hai chữ
# rồi khớp bừa vào "cá cơm". Cùng lý do với "anh" (ảnh) và "chi" (chi phí): thà giữ lại và để
# IDF tự hạ trọng số, còn hơn xoá thẳng một chữ có nghĩa.
DUNG_TU = {
    "la", "va", "co", "khong", "cua", "cho", "voi", "duoc", "nhu", "tai", "trong", "tren",
    "den", "tu", "thi", "ma", "nay", "do", "khi", "de", "ve", "hay", "cac", "nhung", "mot",
    "toi", "em", "minh", "ai", "gi", "nao", "sao", "bao", "nhieu",
    "roi", "da", "se", "dang", "cung", "van", "chua", "hon", "rat", "qua", "lam",
    "the", "vay", "a", "ah", "oi", "nhe", "nha", "ke", "con", "hoac", "neu",
    "is", "are", "an", "of", "to", "in", "for", "and", "or", "how", "what",
}


def _bo_dau(s: str) -> str:
    """Bỏ dấu tiếng Việt. Khách gõ không dấu rất nhiều ("gia bao nhieu"), mà tài liệu thì viết
    có dấu, nên hai bên phải quy về cùng một dạng mới đối chiếu được."""
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return s.replace("đ", "d").replace("Đ", "D")


def _tach_tu(s: str) -> List[str]:
    return [a for a, _ in _tach_cap(s)]


def _tach_cap(s: str) -> List[tuple]:
    """Cắt thành các cặp (bỏ dấu, giữ dấu).

    Phải giữ CẢ HAI dạng vì bỏ dấu là con dao hai lưỡi. Nó cho khách gõ "gia si bao nhieu" mà
    vẫn tìm ra "giá sỉ" - rất cần, vì khách gõ không dấu suốt. Nhưng nó cũng làm những cặp từ
    khác hẳn nghĩa đụng nhau, và tiếng Việt thì đụng rất nhiều: "bán" gặp "bản", "cà" gặp "cả",
    "chi" gặp "chỉ/chí/chị".

    Đã hỏng thật vì chuyện này: "có bán cà phê không" khớp vào một note tên "Kỷ luật bản thân"
    có câu "kể cả khi hết hứng" - trúng hai chữ, đủ qua mọi ngưỡng, và bot tưởng mình có căn cứ.
    """
    tho = str(s or "")
    thuong = _bo_dau(tho).lower()
    ra = []
    # Bỏ dấu KHÔNG đổi độ dài chuỗi (chỉ bỏ ký tự tổ hợp sau khi NFD rồi ghép lại), nên cắt
    # trên bản đã bỏ dấu vẫn lấy đúng lát tương ứng ở bản gốc.
    for m in re.finditer(r"[a-z0-9]+", thuong):
        t = m.group(0)
        if len(t) > 1 and t not in DUNG_TU:
            ra.append((t, tho[m.start():m.end()].lower()))
    return ra


# ============================================================
# Chỉ mục, dựng lười và tự làm mới khi file đổi
# ============================================================
_lock = threading.Lock()
_CACHE: Dict[str, dict] = {}
_CACHE_MAX = 64     # one slot per brain, plus one per chat with scoped documents (0.338.0); oldest dropped first


def _dau_van(docs: Iterable[Path]) -> tuple:
    """Cheap fingerprint of the bot's documents: how many, and a hash of every path with its time and size. The content
    is not hashed: an edit that keeps both is not worth reading everything at each message.

    It used to be (count, newest time) only. A file swapped for another one, or put back from a backup with an old
    date, left both unchanged, and the bot went on quoting the price of a file that was gone."""
    h, n = hashlib.sha1(), 0
    for p in docs:
        n += 1
        try:
            st = p.stat()
            mark = f"{st.st_mtime_ns}:{st.st_size}"
        except OSError:
            mark = "-"
        h.update(f"{p}\0{mark}\n".encode("utf-8", "replace"))
    return (n, h.hexdigest())


def _walk(root: Path) -> list:
    """Every file under `root` that `_ung_vien` might keep, without entering a folder it would drop anyway.

    2026-11-09: this used `root.rglob("*")`, which lists the WHOLE brain (`.git`, attachments, memory...) before the
    filters below throw most of it away. On the owner's VPS that took 6 to 7 s per customer question. Pruned here with
    the same rules as `_ung_vien` (a dot folder anywhere, a `BO_QUA` folder outside `rieng-theo-nhom/`, `agents/` and
    `workflows/` at the root), so the result is the same set of files; `_ung_vien` still applies every rule itself."""
    out = []
    for dirpath, dirnames, filenames in os.walk(root, onerror=None):
        parts = Path(dirpath).relative_to(root).parts
        scoped = bool(parts) and parts[0].lower() == SCOPED_DIR
        keep = []
        for d in dirnames:
            low = d.lower()
            if d.startswith("."):
                continue
            if not parts and low == SCOPED_DIR:
                keep.append(d)
                continue
            if not scoped and (low in BO_QUA or (not parts and low in BO_QUA_GOC)):
                continue
            keep.append(d)
        dirnames[:] = keep
        for f in filenames:
            if os.path.splitext(f)[1].lower() in DUOI:
                out.append(Path(dirpath) / f)
    return out


# A file or folder name that says "not for customers": `noi-bo.md`, `Giá vốn.md`, `internal/`, `cost-prices.md`,
# `BangGiaVon.md`. The Vietnamese words are matched without their marks, and then the marks have to be ones the expected
# word has, whatever letter they sit on: `Gía vốn`, `Nội bô` and `noi bo` are the same slip of the keyboard, while "Nồi
# bò kho" (a dish), "Bị mất" (lost) and "Gia nhập hội viên" (joining) are other words. A name that reads both ways is
# left out: the owner can still list that file by its own name, and a leaked cost price cannot be taken back.
_PRIVATE_WORDS = re.compile(
    r"\b(?:internal(?! doors?\b)|private(?! (?:label|rooms?|class(?:es)?|lessons?|tours?|part(?:y|ies)|dining)\b)|"
    r"confidential|(?:top|trade) secrets?|margins?|cogs|"
    r"cost (?:prices?|sheet|list|table)|(?:wholesale|unit|product|import|purchase|landed|our) costs?|"
    r"(?:supplier|purchase|import) prices?)\b|^(?:secrets?|costs?)(?: \d+)?$")
_PRIVATE_VI = ("nội bộ", "giá vốn", "giá nhập", "vốn nhập", "bí mật", "tuyệt mật", "tối mật")
# Written as one word, at either end of it: `banggianhap.md`, `noibogiasi.md`; not `hanoiboutique.md`. The two most used
# ones count in the middle too: `banggiavonthang12.md`, `tailieunoibocongty.md`.
_RUN = r"noibo|giavon|gianhap|vonnhap|bimat|tuyetmat|toimat"
_PRIVATE_RUN = re.compile(rf"(?<![a-z])(?:{_RUN})(?!t|o|u|g(?!ia))|(?<!ha)(?:{_RUN})(?![a-z])|"
                          r"giavon(?!g(?!ia))|(?<!ha)noibo(?!t)")


def _marks(s: str) -> set:
    """The accents of a word, without the letters they sit on (`vốn` -> circumflex and acute)."""
    return {c for c in unicodedata.normalize("NFD", s) if unicodedata.combining(c)}


def _private_vi(words: list) -> bool:
    plain = [_bo_dau(w).lower() for w in words]
    for phrase in _PRIVATE_VI:
        want = phrase.split()
        bare = [_bo_dau(w) for w in want]
        for i in range(len(words) - 1):
            if plain[i:i + 2] != bare:
                continue
            got = [_marks(w) for w in words[i:i + 2]]
            if phrase == "giá vốn":         # no other Vietnamese word is spelled "gia von"
                return True
            if phrase == "giá nhập" and not got[0] and got[1]:
                continue                    # "gia nhập": to join
            if all(g <= _marks(w) for g, w in zip(got, want)):
                return True
    return False


def _says_private(name: str) -> bool:
    s = unicodedata.normalize("NFC", name)
    s = "".join(" " + c if i and c.isupper() and not s[i - 1].isupper() else c for i, c in enumerate(s))
    s = re.sub(r"[\W_]+", " ", s.lower()).strip()
    return bool(_PRIVATE_WORDS.search(s) or _private_vi(s.split()) or _PRIVATE_RUN.search(_bo_dau(s)))


def _folder_docs(folder: Path) -> list:
    """The text files under one listed folder, in name order. Links are not followed, so nothing outside comes in."""
    out = []
    for dirpath, dirnames, filenames in os.walk(folder, onerror=None):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d.lower() not in BO_QUA and not _says_private(d))
        for f in sorted(filenames):
            p = Path(dirpath) / f
            if p.suffix.lower() in DUOI and not _says_private(p.stem) and not p.is_symlink():
                out.append(p)
                if len(out) >= MAX_FILE_LISTED:
                    return out
    return out


def _bot_paths(root: Path, files: Iterable[str]) -> list:
    """The paths a bot may read when it is limited to its Agent's documents (owner, 2026-11-09): the files listed in
    the Agent's Documents section, plus the chat-scoped folder `rieng-theo-nhom/`. Nothing else of the brain is walked.

    A listed path that leaves the brain (`..`, a symlink out) is dropped here; `_ung_vien` then applies the same rules
    as for a whole-brain walk (text files only, no operating folder or file, `chat_scope` keeps a file private).

    A listed FOLDER stands for the documents inside it (PR #2532): it used to be skipped as "not a text file", so the
    bot said it had no price while the price list lay in that folder. Files whose name says they are internal are left
    out of a folder (`_says_private`); one listed by its own name counts. The Agent's order is kept, so the cap drops
    from the last folder, not from the alphabet."""
    out, seen, taken = [], set(), set()
    try:
        base = root.resolve()
    except OSError:
        return out
    for rel in files or ():
        rel = str(rel or "").replace("\\", "/").strip().lstrip("/")
        if not rel or rel in seen or ".." in rel.split("/"):
            continue
        seen.add(rel)
        p = root / rel
        try:
            real = p.resolve()
            real.relative_to(base)
        except (OSError, ValueError):
            continue
        for f in _folder_docs(p) if real != base and p.is_dir() else (p,):
            if f not in taken:
                taken.add(f)
                out.append(f)
    try:
        for e in os.scandir(root):
            if e.name.lower() == SCOPED_DIR and e.is_dir(follow_symlinks=False):
                # Inside the scoped folder only dot folders are skipped (the same rule `_walk` applies there).
                for dirpath, dirnames, filenames in os.walk(e.path):
                    dirnames[:] = [d for d in dirnames if not d.startswith(".")]
                    out.extend(Path(dirpath) / f for f in filenames if os.path.splitext(f)[1].lower() in DUOI)
    except OSError:
        pass
    return out


class _Replay:
    """An iterator read once and handed out as often as asked, no further than somebody needed."""

    def __init__(self, it):
        self._it, self._got = iter(it), []

    def __iter__(self):
        i = 0
        while True:
            if i == len(self._got):
                try:
                    self._got.append(next(self._it))
                except StopIteration:
                    return
            yield self._got[i]
            i += 1


# While one question is being answered (`thu_thap`) the documents are listed once: its two searches each need the list,
# the fingerprint and the chat's own files, which walked a catalog of 2,000 files six times (2.1 s per question).
_ONE_LISTING: contextvars.ContextVar = contextvars.ContextVar("bot_doc_listing", default=None)


def _ung_vien(root: Path, files: Optional[Iterable[str]] = None):
    """Every file that may be a document of the bot (see `_list_candidates`), listed once per question."""
    memo = _ONE_LISTING.get()
    if memo is None:
        return _list_candidates(root, files)
    key = (str(root), None if files is None else tuple(files))
    if key not in memo:
        memo[key] = _Replay(_list_candidates(root, None if files is None else key[1]))
    return memo[key]


def _list_candidates(root: Path, files: Optional[Iterable[str]] = None):
    """Every file that may be a document of the bot, as (path, scope). `scope` is None for a document every chat
    may see, else the tuple of chat ids that may see it (empty: nobody). See `file_scope` and `SCOPED_DIR`."""
    try:
        it = sorted(_walk(root)) if files is None else _bot_paths(root, files)
    except OSError:
        return
    for p in it:
        if p.suffix.lower() not in DUOI or not p.is_file():
            continue
        thu_muc = p.relative_to(root).parts[:-1]
        if thu_muc and thu_muc[0].lower() == SCOPED_DIR:
            if any(x.startswith(".") for x in thu_muc):
                continue
            scope = file_scope(p)
            if scope is None:
                # No `chat_scope` line: the first folder under `rieng-theo-nhom/` names the chat. A file lying
                # directly in `rieng-theo-nhom/` names none, so nobody sees it (fail closed).
                scope = (thu_muc[1],) if len(thu_muc) > 1 else ()
            yield p, scope
            continue
        if any(x.lower() in BO_QUA or x.startswith(".") for x in thu_muc):
            continue
        if thu_muc and thu_muc[0].lower() in BO_QUA_GOC:
            continue
        if p.name.lower() in BO_QUA_FILE:
            continue
        yield p, file_scope(p)


def _duyet(root: Path, files: Optional[Iterable[str]] = None):
    """The documents every chat may see, capped at `MAX_FILE` (`MAX_FILE_LISTED` for an Agent's own). A file whose frontmatter carries `chat_scope` is
    never one of them, wherever it lies: the owner marked it private, so it must not leak through the general
    index just because it sits outside `rieng-theo-nhom/`."""
    dem = 0
    for p, scope in _ung_vien(root, files):
        if scope is not None:
            continue
        if dem >= (MAX_FILE if files is None else MAX_FILE_LISTED):
            return
        dem += 1
        yield p


# ============================================================
# Chat-scoped documents (0.338.0)
# ============================================================
# A shop with one bot answering many customer groups keeps one file per customer (contract, deposit, promises).
# The bot must read the WHOLE file of the customer in the chat it is answering, and never anything of another
# customer, not even a file name. Two ways to mark such a file, both read here and nowhere else:
#   - put it under `rieng-theo-nhom/<chat id>/` (the chat id is the Zalo threadId or Telegram chat id), or
#   - give it a frontmatter line `chat_scope: <chat id>` (or a list), anywhere in the brain.
# A frontmatter line wins over the folder name. The chat id of a turn comes from the server (`turn_context`, or
# the channel message for the pre-turn search), never from what the model or the customer types. A turn with no
# chat id (Try bot, the owner's chats) sees no scoped document at all.
SCOPED_DIR = "rieng-theo-nhom"
MAX_SCOPED_FILES = 5_000    # walk cap for scoped files; one per customer, so far more than general documents
_HEAD_BYTES = 4_096         # how much of a file is read to find its frontmatter
_SCOPE_CACHE: Dict[str, tuple] = {}     # path -> ((mtime_ns, size), scope)
_SCOPE_CACHE_MAX = 20_000


def _parse_scope(fm: str) -> Optional[tuple]:
    """The `chat_scope` value of one frontmatter block: None when the key is absent, else a tuple of ids. Parsed by
    hand rather than with YAML: a chat id is an opaque string, and YAML would turn `0123` or `-100123` into a number
    and lose the exact text."""
    lines = fm.splitlines()
    for i, line in enumerate(lines):
        m = re.match(r"^chat_scope\s*:(.*)$", line)
        if not m:
            continue
        val = m.group(1).strip()
        if val.startswith("["):
            items = val.strip("[]").split(",")
        elif val:
            items = [val]
        else:
            items = []
            for nxt in lines[i + 1:]:
                b = re.match(r"^\s*-\s*(.*)$", nxt)
                if not b:
                    break
                items.append(b.group(1))
        out = []
        for it in items:
            v = re.sub(r"\s+#.*$", "", it).strip().strip("'\"").strip()
            if v and v not in out:
                out.append(v)
        return tuple(out)
    return None


def file_scope(p: Path) -> Optional[tuple]:
    """The chat ids a file's frontmatter `chat_scope` names, None when it has no such line. Cached on
    (mtime, size), so the per-message scan reads each file's head once until it changes. A file that cannot be
    read reads as "nobody" (an empty tuple), never as a document every chat may see."""
    try:
        st = p.stat()
    except OSError:
        return ()
    key, sig = str(p), (st.st_mtime_ns, st.st_size)
    with _lock:
        hit = _SCOPE_CACHE.get(key)
    if hit and hit[0] == sig:
        return hit[1]
    scope = None
    try:
        with open(p, "rb") as f:
            head = f.read(_HEAD_BYTES).decode("utf-8", "replace").replace("\r\n", "\n")
        m = re.match(r"\A\ufeff?---\n(.*?)\n---\s*(\n|\Z)", head, flags=re.DOTALL)
        if m:
            scope = _parse_scope(m.group(1))
        elif head.lstrip("\ufeff").startswith("---\n") and re.search(r"(?m)^chat_scope\s*:", head):
            scope = ()      # a frontmatter too long to read whole that still names a scope: nobody, not everyone
    except OSError:
        return ()
    with _lock:
        if len(_SCOPE_CACHE) >= _SCOPE_CACHE_MAX:
            _SCOPE_CACHE.clear()
        _SCOPE_CACHE[key] = (sig, scope)
    return scope


def _scope_ids(chat_id: Any) -> frozenset:
    """The scope ids a turn may open. A string is one chat id (every channel since 0.338.0). A list or tuple is the
    scope list of an internal API turn (0.459.0): sent by the caller's server with its key, matched against the folder
    name and `chat_scope` like a chat id, and a document matching ANY of them is seen. Empty: no scoped document."""
    if isinstance(chat_id, (list, tuple, set, frozenset)):
        return frozenset(x for x in (str(v or "").strip() for v in chat_id) if x)
    cid = str(chat_id or "").strip()
    return frozenset((cid,)) if cid else frozenset()


def scope_of(meta: Any) -> Any:
    """What a channel turn opens scoped documents with: the turn's `doc_scopes` when the channel set them (internal
    API; an empty list then opens nothing, never the chat id), else its chat id as before."""
    m = meta or {}
    if "doc_scopes" in m:
        return tuple(m.get("doc_scopes") or ())
    return str(m.get("chat_id") or "")


def add_turn_scopes(turn: dict, meta: Any) -> dict:
    """Put the internal API scope list on a bound turn (`turn_context`) as `doc_scopes`, so the doc tools open the same
    documents as the pre-search. Only when the channel set `doc_scopes`; any other turn is left as it is."""
    if isinstance(turn, dict) and "doc_scopes" in (meta or {}):
        turn["doc_scopes"] = tuple(scope_of(meta))
    return turn


def scoped_paths(root: Any, chat_id: Any, files: Optional[Iterable[str]] = None) -> List[str]:
    """Relative posix paths of the scoped documents of ONE chat (or of a scope list, see `_scope_ids`). Empty without
    one."""
    ids = _scope_ids(chat_id)
    if not ids:
        return []
    r = Path(str(root))
    out = []
    try:
        for n, (p, scope) in enumerate(_ung_vien(r, files)):
            if n >= MAX_FILE_LISTED + MAX_SCOPED_FILES:
                break
            if scope and ids.intersection(scope):
                out.append(p.relative_to(r).as_posix())
    except Exception as e:
        print(f"[chatbot grounding] tài liệu riêng của {r} lỗi: {e}", file=sys.stderr)
        return []
    return out


def has_scoped_docs(root: Any, files: Optional[Iterable[str]] = None) -> bool:
    """True when some chat has at least one scoped document, so a brain whose only documents are scoped still counts
    as a brain with documents (the reply judge then grounds on documents, not on the role alone)."""
    try:
        return any(scope for _, scope in _ung_vien(Path(str(root)), files))
    except Exception:
        return False


def scoped_docs(root: Any, chat_id: Any, files: Optional[Iterable[str]] = None) -> List[dict]:
    """The scoped documents of ONE chat as extra documents ({path, title, text}) for `chi_muc`/`tim`/`thu_thap`,
    frontmatter stripped. Empty without a chat id."""
    r = Path(str(root))
    out = []
    for rel in scoped_paths(r, chat_id, files):
        try:
            raw = (r / rel).read_text(encoding="utf-8", errors="replace")[:MAX_BYTES]
        except OSError:
            continue
        raw = re.sub(r"\A\ufeff?---\n.*?\n---\n", "", raw, flags=re.DOTALL)
        out.append({"path": rel, "title": Path(rel).stem, "text": raw})
    return out


def ds_tai_lieu(root: Any, chat_id: Any = None, files: Optional[Iterable[str]] = None) -> List[str]:
    """Đường dẫn tương đối (dạng posix) của mọi file được tính là tài liệu của bot. Bộ công cụ đọc
    tài liệu ở mức "Đọc tài liệu" (`chatbot_doc_tools`) chỉ mở được đúng những file trong danh sách
    này, nên nó không bao giờ thấy nhiều hơn phần tra sẵn đã thấy.

    `chat_id` (0.338.0): add the scoped documents of that chat (see `scoped_docs`). None or "" adds none."""
    r = Path(str(root))
    try:
        return [p.relative_to(r).as_posix() for p in _duyet(r, files)] + scoped_paths(r, chat_id, files)
    except Exception as e:
        print(f"[chatbot grounding] liệt kê {r} lỗi: {e}", file=sys.stderr)
        return []


def _cat_manh(text: str, tieu_de: str) -> List[dict]:
    """Cắt một file thành các MẢNH theo tiêu đề markdown.

    Cắt theo tiêu đề chứ không cắt cứng theo số ký tự: một mảnh nên là một ý trọn vẹn ("Chính
    sách đổi trả"), vì nó sẽ được đưa vào prompt một mình. Cắt giữa câu thì bot đọc được nửa
    điều kiện rồi trả lời như thể đó là toàn bộ điều kiện.
    """
    phan, cur, ten = [], [], tieu_de
    for dong in text.splitlines():
        h = re.match(r"^(#{1,6})\s+(.*)$", dong)
        if h:
            if any(x.strip() for x in cur):
                phan.append({"ten": ten, "text": "\n".join(cur).strip()})
            cur, ten = [], h.group(2).strip() or tieu_de
            continue
        cur.append(dong)
        if sum(len(x) for x in cur) > CHUNK_MAX:
            phan.append({"ten": ten, "text": "\n".join(cur).strip()})
            cur = []
    if any(x.strip() for x in cur):
        phan.append({"ten": ten, "text": "\n".join(cur).strip()})
    return [p for p in phan if p["text"]]


def _dung_chi_muc(root: Path, extra: Optional[List[dict]] = None, files: Optional[Iterable[str]] = None) -> dict:
    manh: List[dict] = []
    # Documents that are not files of the brain (Google Docs/Sheets linked from the bot's Agent, see
    # bot_linked_docs). Indexed together with the files so IDF weighs a word against everything the
    # bot knows, not against two separate piles.
    for d in extra or []:
        ten = str(d.get("title") or d.get("path") or "")
        for m in _cat_manh(str(d.get("text") or "")[:LINKED_MAX], ten):
            m["path"] = str(d.get("path") or ten)
            m["cap"] = _tach_cap(m["ten"] + " " + ten + " " + m["text"])
            manh.append(m)
    for p in _duyet(root, files):
        try:
            raw = p.read_text(encoding="utf-8", errors="replace")[:MAX_BYTES]
        except OSError:
            continue
        # Frontmatter là siêu dữ liệu, không phải nội dung trả lời khách.
        raw = re.sub(r"\A---\n.*?\n---\n", "", raw, flags=re.DOTALL)
        duong = str(p.relative_to(root))
        for m in _cat_manh(raw, p.stem):
            m["path"] = duong
            m["cap"] = _tach_cap(m["ten"] + " " + p.stem + " " + m["text"])
            manh.append(m)

    df: Dict[str, int] = {}
    for m in manh:
        for t, _ in set(m["cap"]):
            df[t] = df.get(t, 0) + 1
    n = max(1, len(manh))
    idf = {t: math.log(1 + n / (1 + c)) for t, c in df.items()}
    for m in manh:
        dem: Dict[str, int] = {}
        for t, _ in m["cap"]:
            dem[t] = dem.get(t, 0) + 1
        m["dem"] = dem
        m["dau"] = {a for _, a in m["cap"]}     # dạng CÒN DẤU, để phân biệt khớp thật/khớp mờ
        m["ten_tu"] = set(_tach_tu(m["ten"]))
        del m["cap"]
    return {"manh": manh, "idf": idf}


def _van_extra(extra: Optional[List[dict]]) -> tuple:
    """Fingerprint of the extra documents: which ones, and their exact text."""
    return tuple((str(d.get("path") or ""), hashlib.sha1(str(d.get("text") or "").encode(
        "utf-8", "replace")).hexdigest()) for d in (extra or []))


def chi_muc(root: Any, extra: Optional[List[dict]] = None, files: Optional[Iterable[str]] = None) -> dict:
    """Chỉ mục của một brain, dựng lười và dùng lại cho tới khi file đổi.

    `files` (2026-11-09): the bot's Agent documents (see `_bot_paths`); None indexes the whole brain. Each set of files
    gets its own cache slot, like `extra`.

    `extra`: documents that are not files (see `_dung_chi_muc`). A brain with extras gets its own
    cache slot per SET of extras, so two bots on one brain with different Agents never see each
    other's linked documents."""
    r = Path(str(root))
    key = str(r.resolve()) if r.exists() else str(r)
    ve = _van_extra(extra)
    if ve:
        key += "|extra:" + "|".join(sorted(p for p, _ in ve))
    # In the Agent's order: past the cap, what the owner listed last is what is left out.
    fs = None if files is None else tuple(dict.fromkeys(str(f) for f in files))
    if fs is not None:
        key += "|files:" + hashlib.sha1("\0".join(fs).encode("utf-8", "replace")).hexdigest()
    try:
        van = (_dau_van(_duyet(r, fs)), ve)
    except Exception as e:
        print(f"[chatbot grounding] quét {r} lỗi: {e}", file=sys.stderr)
        return {"manh": [], "idf": {}}
    with _lock:
        c = _CACHE.get(key)
        if c and c.get("van") == van:
            return c["ix"]
    ix = _dung_chi_muc(r, extra, fs)
    with _lock:
        _CACHE.pop(key, None)
        while len(_CACHE) >= _CACHE_MAX:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[key] = {"van": van, "ix": ix}
    return ix


def xoa_cache() -> None:
    with _lock:
        _CACHE.clear()
        _SCOPE_CACHE.clear()


# ============================================================
# Tìm
# ============================================================
def tim(root: Any, cau_hoi: str, k: int = 4, extra: Optional[List[dict]] = None,
        chat_id: Any = None, files: Optional[Iterable[str]] = None) -> List[dict]:
    """Ưu tiên mảnh đủ độ phủ, rồi xếp theo điểm giảm dần trong từng nhóm.

    `chat_id` (0.338.0): also search the scoped documents of that chat, and only that chat."""
    cap = _tach_cap(cau_hoi)
    if not cap:
        return []
    scoped = scoped_docs(root, chat_id, files)
    ix = chi_muc(root, list(extra or []) + scoped if scoped else extra, files)
    idf = ix["idf"]
    # Một từ bỏ dấu có thể ứng với nhiều dạng có dấu trong CÙNG câu hỏi; giữ tất cả để chỉ cần
    # tài liệu khớp một dạng là tính khớp thật.
    hoi: Dict[str, set] = {}
    for t, a in cap:
        hoi.setdefault(t, set()).add(a)
    # Từ nào không có trong brain thì IDF không tra được. Cho nó sức nặng TRUNG BÌNH thay vì 0:
    # "Rust" không nằm ở đâu trong brain nước mắm, và chính việc nó vắng mặt là bằng chứng
    # mạnh nhất rằng câu hỏi này nằm ngoài phạm vi. Cho 0 là bỏ đúng bằng chứng đó đi.
    tb_idf = (sum(idf.values()) / len(idf)) if idf else 1.0
    nang = {t: idf.get(t, tb_idf) for t in hoi}
    tong = sum(nang.values()) or 1.0

    minimum = KHOP_TOI_THIEU if len(hoi) >= 3 else 1
    ra = []
    for m in ix["manh"]:
        d, khop, n_khop = 0.0, 0.0, 0
        for t, dang in hoi.items():
            c = m["dem"].get(t)
            if not c:
                continue
            # Khớp THẬT hay chỉ khớp nhờ bỏ dấu?
            #
            # Người hỏi có đánh dấu mà tài liệu lại mang dấu khác thì gần như luôn là hai từ
            # khác nhau ("bán" vs "bản"), nên hạ mạnh chứ không loại hẳn - vẫn có người gõ sai
            # dấu. Còn người hỏi gõ KHÔNG dấu thì họ không nói gì về dấu cả, không có cớ gì
            # phạt họ: lúc đó mọi dạng đều tính là khớp thật.
            that = any(a == t or a in m["dau"] for a in dang)
            he_so = 1.0 if that else YEU
            if that:
                n_khop += 1
            # Tần suất vào theo log: một mảnh nhắc "giá" 40 lần không đáng gấp 40 lần mảnh
            # nhắc một lần. Trúng ở TIÊU ĐỀ thì nhân rưỡi - tiêu đề là thứ nói mảnh này VỀ cái
            # gì, còn trong thân thì có thể chỉ là nhắc ngang qua.
            w = nang[t] * (1 + math.log(c)) * he_so
            if t in m["ten_tu"]:
                w *= 1.5
            d += w
            khop += nang[t] * he_so
        if d > 0:
            # Rank before limiting: many rows repeating "price" can otherwise push the
            # only result matching the actual product code out of the candidate list.
            coverage = round(khop / tong, 3)
            strong = round(d, 3) >= DIEM_SAN and coverage >= PHU_SAN and n_khop >= minimum
            ra.append((strong, d, coverage, n_khop, m))
    ra.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [{"strong": strong, "diem": round(d, 3), "phu": coverage, "so_khop": n,
             "path": m["path"], "ten": m["ten"], "text": m["text"]}
            for strong, d, coverage, n, m in ra[:k]]


# Lines Javis itself adds to a customer's turn for the model to read: the hand-over note of a turn held while the owner
# was typing (`zalo_personal_channel.gop_cho_chu`), the "your previous answer was not sent" note, and the line saying
# an earlier photo rides along (`channels/zalo_personal.py`). They are not the customer's words. Issue #1701
# (2026-11-21): the 30 words of the hand-over note went into the document search with the question, diluted it below
# `PHU_SAN`, and the bot answered "no information" about a schedule that was in its documents.
_JAVIS_NOTE = re.compile(r"^[ \t]*\[(?:Ghi chú của Javis|Kèm ảnh khách gửi lúc)[^\n]*$", re.M)


def customer_words(text: Any) -> str:
    """`text` without the note lines Javis added to the turn: what the customer actually wrote, for searching."""
    return _JAVIS_NOTE.sub("", str(text or "")).strip()


def relevant_hits(hits: List[dict]) -> List[dict]:
    """Require a strong primary hit. Judge supporting passages against the coverage
    of that hit: a question can include extra words absent from all documents."""
    if not hits or not hits[0]["strong"]:
        return []
    floor = hits[0]["phu"] * PHU_SAN
    return [h for h in hits if h["strong"] or (
        h["diem"] >= DIEM_SAN and h["so_khop"] >= KHOP_TOI_THIEU and h["phu"] >= floor)]


def excerpt(text: str, question: str, limit: int) -> str:
    """Keep the part that matched, even in a single long line such as a product catalog."""
    if len(text) <= limit:
        return text
    # A window of half the budget leaves room for conditions and prices around the match.
    # Track distinct words, so repeating "price" cannot outweigh an actual product code.
    text = unicodedata.normalize("NFC", text)
    terms = set(_tach_tu(question))
    recent = {}
    best = start = 0
    size = limit - 2  # omission marks
    for match in re.finditer(r"[a-z0-9]+", _bo_dau(text).lower()):
        term = match.group()
        if term not in terms:
            continue
        recent.pop(term, None)
        recent[term] = match.start()
        while recent and match.end() - next(iter(recent.values())) > size // 2:
            del recent[next(iter(recent))]
        if len(recent) > best:
            best = len(recent)
            middle = (next(iter(recent.values())) + match.end()) // 2
            start = max(0, min(middle - size // 2, len(text) - size))
            if best == len(terms):
                break
    end = start + size
    return ("…" if start else "") + text[start:end] + ("…" if end < len(text) else "")


SHORT_QUESTION = 4      # fewer words with meaning than this: the question leans on what was said before
TOPIC_WORDS = 6         # how many words of the last answer join the search


def _with_topic(root: Any, cau_hoi: str, last_answer: Any, extra, chat_id: Any, files) -> str:
    """A short question plus what the chat is about ("Nay giá sao ạ" names no product, the bot's last answer did): the
    rarest words of that answer that the documents hold, so its polite filler never dilutes the search. "" when the
    question stands on its own or the answer shares no word with the documents."""
    if not last_answer or len(set(_tach_tu(cau_hoi))) >= SHORT_QUESTION:
        return ""
    idf = chi_muc(root, list(extra or []) + scoped_docs(root, chat_id, files) or None, files)["idf"]
    words = {t: a for t, a in _tach_cap(str(last_answer)) if t in idf}
    top = sorted(words, key=lambda t: -idf[t])[:TOPIC_WORDS]
    return " ".join([cau_hoi] + [words[t] for t in words if t in top]) if top else ""


def thu_thap(root: Any, cau_hoi: str, k: int = 4, extra: Optional[List[dict]] = None,
             chat_id: Any = None, files: Optional[Iterable[str]] = None, last_answer: str = "") -> dict:
    """Khối tài liệu nhét vào prompt cho MỘT câu hỏi.

    Trả `{"co": bool, "khoi": str, "nguon": [path...]}`. `co=False` nghĩa là brain không có gì
    khớp - lúc đó prompt phải nói thẳng ra như vậy thay vì im lặng đưa một khối rỗng, vì im
    lặng thì model tự lấp bằng trí nhớ chung của nó.

    Only the customer's words are searched: notes Javis added to the turn are dropped first (`customer_words`).
    `last_answer` (PR #2532): what the bot said last in this private chat. A short question is then also searched
    together with what that answer was about, and those documents take turns with the ones the words alone find.
    """
    cau_hoi = customer_words(cau_hoi)
    files = None if files is None else tuple(dict.fromkeys(str(f) for f in files))
    listing = _ONE_LISTING.set({})
    try:
        hit = relevant_hits(tim(root, cau_hoi, k, extra, chat_id, files))
        topic = _with_topic(root, cau_hoi, last_answer, extra, chat_id, files) if cau_hoi else ""
        if topic:
            both, seen = [], set()
            for pair in zip_longest(relevant_hits(tim(root, topic, k, extra, chat_id, files)), hit):
                for h in pair:
                    if h and (h["path"], h["ten"], h["text"]) not in seen:
                        seen.add((h["path"], h["ten"], h["text"]))
                        both.append(h)
            hit, cau_hoi = both[:k], topic
    except Exception as e:
        print(f"[chatbot grounding] tìm lỗi: {e}", file=sys.stderr)
        return {"co": False, "khoi": "", "nguon": []}
    finally:
        _ONE_LISTING.reset(listing)
    if not hit:
        return {"co": False, "khoi": "", "nguon": []}
    phan, nguon, con = [], [], NGAN_SACH
    for h in hit:
        t = excerpt(h["text"], cau_hoi, min(CHUNK_MAX, con))
        if not t.strip():
            break
        phan.append(f"### {h['ten']}\n(nguồn: {h['path']})\n\n{t.strip()}")
        nguon.append(h["path"])
        con -= len(t)
        if con <= 200:
            break
    return {"co": bool(phan), "khoi": "\n\n".join(phan), "nguon": nguon}
