/* ai-share-slot.js - AI accounts for staff on the owner's Models page and on a person's own one (2026-12-22,
   server/ai_accounts.py).

   The core keeps who holds each AI account and asks the permission provider who may use it. A plugin that runs AI
   accounts for staff (a Javis Business version that supports it) draws who may use each account with its own script, `/ext/<slug>/ai.js`,
   which defines window.JBAI. This file only finds that script (GET /me/ai-accounts) and gives it a place:

   - the owner's Models page (`mountCards`): the popup of every card that holds AI accounts. A plugin with
     `JBAI.decorate` writes on the core's own rows, so each account is listed once (2026-12-27). It gets the popup's
     account section, where it fills `[data-share-tag]` (a short tag after the name), `[data-share-sub]` (more words on
     the state line), `[data-share-warn]` (one warning strip), puts its own rows for the ⋯ of an account on
     `li._shareMenu` ([{ic, label, sub, run}]) and may open its form to add an account in `[data-share-form]`.
     A plugin without it draws its own list under the core's, as before;
   - a person's own Models page (`staff`, member-models.js, 2026-12-27; before, a card of their Account page): the same
     hooks through `JBAI.decorateStaff`. A plugin without it draws its own list in place of the core's rows.

   With no such plugin (`on` false) nothing is drawn and no script loads. The hooks handed to JBAI sign in through the
   core's own plan sign-in routes (/plan-accounts/login-*): `link({provider, choice})` starts one and gives its link,
   `finish(code, choice)` sends Claude's code or waits for ChatGPT and Grok, which finish on their own page (their
   device code is shown under the part). Antigravity is never signed in from here by a member. */
