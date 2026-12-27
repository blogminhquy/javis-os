/* zalo-style.js - the colours and sizes of a bot's Zalo reply, drawn in the inbox.
   Loaded with the two inbox pages only (lazy groups "hoithoai" and "memberinbox"). Test: tests/js/test_chat_render.js. */
(function () {
  "use strict";

  // Zalo text styles a bot writes as {orange:...} or {big:...} (server/zalo_markup.py turns them into colours for
  // Zalo). The inbox keeps the reply as written, so it draws them the same way. `html` takes finished markdown HTML:
  // code and tag attributes are passed over, and what sits inside the braces is already escaped.
  var ZALO_STYLE = "\\{(red|orange|yellow|green|big|small):([^{}\\n]+?)\\}";
  function zaloStyleHtml(html) {
    var out = String(html || ""), before, n = 0;
    do {
      before = out;
      out = out.replace(new RegExp("<pre[\\s\\S]*?<\\/pre>|<code[\\s\\S]*?<\\/code>|<[^>]*>|" + ZALO_STYLE, "g"),
        function (m, name, body) { return name ? '<span class="zs-' + name + '">' + body + "</span>" : m; });
    } while (out !== before && ++n < 3);      // styles nest: {big:{red:...}}
    return out;
  }
  function zaloStylePlain(text) {
    var out = String(text || ""), before, n = 0;
    do { before = out; out = out.replace(new RegExp(ZALO_STYLE, "g"), "$2"); } while (out !== before && ++n < 3);
    return out;
  }

  var api = { html: zaloStyleHtml, plain: zaloStylePlain };
  if (typeof window !== "undefined") window.JavisZaloStyle = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})();
