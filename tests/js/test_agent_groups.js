/* Groups of assistants on the Partners page (2026-12-12).

       node tests/js/test_agent_groups.js

   Groups the owner names, renames and fills by dragging assistants into them. Guards:
   - the pure helpers of agent-groups.js: which section a row belongs to, the order of the sections, the name check;
   - the drag itself, on a small stand-in for the page: a mouse that moves picks a row up, the group under the pointer
     lights up, the drop names that group, a drop on the row's own group or outside every group does nothing, Escape
     cancels, the row's own buttons never start a drag, and the click that ends a drag does not open the chat;
   - on a phone only a finger that holds still picks the row up; a swipe stays a scroll;
   - the page wires it: the file loads before workspace.js, the bar has New group, the row menu has Move to group, and
     every new text exists in both languages. */
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..", "..");
const D = (f) => fs.readFileSync(path.join(ROOT, "dashboard", f), "utf8");
const SRC = D("agent-groups.js");
const WS = D("workspace.js");
const HTML = D("index.html");
const CSS = D("console.css");
const VI = JSON.parse(D(path.join("i18n", "vi.json")));
const EN = JSON.parse(D(path.join("i18n", "en.json")));
const AG = require(path.join(ROOT, "dashboard", "agent-groups.js"));

const fails = [];
const check = (name, cond, extra) => {
  console.log((cond ? "ok   " : "FAIL ") + name + (!cond && extra ? "  [" + extra + "]" : ""));
  if (!cond) fails.push(name);
};

// ---------- pure helpers ----------
const groups = [{ id: "g_b", name: "Bán hàng" }, { id: "g_a", name: "Marketing" }];
check("list drops what is not an {id, name} pair",
  AG.list([{ id: "g_1", name: "A" }, null, { id: "", name: "x" }, { id: "g_2" }, "junk"]).length === 1 && AG.list(null).length === 0);
const key = AG.keyOf(groups);
check("keyOf: the group id while the group exists", key({ group_id: "g_a" }) === "g_a");
check("keyOf: no group, or a group that is gone, is the no-group section",
  key({ group_id: "" }) === AG.NONE && key({}) === AG.NONE && key({ group_id: "g_gone" }) === AG.NONE);
check("order: the owner's order, the no-group section last", AG.order(groups).join("|") === "g_b|g_a|" + AG.NONE);
check("nameOf: the group's name, or the given label for the no-group section",
  AG.nameOf(groups, "g_a", "None") === "Marketing" && AG.nameOf(groups, AG.NONE, "None") === "None");
const rows = [{ slug: "a", group_id: "g_old" }, { slug: "b" }, { slug: "core", system: true, group_id: "" }];
AG.apply(rows, { a: "g_a", core: "g_a", __proto__: "x" });
check("apply: writes the server's members onto the rows, never onto the system assistant",
  rows[0].group_id === "g_a" && rows[1].group_id === "" && rows[2].group_id === "");
check("countIn counts the assistants of one group", AG.countIn(rows, "g_a") === 1 && AG.countIn(rows, "g_b") === 0);
check("nameError: empty, too long, taken (case and spaces ignored), fine",
  AG.nameError("   ", groups) === "empty" && AG.nameError("x".repeat(41), groups) === "long"
  && AG.nameError("  marketing ", groups) === "taken" && AG.nameError("Kho", groups) === "");
check("nameError: a group may keep its own name when renamed", AG.nameError("MARKETING", groups, "g_a") === "");
check("edgeSpeed: up near the top, down near the bottom, still in the middle",
  AG.edgeSpeed(105, 100, 700) < 0 && AG.edgeSpeed(695, 100, 700) > 0 && AG.edgeSpeed(400, 100, 700) === 0);
check("edgeSpeed: a list too short to have a middle never scrolls", AG.edgeSpeed(105, 100, 150) === 0);

