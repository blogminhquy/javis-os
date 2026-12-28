"""What the owner sends while a Cloud turn runs.

Claude takes a message into a session that is at work, with the command of every later message (cloud_tasks.queue). It
reads it at its next step, or gives it a turn of its own right after. Codex refuses a message as long as its thread
works, and the command of Claude takes no image. Such a message waits here and is the next turn. It waits in the inbox
that chats on this machine use too (steer_inbox), so the owner can take it back or have the turn cut short for it.

Every message joins the chat when it arrives. The `steer` events of the turns say which of them waited and what became
of each, so one that waits outlives a restart of Javis, see `left`."""
import asyncio
import json
import logging
import sqlite3
import uuid

import cloud_store as cs
import cloud_uploads
import localefmt
from cloud_policy import DIRECT
from steer_inbox import INBOX, MAX_PENDING

MAX_TEXT = 32000  # as for every message to the Cloud (cloud_runner.verify)
CUT = ("\n\n(Note from Javis: the owner wanted this to be read at once, so the turn before was cut short. Deal with it "
       "first. Then finish the work that was cut, unless this replaces or cancels it.)")
_chats: dict[str, "Extras"] = {}


def thinking(sid):
    """The page shows a turn at work again, before its first step."""
    return dict(type="status", session_id=sid, content=localefmt.chu("Javis đang suy nghĩ...", "Javis is thinking..."))


