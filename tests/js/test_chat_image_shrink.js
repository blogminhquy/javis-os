/* Pictures get smaller before they go up from a chat box, and again for a Claude Cloud message.

       node tests/js/test_chat_image_shrink.js

   Owner, 2026-12-27: Javis does not need full quality pictures. What breaks silently:
     1. A picture the browser cannot read, or one that comes out heavier, must still go up as it was.
     2. Safari cannot write WebP and hands back a PNG several times the weight of the photo.
     3. The file name must follow the real type, or the server and the model read a wrong image.
     4. claude.ai takes about 3 MB of pictures per message: only then a smaller copy is uploaded. */
const fs = require("fs");
const path = require("path");
const vm = require("node:vm");

const ROOT = path.join(__dirname, "..", "..");
const D = (f) => fs.readFileSync(path.join(ROOT, "dashboard", f), "utf8");
const fails = [];
const check = (name, cond, extra) => {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || !extra ? "" : " - " + extra));
  if (!cond) fails.push(name);
};

const blob = (type, size, name) => ({ type, size, name });

// A browser: a canvas whose files weigh `weigh(type, w, h)` bytes, and an image decoder.
function browser({ weigh, webp = true, decode = () => ({ width: 4000, height: 3000 }), respond, load = true } = {}) {
  const log = { boxes: [], fills: 0, posts: [], groups: [] };
  const canvas = () => ({
    getContext: () => ({ drawImage() {}, fillRect() { log.fills++; } }),
    toBlob(cb, type) {
      log.boxes.push([this.width, this.height]);
      const real = type === "image/webp" && !webp ? "image/png" : type;
      cb(blob(real, weigh(real, this.width, this.height)));
    },
  });
  const window = {
    addEventListener() {},
    createImageBitmap: async (file) => {
      const size = decode(file);
      if (!size) throw new Error("decode");
      return Object.assign({ close() {} }, size);
    },
  };
  const document = { createElement: (t) => (t === "canvas" ? canvas() : {}), addEventListener() {}, body: { appendChild() {} } };
  class FormData { constructor() { this.f = {}; } append(k, v, n) { this.f[k] = v; if (n) this.f.name = n; } }
  class XMLHttpRequest {
    constructor() { this.upload = {}; }
    open() {}
    send(fd) {
      log.posts.push(fd.f);
      const r = respond ? respond(fd.f) : { status: 200, text: JSON.stringify({ ok: true, name: "up-" + fd.f.name }) };
      setImmediate(() => { this.status = r.status; this.responseText = r.text; this.onload(); });
    }
  }
  const ctx = vm.createContext({ window, document, FormData, XMLHttpRequest, setInterval, clearInterval, setTimeout, clearTimeout,
    URL: {}, Promise, Date, Math, fetch: async (u) => ({ ok: true, blob: async () => blob("image/webp", 2000000, u) }) });
  vm.runInContext(D("note-images.js"), ctx);
  vm.runInContext(D("chat-upload.js"), ctx);
  // nap-cham.js: a group that failed to load still calls fn, one that hangs never does.
  window.JavisNapCham = { goi: async (group, fn) => {
    if (load === "hangs") return new Promise(() => {});
    if (load && !log.groups.includes(group)) vm.runInContext(D("picture-shrink.js"), ctx);
    log.groups.push(group);
    return fn();
  } };
  return { U: window.JavisUpload, P: () => window.JavisPicture, log };
}
const flat = (n) => () => n;

