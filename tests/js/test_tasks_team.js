// "Of the team" on the Tasks page (tasks-team.js, 2026-12-31): the model of people and what is drawn from it.
// Run: node tests/js/test_tasks_team.js
"use strict";
const fs = require("fs"), path = require("path");
const D = path.join(__dirname, "..", "..", "dashboard");
const T = require(path.join(D, "tasks.js"));
const vi = JSON.parse(fs.readFileSync(path.join(D, "i18n", "vi.json"), "utf8"));
global.window = {};
const M = require(path.join(D, "tasks-team.js"));

let fails = 0;
function check(name, cond, seen) { console.log((cond ? "ok   " : "FAIL ") + name + (cond || seen === undefined ? "" : "  <<" + JSON.stringify(seen) + ">>")); if (!cond) fails++; }

const TD = "2026-12-31", sec = (h, m) => Math.floor(new Date(2026, 11, 31, h, m || 0).getTime() / 1000);
const task = (id, title, x) => Object.assign({ id, title, status: "open", date: TD, time: "", repeat: null, subs: [], done_dates: {}, created: sec(8), given: { by: "owner", at: sec(9) }, may: true, log: [] }, x);
const board = {
  on: true, me: "owner", names: { an: "An", binh: "Bình", chi: "Chi", dung: "Dung <b>" }, faces: {},
  teams: [{ id: "t1", name: "Kho" }, { id: "t2", name: "Bán hàng" }], give: [{ id: "an" }, { id: "binh" }],
  people: [
    { id: "an", teams: ["t1"], tasks: [task("a1", "Soạn đơn", { state: "doing", state_at: sec(14) }), task("a2", "Xong rồi", { status: "done", done_at: sec(10) })] },
    { id: "binh", teams: ["t1", "t2"], tasks: [task("b1", "Đóng hàng", { state: "stuck", state_at: sec(14, 30), why: "Hết thùng <img src=x>" }), task("b2", "Gửi bảng kê", { date: "2026-12-29" })] },
    { id: "chi", teams: [], tasks: [task("c1", "Tự ghi", { given: null, may: false }), task("c2", "Tuần sau", { date: "2027-01-05" })] },
    { id: "dung", teams: ["t2"], open: false, tasks: [task("d1", "Báo giá", { state: "back", state_at: sec(9), why: "Không phải việc của em" })] }],
};

