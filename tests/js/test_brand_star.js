/* A pack's star (server/brand_look.py, window.JAVIS_BRAND_STAR): Javis Business turns the default mascot yellow.

       node tests/js/test_brand_star.js

   Loads the real pet.js on a fake DOM, with and without the pack's colours, in both themes:
   - no pack: the orange star and the mascot's face in the menu, exactly as before;
   - with one: the untouched default mascot takes the pack's colours, and the menu keeps the logo picture (/brand-logo,
     which the server answers with the pack's logo);
   - a mascot the owner changed (another shape, colour or an own picture) keeps its look and its face in the menu;
   - colleagues' portraits never change: an "orange" one stays orange. */
const fs = require("fs");
const path = require("path");

const SOURCE = fs.readFileSync(path.resolve(__dirname, "../../dashboard/pet.js"), "utf8");
const STAR = { sun: ["#FBB03B", "#FFD595"], moon: ["#FBBB4F", "#FFD9A0"] };
const ORANGE = { sun: "#FD6100", moon: "#F76F1C" };
const LOGO = '<img src="/brand-logo?v=1">';
const fails = [];
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (cond || extra === undefined ? "" : "  [" + extra + "]"));
  if (!cond) fails.push(name);
}

function node(html) {
  const classes = new Set();
  const kids = {};
  return {
    innerHTML: html || "", dataset: {}, props: {}, attrs: {}, hidden: false,
    classList: { add: (c) => classes.add(c), remove: (c) => classes.delete(c), contains: (c) => classes.has(c), toggle() {} },
    get style() { const props = this.props; return { setProperty(k, v) { props[k] = v; } }; },
    setAttribute(k, v) { this.attrs[k] = String(v); }, getAttribute(k) { return this.attrs[k] || null; },
    addEventListener() {}, appendChild() {}, getBoundingClientRect: () => ({ left: 0, top: 0, width: 72, height: 72 }),
    querySelector(s) { return kids[s] || (kids[s] = node()); }, querySelectorAll: () => [],
  };
}

/** pet.js with the saved mascot `cfg` on a page in `light` or dark. */
function load(cfg, star, light) {
  const mark = node(LOGO);
  const made = [];
  const win = {
    matchMedia: () => ({ matches: false, addEventListener() {} }), addEventListener() {}, dispatchEvent() {},
    innerWidth: 1280, innerHeight: 800, javisTheme: { isLight: () => light },
  };
  if (star) win.JAVIS_BRAND_STAR = star;
  const doc = {
    documentElement: { dataset: {}, getAttribute: () => null, classList: { contains: () => false } }, hidden: false,
    readyState: "complete", addEventListener() {}, head: { querySelector: () => null, querySelectorAll: () => [], appendChild() {} },
    querySelectorAll: (s) => (s.indexOf(".brand-mark") >= 0 ? [mark] : []), querySelector: () => null,
    getElementById: () => null, createElement: () => { const n = node(); made.push(n); return n; }, createElementNS: () => node(), body: node(),
  };
  global.CustomEvent = function () {};
  new Function("window", "document", "localStorage", "navigator", "matchMedia", "requestAnimationFrame",
    "cancelAnimationFrame", "getComputedStyle", "fetch", "setTimeout", "setInterval", SOURCE)(
    win, doc, { getItem: () => null, setItem() {} }, { userAgent: "node" }, win.matchMedia, () => 0, () => {},
    () => ({ getPropertyValue: () => "" }), () => new Promise(() => {}), () => 0, () => 0);
  win.JavisPet.hydrate(cfg);
  const pet = made.find((n) => n.props["--pet-face"]);
  return { mark, face: pet && pet.props["--pet-face"], ring: pet && pet.props["--pet-ring"], pet: win.JavisPet };
}

for (const [theme, light] of [["sun", true], ["moon", false]]) {
  const plain = load({}, null, light);
  check(theme + ": no pack, the mascot is orange", plain.face === ORANGE[theme], plain.face);
  check(theme + ": no pack, its face stands in the menu", plain.mark.innerHTML.indexOf("<svg") === 0 && plain.mark.innerHTML.indexOf(ORANGE[theme]) > 0);

  const gold = load({}, STAR, light);
  check(theme + ": with a pack, the default mascot takes its colours", gold.face === STAR[theme][0] && gold.ring === STAR[theme][1], gold.face);
  check(theme + ": and the menu keeps the logo picture", gold.mark.innerHTML === LOGO && !gold.mark.classList.contains("brand-pet"));
  check(theme + ": an orange colleague stays orange", gold.pet.previewSvg("star", "cam").indexOf(ORANGE[theme]) > 0);

  for (const own of [{ palette: "jade" }, { shape: "circle" }, { palette: "custom", color: "#112233" }, { image: "0123456789abcdef0123.webp" }]) {
    const a = load(own, STAR, light), b = load(own, null, light), name = JSON.stringify(own);
    check(theme + ": a mascot the owner changed keeps its look " + name, a.face === b.face && a.face !== STAR[theme][0], a.face);
    check(theme + ": and its face in the menu " + name, a.mark.innerHTML.indexOf("<svg") === 0);
  }
}

// The bigger default eyes (2026-12-31): a mascot saved before them, still the default star at the default eye size, gets
// them once; whoever changed the star or the eyes keeps what they chose, and so does whoever picks the old size again.
const eyes = (cfg) => load(cfg, null, false).pet.get().eyeSize;
const old = { shape: "star", palette: "cam", eye: "den", eyeSize: 1, size: 96 };
check("a new mascot has the big eyes", eyes({}) === 1.5);
check("the old default star gets them, its size stays", eyes(old) === 1.5 && load(old, null, false).pet.get().size === 96);
check("an old choice of another eye size stays", eyes({ ...old, eyeSize: 1.2 }) === 1.2 && eyes({ ...old, eyeSize: 0.8 }) === 0.8);
check("another shape or colour keeps its eyes", eyes({ ...old, palette: "jade" }) === 1 && eyes({ ...old, shape: "circle" }) === 1);
check("the old size, chosen since, stays", eyes({ ...old, look: 2 }) === 1);
const chosen = load(old, null, false).pet;
chosen.setCfg({ eyeSize: 1 });
check("and is saved with the mark that keeps it", chosen.get().eyeSize === 1 && chosen.get().look === 2);

if (fails.length) { console.log("\nFAIL: " + fails.length, fails); process.exit(1); }
console.log("\nALL OK");
