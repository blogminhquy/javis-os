/* Test autolink URL tran trong mdToHtml. Chay tay / CI:
       node dashboard/test_chat_render.js
   KHONG can trinh duyet: chi test ham thuan mdToHtml(). */
const { mdToHtml, appFilePath, visibleMarkdown } = require("../../dashboard/chat-render.js");

let fails = [];
function check(name, cond) {
  console.log((cond ? "ok   " : "FAIL ") + name);
  if (!cond) fails.push(name);
}
function has(h, s) { return h.indexOf(s) !== -1; }

// ---- 1. URL tran -> link mo tab moi ----
let h = mdToHtml("Xem https://example.com nhe");
check("url tran: thanh the a", has(h, '<a href="https://example.com"'));
check("url tran: mo tab moi", has(h, 'target="_blank"') && has(h, 'rel="noopener"'));
check("url tran: chu link dung URL", has(h, ">https://example.com</a>"));

// ---- 2. Dau cau duoi URL nam NGOAI link ----
h = mdToHtml("Trang chu: https://example.com.");
check("dau cau: href khong dinh dau cham", has(h, '<a href="https://example.com"'));
check("dau cau: dau cham o ngoai the a", has(h, "</a>."));

// ---- 3. Link markdown van chay, KHONG bi linkify 2 lan ----
h = mdToHtml("[Google](https://google.com)");
check("md link: giu chu hien thi", has(h, ">Google</a>"));
check("md link: khong lo URL tho ra ngoai", !has(h, ">https://google.com</a>"));
check("md link: chi 1 the a", (h.match(/<a /g) || []).length === 1);

// ---- 4. URL trong inline code KHONG bi linkify ----
h = mdToHtml("Chay `curl https://api.example.com` di");
check("inline code: URL nam trong <code>", has(h, "<code>") && has(h, "https://api.example.com"));
check("inline code: KHONG tao the a", !has(h, "<a "));

// ---- 5. URL trong code fence KHONG bi linkify ----
h = mdToHtml("```\nfetch('https://api.example.com')\n```");
check("code fence: KHONG tao the a", !has(h, "<a "));

// ---- 6. Hai URL trong 1 doan -> ca hai thanh link ----
h = mdToHtml("A https://one.com va https://two.com");
check("hai url: ca hai thanh link", (h.match(/<a /g) || []).length === 2);
check("hai url: co one.com", has(h, 'href="https://one.com"'));
check("hai url: co two.com", has(h, 'href="https://two.com"'));

// ---- 7. http (khong s) cung nhan ----
h = mdToHtml("Cu http://localhost:8000 nhe");
check("http: thanh link", has(h, '<a href="http://localhost:8000"'));

// ---- 8. Khong co URL -> khong sinh the a ----
h = mdToHtml("Chi la van ban binh thuong.");
check("khong url: khong co the a", !has(h, "<a "));

// ---- 9. Link file vault CO KHOANG TRANG + NGOAC (nhu Javis gui that) ----
h = mdToHtml("[Cach Toi Lam Viec.md](06 - Sources/Cach Toi Lam Viec (Tu Duy Nguoc).md)");
check("path co space+ngoac: bat DUNG ca duong dan",
  has(h, 'data-vault-path="06 - Sources/Cach Toi Lam Viec (Tu Duy Nguoc).md"'));
check("path co space+ngoac: khong ro duoi .md) ra text", !has(h, ".md)</p>") && !has(h, ">.md)"));

// ---- 10. Path co khoang trang (khong ngoac) ----
h = mdToHtml("[ghi chu](06 - Sources/ghi chu.md)");
check("path co space: bat DUNG ca duong dan", has(h, 'data-vault-path="06 - Sources/ghi chu.md"'));

// ---- 11. Title markdown ("...") van bi cat khoi href URL ngoai ----
h = mdToHtml('[Trang](https://x.com "Tieu de")');
check("title md: href sach khong dinh title", has(h, 'href="https://x.com"'));
check("title md: khong lot chu Tieu de vao href", !has(h, 'Tieu de"'));

