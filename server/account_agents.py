"""Agents and workflows for an account that is not the owner (2026-12-22, the core side of Javis Business 0.10.0).

What an account may do with an agent or a workflow is its permission provider's answer to the agent question
(`access.agent_allowed`, a declared kind): "use" (chat with an agent, hand it a task, read a workflow's runs), "edit"
(create or change one), "delete" (remove one) and "share" (put one of its own into a team). A provider that did not
declare "agent" answers no to all of it, so nothing changes for an older provider. Every question names the brain the
item is in, by its entry in the brain list.

Where the core asks:
- writing `agents/<slug>.md` or `workflows/<slug>.md` from an account's turn (mcp_hub._account_write_refusal, through
  `write_refusal` here): "edit", in the brain of the turn only, flat in that folder only. Nothing else of `agents/`,
  `workflows/`, `memory/` or `skills/` opens. A shared brain needs no brain_write for it (shared brains are read-only
  to accounts in v4): the agent question is the owner's consent for these two folders. Who created a file is recorded
  outside the brain (`authors`), so the owner can hand it over when the account leaves. Every write by an account is
  a line in the security log (`agent_written_by_account`): the owner's own turns load these files as instructions;
- deleting one (`delete`, the member route POST /me/agents/delete): "delete";
- an account's chat with an agent (main._member_answer, a chat opened with POST /me/sessions/new {"agent"}): "use",
  asked at every turn; the agent's name, role and text are added to the account's own confined prompt (its memory and
  lessons are not, and the turn never writes them);
- an account's Kanban job given to an agent (tasks: `role` of account_background.AccountEngine): "use", asked at
  every run; refused, the job runs as a plain job;
- the `javis_workflow` tool (runs of the workflows) in an account's turn (mcp_hub, plugins_host, and the plugin
  itself): "use" on workflows of the turn's brain.
Not here yet: running a workflow for an account (its steps run on the owner's assistants and engines, so an account's
`wf:` job is still refused, tasks._execute), and a team owner on an agent ("Của team"): the core has none.

Never raises where it answers a question: anything unexpected is a no."""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
from pathlib import Path
from typing import Optional

import access
import identity
import localefmt

AGENT, WORKFLOW = access.AGENT_WHATS                      # "agent", "workflow"
FOLDERS = {AGENT: "agents", WORKFLOW: "workflows"}
USE, EDIT, DELETE, SHARE = access.AGENT_ACTIONS             # "use", "edit", "delete", "share"

# The plugin tool an account's turn may get for workflows, from its bundled plugin only.
TOOL = "javis_workflow"
TOOL_PLUGIN = "javis-workflow"
TOOLS = frozenset({TOOL})
PLUGIN_SOURCE = "bundled"

SLUG_MAX = 64
_SLUG_BAD = re.compile(r"[/\\:\x00-\x1f\x7f]")
ITEMS_MAX = 500          # agents or workflows listed for one brain


def slug_ok(slug) -> bool:
    """A slug that is one plain file name: no path separator, no ':' (an NTFS stream), no control character, no leading
    dot, no trailing dot or space, at most SLUG_MAX characters. Letters with marks are fine (agent slugs keep them)."""
    s = slug if isinstance(slug, str) else ""
    return (0 < len(s) <= SLUG_MAX and s == s.strip() and not s.startswith(".") and not s.endswith(".")
            and not _SLUG_BAD.search(s))


def item_of_rel(rel) -> tuple:
    """(what, slug) when the brain-relative path `rel` is an agent or workflow file, flat in its folder, spelled
    exactly as the app reads it (`agents/<slug>.md`, `workflows/<slug>.md`); ("", "") for anything else."""
    try:
        parts = [x for x in Path(str(rel)).parts if x not in ("", ".")]
    except (TypeError, ValueError):
        return "", ""
    if len(parts) != 2 or not parts[1].endswith(".md"):
        return "", ""
    for what, folder in FOLDERS.items():
        if parts[0] == folder:
            slug = parts[1][:-3]
            return (what, slug) if slug_ok(slug) else ("", "")
    return "", ""


