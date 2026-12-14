/* Download a whole folder as a .zip, and say so while the server is still zipping (owner, 2026-12-14).

   A folder download has two waits. First the server measures the folder (/files/zip?probe=1), then the browser asks for
   the .zip and the server builds ALL of it before it sends the first byte. During that second wait the browser shows
   nothing: no download bar yet, and the page looked as if the tap had been lost. The toolbar button did say "Zipping",
   but only during the measuring, and on a phone that button sits inside a closed menu.

   Now one note at the bottom of the screen covers both waits, from every place that starts a folder download (the
   Files toolbar, a folder row, the Vault tree's menu). It says how many files and how big, and it goes away when the
   download really starts. The page cannot see a download start, so the request carries a short token and the server
   answers with a cookie named after it (server/main.py zip_dir_response): the note leaves when that cookie shows up.
   It also leaves on a tap, and after ten minutes at the latest. On an iPhone the .zip opens in a new window over the
   app (chat-render.js), which shows its own loading, so the note there stays a few seconds only.

   Lazy group "folderdl": console.js calls start() from _dlFolder. */
(function () {
  "use strict";

  var POLL_MS = 500;
  var CAP_MS = 10 * 60 * 1000;
  var IOS_MS = 4000;
  var ASK_ABOVE_MB = 200;
  var measuring = false;   // a second tap while the folder is being measured does nothing
  var watch = null;        // stops the note of the download being prepared

  function newToken() { return (Math.random().toString(36) + "00000000").slice(2, 10); }
  function cookieName(token) { return "jvdl_" + token; }
  function hasCookie(all, token) { return ("; " + String(all || "")).indexOf("; " + cookieName(token) + "=") >= 0; }
  function megabytes(bytes) { var mb = (Number(bytes) || 0) / 1048576; return mb < 10 ? mb.toFixed(1) : mb.toFixed(0); }
  function isIOS(nav) {
    nav = nav || {};
    return /iP(hone|ad|od)/.test(nav.userAgent || "") || (nav.platform === "MacIntel" && nav.maxTouchPoints > 1);
  }

  function note(doc, text) {
    var n = doc.getElementById("dlNote");
    if (!n) {
      n = doc.createElement("div");
      n.id = "dlNote";
      n.className = "mp-toast dl-note";
      n.setAttribute("role", "status");
      doc.body.appendChild(n);
    }
    n.textContent = text;
    return n;
  }

  // o: { url, name, go }. url is the /files/zip address of the folder, go(url) starts a browser download.
  // Tests pass win and doc. Resolves to what happened: "started", "busy", "error", "empty" or "declined".
  async function start(o) {
    var win = o.win || window, doc = o.doc || document, t = win.t;
    if (measuring) return "busy";
    if (watch) watch();                       // an earlier note gives way to this download
    measuring = true;
    var n = note(doc, t("cs.fm_zipping"));
    var drop = function () { measuring = false; if (n.parentNode) n.parentNode.removeChild(n); };
    var d = {};
    try {
      var r = await win.fetch(o.url + "&probe=1");
      d = await r.json().catch(function () { return {}; });
    } catch (e) { drop(); win.alert(t("cs.dl_read_err") + e.message); return "error"; }
    if (d.error) { drop(); win.alert(d.error); return "error"; }
    if (!d.files) { drop(); win.alert(t("cs.dl_empty", { ten: o.name })); return "empty"; }
    var mb = megabytes(d.bytes);
    if ((d.bytes || 0) / 1048576 > ASK_ABOVE_MB && !win.confirm(t("cs.dl_confirm", { ten: o.name, so: d.files, mb: mb }))) {
      drop(); return "declined";
    }
    measuring = false;
    n.textContent = t("cs.dl_zipping", { ten: o.name, so: d.files, mb: mb });
    var token = newToken(), since = Date.now(), cap = isIOS(win.navigator) ? IOS_MS : CAP_MS, timer = 0;
    var stop = function () {
      if (watch !== stop) return;
      watch = null;
      win.clearInterval(timer);
      if (n.parentNode) n.parentNode.removeChild(n);
      doc.cookie = cookieName(token) + "=; Max-Age=0; path=/";
    };
    watch = stop;
    n.onclick = stop;
    o.go(o.url + "&t=" + token);
    timer = win.setInterval(function () {
      if (hasCookie(doc.cookie, token) || Date.now() - since > cap) stop();
    }, POLL_MS);
    return "started";
  }

  var api = { start: start, hasCookie: hasCookie, cookieName: cookieName, megabytes: megabytes, isIOS: isIOS, newToken: newToken };
  if (typeof window !== "undefined") window.JavisFolderDownload = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})();
