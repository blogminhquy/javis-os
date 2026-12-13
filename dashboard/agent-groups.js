/* agent-groups.js - groups of assistants on the Partners page (2026-12-12).

   The list of assistants is split into sections the owner names, renames and fills by dragging. An assistant sits in ONE group (or in none); tags stay what they
   were, a filter. The server keeps the groups (server/agent_groups.py): GET /agents carries `groups` and each row's
   `group_id`, and every change answers with the whole grouping.

   This file holds what workspace.js needs for that and nothing of its page state:
   - pure helpers (which section a row belongs to, the order of the sections, checking a name before it is sent);
   - bindDrag: pick a row up and drop it on a section. Mouse and pen: press and move. Phone: press and hold, then
     drag (a quick swipe stays a scroll), the same gesture as reordering in the pet menu. The list scrolls by itself
     when the pointer nears its top or bottom edge, so a group further down is reachable.

   Drag is the short way; "Move to group" in a row's "..." menu does the same for keyboards and screen readers.
   Pure helpers are exported for node tests. No em dash here. */
(function (root) {
  "use strict";

  // The section of assistants that sit in no group. Never a real id: the server's ids start with "g_".
  var NONE = "~none";
  var MAX_NAME = 40;

  // ---- pure helpers (node-testable) ----
  /** The groups as the server sent them, minus anything that is not a {id, name} pair. */
  function list(groups) {
    return (Array.isArray(groups) ? groups : []).filter(function (g) {
      return g && typeof g.id === "string" && g.id && typeof g.name === "string" && g.name;
    }).map(function (g) { return { id: g.id, name: g.name }; });
  }
  /** A function giving the section key of one assistant: its group id while that group exists, else NONE. */
  function keyOf(groups) {
    var ids = new Set(list(groups).map(function (g) { return g.id; }));
    return function (item) { return item && ids.has(item.group_id) ? item.group_id : NONE; };
  }
  /** Section keys in drawing order: the owner's order, then the assistants in no group. */
  function order(groups) {
    return list(groups).map(function (g) { return g.id; }).concat([NONE]);
  }
  /** The heading text of a section. */
  function nameOf(groups, key, noneLabel) {
    if (key === NONE) return noneLabel;
    var hit = list(groups).find(function (g) { return g.id === key; });
    return hit ? hit.name : noneLabel;
  }
  /** Write the server's `members` map onto the rows already on the page ("" for an assistant in no group). */
  function apply(agents, members) {
    var map = members && typeof members === "object" ? members : {};
    (agents || []).forEach(function (a) {
      if (!a || a.system) return;
      a.group_id = Object.prototype.hasOwnProperty.call(map, a.slug) ? String(map[a.slug] || "") : "";
    });
    return agents;
  }
  /** How many of these assistants sit in the group `id`. */
  function countIn(agents, id) {
    return (agents || []).filter(function (a) { return a && !a.system && a.group_id === id; }).length;
  }
  function fold(name) { return String(name == null ? "" : name).trim().replace(/\s+/g, " ").normalize("NFC").toLowerCase(); }
  /** Why a name cannot be used: "empty", "long", "taken", or "" when it is fine. `exceptId` is the group being renamed.
      The server checks again; this only saves a round trip and words the answer next to the field. */
  function nameError(name, groups, exceptId) {
    var text = String(name == null ? "" : name).trim().replace(/\s+/g, " ");
    if (!text) return "empty";
    if (text.length > MAX_NAME) return "long";
    var key = fold(text);
    var clash = list(groups).some(function (g) { return g.id !== exceptId && fold(g.name) === key; });
    return clash ? "taken" : "";
  }
  /** Scroll speed (px per tick) for a pointer at `y` over a list between `top` and `bottom`: toward the near edge. */
  function edgeSpeed(y, top, bottom, zone, max) {
    zone = zone || 44; max = max || 14;
    if (bottom - top < zone * 2) return 0;
    if (y < top + zone) return -Math.ceil(max * Math.min(1, (top + zone - y) / zone));
    if (y > bottom - zone) return Math.ceil(max * Math.min(1, (y - (bottom - zone)) / zone));
    return 0;
  }
  /** The key of the section an element of the list sits in, or null when it is in no group section (the system row,
      "Waiting on you", "Pinned"). Rows carry no group of their own: the heading above them says it. */
  function sectionKey(el) {
    var node = el && el.closest ? el.closest(".ws-item-wrap, .ws-grp-hint, .ws-glabel") : null;
    while (node && !(node.classList && node.classList.contains("ws-glabel"))) node = node.previousElementSibling;
    if (!node || !node.classList.contains("ws-grp")) return null;
    var key = node.getAttribute("data-nhom");
    return key == null ? null : key;
  }

  var api = { NONE: NONE, MAX_NAME: MAX_NAME, list: list, keyOf: keyOf, order: order, nameOf: nameOf, apply: apply,
              countIn: countIn, nameError: nameError, edgeSpeed: edgeSpeed, sectionKey: sectionKey };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (!root) return;
  root.JavisAgentGroups = api;
  if (typeof document === "undefined") return;

  // ---- drag a row onto a section ----
  var HOLD_MS = 350;      // a finger that stays still this long picks the row up (pet-menu.js uses the same)
  var MOVE_PX = 6;        // a mouse that moved this far with the button down is dragging, not clicking
  var SWALLOW_MS = 400;   // the click that ends a drag must not open the row's chat

  /** bindDrag(host, o): rows of `host` can be dropped on its sections. Safe to call after every redraw of the list:
      the listeners are bound once per host element and read the newest `o`.
        o.rows      selector of a row
        o.ignore    selector of the parts of a row that never start a drag (its own buttons)
        o.payload   (row) -> {id, label, from} or null when this row cannot be dragged now
        o.drop      (payload, key) the row was dropped on the section `key`
        o.start     optional, a drag began
        o.end       optional, a drag ended (dropped or not)                                                        */
  function bindDrag(host, o) {
    if (!host || typeof host.addEventListener !== "function") return;
    host.__agDrag = o;
    if (host.__agDragBound) return;
    host.__agDragBound = true;

    var drag = null;      // {row, data, ghost, key, x, y, timer} while a row is in the air
    var wait = null;      // a press that may still become a drag

    function opts() { return host.__agDrag || {}; }
    function rowAt(target) {
      var cfg = opts();
      if (!cfg.rows || !target || !target.closest) return null;
      var row = target.closest(cfg.rows);
      if (!row || !host.contains(row)) return null;
      if (cfg.ignore && target.closest(cfg.ignore)) return null;
      return row;
    }
    function mark(key) {
      if (!drag || drag.key === key) return;
      drag.key = key;
      host.querySelectorAll(".ws-grp").forEach(function (h) {
        h.classList.toggle("ws-drop", key != null && h.getAttribute("data-nhom") === key);
      });
    }
    function aim() {
      if (!drag) return;
      var el = document.elementFromPoint(drag.x, drag.y);
      var key = el && host.contains(el) ? sectionKey(el) : null;
      mark(key === drag.data.from ? null : key);
    }
    function place(x, y) {
      if (!drag) return;
      drag.x = x; drag.y = y;
      drag.ghost.style.transform = "translate(" + Math.round(x + 14) + "px," + Math.round(y + 10) + "px)";
      aim();
      var box = host.getBoundingClientRect();
      drag.speed = edgeSpeed(y, box.top, box.bottom);
      if (drag.speed && !drag.timer) {
        drag.timer = setInterval(function () {
          if (!drag || !drag.speed) return;
          host.scrollTop += drag.speed;
          aim();
        }, 16);
      }
    }
    function begin(row, data, x, y) {
      var ghost = document.createElement("div");
      ghost.className = "ws-drag-ghost";
      ghost.textContent = data.label || "";
      document.body.appendChild(ghost);
      drag = { row: row, data: data, ghost: ghost, key: null, x: x, y: y, timer: null, speed: 0 };
      row.classList.add("ws-drag-src");
      host.classList.add("ws-dragging");
      document.addEventListener("keydown", onKey, true);
      if (opts().start) opts().start();
      place(x, y);
    }
    function finish(commit) {
      if (!drag) return;
      var done = drag;
      drag = null;
      if (done.timer) clearInterval(done.timer);
      done.ghost.remove();
      done.row.classList.remove("ws-drag-src");
      host.classList.remove("ws-dragging");
      host.querySelectorAll(".ws-grp.ws-drop").forEach(function (h) { h.classList.remove("ws-drop"); });
      document.removeEventListener("keydown", onKey, true);
      swallowClick();
      if (opts().end) opts().end();
      if (commit && done.key != null && opts().drop) opts().drop(done.data, done.key);
    }
    function onKey(e) {
      if (e.key !== "Escape") return;
      e.preventDefault(); e.stopPropagation();
      dropWait(); finish(false);
    }
    function swallowClick() {
      function eat(e) { e.preventDefault(); e.stopPropagation(); off(); }
      function off() { host.removeEventListener("click", eat, true); }
      host.addEventListener("click", eat, true);
      setTimeout(off, SWALLOW_MS);
    }

    // Mouse and pen: press, move a few pixels, the row is in the air.
    function dropWait() {
      if (!wait) return;
      if (wait.timer) clearTimeout(wait.timer);
      document.removeEventListener("pointermove", onPointerMove, true);
      document.removeEventListener("pointerup", onPointerUp, true);
      document.removeEventListener("pointercancel", onPointerCancel, true);
      wait = null;
    }
    function onPointerMove(e) {
      if (!wait || e.pointerId !== wait.id) return;
      if (!drag) {
        if (Math.abs(e.clientX - wait.x) + Math.abs(e.clientY - wait.y) < MOVE_PX) return;
        if (!wait.row.isConnected) { dropWait(); return; }
        begin(wait.row, wait.data, e.clientX, e.clientY);
      }
      e.preventDefault();
      place(e.clientX, e.clientY);
    }
    function onPointerUp(e) {
      if (!wait || e.pointerId !== wait.id) return;
      dropWait(); finish(true);
    }
    function onPointerCancel(e) {
      if (!wait || e.pointerId !== wait.id) return;
      dropWait(); finish(false);
    }
    host.addEventListener("pointerdown", function (e) {
      if (e.pointerType === "touch" || e.button !== 0 || drag || wait) return;
      var row = rowAt(e.target);
      var data = row && opts().payload ? opts().payload(row) : null;
      if (!data) return;
      wait = { id: e.pointerId, row: row, data: data, x: e.clientX, y: e.clientY };
      document.addEventListener("pointermove", onPointerMove, true);
      document.addEventListener("pointerup", onPointerUp, true);
      document.addEventListener("pointercancel", onPointerCancel, true);
    });

    // Phone: only a finger that holds still for HOLD_MS picks the row up; anything faster is a scroll or a tap.
    var touch = null;
    function endTouch(commit) {
      if (!touch) return;
      clearTimeout(touch.timer);
      touch = null;
      finish(commit);
    }
    host.addEventListener("touchstart", function (e) {
      if (touch || drag || e.touches.length !== 1) return;
      var row = rowAt(e.target);
      var data = row && opts().payload ? opts().payload(row) : null;
      if (!data) return;
      var p = e.touches[0];
      touch = { x: p.clientX, y: p.clientY, timer: null };
      touch.timer = setTimeout(function () {
        if (!touch || !row.isConnected) { touch = null; return; }
        begin(row, data, touch.x, touch.y);
        try { if (root.navigator && root.navigator.vibrate) root.navigator.vibrate(15); } catch (err) {}
      }, HOLD_MS);
    }, { passive: true });
    host.addEventListener("touchmove", function (e) {
      if (!touch) return;
      var p = e.touches[0];
      if (!drag) {
        // Moved before the hold finished: it is a scroll, let the list have it.
        if (Math.abs(p.clientY - touch.y) + Math.abs(p.clientX - touch.x) > 10) { clearTimeout(touch.timer); touch = null; }
        return;
      }
      e.preventDefault();
      place(p.clientX, p.clientY);
    }, { passive: false });
    host.addEventListener("touchend", function () { endTouch(true); });
    host.addEventListener("touchcancel", function () { endTouch(false); });
    // A long press must not open the phone's own menu over the row being dragged.
    host.addEventListener("contextmenu", function (e) { if (drag || touch) e.preventDefault(); });
  }
  api.bindDrag = bindDrag;
  api.HOLD_MS = HOLD_MS;
})(typeof window !== "undefined" ? window : null);
