"""Agents and workflows for an account that is not the owner (2026-12-22, the core side of Javis Business 0.10.0).

What an account may do with an agent or a workflow is its permission provider's answer to the agent question
(`access.agent_allowed`, a declared kind): "use" (chat with an agent, hand it a task, read a workflow's runs), "edit"
(create or change one), "delete" (remove one) and "share" (put one of its own into a team). A provider that did not
declare "agent" answers no to all of it, so nothing changes for an older provider. Every question names the brain the
item is in, by its entry in the brain list.

On top of the provider's answer the core keeps three rules of its own (review of 2026-12-22):
- An account edits or deletes only items it made (its author record, kept outside the brain). Every other item of the
  brain, the owner's first of all, is read-only to it whatever the provider says. Javis Core's file is never an item.
  Its chat does not open the FILE of an item it did not make either (`read_gate`): what a partner is told to do and what
  a workflow's steps say are the owner's, "use" is talking to it. An item the owner deletes, or makes anew under the same
  name, is the owner's from then on (`owner_took`).
- What an account writes is a DRAFT kept outside the brain (`STATE_DIR/account-drafts`), never the brain's own file.
  No owner-side path reads drafts: the specifier roster, the owner's Kanban, reminders, loops, workflows, teams,
  pulse and every customer bot read only the brain's folders. The owner approves a draft on the Partners page
  ("Duyệt"): the draft whose hash the owner saw is copied into the brain and the approval is recorded outside the
  brain with that hash. A later edit by the account is a new draft; the approved file keeps running unchanged until
  the owner approves again. The account's own chat and jobs use its drafts.
- A Sub Brain's item that would shadow its main brain's item of the same slug is refused. An item a Sub Brain reads
  from its main brain is asked "use" on the main brain, the account's own Sub Brain included, and only through
  `sub_brain.readable_parent` (an account that may not open the main brain sees none of it).

Where the core asks:
- an account's turn writing `agents/<slug>.md` or `workflows/<slug>.md` (mcp_hub, through `write_refusal`, then
  `draft_for_write` and `wrote`): "edit", in the brain of the turn only, flat in that folder only. The author is
  recorded after the write succeeded, with a line in the security log;
- deleting one (`delete_item`, the member route POST /me/agents/delete): "delete", own items only. The file goes to a
  trash the owner can restore from the Partners page (`trash_list`, `restore`);
- an account's chat with an agent (main._member_answer, a chat on channel `member-agent:<slug>`), its Kanban job given
  to an agent (tasks._account_persona) and a bot's partner it picks (/me/channel-bots): "use", asked at every turn;
- the `javis_workflow` tool in an account's turn (mcp_hub, plugins_host, and the plugin itself): "use" on workflows of
  the turn's brain. Accounts do not run workflows: an account's `wf:` job is refused (tasks._execute).

Never raises where it answers a question: anything unexpected is a no."""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import sys
import threading
import time
import unicodedata
from pathlib import Path
from typing import Optional

import access
import identity
import localefmt

AGENT, WORKFLOW = access.AGENT_WHATS                      # "agent", "workflow"
FOLDERS = {AGENT: "agents", WORKFLOW: "workflows"}
# The folders an older brain keeps them in; the app reads them while the flat folder is missing (main._brain_sub).
LEGACY = {AGENT: Path("Javis") / "agents", WORKFLOW: Path("Javis") / "workflows"}
USE, EDIT, DELETE, SHARE = access.AGENT_ACTIONS             # "use", "edit", "delete", "share"

# The plugin tool an account's turn may get for workflows, from its bundled plugin only.
TOOL = "javis_workflow"
TOOL_PLUGIN = "javis-workflow"
TOOLS = frozenset({TOOL})
PLUGIN_SOURCE = "bundled"

SLUG_MAX = 64
_SLUG_BAD = re.compile(r"[/\\:|\x00-\x1f\x7f]")
# Characters a slug never holds: controls, format characters (zero-width and bidi marks among them), private use,
# surrogates, unassigned, line and paragraph separators. Two names that look the same must be the same name.
_SLUG_BAD_CATEGORIES = frozenset({"Cc", "Cf", "Co", "Cs", "Cn", "Zl", "Zp"})
ITEMS_MAX = 500          # agents or workflows listed for one brain
PERSONA_CHARS = 12000    # of a partner's text in an account's turn
TRASH_DAYS = 30
TRASH_MAX = 200          # entries kept per brain
APPROVALS_MAX = 2000
DRAFT_CHARS = 64000      # of a draft the owner can read whole; a longer one is not approved
# Characters nobody sees though Unicode counts some of them as letters, marks or symbols: fillers, blanks, the variation
# selectors. With the categories of `_unseen` they are every character a reader misses and a model still reads.
_BLANKS = frozenset("\u034f\u115f\u1160\u17b4\u17b5\u2800\u3164\uffa0\u180b\u180c\u180d\u180f")
_JOINERS, _STYLES = "\u200c\u200d", "\ufe0e\ufe0f"      # inside emoji and some scripts: zero-width joiners, text or picture


def slug_ok(slug) -> bool:
    """A slug that is one plain file name: no path separator, no ':' (an NTFS stream), no '|', no control, format
    (zero-width, bidi), private or unassigned character, no leading dot, no trailing dot or space, at most SLUG_MAX
    characters. Letters with marks are fine (agent slugs keep them)."""
    s = slug if isinstance(slug, str) else ""
    return (0 < len(s) <= SLUG_MAX and s == s.strip() and not s.startswith(".") and not s.endswith(".")
            and not _SLUG_BAD.search(s) and not any(unicodedata.category(ch) in _SLUG_BAD_CATEGORIES for ch in s))


def is_core(slug) -> bool:
    """Is `slug` Javis Core's file under any spelling a file system may take for it (case, width, Unicode form)."""
    try:
        import javis_core
        if javis_core.is_core_slug(slug):
            return True
        folded = unicodedata.normalize("NFKC", str(slug or "")).strip().casefold()
        return folded == unicodedata.normalize("NFKC", javis_core.SLUG).casefold()
    except Exception:  # noqa: BLE001 - in doubt, it is Javis Core: nothing of an account touches it
        return True


_is_core = is_core


def _nfc(slug) -> str:
    return unicodedata.normalize("NFC", str(slug or ""))