class Extras:
    """One chat, from the start of a turn until nothing is left to do after it."""
    def __init__(self, db, publish, pick, left=None):
        self.db, self.publish, self.run_id = db, publish, ""
        # Can the turn that runs take a message? A session of an administrator's connection is not read by Javis.
        self.live = (pick.get("provider"), pick.get("env_ref")) == ("anthropic-cli", DIRECT)
        self.stoppable = self.live or pick.get("provider") == "openai-oauth"
        self.gone = []  # Claude has them. Whether it read them is not known yet.
        # Claude began a turn of its own for `own`: where in the log. How many more may come for them.
        self.goes_on, self.own, self.rest = "", [], 0
        self.at_work = False  # The provider has the message of the turn, so what comes next is a message of its own.
        self.hurry = self.cut = False  # `send_now` was pressed, and the turn is being cut short for it.
        self.halt = False  # Stop came between two turns, so the next one is not to start.
        INBOX.open(db.sid)
        INBOX.set_live(db.sid, self.live)
        _chats[db.sid] = self
        for item in left["waiting"] if left else ():
            self.put(**item)

    def start(self, run_id, left=None):
        """The next turn. `left`: from before a restart."""
        self.run_id, self.at_work = run_id, False
        if left:
            self.gone, self.goes_on, self.own, self.rest, self.cut = (
                list(left["gone"]), left["since"], left["own"], left["rest"], left["cut"])

    def close(self):
        if _chats.get(self.db.sid) is self:  # Else the owner has started a new turn already, and it is in charge.
            INBOX.close(self.db.sid)
            del _chats[self.db.sid]

    def put(self, text, client_id, message_id, files=("", ())):
        return INBOX.put(self.db.sid, text, message_id=message_id, limit=MAX_TEXT, client_id=client_id, files=files)

    async def tell(self, kind, items, **more):
        if items:
            await self.publish(dict(more, type=kind, session_id=self.db.sid, ids=[i["id"] for i in items if "id" in i],
                                    client_ids=[i["client_id"] for i in items]))

    async def note(self, **what):
        """For the next start of Javis, see `left`."""
        try:
            await asyncio.to_thread(self.db.note, self.run_id, what)
        except (sqlite3.Error, cs.Conflict) as exc:
            logging.getLogger(__name__).warning("Cloud message not noted (%s)", type(exc).__name__)

    # ---- for the turn that runs (cloud_tasks, cloud_process) ----

    def ready(self, item):
        return self.live and not item["files"][1] and not item.get("kept")

    def begun(self):
        self.at_work = True
        self.shorten()

    def shorten(self):
        """Cut the turn short for `send_now`. Not before its own message is with the provider, or that would be lost."""
        from cloud_process import interrupt
        if self.hurry and self.at_work:
            self.hurry, self.cut = False, interrupt(self.db.sid)

    def take(self):
        """The next message for the session. One that has to wait holds back those after it, to keep their order."""
        first = next(iter(INBOX.held(self.db.sid)), None)
        return INBOX.withdraw(self.db.sid, first["id"]) if first and self.ready(first) else None

    async def left(self, item):
        self.gone.append(item)
        await self.tell("steer_sent", [item])
        return item

    async def keep(self, item):
        """It could not be sent, so it waits for its own turn."""
        from cloud_process import can_stop, stopping
        if stopping(self.db.sid) and not self.cut:
            await self.drop([item], stopped=True)
            return
        INBOX.requeue(self.db.sid, [dict(item, kept=True)])
        await self.publish(dict(type="steer_ack", session_id=self.db.sid, client_id=item["client_id"],
                                steer_id=item["id"], mode="after", can_now=can_stop(self.db.sid)))

    async def read(self, items):
        self.gone = [item for item in self.gone if item not in items]
        await self.tell("steer_read", items)

    async def settle(self, due, stopped):
        """The turn is over. `due`: what never showed up in the log. Unless Claude goes on, its answer covers the rest."""
        came = [item for item in self.gone if item not in due]
        if self.goes_on:
            self.own, self.gone, self.rest = came, due, max(0, self.rest + len(came) - 1)
            await self.note(next=self.goes_on, own=[i["client_id"] for i in came], due=[i["client_id"] for i in due],
                            rest=self.rest)
            return
        if stopped and not self.cut:
            await self.drop(self.gone, stopped=True)
        else:
            await self.read(came)
            await self.drop(due)
        self.gone, self.rest = [], 0

    async def drop(self, items, stopped=False):
        if items:
            how = {} if stopped else {"failed": True}
            await self.note(dropped=[i["client_id"] for i in items], **how)
            await self.tell("steer_dropped", items, **how)

    def between(self):
        """Whether the page may still show a turn that has just ended, or not yet the one that comes now."""
        from cloud_process import _stops
        return self.stoppable and self.db.sid not in _stops

    def stop(self):
        """Stop also ends what was to come after the turn, as in every other chat. What is sent from now on still comes."""
        self.hurry = self.cut = False
        self.halt = self.between()
        task = asyncio.get_running_loop().create_task(self.drop(INBOX.drop(self.db.sid), stopped=True))
        _telling.add(task)
        task.add_done_callback(_telling.discard)

    def halted(self):
        halt, self.halt = self.halt, False
        return halt

    # ---- between two turns ----

    def group(self):
        """The messages of the next turn: as many as fit, or one with files."""
        found = []
        for item in INBOX.held(self.db.sid):
            files = bool(item["files"][0] or item["files"][1])
            if found and (files or sum(len(i["text"]) + 2 for i in found) + len(item["text"]) > MAX_TEXT):
                break
            found.append(INBOX.withdraw(self.db.sid, item["id"]))
            if files:
                break
        return found

    async def next(self, end):
        """(pick, run, prompt) of the turn that comes now, or None. `end`: what cloud_process.execute returned."""
        status, error, stopped = end or ("failed", None, False)
        if _chats.get(self.db.sid) is not self:
            return None
        since, self.goes_on = self.goes_on, ""
        cut, self.cut = self.cut and status != "completed", False
        # Claude is in the next turn already. What was pressed while the answer was being fetched is meant for that one.
        self.hurry, self.halt = bool(since) and self.hurry, self.halt or bool(since) and stopped
        if since:
            items, self.own = self.own, []
        elif status in ("completed", "queued", "needs_input") or stopped and error in (None, "stopUnsure"):
            items = self.group()  # After Stop: only what was sent since, see `stop`.
        else:
            await self.drop(INBOX.drop(self.db.sid), stopped=status == "canceled")
            items = self.group()  # Sent since then.
        while items or since:
            try:
                started = await asyncio.to_thread(self._accept, items, since, status == "canceled")
                break
            except Exception as exc:  # noqa: BLE001 - it stays in the chat, and the owner can send it again
                logging.getLogger(__name__).info("Next Cloud turn not started (%s)", exc if isinstance(exc, cs.Conflict)
                                                 else type(exc).__name__)
                if _chats.get(self.db.sid) is not self:  # A new message was faster. Its turn takes these.
                    INBOX.requeue(self.db.sid, items)
                    return None
                await self.drop(items + INBOX.drop(self.db.sid))
                items, since = self.group(), ""
        else:
            return None
        await self.tell("steer_turn", items)
        await self.publish(thinking(self.db.sid))
        texts = [i["text"] for i in items]
        # Claude has them one by one, and the first is what finds the answer in its session.
        return (*started, "".join(texts[:1]) if since else "\n\n".join(texts) + (CUT if cut else ""))

    def _accept(self, items, since, stopped):
        """`stopped`: before anything was sent, a chat is free again after Stop, and the next message starts over."""
        from cloud_tasks import VIA
        pick = self.db.get()
        if not pick.get("locked_at") and not stopped:
            raise cs.Conflict("stale")  # The session was of no use to the chat, which is free to choose again.
        run = self.db.accept(pick, pick["revision"], items[0]["client_id"] if items else uuid.uuid4().hex)
        if run.get("duplicate"):
            raise cs.Conflict("request")
        self.db.record(run["run_id"], "steer", {"own": [i["client_id"] for i in items], "rest": self.rest,
                                                "sent": [i["client_id"] for i in self.gone]})
        self.db.store.move_to_end(self.db.sid, [i["message_id"] for i in items + INBOX.held(self.db.sid)])
        if since:
            self.db.record(run["run_id"], "turn", {"via": VIA, "since": since, "joined": True}, status="running")
            run["joined"] = since
        else:
            run["upload_text"], run["upload_images"] = items[0]["files"]
        return self.db.get(), run

    def waiting(self):
        """What the page shows under each message that waits, as in SteerInbox.held."""
        from cloud_process import can_stop, stopping
        live, found = not stopping(self.db.sid), []
        for item in INBOX.held(self.db.sid):
            live = live and self.ready(item)
            found.append(dict(id=item["id"], text=item["text"], client_id=item["client_id"], goal=False,
                              mode="live" if live else "after",
                              can_now=can_stop(self.db.sid) and not stopping(self.db.sid)))
        return found


