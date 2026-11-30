/* editor-bar.js - the toolbar shared by both file editors (2026-11-30).

   Owner, 30/11/2026, with screenshots of the note editor on a laptop column and on a phone: "khung menu khi mở các tài
   liệu như .md với .html .txt ... đang bị quá nhiều và phức tạp, làm thế nào rút gọn lại sử dụng nhiều hơn dropdown, và
   khung trên điện thoại nó cũng cực kỳ rối". The two editors (console.js #noteEditor, opened from the file tree, and
   file-editor.js, opened from a file link in chat) had 14 buttons on the top row and 14 on the format row; on a phone
   that wrapped into six rows above the text. The owner approved a mockup, then decided:
     - rarely used file actions (copy path, file location, open in a tab, download, rename, delete) go into one "More"
       button: a popup next to it on a computer, a sheet from the bottom on a phone, with Delete last, in red, asking
       again inside the menu;
     - the Save button goes: autosave already writes after a pause, on close, when leaving the screen and on Ctrl+S, so
       a status line under the file name shows Saved, Saving, or a red "not saved, tap to retry", with the word count;
     - pick-one-of-many format commands become dropdowns (paragraph style, list type, insert); Bold, Italic and Link
       stay as buttons on a computer;
     - Share stays on the top row on a computer;
     - on a phone the format row only shows while typing, sitting on the keyboard: T (bold, italic and paragraph
       styles), lists, link, insert, mic and a prominent OK that saves and hides the keyboard;
     - selecting text in the rendered editor shows a small bar right under the selection: bold, italic, link, H1, H2,
       H3, normal text.
   "Phone" is the dashboard's phone width (860px, the same as mobile-chat.js, whose body.kb-open sizes the editor to the
   part of the screen the keyboard leaves). Narrow is measured on the bar itself (container query in style.css), not on
   the window: in a chat column on a wide screen the old window media query never fired and the buttons wrapped.

   Everything here builds DOM for the two editors; the commands themselves stay in editor-cmds.js (one table for the
   buttons, the shortcuts and the "/" menu). */
