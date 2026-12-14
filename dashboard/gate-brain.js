/* gate-brain.js - the Javis Gate card of the Apps page (#1726).
 *
 * claude.ai and ChatGPT cannot say which brain they mean, so a call through Javis Gate that names no brain needs a
 * fixed place to go. Owner's call 2026-12-14: that place is the owner's default brain, the one starred in the brain
 * picker. The card used to carry its own select ("Default brain for Javis Gate", "Brain used last" by default): a
 * second, different "default brain" next to the star, and one that moved with whichever chat was touched last. It is
 * gone; the card only SAYS where the Gate writes, and the star is the one switch. The rules live in
 * server/gate_brain.py; this file draws the card from GET /gate/brains. Drawn only while the Javis Gate package is
 * installed. Pure helpers are exported for node tests. Never use the em dash here.
 */
(function () {
  "use strict";

  // ---- pure helpers ----
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  // `h` = { tr, ic, infoBtn, infoBody }: the page's helpers, passed in so node tests can draw the card.
  function cardHtml(state, h) {
    var tr = h.tr;
    var st = state || {};
    var open = st.page
      ? '<a class="gate-open" href="' + esc(st.page) + '" target="_blank" rel="noopener" aria-label="' +
        esc(tr("gate.open_page")) + '" title="' + esc(tr("gate.open_page")) + '">' + h.ic("external-link") + "</a>"
      : "";
    // Where the Gate writes: the starred brain, with the star the brain picker shows on it. No starred brain on disk
    // (its folder was removed by hand): the Gate falls back to the brain used last, and the card says that.
    var target = st.brain
      ? '<span class="gate-brain-name">' + h.ic("star", { cls: "ic-fill" }) + "<span>" + esc(st.brain.name || st.brain.folder) +
        "</span></span>"
      : '<span class="gate-brain-name off">' + esc(tr("gate.brain_none")) + "</span>";
    return '<div class="prov-card conn-card gate-card">' +
      '<div class="prov-head"><span class="conn-ico">' + h.ic("log-in") + "</span>" +
      '<div class="prov-info"><div class="prov-name">Javis Gate</div>' +
      '<div class="prov-status j-clamp2">' + esc(tr("gate.card_desc")) + "</div></div>" + open + "</div>" +
      '<div class="gate-brain-row"><span class="gate-brain-lbl">' + esc(tr("gate.writes_to")) + "</span>" + target +
      h.infoBtn() + "</div>" +
      h.infoBody(esc(tr("gate.brain_info"))) + "</div>";
  }

  var pure = { cardHtml: cardHtml };
  if (typeof module !== "undefined" && module.exports) module.exports = pure;
  if (typeof document === "undefined") return;

  function tw(k, v) { return window.t ? window.t(k, v) : k; }
  function ic(n, o) { return typeof window.ic === "function" ? window.ic(n, o) : ""; }
  function infoBtn() { return window.JavisInfo ? window.JavisInfo.btn(tw("info.more")) : ""; }
  function infoBody(html) { return window.JavisInfo ? window.JavisInfo.body(html) : '<div class="info-body">' + html + "</div>"; }
  var HELPERS = { tr: tw, ic: ic, infoBtn: infoBtn, infoBody: infoBody };

  var host = null;

  function load() {
    if (!host) return;
    var el = host;
    fetch("/gate/brains", { credentials: "same-origin" })
      .then(function (r) { return r.json(); })
      .then(function (st) { if (host === el) draw(st); })
      .catch(function () { if (host === el) el.innerHTML = ""; });
  }

  function draw(st) {
    // No Javis Gate package: nothing to show, so no card (the Store installs it).
    if (!st || !st.ok || !st.installed) { host.innerHTML = ""; return; }
    host.innerHTML = cardHtml(st, HELPERS);
  }

  function mount(el) {
    host = el || null;
    if (host) load();
  }

  window.JavisGateBrain = { mount: mount };
})();
