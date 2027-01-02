/* chat-cache.js - the last part of recently opened chats, kept in this browser (2026-11-08).

   Owner, 2026-11-08: "load lịch sử chuyển từ hội thoại này sang hội thoại khác bị delay mấy giây". app.js already keeps
   the tail of a few chats in memory so going back to one draws at once, but that memory is empty after every reload and
   on every phone that has just woken the tab, so the first switch to each chat waited for the server again (one trip
   through Cloudflare, more while the server was busy).

   This file is the durable copy: IndexedDB, one record per chat ({id, sess, at}), at most MAX chats (the ones opened
   least recently go first), none older than MAX_AGE. app.js reads them all into its memory map at start and writes
   every fresh copy it gets. It is only ever a first paint: app.js always asks the server again and redraws when the
   answer differs.

   It holds chat text on this device, so signing out clears it, and every failure (private mode, storage blocked,
   quota) degrades to the old behaviour: nothing kept, nothing thrown.

   2026-12-21: this file also owns what signing out removes from this browser (see "Leaving" below), because a copy
   left in localStorage is the same leak as one left here.

   2026-12-31: and whose copies these are ("Whose copies" below). A browser can go from one account to another with no
   sign-out in between (an invite link opened in the owner's browser, a session that ended), so the page asks here,
   before anything is drawn from what this browser kept. */
