/* Browser page: bookmarks (dashboard/browser-marks.js) and extensions (dashboard/browser-exts.js).

       node tests/js/test_browser_panel_extras.js

   The pure helpers, then both files drawn and clicked with a stand-in for browser-panel.js: what is on the bar, what
   each press asks the server for, and that nothing from a page or an extension is ever put on screen as HTML. */
const M = require("../../dashboard/browser-marks.js");
const X = require("../../dashboard/browser-exts.js");

const fails = [];
function check(name, cond) {
  console.log((cond ? "ok   " : "FAIL ") + name);
  if (!cond) fails.push(name);
}
const eq = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const mk = (id, title, url, folder) => ({ id, title, url, folder: folder || "" });
const LIST = [mk("1", "Gmail", "https://mail.google.com/"), mk("2", "Đơn hàng", "https://banhang.shopee.vn/", "Bán hàng"),
  mk("3", "Canva", "https://canva.com/"), mk("4", "Quảng cáo", "https://business.facebook.com/", "Bán hàng")];

// ---- helpers
check("the bar shows a folder once, where its first bookmark stands",
  eq(M.chipsOf(LIST).map((c) => c.folder || c.item.id), ["1", "Bán hàng", "3"]) && M.chipsOf(LIST)[1].items.length === 2);
check("a folder may have any name, also one that JavaScript objects already have",
  eq(M.chipsOf(["constructor", "__proto__", "toString"].map((folder) => ({ folder }))).map((c) => c.items.length), [1, 1, 1])
  && eq(M.folderNames([{ folder: "__proto__" }, { folder: "constructor" }]), ["__proto__", "constructor"]));
check("search ignores accents and case, and looks at name, address and folder",
  eq(M.findMarks(LIST, "don HANG").map((b) => b.id), ["2"]) && eq(M.findMarks(LIST, "ban hang").map((b) => b.id), ["2", "4"])
  && eq(M.findMarks(LIST, "canva.com").map((b) => b.id), ["3"]) && M.findMarks(LIST, "  ").length === 4);
check("the page is found with or without the last slash or a #part",
  M.markFor(LIST, "https://canva.com#top").id === "3" && M.markFor(LIST, "https://canva.com/x") === null && M.markFor(LIST, "") === null);
check("a tile's letter comes from the name", M.letterOf("  đơn") === "Đ" && M.letterOf("7-Eleven") === "7" && M.letterOf("!!") === "?");
const ID = "cjpalhdlnbpafiamejdnhcphjbkeiagm";
check("a Chrome Web Store page names its extension, old address too",
  X.storeId(`https://chromewebstore.google.com/detail/ublock-origin/${ID}`) === ID
  && X.storeId(`https://chromewebstore.google.com/detail/${ID}?hl=vi`) === ID
  && X.storeId(`https://chrome.google.com/webstore/detail/ublock/${ID}/reviews`) === ID);
check("no other page does", X.storeId(`https://chromewebstore.google.com.evil.vn/detail/x/${ID}`) === ""
  && X.storeId(`http://chromewebstore.google.com/detail/x/${ID}`) === "" && X.storeId("https://chromewebstore.google.com/") === "");
check("a popup is drawn at its own size, smaller only when it has to be",
  X.popupScale(1000, 800, 300, 400) === 1 && X.popupScale(360, 800, 720, 400) === 0.5);

// ---- both files with a stand-in for browser-panel.js
const esc = (s) => String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
function panel(answers) {
  const log = [], sent = [], toasts = [], home = { hidden: true };
  const S = { phone: false, pop: "", popData: null, nav: { url: "https://canva.com/", title: "Canva" }, cleanup: [], state: "live",
    marksEl: {}, over: { querySelector: () => null }, root: {}, home: { querySelector: () => home } };
  const h = { st: () => S, live: () => S.state === "live", on: () => {}, send: (m) => { sent.push(m); return true; }, soft: () => {},
    go: (u) => sent.push({ go: u }), tw: (k, v) => k + (v ? JSON.stringify(v) : ""), ic: (n) => `<${n}>`, esc, head: (k) => k, infoBtn: () => "",
    infoBody: () => "", displayUrl: (u) => u, toast: (m, o) => toasts.push([m, o || {}]), setHtml: (el, html) => { el.html = html; },
    openPop: (n, d) => { S.pop = n; S.popData = d || {}; }, closePop: () => { S.pop = ""; S.popData = null; }, drawPop: () => {}, drawFx: () => {},
    syncToolbar: () => {}, focusSink: () => {},
    call: (url, body) => { log.push([url, body]); return Promise.resolve(answers(url, body) || { ok: true }); }, pickFile: (a, fn) => fn("FILE") };
  return { S, h, log, sent, toasts, home };
}
/** A click on an element carrying these data attributes. */
const press = (it, data, e) => it.click({ closest: () => ({ dataset: data }) }, e || {});
const soon = () => new Promise((r) => setTimeout(r, 0));

global.window = {};
global.document = { createElement: () => ({}) };
for (const f of ["browser-marks.js", "browser-exts.js"]) { delete require.cache[require.resolve("../../dashboard/" + f)]; require("../../dashboard/" + f); }

