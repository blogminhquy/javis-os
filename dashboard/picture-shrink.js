/* picture-shrink.js - make a picture smaller in the browser, for the note editors and every chat box.

   Lazy group "picture": note-images.js and chat-upload.js fetch it with the first picture, so it costs nothing when the
   app opens. It borrows the pure rules of note-images.js (names, sizes, which file wins), which loads at start.

     compress(file, opt)   the canvas work: WebP, longest edge 1920
     shrink(file, name)    a picture about to go up from a chat box (owner, 2026-12-27: Javis keeps no full quality
                           pictures)
     fit(atts, brain)      the pictures of one Claude Cloud message, small enough together for claude.ai */
(function () {
  "use strict";

  var NI = window.JavisNoteImages;
  var storableExt = NI.storableExt, skipCompress = NI.skipCompress, isHeic = NI.isHeic, fitBox = NI.fitBox;
  var extForType = NI.extForType, pickSmaller = NI.pickSmaller, MAX_EDGE = NI.MAX_EDGE;
  var QUALITY = 0.82;           // webp/jpeg quality: the loss is invisible to the eye
  var CLAUDE_IMAGES = 3000000;  // bytes of pictures per message, as in server/cloud_uploads.py
  var EDGES = [1920, 1440, 1080, 720];

  function decodeImage(file) {
    if (window.createImageBitmap) {
      // imageOrientation "from-image": rotate by the EXIF tag. A phone photo taken upright stores
      // its pixels landscape plus a rotation tag; drawing straight to the canvas while ignoring
      // the tag leaves the image on its side, and the canvas drops EXIF so nothing can rotate it
      // later. (Going through the canvas also drops GPS coordinates, a plus when sharing notes.)
      var open = function (options) {
        return window.createImageBitmap(file, options).then(function (bm) {
          return { source: bm, w: bm.width, h: bm.height, close: function () { try { bm.close(); } catch (e) {} } };
        });
      };
      return open({ imageOrientation: "from-image" }).catch(function () { return open(); })
        .catch(function () { return decodeWithTag(file); });
    }
    return decodeWithTag(file);
  }
  // Fallback: an <img> tag (CSS image-orientation defaults to from-image, so it rotates right too).
  function decodeWithTag(file) {
    return new Promise(function (res, rej) {
      var url = URL.createObjectURL(file);
      var im = new Image();
      im.onload = function () {
        res({ source: im, w: im.naturalWidth, h: im.naturalHeight,
              close: function () { URL.revokeObjectURL(url); } });
      };
      im.onerror = function () { URL.revokeObjectURL(url); rej(new Error("decode")); };
      im.src = url;
    });
  }
  function canvasToBlob(canvas, type, quality) {
    return new Promise(function (res) {
      if (canvas.toBlob) canvas.toBlob(function (b) { res(b); }, type, quality);
      else res(null);
    });
  }
  // Safari cannot write webp and hands back a png, several times the weight of a photo. Where nothing is transparent
  // the picture becomes a jpeg there.
  function encode(canvas, opaque) {
    return canvasToBlob(canvas, "image/webp", QUALITY).then(function (b) {
      if (!opaque || (b && b.type === "image/webp")) return b;
      return canvasToBlob(canvas, "image/jpeg", QUALITY).then(function (j) { return j && j.type === "image/jpeg" ? j : b; });
    });
  }
  // Returns { blob, ext, original } - original=true means the original file is kept as-is.
  // opt.max: longest edge. opt.flat: weight matters more than transparency, draw on white.
  function compress(file, opt) {
    opt = opt || {};
    // Null when the original may not be uploaded as-is: then only a re-encoded copy goes up.
    var origExt = storableExt(file.type, file.name);
    if (skipCompress(file.type, file.name)) {
      return Promise.resolve({ blob: file, ext: ".gif", original: true });
    }
    return decodeImage(file).then(function (a) {
      var k = fitBox(a.w, a.h, opt.max || MAX_EDGE);
      var cv = document.createElement("canvas");
      cv.width = k.w; cv.height = k.h;
      var ct = cv.getContext("2d");
      if (opt.flat) { ct.fillStyle = "#fff"; ct.fillRect(0, 0, k.w, k.h); }
      ct.drawImage(a.source, 0, 0, k.w, k.h);
      a.close();
      var opaque = opt.flat || isHeic(file.type, file.name) || origExt === ".jpg";
      return encode(cv, opaque).then(function (b) {
        if (!b) return origExt ? { blob: file, ext: origExt, original: true } : { unsupported: true };
        // A browser without webp support returns png WITHOUT an error - the extension must
        // follow the REAL blob type, or a .webp file would hold a png.
        var ext = extForType(b.type, "") || ".webp";
        // An original that may not be stored as-is (e.g. HEIC) always goes up re-encoded.
        if (origExt && pickSmaller(file.size, b.size, k.resized) === "original") {
          return { blob: file, ext: origExt, original: true };
        }
        return { blob: b, ext: ext, original: false };
      });
    }).catch(function () {
      // Could not decode: HEIC is refused (see isHeic). Another type goes up as-is only when its
      // extension is a storable one; an unknown type is not uploaded.
      if (isHeic(file.type, file.name)) return { heic: true };
      if (!origExt) return { unsupported: true };
      return { blob: file, ext: origExt, original: true };
    });
  }

  // Resolves { file, name }, or null when the original is the better one to send.
  async function shrink(file, name) {
    var r = await compress(file);
    // Only Safari opens a HEIC, and no model does: there the new type matters more than the weight.
    if (!r.blob || r.original || (!isHeic(file.type, name) && r.blob.size >= file.size)) return null;
    return { file: r.blob, name: name.replace(/\.[^.]*$/, "") + r.ext };
  }

  // Pictures too heavy together get a smaller copy, the light ones first so they leave their room to the others. A copy
  // that fails keeps the original: the server then says what is wrong.
  async function fit(atts, brain) {
    var names = atts.map(function (a) { return a.name; });
    var left = CLAUDE_IMAGES;
    var pics = atts.map(function (a, i) { return { a: a, i: i, size: a.size || 0 }; })
      .filter(function (p) { return p.a.kind === "image"; })
      .sort(function (x, y) { return x.size - y.size; });
    if (pics.reduce(function (n, p) { return n + p.size; }, 0) <= left) return names;
    for (var n = 0; n < pics.length; n++) {
      var p = pics[n], room = Math.floor(left / (pics.length - n));
      if (p.size > room) {
        try {
          var file = p.a.file || await (await fetch(p.a.url)).blob(), best = null;
          for (var e = 0; e < EDGES.length && !(best && best.blob.size <= room); e++) {
            var r = await compress(file, { max: EDGES[e], flat: true });
            if (r.blob && (!best || r.blob.size < best.blob.size)) best = r;
          }
          if (best) {
            var fd = new FormData();
            fd.append("file", best.blob, p.a.name.replace(/\.[^.]*$/, "") + best.ext);
            fd.append("brain", brain);
            var up = JSON.parse((await window.JavisUpload.send(fd)).text);
            if (up.ok) { names[p.i] = up.name; p.size = best.blob.size; }
          }
        } catch (err) { /* keep the original */ }
      }
      left -= p.size;
    }
    return names;
  }

  window.JavisPicture = { compress: compress, shrink: shrink, fit: fit, CLAUDE_IMAGES: CLAUDE_IMAGES };
})();
