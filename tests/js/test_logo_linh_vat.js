/* Logo, favicon và linh vật mặc định là CÙNG MỘT nhân vật: ngôi sao màu cam (0.64.47).

       node tests/js/test_logo_linh_vat.js

   Chủ dự án chốt 24/09: linh vật chính thức của Javis là ngôi sao cam; logo,
   favicon và linh vật mặc định đều phải là hình đó. Ba thứ này nằm ở ba chỗ khác nhau
   (dashboard/logo.svg + các PNG xuất từ nó, bảng SHAPES/PALETTES trong pet.js, MAC_DINH), nên
   rất dễ lệch nhau khi một chỗ được sửa mà chỗ kia quên. Test này khoá sự trùng khớp đó.

   KHÔNG dùng ký tự em dash. */
const fs = require("fs");
const path = require("path");
const ROOT = path.resolve(__dirname, "..", "..");
const read = (p) => fs.readFileSync(path.join(ROOT, p), "utf8");
const fails = [];
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || extra === undefined ? "" : "  [" + extra + "]"));
  if (!cond) fails.push(name);
}

const pet = read("dashboard/pet.js");
const svg = read("dashboard/logo.svg");
const dSao = (/star:\s+\{ key: "pet\.shape\.star",\s+d: "([^"]+)"/.exec(pet) || [])[1] || "";
const cam = /cam:\s+\{ key: "pet\.color\.cam",\s+sun: \["(#\w{6})", "(#\w{6})"/.exec(pet) || [];

check("linh vật mặc định là NGÔI SAO", /var MAC_DINH = \{[^}]*shape: "star"/.test(pet));
check("linh vật mặc định màu CAM", /var MAC_DINH = \{[^}]*palette: "cam"/.test(pet));
check("nút Đặt lại trả về đúng ngôi sao cam",
// 2026-12-13: the Settings, Mascot, Usage and Updates pages moved from console.js to console-settings.js (lazy group
// "settings"); what this test pins about them is read from both files together.
  /P\.setCfg\(\{ shape: "star", palette: "cam",/.test(read("dashboard/console-settings.js")));
check("logo.svg vẽ ĐÚNG đường ngôi sao của linh vật", dSao.length > 50 && svg.split(dSao).length - 1 === 2,
  "số lần xuất hiện: " + (svg.split(dSao).length - 1));
check("thân logo cùng màu thân bảng Cam", !!cam[1] && svg.includes('fill="' + cam[1] + '"'), cam[1]);
check("viền logo cùng màu vành bảng Cam", !!cam[2] && svg.includes('stroke="' + cam[2] + '"'), cam[2]);
// Owner, 2026-12-31: big open eyes glancing up to the right, no more smiling arcs; the mascot rests in the same pose.
const eyes = [...svg.matchAll(/<ellipse cx="([\d.]+)" cy="([\d.]+)" rx="([\d.]+)" ry="([\d.]+)"\/>/g)].map((m) => m.slice(1).map(Number));
check("the logo has two open eyes and no smile", eyes.length === 2 && !/<path[^>]+stroke="#1F1F1F"/.test(svg), JSON.stringify(eyes));
check("they glance up to the right", eyes.length === 2 && (eyes[0][0] + eyes[1][0]) / 2 > 165 && eyes.every((e) => e[1] < 155), JSON.stringify(eyes));
const sameEyes = (p) => eyes.length === 2 && svg.match(/<ellipse[^>]+>/g).every((e) => read(p).includes(e));
check("the invite card, the first-run picture and the Business icon carry the same eyes",
  ["dashboard/star-nudge.js", "dashboard/setup-bay.svg", "dashboard/logos/javis-business.svg"].every(sameEyes));
check("no smiling star left", !["dashboard/star-nudge.js", "dashboard/setup-bay.svg"].some((p) => read(p).includes("119.5 168.7")));
check("logo nền trong suốt (không có hình nền)", !/<rect/.test(svg));

// Các PNG phải là ảnh vuông đúng cỡ (đọc thẳng header PNG, khỏi cần thư viện ảnh).
for (const [ten, px] of [["logo.png", 512], ["icon-512.png", 512], ["icon-192.png", 192], ["favicon.png", 64], ["tab-icon.png", 128]]) {
  const b = fs.readFileSync(path.join(ROOT, "dashboard", ten));
  const w = b.readUInt32BE(16), h = b.readUInt32BE(20), kieuMau = b[25];
  check(ten + " là PNG " + px + "x" + px + " có kênh trong suốt", b.toString("latin1", 1, 4) === "PNG" && w === px && h === px && kieuMau === 6,
    w + "x" + h + " kieu " + kieuMau);
}

// Owner, 2026-12-31: no black disc behind the tab icon: transparent between the star's tips, nothing dark but the eyes.
{
  const { width, height, px } = require("./png.js").readPng(path.join(ROOT, "dashboard", "tab-icon.png"));
  const at = (x, y) => [...px.subarray((Math.round(y * (height - 1)) * width + Math.round(x * (width - 1))) * 4).subarray(0, 4)];
  const clear = [[0, 0], [1, 0], [0, 1], [1, 1], [0.12, 0.15], [0.88, 0.15], [0.05, 0.75], [0.95, 0.75], [0.5, 0.99]].map(([x, y]) => at(x, y)[3]);
  check("the tab icon has a transparent background", clear.every((a) => a === 0), clear.join());
  const body = at(0.5, 0.85);
  check("the tab icon is the orange star", body[0] > 240 && body[1] > 80 && body[1] < 115 && body[2] < 20 && body[3] === 255, body.join());
}

console.log(fails.length ? "\nFAIL: " + fails.join(", ") : "\nTat ca OK");
process.exit(fails.length ? 1 : 0);
