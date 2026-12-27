"""A chat that keeps its engine thread follows its assistant's role and rules as they stand now (issue #2780).

Claude Code keeps the system prompt of a thread's first turn (see `context_compiler.dong_ho_ngan`) and Antigravity holds
its instructions in the thread's first message. A rule the owner changed in an Agent file, or taught in the inbox, so
never reached a chat already going on until Javis restarted. When the role a thread began with is no longer the current
one, the thread is not resumed: a new one opens with the new role and the stored chat, as when a thread got too long.

A Full-access bot on Codex gets the new rules in front of its message instead (`CodexCLI.refresh_instructions`, issue
#2468), and Grok Build sends its instructions with every message, so neither needs this.
"""
import hashlib
import json
import os
import sys
import threading
from pathlib import Path

import agent_assets

_FILE = "thread_rules.json"
_MAX = 2000
_lock = threading.Lock()


def role_of(meta, body) -> str:
    """What the owner writes in an Agent file about how it behaves, with its skills and documents. Not the rest of the
    frontmatter (model, tags...), nor the assistant's memory and lessons, which grow by themselves: a thread would hardly
    live. "" for a file that is gone or cannot be read, which leaves a thread as it is."""
    if not meta and not str(body or "").strip():
        return ""
    meta = meta or {}
    # Without `id`, which `agent_assets.doc` makes up on every read for a row the owner wrote by hand.
    docs = sorted([str(row.get(k) or "") for k in ("path", "url", "name", "label", "description", "pinned")]
                  for rows in agent_assets.doc(meta).values() for row in rows)
    return json.dumps([str(meta.get("name") or ""), str(meta.get("role") or ""), [str(s) for s in meta.get("skills") or []],
                       docs, str(body or "").strip()], ensure_ascii=False)


def moved(book, key: str, role: str) -> bool:
    """True when the thread `key` began with another role than `role`. The book holds `role` from here on, because the
    caller then opens a new thread. A key the book does not know (a thread from before this was kept) stays."""
    now = hashlib.sha256((role or "").strip().encode("utf-8")).hexdigest()[:16]
    before = book.get(key) or ""
    if before != now:
        book[key] = now
    return bool(before) and before != now


class FileBook:
    """The roles of the dashboard's chats, whose threads outlive a restart. The oldest entries go first."""

    def _path(self) -> Path:
        from config import STATE_DIR
        return Path(STATE_DIR) / _FILE

    def _rows(self) -> dict:
        try:
            data = json.loads(self._path().read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 - no file yet, or a damaged one: no thread is known
            return {}
        return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}

    def get(self, key: str) -> str:
        return self._rows().get(key) or ""

    def __setitem__(self, key: str, digest: str) -> None:
        with _lock:
            rows = self._rows()
            rows.pop(key, None)
            rows[key] = digest
            try:
                p = self._path()
                p.parent.mkdir(parents=True, exist_ok=True)
                tmp = p.with_suffix(".tmp")
                tmp.write_text(json.dumps(dict(list(rows.items())[-_MAX:])), encoding="utf-8")
                os.replace(tmp, p)
            except Exception as e:  # noqa: BLE001 - worst case a later edit is not noticed in this chat, as before
                print(f"[thread rules] {key}: {type(e).__name__}: {e}", file=sys.stderr)


CHATS = FileBook()
