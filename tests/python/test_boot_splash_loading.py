"""Start-up screen, one "Loading..." look everywhere, graph counts only on the graph (2026-11-09).

    python tests/run.py boot_splash_loading      (no network; node for the pure helpers)

Owner: a start-up screen until the whole interface is ready (most slow spots after an update sit in the first minute),
the Partners page's loading effect on every screen that waits, and the "N notes, M links" counts only on the neural
graph screen."""
from _paths import ROOT, SERVER  # noqa: E402,F401
import json
import re
import shutil
import subprocess

DASH = ROOT / "dashboard"


def _read(name):
    return (DASH / name).read_text(encoding="utf-8")


def test_splash_is_in_the_page_from_the_first_paint_and_hides_after_the_first_page():
    html = _read("index.html")
    body = html.split("<body>", 1)[1]
    assert body.index('id="bootSplash"') < body.index('<div class="hud">')     # before anything else on screen
    assert 'data-i18n="boot.starting"' in body and 'id="bootSub" data-i18n="boot.just_started" hidden' in body
    assert html.index("/static/i18n/index.js") < html.index("/static/boot-splash.js")
    con = _read("console.js")
    assert re.search(r"khoiPhucTrang\(\);\s*\n\s*//[^\n]*\n\s*try \{ if \(window\.JavisBoot\) window\.JavisBoot\.pageStarted\(\); \}", con)
    root = (SERVER / "main.py").read_text(encoding="utf-8").split("async def root()", 1)[1].split("\n@app.", 1)[0]
    assert '"up": int(time.time() - _PROCESS_STARTED)' in root


