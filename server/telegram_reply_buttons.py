"""Tap buttons under a message of the owner's Telegram bot (issue #2184).

An answer, a reminder or a background report that ends with a JAVIS_ASK block or a JAVIS_CARD buttons block is drawn
on the owner's Telegram as an inline keyboard (`channel_context.reply_buttons` reads the block). A tap counts as the
owner sending that button's reply in the chat.

Telegram gives a button at most 64 bytes of callback data, so a message's buttons are kept here under a short id and
the button carries `rp:<id>:<n>`. Each set remembers the chat it was sent to and expires after `TTL_S`. A tap takes the
whole set out, so one message cannot be answered twice even by a second tap that arrives before the keyboard is gone.

Stored in <STATE_DIR>/telegram_reply_buttons.json, small and rewritten atomically, so buttons survive a restart.
"""
from __future__ import annotations

import json
import os
import secrets
import tempfile
import threading
import time
from pathlib import Path

FILE = "telegram_reply_buttons.json"
PREFIX = "rp:"
TTL_S = 7 * 24 * 3600      # a draft sent in the evening is often approved the next day
MAX_SETS = 300             # oldest sets go first past this, so the file stays small
LABEL_MAX = 60             # Telegram cuts long button text anyway
CHOSEN_REPLY_MAX = 100     # how much of a button's own reply the "chosen" line shows
REPLY_MAX = 2000
ONE_ROW_CHARS = 24         # labels this short in total fit side by side on a phone

_lock = threading.Lock()


def _path() -> Path:
    from config import STATE_DIR
    return Path(STATE_DIR) / FILE


def _load() -> dict:
    try:
        d = json.loads(_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _save(d: dict) -> None:
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=FILE + ".", suffix=".tmp", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
        os.replace(tmp, p)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _prune(d: dict, now: float) -> dict:
    live = {k: v for k, v in d.items() if isinstance(v, dict) and float(v.get("exp") or 0) > now}
    if len(live) > MAX_SETS:
        keep = sorted(live, key=lambda k: float(live[k].get("exp") or 0))[-MAX_SETS:]
        live = {k: live[k] for k in keep}
    return live


def keyboard(chat, buttons: list, now: float = None):
    """Keep `buttons` ([{"label", "reply"}]) for `chat` and return the `reply_markup` to send, or None when there is
    nothing to draw or the store cannot be written (the message then goes out without buttons, never lost)."""
    chat = str(chat or "").strip()
    btns = [dict({"label": str(b.get("label") or "").strip()[:LABEL_MAX], "reply": str(b.get("reply") or "").strip()[:REPLY_MAX]},
                 **({"ask": True} if b.get("ask") else {}))
            for b in (buttons or []) if isinstance(b, dict)]
    btns = [b for b in btns if b["label"] and b["reply"]]
    if not chat or not btns:
        return None
    now = time.time() if now is None else now
    with _lock:
        d = _prune(_load(), now)
        sid = secrets.token_hex(4)
        while sid in d:
            sid = secrets.token_hex(4)
        d[sid] = {"chat": chat, "exp": now + TTL_S, "buttons": btns}
        try:
            _save(d)
        except Exception:
            return None
    keys = [{"text": b["label"], "callback_data": f"{PREFIX}{sid}:{i}"} for i, b in enumerate(btns)]
    # Short labels ("Post" / "Edit" / "Drop") share one row; longer ones get a row each so a phone shows them whole.
    if sum(len(b["label"]) for b in btns) <= ONE_ROW_CHARS:
        return {"inline_keyboard": [keys]}
    return {"inline_keyboard": [[k] for k in keys]}


def take(data: str, chat, now: float = None):
    """The button behind callback data `rp:<id>:<n>` tapped in `chat`: {"label", "reply"}, or None when it is unknown,
    expired, already used, or belongs to another chat. A hit removes the whole set of that message."""
    s = str(data or "")
    if not s.startswith(PREFIX):
        return None
    sid, _, idx = s[len(PREFIX):].partition(":")
    try:
        i = int(idx)
    except ValueError:
        return None
    now = time.time() if now is None else now
    with _lock:
        d = _load()
        ent = d.get(sid)
        if not isinstance(ent, dict) or str(ent.get("chat") or "") != str(chat or "").strip():
            return None
        d.pop(sid, None)
        try:
            _save(_prune(d, now))
        except Exception:
            return None   # could not mark it used: refuse rather than risk running it twice
    btns = ent.get("buttons") or []
    if float(ent.get("exp") or 0) <= now or not (0 <= i < len(btns)):
        return None
    return dict(btns[i])


def chosen_text(hit: dict) -> str:
    """What the "chosen" line under a tapped message says: the label, and the reply the tap sent when it says more.

    A JAVIS_CARD button shows only its label but sends its `reply` as the owner's message, so the owner sees what ran
    ("Post -> Post draft winter-sale.md to the Fanpage"). A JAVIS_ASK option (`ask`) sends its question and label, and
    the question is the message just above, so the label says it all."""
    label = str((hit or {}).get("label") or "").strip()
    reply = " ".join(str((hit or {}).get("reply") or "").split())
    if (hit or {}).get("ask") or not reply or reply.casefold() == label.casefold():
        return label
    if len(reply) > CHOSEN_REPLY_MAX:
        reply = reply[:CHOSEN_REPLY_MAX - 1].rstrip() + "\u2026"
    return f"{label} \u2192 {reply}"
