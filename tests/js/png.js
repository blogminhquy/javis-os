/* Reads PNG pixels with node's zlib alone, for the tests that look at an icon. */
const fs = require("fs");
const zlib = require("zlib");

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

module.exports = { readPng };
