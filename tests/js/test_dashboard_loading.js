// Exercise concurrent reads without a network or a live shell.
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");
const src = name => fs.readFileSync(path.resolve(__dirname, "../../dashboard", name + ".js"), "utf8");
const pending = () => new Promise(() => {});

async function main() {
  let settings = 0;
  const window = { t: k => k, JavisConnAccounts: {}, JavisConsoleKit: {
    esc: String, iconInner: String, freshSettings() { settings++; return pending(); }
  }};
  vm.runInNewContext(src("console-apps"), {window, fetch: pending, t: window.t});
  window.JavisConsoleApps.renderConnect({});
  assert.equal(settings, 1, "the catalog must not hold up settings");

  const tags = [];
  vm.runInNewContext(src("code-term"), {
    window, location: {}, fetch: pending,
    document: { createElement: () => ({}), head: {appendChild: tag => tags.push(tag)} }
  });
  window.JavisCode.render({classList: {add() {}}, querySelector: () => ({})}, "terminal");
  assert.equal(tags.filter(t => t.src).length, 2, "xterm and its addon should download while status is pending");
  assert.ok(tags.filter(t => t.src).every(t => t.async === false), "addon must execute after xterm");

  // Reopening a tab should fit it once, after mounting, and reuse its last dimensions.
  const sizes = [];
  let fits = 0, closed = 0;
  const hostNode = () => ({classList: {add() {}, toggle() {}}, querySelector: hostNode, appendChild() {}, addEventListener() {}});
  const terminalWindow = {
    t: String, addEventListener() {}, removeEventListener() {},
    Terminal: class {
      constructor(opts) { sizes.push([opts.cols, opts.rows]); this.cols = 52; this.rows = 28; }
      open() {} loadAddon() {} onData() {} onResize() {} focus() {} dispose() {}
    },
    FitAddon: {FitAddon: class {fit() { fits++; }}}
  };
  vm.runInNewContext(src("code-term"), {
    window: terminalWindow, location: {}, document: {createElement: hostNode},
    WebSocket: class {close() { closed++; }}, setTimeout() {}, clearTimeout() {},
    fetch: async () => ({ok:true, json:async () => ({bat:true})})
  });
  for (let i = 0; i < 2; i++) {
    terminalWindow.JavisCode.render(hostNode(), "terminal");
    await new Promise(resolve => setImmediate(resolve));
    terminalWindow.JavisCode.roi();
  }
  assert.equal(closed, 2);
  assert.equal(fits, 2, "one initial fit per visible terminal");
  assert.deepEqual(sizes[1], [52, 28]);
  const code = src("console");
  const samples = {};
  const helpers = code.slice(code.indexOf("  const navigationSamples"), code.indexOf("  function navigateTo(id)"));
  vm.runInNewContext(helpers + "\nwindow.save = saveViewport; window.restore = restoreViewport;", {window: samples});
  const view = { scrollTop: 280 };
  samples.save("mcp", view);
  view.scrollTop = 0;
  samples.restore("mcp", view);
  assert.equal(view.scrollTop, 280);
  view.scrollTop = 30;
  samples.restore("mcp", view);
  assert.equal(view.scrollTop, 30, "never fight scrolling during a slow load");
  samples.save("account", view);
  view.scrollTop = 0;
  samples.restore("account", view);
  assert.equal(view.scrollTop, 0, "skip private account pages");
  const block = code.slice(code.indexOf("  async function renderChannels("), code.indexOf("  function achPanel("));
  let selected;
  const host = { isConnected: true, querySelectorAll: () => [], querySelector: () => ({setAttribute() {}}) };
  await Promise.race([vm.runInNewContext(block + "\nrenderChannels(host)", {
    window, host, t: window.t, esc: String, infoPair: String, infoBtn: String, infoBody: String,
    Icons: {kenh: String}, ADMIN_CH: [{key:"telegram"}, {key:"slack"}],
    ACH_TAB_KEY: "key", localStorage: {getItem: () => "telegram"},
    freshSettings: async () => ({}), achFetch: def => def.key === "telegram" ? Promise.resolve({}) : pending(),
    achState: () => ({state:"off"}), achPanel: (_, def) => {selected = def.key;}
  }), new Promise(resolve => setImmediate(resolve))]);
  assert.equal(selected, "telegram", "a slow inactive channel must not delay the saved tab");
}
main().catch(e => { console.error(e); process.exitCode = 1; });
