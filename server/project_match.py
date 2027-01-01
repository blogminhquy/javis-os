"""Which project a chat belongs to: suggest, assign on request, and assign by itself when sure (issue #2045).

A chat has `sessions.project_id`, but only the dashboard could set it, and a project carried nothing that tells which
chats are its. This module scores the chats of one brain that sit in no project against each project of that brain:

    a project's words   its name, its instructions, its notes (a "term" note is a keyword the owner or Javis chose),
                        the names of its files and links, and the titles and first messages of chats already in it;
    a chat's words      its title, its first message, and its first few messages.

Words are folded (no accents, lower case) and common words dropped (agent_judge.tokens). A word that belongs to several
projects counts for little, a word only one project has counts fully. The best project gets a tier:

    sure    clearly ahead (SURE_MIN points, twice the runner-up, two shared words at least, one of them from the
            project's name, a keyword or a title of one of its chats): may be assigned by itself. Words found only in
            instructions or notes ("customer", "delivery") are common to many chats, so alone they make a maybe;
    maybe   some evidence (MAYBE_MIN): suggested, never assigned by itself;
    none    nothing worth saying.

Boundaries: only chats of the same brain, only chats in no project unless the owner forces a move, never a new project.
Every assignment is logged with the project it replaced (`ASSIGN_LOG`), so it can be undone.
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import agent_judge
import chat_owner
import config as cfgmod

SURE_MIN = 6.0
SURE_RATIO = 2.0
SURE_WORDS = 2
STRONG = 2.0             # a project word this heavy (its name, a keyword, a title of one of its chats) is real evidence
MAYBE_MIN = 2.5
CHAT_MSGS = 6            # messages of a chat read for its words
CHAT_MSG_CHARS = 600
PROJECT_CHATS = 30       # chats already in a project that teach its words
SCAN_MAX = 200           # unassigned chats looked at by one suggestion
AUTO_MAX_MSGS = 24       # past this many messages a chat is left alone by the automatic pass
ASSIGN_LOG = "project_assign_log.jsonl"
SEEN_FILE = "project_match_seen.json"
SEEN_MAX = 2000

# Weights: where a word is found in the project, and where in the chat.
_P_NAME, _P_TERM, _P_FILE, _P_CHAT_TITLE, _P_TEXT = 3.0, 2.5, 1.5, 2.0, 1.0
_C_TITLE, _C_FIRST, _C_BODY = 3.0, 2.0, 1.0

_lock = threading.Lock()


def words(text: Any) -> set:
    return agent_judge.tokens(text)


def _add(terms: Dict[str, float], text: Any, weight: float) -> None:
    for w in words(text):
        if terms.get(w, 0.0) < weight:
            terms[w] = weight


def project_terms(store, project: dict) -> Dict[str, float]:
    """word -> weight for one project."""
    terms: Dict[str, float] = {}
    _add(terms, project.get("name"), _P_NAME)
    full = store.get_project_full(project["id"]) or {}
    _add(terms, full.get("instructions"), _P_TEXT)
    for n in full.get("notes") or []:
        _add(terms, n.get("text"), _P_TERM if n.get("kind") == "term" else _P_TEXT)
    for f in full.get("files") or []:
        _add(terms, f"{f.get('name') or ''} {Path(str(f.get('path') or '')).stem}", _P_FILE)
        _add(terms, f.get("description"), _P_TEXT)
    for link in full.get("links") or []:
        _add(terms, f"{link.get('label') or ''}", _P_FILE)
        _add(terms, link.get("description"), _P_TEXT)
    try:
        for s in store.list_sessions(limit=PROJECT_CHATS, project=project["id"]):
            _add(terms, s.get("title"), _P_CHAT_TITLE)
            _add(terms, s.get("preview"), _P_TEXT)
    except Exception:  # noqa: BLE001 - a project with no readable chats still has its own words
        pass
    return terms


def chat_fields(store, session: dict) -> List[tuple]:
    """[(words, weight)] of one chat: title, first message, first few messages."""
    out = [(words(session.get("title")), _C_TITLE)]
    try:
        msgs = store.get_messages(session["id"])[:CHAT_MSGS]
    except Exception:  # noqa: BLE001
        msgs = []
    user = [m for m in msgs if m.get("role") == "user"]
    if user:
        out.append((words(str(user[0].get("content") or "")[:CHAT_MSG_CHARS]), _C_FIRST))
    body = " ".join(str(m.get("content") or "")[:CHAT_MSG_CHARS] for m in msgs[1:])
    out.append((words(body), _C_BODY))
    return out


def _spread(profiles: Dict[str, Dict[str, float]]) -> Dict[str, int]:
    df: Dict[str, int] = {}
    for terms in profiles.values():
        for w in terms:
            df[w] = df.get(w, 0) + 1
    return df


def score_chat(fields: List[tuple], profiles: Dict[str, Dict[str, float]], df: Dict[str, int]) -> List[dict]:
    """[{pid, score, shared}] best first. A word found in k projects counts 1/k."""
    out = []
    for pid, terms in profiles.items():
        total, shared = 0.0, {}
        for ws, cw in fields:
            for w in ws & terms.keys():
                pts = cw * terms[w] / max(1, df.get(w, 1))
                total += pts
                shared[w] = shared.get(w, 0.0) + pts
        if total > 0:
            top = sorted(shared, key=lambda w: -shared[w])[:5]
            strong = sum(1 for w in shared if terms[w] >= STRONG and df.get(w, 1) == 1)
            out.append({"pid": pid, "score": round(total, 2), "shared": top, "n": len(shared), "strong": strong})
    out.sort(key=lambda r: -r["score"])
    return out


def tier(ranked: List[dict]) -> str:
    if not ranked:
        return "none"
    best = ranked[0]
    second = ranked[1]["score"] if len(ranked) > 1 else 0.0
    if (best["score"] >= SURE_MIN and best["n"] >= SURE_WORDS and best.get("strong", 0) >= 1
            and best["score"] >= SURE_RATIO * second):
        return "sure"
    return "maybe" if best["score"] >= MAYBE_MIN else "none"


def brain_projects(store, root: str, same_root: Callable[[Any, str], bool]) -> List[dict]:
    return [p for p in store.list_projects() if same_root(p.get("brain"), root)]


def judge(store, session: dict, projects: List[dict], profiles: Optional[Dict[str, Dict[str, float]]] = None) -> dict:
    """{tier, project, score, reason} for one chat against the given projects."""
    if profiles is None:
        profiles = {p["id"]: project_terms(store, p) for p in projects}
    ranked = score_chat(chat_fields(store, session), profiles, _spread(profiles))
    t = tier(ranked)
    if t == "none":
        return {"tier": "none"}
    best = ranked[0]
    p = next(x for x in projects if x["id"] == best["pid"])
    return {"tier": t, "project": p, "score": best["score"], "reason": ", ".join(best["shared"]),
            "runner_up": ranked[1]["score"] if len(ranked) > 1 else 0.0}


def suggest(store, root: str, same_root: Callable[[Any, str], bool], project_id: str = "", limit: int = 20,
            skip: Any = None) -> List[dict]:
    """Unassigned chats of this brain with a project that fits, best first. Read only."""
    projects = brain_projects(store, root, same_root)
    if not projects:
        return []
    profiles = {p["id"]: project_terms(store, p) for p in projects}
    skip = set(skip or ())
    out = []
    for s in store.list_sessions(limit=SCAN_MAX, project="none"):
        if s["id"] in skip or not same_root(s.get("brain"), root):
            continue
        j = judge(store, s, projects, profiles)
        if j["tier"] == "none" or (project_id and j["project"]["id"] != project_id):
            continue
        out.append({"session_id": s["id"], "title": s.get("title") or "", "project_id": j["project"]["id"],
                    "project": j["project"]["name"], "score": j["score"], "tier": j["tier"], "reason": j["reason"]})
    out.sort(key=lambda r: (r["tier"] != "sure", -r["score"]))
    return out[:max(1, min(int(limit or 20), 100))]


def _state(name: str) -> Path:
    return Path(cfgmod.STATE_DIR) / name


def _log(entry: dict) -> None:
    try:
        with _lock, _state(ASSIGN_LOG).open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass


def assign(store, root: str, same_root: Callable[[Any, str], bool], session_id: str, project: Optional[dict],
           force: bool = False, by: str = "owner", reason: str = "") -> dict:
    """Put a chat into `project` (None = out of any project). {ok, error?, before}. Only a chat of this brain; a chat
    already in another project moves only with `force` (the owner asked for it by name)."""
    s = store.get_session(session_id) if session_id else None
    if not s or chat_owner.account_of(store, session_id):      # another account's chat is not the owner's to file
        return {"ok": False, "error": "no such chat"}
    if not same_root(s.get("brain"), root):
        return {"ok": False, "error": "the chat belongs to another brain"}
    before = str(s.get("project_id") or "")
    target = str((project or {}).get("id") or "")
    if before == target:
        return {"ok": True, "before": before, "unchanged": True}
    if before and target and not force:
        return {"ok": False, "error": "already in another project", "before": before}
    if not store.set_project(session_id, target):
        return {"ok": False, "error": "could not save"}
    _log({"at": int(time.time()), "session_id": session_id, "from": before, "to": target, "by": by,
          "reason": reason[:200]})
    return {"ok": True, "before": before}


def auto_on(settings: Optional[dict] = None) -> bool:
    """The Settings switch (`chat.auto_project`), off unless the owner turned it on."""
    s = settings if settings is not None else cfgmod.read_settings()
    return (s.get("chat") or {}).get("auto_project", False) is True


def _seen() -> Dict[str, int]:
    try:
        d = json.loads(_state(SEEN_FILE).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _mark_seen(session_id: str) -> None:
    with _lock:
        d = _seen()
        d[session_id] = int(time.time())
        if len(d) > SEEN_MAX:
            d = dict(sorted(d.items(), key=lambda kv: kv[1])[-SEEN_MAX:])
        try:
            _state(SEEN_FILE).write_text(json.dumps(d), encoding="utf-8")
        except OSError:
            pass


def after_turn(store, root: str, same_root: Callable[[Any, str], bool], session_id: str,
               settings: Optional[dict] = None) -> List[dict]:
    """The automatic pass at the end of a chat turn: receipt items (change_receipt shape) or []. With the switch on, a
    chat in no project is assigned when the match is sure, or gets one suggestion when it is only likely; each chat is
    told once, and a long chat is left alone."""
    if not auto_on(settings):
        return []
    s = store.get_session(session_id)
    if not s or s.get("project_id") or int(s.get("msg_count") or 0) > AUTO_MAX_MSGS:
        return []
    if session_id in _seen():
        return []
    projects = brain_projects(store, root, same_root)
    if not projects:
        return []
    j = judge(store, s, projects)
    if j["tier"] == "none":
        return []
    p = j["project"]
    if j["tier"] == "sure":
        r = assign(store, root, same_root, session_id, p, by="auto", reason=j["reason"])
        if not r.get("ok"):
            return []
        _mark_seen(session_id)
        return [{"kind": "chat_project", "id": session_id, "pid": p["id"], "title": p["name"], "act": "moved"}]
    _mark_seen(session_id)
    return [{"kind": "chat_project", "id": session_id, "pid": p["id"], "title": p["name"], "act": "suggest"}]


def receipt_block(items: List[dict], brain_key: str) -> str:
    """The hidden JAVIS_DOI block for these items (dashboard/chat-doi.js draws it, with Undo or "Add to project")."""
    gon = [{"kind": "chat_project", "id": str(i["id"])[:120], "pid": str(i.get("pid") or "")[:64],
            "title": str(i.get("title") or "")[:120], "act": i["act"] if i.get("act") in ("moved", "suggest") else "suggest"}
           for i in items]
    data = {"brain": str(brain_key or ""), "items": gon}
    return "<!-- JAVIS_DOI: " + json.dumps(data, ensure_ascii=False).replace("-->", "- ->") + " -->"


def receipt_text(items: List[dict]) -> str:
    import localefmt
    i = items[0]
    if i.get("act") == "moved":
        return localefmt.chu(f"Đã xếp chat này vào dự án {i['title']}.", f"Added this chat to the project {i['title']}.")
    return localefmt.chu(f"Chat này có thể thuộc dự án {i['title']}.", f"This chat may belong to the project {i['title']}.")
