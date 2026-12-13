"""Settle the parts of a self-update merge that need no judgement (2026-12-13).

An install that carries its own commits (a fork, a local feature) hit the same walls on release after release, and
the Update button stopped each time with "merge by hand":

- an untracked file on this machine has the path of a file the release adds (an old draft of the same feature);
- tests/python/route_table.json, a snapshot generated from main.py, conflicts whenever both sides add a route;
- a JSON dictionary (dashboard/i18n/*.json) conflicts when both sides append keys at the end;
- code where both sides only ADDED lines at the same spot (a new route next to a new route);
- a line where one side only bumped a cache-busting `?v=` number (index.html), since every release bumps them.

This module settles exactly those. A conflict where both sides changed the SAME existing lines still stops the
update as before: that needs a person. Python is compiled and JavaScript checked with `node --check` before a union
is kept, and the updater's health check rolls the whole update back when the new server does not come up.

Stdlib only, like updater.py: it runs while the new release's dependencies may not be installed yet.
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

ROUTE_TABLE = "tests/python/route_table.json"
UNION_SUFFIXES = (".py", ".js", ".mjs", ".css", ".html", ".md", ".txt")
_MISSING = object()


def _git(root, args, flags=0, timeout=120):
    """git with bytes in and out: run() in updater.py decodes with the console code page, which breaks UTF-8."""
    return subprocess.run(["git", *args], cwd=str(root), capture_output=True, creationflags=flags, timeout=timeout)


def untracked_blockers(text):
    """The paths git lists under "untracked working tree files would be overwritten by merge"."""
    out, grab = [], False
    for line in (text or "").splitlines():
        if "untracked working tree files would be" in line.lower():
            grab = True
            continue
        if grab:
            if line[:1] in ("\t", " ") and line.strip():
                out.append(line.strip())
            else:
                grab = False
    return out


def _inside(root, rel):
    if not rel or os.path.isabs(rel) or ".." in Path(rel).parts:
        return None
    path = (Path(root) / rel).resolve()
    try:
        path.relative_to(Path(root).resolve())
    except ValueError:
        return None
    return path


def move_aside(root, paths, backup_dir, flags=0):
    """Move untracked files out of the release's way, keeping their folders under backup_dir.

    Returns [(original, backup)] for what moved. A tracked file, a path outside the checkout or a folder is never
    touched: the caller then lets the merge fail as before."""
    moved = []
    for rel in paths:
        src = _inside(root, rel)
        if src is None or not src.is_file():
            return _undo(moved) or []
        if _git(root, ["ls-files", "--error-unmatch", "--", rel], flags).returncode == 0:
            return _undo(moved) or []   # tracked: not ours to move
        dst = Path(backup_dir) / rel
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
        except OSError:
            return _undo(moved) or []
        moved.append((src, dst))
    return moved


def _undo(moved):
    for src, dst in reversed(moved or []):
        try:
            src.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(dst), str(src))
        except OSError:
            pass
    return None


def put_back(moved):
    """The merge failed after all: return each moved file to where it was."""
    _undo(moved)


def merge_dicts(base, ours, theirs):
    """Three-way merge of flat JSON objects. The release's order wins; keys only this machine added go at the end.
    Returns None when both sides changed the same key differently."""
    if not all(isinstance(x, dict) for x in (base, ours, theirs)):
        return None
    out = dict(theirs)
    for k in list(ours) + [k for k in base if k not in ours]:
        b, o, t = base.get(k, _MISSING), ours.get(k, _MISSING), theirs.get(k, _MISSING)
        if o == b:
            continue            # untouched here: the release's value (or its removal) stands
        if t == b:
            if o is _MISSING:
                out.pop(k, None)
            else:
                out[k] = o
        elif o != t:
            return None
    return out


def _stage(root, rel, n, flags):
    r = _git(root, ["show", f":{n}:{rel}"], flags)
    return r.stdout if r.returncode == 0 else None


def _settle_json(root, rel, flags):
    stages = [_stage(root, rel, n, flags) for n in (1, 2, 3)]
    if stages[1] is None or stages[2] is None:
        return None
    try:
        base = json.loads(stages[0].decode("utf-8")) if stages[0] is not None else {}
        ours = json.loads(stages[1].decode("utf-8"))
        theirs = json.loads(stages[2].decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    merged = merge_dicts(base, ours, theirs)
    if merged is None:
        return None
    text = json.dumps(merged, ensure_ascii=False, indent=2)
    if stages[2].endswith(b"\n"):
        text += "\n"
    return text.encode("utf-8")


def union_insertions(text):
    """Resolve a diff3 conflict text where every hunk has an EMPTY base: both sides only added lines, so keep both,
    this machine's lines first. Returns None as soon as one hunk changed lines that already existed."""
    out, i, lines = [], 0, text.splitlines(keepends=True)
    while i < len(lines):
        if not lines[i].startswith("<<<<<<< "):
            out.append(lines[i])
            i += 1
            continue
        ours, base, theirs, part = [], [], [], "ours"
        i += 1
        while i < len(lines):
            line = lines[i]
            if part == "ours" and line.startswith("||||||| "):
                part = "base"
            elif part in ("ours", "base") and line.rstrip("\r\n") == "=======":
                part = "theirs"
            elif part == "theirs" and line.startswith(">>>>>>> "):
                break
            else:
                {"ours": ours, "base": base, "theirs": theirs}[part].append(line)
            i += 1
        else:
            return None          # a marker without its end: leave it to a person
        if base:
            bumped = version_only(ours, base, theirs)
            if bumped is None:
                return None      # both sides changed the same existing lines: a person decides
            out.extend(bumped)
            i += 1
            continue
        if not ours or not theirs:
            return None
        if _same_definitions(ours, theirs):
            return None          # both sides added the same function, class or route: one would replace the other
        if ours[-1] and not ours[-1].endswith("\n"):
            ours[-1] += "\n"
        out.extend(ours + theirs)
        i += 1
    return "".join(out)