(function () {
  "use strict";

  var DB = "javis-chat-cache";
  var STORE = "chats";
  var MAX = 50;
  var MAX_AGE = 7 * 24 * 3600 * 1000;

  var dbp = null;

  function open() {
    if (dbp) return dbp;
    dbp = new Promise(function (ok) {
      try {
        if (typeof indexedDB === "undefined" || !indexedDB) { ok(null); return; }
        var r = indexedDB.open(DB, 1);
        r.onupgradeneeded = function () {
          var d = r.result;
          if (!d.objectStoreNames.contains(STORE)) d.createObjectStore(STORE, { keyPath: "id" });
        };
        r.onsuccess = function () { ok(r.result); };
        r.onerror = function () { ok(null); };
        r.onblocked = function () { ok(null); };
      } catch (e) { ok(null); }
    });
    return dbp;
  }

  // One transaction; resolves with fn's result (or null on any failure).
  function tx(mode, fn) {
    return open().then(function (db) {
      if (!db) return null;
      return new Promise(function (ok) {
        try {
          var t = db.transaction(STORE, mode);
          var out = { v: null };
          fn(t.objectStore(STORE), out);
          t.oncomplete = function () { ok(out.v); };
          t.onerror = function () { ok(null); };
          t.onabort = function () { ok(null); };
        } catch (e) { ok(null); }
      });
    }, function () { return null; });
  }

  // Which records to drop so that at most `max` remain, none older than `maxAge`. Pure, for the node test.
  function toDrop(records, now, max, maxAge) {
    var live = [], drop = [];
    (records || []).forEach(function (r) {
      if (!r || !r.id || !(now - (r.at || 0) <= maxAge)) drop.push(r && r.id); else live.push(r);
    });
    live.sort(function (a, b) { return (b.at || 0) - (a.at || 0); });
    live.slice(max).forEach(function (r) { drop.push(r.id); });
    return drop.filter(Boolean);
  }

  // Every kept chat, newest first: [{id, sess, at}].
  function all() {
    return tx("readonly", function (st, out) {
      var r = st.getAll();
      r.onsuccess = function () { out.v = r.result || []; };
    }).then(function (rows) {
      var now = Date.now();
      return (rows || []).filter(function (x) { return x && x.id && x.sess && mine(x) && now - (x.at || 0) <= MAX_AGE; })
        .sort(function (a, b) { return (b.at || 0) - (a.at || 0); });
    });
  }

  var pruneTimer = 0;
  function pruneSoon() {
    if (pruneTimer) return;
    pruneTimer = setTimeout(function () {
      pruneTimer = 0;
      tx("readwrite", function (st) {
        var r = st.getAll();
        r.onsuccess = function () {
          var others = (r.result || []).filter(function (x) { return !mine(x); }).map(function (x) { return x.id; });
          toDrop(r.result, Date.now(), MAX, MAX_AGE).concat(others).forEach(function (id) { try { st.delete(id); } catch (e) {} });
        };
      });
    }, 2000);
  }

  function put(id, sess, at) {
    if (!id || !sess || sess.error || left()) return Promise.resolve(null);
    return tx("readwrite", function (st) { st.put({ id: String(id), sess: sess, at: at || Date.now(), who: account }); })
      .then(function (v) { pruneSoon(); return v; });
  }

  function del(id) {
    if (!id) return Promise.resolve(null);
    return tx("readwrite", function (st) { st.delete(String(id)); });
  }

  function clear() {
    return tx("readwrite", function (st) { st.clear(); });
  }

  // ── Leaving: signing out takes every chat copy out of this browser, in every open tab (2026-12-21) ──
  // What the dashboard keeps about chats outside IndexedDB. Text: the main chat's last messages and the typed
  // messages not yet confirmed (app.js), goals (chat-goal.js). Chat ids: the partner view and each partner's last
  // chat (workspace.js), the lists of batched reads (fetch-gop.js), the read marks of each team chat (teams.js).
  // ASIDE_KEY holds copies of the ones above.
  var ASIDE_KEY = "javis.aside";
  var LOCAL_KEYS = ["javis.session.v1", "javis.unacked.v1", "javis.goals.v1", "javis_workspace_view",
    "javis_ws_last_chat", "javis.teams.atSeen", ASIDE_KEY];
  var LOCAL_PREFIXES = ["javis.batch."];
  // Removing them once is not enough: a page still holds the chat in memory and writes it back at its next message
  // (the tab that signed out, until its document is replaced, and every other tab, whose socket stays open). So a
  // sign-out also writes MARK_KEY ("<time>.<random>", never removed, no chat data). A page remembers the value it
  // loaded with; a different value means this browser signed out since, and every writer of the keys above does
  // nothing (left()). Other tabs hear the change as a `storage` event and reload, onto the sign-in screen.
  var MARK_KEY = "javis.signout";
  var FRESH_MS = 10000, RELOAD_WAIT_MS = 1500;

  function mark() {
    try { return typeof localStorage !== "undefined" ? localStorage.getItem(MARK_KEY) : null; } catch (e) { return null; }
  }
  var loadedMark = mark();
  var gone = false;

  // True: this page keeps nothing. Read from storage each time, so it also holds for a tab that was asleep when the
  // event went out. A page served to nobody (the sign-in screen) keeps nothing either.
  function left() { return gone || held || mark() !== loadedMark; }

  function wipeLocal() {
    try {
      var names = [];
      for (var i = 0; i < localStorage.length; i++) names.push(String(localStorage.key(i)));
      names.forEach(function (k) {
        if (LOCAL_KEYS.indexOf(k) >= 0 || LOCAL_PREFIXES.some(function (p) { return k.indexOf(p) === 0; })) {
          localStorage.removeItem(k);
        }
      });
    } catch (e) {}
  }
  // The keys go at once and again after the IndexedDB copies, so nothing a writer slipped in between stays.
  function wipe() {
    wipeLocal();
    return clear().then(wipeLocal, wipeLocal);
  }

  // `quiet`: the other tabs stop and reload, and remove nothing (onStorage), see "Viewing as somebody" below.
  function newMark(quiet) {
    try { localStorage.setItem(MARK_KEY, (quiet ? 0 : Date.now()) + "." + Math.random().toString(36).slice(2)); } catch (e) {}
  }

  // The one sign-out step, for every sign-out button, once the server ended the session. The caller then reloads.
  function leave() {
    gone = true;
    wipeLocal();   // before the mark: with storage full, this is what makes room for it, and other tabs must hear
    newMark();
    return wipe();
  }

  // ── Whose copies these are: an account sees only what it kept itself (2026-12-31) ──
  // Somebody can sign in over another account with no sign-out in between (an invite link opened in the owner's
  // browser): the page then drew the last chat of the account before. The server now names the account of a page in the
  // page itself (`account` of javis-fresh, main._copies_of), and OF_KEY says whose copies are here.
  // - Same account: everything stays, a reload comes back to the open chat.
  // - Another account: every key of ours goes except KEEP, before any module reads one, and a new mark makes the open
  //   tabs of the account before stop writing and reload.
  // - Nobody signed in: nothing is drawn, kept or removed; signing back in to the same account finds its chat.
  // - Copies from before this rule name nobody: the owner's page takes them, any other removes them.
  // Text carries its account too (`who`, mine()), for a copy another tab stores in the very instant of the change.
  // - Viewing as somebody (2026-12-31, account_view.py): the page of a view has an account of its own, so it starts
  //   empty like any other, and `view.from` names the one that is looking. Their own keys wait in ASIDE_KEY meanwhile
  //   and are back on their next own page: a look at somebody's screen costs them neither the open chat nor a message
  //   on its way. Another account's page, and a sign-out, remove them. This browser stays theirs, so its notifications
  //   are left alone, and the other tabs only reload: what they would remove is what waits, or what just came back.
  var OWNER = "owner", OF_KEY = "javis.copies.of";
  // Settings of the device, which say nothing about who used it. A key not listed goes with its account, so a new one
  // is safe until somebody decides here that it may stay.
  var KEEP = [MARK_KEY, OF_KEY,
    "javis.theme", "javis.theme.schedule", "javis.textSize", "javis.ui_lang", "javis.sound", "javis.mic", "javis.speaker",
    "javis.voice", "javis.rate", "javis.endpoint", "javis.nenVong", "javis.dictate.ear", "javis.debug.dictate",
    "javis.rememberLogin", "javis.push.off", "javis.browser.mode", "javis.pet", "javis.stayIp", "jv_local_open_off",
    "javis.usageCollapsed", "javis.brainOverlaysHidden", "javis.teams.sideClosed", "javis_ib_info",
    "javis_rail_collapsed", "javis_chatcol_thu", "javis_chatside_thu", "javis_editchat_thu", "javis_vault_thu",
    "javis_cp_side_w", "javis_ht_list_w", "javis_hud_left_w", "javis_hud_right_w", "javis_tm_list_w", "javis_tm_side_w",
    "javis_ws_left_w", "javis_ws_right_w",
    "javis.account.reloaded", "javis.i18n_reload_at",      // reload brakes
    "javis.view.back",                                     // where a view was opened from (account-view.js)
    // Kept because no other copy exists, and shown to their own account only: the owner's folders outside the brains
    // (app.js loadCustomBrains) and, in the prefixes, unsaved text of a file (editor-autosave.js).
    "javis.brains"];
  var KEEP_PREFIXES = ["javis-fresh-", "javis.checked.", "javis.install.", "javis.draft.",
    "javis.tick."];      // a tick on a checklist: the key is a hash, the value 0 or 1

  var from = "";      // on the page of a view: the account that is looking
  // The account this page was made for, "" for nobody and for a page without the block (the set-password page).
  function pageAccount() {
    try {
      var fresh = JSON.parse(document.getElementById("javis-fresh").textContent), a = fresh.account;
      from = fresh.view && typeof fresh.view.from === "string" ? fresh.view.from : "";
      return typeof a === "string" ? a : "";
    } catch (e) { return ""; }
  }
  // sw.js handed out its own copy of "/" (the server did not answer): the account in it may not be the one signed in.
  function keptPage() {
    try { return document.documentElement.hasAttribute("data-kept-page"); } catch (e) { return false; }
  }
  var account = pageAccount();
  var held = false;

  function area(name) { try { return window[name] || null; } catch (e) { return null; } }
  function read(store, key) { try { return store ? store.getItem(key) : null; } catch (e) { return null; } }
  function write(store, key, v) { try { if (store) store.setItem(key, v); } catch (e) {} }
  function stays(k) {
    return !/^(javis|jv_)/.test(k) || KEEP.indexOf(k) >= 0 || KEEP_PREFIXES.some(function (p) { return k.indexOf(p) === 0; });
  }
  function sweep(store) {
    if (!store) return;
    try {
      var names = [];
      for (var i = 0; i < store.length; i++) names.push(String(store.key(i)));
      names.forEach(function (k) { if (!stays(k)) store.removeItem(k); });
    } catch (e) {}
  }

  // The keys that go with their account, for ASIDE_KEY: {of: the account, keys: {...}}, null when there are none.
  function packed(store, of) {
    try {
      var keys = {}, n = 0;
      for (var i = 0; i < store.length; i++) {
        var k = String(store.key(i));
        if (!stays(k) && k !== ASIDE_KEY) { keys[k] = store.getItem(k); n++; }
      }
      return n ? JSON.stringify({ of: of, keys: keys }) : null;
    } catch (e) { return null; }
  }
  // What was put aside for `of`, as it is stored, null for nothing or for another account's.
  function asideOf(store, of) {
    var raw = read(store, ASIDE_KEY);
    try { return raw && JSON.parse(raw).of === of ? raw : null; } catch (e) { return null; }
  }
  function unpack(store, raw) {
    try {
      var keys = JSON.parse(raw).keys || {};
      Object.keys(keys).forEach(function (k) { if (typeof keys[k] === "string" && !stays(k)) write(store, k, keys[k]); });
    } catch (e) {}
  }

  // Notifications of the account before: the subscription of this browser, also when its session outlived the cookie, and
  // what already stands in the tray. The owner's page subscribes again by itself when it comes back (push.js).
  function dropNotices() {
    var none = function () {};
    try {
      return navigator.serviceWorker.getRegistration("/").then(function (reg) {
        if (!reg) return null;
        return Promise.all([
          reg.pushManager ? reg.pushManager.getSubscription().then(function (s) { return s && s.unsubscribe(); }).catch(none) : null,
          reg.getNotifications ? reg.getNotifications().then(function (all) { all.forEach(function (n) { n.close(); }); }).catch(none) : null]);
      }).catch(none);
    } catch (e) { return Promise.resolve(null); }
  }
  // This browser now belongs to `who`: what the account before left goes, and its other tabs hear.
  function takeOver(who) {
    var local = area("localStorage"), was = read(local, OF_KEY) || "";
    var aside = from ? (was === from ? packed(local, from) : asideOf(local, from)) : null;
    var back = from ? null : asideOf(local, who);
    sweep(local);
    try { local.removeItem(OF_KEY); } catch (e) {}
    // Storage may be full of what stays. The mark goes first: the other tabs must hear. If the name then finds no room,
    // every load comes here again, so a tab that has told them once does not tell them again (no circle of reloads).
    var told = read(area("sessionStorage"), OF_KEY) === who, looking = !!from || back !== null;
    if (!told) newMark(looking);
    write(local, OF_KEY, who);
    if (told && read(local, OF_KEY) === who) newMark(looking);
    loadedMark = mark();
    if (aside) write(local, ASIDE_KEY, aside);
    if (back) unpack(local, back);
    return Promise.all([clear(), looking ? null : dropNotices()]);
  }
  function settle(fromServer) {
    held = !account;
    if (held) return;
    var local = area("localStorage"), tab = area("sessionStorage");
    var was = read(local, OF_KEY);
    if (was !== account) {
      if (!fromServer) { held = true; return; }
      if (!was && account === OWNER) write(local, OF_KEY, OWNER);
      else takeOver(account);
    }
    // sessionStorage lives and dies with the tab, so it is told apart on its own.
    was = read(tab, OF_KEY);
    if (was !== account) {
      if (was || account !== OWNER) sweep(tab);
      write(tab, OF_KEY, account);
    }
  }
  settle(!keptPage());

  // The account that made a copy, to store with it ("" on a page that keeps nothing), and whether a copy may be used here.
  function who() { return held ? "" : account; }
  function mine(rec) {
    if (held || !rec) return false;
    return rec.who ? rec.who === account : account === OWNER;
  }
  // Somebody just signed in on this page (an invite link, the sign-in form), which is about to be left: the dashboard of
  // the account before may be open in the next tab, so the change happens now and not when "/" opens. This page
  // itself keeps nothing any more, whoever it was made for.
  function enter(who) {
    var was = read(area("localStorage"), OF_KEY);
    if (typeof who !== "string" || !who || was === who || (!was && who === OWNER)) return Promise.resolve(null);
    gone = true;
    var done = takeOver(who);
    return Promise.race([done, new Promise(function (ok) { setTimeout(ok, RELOAD_WAIT_MS); })]);
  }
  // A page made for nobody where somebody then signed in without a reload: the first set-up, which keeps chats from now.
  // Not where an account has copies already (sw.js's kept sign-in screen): this page read none of them, and would
  // store its empty start over them.
  function signedIn(who) {
    if (account || typeof who !== "string" || !who || read(area("localStorage"), OF_KEY)) return;
    account = who;
    settle(true);
  }
  // The chat socket answered as another account than this page's (its `hello`): somebody signed in over it, and this tab
  // has not heard. What it still holds must not go out in their name.
  function strange(who) {
    if (held || typeof who !== "string" || !who || who === account) return false;
    gone = true;
    reload(true);
    return true;
  }
  // Gone for good. Blank first when the browser is somebody else's now: a page with unsaved text asks before it
  // reloads, and "Cancel" must not leave it on their screen.
  function reload(others) {
    try { if (others || read(area("localStorage"), OF_KEY) !== account) document.documentElement.style.visibility = "hidden"; } catch (e) {}
    try { window.location.reload(); } catch (e) {}
  }

  // Another tab signed out: stop writing and reload. The keys are wiped again only for a sign-out that just happened
  // (a message this tab stored in the instant before it heard). A late event (a tab the phone had frozen) must not
  // remove what a newer sign-in has kept since, and that tab wrote nothing meanwhile: left() was already true.
  function onStorage(e) {
    if (gone || !e || e.key !== MARK_KEY || !e.newValue || e.newValue === loadedMark) return;
    gone = true;
    var age = Date.now() - parseInt(e.newValue, 10);
    var reloaded = false;
    function once() {
      if (reloaded) return;
      reloaded = true;
      reload();
    }
    (age >= 0 && age < FRESH_MS ? wipe() : Promise.resolve()).then(once, once);
    setTimeout(once, RELOAD_WAIT_MS);   // IndexedDB that never answers must not keep the old chat on screen
  }
  // A page that heard nothing: brought back by the Back button from the browser's memory, or frozen by the phone.
  function wake() {
    if (gone || mark() === loadedMark) return;
    gone = true;
    reload();
  }
  try {
    if (typeof window !== "undefined") {
      window.addEventListener("storage", onStorage);
      window.addEventListener("pageshow", function (e) { if (e && e.persisted) wake(); });
      document.addEventListener("visibilitychange", function () { if (!document.hidden) wake(); });
    }
  } catch (e) {}

  var api = { all: all, put: put, del: del, clear: clear, toDrop: toDrop, MAX: MAX, MAX_AGE: MAX_AGE,
    left: left, leave: leave, who: who, mine: mine, enter: enter, signedIn: signedIn, strange: strange,
    held: function () { return held; } };
  if (typeof window !== "undefined") window.JavisChatCache = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})();