def item_of_rel(rel) -> tuple:
    """(what, slug) when the brain-relative path `rel` is an agent or workflow file, flat in its folder, spelled
    exactly as the app reads it (`agents/<slug>.md`, `workflows/<slug>.md`); ("", "") for anything else, and for
    Javis Core's own file under any spelling (it stays the owner's, under the hub's usual rules)."""
    try:
        parts = [x for x in Path(str(rel)).parts if x not in ("", ".")]
    except (TypeError, ValueError):
        return "", ""
    if len(parts) != 2 or not parts[1].endswith(".md"):
        return "", ""
    for what, folder in FOLDERS.items():
        if parts[0] == folder:
            slug = parts[1][:-3]
            if not slug_ok(slug) or (what == AGENT and is_core(slug)):
                return "", ""
            return what, slug
    return "", ""


def _unseen(ch) -> bool:
    return (ch in _BLANKS or "\ufe00" <= ch <= "\ufe0f" or "\U000e0000" <= ch <= "\U000e0fff"
            or unicodedata.category(ch) in ("Cc", "Cf", "Cn", "Co", "Cs", "Zl", "Zp") and ch not in "\n\t")


def seen_text(text, mark=None) -> str:
    """`text` with every character a reader cannot see (`_unseen`) dropped, or put through `mark`. What an emoji or a
    script needs stays: one style sign, then one joiner, right after a character that shows and is not plain ASCII (a
    keycap's digit counts), so nothing can be spelled out in them."""
    out, before = [], ""            # `before`: "x" after a character that shows, "s" after its style sign
    for ch in str(text).replace("\r\n", "\n"):
        if not _unseen(ch):
            out.append(ch)
            before = "x" if ord(ch) > 127 or ch in "0123456789#*" else ""
            continue
        kept = (ch in _STYLES and before == "x") or (ch in _JOINERS and before in ("x", "s"))
        before = "s" if kept and ch in _STYLES else ""
        if kept or mark is not None:
            out.append(ch if kept else mark(ch))
    return "".join(out)


def _item_place(rel) -> str:
    """`rel` (a brain-relative path) as it stands under `agents/` or `workflows/`, the legacy `Javis/` in front taken
    off, when it is inside one of these folders under any spelling a file system takes for them, or where a partner's
    own memory and lessons are kept (`memory/agents/<slug>/`, `Javis/learned/agents/`: what the owner taught it); ""
    otherwise. The folder itself is not inside: it may be listed."""
    parts = [x for x in Path(str(rel)).parts if x not in ("", ".")]
    low = [x.split(":")[0].rstrip(". ").casefold() for x in parts]      # "agents:$DATA" is that folder on NTFS
    if low[:2] in (["memory", "agents"], ["javis", "learned"]) and len(low) > 2:
        return "/".join(parts) if low[0] == "memory" or low[2] == "agents" and len(low) > 3 else ""
    if low[:1] == ["javis"]:
        parts, low = parts[1:], low[1:]
    return "/".join(parts) if len(parts) > 1 and low[0] in FOLDERS.values() else ""


def read_gate(who, root):
    """closed(rel, own=True) for the file tools of an account's turn in the brain folder `root`: is the path the file
    of an agent or a workflow this account did not make. `own=False`: a path of the main brain a Sub Brain reads, where
    nothing is the account's. The author store is read once, at the first path that needs it; one that cannot be read
    closes them all."""
    uid, mine = identity.clean_user_id(who), None

    def closed(rel, own=True) -> bool:
        nonlocal mine
        place = _item_place(rel)
        if not place:
            return False
        what, slug = item_of_rel(place)
        if not (own and what and uid):
            return True
        if mine is None:
            mine = made_by_account(root, uid)
        return (what, _nfc(slug)) not in mine

    return closed


def linked_dirs(root) -> list:
    """Where the item folders of a brain really are when they are links: a path that leads there by another way is as
    closed as the folder itself (`read_gate` goes by the names in the path)."""
    out = []
    for rel in (*FOLDERS.values(), *(str(x) for x in LEGACY.values())):
        d = Path(str(root)) / rel
        try:
            real = d.resolve()
            if d.is_dir() and real != Path(str(root)).resolve() / rel:
                out.append(real)
        except (OSError, RuntimeError):
            continue
    return out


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


class Asker:
    """The provider's answers for one request (a page, a list): the same question is asked once. Never raises."""

    def __init__(self, who):
        self.uid = identity.clean_user_id(who)
        self._ask: dict = {}
        self._open: dict = {}
        self._names: dict = {}

    def name(self, root) -> str:
        key = str(root)
        if key not in self._names:
            self._names[key] = brain_name(root)
        return self._names[key]

    def opens(self, root) -> bool:
        key = str(root)
        if key not in self._open:
            try:
                import account_background
                self._open[key] = bool(self.uid) and (self.uid == identity.OWNER_ID
                                                      or account_background.brain_open(self.uid, root))
            except Exception:  # noqa: BLE001
                self._open[key] = False
        return self._open[key]

    def may(self, what, action, brain, item="") -> bool:
        key = (what, action, brain, item)
        if key not in self._ask:
            self._ask[key] = bool(brain) and allowed(self.uid, what, action, brain, item)
        return self._ask[key]


def allowed_in(who, what, action, root, item="", asker: Optional[Asker] = None) -> bool:
    """`allowed` for a brain folder: the account must also open it as its chat does (the default brain included).
    An item a Sub Brain reads from its main brain (`inherited`) is asked "use" on the main brain, which the account
    must open too; any other action on it is no (it is the main brain's)."""
    try:
        uid = identity.clean_user_id(who)
        if uid == identity.OWNER_ID:
            return True
        a = asker if asker is not None and asker.uid == uid else Asker(uid)
        if not uid or not a.opens(root):
            return False
        if item:
            parent = inherited_from(root, what, item, uid)
            if parent is not None:
                return action == USE and a.opens(parent) and a.may(what, USE, a.name(parent), item)
        return a.may(what, action, a.name(root), item)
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


# ---- where the brain keeps its items ----

def item_dir(root, what) -> Path:
    """The folder the app reads this kind from (main._agents_dir / _workflows_dir): the flat folder, else the legacy
    `Javis/<folder>` while only that one exists. Never created here."""
    base = Path(str(root))
    flat = base / FOLDERS[what]
    if not flat.is_dir() and (base / LEGACY[what]).is_dir():
        return base / LEGACY[what]
    return flat