// ---------- the drag, on a stand-in for the page ----------
function makeEl(classes, attrs) {
  const el = { cls: new Set(classes || []), attrs: attrs || {}, prev: null, parent: null, listeners: {}, style: {},
               isConnected: true, textContent: "", scrollTop: 0 };
  el.classList = { contains: (c) => el.cls.has(c), add: (c) => el.cls.add(c), remove: (c) => el.cls.delete(c),
                   toggle: (c, on) => { if (on) el.cls.add(c); else el.cls.delete(c); } };
  el.getAttribute = (k) => (k in el.attrs ? el.attrs[k] : null);
  Object.defineProperty(el, "previousElementSibling", { get: () => el.prev });
  el.matches = (sel) => sel.split(",").some((part) => part.trim().split(".").filter(Boolean).every((c) => el.cls.has(c)));
  el.closest = (sel) => { let n = el; while (n) { if (n.matches(sel)) return n; n = n.parent; } return null; };
  el.addEventListener = (type, fn) => { (el.listeners[type] = el.listeners[type] || []).push(fn); };
  el.removeEventListener = (type, fn) => { el.listeners[type] = (el.listeners[type] || []).filter((f) => f !== fn); };
  el.fire = (type, ev) => (el.listeners[type] || []).slice().forEach((fn) => fn(ev));
  el.remove = () => { el.isConnected = false; };
  return el;
}
function page() {
  const host = makeEl(["ws-list"]);
  const kids = [];
  const add = (el) => { el.parent = host; el.prev = kids[kids.length - 1] || null; kids.push(el); return el; };
  const row = (slug) => {
    const wrap = add(makeEl(["ws-item-wrap"], { slug }));
    wrap.body = makeEl(["ws-item"]); wrap.body.parent = wrap;
    wrap.more = makeEl(["ws-item-more"]); wrap.more.parent = wrap;
    return wrap;
  };
  const head = (id) => add(makeEl(["ws-glabel", "ws-grp"], { "data-nhom": id }));
  const p = { host };
  p.pinnedLabel = add(makeEl(["ws-glabel"]));
  p.pinned = row("pinned");
  p.headOne = head("g_one");
  p.a = row("a");
  p.headTwo = head("g_two");
  p.hint = add(makeEl(["ws-grp-hint"]));
  p.headNone = head(AG.NONE);
  p.b = row("b");
  host.contains = (n) => { while (n) { if (n === host) return true; n = n.parent; } return false; };
  host.querySelectorAll = (sel) => kids.filter((k) => k.matches(sel));
  host.getBoundingClientRect = () => ({ top: 0, bottom: 600 });
  return p;
}
function world() {
  const timers = [];
  const doc = makeEl([]);
  doc.pointed = null;
  doc.made = [];
  doc.createElement = () => { const el = makeEl([]); doc.made.push(el); return el; };
  doc.body = { appendChild() {} };
  doc.elementFromPoint = () => doc.pointed;
  const win = { navigator: {} };
  const ctx = { window: win, document: doc,
                setTimeout: (fn, ms) => { timers.push({ fn, ms }); return timers.length; },
                clearTimeout: (id) => { if (timers[id - 1]) timers[id - 1].fn = null; },
                setInterval: () => 1, clearInterval() {} };
  vm.createContext(ctx);
  vm.runInContext(SRC, ctx);
  const run = (ms) => timers.forEach((x) => { if (x.fn && x.ms === ms) { const fn = x.fn; x.fn = null; fn(); } });
  return { G: win.JavisAgentGroups, doc, run };
}
function bound(opts) {
  const w = world(), p = page(), drops = [];
  w.G.bindDrag(p.host, Object.assign({
    rows: ".ws-item-wrap", ignore: ".ws-item-more",
    payload: (row) => ({ id: row.attrs.slug, label: "Name of " + row.attrs.slug, from: w.G.sectionKey(row) }),
    drop: (data, key) => drops.push(data.id + ">" + key),
  }, opts || {}));
  const ev = (more) => Object.assign({ prevented: false, stopped: false, preventDefault() { this.prevented = true; },
                                       stopPropagation() { this.stopped = true; } }, more);
  const press = (target, x, y) => p.host.fire("pointerdown", ev({ pointerType: "mouse", button: 0, pointerId: 1, clientX: x, clientY: y, target }));
  const move = (x, y, over) => { w.doc.pointed = over; const e = ev({ pointerId: 1, clientX: x, clientY: y }); w.doc.fire("pointermove", e); return e; };
  const release = () => w.doc.fire("pointerup", ev({ pointerId: 1 }));
  return { w, p, drops, ev, press, move, release };
}

