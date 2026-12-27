/* Basic viewer for Excel, Word and PDF files (doc-view.js, 2026-12-14).

       node tests/js/test_doc_view.js

   Owner request: look at an .xlsx, a .docx and a PDF inside Javis, on a phone first, view only. Excel and Word used to
   end at a download card (or a new tab that only downloads), and a PDF frame stays blank in a browser with no PDF
   viewer inside a page (a phone on Android). The viewer loads with the lazy group "docview", so the app does not carry
   it at start-up. The server side is covered by tests/python/test_doc_view.py. */
const fs = require("fs");
const path = require("path");
const ROOT = path.join(__dirname, "../..");
const read = (rel) => fs.readFileSync(path.join(ROOT, rel), "utf8");

let fails = 0;
function check(name, ok, extra) {
  console.log((ok ? "ok   " : "FAIL ") + name + (!ok && extra !== undefined ? "  [" + String(extra).slice(0, 400) + "]" : ""));
  if (!ok) fails++;
}

global.window = { t: (k, v) => k + (v ? "(" + Object.keys(v).map((n) => n + "=" + v[n]).join(",") + ")" : "") };
const V = require(path.join(ROOT, "dashboard/doc-view.js"));

// ---- the grid ----
check("column letters run A..Z, AA.., like a spreadsheet",
  [0, 25, 26, 27, 51, 52, 701, 702].map(V.columnName).join() === "A,Z,AA,AB,AZ,BA,ZZ,AAA");
const grid = V.rowsHtml({ offset: 0, frozen: 1, cols: 3, rows: [
  { r: 1, c: ["Tháng", "Doanh thu <b>"] },
  { r: 2, c: ["11", "1.250.000", ""], n: [0, 1] },
  { r: 5, c: ["", "", "ghi chú"] } ] });
check("a row shows its real row number, and every row has the same number of cells",
  (grid.match(/<tr/g) || []).length === 3 && (grid.match(/<td/g) || []).length === 9
  && /<th class="dv-rn" scope="row">5<\/th>/.test(grid), grid);
check("cell text is escaped", grid.includes("Doanh thu &lt;b&gt;") && !grid.includes("<b>"), grid);
check("numbers are marked for right alignment, text is not",
  grid.includes('<td class="dv-num">1.250.000</td>') && grid.includes("<td>Tháng</td>"), grid);
check("the row a sheet froze is marked so it stays in view, the others are not",
  (grid.match(/class="dv-fz"/g) || []).length === 1 && grid.indexOf('class="dv-fz"') < grid.indexOf("Tháng"), grid);
const later = V.rowsHtml({ offset: 200, frozen: 1, cols: 1, rows: [{ r: 201, c: ["x"] }] });
check("rows fetched later are never marked as the frozen ones", !later.includes("dv-fz"), later);

// ---- a Word document ----
const h = V.blockHtml({ t: "h", level: 2, runs: [{ s: "Điều 1 <x>" }] });
check("a heading keeps its level and is escaped", /^<h2 class="dv-h">Điều 1 &lt;x&gt;<\/h2>$/.test(h), h);
check("a heading level outside 1..4 is clamped", V.blockHtml({ t: "h", level: 9, runs: [] }).startsWith("<h4")
  && V.blockHtml({ t: "h", runs: [] }).startsWith("<h1"));
const p = V.blockHtml({ t: "p", align: "center", runs: [{ s: "đậm", b: 1 }, { s: " nghiêng", i: 1, u: 1 }, { s: " gạch", x: 1 }] });
check("bold, italic, underline, strike and alignment are drawn",
  p === '<p style="text-align:center"><b>đậm</b><u><i> nghiêng</i></u><s> gạch</s></p>', p);
check("an alignment the viewer does not know is ignored, never written into the page",
  V.blockHtml({ t: "p", align: 'x" onload="y', runs: [{ s: "a" }] }) === "<p>a</p>");
const link = V.blockHtml({ t: "p", runs: [{ s: "web", href: "https://example.com/?a=1&b=2" }, { s: "xấu", href: "javascript:alert(1)" }] });
check("a web link opens in a new tab without handing over the opener",
  link.includes('<a href="https://example.com/?a=1&amp;b=2" target="_blank" rel="noopener noreferrer">web</a>'), link);
check("an address that is not a web or mail link is drawn as plain text", !/javascript:/.test(link) && link.includes("xấu"), link);
check("a picture is a marker", V.blockHtml({ t: "p", runs: [{ img: 1 }] }).includes('<span class="dv-img">dv.img</span>'));
const li = V.blockHtml({ t: "li", level: 2, mark: "a.", runs: [{ s: "mục" }] });
check("a list item shows its number and its depth", li.includes("--dv-lv:2") && li.includes('<span class="dv-mark">a.</span>'), li);
check("a bullet without a number gets a dot", V.blockHtml({ t: "li", level: 0, mark: "", runs: [] }).includes("•"));
const tbl = V.blockHtml({ t: "table", rows: [[{ s: "Hạng mục", b: 1 }, { s: "Giá <", span: 2, b: 1 }], [{ s: "A" }, { s: "1" }, { s: "" }]] });
check("a table scrolls inside its own box, keeps merged cells and bold heads, and is escaped",
  tbl.startsWith('<div class="dv-tblwrap"><table class="dv-tbl">') && tbl.includes('<td colspan="2" class="dv-th">Giá &lt;</td>')
  && (tbl.match(/<tr>/g) || []).length === 2, tbl);

