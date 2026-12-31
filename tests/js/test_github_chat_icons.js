// Exercise the sidebar decorator with the same row shape in history and search.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const dashboard = path.join(__dirname, "../../dashboard");
const labels = require(path.join(dashboard, "i18n/vi.json"));
const window = {t: key => labels[key]};
const document = {
  readyState: "loading", addEventListener() {},
  createElement() {
    return {set innerHTML(html) {
      this.firstChild = {html, href: html.match(/href="([^"]+)"/)?.[1], addEventListener(k, f) { this[k] = f; }};
    }};
  }
};
const icons = {local: {state: "merged"}, cloud: {github_path: "org/app/pull/12", ci: "red", pr: 12}};
const fetch = async () => ({json: async () => ({icons})});
vm.runInNewContext(fs.readFileSync(path.join(dashboard, "github-connect.js"), "utf8"), {document, window, fetch});

function row(id, onCloud) {
  const text = {}, cloud = onCloud ? {nextSibling: text} : null;
  const nodes = cloud ? [cloud, text] : [text];
  const title = {
    get firstChild() { return nodes[0]; },
    querySelector: key => key === ".ci-cloud" && cloud,
    insertBefore(el, before) {
      assert.equal(before, text);
      el.remove = () => nodes.splice(nodes.indexOf(el), 1);
      nodes.splice(nodes.indexOf(before), 0, el);
    }
  };
  return {nodes, getAttribute: () => id, querySelector: key => key === ".ci-title" ? title : nodes.find(n => n.html)};
}

(async () => {
  const local = row("local"), cloud = row("cloud", true), empty = row("empty", true);
  const list = {querySelectorAll: () => [local, cloud, empty]};
  const refresh = async () => {
    window.JavisGithubRepos.decorate(list);
    await new Promise(resolve => setImmediate(resolve));
  };
  await refresh();
  assert.match(local.nodes[0].html, /gh-merged/);
  assert.equal(typeof local.nodes[0].keydown, "function");
  assert.equal(empty.nodes.length, 2);
  const link = cloud.nodes[1];
  assert.equal(link.href, "https://github.com/org/app/pull/12");
  assert.match(link.html, /gh-broken/);
  assert.ok(link.html.includes(labels["execution.ci_red"]));
  let stopped = false;
  link.click({stopPropagation() { stopped = true; }});
  assert.ok(stopped);
  icons.cloud.ci = "merged";
  delete icons.local;
  await refresh();
  assert.equal(local.nodes.length, 1);
  assert.equal(cloud.nodes.length, 3);
  assert.match(cloud.nodes[1].html, /gh-merged/);
  console.log("GitHub status before chat titles, cloud links and updates OK");
})().catch(e => { console.error(e); process.exitCode = 1; });