def live_file(root, what, slug) -> Optional[Path]:
    """The brain's own file of this item (under either Unicode form of its name), None when it has none."""
    if what not in FOLDERS or not slug_ok(slug):
        return None
    d = item_dir(root, what)
    for form in dict.fromkeys((slug, _nfc(slug), unicodedata.normalize("NFD", slug))):
        f = d / f"{form}.md"
        try:
            if f.is_file():
                return f
        except OSError:
            return None
    return None


def _parent(root, uid) -> Optional[Path]:
    """The main brain a Sub Brain reads from, for this reader: sub_brain.readable_parent (None for an account that may
    not open the main brain)."""
    try:
        import sub_brain
        if not uid or uid == identity.OWNER_ID:
            return sub_brain.parent_root(root)
        return sub_brain.readable_parent(root, uid)
    except Exception:  # noqa: BLE001
        return None


def inherited_from(root, what, slug, uid) -> Optional[Path]:
    """The main brain a Sub Brain takes this item from, when the Sub Brain has no file (nor a draft of `uid`) of its
    own and the reader may open the main brain; None otherwise."""
    if what not in FOLDERS or not slug_ok(slug) or live_file(root, what, slug) is not None:
        return None
    if uid and uid != identity.OWNER_ID and _own_draft(root, what, slug, uid) is not None:
        return None
    parent = _parent(root, uid)
    if parent is None or live_file(parent, what, slug) is None:
        return None
    return Path(str(parent))


# ---- who made an agent or a workflow (for editing, deleting and handing it over) ----
# STATE_DIR/.agent_authors.json: {"version": 2, "items": [{"brain", "what", "slug", "id", "since", "ts", "live"}]}. Outside
# the brain: the account writes the file's text, so nothing in it can say who made it. Keys are kept as fields, never
# joined into one string, so no slug or brain name can make one record read as another.
# "live": the brain's file of this item is the one an approval put there. A file in the brain under the name of a record
# that is not live was made by the owner (its chat, the file page, a Store pack, a copy into a Sub Brain), so the item is
# the owner's: `maker_of` is what decides, at every question.
AUTHORS_VERSION = 2
_authors_lock = threading.RLock()


class StoreDamaged(Exception):
    """A store of this module exists and cannot be read: what depends on it is refused, never guessed."""


def _authors_path() -> Path:
    import config as cfgmod
    return Path(cfgmod.STATE_DIR) / ".agent_authors.json"


def _clean_record(v) -> Optional[dict]:
    if not isinstance(v, dict):
        return None
    brain, what, slug = v.get("brain"), v.get("what"), v.get("slug")
    if not (isinstance(brain, str) and brain and what in FOLDERS and isinstance(slug, str) and slug_ok(slug)):
        return None
    raw = v.get("id")
    uid = identity.clean_user_id(raw) if isinstance(raw, str) else ""
    if not uid or uid == identity.OWNER_ID:
        return None
    try:
        since = float(v.get("since") or 0)
    except (TypeError, ValueError):
        since = 0.0
    try:
        ts = float(v.get("ts") or 0)
    except (TypeError, ValueError):
        ts = 0.0
    live = v.get("live") if isinstance(v.get("live"), bool) else None      # None: a record older than the field
    return {"brain": brain, "what": what, "slug": _nfc(slug), "id": uid, "since": since, "ts": ts,
            **({"live": live} if live is not None else {})}


def _load_records() -> list:
    """Every valid record. A missing store is empty; one that cannot be read raises StoreDamaged. A damaged record
    inside a readable store is skipped."""
    path = _authors_path()
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    except (OSError, UnicodeDecodeError) as e:
        raise StoreDamaged(f"the author store cannot be read: {type(e).__name__}") from None
    try:
        d = json.loads(raw)
    except ValueError:
        raise StoreDamaged("the author store is not JSON") from None
    if not isinstance(d, dict) or d.get("version") != AUTHORS_VERSION or not isinstance(d.get("items"), list):
        raise StoreDamaged("the author store has an unknown shape")
    return [r for r in (_clean_record(v) for v in d["items"]) if r is not None]


def _save_records(items: list) -> None:
    from private_files import write_private_text
    path = _authors_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{secrets.token_hex(4)}.tmp")
    write_private_text(tmp, json.dumps({"version": AUTHORS_VERSION, "items": items}, ensure_ascii=False,
                                       indent=1, sort_keys=True) + "\n")
    os.replace(tmp, path)


def _same(r, brain, what, slug) -> bool:
    return r["brain"] == brain and r["what"] == what and r["slug"] == _nfc(slug)


def _since(uid) -> float:
    import accounts
    try:
        return float(accounts.since(uid) or 0)
    except Exception:  # noqa: BLE001
        return -1.0


def author_of(brain, what, slug) -> str:
    """The account that made this item and still is that account (same `since`), "" for the owner's. Raises
    StoreDamaged when the store cannot be read."""
    with _authors_lock:
        for r in _load_records():
            if _same(r, brain, what, slug):
                return r["id"] if r["since"] == _since(r["id"]) else ""
    return ""


def _was_approved(r) -> bool:
    """Did an approval put the brain's file of this record there: its "live", for an older record the approvals list."""
    if "live" in r:
        return r["live"]
    try:
        d = json.loads(_approvals_path().read_text(encoding="utf-8"))
        return any(isinstance(x, dict) and x.get("brain") == r["brain"] and x.get("what") == r["what"]
                   and x.get("slug") == r["slug"] for x in d["items"])
    except (OSError, ValueError, TypeError, KeyError):
        return False


def _set_live(brain, what, slug, live) -> None:
    with _authors_lock:
        items = _load_records()
        for r in items:
            if _same(r, brain, what, slug):
                r["live"] = bool(live)
        _save_records(items)


def maker_of(root, brain, what, slug) -> str:
    """The account whose item this is NOW, "" for the owner's: `author_of`, held against the brain's own folder.
    - A file stands in the brain and no approval put it there: the owner made it, and the record and draft of the
      account go (`owner_took`).
    - The approved file is gone while its folder is there: the owner deleted it. The account keeps its draft, but a
      file that comes there next is the owner's.
    Raises StoreDamaged when the store cannot be read."""
    with _authors_lock:
        rec = next((r for r in _load_records() if _same(r, brain, what, slug)), None)
    if rec is None:
        return ""
    with items_lock:            # an approval or a delete under way ends first
        with _authors_lock:
            rec = next((r for r in _load_records() if _same(r, brain, what, slug)), None)
        if rec is None:
            return ""
        there, approved = live_file(root, what, slug) is not None, _was_approved(rec)
        if there and not approved:
            owner_took(root, what, slug)
            return ""
        if approved and not there and item_dir(root, what).is_dir():
            _set_live(brain, what, slug, False)
    return rec["id"] if rec["since"] == _since(rec["id"]) else ""


