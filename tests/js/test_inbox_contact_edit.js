// Phone and email of a customer chat on two lines of the Info panel, each edited in place (2026-11-30).
//
//   node tests/js/test_inbox_contact_edit.js
const fs = require("fs");
const path = require("path");
const ROOT = path.join(__dirname, "..", "..");
const read = (f) => fs.readFileSync(path.join(ROOT, f), "utf8");
const CV = read("dashboard/conversations.js");
const CSS = read("dashboard/inbox-v5.css");
const vi = JSON.parse(read("dashboard/i18n/vi.json"));
const en = JSON.parse(read("dashboard/i18n/en.json"));

let fails = 0;
function check(name, ok, extra) {
  console.log((ok ? "ok   " : "FAIL ") + name + (!ok && extra ? "  [" + extra + "]" : ""));
  if (!ok) fails++;
}
const fn = (src, head) => { const i = src.indexOf(head); return i < 0 ? "" : src.slice(i, src.indexOf("\n  }\n", i) + 4); };
const line = fn(CV, "  function contactLine(c, f, value) {");
check("two lines, phone then email, instead of one contact line",
  /contactLine\(c, "phone", phone\) : ""\) \+\s*\(c\.chat_type !== "group" \|\| email \? contactLine\(c, "email", email\)/.test(CV) &&
  !/ib\.i_no_contact/.test(CV));
check("the phone keeps its icon, the email is marked with @", /f === "phone" \? ic\("phone"\) : '<span class="ib-at" aria-hidden="true">@<\/span>'/.test(line));
check("each line has its pencil, named for screen readers", /ib-ct-edit" title="' \+ esc\(lbl\) \+ '" aria-label="' \+ esc\(lbl\)/.test(line) &&
  /ic\("pencil"\)/.test(line));
check("the pencil turns the value into a box right there (tel / email keyboards)", /class="ib-ct-in" type="' \+ \(f === "phone" \? "tel" : "email"\)/.test(line));
const wire = fn(CV, "  function wireContact(p, c, focusAt) {");
check("Enter saves, Escape puts it back, leaving the box saves",
  /e\.key === "Enter" && !e\.isComposing\) \{ e\.preventDefault\(\); saveContact\(c\.id\); \}/.test(wire) &&
  /e\.key === "Escape"\) \{ e\.preventDefault\(\); _ctEdit = null; paintInfo\(\); \}/.test(wire) && /inp\.onblur = /.test(wire));
const save = fn(CV, "  async function saveContact(id) {");
check("saving posts the one field to /contact", /"\/conversations\/" \+ id \+ "\/contact", \{ method: "POST", body: fd\(\{ field: ed\.f, value:/.test(save));
check("a refused value keeps the box open with what was typed", /ed\.busy = false;\s*toast\(e\.message\);/.test(save));
check("what is typed survives the panel's redraws and is dropped when another chat opens",
  /_noteEdit = null; _ctEdit = null;/.test(CV) && /c\.contact \|\| "", c\.email \|\| ""/.test(CV) && /inp\.value = _ctEdit\.text;/.test(wire));
check("the @ mark and the box are styled", /\.ib-at \{/.test(CSS) && /\.ib-ct-in \{/.test(CSS) && /\.ib-ct-edit, \.ib-ct-ok \{/.test(CSS));
check("every new label in both languages",
  ["ib.i_no_phone", "ib.i_no_email", "ib.i_phone_edit", "ib.i_email_edit", "ib.i_phone_ph", "ib.i_email_ph", "ib.t_phone", "ib.t_email"]
    .every((k) => vi[k] && en[k]));

console.log();
if (fails) { console.log("FAIL - test_inbox_contact_edit: " + fails); process.exit(1); }
console.log("OK - test_inbox_contact_edit: all pass");
