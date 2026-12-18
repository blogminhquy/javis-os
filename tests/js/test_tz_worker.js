const assert = require("node:assert/strict");
const vm = require("node:vm");
const source = require("node:fs").readFileSync(require("node:path").join(__dirname, "../../dashboard/tz-picker.js"), "utf8");

async function run() {
  let started = 0, stopped = 0, worker;
  class Worker {
    constructor() { started++; worker = this; }
    terminate() { stopped++; }
  }
  function picker(Worker) {
    const window = {Worker};
    vm.runInNewContext(source, {window, Worker, setTimeout, clearTimeout});
    return window.JavisTz;
  }
  const expected = picker().options("Asia/Ho_Chi_Minh");
  const t = picker(Worker);
  assert.equal(typeof t.prepare, "function", "timezone preparation must not block the first paint");
  const a = t.prepare(), b = t.prepare();
  assert.equal(started, 1, "shared by simultaneous renderers");
  vm.runInNewContext(source, {self: {postMessage(data) { worker.onmessage({data}); }}});
  await Promise.all([a,b]);
  assert.equal(stopped, 1);
  assert.equal(t.options("Asia/Ho_Chi_Minh"), expected);
  await t.prepare();
  assert.equal(started, 1);
  const fallback = picker(Worker);
  const ready = fallback.prepare();
  worker.onerror({preventDefault() {}});
  await ready;
  assert.equal(stopped, 2);
  assert.equal(fallback.options("Asia/Ho_Chi_Minh"), expected);
  const blocked = picker(class { constructor() { throw new Error("blocked"); } });
  await blocked.prepare();
  assert.equal(blocked.options("Asia/Ho_Chi_Minh"), expected);
}
run().catch(e => {console.error(e); process.exitCode = 1;});
