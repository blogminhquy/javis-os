/* Models page usage order (0.351.0, docs/dev/2026-10-model-routing-spec.md 2.1-2.4).

       node tests/js/test_models_order.js

   The pure part of dashboard/models-order.js (moving a card), the popup of a card (models-panel.js), and the wiring in console-models.js that the
   owner settled on the approved mockup: only signed-in cards stand in the order, the top one is MAIN, each card carries
   its own model and Effort chips, API keys are a numbered list, the background model sits under the order with its
   own Effort chip, and the providers still to connect wait behind one button. */
const fs = require("fs");
const path = require("path");
const ROOT = path.join(__dirname, "..", "..");
const D = (f) => fs.readFileSync(path.join(ROOT, "dashboard", f), "utf8");
const MO = require(path.join(ROOT, "dashboard", "models-order.js"));
// 2026-12-14: the Models page moved from console.js to console-models.js and the Apps page to console-apps.js (lazy groups "models" and "apps").
const JS = D("console-models.js");
const MP = require(path.join(ROOT, "dashboard", "models-panel.js"));
const MPS = D("models-panel.js");
// The sheets and the markup of a row are shared with a person's own Models page since 2026-12-27 (member-models.js).
const SHEETS = MPS.slice(MPS.indexOf("function sheets(el)"));
const PCSS = D("models-panel.css");
const HTML = D("index.html");
const VI = JSON.parse(D(path.join("i18n", "vi.json")));
const EN = JSON.parse(D(path.join("i18n", "en.json")));
const fails = [];
const check = (name, cond, them) => {
  console.log((cond ? "ok   " : "FAIL ") + name + (!cond && them ? "  [" + them + "]" : ""));
  if (!cond) fails.push(name);
};
const eq = (a, b) => JSON.stringify(a) === JSON.stringify(b);

// ---- 1. pure parts ----
const L = ["claude", "codex", "groq", "agy"];
check("drag the last card to the top makes it MAIN", eq(MO.move(L, 3, 0), ["agy", "claude", "codex", "groq"]));
check("drag MAIN below the next card", eq(MO.move(L, 0, 1), ["codex", "claude", "groq", "agy"]));
check("drag to the end", eq(MO.move(L, 0, 3), ["codex", "groq", "agy", "claude"]));
check("a drop on the same place changes nothing", eq(MO.move(L, 2, 2), L));
check("the list given is never changed in place", eq(L, ["claude", "codex", "groq", "agy"]));
check("a move from outside the list changes nothing", eq(MO.move(L, 9, 0), L) && eq(MO.move(L, -1, 0), L));
check("an account moves up one place", eq(MO.move(["a", "b", "c"], 2, 1), ["a", "c", "b"]));
check("an account moves down one place", eq(MO.move(["a", "b", "c"], 0, 1), ["b", "a", "c"]));

// ---- 2. console-models.js wiring ----
const i = JS.indexOf("async function renderModelsCloudTab(el)");
const CL = JS.slice(i, JS.indexOf("\n  async function", i + 10));
const B = JS.slice(JS.indexOf("function bindOrderCards(el, c)"), JS.indexOf("async function refreshClaudeCard"));
check("found the cloud tab and its bindings", i > 0 && B.length > 1000);
check("the order comes from the server's routing view", /const R = m\.routing \|\| \{\};/.test(CL));
check("a Claude card the CLI says is signed out leaves the order", /claudeOut/.test(CL) && /id === "anthropic-cli" && claudeOut/.test(CL));
check("the top card is MAIN, the others are numbered fallbacks", /ord\.idx === 0[\s\S]{0,80}MAIN/.test(CL) && /models\.ord_backup/.test(CL));
check("a fallback chat runs on right now is marked in use", /R\.chat_in_use === p\.id/.test(CL) && /models\.ord_live/.test(CL));
check("each card has a model chip and an Effort chip", /data-ordpop="model"/.test(CL) && /data-ordpop="eff"/.test(CL));
// 2026-12-27: two small arrows on each card and on each row of accounts, in place of the Swap button and the grip.
check("a card has an up and a down arrow, off at the ends, none when it stands alone",
  /const arrows = \(key, id, name, i, n\) => n < 2 \? ""/.test(MPS) && /const off = d < 0 \? i === 0 : i === n - 1;/.test(MPS)
  && /\$\{arrows\("prov", p\.id, cardName\(p\), ord\.idx, connList\.length\)\}/.test(CL) && !/swapRow|ord-grip/.test(JS));
