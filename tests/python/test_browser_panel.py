"""Browser page (spec docs/dev/2026-12-trinh-duyet-tren-javis-spec.txt; server/browser_panel.py,
server/browser_downloads.py, server/routes/browser.py, the browser half of server/login_vault.py).

A real Chromium runs on the Javis machine and its picture streams to the dashboard. These tests keep, without a
browser: what the address bar may open, the page size per mode, the addresses a page can never reach, the frame
flow (one frame out at a time, every frame Chromium sent acked so the stream never stops), the cookie hand-over
with the Cookies vault, downloads that only ever delete under attachments/browser/, and the rule that every
endpoint needs a real dashboard sign-in. test_browser_panel_smoke.py runs a real Chromium when one is installed.
"""
from _paths import ROOT, SERVER  # noqa: E402,F401  - puts server/ on sys.path
import asyncio
import base64
import json
import os
import struct
import time
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import browser_downloads as bd
import browser_panel as bp
import localefmt
import login_vault as lv
from routes import browser as rb

GOOGLE = bp.DEFAULT_SEARCH


# ---------------------------------------------------------------- address bar


def test_address_bar_opens_sites_and_searches_the_rest():
    assert bp.normalize_address("shopee.vn", GOOGLE) == "https://shopee.vn"
    assert bp.normalize_address("banhang.shopee.vn/portal?x=1", GOOGLE) == "https://banhang.shopee.vn/portal?x=1"
    assert bp.normalize_address("localhost:3000", GOOGLE) == "http://localhost:3000"
    assert bp.normalize_address("192.168.1.5:8080/a", GOOGLE) == "http://192.168.1.5:8080/a"
    assert bp.normalize_address("https://a.vn/x", GOOGLE) == "https://a.vn/x"
    assert bp.normalize_address("about:blank", GOOGLE) == "about:blank"
    q = bp.normalize_address("giá vàng hôm nay", GOOGLE)
    assert q.startswith("https://www.google.com/search?q=") and "gi%C3%A1+v%C3%A0ng" in q
    assert bp.normalize_address("", GOOGLE) == ""


def test_address_bar_refuses_schemes_that_reach_the_server_or_run_script():
    for bad in ("file:///etc/passwd", "javascript:alert(1)", "chrome://settings", "data:text/html,<b>x</b>",
                "view-source:https://a.vn", "ftp://a.vn/x", "http://", "x" * (bp.MAX_URL + 1)):
        assert bp.normalize_address(bad, GOOGLE) == "", bad


def test_search_engine_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("JAVIS_BROWSER_SEARCH", "https://duckduckgo.com/?q=%s")
    assert bp.search_template() == "https://duckduckgo.com/?q=%s"
    monkeypatch.setenv("JAVIS_BROWSER_SEARCH", "file:///x?%s")           # not http(s): the default stays
    assert bp.search_template() == GOOGLE
    monkeypatch.setenv("JAVIS_BROWSER_SEARCH", "https://no-placeholder.example/")
    assert bp.search_template() == GOOGLE


def test_limits_from_the_environment(monkeypatch):
    assert bp.max_tabs() == 6 and bp.idle_minutes() == 10
    monkeypatch.setenv("JAVIS_BROWSER_MAX_TABS", "99")
    monkeypatch.setenv("JAVIS_BROWSER_IDLE_MIN", "abc")
    assert 1 <= bp.max_tabs() < 99 and bp.idle_minutes() == 10
    monkeypatch.setenv("JAVIS_BROWSER", "0")
    assert not bp.enabled()


# ---------------------------------------------------------------- page size per mode


def test_viewport_desktop_phone_and_mobile_modes():
    assert bp.viewport_for(1200, 700, 2, "desktop", False) == {"width": 1200, "height": 700,
                                                               "deviceScaleFactor": 1, "mobile": False}
    # A phone in desktop mode gets a real desktop layout, scaled down by the dashboard.
    v = bp.viewport_for(390, 700, 3, "desktop", True)
    assert v["width"] == bp.PHONE_DESKTOP_WIDTH and not v["mobile"] and v["deviceScaleFactor"] == 1
    assert abs(v["height"] - bp.PHONE_DESKTOP_WIDTH * 700 / 390) < 2
    # Phone mode: a mobile page at most 2x, and phone-wide on a computer.
    assert bp.viewport_for(390, 700, 3, "mobile", True) == {"width": 390, "height": 700,
                                                            "deviceScaleFactor": 2.0, "mobile": True}
    assert bp.viewport_for(1200, 700, 1, "mobile", False)["width"] == 412
    # Garbage from the dashboard is clamped, never passed on.
    g = bp.viewport_for("x", None, -5, "desktop", False)
    assert g["width"] == 1280 and g["height"] == 800
    assert bp.viewport_for(99999, 1, 1, "desktop", False)["width"] == 3840


# ---------------------------------------------------------------- blocked addresses


def test_pages_cannot_reach_javis_or_cloud_metadata():
    pats = [p["urlPattern"] for p in bp.block_patterns(8765)]
    assert "*://127.*:8765/*" in pats and "*://localhost:8765/*" in pats and "*://*:8765/*" in pats
    assert "*://169.254.169.254/*" in pats and "*://metadata.google.internal/*" in pats
    assert all(p["requestStage"] == "Request" for p in bp.block_patterns(8765))
    # Other local ports stay open (the owner's own dev server), and port 80/443 is never blocked on every host.
    assert not any(":3000" in p for p in pats)
    assert "*://*:443/*" not in [p["urlPattern"] for p in bp.block_patterns(443)]


# ---------------------------------------------------------------- frames


