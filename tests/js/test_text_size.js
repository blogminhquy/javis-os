/* Text size setting, four levels (Settings, top of the General tab).

       node tests/js/test_text_size.js

   Zoom is locked on phones, so a reader who needs larger text had no way to get it. The setting scales the whole app
   through the viewport tag, before the first paint. What this file keeps from breaking quietly:

   1. "Medium" must leave the viewport tag EXACTLY as written: the default path of every user is untouched.
   2. The scaled tag gives no width. With a width the layout would stay device-wide and the page would scroll sideways.
   3. The zoom lock stays at every level (minimum = maximum = the chosen scale, user-scalable=no).
   4. A small phone never gets a layout narrower than 300px: the large levels are capped there.
   5. A desktop browser ignores the tag, so it is left alone and Settings shows the browser-zoom hint instead of buttons.
   6. mobile-chat.js measures the chat height only at the resting scale; that scale is now the chosen one, not always 1.

   The inline script and the box's HTML builder are run for real, taken from the source. */
const fs = require("fs");
const path = require("path");
const root = path.join(__dirname, "..", "..");
const read = (p) => fs.readFileSync(path.join(root, p), "utf8");
const HTML = read("dashboard/index.html");
// 2026-12-13: the Settings, Mascot, Usage and Updates pages moved from console.js to console-settings.js (lazy group
// "settings"); what this test pins about them is read from both files together.
const CON = read("dashboard/console.js") + "\n" + read("dashboard/console-settings.js");
const MC = read("dashboard/mobile-chat.js");
const VI = JSON.parse(read("dashboard/i18n/vi.json"));
const EN = JSON.parse(read("dashboard/i18n/en.json"));

let fails = [];
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || extra === undefined ? "" : "  [" + extra + "]"));
  if (!cond) fails.push(name);
}

const IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1";
const ANDROID = "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 Chrome/126.0 Mobile Safari/537.36";
const DESKTOP = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36";

const metaTag = HTML.match(/<meta name="viewport" content="([^"]+)">/);
const boot = HTML.match(/<script id="textSizeBoot">([\s\S]*?)<\/script>/);
check("index.html has the viewport tag and the text size script", !!metaTag && !!boot);
const BASE = metaTag ? metaTag[1] : "";
check("the script runs after the viewport tag and before the first stylesheet (before the first paint)",
  !!boot && HTML.indexOf(boot[0]) > HTML.indexOf(metaTag[0]) && HTML.indexOf(boot[0]) < HTML.indexOf('<link rel="stylesheet"'));

// One fake browser per case. Returns the pieces a case looks at.
function open(opts) {
  const store = Object.assign({}, opts.stored);
  const meta = { content: BASE, getAttribute() { return this.content; }, setAttribute(k, v) { this.content = v; } };
  const listeners = {}, fired = [];
  const win = {
    addEventListener(ev, fn) { (listeners[ev] = listeners[ev] || []).push(fn); },
    dispatchEvent(e) { fired.push(e.type); (listeners[e.type] || []).forEach((fn) => fn(e)); return true; },
  };
  const env = {
    window: win,
    document: { querySelector: (q) => (/viewport/.test(q) ? meta : null) },
    localStorage: opts.noStorage ? { getItem() { throw new Error("blocked"); }, setItem() { throw new Error("blocked"); } }
      : { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } },
    screen: { width: opts.w, height: opts.h },
    navigator: { userAgent: opts.ua, platform: opts.platform || "", maxTouchPoints: opts.touchPoints || 0 },
    CustomEvent: function (type, init) { this.type = type; this.detail = init && init.detail; },
  };
  new Function(...Object.keys(env), boot[1])(...Object.values(env));
  return { meta, store, win, fired, listeners, TS: win.JavisTextSize };
}
const part = (content, name) => { const m = new RegExp("(?:^|,\\s*)" + name + "=([^,]+)").exec(content); return m ? m[1].trim() : null; };

