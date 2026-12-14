// The Javis Gate card of the Apps page (#1726; 2026-12-14: it shows the starred brain instead of a selector).
// Pure helpers of dashboard/gate-brain.js, plus where the card is mounted, loaded, styled and translated.
//   node tests/js/test_gate_brain.js
const fs = require("fs");
const path = require("path");
const assert = require("assert");

const ROOT = path.join(__dirname, "..", "..");
const G = require(path.join(ROOT, "dashboard", "gate-brain.js"));
const read = (p) => fs.readFileSync(path.join(ROOT, p), "utf8");
const VI = JSON.parse(read("dashboard/i18n/vi.json"));
const EN = JSON.parse(read("dashboard/i18n/en.json"));

let fails = 0;
function check(name, fn) {
  try { fn(); console.log("ok   " + name); } catch (e) { fails++; console.log("FAIL " + name + "  [" + e.message + "]"); }
}

const tr = (k) => k;
const H = { tr: tr, ic: (n, o) => "<i " + n + (o && o.cls ? " " + o.cls : "") + ">", infoBtn: () => '<button class="info-i"></button>',
            infoBody: (h) => '<div class="info-body" hidden>' + h + "</div>" };

const html = G.cardHtml({ ok: true, installed: true, page: "/ext/javis-gate/", brain: { folder: "ca-nhan", name: "Cá Nhân" } }, H);
check("the card is a Apps page card named Javis Gate", () => {
  assert.ok(html.includes('class="prov-card conn-card gate-card"'));
  assert.ok(html.includes(">Javis Gate<"));
});
check("it says where the Gate writes: the starred brain, by the name the owner sees, with the star", () => {
  assert.ok(/gate\.writes_to<\/span><span class="gate-brain-name"><i star ic-fill><span>Cá Nhân<\/span><\/span>/.test(html), html);
});
check("no brain selector any more (2026-12-14: the star is the one switch)", () => {
  assert.ok(!html.includes("<select") && !html.includes("<option"));
  assert.ok(!html.includes("data-gate-msg"));
});
check("the explanation sits behind (i)", () => {
  assert.ok(html.includes('<button class="info-i"></button>'));
  assert.ok(/<div class="info-body" hidden>gate\.brain_info<\/div>/.test(html));
});
check("no starred brain on disk: the card says the brain used last, without a star", () => {
  const h = G.cardHtml({ installed: true, brain: null }, H);
  assert.ok(h.includes('<span class="gate-brain-name off">gate.brain_none</span>') && !h.includes("<i star"));
});
check("names are escaped", () => {
  const h = G.cardHtml({ brain: { folder: "x", name: "<b>bad</b>" } }, H);
  assert.ok(!h.includes("<b>bad</b>") && h.includes("&lt;b&gt;bad&lt;/b&gt;"));
});
check("the Gate page link shows only when the server gives one", () => {
  assert.ok(html.includes('href="/ext/javis-gate/"') && html.includes('target="_blank"'));
  assert.ok(!G.cardHtml({ brain: null }, H).includes("gate-open"));
});

// 2026-12-14: the Models page moved from console.js to console-models.js and the Apps page to console-apps.js (lazy groups "models" and "apps").
const CON = read("dashboard/console-apps.js");
const IDX = read("dashboard/index.html");
const CSS = read("dashboard/console.css");
const SRC = read("dashboard/gate-brain.js");
check("the Apps page has a spot for the card and mounts it", () => {
  assert.ok(CON.includes('id="mcpGate"'));
  assert.ok(CON.includes('window.JavisGateBrain.mount(document.getElementById("mcpGate"))'));
});
check("the Connected tab search hides the card unless it matches", () => {
  assert.ok(/getElementById\("mcpGate"\)[\s\S]{0,200}gate\.textContent\.toLowerCase\(\)\.includes\(q\)/.test(CON));
});
check("loaded with the Apps page's lazy group", () => {
  const blk = /<script id="javis-lazy" type="application\/json">([\s\S]*?)<\/script>/.exec(IDX);
  const lazy = JSON.parse(blk[1]);
  assert.ok((lazy.packs || []).some(u => u.startsWith("/static/gate-brain.js?v=")));
});
check("the card reads the Gate endpoint and saves nothing", () => {
  assert.ok(SRC.includes('"/gate/brains"') && !SRC.includes("/gate/default-brain") && !SRC.includes('method: "POST"'));
  assert.ok(SRC.includes("installed"), "no card without the Javis Gate package");
});
check("phone: 16px text, the brain name wraps instead of overflowing", () => {
  assert.ok(/\.gate-brain-row \{[^}]*flex-wrap: wrap;[^}]*font-size: 16px;/.test(CSS));
  assert.ok(/\.gate-brain-name > span \{ overflow-wrap: anywhere; \}/.test(CSS));
});
check("every key exists in both dictionaries, and the selector's keys are gone", () => {
  ["gate.card_desc", "gate.writes_to", "gate.brain_none", "gate.brain_info", "gate.open_page"].forEach(k => assert.ok(VI[k] && EN[k], k));
  ["gate.brain_label", "gate.brain_last", "gate.brain_gone", "gate.saved", "gate.err_save"].forEach(k => assert.ok(!(k in VI) && !(k in EN), k));
  assert.ok(/starred/.test(EN["gate.brain_info"]) && /ngôi sao/.test(VI["gate.brain_info"]));
});
check("no em or en dash in the card's code and text", () => {
  const bad = /[\u2013\u2014]/;
  assert.ok(!bad.test(SRC));
  Object.keys(EN).filter(k => k.startsWith("gate.")).forEach(k => assert.ok(!bad.test(EN[k]) && !bad.test(VI[k]), k));
});

if (fails) { console.log(fails + " failed"); process.exit(1); }
console.log("all ok");
