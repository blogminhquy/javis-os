/* Start-up bundle (2026-11-23): code that only one page uses does not load when the app opens.

       node tests/js/test_startup_bundle_single_page.js

   Measured 2026-11-23: the dashboard loaded 3,572 KB of JS before its first paint, and 364 KB of that was the Studio
   editors, the partners page and the Messenger card of the Apps page, none of which the chat screen runs. They
   now sit in the lazy groups that their pages already waited for (nap-cham.js). What this pins:

     - those files are in a lazy group and are no longer <script> tags;
     - every page that draws with them waits for the group, and every caller on another page loads it first;
     - the two things studio.js wired when the app opened (the Studio button, window.openStudio) live in app.js now;
     - the code loaded at start-up may only shrink (a ceiling in bytes). */
const fs = require("fs");
const path = require("path");
const ROOT = path.join(__dirname, "../..");
const fails = [];
function check(name, cond, detail) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || detail === undefined ? "" : "  -> " + JSON.stringify(detail)));
  if (!cond) fails.push(name);
}
const read = rel => fs.readFileSync(path.join(ROOT, rel), "utf8");

const html = read("dashboard/index.html");
const lazy = JSON.parse((html.match(/<script id="javis-lazy" type="application\/json">([\s\S]*?)<\/script>/) || [])[1] || "{}");
const files = group => (lazy[group] || []).map(u => u.slice(8).split("?")[0]);
const eager = [];
html.replace(/<script (?:defer )?src="\/static\/([\w./-]+\.js)(?:\?v=[\w.]+)?"/g, (m, f) => { eager.push(f); return m; });

// 1. Where the files are.
const MOVED = {
  congviec: ["improvement-candidates.css", "improvement-experiments.js", "improvement-candidates.js", "studio.js", "workspace.js"],
  // 2026-12-14: connect-accounts.js, the account rows of the Apps page, was written as a lazy file.
  packs: ["messenger-connect.js", "mcp-form-parse.js", "connect-accounts.js"],
  // 2026-12-13: four more files that only their own page draws.
  logins: ["login-vault.js"], terminal: ["code-term.js"], learn: ["backup-link.js"],
  // 2026-12-13: the health scan and interface errors, opened from the Health tab of the Resources page (2026-12-15).
  health: ["health-panel.js"],
  // 2026-12-13: the Settings, Mascot, Usage and Updates pages, split out of console.js.
  settings: ["console-settings.js"],
  // 2026-12-14: the Excel, Word and PDF viewer, fetched when such a file opens.
  docview: ["doc-view.css", "doc-view.js"],
  // 2026-12-14: a folder download's measuring and its "zipping" note, fetched when a folder is downloaded.
  folderdl: ["folder-download.js"],
  // 2026-12-27: the canvas work that makes a picture smaller, fetched with the first picture.
  picture: ["picture-shrink.js"],
  // 2026-12-14: the Models page and the Apps page, split out of console.js.
  // 2026-12-27: dragging the cards of the Models page.
  models: ["models-order.js", "console-models.js"], apps: ["console-apps.js"],
};
Object.keys(MOVED).forEach(group => MOVED[group].forEach(f => {
  check(f + " loads with the group \"" + group + "\"", files(group).includes(f), files(group));
  check(f + " is not loaded when the app opens",
    !eager.includes(f) && !new RegExp('<link rel="stylesheet" href="/static/' + f.replace(/[.]/g, "\\.")).test(html));
}));
const work = files("congviec");
const at = f => work.indexOf(f);
check("the group's CSS comes before its code", at("improvement-candidates.css") === 0, work);
check("studio.js runs after the files it calls at draw time, and before workspace.js, which borrows its editors",
  at("improvement-experiments.js") < at("improvement-candidates.js") && at("improvement-candidates.js") < at("studio.js")
  && at("studio.js") < at("workspace.js"), work);
check("workspace.js runs after the job tab it calls (agent-jobs.js)", at("agent-jobs.js") >= 0 && at("agent-jobs.js") < at("workspace.js"), work);
check("messenger-connect.js runs before packs.js", files("packs").indexOf("messenger-connect.js") < files("packs").indexOf("packs.js"), files("packs"));

// 2. Pages wait for the code they draw with.
const con = read("dashboard/console.js");
const map = (con.match(/const NHOM_TRANG = \{([\s\S]*?)\};/) || [])[1] || "";
check("the Skills page waits for studio.js", /skills: \["congviec"\]/.test(map), map);
check("the partners page and the Teams page still wait for the same group",
  /workspace: \["congviec"\]/.test(map) && /teams: \["congviec", "teams"\]/.test(map), map);
