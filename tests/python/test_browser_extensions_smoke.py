"""Extensions of the Browser page in a real, full Chromium.

Skipped when the machine only has the headless shell or no browser at all. What only a real browser can show: an
extension works in the tabs and sees their sign-ins, cannot read the machine's files or reach a service on it from
any of its parts, keeps its settings over a restart, and the tabs' cookies still never reach the disk.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401  - puts server/ on sys.path
import asyncio
import http.server
import io
import json
import os
import struct
import threading
import zipfile

import pytest

import browser_panel as bp

pytestmark = pytest.mark.skipif(not bp.find_executable(full=True)[0], reason="no full Chromium on this machine")

MANIFEST = {
    "manifest_version": 3, "name": "__MSG_name__", "version": "1.0", "default_locale": "en",
    "permissions": ["storage", "tabs", "offscreen"], "web_accessible_resources": [{"resources": ["frame.html"], "matches": ["<all_urls>"]}],
    "host_permissions": ["<all_urls>"], "background": {"service_worker": "bg.js"},
    "action": {"default_popup": "popup.html"}, "options_page": "options.html",
    "content_scripts": [{"matches": ["http://*/*"], "js": ["cs.js"]}]}
FILES = {
    # `runs` is kept by the extension itself, so it shows whether its settings outlive the browser.
    # What runs before DevTools holds it, outside the tabs' profile, or inside a web page, and WebSockets, all slipped
    # past a block that was set target by target.
    "reach.js": """
const reach = who => { for (const host of ['127.0.0.1', 'localhost', 'localhost.', 'a.localhost.', '0.0.0.0']) {
  const base = LOCAL.replace('127.0.0.1', host);
  fetch(base + '/reach/' + who, {mode: 'no-cors'}).catch(() => {});
  try { new WebSocket(base.replace('http', 'ws') + '/reach/' + who + '-socket'); } catch (e) {} } };""",
    "bg.js": """
importScripts('reach.js');
const mine = chrome.extension.inIncognitoContext ? 'tabs' : 'outside';   // both copies hear about the install
reach('background-' + mine);
chrome.runtime.onStartup.addListener(() => reach('startup-' + mine));
chrome.offscreen.createDocument({url: 'hidden.html', reasons: ['BLOBS'], justification: 'x'}).catch(() => {});
const tell = u => fetch(u, {credentials: 'include'}).then(r => r.text()).catch(e => 'refused');
chrome.runtime.onMessage.addListener((m, s, answer) => { (async () => {
  const {runs = 0} = await chrome.storage.local.get('runs');
  await chrome.storage.local.set({runs: runs + 1});
  const {[mine]: why = []} = await chrome.storage.local.get(mine);
  answer({site: await tell(m.origin + '/echo'), local: await tell(LOCAL + '/echo'), file: await tell(m.file), runs: runs + 1, why,
          agent: navigator.userAgent});
})(); return true; });
chrome.runtime.onInstalled.addListener(async d => {
  const {[mine]: why = []} = await chrome.storage.local.get(mine);
  await chrome.storage.local.set({[mine]: [...why, d.reason, await tell(FILE)]});
});""",
    "cs.js": """const f = document.createElement('iframe'); f.src = chrome.runtime.getURL('frame.html');
