"""Which files of a brain a customer bot's turn may open, write or send (2026-12-22).

A dedicated bot answers people who are not the owner, so what its turn can reach in the brain is decided here and not in
its prompt. One rule set for every way in: the hub's file tools (`mcp_hub`), the image tools (`image-chatgpt`) and the
pictures a reply sends (`bot_images`).

Closed to such a turn:
  - the brain's operating folders and the owner's own traffic: the folders the document search of a bot already leaves
    out (`chatbot_grounding.BO_QUA`, `BO_QUA_GOC`), except `attachments/` (product pictures and price lists) and
    `skills/` (a skill's own files, readable but never writable), plus every dot folder;
  - what another customer sent: under `inbox/` only the folder of the chat being answered is open, and so it is in
    `attachments/zalo/` (Zalo photos and video frames) and `attachments/tool-images/` (pictures a bot's tool returned
    or drew, which may be made from the customer's own photo);
  - the owner's own media under `attachments/`: customers' profile pictures, browser downloads, Team files;
  - a document kept for other chats (`rieng-theo-nhom/`, `chat_scope`, see `chatbot_grounding.file_scope`);
  - instruction files (CLAUDE.md and the like).

A bot at Full access is not limited here: the owner gave it the same rights as their own chat (`chatbot_store`).

Pure path rules plus one read of a document's head; no import of the hub or the bot runtime, so all of them can use it.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import chatbot_grounding
import media_gc
import turn_context

INBOX = "inbox"
CUSTOMER_DIR = "khach"
_READABLE = frozenset({"attachments", "skills", chatbot_grounding.SCOPED_DIR})
CLOSED_TOP = (frozenset(chatbot_grounding.BO_QUA) | frozenset(chatbot_grounding.BO_QUA_GOC)) - _READABLE
READ_ONLY_TOP = frozenset({"skills"})
# The brain's attachments folder under any name its writers accept ("Attachments", "05 - Attachments").
_ATTACHMENTS = re.compile(media_gc._ATTACH_RE, re.IGNORECASE)
PER_CHAT_MEDIA = frozenset({"zalo", "tool-images"})            # one folder per chat inside, named by `media_folder`
OWNER_MEDIA = frozenset({"avatars", "browser", "teams"})
# Files a coding engine loads as instructions, at any depth. `mcp_hub` keeps the same list for accounts.
INSTRUCTION_FILES = frozenset({"claude.md", "claude.local.md", "agents.md", "agents.override.md", "gemini.md",
                               "grok.md"})


def chat_folder(chat) -> str:
    """The folder name a chat's files go in under `inbox/khach`: its id with anything but letters, digits, "-", "_"
    and "." made "_", never empty, never "." or "..". Group files used to land loose in `inbox/khach`, so nobody could
    tell which group a photo came from, and two groups' `photo_<message id>.jpg` took each other's name (#2237)."""
    s = re.sub(r"[^A-Za-z0-9_.-]", "_", str(chat or "").strip())[:80].strip(".")
    return s or "chat"


def media_folder(chat) -> str:
    """The folder name of a chat inside a `PER_CHAT_MEDIA` folder of the brain's attachments."""
    return re.sub(r"[^0-9A-Za-z_-]", "_", str(chat or "chat"))[:64] or "chat"


def chat_inbox(brain_root: Any, chat: Any) -> Path:
    """Where a bot's gateway saves the files chat `chat` sends."""
    return Path(brain_root) / INBOX / CUSTOMER_DIR / chat_folder(chat)


def _parts(rel: Any) -> list:
    return [x for x in Path(str(rel)).parts if x not in ("", ".")]


def closed_rel(rel: Any, chat_id: Any = "") -> bool:
    """Is `rel` (relative to the brain's root) closed to a customer bot's turn in chat `chat_id`? Compared case-folded
    and without a name's trailing dots and spaces, as macOS and Windows open them. The brain's root itself is open."""
    raw = _parts(rel)
    parts = [x.rstrip(". ").casefold() for x in raw]
    if not parts:
        return False
    if any(x == "" or x.startswith(".") for x in parts):
        return True
    if parts[-1] in INSTRUCTION_FILES:
        return True
    if parts[0] == INBOX:
        chat = str(chat_id or "").strip()
        # The chat's own folder, spelled exactly: two chat ids may differ by case alone.
        return not (chat and len(parts) >= 3 and parts[1] == CUSTOMER_DIR and raw[2] == chat_folder(chat))
    if len(parts) > 1 and _ATTACHMENTS.match(parts[0].strip()):
        if parts[1] in PER_CHAT_MEDIA:
            chat = str(chat_id or "").strip()
            return not (chat and len(parts) >= 3 and raw[2] == media_folder(chat))
        return parts[1] in OWNER_MEDIA
    return parts[0] in CLOSED_TOP


def _other_chats_document(p: Path, rel: Any, scopes: Any) -> bool:
    """A document kept for chats other than this one (`chatbot_grounding`: a `chat_scope` line, else the folder under
    `rieng-theo-nhom/`)."""
    ids = chatbot_grounding._scope_ids(scopes)
    parts = _parts(rel)
    named = None
    if parts and parts[0].casefold() == chatbot_grounding.SCOPED_DIR:
        named = (parts[1],) if len(parts) > 1 else ()
    if p.is_file() and p.suffix.lower() in chatbot_grounding.DUOI:
        scope = chatbot_grounding.file_scope(p)
        if scope is not None:
            named = scope
    return named is not None and not ids.intersection(named)


def closed(path: Any, brain_root: Any, chat_id: Any = "", scopes: Any = None) -> bool:
    """Is `path` closed to a customer bot's turn whose brain is `brain_root`? Resolved first, so a link inside the brain
    is judged by where it leads. Outside the brain, or not resolvable: closed. `scopes` opens scoped documents
    (`turn_scopes`), the chat id by default."""
    try:
        p = Path(path).resolve()
        rel = p.relative_to(Path(brain_root).resolve())
    except (OSError, TypeError, ValueError, RuntimeError):
        return True
    return closed_rel(rel, chat_id) or _other_chats_document(p, rel, chat_id if scopes is None else scopes)


# Folders a walk goes through to reach this chat's own part; what is in them is judged one by one.
_WALK_THROUGH = frozenset({(chatbot_grounding.SCOPED_DIR,), (INBOX,), (INBOX, CUSTOMER_DIR)})


def _walk_through(parts: tuple) -> bool:
    return parts in _WALK_THROUGH or (len(parts) == 2 and parts[1] in PER_CHAT_MEDIA
                                      and bool(_ATTACHMENTS.match(parts[0].strip())))


def skip_in_walk(path: Any, brain_root: Any, chat_id: Any = "", scopes: Any = None) -> bool:
    """`closed`, for a search that walks the brain folder by folder: a folder that holds this chat's part next to the
    others' (`inbox/khach/`, `rieng-theo-nhom/`) is walked into, and the others are left out one by one."""
    try:
        p = Path(path).resolve()
        if p.is_dir() and _walk_through(tuple(x.casefold() for x in p.relative_to(Path(brain_root).resolve()).parts)):
            return False
    except (OSError, TypeError, ValueError, RuntimeError):
        return True
    return closed(p, brain_root, chat_id, scopes)


def write_closed_rel(rel: Any, chat_id: Any = "") -> bool:
    """`closed_rel`, plus the folders such a turn may read but not write, and a ':' in a name (on NTFS
    `CLAUDE.local.md::$DATA` writes CLAUDE.local.md itself)."""
    parts = [x.rstrip(". ").casefold() for x in _parts(rel)]
    return (closed_rel(rel, chat_id) or bool(parts and parts[0] in READ_ONLY_TOP)
            or any(":" in x for x in parts))


def turn_chat() -> tuple:
    """(chat id, scopes) of the turn running now, both from what the server bound, never from a tool argument."""
    turn = turn_context.current() or {}
    chat = str(turn.get("chat_id") or "").strip()
    return chat, (tuple(turn.get("doc_scopes") or ()) if "doc_scopes" in turn else chat)


def closed_now(path: Any, brain_root: Any) -> bool:
    """`closed` for the turn running now."""
    return closed(path, brain_root, *turn_chat())


def limited_turn() -> bool:
    """True in a customer bot's turn below Full access. The host stamps `bot_id` and, at Full access, `bot_full`."""
    turn = turn_context.current() or {}
    return bool(turn.get("bot_id")) and not turn.get("la_chu") and not turn.get("bot_full")


REFUSAL = ("ERROR: this path is not open to a chatbot that answers customers: the brain's operating folders (memory/, "
           "Javis/, agents/, workflows/, plugins/), instruction files, and what other customers sent stay with the "
           "owner. Use the rest of the brain, and do not tell the customer about these folders.")
WRITE_REFUSAL = ("ERROR: a chatbot that answers customers cannot write here: memory/, skills/, agents/, workflows/, "
                 "plugins/, Javis/, instruction files (CLAUDE.md, AGENTS.md...) and what customers sent are kept by the "
                 "owner. Write somewhere else in the brain (for example notes/ or drafts/), or put the content in your "
                 "answer.")


def new_picture_folder(attachments: Path, usual: Path) -> Path:
    """Where a picture made in the turn running now is saved: `usual`, but in a limited bot turn the folder of its own
    chat under `attachments`, the only one that turn may send from and no other customer can open. Created when missing."""
    folder = Path(attachments) / "tool-images" / media_folder(turn_chat()[0]) if limited_turn() else Path(usual)
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def image_refusal(paths: Any, brain_root: Any) -> str:
    """Refusal when a limited bot turn names an image it may not open, one outside the brain included, "" otherwise
    (`image-chatgpt` tools)."""
    if not limited_turn() or not brain_root:
        return ""
    for raw in paths or []:
        try:
            p = Path(str(raw)).expanduser()
            p = p if p.is_absolute() else Path(brain_root) / p
        except (RuntimeError, ValueError):
            return REFUSAL
        if closed_now(p, brain_root):
            return REFUSAL
    return ""
