// Javis Store: "Update all", one confirm for every installed pack with a newer version (2026-12-14).
//
//     node tests/js/test_store_update_all.js
//
// Before this each update was its own round of download, read, confirm. The bulk path asks once, on a list of
// every pack, and then runs the SAME two server steps as a single update. What must hold, and what this test
// calls for real (no string scan of the flow):
//   - every pack goes through /packs/install-url with the catalog fingerprint, then /packs/install with the
//     fingerprint of what was inspected as the consent: no shorter path;
//   - a pack whose download is not what the list showed (another id, another file, code where the catalog said
//     data only, another pack replaced, no fingerprint in the catalog) is NOT installed;
//   - a pack keeps its on/off state, one failure does not stop the others;
//   - a pack that replaces another one names it in the list and is never switched on by the list itself (the
//     server's official-store rule decides), a pack whose items live in another brain is left alone, and a
//     download that adds an inbox channel the catalog did not list is not installed;
//   - the dialog itself, run on a small fake page: Cancel holds the focus, the confirm runs once, the dialog cannot
//     be closed mid-run.
const fs = require("fs");
const path = require("path");

const ROOT = path.resolve(__dirname, "..", "..");
const fails = [];
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (!cond && extra ? "  [" + JSON.stringify(extra).slice(0, 300) + "]" : ""));
  if (!cond) fails.push(name);
}

const win = { ic: () => "<svg></svg>", Alpine: { store: () => ({ go() {} }) } };
const doc = {
  getElementById: () => null, querySelector: () => null, querySelectorAll: () => [],
  createElement: () => ({ style: {}, classList: { add() {}, remove() {} },
                          querySelectorAll: () => [], appendChild() {} }),
  body: { appendChild() {} },
};
globalThis.Alpine = win.Alpine;
const src = fs.readFileSync(path.join(ROOT, "dashboard", "packs.js"), "utf8");
new Function("window", "document", "fetch", src)(win, doc, () => Promise.resolve({}));
const P = win.JavisPacks || {};

check("packs.js exposes updatePlan / updateGuard / runUpdateAll / showUpdateAll",
  ["updatePlan", "updateGuard", "runUpdateAll", "showUpdateAll"].every(k => typeof P[k] === "function"));

const pack = (o) => Object.assign(
  { id: "javis.x", kind: "tool", name: { vi: "X" }, tier: "data", verified: true, nguon: "kho",
    installed: true, installed_version: "1.0.0", version: "1.1.0", enabled: true,
    download: { url: "https://store.example/dist/x-1.1.0.zip", sha256: "aa11" } }, o);

const STORE = [
  pack({ id: "javis.data", download: { url: "https://store.example/d.zip", sha256: "d1" } }),
  pack({ id: "javis.code", tier: "code", enabled: false, download: { url: "https://store.example/c.zip", sha256: "c1" } }),
  pack({ id: "javis.new-id", replaces_installed: "javis.old-id",
         download: { url: "https://store.example/n.zip", sha256: "n1" } }),
  pack({ id: "javis.current", installed_version: "1.1.0" }),
  pack({ id: "javis.not-installed", installed: false, installed_version: "" }),
  pack({ id: "javis.app", nguon: "app" }),
];
const plan = P.updatePlan(STORE);
check("the plan holds only the installed packs with another Store version",
  plan.map(x => x.id).join(",") === "javis.data,javis.code,javis.new-id", plan.map(x => x.id));
check("each row carries old and new version, the code mark and the on/off state",
  plan[1].from === "1.0.0" && plan[1].to === "1.1.0" && plan[1].code === true && plan[1].enabled === false
  && plan[0].code === false && plan[0].enabled === true, plan[1]);
check("a renamed pack remembers the id it replaces", plan[2].replaces === "javis.old-id");

// ---- The guard: the download must be the pack the list showed ----
const item = plan[0];
const good = { ok: true, id: "javis.data", sha256: "d1", tier: "data", replaces: [], staging_id: "s1" };
check("the pack the list showed passes", P.updateGuard(item, good) === "");
check("another id is stopped", P.updateGuard(item, Object.assign({}, good, { id: "javis.other" })) !== "");
check("another file is stopped", P.updateGuard(item, Object.assign({}, good, { sha256: "zz" })) !== "");
check("code where the catalog said data only is stopped",
  P.updateGuard(item, Object.assign({}, good, { tier: "code" })) !== "");
check("a pack listed as running code may run code",
  P.updateGuard(plan[1], { id: "javis.code", sha256: "c1", tier: "code", replaces: [] }) === "");
