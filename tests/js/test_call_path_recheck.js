/* ChatGPT Live that rests (OpenAI refused the call, or the plan is out of quota) comes back in a page that stays open.
   Runs the production functions of dashboard/app.js; no microphone, no network. Report 28/12/2026. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('dashboard/app.js', 'utf8');

const LIVE = { engine: 'chatgpt', voice_mode: 'live', basic_mode: 'standard', reason: 'auto', detail: '' };
const RESTING = { engine: 'basic', voice_mode: 'standard', basic_mode: 'standard', reason: 'auto_basic', detail: 'refused' };
const noop = () => {};

function page() {
  const box = {
    window: { t: x => x, JavisVoiceLive: { stop: noop } }, document: { body: { classList: { remove: noop } } },
    attention: { enabled: false, stop: noop, keepActive: noop }, adaptive: { start: noop, cancel: noop },
    voice: { isListening: false, isTranscribing: false, isSupported: () => true, startListening: noop, cancelListening: noop, stopSpeaking: noop },
    voiceBtn: { classList: { add: noop, remove: noop }, setAttribute: noop }, callBar: null,
    handsFree: true, voiceMode: 'standard', _liveStartSeq: 0, _liveWaitingWake: false,
    ghiChuThoang: noop, tenDuongGoi: () => '', sendMessage: noop, batLive: () => { box.lives++; return true; }, lives: 0,
    answer: LIVE, asked: 0, timers: new Map(), nextTimer: 1,
    fetch: async () => { box.asked++; return { json: () => box.answer }; },
    setTimeout: (fn, ms) => { box.timers.set(box.nextTimer, { fn, ms }); return box.nextTimer++; },
    clearTimeout: id => box.timers.delete(id),
  };
  vm.createContext(box);
  const at = source.indexOf('var CALL_RECHECK_MS');
  vm.runInContext(source.slice(at, source.indexOf('var _callMuted', at)), box);
  vm.runInContext('var _callInfo = {}; const DOI_DUONG_MAX = 3; let _lanDoiDuong = 0;', box);
  for (const name of ['datCheDoGiong', 'chuyenSangCoBan', 'doiDuongGoi']) {
    const p = source.indexOf('function ' + name + '(');
    assert.ok(p > 0, name + ' is in app.js');
    vm.runInContext((source.slice(p - 6, p) === 'async ' ? 'async ' : '') + source.slice(p, source.indexOf('\n}', p) + 2), box);
  }
  vm.runInContext(source.match(/^function tatLive\(\).*$/m)[0], box);
  // The only line of tatRanhTay (hang up) that decides the next call's path.
  const hangUpLine = source.match(/if \(_callInfo && _callInfo\.voice_mode\) datCheDoGiong\(_callInfo\.voice_mode\);/);
  assert.ok(hangUpLine, 'hang-up puts the mode back from _callInfo');
  box.hangUp = () => { box.handsFree = false; vm.runInContext(hangUpLine[0], box); };
  box.tick = async () => { const [[id, t]] = box.timers; box.timers.delete(id); await t.fn(); };
  return box;
}

(async () => {
  // A refused call: Basic now, Live again by itself once the server takes it back.
  let p = page();
  p.rememberCallPath(LIVE); p.datCheDoGiong('live');
  assert.equal(p.timers.size, 0, 'nothing to ask again while Live works');
  p.answer = RESTING;
  await p.doiDuongGoi('');
  assert.equal(p.voiceMode, 'standard', 'the call goes on on Basic');
  assert.equal(p.timers.size, 1);
  p.answer = LIVE;
  await p.tick();
  assert.equal(p.voiceMode, 'standard', 'a call in progress keeps its path');
  assert.equal(p.timers.size, 1, 'and the page asks again later');
  p.hangUp();
  assert.equal(p.voiceMode, 'standard');
  await p.tick();
  assert.equal(p.voiceMode, 'live', 'after the call the mic opens Live again without a reload');
  assert.equal(p.timers.size, 0, 'and the page stops asking');

  // Still resting: keep asking. No answer: keep asking.
  p = page(); p.handsFree = false; p.answer = RESTING;
  p.rememberCallPath(RESTING); p.datCheDoGiong('standard');
  await p.tick();
  assert.equal(p.voiceMode, 'standard');
  assert.equal(p.timers.size, 1);
  p.fetch = async () => { throw new Error('offline'); };
  await p.tick();
  assert.equal(p.timers.size, 1, 'offline: ask again later');

  // A dictation is not interrupted.
  p = page(); p.handsFree = false; p.voice.isListening = true;
  p.rememberCallPath(RESTING);
  await p.tick();
  assert.equal(p.asked, 0);
  assert.equal(p.timers.size, 1);

  // Out of quota works the same way; Basic chosen by hand never asks.
  p = page(); p.rememberCallPath({ ...RESTING, detail: 'quota' });
  assert.equal(p.timers.size, 1);
  p.rememberCallPath({ ...RESTING, reason: 'chosen' });
  assert.equal(p.timers.size, 0);
  assert.equal((source.match(/_callInfo = call;/g) || []).length, 1, 'every new path goes through rememberCallPath');
  console.log('ok test_call_path_recheck');
})().catch(e => { console.error(e); process.exit(1); });
