/* Welcome wizard order (2026-12-14): language and timezone come first, then the account; the code help has copy buttons.

       node tests/js/test_wizard_order.js

The account step and the help for its activation code read in the language picked on step 1, so step 1 must be the
profile, with language and timezone at its top. Before the account exists a public server saves nothing through
/settings, so step 1 goes with the account form (JavisSetup.profile() into /auth/setup).
*/
"use strict";
const fs = require("fs");
const path = require("path");
const D = path.join(__dirname, "..", "..", "dashboard");
const html = fs.readFileSync(path.join(D, "index.html"), "utf8");
const app = fs.readFileSync(path.join(D, "app.js"), "latin1");
const setup = fs.readFileSync(path.join(D, "setup.js"), "utf8");
const vi = require(path.join(D, "i18n", "vi.json")), en = require(path.join(D, "i18n", "en.json"));
let fails = 0;
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || extra === undefined ? "" : "  " + extra));
  if (!cond) fails++;
}

const wz = (html.match(/<div class="modal-overlay" id="setupWizard">[\s\S]*?<div class="modal-overlay" id="authOverlay">/) || [""])[0];
check("the wizard is found", !!wz);
const steps = [...wz.matchAll(/<button data-step="(\d)"><b>\d<\/b><span data-i18n="setup\.(\w+)">/g)].map(m => m[2]);
check("steps read profile, account, AI, finish", steps.join(",") === "profile,account,ai,finish", steps.join(","));
const sections = [...wz.matchAll(/<section( hidden)?>\s*<h1 tabindex="-1"><span data-i18n="setup\.(\w+)">/g)];
check("the profile section comes first and is the one shown", sections[0] && sections[0][2] === "profile" && !sections[0][1]);
check("the account section is second and hidden at first", sections[1] && sections[1][2] === "create" && !!sections[1][1]);
const first = wz.slice(wz.indexOf("<section>"), wz.indexOf("<section hidden>"));
check("language and timezone sit above the names",
  first.indexOf('id="wzLang"') > 0 && first.indexOf('id="wzTz"') > 0 && first.indexOf('id="wzLang"') < first.indexOf('id="wzNick"'));
check("back from the AI step and Edit on the summary open the profile, step 1",
  /<button class="back" data-step="1">/.test(wz) && /id="wzPrefs"><\/small><\/span><button class="link" data-step="1">/.test(wz));

check("the account form sends step 1 with it", /profile = window\.JavisSetup && window\.JavisSetup\.profile \? JSON\.stringify\(window\.JavisSetup\.profile\(\)\)/.test(app)
  && /onboarding: "1", profile \}/.test(app));
check("setup.js exposes profile()", /window\.JavisSetup = \{ open, close, profile \};/.test(setup));
check("picking a language turns the page at once", /el\("Lang"\)\.onchange = \(\) => \{[\s\S]*?JavisI18n\.setLang\(el\("Lang"\)\.value\)/.test(setup));
check("the account step cannot be reopened once the account exists",
  /i \+ 1 === ACCOUNT && accountMade\(\)/.test(setup) && /next === ACCOUNT && accountMade\(\)/.test(setup));
check("a wizard left on the old profile step (2) resumes on step 1", /info\.setup_step === ACCOUNT \? 1 : info\.setup_step/.test(setup));

// ---- the activation code help ----
const remote = (wz.match(/<div id="wzRemote">[\s\S]*?\n        <\/div>/) || [""])[0];
check("the help names the log line the server prints", remote.includes("JAVIS ACTIVATION CODE") || /JAVIS ACTIVATION CODE/.test(vi["setup.way_logs_how"]));
const cmds = remote.match(/<div class="cmd"><code>[^<]+<\/code><button type="button" class="copy"/g) || [];
check("every command has a copy button", cmds.length === 3, String(cmds.length));
check("copy works on plain http through JavisActs.copy", /window\.JavisActs\.copy\(text\)/.test(setup));
const server = fs.readFileSync(path.join(D, "..", "server", "admin_setup.py"), "utf8");
check("the label in the help is the one the server prints", /LOG_LABEL = "JAVIS ACTIVATION CODE"/.test(server));
["setup.code_title", "setup.copy", "setup.way_logs", "setup.way_logs_how", "setup.way_logs_panel", "setup.way_new",
  "setup.way_new_how", "setup.way_no_docker", "setup.expiry"].forEach(k => check("key " + k + " in vi and en", !!vi[k] && !!en[k]));
const dash = String.fromCharCode(0x2014), nd = String.fromCharCode(0x2013);
check("no em or en dash in the new text", !Object.keys(vi).filter(k => k.startsWith("setup.")).some(k =>
  (vi[k] + en[k]).includes(dash) || (vi[k] + en[k]).includes(nd)));
if (fails) { console.log("\nFAIL - test_wizard_order: " + fails); process.exit(1); }
console.log("\nOK - test_wizard_order: all pass");