def _parse(packet: bytes):
    n = struct.unpack(">I", packet[:4])[0]
    return json.loads(packet[4:4 + n]), packet[4 + n:]


def test_frame_packet_round_trips():
    h, jpeg = _parse(bp.frame_packet({"seq": 3, "tab": "t1", "w": 800}, b"\xff\xd8JPEG"))
    assert h == {"seq": 3, "tab": "t1", "w": 800} and jpeg == b"\xff\xd8JPEG"


class FakeConn:
    def __init__(self):
        self.calls = []

    async def call_quiet(self, method, params=None, session="", timeout=None):
        self.calls.append((method, (params or {}).get("sessionId"), session))
        return {}

    async def call(self, method, params=None, session="", timeout=None):
        return await self.call_quiet(method, params, session)

    def acks(self):
        return [sid for m, sid, _ in self.calls if m == "Page.screencastFrameAck"]


def _panel_with_fake(tmp_path):
    panel = bp.BrowserPanel(bp.PanelDeps(state_dir=lambda: tmp_path, javis_port=lambda: 8765))
    conn = FakeConn()
    panel._run = bp._Run(proc=None, conn=conn, context="ctx", profile=tmp_path, download_dir=tmp_path,
                         kind="test", agents={})
    tab = bp.Tab(id="t1", session="S1", casting=True)
    panel._tabs = {"t1": tab}
    panel._active = "t1"
    viewer = bp.Viewer()
    panel._viewer = viewer
    return panel, conn, tab, viewer


def _frame(sid):
    return {"sessionId": sid, "data": base64.b64encode(b"jpg%d" % sid).decode(),
            "metadata": {"deviceWidth": 800, "deviceHeight": 600, "offsetTop": 0, "pageScaleFactor": 1}}


def _drain(viewer):
    out = []
    while not viewer.outbox.empty():
        out.append(viewer.outbox.get_nowait())
    return out


async def _settled(panel):
    """Let the acks to Chromium, which run on their own, finish."""
    while panel._tasks:
        await asyncio.gather(*list(panel._tasks))


def test_the_newest_frame_waits_for_the_link_and_every_frame_is_acked(tmp_path):
    async def run():
        panel, conn, tab, viewer = _panel_with_fake(tmp_path)
        panel._on_frame(tab, _frame(1))                                 # goes straight out, with a ping before it
        ping, sent = _drain(viewer)
        assert ping["type"] == "ping" and _parse(sent)[0]["seq"] == 1 and _parse(sent)[1] == b"jpg1"
        panel._on_frame(tab, _frame(2))                                 # the link is not measured yet: held
        panel._on_frame(tab, _frame(3))                                 # replaces 2, which Chromium must hear about
        await _settled(panel)
        assert conn.acks() == [1, 2] and not _drain(viewer)
        await panel.handle(viewer, {"type": "ack", "seq": 99})          # a stale or forged ack does nothing
        assert viewer.pacer.in_flight == 1 and not _drain(viewer)
        viewer.pacer._last_sent = 0                                     # (no wait for the next frame's turn)
        await panel.handle(viewer, {"type": "ack", "seq": 1})           # drawn: the newest one goes out
        await _settled(panel)
        sent = _drain(viewer)
        assert len(sent) == 1 and _parse(sent[0])[1] == b"jpg3" and _parse(sent[0])[0]["seq"] == 2
        assert conn.acks() == [1, 2, 3] and panel._cast.held is None and panel._cast.owed is None
        panel._cast.cancel()
    asyncio.run(run())


def test_once_the_link_is_known_frames_do_not_wait_for_each_other(tmp_path):
    async def run():
        panel, _, tab, viewer = _panel_with_fake(tmp_path)
        panel._on_frame(tab, _frame(1))
        await panel.handle(viewer, {"type": "pong", "id": _drain(viewer)[0]["id"]})
        for i in (2, 3):
            viewer.pacer._last_sent = 0
            panel._on_frame(tab, _frame(i))
        assert [_parse(x)[1] for x in _drain(viewer)] == [b"jpg2", b"jpg3"] and viewer.pacer.in_flight == 3
        panel._cast.cancel()
        await _settled(panel)
    asyncio.run(run())


def test_held_frame_of_a_tab_no_longer_shown_is_acked_not_sent(tmp_path):
    async def run():
        panel, conn, tab, viewer = _panel_with_fake(tmp_path)
        panel._on_frame(tab, _frame(1))
        panel._on_frame(tab, _frame(2))
        _drain(viewer)
        panel._active = "t2"                                            # the owner switched tabs meanwhile
        await panel.handle(viewer, {"type": "ack", "seq": 1})
        await _settled(panel)
        assert conn.acks() == [1, 2] and not _drain(viewer)
        panel._cast.cancel()
    asyncio.run(run())


def test_frames_nobody_wants_are_acked_and_the_stream_stops(tmp_path):
    async def run():
        panel, conn, tab, viewer = _panel_with_fake(tmp_path)
        viewer.paused = True                                            # dashboard hidden
        await panel._on_frame(tab, _frame(7))
        assert conn.acks() == [7] and not _drain(viewer)
        panel._viewer = None
        viewer.paused = False
        await panel._on_frame(tab, _frame(8))
        assert conn.acks() == [7, 8] and ("Page.stopScreencast", None, "S1") in conn.calls and not tab.casting
    asyncio.run(run())


