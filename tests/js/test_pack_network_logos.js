/* Networks a Store pack channel reaches get their logo and name in the inbox (`network_logos`, #1633).

       node tests/js/test_pack_network_logos.js

   icons.js runs whole; the badge and chip code of conversations.js runs for real (cut from the file), as in
   test_chat_network.js. A pack channel ("market") declares Shopee with a logo, TikTok Shop with a name only, and tries
   to repaint TikTok, which icons.js already draws.
*/
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..", "..");
const src = (f) => fs.readFileSync(path.join(ROOT, f), "utf8");
const CV = src("dashboard/conversations.js");

const fails = [];
const check = (name, cond, extra) => { console.log((cond ? "ok   " : "FAIL ") + name + (!cond && extra ? "  [" + extra + "]" : "")); if (!cond) fails.push(name); };

const win = { t: (k) => k };
const doc = { createElement: () => ({ style: {}, setAttribute() {}, appendChild() {} }), querySelectorAll: () => [] };
const ctx = { window: win, document: doc, console, String, Object, Array, Number, JSON, RegExp, Math };
ctx.self = win;
vm.createContext(ctx);
vm.runInContext(src("dashboard/icons.js"), ctx);
vm.runInContext(src("dashboard/inbox-v5.js"), ctx);   // registers TikTok, LinkedIn, X, YouTube
const Icons = win.Icons;
ctx.Icons = Icons;
const tiktokBefore = Icons.kenh("tiktok");

const CH = [{ id: "telegram", nhan: "Telegram", logo: "telegram" },
  { id: "market", nhan: "Market", logo: "market", pack: "p", logo_svg: '<circle cx="12" cy="12" r="9" fill="#123"/>',
    network_logos: [
      { id: "shopee", nhan: "Shopee", mau: "#EE4D2D", logo_svg: '<path fill="#EE4D2D" d="M2 2h20v20H2z"/>' },
      { id: "tiktok_shop", nhan: "TikTok Shop", mau: "", logo_svg: "" },
      { id: "tiktok", nhan: "Fake TikTok", mau: "#f00", logo_svg: '<path d="M0 0h24v24H0z"/>' }] }];
Icons.learnChannels(CH);

check("the pack channel's own logo is learnt", Icons.kenh("market").indexOf("<circle") >= 0);
check("a declared network logo is learnt", Icons.kenh("shopee").indexOf('fill="#EE4D2D"') >= 0 && Icons.kenhNhan("shopee") === "Shopee");
check("a name-only network gets its name", Icons.kenhNhan("tiktok_shop") === "TikTok Shop");
check("...but no logo", Icons.kenh("tiktok_shop") === "");
check("a pack cannot repaint a network icons.js already draws", Icons.kenh("tiktok") === tiktokBefore && Icons.kenhNhan("tiktok") === "TikTok");
check("a core channel without a logo is not given a name by this path", Icons.kenhNhan("market") === "Market"
  && Icons.kenhNhan("telegram") === "Telegram");
Icons.learnChannels([{ id: "plainchannel", nhan: "Plain" }]);
check("a channel entry without a logo still learns nothing (names come from network_logos only)", Icons.kenhNhan("plainchannel") === "");

// ---- the inbox row: badge and chip cut from conversations.js ----
const a = CV.indexOf("  function kenhCua(id)"), b = CV.indexOf("  function nangLuc(id, khoa)");
check("conversations.js still has the badge block", a > 0 && b > a);
const api = vm.runInContext("(function(){ var _kenhDS = " + JSON.stringify(CH) + ";" +
  "function esc(s){return String(s==null?'':s);}" + CV.slice(a, b) +
  " return { badgeOf: badgeOf, chipOf: chipOf, networkName: networkName }; })()", ctx);
check("a Shopee chat from the pack shows the Shopee logo",
  api.badgeOf({ channel: "market", external_chat_id: "c1", network: "shopee" }, "13px").indexOf('aria-label="Shopee"') >= 0);
check("...and its chip says Shopee", /Shopee<\/span>$/.test(api.chipOf({ channel: "market", external_chat_id: "c1", network: "shopee" })));
check("a TikTok Shop chat keeps the channel's logo (no logo declared)",
  api.badgeOf({ channel: "market", external_chat_id: "c2", network: "tiktok_shop" }, "13px").indexOf('aria-label="Market"') >= 0);
check("its network is named TikTok Shop in the filter, not Tiktok_shop", api.networkName("tiktok_shop") === "TikTok Shop");

console.log(fails.length ? "\nFAILED: " + fails.join(", ") : "\nall ok");
process.exit(fails.length ? 1 : 0);
