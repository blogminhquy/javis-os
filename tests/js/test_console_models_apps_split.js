/* The Models page and the Apps page live in their own files, loaded only when one of them is opened (2026-12-14).

       node tests/js/test_console_models_apps_split.js

   console.js was 696 KB of start-up code, and 277 KB of it was these two pages, which most visits never draw: the
   Models page alone (every provider card, the plan sign-ins, the model picker, Ollama) was a third of the file. This
   pins the split: the files are lazy, the router waits for them, every helper they take from console.js is really handed
   over, the values that change are never copied, and what other pages use (postJson, the connection dialog) stayed. */
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const ROOT = path.join(__dirname, "..", "..");
const read = (p) => fs.readFileSync(path.join(ROOT, p), "utf8");
let fails = 0;
const check = (name, ok, detail) => { console.log((ok ? "ok   " : "FAIL ") + name + (ok || !detail ? "" : "  " + detail)); if (!ok) fails++; };

const html = read("dashboard/index.html"), con = read("dashboard/console.js");
const models = read("dashboard/console-models.js"), apps = read("dashboard/console-apps.js");

// ---- loading ----
const block = (html.match(/<script id="javis-lazy" type="application\/json">([\s\S]*?)<\/script>/) || [])[1] || "{}";
const lazy = JSON.parse(block);
const names = (block.match(/^ "[\w-]+": \[/gm) || []).map((x) => x.trim());
// JSON.parse keeps the last of two equal names without a word, so a group added twice silently drops the files of the
// first one. That happened while this split was written: the Models page lost its presets and its CLI updates.
check("no lazy group is named twice", names.length === Object.keys(lazy).length && new Set(names).size === names.length,
  names.filter((n, i) => names.indexOf(n) !== i).join(", "));
const group = (g) => (lazy[g] || []).map((u) => u.slice(8).split("?")[0]);
// 2026-12-22: and after the place a plugin draws AI accounts for staff on a card (ai-share-slot.css/js).
check("console-models.js loads with the lazy group \"models\", after the helper files of that page",
  group("models").join() === "provider-presets.js,cli-updates.js,ai-share-slot.css,ai-share-slot.js,models-order.js,models-panel.css,models-panel.js,console-models.js",
  group("models").join());
check("console-apps.js is the lazy group \"apps\"", group("apps").join() === "console-apps.js", group("apps").join());
check("neither loads when the app opens", !/<script[^>]*console-(models|apps)\.js/.test(html));
const map = (con.match(/const NHOM_TRANG = \{([\s\S]*?)\};/) || [])[1] || "";
check("the two pages wait for their group", /models: \["models"\]/.test(map) && /mcp: \["packs", "apps"\]/.test(map), map);
check("the router hands the pages to the files, and says so when one is missing",
  /const P = id === "models" \? window\.JavisConsoleModels : window\.JavisConsoleApps;/.test(con)
  && /return id === "models" \? P\.renderModels\(el\) : P\.renderConnect\(el\);/.test(con)
  && /if \(!P\) \{ el\.innerHTML = placeholder\(id, window\.t\("cs\.mod_not_ready", \{ ten: id === "models" \? "console-models\.js" : "console-apps\.js" \}\)\); return; \}/.test(con));

// ---- the code really left console.js ----
const defines = (src, name) => new RegExp("\\n  (?:async )?function " + name + "\\(").test(src);
const M = ["renderModels", "renderModelsCloudTab", "renderModelsLocalTab", "refreshClaudeCard", "claudeTokenBox", "startClaudeToken",
  "startOauthLogin", "startOauthBrowser", "openModelPicker", "disconnectCard", "bindOrderCards", "olDrawConnected"];
const A = ["renderConnect", "catalogCard", "openAddFlow", "openApikeyFlow", "openQrFlow", "openOauthFlow", "openAccountMenu",
  "openPurgeModal", "openMcpForm", "refreshConnHealth", "openOauthPaste"];
check("console.js no longer defines the Models page", M.every((n) => !defines(con, n)), M.filter((n) => defines(con, n)).join(", "));
check("console-models.js defines every part of it", M.every((n) => defines(models, n)), M.filter((n) => !defines(models, n)).join(", "));
check("console.js no longer defines the Apps page", A.every((n) => !defines(con, n)), A.filter((n) => defines(con, n)).join(", "));
check("console-apps.js defines every part of it", A.every((n) => defines(apps, n)), A.filter((n) => !defines(apps, n)).join(", "));
check("neither page's code is in the other file", M.every((n) => !defines(apps, n)) && A.every((n) => !defines(models, n)));

// ---- what other pages use stayed in the start-up file ----
const STAY = ["postJson", "closeConnModal", "connModal", "mHead"];
check("postJson and the connection dialog stay in console.js", STAY.every((n) => defines(con, n) && !defines(apps, n) && !defines(models, n)),
  STAY.filter((n) => !defines(con, n)).join(", "));
// backup-link.js, github-connect.js, messenger-connect.js and oauth-paste.js open this dialog from their own pages.
check("the dialog is shared from the start, not only once the Apps page was opened",
  /\n  window\.JavisConnModal = \{ open: connModal, head: mHead, close: closeConnModal \};/.test(con));
check("closing the dialog still stops a waiting QR sign-in",
  /\n  let _connPoll = null;\n  let _qrCancel = null;/.test(con)
  && /if \(_connPoll\) \{ clearInterval\(_connPoll\); _connPoll = null; \}/.test(con)
  && /if \(_qrCancel\) \{ const stop = _qrCancel; _qrCancel = null; try \{ stop\(\); \} catch \(e\) \{\} \}/.test(con));

// ---- the kit ----
const kitBody = (con.match(/window\.JavisConsoleKit = \{([\s\S]*?)\n  \};/) || [])[1] || "";
const given = kitBody.split("\n").map((l) => l.replace(/\/\/.*$/, "")).join(" ").replace(/(?:get|set) \w+\([^)]*\) \{[^}]*\}/g, "")
  .replace(/\([^)]*\) => \{[^}]*\}|\([^)]*\) => [A-Za-z_]+/g, "").split(",").map((x) => x.trim().replace(/:.*$/, "")).filter(Boolean);
