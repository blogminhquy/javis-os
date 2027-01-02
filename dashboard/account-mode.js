/* account-mode.js - who is signed in on this browser: the owner, or another account (a member) (E2, 2026-12-17).

   Javis Business lets the owner give other people their own sign-in. Their dashboard is the same page, held to what they
   were granted: the brain picker lists only their brains with no create, upload, delete, rename, export or reorder,
   the Account page is theirs (linked Telegram and Zalo chats, menu order), and the menu follows their own order.
   Every module that draws one of those asks here, once, instead of each reading /auth/status again.

   - JavisAccount.ready: a promise of {user, owner, member}. A page that is not signed in, or a server that cannot be
     reached, reads as the owner: that is what the page did before, and every route still checks on the server.
   - JavisAccount.member(): the answer once known. Known at once since 2026-12-17: the server marks the page it serves
     to a member (`member` in the javis-fresh block, main.root), so a module can skip its owner-only start-up reads
     synchronously, before its first request.
   - <html class="is-member"> while a member is signed in, for the CSS rules that hide owner-only widgets.

   Member dashboard (2026-12-17): a member's page never asks an owner route. MEMBER_ROUTES lists the routes a member
   may call (the "member" routes of server/route_access.json and the public ones the page uses;
   tests/python/test_member_dashboard.py keeps it equal to that file). For a member only, window.fetch answers any
   other same-origin route with the server's own 403 shape without sending it, so a module that was not taught about
   members behaves exactly as it did on a refused request, with no request in the network log or console. The owner's
   fetch is never wrapped. The modules that poll skip their owner reads themselves (console.js boot, freshness.js,
   notifications.js, rail-unread.js, status-line.js); this is the net under them.

   The hint is wrong only on sw.js's offline copy of "/" from another account: a failed /auth/status read is retried,
   and a real mode that differs reloads once (needsReload). Since 2026-12-31 the same goes for the account itself
   (otherAccount): one member's page in front of another, or a page kept from the sign-in screen, is asked again.

   Viewing as somebody (2026-12-31, server/account_view.py): `view` of javis-fresh is there while this browser shows
   another account's screen, and that page is a member's page like any other. Every request then names the view it was
   drawn for (X-Javis-View, and ?view= on the chat socket), so the server never takes a page for someone it does not
   show; an answer the view held back is explained by account-view.js (lazy group "accountview", which also draws the
   bar), and a page whose view is over loads again.
   - JavisAccount.view(): {id, user, name, test, label} or null.
   - JavisAccount.viewAs(userId, {label, back}): open somebody's screen; `back` is the address to return to.

   modeOf, routeOk, needsReload, otherAccount, otherView, avatarUrl are pure and tested in node (tests/js/test_rail_layout.js, tests/js/test_member_dashboard.js). */
