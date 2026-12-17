/* rail-layout.js - what goes in each group of the side menu besides the app's own pages (E2, 2026-12-17).

   A plugin that serves a page may add ONE item to one of the menu's five groups (server/plugin_menu.py, read from
   GET /ui/plugin-menu). The server already checked it; this file checks again what it draws, so a bad answer can only
   lose an item, never break the menu:
   - pluginItems(raw): the items worth drawing: an id "ext:<slug>", one of the five groups (else System), a page under
     /ext/<slug>/, an icon name, a label; at most one per plugin.
   - groupIds(groups, plugins): each group's ids, the app's own first and then its plugins' items by slug. With no
     plugin the menu is exactly what it was.

   console.js draws the menu from this; the pure part is tested in node (tests/js/test_rail_layout.js). No em dash. */
(function (root) {
  "use strict";

  var GROUPS = ["viec", "bo_nao", "nang_luc", "ket_noi", "he_thong"];
  var DEFAULT_GROUP = "he_thong";
  var ID_RE = /^ext:([a-z0-9][a-z0-9._-]{0,63})$/;
  var ICON_RE = /^[a-z0-9][a-z0-9-]{0,39}$/;
  var PAGE_RE = /^[A-Za-z0-9._~-]+(\/[A-Za-z0-9._~-]+)*$/;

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
      out.push({
        id: x.id, slug: slug, path: path, label: label,
        labelKey: /^plugin\.[a-z0-9._-]+$/.test(String(x.label_key || "")) ? String(x.label_key) : "",
        icon: ICON_RE.test(String(x.icon || "")) ? String(x.icon) : "puzzle",
        group: GROUPS.indexOf(x.group) >= 0 ? x.group : DEFAULT_GROUP,
        strings: x.strings && typeof x.strings === "object" ? x.strings : {},
      });
    });
    return out.sort(function (a, b) { return a.slug < b.slug ? -1 : a.slug > b.slug ? 1 : 0; });
  }

  // groups: [{id, ids}] (console.js RAIL_GROUPS); plugins: pluginItems(). Returns [{id, ids}] in the same group order.
  function groupIds(groups, plugins) {
    return (groups || []).map(function (g) {
      var ids = (g.ids || []).slice();
      (plugins || []).forEach(function (p) { if (p.group === g.id && ids.indexOf(p.id) < 0) ids.push(p.id); });
      return { id: g.id, ids: ids };
    });
  }

  var api = { GROUPS: GROUPS, pluginItems: pluginItems, groupIds: groupIds };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (root) root.JavisRailLayout = api;
})(typeof window !== "undefined" ? window : null);
