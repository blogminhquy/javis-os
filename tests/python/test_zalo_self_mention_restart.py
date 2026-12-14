"""Zalo self @mention survives a Javis restart without widening group replies.

    python tests/run.py zalo_self_mention_restart     (no network)
"""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import os
import stat
import tempfile
import time
from pathlib import Path

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-zalo-self-")
import zalo_personal_channel as zc  # noqa: E402

_fails = []


def check(name, ok):
    print(("ok   " if ok else "FAIL ") + name)
    if not ok:
        _fails.append(name)


root = Path(tempfile.mkdtemp(prefix="javis-self-id-test-"))
zc._SELF_ID_PATH = root / "self-ids.json"
conn = "conn-lynx"
own = "912345678901234567"
other = "823456789012345678"
group = "776655443322110099"

# A trusted group echo is the only source of a persisted identity.
zc._ID_MINH.clear()
zc._hoc_danh_tinh(conn, {"from": own, "threadId": group, "threadType": 1,
                           "senderName": "Mika", "isSelf": True})
check("trusted own group echo is cached", zc._cached_self_uid(conn) == own)
if os.name == "posix":
    check("identity cache has owner-only permissions",
          stat.S_IMODE(zc._SELF_ID_PATH.stat().st_mode) == 0o600)

zc._ID_MINH.clear()  # Same effect as a process restart.
event = {"text": "@Mika cười giè", "metadata": {"mentions": [own]}}
tag, reply = zc.nhan_dien_goi(conn, event, ten_khac=("Lynx",))
check("real direct mention still targets Mika after restart", tag and not reply)

zc._ID_MINH.clear()
check("tag of another human is not a bot mention",
      zc.nhan_dien_goi(conn, {"text": "@Đạt cười giè",
                               "metadata": {"mentions": [other]}}, ("Lynx",)) == (False, False))
check("plain text @Mika without structured mention is not trusted",
      zc.nhan_dien_goi(conn, {"text": "@Mika cười giè", "metadata": {}}, ("Lynx",)) == (False, False))
check("a rounded/nearby long ID is not considered equal",
      zc.nhan_dien_goi(conn, {"text": "@Mika", "metadata": {"mentions": [own[:-1] + "8"]}},
                       ("Lynx",)) == (False, False))
check("a mixed mention including Mika is recognized",
      zc.nhan_dien_goi(conn, {"text": "@Đạt @Mika giúp với",
                               "metadata": {"mentions": [other, own]}}, ("Lynx",))[0])

# Private chat self echoes are not a safe source of an account UID.
zc._ID_MINH.clear()
zc._SELF_ID_PATH.unlink()
zc._hoc_danh_tinh(conn, {"from": other, "threadId": "999999999999999999", "threadType": 0,
                           "senderName": "Someone", "isSelf": True})
check("private self echo is not cached", not zc._SELF_ID_PATH.exists())

# A new confirmed self UID invalidates an old, cached identity, failing closed.
zc._ID_MINH.clear()
zc._hoc_danh_tinh(conn, {"from": own, "threadId": group, "threadType": 1,
                           "senderName": "Mika", "isSelf": True})
zc._ID_MINH.clear()
zc.nhan_dien_goi(conn, event, ("Lynx",))  # Restore old cached identity.
zc._hoc_danh_tinh(conn, {"from": other, "threadId": group, "threadType": 1,
                           "senderName": "Other", "isSelf": True})
check("identity disagreement clears the durable UID",
      zc._cached_self_uid(conn) == "" and zc._ID_MINH[conn]["uid"] == "")
check("conflicted identity does not re-learn a stale ID",
      zc.nhan_dien_goi(conn, event, ("Lynx",)) == (False, False))

# Cache must not become trusted if expired or corrupted.
zc._ID_MINH.clear()
zc._SELF_ID_PATH.write_text(json.dumps({conn: {"uid": own, "ts": time.time() - 31 * 86400}}),
                            encoding="utf-8")
check("expired self ID is ignored", zc._cached_self_uid(conn) == "")
zc._SELF_ID_PATH.write_text("not-json", encoding="utf-8")
check("invalid cache is ignored", zc._cached_self_uid(conn) == "")

# Issue #2287: no echo yet and no cache. The connection's session folder records the one account signed in there.
home = root / "session-home"
(home / ".zalo-agent-cli").mkdir(parents=True)
(home / ".zalo-agent-cli" / "accounts.json").write_text(
    json.dumps({"accounts": [{"ownId": own, "name": "Mika Shop"}]}), encoding="utf-8")
_real_conn = zc.ket_noi_theo_id
zc.ket_noi_theo_id = lambda cid: {"id": cid, "env": {"HOME": str(home)}} if cid == conn else None
zc._ID_MINH.clear()
zc._SELF_ID_PATH.unlink(missing_ok=True)
check("a structured tag of the bot is recognized from the session registry before any echo",
      zc.nhan_dien_goi(conn, {"text": "@Mika Shop giá bao nhiêu", "metadata": {"mentions": [own]}},
                       ("Lynx",))[0])
zc._ID_MINH.clear()
check("the registry's display name recognizes a text tag of the bot",
      zc.nhan_dien_goi(conn, {"text": "@Mika Shop giá bao nhiêu", "metadata": {}}, ("Lynx",))[0])
zc._ID_MINH.clear()
check("a tag of another person is still not the bot",
      zc.nhan_dien_goi(conn, {"text": "@Đạt ơi", "metadata": {"mentions": [other]}}, ("Lynx",)) == (False, False))
# Echoes that disagree: the registry settles it only with an id the echoes showed.
zc._ID_MINH.clear()
zc._hoc_danh_tinh(conn, {"from": own, "threadId": group, "threadType": 1, "senderName": "Mika Shop"})
zc._hoc_danh_tinh(conn, {"from": other, "threadId": group, "threadType": 1, "senderName": "Other"})
check("disagreeing echoes are settled by the registry's own id",
      zc.nhan_dien_goi(conn, event, ("Lynx",))[0] and zc._ID_MINH[conn]["uid"] == own)
zc._ID_MINH.clear()
zc._hoc_danh_tinh(conn, {"from": other, "threadId": group, "threadType": 1, "senderName": "Other"})
zc._hoc_danh_tinh(conn, {"from": "834567890123456789", "threadId": group, "threadType": 1, "senderName": "X"})
zc.nhan_dien_goi(conn, event, ("Lynx",))
check("a registry id the echoes never showed does not override a disagreement", not zc._ID_MINH[conn]["uid"])
# Two accounts in one folder, or no folder: unknown, as before.
(home / ".zalo-agent-cli" / "accounts.json").write_text(json.dumps({"accounts": [
    {"ownId": own, "name": "Mika Shop"}, {"ownId": other, "name": "Other"}]}), encoding="utf-8")
zc._ID_MINH.clear()
check("a folder with two accounts names no one",
      zc.nhan_dien_goi(conn, event, ("Lynx",)) == (False, False))
zc.ket_noi_theo_id = lambda cid: {"id": cid, "env": {}}
zc._ID_MINH.clear()
check("a connection without its own session folder names no one",
      zc.nhan_dien_goi(conn, event, ("Lynx",)) == (False, False))
zc.ket_noi_theo_id = _real_conn

print()
if _fails:
    print(f"{len(_fails)} FAIL")
    raise SystemExit(1)
print("ALL PASS")
