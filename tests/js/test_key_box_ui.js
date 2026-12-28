// The box that asks for a private key while Javis codes (2026-12-28, dashboard/key-box.js), and where it is wired in.
//   node tests/js/test_key_box_ui.js
const fs = require("fs");
const path = require("path");
const assert = require("assert");

const ROOT = path.join(__dirname, "..", "..");
const read = (p) => fs.readFileSync(path.join(ROOT, p), "utf8");
const K = require(path.join(ROOT, "dashboard", "key-box.js"));
const VI = JSON.parse(read("dashboard/i18n/vi.json"));
const EN = JSON.parse(read("dashboard/i18n/en.json"));
const SRC = read("dashboard/key-box.js"), APP = read("dashboard/app.js"), APPS = read("dashboard/console-apps.js");
const INDEX = read("dashboard/index.html"), CSS = read("dashboard/key-box.css");

let fails = 0;
function check(name, fn) {
  try { fn(); console.log("ok   " + name); } catch (e) { fails++; console.log("FAIL " + name + "  [" + e.message + "]"); }
}

const ask = { id: "ka_1", session_id: "s1", names: ["A_KEY", "B_KEY"], have: [], why: "to <deploy>" };

check("a box belongs to the chat that asked for it", () => {
  assert.strictEqual(K.askFor([ask], "s1"), ask);
  assert.strictEqual(K.askFor([ask], "s2"), null);
  assert.strictEqual(K.askFor([ask], null), null);
});
check("an empty line is not sent", () => {
  assert.deepStrictEqual(K.filled([{ name: "A_KEY", value: " x1 " }, { name: "B_KEY", value: "  " }]), { A_KEY: "x1" });
});
check("the message that goes into the chat holds names only and says what is still missing", () => {
  assert.strictEqual(K.savedMessage(ask, ["A_KEY", "B_KEY"]), VI["kb.msg_saved"].replace("{names}", "A_KEY, B_KEY"));
  assert.ok(/A_KEY/.test(K.savedMessage(ask, ["A_KEY"])) && /B_KEY/.test(K.savedMessage(ask, ["A_KEY"])));
  assert.ok(!/B_KEY/.test(K.savedMessage(Object.assign({}, ask, { have: ["B_KEY"] }), ["A_KEY"])));
});
check("the box: one masked line per key, the reason escaped, no password field", () => {
  const html = K.boxHtml(ask);
  assert.strictEqual((html.match(/data-secret autocomplete="off"/g) || []).length, 2);
  assert.ok(html.includes("to &lt;deploy&gt;") && !html.includes('type="password"'));
  assert.ok(html.includes('role="dialog"') && html.includes(VI["kb.only_name"]));
});
check("a key that is saved already says so, so a new value is a choice", () => {
  assert.ok(K.boxHtml(Object.assign({}, ask, { have: ["B_KEY"] })).includes(VI["kb.has"]));
  assert.ok(!K.boxHtml(ask).includes(VI["kb.has"]));
});
check("the list never draws a value, and deleting names the connections that stop", () => {
  const key = { name: "SHOP", ok: true, used_by: ["Shop"], updated_at: 1, value: "secret-value" };
  const html = K.cardHtml({ keys: [key], open: { name: "SHOP", mode: "delete" } });
  assert.ok(!html.includes("secret-value"));
  assert.ok(html.includes(VI["kb.del_used"].replace("{list}", "Shop")) && html.includes('data-kb="delete-yes"'));
  assert.ok(!K.cardHtml({ keys: [key] }).includes("delete-yes"));     // asked first, never on the first press
});
check("a key this machine can no longer decrypt asks for a new value", () => {
  assert.strictEqual(K.keySub({ name: "X", ok: false }), VI["kb.unreadable"]);
});
check("fields are emptied when the box closes, and nothing is written to the browser's storage", () => {
  assert.ok(/wipe\(wrap\);\s*wrap\.remove\(\)/.test(SRC));
  assert.ok(!/localStorage|sessionStorage|indexedDB|console\./.test(SRC));
});
check("the draft in the composer survives the message that says the key is there", () => {
  assert.ok(/if \(!waiting\) window\.JavisChatApi\.send\(said\);/.test(SRC) && /input\.value = waiting \? \(said \+ "\\n" \+ draft\)\.trim\(\) : draft;/.test(SRC));
});
check("wired in: the socket frame, the lazy group, the Apps page card and its search", () => {
  assert.ok(APP.includes('if (data.key_box) window.JavisNapCham.goi("keybox"'));
  const lazy = JSON.parse(/<script id="javis-lazy" type="application\/json">([\s\S]*?)<\/script>/.exec(INDEX)[1]).keybox.join(" ");
  assert.ok(/key-box\.css/.test(lazy) && /key-box\.js/.test(lazy) && !/<script src="\/static\/key-box/.test(INDEX));
  assert.ok(APPS.includes('id="mcpKeys"') && /const keys = document\.getElementById\("mcpKeys"\)/.test(APPS));
});
check("text is 16px where it is typed, and every tap area is at least 40px", () => {
  assert.ok(/\.kb-in \{[^}]*font-size: 16px/.test(CSS));
  assert.ok(/\.kb-act \{[^}]*width: 44px; height: 44px/.test(CSS) && /\.kb-bar-x \{[^}]*width: 40px; height: 40px/.test(CSS));
});
check("both languages have every string", () => {
  const keys = [...new Set(SRC.match(/"kb\.[a-z_]+"/g).map((k) => k.slice(1, -1)))];
  assert.ok(keys.length > 25);
  keys.forEach((k) => assert.ok(VI[k] && EN[k], k));
});

console.log(fails ? "\n" + fails + " failed" : "\nall ok");
process.exit(fails ? 1 : 0);
