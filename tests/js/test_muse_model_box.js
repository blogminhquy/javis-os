// Muse card: a box for model names the gateway does not list (#1945 follow-up).
//   node tests/js/test_muse_model_box.js
// The gateway may serve a model it leaves off /v1/models (muse-wonder-1.0). The card's gateway sheet takes such
// names, filled with the saved ones, sends them with the address and key, and asks the model list again.
const fs = require("fs");
const path = require("path");
const assert = require("assert");

const ROOT = path.join(__dirname, "..", "..");
// 2026-12-14: the Models page moved from console.js to console-models.js and the Apps page to console-apps.js (lazy groups "models" and "apps").
const src = fs.readFileSync(path.join(ROOT, "dashboard", "console-models.js"), "utf8");
const vi = JSON.parse(fs.readFileSync(path.join(ROOT, "dashboard", "i18n", "vi.json"), "utf8"));
const en = JSON.parse(fs.readFileSync(path.join(ROOT, "dashboard", "i18n", "en.json"), "utf8"));

let fails = 0;
function check(name, fn) {
  try { fn(); console.log("ok   " + name); } catch (e) { fails++; console.log("FAIL " + name + "  [" + e.message + "]"); }
}

const sheet = src.slice(src.indexOf("const museGwSheet"), src.indexOf("const museCookieSheet"));
check("the gateway sheet has a model box and sends it", () => {
  assert.ok(/f: "models"/.test(sheet), "no models field in museGwSheet");
  assert.ok(sheet.includes('cardOf("muse").muse_models'), "box not filled from the saved names");
  assert.ok(/models: v\("models"\)/.test(sheet), "gateway save does not send models");
});
check("after saving, the model list is asked again so the names show at once", () => {
  assert.ok(sheet.includes("forgetModelLists()") && sheet.includes("/provider/models?provider=muse&refresh=1"));
});
check("placeholder text in both languages, no long dashes", () => {
  for (const d of [vi, en]) {
    const s = d["models.muse_models_ph"];
    assert.ok(s && s.includes("muse-wonder-1.0"), "missing or without an example");
    assert.ok(!/[\u2013\u2014]/.test(s), "long dash in placeholder");
  }
});

if (fails) { console.log(`FAIL - ${fails} check(s) failed`); process.exit(1); }
console.log("all ok");
