/* key-box.js - the box that asks for a private key while Javis codes, and the list of saved keys (2026-12-28).
 *
 * A key pasted into the chat ends up in the model's context, the stored conversation and the logs. Here Javis names the
 * key it needs, a box opens over the chat, and the value goes straight to server/key_box.py. The server never sends a
 * value back, so this file only ever holds one between the paste and the Save button; the fields are emptied after that.
 *
 *   JavisKeyBox.sync(frame)    frame.key_box = every box waiting, in the socket's hello frame and after each change;
 *                              frame.new = the one just asked for
 *   JavisKeyBox.mount(el)      the "Private keys" card of the Apps page
 *
 * The box opens by itself only for the chat on screen and never over something being typed. Closing it leaves a bar on
 * top of the composer, so a box can be answered later. Loaded on demand (group "keybox" in index.html).
 * Pure helpers are exported for node tests. No em dash here. */
(function () {
  "use strict";

  function tw(key, vars) {
    if (typeof window !== "undefined" && window.t) return window.t(key, vars);
    var s = key;
    try { s = require("./i18n/vi.json")[key] || key; } catch (e) {}
    return String(s).replace(/\{(\w+)\}/g, function (m, name) { return vars && vars[name] != null ? String(vars[name]) : m; });
  }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function ic(name) { return typeof window !== "undefined" && window.ic ? window.ic(name) : ""; }
  function infoBtn() { return typeof window !== "undefined" && window.JavisInfo ? window.JavisInfo.btn(tw("info.more")) : ""; }
  function infoBody(html) {
    return typeof window !== "undefined" && window.JavisInfo ? window.JavisInfo.body(html) : '<div class="info-body">' + html + "</div>";
  }

  // ---- pure helpers (node-testable) ----
  function askFor(asks, sid) {
    return sid ? (asks || []).filter(function (a) { return a && a.session_id === sid; }).pop() || null : null;
  }
  /** {name: value} of the filled lines only. */
  function filled(lines) {
    var out = {};
    (lines || []).forEach(function (l) { var v = String(l.value || "").trim(); if (v) out[l.name] = v; });
    return out;
  }
  /** What goes into the chat once the box is saved: names only, never a value. */
  function savedMessage(ask, saved) {
    var got = (saved || []).map(function (n) { return n.toUpperCase(); });
    var have = ((ask && ask.have) || []).map(function (n) { return n.toUpperCase(); });
    var left = ((ask && ask.names) || []).filter(function (n) {
      return got.indexOf(n.toUpperCase()) < 0 && have.indexOf(n.toUpperCase()) < 0;
    });
    return left.length ? tw("kb.msg_part", { names: saved.join(", "), left: left.join(", ") })
      : tw("kb.msg_saved", { names: saved.join(", ") });
  }
  function fmtDay(ts) {
    if (!ts) return "";
    var d = new Date(ts * 1000), p = function (n) { return String(n).padStart(2, "0"); };
    return p(d.getDate()) + "/" + p(d.getMonth() + 1) + "/" + d.getFullYear();
  }
  function keySub(k) {
    if (!k.ok) return tw("kb.unreadable");
    var used = k.used_by || [];
    if (used.length) return tw("kb.used_by", { list: used.join(", ") });
    return k.used_at ? tw("kb.used_at", { day: fmtDay(k.used_at) }) : tw("kb.saved_at", { day: fmtDay(k.updated_at) });
  }

  function fieldHtml(name, id, saved) {
    return '<div class="kb-field"><label class="kb-label" for="' + id + '">' + ic("key-round") + "<code>" + esc(name) + "</code>" +
      (saved ? '<span class="kb-has">' + esc(tw("kb.has")) + "</span>" : "") + "</label>" +
      '<div class="kb-line"><input class="kb-in" id="' + id + '" data-kb-name="' + esc(name) + '" type="text" data-secret autocomplete="off" ' +
      'autocapitalize="off" autocorrect="off" spellcheck="false" data-1p-ignore data-lpignore="true" data-bwignore ' +
      'placeholder="' + esc(tw("kb.paste")) + '">' +
      '<button type="button" class="kb-eye" aria-pressed="false" aria-label="' + esc(tw("kb.show")) + '" title="' + esc(tw("kb.show")) + '">' +
      ic("eye") + "</button></div></div>";
  }

  function boxHtml(ask) {
    var have = ask.have || [];
    return '<div class="ted-scrim"></div>' +
      '<form class="ted-box kb-box" role="dialog" aria-modal="true" aria-label="' + esc(tw("kb.title")) + '" autocomplete="off">' +
        '<div class="ted-grip"></div>' +
        '<div class="ted-head"><span class="kb-badge">' + ic("key-round") + '</span><span class="ted-title">' + esc(tw("kb.title")) + "</span>" +
          infoBtn() + '<button type="button" class="ted-x" aria-label="' + esc(tw("ted.close")) + '" title="' + esc(tw("ted.close")) + '">' + ic("x") +
          "</button></div>" + infoBody(esc(tw("kb.safe"))) +
        (ask.why ? '<div class="kb-why">' + esc(ask.why) + "</div>" : "") +
        '<div class="kb-fields">' + (ask.names || []).map(function (n, i) {
          return fieldHtml(n, "kbf" + i, have.indexOf(n) >= 0);
        }).join("") + "</div>" +
        '<div class="kb-note">' + ic("lock") + "<span>" + esc(tw("kb.only_name")) + "</span></div>" +
        '<div class="ted-err" role="alert" hidden></div>' +
        '<div class="ted-foot"><button type="button" class="ted-cancel">' + esc(tw("kb.later")) + "</button>" +
          '<button type="submit" class="ted-save" disabled>' + esc(tw("kb.save")) + "</button></div>" +
      "</form>";
  }

  function barHtml(ask) {
    return '<button type="button" class="kb-bar-open" title="' + esc((ask.names || []).join(", ")) + '">' + ic("key-round") + '<span class="kb-bar-t">' +
      esc(tw("kb.bar")) + '</span><span class="kb-bar-go">' + esc(tw("kb.enter")) + "</span></button>" +
      '<button type="button" class="kb-bar-x" aria-label="' + esc(tw("kb.skip")) + '" title="' + esc(tw("kb.skip")) + '">' + ic("x") + "</button>";
  }

  /** One key of the list. `mode`: "" (closed), "replace" or "delete" (what is open under the row). */
  function rowHtml(k, mode) {
    var used = k.used_by || [], n = esc(k.name);
    var btn = function (act, icon, label, cls) {
      return '<button type="button" class="kb-act' + (cls || "") + '" data-kb="' + act + '" aria-expanded="' + (mode === act) +
        '" aria-label="' + esc(label) + '" title="' + esc(label) + '">' + ic(icon) + "</button>";
    };
    var open = "";
    if (mode === "replace") {
      open = '<form class="kb-open" data-kb-form="replace">' + fieldHtml(k.name, "kbr", false) +
        '<div class="kb-row-err" role="alert" hidden></div><div class="kb-btns"><button type="button" class="mp-btn" data-kb="close">' +
        esc(tw("ted.cancel")) + '</button><button type="submit" class="mp-btn primary">' + esc(tw("kb.save")) + "</button></div></form>";
    } else if (mode === "delete") {
      open = '<div class="kb-open"><div class="kb-warn">' + esc(used.length ? tw("kb.del_used", { list: used.join(", ") }) : tw("kb.del_ask")) +
        '</div><div class="kb-row-err" role="alert" hidden></div><div class="kb-btns"><button type="button" class="mp-btn" data-kb="close">' +
        esc(tw("kb.keep")) + '</button><button type="button" class="mp-btn danger" data-kb="delete-yes">' + esc(tw("kb.del")) + "</button></div></div>";
    }
    return '<div class="kb-key' + (k.ok ? "" : " bad") + '" data-kb-key="' + n + '"><div class="kb-key-row"><span class="kb-key-main"><code>' + n +
      '</code><span class="kb-key-sub">' + esc(keySub(k)) + "</span></span>" + btn("replace", "pencil", tw("kb.replace_one", { name: k.name })) +
      btn("delete", "trash-2", tw("kb.del_one", { name: k.name }), " danger") + "</div>" + open + "</div>";
  }

  /** The Apps page card. `st` = {keys, encryption, adding, open: {name, mode}}. */
  function cardHtml(st) {
    var keys = st.keys || [], o = st.open || {};
    var add = st.adding
      ? '<form class="kb-open kb-add-form" data-kb-form="add"><div class="kb-field"><label class="kb-label" for="kbn">' + ic("pencil") +
        "<span>" + esc(tw("kb.name")) + '</span></label><input class="kb-in kb-name" id="kbn" type="text" maxlength="64" autocomplete="off" ' +
        'autocapitalize="characters" autocorrect="off" spellcheck="false" placeholder="OPENAI_API_KEY"></div>' +
        fieldHtml(tw("kb.value"), "kbv", false).replace("<code>", "<span>").replace("</code>", "</span>") +
        '<div class="kb-row-err" role="alert" hidden></div><div class="kb-btns"><button type="button" class="mp-btn" data-kb="close">' +
        esc(tw("ted.cancel")) + '</button><button type="submit" class="mp-btn primary">' + esc(tw("kb.save")) + "</button></div></form>"
      : "";
    return '<div class="prov-card conn-card kb-card"><div class="prov-head"><span class="conn-ico">' + ic("key-round") + "</span>" +
      '<div class="prov-info"><div class="prov-name">' + esc(tw("kb.card_title")) + infoBtn() + '</div><div class="prov-status">' +
      esc(keys.length ? tw("kb.count", { n: keys.length }) : tw("kb.none")) + "</div></div>" +
      '<button type="button" class="mp-btn acc-add" data-kb="add" aria-label="' + esc(tw("kb.add")) + '">' + ic("plus") + "<span>" + esc(tw("kb.add")) +
      "</span></button></div>" + infoBody(esc(tw("kb.card_info"))) +
      (st.encryption === false ? '<div class="kb-warn">' + esc(tw("kb.no_enc")) + "</div>" : "") + add +
      (keys.length ? '<div class="kb-keys">' + keys.map(function (k) { return rowHtml(k, o.name === k.name ? o.mode : ""); }).join("") + "</div>" : "") +
      "</div>";
  }

  var pure = { askFor: askFor, filled: filled, savedMessage: savedMessage, keySub: keySub, boxHtml: boxHtml, barHtml: barHtml,
    rowHtml: rowHtml, cardHtml: cardHtml };
  if (typeof module !== "undefined" && module.exports) module.exports = pure;
  if (typeof document === "undefined") return;

  // ---- server ----
  function call(url, body) {
    var opts = { credentials: "same-origin" };
    if (body) { opts.method = "POST"; opts.headers = { "Content-Type": "application/json" }; opts.body = JSON.stringify(body); }
    return fetch(url, opts).then(function (r) { return r.json(); }).then(function (d) {
      if (!d || !d.ok) throw new Error((d && d.error) || tw("kb.fail"));
      return d;
    }, function () { throw new Error(tw("kb.fail")); });
  }

  // ---- fields (masked text, not type=password: style.css data-secret): eye button, and a pasted key of several lines (a PEM file) keeps its line breaks ----
  function wireField(root) {
    root.querySelectorAll(".kb-line").forEach(function (line) {
      var eye = line.querySelector(".kb-eye");
      eye.onclick = function () {
        var on = eye.getAttribute("aria-pressed") !== "true", el = line.querySelector(".kb-in");
        eye.setAttribute("aria-pressed", on);
        eye.innerHTML = ic(on ? "eye-off" : "eye");
        eye.title = tw(on ? "kb.hide" : "kb.show");
        eye.setAttribute("aria-label", eye.title);
        el.setAttribute("data-secret", on ? "shown" : "");
      };
      line.querySelector(".kb-in").addEventListener("paste", function (e) {
        var text = e.clipboardData ? e.clipboardData.getData("text") : "";
        if (!/\S[\r\n]+\s*\S/.test(text)) return;
        e.preventDefault();
        var area = roomy(this, text.trim());
        area.focus();
        area.dispatchEvent(new Event("input", { bubbles: true }));
      });
    });
  }
  function roomy(input, text) {
    var area = document.createElement("textarea");
    area.id = input.id;
    area.className = input.className + " kb-area";
    area.rows = 3;
    area.spellcheck = false;
    ["autocomplete", "autocapitalize", "data-kb-name", "data-secret"].forEach(function (k) { area.setAttribute(k, input.getAttribute(k) || ""); });
    area.value = text;
    input.value = "";
    input.replaceWith(area);
    return area;
  }
  function wipe(root) { root.querySelectorAll(".kb-in").forEach(function (el) { el.value = ""; }); }

  // ---- asking ----
  var asks = [];          // boxes waiting, every chat
  var box = null;         // the open box: {ask, wrap, close}
  var bar = null;

  function sid() { try { return window.JavisChatApi ? window.JavisChatApi.sid() : ""; } catch (e) { return ""; } }

  function typing() {
    var a = document.activeElement;
    return !!a && (a.isContentEditable || /^(INPUT|TEXTAREA)$/.test(a.tagName)) && !!String(a.value || a.textContent || "").trim();
  }
  function covered() { return !!document.querySelector('[aria-modal="true"]'); }

  function show() {
    var ask = askFor(asks, sid());
    if (box && (!ask || box.ask.id !== ask.id)) box.close();
    if (bar) { bar.remove(); bar = null; }
    var composer = document.getElementById("hudVoice");
    if (!ask || !composer) return;
    bar = document.createElement("div");
    bar.className = "kb-bar";
    bar.kbId = ask.id;
    bar.innerHTML = barHtml(ask);
    bar.querySelector(".kb-bar-open").onclick = function () { open(ask); };
    bar.querySelector(".kb-bar-x").onclick = function () {
      drop(ask.id);
      call("/key-box/action", { action: "skip", id: ask.id }).catch(function () {});
    };
    composer.insertBefore(bar, composer.firstChild);
  }

  function drop(id) {
    asks = asks.filter(function (a) { return a.id !== id; });
    show();
  }

  function open(ask) {
    var kept = box && box.ask.session_id === ask.session_id ? box.values() : {};      // one more key asked for meanwhile
    if (box) box.close();
    var before = document.activeElement, busy = false;
    var wrap = document.createElement("div");
    wrap.className = "ted-wrap kb-wrap";
    wrap.innerHTML = boxHtml(ask);
    document.body.appendChild(wrap);
    wireField(wrap);
    var form = wrap.querySelector("form"), err = wrap.querySelector(".ted-err"), save = wrap.querySelector(".ted-save");
    var values = function () {
      return filled([].map.call(wrap.querySelectorAll(".kb-in"), function (el) {
        return { name: el.getAttribute("data-kb-name"), value: el.value };
      }));
    };
    var refresh = function () { save.disabled = busy || !Object.keys(values()).length; };
    var close = function () {
      if (!box || box.wrap !== wrap) return;
      box = null;
      wipe(wrap);
      wrap.remove();
      window.removeEventListener("keydown", onKey, true);
      try { if (before && before.isConnected) before.focus({ preventScroll: true }); } catch (e) {}
    };
    function onKey(e) {
      if (e.key === "Escape" && !document.querySelector(".info-pop")) { e.preventDefault(); e.stopPropagation(); close(); return; }
      if (e.key === "Enter" && e.target.tagName === "INPUT" && e.target.value.trim() && next(wrap)) { e.preventDefault(); return; }
      if (e.key !== "Tab") return;
      var all = [].filter.call(wrap.querySelectorAll("button,input,textarea"), function (x) { return !x.disabled; });
      var first = all[0], last = all[all.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    }
    box = { ask: ask, wrap: wrap, close: close, values: values };
    window.addEventListener("keydown", onKey, true);      // on window: before info-tip.js closes its own popup
    wrap.addEventListener("input", refresh);
    wrap.querySelector(".ted-x").onclick = wrap.querySelector(".ted-cancel").onclick = close;
    // A stray tap beside the box does not throw away a pasted key.
    wrap.querySelector(".ted-scrim").onclick = function () { if (!Object.keys(values()).length) close(); };
    form.onsubmit = function (e) {
      e.preventDefault();
      var given = values();
      if (busy || !Object.keys(given).length) return;
      busy = true; err.hidden = true; refresh();
      call("/key-box/action", { action: "answer", id: ask.id, values: given }).then(function (d) {
        close();
        drop(ask.id);
        tell(ask, d.saved || []);
      }, function (e2) {
        busy = false; err.hidden = false; err.textContent = e2.message; refresh();
      });
    };
    wrap.querySelectorAll(".kb-in").forEach(function (el) {
      var v = kept[el.getAttribute("data-kb-name")] || "";
      if (/\n/.test(v)) roomy(el, v); else el.value = v;
    });
    refresh();
    next(wrap);
  }

  /** Focus the first empty line. False when every line has something in it. */
  function next(root) {
    var el = [].filter.call(root.querySelectorAll(".kb-in"), function (x) { return !x.value.trim(); })[0];
    if (el) el.focus();
    return !!el;
  }

  /** Tell the chat the key is there, so the work goes on. A draft in the composer stays the owner's. Files or a quote
   *  waiting there would go along with any message, so then the words are put in front of the draft for the owner to send. */
  function tell(ask, saved) {
    if (!saved.length || sid() !== ask.session_id || !window.JavisChatApi) return;
    var input = document.getElementById("chatInput"), draft = input ? input.value : "", said = savedMessage(ask, saved);
    var waiting = !!document.querySelector("#attachBar.has-items");
    if (!waiting) window.JavisChatApi.send(said);
    if (input && (draft || waiting)) {
      input.value = waiting ? (said + "\n" + draft).trim() : draft;
      input.dispatchEvent(new Event("input", { bubbles: true }));
    }
  }

  function sync(frame) {
    var gone = frame.key_box.length < asks.length;
    asks = frame.key_box;
    var ask = askFor(asks, sid()), again = box && ask && box.ask.session_id === ask.session_id;
    // The same chat asks for one more key while its box is open: draw it again with what was typed.
    if (ask && (again ? box.ask.id !== ask.id : frame.new === ask.id && document.visibilityState === "visible" && !typing() && !covered())) open(ask);
    show();
    if (gone && host) load();
  }

  // ---- the card on the Apps page ----
  var host = null, state = { keys: [], adding: false, open: null };

  function load() {
    var el = host;
    return call("/key-box").then(function (d) {
      if (host === el) { state.keys = d.keys; state.encryption = d.encryption; draw(); }
    }, function () { if (host === el && !state.keys.length) el.innerHTML = ""; });
  }

  function draw() {
    if (!host || !host.isConnected) { host = null; return; }
    // Somebody is typing a key into the card: a refresh from outside must not empty the field.
    if (host.contains(document.activeElement) && typing()) return;
    host.innerHTML = cardHtml(state);
    wireField(host);
    host.querySelectorAll("[data-kb]").forEach(function (b) { b.onclick = function () { act(b); }; });
    host.querySelectorAll("form").forEach(function (f) {
      f.onsubmit = function (e) { e.preventDefault(); submit(f); };
      var el = f.querySelector(".kb-in");
      if (el) el.focus();
    });
  }

  function put(d) { wipe(host); state = { keys: d.keys, encryption: d.encryption, adding: false, open: null }; draw(); }

  function act(b) {
    var kind = b.getAttribute("data-kb"), row = b.closest("[data-kb-key]"), name = row ? row.getAttribute("data-kb-key") : "";
    if (kind === "delete-yes") {
      b.disabled = true;
      call("/key-box/action", { action: "delete", name: name }).then(put, function (e) { fail(row, e); b.disabled = false; });
      return;
    }
    wipe(host);
    var same = state.open && state.open.name === name && state.open.mode === kind;
    state.open = kind === "close" || kind === "add" || same ? null : { name: name, mode: kind };
    state.adding = kind === "add" ? !state.adding : false;
    draw();
  }

  function submit(f) {
    var adding = f.getAttribute("data-kb-form") === "add", row = f.closest("[data-kb-key]");
    var btn = f.querySelector('[type="submit"]'), value = f.querySelector(".kb-line .kb-in").value;
    btn.disabled = true;
    call("/key-box", {
      name: adding ? f.querySelector(".kb-name").value : row.getAttribute("data-kb-key"), value: value, replace: !adding,
    }).then(put, function (e) { fail(f, e); btn.disabled = false; });
  }

  function fail(root, e) {
    var line = root.querySelector(".kb-row-err");
    if (line) { line.hidden = false; line.textContent = e.message; }
  }

  function mount(el) {
    host = el || null;
    state = { keys: [], adding: false, open: null };
    return host ? load() : Promise.resolve();
  }

  window.addEventListener("javis:sessions-changed", function () {
    var ask = askFor(asks, sid());
    if ((ask ? ask.id : "") !== (bar && bar.isConnected ? bar.kbId : "")) show();
  });

  // The socket came back after a break: a box may have been answered on another screen meanwhile.
  window.addEventListener("javis:team-event", function (e) {
    if (asks.length && e.detail && e.detail.type === "team_resync") {
      call("/key-box").then(function (d) { sync({ key_box: d.asks }); }, function () {});
    }
  });

  window.JavisKeyBox = { sync: sync, mount: mount };
})();
