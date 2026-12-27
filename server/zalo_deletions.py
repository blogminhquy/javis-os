"""Personal Zalo deletion notices shared by the live adapter and the inbox upgrade."""
import hashlib
import json
import re

import localefmt


# javis-zalo flattens non-text content to "[chat.delete: ...]" or just "[chat.delete]"
# for a large payload. Never interpret a customer's ordinary text as a control event.
_WRAPPER = re.compile(r"^\s*\[(chat\.(?:delete|undo|recall|revoke))\s*[:\]]", re.I)
_RECALL = {"chat.undo", "chat.recall", "chat.revoke", "undo", "recall", "revoke"}


def recall_ids(msg: dict) -> list:
    """The ids of the message a recall event takes back: Zalo's own (`globalMsgId`) and the sender's client id, written
    `cli:<id>`. javis-zalo 1.19.0 hands them over in `recall`; older copies leave them in the payload (#2686)."""
    named = msg.get("recall") if isinstance(msg.get("recall"), dict) else {}
    data = _payload(msg)
    data = data if isinstance(data, dict) else {}
    out = [str(named.get("msgId") or data.get("globalMsgId") or "")]
    cli = str(named.get("cliMsgId") or data.get("cliMsgId") or "")
    out.append("cli:" + cli if cli and cli != "0" else "")
    return [i for i in out if i.removeprefix("cli:").isdigit() and i != "0"]


def kind(msg: dict) -> str:
    if isinstance(msg.get("recall"), dict):
        return "recall"
    att = msg.get("attachment")
    for value in (msg.get("type"), msg.get("msgType"), msg.get("message_type"),
                  att.get("type") if isinstance(att, dict) else None):
        name = str(value or "").strip().lower()
        if name in _RECALL:
            return "recall"
        if name == "chat.delete":
            return "delete"
    data = msg.get("content") or msg.get("text")
    if isinstance(data, dict) and data.get("deleteMsg") and data.get("globalMsgId"):
        return "recall"
    category = str(msg.get("type") or msg.get("msgType") or msg.get("message_type") or "").lower()
    if category in ("other", "attachment") and isinstance(data, str):
        match = _WRAPPER.match(data)
        if match:
            return "recall" if match[1].lower() in _RECALL else "delete"
    return ""


def _payload(msg: dict):
    data = msg.get("content") or msg.get("text")
    if isinstance(data, str):
        raw = data.strip()
        match = _WRAPPER.match(raw)
        if match:
            raw = raw[match.end():-1]
        try:
            return json.loads(raw)
        except (ValueError, RecursionError):
            return None
    return data


def notice(msg: dict, event: str, external_id: str, created_at: float) -> dict:
    data = _payload(msg)
    parts = data if isinstance(data, list) else [data]
    # zca-js identifies Undo by content.deleteMsg. The numeric type/actionType in
    # chat.delete and the sender's identity alone do not establish the scope.
    if isinstance(data, dict) and data.get("deleteMsg"):
        event = "recall"
    if event == "recall":
        text = localefmt.chu("Tin nhắn đã được thu hồi", "Message recalled")
    elif msg.get("onlyMe") in (True, "1") or (
            parts and all(isinstance(p, dict) and p.get("onlyMe") in (True, "1") for p in parts)):
        event = "delete_local"
        text = localefmt.chu("Tin nhắn đã được xóa ở phía bạn", "Message deleted for you")
    else:
        text = localefmt.chu("Tin nhắn đã bị xóa", "Message deleted")

    ids = recall_ids(msg) if event == "recall" else []
    if not external_id or external_id == "0":
        # Live timestamps are receive times. Prefer the targets, then the client
        # event id. A conversation already scopes the store's unique index.
        targets = [str(p.get("globalDelMsgId") or p.get("clientDelMsgId") or p.get("globalMsgId") or "")
                   for p in parts if isinstance(p, dict)]
        identity = sorted(targets) if targets and all(targets) else msg.get("cliMsgId")
        if not identity:
            # The inbox keeps seconds while javis-zalo sends milliseconds.
            identity = [created_at, data or msg.get("text")]
        digest = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
        external_id = f"zalo:{event}:{digest}"
    return {"sender_type": "system", "sender_id": "", "sender_name": "", "message_type": "text",
            "text": text, "external_message_id": external_id,
            "metadata": dict({"zalo_event": event}, **({"recalled_ids": ids} if ids else {}))}
