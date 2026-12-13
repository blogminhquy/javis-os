/* quick-note.js - quick notes.

   The "Notes" item of the Connections group on the rail (console.js calls toggle()), or Alt+N, opens a small box;
   Ctrl+Enter saves. Each note is APPENDED to a notes file at the root of the open brain (its name is the
   qnote.file string, "Ghi chú nhanh.md" in Vietnamese), as one line:
     - 2026-12-11 17:40 · text
   The file is read before it is written: only a 404 counts as "no file yet". Any other error (network, a file too
   big) STOPS without writing, since writing then would wipe the earlier notes.
   From other code: window.JavisQuickNote.add("text") / .open() / .close() / .toggle() / .view().
   Strings live in dashboard/i18n/{vi,en}.json under "qnote.*". */
(function (root) {
  "use strict";
  var doc = root.document;
  if (!doc || root.JavisQuickNote) return;

  function t(k, vars) {
    var key = "qnote." + k;
    return typeof root.t === "function" ? root.t(key, vars) : key;
  }
  function file() { return t("file"); }
  function header() { return "---\ntype: inbox\ntags: [quick-note]\n---\n\n# " + t("heading") + "\n\n"; }

  function brain() {
    try { return root.currentBrainPath ? root.currentBrainPath() : "brain"; } catch (e) { return "brain"; }
  }
  function stamp(d) {
    d = d || new Date();
    var p = function (n) { return String(n).padStart(2, "0"); };
    return d.getFullYear() + "-" + p(d.getMonth() + 1) + "-" + p(d.getDate()) + " " + p(d.getHours()) + ":" + p(d.getMinutes());
  }

  // ---- look ----
  var css = doc.createElement("style");
  css.textContent = [
    "#jqnBox{position:fixed;left:50%;top:18%;transform:translateX(-50%);z-index:2147483001;width:380px;max-width:calc(100vw - 32px);",
    "background:var(--panel,rgba(8,18,28,.96));color:var(--text,#dff6ff);border:1px solid var(--accent,#00d4ff);",
    "border-radius:12px;box-shadow:0 8px 30px rgba(0,0,0,.45);padding:12px;display:none;font:inherit}",
    "#jqnBox.open{display:block}",
    "#jqnBox .jqn-h{display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;",
    "font-weight:600;letter-spacing:.5px;color:var(--accent,#00d4ff)}",
    "#jqnBox .jqn-x{background:none;border:0;color:inherit;cursor:pointer;font-size:16px;opacity:.7}",
    "#jqnBox textarea{width:100%;box-sizing:border-box;min-height:90px;resize:vertical;border-radius:8px;",
    "border:1px solid rgba(0,212,255,.3);background:rgba(0,212,255,.05);color:inherit;padding:8px;font:inherit;outline:none}",
    "#jqnBox textarea:focus{border-color:var(--accent,#00d4ff)}",
    "#jqnBox .jqn-f{display:flex;justify-content:space-between;align-items:center;margin-top:8px;font-size:12px;opacity:.85}",
    "#jqnBox .jqn-save{border:1px solid var(--accent,#00d4ff);background:rgba(0,212,255,.12);color:var(--accent,#00d4ff);",
    "border-radius:6px;padding:6px 14px;cursor:pointer;font-weight:600}",
    "#jqnBox .jqn-save:disabled{opacity:.5;cursor:default}",
    "#jqnBox .jqn-view{border:0;background:none;color:inherit;text-decoration:underline;cursor:pointer;padding:6px 8px;font:inherit}",
    "#jqnBox .jqn-msg{min-height:1em}",
    "html[data-theme=light] #jqnBox{background:#fff;color:#0b2530}"
  ].join("");
  doc.head.appendChild(css);

  var box = doc.createElement("div");
  box.id = "jqnBox";
  box.setAttribute("role", "dialog");
  box.innerHTML = '<div class="jqn-h"><span class="jqn-title"></span><button class="jqn-x" type="button">' + (typeof root.ic === "function" ? root.ic("x") : "") + '</button></div>'
    + '<textarea data-esc></textarea>'
    + '<div class="jqn-f"><span class="jqn-msg"></span><span><button class="jqn-view" type="button"></button> '
    + '<button class="jqn-save" type="button"></button></span></div>';

  var ta = box.querySelector("textarea"), msg = box.querySelector(".jqn-msg"), save = box.querySelector(".jqn-save");
  var viewBtn = box.querySelector(".jqn-view"), closeBtn = box.querySelector(".jqn-x");

  // Labels are set on every open, so a change of language shows the next time the box opens.
  function paint() {
    box.setAttribute("aria-label", t("title"));
    box.querySelector(".jqn-title").textContent = t("title");
    closeBtn.title = t("close");
    ta.placeholder = t("ph");
    viewBtn.textContent = t("view");
    viewBtn.title = t("view_hint", { file: file() });
    save.textContent = t("save");
  }
  function say(text, bad) { msg.textContent = text || ""; msg.style.color = bad ? "var(--danger,#ff6b6b)" : ""; }
  function open() { paint(); box.classList.add("open"); say(t("into", { file: file() })); setTimeout(function () { ta.focus(); }, 0); }
  function close() { box.classList.remove("open"); }
  function toggle() { box.classList.contains("open") ? close() : open(); }

  // ---- save: read the file, append one line, write it back ----
  var busy = false;
  async function add(text) {
    text = String(text == null ? ta.value : text).trim();
    if (!text || busy) return false;
    busy = true; save.disabled = true; say(t("saving"));
    try {
      var b = brain(), name = file(), current;
      var r = await fetch("/files/read?brain=" + encodeURIComponent(b) + "&path=" + encodeURIComponent(name));
      if (r.status === 404) current = header();
      else {
        var d = await r.json().catch(function () { return {}; });
        if (!r.ok || d.error || d.content == null) throw new Error("read");
        current = String(d.content);
      }
      if (current && !current.endsWith("\n")) current += "\n";
      var line = "- " + stamp() + " · " + text.replace(/\r?\n/g, "\n  ") + "\n";
      var fd = new FormData();
      fd.append("brain", b); fd.append("path", name); fd.append("content", current + line);
      var w = await fetch("/files/write", { method: "POST", body: fd });
      if (!w.ok) throw new Error("write");
      if (text === ta.value.trim()) ta.value = "";
      say(t("saved"));
      try { doc.getElementById("vtRefresh") && doc.getElementById("vtRefresh").click(); } catch (e) {}
      return true;
    } catch (e) {
      say(t("fail"), true);
      return false;
    } finally { busy = false; save.disabled = false; }
  }

  closeBtn.addEventListener("click", close);
  save.addEventListener("click", function () { add(); });
  // Opens the notes file in the Vault's own editor (console.js window.JavisOpenVaultPath).
  function view() {
    close();
    if (typeof root.JavisOpenVaultPath === "function") root.JavisOpenVaultPath(file());
    else if (typeof root.JavisOpenNote === "function") root.JavisOpenNote(file());
  }
  viewBtn.addEventListener("click", view);
  ta.addEventListener("keydown", function (e) {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); add(); }
    else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); }
  });
  doc.addEventListener("keydown", function (e) {
    if (e.altKey && !e.ctrlKey && !e.metaKey && !e.shiftKey && e.code === "KeyN") { e.preventDefault(); toggle(); }
  });

  function mount() { doc.body.appendChild(box); }
  if (doc.body) mount(); else doc.addEventListener("DOMContentLoaded", mount);

  root.JavisQuickNote = { add: add, open: open, close: close, toggle: toggle, view: view };
})(typeof window !== "undefined" ? window : globalThis);
