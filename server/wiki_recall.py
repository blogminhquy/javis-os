"""Wiki recall: the brain's wiki/ and sources/ searched instead of read whole (2026-12-03).

Before this module the query-wiki skill read `wiki/index.md` first, then whole pages. The index runs about 97
characters a page (measured, see learn.py `_read_index`), so some 20,000 characters for a 203-page wiki before a single
page is opened, and on an API engine everything read stays in the context of every later tool round. Memory
(memory_index.py) and an assistant's memory (agent_recall.py) were already searched; the wiki and the sources were not.

One tool, `javis_wiki`, three questions:

    op=map     a capped overview (1,500 characters by default): how many pages, the most linked pages, folders,
               orphans and broken links. Replaces reading wiki/index.md to find out what exists.
    op=search  the passages that match, best first, inside a character budget, plus the pages linked to the hits.
    op=read    one passage (`id`), one section of a page (`page` + `section`), or a page: whole when it fits the
               budget, else its outline so the model opens only the part it needs.

Ideas borrowed from Graphify (Apache-2.0, https://github.com/Graphify-Labs/graphify), not its code:
- the [[wikilinks]] are a graph: the pages linked to a hit are offered as related pages (one hop);
- a budget cut keeps the best hit whole, never cuts it, names what it left out and says what budget gets it all;
- a section is cut from the current file when it is read (to the next heading of the same or a higher level), so it
  is never stale and never depends on stored boundaries.

The index (`STATE_DIR/wiki_recall.db`) is derived data: Markdown stays the source of truth, and deleting the file only
costs a rebuild. Passages reuse agent_recall.RecallIndex (FTS5, incremental by file fingerprint); this module adds
the page and link tables. A file is re-read only when its modification time or size changed.
"""
from __future__ import annotations

import os
import re
import sqlite3
import threading
import unicodedata
from collections import Counter
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Optional

import agent_recall as ar
import graph_builder

ENV_SWITCH = "JAVIS_WIKI_RECALL"
LINKS_SCHEMA = "wiki-links-v1"
DB_NAME = "wiki_recall.db"

MAX_FILES = 5000           # notes indexed per brain, wiki first
SEARCH_MAX = 6000          # default answer size of op=search, in characters
READ_MAX = 8000            # default answer size of op=read
MAP_MAX = 1500             # default answer size of op=map
MAP_NAMES = 12             # names per line of the map at the default size
BUDGET_MIN = 1500
BUDGET_MAX = 24000
SEARCH_LIMIT = 8           # passages per search, at most
RELATED_MAX = 6            # linked pages offered after the hits
LINKS_SHOWN = 10           # names per "Links to" / "Linked from" line
CUT_NAMED = 6              # passages named in a budget-cut notice
OPENING_MAX = 600          # opening text shown with the outline of a long page

# A distilled wiki page answers before the raw source it came from.
KIND_WEIGHT = {"wiki": 1.0, "source": 0.85}

_WIKI_DIR_RE = re.compile(r"^(\d+\s*[-_.]\s*)?wiki$", re.IGNORECASE)
_SOURCES_DIR_RE = re.compile(r"^(\d+\s*[-_.]\s*)?sources$", re.IGNORECASE)
_FENCE_RE = re.compile(r"^\s{0,3}(`{3,}|~{3,})")
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")

NO_NOTES = ("This brain has no notes in wiki/ or sources/ yet, so there is nothing to search. Say so, or ingest a "
            "source first.")


def enabled() -> bool:
    return str(os.getenv(ENV_SWITCH, "1")).strip().lower() not in ("0", "false", "no", "off")


# ---------------------------------------------------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class PageFile:
    rel: str            # relative to the brain root, with "/" and ".md"
    path: Path
    kind: str           # wiki | source
    fingerprint: str    # mtime_ns:size


def page_name(rel: str) -> str:
    """"wiki/ai/Pareto.md" -> "wiki/ai/Pareto": how a page is named to the model."""
    rel = str(rel or "")
    return rel[:-3] if rel.lower().endswith(".md") else rel


def page_key(rel_or_name: str) -> str:
    """The last path segment in lower case: what a [[wikilink]] resolves by, as in graph_builder."""
    # NFC: a file name written on macOS can arrive decomposed while the link typed in the note is composed.
    return unicodedata.normalize("NFC", page_name(rel_or_name).replace("\\", "/").split("/")[-1].strip().lower())


