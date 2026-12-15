/* "Ask AI to clean up" on the Resources page (resources.js).

       node tests/js/test_resources_ask_ai.js

   2026-12-15 (owner): when the disk fills up, a button opens the chat with a cleanup request for the main model. The
   request is a prompt, so it is English (one version for every language) and asks for the reply in the interface
   language. It is typed into the box, never sent, and never replaces a draft. */
const fs = require("fs");
const path = require("path");
const ROOT = path.join(__dirname, "../..");
const read = (rel) => fs.readFileSync(path.join(ROOT, rel), "utf8");

let fails = 0;
function check(name, ok) { console.log((ok ? "ok   " : "FAIL ") + name); if (!ok) fails++; }

const res = read("dashboard/resources.js");
const a = res.indexOf("const GROUP_EN"), z = res.indexOf("function mount(", a);
const helpers = res.slice(a, z);

check("the Storage card offers it next to Clean up", /button\("cleanup"[^\n]*\n\s*\$\{button\("askai",tr\("ask_ai"\),"sparkles"\)\}/.test(res));
check("the Clean up dialog offers it too, with a one-line hint", /tr\("ask_ai_hint"\)[^\n]*button\("askai",tr\("ask_ai"\),"sparkles"\)/.test(res));
check("pressing it closes the dialog and asks in chat with the live disk figures and what was measured",
  /action==="askai" && live\) \{ dialog\.close\(\); askInChat\(cleanupPrompt\(live, usage\)\); \}/.test(res));

// Run the two helpers against a fake page.
const nav = [];
const input = { value: "", offsetParent: {}, dispatchEvent() {}, focus() {}, setSelectionRange() {} };
global.window = { JavisI18n: { locale: () => "vi-VN" }, Alpine: { store: () => ({ go: (id) => nav.push(id) }) } };
global.document = { getElementById: (id) => (id === "chatInput" ? input : null) };
const bytes = new Function("value", "locale", res.slice(res.indexOf("function bytes(") + "function bytes(value, locale) {".length,
  res.indexOf("\n  }", res.indexOf("function bytes(")))
  .replace(/fmt\(value, locale\)/, "value.toLocaleString(locale || 'vi-VN', {maximumFractionDigits: 1})")
  .replace(/tr\("unavailable"\)/, '"?"'));
const api = new Function("bytes", "window", "document", helpers + "; return { cleanupPrompt, askInChat };")(bytes, global.window, global.document);
const disk = { used: 90 * 2 ** 30, disk: 100 * 2 ** 30, free: 10 * 2 ** 30 };
const prompt = api.cleanupPrompt(disk);
check("the prompt is English with English number format", /^The disk of the machine running Javis is 90% full: 90 GB used of 100 GB, 10 GB free\./.test(prompt)
  && !/[àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ]/i.test(prompt));
check("it asks before deleting anything beyond caches, temp files and old logs", /without asking/.test(prompt) && /wait for my answer/.test(prompt));
check("it asks for the reply in the interface language", /Reply in Vietnamese\.$/.test(prompt));
const withUsage = api.cleanupPrompt(disk, { groups: [{ id: "docker", size: 5 * 2 ** 30, reclaimable: 2 ** 30 },
  { id: "logs", size: 2 * 2 ** 30, old: 2 ** 30 }, { id: "brain", size: 2 ** 30 }] });
check("with a measurement, the request lists it in English",
  /\nJavis measured: Docker 5 GB \(1 GB unused\), Javis logs 2 GB \(1 GB older than 14 days\), Brains 1 GB\.\n1\. /.test(withUsage));
check("without one, it does not", !/Javis measured/.test(prompt));
check("no long dash anywhere", !/[–—]/.test(helpers));
api.askInChat("hello");
check("it opens the chat and types the request", nav.join() === "chat" && input.value === "hello");
api.askInChat("again");
check("a draft is kept, the request goes after it", input.value === "hello\n\nagain");
check("it never sends", !/\.click\(\)|requestSubmit|sendMessage|\/chat/.test(helpers));

const vi = JSON.parse(read("dashboard/i18n/vi.json")), en = JSON.parse(read("dashboard/i18n/en.json"));
check("its wording is in both languages, the hint short enough to stand outside an (i)",
  ["res.ask_ai", "res.ask_ai_hint"].every((k) => vi[k] && en[k]) && vi["res.ask_ai_hint"].length <= 100 && en["res.ask_ai_hint"].length <= 110);

if (fails) { console.log(`\n${fails} FAILED`); process.exit(1); }
console.log("\nPASS");
