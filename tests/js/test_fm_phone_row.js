/* Files page on a phone: one toolbar line, and a row is the file's name with one "more" button (owner, 2026-12-14).

       node tests/js/test_fm_phone_row.js

   Two things were wrong at 390 px. The seven toolbar buttons wrapped over three ragged lines, so with the search box
   and the path the list began half way down the screen. And a row held its icon, name, size and four buttons on one
   line: the buttons took all of it and the name was left 0 px wide. A first fix opened the row's buttons as a second
   line under the row; the owner found that just as cluttered, a second toolbar under the first.

   Now, on a phone only: the toolbar is one line (Up, the path, "+" for new things, "more" for the rest) and a row is
   its name with the size under it and one "more" button. Every "more" button opens the Vault tree's own menu, built
   from the hidden buttons before it, so a menu item does exactly what its button does. A computer keeps every button
   where it was. */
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

// 1. The markup: each group of buttons is followed by its "more" button.
const rowFn = js.slice(js.indexOf("    function row(it) {"), js.indexOf("    function moTrongTrang("));
const searchFn = js.slice(js.indexOf("    function searchRow(it) {"), js.indexOf("    function row(it) {"));
check("a file row ends with its buttons, then the more button", /<span class="fm-row-act">\$\{acts\}<\/span>\$\{more\}`;/.test(rowFn), rowFn.slice(-1300, -900));
check("a search result does too", /<\/button><\/span>\$\{more\}`;/.test(searchFn));
check("the more button has a name for a screen reader",
  /const more = `<button class="s-btn-ghost fm-more" aria-label="\$\{window\.t\("cs\.vt_more"\)\}">/.test(js));
const bar = js.slice(js.indexOf('<div class="fm-actions">'), js.indexOf('<div id="fmFix">'));
const groups = bar.split('<span class="fm-grp">').slice(1);
check("the toolbar has two groups", groups.length === 2, groups.length);
check("new things are in the first group, under a + button",
  /id="fmNewDir"/.test(groups[0]) && /id="fmNewFile"/.test(groups[0]) && /id="fmUpload"/.test(groups[0])
  && /<\/span><button class="s-btn-ghost fm-more" aria-label="\$\{window\.t\("ws\.new_item"\)\}">\+<\/button>/.test(groups[0]), groups[0]);
check("the rest is in the second group, under the more button",
  /id="fmHome"/.test(groups[1]) && /id="fmZipCur"/.test(groups[1]) && /id="fmRefresh"/.test(groups[1]) && /<\/span>\$\{more\}/.test(groups[1]), groups[1]);
check("Up stays outside the groups, always one tap away", /id="fmUp"/.test(bar.split('<span class="fm-grp">')[0]));
check("Refresh carries a word for its menu item", /id="fmRefresh">↻<i> \$\{window\.t\("store\.refresh"\)\}<\/i>/.test(bar));
for (const lang of ["vi", "en"]) {
  const d = JSON.parse(read("dashboard/i18n/" + lang + ".json"));
  check("the labels are in the " + lang + " dictionary", !!d["cs.vt_more"] && !!d["ws.new_item"] && !!d["store.refresh"]);
}

// 2. One handler on the page turns the buttons before a "more" button into a menu.
const hStart = js.indexOf("    const FM_ICON = {"), hEnd = js.indexOf('    const searchInput = el.querySelector("#fmSearch")');
const handler = js.slice(hStart, hEnd);
check("there is one handler for every more button", hStart > 0 && /el\.firstChild\.onclick = \(e\) => \{/.test(handler), handler.slice(0, 200));
{
  const made = [];
  const btn = (o) => Object.assign({ id: "", dataset: {}, clicks: 0, classList: { contains: (c) => (o.cls || "") === c }, click() { this.clicks++; } }, o);
  const buttons = [
    btn({ dataset: { act: "view" }, textContent: "Xem" }),
    btn({ dataset: { act: "ren" }, textContent: "Đổi tên" }),
    btn({ dataset: { act: "dl" }, textContent: "⤓ Tải" }),
    btn({ dataset: { act: "del" }, textContent: "Xoá", cls: "danger" }),
  ];
  const tool = [btn({ id: "fmNewDir", textContent: "+ Thư mục" }), btn({ textContent: "⤒ Tải lên" }), btn({ id: "fmRefresh", textContent: "↻ Làm mới" })];
  const moreOf = (list) => ({ previousElementSibling: { querySelectorAll: (sel) => (sel === "button,label" ? list : []) } });
  const el = { firstChild: {} };
  new Function("el", "_vtMenu", handler)(el, (b, items) => made.push({ b, items }));
  const rowMore = moreOf(buttons);
  el.firstChild.onclick({ target: { closest: (sel) => (sel === ".fm-more" ? rowMore : null) } });
  const items = (made[0] || {}).items || [];
  check("a tap on a row's more button opens the menu at that button", made.length === 1 && made[0].b === rowMore);
  check("the menu lists the row's buttons in their order", items.map(i => i.label).join("|") === "Xem|Đổi tên|Tải|Xoá", items.map(i => i.label).join("|"));
  check("each item has its icon", items.map(i => i.icon).join("|") === "eye|pencil|download|trash-2", items.map(i => i.icon).join("|"));
  check("Delete is the red one", items.map(i => !!i.danger).join("") === "falsefalsefalsetrue");
  items[1].run();
  check("an item presses the button it stands for", buttons[1].clicks === 1 && buttons[0].clicks === 0);
  el.firstChild.onclick({ target: { closest: (sel) => (sel === ".fm-more" ? moreOf(tool) : null) } });
  const t = (made[1] || {}).items || [];
  check("a toolbar group opens the same way, the leading sign dropped from the label",
    t.map(i => i.label).join("|") === "Thư mục|Tải lên|Làm mới", t.map(i => i.label).join("|"));
  check("the upload label, which has no id, gets the upload icon", t.map(i => i.icon).join("|") === "folder-plus|file-up|refresh-cw", t.map(i => i.icon).join("|"));
  el.firstChild.onclick({ target: { closest: () => null } });
  check("a tap anywhere else opens nothing", made.length === 2);
}
const vendored = read("dashboard/vendor/lucide-icons.js");
const iconNames = [...new Set([...(handler.match(/: "([a-z0-9-]+)"/g) || []).map(s => s.slice(3, -1)), "file-up"])];
check("every menu icon is one the app ships", iconNames.length >= 10 && iconNames.every(n => vendored.includes('"' + n + '"')),
  iconNames.filter(n => !vendored.includes('"' + n + '"')).join(","));
check("the path line scrolls to the folder you are in", /crumbEl\.scrollLeft = 9e9;/.test(js) && /crumbEl\.classList\.toggle\("cut", crumbEl\.scrollLeft > 0\)/.test(js));

// 3. The stylesheet: a computer keeps the old toolbar and rows.
check("the more buttons are hidden outside the phone layout", /\n\.fm-more, \.fm-page #fmRefresh i \{ display: none; \}/.test(css));
check("the groups are plain wrappers on a computer", /\n\.fm-grp \{ display: contents; \}/.test(css));
check("and the seven buttons keep their old order there", /\.fm-page #fmUp \{ order: -2; \}/.test(css) && /\.fm-page #fmHome \{ order: -1; \}/.test(css));

// 4. The phone layout.
const phone = (css.match(/@media \(max-width: 700px\) \{\n  \.fm-page \.fm-search-tools \{[\s\S]*?\n\}\n/) || [""])[0];
check("there is a phone block for the Files page", phone.length > 0);
check("the toolbar is one line", /\.fm-page \.fm-bar \{ flex-wrap: nowrap;/.test(phone) && /\.fm-page \.fm-actions \{ display: contents; \}/.test(phone), phone);
check("the grouped buttons and the row buttons are hidden there", /\.fm-page \.fm-grp, \.fm-page \.fm-row-act, \.fm-page \.fm-search-kind \{ display: none; \}/.test(phone), phone);
check("the path stays on one line and scrolls", /\.fm-page \.fm-crumb \{ min-width: 0; white-space: nowrap; overflow-x: auto;/.test(phone), phone);
check("every more button is a finger-sized target", /\.fm-page \.fm-more \{ display: inline-flex;[^}]*min-width: 44px; min-height: 44px;/.test(phone), phone);
check("a row is icon, name over size, more button", /\.fm-page \.fm-row \{ display: grid; grid-template-columns: auto minmax\(0, 1fr\) 44px;/.test(phone)
  && /\.fm-page \.fm-size \{ grid-column: 2; grid-row: 2;/.test(phone), phone);
check("the name may wrap to two lines instead of being cut to nothing",
  /\.fm-page \.fm-name \{[^}]*white-space: normal;[^}]*-webkit-line-clamp: 2;/.test(phone), phone);
check("the menu's items are finger-sized on a phone", /\.vt-create-menu button \{ min-height: 44px; \}/.test(phone));

// 5. These styles live in the stylesheet, not in the script's injected styles (start-up JS budget).
check("console.js no longer injects the row, path and search styles",
  !js.includes(".fm-row-act button{") && !js.includes(".fm-bar{display:flex") && !js.includes(".fm-search-tools{display:flex"));
check("console.css has them", /\n\.fm-row-act \{ display: flex; gap: 5px; opacity: \.6;/.test(css) && /\n\.fm-bar \{ display: flex;/.test(css)
  && /\n\.fm-search-tools \{ display: flex;/.test(css));

console.log(fails ? "\n" + fails + " FAILED" : "\nALL PASS");
process.exit(fails ? 1 : 0);
