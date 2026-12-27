/* The Browser page when the server closes its socket because the sign-in session ended (close code 1008).

   node tests/js/test_browser_panel_session_end.js

   The server closes every socket of a session that ended (server/session_sockets.py). The device may still be signed
   in with a newer session: it has just changed its password, and the answer with its new cookie arrives a few
   milliseconds AFTER the close. So the page must wait, ask /auth/status, connect again when signed in, and show
   "sign in" only to a device that is really signed out, asked twice.

   The real text of connect / sessionEnded / retryLater from dashboard/browser-panel.js runs here against a manual
   clock, a fake WebSocket and a fake fetch. */
const fs = require("fs");
const path = require("path");
const src = fs.readFileSync(path.join(__dirname, "../../dashboard/browser-panel.js"), "utf8");
const B = require("../../dashboard/browser-panel.js");

const fails = [];
function check(name, ok, extra) {
  console.log((ok ? "ok   " : "FAIL ") + name + (!ok && extra ? "  [" + extra + "]" : ""));
  if (!ok) fails.push(name);
}
function cut(from, to) {
  const a = src.indexOf(from), b = src.indexOf(to, a);
  if (a < 0 || b < 0) throw new Error("marker not found: " + from);
  return src.slice(a, b);
}
const code = cut("  function afterSessionEnd(status)", "  var api = {") + cut("  function connect() {", "  function send(obj) {");

function world() {
  const w = { now: 0, timers: [], sockets: [], asks: [], seq: 0 };
  const settle = async () => { for (let i = 0; i < 20; i++) await Promise.resolve(); };
  w.setTimeout = (fn, ms) => { const id = ++w.seq; w.timers.push({ id, at: w.now + ms, fn }); return id; };
  w.clearTimeout = (id) => { w.timers = w.timers.filter((t) => t.id !== id); };
  w.advance = async (ms) => {
    const end = w.now + ms;
    for (;;) {
      const due = w.timers.filter((t) => t.at <= end).sort((a, b) => a.at - b.at)[0];
      if (!due) break;
      w.timers = w.timers.filter((t) => t !== due);
      w.now = due.at;
      due.fn();
      await settle();
    }
    w.now = end;
    await settle();
  };
  w.WebSocket = function (url) { this.url = url; w.sockets.push(this); this.close = () => {}; };
  w.fetch = (url) => new Promise((res, rej) => { w.asks.push({ url, res, rej, at: w.now }); });
  w.answer = async (i, status) => { w.asks[i].res({ json: () => Promise.resolve(status) }); await settle(); };
  w.fail = async (i) => { w.asks[i].rej(new Error("network")); await settle(); };
  const make = new Function("w", `
    var S = null, WS_BASE = "ws://x";
    var setTimeout = w.setTimeout, clearTimeout = w.clearTimeout, WebSocket = w.WebSocket, fetch = w.fetch;
    function brain() { return "brain"; } function drawAll() {} function tw(k) { return k; }
    function onMessage() {} function onFrame() {}
    ${code}
    return {
      enter: function () { S = { ws: null, gen: 0, retry: 0, retryTimer: 0, gone: false, state: "connecting", err: null, exts: { gone: function () {} } }; connect(); return S; },
      leave: function () { var s = S; S = null; s.gone = true; clearTimeout(s.retryTimer); },
    };`);
  w.page = make(w);
  return w;
}
const IN = { auth_required: true, authed: true }, OUT = { auth_required: true, authed: false };
const WAIT = B.SESSION_END_WAIT_MS;

