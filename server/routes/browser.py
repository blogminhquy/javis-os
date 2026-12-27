"""The Browser page's WebSocket and REST endpoints (spec docs/dev/2026-12-trinh-duyet-tren-javis-spec.txt, 5.11).

Every endpoint needs a real dashboard sign-in, the same rule as the Cookies page: an API token cannot drive this
browser, read what it shows, or save a sign-in from it. The browser itself lives in browser_panel.py; downloads
on disk in browser_downloads.py.
"""
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from fastapi import APIRouter, Body, File, Query, Request, UploadFile, WebSocket
from fastapi.responses import JSONResponse
from starlette.websockets import WebSocketDisconnect

import browser_bookmarks
import browser_downloads
import browser_extensions
import browser_panel
import config as cfgmod
import localefmt
import login_vault

MAX_PACKET = 100_000      # characters in one WebSocket message from the dashboard
MAX_DELETE = 500
AUTO_CLEAN_CHOICES = (0, 30)


@dataclass
class BrowserDeps:
    """`has_session(request_or_websocket)`: a real dashboard sign-in (API tokens refused).
    `brain_root(brain)`: the brain folder for the dashboard's `brain` parameter, as the terminal resolves it.
    `kept_files(brain_root)`: absolute paths attached to a project or a chat, which count as "in use"."""
    has_session: Callable
    brain_root: Callable[[str], str]
    kept_files: Callable[[str], set]
    state_dir: Callable[[], Path]
    javis_port: Callable[[], int]


_DEPS: BrowserDeps = None
_BOOKMARKS: browser_bookmarks.BookmarkStore = None
_CHANGING = asyncio.Lock()      # one change to the installed extensions at a time


def _denied():
    return JSONResponse({"ok": False, "error": localefmt.chu("cần đăng nhập dashboard", "dashboard sign-in required")},
                        status_code=401)


def _bad(msg: str, status: int = 400, code: str = ""):
    return JSONResponse({"ok": False, "error": msg, "code": code}, status_code=status)


def _panel() -> browser_panel.BrowserPanel:
    return browser_panel.current()


def _settings_days() -> int:
    try:
        return int(((cfgmod.read_settings().get("browser") or {}).get("auto_clean_days")) or 0)
    except (TypeError, ValueError):
        return 0


async def _pump(ws: WebSocket, viewer: browser_panel.Viewer) -> None:
    """viewer.outbox -> the socket, one writer so frames and messages never interleave."""
    while True:
        item = await viewer.outbox.get()
        if item is None:
            break
        if isinstance(item, (bytes, bytearray)):
            await ws.send_bytes(bytes(item))
        else:
            await ws.send_text(json.dumps(item, ensure_ascii=False))
    try:
        await ws.close()
    except Exception:  # noqa: BLE001 - already closed by the other side
        pass


