"""Groups of assistants on the Partners page (2026-12-12).

A brain with dozens of assistants needs folders the owner names, renames and fills by dragging. Tags (server/agent_tags.py) are a different
thing: an assistant carries MANY tags and they filter the list; a group is ONE place an assistant sits in, and it only
arranges the Partners page. Groups never touch an assistant's file, its tags, its chats or its Auto state.

Per brain this store keeps:

    groups    [{id, name}, ...] in the order the owner put them (a group with nobody in it stays, so it can be filled)
    members   {assistant slug: group id}; a slug that is absent sits in no group

The group id is the key, never the name: a rename changes one string and nothing else. Stored in
<STATE_DIR>/agent_groups.json, small and rewritten atomically (same shape as agent_notify.py).
"""
from __future__ import annotations

import json
import os
import secrets
import tempfile
import threading
import time
import unicodedata
from pathlib import Path
from typing import Callable, Dict, Iterable, List

FILE = "agent_groups.json"
MAX_GROUPS = 100
MAX_NAME = 40


class GroupError(ValueError):
    """A refused change. `code` is one of: bad_name, name_taken, too_many, no_group, bad_order."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def clean_name(name) -> str:
    """The name as stored: NFC, inner whitespace folded to one space, no control characters. Raises bad_name when
    nothing readable is left or it is longer than MAX_NAME."""
    text = unicodedata.normalize("NFC", str(name or ""))
    text = "".join(" " if ch.isspace() else ch for ch in text if ch.isspace() or unicodedata.category(ch)[0] != "C")
    text = " ".join(text.split())
    if not text or len(text) > MAX_NAME:
        raise GroupError("bad_name")
    return text


def name_key(name) -> str:
    """Two names with the same key are the same group to a reader ("marketing" and "Marketing")."""
    return unicodedata.normalize("NFC", " ".join(str(name or "").split())).casefold()


def _new_id() -> str:
    return "g_" + secrets.token_hex(4)


class AgentGroups:
    def __init__(self, state_dir: Callable[[], Path], new_id: Callable[[], str] = _new_id):
        self._dir = state_dir
        self._new_id = new_id
        self._lock = threading.Lock()

    def _path(self) -> Path:
        return Path(self._dir()) / FILE

    def _load(self) -> Dict[str, dict]:
        """The whole store. A missing file is empty; a file that does not parse is set aside as
        agent_groups.json.broken-<time> first, so the next save cannot overwrite the groups it still holds."""
        path = self._path()
        try:
            raw = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return {}
        except OSError:
            return {}
        try:
            data = json.loads(raw)
            if isinstance(data, dict):
                return data
        except ValueError:
            pass
        try:
            os.replace(path, path.with_name(path.name + ".broken-" + time.strftime("%Y%m%d-%H%M%S")))
        except OSError:
            pass
        return {}

    def _save(self, data: Dict[str, dict]) -> None:
        path = self._path()
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".agent_groups-", dir=str(path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            os.replace(tmp, path)
        except Exception:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    @staticmethod
    def _record(data: Dict[str, dict], brain: str) -> dict:
        """This brain's record, repaired in place: a hand-edited or half-written file never breaks the page."""
        rec = data.get(brain)
        if not isinstance(rec, dict):
            rec = {}
        groups, seen = [], set()
        for g in rec.get("groups") if isinstance(rec.get("groups"), list) else []:
            if not isinstance(g, dict):
                continue
            gid, name = str(g.get("id") or ""), str(g.get("name") or "")
            if gid and name and gid not in seen:
                seen.add(gid)
                groups.append({"id": gid, "name": name})
        raw = rec.get("members") if isinstance(rec.get("members"), dict) else {}
        members = {str(slug): str(gid) for slug, gid in raw.items() if str(gid) in seen}
        rec = {"groups": groups, "members": members}
        data[brain] = rec
        return rec

    @staticmethod
    def _view(rec: dict) -> dict:
        return {"groups": [dict(g) for g in rec["groups"]], "members": dict(rec["members"])}

    def snapshot(self, brain: str) -> dict:
        """{"groups": [{id, name}], "members": {slug: group id}} for this brain. Never writes."""
        with self._lock:
            return self._view(self._record(self._load(), brain))

    def _change(self, brain: str, edit: Callable[[dict], object]) -> dict:
        """Run `edit` on this brain's record under the lock, save, and return the new snapshot plus what `edit` gave."""
        with self._lock:
            data = self._load()
            rec = self._record(data, brain)
            extra = edit(rec)
            self._save(data)
            out = self._view(rec)
        if isinstance(extra, dict):
            out.update(extra)
        return out

    @staticmethod
    def _find(rec: dict, gid: str) -> dict:
        for g in rec["groups"]:
            if g["id"] == gid:
                return g
        raise GroupError("no_group")

    @staticmethod
    def _free_name(rec: dict, name: str, but: str = "") -> None:
        key = name_key(name)
        if any(name_key(g["name"]) == key and g["id"] != but for g in rec["groups"]):
            raise GroupError("name_taken")

    def create(self, brain: str, name) -> dict:
        """A new, empty group at the end of the list. The result carries it as `group`."""
        name = clean_name(name)

        def edit(rec: dict) -> dict:
            if len(rec["groups"]) >= MAX_GROUPS:
                raise GroupError("too_many")
            self._free_name(rec, name)
            taken = {g["id"] for g in rec["groups"]}
            gid = self._new_id()
            while gid in taken:
                gid = self._new_id()
            group = {"id": gid, "name": name}
            rec["groups"].append(group)
            return {"group": dict(group)}
        return self._change(brain, edit)

    def rename(self, brain: str, gid: str, name) -> dict:
        name = clean_name(name)

        def edit(rec: dict) -> dict:
            group = self._find(rec, str(gid or ""))
            self._free_name(rec, name, but=group["id"])
            group["name"] = name
            return {"group": dict(group)}
        return self._change(brain, edit)

    def delete(self, brain: str, gid: str) -> dict:
        """Remove the group; its assistants go back to no group. `released` counts them."""
        def edit(rec: dict) -> dict:
            group = self._find(rec, str(gid or ""))
            rec["groups"].remove(group)
            inside = [slug for slug, g in rec["members"].items() if g == group["id"]]
            for slug in inside:
                del rec["members"][slug]
            return {"released": len(inside)}
        return self._change(brain, edit)

    def move(self, brain: str, slug: str, gid: str) -> dict:
        """Put one assistant in a group; an empty `gid` takes it out of its group."""
        slug, gid = str(slug or ""), str(gid or "")

        def edit(rec: dict) -> None:
            if not gid:
                rec["members"].pop(slug, None)
                return
            rec["members"][slug] = self._find(rec, gid)["id"]
        return self._change(brain, edit)

    def reorder(self, brain: str, ids: Iterable[str]) -> dict:
        """The owner's order. Groups missing from `ids` (made in another tab meanwhile) keep their place after it."""
        wanted: List[str] = []
        for gid in ids or []:
            gid = str(gid or "")
            if gid and gid not in wanted:
                wanted.append(gid)
        if not wanted:
            raise GroupError("bad_order")

        def edit(rec: dict) -> None:
            rank = {gid: i for i, gid in enumerate(wanted)}
            rec["groups"].sort(key=lambda g: rank.get(g["id"], len(wanted)))
        return self._change(brain, edit)

    def forget(self, brain: str, slug: str) -> None:
        """The assistant was deleted: a new one made later under the same file name starts in no group."""
        with self._lock:
            data = self._load()
            rec = self._record(data, brain)
            if rec["members"].pop(str(slug or ""), None) is not None:
                self._save(data)
