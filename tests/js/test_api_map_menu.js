// The API map block in a custom API connection's account menu: load dashboard/api-map-menu.js and call it.
//
//     node tests/js/test_api_map_menu.js
//
// A connection made with the "Custom API (API key)" card has an API map (server/api_map.py). Its account menu shows how
// many endpoints the map holds, which host the key goes to, the key format the docs suggest, and a refresh button.
// Like test_kho_cai_dat.js, this loads the real module in a minimal fake DOM and clicks the real button, because a
// source scan cannot see a ReferenceError thrown on the first click.
const fs = require("fs");
const path = require("path");

const ROOT = path.resolve(__dirname, "..", "..");
const fails = [];
function check(name, cond, extra) {
  console.log((cond ? "ok   " : "FAIL ") + name + (!cond && extra !== undefined ? "  [" + extra + "]" : ""));
  if (!cond) fails.push(name);
}

function el() {
  return { innerHTML: "", textContent: "", disabled: false, onclick: null };
}

function modalWith(nodes) {
  return { querySelector: (sel) => nodes[sel] || null };
}

const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const win = {
  t: (k, v) => k + (v ? JSON.stringify(v) : ""),
  ic: (name) => "<i data-ic=\"" + name + "\"></i>",
};

const STATUS = { ok: true, exists: true, operations: 4, verified: 1, kind: "openapi3", host: "api.shop<b>.example",
                 auth_style: "X-API-Key: {key}", auth_applied: false, auth_owner: false };
const fetched = [];
function fakeFetch(url) {
  fetched.push(url);
  return Promise.resolve({ json: () => Promise.resolve(STATUS) });
}

let loadError = null;
try {
  const SRC = fs.readFileSync(path.join(ROOT, "dashboard", "api-map-menu.js"), "utf8");
  new Function("window", "document", "fetch", SRC)(win, {}, fakeFetch);
} catch (e) {
  loadError = e;
}
check("api-map-menu.js loads without throwing", !loadError, loadError && loadError.message);
const M = win.JavisApiMap;
check("it exposes window.JavisApiMap with html and wire", M && typeof M.html === "function"
      && typeof M.wire === "function");

