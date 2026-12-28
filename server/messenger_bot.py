"""Facebook Messenger gateway over the official Messenger Platform (Meta), 0.134.0.

Same shape as `whatsapp_bot` because the platform works the same way: Javis cannot pull
messages, Meta POSTs every inbound message to a webhook. Two halves:

  - `MessengerBot`: the transport, same contract as `TelegramBot` (start/stop/status/send_text/
    send_file). `start()` opens no connection; it checks the credentials, subscribes the Page
    to the app's webhook and registers the bot under its Page id.
  - `handle_webhook(payload)`: called by the `/messenger/webhook` route in main.py once the
    signature has been checked. It routes each message to the bot registered for the Page it
    was sent to. One URL serves every Page.

Credentials for one Page (developers.facebook.com, app -> Messenger -> API settings):
  - Page id (digits)
  - Page access token (long-lived; generated for the Page in the app dashboard)
  - App secret (App settings -> Basic), used only to verify `X-Hub-Signature-256`

Rules of the platform that shape the code:
  1. The 24-hour window. A Page may reply freely only within 24 hours of the person's last
     message; after that the send fails (error 10 / 2018278, or 1545041). `_explain_error`
     says so in words. The inbox still keeps the conversation.
  2. Messenger renders no markdown, so answers go out as plain text (`md_to_plain`).
  3. 2000 characters per text message; longer answers are split.
  4. Private conversations with a Page only; there are no groups.
  5. Until the app passes Meta's App Review for `pages_messaging`, only people with a role on
     the app (admin, developer, tester) get replies. Error 200/10 on send says exactly that.

Page comments (0.434.0), handled the way Pancake shows them: every top-level comment under a Page
post is its own conversation in the inbox, every reply under it joins that conversation, and
whatever Javis sends there goes out as a reply under that top-level comment. The conversation id
is `cmt:<top-level comment id>`, so a reply needs no stored state and still works after a
restart. They arrive as `feed` changes on the same webhook. Each account picks a mode in its
meta (`comments`): "off", "inbox" (shown in the inbox, the owner answers; the default) or
"reply" (the bot answers them too, publicly).

Instagram (0.447.0), through the same Page connection: the Instagram professional account linked to the Page
sends its direct messages and comments to the same webhook as `object: "instagram"`, keyed by the Instagram
account id. The Page's bot serves them too, under its own conversation ids so the inbox and the send path tell
them apart: `ig:<Instagram-scoped user id>` for a direct message, `igc:<top-level comment id>` for a comment
thread. Sending uses the Page token: a direct message through `/<page id>/messages`, a public reply through
`/<comment id>/replies`, a private reply through `/<page id>/messages` with `recipient.comment_id` as on
Facebook. Comments follow the Page's comment mode. The account meta keeps `ig_id`, `ig_username` and
`instagram` ("on" / "off").

Audit of 2026-11-20 (parity with WhatsApp, Telegram and Slack):
  - Where the customer came from reaches the bot: a click-to-Messenger ad (its title), an m.me link with a
    `ref`, a "Get started" with a referral. A referral that arrives on its own (an existing chat opened from an
    ad) is kept for that person's next message. The Page now also subscribes `messaging_referrals`.
  - A customer's VIDEO is watched (frames, plus speech with a speech-to-text key) through the same
    `meta["video_url"]` path as Zalo, instead of the bot only receiving a link it cannot open.
  - A sticker or the thumbs-up "like" is said in words instead of being downloaded as a photo to describe.
  - Instagram: a reply to the account's story and a story mention are named as such.
  - Rate limits and Meta's "temporary send failure" (HTTP 429, codes 613, 1200) wait and try again.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import mimetypes
import os
import re
import sys
import time
from collections import deque
from email.utils import parsedate_to_datetime
from pathlib import Path

import httpx

import bot_images
import bot_delivery
import bot_split
import chat_files
import localefmt
import stt
from bot_gateway import HangLuot, parse_chat_ids, ten_tool, with_trace
from whatsapp_bot import verify_signature  # noqa: F401  - same Meta signature scheme, re-exported

GRAPH_VERSION = os.getenv("JAVIS_MESSENGER_GRAPH_VERSION", os.getenv("JAVIS_WHATSAPP_GRAPH_VERSION", "v23.0"))
GRAPH = f"https://graph.facebook.com/{GRAPH_VERSION}"

MAX_MSG = bot_split.CHANNELS["messenger"].max_len   # Messenger allows 2000; keep a margin for multi-byte counting
MAX_DEDUPE = 4000
MAX_DOWNLOAD_MB = 20
TYPING_EVERY = 15.0          # typing_on lasts about 20 s or until the next message
SUBSCRIBED_FIELDS = "messages,messaging_postbacks"
# Ad clicks and m.me links opening an EXISTING chat (2026-11-20). Same permission as messages, but tried with a fallback
# like the other optional fields so an older setup never loses messages over it.
REFERRAL_FIELD = "messaging_referrals"
RETRY_CODES = (613, 1200)     # rate limit, temporary send failure: Meta did not send, a retry cannot double it
RETRIES = 2
# Several photos in one message (`send_images`). Meta takes images only, at most 30 at once, in a Page's private chat.
MIN_ALBUM, MAX_ALBUM = 2, 30
ALBUM_UPLOADS = 4             # photos of one album uploaded at the same time: the customer sees nothing until all are up
# A refused album is sent again photo by photo, except when Meta's answer is about the chat, the app or the token (each
# photo would be refused too) or leaves open whether the message went out (1 and 2: a passing error on Meta's side).
ALBUM_NO_FALLBACK = (1, 2, 4, 10, 17, 32, 190, 200, 230, 368, 551, 613, 1200, 80006)
MAX_REFERRALS = 2000
# The thumbs-up "like" button sends one of these sticker ids (small, medium, large).
LIKE_STICKERS = {"369239263222822", "369239343222814", "369239383222810"}
# What the Page itself sends (a staff member in the Page inbox) comes back as an echo (2026-11-18): optional like `feed`,
# so a setup without it still counts as receiving messages, it only misses the staff's files.
ECHO_FIELD = "message_echoes"
# Written on every message the bot sends; Meta returns it on the echo, so the bot's own sends are told from a person's.
ECHO_TAG = "javis"
CHANNEL = "messenger"
FEED_FIELD = "feed"           # Page comments (0.434.0); optional, the bot works without it
COMMENT_PREFIX = "cmt:"       # conversation id of a comment thread: cmt:<top-level comment id>
IG_PREFIX = "ig:"             # Instagram direct message: ig:<Instagram-scoped user id> (0.447.0)
IG_COMMENT_PREFIX = "igc:"    # Instagram comment thread: igc:<top-level comment id>
IG_OBJECT = "instagram"
IG_COMMENT_FIELD = "comments"
IG_WEBHOOK_FIELDS = "messages,messaging_postbacks,comments"
COMMENT_MODES = ("off", "inbox", "reply")
COMMENT_MODE_DEFAULT = "inbox"
MAX_COMMENT = 7900            # a comment takes 8000 characters
# The post a comment thread sits under, shown as a card at the top of the thread (2026-11-24, as Pancake does).
POST_FIELDS = "message,permalink_url,full_picture,attachments{title,description}"
IG_MEDIA_FIELDS = "media{id,caption,permalink,media_url,thumbnail_url,media_type}"
POST_CARD_TTL = 3 * 86400     # Meta's image links expire after a few days: an older card is read again
MAX_POST_TEXT = 500
MAX_POSTS = 500
NAME_RETRY_S = 600            # a sender whose name lookup failed is looked up again after 10 minutes, not per message
MAX_NAMES = 2000
BACKFILL_PAUSE_S = 0.2       # between two name lookups of the start-up backfill
# Customers' messages that never arrive (field report 25/11/2026), see `DeliveryWatch`.
DELIVERY_WINDOW_S = 24 * 3600     # how far back the watch looks
DELIVERY_MIN_SILENT = 3           # distinct people the Page wrote to whose messages never arrived
DELIVERY_QUIET_S = 12 * 3600      # no message in at all for this long, while the Page keeps writing
DELIVERY_CHECK_EVERY_S = 600      # the inbox is asked at most this often
DELIVERY_MAX_CONFIRM = 20         # people checked against the inbox in one go, newest first
DELIVERY_MAX_IDS = 2000
# Issue #2172: when another app or the Page inbox holds a chat (handover protocol, Conversation Routing), Meta sends the
# customer's messages only as `standby` events. Javis files them in the inbox and the bot stays out: it does not own
# the chat. Optional like `feed`.
STANDBY_FIELD = "standby"
# A webhook delivered this long after the customer wrote (Meta retrying after Javis was down) is filed, not answered:
# staff may have handled it meanwhile, and a reply hours late reads as a bot gone wrong.
LATE_REPLY_S = 3600
LATE_MAX_S = 7 * 86400        # an older `timestamp` is no real delivery time (a broken clock or value): judged fresh
START_RETRY_S = (30, 60, 120, 300, 600)   # Meta unreachable at start: try again, never stay deaf until a restart
# How far this server's clock is from Meta's (follow-up to issue #2172), read from the `Date` header of Graph answers.
CLOCK_SAMPLES = 5             # the median of the latest answers: one slow answer does not move it
CLOCK_FRESH_S = 900           # an older reading is taken again before a message is judged late
CLOCK_WARN_S = 300            # the bot card asks the owner to turn on time sync past this

# page_id -> MessengerBot currently running for it.
_REGISTRY: dict = {}
# page_id -> MessengerBot switched on but not running yet: its start check failed and it is trying again (issue #2268).
# Meta keeps delivering that Page's webhooks meanwhile; they are filed in the inbox instead of dropped.
_WAITING: dict = {}


class MetaClock:
    """This server's clock minus Meta's, measured from the `Date` header of the bot's own Graph answers. One for the
    process: every Page shares this server's clock and Meta's. A Meta event's `timestamp` is on Meta's clock, so a
    server clock an hour fast made every customer message look an hour late and the bot stopped answering. Readings
    are timed with `time.monotonic`, which a clock being set does not move. Never raises."""

    def __init__(self):
        self.samples = deque(maxlen=CLOCK_SAMPLES)     # (monotonic time, offset in seconds)

    def note(self, response, now=None) -> None:
        """Record one Graph answer. One with no readable `Date` changes nothing."""
        try:
            meta = parsedate_to_datetime(str(response.headers.get("date") or "")).timestamp()
            now = time.time() if now is None else float(now)
            self.samples.append((time.monotonic(), now - meta))
        except Exception:  # noqa: BLE001 - no header, a fake answer in a test, an unreadable date
            pass

    def offset(self) -> float:
        """Seconds this server's clock runs ahead of Meta's (negative: behind), 0 before any reading."""
        if not self.samples:
            return 0.0
        vals = sorted(v for _t, v in self.samples)
        mid = len(vals) // 2
        return vals[mid] if len(vals) % 2 else (vals[mid - 1] + vals[mid]) / 2

    def fresh(self) -> bool:
        return bool(self.samples) and time.monotonic() - self.samples[-1][0] < CLOCK_FRESH_S

    def warning(self) -> str:
        """The bot card's note when the server clock is off by more than CLOCK_WARN_S, else ""."""
        off = self.offset()
        if abs(off) <= CLOCK_WARN_S:
            return ""
        mins = round(abs(off) / 60)
        vi_n, en_n = (f"{mins} phút", f"{mins} minutes") if mins < 120 else (f"{round(mins / 60)} tiếng",
                                                                             f"{round(mins / 60)} hours")
        return localefmt.chu(
            f"Đồng hồ máy chủ đang {'nhanh' if off > 0 else 'chậm'} hơn giờ của Meta khoảng {vi_n}. Javis đã tự bù "
            "để bot vẫn trả lời khách, nhưng giờ trong Hộp thư và lịch nhắc có thể lệch: hãy bật tự đồng bộ giờ "
            "(NTP) trên máy chủ.",
            f"The server clock is about {en_n} {'ahead of' if off > 0 else 'behind'} Meta's. Javis makes up for it "
            "so the bot still answers customers, but times in the inbox and reminders may be off: turn on automatic "
            "time sync (NTP) on the server.")


META_CLOCK = MetaClock()


class DeliveryWatch:
    """Notices a Meta app that delivers only some people's messages (field report 25/11/2026). In memory, one per Page.

    Without Advanced Access for `pages_messaging`, Meta sends the webhook only the Page's own messages (echoes) and
    messages from people with a role on the app or the Page. Ordinary customers write, the Page's automatic replies
    and staff answer them, and Javis never hears the customers: the card stays green and the owner's own test
    messages are answered, so nobody noticed for a day.

    The pattern, over the last 24 hours: the Page wrote to at least `DELIVERY_MIN_SILENT` people whose messages never
    arrived, they are at least as many as the people it wrote to who were heard, and messages still arrive from
    someone else (people with a role), or none at all arrived for `DELIVERY_QUIET_S` while the Page kept writing.
    A private reply to a comment goes to someone who never wrote, so its recipient does not count (`exempt`).
    The warning ends when someone who was not writing in when it was set sends a message. Never raises."""

    def __init__(self, now=None):
        self.started = time.time() if now is None else float(now)
        self.sent_at: dict = {}         # PSID -> last time the Page wrote to that person
        self.inbound_at: dict = {}      # PSID -> last time that person's message arrived
        self.exempt_at: dict = {}       # PSID -> last private reply to that person's comment
        self.warned = False
        self.known_senders: set = set()  # who was writing in when the warning was set: they do not end it

    @staticmethod
    def _now(now) -> float:
        return time.time() if now is None else float(now)

    def _prune(self, now: float) -> None:
        cut = now - DELIVERY_WINDOW_S
        for seen in (self.sent_at, self.inbound_at, self.exempt_at):
            for k in [k for k, t in seen.items() if t < cut]:
                del seen[k]
            if len(seen) > DELIVERY_MAX_IDS:
                for k in sorted(seen, key=seen.get)[:len(seen) - DELIVERY_MAX_IDS]:
                    del seen[k]

    def sent(self, psid, now=None) -> None:
        psid = str(psid or "")
        if not psid or psid in self.exempt_at:
            return
        now = self._now(now)
        self.sent_at[psid] = now
        if len(self.sent_at) > DELIVERY_MAX_IDS:
            self._prune(now)

    def exempt(self, psid, now=None) -> None:
        psid = str(psid or "")
        if psid:
            self.exempt_at[psid] = self._now(now)
            self.sent_at.pop(psid, None)     # its echo may have come back before the send call returned

    def inbound(self, psid, now=None) -> bool:
        """A message from `psid` arrived. True when it ends the warning."""
        psid = str(psid or "")
        if not psid:
            return False
        now = self._now(now)
        self.inbound_at[psid] = now
        if len(self.inbound_at) > DELIVERY_MAX_IDS:
            self._prune(now)
        if self.warned and psid not in self.known_senders:
            # An ordinary customer got through. Start over: only what the Page sends from now on counts again.
            self.warned, self.known_senders = False, set()
            self.sent_at.clear()
            return True
        return False

    def suspects(self, now=None) -> list:
        """The people the Page wrote to whose messages never arrived, newest first, when the pattern holds; else []."""
        now = self._now(now)
        self._prune(now)
        silent = sorted((p for p in self.sent_at if p not in self.inbound_at), key=self.sent_at.get, reverse=True)
        heard = len(self.sent_at) - len(silent)
        if len(silent) < DELIVERY_MIN_SILENT or len(silent) < heard:
            return []
        if self.inbound_at:
            return silent
        # Nothing in for the whole window (or since the watch started), and the Page still writes.
        if now - self.started >= DELIVERY_QUIET_S and now - max(self.sent_at.values()) < DELIVERY_QUIET_S:
            return silent
        return []

    def warn(self) -> None:
        self.warned, self.known_senders = True, set(self.inbound_at)