document.body.append(f);
chrome.runtime.sendMessage({origin: location.origin, file: FILE})
  .then(r => { document.documentElement.dataset.probe = JSON.stringify(r); });""",
    "hidden.html": "<script src=reach.js></script><script src=hidden.js></script>",
    "hidden.js": "reach('hidden'); fetch(LOCAL.replace('127.0.0.1', "
                 "'site.localhost') + '/seen/hidden', {mode: 'no-cors'});",
    "frame.html": "<script src=reach.js></script><script src=frame.js></script>",
    "frame.js": "reach('frame'); fetch(LOCAL.replace('127.0.0.1', 'site.localhost') + '/seen/frame', {mode: 'no-cors'});",
    "popup.html": "<body style='margin:0;width:240px;height:160px'><input id=f style='width:200px;height:40px'>"
                  "<script src=popup.js></script></body>",
    "popup.js": "f.oninput = () => chrome.storage.local.set({typed: f.value});",
    "_locales/en/messages.json": '{"name": {"message": "Probe"}}',
    "options.html": "<title>Probe options</title><h1>Options</h1>"}


class _Site(http.server.BaseHTTPRequestHandler):
    asked: list = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        self.asked.append(self.path)
        body = f"cookie={self.headers.get('Cookie', '')}".encode() if self.path == "/echo" else (
            b"<title>Site</title><body>hi<a id=file target=_blank href=/file>file</a>")
        self.send_response(200)
        if self.path == "/file":
            self.send_header("Content-Disposition", 'attachment; filename="report.pdf"')
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


async def _until(check, what, tries=100):
    for _ in range(tries):
        value = await check() if asyncio.iscoroutinefunction(check) else check()
        if value:
            return value
        await asyncio.sleep(0.1)
    raise AssertionError(f"never happened: {what}")


def test_extension_in_a_real_browser(tmp_path, monkeypatch):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Site)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    # The site stands for one on the internet: the one name on this machine that stays reachable.
    port, rules = srv.server_address[1], bp.machine_rules
    url, local = f"http://site.localhost:{port}/", f"http://127.0.0.1:{port}"
    monkeypatch.setattr(bp, "machine_rules", lambda *a: f"MAP site.localhost:{port} 127.0.0.1:{port}, {rules(*a)}")
    secret = tmp_path / "secret.txt"
    secret.write_text("TOP-SECRET", "utf-8")
    pack = io.BytesIO()
    with zipfile.ZipFile(pack, "w") as z:
        z.writestr("manifest.json", json.dumps(MANIFEST))
        for name, text in FILES.items():
            z.writestr(name, text.replace("FILE", json.dumps(secret.as_uri())).replace("LOCAL", json.dumps(local)))

    async def run():
        panel = bp.BrowserPanel(bp.PanelDeps(state_dir=lambda: tmp_path, javis_port=lambda: 1, vault=lambda: None,
                                             ui_lang=lambda: "vi"))
        viewer = bp.Viewer(brain_root=str(tmp_path / "brain"))
        messages, popup_frames = [], []

        async def drain():
            while True:
                item = await viewer.outbox.get()
                if isinstance(item, dict):
                    messages.append(item)
                elif item:
                    n = struct.unpack(">I", item[:4])[0]
                    head = json.loads(item[4:4 + n])
                    if head.get("popup"):
                        popup_frames.append((head, item[4 + n:]))
                    await panel.handle(viewer, {"type": "ack", **head})

        async def value(expression):
            tab = panel._tabs[panel._active]
            r = await panel._run.conn.call_quiet("Runtime.evaluate", {"expression": expression, "returnByValue": True},
                                                 session=tab.session)
            return ((r or {}).get("result") or {}).get("value")

        async def probe():
            async def seen():
                return await value("location.protocol == 'http:' && document.documentElement.dataset.probe")
            return json.loads(await _until(seen, "the extension's content script answered"))

        await panel.connect(viewer)
        drainer = asyncio.create_task(drain())
        try:
            assert panel._run.ext is None, "no extension yet: the light browser"
            await panel.handle(viewer, {"type": "resize", "w": 800, "h": 600, "dpr": 1, "mode": "desktop"})
            await panel.handle(viewer, {"type": "navigate", "url": url})
            await _until(lambda: panel._tabs[panel._active].title == "Site", "the page opened")
            await panel._set_cookies([{"name": "sid", "value": "SMOKEVALUE", "url": url, "expires": 4102444800}])

            # Installing the first one starts the browser again, with the same tab and the same sign-in.
            pending = await asyncio.to_thread(panel.extensions.prepare_file, pack.getvalue())
            ext = (await asyncio.to_thread(panel.extensions.commit, pending["token"]))["id"]
            await panel.apply_extensions(reload=ext)
            assert panel._run.ext is not None and panel.extension_error == ""
            assert [x["error"] for x in panel.extension_state()["extensions"]] == [""]
            first = await probe()
            assert [t.url for t in panel._tabs.values()] == [url]
            assert first["file"] == "refused", "an extension read a file of the machine"
            assert first["local"] == "refused" and "SMOKEVALUE" in first["site"]
            assert "SMOKEVALUE" in await value("document.cookie")
            # Bitwarden's background script looped at full CPU when it could not tell this was Chrome.
            assert " Chrome/" in first["agent"] and "Headless" not in first["agent"], first["agent"]

            await panel.handle(viewer, {"type": "navigate", "url": local})
            assert (await _until(lambda: next((m for m in messages if m["type"] == "error"), None), "a refusal"))[
                "code"] == "this_machine"

            # A link that opens a new tab, which closes itself as the download starts.
            await panel._run.conn.call("Runtime.evaluate", {"expression": "document.getElementById('file').click()",
                                                            "userGesture": True},
                                       session=panel._tabs[panel._active].session)
            saved = await _until(lambda: next((m for m in messages if m["type"] == "download"), None), "the download")
            assert (saved["name"], saved["state"]) == ("report.pdf", "done")
            assert (tmp_path / "brain" / saved["path"]).is_file()
            await _until(lambda: panel._active_tab() and panel._active_tab().url == url, "back on the page")

            # Its popup: seen, clicked and typed into, then closed.
            await panel.handle(viewer, {"type": "extension_press", "id": ext})
            await _until(lambda: popup_frames, "a picture of the popup")
            head, jpeg = popup_frames[-1]
            assert jpeg[:2] == b"\xff\xd8" and head["w"] >= 200 and head["h"] >= 100
            popup = panel._run.ext.popup
            for kind in ("down", "up"):
                await panel.handle(viewer, {"type": "mouse", "to": "popup", "kind": kind, "x": 50, "y": 20,
                                            "button": "left"})
            await panel.handle(viewer, {"type": "text", "to": "popup", "text": "Quý"})

            async def typed():
                return await panel._run.ext._value(popup.session, "f.value") == "Quý"
            await _until(typed, "text typed into the popup")
            await panel.handle(viewer, {"type": "popup_close"})
            await _until(lambda: any(m["type"] == "popup_closed" for m in messages), "the popup closed")

            # Off and on, without another start.
            pid = panel._run.proc.pid
            await asyncio.to_thread(panel.extensions.set_enabled, ext, False)
            await panel.apply_extensions()
            await panel.handle(viewer, {"type": "reload"})
            await asyncio.sleep(1)
            assert await value("location.protocol == 'http:' && !document.documentElement.dataset.probe") is True
            await asyncio.to_thread(panel.extensions.set_enabled, ext, True)
            await panel.apply_extensions()
            await panel.handle(viewer, {"type": "reload"})
            assert (await probe())["file"] == "refused"
            assert panel._run.proc.pid == pid

            # Its settings page is a tab like any other.
            await panel.open_extension_options(ext)
            await _until(lambda: panel._tabs[panel._active].title == "Probe options", "the settings page")

            await panel.stop("manual", save_back=False)
            await panel.ensure_started()
            last = await probe()
            assert last["why"] == ["install", "refused"], f"{last}: told it is new, once, and never able to read a file"
            assert last["runs"] == 3, "the extension's own settings outlive the browser"
            assert (await value("document.cookie")) == "", "the tabs' cookies do not"

            # An extension that closes every tab takes the browser's sign-ins along: it starts again by itself.
            pid = panel._run.proc.pid
            for target in [panel._run.ext.anchor, *panel._tabs]:
                await panel._run.conn.call_quiet("Target.closeTarget", {"targetId": target})
            await _until(lambda: panel._run and panel._run.proc.pid != pid and panel._active_tab(), "a new browser")
            assert panel._run.ext is not None
            await _until(lambda: {"/seen/hidden", "/seen/frame"} <= set(_Site.asked), "every part of it ran")
            assert not [p for p in _Site.asked if p.startswith("/reach/")], "an extension reached a service here"
        finally:
            await panel.stop("manual", save_back=False)
            drainer.cancel()
        for root, _, files in os.walk(tmp_path / "browser-panel"):
            for name in files:
                with open(os.path.join(root, name), "rb") as f:
                    assert b"SMOKEVALUE" not in f.read(), name

    try:
        asyncio.run(run())
    finally:
        srv.shutdown()


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
