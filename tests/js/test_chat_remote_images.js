/* An image an answer shows from a site Javis does not know waits for one tap (2026-12-23).

       node tests/js/test_chat_remote_images.js

   Contract (dashboard/chat-render.js remoteImageHost):
   1. Only a chat render (opts.chat) holds images back. The .md editor and every other caller are as before.
   2. The brain's own files and pictures from the big services show at once. A look-alike host does not.
   3. One tap shows that image and every other from the same site, and the site stays open on this device. */
const path = require("path");
const store = {};
global.window = {
  location: { href: "https://javis.vidu.vn/", host: "javis.vidu.vn", origin: "https://javis.vidu.vn", hostname: "javis.vidu.vn", hash: "" },
  localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } },
  addEventListener() {}
};
global.document = { addEventListener() {}, querySelectorAll: () => [], createElement: () => ({}) };
const R = require(path.resolve(__dirname, "..", "..", "dashboard", "chat-render.js"));

const fails = [];
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || extra === undefined ? "" : "  [" + extra + "]"));
  if (!cond) fails.push(name);
}
const chat = (md) => R.mdToHtml(md, "brains/A", { chat: true });
const held = (h) => /class="chat-img-held"/.test(h) && !/<img/.test(h);

// 1. where it applies
let h = chat("![biểu đồ](https://anh.vi.du/a.png?x=1)");
check("an unknown site waits for a tap", held(h), h);
check("the button names the site and the picture", h.includes("anh.vi.du") && h.includes("<b>biểu đồ</b>"), h);
check("nothing in it makes the browser fetch", !/\ssrc=|href="https/.test(h), h);
for (const opts of [undefined, {}, { trinhSua: true }, { anhV: "1" }])
  check("other renders are as before " + JSON.stringify(opts), /<img[^>]+src="https:\/\/anh\.vi\.du\/a\.png"/.test(
    R.mdToHtml("![x](https://anh.vi.du/a.png)", "brains/A", opts)));
check("the choice does not leak into the next render", /<img/.test(R.mdToHtml("![x](https://anh.vi.du/a.png)")));

// 2. what shows at once
for (const md of ["![x](attachments/a.png)", "![[attachments/a.png]]", "![x](/files/raw?path=a.png)",
  "![x](https://javis.vidu.vn/files/raw?path=a.png)", "![x](https://scontent.xx.fbcdn.net/v/a.jpg)",
  "![x](https://i.ytimg.com/vi/a/0.jpg)", "![x](data:image/png;base64,AAAA)"])
  check("shows at once: " + md, /<img/.test(chat(md)) && !held(chat(md)), chat(md));
for (const u of ["https://fbcdn.net.vi.du/a.png", "https://xfbcdn.net/a.png", "http://i.ytimg.com/a.png",
  "https://i.ytimg.com:8443/a.png", "https://i.ytimg.com@vi.du/a.png", "//vi.du/a.png", "HTTPS://VI.DU/a.png",
  "/\\vi.du/a.png", "https://javis.vidu.vn:444/a.png", "/\t/vi.du/a.png", "/\n/vi.du/a.png", "/\r\\vi.du/a.png",
  "\u0001https://vi.du/a.png", "ht\ttps://vi.du/a.png", "http:vi.du/a.png"])
  check("held: " + JSON.stringify(u), R.remoteImageHost(u) !== "", R.remoteImageHost(u));
check("the address is escaped", !/"\s*onclick/.test(chat('![x" onclick="y](https://vi.du/a.png)')));

// 3. one tap
function button(html) {
  const a = {}; const re = /(data-img-[a-z]+)="([^"]*)"/g; let m;
  while ((m = re.exec(html))) a[m[1]] = m[2].replace(/&amp;/g, "&").replace(/&quot;/g, '"');
  return { outerHTML: html, getAttribute: (k) => (k in a ? a[k] : null) };
}
const one = button(chat("![a](https://anh.vi.du/a.png?x=1&y=2)")), two = button(chat("![b](https://anh.vi.du/b.png)")),
  other = button(chat("![c](https://khac.vi.du/c.png)"));
global.document.querySelectorAll = (s) => (s === ".chat-img-held" ? [one, two, other] : []);
R.openHeldImages(one);
check("the tapped image shows", /<img[^>]+src="https:\/\/anh\.vi\.du\/a\.png\?x=1&amp;y=2"/.test(one.outerHTML), one.outerHTML);
check("the others of that site too, a third site not", /<img/.test(two.outerHTML) && held(other.outerHTML));
check("that site shows by itself from now on", /<img/.test(chat("![d](https://anh.vi.du/d.png)")));
check("the other still waits", held(chat("![d](https://khac.vi.du/d.png)")));
store["javis.chat.imageHosts"] = "{broken";
check("a damaged record is an empty one", held(chat("![d](https://anh.vi.du/d.png)")));

// 4. every place that draws an answer asks for it
const fs = require("fs");
const D = (f) => fs.readFileSync(path.resolve(__dirname, "..", "..", "dashboard", f), "utf8");
check("main chat", /window\.mdToHtml\(text, brain, \{ chat: true,/.test(D("app.js")));
check("team chat and its reports", (D("teams.js").match(/chat: true/g) || []).length === 2);
check("an assistant's answer in the inbox panel", /mdToHtml\(part\.text \|\| "", "", \{ chat: true \}\)/.test(D("inbox-agent-chat.js")));
check("a bot's answer in the inbox", /mdToHtml\(t\.text \|\| "", "", \{ chat: true \}\)/.test(D("conversations.js")));
check("a card drawn later keeps it", /\{ chat: !!ctx\.chat \}/.test(D("chat-card-loader.js")));

if (fails.length) { console.log("\nFAIL: " + fails.length); process.exit(1); }
console.log("\nOK - test_chat_remote_images");
