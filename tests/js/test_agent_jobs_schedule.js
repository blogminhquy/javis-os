// Scheduled jobs and a folded Done list in an assistant's Jobs tab (owner, 2026-12-02: a recurring job of the website
// assistant ran on the Tasks page but not in the assistant's tab, and finished jobs filled the tab instead of being
// tucked away like the archive).
//
//     python tests/run.py --js agent_jobs_schedule -v
"use strict";
const fs = require("fs");
const path = require("path");
const ROOT = path.join(__dirname, "..", "..");
const vi = JSON.parse(fs.readFileSync(path.join(ROOT, "dashboard", "i18n", "vi.json"), "utf8"));
const en = JSON.parse(fs.readFileSync(path.join(ROOT, "dashboard", "i18n", "en.json"), "utf8"));
const AJ = require(path.join(ROOT, "dashboard", "agent-jobs.js"));
AJ.setStrings(vi);

let fails = 0;
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || !extra ? "" : "  " + String(extra).slice(0, 600)));
  if (!cond) fails++;
}
const T = (k, vars) => String(vi[k]).replace(/\{(\w+)\}/g, (m, n) => (vars && n in vars ? vars[n] : m));

// Every new key exists in both languages, without a long dash.
const keys = ["ajobs.src.schedule", "ajobs.srcf.schedule", "ajobs.next.sched_next", "ajobs.next.sched_paused",
  "ajobs.next.loop_off", "ajobs.next.loop_paused", "ajobs.when_tomorrow", "ajobs.repeat_min", "ajobs.repeat_hours",
  "ajobs.sched_running", "ajobs.sched_last", "ajobs.sched_err"];
check("new strings in Vietnamese and English", keys.every((k) => vi[k] && en[k]), keys.filter((k) => !vi[k] || !en[k]));
check("no long dash in them", keys.every((k) => !/[\u2013\u2014]/.test(vi[k] + en[k])));

const now = new Date(2026, 11, 2, 14, 10).getTime() / 1000;
const at = (d, h, m) => new Date(2026, 11, d, h, m).getTime() / 1000;
check("a time today reads as the hour", AJ.whenText(at(2, 15, 0), now) === "15:00", AJ.whenText(at(2, 15, 0), now));
check("tomorrow says so", AJ.whenText(at(3, 4, 0), now) === T("ajobs.when_tomorrow", { time: "04:00" }), AJ.whenText(at(3, 4, 0), now));
check("later has the date", AJ.whenText(at(5, 9, 5), now) === "09:05 05/12", AJ.whenText(at(5, 9, 5), now));

function sched(over) {
  return Object.assign({ id: "reminder:r1", source: "schedule", source_id: "r1", source_label: "",
    title: "javisos.com - Viết và đăng bài ngày", status: "pending", bucket: "waiting", roles: [], kind: "schedule",
    repeat: { text: "4:00, 5:00, 6:00 mỗi ngày" }, result: "", reason: "", last_error: "",
    next: { code: "sched_next", at: at(2, 15, 0), now: now }, failed: false, cancelled: false, updated_at: at(2, 14, 0),
    open: { kind: "tasks" }, cancel: null, priority: null }, over || {});
}
const ui = { now: now, canVerify: true };
let h = AJ.jobHtml(sched(), ui);
check("the card names the job and its source", h.includes("javisos.com - Viết và đăng bài ngày") && h.includes(vi["ajobs.src.schedule"]), h);
check("when it runs next", h.includes(T("ajobs.next.sched_next", { when: "15:00" })), h);
check("how it repeats", h.includes("4:00, 5:00, 6:00 mỗi ngày"), h);
check("when it last ran", h.includes(T("ajobs.sched_last", { when: T("noti.ago_min", { count: 10 }) })), h);
check("Open leads to the Tasks page; no Done, verify or cancel button", h.includes('data-aj-open="reminder:r1"')
  && !h.includes("data-aj-archive") && !h.includes("data-aj-verify") && !h.includes("data-aj-cancel"), h);
