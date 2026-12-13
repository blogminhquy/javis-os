/* Paths to Javis's own code are not shown as files in the Brain (issue 2217).

       node tests/js/test_link_app_code.js

   After reading the app's source, the AI quotes paths such as `/app/server/engine.py:3126` (Docker installs Javis at
   /app, the brains live at /brains). The chat drew some of these as Brain file links: inline `/app/server/engine.py`
   and any file:///app/... link became data-vault-path="app/server/engine.py" with the tooltip "Open to edit", and a
   click opened a "file not found" box in the Brain. A markdown link to /app/... opened a new tab with a 404.
   Now such a path is code with a note that it is Javis app code outside the Brain, and no click leads anywhere.

   A full path outside the brain that cannot be opened from this page (a VPS, a domain, Docker) also stays plain
   code instead of falling through to a Brain link. Links into the brain keep working, and the note editor keeps a
   markdown link as written so saving the note does not rewrite it. */
const path = require("path");

const ROOT = path.join(__dirname, "..", "..");
global.currentBrainPath = () => "brain";          // default brain -> folder "Brain Default"
const { mdToHtml } = require(path.join(ROOT, "dashboard", "chat-render.js"));
const VI = require(path.join(ROOT, "dashboard", "i18n", "vi.json"));
const EN = require(path.join(ROOT, "dashboard", "i18n", "en.json"));

const fails = [];
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || extra == null ? "" : "  [" + String(extra).slice(0, 300) + "]"));
  if (!cond) fails.push(name);
}
const vaultPath = (html) => { const m = /data-vault-path="([^"]*)"/.exec(html); return m ? m[1] : null; };
let h;
const NOTE = VI["crender.app_code"];
// App code: no Brain link, no new tab, the path visible, the note in the tooltip.
function isAppCode(md, shown) {
  const h = mdToHtml(md);
  const ok = vaultPath(h) === null && !/<a\b/.test(h) && /class="jv-appcode"/.test(h)
    && h.includes(">" + shown + "</code>") && !!NOTE && h.includes('title="' + NOTE);
  return [ok, h];
}

check("i18n key crender.app_code in vi and en", !!VI["crender.app_code"] && !!EN["crender.app_code"]);

// 1. The paths from the report, in every form the AI writes them.
let r = isAppCode("`/app/server/engine.py:3126`", "/app/server/engine.py:3126");
check("inline code with a line number is marked as app code", r[0], r[1]);
r = isAppCode("`/app/server/engine.py`", "/app/server/engine.py");
check("CANARY: inline /app/server/engine.py is not a Brain link", r[0], r[1]);
r = isAppCode("`file:///app/server/engine.py`", "file:///app/server/engine.py");
check("inline file:///app/... is not a Brain link", r[0], r[1]);
r = isAppCode("[engine.py:3126](/app/server/engine.py:3126)", "/app/server/engine.py:3126");
check("markdown link to /app/... opens no 404 tab and shows the path", r[0] && r[1].includes("engine.py:3126 <code"), r[1]);
r = isAppCode("[engine.py](file:///app/server/engine.py#L3126)", "/app/server/engine.py#L3126");
check("file:///app/... link with #L line is not a Brain link and keeps the line", r[0], r[1]);
r = isAppCode("[/app/server/engine.py](/app/server/engine.py)", "/app/server/engine.py");
check("a link whose text is the path shows it once", r[0] && r[1].split("/app/server/engine.py").length === 3, r[1]);
h = mdToHtml("[x](file:///app/a%26b%22.py)");
check("a decoded path is escaped in the tooltip and the text",
  /jv-appcode/.test(h) && h.includes("/app/a&amp;b&quot;.py") && !h.includes('a&b"'), h);

// 2. Full paths outside the brain where they cannot open (Node has no `location`: not on the owner's machine).
h = mdToHtml("`/home/u/javis-os/server/engine.py`");
check("off the machine: inline full path outside the brain stays plain code",
  h.includes("<code>/home/u/javis-os/server/engine.py</code>") && vaultPath(h) === null && !/<a\b/.test(h), h);
h = mdToHtml("[engine.py](file:///home/u/javis-os/server/engine.py)");
check("off the machine: file:// link outside the brain is not a Brain link",
  vaultPath(h) === null && !/<a\b/.test(h) && h.includes("<code>/home/u/javis-os/server/engine.py</code>"), h);

// 3. Brain links unchanged.
check("relative app/... is still a Brain path (a brain may have such a folder)",
  vaultPath(mdToHtml("[x](app/server/engine.py)")) === "app/server/engine.py");
check("/brains/<brain>/... still opens the Brain file",
  vaultPath(mdToHtml("[x](/brains/Brain%20Default/wiki/a.md)")) === "wiki/a.md");
check("file:///brains/<brain>/... still opens the Brain file",
  vaultPath(mdToHtml("[x](file:///brains/Brain%20Default/wiki/a.md)")) === "wiki/a.md");
check("full path into the brain still opens the Brain file",
  vaultPath(mdToHtml("`/home/u/brains/Brain Default/wiki/a.md`")) === "wiki/a.md");
check("inline vault path still a link", vaultPath(mdToHtml("`Javis/loops/x.md`")) === "Javis/loops/x.md");

// 4. The note editor keeps markdown links as links, so turndown saves them back unchanged.
h = mdToHtml("[engine.py](/app/server/engine.py)", null, { trinhSua: true });
check("note editor: a link to /app/... stays a link", /<a href="\/app\/server\/engine\.py"/.test(h), h);
h = mdToHtml("[x](/Users/a/Documents/x.html)", null, { trinhSua: true });
check("note editor: a link to a full path stays a link", /<a href="\/Users\/a\/Documents\/x\.html"/.test(h), h);

if (fails.length) { console.log("\nFAIL - " + fails.length + " check(s)"); process.exit(1); }
console.log("\nOK - test_link_app_code: all pass");
