/* Pasting or dropping a file in Chatbot > Conversations (#2158).

   Reported: a picture pasted (Ctrl+V) or dragged into the reply box of a customer chat did not join that reply. It went
   into the main chat, which listens for paste on the whole document and for drop on the whole window, although the main
   chat was hidden behind the page.

   Two halves are checked by running the real code on stubs:
   1. the reply box takes a pasted or dropped file itself (the same list as its + button), stops the event, is marked
      data-localdrop, and keeps a Facebook comment thread to pictures, like its + button;
   2. the main chat ignores a pasted or dropped file while it is off screen, and still takes one on the Javis screen and
      on the pages that borrow it (Chat, Coding, Workspace mark the body "on-chat").

   Run: node tests/js/test_conversations_paste_drop.js */
"use strict";
const fs = require("fs");
const path = require("path");
const root = path.join(__dirname, "..", "..");
const read = (f) => fs.readFileSync(path.join(root, "dashboard", f), "utf8");
const conv = read("conversations.js");
const app = read("app.js");
const css = read("console.css");

const fails = [];
function check(name, cond, more) {
  console.log((cond ? "ok   " : "FAIL ") + name + (!cond && more !== undefined ? "  [" + JSON.stringify(more) + "]" : ""));
  if (!cond) fails.push(name);
}
const tick = () => new Promise((r) => setTimeout(r, 0));

// ---- 1. The reply box of a customer chat ----
const start = conv.indexOf("  function grabFile(f) {");
const end = conv.indexOf("  function addFiles(c, list) {");
check("conversations.js has its own paste and drop code", start > 0 && end > start);
check("the compose wiring hands the reply box to it",
  /plusIn\.onchange = function \(\) \{ addFiles\(c, plusIn\.files\); \};\s*(\/\/[^\n]*\s*)?wireFileDrop\(c, box\.querySelector\("\.ht-compose"\)\);/.test(conv));
check("the reply box shows where a file will land, like the Teams composer", /\.ht-compose\.is-drop\b/.test(css));

function element() {
  const attrs = {}, cls = new Set();
  return {
    attrs, cls,
    setAttribute(k, v) { attrs[k] = v; },
    classList: { add: (c) => cls.add(c), remove: (c) => cls.delete(c), contains: (c) => cls.has(c) },
  };
}
function fakeFile(name, type) {
  const bytes = new Uint8Array([1, 2, 3]);
  return { name, type, size: 3, lastModified: 1, arrayBuffer: () => Promise.resolve(bytes.buffer) };
}
function event(extra) {
  const e = Object.assign({ prevented: false, stopped: false }, extra);
  e.preventDefault = () => { e.prevented = true; e.defaultPrevented = true; };
  e.stopPropagation = () => { e.stopped = true; };
  return e;
}
function pasteEvent(files, text) {
  const items = files.map((f) => ({ kind: "file", getAsFile: () => f }));
  if (text) items.push({ kind: "string", getAsFile: () => null });
  return event({ clipboardData: { items } });
}
function dragEvent(files) {
  return event({ dataTransfer: { types: files ? ["Files"] : ["text/plain"], files: files || [], dropEffect: "" } });
}

if (start > 0 && end > start) {
  let mode = "any", alerts = [];
  const added = [];
  const make = new Function("fileMode", "privOn", "addFiles", "alert", "window", "File",
    conv.slice(start, end) + "\nreturn { wireFileDrop: wireFileDrop };");
  class StubFile { constructor(parts, name, opt) { this.name = name; this.type = opt.type; this.size = parts[0].byteLength; this.copied = true; } }
  const api = make(() => mode, () => false, (c, list) => added.push(...Array.from(list)), (m) => alerts.push(m),
    { t: (k, v) => k + ":" + ((v && v.ten) || "") }, StubFile);
  const chat = { id: "c1" };
  const box = element();
  api.wireFileDrop(chat, box);

  (async () => {
    check("the reply box is a data-localdrop zone, so the main chat's drop leaves it alone", "data-localdrop" in box.attrs);

    let e = pasteEvent([fakeFile("anh.png", "image/png")]);
    box.onpaste(e); await tick(); await tick();
    check("a pasted picture joins the reply's files", added.length === 1 && added[0].name === "anh.png", added);
    check("... copied while the event runs (phones drop the file afterwards)", added[0] && added[0].copied === true);
    check("... and the event stops there: the main chat never sees it", e.prevented && e.stopped);

    added.length = 0;
    e = pasteEvent([], "plain words");
    box.onpaste(e);
    check("pasting words is left to the browser", !e.prevented && !e.stopped && added.length === 0);

    added.length = 0;
    const enter = dragEvent([fakeFile("bao-gia.pdf", "application/pdf")]);
    box.ondragenter(enter);
    check("dragging a file over the box marks it", box.cls.has("is-drop"));
    const over = dragEvent([fakeFile("bao-gia.pdf", "application/pdf")]);
    box.ondragover(over);
    check("... and lets the browser drop there", over.prevented && over.dataTransfer.dropEffect === "copy");
    e = dragEvent([fakeFile("bao-gia.pdf", "application/pdf")]);
    box.ondrop(e); await tick(); await tick();
    check("a dropped file joins the reply's files", added.length === 1 && added[0].name === "bao-gia.pdf", added);
    check("... the event stops there", e.prevented && e.stopped);
    check("... and the mark goes", !box.cls.has("is-drop"));

    added.length = 0;
    e = dragEvent(null);
    box.ondrop(e);
    check("dropping dragged words is left alone", !e.prevented && added.length === 0);

    // A Facebook comment thread sends pictures only, like its + button.
    added.length = 0; alerts = []; mode = "image";
    box.onpaste(pasteEvent([fakeFile("anh.jpg", "image/jpeg"), fakeFile("hop-dong.docx", "application/msword")]));
    await tick(); await tick();
    check("a comment thread keeps the picture", added.length === 1 && added[0].name === "anh.jpg", added);
    check("... and says why the document was not added", alerts.length === 1 && /ht\.file_img_only:hop-dong\.docx/.test(alerts[0]), alerts);

    // Nothing can be sent with this reply (a private reply, a channel without files).
    added.length = 0; alerts = []; mode = "";
    box.onpaste(pasteEvent([fakeFile("anh.png", "image/png")]));
    await tick(); await tick();
    check("where no file can be sent, nothing is added", added.length === 0 && alerts.length === 0);

    mainChat();
  })().catch((err) => { check("the reply box code ran", false, String(err && err.stack || err)); mainChat(); });
} else {
  mainChat();
}

