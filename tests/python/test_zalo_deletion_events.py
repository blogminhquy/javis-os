"""Personal Zalo deletion notices, from the live buffer and the old SQLite inbox."""
from _paths import ROOT  # noqa: F401
import asyncio
import json
import os
import tempfile
import unittest
from unittest.mock import patch

os.environ["JAVIS_STATE_DIR"] = tempfile.mkdtemp()
import conversations as store
import localefmt
import zalo_personal_channel as channel

ACCOUNT = {"id": "z1"}
BODY = [{"type": 3, "actionType": 1, "uidFrom": "123456789012345", "uidTo": "987654321012345",
         "clientDelMsgId": 101, "globalDelMsgId": 202, "destId": "987654321012345"}]
RAW = "[chat.delete: " + json.dumps(BODY) + "]"
EVENT = dict(threadId="g", threadType="group", senderId="123456789012345", senderName="Lan",
             type="chat.delete", text=RAW, id="evt", timestamp=1797600000000)


class DeletionTests(unittest.TestCase):
    def setUp(self):
        store.close()
        self.addCleanup(store.close)
        store.DB_PATH = store.STATE_DIR / (self._testMethodName + ".db")
        localefmt.dat_ngon_ngu_yeu_cau("vi")
        channel._TAY.clear()

    def test_no_raw_payload_or_inferred_scope(self):
        for msg in (EVENT, dict(EVENT, type="other"), dict(EVENT, type="other", msgType="chat.delete", text=BODY),
                    dict(EVENT, text="[chat.delete]"), dict(EVENT, text="[chat.delete: {broken"),
                    dict(EVENT, type="attachment", attachment={"type": "chat.delete"}, text="123456789012345")):
            with self.subTest(msg=msg):
                ev = channel.chuan_hoa_tin(ACCOUNT, msg, {})
                self.assertEqual((ev["sender_type"], ev["message_type"]), ("system", "text"))
                self.assertEqual(ev["text"], "Tin nhắn đã bị xóa")
                self.assertFalse(ev["sender_name"] or ev["sender_id"])
                self.assertNotIn("123456789012345", str(ev["metadata"]))

    def test_only_explicit_scope_and_recall(self):
        for msg, label in [
            (dict(EVENT, onlyMe=1), "Tin nhắn đã được xóa ở phía bạn"),
            (dict(EVENT, text='[chat.delete: [{"onlyMe":true}]]'), "Tin nhắn đã được xóa ở phía bạn"),
            (dict(EVENT, type="chat.undo", text="raw"), "Tin nhắn đã được thu hồi"),
            (dict(EVENT, type="other", text='[chat.recall: {"globalMsgId":202}]'), "Tin nhắn đã được thu hồi"),
            (dict(EVENT, content={"deleteMsg": 1, "globalMsgId": 202}, text=""), "Tin nhắn đã được thu hồi"),
            (dict(EVENT, type="other", content={"deleteMsg": 1, "globalMsgId": 202}, text=""),
             "Tin nhắn đã được thu hồi"),
            (dict(EVENT, type="other", content=RAW, text=""), "Tin nhắn đã bị xóa"),
            (dict(EVENT, onlyMe="0", isSelf=True), "Tin nhắn đã bị xóa"),
        ]:
            with self.subTest(msg=msg):
                self.assertEqual(channel.chuan_hoa_tin(ACCOUNT, msg, {})["text"], label)
        localefmt.dat_ngon_ngu_yeu_cau("en")
        self.assertEqual(channel.chuan_hoa_tin(ACCOUNT, EVENT, {})["text"], "Message deleted")

    def test_replay_is_quiet_even_from_own_phone(self):
        msg = dict(EVENT, id="", isSelf=True)
        another = dict(msg, text=RAW.replace("202", "203"))
        with patch.object(channel, "_giao_cho_bot") as dispatch:
            self.assertEqual(channel._ghi_lo(ACCOUNT, [EVENT, msg, another], {}), (3, 0))
            replay = dict(EVENT, id=None, msgId="evt")
            self.assertEqual(channel._ghi_lo(ACCOUNT, [replay, dict(msg, timestamp=1797600001000)], {}), (0, 2))
            dispatch.assert_not_called()
        self.assertNotIn(("z1", "g"), channel._TAY)
        row = store._conn().execute("SELECT * FROM conversations").fetchone()
        self.assertEqual((row["unread_count"], row["message_count"], row["last_sender_type"]), (0, 3, "system"))
        self.assertEqual(row["last_message"], "Tin nhắn đã bị xóa")

    def test_old_inbox_and_preview_without_touching_real_text(self):
        # Seed the pre-upgrade database, including a truncated list preview.
        db = store._conn()
        db.execute("DELETE FROM sync_state")
        db.commit()
        old = dict(channel="zalo_personal", account_id="z1", external_chat_id="g", chat_type="group",
                   external_message_id="evt", sender_type="customer", sender_id="123456789012345",
                   sender_name="Lan", message_type="other", text=RAW, created_at=1797600000,
                   metadata={"lich_su": True})
        old["text"] = RAW.replace("123456789012345", "1" * 60)
        cid = store.ghi_su_kien(old)["conversation_id"]
        store.ghi_su_kien(dict(old, external_chat_id="u", message_type="text"))
        store.ghi_su_kien(dict(old, channel="telegram", external_chat_id="tg"))
        store.close()
        db = store._conn()
        row = store.tin_nhan(cid)[0]
        self.assertEqual((row["sender_type"], row["message_type"], row["text"]),
                         ("system", "text", "Tin nhắn đã bị xóa"))
        self.assertFalse(row["sender_id"] or row["sender_name"])
        conv = db.execute("SELECT * FROM conversations WHERE id=?", (cid,)).fetchone()
        self.assertEqual((conv["last_message"], conv["last_sender_type"]), (row["text"], "system"))
        self.assertTrue(row["metadata"]["lich_su"])
        self.assertEqual(db.execute("SELECT count(*) FROM messages WHERE text=?", (old["text"],)).fetchone()[0], 2)
        self.assertEqual(channel._ghi_lo(ACCOUNT, [EVENT], {}), (0, 1))
        self.assertEqual(len(store.tin_nhan(cid)), 1)

    def test_history_import_then_live_then_private_catch_up(self):
        history = dict(EVENT, id=None, msgId="evt")
        with patch.object(channel, "ket_noi_theo_id", return_value=ACCOUNT), \
                patch.object(channel, "_nap_ten", return_value={}), \
                patch.object(channel, "_goi", return_value={"messages": [history]}), \
                patch.object(channel, "_giao_cho_bot") as dispatch:
            self.assertEqual(asyncio.run(channel.nhap_lich_su("z1"))["so_tin"], 1)
            self.assertEqual(asyncio.run(channel.nhap_lich_su("z1"))["so_tin"], 0)
            self.assertEqual(channel._ghi_lo(ACCOUNT, [EVENT], {}), (0, 1))
            dm = dict(history, threadType="dm", threadId="private", isSelf=True)
            self.assertEqual(channel.catch_up(ACCOUNT, [dm], now=1797600000), 1)
            self.assertEqual(channel.catch_up(ACCOUNT, [dm], now=1797600000), 0)
            self.assertNotIn(("z1", "private"), channel._TAY)
            dispatch.assert_not_called()
        rows = store._conn().execute("SELECT sender_type, text FROM messages").fetchall()
        self.assertEqual([tuple(r) for r in rows], [("system", "Tin nhắn đã bị xóa")] * 2)

    def test_old_placeholder_without_ids_matches_millisecond_replay(self):
        db = store._conn()
        db.execute("DELETE FROM sync_state")
        db.commit()
        old = dict(channel="zalo_personal", account_id="z1", external_chat_id="g", chat_type="group",
                   sender_type="human", message_type="other", text="[chat.delete]", created_at=1797600000)
        cid = store.ghi_su_kien(old)["conversation_id"]
        store.ghi_su_kien(dict(old, text="Still here", message_type="text", created_at=1797600001))
        store.close()
        msg = dict(EVENT, id="", isSelf=True, text="[chat.delete]")
        self.assertEqual(channel._ghi_lo(ACCOUNT, [msg], {}), (0, 1))
        self.assertEqual(store._conn().execute("SELECT last_message FROM conversations WHERE id=?", (cid,)).fetchone()[0],
                         "Still here")

    def test_real_text_and_reactions_are_preserved(self):
        word = channel.chuan_hoa_tin(ACCOUNT, dict(EVENT, type="text"), {})
        self.assertEqual((word["sender_type"], word["text"]), ("customer", RAW))
        reaction = channel.chuan_hoa_tin(ACCOUNT, dict(EVENT, type="reaction", text="", reaction={"emoji": "❤️"}), {})
        self.assertEqual(reaction["metadata"]["reaction"]["emoji"], "❤️")

    # ---- a recall takes the words back (#2686) ----
    def say(self, id_="5001", text="so tai khoan bi mat", chat="g", account=ACCOUNT, cli="91", **kw):
        msg = dict(threadId=chat, threadType="group", senderId="1", senderName="Lan", type="text", text=text, id=id_,
                   cliMsgId=cli, timestamp=1797600000000, **kw)
        with patch.object(channel, "_giao_cho_bot"):
            return channel._ghi_lo(account, [msg], {})

    def undo(self, chat="g", account=ACCOUNT, target="5001", cli="91", **kw):
        msg = dict(threadId=chat, threadType="group", senderId="1", senderName="Lan", type="undo", text="", id="7001",
                   recall={"msgId": target, "cliMsgId": cli}, timestamp=1797600005000, **kw)
        with patch.object(channel, "_giao_cho_bot") as dispatch:
            res = channel._ghi_lo(account, [msg], {})
        dispatch.assert_not_called()
        return res

    def rows(self):
        return [dict(r) for r in store._conn().execute("SELECT * FROM messages ORDER BY id").fetchall()]

    def test_recall_blanks_the_message_everywhere(self):
        self.say()
        cid = self.rows()[0]["conversation_id"]
        store.set_message_pin(cid, self.rows()[0]["id"], "pin")
        for _ in range(2):          # the event can come twice
            self.undo()
        rows = self.rows()
        self.assertEqual([(r["sender_type"], r["text"]) for r in rows], [("customer", "Tin nhắn đã được thu hồi")])
        self.assertEqual(store.recalled_ids(cid), [rows[0]["id"]])
        conv = dict(store._conn().execute("SELECT * FROM conversations").fetchone())
        self.assertNotIn("bi mat", json.dumps(conv, ensure_ascii=False, default=str) + json.dumps(rows, default=str))
        self.assertEqual(conv["last_message"], "Tin nhắn đã được thu hồi")

    def test_recall_takes_the_quoted_copies_too(self):
        quote = {"msgId": "5001", "cliMsgId": "91", "senderName": "Lan", "text": "so tai khoan bi mat"}
        self.say()
        self.say(id_="5002", cli="92", text="Dạ em nhận rồi", replyTo=dict(quote))
        react = dict(threadId="g", threadType="group", senderId="2", senderName="Minh", type="reaction", text="", id="5003",
                     reaction={"name": "heart", "emoji": "❤️", "targetMsgId": "5001"}, timestamp=1797600002000)
        with patch.object(channel, "_giao_cho_bot"):
            channel._ghi_lo(ACCOUNT, [react], {})
        self.assertIn("bi mat", json.dumps(self.rows(), ensure_ascii=False))
        self.undo()
        self.say(id_="5004", cli="94", text="Vâng", replyTo=dict(quote))      # a reply that arrives after the recall
        rows = self.rows()
        conv = dict(store._conn().execute("SELECT * FROM conversations").fetchone())
        self.assertNotIn("bi mat", json.dumps([conv, rows], ensure_ascii=False, default=str))
        self.assertEqual([r["text"] for r in rows][1::2], ["Dạ em nhận rồi", "Vâng"])
        self.assertIn("❤️", rows[2]["text"])
        self.assertEqual(json.loads(rows[1]["metadata_json"])["replyTo"]["msgId"], "5001")

    def test_recall_of_one_of_two_equal_messages_keeps_the_last_line(self):
        self.say(text="ok")
        self.say(id_="5002", cli="92", text="ok")
        self.undo()
        last = lambda: store._conn().execute("SELECT last_message FROM conversations").fetchone()[0]
        self.assertEqual(last(), "ok")
        self.undo(target="5002", cli="92")
        self.assertEqual(last(), "Tin nhắn đã được thu hồi")

    def test_quote_of_a_recalled_message_by_client_id_or_never_seen(self):
        self.say()
        self.undo()
        self.undo(target="6001", cli="96")          # recalled before it ever reached this inbox
        for n, quote in enumerate(({"cliMsgId": "91"}, {"msgId": "6001"}, {"cliMsgId": "96"})):
            self.say(id_=f"700{n}", cli=f"8{n}", text="Vâng", replyTo=dict(quote, text="so tai khoan bi mat"))
        self.say(id_="7009", cli="89", text="Vâng", replyTo={"msgId": "7000", "text": "câu khác"})
        rows = json.dumps(self.rows(), ensure_ascii=False, default=str)
        self.assertNotIn("bi mat", rows)
        self.assertIn("câu khác", rows)

    def test_a_message_recalled_while_it_waits_is_not_answered(self):
        def held(i, chat="g"):
            return {"external_chat_id": chat, "external_message_id": i, "metadata": {"cliMsgId": "c" + i}, "created_at": 1}
        key, tt = (ACCOUNT["id"], "g"), channel._TT.setdefault(ACCOUNT["id"], {})
        try:
            channel._GOM[key] = {"evs": [held("5001"), held("5002")], "cuoi": 1}
            channel._CHO_CHU[key] = {"evs": [held("5001")], "dau": 1}
            tt["replay"] = [held("5001"), held("5001", "g2")]
            self.undo()
            self.assertEqual([e["external_message_id"] for e in channel._GOM[key]["evs"]], ["5002"])
            self.assertNotIn(key, channel._CHO_CHU)
            self.assertEqual([e["external_chat_id"] for e in tt["replay"]], ["g2"])
        finally:
            channel._GOM.pop(key, None)
            channel._CHO_CHU.pop(key, None)
            tt.pop("replay", None)

    def test_the_bot_forgets_a_recalled_message(self):
        import chatbot_runtime
        cfg, meta = {}, {"chat_id": "g", "chat_type": "private", "message_id": "5003"}
        self.say()
        self.say(id_="5003", cli="93", text="câu mới")
        sess = {}
        with patch.object(chatbot_runtime, "_tai_khoan_cua", return_value=(ACCOUNT["id"], "zalo_personal")), \
                patch.object(chatbot_runtime, "_rp_is_group", return_value=False):
            first = chatbot_runtime.sync_private_history(sess, cfg, meta, "câu mới", 10)
            self.assertIn("bi mat", first + json.dumps(sess.get("bot"), ensure_ascii=False))
            sess["bot"] = [{"role": "user", "content": "so tai khoan bi mat"}, {"role": "assistant", "content": "Dạ"}]
            self.undo()
            again = chatbot_runtime.sync_private_history(sess, cfg, meta, "câu mới", 10)
        self.assertNotIn("bi mat", again + json.dumps(sess.get("bot"), ensure_ascii=False))

    def test_recall_of_own_message_and_by_client_id(self):
        self.say(isSelf=True)
        self.undo(target="", isSelf=True)
        self.assertEqual([(r["sender_type"], r["text"]) for r in self.rows()], [("human", "Tin nhắn đã được thu hồi")])

    def test_recall_never_reaches_another_chat_or_account(self):
        self.say()
        self.say(chat="g2")
        self.say(account={"id": "z2"})
        self.undo(chat="g2")
        texts = [r["text"] for r in self.rows()]
        self.assertEqual(texts.count("so tai khoan bi mat"), 2)
        self.assertEqual(texts.count("Tin nhắn đã được thu hồi"), 1)

    def test_recall_that_arrives_first(self):
        self.undo()
        msg = dict(threadId="g", threadType="group", senderId="1", senderName="Lan", type="text", text="bi mat", id="5001",
                   cliMsgId="91", timestamp=1797600000000)
        with patch.object(channel, "_giao_cho_bot") as dispatch:
            channel._ghi_lo(ACCOUNT, [msg], {})
        dispatch.assert_not_called()
        self.assertNotIn("bi mat", json.dumps(self.rows(), default=str))
        self.say(id_="5002", cli="92", text="con day")
        self.assertIn("con day", [r["text"] for r in self.rows()])


if __name__ == "__main__":
    unittest.main()