def layer_dirs(root: Path) -> list:
    """(kind, folder) of the brain's wiki and sources folders ("wiki", "07 - Wiki", "Sources"...). Never creates one:
    a search must not change the brain."""
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return []
    out = []
    for kind, rx in (("wiki", _WIKI_DIR_RE), ("source", _SOURCES_DIR_RE)):
        for name in names:
            if rx.match(name.strip()) and (root / name).is_dir():
                out.append((kind, root / name))
                break
    return out


def scan(root: Path, max_files: int = MAX_FILES) -> tuple:
    """([PageFile], truncated). Markdown only; hidden folders and files skipped; in wiki/ the catalog files
    (index.md, log.md) and "_" files (_open-questions.md...) are navigation, not knowledge, and are skipped too.
    A file that resolves outside the brain is skipped."""
    files: list = []
    try:
        real_root = Path(root).resolve()
    except OSError:
        return files, False
    for kind, folder in layer_dirs(root):
        for dirpath, dirnames, filenames in os.walk(folder):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
            for name in sorted(filenames):
                if name.startswith(".") or not name.lower().endswith(".md"):
                    continue
                stem = name[:-3]
                if kind == "wiki" and (stem.startswith("_") or stem.lower() in ("index", "log")):
                    continue
                if len(files) >= max_files:
                    return files, True
                path = Path(dirpath) / name
                try:
                    # Same rule as javis_read_file: a note that resolves outside the brain (a symlink to
                    # ~/.ssh/id_rsa.md) is not the brain's, so it is never indexed or read.
                    if not path.resolve().is_relative_to(real_root):
                        continue
                    st = path.stat()
                    rel = path.relative_to(root).as_posix()
                    rel.encode("utf-8")   # a legacy-encoded name SQLite cannot store: skip that file only
                except (OSError, ValueError, RuntimeError):   # RuntimeError: a symlink loop (Python 3.12)
                    continue
                files.append(PageFile(rel, path, kind, f"{st.st_mtime_ns}:{st.st_size}"))
    return files, False


def brain_note_keys(root: Path, max_files: int = 50000) -> frozenset:
    """The link keys of every file in the brain, names only (no stat, no read), so a [[link]] from the wiki to a
    daily log or a memory fact, or an embed of an image or a PDF (`![[photo.jpg]]`, `[[report.pdf]]`), is not
    reported as broken. A note's key drops ".md"; any other file keeps its extension, as its link does."""
    keys = set()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        for name in filenames:
            if not name.startswith("."):
                keys.add(page_key(name))
                if len(keys) >= max_files:
                    return frozenset(keys)
    return frozenset(keys)


def blank_frontmatter(text: str) -> str:
    """The text with its YAML frontmatter replaced by empty lines, so passages keep their true line numbers."""
    lines = str(text or "").split("\n")
    if lines and lines[0].strip() == "---":
        for i in range(1, min(len(lines), 200)):
            if lines[i].strip() in ("---", "..."):
                return "\n".join([""] * (i + 1) + lines[i + 1:])
    return str(text or "")


def passages_of(f: PageFile, text: str) -> list:
    return [replace(p, kind=f.kind) for p in ar.document_passages(page_name(f.rel), blank_frontmatter(text))]


# ---------------------------------------------------------------------------------------------------------------------
# Sections, cut from the current file at read time
# ---------------------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Heading:
    line: int           # 0-based line index
    level: int
    title: str


def headings(lines: list) -> list:
    """Every ATX heading outside the frontmatter and outside code fences."""
    start = 0
    if lines and lines[0].strip() == "---":
        for i in range(1, min(len(lines), 200)):
            if lines[i].strip() in ("---", "..."):
                start = i + 1
                break
    out, fence = [], None
    for i in range(start, len(lines)):
        m = _FENCE_RE.match(lines[i])
        if m:
            mark = m.group(1)[0]
            if fence is None:
                fence = mark
            elif fence == mark:
                fence = None
            continue
        if fence is not None:
            continue
        h = _HEADING_RE.match(lines[i])
        if h:
            out.append(Heading(i, len(h.group(1)), h.group(2).strip()))
    return out


def section_range(lines: list, heads: list, index: int) -> tuple:
    """(start, end) line indexes of the section heads[index] opens: up to the next heading of the same or a higher
    level, so it holds its subsections. End is exclusive."""
    h = heads[index]
    for nxt in heads[index + 1:]:
        if nxt.level <= h.level:
            return h.line, nxt.line
    return h.line, len(lines)


