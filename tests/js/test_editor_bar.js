/* The file editors' toolbar (dashboard/editor-bar.js, 2026-11-30).

       node tests/js/test_editor_bar.js

   Owner, 30/11/2026, with screenshots of the note editor in a chat column and on a phone: "khung menu khi mở các tài
   liệu như .md với .html .txt ... đang bị quá nhiều và phức tạp, làm thế nào rút gọn lại sử dụng nhiều hơn dropdown,
   và khung trên điện thoại nó cũng cực kỳ rối". After approving a mockup the owner decided, one message at a time:
     - lists (bullet, numbered, checkbox) are ONE dropdown on the phone keyboard bar;
     - bold and italic join the T dropdown on a phone; "Xong" becomes a prominent OK;
     - no Save button: autosave on a pause, OK, X, leaving the screen and Ctrl+S;
     - Share stays on the row on a computer; both editors change in the same round;
     - selecting text shows a small bar right under it: bold, italic, H1, H2, P ...
   CI has node only, so this pins what can be read or run without a browser: the pure paragraph-style reader, the
   contracts in the source, the CSS that places things on a phone, the lazy group and the i18n keys. */
const fs = require("fs");
const path = require("path");

const ROOT = path.join(__dirname, "..", "..");
const read = (rel) => fs.readFileSync(path.join(ROOT, rel), "utf8");
const fails = [];
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || extra === undefined ? "" : "  [" + extra + "]"));
  if (!cond) fails.push(name);
}

const EB = read("dashboard/editor-bar.js");
const CSS = read("dashboard/style.css");
const CON = read("dashboard/console.js");
const FE = read("dashboard/file-editor.js");
const HTML = read("dashboard/index.html");
const vi = JSON.parse(read("dashboard/i18n/vi.json"));
const en = JSON.parse(read("dashboard/i18n/en.json"));

// ---- 1. The paragraph style at the caret, from the markdown line (pure: runs under node) ----
const bar = require(path.join(ROOT, "dashboard", "editor-bar.js"));
const text = "# Big\n## Mid\n### Small\nplain line\n> quoted\n#nospace";
function styleAtLine(n) {
  const lines = text.split("\n");
  let pos = 0;
  for (let i = 0; i < n; i++) pos += lines[i].length + 1;
  return bar.blockAt({ mode: () => "source", ta: { value: text, selectionStart: pos + 1 } });
}
check("H1 line reads as H1", styleAtLine(0) === "H1", styleAtLine(0));
check("H2 line reads as H2", styleAtLine(1) === "H2", styleAtLine(1));
check("H3 line reads as H3", styleAtLine(2) === "H3", styleAtLine(2));
check("plain line reads as normal text", styleAtLine(3) === "P", styleAtLine(3));
check("quote line reads as quote", styleAtLine(4) === "BLOCKQUOTE", styleAtLine(4));
check("'#' without a space is text, not a heading", styleAtLine(5) === "P", styleAtLine(5));
check("module exposes what both editors call",
  ["title", "menuButton", "formatBar", "typing", "selectionBar", "hideSelectionBar", "closeMenu", "isMenuOpen",
   "renameInline", "isPhone"].every((k) => typeof bar[k] === "function"));

