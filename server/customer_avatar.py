"""customer_avatar.py - a bot looks at a customer's profile picture once, to address them right (2026-11-30).

Owner, 30/11/2026, in a Javis chat: "đồng ý cho em sửa mã nguồn JV để đọc được ảnh đại diện của khách". A Vietnamese
bot must pick anh, chị, em, cô or chú, and a Zalo or Facebook display name rarely tells gender or age, so bots called
women "anh". Until now the only fix was a staff member typing "Chị" into the customer's note.

How it works:
- The channel hands over the picture link with the message when its own lookup already returns it (Zalo OA
  `user/detail`, the Messenger and Instagram User Profile API): `meta["user_avatar"]`, stored on the customer
  (`customers.avatar_url`). A chat that has no link yet asks the platform once through the inbox's "View profile"
  action (`conversation_actions.profile`), which is how a personal Zalo chat gets one.
- The first time a bot answers that customer, a brain that can see images (borrowed_eyes order: the owner's main brain,
  the ChatGPT plan, Claude Code) looks at the picture ONCE and answers one line from a fixed vocabulary: gender, age
  group, form of address. Only those words are kept (never the model's free text), with a hash of the picture's bytes.
  A new link is fetched (the file is named after the customer and the link, never shared between customers) and
  compared by those bytes: Facebook signs the same picture with a new link on every lookup and its links all share one
  path (`platform-lookaside.fbsbx.com/platform/profilepic/?psid=...`), so a link is never taken for the picture. The
  same picture is never looked at twice; a changed one is, once a channel hands over its new link (personal Zalo,
  which never does, is asked again after REFRESH_S). One saved picture is kept per customer. Nothing is downloaded
  while no connected brain can look.
- The bot's prompt gets the guess as data that may be wrong, below what the customer says about themselves, the
  customer profile and the owner's rules. A picture that is not one person's face (a logo, a landscape, a group, a
  cartoon) gives nothing, and the bot keeps its neutral "anh/chị".
- The first turn waits at most WAIT_S for the look; past that it answers without, and the look finishes in the
  background for the next turn. A failed look is tried again after RETRY_S, not on every message.

Operator switch: JAVIS_AVATAR_HINT=0 turns it off. Each look is one small image call on a brain the owner connected.
"""
from __future__ import annotations

import asyncio
import hashlib
import os
import re
import sys
import time
import unicodedata
from pathlib import Path
from typing import Awaitable, Callable, Dict, Optional

import conversations

WAIT_S = 12.0               # the longest a customer's first reply waits for the look
LOOK_TIMEOUT_S = 30.0       # one brain looking at one small picture
PROFILE_TIMEOUT_S = 45.0    # asking the platform for the picture link (a personal Zalo lookup goes through the CLI)
FETCH_TIMEOUT_S = 30.0
RETRY_S = 6 * 3600          # a look that failed (no eyes connected, link expired) is not tried again before this
PROFILE_RETRY_S = 24 * 3600 # a platform that gave no picture link is not asked again before this
REFRESH_S = 30 * 86400      # a link no channel hands over (personal Zalo) is asked for again after this, for a new picture

# The only words ever kept from the model's answer (a Vietnamese answer is read too). Nothing else reaches the bot.
GENDERS = {"female": "female", "woman": "female", "nữ": "female", "male": "male", "man": "male", "nam": "male"}
AGES = {"child": "child", "young adult": "young adult", "middle-aged": "middle-aged", "elderly": "elderly",
        "trẻ em": "child", "thanh niên": "young adult", "trung niên": "middle-aged", "lớn tuổi": "elderly"}
CALLS = ("chị", "anh", "em", "cô", "chú", "bác", "bạn", "anh/chị")

INSTRUCTIONS = (
    "You look at the profile picture of a customer chatting with a shop, so the shop can address them politely. "
    "Only state what is clearly visible; do not guess when unsure. Answer with exactly ONE line in the requested "
    "format, with no explanation and nothing else.")
