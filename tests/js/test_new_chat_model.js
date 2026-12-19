// Exercise the actual composer, including a late answer about the default route.
const fs = require("node:fs"), vm = require("node:vm"), assert = require("node:assert/strict");
const read = name => fs.readFileSync(require("node:path").join(__dirname, "../../dashboard", name), "utf8");
const prov = "openai-oauth", sol = "gpt-6.1-sol", astra = "gpt-6.3-astra";
const fallback = { provider: prov, model: sol, fallback: true, selected_provider: "anthropic-cli", reason: "quota" };
const settings = { model: { main: { provider: "anthropic-cli", model: "opus" },
  providers: [{ id: prov, configured: true, label: "ChatGPT", models: [sol, astra] }] } };
const response = value => ({ok: true, json: async () => value});
function page() {
  const doc = {}, listeners = {}, posts = [], text = {};
  const env = { sid: null, route: fallback, posts, text, meta: {}, brain: "brain" };
  const sb = {
    document: { readyState: "loading", addEventListener(k, f) { doc[k] = f; },
      getElementById: id => id === "mbModelTxt" ? text : null },
    matchMedia: () => ({matches: false}), t: k => k, addEventListener(k, f) { listeners[k] = f; },
    JavisSessions: {current: () => env.sid, brain: () => env.brain},
    FormData, setTimeout, clearTimeout, console,
    fetch: async (url, init) => {
      if (url === "/settings") return response(settings);
      if (url.startsWith("/chat/route")) return response(await env.route);
      if (url.endsWith("/meta")) return response(await env.meta);
      if (url.endsWith("/model")) {
        posts.push([url, Object.fromEntries(init.body)]);
        return await env.save || response({ok: true});
      }
      throw Error(url);
    }
  };
  sb.window = sb;
  vm.runInNewContext(read("model-picker.js"), sb);
  env.bar = sb.JavisModelBar;
  env.init = sb.initModelBar;
  env.refresh = () => listeners["javis:sessions-changed"]({detail:{}});
  env.pick = model => doc.click({target: {closest: sel => sel === "#mbPop" || (sel === ".mb-item" && {dataset:{prov,model}})}});
  return env;
}
// Run the actual first-message path, with a delayed model POST and a live socket.
async function firstSend(ok, disconnected = false) {
  const app = read("app.js");
  let release;
  const sent = [], queued = [], notices = [];
  const noop = () => {};
  const env = {
    convo:[], persistSession:noop, chatInput: {value:"hello", style:{}}, document:{body:{classList:{contains:()=>false}}},
    ws:{readyState:1}, WebSocket:{OPEN:1}, savedSessionId:null, newSid:()=>"first",
    JavisModelBar:{claimPending:()=>new Promise(r=>{release=r;}), noteStamped:noop},
    JavisAsk:{freezeAll:noop}, turns:{}, _pinWait:null, _luotSeq:0, _quote:null, _gocCongSu:{},
    pendingAttachments:[], _tuGiong:false, handsFree:false, voiceMode:"", adaptiveCapable:false,
    voice:{stopSpeaking:noop,resetSpokenWords:noop}, cum:{reset:noop}, turn:{turnStart:noop},
    boiNguCanh:x=>x, currentBrainPath:()=>"brain", t:k=>k, ghiChuThoang:k=>notices.push(k),
    _unacked:queued, _trackUnacked:()=>queued.push({id:"msg"}), _sendUnacked:u=>sent.push(u),
    _dropUnacked:()=>queued.pop()
  };
  for (const f of ["dropSuggest","ketThucTheoLoi","nhapGiong","appendUserMessage","recordTurn","clearAttachments",
                   "setSessionRunning","runActions","showActivity","syncActiveUI","hideActivity","renderChips","notifySessions"])
    env[f] = noop;
  env.window = env;
  env.recordTurn = (role,text) => { env.convo.push({role,text}); return env.convo.at(-1); };
  vm.runInNewContext(app.slice(app.indexOf("function sendMessage(text, opts)"), app.indexOf("\n}", app.indexOf("function sendMessage(text, opts)"))+2), env);
  env.sendMessage();
  assert.equal(sent.length, 0);
  assert.equal(queued.length, 0, "reconnection must not resend before the pin is saved");
  if (disconnected) env.ws.readyState = 3;
  release(ok);
  await new Promise(r=>setImmediate(r));
  assert.equal(sent.length, ok && !disconnected ? 1 : 0);
  assert.equal(env.convo.length, sent.length, "a failed save leaves only the draft");
  if (!ok || disconnected) {
    assert.equal(env.chatInput.value, "hello");
    assert.ok(notices.includes(disconnected ? "app.ws_mat_ket_noi" : "mpick.save_failed"));
  }
}
(async () => {
  await firstSend(true);
  await firstSend(false);
  await firstSend(true, true);
  const e = page();
  await e.init();
  assert.equal(e.bar.hienTai().model, sol);
  let release;
  e.route = new Promise(r => release = r);
  const late = e.refresh();
  const click = e.pick(astra);
  release(fallback);
  await Promise.all([late, click]);
  assert.equal(e.text.textContent, "GPT-6.3 astra", "the fallback must not mask a manual pick");
  await e.refresh();
  assert.equal(e.bar.hienTai().model, astra);
  e.save = new Promise(r => release = r);
  e.sid = "new1";
  const wait = e.bar.claimPending(e.sid);
  assert.equal(typeof wait?.then, "function", "the first send needs a promise for the model write");
  assert.equal(e.posts[0][1].model, astra);
  assert.equal(e.posts[0][1].automatic, undefined);
  const refreshDuringSave = e.refresh();
  await new Promise(r=>setImmediate(r));
  assert.equal(e.bar.hienTai().model, astra, "a refresh during the pin POST must not read stale session metadata");
  e.meta = {pinned_provider:prov, pinned_model:astra};
  release(response({ok:true}));
  await Promise.all([wait, refreshDuringSave]);
  assert.equal(e.bar.hienTai().model, astra);
  e.bar.noteRoute(e.sid, fallback);
  assert.equal(e.bar.hienTai().model, sol, "an actual reroute still wins");
  e.sid = "older";
  e.meta = { pinned_provider: prov, pinned_model: sol };
  await e.refresh();
  assert.equal(e.bar.hienTai().model, sol);
  e.sid = null;
  e.route = {provider:prov, model:astra, preferred:true, fallback:false};
  await e.refresh();
  assert.equal(e.bar.hienTai().model, astra);
  await e.bar.claimPending(e.sid = "new2");
  assert.equal(e.posts[1][1].automatic, "1", "an inferred pick must not train itself");
  e.sid = null;
  await e.refresh();
  await e.pick(sol);
  assert.equal(e.bar.hienTai().model, sol, "the click wins over a frequent model");
  e.brain = "another";
  e.route = fallback;
  await e.refresh();
  assert.equal(e.bar.claimPending(e.sid = "new3") == null, true, "a pending pick stays in its brain");
  assert.equal(e.posts.length, 2);
  e.save = new Promise(r => release = r);
  const first = e.pick(sol);
  const last = e.pick(astra);
  assert.equal(e.bar.hienTai().model, astra);
  assert.equal(e.posts.length, 3, "the second write waits for the first");
  release(response({ok:true}));
  await Promise.all([first, last]);
  assert.deepEqual(e.posts.slice(2).map(post => post[1].model), [sol, astra]);
  assert.equal(e.bar.hienTai().model, astra);
  console.log("ok   new chat model, fallback, first send and switching brains");
})().catch(e => {console.error(e);process.exitCode=1;});