// ---- a PDF page ----
const pg = V.pageHtml({ n: 3, text: "Dòng <1>" }, 12);
check("a page shows its number out of the total and its text, escaped",
  pg.includes("dv.page_of(a=3,b=12)") && pg.includes('<div class="dv-pgt">Dòng &lt;1&gt;</div>') && !pg.includes("dv-pgimg"), pg);
const scan = V.pageHtml({ n: 4, text: "", image_only: true }, 12);
check("a page that is only a picture says so instead of showing nothing",
  scan.includes('<div class="dv-pgimg">dv.page_image</div>') && !scan.includes("dv-pgt"), scan);

// ---- wiring ----
const html = read("dashboard/index.html");
const lazy = JSON.parse(html.match(/<script id="javis-lazy" type="application\/json">([\s\S]*?)<\/script>/)[1]);
const group = (lazy.docview || []).map((u) => u.split("?")[0]);
check('the viewer is the lazy group "docview", its CSS first',
  group.join() === "/static/doc-view.css,/static/doc-view.js", group);
check("the app does not load the viewer when it opens",
  !/<script[^>]+src="\/static\/doc-view\.js/.test(html) && !/<link[^>]+href="\/static\/doc-view\.css/.test(html));

const js = read("dashboard/console.js");
const src = read("dashboard/doc-view.js");
const hand = (js.match(/if \(VT_DOC_EXTS\.includes\(ext\) \|\| VT_FRAME_EXTS\.includes\(ext\)\) \{[\s\S]*?draw\(""\); return;\n    \}/) || [""])[0];
check("Excel, Word and PDF files go to the viewer", /const VT_DOC_EXTS = \["\.xlsx", "\.xlsm", "\.docx"\];/.test(js) && hand.length > 0);
check("the viewer is fetched only when such a file opens", /_goiNhom\("docview", \(\) => host\.isConnected && window\.JavisDocView\.open\(/.test(hand), hand);
check("a viewer that did not load falls back to the download card, never to a blank editor",
  /\.catch\(\(\) => \{ if \(host\.isConnected\) \{ actions\.innerHTML = ""; _neRenderDownload\(body, actions, rel, it\); \} \}\)/.test(hand), hand);
check("a file that is not there keeps the screen that looks for the nearest name",
  /missing: \(\) => _neRenderMissing\(body, actions, rel, it\)/.test(hand) && /res === "missing" && c\.host\.isConnected\) c\.missing\(\)/.test(src));
check("Excel and Word count as viewable in the Files list and in its search results",
  /const isViewable = \(ext\) => \[[^\]]*\bVT_DOC_EXTS\b[^\]]*\]\.some\(l => l\.includes\(ext\)\);/.test(js)
  && /isViewable\(it\.ext\)/.test(js) && /isViewable\(target\.ext\)/.test(js));