PROMPT_ASK = (
    "This is the customer's profile picture. Answer with exactly one line in the format "
    "`gender; age group; form of address`, where:\n"
    "- gender: female, male, or unknown\n"
    "- age group: child, young adult, middle-aged, elderly, or unknown\n"
    "- form of address (what a Vietnamese shop calls this customer): chị, anh, em, cô, chú, bác, bạn, or anh/chị\n"
    "If the picture is not a clear portrait of ONE person (a logo, text, a landscape, an object, an animal, a cartoon, "
    "several people, a blurry photo), answer `unknown; unknown; anh/chị`.\n"
    "Example: `female; middle-aged; chị`")

_PROMPT_BLOCK = (
    "\nCUSTOMER'S PROFILE PICTURE: a model looked at the profile picture of the person writing and guessed: {hint}. "
    "This is only a guess from a picture and CAN BE WRONG (it may show a relative, an old photo, a picture from the "
    "internet). Use it only to choose how to address the customer when nothing surer is known; what the customer says "
    "about themselves, the customer profile and the owner's instructions always come first. Never mention the profile "
    "picture, or the customer's gender or age, to the customer.")

LookFn = Callable[[str], Awaitable[dict]]          # (picture path) -> {"ok", "text", "who"} | {"ok": False, "errors"}
ProfileFn = Callable[[dict], Awaitable[dict]]      # (conversation-like row) -> {"picture": url, ...}

_LOOK: Optional[LookFn] = None
_PROFILE: Optional[ProfileFn] = None
_CAN_LOOK: Optional[Callable[[], bool]] = None
_INFLIGHT: Dict[int, "asyncio.Future"] = {}


def wire(look: Optional[LookFn] = None, profile: Optional[ProfileFn] = None,
         can_look: Optional[Callable[[], bool]] = None) -> None:
    """main.py hands over the eyes (borrowed_eyes with this module's question), the platform profile lookup, and
    whether any connected brain can look at a picture right now (nothing is downloaded when none can)."""
    global _LOOK, _PROFILE, _CAN_LOOK
    _LOOK, _PROFILE, _CAN_LOOK = look, profile, can_look


def enabled() -> bool:
    """On unless the operator sets JAVIS_AVATAR_HINT=0 (each new picture is one small image call)."""
    return os.environ.get("JAVIS_AVATAR_HINT", "1").strip().lower() not in ("0", "false", "off", "no")


def picture_file_stem(customer_id: int, url: str) -> str:
    """The saved picture's file name: one customer and one exact link. `image_vision.fetch_image` reuses a file with the
    same name, so a name built from the link alone would hand one customer another's picture (Messenger links differ
    only in their query)."""
    return f"c{int(customer_id)}-" + hashlib.sha1(str(url or "").encode("utf-8")).hexdigest()[:16]


def _norm(s: str) -> str:
    return " ".join(unicodedata.normalize("NFC", str(s or "")).strip().strip("`'\".").lower().split())


def parse(text: str) -> dict:
    """The model's line -> `{gender, age, call}` from the fixed vocabulary; "" where it said "unknown" or anything
    else. Only these words are ever kept, so nothing a model (or a picture with writing on it) says reaches the bot."""
    line = next((ln for ln in str(text or "").splitlines() if ln.strip()), "")
    parts = [_norm(p) for p in re.split(r"[;|]", line)]
    while len(parts) < 3:
        parts.append("")
    gender = GENDERS.get(parts[0], "")
    age = AGES.get(parts[1], "") if gender else ""
    call = parts[2] if parts[2] in CALLS and gender else ""
    if gender and not call:
        call = "chị" if gender == "female" else "anh"
    return {"gender": gender, "age": age, "call": call}


def hint_text(look: dict) -> str:
    """The guess the bot reads, or "" when the picture told nothing."""
    look = look if isinstance(look, dict) else {}
    gender = str(look.get("gender") or "")
    if gender not in ("female", "male"):
        return ""
    who = ("a woman" if gender == "female" else "a man") + (f", {look['age']}" if look.get("age") in AGES.values() else "")
    call = look.get("call") if look.get("call") in CALLS else ("chị" if gender == "female" else "anh")
    return f'looks like {who}; in Vietnamese call them "{call}"'


