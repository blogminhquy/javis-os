/* Team member accounts on the dashboard (2026-11-30, dashboard/team-members.js and the member block of console.js).

       node tests/js/test_team_members_ui.js

   A member's rail shows only their role's pages and lands on one of them; the member Account page escapes what it
   shows and never draws the owner's account form; the chat and graph sockets are not tried for a member; the script
   loads with the Account page, the member rail itself is a small block of console.js. */
const fs = require("fs");
const path = require("path");

const D = (f) => fs.readFileSync(path.join(__dirname, "..", "..", "dashboard", f), "utf8");
const VI = JSON.parse(D("i18n/vi.json"));
const EN = JSON.parse(D("i18n/en.json"));

const fails = [];
function check(name, cond) {
  console.log((cond ? "ok   " : "FAIL ") + name);
  if (!cond) fails.push(name);
}

global.window = { t: (k, v) => (VI[k] || k).replace(/\{(\w+)\}/g, (m, n) => (v && n in v ? String(v[n]) : m)) };
const TM = require("../../dashboard/team-members.js");

// Rail and landing page: the member block of console.js, run as it is written there.
const con = D("console.js");
const start = con.indexOf("  const MEMBER_PAGES = {");
const end = con.indexOf("  function railGroups() {", start);
check("console.js has the member rail block", start > 0 && end > start);
const byId = Object.fromEntries(["conversations", "tasks", "files", "skills", "account", "settings", "chat"].map((id) => [id, { id }]));
const M = new Function("window", "RAIL_BY_ID", con.slice(start, end) + `
  return { memberPageFor, items: () => memberPages().map(id => RAIL_BY_ID[id]).filter(Boolean) };`);
const w = { JavisMember: { role: "staff" } };
const R = M(w, byId);
check("staff lands on the inbox when home is asked", R.memberPageFor("home") === "conversations");
check("staff keeps a page they have", R.memberPageFor("tasks") === "tasks");
check("staff never reaches settings", R.memberPageFor("settings") === "conversations");
check("staff never reaches the chat", R.memberPageFor("chat") === "conversations");
check("staff rail is their pages in order", R.items().map((i) => i.id).join() === "conversations,tasks,files,account");
w.JavisMember.role = "manager";
check("manager rail adds skills", R.items().some((i) => i.id === "skills"));
w.JavisMember.role = "nobody";
check("an unknown role sees only the account page", R.memberPageFor("tasks") === "account");
const rg = con.slice(end, end + 400);
check("console's own railGroups draws the member block first", rg.includes("window.JavisMember) {")
  && rg.includes("memberPages().map(id => RAIL_BY_ID[id])"));

// Member account page
window.JavisMember = { role: "viewer", username: "lan<x>", name: "Lan <b>" };
const el = { innerHTML: "", _q: {}, querySelector(sel) { return this._q[sel] || (this._q[sel] = { onclick: null, value: "", textContent: "" }); }, querySelectorAll() { return []; } };
TM.renderMemberAccount(el);
check("member page escapes the name", el.innerHTML.includes("Lan &lt;b&gt;") && !el.innerHTML.includes("Lan <b>"));
check("member page escapes the username", el.innerHTML.includes("@lan&lt;x&gt;"));
check("member page names the role", el.innerHTML.includes(VI["tm.role.viewer"]));
check("member page has no owner account form", !el.innerHTML.includes("acUser") && !el.innerHTML.includes("acDisable"));
check("member page wires password change and sign out", typeof el._q["#tmPwSave"].onclick === "function"
  && typeof el._q["#tmLogout"].onclick === "function");

// Wiring in the rest of the dashboard
const app = D("app.js"), idx = D("index.html");
check("chat socket is not tried for a member without Chat ticked", /if \(window\.JavisMember && !\(window\.JavisMember\.pages \|\| \[\]\)\.includes\("chat"\)\) return;[^\n]*\n\s*ws = new WebSocket\(WS_URL\)/.test(app));
check("graph socket is not tried for a member", /function connectGraphWatch\(\) \{\s*\n\s*if \(window\.JavisMember\) return;/.test(app));
check("console keeps a member off pages they cannot open", con.includes("if (window.JavisMember) id = memberPageFor(id);"));
check("account page has the owner's Members tab", con.includes('data-ac-tab="members"') && con.includes("renderOwnerPanel"));
check("a member's Account page is their own", con.includes("window.JavisTeamMembers.renderMemberAccount(el)"));
check("team-members.js loads with the Account page, not at start-up",
  /"thanhvien": \[\s*"\/static\/team-members\.js/.test(idx) && !idx.includes('<script src="/static/team-members.js')
  && con.includes('account: ["thanhvien"]'));

// Both dictionaries carry every key
const keys = [...D("team-members.js").matchAll(/tw\("([\w.]+)"/g)].map((m) => m[1]).concat(["tm.tab"]);
const missing = keys.filter((k) => !(k in VI) || !(k in EN));
check("every tm key is in vi.json and en.json", missing.length === 0);
if (missing.length) console.log("  missing:", missing.join(", "));

if (fails.length) { console.log(`\n${fails.length} FAIL`); process.exit(1); }
console.log("\nall team member UI checks passed");