(function (root) {
  "use strict";

  var cache = { at: 0, info: null, wait: null };
  var scripts = {};
  var TTL = 15000;

  function t(key, vars) { return root.t ? root.t(key, vars) : key; }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function getJson(url) {
    return fetch(url, { credentials: "same-origin" }).then(function (r) { return r.json(); });
  }
  function postJson(url, body) {
    return fetch(url, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
                        body: JSON.stringify(body || {}) })
      .then(function (r) { return r.json().catch(function () { return { ok: false }; }); });
  }

  // Whether a plugin runs AI accounts for staff now, and which script draws it. Asked again after a short while.
  function info(fresh) {
    if (!fresh && cache.info && Date.now() - cache.at < TTL) return Promise.resolve(cache.info);
    if (cache.wait) return cache.wait;
    cache.wait = getJson("/me/ai-accounts").then(function (d) {
      cache.info = d && d.ok ? d : { on: false, cards: [] };
      cache.at = Date.now();
      return cache.info;
    }, function () { return { on: false, cards: [] }; }).then(function (d) { cache.wait = null; return d; });
    return cache.wait;
  }

  // The plugin's script, once per page. Only a path of a plugin page is ever loaded.
  function script(src) {
    if (!/^\/ext\/[a-z0-9][a-z0-9._-]{0,63}\/ai\.js$/.test(String(src || ""))) return Promise.reject(new Error("bad"));
    if (root.JBAI && scripts[src] === "done") return Promise.resolve(root.JBAI);
    if (scripts[src] && scripts[src].then) return scripts[src];
    scripts[src] = new Promise(function (ok, no) {
      var s = document.createElement("script");
      s.src = src;
      s.async = true;
      s.onload = function () { scripts[src] = "done"; if (root.JBAI) ok(root.JBAI); else no(new Error("no JBAI")); };
      s.onerror = function () { delete scripts[src]; no(new Error("load")); };
      document.head.appendChild(s);
    });
    return scripts[src];
  }

  function sleep(ms) { return new Promise(function (ok) { setTimeout(ok, ms); }); }

  // The hooks JBAI calls for one card. `codeEl` shows a device code (ChatGPT, Grok) while a sign-in waits.
  function hooks(provider, codeEl, onDone) {
    var cur = null;
    function showCode(code) {
      if (!codeEl) return;
      codeEl.hidden = !code;
      codeEl.innerHTML = code ? esc(t("aislot.code")) + ' <b class="ais-code-v">' + esc(code) + "</b>" : "";
    }
    function fail(d) { throw new Error((d && d.error) || t("aislot.err")); }
    return {
      link: function (arg) {
        var choice = (arg && arg.choice) || {};
        return postJson("/plan-accounts/login-start", { provider: provider, label: choice.name || "", choice: choice })
          .then(function (d) {
            if (!d || d.ok === false) fail(d);
            if (d.connected) { cur = null; showCode(""); if (onDone) onDone(); return { url: "" }; }
            cur = d;
            showCode(d.code || "");
            return { url: d.url || "" };
          });
      },
      finish: function (code) {
        if (!cur || !cur.account_id) return Promise.reject(new Error(t("aislot.not_started")));
        var aid = cur.account_id;
        var end = function (d) { cur = null; showCode(""); if (onDone) onDone(); return d; };
        if (provider === "anthropic-cli") {
          return postJson("/plan-accounts/login-code", { provider: provider, account_id: aid, code: code })
            .then(function (d) { if (!d || !d.ok) fail(d); return end(d); });
        }
        // ChatGPT and Grok finish on their own page; Xong waits a little for it.
        var tries = 0;
        var poll = function () {
          return getJson("/plan-accounts/login-poll?provider=" + encodeURIComponent(provider) + "&account_id=" +
                         encodeURIComponent(aid)).then(function (d) {
            if (d && d.connected) return end(d);
            if (d && d.ok === false) fail(d);
            if (++tries >= 10) throw new Error(t("aislot.not_yet"));
            return sleep(3000).then(poll);
          });
        };
        return poll();
      }
    };
  }

  function part(host, pid, card, data, JBAI, mayAdd) {
    var box = document.createElement("div");
    box.className = "ais-part";
    var code = document.createElement("p");
    code.className = "ais-code";
    code.hidden = true;
    host.appendChild(box);
    host.appendChild(code);
    var h = mayAdd ? hooks(pid, code, function () { if (view && view.redraw) view.redraw(); }) : {};
    var view = JBAI.accounts(box, pid, data, h);
    return view;
  }

  // The owner's Models page: the account section of each card's popup. `again` draws the tab anew.
  var drawing = 0;               // the newest call wins: an older answer landing late must not write old words over it
  function mountCards(el, again) {
    if (!el) return Promise.resolve(false);
    var mine = ++drawing;
    return info().then(function (d) {
      el.querySelectorAll(".ais-slot").forEach(function (x) { x.remove(); });
      if (!d.on || !d.script) return false;
      return script(d.script).then(function (JBAI) {
        return JBAI.load().then(function (data) {
          if (!data || !data.supported || !el.isConnected || mine !== drawing) return false;
          (d.cards || []).forEach(function (c) {
            var panel = el.querySelector('.ord-panel[data-panel="' + c.id + '"]');
            var sec = panel && panel.querySelector('[data-sec="acc"]');
            if (!sec) return;
            if (typeof JBAI.decorate === "function") {
              JBAI.decorate(sec, c.id, data, { signin: !!c.signin, again: again || function () {} });
              return;
            }
            var host = document.createElement("div");
            host.className = "ais-slot ais-card";      // .ais-card: the plugin's list leaves out its own "Accounts" title
            host.innerHTML = "<h5>" + esc(t("aislot.who")) + "</h5>";
            sec.appendChild(host);
            // Its "Add account" also asks who may use it, so the core's button would be a second one.
            // A card its list cannot add to (Antigravity) keeps the core's.
            part(host, c.id, c, data, JBAI, c.signin);
            var add = sec.querySelector("[data-addacc]");
            if (add && host.querySelector('[data-jb="add"]')) add.hidden = true;
          });
          return true;
        });
      });
    }).catch(function () { return false; });
  }

  // A person's own Models page (member-models.js): the plugin's data, the plan cards this person may add an account to,
  // and `card(sec, provider, again)`, which lets the plugin write on one card of that page: names and tags on the
  // rows, the rows of their own accounts in the ⋯, the form behind "Add account". null without such a plugin.
  function staff() {
    return info(true).then(function (d) {
      if (!d.on || !d.script) return null;
      return script(d.script).then(function (JBAI) {
        return JBAI.load().then(function (data) {
          if (!data || !data.supported) return null;
          var may = data.own_accounts !== true ? [] : (d.cards || []).filter(function (c) {
            return c.signin && (data.may_add || []).indexOf(c.id) >= 0;
          }).map(function (c) { return c.id; });
          return { data: data, may: may, card: function (sec, pid, again) {
            var mayAdd = may.indexOf(pid) >= 0, add = sec.querySelector("[data-addacc]"), rows = sec.querySelector(".ord-accts");
            if (add) add.hidden = !mayAdd;
            if (typeof JBAI.decorateStaff === "function") {
              JBAI.decorateStaff(sec, pid, data, { signin: mayAdd, again: again });
              return;
            }
            // An older pack only knows its own list: that one, with its own "Add account".
            if (rows) rows.hidden = true;
            if (add) add.hidden = true;
            var host = document.createElement("div");
            host.className = "ais-card";
            sec.insertBefore(host, sec.querySelector(".ord-acts") || null);
            part(host, pid, null, data, JBAI, mayAdd);
          } };
        });
      });
    }).catch(function () { return null; });
  }

  root.JavisAiSlot = { info: info, mountCards: mountCards, staff: staff, hooks: hooks };
})(window);
