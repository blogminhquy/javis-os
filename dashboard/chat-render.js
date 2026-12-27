/* chat-render.js - bo render chat "chan that nhu Claude" cho Javis OS.
   Thay bo markdownToHtml regex cu trong app.js: markdown day du (heading h1-h6,
   danh sach co thu tu + long + checkbox, blockquote, duong ke ngang, in nghieng,
   gach ngang, link, anh), code block co nhan ngon ngu + to mau cu phap, render an
   toan khi dang stream (code fence chua dong van hien dep), va ARTIFACT: HTML/SVG/
   mermaid/code dai hien thanh the gon trong chat, bam mo panel ben phai (Xem truoc /
   Ma nguon / Copy / Tai ve). Tach rieng de khong dung logic khac cua app.js.

   An toan XSS: render theo whitelist (moi text deu escape, chi dung dung the ta sinh
   ra), href/src duoc loc; artifact HTML chay trong iframe sandbox co lap (khong
   allow-same-origin), SVG render trong iframe khong cho script. Khong phu thuoc CDN
   tru mermaid (lazy-load khi can, offline thi suy giam nhe nhang thanh ma nguon).
   Ghi chu: KHONG dung ky tu em dash o bat ky dau.

   Placeholder dung 2 ky tu vung private-use  /  lam moc (khong bao gio
   xuat hien trong text AI) -> tranh nuot nham chuoi kieu " 3 " trong cau. */