def test_a_tab_left_while_its_picture_restarts_does_not_stop_the_next_tabs(tmp_path):
    """A lighter picture restarts the stream on its own, next to the owner's packets. Finishing after a switch it used
    to start the old tab again, and stopping that one threw away the ack the new tab's stream was waiting for."""
    async def run():
        panel, conn, a, viewer = _panel_with_fake(tmp_path)
        b = bp.Tab(id="t2", session="S2")
        panel._tabs["t2"] = b
        panel._run.agents = {"desktop": ("ua", {})}
        gate, real = asyncio.Event(), conn.call_quiet

        async def slow(method, params=None, session="", timeout=None):
            if method == "Page.stopScreencast" and session == "S1" and not gate.is_set():
                await gate.wait()
            return await real(method, params, session)
        conn.call_quiet = slow
        panel._set_level(a, bp.browser_stream.LEVELS[-1])
        await asyncio.sleep(0)
        switch = asyncio.create_task(panel._activate("t2"))
        await asyncio.sleep(0)
        gate.set()
        await switch
        await _settled(panel)
        assert b.casting and not a.casting
        assert ("Page.startScreencast", None, "S1") not in conn.calls
        panel._on_frame(b, _frame(1))
        panel._on_frame(b, _frame(2))                                   # held: the link is not measured yet
        await panel._on_frame(a, _frame(9))                             # one last frame of the old tab
        a.casting = True
        await panel._on_frame(a, _frame(10))
        assert panel._cast.held and panel._cast.owed == ("S2", 2) and not a.casting
        panel._cast.cancel()
        await _settled(panel)
    asyncio.run(run())


def test_a_tab_that_closes_while_it_is_being_shown_leaves_the_owner_where_they_were(tmp_path):
    async def run():
        panel, conn, a, viewer = _panel_with_fake(tmp_path)
        panel._run.agents = {"desktop": ("ua", {})}
        panel._tabs["t2"] = bp.Tab(id="t2", session="S2")               # the tab a download link opened
        real = conn.call_quiet

        async def closing(method, params=None, session="", timeout=None):
            if method == "Page.stopScreencast":
                panel._drop_tab("t2")
            return await real(method, params, session)
        conn.call_quiet = closing
        await panel._activate("t2")
        assert panel._active == "t1" and a.casting
        assert {m["tab"] for m in _drain(viewer) if m["type"] == "nav"} == {"t1"}
    asyncio.run(run())


def test_a_download_whose_tab_closed_is_followed_on_disk(tmp_path, monkeypatch):
    """With extensions on, only the tab reports on its download, and a link that opens a new tab closes it at once."""
    real_sleep = asyncio.sleep
    monkeypatch.setattr(bp.asyncio, "sleep", lambda s: real_sleep(0.01))

    async def run():
        panel, conn, tab, viewer = _panel_with_fake(tmp_path)
        viewer.brain_root = str(tmp_path / "brain")
        panel._run.ext = type("Ext", (), {"popup": None})()

        def begin(guid, name):
            panel._on_event("Page.downloadWillBegin", {"guid": guid, "suggestedFilename": name}, "S9")
            panel._on_event("Target.detachedFromTarget", {"sessionId": "S9"}, "")
        part, whole = tmp_path / "g1.crdownload", tmp_path / "g1"
        part.write_bytes(b"x" * 10)
        begin("g1", "bao-cao.pdf")
        await real_sleep(0.1)
        assert not _drain(viewer), "not done yet"
        part.write_bytes(b"x" * 20)
        part.rename(whole)
        await _settled(panel)
        done = _drain(viewer)
        assert [(m["name"], m["size"], m["state"]) for m in done] == [("bao-cao.pdf", 20, "done")]
        assert (tmp_path / "brain" / done[0]["path"]).read_bytes() == b"x" * 20
        begin("g2", "never.pdf")                                        # no file ever came
        await _settled(panel)
        assert [m["state"] for m in _drain(viewer)] == ["cancelled"] and not panel._downloads
        monkeypatch.setattr(bp, "max_download_bytes", lambda: 5)
        (tmp_path / "g3").write_bytes(b"x" * 20)
        begin("g3", "big.pdf")
        await _settled(panel)
        assert [m["state"] for m in _drain(viewer)] == ["too_big"] and not (tmp_path / "g3").exists()
    asyncio.run(run())


def test_a_command_to_a_page_that_closes_does_not_wait_for_its_time_limit():
    class Pipe:
        async def send(self, text):
            sent.append(json.loads(text))
    sent: list = []

    async def run():
        pipe = Pipe()
        conn = bp.cdp_client.CdpConnection(pipe)
        lost, kept = [asyncio.ensure_future(conn.call("Network.getAllCookies", session=s)) for s in ("S1", "S2")]
        await asyncio.sleep(0)
        pipe.on_message(json.dumps({"method": "Target.detachedFromTarget", "params": {"sessionId": "S1"}}).encode())
        with pytest.raises(bp.CdpError):
            await asyncio.wait_for(lost, 1)
        pipe.on_message(json.dumps({"id": sent[1]["id"], "result": {"cookies": []}}).encode())
        assert await kept == {"cookies": []} and not conn._wait
    asyncio.run(run())


def test_a_viewer_that_stops_reading_is_dropped():
    v = bp.Viewer()
    for i in range(400):
        v.send({"i": i})
    assert v.gone and v.outbox.qsize() <= 302


# ---------------------------------------------------------------- user agent