check("an arrow names what it moves for a screen reader", /models\.mv_up/.test(MPS) && /models\.mv_down/.test(MPS)
  && /\{ten\}/.test(VI["models.mv_up"]) && /\{ten\}/.test(EN["models.mv_down"]));
check("API cards with several keys get the key list", /isKey \? acctList\(p\)/.test(CL) && /isKey = multiKey\.indexOf\(p\.id\) >= 0/.test(CL));
check("unconnected providers hide behind one button", /id="ordMore"/.test(CL) && /id="ordOff" \$\{showOff \? "" : "hidden"\}/.test(CL));
// 0.406.0 (owner, 2026-10-29): a first visit with nothing signed in opens on the connect list, at the top.
check("nothing signed in: the connect list comes first and open, until the owner folds or opens it",
  /const showOff = ui\.set \? ui\.showOff : !connList\.length;/.test(CL) && /el\.innerHTML = `<div class="ord-page">\s*\$\{connList\.length \? "" : moreHtml\}/.test(CL) &&
  /\$\{connList\.length \? moreHtml : ""\}<\/div>/.test(CL) && /el\._ordUi\.set = true;/.test(B));
// 0.406.0 (owner, 2026-10-29: "Off and Change model are misaligned"): the button matches the Effort chip, and a
// section title keeps its (i) next to the name on a phone instead of a squeezed second column.
check("Change model has the Effort chip's height and no top margin", /\.aux-card \.aux-now-act \.gcard-btn \{ margin-top: 0; min-height: 36px;/.test(D("console.css")));
check("section titles wrap; on a phone the (i) follows the name and the sub-label takes its own line",
  /flex-wrap: wrap; row-gap: 2px;/.test(D("console.css")) && /\.cview-section h3 > \.info-i \{ order: 1; margin-left: 0; \}/.test(D("console.css")) &&
  /\.cview-section h3 > span \{ order: 2; flex-basis: 100%; \}/.test(D("console.css")));
check("nothing signed in: no empty order section, the note sits above the list", /\$\{connList\.length \? `<div class="cview-section">\s*<h3>◆ \$\{esc\(t\("models\.h_order"\)\)\}/.test(CL) &&
  CL.indexOf('esc(t("models.ord_empty"))') < CL.indexOf('id="ordMore"'));
check("the background card sits under the order", CL.indexOf("models.h_order") < CL.indexOf("models.h_aux"));
check("the background card has its own Effort chip", /data-p="__bg"[\s\S]{0,200}effChip\("__bg", bgCfg\.reasoning\)/.test(CL)
  && /data-ordpop="eff"/.test(CL));
check("no 'back to MAIN' button on the background card", !/auxReset/.test(CL));
check("the old Main Model box and the global effort row are gone", !/id="mdChange"/.test(CL) && !/data-reason=/.test(CL));
check("the background notice says which card runs while the model rests", /bgUse\.step !== "background"/.test(CL) && /models\.bg_using/.test(CL));

check("an arrow and a drop go through one mover, which saves the whole order",
  /if \(key === "prov"\) return save\(\{ order: MO\.move\(c\.order, from, to\) \}\);/.test(B)
  && /MO\.bindDrag\(el, \{ onDrop: moveItem \}\)/.test(B) && /moveItem\(key, i, i \+ d\);/.test(B));
check("every arrow waits for the redraw, then the focus goes back to the one pressed",
  /querySelectorAll\("\[data-mv\]"\)\.forEach\(x => \{ x\.disabled = true; \}\)/.test(B) && /el\._ordUi\.refocus = /.test(B) && /refocus/.test(MPS));
check("a card's model saves to its profile", /save\(\{ profile: \{ provider: pid, model: mid \} \}\)/.test(B));
check("a card's effort saves to its profile, the background's to auxiliary",
  /\{ auxiliary: \{ reasoning: v \} \}/.test(B) && /\{ profile: \{ provider: pid, reasoning: v \} \}/.test(B));
check("keys save as one list (order, on/off, new key)", /save\(\{ accounts: \{ provider: pid, items: list, removed: removed \|\| \[\] \} \}\)/.test(B));
check("removing a plan account names it, a stale page never drops one (0.355.0)",
  /const gone = l\.splice\(i, 1\)\[0\];\s*saveAcc\(pid, l, \[gone\.id\]\);/.test(B));