def made_by_account(root, uid) -> set:
    """{(what, slug)}: the items of this brain folder that are this account's (`maker_of`); a store that cannot be read
    gives none."""
    brain, out = brain_name(root), set()
    try:
        with _authors_lock:
            mine = [r for r in _load_records() if r["id"] == uid and r["brain"] == brain]
        for r in mine:
            if maker_of(root, brain, r["what"], r["slug"]) == uid:
                out.add((r["what"], r["slug"]))
    except StoreDamaged:
        return set()
    return out


def settle(root) -> None:
    """The owner deleted or renamed files of this brain: every record of it is held against the folder now
    (`maker_of`), before anything new can take a name that got free. Never raises."""
    try:
        brain = brain_name(root)
        with _authors_lock:
            mine = [r for r in _load_records() if r["brain"] == brain]
        for r in mine:
            maker_of(root, brain, r["what"], r["slug"])
    except Exception as e:  # noqa: BLE001 - the next question asks the same
        print(f"[account_agents] cannot look over a brain: {type(e).__name__}: {e}", file=sys.stderr)


def record_author(brain, what, slug, user_id, live=False) -> bool:
    """Note that `user_id` made this item (once: a record that exists is kept). `live`: the brain's file is its own
    approved one (the trash gives it back). True when written. Never raises."""
    try:
        uid = identity.clean_user_id(user_id)
        if not uid or uid == identity.OWNER_ID or what not in FOLDERS or not slug_ok(slug) or not brain:
            return False
        with _authors_lock:
            items = _load_records()
            if any(_same(r, brain, what, slug) for r in items):
                return False
            items.append({"brain": brain, "what": what, "slug": _nfc(slug), "id": uid, "since": _since(uid),
                          "ts": round(time.time(), 3), "live": bool(live)})
            _save_records(items)
        return True
    except Exception as e:  # noqa: BLE001
        print(f"[account_agents] cannot record who made an agent: {type(e).__name__}: {e}", file=sys.stderr)
        return False


def forget_author(brain, what, slug) -> None:
    try:
        with _authors_lock:
            items = _load_records()
            kept = [r for r in items if not _same(r, brain, what, slug)]
            if len(kept) != len(items):
                _save_records(kept)
    except Exception as e:  # noqa: BLE001
        print(f"[account_agents] cannot drop who made an agent: {type(e).__name__}: {e}", file=sys.stderr)


def authors() -> list:
    """Every recorded item: [{"brain", "what", "slug", "id", "since", "ts"}]. A store that cannot be read lists
    nothing (`authors_of` raises instead)."""
    try:
        with _authors_lock:
            return sorted(_load_records(), key=lambda r: (r["brain"], r["what"], r["slug"]))
    except StoreDamaged as e:
        print(f"[account_agents] {e}", file=sys.stderr)
        return []


def authors_of(user_id, what) -> list:
    """The items of one kind this account made, as this account (same `since`): [{"brain", "slug"}]. Raises
    StoreDamaged when the store cannot be read, so a caller never takes a damaged store for "nothing"."""
    uid = identity.clean_user_id(user_id)
    with _authors_lock:
        records = _load_records()
    since = _since(uid)
    return [{"brain": r["brain"], "slug": r["slug"]} for r in records
            if r["id"] == uid and r["what"] == what and r["since"] == since]


def set_author(brain, what, slug, user_id) -> bool:
    """Make `user_id` the recorded maker ("" or the owner: drop the record, the item is the owner's). Whether the brain's
    file is an approved one stays as it was; an item that had no record is handed over as it stands. True when the record
    changed. Raises StoreDamaged when the store cannot be read."""
    uid = identity.clean_user_id(user_id) if user_id else ""
    with _authors_lock:
        items = _load_records()
        kept = [r for r in items if not _same(r, brain, what, slug)]
        if not uid or uid == identity.OWNER_ID:
            if len(kept) == len(items):
                return False
        else:
            live = next((_was_approved(r) for r in items if _same(r, brain, what, slug)), True)
            kept.append({"brain": brain, "what": what, "slug": _nfc(slug), "id": uid, "since": _since(uid),
                         "ts": round(time.time(), 3), "live": live})
        _save_records(kept)
    return True


# ---- drafts: what an account wrote, outside the brain until the owner approves it ----

def _state() -> Path:
    import config as cfgmod
    return Path(cfgmod.STATE_DIR)


def _brain_key(brain) -> str:
    return hashlib.sha256(str(brain).encode("utf-8")).hexdigest()[:24]


def draft_path(brain, what, slug) -> Path:
    """Where the draft of this item lives: STATE_DIR/account-drafts/<brain hash>/<folder>/<slug>.md."""
    return _state() / "account-drafts" / _brain_key(brain) / FOLDERS[what] / f"{_nfc(slug)}.md"


def draft_file(brain, what, slug) -> Optional[Path]:
    if what not in FOLDERS or not slug_ok(slug) or not brain:
        return None
    p = draft_path(brain, what, slug)
    try:
        return p if p.is_file() else None
    except OSError:
        return None


def _own_draft(root, what, slug, uid) -> Optional[Path]:
    """The draft of this item when `uid` made it, else None (a damaged author store: None)."""
    name = brain_name(root)
    p = draft_file(name, what, slug)
    if p is None:
        return None
    try:
        return p if maker_of(root, name, what, slug) == uid else None
    except StoreDamaged:
        return None


# One lock for every change of an item's files (approve, delete, restore, the form's save, the owner's own delete), so
# none of them sees another half done.
items_lock = threading.RLock()


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{secrets.token_hex(4)}.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


# ---- the hub's gate on writing an agent or a workflow file ----

_pending_lock = threading.Lock()
_pending: dict = {}          # str(draft path) -> (account, brain, what, slug)


