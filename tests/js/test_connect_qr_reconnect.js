/* Issue #2711: Reconnect on a QR connection opens the QR code, for Zalo and for a Store pack alike.
   Runs the real reconnectAccount and openQrFlow of dashboard/console-apps.js with stubs around them.
   node tests/js/test_connect_qr_reconnect.js */
"use strict";
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const src = fs.readFileSync(path.join(__dirname, "..", "..", "dashboard", "console-apps.js"), "utf8");

function fnSource(name) {
  const start = src.indexOf("  function " + name + "(");
  assert(start > 0, name + " exists");
  return src.slice(start, src.indexOf("\n  }\n", start) + 5);
}

async function reconnect(con) {
  const calls = [];
  let html = "", rekey = false;
  const nodes = {};
  const node = (sel) => nodes[sel] || (nodes[sel] = { style: {}, innerHTML: "", textContent: "", value: "typed", checked: false });
  const env = {
    window: { t: (k) => k }, K: {}, esc: String, safeHref: String, WARN_ICON: "", CHECK_ICON: "",
    mHead: (x) => x, closeConnModal() {}, renderConnect() {}, offerCompanionPack() { calls.push(["pack"]); },
    openReKey() { rekey = true; }, openMcpForm() {}, openOauthReKey() {}, hasClientFields: () => false, webSignIn: (x) => x,
    connModal: (h) => { html = h; return { querySelector: (s) => (s === "#qAck" && !h.includes('id="qAck"') ? null : node(s)) }; },
    postJson: async (url, body) => { calls.push([url, body]); return { ok: true, sid: "s1" }; },
    fetch: async () => ({ json: async () => ({ state: "done", renewed: true, conn_id: "c1", label: "My shop" }) }),
    setInterval: (f) => { env.poll = f; return 1; }, clearInterval() {}, setTimeout: (f) => { env.close = f; },
  };
  const names = Object.keys(env);
  const run = new Function(...names, fnSource("reconnectAccount") + fnSource("openQrFlow") + "\nreturn reconnectAccount;");
  run(...names.map((n) => env[n]))({}, { id: "c1", connector_id: con.id, label: "My shop", auth: "qr" }, con);
  assert(!rekey, con.id + ": the empty key form is not opened");
  assert(html.includes("cs.cn_qr_relogin_head") && html.includes("My shop"), con.id + ": the QR dialog names the connection");
  assert(!html.includes('id="qLabel"'), con.id + ": no name field, the connection keeps its own");
  await nodes["#qGo"].onclick();
  await env.poll();
  env.close();
  return { calls, html };
}

(async () => {
  const zalo = await reconnect({ id: "zalo", name: "Zalo", auth_type: "qr", qr_login: false });
  assert.deepStrictEqual(zalo.calls[0], ["/connect/zalo/start", { conn_id: "c1" }]);
  const pack = await reconnect({ id: "demo-qr", name: "Demo", auth_type: "qr", qr_login: true, warnings: ["Unofficial."] });
  assert.deepStrictEqual(pack.calls[0], ["/connect/qr/start", { connector_id: "demo-qr", conn_id: "c1" }]);
  assert(pack.html.includes('id="qAck"'), "the pack's warnings are still acknowledged first");
  for (const r of [zalo, pack]) {
    assert.deepStrictEqual(r.calls[1], ["/connect/health/check", { id: "c1" }], "health is checked again after the scan");
    assert.strictEqual(r.calls.length, 2, "a renewed connection is not offered its store pack again");
  }
  console.log("ok   Reconnect on a QR connection: QR dialog, same connection, health checked");
})().catch((e) => { console.error(e); process.exit(1); });