def split_credentials(raw) -> dict:
    """"<page id> <page access token> <app secret>" in any order -> dict.

    One string because the channel-account store keeps one encrypted secret per account. The
    parts are told apart by shape: the Page id is all digits, the app secret is 32 hex
    characters, the access token is the long remaining one (EAA...).
    """
    out = {"page_id": "", "access_token": "", "app_secret": ""}
    for part in re.split(r"[\s,;|]+", str(raw or "").strip()):
        if not part:
            continue
        if re.fullmatch(r"\d{5,25}", part):
            out["page_id"] = part
        elif re.fullmatch(r"[0-9a-fA-F]{32}", part):
            out["app_secret"] = part
        elif len(part) > 40:
            out["access_token"] = part
    return out


def md_to_plain(text: str) -> str:
    """Markdown -> plain text Messenger shows as written. Code fences lose their markers only."""
    t = str(text or "")
    t = re.sub(r"```[a-zA-Z0-9_-]*\n?(.*?)```", r"\1", t, flags=re.S)
    t = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", r"\1", t)
    t = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r"\1 (\2)", t)
    t = re.sub(r"^#{1,6}\s+(.+?)\s*#*$", r"\1", t, flags=re.M)
    t = re.sub(r"\*\*(.+?)\*\*", r"\1", t)
    t = re.sub(r"__(.+?)__", r"\1", t)
    t = re.sub(r"~~(.+?)~~", r"\1", t)
    t = re.sub(r"(?<![\w*])\*(?!\s)([^*\n]+?)(?<!\s)\*(?![\w*])", r"\1", t)
    t = re.sub(r"`([^`\n]+)`", r"\1", t)
    t = re.sub(r"^(\s*)[-*]\s+", r"\1• ", t, flags=re.M)
    return t


def _chunks(text: str, size: int = MAX_MSG) -> list:
    text = str(text or "")
    if len(text) <= size:
        return [text]
    out = []
    while len(text) > size:
        cut = text.rfind("\n", 0, size)
        if cut < size // 2:
            cut = text.rfind(" ", 0, size)
        if cut < size // 2:
            cut = size
        out.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    if text.strip():
        out.append(text)
    return out


def profile_name(d: dict) -> str:
    """The name in a User Profile API answer: `name`, else `@username` (Instagram), else first and last name."""
    d = d if isinstance(d, dict) else {}
    return str(d.get("name") or (d.get("username") and "@" + str(d.get("username")))
               or " ".join(str(x) for x in (d.get("first_name"), d.get("last_name")) if x) or "").strip()


def participant_name(conversations: dict, psid: str) -> str:
    """The name of participant `psid` in a `/<page>/conversations?fields=participants` answer, or ""."""
    for conv in (conversations if isinstance(conversations, dict) else {}).get("data") or []:
        for p in ((conv or {}).get("participants") or {}).get("data") or []:
            if str((p or {}).get("id") or "") == str(psid):
                return str(p.get("name") or "").strip()
    return ""


def is_ad_referral(ref: dict) -> bool:
    """A click-to-Messenger ad, as opposed to an m.me link or the website chat box."""
    ref = ref if isinstance(ref, dict) else {}
    return str(ref.get("source") or "").upper() == "ADS" or bool(ref.get("ad_id"))


def ad_post_id(ref: dict, page_id: str = "") -> str:
    """The Page post behind a click-to-Messenger ad, as Graph reads it (`<page id>_<post id>`), or "".
    Meta sends `ads_context_data.post_id` sometimes bare, sometimes already prefixed with the Page id."""
    ctx = (ref if isinstance(ref, dict) else {}).get("ads_context_data") or {}
    pid = str(ctx.get("post_id") or "").strip()
    if not re.fullmatch(r"\d+(?:_\d+)?", pid):
        return ""
    if "_" in pid or not str(page_id or "").isdigit():
        return pid
    return f"{page_id}_{pid}"


def ad_card_of(ref: dict, post: dict = None, page_id: str = "") -> dict:
    """The ad a customer tapped to open the chat (2026-11-29, as Pancake shows it): {ad_id, title, id, url, text, image,
    ref, at}, missing parts left out, or {} when `ref` is not an ad.

    `title` is the ad's name in Ads Manager (often a generic "Quảng cáo Lượt tương tác mới"), which says nothing about
    the product; the post (`post`, a `post_card_of` answer) carries the words and picture the customer saw. When the post
    could not be read, the picture Meta sent with the referral and a link built from the post id stand in for it."""
    if not is_ad_referral(ref):
        return {}
    ctx = ref.get("ads_context_data") or {}
    post = post if isinstance(post, dict) else {}
    pid = str(post.get("id") or "") or ad_post_id(ref, page_id)
    url = str(post.get("url") or "") or (f"https://www.facebook.com/{pid}" if pid else "")
    image = str(post.get("image") or "") or str(ctx.get("photo_url") or "")
    card = {"ad_id": str(ref.get("ad_id") or ""), "title": re.sub(r"\s+", " ", str(ctx.get("ad_title") or "")).strip()[:200],
            "id": pid, "url": url if url.startswith("https://") else "", "text": str(post.get("text") or ""),
            "image": image if image.startswith("https://") else "", "ref": str(ref.get("ref") or "").strip()[:100]}
    card = {k: v for k, v in card.items() if v}
    if not card:
        return {}
    card["at"] = time.time()
    return card


def referral_note(ref: dict, card: dict = None) -> str:
    """Where the person came from, in one line for the model, or "" (2026-11-20).

    `source` ADS: a click-to-Messenger ad (`ads_context_data.ad_title`, plus the words of the ad's post from `card`,
    see `ad_card_of`); SHORTLINK: an m.me link, whose `ref` the shop chose (e.g. "sale-11"); CUSTOMER_CHAT_PLUGIN:
    the chat box on a website."""
    ref = ref if isinstance(ref, dict) else {}
    if not ref:
        return ""
    src = str(ref.get("source") or "").upper()
    ctx = ref.get("ads_context_data") or {}
    title = str(ctx.get("ad_title") or "").strip()
    tag = str(ref.get("ref") or "").strip()
    if is_ad_referral(ref):
        what = localefmt.chu("[Khách nhắn tới từ quảng cáo", "[The customer came from an ad")
        what += f": {title}" if title else ""
        what += f" (ref {tag})" if tag else ""
        if ctx.get("product_id"):
            what += localefmt.chu(f", sản phẩm {ctx['product_id']}", f", product {ctx['product_id']}")
        post = str((card or {}).get("text") or "").strip()
        if post:
            what += localefmt.chu(f'. Nội dung bài quảng cáo: "{post[:300]}"', f'. The ad post says: "{post[:300]}"')
        return what + "]"
    if src == "CUSTOMER_CHAT_PLUGIN":
        return localefmt.chu("[Khách nhắn từ khung chat trên website", "[The customer wrote from the chat box on the website") + \
            (f" (ref {tag})" if tag else "") + "]"
    if tag:
        return localefmt.chu(f"[Khách mở chat qua link m.me có mã: {tag}]", f"[The customer opened the chat from an m.me link with ref: {tag}]")
    return ""


def registered() -> dict:
    return dict(_REGISTRY)


def is_comment_chat(chat) -> bool:
    """A public comment thread, on Facebook (`cmt:`) or Instagram (`igc:`)."""
    c = str(chat or "")
    return c.startswith(COMMENT_PREFIX) or c.startswith(IG_COMMENT_PREFIX)


def is_instagram_chat(chat) -> bool:
    c = str(chat or "")
    return c.startswith(IG_PREFIX) or c.startswith(IG_COMMENT_PREFIX)


def photo_type(path) -> str:
    """The image MIME type of a file by its name, "" when it is not a photo."""
    mime = mimetypes.guess_type(Path(str(path)).name)[0] or ""
    return mime if mime.startswith("image/") else ""


def is_photo(path) -> bool:
    return bool(photo_type(path))


def album_groups(files, chat) -> list:
    """The files of one answer grouped the way Messenger can send them: photos that follow each other together, at most
    MAX_ALBUM a group, everything else alone. Only a Page's private chat takes an album."""
    album = not (is_comment_chat(chat) or is_instagram_chat(chat))
    groups, open_group = [], False
    for f in files or []:
        photo = album and is_photo(bot_images.path_and_caption(f)[0])
        if photo and open_group and len(groups[-1]) < MAX_ALBUM:
            groups[-1].append(f)
        else:
            groups.append([f])
        open_group = photo
    return groups


def album_refused(result: dict) -> bool:
    """True when Meta turned the album itself down, so nothing went out and single photos may still pass."""
    if result.get("net_error"):
        return False
    try:
        code = int(result.get("code"))
    except (TypeError, ValueError):
        return False
    return code == 100 or (code not in ALBUM_NO_FALLBACK and 400 <= int(result.get("status") or 0) < 500)


def raw_chat_id(chat) -> str:
    """The id Meta knows for a conversation id: the user id or the top-level comment id, prefix removed."""
    c = str(chat or "")
    for p in (IG_COMMENT_PREFIX, IG_PREFIX, COMMENT_PREFIX):
        if c.startswith(p):
            return c[len(p):]
    return c


def ig_comment_event(value: dict, ig_id: str):
    """One Instagram `comments` change -> the new comment it carries, or None (0.447.0).

    The account's own comments (every reply Javis sends) are skipped. A reply under a comment joins the
    top-level comment's thread (`parent_id`)."""
    v = value or {}
    cid = str(v.get("id") or "")
    if not cid:
        return None
    who = v.get("from") or {}
    from_id = str(who.get("id") or "")
    if from_id and from_id == str(ig_id):
        return None
    media = v.get("media") or {}
    parent = str(v.get("parent_id") or "")
    return {"comment_id": cid, "root_id": parent or cid, "post_id": str(media.get("id") or ""), "from_id": from_id,
            "from_name": str(who.get("username") or ""), "message": str(v.get("text") or "").strip(),
            "photo": "", "video": "", "permalink": "", "instagram": True}


def is_top_level_comment(parent_id: str, post_id: str) -> bool:
    """True when a Page comment sits directly under the post, False when it answers another comment.

    Meta does not always send the post's own id as `parent_id`. On a photo post (issue #2104) a top-level comment
    `<object>_<n>` came with `parent_id` `<photo>_<object>` and `post_id` `<page>_<object>`: same object after the
    `_`, different prefix. The plain `parent == post_id` test took it for a reply to a comment with that id, so the
    bot's answer became a new comment on the photo instead of a reply under the customer's, and every commenter on
    the photo shared one inbox thread. A reply has the parent comment's id there, whose part after the `_` is that
    comment's number, never the post's object id."""
    if not parent_id or parent_id == post_id:
        return True
    tail = parent_id.rsplit("_", 1)[-1]
    post_object = post_id.rsplit("_", 1)[-1]
    return bool(tail) and tail == post_object


def comment_event(value: dict, page_id: str):
    """One `feed` change -> the new comment it carries, or None.

    Only new comments count (`item` comment, `verb` add); edits, removals, reactions and posts are
    skipped, and so are the Page's own comments, which include every reply Javis sends. A reply
    under a reply still belongs to the top-level comment: `parent_id` is the post (on a photo post the
    photo, same object id, `is_top_level_comment`) for a top-level comment and the parent comment id
    otherwise."""
    v = value or {}
    if v.get("item") != "comment" or v.get("verb") != "add":
        return None
    cid = str(v.get("comment_id") or "")
    if not cid:
        return None
    who = v.get("from") or {}
    from_id = str(who.get("id") or "")
    if from_id and from_id == str(page_id):
        return None
    post_id = str(v.get("post_id") or "")
    parent = str(v.get("parent_id") or "")
    root = cid if is_top_level_comment(parent, post_id) else parent
    return {"comment_id": cid, "root_id": root, "post_id": post_id, "from_id": from_id,
            "from_name": str(who.get("name") or ""), "message": str(v.get("message") or "").strip(),
            "photo": str(v.get("photo") or ""), "video": str(v.get("video") or ""),
            "permalink": str((v.get("post") or {}).get("permalink_url") or "")}


def comment_note(post: str = "", instagram: bool = False, private_reply: bool = False) -> str:
    """What the model is told before answering a comment: it is public, and whether it may message the person privately.

    2026-11-30: a bot could tell a commenter it had sent them details on Messenger, although it had no way to send a
    private message: the customer waits for nothing and the owner cannot tell whether anything went out. Without
    `private_reply` the note forbids that claim. With it (the Page allows its bot private replies, see
    `bot_private_reply`), the note says how to send one, and the claim is allowed only alongside it. Model prompt:
    English, one version for every language (docs/quy-uoc-dev.md)."""
    post = str(post or "").strip()
    where = "the Instagram account" if instagram else "the Page"
    if private_reply:
        import bot_private_reply
        private = " " + bot_private_reply.prompt_note(instagram)
    else:
        private = (" You cannot send them a private message from here, so never say you have messaged, inboxed or "
                   "sent them anything privately.")
    return ("[This is a PUBLIC COMMENT under " + ("an Instagram post" if instagram else "a post of the Facebook Page")
            + (f' (post: "{post[:300]}")' if post else "")
            + ". Your answer appears publicly right under this comment, for anyone to read: keep it short and polite, "
              "and never write the customer's phone number, address or other private details. To talk privately, invite "
              f"the customer to message {where}." + private + "]")


