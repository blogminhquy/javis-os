/* Test dai bao "chua ket noi Model AI" tren thanh trang thai.
       node tests/js/test_engine_banner.js

   Vi sao co file nay: ban cu ghep ten engine + cau bao loi cua server + huong dan sua,
   ra mot chuoi dai hon ca thanh trang thai nen bi cat cut giua chung - va phan bi cat lai
   dung la phan noi PHAI LAM GI. No con chi sai cho ("mo terminal go /login") vi gio ket noi
   o trang Models. Nguoi dung cung khong can biet "bo nao claude" la gi.

   Kiem tren SOURCE that cua console.js, khong doc thuoc long: doi loi ma quen rao thi CI do. */
const fs = require("fs");
const path = require("path");

const SRC = fs.readFileSync(
  path.join(__dirname, "..", "..", "dashboard", "console.js"), "utf8");
const CSS = fs.readFileSync(
  path.join(__dirname, "..", "..", "dashboard", "console.css"), "utf8");
// Chu trong dai bao da doi vao tu dien i18n o 0.55.14: console.js goi window.t("cs.eng_*"),
// cau tieng Viet nam o dashboard/i18n/vi.json. Nen moi khang dinh ve loi chu phai kiem DU HAI
// VE - giao dien goi DUNG khoa, va khoa do mang DUNG cau - chu kiem mot ve la test ho.
const VI = JSON.parse(fs.readFileSync(
  path.join(__dirname, "..", "..", "dashboard", "i18n", "vi.json"), "utf8"));

let fails = [];
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || extra === undefined ? "" : "  [" + extra + "]"));
  if (!cond) fails.push(name);
}

// Lay dung than ham refreshEngineBanner de khong bat nham chuoi o cho khac.
// 2026-12-13: the function takes `shared` (the read at start-up shares the + menu's request).
const start = SRC.indexOf("async function refreshEngineBanner(shared)");
const end = SRC.indexOf("\n  function boot()", start);
check("tim thay refreshEngineBanner", start !== -1 && end > start);
const FN = SRC.slice(start, end);

// ---- 1. Khong duoc nhac ten engine hay bat mo terminal ----
check("khong noi 'Bo nao' trong dai bao", FN.indexOf('"Bộ não') === -1);
check("khong bat mo terminal go /login", FN.indexOf("/login") === -1);
check("khong ghep cau bao loi cua server vao dai bao",
  FN.indexOf("rec.message") === -1 || FN.indexOf("b.title") !== -1);

// ---- 2. Phai noi dung viec can lam ----
check("noi ro la chua ket noi Model AI",
  FN.indexOf('"cs.eng_nomodel"') !== -1
  && (VI["cs.eng_nomodel"] || "").indexOf("Chưa kết nối Model AI") !== -1);
check("moi nguoi dung bam",
  FN.indexOf('"cs.eng_nomodel"') !== -1
  && (VI["cs.eng_nomodel"] || "").indexOf("bấm để kết nối") !== -1);

// ---- 3. Do dai: phai VUA thanh trang thai ----
// Dai bao dung inline tren thanh trang thai canh cac nut khac. Qua ~60 ky tu la chac chan
// bi cat cut o man hinh thuong, va cat cut thi mat dung phan huong dan.
// Chu khong con nam trong console.js nua: doc ten khoa o day roi lay cau that trong vi.json,
// vi do moi la chuoi thuc su hien ra tren thanh trang thai.
const m = FN.match(/b\.innerHTML\s*=\s*WARN_ICON[^;]*?window\.t\("([\w.]+)"\)/);
check("doc duoc noi dung dai bao", !!m && !!VI[m[1]]);
if (m) {
  const text = String(VI[m[1]] || "").trim();
  check(`dai bao du ngan (${text.length} ky tu, tran 60)`, text.length <= 60);
  check("dai bao khong con noi chuoi dai", FN.indexOf('+ " " + (ENGINE_FIX_UI') === -1);
}

// ---- 4. Chi tiet ky thuat chuyen vao tooltip, khong bo di ----
// Van can khi di hoi, chi la khong dang chiem cho tren thanh trang thai.
check("van giu chi tiet ky thuat trong tooltip", FN.indexOf("b.title") !== -1);
check("tooltip co nhac trang Models",
  FN.indexOf('"cs.eng_gotomodels"') !== -1
  && (VI["cs.eng_gotomodels"] || "").indexOf("trang Models") !== -1);

// ---- 5. Bam duoc va dan toi dung cho ----
// Bao "chua ket noi" ma khong dua duoc nguoi ta toi cho ket noi thi chi la than phien.
check("dai bao co gan su kien bam", SRC.indexOf('_eb.addEventListener("click"') !== -1);
check("bam thi sang trang Models", SRC.indexOf('navigateTo("models")') !== -1);
check("CSS cho thay bam duoc (con tro tay)",
  /\.engine-banner\s*\{[^}]*cursor:\s*pointer/s.test(CSS));

// ---- 6. Bang chung day la loi THAT tung xay ra ----
check("khong con bang tra ENGINE_FIX_UI cu", SRC.indexOf("ENGINE_FIX_UI") === -1);

// ---- 7. The banner never keeps a raw dictionary key ----
// On a cold load the health answer often lands before the dictionary. The banner was then drawn with the raw key
// `cs.eng_nomodel` and stayed that way until the next 90 second poll. Run the real functions: draw before the
// dictionary, let the dictionary arrive, and the same banner must now carry the sentence, without a second request.
(async function () {
  const from = SRC.indexOf("  let _engineDead = [];");
  check("the kept health answer and the draw function sit right before boot()", from !== -1 && from < end);
  const listeners = {};
  let fetches = 0;
  let dict = null;   // null = the dictionary has not arrived yet
  const banner = { hidden: true, innerHTML: "", title: "" };
  const win = {
    t: (k) => (dict && dict[k]) || k,
    addEventListener: (ev, fn) => { (listeners[ev] = listeners[ev] || []).push(fn); },
  };
  const doc = { getElementById: (id) => (id === "engineBanner" ? banner : null) };
  const fetchFake = async () => {
    fetches++;
    return { ok: true, json: async () => ({ engines: { claude: { ok: false, message: "not signed in" } } }) };
  };
  const make = new Function("window", "document", "fetch", "WARN_ICON", "esc",
    SRC.slice(from !== -1 ? from : start, end) + "\nreturn { refreshEngineBanner: refreshEngineBanner };");
  const api = make(win, doc, fetchFake, "<i></i>", (x) => String(x));
  await api.refreshEngineBanner();
  check("before the dictionary the banner is up (that part was never the fault)", banner.hidden === false && fetches === 1);
  dict = VI;
  (listeners["javis:i18n"] || []).forEach((fn) => fn());
  check("the dictionary event redraws the banner with the real sentence",
    banner.innerHTML.indexOf("Chưa kết nối Model AI") !== -1 && banner.innerHTML.indexOf("cs.eng_nomodel") === -1,
    banner.innerHTML);
  check("the tooltip is redrawn too", banner.title.indexOf("cs.eng_") === -1 && banner.title.length > 0, banner.title);
  check("the redraw asks the server nothing", fetches === 1);

  console.log();
  if (fails.length) {
    console.log("THAT BAI " + fails.length + ": " + fails.join(", "));
    process.exit(1);
  }
  console.log("OK - test_engine_banner: tat ca pass");
})();
