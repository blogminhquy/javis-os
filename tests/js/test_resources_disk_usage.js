/* What fills the disk, and the disk-full alert, on the Resources page (resources.js, resources.css).

       node tests/js/test_resources_disk_usage.js

   2026-12-15 (owner approved the mockup): the Storage tab shows a bar and a list of what fills the disk, each group
   tagged with what "Ask AI to clean up" may do with it; when the disk alert is on, a banner says how much is left and
   how much is safe to clean, with Ask AI to clean up and a way to the Storage tab. */
const fs = require("fs");
const path = require("path");
const ROOT = path.join(__dirname, "../..");
const read = (rel) => fs.readFileSync(path.join(ROOT, rel), "utf8");

let fails = 0;
function check(name, ok) { console.log((ok ? "ok   " : "FAIL ") + name); if (!ok) fails++; }

const res = read("dashboard/resources.js"), css = read("dashboard/resources.css");
check("the measurement is asked only on the Storage tab or with the disk alert, once",
  /function wantUsage\(\) \{ if \(!usage && !usageState && \(tab === 3 \|\| diskAlert\(\)\)\) loadUsage\(false\); \}/.test(res));
check("one request at a time", /if \(usageState === "busy"\) return;/.test(res));
check("Measure again asks for a fresh one", /action==="remeasure"\) loadUsage\(true\)/.test(res) && /request\("usage" \+ \(fresh \? "\?fresh=1" : ""\)\)/.test(res));
check("the Storage tab is the disk card then the new card; the old Clean up card is gone",
  /\(\)=>\(diskAlert\(\) \? diskBanner\(\) : ""\)\+disk\(\)\+usageCard\(\),/.test(res) && !/button\("cleanup",tr\("scan"\)\)/.test(res));
check("the overview shows the disk banner, other alerts keep their line",
  /const other = hist\.alerts\.find\(k => k !== "disk"\);/.test(res) && /\(diskAlert\(\) \? diskBanner\(\) : ""\) \+ \(other \?/.test(res));
check("the banner offers Ask AI to clean up and the Storage tab",
  /function diskBanner\(\)[\s\S]{0,700}button\("askai", tr\("ask_ai"\), "sparkles"\)[\s\S]{0,200}button\("tab-3", tr\("detail"\), "database"\)/.test(res));
check("the disk card and ring turn to the warning colour", /mr-card-warn/.test(res) && /mr-ring-warn/.test(res)
  && /\.mr-card-warn/.test(css) && /\.mr-ring-warn/.test(css));
check("every group has a colour", ["docker", "backups", "trash", "cache", "logs", "brain", "javis", "system"]
  .every((g) => new RegExp("--mr-g-" + g + ":").test(css)));
check("the banner buttons are 44px high and split the width on a phone",
  /\.mr-alert button \{ min-height:44px;/.test(css) && /\.mr-alert-actions \{ width:100%; display:grid; grid-template-columns:1fr 1fr; \}/.test(css));

const vi = JSON.parse(read("dashboard/i18n/vi.json")), en = JSON.parse(read("dashboard/i18n/en.json"));
const keys = Array.from(new Set((res.match(/tr\("([a-z_]+)"\)/g) || []).map((m) => "res." + m.slice(4, -2))))
  .concat(["docker", "backups", "trash", "cache", "logs", "brain", "javis", "system"].flatMap((g) => ["res.g_" + g, "res.n_" + g]))
  .concat(["res.n_docker_unused", "res.n_logs_old", "res.tag_ok", "res.tag_ask", "res.tag_keep"]);
const missing = keys.filter((k) => !vi[k] || !en[k]);
check("every wording is in both languages" + (missing.length ? " (missing " + missing.join(", ") + ")" : ""), !missing.length);
check("placeholders match between languages", keys.every((k) => (vi[k] || "").match(/\{\w+\}/g)?.join() === (en[k] || "").match(/\{\w+\}/g)?.join()));
check("the Scan again wording of the removed card is gone", !vi["res.scan"] && !en["res.scan"]);

if (fails) { console.log(`\n${fails} FAILED`); process.exit(1); }
console.log("\nPASS");
