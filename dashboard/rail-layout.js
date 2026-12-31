/* rail-layout.js - what goes in each group of the side menu besides the app's own pages (E2, 2026-12-17).

   A plugin that serves a page may add ONE item to one of the menu's five groups (server/plugin_menu.py, read from
   GET /ui/plugin-menu). The server already checked it; this file checks again what it draws, so a bad answer can only
   lose an item, never break the menu:
   - pluginItems(raw): the items worth drawing: an id "ext:<slug>", one of the five groups (else System), a page under
     /ext/<slug>/, an icon name, a label; at most one per plugin.
   - groupIds(groups, plugins, locked): each group's ids, the app's own first and then its plugins' items by slug. With
     no plugin the menu is exactly what it was. A locked item (lockedItems) sits right after the app page it follows;
     a plugin item that unlocks that slot takes the very same spot.
   - lockedItems(raw, plugins): the owner's locked items (server/locked_slots.py): "lock:<slot>", known group, not
     unlocked by any plugin item. Never drawn for a member (memberPage).
   - applyOrder(groups, order) and orderToSave(groups, defaults): an account's own order inside each group (D7).
   - MEMBER_PAGES, memberPage(id), memberGroups(groups): what an account that is not the owner sees and may open.
     setMemberExtra(ids): pages the server opened for it (its inbox, its partners).

   console.js draws the menu from this; the pure part is tested in node (tests/js/test_rail_layout.js). No em dash. */
