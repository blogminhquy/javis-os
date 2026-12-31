// 2026-12-31: the Team page with people (dashboard/team-people.js, teams.js): one page for the owner and for everybody a
// pack puts in a team. What the owner sees with no such pack is covered by the older test_team*.js files.
//
//     python tests/run.py --js team_page_people_ui -v
"use strict";
const fs = require("fs");
const path = require("path");
const ROOT = path.join(__dirname, "..", "..");
const read = (f) => fs.readFileSync(path.join(ROOT, "dashboard", f), "utf8");
const vi = JSON.parse(read("i18n/vi.json")), en = JSON.parse(read("i18n/en.json"));
let member = false, slots = [];
global.window = { JavisAccount: { member: () => member, user: () => (member ? "vy" : "owner"), avatarUrl: (u) => (/^\/accounts\//.test(u || "") ? u : "") },
  t: (k, o) => { let s = vi[k] === undefined ? k : vi[k]; for (const x in o || {}) s = s.split("{" + x + "}").join(o[x]); return s; },
  ic: (n) => '<i data-ic="' + n + '"></i>' };
const People = require(path.join(ROOT, "dashboard", "team-people.js"));
window.JavisTeamPeople = People;
const TM = require(path.join(ROOT, "dashboard", "teams.js")), TP = require(path.join(ROOT, "dashboard", "team-picker.js"));
const L = require(path.join(ROOT, "dashboard", "rail-layout.js"));
const src = read("teams.js"), css = read("console.css"), icons = JSON.parse(read("icons.manifest.json"));

let fails = 0;
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || extra === undefined ? "" : "  " + (typeof extra === "string" ? extra : JSON.stringify(extra)).slice(0, 600)));
  if (!cond) fails++;
}
const X = '<img src=x onerror="1">';
const people = [{ user_id: "owner", name: "Quý", role: "owner", you: true }, { user_id: "tam", name: "Tâm " + X, role: "lead", remove: true },
  { user_id: "vy", name: "Vy", role: "member", remove: true, avatar: "/accounts/vy/avatar" }];
const asSeenBy = (uid, may) => people.map((p) => Object.assign({}, p, { you: p.user_id === uid, remove: !!may && p.role !== "owner" && p.user_id !== uid }));
const team = { team_id: "t1", name: "Bán hàng", status: "active", people_on: true, leader_key: "k-kho", people,
  members: [{ agent_key: "k-kho", slug: "kho", name: "Trợ lý kho", status: "active" }, { agent_key: "k-ban", slug: "ban", name: "Tư vấn", status: "active" }] };
const forVy = Object.assign({}, team, { people: asSeenBy("vy"), inside: true, leave: true, leader_key: "kho",
  members: [{ agent_key: "kho", slug: "kho", name: "Trợ lý kho", status: "active" }], may: { enter: true, send: true, files: true, agents: true } });
const ctx = (who, more) => Object.assign({ people: who === "owner" ? people : forVy.people, peopleOn: true, me: who, member: who !== "owner", teamId: "t1",
  members: who === "owner" ? team.members : forVy.members, authors: {}, byId: {} }, more || {});

// ---- words ----
const mine = Object.keys(vi).filter((k) => /^teams\.(people|ai|gone)\.|^teams\.(takedown|head_n_)/.test(k));
check("every new word is in both languages, with no long dash", mine.length > 45 && mine.every((k) => en[k] && !/[\u2013\u2014]/.test(vi[k] + en[k])),
  mine.filter((k) => !en[k]));
const used = [...new Set((read("team-people.js") + src + read("team-picker.js")).match(/"teams\.(?:people|ai|gone|pick)[a-z0-9_.]*[a-z0-9]"/g).map((x) => x.slice(1, -1)))];
check("every word asked for is there", used.every((k) => vi[k] && en[k]), used.filter((k) => !vi[k]));
const drawn = [...new Set((read("team-people.js").match(/\bic\("([a-z0-9-]+)"\)/g) || []).map((x) => x.slice(4, -2)))].concat(["users", "pencil", "user-plus", "log-out", "star", "user"]);
const have = JSON.stringify(icons);
check("every icon is in the app's own set", drawn.length > 12 && drawn.every((n) => have.includes('"' + n + '"')), drawn.filter((n) => !have.includes('"' + n + '"')));

// ---- a message ----
const said = { id: 7, ts: 5, author_kind: "member", author_ref: "tam", author_name: "Tâm " + X, author_role: "lead", content: "Chào @Vy\n" + X, down: true,
  meta: { people: ["vy"], files: [{ id: "f1", name: "a&b.xlsx" }, { id: "f2", name: X + ".png", image: true }, { name: "cu.md" }] } };
