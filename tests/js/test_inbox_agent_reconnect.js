// Exercise the inbox panel with its normal send control and browser lifecycle events.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

const source = fs.readFileSync(path.join(__dirname, "../../dashboard/inbox-agent-chat.js"), "utf8");
const settle = () => new Promise((resolve) => setImmediate(resolve));
const finished = {
  state: "done",
  status: 200,
  body: { ok: true, session_id: "saved", message: { role: "assistant", text: "Saved answer" } },
};

async function panel({ receipt, post }) {
  const listeners = new Map();
  const queued = new Map();
  const posts = [];
  const reads = [];
  let timer = 0;
  const conv = { id: 42 };
  const element = () => ({
    innerHTML: "",
    style: {},
    classList: { toggle() {} },
    setAttribute() {},
    querySelector() { return null; },
    querySelectorAll() { return []; },
    addEventListener() {},
  });
  const nodes = new Map();
  const box = Object.assign(element(), {
    getAttribute: () => "42",
    querySelector(selector) {
      if (selector === ".ag-work") return null;
      if (!nodes.has(selector)) nodes.set(selector, element());
      return nodes.get(selector);
    },
  });
  const on = (event, listener) => listeners.set(event, listener);
  const document = { hidden: false, addEventListener: on };
  const window = { addEventListener: on };
  vm.runInNewContext(source, {
    document,
    window,
    crypto: { randomUUID: () => "mobile-request" },
    fetch: async (_url, options) => {
      posts.push(options.body);
      return post(posts.length);
    },
    setTimeout: (callback) => { queued.set(++timer, callback); return timer; },
    clearTimeout: (id) => queued.delete(id),
    setInterval: () => 1,
    clearInterval() {},
  });
  const agent = window.JavisInboxAgent;
  agent.mount(box, conv, {
    host: () => ({ querySelector: () => box }),
    conv: () => conv,
    esc: String,
    ic: () => "",
    time: () => "",
    fd: (value) => value,
    readStream: async (response) => response,
    api: async (url) => {
      if (!url.includes("?")) return { agent: { name: "Agent" }, messages: [] };
      reads.push(url);
      return receipt();
    },
  });
  await settle();
  return {
    document, posts, reads,
    state: agent._state(conv.id),
    messages: box.querySelector(".ag-msgs"),
    send(words) {
      box.querySelector(".ib-cin textarea").value = words;
      box.querySelector(".ag-send").onclick();
    },
    async fire(event) {
      await listeners.get(event)();
      await settle();
    },
    async poll() {
      const [id, callback] = queued.entries().next().value;
      queued.delete(id);
      callback();
      await settle();
    },
  };
}

test("return after a background disconnect reattaches to a running turn and shows its answer", async () => {
  let status = { state: "running" };
  let rejectStream;
  const ui = await panel({
    receipt: () => status,
    post: () => new Promise((_resolve, reject) => { rejectStream = reject; }),
  });
  ui.send("Review the follow-up");
  ui.document.hidden = true;
  rejectStream(new TypeError("network error"));
  await settle();
  assert.equal(ui.reads.length, 0);
  ui.document.hidden = false;
  await ui.fire("visibilitychange");
  assert.equal(ui.state.busy, true);
  assert.match(ui.reads[0], /request_id=mobile-request$/);
  status = finished;
  await ui.poll();
  assert.equal(ui.state.busy, false);
  assert.deepEqual(Array.from(ui.state.messages, (m) => m.text), ["Review the follow-up", "Saved answer"]);
  assert.equal(ui.posts.length, 1);
  assert.doesNotMatch(ui.messages.innerHTML, /network error|ag-retry/);
});

test("a late stream result does not append an answer already recovered on return", async () => {
  let resolveStream;
  const ui = await panel({
    receipt: () => finished,
    post: () => new Promise((resolve) => { resolveStream = resolve; }),
  });
  ui.send("Question");
  await ui.fire("pageshow");
  resolveStream(finished);
  await settle();
  assert.deepEqual(Array.from(ui.state.messages, (m) => m.text), ["Question", "Saved answer"]);
  assert.equal(ui.posts.length, 1);
});

test("an unconfirmed send keeps the question and only resends on an explicit retry with the same id", async () => {
  const ui = await panel({
    receipt: () => ({ state: "missing" }),
    post: (number) => number === 1 ? { lost: true } : { status: 200, body: finished.body },
  });
  ui.send("Keep these words");
  await settle();
  assert.match(ui.messages.innerHTML, /ag-retry/);
  assert.equal(ui.posts.length, 1);
  assert.equal(ui.state.messages[0].text, "Keep these words");
  const button = { classList: { contains: (name) => name === "ag-retry" } };
  await ui.messages.onclick({ target: { closest: () => button } });
  assert.equal(ui.posts.length, 2);
  assert.equal(ui.posts[0].request_id, ui.posts[1].request_id);
  assert.deepEqual(Array.from(ui.state.messages, (m) => m.text), ["Keep these words", "Saved answer"]);
});
