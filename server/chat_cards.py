"""Text form of a JAVIS_CARD block, for channels that cannot draw it (0.201.0).

The dashboard draws `<!-- JAVIS_CARD: {...} -->` as a chart, a row of number tiles or buttons
(dashboard/chat-card.js). Telegram, Zalo and the other text channels get this plain version instead:
a chart becomes one line per label, tiles become "label: value (delta)", buttons become a numbered
list the person answers with a number, the same way a JAVIS_ASK block degrades.
"""
from __future__ import annotations

import json

MAX_POINTS = 24
MAX_ITEMS = 6
MAX_BUTTONS = 4


def _fmt(v) -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, int):
        return f"{v:,}".replace(",", ".")
    return str(v)


def card_to_text(payload: str) -> str:
    """Plain text for one card; "" when the JSON is broken or the card is empty."""
    try:
        o = json.loads(payload)
    except Exception:
        return ""
    if not isinstance(o, dict):
        return ""
    title = str(o.get("title") or "").strip()
    lines = [f"**{title}**"] if title else []
    kind = o.get("type")

    def rows(key, limit):
        value = o.get(key)
        return value[:limit] if isinstance(value, list) else []

    if kind in ("list", "timeline", "flow", "details", "progress", "gallery", "choice", "checklist", "sources",
                "calculator", "form"):
        fields = kind in ("calculator", "form")
        entries = rows("fields", 6) if fields else rows("items", 24)
        for i, entry in enumerate(entries):
            if not isinstance(entry, dict) or not entry.get("label"):
                continue
            prefix = f"{i + 1}. " if kind in ("choice", "timeline", "flow") else "- "
            if kind == "calculator":
                prefix += chr(97+i) + " = "
            if kind == "checklist":
                prefix += "[x] " if entry.get("done") is True else "[ ] "
            parts = [str(entry["label"])]
            if (fields or kind == "progress") and entry.get("value") is not None:
                parts.append(str(entry["value"]) + ("%" if kind == "progress" else str(entry.get("unit") or "")))
            if entry.get("detail"):
                parts.append(str(entry["detail"]))
            if kind == "sources" and str(entry.get("url")).startswith("https://"):
                parts.append(str(entry["url"]))
            lines.append(prefix + " · ".join(parts))
        if kind == "calculator":
            for result in rows("results", 6):
                if isinstance(result, dict) and result.get("label") and result.get("formula"):
                    lines.append(f"- {result['label']}: {result['formula']} {result.get('unit', '')}".rstrip())
        if len(lines) == int(bool(title)):
            return ""
    elif kind == "table":
        columns = rows("columns", 8)
        if not columns:
            return ""
        for row in rows("rows", 50):
            if isinstance(row, list):
                lines.append("- " + " · ".join(f"{k}: {v}" for k, v in zip(columns, row)))
    elif kind == "chart":
        labels = [str(x) for x in rows("labels", MAX_POINTS)]
        series = [s for s in rows("series", 3) if isinstance(s, dict)]
        if not labels or not series:
            return ""
        names = [str(s.get("name") or "") for s in series]
        for i, lab in enumerate(labels):
            vals = []
            for s, name in zip(series, names):
                data = s["data"] if isinstance(s.get("data"), list) else []
                if i < len(data):
                    vals.append((f"{name} " if len(series) > 1 and name else "") + _fmt(data[i]))
            lines.append(f"- {lab}: " + " / ".join(vals))
    elif kind == "stats":
        items = [i for i in rows("items", MAX_ITEMS) if isinstance(i, dict) and i.get("label")]
        if not items:
            return ""
        for i in items:
            delta = f" ({i['delta']})" if i.get("delta") else ""
            lines.append(f"- {i['label']}: **{i.get('value', '')}**{delta}")
    elif kind == "buttons":
        btns = [b for b in rows("buttons", MAX_BUTTONS) if isinstance(b, dict) and str(b.get("label") or "").strip()]
        if not btns:
            return ""
        for n, b in enumerate(btns, 1):
            lines.append(f"{n}. {str(b['label']).strip()}")
    else:
        return ""
    return "\n".join(lines)
