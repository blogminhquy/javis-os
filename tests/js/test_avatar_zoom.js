/* Uploaded avatars (2026-12-05): fit the picture to the round frame before it is saved, and tap the saved picture in
   the agent or team settings to see it whole.

       node tests/js/test_avatar_zoom.js

   Guards:
   0. The frame dialog: zoom starts where the picture covers the frame and stops at ZOOM_MAX, the frame never leaves
      the picture, zooming keeps the point under the cursor, and the square kept is exactly what the frame shows.
      Cancel or Esc rejects "cancel" and uploads nothing.
   1. Upload sends the 256px square of the chosen frame PLUS the whole picture (`full`), uncropped, at most 2048px on
      its long side, WEBP or JPEG (never a multi-MB PNG).
   2. zoom() opens the large copy in the chat's picture viewer; an avatar with no copy opens its small square with a
      note; a strange name opens nothing.
   3. The settings panels make only an uploaded picture a zoom button, the viewer note is plain text, and the strings,
      styles and wiring are in place. */
const assert = require('assert');
const fs = require('fs');
const vm = require('vm');
const path = require('path');
const root = path.join(__dirname, '../..');
const read = (p) => fs.readFileSync(path.join(root, p), 'utf8');
const SRC = read('dashboard/agent-avatar.js');
const UP = read('dashboard/avatar-upload.js');
const NAME = 'a'.repeat(20) + '.webp';

function load(opts) {
  const o = opts || {};
  const appends = [], opens = [], probes = [], canvases = [], dialogs = [], lazyCalls = [];
  const docH = {}, winH = {}, hist = [];
  class FakeImage {
    set src(v) {
      this._src = v;
      if (v.startsWith('blob:')) {
        this.naturalWidth = o.w || 3000; this.naturalHeight = o.h || 4000;
        setTimeout(() => this.onload && this.onload(), 0);
      } else probes.push(this);
    }
    get src() { return this._src; }
  }
  const ctx = {
    history: { pushState: () => hist.push('push'), back: () => hist.push('back') },
    window: { addEventListener: (t, fn) => { winH[t] = fn; }, removeEventListener: (t) => { delete winH[t]; }, t: (k) => k,
      JavisPet: { shapes: () => ({ circle: 1 }), palettes: () => ({ jade: 1 }), previewSvg: () => '<svg><ellipse/></svg>',
        toneOf: () => ['#112233'] },
      JavisLightbox: { open: (...a) => opens.push(a) },
      // The lazy group "avatarupload" is already loaded: goi() calls at once, as nap-cham.js does then.
      JavisNapCham: { cho: () => Promise.resolve(true), goi: (g, fn) => (lazyCalls.push(g), Promise.resolve(fn())) } },
    document: { addEventListener: (t, fn) => { docH[t] = fn; }, removeEventListener: (t) => { delete docH[t]; }, activeElement: null,
      body: { appendChild() {}, classList: { add() {}, remove() {} } },
      createElement: (tag) => {
        if (tag === 'div') {
          // The frame dialog: a stage 300px wide and a range input, enough to drive its handlers.
          const on = (store) => (type, fn) => { store[type] = fn; };
          const stage = { clientWidth: 300, h: {}, insertBefore() {}, firstChild: null, focus() { ctx.document.activeElement = stage; }, setPointerCapture() {},
            getBoundingClientRect: () => ({ left: 0, top: 0 }) };
          stage.addEventListener = on(stage.h);
          const range = { value: '1', h: {} };
          range.addEventListener = on(range.h);
          const box = { h: {}, removed: false, setAttribute() {}, remove() { box.removed = true; }, stage, range,
            querySelector: (sel) => sel === '.aa-crop-stage' ? stage : range,
            press: (act) => box.h.click({ target: { closest: () => ({ getAttribute: () => act }) } }),
            key: (key, target, shiftKey) => docH.keydown({ key, target: target || stage, shiftKey: !!shiftKey,
              preventDefault() {}, stopPropagation() { box.stopped = (box.stopped || 0) + 1; } }),
            buttons: [{ focus() { ctx.document.activeElement = box.buttons[0]; } }, { focus() { ctx.document.activeElement = box.buttons[1]; } }],
            querySelectorAll: () => box.buttons };
          box.addEventListener = on(box.h);
          dialogs.push(box);
          if (o.onDialog) setTimeout(() => o.onDialog(box), 0);
          return box;
        }
        const c = { style: {}, draws: [], fills: 0, getContext: () => ({ drawImage: (...a) => c.draws.push(a), fillRect: () => { c.fills++; } }),
          toBlob(cb, type) {
            const out = type === 'image/webp' && o.noWebp ? 'image/png' : type;
            cb({ type: out, w: c.width, h: c.height });
          } };
        canvases.push(c);
        return c;
      } },
    URL: { createObjectURL: () => 'blob:1', revokeObjectURL() {} },
    Image: FakeImage,
    FormData: class { append(k, v, n) { appends.push([k, v, n]); } },
    fetch: async () => ({ ok: true, json: async () => ({ ok: true, image: NAME }) }),
    setTimeout, Promise, Math, String, Number, Object, Array, Error, RegExp, isFinite,
  };
  vm.createContext(ctx);
  vm.runInContext(SRC, ctx);
  vm.runInContext(UP, ctx);
  return { A: ctx.window.JavisAvatar, U: ctx.window.JavisAvatarUpload, appends, opens, probes, canvases, dialogs, lazyCalls, docH, winH, hist, doc: ctx.document };
}
const keepAtOnce = { onDialog: (b) => b.press('ok') };

