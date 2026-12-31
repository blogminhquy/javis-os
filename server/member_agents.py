"""The Partners page of an account that is not the owner, on the owner's own page (2026-12-31).

Until 0.820.0 an account had a page of its own for its partners: a plain list whose "Chat" button left for the Chat page.
The owner's page (dashboard/workspace.js) now draws for both, so what the core adds to it later reaches every account by
itself. This module gives that page, for one account, what the owner's routes give the owner, and nothing more:

- `page`: the partners and workflows of one brain it may use (account_agents.items), each with its picture, tags, its
  OWN pin, and the newest message, unread replies and running turn of the account's OWN chats with it; plus `can`,
  whether it may make a partner here.
- `detail`: what the settings column shows. A partner it made and may edit: the whole form. Any other partner it may
  use: name, role, picture, tags and the names of its skills. Its instructions never leave the server.
- `save`: make a partner, or change one it made. The same gate and the same DRAFT as a write of its chat
  (account_agents.write_refusal, draft_for_write, wrote): the owner still approves it before anyone else gets it. Only
  FORM fields are taken; the model, documents and every other key of the file stay as they are.
- `pin`: its own pins (user_prefs `partner_pins`), never the brain's `pinned`.
- `image_open`: may it see this uploaded picture: only one that a partner it may use wears.

Every answer asks the permission provider again (account_agents.Asker, one question once per request). Refusals are
(code, http status) pairs the routes turn into a sentence. No em dash here."""
from __future__ import annotations

import datetime
import unicodedata
from pathlib import Path
from typing import Optional

import yaml

import access
import account_agents
import agent_avatar
import agent_tags
import fastyaml
import identity
import skill_router
import user_prefs

AGENT, WORKFLOW = account_agents.AGENT, account_agents.WORKFLOW
# The instructions: as much as an account's turn is given of them (account_agents.persona_block), so none is lost there.
NAME_MAX, ROLE_MAX, PROMPT_MAX = 80, 500, account_agents.PERSONA_CHARS
SKILLS_MAX = 100
NUMBERED_MAX = 200       # file names tried for a new partner ("-2", "-3", ...)
AVATAR_FIELDS = {"shape": "shape", "palette": "palette", "color": "color", "eye": "eye", "eyeColor": "eye_color",
                 "eyeSize": "eye_size"}


class Refused(Exception):
    """`code` for the page, `status` for the answer."""

    def __init__(self, code: str, status: int = 400):
        super().__init__(code)
        self.code, self.status = code, status


def channel_of(slug) -> str:
    """The channel of an account's chats with a partner (workflow_chat.MEMBER_AGENT_PREFIX)."""
    import workflow_chat
    return f"{workflow_chat.MEMBER_AGENT_PREFIX}{slug}"


def open_channels(uid, root, channels) -> list:
    """Of the channels of an account's chats, those with a partner of this brain that is still there and that it may
    still use: these chats are on the Partners page."""
    import workflow_chat
    asker, out = account_agents.Asker(uid), []
    for channel in channels:
        slug = str(channel)[len(workflow_chat.MEMBER_AGENT_PREFIX):]
        if (str(channel) == channel_of(slug) and account_agents.agent_file(root, slug, uid) is not None
                and account_agents.allowed_in(uid, AGENT, account_agents.USE, root, slug, asker)):
            out.append(channel)
    return out


# ---- pins ----

def _pins(uid, brain) -> set:
    rows = user_prefs.get(uid).get("partner_pins") or []
    return {(x[0], account_agents._nfc(x[2])) for x in rows if isinstance(x, list) and len(x) == 3 and x[1] == brain}


def pin(uid, root, what, slug, on) -> None:
    """Pin or unpin one item for this account only. It must be one it may use now; unpinning always works."""
    if what not in access.AGENT_WHATS or not account_agents.slug_ok(slug):
        raise Refused("bad_request")
    brain = account_agents.brain_name(root)
    if not brain or (on and not (account_agents.allowed_in(uid, what, account_agents.USE, root, slug)
                                 and _there(root, what, slug, uid))):
        raise Refused("not_found", 404)
    key = [what, brain, account_agents._nfc(slug)]

    def patch(prefs):
        rest = [x for x in prefs.get("partner_pins") or [] if x != key]
        return {"partner_pins": ([key] + rest)[:user_prefs.PINS_MAX] if on else rest}

    user_prefs.update(uid, patch)


def _there(root, what, slug, uid) -> bool:
    return any(account_agents._nfc(s) == account_agents._nfc(slug)
               for s, _path, _source in account_agents._files(root, what, uid))


# ---- the list ----

