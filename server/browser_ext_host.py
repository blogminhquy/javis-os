"""Extensions inside the running browser of the Browser page.

browser_extensions.py checks and stores them; browser_panel.py owns the browser. This module is what is different
once the browser runs extensions (`run.ext` is set):

- Extensions do not run in a private context made with Target.createBrowserContext, so the browser starts with
  --incognito instead, on a profile folder that stays. The tabs' cookies are in RAM just the same; what stays on disk
  is the extensions' own data (their settings).
- The page the browser opens at start is the anchor. Nobody sees it. It keeps the incognito profile, and with it
  every cookie, alive when the last tab closes, and new tabs are opened from it, because Target.createTarget only
  reaches the ordinary profile.
- Loading, on, off and removal go through DevTools and the chrome://extensions page, on a running browser.
- Chromium lets an unpacked extension read the machine's files (file://) unless told otherwise before. So a new one
  is loaded as an empty shell under its own ID first, and taking that right from the shell is what brings in the real
  files (_first_load). One that still has the right afterwards is turned off.
"""
from __future__ import annotations

import asyncio
import json
import os
import secrets
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

import browser_extensions
import localefmt
from cdp_client import CdpError

GATE_S = 30             # a held target goes on after this even if the checks never finished
POPUP_WAIT_S = 4.0
CHECK_S = 3             # an extension that was just switched on may take a moment
UNPACKED = 4            # Chromium's number for where such an extension came from
CONTROL_URL = "chrome://extensions/"
_IS_POPUP = "!!(window.chrome&&chrome.extension&&chrome.extension.getViews({type:'popup'}).includes(window))"
_LIST = ("chrome.developerPrivate.getExtensionsInfo({includeDisabled:true,includeTerminated:true}).then(l=>"
         "JSON.stringify(l.map(x=>({id:x.id,path:x.path||'',on:x.state==='ENABLED',"
         "files:!!(x.fileAccess&&x.fileAccess.isActive),inc:!!(x.incognitoAccess&&x.incognitoAccess.isActive)}))))")
# Chromium reloads an extension whose rights change, from its folder; done once it is back.
_LOCK = """new Promise(done => {
  const id = %s, events = chrome.developerPrivate.onItemStateChanged;
  let away = false;
  const end = () => { clearTimeout(timer); events.removeListener(seen); done(1); };
  const seen = e => {
    if (e.item_id !== id) return;
    if (e.event_type === 'UNLOADED') away = true;
    else if (e.event_type === 'LOADED' && away) end();
  };
  const timer = setTimeout(end, 5000);
  events.addListener(seen);
  chrome.developerPrivate.updateExtensionConfiguration(
    {extensionId: id, fileAccess: false, incognitoAccess: true}).catch(end);
})"""
_RELOAD = ("chrome.developerPrivate.reload(%s,{failQuietly:true,populateErrorForUnpacked:true})"
           ".then(e=>e?e.error:'',e=>String(e))")
_READY = "!!(window.chrome&&chrome.developerPrivate&&chrome.developerPrivate.getExtensionsInfo&&chrome.management)"


@dataclass
class Popup:
    """An extension's popup, open over the page."""
    id: str             # for the dashboard
    ext: str
    target: str
    session: str
    seq: int = 0
    owed: Optional[int] = None      # Chromium waits for the ack of this frame


def _same_path(a: str, b) -> bool:
    return os.path.normcase(os.path.realpath(str(a))) == os.path.normcase(os.path.realpath(str(b)))


def seed_profile(profile: Path, downloads: Path) -> None:
    """Before every start: the settings DevTools cannot reach in this mode, and what a crash leaves behind (blocking)."""
    folder = profile / "Default"
    folder.mkdir(parents=True, exist_ok=True)
    # Left by a browser that was killed. Chromium takes a lock from another host name (a rebuilt container) for a
    # live browser and refuses to start; an old port file would be read as this start's.
    for name in ("SingletonLock", "SingletonSocket", "SingletonCookie", "DevToolsActivePort"):
        try:
            os.unlink(profile / name)
        except OSError:
            pass
    file = folder / "Preferences"
    try:
        prefs = json.loads(file.read_text("utf-8"))
        if not isinstance(prefs, dict):
            prefs = {}
    except (OSError, ValueError):
        prefs = {}

    def part(owner: dict, name: str) -> dict:
        if not isinstance(owner.get(name), dict):
            owner[name] = {}
        return owner[name]
    asks = part(part(prefs, "profile"), "default_content_setting_values")
    asks.update({k: 2 for k in ("geolocation", "notifications", "media_stream_mic", "media_stream_camera",
                                "midi_sysex", "clipboard")})
    part(prefs, "download").update({"default_directory": str(downloads), "prompt_for_download": False})
    part(prefs, "savefile")["default_directory"] = str(downloads)
    tmp = folder / f"Preferences-{secrets.token_hex(4)}.tmp"
    tmp.write_text(json.dumps(prefs, ensure_ascii=False), "utf-8")
    os.replace(tmp, file)


