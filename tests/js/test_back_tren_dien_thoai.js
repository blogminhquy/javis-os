/* Phone Back gesture in Chatbot (issue 2445).

   Reported: on a phone, Chatbot > open a conversation > the system Back gesture (edge swipe) left the whole app instead
   of going back to the conversation list. An open chat only toggled the class `thread-on`; nothing was put in the
   browser history, so Back had nothing to step back to. The right side of the Channels tab (`kn-back`, `_det`) was the
   same.

   Checked here by running the real `backSteps` of conversations.js on a fake window whose history behaves like the
   browser's (popstate fires after the traversal, with the state of the entry now current), plus the wiring in
   conversations.js and inbox-channels.js.

   Run: node tests/js/test_back_tren_dien_thoai.js */
"use strict";
const fs = require("fs");
const path = require("path");
const root = path.join(__dirname, "..", "..");
const read = (f) => fs.readFileSync(path.join(root, "dashboard", f), "utf8");
const conv = read("conversations.js");
const kn = read("inbox-channels.js");

const fails = [];
function check(name, cond, more) {
  console.log((cond ? "ok   " : "FAIL ") + name + (!cond && more !== undefined ? "  [" + JSON.stringify(more) + "]" : ""));
  if (!cond) fails.push(name);
}

const a = conv.indexOf("  // ---- phone Back (issue 2445) BEGIN");
const b = conv.indexOf("  // ---- phone Back (issue 2445) END");
check("conversations.js has the phone Back block", a > 0 && b > a);

// A browser-like history: entries with states, popstate queued after a traversal (as browsers do).
function fakeWindow(narrow) {
  const w = { narrow, entries: [null], at: 0, listeners: [], queue: [], exited: 0 };
  w.matchMedia = (q) => ({ matches: w.narrow && /max-width: 900px/.test(q) });
  w.addEventListener = (k, fn) => { if (k === "popstate") w.listeners.push(fn); };
  w.history = {
    get state() { return w.entries[w.at]; },
    get length() { return w.entries.length; },
    pushState(s) { w.entries = w.entries.slice(0, w.at + 1); w.entries.push(s); w.at++; },
    go(n) {
      const to = w.at + n;
      if (to < 0) { w.queue.push(() => { w.exited++; }); return; }   // Back past the first entry leaves the app
      w.queue.push(() => { w.at = to; const st = w.entries[to]; w.listeners.forEach((fn) => fn({ state: st })); });
    },
    back() { this.go(-1); },
  };
  w.flush = () => { let n = 0; while (w.queue.length && n++ < 50) w.queue.shift()(); };
  w.userBack = () => { w.history.back(); w.flush(); };
  return w;
}