def page(uid, root, *, chats=None, running=(), asker: Optional[account_agents.Asker] = None) -> dict:
    """GET /me/agents of one brain. `chats`: SessionStore.user_unread of the account's partner chats in that brain;
    `running`: ids of its chats answering now."""
    asker = asker or account_agents.Asker(uid)
    out = account_agents.items(uid, root, asker=asker)
    pins, running, chats = _pins(uid, out["brain"]), set(running or ()), chats or {}
    for what in (AGENT, WORKFLOW):
        for it in out[what + "s"]:
            it["pinned"] = (what, account_agents._nfc(it["slug"])) in pins
    for it in out[AGENT + "s"]:
        got = chats.get(channel_of(it["slug"])) or {}
        it["last_chat_at"] = float(got.get("last_at") or 0)
        it["unread"] = int(got.get("n") or 0)
        it["running"] = bool(running.intersection(got.get("chats") or ()))
    out["can"] = {what: bool(out["brain"]) and account_agents.allowed_in(uid, what, account_agents.EDIT, root,
                                                                       asker=asker) for what in (AGENT, WORKFLOW)}
    return out


# ---- one partner ----

def _own_file(uid, root, slug, action=account_agents.EDIT) -> Optional[Path]:
    """The file of a partner this account made and may edit: its draft, else the approved one. None for any other."""
    if not account_agents.slug_ok(slug) or account_agents.is_core(slug):
        return None
    brain = account_agents.brain_name(root)
    if not brain or not account_agents.allowed_in(uid, AGENT, action, root, slug):
        return None
    try:
        if account_agents.author_of(brain, AGENT, slug) != uid:
            return None
    except account_agents.StoreDamaged:
        return None
    return account_agents.draft_file(brain, AGENT, slug) or account_agents.live_file(root, AGENT, slug)


def _read(path: Path) -> tuple:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return {}, ""
    parts = fastyaml.split_frontmatter(text)
    if not parts:
        return {}, text.strip()
    try:
        meta = fastyaml.safe_load(parts[0])
    except Exception:  # noqa: BLE001 - a damaged header reads as empty, as in the list
        meta = None
    return (meta if isinstance(meta, dict) else {}), parts[1].strip()


def _skills(root, lang="") -> list:
    """The skills switched on in this brain, as its chats may load them: [{slug, name, description, group}]."""
    return [{"slug": s["slug"], "name": s["name"], "description": s["description"], "group": s["group"]}
            for s in skill_router.list_skills(root, lang) if s.get("enabled")]


def _skill_slugs(meta) -> list:
    raw = meta.get("skills")
    return [str(x).strip() for x in (raw if isinstance(raw, list) else []) if isinstance(x, str) and x.strip()]


def detail(uid, root, slug="", lang="") -> dict:
    """{"agent": ..., "skills": [...]}: `slug` "" is the empty form of a new partner (the account must be allowed to
    make one). A partner it made and may edit comes with `editable` and its instructions, and the brain's skills to
    pick from; any other it may use comes without them, its skills by name only."""
    if not slug:
        if not account_agents.allowed_in(uid, AGENT, account_agents.EDIT, root):
            raise Refused("no_right", 403)
        return {"agent": None, "skills": _skills(root, lang)}
    if not (account_agents.slug_ok(slug) and not account_agents.is_core(slug)
            and account_agents.allowed_in(uid, AGENT, account_agents.USE, root, slug)):
        raise Refused("not_found", 404)
    own = _own_file(uid, root, slug)
    path = own or account_agents.agent_file(root, slug, uid)
    if path is None:
        raise Refused("not_found", 404)
    meta, body = _read(path)
    tags = agent_tags.tags_of(meta)
    card = {"slug": slug, "name": str(meta.get("name") or slug), "role": str(meta.get("role") or ""), "tags": tags,
            "avatar": agent_avatar.for_agent(meta, slug), "editable": own is not None}
    catalogue = _skills(root, lang)
    if own is None:
        names = {s["slug"]: s["name"] for s in catalogue}
        return {"agent": {**card, "skill_names": [names.get(s, s)[:120] for s in _skill_slugs(meta)[:SKILLS_MAX]]},
                "skills": []}
    brain = account_agents.brain_name(root)
    return {"agent": {**card, "prompt": body, "skills": _skill_slugs(meta),
                      "pending": account_agents.draft_file(brain, AGENT, slug) is not None}, "skills": catalogue}


def _text(value, limit, *, lines=False) -> str:
    """A form text as stored, or Refused: a string, within `limit`, with no control character (line breaks and tabs
    only where `lines`). What nobody sees in it (a zero-width mark pasted from a page, half an emoji) is dropped: the
    owner approves what it reads."""
    if not isinstance(value, str):
        raise Refused("bad_request")
    value = "".join(c for c in value.replace("\r\n", "\n") if not account_agents.hidden_char(c)).strip()
    if len(value) > limit:
        raise Refused("too_long")
    if any(unicodedata.category(c) in ("Cc", "Zl", "Zp") and not (lines and c in "\n\t") for c in value):
        raise Refused("bad_request")
    return value


