// Facebook Messenger card (0.301.0): pure render helpers of dashboard/messenger-connect.js.
//   node tests/js/test_messenger_connect.js
const path = require("path");
const assert = require("assert");
const M = require(path.join(__dirname, "..", "..", "dashboard", "messenger-connect.js"));

let fails = 0;
function check(name, fn) {
  try { fn(); console.log("ok   " + name); } catch (e) { fails++; console.log("FAIL " + name + "  [" + e.message + "]"); }
}

const chk = { ok: false, items: [
  { id: "token", ok: true, label: "Token is valid", detail: "", fix: "" },
  { id: "webhook_fields", ok: false, label: "Webhook receives messages", detail: "messages", fix: "Click Repair." },
  { id: "expiry", ok: null, label: "Does not expire", detail: "2027-01-01", fix: "Reconnect." },
] };

check("one row per item, with state classes", () => {
  const h = M.checklistHtml(chk);
  assert.strictEqual((h.match(/class="msc-row /g) || []).length, 3);
  assert.ok(h.includes('msc-row ok') && h.includes('msc-row bad') && h.includes('msc-row warn'));
});
check("fix shown only for rows that are not green", () => {
  const h = M.checklistHtml({ items: [{ ok: true, label: "a", fix: "SHOULD-NOT-SHOW" }, { ok: false, label: "b", fix: "do this" }] });
  assert.ok(!h.includes("SHOULD-NOT-SHOW") && h.includes("do this"));
});
check("summary counts red rows only", () => {
  const h = M.summaryHtml(chk);
  assert.ok(h.includes("msc-sum bad"));
  assert.ok(M.summaryHtml({ items: [{ ok: true }, { ok: null }] }).includes("msc-sum ok"));
});
check("labels are escaped", () => {
  const h = M.checklistHtml({ items: [{ ok: false, label: "<img src=x>", detail: "\"x\"", fix: "<b>" }] });
  assert.ok(!h.includes("<img") && !h.includes("<b>"));
});
check("account card lists bots and has the three actions", () => {
  const h = M.accountHtml({ id: "acc_1", page_id: "123", page_name: "Em Mi", app_id: "9",
                            bots: [{ id: "b", name: "Bot Mi", enabled: false }] });
  assert.ok(h.includes('data-id="acc_1"') && h.includes("Bot Mi") && h.includes("Page ID 123"));
  ["check", "repair", "renew"].forEach(a => assert.ok(h.includes('data-act="' + a + '"'), a));
});
check("form disables connect without HTTPS and masks its secret fields", () => {
  const off = M.formHtml({ https: false });
  assert.ok(/data-f="go" disabled/.test(off) && off.includes("msc-warn"));
  const on = M.formHtml({ https: true });
  assert.ok(!/data-f="go" disabled/.test(on) && !on.includes("msc-warn"));
  assert.ok(/data-f="app_secret" type="text" data-secret /.test(on) && /data-f="token" type="text" data-secret /.test(on));
});

// 0.332.0 (owner: "lạc quẻ"): Messenger follows the Apps page's own frame.
const fs = require("fs");
// 2026-12-14: the Models page moved from console.js to console-models.js and the Apps page to console-apps.js (lazy groups "models" and "apps").
const con = fs.readFileSync(path.join(__dirname, "..", "..", "dashboard", "console-apps.js"), "utf8");
check("a card in the Available grid, filed under messaging, opening the form", () => {
  const h = M.catCard("Nhắn tin");
  assert.ok(/class="cat-card msc-cat" data-cat="Nhắn tin"/.test(h) && /data-msc-open="1"/.test(h));
  assert.ok(con.includes('window.JavisMessenger.catCard((cat.find(c => c.id === "zalo") || {}).category || "")'));
});
check("connected Pages are one card in the Connected list, nothing when none", () => {
  assert.strictEqual(M.groupHtml([]), "");
  const h = M.groupHtml([{ id: "a1", page_id: "1", page_name: "Shop", bots: [] }, { id: "a2", page_id: "2", page_name: "Kho", bots: [] }]);
  assert.ok(h.includes("prov-card conn-card msc-group") && /data-msc-open="1"/.test(h));
  // 0.367.0 (owner, 28/10/2026): the Pages open in a popup like the bot cards; the card shows only the count.
  assert.ok(h.includes("data-msc-pages") && h.includes("msc.pages_n") && !h.includes('data-id="a1"'), "pages are not inlined");
  assert.ok(M.accountHtml({ id: "a1", page_id: "1", bots: [] }).includes('data-id="a1"') && typeof M.openPages === "function");
  const i = con.indexOf('id="connList"'), j = con.indexOf('id="mcpMessenger"'), k = con.indexOf('id="connNone"');
  assert.ok(i > 0 && j > i && k > j, "slot sits right under the connected list, inside its section");
});
check("no section of its own, form in the shared dialog", () => {
  assert.ok(!con.includes("Facebook Messenger setup card (0.301.0)"));
  assert.ok(con.includes("window.JavisConnModal = { open: connModal, head: mHead, close: closeConnModal }"));
  const src = fs.readFileSync(path.join(__dirname, "..", "..", "dashboard", "messenger-connect.js"), "utf8");
  assert.ok(src.includes("M.open(M.head(") && !src.includes('class="cview-section msc"'));
  assert.ok(!/class="lv-card lv-card-new msc-form"/.test(M.formHtml({ https: true })));
});

// 0.434.0: Log in with Facebook and Page comments.
check("form leads with the login: App ID, App secret, addresses to copy, comment mode", () => {
  const h = M.formHtml({ https: true, oauth_redirect: "https://j.example/messenger/oauth/callback",
                         privacy_url: "https://j.example/messenger/privacy" });
  assert.ok(/data-f="login"/.test(h) && !/data-f="login" disabled/.test(h));
  assert.ok(h.includes('data-copy="https://j.example/messenger/oauth/callback"') && h.includes('data-copy="https://j.example/messenger/privacy"'));
  assert.ok(/data-f="app_id"/.test(h) && /data-f-cmt="1"/.test(h));
  assert.ok(h.indexOf('data-f="login"') < h.indexOf('data-f="page_id"'), "the paste flow comes after the login");
  assert.ok(/class="msc-manual" hidden/.test(h), "the paste flow is folded");
  assert.ok(/data-f="login" disabled/.test(M.formHtml({ https: false })), "no login without HTTPS");
});
check("comment mode select defaults to inbox and marks the current mode", () => {
  assert.ok(/value="inbox" selected/.test(M.commentSelect("inbox", "data-x")));
  assert.ok(/value="reply" selected/.test(M.commentSelect("reply", "data-x")));
  assert.ok(/value="reply" selected/.test(M.accountHtml({ id: "a", page_id: "1", bots: [], comments: "reply" })));
  assert.ok(/data-act-mode="1"/.test(M.accountHtml({ id: "a", page_id: "1", bots: [] })));
});
check("Page picker: one ticked row per Page, names escaped, a connect button", () => {
  const h = M.pickHtml([{ id: "1", name: "Shop <b>", picture: "https://x/p.jpg" }, { id: "2", name: "Kho" }]);
  assert.strictEqual((h.match(/data-page="/g) || []).length, 2);
  assert.strictEqual((h.match(/ checked>/g) || []).length, 2);
  assert.ok(h.includes("Shop &lt;b&gt;") && !h.includes("Shop <b>") && h.includes('data-f="finish"') && h.includes('src="https://x/p.jpg"'));
  assert.strictEqual(M.pickHtml([]), "");
});
check("Page picker: a Page already connected comes back unticked and tagged", () => {
  const h = M.pickHtml([{ id: "1", name: "Cũ", connected: true }, { id: "2", name: "Mới" }]);
  assert.ok(/data-page="1">/.test(h) && /data-page="2" checked>/.test(h), h);
  assert.ok(h.includes("msc.pick_connected") && !h.includes("msc.pick_all_old"));
  assert.ok(M.pickHtml([{ id: "1", name: "Cũ", connected: true }]).includes("msc.pick_all_old"),
    "every Page already connected: say how to pick more");
});
check("form: one chip per saved app, App secret never in the page", () => {
  const h = M.formHtml({ https: true, apps: [{ app_id: "111", pages: ["Shop A", "Shop <B>"] }, { app_id: "222", pages: [] }] });
  assert.strictEqual((h.match(/data-f-app="/g) || []).length, 2);
  assert.ok(h.includes('data-f-app="111"') && h.includes("Shop &lt;B&gt;") && !h.includes("Shop <B>"));
  assert.ok(!M.formHtml({ https: true }).includes("data-f-app"), "no saved app, no chips");
});
check("results: checklist for a connected Page, the error for a failed one", () => {
  const h = M.resultsHtml([{ ok: true, page_name: "Shop", check: chk }, { ok: false, page_id: "2", error: "lỗi <210>" }]);
  assert.ok(h.includes("msc-checks") && h.includes("lỗi &lt;210&gt;") && !h.includes("<210>"));
});

// 0.436.1: GitHub guides on the form, and the Zalo group note kept to Zalo.
check("form links the full guide and, in the paste section, the step-by-step guide", () => {
  const h = M.formHtml({ https: true });
  assert.ok(h.includes("docs/en/31-messenger.md") && h.includes("docs/en/31-messenger-step-by-step.md"));
  assert.ok(h.indexOf("31-messenger-step-by-step.md") > h.indexOf('class="msc-manual"'), "step guide sits in the paste section");
  for (const f of ["docs/31-messenger.md", "docs/31-messenger-tung-buoc.md", "docs/en/31-messenger.md", "docs/en/31-messenger-step-by-step.md"]) {
    assert.ok(fs.existsSync(path.join(__dirname, "..", "..", f)), f);
  }
});
check("the add-channel form shows the Zalo group note only for Zalo Bot", () => {
  const conv = fs.readFileSync(path.join(__dirname, "..", "..", "dashboard", "conversations.js"), "utf8");
  assert.ok(conv.includes('r.vao_duoc_nhom === false && chon === "zalo"'));
  assert.ok(conv.includes("guideUrl(k)") && conv.includes('window.t("ht.huong_dan")'));
});

// 0.436.2: one place to connect. The card shows the webhook and verify token; the Chatbot form points to the card.
check("card shows the webhook address and verify token to copy", () => {
  const h = M.formHtml({ https: true, webhook_url: "https://j.example/messenger/webhook", verify_token: "vt-123" });
  assert.ok(h.includes('data-copy="https://j.example/messenger/webhook"') && h.includes('data-copy="vt-123"'));
});
check("the add-channel form points a channel with a Apps-page card to it", () => {
  const conv = fs.readFileSync(path.join(__dirname, "..", "..", "dashboard", "conversations.js"), "utf8");
  assert.ok(conv.includes("hint.hidden = !k.the_ket_noi") && conv.includes('window.t("ht.the_ket_noi"'));
  assert.ok(conv.includes("window.JavisMessenger.openForm(null)"));
});

// 0.438.3 (owner, 01/11/2026): picking such a channel shows only the way to its card, no token field, webhook or Save.
check("a channel with a Apps-page card hides the token part and Save", () => {
  const conv = fs.readFileSync(path.join(__dirname, "..", "..", "dashboard", "conversations.js"), "utf8");
  assert.ok(conv.includes("'<div id=\"htTokenPart\">' +"));
  assert.ok(conv.includes('box.querySelector("#htTokenPart").hidden = !!k.the_ket_noi;'));
  assert.ok(conv.includes('box.querySelector(".ht-save").hidden = !!k.the_ket_noi;'));
  assert.ok(conv.includes('window.t("ht.mo_the", { kenh: k.nhan })'));
  const css = fs.readFileSync(path.join(__dirname, "..", "..", "dashboard", "console.css"), "utf8");
  assert.ok(css.includes("#htTokenPart[hidden], .ht-form-acts .ht-save[hidden] { display: none; }"));
});


// 0.446.0 (owner, 03/11/2026): the card is "Meta", names the apps it covers, and each Page can be disconnected.
// WhatsApp is not on it: it has its own number, token and webhook, so it stays its own channel.
check("each Page has Disconnect, in the danger style", () => {
  const h = M.accountHtml({ id: "acc_1", page_id: "123", page_name: "Em Mi", bots: [] });
  assert.ok(h.includes('class="s-btn-ghost msc-ib msc-del" type="button" data-act="remove"'));
});
check("card actions are icon buttons that keep their name for hover and screen readers", () => {
  const h = M.accountHtml({ id: "acc_1", page_id: "123", page_name: "Em Mi", bots: [] });
  [["check", "msc.check"], ["repair", "msc.repair"], ["renew", "msc.renew"], ["remove", "msc.remove"]].forEach(([act, key]) => {
    const m = h.match(new RegExp('<button class="s-btn-ghost msc-ib[^"]*" type="button" data-act="' + act + '" title="([^"]+)" aria-label="([^"]+)">'));
    assert.ok(m, act);
    assert.ok(m[1] === m[2] && m[1].length > 0, act);
  });
  const t = M.thAccHtml({ id: "t1", username: "shop", bots: [] });
  ["th_check", "th_renew", "remove"].forEach((a) => assert.ok(new RegExp('msc-ib[^"]*" type="button" data-act="' + a + '" title=').test(t), a));
});
{
  const src = fs.readFileSync(path.join(__dirname, "..", "..", "dashboard", "messenger-connect.js"), "utf8");
  check("apps: Facebook, Messenger, Instagram (0.447.0), Threads (0.448.0) live; no WhatsApp", () => {
    assert.ok(src.includes('[["facebook", true], ["messenger", true], ["instagram", true], ["threads", true]]'));
    assert.ok(!/data-msc-wa|"whatsapp"/.test(src));
  });
  check("Disconnect goes through the shared account delete, taking the Page off its bot", () => {
    assert.ok(src.includes('"/channels/accounts/" + encodeURIComponent(id) + "/delete"') && src.includes('f.append("go_khoi_bot", "1")'));
  });
}


// 2026-12-15: two logins side by side. Messenger asks only what every Meta app has; Instagram is its own button.
check("what to connect: two choice cards, Messenger picked by default, one login button", () => {
  const h = M.formHtml({ https: true }, null);
  assert.ok(h.includes("msc.scopes_how") && !h.includes('data-f="cancel"'));
  assert.strictEqual((h.match(/name="msc-mode"/g) || []).length, 2);
  assert.ok(/value="m" checked/.test(h) && !/value="ig" checked/.test(h));
  assert.strictEqual((h.match(/data-f="login"/g) || []).length, 1);
  const ig = M.formHtml({ https: true }, { app_id: "1", ig: true });
  assert.ok(/value="ig" checked/.test(ig) && !/value="m" checked/.test(ig));
  const src = fs.readFileSync(path.join(__dirname, "..", "..", "dashboard", "messenger-connect.js"), "utf8");
  assert.ok(src.includes("instagram: !basic, insights: !basic"));
  assert.ok(src.includes('login(form, !pick || pick.value !== "ig")'));
});
check("a Page without Instagram offers Connect Instagram on its card only", () => {
  assert.ok(M.igRowHtml({}, true).includes('data-act="ig_connect"'));
  assert.ok(!M.igRowHtml({}).includes("ig_connect"));
  assert.ok(!M.igRowHtml({ id: "17", on: true }, true).includes("ig_connect"));
});
check("Messenger only: offered while waiting on the Instagram login, retires the first login's polling, reuses the typed secret", () => {
  const src = fs.readFileSync(path.join(__dirname, "..", "..", "dashboard", "messenger-connect.js"), "utf8");
  assert.ok(src.includes('data-f="login-basic"') && src.includes("login(form, true)"));
  assert.ok(src.includes("if (gen !== form._loginGen) return;"));
  assert.ok(src.includes("(basic && form._lastSecret)"));
  // the retired loop also stops right after its in-flight poll comes back, and the secret is dropped once done
  assert.ok(/encodeURIComponent\(r\.state\)\);\n\s*if \(gen !== form\._loginGen\) return;/.test(src));
  assert.ok((src.match(/form\._lastSecret = "";/g) || []).length >= 2);
});
check("Instagram: the Page list names the linked account", () => {
  const h = M.pickHtml([{ id: "1", name: "Shop", ig_username: "shop.vn" }, { id: "2", name: "Kho" }]);
  assert.ok(h.includes("Instagram @shop.vn") && (h.match(/Instagram @/g) || []).length === 1);
});
check("Instagram: a connected account shows on/off, none shows how to connect", () => {
  const on = M.igRowHtml({ id: "17", username: "shop.vn", on: true });
  assert.ok(on.includes("@shop.vn") && on.includes('data-act-ig="1"') && /value="1" selected/.test(on));
  const off = M.igRowHtml({ id: "17", username: "shop.vn", on: false });
  assert.ok(/value="0" selected/.test(off));
  const none = M.igRowHtml({});
  assert.ok(none.includes("msc.ig_none") && !none.includes("data-act-ig"));
  assert.ok(M.accountHtml({ id: "a", page_id: "1", bots: [], instagram: { id: "17", username: "x", on: true } }).includes("@x"));
});


// 0.448.0: Threads on the Meta card (its own login, replies by webhook).
check("catalog card offers a Page and Threads", () => {
  const h = M.catCard("chat");
  assert.ok(h.includes('data-msc-open="1"') && h.includes('data-th-open="1"'));
});
check("Threads form: every address Meta asks for, with Copy, the app id and secret, the reply mode, the login", () => {
  const h = M.thFormHtml({ https: true, redirect_url: "https://x/threads/oauth/callback", uninstall_url: "https://x/threads/uninstall",
    delete_url: "https://x/threads/delete", webhook_url: "https://x/threads/webhook", verify_token: "VT" });
  ["/threads/oauth/callback", "/threads/uninstall", "/threads/delete", "/threads/webhook", "VT"].forEach((v) => assert.ok(h.includes('data-copy="' + (v === "VT" ? v : "https://x" + v) + '"'), v));
  assert.ok(h.includes('data-th="app_id"') && h.includes('data-th="app_secret"') && h.includes("data-th-cmt") && h.includes('data-th="login"'));
  assert.ok(/data-th="login" disabled/.test(M.thFormHtml({ https: false })));
});
check("connected card: Pages and Threads counted, + Threads offered; Threads alone still shows it", () => {
  assert.strictEqual(M.groupHtml([], []), "");
  const h = M.groupHtml([], [{ id: "t1", username: "shop" }]);
  assert.ok(h.includes("th.n") && !h.includes("msc.pages_n") && h.includes('data-th-open="1"'));
});
check("a Threads account row: @username, reply mode, Check, Log in again, Disconnect", () => {
  const h = M.thAccHtml({ id: "t1", username: "shop", comments: "reply", bots: [] });
  assert.ok(h.includes("@shop") && h.includes("data-th-mode") && /value="reply" selected/.test(h));
  ["th_check", "th_renew", "remove"].forEach((a) => assert.ok(h.includes('data-act="' + a + '"'), a));
});

// Search in the connected Pages dialog (owner, 2026-12-14): a shop with dozens of Pages could only scroll.
check("fold drops Vietnamese marks and case, d-stroke included", () => {
  assert.strictEqual(M.fold("Đồ Chơi Teambuilding"), "do choi teambuilding");
});
check("a Page is found by name, Page ID, Instagram and bot, not by the comment picker", () => {
  const t = M.searchText({ id: "a", page_name: "Khung Rạp T&T", page_id: "1214665835053475", app_id: "17129",
    instagram: { username: "khungrap_tt" }, bots: [{ name: "Chat Bot" }], comments: "inbox" });
  ["khung rap", "1214665835053475", "khungrap_tt", "chat bot"].forEach((w) => assert.ok(t.includes(w), w));
  assert.ok(!t.includes("hop thu"));
});
check("a Threads account is found by its username", () => {
  assert.ok(M.searchText({ id: "t1", username: "shop_tt" }).includes("shop_tt"));
});
check("typing filters the cards, every word must match, and says when none does", () => {
  const cards = ["a", "b", "c"].map((id) => ({ dataset: { id: id }, hidden: false }));
  const none = { hidden: true };
  const q = { value: "", focus() {} };
  const m = { querySelector: (s) => (s === ".msc-q" ? q : s === ".msc-none" ? none : null), querySelectorAll: () => cards };
  M.wireSearch(m, [{ id: "a", page_name: "Khung Rạp Tây Nguyên" }, { id: "b", page_name: "Khung Sự Kiện" }, { id: "c", page_name: "Lều Bạt" }]);
  q.value = "khung"; q.oninput();
  assert.deepStrictEqual(cards.map((c) => c.hidden), [false, false, true]);
  q.value = "khung tay"; q.oninput();
  assert.deepStrictEqual(cards.map((c) => c.hidden), [false, true, true]);
  assert.strictEqual(none.hidden, true);
  q.value = "khong co"; q.oninput();
  assert.ok(cards.every((c) => c.hidden) && none.hidden === false);
  q.value = ""; q.oninput();
  assert.ok(cards.every((c) => !c.hidden) && none.hidden === true);
});

check("tick boxes only when asked for, on Page and Threads cards", () => {
  assert.ok(!M.accountHtml({ id: "a", page_id: "1", page_name: "P" }).includes("data-pick"));
  assert.ok(M.accountHtml({ id: "a", page_id: "1", page_name: "P" }, true).includes("data-pick"));
  assert.ok(M.thAccHtml({ id: "t", username: "shop" }, true).includes("data-pick"));
  assert.ok(!M.thAccHtml({ id: "t", username: "shop" }).includes("data-pick"));
});
check("the bulk bar starts with nothing picked and its button off", () => {
  const h = M.bulkBarHtml();
  assert.ok(h.includes("data-bulk-all") && /data-bulk-remove disabled/.test(h));
});
check("the bulk summary counts, names switched-off bots and lists failures", () => {
  const ok = M.bulkSummary(3, [], []);
  assert.ok(!ok.includes("msc.bulk_fail") && !ok.includes("msc.bulk_bots_off"));
  const bad = M.bulkSummary(3, ["Page A: boom"], ["Bot X"]);
  assert.ok(bad.includes("Page A: boom") && bad.includes("msc.bulk_fail") && bad.includes("msc.bulk_bots_off"));
});

check("Connect Instagram: the Page it came from is ticked, and no 'pick more' note", () => {
  const pages = [{ id: "1", name: "X", connected: true }, { id: "2", name: "Y" }];
  const h = M.pickHtml(pages, "1");
  assert.ok(/data-page="1" checked/.test(h) && /data-page="2" checked/.test(h));
  const only = M.pickHtml([{ id: "1", name: "X", connected: true }], "1");
  assert.ok(/data-page="1" checked/.test(only) && !only.includes("msc.pick_all_old"));
  assert.ok(!/data-page="1" checked/.test(M.pickHtml(pages)));
});
check("bulk bar: select all ticks only shown cards, and hidden ticks are never counted", () => {
  const mk = (id) => { const card = { hidden: false, dataset: { id } }; return { checked: false, closest: () => card, card }; };
  const boxes = ["a", "b", "c"].map(mk);
  const allBox = { checked: false, indeterminate: false }, btn = { disabled: true }, label = { textContent: "" };
  const bar = { querySelector: (q) => (q === "[data-bulk-all]" ? allBox : q === "[data-bulk-remove]" ? btn : label) };
  const m = { querySelector: (q) => (q === ".msc-bulk" ? bar : null), querySelectorAll: () => boxes };
  M.wireBulk(m);
  assert.ok(btn.disabled && label.textContent.includes("msc.bulk_remove"));
  boxes[2].card.hidden = true; m._mscSync();
  allBox.checked = true; allBox.onchange();
  assert.deepStrictEqual(boxes.map((b) => b.checked), [true, true, false]);
  assert.ok(!btn.disabled && !allBox.indeterminate);
  boxes[2].checked = true; boxes[2].onchange();
  boxes[0].card.hidden = true; m._mscSync();
  assert.ok(allBox.checked === true && !btn.disabled);
  boxes[1].checked = false; boxes[1].onchange();
  assert.ok(btn.disabled, "only hidden ticks left: nothing to remove");
});

if (fails) { console.log("\n" + fails + " FAILED"); process.exit(1); }
console.log("\nall ok");