def _node_json(expr):
    node = shutil.which("node")
    if not node:
        return None
    js = "const b=require(%s);console.log(JSON.stringify(%s))" % (json.dumps(str(DASH / "boot-splash.js")), expr)
    out = subprocess.run([node, "-e", js], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_splash_helpers():
    got = _node_json("[b.justStarted({up:30}),b.justStarted({up:500}),"
                     "b.justStarted({}),b.loaderVisible([{getClientRects:()=>[1],closest:()=>null}]),"
                     "b.loaderVisible([{getClientRects:()=>[],closest:()=>null}]),"
                     "b.loaderVisible([{getClientRects:()=>[1],closest:()=>({})}]),b.MAX_MS<=15000]")
    if got is None:
        return
    # just restarted, long up, no info, a visible loader, a hidden one, one inside the splash itself, a cap.
    assert got == [True, False, False, True, False, False, True]


def test_a_loader_out_of_sight_does_not_hold_the_splash():
    """2026-11-12: the endless chat list ends with a "Loading more..." line that sits below the fold of its scrolling
    list whenever there are more chats than fit. It has a box, so the splash took it for a page still loading and
    stayed for the whole DATA_MAX_MS on every start (measured: data ready after about 1 s, app shown at 4 s)."""
    box = "(t,b,l,r)=>({top:t,bottom:b,left:l,right:r,width:r-l,height:b-t})"
    node = ("(rect,parent)=>({getClientRects:()=>[1],closest:()=>null,getBoundingClientRect:()=>rect,"
            "parentElement:parent||null})")
    got = _node_json("(()=>{const box=%s,node=%s,env={w:1000,h:800,clips:(el)=>!!el.scrolls};"
                     "const list={scrolls:true,getBoundingClientRect:()=>box(100,500,0,300),parentElement:null};"
                     "const plain={scrolls:false,getBoundingClientRect:()=>box(100,500,0,300),parentElement:null};"
                     "return ["
                     "b.loaderVisible([node(box(200,240,0,300),list)],env),"       # inside the list's window: counts
                     "b.loaderVisible([node(box(900,940,0,300),list)],env),"       # below the fold of the list: not
                     "b.loaderVisible([node(box(40,80,0,300),list)],env),"         # scrolled above the list: not
                     "b.loaderVisible([node(box(600,640,0,300),plain)],env),"      # parent does not clip: counts
                     "b.loaderVisible([node(box(850,890,0,300),null)],env),"       # below the screen: not
                     "b.loaderVisible([node(box(200,240,1200,1400),null)],env),"   # off to the right: not
                     "b.loaderVisible([node(box(900,940,0,300),list),node(box(200,240,0,300),null)],env)"   # one of two
                     "]})()" % (box, node))
    if got is None:
        return
    assert got == [True, False, False, True, False, False, True]
    # The endless chat list is the case this is for: its last line carries the loader class.
    assert 'class="cside-more pg-loading"' in _read("sessions-ui.js")


def test_an_early_splash_never_uncovers_bare_keys():
    """2026-11-12: now that the splash goes as soon as the first page has its data, the dictionary must be there too,
    or labels drawn by scripts show as keys. The splash waits for it (same cap), and the background strip, whose first
    answer can beat the dictionary, draws itself again when the words arrive."""
    got = _node_json("[b.wordsReady({JavisI18n:{ready:()=>false}}),b.wordsReady({JavisI18n:{ready:()=>true}}),"
                     "b.wordsReady({}),b.wordsReady(null),b.wordsReady({JavisI18n:{ready(){throw new Error('x')}}})]")
    if got is None:
        return
    # not arrived, arrived, no i18n module, no window, a broken module: only the first keeps the splash.
    assert got == [False, True, True, True, True]
    splash = _read("boot-splash.js")
    assert 'if (loaderVisible(document.querySelectorAll(".pg-loading")) || !wordsReady(window)) quietSince = 0;' in splash
    strip = _read("background-strip.js")
    assert 'window.addEventListener("javis:i18n", function () { if (lastData) render(lastData); });' in strip
    assert re.search(r"function render\(d\) \{\n\s*var e = el\(\);\n\s*if \(!e\) return;\n\s*lastData = d;", strip)


def test_splash_goes_soon_after_the_data_and_never_waits_long_for_a_slow_list():
    """2026-11-12: a customer read the splash of a slow machine as "Javis loads slowly". The wait for the first page's
    data has its own, shorter cap; a healthy page hands over within a tenth of a second of its last loader."""
    got = _node_json("[b.shouldHide(5000,0,1000),"                              # no page opened yet: stay
                     "b.shouldHide(1000,900,0),"                                # a loader is visible: stay
                     "b.shouldHide(1000,900,1000-b.QUIET_MS+1),"                # quiet, but not for long enough
                     "b.shouldHide(1000,900,1000-b.QUIET_MS),"                  # quiet long enough: go
                     "b.shouldHide(900+b.DATA_MAX_MS-1,900,0),"                 # a slow list, cap not reached
                     "b.shouldHide(900+b.DATA_MAX_MS,900,0),"                   # a slow list, cap reached: go
                     "b.DATA_MAX_MS<=5000,b.DATA_MAX_MS<b.MAX_MS,b.QUIET_MS<=100,b.FADE_MS]")
    if got is None:
        return
    assert got[:9] == [False, False, False, True, False, True, True, True, True]
    # The fade in the stylesheet is the one the script waits for before it removes the splash.
    rule = _read("console.css").split("\n.boot-splash {", 1)[1].split("}", 1)[0]
    assert "transition: opacity .%ds ease;" % (got[9] // 10) in rule


def test_waiting_screens_share_the_loading_look():
    con = _read("console.js")
    # 2026-12-13: the Settings, Usage and Updates pages moved to console-settings.js and took their waiting screens along.
    # 2026-12-14: so did the Models page (console-models.js) and the Apps page (console-apps.js).
    both = "\n".join([con, _read("console-settings.js"), _read("console-models.js"), _read("console-apps.js")])
    assert 'ic("loader", { cls: "ic-xl ic-spin" })}</div><div>${esc(t("common.loading"))}' not in both
    assert both.count('<div class="pg-loading pg-page">') >= 9
    lazy = con.split("const nhomCan = NHOM_TRANG[id];", 1)[1].split("await window.JavisNapCham.cho(nhomCan);", 1)[0]
    assert "placeholder(" not in lazy and "pg-loading pg-page" in lazy          # not "<page> - in development"
    # A container that keeps living after its data arrives holds the loading line INSIDE it, so no spinner stays.
    for k in ("lnChat", "lnReview", "lnLog"):
        assert '<div id="%s"><div class="pg-loading">' % k in con
    assert '<div id="fmList" class="fm-list"><div class="pg-loading">' in con
    assert '<div class="sk3-md" id="skMd"><div class="pg-loading">' in _read("studio.js")
    assert '<div class="cb-log-body"><div class="pg-loading">' in _read("chatbots.js")
    assert '<div class="cb-rp-body"><div class="pg-loading">' in _read("chatbots-reply-policy.js")
    css = _read("console.css")
    assert ".pg-loading::before" in css and ".pg-loading.pg-page {" in css and ".boot-splash {" in css


def test_graph_counts_show_only_on_the_graph_screen():
    assert "body.in-console .graph-stats { display: none; }" in _read("style.css")
    assert 'document.body.classList.toggle("in-console", id !== "home");' in _read("console.js")


def test_graph_counts_sit_inside_the_graph_not_the_top_bar():
    """2026-11-09, owner: the Node / Link counter leaves the top bar and shows inside the graph."""
    html = _read("index.html")
    assert html.count('id="graphStats"') == 1
    top_bar = html.split('<header class="hud-top">', 1)[1].split("</header>", 1)[0]
    assert 'id="graphStats"' not in top_bar
    center = html.split('<div class="hud-center">', 1)[1].split('<div class="note-editor"', 1)[0]
    assert '<span class="graph-stats" id="graphStats">' in center
    css = _read("style.css")
    rule = css.split("\n.graph-stats {", 1)[1].split("}", 1)[0]
    assert "position: absolute;" in rule and "top: 14px; left: 14px;" in rule and "pointer-events: none;" in rule
    assert ".hud-center.brain-overlays-hidden .graph-stats {" in css     # the eye button hides it with the labels
    assert ".navbar-brain .graph-stats" not in _read("console.css")


def test_brain_picker_counts_stay_on_one_line():
    """2026-11-09, owner: "1920 Node · 2480 Link" on one line in each picker row, never split in two."""
    css = _read("style.css")
    rule = css.split("\n.bp-sub {", 1)[1].split("}", 1)[0]
    assert "white-space: nowrap;" in rule and "text-overflow: ellipsis;" in rule
    assert "flex-wrap: wrap" not in rule and ".bp-sub-part" not in css
    js = _read("brain-picker.js")
    assert "subHtml(" not in js and "bp-sub-part" not in js


def test_new_texts_in_both_languages():
    for lang in ("vi", "en"):
        d = json.loads((DASH / "i18n" / ("%s.json" % lang)).read_text(encoding="utf-8"))
        assert d.get("boot.starting") and d.get("boot.just_started"), lang


def test_brain_picker_counts_nodes_and_links_only_when_opened(tmp_path, monkeypatch):
    """The picker shows each brain's node and link counts as its graph shows them, asked when the picker opens."""
    import graph_builder as G
    monkeypatch.setenv("JAVIS_STATE_DIR", str(tmp_path / "state"))
    b = tmp_path / "brain"
    (b / "notes").mkdir(parents=True)
    (b / "notes" / "A.md").write_text("[[B]] [[C]] [[missing]]", encoding="utf-8")
    (b / "notes" / "B.md").write_text("[[A]]", encoding="utf-8")
    (b / "C.md").write_text("alone", encoding="utf-8")
    (b / ".hidden").mkdir()
    (b / ".hidden" / "D.md").write_text("[[A]]", encoding="utf-8")
    G._COUNTS.clear()
    got = G.graph_counts([str(b)])
    stats = G.graph_with_etag([str(b)], include_orphans=True)[1]["stats"]
    assert got == {"nodes": stats["total_notes"], "links": stats["total_links"], "capped": False} == \
        {"nodes": 3, "links": 2, "capped": False}
    assert G.graph_counts([str(b)], max_files=2)["capped"] is True
    js = _read("brain-picker.js")
    show = js.split("function show() {", 1)[1].split("\n  function close()", 1)[0]
    assert "askCounts(sel.value);" in show                     # asked when the picker opens...
    init = js.split("function show() {", 1)[0]
    assert "askCounts(" not in init.split("function askCounts(", 1)[0]   # ...and nowhere at page load
    assert '"/graph/counts?"' in js
    route = (SERVER / "routes" / "graph.py").read_text(encoding="utf-8")
    assert '@router.get("/graph/counts")' in route and "await asyncio.to_thread(_counts" in route
    # 2026-11-09, owner: "Node" and "Link", capitalised, instead of "node" and "liên kết".
    for lang, node, link in (("vi", "Node", "Link"), ("en", "Nodes", "Links")):
        d = json.loads((DASH / "i18n" / ("%s.json" % lang)).read_text(encoding="utf-8"))
        assert node in d["bpick.notes"] and node in d["bpick.graph"] and node in d["app.graph_stats"]
        assert link in d["bpick.graph"] and link in d["app.graph_stats"]
        assert "liên kết" not in d["bpick.graph"] + d["app.graph_stats"]


def test_waiting_screen_wears_the_new_chat_scene():
    """2026-12-14 (owner): the waiting screen shows the same scene as a new chat instead of a blank page.

    Plain background layers of pictures the chat greeting already uses, so no element, script or new file. Every
    picture has a fallback: a variable that is missing would otherwise drop the whole background, page colour included.
    """
    css = _read("console.css")
    rule = css.split(".boot-splash {", 1)[1].split("}", 1)[0]
    bg = rule.split("background:", 1)[1].split(";", 1)[0]
    for name in ("--scene-hills, none", "--scene-sun, none", "--scene-stars, none", "--scene-glow, transparent"):
        assert "var(%s)" % name in bg, name
    assert bg.rstrip().endswith("var(--bg, #f7f5f2)")          # the page colour is the last layer, under the pictures
    assert "url(" not in bg                                    # no second copy of a picture: the variables carry them
    html = _read("index.html")
    splash = html.split('<div id="bootSplash"', 1)[1].split("</div>\n  <div class=\"hud\">", 1)[0]
    assert splash.count("<img") == 1                           # still one logo, nothing added to the markup


if __name__ == "__main__":
    import sys
    try:
        import pytest
    except ImportError:
        print("bỏ qua: chưa cài pytest")
        sys.exit(0)
    sys.exit(pytest.main([__file__, "-q"]))