def private_reply_note(name: str = "", instagram: bool = False) -> str:
    """What the model is told before writing the private message to a commenter (Meta's Private Reply, 2026-11-30):
    the opposite of `comment_note`, so it does not answer like a public comment. Model prompt, so Vietnamese only."""
    who = " ".join(str(name or "").split())[:60] or "người bình luận"
    return ("[Đây là TIN NHẮN RIÊNG từ " + ("tài khoản Instagram" if instagram else "Page") + " gửi qua "
            + ("tin nhắn Instagram" if instagram else "Messenger") + f" tới {who}, người vừa bình luận dưới bài viết "
            "(bình luận ở dưới). Chỉ người đó đọc được, không phải trả lời công khai: viết như tin mở đầu cuộc trò "
            "chuyện riêng, nhắc tới bình luận của họ, đưa thông tin họ cần; đừng mời họ nhắn tin cho Page vì đây "
            "chính là tin nhắn đó.]")


def post_id_of_comment(comment_id: str, page_id: str) -> str:
    """The post a Page comment sits under, from the comment id alone: a comment on a Page post is `<post>_<comment>`
    and the post's full id is `<page id>_<post>`. Empty when the id has another shape."""
    parts = str(comment_id or "").split("_")
    if len(parts) != 2 or not all(x.isdigit() for x in parts) or not str(page_id or "").isdigit():
        return ""
    return f"{page_id}_{parts[0]}"


def post_card_of(d: dict, instagram: bool = False) -> dict:
    """A Graph post (Facebook) or media (Instagram) -> {id, url, text, image}, missing parts left out.
    A post with no words of its own (a shared link, a video) takes the title or description of its attachment."""
    d = d if isinstance(d, dict) else {}
    if instagram:
        video = str(d.get("media_type") or "").upper() == "VIDEO"
        text, url = d.get("caption"), d.get("permalink")
        image = d.get("thumbnail_url") if video else (d.get("media_url") or d.get("thumbnail_url"))
    else:
        text, url, image = d.get("message"), d.get("permalink_url"), d.get("full_picture")
        if not str(text or "").strip():
            att = ((d.get("attachments") or {}).get("data") or [{}])[0] or {}
            text = att.get("title") or att.get("description") or ""
    text = re.sub(r"\s+", " ", str(text or "")).strip()[:MAX_POST_TEXT]
    out = {"id": str(d.get("id") or ""), "url": str(url or ""), "text": text, "image": str(image or "")}
    return {k: v for k, v in out.items() if v}


def comment_mode(account_id: str) -> str:
    """The comment mode of a Messenger account, from its meta. Unknown or missing -> the default."""
    try:
        import channel_accounts
        a = channel_accounts.get_account(str(account_id or "")) or {}
        m = str((a.get("meta") or {}).get("comments") or "").strip()
    except Exception:
        m = ""
    return m if m in COMMENT_MODES else COMMENT_MODE_DEFAULT


# Set by `main` at start: how a channel tells the owner something (the bell, the inbox and the owner's Telegram).
# None in tests and stand-alone runs: nothing is told, the failure is still logged.
NOTIFY_OWNER = None
_OWNER_NOTES: set = set()     # notices in flight, held so the loop does not drop them


def private_reply_already_sent(r: dict) -> bool:
    """Meta refused a private reply because the comment already has its one: 10900, or (seen on Instagram) code -1
    with an "already replied" message in the account's language."""
    r = r if isinstance(r, dict) else {}
    err = str(r.get("error") or "").casefold()
    return (str(r.get("code") or "").strip() == "10900" or "already replied" in err or "already been replied" in err
            or "đã phản hồi" in err)


def private_reply_failed_notice(name: str, instagram: bool, page: str, error: str) -> str:
    """What the owner is told when a bot's private message to a commenter did not go out."""
    who = " ".join(str(name or "").split())[:60]
    where = ("Instagram" if instagram else "Facebook") + (f", {page}" if page else "")
    err = " ".join(str(error or "").split())[:200]
    return localefmt.chu(
        f"Bot chưa gửi được tin nhắn riêng cho {who or 'người bình luận'} dưới bình luận ({where}). Lỗi Meta: "
        f"{err or 'không rõ'}. Mở Hộp thư để nhắn riêng bằng tay nếu cần.",
        f"The bot could not send its private message to {who or 'the commenter'} under a comment ({where}). Meta "
        f"said: {err or 'unknown'}. Open the inbox to message them yourself if needed.")


def private_reply_on(account_id: str) -> bool:
    """Whether a Messenger account lets its bot send a commenter one private message (`bot_private_reply`).
    Off unless the owner turned it on for this Page."""
    try:
        import channel_accounts
        m = (channel_accounts.get_account(str(account_id or "")) or {}).get("meta") or {}
    except Exception:
        m = {}
    return str(m.get("private_reply") or "").strip().lower() == "on"


def record_private_reply(account_id: str, chat: str, comment_id: str, text: str, sent: dict,
                         instagram: bool = False, name: str = "") -> int:
    """Record a bot's private reply to a comment in the inbox; return the private chat's conversation id (0 if none).

    Same records as the owner's "Message privately" (routes/conversations.py): the message in the private chat it
    opens (an Instagram one carries the `ig:` id its answer will come with), and `private_sent` / `private_dm` on the
    comment. The private chat keeps the bot's mode, so the bot answers when the person writes back."""
    import conversations
    comment = conversations.tin_theo_id(CHANNEL, account_id, chat, comment_id)
    thread = conversations.chi_tiet(int(comment.get("conversation_id") or 0)) if comment else None
    thread = thread or {}
    psid = str((sent or {}).get("recipient_id") or "")
    dm_id = 0
    if psid:
        if instagram:
            psid = "ig:" + psid
        d = conversations.ghi_su_kien({
            "channel": CHANNEL, "account_id": account_id, "account_name": thread.get("account_name") or "",
            "bot_id": thread.get("bot_id") or "", "sender_type": "ai", "sender_name": thread.get("account_name") or "",
            "message_type": "text", "text": text, "external_chat_id": psid, "chat_type": "private",
            "chat_title": str(comment.get("sender_name") or name or thread.get("customer_name") or ""),
            "external_message_id": str((sent or {}).get("message_id") or ""),
            "metadata": {"from_comment": comment_id, "from_comment_text": str(comment.get("text") or "")[:300],
                         "from_comment_chat": int(thread.get("id") or 0) or None}}, dem_chua_doc=False)
        dm_id = int((d or {}).get("conversation_id") or 0)
    if comment.get("id"):
        conversations.set_message_meta(int(comment["id"]), {"private_sent": True, "private_dm": dm_id or None})
    return dm_id


def instagram_of(account_id: str) -> dict:
    """The Instagram account linked to a Messenger account, from its meta: {"id", "username", "on"}."""
    try:
        import channel_accounts
        m = (channel_accounts.get_account(str(account_id or "")) or {}).get("meta") or {}
    except Exception:
        m = {}
    ig = str(m.get("ig_id") or "")
    return {"id": ig, "username": str(m.get("ig_username") or ""), "on": bool(ig) and m.get("instagram") != "off"}


async def handle_webhook(payload: dict) -> int:
    """Route a verified webhook payload to the bots it is for. Returns how many events were
    handed over. Reads and deliveries are skipped. Echoes (the Page's own outgoing messages) and `standby` events
    (chats another app holds) are handed over too, to be filed without a bot answer."""
    obj = (payload or {}).get("object")
    if obj == IG_OBJECT:
        return _handle_instagram(payload)
    if obj not in (None, "page"):
        return 0
    n = 0
    for entry in (payload or {}).get("entry") or []:
        pid = str(entry.get("id") or "")
        bot = _REGISTRY.get(pid)
        events = entry.get("messaging") or []
        standby = entry.get("standby") or []       # chats another app or the Page inbox holds (STANDBY_FIELD)
        changes = [c for c in (entry.get("changes") or []) if (c or {}).get("field") == FEED_FIELD]
        if not bot and _WAITING.get(pid) is not None:
            # Issue #2268: the Page's bot is on but its start check keeps failing. Its customers' messages go to the
            # inbox, unanswered, instead of being lost until the check passes.
            n += _file_while_waiting(_WAITING[pid], events + standby)
            continue
        if not bot:
            if events or standby:
                print(f"[messenger] event for Page {pid} but no bot runs for it", file=sys.stderr)
            continue
        for ch in changes:
            com = comment_event(ch.get("value") or {}, pid)
            if com:
                asyncio.create_task(bot._safe_comment(com))
                n += 1
        for ev, held in [(e, False) for e in events] + [(e, True) for e in standby]:
            msg = ev.get("message") or {}
            if msg.get("is_echo"):
                # The Page's own message: a staff member answering in the Page inbox, or the bot's own send.
                asyncio.create_task(bot._safe_staff(ev))
                n += 1
                continue
            if not msg and not ev.get("postback"):
                if ev.get("referral") and not held:
                    bot._remember_referral(ev)    # chat opened from an ad or m.me link, nothing typed yet
                continue
            asyncio.create_task(bot._safe_event(ev, standby=True) if held else bot._safe_event(ev))
            n += 1
    return n


def _file_while_waiting(bot, events) -> int:
    """Hand a not-yet-running bot (`_WAITING`) its Page's messages to file without an answer, and the Page's own sends
    (a staff member in the Page inbox). Returns how many were handed over."""
    n = 0
    for ev in events:
        msg = ev.get("message") or {}
        if msg.get("is_echo"):
            asyncio.create_task(bot._safe_staff(ev))
        elif msg or ev.get("postback"):
            asyncio.create_task(bot._safe_event(ev, filed_only=True))
        else:
            continue
        n += 1
    return n


def _handle_instagram(payload: dict) -> int:
    """`object: "instagram"`: each entry is one Instagram account, served by the bot of its linked Page."""
    n = 0
    for entry in (payload or {}).get("entry") or []:
        ig = str(entry.get("id") or "")
        bot = _IG_REGISTRY.get(ig)
        if not bot:
            if entry.get("messaging") or entry.get("changes"):
                print(f"[messenger] Instagram event for {ig} but no bot runs for it", file=sys.stderr)
            continue
        for ch in entry.get("changes") or []:
            if (ch or {}).get("field") != IG_COMMENT_FIELD:
                continue
            com = ig_comment_event(ch.get("value") or {}, ig)
            if com:
                asyncio.create_task(bot._safe_comment(com))
                n += 1
        for ev in entry.get("messaging") or []:
            msg = ev.get("message") or {}
            if msg.get("is_echo") or msg.get("is_deleted"):
                continue
            if not msg and not ev.get("postback"):
                if ev.get("referral"):
                    bot._remember_referral(ev)
                continue
            asyncio.create_task(bot._safe_event(ev, instagram=True))
            n += 1
    return n


# Instagram account id -> the MessengerBot of its linked Page (0.447.0).
_IG_REGISTRY: dict = {}