check("the Apps page waits for the Messenger card, and for its own code", /mcp: \["packs", "apps"\]/.test(map), map);
check("the Models page waits for its own code", /models: \["models"\]/.test(map), map);
check("the Cookies, Terminal and Self-learning pages wait for their own file",
  /logins: \["logins"\]/.test(map) && /terminal: \["terminal"\]/.test(map) && /learn: \["learn"\]/.test(map), map);
check("the parser of a pasted MCP config runs before the page that uses it is drawn",
  files("packs").indexOf("mcp-form-parse.js") >= 0 && /plugins: \["packs"\]/.test(map), files("packs"));
check("every page drawn by studio.js is mapped", (() => {
  const pages = JSON.parse(((con.match(/const STUDIO_PAGES = (\[[^\]]*\]);/) || [])[1] || "[]"));
  return pages.length > 0 && pages.every(p => new RegExp("\\b" + p + ": \\[\"congviec\"").test(map));
})());

// 3. What studio.js wired at start-up lives in a file that still loads at start-up.
const app = read("dashboard/app.js");
const studio = read("dashboard/studio.js");
check("app.js owns window.openStudio", /window\.openStudio = /.test(app) && !/window\.openStudio = /.test(studio));
check("app.js binds the Studio button", /getElementById\("studioOpenBtn"\)/.test(app) && !/studioOpenBtn/.test(studio));
check("the old page names still land on the partners page", /agents: "workspace", workflows: "workspace"/.test(app));
check("app.js loads at start-up", eager.includes("app.js"));

// 4. A caller on another page loads the group before it calls in.
// The call sits next to a JavisNapCham.goi(group, fn) or .cho(group) (or console.js's _goiNhom, the same thing).
const waits = (src, group, call) => {
  const at = src.search(new RegExp(call));
  if (at < 0) return false;
  const near = src.slice(Math.max(0, at - 900), at + 900);
  return new RegExp("(JavisNapCham\\.(goi|cho)|_goiNhom)\\(\"" + group + "\"").test(near);
};
check("a /agent or /workflow command in the main chat loads the partners page first",
  waits(app, "congviec", "JavisWorkspace\\.openCommand\\(_slash\\.type"));
check("...once: a second Enter while the code loads opens nothing twice",
  /if \(!window\.JavisWorkspace && \(!window\.JavisNapCham \|\| _partnerCodeLoad\)\) return;/.test(app)
  && /_partnerCodeLoad = window\.JavisNapCham\.cho\("congviec"\)\.then\(loaded, loaded\)/.test(app));
check("...and with the code already there it still opens inside the keypress",
  /const opening = window\.JavisWorkspace \? openPartner\(\)/.test(app));
check("a partner link in chat loads it first", waits(con, "congviec", "JavisWorkspace\\.openCommand\\(m\\[1\\]"));
const notif = read("dashboard/notifications.js");
check("a notice about a partner loads it first", waits(notif, "congviec", "JavisWorkspace\\.openCommand\\(cs\\.loai"));
check("asking Javis Core about a notice loads it first", waits(notif, "congviec", "JavisWorkspace\\.openCommand\\(\"agent\", \"javis-core\""));
check("the mascot menu loads it first", waits(read("dashboard/pet.js"), "congviec", "JavisWorkspace\\.openTab\\(id\\)"));
check("the Resonance settings link loads it first",
  waits(read("dashboard/resonance-agent.js"), "congviec", "JavisWorkspace\\.openTab\\(\"agent\"\\)"));
check("the Messenger hint on the Conversations page loads the card first",
  waits(read("dashboard/conversations.js"), "packs", "JavisMessenger\\.openForm\\(null\\)"));