// ---- 12. Hai link vault tren 1 dong khong nuot lan nhau ----
h = mdToHtml("[a](thu muc/a.md) va [b](thu muc/b.md)");
check("hai link vault: dung 2 link", (h.match(/jv-floc/g) || []).length === 2);
check("hai link vault: path a dung", has(h, 'data-vault-path="thu muc/a.md"'));
check("hai link vault: path b dung", has(h, 'data-vault-path="thu muc/b.md"'));

// ---- 13. Wikilink [[..]] -> link dieu huong ----
h = mdToHtml("Da cap nhat [[business/Danh Muc Du An - Minh Quy]] xong");
check("wikilink: co the a jv-wikilink", has(h, "jv-wikilink"));
check("wikilink: data-vault-path giu target goc", has(h, 'data-vault-path="business/Danh Muc Du An - Minh Quy"'));
check("wikilink: chu hien thi = target", has(h, ">business/Danh Muc Du An - Minh Quy</a>"));

// ---- 14. Wikilink co alias [[path|chu]] ----
h = mdToHtml("Xem [[notes/abc|Ten dep]] nhe");
check("wikilink alias: chu hien thi la alias", has(h, ">Ten dep</a>"));
check("wikilink alias: giu alias cho round-trip", has(h, 'data-wiki-alias="Ten dep"'));
check("wikilink alias: path van dung", has(h, 'data-vault-path="notes/abc"'));

// ---- 15. Anh ![[..]] KHONG bi bat nham thanh wikilink ----
h = mdToHtml("![[attachments/x.png]]");
check("anh vault: van la img", has(h, "<img"));
check("anh vault: khong sinh jv-wikilink", !has(h, "jv-wikilink"));

// ---- 16. [[..]] nam TRONG inline code giu nguyen chu ----
h = mdToHtml("dung cu phap `[[ten note]]` de link");
check("wikilink trong code: khong thanh link", !has(h, "jv-wikilink"));

// ---- 17. Inline code chua duong dan file vault -> bam mo duoc ----
h = mdToHtml("Da tao `Javis/loops/ghi-ho-so.md` cho anh");
check("code path: co link jv-floc", has(h, "jv-fcode") && has(h, 'data-vault-path="Javis/loops/ghi-ho-so.md"'));
check("code path: van hien dang code", has(h, "<code>Javis/loops/ghi-ho-so.md</code>"));

// ---- 18. Inline code thuong / lenh KHONG thanh link ----
h = mdToHtml("Dat `enabled: false` trong frontmatter");
check("code frontmatter: khong link", !has(h, "jv-floc"));
h = mdToHtml("Goi `console.log` de debug");
check("code khong slash khong .md: khong link", !has(h, "jv-floc"));
h = mdToHtml("Chay `curl https://api.example.com/x.md` di");
check("code lenh co URL: khong link", !has(h, "jv-floc"));

// ---- 19. File .md tran (khong thu muc) trong code van bam duoc ----
h = mdToHtml("Sua `MEMORY.md` roi bao em");
check("code .md tran: co link", has(h, 'data-vault-path="MEMORY.md"'));

// ---- 20. Path co khoang trang + tieng Viet trong code ----
h = mdToHtml("Ho so o `07 - Wiki/_entities/Chi Nga - Khach Coaching.md` nhe");
check("code path co space: bat dung ca duong dan",
  has(h, 'data-vault-path="07 - Wiki/_entities/Chi Nga - Khach Coaching.md"'));

// ---- 21. Checkbox task "- [ ]": tick duoc (khong disabled), giu trang thai checked ----
h = mdToHtml("- [ ] viec chua xong\n- [x] viec da xong");
check("task: input md-cb khong disabled", has(h, 'class="md-cb"') && !has(h, "disabled"));
check("task: giu checked cho [x]", has(h, "checked"));

// ---- 22. Fence ```dataview -> khoi jv-dataview mang truy van (dataview.js tu chay) ----
h = mdToHtml('```dataview\nTASK FROM "05 - Viec"\n```');
check("dataview: co khoi jv-dataview", has(h, 'class="jv-dataview"'));
check("dataview: truy van nam trong data-dv-q",
  has(h, encodeURIComponent('TASK FROM "05 - Viec"')));
