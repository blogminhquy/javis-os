/* A notice pressed in the bell leaves the list at once and stays gone, also over a slow link (2026-12-27).

       node tests/js/test_bell_slow_link.js

   Runs dashboard/notifications.js and bell-panel.js for real on a minimal fake page. The fake server answers each
   request when the test says so, with the state it had when the request LEFT the page, which is what a slow link does:
   a list asked for before the press comes back after it and still says "unread". */
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const D = path.join(__dirname, "..", "..", "dashboard");
const read = (f) => fs.readFileSync(path.join(D, f), "utf8");
const VI = JSON.parse(read("i18n/vi.json"));

const els = {};
function el(id) {
  if (!els[id]) els[id] = { id, hidden: false, innerHTML: "", textContent: "", dataset: {}, className: "", _h: {},
    classList: { toggle() {}, add() {}, remove() {} }, setAttribute() {}, querySelector: () => null, querySelectorAll: () => [],
    addEventListener(ev, fn) { (this._h[ev] = this._h[ev] || []).push(fn); } };
  return els[id];
}
global.localStorage = { getItem: () => null, setItem() {} };
global.document = { readyState: "complete", hidden: false, getElementById: el, addEventListener() {} };
global.location = { search: "", pathname: "/", origin: "http://x" };
global.history = { replaceState() {} };
global.window = global;
window.t = (k) => VI[k] || k;
window.addEventListener = () => {};
const opened = [];
window.JavisOpenConv = (id) => opened.push(id);

// ---- the server: its own copy of the notices, and requests answered when the test says so ----
const notice = (id, more) => Object.assign({ id, kind: "report", title: "T " + id, body: "x", ts: 1, read: false }, more);
let db = [];
let unread = () => db.filter((x) => !x.read).length;
let held = [], hold = false, down = false, refuse = false;
const sent = [];
global.fetch = (url, opt) => {
  const body = opt && opt.body ? JSON.parse(opt.body) : null;
  if (refuse && body) return Promise.resolve({ ok: false, status: 401, json: () => Promise.resolve({ error: "signed out" }) });
  let d = {};
  if (/^(?:\/me)?\/inbox\?/.test(url)) d = { items: db.map((x) => Object.assign({}, x)), unread: unread() };
  else if (url === "/notifications") d = { items: [] };
  else if (/^(?:\/me)?\/inbox\/read$/.test(url)) {
    sent.push(body);
    if (down) return Promise.reject(new Error("offline"));
    db.forEach((x) => { if (body.all || (body.ids || []).includes(x.id) || (body.session_id && x.session_id === body.session_id)) x.read = true; });
    d = { ok: true, unread: unread() };
  } else if (url === "/inbox/delete") { db = db.filter((x) => x.id !== body.id); d = { ok: true, unread: unread() }; }
  const answer = { ok: true, json: () => Promise.resolve(d) };
  if (!hold) return Promise.resolve(answer);
  return new Promise((done) => held.push({ url, go: () => done(answer) }));
};
const wait = () => new Promise((r) => setTimeout(r, 15));
const answerHeld = async (pick) => { const now = held.filter(pick); held = held.filter((x) => !pick(x)); now.forEach((x) => x.go()); await wait(); };
new Function(read("bell-panel.js"))();
new Function(read("notifications.js"))();
const list = () => el("notificationList").innerHTML;
const badge = () => (el("notificationBadge").hidden ? 0 : Number(el("notificationBadge").textContent));
const has = (id) => list().includes("T " + id + "<");
const press = (id, act) => el("notificationPanel")._h.click.forEach((fn) => fn({ stopPropagation() {}, target: { closest: (sel) =>
  sel === "[data-row]" ? { dataset: { row: "inbox:" + id } } : act && sel === "[data-pa]" ? { dataset: { pa: act } } : null } }));
const openBell = () => { if (el("notificationPanel").hidden) el("notificationTrigger")._h.click.forEach((fn) => fn()); };
async function start(rows) {
  db = rows; hold = false; down = false; held = [];
  window.JavisInbox.refresh();
  await wait();
  openBell();
  await wait();
}

