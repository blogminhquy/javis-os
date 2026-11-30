const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { mdToHtml } = require("../../dashboard/chat-render.js");

const dashboard = path.join(__dirname, "../../dashboard");
const markdown = "| Left | Right |\n| --- | --- |\n| A | B |";
assert.match(mdToHtml(markdown), /<jv-scroll-table><div class="md-table-scroll" hidden><input type="range"/);
assert.doesNotMatch(mdToHtml(markdown, null, { trinhSua: true }), /jv-scroll-table/);

let ScrollTable;
const observers = new Set();
class ResizeObserver {
  constructor(callback) { this.callback = callback; }
  observe() { observers.add(this); }
  disconnect() { observers.delete(this); }
}
const customElements = {
  get() {},
  define(name, element) {
    assert.equal(name, "jv-scroll-table");
    ScrollTable = element;
  },
};
vm.runInNewContext(fs.readFileSync(path.join(dashboard, "chat-render.js"), "utf8"), {
  window: { customElements, ResizeObserver }, customElements, ResizeObserver,
  HTMLElement: class {}, AbortController,
});

for (const scope of [".transcript", ".tm-msgs", ".ht-msgs", ".note"]) {
  const table = new ScrollTable();
  table.closest = (selector) => selector.split(", ").includes(scope);
  const slider = new EventTarget();
  const viewport = Object.assign(new EventTarget(), {
    clientWidth: 400, scrollWidth: 1000, scrollLeft: 100, firstElementChild: {},
  });
  // A long-press preview can clone a table whose slider was visible in the transcript.
  const bar = { hidden: scope !== ".note", firstElementChild: slider, nextElementSibling: viewport };
  table.firstElementChild = bar;
  table.connectedCallback();

  if (scope === ".note") {
    assert.equal(observers.size, 0);
    assert.ok(bar.hidden);
    continue;
  }
  assert.equal(observers.size, 1, scope);
  const [observer] = observers;
  observer.callback();
  assert.equal(bar.hidden, false, scope);
  assert.equal(slider.max, 600, scope);
  assert.equal(slider.value, 100, scope);

  slider.valueAsNumber = 425;
  slider.dispatchEvent(new Event("input"));
  assert.equal(viewport.scrollLeft, 425, scope);
  viewport.scrollLeft = 50;
  viewport.dispatchEvent(new Event("scroll"));
  assert.equal(slider.value, 50, scope);

  viewport.clientWidth = viewport.scrollWidth;
  observer.callback();
  assert.ok(bar.hidden, scope);
  table.disconnectedCallback();
  assert.equal(observers.size, 0, scope);
  viewport.scrollLeft = 0;
  viewport.dispatchEvent(new Event("scroll"));
  assert.equal(slider.value, 50, scope);
}

const css = fs.readFileSync(path.join(dashboard, "style.css"), "utf8");
assert.match(css, /\.md-table-scroll:not\(\[hidden\]\)\s*\{[^}]*position:\s*sticky;[^}]*top:\s*0;/);
const consoleCss = fs.readFileSync(path.join(dashboard, "console.css"), "utf8");
assert.match(consoleCss, /\.tm-bubble table:not\(\.md-table\)\s*\{[^}]*overflow-x:\s*auto/);
assert.match(consoleCss, /\.ht-bubble:has\(jv-scroll-table\)\s*\{[^}]*max-width:\s*100%/);
console.log("Chat table controls track overflow and sync both ways in Chat, Teams, and Inbox.");
