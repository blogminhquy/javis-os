/* Reminder and loop result cards fold to one line in the chat (dashboard/chat-viec.js, 2026-12-02).

       node tests/js/test_reminder_card_fold.js

   Owner report: with 3-4 schedules a day, each result card 5-10 lines long, the conversation kept growing and the
   older part was hard to find. A reminder or loop that ran fine now folds to a one-line strip like the background-job
   strip of the top bar: its icon, the schedule's name, the run time, a caret; a tap opens it. Icons rather than words.
   A failed, blocked, asking or unverified card stays open, since that is what has to be read. */
const fs = require("fs");
const path = require("path");

const ROOT = path.join(__dirname, "..", "..");
const D = (f) => fs.readFileSync(path.join(ROOT, "dashboard", f), "utf8");
const CSS = D("style.css");
const VI = JSON.parse(D(path.join("i18n", "vi.json")));
const EN = JSON.parse(D(path.join("i18n", "en.json")));
const V = require("../../dashboard/chat-viec.js");

const fails = [];
const check = (name, cond, extra) => {
  console.log((cond ? "ok   " : "FAIL ") + name + (!cond && extra ? "  [" + String(extra).slice(0, 400) + "]" : ""));
  if (!cond) fails.push(name);
};

// A minimal stand-in for the few DOM calls chat-viec.js makes.
function fakeEl() {
  const el = {
    _html: "", _cls: new Set(), _on: {}, _attr: {},
    get innerHTML() { return this._html; }, set innerHTML(v) { this._html = String(v); },
    classList: { add: (c) => el._cls.add(c), contains: (c) => el._cls.has(c), remove: (c) => el._cls.delete(c) },
    setAttribute(k, v) { this._attr[k] = String(v); },
    insertAdjacentHTML(where, h) { this._html = where === "afterbegin" ? h + this._html : this._html + h; },
    querySelector(sel) {
      if (sel === ".bubble") return el._bubble;
      if (sel === ".viec-mo") return /class="viec-mo"/.test(el._bubble._html) ? el._open : null;
      if (sel === ".viec-pill") return /class="viec-pill"/.test(el._bubble._html) ? el._row : null;
      return null;
    },
    addEventListener(type, fn) { this._on[type] = fn; },
  };
  return el;
}
function fakeMessage(html) {
  const m = fakeEl();
  m._bubble = fakeEl(); m._bubble._html = html;
  m._open = fakeEl(); m._row = fakeEl();
  return m;
}

// 1. The block carries when the result came.
const at = new Date(2026, 11, 2, 15, 0).getTime() / 1000;
let r = V.tach('<!-- JAVIS_VIEC: {"kind":"reminder","status":"done","title":"javisos.com","id":"r1","at":"' + at + '"} -->\nDone.');
check("the run time is read from the block", r.viec && r.viec.at === at, JSON.stringify(r.viec));
check("an older block without a time still reads", V.tach('<!-- JAVIS_VIEC: {"kind":"reminder","status":"done"} -->x').viec.at === undefined);

// 2. Which cards fold.
check("a reminder that ran fine folds", V.folds({ kind: "reminder", status: "done" }));
check("a loop that ran fine folds", V.folds({ kind: "loop", status: "done" }));
for (const st of ["failed", "blocked", "timeout", "hoi", "kiem", "review", "cancelled"]) {
  check("a reminder that ended " + st + " stays open", !V.folds({ kind: "reminder", status: st }));
}
check("an unverified result stays open", !V.folds({ kind: "reminder", status: "done", acceptance_check: "unverified" }));
check("a finished Kanban job is unchanged (only schedules fold)", !V.folds({ kind: "task", status: "done" }));

// 3. The folded strip: kind icon, name, run time, caret; the page as an icon button beside it.
const now = new Date(2026, 11, 2, 18, 0).getTime();
let h = V.dauThe({ kind: "reminder", status: "done", title: "javisos.com - write posts", at: at }, now);
check("a one-line strip with a button that opens it, closed", /class="viec-head viec-strip"><button type="button" class="viec-pill" aria-expanded="false"/.test(h), h);
check("an icon for the kind, no kind label in words", /class="viec-kico"/.test(h) && h.indexOf(">" + VI["viec.reminder_done"] + "<") === -1, h);
check("the name, the run time and a caret", /class="viec-pill-txt">javisos.com - write posts</.test(h)
  && /class="viec-pill-meta">15:00</.test(h) && /class="viec-caret"/.test(h), h);
check("the kind still read out to screen readers", h.indexOf('aria-label="' + VI["viec.reminder_done"] + ": javisos.com - write posts, 15:00") !== -1, h);
check("the page is an icon button named in its tooltip", new RegExp('class="viec-mo" data-trang="selfimprove" title="' + VI["viec.mo_dinh_ky"] + '" aria-label="').test(h)
  && !/class="viec-mo"[^>]*>[^<]*<span>/.test(h), h);
check("another day adds the date", V.runTime(new Date(2026, 11, 1, 9, 5).getTime() / 1000, now) === "09:05 01/12");
h = V.dauThe({ kind: "loop", status: "done", title: "", at: at }, now);
check("a loop with no name shows its short kind", h.indexOf(">" + VI["viec.loop_short"] + "<") !== -1, h);
h = V.dauThe({ kind: "reminder", status: "failed", title: "x", at: at }, now);
check("a failed card keeps the full head, its page button an icon too", h.indexOf("viec-strip") === -1 && /class="viec-head"/.test(h)
  && /class="viec-mo"[^>]*title="/.test(h), h);

// 4. ve folds the card; a tap on the strip opens and closes it.
let m = fakeMessage("<p>Posted 10 articles.</p>");
V.ve(m, { kind: "reminder", status: "done", title: "javisos.com", id: "r1", at: at });
check("the card is folded and tagged with its kind", m.classList.contains("viec-gon") && m.classList.contains("msg-viec")
  && m.classList.contains("viec-k-reminder"));
check("the strip is clickable", typeof m._row._on.click === "function");
m._row._on.click();
check("a tap opens it", !m.classList.contains("viec-gon") && m._row._attr["aria-expanded"] === "true");
m._row._on.click();
check("a second tap folds it again", m.classList.contains("viec-gon") && m._row._attr["aria-expanded"] === "false");
m = fakeMessage("<p>Error</p>");
V.ve(m, { kind: "reminder", status: "failed", title: "x" });
check("a failed card stays open", !m.classList.contains("viec-gon"));

// 5. Styles and strings.
check("the body is hidden while folded", /\.msg-viec\.viec-gon \.viec-than[^{]*\{ display: none; \}/.test(CSS));
check("the page button shows only once open", /\.msg-viec\.viec-gon \.viec-strip \.viec-mo \{ display: none; \}/.test(CSS));
check("folded, the card frame goes and only the strip is left", /\.msg-viec\.viec-gon \.bubble \{ background: none; border: 0;/.test(CSS));
check("strip and button never wrap to two lines", /\.msg-viec \.viec-strip \{[^}]*flex-wrap: nowrap/.test(CSS));
check("the strip is 44px high with 16px text", /\.viec-pill \{[^}]*height: 44px;[^}]*font-size: 16px;/.test(CSS));
check("the caret turns when open", /\.viec-pill\[aria-expanded="true"\] \.viec-caret \{ transform: rotate\(-135deg\)/.test(CSS));
check("strings in both languages", VI["viec.xem"] && EN["viec.xem"] && VI["viec.loop_short"] && EN["viec.loop_short"]);

console.log(fails.length ? "\n" + fails.length + " FAILED" : "\nall ok");
process.exit(fails.length ? 1 : 0);