const m = M.build(board, TD, "15:20", T.mineModel, {});
const by = (id) => m.people.find((p) => p.id === id);
check("stuck and handed back people come first, then doing, then the rest", m.people.map((p) => p.id).join() === "binh,dung,an,chi", m.people.map((p) => p.id));
check("the number on the tab counts what needs you: stuck, handed back, late", m.need === 3, m.need);
check("a person's lists: stuck, late, done today", by("binh").sum.stuck.length === 1 && by("binh").sum.over.length === 1 && by("an").sum.done.length === 1);
check("done today 1 of 2 for An", by("an").sum.done.length + "/" + by("an").sum.all === "1/2");
check("a task for next week waits, it is not due today", by("chi").sum.later.length === 1 && by("chi").sum.due === 1, by("chi").sum);
check("ids name the account, so nothing mixes with the page's own tasks", !!m.byId["t:an:m:a1"] && m.byId["t:an:m:a1"].pid === "an");
const rep = M.build({ on: true, people: [{ id: "an", teams: [], tasks: [task("r1", "Mỗi thứ hai", { date: "2026-12-28", repeat: { unit: "week", n: 1, days: [1] } })] }], give: [] }, TD, "15:20", T.mineModel);
check("a repeat that is not due today still opens from a link that names the task", !!rep.byId["t:an:m:r1"] && rep.byId["t:an:m:r1"].raw.id === "r1", Object.keys(rep.byId));
check("a task just taken back is hidden while its undo is open", M.build(board, TD, "15:20", T.mineModel, { "t:binh:m:b1": 1 }).people.find((p) => p.id === "binh").sum.stuck.length === 0);
check("no provider that answers for people's tasks: no tab", M.build({ on: false }, TD, "15:20", T.mineModel).show === false);
check("nobody to see and nobody to give to: no tab either", M.build({ on: true, people: [], give: [] }, TD, "15:20", T.mineModel).show === false);
check("a repeating task is stuck only on its day", M.stateOf({ date: "2027-01-01", raw: { repeat: { freq: "day" }, state: "stuck" } }, TD) === "" && M.stateOf({ date: TD, raw: { repeat: { freq: "day" }, state: "stuck" } }, TD) === "stuck");
check("a person's color stays the same", M.colorOf("an") === M.colorOf("an") && /^#/.test(M.colorOf("")));

// ---- drawing ----
const used = {};
let S, phone = true;
const esc = (s) => String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
const C = {
  S: () => S, esc, ic: (n, c) => `<i data-ic="${n}" class="${c || ""}"></i>`, isPhone: () => phone, today: () => TD,
  tw: (k, v) => { used[k] = 1; let s = vi[k]; if (s === undefined) { check("the words have the key " + k, false); s = k; } for (const x in v || {}) s = s.split("{" + x + "}").join(v[x]); return s; },
  isoOf: (d) => d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0"),
  hmOf: (d) => String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0"),
  shortDate: (s) => +s.slice(8) + "/" + +s.slice(5, 7), dayLabel: (s) => s, whenIso: (d, t) => d + (t ? ", " + t : ""), repHuman: () => "", menuButtons: () => "", noteLinks: () => "", subsHtml: () => "",
  sheetFrame: (t, b) => `<h3>${esc(t)}</h3>` + b, find: (id) => m.byId[id],
};
const P = window.JavisTasksTeam.create(C);
const fresh = (x) => { S = Object.assign({ tm: m, q: "", tg: "", sel: null, form: { people: ["an"] }, my: { names: {}, me: "an" }, phone: { screen: "home" } }, x); };
fresh();
let h = P.home();
check("the tab draws a card per person", ["an", "binh", "chi", "dung"].every((id) => h.split('data-pl="p:' + id + '"').length === 2));
check("one chip per team, and one for everybody", (h.match(/nv-tchip"/g) || []).length === 3);
check("what a person wrote is text, never markup", !/<img src=x>/.test(h) && /&lt;img src=x&gt;/.test(h) && !/Dung <b>/.test(h));
fresh({ tg: "t2" });
check("a team's chip leaves only its people", !/data-pl="p:an"/.test(P.home()) && /data-pl="p:binh"/.test(P.home()));
fresh({ q: "đóng" });
check("the search looks in tasks and names", /data-pl="p:binh"/.test(P.home()) && !/data-pl="p:an"/.test(P.home()));
fresh();
h = P.view("p:binh");
check("a person's page: stuck first, then late", h.indexOf("Đóng hàng") > 0 && h.indexOf("Đóng hàng") < h.indexOf("Gửi bảng kê"));
check("a locked account says so on its card", P.home().indexOf(vi["nv.tm.locked"]) > 0);
check("somebody no longer seen: a line, not a blank page", P.view("p:khong").indexOf(vi["nv.tm.gone"]) > 0);

h = P.detail(m.byId["t:binh:m:b1"], true);
check("a stuck task shows the reason, a reply box, a new date and another person", /nv-twhy/.test(h) && /data-treply/.test(h) && /data-act="pick-date"/.test(h) && /data-act="tm-to"/.test(h));
h = P.detail(m.byId["t:dung:m:d1"], true);
check("a task handed back can be given again", /data-act="tm-again"/.test(h));
h = P.detail(m.byId["t:chi:m:c1"], true);
check("a task the person wrote for itself can be answered, never changed", /data-treply/.test(h) && !/nv-titleed|tm-to|pick-date|nv-ta"/.test(h) && P.menu(m.byId["t:chi:m:c1"]).length === 0 && h.indexOf(vi["nv.tm.self"]) > 0);

// The person's own side.
const mine = T.mineModel({ tasks: [task("x1", "Gọi khách $& <b>", { state: "stuck", state_at: sec(14), why: "Máy $& hỏng" }), task("x2", "Mua giấy", { given: null, private: true, state: "stuck", state_at: sec(14), why: "Hết $& tiền" })] }, TD, "15:20");
h = P.mine(mine.items.find((i) => i.raw.id === "x1"), true, "");
check("a given task: done, go on, ask, hand back; its title is not a field", /data-act="check"/.test(h) && /data-act="my-start"/.test(h) && /data-treply/.test(h) && /data-act="my-back"/.test(h) && !/nv-titleed/.test(h));
check("a given task does not say who gave it", h.indexOf(vi["nv.tm.given"]) > 0 && h.indexOf("owner") < 0);
h = P.mine(mine.items.find((i) => i.raw.id === "x2"), true, "<head></head><!--state--><rest></rest>");
check("an own task keeps the page's own detail, with the state in its place", /^<head><\/head><div class="nv-twhy">.*Hết \$&amp; tiền.*<rest><\/rest>/.test(h), h);
check("an own private task says so", P.mineTags(mine.items.find((i) => i.raw.id === "x2")).indexOf(vi["nv.tm.private"]) > 0);

// Choosing people.
fresh();
h = P.peopleSheet({ id: "new" });
check("choosing people: only those one may give to, the chosen ones ticked", (h.match(/data-act="tm-pick"/g) || []).length === 2 && /aria-checked="true"/.test(h) && /aria-checked="false"/.test(h));
h = P.peopleSheet({ id: "t:an:m:a1" });
check("moving a task leaves out who has it", !/data-v="an"/.test(h) && /data-v="binh"/.test(h));
phone = false;
check("wide: the column lists teams and people", /g:t1/.test(P.side((ic, l, n, v) => `<b>${v}</b>`)) && /p:an/.test(P.side((ic, l, n, v) => `<b>${v}</b>`)));

// ---- words and files ----
const en = JSON.parse(fs.readFileSync(path.join(D, "i18n", "en.json"), "utf8"));
const src = ["tasks-team.js", "tasks.js", "task-cards.js", "teams.js", "member-background.js"].map((f) => fs.readFileSync(path.join(D, f), "utf8")).join("\n");
const keys = Object.keys(vi).filter((k) => k.startsWith("nv.tm."));
check("every word is there in both languages", keys.every((k) => en[k]), keys.filter((k) => !en[k]));
check("no word is left over", keys.every((k) => src.includes('"' + k + '"')), keys.filter((k) => !src.includes('"' + k + '"')));
check("no dash a person can see", !keys.some((k) => /[\u2013\u2014]/.test(vi[k] + en[k])));
const html = fs.readFileSync(path.join(D, "index.html"), "utf8");
check("tasks-team.js comes before tasks.js, in the group of the Tasks page", /"nhiemvu": \[[^\]]*tasks-team\.js\?v=\d+",\s*"\/static\/tasks\.js/.test(html));

console.log(fails ? "\n" + fails + " FAILED" : "\nALL PASS");
process.exit(fails ? 1 : 0);
