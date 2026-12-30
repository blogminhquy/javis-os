// Javis Store: the "Updates" item of the Groups column (2026-12-28).
//
//     node tests/js/test_store_updates_group.js
//
// Before, the group appeared only when the OPEN kind tab had an update, and it counted that tab alone. With nothing to
// update in the open tab there was no item at all, so there was no fixed place to look for what needs updating.
// What must hold now, checked by drawing the real Store (`veKho`) and pressing its real buttons:
//   - the item is always there, on the computer's column and in the phone's dropdown, on every kind tab, also at zero;
//   - its number counts every kind, and pressing it lists exactly the packs that number counts;
//   - with nothing to update it says so, and a search that finds nothing is not mistaken for "up to date";
//   - Refresh, updating one pack and "Update all" keep the user on the list;
//   - a pack whose newest version nobody could tell (2026-12-31) stays in the list instead of "up to date", and a saved
//     code that stopped working says so at the top of the Store, with the sign-in one press away.
"use strict";
const fs = require("fs");
const path = require("path");
const ROOT = path.resolve(__dirname, "..", "..");
let fails = 0;
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || extra === undefined ? "" : "  [" + JSON.stringify(extra).slice(0, 300) + "]"));
  if (!cond) fails++;
}

const read = (...p) => fs.readFileSync(path.join(ROOT, ...p), "utf8");
const vi = JSON.parse(read("dashboard", "i18n", "vi.json"));
const en = JSON.parse(read("dashboard", "i18n", "en.json"));
const KEY = "Có bản mới";     // the filter key of the group, not its label

// A small page: whatever is set as innerHTML hands out one element per `data-...` attribute or id found in it, with the
// handlers the Store binds, so the test presses what was really drawn.
function area() {
  let html = "", made = {};
  return {
    isConnected: true,
    set innerHTML(v) { html = String(v); made = {}; }, get innerHTML() { return html; },
    querySelectorAll(sel) {
      const m = /^\[data-([a-z-]+)\]$/.exec(sel);
      if (!m) return [];
      if (made[sel]) return made[sel];
      const camel = m[1].replace(/-([a-z])/g, (x, c) => c.toUpperCase());
      made[sel] = [...html.matchAll(new RegExp("data-" + m[1] + '(?:="([^"]*)")?(?=[ >])', "g"))].map(x => {
        const tag = html.slice(html.lastIndexOf("<", x.index), html.indexOf(">", x.index));
        const id = /data-kho-id="([^"]*)"/.exec(tag);
        return { dataset: { [camel]: x[1] || "", khoId: id ? id[1] : "" }, disabled: false, onclick: null };
      });
      return made[sel];
    },
    querySelector(sel) { return sel[0] === "#" ? this.byId(sel.slice(1)) : null; },
    byId(id) {
      if (!html.includes('id="' + id + '"')) return null;
      return made["#" + id] || (made["#" + id] = { id: id, value: "", style: {}, dataset: {}, focus() {}, setSelectionRange() {} });
    },
  };
}

const pack = (id, kind, o) => Object.assign({
  id: id, kind: kind, name: { vi: id, en: id }, description: { vi: "mo ta", en: "text" }, tier: "data", verified: true,
  nguon: "kho", author: { name: "Javis" }, version: "1.1.0", installed: false, installed_version: "", enabled: true,
  download: { url: "https://store.example/" + id + ".zip", sha256: "aa" }, nhom: "Ban hang", provides: { channels: [] },
}, o);
const OLD = { installed: true, installed_version: "1.0.0" };
const PACKS = () => [
  pack("javis.writer", "skill", OLD), pack("javis.reader", "skill", { installed: true, installed_version: "1.1.0" }),
  pack("javis.zalo", "connector", OLD), pack("javis.agent-a", "agent"),
  // A paid pack reaches the page in the same list (server/paid_packs.py `merge`), kind `bundle`.
  pack("javis.business", "bundle", Object.assign({ tier: "code", paid: { product: "business", buy_url: "" } }, OLD)),
];

