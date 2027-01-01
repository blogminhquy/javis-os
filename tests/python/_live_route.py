"""Shared harness for the /ws/voice-live route tests. No network, no real Codex.

The route is a closure-heavy async function inside server/main.py, so the tests compile just that
function out of the module and run it in a namespace of fakes: a provider that records what the
route says to it, a brain (`_voice_ask_javis`) the test releases by hand, a browser socket, and a
real SessionStore in a temp directory.

    class MyTests(LiveRouteMixin, unittest.IsolatedAsyncioTestCase):
        async def test_x(self):
            async def script(prov, h): ...
            prov, frames, asks, saved = await self.run_route(script, ["answer for ask 0"])

`script(prov, h)` drives the call. `h` carries:
  until(cond, what)   wait for a condition or fail the test
  release(n)          let the n-th brain call return its answer
  asks, keys          request text and engine key of each brain call, in call order
  langs               the reply language pinned for each brain call (what the person spoke)
  progress            n -> the `progress` callback the route gave the n-th brain call
  frames, inbox       frames sent to the browser / frames the browser sends up
  route               the running route (await it to see the call end)
  after_call          (sid, request, result, status) of each answer posted to the chat after the call ended
  kept                handoff tasks the route left running when the call ended
  late_sends          frames the route tried to send on the socket after it closed it (must stay empty)
"""
from _paths import ROOT, SERVER  # noqa: F401
import ast
import asyncio
import json
import sys
import tempfile
import types
from pathlib import Path

import chat_owner
import lang
import localefmt
import sessions
import voice_live

# What the route reads from the `voice_live` module. Missing names stay None so a route that has
# not been changed yet fails on behaviour, not on a harness AttributeError.
_ROUTE_NAMES = ("is_followup_ack", "is_same_request", "is_noop_result", "FOLLOWUP_ACK",
                "parallel_request", "is_progress_question", "status_line",
                "STATUS_FIRST_S", "STATUS_EVERY_S", "STATUS_TICK_S", "DEFERRED_ACK", "LATE_RESULT_WAIT_S",
                "is_about_attachment", "ATTACHMENT_ACK", "ATTACHMENT_GUARD_S")


# Module-level helpers of main.py the route calls; compiled along with it.
_ROUTE_HELPERS = ("_live_call_lang",)


def route_tree():
    tree = ast.parse((SERVER / "main.py").read_text(encoding="utf-8"))
    route = next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "voice_live_ws")
    route.decorator_list = []
    helpers = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in _ROUTE_HELPERS]
    return ast.Module(body=helpers + [route], type_ignores=[])


class FakeProvider:
    """A ChatGPT-Live-shaped provider. `status_supported=False` makes it behave like the others
    (Gemini, OpenAI Realtime), which cannot speak a status line on their own."""
    name = "chatgpt"
    model = ""
    transport = "webrtc"
    wants_reconnect = False

    def __init__(self, status_supported=True):
        self.q = asyncio.Queue()
        self.results, self.acks, self.status_calls, self.readbacks = [], [], [], []
        self.status_supported = status_supported
        self.quiet = True
        self.closed = False
        self.after_close = []   # what the route said to the provider after closing it (must stay empty)

    def _note(self, what):
        if self.closed:
            self.after_close.append(what)

    async def connect(self): pass
    async def restore_history(self, history): pass
    def supports_async_tools(self): return True

    async def close(self):
        self.closed = True

    async def send_tool_running(self, cid, name): self._note("send_tool_running")
    async def send_context(self, text): pass
    async def send_text(self, text): pass

    async def send_tool_result(self, cid, name, result):
        self._note("send_tool_result")
        self.results.append((cid, result))

    async def send_tool_ack(self, cid, name, text):
        self._note("send_tool_ack")
        self.acks.append((cid, text))

    async def read_result(self, text):
        self._note("read_result")
        self.readbacks.append(text)

    async def wait_quiet(self, max_s):
        return True

    async def say_status(self, text):
        self._note("say_status")
        if self.status_supported:
            self.status_calls.append(text)
        return self.status_supported

    def is_quiet(self):
        return self.quiet

    async def events(self):
        while True:
            ev = await self.q.get()
            if ev is None:
                return
            yield ev