def match_heading(heads: list, wanted: str) -> tuple:
    """(index, "") of the heading `wanted` names, or (None, reason). Exact (diacritics and case ignored) first, then
    one heading that contains the words."""
    want = ar.normalize(str(wanted or "").lstrip("#").strip())
    if not want:
        return None, "the section name is empty."
    exact = [i for i, h in enumerate(heads) if ar.normalize(h.title) == want]
    if exact:
        return exact[0], ""
    part = [i for i, h in enumerate(heads) if want in ar.normalize(h.title)]
    if len(part) == 1:
        return part[0], ""
    if part:
        return None, (f'section "{wanted}" matches {len(part)} headings: '
                      + "; ".join(heads[i].title for i in part[:8]) + ". Pass the full heading.")
    if not heads:
        return None, "this note has no headings. Read it without `section`."
    return None, f'no heading "{wanted}". Headings: ' + few([h.title for h in heads], 20, sep="; ")


def few(names: list, n: int = LINKS_SHOWN, sep: str = ", ") -> str:
    names = list(names)
    return sep.join(names[:n]) + (f" (+{len(names) - n} more)" if len(names) > n else "")


# ---------------------------------------------------------------------------------------------------------------------
# Budgeted rendering
# ---------------------------------------------------------------------------------------------------------------------

def render_budget(head: str, items: list, max_chars: int, tail: str = "", unit: str = "passages",
                  hint: str = "open one with op=read id=...") -> str:
    """`items`: (short label, text), best first. The first item is always shown whole, even over the budget: it is the
    best answer and a cut there would hide it. The rest go in, in order, while they fit with `tail`. What did not fit
    is counted and named, with the budget that would hold all of it, so a cut is never silent."""
    out, size = [head], len(head)
    reserve = len(tail) + 2 if tail else 0
    shown = 0
    for _label, text in items:
        need = len(text) + 2
        if shown and size + need + reserve > max_chars:
            break
        out.append(text)
        size += need
        shown += 1
    cut = items[shown:]
    if cut:
        full = len(head) + sum(len(t) + 2 for _, t in items) + reserve + 300
        names = "; ".join(label for label, _ in cut[:CUT_NAMED]) + ("; ..." if len(cut) > CUT_NAMED else "")
        more = (f"call again with max_chars={full} to get them all" if full <= BUDGET_MAX
                else f"all of them need about {full:,} characters, over the {BUDGET_MAX:,} limit, so narrow the request")
        out.append(f"[{len(cut)} more {unit} did not fit the {max_chars:,}-character budget: {names}. "
                   f"To see them, {hint}, or {more}.]")
    if tail:
        out.append(tail)
    return "\n\n".join(out)


def fit_lines(head: str, lines: list, first_line: int, max_chars: int, rel: str) -> str:
    """`head` and `lines` (the first is line `first_line`, 1-based) cut at a line boundary to `max_chars`, saying
    where it stopped and how to read on."""
    body, size, cut_inside = [], len(head) + 1, False
    for line in lines:
        if size + len(line) + 1 > max_chars:
            if not body:   # one line longer than the whole budget (a raw transcript): cut inside it
                body.append(line[:max(0, max_chars - size - 4)].rstrip() + " ...")
                cut_inside = True
            break
        body.append(line)
        size += len(line) + 1
    text = head + "\n" + "\n".join(body).rstrip()
    whole = len(body) - cut_inside   # lines shown in full
    if whole < len(lines):
        next_line = first_line + whole   # the first line not shown in full
        where = f"inside line {next_line}" if cut_inside else f"at line {next_line - 1}"
        text += (f"\n\n[Cut {where}: {len(lines) - whole} more lines. Open a smaller section, raise max_chars, or "
                 f"read on with javis_read_file path={rel} offset={next_line}.]")
    return text


# ---------------------------------------------------------------------------------------------------------------------
# The engine
# ---------------------------------------------------------------------------------------------------------------------

@dataclass
class State:
    root: Path
    scope_key: str
    files: list
    truncated: bool
    _names: Optional[dict] = field(default=None, repr=False)

    def by_rel(self) -> dict:
        return {f.rel: f for f in self.files}

    def names(self) -> dict:
        """rel -> the name a [[link]] would use ("Pareto"); the path without ".md" when two notes share that name, so
        every name shown can be passed back as op=read page=... as it is."""
        if self._names is None:
            keys = Counter(page_key(f.rel) for f in self.files)
            self._names = {f.rel: page_name(f.rel).rsplit("/", 1)[-1] if keys[page_key(f.rel)] == 1
                           else page_name(f.rel) for f in self.files}
        return self._names

    def name(self, rel: str) -> str:
        return self.names().get(rel) or page_name(rel)


