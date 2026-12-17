/* reorder-dialog.js - one "Reorder" box for every list the owner can order by hand (0.454.0).

   Owner, 04/11/2026: "sắp xếp thứ tự Project kéo thả như Brain ... các tag và các project hoặc ghim và cả đoạn chat".
   The brain picker already had a Reorder mode (brain-picker.js): drag the handle, or the up / down arrows, then Done.
   This box is that same mode for the other lists, so they all move the same way:
     - projects of the chat panel (sessions-ui.js, POST /projects/order),
     - pinned chats (sessions-ui.js, POST /sessions/pin-order),
     - tags of the Partners page and of the Teams page (workspace.js, teams.js, POST /ui/order).
   JavisReorder.open({title, hint, items: [{id, label, icon}], save(ids) -> Promise<"" | error text>}).
   D7 (2026-12-17): the menu order of an account opens it with groups (see open() below).
   JavisReorder.rank(scope, key) and sortTags(list, scope, keyOf, nameOf) read the saved tag orders (GET /ui/order,
   loaded once and kept fresh after every save). Pure helpers are exported for node tests. No em dash here. */
(function (root) {
  "use strict";

  // ---- pure helpers (node-testable) ----
  function moveItem(list, from, to) {
    var a = list.slice();
    if (from < 0 || from >= a.length) return a;
    to = Math.max(0, Math.min(a.length - 1, to));
    var it = a.splice(from, 1)[0];
    a.splice(to, 0, it);
    return a;
  }
  // `list` sorted by the saved `order` (array of keys): ordered keys first, in that order; the rest after, by `nameOf`.
  function sortBy(list, order, keyOf, nameOf) {
    var pos = {};
    (order || []).forEach(function (k, i) { if (!Object.prototype.hasOwnProperty.call(pos, k)) pos[k] = i; });
    return (list || []).slice().sort(function (a, b) {
      var ka = keyOf(a), kb = keyOf(b);
      var ha = Object.prototype.hasOwnProperty.call(pos, ka), hb = Object.prototype.hasOwnProperty.call(pos, kb);
      if (ha && hb) return pos[ka] - pos[kb];
      if (ha !== hb) return ha ? -1 : 1;
      return String(nameOf(a)).localeCompare(String(nameOf(b)), "vi");
    });
  }
  function sameOrder(a, b) {
    return (a || []).length === (b || []).length && (a || []).every(function (x, i) { return x === b[i]; });
  }

  function cloneGroups(gs) {
    return (gs || []).map(function (g) { return { id: g.id, label: g.label, icon: g.icon, items: (g.items || []).slice() }; });
  }
  function flatIds(gs) {
    return (gs || []).reduce(function (all, g) { return all.concat(g.items.map(function (x) { return x.id; })); }, []);
  }

  var orders = {};
  function rank(scope, key) {
    var o = orders[scope] || [];
    var i = o.indexOf(key);
    return i < 0 ? null : i;
  }
  function sortTags(list, scope, keyOf, nameOf) { return sortBy(list, orders[scope] || [], keyOf, nameOf); }

  var api = { moveItem: moveItem, sortBy: sortBy, sameOrder: sameOrder, rank: rank, sortTags: sortTags, flatIds: flatIds,
    _setOrders: function (o) { orders = o || {}; } };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (!root || typeof document === "undefined") return;
  root.JavisReorder = api;

  function t(key, vars) { try { return root.t ? root.t(key, vars) : key; } catch (e) { return key; } }
  function icon(name) { try { return root.ic ? root.ic(name) : ""; } catch (e) { return ""; } }
  function esc(s) {
    return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  // Saved tag orders. Loaded once at start; pages that sort tags redraw when they change.
  function loadOrders() {
    return fetch("/ui/order", { credentials: "same-origin" })
      .then(function (r) { return r.json().catch(function () { return {}; }); })
      .then(function (d) {
        if (d && d.orders) { orders = d.orders; announce(); }
      }).catch(function () {});
  }
  function announce() { try { root.dispatchEvent(new CustomEvent("javis:order-changed", { detail: { orders: orders } })); } catch (e) {} }
  api.load = loadOrders;
  // Save one tag list's order: (scope, keys) -> Promise<"" | error>.
  api.saveTags = function (scope, keys) {
    return post("/ui/order", { scope: scope, order: JSON.stringify(keys) }).then(function (res) {
      if (res.ok) { orders[scope] = (res.d && res.d.order) || keys; announce(); return ""; }
      return (res.d && res.d.error) || t("reorder.save_err");
    });
  };
  function post(url, body) {
    var fd = new FormData();
    Object.keys(body).forEach(function (k) { fd.append(k, body[k]); });
    return fetch(url, { method: "POST", body: fd, credentials: "same-origin" })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (d) { return { ok: r.ok && d && d.ok, d: d }; }); })
      .catch(function () { return { ok: false, d: { error: t("reorder.save_err") } }; });
  }
  api.post = post;

  // Drag one ".bp-row" of `list` by its ".bp-grip": the row follows the pointer, the others make room by their midpoint.
  // `onDrop(from, to)` runs when it lands somewhere else, then `after()` (redraw). Shared with the mascot menu card
  // (pet-menu.js), so every hand-ordered list in the app moves the same way.
  function dragRow(e, list, onDrop, after) {
    var grip = e.target.closest && e.target.closest(".bp-grip");
    if (!grip || !list.contains(grip)) return false;
    var r = grip.closest(".bp-row");
    e.preventDefault();
    var rows = Array.prototype.slice.call(list.querySelectorAll(".bp-row"));
    var from = rows.indexOf(r), to = from, startY = e.clientY;
    var mids = rows.map(function (x) { var b = x.getBoundingClientRect(); return b.top + b.height / 2; });
    var h = r.getBoundingClientRect().height;
    r.classList.add("dragging");
    try { grip.setPointerCapture(e.pointerId); } catch (er) {}
    function move(ev) {
      var dy = ev.clientY - startY;
      r.style.transform = "translateY(" + dy + "px)";
      var y = mids[from] + dy;
      to = from;
      for (var k = 0; k < mids.length; k++) { if (k < from && y < mids[k]) { to = k; break; } }
      for (var j = mids.length - 1; j > from; j--) { if (y > mids[j]) { to = j; break; } }
      rows.forEach(function (x, k) {
        if (x === r) return;
        var shift = 0;
        if (from < to && k > from && k <= to) shift = -h;
        if (from > to && k < from && k >= to) shift = h;
        x.style.transform = shift ? "translateY(" + shift + "px)" : "";
      });
    }
    function up() {
      grip.removeEventListener("pointermove", move);
      grip.removeEventListener("pointerup", up);
      grip.removeEventListener("pointercancel", up);
      rows.forEach(function (x) { x.style.transform = ""; });
      r.classList.remove("dragging");
      if (to !== from && onDrop) onDrop(from, to);
      if (after) after();
    }
    grip.addEventListener("pointermove", move);
    grip.addEventListener("pointerup", up);
    grip.addEventListener("pointercancel", up);
    return true;
  }
  api.dragRow = dragRow;

  // ---- the box ----
  // D7 (2026-12-17): `groups` instead of `items` orders inside each group (a row never leaves its group; the groups
  // keep their order): o.groups [{id, label, icon, items}], o.fixed [{label, icon}] rows locked on top under
  // o.fixedLabel, o.defaults (same shape as groups) adds a "Back to the default order" link, o.info (HTML) goes behind
  // the (i) of the head. save(ids, groups) gets every id in order, and the groups as they are.

  function open(o) {
    close();
    var grouped = Array.isArray(o.groups);
    var work = grouped ? cloneGroups(o.groups) : [{ id: "", items: (o.items || []).slice() }];
    var start = flatIds(work), saving = false;
    var J = root.JavisInfo;
    var m = document.createElement("div");
    m.id = "reorderBox";
    m.className = "mp-overlay open" + (grouped ? " ro-sheet" : "");
    m.innerHTML = '<div class="mp-box ro-box' + (grouped ? " ro-grouped" : "") + '" role="dialog" aria-modal="true" aria-label="' + esc(o.title) + '">' +
      '<div class="mp-head"><div class="mp-title">' + esc(o.title) + "</div>" +
      (grouped && o.info && J ? J.btn(t("info.more")) : "") +
      '<button class="mp-x" type="button" data-ro-x="1" aria-label="' + esc(t("reorder.cancel")) + '">' + (grouped ? icon("x") : "×") + "</button></div>" +
      (grouped && o.info && J ? J.body(o.info) : "") +
      (grouped ? "" : '<div class="ro-hint">' + esc(o.hint || t("reorder.hint")) + "</div>") +
      '<div class="bp-list ro-list"></div><div class="ro-err" role="status" hidden></div>' +
      (grouped
        ? '<div class="ro-foot ro-foot-g"><button type="button" class="ro-save" data-ro-done="1">' + esc(t("reorder.save")) + "</button>" +
          (o.defaults ? '<button type="button" class="ro-reset" data-ro-reset="1">' + icon("undo-2") + "<span>" + esc(t("reorder.reset")) + "</span></button>" : "") + "</div>"
        : '<div class="ro-foot"><button type="button" class="ws-btn" data-ro-x="1">' + esc(t("reorder.cancel")) + "</button>" +
          '<button type="button" class="ws-btn primary" data-ro-done="1">' + esc(t("reorder.done")) + "</button></div>") + "</div>";
    document.body.appendChild(m);
    var list = m.querySelector(".ro-list"), err = m.querySelector(".ro-err"), done = m.querySelector("[data-ro-done]");

    function row(x, g, i, n) {
      return '<div class="bp-row bp-move" data-g="' + g + '" data-i="' + i + '">' +
        '<span class="bp-grip" title="' + esc(t("reorder.drag")) + '">' + icon("arrow-up-down") + "</span>" +
        (x.icon ? '<span class="ro-ic">' + icon(x.icon) + "</span>" : "") +
        '<span class="bp-name"><span class="bp-label">' + esc(x.label) + "</span></span>" +
        '<button type="button" class="bp-arrow" data-move="-1" aria-label="' + esc(t("reorder.up") + ": " + x.label) + '"' + (i === 0 ? " disabled" : "") + ">" + icon("arrow-up") + "</button>" +
        '<button type="button" class="bp-arrow" data-move="1" aria-label="' + esc(t("reorder.down") + ": " + x.label) + '"' + (i === n - 1 ? " disabled" : "") + ">" + icon("arrow-down") + "</button></div>";
    }
    function head(label, ic, count) {
      return '<div class="ro-g">' + (ic ? icon(ic) : "") + "<span>" + esc(label) + "</span>" +
        (count != null ? '<span class="ro-g-n">' + count + "</span>" : "") + "</div>";
    }
    function draw() {
      if (!grouped) {
        list.innerHTML = work[0].items.map(function (x, i) { return row(x, 0, i, work[0].items.length); }).join("");
        return;
      }
      var html = "";
      if (o.fixed && o.fixed.length) {
        html += head(o.fixedLabel || "", "", null) + o.fixed.map(function (x) {
          return '<div class="bp-row ro-fixed"><span class="ro-pad"></span>' + (x.icon ? '<span class="ro-ic">' + icon(x.icon) + "</span>" : "") +
            '<span class="bp-name"><span class="bp-label">' + esc(x.label) + '</span></span><span class="ro-lock" title="' +
            esc(t("reorder.locked")) + '" aria-label="' + esc(t("reorder.locked")) + '" role="img">' + icon("lock") + "</span></div>";
        }).join("");
      }
      work.forEach(function (g, k) {
        html += head(g.label, g.icon, g.items.length) + '<div class="ro-sub" data-g="' + k + '">' +
          g.items.map(function (x, i) { return row(x, k, i, g.items.length); }).join("") + "</div>";
      });
      list.innerHTML = html;
    }
    draw();

    m.addEventListener("click", function (e) {
      if (e.target === m || (e.target.closest && e.target.closest("[data-ro-x]"))) { close(); return; }
      var arrow = e.target.closest && e.target.closest(".bp-arrow");
      if (arrow) {
        var r = arrow.closest(".bp-row"), g = +r.dataset.g, i = +r.dataset.i, d = +arrow.dataset.move;
        work[g].items = moveItem(work[g].items, i, i + d);
        draw();
        var again = list.querySelector('.bp-row[data-g="' + g + '"][data-i="' + (i + d) + '"] .bp-arrow[data-move="' + d + '"]');
        if (again && !again.disabled) again.focus();
        return;
      }
      if (e.target.closest && e.target.closest("[data-ro-reset]")) { work = cloneGroups(o.defaults); err.hidden = true; draw(); return; }
      if (e.target.closest && e.target.closest("[data-ro-done]")) finish();
    });
    m.addEventListener("keydown", function (e) { if (e.key === "Escape") { e.stopPropagation(); close(); } });
    list.addEventListener("pointerdown", grab);

    function finish() {
      if (saving) return;
      var ids = flatIds(work);
      if (sameOrder(ids, start)) { close(); return; }
      saving = true; done.disabled = true; err.hidden = true;
      Promise.resolve(o.save(ids, cloneGroups(work))).then(function (msg) {
        saving = false; done.disabled = false;
        if (msg) { err.textContent = msg; err.hidden = false; return; }
        close();
      }, function () {
        saving = false; done.disabled = false;
        err.textContent = t("reorder.save_err"); err.hidden = false;
      });
    }

    // Drag by the handle (mouse, pen or finger), same feel as the brain picker. In groups, only inside the row's group.
    function grab(e) {
      var sub = e.target.closest && e.target.closest(".ro-sub");
      var g = sub ? +sub.dataset.g : 0;
      dragRow(e, sub || list, function (from, to) { work[g].items = moveItem(work[g].items, from, to); }, draw);
    }
    var first = list.querySelector(".bp-arrow:not([disabled])");
    if (first) first.focus();
  }
  function close() {
    var m = document.getElementById("reorderBox");
    if (m) m.remove();
  }
  api.open = open;
  api.close = close;

  loadOrders();
})(typeof window !== "undefined" ? window : null);