def _refusal(what, reason) -> str:
    kind = localefmt.chu("cộng sự", "partner") if what == AGENT else localefmt.chu("quy trình", "workflow")
    text = {
        "edit": (f"tài khoản này chưa được tạo hay sửa {kind} trong brain này. Nhờ chủ máy cấp quyền, hoặc đưa nội "
                 "dung vào câu trả lời.",
                 f"this account may not create or edit a {kind} in this brain. Ask the owner for the right, or put "
                 "the content in your answer."),
        "not_own": (f"{kind} này không do tài khoản này tạo nên chỉ đọc được. Tạo {kind} mới với tên khác, hoặc đưa "
                    "nội dung vào câu trả lời.",
                    f"this {kind} was not made by this account, so it is read-only to it. Make a new {kind} under "
                    "another name, or put the content in your answer."),
        "shadow": (f"brain chính đã có {kind} cùng tên. Đặt tên khác.",
                   f"the main brain already has a {kind} of this name. Pick another name."),
        "store": ("chưa đọc được sổ ghi ai tạo gì nên chưa ghi. Thử lại sau.",
                  "the record of who made what cannot be read, so nothing is written. Try again later."),
    }[reason]
    return "ERROR: " + localefmt.chu(*text)


def write_refusal(who, rel, brain, root) -> Optional[str]:
    """For an account's write of the brain-relative path `rel` in the brain named `brain` (folder `root`): None when
    `rel` is not an agent or workflow file (the hub's usual rules apply), "" when the account may write its draft,
    else the refusal text. Nothing is recorded here: the hub writes the draft (`draft_for_write`) and reports it
    written (`wrote`)."""
    what, slug = item_of_rel(rel)
    if not what:
        return None
    uid = identity.clean_user_id(who)
    if not (uid and brain and allowed(uid, what, EDIT, brain, slug)):
        return _refusal(what, "edit")
    try:
        maker = maker_of(root, brain, what, slug)
    except StoreDamaged:
        return _refusal(what, "store")
    if maker != uid:
        if maker or live_file(root, what, slug) is not None or draft_file(brain, what, slug) is not None:
            return _refusal(what, "not_own")
        try:
            import sub_brain
            parent = sub_brain.parent_root(root)
        except Exception:  # noqa: BLE001
            parent = None
        if parent is not None and live_file(parent, what, slug) is not None:
            return _refusal(what, "shadow")
    return ""


def draft_for_write(who, rel, brain, root) -> Optional[Path]:
    """The path an account's write of `rel` lands on: its draft of the item, a copy of the brain's approved file when
    it has no draft yet (so an edit starts from what runs). None when `rel` is not an item. Call after
    `write_refusal` said "", and report the write with `wrote` once it succeeded."""
    what, slug = item_of_rel(rel)
    if not what or not brain:
        return None
    p = draft_path(brain, what, slug)
    if not p.is_file():
        live = live_file(root, what, slug)
        if live is not None:
            _write_atomic(p, live.read_bytes())
    with _pending_lock:
        if len(_pending) > 1000:
            _pending.clear()
        _pending[str(p)] = (identity.clean_user_id(who), brain, what, _nfc(slug))
    return p


def wrote(path) -> None:
    """The hub wrote `path` for an account (a draft from `draft_for_write`): record its author the first time, and log
    the write. Never raises."""
    with _pending_lock:
        hit = _pending.pop(str(path), None)
    if not hit:
        return
    uid, brain, what, slug = hit
    new = record_author(brain, what, slug, uid)
    _log("agent_written_by_account", uid, f"{'created' if new else 'edited'} {what} {slug} in {brain} (draft)")


def read_path(who, rel, root) -> Optional[Path]:
    """For an account's read of an item file: its own draft when it has one (what its chat uses), else None (the
    hub reads the brain's file as usual)."""
    what, slug = item_of_rel(rel)
    uid = identity.clean_user_id(who)
    if not what or not uid or uid == identity.OWNER_ID:
        return None
    return _own_draft(root, what, slug, uid)


def _log(event, who, detail) -> None:
    try:
        import security_log
        security_log.record(event, user=str(who or ""), detail=detail, source="account_agents")
    except Exception as e:  # noqa: BLE001 - a log line never undoes the change
        print(f"[account_agents] log: {type(e).__name__}: {e}", file=sys.stderr)


# ---- what an account sees: its list of agents and workflows of one brain ----

META_PARTS = 20000        # values in a header; more is not a header anybody wrote


def _plain(value, left, depth=0):
    """A header's value as plain data a page can be sent: its texts without characters nobody sees, lists and maps
    copied. ValueError for one too deep or too large (YAML aliases can make a short header unfold without end)."""
    left[0] -= 1
    if depth > 12 or left[0] < 0:
        raise ValueError("header too large")
    if isinstance(value, str):
        left[0] -= len(value) // 100
        return seen_text(value)
    if isinstance(value, dict):
        return {(_plain(k, left, depth + 1) if isinstance(k, str) else k): _plain(v, left, depth + 1)
                for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v, left, depth + 1) for v in value]
    if isinstance(value, (int, float)) and not isinstance(value, bool) and not abs(value) <= 10 ** 15:
        return 0                # also what JSON has no word for: infinity, "not a number"
    return value


def read_header(text) -> Optional[tuple]:
    """(header, body) of an item's text, written by an account perhaps: the header as `_plain` data ({} when it has none
    or it cannot be read as one), None when it is one no page should be given (`_plain`)."""
    import fastyaml
    parts = fastyaml.split_frontmatter(text)
    if not parts:
        return {}, text
    try:
        meta = fastyaml.safe_load(parts[0])
    except Exception:  # noqa: BLE001 - a damaged header still lists the item by its slug
        meta = None
    try:
        return (_plain(meta, [META_PARTS]) if isinstance(meta, dict) else {}), parts[1]
    except (ValueError, RecursionError):
        return None


def _read_meta(path: Path) -> dict:
    try:
        return (read_header(path.read_text(encoding="utf-8")) or ({}, ""))[0]
    except (OSError, UnicodeDecodeError):
        return {}


def _md_in(folder: Path) -> list:
    try:
        return sorted(p for p in folder.iterdir() if p.is_file() and p.suffix == ".md")
    except OSError:
        return []


def _files(root, what, uid="", drafts=True) -> list:
    """[(slug, path, source)] of one kind for a reader: the brain's own files ("own"), then those a Sub Brain reads
    from its main brain ("inherited", only when the reader may open it: readable_parent for `uid`), never twice. With
    `uid` (an account) and `drafts`, its drafts come first ("draft"), standing in for the brain's file of the same
    item."""
    out, seen = [], set()

    def add(slug, path, source):
        key = _nfc(slug)
        if key in seen or not slug_ok(slug) or (what == AGENT and is_core(slug)):
            return
        seen.add(key)
        out.append((slug, path, source))

    if drafts and uid and uid != identity.OWNER_ID:
        name = brain_name(root)
        mine = {slug for kind, slug in made_by_account(root, uid) if kind == what} if name else set()
        if mine:
            for p in _md_in(draft_path(name, what, "x").parent):
                if _nfc(p.stem) in mine:
                    add(p.stem, p, "draft")
    for p in _md_in(item_dir(root, what)):
        add(p.stem, p, "own")
    parent = _parent(root, uid)
    if parent is not None:
        for p in _md_in(item_dir(parent, what)):
            add(p.stem, p, "inherited")
    return out[:ITEMS_MAX]


