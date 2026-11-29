"""Remind the owner before a sign-in Javis cannot renew runs out (issue #1926 follow-up).

Most OAuth connections carry a refresh token and stay signed in on their own. Some do not: the Facebook Pages and Meta
Ads connections hold a ~60-day token that Meta lets Javis re-exchange only while it is still valid, and often with the
same end date. When it ran out the Page tools just failed with "Session has expired", weeks after anyone looked.

`connect_health.check_one` (the periodic health sweep, every few minutes, and the Check button) calls `review` for every
signed-in OAuth connection. Within REMIND_DAYS of the end it first tries once a day to push the date back
(`oauth_mcp.try_extend`); when the date still falls in the window it files ONE bell notice per connection and end
date (the dedup key carries both), with the step to reconnect. A reconnect gives a new end date, so a later window
rings again; nothing else does. No token ever reaches a message.
"""
from __future__ import annotations

import asyncio
import sys
import time

import localefmt

REMIND_DAYS = 7
DAY = 86400
_last_try: dict = {}   # conn_id -> time of the last extend attempt (in memory: a restart may try once more, harmless)


_reminded: set = set()   # dedup keys already filed: the inbox drops old read items, which would ring again


def dedup_key(conn_id: str, expires_at: float) -> str:
    """One key per connection and end DAY, so an end date that moves by seconds never rings twice."""
    return f"oauth-expiry:{conn_id}:{int(float(expires_at) // DAY)}"


def days_left(expires_at: float, now: float = None) -> float:
    return (float(expires_at or 0) - (time.time() if now is None else now)) / DAY


def due(info: dict, now: float = None) -> bool:
    """A non-renewable sign-in that ends within REMIND_DAYS (or already ended)."""
    return bool(info) and not info.get("renewable") and bool(info.get("expires_at")) \
        and days_left(info["expires_at"], now) <= REMIND_DAYS


def card_fields(info: dict, now: float = None) -> dict:
    """What the Connections card shows: the end date of a sign-in Javis cannot renew, and whether it is close."""
    if not info or info.get("renewable") or not info.get("expires_at"):
        return {}
    return {"expires_at": float(info["expires_at"]), "expires_soon": due(info, now)}


def card_note(expires_at: float, soon: bool, now: float = None) -> str:
    """One short line for the card's tooltip: the end date, or the days left and the step when it is close."""
    day = time.strftime("%d/%m/%Y", time.localtime(float(expires_at)))
    if not soon:
        return localefmt.chu(f"Đăng nhập dùng được tới {day}", f"Signed in until {day}")
    left = days_left(expires_at, now)
    if left <= 0:
        return localefmt.chu(f"Đăng nhập đã hết hạn ({day}), bấm Kết nối lại",
                             f"Sign-in expired ({day}), click Reconnect")
    n = max(1, int(left + 0.999))
    return localefmt.chu(f"Đăng nhập hết hạn sau {n} ngày ({day}), bấm Kết nối lại",
                         f"Sign-in expires in {n} days ({day}), click Reconnect")


def notice_text(label: str, expires_at: float, now: float = None) -> tuple:
    """(title, body) of the bell notice, in the interface language. Holds the account name and a date only."""
    left = days_left(expires_at, now)
    day = time.strftime("%d/%m/%Y", time.localtime(expires_at))
    name = str(label or "").strip() or localefmt.chu("một kết nối", "a connection")
    if left <= 0:
        title = localefmt.chu(f"Đăng nhập {name} đã hết hạn", f"{name} sign-in has expired")
        body = localefmt.chu(
            f"Phiên đăng nhập của {name} đã hết hạn ngày {day}, các công cụ dùng kết nối này sẽ báo lỗi. "
            "Mở trang Kết nối, bấm Kết nối lại trên thẻ này để đăng nhập lại.",
            f"The {name} sign-in expired on {day}, so the tools that use this connection will fail. "
            "Open the Connections page and click Reconnect on its card to sign in again.")
    else:
        n = max(1, int(left + 0.999))
        title = localefmt.chu(f"Đăng nhập {name} sắp hết hạn", f"{name} sign-in expires soon")
        body = localefmt.chu(
            f"Phiên đăng nhập của {name} sẽ hết hạn sau {n} ngày ({day}) và Javis không tự gia hạn được. "
            "Mở trang Kết nối, bấm Kết nối lại trên thẻ này trước ngày đó để không bị gián đoạn.",
            f"The {name} sign-in expires in {n} days ({day}) and Javis cannot renew it on its own. "
            "Open the Connections page and click Reconnect on its card before then to avoid a gap.")
    return title, body


async def review(conn_id: str, label: str, oauth_mcp, *, inbox=None, now: float = None) -> dict:
    """Check one signed-in OAuth connection: maybe extend, maybe file the reminder. Returns the card fields. Never
    raises."""
    try:
        # The token store is read off the event loop, like the rest of the health check (2026-11-13).
        info = await asyncio.to_thread(oauth_mcp.expiry_info, conn_id)
        t = time.time() if now is None else now
        if due(info, t) and t - _last_try.get(conn_id, 0) >= DAY:
            _last_try[conn_id] = t
            info = await oauth_mcp.try_extend(conn_id) or info
        key = dedup_key(conn_id, info["expires_at"]) if info.get("expires_at") else ""
        if due(info, t) and key not in _reminded:
            if inbox is None:
                import inbox as inbox_module
                inbox = inbox_module
            title, body = notice_text(label, info["expires_at"], t)
            await asyncio.to_thread(inbox.add, body, kind="system", source="connections", level="important",
                                    title=title, dedup=key)
            _reminded.add(key)
        return card_fields(info, t)
    except Exception as e:  # noqa: BLE001 - a reminder must never break the health check it rides on
        print(f"[oauth expiry] {type(e).__name__}: {e}", file=sys.stderr)
        return {}