if (boot) {
  // ---- 1. Medium and "nothing chosen" leave the tag alone ----
  let b = open({ ua: IPHONE, w: 390, h: 844 });
  check("nothing chosen: the level is Medium", b.TS.get() === "m" && b.TS.scale() === 1);
  check("nothing chosen: the viewport tag is exactly as written", b.meta.content === BASE, b.meta.content);
  b = open({ ua: IPHONE, w: 390, h: 844, stored: { "javis.textSize": "m" } });
  check("Medium: the viewport tag is exactly as written", b.meta.content === BASE);
  b = open({ ua: IPHONE, w: 390, h: 844, stored: { "javis.textSize": "huge" } });
  check("an unknown saved value falls back to Medium", b.TS.get() === "m" && b.meta.content === BASE);
  b = open({ ua: IPHONE, w: 390, h: 844, noStorage: true });
  check("storage blocked (private mode): Medium, no crash", b.TS.get() === "m" && b.meta.content === BASE);

  // ---- 2 and 3. A scaled level: no width, the lock stays ----
  b = open({ ua: IPHONE, w: 390, h: 844, stored: { "javis.textSize": "xl" } });
  check("Extra large on a 390 phone is 1.25", b.TS.scale() === 1.25, b.TS.scale());
  check("the scaled tag gives no width (the browser lays out at device width / scale)", part(b.meta.content, "width") === null, b.meta.content);
  check("initial, minimum and maximum scale are all the chosen one (zoom stays locked)",
    part(b.meta.content, "initial-scale") === "1.25" && part(b.meta.content, "minimum-scale") === "1.25"
    && part(b.meta.content, "maximum-scale") === "1.25" && part(b.meta.content, "user-scalable") === "no", b.meta.content);
  check("the notch and keyboard settings are kept",
    part(b.meta.content, "viewport-fit") === "cover" && part(b.meta.content, "interactive-widget") === "resizes-content");
  check("the written tag itself still locks zoom", part(BASE, "maximum-scale") === "1.0" && part(BASE, "user-scalable") === "no");
  b = open({ ua: ANDROID, w: 412, h: 915, stored: { "javis.textSize": "s" } });
  check("Small is 0.9 (Android too)", b.TS.scale() === 0.9 && part(b.meta.content, "initial-scale") === "0.9");
  b = open({ ua: ANDROID, w: 412, h: 915, stored: { "javis.textSize": "l" } });
  check("Large is 1.12", b.TS.scale() === 1.12);
  check("the four levels go up in order", ["s", "m", "l", "xl"].map((v) => b.TS.scale(v)).every((x, i, a) => i === 0 || x > a[i - 1]));

  // ---- 4. The cap on a small phone ----
  b = open({ ua: IPHONE, w: 320, h: 568, stored: { "javis.textSize": "xl" } });
  check("a 320 phone never lays out narrower than 300px", 320 / b.TS.scale() >= 299.5 && b.TS.scale() > 1, b.TS.scale());
  check("there Extra large equals Large (Settings says so)", b.TS.scale("xl") === b.TS.scale("l"));
  b = open({ ua: ANDROID, w: 780, h: 360, stored: { "javis.textSize": "xl" } });
  check("held sideways, the cap still follows the portrait width", b.TS.scale() === 1.2, b.TS.scale());
  b = open({ ua: IPHONE, w: 320, h: 568, stored: { "javis.textSize": "s" } });
  check("the cap never touches Small", b.TS.scale() === 0.9);

  // ---- 5. Desktop is left alone ----
  b = open({ ua: DESKTOP, w: 1920, h: 1080, stored: { "javis.textSize": "xl" } });
  check("desktop: not a touch device", b.TS.touch() === false);
  check("desktop: the tag is untouched and the applied scale is 1", b.meta.content === BASE && b.TS.scale() === 1);
  b = open({ ua: "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Version/17.0 Safari/605.1.15", platform: "MacIntel", touchPoints: 5,
    w: 820, h: 1180, stored: { "javis.textSize": "l" } });
  check("an iPad that calls itself a Mac still counts as touch", b.TS.touch() === true && b.TS.scale() === 1.12);

  // ---- Changing the level ----
  b = open({ ua: IPHONE, w: 390, h: 844 });
  b.TS.set("l");
  check("set: saved, applied at once, and announced", b.store["javis.textSize"] === "l" && part(b.meta.content, "initial-scale") === "1.12"
    && b.TS.scale() === 1.12 && b.fired.indexOf("javis-text-size-change") !== -1, JSON.stringify([b.store, b.meta.content, b.fired]));
  b.TS.set("m");
  check("back to Medium restores the written tag", b.meta.content === BASE && b.TS.scale() === 1);
  b.TS.set("giant");
  check("an unknown level is ignored", b.store["javis.textSize"] === "m" && b.meta.content === BASE);
  b.store["javis.textSize"] = "xl";
  (b.listeners.storage || []).forEach((fn) => fn({ key: "javis.textSize" }));
  check("another tab changed it: this tab follows", part(b.meta.content, "initial-scale") === "1.25" && b.TS.scale() === 1.25);
}