async function main() {
  if (!M) return;
  const gw = M.html({ id: "http-api", api_gateway: true });
  check("a custom API card gets a refresh button", gw.includes('data-m="apimap"'), gw);
  check("and a status line", gw.includes('id="cmMap"'), gw);
  check("the explanation sits behind an (i)", gw.includes("cs.api_map_info"), gw);
  check("any other card gets nothing", M.html({ id: "pancake-pos" }) === "" && M.html(null) === "");

  const box = el(), note = el(), btn = el();
  const posted = [];
  const deps = {
    esc, ic: win.ic, WARN_ICON: "!",
    postJson: (url, body) => { posted.push([url, body]); return Promise.resolve(Object.assign({}, STATUS, { operations: 9 })); },
  };
  M.wire(modalWith({ "#cmMap": box, "#cmNote": note, '[data-m="apimap"]': btn }), { id: "gw 1" }, deps);
  await new Promise((r) => setTimeout(r, 0));
  await new Promise((r) => setTimeout(r, 0));
  check("opening the menu asks for the map status of this connection",
        fetched.some((u) => u === "/connect/api-map?id=gw%201"), fetched.join(","));
  check("the status line shows the endpoint count", box.innerHTML.includes("cs.api_map_count"), box.innerHTML);
  check("and the host the key goes to, escaped", box.innerHTML.includes("cs.api_map_key_to")
        && !box.innerHTML.includes("<b>"), box.innerHTML);
  check("a format the docs suggest but that is not applied shows as a hint",
        box.innerHTML.includes("cs.api_map_auth_hint"), box.innerHTML);
  check("the refresh button is wired", typeof btn.onclick === "function");
  if (typeof btn.onclick === "function") await btn.onclick();
  check("clicking it posts a refresh for this connection",
        posted.length === 1 && posted[0][0] === "/connect/api-map/refresh" && posted[0][1].id === "gw 1",
        JSON.stringify(posted));
  // The whole line goes through esc(), as console.js does with every t() result, so the test's JSON quotes come out
  // escaped too.
  check("then shows the new count", box.innerHTML.includes("&quot;n&quot;:9"), box.innerHTML);

  deps.postJson = () => Promise.resolve({ ok: false, error: "No <OpenAPI> found" });
  await btn.onclick();
  check("a failed refresh says why in the note, escaped", note.innerHTML.includes("!")
        && note.innerHTML.includes("&lt;OpenAPI&gt;"), note.innerHTML);
  check("and the button works again", btn.disabled === false);

  const box2 = el();
  STATUS.exists = false;
  STATUS.operations = 0;
  M.wire(modalWith({ "#cmMap": box2, "#cmNote": el(), '[data-m="apimap"]': el() }), { id: "gw2" }, deps);
  await new Promise((r) => setTimeout(r, 0));
  await new Promise((r) => setTimeout(r, 0));
  check("no map yet says so", box2.innerHTML.includes("cs.api_map_none"), box2.innerHTML);

  STATUS.exists = true;
  STATUS.auth_applied = true;
  const box3 = el();
  M.wire(modalWith({ "#cmMap": box3, "#cmNote": el(), '[data-m="apimap"]': el() }), { id: "gw3" }, deps);
  await new Promise((r) => setTimeout(r, 0));
  await new Promise((r) => setTimeout(r, 0));
  check("an applied format shows as the key format", box3.innerHTML.includes("cs.api_map_auth{")
        && !box3.innerHTML.includes("cs.api_map_auth_hint"), box3.innerHTML);

  STATUS.auth_owner = true;
  const box4 = el();
  M.wire(modalWith({ "#cmMap": box4, "#cmNote": el(), '[data-m="apimap"]': el() }), { id: "gw4" }, deps);
  await new Promise((r) => setTimeout(r, 0));
  await new Promise((r) => setTimeout(r, 0));
  check("when the owner set the key format, no suggestion is shown", !box4.innerHTML.includes("X-API-Key")
        && !box4.innerHTML.includes("cs.api_map_auth{") && !box4.innerHTML.includes("cs.api_map_auth_hint"),
        box4.innerHTML);
  check("the line says the owner set the key format, without its value",
        box4.innerHTML.includes("cs.api_map_auth_owner"), box4.innerHTML);

  // No key format could be inferred: the card says why, in the owner's language (the server sends a code).
  for (const [reason, key] of [["pack", "cs.api_map_auth_pack"], ["several", "cs.api_map_auth_several"],
    ["unsupported", "cs.api_map_auth_unsupported"]]) {
    Object.assign(STATUS, { auth_owner: false, auth_style: "", auth_applied: false, auth_reason: reason,
                            auth_note: "english note for the model" });
    const box5 = el();
    M.wire(modalWith({ "#cmMap": box5, "#cmNote": el(), '[data-m="apimap"]': el() }), { id: "gw5" }, deps);
    await new Promise((r) => setTimeout(r, 0));
    await new Promise((r) => setTimeout(r, 0));
    check("no inferred format: the card says why (" + reason + ")", box5.innerHTML.includes(key)
          && !box5.innerHTML.includes("english note"), box5.innerHTML);
  }

  for (const lang of ["vi", "en"]) {
    const dict = JSON.parse(fs.readFileSync(path.join(ROOT, "dashboard", "i18n", lang + ".json"), "utf8"));
    for (const k of ["cs.api_map_none", "cs.api_map_count", "cs.api_map_key_to", "cs.api_map_auth",
      "cs.api_map_auth_hint", "cs.api_map_refresh", "cs.api_map_refreshing", "cs.api_map_info",
      "cs.api_map_auth_pack", "cs.api_map_auth_several", "cs.api_map_auth_unsupported"]) {
      check(lang + ".json has " + k, typeof dict[k] === "string" && dict[k].length > 0);
    }
  }
  const html = fs.readFileSync(path.join(ROOT, "dashboard", "index.html"), "utf8");
  // Only the Apps page uses it, so it loads with that page's lazy group "packs" (the page waits for the group
  // before drawing, see tests/js/test_startup_bundle_single_page.js), not as a start-up <script>.
  const lazy = JSON.parse((html.match(/<script id="javis-lazy" type="application\/json">([\s\S]*?)<\/script>/) || [])[1]
    || "{}");
  check("the module loads with the Apps page's lazy group",
        (lazy.packs || []).some((u) => u.split("?")[0] === "/static/api-map-menu.js"), JSON.stringify(lazy.packs));
  check("and not at start-up", !/<script (?:defer )?src="\/static\/api-map-menu\.js/.test(html));
  const cjs = fs.readFileSync(path.join(ROOT, "dashboard", "console.js"), "utf8");
  // 2026-12-14: the Models page moved from console.js to console-models.js and the Apps page to console-apps.js (lazy groups "models" and "apps").
  const apps = fs.readFileSync(path.join(ROOT, "dashboard", "console-apps.js"), "utf8");
  check("the account menu uses it", apps.includes("JavisApiMap.html(") && apps.includes("JavisApiMap.wire("));
  check("the Apps page waits for that group", /mcp: \["packs", "apps"\]/.test(cjs));
}

main().then(() => {
  if (fails.length) {
    console.log("\n" + fails.length + " failed");
    process.exit(1);
  }
  console.log("\nall passed");
}, (e) => {
  console.log("FAIL threw: " + (e && e.stack || e));
  process.exit(1);
});
