/* account-view.js - viewing Javis as another account (2026-12-31, server/account_view.py): the way in, the bar and the
   way out. Lazy group "accountview": account-mode.js loads it on the page of a view, and when somebody opens one.

   - start(userId, {label, short, back, test}): POST /view/start, then "/" loads again as that account's page. `label` is
     a few words the bar shows on a computer, `short` the name people call them by, for the chat box and the sheet.
     `back` is the address of this Javis to return to ("/" without one), `test` the one that opens a test account, for
     the sheet's second button.
   - bar(view): the bar over every page of the view, sheets and pop-ups included, with the one way out.
   - held(body, now): what a refused press shows. A person's own things stay as they are; the sheet says so and offers the
     test account. Only after a press: a request the page sent on its own says nothing.
   - leave(where): POST /view/stop, then back to where the view was opened from.

   All but the label stay in this tab (sessionStorage), so another tab of the browser goes to its own page.
   place, held words and the choice of a sheet are pure and tested in node (tests/js/test_account_view.js). */
(function (root) {
  "use strict";
  var BACK_KEY = "javis.view.back", PRESS_MS = 4000;

  // Only an address of this Javis: a path with its query and fragment, never another site.
  function place(to) {
    var s = String(to == null ? "" : to);
    return /^\/(?![\/\\])[^\s\\]{0,500}$/.test(s) ? s : "";
  }
  // The words of the sheet: i18n key and what goes into it.
  function words(view, body, short) {
    var why = String((body && body.why) || "");
    if (!view.test) return { key: "view.held_person", vars: { name: short || view.name } };
    return { key: why === "customer" ? "view.held_customer" : why === "key" ? "view.held_key" : "view.held_shared", vars: {} };
  }

  var api = { place: place, words: words };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (!root || typeof document === "undefined") return;

  var t = function (k, v) { return root.t(k, v); };
  var ic = function (n) { return root.ic ? root.ic(n) : ""; };
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function toast(msg) { if (root.JavisToast) root.JavisToast(msg, true); }
  function stored() {
    try { return JSON.parse(sessionStorage.getItem(BACK_KEY) || "{}") || {}; } catch (e) { return {}; }
  }
  function callName(view) { return String(stored().short || "") || view.name; }
  async function post(url, body) {
    try {
      var r = await root.fetch(url, { method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
      return { ok: r.ok, data: await r.json().catch(function () { return {}; }) };
    } catch (e) { return { ok: false, data: {} }; }
  }
  // A full load, also when only the fragment differs: the page must be drawn anew for whoever it now belongs to.
  function go(to) {
    try { root.history.replaceState(null, "", to); } catch (e) {}
    root.location.reload();
  }

  async function start(userId, o) {
    o = o || {};
    var r = await post("/view/start", { user_id: String(userId || ""), label: String(o.label || "") });
    if (!r.ok || !r.data.ok) { toast(r.data.error || t("view.start_fail")); return r.data; }
    try { sessionStorage.setItem(BACK_KEY, JSON.stringify({ back: place(o.back), test: place(o.test), short: String(o.short || "").slice(0, 40) })); } catch (e) {}
    go("/");
    return r.data;
  }
  var leaving = false;
  async function leave(where) {
    if (leaving) return;
    leaving = true;
    var kept = stored(), r = await post("/view/stop");
    if (!r.ok) { leaving = false; toast(r.data.error || t("view.leave_fail")); return; }
    try { sessionStorage.removeItem(BACK_KEY); } catch (e) {}
    go(place(where) || place(kept.back) || "/");
  }

  var shown = null, bar_ = null;
  function drawBar() {
    var name = '<b>' + esc(shown.name) + "</b>";
    bar_.innerHTML = ic("eye") + '<span class="view-who">' + esc(t("view.bar", { name: "\u0001" })).replace("\u0001", name) + "</span>" +
      (shown.label ? '<span class="view-chip">' + ic("users") + "<span>" + esc(shown.label) + "</span></span>" : "") +
      '<button type="button" class="view-out" aria-label="' + esc(t("view.leave")) + '">' + ic("log-out") +
      '<span class="view-out-l">' + esc(t("view.leave")) + '</span><span class="view-out-s">' + esc(t("view.leave_short")) + "</span></button>";
    bar_.querySelector(".view-out").onclick = function () { this.disabled = true; leave().then(function () { drawBar(); }); };
    hint();
  }
  function bar(view) {
    shown = view;
    if (!bar_) {
      bar_ = document.createElement("div");
      bar_.className = "view-bar";
      bar_.setAttribute("role", "region");
      document.body.insertBefore(bar_, document.body.firstChild);
      root.addEventListener("javis:i18n", drawBar);
      ["pointerdown", "keydown"].forEach(function (e) { document.addEventListener(e, function () { pressed = Date.now(); }, true); });
      watchBox();
    }
    drawBar();
  }

  // The chat box says whose chat is being tried, wherever the page writes its usual words into it.
  var box = null;
  function hint() {
    if (!box) return;
    var now = box.getAttribute("placeholder"), mine = t("view.chat_ph", { name: callName(shown) });
    var usual = [t("bar.input_ph"), t("mchat.input_ph_short")];
    if (now !== mine && (usual.indexOf(now) >= 0 || box.getAttribute("data-view-ph") === now || now === box.defaultHint)) {
      box.setAttribute("placeholder", mine);
      box.setAttribute("data-view-ph", mine);
    }
  }
  function watchBox() {
    box = document.getElementById("chatInput");
    if (!box) return;
    box.defaultHint = box.getAttribute("placeholder");
    new MutationObserver(hint).observe(box, { attributes: true, attributeFilter: ["placeholder"] });
  }

  var pressed = 0, sheet = null;
  function close() {
    if (!sheet) return;
    sheet.remove();
    sheet = null;
    document.documentElement.classList.remove("view-held");
    document.removeEventListener("keydown", onKey, true);
  }
  function onKey(e) { if (e.key === "Escape") { e.stopPropagation(); close(); } }
  function held(body, now) {
    var view = shown || (root.JavisAccount && root.JavisAccount.view());
    if (!view || sheet || !now && Date.now() - pressed > PRESS_MS) return;
    var w = words(view, body, callName(view)), test = !view.test && place(stored().test);
    sheet = document.createElement("div");
    sheet.className = "view-sheet";
    sheet.innerHTML = '<div class="view-card" role="dialog" aria-modal="true" aria-labelledby="viewHeldT">' +
      '<div class="view-t" id="viewHeldT"><span class="view-ic">' + ic("hand") + "</span>" + esc(t("view.held_title")) + "</div>" +
      "<p>" + esc(t(w.key, w.vars)) + "</p>" +
      '<button type="button" class="view-ok">' + esc(t("view.held_ok")) + "</button>" +
      (test ? '<button type="button" class="view-try">' + ic("flask-conical") + "<span>" + esc(t("view.held_try")) + "</span></button>" : "") + "</div>";
    sheet.addEventListener("click", function (e) { if (e.target === sheet) close(); });
    sheet.querySelector(".view-ok").onclick = close;
    if (test) sheet.querySelector(".view-try").onclick = function () { this.disabled = true; leave(test).then(close); };
    document.documentElement.classList.add("view-held");
    document.body.appendChild(sheet);
    document.addEventListener("keydown", onKey, true);
    sheet.querySelector(".view-ok").focus({ preventScroll: true });
  }

  api.start = start; api.leave = leave; api.bar = bar; api.held = held;
  root.JavisAccountView = api;
})(typeof window !== "undefined" ? window : null);