class MessengerBot(HangLuot):
    REPORTS_DELIVERY = True         # `_send` and the file sends call `bot_delivery.note`

    def __init__(self, token, chat_id, answer_fn, command_fn=None, callback_fn=None,
                 download_dir=None, commands=None, precheck_fn=None, event_fn=None,
                 giau_trang_thai=False, stt_fn=None, **_ignored):
        creds = split_credentials(token) if not isinstance(token, dict) else dict(token)
        self.page_id = str(creds.get("page_id") or "")
        self.token = str(creds.get("access_token") or "")
        self.app_secret = str(creds.get("app_secret") or "")
        self.giau_trang_thai = bool(giau_trang_thai)
        self.chat_ids = parse_chat_ids(chat_id)
        self.commands = list(commands or [])
        self.answer_fn = answer_fn
        self.command_fn = command_fn
        self.callback_fn = None
        self.precheck_fn = precheck_fn
        self.event_fn = event_fn
        self.download_dir = download_dir
        self.stt_fn = stt_fn
        self._task = None
        self._current = {}
        self._cho = {}
        self._stop = False
        self.status = "off"
        self.last_error = ""
        self.bot_id = self.page_id
        self.bot_username = ""
        # Issue #1968: the bot's public answer under a Facebook comment names the commenter (@[PSID]). Meta renders the
        # tag only when the app has Page Mentioning; a Page where it was refused or came out as raw text stops trying.
        self.mention_ok = True
        self.loi_danh_tinh = ""
        self.doc_moi_tin_nhom = False
        self.last_inbound = 0.0
        self._seen = set()
        self._seen_order = deque()
        self._names: dict = {}
        self._name_retry: dict = {}     # PSID -> time before which a failed name lookup is not tried again
        self._avatars: dict = {}        # PSID -> profile picture link from the User Profile API (customer_avatar.py)
        self._posts: dict = {}
        self._client = None
        self.account_id = ""
        self.feed_on = False
        self.ig_id = ""
        self.ig_username = ""
        self._referrals: dict = {}      # sender id -> referral (the raw webhook dict) waiting for their first message
        self.delivery = DeliveryWatch()
        self.delivery_warning = ""
        self.standby_at = 0.0
        self.standby_warning = ""
        self._subscribe_note = ""
        self._delivery_check_at = 0.0

    # ---- Customers' messages that never arrive (25/11/2026), see `DeliveryWatch` --------
    def _show_notes(self) -> None:
        """The card's warning line (`loi_danh_tinh`): the webhook subscribe note, the delivery, standby and clock
        warnings."""
        notes = (self._subscribe_note, self.delivery_warning, self.standby_warning, META_CLOCK.warning())
        self.loi_danh_tinh = " ".join(x for x in notes if x)

    def _note_sent(self, psid) -> None:
        """The Page wrote to `psid` (an echo, a staff answer, a bot send). Starts the inbox check when it is due.
        Only for a dedicated bot (`account_id`): the owner's own Messenger channel has no customers to miss."""
        if not self.account_id:
            return
        try:
            now = time.time()
            self.delivery.sent(psid, now)
            if self.delivery.warned or now < self._delivery_check_at or not self.delivery.suspects(now):
                return
            self._delivery_check_at = now + DELIVERY_CHECK_EVERY_S
            asyncio.get_running_loop().create_task(self._check_delivery())
        except Exception as e:  # noqa: BLE001 - a warning is never worth a lost message
            print(f"[messenger delivery] {type(e).__name__}: {e}", file=sys.stderr)

    def _note_inbound(self, psid) -> None:
        if not self.account_id:
            return
        try:
            if self.delivery.inbound(psid) and self.delivery_warning:
                self.delivery_warning = ""
                self._show_notes()
                print(f"[messenger] a customer's message reached Page {self.page_id}: delivery warning cleared",
                      file=sys.stderr)
        except Exception as e:  # noqa: BLE001
            print(f"[messenger delivery] {type(e).__name__}: {e}", file=sys.stderr)

    def _never_heard(self, people: list) -> list:
        """Of `people`, those with no customer message ever stored in the inbox. A restart empties the watch, so the
        inbox is what tells a customer who wrote before it from one whose messages never arrived."""
        import conversations
        return [p for p in people if conversations.last_customer_message_at(CHANNEL, self.account_id, p) is None]

    async def _check_delivery(self, now=None) -> bool:
        """Set the delivery warning when the pattern holds and the inbox agrees. True when it was set. Never raises."""
        try:
            now = time.time() if now is None else now
            people = self.delivery.suspects(now)
            if not people or self.delivery.warned:
                return False
            silent = await asyncio.to_thread(self._never_heard, people[:DELIVERY_MAX_CONFIRM])
            silent = [p for p in silent if p not in self.delivery.inbound_at]     # one may have written meanwhile
            if len(silent) < DELIVERY_MIN_SILENT or self.delivery.warned:
                return False
            self.delivery.warn()
            n = len(silent)
            self.delivery_warning = localefmt.chu(
                f"Trong 24 giờ qua Page đã nhắn cho {n} người mà Javis chưa nhận được tin nào của họ. Có thể Meta chỉ "
                "chuyển tin của người có vai trò trong app hoặc Page: xin quyền nâng cao (Advanced Access) cho "
                "pages_messaging, xem hướng dẫn Messenger phần 5.3.",
                f"In the last 24 hours the Page wrote to {n} people whose messages never reached Javis. Meta may be "
                "delivering only messages from people with a role on the app or Page: request Advanced Access for "
                "pages_messaging, see part 5.3 of the Messenger guide.")
            self._show_notes()
            print(f"[messenger] Page {self.page_id} wrote to {n} people never heard from: delivery warning set",
                  file=sys.stderr)
            return True
        except Exception as e:  # noqa: BLE001
            print(f"[messenger delivery] {type(e).__name__}: {e}", file=sys.stderr)
            return False

    def _remember_referral(self, ev):
        """Keep the raw referral: the ad's post is read when the person's message arrives, not in the webhook."""
        sender = str((ev.get("sender") or {}).get("id") or "")
        ref = ev.get("referral") or {}
        if sender and isinstance(ref, dict) and referral_note(ref):
            if len(self._referrals) > MAX_REFERRALS:
                self._referrals.clear()
            self._referrals[sender] = ref

    # ---- HTTP -------------------------------------------------------------------------
    def _params(self):
        return {"access_token": self.token}

    async def _post_json(self, client, path, payload):
        """POST to Graph. A rate limit or Meta's "temporary send failure" waits and tries again: Meta refused
        the message, so the retry cannot deliver it twice. Any other failure returns at once."""
        for attempt in range(RETRIES + 1):
            try:
                r = await client.post(f"{GRAPH}/{path}", json=payload, params=self._params())
            except Exception as e:
                error = f"{type(e).__name__}: {e}"
                return {"ok": False, "error": error, "net_error": True, "detail": error}
            META_CLOCK.note(r)
            try:
                d = r.json() or {}
            except Exception:
                d = {}
            if r.status_code < 300 and not d.get("error"):
                d["ok"] = True
                return d
            e = d.get("error") or {}
            try:
                code_i = int(e.get("code"))
            except (TypeError, ValueError):
                code_i = None
            if (r.status_code == 429 or code_i in RETRY_CODES) and attempt < RETRIES:
                await asyncio.sleep(2 * (attempt + 1))
                continue
            # A 5xx page without Meta's own error is a gateway that gave up waiting: the message may have gone through.
            return {"ok": False, "code": e.get("code") or r.status_code, "status": r.status_code,
                    **({"net_error": True} if r.status_code >= 500 and not e else {}),
                    "subcode": e.get("error_subcode"), "detail": self._meta_detail(e, r.status_code),
                    "error": _explain_error(e.get("code"), e.get("message") or f"HTTP {r.status_code}",
                                            e.get("error_subcode"))}
        return {"ok": False, "error": _explain_error(613)}

    def _meta_detail(self, e, status="") -> str:
        """Meta's own words on a refusal, for the server log (issue #2814): one code covers several causes, and only the
        subcode, the raw message and the trace id tell them apart. The Page token never appears, even when Meta quotes
        it back ("Malformed access token ...")."""
        e = e if isinstance(e, dict) else {}
        said = " ".join(f"{k}={e.get(field)}" for k, field in (
            ("code", "code"), ("subcode", "error_subcode"), ("type", "type"), ("trace", "fbtrace_id")) if e.get(field))
        text = f"HTTP {status} {said} message={str(e.get('message') or '')[:300]!r}"
        for secret in (self.token, self.app_secret):
            if secret:
                text = text.replace(str(secret), "***")
        return re.sub(r"\bEAA\w{8,}", "***", text)

    async def _comment_mention_check(self, client, comment_id, text) -> None:
        """A tagged reply Meta posted without turning `@[id]` into the name (no Page Mentioning): put the plain text back
        and stop tagging on this Page. Read failures change nothing: the reply is already out."""
        d, _why = await self._graph_read(client, str(comment_id), {"fields": "message,message_tags"})
        if d and not d.get("message_tags") and "@[" in str(d.get("message") or ""):
            self.mention_ok = False
            await self._post_json(client, str(comment_id), {"message": text})

    async def _send_one(self, client, to, text, mention=""):
        if str(to).startswith(IG_COMMENT_PREFIX):
            # Instagram takes a reply only under a top-level comment, which is what the thread id is.
            d = await self._post_json(client, f"{raw_chat_id(to)}/replies", {"message": text})
            if not d.get("ok") and str(d.get("code")) in ("10", "200"):
                d["error"] = localefmt.chu(
                    "app chưa có quyền trả lời bình luận Instagram. Đăng nhập Facebook lại ở thẻ Kết nối Meta, tick "
                    f"Instagram và cấp quyền instagram_manage_comments ({d.get('code')})",
                    "the app may not reply to Instagram comments yet. Log in with Facebook again on the Meta card, "
                    f"tick Instagram and grant instagram_manage_comments ({d.get('code')})")
            return d
        if is_comment_chat(to):
            path = f"{str(to)[len(COMMENT_PREFIX):]}/comments"
            tag = (f"@[{mention}] " if mention and str(mention).isdigit() and self.mention_ok
                   and not str(text).lstrip().startswith("@[") else "")
            d = await self._post_json(client, path, {"message": tag + text})
            if tag and d.get("ok") and d.get("id"):
                await self._comment_mention_check(client, d["id"], text)
            elif tag and not d.get("ok") and not d.get("net_error"):
                # Meta refused the tagged reply: the answer still goes out, plain, and the Page stops tagging.
                self.mention_ok = False
                d = await self._post_json(client, path, {"message": text})
            if not d.get("ok") and str(d.get("code")) in ("10", "200"):
                d["error"] = localefmt.chu(
                    "app chưa có quyền trả lời bình luận. Đăng nhập Facebook lại ở thẻ Messenger và cấp quyền "
                    f"pages_manage_engagement ({d.get('code')})",
                    "the app may not reply to comments yet. Log in with Facebook again on the Messenger card and "
                    f"grant pages_manage_engagement ({d.get('code')})")
            return d
        chat_files.remember_sent(CHANNEL, raw_chat_id(to), text)
        message = {"text": text}
        if not str(to).startswith(IG_PREFIX):
            message["metadata"] = ECHO_TAG      # Page chats only: Instagram echoes are not read
        d = await self._post_json(client, f"{self.page_id}/messages", {
            "recipient": {"id": raw_chat_id(to)}, "messaging_type": "RESPONSE", "message": message})
        chat_files.remember_id(CHANNEL, str(d.get("message_id") or "") if d.get("ok") else "")
        if d.get("ok") and not str(to).startswith(IG_PREFIX):
            self._note_sent(raw_chat_id(to))
        return d

    async def _send(self, client, chat, text, reply_markup=None, mention=""):
        if not str(text or "").strip() and self.giau_trang_thai:
            return
        text = text or localefmt.chu("(không có nội dung)", "(no content)")
        # A bot answer the Agent split into short messages (issue #1833, bot_split): one Messenger message per part, a
        # short pause between them. Each part goes through `_send_one`, which remembers it as the bot's own echo. A
        # comment thread stays one reply (the turn already joined it; this is the second lock).
        sends = bot_split.outgoing(text, bot_split.splits(CHANNEL, chat)) if self.giau_trang_thai else [text]
        first = True
        for i, part in enumerate(sends):
            if i:
                await asyncio.sleep(bot_split.PART_PAUSE_S)
            for chunk in _chunks(md_to_plain(part), MAX_COMMENT if is_comment_chat(chat) else MAX_MSG):
                # Only the first piece of a comment answer names the commenter (issue #1968).
                d = await self._send_one(client, chat, chunk, mention=mention if first else "")
                first = False
                bot_delivery.note_result(d, quiet=_about_this_person(d))
                if not d.get("ok"):
                    self.last_error = d.get("error", "")
                    print(f"[messenger send] chat {raw_chat_id(chat)}: {d.get('error')} | {d.get('detail') or ''}",
                          file=sys.stderr)
                    return

    async def send_text(self, chat, text, reply_comment=None):
        """`reply_comment` ({"id", "name"}, 2026-11-30): the owner pressed Reply on one comment of a comment thread.
        Facebook: the answer goes under that comment (a reply to a reply still lands in the same thread), and under the
        thread's top comment when Graph refuses it. Instagram only answers under the top comment, so the answer starts
        with the person's @username, which Instagram turns into a mention."""
        text = md_to_plain(str(text or "").strip())
        if not text:
            return False, "empty message"
        if not (self.token and self.page_id):
            return False, localefmt.chu("thiếu Page id hoặc Page access token Messenger",
                                        "missing the Messenger Page id or Page access token")
        target = str((reply_comment or {}).get("id") or "") if is_comment_chat(chat) else ""
        if target and str(chat).startswith(IG_COMMENT_PREFIX):
            name = str((reply_comment or {}).get("name") or "").strip().lstrip("@")
            if name and " " not in name and not text.startswith("@"):
                text = f"@{name} {text}"
            target = ""
        if target == raw_chat_id(chat):
            target = ""
        async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as client:
            for chunk in _chunks(text, MAX_COMMENT if is_comment_chat(chat) else MAX_MSG):
                d = {}
                if target:
                    d = await self._post_json(client, f"{target}/comments", {"message": chunk})
                    if not d.get("ok"):
                        print(f"[messenger] reply under comment {target} refused ({d.get('code')}), "
                              "answering under the thread", file=sys.stderr)
                if not d.get("ok"):
                    d = await self._send_one(client, chat, chunk)
                if not d.get("ok"):
                    return False, d.get("error", "")
        return True, ""

    async def send_images(self, paths, chat, ready=None):
        """Several photos in one private message: each is uploaded to Meta first, then one message carries them all.

        `fallback`: Meta refused the album and nothing reached the person, so the photos may be sent one by one. Any
        other failure may have been delivered, or would refuse a single photo as well: never sent again. `ready()` is
        asked once the uploads are done; when it says False nothing is sent (`stopped`)."""
        if not chat or is_comment_chat(chat) or is_instagram_chat(chat) or not MIN_ALBUM <= len(paths) <= MAX_ALBUM:
            return {"ok": False, "error": "invalid Messenger album"}
        if not all(is_photo(path) for path in paths):
            return {"ok": False, "error": "expected an image"}
        gate, refused = asyncio.Semaphore(ALBUM_UPLOADS), []

        async def upload(client, path) -> str:
            """The attachment id of one photo, or "" (the reason goes to `refused`). Reaches nobody yet."""
            p = Path(path)
            async with gate:
                if refused:
                    return ""
                try:
                    with p.open("rb") as photo:
                        # `is_reusable` must be true when the upload and the send are two calls (Meta, "Saving assets").
                        resp = await client.post(f"{GRAPH}/{self.page_id}/message_attachments", params=self._params(),
                            data={"message": json.dumps({"attachment": {"type": "image", "payload": {"is_reusable": True}}})},
                            files={"filedata": (p.name, photo, photo_type(p))})
                    d = resp.json()
                    if not resp.is_error and isinstance(d, dict) and d.get("attachment_id"):
                        return str(d["attachment_id"])
                    refused.append(f"{p.name}: HTTP {resp.status_code} {resp.text[:300]}")
                except (httpx.HTTPError, ValueError, OSError) as e:
                    refused.append(f"{p.name}: {type(e).__name__}")
                return ""

        async with httpx.AsyncClient(timeout=httpx.Timeout(120.0)) as client:
            ids = await asyncio.gather(*(upload(client, path) for path in paths))
            if refused:
                print(f"[messenger album] not uploaded, sending one by one: {refused[0]}", file=sys.stderr)
                return {"ok": False, "fallback": True}
            if ready and not ready():
                return {"ok": False, "stopped": True}
            result = await self._post_json(client, f"{self.page_id}/messages", {
                "recipient": {"id": raw_chat_id(chat)}, "messaging_type": "RESPONSE",
                "message": {"attachments": [{"type": "image", "payload": {"attachment_id": i}} for i in ids],
                            "metadata": ECHO_TAG}})
        if result.get("ok") and result.get("message_id"):
            chat_files.remember_id(CHANNEL, result["message_id"])
            self._note_sent(raw_chat_id(chat))
            return {"ok": True}
        if album_refused(result):
            print(f"[messenger album] refused, sending one by one: {result.get('error')} "
                  f"(subcode {result.get('subcode')})", file=sys.stderr)
            return {"ok": False, "fallback": True}
        return {"ok": False, "unsure": not result.get("code"), "error": result.get("error") or localefmt.chu(
            "Chưa xác nhận được đã gửi ảnh. Kiểm tra Messenger trước khi gửi lại.",
            "Delivery unconfirmed. Check Messenger before resending.")}

    async def send_files(self, files, chat, ready=None):
        """The files of one answer, in order (see `HangLuot.send_files`). In a Page's private chat, photos that follow
        each other go out as one album, and their captions as one message under it, a line per photo: Messenger puts no
        text on a photo. Anything else goes one by one: a single photo, another file type, comments, Instagram, and an
        album Meta refused."""
        for group in album_groups(files, chat):
            if ready and not ready():
                return
            if len(group) > 1:
                pairs = [bot_images.path_and_caption(f) for f in group]
                r = await self.send_images([path for path, _caption in pairs], chat, ready)
                if r.get("stopped"):
                    return
                if not r.get("fallback"):
                    if not r.get("ok"):
                        print(f"[messenger album] {r.get('error')}", file=sys.stderr)
                    bot_delivery.note(bool(r.get("ok")), str(r.get("error") or ""), unsure=bool(r.get("unsure")))
                    # Before the captions go: the caller files the photos as sent even when it is stopped right here.
                    yield group, bool(r.get("ok")), str(r.get("error") or "")
                    captions = list(dict.fromkeys(c for c in (str(cap or "").strip() for _path, cap in pairs) if c))
                    if r.get("ok") and captions and (not ready or ready()):
                        ok, err = await self.send_text(chat, "\n".join(captions))
                        bot_delivery.note(ok, err)
                        if not ok:
                            print(f"[messenger album] captions: {err}", file=sys.stderr)
                    continue
            async for one in super().send_files(group, chat, ready):
                yield one

    async def send_file(self, path, caption="", chat=None):
        """Upload the file with the message (multipart `filedata`). Returns (ok, error)."""
        chat = chat or (self.chat_ids[0] if self.chat_ids else "")
        if not chat:
            return False, "no recipient"
        p = Path(str(path))
        try:
            if not p.is_file():
                return False, f"file not found: {path}"
            data = p.read_bytes()
        except Exception as e:
            return False, f"{type(e).__name__}: {e}"
        if len(data) > 25 * 1024 * 1024:
            return False, localefmt.chu("file lớn hơn 25MB, Messenger không nhận", "file larger than 25MB, Messenger refuses it")
        mime = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        kind = ("image" if mime.startswith("image/") else "video" if mime.startswith("video/")
                else "audio" if mime.startswith("audio/") else "file")
        if str(chat).startswith(IG_COMMENT_PREFIX):
            return False, localefmt.chu("bình luận Instagram chỉ nhận chữ", "an Instagram comment takes text only")
        if is_comment_chat(chat):
            return await self._comment_photo(str(chat)[len(COMMENT_PREFIX):], p.name, data, mime, kind, caption)
        chat_files.remember_sent(CHANNEL, raw_chat_id(chat), kind="image" if kind == "image" else "file")
        async with httpx.AsyncClient(timeout=httpx.Timeout(300.0)) as c:
            try:
                r = await c.post(f"{GRAPH}/{self.page_id}/messages", params=self._params(), data={
                    "recipient": json.dumps({"id": raw_chat_id(chat)}),
                    "messaging_type": "RESPONSE",
                    "message": json.dumps({"attachment": {"type": kind, "payload": {"is_reusable": False}},
                                           **({} if str(chat).startswith(IG_PREFIX) else {"metadata": ECHO_TAG})}),
                }, files={"filedata": (p.name, data, mime)})
                d = r.json() or {}
            except Exception as e:
                return False, f"{type(e).__name__}: {e}"
            if d.get("error") or not d.get("message_id"):
                e = d.get("error") or {}
                print(f"[messenger send file] chat {raw_chat_id(chat)}: {self._meta_detail(e, r.status_code)}",
                      file=sys.stderr)
                return False, _explain_error(e.get("code"), e.get("message") or "upload failed", e.get("error_subcode"))
        if str(caption or "").strip():
            ok, err = await self.send_text(chat, caption)
            if not ok:
                return False, err
        return True, ""

    async def _comment_photo(self, root, name, data, mime, kind, caption=""):
        """A reply under a comment carrying one image (`source`). A comment takes no other file type."""
        if kind != "image":
            return False, localefmt.chu("bình luận chỉ đính kèm được ảnh", "a comment can only carry an image")
        form = {"message": md_to_plain(str(caption or "").strip())[:MAX_COMMENT]} if str(caption or "").strip() else {}
        async with httpx.AsyncClient(timeout=httpx.Timeout(300.0)) as c:
            try:
                r = await c.post(f"{GRAPH}/{root}/comments", params=self._params(), data=form,
                                 files={"source": (name, data, mime)})
                d = r.json() or {}
            except Exception as e:
                return False, f"{type(e).__name__}: {e}"
        if d.get("error") or not d.get("id"):
            e = d.get("error") or {}
            print(f"[messenger send file] comment {root}: {self._meta_detail(e, r.status_code)}", file=sys.stderr)
            return False, _explain_error(e.get("code"), e.get("message") or "upload failed", e.get("error_subcode"))
        return True, ""

    async def private_reply(self, comment_id, text) -> dict:
        """Send one private Messenger message to the person who wrote comment `comment_id` (0.446.0).

        Meta's Private Replies: the message lands in the commenter's Messenger inbox from the Page, even though
        they never wrote to it. One private reply per comment, and only within 7 days of the comment; once the
        person answers, it is an ordinary Messenger chat. Returns {"ok", "recipient_id", "message_id"} or
        {"ok": False, "error"}."""
        text = md_to_plain(str(text or "").strip())
        cid = str(comment_id or "").strip()
        if not text or not cid:
            return {"ok": False, "error": localefmt.chu("thiếu nội dung hoặc bình luận", "missing text or comment")}
        if not (self.token and self.page_id):
            return {"ok": False, "error": localefmt.chu("thiếu Page id hoặc Page access token Messenger",
                                                        "missing the Messenger Page id or Page access token")}
        async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as client:
            d = await self._post_json(client, f"{self.page_id}/messages", {
                "recipient": {"comment_id": cid}, "message": {"text": text[:MAX_MSG]}})
        if not d.get("ok"):
            return {"ok": False, "error": d.get("error", ""), "code": d.get("code")}
        # The person's id is only known now: remember the send so its echo is not filed as a staff message.
        chat_files.remember_sent(CHANNEL, str(d.get("recipient_id") or ""), text[:MAX_MSG],
                                 message_id=str(d.get("message_id") or ""))
        # They commented and never wrote to the Page: no message of theirs is missing (`DeliveryWatch`).
        try:
            self.delivery.exempt(str(d.get("recipient_id") or ""))
        except Exception:  # noqa: BLE001
            pass
        return {"ok": True, "recipient_id": str(d.get("recipient_id") or ""),
                "message_id": str(d.get("message_id") or "")}

    async def _action(self, client, chat, action):
        """Sender action: mark_seen, typing_on or typing_off. Failures are not worth a log line.
        A comment thread has no typing indicator."""
        if is_comment_chat(chat):
            return
        await self._post_json(client, f"{self.page_id}/messages",
                              {"recipient": {"id": raw_chat_id(chat)}, "sender_action": action})

    def _read_params(self, extra: dict) -> dict:
        """Query of a Graph read with the Page token, plus `appsecret_proof` when the app secret is known (as `whoami`)."""
        p = dict(extra, access_token=self.token)
        if self.app_secret:
            p["appsecret_proof"] = appsecret_proof(self.token, self.app_secret)
        return p

    async def _graph_read(self, client, path: str, params: dict) -> tuple:
        """GET one Graph path with the Page token. (data, "") or ({}, "<code>: <message>") for the log line.
        The reason never carries the token: an exception is reduced to its type, whose text may quote the URL."""
        try:
            r = await client.get(f"{GRAPH}/{path}", params=self._read_params(params))
        except Exception as e:
            return {}, type(e).__name__
        META_CLOCK.note(r)
        try:
            d = r.json() or {}
        except Exception:
            d = {}
        if not isinstance(d, dict):
            d = {}
        if d.get("error") or r.status_code >= 300:
            e = d.get("error") if isinstance(d.get("error"), dict) else {}
            code = str(e.get("code") or r.status_code) + (f"/{e['error_subcode']}" if e.get("error_subcode") else "")
            return {}, f"{code}: {str(e.get('message') or 'HTTP ' + str(r.status_code))[:200]}"
        return d, ""

    async def _name_of(self, client, psid, instagram: bool = False) -> str:
        """Display name of a person. On Instagram the name, else the @username.

        The User Profile API first. On Messenger, when it fails or gives no name (Meta refuses it to many apps), the
        participants of the Page's conversation with that person, which only needs the Page's own permissions. A name
        found is kept; a miss is tried again after NAME_RETRY_S, so one refused call no longer leaves the person shown
        as a bare id until a restart, and Graph is not asked on every message (issue 1449)."""
        psid = str(psid or "")
        if not psid:
            return ""
        if psid in self._names:
            return self._names[psid]
        now = time.time()
        if self._name_retry.get(psid, 0) > now:
            return ""
        # `profile_pic` (2026-11-30): the picture a bot may look at once to address the person right (customer_avatar.py).
        fields = "name,username,profile_pic" if instagram else "first_name,last_name,name,profile_pic"
        d, err = await self._graph_read(client, psid, {"fields": fields})
        name = profile_name(d)
        pic = str((d or {}).get("profile_pic") or "")
        if pic.startswith("https://"):
            self._avatars[psid] = pic
        conv_err = ""
        if not name and not instagram and self.page_id:
            c, conv_err = await self._graph_read(client, f"{self.page_id}/conversations",
                                                 {"user_id": psid, "fields": "participants"})
            name = participant_name(c, psid)
        for cache in (self._names, self._name_retry, self._avatars):
            if len(cache) > MAX_NAMES:
                cache.clear()
        if name:
            self._names[psid] = name
            self._name_retry.pop(psid, None)
            return name
        self._name_retry[psid] = now + NAME_RETRY_S
        print(f"[messenger] no display name for {psid} on Page {self.page_id}: profile {err or 'no name'}"
              + ("" if instagram else f"; conversations {conv_err or 'no participant'}")
              + f"; next try in {NAME_RETRY_S // 60} min", file=sys.stderr)
        return ""

    # ---- Inbound ----------------------------------------------------------------------
    def _seen_before(self, mid) -> bool:
        mid = str(mid or "")
        if not mid:
            return False
        if mid in self._seen:
            return True
        self._seen.add(mid)
        self._seen_order.append(mid)
        while len(self._seen_order) > MAX_DEDUPE:
            self._seen.discard(self._seen_order.popleft())
        return False

    async def _download(self, client, url) -> tuple:
        r = await client.get(url, timeout=httpx.Timeout(180.0), follow_redirects=True)
        r.raise_for_status()
        if len(r.content) > MAX_DOWNLOAD_MB * 1024 * 1024:
            raise RuntimeError(f"larger than {MAX_DOWNLOAD_MB}MB")
        return r.content, str(r.headers.get("content-type") or "").split(";")[0].strip()

    def _recording_folder(self, chat):
        if not self.account_id or not self.download_dir:
            return None
        folder = self.download_dir(chat) if callable(self.download_dir) else self.download_dir
        if not folder:
            return None
        folder = Path(folder)
        if any(p.is_symlink() for p in (folder, folder.parent, folder.parent.parent)):
            return None
        return folder

    async def _attachment_text(self, client, att, chat, found=None) -> str:
        """One attachment as text for the bot. `found`, when given, collects what the runtime handles itself
        (`video_url`)."""
        atype = str(att.get("type") or "")
        url = str((att.get("payload") or {}).get("url") or "")
        sticker = str((att.get("payload") or {}).get("sticker_id") or "")
        if sticker:
            # A sticker is a picture of a feeling, not a photo to describe; the "like" button is one too.
            return (localefmt.chu("[Khách bấm thích (👍)]", "[The customer sent a like (👍)]") if sticker in LIKE_STICKERS
                    else localefmt.chu("[Khách gửi một sticker]", "[The customer sent a sticker]"))
        if atype == "story_mention":
            return localefmt.chu(f"[Khách nhắc tới tài khoản trong story của họ: {url}]",
                                 f"[The customer mentioned the account in their story: {url}]")
        if atype == "location":
            co = (att.get("payload") or {}).get("coordinates") or {}
            return f"[location: {co.get('lat')}, {co.get('long')}]"
        if atype == "fallback" or not url:
            return str(att.get("title") or (url and f"[link: {url}]") or "").strip()
        if atype in ("video", "reel", "ig_reel"):
            # The runtime watches it (frames, plus speech with a key) from `meta["video_url"]`, as for Zalo.
            if found is not None and url.startswith("https://") and not found.get("video_url"):
                found["video_url"] = url
            line = localefmt.chu(f"[Người dùng gửi một video qua Messenger: {url}]",
                                 f"[The user sent a video on Messenger: {url}]")
            if found is not None:
                import video_vision
                import zalo_attachments
                folder = self._recording_folder(chat)
                saved = None
                if folder and url.startswith("https://"):
                    saved, _ = await zalo_attachments.fetch_file({"url": url, "name": "video.mp4"},
                                                                  folder, video_vision.MAX_VIDEO_BYTES)
                found.setdefault("recordings", []).append({"kind": "video", "p": str(saved or ""), "source": line})
                if saved and found.get("video_url") == url:
                    found["video_path"] = str(saved)
            return line
        try:
            data, mime = await self._download(client, url)
        except Exception as e:
            return f"[{atype}: {type(e).__name__}: {e}]"
        if atype == "audio":
            import uuid
            folder = self._recording_folder(chat) if found is not None else None
            saved = ""
            if folder and data:
                ext = {"audio/ogg": ".ogg", "audio/mpeg": ".mp3", "audio/webm": ".webm",
                       "audio/wav": ".wav", "audio/opus": ".opus"}.get(mime.lower(), ".m4a")
                try:
                    folder.mkdir(parents=True, exist_ok=True)
                    dest = folder / f"messenger_{uuid.uuid4().hex}{ext}"
                    await asyncio.to_thread(dest.write_bytes, data)
                    saved = str(dest)
                except OSError:
                    pass  # Transcription can still succeed.
            transcript = ""
            line = stt.loi_thanh_dong("thieu_key")
            if self.stt_fn:
                try:
                    kq = await self.stt_fn(data, f"messenger_{int(time.time())}.mp4") or {}
                    if kq.get("ok"):
                        transcript = str(kq.get("text") or "").strip()
                        line = stt.khoi_thoai(transcript, "Messenger")
                    else:
                        line = kq.get("noi_voi_javis") or stt.loi_thanh_dong("loi")
                except Exception as e:
                    line = stt.loi_thanh_dong("loi", f"{type(e).__name__}: {e}")
            if found is not None:
                found.setdefault("recordings", []).append({"kind": "audio", "p": saved, "source": line,
                                                           "transcript": transcript})
            return line
        ddir = self.download_dir(chat) if callable(self.download_dir) else self.download_dir
        d = Path(ddir) if ddir else Path("messenger-inbox")
        d.mkdir(parents=True, exist_ok=True)
        ext = {"image/jpeg": ".jpg", "image/png": ".png", "image/gif": ".gif", "image/webp": ".webp",
               "application/pdf": ".pdf"}.get(mime, "")
        if not ext:
            m = re.search(r"\.([A-Za-z0-9]{2,5})(?:\?|$)", url)
            ext = "." + m.group(1).lower() if m else ""
        dest = d / f"messenger_{int(time.time() * 1000)}{ext}"
        dest.write_bytes(data)
        if atype == "image":
            return localefmt.chu(f"[Người dùng gửi ảnh qua Messenger, đã tải về: {dest}]",
                                 f"[The user sent an image on Messenger, downloaded to: {dest}]")
        return localefmt.chu(f"[Người dùng gửi file qua Messenger, đã tải về: {dest}]",
                             f"[The user sent a file on Messenger, downloaded to: {dest}]")

    async def _referral_note(self, client, ref, found=None) -> str:
        """The line about where the person came from. A click-to-Messenger ad also gets its card (`ad_card_of`) in
        `found["ad"]`; a dedicated bot then leaves the line out of the message: the inbox shows the card at the top of
        the chat and the bot reads the ad on every turn (`chatbot_runtime.ad_context`). The owner's own Messenger
        channel has neither, so it keeps the line, with the ad's words in it."""
        if not isinstance(ref, dict) or not ref:
            return ""
        card = await self._ad_card(client, ref) if is_ad_referral(ref) else {}
        if card and found is not None:
            found["ad"] = card
            if self.account_id:
                return ""
        return referral_note(ref, card)

    async def _event_text(self, client, ev, chat, found=None) -> str:
        pb = ev.get("postback")
        if pb:
            note = await self._referral_note(client, pb.get("referral") or {}, found)
            words = str(pb.get("title") or pb.get("payload") or "").strip()
            return "\n".join(x for x in (note, words) if x).strip()
        msg = ev.get("message") or {}
        qr = (msg.get("quick_reply") or {}).get("payload")
        parts = []
        note = await self._referral_note(client, msg.get("referral") or {}, found)
        if note:
            parts.append(note)
        story = (msg.get("reply_to") or {}).get("story") or {}
        if story:
            parts.append(localefmt.chu(f"[Khách trả lời story của tài khoản: {story.get('url') or story.get('id') or ''}]",
                                       f"[The customer replied to the account's story: {story.get('url') or story.get('id') or ''}]"))
        for att in msg.get("attachments") or []:
            t = await self._attachment_text(client, att, chat, found)
            if t:
                parts.append(t)
        text = str(msg.get("text") or "").strip()
        if text:
            parts.append(text)
        elif qr and not parts:
            parts.append(str(qr))
        return "\n".join(parts).strip()

    async def _safe_event(self, ev, instagram: bool = False, standby: bool = False, filed_only: bool = False):
        try:
            await self._on_event(ev, instagram=instagram, standby=standby, filed_only=filed_only)
        except Exception as e:
            print(f"[messenger event] {type(e).__name__}: {e}", file=sys.stderr)

    def _stored(self, chat, mid) -> bool:
        """This message is already in the inbox (issue #2172): Meta delivered it again after a restart emptied `_seen`,
        or the catch-up of `messenger_setup.inbound_check` filed it. Never raises."""
        if not (self.account_id and mid):
            return False
        try:
            import conversations
            return bool(conversations.tin_theo_id(CHANNEL, self.account_id, chat, str(mid)))
        except Exception:  # noqa: BLE001
            return False

    def _note_standby(self, now=None) -> None:
        """A customer's message came as `standby`: show on the bot card that another app holds some chats."""
        self.standby_at = time.time() if now is None else now
        self.standby_warning = localefmt.chu(
            "Có khách nhắn mà một app khác hoặc Hộp thư Trang đang giữ quyền trả lời. Javis vẫn ghi tin vào Hộp thư "
            "nhưng bot không trả lời những chat đó. Muốn bot trả lời: trong Meta Business Suite, Cài đặt, Tin nhắn "
            "nâng cao, chọn app của Javis là app nhận tin.",
            "A customer wrote in a chat another app or the Page inbox controls. Javis files the messages in the inbox "
            "but the bot does not answer those chats. For the bot to answer: in Meta Business Suite, Settings, "
            "Advanced messaging, make the Javis app the one that receives messages.")
        self._show_notes()

    async def _on_event(self, ev, instagram: bool = False, standby: bool = False, filed_only: bool = False):
        msg = ev.get("message") or {}
        mid = msg.get("mid") or (ev.get("postback") or {}).get("mid") or ""
        if self._stop or self._seen_before(mid):
            return
        sender = str((ev.get("sender") or {}).get("id") or "")
        if not sender or sender in (self.page_id, self.ig_id):
            return
        if not instagram:
            self._note_inbound(sender)
        if instagram and not instagram_of(self.account_id).get("on"):
            return
        chat = (IG_PREFIX + sender) if instagram else sender
        # A slow inbox lookup may finish after the next message's lookup.
        received_at = time.time()
        # Issue #2101: until the message is dispatched, a turn gathering this chat waits for it (its photo may still be
        # downloading, its voice being heard), so a burst of messages gets one reply.
        with self.arriving(chat):
            if await asyncio.to_thread(self._stored, chat, mid):
                return
            await self._receive(ev, msg, mid, sender, chat, instagram, received_at, standby, filed_only)

    async def _is_late(self, client, ev, received_at: float) -> bool:
        """The webhook came LATE_REPLY_S after the customer wrote: Meta retrying after Javis was down. Only a dedicated
        bot's customers: the owner's own channel still answers its owner late. The event's `timestamp` is on Meta's
        clock, so the arrival time is moved onto it with `META_CLOCK` (a server clock an hour fast made every message
        late). A late verdict on no recent reading takes one first: the clock may have been set since."""
        if not self.account_id:
            return False
        try:
            sent_at = float(ev.get("timestamp") or 0) / 1000
        except (TypeError, ValueError):
            sent_at = 0.0

        def late() -> bool:
            return LATE_REPLY_S < received_at - META_CLOCK.offset() - sent_at < LATE_MAX_S
        if late() and not META_CLOCK.fresh():
            await self._graph_read(client, self.page_id, {"fields": "id"})
        return late()

    async def _receive(self, ev, msg, mid, sender, chat, instagram, received_at, standby=False, filed_only=False):
        """One accepted customer message: who sent it, its text (attachments downloaded or heard), then the turn.
        `filed_only`: the bot is not running yet (`_WAITING`), so the message goes to the inbox with no turn."""
        self.last_inbound = max(received_at, self.last_inbound or 0)
        client = self._client or httpx.AsyncClient(timeout=httpx.Timeout(60.0))
        self._client = client
        late = await self._is_late(client, ev, received_at)
        if filed_only and not self.account_id:
            return      # the owner's own channel has no inbox to file it in
        if standby:
            if not self.account_id:
                return      # the owner's own channel has no inbox to file it in
            self._note_standby(received_at)
        elif self.standby_warning and received_at - self.standby_at > DELIVERY_WINDOW_S:
            self.standby_warning = ""       # a day without a held chat: the routing was changed back
        self._show_notes()      # also follows the clock warning as readings come in
        name = await (self._name_of(client, sender, True) if instagram else self._name_of(client, sender))
        meta = {
            "platform": "messenger", "chat_id": chat, "chat_type": "private", "chat_title": "",
            "user_name": name, "username": name, "user_id": chat,
            # The profile picture link the User Profile API gave with the name (customer_avatar.py), "" when none.
            "user_avatar": self._avatars.get(sender, ""),
            "message_id": mid, "bot_username": self.bot_username,
            "mentioned": False, "reply_to_bot": bool(msg.get("reply_to")),
            # When the message reached Javis, before any download: `chatbot_runtime.staff_yielding` tells the Page's
            # automatic reply to this message from a staff member's answer by it.
            "received_at": received_at,
        }
        if instagram:
            meta["instagram"] = True
        if self.chat_ids and chat not in self.chat_ids and not (standby or late or filed_only):
            await self._send(client, chat, localefmt.chu(
                "Bạn không có quyền dùng bot Javis này.", "You are not allowed to use this Javis bot."))
            return
        found = {}
        text = await self._event_text(client, ev, chat, found)
        if not text:
            return
        if found.get("recordings"):
            meta["recordings"] = found["recordings"]
        if found.get("video_path"):
            meta["video_path"] = found["video_path"]
        elif found.get("video_url"):
            meta["video_url"] = found["video_url"]
        waiting = self._referrals.pop(sender, None)
        if waiting and not found.get("ad"):
            note = await self._referral_note(client, waiting, found)
            if note and note not in text:
                text = note + "\n" + text
        if found.get("ad"):
            # Kept on the conversation: the inbox draws it at the top of the chat, the bot reads it on every turn.
            meta["ad"] = found["ad"]
            meta["conversation_metadata"] = {"ad": found["ad"]}
        if standby or late or filed_only:
            # Filed in the inbox, no bot turn (issue #2172): another app holds the chat, or the message is hours old,
            # or the bot is not running yet (issue #2268).
            why = "standby" if standby else "late" if late else "not started"
            print(f"[messenger] Page {self.page_id}: {why} message from {sender} filed without a bot answer",
                  file=sys.stderr)
            meta["log_only"] = True
            await self.answer_fn(text, meta, None)
            return
        await self._action(client, chat, "mark_seen")
        await self._dispatch(client, chat, text, meta)

    # ---- What the Page itself sent (a staff member in the Page inbox), 2026-11-18 -----
    async def _safe_staff(self, ev):
        try:
            await self._on_staff(ev)
        except Exception as e:
            print(f"[messenger staff message] {type(e).__name__}: {e}", file=sys.stderr)

    async def _on_staff(self, ev):
        """An echo (`message.is_echo`). The bot's own sends carry `ECHO_TAG` and are dropped (the
        remembered id/text covers a send from an older version); anything else is a person writing
        from the Page inbox: its words and files go to `event_fn("staff_sent", ...)`."""
        msg = ev.get("message") or {}
        mid = str(msg.get("mid") or "")
        chat = str((ev.get("recipient") or {}).get("id") or "")
        if self._stop or not chat or chat == self.page_id:
            return
        # Every message the Page sends, the bot's own included, tells the delivery watch who it wrote to.
        self._note_sent(chat)
        if not self.event_fn:
            return
        if str(msg.get("metadata") or "") == ECHO_TAG or chat_files.is_own_echo(CHANNEL, chat, message_id=mid):
            return
        if self._seen_before("out:" + mid if mid else ""):
            return
        text = str(msg.get("text") or "").strip()
        atts = [a for a in (msg.get("attachments") or []) if isinstance(a, dict)]
        kinds = [("image" if str(a.get("type") or "") == "image" else "file") for a in atts]
        if atts:
            if any(chat_files.is_own_echo(CHANNEL, chat, kind=k) for k in kinds):
                return
        elif chat_files.is_own_echo(CHANNEL, chat, text=text):
            return
        client = self._client or httpx.AsyncClient(timeout=httpx.Timeout(60.0))
        self._client = client
        files, notes = [], []
        for att, kind in zip(atts, kinds):
            atype = str(att.get("type") or "")
            url = str((att.get("payload") or {}).get("url") or "")
            if atype in ("image", "file") and url:
                try:
                    data, mime = await self._download(client, url)
                except Exception as e:
                    notes.append(f"[{atype}: {type(e).__name__}: {e}]")
                    continue
                ddir = self.download_dir(chat) if callable(self.download_dir) else self.download_dir
                d = Path(ddir) if ddir else Path("messenger-inbox")
                d.mkdir(parents=True, exist_ok=True)
                ext = {"image/jpeg": ".jpg", "image/png": ".png", "image/gif": ".gif", "image/webp": ".webp",
                       "application/pdf": ".pdf"}.get(mime, "")
                m = re.search(r"/([^/?]+)\.([A-Za-z0-9]{2,5})(?:\?|$)", url)
                if not ext and m:
                    ext = "." + m.group(2).lower()
                dest = d / f"messenger_staff_{int(time.time() * 1000)}{ext}"
                await asyncio.to_thread(dest.write_bytes, data)
                name = (f"{m.group(1)}.{m.group(2)}" if m else "") or ("photo" if kind == "image" else "file")
                files.append({"path": str(dest), "kind": kind, "name": name[:120]})
            elif url:
                notes.append(f"[{atype}: {url}]")
            elif att.get("title"):
                notes.append(str(att.get("title")))
        words = "\n".join([t for t in notes if t] + ([text] if text else [])).strip()
        if not words and not files:
            return
        # 25/11/2026: the Page's own messages (auto replies, greetings, ad replies) open a chat before the customer
        # writes, and it showed as a bare PSID: the customer's name goes with the message.
        try:
            name = await self._name_of(client, chat)
        except Exception:  # noqa: BLE001 - a name lookup never costs the message
            name = ""
        await self.event_fn("staff_sent", {
            "chat_id": chat, "account_id": self.account_id, "message_id": mid, "text": words, "files": files,
            "platform": "messenger", "ts": time.time(), "customer_name": name})

    # ---- Page comments (0.434.0) -------------------------------------------------------
    async def _comment_author(self, client, com) -> str:
        """The name of whoever wrote a Facebook comment, read from Graph when the webhook left it out. Cached per
        person like Messenger names; "" when Graph refuses (the thread then keeps its post name)."""
        who = str(com.get("from_id") or "")
        if who and self._names.get("c" + who):
            return self._names["c" + who]
        d, why = await self._graph_read(client, str(com.get("comment_id") or ""), {"fields": "from{id,name}"})
        frm = d.get("from") if isinstance(d.get("from"), dict) else {}
        name = str(frm.get("name") or "").strip()
        if not com.get("from_id") and frm.get("id"):
            com["from_id"] = str(frm["id"])
            who = com["from_id"]
        if name and who and str(who) != str(self.page_id):
            if len(self._names) > MAX_NAMES:
                self._names.clear()
            self._names["c" + who] = name
        elif why:
            print(f"[messenger] comment author not readable: {why}", file=sys.stderr)
        return name if str(who) != str(self.page_id) else ""

    async def _safe_comment(self, com):
        try:
            await self._on_comment(com)
        except Exception as e:
            print(f"[messenger comment] {type(e).__name__}: {e}", file=sys.stderr)

    async def _post_card(self, client, chat, post_id="", permalink="") -> dict:
        """The post comment thread `chat` sits under: {id, url, text, image, at}, for the card at the top of the thread
        and for the bot (2026-11-24). Empty when nothing could be read.

        Facebook: the post (its id from the webhook, else from the comment id `<post>_<comment>`), and when the token
        may not read it, the comment's own link, which opens the post at that comment. Instagram: the comment's media.
        Cached per post, so many comments under one post cost one read."""
        chat = str(chat or "")
        ig = chat.startswith(IG_COMMENT_PREFIX)
        root = chat[len(IG_COMMENT_PREFIX if ig else COMMENT_PREFIX):]
        if not root:
            return {}
        if ig:
            d, _ = await self._graph_read(client, root, {"fields": IG_MEDIA_FIELDS})
            card = post_card_of(d.get("media") or {}, True)
        else:
            pid = str(post_id or "") or post_id_of_comment(root, self.page_id)
            hit = self._posts.get(pid) if pid else None
            if hit and time.time() - float(hit.get("at") or 0) < POST_CARD_TTL:
                return dict(hit)
            card = await self._fb_post(client, pid)
            card["id"] = card.get("id") or pid
            if not card.get("url"):
                card["url"] = str(permalink or "")
            if not card.get("url"):
                c, _ = await self._graph_read(client, root, {"fields": "permalink_url"})
                card["url"] = str(c.get("permalink_url") or "")
            card = {k: v for k, v in card.items() if v}
        if not (card.get("url") or card.get("text") or card.get("image")):
            return {}
        card["at"] = time.time()
        if card.get("id") and not ig:
            if len(self._posts) > MAX_POSTS:
                self._posts.clear()
            self._posts[card["id"]] = dict(card)
        return card

    async def _fb_post(self, client, pid: str) -> dict:
        """One Facebook Page post as a `post_card_of` card, {} when there is no id or Graph refuses it."""
        if not pid:
            return {}
        d, why = await self._graph_read(client, pid, {"fields": POST_FIELDS})
        if why:
            print(f"[messenger] post {pid} not readable: {why}", file=sys.stderr)
        return post_card_of(d)

    async def _ad_card(self, client, ref) -> dict:
        """`ad_card_of` with the ad's post read from Graph (cached with the comment cards, many customers tap one ad).
        A post Graph refuses (an app without pages_read_engagement) still leaves a card from what the referral carries."""
        try:
            pid = ad_post_id(ref, self.page_id)
            post = {}
            hit = self._posts.get(pid) if pid else None
            if hit and time.time() - float(hit.get("at") or 0) < POST_CARD_TTL:
                post = dict(hit)
            elif pid:
                post = await self._fb_post(client, pid)
                if post:
                    post["id"] = post.get("id") or pid
                    post["at"] = time.time()
                    if len(self._posts) > MAX_POSTS:
                        self._posts.clear()
                    self._posts[pid] = dict(post)
            return ad_card_of(ref, post, self.page_id)
        except Exception as e:  # noqa: BLE001 - the ad card never costs the customer's message
            print(f"[messenger ad card] {type(e).__name__}: {e}", file=sys.stderr)
            return ad_card_of(ref, {}, self.page_id)

    async def ad_card(self, card: dict) -> dict:
        """A stored ad card read again from its post (the picture link expires after a few days): the inbox calls it
        when the chat is opened. {} when the post cannot be read: the stored card stays as it is."""
        card = card if isinstance(card, dict) else {}
        pid = str(card.get("id") or "")
        if not pid:
            return {}
        client = self._client
        if client is not None:
            post = await self._fb_post(client, pid)
        else:
            async with httpx.AsyncClient(timeout=httpx.Timeout(20.0)) as c:
                post = await self._fb_post(c, pid)
        if not post:
            return {}
        ref = {"source": "ADS", "ad_id": card.get("ad_id") or "", "ref": card.get("ref") or "",
               "ads_context_data": {"ad_title": card.get("title") or "", "photo_url": card.get("image") or ""}}
        return ad_card_of(ref, dict(post, id=post.get("id") or pid), self.page_id)

    async def post_card(self, chat, post_id="", permalink="") -> dict:
        """`_post_card` for a caller outside the webhook (the inbox, for threads recorded before cards existed)."""
        client = self._client
        if client is not None:
            return await self._post_card(client, chat, post_id, permalink)
        async with httpx.AsyncClient(timeout=httpx.Timeout(20.0)) as c:
            return await self._post_card(c, chat, post_id, permalink)

    async def _on_comment(self, com):
        if self._stop or self._seen_before("c" + com["comment_id"]):
            return
        mode = comment_mode(getattr(self, "account_id", ""))
        if mode == "off":
            return
        ig = bool(com.get("instagram"))
        if ig and not instagram_of(self.account_id).get("on"):
            return
        chat = (IG_COMMENT_PREFIX if ig else COMMENT_PREFIX) + com["root_id"]
        self.last_inbound = time.time()
        client = self._client or httpx.AsyncClient(timeout=httpx.Timeout(60.0))
        self._client = client
        parts = []
        if com.get("photo"):
            parts.append(await self._attachment_text(client, {"type": "image", "payload": {"url": com["photo"]}}, chat))
        if com.get("video"):
            parts.append(localefmt.chu(f"[Người dùng gắn một video vào bình luận: {com['video']}]",
                                       f"[The user attached a video to the comment: {com['video']}]"))
        if com.get("message"):
            parts.append(com["message"])
        text = "\n".join(x for x in parts if x).strip()
        if not text:
            return
        if not com.get("from_name") and not ig:
            # 2026-11-30: a comment thread is named after its customer. Some feed changes come without `from`; the
            # Page token can still read who wrote the comment.
            com["from_name"] = await self._comment_author(client, com)
        card = await self._post_card(client, chat, com.get("post_id", ""), com.get("permalink", ""))
        post = str(card.get("text") or "")
        private_ok = mode == "reply" and private_reply_on(self.account_id)
        short = (post[:60] + "...") if len(post) > 60 else post
        title = (localefmt.chu("Bình luận Instagram", "Instagram comment") if ig
                 else localefmt.chu("Bình luận", "Comment")) + (f": {short}" if short else "")
        meta = {
            "platform": "messenger", "chat_id": chat, "chat_type": "private", "chat_title": title,
            "user_name": com.get("from_name", ""), "username": com.get("from_name", ""),
            "user_id": com.get("from_id") or chat, "message_id": com["comment_id"],
            "bot_username": self.bot_username, "mentioned": False, "reply_to_bot": False,
            "comment": True, "comment_id": com["comment_id"], "post_id": com.get("post_id", ""),
            # For the model only, never the inbox (see `ghi_chu_dau` in chatbot_runtime).
            "ghi_chu_dau": comment_note(post, ig, private_ok),
        }
        if private_ok:
            # Lets the runtime pass the bot's `[PRIVATE_REPLY: ...]` on to `_handle_turn` (bot_private_reply).
            meta["private_reply_allowed"] = True
        if card:
            # Kept on the conversation (not the message): the inbox draws it as the card at the top of the thread.
            meta["conversation_metadata"] = {"post": card}
        if ig:
            meta["instagram"] = True
        if mode == "inbox":
            # Shown in the inbox only: the answer function records the comment and stays silent.
            meta["log_only"] = True
            await self.answer_fn(text, meta, None)
            return
        await self._dispatch(client, chat, text, meta)

    # ---- One turn ---------------------------------------------------------------------
    async def _keep_typing(self, client, chat):
        while True:
            await asyncio.sleep(TYPING_EVERY)
            await self._action(client, chat, "typing_on")

    async def _handle_turn(self, client, chat, text, meta=None):
        files = []
        tools = []
        t0 = time.monotonic()
        await self._action(client, chat, "typing_on")
        keep = asyncio.create_task(self._keep_typing(client, chat))

        async def progress(txt):
            name = ten_tool(txt)
            if name and name not in tools:
                tools.append(name)

        try:
            try:
                reply = await self.answer_fn(text, meta, progress)
            except asyncio.CancelledError:
                return
            except Exception as e:
                print(f"[messenger turn failed] {type(e).__name__}: {e}", file=sys.stderr)
                from telegram_bot import CAU_LOI_NGUOI_THAT
                reply = (CAU_LOI_NGUOI_THAT if self.giau_trang_thai else f"⚠ {type(e).__name__}: {e}")
            silent = False
            segments = reply.get("_photo_segments") if isinstance(reply, dict) else None
            private_text = ""
            if isinstance(reply, dict):
                files = reply.get("files") or []
                silent = bool(reply.get("im_lang"))
                private_text = str(reply.get("private_reply") or "").strip()
                reply = reply.get("text") or ""
            if private_text and not (meta or {}).get("private_reply_allowed"):
                private_text = ""
            if private_text:
                # Sent BEFORE the public answer (2026-12-06): that answer may tell the person to check their messages,
                # so the private message has to be out first, and a failure reaches the owner at once.
                await self._send_private_reply(chat, meta, private_text)
            if silent and not str(reply or "").strip() and not files:
                return
            if not self.giau_trang_thai:
                reply = with_trace(reply, tools, time.monotonic() - t0)
            if (files and self.giau_trang_thai and not is_comment_chat(chat) and
                    isinstance(segments, list) and len(segments) == len(files) + 1):
                for words, photos in bot_images.delivery_steps(segments, files):
                    if words:
                        await self._send(client, chat, words)
                    async for _group, _ok, _err in self.send_files(photos, chat):
                        pass        # a failure is logged; the rest of the answer still goes out
                return
            if str(reply or "").strip() or not files:
                await self._send(client, chat, reply, mention=self._commenter(chat, meta))
            async for group, ok, err in self.send_files(files, chat):
                if not ok and not self.giau_trang_thai:
                    names = ", ".join(Path(str(bot_images.path_and_caption(f)[0])).name for f in group)
                    await self._send(client, chat, f"⚠ {names}: {err}")
        finally:
            keep.cancel()
            try:
                await self._action(client, chat, "typing_off")
            except Exception:
                pass

    @staticmethod
    def _commenter(chat, meta) -> str:
        """The PSID to name in a public answer under a Facebook comment (issue #1968), "" anywhere else. Instagram keeps
        its own @username rule (send_text); a private chat needs no tag."""
        if not is_comment_chat(chat) or str(chat).startswith(IG_COMMENT_PREFIX):
            return ""
        who = str((meta or {}).get("user_id") or "")
        return who if who.isdigit() else ""

    async def _send_private_reply(self, chat, meta, text) -> dict:
        """The bot's one private message to a commenter (`bot_private_reply`), sent before its public answer.

        Recorded like the owner's "Message privately" (routes/conversations.py): in the private chat it opens, which
        the person's answer then joins, and as a mark on the comment so its "Message privately" button opens that
        chat. Unlike the owner's, that chat stays with the bot. Meta saying this comment already got its private
        message (`private_reply_already_sent`) is skipped quietly; any other failure is told to the owner, who can
        still message the person from the inbox. Never raises."""
        meta = meta or {}
        cid = str(meta.get("comment_id") or "")
        if not cid or not is_comment_chat(chat):
            return {"ok": False, "error": "not_comment"}
        try:
            r = await self.private_reply(cid, text)
        except Exception as e:      # noqa: BLE001
            r = {"ok": False, "error": f"{type(e).__name__}: {e}"}
        if not r.get("ok"):
            if not private_reply_already_sent(r):
                print(f"[messenger private reply] {cid}: {r.get('error') or r.get('code')}", file=sys.stderr)
                self._tell_owner_private_failed(chat, meta, r)
            return r
        return await self._record_private_reply(chat, meta, cid, text, r)

    def _tell_owner_private_failed(self, chat, meta, r) -> None:
        """Ring the owner's bell: a private message to a commenter did not go out. Not wired (tests): logged only."""
        if NOTIFY_OWNER is None:
            return
        try:
            page = ""
            try:
                import channel_accounts
                page = str((channel_accounts.get_account(str(self.account_id or "")) or {}).get("label") or "")
            except Exception:   # noqa: BLE001
                page = ""
            ig = bool(meta.get("instagram")) or str(chat).startswith(IG_COMMENT_PREFIX)
            notice = private_reply_failed_notice(str(meta.get("user_name") or ""), ig, page,
                                                 str(r.get("error") or r.get("code") or ""))
            t = asyncio.get_running_loop().create_task(
                NOTIFY_OWNER("", notice, kind="system", label="Messenger", source="messenger-private-reply"))
            _OWNER_NOTES.add(t)
            t.add_done_callback(_OWNER_NOTES.discard)
        except Exception as e:      # noqa: BLE001 - a notice must never cost the turn
            print(f"[messenger private reply notice] {type(e).__name__}: {e}", file=sys.stderr)

    async def _record_private_reply(self, chat, meta, cid, text, r) -> dict:
        """Put a sent private reply in the inbox (`record_private_reply`). Never raises."""
        if self.account_id:
            try:
                await asyncio.to_thread(record_private_reply, self.account_id, chat, cid, text, r,
                                        bool(meta.get("instagram")) or chat.startswith(IG_COMMENT_PREFIX),
                                        str(meta.get("user_name") or ""))
            except Exception as e:      # noqa: BLE001
                print(f"[messenger private reply record] {type(e).__name__}: {e}", file=sys.stderr)
        return r

    # ---- Lifecycle --------------------------------------------------------------------
    async def _watch(self):
        """No connection to hold: the webhook pushes. Check the credentials, make sure the Page
        sends its messages to this app, then stay registered until stopped."""
        if not (self.token and self.page_id and self.app_secret):
            # Without the app secret every webhook POST fails the signature check (401) and the
            # bot would look healthy while hearing nothing: refuse to start instead.
            self.status = "error"
            self.last_error = localefmt.chu("Thiếu Page id, Page access token hoặc App secret.",
                                            "Missing the Page id, Page access token or App secret.")
            return
        tries = 0
        while True:
            sub = {"ok": True}
            async with httpx.AsyncClient(timeout=httpx.Timeout(20.0)) as c:
                info = await whoami(c, self.page_id, self.token, self.app_secret)
                if info.get("ok"):
                    sub = await subscribe_page(c, self.page_id, self.token)
            if info.get("ok"):
                break
            self.status = "error"
            self.last_error = info.get("error", "")
            self.loi_danh_tinh = self.last_error
            if info.get("config"):
                return      # an App secret from another app: only the owner can fix it, and saving restarts the bot
            # Issue #2172: Meta unreachable for a moment at start (a reboot before the network is up) left the Page
            # with no bot registered until the next restart, every customer's message dropped while the bot showed on.
            # Issue #2268: the same after a Meta error (a rate limit, a passing restriction), and after the last step:
            # the bot keeps trying at the longest step, and its Page's messages are filed meanwhile (`_WAITING`).
            wait = START_RETRY_S[min(tries, len(START_RETRY_S) - 1)]
            tries += 1
            _WAITING[self.page_id] = self
            print(f"[messenger] Page {self.page_id}: start check failed ({self.last_error}), trying again in {wait}s",
                  file=sys.stderr)
            await asyncio.sleep(wait)
            if self._stop:
                return
        if _WAITING.get(self.page_id) is self:
            _WAITING.pop(self.page_id, None)
        # Subscribing needs pages_manage_metadata, which many Page tokens lack. A Page subscribed by
        # hand in the Meta app still delivers, so a failed subscribe is a warning, not a dead bot.
        self._subscribe_note = "" if sub.get("ok") else localefmt.chu(
            "Javis chưa tự gắn được Page vào webhook (" + sub.get("error", "") + "). Nếu Page đã được gắn tay "
            "trong app Meta (Messenger, Webhooks, Add Subscriptions) thì bot vẫn nghe; chưa thì gắn tay ở đó.",
            "Javis could not subscribe the Page to the webhook (" + sub.get("error", "") + "). If the Page was "
            "subscribed by hand in the Meta app (Messenger, Webhooks, Add Subscriptions) the bot still hears; "
            "otherwise subscribe it there.")
        self._show_notes()
        self.bot_username = info.get("username", "")
        # Keep the Page's real name on the account, so the bot card shows it instead of the numeric Page ID
        # (a Page added by pasting its token only stored the id). Also follows a Page renamed on Facebook.
        try:
            import channel_accounts
            channel_accounts.ghi_ten_that(str(self.account_id or ""), info.get("bot_name", ""))
        except Exception as e:
            print(f"[messenger] could not store the Page name: {e}", file=sys.stderr)
        self.feed_on = bool(sub.get("feed"))
        old = _REGISTRY.get(self.page_id)
        if old is not None and old is not self:
            print(f"[messenger] Page {self.page_id} was served by another bot; the newest one takes over",
                  file=sys.stderr)
        _REGISTRY[self.page_id] = self
        # The Instagram account linked to the Page (0.447.0): its events come keyed by its own id.
        ig = instagram_of(self.account_id)
        self.ig_id, self.ig_username = ig.get("id", ""), ig.get("username", "")
        if self.ig_id:
            _IG_REGISTRY[self.ig_id] = self
        self.status = "polling"
        self.last_error = ""
        asyncio.create_task(self._safe_backfill())
        try:
            while not self._stop:
                await asyncio.sleep(3600)
        finally:
            if _REGISTRY.get(self.page_id) is self:
                _REGISTRY.pop(self.page_id, None)
            if self.ig_id and _IG_REGISTRY.get(self.ig_id) is self:
                _IG_REGISTRY.pop(self.ig_id, None)

    async def backfill_names(self, client=None, limit: int = 150) -> int:
        """Name the people this Page's inbox shows as a bare PSID (25/11/2026): chats the Page opened with an auto reply
        or a greeting before the customer wrote, and customers whose name lookup failed. Once at start, a short pause
        between lookups so Graph is not flooded; a miss is tried again later by `_name_of`'s cool-down. Returns how
        many got a name."""
        if not self.account_id:
            return 0
        try:
            import conversations
            ids = await asyncio.to_thread(conversations.nameless_customers, CHANNEL, self.account_id, limit)
        except Exception as e:  # noqa: BLE001
            print(f"[messenger backfill] {type(e).__name__}: {e}", file=sys.stderr)
            return 0
        n = 0
        own = client is None
        client = client or httpx.AsyncClient(timeout=httpx.Timeout(20.0))
        try:
            for psid in ids:
                if self._stop:
                    break
                name = await self._name_of(client, psid)
                if name and await asyncio.to_thread(conversations.set_customer_name, CHANNEL, self.account_id,
                                                    psid, name):
                    n += 1
                await asyncio.sleep(BACKFILL_PAUSE_S)
        finally:
            if own:
                await client.aclose()
        if ids:
            print(f"[messenger] named {n} of {len(ids)} chats shown as a bare id on Page {self.page_id}", file=sys.stderr)
        return n

    async def _safe_backfill(self):
        try:
            await self.backfill_names()
        except Exception as e:  # noqa: BLE001 - naming old chats never stops the bot
            print(f"[messenger backfill] {type(e).__name__}: {e}", file=sys.stderr)

    def start(self):
        self._stop = False
        self.status = "starting"
        if not self._task or self._task.done():
            self._task = asyncio.create_task(self._watch())

    def stop(self):
        self._stop = True
        self.status = "stopped"
        if _REGISTRY.get(self.page_id) is self:
            _REGISTRY.pop(self.page_id, None)
        if _WAITING.get(self.page_id) is self:
            _WAITING.pop(self.page_id, None)
        if self.ig_id and _IG_REGISTRY.get(self.ig_id) is self:
            _IG_REGISTRY.pop(self.ig_id, None)
        for t in list(self._current.values()):
            if t and not t.done():
                t.cancel()
        self._current.clear()
        self._cho.clear()
        if self._task:
            self._task.cancel()
            self._task = None
        if self._client:
            c, self._client = self._client, None
            try:
                asyncio.get_event_loop().create_task(c.aclose())
            except Exception:
                pass