def test_user_agent_does_not_say_headless():
    ua = bp.user_agents("HeadlessChrome/131.0.6778.33", "linux")
    assert ua["desktop"][0] == ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
                                "Chrome/131.0.0.0 Safari/537.36")
    assert "(Windows NT 10.0; Win64; x64)" in bp.user_agents("Chrome/131.0.6778.33", "windows")["desktop"][0]
    assert "(Macintosh; Intel Mac OS X 10_15_7)" in bp.user_agents("Chrome/131.0.6778.33", "darwin")["desktop"][0]
    assert "Android" in ua["mobile"][0] and ua["mobile"][1]["mobile"] is True
    assert bp.accept_language("vi") == "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7"
    assert bp.accept_language("en") == "en-US,en;q=0.9"


def test_the_version_is_read_from_the_folder_on_windows(tmp_path, monkeypatch):
    monkeypatch.setattr(bp, "_windows", lambda: True)
    exe = tmp_path / "chrome.exe"
    assert bp._version_of(str(exe)) == ""
    for name in ("9.0.1.2.manifest", "161.0.8219.4", "chrome.dll"):
        (tmp_path / name).write_text("")
    assert bp._version_of(str(exe)) == "161.0.8219.4"


# ---------------------------------------------------------------- cookies <-> vault


def test_site_of_groups_hosts_into_one_sign_in():
    assert lv.site_of("banhang.shopee.vn") == "shopee.vn"
    assert lv.site_of(".shopee.vn") == "shopee.vn"
    assert lv.site_of("shop.abc.com.vn") == "abc.com.vn"
    assert lv.site_of("www.bbc.co.uk") == "bbc.co.uk"
    assert lv.site_of("a.b.example.com") == "example.com"
    assert lv.site_of("127.0.0.1") == "127.0.0.1" and lv.site_of("localhost") == "localhost"


def test_cookies_from_the_browser_skip_expired_and_partitioned():
    now = time.time()
    raw = [
        {"name": "sid", "value": "v1", "domain": ".shopee.vn", "path": "/", "expires": now + 3600, "httpOnly": True,
         "secure": True, "session": False, "sameSite": "None", "size": 5, "priority": "Medium"},
        {"name": "old", "value": "x", "domain": "shopee.vn", "path": "/", "expires": now - 10, "session": False},
        {"name": "embed", "value": "y", "domain": "ads.example", "path": "/", "expires": -1, "session": True,
         "partitionKey": {"topLevelSite": "https://shopee.vn"}},
        {"name": "tmp", "value": "z", "domain": "banhang.shopee.vn", "path": "/a", "expires": -1, "session": True},
    ]
    ck = lv.from_browser(raw, now)
    assert sorted(c["name"] for c in ck) == ["sid", "tmp"]
    assert all("size" not in c and "priority" not in c for c in ck)
    assert lv.sites_of(ck) == ["shopee.vn"]


def test_cookies_to_the_browser_keep_host_only_cookies_host_only():
    out = lv.to_browser([
        {"name": "a", "value": "1", "domain": ".shopee.vn", "path": "/", "expires": time.time() + 99,
         "secure": True, "httpOnly": True, "sameSite": "None"},
        {"name": "b", "value": "2", "domain": "banhang.shopee.vn", "path": "/x", "expires": -1, "sameSite": "None"},
    ])
    a, b = out
    assert a["domain"] == ".shopee.vn" and "url" not in a and a["expires"] > 0
    assert b["url"] == "https://banhang.shopee.vn/x" and "domain" not in b and "expires" not in b
    assert b["sameSite"] == "Lax"                                 # None without Secure would be refused


def _vault(tmp_path):
    return lv.LoginVault(lv.LoginVaultDeps(state_dir=lambda: tmp_path, has_session=lambda r: True))


def test_saving_from_the_browser_creates_and_updates_a_sign_in(tmp_path):
    v = _vault(tmp_path)
    ck = lv.from_browser([{"name": "sid", "value": "SECRET", "domain": ".shopee.vn", "path": "/",
                           "expires": time.time() + 3600, "session": False, "secure": True}])
    lg = v.create_from_cookies("", ck, "https://banhang.shopee.vn/")
    assert lg["name"] == "shopee.vn" and lg["count"] == 1 and "SECRET" not in json.dumps(lg)
    assert "SECRET" not in v.store.get(lg["id"])["cookies_enc"]
    ck2 = ck + lv.from_browser([{"name": "two", "value": "2", "domain": "shopee.vn", "path": "/", "session": True}])
    lg2 = v.replace_from_cookies(lg["id"], ck2)
    assert lg2["count"] == 2 and lg2["id"] == lg["id"]
    with pytest.raises(lv.VaultError):
        v.create_from_cookies("x", [])                            # nothing signed in yet
    with pytest.raises(lv.VaultError):
        v.replace_from_cookies("nope", ck)
    v.store.close()


def test_preload_picks_one_sign_in_per_site_even_when_the_ai_switch_is_off(tmp_path):
    v = _vault(tmp_path)
    ck = lv.from_browser([{"name": "sid", "value": "1", "domain": ".shopee.vn", "path": "/", "session": True}])
    a = v.create_from_cookies("A", ck)
    b = v.create_from_cookies("B", ck)
    v.store.update(a["id"], status="ok", allow_ai=0)
    v.store.update(b["id"], status="expired")
    picked = v.pick_per_site()
    assert list(picked) == ["shopee.vn"] and picked["shopee.vn"][0]["id"] == a["id"]
    v.store.close()


class JarConn(FakeConn):
    """A fake browser with a cookie jar: Storage.setCookies fills it, Storage.getCookies reads it."""
    def __init__(self):
        super().__init__()
        self.jar = []

    async def call_quiet(self, method, params=None, session=""):
        if method == "Storage.setCookies":
            for p in params["cookies"]:
                dom = p.get("domain") or p["url"].split("/")[2]
                self.jar = [c for c in self.jar if (c["name"], c["domain"]) != (p["name"], dom)]
                self.jar.append({"name": p["name"], "value": p["value"], "domain": dom, "path": p.get("path", "/"),
                                 "session": True, "secure": p.get("secure", False)})
            return {}
        if method == "Storage.getCookies":
            return {"cookies": [dict(c) for c in self.jar]}
        return await super().call_quiet(method, params, session)


