/* The Android home-screen icon keeps the whole star (owner report, 06/12/2026).

       node tests/js/test_home_icon_maskable.js

   Android draws an installed web app's icon through its own mask, a circle on most phones. The manifest used to list
   only the edge-to-edge logo ("purpose": "any"), and the circle cut off the star's two bottom tips. The fix lists
   maskable icons (tools/gen_home_icon.py): a solid background to the corners and the star inside the safe zone, a
   centred circle of radius 40% of the side that every mask keeps.

   This test reads the PNG pixels itself (node's zlib, no image library) so a redrawn or resized icon that crosses the
   safe zone fails here rather than on a phone. No em dash characters. */
const fs = require("fs");
const path = require("path");
const zlib = require("zlib");
const ROOT = path.resolve(__dirname, "..", "..");
const DASH = path.join(ROOT, "dashboard");
const fails = [];
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || extra === undefined ? "" : "  [" + extra + "]"));
  if (!cond) fails.push(name);
}

// Decode an 8-bit RGBA, non-interlaced PNG into {width, height, px} (px: Uint8Array, 4 bytes per pixel).
function readPng(file) {
  const b = fs.readFileSync(file);
  if (b.toString("latin1", 1, 4) !== "PNG") throw new Error("not a PNG");
  let off = 8, width = 0, height = 0, depth = 0, colour = 0, interlace = 0;
  const data = [];
  while (off < b.length) {
    const len = b.readUInt32BE(off), type = b.toString("latin1", off + 4, off + 8), body = b.subarray(off + 8, off + 8 + len);
    if (type === "IHDR") {
      width = body.readUInt32BE(0); height = body.readUInt32BE(4); depth = body[8]; colour = body[9]; interlace = body[12];
    } else if (type === "IDAT") data.push(body);
    else if (type === "IEND") break;
    off += 12 + len;
  }
  if (depth !== 8 || colour !== 6 || interlace !== 0) throw new Error("expected 8-bit RGBA, not interlaced");
  const raw = zlib.inflateSync(Buffer.concat(data)), bpp = 4, stride = width * bpp;
  const px = new Uint8Array(height * stride);
  for (let y = 0; y < height; y++) {
    const filter = raw[y * (stride + 1)], src = y * (stride + 1) + 1, row = y * stride, prev = row - stride;
    for (let x = 0; x < stride; x++) {
      const a = x >= bpp ? px[row + x - bpp] : 0, up = y ? px[prev + x] : 0, ul = y && x >= bpp ? px[prev + x - bpp] : 0;
      let v = raw[src + x];
      if (filter === 1) v += a;
      else if (filter === 2) v += up;
      else if (filter === 3) v += (a + up) >> 1;
      else if (filter === 4) {
        const p = a + up - ul, pa = Math.abs(p - a), pb = Math.abs(p - up), pc = Math.abs(p - ul);
        v += pa <= pb && pa <= pc ? a : pb <= pc ? up : ul;
      }
      px[row + x] = v & 255;
    }
  }
  return { width, height, px };
}

const manifest = JSON.parse(fs.readFileSync(path.join(DASH, "manifest.json"), "utf8"));
const icons = manifest.icons || [];

// The plain icons stay first: desktop install (test_cai_app_desktop.js) and every other use read those.
check("the first 192 and 512 icons are still the plain ones (purpose any)",
  ["192x192", "512x512"].every((s) => (icons.find((i) => i.sizes === s) || {}).purpose === "any"));

for (const size of [192, 512]) {
  const entry = icons.find((i) => i.purpose === "maskable" && i.sizes === size + "x" + size);
  check("manifest lists a maskable " + size + "x" + size + " icon", !!entry);
  if (!entry) continue;
  const file = path.join(DASH, entry.src.replace(/^\/static\//, "").replace(/\?.*$/, ""));
  check("its file exists: " + path.basename(file), fs.existsSync(file));
  if (!fs.existsSync(file)) continue;
  const img = readPng(file);
  check(size + ": the PNG is " + size + "x" + size, img.width === size && img.height === size, img.width + "x" + img.height);
  const at = (x, y) => img.px.subarray((y * img.width + x) * 4, (y * img.width + x) * 4 + 4);
  const bg = Array.from(at(0, 0));
  const corners = [[0, 0], [size - 1, 0], [0, size - 1], [size - 1, size - 1]];
  check(size + ": the background is solid to every corner (a mask never shows a see-through edge)",
    bg[3] === 255 && corners.every(([x, y]) => Array.from(at(x, y)).every((v, k) => v === bg[k])), bg.join(","));
  // Everything outside the safe zone (one pixel of slack for antialiasing) must be plain background.
  const c = (size - 1) / 2, safe = 0.40 * size + 1;
  let outside = 0, reach = 0, orange = 0;
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const p = at(x, y), r = Math.hypot(x - c, y - c);
      const isBg = Math.abs(p[0] - bg[0]) + Math.abs(p[1] - bg[1]) + Math.abs(p[2] - bg[2]) < 24;
      if (!isBg && r > safe) outside++;
      if (!isBg) reach = Math.max(reach, r / size);
      if (p[0] > 230 && p[1] > 80 && p[1] < 120 && p[2] < 30) orange++;   // the star body, #FD6100
    }
  }
  check(size + ": the whole star sits inside the safe zone (radius 40%)", outside === 0, outside + " pixels outside");
  check(size + ": the star fills the safe zone instead of shrinking to a dot", reach > 0.37, reach.toFixed(3));
  check(size + ": the star body is the logo's orange", orange > size * size * 0.15, orange);
}

const html = fs.readFileSync(path.join(DASH, "index.html"), "utf8");
check("index.html asks for the new manifest (?v= went up with the maskable icons)",
  Number((html.match(/manifest\.json\?v=(\d+)/) || [])[1] || 0) >= 6);
check("the icons are rebuilt by tools/gen_home_icon.py", fs.existsSync(path.join(ROOT, "tools", "gen_home_icon.py")));

console.log(fails.length ? "\nFAIL: " + fails.join(", ") : "\nAll OK");
process.exit(fails.length ? 1 : 0);