class DeferringProvider(FakeProvider):
    """A Gemini-3.1-shaped provider: tool calls must be answered at once, results arrive later."""
    name = "gemini"
    transport = "pcm"

    def __init__(self, status_supported=True):
        super().__init__(status_supported)
        self.late, self.waits = [], []

    def supports_async_tools(self): return False
    def defers_tool_results(self): return True

    async def wait_quiet(self, max_s):
        self.waits.append(max_s)
        while not self.quiet:
            await asyncio.sleep(0.01)
        return True

    async def send_late_result(self, text):
        self._note("send_late_result")
        self.late.append(text)


class LiveRouteMixin:
    provider_class = FakeProvider

    async def run_route(self, script, answers, status_supported=True, live_overrides=None, after_call_limit=600.0):
        with tempfile.TemporaryDirectory() as directory:
            store = sessions.SessionStore(str(Path(directory) / "sessions.db"))
            try:
                return await self._run_in(store, directory, script, answers, status_supported, live_overrides or {},
                                          after_call_limit)
            finally:
                store._conn.close()

    async def _run_in(self, store, directory, script, answers, status_supported, live_overrides, after_call_limit):
        sid = store.get_or_create(None, brain="brain", engine="test", model="test")
        frames, asks, keys, langs, progress = [], [], [], [], {}
        after_call, kept, late_sends = [], [], []
        inbox = asyncio.Queue()
        prov = self.provider_class(status_supported)

        class Socket:
            closed = False

            async def accept(self): pass

            async def send_text(self, text):
                if self.closed:
                    late_sends.append(json.loads(text))
                    raise RuntimeError("send on a closed websocket")
                frames.append(json.loads(text))

            async def receive(self):
                return {"text": json.dumps(await inbox.get())}

            async def close(self):
                self.closed = True

        gates = {}

        async def after_call_fake(conv_sid, brain, request, result, status="done"):
            after_call.append((conv_sid, request, result, status))
            return True

        async def ask(req, conv_sid, brain, key="", progress=None, call_lang=""):
            n = len(asks)
            asks.append(req)
            keys.append(key)
            langs.append(call_lang)
            progress_cbs[n] = progress
            gate = gates.setdefault(n, asyncio.Event())
            await gate.wait()
            return answers[n]

        progress_cbs = progress
        names = {n: getattr(voice_live, n, None) for n in _ROUTE_NAMES}
        names.update(live_overrides)
        namespace = dict(
            asyncio=asyncio, json=json, sys=sys, WebSocket=Socket, Query=lambda x: x, lang_mod=lang, localefmt=localefmt,
            cfgmod=types.SimpleNamespace(gate_active=lambda: False,
                                         read_settings=lambda: {"voice": {"live_provider": "chatgpt"}}),
            voice_live=types.SimpleNamespace(
                make_provider=lambda cfg, recognition_lang="vi-VN", memory_index="": prov, MEMORY_CHARS=4000, **names),
            openai_oauth=types.SimpleNamespace(write_codex_auth=lambda: None),
            _brain_memory_dir=lambda root: Path(directory), _brain_root=lambda b: directory,
            _fit_memory_index=lambda mem, cap=None: mem[:cap],
            _voice_ask_javis=ask, get_store=lambda: store, _brain_key=lambda b: b, chat_owner=chat_owner,
            _voice_persona=lambda sid, b: None,
            voice_call=types.SimpleNamespace(live_settings=lambda c: c, select_call_engine=lambda c: {"engine": "live"}),
            # Hang-up (issue 1315): handoffs still running are kept, then post their answer to the chat.
            _voice_after_call=after_call_fake, _nho_viec_nen_giong=lambda s, task: kept.append(task),
            VOICE_BG_TIMEOUT=after_call_limit)
        exec(compile(route_tree(), "live-route", "exec"), namespace)
        route = asyncio.ensure_future(namespace["voice_live_ws"](Socket(), sid, "brain", "vi-VN"))

        async def until(cond, what, tries=300):
            for _ in range(tries):
                if cond():
                    return
                await asyncio.sleep(0.01)
            self.fail("waited too long for: " + what)

        def release(n):
            gates.setdefault(n, asyncio.Event()).set()

        try:
            await script(prov, types.SimpleNamespace(until=until, release=release, asks=asks, keys=keys, langs=langs,
                                                     progress=progress, frames=frames, inbox=inbox, route=route,
                                                     after_call=after_call, kept=kept, late_sends=late_sends))
        finally:
            await inbox.put({"type": "stop"})
            await prov.q.put(None)
            for gate in gates.values():
                gate.set()
            await asyncio.wait_for(route, 5)
        return prov, frames, asks, [m for m in store.get_messages(sid)]