(async () => {
  // bookmarks
  let list = LIST.slice();
  const p = panel((url, body) => {
    if (url === "/browser/bookmarks" && body) { const item = mk("9", body.title, body.url, body.folder); list = list.concat(item); return { ok: true, item, bookmarks: list }; }
    if (url === "/browser/bookmarks/delete") { list = list.filter((b) => b.id !== body.ids[0]); return { ok: true, bookmarks: list }; }
    return { ok: true, bookmarks: list };
  });
  const marks = window.JavisBrowserMarks(p.h);
  marks.bind(); await soon();
  check("the bar is there once there is a bookmark, on a computer", p.S.marksEl.hidden === false && /data-mkfolder="Bán hàng"/.test(p.S.marksEl.html));
  p.S.phone = true; marks.drawBar();
  check("not on a phone, where the start page and the menu carry them", p.S.marksEl.hidden === true);
  p.S.phone = false;
  check("the start page shows them as tiles", p.home.hidden === false && (p.home.html.match(/bw-tile"/g) || []).length === 4);
  check("the star knows a saved page", marks.saved() && marks.here() === "https://canva.com/");
  press(marks, { mkact: "star" });
  check("pressing it on a saved page edits, saves nothing twice", p.S.pop === "mark" && p.S.popData.id === "3" && p.log.length === 1);
  p.S.nav = { url: "https://trello.com/b", title: "Bảng việc" };
  press(marks, { mkact: "star" }); await soon();
  check("on a new page one press saves, then the form only renames", eq(p.log[1], ["/browser/bookmarks", { url: "https://trello.com/b", title: "Bảng việc" }])
    && p.S.pop === "mark" && p.S.popData.fresh === true);
  p.S.nav = { url: "about:blank" };
  check("a blank tab has nothing to save", marks.here() === "");
  press(marks, { mk: "1" }); press(marks, { mk: "1" }, { ctrlKey: true });
  check("a bookmark opens here, with Ctrl in a new tab", eq(p.sent, [{ go: "https://mail.google.com/" }, { type: "open", url: "https://mail.google.com/" }]));
  press(marks, { mkdel: "3" }); await soon();
  const undo = p.toasts[p.toasts.length - 1];
  undo[1].run(); await soon(); await soon();
  check("a deleted bookmark comes back where it stood", eq(p.log.slice(-2), [["/browser/bookmarks", { url: "https://canva.com/", title: "Canva", folder: "" }],
    ["/browser/bookmarks/move", { id: "9", before: "4" }]]));
  list = [mk("a", '<img src=x onerror="1">', "https://a.vn/", '"><hr>')];
  const q = panel(() => ({ ok: true, bookmarks: list })), m2 = window.JavisBrowserMarks(q.h);
  m2.bind(); await soon();
  check("a page's title is text, never HTML", !/<img|<hr>/.test(q.S.marksEl.html + q.home.html + m2.html("marks")));

  // extensions
  const ext = (o) => Object.assign({ id: ID, name: "Note <hr>", version: "1.2", description: "", enabled: true, source: "store", action: true,
    options: true, icon: "", powers: [{ text: "Reads <all>", heavy: true }], error: "" }, o);
  const st = { extensions: [], full: true, error: "", running: true, ready: false };
  const e = panel((url) => {
    if (url === "/browser/extensions/prepare") return { ok: true, ...st, pending: Object.assign(ext(), { token: "T", installed_version: "" }) };
    if (url === "/browser/extensions/install") { st.extensions = [ext()]; st.ready = true; return { ok: true, ...st, installed: ID }; }
    if (url === "/browser/extensions/update") return { ok: false, error: "no line" };
    if (url === "/tools/optional") return { ok: true, tools: [{ id: "browser_full", trang_thai: "chua_cai" }] };
    return { ok: true, ...st };
  });
  const exts = window.JavisBrowserExts(e.h);
  exts.bind(); await soon();
  check("nothing on the toolbar before an extension is there", exts.pinned() === "" && exts.count() === 0);
  e.S.nav = { url: `https://chromewebstore.google.com/detail/x/${ID}` };
  check("a store page offers its extension", /data-ex="offer"/.test(exts.offerHtml()));
  press(exts, { ex: "offer" }); await soon();
  check("the owner reads what it can do before anything is installed", e.S.pop === "ext" && /Reads &lt;all&gt;/.test(exts.html()) && /brw\.ext_risk/.test(exts.html())
    && /brw\.ext_restart/.test(exts.html()) && !e.log.some((l) => /install$/.test(l[0])));
  press(exts, { ex: "yes" }); await soon(); await soon();
  check("yes installs exactly what was shown", eq(e.log.filter((l) => /install$/.test(l[0])), [["/browser/extensions/install", { token: "T" }]]));
  check("then it has its button, and the offer is gone", /data-exrun=/.test(exts.pinned()) && exts.offerHtml() === "" && !/<hr>/.test(exts.pinned() + exts.html()));
  press(exts, { exrun: ID });
  check("its button runs it", eq(e.sent, [{ type: "extension_press", id: ID }]));
  press(exts, { exup: ID }); await soon();
  check("a refusal is shown in the list and frees the buttons", /no line/.test(exts.html()) && !/data-exsw="[a-p]+"[^>]* disabled/.test(exts.html()));
  press(exts, { exfold: ID }); press(exts, { exrm: ID });
  check("removing asks first", /brw\.ext_remove_q/.test(exts.html()) && !e.log.some((l) => /remove$/.test(l[0])));
  st.full = false; st.extensions = []; exts.load(); await soon(); await soon();
  check("without a full Chromium the list offers to download it", /data-ex="full"/.test(exts.html()) && !/data-exform/.test(exts.html()));
  st.extensions = [ext()]; exts.load(); await soon(); e.S.state = "off"; e.sent.length = 0;
  press(exts, { exrun: ID });
  check("nothing can be run while the browser is off", e.sent.length === 0);

  if (fails.length) { console.log("\nFAIL - test_browser_panel_extras: " + fails.length); process.exit(1); }
  console.log("\nOK - test_browser_panel_extras");
})();
