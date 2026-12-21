// #2582. Exercise the actual page decorators with partial rows and incremental pagination.
const fs = require("fs");
const path = require("path");
const assert = require("assert");
const src = fs.readFileSync(path.join(__dirname, "../../dashboard/conversations.js"), "utf8");
const messages = [];
const dates = new Function("_msgs", src.slice(src.indexOf("  function dayOfMessage("),
  src.indexOf("  // Chèn tin mới vào cuối")) + "\nreturn { markDays, showVisibleDay };")(messages);
const rows = [], label = { textContent: "" };
let top = 0;
const list = {
  querySelectorAll: () => rows.slice(),
  parentNode: { querySelector: () => label },
  getBoundingClientRect: () => ({ top })
};
function row() {
  return {
    dataset: {},
    previousElementSibling: { classList: { contains: () => false } },
    insertAdjacentHTML(pos, html) {
      assert.strictEqual(pos, "beforebegin");
      this.separator = html;
      this.previousElementSibling = { classList: { contains: name => name === "ht-day" },
        remove: () => { this.separator = null; } };
    },
    getBoundingClientRect() { return { bottom: (rows.indexOf(this) + 1) * 30 }; }
  };
}
function message(day, h) { return { created_at: new Date(2026, 11, day, h).getTime() / 1000 }; }
messages.push(message(19, 23), message(20, 0));
rows.push(row(), row());
dates.markDays(list, 0, 2);
assert.ok(rows.every(r => r.separator));
top = 29;
dates.showVisibleDay(list);
assert.strictEqual(label.textContent, "19/12/2026");
top = 30;
dates.showVisibleDay(list);
assert.strictEqual(label.textContent, "20/12/2026");
messages.unshift(message(18, 22), message(19, 0));
rows.unshift(row(), row());
dates.markDays(list, 0, 2);
assert.deepStrictEqual(rows.map(r => !!r.separator), [true, true, false, true]);
messages.push(message(20, 1), message(21, 0));
rows.push(row(), row());
dates.markDays(list, 4, 2);
assert.deepStrictEqual(rows.map(r => !!r.separator), [true, true, false, true, false, true]);
top = 155;
dates.showVisibleDay(list);
assert.strictEqual(label.textContent, "21/12/2026");
top = 0;
dates.showVisibleDay(list);
assert.strictEqual(label.textContent, "18/12/2026");
assert.ok(src.indexOf("markDays(m2, 0, cu.length)") < src.indexOf("m2.scrollTop = m2.scrollHeight - tuDay"));
console.log("PASS inbox day boundaries, paging, scrolling in both directions");
