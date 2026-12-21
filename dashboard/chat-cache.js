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
   left in localStorage is the same leak as one left here. */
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
      return (rows || []).filter(function (x) { return x && x.id && x.sess && now - (x.at || 0) <= MAX_AGE; })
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
          toDrop(r.result, Date.now(), MAX, MAX_AGE).forEach(function (id) { try { st.delete(id); } catch (e) {} });
        };
      });
    }, 2000);
  }

  function put(id, sess, at) {
    if (!id || !sess || sess.error || left()) return Promise.resolve(null);
    return tx("readwrite", function (st) { st.put({ id: String(id), sess: sess, at: at || Date.now() }); })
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
  var LOCAL_KEYS = ["javis.session.v1", "javis.unacked.v1", "javis.goals.v1", "javis_workspace_view",
    "javis_ws_last_chat", "javis.teams.atSeen"];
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

  // Read from storage each time, so it also holds for a tab that was asleep when the event went out.
  function left() { return gone || mark() !== loadedMark; }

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

  // The one sign-out step, for every sign-out button, once the server ended the session. The caller then reloads.
  function leave() {
    gone = true;
    wipeLocal();   // before the mark: with storage full, this is what makes room for it, and other tabs must hear
    try { localStorage.setItem(MARK_KEY, Date.now() + "." + Math.random().toString(36).slice(2)); } catch (e) {}
    return wipe();
  }

  // Another tab signed out: stop writing and reload. The keys are wiped again only for a sign-out that just happened
  // (a message this tab stored in the instant before it heard). A late event (a tab the phone had frozen) must not
  // remove what a newer sign-in has kept since, and that tab wrote nothing meanwhile: left() was already true.
  function onStorage(e) {
    if (gone || !e || e.key !== MARK_KEY || !e.newValue || e.newValue === loadedMark) return;
    gone = true;
    var age = Date.now() - parseInt(e.newValue, 10);
    var reloaded = false;
    function reload() {
      if (reloaded) return;
      reloaded = true;
      try { window.location.reload(); } catch (err) {}
    }
    (age >= 0 && age < FRESH_MS ? wipe() : Promise.resolve()).then(reload, reload);
    setTimeout(reload, RELOAD_WAIT_MS);   // IndexedDB that never answers must not keep the old chat on screen
  }
  try { if (typeof window !== "undefined") window.addEventListener("storage", onStorage); } catch (e) {}

  var api = { all: all, put: put, del: del, clear: clear, toDrop: toDrop, MAX: MAX, MAX_AGE: MAX_AGE,
    left: left, leave: leave };
  if (typeof window !== "undefined") window.JavisChatCache = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})();
