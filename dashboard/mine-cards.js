/* mine-cards.js - the task cards under a reminder of "Mine" in the chat (2026-12-05).

   chat-render.js draws the card ([name](#mt=...)): a tick box, the name, an open button. This file is what the box
   does, and loads lazily (nap-cham.js group "theviec") the first time a card shows, so the start-up bundle stays small.

   - toggle(btn): POST /my-tasks/check (or /uncheck when ticked already), the same calls as the Tasks page.
   - hydrate(): a card is drawn from the reminder's text, which knows nothing of ticks made since (here, or on the
     Tasks page), so it would always start unticked: ask the store once per brain and show the real state.
   - done(t, day): a repeating habit or task keeps one tick per day in done_dates; a one-off task is done for good. */
(function () {
  "use strict";
  function tw(k) { return typeof window !== "undefined" && window.t ? window.t(k) : k; }
  function done(t, day) {
    if (!t) return false;
    if (t.repeat) return !!(t.done_dates && day && t.done_dates[day]);
    return t.status === "done";
  }
  function brainOf(card) {
    var b = card.getAttribute("data-brain") || "brain";
    try { b = decodeURIComponent(b); } catch (err) {}
    return b;
  }
  function show(card, on) {
    card.classList.toggle("on", on);
    var btn = card.querySelector(".jv-mt-ck");
    if (!btn) return;
    btn.setAttribute("aria-checked", on ? "true" : "false");
    var lb = tw(on ? "crender.mine_uncheck" : "crender.mine_check");
    btn.title = lb; btn.setAttribute("aria-label", lb);
  }
  // Pressed twice quickly is harmless: the second press waits for the first.
  function toggle(btn) {
    var card = btn.closest(".jv-mt");
    if (!card || btn.getAttribute("aria-busy") === "true") return;
    var on = btn.getAttribute("aria-checked") === "true";
    btn.setAttribute("aria-busy", "true");
    card.setAttribute("data-st", "1");
    var fail = function () { btn.removeAttribute("aria-busy"); btn.title = tw("crender.mine_done_fail"); };
    fetch(on ? "/my-tasks/uncheck" : "/my-tasks/check", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ brain: brainOf(card), id: card.getAttribute("data-id"), date: card.getAttribute("data-date") }) })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { return r.ok && j && j.ok; }); })
      .then(function (ok) {
        if (!ok) return fail();
        btn.removeAttribute("aria-busy");
        show(card, !on);
      }, fail);
  }
  function hydrate() {
    var cards = document.querySelectorAll(".jv-mt:not([data-st])");
    var by = {};
    Array.prototype.forEach.call(cards, function (c) {
      c.setAttribute("data-st", "1");
      var b = brainOf(c);
      (by[b] = by[b] || []).push(c);
    });
    Object.keys(by).forEach(function (b) {
      fetch("/my-tasks?brain=" + encodeURIComponent(b)).then(function (r) { return r.json(); }).then(function (j) {
        var m = {};
        ((j && j.tasks) || []).forEach(function (t) { if (t && t.id) m[t.id] = t; });
        by[b].forEach(function (c) {
          var t = m[c.getAttribute("data-id")];
          if (t) show(c, done(t, c.getAttribute("data-date")));
        });
      }).catch(function () { by[b].forEach(function (c) { c.removeAttribute("data-st"); }); });
    });
  }
  var api = { toggle: toggle, hydrate: hydrate, done: done };
  if (typeof window !== "undefined") window.JavisMineCards = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})();