// ---- 2. The main chat ignores files while it is off screen ----
function mainChat() {
  const fnSrc = (app.match(/function mainChatOnScreen\(\) \{[\s\S]*?\n\}/) || [""])[0];
  const pasteSrc = (app.match(/document\.addEventListener\("paste", \(e\) => \{[\s\S]*?\n\}\);/) || [""])[0];
  const dropSrc = (app.match(/window\.addEventListener\("drop", \(e\) => \{[\s\S]*?\n\}\);/) || [""])[0];
  check("app.js has mainChatOnScreen", fnSrc.length > 0);
  check("the paste handler asks it first", /^document\.addEventListener\("paste", \(e\) => \{\s*if \(e\.defaultPrevented \|\| !mainChatOnScreen\(\)\) return;/.test(pasteSrc));
  check("the drop handler asks it before attaching", /if \(!mainChatOnScreen\(\)\) return;[\s\S]*uploadFile\(f\)/.test(dropSrc));
  // The reply box stops its drop, so the window's bubbling drop handler never runs. Without a capture-phase reset the
  // drag count stayed at 1 and the next drag over the Javis screen left the full-screen overlay stuck over every button.
  const resetSrc = (app.match(/window\.addEventListener\("drop", \(\) => \{[^\n]*\}, true\);/) || [""])[0];
  check("every drop resets the drag count and the overlay in the capture phase, even one a local zone stops",
    /dragDepth = 0;/.test(resetSrc) && /dropOverlay\.classList\.remove\("show"\)/.test(resetSrc));
  if (resetSrc) {
    const state = { depth: 1, shown: true };
    const listeners = [];
    new Function("window", "dropOverlay", "state",
      "let dragDepth = state.depth;\n" + resetSrc + "\nwindow.fire(); state.depth = dragDepth;")(
      { addEventListener: (ev, fn, capture) => listeners.push({ ev, fn, capture }), fire() { listeners.forEach((l) => l.fn()); } },
      { classList: { remove: () => { state.shown = false; } } }, state);
    check("... and running it clears both", listeners.length === 1 && listeners[0].capture === true
      && state.depth === 0 && state.shown === false, state);
  }
  check("... after stopping the browser from opening the file in place of Javis",
    dropSrc.indexOf("e.preventDefault()") > 0 && dropSrc.indexOf("e.preventDefault()") < dropSrc.indexOf("if (!mainChatOnScreen()) return;"));

  if (fnSrc && pasteSrc) {
    let page = "home";
    const bodyCls = new Set();
    const uploaded = [];
    let pasteHandler = null;
    const document = {
      body: { classList: { contains: (c) => bodyCls.has(c) } },
      addEventListener: (ev, fn) => { if (ev === "paste") pasteHandler = fn; },
    };
    new Function("document", "nguCanhTrang", "chupFile", "uploadFile", "chatInput", "window",
      fnSrc + "\n" + pasteSrc)(document, () => page, (f) => Promise.resolve(f), (f) => uploaded.push(f), {}, {});
    const paste = async (prevented) => {
      const e = pasteEvent([fakeFile("anh.png", "image/png")]);
      if (prevented) e.preventDefault();
      e.target = {};
      pasteHandler(e);
      await tick();
      return e;
    };
    (async () => {
      await paste();
      check("on the Javis screen a pasted picture still goes to the main chat", uploaded.length === 1);

      uploaded.length = 0; page = "chatbots";
      const e = await paste();
      check("on Chatbot > Conversations it does not", uploaded.length === 0 && !e.prevented);

      uploaded.length = 0; page = "chat"; bodyCls.add("on-chat");
      await paste();
      check("on the Chat page (it borrows the main chat) it does", uploaded.length === 1);

      uploaded.length = 0; page = "workspace";
      await paste();
      check("on the Workspace page, which borrows it too, it does", uploaded.length === 1);

      uploaded.length = 0; page = "home"; bodyCls.clear();
      await paste(true);
      check("a paste another box already took is left alone", uploaded.length === 0);

      finish();
    })().catch((err) => { check("the main chat code ran", false, String(err && err.stack || err)); finish(); });
  } else {
    finish();
  }
}

function finish() {
  if (fails.length) { console.log("\n" + fails.length + " FAIL"); process.exit(1); }
  console.log("\nAll passed.");
}