h = mdToHtml("```dataviewjs\ndv.pages()\n```");
check("dataviewjs: cung vao khoi dataview (bao chua ho tro khi chay)", has(h, "jv-dataview"));
h = mdToHtml("```tasks\nnot done\ndue before today\n```");
check("tasks: fence obsidian-tasks cung thanh khoi song", has(h, 'data-dv-lang="tasks"'));

// ---- 23. Anh het han: the <img> phai co onerror de doi thanh o xam ----
h = mdToHtml("![so hang](attachments/hang.png)");
check("anh: co onerror goi jvImgGone", has(h, 'onerror="jvImgGone(this)"'));
check("anh: van giu class chat-img", has(h, 'class="chat-img"'));
h = mdToHtml("![ngoai](https://example.com/x.png)");
check("anh ngoai: cung co onerror", has(h, 'onerror="jvImgGone(this)"'));

// ---- 24. Link /files/raw toi .md van la file brain -> mo editor noi bo, khong tab moi ----
h = mdToHtml("[ghi chu](/files/raw?brain=brain&path=06%20-%20Sources%2Fghi-chu.md)");
check("raw .md: thanh link vault", has(h, 'class="jv-floc"'));
check("raw .md: giai ma dung path", has(h, 'data-vault-path="06 - Sources/ghi-chu.md"'));
check("raw .md: khong target blank", !has(h, 'target="_blank"'));

// ---- 25. Link export sai kieu /brains/<brain>/... duoc tu sua ve endpoint file that ----
global.currentBrainPath = function () { return "D:\\Vaults\\My Bullet Journal"; };
global.window = {
  location: {
    origin: "https://javis.example.com",
    href: "https://javis.example.com/chat",
  },
};
const brokenExport = "/brains/My%20Bullet%20Journal/exports/javis-tiec-tra-ai-warrior-plus.html";
check("export /brains: giai ma dung path trong brain",
  appFilePath(brokenExport) === "exports/javis-tiec-tra-ai-warrior-plus.html");
// Tu 0.24.5 .html mo TRINH SUA thay vi tai ve, nen phep thu o day doi tu "co dung endpoint
// tai khong" sang "co doc dung path trong brain khong" - do van la dieu muc 25 canh (link
// /brains/... sai kieu duoc tu sua ve file that), khong phai hanh vi bam.
h = mdToHtml("[Tải export](" + brokenExport + ")");
check("export /brains: render thanh link file trong vault",
  has(h, 'class="jv-floc"') && has(h, 'data-vault-path="exports/javis-tiec-tra-ai-warrior-plus.html"'));
h = mdToHtml("[Tải export](https://javis.example.com" + brokenExport + ")");
check("export URL day du cung domain: cung duoc sua",
  has(h, 'class="jv-floc"') && has(h, 'data-vault-path="exports/javis-tiec-tra-ai-warrior-plus.html"'));

// ---- 26. Editor nhan ca path goc brain va path da kem home cua Quan ly file ----
const { ceilPath } = require("../../dashboard/file-editor.js");
check("editor: path goc brain duoc ghep home",
  ceilPath("brains/My Brain", "06 - Sources/ghi-chu.md") === "brains/My Brain/06 - Sources/ghi-chu.md");
check("editor: path Quan ly file khong bi ghep home hai lan",
  ceilPath("brains/My Brain", "brains/My Brain/06 - Sources/ghi-chu.md") === "brains/My Brain/06 - Sources/ghi-chu.md");

// ---- 27. File media trong brain -> tai ve; file NGUON -> mo trinh sua; URL ngoai -> tab moi ----
// 0.24.5 doi hanh vi CO Y cho .html: truoc day bam mot cai la file roi xuong may, muon xem
// phai mo bang app khac, muon sua mot chu phai sua ngoai roi tai len lai. Nay mo thang trinh
// sua - noi da co san ca nut "Mo tab moi" lan nut "Tai ve", tuc la ngan hon cho CA hai y dinh.
h = mdToHtml("[trang web](attachments/landing.html)");
check("html noi bo: mo trinh sua, KHONG tai ve",
  has(h, 'class="jv-floc"') && !has(h, "jv-fdownload") && !has(h, "dl=1"));
check("html noi bo: khong mo tab moi", !has(h, 'target="_blank"'));
check("html noi bo: giu dung path de trinh sua mo dung file",
  has(h, 'data-vault-path="attachments/landing.html"'));
