/* System health panel (health-panel.js).

       node tests/js/test_health_panel_0199.js

   0.199.0: the Health section of the Work page. 2026-12-13 (owner): the Tasks page lists the open incidents itself, so
   the incident list left this panel; what stays is the read-only scan and the interface errors browsers sent back.
   Nothing had mounted the panel since the Tasks page replaced the Work page, so it opened from Settings > Updates
   and loads with the lazy group "health" instead of with the app. 2026-12-15 (owner): it moved to its own Health tab on
   the Resources page, next to the other readings of the machine, and the button under Updates is gone. */
const fs = require("fs");
const path = require("path");
const ROOT = path.join(__dirname, "../..");
const read = (rel) => fs.readFileSync(path.join(ROOT, rel), "utf8");
const H = require(path.join(ROOT, "dashboard/health-panel.js"));

let fails = 0;
function check(name, ok) { console.log((ok ? "ok   " : "FAIL ") + name); if (!ok) fails++; }

// ---- rows ----
const issue = H.issueHtml({ count: 5, error: "zalo token expired <b>", examples: [{ source: "reminder", title: "Báo cáo" }] });
check("issue escaped with examples", issue.includes("zalo token expired &lt;b&gt;") && issue.includes("Báo cáo"));
const row = H.clientErrorHtml({ msg: "x <b>is</b> not defined", src: "/static/app.js", dong: 42, count: 3, last_at: 1, version: "0.416.0",
  ua: "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile Safari/604.1" });
check("an interface error shows message, file:line, version and device, escaped",
  /x &lt;b&gt;is&lt;\/b&gt; not defined/.test(row) && /app\.js:42/.test(row) && /0\.416\.0/.test(row) && /iPhone Safari/.test(row));
check("the incident list is not part of this panel any more (the Tasks page owns it)",
  H.incidentHtml === undefined && !/\/incidents/.test(read("dashboard/health-panel.js")));

// ---- the panel against a fake page ----
(async () => {
  const calls = [];
  const els = {};
  const el = (id) => (els[id] = els[id] || { id, innerHTML: "", hidden: false, onclick: null });
  const box = { innerHTML: "", querySelector: (s) => el(s.slice(1)) };
  global.window = { t: (k) => k };
  global.fetch = (url, init) => {
    calls.push((init && init.method || "GET") + " " + url);
    const body = url === "/sentinel/scan" ? { window_h: 24, issues: [{ count: 2, error: "boom" }] }
      : url === "/client-errors" ? { errors: [{ msg: "oops", count: 1 }] } : {};
    return Promise.resolve({ json: () => Promise.resolve(body) });
  };
  H.mount(box);
  await new Promise((r) => setTimeout(r, 20));
  check("opening it scans once and reads the interface errors, nothing else", calls.sort().join() === "GET /client-errors,GET /sentinel/scan");
  check("the scan lists failures grouped by cause", /boom/.test(els.hpIssues.innerHTML));
  check("interface errors are listed, with a way to clear them", /oops/.test(els.hpCerr.innerHTML) && els.hpCerrClear.hidden === false);
  await els.hpCerrClear.onclick();
  await new Promise((r) => setTimeout(r, 20));
  check("clearing posts once and reads the list again", calls.filter((c) => c === "POST /client-errors/clear").length === 1
    && calls.filter((c) => c === "GET /client-errors").length === 2);

  check("the panel draws no heading of its own (the Health tab names it)", !/"hp\.head"|"shield"/.test(read("dashboard/health-panel.js")));
  check("the failures heading takes the scan's window", els.hpIssuesHead && els.hpIssuesHead.textContent === "hp.issues_head");

  // ---- wiring ----
  const html = read("dashboard/index.html");
  const res = read("dashboard/resources.js");
  check("the panel loads with the lazy group \"health\", not when the app opens",
    /"health": \[\s*"\/static\/health-panel\.js\?v=\d+"\s*\]/.test(html) && !/<script src="\/static\/health-panel\.js/.test(html));
  check("the Resources page has a Health tab after Alerts",
    /const tabs = \["overview", "performance", "processes", "disk", "alerts", "health"\];/.test(res));
  check("opening that tab loads the group, then mounts the panel in place",
    /JavisNapCham\.goi\("health", show\)/.test(res) && /window\.JavisHealthPanel\.mount\(host\);/.test(res));
  check("the 5-second sampling never redraws it",
    /if \(tab===HEALTH\) return health\(\);\s*if \(!live \|\| !hist\) return;/.test(res) && /if \(body\.querySelector\("\.hp-host"\)\) return;/.test(res));
  const con = read("dashboard/console-settings.js");
  check("Settings > Updates no longer carries the button", !/updHealth|JavisHealthPanel|hp\.open/.test(con));
  check("nothing is asked of the server until then", !/sentinel\/scan|client-errors/.test(con) && !/sentinel\/scan|client-errors/.test(res)
    && !/sentinel\/scan|client-errors/.test(read("dashboard/console.js")));
  const vi = JSON.parse(read("dashboard/i18n/vi.json")), en = JSON.parse(read("dashboard/i18n/en.json"));
  const used = Array.from(new Set(read("dashboard/health-panel.js").match(/"hp\.[a-z_]+"/g) || [])).map((k) => k.slice(1, -1));
  check("every wording it uses is in both languages", used.length > 8 && used.every((k) => vi[k] && en[k]));
  const left = (d) => Object.keys(d).filter((k) => k.indexOf("hp.") === 0 && used.indexOf(k) < 0);
  check("no wording of the removed parts is left behind", left(vi).length === 0 && left(en).length === 0
    && !Object.keys(vi).some((k) => k.indexOf("ww.") === 0) && !Object.keys(en).some((k) => k.indexOf("ww.") === 0));
  check("the tab is named in both languages", vi["res.health"] && en["res.health"]);
  check("the intro sends the reader to the Tasks page for incidents", /Nhiệm vụ/.test(vi["hp.intro"]) && /Tasks page/.test(en["hp.intro"]));

  if (fails) { console.log(`\n${fails} FAILED`); process.exit(1); }
  console.log("\nPASS");
})();