(function (root) {
  "use strict";

  var GROUPS = ["viec", "bo_nao", "nang_luc", "ket_noi", "he_thong"];
  var DEFAULT_GROUP = "he_thong";
  var ID_RE = /^ext:([a-z0-9][a-z0-9._-]{0,63})$/;
  var ICON_RE = /^[a-z0-9][a-z0-9-]{0,39}$/;
  var PAGE_RE = /^[A-Za-z0-9._~-]+(\/[A-Za-z0-9._~-]+)*$/;
  var LOCK_RE = /^lock:([a-z][a-z0-9_]{0,31})$/;
  var SLOT_RE = /^[a-z][a-z0-9_]{0,31}$/;
  var AFTER_RE = /^[a-z][a-z0-9_-]{0,39}$/;

  function pluginItems(raw) {
    var out = [], seen = {};
    (Array.isArray(raw) ? raw : []).forEach(function (x) {
      if (!x || typeof x !== "object") return;
      var m = ID_RE.exec(String(x.id || ""));
      if (!m || seen[x.id]) return;
      var slug = m[1], path = String(x.path || ""), base = "/ext/" + slug + "/";
      if (path.indexOf(base) !== 0) return;
      var page = path.slice(base.length);
      if (page && (!PAGE_RE.test(page) || page.split("/").some(function (p) { return p === "." || p === ".."; }))) return;
      var label = String(x.label || "").trim();
      if (!label || label.length > 40) return;
      seen[x.id] = true;
      var item = {
        id: x.id, slug: slug, path: path, label: label,
        labelKey: /^plugin\.[a-z0-9._-]+$/.test(String(x.label_key || "")) ? String(x.label_key) : "",
        icon: ICON_RE.test(String(x.icon || "")) ? String(x.icon) : "puzzle",
        group: GROUPS.indexOf(x.group) >= 0 ? x.group : DEFAULT_GROUP,
        strings: x.strings && typeof x.strings === "object" ? x.strings : {},
      };
      // 2026-12-21: the item takes the place of a locked one (server checked the slot and the plugin's source).
      if (SLOT_RE.test(String(x.unlocks || ""))) {
        item.unlocks = String(x.unlocks);
        item.after = AFTER_RE.test(String(x.after || "")) ? String(x.after) : "";
      }
      out.push(item);
    });
    return out.sort(function (a, b) { return a.slug < b.slug ? -1 : a.slug > b.slug ? 1 : 0; });
  }

  // 2026-12-21: the owner's locked items (GET /ui/plugin-menu `locked`, server/locked_slots.py), checked again like
  // plugin items. A slot some plugin item unlocks is left out, so the two never show side by side.
  function lockedItems(raw, plugins) {
    var out = [], seen = {}, done = {};
    (plugins || []).forEach(function (p) { if (p && p.unlocks) done[p.unlocks] = true; });
    (Array.isArray(raw) ? raw : []).forEach(function (x) {
      if (!x || typeof x !== "object") return;
      var m = LOCK_RE.exec(String(x.id || ""));
      if (!m || seen[x.id] || done[m[1]] || GROUPS.indexOf(x.group) < 0) return;
      seen[x.id] = true;
      out.push({
        id: x.id, slot: m[1], group: x.group,
        after: AFTER_RE.test(String(x.after || "")) ? String(x.after) : "",
        icon: ICON_RE.test(String(x.icon || "")) ? String(x.icon) : "lock",
        state: x.state === "upgrade" ? "upgrade" : "soon",
        upgradeUrl: /^https:\/\/[^\s"'<>\\`]+$/.test(String(x.upgrade_url || "")) ? String(x.upgrade_url) : "",
        // 2026-12-22: Upgrade opens this pack's Store card (a paid pack sold there) instead of the outside link.
        store: x.store === true,
        pack: /^[a-z0-9][a-z0-9._-]{0,63}$/.test(String(x.pack || "")) ? String(x.pack) : "",
        notify: x.notify === true,
      });
    });
    return out;
  }

  // Put `id` right after `after` in `ids` (at the end when `after` is not there).
  function placeAfter(ids, id, after) {
    var at = after ? ids.indexOf(after) : -1;
    if (at < 0) ids.push(id); else ids.splice(at + 1, 0, id);
  }

  // groups: [{id, ids}] (console.js RAIL_GROUPS); plugins: pluginItems(); locked: lockedItems(). Returns [{id, ids}] in
  // the same group order. A locked item, or the plugin item that unlocks its slot, sits right after its `after` page.
  function groupIds(groups, plugins, locked) {
    return (groups || []).map(function (g) {
      var ids = (g.ids || []).slice();
      (locked || []).forEach(function (l) { if (l.group === g.id && ids.indexOf(l.id) < 0) placeAfter(ids, l.id, l.after); });
      (plugins || []).forEach(function (p) {
        if (p.group !== g.id || ids.indexOf(p.id) >= 0) return;
        if (p.unlocks) placeAfter(ids, p.id, p.after); else ids.push(p.id);
      });
      return { id: g.id, ids: ids };
    });
  }

  // D7 (2026-12-17): an account's own order (GET /me/prefs, `menu_order`: one flat list of item ids). Each group is
  // sorted by it, inside the group only, and the groups keep their order. An id the list does not name (a page added
  // by an update, a plugin installed later) stays in the group, after the ones it names, in the app's order. An id
  // the list names that is not in the group is ignored. No list: the app's order.
  function applyOrder(groups, order) {
    if (!Array.isArray(order) || !order.length) return groups;
    var pos = {};
    order.forEach(function (id, i) { if (typeof id === "string" && !Object.prototype.hasOwnProperty.call(pos, id)) pos[id] = i; });
    return (groups || []).map(function (g) {
      var ids = (g.ids || []).map(function (id, i) { return { id: id, i: i }; });
      ids.sort(function (a, b) {
        var ha = Object.prototype.hasOwnProperty.call(pos, a.id), hb = Object.prototype.hasOwnProperty.call(pos, b.id);
        if (ha && hb) return pos[a.id] - pos[b.id];
        if (ha !== hb) return ha ? -1 : 1;
        return a.i - b.i;
      });
      return { id: g.id, ids: ids.map(function (x) { return x.id; }) };
    });
  }
  // The list to store for an order: every id of every group, in order. [] when it is the app's own order, so an
  // account that goes back to the default stores nothing and follows the app's later changes again.
  function orderToSave(groups, defaults) {
    var flat = function (gs) { return (gs || []).reduce(function (a, g) { return a.concat(g.ids || []); }, []); };
    var mine = flat(groups), base = flat(defaults);
    var same = mine.length === base.length && mine.every(function (id, i) { return id === base[i]; });
    return same ? [] : mine;
  }

  // Member dashboard (2026-12-17): the app's pages an account that is not the owner can use. Every other page reads
  // owner routes only (server/route_access.json), so it would open on a wall of refused requests: the member's menu
  // leaves it out and opening it by link shows a short "only the owner" line (console.js navigateTo). Chat is the
  // member chat (D3, WS /ws), Account is their own page (D6, D7). A plugin's item is already checked by the server for
  // this account (GET /ui/plugin-menu), so every "ext:" id stays. Teams is not here: the member routes of G1
  // (/me/teams) have no screen yet. Add a page here only once everything it calls is a member route.
  var MEMBER_PAGES = ["chat", "account"];
  // Only once the server says so: C6 the member holds an inbox; "workspace" (Partners) it may use a partner or workflow;
  // "tasks" it may make background work, or has some; "models" a plugin runs AI accounts for staff; "settings" it runs a brain.
  var MEMBER_OPTIONAL = ["conversations", "workspace", "tasks", "models", "settings"];
  var memberExtra = [];
  function setMemberExtra(ids) {
    memberExtra = (ids || []).filter(function (x) { return MEMBER_OPTIONAL.indexOf(x) >= 0; });
  }
  function memberPage(id) {
    var s = String(id || "");
    return MEMBER_PAGES.indexOf(s) >= 0 || memberExtra.indexOf(s) >= 0 || ID_RE.test(s);
  }
  // groups: [{id, ids}] -> the same groups holding only what a member can open (a group may end up empty).
  function memberGroups(groups) {
    return (groups || []).map(function (g) { return { id: g.id, ids: (g.ids || []).filter(memberPage) }; });
  }

  var api = { GROUPS: GROUPS, pluginItems: pluginItems, lockedItems: lockedItems, groupIds: groupIds, applyOrder: applyOrder, orderToSave: orderToSave,
    MEMBER_PAGES: MEMBER_PAGES, memberPage: memberPage, memberGroups: memberGroups, setMemberExtra: setMemberExtra };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (root) root.JavisRailLayout = api;
})(typeof window !== "undefined" ? window : null);
