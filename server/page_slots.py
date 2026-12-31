"""Places on a core page where an installed pack draws its own part (2026-12-22).

A pack plugin names one script of its own (`/ext/<its slug>/<file>.js`) for a slot of a core page
(`ctx.register_page_slot`). The page loads that script once and hands it the element and what the slot is about
(page-slots.js, `window.JavisPageSlots`). With no pack, nothing is loaded and the page is exactly as before.

Slots:
- "chatbot.channel_account": under the head of one nick or Page on the Chatbot page's Channels tab (inbox-channels.js),
  with {channel_account: "<channel>:<external id>", name, channel}. For who looks after a channel and a button to hand
  it to someone (Javis Business).
- "team.settings" (2026-12-31): in the settings of one team on the Team page (teams.js), under its people and AI
  coworkers, with {team_id, name, everywhere, may, owner}. For what being in the team gives (Javis Business).

The script draws with `window.JavisPageSlots.register(slot, fn)`, `fn(el, data)`; the element is the pack's alone and
is dropped when the page redraws. The owner's page asks for the list with GET /ui/page-slots; the page of any other
account asks GET /me/page-slots and gets only the scripts registered with `people=True`."""
from __future__ import annotations

import re
import threading

SLOTS = ("chatbot.channel_account", "team.settings")
_SCRIPT = re.compile(r"^/ext/([A-Za-z0-9._-]{1,64})/[A-Za-z0-9._/-]{1,200}\.js$")

_lock = threading.Lock()
_scripts: dict = {}          # slot -> {plugin slug: (script path, drawn for other accounts too)}


def register(slug, slot, script, people: bool = False) -> None:
    """Raises ValueError for an unknown slot, or a script that is not a .js under the plugin's own /ext/<slug>/."""
    slug, slot, script = str(slug or ""), str(slot or ""), str(script or "")
    if slot not in SLOTS:
        raise ValueError(f"unknown page slot {slot!r}; known: {', '.join(SLOTS)}")
    m = _SCRIPT.match(script)
    if not m or m.group(1) != slug or ".." in script or "//" in script:
        raise ValueError(f"a page slot script must be a .js file under /ext/{slug}/")
    with _lock:
        _scripts.setdefault(slot, {})[slug] = (script, people is True)


def unregister(slug) -> None:
    slug = str(slug or "")
    with _lock:
        for by in _scripts.values():
            by.pop(slug, None)


def listing(people: bool = False) -> list:
    """[{"slot", "plugin", "src"}], in a fixed order. `people`: only what is drawn for accounts other than the owner."""
    with _lock:
        return [{"slot": slot, "plugin": slug, "src": src}
                for slot in SLOTS for slug, (src, for_people) in sorted((_scripts.get(slot) or {}).items())
                if for_people or not people]