def prompt_block(hint: str) -> str:
    return _PROMPT_BLOCK.format(hint=hint) if hint else ""


def _store(customer_id: int, look: dict, url: Optional[str] = None) -> None:
    try:
        conversations.set_customer_avatar(customer_id, url=url, look=look)
    except Exception as e:      # noqa: BLE001 - a store error only means looking again later
        print(f"[customer avatar] not saved: {type(e).__name__}: {e}", file=sys.stderr)


async def _save(customer_id: int, look: dict, url: Optional[str] = None) -> None:
    """`_store` on a worker thread: the event loop serves every chat (tests/python/test_loop_blocking_budget.py)."""
    await asyncio.to_thread(_store, customer_id, dict(look), url)


def _file_sha(path) -> str:
    return hashlib.sha1(Path(path).read_bytes()).hexdigest()


async def _fresh_link(row: dict) -> str:
    """The picture link the platform gives now (the inbox's "View profile"), "" when it gives none."""
    try:
        p = await asyncio.wait_for(_PROFILE(row), PROFILE_TIMEOUT_S) if _PROFILE else {}
    except Exception as e:      # noqa: BLE001
        p = {"note": f"{type(e).__name__}: {e}"}
    return conversations.avatar_url((p or {}).get("picture"))


def _prune(folder: Path, customer_id: int, keep: Path) -> None:
    """Keep one saved picture per customer: a re-signed link downloads a copy, and a changed picture an older one."""
    try:
        for f in Path(folder).glob(f"c{int(customer_id)}-*"):
            if f.is_file() and f.resolve() != Path(keep).resolve():
                f.unlink()
    except OSError as e:
        print(f"[customer avatar] old picture not removed: {type(e).__name__}", file=sys.stderr)


def _settled(look: dict, url: str, handed: str, now: float) -> None:
    """Record a picture confirmed at `url` (looked at, or the same bytes as the one looked at). Only here, after
    success: a link marked as replaced is matched on later messages without any retry, so marking it before a failed
    look would leave that customer never looked at again."""
    for k in ("tried", "retry_at", "why", "replaced"):
        look.pop(k, None)
    look.update(src=url, checked_at=now)
    if handed and handed != url:
        # A channel keeps handing over the link it read once (Messenger, until a restart): remember that it was
        # replaced, or every message would fetch the dead link and ask for a fresh one again.
        look["replaced"] = handed


async def _look_and_store(row: dict, url: str, root: Path) -> str:
    """Find the link if needed, fetch the picture, have it looked at unless its bytes were looked at already, store the
    result. Returns the hint. Never raises."""
    cid = int(row["customer_id"])
    look = dict(row.get("look") or {})
    now = time.time()
    asked = False
    handed = url        # the link this turn started from: what `hint_for_turn` compares on the next message
    try:
        if not url:
            asked, url = True, await _fresh_link(row)
            if not url:
                look["profile_retry_at"] = now + PROFILE_RETRY_S
                await _save(cid, look)
                return hint_text(look)
            await _save(cid, look, url=url)
        import image_vision
        folder = await asyncio.to_thread(image_vision.image_gen._attachments_dir, root)
        dest = folder / "avatars" / re.sub(r"[^a-z0-9_]", "_", str(row["channel"]))
        saved, why = await asyncio.wait_for(image_vision.fetch_image(url, dest, picture_file_stem(cid, url)),
                                            FETCH_TIMEOUT_S)
        if not saved and not asked and _PROFILE is not None:
            # A link kept for days may have expired (Facebook signs its links for a limited time): ask for a fresh one.
            fresh = await _fresh_link(row)
            if fresh and fresh != url:
                url = fresh
                await _save(cid, look, url=url)
                saved, why = await asyncio.wait_for(image_vision.fetch_image(url, dest, picture_file_stem(cid, url)),
                                                    FETCH_TIMEOUT_S)
        if not saved:
            raise RuntimeError(why or "the picture could not be fetched")
        sha = await asyncio.to_thread(_file_sha, saved)
        await asyncio.to_thread(_prune, dest, cid, saved)
        if look.get("sha") == sha:
            # The same picture behind a new link (a re-signed Facebook link): nothing to look at again.
            _settled(look, url, handed, now)
            await _save(cid, look)
            return hint_text(look)
        if _LOOK is None:
            raise RuntimeError("no eyes wired")
        res = await _LOOK(str(saved))
        if not (res or {}).get("ok"):
            raise RuntimeError("; ".join((res or {}).get("errors") or ["no brain could look at the picture"]))
        look.update(sha=sha, who=str(res.get("who") or ""), at=now, **parse(res.get("text") or ""))
        _settled(look, url, handed, now)
        await _save(cid, look)
        # The guess itself stays out of the log: people paste logs into public issues.
        print(f"[customer avatar] {row['channel']} customer {cid}: looked at by {look['who']}", file=sys.stderr)
        return hint_text(look)
    except Exception as e:      # noqa: BLE001 - a picture we cannot see must never cost the customer the reply
        # Both the link the turn started from and the one tried last wait RETRY_S, whichever the next message brings.
        look.update(tried=[u for u in dict.fromkeys((handed, url)) if u], retry_at=now + RETRY_S,
                    why=f"{type(e).__name__}: {e}"[:200])
        await _save(cid, look)
        print(f"[customer avatar] {row.get('channel')} customer {cid}: {look['why']}", file=sys.stderr)
        return hint_text(look)


