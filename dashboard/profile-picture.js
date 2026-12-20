/* profile-picture.js - the signed-in person's own profile picture on the Account page (2026-12-20).

   One card at the top of the Account page, the owner's (console.js renderAccount) and another account's
   (member-account.js): the picture at 88px (initials on an accent tint when there is none), the name and the role,
   "Add photo" / "Change photo" and, with a picture, "Remove photo". Every explanation sits behind the closed (i).

   The picture is made in the browser: the frame dialog of avatar-upload.js (lazy group "avatarupload") fits it under
   the round frame, the square under it is drawn at most 256x256 on a canvas and encoded as WebP at quality 0.85. Only
   a browser that cannot write WebP (older Safari hands back a PNG) gets a JPEG instead, on a white ground. Redrawing it
   on a canvas drops the EXIF block of the photo, so where it was taken never leaves the device. The server checks the
   bytes again and keeps the picture as sent (server/profile_picture.py): POST /me/avatar, POST /me/avatar/remove.

   The address of the current picture is JavisAccount.avatar() (account-mode.js); a change goes back through
   JavisAccount.setAvatar, and the Account item of the menu is redrawn (`changed`).

   Loaded with the lazy group "account". The pure helpers are tested in node (tests/js/test_profile_picture.js).
   No em dash here. */