h = AJ.jobHtml(sched({ bucket: "running", next: null }), ui);
check("running now: In progress and says so", h.includes(vi["ajobs.b.running"]) && h.includes(vi["ajobs.sched_running"]), h);
h = AJ.jobHtml(sched({ last_error: "Timeout" }), ui);
check("a failed last run is said plainly", h.includes(T("ajobs.sched_err", { why: "Timeout" })) && !h.includes(vi["ajobs.failed"]), h);
h = AJ.jobHtml(sched({ id: "loop:x", kind: "loop", repeat: { every_min: 120 }, next: { code: "loop_off" } }), ui);
check("a loop: every 2 hours, switched off", h.includes(T("ajobs.repeat_hours", { n: 2 })) && h.includes(vi["ajobs.next.loop_off"]), h);
check("every 30 minutes", AJ.repeatText({ repeat: { every_min: 30 } }) === T("ajobs.repeat_min", { n: 30 }));
check("paused, stopped by itself", AJ.nextText({ next: { code: "sched_paused" } }) === vi["ajobs.next.sched_paused"]
  && AJ.nextText({ next: { code: "loop_paused" } }) === vi["ajobs.next.loop_paused"]);

// The tab: the source picker has the new source; Done folds away and opens on click.
const done = (i) => ({ id: "run:" + i, source: "auto", title: "", title_code: "scan", bucket: "done", kind: "auto_run",
  roles: [], outcome: { code: "said" }, result: "", updated_at: now - 3600, open: null });
const data = { jobs: [sched(), done(1), done(2)], counts: { running: 0, waiting: 1, needs_you: 0, done: 5 },
  source_counts: { team: 0, chat: 0, auto: 5, workflow: 0, schedule: 1 }, errors: [], archived: [], next: "3" };
h = AJ.html(data, {});
check("the source picker lists Scheduled jobs with their count", h.includes(vi["ajobs.srcf.schedule"] + " (1)"), h);
check("All sources counts them too", h.includes(vi["ajobs.srcf.all"] + " (6)"), h);
check("the scheduled job shows at once", h.includes("javisos.com - Viết và đăng bài ngày"), h);
check("Done is one folded line with its count", h.includes("aj-done-toggle") && h.includes('aria-expanded="false"')
  && h.includes(vi["ajobs.b.done"] + ' <span class="aj-n">5</span>') && !h.includes(vi["ajobs.run.out.said"]), h);
check("no See more under a folded Done", !h.includes("aj-more"), h);
h = AJ.html(data, { doneOpen: true });
check("opened: the finished jobs and See more", h.includes('aria-expanded="true"') && h.includes(vi["ajobs.run.out.said"])
  && h.includes("aj-more"), h);
h = AJ.html(data, { filter: "done" });
check("choosing the Done status lists them without a fold", !h.includes("aj-done-toggle") && h.includes(vi["ajobs.run.out.said"]), h);
h = AJ.html({ jobs: [done(1)], counts: { done: 1 }, source_counts: { auto: 1 }, errors: [], archived: [] }, {});
check("only finished jobs: not the empty message, the folded line", !h.includes(vi["ajobs.empty"]) && h.includes("aj-done-toggle"), h);

// The click opens the fold and remembers it.
{
  const store = {};
  global.localStorage = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };
  global.window = { t: undefined, addEventListener() {}, removeEventListener() {}, dispatchEvent() {} };
  global.document = { activeElement: null, addEventListener() {}, removeEventListener() {}, visibilityState: "visible" };
  global.CustomEvent = function () {};
  let listener = null;
  const host = { isConnected: true, innerHTML: "", contains: () => true, querySelector: () => null,
    addEventListener(type, fn) { if (type === "click") listener = fn; } };
  global.fetch = () => Promise.resolve({ json: () => Promise.resolve(Object.assign({ ok: true }, data)) });
  const inst = AJ.mount(host, { slug: "khoi", name: "Khôi", brain: () => "brain" });
  setTimeout(() => {
    check("starts folded", host.innerHTML.includes('aria-expanded="false"'), host.innerHTML.slice(0, 200));
    const btn = { dataset: {}, classList: { contains: (c) => c === "aj-done-toggle" || c === "aj-arch-toggle" } };
    listener({ target: { closest: () => btn } });
    check("a click opens it", host.innerHTML.includes('aria-expanded="true"'), host.innerHTML.slice(0, 200));
    check("and it is remembered", store["javis.ajobs.done_open"] === "1", store);
    const again = AJ.mount(host, { slug: "lan", name: "Lan", brain: () => "brain" });
    setTimeout(() => {
      check("another assistant's tab opens the same way", host.innerHTML.includes('aria-expanded="true"'), host.innerHTML.slice(0, 200));
      if (inst && inst.destroy) inst.destroy();
      if (again && again.destroy) again.destroy();
      console.log(fails ? "\n" + fails + " FAILED" : "\nall ok");
      process.exit(fails ? 1 : 0);
    }, 20);
  }, 20);
}