// ---- 6. The chat frame is measured at the chosen scale ----
check("mobile-chat.js accepts the chosen scale as the resting one",
  /JavisTextSize\.scale\(\)/.test(MC) && /Math\.abs\(sc - coChu\) < 0\.01/.test(MC) && /Math\.abs\(sc - 1\) < 0\.01/.test(MC));
check("it no longer requires the scale to be exactly 1", !/Math\.abs\(\(vv\.scale \|\| 1\) - 1\) < 0\.01 && vv\.height/.test(MC));

// ---- The box in Settings ----
const KEYS = ["title", "sub", "s", "m", "l", "xl", "capped", "desktop", "desktop_mac"].map((k) => "settings.textsize." + k);
check("every label is in both dictionaries", KEYS.every((k) => VI[k] && EN[k]), KEYS.filter((k) => !VI[k] || !EN[k]).join(","));
check("the four Vietnamese names", VI["settings.textsize.s"] === "Nhỏ" && VI["settings.textsize.m"] === "Vừa"
  && VI["settings.textsize.l"] === "Lớn" && VI["settings.textsize.xl"] === "Rất lớn");
const iBox = CON.indexOf('id="vpTextSizeBox"'), iSys = CON.indexOf('t("settings.grp_system")');
check("the box is the first thing on the General tab, above the System group", iBox !== -1 && iSys !== -1 && iBox < iSys
  && /<div class="settings-page">\s*<div class="settings-group ts-box" data-settings-section="general" id="vpTextSizeBox">/.test(CON));
check("the Settings page draws it through the lazy group, so start-up does not carry the box",
  /JavisNapCham\.goi\("textsize", \(\) => window\.JavisTextSizeBox\.render\(el\.querySelector\("#vpTextSizeBox"\)\)\)/.test(CON)
  && /"textsize": \[\s*"\/static\/text-size-box\.js\?v=\d+"\s*\]/.test(HTML)
  && !/<script[^>]*src="\/static\/text-size-box\.js/.test(HTML));

const BOX = require(path.join(root, "dashboard", "text-size-box.js"));
{
  const draw = (TS, mac) => BOX.html(TS, (k) => VI[k] || k, mac);
  const scales = { s: 0.9, m: 1, l: 1.12, xl: 1.25 };
  let html = draw({ levels: ["s", "m", "l", "xl"], get: () => "l", touch: () => true, scale: (v) => scales[v] });
  check("phone: four buttons, in order", (html.match(/data-text-size="/g) || []).length === 4
    && /data-text-size="s"[\s\S]*data-text-size="m"[\s\S]*data-text-size="l"[\s\S]*data-text-size="xl"/.test(html));
  check("phone: the current level is the pressed one, and only it",
    /class="seg-btn sel" data-text-size="l" aria-pressed="true"/.test(html) && (html.match(/aria-pressed="true"/g) || []).length === 1, html);
  check("phone: no leftover dictionary key on screen", !/settings\.textsize\./.test(html));
  check("phone with room: no cap note", html.indexOf(VI["settings.textsize.capped"]) === -1);
  html = draw({ levels: ["s", "m", "l", "xl"], get: () => "xl", touch: () => true, scale: (v) => (v === "s" ? 0.9 : v === "m" ? 1 : 1.067) });
  check("small phone: says that Extra large equals Large", html.indexOf(VI["settings.textsize.capped"]) !== -1);
  html = draw({ levels: ["s", "m", "l", "xl"], get: () => "m", touch: () => false, scale: () => 1 }, false);
  check("desktop: the browser-zoom hint, and no buttons that would do nothing",
    html.indexOf(VI["settings.textsize.desktop"]) !== -1 && html.indexOf("data-text-size") === -1);
  html = draw({ levels: ["s", "m", "l", "xl"], get: () => "m", touch: () => false, scale: () => 1 }, true);
  check("Mac: the hint names Cmd", html.indexOf(VI["settings.textsize.desktop_mac"]) !== -1 && /Cmd/.test(VI["settings.textsize.desktop_mac"]));
}
const BOXSRC = read("dashboard/text-size-box.js");
check("a press changes the level, and the change (or a late dictionary) redraws the box",
  /TS\.set\(b\.getAttribute\("data-text-size"\)\)/.test(BOXSRC) && /addEventListener\("javis-text-size-change"/.test(BOXSRC)
  && /addEventListener\("javis:i18n"/.test(BOXSRC));

console.log();
if (fails.length) {
  console.log("FAILED " + fails.length + ": " + fails.join(", "));
  process.exit(1);
}
console.log("OK - test_text_size: all pass");