let catalog, asked, down = false;
const store = area(), page = area(), dialog = area();
dialog.id = "packModal";
dialog.classList = { add() {}, remove() {}, contains: () => false };
const doc = {
  activeElement: null, body: { appendChild() {} }, createElement: () => dialog,
  querySelector: () => null, querySelectorAll: () => [],
  getElementById: (id) => id === "packModal" ? dialog : id === "pkKho" ? (page.innerHTML.includes('id="pkKho"') ? store : null)
    : store.byId(id) || dialog.byId(id) || page.byId(id),
};
let lang = "vi";
const win = {
  ic: () => "<svg></svg>", Alpine: { store: () => ({ go() {} }) },
  t: (k, p) => String((lang === "vi" ? vi : en)[k] || k).replace(/\{(\w+)\}/g, (m, n) => (p && p[n] !== undefined ? p[n] : m)),
};
const answer = (url, body) => {
  asked.push(String(url));
  if (String(url).startsWith("/packs/store")) return { ok: true, fetched_at: Math.floor(Date.now() / 1000), packs: catalog.map(g => Object.assign({}, g)) };
  if (url === "/packs") return down ? { error: "down" } : { ok: true, max_mb: 25 };
  if (url === "/packs/install-url") {
    const g = catalog.find(x => x.download.url === body.url);
    return { ok: true, id: g.id, name: g.name, version: g.version, sha256: "aa", tier: "data", replaces: [], staging_id: g.id };
  }
  if (url === "/packs/install") {
    const g = catalog.find(x => x.id === body.staging_id);
    g.installed_version = g.version;
    return { ok: true, enabled: true };
  }
  return { ok: false, error: "unexpected " + url };
};
const alpineBefore = globalThis.Alpine;
globalThis.Alpine = win.Alpine;
new Function("window", "document", "fetch", read("dashboard", "packs.js"))(win, doc,
  (url, opt) => Promise.resolve({ json: () => Promise.resolve(answer(url, opt && opt.body ? JSON.parse(opt.body) : null)) }));
const P = win.JavisPacks || {};

const later = () => new Promise(r => setTimeout(r, 0));
const settle = async () => { for (let i = 0; i < 12; i++) await later(); };
const press = async (attr, value) => {
  const b = store.querySelectorAll("[data-" + attr + "]").find(x => value === undefined || Object.values(x.dataset).includes(value));
  if (!b || !b.onclick) throw new Error("nothing to press: " + attr + " " + value);
  b.onclick();
  await settle();
};
const row = () => {
  const m = new RegExp('<button class="kho-nav([^"]*)" data-kho-nhom="' + KEY + '"><span>([^<]*)</span><span class="([^"]*)">(\\d+)</span>').exec(store.innerHTML);
  return m ? { on: m[1].includes("on"), label: m[2], cls: m[3], count: Number(m[4]) } : null;
};
const option = () => {
  const m = new RegExp('<option value="' + KEY + '"( selected)?>([^<]*)</option>').exec(store.innerHTML);
  return m ? { selected: !!m[1], text: m[2] } : null;
};
const cards = () => [...store.innerHTML.matchAll(/data-kho-act="cai" data-kho-id="([^"]*)"|data-kho-id="([^"]*)"/g)].map(m => m[1] || m[2]);
const listed = () => catalog.map(g => g.id).filter(id => cards().includes(id)).join();
const openTab = () => (/class="kho-tab on" data-kho-loai="([^"]*)"/.exec(store.innerHTML) || [])[1];
const DUE = "javis.writer,javis.zalo,javis.business";
const open = async (packs, kind) => { catalog = packs; asked = []; await P.veKho(page, store, false, kind || "all"); await settle(); };

