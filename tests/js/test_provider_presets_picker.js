/* Provider picker on the two gateway cards of the Models page (dashboard/provider-presets.js, 29/11/2026).

       node tests/js/test_provider_presets_picker.js

   The picker lives in its own file in the lazy group "models", so the code loaded when the app opens stays under its
   ceiling (test_startup_bundle_single_page.js). What this pins:
     - the group exists and holds the file, and the file is not a start-up <script>;
     - console-models.js mounts it through JavisNapCham.goi once the cloud tab is drawn (the page never waits for it);
     - the select it builds groups monthly plans apart from pay as you go, escapes server text, and every key it
       shows exists in both dictionaries. */
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..", "..");
const D = (f) => fs.readFileSync(path.join(ROOT, "dashboard", f), "utf8");
const fails = [];
const check = (name, cond, them) => {
  console.log((cond ? "ok   " : "FAIL ") + name + (!cond && them !== undefined ? "  [" + JSON.stringify(them) + "]" : ""));
  if (!cond) fails.push(name);
};

const html = D("index.html");
const lazy = JSON.parse((html.match(/<script id="javis-lazy" type="application\/json">([\s\S]*?)<\/script>/) || [])[1] || "{}");
const group = (lazy.models || []).map(u => u.slice(8).split("?")[0]);
check("the lazy group \"models\" holds provider-presets.js", group.includes("provider-presets.js"), group);
check("provider-presets.js is not loaded when the app opens", !/<script[^>]+provider-presets\.js/.test(html));

// 2026-12-14: the Models page moved from console.js to console-models.js and the Apps page to console-apps.js (lazy groups "models" and "apps").
const con = D("console-models.js");
check("console-models.js mounts the picker after drawing the cloud tab",
  /JavisNapCham\.goi\("models", \(\) => JavisPresets\.mount\(el, providers\)\);/.test(con));

const src = D("provider-presets.js");
const sandbox = { window: { t: (k, v) => k + (v && v.host ? ":" + v.host : ""), ic: () => "" }, URL };
vm.runInNewContext(src, sandbox);
const P = sandbox.window.JavisPresets;
check("the file exposes mount and picker", P && typeof P.mount === "function" && typeof P.picker === "function");
const out = P.picker([
  { id: "a", name: "Plan <A>", plan: true, base: "https://a.example/v1", console: "https://a.example" },
  { id: "b", name: "Paid \"B\"", plan: false, base: "https://b.example/v1", console: "https://b.example" },
]);
check("monthly plans and pay as you go are two groups",
  /<optgroup label="models\.preset_plan"><option value="a">/.test(out) && /<optgroup label="models\.preset_paid"><option value="b">/.test(out), out);
check("the first choice is \"another provider\" with an empty value", /<option value="">models\.preset_custom<\/option>/.test(out), out);
check("server text is escaped", out.includes("Plan &lt;A&gt;") && out.includes("Paid &quot;B&quot;") && !out.includes("<A>"), out);
check("no group is drawn when it has no seller", !/preset_plan/.test(P.picker([{ id: "b", name: "B", plan: false }])));

const VI = JSON.parse(D(path.join("i18n", "vi.json")));
const EN = JSON.parse(D(path.join("i18n", "en.json")));
const keys = [...new Set((src.match(/t\("(models\.[\w.]+)"/g) || []).map(s => s.slice(3, -1)))];
check("the file uses the preset keys", keys.length >= 5, keys);
check("every key is in vi.json", keys.every(k => VI[k]), keys.filter(k => !VI[k]));
check("every key is in en.json", keys.every(k => EN[k]), keys.filter(k => !EN[k]));
check("no em or en dash in the file", !/[–—]/.test(src));

if (fails.length) { console.log("\nFAILED (" + fails.length + ")"); process.exit(1); }
console.log("\nALL PASS");