def appsecret_proof(token: str, app_secret: str) -> str:
    """HMAC-SHA256 of the access token keyed by the app secret, as Graph expects it."""
    return hmac.new(str(app_secret).encode(), str(token).encode(), hashlib.sha256).hexdigest()


async def whoami(client, page_id, token, app_secret: str = "") -> dict:
    """Ask Graph which Page this is. {"ok", "username", "bot_name"} or {"ok": False, "error"}.

    With `app_secret` the call carries `appsecret_proof`, which Graph validates whenever it is
    sent: a secret that does not belong to the app the token was made in fails here, at connect
    time, instead of silently failing every webhook signature later."""
    params = {"fields": "id,name", "access_token": token}
    if app_secret:
        params["appsecret_proof"] = appsecret_proof(token, app_secret)
    try:
        r = await client.get(f"{GRAPH}/{page_id}", params=params)
        META_CLOCK.note(r)
        d = r.json() or {}
    except Exception as e:
        return {"ok": False, "net": True,
                "error": localefmt.chu(f"Không nối được Meta: {e}", f"Could not reach Meta: {e}")}
    if d.get("error") or str(d.get("id") or "") != str(page_id):
        e = d.get("error") or {}
        if "appsecret_proof" in str(e.get("message") or ""):
            return {"ok": False, "config": True, "error": localefmt.chu(
                "App secret không khớp với app đã tạo Page access token này. Lấy lại App secret ở "
                "App settings, Basic của ĐÚNG app đó.",
                "The App secret does not belong to the app this Page access token was made in. Copy the "
                "App secret again from App settings, Basic of THAT app.")}
        return {"ok": False, "error": _explain_error(e.get("code"), e.get("message") or "invalid credentials",
                                                     e.get("error_subcode"))}
    return {"ok": True, "username": str(d.get("id") or ""), "bot_name": str(d.get("name") or "")}


