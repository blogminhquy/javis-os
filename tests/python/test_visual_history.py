"""Exercise the same turn persistence and paginated history used by the dashboard."""
from _paths import ROOT, SERVER  # noqa
import asyncio
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp(prefix="javis-history-")
import main
import sessions


def test_history():
    with tempfile.TemporaryDirectory() as tmp:
        store = sessions.SessionStore(Path(tmp)/"sessions.db")
        sid = store.create_session(brain=tmp)
        card = '<!-- JAVIS_CARD: {"type":"checklist","items":[{"label":"Shoes"}]} -->'
        ask = '<!-- JAVIS_ASK: {"question":"Ready?","options":[{"label":"Yes"}]} -->'
        buttons = '<!-- JAVIS_CARD: {"type":"buttons","buttons":[{"label":"OK","reply":"hidden"}]} -->'
        with patch.object(main, "get_store", return_value=store), patch.object(main, "log_conversation") as log:
            asyncio.run(main._persist_turn(store, sid, tmp, "Prepare", "First\n"+card+"\nLast\n"+ask+buttons))
            plain = store.get_messages(sid)[0]
            assert "JAVIS_" not in str(plain) and "Shoes" in plain["content"]
            assert log.call_args.args[-1] == plain["content"]
            for data in (main.sessions_get(sid, limit=30, tools=0),
                         main.sessions_messages(sid, limit=30, before_id=None, before_ts=None, tools=0)):
                msg = data["messages"][0]
                assert msg["content_sha"] == plain["content_sha"]
                visual = msg.get("visual_content", "")
                assert card in visual and "JAVIS_ASK" not in visual and "hidden" not in visual
                assert visual.index("First") < visual.index(card) < visual.index("Last")
            store.replace_last_message(sid,"assistant","Updated")
            assert not store.get_messages_page(sid, with_tools=False)["messages"][0].get("visual_content")
        store.close()


if __name__ == "__main__":
    test_history()
    print("OK")