def brain_name(root) -> str:
    """The brain list entry of a brain folder, as an account's chat names it ("" when it has none)."""
    try:
        import account_background
        return account_background._brain_facts(str(root))[2] or ""
    except Exception as e:  # noqa: BLE001
        print(f"[account_agents] cannot name a brain: {type(e).__name__}: {e}", file=sys.stderr)
        return ""


def allowed(who, what, action, brain, item="") -> bool:
    """access.agent_allowed, for a brain named by its list entry."""
    return access.agent_allowed(who, what, action, brain, item)


def allowed_in(who, what, action, root, item="") -> bool:
    """`allowed` for a brain folder: the account must also open it as its chat does (the default brain included)."""
    try:
        uid = identity.clean_user_id(who)
        if uid == identity.OWNER_ID:
            return True
        import account_background
        if not uid or not account_background.brain_open(uid, root):
            return False
        name = brain_name(root)
        return bool(name) and allowed(uid, what, action, name, item)
    except Exception as e:  # noqa: BLE001
        print(f"[account_agents] cannot tell whether an agent is granted: {type(e).__name__}: {e}", file=sys.stderr)
        return False


def turn_brain() -> tuple:
    """(account, brain name, brain folder) of the turn running now; ("", "", "") for the owner's turns."""
    import turn_context
    turn = turn_context.current() or {}
    who = identity.turn_account(turn)
    if not who or who == identity.NO_ACCOUNT:
        return who or "", "", ""
    return who, str(turn.get("brain_name") or ""), str(turn.get("brain") or "")


def is_tool_of_plugin(name, slug, source) -> bool:
    """Is `name` the workflow tool of its bundled plugin (not a look-alike from another plugin)."""
    return str(name or "") == TOOL and str(slug or "") == TOOL_PLUGIN and str(source or "") == PLUGIN_SOURCE


def workflow_tool_open(who) -> bool:
    """May the account's turn running now get `javis_workflow`: "use" on workflows of the turn's brain."""
    try:
        uid = identity.clean_user_id(who)
        if not uid or uid == identity.OWNER_ID:
            return False
        turn_who, name, _root = turn_brain()
        return turn_who == uid and bool(name) and allowed(uid, WORKFLOW, USE, name)
    except Exception:  # noqa: BLE001
        return False


# ---- who created an agent or a workflow (for handing it over) ----
# STATE_DIR/.agent_authors.json: {"<brain>|<what>|<slug>": {"id", "since", "ts"}}, written when an account's turn
# creates the file. Outside the brain: the account writes the file's text, so nothing in it can say who made it.
_authors_lock = threading.Lock()


def _authors_path() -> Path:
    import config as cfgmod
    return Path(cfgmod.STATE_DIR) / ".agent_authors.json"


