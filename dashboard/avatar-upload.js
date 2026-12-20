/* avatar-upload.js - the upload of an avatar picture (lazy group "avatarupload", 2026-12-05).

   Moved out of agent-avatar.js, which every page loads at start-up to draw avatars: this part runs only once a picture
   is chosen (JavisAvatar.uploadImage loads the group, then calls JavisAvatarUpload.upload). It holds the frame dialog,
   the 256px square avatar cut from the chosen frame, the large uncropped copy for the zoom view, and the POST. */
(function () {
  "use strict";
  const t = (k) => window.t ? window.t(k) : k;
  const esc = (s) => String(s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
  // Same name rule as agent-avatar.js and server/avatar_upload.py: hash plus type, set by the server.
  const isStoredImage = (v) => typeof v === "string" && /^[0-9a-f]{20}\.(png|jpg|webp|gif)$/.test(v);
  // Cắt vuông ở giữa và thu về tối đa 256px ngay trên trình duyệt rồi mới gửi: ảnh điện thoại 5-10MB thành vài chục KB,
  // bỏ luôn thông tin EXIF (vị trí chụp), và máy chủ không phải xử lý ảnh. Trả Promise<tên ảnh>.
  function decodeImage(file) {
    return new Promise((ok, fail) => {
      const url = URL.createObjectURL(file), img = new Image();
      img.onload = () => {
        URL.revokeObjectURL(url);
        if (!img.naturalWidth || !img.naturalHeight) { fail(new Error("decode")); return; }
        ok(img);
      };
      img.onerror = () => { URL.revokeObjectURL(url); fail(new Error("decode")); };
      img.src = url;
    });
  }
  // `frame`: the square the owner fitted under the round frame ({sx, sy, size} in the picture's pixels, chooseFrame
  // below); without it the middle square, as before.
  // The square under `frame` drawn on a canvas of at most 256px (a smaller picture stays its own size). Shared with the
  // person's profile picture (profile-picture.js), which encodes it its own way.
  function squareCanvas(img, frame) {
    const w = img.naturalWidth, h = img.naturalHeight;
    const f = frame || {sx: (w - Math.min(w, h)) / 2, sy: (h - Math.min(w, h)) / 2, size: Math.min(w, h)};
    const n = Math.max(1, Math.round(Math.min(256, f.size))), c = document.createElement("canvas");
    c.width = c.height = n;
    c.getContext("2d").drawImage(img, f.sx, f.sy, f.size, f.size, 0, 0, n, n);
    return c;
  }
  function squareThumb(img, frame) {
    return new Promise((ok, fail) => {
      const c = squareCanvas(img, frame);
      // Trình duyệt không mã hoá được WEBP (Safari cũ) thì tự trả PNG; máy chủ nhận diện theo nội dung nên vẫn đúng.
      c.toBlob(b => b ? ok(b) : fail(new Error("encode")), "image/webp", 0.9);
    });
  }
  // The whole picture for the zoom view (2026-12-05): not cropped, at most FULL_EDGE px on its long side, redrawn so the
  // EXIF (where it was shot) is gone as on the avatar. WEBP, or JPEG on a white ground where the browser cannot write
  // WEBP (old Safari): a PNG of a photo this size runs to several MB. Resolves null instead of failing the upload.
  const FULL_EDGE = 2048;
  function fullCopy(img) {
    return new Promise(ok => {
      try {
        const w = img.naturalWidth, h = img.naturalHeight, k = Math.min(1, FULL_EDGE / Math.max(w, h));
        const c = document.createElement("canvas");
        c.width = Math.max(1, Math.round(w * k));
        c.height = Math.max(1, Math.round(h * k));
        const g = c.getContext("2d");
        g.drawImage(img, 0, 0, c.width, c.height);
        c.toBlob(b => {
          if (b && b.type === "image/webp") { ok(b); return; }
          g.globalCompositeOperation = "destination-over";
          g.fillStyle = "#fff";
          g.fillRect(0, 0, c.width, c.height);
          c.toBlob(j => ok(j || null), "image/jpeg", 0.9);
        }, "image/webp", 0.9);
      } catch (e) { ok(null); }
    });
  }
  // `onUploading()` (optional): called once the frame is chosen, right before the network step, for the "Uploading"
  // line. Cancel in the frame dialog rejects Error("cancel"): the caller just puts its button back (isCancel).
  async function uploadImage(file, onUploading) {
    const img = await decodeImage(file);
    const frame = await chooseFrame(img);
    if (typeof onUploading === "function") onUploading();
    const blob = await squareThumb(img, frame);
    const big = await fullCopy(img);
    const fd = new FormData();
    fd.append("file", blob, "avatar.webp");
    if (big) fd.append("full", big, big.type === "image/webp" ? "full.webp" : "full.jpg");
    const r = await fetch("/avatars/upload", { method: "POST", body: fd });
    const j = await r.json().catch(() => ({}));
    if (!r.ok || !j.ok || !isStoredImage(j.image)) throw new Error(j.error || t("ws.avatar_upload_fail"));
    return j.image;
  }
  // ---------- Fit the picture to the frame (2026-12-05) ----------
  // Once a picture is chosen, a dialog shows it under the round frame: drag to move it; zoom with the slider, the -/+
  // buttons, the mouse wheel, two fingers or the keyboard (arrows move, +/- zoom, Enter keeps, Esc cancels). The avatar
  // is the square under the frame; the large copy for the zoom view stays the whole picture. Zoom starts where the
  // picture just covers the frame (its short side fills it) and goes to ZOOM_MAX times that, so the frame is never
  // partly empty. The state is the frame's centre in the picture's own pixels plus the zoom, so a phone that turns
  // keeps the same framing. Resolves {sx, sy, size} in the picture's pixels; Cancel or Esc rejects Error("cancel").
  const ZOOM_MAX = 5;
  const PREVIEW_EDGE = 1600;
  function frameMath(w, h, stage, st) {
    const short = Math.min(w, h), z = Math.min(ZOOM_MAX, Math.max(1, st.z));
    const k = stage / short * z, v = short / z;
    const cx = Math.min(w - v / 2, Math.max(v / 2, st.cx)), cy = Math.min(h - v / 2, Math.max(v / 2, st.cy));
    return {z, k, v, cx, cy, x: stage / 2 - cx * k, y: stage / 2 - cy * k};
  }
  function chooseFrame(img) {
    return new Promise((ok, fail) => {
      const w = img.naturalWidth, h = img.naturalHeight;
      const icon = (n) => typeof window.ic === "function" ? window.ic(n) : (n === "plus" ? "+" : "-");
      const box = document.createElement("div");
      box.className = "aa-crop";
      box.setAttribute("role", "dialog");
      box.setAttribute("aria-modal", "true");
      box.setAttribute("aria-label", t("ws.crop_title"));
      box.innerHTML =
        '<div class="aa-crop-card" tabindex="-1">' +
          '<div class="aa-crop-title">' + esc(t("ws.crop_title")) + '</div>' +
          '<div class="aa-crop-stage" tabindex="0" aria-label="' + esc(t("ws.crop_hint")) + '"><span class="aa-crop-ring"></span></div>' +
          '<p class="aa-crop-hint">' + esc(t("ws.crop_hint")) + '</p>' +
          '<div class="aa-crop-zoom">' +
            '<button type="button" class="ws-btn" data-crop="out" title="' + esc(t("ws.crop_zoom_out")) + '" aria-label="' +
              esc(t("ws.crop_zoom_out")) + '">' + icon("minus") + '</button>' +
            '<input type="range" min="1" max="' + ZOOM_MAX + '" step="0.01" value="1" aria-label="' + esc(t("ws.crop_zoom")) + '">' +
            '<button type="button" class="ws-btn" data-crop="in" title="' + esc(t("ws.crop_zoom_in")) + '" aria-label="' +
              esc(t("ws.crop_zoom_in")) + '">' + icon("plus") + '</button>' +
          '</div>' +
          '<div class="aa-crop-acts">' +
            '<button type="button" class="ws-btn" data-crop="cancel">' + esc(t("common.cancel")) + '</button>' +
            '<button type="button" class="ws-btn primary" data-crop="ok">' + esc(t("ws.crop_ok")) + '</button>' +
          '</div>' +
        '</div>';
      const stageEl = box.querySelector(".aa-crop-stage"), range = box.querySelector('input[type="range"]');
      // The picture is shown through a canvas, drawn the same way as the avatar will be, so what the frame shows is
      // what is saved (same EXIF turn) and a 50MP photo is not laid out at full size.
      const pk = Math.min(1, PREVIEW_EDGE / Math.max(w, h)), pv = document.createElement("canvas");
      pv.width = Math.max(1, Math.round(w * pk));
      pv.height = Math.max(1, Math.round(h * pk));
      pv.getContext("2d").drawImage(img, 0, 0, pv.width, pv.height);
      stageEl.insertBefore(pv, stageEl.firstChild);
      let st = {z: 1, cx: w / 2, cy: h / 2};
      const size = () => stageEl.clientWidth || 300;
      function draw() {
        const m = frameMath(w, h, size(), st);
        st = {z: m.z, cx: m.cx, cy: m.cy};
        pv.style.width = (w * m.k) + "px";
        pv.style.height = (h * m.k) + "px";
        pv.style.transform = "translate(" + m.x + "px," + m.y + "px)";
        range.value = String(m.z);
      }
      function moveBy(dx, dy) {
        const m = frameMath(w, h, size(), st);
        st = {z: m.z, cx: m.cx - dx / m.k, cy: m.cy - dy / m.k};
        draw();
      }
      // Zoom keeping the picture point under (px, py) of the stage where it is (the frame centre by default).
      function zoomTo(z, px, py) {
        const S = size(), m = frameMath(w, h, S, st);
        const ox = (px === undefined ? S / 2 : px) - S / 2, oy = (py === undefined ? S / 2 : py) - S / 2;
        const ax = m.cx + ox / m.k, ay = m.cy + oy / m.k;
        const n = frameMath(w, h, S, {z, cx: m.cx, cy: m.cy});
        st = {z: n.z, cx: ax - ox / n.k, cy: ay - oy / n.k};
        draw();
      }
      const local = (e) => { const r = stageEl.getBoundingClientRect(); return {x: e.clientX - r.left, y: e.clientY - r.top}; };
      const pts = new Map();
      let prev = null;
      const pair = () => {
        const [a, b] = Array.from(pts.values());
        return {d: Math.hypot(a.x - b.x, a.y - b.y), x: (a.x + b.x) / 2, y: (a.y + b.y) / 2};
      };
      stageEl.addEventListener("pointerdown", (e) => {
        pts.set(e.pointerId, local(e));
        try { stageEl.setPointerCapture(e.pointerId); } catch (x) {}
        prev = pts.size === 2 ? pair() : null;
        e.preventDefault();
      });
      stageEl.addEventListener("pointermove", (e) => {
        if (!pts.has(e.pointerId)) return;
        const was = pts.get(e.pointerId), now = local(e);
        pts.set(e.pointerId, now);
        if (pts.size === 1) { moveBy(now.x - was.x, now.y - was.y); return; }
        if (pts.size === 2) {
          const p = pair();
          if (prev && prev.d > 0) { zoomTo(st.z * p.d / prev.d, p.x, p.y); moveBy(p.x - prev.x, p.y - prev.y); }
          prev = p;
        }
      });
      const lift = (e) => { pts.delete(e.pointerId); prev = pts.size === 2 ? pair() : null; };
      stageEl.addEventListener("pointerup", lift);
      stageEl.addEventListener("pointercancel", lift);
      stageEl.addEventListener("wheel", (e) => {
        e.preventDefault();
        const p = local(e);
        zoomTo(st.z * Math.exp(-e.deltaY * 0.002), p.x, p.y);
      }, {passive: false});
      range.addEventListener("input", () => zoomTo(Number(range.value)));
      const back = document.activeElement;
      const onResize = () => draw();
      // Phone Back closes the dialog instead of leaving the page (same as the picture viewer, chat-render.js).
      let stepped = false;
      const onBack = () => { stepped = false; close(null); };
      function close(result) {
        window.removeEventListener("resize", onResize);
        window.removeEventListener("popstate", onBack);
        document.removeEventListener("keydown", onKey, true);
        if (stepped) { stepped = false; try { history.back(); } catch (x) {} }
        box.remove();
        document.body.classList.remove("aa-crop-open");
        try { if (back && back.focus) back.focus(); } catch (x) {}
        if (result) ok(result); else fail(new Error("cancel"));
      }
      const keep = () => {
        const m = frameMath(w, h, size(), st);
        close({sx: m.cx - m.v / 2, sy: m.cy - m.v / 2, size: m.v});
      };
      box.addEventListener("click", (e) => {
        const b = e.target.closest && e.target.closest("[data-crop]");
        // A tap beside the card does not close it: a slip of the finger would throw the framing away.
        if (!b) return;
        const a = b.getAttribute("data-crop");
        if (a === "in") zoomTo(st.z * 1.25);
        else if (a === "out") zoomTo(st.z / 1.25);
        else if (a === "ok") keep();
        else close(null);
      });
      // On the document, not the dialog: a click on the title moves focus to the page, and Esc must still cancel.
      // Tab stays inside the dialog, so the form behind it cannot be reached.
      function onKey(e) {
        // Stopped here so a page behind (the assistant editor) does not close on the same key.
        if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(null); return; }
        if (e.key === "Tab") {
          e.stopPropagation();
          const all = [stageEl].concat(Array.from(box.querySelectorAll("button, input")));
          const i = all.indexOf(document.activeElement);
          const next = e.shiftKey ? (i <= 0 ? all.length - 1 : i - 1) : (i < 0 || i === all.length - 1 ? 0 : i + 1);
          e.preventDefault();
          all[next].focus();
          return;
        }
        if (e.target === range) return;
        const step = e.shiftKey ? 40 : 10;
        const moves = {ArrowLeft: [step, 0], ArrowRight: [-step, 0], ArrowUp: [0, step], ArrowDown: [0, -step]};
        if (e.target === stageEl && moves[e.key]) { e.preventDefault(); moveBy(moves[e.key][0], moves[e.key][1]); }
        else if (e.target === stageEl && (e.key === "+" || e.key === "=")) { e.preventDefault(); zoomTo(st.z * 1.25); }
        else if (e.target === stageEl && e.key === "-") { e.preventDefault(); zoomTo(st.z / 1.25); }
        else if (e.target === stageEl && e.key === "Enter") { e.preventDefault(); keep(); }
      }
      document.addEventListener("keydown", onKey, true);
      window.addEventListener("resize", onResize);
      try { history.pushState({aacrop: 1}, ""); stepped = true; } catch (x) {}
      window.addEventListener("popstate", onBack);
      document.body.appendChild(box);
      document.body.classList.add("aa-crop-open");
      draw();
      stageEl.focus();
    });
  }
  // ---------- Zoom view (2026-12-05) ----------
  // Tapping an uploaded avatar in the settings panel (JavisAvatar.zoom) opens it whole in the chat's picture viewer
  // (chat-render.js: pinch, drag, download). The large copy when the store has one; an avatar uploaded before large
  // copies existed has only its 256px square, so that one opens with a line saying how to get the whole picture.
  function zoom(image, title) {
    if (!isStoredImage(image) || !window.JavisLightbox) return;
    const big = "/avatars/full/" + image, probe = new Image();
    probe.onload = () => window.JavisLightbox.open(big, title || "", null, 0);
    probe.onerror = () => window.JavisLightbox.open("/avatars/" + image, title || "", null, 0, {note: t("ws.avatar_zoom_small")});
    probe.src = big;
  }
  window.JavisAvatarUpload = {upload: uploadImage, chooseFrame, frameMath, zoom, decode: decodeImage, squareCanvas};
})();