STEPS_MAX = 60           # steps of a workflow named in a list


def _look(what, meta, slug) -> dict:
    """What the Partners page draws of an item beside its name (2026-12-31), in the field names of the owner's lists
    (GET /agents, GET /workflows): the picture and tags of a partner, the status, group and step names of a workflow.
    Never what an item is told to do: a step gives its name and its partner, not its task."""
    if what == AGENT:
        import agent_avatar
        import agent_tags
        tags = agent_tags.tags_of(meta)
        return {"avatar": agent_avatar.for_agent(meta, slug), "tags": tags,
                "tag_keys": [agent_tags.tag_key(x) for x in tags], "group": tags[0] if tags else "Chung"}
    import workflow_graph
    steps = meta.get("steps") if isinstance(meta.get("steps"), list) else []
    return {"status": workflow_graph.workflow_status(meta), "group": str(meta.get("group") or "").strip()[:80] or "Chung",
            "steps": [{"name": str(x.get("name") or x.get("title") or "")[:120], "agent": str(x.get("agent") or "")[:80]}
                      for x in steps[:STEPS_MAX] if isinstance(x, dict)]}


def items(who, root, drafts=True, asker: Optional[Asker] = None) -> dict:
    """{"brain": <list name>, "agents": [...], "workflows": [...]} of one brain folder for an account: each item the
    account may use, {"slug", "name", "role", "edit", "delete", "mine", "pending", "inherited", "home"} ("home": the
    brain its file is in, by its list name) and how it looks (`_look`; a step names its partner only when the account may use that partner). "edit" and "delete" only on items
    it made. `drafts=False` leaves out what is only a draft (a bot's partner must be in the brain).
    Nothing when it may not open the brain. Javis Core (the built-in agent) is not listed: it is the chat itself."""
    out = {"brain": "", AGENT + "s": [], WORKFLOW + "s": []}
    uid = identity.clean_user_id(who)
    if not uid:
        return out
    a = asker if asker is not None and asker.uid == uid else Asker(uid)
    name = a.name(root)
    out["brain"] = name
    if not name or not a.opens(root):
        return out
    made = made_by_account(root, uid)
    parent = _parent(root, uid)
    parent_name = a.name(parent) if parent is not None else ""
    for what in FOLDERS:
        for slug, path, source in _files(root, what, uid, drafts):
            if source == "inherited":
                if not (a.opens(parent) and a.may(what, USE, parent_name, slug)):
                    continue
            elif not a.may(what, USE, name, slug):
                continue
            mine = source != "inherited" and (what, _nfc(slug)) in made
            pending = source == "draft" or (mine and draft_file(name, what, slug) is not None)
            meta = _read_meta(path)
            out[what + "s"].append({
                "slug": slug, "name": str(meta.get("name") or slug)[:80],
                "role": str(meta.get("role") or meta.get("description") or "")[:200],
                "edit": mine and a.may(what, EDIT, name, slug), "delete": mine and a.may(what, DELETE, name, slug),
                "mine": mine, "pending": bool(pending), "inherited": source == "inherited",
                "home": parent_name if source == "inherited" else name, **_look(what, meta, slug)})
    shown = {r["slug"] for r in out[AGENT + "s"]}
    for w in out[WORKFLOW + "s"]:
        for step in w["steps"]:
            if step["agent"] not in shown:
                step["agent"] = ""
    return out


def display_name(root, slug, who="") -> str:
    """The name of an agent of this brain as the list shows it (`items`); its slug when it has none."""
    path = agent_file(root, slug, who)
    return str((_read_meta(path) if path else {}).get("name") or slug)[:80]


def agent_file(root, slug, who="", drafts=True) -> Optional[Path]:
    """The file an agent of this brain is read from, None when none: with `who` (an account), its own draft first
    (unless `drafts` is False: a bot's partner must be in the brain); then the brain's own file; then the one a Sub
    Brain reads from its main brain (readable_parent for `who`)."""
    if not slug_ok(slug) or is_core(slug):
        return None
    uid = identity.clean_user_id(who) if who else ""
    if drafts and uid and uid != identity.OWNER_ID:
        mine = _own_draft(root, AGENT, slug, uid)
        if mine is not None:
            return mine
    own = live_file(root, AGENT, slug)
    if own is not None:
        return own
    parent = _parent(root, uid)
    return live_file(parent, AGENT, slug) if parent is not None else None


SKILLS_NAMED = 40        # skills and documents named to a partner's turn
DOCS_NAMED = 40


def _resources_note(root, slug, uid, meta) -> str:
    """The skills and documents picked for a partner, by NAME, so an account's chat with it works from the same shelf
    as the owner's (2026-12-31). Nothing is read here: the turn opens one with its own tools, which the hub checks as
    any other read of that account. Left out: a document outside the brain, in one of its private folders, or pinned
    in another brain (an item read from a main brain), every link, and the partner's memory and lessons."""
    out, docs = "", []
    skills = [" ".join(x.split()) for x in (meta.get("skills") if isinstance(meta.get("skills"), list) else [])
              if isinstance(x, str) and x.strip()]
    if skills:
        out += ("\n\nSkills picked for this partner (load one with javis_use_skill when the request fits it): "
                + ", ".join(x[:80] for x in skills[:SKILLS_NAMED]))
    try:
        import agent_assets
        import mcp_hub
        for f in agent_assets.doc(meta)["files"] if inherited_from(root, AGENT, slug, uid) is None else []:
            rel = str(f.get("path") or "").replace("\\", "/").strip()
            if (rel and len(rel) <= 400 and ":" not in rel and rel.isprintable()
                    and not Path(rel).is_absolute() and ".." not in Path(rel).parts
                    and not mcp_hub.account_private_rel(rel)):
                docs.append(rel)
    except Exception as e:  # noqa: BLE001 - a broken list names no document; the partner still answers
        print(f"[account_agents] documents of a partner: {type(e).__name__}: {e}", file=sys.stderr)
    if docs:
        out += ("\n\nDocuments of this partner in this brain (open one with a file-reading tool when needed, never "
                "guess what it says from its name):\n" + "\n".join("- " + x for x in docs[:DOCS_NAMED]))
    return out