async def _subscribe(client, page_id, token, fields) -> dict:
    try:
        r = await client.post(f"{GRAPH}/{page_id}/subscribed_apps",
                              params={"subscribed_fields": fields, "access_token": token})
        d = r.json() or {}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    if d.get("error") or not d.get("success"):
        e = d.get("error") or {}
        return {"ok": False, "error": _explain_error(e.get("code"), e.get("message") or "subscribe failed",
                                                     e.get("error_subcode"))}
    return {"ok": True}


async def subscribe_page(client, page_id, token) -> dict:
    """Make the Page deliver `messages` and `messaging_postbacks` (and `feed`, for comments, and `standby`, for chats
    another app holds) to this app's webhook. {"ok", "feed", "error"}.

    Without this the app's webhook is set up but the Page never calls it, and the bot looks
    healthy while hearing nothing. Calling it again is harmless. `feed` needs permissions an older
    token may lack, and Meta refuses the whole call then, so it is tried first and dropped on
    failure: messages must never be lost over comments."""
    base = SUBSCRIBED_FIELDS + "," + ECHO_FIELD + "," + REFERRAL_FIELD
    d = await _subscribe(client, page_id, token, base + "," + STANDBY_FIELD + "," + FEED_FIELD)
    if d.get("ok"):
        return {"ok": True, "feed": True}
    feed_err = d.get("error", "")
    for fields in (base + "," + STANDBY_FIELD, base, SUBSCRIBED_FIELDS + "," + ECHO_FIELD, SUBSCRIBED_FIELDS):
        d = await _subscribe(client, page_id, token, fields)
        if d.get("ok"):
            return {"ok": True, "feed": False, "feed_error": feed_err}
    return {"ok": False, "feed": False, "error": d.get("error", "")}