if (a > 0 && b > a) {
  const make = new Function(conv.slice(a, b) + "\nreturn backSteps;");
  const backSteps = make();

  // 1. Wide screen: the list stays beside the chat, no entry is added.
  let w = fakeWindow(false);
  let B = backSteps(w);
  check("wide screen: opening a chat adds no history entry", B.mo("thread", () => true) === false && w.entries.length === 1);

  // 2. Phone: open a chat, Back closes it and stays in the app.
  w = fakeWindow(true);
  B = backSteps(w);
  let open = { thread: false, priv: false, kn: false };
  const closer = (k) => () => { if (!open[k]) return false; open[k] = false; B.dong(k); return true; };
  open.thread = true;
  check("phone: opening a chat adds one entry", B.mo("thread", closer("thread")) === true && w.entries.length === 2);
  check("opening the same layer again adds nothing", B.mo("thread", closer("thread")) === false && w.entries.length === 2);
  w.userBack();
  check("Back closes the chat", open.thread === false);
  check("... and does not leave the app", w.exited === 0 && w.at === 0);

  // 3. The on-screen arrow takes the entry back, so the next Back is not a dead press.
  open.thread = true;
  B.mo("thread", closer("thread"));
  open.thread = false;
  B.dong("thread");                 // what dongThread does
  w.flush();
  check("arrow: the entry is taken back", w.at === 0);
  check("arrow: its own popstate closes nothing else", B.co("thread") === false && w.exited === 0);

  // 4. Private chat view on top of a comment thread: Back goes to the thread first, then to the list.
  open.thread = true; B.mo("thread", closer("thread"));
  open.priv = true; B.mo("priv", closer("priv"));
  check("private view adds a second entry", w.at === 2);
  w.userBack();
  check("Back closes the private view only", open.priv === false && open.thread === true);
  w.userBack();
  check("the next Back closes the chat", open.thread === false && w.at === 0 && w.exited === 0);

  // 5. The chat's arrow while the private view is open takes both entries back at once.
  open.thread = true; B.mo("thread", closer("thread"));
  open.priv = true; B.mo("priv", closer("priv"));
  open.thread = false; open.priv = false;
  B.dong("thread");
  w.flush();
  check("closing the chat takes its layers' entries back together", w.at === 0 && !B.co("priv") && !B.co("thread"));

  // 6. A picture viewer (its own {jvlb} entry) over the chat: Back closes only the picture.
  open.thread = true; B.mo("thread", closer("thread"));
  w.history.pushState({ jvlb: 1 });
  w.userBack();
  check("Back from a picture over the chat leaves the chat open", open.thread === true && B.co("thread"));
  w.userBack();
  check("then Back closes the chat", open.thread === false && w.at === 0);

  // 7. A layer left behind (its page or tab was left) passes the Back on instead of eating the press.
  open.thread = true; B.mo("thread", () => false);
  w.userBack();
  check("a layer no longer on screen passes Back on, as if its entry was never there", w.exited === 1);

  // 8. Channels tab right side, then a chat opened from it, then two Backs.
  w = fakeWindow(true);
  B = backSteps(w);
  open = { thread: false, priv: false, kn: true };
  B.mo("kn", closer("kn"));
  open.kn = false;                  // kn-open switches to the Conversations tab: the right side is off screen
  open.thread = true; B.mo("thread", closer("thread"));
  w.userBack();
  check("Back from a chat opened from the Channels tab returns to the list", open.thread === false && w.exited === 0);

  // 9. After a reload the browser keeps old {jvi} states: numbering continues above them.
  w = fakeWindow(true);
  w.entries = [null, { jvi: 1 }]; w.at = 1;
  B = backSteps(w);
  open = { thread: true, priv: false, kn: false };
  B.mo("thread", closer("thread"));
  check("an entry pushed over an old one gets the next number", w.history.state && w.history.state.jvi === 2);
  w.userBack();
  check("Back still closes the chat", open.thread === false && w.exited === 0);
}

// ---- wiring ----
check("opening a chat adds the entry (mo)", /classList\.add\("thread-on"\);\s*pushThreadStep\(\);/.test(conv));
check("a chat shown again on a redraw adds it too", /if \(_chon\) pushThreadStep\(\);/.test(conv));
check("dongThread takes the entry back", /function dongThread\(\) \{[\s\S]{0,400}_back\.dong\("thread"\)/.test(conv));
check("the private view adds its own entry", /_back\.mo\("priv", function/.test(conv));
check("closePrivate takes it back", /function closePrivate\(\) \{[\s\S]{0,160}_back\.dong\("priv"\)/.test(conv));
check("the arrows still call dongThread / closePrivate", conv.indexOf('querySelector(".ht-back").onclick = pv ? closePrivate : dongThread;') > 0);
check("the Channels tab gets the entries through its context", /backStep: _back/.test(conv));
check("kn-row adds the right side's entry", /_det = true; paint\(\); pushDetailStep\(\); return; \}/.test(kn));
check("kn-back takes it back", /classList\.contains\("kn-back"\)\) \{ closeDetail\(\); return; \}/.test(kn) &&
  /function closeDetail\(\) \{[\s\S]{0,120}C\.backStep\.dong\("kn"\)/.test(kn));
check("ad comments use the same one-column breakpoint as the CSS (900px)", conv.indexOf("max-width: 860px") < 0);

if (fails.length) { console.log("\n" + fails.length + " FAILED"); process.exit(1); }
console.log("\nall passed");