def _ck(name, value, domain):
    return {"name": name, "value": value, "domain": domain, "path": "/", "session": True, "secure": True}


def _stored(v, lid):
    return {(c["name"], c["domain"]): c["value"] for c in lv._decrypt(v.store.get(lid)["cookies_enc"])}


def test_each_site_gets_only_its_own_sign_in_and_saving_back_keeps_the_other_sites(tmp_path):
    """Shop 1 holds shopee.vn; Shop 2 holds shopee.vn and zalo.me. Shopee is picked from Shop 1, so Shop 2's Shopee
    cookie must not reach the browser, and saving back must neither give Shop 1 Shop 2's session nor strip Shop 2
    of the site it was not linked for."""
    v = _vault(tmp_path)
    one = v.create_from_cookies("Shop 1", lv.from_browser([_ck("SPC_EC", "SHOP1", ".shopee.vn")]))
    two = v.create_from_cookies("Shop 2", lv.from_browser([_ck("SPC_EC", "SHOP2", ".shopee.vn"),
                                                           _ck("zpw", "Z2", ".zalo.me")]))
    v.store.update(one["id"], status="ok")
    panel = bp.BrowserPanel(bp.PanelDeps(state_dir=lambda: tmp_path, javis_port=lambda: 8765, vault=lambda: v))
    conn = JarConn()
    panel._run = bp._Run(proc=None, conn=conn, context="ctx", profile=tmp_path, download_dir=tmp_path,
                         kind="test", agents={})
    asyncio.run(panel._preload_logins())
    jar = {(c["name"], c["domain"]): c["value"] for c in conn.jar}
    assert jar == {("SPC_EC", ".shopee.vn"): "SHOP1", ("zpw", ".zalo.me"): "Z2"}
    assert panel._site_login["shopee.vn"]["id"] == one["id"] and panel._site_login["zalo.me"]["id"] == two["id"]

    panel._site_state = {"shopee.vn": "in", "zalo.me": "in"}           # both browsed signed in
    for c in conn.jar:
        c["value"] += "-renewed"
    assert asyncio.run(panel._save_back()) == 2
    assert _stored(v, one["id"]) == {("SPC_EC", ".shopee.vn"): "SHOP1-renewed"}
    assert _stored(v, two["id"]) == {("SPC_EC", ".shopee.vn"): "SHOP2", ("zpw", ".zalo.me"): "Z2-renewed"}

    # "Update Shop 2" from a zalo.me page replaces its zalo.me cookies and keeps its Shopee ones.
    v.replace_from_cookies(two["id"], lv.from_browser([_ck("zpw", "Z3", ".zalo.me")]), {"zalo.me"})
    assert _stored(v, two["id"]) == {("SPC_EC", ".shopee.vn"): "SHOP2", ("zpw", ".zalo.me"): "Z3"}
    assert v.store.get(two["id"])["count"] == 2
    # With no cookie of the chosen site in the browser, Update refuses: it never empties that site.
    with pytest.raises(lv.VaultError):
        v.replace_from_cookies(two["id"], [], {"shopee.vn"})
    assert _stored(v, two["id"]) == {("SPC_EC", ".shopee.vn"): "SHOP2", ("zpw", ".zalo.me"): "Z3"}
    v.store.close()


def test_a_restart_that_lost_the_cookies_starts_from_the_vault_again(tmp_path, monkeypatch):
    """An extension closed every tab, and the sign-ins went with them. The sites must not count as signed in: saving
    back would put the signed-out session over the one the AI uses."""
    v = _vault(tmp_path)
    shop = v.create_from_cookies("Shop", lv.from_browser([_ck("sid", "GOOD", ".shopee.vn")]))
    panel = bp.BrowserPanel(bp.PanelDeps(state_dir=lambda: tmp_path, javis_port=lambda: 8765, vault=lambda: v))
    conns = []

    async def launch(*a, **k):
        conns.append(JarConn())
        return bp._Run(proc=type("P", (), {"pid": 1})(), conn=conns[-1], context="ctx", profile=tmp_path,
                       download_dir=tmp_path, kind="test", agents={})

    async def nothing(*a, **k):
        return None

    async def end(run):
        panel._run = None
        panel._site_login, panel._site_state, panel._relogin = {}, {}, {}

    async def gone():
        raise bp.CdpError("the page is gone")
    for name, fake in (("_launch_with_extensions", nothing), ("_launch", launch), ("_watch", nothing),
                       ("_restore_tabs", nothing), ("_end", end)):
        monkeypatch.setattr(panel, name, fake)
    monkeypatch.setattr(bp, "find_executable", lambda full=False: ("/x", "test"))
    monkeypatch.setattr(bp, "mem_available_mb", lambda: None)

    async def run():
        await panel.ensure_started()
        panel._site_state = {"shopee.vn": "in"}
        await panel._restart()                                          # the cookies are there: carried over
        assert panel._site_state == {"shopee.vn": "in"} and len(conns[1].jar) == 1
        real, panel._context_cookies = panel._context_cookies, gone
        await panel._restart()
        panel._context_cookies = real
        assert [c["value"] for c in conns[2].jar] == ["GOOD"], "signed in again from the vault"
        assert panel._site_state == {} and panel._site_login["shopee.vn"]["id"] == shop["id"]
        conns[2].jar = [{**conns[2].jar[0], "value": "ANONYMOUS"}]
        assert await panel._save_back() == 0
        panel._idle_task.cancel()
    asyncio.run(run())
    assert _stored(v, shop["id"]) == {("sid", ".shopee.vn"): "GOOD"}
    v.store.close()


