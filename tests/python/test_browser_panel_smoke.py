"""Browser page with a real Chromium (spec docs/dev/2026-12-trinh-duyet-tren-javis-spec.txt, section 9).

Skipped when the machine has no Chromium, Chrome or Edge (and none was downloaded on the Tools page), so CI without
a browser stays green. The Windows CI job runs it with the Chrome that windows-latest ships, and fails on a skip. With one: the browser starts over the pipe, frames arrive, Vietnamese text lands as typed,
a cookie set in the private context never reaches the profile on disk, and stopping leaves no process behind.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401  - puts server/ on sys.path
import asyncio
import http.server
import json
import os
import struct
import threading

import pytest

import browser_panel as bp

pytestmark = pytest.mark.skipif(not bp.find_executable()[0], reason="no Chromium on this machine")

PAGE = (b'<!doctype html><html><head><meta charset="utf-8"><title>Smoke</title></head><body style="margin:0">'
        b'<input id="f" style="position:absolute;left:10px;top:10px;width:300px;height:40px"></body></html>')


class _Site(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(PAGE)))
        self.end_headers()
        self.wfile.write(PAGE)


def _children(pid: int) -> list:
    try:
        with open(f"/proc/{pid}/task/{pid}/children") as f:
            return [int(x) for x in f.read().split()]
    except OSError:
        return []


async def _next(viewer, want, timeout=15):
    """The next JSON message of type `want` (frames and other messages are skipped)."""
    async def loop():
        while True:
            item = await viewer.outbox.get()
            if isinstance(item, dict) and item.get("type") == want:
                return item
    return await asyncio.wait_for(loop(), timeout)


async def _frame(viewer, timeout=15):
    async def loop():
        while True:
            item = await viewer.outbox.get()
            if isinstance(item, (bytes, bytearray)):
                n = struct.unpack(">I", item[:4])[0]
                return json.loads(item[4:4 + n]), bytes(item[4 + n:])
    return await asyncio.wait_for(loop(), timeout)


def test_real_browser_end_to_end(tmp_path):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Site)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/"

    async def run():
        panel = bp.BrowserPanel(bp.PanelDeps(state_dir=lambda: tmp_path, javis_port=lambda: 1,
                                             vault=lambda: None, ui_lang=lambda: "vi"))
        viewer = bp.Viewer(brain_root=str(tmp_path / "brain"))
        await panel.connect(viewer)
        hello = await _next(viewer, "hello")
        assert hello["max_tabs"] == bp.max_tabs()
        # The first tab is Javis's own, so the dashboard puts its start page on it.
        assert [t["own"] for t in hello["tabs"]] == [True]
        pid = panel._run.proc.pid
        proc = panel._run.proc
        profile = panel._run.profile
        if os.name == "nt":
            # DevTools is a port there, so a crashed Javis would leave the browser running without the job.
            assert panel._run.job, "the browser runs inside a Windows job object"
        try:
            await panel.handle(viewer, {"type": "resize", "w": 800, "h": 600, "dpr": 1, "mode": "desktop"})
            await panel.handle(viewer, {"type": "navigate", "url": url})
            for _ in range(60):
                tab = panel._tabs.get(panel._active)
                if tab and tab.title == "Smoke" and not tab.loading:
                    break
                await asyncio.sleep(0.25)
            header, jpeg = await _frame(viewer)
            assert jpeg[:2] == b"\xff\xd8" and header["w"] and header["tab"] == panel._active
            await panel.handle(viewer, {"type": "ack", "seq": header["seq"]})

            # Click into the field, then type the way the dashboard does: text, a backspace, more text.
            for kind in ("down", "up"):
                await panel.handle(viewer, {"type": "mouse", "kind": kind, "x": 50, "y": 30, "button": "left"})
            await panel.handle(viewer, {"type": "text", "text": "Quý ơii"})
            await panel.handle(viewer, {"type": "backspace", "count": 1})
            await panel.handle(viewer, {"type": "text", "text": " đây"})
            tab = panel._tabs[panel._active]
            val = ""
            for _ in range(40):
                r = await panel._run.conn.call("Runtime.evaluate", {"expression": "document.getElementById('f').value",
                                                                     "returnByValue": True}, session=tab.session)
                val = (r.get("result") or {}).get("value")
                if val == "Quý ơi đây":
                    break
                await asyncio.sleep(0.1)
            assert val == "Quý ơi đây"

            # A cookie in the private context lives in RAM only.
            await panel._run.conn.call("Storage.setCookies", {"browserContextId": panel._run.context, "cookies": [
                {"name": "smoke_sid", "value": "SMOKEVALUE", "url": url, "expires": 4102444800}]})
            assert any(c["name"] == "smoke_sid" for c in await panel._context_cookies())
            await asyncio.sleep(1.5)
            for root, _, files in os.walk(profile):
                for name in files:
                    try:
                        with open(os.path.join(root, name), "rb") as f:
                            assert b"SMOKEVALUE" not in f.read(), name
                    except OSError:
                        pass

            # A refused address is said, not opened.
            await panel.handle(viewer, {"type": "navigate", "url": "file:///etc/passwd"})
            err = await _next(viewer, "error")
            assert err["code"] == "bad_url"

            # A blank window the page opens and writes into (a receipt) is not Javis's own: no start page covers it.
            tab = panel._tabs[panel._active]
            await panel._run.conn.call("Runtime.evaluate", {
                "expression": "window.open('').document.write('<h1>Receipt</h1>')", "userGesture": True},
                session=tab.session)
            popup = None
            for _ in range(40):
                popup = next((t for t in panel._tabs.values() if t.id != tab.id), None)
                if popup:
                    break
                await asyncio.sleep(0.1)
            assert popup is not None and popup.public()["own"] is False and tab.public()["own"] is True

            # New tab: its very first nav already says `own`, so the dashboard's start page never hides in between
            # (which would drop what the user is typing).
            while not viewer.outbox.empty():
                viewer.outbox.get_nowait()
            await panel.handle(viewer, {"type": "tab_new"})
            nav = None
            for _ in range(40):
                nav = await _next(viewer, "nav")
                if nav["tab"] not in (tab.id, popup.id):
                    break
            assert nav["tab"] not in (tab.id, popup.id) and nav["own"] is True

            # New tab twice in a row: the second one stays on screen, even when the first attaches late.
            await panel.handle(viewer, {"type": "tab_new"})
            first = panel._active
            await panel.handle(viewer, {"type": "tab_new"})
            second = panel._active
            await asyncio.sleep(1.0)
            assert first != second and panel._active == second
        finally:
            await panel.stop("manual", save_back=False)
        assert panel._run is None and not profile.exists()
        if os.name == "nt":
            assert proc.poll() is not None            # /proc below only exists on Linux
        for _ in range(20):
            if not _children(pid) and not os.path.exists(f"/proc/{pid}/status"):
                break
            await asyncio.sleep(0.25)
        alive = os.path.exists(f"/proc/{pid}/status")
        if alive:
            with open(f"/proc/{pid}/status") as f:
                alive = "zombie" not in f.read()
        assert not alive and not _children(pid)

    try:
        asyncio.run(run())
    finally:
        srv.shutdown()
