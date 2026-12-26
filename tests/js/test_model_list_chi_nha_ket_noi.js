/* The chat composer's model picker lists connected providers only (0.350.0).
 * docs/dev/2026-10-model-routing-spec.md 2.6: the owner asked to hide every provider that still needs a login or key.
 * The agent settings picker also opts in, including during search.
 */
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const ROOT = path.resolve(__dirname, "..", "..");
let hong = 0;
function check(name, cond) { console.log((cond ? "ok   " : "FAIL ") + name); if (!cond) hong++; }

const sandbox = {
  window: { t: (k) => "T:" + k, ic: (n) => '<i data-ic="' + n + '"></i>' },
  fetch: async () => ({ json: async () => ({ models: ["m1", "m2"] }) }),
  console, Date, Promise, setTimeout,
};
sandbox.globalThis = sandbox;
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(path.join(ROOT, "dashboard", "model-list.js"), "utf8"), sandbox);
const ML = sandbox.window.JavisModelList;
const PROVS = [
  { id: "a", label: "Connected A", configured: true },
  { id: "b", label: "Locked B", configured: false },
];

(async () => {
  let h = await ML.render({ providers: PROVS, expanded: "a", connectedOnly: true });
  check("connectedOnly: locked provider is not listed", !h.includes("Locked B") && !h.includes('data-goto="models"'));
  check("connectedOnly: connected provider still listed with its models", h.includes("Connected A") && h.includes('data-model="m1"'));
  h = await ML.render({ providers: PROVS, expanded: "", filter: "locked", connectedOnly: true });
  check("connectedOnly: searching a locked provider's name finds nothing", !h.includes("Locked B"));
  h = await ML.render({ providers: PROVS, expanded: "a" });
  check("default (without connectedOnly): locked provider still shown with its way out", h.includes("Locked B") && h.includes('data-goto="models"'));
  const picker = fs.readFileSync(path.join(ROOT, "dashboard", "model-picker.js"), "utf8");
  check("the chat composer asks for connected providers only", /connectedOnly:\s*true/.test(picker));
  // Exercise the editor's actual open and search handlers with the shared renderer.
  const studio = fs.readFileSync(path.join(ROOT, "dashboard", "studio.js"), "utf8");
  const btn = {}, doc = { activeElement: null };
  let search;
  const pop = {
    hidden: true,
    set innerHTML(html) {
      this.html = html;
      search = { value: "", focus() { doc.activeElement = this; } };
    },
  };
  const box = { querySelector: id => id === "#agModelPop" ? pop : id === "#agModelBtn" ? btn : search };
  sandbox.window.matchMedia = () => ({ matches: true });
  Object.assign(sandbox, { box, document: doc, provs: PROVS, mMo: "a", mLoc: "", mProv: "", mModel: "",
    ic: () => "", esc: x => x, t: x => x });
  vm.runInContext(studio.slice(studio.indexOf('const mPop = box.querySelector("#agModelPop")'),
    studio.indexOf("if (mPop) mPop.onclick")), sandbox);
  await btn.onclick();
  check("touch open leaves search unfocused", doc.activeElement !== search);
  check("agent lists connected models and default only", pop.html.includes('data-model="m1"')
    && pop.html.includes("studio.model_default") && !pop.html.includes("Locked B"));
  search.focus();
  search.value = "locked";
  search.oninput();
  await new Promise(resolve => setImmediate(resolve));
  check("agent search keeps focus while typing", doc.activeElement === search);
  check("agent search hides locked matches", !pop.html.includes("Locked B") && pop.html.includes("mpick.no_match"));
  if (hong) { console.log("\nTHAT BAI " + hong); process.exit(1); }
  console.log("\nOK - test_model_list_chi_nha_ket_noi");
})();