// ---- 2. What the menus hold ----
check("lists are one dropdown: bullet, numbered, checkbox",
  /dropdown\("eb-dd-list"[\s\S]{0,160}item\("ul"\), item\("ol"\), item\("task"\)/.test(EB));
check("insert dropdown: image, inline code, rule",
  /dropdown\("eb-dd-ins"[\s\S]{0,240}item\("image"\), item\("code"\), item\("hr"\)/.test(EB));
check("paragraph styles: normal text, H1, H2, H3, quote",
  /item\("p"[\s\S]{0,700}item\("h1"[\s\S]{0,200}item\("h2"[\s\S]{0,200}item\("h3"[\s\S]{0,200}item\("quote"/.test(EB));
check("on a phone bold and italic sit at the top of the T dropdown",
  /if \(isPhone\(\)\) \{\s*list\.push\(\{ row: \[[\s\S]{0,120}"bold"[\s\S]{0,160}"italic"/.test(EB));
check("on a computer bold and italic stay as buttons (hidden on a phone only)",
  /btn\("bold", "eb-desk", "bold"\)/.test(EB) && /btn\("italic", "eb-desk", "italic"\)/.test(EB));
check("the phone's dropdowns pop up over the keyboard bar, with big rows measured before placing",
  /popupOnPhone: true, up: phone, big: phone/.test(EB) && /if \(o\.big\) el\.classList\.add\("big"\);[^\n]*\n\s*\}?[\s\S]{0,200}place\(el, anchor, o\)/.test(EB));
check("a confirm question is asked inside the menu (Delete), not with confirm()",
  /function askConfirm\(/.test(EB) && !/\bconfirm\(/.test(EB.replace(/askConfirm\(|it\.confirm|confirm:/g, "")));
check("Esc closes an open menu and nothing else (the editors close the file on Esc)",
  /e\.key === "Escape"\) \{ e\.preventDefault\(\); e\.stopImmediatePropagation\(\); closeLayer\(\);/.test(EB));

// ---- 3. The bar at a selection (owner's picture, 30/11/2026: "khi bôi đen thì kiểu này nhé em") ----
check("selection bar: bold, italic, H1, H2, quote, bulleted list, numbered list, as icons",
  /var BUBBLE = \[\["bold", "bold"\], \["italic", "italic"\], \["h1", "heading-1"\], \["h2", "heading-2"\], \["quote", "quote"\],\s*\["ul", "list"\], \["ol", "list-ordered"\]\];/.test(EB)
  && /b\.innerHTML = ic\(d\[1\]\);/.test(EB));
const vendor = read("dashboard/vendor/lucide-icons.js"), manifest = read("dashboard/icons.manifest.json");
for (const n of ["bold", "italic", "heading-1", "heading-2", "quote", "list", "list-ordered"])
  check("icon '" + n + "' is vendored and in the manifest", vendor.indexOf('"' + n + '"') >= 0 && manifest.indexOf('"' + n + '"') >= 0);
check("on a computer it sits just above the selection, as in the picture",
  /top = upper - h - 8;\s*\/\/ just above/.test(EB));
check("on a phone it sits below (the phone's copy/paste menu is above), clear of the selection handles",
  /if \(isPhone\(\)\) \{\s*top = bottom \+ 30;/.test(EB));
check("rendered view only: a textarea has no selection rectangle", /v\.ctx\.mode\(\) !== "wys"/.test(EB));
check("both editors register their rendered view", /window\.JavisEditorBar\.selectionBar\(ctx\.wys, ctx\)/.test(CON));

// ---- 4. Save: no button, a line under the name ----
check("note editor: a Save button only without editor-bar.js", /if \(!titleCtl\) \{\s*saveBtn = document\.createElement\("button"\)/.test(CON));
check("note editor: the autosave state goes to the line under the name", /if \(titleCtl\) \{ titleCtl\.save\(st\); return; \}/.test(CON));
check("chat editor: same", /if \(title\) \{ title\.save\(st\); return; \}/.test(FE) && /if \(!title\) \{\s*save = document\.createElement\("button"\)/.test(FE));
check("red line retries the save", /titleCtl\.onRetry\(\(\) => _neSaveFn && _neSaveFn\(\)\)/.test(CON)
  && /title\.onRetry\(function \(\) \{ if \(curSave\) curSave\(\); \}\)/.test(FE));
check("OK on the keyboard bar saves (both editors)", /onDone: \(\) => \{ if \(_neSaveFn\) _neSaveFn\(\); \}/.test(CON)
  && /onDone: function \(\) \{ if \(curSave\) curSave\(\); \}/.test(FE));
check("OK lets the keyboard go down and leaves typing mode",
  /ok\.onclick = function \(\) \{[\s\S]{0,200}D\.activeElement\.blur\(\)[\s\S]{0,160}remove\("eb-typing"\)[\s\S]{0,60}onDone\(\)/.test(EB));
for (const k of ["ebar.retry", "cs.ne_saved", "cs.ne_saving"]) check("i18n vi+en: " + k, typeof vi[k] === "string" && typeof en[k] === "string");

// ---- 5. The row: Share stays out on a computer, the rest in More ----
check("note editor: Share hides only when the bar is narrow (eb-wide), More takes it then",
  /window\.JavisShareBtn\(fbrain\(\), rel, hop, "eb-ib eb-wide"\)/.test(CON) && /share && !shown\(share\) \?/.test(CON));
check("chat editor: same", /shareBtn\(b, ceil, null, bar \? "eb-ib eb-wide" : null\)/.test(FE) && /shown \? null : \{ icon: "share-2"/.test(FE));
check("Delete from More skips the browser confirm (the menu asked)", /run: \(\) => _neDeleteCur\(rel, it, true\)/.test(CON)
  && /if \(!confirmed && !confirm\(/.test(CON));
check("rename edits the name in place, prompt() only without the bar", /EB\.renameInline\(_neTitleCtl, oldname,/.test(CON));
check("Esc in the rename box or an open menu does not close the file", /function _neBarKeepsEsc\(el\)/.test(CON)
  && /if \(_neBarKeepsEsc\(e\.target\)\) return;/.test(CON));
check("forward leaves the row on a phone and in a narrow bar", /if \(buoc > 0\) b\.className = "eb-wide eb-desk";/.test(CON));
check("maximize is for a computer only", /window\.t\("cs\.ne_zoom"\), \(\) => \{[^\n]*\}, "eb-desk"\)/.test(CON));
check("Edit/Source switch moves into the phone sheet", /seg\.className = "ne-seg eb-desk"/.test(CON) && /seg\.className = "ne-seg eb-desk"/.test(FE));

// ---- 6. CSS: narrow measured on the bar, phone layout ----
check("narrow is the bar's own width (container query), not the window's",
  /\.ne-bar \{[^}]*container-type: inline-size/.test(CSS) && /container-type:inline-size/.test(FE)
  && /@container \(max-width: 719px\) \{ \.eb-wide \{ display: none !important; \} \}/.test(CSS));
const iPhone = CSS.indexOf("/* ---- Điện thoại (cùng mốc 860px với mobile-chat.js) ----");
const phoneCss = iPhone > 0 ? CSS.slice(iPhone, CSS.indexOf("\n}\n", iPhone)) : "";
check("phone block found, same 860px as mobile-chat.js (body.kb-open)", phoneCss.indexOf("@media (max-width: 860px) {") > 0
  && /matchMedia\("\(max-width: 860px\)"\)/.test(read("dashboard/mobile-chat.js")) && /PHONE_QUERY = "\(max-width: 860px\)"/.test(EB));
check("phone: format bar hidden while reading, shown while typing",
  /\.ne-fmt\.eb-fmt \{ display: none; order: 3;/.test(phoneCss) && /\.eb-typing \.ne-fmt\.eb-fmt, \.eb-typing \.eb-dock \{ display: flex; \}/.test(phoneCss));
check("phone: keyboard bar order T, lists, link, insert, mic, OK",
  /\.eb-dd-block \{ order: 1; \}[\s\S]{0,60}\.eb-dd-list \{ order: 2; \}[\s\S]{0,60}\.eb-link \{ order: 3; \}[\s\S]{0,80}\.eb-dd-ins \{ order: 4; \}[\s\S]{0,60}\.eb-mic-slot \{ order: 5; \}[\s\S]{0,60}\.eb-ok \{ order: 6; \}/.test(phoneCss));
check("phone: OK is a solid accent button", /\.eb-fmt \.eb-ok, \.eb-dock \.eb-ok \{[^}]*background: var\(--accent-solid\); color: var\(--on-accent\)/.test(phoneCss));
check("phone: OK outranks the old .ne-fmt button rule (two classes)", CSS.indexOf(".ne-fmt button {") > 0);
check("phone: tap targets of the row are 44px", /\.ne-bar \.eb-ib, \.jvfe-head \.eb-ib \{ width: 44px; height: 44px;/.test(phoneCss));
check("phone: computer-only controls hide", /\.eb-desk \{ display: none !important; \}/.test(phoneCss));
check("phone: the editor fits above the keyboard (body.kb-open), both editors",
  /body\.kb-open \.note-editor\.ne-full \{ top: var\(--vv-top, 0px\); bottom: auto; height: var\(--vv-h, 100dvh\)/.test(phoneCss)
  && /body\.kb-open \.jvfe-modal\.open \{ top: var\(--vv-top, 0px\); bottom: auto; height: var\(--vv-h, 100dvh\)/.test(phoneCss));
check("sheet rows are 52px", /\.eb-row \{[^}]*min-height: 52px/.test(CSS));
check("menus, sheet and selection bar are solid cards, not see-through",
  /\.eb-pop \{[^}]*background: var\(--bg2\)/.test(CSS) && /\.eb-sheet \{[^}]*background: var\(--bg2\)/.test(CSS)
  && /\.eb-bubble \{[^}]*background: var\(--bg2\)/.test(CSS));
check("a phone opens a file for reading: no keyboard until the text is tapped",
  /if \(!body\.classList\.contains\("mode-preview"\) && !phone\) ta\.focus\(\);/.test(CON));

// ---- 7. Loaded lazily, waited for before the first file draws ----
const lazy = JSON.parse((HTML.match(/<script id="javis-lazy" type="application\/json">([\s\S]*?)<\/script>/) || [])[1] || "{}");
// 2026-11-30: start-up JS has a ceiling (test_startup_bundle_single_page.js). Both editors' code loads only when a file
// opens: editor-bar.js first, then file-editor.js, in the lazy group "editor".
const group = (lazy.editor || []).map((u) => u.split("?")[0]);
check("editor-bar.js then file-editor.js form the lazy group 'editor'",
  group.join(",") === "/static/editor-bar.js,/static/file-editor.js", group.join(","));
check("neither is a start-up <script>", !/<script src="\/static\/(editor-bar|file-editor)\.js/.test(HTML));
check("the group is among the first of the background load",
  /UU_TIEN = \["congviec", "teams", "nhiemvu", "editor"/.test(read("dashboard/nap-cham.js")));
check("note editor waits for it before drawing", /if \(!window\.JavisEditorBar && window\.JavisNapCham\) \{ try \{ await window\.JavisNapCham\.cho\("editor"\); \}/.test(CON));
// Every caller checks window.JavisEditFile / JavisFileEditor.openPdf at press time: stand-ins answer until the group ran.
const NC = read("dashboard/nap-cham.js");
check("stand-ins for JavisEditFile and JavisFileEditor.openPdf wait for the group, then call the real one",
  /var editFile = function \(rel\) \{ cho\("editor"\)\.then\(function \(\) \{ if \(window\.JavisEditFile !== editFile\) window\.JavisEditFile\(rel\); \}\); \};/.test(NC)
  && /if \(window\.JavisFileEditor !== fileEditor\) window\.JavisFileEditor\.openPdf\(url, name\);/.test(NC));
check("file-editor.js replaces them when it runs", /window\.JavisEditFile = open;/.test(FE) && /window\.JavisFileEditor = \{ open: open, close: close, openPdf: openPdf \};/.test(FE));

// ---- 8. Every key the bar uses exists in both dictionaries ----
const used = new Set();
for (const src of [EB, CON, FE]) for (const m of src.matchAll(/\b(?:t|tw|window\.t)\("((?:ebar|ecmd|cs\.ne_count)[a-z0-9_.]*)"/g)) used.add(m[1]);
const missing = [...used].filter((k) => typeof vi[k] !== "string" || typeof en[k] !== "string");
check("i18n vi+en has every ebar/ecmd key the bar uses (" + used.size + ")", used.size > 10 && missing.length === 0, missing.join(", "));
check("no long dash in the new texts", ![...used].some((k) => /[\u2013\u2014]/.test(vi[k] + en[k])));

console.log("");
if (fails.length) { console.log("FAIL - test_editor_bar: " + fails.length + ": " + fails.join(", ")); process.exit(1); }
console.log("OK - test_editor_bar: all pass");
