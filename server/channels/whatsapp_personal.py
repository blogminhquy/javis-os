"""PERSONAL WhatsApp channel: the owner's own WhatsApp number, linked by SCANNING A QR CODE on the
Connections page (the "WhatsApp Agent MCP" connection, CLI `javis-whatsapp`). Messages are read by
the time-cursor loop in `whatsapp_personal_channel`, and sent with that MCP's
`whatsapp_send_message` tool.

Nothing like the `whatsapp` channel (Meta's official Cloud API, `kind="bot"`): this one needs no
Meta app, no Cloud number and no HTTPS domain. Because the account is a SESSION signed in elsewhere
rather than a token in the account store, it is `kind="account"` - the `zalo_personal` model.

Sending from this channel means sending UNDER THE OWNER'S IDENTITY (not as a bot), so the inbox says
so above the compose box; apart from that it is a channel like any other, with no section of its own
in the UI.

The `Transport` class at the end of the file lets a dedicated bot be attached: the bot answers
private chats and the groups the owner allowed, and decides for itself whether to answer at all. The
guards live in `Transport.handle`. It has nothing to do with a self-hosted Baileys bridge (the kind
some users run on port 7781): that is a different WhatsApp session running alongside.

Two things differ from `zalo_personal`, because the WhatsApp MCP has no matching tools yet: it
cannot send images and cannot add reactions. A file a customer sent IS readable since 0.446.0: the
bot's turn downloads it through `whatsapp_read_attachments` and reads it from the brain, so a photo
reaches the bot's own eyes and a PDF reaches it as text. A voice note or a video is still only
downloaded, never transcribed, so a turn carrying nothing else goes unanswered: a bot that cannot
hear the content would only be guessing.
"""
from __future__ import annotations

import asyncio
import sys
import time
from typing import Optional

from channels import KenhSpec
import localefmt

SPEC = KenhSpec(
    id="whatsapp_personal", nhan="WhatsApp cá nhân", kind="account", logo="whatsapp", mau="#25D366",
    tom_tat="Số WhatsApp của chính bạn, quét QR ở trang Kết nối. Bot trực thì tự trả lời chat riêng và nhóm đã cho phép, dưới tên bạn.",
    nang_luc={"nhom": True, "gui_chu": True, "gui_file": False},
    en={
        "nhan": "Personal WhatsApp",
        "tom_tat": ("Your own WhatsApp number, linked by QR on the Connections page. With a bot on duty it "
                    "answers private chats and allowed groups under your name."),
    },
)


def list_accounts():
    import whatsapp_personal_channel
    return whatsapp_personal_channel.list_accounts()


def bat(account_id: str, on: bool) -> dict:
    import whatsapp_personal_channel
    return whatsapp_personal_channel.bat(account_id, on)


def channel_status() -> dict:
    import whatsapp_personal_channel
    return whatsapp_personal_channel.channel_status()


async def list_chats(account_id: str, q: str = "", limit: int = 80):
    """OPTIONAL hook of the channel registry: every group and person this session knows, for the
    picker of the bot form.

    A channel without this hook offers only the chats the inbox has already seen (see
    `chatbot_cuoc_chat.channel_chats`).
    """
    import whatsapp_personal_channel
    return await whatsapp_personal_channel.list_chats(account_id, q, limit)


async def send_text(tk: dict, chat_id: str, text: str, chat_type: str = "private", **kw):
    import whatsapp_personal_channel
    return await whatsapp_personal_channel.send_text(tk, chat_id, text, chat_type, **kw)


