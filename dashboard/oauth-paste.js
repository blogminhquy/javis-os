/* oauth-paste.js - finish a sign-in whose provider only returns to this machine's own address (#2289), on demand.
 *
 * A sign-in server that refuses Javis's public address (the Webcake Landing web sign-in) still takes the loopback one,
 * so /connect/oauth/start answers `paste: true` and the provider sends the browser to http://127.0.0.1/... Off the
 * machine running Javis that page does not load, and its address is the only way back: the owner pastes it here and
 * POST /connect/oauth/paste finishes the sign-in. console.js `openOauthPaste` loads this file (lazy group
 * "oauthpaste") only then, so the start-up code does not carry a dialog almost nobody opens.
 *
 *   window.JavisOauthPaste.open(done)   done(): called once the connection is saved, to redraw the Apps page.
 */
(function () {
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function tw(k) { return window.t ? window.t(k) : k; }
  function ic(name, opts) { return typeof window.ic === "function" ? window.ic(name, opts) : ""; }

  async function post(url, obj) {
    try {
      var r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" },
                                 body: JSON.stringify(obj || {}) });
      return await r.json();
    } catch (e) {
      return { ok: false, error: String(e) };
    }
  }

  function open(done) {
    var M = window.JavisConnModal;
    if (!M) return;
    var m = M.open(M.head(esc(tw("cs.cn_paste_head")))
      + '<div class="conn-form"><div class="mp-note">' + esc(tw("cs.cn_paste_note"))
      + (window.JavisInfo ? window.JavisInfo.pair(esc(tw("cs.cn_paste_why")), tw("info.more")) : "") + "</div>"
      + '<label class="mcp-lb">' + esc(tw("cs.cn_paste_lbl"))
      + '<input class="js-input" id="opUrl" autocomplete="off" spellcheck="false" placeholder="'
      + esc(tw("cs.cn_paste_ph")) + '"></label>'
      + '<button class="mp-btn primary" id="opGo">' + esc(tw("cs.cn_paste_go")) + "</button></div>"
      + '<div class="mp-foot"><span class="mp-note" id="opErr"></span><button class="mp-btn" data-act="close">'
      + esc(tw("common.close")) + "</button></div>");
    var go = m.querySelector("#opGo"), err = m.querySelector("#opErr"), box = m.querySelector("#opUrl");
    go.onclick = async function () {
      var url = box.value.trim();
      if (!url) { err.textContent = tw("cs.cn_paste_empty"); return; }
      go.disabled = true;
      err.textContent = tw("settings.checking");
      var res = await post("/connect/oauth/paste", { url: url });
      go.disabled = false;
      if (res && /^https?:\/\//i.test(res.retry_url || "")) {
        // The provider turned a permission down and Javis asks again without it: a new sign-in, pasted the same way.
        window.open(res.retry_url, "_blank");
        box.value = "";
        err.textContent = tw("cs.cn_paste_again");
        return;
      }
      if (!res || !res.ok) {
        err.innerHTML = window.Icons ? window.Icons.warn((res && res.error) || tw("app.err_cap"))
          : esc((res && res.error) || tw("app.err_cap"));
        return;
      }
      err.innerHTML = ic("check", { cls: "ic-ok" }) + " " + esc(tw("cs.cn_paste_done"));
      setTimeout(function () { M.close(); if (done) done(); }, 1200);
    };
  }

  window.JavisOauthPaste = { open: open };
})();