async def hint_for_turn(channel: str, account_id: str, chat_id: str, given_url: str, root) -> str:
    """The guess about the person in this PRIVATE chat for the bot's prompt, or "" (switched off, a group or comment
    thread, no picture, a picture that tells nothing, a look still running past WAIT_S). Never raises."""
    if not enabled() or _LOOK is None or not chat_id:
        return ""
    try:
        row = await asyncio.to_thread(conversations.customer_avatar, channel, account_id, str(chat_id))
    except Exception as e:      # noqa: BLE001
        print(f"[customer avatar] read failed: {type(e).__name__}: {e}", file=sys.stderr)
        return ""
    if not row:
        return ""
    look = row["look"]
    given = conversations.avatar_url(given_url)
    url = given or row["url"]
    now = time.time()
    checked = float(look.get("checked_at") or look.get("at") or 0)
    waiting = float(look.get("retry_at") or 0) > now
    tried = look.get("tried")
    tried = tried if isinstance(tried, list) else ([tried] if tried else [])
    # A channel that never hands over a link (personal Zalo) would keep the first picture forever: ask again now and
    # then, but never while a failed try is still waiting out RETRY_S.
    stale = bool(not given and url and checked and now - checked > REFRESH_S and _PROFILE is not None and not waiting
                 and float(look.get("profile_retry_at") or 0) <= now)
    if url and url in (look.get("src"), look.get("replaced")) and not stale:
        return hint_text(look)
    if stale:
        url = ""
    if not url and (_PROFILE is None or float(look.get("profile_retry_at") or 0) > now):
        return hint_text(look)
    if url and url in tried and waiting:
        return hint_text(look)
    try:
        if _CAN_LOOK is not None and not await asyncio.to_thread(_CAN_LOOK):
            return hint_text(look)      # no brain can look right now: nothing is downloaded
    except Exception:      # noqa: BLE001 - an unreadable setting only means trying the look
        pass
    cid = int(row["customer_id"])
    task = _INFLIGHT.get(cid)
    if task is None or task.done():
        task = asyncio.ensure_future(_look_and_store(row, url, Path(root)))
        _INFLIGHT[cid] = task
        task.add_done_callback(lambda t, c=cid: _INFLIGHT.pop(c, None) if _INFLIGHT.get(c) is t else None)
    try:
        return await asyncio.wait_for(asyncio.shield(task), WAIT_S)
    except Exception:      # noqa: BLE001 - past WAIT_S the look goes on in the background for the next turn
        return hint_text(look)