let h = TM.messageHtml(said, ctx("owner"));
check("a person's message: name, badge, words as they were typed", h.includes(vi["teams.people.lead"]) && h.includes("&lt;img src=x") && !h.includes("<img src=x"), h);
check("the owner may take it down, never pin it or react to it", h.includes('data-takedown="7"') && !h.includes("data-decision") && !h.includes("tm-rx"), h);
check("its files open by id, one without an id is only a name", h.includes("/teams/t1/shared/f1") && h.includes("/teams/t1/shared/f2") && h.includes("a&amp;b.xlsx")
  && h.includes("is-plain") && !/href="[^"]*cu\.md/.test(h), h);
check("the @ name of a person is marked", /tm-at[^>]*>@Vy</.test(h), h);
member = true;
h = TM.messageHtml(said, ctx("vy"));
check("for the person it names: told so, its files through their own route", h.includes(vi["teams.people.names_you"]) && h.includes("/me/teams/t1/shared/f1"), h);
h = TM.messageHtml({ id: 8, author_kind: "owner", author_name: "Quý", author_role: "owner", content: "Cả nhà nhé", meta: { people: ["vy"] } }, ctx("vy"));
check("the owner is one of the people there: a name and a badge, on the left", h.includes(">Quý<") && h.includes(vi["teams.people.owner"]) && h.includes("tm-msg-person")
  && !h.includes("tm-msg-owner") && h.includes(vi["teams.people.names_you"]), h);
h = TM.messageHtml({ id: 9, author_kind: "member", author_ref: "vy", author_name: "Vy", author_role: "member", mine: true, content: "Dạ", meta: {} }, ctx("vy"));
check("their own words stand on the right, with no name", h.includes("tm-msg-owner") && !h.includes("tm-who"), h);
const answer = { id: 10, author_kind: "member", author_ref: "vy", author_name: "Trợ lý kho", agent: { slug: "kho", name: "Trợ lý kho" }, asked_by: { name: "Vy", you: true }, content: "Còn 12 đôi", meta: {} };
h = TM.messageHtml(answer, ctx("vy"));
check("an AI coworker's answer to them says whose rights it used", h.includes(vi["teams.ai.tag"]) && h.includes(vi["teams.ai.by_you"]) && !h.includes("tm-msg-owner"), h);
h = TM.messageHtml(Object.assign({}, answer, { asked_by: { name: "Vy " + X } }), ctx("owner"));
check("and to anybody else by name", h.includes("Theo quyền của Vy &lt;img"), h);
h = TM.messageHtml({ id: 11, author_kind: "agent", author_ref: "kho", content: "Xong", meta: { asks_owner: true } }, ctx("vy"));
check("a coworker's message to the owner is not a call to somebody else, and has no pin, reaction or settings for them", !h.includes("tm-asks") && !h.includes("data-decision")
  && !h.includes("tm-rx") && !h.includes("data-agent-edit") && h.includes(vi["teams.ai.tag"]), h);
h = TM.messageHtml(said, ctx("vy", { readOnly: true }));
check("who only reads has no reply button", !h.includes("data-reply") && h.includes("data-copy"), h);
check("a message taken down is a line that says who took down whose, never its words", ["mine", "own", ""].every((k) => {
  const g = TM.messageHtml(Object.assign({}, said, { gone: k === "mine" ? { mine: true, own: false, name: "Quý" } : k ? { own: true, name: "Tâm" } : { name: "Quý" } }), ctx("vy"));
  return g.includes("tm-gone") && !g.includes("Chào") && !g.includes("tm-bubble") && !g.includes("<img src=x");
}));
h = TM.messageHtml({ id: 12, author_kind: "system", event: "joined", content: "Hà đã vào team " + X, meta: {} }, ctx("vy"));
check("a line about who came in is a small line", h.includes("tm-event") && h.includes("&lt;img") && !h.includes("tm-bubble"), h);

// ---- the lists ----
const P = (function () { const kit = { tw: window.t, esc: (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])), ic: window.ic,
  personAva: (n) => "<b>" + String(n).charAt(0) + "</b>", agentAva: () => "<b>A</b>", fold: TM.foldName, fileUrl: (t, f) => "/x/" + t + "/" + f + "?b=1", fileTile: () => "", linkRow: (l) => "<li>" + l.url + "</li>", sizeText: (n) => n + " B",
  timeHtml: () => "", splitQuote: (x) => ({ quote: null, rest: x }), isLong: () => false, marks: (x) => ({ html: x }) };
  return People.make(kit); })();
