/* Only Javis's own sign-in boxes are password fields, and each sits in a form of its own (2026-12-06).

       node tests/js/test_password_fields.js

   Chrome's password manager treats every input that is not inside a <form> as ONE form. The dashboard had no form at
   all, two boxes marked autocomplete="username" (the sign-in box and the setup wizard's), and two dozen API key and
   token boxes typed as passwords. Chrome then ignored both username markers (it trusts one only when there is
   exactly one), took the visible text box nearest a password field for the username, and offered the saved Javis
   password on search boxes. Accepting it also filled the Javis password into API key boxes.

   The fix this file pins:
   1. A key or token box is masked text: type="text" plus data-secret, masked by style.css. Never type="password".
   2. The only type="password" boxes are Javis's own sign-in boxes (ALLOWED below), and each one sits inside a
      <form class="cred-form" onsubmit="return false">, so a password manager keeps them apart from the rest of the page.
   3. Every autocomplete="username" box is inside such a form too, so the page-wide group has no username marker.
   4. .cred-form is display: contents, so wrapping changes no layout. */
const fs = require("fs");
const path = require("path");

const ROOT = path.resolve(__dirname, "..", "..");
const DASH = path.join(ROOT, "dashboard");
const read = (...p) => fs.readFileSync(path.join(ROOT, ...p), "utf8");

const fails = [];
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || extra === undefined ? "" : "  -> " + extra));
  if (!cond) fails.push(name);
}

// Javis's own sign-in boxes: the sign-in screen, the setup wizard, the settings block, the Account page, 2FA off.
const ALLOWED = ["authPass", "wzPass", "wzPass2", "setAuthCur", "setAuthPass", "setAuthPass2",
                 "acCur", "acPass", "acPass2", "tfaPw"];

const files = fs.readdirSync(DASH).filter(f => /\.(js|html)$/.test(f) && !/\.min\./.test(f));
const stray = [];
const found = new Set();
for (const f of files) {
  const src = fs.readFileSync(path.join(DASH, f), "utf8");
  const re = /type=\\?"password\\?"/g;
  let m;
  while ((m = re.exec(src))) {
    const lineStart = src.lastIndexOf("\n", m.index) + 1;
    const line = src.slice(lineStart, src.indexOf("\n", m.index));
    if (/^\s*(\/\/|\/\*|\*)/.test(line)) continue;            // a comment that names the old way
    const tagStart = src.lastIndexOf("<input", m.index);
    const tag = src.slice(tagStart, src.indexOf(">", m.index) + 1);
    const id = (tag.match(/id="([A-Za-z0-9]+)"/) || [])[1];
    if (id && ALLOWED.includes(id)) found.add(id);
    else stray.push(f + ": " + line.trim().slice(0, 140));
  }
  // A ternary such as type="${secret ? "password" : "text"}" brings the old way back for a key box.
  if (/["']password["']\s*:\s*["']text["']/.test(src)) stray.push(f + ": password/text ternary");
}
check("no key or token box is typed as a password (use data-secret)", stray.length === 0, stray.join(" | "));
check("every sign-in box is still a password field", ALLOWED.every(id => found.has(id)),
      ALLOWED.filter(id => !found.has(id)).join(", "));

// Each allowed box, and every username box, sits between <form class="cred-form" ...> and </form>.
function inCredForm(src, at) {
  const open = src.lastIndexOf('<form class="cred-form"', at);
  if (open < 0) return false;
  const close = src.indexOf("</form>", open);
  return close > at;
}
// 2026-12-14: the Models page moved from console.js to console-models.js and the Apps page to console-apps.js (lazy groups "models" and "apps").
const SOURCES = { "index.html": read("dashboard", "index.html"), "console.js": [read("dashboard", "console.js"), read("dashboard", "console-models.js"), read("dashboard", "console-apps.js")].join("\n") };
for (const id of ALLOWED) {
  const where = Object.keys(SOURCES).find(k => SOURCES[k].includes('id="' + id + '"'));
  check(`#${id} sits in a cred-form`, !!where && inCredForm(SOURCES[where], SOURCES[where].indexOf('id="' + id + '"')));
}
for (const [name, src] of Object.entries(SOURCES)) {
  const re = /autocomplete="username"/g;
  let m, bad = 0;
  while ((m = re.exec(src))) if (!inCredForm(src, m.index)) bad++;
  check(`${name}: every autocomplete="username" box sits in a cred-form`, bad === 0, bad);
  const forms = src.match(/<form class="cred-form"[^>]*>/g) || [];
  check(`${name}: every cred-form cancels its own submit`, forms.length > 0 && forms.every(f => /onsubmit="return false"/.test(f)));
}

const css = read("dashboard", "style.css");
check("style.css: .cred-form is display: contents", /\.cred-form\s*\{\s*display:\s*contents;\s*\}/.test(css));
check("style.css: data-secret boxes are masked until revealed",
      /input\[data-secret\]:not\(\[data-secret="shown"\]\)\s*\{\s*-webkit-text-security:\s*disc;/.test(css));

const consoleJs = SOURCES["console.js"];
check("console.js: SECRET_ATTRS is masked text", /const SECRET_ATTRS = 'type="text" data-secret /.test(consoleJs));
check("console.js: the eye button reveals through data-secret, not the type",
      (consoleJs.match(/dataset\.secret = v\.dataset\.secret === "shown" \? "" : "shown"/g) || []).length === 2);

// A masked box stays masked whatever its type, so showing one means data-secret="shown". Setting `.type = "text"` on
// it changes nothing and leaves the owner copying dots (the generated webhook secret in conversations.js).
const showsByType = files.filter(f => /\b(n|v|inp|box)\.type = "text"/.test(read("dashboard", f)));
check("no code shows a masked box by setting its type", showsByType.length === 0, showsByType.join(", "));

if (fails.length) {
  console.log(`\n${fails.length} check(s) failed`);
  process.exit(1);
}
console.log("\nall ok");