_telling = set()


def of(sid):
    return _chats.get(sid)


def full(sid):
    return len(INBOX.held(sid)) >= MAX_PENDING


def waiting(sid):
    return _chats[sid].waiting() if sid in _chats else None


def send_now(sid, item_id):
    """Cut the running turn short, so that the next one starts with what waits."""
    from cloud_process import can_stop, stopping
    if not any(item["id"] == item_id for item in INBOX.held(sid)):
        return {"ok": False, "code": "late"}
    if not can_stop(sid):
        return {"ok": False}
    if not stopping(sid):
        _chats[sid].hurry = True
        _chats[sid].shorten()
    return {"ok": True}


def lost(store, sid):
    """[{text, failed}] of what was not done after the latest turn, for a page that was not there to hear of it."""
    found = []
    for row in store._read("SELECT payload FROM cloud_events WHERE type='steer' AND run_id=(SELECT run_id FROM cloud_runs "
                           "WHERE sid=? ORDER BY created_at DESC LIMIT 1) ORDER BY seq", (sid,)):
        data = json.loads(row["payload"])
        for client_id in data.get("dropped", ()):
            message = store.message_by_client_id(sid, client_id)
            if message:
                found.append(dict(text=cloud_uploads.typed(message["content"]), failed=bool(data.get("failed"))))
    return found


def left(store, run, pick, over):
    """After a restart, what there is to do in the chat of `run`, its latest turn: `question` of that turn, `waiting`,
    `gone`, `since`, `own`, `rest` and `cut`, see Extras. All of it follows from the messages and the `steer` events.
    `over`: the turn has its answer. Else its log is read again, and tells once more what became of the messages."""
    done, held, sent, last = set(), set(), {}, {}  # `sent`: message -> the turn that gave it to Claude
    for row in store._read("SELECT r.run_id,r.request_id,e.payload FROM cloud_runs r LEFT JOIN cloud_events e ON "
                           "e.run_id=r.run_id AND e.type='steer' WHERE r.sid=? ORDER BY r.created_at,e.seq", (run["sid"],)):
        data = json.loads(row["payload"] or "{}")
        done.update([row["request_id"]], data.get("own", ()), data.get("dropped", ()))
        held.update(data.get("held", ()))
        sent.update(dict.fromkeys(data.get("sent", ()), row["run_id"]))
        for client_id in data.get("kept", ()):
            sent.pop(client_id, None)
        if row["run_id"] == run["run_id"]:
            last.update(data)
    state = store._read("SELECT json_extract(payload,'$.cut') AS cut FROM cloud_events WHERE run_id=? AND type='status' "
                        "ORDER BY seq DESC LIMIT 1", (run["run_id"],))
    found = dict(question="", waiting=[], gone=[], own=[], since=last.get("next", "") if over else "", rest=last.get("rest", 0),
                 cut=bool(state and state[0]["cut"]))
    rows = store._read("SELECT id,content,client_msg_id AS client_id FROM messages WHERE session_id=? AND role='user' "
                       "ORDER BY id", (run["sid"],))
    if rows and "own" not in last and not any(row["client_id"] == run["request_id"] for row in rows):
        found["question"] = cloud_uploads.typed(rows[-1]["content"])  # Sent by a version that did not note it.
    for row in rows:
        client_id = row["client_id"]
        item = dict(text=cloud_uploads.typed(row["content"]), client_id=client_id, message_id=row["id"])
        if client_id == run["request_id"]:
            found["question"] = item["text"]
        elif not client_id:
            continue
        elif found["since"] and client_id in last["own"]:
            found["own"].append(item)
        elif client_id in last["due"] if found["since"] else sent.get(client_id) == run["run_id"]:
            found["gone"].append(item)
        elif client_id in held and client_id not in done and client_id not in sent:
            try:
                files = cloud_uploads.names(row["content"])
                found["waiting"].append(
                    dict(item, files=cloud_uploads.prepare(files, pick, item["text"])) if files else item)
            except cs.Conflict:
                pass  # Its files are gone from the upload folder. The message is in the chat, to be sent again.
    return found
