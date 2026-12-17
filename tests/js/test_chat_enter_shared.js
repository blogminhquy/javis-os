// Enter in the Team chat follows the main chat's rules (one helper, JavisActs.enterSends in chat-acts.js): an IME
// composition never sends, a touch screen keeps Enter as a new line (Send button sends), a computer sends on Enter and
// Shift+Enter is a new line.
//
//     node tests/js/test_chat_enter_shared.js
"use strict";
const fs = require("fs");
const path = require("path");
const D = path.join(__dirname, "..", "..", "dashboard");
const A = require(path.join(D, "chat-acts.js"));
const teamsJs = fs.readFileSync(path.join(D, "teams.js"), "utf8");
let fails = 0;
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || !extra ? "" : "  " + extra));
  if (!cond) fails++;
}

const touch = { matchMedia: (q) => ({ matches: q === "(pointer: coarse)" }) };
const mouse = { matchMedia: () => ({ matches: false }) };
const broken = { matchMedia: () => { throw new Error("old browser"); } };
const key = (o) => Object.assign({ key: "Enter", shiftKey: false, keyCode: 13, isComposing: false }, o);

check("computer: Enter sends", A.enterSends(key(), false, mouse) === true);
check("computer: Shift+Enter is a new line", A.enterSends(key({ shiftKey: true }), false, mouse) === false);
check("phone: Enter is a new line", A.enterSends(key(), false, touch) === false);
check("IME: isComposing, keyCode 229 and our own flag never send",
  A.enterSends(key({ isComposing: true }), false, mouse) === false && A.enterSends(key({ keyCode: 229 }), false, mouse) === false
  && A.enterSends(key(), true, mouse) === false);
check("another key never sends", A.enterSends(key({ key: "a" }), false, mouse) === false);
check("matchMedia missing or throwing counts as a computer", A.enterSends(key(), false, broken) === true
  && A.enterSends(key(), false, {}) === true);

// Issue #2486: an iPad with a hardware keyboard still reports pointer: coarse. Enter sends there when a keyboard or
// trackpad is attached AND no on-screen keyboard is up; a phone's on-screen keyboard keeps Enter as a new line.
function tablet(o) {
  o = Object.assign({ fine: false, h: 1000, w: 820 }, o);
  return { innerWidth: o.w, visualViewport: { height: o.h, scale: 1 },
    matchMedia: (q) => ({ matches: q === "(pointer: coarse)" || (o.fine && q === "(any-pointer: fine)") }) };
}
A._resetKeyboard();
check("ctrl/cmd+Enter sends on a phone too", A.enterSends(key({ ctrlKey: true }), false, touch) === true
  && A.enterSends(key({ metaKey: true }), false, touch) === true);
check("ctrl/cmd+Enter still waits for an IME composition", A.enterSends(key({ metaKey: true, isComposing: true }), false, touch) === false
  && A.enterSends(key({ ctrlKey: true }), true, mouse) === false);
check("Shift+Enter stays a new line even with a keyboard attached",
  A.enterSends(key({ shiftKey: true }), false, tablet({ fine: true })) === false);
A.noteViewport(tablet({ h: 1000 }));
check("iPad with a Magic Keyboard (trackpad = any-pointer: fine), no on-screen keyboard: Enter sends",
  A.enterSends(key(), false, tablet({ fine: true, h: 945 })) === true);
check("same iPad, on-screen keyboard up (viewport 340px shorter): Enter is a new line",
  A.enterSends(key(), false, tablet({ fine: true, h: 660 })) === false);
check("iPad without trackpad, nothing seen yet: Enter is a new line as before",
  A.enterSends(key(), false, tablet({ h: 1000 })) === false);
A.noteKey({ key: "a", shiftKey: true });
A.noteKey({ key: "ArrowLeft" });
A.noteKey({ key: "Enter" });
check("capitals, arrows (Gboard editing panel) and Enter are no sign of a hardware keyboard",
  A.enterSends(key(), false, tablet({ h: 1000 })) === false);
A.noteKey({ key: "Shift" });
check("a Shift key pressed on its own (hardware only) and no on-screen keyboard: Enter sends",
  A.enterSends(key(), false, tablet({ h: 1000 })) === true);
check("keyboard detached later, on-screen keyboard up: Enter is a new line again",
  A.enterSends(key(), false, tablet({ h: 600 })) === false);
A._resetKeyboard();
A.noteKey({ key: "c", metaKey: true });
check("Cmd+key counts as a hardware keyboard", A.hardwareKeyboard(tablet({ h: 1000 })) === true);
A._resetKeyboard();
const phone = { innerWidth: 390, visualViewport: { height: 700, scale: 1 },
  matchMedia: (q) => ({ matches: q === "(pointer: coarse)" || q === "(any-pointer: fine)" }) };   // a stylus phone
A.noteViewport(phone);
phone.visualViewport.height = 400;
check("phone that reports a fine pointer (stylus), on-screen keyboard up: Enter is a new line",
  A.enterSends(key(), false, phone) === false);
check("a rotation (new width) does not reuse the old height record",
  A.noteViewport(tablet({ w: 1180, h: 700 })).tallest === 700);
check("the existing touch stub (no viewport, no fine pointer) still never sends", A.enterSends(key(), false, touch) === false);
A._resetKeyboard();
check("chat-acts listens for keys page-wide, before any handler can stop them",
  /document\.addEventListener\("keydown", noteKey, true\)/.test(fs.readFileSync(path.join(D, "chat-acts.js"), "utf8")));

// Composition events bubble, so the Team page tracks them on its root: the input is redrawn often.
const ls = {};
const root = { addEventListener: (n, fn) => { ls[n] = fn; } };
const on = A.trackComposition(root);
ls.compositionstart();
const during = on();
ls.compositionend();
check("trackComposition follows start and end", during === true && on() === false);
check("trackComposition without a root never claims a composition", A.trackComposition(null)() === false);

check("Team onKey sends only when the shared helper says so",
  /A && A\.enterSends\(e, S\.composing && S\.composing\(\)\)\) \{\s*e\.preventDefault\(\);\s*send\(\);/.test(teamsJs));
check("Team tracks IME composition on its page root", /S\.composing = AC && AC\.trackComposition \? AC\.trackComposition\(el\) : null;/.test(teamsJs));
check("the old Team rule (Enter sends everywhere) is gone",
  !/contains\("tm-input"\) && e\.key === "Enter" && !e\.shiftKey && !e\.isComposing/.test(teamsJs));

if (fails) { console.log("\nFAIL - test_chat_enter_shared: " + fails); process.exit(1); }
console.log("\nOK - test_chat_enter_shared");
