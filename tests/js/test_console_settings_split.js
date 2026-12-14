/* The Settings pages live in their own file, loaded only when one of them is opened (2026-12-13).
   console.js was 798 KB of start-up code; the Settings page with its Voice, Mascot, Usage and Updates tabs was 87 KB of
   it that most visits never draw. This pins the split: the file is lazy, the router waits for it, every helper the file
   takes from console.js is really handed over, and the shared state that changes is never copied. */
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const ROOT = path.join(__dirname, "..", "..");
const read = (p) => fs.readFileSync(path.join(ROOT, p), "utf8");
let fails = 0;
const check = (name, ok, detail) => { console.log((ok ? "ok   " : "FAIL ") + name + (ok || !detail ? "" : "  " + detail)); if (!ok) fails++; };

const html = read("dashboard/index.html"), con = read("dashboard/console.js"), set = read("dashboard/console-settings.js");

// ---- loading ----
check("the file loads with the lazy group \"settings\", not when the app opens",
  /"settings": \[\s*"\/static\/console-settings\.js\?v=\d+"\s*\]/.test(html) && !/<script src="\/static\/console-settings\.js/.test(html));
const map = (con.match(/const NHOM_TRANG = \{([\s\S]*?)\};/) || [])[1] || "";
check("the four pages it draws wait for that group",
  /settings: \["settings"\]/.test(map) && /pet: \["settings"\]/.test(map) && /logs: \["settings"\]/.test(map)
  && /usage: \["usage", "settings"\]/.test(map));
check("the router hands those pages to the file, and says so when it is missing",
  /const CS = window\.JavisConsoleSettings;/.test(con) && /CS\.renderSettingsPage\(el\)/.test(con) && /CS\.renderPetPage\(el\)/.test(con)
  && /CS\.renderLogs\(el\)/.test(con) && /CS\.renderUsage\(el\)/.test(con)
  && /if \(!CS\) \{ el\.innerHTML = placeholder\(id, window\.t\("cs\.mod_not_ready", \{ ten: "console-settings\.js" \}\)\); return; \}/.test(con));

// ---- the code really left console.js ----
const gone = ["renderSettingsPage", "renderSettings", "renderVoiceCard", "renderTfaRow", "renderPetPage", "renderPetCard",
  "renderThemeBox", "themeNowText", "renderLogs", "wireUpdateManager", "renderUsage", "_injectUsageCss", "_injectChangelogCss"];
const defines = (src, name) => new RegExp("\\n  (?:async )?function " + name + "\\(").test(src);
check("console.js no longer defines the Settings pages", gone.every((n) => !defines(con, n)), gone.filter((n) => defines(con, n)).join(", "));
check("console-settings.js defines every one of them", gone.every((n) => defines(set, n)), gone.filter((n) => !defines(set, n)).join(", "));

// ---- the kit ----
const taken = ((set.match(/const \{([\s\S]*?)\} = K;/) || [])[1] || "").split(",").map((x) => x.trim()).filter(Boolean);
const kitBody = (con.match(/window\.JavisConsoleKit = \{([\s\S]*?)\n  \};/) || [])[1] || "";
// 2026-12-14: the kit also carries accessors (get x() / set x(v)) for the Models and Apps files; they are not helper names.
const given = kitBody.split("\n").map((l) => l.replace(/\/\/.*$/, "")).join(" ").replace(/(?:get|set) \w+\([^)]*\) \{[^}]*\}/g, "")
  .replace(/\([^)]*\) => \{[^}]*\}|\([^)]*\) => [A-Za-z_]+/g, "").split(",").map((x) => x.trim().replace(/:.*$/, "")).filter(Boolean);
check("the file takes its helpers from the kit, and the kit hands over every one", taken.length >= 20 && taken.every((n) => given.includes(n)),
  taken.filter((n) => !given.includes(n)).join(", "));
check("every helper in the kit is a name console.js still defines",
  given.filter((n) => !["renderGen", "setSettings", "setGraphEnabled"].includes(n))
    .every((n) => new RegExp("(?:function " + n + "\\(|(?:const|let) " + n + " =)").test(con)));
check("state that changes goes through the kit's functions, never a copy",
  /renderGen: \(\) => _renderGen,/.test(kitBody) && /setSettings: \(v\) => \{ _settings = v; \},/.test(kitBody)
  && /setGraphEnabled: \(v\) => \{ graphEnabled = v; \},/.test(kitBody)
  && !/\b_renderGen\b|\b_settings\b|\bgraphEnabled\b/.test(set) && (set.match(/K\.renderGen\(\)/g) || []).length >= 10);
check("the kit is set before the app boots, so a page file always finds it",
  con.indexOf("window.JavisConsoleKit = {") > 0 && con.indexOf("window.JavisConsoleKit = {") < con.lastIndexOf("if (window.Alpine && Alpine.version) boot();"));

// ---- the file runs against a kit and registers its four pages ----
const kit = { renderGen: () => 0, setSettings() {}, setGraphEnabled() {} };
for (const n of taken) kit[n] = /^[A-Z_]+$/.test(n) ? "" : () => "";
const heard = [];
const win = { JavisConsoleKit: kit, t: (k) => k, addEventListener: (name) => heard.push(name) };
const ctx = vm.createContext({ window: win, document: {}, ic: () => "", t: (k) => k, console, setTimeout, clearTimeout, Map, Promise });
let threw = "";
try { vm.runInContext(set, ctx); } catch (e) { threw = String(e); }
const CS = win.JavisConsoleSettings || {};
check("loaded against the kit it registers the four pages and nothing throws", !threw
  && ["renderSettingsPage", "renderPetPage", "renderUsage", "renderLogs"].every((n) => typeof CS[n] === "function"), threw);
// The only thing the file does on load besides defining functions: it listens for theme changes to redraw the theme box,
// which exists only on the Settings page this same file draws. Nothing the start-up needs.
check("on load it only starts listening for theme changes", heard.join(",") === "javis-theme-change", heard.join(","));

if (fails) { console.log("\n" + fails + " FAILED"); process.exit(1); }
console.log("\nALL PASS");
