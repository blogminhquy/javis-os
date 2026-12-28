"""What the owner sends while a Cloud turn runs.

Claude takes a message into a session that is at work, with the command of every later message (cloud_tasks.queue). It
reads it at its next step, or gives it a turn of its own right after. Codex refuses a message as long as its thread
works, and the command of Claude takes no image. Such a message waits here and is the next turn. It waits in the inbox
that chats on this machine use too (steer_inbox), so the owner can take it back or have the turn cut short for it.

Every message joins the chat when it arrives. That is how one that waits outlives a restart of Javis: whatever came
after the message a turn answers was sent meanwhile, and the `steer` events of the chat name what is taken care of."""
import asyncio
import json
import logging
import uuid

import cloud_store as cs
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
    def __init__(self, db, publish, pick, waiting=(), gone=()):
        self.db, self.publish = db, publish
        # Can the turn that runs take a message? A session of an administrator's connection is not read by Javis.
        self.live = (pick.get("provider"), pick.get("env_ref")) == ("anthropic-cli", DIRECT)
        self.gone = list(gone)  # Claude has them. Whether it read them is not known yet.
        self.goes_on, self.own = "", []  # Claude began a turn of its own for these: where in the log
        self.cut = False  # The turn is being cut short, see `send_now`.
        self.at_work = False  # Claude's session is open and read, so a message gets there within seconds.
        INBOX.open(db.sid)
        INBOX.set_live(db.sid, self.live)
        _chats[db.sid] = self
        for item in waiting:
            self.put(**item)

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

    # ---- for the turn that runs (cloud_tasks) ----

    def ready(self, item):
        return self.live and not item["files"][1] and not item.get("kept")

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
        INBOX.requeue(self.db.sid, [dict(item, kept=True)])
        from cloud_process import can_stop
        await self.publish(dict(type="steer_ack", session_id=self.db.sid, client_id=item["client_id"],
                                steer_id=item["id"], mode="after", can_now=can_stop(self.db.sid)))

    async def read(self, items):
        self.gone = [item for item in self.gone if item not in items]
        await self.tell("steer_read", items)

    async def settle(self, status, due):
        """The turn is over. `due`: what never showed up in the log. Unless Claude goes on, its answer covers the rest."""
        came = [item for item in self.gone if item not in due]
        if self.goes_on:
            self.own, self.gone = came, due
            return
        if status == "canceled" and not self.cut:
            await self.drop(self.gone, stopped=True)
        else:
            await self.read(came)
            await self.drop(due)
        self.gone = []

    async def drop(self, items, stopped=False):
        await self.tell("steer_dropped", items, **({} if stopped else {"failed": True}))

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
        if since:
            items, self.own = self.own, []
        elif status in ("completed", "queued", "needs_input") or stopped and error in (None, "stopUnsure"):
            items = self.group()  # After Stop: only what was sent since, see `stop`.
        else:
            await self.drop(INBOX.drop(self.db.sid), stopped=status == "canceled")
            items = self.group()  # Sent since then.
        while items or since:
            try:
                started = await asyncio.to_thread(self._accept, items, since)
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
        return (*started, "\n\n".join(i["text"] for i in items) + (CUT if cut else ""))

    def _accept(self, items, since=""):
        pick = self.db.get()
        if not pick.get("locked_at"):
            raise cs.Conflict("stale")  # The session was of no use to the chat, which is free to choose again.
        run = self.db.accept(pick, pick["revision"], items[0]["client_id"] if items else uuid.uuid4().hex)
        if run.get("duplicate"):
            raise cs.Conflict("request")
        self.db.record(run["run_id"], "steer", {"own": [i["client_id"] for i in items]})
        self.db.store.move_to_end(self.db.sid, [i["message_id"] for i in items + INBOX.held(self.db.sid)])
        if since:
            run["joined"] = since
        else:
            run["upload_text"], run["upload_images"] = items[0]["files"]
        return pick, run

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


def of(sid):
    return _chats.get(sid)


def full(sid):
    return len(INBOX.held(sid)) >= MAX_PENDING


def waiting(sid):
    return _chats[sid].waiting() if sid in _chats else None


def send_now(sid, item_id):
    """Cut the running turn short, so that the next one starts with what waits."""
    from cloud_process import interrupt, stopping
    if not any(item["id"] == item_id for item in INBOX.held(sid)):
        return {"ok": False, "code": "late"}
    if not stopping(sid):
        if not interrupt(sid):
            return {"ok": False}
        _chats[sid].cut = True
    return {"ok": True}


_telling = set()


def stopped(sid):
    """Stop also ends what was to come after the turn, as in every other chat. What is sent from now on still comes."""
    if sid in _chats:
        task = asyncio.get_running_loop().create_task(_chats[sid].drop(INBOX.drop(sid), stopped=True))
        _telling.add(task)
        task.add_done_callback(_telling.discard)


def left(store, run, pick):
    """After a restart: (question, what still waits, what Claude has) of a turn that was under way."""
    done, sent = set(), {}  # `sent`: message -> the turn that gave it to Claude
    for row in store._read("SELECT r.run_id,r.request_id,e.payload FROM cloud_runs r LEFT JOIN cloud_events e ON "
                           "e.run_id=r.run_id AND e.type='steer' WHERE r.sid=? ORDER BY r.created_at,e.seq", (run["sid"],)):
        data = json.loads(row["payload"] or "{}")
        done.update([row["request_id"]], data.get("own", ()))
        sent.update(dict.fromkeys(data.get("sent", ()), row["run_id"]))
        for client_id in data.get("kept", ()):
            sent.pop(client_id, None)
    rows = store._read("SELECT id,content,client_msg_id AS client_id FROM messages WHERE session_id=? AND role='user' "
                       "ORDER BY id", (run["sid"],))
    asked = next((n for n, row in enumerate(rows) if row["client_id"] == run["request_id"]), None)
    from cloud_uploads import names, prepare, typed
    if asked is None:  # Sent by a version that did not note it.
        return typed(rows[-1]["content"]) if rows else "", [], []
    waiting, gone = [], []
    for row in rows[asked + 1:]:
        if not row["client_id"] or row["client_id"] in done:
            continue
        item = dict(text=typed(row["content"]), client_id=row["client_id"], message_id=row["id"])
        if row["client_id"] in sent:
            if sent[row["client_id"]] == run["run_id"]:
                gone.append(item)
            continue
        try:
            files = names(row["content"])
            waiting.append(dict(item, files=prepare(files, pick, item["text"])) if files else item)
        except cs.Conflict:
            pass  # Its files are gone from the upload folder. The message is in the chat, to be sent again.
    return typed(rows[asked]["content"]), waiting, gone