check("removing the last key warns that the provider leaves the order", /models\.acct_rm_last_q/.test(B));
check("the background picker lists signed-in providers only", /openModelPicker\(c\.connList,/.test(B) && /connectedOnly: true/.test(B));
check("the background picker is the composer-style list in a sheet on every screen",
  /if \(!window\.JavisModelList\) \{/.test(B) && /JavisModelList\.render\(o\)/.test(B) && !/matchMedia\("\(max-width: 600px\)"\)\.matches \|\| !window\.JavisModelList/.test(B));
check("Escape and a tap outside close the popover", /e\.key === "Escape"/.test(SHEETS) && /closest\("\.ord-chips"\)/.test(B));

// ---- 2b. pickers (0.352.0 on a phone; owner 05/11/2026: "pull up, not drop down" on every screen) ----
const SH = SHEETS.slice(SHEETS.indexOf("const shell = "), SHEETS.indexOf("el._ordClose = closePop;"));
check("every picker is a pull-up sheet, on a computer too: no popover branch left",
  /ord-sheet-back/.test(SH) && /ord-sheet-x/.test(SH) && !/phone\(\)/.test(SH) && !/MO\.place/.test(B) && !/sh\.sheet \?/.test(B));
check("the keyboard waits until the search box is tapped on a phone", /if \(!phone\(\)\) inp\.focus\(\);/.test(SHEETS) && !/\n\s*inp\.focus\(\);\n\s*\}\);/.test(SHEETS));
check("the sheet closes on its own button, the backdrop and Escape",
  /\.ord-sheet-x"\)\.onclick = \(\) => closePop\(\)/.test(SHEETS) && /back\.onclick = \(\) => closePop\(\)/.test(SHEETS)
  && /closest\("\.ord-chips, \.ord-pop, \.ord-sheet-back"\)/.test(SHEETS));
check("model list: Default first, the model in use next, the rest A-Z",
  /\[""\]\.concat\(now \? \[now\] : \[\]\)/.test(SHEETS) && /sort\(\(a, b\) => a\.localeCompare\(b\)\)/.test(SHEETS));
// 2026-12-27 (approved design, 21/12): the badges are the second line of the short card on every screen.
check("MAIN / Fallback / IN USE / BACKGROUND badges sit under the card's name", /const ordCard = [\s\S]*?\$\{ordBadges\(p, ord\)\}/.test(CL)
  && /class="ord-badges-m"/.test(CL) && /models\.badge_bg/.test(CL) && !/\.ord-badges-m \{ display: none; \}/.test(D("console.css") + PCSS));