// 0.9.285 doi hanh vi CO Y: anh bam vao la XEM PHONG TO (lightbox), khong con tai file ve.
// Tai ve chuyen vao trong lightbox. File khong phai anh (html, pdf...) van tai ve nhu cu -
// hai dong tren van kiem dieu do. Chi tiet o tests/js/test_lightbox_anh.js.
h = mdToHtml("![anh ket qua](attachments/post.png)");
check("anh noi bo: bam la XEM phong to, khong tai ve",
  has(h, 'class="jv-img-link"') && !has(h, "dl=1") && !has(h, 'class="jv-fdownload"'));
h = mdToHtml("[video](attachments/demo.mp4)");
check("video noi bo: bam la tai ve", has(h, 'class="jv-fdownload"') && has(h, "download"));
// #2241: a video in the brain also plays in place, its download link kept; only metadata loads before Play.
check("brain video: an inline player", has(h, '<video class="jv-video" controls playsinline preload="metadata" src="') &&
  /<video [^>]*src="[^"]*demo\.mp4[^"]*"/.test(h) && !/<video [^>]*src="[^"]*dl=1/.test(h));
["webm", "mov", "m4v", "MP4"].forEach(function (ext) {
  check("brain video ." + ext + ": a player", has(mdToHtml("[v](clips/a." + ext + ")"), "<video "));
});
check("brain audio: still an audio player, no video", has(mdToHtml("[nghe](notes/a.mp3)"), "<audio ") && !has(mdToHtml("[nghe](notes/a.mp3)"), "<video"));
check("web video URL: a link only, no player", !has(mdToHtml("[v](https://example.com/a.mp4)"), "<video"));
check("other download file: no player", !has(mdToHtml("[v](clips/a.mkv)"), "<video") && !has(mdToHtml("[d](docs/a.pdf)"), "<video"));
// #2748: the image form of a media file plays too, it was a broken picture.
h = mdToHtml("![clip](attachments/demo.mp4)");
check("![](x.mp4): a player, no picture", has(h, '<video class="jv-video"') && !has(h, "<img"));
check("![](x.mp3): an audio player", has(mdToHtml("![nghe](notes/a.mp3)"), "<audio ") && !has(mdToHtml("![nghe](notes/a.mp3)"), "<img"));
check("![[x.mp4]]: a player", has(mdToHtml("![[demo.mp4]]"), '<video class="jv-video"'));
check("![[x.mp4]] not at the brain root: attachments/ is tried next, like a picture",
  /<video [^>]*data-jv-thu="[^"]*attachments[^"]*demo\.mp4[^"]*" onerror="jvImgGone\(this\)"/.test(mdToHtml("![[demo.mp4]]")));
check("the note editor keeps the picture tag, so saving gives the same markdown back",
  has(mdToHtml("![clip](attachments/demo.mp4)", "", { trinhSua: true }), "<img"));
check("a video on an unknown web host is not loaded on its own",
  !has(mdToHtml("![x](https://example.com/a.mp4)", "", { chat: true }), "<video"));
// #2688: Zalo text styles a bot wrote, drawn in the inbox.
const { html: zaloStyleHtml, plain: zaloStylePlain } = require("../../dashboard/zalo-style.js");
h = zaloStyleHtml(mdToHtml("Giá {red:**99k**} nhé, {big:{green:rẻ}}"));
check("zalo style: a coloured span around formatted words", /<span class="zs-red"><strong>99k<\/strong><\/span>/.test(h));
check("zalo style: nested", has(h, '<span class="zs-big"><span class="zs-green">rẻ</span></span>'));
check("zalo style: code stays as written", has(zaloStyleHtml(mdToHtml("`{red:x}`")), "{red:x}"));
check("zalo style: other braces stay", zaloStyleHtml("{blue:x} {a}") === "{blue:x} {a}");
check("zalo style: escaped words stay escaped", !has(zaloStyleHtml(mdToHtml("{red:<script>x</script>}")), "<script"));
check("zalo style: the list preview is plain words", zaloStylePlain("Giá {red:99k}, {big:{green:rẻ}}") === "Giá 99k, rẻ");
h = mdToHtml("[note](notes/ke-hoach.md)");
check("note md: van mo editor noi bo", has(h, 'class="jv-floc"') && !has(h, "jv-fdownload"));
h = mdToHtml("[website](https://example.com/demo.html)");
check("URL ngoai duoi html: van mo tab moi", has(h, 'target="_blank"') && !has(h, "jv-fdownload"));

