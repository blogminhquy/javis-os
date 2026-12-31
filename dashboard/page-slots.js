/* page-slots.js - places on a core page where an installed pack draws its own part (2026-12-22, server/page_slots.py).

   The owner's page asks GET /ui/page-slots once (the page of any other account GET /me/page-slots, which names only what
   a pack draws for them too), loads each pack script it names (only /ext/<plugin>/...js), and a script registers its drawing function: window.JavisPageSlots.register(slot, fn). A core page that has a slot calls
   JavisPageSlots.fill(slot, el, data): the element stays empty until a pack has drawn into it, so with no pack the page
   is exactly as before. A pack that throws leaves its element empty and the page goes on.

   Slots: "chatbot.channel_account" (inbox-channels.js: one nick or Page, data {channel_account, name, channel}),
   "team.settings" (teams.js: the settings of one team, data {team_id, name, everywhere, may, owner}). No em dash here. */
(function (root) {
  "use strict";

  var SRC = /^\/ext\/[A-Za-z0-9._-]{1,64}\/[A-Za-z0-9._\/-]{1,200}\.js$/;
  function safeSrc(src) { return typeof src === "string" && SRC.test(src) && src.indexOf("..") < 0 && src.indexOf("//") < 0; }

  var api = { safeSrc: safeSrc };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (!root || typeof document === "undefined") return;

  var fns = {};          // slot -> [fn]
  var loading = null;    // promise of the list, asked once
  var loaded = {};       // src -> true

  function member() { try { return !!(root.JavisAccount && root.JavisAccount.member()); } catch (e) { return false; } }
  function load() {
    if (loading) return loading;
    loading = fetch(member() ? "/me/page-slots" : "/ui/page-slots", { credentials: "same-origin" })
      .then(function (r) { return r.ok ? r.json() : {}; })
      .then(function (d) {
        var list = (d && d.slots) || [];
        return Promise.all(list.filter(function (x) { return x && safeSrc(x.src) && !loaded[x.src]; }).map(function (x) {
          loaded[x.src] = true;
          return new Promise(function (done) {
            var s = document.createElement("script");
            s.src = x.src;
            s.async = true;
            s.onload = s.onerror = function () { done(); };
            document.head.appendChild(s);
          });
        })).then(function () { return list; });
      })
      .catch(function () { return []; });
    return loading;
  }
  function draw(slot, el, data) {
    (fns[slot] || []).forEach(function (fn) {
      var part = document.createElement("div");
      part.className = "page-slot-part";
      el.appendChild(part);
      try { fn(part, data); } catch (e) { try { console.warn("[page slot " + slot + "]", e); } catch (e2) {} }
    });
  }

  root.JavisPageSlots = {
    register: function (slot, fn) {
      if (typeof fn !== "function") return;
      (fns[slot] = fns[slot] || []).push(fn);
    },
    // Fill `el` with every pack part of `slot`, once the scripts are loaded. `el` left the page meanwhile: nothing.
    fill: function (slot, el, data) {
      if (!el) return;
      load().then(function () {
        if (!el.isConnected) return;
        el.innerHTML = "";
        draw(slot, el, data || {});
      });
    },
  };
})(typeof window !== "undefined" ? window : null);