def test_a_merge_over_the_cookie_limit_never_drops_another_sites_cookies(tmp_path):
    """A sign-in close to the limit: Update refuses with a clear reason, and the save on stop keeps the stored copy,
    rather than cutting cookies of a site the owner did not choose."""
    v = _vault(tmp_path)
    big = [_ck(f"c{i}", "v", ".big.vn") for i in range(lv.MAX_COOKIES - 10)]
    lg = v.create_from_cookies("Big", lv.from_browser(big + [_ck("sid", "OLD", ".shopee.vn")]))
    before = _stored(v, lg["id"])
    fresh = lv.from_browser([_ck(f"s{i}", "NEW", ".shopee.vn") for i in range(20)])
    with pytest.raises(lv.VaultError) as err:
        v.replace_from_cookies(lg["id"], fresh, {"shopee.vn"})
    assert str(lv.MAX_COOKIES) in str(err.value)
    assert v.save_browser_cookies(lg["id"], fresh, {"shopee.vn"}) is False
    assert _stored(v, lg["id"]) == before
    assert v.save_browser_cookies(lg["id"], fresh[:5], {"shopee.vn"}) is True      # under the limit: saved
    after = _stored(v, lg["id"])
    assert len(after) == lv.MAX_COOKIES - 5 and after[("s0", ".shopee.vn")] == "NEW"
    assert ("sid", ".shopee.vn") not in after and after[("c0", ".big.vn")] == "v"
    v.store.close()


class _FakeProc:
    pid = 4242

    def __init__(self, argv, **kw):
        self.argv, self.kw = argv, kw

    def wait(self, timeout=None):
        return 0

    def poll(self):
        return 0


def test_on_windows_the_browser_sits_in_a_job_that_dies_with_javis(tmp_path, monkeypatch):
    """Windows has no DevTools pipe to close when Javis crashes, so the browser goes in a Job object, and every way
    the browser stops (a failed start, a normal stop) closes that job."""
    import winproc
    started, closed = [], []
    monkeypatch.setattr(bp, "_windows", lambda: True)
    monkeypatch.setattr(bp.subprocess, "Popen", lambda argv, **kw: started.append(_FakeProc(argv, **kw)) or started[-1])
    monkeypatch.setattr(winproc, "job_kill_on_close", lambda proc: ("JOB", proc))
    monkeypatch.setattr(winproc, "close_job", lambda job: closed.append(job))
    monkeypatch.setattr(bp.BrowserPanel, "_kill", staticmethod(lambda proc: None))
    panel = bp.BrowserPanel(bp.PanelDeps(state_dir=lambda: tmp_path, javis_port=lambda: 8765))
    proc, profile, downloads, fds, job = panel._spawn("/opt/chrome/chrome")
    assert fds is None and job == ("JOB", proc) and "--remote-debugging-port=0" in proc.argv
    assert proc.kw["creationflags"] & winproc.CREATE_NEW_PROCESS_GROUP
    panel._discard(proc, profile, downloads, job)                     # a start that failed
    assert closed == [job] and not profile.exists() and not downloads.exists()

    class _Conn:
        async def close(self):
            pass
    _, profile, downloads, _, job = panel._spawn("/opt/chrome/chrome")
    run = bp._Run(proc=started[-1], conn=_Conn(), context="ctx", profile=profile, download_dir=downloads,
                  kind="test", agents={}, job=job)
    panel._run = run
    asyncio.run(panel._teardown(run))                                 # a normal stop
    assert closed[-1] == job and panel._run is None and not profile.exists()


def test_on_windows_a_start_that_fails_before_devtools_is_worded_and_cleaned_up(tmp_path, monkeypatch):
    """Windows waits for DevToolsActivePort by the clock (a cold first start took over ten seconds on a CI runner).
    A browser that exits first, or never writes the port, ends as a worded start_failed with its stderr, the job
    closed and its folders gone, never as a bare CdpError, and the cause itself is in the owner's language."""
    import winproc
    closed = []
    monkeypatch.setattr(bp, "_windows", lambda: True)
    monkeypatch.setattr(winproc, "job_kill_on_close", lambda proc: "JOB")
    monkeypatch.setattr(winproc, "close_job", lambda job: closed.append(job))
    monkeypatch.setattr(bp.BrowserPanel, "_kill", staticmethod(lambda proc: None))
    panel = bp.BrowserPanel(bp.PanelDeps(state_dir=lambda: tmp_path, javis_port=lambda: 8765))

    class _Running(_FakeProc):
        def poll(self):
            return None

    cases = ((_FakeProc, 30, "en", "exited while starting"), (_Running, 0.3, "en", "no DevTools port"),
             (_FakeProc, 30, "vi", "tự tắt khi đang bật"), (_Running, 0.3, "vi", "chưa mở cổng DevTools"))
    for proc_cls, wait_s, lang, words in cases:
        made = []

        def popen(argv, _cls=proc_cls, **kw):
            made.append(_cls(argv, **kw))
            Path(kw["stderr"].name).parent.joinpath("stderr.txt").write_text("GPU process isn't usable", "utf-8")
            return made[-1]

        monkeypatch.setattr(bp.subprocess, "Popen", popen)
        monkeypatch.setattr(bp, "DEVTOOLS_WAIT_S", wait_s)
        closed.clear()
        t0 = time.monotonic()
        tok = localefmt.dat_ngon_ngu_yeu_cau(lang)
        try:
            with pytest.raises(bp.PanelError) as err:
                asyncio.run(panel._launch("/opt/chrome/chrome", "test"))
        finally:
            localefmt.bo_ngon_ngu_yeu_cau(tok)
        assert err.value.code == "start_failed" and words in str(err.value), str(err.value)
        assert "GPU process isn't usable" in str(err.value)
        assert closed == ["JOB"] and time.monotonic() - t0 < 5
        left = [p for p in tmp_path.rglob("*") if p.is_dir() and p.name.startswith(("profile-", "downloads-"))]
        assert not left, left