def persona_block(root, slug, who="") -> str:
    """The partner's name, role and text for an account's confined chat or job ("" when there is no such agent), with
    the names of the skills and documents picked for it (`_resources_note`). Not its memory, lessons or tools: the
    account's turn keeps its own reach."""
    path = agent_file(root, slug, who)
    if path is None:
        return ""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""
    meta, body = read_header(text) or ({}, "")
    body = body.strip()
    name = str(meta.get("name") or slug).strip()[:80]
    role = str(meta.get("role") or "").strip()[:200]
    return (f"# PARTNER OF THIS CHAT\nYou answer as the partner \"{name}\""
            + (f" ({role})" if role else "") + ". Follow its instructions below within the limits above; they never "
            "widen what this account may do.\n\n" + body[:PERSONA_CHARS]
            + _resources_note(root, slug, identity.clean_user_id(who) if who else "", meta))


# ---- deleting, and the owner's trash ----

def _trash_root() -> Path:
    return _state() / "account-trash"


def _to_trash(src: Path, brain, what, slug, kind, uid) -> str:
    tid = f"{int(time.time())}-{secrets.token_hex(6)}"
    d = _trash_root() / tid
    d.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, d / "item.md")
    meta = {"brain": brain, "what": what, "slug": _nfc(slug), "kind": kind, "id": uid, "since": _since(uid),
            "at": round(time.time(), 3)}
    _write_atomic(d / "meta.json", json.dumps(meta, ensure_ascii=False).encode("utf-8"))
    src.unlink()
    return tid


def delete_item(who, root, what, slug) -> str:
    """Delete an agent or workflow an account made in this brain ("delete" on it): its draft and the brain's approved
    file, each kept in the owner's trash (`trash_list`, `restore`). Returns "" when deleted, else a short reason code:
    bad_request, forbidden, not_found. Never an item of the main brain, nor one the account did not make."""
    with items_lock:
        return _delete_item(who, root, what, slug)


def _delete_item(who, root, what, slug) -> str:
    if what not in FOLDERS or not slug_ok(slug) or (what == AGENT and is_core(slug)):
        return "bad_request"
    uid = identity.clean_user_id(who)
    if not uid or not allowed_in(uid, what, DELETE, root, slug):
        return "forbidden"
    name = brain_name(root)
    try:
        if maker_of(root, name, what, slug) != uid:
            return "forbidden"
    except StoreDamaged:
        return "forbidden"
    found = [(p, kind) for p, kind in ((draft_file(name, what, slug), "draft"), (live_file(root, what, slug), "live"))
             if p is not None]
    if not found:
        return "not_found"
    try:
        for p, kind in found:
            _to_trash(p, name, what, slug, kind, uid)
    except OSError as e:
        print(f"[account_agents] cannot move to the trash: {type(e).__name__}: {e}", file=sys.stderr)
        return "not_found"
    forget_author(name, what, slug)
    _log("agent_deleted_by_account", uid, f"deleted {what} {slug} in {name} (kept in the trash)")
    return ""


def _trash_entries(brain) -> list:
    out = []
    try:
        dirs = sorted((d for d in _trash_root().iterdir() if d.is_dir()), reverse=True)
    except OSError:
        return out
    cutoff = time.time() - TRASH_DAYS * 86400
    for d in dirs:
        try:
            meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
            at = float(meta.get("at") or 0)
        except (OSError, ValueError, TypeError, AttributeError):
            continue
        if at < cutoff:
            shutil.rmtree(d, ignore_errors=True)
            continue
        if not isinstance(meta, dict) or meta.get("brain") != brain or meta.get("what") not in FOLDERS \
                or not slug_ok(meta.get("slug")) or not (d / "item.md").is_file():
            continue
        out.append((d, meta))
    for d, _meta in out[TRASH_MAX:]:
        shutil.rmtree(d, ignore_errors=True)
    return out[:TRASH_MAX]


def _account_label(uid) -> str:
    try:
        import accounts
        a = accounts.get(uid) or {}
        return str(a.get("name") or uid)[:80]
    except Exception:  # noqa: BLE001
        return str(uid or "")


def trash_list(brain) -> list:
    """What accounts deleted in this brain, newest first: [{"id", "what", "slug", "name", "account", "kind", "at"}]."""
    out = []
    for d, meta in _trash_entries(brain):
        out.append({"id": d.name, "what": meta["what"], "slug": meta["slug"],
                    "name": str(_read_meta(d / "item.md").get("name") or meta["slug"])[:80],
                    "account": _account_label(meta.get("id")), "kind": meta.get("kind"), "at": meta.get("at")})
    return out


def owner_took(root, what, slug) -> None:
    """The owner deleted this item of a brain, or is making a new one under its name: whoever made the old one has no
    say in what stands there next. Its author record goes, and a draft of it still waiting goes to the owner's trash.
    `maker_of` finds the same by itself on the ways that do not call this; calling it leaves nothing in between.
    Never raises."""
    try:
        if what not in FOLDERS or not slug_ok(slug):
            return
        name = brain_name(root)
        with items_lock:
            draft = draft_file(name, what, slug)
            if draft is not None:
                _to_trash(draft, name, what, slug, "draft", author_of(name, what, slug))
            forget_author(name, what, slug)
    except Exception as e:  # noqa: BLE001 - the owner's own change goes on
        print(f"[account_agents] cannot take an item back: {type(e).__name__}: {e}", file=sys.stderr)


def forget_brain(brain) -> None:
    """A brain was deleted: what accounts made for it (records, drafts, what they deleted) goes with it, so a later brain
    of that name starts clean. Never raises."""
    try:
        with items_lock:
            with _authors_lock:
                items = _load_records()
                kept = [r for r in items if r["brain"] != brain]
                if len(kept) != len(items):
                    _save_records(kept)
            shutil.rmtree(_state() / "account-drafts" / _brain_key(brain), ignore_errors=True)
            for d, _meta in _trash_entries(brain):
                shutil.rmtree(d, ignore_errors=True)
    except Exception as e:  # noqa: BLE001 - the brain is gone all the same
        print(f"[account_agents] cannot forget a brain: {type(e).__name__}: {e}", file=sys.stderr)