check("replacing a pack the list did not name is stopped",
  P.updateGuard(item, Object.assign({}, good, { replaces: ["javis.victim"] })) !== "");
check("replacing the pack the list named passes",
  P.updateGuard(plan[2], { id: "javis.new-id", sha256: "n1", tier: "data", replaces: ["javis.old-id"] }) === "");
check("no fingerprint in the catalog: never installed in bulk",
  P.updateGuard(Object.assign({}, item, { sha256: "" }), null) !== "");
check("items in another brain: never installed in bulk",
  P.updateGuard(Object.assign({}, item, { otherBrain: true }), null) === "other_brain");
check("an inbox channel the catalog did not list is stopped",
  P.updateGuard(Object.assign({}, item, { channels: [] }),
                Object.assign({}, good, { channels: ["channels/shop.py"] })) === "adds_channel");
check("a catalog entry cached before channels were listed cannot vouch for a channel pack",
  item.channels === null
  && P.updateGuard(item, Object.assign({}, good, { channels: ["channels/shop.py"] })) === "stale_catalog");
check("an inbox channel the catalog lists passes",
  P.updateGuard(Object.assign({}, item, { channels: ["shop"] }),
                Object.assign({}, good, { channels: ["channels/shop.py"] })) === "");
const withBrain = P.updatePlan([pack({ id: "javis.far", add_to_brain: true, items_brain: "Work" }),
                                pack({ id: "javis.chan", tier: "code", provides: { channels: ["shop"] } })]);
check("the plan carries the other brain and the channels the catalog lists",
  withBrain[0].otherBrain === true && withBrain[0].brainName === "Work"
  && withBrain[1].otherBrain === false && withBrain[1].channels.join() === "shop", withBrain);

// ---- The run: same two steps as a single update, in order, one pack at a time ----
function fakeServer(over) {
  const calls = [];
  const inspect = {
    "https://store.example/d.zip": { ok: true, id: "javis.data", sha256: "d1", tier: "data", replaces: [], staging_id: "sd",
                                     source: { kind: "url", url: "https://store.example/d.zip" } },
    "https://store.example/c.zip": { ok: true, id: "javis.code", sha256: "c1", tier: "code", replaces: [], staging_id: "sc" },
    "https://store.example/n.zip": { ok: true, id: "javis.new-id", sha256: "n1", tier: "data", replaces: ["javis.old-id"],
                                     staging_id: "sn" },
  };
  const post = async (url, body) => {
    calls.push([url, body]);
    if (over && over(url, body)) return over(url, body);
    if (url === "/packs/install-url") return inspect[body.url] || { ok: false, error: "no such file" };
    return { ok: true, id: "x", enabled: body.enable };
  };
  return { calls, post };
}

