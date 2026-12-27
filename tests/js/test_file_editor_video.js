/* Videos play in both file viewers: the popup (dashboard/file-editor.js) and the main one (console.js openNote), which
   the brain tree, the Files page and the links in a chat open.

       node tests/js/test_file_editor_video.js

   Guards: a video extension opens the player before the text read, the player streams from /files/raw (the route that
   serves inline with the file's type), its look lives in the editor's own styles, and index.html loads the new copy. */
const fs = require("fs");
const path = require("path");

const ROOT = path.join(__dirname, "..", "..");
const FE = fs.readFileSync(path.join(ROOT, "dashboard", "file-editor.js"), "utf8");
const HTML = fs.readFileSync(path.join(ROOT, "dashboard", "index.html"), "utf8");

let fails = 0;
function check(name, cond) {
  console.log((cond ? "ok   " : "FAIL ") + name);
  if (!cond) fails++;
}

const exts = (FE.match(/var VIDEO = \[([^\]]*)\]/) || [])[1] || "";
check("mp4, webm, mov and m4v count as video", [".mp4", ".webm", ".mov", ".m4v"].every((e) => exts.includes('"' + e + '"')));
const vi = FE.indexOf("VIDEO.indexOf(ext) >= 0) { renderVideo(");
check("a video opens the player before the file is read as text", vi > 0 && vi < FE.indexOf('fetch("/files/read?brain='));
const fn = FE.slice(FE.indexOf("function renderVideo("), FE.indexOf("function renderImage("));
check("the player streams from /files/raw", /<video controls playsinline preload="metadata" src="' \+ esc\(rawUrl\(b, ceil\)\)/.test(fn));
check("it offers share, open and download, like a picture", fn.includes("shareBtn(b, ceil)") && fn.includes("openLink(b, ceil)") && fn.includes("dlLink(b, ceil)"));
check("its look is in the editor's styles, not inline", fn.includes('class="jvfe-video"') && !fn.includes("style=") && FE.includes(".jvfe-video video{"));
check("index.html loads the new copy", /file-editor\.js\?v=(2\d|[3-9]\d)"/.test(HTML));

const CS = fs.readFileSync(path.join(ROOT, "dashboard", "console.js"), "utf8");
const list = (s) => (s || "").match(/"[^"]+"/g).join();
check("both viewers play the same formats", list(exts) === list((CS.match(/const VT_VIDEO_EXTS = \[([^\]]*)\]/) || [])[1]));
const at = CS.indexOf("if (VT_VIDEO_EXTS.includes(ext)) {");
check("the main viewer plays a video before it falls to the download card", at > 0 && at < CS.indexOf("if (VT_TEXT_EXTS.includes(ext)) {"));
const main = CS.slice(at, CS.indexOf("_neCommonBtns(", at));
check("it streams from the same place as a picture", main.includes('<video src="${_vtRaw(rel)}" controls playsinline preload="metadata">'));
check("a format the browser cannot play still offers the download", /onerror = \(\) => \{[^}]*_neRenderDownload\(body, actions, rel, it\)/.test(main));
check("a video that fails after another file was opened leaves that file alone",
  /onerror = \(\) => \{\s*if \(!clip\.isConnected\) return;/.test(main));
check("a link to a video in a chat opens a viewer, not the Files page", CS.includes("(VT_TEXT_EXTS.includes(duoi) || VT_VIDEO_EXTS.includes(duoi))"));
check("the Files page opens a video in the page", /isViewable = \(ext\) => \[[^\]]*VT_VIDEO_EXTS\]/.test(CS) && (CS.match(/isViewable\(/g) || []).length === 2);

if (fails) { console.error(fails + " check(s) failed"); process.exit(1); }
console.log("ALL PASS");