(function (root) {
  "use strict";

  var QUALITY = 0.85;

  // The first letter of a name, as a capital ("lan" -> "L", "Đức" -> "Đ"), "?" for none.
  function initial(name) {
    var first = Array.from(String(name || "").trim())[0];
    return first ? first.toUpperCase() : "?";
  }
  // What canvas.toBlob(cb, "image/webp") gave back decides the format: a real WebP is kept, anything else (no blob, or
  // the PNG a browser without a WebP encoder writes instead) means encoding again as JPEG.
  function encodeFormat(blob) {
    return blob && blob.type === "image/webp" ? "webp" : "jpeg";
  }

  var api = { initial: initial, encodeFormat: encodeFormat, QUALITY: QUALITY };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (!root || typeof document === "undefined") return;

  function t(key, vars) { return root.t ? root.t(key, vars) : key; }
  function esc(s) {
    return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  function ic(name) { try { return root.ic ? root.ic(name) : ""; } catch (e) { return ""; } }
  // Lucide "camera" (ISC), drawn here rather than in the start-up icon set: only this lazy card uses it.
  var CAMERA = '<svg class="ic" width="1em" height="1em" viewBox="0 0 24 24" fill="none" stroke="currentColor" ' +
    'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">' +
    '<path d="M13.997 4a2 2 0 0 1 1.76 1.05l.486.9A2 2 0 0 0 18.003 7H20a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V9' +
    'a2 2 0 0 1 2-2h1.997a2 2 0 0 0 1.759-1.048l.489-.904A2 2 0 0 1 10.004 4z"/><circle cx="12" cy="13" r="3"/></svg>';
  function account() { return root.JavisAccount || null; }
  function avatarUrl() { var A = account(); return A && A.avatar ? A.avatar() : ""; }

  // One card per page; its state outlives a redraw (the member page redraws every second while a link code runs).
  var host = null, opts = { name: "", role: "" }, busy = false, msg = "", bad = false, input = null;

  function encode(canvas) {
    return new Promise(function (ok, fail) {
      canvas.toBlob(function (b) {
        if (encodeFormat(b) === "webp") { ok(b); return; }
        var g = canvas.getContext("2d");
        g.globalCompositeOperation = "destination-over";
        g.fillStyle = "#fff";
        g.fillRect(0, 0, canvas.width, canvas.height);
        canvas.toBlob(function (j) { if (j) ok(j); else fail(new Error("encode")); }, "image/jpeg", QUALITY);
      }, "image/webp", QUALITY);
    });
  }
  function uploader() {
    if (root.JavisAvatarUpload) return Promise.resolve(root.JavisAvatarUpload);
    if (!root.JavisNapCham) return Promise.reject(new Error("load"));
    return root.JavisNapCham.cho("avatarupload").then(function () {
      if (!root.JavisAvatarUpload) throw new Error("load");
      return root.JavisAvatarUpload;
    });
  }
  async function send(url, body, type) {
    try {
      var r = await fetch(url, { method: "POST", credentials: "same-origin",
        headers: type ? { "Content-Type": type } : {}, body: body || null });
      var d = await r.json().catch(function () { return {}; }) || {};
      // Only the route's own refusals (they carry a `code`) are worded for the screen; a guard's 401 or 403 is not.
      if (!(r.ok && d.ok !== false) && !d.code) d = { error: t("pp.err") };
      return { ok: r.ok && d.ok !== false, data: d };
    } catch (e) { return { ok: false, data: { error: t("macc.net_err") } }; }
  }
  // The new picture for the whole page: JavisAccount keeps it, and the menu's Account item redraws (its icon is read
  // through the rail template, which follows the nav store's i18nTick).
  function changed(u) {
    if (account() && account().setAvatar) account().setAvatar(u);
    try { root.Alpine.store("nav").i18nTick++; } catch (e) {}
  }
  function say(text, isBad) { msg = text || ""; bad = !!isBad; draw(); }

  async function choose(file) {
    if (!file || busy) return;
    var U, img, frame;
    try {
      U = await uploader();
      img = await U.decode(file);
    } catch (e) { say(t("pp.decode_err"), true); return; }
    try { frame = await U.chooseFrame(img); } catch (e) { return; }   // Cancel in the frame dialog: nothing changes
    busy = true;
    say(t("pp.uploading"));
    try {
      var blob = await encode(U.squareCanvas(img, frame));
      var r = await send("/me/avatar", blob, blob.type);
      busy = false;
      if (!r.ok) { say(r.data.error || t("pp.err"), true); return; }
      changed(r.data.url || "");
      say(t("pp.saved"));
    } catch (e) {
      busy = false;
      say(t("pp.err"), true);
    }
  }
  async function remove() {
    if (busy) return;
    busy = true;
    draw();
    var r = await send("/me/avatar/remove");
    busy = false;
    if (!r.ok) { say(r.data.error || t("pp.err"), true); return; }
    changed("");
    say(t("pp.removed"));
  }
  function picker() {
    if (!input) {
      // Kept on the body, not in the card: the card is redrawn and the picker must still report the file.
      input = document.createElement("input");
      input.type = "file";
      input.accept = "image/png,image/jpeg,image/webp,image/gif";
      input.hidden = true;
      input.addEventListener("change", function () {
        var f = input.files && input.files[0];
        input.value = "";
        choose(f);
      });
      document.body.appendChild(input);
    }
    return input;
  }

  function listHtml(lines) {
    return "<ul>" + lines.map(function (x) { return "<li>" + esc(x) + "</li>"; }).join("") + "</ul>";
  }
  function faceHtml(url) {
    return url ? '<img src="' + esc(url) + '" alt="">' : '<span class="pp-ini">' + esc(initial(opts.name)) + "</span>";
  }
  function cardHtml() {
    var url = avatarUrl(), I = root.JavisInfo;
    return '<section class="pp-card" aria-label="' + esc(t("pp.title")) + '">' +
      '<div class="pp-top">' +
        '<button type="button" class="pp-face" data-pp="pick" aria-label="' + esc(t("pp.pick_label")) + '"' +
          (busy ? " disabled" : "") + ">" + faceHtml(url) + '<span class="pp-cam" aria-hidden="true">' + CAMERA +
          "</span></button>" +
        '<div class="pp-tx"><b>' + esc(opts.name) + "</b>" +
          (opts.role ? '<span class="pp-role">' + esc(opts.role) + "</span>" : "") + "</div>" +
        (I ? I.btn(t("info.more")) : "") +
      "</div>" + (I ? root.JavisInfo.body(listHtml([t("pp.tip_1"), t("pp.tip_2"), t("pp.tip_3"), t("pp.tip_4")])) : "") +
      '<div class="pp-acts">' +
        '<button type="button" class="pp-btn pri" data-pp="pick"' + (busy ? " disabled" : "") + ">" + CAMERA +
          "<span>" + esc(t(url ? "pp.change" : "pp.add")) + "</span></button>" +
        (url ? '<button type="button" class="pp-btn ghost" data-pp="remove"' + (busy ? " disabled" : "") + ">" +
          ic("trash-2") + "<span>" + esc(t("pp.remove")) + "</span></button>" : "") +
      "</div>" +
      '<div class="pp-msg' + (bad ? " bad" : "") + '" role="status" aria-live="polite">' + esc(msg) + "</div>" +
      "</section>";
  }
  function draw() {
    if (!host || !host.isConnected) return;
    host.innerHTML = cardHtml();
  }
  function onClick(e) {
    var b = e.target.closest && e.target.closest("button[data-pp]");
    if (!b || !host || !host.contains(b) || b.disabled) return;
    if (b.dataset.pp === "pick") picker().click();
    else if (b.dataset.pp === "remove") remove();
  }

  // Draw the card into `el` ({name, role, fresh}). Called again on every redraw of the page, which may hand a new
  // element each time (the member page rebuilds itself while a link code runs): the state, the last message included,
  // is kept. `fresh: true` when the page itself was opened, which starts without the last visit's message.
  function render(el, o) {
    if (!el) return;
    if (o && o.fresh) { msg = ""; bad = false; }
    if (host !== el) {
      if (host) host.removeEventListener("click", onClick);
      host = el;
      host.addEventListener("click", onClick);
    }
    opts = { name: String((o && o.name) || ""), role: String((o && o.role) || "") };
    draw();
  }

  root.JavisProfilePicture = { render: render };
})(typeof window !== "undefined" ? window : null);
