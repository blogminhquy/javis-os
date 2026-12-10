/* chat-search-jump.js - a chat-history search result opens the chat at the message that matched (#2231).

   Before, a click on a result opened the chat at its newest message: in a long chat the match sat pages up and the
   owner had to scroll and hunt for it. /sessions/search already returns, per hit, the matched message's time (`ts`,
   epoch seconds) and a snippet with the matched words between >>> and <<<. So:

     - open the chat the usual way (window.JavisSessions.open, which the Coding page wraps), then stop that open's pin
       to the bottom (JavisSessions.hold), or a late animation frame pulls the view back down after the jump;
     - load older pages (JavisSessions.older) until the hit's time is drawn: app.js stamps each stored message it draws
       with data-ts;
     - pick the drawn message at that time, else the nearest one before it (a hit on a tool step, which the chat does
       not draw, lands on the message before it);
     - mark the matched word in it the way a tapped quote marks its source (quote-jump.js); when the word is not found
       there (the search can match a longer word, or the snippet has no marks), scroll to the message and flash it.

   Loaded on demand (lazy group "chatjump" in index.html): the history list (sessions-ui.js) calls in through
   JavisNapCham.goi. Used by every history list: the Chat page, an assistant's history on the Partners page and the
   Coding page. The pure parts (termOf, pick) are tested with node: tests/js/test_chat_search_jump.js. */
(function () {
  "use strict";

  var MAX_PAGES = 40;   // older pages loaded at most while looking for the hit (30 messages each)
  var EPS = 0.0005;     // a stamped time can be rounded to the millisecond (a chat redrawn from this browser's copy)
  var SKIP = 'button, script, style, svg, input, textarea, select, .code-head, [aria-hidden="true"]';
  var FLASH_MS = 2600;

  // The words to mark: the first ones the server marked in the snippet, else what was typed in the search box.
  function termOf(snippet, query) {
    var m = />>>([\s\S]*?)<<</.exec(String(snippet || ""));
    return ((m && m[1].trim()) || String(query || "")).trim();
  }

  // Index of the message to land on in `times` (stamped times, oldest first): the one at exactly that time (two
  // messages saved in the same millisecond are told apart), else the last one before it, else the first one (the hit
  // is older than everything drawn). -1 for an empty list.
  function pick(times, want) {
    if (!times.length) return -1;
    var at = 0;
    for (var i = 0; i < times.length; i++) {
      if (Math.abs(Number(times[i]) - want) < 1e-6) return i;
      if (Number(times[i]) <= want + EPS) at = i;
    }
    return at;
  }

  function flash(el) {
    try { el.scrollIntoView({ block: "center" }); } catch (e) { /* detached */ }
    el.classList.remove("quote-flash");
    void el.offsetWidth;   // restart the animation when the same message is flashed twice in a row
    el.classList.add("quote-flash");
    setTimeout(function () { el.classList.remove("quote-flash"); }, FLASH_MS);
  }

  // Opens chat `id` at the search hit `hit` ({ts, snippet}); `query` is what was typed. Resolves true once it landed.
  async function openAt(id, hit, query) {
    var S = window.JavisSessions;
    if (!S) return false;
    await S.open(id);
    var want = Number(hit && hit.ts) || 0;
    var area = document.getElementById("chatArea");
    if (!want || !area || S.current() !== id) return false;
    if (S.hold) S.hold();
    var drawn = function () { return Array.prototype.slice.call(area.querySelectorAll(".msg[data-ts]")); };
    for (var i = 0; i < MAX_PAGES && S.older; i++) {
      var list = drawn();
      if (list.length && Number(list[0].dataset.ts) <= want + EPS) break;
      if (!(await S.older()) || S.current() !== id) break;
    }
    if (S.current() !== id) return false;   // the owner opened another chat meanwhile
    var msgs = drawn();
    var at = pick(msgs.map(function (el) { return el.dataset.ts; }), want);
    if (at < 0) return false;
    var target = msgs[at];
    var J = window.JavisQuoteJump, term = termOf(hit && hit.snippet, query);
    if (J && term) {
      // The landing message first, then its nearest neighbours in time (the match may be in the one next to it).
      var near = msgs.filter(function (el) { return el !== target; }).sort(function (a, b) {
        return Math.abs(Number(a.dataset.ts) - want) - Math.abs(Number(b.dataset.ts) - want);
      });
      var cands = [target].concat(near.slice(0, 2));
      var rootsOf = function (el) { return [el.querySelector(".bubble") || el]; };
      var found = null;
      try { found = J.locate(cands, J.fold(J.visible(term)), rootsOf, SKIP); } catch (e) { found = null; }
      // Hand over to quote-jump only when the words are there: its "not found" note would be wrong here.
      if (found && await J.go({ quote: term, candidates: function () { return cands; }, roots: rootsOf, scroller: area,
                                beforeScroll: function () { if (S.hold) S.hold(); }, flashClass: "quote-flash" })) {
        return true;
      }
    }
    flash(target);
    return true;
  }

  var API = { termOf: termOf, pick: pick, openAt: openAt, MAX_PAGES: MAX_PAGES };
  if (typeof window !== "undefined") window.JavisChatJump = API;
  if (typeof module !== "undefined" && module.exports) module.exports = API;
})();