h = P.peopleHtml(team, { open: "vy" }, { people: true, manage: true });
check("the owner opens a person: make lead, take out", h.includes('data-person-role="lead" data-uid="vy"') && h.includes('data-person-out="vy"') && h.includes("data-people-add"), h);
check("nobody touches the owner's own row", !h.includes('data-person="owner"'), h);
h = P.peopleHtml(Object.assign({}, team, { everywhere: true, people: people.map((p) => Object.assign({}, p, { remove: false })) }), { open: "vy" }, { people: true, manage: true });
check("the company's team: nobody is added or taken out by hand", !h.includes("data-people-add") && !h.includes("data-person-out") && h.includes('data-person-role="lead"') && h.includes(vi["teams.people.everywhere"]), h);
h = P.peopleHtml(Object.assign({}, team, { people: asSeenBy("tam", true) }), { open: "vy" }, { people: true });
check("a lead takes people out but names no lead", h.includes('data-person-out="vy"') && !h.includes("data-person-role"), h);
h = P.tabHtml(forVy, {});
check("a member changes nothing there: no buttons but leave and the switch for new messages", !/data-(person|people-add|leader|remove|delete-team|team-archive)\b/.test(h) && !h.includes("tm-add-open")
  && h.includes("data-team-leave") && h.includes("data-notify"), h);
check("the pack's part comes first for them", h.indexOf("data-page-slot") === h.indexOf("data-page-slot=\"team.settings\"") && h.indexOf("data-page-slot") < h.indexOf("tm-ppl"), h);
h = P.tabHtml(Object.assign({}, forVy, { may: { manage: true, people: true }, leave: true }), { brainMine: true });
check("who runs the brain gets the coworkers, the name and the end of the team too", ["tm-add-open", 'data-team-field="name"', "data-team-archive", "data-delete-team"].every((x) => h.includes(x)), h);
check("but not of the company's team", !P.tabHtml(Object.assign({}, forVy, { everywhere: true, may: { manage: true } }), {}).includes("data-delete-team"));
const many = { add: Array.from({ length: 9 }, (_, i) => ({ user_id: "u" + i, name: "Người " + i })).concat([{ user_id: "d", name: "Đào Ánh" }]), query: "dao anh" };
check("the list to add from is searched without accents", (P.addRows(many).match(/data-person-add/g) || []).length === 1 && P.addRows(many).includes('data-person-add="d"'), P.addRows(many));
h = P.jobsHtml({ running: [{ id: "j", title: X, agents: ["kho"] }], waiting: [], blocked: [{ id: "b", title: "Chờ" }], finished: [{ id: "f", title: "Bỏ", cancelled: true }] }, forVy.members);
check("jobs are something to read, not to press", !/<button|<a /.test(h) && h.includes("&lt;img") && h.includes("is-hold") && h.includes("is-off"), h);
check("the job pill opens for everybody", TM && P.stripHtml({ running: [{ id: "j", title: "Kiểm kho" }] }, [], false).includes("data-strip") && P.stripHtml({ blocked: [{}] }, [], false) === "");
check("nothing of what people sent is drawn on the owner's tab before there is some", P.sharedHtml({ files: [], links: [] }, "t1", true) === "" && P.sharedHtml(null, "t1", true) === "");
check("names to mention: coworkers first, then people, never oneself", P.pool(forVy).map((x) => x.agent_key).join() === "kho,u:owner,u:tam", P.pool(forVy));
const sc = TM.mentionScan("@Tâm và @Trợ lý kho", P.pool(Object.assign({}, forVy, { people: [{ user_id: "tam", name: "Tâm", role: "lead" }] })), []);
check("@ finds people and coworkers alike", sc.keys.slice().sort().join() === "kho,u:tam", sc);