check("a computer gets a narrower sheet centered at the bottom", /@media \(min-width: 601px\) \{\s*\.ord-sheet \{ left: 50%;/.test(D("console.css")));
// 05/11/2026: an account's ⋯ opens a sheet in the Tasks page's style instead of unfolding buttons inside the card.
check("a key's or an account's ⋯ opens a sheet, nothing unfolds inside the card",
  !/class="ord-menu"/.test(CL) && !/class="ord-addbox" data-acct-box/.test(CL) && /data-acct-menu/.test(CL)
  && (B.match(/menuSheet\(btn, name, \[/g) || []).length === 2 && /\.ord-mi \{/.test(D("console.css")));
check("a new key, a new name and a replacement key are typed inside a sheet",
  /const addKeySheet = /.test(B) && /models\.acct_rename/.test(B) && /formSheet\(btn,\s*t\("models\.acct_rekey"\)/.test(B));
check("remove and Disconnect ask in a sheet, not the browser's confirm box",
  /const confirmSheet = /.test(SHEETS) && !/window\.confirm/.test(B.slice(0, B.indexOf("async function disconnectCard"))) && /disconnectCard\(el, pid, btn, p\.label, true\)/.test(B));
// ---- 2e. approved design (owner 05/11/2026): logos, the button row, background work, Fast mode, the connect sheet ----
check("each card shows its provider's own logo (provider-logos.js, loaded before console.js)",
  /const logoTile = /.test(CL) && /JavisProviderLogos/.test(CL)
  && HTML.indexOf("/static/provider-logos.js") > 0 && HTML.indexOf("/static/provider-logos.js") < HTML.indexOf("/static/console.js"));
// ---- 2f. the short card and its popup (2026-12-27, design approved on 21/12) ----
const CARD = CL.slice(CL.indexOf("const ordCard = "), CL.indexOf("// The popup of a card, top to bottom"));
const PANEL = CL.slice(CL.indexOf("const ordPanel = "), CL.indexOf("const bgName = "));
check("the short card holds no setting: only the logo, the name, one state line, the arrows, the badges and one alert",
  CARD.length > 300 && /ord-open/.test(CARD) && /data-ord-st/.test(CARD) && /data-ord-alert/.test(CARD)
  && !/ordChips|acctRow|data-disccard|data-addacc|data-addkey|details/.test(CARD));
check("the popup holds the rest: background work, model, accounts or keys, sign-in, version, Disconnect last",
  ['sec("bg"', 'sec("model"', "${accSec}", 'sec("login"', "updFold(", "data-disccard="].every((k, i, a) => PANEL.indexOf(k) > 0
    && (i === 0 || PANEL.lastIndexOf(k) > PANEL.lastIndexOf(a[i - 1])))
  && /data-addacc=/.test(PANEL) && /data-addkey=/.test(PANEL) && /PANEL_CHECK\[p\.id\]/.test(PANEL));
check("the popup is a labelled dialog with its own close button", /role="dialog" aria-modal="true" aria-label=/.test(PANEL) && /ord-panel-x" aria-label=/.test(PANEL));
check("the popup stays open through a redraw", /MP\.remember\(el\);[\s\S]*?el\.innerHTML = /.test(CL) && /MP\.restore\(el\);/.test(CL));
check("Escape closes a sheet before the popup under it", /JavisModelsPanel\.sheets\(el\)/.test(B) && /bind\(el, \{ close: closePop \}\)/.test(SHEETS)
  && /o\._ordClose\(\)\) e\.preventDefault\(\)/.test(SHEETS) && /defaultPrevented/.test(MPS));
check("the phone's Back button closes the popup", /popstate/.test(MPS) && /pushState/.test(MPS));
check("a phone gets a sheet, a computer a 600px window", /\.ord-panel-box \{ position: absolute; left: 0; right: 0; top: 56px; bottom: 0;/.test(PCSS)
  && /@media \(min-width: 700px\) \{\s*\.ord-panel-box \{ position: relative;[^}]*width: 600px/.test(PCSS));
check("cards, the background model and the connect list are equally wide",
  /\.ord-page \.prov-list, \.ord-page \.aux-card, \.ord-page \.ord-more \{ max-width: 760px; \}/.test(PCSS));
check("no text of the cards and the popup under 16px", (PCSS.match(/font-size:\s*(\d+(?:\.\d+)?)px/g) || []).every(x => parseFloat(x.replace(/[^\d.]/g, "")) >= 16)
  && !/font:\s*\d/.test(PCSS));
check("the background switch saves the card as the background model, or goes back to Automatic",
  /auxiliary: \{ provider: [\s\S]{0,40}\} \}/.test(B) && /auxiliary: \{ auto: true \}/.test(B) && /data-bgsw/.test(B));
check("the version fold fills its own line, and stays hidden with nothing to say",
  /d\.hidden = !ver;/.test(D("cli-updates.js")) && (JS.match(/U\.fold\(box, /g) || []).length === 2);
// The ring of one account: how much of its quota is used.
const ring = (w) => MP.ringSvg(w);
check("an account with no meter yet has a dashed ring and no arc", /ord-ring-bg none/.test(ring(null)) && !/ord-ring-v/.test(ring(null)));
check("the arc takes the server's level, not its own thresholds", /ord-ring-v warn/.test(ring({ max: 62, muc: "warn" })) && /ord-ring-v bad/.test(ring({ max: 96, muc: "bad" }))
  && /ord-ring-v ok/.test(ring({ max: 12, muc: "ok" })));
check("only plans that report a meter get rings, the others an icon", /const RING = \{ "anthropic-cli": 1, "openai-oauth": 1 \};/.test(CL)
  && /ring: RING\[p\.id\] \? p\.id : ""/.test(CL));
check("the Effort sheet carries the composer's Fast mode bolt, one app-wide setting",
  /fast: \{ supported: fn\.supported, on: c\.fast/.test(B) && /saveSetting\("model", \{ fast: on \}\)/.test(B)
  && /javis:fast-changed/.test(B) && /javis:fast-changed/.test(D("model-picker.js")));
// Owner 07/11/2026: "no popup there, a click should just open all the connections".
check("Connect another provider unfolds every card in place, no sheet",
  !/menuSheet\(more/.test(B) && /more\.onclick = \(\) => \{\s*const box = showOff\(el\.querySelector\("#ordOff"\)\.hidden\);/.test(B)
  && /id="ordMore" aria-controls="ordOff" aria-expanded=/.test(CL) && !/id="ordMore" aria-haspopup/.test(CL)
  && /\.ord-more\[aria-expanded="true"\] \.ord-more-c \{ transform: rotate\(180deg\); \}/.test(D("console.css")));
// Owner 07/11/2026: the first sign-in of every card asks for the account's name, so accounts never read alike.
const RC = JS.slice(JS.indexOf("async function refreshClaudeCard"), JS.indexOf("function drawClaudeUpdate"));
// 2026-11-22: the Claude Code card's one way in (a long-lived token) is drawn by claudeTokenBox.
const TB = JS.slice(JS.indexOf("function claudeTokenBox("), JS.indexOf("function bindClaudeToken("));
check("first sign-in: a name box on ChatGPT, Grok, Antigravity, Claude Code and an API card's first key",
  /\$\{acctNameField\(p\.id\)\}<button class="gcard-btn" data-oauth-login="1">/.test(CL)
  && /\$\{acctNameField\(p\.id\)\}<button class="gcard-btn" data-groklogin="1">/.test(CL)
  && /\$\{on \? "" : acctNameField\(p\.id\)\}<button class="gcard-btn ghost" data-agycheck="1">/.test(CL)
  // 2026-11-30: Connect Claude on every machine (Windows runs the full sign-in), so the button is no longer conditional
  && /\$\{acctNameField\("anthropic-cli"\)\}<button class="gcard-btn" type="button" data-tok-get="1">/.test(TB)
  && /box\("gate"\)/.test(RC)
  && /!on && multiKey\.indexOf\(p\.id\) >= 0 \? acctNameField\(p\.id\)/.test(CL));
check("the sign-in waits for the name and saves it as account 1's label before the link opens",
  /const name = takeAcctName\(el, pid\);\s*if \(name === null\) return;\s*try \{ await savePlanName\(pid, name\); \}/.test(JS)
  && /const name = takeAcctName\(el, "anthropic-cli"\);\s*if \(name === null\) return;/.test(JS)
  && /const name = takeAcctName\(el, "grok-cli"\);/.test(JS)
  && /label: a\.id === "main" \? name :/.test(JS));
check("an API card's first key is saved under the typed name",
  /\{ \[KEYFIELD\[pid\]\]: val, key_label: name \}/.test(JS));
check("the card's status line carries the name of the account in use (account 1's while it runs)",
  (CL.match(/acctLine\(p\.id, /g) || []).length === 4 && (CL.match(/acctNameTag\(p\.id\)/g) || []).length === 2
  && /<span\$\{claude \? ' id="cliStatus"' : ""\}>\$\{esc\(st \+ models\)\}/.test(CL)
  && /acctLine\("anthropic-cli", \[d\.email, d\.plan\]\)/.test(RC)
  && /const parts = !cur \? \[ACCT_NAMES\[pid\]\]\.concat\(own \|\| \[\]\)/.test(JS));
check("adding another plan account needs its name; every plan account can be renamed, account 1 too",
  /if \(!box\.dataset\.re && !needLabel\(box\)\) return;/.test(B)
  && (B.match(/!needLabel\(box\)/g) || []).length === 2
  && /label: t\("models\.acct_rename"\), run: \(\) => renamePlan\(btn, pid, id, name, a\.label\)/.test(B)
  && /accts\[p\.id\] \|\| \[\]\)\.length > 0/.test(CL));   // one account is a row too, so account 1 always has its \u22ef
check("the new strings exist in Vietnamese and English",
  ["models.acname_ph", "models.acname_need"].every(k => VI[k] && EN[k]));
check("OpenAI Compatible (advanced keys) and Claude Compatible: two cards, each a list of gateways",
  /dnd: "adv:" \+ p\.id/.test(CL) && /const advSheet = /.test(B) && /"\/provider\/" \+ ADV \+ "\/connect"/.test(B)
  && /const GW_CARDS = \["openai-compat", "anthropic-compat"\]/.test(JS)
  && /adv_keys: \{ provider: ADV,/.test(B) && /\/v1/.test(VI["models.adv_add_note"]) && !!VI["models.ac_add_note"]);
check("an extra Antigravity account signs in through a command for the Terminal page",
  /const agySheet = /.test(B) && /r\.terminal/.test(B) && /JavisNav\.go\("terminal"\)/.test(B));
// ---- 2d. Disconnect for every card (owner 05/11/2026) ----
check("no card keeps a second menu of the same actions", !/data-cmenu|cardMenuBtn/.test(JS));
const DC = JS.slice(JS.indexOf("async function disconnectCard("), JS.indexOf("async function refreshClaudeCard"));
check("Disconnect reaches every kind of card", /"antigravity-cli": "\/antigravity\/logout"/.test(JS) && /"grok-cli": "\/grok\/logout"/.test(JS)
  && /"openai-oauth": "\/oauth\/openai\/disconnect"/.test(JS) && /"anthropic-cli": "\/claude\/logout"/.test(JS)
  && /clear_key: pid/.test(DC) && /\/ollama-local\/endpoint/.test(DC) && /window\.confirm\(q\)/.test(DC));
check("the Antigravity card has Disconnect, and Connect again once switched off",
  /data-agydisc="1"/.test(CL) && /data-agyon="1"/.test(CL) && /\/antigravity\/reconnect/.test(CL));
check("a card the router skips for quota says until when, with Use again now",
  /R\.limited \|\| \{\}/.test(CL) && /data-retry=/.test(CL) && /"\/routing\/retry"/.test(B));

// ---- 2c. several accounts on a plan card (0.353.0) ----
check("every plan card lists its accounts in the popup", /plan \? planAccts\(p\)/.test(CL)
  && /const plan = PLAN_CLI\.indexOf\(p\.id\) >= 0 && !byKey\(p\)/.test(CL));
check("Claude on an API key shows no plan account list", /const byKey = \(p\) => p\.id === "anthropic-cli" && p\.auth_mode === "api_key";/.test(CL));
check("adding an account shows the gentle warning and asks for a sign-in link",
  /models\.pacct_warn/.test(B) && /models\.pacct_warn2/.test(B) && /data-pacct-go/.test(B));
check("sign-in: link and code, a pasted code for Claude, polling for ChatGPT and Grok",
  /\/plan-accounts\/login-start/.test(B) && /\/plan-accounts\/login-code/.test(B) && /\/plan-accounts\/login-poll/.test(B)
  && /setTimeout\(tick, 3000\)/.test(B));
check("account 1 can be turned off but not removed or re-signed here",
  /if \(!a\.main && !a\.held\) rows\.push\(\{ ic: "log-in", label: t\("models\.pacct_relogin"\)/.test(B) && /a\.main \|\| a\.held \? \[\] : \[\{ ic: "trash-2"/.test(B));
// 2026-12-22: an account a person on the team signed in (`held`) is theirs: no name, rename, sign-in or removal here.
check("a team member's account shows no label and offers no rename, sign-in or removal",
  /a\.held \? t\("models\.pacct_held"\)/.test(JS) && /if \(!a\.held\) rows\.push\(\{ ic: "pencil"/.test(B));
check("plan accounts reorder by drag, by the arrows and by Move up / Move down in the sheet", /arrows\(o\.dnd, o\.id, o\.name, o\.i, o\.n\)/.test(MPS)
  && /saveAcc\(pid, MO\.move\(items\(pid\), idx\(\), idx\(\) - 1\)\)/.test(B));
check("cancel stops a sign-in that never finished", /\/plan-accounts\/login-cancel/.test(B));
const warn = (VI["models.pacct_warn"] || "") + " " + (VI["models.pacct_warn2"] || "");
check("the warning is calm and current: a risk, a real case, tell the developer",
  /nguy cơ/.test(warn) && /đã có người dùng Javis/.test(warn) && /nhà phát triển/.test(warn));

// ---- 3. loading and words ----
check("models-order.js loads with the Models page, before the file that calls it",
  /"models": \[[^\]]*models-order\.js[^\]]*console-models\.js/.test(HTML) && !/<script[^>]*models-order\.js/.test(HTML));
const keys = [...new Set(((CL + B).match(/t\("(models\.(?:ord|acct|pacct|bg|h_order|order|cs|sec|mv|ring|disc_card)[\w.]*)"/g) || []).map((s) => s.slice(3, -1)))];
check("the new words are found", keys.length >= 20, String(keys.length));
const noVi = keys.filter((k) => !VI[k]), noEn = keys.filter((k) => !EN[k]);
check("every new key is in vi.json", noVi.length === 0, noVi.join(", "));
check("every new key is in en.json", noEn.length === 0, noEn.join(", "));
const dash = Object.entries(VI).concat(Object.entries(EN)).filter(([k, v]) => /^models\./.test(k) && /[–—]/.test(v));
check("no long dash in the Models page words", dash.length === 0, dash.map((x) => x[0]).join(", "));

console.log();
if (fails.length) { console.log("ĐỎ " + fails.length + " mục"); process.exit(1); }
console.log("Tất cả xanh.");
