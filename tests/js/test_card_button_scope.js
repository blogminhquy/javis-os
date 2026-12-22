/* A card button acts only where an answer is shown (2026-12-22).

       node tests/js/test_card_button_scope.js

   Markdown is drawn by the same code in the chat, in file editors, in a skill's preview and in a customer's thread, so
   a card can appear in text nobody wrote for the owner. A press sends its words as the owner's own message: allowed in
   an answer (.msg-javis) or in a page that registered its own sender, a no-op anywhere else. Also: the sign-in guard of
   the Apps page. */
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const D = (f) => fs.readFileSync(path.join(__dirname, "..", "..", "dashboard", f), "utf8");

let fails = 0;
const check = (name, ok, more) => { console.log((ok ? "ok   " : "FAIL ") + name + (!ok && more ? "  [" + more + "]" : "")); if (!ok) fails++; };

let click = null;
const sent = [];
const win = { JavisSend: (t) => sent.push(t) };
vm.runInNewContext(D("chat-card.js"), { window: win, console,
  document: { addEventListener: (ev, fn) => { if (ev === "click") click = fn; } } });

function button(parentClass) {
  const row = { querySelectorAll: () => [b] };
  const b = { disabled: false, parentNode: row, picked: false,
    classList: { add: () => { b.picked = true; } },
    getAttribute: () => "Approve draft A",
    closest: (sel) => (sel === ".jv-card-btn" ? b : sel.split(",").some((s) => s.trim() === parentClass) ? {} : null) };
  return b;
}
const press = (b) => click({ target: b, preventDefault() {} });

let b = button(".msg-javis");
press(b);
check("in an answer the press sends the reply", sent.length === 1 && sent[0] === "Approve draft A" && b.disabled && b.picked);
sent.length = 0;
for (const where of [".ne-wys", ".sk-prev", ".ht-msg", ".ag-text", ""]) {
  b = button(where);
  press(b);
  check("outside an answer (" + (where || "no parent") + ") nothing is sent and the button stays as it was",
    sent.length === 0 && !b.disabled && !b.picked);
}
const own = [];
b = button(".tm-text");
const off = win.JavisCard.onSend({ contains: (x) => x === b }, (t) => own.push(t));
press(b);
check("a page with its own sender still gets the press", own.length === 1 && sent.length === 0 && b.disabled);
off();

const m = D("console-apps.js").match(/function webSignIn\(r\) \{[\s\S]*?\n  \}/);
check("the Apps page has its sign-in guard", !!m);
if (m) {
  const guard = vm.runInNewContext("(" + m[0] + ")", { window: { t: (k) => k }, String });
  const ok = { ok: true, url: "https://login.example/a?b=1" };
  check("a web address passes unchanged", guard(ok) === ok && guard({ ok: true, url: "http://127.0.0.1:9/x" }).ok);
  for (const url of ["javascript:void(0)", " javascript:void(0)", "data:text/html,x", "//login.example"]) {
    const r = guard({ ok: true, url });
    check("refused with an error to show: " + JSON.stringify(url), r.ok === false && !r.url && !!r.error);
  }
  const err = { ok: false, error: "x" };
  check("an error answer passes unchanged", guard(err) === err && guard(null) === null);
}

if (fails) { console.log("\n" + fails + " FAILED"); process.exit(1); }
console.log("\nPASS");