(async () => {
  check("the wait covers the answer that carries the new cookie", WAIT >= 1000 && B.SESSION_END_ASKS >= 2, WAIT + " / " + B.SESSION_END_ASKS);

  // A device still signed in: one question after the wait, one new socket, nothing left over.
  let w = world(), S = w.page.enter();
  w.sockets[0].onopen(); w.sockets[0].onclose({ code: 1008 });
  check("a 1008 shows reconnecting and asks nothing yet", S.state === "reconnecting" && w.asks.length === 0);
  await w.advance(WAIT - 1);
  check("nothing is asked before the wait is over", w.asks.length === 0 && w.sockets.length === 1);
  await w.advance(1);
  check("then /auth/status is asked", w.asks.length === 1 && w.asks[0].url === "/auth/status");
  await w.answer(0, IN);
  check("signed in: exactly one new socket and no timer left", w.sockets.length === 2 && w.timers.length === 0,
    "sockets " + w.sockets.length + " timers " + w.timers.length);
  await w.advance(60000);
  check("... and nothing more in the next minute", w.sockets.length === 2 && w.asks.length === 1);

  // The answer with the new cookie was late: the first question says signed out, the second says signed in.
  w = world(); S = w.page.enter();
  w.sockets[0].onopen(); w.sockets[0].onclose({ code: 1008 });
  await w.advance(WAIT); await w.answer(0, OUT);
  check("one signed-out answer is not believed yet", S.state === "reconnecting" && S.err === null && w.sockets.length === 1);
  await w.advance(WAIT);
  check("it is asked a second time after another wait", w.asks.length === 2);
  await w.answer(1, IN);
  check("signed in the second time: connected again, no message", w.sockets.length === 2 && S.err === null);

  // A device really signed out.
  w = world(); S = w.page.enter();
  w.sockets[0].onopen(); w.sockets[0].onclose({ code: 1008 });
  await w.advance(WAIT); await w.answer(0, OUT); await w.advance(WAIT); await w.answer(1, OUT);
  check("signed out twice: the sign-in message, no new socket, no timer", S.state === "error" && S.err && S.err.code === "auth"
    && S.err.message === "brw.signin_needed" && w.sockets.length === 1 && w.timers.length === 0);
  await w.advance(60000);
  check("... and it stops there", w.asks.length === 2 && w.sockets.length === 1);

  // The question cannot be asked: try the socket again, and a refusal falls into the ordinary backoff.
  w = world(); S = w.page.enter();
  w.sockets[0].onopen(); w.sockets[0].onclose({ code: 1008 });
  await w.advance(WAIT); await w.fail(0);
  check("a question that fails counts as try again", w.sockets.length === 2);
  w.sockets[1].onclose({ code: 1006 });
  check("... and a refused handshake goes to the ordinary backoff", S.state === "reconnecting" && w.timers.length === 1
    && w.timers[0].at - w.now === 1000);

  // The page is left during the wait, or while the question is in flight.
  w = world(); S = w.page.enter();
  w.sockets[0].onopen(); w.sockets[0].onclose({ code: 1008 });
  await w.advance(WAIT / 2); w.page.leave(); await w.advance(60000);
  check("left during the wait: no question, no socket", w.asks.length === 0 && w.sockets.length === 1);
  w = world(); S = w.page.enter();
  w.sockets[0].onopen(); w.sockets[0].onclose({ code: 1008 });
  await w.advance(WAIT); w.page.leave(); await w.answer(0, IN);
  check("left while the question was in flight: no socket", w.sockets.length === 1);

  // Left and opened again while the question was in flight: the old answer belongs to nobody.
  w = world(); S = w.page.enter();
  w.sockets[0].onopen(); w.sockets[0].onclose({ code: 1008 });
  await w.advance(WAIT); w.page.leave();
  const S2 = w.page.enter();
  check("(the page opened again has its own socket)", w.sockets.length === 2);
  await w.answer(0, IN);
  check("an answer for the earlier visit opens no second socket on the new one", w.sockets.length === 2);
  w = world(); S = w.page.enter();
  w.sockets[0].onopen(); w.sockets[0].onclose({ code: 1008 });
  await w.advance(WAIT); await w.answer(0, OUT); await w.advance(WAIT); w.page.leave();
  const S3 = w.page.enter();
  await w.answer(1, OUT);
  check("... and writes no sign-in message onto it", S3.state !== "error" && S3.err === null && S2.err === null);

  // Any other close code keeps its old path.
  w = world(); S = w.page.enter();
  w.sockets[0].onopen(); w.sockets[0].onclose({ code: 1006 });
  check("another close code asks nothing and uses the ordinary backoff", w.asks.length === 0 && w.timers.length === 1
    && w.timers[0].at - w.now === 1000);

  if (fails.length) { console.log("\nFAIL - test_browser_panel_session_end: " + fails.length); process.exit(1); }
  console.log("\nOK - test_browser_panel_session_end");
})().catch((e) => { console.error(e); process.exit(1); });
