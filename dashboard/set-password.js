/* set-password.js - the screen where a person other than the owner sets their own password (2026-12-20, Javis
   Business v4).

   Two ways to reach it, one screen:
   - "invite": an invite link, /invite/<token> (server/invites.py). Two fields, the new password twice; POST
     /invite/redeem {token, password} sets it, uses the link up and signs in.
   - "first": an account that signed in with a temporary password somebody else chose. Until it sets its own, the
     server holds its session to POST /me/password (main._auth_guard). Right after the sign-in form the page still
     holds the temporary password it just sent (app.js loads the lazy group "setpw" then and passes it in), so two fields; opened again later (GET / serves
     dashboard/set-password.html to such a session) a third field asks for the temporary password.

   The approved screen: brand, title, one line, the fields, one big button. Sign-out is offered on the "first" screen
   only, as the way out. Pure helpers (modeOf, tokenOf, problem) are tested in node (tests/js/test_set_password.js).
   No em dash here. */
(function (root) {
  "use strict";

  var MIN = 8;
  var PREFIX = "/invite/";

  function modeOf(pathname) {
    return String(pathname || "").indexOf(PREFIX) === 0 ? "invite" : "first";
  }
  function tokenOf(pathname) {
    var p = String(pathname || "");
    if (p.indexOf(PREFIX) !== 0) return "";
    var rest = p.slice(PREFIX.length);
    return /^[A-Za-z0-9_-]{43}$/.test(rest) ? rest : "";
  }
  // The i18n key of what is wrong with the typed fields, "" when they can be sent. `current` is null when the screen
  // does not ask for it (an invite, or the temporary password is already known).
  function problem(current, pass, again) {
    if (current !== null && current !== undefined && !String(current).trim()) return "pw1.err_current";
    var p = String(pass || "").trim();
    if (!p) return "pw1.err_empty";
    if (p.length < MIN) return "pw1.err_short";
    if (p !== String(again || "").trim()) return "pw1.err_mismatch";
    if (current !== null && current !== undefined && p === String(current).trim()) return "pw1.err_same";
    return "";
  }

  var api = { modeOf: modeOf, tokenOf: tokenOf, problem: problem, MIN: MIN };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (!root || typeof document === "undefined") return;

  function t(key) { return root.t ? root.t(key) : key; }
  // Lucide "eye", inline: the standalone page loads no icon set.
  var EYE = '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
    + 'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.062 12.348a1 1 0 0 1 0-.696 '
    + '10.75 10.75 0 0 1 19.876 0 1 1 0 0 1 0 .696 10.75 10.75 0 0 1-19.876 0"/><circle cx="12" cy="12" r="3"/></svg>';
  function el(tag, attrs, kids) {
    var n = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === "text") n.textContent = attrs[k];
      else if (k === "i18n") n.setAttribute("data-i18n", attrs[k]);
      else n.setAttribute(k, attrs[k]);
    });
    (kids || []).forEach(function (c) { if (c) n.appendChild(c); });
    return n;
  }
  function field(id, labelKey, auto) {
    var input = el("input", { id: id, type: "password", autocomplete: auto, minlength: String(MIN), spellcheck: "false" });
    return { wrap: el("label", { class: "sp-field", for: id }, [el("span", { class: "sp-label", i18n: labelKey, text: t(labelKey) }), input]),
             input: input };
  }

  // Draw the screen into `host` (emptied first). opts: {mode, token, current (the temporary password, when known),
  // onDone()}. Returns the form element.
  function mount(host, opts) {
    opts = opts || {};
    var mode = opts.mode || modeOf(root.location && root.location.pathname);
    var token = opts.token || tokenOf(root.location && root.location.pathname);
    var known = typeof opts.current === "string" && opts.current ? opts.current : null;
    var askCurrent = mode === "first" && known === null;
    host.textContent = "";
    var cur = askCurrent ? field("spCurrent", "pw1.current", "current-password") : null;
    var pass = field("spPass", "pw1.new", "new-password");
    var again = field("spAgain", "pw1.again", "new-password");
    var eye = el("button", { type: "button", class: "sp-eye", "aria-pressed": "false", "data-i18n-aria": "pw1.show",
      "aria-label": t("pw1.show"), title: t("pw1.show"), "data-i18n-title": "pw1.show" });
    eye.innerHTML = EYE;
    pass.wrap.appendChild(eye);
    var err = el("div", { class: "sp-err", role: "alert", "aria-live": "polite" });
    var btn = el("button", { type: "submit", class: "sp-btn", i18n: "pw1.submit", text: t("pw1.submit") });
    var form = el("form", { class: "sp-card", novalidate: "" }, [
      el("div", { class: "sp-brand" }, [el("img", { src: "/brand-logo", alt: "" }), el("span", { text: "Javis" })]),
      el("h1", { class: "sp-title", i18n: "pw1.title", text: t("pw1.title") }),
      el("p", { class: "sp-lead", i18n: mode === "invite" ? "pw1.lead_invite" : "pw1.lead_first",
        text: t(mode === "invite" ? "pw1.lead_invite" : "pw1.lead_first") }),
      cur && cur.wrap, pass.wrap, again.wrap, err, btn,
      mode === "first" ? el("button", { type: "button", class: "sp-out", i18n: "pw1.sign_out", text: t("pw1.sign_out") }) : null,
    ]);
    host.appendChild(form);
    eye.addEventListener("mousedown", function (e) { e.preventDefault(); });
    eye.addEventListener("click", function () {
      var show = pass.input.type === "password";
      [pass.input, again.input].forEach(function (i) { i.type = show ? "text" : "password"; });
      eye.setAttribute("aria-pressed", show ? "true" : "false");
    });
    var out = form.querySelector(".sp-out");
    if (out) out.addEventListener("click", function () {
      fetch("/auth/logout", { method: "POST", credentials: "same-origin" }).catch(function () {})
        .then(function () { root.location.replace("/"); });
    });
    form.addEventListener("input", function () { err.textContent = ""; });
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      var current = cur ? cur.input.value : known;
      var bad = problem(mode === "first" ? current : null, pass.input.value, again.input.value);
      if (bad) { err.textContent = t(bad); return; }
      btn.disabled = true;
      btn.textContent = t("pw1.saving");
      var url = mode === "invite" ? "/invite/redeem" : "/me/password";
      var body = mode === "invite" ? { token: token, password: pass.input.value }
        : { current_password: current, password: pass.input.value };
      fetch(url, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body) })
        .then(function (r) {
          // 401: the browser did not keep the session cookie of the sign-in (same words as the sign-in form).
          return r.json().catch(function () { return {}; }).then(function (d) {
            return r.status === 401 && mode === "first" && d && d.auth_required ? { error: t("app.login_cookie_lost") } : d;
          });
        })
        .then(function (d) {
          if (d && d.ok) {
            known = null;
            if (opts.onDone) opts.onDone(); else root.location.replace("/");
            return;
          }
          err.textContent = (d && d.error) || t(mode === "invite" ? "pw1.err_link" : "pw1.err_net");
          btn.disabled = false;
          btn.textContent = t("pw1.submit");
        })
        .catch(function () {
          err.textContent = t("pw1.err_net");
          btn.disabled = false;
          btn.textContent = t("pw1.submit");
        });
    });
    root.setTimeout(function () { try { (cur || pass).input.focus(); } catch (e) {} }, 0);
    return form;
  }

  // The dashboard after a sign-in with a temporary password (app.js): the screen over everything, with the password
  // just typed, so only the new one is asked for. Done reloads: GET / then serves the dashboard.
  function showFirst(current) {
    var layer = document.getElementById("spLayer");
    if (!layer) {
      layer = el("div", { id: "spLayer", class: "sp-page sp-layer" });
      document.body.appendChild(layer);
    }
    mount(layer, { mode: "first", current: current, onDone: function () { root.location.reload(); } });
    return layer;
  }

  api.mount = mount;
  api.showFirst = showFirst;
  root.JavisSetPassword = api;

  // The standalone page (dashboard/set-password.html) marks its host; draw once the words are in.
  var host = document.getElementById("spHost");
  if (host) {
    mount(host, {});
    root.addEventListener("javis:i18n", function () {
      try { if (root.JavisI18n) root.JavisI18n.applyDom(host); } catch (e) {}
    });
  }
})(typeof window !== "undefined" ? window : null);
