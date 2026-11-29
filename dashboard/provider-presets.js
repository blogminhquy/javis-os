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
    var chosen = function () { return presets.find(function (p) { return p.id === sel.value; }); };
    sel.onchange = function () {
      var x = chosen();
      if (!x) { note.style.display = "none"; return; }
      baseBox.value = x.base;
      if (!labelBox.value.trim() || labelBox.dataset.auto === "1") {
        labelBox.value = x.name;
        labelBox.dataset.auto = "1";
      }
      note.innerHTML = ic("key-round") + ' <a href="' + esc(x.console) + '" target="_blank" rel="noopener noreferrer">'
        + esc(t("models.preset_get_key", { host: host(x.console) })) + "</a>";
      note.style.display = "";
      if (keyBox) keyBox.focus();
    };
    labelBox.addEventListener("input", function () { labelBox.dataset.auto = ""; });
    baseBox.addEventListener("input", function () {
      var x = chosen();
      if (x && baseBox.value.trim() !== x.base) { sel.value = ""; note.style.display = "none"; }
    });
  }

  // The "Add key" sheet of a card that already holds a gateway: console.js opens it from the card's [data-addkey]
  // button. Its onclick runs first and builds the sheet synchronously, so a listener added here finds it open.
  function onAddKey(presets) {
    return function () {
      var forms = document.querySelectorAll(".ord-msheet .ord-sform");
      var form = forms[forms.length - 1];
      if (!form) return;
      var f = function (k) { return form.querySelector('[data-f="' + k + '"]'); };
      attach(f("label"), f("base"), f("key"), presets);
    };
  }

  // `root`: the cloud tab of the Models page; `providers`: the cards from /settings (each gateway card has `presets`).
  function mount(root, providers) {
    if (!root || !providers) return;
    Object.keys(CARDS).forEach(function (pid) {
      var card = providers.find(function (p) { return p.id === pid; });
      var presets = (card && card.presets) || [];
      if (!presets.length) return;
      var k = CARDS[pid];
      attach(root.querySelector("#" + k + "Label"), root.querySelector("#" + k + "Base"), root.querySelector("#" + k + "Key"), presets);
      root.querySelectorAll('[data-addkey="' + pid + '"]').forEach(function (b) {
        if (b.dataset.presetWired) return;
        b.dataset.presetWired = "1";
        b.addEventListener("click", onAddKey(presets));
      });
    });
  }

  window.JavisPresets = { mount: mount, picker: picker };
})();