(async () => {
  // ---- 1. Always there, on every kind tab, counting every kind ----
  for (const kind of ["all", "skill", "agent", "workflow", "connector"]) {
    await open(PACKS(), kind);
    const r = row(), o = option();
    check("tab " + kind + ": the item shows all three packs to update, in the column and on the phone",
      r && r.count === 3 && r.label === "Cập nhật" && o && o.text === "Cập nhật (3)", [r, o]);
  }
  check("work waiting is drawn as the accent badge", row().cls === "kho-dem moi", row());
  const order = [...store.innerHTML.matchAll(/data-kho-nhom="([^"]*)"/g)].map(m => m[1]);
  check("it sits right after All and Installed", order.slice(0, 3).join() === "Tất cả,Đã cài," + KEY, order);

  // ---- 2. Pressing it lists exactly what it counts, from any tab and with words in the search box ----
  await open(PACKS(), "agent");
  const q = store.byId("pkQ");
  q.value = "agent"; q.oninput({ isComposing: false });
  await press("kho-nhom", KEY);
  check("pressed on the Assistants tab: every pack to update of every kind, the paid one too", listed() === DUE, listed());
  check("the item is the chosen one, on the All tab, with the search box empty",
    row().on && option().selected && openTab() === "all" && store.innerHTML.includes('id="pkQ" placeholder="Tìm trong Tất cả…" value=""'), [row(), openTab()]);
  await open(PACKS(), "agent");
  const sel = store.byId("pkNhom");
  sel.value = KEY; sel.onchange();
  check("the phone dropdown does the same", listed() === DUE && openTab() === "all", listed());
  await press("kho-nhom", "Đã cài");
  check("the other groups still filter as before", listed() === "javis.writer,javis.reader,javis.zalo,javis.business", listed());

  // ---- 3. A search inside the list that finds nothing is not "up to date" ----
  await press("kho-nhom", KEY);
  store.byId("pkQ").value = "khong-co-goi-nay"; store.byId("pkQ").oninput({ isComposing: false });
  check("a miss says nothing matches", store.innerHTML.includes(vi["store.empty_filter"])
    && !store.innerHTML.includes(vi["store.empty_updates_all"]));

  // ---- 4. Refresh keeps the list ----
  await open(PACKS(), "all");
  await press("kho-nhom", KEY);
  await press("kho-lammoi");
  check("Refresh asks the Store again and stays on the list",
    asked.some(u => u.startsWith("/packs/store?refresh=1")) && row().on && listed() === DUE, [asked, row()]);
  await press("kho-nhom", "Tất cả");
  await press("kho-lammoi");
  check("Refresh from All stays on All", !row().on && listed().split(",").length === 5, listed());

  // ---- 5. Updating one pack from its card comes back to the packs still waiting ----
  await press("kho-nhom", KEY);
  const card = store.querySelectorAll("[data-kho-act]").find(b => b.dataset.khoAct === "cai" && b.dataset.khoId === "javis.zalo");
  card.onclick();
  await settle();
  doc.getElementById("pkCai").onclick();
  await settle();
  check("after one update the list holds the other two", row().on && row().count === 2 && listed() === "javis.writer,javis.business",
    [row(), listed()]);

  // ---- 6. A chip of the banner narrows the list to one kind: the number follows the cards ----
  await open(PACKS(), "all");
  await press("kho-moi", "skill");
  check("a chip lists its kind and the item counts what is shown",
    listed() === "javis.writer" && row().on && row().count === 1 && option().text === "Cập nhật (1)", [listed(), row(), option()]);
  store.querySelectorAll("[data-kho-act]").find(b => b.dataset.khoAct === "cai" && b.dataset.khoId === "javis.writer").onclick();
  await settle();
  doc.getElementById("pkCai").onclick();
  await settle();
  check("after the last update of that kind the list opens whole, on the packs still waiting",
    openTab() === "all" && row().on && row().count === 2 && listed() === "javis.zalo,javis.business", [openTab(), row(), listed()]);
  await open(PACKS(), "all");
  await press("kho-moi", "skill");
  const kinds = store.byId("pkLoai");
  kinds.value = "all"; kinds.onchange();
  check("on the phone, All kinds widens the narrowed list", row().on && listed() === DUE, listed());
  store.byId("pkLoai").value = "agent"; store.byId("pkLoai").onchange();
  check("another kind leaves the list, as before", !row().on && row().count === 3 && listed() === "javis.agent-a", [row(), listed()]);

  // ---- 7. "Update all": closing it comes back to the list ----
  await press("kho-nhom", KEY);
  await press("kho-update-all");
  await doc.getElementById("pkUpdAllGo").onclick();
  await settle();
  doc.getElementById("pkUpdAllCancel").onclick();
  await settle();
  check("after Update all the list is open, empty and says so", row().on && row().count === 0
    && store.innerHTML.includes(vi["store.empty_updates_all"]), row());

  // ---- 8. A page that fails to load right after an update does not send a later visit to the list ----
  await open(PACKS(), "all");
  await press("kho-nhom", KEY);
  store.querySelectorAll("[data-kho-act]").find(b => b.dataset.khoId === "javis.zalo").onclick();
  await settle();
  down = true;
  doc.getElementById("pkCai").onclick();
  await settle();
  down = false;
  await P.render(page);
  await settle();
  check("the next visit opens on the whole Store", !row().on && row().count === 2, row());

  // ---- 9. Nothing to update: the item stays, and says it plainly ----
  await open(PACKS().map(g => Object.assign(g, g.installed ? { installed_version: g.version } : {})), "skill");
  check("at zero the item is still there, with a plain number", row() && row().count === 0 && row().cls === "kho-navdem"
    && option().text === "Cập nhật (0)", row());
  await press("kho-nhom", KEY);
  check("pressing it says everything is on the latest version", store.innerHTML.includes(vi["store.empty_updates_all"])
    && listed() === "", listed());
  lang = "en";
  await P.veKho(page, store, false, "all", "", true);
  check("the same in English", row().label === "Updates" && store.innerHTML.includes(en["store.empty_updates_all"]), row());
  lang = "vi";

  // ---- 9b. A paid pack that could not be checked: never "everything is up to date" ----
  const quiet = (why) => PACKS().map(g => Object.assign(g, g.installed ? { installed_version: g.version } : {},
    g.id === "javis.business" ? { version: "", installed_version: "0.14.1", latest_check: why } : {}));
  await open(quiet("signin"), "skill");
  const banner = () => /<div class="kho-bao-moi can">[^]*?<\/div>/.exec(store.innerHTML);
  check("the code stopped working: said at the top on every tab, with the sign-in button", banner()
    && banner()[0].includes('data-kho-act="signin" data-kho-id="javis.business"') && banner()[0].includes("<b>javis.business</b>")
    && row().count === 0, banner());
  await press("kho-nhom", KEY);
  check("the list holds that pack, with what to do, and does not say all is up to date", listed() === "javis.business"
    && store.innerHTML.includes(vi["store.unchecked.signin"].replace("{ver}", "0.14.1"))
    && !store.innerHTML.includes(vi["store.empty_updates_all"]) && store.innerHTML.includes(win.t("store.count_updates", { count: 0 })), listed());
  await press("kho-act", "signin");
  check("the button opens the sign-in", !!dialog.byId("sgnEmail"));
  for (const why of ["no_code", "ended", "offline"]) {
    await open(quiet(why), "all");
    check(why + ": no line at the top", !banner());
    await press("kho-nhom", KEY);
    check(why + ": the pack stays in the list", listed() === "javis.business" && !store.innerHTML.includes(vi["store.empty_updates_all"]), listed());
  }

  // ---- 10. Words: both languages, no long dash, and short: on a 360px phone the closed dropdown has about 120px for the
  // label and its number, which is what "Cập nhật (12)" takes at 16px ----
  const keys = ["store.updates_group", "store.empty_updates_all"];
  check("both dictionaries carry the words, without a long dash", keys.every(k => vi[k] && en[k] && vi[k] !== en[k]
    && ![0x2013, 0x2014].some(c => (vi[k] + en[k]).includes(String.fromCharCode(c)))));
  check("the label is short", [vi, en].every(d => d["store.updates_group"].length <= 9));

  globalThis.Alpine = alpineBefore;
  if (fails) { console.log("\nFAIL - test_store_updates_group: " + fails); process.exit(1); }
  console.log("\nOK - test_store_updates_group");
})().catch(e => { console.log("FAIL " + (e && e.stack || e)); process.exit(1); });
