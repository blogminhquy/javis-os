"""Tell the owner in the bell when the GitHub brain sync keeps failing (issue #1928).

A failed sync only showed as a status line on the Self-learning page, so a backup that had stopped weeks earlier went
unnoticed until someone opened that page. Now `main._do_backup` hands every result to `record`: it counts failures in a
row in the backup settings, and once a second failure in a row happens it files ONE notice a day in the bell with the
error and the step to take. A success resets the count and marks the notice it filed read, so the bell stops asking. A sync that
found another one running is not counted.

One failure alone does not ring: a dropped connection on one round fixes itself on the next.
"""
from __future__ import annotations

import sys
import time

import localefmt

# Failures in a row before the bell rings.
ALERT_AFTER = 2


def _dedup_key(day: str) -> str:
    return f"backup-failing:{day}"


def record(backup_cfg: dict, result: dict, *, inbox=None, today: str = "") -> dict:
    """Update `backup_cfg` (the `backup` section of the settings, edited in place) with the outcome of one sync and
    file a bell notice when failures repeat. Returns the notice filed, or {}. Never raises."""
    if inbox is None:
        import inbox as inbox_module
        inbox = inbox_module
    day = today or time.strftime("%Y-%m-%d")
    try:
        if result.get("busy"):
            # Another sync holds the lock (a manual "Sync now" during a long scheduled one): not a failure.
            return {}
        if result.get("ok"):
            backup_cfg["fail_streak"] = 0
            filed = str(backup_cfg.pop("alert_key", "") or "")
            if filed:
                # The key of the notice actually filed, which may be from an earlier day than the recovery.
                inbox.read_by_dedup(filed)
            return {}
        streak = int(backup_cfg.get("fail_streak") or 0) + 1
        backup_cfg["fail_streak"] = streak
        if streak < ALERT_AFTER:
            return {}
        error = str(result.get("error") or "").strip()[:300]
        backup_cfg["alert_key"] = _dedup_key(day)
        return inbox.add(localefmt.chu(
            f"Đồng bộ brain với GitHub đã lỗi {streak} lần liên tiếp, bản sao lưu đang không được cập nhật. "
            f"Lỗi gần nhất: {error}\nMở trang Tự học, khung Đồng bộ brain với GitHub, để xem và bấm Đồng bộ ngay.",
            f"Syncing brains with GitHub failed {streak} times in a row, so the backup is not being updated. "
            f"Last error: {error}\nOpen the Self-learning page, Sync brains with GitHub box, to check and click Sync now."),
            kind="system", source="backup", level="important",
            title=localefmt.chu("Sao lưu GitHub đang lỗi", "GitHub backup is failing"),
            dedup=_dedup_key(day))
    except Exception as e:  # noqa: BLE001
        print(f"[backup alert] {type(e).__name__}: {e}", file=sys.stderr)
        return {}