// ---- 28. Rê chuột lên link trong câu trả lời thấy đúng đích sẽ mở ----
h = mdToHtml("[Nguồn](https://example.com/a?x=1&y=2)");
check("link web: tooltip hiện URL đầy đủ và escape an toàn",
  has(h, 'href="https://example.com/a?x=1&amp;y=2" title="https://example.com/a?x=1&amp;y=2"'));
h = mdToHtml("Xem https://example.com/b nhe");
check("URL trần: tooltip hiện địa chỉ", has(h, 'title="https://example.com/b"'));
h = mdToHtml("[Ghi chú](notes/ghi-chu.md)");
check("file nội bộ: tooltip giữ thao tác và hiện đường dẫn",
  /class="jv-floc" title="[^"]+notes\/ghi-chu\.md"/.test(h));
h = mdToHtml("[[notes/abc|Ghi chú đẹp]]");
check("wikilink có tên đẹp: tooltip hiện đường dẫn gốc",
  /class="jv-wikilink" title="[^"]+\nnotes\/abc"/.test(h));
h = mdToHtml("[Tải PDF](reports/bao-cao.pdf)");
check("file tải xuống: tooltip hiện đường dẫn",
  /class="jv-fdownload"[^>]*title="[^"]+reports\/bao-cao\.pdf"/.test(h));

h = mdToHtml("| Trái | Giữa | Phải |\n| :--- | :---: | ---: |\n| a | b | c |");
check("bảng markdown giữ căn giữa ở tiêu đề và ô dữ liệu",
  has(h, '<th style="text-align:center">Giữa</th>') &&
  has(h, '<td style="text-align:center">b</td>'));
check("bảng markdown giữ căn phải ở tiêu đề và ô dữ liệu",
  has(h, '<th style="text-align:right">Phải</th>') &&
  has(h, '<td style="text-align:right">c</td>'));
check("copy giữa stream bỏ metadata đã đóng",
  visibleMarkdown("Nội dung\n<!-- JAVIS_ASK: {hidden} -->\nTiếp") === "Nội dung\n\nTiếp");
check("copy giữa stream bỏ metadata chưa đóng",
  visibleMarkdown("Nội dung\n<!-- JAVIS_METRICS: {") === "Nội dung\n");