check("sectionKey: a row answers with the group heading above it", (() => { const p = page(); return AG.sectionKey(p.a) === "g_one" && AG.sectionKey(p.b) === AG.NONE; })());
check("sectionKey: a heading and an empty group's hint answer with their own group",
  (() => { const p = page(); return AG.sectionKey(p.headTwo) === "g_two" && AG.sectionKey(p.hint) === "g_two"; })());
check("sectionKey: a pinned row is in no group section", (() => { const p = page(); return AG.sectionKey(p.pinned) === null && AG.sectionKey(null) === null; })());

{
  const t = bound();
  t.press(t.p.a.body, 10, 10);
  t.move(12, 11, t.p.headTwo);
  check("mouse: a press that barely moved is still a click", !t.p.host.cls.has("ws-dragging") && t.w.doc.made.length === 0);
  const far = t.move(40, 90, t.p.headTwo);
  check("mouse: moving with the button down picks the row up",
    t.p.host.cls.has("ws-dragging") && t.p.a.cls.has("ws-drag-src") && far.prevented);
  check("mouse: a pill with the assistant's name follows the pointer",
    t.w.doc.made.length === 1 && t.w.doc.made[0].textContent === "Name of a" && /translate\(54px,100px\)/.test(t.w.doc.made[0].style.transform));
  check("mouse: the group under the pointer lights up, and only that one", t.p.headTwo.cls.has("ws-drop") && !t.p.headOne.cls.has("ws-drop"));
  t.move(40, 120, t.p.b);
  check("mouse: over a row, the group that row sits in lights up", t.p.headNone.cls.has("ws-drop") && !t.p.headTwo.cls.has("ws-drop"));
  t.move(40, 95, t.p.hint);
  t.release();
  check("mouse: the drop names the group", t.drops.join() === "a>g_two", t.drops.join());
  check("mouse: after the drop nothing is left lit, dimmed or floating",
    !t.p.host.cls.has("ws-dragging") && !t.p.a.cls.has("ws-drag-src") && !t.p.headTwo.cls.has("ws-drop") && !t.w.doc.made[0].isConnected);
  const click = t.ev({});
  t.p.host.fire("click", click);
  check("mouse: the click that ends a drag does not reach the row", click.prevented && click.stopped);
  const next = t.ev({});
  t.p.host.fire("click", next);
  check("mouse: the next click is an ordinary click again", !next.prevented);
}
{
  const t = bound();
  t.press(t.p.a.body, 10, 10);
  t.move(40, 60, t.p.headOne);
  check("a row over its own group lights nothing", !t.p.headOne.cls.has("ws-drop"));
  t.release();
  t.press(t.p.a.body, 10, 10);
  t.move(40, 20, t.p.pinnedLabel);
  t.release();
  t.press(t.p.a.body, 10, 10);
  t.move(40, 20, null);
  t.release();
  check("a drop on the row's own group, on Pinned or off the list moves nothing", t.drops.length === 0, t.drops.join());
}
{
  const t = bound();
  t.press(t.p.pinned.body, 10, 10);
  t.move(40, 60, t.p.headOne);
  t.release();
  check("a pinned row can be dropped on a group too", t.drops.join() === "pinned>g_one", t.drops.join());
}
{
  const t = bound();
  t.press(t.p.a.more, 10, 10);
  t.move(60, 90, t.p.headTwo);
  t.release();
  check("the row's own menu button never starts a drag", t.drops.length === 0 && t.w.doc.made.length === 0);
  const none = bound({ payload: () => null });
  none.press(none.p.a.body, 10, 10);
  none.move(60, 90, none.p.headTwo);
  none.release();
  check("a row with nothing to carry (no groups yet, the system assistant) is not picked up", none.w.doc.made.length === 0);
  const right = bound();
  right.p.host.fire("pointerdown", right.ev({ pointerType: "mouse", button: 2, pointerId: 1, clientX: 10, clientY: 10, target: right.p.a.body }));
  right.move(60, 90, right.p.headTwo);
  check("the right mouse button is not a drag", right.w.doc.made.length === 0);
}
{
  const t = bound();
  t.press(t.p.a.body, 10, 10);
  t.move(40, 90, t.p.headTwo);
  const esc = t.ev({ key: "Escape" });
  t.w.doc.fire("keydown", esc);
  check("Escape puts the row back", esc.prevented && !t.p.host.cls.has("ws-dragging") && !t.p.headTwo.cls.has("ws-drop"));
  t.release();
  check("after Escape the release drops nothing", t.drops.length === 0);
}
{
  const seen = [];
  const t = bound({ start: () => seen.push("start"), end: () => seen.push("end") });
  t.press(t.p.a.body, 10, 10);
  t.move(40, 90, t.p.headTwo);
  t.release();
  check("the page is told when a drag starts and ends", seen.join() === "start,end", seen.join());
}
{
  // Phone: touch events, so the browser's own scroll can be stopped once the row is in the air.
  const t = bound();
  const touchAt = (x, y) => ({ touches: [{ clientX: x, clientY: y }] });
  t.p.host.fire("pointerdown", t.ev({ pointerType: "touch", button: 0, pointerId: 5, clientX: 10, clientY: 10, target: t.p.a.body }));
  check("a finger never starts the mouse path", (t.w.doc.listeners.pointermove || []).length === 0);
  t.p.host.fire("touchstart", Object.assign(t.ev({ target: t.p.a.body }), touchAt(10, 10)));
  check("phone: touching a row picks nothing up yet", !t.p.host.cls.has("ws-dragging"));
  t.w.run(t.w.G.HOLD_MS);
  check("phone: a finger that held still picks the row up", t.p.host.cls.has("ws-dragging") && t.p.a.cls.has("ws-drag-src"));
  t.w.doc.pointed = t.p.headTwo;
  const drag = Object.assign(t.ev({}), touchAt(30, 90));
  t.p.host.fire("touchmove", drag);
  check("phone: dragging stops the page scroll and lights the group", drag.prevented && t.p.headTwo.cls.has("ws-drop"));
  t.p.host.fire("touchend", t.ev({}));
  check("phone: lifting the finger drops the row on the group", t.drops.join() === "a>g_two", t.drops.join());

  const swipe = bound();
  swipe.p.host.fire("touchstart", Object.assign(swipe.ev({ target: swipe.p.a.body }), touchAt(10, 10)));
  const scroll = Object.assign(swipe.ev({}), touchAt(10, 60));
  swipe.p.host.fire("touchmove", scroll);
  swipe.w.run(swipe.w.G.HOLD_MS);
  swipe.p.host.fire("touchend", swipe.ev({}));
  check("phone: a swipe stays a scroll, nothing is picked up or dropped",
    !scroll.prevented && swipe.w.doc.made.length === 0 && swipe.drops.length === 0);
}
{
  const w = world(), p = page();
  let calls = 0;
  w.G.bindDrag(p.host, { rows: ".ws-item-wrap", payload: () => { calls++; return null; } });
  w.G.bindDrag(p.host, { rows: ".ws-item-wrap", payload: () => { calls += 10; return null; } });
  p.host.fire("pointerdown", { pointerType: "mouse", button: 0, pointerId: 1, clientX: 1, clientY: 1, target: p.a.body });
  check("binding again after a redraw keeps one set of listeners and reads the newest options",
    calls === 10 && p.host.listeners.pointerdown.length === 1, String(calls));
  check("a list that is not a real element is left alone", w.G.bindDrag({}, {}) === undefined && w.G.bindDrag(null, {}) === undefined);
}