(async () => {
  const s1 = fakeServer();
  const steps = [];
  const rows = await P.runUpdateAll(plan, (i, state) => steps.push(i + ":" + state), s1.post, "work");
  check("every pack is updated", rows.length === 3 && rows.every(r => r.ok), rows);
  check("one pack at a time: download and inspect, then install, then the next",
    s1.calls.map(c => c[0]).join(" ") === "/packs/install-url /packs/install /packs/install-url /packs/install "
      + "/packs/install-url /packs/install", s1.calls.map(c => c[0]));
  check("the download is checked against the catalog fingerprint",
    s1.calls[0][1].url === "https://store.example/d.zip" && s1.calls[0][1].expect_sha256 === "d1", s1.calls[0][1]);
  check("the install commits the inspected file: its staging id and fingerprint, into the open brain",
    s1.calls[1][1].staging_id === "sd" && s1.calls[1][1].consent_sha256 === "d1" && s1.calls[1][1].brain === "work"
    && s1.calls[1][1].source.kind === "url", s1.calls[1][1]);
  check("a pack that is on stays on, a pack that is off stays off",
    s1.calls[1][1].enable === true && s1.calls[3][1].enable === false, [s1.calls[1][1].enable, s1.calls[3][1].enable]);
  check("each row reports running then done", steps.join(" ") === "0:run 0:done 1:run 1:done 2:run 2:done", steps);
  // A replacement is never switched on by the list: `enable: false` leaves it to the server, which carries the old
  // pack's state over only for the official store's own release.
  check("a pack that replaces another one is sent with enable false, even when the old one is on",
    plan[2].enabled === true && s1.calls[5][1].enable === false, s1.calls[5][1]);
  const sOff = fakeServer((url, body) => (url === "/packs/install" && body.staging_id === "sn")
    ? { ok: true, id: "javis.new-id", enabled: false } : null);
  const rowsOff = await P.runUpdateAll(plan, null, sOff.post, "brain");
  check("when the server leaves a replacement off, its row says so", rowsOff[2].ok === true && rowsOff[2].off === true
    && rowsOff[0].off === false, rowsOff);
  // Items in another brain: nothing is sent, and the row says which brain.
  const sFar = fakeServer();
  const rowsFar = await P.runUpdateAll(withBrain.slice(0, 1), null, sFar.post, "brain");
  check("a pack whose items live in another brain never reaches the server",
    rowsFar[0].ok === false && sFar.calls.length === 0 && rowsFar[0].error.includes("Work"), rowsFar[0]);

  // A download that is not what the list showed is never committed; the others still run.
  const s2 = fakeServer((url, body) => (url === "/packs/install-url" && body.url === "https://store.example/d.zip")
    ? { ok: true, id: "javis.data", sha256: "d1", tier: "code", replaces: [], staging_id: "evil" } : null);
  const rows2 = await P.runUpdateAll(plan, null, s2.post, "brain");
  check("a download with code the list did not announce is not installed",
    rows2[0].ok === false && rows2[0].review === true
    && !s2.calls.some(c => c[0] === "/packs/install" && c[1].staging_id === "evil"), rows2[0]);
  check("and the other packs are still updated", rows2[1].ok && rows2[2].ok, rows2);

  // A failed download or a refused install is reported with the server's words and does not stop the run.
  const s3 = fakeServer((url, body) =>
    (url === "/packs/install-url" && body.url === "https://store.example/c.zip") ? { ok: false, error: "fingerprint mismatch" }
    : (url === "/packs/install" && body.staging_id === "sn") ? { ok: false, error: "preview expired" } : null);
  const rows3 = await P.runUpdateAll(plan, null, s3.post, "brain");
  check("a failed download carries the server's reason and installs nothing",
    rows3[1].ok === false && rows3[1].error === "fingerprint mismatch"
    && !s3.calls.some(c => c[0] === "/packs/install" && c[1].staging_id === "sc"), rows3[1]);
  check("a refused install carries the server's reason", rows3[2].ok === false && rows3[2].error === "preview expired", rows3[2]);
  check("the pack before them is still updated", rows3[0].ok === true);

  // A pack with no fingerprint in the catalog never reaches the server from here.
  const s4 = fakeServer();
  const rows4 = await P.runUpdateAll([Object.assign({}, plan[0], { sha256: "" })], null, s4.post, "brain");
  check("no fingerprint in the catalog: no call at all", rows4[0].ok === false && s4.calls.length === 0, s4.calls);

  // ---- The page: the button sits in the banner, from two packs up, and the kind chips stay ----
  check("the banner draws the Update all button for two packs or more",
    /capNhat\.length > 1[\s\S]{0,200}data-kho-update-all/.test(src));
  check("the kind chips of the banner are still there", /data-kho-moi/.test(src));
  check("pressing it opens the dialog on the packs with an update, through the catalog freshness step",
    /data-kho-update-all\]"\)\.forEach\(b => b\.onclick = \(\) => \{[\s\S]{0,200}freshForUpdateAll\(capNhat\)\.then\(list => \{[^}]*showUpdateAll\(el, host, list\)/.test(src));

  check("a refreshed catalog redraws the Store before the dialog, and a Store left meanwhile opens nothing",
    /freshForUpdateAll\(capNhat\)\.then\(list => \{[^}]*host\.isConnected === false\) return;[^}]*if \(list !== capNhat\) lai\(\);[^}]*showUpdateAll\(el, host, list\)/.test(src));

  // ---- The dialog, run for real on a small fake page ----
  // No jsdom in the repo. The fake does not parse HTML: it keeps the string given to innerHTML, hands out one stub
  // per id found in it and one stub per selector asked for, and records focus and closing.
  function fakePage(answer) {
    const made = {}, focus = [], calls = [];
    const stub = (key) => made[key] || (made[key] = {
      key, onclick: null, disabled: false, textContent: "", className: "", innerHTML: "", style: {},
      focus() { focus.push(key); }, scrollIntoView() {},
      querySelector(sel) { return stub(key + " " + sel); },
      querySelectorAll() { return []; },
    });
    const box = {
      id: "packModal", className: "", onclick: null, _html: "", closed: 0,
      set innerHTML(v) { this._html = v; }, get innerHTML() { return this._html; },
      classList: { add() {}, remove: (c) => { if (c === "open") box.closed += 1; }, contains: () => false },
      querySelectorAll: (sel) => [stub(sel)], querySelector: (sel) => stub(sel),
    };
    const page = {
      getElementById: (id) => id === "packModal" ? box : (box._html.includes('id="' + id + '"') ? stub("#" + id) : null),
      querySelector: () => null, querySelectorAll: () => [], createElement: () => box, body: { appendChild() {} },
    };
    const fetchFake = (url, opt) => {
      const body = opt && opt.body ? JSON.parse(opt.body) : null;
      calls.push([url, body]);
      return Promise.resolve({ json: () => Promise.resolve(answer(url, body, { box, stub })) });
    };
    const w = { ic: () => "<svg></svg>", Alpine: { store: () => ({ go() {} }) } };
    new Function("window", "document", "fetch", src)(w, page, fetchFake);
    return { P: w.JavisPacks, box, stub, focus, calls };
  }
  const reply = (url, body) => url === "/packs/install-url"
    ? ({ "https://store.example/d.zip": { ok: true, id: "javis.data", sha256: "d1", tier: "data", replaces: [], staging_id: "sd" },
         "https://store.example/c.zip": { ok: true, id: "javis.code", sha256: "c1", tier: "code", replaces: [], staging_id: "sc" },
         "https://store.example/n.zip": { ok: true, id: "javis.new-id", sha256: "n1", tier: "data", replaces: ["javis.old-id"],
                                          staging_id: "sn" } })[body.url] || { ok: false, error: "no such file" }
    : url === "/packs/install" ? { ok: true, enabled: body.enable } : { ok: false };
  const rowNote = (page, i) => page.stub('[data-upd-row="' + i + '"]').querySelector("[data-upd-note]");
  let midRun = null;
  const vi = require(path.join(ROOT, "dashboard", "i18n", "vi.json"));
  const en = require(path.join(ROOT, "dashboard", "i18n", "en.json"));
  const pg = fakePage((url, body, env) => {
    if (url === "/packs/install-url" && !midRun) {
      // The owner presses Cancel, the X and the confirm again while the first pack is downloading.
      env.stub("#pkUpdAllCancel").onclick();
      env.stub('[data-act="close"]').onclick();
      env.stub("#pkUpdAllGo").onclick();
      midRun = { closed: env.box.closed, goOff: env.stub("#pkUpdAllGo").disabled };
    }
    return reply(url, body);
  });
  // The catalog shape the server really sends: `packs_store._lam_sach` gives every entry `provides.channels` (a
  // list, empty when the entry lists none). An entry cached before that field existed is fetched again first.
  const fresh = [pack({ id: "javis.chan", tier: "code", provides: { connectors: [], channels: ["shop"] } }),
                 pack({ id: "javis.plain", provides: { connectors: [], channels: [] } })];
  const pgSame = fakePage(() => ({ ok: false }));
  const same = await pgSame.P.freshForUpdateAll(fresh);
  check("a catalog that lists channels is used as it is, no extra request", same === fresh && pgSame.calls.length === 0);
  const old = [pack({ id: "javis.chan", tier: "code", provides: { connectors: [] } })];
  const pgOld = fakePage((url) => String(url).startsWith("/packs/store?refresh=1")
    ? { ok: true, packs: fresh.concat([pack({ id: "javis.same", installed_version: "1.1.0" })]) } : { ok: false });
  const got = await pgOld.P.freshForUpdateAll(old);
  check("a catalog cached before channels were listed is fetched again, and the list is the fresh packs with an update",
    pgOld.calls.length === 1 && got.map(g => g.id).join() === "javis.chan,javis.plain", [pgOld.calls, got.map(g => g.id)]);
  check("with the fresh catalog the channel pack shows its channel and passes the guard",
    pgOld.P.updatePlan(got)[0].channels.join() === "shop"
    && pgOld.P.updateGuard(pgOld.P.updatePlan(got)[0],
         { id: "javis.chan", sha256: "aa11", tier: "code", replaces: [], channels: ["channels/shop.py"] }) === "");
  const pgDown = fakePage(() => ({ ok: false, error: "offline" }));
  check("when the catalog cannot be fetched again the list is drawn from what is in hand",
    (await pgDown.P.freshForUpdateAll(old)) === old);

  const far = pack({ id: "javis.far", name: { vi: "Far" }, add_to_brain: true, items_brain: "Work" });
  pg.P.showUpdateAll({}, { innerHTML: "", querySelectorAll: () => [] }, STORE.concat([far]));
  const html = pg.box._html;
  const pgChan = fakePage(() => ({ ok: false }));
  pgChan.P.showUpdateAll({}, { innerHTML: "" }, fresh);
  const rowsHtml = pgChan.box._html.split('data-upd-row="');
  check("a pack that lists an inbox channel is marked on its row, the other is not",
    rowsHtml[1].includes(vi["store.update_all.channel"]) && !rowsHtml[2].includes(vi["store.update_all.channel"]));
  check("the dialog lists every pack with an update", ["javis.data", "javis.code", "javis.new-id", "javis.far"]
    .every((id, i) => html.includes('data-upd-row="' + i + '"')) && !html.includes('data-upd-row="4"'));
  check("the list names the pack a replacement removes", html.includes("<code>javis.old-id</code>"));
  check("the list says before the confirm why the other-brain pack is left alone",
    html.includes("pkm-upd-row skip") && html.includes("Work"));
  check("the confirm button counts only the packs it will update", />[^<]*3[^<]*<\/button>/.test(
    html.slice(html.indexOf('id="pkUpdAllGo"'))), html.slice(html.indexOf('id="pkUpdAllGo"'), html.indexOf('id="pkUpdAllGo"') + 80));
  check("Cancel holds the focus when the dialog opens, so Enter out of habit installs nothing",
    pg.focus.length === 1 && pg.focus[0] === "#pkUpdAllCancel", pg.focus);
  check("nothing is sent before the confirm", pg.calls.length === 0, pg.calls);
  await pg.stub("#pkUpdAllGo").onclick();
  const posts = pg.calls.filter(c => c[1]);
  check("the confirm runs the three packs once, even when pressed again mid-run",
    posts.map(c => c[0]).join(" ") === "/packs/install-url /packs/install /packs/install-url /packs/install "
      + "/packs/install-url /packs/install", posts.map(c => c[0]));
  check("the dialog cannot be closed while packs are being installed",
    midRun && midRun.closed === 0 && midRun.goOff === true, midRun);
  check("a replacement the server left off says so on its own row, the others do not",
    rowNote(pg, 2).innerHTML.includes(vi["store.update_all.now_off"]) && rowNote(pg, 0).innerHTML === "",
    [rowNote(pg, 2).innerHTML, rowNote(pg, 0).innerHTML]);
  check("after the run the result line reports the pack left alone", pg.stub("#pkUpdNote").className.includes("pkm-upd-done")
    && pg.stub("#pkUpdNote").className.includes("mixed") && pg.stub("#pkUpdNote").textContent.includes("3"),
    [pg.stub("#pkUpdNote").className, pg.stub("#pkUpdNote").textContent]);
  check("the confirm button is gone and Close takes the focus",
    pg.stub("#pkUpdAllGo").style.display === "none" && pg.focus[pg.focus.length - 1] === "#pkUpdAllCancel"
    && pg.stub("#pkUpdAllCancel").disabled === false);
  pg.stub("#pkUpdAllCancel").onclick();
  check("closing after the run closes the dialog and reloads the Store",
    pg.box.closed === 1 && pg.calls.some(c => !c[1] && String(c[0]).startsWith("/packs/store")), pg.calls.slice(-1));
  const css = fs.readFileSync(path.join(ROOT, "dashboard", "console.css"), "utf8");
  check("the dialog rows and the banner button are styled",
    [".kho-update-all", ".pkm-upd-list", ".pkm-upd-row", ".pkm-upd-done"].every(k => css.includes(k)));
  const keys = ["store.update_all.btn", "store.update_all.go", "store.update_all.code.title", "store.update_all.code.body",
                "store.update_all.keep_state", "store.update_all.running", "store.update_all.result_ok",
                "store.update_all.result_mixed", "store.update_all.needs_review", "store.update_all.replaces",
                "store.update_all.channel", "store.update_all.channel.body", "store.update_all.other_brain",
                "store.update_all.now_off", "store.update_all.stale_catalog", "store.update_all.st.run", "store.update_all.st.done",
                "store.update_all.st.fail"];
  check("every text of the flow is in vi.json and en.json", keys.every(k => vi[k] && en[k]),
    keys.filter(k => !vi[k] || !en[k]));
  const dash = String.fromCharCode(0x2014), ndash = String.fromCharCode(0x2013);
  check("no long dash in the new texts",
    keys.every(k => !(vi[k] + en[k]).includes(dash) && !(vi[k] + en[k]).includes(ndash)));

  if (fails.length) {
    console.log("\nFAIL - test_store_update_all: " + fails.length + ": " + fails.join("; "));
    process.exit(1);
  }
  console.log("\nOK - test_store_update_all: all pass");
})();