(async () => {
  await wait();

  // 1. Everything held: the press shows at once, before any answer.
  await start([notice("a", { channel: "chatbot-chat:7" }), notice("b")]);
  assert.ok(has("a") && has("b") && badge() === 2, "both notices are listed");
  hold = true;
  window.JavisInbox.refresh();              // this list leaves the page while "a" is still unread
  press("a");
  assert.strictEqual(badge(), 1, "the badge drops with the press, not with the answer");
  openBell();
  assert.ok(!has("a") && has("b"), "the pressed notice has left the list");
  assert.deepStrictEqual(opened, [7], "and its chat opened");

  // 2. The read is answered, then the OLD list arrives.
  await answerHeld((x) => x.url === "/inbox/read");
  await answerHeld(() => true);
  assert.ok(!has("a") && has("b") && badge() === 1, "a list from before the press does not bring the notice back: " + badge());

  // 3. The old list first, the read answer after it.
  await start([notice("c", { channel: "chatbot-chat:8" }), notice("d")]);
  hold = true;
  window.JavisInbox.refresh();
  press("c");
  openBell();
  await answerHeld((x) => x.url.startsWith("/inbox?"));
  assert.ok(!has("c") && badge() === 1, "the other order gives the same list");
  await answerHeld(() => true);
  assert.ok(!has("c") && badge() === 1);

  // 4. The read never reached the server: it goes out again with the next load.
  await start([notice("e", { channel: "chatbot-chat:9" }), notice("f")]);
  down = true;
  press("e");
  await wait();
  assert.strictEqual(unread(), 2, "the server still has it unread");
  down = false;
  sent.length = 0;
  window.JavisInbox.refresh();
  await wait();
  openBell();
  assert.deepStrictEqual(sent, [{ ids: ["e"] }], "sent once more");
  assert.ok(!has("e") && badge() === 1 && unread() === 1, "and now the server agrees");
  window.JavisInbox.refresh();
  await wait();
  assert.strictEqual(sent.length, 1, "a read that got through is not sent again");

  // 5. Several notices about one customer chat: opening that chat from one of them reads them all.
  await start([notice("g", { channel: "chatbot-chat:5" }), notice("h", { channel: "chatbot-chat:5" }), notice("i", { channel: "chatbot-chat:6" })]);
  press("g");
  await wait();
  openBell();
  assert.ok(!has("g") && !has("h") && has("i") && badge() === 1 && unread() === 1, "the other customer's notice stays");

  // 6. A deleted notice does not come back with an old list either.
  await start([notice("j"), notice("k")]);
  hold = true;
  window.JavisInbox.refresh();
  press("j", "delete");
  await answerHeld(() => true);
  assert.ok(!has("j") && has("k") && badge() === 1, "a deleted notice stays deleted");

  // 7. Two reads whose answers disagree (the second reached the server first): the badge is what the list shows.
  await start([notice("l"), notice("m"), notice("n")]);
  hold = true;
  press("l", "read");
  db[0].read = false;                       // the server has not seen the first read yet
  press("m", "read");
  held[1].go();
  await wait();
  assert.ok(!has("l") && !has("m") && has("n") && badge() === 1, "badge and list agree whatever the answers say: " + badge());
  db[0].read = true;
  await answerHeld(() => true);
  assert.strictEqual(badge(), 1);

  // 8. The server's count is not the list's (a read landed while it was answering): the list is what counts.
  await start([notice("o"), notice("p")]);
  const count = unread;
  unread = () => 0;
  window.JavisInbox.refresh();
  await wait();
  assert.ok(has("o") && has("p") && badge() === 2, "two unread rows, badge 2: " + badge());
  unread = count;

  // 9. A delete the server refused (signed out meanwhile) brings the notice back, like one that never got there.
  await start([notice("q"), notice("r")]);
  refuse = true;
  press("q", "delete");
  await wait();
  assert.ok(has("q") && has("r") && badge() === 2, "a refused delete does not hide the notice: " + badge());
  refuse = false;

  // 10. A notice arrives for the last chat opened in this tab. That says nothing about anyone looking at it: the tab may
  // be hidden, or the notice (a plain reminder) is not in the chat at all. It stays unread and shows at once.
  await start([notice("w", { session_id: "chat-1", level: "urgent" })]);
  db.unshift(notice("v", { session_id: "chat-1", level: "urgent" }));
  window.JavisInbox.refresh();
  await wait();
  assert.strictEqual(unread(), 2, "nobody has seen it: the server keeps it unread, and the older one too");
  openBell();
  assert.ok(has("v") && badge() === 2, "and the bell shows it");
  await start([]);
  db = [notice("v2", { session_id: "chat-1", level: "urgent" })];
  window.JavisInbox.docPhien("chat-1");
  await wait();
  assert.strictEqual(unread(), 1, "a list that does not know the notice yet never reads it");

  // 10b. Its text was drawn in the chat the owner is reading: that one notice is read, before or after its list lands,
  // and an older unread notice of the same chat stays.
  await start([notice("w", { session_id: "chat-1", level: "urgent" })]);
  db.unshift(notice("x", { session_id: "chat-1", level: "urgent" }));
  hold = true;
  window.JavisInbox.refresh();              // the list is on its way when the text shows in the chat
  window.JavisInbox.seen("x");
  await answerHeld(() => true);
  assert.ok(!has("x") && has("w") && badge() === 1 && unread() === 1, "seen before the list arrived: " + badge());
  await start([notice("y", { session_id: "chat-1", level: "urgent" }), notice("z", { session_id: "chat-1", level: "urgent" })]);
  window.JavisInbox.seen("y");
  await wait();
  assert.ok(!has("y") && has("z") && badge() === 1 && unread() === 1, "seen after it arrived: " + badge());
  sent.length = 0;
  window.JavisInbox.seen("y");
  await wait();
  assert.strictEqual(sent.length, 0, "a notice already read is not sent again");

  // 11. A staff member's bell: a notice about a customer chat opens that chat in their own inbox and reads its siblings.
  const went = [], chats = [];
  window.JavisAccount = { member: () => true };
  window.JavisMemberInbox = { openId: (id) => chats.push(id) };
  global.Alpine = { store: () => ({ go: (p) => went.push(p) }) };
  await start([notice("s", { channel: "me-inbox:42" }), notice("t", { channel: "me-inbox:42" }), notice("u")]);
  press("s");
  await wait();
  openBell();
  assert.deepStrictEqual([chats, went], [[42], ["conversations"]], "the chat opens");
  assert.ok(!has("s") && !has("t") && has("u") && badge() === 1, "and both notices about it are read");

  console.log("ok   bell: a pressed notice leaves at once and stays gone over a slow link");
})().catch((e) => { console.error("FAIL " + (e && e.message)); process.exit(1); });
