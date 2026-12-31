// Tasks people give each other in a team chat (task-cards.js, 2026-12-31): the card, what it asks the server, the form.
// Run: node tests/js/test_task_cards.js
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm");
const D = path.join(__dirname, "..", "..", "dashboard");
const vi = JSON.parse(fs.readFileSync(path.join(D, "i18n", "vi.json"), "utf8"));
let fails = 0;
function check(name, cond, seen) { console.log((cond ? "ok   " : "FAIL ") + name + (cond || seen === undefined ? "" : "  <<" + JSON.stringify(seen) + ">>")); if (!cond) fails++; }
const wait = (n) => new Promise((r) => setTimeout(r, n));

function page(answer) {
  const asked = [], listeners = {}, els = [];
  const doc = { querySelectorAll: (q) => q === ".tt-card" ? els : [], querySelector: () => els[0] || null, addEventListener: (n, f) => { listeners["doc:" + n] = f; } };
  const win = { document: doc, addEventListener: (n, f) => { listeners[n] = f; }, ic: (n) => `<i data-ic="${n}"></i>`,
    t: (k, v) => { let s = vi[k]; if (s === undefined) { check("the words have the key " + k, false); s = k; } for (const x in v || {}) s = s.split("{" + x + "}").join(v[x]); return s; } };
  win.window = win;
  const ctx = vm.createContext(Object.assign(win, { setTimeout, clearTimeout, Date, JSON, Promise, encodeURIComponent, console,
    fetch: async (u) => { asked.push(u); const a = answer(u); return { status: a.status || 200, json: async () => a.body }; } }));
  vm.runInContext(fs.readFileSync(path.join(D, "task-cards.js"), "utf8"), ctx);
  return { win, asked, listeners, els, T: win.JavisTeamTask };
}
const card = (p, id, title, x) => Object.assign({ ref: [p, id], person: p, id, name: p.toUpperCase(), title, date: "2026-12-31", time: "17:00", repeat: null, state: "", why: "", mine: false, sees: true, over: false }, x);
const msg = { id: 7, content: "Tâm giao việc cho An, Bình.", meta: { kind: "task", task: { by: "tam", refs: [["an", "a1"], ["binh", "b1"]] } } };
const cards = { "an:a1": card("an", "a1", "Kiểm kho <b>", { state: "stuck", why: "Thiếu <chìa khoá>", mine: true }), "binh:b1": card("binh", "b1", "Kiểm kho <b>", { sees: false, state: "done" }) };
const good = (u) => ({ body: { ok: true, today: "2026-12-31", give: ["an", "binh"], names: { an: "An", binh: "Bình" }, faces: {}, cards: new URL(u, "http://x").searchParams.get("refs").split(",").filter(Boolean).map((r) => cards[r] || { ref: r.split(":"), gone: true }) } });

(async () => {
  let g = page(good), drew = 0;
  g.T.look("kho", () => { drew++; });
  let h = g.T.slot(msg, "kho", false);
  check("before the answer the card holds the message's own line", h.includes("Tâm giao việc cho An, Bình.") && !h.includes("tt-title"));
  await wait(60);
  check("one request for the way to give and both tasks", g.asked.length === 1 && decodeURIComponent(g.asked[0]).endsWith("team=kho&refs=an:a1,binh:b1"), g.asked);
  check("the chat is drawn again once, when it turns out the viewer may give", drew === 1 && g.T.may("kho") && !g.T.may("khac"));
  h = g.T.slot(msg, "kho", false);
  check("the card: the task once, a row per person, its state", h.split("Kiểm kho &lt;b&gt;").length === 2 && h.includes(vi["nv.tm.stuck"]) && h.includes(vi["nv.tm.done"]) && h.includes("Hạn 17:00 " + vi["nv.d.today_low"]), h);
  check("what people wrote is text, never markup", !h.includes("Kiểm kho <b>") && h.includes("Thiếu &lt;chìa khoá&gt;"));
  check("one's own task opens in one's own list; what the viewer may not open is no button", h.includes('data-tt-open="m:a1"') && !h.includes("t:binh:m:b1") && h.split("<button").length === 2);
  g.T.slot(msg, "kho", false); g.T.look("kho"); await wait(60);
  check("drawn again: nothing is asked twice", g.asked.length === 1);

  cards["an:a1"] = card("an", "a1", "Kiểm kho", { state: "done", mine: true });
  const el = { dataset: { team: "kho", m: /data-m="([^"]*)"/.exec(h)[1].replace(/&quot;/g, '"').replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&") }, innerHTML: h };
  g.els.push(el);
  g.listeners["javis:team-task"]({ detail: { type: "team_task", team_id: "kho", refs: [["an", "a1"]] } });
  await wait(60);
  check("a change asks for that one task and writes the card on screen again", decodeURIComponent(g.asked[1] || "").endsWith("refs=an:a1") && !el.innerHTML.includes(vi["nv.tm.stuck"]), g.asked);
  g.listeners["javis:team-task"]({ detail: { team_id: "kho", refs: [["la", "x"]] } }); g.listeners["javis:team-task"]({ detail: { team_id: "khac", refs: [["an", "a1"]] } });
  await wait(60);
  check("a change of a task nobody looks at asks nothing", g.asked.length === 2);

  delete cards["binh:b1"]; delete cards["an:a1"];
  g = page(good); g.T.slot(msg, "kho"); await wait(60);
  check("taken back: the card says so", g.T.slot(msg, "kho").includes(vi["nv.tm.card_gone"]));

  g = page(() => ({ status: 404, body: { ok: false } })); g.T.look("kho"); g.T.slot(msg, "kho"); await wait(60);
  h = g.T.slot(msg, "kho"); g.T.look("kho"); await wait(60);
  check("without the feature: a plain line, no way to give, one request", h.startsWith('<div class="tm-sys"') && !g.T.may("kho") && g.asked.length === 1, h);

  g = page(good); let form = null, group = "";
  g.win.JavisNapCham = { goi: (n, f) => { group = n; f(); } }; g.win.JavisTasks = { openGive: (o) => { form = o; } };
  g.T.look("kho"); await wait(60);
  g.T.open({ team: "kho", text: "Giữ 1 đôi" });
  check("giving opens the form of the Tasks page with the words and the people of this team", group === "nhiemvu" && form.team === "kho" && form.text === "Giữ 1 đôi" && form.give.join() === "an,binh" && form.names.an === "An");

  // The page's side.
  const teams = fs.readFileSync(path.join(D, "teams.js"), "utf8"), app = fs.readFileSync(path.join(D, "app.js"), "utf8"), html = fs.readFileSync(path.join(D, "index.html"), "utf8");
  check("the Team page: the card, the + menu, a message's own buttons", /taskCards\(\)\.slot\(m, S\.activeId, hit\)/.test(teams) && teams.split("giveActHtml(id").length === 4 && teams.includes("giveActHtml(esc(m.id))") && /mayGive\(\) \? item\('role="menuitem" data-give=""'/.test(teams));
  check("only a system message can be a card: what a person types never is", /m\.author_kind === "system" && meta\.kind === "task"/.test(teams));
  check("the socket's frame reaches the cards", /data\.type === "team_task"[\s\S]{0,120}javis:team-task/.test(app));
  check("task-cards loads with the Team page, before teams.js", /"teams": \[[^\]]*task-cards\.css[^\]]*task-cards\.js\?v=\d+",\s*"\/static\/teams\.js/.test(html));

  console.log(fails ? "\n" + fails + " FAILED" : "\nALL PASS");
  process.exit(fails ? 1 : 0);
})();
