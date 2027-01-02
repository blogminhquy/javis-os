"""What each account did, without what it said (C10, Javis Business v4, approved 2026-12-20).

The plugin that manages people shows managers and Admins usage and an action log, never content. Two read-only views
over logs the core already keeps, offered to plugins as `ctx.connection_audit` and `ctx.usage_for`:

- `connection_audit(user_ids, since, limit)`: the connection calls of the hub audit (`mcp_audit.jsonl`, written by
  `mcp_hub._guard`), newest first: when, whose turn, which connection and tool, at which level, allowed or not. Never
  the arguments (their key names at most), never the error text or the result, which can carry content.
- `usage_for(user_ids, days)`: per account per day, model calls, tokens and cost from `usage-events.jsonl` (each line
  carries `who.user`, E4a), plus when each account was last active.

Both read their file from the end and stop at the start of the window, so a long history costs nothing: the audit is
two files of at most 5 MB, the usage log grows without end and is never read whole here.

An audit line with no `user_id` is the owner's (the hub only stamps accounts that are not the owner), and so are the
owner's own bots and background work. A line stamped "-" (a turn stamped with nobody) is nobody's and stays "-". A usage line names `owner`, an account id, or nothing (the server's own work,
or a line written before E4a); lines naming nobody are not counted for anyone.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Iterable, Iterator, Optional

import identity

MAX_AUDIT_LIMIT = 1000
MAX_USAGE_DAYS = 90
# Lines are appended in time order, but two writers can land a few seconds apart out of order. A scan stops only after
# a line older than the window by more than this, so a late line just inside the window is still seen.
_ORDER_SLACK_S = 120
_CHUNK = 64 * 1024
# The hub's own non-connection lines (the owner's terminal) are not connection calls and carry the command text.
_NOT_CONNECTIONS = frozenset({"javis-terminal"})
# The keys a plugin may rely on (plugin_api.contract): one action-log entry, one day or total of usage, one account.
AUDIT_KEYS = ("ts", "user_id", "connection", "connector", "label", "tool", "level", "kind", "ok", "args_keys")
USAGE_KEYS = ("turns", "tokens_in", "tokens_out", "cost_usd", "estimated", "plan_turns", "unpriced_turns")
USAGE_ACCOUNT_KEYS = ("days", "total", "last_used")


def _state_dir() -> Path:
    from config import STATE_DIR
    return Path(STATE_DIR)


def _lines_backwards(path: Path) -> Iterator[bytes]:
    """The lines of a file, last first, read in blocks from the end. A missing file gives nothing."""
    try:
        fh = open(path, "rb")
    except OSError:
        return
    with fh:
        fh.seek(0, os.SEEK_END)
        pos = fh.tell()
        rest = b""
        while pos > 0:
            step = min(_CHUNK, pos)
            pos -= step
            fh.seek(pos)
            block = fh.read(step) + rest
            parts = block.split(b"\n")
            rest = parts[0]
            for line in reversed(parts[1:]):
                if line.strip():
                    yield line
        if rest.strip():
            yield rest


def _records_backwards(paths: Iterable[Path]) -> Iterator[dict]:
    for path in paths:
        for raw in _lines_backwards(path):
            try:
                rec = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                continue
            if isinstance(rec, dict):
                yield rec


def _wanted(user_ids) -> Optional[set]:
    """The set of account ids asked for; None asks for every account. Ids that are not ids are dropped, so a list of
    nothing but bad ids asks for nobody."""
    if user_ids is None:
        return None
    if isinstance(user_ids, str):
        user_ids = [user_ids]
    out = set()
    for uid in user_ids or []:
        clean = identity.clean_user_id(uid)
        if clean:
            out.add(clean)
    return out


def _epoch(value) -> Optional[float]:
    """Seconds since the epoch from a number, a datetime or an ISO string; None when it is none of those."""
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, datetime):
        return value.timestamp()
    try:
        return datetime.fromisoformat(str(value).strip()).timestamp()
    except ValueError:
        return None


def _audit_user(raw) -> str:
    """Whose call an audit line records: no `user_id` is the owner's (the hub stamps only other accounts); a valid id
    is that account; anything else, such as identity.NO_ACCOUNT ("-", a turn stamped with nobody), stays NO_ACCOUNT,
    never the owner. Such lines show only when every account is asked for."""
    if raw is None or raw == "":
        return identity.OWNER_ID
    return identity.clean_user_id(raw) or identity.NO_ACCOUNT


def _audit_paths() -> list:
    base = _state_dir() / "mcp_audit.jsonl"
    return [base, base.with_suffix(".jsonl.1")]


def connection_audit(user_ids=None, since=None, limit: int = 200) -> list:
    """The connection calls of the given accounts, newest first: [{ts, user_id, connection, connector, label, tool,
    level, kind, ok, args_keys}].

    `user_ids`: a list of account ids ("owner" for the owner); None for every account, lines of a turn stamped with
    no account included as user_id "-" (identity.NO_ACCOUNT). `since`: epoch seconds, a datetime or an ISO string;
    only calls at or after it. `limit`: at most this many, clamped to 1..1000 (0 gives 1). `ts` is epoch
    seconds. `level` is the access level the call ran at (readonly, safe, full, or a team gate), `kind` what the call
    was classed as (read, write...), `ok` whether it was allowed and did not fail. No arguments, error text or result.
    Never raises: a log that cannot be read gives an empty list."""
    try:
        want = _wanted(user_ids)
        if want is not None and not want:
            return []
        limit = max(1, min(int(200 if limit is None else limit), MAX_AUDIT_LIMIT))
        start = _epoch(since)
        out = []
        for rec in _records_backwards(_audit_paths()):
            ts = _epoch(rec.get("ts"))
            if ts is None:
                continue
            if start is not None and ts < start:
                if ts < start - _ORDER_SLACK_S:
                    break
                continue
            conn = str(rec.get("conn_id") or "")
            if not conn or conn in _NOT_CONNECTIONS:
                continue
            # A call made in a view of an account (account_view.py) is the doing of whoever looked at its screen.
            uid = _audit_user(rec.get("viewer") or rec.get("user_id"))
            if want is not None and uid not in want:
                continue
            keys = rec.get("args_keys")
            out.append({"ts": int(ts), "user_id": uid, "connection": conn,
                        "connector": str(rec.get("connector") or ""), "label": str(rec.get("label") or "")[:120],
                        "tool": str(rec.get("tool") or "")[:120], "level": str(rec.get("mode") or ""),
                        "kind": str(rec.get("cls") or ""), "ok": bool(rec.get("ok")),
                        "args_keys": [str(k)[:60] for k in keys][:40] if isinstance(keys, list) else []})
            if len(out) >= limit:
                break
        return out
    except Exception as e:  # noqa: BLE001 - an activity view never breaks the page that asked
        print(f"[account activity] audit: {type(e).__name__}: {e}", file=__import__("sys").stderr)
        return []


# How a usage line's cost is read (usage_store.record): a per-token API provider is priced by Javis from the price
# table (an estimate, null when the model is not in it), a subscription plan costs the owner nothing per call, a local
# model nothing at all. A line that carries `money` (an execution's own line) says it itself.
def _cost_of(rec: dict):
    """(usd, basis) of one usage line. basis: "estimated", "reported", "plan", "local" or "unknown" (no price)."""
    money = rec.get("money")
    if isinstance(money, dict):
        provenance = str(money.get("provenance") or "")
        amount = money.get("amount")
        if provenance in ("subscription", "subscription_equivalent"):
            return 0.0, "plan"
        if provenance == "local":
            return 0.0, "local"
        if amount is None:
            return 0.0, "unknown"
        return float(amount), "reported" if provenance == "provider_reported" else "estimated"
    import usage_parsers
    provider = str(rec.get("provider") or "").lower()
    if provider == "ollama-local":
        return 0.0, "local"
    if provider not in usage_parsers.PER_TOKEN_PROVIDERS:
        return 0.0, "plan"
    cost = rec.get("cost")
    if cost is None:
        return 0.0, "unknown"
    try:
        return float(cost), "estimated"
    except (TypeError, ValueError):
        return 0.0, "unknown"


def _empty_day() -> dict:
    return {"turns": 0, "tokens_in": 0, "tokens_out": 0, "cost_usd": 0.0, "estimated": False, "plan_turns": 0,
            "unpriced_turns": 0}


def _add(bucket: dict, rec: dict) -> None:
    usd, basis = _cost_of(rec)
    bucket["turns"] += 1
    bucket["tokens_in"] += max(0, int(rec.get("in") or 0))
    bucket["tokens_out"] += max(0, int(rec.get("out") or 0))
    bucket["cost_usd"] += max(0.0, usd)
    if basis == "estimated" and usd > 0:
        bucket["estimated"] = True
    elif basis == "plan":
        bucket["plan_turns"] += 1
    elif basis == "unknown":
        bucket["unpriced_turns"] += 1


def _last_chat(user_id: str) -> Optional[float]:
    """When the account's newest chat last changed, from the session store. None for the owner (its chats have no
    account row) or when nothing is known."""
    if user_id == identity.OWNER_ID:
        return None
    try:
        import sessions
        page = sessions.get_store().user_sessions_page(user_id, limit=1)
        rows = page.get("sessions") or []
        return float(rows[0]["updated_at"]) if rows and rows[0].get("updated_at") else None
    except Exception:  # noqa: BLE001
        return None


def usage_for(user_ids=None, days: int = 7) -> dict:
    """Usage of the given accounts over the last `days` days (today included, clamped to 1..90), from usage-events.jsonl.

    {"from": "YYYY-MM-DD", "to": "YYYY-MM-DD", "accounts": {user_id: {"days": {day: {...}}, "total": {...},
    "last_used": epoch seconds or None}}}. Each day and the total hold `turns` (model calls recorded; an API engine
    records one per tool round), `tokens_in`, `tokens_out`, `cost_usd`, `estimated` (true when any of that cost is
    Javis's own estimate from its price table, not a bill), `plan_turns` (calls on a subscription plan: no cost per
    call to the owner, so 0 here) and `unpriced_turns` (API calls of a model missing from the price table, cost
    unknown). A day also holds `ai_accounts`, {"<card>|<account id>": turns}, when turns ran on an AI account of the
    Models page that was noted for the turn (ai_accounts.py): a turn counts once per account, however many calls it
    made. `last_used` is the newest of the account's last usage
    line in the window and its newest chat. Every
    account asked for has an entry, even with no use. `user_ids` None gives every account seen in the window. Days
    follow the configured time zone. Never raises."""
    try:
        import localefmt
        days = max(1, min(int(7 if days is None else days), MAX_USAGE_DAYS))
        want = _wanted(user_ids)
        today = localefmt.now().date()
        first_day = (today - timedelta(days=days - 1)).strftime("%Y-%m-%d")
        start = datetime.combine(today - timedelta(days=days - 1), datetime.min.time(),
                                 tzinfo=localefmt.tz()).timestamp()
        accounts = {uid: {"days": {}, "total": _empty_day(), "last_used": None} for uid in sorted(want or ())}
        seen_events = set()
        seen_turns = set()
        if want is None or want:
            for rec in _records_backwards([_state_dir() / "usage-events.jsonl"]):
                ts = _epoch(rec.get("ts"))
                if ts is None:
                    continue
                if ts < start:
                    if ts < start - _ORDER_SLACK_S:
                        break
                    continue
                who = rec.get("who") if isinstance(rec.get("who"), dict) else {}
                uid = identity.clean_user_id(who.get("user"))
                if not uid or (want is not None and uid not in want):
                    continue
                if rec.get("event_kind") in ("cli_detail", "execution"):
                    continue
                # A replayed observation (the same request written again) is counted once: the newest copy, read first.
                event_id = rec.get("event_id")
                if event_id:
                    if event_id in seen_events:
                        continue
                    seen_events.add(event_id)
                day = str(rec.get("day") or "")[:10] or datetime.fromtimestamp(ts, localefmt.tz()).strftime("%Y-%m-%d")
                if day < first_day:
                    continue
                entry = accounts.setdefault(uid, {"days": {}, "total": _empty_day(), "last_used": None})
                bucket = entry["days"].setdefault(day, _empty_day())
                _add(bucket, rec)
                ai_key = str(who.get("ai_account") or "")[:200]
                ai_turn = str(who.get("ai_turn") or "")[:40]
                if ai_key and (not ai_turn or (day, ai_key, ai_turn) not in seen_turns):
                    # 2026-12-22: turns per AI account of the Models page, "<card>|<account id>" (ai_accounts.py): the
                    # calls (tool rounds) of one turn count once. A day with none has no such key.
                    if ai_turn:
                        seen_turns.add((day, ai_key, ai_turn))
                    per = bucket.setdefault("ai_accounts", {})
                    per[ai_key] = per.get(ai_key, 0) + 1
                _add(entry["total"], rec)
                if entry["last_used"] is None or ts > entry["last_used"]:
                    entry["last_used"] = ts
        for uid, entry in accounts.items():
            chat = _last_chat(uid)
            if chat is not None and (entry["last_used"] is None or chat > entry["last_used"]):
                entry["last_used"] = chat
            if entry["last_used"] is not None:
                entry["last_used"] = int(entry["last_used"])
            for bucket in [entry["total"], *entry["days"].values()]:
                bucket["cost_usd"] = round(bucket["cost_usd"], 6)
            entry["days"] = dict(sorted(entry["days"].items()))
        return {"from": first_day, "to": today.strftime("%Y-%m-%d"), "accounts": accounts}
    except Exception as e:  # noqa: BLE001
        print(f"[account activity] usage: {type(e).__name__}: {e}", file=__import__("sys").stderr)
        return {"from": "", "to": "", "accounts": {}}

