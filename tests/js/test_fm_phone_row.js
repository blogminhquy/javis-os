/* Files page on a phone: the file's name has the row, the buttons wait behind one button (owner, 2026-12-14).

       node tests/js/test_fm_phone_row.js

   A file row held its icon, name, size and four buttons on one line. At 390 px the buttons took all of it and the
   name was left 0 px wide: a list of sizes and buttons with no names. On a phone the name now has the row (two lines
   at most) and the buttons open as a second line when the "more" button is tapped. A computer keeps the old row. */
const fs = require("fs");
const path = require("path");
const ROOT = path.join(__dirname, "../..");
const read = (rel) => fs.readFileSync(path.join(ROOT, rel), "utf8");

let fails = 0;
function check(name, ok, extra) {
  console.log((ok ? "ok   " : "FAIL ") + name + (!ok && extra !== undefined ? "  [" + String(extra).slice(0, 300) + "]" : ""));
  if (!ok) fails++;
}

const js = read("dashboard/console.js");
const css = read("dashboard/console.css");

// 1. Both kinds of row carry the button, right before their buttons.
const rowFn = js.slice(js.indexOf("    function row(it) {"), js.indexOf("    function moTrongTrang("));
const searchFn = js.slice(js.indexOf("    function searchRow(it) {"), js.indexOf("    function row(it) {"));
check("a file row has the more button before its buttons", /\$\{more\(\)\}\s*<span class="fm-row-act">/.test(rowFn), rowFn.slice(-900, -500));
check("a search result has it too", /\$\{more\(\)\}\s*<span class="fm-row-act">/.test(searchFn));
check("the button has a name for a screen reader and starts closed",
  /const more = \(\) => `<button class="fm-more" aria-expanded="false" aria-label="\$\{window\.t\("cs\.vt_more"\)\}">/.test(js));
for (const lang of ["vi", "en"]) check("its label is in the " + lang + " dictionary", !!JSON.parse(read("dashboard/i18n/" + lang + ".json"))["cs.vt_more"]);

// 2. One handler on the list opens and closes a row, and says so.
const handler = (js.match(/listEl\.onclick = \(e\) => \{[^\n]*\n/) || [""])[0];
check("one click handler on the list serves every row", /e\.target\.closest\("\.fm-more"\)/.test(handler), handler);
check("it toggles the row and reports the state", /setAttribute\("aria-expanded", b\.parentNode\.classList\.toggle\("acts-on"\)\)/.test(handler), handler);
// Run it against a small stand-in for the DOM.
{
  const row = { on: false, classList: { toggle() { row.on = !row.on; return row.on; } } };
  const btn = { parentNode: row, attrs: {}, setAttribute(k, v) { this.attrs[k] = String(v); } };
  const listEl = {};
  new Function("listEl", handler)(listEl);
  listEl.onclick({ target: { closest: (sel) => (sel === ".fm-more" ? btn : null) } });
  check("a tap opens the row", row.on === true && btn.attrs["aria-expanded"] === "true", JSON.stringify(btn.attrs));
  listEl.onclick({ target: { closest: (sel) => (sel === ".fm-more" ? btn : null) } });
  check("a second tap folds it", row.on === false && btn.attrs["aria-expanded"] === "false", JSON.stringify(btn.attrs));
  let threw = false;
  try { listEl.onclick({ target: { closest: () => null } }); } catch (e) { threw = true; }
  check("a tap elsewhere in the list does nothing", !threw && row.on === false);
}

// 3. The stylesheet: hidden on a computer, the phone layout under 700 px.
check("the more button is hidden outside the phone layout", /\n\.fm-more \{ display: none; \}/.test(css));
const phone = (css.match(/@media \(max-width: 700px\) \{\n  \.fm-page \.fm-row \{[\s\S]*?\n\}\n/) || [""])[0];
check("there is a phone block for the Files rows", phone.length > 0);
check("the buttons are folded away on a phone", /\.fm-page \.fm-row-act \{ display: none;/.test(phone), phone);
check("and take a full line under the row when opened",
  /\.fm-page \.fm-row \{ flex-wrap: wrap;/.test(phone) && /\.fm-row-act \{ display: none; flex: 1 0 100%;/.test(phone)
  && /\.fm-page \.fm-row\.acts-on \.fm-row-act \{ display: flex; \}/.test(phone), phone);
check("the name may wrap to two lines instead of being cut to nothing",
  /\.fm-page \.fm-name \{ white-space: normal;[^}]*-webkit-line-clamp: 2;/.test(phone), phone);
check("the more button is a finger-sized target", /\.fm-page \.fm-more \{[^}]*min-width: 44px; min-height: 44px;/.test(phone), phone);
check("so are the opened buttons", /\.fm-page \.fm-row-act button \{[^}]*min-height: 44px;/.test(phone), phone);
check("Delete is red where there is no hover to warn", /\.fm-page \.fm-row-act button\.danger \{ color: var\(--red\); \}/.test(phone));

// 4. The row button styles live in the stylesheet, not in the script's injected styles (start-up JS budget).
check("console.js no longer injects the row button styles", !/\.fm-row-act\s*\{?\s*display:flex/.test(js) && !js.includes(".fm-row-act button{"));
check("console.css has them", /\n\.fm-row-act \{ display: flex; gap: 5px; opacity: \.6;/.test(css));

console.log(fails ? "\n" + fails + " FAILED" : "\nALL PASS");
process.exit(fails ? 1 : 0);