// ---- Security: source text cannot forge a placeholder (2026-11-10) ----
// The last pass swaps placeholders for finished HTML. A link target that decoded to the two sentinel characters used
// to be swapped INSIDE an attribute value, so the second link's quotes closed it and `onmouseover=` became real.
(function () {
  const O = String.fromCharCode(0xE000), C = String.fromCharCode(0xE001);
  // Attribute names the way a browser tokenizes start tags (no DOM under node). Returns every `on*` attribute except
  // the renderer's own image fallback, the one handler it writes itself.
  function handlers(html) {
    const found = [];
    let i = 0;
    const ws = (c) => c === " " || c === "\n" || c === "\t" || c === "\r" || c === "\f";
    while ((i = html.indexOf("<", i)) !== -1) {
      i++;
      if (!/[a-zA-Z]/.test(html[i] || "")) continue;
      while (i < html.length && !ws(html[i]) && html[i] !== ">" && html[i] !== "/") i++;
      for (;;) {
        while (i < html.length && (ws(html[i]) || html[i] === "/")) i++;
        if (i >= html.length || html[i] === ">") break;
        let name = "";
        while (i < html.length && !ws(html[i]) && html[i] !== "/" && html[i] !== ">" && html[i] !== "=") name += html[i++];
        while (i < html.length && ws(html[i])) i++;
        let value = "";
        if (html[i] === "=") {
          i++;
          while (i < html.length && ws(html[i])) i++;
          const q = html[i];
          if (q === '"' || q === "'") {
            const end = html.indexOf(q, i + 1);
            value = html.slice(i + 1, end === -1 ? html.length : end);
            i = end === -1 ? html.length : end + 1;
          } else {
            while (i < html.length && !ws(html[i]) && html[i] !== ">") value += html[i++];
          }
        }
        if (/^on/i.test(name) && !(name === "onerror" && value === "jvImgGone(this)")) found.push(name);
      }
    }
    return found.length > 0;
  }
  let x = mdToHtml("[a](notes/x%EE%80%801%EE%80%81.md) [b](https://e.com/onmouseover=alert(1)//)");
  check("forged placeholder (percent-encoded): no event handler attribute", !handlers(x));
  check("forged placeholder (percent-encoded): both links still drawn", (x.match(/<a /g) || []).length === 2);
  x = mdToHtml("[a](notes/x" + O + "1" + C + ".md) [b](https://e.com/onmouseover=alert(1)//)");
  check("forged placeholder (raw sentinels): no event handler attribute", !handlers(x));
  x = mdToHtml("![p" + O + "1" + C + "](a.png) [b](https://e.com/onerror=alert(1)//)");
  check("forged placeholder in image alt: no event handler attribute", !handlers(x));
  x = mdToHtml("text " + O + "0" + C + " and `code`");
  check("stray sentinels in the source are dropped", x.indexOf(O) === -1 && x.indexOf(C) === -1);
  check("real placeholders still resolve", has(mdToHtml("a `b` [c](https://d.com)\n\n| x |\n|---|\n| `y` |"), "<code>b</code>"));
  check("no placeholder is left in the output", !/[]/.test(mdToHtml("# T\n\n- `a`\n- [b](https://c.com)\n\n```js\n1\n```")));
})();

// ---- Cong thuc toan (KaTeX). Duoi node khong co window.katex: ra span du phong giu TeX ----
(function () {
  let m = mdToHtml(String.raw`Nghiem $x = \frac{-b}{2a}$ nhe`);
  check("math inline: span jv-math", has(m, 'class="jv-math"') && has(m, String.raw`data-tex="x = \frac{-b}{2a}"`));
  m = mdToHtml("Cong thuc:\n\n$$\na^2 + b^2 = c^2\n$$\n\nHet.");
  check("math block: div jv-math-d", has(m, "jv-math-d") && has(m, 'data-tex="a^2 + b^2 = c^2"'));
  check("math block: khong boc trong p", !has(m, "<p><div"));
  m = mdToHtml("Gia $5 va $10 thoi");
  check("math: tien do la khong thanh cong thuc", !has(m, "jv-math"));
  m = mdToHtml("Chay `echo $HOME$` di");
  check("math: trong inline code giu nguyen", !has(m, "jv-math"));
  m = mdToHtml(String.raw`\(x^2\) va \[y^3\]`);
  check("math: \\( \\) and \\[ \\]", has(m, 'data-tex="x^2"') && has(m, 'data-tex="y^3"'));
  m = mdToHtml("$<img src=x onerror=alert(1)>$");
  check("math: TeX bi escape", !has(m, "<img"));
  m = mdToHtml("$x^2$", null, { trinhSua: true });
  check("math: trinh sua giu nguyen van", !has(m, "jv-math") && has(m, "$x^2$"));
  m = mdToHtml("**dam** $a_1 + a_2$ *nghieng*");
  check("math: dau _ trong cong thuc khong thanh nghieng", has(m, 'data-tex="a_1 + a_2"') && has(m, "<strong>dam</strong>"));
  // The CDN code runs with full rights in the dashboard: both files must be pinned by hash (SRI).
  const src = require("fs").readFileSync(require("path").join(__dirname, "..", "..", "dashboard", "chat-render.js"), "utf8");
  check("math: KaTeX js and css pinned by SRI hash",
    /css\.integrity = KX_SRI\.css/.test(src) && /s\.integrity = KX_SRI\.js/.test(src)
    && (src.match(/sha384-[A-Za-z0-9+\/=]{64}/g) || []).length === 2);
})();

if (fails.length) {
  console.log("\nFAIL - " + fails.length + " test: " + fails.join(", "));
  process.exit(1);
}
console.log("\nOK - test_chat_render: tat ca pass");