def save(uid, root, form, slug_of) -> dict:
    """Make (no `slug`) or change a partner from the form {"slug", "name", "role", "prompt", "skills", "avatar"}. Any
    other field refuses the whole form. `slug_of(name)`: the file name of a new one (main._ascii_slug). Written as this
    account's draft; returns {"slug", "pending"}."""
    if not isinstance(form, dict) or set(form) - {"slug", "name", "role", "prompt", "skills", "avatar"}:
        raise Refused("bad_request")
    name = _text(form.get("name"), NAME_MAX)
    role = _text(form.get("role") or "", ROLE_MAX)
    prompt = _text(form.get("prompt") or "", PROMPT_MAX, lines=True)
    skills, avatar = form.get("skills") or [], form.get("avatar") or {}
    if not name:
        raise Refused("no_name")
    if not (isinstance(skills, list) and len(skills) <= SKILLS_MAX and isinstance(avatar, dict)
            and all(isinstance(s, str) and skill_router.valid_slug(s) for s in skills)
            and not set(avatar) - set(AVATAR_FIELDS)):
        raise Refused("bad_request")
    slug, creating = form.get("slug") or "", not form.get("slug")
    if creating:
        slug = slug_of(name)
    if not (account_agents.slug_ok(slug) and skill_router.valid_file_slug(slug) and not account_agents.is_core(slug)):
        raise Refused("bad_name" if creating else "not_found", 400 if creating else 404)
    if not account_agents.allowed_in(uid, AGENT, account_agents.EDIT, root):
        raise Refused("no_right", 403)
    brain = account_agents.brain_name(root)
    with account_agents.items_lock:
        if creating:
            slug = _free_slug(uid, root, brain, slug, name)
        own = None if creating else _own_file(uid, root, slug)
        if own is None and not creating:
            raise Refused("not_found", 404)
        previous = _read(own)[0] if own is not None else None
        try:
            look = agent_avatar.for_save(previous, slug, **{AVATAR_FIELDS[k]: v for k, v in avatar.items()})
        except (TypeError, ValueError, OverflowError):
            raise Refused("bad_request") from None
        meta = dict(previous or {})
        for key, new in (("name", name), ("role", role)):
            if previous is not None and str(meta.get(key) or "") != new:
                for other in [k for k in meta if str(k).startswith(key + "_")]:
                    meta.pop(other)      # a translated label of the old words
        meta.update({"type": "agent", "name": name, "slug": slug, "role": role,
                     "skills": list(dict.fromkeys(skills)), "avatar": look,
                     "updated": datetime.date.today().isoformat()})
        head = yaml.safe_dump(meta, allow_unicode=True, sort_keys=False).strip()
        data = f"---\n{head}\n---\n\n{prompt or role}\n".encode("utf-8")
        # The gate of a write from its chat, asked for this very file; the draft is where such a write lands.
        rel = f"{account_agents.FOLDERS[AGENT]}/{slug}.md"
        path = account_agents.draft_for_write(uid, rel, brain, root) \
            if account_agents.write_refusal(uid, rel, brain, root) == "" else None
        if path is None:
            raise Refused("no_right", 403) if creating else Refused("not_found", 404)
        account_agents._write_atomic(path, data)
        account_agents.wrote(path)
    return {"slug": slug, "pending": True}


def _free_slug(uid, root, brain, slug, name) -> str:
    """The file name of a new partner: `slug`, or the next free number after it ("ban-hang-2"). A partner of that very
    name that this account sees in its list is answered with name_taken instead; one it does not see is never named."""
    import sub_brain
    parent = sub_brain.parent_root(root)
    if any(a["name"].casefold() == name.casefold() for a in account_agents.items(uid, root)[AGENT + "s"]):
        raise Refused("name_taken", 409)
    base = slug[:account_agents.SLUG_MAX - 4].rstrip("-. ") or slug
    for n in range(1, NUMBERED_MAX):
        pick = slug if n == 1 else f"{base}-{n}"
        if not (account_agents.live_file(root, AGENT, pick) is not None
                or account_agents.draft_file(brain, AGENT, pick) is not None
                or (parent is not None and account_agents.live_file(parent, AGENT, pick) is not None)):
            return pick
    raise Refused("bad_name")


# ---- pictures ----

def image_open(uid, roots, name) -> bool:
    """May this account see the uploaded picture `name`: a partner it may use in one of `roots` (the brains it may
    open) wears it. The files are looked at first, so only the partners wearing it are asked about."""
    uid = identity.clean_user_id(uid)
    asker, mark = account_agents.Asker(uid), name.encode("utf-8")
    for root in roots:
        for slug, path, _source in account_agents._files(root, AGENT, uid):
            try:
                worn = mark in path.read_bytes()
            except OSError:
                continue
            if (worn and agent_avatar.for_agent(account_agents._read_meta(path), slug).get("image") == name
                    and account_agents.allowed_in(uid, AGENT, account_agents.USE, root, slug, asker)):
                return True
    return False
