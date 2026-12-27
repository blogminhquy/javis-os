// ============================================================
// JAVIS OS - Browser page: bookmarks
//
// The star in the address bar, the bar under the toolbar (computers, once there is a bookmark), the tiles on the start
// page, and the list with search, edit and import. Stored by server/browser_bookmarks.py; every answer of
// /browser/bookmarks* carries the whole list, so there is nothing to keep in step here.
//
// browser-panel.js makes one with window.JavisBrowserMarks(h), h being its helpers, and asks it for HTML and clicks.
// The pure helpers are exported for tests/js/test_browser_panel_extras.js.
// ============================================================
(function () {
  "use strict";

  /** What the bar shows, in order: a bookmark on its own, or a folder where its first bookmark stands. */
  function chipsOf(list) {
    var out = [], at = Object.create(null);    // a folder may be called "constructor"
    (list || []).forEach(function (b) {
      if (!b.folder) { out.push({ item: b }); return; }
      if (at[b.folder] === undefined) { at[b.folder] = out.length; out.push({ folder: b.folder, items: [] }); }
      out[at[b.folder]].items.push(b);
    });
    return out;
  }

  function fold(s) {
    return String(s || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/\u0111/g, "d");
  }

  /** The bookmarks with every typed word in the name, address or folder; accents and case do not matter. */
  function findMarks(list, q) {
    var words = fold(q).split(/\s+/).filter(Boolean);
    return (list || []).filter(function (b) {
      var hay = fold(b.title + " " + b.url + " " + b.folder);
      return words.every(function (w) { return hay.indexOf(w) >= 0; });
    });
  }

  function sameUrl(a, b) {
    var bare = function (u) { return String(u || "").replace(/#.*$/, "").replace(/\/$/, ""); };
    return !!a && bare(a) === bare(b);
  }
  function markFor(list, url) {
    return (list || []).filter(function (b) { return sameUrl(b.url, url); })[0] || null;
  }

  /** The letter on a bookmark's tile: the first letter or digit of its name. */
  function letterOf(title) { return (/[\p{L}\p{N}]/u.exec(String(title || "")) || ["?"])[0].toUpperCase(); }

  function folderNames(list) {
    var seen = Object.create(null);
    (list || []).forEach(function (b) { if (b.folder) seen[b.folder] = 1; });
    return Object.keys(seen);
  }

  var api = { chipsOf: chipsOf, findMarks: findMarks, markFor: markFor, letterOf: letterOf, folderNames: folderNames };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (typeof window === "undefined") return;

  var BAR_MOST = 40, TILES = 12, TILES_PHONE = 8, SEARCH_FROM = 9;

  window.JavisBrowserMarks = function (h) {
    var list = [], q = "", dragId = "";
    var tw = h.tw, ic = h.ic, esc = h.esc;

    function call(url, body) {
      return h.call(url, body).then(function (d) {
        if (d.bookmarks) { list = d.bookmarks; if (h.st()) redraw(); }
        if (!d.ok) h.toast(d.error || tw("brw.net_error"), { warn: true });
        return d;
      });
    }
    function redraw() {
      drawBar(); drawTiles(); h.syncToolbar();
      var p = h.st().pop;
      if (p === "marks" || p === "folder" || p === "menu") h.drawPop();
    }
    function here() {
      var u = (h.st().nav || {}).url || "";
      return /^https?:/i.test(u) ? u : "";
    }

    function tile(b) { return '<span class="bw-letter" aria-hidden="true">' + esc(letterOf(b.title)) + "</span>"; }

    // ---- the bar ----
    function drawBar() {
      var s = h.st();
      if (!s || !s.marksEl) return;
      s.marksEl.hidden = s.phone || !h.live() || !list.length;
      if (s.marksEl.hidden) return;
      h.setHtml(s.marksEl, '<div class="bw-mbar">' + chipsOf(list).slice(0, BAR_MOST).map(function (c) {
        if (c.folder) {
          return '<button type="button" class="bw-mk" data-mkfolder="' + esc(c.folder) + '" title="' + esc(c.folder) + '">' +
            ic("folder") + "<span>" + esc(c.folder) + "</span>" + ic("chevron-down") + "</button>";
        }
        return '<button type="button" class="bw-mk" draggable="true" data-mk="' + esc(c.item.id) + '" title="' +
          esc(c.item.title + "\n" + c.item.url) + '">' + tile(c.item) + "<span>" + esc(c.item.title) + "</span></button>";
      }).join("") + '</div><button type="button" class="bw-ib" data-mkact="all" title="' + esc(tw("brw.marks_all")) +
        '" aria-label="' + esc(tw("brw.marks_all")) + '">' + ic("chevron-down") + "</button>");
    }

    // ---- the start page ----
    function drawTiles() {
      var s = h.st(), box = s && s.home && s.home.querySelector(".bw-tiles");
      if (!box) return;
      var most = s.phone ? TILES_PHONE : TILES;
      box.hidden = !list.length;
      h.setHtml(box, list.slice(0, most).map(function (b) {
        return '<button type="button" class="bw-tile" data-mk="' + esc(b.id) + '" title="' + esc(b.url) + '">' + tile(b) +
          "<span>" + esc(b.title) + "</span></button>";
      }).join("") + (list.length > most ? '<button type="button" class="bw-tile" data-mkact="all"><span class="bw-letter">' +
        ic("ellipsis") + "</span><span>" + esc(tw("brw.marks_all")) + "</span></button>" : ""));
    }

    // ---- popovers ----
    function rowHtml(b) {
      return '<div class="bw-dlrow bw-mrowx"><button type="button" class="bw-mlink" data-mk="' + esc(b.id) + '">' + tile(b) +
        '<span class="bw-grow"><span class="bw-nm">' + esc(b.title) + '</span><span class="bw-url">' + esc(h.displayUrl(b.url)) +
        '</span></span></button><button type="button" class="bw-act" data-mkedit="' + esc(b.id) + '" title="' + esc(tw("brw.edit")) +
        '" aria-label="' + esc(tw("brw.edit")) + '">' + ic("pencil") + '</button><button type="button" class="bw-act" data-mkdel="' +
        esc(b.id) + '" title="' + esc(tw("brw.delete")) + '" aria-label="' + esc(tw("brw.delete")) + '">' + ic("trash-2") +
        "</button></div>";
    }
    function rowsHtml() {
      if (!list.length) return '<div class="bw-note">' + esc(tw("brw.mark_none")) + "</div>";
      var found = findMarks(list, q);
      if (!found.length) return '<div class="bw-note">' + esc(tw("brw.mark_nomatch")) + "</div>";
      var loose = found.filter(function (b) { return !b.folder; });
      return loose.map(rowHtml).join("") + folderNames(found).map(function (f) {
        return '<div class="bw-dlgrp">' + esc(f) + "</div>" +
          found.filter(function (b) { return b.folder === f; }).map(rowHtml).join("");
      }).join("");
    }
    function listHtml() {
      return '<div class="bw-h"><b>' + esc(tw("brw.marks")) + "</b>" + h.infoBtn() + '<span class="bw-sp"></span>' +
        '<button type="button" class="bw-btn bw-sm" data-mkact="import">' + ic("file-up") + esc(tw("brw.mark_import")) + "</button>" +
        '<button type="button" class="bw-ib" data-act="closepop" title="' + esc(tw("brw.close")) + '">' + ic("x") + "</button></div>" +
        h.infoBody(esc(tw("brw.mark_import_info"))) +
        (list.length >= SEARCH_FROM ? '<input class="bw-field" type="search" data-keep="mkq" data-mkq value="' + esc(q) +
          '" placeholder="' + esc(tw("brw.mark_find")) + '" aria-label="' + esc(tw("brw.mark_find")) + '">' : "") +
        '<div data-mklist>' + rowsHtml() + "</div>";
    }
    function folderHtml() {
      var f = h.st().popData.folder;
      return list.filter(function (b) { return b.folder === f; }).map(rowHtml).join("") ||
        '<div class="bw-note">' + esc(tw("brw.mark_none")) + "</div>";
    }
    function formHtml() {
      var p = h.st().popData;
      var field = function (key, name, most, extra) {
        return '<label class="bw-flabel">' + esc(tw(key)) + '<input class="bw-field" data-keep="' + name + '" data-mkf="' + name +
          '" maxlength="' + most + '" value="' + esc(p[name]) + '"' + (extra || "") + "></label>";
      };
      return h.head(p.fresh ? "brw.mark_saved" : "brw.star_edit") + field("brw.mark_name", "title", 200) +
        (p.back ? field("brw.mark_url", "url", 4000, ' inputmode="url"') : "") +
        field("brw.mark_folder", "folder", 60, ' list="bwMkFolders"') + '<datalist id="bwMkFolders">' +
        folderNames(list).map(function (f) { return '<option value="' + esc(f) + '">'; }).join("") + "</datalist>" +
        '<div class="bw-actions"><button type="button" class="bw-btn bw-danger" data-mkdel="' + esc(p.id) + '">' + ic("trash-2") +
        esc(tw("brw.delete")) + '</button><button type="button" class="bw-btn bw-pri" data-mkact="done">' + ic("check") +
        esc(tw("brw.mark_done")) + "</button></div>";
    }

    function edit(b, fresh, back) {
      h.openPop("mark", { id: b.id, title: b.title, url: b.url, folder: b.folder || "", fresh: fresh, back: back });
      var s = h.st(), first = !s.phone && s.over.querySelector('[data-mkf="title"]');
      if (first) { first.focus(); first.select(); }
    }
    /** The star: saves at once, so one press is enough; the small form that opens only renames or files it. */
    function star() {
      var s = h.st(), url = here(), old = markFor(list, url);
      if (!url) return;
      if (old) { edit(old, false, false); return; }
      call("/browser/bookmarks", { url: url, title: (s.nav || {}).title || "" }).then(function (d) {
        if (d.ok && h.st()) edit(d.item, true, false);
      });
    }
    function done() {
      var p = h.st().popData;
      call("/browser/bookmarks/update", { id: p.id, title: p.title, folder: p.folder, url: p.url }).then(function (d) {
        if (!d.ok || !h.st()) return;
        if (p.back) h.openPop("marks", {}); else h.closePop();
      });
    }
    function remove(id) {
      var i = list.findIndex(function (b) { return b.id === id; }), b = list[i], next = list[i + 1];
      if (!b) return;
      call("/browser/bookmarks/delete", { ids: [id] }).then(function (d) {
        if (!d.ok || !h.st()) return;
        if (h.st().pop === "mark") { if (h.st().popData.back) h.openPop("marks", {}); else h.closePop(); }
        h.toast(tw("brw.mark_deleted"), { action: tw("brw.undo"), run: function () {
          call("/browser/bookmarks", { url: b.url, title: b.title, folder: b.folder }).then(function (r) {
            if (r.ok && next) call("/browser/bookmarks/move", { id: r.item.id, before: next.id });
          });
        } });
      });
    }
    function open(id, aside) {
      var b = list.filter(function (x) { return x.id === id; })[0];
      if (!b) return;
      if (h.st().pop) h.closePop();
      if (aside) h.send({ type: "open", url: b.url }); else h.go(b.url);
    }
    function importFile() {
      h.pickFile(".html,.htm,text/html", function (f) {
        call("/browser/bookmarks/import", { file: f }).then(function (d) {
          if (d.ok) h.toast(tw(d.skipped ? "brw.mark_imported_skip" : "brw.mark_imported", { n: d.added, m: d.skipped }));
        });
      });
    }

    function bind() {
      var s = h.st();
      h.on(s.over, "input", function (e) {
        if (e.target.matches("[data-mkq]")) {
          q = e.target.value;
          s.over.querySelector("[data-mklist]").innerHTML = rowsHtml();
        } else if (e.target.matches("[data-mkf]") && s.popData) s.popData[e.target.dataset.mkf] = e.target.value;
      });
      h.on(s.over, "keydown", function (e) {
        if (e.key === "Enter" && !e.isComposing && e.target.matches("[data-mkf]")) { e.preventDefault(); done(); }
      });
      h.on(s.root, "auxclick", function (e) {
        var b = e.button === 1 && e.target.closest("[data-mk]");
        if (b) { e.preventDefault(); open(b.dataset.mk, true); }
      });
      // Drag along the bar: before another bookmark, or onto a folder.
      h.on(s.marksEl, "dragstart", function (e) {
        var b = e.target.closest("[data-mk]");
        dragId = b ? b.dataset.mk : "";
        if (b) { e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", b.dataset.mk); }
      });
      h.on(s.marksEl, "dragover", function (e) {
        var to = dragId && e.target.closest(".bw-mk");
        s.marksEl.querySelectorAll(".bw-drop").forEach(function (x) { if (x !== to) x.classList.remove("bw-drop"); });
        if (to) { e.preventDefault(); to.classList.add("bw-drop"); }
      });
      h.on(s.marksEl, "dragend", function () { dragId = ""; s.marksEl.querySelectorAll(".bw-drop").forEach(function (x) { x.classList.remove("bw-drop"); }); });
      h.on(s.marksEl, "drop", function (e) {
        var to = dragId && e.target.closest(".bw-mk"), id = dragId;
        dragId = "";
        if (!to) return;
        e.preventDefault();
        if (to.dataset.mkfolder) call("/browser/bookmarks/update", { id: id, folder: to.dataset.mkfolder });
        else if (to.dataset.mk !== id) call("/browser/bookmarks/move", { id: id, before: to.dataset.mk });
      });
      h.call("/browser/bookmarks").then(function (d) { if (d.ok && h.st() === s) { list = d.bookmarks; redraw(); } });
    }

    function click(t, e) {
      var a = t.closest("[data-mk], [data-mkfolder], [data-mkedit], [data-mkdel], [data-mkact]");
      if (!a) return false;
      var d = a.dataset;
      if (d.mk) open(d.mk, e.ctrlKey || e.metaKey);
      else if (d.mkfolder) h.openPop("folder", { folder: d.mkfolder, at: a });
      else if (d.mkedit) edit(list.filter(function (b) { return b.id === d.mkedit; })[0], false, true);
      else if (d.mkdel) remove(d.mkdel);
      else if (d.mkact === "star") star();
      else if (d.mkact === "all") { q = ""; h.openPop("marks"); }
      else if (d.mkact === "import") importFile();
      else if (d.mkact === "done") done();
      return true;
    }

    return {
      bind: bind, click: click, drawBar: drawBar, drawTiles: drawTiles, here: here,
      saved: function () { return !!markFor(list, here()); },
      count: function () { return list.length; },
      html: function (pop) {
        return pop === "marks" ? listHtml() : pop === "folder" ? folderHtml() : pop === "mark" ? formHtml() : "";
      },
    };
  };
})();
