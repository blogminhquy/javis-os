// ============================================
// JAVIS OS - the intro page of a locked menu item (lazy group "locked", 2026-12-21)
// The free core shows a few paid features as locked items (server/locked_slots.py). A tap lands here: what the feature
// does, and one way forward. Pure intro: this page draws no permission screen and holds no permission code.
// - state "soon" (the Store does not list the pack yet): pill "Coming soon", one button "Tell me when it is out". The
//   flag is saved on the server (POST /ui/locked-slots/notify); the Store update check rings the bell once.
// - state "upgrade" (the Store lists it): pill "Javis Business", "Upgrade" opens the pack's page in a new tab and
//   "Later" goes back to the page before.
//   When the pack is sold from its Store card (`item.store`, 2026-12-22), "Buy" opens that card in the app instead and
//   "I have bought it" opens the purchase email sign-in (packs.js signInPack).
// - state "installed" (the pack is installed but its plugin does not unlock the slot: turned off or failed to load):
//   one line saying so and a button to the Packs page, never "Upgrade" again.
// One centred column, card and buttons at most 460px wide, on phone and computer alike.
// ============================================
(function () {
  "use strict";
  const K = () => window.JavisConsoleKit || {};
  const esc = (s) => (K().esc ? K().esc(s) : String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;")
    .replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;"));
  const ic = (n, o) => (typeof window.ic === "function" ? window.ic(n, o) : "");
  const t = (k, p) => window.t(k, p);
  // What each slot's page says. Keys under lock.<slot>. in dashboard/i18n.
  const FEATURES = { staff: ["f1", "f2", "f3"] };
  const HTTPS = /^https:\/\/[^\s"'<>\\`]+$/;

  function render(el, item, opts) {
    opts = opts || {};
    const slot = item.slot;
    const k = (name) => "lock." + slot + "." + name;
    const upgrade = item.state === "upgrade" && HTTPS.test(item.upgradeUrl || "");
    const feats = (FEATURES[slot] || []).map((f) =>
      '<li class="lockpg-row">' + ic("check") + "<span>" + esc(t(k(f))) + "</span></li>").join("");
    const installed = item.state === "installed";
    const pill = upgrade || installed
      ? '<span class="lockpg-pill biz">' + esc(t("lock.pill_business")) + "</span>"
      : '<span class="lockpg-pill soon">' + esc(t("lock.pill_soon")) + "</span>";
    el.innerHTML = '<div class="lockpg">' +
      '<span class="lockpg-ico" aria-hidden="true">' + ic("lock") + "</span>" + pill +
      '<h2 class="lockpg-title">' + esc(t(k("title"))) + "</h2>" +
      '<p class="lockpg-lead">' + esc(t(k("lead"))) + "</p>" +
      (feats ? '<ul class="lockpg-card">' + feats + "</ul>" : "") +
      '<div class="lockpg-actions"></div><p class="lockpg-err" role="alert" hidden></p></div>';
    const actions = el.querySelector(".lockpg-actions");
    const err = el.querySelector(".lockpg-err");
    if (installed) {
      err.hidden = true;
      actions.innerHTML = '<p class="lockpg-lead">' + esc(t("lock.installed")) + "</p>" +
        '<button type="button" class="s-btn lockpg-btn lockpg-packs">' + esc(t("lock.open_packs")) + "</button>";
      actions.querySelector(".lockpg-packs").onclick = () => { if (opts.packs) opts.packs(); };
      return;
    }
    // 2026-12-22: a paid pack sold from its Store card: "Buy" opens that card (the shop link there carries this install's
    // id), "I have bought it" opens the purchase email sign-in right here.
    if (item.state === "upgrade" && item.store && item.pack && opts.store) {
      actions.innerHTML = '<button type="button" class="s-btn lockpg-btn lockpg-store">' + esc(t("lock.buy")) + "</button>" +
        (opts.signin ? '<button type="button" class="s-btn-ghost lockpg-btn lockpg-signin">' + ic("mail") + "<span>" +
          esc(t("store.signin.have_bought")) + "</span></button>" : "") +
        '<button type="button" class="s-btn-ghost lockpg-btn lockpg-later">' + esc(t("lock.later")) + "</button>";
      actions.querySelector(".lockpg-store").onclick = () => opts.store(item.pack, t(k("title")));
      if (opts.signin) actions.querySelector(".lockpg-signin").onclick = () => opts.signin(item.pack);
      actions.querySelector(".lockpg-later").onclick = () => { if (opts.back) opts.back(); };
      return;
    }
    if (upgrade) {
      actions.innerHTML = '<a class="s-btn lockpg-btn" href="' + esc(item.upgradeUrl) + '" target="_blank" rel="noopener noreferrer">' +
        esc(t("lock.upgrade")) + "</a>" +
        '<button type="button" class="s-btn-ghost lockpg-btn lockpg-later">' + esc(t("lock.later")) + "</button>";
      actions.querySelector(".lockpg-later").onclick = () => { if (opts.back) opts.back(); };
      return;
    }
    const drawNotify = () => {
      actions.innerHTML = item.notify
        ? '<button type="button" class="lockpg-btn lockpg-done" disabled>' + ic("check") + "<span>" + esc(t("lock.notify_done")) + "</span></button>"
        : '<button type="button" class="s-btn lockpg-btn lockpg-notify">' + ic("bell") + "<span>" + esc(t("lock.notify")) + "</span></button>";
      const b = actions.querySelector(".lockpg-notify");
      if (b) b.onclick = () => ask(b);
    };
    const ask = async (b) => {
      b.disabled = true;
      err.hidden = true;
      let ok = false;
      try {
        const r = await fetch("/ui/locked-slots/notify", { method: "POST", credentials: "same-origin",
          headers: { "Content-Type": "application/json" }, body: JSON.stringify({ slot }) });
        const d = await r.json().catch(() => ({}));
        ok = r.ok && d && d.ok === true;
      } catch (e) { ok = false; }
      if (!ok) {
        b.disabled = false;
        err.textContent = t("lock.notify_err");
        err.hidden = false;
        return;
      }
      item.notify = true;
      drawNotify();
    };
    drawNotify();
  }

  window.JavisLockedPage = { render };
})();
