// Render the actual inbox row, including on a device whose language differs from the server.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const src = fs.readFileSync(path.join(__dirname, "../../dashboard/conversations.js"), "utf8");
const start = src.indexOf("function senderName(");
const end = src.indexOf("\n  }", src.indexOf("function renderMessage(")) + 4;
const render = new Function("window", "esc", "gio", "_conv", src.slice(start, end) + "\nreturn renderMessage;");
for (const lang of ["vi", "en"]) {
  const dict = require("../../dashboard/i18n/" + lang + ".json");
  const row = render({t: k => dict[k]}, String, () => "11:51", null);
  const labels = lang === "vi" ? ["đã bị xóa", "ở phía bạn", "thu hồi"] : ["Message deleted", "for you", "recalled"];
  ["delete", "delete_local", "recall"].forEach((event, i) => {
    const html = row({sender_type: "system", message_type: "text", metadata: {zalo_event: event},
      text: '[chat.delete: [{"uidFrom":"987654321"}]]', sender_name: "987654321", created_at: 1});
    assert.ok(html.includes(labels[i]) && html.includes("11:51"), html);
    assert.match(html, /ht-msg hethong/);
    assert.doesNotMatch(html, /ht-bubble|paperclip|other|chat\.delete|987654321/);
  });
}
console.log("ok   Zalo deletion and recall notices");
