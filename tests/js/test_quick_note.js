/* Quick note box (dashboard/quick-note.js) and its rail entry.

       node tests/js/test_quick_note.js

   Guards:
   - every string the box shows comes from the qnote.* keys, present in both i18n files, so the box follows the language;
   - the rail entry "quick_note" sits in the Connections group, takes its label from qnote.rail and is a launcher,
     not a page;
   - a save reads the notes file first and writes nothing when the read fails for any reason but a 404, so earlier
     notes are never wiped;
   - the box is the lazy group "quicknote" (not start-up code) and the first click loads it. */
const fs = require("fs");
const path = require("path");

const ROOT = path.join(__dirname, "..", "..");
const D = (f) => fs.readFileSync(path.join(ROOT, "dashboard", f), "utf8");
const QN = D("quick-note.js");
const CON = D("console.js");
const HTML = D("index.html");
const VI = JSON.parse(D("i18n/vi.json"));
const EN = JSON.parse(D("i18n/en.json"));

let fails = 0;
function check(name, cond) {
  console.log((cond ? "ok   " : "FAIL ") + name);
  if (!cond) fails++;
}

const code = QN.replace(/\/\*[\s\S]*?\*\//g, "");
const used = Array.from(new Set(Array.from(code.matchAll(/\bt\("([a-z_]+)"/g), (m) => m[1])));
check("the box uses qnote keys", used.length >= 10);
check("every key it uses is in vi.json and en.json",
  used.every((k) => typeof VI["qnote." + k] === "string" && typeof EN["qnote." + k] === "string"));
check("the rail label key is in both files", typeof VI["qnote.rail"] === "string" && typeof EN["qnote.rail"] === "string");
check("no Vietnamese text is written into the code", !/[À-ỹđĐ]/.test(code.replace(/"[^"\n]*"\s*:/g, "")));

check("the rail entry takes its label from qnote.rail",
  /id: "quick_note"[^\n]*get label\(\) \{ return t\("qnote\.rail"\); \}/.test(CON));
check("the rail entry is a launcher that toggles the box", /launch\(\) \{\s*if \(window\.JavisQuickNote\) window\.JavisQuickNote\.toggle\(\);/.test(CON));
check("it joins the Connections group from its own line", /RAIL_GROUPS\.find\(g => g\.id === "ket_noi"\)[^\n]*\.ids\.push\("quick_note"\)/.test(CON));
check("the group lines themselves stay as the release ships them", !/id: "ket_noi"[^\n]*ids: \[[^\]]*"quick_note"/.test(CON));
check("a launcher is never opened as a page", /RAIL_BY_ID\[id\]\.launch\) return ""/.test(CON));

check("only a 404 counts as no file yet", /r\.status === 404\) current = header\(\)/.test(code));
check("any other failed read stops before writing", /if \(!r\.ok \|\| d\.error \|\| d\.content == null\) throw new Error\("read"\)/.test(code)
  && code.indexOf('throw new Error("read")') < code.indexOf('"/files/write"'));

const lazy = JSON.parse((HTML.match(/<script id="javis-lazy" type="application\/json">([\s\S]*?)<\/script>/) || [])[1] || "{}");
check("the box is the lazy group quicknote", (lazy.quicknote || []).some((u) => u.startsWith("/static/quick-note.js")));
check("the box is not start-up code", !/<script src="\/static\/quick-note\.js/.test(HTML));
check("the first click loads the group, then opens the box",
  /JavisNapCham\.goi\("quicknote", \(\) => window\.JavisQuickNote && window\.JavisQuickNote\.toggle\(\)\)/.test(CON));

if (fails) { console.error(fails + " check(s) failed"); process.exit(1); }
console.log("ALL PASS");