// ---- a PDF: the browser's viewer where there is one, the reading view where there is none ----
// Node has a read-only `navigator` of its own: replace it outright.
const setNavigator = (value) => Object.defineProperty(globalThis, "navigator", { value, configurable: true, writable: true });
function fakeEditor() {
  const made = [];
  const node = () => ({ children: [], classList: { on: false, toggle(_, v) { this.on = v; } }, appendChild(x) { this.children.push(x); },
    set className(v) { this.cls = v; }, get className() { return this.cls; } });
  global.document = { createElement: () => { const n = node(); made.push(n); return n; }, documentElement: { getAttribute: () => "vi" } };
  const closeBtn = {};
  const c = { ext: ".pdf", mode: "", rawUrl: "/files/raw?path=a.pdf&brain=b", closeIcon: "<svg/>", close: () => "closed", drawn: [],
    actions: { firstChild: "more", inserted: null, insertBefore(el, ref) { this.inserted = [el, ref]; } },
    body: { innerHTML: "", querySelector: () => closeBtn }, host: { isConnected: true, className: "", innerHTML: "" } };
  c.draw = (m) => c.drawn.push(m);
  return { c, closeBtn };
}
{
  setNavigator({ pdfViewerEnabled: true });
  const { c, closeBtn } = fakeEditor();
  const out = V.open(c);
  check("with a PDF viewer in the browser, the original opens first, in its own scrolling box",
    out === null && c.body.innerHTML.includes('<div class="ne-pdf"><iframe class="ne-frame" src="/files/raw?path=a.pdf&amp;brain=b">'), c.body.innerHTML);
  check("the round close button of a phone closes the editor", c.body.innerHTML.includes("pdf-float-close") && closeBtn.onclick === c.close);
  const seg = c.actions.inserted && c.actions.inserted[0];
  check("the Original / Reading switch is the editor's own mode switch, first in the toolbar",
    !!seg && seg.className === "ne-seg eb-desk" && c.actions.inserted[1] === "more"
    && seg.children.map((b) => b.textContent + (b.classList.on ? "*" : "")).join() === "dv.mode_original*,dv.mode_reading", seg && seg.children);
  seg.children[0].onclick(); seg.children[1].onclick();
  check("pressing the other side draws that view; pressing the current one does nothing", c.drawn.join() === "reading", c.drawn);
}
(async () => {
  setNavigator({ pdfViewerEnabled: false });
  const { c } = fakeEditor();
  const asked = [];
  global.fetch = (url) => { asked.push(url); return Promise.resolve({ status: 404, ok: false, json: () => Promise.resolve({}) }); };
  let missing = 0;
  c.missing = () => { missing++; };
  await V.open(c);
  check("without one (a phone on Android), the reading view is asked for and no switch is offered",
    asked.length === 1 && asked[0].startsWith("/files/view?") && /lang=vi/.test(asked[0]) && c.actions.inserted === null
    && !c.body.innerHTML.includes("iframe"), asked);
  check("a file that is not there is handed back to the editor's own screen", missing === 1);

  setNavigator({});
  const old = fakeEditor();
  V.open(old.c);
  check("a browser that does not say keeps the frame, as before", old.c.body.innerHTML.includes("ne-frame"));
  finish();
})();

function finish() {
const fe = read("dashboard/file-editor.js");
check("the editor opened from chat uses the same viewer",
  /var DOC_VIEW = \["\.xlsx", "\.xlsm", "\.docx"\];/.test(fe) && /window\.JavisNapCham\.goi\("docview"/.test(fe)
  && /navigator\.pdfViewerEnabled === false/.test(fe));

check("the viewer asks the read-only route, with the language for numbers and dates",
  /fetch\("\/files\/view\?"/.test(src) && /lang: lang\(\)/.test(src));
check("it only reads: no write, rename or delete call", !/method:\s*"(POST|PUT|DELETE)"/.test(src) && !/\/files\/(write|rename|delete)/.test(src));
check("the next rows and pages come when the end scrolls into view, and from a button", /IntersectionObserver/.test(src)
  && /dv\.more_rows/.test(src) && /dv\.more_pages/.test(src));

const css = read("dashboard/doc-view.css");
const size = (sel) => { const m = css.match(new RegExp(sel.replace(/[.]/g, "\\.") + " \\{[^}]*?font-size: (\\d+)px")); return m ? +m[1] : 0; };
check("text is sized for a phone: the grid at least 15px, a document at least 16px",
  size(".dv-grid") >= 15 && size(".dv-page") >= 16, [size(".dv-grid"), size(".dv-page")]);
check("the column letters and the row numbers stay in view while the grid scrolls",
  /\.dv-grid thead th \{ position: sticky; top: -1px/.test(css) && /\.dv-grid \.dv-rn \{ position: sticky; left: -1px/.test(css));
check("buttons and sheet tabs are large enough to tap", /\.dv-more, \.dv-orig \{ min-height: 44px/.test(css)
  && /\.dv-tab \{[^}]*min-height: 40px/.test(css));
check("colours come from the theme, so dark mode works", !/#[0-9a-fA-F]{3,6}\b/.test(css) && /var\(--panel-solid\)/.test(css));

// ---- words in both languages ----
const vi = JSON.parse(read("dashboard/i18n/vi.json")), en = JSON.parse(read("dashboard/i18n/en.json"));
const used = Array.from(new Set((src + js + fe).match(/"dv\.[a-z_]+"/g) || [])).map((k) => k.slice(1, -1)).filter((k) => !k.endsWith("_"));
const reasons = ["old_format", "locked_or_old", "locked", "too_big", "unreadable", "empty", "unsupported", "network", "no_pdf_reader"];
const need = used.concat(reasons.map((r) => "dv.err_" + r));
check("every text of the viewer exists in Vietnamese and in English", need.length > 20 && need.every((k) => vi[k] && en[k]),
  need.filter((k) => !vi[k] || !en[k]));
check("every reason the server can give has its sentence",
  reasons.every((r) => src.includes(r + ': "dv.err_' + r + '"'))
  && reasons.every((r) => new RegExp('"' + r + '"').test(read("server/doc_view.py")) || r === "network"));

console.log(fails ? "\nFAIL - " + fails + " check(s)" : "\nOK - test_doc_view: all pass");
process.exit(fails ? 1 : 0);
}
