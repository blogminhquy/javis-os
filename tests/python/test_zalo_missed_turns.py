"""Read a paginated live backlog after a reconnect. No remote Zalo or model calls."""
from _paths import SERVER  # noqa: F401
import asyncio
import os
import tempfile
import time

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-zalo-replay-")
import zalo_personal_channel as zc  # noqa: E402

CONN = {"id": "zp-test", "label": "Zalo", "connector_id": "zalo"}
cid = CONN["id"]
now = time.time()
pages = []
sent = []


class Bot:
    async def xu_ly(self, event):
        sent.append(event["external_message_id"])


def msg(mid, thread, ago=600, own=False, group=True):
    return {"threadId": thread, "from": "me" if own else "member", "type": "text",
            "text": "Question " + mid, "id": mid, "ts": int((now - ago) * 1000),
            "isSelf": own, "threadType": int(group)}


async def fake_api(conn, name, args):
    if name != "zalo_get_messages":
        return {}
    return {"messages": pages.pop(0), "hasMore": bool(pages), "cursor": args.get("since", 0) + 1}


async def test_reconnect():
    zc._goi = fake_api
    zc._epoch = lambda conn: 1
    zc._BOTS[cid] = Bot()
    zc._TT[cid] = {"bot_since": now - 7200}
    zc.MAX_TRANG = 1
    backlog = [msg("stale", "g0", ago=3700), msg("answered", "g1"), msg("waiting", "g2"),
               msg("private", "dm", group=False), msg("superseded", "g3"), msg("", "g4")]
    pages.extend([backlog, [msg("staff", "g1", 300, own=True), msg("live", "g3", 1)]])
    await zc.doc_mot_lan(CONN)
    await asyncio.sleep(0)
    assert not sent, sent
    assert len(zc._TT[cid]["replay"]) == 4
    await zc.doc_mot_lan(CONN)
    await asyncio.sleep(0)
    assert sorted(sent) == ["live", "private", "waiting"], sent
    zc._epoch = lambda conn: 2
    pages.append(backlog)
    await zc.doc_mot_lan(CONN)
    await asyncio.sleep(0)
    assert sorted(sent) == ["live", "private", "waiting"], sent
    assert "replay" not in zc._TT[cid]
    for i in range(zc.REPLAY_MAX + 5):
        ev = zc.chuan_hoa_tin(CONN, msg(str(i), "g5", 600 - i), {})
        zc._deliver_or_queue(CONN, ev)
    assert len(zc._TT[cid]["replay"]) == zc.REPLAY_MAX
    assert zc._TT[cid]["replay"][0]["external_message_id"] == "5"
    zc.huy_dang_ky_bot(cid)
    assert "replay" not in zc._TT[cid]


asyncio.run(test_reconnect())
print("OK - bounded live replay with staff, pagination, quiet wait and reconnect")
