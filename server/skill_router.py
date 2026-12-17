"""
skill_router.py - Nguồn chân lý DUY NHẤT cho việc khám phá skill, dùng chung bởi main.py và
mcp_hub.py để hai nơi KHÔNG bao giờ lệch nhau (tránh cảnh "API thấy skill mới, CLI thấy skill cũ").

Bố trí thư mục skill trong 1 brain:
  - CANONICAL (nơi ghi chuẩn) = <brain>/skills/<slug>/SKILL.md   (phẳng, cùng hướng agents/workflows/memory)
  - FALLBACK đọc (tương thích ngược, KHÔNG ghi vào đây):
        <brain>/.claude/skills/<slug>   - legacy + là bản MIRROR cho Claude Code native (cwd=brain)
        <brain>/.agents/<slug>          - vị trí rất cũ
  - Skill TẮT: <base>/.disabled/<slug>

Nguyên tắc độc lập engine: đây là router do Javis SỞ HỮU. Mọi engine (Claude/Codex/OpenRouter/
OpenAI/Anthropic API) dùng skill qua router này (list bơm vào system prompt + tool javis_use_skill),
KHÔNG phụ thuộc cơ chế native của Claude. `.claude/skills` chỉ là bản mirror phái sinh (bonus).

Mọi hàm ở đây CHỈ ĐỌC, an toàn OSError. Việc GHI/DI CHUYỂN (migration legacy → canonical, mirror
canonical → .claude) nằm ở system_sync.py.

Module này cũng sở hữu TRẦN MÔ TẢ (SKILL_DESC_MAX / SKILL_SUMMARY_MAX) - trước đây mỗi nơi
tự cắt một kiểu (60 ở hub, 100 ở system prompt, 140 ở fallback) nên người viết skill không
biết mình bị chấm theo thước nào.
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Optional
import hashlib
import os
import stat
from dataclasses import dataclass

import fastyaml
from skill_asset_io import open_skill_source

# slug 1 đoạn an toàn (không '/', không '..') → chống path traversal khi join base/slug
_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

# Khoá frontmatter theo ngôn ngữ: `description_en`, `name_en`, ... Chỉ 2 ký tự mã ngôn ngữ,
# cùng dạng chuẩn hoá với lang_registry.chuan_hoa (vi/en/th...).
_KHOA_NGON_NGU_RE = re.compile(r"^(name|description)_([a-z]{2})$")

# Thứ tự ưu tiên đọc: canonical trước, rồi các fallback (canonical "thắng" khi trùng slug).
_READ_BASES = ("skills", ".claude/skills", ".agents")

# Longest description a skill may have: 1,024 characters, the Agent Skills standard (2026-11-27). Skills imported
# from Anthropic or any other store are written to it, and the old cap of 150 cut up to 85% of them.
#
# Until 2026-11-27 the cap was 150 because the description went into the system prompt for every skill, and a
# longer tail was cut silently there. It no longer goes there: the prompt names the skills (slug only) and
# `skill_finder` ranks every skill by its WHOLE description each turn, putting the few that fit in front of the
# model. So a description can say what the skill does and when to use it, in full. Still enforced at every WRITE
# (POST /skills, learn.py), so nothing longer is stored and then cut.
SKILL_DESC_MAX = 1024

# The short form, where one line per skill is still shown: the mirror in `.claude/skills` that Claude Code loads
# natively (system_sync cuts the mirror's copy there, the canonical file keeps the whole text) and the first body
# line used when a skill has no description at all.
SKILL_SUMMARY_MAX = 150

# The old router listed skills with their descriptions and cut the list at SKILL_LIST_MAX entries and
# SKILL_LIST_CHAR_BUDGET characters (`cat_theo_ngan_sach`, kept for the improvement trial catalog). The router now
# names every skill, and SKILL_LIST_CHAR_BUDGET is the budget of that names list: about 150 slugs.
SKILL_LIST_MAX = 40
SKILL_LIST_CHAR_BUDGET = 4000

# Cụm mở đầu sáo rỗng: mọi skill đều mở y hệt nhau nên nó đốt ngân sách ký tự mà không
# phân biệt được skill nào với skill nào. Cấm ở chỗ ghi.
_DESC_BOILERPLATE_RE = re.compile(
    r"^\s*(kích\s+hoạt\s+khi"
    r"|sử\s+dụng\s+skill\s+này\s+khi"
    r"|dùng\s+skill\s+này\s+khi"
    r"|skill\s+này\s+(dùng|được\s+dùng)"
    r"|use\s+this\s+skill\s+when"
    r"|activate\s+when)",
    re.I,
)


def validate_description(desc) -> Optional[str]:
    """None = hợp lệ. Chuỗi = lý do từ chối (tiếng Việt, hiện thẳng cho user).
    Hàm THUẦN (không I/O) nên vẫn đúng hợp đồng read-only của module."""
    d = (desc or "").strip()
    if not d:
        return None    # rỗng là hợp lệ: POST /skills có body-fallback lo
    import localefmt   # lười: module này giữ import mức module ở stdlib + fastyaml
    if len(d) > SKILL_DESC_MAX:
        return localefmt.chu(
            f"description dài {len(d)} ký tự, vượt trần {SKILL_DESC_MAX} (chuẩn Agent Skills). "
            f"Javis chỉ đọc {SKILL_DESC_MAX} ký tự đầu để tìm skill, phần dư bị bỏ qua. Rút gọn, "
            "đưa ví dụ chi tiết xuống mục '## Khi nào dùng' trong thân file.",
            f"description is {len(d)} characters, over the {SKILL_DESC_MAX} limit (the Agent Skills "
            f"standard). Javis reads only the first {SKILL_DESC_MAX} characters to find a skill, so the "
            "rest is ignored. Shorten it and move detailed examples into a '## When to use' section in the body.")
    if _DESC_BOILERPLATE_RE.match(d):
        return localefmt.chu(
            "description mở đầu bằng cụm sáo rỗng (vd 'Kích hoạt khi ...'). Mọi skill "
            "đều mở như vậy nên nó đốt ngân sách mà không phân biệt gì. Nêu thẳng "
            "năng lực, vd 'Tóm tắt biên bản họp thành danh sách việc cần làm.'",
            "description opens with filler (e.g. 'Activates when ...'). Every skill "
            "opens that way, so it burns the budget without telling skills apart. State the "
            "capability directly, e.g. 'Summarize meeting minutes into a list of action items.'")
    return None


def theo_ngon_ngu(meta: dict, khoa: str, lang: str = "") -> str:
    """Giá trị của `khoa` trong frontmatter, ưu tiên bản đúng ngôn ngữ.

    `description_en` khi đang trả lời tiếng Anh, ngược lại `description` gốc. Thiếu bản dịch
    thì RƠI VỀ bản gốc chứ không rơi về rỗng: mô tả tiếng Việt vẫn định tuyến được (model đọc
    được cả hai), còn mô tả rỗng thì skill BIẾN MẤT khỏi router - hỏng nặng hơn hẳn.

    Đây cũng là lý do bản dịch mô tả skill là bước TUỲ CHỌN khi thêm một ngôn ngữ mới: thiếu
    nó Javis vẫn chạy đúng, chỉ là danh sách skill hiện chữ Việt.
    """
    if not isinstance(meta, dict):
        return ""
    lang = str(lang or "").strip().lower()[:2]
    if lang:
        v = meta.get(f"{khoa}_{lang}")
        if isinstance(v, str) and v.strip():
            return v.strip()
    v = meta.get(khoa)
    return v.strip() if isinstance(v, str) else ""


def la_khoa_ngon_ngu(khoa) -> bool:
    """True nếu đây là khoá bản dịch (`description_en`, `name_th`...). Dùng ở chỗ GHI để giữ
    lại key mà form không gửi lên."""
    return bool(_KHOA_NGON_NGU_RE.match(str(khoa or "")))


def ban_dich(meta: dict, khoa: str = "description") -> dict:
    """{mã ngôn ngữ: giá trị} của mọi bản dịch có trong frontmatter. Dùng cho test canary và
    cho chỗ GHI (giữ lại key phụ thay vì xoá trắng)."""
    out = {}
    if not isinstance(meta, dict):
        return out
    for k, v in meta.items():
        m = _KHOA_NGON_NGU_RE.match(str(k))
        if m and m.group(1) == khoa and isinstance(v, str) and v.strip():
            out[m.group(2)] = v.strip()
    return out


def skills_base(root, canonical: bool = True) -> Path:
    """Thư mục skill trong brain. canonical=True → <root>/skills (nơi ghi chuẩn);
    canonical=False → <root>/.claude/skills (bản mirror cho Claude native + legacy)."""
    root = Path(root)
    return root / "skills" if canonical else root / ".claude" / "skills"


def mirror_base(root) -> Path:
    """Nơi đặt bản mirror để Claude Code nạp native ở ngữ cảnh cwd=brain."""
    return Path(root) / ".claude" / "skills"


def valid_slug(slug: str) -> bool:
    slug = str(slug or "").strip()
    return bool(slug) and ".." not in slug and bool(_SLUG_RE.match(slug))


# Slug của năng lực là MỘT FILE .md phẳng (trợ lý, quy trình). Khác thư mục skill (luôn ASCII), các file
# này từng được đặt tên có dấu: `_slugify("Bống Work")` giữ nguyên chữ Việt, và các trợ lý mẫu cũng
# vậy ("người-giải-thích.md"). `valid_slug` chỉ nhận A-Z0-9 nên mở Cài đặt của mọi trợ lý tên có dấu
# đều báo "Không tải được trợ lý này" (chủ repo báo 09/10). Ở đây nhận chữ cái mọi thứ tiếng (\w
# Unicode) nhưng vẫn đúng MỘT đoạn tên: không `/`, `\`, `:`, không `..`, nên không thoát khỏi thư mục.
_FILE_SLUG_RE = re.compile(r"^[^\W_][\w.-]{0,99}$")


def valid_file_slug(slug: str) -> bool:
    slug = unicodedata.normalize("NFC", str(slug or "").strip())
    return bool(slug) and ".." not in slug and bool(_FILE_SLUG_RE.match(slug))


def resolve_skill_file(root, slug: str) -> Optional[Path]:
    """Path SKILL.md của 1 skill ĐANG BẬT, tìm theo thứ tự canonical → .claude → .agents.
    None nếu slug không hợp lệ hoặc không tồn tại. slug đã validate (1 đoạn, không '..') nên
    join base/slug không thoát ra ngoài base."""
    if not valid_slug(slug):
        return None
    slug = str(slug).strip()
    root = Path(root)
    for base in _READ_BASES:
        f = root / base / slug / "SKILL.md"
        try:
            if (root / base / ".disabled" / slug / "SKILL.md").is_file():
                return None
            if f.is_file():
                return f
        except OSError:
            return None
    return None


def _main_root(root):
    """The main brain of `root` when `root` is a sub brain (sub_brain.py) and whoever is acting may read it, else None.
    D10: an account that may not open the main brain gets none of its skills (sub_brain.readable_parent)."""
    try:
        import sub_brain
        return sub_brain.readable_parent(root)
    except Exception:  # noqa: BLE001
        return None


def _switched_off(root, slug) -> bool:
    return any((Path(root) / base / ".disabled" / slug / "SKILL.md").is_file() for base in _READ_BASES)


def resolve_inherited(root, slug: str):
    """(brain folder, SKILL.md) of an enabled skill for a turn in `root`, or None. F1: a sub brain uses its own skill
    first, then the one of its main brain with that slug. A skill the sub brain switched off stays off, and every write
    still goes through `resolve_skill_file`, which only knows the brain itself."""
    own = resolve_skill_file(root, slug)
    if own is not None:
        return Path(root), own
    if not valid_slug(slug):
        return None
    slug = str(slug).strip()
    try:
        if _switched_off(root, slug):
            return None
    except OSError:
        return None
    main = _main_root(root)
    if main is None:
        return None
    theirs = resolve_skill_file(main, slug)
    return (Path(main), theirs) if theirs is not None else None


SKILL_ASSET_MAX_BYTES = 1024 * 1024


@dataclass(frozen=True)
class SkillAsset:
    """One stable ordinary read, not an improvement grant or a whole-task pin."""
    slug: str
    relative_path: str
    content: bytes
    content_hash: str
    frontmatter_hash: str
    # F1 (sub_brain.py): the brain the file was read from when it is not the one asked, i.e. a sub brain's skill that
    # comes from its main brain. "" means the brain asked. `relative_path` is relative to this folder then.
    root: str = ""

    @property
    def text(self) -> str:
        # Preserve ordinary read_text(errors='replace') and universal-newline behavior.
        return self.content.decode('utf-8', errors='replace').replace('\r\n', '\n').replace('\r', '\n')


def _skill_stamp(info) -> tuple:
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns)


def read_skill_asset(root, slug: str, max_bytes: int = SKILL_ASSET_MAX_BYTES) -> Optional[SkillAsset]:
    """Read enabled source once; refuse drift, external links and unbounded content."""
    if type(max_bytes) is not int or not 0 < max_bytes <= SKILL_ASSET_MAX_BYTES:
        return None
    try:
        root = Path(root).resolve(strict=True)
        found = resolve_inherited(root, slug)
        if found is None:
            return None
        base, selected = Path(found[0]).resolve(strict=True), found[1]
        path = selected.resolve(strict=True)
        relative = path.relative_to(base).as_posix()
        before = path.stat()
        if not stat.S_ISREG(before.st_mode) or before.st_size > max_bytes:
            return None
        with open_skill_source(base, path, max_bytes) as handle:
            opened = os.fstat(handle.fileno())
            raw = handle.read(max_bytes + 1)
            finished = os.fstat(handle.fileno())
        after = path.stat()
        if (len(raw) > max_bytes or len(raw) != before.st_size
                or _skill_stamp(before) != _skill_stamp(opened)
                or _skill_stamp(opened) != _skill_stamp(finished)
                or _skill_stamp(finished) != _skill_stamp(after)
                # Windows path-stat/fstat can expose different meanings of ctime.
                or before.st_ctime_ns != after.st_ctime_ns
                or opened.st_ctime_ns != finished.st_ctime_ns
                or selected.resolve(strict=True) != path
                or (resolve_inherited(root, slug) or (None, None))[1] != selected):
            return None
        return SkillAsset(str(slug).strip(), relative, raw, hashlib.sha256(raw).hexdigest(),
                          _frontmatter_header(raw[:16384])[1], "" if base == root else str(base))
    except (OSError, ValueError, RuntimeError):
        return None


def split_frontmatter(text: str):
    """(meta dict, body). Không có frontmatter → ({}, text). Tha lỗi YAML."""
    parts = fastyaml.split_frontmatter(text)
    if parts:
        try:
            meta = fastyaml.safe_load(parts[0]) or {}
        except Exception:
            meta = {}
        return (meta if isinstance(meta, dict) else {}), parts[1]
    return {}, (text or "")


def read_frontmatter_only(smd: Path, max_bytes: int = 16384) -> tuple[dict, str]:
    """Read only the bounded YAML header. Phase 8 discovery must never ingest body text."""
    try:
        with smd.open("rb") as fh:
            raw = fh.read(max(512, int(max_bytes)))
    except OSError:
        return {}, ""
    return _frontmatter_header(raw)


def _frontmatter_header(raw: bytes) -> tuple[dict, str]:
    if not raw.startswith(b"---"):
        return {}, ""
    end = raw.find(b"\n---", 3)
    if end < 0:
        return {}, ""
    header = raw[3:end].decode("utf-8", errors="replace")
    try:
        meta = fastyaml.safe_load(header) or {}
    except Exception:
        meta = {}
    return (meta if isinstance(meta, dict) else {}), hashlib.sha256(
        header.encode("utf-8", errors="replace")
    ).hexdigest()


def _meta_of(smd: Path, lang: str = "") -> dict:
    """Bóc {name, description, group} từ 1 file SKILL.md (description rỗng → lấy dòng đầu body).
    lang: chọn bản `description_<lang>` / `name_<lang>` nếu skill có, rơi về bản gốc nếu không."""
    try:
        text = smd.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {"name": smd.parent.name, "description": "", "group": "Chung"}
    meta, body = split_frontmatter(text)
    body = (body or "").strip()
    desc = theo_ngon_ngu(meta, "description", lang) or (
        body.split("\n")[0][:SKILL_SUMMARY_MAX] if body else "")
    return {"name": theo_ngon_ngu(meta, "name", lang) or smd.parent.name,
            "description": desc,
            "group": meta.get("group") or "Chung"}


def _iter_skill_dirs(base: Path):
    """Yield các thư mục skill (có SKILL.md) trong base, bỏ .disabled."""
    try:
        for d in sorted(base.iterdir()):
            if d.is_dir() and d.name != ".disabled" and (d / "SKILL.md").is_file():
                yield d
    except OSError:
        return


def _task_metadata(root, lang):
    """Frozen private task projection, or None only for an unbound caller."""
    from improvement_task_skill_scope import current, ScopeUnavailable
    from improvement_blobs import AssetUnavailable
    import sqlite3
    try:
        scope = current(root)
        if scope is None:
            return None
        return [{**row, 'enabled': True, 'source': str(Path(row['relative_path']).parent.parent),
                 'path': str(scope.root / row['relative_path'])} for row in scope.manifests(lang)]
    except (ScopeUnavailable, AssetUnavailable, OSError, sqlite3.Error):
        # An unavailable bound task must not restart mutable disk discovery.
        return []


def list_skills(root, lang: str = "") -> list:
    """Mọi skill trong brain (bật + tắt), de-dup theo slug (canonical thắng - kể cả trạng thái
    bật/tắt). Mỗi item: {slug, name, description, group, enabled, source, path}.
    lang: ngôn ngữ hiển thị/định tuyến (xem theo_ngon_ngu). Rỗng = bản gốc trong file."""
    task_metadata = _task_metadata(root, lang)
    if task_metadata is not None:
        return task_metadata
    root = Path(root)
    out, seen = [], set()

    def add(d: Path, source: str, enabled: bool):
        slug = d.name
        if slug in seen:
            return
        seen.add(slug)
        m = _meta_of(d / "SKILL.md", lang)
        out.append({"slug": slug, "name": m["name"], "description": m["description"],
                    "group": m["group"], "enabled": enabled, "source": source,
                    "path": str(d / "SKILL.md")})

    def scan_base(base_rel: str):
        base = root / base_rel
        for d in _iter_skill_dirs(base):        # BẬT
            try:
                if (base / ".disabled" / d.name / "SKILL.md").is_file():
                    continue
            except OSError:
                continue
            add(d, base_rel, True)
        dis = base / ".disabled"                # TẮT
        try:
            if dis.is_dir():
                for d in sorted(p for p in dis.iterdir()
                                if p.is_dir() and (p / "SKILL.md").is_file()):
                    add(d, base_rel, False)
        except OSError:
            pass

    scan_base("skills")           # canonical: quyết định trạng thái, thắng mọi fallback
    scan_base(".claude/skills")   # legacy / mirror
    scan_base(".agents")         # legacy: same on/off state as manifests and the body loader
    # F1 (sub_brain.py): a sub brain also lists the enabled skills of its main brain that it has no skill of its own for
    # (`seen` holds its own, switched off or not). Marked `inherited` with the main brain's folder, read only here.
    main = _main_root(root)
    if main is not None:
        for d in _iter_skill_dirs(Path(main) / "skills"):
            if d.name in seen or resolve_skill_file(main, d.name) is None:
                continue
            add(d, "main", True)
            out[-1]["inherited"] = True
            out[-1]["main_brain"] = Path(main).name
    return out


def xep_theo_uu_tien(metas: list, root=None) -> list:
    """Xếp skill theo mức đáng được router nhìn thấy: ghim > hay dùng > mới dùng > tên.

    Vì sao cần. Danh sách skill bị CẮT khi quá trần (xem SKILL_LIST_MAX), mà `list_skills` trả
    theo thứ tự thư mục, tức thứ tự bảng chữ cái. Cắt theo thứ tự đó là để một skill quan
    trọng biến mất khỏi router chỉ vì tên nó vần cuối - hỏng im lặng, và người dùng chỉ thấy
    "Javis tự dưng không biết làm việc X nữa".

    `skill_usage` đã đếm sẵn số lần dùng cho đúng việc này, chỉ là chưa ai đọc nó ở đây.

    KHÔNG BAO GIỜ RAISE: thiếu file đếm, JSON hỏng, brain lạ - tất cả đều lui về thứ tự cũ
    (theo slug). Một brain chưa dùng skill lần nào thì mọi use_count bằng 0 và thứ tự y hệt
    trước bản này, nên đây không phải một thay đổi hành vi cho người mới.
    """
    try:
        import skill_usage
        dem = skill_usage.read_usage(root) if root else {}
    except Exception:
        dem = {}
    if not isinstance(dem, dict):
        dem = {}

    def khoa(s):
        rec = dem.get(s.get("slug") or "")
        rec = rec if isinstance(rec, dict) else {}
        try:
            lan = int(rec.get("use_count") or 0)
        except (TypeError, ValueError):
            lan = 0
        try:
            gan = float(rec.get("last_used_at") or 0)
        except (TypeError, ValueError):
            gan = 0.0
        # Âm để sắp xếp giảm dần; slug đi cuối làm khoá phá hoà, giữ thứ tự ổn định giữa
        # hai lần chạy (một danh sách nhảy loạn mỗi lượt là ác mộng khi đi tìm lỗi).
        return (0 if rec.get("pinned") else 1, -lan, -gan, str(s.get("slug") or ""))

    try:
        return sorted(metas, key=khoa)
    except Exception:
        return list(metas)


def cat_theo_ngan_sach(metas: list, so_max: int = None, ngan_sach: int = None) -> tuple:
    """Cắt danh sách skill theo CẢ số mục lẫn số ký tự. Trả (phần giữ, số bị cắt).

    Ký tự đếm theo đúng thứ `_skill_router_block` sẽ in ra ("- slug (name): description"),
    không phải theo độ dài thô của dict - đếm sai thứ mình không gửi thì trần vô nghĩa.
    """
    so_max = SKILL_LIST_MAX if so_max is None else so_max
    ngan_sach = SKILL_LIST_CHAR_BUDGET if ngan_sach is None else ngan_sach
    giu, tot = [], 0
    for s in metas:
        if len(giu) >= so_max:
            break
        desc = (s.get("description") or "").replace("\n", " ")[:SKILL_DESC_MAX]
        dong = len(f"- {s.get('slug', '')} ({s.get('name', '')}): {desc}") + 1
        # Luôn giữ ÍT NHẤT một mục: ngân sách nhỏ tới đâu cũng không được trả về danh sách
        # rỗng rồi để Javis tự khai là mình không có skill nào - câu đó sai, và sai theo
        # hướng khiến nó đi tạo lại thứ đã có.
        if giu and tot + dong > ngan_sach:
            break
        giu.append(s)
        tot += dong
    return giu, len(metas) - len(giu)


def list_enabled_meta(root, lang: str = "") -> list:
    """Chỉ các skill đang BẬT (dùng để bơm router vào system prompt + mô tả tool javis_use_skill)."""
    task_metadata = _task_metadata(root, lang)
    if task_metadata is not None:
        return task_metadata
    return [s for s in list_skills(root, lang) if s.get("enabled")]


def list_skill_manifests(root, lang: str = "") -> list:
    """Enabled SkillSource manifests. Only frontmatter and relative path are exposed."""
    root = Path(root)
    out, seen = [], set()
    for base_rel in _READ_BASES:
        base = root / base_rel
        disabled = base / ".disabled"
        try:
            # A disabled canonical skill must also shadow an enabled legacy mirror.
            seen.update(d.name for d in disabled.iterdir()
                        if d.is_dir() and (d / "SKILL.md").is_file())
        except OSError:
            pass
        for directory in _iter_skill_dirs(base):
            slug = directory.name
            if slug in seen:
                continue
            seen.add(slug)
            path = directory / "SKILL.md"
            meta, fm_hash = read_frontmatter_only(path)
            try:
                relative = path.resolve().relative_to(root.resolve()).as_posix()
            except (OSError, ValueError):
                continue
            out.append({
                "slug": slug,
                "name": theo_ngon_ngu(meta, "name", lang) or slug,
                "description": theo_ngon_ngu(meta, "description", lang)[:SKILL_DESC_MAX],
                "group": str(meta.get("group") or "Chung"),
                "relative_path": relative,
                "frontmatter_hash": fm_hash,
            })
    return sorted(out, key=lambda x: x["slug"])


def skill_manifest_signature(root) -> tuple:
    """Cheap stat-only signature so Phase 8 does not parse every YAML header each turn. A sub brain's signature also
    covers the skills of its main brain it lists (F1), when whoever is acting may read them (D10, `_main_root`): a
    cache keyed by it never hands a listing made for the owner to an account, nor keeps a stale one."""
    root = Path(root)
    rows = _manifest_rows(root, "")
    main = _main_root(root)
    if main is not None:
        rows += _manifest_rows(Path(main), "main:")
    return tuple(sorted(rows))


def _manifest_rows(root: Path, tag: str) -> list:
    rows = []
    for base_rel in _READ_BASES:
        base = root / base_rel
        candidates = list(_iter_skill_dirs(base))
        try:
            disabled = base / ".disabled"
            candidates.extend(d for d in disabled.iterdir()
                              if d.is_dir() and (d / "SKILL.md").is_file())
        except OSError:
            pass
        for directory in candidates:
            path = directory / "SKILL.md"
            try:
                stat = path.stat()
                relative = path.resolve().relative_to(root.resolve()).as_posix()
                rows.append((tag + relative, stat.st_mtime_ns, stat.st_size))
            except (OSError, ValueError):
                continue
    return rows


def enabled_slugs(root) -> list:
    return [s["slug"] for s in list_enabled_meta(root)]