(async () => {
  // ---- 1. before the upload ----
  {
    const { U, log } = browser({ weigh: flat(300000) });
    const r = await U.shrink(blob("image/jpeg", 4000000), "IMG_1.JPG");
    check("a photo becomes a WebP", r.file.type === "image/webp" && r.file.size === 300000);
    check("the name follows the real type", r.name === "IMG_1.webp", r.name);
    check("the longest edge is 1920", log.boxes[0].join() === "1920,1440", String(log.boxes[0]));
    const s = await U.shrink(blob("image/png", 900000), "a.b.png");
    check("only the last extension changes", s.name === "a.b.webp", s.name);
  }
  {
    const { U, log } = browser({ weigh: flat(9000), decode: () => ({ width: 200, height: 100 }) });
    const f = blob("image/png", 4000);
    const r = await U.shrink(f, "icon.png");
    check("CANARY: heavier than before, the original goes up", r.file === f && r.name === "icon.png");
    for (const [type, name] of [["image/gif", "a.gif"], ["image/svg+xml", "a.svg"], ["image/webp", "a.webp"], ["text/plain", "a.txt"], ["", "clip.mp4"]]) {
      log.boxes.length = 0;
      const o = blob(type, 5000000), k = await U.shrink(o, name);
      check(name + " is left alone", k.file === o && k.name === name && !log.boxes.length);
    }
  }
  {
    const { U } = browser({ weigh: flat(1), decode: () => null });
    const f = blob("image/png", 4000), h = blob("image/heic", 4000);
    check("a picture the browser cannot read goes up as it was", (await U.shrink(f, "a.png")).file === f);
    check("so does an iPhone HEIC", (await U.shrink(h, "a.HEIC")).name === "a.HEIC");
  }
  {
    const { U } = browser({ weigh: flat(900000) });
    const r = await U.shrink(blob("image/heic", 700000), "a.HEIC");
    check("a readable HEIC is converted even when it grows: other browsers and models cannot open it", r.name === "a.webp", r.name);
  }
  {
    const { U, log } = browser({ webp: false, weigh: (t) => (t === "image/png" ? 5000000 : 400000) });
    const r = await U.shrink(blob("image/jpeg", 3000000), "a.jpg");
    check("CANARY: Safari writes a photo as JPEG, not as a heavy PNG", r.file.type === "image/jpeg" && r.name === "a.jpg" && r.file.size === 400000);
    const p = blob("image/png", 3000000), q = await U.shrink(p, "logo.png");
    check("a PNG may be transparent, so it never becomes a JPEG there", q.file === p && !log.fills);
  }
  {
    const f = blob("image/png", 4000), att = [{ name: "a.webp", size: 9000000, kind: "image" }];
    const stuck = browser({ weigh: flat(1), load: "hangs" });
    check("CANARY: a picture that never finishes does not hold the upload", (await stuck.U.shrink(f, "a.png", 5)).file === f);
    const lost = browser({ weigh: flat(1), load: false });
    check("picture-shrink.js did not load: the original goes up", (await lost.U.shrink(f, "a.png")).file === f);
    check("...and a Claude Cloud message keeps its pictures", (await lost.U.fit(att, "b")).join() === "a.webp");
    const calm = browser({ weigh: flat(1) });
    await calm.U.shrink(blob("application/pdf", 9), "a.pdf");
    check("a file that is no picture fetches nothing", !calm.log.groups.length);
    await calm.U.shrink(f, "a.png");
    check("a picture fetches the group \"picture\"", calm.log.groups.join() === "picture", calm.log.groups.join());
  }

  // ---- 2. a Claude Cloud message ----
  const att = (name, size, kind = "image") => ({ name, size, kind, file: blob("image/webp", size, name), url: "/upload/raw?name=" + name });
  {
    const { U, log } = browser({ weigh: flat(1) });
    const names = await U.fit([att("a.webp", 1000000), att("b.webp", 1900000), att("big.txt", 9000000, "file")], "brain");
    check("under the limit nothing is uploaded again", names.join() === "a.webp,b.webp,big.txt" && !log.posts.length);
  }
  {
    const { U, log } = browser({ weigh: (t, w) => w * 700 });
    const names = await U.fit([att("a.webp", 2500000), att("s.webp", 200000), att("n.txt", 10, "file"), att("b.webp", 2500000)], "brain");
    check("only the heavy pictures get a smaller copy, in the same order", names.join() === "up-a.webp,s.webp,n.txt,up-b.webp", names.join());
    const total = 200000 + log.posts.reduce((n, p) => n + p.file.size, 0);
    check("together they fit", total <= 3000000 && log.posts.length === 2, String(total));
    check("the copy names its brain", log.posts.every((p) => p.brain === "brain"));
  }
  {
    const { U, log } = browser({ weigh: (t, w) => w * 700 });
    const draft = { name: "d.webp", size: 3500000, kind: "image", url: "/upload/raw?name=d.webp" };
    check("a draft restored after a reload is read back from the server", (await U.fit([draft], "b")).join() === "up-d.webp" && log.posts.length === 1);
  }
  {
    const { U } = browser({ weigh: (t, w) => w * 700, respond: () => ({ status: 500, text: "" }) });
    check("a failed copy keeps the original: the server then says why", (await U.fit([att("a.webp", 3500000)], "b")).join() === "a.webp");
  }

  // ---- 3. every chat box uses it ----
  const APP = D("app.js");
  check("main chat", /await window\.JavisUpload\.shrink\(file, att\.name\)/.test(APP));
  check("Team chat", /U\.shrink\(file, /.test(D("teams.js")));
  check("assistant chat in the inbox", /window\.JavisUpload\.shrink\(a\.file, a\.name\)/.test(D("inbox-agent-chat.js")));
  check("a Claude Cloud message goes through fit", /JavisUpload\.fit\(atts, /.test(APP));
  const limit = /CLAUDE_IMAGES = ([\d_]+)/.exec(fs.readFileSync(path.join(ROOT, "server", "cloud_uploads.py"), "utf8"))[1];
  const one = browser({ weigh: flat(1) });
  await one.U.shrink(blob("image/png", 9), "a.png");
  check("the browser and the server agree on the limit", Number(limit.replace(/_/g, "")) === one.P().CLAUDE_IMAGES);
  for (const f of ["chat-upload.js", "note-images.js", "picture-shrink.js"]) check(f + " has no em dash", !D(f).includes("\u2014"));

  console.log(fails.length ? "\nFAIL: " + fails.length : "\nAll green");
  process.exit(fails.length ? 1 : 0);
})();