(function (root) {
  "use strict";

  var MEMBER_ROUTES = [
    // member
    "GET /me/brains", "GET /me/channel-links", "POST /me/channel-link", "POST /me/channel-links/remove",
    "GET /me/prefs", "POST /me/prefs", "GET /ui/plugin-menu", "GET /me/page-slots", "POST /upload", "GET /upload/raw", "GET /files/raw",
    "GET /me/sessions", "POST /me/sessions/new", "GET /me/sessions/{session_id}", "GET /me/sessions/{session_id}/messages",
    "GET /me/chat/models", "GET /me/chat/route", "GET /me/sessions/{session_id}/meta", "POST /me/sessions/{session_id}/model",
    "POST /me/sessions/{session_id}/reasoning",
    "POST /me/sessions/{session_id}/rename", "POST /me/sessions/{session_id}/delete", "GET /me/inbox",
    "POST /me/inbox/read", "GET /app-version", "GET /sw.js",
    "POST /me/avatar", "POST /me/avatar/remove", "GET /accounts/{user_id}/avatar",
    "POST /me/password", "GET /me/background", "POST /me/background/cancel", "POST /me/background/switch",
    "GET /me/customer-inbox", "GET /me/customer-inbox/{conv_id}/messages", "POST /me/customer-inbox/{conv_id}/reply",
    "GET /me/ai-accounts", "GET /me/models", "POST /me/models", "GET /plan-accounts/login-poll", "POST /plan-accounts/login-cancel",
    "POST /plan-accounts/login-code", "POST /plan-accounts/login-start",
    "GET /me/agents", "POST /me/agents/delete", "GET /me/agents/get", "POST /me/agents/save", "POST /me/agents/pin",
    "GET /me/agents/avatar/{name}", "GET /me/chat-search", "POST /me/sessions/{session_id}/read", "GET /me/channel-bots", "POST /me/channel-bots/{bot_id}",
    "GET /me/brain/managed", "GET /me/brain/bots", "POST /me/brain/bots/new", "POST /me/brain/bots/{bot_id}/update",
    "POST /me/brain/bots/{bot_id}/enable", "POST /me/brain/bots/{bot_id}/delete", "POST /me/brain/bots/{bot_id}/try",
    "GET /me/brain/bots/{bot_id}/log", "GET /me/brain/bots/{bot_id}/chats", "GET /me/brain/channels",
    "POST /me/brain/channels/new", "POST /me/brain/channels/{account_id}/update", "POST /me/brain/channels/{account_id}/delete",
    "GET /me/brain/connections", "POST /me/brain/connections/new", "POST /me/brain/connections/{conn_id}/update",
    "POST /me/brain/connections/{conn_id}/test", "POST /me/brain/connections/{conn_id}/delete",
    "GET /me/brain/settings", "POST /me/brain/settings",
    "POST /view/start",
    // the Team page (server/team_access.py decides what a person needs for each)
    "DELETE /me/teams/{team_id}", "DELETE /me/teams/{team_id}/members/{agent_key}",
    "DELETE /me/teams/{team_id}/people/{user_id}", "GET /me/teams", "GET /me/teams/agents", "GET /me/teams/unread",
    "GET /me/teams/{team_id}", "GET /me/teams/{team_id}/messages", "GET /me/teams/{team_id}/people",
    "GET /me/teams/{team_id}/picture/{name}", "GET /me/teams/{team_id}/queue", "GET /me/teams/{team_id}/search",
    "GET /me/teams/{team_id}/shared", "GET /me/teams/{team_id}/shared/{file_id}", "PATCH /me/teams/{team_id}",
    "POST /me/teams", "POST /me/teams/{team_id}/join", "POST /me/teams/{team_id}/leader",
    "POST /me/teams/{team_id}/leave", "POST /me/teams/{team_id}/members", "POST /me/teams/{team_id}/messages",
    "POST /me/teams/{team_id}/messages/{message_id}/takedown", "POST /me/teams/{team_id}/mute",
    "POST /me/teams/{team_id}/opened", "POST /me/teams/{team_id}/people",
    "POST /me/teams/{team_id}/people/{user_id}/role", "POST /me/teams/{team_id}/read",
    "POST /me/teams/{team_id}/uploads",
    "GET /me/tasks", "POST /me/tasks/{op}", "GET /team-tasks", "GET /team-tasks/cards", "POST /team-tasks/{op}",
    // public, used by the page
    "GET /", "GET /auth/status", "POST /auth/logout", "POST /view/stop", "GET /brand-logo", "GET /brand-icon", "GET /brand-theme.css",
    "GET /favicon.ico", "GET /pet-icon", "GET /health", "GET /domain/auto",
  ];
  // Mounted files and plugin pages: the server and the plugin decide those themselves.
  var OPEN_PREFIXES = ["/static/", "/ext/", "/.well-known/", "/s/"];

  function templateRe(tpl) {
    var src = String(tpl).replace(/[.*+?^$()|[\]\\]/g, "\\$&")
      .replace(/\{[a-z_]+:path\}/g, ".+")
      .replace(/\{[a-z_]+\}/g, "[^/]+");
    return new RegExp("^" + src + "$");
  }
  var COMPILED = MEMBER_ROUTES.map(function (k) {
    var i = k.indexOf(" ");
    return { method: k.slice(0, i), re: templateRe(k.slice(i + 1)) };
  });

  // May a member call this route? method as sent (HEAD reads as GET), path without the query.
  function routeOk(method, path) {
    var m = String(method || "GET").toUpperCase();
    if (m === "HEAD") m = "GET";
    var p = String(path || "");
    if (OPEN_PREFIXES.some(function (x) { return p.indexOf(x) === 0; })) return true;
    return COMPILED.some(function (r) { return r.method === m && r.re.test(p); });
  }

  function modeOf(status) {
    var user = String((status && status.user) || "");
    var member = !!user && user !== "owner" && !!(status && status.authed);
    return { user: user, owner: !member, member: member };
  }

  // A real /auth/status answer that differs from the page's hint (no answer never reloads).
  function needsReload(hint, status) {
    return !!status && typeof status === "object" && modeOf(status).member !== !!hint;
  }

  // The page was served to another account than the one signed in now (`account` of javis-fresh against the one of
  // /auth/status, main._copies_of). Not signed in, or a side that names none: nothing to compare.
  function otherAccount(page, status) {
    return typeof page === "string" && !!(status && status.authed && status.account) && status.account !== page;
  }

  // The page shows a view the browser is not in any more, or the reverse: it was drawn for someone else.
  function otherView(page, status) {
    var of = function (x) { return String((x && x.view && x.view.id) || ""); };
    return !!(status && status.authed) && of(page) !== of(status);
  }

  // Own profile picture (2026-12-20): an address of the shape profile_picture.url gives, else "".
  function avatarUrl(u) {
    return typeof u === "string" && /^\/accounts\/[a-z0-9][a-z0-9_-]{0,39}\/avatar\?v=[0-9a-f]{20}$/.test(u) ? u : "";
  }

  var api = { modeOf: modeOf, routeOk: routeOk, needsReload: needsReload, otherAccount: otherAccount, otherView: otherView, avatarUrl: avatarUrl, MEMBER_ROUTES: MEMBER_ROUTES,
    OPEN_PREFIXES: OPEN_PREFIXES };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (!root || typeof document === "undefined") return;

  var hint = false, avatar = "", fresh;
  try { fresh = JSON.parse(document.getElementById("javis-fresh").textContent); hint = fresh.member === true; } catch (e) {}
  avatar = avatarUrl(fresh && fresh.me_avatar);
  var state = { user: "", owner: !hint, member: hint };
  var held = [];
  var view = fresh && fresh.view && fresh.view.id ? fresh.view : null;

  // account-view.js, loaded when a view is open or about to be.
  function viewUi() {
    return Promise.resolve(root.JavisNapCham && root.JavisNapCham.cho("accountview")).then(function () { return root.JavisAccountView || null; });
  }
  // What the server said to a page of a view: `body` is the JSON of a 403 or 409. `pressed`: a plugin's page, whose
  // presses this page does not see, says that somebody pressed.
  function answered(body, pressed) {
    if (body && body.blocked === "view_changed") reloadOnce(true);
    else if (body && body.blocked === "view") viewUi().then(function (ui) { if (ui) ui.held(body, pressed); });
  }
  function named(input, init) {
    var h = new Headers((init && init.headers) || (input && typeof input === "object" && input.headers) || {});
    h.set("X-Javis-View", view.id);
    return Object.assign({}, init, { headers: h });
  }

  function mark() {
    try { document.documentElement.classList.toggle("is-member", state.member); } catch (e) {}
  }
  function guardFetch() {
    var real = root.fetch;
    if (typeof real !== "function" || real.__memberGuard) return;
    var guarded = function (input, init) {
      if (state.member) {
        try {
          var url = new URL(typeof input === "string" ? input : (input && input.url) || String(input), location.href);
          var method = (init && init.method) || (input && typeof input === "object" && input.method) || "GET";
          if (url.origin === location.origin && !routeOk(method, url.pathname)) {
            if (held.length < 200) held.push(String(method).toUpperCase() + " " + url.pathname);
            return Promise.resolve(new Response(JSON.stringify({ error: "forbidden", blocked: "access", need: "owner" }),
              { status: 403, headers: { "Content-Type": "application/json" } }));
          }
          if (view && url.origin === location.origin) {
            return real.call(this, input, named(input, init)).then(function (r) {
              if (r && (r.status === 403 || r.status === 409)) r.clone().json().then(answered).catch(function () {});
              return r;
            });
          }
        } catch (e) {}
      }
      return real.apply(this, arguments);
    };
    guarded.__memberGuard = true;
    root.fetch = guarded;
  }

  api.avatar = function () { return avatar; };
  api.setAvatar = function (u) { avatar = avatarUrl(u); };
  api.member = function () { return state.member; };
  api.user = function () { return state.user; };
  // The owner routes this page did not send (for diagnostics and the Playwright check).
  api.held = function () { return held.slice(); };
  if (hint) { mark(); guardFetch(); }
  var RELOAD_KEY = "javis.account.reloaded";
  function readStatus() {
    return root.fetch ? root.fetch("/auth/status", { credentials: "same-origin" })
      .then(function (r) { return r && r.ok ? r.json() : null; })
      .catch(function () { return null; }) : Promise.resolve(null);
  }
  // At most once a minute (no loop), and never over unsent text in the chat box, unless `anyway`: a page whose view is
  // over can do nothing with that text.
  function reloadOnce(anyway) {
    try {
      var box = document.getElementById("chatInput");
      if (!anyway && box && String(box.value || "").trim()) return false;
      var at = Number(sessionStorage.getItem(RELOAD_KEY) || 0);
      if (Date.now() - at < 60000) return false;
      sessionStorage.setItem(RELOAD_KEY, String(Date.now()));
      root.location.reload();
      return true;
    } catch (e) { return false; }
  }
  // The hint is never undone by a failed read: a member page that cannot reach /auth/status stays a member page.
  function apply(s) {
    if (!s) return state;
    var kept = root.JavisChatCache;      // held: the copies here are of another account than this kept page (chat-cache.js)
    if (otherView(fresh, s) && reloadOnce(true)) return state;
    if ((needsReload(hint, s) || otherAccount(fresh && fresh.account, s) || (s.authed && kept && kept.held && kept.held()))
      && reloadOnce()) return state;
    state = modeOf(s);
    mark();
    if (state.member) guardFetch();
    return state;
  }
  function retry(n) {
    setTimeout(function () {
      readStatus().then(function (s) { if (s) apply(s); else if (n < 20) retry(n + 1); });
    }, Math.min(2000 * Math.pow(2, n), 30000));
  }
  api.ready = readStatus().then(function (s) {
    if (!s) retry(0);
    return apply(s);
  });
  // After a refused chat socket: the page may be of a view that is over (app.js _checkLoginAfterRefusal).
  api.check = apply;
  api.view = function () { return view; };
  api.answered = answered;
  api.viewAs = function (userId, o) { return viewUi().then(function (ui) { return ui ? ui.start(userId, o) : null; }); };
  if (view) {
    document.documentElement.classList.add("is-viewing");
    var draw = function () { viewUi().then(function (ui) { if (ui) ui.bar(view); else setTimeout(draw, 3000); }); };
    document.addEventListener("DOMContentLoaded", draw);
  }
  root.JavisAccount = api;
})(typeof window !== "undefined" ? window : null);