// ---- what the page does for whom ----
check("with no people nothing of this is there", P.people({ people: people }).length === 0 && TM.headLine({ members: team.members, leader_key: "k-kho" }).indexOf("người") < 0);
check("the head counts both", TM.headLine(team) === "3 người · 2 cộng sự", TM.headLine(team));
h = TM.teamListHtml([Object.assign({}, forVy, { faces: [], counts: { blocked: 1 }, last: { author_kind: "owner", author: "Quý", text: "Chào" }, unread: { n: 0 } })], "", {});
check("in their list the owner is a name, and a job that waits is not theirs", h.includes("Quý: Chào") && !h.includes(vi["teams.needs_you"]), h);
check("a team they run without being in it shows no words of it", TM.previewText({ inside: false, last: null }) === vi["teams.people.not_inside"]);
check("every request of somebody else goes to /me", /if \(url\.indexOf\("\/teams"\) === 0 && isMember\(\)\) url = "\/me" \+ url;/.test(src));
check("@all is the owner's", /return sc\.all && isMember\(\) \? mentionScan\(withoutAll\(text\)/.test(src));
check("their files go to the team, not into the brain", /function uploadToTeam[\s\S]{0,700}\/me\/teams\//.test(src) && src.includes("if (isMember()) return uploadToTeam(file, a);"));
check("being put out of a team closes it on the page", src.includes('if (d.type === "team_state" && d.gone && d.team_id === S.activeId) closeGone(d.team_id);'));
member = false;
h = TM.teamTabHtml(team, [], { people: {} });
check("the owner's tab: people, coworkers, the pack's part, then the settings of before", ["teams.people.title", "teams.ai.title"].every((k) => h.includes(vi[k])) &&
  h.indexOf("data-people-add") < h.indexOf("tm-add-open") && h.indexOf("tm-add-open") < h.indexOf("data-page-slot") && h.indexOf("data-page-slot") < h.indexOf("tm-form"), h);
h = TM.teamTabHtml(Object.assign({}, team, { members: [], leader_key: null }), [], { people: {} });
check("a team of people only has nothing to say about a deputy or how far coworkers go", !h.includes("tm-levels") && !h.includes("data-work-mode") && !TM.bannersHtml(Object.assign({}, team, { members: [], leader_key: null }), 0), h);
h = TM.teamTabHtml(Object.assign({}, team, { everywhere: true }), [], { people: {} });
check("the company's team is not archived, deleted, paused or pinned", !/data-delete-team|data-team-archive|tm-pause-toggle|tm-pin-toggle/.test(h), h);
h = TM.teamTabHtml(Object.assign({}, team, { people_on: false }), [], {});
check("no people: the tab of before, with no place for a pack", !h.includes("data-page-slot") && !h.includes("data-people-add"));

// ---- the create box ----
const st = { mode: "create", selected: [], leader: "", people: true, name: "" };
check("a team of people only needs a name", !TP.canSubmit(st) && TP.canSubmit(Object.assign({}, st, { name: "Giao hàng" })) && !TP.canSubmit(Object.assign({}, st, { people: false, name: "Giao hàng" })));
h = TP.html(Object.assign({}, st, { plain: true, brains: [{ name: "a", label: "A" }, { name: "b", label: "B" }], brain: "b" }), []);
check("somebody else picks a brain they run, and no documents", h.includes("tmp-brain-pick") && /value="b" selected/.test(h) && !h.includes("tmp-docs"), h);
check("one brain: nothing to pick", !TP.html(Object.assign({}, st, { plain: true, brains: [{ name: "a" }] }), []).includes("tmp-brain-pick"));

// ---- the menu, the dot, the files of the page ----
L.setMemberExtra(["teams"]); check("Team is in the menu once they are in one", L.memberPage("teams")); L.setMemberExtra([]); check("and not before", !L.memberPage("teams"));
check("their page loads only Team's own files", /defineProperty\(NHOM_TRANG, "teams", \{ enumerable: true, get: \(\) => isMember\(\) \? \["teams"\] : \["congviec", "teams"\] \}\)/.test(read("console.js")));
const lazy = JSON.parse(/<script[^>]*id="javis-lazy"[^>]*>([\s\S]*?)<\/script>/.exec(read("index.html"))[1]);
const order = lazy.teams.map((x) => x.replace(/^.*\/|\?.*$/g, ""));
check("in the order they need each other", ["page-slots.js", "team-picker.js", "team-people.js"].every((x) => order.indexOf(x) >= 0 && order.indexOf(x) < order.indexOf("teams.js")), order);
check("giving somebody a task is offered on this page as on the owner's, never to one who only reads", (src.match(/data-give=""/g) || []).length === 1 && src.includes(": \"\") + give +")
  && P.messageHtml(said, ctx("vy"), false, false, "<u>give</u>").includes("<u>give</u>") && !P.messageHtml(said, ctx("vy", { readOnly: true }), false, false, "<u>give</u>").includes("<u>give</u>"));
const block = css.slice(css.indexOf("Team with people (2026-12-31"), css.indexOf("The same scene behind the other empty starting screens"));
check("what one reads in the panel is 16px or more, the switch and the buttons are big enough to press", /\.tm-ph \{[^}]*font-size: 16px/.test(block) && /\.tm-ppl \.tmp-badge \{[^}]*font-size: 16px/.test(block)
  && /\.tm-pnote \{[^}]*font-size: 16px/.test(block) && /\.tm-wide \{[^}]*min-height: 48px/.test(block) && /\.tm-onerow \{[^}]*min-height: 56px/.test(block));

if (fails) { console.log(fails + " FAIL"); process.exit(1); }
console.log("all Team page checks passed");