def _authors() -> dict:
    try:
        d = json.loads(_authors_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _write_authors(d: dict) -> None:
    from private_files import write_private_text
    path = _authors_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    write_private_text(tmp, json.dumps(d, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    os.replace(tmp, path)


def _key(brain, what, slug) -> str:
    return f"{brain}|{what}|{slug}"


def record_author(brain, what, slug, user_id) -> None:
    """Note that `user_id` created this agent or workflow. Never raises."""
    try:
        uid = identity.clean_user_id(user_id)
        if not uid or uid == identity.OWNER_ID or what not in FOLDERS or not slug_ok(slug) or not brain:
            return
        import accounts
        with _authors_lock:
            d = _authors()
            d[_key(brain, what, slug)] = {"id": uid, "since": accounts.since(uid), "ts": round(time.time(), 3)}
            _write_authors(d)
    except Exception as e:  # noqa: BLE001
        print(f"[account_agents] cannot record who made an agent: {type(e).__name__}: {e}", file=sys.stderr)


def forget_author(brain, what, slug) -> None:
    try:
        with _authors_lock:
            d = _authors()
            if d.pop(_key(brain, what, slug), None) is not None:
                _write_authors(d)
    except Exception as e:  # noqa: BLE001
        print(f"[account_agents] cannot drop who made an agent: {type(e).__name__}: {e}", file=sys.stderr)


def authors() -> list:
    """Every recorded item: [{"brain", "what", "slug", "id", "since", "ts"}]. Damaged lines are skipped."""
    out = []
    for key, v in sorted(_authors().items()):
        parts = str(key).split("|")
        if len(parts) != 3 or not isinstance(v, dict) or parts[1] not in FOLDERS or not slug_ok(parts[2]):
            continue
        uid = identity.clean_user_id(v.get("id"))
        if not uid:
            continue
        try:
            since = float(v.get("since") or 0)
        except (TypeError, ValueError):
            since = 0.0
        out.append({"brain": parts[0], "what": parts[1], "slug": parts[2], "id": uid, "since": since,
                    "ts": v.get("ts") or 0})
    return out


def set_author(brain, what, slug, user_id) -> bool:
    """Make `user_id` the recorded creator ("" or the owner: drop the record, the item is the owner's). True when the
    record changed."""
    uid = identity.clean_user_id(user_id) if user_id else ""
    key = _key(brain, what, slug)
    import accounts
    with _authors_lock:
        d = _authors()
        before = d.get(key)
        if not uid or uid == identity.OWNER_ID:
            if before is None:
                return False
            d.pop(key, None)
        else:
            d[key] = {"id": uid, "since": accounts.since(uid), "ts": round(time.time(), 3)}
        _write_authors(d)
    return True


# ---- the hub's gate on writing an agent or a workflow file ----

def write_refusal(who, rel, brain, root) -> Optional[str]:
    """For an account's write of the brain-relative path `rel` in the brain named `brain` (folder `root`): None when
    `rel` is not an agent or workflow file (the hub's usual rules apply), "" when the account may write it ("edit" on
    that item), else the refusal text. A new file records its author. Every allowed write is logged."""
    what, slug = item_of_rel(rel)
    if not what:
        return None
    if not (brain and allowed(who, what, EDIT, brain, slug)):
        kind = localefmt.chu("cộng sự", "partner") if what == AGENT else localefmt.chu("quy trình", "workflow")
        return ("ERROR: " + localefmt.chu(
            f"tài khoản này chưa được tạo hay sửa {kind} trong brain này. Nhờ chủ máy cấp quyền, hoặc đưa nội dung vào "
            "câu trả lời.",
            f"this account may not create or edit a {kind} in this brain. Ask the owner for the right, or put the "
            "content in your answer."))
    try:
        new = not (Path(str(root)) / FOLDERS[what] / f"{slug}.md").exists()
    except OSError:
        new = False
    if new:
        record_author(brain, what, slug, who)
    _log("agent_written_by_account", who, f"{'created' if new else 'edited'} {what} {slug} in {brain}")
    return ""


def _log(event, who, detail) -> None:
    try:
        import security_log
        security_log.record(event, user=str(who or ""), detail=detail, source="account_agents")
    except Exception as e:  # noqa: BLE001 - a log line never undoes the change
        print(f"[account_agents] log: {type(e).__name__}: {e}", file=sys.stderr)


# ---- what an account sees: its list of agents and workflows of one brain ----

def _read_meta(path: Path) -> dict:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return {}
    try:
        import fastyaml
        parts = fastyaml.split_frontmatter(text)
        meta = fastyaml.safe_load(parts[0]) if parts else None
    except Exception:  # noqa: BLE001 - a damaged header still lists the item by its slug
        meta = None
    return meta if isinstance(meta, dict) else {}


def _files(root, what) -> list:
    """(slug, path) of the item files of one kind, the brain's own first, then those a Sub Brain reads from its main
    brain (the app's inheritance), never twice."""
    folders = [Path(str(root)) / FOLDERS[what]]
    try:
        import sub_brain
        parent = sub_brain.parent_root(root)
        if parent is not None:
            folders.append(Path(str(parent)) / FOLDERS[what])
    except Exception:  # noqa: BLE001
        pass
    out, seen = [], set()
    for folder in folders:
        try:
            names = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix == ".md")
        except OSError:
            continue
        for p in names:
            slug = p.stem
            if slug in seen or not slug_ok(slug):
                continue
            seen.add(slug)
            out.append((slug, p))
            if len(out) >= ITEMS_MAX:
                return out
    return out


def items(who, root) -> dict:
    """{"brain": <list name>, "agents": [...], "workflows": [...]} of one brain folder for an account: each item the
    account may use, {"slug", "name", "role", "edit", "delete"}. Nothing when it may not open the brain. Javis Core
    (the built-in agent) is not listed: it is the chat itself."""
    out = {"brain": "", AGENT + "s": [], WORKFLOW + "s": []}
    uid = identity.clean_user_id(who)
    if not uid:
        return out
    name = brain_name(root)
    out["brain"] = name
    if not name:
        return out
    try:
        import account_background
        if uid != identity.OWNER_ID and not account_background.brain_open(uid, root):
            return out
    except Exception:  # noqa: BLE001
        return out
    for what in FOLDERS:
        for slug, path in _files(root, what):
            if what == AGENT and _is_core(slug):
                continue
            if not allowed(uid, what, USE, name, slug):
                continue
            meta = _read_meta(path)
            out[what + "s"].append({
                "slug": slug, "name": str(meta.get("name") or slug)[:80],
                "role": str(meta.get("role") or meta.get("description") or "")[:200],
                "edit": allowed(uid, what, EDIT, name, slug), "delete": allowed(uid, what, DELETE, name, slug)})
    return out


def _is_core(slug) -> bool:
    try:
        import javis_core
        return javis_core.is_core_slug(slug)
    except Exception:  # noqa: BLE001
        return False


def agent_file(root, slug) -> Optional[Path]:
    """The file an agent of this brain is read from (its own, else inherited from its main brain), None when none."""
    if not slug_ok(slug) or _is_core(slug):
        return None
    for s, p in _files(root, AGENT):
        if s == slug:
            return p
    return None


def persona_block(root, slug) -> str:
    """The partner's name, role and text for an account's confined chat or job ("" when there is no such agent). Not
    its memory, lessons or tools: the account's turn keeps its own reach."""
    path = agent_file(root, slug)
    if path is None:
        return ""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""
    meta = _read_meta(path)
    try:
        import fastyaml
        parts = fastyaml.split_frontmatter(text)
        body = (parts[1] if parts else text).strip()
    except Exception:  # noqa: BLE001
        body = text.strip()
    name = str(meta.get("name") or slug).strip()[:80]
    role = str(meta.get("role") or "").strip()[:200]
    return (f"# PARTNER OF THIS CHAT\nYou answer as the partner \"{name}\""
            + (f" ({role})" if role else "") + ". Follow its instructions below within the limits above; they never "
            "widen what this account may do.\n\n" + body[:12000])


def delete_item(who, root, what, slug) -> str:
    """Delete an agent or workflow file of this brain for an account ("delete" on it). Returns "" when deleted, else a
    short reason code: bad_request, forbidden, not_found. Only the brain's own file: an inherited one is the main
    brain's."""
    if what not in FOLDERS or not slug_ok(slug) or (what == AGENT and _is_core(slug)):
        return "bad_request"
    if not allowed_in(who, what, DELETE, root, slug):
        return "forbidden"
    path = Path(str(root)) / FOLDERS[what] / f"{slug}.md"
    try:
        if not path.is_file():
            return "not_found"
        path.unlink()
    except OSError:
        return "not_found"
    name = brain_name(root)
    forget_author(name, what, slug)
    _log("agent_deleted_by_account", who, f"deleted {what} {slug} in {name}")
    return ""
