"""What the owner sends while a Cloud turn runs: Claude gets it at once, Codex right after the turn.

The stand-ins for the two CLIs are those of test_cloud_tasks and test_cloud_direct. No network, no real provider."""
from _paths import ROOT  # noqa: F401 - initialize test paths
import asyncio
import os
import time
import unittest
from unittest.mock import AsyncMock, patch

import cloud_extras
import cloud_policy
import cloud_runner
import cloud_store as cs
import cloud_tasks
import test_cloud_direct as direct
import test_cloud_tasks as tasks
from steer_inbox import INBOX

PNG = ("png", b"\x89PNG\r\n\x1a\n" + b"x" * 20)
STEP, DONE = 'tool_use Bash: {"command":"npm test"}', "tool_result: ok"


class More:
    async def more(self, text, name=None, files=()):
        with patch("cloud_uploads.prepare", return_value=("", [PNG])):
            return await cloud_runner.more(self.store, self.db.sid, "brain", text, name or text, list(files), self.publish)

    def told(self, *kinds):
        """[(frame, client ids)], in order. Answers and ends of a turn have none."""
        kinds = kinds or ("steer_sent", "steer_read", "steer_turn", "steer_dropped", "response", "turn_done")
        return [(f["type"], *f.get("client_ids", ())) for f in self.seen() if f["type"] in kinds]

    def runs(self):
        return [(r["request_id"], r["status"]) for r in self.store._read(
            "SELECT request_id,status FROM cloud_runs WHERE sid=? ORDER BY created_at", (self.db.sid,))]

    async def over(self):
        await asyncio.wait_for(asyncio.gather(*cloud_runner._tasks), 10)
        self.assertIsNone(cloud_extras.of(self.db.sid))
        self.assertFalse(INBOX.running(self.db.sid))