// ---------- the page wires it ----------
const lazy = JSON.parse((HTML.match(/<script id="javis-lazy" type="application\/json">([\s\S]*?)<\/script>/) || [])[1] || "{}");
const work = (lazy.congviec || []).map((u) => u.slice(8).split("?")[0]);
check("agent-groups.js loads with the Partners page, before workspace.js",
  work.indexOf("agent-groups.js") >= 0 && work.indexOf("agent-groups.js") < work.indexOf("workspace.js"), work.join());
check("the list answer feeds the groups, and an older server with none still loads",
  /S\.groups = \(Array\.isArray\(r\[0\]\.groups\) \? r\[0\]\.groups : \[\]\)\.filter\(/.test(WS));
check("the tag bar has a New group button that opens the name box",
  /class="cs-proj-add" title="' \+ esc\(t\("ws\.group_add_title"\)\)/.test(WS) && /add\.onclick = function \(\) \{ askGroupName\(null\); \};/.test(WS));
check("an assistant's menu has Move to group, which opens the group picker",
  /nutMenu\("folder", t\("ws\.move_group"\), "grp"\)/.test(WS) && /toGroup\.onclick = function \(\) \{ drawGroupPicker\(item, m\); \};/.test(WS));
check("a group is named in the shared one-line box, not the browser's prompt",
  /E\.open\(\{ title: t\(group \? "ws\.group_rename" : "ws\.group_add_title"\)[\s\S]{0,200}singleLine: true/.test(WS));
check("the list binds the drag and a drop moves the assistant",
  /AG\.bindDrag\(host, \{/.test(WS) && /drop: function \(data, key\) \{ moveToGroup\(data\.id, key === AG\.NONE \? "" : key\); \}/.test(WS));
check("every change is one request answered with the whole grouping",
  ["create", "rename", "delete", "order", "move"].every((p) => WS.includes('groupRequest("' + p + '"')));
check("the drop target, the row in the air and the pill are styled from theme variables",
  /\.ws-grp\.ws-drop \{[^}]*var\(--accent-wash\)/.test(CSS) && /\.ws-item-wrap\.ws-drag-src \{/.test(CSS)
  && /\.ws-drag-ghost \{[^}]*pointer-events: none[^}]*var\(--accent-solid\)[^}]*var\(--on-accent\)/.test(CSS));
check("on a touch screen the heading's buttons are a full finger wide",
  /@media \(hover: none\) \{\s*\.ws-grp-tog \{ min-height: 44px; \}\s*\.ws-grp-more \{ width: 44px; height: 44px; \}/.test(CSS));
const KEYS = ["ws.agroup_drop_hint", "ws.agroup_name_ph", "ws.agroup_create", "ws.agroup_reorder", "ws.agroup_leave",
              "ws.agroup_err_empty", "ws.agroup_err_long", "ws.agroup_err_taken", "ws.agroup_moved_top"];
check("every new text exists in Vietnamese and English", KEYS.every((k) => VI[k] && EN[k] && VI[k] !== EN[k]),
  KEYS.filter((k) => !VI[k] || !EN[k]).join());
check("every new text is used by the page", KEYS.every((k) => WS.includes('"' + k + '"')), KEYS.filter((k) => !WS.includes('"' + k + '"')).join());
check("no new text is long enough to need an (i)", KEYS.every((k) => VI[k].length <= 100));
check("no long dash in the new code or texts",
  !/[\u2013\u2014]/.test(SRC) && KEYS.every((k) => !/[\u2013\u2014]/.test(VI[k] + EN[k])));

console.log();
if (fails.length) { console.log("FAIL " + fails.length + ": " + fails.join("; ")); process.exit(1); }
console.log("ALL PASS");
