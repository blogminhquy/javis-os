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
async function firstSend(ok, disconnected = false, action = "") {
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
  let lastInput, finished = false;
  env.syncActiveUI = () => { lastInput = env.chatInput.value; };
  env.turn.turnDone = () => { finished = true; };
  env.window = env;
  env.recordTurn = (role,text) => { env.convo.push({role,text}); return env.convo.at(-1); };
  vm.runInNewContext(app.slice(app.indexOf("function sendMessage(text, opts)"), app.indexOf("\n}", app.indexOf("function sendMessage(text, opts)"))+2), env);
  if (action === "retry") {
    env.savedSessionId = "first";
    env.JavisModelBar.pendingSave = env.JavisModelBar.claimPending;
  }
  let notice;
  if (action === "switch") {
    env.document.createElement = () => ({setAttribute: noop, appendChild(button) {this.button = button;}, remove: noop});
    Object.assign(env, {chatAppend:el=>{notice=el;}, scrollBottom:noop, addEventListener:noop, removeEventListener:noop,
      openStoredSession:async sid=>{env.savedSessionId=sid;}, tinDocFile:()=>"", clearAttachments:()=>{env.pendingAttachments=[];}});
    env.pendingAttachments = [{path:"test.pdf", name:"test.pdf"}];
    env.chatInput.focus = noop;
    vm.runInNewContext(app.slice(app.indexOf("function keepUnsentDraft("), app.indexOf("\n}", app.indexOf("function keepUnsentDraft("))+2), env);
  }
  env.sendMessage();
  if (action === "reload") {
    const saved = JSON.stringify({convo:env.convo, sessionId:"first", brain:"brain"});
    const tab = {localStorage:{getItem:()=>saved}, SESSION_KEY:"chat", chatInput:{value:""}, pendingAttachments:[],
      syncActiveUI:noop, datMoiTinCu:noop, notifySessions:noop, renderChips:noop, t:k=>k, ghiChuThoang:noop,
      _safeDraw:noop, _ownCopy:() => true, scrollBottom:noop, ghimDay:noop, sessionOpenSeq:0};
    tab.window = tab;
    vm.runInNewContext(app.slice(app.indexOf("function restoreSession()"),app.indexOf("\n}",app.indexOf("function restoreSession()"))+2)+"\nrestoreSession()", tab);
    assert.equal(tab.chatInput.value, "hello");
    assert.equal(tab.convo.length, 0);
  }
  if (action === "double") {
    env.chatInput.value = "follow up";
    env.guiBoSung = () => assert.fail("the second message overtook the model save");
    env.sendMessage();
    assert.equal(env.chatInput.value, "follow up");
    assert.ok(notices.includes("mpick.saving"));
  }
  if (action === "stop") {
    Object.assign(env, {adaptiveCurrent:new Map(), _luotDaDung:{}, fetch:async()=>({})});
    vm.runInNewContext(app.slice(app.indexOf("function stopCurrent()"), app.indexOf("\n}", app.indexOf("function stopCurrent()"))+2), env);
    env.stopCurrent();
  }
  if (action === "switch") {
    env.savedSessionId = "other";
    env.chatInput.value = "another draft";
    env.convo = [];
  }
  assert.equal(sent.length, 0);
  assert.equal(queued.length, 0, "reconnection must not resend before the pin is saved");
  if (disconnected) env.ws.readyState = 3;
  release(ok);
  await new Promise(r=>setImmediate(r));
  assert.equal(sent.length, ok && !disconnected && action !== "stop" ? 1 : 0);
  assert.deepEqual(queued, sent, "only dispatched messages can be replayed on reconnect");
  if (action === "switch") {
    await notice.button.onclick();
    assert.equal(env.chatInput.value, "another draft");
    assert.equal(env.savedSessionId, "other");
    env.chatInput.value = "";
    await notice.button.onclick();
    assert.equal(env.chatInput.value, "hello");
    assert.equal(env.pendingAttachments[0].path, "test.pdf");
    assert.equal(env.savedSessionId, "first");
    return;
  }
  assert.equal(env.convo.length, sent.length, "a failed save leaves only the draft");
  if (sent.length) assert.equal(env.convo[0].unsent, undefined);
  if (!ok || disconnected) {
    assert.equal(env.chatInput.value, "hello");
    assert.equal(lastInput, "hello");
    assert.ok(finished);
    assert.ok(notices.includes(disconnected ? "app.ws_mat_ket_noi" : "mpick.save_failed"));
  }
}
(async () => {
  await firstSend(true);
  await firstSend(false);
  await firstSend(true, true);
  await firstSend(true, false, "stop");
  await firstSend(true, false, "retry");
  await firstSend(true, false, "double");
  await firstSend(true, false, "reload");
  await firstSend(false, false, "switch");
  const fast = page();
  let finishPreview;
  fast.route = new Promise(r => finishPreview = r);
  const preview = fast.refresh();
  const initial = fast.bar.claimPending(fast.sid = "fast");
  finishPreview({provider:prov, model:astra, preferred:true});
  await Promise.all([preview, initial]);
  assert.equal(fast.posts[0][1].model, astra);
  assert.equal(fast.posts[0][1].automatic, "1");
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