def test_the_job_helpers_do_nothing_off_windows():
    import winproc
    if os.name == "nt":
        pytest.skip("test_winproc_job.py runs the real job on Windows")
    assert winproc.job_kill_on_close(object()) is None
    winproc.close_job(None)
    winproc.close_job(12345)


class SlowNavConn(FakeConn):
    """Page.navigate answers only once `release` is set, like a site that is slow to respond."""
    def __init__(self):
        super().__init__()
        self.release = asyncio.Event()

    async def call(self, method, params=None, session="", timeout=None):
        if method == "Page.navigate":
            await self.release.wait()
            return {"errorText": "net::ERR_NAME_NOT_RESOLVED"}
        return await super().call(method, params, session)


def test_a_slow_page_load_does_not_hold_up_the_next_packets(tmp_path):
    async def run():
        panel, _, tab, viewer = _panel_with_fake(tmp_path)
        conn = SlowNavConn()
        panel._run.conn = conn
        await asyncio.wait_for(panel.handle(viewer, {"type": "navigate", "url": "shopee.vn"}), 1)
        await asyncio.wait_for(panel.handle(viewer, {"type": "stop"}), 1)      # Stop gets through at once
        assert "Page.stopLoading" in [m for m, _, _ in conn.calls]
        conn.release.set()
        await _settled(panel)
        return [m for m in _drain(viewer) if isinstance(m, dict) and m.get("type") == "notice"]
    notices = asyncio.run(run())
    assert len(notices) == 1 and "net::ERR_NAME_NOT_RESOLVED" in notices[0]["message"]
    assert notices[0]["message"] != "net::ERR_NAME_NOT_RESOLVED"                # wrapped in a sentence


# ---------------------------------------------------------------- downloads


def _brain(tmp_path):
    root = tmp_path / "brain"
    day = root / "attachments" / "browser" / "2026-12-01"
    day.mkdir(parents=True)
    old = day / "old.csv"
    old.write_text("a,b\n")
    os.utime(old, (time.time() - 40 * 86400,) * 2)
    (day / "new.pdf").write_bytes(b"%PDF")
    (day / "used.png").write_bytes(b"png")
    (root / "notes").mkdir()
    (root / "notes" / "n.md").write_text("Xem ![[used.png]]\n", encoding="utf-8")
    (root / "attachments" / "keep.txt").write_text("not a download")
    return root


def test_downloads_listing_marks_files_a_note_uses(tmp_path):
    root = _brain(tmp_path)
    info = bd.listing(root)
    by = {f["name"]: f for f in info["files"]}
    assert set(by) == {"old.csv", "new.pdf", "used.png"} and info["scan_complete"]
    assert by["used.png"]["in_use"] and not by["new.pdf"]["in_use"]
    assert by["old.csv"]["path"] == "attachments/browser/2026-12-01/old.csv"
    assert bd.downloads_dir(root) == root / "attachments" / "browser"


def test_cleanup_plans_by_age_keeps_files_in_use_and_only_narrows(tmp_path):
    root = _brain(tmp_path)
    plan = bd.cleanup(root, 30)                                   # dry run by default
    assert [f["name"] for f in plan["files"]] == ["old.csv"] and "deleted" not in plan
    assert (root / "attachments/browser/2026-12-01/old.csv").exists()
    all_plan = bd.cleanup(root, 0)
    assert sorted(f["name"] for f in all_plan["files"]) == ["new.pdf", "old.csv"] and all_plan["kept_in_use"] == 1
    # The real run only takes files the owner saw in the preview: one that arrived later stays.
    res = bd.cleanup(root, 0, dry_run=False, only=["attachments/browser/2026-12-01/old.csv"])
    assert res["deleted"] == 1
    assert not (root / "attachments/browser/2026-12-01/old.csv").exists()
    assert (root / "attachments/browser/2026-12-01/new.pdf").exists()
    assert (root / "attachments/browser/2026-12-01/used.png").exists()


def test_delete_refuses_anything_outside_the_downloads_folder(tmp_path):
    root = _brain(tmp_path)
    outside = tmp_path / "secret.txt"
    outside.write_text("x")
    link = root / "attachments" / "browser" / "2026-12-01" / "link.txt"
    link.symlink_to(outside)
    res = bd.delete_paths(root, ["attachments/keep.txt", "../secret.txt", str(outside),
                                 "attachments/browser/../keep.txt", "attachments/browser/2026-12-01/link.txt",
                                 "notes/n.md", "attachments/browser/2026-12-01/new.pdf"])
    assert res["deleted"] == ["attachments/browser/2026-12-01/new.pdf"]
    assert len(res["refused"]) == 6
    assert outside.exists() and (root / "attachments" / "keep.txt").exists() and (root / "notes/n.md").exists()