(async () => {
  // ---- 0. The frame: pure math, then the dialog itself
  let env = load();
  const F = env.U.frameMath;
  let m = F(3000, 4000, 300, { z: 1, cx: 1500, cy: 2000 });
  assert.equal(m.v, 3000, 'zoom 1: the short side fills the frame');
  assert.equal(m.k, 0.1);
  assert.equal(F(3000, 4000, 300, { z: 0.2, cx: 0, cy: 0 }).z, 1, 'CANARY: never below covering the frame');
  assert.equal(F(3000, 4000, 300, { z: 99, cx: 0, cy: 0 }).z, 5, 'never past ZOOM_MAX');
  m = F(3000, 4000, 300, { z: 2, cx: -500, cy: 99999 });
  assert.deepEqual([m.cx, m.cy], [750, 4000 - 750], 'CANARY: the frame never leaves the picture');

  let uploading = 0;
  env = load({ onDialog: (b) => {
    b.press('in');                          // zoom 1.25 around the centre
    b.stage.h.pointerdown({ pointerId: 1, clientX: 100, clientY: 100, preventDefault() {} });
    b.stage.h.pointermove({ pointerId: 1, clientX: 130, clientY: 70 });   // drag right 30 and up 30
    b.stage.h.pointerup({ pointerId: 1 });
    b.press('ok');
  } });
  assert.equal(await env.A.uploadImage({}, () => uploading++), NAME);
  assert.equal(uploading, 1, 'the uploading line comes after the frame is chosen');
  assert(env.dialogs[0].removed, 'the dialog closes');
  // zoom 1.25: k = 0.125, frame 2400px; the drag moves the frame centre by (-240, +240) from (1500, 2000).
  const sq = env.canvases[1].draws[0];
  assert.deepEqual(sq.slice(1, 5), [1260 - 1200, 2240 - 1200, 2400, 2400], 'the square kept is what the frame showed');
  assert.deepEqual(sq.slice(5), [0, 0, 256, 256]);

  env = load({ onDialog: (b) => {
    b.stage.h.wheel({ deltaY: -400, clientX: 0, clientY: 0, preventDefault() {} });   // zoom in at the top left corner
    b.key('Enter');
  } });
  await env.A.uploadImage({});
  const wz = Math.exp(0.8), v = 3000 / wz;
  const wd = env.canvases[1].draws[0];
  // The frame's top left corner sat on the picture point (0, 500) and still does, at the new size.
  assert(Math.abs(wd[1]) < 1e-6 && Math.abs(wd[2] - 500) < 1e-6 && Math.abs(wd[3] - v) < 1e-6,
    'the wheel zooms around the pointer: the corner under it stays put');

  for (const how of ['cancel', 'Escape']) {
    env = load({ onDialog: (b) => (how === 'cancel' ? b.press('cancel') : b.key('Escape')) });
    let err = null;
    await env.A.uploadImage({}).catch((e) => { err = e; });
    assert(env.A.isCancel(err), how + ' rejects "cancel"');
    assert.equal(env.appends.length, 0, how + ': nothing is uploaded');
  }

  // Esc is heard on the document (a click on the title moves focus off the dialog) and stops there, so the editor
  // behind does not close too; the listeners go with the dialog.
  env = load({ onDialog: (b) => b.key('Escape', { notTheStage: 1 }) });
  await env.A.uploadImage({}).catch(() => {});
  assert.equal(env.dialogs[0].stopped, 1, 'Esc stops at the dialog');
  assert(!env.docH.keydown && !env.winH.popstate, 'the key and Back listeners are removed on close');
  // Phone Back closes the dialog (a history step was pushed for it) and leaves the page where it was.
  env = load({ onDialog: () => env.winH.popstate() });
  let backErr = null;
  await env.A.uploadImage({}).catch((e) => { backErr = e; });
  assert(env.A.isCancel(backErr), 'Back cancels the dialog');
  assert.deepEqual(env.hist, ['push'], 'Back used the step itself: nothing more is popped');
  env = load(keepAtOnce);
  await env.A.uploadImage({});
  assert.deepEqual(env.hist, ['push', 'back'], 'closed with a button: the step pushed for Back is taken out again');
  // Tab stays inside the dialog: stage, then its buttons, round again; Shift+Tab goes the other way.
  const seen = [];
  env = load({ onDialog: (b) => {
    const at = () => (env.doc.activeElement === b.stage ? 'stage' : b.buttons.indexOf(env.doc.activeElement));
    b.key('Tab'); seen.push(at());
    b.key('Tab'); seen.push(at());
    b.key('Tab'); seen.push(at());
    b.key('Tab'); seen.push(at());
    b.key('Tab', b.stage, true); seen.push(at());
    b.press('cancel');
  } });
  await env.A.uploadImage({}).catch(() => {});
  assert.deepEqual(seen, [0, 1, 'stage', 0, 'stage'], 'Tab cycles inside the dialog');

  // ---- 1. Upload sends the square and the whole picture
  env = load(Object.assign({ w: 3000, h: 4000 }, keepAtOnce));
  assert.equal(await env.A.uploadImage({}), NAME);
  assert.deepEqual(env.appends.map((a) => a[0]), ['file', 'full'], 'the square, then the large copy');
  const square = env.appends[0][1], full = env.appends[1][1];
  assert.equal(square.w, 256); assert.equal(square.h, 256);
  assert.equal(full.w, 1536, 'portrait 3000x4000 is not cropped: 1536x2048');
  assert.equal(full.h, 2048);
  assert.equal(full.type, 'image/webp');
  assert.equal(env.appends[1][2], 'full.webp');
  const fullDraw = env.canvases[2].draws[0];
  assert.deepEqual(fullDraw.slice(1), [0, 0, 1536, 2048], 'the whole picture is drawn, no crop window');
  assert.deepEqual(env.canvases[1].draws[0].slice(1, 5), [0, 500, 3000, 3000], 'kept at once: the middle square, as before');

  env = load(Object.assign({ w: 800, h: 600 }, keepAtOnce));
  await env.A.uploadImage({});
  assert.equal(env.appends[1][1].w, 800, 'a picture under 2048px keeps its own size');
  assert.equal(env.appends[1][1].h, 600);

  env = load(Object.assign({ noWebp: true }, keepAtOnce));
  await env.A.uploadImage({});
  assert.equal(env.appends[1][1].type, 'image/jpeg', 'no WEBP writer: JPEG, never a multi-MB PNG');
  assert.equal(env.appends[1][2], 'full.jpg');
  assert.equal(env.canvases[2].fills, 1, 'JPEG gets a white ground so transparency does not turn black');

  // ---- 2. zoom(): the large copy, else the small square with a note
  env = load();
  env.A.zoom(NAME, 'Super Gòn');
  assert.equal(env.probes.length, 1);
  assert.equal(env.probes[0].src, '/avatars/full/' + NAME, 'probes the large copy first');
  env.probes[0].onload();
  assert.deepEqual(env.opens[0], ['/avatars/full/' + NAME, 'Super Gòn', null, 0]);
  env.A.zoom(NAME, 'Super Gòn');
  env.probes[1].onerror();
  assert.equal(env.opens[1][0], '/avatars/' + NAME, 'an old avatar opens its small square');
  assert.deepEqual(env.opens[1][4], { note: 'ws.avatar_zoom_small' });
  env.A.zoom('../settings.json', 'x');
  env.A.zoom('', 'x');
  assert.equal(env.probes.length, 2, 'CANARY: a strange name opens nothing');
  const btn = env.A.zoomButtonHtml('<span>face</span>');
  assert(/^<button type="button" class="aa-zoom" data-aa-zoom title="ws\.avatar_zoom" aria-label="ws\.avatar_zoom">/.test(btn), btn);

  // ---- 3. Wiring
  assert.deepEqual(env.lazyCalls, ['avatarupload', 'avatarupload'], 'zoom goes through the lazy group');
  // The upload code is a lazy group, off the start-up code that every page loads.
  const html = read('dashboard/index.html');
  assert(/"avatarupload": \[\s*"\/static\/avatar-upload\.js\?v=\d+"\s*\]/.test(html), 'the lazy group avatarupload');
  assert(!/<script[^>]+avatar-upload\.js/.test(html), 'avatar-upload.js is not a start-up <script>');
  assert(/JavisNapCham\.cho\("avatarupload"\)/.test(SRC), 'uploadImage loads the group first');
  assert(!/function chooseFrame|function fullCopy/.test(SRC), 'the frame and copy code stay out of agent-avatar.js');
  assert(/return value\.image \? zoomButtonHtml\(face\) : face;/.test(SRC), 'only an uploaded picture is a zoom button');
  assert(/o\.innerHTML = previewHtml\(\)/.test(SRC), 'the preview redraw keeps the zoom button');
  assert(/closest\("\[data-aa-zoom\]"\) && value\.image\) zoom\(value\.image, title\(\)\)/.test(SRC));
  const studio = read('dashboard/studio.js');
  assert(/\{title: \(\) => box\.querySelector\("#agName"\)\.value\}/.test(studio), 'the agent panel passes its name');
  const teams = read('dashboard/teams.js');
  assert(/TEN_ANH\.test\(team\.avatar_image\)\) face = A\.zoomButtonHtml\(face\)/.test(teams), 'team: only an uploaded picture');
  assert(/hasAttribute\("data-aa-zoom"\)[\s\S]{0,200}JavisAvatar\.zoom\(S\.team\.avatar_image, S\.team\.name\)/.test(teams));
  assert(/onPick\(await uploadImage\(f, \(\) => \{ if \(msg\) msg\.textContent = t\("ws\.avatar_uploading"\); \}\)\)/.test(SRC));
  assert(/if \(isCancel\(e\)\) \{ if \(msg\) msg\.textContent = ""; return; \}/.test(SRC), 'agent: cancel says nothing');
  assert(/JavisAvatar\.isCancel\(err\)\) \{ say\(""\); return; \}/.test(teams), 'team: cancel says nothing');
  assert(/var el = function \(sel\) \{ var box = document\.querySelector\("\.tm-ava-set"\)/.test(teams), 'team: the status line is looked up again after a redraw');
  const pet = read('dashboard/pet.js');
  assert(/A\.isCancel && A\.isCancel\(err\)\) \{ bao\("", false\); return; \}/.test(pet), 'mascot: cancel says nothing');
  assert(/A\.uploadImage\(f, function \(\) \{ bao\(t\("ws\.avatar_uploading"/.test(pet));
  assert(/\.aa-crop-stage \{[^}]*touch-action:none/.test(read('dashboard/console.css')), 'the stage owns its touches');
  assert(/\.aa-crop \.ws-btn \{ min-height:44px; min-width:44px;[^}]*font-size:16px/.test(read('dashboard/console.css')));
  const cr = read('dashboard/chat-render.js');
  assert(/function moLightbox\(url, ten, ds, viTri, opts\)/.test(cr));
  assert(/if \(note\) note\.textContent = String\(opts\.note\);/.test(cr), 'the note is plain text, never HTML');
  assert(/closest\("\.jv-lb-bar, \.jv-lb-note"\)/.test(cr), 'tapping the note does not close the viewer');
  const css = read('dashboard/console.css'), style = read('dashboard/style.css');
  assert(/\.aa-zoom \{[^}]*cursor:zoom-in/.test(css));
  assert(/\.aa-zoom:focus-visible \{ outline:2px solid var\(--accent\)/.test(css));
  assert(/\.jv-lb-note \{[^}]*font-size: 15px/.test(style), 'note readable on a phone');
  for (const lang of ['vi', 'en']) {
    const d = JSON.parse(read('dashboard/i18n/' + lang + '.json'));
    for (const k of ['ws.avatar_zoom', 'ws.avatar_zoom_small', 'ws.crop_title', 'ws.crop_hint', 'ws.crop_ok', 'ws.crop_zoom',
                     'ws.crop_zoom_in', 'ws.crop_zoom_out', 'common.cancel']) assert(d[k], lang + ' ' + k);
  }
  for (const f of ['dashboard/agent-avatar.js', 'dashboard/avatar-upload.js', 'tests/js/test_avatar_zoom.js']) {
    const s = read(f);
    assert(![0x2014, 0x2013].some((c) => s.includes(String.fromCharCode(c))), 'no em or en dash in ' + f);
  }
  console.log('test_avatar_zoom.js: all green');
})().catch((e) => { console.error(e); process.exit(1); });