async def unsubscribe_page(client, page_id, token) -> dict:
    """Stop the Page calling this app's webhook (0.446.0, Disconnect). Best effort: a token that no longer
    works cannot unsubscribe, and the Page is removed from Javis either way."""
    try:
        r = await client.delete(f"{GRAPH}/{page_id}/subscribed_apps", params={"access_token": token})
        d = r.json() or {}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    if d.get("error") or not d.get("success"):
        e = d.get("error") or {}
        return {"ok": False, "error": _explain_error(e.get("code"), e.get("message") or "unsubscribe failed",
                                                     e.get("error_subcode"))}
    return {"ok": True}


# Error codes the owner can act on. https://developers.facebook.com/docs/messenger-platform/error-codes
_WINDOW = ("đã quá 24 giờ kể từ tin cuối người này nhắn cho Page, Messenger không cho trả lời tự do nữa. "
           "Người đó nhắn lại là mở lại cửa sổ 24 giờ",
           "more than 24 hours since this person last wrote to the Page, so Messenger no longer allows a "
           "free reply. The window reopens when they write again")
# Meta also answers code 200 when it blocked the whole app, or cut the app off from the account that connected
# the Page. Neither is development mode, so these are matched by subcode or Meta's message before the bare code.
_APP_BLOCKED = ("Meta đã hạn chế hoặc chặn app này, nên mọi Page dùng app đều không nhận, không gửi được tin. "
                "Vào Meta for Developers (developers.facebook.com), mở app, xem các cảnh báo của app và làm theo "
                "để gỡ chặn",
                "Meta has restricted or blocked this app, so no Page on it can receive or send messages. Open the "
                "app in Meta for Developers (developers.facebook.com), check its alerts and follow them to lift "
                "the block")
