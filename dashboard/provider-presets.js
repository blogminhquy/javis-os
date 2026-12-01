/* Provider picker on the two gateway cards of the Models page (owner 29/11/2026, "mở rộng thêm các nhà cung cấp").

   The OpenAI Compatible and Claude Compatible cards already run any seller speaking one of the two formats; what was
   missing was the right address. The server sends a list of known sellers on each card (server/provider_presets.py).
   This file puts a native select above the card's name box: picking a seller fills the name and the address and shows
   a link to the page where its key is made. The owner pastes the key, and the card's usual connect check decides.

   Why a separate file loaded later (nap-cham.js group "models"): the code loaded when the app opens may only shrink
   (tests/js/test_startup_bundle_single_page.js), and only the Models page uses this. console.js calls `mount` once the
   cloud tab is drawn, through JavisNapCham.goi, so the page never waits for it; the background load usually has it
   ready before the owner opens the page.

   A select, not chips: thirteen chips are a wall on a phone, a select is one row and the phone's own picker. */
(function () {
  "use strict";
  var CARDS = { "openai-compat": "oc", "anthropic-compat": "ac" };
  var esc = function (s) {
    return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  };
  var t = function (k, v) { return window.t ? window.t(k, v) : k; };
  var ic = function (n) { return window.ic ? window.ic(n) : ""; };
  var host = function (u) { try { return new URL(u).host; } catch (e) { return u || ""; } };

  function picker(presets) {
    var opt = function (x) { return '<option value="' + esc(x.id) + '">' + esc(x.name) + "</option>"; };
    var group = function (label, list) {
      return list.length ? '<optgroup label="' + esc(label) + '">' + list.map(opt).join("") + "</optgroup>" : "";
    };
    return '<select class="js-input" data-preset aria-label="' + esc(t("models.preset_aria")) + '" style="flex:1 1 100%">'
      + '<option value="">' + esc(t("models.preset_custom")) + "</option>"
      + group(t("models.preset_plan"), presets.filter(function (x) { return x.plan; }))
      + group(t("models.preset_paid"), presets.filter(function (x) { return !x.plan; }))
      + '</select><span class="gcard-meta" data-preset-key style="flex:1 1 100%;display:none"></span>';
  }

  // Put the picker right before `labelBox` and wire it to the boxes of the same form. Typing another address puts the
  // select back on "another provider"; a name the owner typed is never overwritten.
  function attach(labelBox, baseBox, keyBox, presets) {
    if (!labelBox || !baseBox || !presets || !presets.length) return;
    var form = labelBox.parentElement;
    if (!form || form.querySelector("[data-preset]")) return;
    labelBox.insertAdjacentHTML("beforebegin", picker(presets));
    var sel = form.querySelector("[data-preset]");
    var note = form.querySelector("[data-preset-key]");
    var showKey = function (x) {
      note.innerHTML = ic("key-round") + ' <a href="' + esc(x.console) + '" target="_blank" rel="noopener noreferrer">'
        + esc(t("models.preset_get_key", { host: host(x.console) })) + "</a>";
      note.style.display = "";
    };
    var chosen = function () { return presets.find(function (p) { return p.id === sel.value; }); };
    sel.onchange = function () {
      var x = chosen();
      if (!x) { note.style.display = "none"; return; }
      baseBox.value = x.base;
      if (!labelBox.value.trim() || labelBox.dataset.auto === "1") {
        labelBox.value = x.name;
        labelBox.dataset.auto = "1";
      }
      showKey(x);
      if (keyBox) keyBox.focus();
    };
    // A card already saved on a known seller opens on that seller, with its key link.
    var norm = function (u) { return String(u || "").trim().replace(/\/+$/, "").toLowerCase(); };
    var saved = presets.find(function (p) { return norm(p.base) === norm(baseBox.value); });
    if (saved) { sel.value = saved.id; showKey(saved); }
    labelBox.addEventListener("input", function () { labelBox.dataset.auto = ""; });
    baseBox.addEventListener("input", function () {
      var x = chosen();
      if (x && baseBox.value.trim() !== x.base) { sel.value = ""; note.style.display = "none"; }
    });
  }

  // The "Add key" sheet of a card that already holds a gateway. console.js opens it from two places (the card's
  // [data-addkey] button and the "Add key" item of the card's menu), and both build it with formSheet, which appends
  // it to <body>. So one observer on <body>'s direct children catches every way in: the sheet whose subtitle is a
  // gateway card's name, with an empty address box (a new gateway, not the edit sheet), gets the picker.
  var byLabel = {};
  var watching = false;
  function onSheet(node) {
    if (!node.classList || !node.classList.contains("ord-msheet")) return;
    var sub = node.querySelector(".ord-sheet-head small");
    var presets = sub && byLabel[sub.textContent.trim()];
    var form = node.querySelector(".ord-sform");
    if (!presets || !form) return;
    var f = function (k) { return form.querySelector('[data-f="' + k + '"]'); };
    if (!f("models") || !f("base") || f("base").value.trim()) return;
    attach(f("label"), f("base"), f("key"), presets);
  }
  function watchSheets() {
    if (watching || !window.MutationObserver || !document.body) return;
    watching = true;
    new MutationObserver(function (list) {
      list.forEach(function (m) { Array.prototype.forEach.call(m.addedNodes, onSheet); });
    }).observe(document.body, { childList: true });
  }

  // `root`: the cloud tab of the Models page; `providers`: the cards from /settings (each gateway card has `presets`).
  function mount(root, providers) {
    if (!root || !providers) return;
    Object.keys(CARDS).forEach(function (pid) {
      var card = providers.find(function (p) { return p.id === pid; });
      var presets = (card && card.presets) || [];
      if (!presets.length) return;
      if (card.label) byLabel[card.label] = presets;
      var k = CARDS[pid];
      attach(root.querySelector("#" + k + "Label"), root.querySelector("#" + k + "Base"), root.querySelector("#" + k + "Key"), presets);
    });
    watchSheets();
  }

  window.JavisPresets = { mount: mount, picker: picker };
})();