_VERSION = re.compile(r"([?&]v=)(\d+)")
_VERSIONED = re.compile(r"([\w./-]+)([?&]v=)(\d+)")


def _shape(line):
    return _VERSION.sub(r"\1#", line.rstrip("\r\n"))


def version_only(ours, base, theirs):
    """A hunk where one side changed the base only in cache-busting numbers (`?v=12` in index.html): keep the other
    side's lines and give every `?v=` both sides touched a number above both, so browsers fetch the merged file
    afresh. Every release bumps those numbers and an install with its own UI commits bumps them too, which stopped
    the Update button on lines nobody had really changed. Returns None when neither side is a pure number bump."""
    if [_shape(x) for x in theirs] == [_shape(x) for x in base]:
        keep, other = ours, theirs
    elif [_shape(x) for x in ours] == [_shape(x) for x in base]:
        keep, other = theirs, ours
    else:
        return None
    # A bumped file the kept side no longer loads (the release swapped a.css for b.css) means the bump would be lost:
    # a person decides.
    if not {m.group(1) for x in other for m in _VERSIONED.finditer(x)} <= {m.group(1) for x in keep
                                                                         for m in _VERSIONED.finditer(x)}:
        return None
    # Keyed by the file the number belongs to, so a line that also gained a comma or moved still matches.
    numbers = {}
    for line in other + base:
        for m in _VERSIONED.finditer(line):
            numbers[m.group(1)] = max(numbers.get(m.group(1), 0), int(m.group(3)))
    out = []
    for line in keep:
        def bump(m):
            mine, seen = int(m.group(3)), numbers.get(m.group(1))
            return m.group(1) + m.group(2) + str(mine if seen is None or seen == mine else max(mine, seen) + 1)
        out.append(_VERSIONED.sub(bump, line))
    if out and not out[-1].endswith("\n"):
        out[-1] += "\n"
    return out


_DEFINITION = re.compile(r"^\s*(?:async\s+def|def|class|function|const|let|var)\s+([A-Za-z_$][\w$]*)")


def _same_definitions(ours, theirs):
    """Both inserted blocks define the same name, or carry the same decorator line (a route): keeping both would make
    one silently win, so a person decides."""
    def keys(lines):
        out = set()
        for line in lines:
            m = _DEFINITION.match(line)
            if m:
                out.add("name:" + m.group(1))
            elif line.lstrip().startswith("@"):
                out.add("deco:" + line.strip())
        return out
    return bool(keys(ours) & keys(theirs))


