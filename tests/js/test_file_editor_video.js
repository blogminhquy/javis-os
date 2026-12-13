/* Videos play in the file editor (dashboard/file-editor.js).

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
check("it offers open and download", fn.includes("openLink(b, ceil)") && fn.includes("dlLink(b, ceil)"));
check("its look is in the editor's styles, not inline", fn.includes('class="jvfe-video"') && !fn.includes("style=") && FE.includes(".jvfe-video video{"));
check("index.html loads the new copy", HTML.includes('"/static/file-editor.js?v=19"'));

if (fails) { console.error(fails + " check(s) failed"); process.exit(1); }
console.log("ALL PASS");