def _make_router() -> APIRouter:
    router = APIRouter()

    @router.websocket("/ws/browser")
    async def browser_ws(ws: WebSocket, brain: str = Query("brain")):
        if not _DEPS.has_session(ws):
            await ws.close(code=1008)
            return
        await ws.accept()
        panel = _panel()
        viewer = browser_panel.Viewer(brain_root=str(_DEPS.brain_root(brain) or ""))
        writer = asyncio.create_task(_pump(ws, viewer))
        try:
            try:
                await panel.connect(viewer)
            except browser_panel.PanelError as e:
                viewer.send({"type": "error", "code": e.code, "message": str(e)})
            while not viewer.gone:
                msg = await ws.receive()
                if msg.get("type") == "websocket.disconnect":
                    break
                text = msg.get("text")
                if not text or len(text) > MAX_PACKET:
                    continue
                try:
                    data = json.loads(text)
                except ValueError:
                    continue
                if isinstance(data, dict):
                    await panel.handle(viewer, data)
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            await panel.disconnect(viewer)
            viewer.close()
            try:
                await asyncio.wait_for(writer, 2)
            except (asyncio.TimeoutError, Exception):  # noqa: BLE001
                writer.cancel()

    @router.get("/browser/status")
    async def browser_status(request: Request):
        if not _DEPS.has_session(request):
            return _denied()
        return {"ok": True, **(await asyncio.to_thread(_panel().status))}

    @router.post("/browser/close")
    async def browser_close(request: Request):
        if not _DEPS.has_session(request):
            return _denied()
        await _panel().stop("manual")
        return {"ok": True}

    @router.get("/browser/save-login/preview")
    async def save_preview(request: Request, tab: str = Query("")):
        if not _DEPS.has_session(request):
            return _denied()
        try:
            return {"ok": True, **(await _panel().save_preview(tab))}
        except browser_panel.PanelError as e:
            return _bad(str(e), 409, e.code)

    @router.post("/browser/save-login")
    async def save_login(request: Request, payload: dict = Body(None)):
        if not _DEPS.has_session(request):
            return _denied()
        p = payload or {}
        sites = p.get("sites") if isinstance(p.get("sites"), list) else []
        try:
            view = await _panel().save_login(str(p.get("tab") or ""), [str(s)[:253] for s in sites[:50]],
                                             str(p.get("login_id") or ""), str(p.get("name") or "")[:80])
        except browser_panel.PanelError as e:
            return _bad(str(e), 409, e.code)
        except login_vault.VaultError as e:
            return _bad(str(e))
        return {"ok": True, "login": view}

    @router.get("/browser/downloads")
    async def downloads_list(request: Request, brain: str = Query("brain")):
        if not _DEPS.has_session(request):
            return _denied()
        root = str(_DEPS.brain_root(brain))
        info = await asyncio.to_thread(browser_downloads.listing, root, _DEPS.kept_files(root))
        folder = browser_downloads.downloads_dir(root)
        return {"ok": True, **info, "auto_clean_days": _settings_days(),
                "folder": Path(folder).relative_to(root).as_posix()}

    @router.post("/browser/downloads/delete")
    async def downloads_delete(request: Request, payload: dict = Body(None)):
        if not _DEPS.has_session(request):
            return _denied()
        p = payload or {}
        paths = p.get("paths") if isinstance(p.get("paths"), list) else []
        if not paths or len(paths) > MAX_DELETE:
            return _bad(localefmt.chu(f"Gửi từ 1 tới {MAX_DELETE} file mỗi lần.",
                                      f"Send between 1 and {MAX_DELETE} files at a time."))
        root = str(_DEPS.brain_root(str(p.get("brain") or "brain")))
        res = await asyncio.to_thread(browser_downloads.delete_paths, root, [str(x) for x in paths])
        return {"ok": True, **res}

    @router.post("/browser/downloads/cleanup")
    async def downloads_cleanup(request: Request, payload: dict = Body(None)):
        if not _DEPS.has_session(request):
            return _denied()
        p = payload or {}
        try:
            days = int(p.get("older_than_days", 30))
        except (TypeError, ValueError):
            return _bad(localefmt.chu("Số ngày không hợp lệ.", "Invalid number of days."))
        if days < 0 or days > 3650:
            return _bad(localefmt.chu("Số ngày không hợp lệ.", "Invalid number of days."))
        root = str(_DEPS.brain_root(str(p.get("brain") or "brain")))
        # The list is worked out here every time; a list sent by the client is never trusted (spec 5.11). The
        # paths the owner saw only narrow it, so nothing that arrived after the preview goes with them.
        only = p.get("only")
        only = [str(x) for x in only[:5000]] if isinstance(only, list) else None
        res = await asyncio.to_thread(browser_downloads.cleanup, root, days, _DEPS.kept_files(root),
                                      p.get("dry_run") is not False, None, only)
        return {"ok": True, **res}

    @router.post("/browser/downloads/auto-clean")
    async def downloads_auto_clean(request: Request, payload: dict = Body(None)):
        if not _DEPS.has_session(request):
            return _denied()
        try:
            days = int((payload or {}).get("days", 0))
        except (TypeError, ValueError):
            days = -1
        if days not in AUTO_CLEAN_CHOICES:
            return _bad(localefmt.chu("Chỉ nhận 0 (tắt) hoặc 30 ngày.", "Only 0 (off) or 30 days."))
        await asyncio.to_thread(cfgmod.update_settings, {"browser": {"auto_clean_days": days}})
        return {"ok": True, "auto_clean_days": days}

    # ---------------- bookmarks ----------------
    async def bookmarks_do(request: Request, work: Callable):
        if not _DEPS.has_session(request):
            return _denied()
        try:
            extra = await asyncio.to_thread(work)
        except browser_bookmarks.BookmarkError as e:
            return _bad(str(e))
        return {"ok": True, **(extra or {}), "bookmarks": await asyncio.to_thread(_BOOKMARKS.items)}

    @router.get("/browser/bookmarks")
    async def bookmarks_list(request: Request):
        return await bookmarks_do(request, lambda: None)

    @router.post("/browser/bookmarks")
    async def bookmarks_add(request: Request, payload: dict = Body(None)):
        p = payload or {}
        return await bookmarks_do(request, lambda: {"item": _BOOKMARKS.add(p.get("url"), p.get("title"),
                                                                           p.get("folder"))})

    @router.post("/browser/bookmarks/update")
    async def bookmarks_update(request: Request, payload: dict = Body(None)):
        p = payload or {}
        return await bookmarks_do(request, lambda: {"item": _BOOKMARKS.update(
            p.get("id"), {k: p[k] for k in ("title", "url", "folder") if k in p})})

    @router.post("/browser/bookmarks/delete")
    async def bookmarks_delete(request: Request, payload: dict = Body(None)):
        ids = (payload or {}).get("ids")
        return await bookmarks_do(request, lambda: {"deleted": _BOOKMARKS.delete(ids if isinstance(ids, list) else [])})

    @router.post("/browser/bookmarks/move")
    async def bookmarks_move(request: Request, payload: dict = Body(None)):
        p = payload or {}
        return await bookmarks_do(request, lambda: _BOOKMARKS.move(p.get("id"), p.get("before")))

    @router.post("/browser/bookmarks/import")
    async def bookmarks_import(request: Request, file: UploadFile = File(...)):
        if not _DEPS.has_session(request):
            return _denied()
        raw = await file.read(browser_bookmarks.MAX_IMPORT + 1)
        return await bookmarks_do(request, lambda: _BOOKMARKS.import_html(raw))

    # ---------------- extensions ----------------
    async def extensions_do(request: Request, work: Callable, status: int = 400):
        """Run one change to the extensions, then answer with the whole list as it is now."""
        if not _DEPS.has_session(request):
            return _denied()
        try:
            async with _CHANGING:
                extra = await work()
        except browser_extensions.ExtensionError as e:
            return _bad(str(e), status, e.code)
        except (browser_panel.PanelError, browser_panel.CdpError) as e:
            return _bad(str(e), 409, getattr(e, "code", "") or "cdp")
        return {"ok": True, **(extra or {}), **(await asyncio.to_thread(_panel().extension_state))}

    async def commit(token: str) -> dict:
        """Install a pending extension and load it. One Chromium refuses to load is taken off again."""
        panel = _panel()
        view = await asyncio.to_thread(panel.extensions.commit, token)
        await panel.apply_extensions(reload=view["id"])
        why = await asyncio.to_thread(lambda: next((x["error"] for x in panel.extension_state()["extensions"]
                                                    if x["id"] == view["id"]), ""))
        if why and view["fresh"]:
            await asyncio.to_thread(panel.extensions.remove, view["id"])
            await panel.apply_extensions()
            raise browser_extensions.ExtensionError("not_loaded", localefmt.chu(
                f"Chromium không nạp được tiện ích này: {why}", f"Chromium could not load this extension: {why}"))
        return {"installed": view["id"]}

    @router.get("/browser/extensions")
    async def extensions_list(request: Request):
        if not _DEPS.has_session(request):
            return _denied()
        return {"ok": True, **(await asyncio.to_thread(_panel().extension_state))}

    @router.post("/browser/extensions/prepare")
    async def extensions_prepare(request: Request, payload: dict = Body(None)):
        """Fetch an extension from the Chrome Web Store and say what it can do. Nothing is installed yet."""
        ref = str((payload or {}).get("ref") or "")

        async def work():
            panel = _panel()
            return {"pending": await asyncio.to_thread(panel.extensions.prepare_ref, ref, panel.chromium_version())}
        return await extensions_do(request, work)

    @router.post("/browser/extensions/prepare-file")
    async def extensions_prepare_file(request: Request, file: UploadFile = File(...)):
        if not _DEPS.has_session(request):
            return _denied()
        raw = await file.read(browser_extensions.MAX_PACKAGE + 1)

        async def work():
            return {"pending": await asyncio.to_thread(_panel().extensions.prepare_file, raw)}
        return await extensions_do(request, work)

    @router.post("/browser/extensions/install")
    async def extensions_install(request: Request, payload: dict = Body(None)):
        token = str((payload or {}).get("token") or "")
        return await extensions_do(request, lambda: commit(token))

    @router.post("/browser/extensions/update")
    async def extensions_update(request: Request, payload: dict = Body(None)):
        """Take the store's version of an installed extension. One that asks for more than before comes back as
        pending, so the owner agrees first."""
        ext_id = str((payload or {}).get("id") or "")

        async def work():
            panel = _panel()
            row = await asyncio.to_thread(panel.extensions.get, ext_id)
            if row["source"] != "store":
                raise browser_extensions.ExtensionError("not_store", localefmt.chu(
                    "Tiện ích này cài từ file: tải file mới rồi cài đè lên.",
                    "This extension came from a file: download the new file and install it over this one."))
            new = await asyncio.to_thread(panel.extensions.prepare_ref, ext_id, panel.chromium_version())
            if new["version"] == row["version"]:
                await asyncio.to_thread(panel.extensions.discard, new["token"])
                return {"current": True}
            if new["asks_more"]:
                return {"pending": new}
            return await commit(new["token"])
        return await extensions_do(request, work)

    @router.post("/browser/extensions/enable")
    async def extensions_enable(request: Request, payload: dict = Body(None)):
        p = payload or {}

        async def work():
            await asyncio.to_thread(_panel().extensions.set_enabled, str(p.get("id") or ""), p.get("on") is True)
            await _panel().apply_extensions()
        return await extensions_do(request, work)

    @router.post("/browser/extensions/remove")
    async def extensions_remove(request: Request, payload: dict = Body(None)):
        ext_id = str((payload or {}).get("id") or "")

        async def work():
            await asyncio.to_thread(_panel().extensions.remove, ext_id)
            await _panel().apply_extensions()
        return await extensions_do(request, work)

    @router.post("/browser/extensions/options")
    async def extensions_options(request: Request, payload: dict = Body(None)):
        ext_id = str((payload or {}).get("id") or "")
        return await extensions_do(request, lambda: _panel().open_extension_options(ext_id))

    return router


async def _shutdown() -> None:
    panel = _panel()
    if panel is not None and panel.running:
        await panel.stop("server")


def register(app, deps: BrowserDeps) -> browser_panel.BrowserPanel:
    global _DEPS, _BOOKMARKS
    _DEPS = deps
    _BOOKMARKS = browser_bookmarks.BookmarkStore(lambda: Path(deps.state_dir()) / "browser-panel")
    panel = browser_panel.BrowserPanel(browser_panel.PanelDeps(state_dir=deps.state_dir, javis_port=deps.javis_port))
    browser_panel.PANEL = panel
    panel.cleanup_leftovers()
    app.include_router(_make_router())
    # Server stop: save linked sign-ins back to the vault, then close the browser and its whole process tree.
    app.on_event("shutdown")(_shutdown)
    return panel
