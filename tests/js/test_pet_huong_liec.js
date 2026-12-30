/* Linh vật lúc KHÔNG theo con trỏ thì liếc LÊN BÊN PHẢI, nép mép nào cũng vậy.

       node tests/js/test_pet_huong_liec.js

   Chủ dự án chốt 31/12/2026: "liếc sang bên trên bên phải nhé", cùng dáng với logo. Từ 0.59.11 tới
   lúc đó hướng liếc lật theo mép đang nép để luôn nhìn vào trong trang. Nép mép phải thì mắt vẫn
   phải nằm gọn trong nửa thân còn thấy được (thân dịch ra ngoài 48%).

   Vì sao phải CHẠY THẬT chứ không dò mã nguồn: hướng liếc chỉ hiện ra sau khi vòng vẽ
   requestAnimationFrame nội suy dần về đích, và vòng đó có ba cái chốt giết nó trong im lặng
   (prefers-reduced-motion, tab bị ẩn, con trỏ vừa động trong 1,6 giây). Dò chữ trong mã thì cả
   ba ca hỏng đó vẫn xanh. Bộ DOM giả ở đây lấy nguyên cách làm của test_pet_mat_dang_nghi.js.

   KHÔNG dùng ký tự em dash. */
const path = require("path");
const root = path.join(__dirname, "..", "..");

let fails = [];
function check(name, cond) { console.log((cond ? "ok   " : "FAIL ") + name); if (!cond) fails.push(name); }

function nutGia() {
  const n = {
    innerHTML: "", hidden: false, dataset: {}, childElementCount: 1,
    style: { setProperty() {}, removeProperty() {} },
    classList: { add() {}, remove() {}, contains: () => false, toggle() {} },
    setAttribute() {}, getAttribute: () => null, addEventListener() {}, appendChild() {},
    getBoundingClientRect: () => ({ top: 0, left: 0, right: 0, bottom: 0, width: 56, height: 56 }),
    querySelectorAll: () => [], focus() {},
  };
  n.querySelector = () => n;
  return n;
}

const nut = {
  ".pet-body": nutGia(), ".pet-menu": nutGia(), ".pet-rig": nutGia(),
  ".pet-ring": nutGia(), ".pet-face": nutGia(), ".pet-eyes": nutGia(), svg: nutGia(),
};
const goc = nutGia();
goc.querySelector = (sel) => nut[sel] || null;

let dongHo = 1000;
let khungCho = null;
const mqGiam = { matches: false, addEventListener() {}, addListener() {} };

global.window = {
  t: (k, d) => d || k,
  ic: () => "",
  innerWidth: 1280, innerHeight: 900,
  matchMedia: () => mqGiam,
  addEventListener() {}, dispatchEvent() {},
  requestAnimationFrame: (fn) => { khungCho = fn; return 1; },
  cancelAnimationFrame: () => { khungCho = null; },
};
global.document = {
  readyState: "complete", hidden: false,
  createElement: () => goc,
  getElementById: () => null,
  addEventListener() {},
  body: { appendChild() {} },
  querySelectorAll: () => [],
};
global.localStorage = { getItem: () => null, setItem() {}, removeItem() {} };
global.performance = { now: () => dongHo };
global.requestAnimationFrame = window.requestAnimationFrame;
global.cancelAnimationFrame = window.cancelAnimationFrame;
global.fetch = () => new Promise(() => {});      // không bao giờ trả lời: giữ nguyên cfg đang có
global.CustomEvent = function () {};
global.FormData = function () { this.append = function () {}; };

// Gieo Math.random CỐ ĐỊNH trước khi nạp pet.js. pet.js chọn đích liếc bằng
// REST_X + (Math.random() * 2 - 1) * 0,17, nên để ngẫu nhiên thì mỗi bước dưới đây kết thúc ở
// một chỗ khác nhau. 0,5 làm số hạng nhiễu bằng 0: đích liếc trùng khít dáng nghỉ.
Math.random = () => 0.5;