class Claude(More, tasks.Chat):
    def setUp(self):
        super().setUp()
        whole = cloud_tasks.full

        async def full(*args):
            """Without a copy of the conversation (`copy`) the real one looks twice."""
            return await whole(*args) if (self.home / "rows.json").exists() else args[-1]
        for ctx in (patch("cloud_tasks.SETTLE", 0.15), patch("cloud_tasks.ARRIVE", 1), patch("cloud_tasks.full", full)):
            ctx.start()
            self.addCleanup(ctx.stop)

    def seen(self):
        return self.frames

    def messages(self):
        return [c["text"] for c in self.calls("message")]

    async def down(self):
        """Javis ends and starts again."""
        for task in cloud_runner._tasks:
            task.cancel()
        await asyncio.gather(*cloud_runner._tasks, return_exceptions=True)
        self.frames.clear()
        with patch("cloud_uploads.prepare", return_value=("", [PNG])):
            await cloud_runner.resume(self.store, self.publish)

    async def turn_of(self, *requests):
        """Until the last of these turns is with Claude."""
        await self.until(lambda: [r for r, _ in self.runs()] == list(requests) and self.turns(self.db.recent()["run_id"]))

    def words(self):
        """The chat, without the lists of files."""
        return [m.splitlines()[-1] for m in self.said()]

    async def begun(self):
        """A first turn that is at work."""
        self.send("one")
        await self.sent()
        self.log(STEP)
        await self.until(lambda: any(f["type"] == "tool_call" for f in self.frames))

    async def test_claude_reads_it_in_the_turn_that_runs(self):
        await self.begun()
        reply = await self.more("also the footer")
        self.assertEqual(reply, dict(steer_id=0, mode="live", can_now=False))
        await self.until(lambda: self.told("steer_sent"))
        self.assertEqual(self.messages(), ["also the footer"])
        self.log(DONE, "assistant: Now the footer.")
        await self.until(lambda: self.told("steer_read"))
        self.copy(("user", "one"), ("user", "also the footer"), ("assistant", "Both are done."))
        self.log(self.done("Both are done."))
        await self.over()
        self.assertEqual(self.said(), ["one", "also the footer", "Both are done."])
        self.assertEqual(self.runs(), [("one", "completed")])
        self.assertEqual(self.told(), [("steer_sent", "also the footer"), ("steer_read", "also the footer"),
                                       ("response",), ("turn_done",)])

    async def test_a_short_turn_covers_it_too(self):
        """Nothing in the log says that Claude read it, but no turn of its own follows either."""
        await self.begun()
        await self.more("two")
        await self.until(lambda: self.told("steer_sent"))
        self.log(self.done("Done."))
        await self.over()
        self.assertEqual(self.told(), [("steer_sent", "two"), ("steer_read", "two"), ("response",), ("turn_done",)])
        self.assertEqual(self.runs(), [("one", "completed")])

    async def test_it_can_get_a_turn_of_its_own(self):
        await self.begun()
        await self.more("two")
        await self.until(lambda: self.told("steer_sent"))
        self.copy(("user", "one"), ("assistant", "First.\n\nMore."), ("user", "two"), ("assistant", "Second.\n\nMore."))
        self.log(DONE, self.done("First. More."), "init: model=opus", "assistant: On it.", 'tool_use Read: {"file_path":"/a"}')
        await self.until(lambda: len(self.runs()) == 2 and self.turns(self.db.recent()["run_id"]))
        self.assertTrue(cloud_runner.running(self.db.sid))
        self.log(self.done("Second. More."))
        await self.over()
        self.assertEqual(self.said(), ["one", "First.\n\nMore.", "two", "Second.\n\nMore."])
        self.assertEqual(self.runs(), [("one", "completed"), ("two", "completed")])
        self.assertEqual(self.messages(), ["two"], "sent once, not again for its own turn")
        self.assertEqual(self.told(), [("steer_sent", "two"), ("response",), ("turn_done",), ("steer_turn", "two"),
                                       ("response",), ("turn_done",)])
        self.assertEqual([c.args[3] for c in self.rang.await_args_list], ["one", "two"])
        self.assertEqual([f["detail"] for f in self.frames if f["type"] == "tool_call"], ["npm test", "/a"])

    async def test_it_can_arrive_after_the_result(self):
        await self.begun()
        with patch("cloud_tasks.queue") as queue:  # It is on its way: the log does not have it yet.
            await self.more("two")
            await self.until(lambda: queue.await_count)
        await self.until(lambda: self.told("steer_sent"))
        self.log(self.done("First."))
        await asyncio.sleep(0.4)
        self.assertEqual(self.told("response"), [], "the end of the turn is not the end of the work")
        self.log("user: two", "init: model=opus", "assistant: Yes.", self.done("Second."))
        await self.over()
        self.assertEqual(self.said(), ["one", "First.", "two", "Second."])

    async def test_one_that_never_arrives_is_said(self):
        await self.begun()
        with patch("cloud_tasks.queue"), patch("cloud_tasks.ARRIVE", 0.2):
            await self.more("two")
            await self.until(lambda: self.told("steer_sent"))
            self.log(self.done("First."))
            await self.over()
        self.assertEqual(self.told("steer_read", "steer_dropped"), [("steer_dropped", "two")])
        self.assertTrue(next(f for f in self.frames if f["type"] == "steer_dropped")["failed"])

    async def test_one_with_images_waits_and_those_after_it_too(self):
        await self.begun()
        first = await self.more("look", files=["a.png"])
        self.assertTrue(first["steer_id"] and first["can_now"] and first["mode"] == "after", first)
        self.assertEqual((await self.more("and this"))["mode"], "after")
        self.assertEqual(self.said()[1].splitlines()[-1], "look")
        self.log(self.done("First."))
        await self.until(lambda: len(self.runs()) == 2 and self.turns(self.db.recent()["run_id"]))
        self.assertEqual(self.calls("run")[-1]["given"]["trigger_id"], "trig_2")
        self.log("user: look")
        await self.until(lambda: self.messages())
        self.assertEqual(self.messages(), ["and this"], "the session is at work, so the text goes in now")
        self.log(self.done("I see."))
        await self.over()
        self.assertEqual([m.splitlines()[-1] for m in self.said()], ["one", "First.", "look", "and this", "I see."])

    async def test_a_refused_one_waits_for_its_own_turn(self):
        await self.begun()
        self.refuse(message=dict(ok=False, error="busy"))
        await self.more("two")
        await self.until(lambda: any(f["type"] == "steer_ack" for f in self.frames))
        held = next(f for f in self.frames if f["type"] == "steer_ack")
        self.assertEqual((held["client_id"], held["mode"], held["can_now"]), ("two", "after", True))
        self.assertEqual([i["id"] for i in cloud_extras.waiting(self.db.sid)], [held["steer_id"]])
        self.refuse()
        self.log(self.done("First."))
        await self.until(lambda: len(self.runs()) == 2 and self.turns(self.db.recent()["run_id"]))
        self.log("user: two", self.done("Second."))
        await self.over()
        self.assertEqual((self.said(), self.runs()[1]), (["one", "First.", "two", "Second."], ("two", "completed")))

    async def test_stop_ends_what_waits_but_not_what_comes_later(self):
        await self.begun()
        await self.more("look", files=["a.png"])
        self.assertTrue(cloud_runner.stop(self.db.sid))
        later = await self.more("do this instead")
        self.assertEqual((later["mode"], later["can_now"]), ("after", False))
        self.assertTrue(cloud_runner.stop(self.db.sid), "the page asks twice")
        await self.until(lambda: self.messages())
        self.log("user: " + cloud_tasks.STOP, self.done("Stopped."))
        await self.until(lambda: len(self.runs()) == 2 and self.turns(self.db.recent()["run_id"]))
        self.assertEqual(self.messages(), [cloud_tasks.STOP, "do this instead"])
        self.log("user: do this instead", self.done("Done."))
        await self.over()
        self.assertEqual(self.told("steer_dropped", "steer_turn"), [("steer_dropped", "look"), ("steer_turn", "do this instead")])
        self.assertNotIn("failed", next(f for f in self.frames if f["type"] == "steer_dropped"))
        self.assertEqual([s for _, s in self.runs()], ["canceled", "completed"])

    async def test_stop_after_the_result_also_reaches_what_claude_still_holds(self):
        await self.begun()
        await self.more("two")
        await self.until(lambda: self.told("steer_sent"))
        with patch("cloud_tasks.SETTLE", 5):
            self.log(self.done("First."))
            await asyncio.sleep(0.2)
            cloud_runner.stop(self.db.sid)
            await self.over()
        self.assertEqual(self.messages(), ["two", cloud_tasks.STOP])
        self.assertEqual((self.said()[-1], self.runs()), ("First.", [("one", "completed")]))

    async def test_send_now_cuts_the_turn_short(self):
        await self.begun()
        held = await self.more("look", files=["a.png"])
        self.assertEqual(cloud_extras.send_now(self.db.sid, held["steer_id"] + 99), {"ok": False, "code": "late"})
        self.assertEqual(cloud_extras.send_now(self.db.sid, held["steer_id"]), {"ok": True})
        await self.until(lambda: self.messages())
        self.log("user: " + cloud_tasks.STOP, self.done("Stopped."))
        await self.until(lambda: len(self.runs()) == 2 and self.turns(self.db.recent()["run_id"]))
        content = self.calls("create", "update")[-2]["given"]["body"]["job_config"]["ccr"]["events"][0]["data"]["message"]["content"]
        self.assertEqual(content[0]["text"], "look" + cloud_extras.CUT)
        self.log("user: " + " ".join(("look" + cloud_extras.CUT).split()), self.done("I see."))
        await self.over()
        self.assertEqual(self.told("steer_dropped", "steer_turn"), [("steer_turn", "look")])

    async def test_taken_back(self):
        await self.begun()
        held = await self.more("look", files=["a.png"])
        self.assertEqual(INBOX.withdraw(self.db.sid, held["steer_id"])["client_id"], "look")
        self.log(self.done("First."))
        await self.over()
        self.assertEqual(len(self.runs()), 1)

    async def test_a_failed_turn_starts_nothing(self):
        await self.begun()
        await self.more("look", files=["a.png"])
        self.log('result: error is_error=true errors=["You have hit your usage limit"]')
        await self.over()
        self.assertEqual((self.last(), len(self.runs())), (("failed", "quota"), 1))
        self.assertTrue(next(f for f in self.frames if f["type"] == "steer_dropped")["failed"])

    async def test_sent_again_or_refused(self):
        await self.begun()
        await self.more("two", "same")
        await self.more("two", "same")
        await self.until(lambda: self.told("steer_sent"))
        held = await self.more("look", "picture", files=["a.png"])
        self.assertEqual(await self.more("look", "picture", files=["a.png"]), held)
        self.assertEqual(len(self.said()), 3)
        for text, code in (("password=hunter22", "sensitive"), ("x" * 32001, "size"), ("", "request")):
            with self.assertRaisesRegex(cs.Conflict, code):
                await self.more(text, "n")
        for n in range(9):
            await self.more(f"more {n}")
        with self.assertRaisesRegex(cs.Conflict, "tooMany"):
            await self.more("one too many")
        self.assertEqual(self.messages(), ["two"])
        cloud_runner.stop(self.db.sid)
        self.log("user: " + cloud_tasks.STOP, self.done("Stopped."))
        await self.over()

    async def test_a_turn_that_has_just_ended_makes_room(self):
        await self.first()
        (self.home / "rows.json").unlink()
        self.assertEqual((await self.more("two"))["mode"], "now")
        await self.until(lambda: len(self.runs()) == 2 and self.turns(self.db.recent()["run_id"]))
        self.log("user: two", self.done("Second."))
        await self.over()
        self.assertEqual(self.said(), ["one", "Done.", "two", "Second."])

    async def test_refused_at_the_last_moment(self):
        """The page has it in the box again, so it is not in the chat as well."""
        await self.first()
        said = self.said()
        with patch.object(cs.Execution, "accept", side_effect=cs.Conflict("stale")), \
             self.assertRaisesRegex(cs.Conflict, "stale"):
            await self.more("two")
        self.assertEqual(self.said(), said)

    async def test_a_chat_on_this_machine_is_not_meant(self):
        self.db.select(dict(self.PICK, effective_target="local", env_ref=""), 0)
        with self.assertRaisesRegex(cs.Conflict, "stale"):
            await self.more("two")

    async def test_a_turn_of_somebody_else_is_none_of_the_chat(self):
        """Nothing was sent meanwhile. The owner types on claude.ai, and CI wakes Claude."""
        await self.begun()
        self.log(DONE, self.done("First."), "user: typed there", "init: model=opus", "assistant: Sure.",
                 self.done("Only for that page."), "init: model=opus", self.done("CI is green."))
        await self.over()
        self.assertEqual((self.said(), self.runs()), (["one", "First."], [("one", "completed")]))
        # The same after one that Claude has read in time.
        self.send("two")
        await self.turn_of("one", "two")
        self.log("user: two", STEP)
        await self.more("three")
        await self.until(lambda: self.told("steer_sent"))
        self.log(DONE, "assistant: Both.", self.done("Second."), "init: model=opus", "assistant: CI is red.")
        await self.over()
        self.assertEqual(self.said(), ["one", "First.", "two", "three", "Second."])

    async def test_each_can_get_a_turn_of_its_own(self):
        await self.begun()
        await self.more("two")
        await self.more("three")
        await self.until(lambda: len(self.told("steer_sent")) == 2)
        self.log(DONE, self.done("First."), "init: model=opus", self.done("Second."), "init: model=opus", "assistant: On it.")
        await self.until(lambda: len(self.runs()) == 3 and self.turns(self.db.recent()["run_id"]))
        await self.more("look", files=["a.png"])
        await self.down()  # No message belongs to the turn that runs, and one waits behind it.
        await self.until(lambda: cloud_extras.waiting(self.db.sid))
        self.log(self.done("Third."), "init: model=opus", self.done("Only for the page."))
        await self.until(lambda: len(self.runs()) == 4 and self.turns(self.db.recent()["run_id"]))
        self.log("user: look", self.done("I see."))
        await self.over()
        self.assertEqual(self.words(), ["one", "First.", "two", "three", "Second.", "Third.", "look", "I see."])

    async def test_its_line_can_come_long_after_the_result(self):
        await self.begun()
        with patch("cloud_tasks.queue"):
            await self.more("two")
            await self.until(lambda: self.told("steer_sent"))
        self.log(self.done("First."))
        await asyncio.sleep(0.3)
        self.log("user: two")
        await asyncio.sleep(0.3)  # Longer than SETTLE. Its turn is sure to come.
        self.log("init: model=opus", "assistant: Yes.", self.done("Second."))
        await self.over()
        self.assertEqual(self.said(), ["one", "First.", "two", "Second."])

    async def test_send_now_never_loses_the_message_that_was_about_to_leave(self):
        await self.first()
        (self.home / "rows.json").unlink()
        slots = asyncio.Semaphore(0)
        with patch("cloud_process._slots", slots):
            self.send("two")
            await self.until(lambda: cloud_extras.of(self.db.sid))
            held = await self.more("look", files=["a.png"])
            self.assertEqual(cloud_extras.send_now(self.db.sid, held["steer_id"]), {"ok": True})
            self.assertEqual(self.messages(), [])
            slots.release()
            await self.until(lambda: len(self.messages()) == 2)
            self.assertEqual(self.messages(), ["two", cloud_tasks.STOP])
            slots.release()
            self.log("user: two", "user: " + cloud_tasks.STOP, self.done("Stopped."))
            await self.turn_of("one", "two", "look")
        self.log("user: " + " ".join(("look" + cloud_extras.CUT).split()), self.done("Both."))
        await self.over()
        self.assertEqual(self.words(), ["one", "Done.", "two", "look", "Both."])

    async def test_stop_before_anything_left_and_then_another(self):
        slots, real = asyncio.Semaphore(0), cs.Execution.unlock

        def unlock(*args):
            time.sleep(0.2)  # The other one arrives before the chat is free again.
            return real(*args)
        with patch("cloud_process._slots", slots), patch.object(cs.Execution, "unlock", unlock):
            self.send("one")
            await self.until(lambda: cloud_extras.of(self.db.sid))
            cloud_runner.stop(self.db.sid)
            await self.more("two")
            slots.release()
            await self.turn_of("one", "two")
        self.log("user: two", self.done("Second."))
        await self.over()
        self.assertEqual((self.said(), self.runs()), (["one", "two", "Second."], [("one", "canceled"), ("two", "completed")]))
        self.assertTrue(self.db.get()["locked_at"])

    async def test_stop_after_send_now(self):
        await self.begun()
        held = await self.more("look", files=["a.png"])
        cloud_extras.send_now(self.db.sid, held["steer_id"])
        self.assertTrue(cloud_runner.stop(self.db.sid))
        await self.until(lambda: self.messages())
        self.log("user: " + cloud_tasks.STOP, self.done("Stopped."))
        await self.over()
        self.assertEqual((self.runs(), self.told()),
                         ([("one", "canceled")], [("steer_dropped", "look"), ("turn_done",)]))

    async def test_an_answer_that_was_ready_when_stop_came(self):
        """STOP then gets a turn of its own. What Claude says there is no answer to anything."""
        await self.begun()
        held = await self.more("look", files=["a.png"])
        cloud_extras.send_now(self.db.sid, held["steer_id"])
        await self.until(lambda: self.messages())
        self.log("user: " + cloud_tasks.STOP, self.done("First."), "init: model=opus")
        await asyncio.sleep(0.3)  # Longer than SETTLE.
        self.assertEqual(len(self.runs()), 1)
        self.log("assistant: Stopped.", self.done("Stopped."))
        await self.turn_of("one", "look")
        self.log("user: look", self.done("I see."))
        await self.over()
        self.assertEqual(self.words(), ["one", "First.", "look", "I see."])
        self.assertEqual(self.runs(), [("one", "completed"), ("look", "completed")])

    async def test_refused_while_stop_is_pressed(self):
        await self.begun()
        real, reached, go = cloud_tasks.queue, asyncio.Event(), asyncio.Event()

        async def queue(*args):
            if args[-1] == "two":
                reached.set()
                await go.wait()
                raise cloud_tasks.SendError("failed", "busy")
            return await real(*args)
        with patch("cloud_tasks.queue", queue):
            await self.more("two")
            await reached.wait()
            cloud_runner.stop(self.db.sid)
            go.set()
            await self.until(lambda: self.messages())
        self.log("user: " + cloud_tasks.STOP, self.done("Stopped."))
        await self.over()
        self.assertEqual((self.runs(), self.told("steer_dropped")), ([("one", "canceled")], [("steer_dropped", "two")]))

    async def test_a_new_effort_counts_from_the_next_turn(self):
        level = "high"
        with patch("cloud_runner.turn_effort", lambda *_: level):
            await self.begun()
            level = "low"
            await self.more("two")
            await self.until(lambda: self.told("steer_sent"))
            await self.more("look", files=["a.png"])
            self.assertEqual(self.messages(), ["two"], "nothing changes under a turn that runs")
            self.log(DONE, "assistant: Yes.", self.done("Both."))
            await self.turn_of("one", "look")
            self.assertEqual(self.messages(), ["two", "/effort low"])
            self.log("user: look", self.done("I see."))
            await self.over()
        self.assertEqual(self.words(), ["one", "two", "Both.", "look", "I see."])

    async def test_not_before_the_message_of_the_turn(self):
        await self.begun()
        await self.more("look", files=["a.png"])
        await self.more("three")
        with patch("cloud_tasks.start", AsyncMock(return_value=tasks.SID)):
            self.log(self.done("First."))
            await self.turn_of("one", "look")
            await asyncio.sleep(0.2)
            self.assertEqual(self.messages(), [])
            self.log("user: look", STEP)
            await self.until(lambda: self.messages())
        self.log(DONE, "assistant: Both.", self.done("Second."))
        await self.over()
        self.assertEqual(self.words(), ["one", "First.", "look", "three", "Second."])

    async def test_a_turn_that_runs_already_outlives_a_failed_check(self):
        await self.begun()
        await self.more("two")
        await self.until(lambda: self.told("steer_sent"))
        good, tries = cloud_policy.verified, []

        def verified(*args, **how):
            tries.append(1)
            if len(tries) < 3:
                raise cs.Conflict("unavailable")
            return good(*args, **how)
        with patch("cloud_policy.verified", verified), patch("cloud_process.RESUME_CHECKS", (0.05,) * 4):
            self.log(self.done("First."), "init: model=opus", self.done("Second."))
            await self.over()
        self.assertEqual((self.said(), len(tries)), (["one", "First.", "two", "Second."], 3))

    async def test_one_that_comes_back_can_fill_the_last_place(self):
        await self.begun()
        reached, go, real = asyncio.Event(), asyncio.Event(), self.store.append_message

        async def queue(*_):
            reached.set()
            await go.wait()
            raise cloud_tasks.SendError("failed", "busy")

        def slow(*args, **how):
            row = real(*args, **how)
            time.sleep(0.2)
            return row
        with patch("cloud_tasks.queue", queue):
            await self.more("m0")
            await reached.wait()
            for n in range(1, 10):
                await self.more(f"m{n}")
            with patch.object(self.store, "append_message", slow):
                late = asyncio.create_task(self.more("m10"))
                await asyncio.sleep(0.05)
                go.set()
                with self.assertRaisesRegex(cs.Conflict, "tooMany"):
                    await late
        self.assertNotIn("m10", self.said())
        for task in cloud_runner._tasks:
            task.cancel()
        await asyncio.gather(*cloud_runner._tasks, return_exceptions=True)

    async def next_begins(self, press, *held):
        """`press` while the answer to the first turn is being fetched, and Claude is in a turn of its own already."""
        reached, go = asyncio.Event(), asyncio.Event()

        async def full(*args):
            reached.set()
            await go.wait()
            return args[-1]
        await self.begun()
        await self.more("two")
        await self.until(lambda: self.told("steer_sent"))
        with patch("cloud_tasks.full", full):
            self.log(self.done("First."), "init: model=opus", "assistant: On it.")
            await reached.wait()
            waits = [await self.more(text, files=["a.png"]) for text in held]
            self.assertTrue(press(*waits))
            go.set()
            await self.until(lambda: cloud_tasks.STOP in self.messages())
        self.log("user: " + cloud_tasks.STOP, self.done("Stopped."))

    async def test_stop_while_claude_is_in_the_next_turn_already(self):
        await self.next_begins(lambda: cloud_runner.stop(self.db.sid))
        await self.over()
        self.assertEqual((self.said(), self.runs()), (["one", "First.", "two"], [("one", "completed"), ("two", "canceled")]))

    async def test_send_now_while_claude_is_in_the_next_turn_already(self):
        await self.next_begins(lambda held: cloud_extras.send_now(self.db.sid, held["steer_id"])["ok"], "look")
        await self.turn_of("one", "two", "look")
        self.log("user: " + " ".join(("look" + cloud_extras.CUT).split()), self.done("I see."))
        await self.over()
        self.assertEqual(self.words(), ["one", "First.", "two", "look", "I see."])

    async def test_stop_and_then_an_error(self):
        await self.begun()
        cloud_runner.stop(self.db.sid)
        await self.more("two")
        await self.until(lambda: self.messages())
        self.log("user: " + cloud_tasks.STOP, "result: error_during_execution is_error=true")
        await self.turn_of("one", "two")
        self.log("user: two", self.done("Second."))
        await self.over()
        self.assertEqual((self.runs(), self.rang.await_count), ([("one", "canceled"), ("two", "completed")], 1))

    async def test_a_restart_runs_only_what_was_sent_to_the_cloud(self):
        """The first turn was stopped before it left, so the chat was free, and went on on this machine for a while."""
        with patch("cloud_process._slots", asyncio.Semaphore(0)):
            self.send("one")
            await self.until(lambda: cloud_extras.of(self.db.sid))
            cloud_runner.stop(self.db.sid)
            await self.over()
        self.store.append_message(self.db.sid, "user", "how is the weather", client_msg_id="local")
        self.store.append_message(self.db.sid, "assistant", "Fine.")
        await self.down()
        self.assertFalse(cloud_runner._tasks)
        self.assertEqual(self.runs(), [("one", "canceled")])

    async def test_a_new_message_right_after_a_restart(self):
        """What was left waits for the network a while. The page sees only the turn that runs now."""
        await self.begun()
        await self.more("look", files=["a.png"])
        cloud_runner.stop(self.db.sid)
        await self.more("three")
        await self.until(lambda: self.messages() and self.told("steer_dropped"))
        with patch("cloud_process.RESUME_DELAY", 0.4):
            await self.down()
            await self.until(lambda: cloud_extras.of(self.db.sid))
            cloud_runner.stop(self.db.sid)
            self.send("four")
            await self.turn_of("one", "four")
            await asyncio.sleep(0.5)
            self.assertNotIn(("turn_done",), self.told())
        self.log("user: four", self.done("Fourth."))
        await self.over()
        self.assertEqual(self.told("response", "turn_done"), [("response",), ("turn_done",)])

    async def test_after_a_restart(self):
        await self.begun()
        await self.more("two")
        await self.until(lambda: self.told("steer_sent"))
        await self.more("look", files=["a.png"])
        await self.down()
        await self.until(lambda: cloud_extras.waiting(self.db.sid))
        self.assertEqual([i["text"] for i in cloud_extras.waiting(self.db.sid)], ["look"])
        self.log(self.done("First."), "init: model=opus", "assistant: Yes.")
        await self.turn_of("one", "two")
        # Once more, in the middle of the turn that Claude began by itself. Nothing in the log carries its message.
        await self.down()
        self.log(self.done("Second."))
        await self.turn_of("one", "two", "look")
        self.log("user: look", self.done("Third."))
        await self.over()
        self.assertEqual(self.words(), ["one", "First.", "two", "Second.", "look", "Third."])
        self.assertEqual(self.runs(), [("one", "completed"), ("two", "completed"), ("look", "completed")])
        self.assertEqual(self.messages(), ["two"])

    async def test_a_restart_right_after_the_answer(self):
        await self.begun()
        await self.more("two")
        await self.until(lambda: self.told("steer_sent"))
        await self.more("look", files=["a.png"])
        never = asyncio.Event()

        async def track(*_):
            await never.wait()
        with patch("cloud_process.track_branch", track):
            self.copy(("user", "one"), ("assistant", "First.\nJAVIS_BRANCH: claude/x"))
            self.log(self.done("First. JAVIS_BRANCH: claude/x"), "init: model=opus", "assistant: Yes.")
            await self.until(lambda: self.told("response"))
            await self.down()
        (self.home / "rows.json").unlink()
        await self.turn_of("one", "two")
        self.log(self.done("Second."))
        await self.turn_of("one", "two", "look")
        self.log("user: look", self.done("Third."))
        await self.over()
        self.assertEqual(self.words(), ["one", "First.", "two", "Second.", "look", "Third."])

    async def test_a_restart_while_the_next_turn_starts(self):
        """Whether that one left is not known, so those behind it do not run by themselves. The page can ask for them."""
        await self.begun()
        await self.more("look", files=["a.png"])
        await self.more("three")
        never = asyncio.Event()

        async def start(*_):
            await never.wait()
        with patch("cloud_tasks.start", start):
            self.log(self.done("First."))
            await self.until(lambda: self.runs()[1:] == [("look", "submitted")])
            await self.down()
            await self.over()
        self.assertEqual((self.runs()[1], self.told()), (("look", "unknown"), [("steer_dropped", "three"), ("turn_done",)]))
        self.assertEqual(cloud_extras.lost(self.store, self.db.sid), [dict(text="three", failed=True)])
        await self.down()
        self.assertFalse(cloud_runner._tasks, "said once")

    async def test_a_restart_while_it_stops(self):
        await self.begun()
        await self.more("look", files=["a.png"])
        cloud_runner.stop(self.db.sid)
        await self.more("three")
        await self.until(lambda: self.messages() and self.told("steer_dropped"))
        await self.down()
        await self.turn_of("one", "three")
        self.log("user: three", self.done("Third."))
        await self.over()
        self.assertEqual((self.words(), self.runs()[0][1]), (["one", "look", "three", "Third."], "unknown"))