def test_an_emptied_date_folder_goes_but_the_downloads_folder_stays(tmp_path):
    root = tmp_path / "b"
    day = root / "attachments" / "browser" / "2026-11-30"
    day.mkdir(parents=True)
    (day / "x.bin").write_bytes(b"1")
    bd.delete_paths(root, ["attachments/browser/2026-11-30/x.bin"])
    assert not day.exists() and (root / "attachments" / "browser").is_dir()


def test_download_names_are_safe_and_never_overwrite(tmp_path):
    assert bd.safe_name("../../etc/passwd") == "passwd"
    assert bd.safe_name('a<b>:c"d|e?.txt') == "a_b__c_d_e_.txt"
    assert bd.safe_name("..") == "download" and bd.safe_name(".bashrc") == "bashrc"
    assert len(bd.safe_name("x" * 400 + ".pdf")) <= bd.MAX_NAME and bd.safe_name("x" * 400 + ".pdf").endswith(".pdf")
    (tmp_path / "bao cao.csv").write_text("1")
    assert bd.unique_path(tmp_path, "bao cao.csv").name == "bao cao (1).csv"


def test_media_sweeper_keeps_the_downloads_folder(tmp_path):
    root = _brain(tmp_path)
    kept = bd.kept_dirs(root)
    assert kept == [os.path.abspath(str(root / "attachments" / "browser")) + os.sep]
    src = (Path(SERVER) / "main.py").read_text(encoding="utf-8")
    assert "browser_downloads.kept_dirs(" in src
    import media_gc
    now = time.time()
    old = now - 90 * 86400
    dl = str(root / "attachments" / "browser" / "2026-12-01" / "old.csv")
    img = str(root / "attachments" / "pic.png")
    gone = media_gc.plan_deletions([(dl, 500 * 1024 * 1024, old), (img, 10, old)], now, 30, 300, giu_path=set(kept))
    assert gone == [img]                          # neither the age rule nor the size cap touches a download


# ---------------------------------------------------------------- routes


def _app(tmp_path, session):
    calls = []
    root = str(_brain(tmp_path))
    deps = rb.BrowserDeps(has_session=lambda r: session, brain_root=lambda b: root,
                          kept_files=lambda root: set(), state_dir=lambda: tmp_path, javis_port=lambda: 8765)
    app = FastAPI()
    rb.register(app, deps)
    return TestClient(app), calls


def test_every_endpoint_needs_a_dashboard_sign_in(tmp_path):
    client, _ = _app(tmp_path, session=False)
    for method, url, body in (("get", "/browser/status", None), ("post", "/browser/close", {}),
                              ("get", "/browser/save-login/preview", None), ("post", "/browser/save-login", {}),
                              ("get", "/browser/downloads", None), ("post", "/browser/downloads/delete", {"paths": ["a"]}),
                              ("post", "/browser/downloads/cleanup", {}), ("post", "/browser/downloads/auto-clean", {}),
                              ("get", "/browser/bookmarks", None), ("post", "/browser/bookmarks", {"url": "https://a.vn"}),
                              ("post", "/browser/bookmarks/update", {}), ("post", "/browser/bookmarks/delete", {}),
                              ("post", "/browser/bookmarks/move", {}), ("get", "/browser/extensions", None),
                              ("post", "/browser/extensions/prepare", {}), ("post", "/browser/extensions/install", {}),
                              ("post", "/browser/extensions/update", {}), ("post", "/browser/extensions/enable", {}),
                              ("post", "/browser/extensions/remove", {}), ("post", "/browser/extensions/options", {})):
        r = client.request(method.upper(), url, json=body)
        assert r.status_code == 401, url
    for url in ("/browser/bookmarks/import", "/browser/extensions/prepare-file"):
        assert client.post(url, files={"file": ("a", b"x")}).status_code == 401, url
    with pytest.raises(WebSocketDisconnect) as e:
        with client.websocket_connect("/ws/browser") as ws:
            ws.receive_text()
    assert e.value.code == 1008


def test_downloads_routes_list_and_validate(tmp_path):
    client, _ = _app(tmp_path, session=True)
    r = client.get("/browser/downloads").json()
    assert r["ok"] and r["folder"] == "attachments/browser" and len(r["files"]) == 3
    assert client.post("/browser/downloads/cleanup", json={"older_than_days": -1}).status_code == 400
    assert client.post("/browser/downloads/delete", json={"paths": []}).status_code == 400
    assert client.post("/browser/downloads/auto-clean", json={"days": 7}).status_code == 400
    plan = client.post("/browser/downloads/cleanup", json={"older_than_days": 30}).json()
    assert plan["ok"] and [f["name"] for f in plan["files"]] == ["old.csv"] and "deleted" not in plan


# ---------------------------------------------------------------- boundaries


def test_the_ai_has_no_tool_for_this_browser():
    """Spec D2: the Browser page is the owner's. The AI keeps its own Playwright browser and reaches sign-ins only
    through the Cookies vault."""
    for name in ("mcp_hub.py", "tools_registry.py"):
        p = Path(SERVER) / name
        if p.exists():
            assert "browser_panel" not in p.read_text(encoding="utf-8"), name


def test_pipe_launch_uses_a_trampoline_not_preexec(tmp_path):
    import cdp_client
    argv, cr, cw, pr, pw = cdp_client.pipe_launch_args("/bin/true", ["--headless"])
    try:
        assert argv[1:3] == ["-I", "-S"] and argv[-3:] == ["0", "/bin/true", "--headless"]
    finally:
        for fd in (cr, cw, pr, pw):
            os.close(fd)
    assert "preexec_fn" not in (Path(SERVER) / "browser_panel.py").read_text(encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
