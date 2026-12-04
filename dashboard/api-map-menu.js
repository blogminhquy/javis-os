/* The API map block in a custom API connection's account menu.
 *
 * A connection made with the "Custom API (API key)" card keeps an API map (server/api_map.py): every endpoint read
 * from the API's own description, so the model can search them and call the right one. This block shows how many
 * endpoints the map holds, which host the key is sent to, and the key format the docs suggest, with a button to read
 * the description again.
 *
 *   JavisApiMap.html(con)           -> the block's HTML, "" for any card that is not a custom API card
 *   JavisApiMap.wire(modal, c, deps) -> fills the status line and wires the refresh button
 *
 * console.js passes `deps = { postJson, esc, ic, WARN_ICON }`, so this file needs no other globals and loads alone in
 * a Node test (tests/js/test_api_map_menu.js). wire() runs after console.js wires the menu's buttons, so its onclick
 * replaces the generic one. Every value from the server goes through esc(): a description is written by a stranger.
 */
(function () {
  function t(k, v) { return typeof window.t === "function" ? window.t(k, v) : k; }
  function escLocal(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  var KINDS = { openapi3: "OpenAPI 3", swagger2: "Swagger 2", postman: "Postman" };
  var REASONS = { several: "cs.api_map_auth_several", pack: "cs.api_map_auth_pack",
                  unsupported: "cs.api_map_auth_unsupported" };

  function html(con) {
    if (!con || !con.api_gateway) return "";
    var icon = typeof window.ic === "function" ? window.ic("refresh-cw") : "";
    var info = window.JavisInfo
      ? window.JavisInfo.btn(t("info.more"))
      : "";
    // Without info-tip.js (a Node test) the explanation is drawn out instead of lost.
    var body = window.JavisInfo
      ? window.JavisInfo.body(escLocal(t("cs.api_map_info")))
      : '<div class="info-body">' + escLocal(t("cs.api_map_info")) + "</div>";
    return '<div class="conn-apimap"><div class="mp-note" id="cmMap">…</div>' + info + "</div>" + body
      + '<button class="conn-menu-btn" data-m="apimap">' + icon + " " + escLocal(t("cs.api_map_refresh")) + "</button>";
  }

  // The status line: endpoint count (or "no map yet"), then the host the key goes to and the key format. A format the
  // owner set themselves wins over any suggestion: the line then says so, without the value (the server never sends
  // it: a format can carry a fixed header value).
  function lines(s, esc) {
    var out = [];
    if (s.exists && s.operations) {
      out.push(esc(t("cs.api_map_count", { n: s.operations, kind: KINDS[s.kind] || s.kind || "?", v: s.verified || 0 })));
    } else {
      out.push(esc(t("cs.api_map_none")));
    }
    var second = [];
    if (s.host) second.push(esc(t("cs.api_map_key_to", { host: s.host })));
    if (s.auth_owner) {
      second.push(esc(t("cs.api_map_auth_owner")));
    } else if (s.auth_style) {
      second.push(esc(t(s.auth_applied ? "cs.api_map_auth" : "cs.api_map_auth_hint", { style: s.auth_style })));
    } else if (REASONS[s.auth_reason]) {
      // No format could be inferred: say why, or every call gets a 401 with no hint (auth_note is for the model).
      second.push(esc(t(REASONS[s.auth_reason])));
    }
    if (second.length) out.push(second.join(" · "));
    return out.join("<br>");
  }

  function wire(modal, c, deps) {
    var box = modal && modal.querySelector("#cmMap");
    if (!box || !c) return;
    var note = modal.querySelector("#cmNote");
    var btn = modal.querySelector('[data-m="apimap"]');
    var esc = (deps && deps.esc) || escLocal;
    var warn = (deps && deps.WARN_ICON) || "";

    function fail(r) {
      return warn + " " + esc((r && r.error) || t("app.err_cap"));
    }

    Promise.resolve()
      .then(function () { return fetch("/connect/api-map?id=" + encodeURIComponent(c.id)); })
      .then(function (r) { return r.json(); })
      .then(function (s) { box.innerHTML = s && s.ok !== false ? lines(s, esc) : fail(s); })
      .catch(function () { box.innerHTML = ""; });

    if (btn) {
      btn.onclick = async function () {
        btn.disabled = true;
        if (note) note.textContent = t("cs.api_map_refreshing");
        try {
          var r = await deps.postJson("/connect/api-map/refresh", { id: c.id });
          if (r && r.ok) {
            box.innerHTML = lines(r, esc);
            if (note) note.textContent = "";
          } else if (note) {
            note.innerHTML = fail(r);
          }
        } catch (e) {
          if (note) note.innerHTML = fail(null);
        } finally {
          btn.disabled = false;
        }
      };
    }
  }

  window.JavisApiMap = { html: html, wire: wire };
})();
