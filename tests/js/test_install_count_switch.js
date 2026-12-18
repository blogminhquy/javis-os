/* The daily install count switch at the bottom of the Settings page (server/install_ping.py, decided 2026-12-14).

       node tests/js/test_install_count_switch.js

   Pins: the switch sits at the very bottom of the General tab, next to the version; it reflects the setting (missing
   key = on); its explanation is behind a closed (i); a tap saves `install_ping` through the Settings route (section
   "general") and a failed save puts the switch back. */
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const ROOT = path.join(__dirname, "..", "..");
const read = (p) => fs.readFileSync(path.join(ROOT, p), "utf8");
let fails = 0;
const check = (name, ok, detail) => { console.log((ok ? "ok   " : "FAIL ") + name + (ok || detail === undefined ? "" : "  " + JSON.stringify(detail))); if (!ok) fails++; };

const src = read("dashboard/console-settings.js");
function fn(name) {
  const start = src.search(new RegExp("\\n  (?:async )?function " + name + "\\("));
  if (start < 0) throw new Error("missing " + name);
  return src.slice(start, src.indexOf("\n  }\n", start) + 4);
}

// ---- where it is drawn ----
const page = src.slice(src.indexOf("  async function renderSettings(el"), src.indexOf("  window.JavisConsoleSettings ="));
const markup = page.slice(page.indexOf("el.innerHTML = `<div class=\"settings-page\">"));
const footAt = markup.indexOf("${installCountFoot(s)}");
check("the switch is drawn by the General Settings page", footAt > 0);
check("it is the last thing on the page (after the start-with-the-computer group)",
  footAt > markup.indexOf('id="setAutoStartSec"') && footAt > markup.indexOf("setAutoStatus")
  && markup.slice(footAt).replace("${installCountFoot(s)}", "").trim().startsWith("</div>`;"));
check("the page wires the switch after drawing", /wireInstallCount\(el\);\n  \}/.test(page));

// ---- drawing ----
const calls = [];
const ctx = {
  t: (k) => "[" + k + "]",
  esc: (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]),
  infoBtn: () => '<button type="button" class="info-i" aria-expanded="false"></button>',
  infoBody: (h) => '<div class="info-body" hidden>' + h + "</div>",
  document: { getElementById: (id) => (id === "javis-fresh" ? { textContent: '{"version":"0.758.0"}' } : null) },
  K: { setSettings: (v) => calls.push(["setSettings", v]) },
  saveResult: { ok: true },
  saveSetting: async (section, data) => { calls.push(["save", section, data]); return ctx.saveResult; },
  toast: (msg, err) => calls.push(["toast", msg, !!err]),
};
vm.createContext(ctx);
vm.runInContext(fn("appVersion") + fn("installCountFoot") + fn("wireInstallCount")
  + "\nglobalThis.foot = installCountFoot; globalThis.wire = wireInstallCount;", ctx);

const on = ctx.foot({});
const off = ctx.foot({ install_ping: false });
check("missing key draws the switch on", /role="switch" aria-checked="true"/.test(on));
check("install_ping false draws it off", /role="switch" aria-checked="false"/.test(off));
check("the label is the i18n key, the switch is named by it",
  on.includes("[settings.install_count]") && /aria-labelledby="setInstallCountLbl"/.test(on) && /id="setInstallCountLbl"/.test(on));
check("the explanation is behind a closed (i)", on.includes('class="info-i"')
  && on.includes('<div class="info-body" hidden>[settings.install_count_info]</div>'));
check("the version sits next to it", on.includes("Javis OS v0.758.0"));
check("it belongs to the General tab only", /class="settings-foot" data-settings-section="general"/.test(on));
check("no Vietnamese typed into the code (strings go through i18n)", !/[ăâđêôơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]/i.test(fn("installCountFoot")));

// ---- tapping ----
function fakeSwitch(checked) {
  const attrs = { "aria-checked": String(checked) };
  return { attrs, disabled: false, getAttribute: (k) => attrs[k], setAttribute: (k, v) => { attrs[k] = String(v); }, onclick: null };
}
(async () => {
  let sw = fakeSwitch(true);
  ctx.wire({ querySelector: (q) => (q === "#setInstallCount" ? sw : null) });
  await sw.onclick();
  check("a tap on an on switch saves install_ping false in section general",
    JSON.stringify(calls.find((c) => c[0] === "save")) === JSON.stringify(["save", "general", { install_ping: false }]), calls);
  check("the switch shows off and is usable again", sw.attrs["aria-checked"] === "false" && sw.disabled === false);
  check("the kept copy of the settings is dropped after a save", calls.some((c) => c[0] === "setSettings" && c[1] === null));

  calls.length = 0;
  ctx.saveResult = { ok: false, error: "nope" };
  sw = fakeSwitch(false);
  ctx.wire({ querySelector: () => sw });
  await sw.onclick();
  check("a tap on an off switch asks to turn it on", JSON.stringify(calls[0]) === JSON.stringify(["save", "general", { install_ping: true }]));
  check("a failed save puts the switch back and says so", sw.attrs["aria-checked"] === "false"
    && calls.some((c) => c[0] === "toast" && c[1] === "nope" && c[2] === true));

  // ---- sizes ----
  const css = read("dashboard/console.css");
  const block = css.slice(css.indexOf(".settings-foot {"), css.indexOf(".ic-sw:disabled"));
  check("label 17px, version 16px, nothing smaller", /\.settings-foot-lbl \{[^}]*font-size: 17px/.test(block)
    && /\.settings-foot-ver \{[^}]*font-size: 16px/.test(block)
    && (block.match(/font-size: (\d+)px/g) || []).every((m) => +m.match(/\d+/)[0] >= 16));
  check("the switch is a 48px target", /\.ic-sw \{[^}]*height: 48px/.test(block) && /\.settings-foot-row \{[^}]*min-height: 48px/.test(block));

  console.log(fails ? "\nFAILED (" + fails + ")" : "\nALL PASS");
  process.exit(fails ? 1 : 0);
})();