(function () {
  "use strict";

  // Chữ hiện ra lấy từ từ điển. Trong trình duyệt là window.t (i18n/index.js nạp trước mọi
  // module này); dưới node - nơi test require() thẳng file này - `window` CHƯA KHAI BÁO nên
  // đọc window.t là ReferenceError chứ không phải undefined, phải hỏi bằng typeof. Ở đó đọc
  // thẳng vi.json để hàm vẫn trả về chữ thật, không phải mã khoá trần.
  function tw(khoa, bien) {
    if (typeof window !== "undefined" && window.t) return window.t(khoa, bien);
    try {
      var s = require("./i18n/vi.json")[khoa] || khoa;
      return String(s).replace(/\{(\w+)\}/g, function (m, ten) {
        return (bien && bien[ten] != null) ? String(bien[ten]) : m;
      });
    } catch (e) { return khoa; }
  }

  var OPEN = String.fromCharCode(0xE000), CLOSE = String.fromCharCode(0xE001);   // sentinel placeholder (private-use, khong xuat hien trong text)
  // Security (2026-11-10): a placeholder also carries a random tag drawn for each render. The source text, and anything
  // decoded from it later (%EE%80%80 in a link target, a \uE000 escape in a card's JSON), can hold the two sentinel
  // characters but can never name the tag, so it cannot make the last pass splice a finished fragment into the middle
  // of an attribute value. Before this, `[a](x%EE%80%801%EE%80%81) [b](https://e.com/onmouseover=...)` put a working
  // event handler on the first link. Sentinels found in the source are dropped as well: they are never text.
  var SENTINEL_RE = new RegExp("[" + OPEN + CLOSE + "]", "g");
  var _phTag = "", _phSeq = 0;
  function newPlaceholderTag() {
    var rnd = "";
    try {
      var c = (typeof crypto !== "undefined" && crypto.getRandomValues) ? crypto : null;
      if (c) { var a = new Uint32Array(2); c.getRandomValues(a); rnd = a[0].toString(36) + a[1].toString(36); }
    } catch (e) { rnd = ""; }
    if (!rnd) rnd = Math.random().toString(36).slice(2) + Math.random().toString(36).slice(2);
    _phSeq = (_phSeq + 1) % 1679616;
    return rnd + _phSeq.toString(36) + "z";
  }

  // ---------------------------------------------------------------- helpers
  // File này chạy hai chế độ: trong trình duyệt và dưới node (test require nó).
  // Dưới node không có window nên không có ic() - trả về chuỗi rỗng để phần logic
  // vẫn test được mà không phải kéo cả tầng icon vào. Trong trình duyệt thì
  // icons.js đã nạp trước (index.html bảo đảm thứ tự, có test canh) nên lấy
  // được hàm thật.
  var ic = (typeof window !== "undefined" && window.ic) ? window.ic : function () { return ""; };
  // The flame of a ticked habit, the same drawing as the Tasks page (tasks.js FLAME).
  var MT_FLAME = '<svg class="jv-mt-flame" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2.5c.6 3.4 5.5 6 5.5 11.2A5.6 5.6 0 0 1 12 19.5a5.6 5.6 0 0 1-5.5-5.8c0-2.6 1.4-4.2 2.6-5.4.2 1.8 1 2.9 2.2 3.4C11 9 11 5.6 12 2.5z"/></svg>';

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  function safeHref(x) {
    x = String(x == null ? "" : x).trim();
    return /^(https?:\/\/|mailto:|\/)/i.test(x) ? x : "";
  }
  // Brain GAN CHO LUOT RENDER hien tai. null = lay brain dang chon tren thanh cong cu.
  // Vi sao can: duong dan anh trong tin nhan la tuong doi ("attachments/x.png"), khong mang
  // brain. Truoc day moi lan ve lai deu ghep voi brain DANG chon, nen mo mot hoi thoai cu
  // trong khi dang o brain khac la anh tro sai cho, 404, roi bi thay bang o xam - nguoi dung
  // tuong Javis tu xoa anh di. Gan brain cua chinh hoi thoai do vao luot render thi het.
  var _brainForRender = null;
  function brainPath() {
    if (_brainForRender != null) return _brainForRender;
    try { return (typeof currentBrainPath === "function") ? currentBrainPath() : ""; }
    catch (e) { return ""; }
  }
  function fileUrl(p, brainOverride) {
    var b = brainOverride == null ? brainPath() : brainOverride;
    return "/files/raw?brain=" + encodeURIComponent(b) +
      "&path=" + encodeURIComponent(String(p || "").replace(/^\.?\//, ""));
  }
  function resolveSrc(s) {
    s = String(s || "").trim();
    return /^(https?:|data:|blob:|\/)/i.test(s) ? s : fileUrl(s);
  }
  // Ghep thu muc + duong dan tuong doi, thu gon "." va ".." NGAY TAI DAY. Khong thu gon thi
  // chuoi ".." di thang toi server, va server dung tu choi no nhu mot cu vuot thu muc - anh
  // hien ra o xam. Vuot len TREN goc brain thi tra null (bo ung vien do), khong tra mot duong
  // dan nua voi.
  function ghepDuong(thuMuc, rel) {
    var manh = String(thuMuc || "").split("/").concat(String(rel || "").split("/"));
    var ra = [];
    for (var i = 0; i < manh.length; i++) {
      var m = manh[i];
      if (!m || m === ".") continue;
      if (m === "..") { if (!ra.length) return null; ra.pop(); continue; }
      ra.push(m);
    }
    return ra.length ? ra.join("/") : null;
  }
  // Cac cho CO THE chua tam anh, theo thu tu thu. Trinh duyet tai anh dau, hong thi jvImgGone
  // thu cai ke tiep - khong phai hoi may chu truoc, va mot note tro dung duong van tai mot lan.
  //
  //   1. THEO THU MUC CUA CHINH FILE .md  - dung cach Obsidian, VS Code va GitHub hieu mot
  //      duong dan tuong doi. Day la cai ma nguoi viet note mong doi, va la cai Javis thieu
  //      truoc ban nay: no phan giai MOI duong dan theo GOC BRAIN, nen note nam trong thu muc
  //      con ma viet ![](anh.jpg) thi di tim <brain>/anh.jpg, khong bao gio co.
  //   2. THEO GOC BRAIN - dung hanh vi cu. Giu lai de note nao dang tro kieu do van chay.
  //   3. attachments/<ten file> - cho Javis tu cat anh no sinh ra (quy uoc trong CLAUDE.md).
  function ungVienAnh(src) {
    var ra = [];
    var raw = String(src || "").trim().replace(/^\.\//, "");
    if (!raw) return ra;
    function them(p) {
      if (!p) return;
      var u = fileUrl(p);
      if (ra.indexOf(u) < 0) ra.push(u);
    }
    if (_thuMucForRender) them(ghepDuong(_thuMucForRender, raw));
    them(ghepDuong("", raw));
    var ten = raw.split("/").pop();
    if (ten) them("attachments/" + ten);
    return ra;
  }
  // Path tro toi file/thu muc TRONG vault (khong phai URL ngoai / data / o dia)?
  function isVaultRel(p) {
    p = String(p == null ? "" : p).trim();
    return !!p && !/^(https?:|mailto:|data:|blob:|file:|\/)/i.test(p);
  }
  // Link `file:///brains/Brain%20Default/wiki/x.md` (hay file://localhost/..., file:/C:/...):
  // harness cua Antigravity dan model "dung link markdown voi giao thuc file://", nen dang nay
  // ve deu (bug 2026-09-09: bam link wiki vua ingest thi 404). Truoc day no lot qua isVaultRel
  // (khong khop nhanh nao) roi thanh data-vault-path="file:///..." - server di tim mot file ten
  // "file:" va tra 404. Tra ve duong dan da go giao thuc + giai ma %xx; khong phai file URI -> null.
  var FILE_URI_RE = /^file:(?:\/\/[^/\\]*)?(?=[/\\])/i;
  function fileUriPath(href) {
    href = String(href == null ? "" : href).trim();
    if (!FILE_URI_RE.test(href)) return null;
    var p = decodeVaultPath(href.replace(FILE_URI_RE, "")).replace(/\\/g, "/");
    if (/^\/[A-Za-z]:\//.test(p)) p = p.slice(1);          // /C:/x -> C:/x
    return p;
  }
  function decodeQueryPart(s) {
    try { return decodeURIComponent(String(s || "").replace(/\+/g, " ")); }
    catch (e) { return ""; }
  }
  // Duong dan trong link/anh markdown la URL-ish: Obsidian, VS Code va ca AI deu ma hoa phan
  // tram khi ghi ra, nen "07 - Wiki/LLM Wiki.md" thanh "07%20-%20Wiki/LLM%20Wiki.md". Ten THAT
  // tren dia khong he co %20. Khong go o day thi ta di hoi server mot file ten "07%20-%20Wiki",
  // khong bao gio co, va cu bam chet IM - dung trieu chung chu repo bao: bam vao link khong
  // mo ra gi ca. Con anh thi te hon mot bac: fileUrl() ma hoa THEM lan nua (%2520) nen server
  // nhan lai dung chuoi %20 sau khi giai ma mot lan, ra 404, o anh thanh o xam.
  //
  // KHONG doi "+" thanh khoang trang: do la luat cua query string, con "+" la ky tu hop le
  // trong ten file. Chuoi khong co %hh thi tra ve nguyen ven, va decodeURIComponent nem loi
  // voi thu nhu "100%.md" - bat lai roi giu nguyen, vi ten that co the co dau % that.
  function decodeVaultPath(s) {
    s = String(s == null ? "" : s);
    if (!/%[0-9a-f]{2}/i.test(s)) return s;
    try { return decodeURIComponent(s); } catch (e) { return s; }
  }
  function currentBrainBase() {
    var b = String(brainPath() || "").replace(/\\/g, "/").replace(/\/+$/, "");
    return b === "brain" ? defaultBrainFolder() : (b.split("/").pop() || "");
  }
  // Folder of the default brain: the owner can choose another brain as the default (2026-11-09), so "brain" no longer
  // always means "Brain Default". brains-ui.js puts the folder on the picker's default entry.
  function defaultBrainFolder() {
    try {
      var o = document.querySelector('#graphSource option[value="brain"]');
      if (o && o.dataset && o.dataset.brainName) return o.dataset.brainName;
    } catch (e) {}
    return "Brain Default";
  }
  function currentBrainMatches(name) {
    return String(currentBrainBase() || "").toLowerCase() === String(name || "").toLowerCase();
  }
  // An in-app file link (/files/raw, /brains/<brain>/<file>, a same-origin URL) -> {brain, path}. /brains only for the
  // chat's own brain, so a same-named file in another brain is never opened.
  function appFileRef(href) {
    href = String(href == null ? "" : href).trim();
    var fu = fileUriPath(href);
    if (fu != null) {
      // Full server path (/brains/<brain>/..., /home/x/brains/<brain>/..., C:/.../<brain>/...): keep what follows the
      // chat's brain name. No brain name: the whole string is brain-relative (file:///wiki/x.md).
      var base = currentBrainBase();
      var idx = base ? fu.toLowerCase().indexOf("/" + base.toLowerCase() + "/") : -1;
      if (idx >= 0) {
        var sau = fu.slice(idx + base.length + 2).replace(/^\/+/, "");
        return sau ? { path: sau, brain: brainPath() } : null;
      }
      if (/^\/brains\/[^/]+\//i.test(fu)) return null;   // brain KHAC: dung mo nham file trung ten
      var rel0 = fu.replace(/^[A-Za-z]:/, "").replace(/^\/+/, "");
      return rel0 ? { path: rel0, brain: brainPath() } : null;
    }
    if (/^https?:\/\//i.test(href) && typeof window !== "undefined" && window.location) {
      try {
        var u = new URL(href, window.location.href);
        if (u.origin !== window.location.origin) return null;
        href = u.pathname + u.search;
      } catch (e) { return null; }
    }
    if (/^\/files\/(?:raw|download)(?:\?|$)/i.test(href)) {
      var q = href.indexOf("?") >= 0 ? href.slice(href.indexOf("?") + 1) : "";
      var pm = /(?:^|&)path=([^&]*)/i.exec(q);
      if (!pm) return null;
      var bm = /(?:^|&)brain=([^&]*)/i.exec(q);
      var path = decodeQueryPart(pm[1]).replace(/\\/g, "/").replace(/^\.?\//, "");
      return path ? { path: path, brain: bm ? decodeQueryPart(bm[1]) : brainPath() } : null;
    }
    var direct = /^\/brains\/([^/]+)\/(.+)$/i.exec(href);
    if (direct) {
      var brainName = decodeQueryPart(direct[1]);
      var rel = decodeQueryPart(direct[2]).replace(/\\/g, "/").replace(/^\/+/, "");
      if (rel && currentBrainMatches(brainName)) return { path: rel, brain: brainPath() };
    }
    var legacy = /^\/brain\/(.+)$/i.exec(href);
    if (legacy && brainPath() === "brain") {
      var legacyRel = decodeQueryPart(legacy[1]).replace(/\\/g, "/").replace(/^\/+/, "");
      if (legacyRel) return { path: legacyRel, brain: "brain" };
    }
    return null;
  }
  function appFilePath(href) {
    var ref = appFileRef(href);
    return ref ? ref.path : "";
  }
  // A FULL path on the owner's computer, outside the brain: a deck Javis built in ~/Documents, a
  // report in ~/Downloads. These used to render as dead text, because the file server only reaches
  // the brain (owner request 2026-11-09). A click now asks the server to open the file with the
  // owner's own app (POST /files/open-local), which only works in a browser on that same machine.
  //   localTarget("/Users/a/Documents/x.html") -> { local: "/Users/a/Documents/x.html" }
  //   localTarget("/Users/a/brains/Brain Default/wiki/x.md") -> { vault: "wiki/x.md" } (stays in the app)
  //   localTarget("wiki/x.md") / ("/files/raw?..") / ("file:///wiki/x.md") -> null (other rules apply)
  var LOCAL_ABS_RE = /^(?:~\/|\/(?:Users|home|Volumes|mnt|media|private\/tmp|tmp)\/|[A-Za-z]:\/)/;
  function localTarget(s) {
    s = String(s == null ? "" : s).trim();
    var p = fileUriPath(s);
    if (p == null) p = decodeVaultPath(s);
    p = p.replace(/\\/g, "/");
    if (!LOCAL_ABS_RE.test(p)) return null;
    if (/[\n<>"|?*]/.test(p.replace(/^[A-Za-z]:/, ""))) return null;
    if (/(^|\/)\.\.(\/|$)/.test(p)) return null;
    var base = currentBrainBase();
    var idx = base ? p.toLowerCase().indexOf("/" + base.toLowerCase() + "/") : -1;
    if (idx >= 0) {
      var rest = p.slice(idx + base.length + 2).replace(/^\/+/, "");
      return rest ? { vault: rest } : null;
    }
    return { local: p };
  }
  // Javis's own code in Docker (/app/server/engine.py:3126) is not in the Brain: code with a note, not a link (issue 2217).
  function appCodePath(s) {
    var p = fileUriPath(s);
    if (p == null) p = String(s == null ? "" : s).trim();
    return /^\/app\/\S+$/.test(p) ? p : "";
  }
  function appCodeHtml(p, inner) {
    return '<code class="jv-appcode" title="' + esc(tw("crender.app_code") + "\n" + p) + '">' + inner + "</code>";
  }
  // Such a link is drawn ONLY where a click can work: a browser on the machine that runs Javis. On a VPS, a tunnel or
  // a domain, or in Docker, the path stays text (copied whole), not a link that could only say "not on this computer".
  //   - Not at a loopback address: never, and the server is not even asked.
  //   - At a loopback address: yes, until the server says otherwise (GET /files/open-local: Docker, or a Linux box
  //     with no desktop). It is asked once per page, the first time such a path is drawn. A "no" is remembered for
  //     the next visits and turns the links already on screen back into plain paths.
  var LOCAL_OPEN_KEY = "jv_local_open_off";
  var _localOpen = null;        // null: not looked at yet. true / false: what is known for this page.
  function onLoopback() {
    try { return /^(?:localhost|127\.0\.0\.1|\[::1\])$/i.test(location.hostname); } catch (e) { return false; }
  }
  function canOpenLocal() {
    if (_localOpen != null) return _localOpen;
    if (!onLoopback()) { _localOpen = false; return false; }
    var off = false;
    try { off = localStorage.getItem(LOCAL_OPEN_KEY) === "1"; } catch (e) {}
    _localOpen = !off;
    try {
      fetch("/files/open-local").then(function (r) { return r.ok ? r.json() : null; }).then(function (j) {
        if (!j || typeof j.available !== "boolean") return;
        _localOpen = j.available;
        try { j.available ? localStorage.removeItem(LOCAL_OPEN_KEY) : localStorage.setItem(LOCAL_OPEN_KEY, "1"); } catch (e) {}
        if (!j.available) plainLocalLinks();
      }).catch(function () {});
    } catch (e) {}
    return _localOpen;
  }
  // The server said no after some links were drawn: put the whole path back as text.
  function plainLocalLinks() {
    try {
      var list = document.querySelectorAll("a.jv-flocal");
      for (var i = 0; i < list.length; i++) {
        var a = list[i], p = a.getAttribute("data-local-path") || "";
        if (a.classList.contains("jv-fcode")) {
          var code = document.createElement("code");
          code.textContent = p;
          a.parentNode.replaceChild(code, a);
        } else {
          a.removeAttribute("href"); a.removeAttribute("data-local-path"); a.removeAttribute("title");
          a.classList.remove("jv-flocal");
        }
      }
    } catch (e) {}
  }
  // Inline code is stricter than a markdown link: `/Users/a/bin/tool --x` is a command, not a file.
  // Needs a file extension, or a trailing "/" for a folder.
  function codeLocalTarget(c) {
    var t = String(c == null ? "" : c).trim();
    if (t.length > 400 || !(/\.[A-Za-z0-9]{1,8}\/?$/.test(t) || /\/$/.test(t))) return null;
    return localTarget(t);
  }
  function localName(p) {
    var parts = String(p || "").replace(/\/+$/, "").split("/");
    return (parts.pop() || p) + (/\/$/.test(p) ? "/" : "");
  }
  function localLinkAttrs(p, extraCls) {
    var href = /^\//.test(p) ? "file://" + encodeURI(p) : "#";
    return 'href="' + esc(href) + '" data-local-path="' + esc(p) + '" class="jv-flocal' +
      (extraCls ? " " + extraCls : "") + '" title="' + esc(tw("crender.open_local") + "\n" + p) + '"';
  }
  // Finished files and media in the brain download on a click in chat; .md and text sources open the editor, http(s)
  // URLs a new tab. Not .html (0.24.5): a source file, and the editor has both Open in new tab and Download.
  var DOWNLOAD_EXT_RE = /\.(?:svg|png|jpe?g|gif|webp|bmp|ico|mp4|webm|mov|avi|mkv|m4v|mp3|wav|m4a|ogg|flac|pdf|docx?|xlsx?|pptx?|zip|rar|7z|tar|gz)$/i;
  var AUDIO_EXT_RE = /\.(?:mp3|wav|m4a|ogg|oga|opus)$/i, VIDEO_EXT_RE = /\.(?:mp4|webm|mov|m4v)$/i;
  function isDownloadFile(rawpath) {
    var clean = String(rawpath || "").split(/[?#]/)[0].replace(/\/+$/, "");
    return DOWNLOAD_EXT_RE.test(clean);
  }
  function vaultDownload(rawpath, extraCls, brainOverride) {
    var clean = String(rawpath || "").replace(/^\.?\//, "");
    return 'href="' + esc(fileUrl(clean, brainOverride) + "&dl=1") + '" data-vault-path="' + esc(clean) +
      '" class="jv-fdownload' + (extraCls ? " " + extraCls : "") +
      '" download title="' + esc(tw("crender.dl_file") + "\n" + clean) + '"';
  }
  // Thuoc tinh <a> mo trang Tep tin dung vi tri file/thu muc. Giu href deep-link (#open=..) de
  // Ctrl/giua chuot mo tab trinh duyet moi cung nhay dung cho; bam thuong -> mo trong app.
  // Duoi file MO RA SUA DUOC. Giu khop voi VT_TEXT_EXTS trong console.js - danh sach nay chi
  // dung de dat CHU cho dung, con quyet dinh mo o dau thi console.js lo.
  var EDIT_EXT_RE = /\.(?:md|txt|json|ya?ml|csv|js|ts|py|html?|css|toml|ini|log|sh|bat|xml|svg|env)$/i;
  function vaultLoc(rawpath, extraCls) {
    var clean = String(rawpath || "").replace(/^\.?\//, "");
    // Noi dung chuot dung viec cu bam do LAM: file sua duoc thi mo trinh sua, thu muc thi ve
    // trang Tep tin. Chu cu ghi "Mo vi tri trong Tep tin" cho MOI thu, nen bam vao mot file
    // .html roi thay trinh sua bung ra la mot bat ngo - dung huong nhung sai loi hua.
    var tit = EDIT_EXT_RE.test(clean.split(/[?#]/)[0]) ? tw("crender.open_edit") : tw("crender.open_loc");
    return 'href="#open=' + esc(encodeURIComponent(clean)) + '" data-vault-path="' + esc(clean) +
      '" class="jv-floc' + (extraCls ? " " + extraCls : "") + '" title="' + esc(tit + "\n" + clean) + '"';
  }
  // An IDE-style line suffix on a file link: `x.md#L66`, `#L66-L75`, `#L66-75`, `#L66C3-L70C1` (any case). CLI engines
  // cite files this way (issue 1390). The file is `x.md`; kept on the path, the click looked for a file literally
  // named `x.md#L66-L75` and said "not found". A heading anchor like `x.md#lien-he` is not a line suffix.
  var LINE_SUFFIX_RE = /#L\d+(?:C\d+)?(?:-L?\d+(?:C\d+)?)?$/i;
  function splitLineSuffix(p) {
    p = String(p == null ? "" : p);
    var m = LINE_SUFFIX_RE.exec(p);
    return m ? { path: p.slice(0, m.index), suffix: m[0] } : { path: p, suffix: "" };
  }
  function vaultLink(rawpath, extraCls, brainOverride) {
    var sp = splitLineSuffix(rawpath);
    var attrs = isDownloadFile(sp.path)
      ? vaultDownload(sp.path, extraCls, brainOverride)
      : vaultLoc(sp.path, extraCls);
    // The suffix rides along in its own attribute so a note saved from the editor's rendered view writes the link
    // back whole (console.js, turndown rule for vault links).
    return sp.suffix ? attrs + ' data-vault-line="' + esc(sp.suffix) + '"' : attrs;
  }
  // Inline code chua DUONG DAN FILE vault (vd `Javis/loops/x.md`)? Tra ve path da chuan hoa, "" neu khong phai.
  // Chi nhan khi trong giong path that: co duoi file + (co thu muc / la .md tran), khong ky tu cam cua ten file
  // Windows (":" loai luon URL va lenh co cong cu), khong leo thang "..".
  function codeFilePath(c) {
    var t = String(c == null ? "" : c).trim().replace(/\\/g, "/").replace(/^\.?\//, "");
    if (fileUriPath(t) != null) { var fr = appFileRef(t); if (!fr) return ""; t = fr.path; }
    if (t.length < 4 || t.length > 240) return "";
    if (!isVaultRel(t)) return "";
    if (/[:<>"|?*\[\]]/.test(t)) return "";
    if (!/\.[a-z0-9]{1,6}$/i.test(t)) return "";
    if (!(t.indexOf("/") >= 0 || /\.md$/i.test(t))) return "";
    if (/(^|\/)\.\.(\/|$)/.test(t)) return "";
    return t;
  }
  // Wikilink [[target]] / [[target|alias]] -> the <a> dieu huong kieu Wikipedia. data-vault-path giu target GOC
  // (round-trip WYSIWYG -> markdown van ra [[..]]); click se tu TIM file dich trong vault (wkResolve ben duoi).
  function wikiLinkHtml(target, alias) {
    var label = (alias != null && alias.trim()) ? alias.trim() : target;
    return '<a href="#open=' + esc(encodeURIComponent(target)) + '" data-vault-path="' + esc(target) + '"' +
      (label !== target ? ' data-wiki-alias="' + esc(label) + '"' : "") +
      ' class="jv-wikilink" title="' + esc(tw("crender.open_note", { ten: label }) + "\n" + target) + '">' + esc(label) + "</a>";
  }
  // FNV-1a -> id ngan on dinh cho artifact (cung noi dung -> cung id qua cac lan re-render khi stream)
  function hashId(s) {
    var h = 0x811c9dc5;
    for (var i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = (h * 0x01000193) >>> 0; }
    return "a" + h.toString(36);
  }

  // ---------------------------------------------------------------- to mau cu phap (nhe, da ngon ngu)
  var KW = ("await async break case catch class const continue debugger default delete do else " +
    "export extends finally for from function if implements import in instanceof interface let " +
    "new package private protected public return static super switch this throw try typeof var " +
    "void while with yield def elif except lambda nonlocal global pass raise as assert del print " +
    "self and or not is None True False func fn fun struct type enum trait impl match where use " +
    "mut pub end then local echo require include namespace foreach when unless begin module").split(/\s+/);
  var KWSET = {}; KW.forEach(function (k) { KWSET[k] = 1; });
  var RE_HASH = /(\/\/[^\n]*|\/\*[\s\S]*?\*\/|#[^\n]*)|("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`)|(\b\d[\d_]*(?:\.\d+)?(?:[eE][+-]?\d+)?\b)|([A-Za-z_$][A-Za-z0-9_$]*)|([\s\S])/g;
  var RE_NOHASH = /(\/\/[^\n]*|\/\*[\s\S]*?\*\/)|("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`)|(\b\d[\d_]*(?:\.\d+)?(?:[eE][+-]?\d+)?\b)|([A-Za-z_$][A-Za-z0-9_$]*)|([\s\S])/g;
  function highlight(code, lang) {
    lang = (lang || "").toLowerCase();
    var useHash = /^(py|python|sh|bash|zsh|shell|yaml|yml|ruby|rb|toml|ini|conf|r|perl|pl|make|makefile|dockerfile|nginx|env|properties|cmake)$/.test(lang) || /^#!/.test(code);
    var re = useHash ? RE_HASH : RE_NOHASH;
    re.lastIndex = 0;
    var out = "", m;
    while ((m = re.exec(code)) !== null) {
      if (m[1] != null) out += '<span class="tok-c">' + esc(m[1]) + "</span>";
      else if (m[2] != null) out += '<span class="tok-s">' + esc(m[2]) + "</span>";
      else if (m[3] != null) out += '<span class="tok-n">' + esc(m[3]) + "</span>";
      else if (m[4] != null) out += (KWSET[m[4]] ? '<span class="tok-k">' + esc(m[4]) + "</span>" : esc(m[4]));
      else out += esc(m[5]);
      if (re.lastIndex === m.index) re.lastIndex++;   // chong ket vong lap
    }
    return out;
  }

  // ---------------------------------------------------------------- artifact registry + phat hien
  var registry = {};   // id -> { type, lang, code }
  var _choTrinhSua = false;   // dang render cho trinh sua .md (xem mdToHtml)
  var _thuMucForRender = "";  // thu muc chua file .md dang render (xem mdToHtml / ungVienAnh)
  var _anhVForRender = "";    // phien ban anh cua bong bong dang render (xem phienBanAnh)
  var _chatForRender = false; // an AI's answer is being drawn (opts.chat): see remoteImageHost
  function fenceType(lang, code) {
    lang = (lang || "").trim().toLowerCase();
    var head = code.slice(0, 400).replace(/^\s+/, "").toLowerCase();
    if (lang === "mermaid") return "mermaid";
    if (lang === "svg" || /^<svg[\s>]/.test(head)) return "svg";
    if (lang === "html" || lang === "xml" || /^<!doctype html|^<html[\s>]/.test(head)) return "html";
    var lines = code.split("\n").length;
    if (lines >= 24 || code.length >= 800) return "code";   // file code dai -> artifact
    return "";   // code ngan -> khoi code inline
  }
  function artTitle(type, lang) {
    if (type === "html") return tw("crender.art_html");
    if (type === "svg") return tw("crender.art_svg");
    if (type === "mermaid") return tw("crender.art_mermaid");
    return tw("crender.art_code", { lang: (lang || "text").toUpperCase() });
  }
  function artIcon(type) {
    return ic(type === "html" ? "globe" : type === "svg" ? "image" : type === "mermaid" ? "chart-column" : "file");
  }
  function artifactCard(type, lang, code) {
    var id = hashId(type + "" + code);
    registry[id] = { type: type, lang: lang, code: code };
    var sub = tw("crender.art_lines", { count: code.split("\n").length });
    return '<div class="jv-art" role="button" tabindex="0" data-art="' + id + '">' +
      '<span class="jv-art-ic">' + artIcon(type) + "</span>" +
      '<span class="jv-art-meta"><span class="jv-art-title">' + esc(artTitle(type, lang)) + "</span>" +
      '<span class="jv-art-sub">' + esc(sub) + "</span></span>" +
      '<span class="jv-art-open">' + esc(tw("crender.art_open")) + ' ▸</span></div>';
  }

  function codeBlockHtml(lang, code, streaming) {
    var live = streaming ? " code-live" : "";
    return '<div class="code-wrap' + live + '">' +
      '<div class="code-head"><span class="code-lang">' + esc(lang || "text") + "</span>" +
      '<button class="code-copy" type="button">⧉ Copy</button></div>' +
      '<pre class="code-block">' + highlight(code, lang) + "</pre></div>";
  }
  // Khoi ```dataview (cam hung obsidian-dataview): giu truy van trong data-dv-q (encode de an toan
  // attribute), dataview.js tu phat hien va chay. contenteditable=false de trong WYSIWYG khong sua
  // nham ket qua; turndown rule (console.js) tra lai dung fence goc khi luu.
  function dataviewHtml(lang, code) {
    var title = lang === "tasks" ? ic("list-todo") + " " + esc(tw("crender.dv_tasks")) : ic("table-2") + " Dataview";
    return '<div class="jv-dataview" contenteditable="false" data-dv-lang="' + esc(lang) +
      '" data-dv-q="' + esc(encodeURIComponent(code)) + '">' +
      '<div class="jv-dv-head"><span class="jv-dv-title">' + title + "</span></div>" +
      '<div class="jv-dv-body"><span class="jv-dv-wait">' + esc(tw("crender.dv_running")) + '</span></div></div>';
  }
  function renderFence(info, code, streaming) {
    var lang = (info || "").trim().split(/\s+/)[0] || "";
    code = code.replace(/\n$/, "");
    if (streaming) return codeBlockHtml(lang, code, true);   // fence chua dong: khoi code song, chua thanh artifact
    if (/^(dataview(js)?|tasks)$/i.test(lang)) return dataviewHtml(lang.toLowerCase(), code);
    // Explicit inline drawings use the browser's inert image decoder, never live SVG markup.
    if (!_choTrinhSua && lang.toLowerCase() === "svg-inline" && code.length <= 48000 && /^\s*<svg[\s>]/i.test(code)) {
      try {
        var preview = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(code);
        var key = hashId("svg" + code);
        registry[key] = { type: "svg", lang: "svg", code: code };
        return '<button type="button" class="vc-drawing jv-art" data-art="' + key + '" aria-label="' +
          esc(tw("crender.art_svg")) + '"><img loading="lazy" alt="" src="' + esc(preview) + '"></button>';
      } catch (e) { /* Invalid unicode: keep the normal artifact. */ }
    }
    var type = fenceType(lang, code);
    // Trong TRINH SUA: khoi code dai (type "code") giu nguyen hinh khoi code de con doc va
    // sua duoc tai cho. Thu no thanh the artifact la noi dung "bien mat" giua file - dung
    // canh chu repo bao 27/08 (mot the "Ma TEXT · 30 dong" nam giua .md). Turndown da co
    // luat jvcodewrap nen luu van tra ve dung fence ``` goc.
    // mermaid/svg/html VAN la the: chung co ban xem truoc that su, va tu 0.47.7 bam duoc
    // ca trong trinh sua (xem chot .jv-art trong handler click).
    if (type && !(_choTrinhSua && type === "code")) return artifactCard(type, lang, code);
    return codeBlockHtml(lang, code, false);
  }

  // ---------------------------------------------------------------- anh, link, bang
  // Anh khong tai duoc (404 vi da het han trong vung cache, bi xoa tay, hay doi ten) -> thay
  // bang o xam co chu, thay vi de icon vo tro. Phai xuat ra window (xem cuoi file) vi chuoi
  // onerror noi tuyen chay o pham vi toan cuc, khong thay bien trong IIFE nay.
  // Anh khong tai duoc thi CHUA chac la het han: rat hay gap la ghep sai brain (mo hoi thoai
  // cu trong khi dang chon brain khac). Cau cu do het cho "het han" nen nguoi dung tuong file
  // da bi xoa va di tim nham cho. Noi trung tinh + kem ten file de con lan ra.
  function imgGone(el) {
    // Con cho khac de thu thi THU, dung bo cuoc ngay: mot duong dan tuong doi co the nam o thu
    // muc cua note, o goc brain, hay trong attachments (xem ungVienAnh). Doi src la trinh duyet
    // tai lai, va tai hong lan nua thi chinh ham nay chay tiep voi danh sach da ngan di.
    try {
      var con = String(el.getAttribute("data-jv-thu") || "").split("|").filter(Boolean);
      if (con.length) {
        var ke = con.shift();
        if (con.length) el.setAttribute("data-jv-thu", con.join("|"));
        else el.removeAttribute("data-jv-thu");
        // The <a> boc ngoai phai di theo, khong thi bam vao anh lai mo dung cai URL vua hong.
        var a = el.parentNode;
        if (a && a.tagName === "A" && a.className === "jv-img-link") a.setAttribute("href", ke);
        // A player's link stands right under it (mediaHtml): it downloads the file that plays, not the missing one.
        var under = el.nextSibling, at = ke.match(/[?&]path=([^&]*)/);
        if (at && under && under.tagName === "A" && under.getAttribute("data-vault-path")) {
          under.setAttribute("href", ke + "&dl=1");
          under.setAttribute("data-vault-path", decodeQueryPart(at[1]));
        }
        el.setAttribute("src", ke);
        return;
      }
    } catch (e) {}
    if (/^(VIDEO|AUDIO)$/.test(el.tagName || "")) return;   // the file's link stands under the player already
    var box = document.createElement("span");
    box.className = "chat-img-gone";
    var ten = "";
    try {
      var src = String(el.getAttribute("src") || "");
      var m = src.match(/[?&]path=([^&]*)/);
      ten = m ? decodeQueryPart(m[1]).split("/").pop() : src.split("/").pop();
    } catch (e) { ten = ""; }
    box.textContent = ten ? tw("crender.img_gone_ten", { ten: ten }) : tw("crender.img_gone");
    box.title = tw("crender.img_gone_hint");
    el.replaceWith(box);
  }
  // duPhong (tuy chon): cac URL thu TIEP THEO neu URL dau tai hong. Xem ungVienAnh.
  // Phien ban anh cua bong bong dang render (opts.anhV, 0.65.33). Gan vao duong /files/raw de AI
  // ghi de anh cu bang anh moi cung ten thi tin moi van hien anh MOI: cung mot URL thi trinh
  // duyet dung lai anh da nap. Trinh sua .md khong truyen anhV nen duong dan trong no y nguyen.
  function phienBanAnh(u) {
    return (_anhVForRender && /^\/files\/raw\?/.test(u)) ? u + "&v=" + encodeURIComponent(_anhVForRender) : u;
  }
  // The part after | in an Obsidian-style ![[image|..]]: "300" / "300x200" is the image SIZE,
  // text is alt text. Returns null when empty.
  function imageSize(s) {
    s = String(s == null ? "" : s).trim();
    if (!s) return null;
    var m = /^(\d{1,5})(?:x(\d{1,5}))?$/i.exec(s);
    if (m) return { w: +m[1], h: m[2] ? +m[2] : 0 };
    return { alias: s };
  }
  // In an answer (opts.chat) an image from a site Javis does not know waits for one tap. After it, that site's images
  // show by themselves on this device. The hosts below, the picture servers of the big services an owner's answers come
  // from, show at once. Notes in the .md editor are not touched.
  var IMAGE_HOSTS = ["fbcdn.net", "cdninstagram.com", "zdn.vn", "zadn.vn", "ytimg.com", "ggpht.com",
    "lh3.googleusercontent.com", "lh4.googleusercontent.com", "lh5.googleusercontent.com", "lh6.googleusercontent.com",
    "content.pancake.vn", "statics.pancake.vn", "cdn-images.kiotviet.vn", "hstatic.net", "dktcdn.net", "nvncdn.com",
    "cdn.shopify.com", "susercontent.com", "slatic.net", "tiktokcdn.com", "twimg.com", "upload.wikimedia.org",
    "images.unsplash.com", "images.pexels.com"];
  var IMAGE_HOSTS_KEY = "javis.chat.imageHosts";
  function openedImageHosts() {
    try {
      var a = JSON.parse(window.localStorage.getItem(IMAGE_HOSTS_KEY) || "[]");
      return Array.isArray(a) ? a.map(String) : [];
    } catch (e) { return []; }
  }
  // The other site this image would be fetched from without a tap yet, or "" when it may load now.
  function remoteImageHost(u) {
    var here = "", to, home;
    try { here = String(window.location.href || ""); } catch (e) {}
    // Read the address the way the browser will, whatever it looks like.
    try {
      home = new URL(/^https?:/i.test(here) ? here : "http://localhost/");
      to = new URL(String(u || ""), home);
    } catch (e) { return ""; }
    if (!/^https?:$/.test(to.protocol) || to.host === home.host) return "";
    var name = to.hostname.toLowerCase().replace(/\.$/, "");
    var known = to.protocol === "https:" && !to.port && IMAGE_HOSTS.some(function (h) {
      return name === h || name.slice(-h.length - 1) === "." + h;
    });
    return known || openedImageHosts().indexOf(to.host) >= 0 ? "" : to.host;
  }
  function heldImageHtml(host, u, alt) {
    return '<button type="button" class="chat-img-held" data-img-host="' + esc(host) + '" data-img-url="' + esc(u) +
      '" data-img-alt="' + esc(alt || "") + '" title="' + esc(tw("crender.img_held_hint")) + '">' + ic("image") + " <span>" +
      (alt ? "<b>" + esc(alt) + "</b> " : "") + esc(tw("crender.img_held", { host: host })) + "</span></button>";
  }
  function openHeldImages(btn) {
    var host = btn.getAttribute("data-img-host") || "";
    try {
      var a = openedImageHosts().filter(function (h) { return h !== host; });
      a.push(host);
      window.localStorage.setItem(IMAGE_HOSTS_KEY, JSON.stringify(a.slice(-100)));
    } catch (e) {}
    var all = Array.prototype.slice.call(document.querySelectorAll(".chat-img-held"));
    if (all.indexOf(btn) < 0) all.push(btn);
    all.forEach(function (b) {
      if (b.getAttribute("data-img-host") !== host) return;
      var box = b.parentNode, at = box && box.children ? Array.prototype.indexOf.call(box.children, b) : -1;
      b.outerHTML = imgHtml(b.getAttribute("data-img-url") || "", b.getAttribute("data-img-alt") || "", "");
      // The button that had the focus is gone: hand it to the picture's link, for a keyboard or a screen reader.
      if (b === btn && at >= 0 && box.children[at] && box.children[at].focus) box.children[at].focus({ preventScroll: true });
    });
  }
  // The players a video or audio file gets, by the extension of its path ("" for any other file). One place for both
  // ways a model writes the file: a link [x](a.mp4) and an image ![x](a.mp4) (#2241, #2748).
  // more: other places to try when the file is not at `url`, like a picture (ungVienAnh).
  function playerHtml(path, url, more) {
    path = String(path || "").split(/[?#]/)[0];
    more = (more || []).map(phienBanAnh).filter(function (x) { return x && x !== url; });
    var retry = more.length ? ' data-jv-thu="' + esc(more.join("|")) + '" onerror="jvImgGone(this)"' : "";
    if (AUDIO_EXT_RE.test(path)) return '<audio class="jv-audio" controls preload="none" src="' + esc(url) + '"' + retry + '></audio> ';
    if (VIDEO_EXT_RE.test(path)) return '<video class="jv-video" controls playsinline preload="metadata" src="' + esc(url) + '"' + retry + '></video>';
    return "";
  }
  // ![caption](clip.mp4): an <img> cannot show it, so draw the player with the file's link under it. A file on another
  // server is only linked: a player would call that server by itself, which is what the held picture above prevents.
  // The .md editor never comes here: its save turns the <img> back into the exact markdown.
  function mediaHtml(u, alt, rawpath, more) {
    var vault = !!(rawpath && isVaultRel(rawpath)), path = rawpath || u;
    var player = playerHtml(path, u, vault ? more : null);
    if (!player) return "";
    var name = esc(alt || String(path).split(/[?#]/)[0].split("/").pop());
    var href = safeHref(u);
    if (vault) return player + "<a " + vaultLink(path) + ">" + name + "</a>";
    if (!href) return name;
    var link = '<a href="' + esc(href) + '" title="' + esc(href) + '" target="_blank" rel="noopener">' + name + "</a>";
    return (_chatForRender && remoteImageHost(u)) ? link : player + link;
  }
  // attrs: extra attributes for the <img> tag (wiki, size, alias). data-vault-path sits ON the
  // <img> so the editor's turndown rule "wikiimg" recognizes it and saves back exactly ![[..]] /
  // ![](..); otherwise the image saves as ![x](/files/raw?brain=...) with the brain name baked in.
  function imgHtml(u, alt, rawpath, duPhong, attrs) {
    u = phienBanAnh(u);
    attrs = attrs || {};
    var player = _choTrinhSua ? "" : mediaHtml(u, alt, rawpath, duPhong);
    if (player) return player;
    var held = _chatForRender ? remoteImageHost(u) : "";
    if (held) return heldImageHtml(held, u, alt);
    var con = (duPhong || []).map(phienBanAnh).filter(function (x) { return x && x !== u; });
    var isVault = !!(rawpath && isVaultRel(rawpath));
    var extra = "";
    if (isVault) extra += ' data-vault-path="' + esc(String(rawpath).replace(/^\.?\//, "")) + '"';
    if (attrs.wiki) extra += ' data-img-wiki="1"';
    if (attrs.size && attrs.size.w) {
      var sizeAttr = attrs.size.w + (attrs.size.h ? "x" + attrs.size.h : "");
      extra += ' data-img-size="' + esc(sizeAttr) + '" style="width:' + attrs.size.w + "px" +
        (attrs.size.h ? ";height:" + attrs.size.h + "px" : "") + '"';
    } else if (attrs.size && attrs.size.alias) {
      extra += ' data-img-alias="' + esc(attrs.size.alias) + '"';
    }
    var img = '<img class="chat-img" src="' + esc(u) + '" alt="' + esc(alt || "") + '"' + extra +
      (con.length ? ' data-jv-thu="' + esc(con.join("|")) + '"' : "") +
      ' loading="lazy" onerror="jvImgGone(this)">';
    // Bam vao anh = XEM PHONG TO (lightbox), khong phai tai ve. Truoc day anh trong vault duoc
    // boc trong <a download> nen bam mot cai la file rot xuong may - muon xem cho ro thi phai
    // mo file vua tai, rat vong (chu repo bao 2026-07-31). Tai ve van con, nam trong lightbox.
    //
    // VAN giu the <a> tro thang toi anh (khong con dl=1): nho vay Ctrl/Cmd/giua chuot mo anh
    // goc ra tab moi nhu moi link khac - handler o duoi chi chan cu bam THUONG.
    var h = safeHref(rawpath && isVaultRel(rawpath) ? u : u);
    if (!h) return img;
    var vp = (rawpath && isVaultRel(rawpath))
      ? ' data-vault-path="' + esc(String(rawpath).replace(/^\.?\//, "")) + '"' : "";
    return '<a class="jv-img-link" href="' + esc(h) + '"' + vp +
      ' target="_blank" rel="noopener" title="' + esc(tw("chat.att_zoom")) + '">' + img + "</a>";
  }
  // ---------------------------------------------------------------- frontmatter YAML
  // Khoi `---\n...\n---` o DAU mot file .md la METADATA (type, status, created...), khong phai
  // van ban de soan. Truoc ban nay no roi vao luat "--- = duong ke ngang", nen mo mot note trong
  // trinh sua WYSIWYG roi bam Luu la frontmatter bien thanh "* * *" cong may dong chu roi: file
  // hong that su, va moi thu doc metadata (Javis, dataview, Obsidian) doc truot tu do. Chu repo
  // gap dung canh nay 2026-08-13 ("mot so file .md dang khong doc duoc").
  //
  // Cach chua: cat ra thanh MOT khoi rieng, contenteditable=false, va giu NGUYEN VAN trong
  // data-fm. Luat turndown "jvfrontmatter" (console.js) tra lai dung chuoi do khi luu - cung co
  // che ma khoi dataview / code block da dung.
  var FRONTMATTER_RE = /^\uFEFF?---[ \t]*\r?\n[\s\S]*?\r?\n---[ \t]*(?:\r?\n|$)/;
  function frontmatterHtml(block) {
    var than = String(block)
      .replace(/^\uFEFF?---[ \t]*\r?\n/, "")
      .replace(/\r?\n---[ \t]*\r?\n?$/, "");
    return '<div class="jv-fm" contenteditable="false" data-fm="' + esc(encodeURIComponent(block)) + '">' +
      '<div class="jv-fm-head">' + ic("tag") + " " + esc(tw("crender.fm_title")) + "</div>" +
      '<pre class="jv-fm-body">' + esc(than) + "</pre></div>";
  }
  function tableHtml(tbl) {
    var rows = tbl.trim().split("\n").filter(function (r) { return r.trim(); });
    var cells = function (r) { return r.replace(/^\||\|$/g, "").split("|").map(function (c) { return c.trim(); }); };
    var head = cells(rows[0]);
    var aligns = rows[1] ? cells(rows[1]).map(function (c) {
      if (/^:-+:$/.test(c)) return "center";
      if (/^-+:$/.test(c)) return "right";
      return "";
    }) : [];
    var alAttr = function (i) { return aligns[i] ? ' style="text-align:' + aligns[i] + '"' : ""; };
    var body = rows.slice(2).map(cells);
    var th = head.map(function (c, i) { return "<th" + alAttr(i) + ">" + inline(c) + "</th>"; }).join("");
    var trs = body.map(function (r) {
      return "<tr>" + r.map(function (c, i) { return "<td" + alAttr(i) + ">" + inline(c) + "</td>"; }).join("") + "</tr>";
    }).join("");
    // BOC trong mot khung cuon ngang. Bang de nguyen thi trinh duyet bop cot cho vua khung:
    // tren dien thoai mot bang 3 cot ep vao 360px con moi o vai ky tu, chu vo doc thanh tung
    // chu cai (chu repo gui anh 21/09). Thay vao do giu be rong tu nhien cua cot roi cho VUOT
    // NGANG de doc tiep, dung cach app Claude lam.
    //
    // Lop boc la mot <div> tron: turndown (ban WYSIWYG cua trinh sua .md) di xuyen qua no va
    // van tra ve dung bang markdown cu - da thu that voi turndown 7.2 + plugin gfm, ket qua y
    // het khi khong boc. Nen KHONG can them luat turndown nao.
    return '<div class="md-tablewrap"><table class="md-table"><thead><tr>' + th +
      "</tr></thead><tbody>" + trs + "</tbody></table></div>";
  }

  // ---------------------------------------------------------------- math (KaTeX)
  // Owner 15/11/2026: formulas showed as raw "$\frac{a}{b}$" in chat. KaTeX is loaded from the CDN the first time
  // a formula appears, like mermaid. Until it arrives (or when offline) the TeX shows as text in a .jv-math span;
  // once loaded, those spans are drawn in place and later renders call katex.renderToString directly.
  // KaTeX escapes its input and runs with trust:false, so \href / \htmlClass and friends cannot add markup.
  // The CDN code runs with full rights in the owner's dashboard, so both files are pinned by hash (SRI): a changed
  // file on the CDN is refused and the formula stays as plain text. Bumping KX_VER means new hashes, taken from the
  // npm tarball: `npm pack katex@X`, then `openssl dgst -sha384 -binary dist/<file> | openssl base64 -A`.
  var KX_VER = "0.16.11", kxState = 0;   // 0 not loaded, 1 loading, 2 ready, 3 failed
  var KX_SRI = {
    js: "sha384-7zkQWkzuo3B5mTepMUcHkMB5jZaolc2xDwL6VFqjFALcbeS9Ggm/Yr2r3Dy4lfFg",
    css: "sha384-nB0miv6/jRmo5UMMR1wu3Gz6NLsoTkbqJghGIsx//Rlm+ZU03BU6SQNC66uf4l5+"
  };
  function katexOpts(display) {
    return { displayMode: !!display, throwOnError: false, strict: "ignore", trust: false, output: "htmlAndMathml" };
  }
  function upgradeMath(root) {
    var k = window.katex;
    if (!k || !root || !root.querySelectorAll) return;
    var els = root.querySelectorAll(".jv-math[data-tex]");
    for (var i = 0; i < els.length; i++) {
      var el = els[i], d = el.classList.contains("jv-math-d");
      try { k.render(el.getAttribute("data-tex"), el, katexOpts(d)); el.removeAttribute("data-tex"); } catch (e) {}
    }
  }
  function loadKatex() {
    if (kxState || typeof document === "undefined" || !document.head) return;
    kxState = 1;
    var base = "https://cdn.jsdelivr.net/npm/katex@" + KX_VER + "/dist/";
    var css = document.createElement("link");
    css.rel = "stylesheet"; css.href = base + "katex.min.css";
    css.integrity = KX_SRI.css; css.crossOrigin = "anonymous";
    document.head.appendChild(css);
    var s = document.createElement("script");
    s.src = base + "katex.min.js";
    s.integrity = KX_SRI.js; s.crossOrigin = "anonymous";
    s.onload = function () { kxState = window.katex ? 2 : 3; upgradeMath(document); };
    s.onerror = function () { kxState = 3; };
    document.head.appendChild(s);
  }
  function mathHtml(tex, display) {
    var k = (typeof window !== "undefined") ? window.katex : null;
    if (k) {
      try {
        var out = k.renderToString(tex, katexOpts(display));
        return display ? '<div class="jv-math-block">' + out + "</div>" : out;
      } catch (e) {}
    }
    loadKatex();
    var t = display ? "div" : "span";
    return "<" + t + ' class="jv-math' + (display ? " jv-math-d jv-math-block" : "") + '" data-tex="' + esc(tex) + '">' +
      esc(display ? "$$" + tex + "$$" : "$" + tex + "$") + "</" + t + ">";
  }
  // Finds $$..$$, \[..\], \(..\) and $..$ in text whose code is already in placeholders. A single $ only opens
  // when a non-space follows and closes when a non-space precedes and no digit follows, so "$5 and $10" stays money.
  function replaceMath(raw, put) {
    function blk(_m, tex) { return tex.trim() ? "\n" + put(mathHtml(tex.trim(), true)) + "\n" : _m; }
    raw = raw.replace(/\$\$([\s\S]+?)\$\$/g, blk);
    raw = raw.replace(/\\\[([\s\S]+?)\\\]/g, blk);
    raw = raw.replace(/\\\(([^\n]+?)\\\)/g, function (_m, tex) { return put(mathHtml(tex.trim(), false)); });
    return raw.replace(/(^|[^\\$\w])\$(?=\S)([^$\n]*?\S)\$(?![\d$])/g, function (_m, pre, tex) {
      return pre + put(mathHtml(tex, false));
    });
  }

  // ---------------------------------------------------------------- inline (dam/nghieng/gach/xuong dong)
  function inline(s) {
    s = esc(s);
    s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<em>$2</em>")
      .replace(/~~([^~]+)~~/g, "<del>$1</del>")
      .replace(/\b_([^_\n]+)_\b/g, "<em>$1</em>")
      .replace(/\n/g, "<br>");
    // Go dau \ thoat cua markdown (CUOI CUNG, sau khi da bat nhan manh - go truoc thi "\*" lai
    // thanh in nghieng, dung y nghia nguoc lai). Hai cai duoc cung mot nhat:
    //   - Dung chuan markdown: "\*" hien ra dau sao, khong hien ca dau gach cheo.
    //   - CHONG DON BACKSLASH trong trinh sua. Turndown thoat "1." dau dong thanh "1\.", ma neu
    //     o day khong go ra thi lan luu sau turndown lai thoat chinh dau gach do -> "1\\.", roi
    //     "1\\\." - moi lan mo file ra sua la file ban them mot lop (do trong file chu repo gui
    //     2026-08-13). Go ra thi vong lap dung yen: "1." -> "1\." -> "1." -> "1\.".
    // Code (fence lan inline) da nam trong placeholder tu truoc nen KHONG dinh nhat nay.
    return s.replace(/\\([\\`*_{}\[\]()#+\-.!>~|])/g, "$1");
  }

  // ---------------------------------------------------------------- block parse (line-based, ben hon regex)
  function isListLine(s) { return /^(\s*)([-*+]|\d+[.)])\s+/.test(s); }
  function buildList(lines) {
    var items = [];
    for (var k = 0; k < lines.length; k++) {
      var m = /^(\s*)([-*+]|\d+[.)])\s+(.*)$/.exec(lines[k]);
      if (m) {
        var indent = m[1].replace(/\t/g, "    ").length;
        var ordered = /\d/.test(m[2]);
        var content = m[3], chk = null;
        var cm = /^\[([ xX])\]\s+(.*)$/.exec(content);
        if (cm) { chk = /[xX]/.test(cm[1]); content = cm[2]; }
        items.push({ indent: indent, ordered: ordered, checked: chk, lines: [content], children: [] });
      } else if (items.length) {
        items[items.length - 1].lines.push(lines[k].trim());   // dong noi tiep cua item tren
      }
    }
    var root = { children: [], indent: -1 }, stack = [root];
    items.forEach(function (it) {
      while (stack.length > 1 && it.indent <= stack[stack.length - 1].indent) stack.pop();
      stack[stack.length - 1].children.push(it);
      stack.push(it);
    });
    return renderList(root.children);
  }
  function renderList(items) {
    if (!items.length) return "";
    var tag = items[0].ordered ? "ol" : "ul";
    var html = "<" + tag + ">";
    items.forEach(function (it) {
      var box = it.checked == null ? "" :
        '<input type="checkbox" class="md-cb" contenteditable="false"' + (it.checked ? " checked" : "") + "> ";
      var cls = it.checked == null ? "" : ' class="task-item"';
      html += "<li" + cls + ">" + box + inline(it.lines.join(" ")) +
        (it.children.length ? renderList(it.children) : "") + "</li>";
    });
    return html + "</" + tag + ">";
  }
  function blockParse(text) {
    var lines = text.split("\n"), out = [], i = 0, n = lines.length, para = [];
    function flushPara() { if (para.length) { out.push("<p>" + inline(para.join("\n")) + "</p>"); para = []; } }
    var BLOCK_ONLY = new RegExp("^\\s*" + OPEN + _phTag + "\\d+" + CLOSE + "\\s*$");
    while (i < n) {
      var line = lines[i];
      if (/^\s*$/.test(line)) { flushPara(); i++; continue; }
      if (BLOCK_ONLY.test(line)) { flushPara(); out.push(line.trim()); i++; continue; }
      var h = /^(#{1,6})\s+(.*)$/.exec(line);
      if (h) { flushPara(); var lv = h[1].length; out.push("<h" + lv + ">" + inline(h[2].trim()) + "</h" + lv + ">"); i++; continue; }
      if (/^\s*([-*_])\s*(?:\1\s*){2,}$/.test(line)) { flushPara(); out.push("<hr>"); i++; continue; }
      if (/^\s*>\s?/.test(line)) {
        flushPara();
        var q = [];
        while (i < n && /^\s*>\s?/.test(lines[i])) { q.push(lines[i].replace(/^\s*>\s?/, "")); i++; }
        out.push("<blockquote>" + blockParse(q.join("\n")) + "</blockquote>");
        continue;
      }
      if (isListLine(line)) {
        flushPara();
        var block = [];
        while (i < n) {
          if (isListLine(lines[i]) || /^\s+\S/.test(lines[i])) { block.push(lines[i]); i++; continue; }
          if (/^\s*$/.test(lines[i]) && i + 1 < n && (isListLine(lines[i + 1]) || /^\s+\S/.test(lines[i + 1]))) { i++; continue; }
          break;
        }
        out.push(buildList(block));
        continue;
      }
      para.push(line); i++;
    }
    flushPara();
    return out.join("\n");
  }

  // ---------------------------------------------------------------- entry: markdown -> html
  // brain (tuy chon): brain cua HOI THOAI chua tin nhan nay. Bo trong = brain dang chon.
  // Dat quanh phan than de moi duong dan tuong doi trong tin nhan (anh, link file, wikilink)
  // deu phan giai theo dung brain do. mdToHtml chay dong bo nen bien module nay khong dan xen.
  // opts.trinhSua = true: dang render cho TRINH SUA .md chu khong phai bong bong chat.
  // Khac biet duy nhat: khoi code dai giu nguyen hinh khoi code thay vi thu thanh the
  // artifact (xem renderFence) - trong mot trinh sua thi noi dung phai NHIN THAY va sua
  // duoc, khong phai nam sau mot cai the.
  function mdToHtml(raw, brain, opts) {
    var truoc = _brainForRender, truocTS = _choTrinhSua, truocTM = _thuMucForRender, truocAV = _anhVForRender;
    var chatBefore = _chatForRender;
    _chatForRender = !!(opts && opts.chat);
    _anhVForRender = String((opts && opts.anhV) || "");
    _brainForRender = (brain == null || brain === "") ? null : String(brain);
    _choTrinhSua = !!(opts && opts.trinhSua);
    // opts.thuMuc: thu muc chua CHINH file .md nay, de duong dan tuong doi trong no phan giai
    // dung nhu Obsidian/VS Code. Bo trong = giu hanh vi cu (phan giai theo goc brain).
    _thuMucForRender = String((opts && opts.thuMuc) || "").replace(/^\.?\//, "").replace(/\/+$/, "");
    try { return _mdToHtmlThan(raw); }
    finally { _brainForRender = truoc; _choTrinhSua = truocTS; _thuMucForRender = truocTM; _anhVForRender = truocAV;
      _chatForRender = chatBefore; }
  }
  // ---------------------------------------------------------------- streaming: how much is settled
  // While an answer streams, app.js used to render the WHOLE text again on every flush and replace the bubble. For a
  // 20,000 character answer that is over a hundred full parses, each followed by a layout of the whole bubble
  // (measured on a throttled phone: 43 long tasks). Most of that text is finished: only the last block is still
  // growing. streamCut says how much of the text can be rendered once and left alone.
  //
  // streamCut(text, from) -> an index >= from. text.slice(from, index) is a run of COMPLETE top-level blocks and
  // text.slice(index) is what may still change. `from` must be an index returned earlier (or 0). The rule is
  // conservative, because a wrong cut shows until the final full render replaces the bubble:
  //   - never inside a code fence (counted the way the renderer finds them: every ``` toggles), an HTML comment
  //     (JAVIS_CARD, JAVIS_ASK) or the frontmatter of the first block;
  //   - only at a blank line, and only when the line before it and the line after it are plain text or headings.
  //     Lists (numbering continues across blank lines), tables, quotes and indented text stay in the growing part
  //     until something plain follows them;
  //   - only before a line that is complete (ends in a newline), so a half-written "- " or "```" is never judged.
  var _ST_STRUCT = /^(\s*([-*+]|\d+[.)])\s|\s{2,}\S|\t|\s*\||\s*>|\s*-{3,}\s*$|\s*<!--)/;
  // Fence state after one line, the way the renderer's own pattern reads it: outside a fence the first ``` on a line
  // opens one and the rest of that line is its info string; inside, the first ``` closes it wherever it stands, and
  // what follows on the line is ordinary text again (so it may open the next one). Returns [inFence, touched].
  function _fenceAfter(line, fence) {
    var pos = 0, touched = false;
    for (;;) {
      var at = line.indexOf("```", pos);
      if (at === -1) return [fence, touched || fence];
      touched = true;
      if (!fence) return [true, true];
      fence = false;
      pos = at + 3;
    }
  }
  function streamCut(text, from) {
    text = String(text == null ? "" : text);
    var n = text.length, i = Math.max(0, from | 0), cut = i;
    if (i === 0 && /^\uFEFF?---[ \t]*\r?\n/.test(text)) {
      var fm = FRONTMATTER_RE.exec(text);
      if (!fm || fm[0].charAt(fm[0].length - 1) !== "\n") return 0;   // frontmatter still open: nothing is settled
      i = fm[0].length;
    }
    var fence = false, comment = false, blank = false, prevPlain = false, seen = false;
    while (i < n) {
      var nl = text.indexOf("\n", i);
      if (nl === -1) break;                    // the last line is still being written
      var line = text.slice(i, nl), start = i;
      i = nl + 1;
      var wasFence = fence;
      var fa = _fenceAfter(line, fence);
      fence = fa[0];
      if (wasFence) {
        prevPlain = false; blank = false; seen = true;
        continue;
      }
      if (comment) {
        fence = false;                          // a ``` inside a hidden comment is not a fence
        if (line.indexOf("-->") !== -1) comment = false;
        prevPlain = false; blank = false; seen = true;
        continue;
      }
      if (!line.trim()) { blank = true; continue; }
      var plain = !fa[1] && !_ST_STRUCT.test(line);
      if (plain && blank && prevPlain && seen) cut = start;
      if (!fence) {
        var oc = line.lastIndexOf("<!--");
        if (oc !== -1 && line.indexOf("-->", oc) === -1) { comment = true; plain = false; }
      }
      prevPlain = plain; blank = false; seen = true;
    }
    return cut;
  }

  function visibleMarkdown(raw) {
    raw = String(raw == null ? "" : raw);
    // Bo HTML comment (khoi dieu khien JAVIS_* luon vo hinh), ke ca comment chua dong luc stream
    return raw.replace(/<!--[\s\S]*?-->/g, "").replace(/<!--[\s\S]*$/, "");
  }

  function _mdToHtmlThan(raw) {
    var ph = [];
    var tag = _phTag = newPlaceholderTag();
    function put(html) { ph.push(html); return OPEN + tag + (ph.length - 1) + CLOSE; }
    raw = String(raw == null ? "" : raw).replace(SENTINEL_RE, "");
    // 0.201.0: JAVIS_CARD blocks (charts, number tiles, buttons) are drawn in place before hidden comments go (chat-card.js).
    if (typeof window !== "undefined" && window.JavisCard) raw = window.JavisCard.replaceIn(raw, put, {
      brain: brainPath(),
      chat: _chatForRender,
      image: function (src, label) { return imgHtml(resolveSrc(src), label, src); }
    });
    raw = visibleMarkdown(raw);

    // 0) frontmatter YAML o DAU file .md -> khoi rieng, KHONG cho sua, giu nguyen van de luu lai
    //    dung tung ky tu. Xem frontmatterHtml ben duoi de biet vi sao day la mot loi mat du lieu.
    raw = raw.replace(FRONTMATTER_RE, function (m) { return put(frontmatterHtml(m)) + "\n"; });
    // 1) code fence hoan chinh (phai xu ly truoc moi thu)
    raw = raw.replace(/```([^\n]*)\n([\s\S]*?)```/g, function (_m, info, code) {
      return "\n" + put(renderFence(info, code, false)) + "\n";
    });
    // 1b) dang stream: fence mo chua dong o cuoi -> khoi code song
    raw = raw.replace(/```([^\n]*)\n([\s\S]*)$/, function (_m, info, code) {
      return "\n" + put(renderFence(info, code, true)) + "\n";
    });
    // 2) inline code, before tables/images/links/emphasis. A vault path (`Javis/loops/x.md`) becomes a link to open it.
    raw = raw.replace(/`([^`\n]+)`/g, function (_m, c) {
      var code = "<code>" + esc(c) + "</code>";
      var ap = appCodePath(c);
      if (ap) return put(appCodeHtml(ap, esc(c)));
      // Full path outside the brain: a link shows the name, the path in the tooltip; where it cannot open, plain code.
      var lt = codeLocalTarget(c);
      if (lt && lt.local) return put(canOpenLocal() ? "<a " + localLinkAttrs(lt.local, "jv-fcode") + "><code>" + esc(localName(lt.local)) + "</code></a>" : code);
      if (lt && lt.vault) return put("<a " + vaultLink(lt.vault, "jv-fcode") + ">" + code + "</a>");
      var p = codeFilePath(c);
      if (p) return put("<a " + vaultLink(p, "jv-fcode") + ">" + code + "</a>");
      return put(code);
    });
    // 2b) cong thuc toan (sau code de `$x$` trong code giu nguyen). Trinh sua bo qua: turndown khong doc nguoc duoc KaTeX.
    if (!_choTrinhSua) raw = replaceMath(raw, put);
    // 3) anh vault ![[..]] + anh markdown ![]() (giu URL qua placeholder de khong bi escape)
    raw = raw.replace(/!\[\[([^\]|]+?)(?:\|([^\]]*))?\]\]/g, function (_m, name, after) {
      name = name.trim();
      var uvW = ungVienAnh(name);
      var size = imageSize(after);
      return put(imgHtml(uvW[0] || resolveSrc(name), (size && size.alias) || name, name, uvW.slice(1),
                         { wiki: true, size: size }));
    });
    // 3b) wikilink [[target]] / [[target|alias]] (anh ![[..]] da an o tren) -> link dieu huong nhu Wikipedia
    raw = raw.replace(/\[\[([^\[\]\n|]+?)(?:\|([^\[\]\n]*))?\]\]/g, function (_m, target, alias) {
      return put(wikiLinkHtml(target.trim(), alias));
    });
    // Duong dan trong () co the CO KHOANG TRANG + DAU NGOAC (vd "06 - Sources/Ten (Tu Duy Nguoc).md").
    // Bat ca cap ngoac can bang 1 tang, roi cat title markdown tuy chon o duoi ( "tieu de" / 'tieu de').
    raw = raw.replace(/!\[([^\]]*)\]\(([^()]*(?:\([^()]*\)[^()]*)*)\)/g, function (_m, alt, src) {
      src = src.replace(/\s+(["']).*\1\s*$/, "").trim();
      if (fileUriPath(src) != null) {
        var iref = appFileRef(src);
        if (iref) return put(imgHtml(fileUrl(iref.path, iref.brain), alt, iref.path));
      }
      if (isVaultRel(src)) {
        src = decodeVaultPath(src);   // %20 -> khoang trang; xem decodeVaultPath
        var uv = ungVienAnh(src);
        if (uv.length) return put(imgHtml(uv[0], alt, src, uv.slice(1)));
      }
      return put(imgHtml(resolveSrc(src), alt, src));
    });
    // Chu cua link co the boc dam/nghieng: AI hay viet [**Tai file**](...). Link da cat vao
    // placeholder nen buoc dam/nghieng sau nay khong cham toi, va nguoi doc thay nguyen "**" (video
    // iPad 05/11/2026). Chi dam va nghieng, sau khi da escape.
    function mineCard(k, id, day, brain, t) {
      var task = "m:" + id, name = chuLink(t);
      var box = k === "a" ? '<span class="jv-mt-ic">' + ic("calendar") + "</span>"
        : '<button type="button" class="jv-mt-ck" role="checkbox" aria-checked="false" title="' + esc(tw("crender.mine_check")) + '" aria-label="'
          + esc(tw("crender.mine_check")) + '"><i class="jv-mt-ring"></i>' + (k === "h" ? MT_FLAME : ic("check")) + "</button>";
      return '<span class="jv-mt k-' + k + '" data-id="' + esc(id) + '" data-date="' + day + '" data-brain="' + esc(brain) + '">' + box
        + '<a class="jv-task jv-mt-ti" href="#task=' + esc(task) + '" data-task="' + esc(task) + '">' + name + "</a>"
        + '<a class="jv-task jv-mt-open" href="#task=' + esc(task) + '" data-task="' + esc(task) + '" title="' + esc(tw("crender.mine_open"))
        + '" aria-label="' + esc(tw("crender.mine_open")) + '">' + ic("external-link") + "</a></span>";
    }
    function chuLink(t) {
      return esc(t).replace(/\*\*([^*]+?)\*\*/g, "<strong>$1</strong>").replace(/__([^_]+?)__/g, "<strong>$1</strong>")
        .replace(/(^|[^*])\*([^*\s][^*]*?)\*(?!\*)/g, "$1<em>$2</em>");
    }
    // 4) link [](): outside URL -> new tab; vault file/folder -> opens in the app
    raw = raw.replace(/\[([^\]]+)\]\(([^()]*(?:\([^()]*\)[^()]*)*)\)/g, function (_m, t, href) {
      href = href.replace(/\s+(["']).*\1\s*$/, "").trim();
      if (/^<.*>$/.test(href)) href = href.slice(1, -1).trim();   // [x](</path with spaces/a.html>)
      // Chat only: the note editor must save the link back as written.
      var ap = !_choTrinhSua && appCodePath(href);
      if (ap) return put((t === ap ? "" : chuLink(t) + " ") + appCodeHtml(ap, esc(ap)));
      var lt = localTarget(href);
      if (lt && lt.local && canOpenLocal()) return put('<a ' + localLinkAttrs(lt.local) + ">" + chuLink(t) + "</a>");
      if (lt && lt.local && !_choTrinhSua) return put(chuLink(t) + " <code>" + esc(lt.local) + "</code>");
      if (lt && lt.vault) return put('<a ' + vaultLink(lt.vault) + ">" + chuLink(t) + "</a>");
      var appRef = appFileRef(href);
      if (appRef) return put('<a ' + vaultLink(appRef.path, "", appRef.brain) + ">" + chuLink(t) + "</a>");
      // file:// to another brain or unresolved: still a vault link, so a click shows "not found" with near names.
      var fu = fileUriPath(href);
      if (fu != null) return put('<a ' + vaultLink(fu.replace(/^\/+/, "")) + ">" + chuLink(t) + "</a>");
      // "#cs=<agent|workflow>:<slug>[:<session>]": the server links the partner chat that did the work. Not a new tab.
      if (/^#cs=/.test(href)) {
        var spec = href.slice(4);
        // A stray % throws inside .replace() and would break the whole message: keep the raw (ASCII) string.
        try { spec = decodeURIComponent(spec); } catch (err) {}
        return put('<a class="jv-cs" href="' + esc(href) + '" title="' + esc(href) + '" data-cs="' + esc(spec) + '">' + chuLink(t) + "</a>");
      }
      // Link to one Inbox conversation: "#ht=<id>". A report about a customer carries it so the owner opens that chat in one tap.
      var ht = /^#ht=([1-9][0-9]{0,11})$/.exec(href);
      if (ht) return put('<a class="jv-ht" href="#ht=' + ht[1] + '" data-ht="' + ht[1] + '">' + chuLink(t) + "</a>");
      // Link to one item of the Tasks page: "#task=<k|m|r>:<id>" (console.js openTaskLink). A reminder of "Mine" carries it.
      var tk = /^#task=([kmr]:[\w.-]{1,80})$/.exec(href);
      if (tk) return put('<a class="jv-task" href="#task=' + esc(tk[1]) + '" data-task="' + esc(tk[1]) + '">' + chuLink(t) + "</a>");
      // "#mt=<h|t|a>:<id>@<YYYY-MM-DD>@<brain, URL-encoded>": the card of one of the owner's own tasks under its reminder
      // (server/my_tasks.py chat_card), drawn like its row on the Tasks page: tick box (a habit's ring turns into a
      // flame), name, open button. The tick is the same call as the Tasks page's; the owner's click is what does it.
      var mt = /^#mt=([hta]):([\w.-]{1,80})@(\d{4}-\d{2}-\d{2})@([\w%.~-]{1,400})$/.exec(href);
      if (mt) return put(mineCard(mt[1], mt[2], mt[3], mt[4], t));
      if (/^(https?:|mailto:)/i.test(href)) return put('<a href="' + esc(href) + '" title="' + esc(href) + '" target="_blank" rel="noopener">' + chuLink(t) + "</a>");
      // Only vault paths are decoded (they name a file on disk); real URLs keep their encoding. See decodeVaultPath.
      if (isVaultRel(href)) {
        var vp = decodeVaultPath(href);
        var lk = '<a ' + vaultLink(vp) + ">" + chuLink(t) + "</a>";
        // An audio file in the brain (a voice note, server/voice_note.py) gets a player by its link; a video one too (#2241).
        return put(playerHtml(vp, fileUrl(vp.replace(/^\.?\//, ""))) + lk);
      }
      var resolved = resolveSrc(href);
      return put('<a href="' + esc(resolved) + '" title="' + esc(resolved) + '" target="_blank" rel="noopener">' + chuLink(t) + "</a>");
    });
    // 4b) URL tran (AI go thang, khong boc markdown) -> tu thanh link mo tab moi. Chay SAU khi link/anh/
    //     code da cat vao placeholder (sentinel) nen khong dung vao chung; loai dau cau/ngoac o duoi URL.
    raw = raw.replace(new RegExp("(^|[^\\]\"'=/])(\\bhttps?:\\/\\/[^\\s<>()\\[\\]" + OPEN + CLOSE + "]+)", "g"), function (_m, pre, url) {
      var trail = "", tm = /[.,;:!?)\]}'"]+$/.exec(url);
      if (tm) { trail = tm[0]; url = url.slice(0, url.length - trail.length); }
      return pre + put('<a href="' + esc(url) + '" title="' + esc(url) + '" target="_blank" rel="noopener">' + esc(url) + "</a>") + trail;
    });
    // 5) bang markdown
    raw = raw.replace(/(^\|.+\|[ \t]*\n\|[ \t:|-]+\|[ \t]*\n(?:\|.*\|[ \t]*\n?)*)/gm, function (tbl) {
      return "\n" + put(tableHtml(tbl)) + "\n";
    });

    // 6) parse block phan con lai
    var html = blockParse(raw);

    // 7) tra lai placeholder (lap vai lan vi co the long: link trong bang, ...)
    var reIns = new RegExp(OPEN + tag + "(\\d+)" + CLOSE, "g");
    var reHas = new RegExp(OPEN + tag + "\\d+" + CLOSE);
    for (var pass = 0; pass < 6 && reHas.test(html); pass++) {
      html = html.replace(reIns, function (_m, idx) { return ph[+idx] != null ? ph[+idx] : ""; });
    }
    return html;
  }

  // ================================================================ ARTIFACT PANEL (chi trong trinh duyet)
  // Tu 0.62.1 day la HOP THOAI GIUA MAN HINH chu khong con la ngan keo ep sat le phai.
  // Chu repo bao 21/09: mo mot khoi ma trong file .md thi khung nam dinh mep phai, chu chay
  // thang sang phai vo han va phai keo ngang tung dong de doc. Ba thu doi cung luc:
  //   - .jv-artpanel thanh LOP PHU (overlay) toan man, hop that la .jv-ap-box o giua.
  //   - Ma XUONG DONG theo be ngang hop (luon xuong dong; nut bat/tat da bo 0.64.79).
  //   - Bam ra ngoai hop la dong, dung thoi quen cua moi hop thoai khac trong app.
  var panel = null, elTitle = null, elBody = null, elSub = null, curArt = null, curTab = "preview";
  function buildPanel() {
    if (panel) return panel;
    panel = document.createElement("div");
    panel.className = "jv-artpanel";
    panel.innerHTML =
      '<div class="jv-ap-box" role="dialog" aria-modal="true">' +
        '<div class="jv-ap-head">' +
          '<span class="jv-ap-meta">' +
            '<span class="jv-ap-title">Artifact</span>' +
            '<span class="jv-ap-sub"></span>' +
          "</span>" +
          '<span class="jv-ap-tabs">' +
            '<button class="jv-ap-tab active" data-tab="preview">' + esc(tw("crender.ap_preview")) + "</button>" +
            '<button class="jv-ap-tab" data-tab="code">' + esc(tw("crender.ap_source")) + "</button>" +
          "</span>" +
          '<span class="jv-ap-actions">' +
            '<button class="jv-ap-btn" data-act="copy" title="' + esc(tw("crender.ap_copy")) + '">' + ic("copy") + "</button>" +
            '<button class="jv-ap-btn" data-act="download" title="' + esc(tw("common.download")) + '">' + ic("download") + "</button>" +
            '<button class="jv-ap-btn jv-ap-close" data-act="close" title="' + esc(tw("crender.close_esc")) + '">' + ic("x") + '</button>' +
          "</span>" +
        "</div>" +
        '<div class="jv-ap-body"></div>' +
        // Dong nhac chi hien khi dang nhin MA (xem .jv-ap-oncode): noi ro cho sua o dau va sua
        // xong dung vao dau, de nguoi dung khong tuong sua la luu duoc vao tin nhan.
        '<div class="jv-ap-foot">' + esc(tw("crender.ap_edit_hint")) + "</div>" +
      "</div>";
    document.body.appendChild(panel);
    elTitle = panel.querySelector(".jv-ap-title");
    elSub = panel.querySelector(".jv-ap-sub");
    elBody = panel.querySelector(".jv-ap-body");
    panel.addEventListener("click", onPanelClick);
    return panel;
  }
  function syncTabs() {
    if (!panel) return;
    panel.querySelectorAll(".jv-ap-tab").forEach(function (b) {
      b.classList.toggle("active", b.dataset.tab === curTab);
    });
    // Lop nay chi dung de hien dong nhac "bam vao ma de sua" va cho hop om lay noi dung: chi
    // co nghia khi dang nhin MA (the loai "code" khong co tab nao khac).
    panel.classList.toggle("jv-ap-oncode",
                           curTab === "code" || (curArt && curArt.type === "code"));
  }
  function openArtifact(id) {
    var art = registry[id];
    if (!art) return;
    buildPanel();
    // Ban SAO: nguoi dung sua ma ngay trong khung, ma registry giu ban goc de tin nhan va lan
    // mo sau khong bi lech. Dong khung la bo phan sua (Sao chep/Tai xuong da lay roi).
    curArt = { type: art.type, lang: art.lang, code: art.code };
    elTitle.textContent = artTitle(art.type, art.lang);
    // Dong phu nhac lai dung so dong ghi tren the vua bam, de nguoi mo biet minh mo trung
    // cai minh dinh mo - mot note co the co nam sau khoi ma giong het nhau ve tieu de.
    if (elSub) elSub.textContent = tw("crender.art_lines_n", { count: art.code.split("\n").length });
    var hasPreview = art.type !== "code";
    panel.classList.toggle("no-preview", !hasPreview);
    curTab = hasPreview ? "preview" : "code";
    syncTabs();
    renderTab();
    panel.classList.add("open");
    document.body.classList.add("jv-artpanel-open");
    var x = panel.querySelector(".jv-ap-close");
    if (x) x.focus();   // tieu diem vao trong hop: Esc va Tab khong con lac ra trang dang bi che
  }
  function closePanel() {
    if (!panel) return;
    panel.classList.remove("open");
    document.body.classList.remove("jv-artpanel-open");
    dropZoom();
    if (elBody) elBody.innerHTML = "";   // don iframe/srcdoc
    curArt = null;
  }
  function frame(sandbox, srcdoc) {
    var f = document.createElement("iframe");
    f.className = "jv-ap-frame";
    f.setAttribute("sandbox", sandbox);
    f.setAttribute("referrerpolicy", "no-referrer");
    f.srcdoc = srcdoc;
    return f;
  }
  function renderTab() {
    var art = curArt; if (!art || !elBody) return;
    dropZoom();
    if (curTab === "code" || art.type === "code") {
      // SUA DUOC (chu repo bao 29/09: "mo file khong co cho edit"). Van to mau nhu cu; sua
      // xong thi doc lai bang textContent, nen cac <span> to mau bi xe le khong anh huong gi.
      // plaintext-only de dan tu noi khac vao khong keo theo dinh dang; trinh duyet cu khong
      // biet gia tri nay thi rot ve "true" (van doc bang textContent nen van dung).
      elBody.innerHTML = '<pre class="jv-ap-code code-block" spellcheck="false">' +
        highlight(art.code, art.lang) + "</pre>";
      var pre = elBody.firstChild;
      pre.setAttribute("contenteditable", "plaintext-only");
      if (pre.contentEditable !== "plaintext-only") pre.setAttribute("contenteditable", "true");
      pre.addEventListener("input", function () {
        if (curArt === art) {
          art.code = pre.textContent;
          if (elSub) elSub.textContent = tw("crender.art_lines_n", { count: art.code.split("\n").length });
        }
      });
      return;
    }
    if (art.type === "html") {
      elBody.innerHTML = "";
      elBody.appendChild(frame("allow-scripts allow-forms allow-popups allow-modals", art.code));
      return;
    }
    if (art.type === "svg") {
      // 0.405.0: an <img> of the svg instead of a sandboxed iframe, so it zooms and pans (owner, 2026-10-29: "cannot
      // zoom"). An <img> never runs scripts inside the svg, the same guarantee the empty sandbox gave.
      elBody.innerHTML = '<div class="jv-ap-svg"></div>';
      var box = elBody.firstChild;
      var img = document.createElement("img");
      img.alt = "";
      img.draggable = false;
      var nat = svgCodeSize(art.code);
      try { img.src = URL.createObjectURL(new Blob([art.code], { type: "image/svg+xml" })); } catch (e) { return; }
      box.appendChild(img);
      img.onload = function () {
        try { URL.revokeObjectURL(img.src); } catch (e) {}
        if (curArt !== art) return;
        if (!nat) nat = { w: img.naturalWidth || 800, h: img.naturalHeight || 600 };
        zoomOn(box, img, nat);
      };
      return;
    }
    if (art.type === "mermaid") {
      elBody.innerHTML = '<div class="jv-ap-mermaid">' + esc(tw("crender.mm_drawing")) + "</div>";
      renderMermaid(art.code, elBody.querySelector(".jv-ap-mermaid"), function (host) {
        var svg = host.querySelector("svg");
        if (svg && curArt === art && window.JavisPanZoom) zoomOn(host, svg, window.JavisPanZoom.svgSize(svg));
      });
      return;
    }
  }
  // Zoom and pan on what the viewer shows (pan-zoom.js). One at a time: a new tab or a closed panel drops the old one.
  var curPz = null;
  function zoomOn(box, content, nat) {
    dropZoom();
    if (window.JavisPanZoom) curPz = window.JavisPanZoom.attach(box, content, nat);
  }
  function dropZoom() { if (curPz) { try { curPz.destroy(); } catch (e) {} curPz = null; } }
  // Natural size from the svg text (viewBox, else width/height), or null to read it off the loaded <img>.
  function svgCodeSize(code) {
    try {
      var svg = new DOMParser().parseFromString(code, "image/svg+xml").documentElement;
      var vb = (svg.getAttribute("viewBox") || "").trim().split(/[\s,]+/).map(Number);
      if (vb.length === 4 && vb[2] > 0 && vb[3] > 0) return { w: vb[2], h: vb[3] };
      var w = parseFloat(svg.getAttribute("width")), h = parseFloat(svg.getAttribute("height"));
      if (w > 0 && h > 0) return { w: w, h: h };
    } catch (e) {}
    return null;
  }
  function onPanelClick(e) {
    // Bam vao chinh LOP PHU (ngoai hop) la dong. An toan tuyet doi o day: khung nay chi de
    // XEM, khong co nhanh nao "dong tuc la dong y" nhu mot hop thoai xac nhan.
    if (e.target === panel) { closePanel(); return; }
    var t = e.target.closest ? e.target.closest("[data-tab],[data-act]") : null;
    if (!t) return;
    if (t.dataset.tab) { curTab = t.dataset.tab; syncTabs(); renderTab(); return; }
    var act = t.dataset.act;
    if (act === "close") closePanel();
    else if (act === "copy" && curArt) copyText(curArt.code, t);
    else if (act === "download" && curArt) downloadArt(curArt);
  }
  function copyText(text, btn) {
    copyPlain(text).then(function () {
      // Nho lai innerHTML chu KHONG phai textContent: tu 0.62.1 nut Copy la mot icon SVG, ma
      // textContent cua no la chuoi rong - tra lai bang textContent thi sau mot giay nut
      // trong khong, khong con gi de bam.
      if (btn) { var o = btn.innerHTML; btn.innerHTML = ic("check", { cls: "ic-ok" }); setTimeout(function () { btn.innerHTML = o; }, 1000); }
    });
  }
  // Copy plain text through the shared helper (chat-acts.js, clipboard API with a textarea fallback on plain HTTP).
  // chat-acts.js loads after this file but before any click can happen; the inline copy is for pages without it.
  function copyPlain(text) {
    if (typeof window !== "undefined" && window.JavisActs && window.JavisActs.copy) return window.JavisActs.copy(text);
    var ta = document.createElement("textarea");
    ta.value = text; ta.style.cssText = "position:fixed;opacity:0";
    document.body.appendChild(ta); ta.select();
    try { document.execCommand("copy"); } catch (e) {}
    ta.remove();
    return Promise.resolve(true);
  }
  function flashCodeCopied(btn, label) {
    var old = btn.textContent;
    btn.innerHTML = ic("check", { cls: "ic-ok" }) + " " + tw("app.copied");
    setTimeout(function () { btn.textContent = label || old; }, 1200);
  }
  function extFor(art) {
    if (art.type === "html") return "html";
    if (art.type === "svg") return "svg";
    if (art.type === "mermaid") return "mmd";
    var map = { javascript: "js", js: "js", typescript: "ts", ts: "ts", python: "py", py: "py",
      json: "json", css: "css", bash: "sh", sh: "sh", java: "java", go: "go", rust: "rs",
      c: "c", cpp: "cpp", html: "html", sql: "sql", yaml: "yml", yml: "yml", md: "md" };
    return map[(art.lang || "").toLowerCase()] || "txt";
  }
  function downloadArt(art) {
    var blob = new Blob([art.code], { type: "text/plain;charset=utf-8" });
    var url = URL.createObjectURL(blob);
    var a = document.createElement("a");
    a.href = url; a.download = "artifact-" + hashId(art.code).slice(1, 7) + "." + extFor(art);
    document.body.appendChild(a); a.click();
    setTimeout(function () { URL.revokeObjectURL(url); a.remove(); }, 400);
  }

  // ---- mermaid: lazy-load, offline thi suy giam thanh ma nguon ----
  var mmState = 0, mmQueue = [], mmSeq = 0;   // 0 chua nap, 1 dang nap, 2 san sang, 3 hong
  function loadMermaid(cb) {
    if (mmState === 2) return cb(true);
    if (mmState === 3) return cb(false);
    mmQueue.push(cb);
    if (mmState === 1) return;
    mmState = 1;
    var s = document.createElement("script");
    s.src = "https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.min.js";
    s.onload = function () {
      try { window.mermaid.initialize({ startOnLoad: false, theme: "dark", securityLevel: "strict" }); } catch (e) {}
      mmState = 2; var q = mmQueue; mmQueue = []; q.forEach(function (c) { c(true); });
    };
    s.onerror = function () { mmState = 3; var q = mmQueue; mmQueue = []; q.forEach(function (c) { c(false); }); };
    document.head.appendChild(s);
  }
  function renderMermaid(code, host, done) {
    if (!host) return;
    loadMermaid(function (ok) {
      if (!ok || !window.mermaid) {
        host.innerHTML = '<div class="jv-ap-note">' + esc(tw("crender.mm_offline")) + "</div>" +
          '<pre class="code-block">' + esc(code) + "</pre>";
        return;
      }
      var id = "jvmm" + (++mmSeq);
      try {
        window.mermaid.render(id, code).then(function (res) { host.innerHTML = res.svg; if (done) done(host); })
          .catch(function () { host.innerHTML = '<div class="jv-ap-note">' + esc(tw("crender.mm_bad")) + '</div><pre class="code-block">' + esc(code) + "</pre>"; });
      } catch (e) {
        host.innerHTML = '<div class="jv-ap-note">' + esc(tw("crender.mm_bad")) + '</div><pre class="code-block">' + esc(code) + "</pre>";
      }
    });
  }

  // ---------------------------------------------------------------- wikilink resolver (tim file dich trong vault)
  // [[target]] thuong KHONG co duoi .md va co the chi la TEN note (kieu Obsidian) -> phai tim file that:
  // 1) trung ca duong dan (path ket thuc bang "/<target>.md"), 2) trung TEN note o bat ky thu muc nao.
  // Dung /files/search (server quet goc brain); uu tien .md, nhieu ket qua thi lay path ngan nhat.
  var wkHome = null;      // { b: brain, v: home } - tien to 'nha' cua brain theo tran duyet
  var wkCache = {};       // "brain|target" -> hit (chi cache khi TIM THAY)
  function wkNoAccent(s) {
    s = String(s == null ? "" : s);
    try { s = s.normalize("NFD").replace(/[̀-ͯ]/g, ""); } catch (e) {}
    return s.replace(/[\u0111\u0110]/g, "d").toLowerCase();
  }
  function wkGetHome(b) {
    if (wkHome && wkHome.b === b) return Promise.resolve(wkHome.v);
    return fetch("/files/list?brain=" + encodeURIComponent(b))
      .then(function (r) { return r.ok ? r.json() : {}; })
      .then(function (d) { var h = (d && d.home) || ""; wkHome = { b: b, v: h }; return h; })
      .catch(function () { return ""; });
  }
  // Chi coi la "co duoi file" voi duoi THAT (ten note co dau cham kieu "Job ads N.bk" van la note .md)
  var WK_EXT = /\.(md|markdown|txt|json|ya?ml|csv|pdf|png|jpe?g|gif|webp|bmp|svg|html?|css|js|ts|py|xlsx?|docx?|pptx?|mp[34]|wav|zip)$/i;
  function wkResolve(target) {
    var b = brainPath();
    var t = String(target || "").split("#")[0].trim().replace(/\\/g, "/").replace(/^\.?\//, "").replace(/\/+$/, "");
    if (!t) return Promise.resolve(null);
    var key = b + "|" + wkNoAccent(t);
    if (wkCache[key]) return Promise.resolve(wkCache[key]);
    var hasExt = WK_EXT.test(t);
    var want = wkNoAccent(t + (hasExt ? "" : ".md"));
    var base = t.split("/").pop();
    var q = hasExt ? base.replace(WK_EXT, "") : base;
    return Promise.all([
      wkGetHome(b),
      // mode=name (issue 1534): the default mode=all also counts files that only mention q in their text, and with a
      // short name like [[log]] those fill the 200 results before the walk reaches wiki/log.md, so the link missed.
      fetch("/files/search?brain=" + encodeURIComponent(b) + "&q=" + encodeURIComponent(q) + "&limit=200&mode=name")
        .then(function (r) { return r.ok ? r.json() : {}; }).catch(function () { return {}; }),
    ]).then(function (rs) {
      var home = rs[0] || "";
      var items = (rs[1] && rs[1].items) || [];
      var wantBase = wkNoAccent(q);
      var best = null, bestScore = -1;
      items.forEach(function (it) {
        if (!it || !it.path) return;
        var ceil = String(it.path).replace(/\\/g, "/");
        var rel = (home && ceil.indexOf(home + "/") === 0) ? ceil.slice(home.length + 1) : ceil;
        var n = wkNoAccent(rel);
        var stem = wkNoAccent(String(it.name || "").replace(/\.[a-z0-9]+$/i, ""));
        var score = -1;
        if (n === want || n.slice(-(want.length + 1)) === "/" + want) score = 3;   // trung ca duong dan
        else if (stem === wantBase) score = 2;                                     // trung ten note (khac thu muc)
        if (score < 0) return;
        if ((it.ext || "").toLowerCase() === ".md") score += 0.5;                  // uu tien note .md
        if (score > bestScore || (score === bestScore && best && rel.length < best.rel.length)) {
          best = { ceil: ceil, rel: rel, name: it.name, ext: it.ext }; bestScore = score;
        }
      });
      if (best) wkCache[key] = best;   // miss KHONG cache: note co the duoc tao sau
      return best;
    });
  }
  function openWikilink(wl) {
    if (wl.classList.contains("jv-wl-busy")) return;
    var tgt = wl.getAttribute("data-vault-path") || "";
    if (!tgt) return;
    wl.classList.add("jv-wl-busy");
    // Nhanh .catch KHONG phai trang tri: lop 'jv-wl-busy' chan moi cu bam sau do, nen mot loi
    // duy nhat khong ai bat la link do CHET HAN cho toi khi ve lai ca bai - dung trieu chung
    // "thi thoang bam khong mo duoc file tiep theo". Go lop bận ra roi bao truot nhu khi khong
    // tim thay: bam lai duoc, va thay ro la vua that bai.
    wkResolve(tgt).then(function (hit) {
      wl.classList.remove("jv-wl-busy");
      if (!hit) {
        wl.classList.add("jv-wl-miss");
        wl.title = tw("crender.wl_miss");
        setTimeout(function () { wl.classList.remove("jv-wl-miss"); }, 1500);
        return;
      }
      moFileVault(hit.rel);
    }).catch(function () {
      wl.classList.remove("jv-wl-busy");
      wl.classList.add("jv-wl-miss");
      wl.title = tw("crender.wl_err");
      setTimeout(function () { wl.classList.remove("jv-wl-miss"); }, 1500);
    });
  }

  // Mo mot FILE cua vault tu link (trong chat hoac trong ban render cua trinh sua).
  //
  // Uu tien TRINH SUA DINH - window.JavisOpenNote, wrapper SAN CO cua console.js (cung cai
  // click node do thi dung): nhan MOT chuoi path tuong doi GOC BRAIN, tu ghep tien to tran +
  // suy ten/duoi, tu so cay toi dung nhanh. O trang Tro chuyen no CHIEM CHO khung chat
  // (#chatPageEdit tu 0.15.2), o man chinh no noi len tren visual nao - cho do rong nen de la
  // hop ly. KHONG duoc goi khac chu ky nay.
  //
  // Popup .jvfe-modal chi con la duong lui, dung hai truong hop: man HEP (duoi 860px thi
  // khong con cho cho khung dinh, ma popup von co @media rieng cho man hep), va luc console.js
  // chua kip nap. Loai file khong sua duoc (pdf, docx, zip...) khong can nhanh rieng: openNote
  // da co san _neRenderDownload hien the file kem nut Mo tab moi / Tai ve.
  // Node dang nam trong BAN RENDER cua mot trinh sua (editor cay, khung sua file bung giua
  // man hinh, hay o ghi chu)? Dung de phan biet "chat chi doc" voi "dang mo file ra sua".
  function trongTrinhSua(node) {
    return !!(node && node.closest &&
              node.closest('[contenteditable="true"], .jvfe-modal, .note-editor'));
  }

  function moFileVault(rel) {
    // Duong CHINH: console.js quyet dinh (file sua duoc -> trinh sua, con lai -> trang Tep tin).
    // Gom ve mot cho vi deep-link `#open=` cung goi dung ham do; hai ban sao luat se lech nhau,
    // ma trieu chung cua lech la "cung mot file luc thi sua duoc luc thi ve thu muc".
    if (typeof window.JavisOpenVaultPath === "function") { window.JavisOpenVaultPath(rel); return; }
    // Duoi day la duong lui cho ban console.js cu chua co ham do.
    var hep = false;
    try { hep = window.matchMedia("(max-width: 860px)").matches; } catch (e) {}
    if (!hep && typeof window.JavisOpenNote === "function") { window.JavisOpenNote(rel); return; }
    if (typeof window.JavisEditFile === "function") { window.JavisEditFile(rel); return; }
    if (typeof window.JavisOpenFiles === "function") window.JavisOpenFiles(rel);
  }

  // ---------------------------------------------------------------- tai file tren iPhone
  // iPadOS 13+ khai minh la Mac, chi lo ra qua maxTouchPoints (cung luat voi install-nudge.js).
  function laIOS() {
    try {
      var ua = navigator.userAgent || "";
      return /iP(hone|ad|od)/.test(ua) || (navigator.platform === "MacIntel" && (navigator.maxTouchPoints || 0) > 1);
    } catch (e) { return false; }
  }
  var DUOI_ANH_RE = /\.(?:png|jpe?g|gif|webp|bmp|svg|heic)$/i;
  var DUOI_PDF_RE = /\.pdf$/i;
  var DUOI_XEM_RE = /\.(?:png|jpe?g|gif|webp|bmp|svg|heic|pdf|mp4|mov|m4v|webm|mp3|m4a|wav|aac|txt)$/i;
  // Short notice at the bottom of the screen: the app's one toast (window.JavisToast, console.js), since 2026-12-14.
  function localToast(text, isError) {
    if (typeof window !== "undefined" && window.JavisToast) window.JavisToast(text, isError);
  }
  // Ask the server to open a file outside the brain with the owner's own app (see localTarget).
  function openLocalFile(p) {
    var fd = new FormData();
    fd.append("path", p);
    fd.append("brain", brainPath() || "brain");
    fetch("/files/open-local", { method: "POST", body: fd }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (j) { return { ok: r.ok, j: j }; });
    }).then(function (res) {
      if (!res.ok) { localToast((res.j && res.j.error) || tw("crender.open_local_fail"), true); return; }
      localToast(tw(res.j.action === "reveal" ? "crender.revealed_local" : "crender.opened_local", { name: localName(p) }));
    }).catch(function () { localToast(tw("crender.open_local_fail"), true); });
  }
  // Link nao la TAI FILE: co thuoc tinh download, hoac tro toi duong phuc vu file cua may chu
  // (cung origin). Link #open= (mo trinh sua trong app) va link ngoai http khong dinh o day.
  function laLinkTaiFile(a) {
    if (a.hasAttribute("download")) return true;
    var href = a.getAttribute("href") || "";
    if (/^(blob|data):/i.test(href)) return false;       // khong co download thi khong phai tai
    try {
      var u = new URL(href, window.location.href);
      if (u.origin !== window.location.origin) return false;
      return /^\/(?:files\/(?:raw|zip|download)|upload\/raw)(?:\/|$)/i.test(u.pathname);
    } catch (e) { return false; }
  }
  // blob:/data: (tai khoi code, file chan doan giong noi): cua so moi tren iOS khong doc duoc
  // blob cua trang nay, nen dua qua bang chia se cua he dieu hanh ("Luu vao Tep").
  function chiaSeBlob(href, ten) {
    try {
      fetch(href).then(function (r) { return r.blob(); }).then(function (b) {
        var f = new File([b], ten || "file", { type: b.type || "application/octet-stream" });
        if (navigator.canShare && navigator.canShare({ files: [f] })) return navigator.share({ files: [f] });
        throw new Error("no-share");
      }).catch(function (err) {
        if (err && err.name === "AbortError") return;   // nguoi dung tu dong bang chia se
        try { alert(tw("crender.ios_dl_fail")); } catch (e2) {}
      });
    } catch (e) {}
  }

  // ---------------------------------------------------------------- lightbox xem anh
  // Bam anh trong chat -> mo lop xem phong to (kieu ChatGPT): anh vua man, co nut Tai ve,
  // Mo tab moi, Dong; bam nen den hoac Esc de dong; bam vao anh de doi qua lai giua "vua man"
  // va "co that" (1:1) roi keo xem chi tiet. Tren dien thoai co them pinch va keo mot ngon.
  var _lb = null, _lbUrl = "", _lbTen = "", _lbDayLichSu = false;
  // 0.358.0 (chu repo 27/10/2026: "xem anh trong doan chat thi khong co slide de vuot trai vuot phai xem luon cac anh
  // khac"): the lightbox is a gallery of every picture in the same chat. `_lbDs` = [{url, ten}], `_lbI` = the one shown,
  // `_lbChuyen(buoc)` = go one picture back (-1) or on (+1), set while a lightbox is open (arrow keys use it).
  var _lbDs = [], _lbI = 0, _lbChuyen = null;

  function lightboxPinchStep(state, from, to) {
    var scale = Math.max(1, Math.min(4, state.scale * to.distance / from.distance));
    var ratio = scale / state.scale;
    return { scale: scale,
      x: to.x - (from.x - state.x) * ratio,
      y: to.y - (from.y - state.y) * ratio };
  }

  // Picture links that open the lightbox: a picture in any chat, and a customer's photo in the inbox (ht-media.js).
  var LB_LINKS = "a.jv-img-link, a.ht-anh";
  // Next index of a gallery of `n` pictures from `i` by `buoc` (-1, +1). No wrap: the first and last stay put.
  function lightboxGalleryStep(n, i, buoc) {
    if (!(n > 1)) return 0;
    return Math.max(0, Math.min(n - 1, (Number(i) || 0) + (buoc < 0 ? -1 : buoc > 0 ? 1 : 0)));
  }
  // A finished one-finger move -> -1 (swiped right: previous), +1 (swiped left: next) or 0. Needs 50px and a mostly
  // sideways move, so a tap or a vertical move never changes the picture.
  function lightboxSwipe(dx, dy) {
    if (Math.abs(dx) < 50 || Math.abs(dx) < Math.abs(dy) * 1.5) return 0;
    return dx < 0 ? 1 : -1;
  }

  function lightboxClampPan(state, size) {
    var maxX = Math.max(0, (size.imageWidth * state.scale - size.viewportWidth) / 2);
    var maxY = Math.max(0, (size.imageHeight * state.scale - size.viewportHeight) / 2);
    return { scale: state.scale,
      x: Math.max(-maxX, Math.min(maxX, state.x)),
      y: Math.max(-maxY, Math.min(maxY, state.y)) };
  }

  // iPhone (0.369.0, chủ repo 28/10/2026: "ấn nút tải về trên điện thoại thì nó đang mở 1 trang mới chứ không tải được
  // ảnh"). iOS không cho trang web tải ảnh thẳng vào máy; đường lưu ảnh của iOS là bảng chia sẻ, có nút "Lưu hình ảnh".
  // Bảng đó chỉ mở được NGAY trong cú bấm (đợi mạng xong mới gọi là iOS từ chối), nên ảnh đang xem được tải sẵn thành
  // File từ lúc hiện lên; bấm Tải về là mở bảng chia sẻ liền. Chưa tải xong hay máy không chia sẻ được thì như cũ: mở ảnh
  // ở cửa sổ mới để bấm giữ, "Lưu vào Ảnh".
  var _lbTep = null;   // {url, file} của ảnh đang xem, chỉ trên iOS
  function _lbDuoi(mime) {
    var m = /^image\/(png|jpe?g|gif|webp|heic|bmp)/i.exec(mime || "");
    return m ? "." + m[1].toLowerCase().replace("jpeg", "jpg") : "";
  }
  function _lbTenTep(ten, mime) {
    ten = String(ten || "").split("?")[0] || "anh";
    return /\.[a-z0-9]{2,5}$/i.test(ten) ? ten : ten + (_lbDuoi(mime) || ".jpg");
  }
  function _lbChuanBiTep(url, ten) {
    _lbTep = null;
    if (!url || !laIOS() || typeof fetch !== "function" || typeof File !== "function" || !navigator.canShare) return;
    try {
      fetch(url, { credentials: "same-origin" }).then(function (r) {
        if (!r.ok) throw new Error("http " + r.status);
        return r.blob();
      }).then(function (b) {
        if (_lbUrl !== url || !b || !b.size) return;          // đã sang ảnh khác
        var f = new File([b], _lbTenTep(ten, b.type), { type: b.type || "image/jpeg" });
        if (navigator.canShare({ files: [f] })) _lbTep = { url: url, file: f };
      }).catch(function () {});
    } catch (e) {}
  }
  function _lbTaiVe() {
    if (!_lbUrl) return;
    if (laIOS() && _lbTep && _lbTep.url === _lbUrl && navigator.share) {
      var tep = _lbTep.file, xem = _lbUrl;
      navigator.share({ files: [tep] }).catch(function (err) {
        if (err && err.name === "AbortError") return;        // người dùng tự đóng bảng chia sẻ
        window.open(xem, "_blank");
      });
      return;
    }
    var a = document.createElement("a");
    // /files/raw?...&dl=1 la duong SERVER ep tai kem dung ten file (ke ca ten tieng Viet).
    // Anh ngoai vault khong co duong do -> dua thuoc tinh download, cung lam gi hon duoc.
    a.href = /\/(files|upload)\/raw\?/.test(_lbUrl) ? _lbUrl + "&dl=1" : _lbUrl;
    a.download = _lbTen || "";
    a.rel = "noopener";
    document.body.appendChild(a);
    a.click();
    a.remove();
  }
  // Go lop phu khoi DOM. KHONG dung vao lich su - dung cho luc THAY anh nay bang anh khac,
  // noi buoc lich su da chen phai duoc GIU lai cho lan dong that. Bo qua cho nay la mo anh thu
  // hai se history.back() roi pushState lai, va popstate cham chan sinh ra sau do dong nham
  // dung cai vua mo.
  function _goLopPhu() {
    if (!_lb) return;
    _lb.remove(); _lb = null; _lbUrl = ""; _lbTen = ""; _lbDs = []; _lbI = 0; _lbChuyen = null; _lbTep = null;
    document.body.classList.remove("jv-lb-open");
  }
  function dongLightbox() {
    if (!_lb) return;
    _goLopPhu();
    // Dong bang nut X / Esc / bam nen: nha luon buoc lich su da chen, khong thi nguoi dung phai
    // bam Back mot cai "khong lam gi" truoc khi thuc su roi trang. (Cung thanh ngu voi
    // file-editor.js - xem chu thich ben do.)
    if (_lbDayLichSu) {
      _lbDayLichSu = false;
      try { history.back(); } catch (e) {}
    }
  }
  // One picture link of a chat as {url, ten}.
  function lbMuc(a) {
    var img = a.querySelector ? a.querySelector("img") : null;
    var href = a.getAttribute("href") || (img && img.src) || "";
    if (a.classList && a.classList.contains("ht-anh")) {
      return { url: href, ten: window.JavisHtMedia && window.JavisHtMedia.tenAnh ? window.JavisHtMedia.tenAnh(href) : "" };
    }
    var vp = a.getAttribute("data-vault-path") || "";
    // `data-img-ten` la ten do NGUOI GUI dat, dung cho anh khong nam trong vault (vd file vua
    // dan vao khung chat, phuc vu qua /upload/raw?name=...). Suy ten tu href o day ra chu
    // "raw" - dung ten endpoint lam ten anh, vua sai vua kho hieu.
    var ten = a.getAttribute("data-img-ten") || "";
    if (!ten) ten = vp ? vp.split("/").pop() : href.split("/").pop().split("?")[0];
    return { url: href, ten: ten };
  }
  // The chat a picture belongs to: the nearest list that scrolls (main chat, Team chat, customer inbox, a bot test
  // chat...), so the gallery holds that chat's pictures and nothing from another panel.
  function lbVung(a) {
    for (var el = a.parentElement; el && el !== document.body; el = el.parentElement) {
      if (el.matches && el.matches("[data-lb-scope], .transcript, .tm-msgs, .tm-info-imgs")) return el;
      var oy = getComputedStyle(el).overflowY;
      if ((oy === "auto" || oy === "scroll") && el.scrollHeight > el.clientHeight) return el;
    }
    return document.body;
  }
  // Open the picture `a` with every picture of its chat, in the order they appear (same picture twice counts once).
  function moTuLink(a) {
    var links = Array.prototype.slice.call(lbVung(a).querySelectorAll(LB_LINKS));
    if (links.indexOf(a) < 0) links = [a];
    var ds = [], thay = {}, viTri = 0;
    links.forEach(function (l) {
      if (l.classList.contains("hong")) return;
      var m = lbMuc(l);
      if (!m.url) return;
      if (l === a) viTri = thay[m.url] !== undefined ? thay[m.url] : ds.length;
      if (thay[m.url] !== undefined) return;
      thay[m.url] = ds.length;
      ds.push(m);
    });
    var muc = ds[viTri] || lbMuc(a);
    moLightbox(muc.url, muc.ten, ds, viTri);
  }

  // `ds` (optional): every picture of the chat as [{url, ten}], `viTri` the index of this one. Without it the lightbox
  // shows the one picture, as before (a file opened from the vault tree). `opts.note`: a plain text line under the bar.
  function moLightbox(url, ten, ds, viTri, opts) {
    _goLopPhu();
    _lbUrl = url; _lbTen = ten || "";
    _lbDs = Array.isArray(ds) && ds.length ? ds : [{ url: url, ten: ten || "" }];
    _lbI = Math.max(0, Math.min(_lbDs.length - 1, Number(viTri) || 0));
    var nhieu = _lbDs.length > 1;
    _lb = document.createElement("div");
    _lb.className = "jv-lb" + (nhieu ? " co-ds" : "");
    _lb.innerHTML =
      '<div class="jv-lb-bar">' +
        '<span class="jv-lb-ten"></span>' +
        (nhieu ? '<span class="jv-lb-dem" aria-live="polite"></span>' : "") +
        '<span class="jv-lb-nut">' +
          '<button type="button" data-lb="tai" title="' + esc(tw("crender.lb_dl_title")) + '">' + ic("download") + " " + esc(tw("common.download")) + "</button>" +
          '<button type="button" data-lb="tab" title="' + esc(tw("crender.lb_tab")) + '">' + ic("external-link") + "</button>" +
          '<button type="button" data-lb="dong" title="' + esc(tw("crender.close_esc")) + '">' + ic("x") + "</button>" +
        "</span>" +
      "</div>" +
      (opts && opts.note ? '<div class="jv-lb-note" role="note"></div>' : "") +
      '<div class="jv-lb-khung"><img class="jv-lb-img" alt="" draggable="false"></div>' +
      (nhieu ? '<button type="button" class="jv-lb-di jv-lb-truoc" data-lb="truoc" aria-label="' + esc(tw("crender.lb_prev")) +
        '" title="' + esc(tw("crender.lb_prev")) + '">' + ic("chevron-left") + "</button>" +
        '<button type="button" class="jv-lb-di jv-lb-sau" data-lb="sau" aria-label="' + esc(tw("crender.lb_next")) +
        '" title="' + esc(tw("crender.lb_next")) + '">' + ic("chevron-right") + "</button>" : "");
    var img = _lb.querySelector(".jv-lb-img");
    var khung = _lb.querySelector(".jv-lb-khung");
    var note = _lb.querySelector(".jv-lb-note");
    if (note) note.textContent = String(opts.note);
    var zoom = { scale: 1, x: 0, y: 0 };
    var lanTruoc = null, keoTruoc = null, vuaKeoLuc = 0, vuot = null;

    // Show picture `i` of the gallery: name, counter, arrows, back to fit-the-screen.
    function hienAnh(i) {
      _lbI = i;
      var muc = _lbDs[i] || { url: url, ten: ten };
      _lbUrl = muc.url; _lbTen = muc.ten || "";
      // Ten file dat bang textContent, KHONG noi vao innerHTML: ten do nguoi dung dat, noi thang
      // la mo duong cho HTML la lot vao trang.
      _lb.querySelector(".jv-lb-ten").textContent = _lbTen;
      var dem = _lb.querySelector(".jv-lb-dem");
      if (dem) dem.textContent = tw("crender.lb_count").replace("{i}", String(i + 1)).replace("{n}", String(_lbDs.length));
      var truoc = _lb.querySelector(".jv-lb-truoc"), sau = _lb.querySelector(".jv-lb-sau");
      if (truoc) truoc.disabled = i <= 0;
      if (sau) sau.disabled = i >= _lbDs.length - 1;
      zoom = { scale: 1, x: 0, y: 0 };
      _lb.classList.remove("that", "pinch");
      img.style.transform = "";
      // An image from another site (a customer's Zalo photo on zdn.vn) is shown with no referrer, the same way the
      // inbox thumbnail is, or the CDN refuses it (0.231.0).
      img.referrerPolicy = "";
      try {
        if (/^https?:/i.test(_lbUrl) && new URL(_lbUrl).origin !== location.origin) img.referrerPolicy = "no-referrer";
      } catch (e) {}
      img.src = _lbUrl;
      img.alt = _lbTen;
      _lbChuanBiTep(_lbUrl, _lbTen);
      // The next and previous pictures load now, so a swipe shows them at once.
      [i - 1, i + 1].forEach(function (k) {
        if (k < 0 || k >= _lbDs.length) return;
        var pre = new Image();
        if (/^https?:/i.test(_lbDs[k].url)) pre.referrerPolicy = "no-referrer";
        pre.src = _lbDs[k].url;
      });
    }
    function chuyen(buoc) {
      var k = lightboxGalleryStep(_lbDs.length, _lbI, buoc);
      if (k !== _lbI) hienAnh(k);
    }
    _lbChuyen = chuyen;
    hienAnh(_lbI);

    function tam(touch) {
      var rect = khung.getBoundingClientRect();
      var style = getComputedStyle(khung);
      return {
        x: touch.clientX - rect.left - parseFloat(style.paddingLeft) -
          (khung.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight)) / 2,
        y: touch.clientY - rect.top - parseFloat(style.paddingTop) -
          (khung.clientHeight - parseFloat(style.paddingTop) - parseFloat(style.paddingBottom)) / 2,
      };
    }
    function haiNgon(touches) {
      var a = tam(touches[0]), b = tam(touches[1]);
      return { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2,
        distance: Math.hypot(a.x - b.x, a.y - b.y) };
    }
    function veZoom() {
      if (!_lb || !_lb.contains(img)) return;  // ảnh cũ tải xong sau khi đã mở ảnh khác
      var style = getComputedStyle(khung);
      zoom = lightboxClampPan(zoom, {
        imageWidth: img.offsetWidth, imageHeight: img.offsetHeight,
        viewportWidth: khung.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight),
        viewportHeight: khung.clientHeight - parseFloat(style.paddingTop) - parseFloat(style.paddingBottom),
      });
      if (zoom.scale <= 1.001) zoom = { scale: 1, x: 0, y: 0 };
      _lb.classList.toggle("pinch", zoom.scale > 1);
      img.style.transform = zoom.scale > 1
        ? "translate(" + zoom.x + "px, " + zoom.y + "px) scale(" + zoom.scale + ")" : "";
    }
    khung.addEventListener("touchstart", function (ev) {
      if (ev.touches.length >= 2) {
        // Chế độ cỡ thật làm thay đổi kích thước bố cục; pinch luôn bắt đầu từ ảnh vừa khung.
        if (_lb.classList.contains("that")) {
          _lb.classList.remove("that");
          zoom = { scale: 1, x: 0, y: 0 };
          veZoom();
        }
        lanTruoc = haiNgon(ev.touches);
        keoTruoc = null;
        ev.preventDefault();
      } else if (ev.touches.length === 1) {
        keoTruoc = tam(ev.touches[0]);
        lanTruoc = null;
        // A one-finger swipe on a picture at screen size goes to the previous or next picture (touchend decides).
        vuot = { x: ev.touches[0].clientX, y: ev.touches[0].clientY };
      }
    }, { passive: false });
    khung.addEventListener("touchmove", function (ev) {
      if (ev.touches.length >= 2) {
        var hienTai = haiNgon(ev.touches);
        if (lanTruoc && lanTruoc.distance > 0 && hienTai.distance > 0) {
          zoom = lightboxPinchStep(zoom, lanTruoc, hienTai);
          veZoom();
          vuaKeoLuc = Date.now();
        }
        lanTruoc = hienTai;
        keoTruoc = null;
        ev.preventDefault();
      } else if (ev.touches.length === 1 && zoom.scale > 1) {
        var diem = tam(ev.touches[0]);
        if (keoTruoc) {
          zoom.x += diem.x - keoTruoc.x;
          zoom.y += diem.y - keoTruoc.y;
          veZoom();
          vuaKeoLuc = Date.now();
        }
        keoTruoc = diem;
        lanTruoc = null;
        ev.preventDefault();
      } else if (ev.touches.length === 1 && _lb.classList.contains("that")) {
        // touch-action:none chặn cuộn native; giữ khả năng kéo ảnh cỡ thật như trước.
        var diemThat = tam(ev.touches[0]);
        if (keoTruoc) {
          khung.scrollLeft -= diemThat.x - keoTruoc.x;
          khung.scrollTop -= diemThat.y - keoTruoc.y;
          vuaKeoLuc = Date.now();
        }
        keoTruoc = diemThat;
        lanTruoc = null;
        ev.preventDefault();
      }
    }, { passive: false });
    function ketThucCham(ev) {
      if (vuot && ev.type === "touchend" && !ev.touches.length && ev.changedTouches && ev.changedTouches[0] &&
          zoom.scale <= 1 && !_lb.classList.contains("that")) {
        var buoc = lightboxSwipe(ev.changedTouches[0].clientX - vuot.x, ev.changedTouches[0].clientY - vuot.y);
        if (buoc) { vuaKeoLuc = Date.now(); chuyen(buoc); }
      }
      if (ev.touches.length !== 1) vuot = null;
      lanTruoc = ev.touches.length >= 2 ? haiNgon(ev.touches) : null;
      keoTruoc = ev.touches.length === 1 ? tam(ev.touches[0]) : null;
    }
    khung.addEventListener("touchend", ketThucCham);
    khung.addEventListener("touchcancel", ketThucCham);
    img.addEventListener("load", veZoom);
    img.addEventListener("click", function (ev) {
      ev.stopPropagation();
      if (Date.now() - vuaKeoLuc < 400) { ev.preventDefault(); return; }
      if (zoom.scale > 1) {
        zoom = { scale: 1, x: 0, y: 0 };
        veZoom();
        return;
      }
      // vua man <-> co that (1:1), keo xem chi tiet. Vao co that thi giu diem vua bam nam ngay duoi con tro,
      // de anh lon hon man hinh khong mo ra o goc trai tren ma dung cho nguoi xem muon soi.
      var doDuoc = typeof img.getBoundingClientRect === "function" && typeof ev.clientX === "number";
      var r0 = doDuoc ? img.getBoundingClientRect() : null;
      var rx = r0 && r0.width ? (ev.clientX - r0.left) / r0.width : 0.5;
      var ry = r0 && r0.height ? (ev.clientY - r0.top) / r0.height : 0.5;
      if (_lb.classList.toggle("that") && r0) {
        var r1 = img.getBoundingClientRect();
        khung.scrollLeft += r1.left + rx * r1.width - ev.clientX;
        khung.scrollTop += r1.top + ry * r1.height - ev.clientY;
      }
    });
    _lb.addEventListener("click", function (ev) {
      var b = ev.target.closest ? ev.target.closest("[data-lb]") : null;
      if (b) {
        ev.stopPropagation();
        var act = b.getAttribute("data-lb");
        if (act === "tai") return _lbTaiVe();
        if (act === "tab") return window.open(_lbUrl, "_blank", "noopener");
        if (act === "truoc") return chuyen(-1);
        if (act === "sau") return chuyen(1);
        return dongLightbox();
      }
      if (Date.now() - vuaKeoLuc < 400 && ev.target.closest(".jv-lb-khung")) return;
      if (!ev.target.closest(".jv-lb-bar, .jv-lb-note")) dongLightbox();   // bam nen den -> dong
    });
    document.body.appendChild(_lb);
    document.body.classList.add("jv-lb-open");
    // Nut Back cua dien thoai (va cu vuot canh man hinh) phai DONG anh, khong phai roi khoi
    // Javis. Chu repo bao 2026-09-13: dang xem anh thi vuot canh trai khong an gi, ma nut X thi
    // bi thanh trang thai che - khong con duong nao ra. Chen mot buoc lich su o day de cu Back
    // co cho ma lui ve.
    if (!_lbDayLichSu) {
      try { history.pushState({ jvlb: 1 }, ""); _lbDayLichSu = true; } catch (e) {}
    }
  }
  // ---------------------------------------------------------------- wiring (chi khi co DOM)
  if (typeof document !== "undefined") {
    // Gan o TRONG khoi nay: file con duoc require duoi node de test ham thuan, ma duoi node
    // khong co `window` - gan o ngoai la module nem ngay luc nap.
    window.JavisLightbox = { open: moLightbox, close: dongLightbox, openFrom: moTuLink };
    document.addEventListener("keydown", function (e) {
      if (_lb && e.key === "Escape") { e.preventDefault(); dongLightbox(); }
      else if (_lb && _lbChuyen && (e.key === "ArrowLeft" || e.key === "ArrowRight")) {
        e.preventDefault();
        _lbChuyen(e.key === "ArrowLeft" ? -1 : 1);
      }
    });
    window.addEventListener("popstate", function () {
      if (!_lb) return;
      _lbDayLichSu = false;     // buoc vua bi go chinh la buoc minh chen -> dung back() them lan nua
      dongLightbox();
    });
    // Bam anh trong chat -> lightbox. Dang ky o pha CAPTURE va dat TRUOC cac handler khac de
    // an chac khong bi handler link vault (jv-floc/jv-fdownload) cuop mat.
    document.addEventListener("click", function (e) {
      var a = e.target.closest ? e.target.closest("a.jv-img-link") : null;
      if (!a) return;
      // Chua/Ctrl/giua chuot -> de trinh duyet mo tab moi nhu moi link binh thuong.
      if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey || e.button > 0) return;
      // Dang soan trong editor thi de nguoi dung bam vao anh ma sua, dung bung lightbox.
      if (e.target.closest('[contenteditable="true"], .jvfe-modal, .note-editor')) return;
      e.preventDefault();
      e.stopPropagation();
      moTuLink(a);
    }, true);
    // TAI FILE TREN IPHONE (0.64.46). App cai ra man hinh chinh (standalone) KHONG co nut Back.
    // Mot link tai file (<a download>, hay link toi /files/raw, /files/zip, /upload/raw) ma di
    // trong CUNG cua so thi iOS khong tai gi ca: no THAY ca app bang trang xem file ("Open in
    // Preview / More..."), va khong con duong nao quay lai Javis ngoai tat app (chu repo gui anh
    // 24/09). Moi cho tai file deu roi vao day: link trong chat, nut Tai ve cua lightbox, trang
    // Tep tin (_dlGo, tai ca thu muc zip), trinh sua file, tai khoi code.
    //   - anh trong chat  -> mo lightbox ngay trong app (co nut Dong, nut Back cung dong duoc)
    //   - file con lai    -> mo o CUA SO MOI: tren iOS do la lop Safari noi len co nut "Xong",
    //                        xem truoc/luu/chia se o day roi bam Xong la ve dung cho cu
    //   - blob:/data:     -> bang chia se cua iOS (Luu vao Tep), vi cua so moi khong doc duoc blob
    // May tinh va Android giu nguyen: o do <a download> tai file binh thuong, khong roi trang.
    document.addEventListener("click", function (e) {
      if (!laIOS()) return;
      if (e.defaultPrevented) return;
      if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey || e.button > 0) return;
      var a = e.target && e.target.closest ? e.target.closest("a[href]") : null;
      if (!a || !laLinkTaiFile(a)) return;
      if (e.target.closest('[contenteditable="true"]')) return;
      var href = a.href || a.getAttribute("href") || "";
      var xem = href.replace(/([?&])dl=1(&|$)/, function (m, dau, sau) { return sau ? dau : ""; });
      var ten = a.getAttribute("data-vault-path") || a.getAttribute("download") || "";
      ten = (ten || decodeURIComponent((/[?&](?:path|name)=([^&]*)/.exec(href) || [0, ""])[1] || "")).split("/").pop();
      // PDF (video iPad cua chu repo 05/11/2026): link PDF trong chat co target="_blank", truoc day cho
      // iOS tu mo. Tren iPad cai ra man hinh chinh, iOS KHONG mo lop Safari co nut Xong ma THAY
      // ca app bang trang PDF: khong nut quay lai, khong nut tai, phai tat app. Nen PDF (bam xem
      // hay bam tai deu vay) mo trong khung xem NGAY TRONG APP: nut Dong, nut Back, nut Tai ve
      // qua bang chia se cua iOS. Khung xem do khong co link nao nen khong quay lai day.
      var moPdf = window.JavisFileEditor && window.JavisFileEditor.openPdf;
      if (DUOI_PDF_RE.test(ten || xem.split("?")[0]) && typeof moPdf === "function" && !/^(blob|data):/i.test(href)) {
        e.preventDefault();
        e.stopPropagation();
        moPdf(xem, ten);
        return;
      }
      if (a.target === "_blank") return;                 // da mo cua so moi san, iOS co nut Xong
      e.preventDefault();
      e.stopPropagation();
      if (/^(blob|data):/i.test(href)) { chiaSeBlob(href, a.getAttribute("download") || "file"); return; }
      // Anh: xem ngay trong app. Dang o trong lightbox (nut Tai ve) thi KHONG mo lightbox chong
      // len nua, ma mo cua so moi de nguoi dung bam giu anh -> "Luu vao Anh".
      if (DUOI_ANH_RE.test(ten || xem.split("?")[0]) && !_lb) { moLightbox(xem, ten); return; }
      // Anh, PDF, video, am thanh: Safari tu hien duoc -> mo ban XEM (bo dl=1) cho de luu/chia se.
      // Con lai (docx, zip...) giu dl=1: Safari hien trang Quick Look co nut chia se, trong lop co nut Xong.
      window.open(DUOI_XEM_RE.test(ten || xem.split("?")[0]) ? xem : href, "_blank");
    }, true);
    // Checkbox task "- [ ]" (cam hung obsidian-tasks): trong editor (.ne-wys) tick duoc va tu luu
    // (editor nghe event jv-task-toggle); trong chat/khung chi-doc thi khoa lai (khong co file de ghi).
    // Task trong ket qua dataview co handler rieng (dataview.js) ghi thang vao file goc.
    document.addEventListener("click", function (e) {
      var cb = e.target;
      if (!cb || cb.tagName !== "INPUT" || cb.type !== "checkbox" ||
          !(cb.classList && cb.classList.contains("md-cb"))) return;
      if (cb.closest(".jv-dataview")) return;                     // dataview.js lo
      var wys = cb.closest(".ne-wys");
      if (!wys) { e.preventDefault(); return; }                   // chat / preview: chi doc
      // dong bo ATTRIBUTE theo property de innerHTML -> turndown ra dung [x]/[ ]
      if (cb.checked) cb.setAttribute("checked", ""); else cb.removeAttribute("checked");
      var li = cb.closest("li"); if (li) li.classList.toggle("task-done", cb.checked);
      try { wys.dispatchEvent(new CustomEvent("jv-task-toggle", { bubbles: true })); } catch (err) {}
    });
    // What a card's tick box does, and its real state, live in mine-cards.js (lazy group "theviec").
    function mineDo(f, x) { if (window.JavisNapCham) window.JavisNapCham.goi("theviec", function () { window.JavisMineCards[f](x); }); }
    // A card drawn again (another page and back, a reload) must show the tick the store holds, not an empty box.
    var mtWait = 0;
    if (typeof MutationObserver !== "undefined") new MutationObserver(function () {
      if (!mtWait && document.querySelector(".jv-mt:not([data-st])")) mtWait = setTimeout(function () { mtWait = 0; mineDo("hydrate"); }, 120);
    }).observe(document.documentElement, { childList: true, subtree: true });
    document.addEventListener("click", function (e) {
      // Link toi mot cong su (#cs=...): mo trang Cong su dung tro ly / quy trinh, va dung cuoc
      // hoi thoai da chay viec do. Bat TRUOC cac nhanh khac vi no khong phai link vault.
      var cs = e.target.closest ? e.target.closest("a.jv-cs") : null;
      if (cs && cs.getAttribute("data-cs")) {
        if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey || e.button > 0) return;
        e.preventDefault();
        if (typeof window.JavisOpenCongSu === "function") window.JavisOpenCongSu(cs.getAttribute("data-cs"));
        return;
      }
      // Link toi mot hoi thoai Hop thu (#ht=<id>): mo dung hoi thoai, ke ca khi bam lai cung link (hash khong doi thi
      // khong co hashchange, nen khong dua vao do).
      var hl = e.target.closest ? e.target.closest("a.jv-ht") : null;
      if (hl && hl.getAttribute("data-ht")) {
        if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey || e.button > 0) return;
        e.preventDefault();
        if (typeof window.JavisOpenConv === "function") window.JavisOpenConv(parseInt(hl.getAttribute("data-ht"), 10));
        return;
      }
      // Link to one item of the Tasks page (#task=...): open it there, also when the same link is pressed again.
      var tl = e.target.closest ? e.target.closest("a.jv-task") : null;
      if (tl && tl.getAttribute("data-task")) {
        if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey || e.button > 0) return;
        e.preventDefault();
        if (typeof window.JavisOpenTask === "function") window.JavisOpenTask(tl.getAttribute("data-task"));
        return;
      }
      var hi = e.target.closest ? e.target.closest(".chat-img-held") : null;
      if (hi) {
        e.preventDefault();
        openHeldImages(hi);
        return;
      }
      // The tick box of a task card under a reminder of "Mine" (#mt=...): tick it without leaving the chat.
      var mk = e.target.closest ? e.target.closest(".jv-mt-ck") : null;
      if (mk) {
        e.preventDefault();
        mineDo("toggle", mk);
        return;
      }
      // Wikilink [[..]]: bam la DI CHUYEN toi note dich - chay CA trong ban render dang sua (ne-wys/.jvfe-modal),
      // vi y nghia cua wikilink la dieu huong; muon sua chu cua link thi dung che do Nguon.
      var wl = e.target.closest ? e.target.closest("a.jv-wikilink") : null;
      if (wl) {
        if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey || e.button > 0) return;   // de deep-link #open=.. mo tab moi
        e.preventDefault();
        openWikilink(wl);
        return;
      }
      // Link file/thu muc vault: bam thuong -> mo file. Ctrl/Cmd/Shift/giua chuot -> de trinh
      // duyet dung deep-link href (#open=..) mo tab moi (chat van con o tab cu).
      //
      // Nhanh nay nam TRUOC hang rao contenteditable ben duoi, dung cho voi wikilink. Vi sao:
      // ban render cua trinh sua LA contenteditable, nen truoc day MOI link markdown trong
      // mot file .md deu roi vao hang rao do va bam khong di dau ca - trong khi [[wikilink]]
      // ngay canh no thi di duoc, du hai cai nhin y het nhau. Luat da chon tu truoc cho
      // wikilink: trong ban render, link la de DI, muon sua chu cua link thi bat che do Nguon.
      var lo = e.target.closest ? e.target.closest("a.jv-flocal") : null;
      if (lo && lo.getAttribute("data-local-path")) {
        e.preventDefault();
        openLocalFile(lo.getAttribute("data-local-path"));
        return;
      }
      var loc = e.target.closest ? e.target.closest("a.jv-floc") : null;
      if (loc && loc.getAttribute("data-vault-path") != null) {
        if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey || e.button > 0) return;
        var vp = loc.getAttribute("data-vault-path") || "";
        var isImg = !!(loc.querySelector && loc.querySelector("img"));   // anh inline -> giu hanh vi cu
        // Anh trong ban render phai keo tha va xoa duoc nhu mot ky tu -> khong cuop cu bam.
        if (!(isImg && trongTrinhSua(e.target))) {
          e.preventDefault();
          var trimmed = vp.replace(/\/+$/, "");
          var base = trimmed.split("/").pop();
          var isDir = /\/$/.test(vp) || base === "" || base.indexOf(".") < 0;   // co duoi -> FILE (nhu openFilesAt)
          // FILE co duoi -> mo trong trinh sua; THU MUC / anh inline -> mo trang Tep tin dung vi tri.
          if (!isImg && !isDir) { moFileVault(trimmed); return; }
          if (typeof window.JavisOpenFiles === "function") window.JavisOpenFiles(vp);
          else window.open(loc.href, "_blank");   // du phong: mo tab moi neu console.js chua san sang
          return;
        }
      }
      // Link NGOAI trong ban render: trong contenteditable trinh duyet khong tu mo tab moi,
      // no chi dat con tro - nen bam vao mot link http trong file .md xem nhu khong co gi xay
      // ra. Tu mo ho. (Ngoai ban render thi the <a target="_blank"> lo roi, khong dung vao.)
      var ext = e.target.closest ? e.target.closest("a[href]") : null;
      if (ext && trongTrinhSua(e.target) && /^(https?:|mailto:)/i.test(ext.getAttribute("href") || "")) {
        if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey || e.button > 0) return;
        e.preventDefault();
        window.open(ext.getAttribute("href"), "_blank", "noopener");
        return;
      }
      // The artifact (mermaid/svg/html, hay khoi code dai): bam = MO PANEL XEM. Panel chi
      // de XEM (preview + code + copy), khong phai mot editor long nhau, nen nhanh nay phai
      // dung TRUOC chot trongTrinhSua ben duoi. Truoc 0.47.7 no dung SAU, nen trong trinh
      // sua .md the nay chet han: bam khong ra gi ma noi dung thi da bi thu vao the -
      // "khong mo duoc cung khong xem duoc" (chu repo bao 27/08).
      var card = e.target.closest ? e.target.closest(".jv-art") : null;
      if (card && card.dataset.art) { e.preventDefault(); openArtifact(card.dataset.art); return; }
      // Dang SOAN trong editor (contenteditable/.ne-wys) hoac trong khung sua file -> khong mo gi ca,
      // de nguoi dung bam anh ma sua binh thuong (tranh bung editor long nhau).
      if (trongTrinhSua(e.target)) return;
    });
    // Copy button of a code block (codeBlockHtml). Delegated on the document so it works in every container that
    // renders markdown: the main chat, the Team chat, the file viewer. Before this the only handler sat on the main
    // chat's #chatArea, so the button was dead everywhere else.
    document.addEventListener("click", function (e) {
      var t = e.target;
      if (!t || !t.classList || !t.classList.contains("code-copy")) return;
      var wrap = t.closest(".code-wrap");
      var pre = wrap && wrap.querySelector("pre");
      if (!pre) return;
      copyPlain(pre.innerText).then(function () { flashCodeCopied(t, "\u29c9 Copy"); });
    });
    document.addEventListener("keydown", function (e) {
      if ((e.key === "Enter" || e.key === " ") && document.activeElement &&
          document.activeElement.classList && document.activeElement.classList.contains("jv-art")) {
        e.preventDefault(); openArtifact(document.activeElement.dataset.art);
      }
    });
    // Esc dong panel TRUOC (capture) de khong thu nho luon khung chat phong to
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && panel && panel.classList.contains("open")) {
        e.stopPropagation(); closePanel();
      }
    }, true);
  }

  // Zalo text styles a bot writes as {orange:...} or {big:...} (server/zalo_markup.py turns them into colours for
  // Zalo). The inbox keeps the reply as written, so it draws them the same way. `html` takes finished markdown HTML:
  // code and tag attributes are passed over, and what sits inside the braces is already escaped.
  var ZALO_STYLE = "\\{(red|orange|yellow|green|big|small):([^{}\\n]+?)\\}";
  function zaloStyleHtml(html) {
    var out = String(html || ""), before, n = 0;
    do {
      before = out;
      out = out.replace(new RegExp("<pre[\\s\\S]*?<\\/pre>|<code[\\s\\S]*?<\\/code>|<[^>]*>|" + ZALO_STYLE, "g"),
        function (m, name, body) { return name ? '<span class="zs-' + name + '">' + body + "</span>" : m; });
    } while (out !== before && ++n < 3);      // styles nest: {big:{red:...}}
    return out;
  }
  function zaloStylePlain(text) {
    var out = String(text || ""), before, n = 0;
    do { before = out; out = out.replace(new RegExp(ZALO_STYLE, "g"), "$2"); } while (out !== before && ++n < 3);
    return out;
  }

  if (typeof window !== "undefined") {
    window.mdToHtml = mdToHtml;
    window.JavisZaloStyle = { html: zaloStyleHtml, plain: zaloStylePlain };
    window.JavisMath = { upgrade: upgradeMath, load: loadKatex };
    window.JavisVisibleMarkdown = visibleMarkdown;
    window.JavisStreamCut = streamCut;
    // Bo to mau chung: code-hl.js goi lai cho cac ngon ngu kieu C (js/py/sh...) de mot luat
    // chi nam o mot cho. Markup/CSS/JSON thi code-hl tu doc lay (xem chu thich ben do).
    window.JavisHighlight = highlight;
    window.jvImgGone = imgGone;   // goi tu thuoc tinh onerror noi tuyen cua the <img>
    // get(id): cho turndown (console.js) tra artifact card ve lai dung fence ``` khi luu note WYSIWYG
    window.JavisArtifacts = { open: openArtifact, close: closePanel,
      get: function (id) { return registry[id] || null; } };
    // console.js goi lai khi mot duong dan file:// lot toi openVaultPath/JavisOpenNote (deep-link,
    // chip file dang mo...) - mot luat go giao thuc, nam o mot cho.
    window.JavisFileRef = appFileRef;
  }
  if (typeof module !== "undefined" && module.exports) {
    module.exports = { mdToHtml: mdToHtml, zaloStyleHtml: zaloStyleHtml, zaloStylePlain: zaloStylePlain, visibleMarkdown: visibleMarkdown, streamCut: streamCut,
      highlight: highlight, wkResolve: wkResolve,
      appFilePath: appFilePath, appFileRef: appFileRef, fileUriPath: fileUriPath,
      localTarget: localTarget, codeLocalTarget: codeLocalTarget, splitLineSuffix: splitLineSuffix,
      // Tests: set what the page knows about opening local files (true, false, or null to look again).
      setLocalOpen: function (v) { _localOpen = v; },
      isDownloadFile: isDownloadFile, imageSize: imageSize,
      laLinkTaiFile: laLinkTaiFile, laIOS: laIOS,
      // Xuat them de test chay THAT chuoi du phong cua anh (xem ungVienAnh / imgGone).
      ungVienAnh: ungVienAnh, ghepDuong: ghepDuong, imgGone: imgGone,
      remoteImageHost: remoteImageHost, openHeldImages: openHeldImages,
      lightboxPinchStep: lightboxPinchStep, lightboxClampPan: lightboxClampPan,
      lightboxGalleryStep: lightboxGalleryStep, lightboxSwipe: lightboxSwipe, lightboxFileName: _lbTenTep };
  }
})();