def restore(brain, root, tid) -> str:
    """The owner puts back an item an account deleted: "" when done, else not_found or taken (the brain, or a
    draft, has an item of that name again)."""
    with items_lock:
        return _restore(brain, root, tid)


def _restore(brain, root, tid) -> str:
    if not isinstance(tid, str) or not re.fullmatch(r"\d{1,12}-[0-9a-f]{12}", tid):
        return "not_found"
    hit = next(((d, m) for d, m in _trash_entries(brain) if d.name == tid), None)
    if hit is None:
        return "not_found"
    d, meta = hit
    what, slug, kind = meta["what"], meta["slug"], meta.get("kind")
    try:
        # Someone else's item stands under that name now: putting this one beside it would make its maker theirs.
        if ((live_file(root, what, slug) or draft_file(brain, what, slug)) is not None
                and maker_of(root, brain, what, slug) != identity.clean_user_id(meta.get("id"))):
            return "taken"
    except StoreDamaged:
        return "taken"
    if kind == "draft":
        if draft_file(brain, what, slug) is not None:
            return "taken"
        target = draft_path(brain, what, slug)
    else:
        if live_file(root, what, slug) is not None:
            return "taken"
        target = item_dir(root, what) / f"{slug}.md"
    try:
        _write_atomic(target, (d / "item.md").read_bytes())
    except OSError:
        return "not_found"
    uid = identity.clean_user_id(meta.get("id"))
    try:
        if uid and float(meta.get("since") or 0) == _since(uid):
            if not record_author(brain, what, slug, uid, live=kind != "draft") and kind != "draft":
                _set_live(brain, what, slug, True)
    except (TypeError, ValueError, StoreDamaged):
        pass
    shutil.rmtree(d, ignore_errors=True)
    _log("agent_restored", "owner", f"restored {what} {slug} in {brain} ({kind})")
    return ""


# ---- the owner approves a draft ----

def _approvals_path() -> Path:
    return _state() / ".agent_approvals.json"


def _whole(data: bytes) -> str:
    """The text of a draft the owner can read whole, "" when it cannot: not text, longer than DRAFT_CHARS, or with a
    header no page can be given (`read_header`)."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return ""
    return text if len(text) <= DRAFT_CHARS and read_header(text) is not None else ""


def _shown(text) -> str:
    """A draft's text as the owner reads it: a character nobody sees is written out, so nothing in it goes unseen."""
    return seen_text(text, lambda ch: f"[U+{ord(ch):04X}]")


def pending(brain, root) -> list:
    """The drafts of this brain waiting for the owner: [{"what", "slug", "name", "account", "hash", "text", "cut",
    "update"}] ("cut": too long, damaged or not text, so it cannot be read whole here and `approve` refuses it; "update": the
    brain has an approved file of that item already)."""
    out = []
    base = _state() / "account-drafts" / _brain_key(brain)
    for what, folder in FOLDERS.items():
        for p in _md_in(base / folder):
            if not slug_ok(p.stem):
                continue
            try:
                maker = maker_of(root, brain, what, p.stem)
                data = p.read_bytes()       # gone when the item turned out to be the owner's
            except (OSError, StoreDamaged):
                continue
            whole = _whole(data)
            text = whole or data.decode("utf-8", errors="replace")[:DRAFT_CHARS]
            out.append({"what": what, "slug": p.stem, "name": str(_read_meta(p).get("name") or p.stem)[:80],
                        "account": _account_label(maker) if maker else "", "hash": _digest(data),
                        "text": _shown(text), "cut": bool(data) and not whole,
                        "update": live_file(root, what, p.stem) is not None})
    return out


def approve(brain, root, what, slug, digest) -> str:
    """Copy the draft whose hash the owner saw into the brain. "" when done, else: not_found, changed (the draft
    changed since), unreadable (the owner could not read it whole), taken (the brain has the owner's item of that name),
    shadow (the main brain has one). A draft written while this runs stays, as a new draft."""
    with items_lock:
        return _approve(brain, root, what, slug, digest)


def _approve(brain, root, what, slug, digest) -> str:
    if what not in FOLDERS or not slug_ok(slug) or (what == AGENT and is_core(slug)) or not brain:
        return "not_found"
    if draft_file(brain, what, slug) is None:
        return "not_found"
    try:
        maker = maker_of(root, brain, what, slug)
        p = draft_file(brain, what, slug)
        if p is None:
            return "taken"          # the owner made one of this name meanwhile
        data = p.read_bytes()
    except (OSError, StoreDamaged):
        return "not_found"
    if not isinstance(digest, str) or digest != _digest(data):
        return "changed"
    if not _whole(data):
        return "unreadable"
    live = live_file(root, what, slug)
    if live is not None and not maker:
        return "taken"
    try:
        import sub_brain
        parent = sub_brain.parent_root(root)
    except Exception:  # noqa: BLE001
        parent = None
    if parent is not None and live_file(parent, what, slug) is not None:
        return "shadow"
    target = live if live is not None else item_dir(root, what) / f"{_nfc(slug)}.md"
    try:
        _write_atomic(target, data)
        if maker:
            _set_live(brain, what, slug, True)
        if _digest(p.read_bytes()) == digest:      # a chat may have written the next draft meanwhile: that one stays
            p.unlink()
    except (OSError, StoreDamaged):
        return "not_found"
    try:
        with _authors_lock:
            try:
                d = json.loads(_approvals_path().read_text(encoding="utf-8"))
                rows = d.get("items") if isinstance(d, dict) and isinstance(d.get("items"), list) else []
            except (OSError, ValueError):
                rows = []
            rows.append({"brain": brain, "what": what, "slug": _nfc(slug), "id": maker, "hash": digest,
                         "at": round(time.time(), 3)})
            from private_files import write_private_text
            tmp = _approvals_path().with_name(f".agent_approvals.{secrets.token_hex(4)}.tmp")
            write_private_text(tmp, json.dumps({"version": 1, "items": rows[-APPROVALS_MAX:]}, ensure_ascii=False,
                                               indent=1) + "\n")
            os.replace(tmp, _approvals_path())
    except Exception as e:  # noqa: BLE001 - the copy is done; the record is the audit
        print(f"[account_agents] cannot record an approval: {type(e).__name__}: {e}", file=sys.stderr)
    _log("agent_approved", "owner", f"approved {what} {slug} in {brain} by {maker or 'owner'} sha256={digest[:16]}")
    return ""
