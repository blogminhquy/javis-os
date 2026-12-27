// JavisPush.reading (dashboard/push.js): is the owner reading this chat in this tab right now?
//
//     node tests/js/test_push_reading.js
//
// A notice whose text was just drawn in a chat counts as read only then (dashboard/app.js, the "inbox" frame). Too
// generous here and an urgent notice is marked read on every device with nobody having seen it. Runs the real push.js.
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const assert = require("assert");
const SRC = fs.readFileSync(path.join(__dirname, "..", "..", "dashboard", "push.js"), "utf8");

function reading(sid, now) {
  const s = Object.assign({ open: "c1", visible: true, focus: true, laidOut: true, inConsole: false, inPage: false }, now);
  const area = { getClientRects: () => (s.laidOut ? [{}] : []), closest: (q) => (q === "#cview" && s.inPage ? {} : null) };
  const win = { addEventListener: () => {}, t: (k) => k, JavisSessions: { current: () => s.open } };
  const ctx = {
    window: win, navigator: { userAgent: "test" },
    document: { readyState: "loading", addEventListener: () => {}, visibilityState: s.visible ? "visible" : "hidden",
                hasFocus: () => s.focus, getElementById: (id) => (id === "chatArea" ? area : null),
                body: { classList: { contains: (c) => c === "in-console" && s.inConsole } } },
    localStorage: { getItem: () => null, setItem: () => {}, removeItem: () => {} },
    fetch: async () => ({ json: async () => ({}) }), setTimeout: () => 0, setInterval: () => 0,
  };
  vm.createContext(ctx);
  vm.runInContext(SRC, ctx);
  return win.JavisPush.reading(sid);
}

assert.strictEqual(reading("c1"), true, "the chat beside the Javis screen");
assert.strictEqual(reading("c1", { inConsole: true, inPage: true }), true, "the Chat page");
assert.strictEqual(reading("c1", { focus: false }), true, "another window beside it, used a moment ago");
assert.strictEqual(reading("c1", { visible: false }), false, "a hidden tab");
assert.strictEqual(reading("c1", { inConsole: true }), false, "another page lies over the Javis screen");
assert.strictEqual(reading("c1", { laidOut: false }), false, "the chat is not drawn");
assert.strictEqual(reading("c2"), false, "another chat is open");
assert.strictEqual(reading(""), false, "no chat");
console.log("OK - test_push_reading: all pass");
