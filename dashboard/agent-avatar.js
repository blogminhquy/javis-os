/* Avatar trợ lý dùng cùng thư viện hình/màu VÀ cùng bộ chỉnh với linh vật (0.64.39), không đổi cấu hình pet. */
(function () {
  "use strict";
  const t = (k) => window.t ? window.t(k) : k;
  const esc = (s) => String(s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
  const catalog = () => ({ shapes: window.JavisPet.shapes(), palettes: window.JavisPet.palettes() });
  // Dạng cổ điển của phép "có thuộc tính riêng": bản rút gọn trên Object cần Safari 15.4+, mà
  // iPhone cũ vẫn vào dashboard (xem các chốt WebKit khác trong repo). Vẫn chặn "__proto__".
  const co = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
  // toneOf trả null khi tên bảng màu lạ (dashboard/pet.js), nên mọi chỗ đọc [0] phải chốt:
  // một `data-palette` lạc sẽ ném ngay giữa vòng vẽ lại theo chủ đề và giết nốt phần còn lại.
  const tone = (p) => (window.JavisPet.toneOf(p) || ["transparent"])[0];
  // Mã màu "#rrggbb" chữ thường, sai thì "". Tự khai ở đây chứ không mượn JavisPet.hex: file
  // này còn được nạp với một JavisPet giả trong test và ở trang cũ chưa có hàm đó.
  const hex = (v) => /^#[0-9a-f]{6}$/i.test(String(v || "")) ? String(v).toLowerCase() : "";
  const MAT = ["den", "trang"];
  // Ảnh tự tải lên (0.176.0, server/avatar_upload.py): tên là băm nội dung + đuôi, do máy chủ đặt. Chỉ nhận đúng dạng đó,
  // nên một giá trị lạ trong file trợ lý không thành đường dẫn nào khác.
  const TEN_ANH = /^[0-9a-f]{20}\.(png|jpg|webp|gif)$/;
  const anhHopLe = (v) => typeof v === "string" && TEN_ANH.test(v);
  // Nhân dạng đã lọc về thư viện. Khoá mới của 0.64.39 (mã màu tự chọn, màu mắt, cỡ mắt) chỉ
  // có mặt khi đã được chọn: trợ lý cũ vẫn đúng dạng {shape, palette} và mắt suy tự động.
  function of(agent) {
    const {shapes, palettes} = catalog(), a = (agent && agent.avatar) || {};
    const seed = hat(agent);
    const tuChon = a.palette === "custom" && hex(a.color);
    const out = {shape: co(shapes, a.shape) ? a.shape : Object.keys(shapes)[seed % Object.keys(shapes).length],
      palette: co(palettes, a.palette) || tuChon ? a.palette : Object.keys(palettes)[seed % Object.keys(palettes).length]};
    if (tuChon) out.color = hex(a.color);
    if (MAT.includes(a.eye)) out.eye = a.eye;
    else if (a.eye === "custom" && hex(a.eyeColor)) { out.eye = "custom"; out.eyeColor = hex(a.eyeColor); }
    const k = Number(a.eyeSize);
    if (isFinite(k) && k >= 0.8 && k <= 1.5 && k !== 1) out.eyeSize = Math.round(k * 100) / 100;
    if (anhHopLe(a.image)) out.image = a.image;
    return out;
  }
  // Hạt giống theo SLUG: cùng một trợ lý thì mọi chỗ vẽ nó ra cùng một con số, và con số đó
  // sống qua mỗi lần vẽ lại. Dùng cho cả hình/màu mặc định lẫn nhịp chớp mắt.
  function hat(agent) {
    return Array.from((agent && agent.slug) || "").reduce((n, c) => n + c.codePointAt(0), 0);
  }
  // NHỊP CHỚP MẮT riêng cho từng trợ lý. Trước đây mọi avatar dùng chung `animation: aa-blink
  // 6s` nên cả danh sách chớp mắt ĐỒNG LOẠT, nhìn ra ngay là mấy bản sao của một cái máy chứ
  // không phải mấy nhân vật khác nhau. Lệch pha bằng hạt giống theo slug chứ không bằng
  // Math.random(): ngẫu nhiên thật thì mỗi lần vẽ lại danh sách là mỗi con đổi nhịp, và hai
  // chỗ cùng vẽ một trợ lý (hàng danh sách + đầu khung chat) lại chớp lệch nhau.
  function nhip(agent) {
    const h = hat(agent);
    return { tre: -((h * 7) % 61) / 10, lau: 5 + ((h * 13) % 34) / 10 };   // trễ 0-6s, chu kỳ 5-8,4s
  }
  // Độ chói tương đối (WCAG) của một mã màu, để chọn mắt đọc ra được trên thân.
  function doChoi(h6) {
    if (!hex(h6)) return 0.5;
    return h6.slice(1).match(/../g).map(x => {
      const v = parseInt(x, 16) / 255;
      return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
    }).reduce((n, v, i) => n + v * [0.2126, 0.7152, 0.0722][i], 0);
  }
  // Mắt trắng hay đen: chủ dự án muốn NGẪU NHIÊN giữa hai màu này (0.64.39). Chỉ chặn đúng
  // hai trường hợp mất mặt: mắt trắng trên thân rất sáng (ngọc trai, nắng) và mắt đen trên
  // thân rất tối, vì ở đó con mắt biến mất và avatar thành một cục màu trống trơn.
  function matNgauNhien(palette, color) {
    const l = doChoi((window.JavisPet.toneOf(palette, color) || ["#888888"])[0]);
    const m = MAT[Math.floor(Math.random() * MAT.length)];
    if (m === "trang" && l > 0.55) return "den";
    if (m === "den" && l < 0.06) return "trang";
    return m;
  }
  // Mắt SUY TỰ ĐỘNG (trợ lý cũ chưa chọn): đúng luật của chân dung linh vật, để ô chọn đánh
  // dấu đúng màu đang hiện chứ không để trống.
  const matTuDong = (a) => doChoi((window.JavisPet.toneOf(a.palette, a.color) || ["#888888"])[0]) > 0.179 ? "den" : "trang";
  // Ngẫu nhiên: hình, một trong các bảng màu CÓ SẴN (không bốc màu tự chọn), mắt trắng/đen.
  function random() {
    const {shapes, palettes} = catalog();
    const pick = o => Object.keys(o)[Math.floor(Math.random() * Object.keys(o).length)];
    const palette = pick(palettes);
    return {shape: pick(shapes), palette, eye: matNgauNhien(palette)};
  }
  // Tuỳ chọn chân dung từ nhân dạng: chỉ đưa khoá ĐÃ CÓ, trợ lý cũ gọi previewSvg y như trước.
  function anh(a) {
    const o = {};
    if (a.color) o.mau = a.color;
    if (a.eye) o.mat = a.eye;
    if (a.eyeColor) o.mauMat = a.eyeColor;
    if (a.eyeSize) o.coMat = a.eyeSize;
    return o;
  }
  // Rút gọn bản đầy đủ của bộ chỉnh (luôn mang đủ color/eyeColor/eyeSize) về đúng thứ cần lưu.
  function gon(v) {
    const out = {shape: v.shape, palette: v.palette, eye: v.eye};
    if (anhHopLe(v.image)) out.image = v.image;
    if (v.palette === "custom") out.color = v.color;
    if (v.eye === "custom") out.eyeColor = v.eyeColor;
    if (v.eyeSize && Number(v.eyeSize) !== 1) out.eyeSize = Number(v.eyeSize);
    return out;
  }
  // Các trường form cho POST /agents (server/agent_avatar.py đọc lại đúng các tên này).
  function formFields(v) {
    const f = {avatar_shape: v.shape, avatar_palette: v.palette, avatar_eye_size: String(v.eyeSize || 1)};
    if (v.palette === "custom") f.avatar_color = v.color;
    if (v.eye) f.avatar_eye = v.eye;
    if (v.eye === "custom") f.avatar_eye_color = v.eyeColor;
    // Luôn gửi: "none" là gỡ ảnh tự tải (về hình Javis), có tên là dùng ảnh đó. Không gửi chuỗi rỗng: FastAPI coi ô
    // form rỗng là không gửi, nên gỡ ảnh sẽ không ăn.
    f.avatar_image = anhHopLe(v.image) ? v.image : "none";
    return f;
  }
  // `opts.liec`: đổi hướng liếc. "trai_duoi" = sang trái và hơi xuống, dùng cho ô xem thử lớn
  // trong cài đặt trợ lý (chủ dự án chốt 15/09); bỏ trống = chéo lên phải như con pet.
  const LIEC = { trai_duoi: { liecX: -16, liecY: 9 } };
  function html(agent, size = 40, state = "idle", opts) {
    const a = of(agent);
    // Ảnh tự tải lên thay hình Javis ở MỌI chỗ vẽ trợ lý (danh sách, đầu khung chat, ảnh ghép của nhóm). Không có mắt
    // để chớp hay liếc nên không mang các biến đó; lớp has-img để vòng vẽ lại theo chủ đề bỏ qua.
    if (a.image) {
      return '<span class="agent-avatar has-img" data-state="' + esc(state) + '" style="--avatar-size:' + Number(size) + 'px">' +
        '<img src="/avatars/' + esc(a.image) + '" alt="" loading="lazy" decoding="async" draggable="false"></span>';
    }
    const o = opts || {};
    const svg = svgOf(a, o);
    const n = nhip(agent);
    // Tâm CHỚP MẮT phải đi theo mắt: co theo trục dọc quanh một điểm nằm lệch chỗ thì con mắt
    // vừa nhắm vừa trượt đi. Toạ độ tính trong hệ viewBox của chân dung (tâm 160/160).
    const l = LIEC[o.liec] || { liecX: 16, liecY: -12 };
    // esc() cả shape/palette: of() đã lọc về thư viện, nhưng html() là hàm CÔNG KHAI của
    // window.JavisAvatar nên chỗ gọi khác có thể ném thẳng chuỗi lạ vào.
    const them = (k, v) => v ? ' data-' + k + '="' + esc(v) + '"' : "";
    return '<span class="agent-avatar" data-shape="' + esc(a.shape) + '" data-palette="' + esc(a.palette) + '"' +
      them("color", a.color) + them("eye", a.eye) + them("eye-color", a.eyeColor) + them("eye-size", a.eyeSize) +
      ' data-state="' + esc(state) + '" style="--avatar-size:' + Number(size) + 'px' +
      ';--aa-blink-delay:' + n.tre + 's;--aa-blink-dur:' + n.lau + 's' +
      ';--aa-eye-x:' + (160 + l.liecX) + 'px;--aa-eye-y:' + (160 + l.liecY) + 'px">' + svg + '</span>';
  }
  function svgOf(a, opts) {
    const o = opts || {};
    return window.JavisPet.previewSvg(a.shape, a.palette, Object.assign({}, LIEC[o.liec] || {}, anh(a)))
      .replace('<ellipse', '<g class="aa-gaze"><g class="aa-eyes"><ellipse')
      .replace('</svg>', '</g></g></svg>');
  }
  // Bộ chọn avatar trong cài đặt trợ lý. Từ 0.64.39 nó là ĐÚNG bộ chỉnh của trang Linh vật
  // (JavisPet.editorHtml/editorBind): hình dáng, bảng màu + màu tự chọn, màu mắt trắng/đen/tự
  // chọn, thanh trượt cỡ mắt. Chỉ bỏ thanh trượt cỡ thân, vì cỡ avatar do chỗ vẽ quyết.
  // `opts.title()`: the agent's current name, the title of the zoom view.
  function picker(host, initial, onChange, opts) {
    let value = initial || random();
    // Trợ lý cũ chưa chọn màu mắt thì đang hiện mắt suy tự động: đánh dấu đúng màu đó.
    if (!value.eye) value = {...value, eye: matTuDong(value)};
    const P = window.JavisPet;
    const title = () => (opts && typeof opts.title === "function" && String(opts.title() || "").trim()) || "";
    // An uploaded picture is a button that opens it whole (zoom below); the drawn Javis face has nothing more to show.
    const previewHtml = () => {
      const face = html({avatar:value}, 100, "idle", {liec:"trai_duoi"});
      return value.image ? zoomButtonHtml(face) : face;
    };
    const veXemThu = () => {
      const o = host.querySelector('.aa-preview');
      if (o) o.innerHTML = previewHtml();
    };
    host.onclick = (e) => {
      if (e.target.closest && e.target.closest("[data-aa-zoom]") && value.image) zoom(value.image, title());
    };
    function draw(moSan) {
      host.innerHTML = '<div class="aa-preview">' + previewHtml() + '</div>' +
        uploadRowHtml(!!value.image) +
        '<details class="aa-options"' + (moSan ? ' open' : '') + '><summary>' + esc(t("ws.avatar_change")) + '</summary>' +
        '<div class="aa-editor pet-editor">' + (P.editorHtml ? P.editorHtml(value, {}) : '') + '</div>' +
        '<button type="button" class="ws-btn" data-random>' + esc(t("ws.avatar_random")) + '</button></details>';
      if (P.editorBind) P.editorBind(host.querySelector('.aa-editor'), value, (patch, tam, look) => {
        value = gon(look || {...value, ...patch});
        veXemThu(); onChange({...value});
      }, {});
      host.querySelector('[data-random]').onclick = () => {
        value = random();
        draw(true); host.querySelector('[data-random]').focus(); onChange({...value});
      };
      bindUpload(host, (img) => {
        // Có ảnh: giữ hình Javis bên dưới (gỡ ảnh là về đúng hình đó). Gỡ ảnh: bỏ khoá image.
        value = img ? {...value, image: img} : gon({...value, image: ""});
        draw(false); onChange({...value});
      });
    }
    draw(false); onChange({...value});
  }
  document.addEventListener('pointermove', e => {
    const preview = e.target.closest && e.target.closest('.aa-preview');
    if (!preview || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const r = preview.getBoundingClientRect(), gaze = preview.querySelector('.aa-gaze');
    if (gaze) gaze.style.transform = 'translate('+((e.clientX-r.left)/r.width*16-8)+'px,'+((e.clientY-r.top)/r.height*12-6)+'px)';
  });
  window.addEventListener('javis-theme-change', () => {
    // Vẽ lại theo tông mới nhưng GIỮ hướng liếc của từng ô: ô xem thử lớn (.aa-preview) liếc
    // trái-xuống, các avatar còn lại liếc chéo lên phải. Nhận ra bằng chính chỗ nó đang đứng,
    // khỏi phải nuôi thêm một thuộc tính chỉ để nhớ điều đó.
    document.querySelectorAll('.agent-avatar').forEach(el => {
      // Ảnh tự tải lên không có hình để vẽ lại theo tông.
      if (el.classList && el.classList.contains('has-img')) return;
      const trai = el.closest && el.closest('.aa-preview');
      const d = el.dataset;
      const a = {shape:d.shape, palette:d.palette};
      if (d.color) a.color = d.color;
      if (d.eye) a.eye = d.eye;
      if (d.eyeColor) a.eyeColor = d.eyeColor;
      if (d.eyeSize) a.eyeSize = Number(d.eyeSize);
      el.innerHTML = svgOf(a, trai ? {liec:'trai_duoi'} : {});
    });
    document.querySelectorAll('.aa-colors [data-palette]').forEach(el => { el.style.setProperty('--swatch', tone(el.dataset.palette)); });
  });
  // ---------- Tải ảnh của chính người dùng (0.176.0) ----------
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
  function thuNho(img, frame) {
    return new Promise((ok, fail) => {
      const w = img.naturalWidth, h = img.naturalHeight;
      const f = frame || {sx: (w - Math.min(w, h)) / 2, sy: (h - Math.min(w, h)) / 2, size: Math.min(w, h)};
      const n = Math.max(1, Math.round(Math.min(256, f.size))), c = document.createElement("canvas");
      c.width = c.height = n;
      c.getContext("2d").drawImage(img, f.sx, f.sy, f.size, f.size, 0, 0, n, n);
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
    const blob = await thuNho(img, frame);
    const big = await fullCopy(img);
    const fd = new FormData();
    fd.append("file", blob, "avatar.webp");
    if (big) fd.append("full", big, big.type === "image/webp" ? "full.webp" : "full.jpg");
    const r = await fetch("/avatars/upload", { method: "POST", body: fd });
    const j = await r.json().catch(() => ({}));
    if (!r.ok || !j.ok || !anhHopLe(j.image)) throw new Error(j.error || t("ws.avatar_upload_fail"));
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
  const isCancel = (e) => !!e && e.message === "cancel";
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
        '<div class="aa-crop-card">' +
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
      function close(result) {
        window.removeEventListener("resize", onResize);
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
      box.addEventListener("keydown", (e) => {
        if (e.key === "Escape") { e.preventDefault(); close(null); return; }
        if (e.target === range) return;
        const step = e.shiftKey ? 40 : 10;
        const moves = {ArrowLeft: [step, 0], ArrowRight: [-step, 0], ArrowUp: [0, step], ArrowDown: [0, -step]};
        if (e.target === stageEl && moves[e.key]) { e.preventDefault(); moveBy(moves[e.key][0], moves[e.key][1]); }
        else if (e.target === stageEl && (e.key === "+" || e.key === "=")) { e.preventDefault(); zoomTo(st.z * 1.25); }
        else if (e.target === stageEl && e.key === "-") { e.preventDefault(); zoomTo(st.z / 1.25); }
        else if (e.target === stageEl && e.key === "Enter") { e.preventDefault(); keep(); }
      });
      window.addEventListener("resize", onResize);
      document.body.appendChild(box);
      document.body.classList.add("aa-crop-open");
      draw();
      stageEl.focus();
    });
  }
  // Hàng nút "Tải ảnh lên" / "Dùng hình Javis" dùng chung cho trợ lý và nhóm. `coAnh`: đang dùng ảnh tự tải.
  function uploadRowHtml(coAnh, labelJavis) {
    return '<div class="aa-upload"><button type="button" class="ws-btn" data-aa-upload>' +
      (typeof window.ic === "function" ? window.ic("image") : "") + esc(t("ws.avatar_upload")) + '</button>' +
      (coAnh ? '<button type="button" class="ws-btn" data-aa-unimg>' + esc(labelJavis || t("ws.avatar_use_javis")) + '</button>' : '') +
      '<input type="file" accept="image/png,image/jpeg,image/webp,image/gif" data-aa-file hidden></div>' +
      '<div class="aa-upload-msg" role="status" aria-live="polite"></div>';
  }
  // Nối dây cho hàng nút trên. onPick(tên ảnh) khi tải xong, onPick("") khi bấm dùng lại hình mặc định.
  function bindUpload(host, onPick) {
    const nut = host.querySelector("[data-aa-upload]"), inp = host.querySelector("[data-aa-file]");
    const msg = host.querySelector(".aa-upload-msg"), bo = host.querySelector("[data-aa-unimg]");
    if (!nut || !inp) return;
    nut.onclick = () => inp.click();
    if (bo) bo.onclick = () => onPick("");
    inp.onchange = async () => {
      const f = inp.files && inp.files[0];
      inp.value = "";
      if (!f) return;
      nut.disabled = true;
      if (msg) { msg.textContent = ""; msg.classList.remove("loi"); }
      try {
        onPick(await uploadImage(f, () => { if (msg) msg.textContent = t("ws.avatar_uploading"); }));
      } catch (e) {
        nut.disabled = false;
        if (isCancel(e)) { if (msg) msg.textContent = ""; return; }
        if (msg) { msg.textContent = (e && e.message && e.message !== "decode" && e.message !== "encode") ? e.message : t("ws.avatar_upload_fail"); msg.classList.add("loi"); }
      }
    };
  }
  // ---------- Zoom view (2026-12-05) ----------
  // Tapping an uploaded avatar in the settings panel opens it whole in the chat's picture viewer (chat-render.js:
  // pinch, drag, download). The large copy when the store has one; an avatar uploaded before large copies existed has
  // only its 256px square, so that one opens with a line saying how to get the whole picture.
  function zoomButtonHtml(inner) {
    const tip = esc(t("ws.avatar_zoom"));
    return '<button type="button" class="aa-zoom" data-aa-zoom title="' + tip + '" aria-label="' + tip + '">' + inner + '</button>';
  }
  function zoom(image, title) {
    if (!anhHopLe(image) || !window.JavisLightbox) return;
    const big = "/avatars/full/" + image, probe = new Image();
    probe.onload = () => window.JavisLightbox.open(big, title || "", null, 0);
    probe.onerror = () => window.JavisLightbox.open("/avatars/" + image, title || "", null, 0, {note: t("ws.avatar_zoom_small")});
    probe.src = big;
  }
  window.JavisAvatar = {of, random, html, picker, formFields, uploadImage, uploadRowHtml, bindUpload, zoom, zoomButtonHtml,
    isCancel, frameMath};
})();