class Codex(More, unittest.IsolatedAsyncioTestCase):
    setUp, plan, calls, chat, until = (getattr(direct.Direct, n) for n in ("setUp", "plan", "calls", "chat", "until"))

    def seen(self):
        return [c.args[0] for c in self.sent.await_args_list]

    async def begun(self, *later):
        self.plan(dict(thread=direct.A, hang=True), *later)
        self.publish = self.sent
        b = self.db.select(self.pick, 0)
        cloud_runner.start_remote(self.db, b, self.db.accept(b, 1, "one", prompt="one"), "one", self.sent)
        await self.until(lambda: (self.home / "ready").exists())

    @unittest.skipIf(os.name == "nt", "needs SIGINT")
    async def test_it_waits_for_the_turn_and_can_cut_it_short(self):
        await self.begun(dict(thread=direct.A, answer="both"))
        first, second = await self.more("two"), await self.more("three")
        self.assertEqual([(i["mode"], i["can_now"]) for i in (first, second)], [("after", True)] * 2)
        self.assertEqual(len(self.calls()), 1)
        self.assertEqual(cloud_extras.send_now(self.db.sid, second["steer_id"]), {"ok": True})
        await self.over()
        self.assertEqual(self.calls()[1]["argv"], ["exec", "resume", "--cloud", "--json", direct.A, "-"])
        self.assertEqual(self.calls()[1]["text"], "two\n\nthree" + cloud_extras.CUT)
        self.assertEqual(self.chat(), ["one", "two", "three", "both"])
        self.assertEqual(self.runs(), [("one", "canceled"), ("two", "completed")])
        self.assertEqual(self.told(), [("turn_done",), ("steer_turn", "two", "three"), ("response",), ("turn_done",)])

    @unittest.skipIf(os.name == "nt", "needs SIGINT")
    async def test_stop_ends_what_waits(self):
        await self.begun()
        await self.more("two")
        cloud_runner.stop(self.db.sid)
        await self.over()
        self.assertEqual((len(self.calls()), self.told("steer_dropped", "steer_turn")), (1, [("steer_dropped", "two")]))

    async def waits(self, *plan):
        """A second turn whose message has not left yet: all places are taken."""
        self.plan(dict(thread=direct.A, answer="first"), *plan)
        self.publish = self.sent
        b, gate = self.db.select(self.pick, 0), asyncio.Semaphore(0)
        await cloud_runner.start_remote(self.db, b, self.db.accept(b, 1, "one", prompt="one"), "one", self.sent)
        b = self.db.get()
        ctx = patch("cloud_process._slots", gate)
        ctx.start()
        self.addCleanup(ctx.stop)
        cloud_runner.start_remote(self.db, b, self.db.accept(b, b["revision"], "two", prompt="two"), "two", self.sent)
        await self.until(lambda: cloud_extras.of(self.db.sid))
        return gate

    @unittest.skipIf(os.name == "nt", "needs SIGINT")
    async def test_send_now_never_loses_the_message_that_was_about_to_leave(self):
        gate = await self.waits(dict(thread=direct.A, hang=True), dict(thread=direct.A, answer="all"))
        held = await self.more("three")
        self.assertEqual(cloud_extras.send_now(self.db.sid, held["steer_id"]), {"ok": True})
        gate.release()
        await self.over()
        self.assertEqual([c["text"] for c in self.calls()[1:]], ["two", "three" + cloud_extras.CUT])
        self.assertEqual(self.chat(), ["one", "first", "two", "three", "all"])

    async def test_stop_between_two_turns(self):
        gate = await self.waits(dict(thread=direct.A, answer="second"), dict(thread=direct.A, answer="never"))
        await self.more("three")

        async def publish(frame):
            if frame["type"] == "turn_done":
                self.assertTrue(cloud_runner.stop(self.db.sid))
        self.sent.side_effect = publish
        gate.release()
        await self.over()
        await self.until(lambda: self.told("steer_dropped"))
        self.assertEqual((self.chat(), len(self.calls())), (["one", "first", "two", "three", "second"], 2))

    async def test_right_after_the_answer(self):
        self.plan(dict(thread=direct.A, answer="first"), dict(thread=direct.A, answer="second"))
        self.publish = self.sent
        b, gate = self.db.select(self.pick, 0), asyncio.Semaphore(1)
        await gate.acquire()
        with patch("cloud_process._slots", gate):
            cloud_runner.start_remote(self.db, b, self.db.accept(b, 1, "one", prompt="one"), "one", self.sent)
            await self.until(lambda: cloud_extras.of(self.db.sid))
            await self.more("two")
            gate.release()
            await self.over()
        self.assertEqual([c["text"].split("\n")[-1] for c in self.calls()], ["one", "two"])
        self.assertEqual(self.chat(), ["one", "first", "two", "second"])

    async def test_a_chat_that_is_free_again_drops_it(self):
        self.plan(dict(thread=direct.A, answer="`JAVIS_NO_PROJECT`"))
        self.publish = self.sent
        b, gate = self.db.select(self.pick, 0), asyncio.Semaphore(1)
        await gate.acquire()
        with patch("cloud_process._slots", gate):
            cloud_runner.start_remote(self.db, b, self.db.accept(b, 1, "one", prompt="one"), "one", self.sent)
            await self.until(lambda: cloud_extras.of(self.db.sid))
            await self.more("two")
            gate.release()
            await self.over()
        self.assertEqual((len(self.calls()), self.told("steer_dropped")), (1, [("steer_dropped", "two")]))
        self.assertIsNone(self.db.get()["locked_at"])


if __name__ == "__main__":
    unittest.main()
