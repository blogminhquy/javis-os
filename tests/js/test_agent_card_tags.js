// An assistant card on the Partners page carries a second line under the name, beside the avatar, for the System badge
// (Javis Core). Since 2026-12-21 the card draws no tag chips: they repeated what the card already shows, and tags stay
// reachable through the "Tất cả cộng sự" filter, the card's tooltip and its (i) panel. The badge line ends where the
// time / Auto corner starts, so fitCardSub caps it there.
//
//     node tests/js/test_agent_card_tags.js
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const root = path.join(__dirname, "..", "..");
const src = fs.readFileSync(path.join(root, "dashboard", "workspace.js"), "utf8");
const CON = fs.readFileSync(path.join(root, "dashboard", "console.css"), "utf8");

let fails = 0;
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || !extra ? "" : "  " + extra));
  if (!cond) fails++;
}

// The sub line and fit helpers, run as they are in the page.
const part = src.slice(src.indexOf("  var CORE_BADGE_MIN = 44;"), src.indexOf("  // HTML của MỘT hàng."));
const agents = [{ slug: "w", name: "Writer", tags: ["Marketing", "Content writing", "Email"] },
                { slug: "core", name: "Javis Core", system: true, tags: [] }];
const ctx = vm.createContext({ t: (k) => k, esc: (s) => String(s), S: {} });
vm.runInContext(part + "\nglobalThis.api = { cardSubHtml, fitCardSub };", ctx);
const { cardSubHtml, fitCardSub } = ctx.api;

check("an assistant with tags: no tag chips and no second line on the card", cardSubHtml(agents[0], false) === "",
  cardSubHtml(agents[0], false));
check("Javis Core: the System badge alone on the line",
  cardSubHtml(agents[1], true) === '<span class="ws-item-sub"><span class="ws-sys">ws.system_badge</span></span>');
check("no badge: no line at all", cardSubHtml({ slug: "z", name: "Z" }, false) === "");
check("the chip helpers are gone from the page script",
  !/chipTagHtml|CHIP_TOI_DA|CARD_TAG_MAX|class="ws-tags"|ws\.tag_more/.test(src));
check("the card's tooltip and (i) panel still list the tags",
  /t\("ws\.tags_aria"\) \+ ": " \+ tg\.join\(", "\)/.test(src) && /'<p class="ws-info-tags">'/.test(src));
check("the filter still offers one row per tag", /laTag/.test(src) && /tagsCua\(x\)/.test(src));

// A fake row: the time / Auto corner starts `room + 8` px to the right of where the line starts.
function fakeRow(room) {
  const sub = { style: {}, innerHTML: cardSubHtml(agents[1], true), clientWidth: 200,
    getBoundingClientRect: () => ({ left: 100 }) };
  const wrap = { querySelector: (sel) => sel === ".ws-item-end" ? { getBoundingClientRect: () => ({ left: 100 + room + 8 }) } : null };
  sub.closest = () => wrap;
  return sub;
}

const hidden = fakeRow(0);
hidden.clientWidth = 0;
fitCardSub({ querySelectorAll: () => [hidden] });
check("hidden page (no layout): the row is left as drawn, CSS fallback applies", hidden.style.maxWidth === undefined);

const core = fakeRow(300);
const coreBefore = core.innerHTML;
fitCardSub({ querySelectorAll: () => [core] });
check("Javis Core: the badge is kept as drawn", core.innerHTML === coreBefore);
check("but its line still ends where the time / Auto corner starts, so a narrow column never puts the badge under the time",
  core.style.maxWidth === "300px" && core.style.paddingRight === "0", JSON.stringify(core.style));
const tight = fakeRow(30);
fitCardSub({ querySelectorAll: () => [tight] });
check("too little room even for the cut badge: the badge steps aside, the time stays readable",
  tight.style.visibility === "hidden" && core.style.visibility === "", JSON.stringify([tight.style, core.style]));
check("the System badge shrinks with its own ellipsis when the room is short",
  /\.ws-item-sub \.ws-sys \{ flex: 0 1 auto; min-width: 2\.6em; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;/.test(CON));
check("no CSS left for tag chips on the card", !/\.ws-tags\b|\.ws-tag\s*\{|\.ws-tag-more|\.ws-tag:first-child/.test(CON));

// "Each draw" is each draw that replaced the rows, and the observer's first report, which only repeats the width the
// fitting was just done for, does not fit a second time.
check("the list refits after each draw and when the column is resized (ResizeObserver)",
  /noiDanhSach\(host\);\s*if \(laTag\) watchCardSub\(host\);/.test(src)
  && /S\.subRo = new ResizeObserver\(function \(\) \{\s*var w = host\.clientWidth;\s*if \(typeof w === "number" && w > 0 && w === S\.subFitW\) return;\s*fitCardSub\(host\);\s*\}\);/.test(src));

if (fails) { console.log("\nFAIL " + fails); process.exit(1); }
console.log("\nOK test_agent_card_tags");