(function () {
  "use strict";

  var W = typeof window !== "undefined" ? window : null;
  var D = typeof document !== "undefined" ? document : null;

  function t(k, v) { return W && W.t ? W.t(k, v) : k; }
  function ic(n, o) { return W && typeof W.ic === "function" ? W.ic(n, o) : ""; }
  function esc(s) {
    return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;")
      .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  var PHONE_QUERY = "(max-width: 860px)";
  function isPhone() {
    try { return !!(W && W.matchMedia && W.matchMedia(PHONE_QUERY).matches); } catch (e) { return false; }
  }
  // Shown on screen right now (CSS can hide header controls on a phone or in a narrow bar).
  function visible(el) {
    return !!(el && el.isConnected && el.getClientRects && el.getClientRects().length);
  }

  // A plain icon button of the bar. `icon` is a Lucide name or ready HTML (an <svg>, or a <span> holding "B").
  // `cls` adds classes such as "eb-wide" (hidden when the bar is narrow) or "eb-desk" (hidden on a phone); the name
  // goes in title and aria-label, never as text next to the icon.
  function iconButton(icon, label, onClick, cls) {
    var b = D.createElement("button");
    b.type = "button";
    b.className = "eb-ib" + (cls ? " " + cls : "");
    b.innerHTML = icon.charAt(0) === "<" ? icon : ic(icon);
    b.title = label;
    b.setAttribute("aria-label", label);
    if (onClick) b.onclick = onClick;
    return b;
  }

  // ------------------------------------------------------------------ one open layer (popup or sheet)
  var layer = null;   // {el, scrim, anchor, onClose}
  function closeLayer() {
    if (!layer) return false;
    var l = layer;
    layer = null;
    if (l.el && l.el.parentNode) l.el.parentNode.removeChild(l.el);
    if (l.scrim && l.scrim.parentNode) l.scrim.parentNode.removeChild(l.scrim);
    if (l.anchor) { l.anchor.classList.remove("on"); l.anchor.setAttribute("aria-expanded", "false"); }
    if (l.onClose) { try { l.onClose(); } catch (e) {} }
    return true;
  }
  function isLayerOpen() { return !!layer; }

  if (D) {
    // A press outside the open popup closes it. The phone sheet closes from its own backdrop.
    D.addEventListener("pointerdown", function (e) {
      if (!layer || layer.sheet) return;
      if (layer.el.contains(e.target) || (layer.anchor && layer.anchor.contains(e.target))) return;
      closeLayer();
    }, true);
    W.addEventListener("resize", function () { if (layer && !layer.sheet) closeLayer(); });
    // Esc closes an open menu first; the editors' own Esc handler (close the file) checks isLayerOpen() before acting.
    D.addEventListener("keydown", function (e) {
      if (!layer) return;
      // stopImmediatePropagation: the editors listen on document too, in the same capture phase, to close the file.
      if (e.key === "Escape") { e.preventDefault(); e.stopImmediatePropagation(); closeLayer(); return; }
      if ((e.key === "ArrowDown" || e.key === "ArrowUp") && !layer.sheet) {
        var items = Array.prototype.slice.call(layer.el.querySelectorAll(".eb-mi:not([disabled])"));
        if (!items.length) return;
        var i = items.indexOf(D.activeElement);
        i = e.key === "ArrowDown" ? (i + 1) % items.length : (i <= 0 ? items.length - 1 : i - 1);
        items[i].focus();
        e.preventDefault();
      }
    }, true);
  }

  // Item kinds of a menu (the same list draws a popup on a computer and a sheet on a phone):
  //   {header: {icon, title, sub, meta}}             file name, path and word count on top
  //   {modes: segEl}                                  a copy of the header's mode switch (Edit/Source), when it is hidden
  //   {row: [item, item]}                             two big buttons side by side (bold and italic on a phone)
  //   {sep: true}
  //   {icon, text, label, run, key, danger, confirm, disabled, aside, tile, cls, current}
  //     tile: on a phone it is one of the four big squares at the top of the sheet
  //     confirm: a question asked again inside the menu before run() (Delete)
  //     text: short text shown where an icon would be ("1.", "</>")
  function itemButton(it, inSheet) {
    var b = D.createElement("button");
    b.type = "button";
    b.className = (inSheet ? "eb-row" : "eb-mi") + (it.danger ? " danger" : "") + (it.current ? " cur" : "") +
      (it.cls ? " " + it.cls : "");
    if (!inSheet) b.setAttribute("role", "menuitem");
    var lead = it.icon ? ic(it.icon) : (it.text ? '<span class="eb-mi-tx">' + esc(it.text) + "</span>" : "");
    b.innerHTML = (lead ? '<span class="eb-mi-ic">' + lead + "</span>" : "") +
      '<span class="eb-mi-lb">' + esc(it.label) + "</span>" +
      (it.key && !inSheet ? '<span class="eb-mi-k">' + esc(it.key) + "</span>" : "") +
      (it.aside ? '<span class="eb-mi-k">' + esc(it.aside) + "</span>" : "");
    if (it.disabled) b.disabled = true;
    b.addEventListener("mousedown", function (e) { e.preventDefault(); });   // keep the text selection
    b.onclick = function () {
      if (it.confirm) { askConfirm(b, it, inSheet); return; }
      closeLayer();
      if (it.run) it.run();
    };
    return b;
  }
  function askConfirm(b, it, inSheet) {
    var box = D.createElement("div");
    box.className = "eb-confirm" + (inSheet ? " in-sheet" : "");
    box.innerHTML = '<div class="eb-confirm-q"></div><div class="eb-confirm-r"></div>';
    box.firstChild.textContent = it.confirm;
    var no = D.createElement("button");
    no.type = "button"; no.className = "eb-btn"; no.textContent = t("common.cancel");
    no.onclick = function () { box.parentNode.replaceChild(b, box); b.focus(); };
    var yes = D.createElement("button");
    yes.type = "button"; yes.className = "eb-btn danger"; yes.textContent = it.label;
    yes.onclick = function () { closeLayer(); if (it.run) it.run(); };
    box.lastChild.appendChild(no); box.lastChild.appendChild(yes);
    b.parentNode.replaceChild(box, b);
    yes.focus();
  }
  function headerNode(h) {
    var d = D.createElement("div");
    d.className = "eb-mhead";
    d.innerHTML = (h.icon ? '<span class="eb-mhead-ic">' + h.icon + "</span>" : "") +
      '<span class="eb-mhead-tx">' +
      (h.title ? '<span class="eb-mhead-t">' + esc(h.title) + "</span>" : "") +
      (h.sub ? '<span class="eb-mhead-s">' + esc(h.sub) + "</span>" : "") +
      (h.meta ? '<span class="eb-mhead-m">' + esc(h.meta) + "</span>" : "") + "</span>";
    return d;
  }
  // The header's mode switch (Edit/Source, Preview/Code) drawn again inside the sheet: same labels, same state, and a
  // press clicks the real button so the editor runs its own switching code.
  function modesNode(seg) {
    var d = D.createElement("div");
    d.className = "eb-sheet-seg";
    Array.prototype.forEach.call(seg.querySelectorAll("button"), function (src) {
      var b = D.createElement("button");
      b.type = "button";
      b.textContent = src.textContent;
      if (src.classList.contains("active")) b.className = "act";
      b.onclick = function () { closeLayer(); src.click(); };
      d.appendChild(b);
    });
    return d;
  }
  function rowNode(pair) {
    var d = D.createElement("div");
    d.className = "eb-mrow";
    pair.forEach(function (it) {
      var b = D.createElement("button");
      b.type = "button";
      b.className = "eb-mrow-b";
      b.innerHTML = '<span class="eb-mrow-ic">' + (it.icon ? ic(it.icon) : esc(it.text || "")) + "</span><span>" + esc(it.label) + "</span>";
      b.title = it.label + (it.key ? " (" + it.key + ")" : "");
      b.addEventListener("mousedown", function (e) { e.preventDefault(); });
      b.onclick = function () { closeLayer(); if (it.run) it.run(); };
      d.appendChild(b);
    });
    return d;
  }

  function buildPopup(items, foot) {
    var pop = D.createElement("div");
    pop.className = "eb-pop";
    pop.setAttribute("role", "menu");
    items.forEach(function (it) {
      if (!it) return;
      if (it.header) pop.appendChild(headerNode(it.header));
      else if (it.sep) { var s = D.createElement("div"); s.className = "eb-msep"; pop.appendChild(s); }
      else if (it.modes) { if (!visible(it.modes)) pop.appendChild(modesNode(it.modes)); }
      else if (it.row) pop.appendChild(rowNode(it.row));
      else pop.appendChild(itemButton(it, false));
    });
    if (foot) {
      var f = D.createElement("div");
      f.className = "eb-mfoot";
      f.innerHTML = foot;
      pop.appendChild(f);
    }
    return pop;
  }
  function buildSheet(items, label) {
    var sheet = D.createElement("div");
    sheet.className = "eb-sheet";
    sheet.setAttribute("role", "dialog");
    if (label) sheet.setAttribute("aria-label", label);
    sheet.innerHTML = '<div class="eb-grab"></div>';
    var tiles = items.filter(function (it) { return it && it.tile; });
    var grid = null;
    items.forEach(function (it) {
      if (!it) return;
      if (it.header) sheet.appendChild(headerNode(it.header));
      else if (it.modes) {
        var lb = D.createElement("div"); lb.className = "eb-sheet-lb"; lb.textContent = t("ebar.mode");
        sheet.appendChild(lb); sheet.appendChild(modesNode(it.modes));
      } else if (it.tile) {
        if (!grid) {
          grid = D.createElement("div");
          grid.className = "eb-tiles";
          grid.style.gridTemplateColumns = "repeat(" + Math.min(4, tiles.length) + ", 1fr)";
          sheet.appendChild(grid);
        }
        var b = D.createElement("button");
        b.type = "button"; b.className = "eb-tile";
        b.innerHTML = ic(it.icon) + "<span>" + esc(it.short || it.label) + "</span>";
        b.onclick = function () { closeLayer(); if (it.run) it.run(); };
        grid.appendChild(b);
      } else if (it.sep) { var s = D.createElement("div"); s.className = "eb-msep"; sheet.appendChild(s); }
      else if (it.row) sheet.appendChild(rowNode(it.row));
      else sheet.appendChild(itemButton(it, true));
    });
    return sheet;
  }

  // Opens `items` from `anchor`: a popup next to it on a computer, a sheet from the bottom on a phone. `o.up` opens the
  // popup above the anchor (the phone's keyboard bar); `o.align` "end" lines its right edge up with the anchor's.
  function openMenu(anchor, items, o) {
    o = o || {};
    var same = layer && layer.anchor === anchor;
    closeLayer();
    if (same) return;   // a second press on the same button closes it
    var sheet = isPhone() && !o.popupOnPhone;
    var el;
    if (sheet) {
      // The keyboard would cover a sheet that opens from the bottom: let it go down first.
      try { if (D.activeElement && D.activeElement.blur) D.activeElement.blur(); } catch (e) {}
      var scrim = D.createElement("div");
      scrim.className = "eb-scrim";
      el = buildSheet(items, o.label);
      scrim.onclick = closeLayer;
      D.body.appendChild(scrim);
      D.body.appendChild(el);
      layer = { el: el, scrim: scrim, anchor: anchor, sheet: true, onClose: o.onClose };
    } else {
      el = buildPopup(items, o.foot);
      if (o.up) el.classList.add("up");
      if (o.big) el.classList.add("big");      // before place(): the bigger rows change its height
      D.body.appendChild(el);
      layer = { el: el, anchor: anchor, onClose: o.onClose };
      place(el, anchor, o);
      if (o.keyboard) { var f = el.querySelector(".eb-mi:not([disabled])"); if (f) f.focus(); }
    }
    if (anchor) { anchor.classList.add("on"); anchor.setAttribute("aria-expanded", "true"); }
  }
  function place(el, anchor, o) {
    var r = anchor.getBoundingClientRect();
    var w = el.offsetWidth, h = el.offsetHeight;
    var vw = W.innerWidth, vh = (W.visualViewport && W.visualViewport.height) || W.innerHeight;
    var left = o.align === "end" ? r.right - w : r.left;
    left = Math.max(8, Math.min(left, vw - w - 8));
    var top = r.bottom + 6;
    if (o.up || (top + h > vh - 8 && r.top - h - 6 > 8)) top = r.top - h - 6;
    el.style.left = Math.round(left) + "px";
    el.style.top = Math.round(Math.max(8, top)) + "px";
  }

  // A header button that opens a menu built at press time (the items read live state: word count, hidden controls).
  function menuButton(icon, label, getItems, o) {
    o = o || {};
    var b = iconButton(icon, label, null, o.cls);
    b.setAttribute("aria-haspopup", "menu");
    b.setAttribute("aria-expanded", "false");
    b.onclick = function (e) {
      openMenu(b, getItems(), { align: o.align || "end", label: label, keyboard: e && e.detail === 0 });
    };
    return b;
  }

  // ------------------------------------------------------------------ title + status line
  // The file name with a small line under it: save state and word count. Returns the control the editors drive:
  //   save(state)   "idle" | "dirty" | "saving" | "saved" | "error" (editor-autosave.js onStatus), "none" hides it
  //   countEl       a .ne-count span for console.js _neGanDemTu (word count)
  //   onRetry(fn)   what a press on the red "not saved" line does
  function title(el, o) {
    el.innerHTML = '<span class="vt-ico">' + (o.icon || "") + '</span><span class="eb-tt"><span class="eb-name"></span>' +
      '<span class="eb-status" hidden><button type="button" class="eb-save" tabindex="-1"></button>' +
      '<span class="eb-dot">·</span><span class="ne-count"></span></span></span>';
    var name = el.querySelector(".eb-name");
    name.textContent = o.name || "";
    if (o.path) name.title = o.path;
    var line = el.querySelector(".eb-status"), save = el.querySelector(".eb-save"), count = el.querySelector(".ne-count");
    var retry = null, state = "none";
    function paint() {
      var hasCount = !!count.textContent;
      line.hidden = state === "none" && !hasCount;
      line.classList.toggle("no-save", state === "none");
      save.classList.toggle("err", state === "error");
      save.tabIndex = state === "error" ? 0 : -1;
      if (state === "error") {
        save.innerHTML = ic("triangle-alert") + esc(t("ebar.retry"));
        save.title = t("cs.ne_save_err_title");
      } else if (state === "dirty" || state === "saving") {
        save.textContent = t("cs.ne_saving");
        save.title = t("cs.ne_save_title");
      } else {
        save.innerHTML = ic("check") + esc(t("cs.ne_saved"));
        save.title = t("cs.ne_save_title");
      }
    }
    save.onclick = function () { if (state === "error" && retry) retry(); };
    // The word counter writes into countEl after this returns; repaint then so the line shows.
    if (W && W.MutationObserver) new W.MutationObserver(paint).observe(count, { childList: true, characterData: true, subtree: true });
    paint();
    return {
      el: el, nameEl: name, countEl: count,
      save: function (st) { state = st || "none"; paint(); },
      onRetry: function (fn) { retry = fn; },
    };
  }

  // Rename right on the file name (no prompt()): the name turns into a box, Enter keeps it, Esc or leaving it unchanged
  // cancels. `done(newName)` is called only with a different, non-empty name.
  function renameInline(titleCtl, current, done) {
    var nameEl = titleCtl && titleCtl.nameEl;
    if (!nameEl || !nameEl.isConnected) return false;
    var box = D.createElement("input");
    box.className = "eb-rename";
    box.value = current;
    box.setAttribute("data-esc", "1");      // console.js lets a box that handles Esc keep it
    box.setAttribute("aria-label", t("cs.ne_rename_file"));
    var finished = false;
    function finish(keep) {
      if (finished) return;
      finished = true;
      var v = box.value.trim();
      if (box.parentNode) box.parentNode.replaceChild(nameEl, box);
      if (keep && v && v !== current) done(v);
    }
    box.addEventListener("keydown", function (e) {
      if (e.key === "Enter") { e.preventDefault(); finish(true); }
      else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); finish(false); }
    });
    box.addEventListener("blur", function () { finish(true); });
    nameEl.parentNode.replaceChild(box, nameEl);
    box.focus();
    // Select the name without its extension, the part people change.
    var dot = current.lastIndexOf(".");
    try { box.setSelectionRange(0, dot > 0 ? dot : current.length); } catch (e) {}
    return true;
  }

  // ------------------------------------------------------------------ format bar
  function cmdOf(id) {
    var EC = W && W.JavisEditorCmds;
    if (!EC) return null;
    for (var i = 0; i < EC.CMDS.length; i++) if (EC.CMDS[i].id === id) return EC.CMDS[i];
    return null;
  }
  function keyOf(id) {
    var EC = W && W.JavisEditorCmds, c = cmdOf(id);
    return EC && c ? EC.keyLabel(c) : "";
  }
  function labelOf(id) { var c = cmdOf(id); return c ? t(c.label) : id; }

  var BLOCK_LABEL = { P: "ebar.paragraph", H1: "ecmd.h1", H2: "ecmd.h2", H3: "ecmd.h3", BLOCKQUOTE: "ecmd.quote" };
  // The paragraph style at the caret: H1/H2/H3/BLOCKQUOTE/P, from the rendered view or the markdown line.
  function blockAt(ctx) {
    try {
      if (ctx.mode() === "wys") {
        var s = W.getSelection();
        if (!s || !s.rangeCount || !ctx.wys.contains(s.anchorNode)) return null;
        var n = s.anchorNode.nodeType === 1 ? s.anchorNode : s.anchorNode.parentElement;
        var q = n.closest("blockquote");
        if (q && ctx.wys.contains(q)) return "BLOCKQUOTE";
        var h = n.closest("h1,h2,h3");
        return h && ctx.wys.contains(h) ? h.tagName : "P";
      }
      var ta = ctx.ta, v = ta.value, ls = v.lastIndexOf("\n", ta.selectionStart - 1) + 1;
      var m = /^(#{1,3}) |^> ?/.exec(v.slice(ls, ls + 5));
      if (!m) return "P";
      return m[1] ? "H" + m[1].length : "BLOCKQUOTE";
    } catch (e) { return null; }
  }

  // Draws the format bar into `host` (the .ne-fmt row of a .md editor) and returns {micSlot, refresh}.
  //   ctx: {mode(), ta, wys, onChange} - the same context editor-cmds.js runs commands on
  //   o.onDone: what OK does on a phone (save now); the bar itself hides the keyboard
  function formatBar(host, ctx, o) {
    o = o || {};
    host.innerHTML = "";
    host.classList.add("eb-fmt");
    host.setAttribute("role", "toolbar");
    host.setAttribute("aria-label", t("ebar.format"));
    var EC = W.JavisEditorCmds;
    function run(id) {
      if (!EC) return;
      EC.run(id, ctx);
      if (ctx.onChange) ctx.onChange();
      refresh();
    }
    function item(id, extra) {
      var c = cmdOf(id);
      var it = { label: labelOf(id), key: keyOf(id), run: function () { run(id); } };
      if (c && c.btn) { if (c.btn.icon) it.icon = c.btn.icon; else it.text = c.btn.text; }
      if (extra) for (var k in extra) it[k] = extra[k];
      return it;
    }
    function dropdown(cls, inner, label, getItems, foot) {
      var b = D.createElement("button");
      b.type = "button";
      b.className = "eb-dd " + cls;
      b.innerHTML = inner + '<span class="eb-chev">' + ic(isPhone() ? "chevron-up" : "chevron-down") + "</span>";
      b.title = label;
      b.setAttribute("aria-label", label);
      b.setAttribute("aria-haspopup", "menu");
      b.setAttribute("aria-expanded", "false");
      b.addEventListener("mousedown", function (e) { e.preventDefault(); });
      b.onclick = function (e) {
        // Phone: the menu pops up over the keyboard bar, as a popup with big rows, keeping the keyboard up.
        var phone = isPhone();
        openMenu(b, getItems(), { popupOnPhone: true, up: phone, big: phone, foot: phone ? "" : foot, keyboard: e.detail === 0 });
      };
      host.appendChild(b);
      return b;
    }
    // `icon` overrides the command's own button face (bold and italic use the Lucide glyphs, like the selection bar).
    function btn(id, cls, icon) {
      var c = cmdOf(id);
      var label = labelOf(id), k = keyOf(id);
      var face = icon ? ic(icon) : (c && c.btn && c.btn.icon ? ic(c.btn.icon) : "<span>" + esc(c && c.btn ? c.btn.text : id) + "</span>");
      var b = iconButton(face, label + (k ? " (" + k + ")" : ""),
        function () { run(id); }, cls);
      b.setAttribute("aria-label", label);
      b.addEventListener("mousedown", function (e) { e.preventDefault(); });
      host.appendChild(b);
      return b;
    }
    function sep(cls) { var s = D.createElement("span"); s.className = "eb-vsep" + (cls ? " " + cls : ""); host.appendChild(s); }

    var cur = "P";
    var blockBtn = dropdown("eb-dd-block", '<span class="eb-dd-lb">' + esc(t("ebar.paragraph")) + '</span><span class="eb-dd-t">' + ic("type") + "</span>",
      t("ebar.text_style"), function () {
        var list = [];
        // Bold and italic stay as buttons on a computer; on a phone they live here (owner 30/11/2026: "in đậm in
        // nghiêng ở điện thoại cũng cho gộp luôn vào dropdown T").
        if (isPhone()) {
          list.push({ row: [
            { icon: "bold", label: labelOf("bold"), run: function () { run("bold"); } },
            { icon: "italic", label: labelOf("italic"), run: function () { run("italic"); } }] });
          list.push({ sep: true });
        }
        cur = blockAt(ctx) || cur;
        list.push(item("p", { label: t("ecmd.p"), icon: null, text: null, current: cur === "P" }));
        list.push(item("h1", { icon: null, text: null, cls: "pv-h1", current: cur === "H1" }));
        list.push(item("h2", { icon: null, text: null, cls: "pv-h2", current: cur === "H2" }));
        list.push(item("h3", { icon: null, text: null, cls: "pv-h3", current: cur === "H3" }));
        list.push(item("quote", { icon: null, text: null, cls: "pv-q", current: cur === "BLOCKQUOTE" }));
        return list;
      });
    sep("eb-desk");
    btn("bold", "eb-desk", "bold");
    btn("italic", "eb-desk", "italic");
    btn("link", "eb-link");
    sep("eb-desk");
    dropdown("eb-dd-list", ic("list"), t("ebar.list"), function () { return [item("ul"), item("ol"), item("task")]; });
    dropdown("eb-dd-ins", ic("plus") + '<span class="eb-dd-lb">' + esc(t("ebar.insert")) + "</span>", t("ebar.insert"),
      function () { return [item("image"), item("code"), item("hr")]; },
      esc(t("ebar.slash_tip_a")) + " <kbd>/</kbd> " + esc(t("ebar.slash_tip_b")));
    sep("eb-desk");
    var micSlot = D.createElement("span");
    micSlot.className = "eb-mic-slot";
    host.appendChild(micSlot);
    var tip = D.createElement("span");
    tip.className = "eb-tip eb-wide eb-desk";
    tip.innerHTML = esc(t("ebar.slash_tip_a")) + " <kbd>/</kbd> " + esc(t("ebar.slash_tip_b"));
    host.appendChild(tip);
    host.appendChild(okButton(o.onDone));

    function refresh() {
      var b = blockAt(ctx);
      if (!b) return;
      cur = b;
      var lb = blockBtn.querySelector(".eb-dd-lb");
      if (lb) lb.textContent = t(BLOCK_LABEL[b] || "ebar.paragraph");
    }
    var onSel = function () { if (host.isConnected) refresh(); else D.removeEventListener("selectionchange", onSel); };
    D.addEventListener("selectionchange", onSel);
    if (ctx.ta) ctx.ta.addEventListener("keyup", refresh);
    return { micSlot: micSlot, refresh: refresh };
  }

  // OK on the phone's keyboard bar: saves now and lets the keyboard go down.
  function okButton(onDone) {
    var ok = D.createElement("button");
    ok.type = "button";
    ok.className = "eb-ok";
    ok.textContent = t("ebar.ok");
    ok.title = t("ebar.ok_title");
    ok.addEventListener("mousedown", function (e) { e.preventDefault(); });
    ok.onclick = function () {
      closeLayer();
      try { if (D.activeElement && D.activeElement.blur) D.activeElement.blur(); } catch (e) {}
      var root = ok.closest(".eb-root");
      if (root) root.classList.remove("eb-typing");
      if (onDone) onDone();
    };
    return ok;
  }

  // ------------------------------------------------------------------ phone: format bar only while typing
  // `root` (the editor) gets eb-typing while the caret is in one of `areas`; style.css shows the format bar (or, for a
  // file without one, a bar holding only OK) at the bottom of the editor then, which body.kb-open keeps on the keyboard.
  // Returns {destroy}. For files without a format bar pass o.dockHost: a bar with OK is added to it.
  function typing(root, areas, o) {
    o = o || {};
    root.classList.add("eb-root");
    var dock = null;
    if (o.dockHost) {
      dock = D.createElement("div");
      dock.className = "eb-dock";
      dock.appendChild(okButton(o.onDone));
      o.dockHost.appendChild(dock);
    }
    var timer = 0;
    function inside(el) {
      if (!el) return false;
      for (var i = 0; i < areas.length; i++) if (areas[i] && areas[i].contains(el)) return true;
      return false;
    }
    function onIn(e) { if (inside(e.target)) { clearTimeout(timer); root.classList.add("eb-typing"); } }
    function onOut() {
      clearTimeout(timer);
      // Pressing a bar button or opening its menu moves nothing (mousedown is cancelled there), but a real blur takes a
      // moment to settle: check where focus went after it.
      timer = setTimeout(function () {
        if (inside(D.activeElement) || (layer && !layer.sheet)) return;
        root.classList.remove("eb-typing");
      }, 160);
    }
    root.addEventListener("focusin", onIn);
    root.addEventListener("focusout", onOut);
    return {
      destroy: function () {
        clearTimeout(timer);
        root.removeEventListener("focusin", onIn);
        root.removeEventListener("focusout", onOut);
        root.classList.remove("eb-typing");
        if (dock && dock.parentNode) dock.parentNode.removeChild(dock);
      },
    };
  }

  // ------------------------------------------------------------------ bar at a text selection
  // Owner 30/11/2026: "khi bôi đen text sẽ hiện một số định dạng như đậm nghiêng hay là h1 h2 p ... nhỏ ở ngay dưới chỗ
  // bôi thì sẽ rất tiện khi viết", then a picture of the one wanted ("khi bôi đen thì kiểu này nhé em"): icons for
  // bold, italic, heading 1, heading 2, quote, bulleted list, numbered list, sitting just above the selection.
  // On a phone it sits below instead: iOS and Android draw their own copy/paste menu above a selection.
  // Rendered (Edit) view only: a textarea has no selection rectangle to sit next to.
  var bubble = null, bubbleCtx = null, bubbleTimer = 0, pointerDown = false;
  var BUBBLE = [["bold", "bold"], ["italic", "italic"], ["h1", "heading-1"], ["h2", "heading-2"], ["quote", "quote"],
    ["ul", "list"], ["ol", "list-ordered"]];
  function hideBubble() { if (bubble) { bubble.hidden = true; } bubbleCtx = null; }
  function ensureBubble() {
    if (bubble) return bubble;
    bubble = D.createElement("div");
    bubble.className = "eb-bubble";
    bubble.setAttribute("role", "toolbar");
    bubble.setAttribute("aria-label", t("ebar.format"));
    bubble.hidden = true;
    BUBBLE.forEach(function (d) {
      var b = D.createElement("button");
      b.type = "button";
      b.dataset.cmd = d[0];
      b.className = "eb-bb";
      b.innerHTML = ic(d[1]);
      var lb = labelOf(d[0]), k = keyOf(d[0]);
      b.title = lb + (k ? " (" + k + ")" : "");
      b.setAttribute("aria-label", lb);
      b.addEventListener("mousedown", function (e) { e.preventDefault(); });
      b.onclick = function () {
        var ctx = bubbleCtx, EC = W.JavisEditorCmds;
        if (!ctx || !EC) return;
        EC.run(d[0], ctx);
        if (ctx.onChange) ctx.onChange();
        if (d[0] === "link") { hideBubble(); return; }
        setTimeout(showBubble, 0);   // same selection, new active states
      };
      bubble.appendChild(b);
    });
    D.body.appendChild(bubble);
    return bubble;
  }
  // Rendered views registered by the editors: {wys, ctx}. A view that left the page drops out on the next look.
  var views = [];
  function viewFor(node) {
    views = views.filter(function (v) { return v.wys.isConnected; });
    for (var i = 0; i < views.length; i++) if (views[i].wys.contains(node)) return views[i];
    return null;
  }
  function showBubble() {
    var s = W.getSelection();
    if (!s || !s.rangeCount || s.isCollapsed) { hideBubble(); return; }
    var v = viewFor(s.anchorNode);
    if (!v || !v.wys.contains(s.focusNode) || v.ctx.mode() !== "wys" || !visible(v.wys) || !String(s).trim()) { hideBubble(); return; }
    var range = s.getRangeAt(0);
    var rects = range.getClientRects();
    var r = rects.length ? rects[rects.length - 1] : range.getBoundingClientRect();
    var first = rects.length ? rects[0] : r;
    if (!r || (!r.width && !r.height)) { hideBubble(); return; }
    var b = ensureBubble();
    bubbleCtx = v.ctx;
    var block = blockAt(v.ctx);
    Array.prototype.forEach.call(b.querySelectorAll(".eb-bb"), function (x) {
      var id = x.dataset.cmd, on = false;
      try {
        if (id === "bold" || id === "italic") on = D.queryCommandState(id);
        else if (id === "h1" || id === "h2") on = block === id.toUpperCase();
        else if (id === "quote") on = block === "BLOCKQUOTE";
        else if (id === "ul") on = D.queryCommandState("insertUnorderedList");
        else if (id === "ol") on = D.queryCommandState("insertOrderedList");
      } catch (e) {}
      x.classList.toggle("on", !!on);
    });
    b.hidden = false;
    var w = b.offsetWidth, h = b.offsetHeight;
    var vw = W.innerWidth, vh = (W.visualViewport && W.visualViewport.height) || W.innerHeight;
    var bottom = Math.max(r.bottom, first.bottom), upper = Math.min(first.top, r.top);
    var top;
    if (isPhone()) {
      top = bottom + 30;                               // under the selection, clear of its handles
      if (top + h > vh - 8) top = upper - h - 10;
    } else {
      top = upper - h - 8;                             // just above, as in the owner's picture
      if (top < 8) top = bottom + 10;
    }
    var mid = (Math.min(first.left, r.left) + Math.max(first.right, r.right)) / 2;
    // Kept inside the editor's own column when it fits there, so it does not spill over the file tree or the chat.
    var box = v.wys.getBoundingClientRect();
    var lo = Math.max(8, box.left), hi = Math.min(vw - 8, box.right);
    if (hi - lo < w) { lo = 8; hi = vw - 8; }
    var left = Math.max(lo, Math.min(mid - w / 2, hi - w));
    b.style.left = Math.round(left) + "px";
    b.style.top = Math.round(Math.max(8, top)) + "px";
  }
  function scheduleBubble() {
    clearTimeout(bubbleTimer);
    if (pointerDown) return;            // still dragging the selection: wait for the release
    bubbleTimer = setTimeout(showBubble, isPhone() ? 260 : 140);
  }
  if (D) {
    D.addEventListener("selectionchange", function () { if (views.length) scheduleBubble(); });
    D.addEventListener("pointerdown", function (e) {
      if (bubble && bubble.contains(e.target)) return;
      if (e.pointerType === "mouse") pointerDown = true;
      if (bubble && !bubble.hidden) hideBubble();
    }, true);
    D.addEventListener("pointerup", function () { if (pointerDown) { pointerDown = false; if (views.length) scheduleBubble(); } }, true);
    // The text moves under a fixed bar: follow it while scrolling, drop it when the selection scrolls away.
    D.addEventListener("scroll", function () { if (bubble && !bubble.hidden) showBubble(); }, true);
    // Esc with the selection bar up drops the bar, not the whole file (the editors close on Esc).
    D.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && bubble && !bubble.hidden) { e.preventDefault(); e.stopImmediatePropagation(); hideBubble(); }
    }, true);
  }
  function selectionBar(wys, ctx) {
    if (!wys || !ctx) return;
    views = views.filter(function (v) { return v.wys !== wys && v.wys.isConnected; });
    views.push({ wys: wys, ctx: ctx });
  }

  var api = {
    isPhone: isPhone, iconButton: iconButton, menuButton: menuButton, openMenu: openMenu,
    closeMenu: closeLayer, isMenuOpen: isLayerOpen, title: title, renameInline: renameInline,
    formatBar: formatBar, typing: typing, selectionBar: selectionBar, hideSelectionBar: hideBubble,
    blockAt: blockAt, PHONE_QUERY: PHONE_QUERY,
  };
  if (W) W.JavisEditorBar = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})();