const takes = (src) => ((src.match(/const \{([\s\S]*?)\} = K;/) || [])[1] || "").split(",").map((x) => x.trim()).filter(Boolean);
for (const [file, src] of [["console-models.js", models], ["console-apps.js", apps]]) {
  const taken = takes(src);
  check(file + " takes its helpers from the kit, and the kit hands over every one", taken.length >= 10 && taken.every((n) => given.includes(n)),
    taken.filter((n) => !given.includes(n)).join(", "));
  const body = src.slice(src.indexOf("} = K;"));
  check(file + " uses every helper it takes", taken.every((n) => new RegExp("\\b" + n.replace(/\$/g, "\\$") + "\\b").test(body)),
    taken.filter((n) => !new RegExp("\\b" + n + "\\b").test(body)).join(", "));
  check(file + " defines none of them again", taken.every((n) => !new RegExp("\\n  (?:(?:async )?function " + n + "\\(|(?:const|let) " + n + " =)").test(body)));
}
check("every name the kit hands over is one console.js still defines",
  given.filter((n) => !["renderGen", "setSettings", "setGraphEnabled"].includes(n))
    .every((n) => new RegExp("(?:function " + n + "\\(|(?:const|let) " + n + " =)").test(con)),
  given.filter((n) => !new RegExp("(?:function " + n + "\\(|(?:const|let) " + n + " =)").test(con)).join(", "));
const appsCode = apps.slice(apps.indexOf("} = K;"));      // without the file's opening note, which names the accessors
check("values that change go through the kit's accessors, never a copy",
  /get connPoll\(\) \{ return _connPoll; \}, set connPoll\(v\) \{ _connPoll = v; \},/.test(kitBody)
  && /get qrCancel\(\) \{ return _qrCancel; \}, set qrCancel\(v\) \{ _qrCancel = v; \},/.test(kitBody)
  && /set plView\(v\) \{ _plView = v; \},/.test(kitBody)
  && !/(?<![.\w])(_connPoll|_qrCancel|_plView|_settings|_renderGen)\b/.test(apps + models)
  && (appsCode.match(/K\.connPoll/g) || []).length === 5 && (appsCode.match(/K\.qrCancel/g) || []).length === 3
  && /K\.plView = "machine";/.test(apps));
check("the QR sign-in hands its timer and its cancel to the dialog",
  /K\.qrCancel = \(\) => postJson\(base \+ "\/cancel", \{ sid: r\.sid \}\);/.test(apps) && /K\.connPoll = setInterval\(async \(\) => \{/.test(apps)
  && (apps.match(/clearInterval\(K\.connPoll\); K\.connPoll = null; K\.qrCancel = null;/g) || []).length === 2);

// ---- the first-run setup borrows the two sign-in flows ----
check("the first-run setup loads the Models file before it starts a sign-in",
  /return _goiNhom\("models", \(\) => window\.JavisConsoleModels\.startOauthLogin\(panel, complete\)\);/.test(con)
  && /return _goiNhom\("models", \(\) => window\.JavisConsoleModels\.startClaudeToken\(panel, panel, "signin", "", complete\)\);/.test(con));

// ---- each file runs against a kit and registers its page ----
function load(src) {
  const kit = { connPoll: null, qrCancel: null };
  for (const n of takes(src)) kit[n] = /^[A-Z_]+$/.test(n) && n !== "LOC" ? "" : () => "";
  kit.VIEW_META = {};
  const did = [];
  const win = { JavisConsoleKit: kit, t: (k) => k, addEventListener: (n) => did.push("listen " + n), fetch: (u) => { did.push("fetch " + u); return Promise.resolve({ json: () => ({}) }); } };
  const doc = { addEventListener: (n) => did.push("listen " + n), getElementById: () => null, querySelector: () => null, createElement: () => ({ style: {} }) };
  const ctx = vm.createContext({ window: win, document: doc, ic: () => "", t: (k) => k, fetch: win.fetch, console, setTimeout, clearTimeout, setInterval, clearInterval, Map, Set, Promise, globalThis: win });
  let threw = "";
  try { vm.runInContext(src, ctx); } catch (e) { threw = String(e); }
  return { win, did, threw };
}
const lm = load(models), la = load(apps);
const CM = lm.win.JavisConsoleModels || {}, CA = la.win.JavisConsoleApps || {};
check("console-models.js registers the page and the two sign-in flows, and nothing throws", !lm.threw
  && ["renderModels", "startOauthLogin", "startClaudeToken"].every((n) => typeof CM[n] === "function") && Object.keys(CM).length === 3, lm.threw);
check("console-apps.js registers the page, and nothing throws", !la.threw && typeof CA.renderConnect === "function" && Object.keys(CA).length === 1, la.threw);
check("loading either file only defines things: no request, no listener", lm.did.length === 0 && la.did.length === 0, lm.did.concat(la.did).join(", "));
check("neither file sets the shared dialog on load (console.js owns it)", !lm.win.JavisConnModal && !la.win.JavisConnModal);

if (fails) { console.log("\n" + fails + " FAILED"); process.exit(1); }
console.log("\nALL PASS");