_APP_USER_CUT = ("Facebook không cho app này làm thay tài khoản đã kết nối Page nữa (tài khoản đó đã gỡ app, "
                 "hoặc không còn quyền trong app). Kết nối lại Page là dùng tiếp được",
                 "Facebook no longer lets this app act for the account that connected the Page (that account "
                 "removed the app or lost its role on it). Connect the Page again to keep using it")
_ERRORS_BY_TEXT = (("api access blocked", _APP_BLOCKED), ("cannot call api for app", _APP_USER_CUT))
_ERRORS = {
    5258005: _APP_BLOCKED,
    1545041: _WINDOW,
    2018278: _WINDOW,
    2018300: ("một app khác hoặc Hộp thư Trang đang giữ quyền trả lời chat này nên Meta không cho bot gửi. Muốn bot trả "
              "lời: trong Meta Business Suite, Cài đặt, Tin nhắn nâng cao, chọn app của Javis là app nhận tin",
              "another app or the Page inbox controls this chat, so Meta does not let the bot send. For the bot to "
              "answer: in Meta Business Suite, Settings, Advanced messaging, make the Javis app the one that receives "
              "messages"),
    551: ("người này hiện không nhận được tin (đã chặn Page hoặc tài khoản không còn)",
          "this person cannot receive messages right now (blocked the Page or the account is gone)"),
    190: ("Page access token hết hạn hoặc sai. Tạo lại token cho Page trong app Meta rồi dán lại",
          "the Page access token expired or is wrong. Generate a new one for the Page in the Meta app and paste it again"),
    200: ("app chưa có quyền nhắn tin cho người ngoài. Khi app còn ở chế độ phát triển, chỉ người có vai trò "
          "trong app (admin, developer, tester) nhận được trả lời: chuyển app sang Live, vẫn bị thì nộp xét duyệt "
          "pages_messaging",
          "the app may not message people outside it yet. While the app is in development mode only people with "
          "a role on it (admin, developer, tester) get replies: switch the app to Live, and if it persists submit "
          "pages_messaging for App Review"),
    10: ("app chưa đủ quyền cho việc này (thường là chưa qua xét duyệt pages_messaging, hoặc ngoài cửa sổ 24 giờ)",
         "the app lacks permission for this (usually pages_messaging not approved yet, or outside the 24-hour window)"),
    100: ("tham số sai, thường là Page id không đúng với token", "invalid parameter, usually a Page id that does not match the token"),
    10900: ("bình luận này đã được nhắn riêng một lần rồi, Messenger chỉ cho nhắn riêng một lần mỗi bình luận. "
            "Khách trả lời tin đó thì tiếp tục trò chuyện trong hội thoại Messenger",
            "this comment already got its one private message, Messenger allows one per comment. When the person "
            "answers it, carry on in the Messenger chat"),
    10903: ("bình luận này không nhắn riêng được nữa (quá 7 ngày, hoặc đã bị xoá hay ẩn)",
            "this comment can no longer get a private message (older than 7 days, or deleted or hidden)"),
    613: ("vượt hạn mức gửi của Messenger, thử lại sau", "Messenger rate limit reached, try again later"),
    1200: ("Messenger tạm thời không gửi được, thử lại sau", "Messenger could not send for now, try again later"),
}


def _about_this_person(result) -> bool:
    """A refusal about one person only (they blocked the Page, their account is gone): the inbox marks the answer, the
    owner's bell stays quiet, because nothing on the bot needs fixing."""
    return str((result or {}).get("code")) == "551"


def _explain_error(code, fallback="", subcode=None) -> str:
    text = str(fallback or "").lower()
    for needle, vi_en in _ERRORS_BY_TEXT:
        if needle in text:
            tag = f" ({code})" if code else ""
            return localefmt.chu(vi_en[0] + tag, vi_en[1] + tag)
    for c in (subcode, code):
        try:
            ci = int(c)
        except Exception:
            continue
        vi_en = _ERRORS.get(ci)
        if vi_en:
            return localefmt.chu(f"{vi_en[0]} ({ci})", f"{vi_en[1]} ({ci})")
    return f"{fallback or 'error'}" + (f" ({code})" if code else "")
