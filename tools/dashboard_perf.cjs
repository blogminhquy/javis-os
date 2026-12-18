// Optional browser check. Run with Playwright against a disposable, offline test server on loopback.
// It opens a Terminal tab. Never point it at an owner's running instance.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
// JAVIS_TEST_PORT=... node tools/dashboard_perf.cjs [--baseline]
const port = Number(process.env.JAVIS_TEST_PORT);
assert.ok(Number.isInteger(port) && port > 1024 && port < 65536, "Set JAVIS_TEST_PORT to the disposable server port");
const baseline = process.argv.includes("--baseline");
async function run(browser) {
  const p = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, serviceWorkers: "block" });
  const errors = [], workers = [];
  p.on("worker", worker => workers.push(new URL(worker.url()).pathname));
  p.on("pageerror", e => errors.push(e.message));
  const cd = await p.context().newCDPSession(p);
  await cd.send("Network.enable");
  await cd.send("Network.setBlockedURLs", { urls: ["https://*", "wss://*"] });
  await cd.send("Emulation.setCPUThrottlingRate", { rate: 4 });
  await p.addInitScript(() => {
    performance.setResourceTimingBufferSize(5000);
    localStorage.setItem("javis.adminChannelTab", "telegram");
  });
  await p.goto("http://127.0.0.1:" + port + "/", { timeout: 60000 });
  await p.waitForFunction(() => window.Alpine?.store("nav")?.go && window.JavisNapCham);
  await p.waitForTimeout(4200);
  const boot = await p.evaluate(() => ({
    bytes: performance.getEntriesByType("resource").filter(r => r.name.startsWith(location.origin + "/static/"))
      .reduce((n, r) => n + r.transferSize, 0),
    groups: Object.keys(JavisNapCham.nhom()).filter(k => JavisNapCham.daXong(k))
  }));
  console.log("startup", boot.bytes, boot.groups.length);
  const times = {};
  for (let i = 0; i < 3; ++i) {
    for (const [id, selector] of Object.entries({
      mcp: "#mcpTabDaNoi", channels: "#ach-panel input", settings: "#vpTz", terminal: ".xterm-screen", files: "#fmList .fm-row, #fmList .empty"
    })) {
      const ms = await p.evaluate(async ([id, selector]) => {
        const t = performance.now();
        Alpine.store("nav").go(id);
        while (!document.querySelector("#cviewBody " + selector)) {
          if (performance.now() - t > 10000) throw new Error("No " + selector);
          await new Promise(requestAnimationFrame);
        }
        await new Promise(requestAnimationFrame);
        return Math.round(performance.now() - t);
      }, [id, selector]);
      (times[id] ||= []).push(ms);
      await p.waitForTimeout(450);
      if (id === "mcp" && i === 0) console.log("hidden cards", await p.locator("#mcpTabSanCo[hidden] *").count());
    }
  }
  console.log("navigation ms", JSON.stringify(times));
  assert.deepEqual(errors, []);
  if (baseline) return;
  await p.evaluate(() => Alpine.store("nav").go("mcp"));
  await p.waitForSelector("#mcpDiSanCo");
  assert.equal(await p.locator("#mcpTabSanCo .cat-card").count(), 0, "hidden catalog eagerly mounted");
  await p.click("#mcpDiSanCo");
  await p.waitForSelector("#catGrid [data-connect]");
  await p.fill("#catQ", "no-match-899123");
  assert.equal(await p.locator("#catGrid .cat-card:visible").count(), 0);
  await p.fill("#catQ", "");
  assert.ok(await p.locator("#catGrid .cat-card:visible").count());
  {
    await p.evaluate(() => {
      const original = window.fetch;
      window.fetch = (url, opts) => {
        if (!String(url).startsWith("/files/list?")) return original(url, opts);
        const items = Array.from({length: 1500}, (_, i) => ({name: "note-" + i + ".md", ext: ".md", type: "file", size: i}));
        return Promise.resolve(new Response(JSON.stringify({items, path: "demo", home: "demo"})));
      };
      Alpine.store("nav").go("files");
    });
    await p.waitForSelector("#fmList .fm-row");
    const count = await p.locator("#fmList .fm-row").count();
    console.log("rendered rows for 1500 files", count);
    assert.ok(count < 100, "large folders must not mount every row");
    await p.locator("#cviewBody").evaluate(el => { el.scrollTop = el.scrollHeight; });
    await p.waitForFunction(() => [...document.querySelectorAll("#fmList .fm-name")].some(n => n.textContent === "note-1499.md"));
    await p.locator("#cviewBody").evaluate(el => { el.scrollTop = 0; });
    await p.waitForFunction(() => document.querySelector("#fmList .fm-name")?.textContent === "note-0.md");
    await p.evaluate(() => window.JavisOpenFiles("note-970.md"));
    await p.waitForFunction(() => document.querySelector(".fm-target .fm-name")?.textContent === "note-970.md");
    await p.setViewportSize({ width: 1280, height: 860 });
    await p.locator("#cviewBody").evaluate(el => { el.scrollTop = el.scrollHeight; });
    await p.waitForFunction(() => [...document.querySelectorAll("#fmList .fm-name")].some(n => n.textContent === "note-1499.md"));
    await p.evaluate(() => Alpine.store("nav").go("settings"));
    await p.waitForFunction(() => document.querySelector("#vpTz")?.options.length > 100);
    await p.waitForSelector("#raBox .ra-row", {state:"attached"});
    assert.ok(workers.includes("/static/tz-picker.js"), "worker must start");
    const samples = await p.evaluate(() => window.JavisPagePerformance?.samples());
    assert.ok(samples?.some(x => x.page === "mcp" && x.ms > 0), "navigation timings recorded");
    assert.ok(samples.length <= 80);
  }
  assert.deepEqual(errors, []);
}
(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROME || undefined });
  try { await run(browser); } finally { await browser.close(); }
})().catch(e => { console.error(e); process.exitCode = 1; });