require(path.join(root, "dashboard", "pet.js"));
const P = window.JavisPet;
check("pet.js nạp được với DOM giả", !!P && typeof P.setCfg === "function");

// Tầm đưa mắt đang được vẽ ra, đơn vị px trong viewBox: [ngang, dọc]. Dương = sang phải, xuống dưới.
function dich(node) {
  const m = /translate\(([-\d.]+)px,([-\d.]+)px/.exec(node.style.transform || "");
  return m ? [Number(m[1]), Number(m[2])] : [null, null];
}
function nhinNgang() { return dich(nut[".pet-eyes"])[0]; }
// The eyes' right and left end on the page, in viewBox units: their own place plus the glance plus the body's sway.
async function eyeEnds() {
  for (let i = 0; i < 40 && !nut[".pet-eyes"].innerHTML.includes("<ellipse"); i++) await new Promise((r) => setTimeout(r, 20));   // wait out a blink
  const eyes = [...nut[".pet-eyes"].innerHTML.matchAll(/translate\(([\d.]+) [\d.]+\)(?: scale\(([\d.]+)\))?"><ellipse[^>]* rx="([\d.]+)"/g)]
    .map((m) => [+m[1], +m[3] * (+m[2] || 1)]);
  const by = dich(nut[".pet-eyes"])[0] + dich(nut[".pet-rig"])[0];
  return eyes.length === 2 ? [Math.min(...eyes.map((e) => e[0] - e[1])) + by, Math.max(...eyes.map((e) => e[0] + e[1])) + by] : [null, null];
}

// Quay đồng hồ và gọi từng khung hình. Mỗi khung nhảy 200ms nhưng pet.js chặn dt ở 0,05s, nên
// phải đủ nhiều khung cho phép nội suy về đích (hằng thời gian của nhịp nghỉ là 1/1,2 giây).
async function quay(soBuoc) {
  for (let i = 0; i < soBuoc; i++) {
    dongHo += 200;
    const fn = khungCho; khungCho = null;
    if (fn) fn(dongHo);
    await new Promise((r) => setTimeout(r, 0));
  }
  return nhinNgang();
}

(async () => {

const HIDDEN = 320 * 0.48;   // style.css: a tucked body is moved 48% of its width past the edge

// ---- 1. Mép PHẢI (mặc định) ----
check("mặc định pet nép mép phải", P.get().side === "right");
const phai = await quay(140);
check("nép mép phải: mắt liếc sang PHẢI (x=" + phai + ")", phai !== null && phai > 1);
check("và LÊN TRÊN (y=" + dich(nut[".pet-eyes"])[1] + ")", dich(nut[".pet-eyes"])[1] < -1);
const right = (await eyeEnds())[1];
check("mắt vẫn nằm trọn trong nửa thân còn thấy (tới " + right + ")", right !== null && right < 320 - HIDDEN);

// ---- 2. Mép TRÁI: vẫn liếc sang phải ----
P.setCfg({ side: "left" });
const trai = await quay(140);
check("nép mép trái: mắt cũng liếc sang PHẢI (x=" + trai + ")", trai !== null && trai > 1);
const left = (await eyeEnds())[0];
check("mắt vẫn nằm trọn trong nửa thân còn thấy (từ " + left + ")", left !== null && left > HIDDEN);

// ---- 3. Tắt hiệu ứng thì mắt đứng nguyên ----
// prefers-reduced-motion là một trong ba cái chốt làm vòng vẽ thoát sớm, và cũng là ca mà dò
// mã nguồn không bao giờ bắt được, nên canh luôn ở đây.
mqGiam.matches = true;
const tatHieuUng = nhinNgang();
await quay(10);
check("tắt hiệu ứng (prefers-reduced-motion) thì mắt đứng yên", nhinNgang() === tatHieuUng);

if (fails.length) { console.log("\nFAIL:", fails.length, fails); process.exit(1); }
console.log("\nOK - hướng liếc của linh vật");
process.exit(0);   // the mascot's own timers would keep node running
})();