@dataclass
class Graph:
    out: dict           # rel -> set of rel it links to
    inn: dict           # rel -> set of rel that link to it
    broken: Counter     # target key -> how many notes link to it, for links to no note

    def degree(self, rel: str) -> int:
        return len(self.out.get(rel, ())) + len(self.inn.get(rel, ()))


def scope_key_for(root: Path) -> str:
    return "wiki::" + str(Path(root).resolve())


class WikiRecall:
    def __init__(self, state_dir):
        self.index = ar.RecallIndex(Path(state_dir) / DB_NAME)
        self._lock = threading.RLock()
        self._tables = False

    def close(self):
        self.index.close()
        self._tables = False

    def _db(self) -> sqlite3.Connection:
        db = self.index._conn()
        if self._tables:
            return db
        with self.index._lock:
            row = db.execute("SELECT value FROM meta WHERE key='wiki_links_schema'").fetchone()
            if not row or row[0] != LINKS_SCHEMA:
                db.execute("DROP TABLE IF EXISTS pages")
                db.execute("DROP TABLE IF EXISTS page_links")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS pages(
                    scope TEXT NOT NULL, source TEXT NOT NULL, kind TEXT NOT NULL, page_key TEXT NOT NULL,
                    fingerprint TEXT NOT NULL, chars INTEGER NOT NULL, PRIMARY KEY(scope, source));
                CREATE TABLE IF NOT EXISTS page_links(
                    scope TEXT NOT NULL, source TEXT NOT NULL, target_key TEXT NOT NULL,
                    PRIMARY KEY(scope, source, target_key));
            """)
            db.execute("INSERT OR REPLACE INTO meta VALUES('wiki_links_schema', ?)", (LINKS_SCHEMA,))
            db.commit()
        self._tables = True
        return db

    # -- indexing ---------------------------------------------------------------------------------------------------

    def sync(self, root) -> State:
        """Bring the index of one brain in line with its files. Only notes whose fingerprint changed are read."""
        root = Path(root).resolve()
        files, truncated = scan(root)
        scope_key = scope_key_for(root)
        scope = ar.scope_token(scope_key)
        texts: dict = {}

        def text_of(f: PageFile) -> str:
            if f.rel not in texts:
                try:
                    texts[f.rel] = f.path.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    texts[f.rel] = ""
            return texts[f.rel]

        with self._lock:
            db = self._db()
            with self.index._lock:
                known = {r[0]: r[1] for r in
                         db.execute("SELECT source, fingerprint FROM pages WHERE scope=?", (scope,))}
            todo = [f for f in files if known.get(f.rel) != f.fingerprint]
            gone = set(known) - {f.rel for f in files}
            if todo or gone:
                with self.index._lock, db:
                    for rel in list(gone) + [f.rel for f in todo]:
                        db.execute("DELETE FROM pages WHERE scope=? AND source=?", (scope, rel))
                        db.execute("DELETE FROM page_links WHERE scope=? AND source=?", (scope, rel))
                    for f in todo:
                        text = text_of(f)
                        own = page_key(f.rel)
                        db.execute("INSERT INTO pages VALUES(?,?,?,?,?,?)",
                                   (scope, f.rel, f.kind, own, f.fingerprint, len(text)))
                        for target in set(graph_builder.doc_wikilink(text)):
                            target = page_key(target)
                            if target and target != own:
                                db.execute("INSERT OR IGNORE INTO page_links VALUES(?,?,?)",
                                           (scope, f.rel, target[:200]))
            # The passage index keeps its own fingerprints: it re-chunks exactly the notes that changed for it.
            self.index.sync(scope_key, [ar.Source(f.rel, f.fingerprint, lambda f=f: passages_of(f, text_of(f)))
                                        for f in files])
        return State(root, scope_key, files, truncated)

    def graph(self, state: State, elsewhere: frozenset = frozenset()) -> Graph:
        """The links among indexed notes. A link to no indexed note is broken unless its name is in `elsewhere` (the
        notes of the rest of the brain: a daily log, a memory fact)."""
        by_key: dict = {}
        for f in state.files:
            by_key.setdefault(page_key(f.rel), []).append(f.rel)
        present = {f.rel for f in state.files}
        out: dict = {}
        inn: dict = {}
        broken: Counter = Counter()
        db = self._db()
        with self.index._lock:
            rows = db.execute("SELECT source, target_key FROM page_links WHERE scope=?",
                              (ar.scope_token(state.scope_key),)).fetchall()
        for source, target_key in rows:
            if source not in present:
                continue
            targets = by_key.get(target_key)
            if not targets:
                if target_key not in elsewhere:
                    broken[target_key] += 1
                continue
            for target in targets:
                if target != source:
                    out.setdefault(source, set()).add(target)
                    inn.setdefault(target, set()).add(source)
        return Graph(out, inn, broken)

    # -- op=map -----------------------------------------------------------------------------------------------------

    def map_text(self, root, max_chars: int = MAP_MAX) -> str:
        state = self.sync(root)
        if not state.files:
            return NO_NOTES
        g = self.graph(state, brain_note_keys(state.root))
        n_wiki = sum(1 for f in state.files if f.kind == "wiki")
        n_links = sum(len(v) for v in g.out.values())
        head = (f"Knowledge map: {n_wiki} wiki pages, {len(state.files) - n_wiki} sources, {n_links} links between "
                "them. Find passages with op=search; open a page or one section with op=read.")
        if state.truncated:
            head += f" Only the first {MAX_FILES:,} notes are indexed."
        rows = []
        hubs = sorted((f.rel for f in state.files if g.degree(f.rel)), key=lambda r: (-g.degree(r), r))
        if hubs:
            rows.append(("Most linked", [f"{state.name(r)} ({g.degree(r)})" for r in hubs]))
        groups = Counter(_group(f.rel) for f in state.files)
        rows.append(("Folders", [f"{name} {n}" for name, n in sorted(groups.items(), key=lambda x: (-x[1], x[0]))]))
        orphans = sorted(f.rel for f in state.files if f.kind == "wiki" and not g.inn.get(f.rel))
        if orphans:
            rows.append((f"Orphans, {len(orphans)} wiki pages no other note links to (index.md not counted)",
                         [state.name(r) for r in orphans]))
        if g.broken:
            rows.append((f"Broken links, {sum(g.broken.values())} [[links]] to no note",
                         [f"[[{t}]]" + (f" x{n}" if n > 1 else "")
                          for t, n in sorted(g.broken.items(), key=lambda x: (-x[1], x[0]))]))
        room = max(200, (max_chars - len(head)) // max(1, len(rows)))
        # A map is for orientation: 12 names a line by default, more when a caller (lint-wiki) asks for a larger map.
        per_line = MAP_NAMES * max(1, max_chars // MAP_MAX)
        lines = [head]
        for label, names in rows:
            lines.append(_fill_line(label, names, room, per_line))
        return "\n".join(lines)

    # -- op=search --------------------------------------------------------------------------------------------------

    def search_text(self, root, query, max_chars: int = SEARCH_MAX, limit: int = SEARCH_LIMIT) -> str:
        query = str(query or "").strip()
        if not query:
            return "ERROR: op=search needs a query."
        state = self.sync(root)
        if not state.files:
            return NO_NOTES
        hits = self.index.search(state.scope_key, query, limit=limit, weights=KIND_WEIGHT)
        if not hits:
            near = self.names_like(state, query)
            return (f'Nothing in wiki/ or sources/ matches "{query[:120]}". Try other words, or op=map to see what is '
                    "there. If it is not there, say the wiki does not cover it yet."
                    + (" Notes with a similar name: " + ", ".join(near) + "." if near else ""))
        try:
            self.index.record(state.scope_key, [h.chunk_hash for h in hits])
        except sqlite3.Error:
            pass
        g = self.graph(state)
        hit_pages = list(dict.fromkeys(h.source for h in hits))
        score: Counter = Counter()
        for rel in hit_pages[:4]:
            for other in g.out.get(rel, set()) | g.inn.get(rel, set()):
                if other not in hit_pages:
                    score[other] += 1
        related = sorted(score, key=lambda r: (-score[r], -g.degree(r), r))[:RELATED_MAX]
        tail = ("Linked to these notes (open with op=read page=...): " + ", ".join(state.name(r) for r in related)
                if related else "")
        head = f'{len(hits)} passages from wiki/ and sources/ for "{query[:120]}", best first:'
        items = []
        for h in hits:
            body = h.body if len(h.body) <= ar.CHUNK_MAX else h.body[:ar.CHUNK_MAX].rstrip() + " ..."
            items.append((f"[{h.id}] {h.title}", f"[{h.id}] {h.title} (lines {h.line_start}-{h.line_end})\n{body}"))
        return render_budget(head, items, max_chars, tail)

    def names_like(self, state: State, text: str, n: int = 5) -> list:
        """Notes whose file name shares words with `text`, wiki first, for a miss."""
        t = ar.terms(text)
        if not t:
            return []
        scored = []
        for f in state.files:
            words = ar.normalize(page_key(f.rel)).split()
            hit = sum(1 for w in t if any(x == w or (len(w) >= 3 and x.startswith(w)) for x in words))
            if hit:
                scored.append((-hit, f.kind != "wiki", f.rel))
        return [state.name(rel) for _, _, rel in sorted(scored)[:n]]

    # -- op=read ----------------------------------------------------------------------------------------------------

    def resolve(self, state: State, ref: str) -> tuple:
        """(PageFile, note) for a page name, [[link]] or path, or (None, reason). A name two notes share is refused
        with both listed, unless exactly one of them is a wiki page: the distilled page wins and the note says so."""
        want = str(ref or "").strip().casefold()
        if not want:
            return None, "the page name is empty."
        want_md = want if want.endswith(".md") else want + ".md"
        for f in state.files:
            if f.rel.casefold() == want_md:
                return f, ""
        cands = [f for f in state.files if f.rel.casefold().endswith("/" + want_md)]
        if not cands:
            key = page_key(want)
            cands = [f for f in state.files if page_key(f.rel) == key]
        if len(cands) == 1:
            return cands[0], ""
        if cands:
            wiki = [f for f in cands if f.kind == "wiki"]
            if len(wiki) == 1:
                others = [page_name(f.rel) for f in cands if f is not wiki[0]]
                return wiki[0], "Other notes with this name: " + ", ".join(others[:6]) + "."
            return None, (f'"{ref}" matches {len(cands)} notes: ' + ", ".join(page_name(f.rel) for f in cands[:8])
                          + ". Pass the path of the one you mean.")
        near = self.names_like(state, ref)
        return None, (f'no note "{ref}" in wiki/ or sources/.'
                      + (" Similar names: " + ", ".join(near) + "." if near else " Find it with op=search."))

    def links_text(self, state: State, rel: str, g: Optional[Graph] = None) -> str:
        g = g or self.graph(state)
        parts = []
        out = sorted(state.name(r) for r in g.out.get(rel, ()))
        inn = sorted(state.name(r) for r in g.inn.get(rel, ()))
        if out:
            parts.append("Links to: " + few(out))
        if inn:
            parts.append("Linked from: " + few(inn))
        return ("\n\n" + "\n".join(parts)) if parts else ""

    def read_text(self, root, cid=None, page: str = "", section: str = "", max_chars: int = READ_MAX) -> str:
        state = self.sync(root)
        if not state.files:
            return NO_NOTES
        if cid is not None:
            return self._read_passage(state, cid, max_chars)
        ref, ref_section = parse_ref(page)
        if not ref:
            return "ERROR: op=read needs `id` (a passage from op=search) or `page` (a note name, [[link]] or path)."
        f, note = self.resolve(state, ref)
        if f is None:
            return "ERROR: " + note
        try:
            text = f.path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            return f"ERROR: {f.rel} could not be read ({type(exc).__name__})."
        name = page_name(f.rel)
        lines = text.split("\n")
        links = self.links_text(state, f.rel)
        note = ("\n\n" + note) if note else ""
        section = str(section or "").strip() or ref_section
        heads = headings(lines)
        if section:
            idx, why = match_heading(heads, section)
            if idx is None:
                return f"ERROR: {name}: {why}"
            a, b = section_range(lines, heads, idx)
            head = f"{name} › {heads[idx].title} (lines {a + 1}-{b} of {len(lines)}, {f.rel})"
            return fit_lines(head, lines[a:b], a + 1, max_chars, f.rel) + links + note
        if len(text) <= max_chars or not heads:
            head = f"{name} ({len(lines)} lines, {f.rel})"
            return fit_lines(head, lines, 1, max_chars, f.rel) + links + note
        return self._outline(f, lines, heads, max_chars) + links + note

    def _read_passage(self, state: State, cid, max_chars: int) -> str:
        try:
            cid = int(cid)
        except (TypeError, ValueError):
            return "ERROR: `id` must be the number of a passage from op=search."
        rows = self.index.get(state.scope_key, cid, around=1)
        if not rows:
            return (f"ERROR: no passage {cid} in wiki/ or sources/. Ids change when a note is edited: search again.")
        try:
            self.index.record(state.scope_key, [r["chunk_hash"] for r in rows if r["id"] == cid], used=True)
        except sqlite3.Error:
            pass
        main = next((r for r in rows if r["id"] == cid), rows[0])
        items = [(f"[{r['id']}] {r['title']}",
                  f"[{r['id']}] {r['title']} (lines {r['line_start']}-{r['line_end']}, {r['source']})\n{r['body']}")
                 for r in sorted(rows, key=lambda r: (r["id"] != cid, r["id"]))]
        head = f"Passage {cid} and the text around it:"
        text = render_budget(head, items, max_chars, unit="passages", hint="open one with op=read id=...")
        return text + self.links_text(state, main["source"])

    def _outline(self, f: PageFile, lines: list, heads: list, max_chars: int) -> str:
        total = sum(len(x) + 1 for x in lines)
        name = page_name(f.rel)
        head = (f"{name} ({total:,} characters, {len(lines)} lines, {f.rel}) is longer than max_chars={max_chars:,}, "
                "so here is its outline. Open one part with section=<heading>.")
        # The opening is the text before the first heading, or under the page's own H1 title when the page starts
        # with one, before its first sub-heading.
        opening = blank_frontmatter("\n".join(lines[:heads[0].line])).strip()
        if not opening and heads[0].level == 1 and len(heads) > 1:
            opening = "\n".join(lines[heads[0].line + 1:heads[1].line]).strip()
        if opening:
            if len(opening) > OPENING_MAX:
                opening = opening[:OPENING_MAX].rstrip() + " ..."
            head += "\n\nOpening:\n" + opening
        items = []
        for i, h in enumerate(heads):
            a, b = section_range(lines, heads, i)
            size = sum(len(x) + 1 for x in lines[a:b])
            row = f"{'  ' * (h.level - 1)}- {'#' * h.level} {h.title} (lines {a + 1}-{b}, {size:,} characters)"
            items.append((h.title, row))
        return render_budget(head + "\n\nSections:", items, max_chars, unit="headings",
                             hint="open the part above them with section=<heading>")


def _group(rel: str) -> str:
    """The folder a note sits in, two levels deep: "wiki/marketing", "wiki", "sources/books"."""
    parts = str(rel).split("/")
    return "/".join(parts[:2]) if len(parts) > 2 else parts[0]


def _fill_line(label: str, names: list, room: int, most: int = 0) -> str:
    """"Label: a, b, c (+N more)" within `room` characters and at most `most` names; the first name always shows."""
    line = label + ": "
    shown = 0
    for name in names:
        piece = (", " if shown else "") + name
        if shown and (len(line) + len(piece) + 14 > room or (most and shown >= most)):
            break
        line += piece
        shown += 1
    if shown < len(names):
        line += f" (+{len(names) - shown} more)"
    return line


def parse_ref(ref: str) -> tuple:
    """(page, section) from "Pareto", "[[Pareto#Áp dụng|alias]]", "wiki/Pareto.md"..."""
    r = str(ref or "").strip()
    if r.startswith("[[") and r.endswith("]]"):
        r = r[2:-2]
    r = r.split("|", 1)[0]
    section = ""
    if "#" in r:
        r, section = r.split("#", 1)
    r = r.strip().replace("\\", "/")
    while r.startswith("./"):
        r = r[2:]
    return r.strip("/ "), section.strip()


# ---------------------------------------------------------------------------------------------------------------------
# The `javis_wiki` hub tool
# ---------------------------------------------------------------------------------------------------------------------

TOOL = "javis_wiki"
DESCRIPTION = (
    "Search the brain's knowledge (the wiki/ and sources/ notes) instead of reading wiki/index.md and whole pages. "
    "op=map: a short overview (page counts, most linked pages, folders, orphans, broken links). op=search with "
    "`query`: matching passages, best first, each with an id, plus linked pages. op=read: `id` for one passage with "
    "the text around it, or `page` (name, [[link]] or path) with an optional `section` heading for only that part. "
    "Read-only. `max_chars` caps the answer. In a sub brain a search also covers its main brain; read or map the main "
    "brain with brain=main.")
SCHEMA = {"type": "object", "properties": {
    "op": {"type": "string", "enum": ["search", "read", "map"], "description": "search (default), read or map"},
    "query": {"type": "string", "description": "What to look for (op=search)"},
    "id": {"type": "integer", "description": "Passage id from op=search (op=read)"},
    "page": {"type": "string", "description": "Note name, [[link]] or path (op=read)"},
    "section": {"type": "string", "description": "A heading of that note: only that part is returned (op=read)"},
    "max_chars": {"type": "integer", "minimum": BUDGET_MIN, "maximum": BUDGET_MAX,
                  "description": "Answer size cap in characters"},
    "limit": {"type": "integer", "minimum": 1, "maximum": 20, "description": "Passages per search"},
    "brain": {"type": "string", "enum": ["this", "main"],
              "description": "main: the main brain of this sub brain, read only (default: this brain)"}}}

_ENGINES: dict = {}
_ENGINES_LOCK = threading.Lock()


def engine(state_dir) -> WikiRecall:
    key = str(Path(state_dir).resolve())
    with _ENGINES_LOCK:
        e = _ENGINES.get(key)
        if e is None:
            e = _ENGINES[key] = WikiRecall(state_dir)
        return e


def tool_available() -> bool:
    return enabled()


def _budget(value, default: int) -> int:
    if value in (None, ""):
        return default
    try:
        return max(BUDGET_MIN, min(BUDGET_MAX, int(value)))
    except (TypeError, ValueError):
        return default


def run_tool(vault_root: str, args: dict, state_dir) -> str:
    args = args if isinstance(args, dict) else {}
    root = str(vault_root or "").strip()
    if not root or not Path(root).is_dir():
        return "ERROR: this chat has no brain folder to search."
    op = str(args.get("op") or "search").strip().lower()
    e = engine(state_dir)
    # F1 (sub_brain.py): a sub brain reads its main brain's wiki too, never writes it (this tool only reads).
    try:
        import sub_brain
        main = sub_brain.readable_parent(root)   # D10: none for an account not given the main brain
    except Exception:  # noqa: BLE001
        main = None
    if str(args.get("brain") or "").strip().lower() == "main":
        if main is None:
            try:
                structural = sub_brain.parent_root(root)
            except Exception:  # noqa: BLE001
                structural = None
            if structural is not None:
                return "ERROR: this account may not read the main brain of this brain. Leave out brain=main."
            return "ERROR: this brain is not a sub brain, so it has no main brain. Leave out brain=main."
        root, main = str(main), None
    try:
        if op == "map":
            return e.map_text(root, _budget(args.get("max_chars"), MAP_MAX))
        if op == "read":
            cid = args.get("id")
            return e.read_text(root, cid if cid not in (None, "") else None, str(args.get("page") or ""),
                               str(args.get("section") or ""), _budget(args.get("max_chars"), READ_MAX))
        if op == "search":
            try:
                limit = max(1, min(int(args.get("limit") or SEARCH_LIMIT), 20))
            except (TypeError, ValueError):
                limit = SEARCH_LIMIT
            budget = _budget(args.get("max_chars"), SEARCH_MAX)
            if main is None:
                return e.search_text(root, args.get("query"), budget, limit)
            # One budget for both parts: the main brain gets what the sub brain's own passages leave, so the answer
            # stays within max_chars.
            own = e.search_text(root, args.get("query"), budget * 2 // 3, limit)
            head = "\n\n## From the main brain (read only; open a passage with op=read, brain=main)\n"
            left = budget - len(own) - len(head)
            if left < 200:
                return own
            try:
                theirs = e.search_text(str(main), args.get("query"), left, limit)
            except (sqlite3.Error, OSError, UnicodeError, RuntimeError):
                theirs = ""
            if not theirs.strip():
                return own
            return own + head + theirs
        return "ERROR: op must be search, read or map."
    except (sqlite3.Error, OSError, UnicodeError, RuntimeError) as exc:
        # Derived data: a broken index never blocks the answer, the files are still there.
        return (f"ERROR: the wiki index could not be used ({type(exc).__name__}). Read the notes with javis_read_file "
                "and javis_search_files instead.")


def build(vault_root, state_dir) -> tuple:
    """(tool spec, route entry). Not a core tool: it costs its description only where the tool search shows it, and
    the query-wiki skill names it when a question is about the wiki."""
    import asyncio

    async def _call(args):
        return await asyncio.to_thread(run_tool, str(vault_root or ""), args if isinstance(args, dict) else {},
                                       state_dir)

    spec = {"fn": TOOL, "server": "javis", "name": TOOL, "namespace": "javis", "description": DESCRIPTION,
            "schema": SCHEMA}
    entry = {"call": _call, "source_type": "builtin", "source_id": "javis", "effect": "read",
             "required_mode": "readonly", "health": "healthy"}
    return spec, entry
