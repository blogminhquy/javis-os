/* text-size-box.js - the text size box at the top of Settings, General tab (2026-12-13). Lazy group "textsize".
 *
 * Four levels: Small, Medium, Large, Extra large. The size itself is applied by the inline script in index.html
 * (window.JavisTextSize), before the first paint; this box only shows the choice and changes it. A desktop browser
 * ignores the viewport tag that does the scaling and already has its own zoom, so it gets that hint instead of four
 * buttons that would do nothing.
 *
 *   window.JavisTextSizeBox.render(box)   draws into `box`; pure parts are exported for node tests.
 */
(function () {
  "use strict";

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  // The box's HTML. `TS` is window.JavisTextSize, `t` the dictionary, `mac` whether the hint names Cmd.
  function html(TS, t, mac) {
    var cur = TS.get();
    // Each key is written out in full (no string building) so test_i18n can check it is in the dictionary.
    var names = { s: t("settings.textsize.s"), m: t("settings.textsize.m"), l: t("settings.textsize.l"), xl: t("settings.textsize.xl") };
    var head = '<div class="ts-head"><b>' + esc(t("settings.textsize.title")) + '</b><small>' + esc(t("settings.textsize.sub")) + '</small></div>';
    if (!TS.touch()) {
      return head + '<p class="ts-hint">' + esc(t(mac ? "settings.textsize.desktop_mac" : "settings.textsize.desktop")) + '</p>';
    }
    // Two levels can land on the same real size on a small phone (the cap in index.html): say so instead of leaving
    // a button that seems dead.
    var capped = TS.scale("xl") === TS.scale("l");
    return head +
      '<div class="seg ts-seg" role="group" aria-label="' + esc(t("settings.textsize.title")) + '">' +
      TS.levels.map(function (v) {
        return '<button type="button" class="seg-btn' + (cur === v ? " sel" : "") + '" data-text-size="' + v + '" aria-pressed="' + (cur === v) + '">' +
          '<span class="ts-a ts-a-' + v + '" aria-hidden="true">A</span><span class="seg-lb">' + esc(names[v]) + '</span></button>';
      }).join("") + '</div>' +
      (capped ? '<p class="ts-hint">' + esc(t("settings.textsize.capped")) + '</p>' : "");
  }

  if (typeof module !== "undefined" && module.exports) module.exports = { html: html };
  if (typeof document === "undefined") return;

  function render(box) {
    var TS = window.JavisTextSize;
    if (!box || !TS) return;
    box.innerHTML = html(TS, window.t, /Mac/.test(navigator.platform || ""));
    box.querySelectorAll("[data-text-size]").forEach(function (b) {
      b.onclick = function () { TS.set(b.getAttribute("data-text-size")); };   // the event below redraws the box
    });
  }
  // Registered once for the whole visit; the box is skipped when it is not on the page.
  window.addEventListener("javis-text-size-change", function () { render(document.getElementById("vpTextSizeBox")); });
  // The dictionary arrived late or the language changed: draw the labels again.
  window.addEventListener("javis:i18n", function () { render(document.getElementById("vpTextSizeBox")); });

  window.JavisTextSizeBox = { render: render };
})();
