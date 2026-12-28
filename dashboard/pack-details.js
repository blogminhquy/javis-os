/* The body of the "See details" window of a Store card (2026-12-28).
 *
 * packs.js opens the window, reads GET /packs/details and owns every button. This file only turns the two things it is
 * given into HTML, so it can be tested without a page:
 *
 *   g     the card's catalog entry;
 *   info  what the server read from the pack on this machine (server/pack_details.py). undefined: the pack is not
 *         installed, so only the catalog can speak. null: still reading. {failed: true}: the read failed.
 *   h     the helpers of packs.js ({ esc, tw, ic, nn, infoBtn, infoBody }) and the ready-made parts that depend on the
 *         card: { status, upstream, rollback, license, codeSaved }.
 *
 * Nothing here is guessed. For a pack that is not installed the window says what the catalog lists and that the full
 * list comes before the owner agrees to install (the consent screen, unchanged).
 */
(function () {
  "use strict";

  const LEVELS = ["readonly", "safe", "full"];
  // Tools of a plugin and tools of a connection keep the words their own pages use for the middle level.
  const LEVEL_KEY = { plugin: "cs.pl_perm_", connection: "cs.cn_perm_" };
  // Each level is one row with its count, and opens on a tap. Up to this many tools in all, the lists stand open.
  const OPEN_UP_TO = 3;

  const list = (x) => (Array.isArray(x) ? x.filter(Boolean) : []);
  // The catalog may give a channel as its file ("channels/pancake.py"); the page shows its name.
  const stem = (x) => String(x).replace(/^.*\//, "").replace(/\.py$/, "");

  // `info` (HTML) goes behind an (i); `state` (HTML) stands on the title's line, at the right.
  function section(h, icon, title, body, info, state) {
    if (!body) return "";
    return '<section class="pkd-part"><h4 class="pkd-head">' + h.ic(icon) + '<span>' + h.esc(title) + '</span>'
      + (info ? h.infoBtn() : "") + (state || "") + '</h4>' + (info ? h.infoBody(info) : "") + body + '</section>';
  }

  const row = (h, icon, html, tone) =>
    '<div class="pkd-row' + (tone ? " " + tone : "") + '">' + h.ic(icon) + '<span>' + html + '</span></div>';

  // What the pack may do, one line per power, the strongest first.
  function rights(g, info, h) {
    const code = info ? !!info.runs_code : g.tier === "code";
    const channels = list(info ? info.channels : (g.provides || {}).channels);
    const rows = [];
    // The code warning in full for a pack; a service that ships with Javis is not a stranger's code.
    const why = code && g.nguon !== "app" ? h.tw("store.inspect.code.body") : "";
    // The pack is not running, so what it can do could only be read in part: never say it does NOT do something.
    const partial = !!info && info.complete === false;
    if (code) rows.push(row(h, "triangle-alert", h.esc(h.tw("store.details.right.code")), "danger"));
    else if (!partial) rows.push(row(h, "check", h.esc(h.tw("store.details.right.no_code")), "ok"));
    if (info && info.manages_access) rows.push(row(h, "users", h.esc(h.tw("store.details.right.access"))));
    if (channels.length) rows.push(row(h, "inbox", h.esc(h.tw("store.details.right.customers"))));
    if (channels.length || (info && info.open_address)) {
      rows.push(row(h, "globe", h.esc(h.tw("store.details.right.address"))));
    }
    if (info && info.tool_hooks) rows.push(row(h, "eye", h.esc(h.tw("store.details.right.hooks"))));
    // A pack with code and no tools says so here: one line, not a part of its own.
    if (info && !partial && info.has_plugins && !list(info.tools).length && !list(info.connectors).length) {
      rows.push(row(h, "wrench", h.esc(h.tw("store.details.no_tools"))));
    }
    if (partial) rows.push(row(h, "info", h.esc(h.tw("store.details.partial"))));
    return section(h, "shield", h.tw("store.details.rights"), rows.join(""), why ? h.esc(why) : "");
  }

  // One level: its name in the colour the Apps page uses, how many tools, and the tools.
  function level(h, kind, name, tools, open) {
    if (!tools.length) return "";
    const known = LEVELS.includes(name);
    const label = known ? h.tw(LEVEL_KEY[kind] + name) : h.tw("store.details.level_unknown");
    // A pattern (`get_*`) stands for any number of tools, so a count would be wrong.
    const pattern = tools.some(t => t.name.indexOf("*") >= 0);
    const items = tools.some(t => t.about)
      ? '<ul class="pkd-tools">' + tools.map(t => '<li>' + (t.about ? '<span>' + h.esc(t.about) + '</span>' : "")
          + '<code>' + h.esc(t.name) + '</code></li>').join("") + '</ul>'
      : '<div class="pkd-names">' + tools.map(t => '<code>' + h.esc(t.name) + '</code>').join("") + '</div>';
    return '<details class="pkd-level"' + (open ? " open" : "") + '><summary>'
      + '<span class="pkd-lv ' + (known ? name : "unknown") + '">' + h.ic("shield") + h.esc(label) + '</span>'
      + (pattern ? "" : '<span class="pkd-count">' + h.esc(h.tw("store.details.n_tools", { count: tools.length })) + '</span>')
      + '<span class="pkd-arrow">' + h.ic("chevron-down") + '</span></summary>' + items + '</details>';
  }

  function tools(g, info, h) {
    if (!info) return "";
    const own = list(info.tools), connections = list(info.connectors);
    const count = own.length + connections.reduce((n, c) => n + LEVELS.reduce((m, k) => m + list((c.tools || {})[k]).length, 0), 0);
    const open = count <= OPEN_UP_TO;
    let html = LEVELS.concat([""]).map(k => level(h, "plugin", k, own.filter(t => (t.level || "") === k), open)).join("");
    connections.forEach(c => {
      const part = LEVELS.map(k => level(h, "connection", k,
        list((c.tools || {})[k]).map(n => ({ name: String(n), about: "" })), open)).join("");
      const named = own.length || connections.length > 1;
      html += (named ? '<div class="pkd-from">' + h.ic("plug") + h.esc(c.name) + '</div>' : "")
        + (part || '<div class="pkd-none">' + h.esc(h.tw("store.details.no_list")) + '</div>');
    });
    const kind = own.length ? "cs.pl_perm_" : "cs.cn_perm_";
    const long = LEVELS.map(k => '<b>' + h.esc(h.tw(kind + k)) + '</b>: '
      + h.esc(h.tw(own.length ? "cs.pl_perm_" + k + "_long" : "cs.cn_pd_" + k))).join("<br>")
      + (connections.length ? "<br><br>" + h.esc(h.tw("store.details.conn_list")) : "")
      + (connections.length && g.nguon !== "app" ? "<br><br>" + h.esc(h.tw("store.inspect.conn_note")) : "");
    return section(h, "wrench", h.tw("store.details.tools"), html, count ? long : "");
  }

  function contents(g, info, h) {
    const name = h.nn(g.name, g.id);
    const brain = (info && info.brain_items) || {};
    const provides = g.provides || {};
    const line = (icon, key, names) => {
      const shown = list(names).map(String);
      // "Assistant: X" inside the pack X says nothing new.
      if (!shown.length || (shown.length === 1 && shown[0] === name)) return "";
      return row(h, icon, '<b>' + h.esc(h.tw(key)) + '</b> ' + h.esc(shown.join(", ")));
    };
    // A connector pack with its one connection is named after it already.
    const connections = info ? list(info.connectors).map(c => c.name) : list(provides.connectors);
    const rows = [
      line("panel-left", "store.details.has.pages", info && info.pages),
      g.kind === "connector" && connections.length === 1 ? "" : line("plug", "store.details.has.connections", connections),
      line("inbox", "store.details.has.channels", list(info ? info.channels : provides.channels).map(stem)),
      line("bot", "store.details.has.agents", brain.agents),
      line("workflow", "store.details.has.workflows", brain.workflows),
      line("puzzle", "store.details.has.skills", brain.skills),
    ].join("");
    return section(h, "package", h.tw("store.details.contents"), rows);
  }

  function body(g, info, h) {
    const text = h.nn(g.description);
    const top = (h.status || "") + (text ? '<p class="pkd-text">' + h.esc(text) + '</p>' : "") + (h.upstream || "");
    let middle;
    if (info === null) middle = '<div class="pkd-wait"><div class="pkm-quay"></div><span>' + h.esc(h.tw("sess.loading")) + '</span></div>';
    else if (info && info.failed) {
      middle = '<div class="pkd-wait"><span>' + h.esc(h.tw("store.details.failed")) + '</span>'
        + '<button type="button" class="mp-btn" data-details-retry>' + h.esc(h.tw("common.retry")) + '</button></div>';
    } else {
      middle = rights(g, info, h) + tools(g, info, h) + contents(g, info, h)
        + (info ? "" : '<div class="pkd-none">' + h.esc(h.tw("store.details.before_install")) + '</div>');
    }
    // The rare and the risky last: the previous version, then the activation code with Remove at its end.
    return top + middle
      + (h.rollback ? '<section class="pkd-part">' + h.rollback + '</section>' : "")
      + section(h, "key-round", h.tw("store.paid.form_label"), h.license, "", h.codeSaved);
  }

  window.JavisPackDetails = { body: body, LEVELS: LEVELS };
})();