class Transport:
    """Transport for a bot on personal WhatsApp, following the contract of
    `chatbot_runtime.start_bot`.

    It does NOT read messages itself: the polling loop in `whatsapp_personal_channel` is the only
    source (one cursor and two readers means each loses the other's messages). This class registers
    there, is handed each fresh customer message, and sends its answer with `send_text`. The `token` here
    is the id of the WhatsApp connection (see `channel_accounts.get_token`).
    """

    def __init__(self, token, whitelist, answer_fn, command_fn=None, download_dir=None,
                 commands=None, precheck_fn=None, event_fn=None,
                 cfg_fn=None, policy=None, **_):
        self.download_dir = download_dir
        self.conn_id = str(token or "")
        self.answer_fn = answer_fn
        self.command_fn = command_fn
        self.precheck_fn = precheck_fn
        self.event_fn = event_fn         # group service messages: only "thay_nhom" is used here
        self.cfg_fn = cfg_fn             # reads the LIVE bot settings (its reply mode in groups)
        self.policy = policy             # hook for the group conversation referee
        self.account_id = self.conn_id
        self.status = "off"
        self.last_error = ""
        self._task = None
        self._locks = {}                 # thread -> Lock: one turn per chat, so answers do not overlap

    # ---- the bot's own settings ------------------------------------------------------
    def _yield_minutes(self):
        """The bot's `nhuong_tay_phut` as a number, or None when the owner never set it."""
        v = ((self.cfg_fn() if self.cfg_fn else {}) or {}).get("nhuong_tay_phut")
        if v is None or str(v).strip() == "":
            return None
        try:
            return max(0, int(v))
        except (TypeError, ValueError):
            return None

    def manual_quiet_seconds(self) -> int:
        import whatsapp_personal_channel as wc
        n = self._yield_minutes()
        return wc.MANUAL_QUIET if n is None else n * 60

    def yield_explicit(self) -> bool:
        return self._yield_minutes() is not None

    def _group_mode(self) -> str:
        try:
            return str(((self.cfg_fn() if self.cfg_fn else {}) or {}).get("reply_when") or "")
        except Exception:       # noqa: BLE001
            return ""

    # ---- life cycle -------------------------------------------------------------------
    def start(self):
        import whatsapp_personal_channel as wc
        wc.register_bot(self.conn_id, self)
        self.status = "starting"
        self._task = asyncio.get_running_loop().create_task(self._watch())

    def stop(self):
        import whatsapp_personal_channel as wc
        wc.unregister_bot(self.conn_id, self)
        if self._task and not self._task.done():
            self._task.cancel()
        self._task = None
        self.status = "off"

    async def _watch(self):
        """Health check so the bot card tells the truth: a green dot only while the loop really reads."""
        import whatsapp_personal_channel as wc
        while True:
            try:
                st = wc._STATE.get(self.conn_id) or {}
                if not wc.connection_by_id(self.conn_id):
                    self.status = "error"
                    self.last_error = localefmt.chu(
                        "Kết nối WhatsApp này không còn (hoặc đang tắt) ở trang Kết nối, bot không nhận được tin.",
                        "This WhatsApp connection is gone (or turned off) on the Connections page, "
                        "so the bot receives no messages.")
                elif st.get("error"):
                    self.status = "error"
                    self.last_error = str(st["error"])
                elif st.get("last_ok"):
                    self.status = "polling"
                    self.last_error = ""
                else:
                    self.status = "starting"
            except Exception:       # noqa: BLE001
                pass
            await asyncio.sleep(10)

    # ---- one customer message ---------------------------------------------------------
    async def _report_group(self, thread: str, ev: dict):
        """Tell the supervisor it has SEEN a group, so a group that is not allowed yet shows up in
        the bot card's waiting list with an Allow button. Otherwise the owner has to go hunting for
        the WhatsApp group jid themselves."""
        if not self.event_fn:
            return
        try:
            r = self.event_fn("thay_nhom", {"chat_id": thread,
                                            "chat_title": str(ev.get("chat_title") or "")})
            if asyncio.iscoroutine(r):
                await r
        except Exception as e:      # noqa: BLE001
            print(f"[whatsapp-personal bot {self.conn_id}] reporting the group failed: {e}", file=sys.stderr)

    # ---- a file the customer sent -----------------------------------------------------
    # The placeholder the CLI puts in `text` when a message carries a file and nothing else. It is
    # NOT what the customer wrote, so it must not reach the bot as if it were.
    _PLACEHOLDERS = ("[image]", "[video]", "[audio]", "[sticker]", "[document]")

    @classmethod
    def _only_file(cls, text: str) -> bool:
        t = str(text or "").strip()
        return t.startswith("[document] ") or t in cls._PLACEHOLDERS

    async def _fetch_files(self, ev: dict, text: str, meta: dict, thread: str) -> tuple:
        """Download the file of this message into the bot's brain and put it into the turn.

        Returns `(text, downloaded files, carry on)`. Called with the chat lock held, so what could
        have changed while waiting for it is checked again. Saving a file is a WRITE into the brain,
        so a read-only bot does not download: a turn that is nothing BUT a file then stops, while a
        turn that also carries words goes on with an honest note. A turn cancelled after the
        download deletes what it fetched, to leave no litter in the brain.
        """
        from pathlib import Path
        import chatbot_store
        import whatsapp_personal_channel as wc
        only_file = self._only_file(text)
        cfg = chatbot_store.ap_ngoai_le((self.cfg_fn() if self.cfg_fn else {}) or {}, meta)
        if cfg.get("muc_quyen") not in ("auto", "full"):
            if only_file:
                return text, [], False
            return text + "\n" + localefmt.chu(
                "[Khách có gửi kèm file; bot này không có quyền lưu file nên không mở được.]",
                "[The customer attached a file; this bot may not save files, so it cannot open it.]"), [], True
        conn = wc.connection_by_id(self.conn_id)
        if wc._BOTS.get(self.conn_id) is not self or not conn:
            return text, [], False
        ddir = self.download_dir(thread) if callable(self.download_dir) else self.download_dir
        inbox = Path(ddir) if ddir else None
        if inbox is None or inbox.parts[-2:] != ("inbox", "khach"):
            raise ValueError("the bot brain's inbox/khach folder is missing")
        # The FULL connection record, not just its id: `fetch_attachment` dials the MCP with it, and
        # a record holding only an id has no `command`, so the dial fell back to HTTP and handed
        # httpx a None url - every file arrived as "the attachment could not be read".
        saved, mcp_text, why = await wc.fetch_attachment(
            conn, thread, str(ev.get("external_message_id") or ""), inbox)
        if not saved:
            if only_file:
                print(f"[whatsapp-personal bot {self.conn_id}] the attachment could not be read: {why}",
                      file=sys.stderr)
                return text, [], False
            return text + "\n" + localefmt.chu(
                f"[Không đọc được file khách gửi: {why}. Không suy đoán nội dung.]",
                f"[The customer's file could not be read: {why}. Do not guess its content.]"), [], True
        # The placeholder is replaced, a real caption is kept: the caption is what the customer said.
        head = "" if only_file else text
        # Off the event loop: turning a long PDF into text takes a moment.
        content = await asyncio.to_thread(wc.read_file, saved, mcp_text)
        marked = wc.file_marker(saved, content=content)
        if wc._BOTS.get(self.conn_id) is not self:
            Path(saved).unlink(missing_ok=True)
            return text, [], False
        # Kept on the message, so the next question in this chat still knows what the file said.
        wc.remember_file(self.conn_id, thread, str(ev.get("external_message_id") or ""), saved, content)
        return (head + ("\n" if head else "") + marked).strip(), [saved], True

    async def _earlier_files(self, ev: dict, meta: dict, thread: str) -> str:
        """The files of EARLIER messages this turn should see, as text blocks for the turn ("" if none).

        "Post the photo, then tag the bot", a forwarded file followed by a question, a reply to a file:
        in all of these the file sits on a message that started no turn, so it was never downloaded.
        `wc.earlier_file_candidates` picks the replied-to message and the files of the last few minutes;
        each one is downloaded once and its content kept on its own message, so the next turn reuses it.
        Called with the chat lock held. Never raises: a file we cannot fetch must not cost the reply."""
        from pathlib import Path
        import chatbot_store
        import whatsapp_personal_channel as wc
        try:
            picks = await asyncio.to_thread(wc.earlier_file_candidates, self.conn_id, thread, ev)
        except Exception as e:      # noqa: BLE001
            print(f"[whatsapp-personal bot {self.conn_id}] looking for earlier files failed: {e}", file=sys.stderr)
            return ""
        if not picks:
            return ""
        cfg = chatbot_store.ap_ngoai_le((self.cfg_fn() if self.cfg_fn else {}) or {}, meta)
        if cfg.get("muc_quyen") not in ("auto", "full"):
            return localefmt.chu(
                "[Trong cuộc chat có file gửi ở tin trước; bot này không có quyền lưu file nên không mở được.]",
                "[An earlier message in this chat carries a file; this bot may not save files, so it cannot open it.]")
        conn = wc.connection_by_id(self.conn_id)
        ddir = self.download_dir(thread) if callable(self.download_dir) else self.download_dir
        inbox = Path(ddir) if ddir else None
        if not conn or inbox is None or inbox.parts[-2:] != ("inbox", "khach"):
            return ""
        blocks = []
        for mid, row, why in picks:
            if wc._BOTS.get(self.conn_id) is not self:
                return ""
            md = (row or {}).get("metadata") or {}
            who = str((row or {}).get("sender_name") or "") or (
                localefmt.chu("chủ tài khoản", "the account owner") if (row or {}).get("sender_type") == "human" else "")
            try:
                at = time.strftime("%H:%M", time.localtime(float((row or {}).get("created_at") or 0))) if row else ""
            except (TypeError, ValueError, OverflowError):
                at = ""
            if why == "quoted":
                head = localefmt.chu("[File ở tin nhắn đang được reply", "[File in the message being replied to")
            else:
                head = localefmt.chu("[File gửi ở tin trước", "[File sent in an earlier message")
            head += (localefmt.chu(f", của {who}", f", from {who}") if who else "") + (f", {at}" if at else "") + "]"
            caption = str((md.get("media") or {}).get("caption") or "").strip() if isinstance(md, dict) else ""
            if caption:
                head += "\n" + localefmt.chu("Chú thích kèm file: ", "Caption: ") + caption[:500]
            path = Path(str(md.get("file_path") or "")) if isinstance(md, dict) and md.get("file_path") else None
            if path is not None and path.is_file() and inbox in path.parents:
                content = str(md.get("file_text") or "")
                blocks.append(head + "\n" + wc.file_marker(path, cap=wc.EARLIER_FILE_CHARS, content=content))
                continue
            saved, mcp_text, err = await wc.fetch_attachment(conn, thread, mid, inbox)
            if not saved:
                if row:     # a stored file message we could not fetch: say so, never guess
                    blocks.append(head + "\n" + localefmt.chu(
                        f"[Không tải được file này: {err}. Không suy đoán nội dung.]",
                        f"[This file could not be downloaded: {err}. Do not guess its content.]"))
                continue    # a replied-to message that is not stored and gave no file: it was plain text
            content = await asyncio.to_thread(wc.read_file, saved, mcp_text)
            wc.remember_file(self.conn_id, thread, mid, saved, content)
            blocks.append(head + "\n" + wc.file_marker(saved, cap=wc.EARLIER_FILE_CHARS, content=content))
        return "\n\n".join(blocks)

    async def handle(self, ev: dict):
        """Decide whether to answer one customer message, and answer it if so.

        The guards, cheapest first (whichever one stops it, no model turn is spent):
          - there must be TEXT or a file (a bare voice note or video is skipped: nothing here
            transcribes it, so the bot would only be guessing);
          - a message older than `MAX_AGE` is skipped (the CLI buffer still holds pre-switch-on
            messages);
          - if the owner answered this chat by hand after that message, drop it;
          - if the owner just typed by hand, stand back (in a group with a stand-back time set, a
            message that tags the account directly is still answered);
          - the group must be allowed by the owner (`precheck_fn`; otherwise stay ABSOLUTELY silent
            and join the approval queue);
          - in "judge for yourself" mode, a message that called nobody: does it look like a
            question, then wait `YIELD_SECONDS`;
          - then the bot's general rules (takeover, quotas, document lookup) inside `answer_fn`;
          - and finally the bot itself decides: when the Agent writes `[IM_LANG]`, nothing is sent.

        In a GROUP the bot never says any canned line: this nick is a real person, and such a line
        announces to everybody that they are talking to a machine.
        """
        import chatbot_tu_dong
        import whatsapp_personal_channel as wc
        kind = ev.get("chat_type")
        if kind not in ("private", "group"):
            return
        if ev.get("message_type") not in ("text", "image", "file", "video", "audio"):
            return
        is_group = kind == "group"
        thread = str(ev.get("external_chat_id") or "")
        text = str(ev.get("text") or "").strip()
        if not thread or not text:
            return
        if time.time() - float(ev.get("created_at") or 0) > wc.MAX_AGE:
            return
        if wc.owner_typed_after(self.conn_id, thread, float(ev.get("created_at") or 0)):
            return
        owner_active = wc.owner_recently_typed(self.conn_id, thread)
        if owner_active and (not is_group or not wc.yield_explicit(self.conn_id)):
            return
        meta = {
            "chat_id": thread, "chat_type": "group" if is_group else "private",
            "chat_title": str(ev.get("chat_title") or "") if is_group else "",
            # In a group the SENDER id differs from the group jid: quotas and the inbox key on the person.
            "user_id": str(ev.get("sender_id") or ("" if is_group else thread)),
            "user_name": str(ev.get("sender_name") or ""), "username": "",
            "message_id": str(ev.get("external_message_id") or ""),
            "account_id": self.conn_id,
        }
        called = False
        pol = None
        if is_group:
            await self._report_group(thread, ev)
            conn = wc.connection_by_id(self.conn_id) or {}
            tagged, replied = wc.detect_callout(self.conn_id, ev, (conn.get("label") or "",))
            meta["mentioned"], meta["reply_to_bot"] = tagged, replied
            called = tagged or replied
            if owner_active and not called:
                return      # the owner is talking in this group and this message calls nobody: stand back
            if self.policy is not None:
                meta["aliases_auto"] = [conn.get("label") or "",
                                        ((wc._STATE.get(self.conn_id) or {}).get("me") or {}).get("name") or ""]
                meta["ts"] = float(ev.get("created_at") or time.time())
                try:
                    pol = self.policy.prepare(text, meta)
                except Exception as e:      # noqa: BLE001 - a broken referee keeps the old rules, it must not swallow the message
                    pol = None
                    print(f"[whatsapp-personal bot {self.conn_id}] the referee failed: {type(e).__name__}: {e}",
                          file=sys.stderr)
                called = called or bool(meta.get("mentioned"))
        try:
            if self.precheck_fn:
                r = self.precheck_fn(text, meta)
                if asyncio.iscoroutine(r):
                    r = await r
                if r is not None:           # {} = stay silent, {"reply": ...} = one canned line
                    line = str((r or {}).get("reply") or "").strip()
                    if line and not is_group:
                        await self._send(thread, line, "private", meta)
                    return
            if is_group and not called and self._group_mode() == "auto":
                if pol and pol.get("mode") == "on":
                    if pol.get("action") == "drop":
                        return
                elif not chatbot_tu_dong.nhin_nhu_cau_hoi(text)[0]:
                    # With no referee, "judge for yourself" only answers what looks like a question.
                    return
                # Wait BEFORE taking the chat lock: the lock belongs to the turns that were tagged,
                # so do not make them queue behind a turn that is sleeping.
                await asyncio.sleep(wc.YIELD_SECONDS)
                if wc.owner_recently_typed(self.conn_id, thread):
                    return
                if wc._BOTS.get(self.conn_id) is not self:
                    return      # the bot was switched off while waiting: the Off button must bite at once
            lock = self._locks.setdefault(thread, asyncio.Lock())
            async with lock:
                # Show "typing" while writing, in PRIVATE chats only: in a group most turns end in
                # silence by design, and a typing indicator followed by nothing reads very strangely.
                typing = None if is_group else asyncio.create_task(wc.keep_typing(self.conn_id, thread))
                try:
                    if (ev.get("metadata") or {}).get("media"):
                        if ev.get("message_type") in ("audio", "video") and self._only_file(text):
                            return      # nothing here transcribes it: answering would be a guess
                        text, _files, go_on = await self._fetch_files(ev, text, meta, thread)
                        if not go_on:
                            return
                    earlier = await self._earlier_files(ev, meta, thread)
                    if earlier:
                        text = text + "\n\n" + earlier
                    out = await self.answer_fn(text, meta, None)
                finally:
                    if typing is not None:
                        typing.cancel()
                if isinstance(out, dict):
                    if out.get("khach_nhan_them") or out.get("im_lang"):
                        return
                    line = str(out.get("text") or "").strip()
                else:
                    line = str(out or "").strip()
                if line and wc._BOTS.get(self.conn_id) is self:
                    await self._send(thread, line, kind, meta)
                    if is_group and self.policy is not None:
                        self.policy.replied(meta, line)
        except asyncio.CancelledError:
            raise
        except Exception as e:      # noqa: BLE001
            self.last_error = f"{type(e).__name__}: {e}"[:300]
            print(f"[whatsapp-personal bot {self.conn_id}] turn failed: {self.last_error}", file=sys.stderr)

    async def _send(self, thread: str, line: str, chat_type: str = "private", meta: Optional[dict] = None):
        # In a group the bot QUOTES the message it is answering: WhatsApp does not let this tool tag
        # a person, so the quote box is the only way for the group to see who the answer is for.
        quote = str((meta or {}).get("message_id") or "") if chat_type == "group" else ""
        ok, err = await send_text({"id": self.conn_id}, thread, line, chat_type, quote=quote)
        if not ok:
            self.last_error = localefmt.chu(f"Gửi WhatsApp lỗi: {err}", f"WhatsApp send failed: {err}")[:300]
            print(f"[whatsapp-personal bot {self.conn_id}] {self.last_error}", file=sys.stderr)
            self._log_send_error(thread, line, err, chat_type)

    def _log_send_error(self, thread: str, line: str, err: str, chat_type: str):
        """Leave a trace in the bot log when sending failed.

        The answer went into the inbox BEFORE it was sent (see `chatbot_runtime._answer`), and
        `last_error` is cleared by the watch loop a few seconds later. Without this line, "the bot
        answered" in the inbox and "the customer got nothing" look exactly the same, and nothing
        anywhere says why.
        """
        try:
            import chatbot_log
            cfg = self.cfg_fn() if self.cfg_fn else {}
            bid = str((cfg or {}).get("id") or "")
            if not bid:
                return
            chatbot_log.ghi(bid, {
                "chat_id": thread, "chat_type": chat_type, "user_name": "",
                "hoi": localefmt.chu(
                    "(bot gửi tin vào " + ("nhóm" if chat_type == "group" else "chat riêng") + ")",
                    "(the bot sent a message to a " + ("group" if chat_type == "group" else "private chat") + ")"),
                "dap": line,
                "loi": localefmt.chu(f"Gửi WhatsApp lỗi: {err}. Câu định gửi: {line[:200]}",
                                     f"WhatsApp send failed: {err}. The line it meant to send: {line[:200]}"),
                "muc_quyen": (cfg or {}).get("muc_quyen") or "suggest",
            })
        except Exception as e:      # noqa: BLE001
            print(f"[whatsapp-personal bot {self.conn_id}] writing the send error to the log failed: {e}",
                  file=sys.stderr)
