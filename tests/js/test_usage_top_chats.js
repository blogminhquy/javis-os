/* Usage page, the chats that used the most tokens (issue #2659).

       node tests/js/test_usage_top_chats.js */
const fs = require("fs"), path = require("path"), vm = require("vm");
const read = (f) => fs.readFileSync(path.join(__dirname, "..", "..", "dashboard", f), "utf8");
const SRC = read("usage.js"), VI = JSON.parse(read("i18n/vi.json")), EN = JSON.parse(read("i18n/en.json"));
const fails = [];
const check = (name, ok, more) => { console.log((ok ? "ok   " : "FAIL ") + name + (ok ? "" : "  [" + more + "]")); if (!ok) fails.push(name); };

const cut = (from, to) => SRC.slice(SRC.indexOf(from), SRC.indexOf(to, SRC.indexOf(from)));
const code = cut("  function esc(s)", "  function fTok(") + "function fTok(n){return n+'t'}\nfunction LOC(){return 'en-US'}\nfunction infoBtn(){return ''}\n"
  + "function infoBody(h){return '<i>'+h+'</i>'}\n" + cut("  function tableChats(", "  // Loop đang bật") + "\ntableChats";
const tableChats = vm.runInNewContext(code, { window: { t: (k) => EN[k] || k } });

check("nothing used: no empty block", tableChats([]) === "" && tableChats(undefined) === "");
const html = tableChats([{ key: 'x"1', title: "<b>Plan</b>", tokens: 5, turns: 1200 }, { key: "y", title: "", tokens: 1, turns: 1 }]);
check("a title and a key are text, never markup", html.includes("&lt;b&gt;Plan&lt;/b&gt;") && html.includes('data-chat="x&quot;1"') && !html.includes("<b>Plan"), html);
check("numbers and an untitled chat", html.includes("5t") && html.includes("1,200") && html.includes(EN["usage.chat.untitled"]), html);
check("the row carries its channel", tableChats([{ key: "k", title: "T", channel: "agent:lan" }]).includes('data-ch="agent:lan"'));
// Where a tap goes: never an assistant's chat in the main chat, or the next words typed there would go to the assistant.
const seen = [];
const openChat = vm.runInNewContext(cut("  function openChat(", "  function tableChats(") + "\nopenChat", {
  window: { JavisOpenCongSu: (s) => seen.push("partner " + s), JavisSessions: { open: (id) => seen.push("open " + id) } },
  Alpine: { store: () => ({ go: (p) => seen.push("go " + p) }) } });
const goes = (id, ch) => { seen.length = 0; openChat(id, ch); return seen.join(", "); };
for (const [ch, want] of [["web", "go home, open k"], ["", "go home, open k"], ["telegram", "go home, open k"],
  ["agent:lan", "partner agent:lan:k"], ["workflow:bao-cao", "partner workflow:bao-cao:k"], ["telegram@lan", "partner agent:lan:k"],
  ["inbox@lan", "partner agent:lan:k"], ["coding:phien", "go coding"]])
  check("a tap on a chat of '" + ch + "' goes to: " + want, goes("k", ch) === want, seen.join(", "));
check("a tap calls it, in the brain the chat belongs to",
  /openChat\(b\.getAttribute\("data-chat"\), b\.getAttribute\("data-ch"\)\)/.test(SRC) && /JavisInbox\.inBrain\(b\.getAttribute\("data-brain"\), go\)/.test(SRC));
check("the row carries its brain", tableChats([{ key: "k", brain_ui: "path:/b/Shop" }]).includes('data-brain="path:/b/Shop"'));
// The switch itself, cut out of notifications.js: another coworker "lan" of this brain must not take the chat.
const NOTI = fs.readFileSync(path.join(__dirname, "..", "..", "dashboard", "notifications.js"), "utf8");
const inBrain = vm.runInNewContext("(function(document,setTimeout,Event){" + NOTI.slice(NOTI.indexOf("  function chuyenBrainNeuCan("), NOTI.indexOf("  function moThu(item)"))
  + "return {" + NOTI.match(/    inBrain: function [^\n]+/)[0] + "}.inBrain})");
const picker = { value: "brain", options: [{ value: "brain" }, { value: "path:/b/Shop" }], dispatchEvent: () => did.push("switch to " + picker.value) };
const did = [];
const run = inBrain({ getElementById: () => picker }, (f) => { did.push("wait"); f(); }, function Event() {});
run("path:/b/Shop", () => did.push("open")); run("path:/b/Shop", () => did.push("open")); run("", () => did.push("open"));
check("it switches brain, waits for the pages, then opens; at once when that brain is on screen",
  did.join(", ") === "switch to path:/b/Shop, wait, open, open, open", did.join(", "));
check("a thumb can hit the name", /\.tk-chat\{[^}]*min-height:44px/.test(SRC));
for (const k of ["usage.sec.chat_ngon", "usage.th.chat", "usage.chat.untitled", "usage.chat.hint"])
  check(k + " is in both languages", VI[k] && EN[k] && VI[k] !== EN[k]);

if (fails.length) { console.log("\n" + fails.length + " FAIL"); process.exit(1); }
console.log("\nOK");