def _syntax_ok(rel, data, flags):
    if rel.endswith(".py"):
        try:
            compile(data.decode("utf-8"), rel, "exec")
            return True
        except (SyntaxError, ValueError, UnicodeDecodeError):
            return False
    if rel.endswith((".js", ".mjs")):
        node = shutil.which("node")
        if not node:
            return False         # nothing to check JavaScript with: do not guess
        with tempfile.NamedTemporaryFile(suffix=Path(rel).suffix, delete=False) as f:
            f.write(data)
        try:
            return subprocess.run([node, "--check", f.name], capture_output=True, creationflags=flags,
                                  timeout=60).returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False
        finally:
            os.unlink(f.name)
    return True


def _settle_text(root, rel, flags):
    stages = [_stage(root, rel, n, flags) for n in (1, 2, 3)]
    if any(s is None for s in stages):
        return None              # added on both sides or deleted on one: not a plain insertion
    with tempfile.TemporaryDirectory(prefix="javis-merge-") as tmp:
        names = []
        for label, data in zip(("ours", "base", "theirs"), (stages[1], stages[0], stages[2])):
            p = Path(tmp) / label
            p.write_bytes(data)
            names.append(str(p))
        r = subprocess.run(["git", "merge-file", "-p", "--diff3", "-L", "ours", "-L", "base", "-L", "theirs",
                            *names], capture_output=True, creationflags=flags, timeout=120)
    if r.returncode < 0:
        return None
    try:
        text = r.stdout.decode("utf-8")
    except UnicodeDecodeError:
        return None
    merged = union_insertions(text)
    if merged is None:
        return None
    data = merged.encode("utf-8")
    return data if _syntax_ok(rel, data, flags) else None


def _regenerate_route_table(root, python, flags, log):
    script = Path(root) / "tests" / "python" / "test_route_table.py"
    if not python or not script.is_file():
        return False
    try:
        r = subprocess.run([python, str(script), "--update"], cwd=str(root), capture_output=True,
                           creationflags=flags, timeout=300)
    except (OSError, subprocess.SubprocessError) as e:
        log(f"Route table not rebuilt ({type(e).__name__}); the release's copy is kept.")
        return False
    if r.returncode != 0:
        log("Route table not rebuilt; the release's copy is kept.")
        return False
    return True


def conflicted_files(root, flags=0):
    r = _git(root, ["diff", "--name-only", "--diff-filter=U", "-z"], flags)
    if r.returncode != 0:
        return None
    return [p for p in r.stdout.decode("utf-8", "replace").split("\0") if p]


def settle_conflicts(root, python=None, flags=0, log=print):
    """Resolve every conflict of the merge in progress, or none. Returns (settled, left): on success `left` is empty
    and the merge is committed; otherwise nothing was staged and the caller aborts the merge as before."""
    files = conflicted_files(root, flags)
    if not files:
        return [], files if files is not None else ["?"]
    resolved, left = {}, []
    for rel in files:
        if _inside(root, rel) is None:
            left.append(rel)
        elif rel == ROUTE_TABLE:
            data = _stage(root, rel, 3, flags)
            if data is None:
                left.append(rel)
            else:
                resolved[rel] = data
        elif rel.endswith(".json"):
            data = _settle_json(root, rel, flags)
            (left.append(rel) if data is None else resolved.__setitem__(rel, data))
        elif rel.endswith(UNION_SUFFIXES):
            data = _settle_text(root, rel, flags)
            (left.append(rel) if data is None else resolved.__setitem__(rel, data))
        else:
            left.append(rel)
    if left:
        return [], left
    for rel, data in resolved.items():
        (Path(root) / rel).write_bytes(data)
    if ROUTE_TABLE in resolved:
        _regenerate_route_table(root, python, flags, log)
    if _git(root, ["add", "--", *resolved], flags).returncode != 0:
        return [], list(resolved)
    if _git(root, ["commit", "--no-edit"], flags).returncode != 0:
        return [], list(resolved)
    return list(resolved), []