def remembered(profile: Path) -> set:
    """The unpacked extensions this profile brings back by itself when the browser starts (blocking)."""
    try:
        known = json.loads((profile / "Default" / "Preferences").read_text("utf-8"))["extensions"]["settings"]
        return {k for k, v in known.items() if isinstance(v, dict) and v.get("location") == UNPACKED and v.get("path")}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return set()


def forget(profile: Path, ext_id: str, everything: bool) -> None:
    """Delete what a removed extension kept in the profile, while no browser runs on it (blocking). Every folder of
    its data carries its ID. `everything`: it was the last one, so the whole profile goes."""
    if everything:
        shutil.rmtree(profile, ignore_errors=True)
        return
    for root, folders, _ in os.walk(profile):
        for name in [n for n in folders if ext_id in n]:
            folders.remove(name)
            shutil.rmtree(os.path.join(root, name), ignore_errors=True)


class ExtensionHost:
    """`patterns()`: the Fetch.enable patterns every target gets."""

    def __init__(self, conn, store, patterns: Callable[[], list]):
        self.conn = conn
        self.store = store
        self.patterns = patterns
        self.context = ""               # the incognito profile every tab lives in
        self.anchor = ""
        self.anchor_session = ""
        self.gate = asyncio.Event()     # set: extension code may run
        self.popup: Optional[Popup] = None
        self.failed: dict = {}          # extension id -> why it does not run
        self._anchored = asyncio.Event()
        self._lock = asyncio.Lock()
        self._opening = asyncio.Lock()
        self._born: Optional[asyncio.Future] = None
        self._controls: dict = {}       # target id -> session of a page outside the incognito profile
        self._probes: dict = {}         # session on a tab target -> future of the page target inside it
        self._tabs: dict = {}           # page target id -> tab target id
        self._popup_for = ""
        self._popup_until = 0.0
        self.on_popup: Callable[[Popup], None] = lambda p: None

    # ---------------- targets ----------------
    async def claim(self, session: str, info: dict, parent: str) -> bool:
        """A new target: True when it is this module's business and not a tab, a frame or a worker of the panel."""
        kind, tid, ctx = info.get("type", ""), info.get("targetId", ""), info.get("browserContextId", "")
        if parent in self._probes:
            if not self._probes[parent].done():
                self._probes[parent].set_result(tid)
            return True
        if kind == "tab":
            return True
        if parent:
            return False
        if kind == "page" and not self.anchor:
            self.anchor, self.anchor_session, self.context = tid, session, ctx
            await self.conn.call_quiet("Runtime.runIfWaitingForDebugger", session=session)
            self._anchored.set()
            return True
        if kind != "other":
            return False
        if ctx != self.context:
            # The chrome://extensions page, or the hidden page of an extension's other copy.
            self._controls[tid] = session
            await self.conn.call_quiet("Fetch.enable", {"patterns": self.patterns()}, session=session)
            await self.conn.call_quiet("Runtime.runIfWaitingForDebugger", session=session)
            return True
        await self._other(tid, session)
        return True

    def gone(self, target_id: str) -> str:
        """A target closed. "popup" or "anchor" when it was one of those."""
        self._controls.pop(target_id, None)
        self._tabs.pop(target_id, None)
        if self.popup is not None and self.popup.target == target_id:
            return "popup"
        if target_id == self.anchor:
            self.anchor_session = ""
            return "anchor"
        return ""

    async def hold(self, url: str) -> None:
        """Before a target runs: extension code waits here while extensions are being changed."""
        if not url.startswith("chrome-extension://"):
            return
        try:
            await asyncio.wait_for(self.gate.wait(), GATE_S)
        except asyncio.TimeoutError:
            pass

    async def _other(self, tid: str, session: str) -> None:
        """A popup, or a hidden page an extension works in (chrome.offscreen)."""
        go = self.conn.call_quiet
        await go("Fetch.enable", {"patterns": self.patterns()}, session=session)
        await asyncio.gather(
            go("Target.setAutoAttach", {"autoAttach": True, "waitForDebuggerOnStart": True, "flatten": True},
               session=session),
            go("Page.enable", session=session), go("Runtime.runIfWaitingForDebugger", session=session))
        ext = self._popup_for
        while ext and self._popup_for == ext and time.monotonic() < self._popup_until:
            if await self._value(session, _IS_POPUP):
                self._popup_for = ""
                self.popup = Popup(id=secrets.token_hex(4), ext=ext, target=tid, session=session)
                self.on_popup(self.popup)
                return
            await asyncio.sleep(0.05)

    async def _value(self, session: str, expression: str, timeout: float = 5.0):
        """The value of an expression, None on any failure."""
        res = await self.conn.call_quiet("Runtime.evaluate", {
            "expression": expression, "returnByValue": True, "awaitPromise": True, "userGesture": True},
            session=session, timeout=timeout)
        return ((res or {}).get("result") or {}).get("value")

    # ---------------- start ----------------
    async def begin(self, expect: set) -> None:
        """After the DevTools connection is up and auto-attach is on: wait for the anchor, load the extensions.
        `expect`: those the profile loads by itself, which takes a moment. Loading them a second time would tell them
        they were updated."""
        try:
            await asyncio.wait_for(self._anchored.wait(), 15)
        except asyncio.TimeoutError as e:
            raise CdpError("the first page did not appear") from e
        await self.sync(expect=expect)

    async def _open_control(self) -> tuple:
        """(target id, session) of a chrome://extensions page nobody sees, ready to take commands."""
        tid = (await self.conn.call("Target.createTarget", {"url": CONTROL_URL, "hidden": True}))["targetId"]
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            session = self._controls.get(tid)
            if session and await self._value(session, _READY):
                return tid, session
            await asyncio.sleep(0.05)
        await self.conn.call_quiet("Target.closeTarget", {"targetId": tid})
        raise CdpError("chrome://extensions did not open")

    async def sync(self, reload: str = "", expect: set = frozenset()) -> None:
        """Make the browser run exactly the extensions that are installed and on. `reload`: the id of one whose files
        changed. Afterwards `failed` says which ones do not run, and why."""
        rows = await asyncio.to_thread(self.store.rows)
        async with self._lock:
            # A server that died in the middle of a first load left the shell in place, and Chromium remembers that one.
            stuck = await asyncio.to_thread(
                lambda: {r["id"] for r in rows if browser_extensions.restore_manifest(self.store.folder(r["id"]))})
            self.gate.clear()
            tid = ""
            try:
                tid, page = await self._open_control()
                # Developer mode: without it Chromium turns unpacked extensions off and forgets them at the next start.
                await self._value(page, "chrome.developerPrivate.updateProfileConfiguration({inDeveloperMode:true})")
                have = await self._loaded(page)
                deadline = time.monotonic() + 3
                while not expect <= set(have) and time.monotonic() < deadline:
                    await asyncio.sleep(0.05)
                    have = await self._loaded(page)
                for ext_id in set(have) - {r["id"] for r in rows}:
                    await self.conn.call_quiet("Extensions.uninstall", {"id": ext_id})
                self.failed = {}
                for row in rows:
                    try:
                        await self._bring(page, row, have.get(row["id"]),
                                          reload == row["id"] or row["id"] in stuck)
                    except CdpError as e:
                        self.failed[row["id"]] = str(e).split(": ", 1)[-1][:300]
                await self._check(page, [r["id"] for r in rows if r.get("enabled") and r["id"] not in self.failed])
            finally:
                if tid:
                    await self.conn.call_quiet("Target.closeTarget", {"targetId": tid})
                self.gate.set()

    async def _loaded(self, page: str) -> dict:
        raw = await self._value(page, _LIST, timeout=15)
        try:
            return {x["id"]: x for x in json.loads(raw)}
        except (TypeError, ValueError) as e:
            raise CdpError("chrome://extensions did not answer") from e

    async def _bring(self, page: str, row: dict, now: Optional[dict], reload: bool) -> None:
        if not row.get("enabled"):
            if now and now["on"]:
                await self._switch(page, row["id"], False)
            return
        folder = await asyncio.to_thread(self.store.folder, row["id"])
        if not now:
            await self._first_load(page, row, folder)
        elif not _same_path(now["path"], folder):
            await self._load(page, folder, row["id"])       # the state folder moved
        elif reload:
            await self._reload(page, row["id"])
        if not await self._is_on(page, row["id"]):
            await self._switch(page, row["id"], True)
        if not await self._is_on(page, row["id"]):
            # Loading also grants what a newer version asks for, where switching leaves Chromium waiting for an answer
            # to a question nobody sees. And it says what is wrong with an extension it refuses.
            await self._load(page, folder, row["id"])

    async def _is_on(self, page: str, ext_id: str) -> bool:
        return bool((await self._loaded(page)).get(ext_id, {}).get("on"))

    async def _load(self, page: str, folder: Path, ext_id: str) -> None:
        await self._load_unpacked(folder, ext_id)
        # What came in through DevTools is forgotten at the next start, unless Chromium reloaded it itself since.
        await self._reload(page, ext_id)

    async def _load_unpacked(self, folder: Path, ext_id: str) -> None:
        res = await self.conn.call("Extensions.loadUnpacked", {"path": str(folder), "enableInIncognito": True},
                                   timeout=30)
        if res.get("id") != ext_id:
            await self.conn.call_quiet("Extensions.uninstall", {"id": res.get("id") or ""})
            raise CdpError("loaded under another ID")

    async def _reload(self, page: str, ext_id: str) -> None:
        why = await self._value(page, _RELOAD % json.dumps(ext_id), timeout=30)
        if why:
            raise CdpError(str(why))

    async def _first_load(self, page: str, row: dict, folder: Path) -> None:
        """The empty shell has the real one's key, so its ID, and no code. Chromium keeps the rights set on it."""
        try:
            await asyncio.to_thread(browser_extensions.put_shell, folder, row["name"])
            await self._load_unpacked(folder, row["id"])
        finally:
            await asyncio.to_thread(browser_extensions.restore_manifest, folder)
        await self._value(page, _LOCK % json.dumps(row["id"]), timeout=15)

    async def _switch(self, page: str, ext_id: str, on: bool) -> None:
        await self._value(page, f"chrome.management.setEnabled({json.dumps(ext_id)},{json.dumps(on)})")

    async def _check(self, page: str, want: list) -> None:
        """What is on must really run in the tabs, and may not read file://. One that does not pass is turned off."""
        deadline = time.monotonic() + CHECK_S
        while True:
            have = await self._loaded(page)
            bad = [i for i in want if not have.get(i, {}).get("on") or have[i]["files"] or not have[i]["inc"]]
            if not bad or time.monotonic() > deadline:
                break
            await asyncio.sleep(0.1)
        for ext_id in bad:
            if have.get(ext_id, {}).get("on"):
                await self._switch(page, ext_id, False)
            self.failed[ext_id] = localefmt.chu("Chromium không bật được tiện ích này.",
                                                "Chromium could not turn this extension on.")

    # ---------------- tabs ----------------
    async def open_tab(self, url: str) -> str:
        """A new tab in the incognito profile. Returns its target id once the panel took it in (see born())."""
        async with self._opening:
            self._born = asyncio.get_running_loop().create_future()
            try:
                await self.conn.call("Runtime.evaluate", {"expression": "window.open('about:blank');0",
                                                          "userGesture": True}, session=self.anchor_session)
                tid, session = await asyncio.wait_for(self._born, 15)
            except asyncio.TimeoutError as e:
                raise CdpError("the new tab did not open") from e
            finally:
                self._born = None
        await self.conn.call_quiet("Runtime.evaluate", {"expression": "window.opener=null;0"}, session=session)
        return tid

    def born(self, info: dict, session: str) -> None:
        """The panel took in a tab: hand it to open_tab() when the anchor opened it."""
        if info.get("openerId") == self.anchor and self._born is not None and not self._born.done():
            self._born.set_result((info.get("targetId", ""), session))

    async def _tab_of(self, page_id: str) -> str:
        """The "tab" target around a page: what Extensions.triggerAction wants. Nothing links the two in the target
        list, so look inside each tab once."""
        if page_id not in self._tabs:
            res = await self.conn.call("Target.getTargets", {"filter": [{"type": "tab"}]})
            known = set(self._tabs.values())
            for info in res.get("targetInfos") or []:
                if info["targetId"] in known:
                    continue
                r = await self.conn.call_quiet("Target.attachToTarget", {"targetId": info["targetId"], "flatten": True})
                if not r:
                    continue
                session = r["sessionId"]
                self._probes[session] = found = asyncio.get_running_loop().create_future()
                await self.conn.call_quiet("Target.setAutoAttach", {
                    "autoAttach": True, "waitForDebuggerOnStart": False, "flatten": True}, session=session)
                try:
                    self._tabs[await asyncio.wait_for(found, 2)] = info["targetId"]
                except asyncio.TimeoutError:
                    pass
                finally:
                    await self.conn.call_quiet("Target.detachFromTarget", {"sessionId": session})
                    self._probes.pop(session, None)
                if page_id in self._tabs:
                    break
        return self._tabs.get(page_id, "")

    # ---------------- the action button ----------------
    async def press(self, ext_id: str, page_id: str) -> None:
        """What a click on the extension's icon does: its popup opens (on_popup), or it acts on the page."""
        await self.close_popup()
        tab = await self._tab_of(page_id)
        if not tab:
            raise CdpError("the tab was not found")
        self._popup_for, self._popup_until = ext_id, time.monotonic() + POPUP_WAIT_S
        await self.conn.call("Extensions.triggerAction", {"id": ext_id, "targetId": tab}, timeout=8)

    async def close_popup(self) -> None:
        self._popup_for = ""
        p = self.popup
        if p is not None:
            await self.conn.call_quiet("Target.closeTarget", {"targetId": p.target})
