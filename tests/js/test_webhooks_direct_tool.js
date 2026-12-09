// #2103: "What runs on an event" has a third choice, "Run a tool directly": a tool picker, a JSON template for its
// arguments, and "Try with sample data", which fills the template from a sample (or the last event) and can run it.
//
//     node tests/js/test_webhooks_direct_tool.js
"use strict";
const fs = require("fs");
const path = require("path");
const W = require(path.join(__dirname, "../../dashboard/webhooks.js"));
const js = fs.readFileSync(path.join(__dirname, "../../dashboard/webhooks.js"), "utf8");
const css = fs.readFileSync(path.join(__dirname, "../../dashboard/webhooks.css"), "utf8");
const vi = JSON.parse(fs.readFileSync(path.join(__dirname, "../../dashboard/i18n/vi.json"), "utf8"));
const en = JSON.parse(fs.readFileSync(path.join(__dirname, "../../dashboard/i18n/en.json"), "utf8"));

let fails = 0;
function check(name, ok, extra) {
  console.log((ok ? "ok   " : "FAIL ") + name + (ok || extra === undefined ? "" : "  " + String(extra).slice(0, 400)));
  if (!ok) fails++;
}

const hook = { id: "h1", name: "Kuma", brain: "/b", target: "tool", tool: "inbox_reply", level: "auto",
  tool_args: { text: "{{payload.msg}}", n: 1 }, revision: 2, url: "https://x/hooks/h1", history: [], actions: [] };
const ed = W.editHtml(hook);
check("the third choice is there and switched on for a tool hook",
  ed.includes('class="wh-segb on" data-t="tool"') && ed.includes("wh.target_tool") && !ed.includes('class="wh-segb on" data-t="task"'));
check("the tool picker has a search box and remembers the saved tool",
  ed.includes('id="whToolQ"') && ed.includes('<select id="whTool" data-chosen="inbox_reply">'));
check("the arguments box is prefilled with the saved template",
  ed.includes("&quot;text&quot;: &quot;{{payload.msg}}&quot;") && ed.includes('id="whArgs"'));
check("the explanation of {{payload}} sits behind the (i) button", ed.includes("wh.tool_args_info") && ed.includes('class="info-body"'));
check("Try with sample data, a sample box and a hidden Run button",
  ed.includes('id="whTry"') && ed.includes('id="whSampleT"') && /id="whTryRun" hidden/.test(ed));
check("the written job box can be hidden for a tool hook", ed.includes('id="whTextWrap"'));
const form = W.formHtml([{ path: "/b", name: "b" }], "/b");
check("the create form still starts on a workflow", form.includes('class="wh-segb on" data-t="workflow"')
  && form.includes('data-t="tool"'));

const tools = [{ name: "inbox_reply", description: "Trả lời khách", params: [{ name: "conversation_id", required: true },
  { name: "text", required: true }, { name: "image", required: false }] }, { name: "pos_orders", description: "Đọc đơn", params: [] }];
check("the picker filters by name and description, accents ignored",
  W.filterTools(tools, "tra loi").map((x) => x.name).join() === "inbox_reply" && W.filterTools(tools, "orders").length === 1);
const opts = W.toolOptionsHtml(tools, "", "inbox_reply");
check("the saved tool is selected", opts.includes('<option value="inbox_reply" selected>'));
check("a saved tool the list no longer has stays listed", W.toolOptionsHtml(tools, "", "gone_tool").includes('value="gone_tool" selected'));
check("no choice yet: a placeholder asks for one", W.toolOptionsHtml(tools, "", "").includes("wh.tool_pick"));
check("an empty list says so", W.toolOptionsHtml([], "", "").includes("wh.tool_none"));
check("a starting template from the required parameters",
  JSON.parse(W.argsSkeleton(tools[0])).hasOwnProperty("text") && !JSON.parse(W.argsSkeleton(tools[0])).hasOwnProperty("image"));
check("readArgs: empty is {}, an object is read, anything else is refused",
  JSON.stringify(W.readArgs("")) === "{}" && W.readArgs('{"a": 1}').a === 1 && W.readArgs("[1]") === null && W.readArgs("{x") === null);
const t1 = W.tryHtml({ ok: true, source: "last", args: { text: "<b>x</b>" } });
check("try shows the filled arguments, escaped, and says they came from the last event",
  t1.includes("wh.tool_filled_last") && t1.includes("&lt;b&gt;") && !t1.includes("<b>x"));
const t2 = W.tryHtml({ ok: true, source: "pasted", args: {}, status: "completed", result: "Đã gửi" });
check("after Run the tool's answer is shown", t2.includes("wh.br_completed") && t2.includes("Đã gửi"));
check("no sample yet: asks to paste one", W.tryHtml({ ok: false, error: "no_sample" }).includes("wh.tool_no_sample"));
check("the list row names the tool", W.targetLine(hook) === "wh.target_tool_line");

// Wiring.
check("the tool list comes from the server for the brain and the level",
  js.includes('api("/webhooks/tools?brain=" + encodeURIComponent(formBrain()) + "&level=" + level)'));
check("try fills first, then Run sends run: true", js.includes('api("/webhooks/tool_try", b)')
  && js.includes('api("/webhooks/tool_try", Object.assign(tryBody(f), { run: true }))'));
check("both saves send the tool and its template", (js.match(/var te = addTool\(body, f\);/g) || []).length === 2
  && js.includes("body.tool_args = readArgs("));
check("changing the level or the brain reloads the list", /function syncForm\(\)[\s\S]*?loadTools\(\);/.test(js)
  && js.includes('f("#whBrain").onchange = function () { loadWorkflows(); loadTools(); };'));
check("the try buttons are 48px tall", /\.wh-tryb \{ min-height: 48px; \}/.test(css));
const keys = ["wh.target_tool", "wh.target_tool_line", "wh.tool", "wh.tool_search_ph", "wh.tool_pick", "wh.tool_none",
  "wh.tool_no_match", "wh.tool_args", "wh.tool_args_info", "wh.tool_sample", "wh.tool_sample_ph", "wh.tool_try", "wh.tool_run",
  "wh.tool_filled", "wh.tool_filled_last", "wh.tool_no_sample", "wh.tool_bad_json", "wh.need_tool"];
const missing = keys.filter((k) => !vi[k] || !en[k]);
check("every new key in both languages" + (missing.length ? ": " + missing.join(", ") : ""), !missing.length);
check("Vietnamese names the choice as approved", vi["wh.target_tool"] === "Chạy thẳng công cụ" && vi["wh.tool_try"] === "Thử với dữ liệu mẫu");
check("no long dash", !/[\u2013\u2014]/.test(js + keys.map((k) => vi[k] + en[k]).join("")));

if (fails) { console.log(`\nFAIL - test_webhooks_direct_tool: ${fails} lỗi`); process.exit(1); }
console.log("\nOK - test_webhooks_direct_tool: tất cả pass");
