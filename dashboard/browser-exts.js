// ============================================================
// JAVIS OS - Browser page: extensions
//
// The puzzle button and its list (on, off, settings, update, remove), installing from a Chrome Web Store link or a file
// after the owner has read what the extension can do, downloading the full Chromium extensions need, and an
// extension's popup, shown as a picture with its own clicks and keys. The server side is server/browser_extensions.py,
// browser_ext_host.py and the /browser/extensions* endpoints, whose answers all carry the whole list.
//
// browser-panel.js makes one with window.JavisBrowserExts(h). The pure helpers are exported for
// tests/js/test_browser_panel_extras.js.
// ============================================================
(function () {
  "use strict";

  var STORE = "https://chromewebstore.google.com/";

  /** The extension a Chrome Web Store page is about, "" on any other page. */
  function storeId(url) {
    var m = /^https:\/\/(?:chromewebstore\.google\.com|chrome\.google\.com\/webstore)\/detail\/(?:[^/?#]+\/)?([a-p]{32})(?:[/?#]|$)/.exec(String(url || ""));
    return m ? m[1] : "";
  }

  /** How large a popup is drawn: its own size, smaller when the screen is. */
  function popupScale(fw, fh, w, h) {
    return Math.max(0.2, Math.min(1, (fw || 1) / (w || 1), (fh || 1) / (h || 1)));
  }

  var api = { storeId: storeId, popupScale: popupScale };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (typeof window === "undefined") return;

  var TOOL = "browser_full", POLL_MS = 2000, PINNED = 4;

  window.JavisBrowserExts = function (h) {
    var tw = h.tw, ic = h.ic, esc = h.esc;
    var D = null;                   // the last answer: {extensions, full, error, running, ready}
    var ask = null;                 // what waits for the owner's yes (the server's `pending`)
    var busy = "";                  // "prepare" | "install" | the id of the extension being changed
    var note = "";                  // why the last step was refused, shown in the list
    var open = "", confirming = ""; // the row that is unfolded, the row that asks "remove?"
    var link = "", wanted = "";     // the pasted link, and the one that waits for the full Chromium
    var tool = null, polling = 0;
    var P = null;                   // the popup on screen: {id, ext, w, h, canvas, ...}

    function take(d) {
      if (d.extensions) D = d;
      if (!h.st()) return;
      h.syncToolbar(); h.drawFx();
      if (h.st().pop === "ext" || h.st().pop === "menu") h.drawPop();
    }
    function load() { return h.call("/browser/extensions").then(function (d) { take(d); if (D && !D.full) checkTool(); return d; }); }
    function byId(id) { return ((D && D.extensions) || []).filter(function (x) { return x.id === id; })[0] || null; }
    function iconHtml(x) { return x && x.icon ? '<img src="' + esc(x.icon) + '" alt="">' : ic("puzzle"); }
    function redraw() { if (h.st() && h.st().pop === "ext") h.drawPop(); }

    /** One request to the server; the list is redrawn with its answer, a refusal shows in the list. */
    function run(what, url, body) {
      if (busy) return Promise.resolve({ ok: false });
      busy = what; note = ""; redraw();
      return h.call(url, body).then(function (d) {
        busy = "";
        if (!d.ok) note = d.error || tw("brw.net_error");
        take(d);
        redraw();
        if (!d.ok && h.st() && h.st().pop !== "ext") h.toast(note, { warn: true });
        return d;
      });
    }

    // ---- installing ----
    function prepare(ref) {
      if (!ref) return;
      if (D && !D.full) { wanted = ref; redraw(); return; }
      run("prepare", "/browser/extensions/prepare", { ref: ref }).then(asked);
    }
    function asked(d) { if (d.ok && d.pending) { ask = d.pending; link = ""; if (h.st() && h.st().pop !== "ext") h.openPop("ext"); redraw(); } }
    function install() {
      var p = ask, restarts = D && D.running && !D.ready;
      run("install", "/browser/extensions/install", { token: p.token }).then(function (d) {
        ask = null; redraw();
        if (d.ok) installed(p.name, p.installed_version ? "brw.ext_updated" : "brw.ext_installed", restarts);
      });
    }
    /** Pages that were open before run without it until they load again. */
    function installed(name, key, restarted) {
      var s = h.st(), page = s && /^https?:/.test((s.nav || {}).url || "") && !restarted;
      if (!s) return;
      h.toast(tw(key, { name: name }), page ? { action: tw("brw.ext_reload"), run: function () { h.send({ type: "reload" }); } } : {});
    }
    function update(x) {
      run(x.id, "/browser/extensions/update", { id: x.id }).then(function (d) {
        if (d.current) h.toast(tw("brw.ext_current"));
        else if (d.pending) asked(d);
        else if (d.installed) installed(x.name, "brw.ext_updated", false);
      });
    }

    // ---- the full Chromium ----
    function checkTool() {
      clearTimeout(polling);
      h.call("/tools/optional").then(function (d) {
        var was = tool && tool.trang_thai;
        tool = (d.tools || []).filter(function (x) { return x.id === TOOL; })[0] || null;
        if (!h.st()) return;
        if (tool && tool.trang_thai === "dang_cai") polling = setTimeout(checkTool, POLL_MS);
        else if (tool && tool.trang_thai === "san_sang" && was === "dang_cai") {
          load().then(function () { var ref = wanted; wanted = ""; if (ref) prepare(ref); });
        }
        redraw();
      });
    }
    function getFull() {
      tool = { trang_thai: "dang_cai", tien_do: "" };
      redraw();
      h.call("/tools/optional/install", { id: TOOL }).then(function (d) {
        if (!d.ok) { tool = { trang_thai: "chua_cai", loi: d.error || tw("brw.net_error") }; redraw(); return; }
        polling = setTimeout(checkTool, POLL_MS);
      });
    }
    function fullHtml() {
      var on = tool && tool.trang_thai === "dang_cai";
      return '<div class="bw-sum"><b>' + esc(tw("brw.ext_need_full")) + "</b><small>" +
        esc(on ? tool.tien_do || tw("brw.ext_getting") : tw("brw.ext_need_full_sub")) + "</small>" +
        (tool && tool.loi ? '<div class="bw-risk">' + ic("triangle-alert") + "<span>" + esc(tool.loi) + "</span></div>" : "") +
        '<button type="button" class="bw-btn bw-pri" data-ex="full"' + (on ? " disabled" : "") + ">" +
        ic(on ? "loader-circle" : "download", on ? { cls: "bw-spin" } : undefined) +
        esc(tw(on ? "brw.ext_getting" : "brw.ext_get_full")) + "</button></div>";
    }

    // ---- the list ----
    function askHtml() {
      var up = !!ask.installed_version, restarts = D && D.running && !D.ready;
      return '<div class="bw-h"><span class="bw-exic">' + iconHtml(ask) + "</span><b>" +
        esc(tw(up ? "brw.ext_ask_update" : "brw.ext_ask", { name: ask.name })) + "</b></div>" +
        (ask.description ? '<div class="bw-note">' + esc(ask.description) + "</div>" : "") +
        '<div class="bw-flabel">' + esc(tw(ask.powers.length ? "brw.ext_can" : "brw.ext_can_nothing")) + "</div>" + powersHtml(ask) +
        '<div class="bw-risk">' + ic("triangle-alert") + "<span>" + esc(tw("brw.ext_risk")) +
        (restarts ? " " + esc(tw("brw.ext_restart")) : "") + "</span></div>" +
        '<div class="bw-actions"><button type="button" class="bw-btn" data-ex="no"' + (busy ? " disabled" : "") + ">" +
        esc(tw("brw.cancel")) + '</button><button type="button" class="bw-btn bw-pri" data-ex="yes"' + (busy ? " disabled" : "") + ">" +
        ic(busy ? "loader-circle" : "check", busy ? { cls: "bw-spin" } : undefined) +
        esc(tw(busy ? "brw.ext_installing" : up ? "brw.ext_update" : "brw.ext_install")) + "</button></div>";
    }
    function powersHtml(x) {
      return x.powers.length ? '<ul class="bw-powers">' + x.powers.map(function (p) {
        return '<li class="' + (p.heavy ? "bw-heavy" : "") + '">' + ic(p.heavy ? "triangle-alert" : "check") + "<span>" + esc(p.text) + "</span></li>";
      }).join("") + "</ul>" : "";
    }
    function rowHtml(x) {
      var on = x.enabled && !x.error, unfolded = open === x.id, wait = busy === x.id;
      var h1 = '<div class="bw-dlrow bw-mrowx"><button type="button" class="bw-mlink" data-exrun="' + esc(x.id) + '"' +
        (on && x.action && h.live() ? ' title="' + esc(tw("brw.ext_open", { name: x.name })) + '"' : " disabled") + '><span class="bw-exic">' +
        iconHtml(x) + '</span><span class="bw-grow"><span class="bw-nm">' + esc(x.name) + '</span><span class="' +
        (x.error ? "bw-bad" : "bw-url") + '">' + esc(x.error || tw("brw.ext_v", { v: x.version })) + "</span></span></button>" +
        '<button type="button" class="bw-sw' + (x.enabled ? " bw-on" : "") + '" data-exsw="' + esc(x.id) + '" role="switch" aria-checked="' +
        x.enabled + '" aria-label="' + esc(x.name) + '"' + (busy ? " disabled" : "") + "></button>" +
        '<button type="button" class="bw-act bw-unfold' + (unfolded ? " bw-open" : "") + '" data-exfold="' + esc(x.id) + '" title="' +
        esc(tw("brw.ext_details")) + '" aria-expanded="' + unfolded + '" aria-label="' + esc(tw("brw.ext_details")) + '">' +
        ic("chevron-down") + "</button></div>";
      if (!unfolded) return h1;
      h1 += '<div class="bw-exmore">' + (x.description ? '<div class="bw-note">' + esc(x.description) + "</div>" : "") + powersHtml(x);
      if (confirming === x.id) {
        return h1 + '<div class="bw-confirm"><span class="bw-grow">' + esc(tw("brw.ext_remove_q")) +
          '</span><button type="button" class="bw-btn bw-sm" data-ex="keep">' + esc(tw("brw.keep")) + "</button>" +
          '<button type="button" class="bw-btn bw-sm bw-danger" data-exgone="' + esc(x.id) + '">' + esc(tw("brw.ext_remove")) + "</button></div></div>";
      }
      var b = function (attr, icon, key, off) {
        return '<button type="button" class="bw-btn bw-sm" ' + attr + '="' + esc(x.id) + '"' + (busy || off ? " disabled" : "") + ">" +
          ic(wait && attr === "data-exup" ? "loader-circle" : icon, wait && attr === "data-exup" ? { cls: "bw-spin" } : undefined) +
          esc(tw(key)) + "</button>";
      };
      return h1 + '<div class="bw-chips">' + (x.options ? b("data-exopt", "settings", "brw.ext_options", !on || !h.live()) : "") +
        (x.source === "store" ? b("data-exup", "refresh-cw", "brw.ext_update") : "") + b("data-exrm", "trash-2", "brw.ext_remove") + "</div></div>";
    }
    function html() {
      if (ask) return askHtml();
      var out = '<div class="bw-h"><b>' + esc(tw("brw.ext")) + "</b>" + h.infoBtn() + '<span class="bw-sp"></span>' +
        '<button type="button" class="bw-ib" data-act="closepop" title="' + esc(tw("brw.close")) + '">' + ic("x") + "</button></div>" +
        h.infoBody(esc(tw("brw.ext_info")));
      if (!D) return out + '<div class="bw-note">' + esc(tw("common.loading")) + "</div>";
      if (D.error) out += '<div class="bw-risk">' + ic("triangle-alert") + "<span>" + esc(D.error) + "</span></div>";
      out += D.extensions.map(rowHtml).join("");
      if (note) out += '<div class="bw-risk">' + ic("triangle-alert") + "<span>" + esc(note) + "</span></div>";
      if (!D.full) return out + fullHtml();
      if (busy === "prepare") return out + '<div class="bw-note bw-waitline">' + ic("loader-circle", { cls: "bw-spin" }) + esc(tw("brw.ext_checking")) + "</div>";
      if (offered()) {
        out += '<button type="button" class="bw-btn bw-pri bw-wide" data-ex="offer">' + ic("puzzle") + esc(tw("brw.ext_offer")) + "</button>";
      }
      return out + '<div class="bw-foot"><form class="bw-exadd" data-exform><input class="bw-field" data-keep="exlink" data-exlink value="' +
        esc(link) + '" autocapitalize="off" autocomplete="off" spellcheck="false" enterkeyhint="go" placeholder="' + esc(tw("brw.ext_ph")) +
        '" aria-label="' + esc(tw("brw.ext_ph")) + '"><button type="submit" class="bw-btn">' + ic("plus") + esc(tw("brw.ext_add")) + "</button></form>" +
        '<div class="bw-chips"><button type="button" class="bw-btn bw-sm" data-ex="store">' + ic("external-link") + esc(tw("brw.ext_store")) +
        '</button><button type="button" class="bw-btn bw-sm" data-ex="file">' + ic("file-up") + esc(tw("brw.ext_file")) + "</button></div></div>";
    }
    /** The extension of the Chrome Web Store page on screen, when it is not installed yet. The page's own "Add to
     *  Chrome" button cannot install into this browser, so this one stands in for it. */
    function offered() {
      var id = h.live() && storeId((h.st().nav || {}).url);
      return id && !byId(id) ? id : "";
    }
    function press(id) {
      var x = byId(id);
      if (!x || !x.action || !h.live()) return;
      if (h.st().pop) h.closePop();
      h.send({ type: "extension_press", id: id });
    }

    function click(t) {
      var a = t.closest("[data-ex], [data-exrun], [data-exsw], [data-exfold], [data-exopt], [data-exup], [data-exrm], [data-exgone]");
      if (!a) return false;
      if (a.disabled) return true;
      var d = a.dataset;
      if (d.exrun) press(d.exrun);
      else if (d.exsw) run(d.exsw, "/browser/extensions/enable", { id: d.exsw, on: !byId(d.exsw).enabled });
      else if (d.exfold) { open = open === d.exfold ? "" : d.exfold; confirming = ""; redraw(); }
      else if (d.exopt) run(d.exopt, "/browser/extensions/options", { id: d.exopt }).then(function (r) { if (r.ok && h.st()) h.closePop(); });
      else if (d.exup) update(byId(d.exup));
      else if (d.exrm) { confirming = d.exrm; redraw(); }
      else if (d.exgone) { confirming = ""; run(d.exgone, "/browser/extensions/remove", { id: d.exgone }); }
      else if (d.ex === "keep") { confirming = ""; redraw(); }
      else if (d.ex === "full") getFull();
      else if (d.ex === "store") { h.closePop(); h.go(STORE); }
      else if (d.ex === "file") h.pickFile(".crx,.zip", function (f) { run("prepare", "/browser/extensions/prepare-file", { file: f }).then(asked); });
      else if (d.ex === "offer") { var ref = h.st().nav.url; if (h.st().pop !== "ext") h.openPop("ext"); prepare(ref); }
      else if (d.ex === "no") { ask = null; redraw(); }
      else if (d.ex === "yes") install();
      else if (d.ex === "popclose") closePopup();
      else if (d.ex === "popkeys") h.focusSink(true);
      return true;
    }

    function bind() {
      var s = h.st();
      h.on(s.over, "input", function (e) { if (e.target.matches("[data-exlink]")) link = e.target.value; });
      h.on(s.over, "submit", function (e) {
        if (!e.target.matches("[data-exform]")) return;
        e.preventDefault();
        prepare(link.trim());
      });
      s.cleanup.push(function () { clearTimeout(polling); P = null; });
      load();
    }

    // ---- an extension's popup ----
    function opened(m) {
      gone();
      var s = h.st(), x = byId(m.ext) || {}, el = document.createElement("div");
      el.className = "bw-extpop";
      el.innerHTML = '<div class="bw-scrim' + (s.phone ? "" : " bw-clear") + '" data-ex="popclose"></div><div class="bw-extbox" role="dialog" aria-label="' +
        esc(x.name || "") + '"><div class="bw-exthead"><span class="bw-exic">' + iconHtml(x) + "</span><b>" + esc(x.name || "") + "</b>" +
        (s.phone ? '<button type="button" class="bw-ib" data-ex="popkeys" title="' + esc(tw("brw.keyboard")) + '">' + ic("keyboard") + "</button>" : "") +
        '<button type="button" class="bw-ib" data-ex="popclose" title="' + esc(tw("brw.close")) + '">' + ic("x") + "</button></div>" +
        '<div class="bw-note bw-waitline">' + ic("loader-circle", { cls: "bw-spin" }) + esc(tw("common.loading")) + "</div><canvas hidden></canvas></div>";
      s.root.appendChild(el);
      P = { id: m.id, el: el, canvas: el.querySelector("canvas"), w: 0, h: 0 };
      P.ctx = P.canvas.getContext("2d", { alpha: false });
      s.typeTo = "popup";
      bindPopup(P);
      if (!s.phone) h.focusSink(true);
    }
    function gone(id) {
      if (!P || (id && P.id !== id)) return;
      P.el.remove(); P = null;
      if (h.st()) h.st().typeTo = "";
    }
    function closePopup() { if (P) { h.send({ type: "popup_close" }); gone(); } }
    function frame(f) {
      var p = P, ack = function () { if (h.st()) h.send({ type: "ack", popup: f.head.popup, seq: f.head.seq }); };
      if (!p || p.id !== f.head.popup || !window.createImageBitmap) { ack(); return; }
      createImageBitmap(new Blob([f.jpeg], { type: "image/jpeg" })).then(function (bmp) {
        if (P === p) {
          if (p.canvas.width !== bmp.width || p.canvas.height !== bmp.height) { p.canvas.width = bmp.width; p.canvas.height = bmp.height; }
          p.ctx.drawImage(bmp, 0, 0);
          if (p.canvas.hidden) { p.canvas.hidden = false; p.el.querySelector(".bw-waitline").remove(); }
          if (p.w !== f.head.w || p.h !== f.head.h) { p.w = f.head.w; p.h = f.head.h; place(); }
        }
        if (bmp.close) bmp.close();
        ack();
      }, ack);
    }
    function place() {
      if (!P || !P.w) return;
      var s = h.st(), k = popupScale(s.root.clientWidth - 26, s.root.clientHeight - (s.phone ? 90 : s.tb.offsetHeight + 70), P.w, P.h);
      P.canvas.style.width = Math.round(P.w * k) + "px";
      P.canvas.style.height = Math.round(P.h * k) + "px";
    }
    function bindPopup(p) {
      var c = p.canvas, down = null, T = null;
      var at = function (x, y) { return h.toPage(x, y, c.getBoundingClientRect(), p.w, p.h); };
      var mouse = function (kind, e, q, more) {
        return Object.assign({ type: "mouse", to: "popup", kind: kind, x: q.x, y: q.y, button: e.button === 2 ? "right" : "left",
          clicks: e.detail || 1, mods: h.modsOf(e) }, more);
      };
      c.addEventListener("mousedown", function (e) {
        e.preventDefault();
        h.st().typeTo = "popup"; h.focusSink(true);
        down = at(e.clientX, e.clientY);
        if (down) h.send(mouse("down", e, down));
      });
      h.on(window, "mouseup", function (e) {
        if (P !== p || !down) return;
        h.send(mouse("up", e, at(e.clientX, e.clientY) || down));
        down = null;
      });
      c.addEventListener("mousemove", function (e) {
        var q = at(e.clientX, e.clientY);
        if (q) h.soft(mouse("move", e, q, { pressed: e.buttons > 0, clicks: 0 }));
      });
      c.addEventListener("contextmenu", function (e) { e.preventDefault(); });
      c.addEventListener("wheel", function (e) {
        e.preventDefault();
        var q = at(e.clientX, e.clientY), k = e.deltaMode === 1 ? 40 : e.deltaMode === 2 ? p.h : 1;
        if (q) h.soft({ type: "wheel", to: "popup", x: q.x, y: q.y, dx: e.deltaX * k, dy: e.deltaY * k, mods: h.modsOf(e) });
      }, { passive: false });
      // A finger: a tap clicks, a drag scrolls.
      c.addEventListener("touchstart", function (e) {
        e.preventDefault();
        T = { x: e.touches[0].clientX, y: e.touches[0].clientY, far: 0 };
      }, { passive: false });
      c.addEventListener("touchmove", function (e) {
        e.preventDefault();
        if (!T) return;
        var x = e.touches[0].clientX, y = e.touches[0].clientY, q = at(x, y);
        T.far += Math.abs(x - T.x) + Math.abs(y - T.y);
        if (q && T.far > 8) h.soft({ type: "wheel", to: "popup", x: q.x, y: q.y, dx: T.x - x, dy: T.y - y, mods: 0 });
        T.x = x; T.y = y;
      }, { passive: false });
      c.addEventListener("touchend", function (e) {
        e.preventDefault();
        var q = T && T.far <= 8 && at(T.x, T.y);
        T = null;
        if (!q) return;
        h.st().typeTo = "popup";
        ["down", "up"].forEach(function (kind) { h.send(mouse(kind, { button: 0 }, q)); });
      }, { passive: false });
    }

    return {
      bind: bind, click: click, load: load, frame: frame, opened: opened, gone: gone, place: place, closePopup: closePopup,
      popupOpen: function () { return !!P; },
      count: function () { return D ? D.extensions.length : 0; },
      html: html,
      /** Toolbar buttons of the extensions that do something when pressed. */
      pinned: function () {
        return ((D && D.ready && D.extensions) || []).filter(function (x) { return x.enabled && !x.error && x.action; }).slice(0, PINNED)
          .map(function (x) {
            return '<button type="button" class="bw-ib bw-pin" data-exrun="' + esc(x.id) + '" title="' + esc(x.name) + '" aria-label="' +
              esc(x.name) + '">' + iconHtml(x) + "</button>";
          }).join("");
      },
      offerHtml: function () {
        return offered() && !ask ? '<button type="button" class="bw-offer bw-btn bw-pri" data-ex="offer">' + ic("puzzle") +
          esc(tw("brw.ext_offer")) + "</button>" : "";
      },
    };
  };
})();
