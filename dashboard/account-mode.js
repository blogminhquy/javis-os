/* account-mode.js - who is signed in on this browser: the owner, or another account (a member) (E2, 2026-12-17).

   Javis Team lets the owner give other people their own sign-in. Their dashboard is the same page, held to what they
   were granted: the brain picker lists only their brains with no create, upload, delete, rename, export or reorder,
   the Account page is theirs (linked Telegram and Zalo chats, menu order), and the menu follows their own order.
   Every module that draws one of those asks here, once, instead of each reading /auth/status again.

   - JavisAccount.ready: a promise of {user, owner, member}. A page that is not signed in, or a server that cannot be
     reached, reads as the owner: that is what the page did before, and every route still checks on the server.
   - JavisAccount.member(): the answer once known (false until then).
   - <html class="is-member"> while a member is signed in, for the few CSS rules that differ.

   modeOf is pure and tested in node (tests/js/test_account_mode.js). No em dash here. */
(function (root) {
  "use strict";

  function modeOf(status) {
    var user = String((status && status.user) || "");
    var member = !!user && user !== "owner" && !!(status && status.authed);
    return { user: user, owner: !member, member: member };
  }

  var api = { modeOf: modeOf };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (!root || typeof document === "undefined") return;

  var state = modeOf(null);
  api.member = function () { return state.member; };
  api.user = function () { return state.user; };
  api.ready = (root.fetch ? root.fetch("/auth/status", { credentials: "same-origin" })
    .then(function (r) { return r && r.ok ? r.json() : null; })
    .catch(function () { return null; }) : Promise.resolve(null))
    .then(function (s) {
      state = modeOf(s);
      try { document.documentElement.classList.toggle("is-member", state.member); } catch (e) {}
      return state;
    });
  root.JavisAccount = api;
})(typeof window !== "undefined" ? window : null);