// 5. The loader calls at once when the group is already there, so a click keeps its gesture.
const loader = read("dashboard/nap-cham.js");
check("goi() calls at once on a loaded group", /if \(daXong\(ten\)\) \{ try \{ return Promise\.resolve\(fn\(\)\)/.test(loader));
check("the partners group is first in the background load", /UU_TIEN = \["congviec"/.test(loader));

// 6. Start-up code may only shrink. Raise this number only with a measured reason; code that one page uses belongs in
//    a lazy group (the block <script id="javis-lazy"> in index.html).
//    3261 (2026-12-12, +0.9 KB): Reconnect on a Zalo card opens the QR sign-in of that connection, woven into
//    openQrFlow; the OAuth paste box that came with it went to the lazy group "oauthpaste" instead.
//    3262 (2026-12-13, +0.5 KB): the text size setting. Its Settings box went to the lazy group "textsize"; what stays
//    at start-up is the one call that draws it and mobile-chat.js telling the chosen scale from a pinch zoom.
//    3263 (2026-12-13, +1.0 KB): the rail's groups fold on their own and remember it (owner: the daily pages must not
//    sit behind a click), and the Chat page builds the greeting of an empty chat. Both are start-up code by nature:
//    the rail is on every screen and the greeting is one line of markup; its pictures and layout are CSS.
//    3264 (2026-12-13, +0.8 KB): the number next to Tasks on the rail (owner: jobs that wait for the owner). The rail
//    is on every screen, so its count is fetched and drawn by start-up code (rail-unread.js and the nav store).
//    3200 (2026-12-13, -64 KB): login-vault.js, code-term.js, backup-link.js and mcp-form-parse.js went to lazy groups
//    (the Cookies, Terminal, Self-learning and Apps pages). The ceiling follows the code down.
//    3184 (2026-12-13, -16 KB): health-panel.js went to the lazy group "health" (nothing had mounted it since the
//    Tasks page replaced the Work page; Settings > Updates opens it now) and web-watch.js, also unmounted, was removed.
//    3101 (2026-12-13, -83 KB): the Settings, Mascot, Usage and Updates pages left console.js for console-settings.js
//    (lazy group "settings"). console.js keeps the router and a small kit of shared helpers for page files.
//    3100 (2026-12-14, -0.8 KB): the number next to Tasks left the rail (owner: the dot is enough, Tasks needs no mark).
//    3102 (2026-12-14, +2.0 KB): the History column keeps the list of each history it showed (sessions-ui.js), so going
//    back to an assistant paints its chats at once, and drops an answer that lands after the owner moved on. The column
//    is on the Chat page, the first screen, so this is start-up code by nature.
//    3101 (2026-12-14, -2 KB): the accounts of the Apps page became rows. All of that code, and the chip code it
//    replaced in console.js, is in connect-accounts.js (lazy group "packs").
//    2826 (2026-12-14, -274 KB): the Models page and the Apps page left console.js for console-models.js and
//    console-apps.js (lazy groups "models" and "apps"). console.js went from 695 KB to 421 KB; the connection dialog,
//    postJson and the two helpers connect-accounts.js borrows stay in it because other files use them.
//    2827 (2026-12-14, +1.1 KB): the app's one notice (toast in console.js, window.JavisToast) draws an error as a card
//    with a warning mark and a close button, sits above the chat box and shrinks to its words. Every page can show it,
//    so it is start-up code by nature; chat-render.js gave up its own copy of the toast.
//    2828 (2026-12-15, +0.2 KB): the overview's Update button asks before an update that would stop an installed pack
//    or plugin (C2), and sends again on OK. The button is on the first page, so its handler stays start-up code.
//    2843 (2026-12-16, +15 KB): sub brains in the brain picker (brain-picker.js): groups under each main brain, the
//    "N sub brains" line, New brain's main-or-sub choice, the (i) text and Reorder by group. The picker button is on
//    every screen and its panel opens from it, so this stays start-up code by nature.
//    2855 (2026-12-17, +12 KB): a plugin's item in the side menu and its page inside the frame (E2: rail-layout.js and
//    console.js), who is signed in (account-mode.js), and the granted-brains-only picker of an account (brains-ui.js,
//    brain-picker.js). The rail and the picker are on every screen, so this is start-up code by nature.
//    2864 (2026-12-17, +9 KB): an account's own menu order (D7): the shared Reorder box learned groups, a locked row and
//    the default-order link (reorder-dialog.js, start-up since 0.454.0), and console.js orders the rail by it on load.
//    2865 (2026-12-17, +1 KB): the review of that menu order: reset compares without hidden pages (console.js).
//    2874 (2026-12-17, +9 KB): the member dashboard: a member's page knows it is one before its first request and
//    never sends an owner route (account-mode.js MEMBER_ROUTES and its fetch net), its menu and page guard
//    (rail-layout.js, console.js), and the owner-only start-up reads it skips. It must run before every file that
//    calls the server, so it is start-up code by nature.
//    2875 (2026-12-17, +1 KB): the member page's one reload after a mode change waits while the chat box holds
//    unsent text (account-mode.js).
//    2879 (2026-12-18, +4 KB): the usage ring on an API card and the account part of the usage panel (plan-limit.js
//    reads GET /plan-limits/account and shows the ring for a key). The ring sits under the chat box of every chat, so
//    that part is start-up code by nature; drawing the pill, the drop-down and the key panel is the lazy group
//    "planacct" (plan-account.js).
//    2880 (2026-12-20, +0.4 KB): each person's own profile picture as the icon of the menu's Account item (console.js
//    draws it; account-mode.js reads it from the page and checks its address, also for teams.js). The menu is on every
//    screen, so this is start-up code by nature; the card, its camera icon, the upload and the frame dialog are lazy.
//    2881 (2026-12-20, +1.5 KB): the customer inbox of an account (C6): console.js asks GET /me/customer-inbox once at
//    start for a member and opens the Chatbot page in its menu (rail-layout.js setMemberExtra); account-mode.js lists
//    the three member routes. The menu is on every screen, so this is start-up code by nature; the page, its helpers
//    and its render call are the lazy group "memberinbox" (member-inbox.js).
//    2882 (2026-12-21, +0.5 KB): the C6 inbox gate and the first sign-in hold (app.js hands a held session to the
//    lazy set-password screen) landed together; each fit alone, both together pass 2881 by a few hundred bytes. Both
//    run at start by nature; their screens stay lazy.
//    2883 (2026-12-21, +1.1 KB): a chat switch batches only that chat's own reads. fetch-gop.js gained aside() and
//    endMoment(), and app.js marks every chat load made ahead of need. Both files wrap or make the very first reads,
//    so this is start-up code by nature; it removes up to 35 wasted reads from each partner click.
//    2887 (2026-12-21, +4.5 KB): signing out removes every chat copy from the browser in every open tab. chat-cache.js
//    gained the one sign-out step, the check every writer of chat data makes before it stores (app.js, fetch-gop.js,
//    chat-goal.js) and the listener that makes other tabs leave. The check must exist before the first message is
//    stored and the listener before another tab signs out, so this is start-up code by nature.
//    2888 (2026-12-24, +1.9 KB): paid Store packs. console.js takes the activation code out of the address bar
//    (`#license-code=`) before any module loads, and the locked page's Upgrade opens the pack's Store card
//    (locked-page.js, rail-layout.js). The code must leave the address bar on the first paint, so this is start-up
//    code by nature; the Store card, Buy and Enter code stay in the lazy group "packs" (packs.js).
//    2889 (2026-12-24, +1.0 KB): the purchase email sign-in of a paid pack. console.js also drops a
//    `#license-handoff=` from the address bar on first paint, the locked page gains "I have bought it", and a pack
//    installed from the sign-in checklist brings its menu item in at once (window.JavisReloadPluginMenu). The
//    sign-in box itself stays in the lazy group "packs" (packs.js).
//    2890 (2026-12-24, +0.2 KB): paid packs (2888, 2889) and the staff AI accounts landed together; each fit alone, both
//    together pass 2889 by a few hundred bytes. Both live in start-up scripts that every page needs.
//    2892 (2026-12-24, +1.2 KB): the Partners page of an account (console.js): the menu asks GET /me/agents beside the
//    inbox, and asks both and the plugin items again when the account comes back to the page, so a right given while it
//    is signed in shows up. The menu is on every screen, so this is start-up code by nature; the page itself is the
//    lazy group "account" (member-agents.js).
//    2888 (2026-12-27, -4 KB): models-order.js (dragging the cards of the Models page) joined the lazy group "models",
//    and the colours of a Zalo reply (zalo-style.js) load with the two inbox pages.
//    2889 (2026-12-28, +1.0 KB): a page left open asks for the call path again while ChatGPT Live rests (app.js), so
//    the mic opens Live without a reload. The path is asked at load and kept by app.js, so this is start-up code by nature.
//    2891 (2026-12-30, +1.2 KB): the 20 member routes of an account that runs a brain (account-mode.js, whose fetch net
//    needs every name before the page draws) and its Settings page in the menu (console.js, rail-layout.js). The page
//    itself is the lazy group "memberbrain".
//    2903 (2026-12-31, +11.5 KB): whose copies a browser keeps (chat-cache.js, and a line in each reader: app.js,
//    chat-goal.js, editor-autosave.js, account-mode.js). It must run before the first module reads what is stored, or
//    the page draws the chat of whoever used the browser before, so it cannot be a lazy group.
//    2911 (2026-12-31, +5.4 KB): a page that shows another account's screen (account_view.py) names that view on every
//    request and socket from its very first one (account-mode.js, app.js, chat-upload.js), and the viewer's own copies
//    wait aside before the first module reads any (chat-cache.js). The bar and the sheet are the lazy group "accountview".
//    2893 (2026-12-31, +1.8 KB): a chat that turns out to be another account's (app.js): the page leaves it, gives back
//    the words typed there and names the read-only viewer. The server says so while a chat opens or a message is sent, so
//    this is start-up code by nature.
const CEILING = 2911 * 1024;
const size = eager.reduce((sum, f) => sum + fs.statSync(path.join(ROOT, "dashboard", f)).size, 0);
check("start-up JS stays under " + Math.round(CEILING / 1024) + " KB (3,572 KB before 2026-11-23, 3,208 KB after)", size <= CEILING,
  Math.round(size / 1024) + " KB in " + eager.length + " files");
console.log("     start-up JS: " + Math.round(size / 1024) + " KB in " + eager.length + " files");

console.log(fails.length ? "\nFAILED (" + fails.length + ")" : "\nALL PASS");
process.exit(fails.length ? 1 : 0);
