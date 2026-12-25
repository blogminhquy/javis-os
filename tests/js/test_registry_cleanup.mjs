/* The registry behind git.javisos.com keeps the newest images and never breaks one it keeps.
 *
 *     node tests/js/test_registry_cleanup.mjs
 *
 * tools/image/registry_cleanup.mjs runs inside the javisos-registry Worker, on the R2 bucket every Docker install pulls
 * from. No network here: a Map stands in for R2, with pages, delete limits and upload times like the real one.
 */
import crypto from "node:crypto";
import { cleanup, cleanupRoute, GRACE_MS, MIN_KEEP } from "../../tools/image/registry_cleanup.mjs";

let failed = 0;
function check(name, ok, detail = "") {
  console.log(`${ok ? "ok  " : "FAIL"} ${name}${ok ? "" : "  " + JSON.stringify(detail)}`);
  if (!ok) failed++;
}

const NOW = Date.UTC(2026, 11, 25, 5);
const HOUR = 3600 * 1000;
const sha = (text) => crypto.createHash("sha256").update(text).digest("hex");
const IMAGE = "application/vnd.oci.image.manifest.v1+json";
const LIST = "application/vnd.oci.image.index.v1+json";

class FakeR2 {
  constructor() {
    this.objects = new Map();
    this.calls = 0;
    this.failAt = Infinity;      // the call that dies, like a Worker cut short
    this.beforeCall = null;
  }

  put(key, text, uploaded) {
    this.objects.set(key, { text, uploaded: new Date(uploaded), size: Buffer.byteLength(text) });
  }

  step(kind) {
    this.calls++;
    if (this.beforeCall) this.beforeCall(kind, this.calls);
    if (this.calls >= this.failAt) throw new Error("cut short");
  }

  async list({ prefix, cursor }) {
    this.step("list");
    const keys = [...this.objects.keys()].filter((k) => k.startsWith(prefix)).sort();
    const from = cursor ? Number(cursor) : 0;
    const page = keys.slice(from, from + 7);
    const truncated = from + 7 < keys.length;
    return {
      objects: page.map((key) => ({ key, size: this.objects.get(key).size, uploaded: this.objects.get(key).uploaded })),
      truncated, ...(truncated ? { cursor: String(from + 7) } : {}),
    };
  }

  async get(key) {
    this.step("get");
    const o = this.objects.get(key);
    return o ? { text: async () => o.text } : null;
  }

  async delete(keys) {
    this.step("delete");
    const all = Array.isArray(keys) ? keys : [keys];
    if (all.length > 1000) throw new Error("R2 takes 1000 keys at most");
    for (const key of all) this.objects.delete(key);
  }
}

const blobKey = (hex) => "registry/blobs/sha256/" + hex;
const manifestKey = (repo, hex) => `registry/repos/${repo}/manifests/sha256/${hex}`;
const tagKey = (repo, tag) => `registry/repos/${repo}/tags/${tag}`;

function addBlob(r2, content, at) {
  const hex = sha(content);
  if (!r2.objects.has(blobKey(hex))) r2.put(blobKey(hex), content, at);
  return { digest: "sha256:" + hex, size: content.length };
}

function addManifest(r2, repo, doc, at) {
  const text = JSON.stringify(doc);
  r2.put(manifestKey(repo, sha(text)), text, at);
  return sha(text);
}

/** Push like tools/image/publish.py: blobs, then the manifest, then the tags. Returns the manifest's hex. */
function push(r2, repo, tags, layers, at) {
  const config = addBlob(r2, `config of ${repo} ${tags.join()} ${layers.join()}`, at);
  const doc = { mediaType: IMAGE, config, layers: layers.map((l) => addBlob(r2, l, at)) };
  const hex = addManifest(r2, repo, doc, at);
  for (const tag of tags) r2.put(tagKey(repo, tag), "sha256:" + hex, at);
  return hex;
}

/** What `docker pull repo:tag` would need and not find. */
function missingFor(r2, repo, tag) {
  const read = (hex) => {
    const o = r2.objects.get(manifestKey(repo, hex));
    if (!o) return ["manifest " + hex];
    const doc = JSON.parse(o.text);
    if (doc.manifests) return doc.manifests.flatMap((c) => read(c.digest.slice(7)));
    return [doc.config, ...doc.layers].filter((b) => !r2.objects.has(blobKey(b.digest.slice(7)))).map((b) => b.digest);
  };
  const t = r2.objects.get(tagKey(repo, tag));
  return t ? read(t.text.slice(7)) : ["tag " + tag];
}

const tagsOf = (r2, repo) => [...r2.objects.keys()].filter((k) => k.startsWith(tagKey(repo, "")))
  .map((k) => k.slice(tagKey(repo, "").length)).sort();
const broken = (r2) => ["javis-os", "muse-gateway"].flatMap((repo) =>
  tagsOf(r2, repo).flatMap((tag) => missingFor(r2, repo, tag).map((what) => `${repo}:${tag} ${what}`)));

/** Twelve releases ten hours apart, 0.8.0 to 0.19.0, the newest also `latest`; base layers shared by all of them, one
 *  layer of the very first shared with another repository only, and the rest of the bucket beside it. */
const OTHER_KEYS = ["javis-os.git/HEAD", "raw/javis-os/VERSION", "store/index.json", "dl/desktop/JavisOS-Setup.exe",
                    "_sync/github.json"];
function releases() {
  const r2 = new FakeR2();
  for (const key of OTHER_KEYS) r2.put(key, "not an image", NOW - 90 * 24 * HOUR);
  push(r2, "muse-gateway", ["0.1.0", "latest"], ["layer of 0.8.0 only"], NOW - 500 * HOUR);
  for (let i = 0; i < 12; i++) {
    const tags = [`0.${8 + i}.0`, ...(i === 11 ? ["latest"] : [])];
    push(r2, "javis-os", tags, ["debian", "node", i < 6 ? "cli one" : "cli two", `layer of 0.${8 + i}.0 only`,
                                `code of 0.${8 + i}.0`], NOW - (11 - i) * 10 * HOUR);
  }
  return r2;
}
const KEPT = ["0.10.0", "0.11.0", "0.12.0", "0.13.0", "0.14.0", "0.15.0", "0.16.0", "0.17.0", "0.18.0", "0.19.0"];
const has = (r2, content) => r2.objects.has(blobKey(sha(content)));

// 1. The ten highest version numbers stay, not the ten first by name (0.8.0 sorts after 0.19.0 as text).
{
  const r2 = releases();
  const planned = await cleanup(r2, "javis-os", { keep: 10, dryRun: true, now: NOW });
  check("a dry run deletes nothing", r2.objects.size === releases().objects.size);
  const done = await cleanup(r2, "javis-os", { keep: 10, now: NOW });
  check("the ten newest versions and latest stay", tagsOf(r2, "javis-os").join() === [...KEPT, "latest"].sort().join(),
        tagsOf(r2, "javis-os"));
  check("the two oldest are named as removed", done.removed_tags.join() === "0.9.0,0.8.0", done.removed_tags);
  check("their manifests, configs and own layers are gone", done.removed_manifests === 2 && !has(r2, "code of 0.8.0")
        && !has(r2, "code of 0.9.0") && !has(r2, "layer of 0.9.0 only") && done.removed_blobs === 5, done);
  check("layers the kept versions share stay", has(r2, "debian") && has(r2, "node") && has(r2, "cli one"));
  check("a layer only another repository still uses stays", has(r2, "layer of 0.8.0 only"));
  check("every image left is whole, in every repository", !broken(r2).length && !done.missing_blobs.length, broken(r2));
  check("the code backup, store and downloads are untouched", OTHER_KEYS.every((k) => r2.objects.has(k)));
  check("a dry run says what the real run then does",
        JSON.stringify({ ...planned, dry_run: false }) === JSON.stringify(done), [planned, done]);
  const size = r2.objects.size;
  const again = await cleanup(r2, "javis-os", { keep: 10, now: NOW });
  check("a second run finds nothing to do", r2.objects.size === size && !again.removed_tags.length && !again.removed_blobs);
}

// 2. Fewer images than the number to keep: nothing goes.
{
  const r2 = releases();
  const done = await cleanup(r2, "muse-gateway", { keep: 10, now: NOW });
  check("a small repository keeps all its tags", tagsOf(r2, "muse-gateway").length === 2 && !done.removed_tags.length
        && !done.removed_blobs && r2.objects.size === releases().objects.size, done);
}

// 3. A push in progress looks unused: its blobs, then its manifest without a tag, stay until they are a day old.
{
  const r2 = releases();
  addBlob(r2, "layer uploaded an hour ago", NOW - HOUR);
  const config = addBlob(r2, "config uploaded an hour ago", NOW - HOUR);
  const hex = addManifest(r2, "javis-os", { mediaType: IMAGE, config, layers: [addBlob(r2, "debian", NOW)] }, NOW - HOUR);
  const done = await cleanup(r2, "javis-os", { keep: 10, now: NOW });
  check("fresh blobs and a fresh manifest without a tag stay", has(r2, "layer uploaded an hour ago")
        && has(r2, "config uploaded an hour ago") && r2.objects.has(manifestKey("javis-os", hex)));
  check("the free fresh blob is counted as waiting", done.waiting_blobs === 1, done);
  await cleanup(r2, "javis-os", { keep: 10, now: NOW + GRACE_MS });
  check("a push that never finished goes a day later", !has(r2, "layer uploaded an hour ago")
        && !has(r2, "config uploaded an hour ago") && !r2.objects.has(manifestKey("javis-os", hex)) && has(r2, "debian"));
}

// 4. Many releases in one day: the tag goes at once, the bytes when they are a day old.
{
  const r2 = new FakeR2();
  for (let i = 0; i < 11; i++) push(r2, "javis-os", [`1.0.${i}`], ["debian", `code ${i}`], NOW - (11 - i) * HOUR);
  await cleanup(r2, "javis-os", { keep: 10, now: NOW });
  check("the eleventh version loses its tag the same day", tagsOf(r2, "javis-os").length === 10 && has(r2, "code 0"));
  await cleanup(r2, "javis-os", { keep: 10, now: NOW + GRACE_MS - 11 * HOUR });
  check("and its bytes a day after it was pushed", !has(r2, "code 0") && has(r2, "code 1") && !broken(r2).length, broken(r2));
}

// 5. latest is never taken from under the installs, even when it points at an old version.
{
  const r2 = releases();
  r2.put(tagKey("javis-os", "latest"), r2.objects.get(tagKey("javis-os", "0.8.0")).text, NOW);
  const done = await cleanup(r2, "javis-os", { keep: 10, now: NOW });
  check("the version latest points at stays with it", tagsOf(r2, "javis-os").includes("0.8.0") && !broken(r2).length
        && done.removed_tags.join() === "0.9.0", done.removed_tags);
}

// 6. Manifest lists (one tag, several platforms) are followed.
{
  const r2 = releases();
  const child = push(r2, "javis-os", [], ["arm layer"], NOW - 60 * HOUR);
  const oldChild = push(r2, "javis-os", [], ["old arm layer"], NOW - 200 * HOUR);
  const list = (hex) => ({ mediaType: LIST, manifests: [{ mediaType: IMAGE, digest: "sha256:" + hex, size: 1 }] });
  r2.put(tagKey("javis-os", "0.20.0"), "sha256:" + addManifest(r2, "javis-os", list(child), NOW - 60 * HOUR), NOW - 60 * HOUR);
  r2.put(tagKey("javis-os", "0.1.0"), "sha256:" + addManifest(r2, "javis-os", list(oldChild), NOW - 200 * HOUR), NOW - 200 * HOUR);
  await cleanup(r2, "javis-os", { keep: 10, now: NOW });
  check("an image behind a kept list stays whole", tagsOf(r2, "javis-os").includes("0.20.0") && has(r2, "arm layer")
        && !broken(r2).length, broken(r2));
  check("an old list goes with the image behind it", !has(r2, "old arm layer")
        && !r2.objects.has(manifestKey("javis-os", oldChild)) && !tagsOf(r2, "javis-os").includes("0.1.0"));
}

// 7. Anything it does not understand stops it before the first delete.
for (const [name, spoil] of [
  ["a manifest that is not JSON", (r2) => r2.put(manifestKey("muse-gateway", "a".repeat(64)), "<html>", NOW)],
  ["a manifest of an unknown kind", (r2) => r2.put(manifestKey("javis-os", "b".repeat(64)), "{}", NOW)],
  ["a layer with an unknown digest", (r2) => r2.put(manifestKey("muse-gateway", "c".repeat(64)),
    JSON.stringify({ config: { digest: "sha512:00" }, layers: [] }), NOW)],
  ["a kept tag without its manifest", (r2) => r2.put(tagKey("javis-os", "0.30.0"), "sha256:" + "d".repeat(64), NOW)],
  ["an unknown key among the repositories", (r2) => r2.put("registry/repos/javis-os/other", "x", NOW)],
]) {
  const r2 = releases();
  spoil(r2);
  const before = [...r2.objects.keys()].join();
  const error = await cleanup(r2, "javis-os", { keep: 10, now: NOW }).then(() => null, (e) => e);
  check(`${name}: refuses and deletes nothing`, error && [...r2.objects.keys()].join() === before, String(error));
}

// 8. Cut short at any call: every tag still there is whole, and the next run ends where an undisturbed one does.
{
  const whole = releases();
  await cleanup(whole, "javis-os", { keep: 10, now: NOW });
  const want = [...whole.objects.keys()].sort().join();
  const calls = whole.calls;
  const wrong = [];
  for (let at = 1; at <= calls; at++) {
    const r2 = releases();
    r2.failAt = at;
    const error = await cleanup(r2, "javis-os", { keep: 10, now: NOW }).then(() => null, (e) => e);
    if (!error || broken(r2).length) wrong.push([at, "after the cut", ...broken(r2)]);
    r2.failAt = Infinity;
    await cleanup(r2, "javis-os", { keep: 10, now: NOW });
    if ([...r2.objects.keys()].sort().join() !== want) wrong.push([at, "after the next run"]);
  }
  check(`cut short at each of its ${calls} calls, nothing breaks and the next run finishes`, calls > 20 && !wrong.length, wrong);
}

// 9. An image pushed while it runs, reusing a blob that was free when it started.
{
  const r2 = releases();
  let pushed = false;
  r2.beforeCall = (kind) => {
    if (kind !== "delete" || pushed) return;
    pushed = true;
    push(r2, "javis-os", ["0.20.0", "latest"], ["debian", "code of 0.8.0"], NOW);
  };
  await cleanup(r2, "javis-os", { keep: 10, now: NOW });
  check("the blob the new image reuses stays", pushed && has(r2, "code of 0.8.0") && !broken(r2).length, broken(r2));
}

// 10. A kept image that is already missing a layer is reported.
{
  const r2 = releases();
  r2.objects.delete(blobKey(sha("code of 0.15.0")));
  const done = await cleanup(r2, "javis-os", { keep: 10, now: NOW });
  check("a layer missing from a kept image is named", done.missing_blobs.join() === sha("code of 0.15.0"), done.missing_blobs);
}

// 11. The Worker's route.
{
  const call = async (r2, query) => {
    const url = "https://git.javisos.com/_push/cleanup/javis-os" + query;
    const r = await cleanupRoute(new Request(url, { method: "POST" }), { MIRROR: r2 }, "javis-os");
    return [r.status, await r.json()];
  };
  for (const query of ["", "?keep=0", "?keep=" + (MIN_KEEP - 1), "?keep=ten", "?keep=-10", "?keep=5.5"]) {
    const r2 = releases();
    const [status] = await call(r2, query);
    check(`"${query}" is refused before the bucket is read`, status === 400 && r2.calls === 0, status);
  }
  const r2 = releases();
  const [dryStatus, dry] = await call(r2, "?keep=10&dry_run=1");
  check("a dry run over HTTP deletes nothing", dryStatus === 200 && dry.dry_run && dry.removed_tags.length === 2
        && r2.objects.size === releases().objects.size, dry);
  const [status, done] = await call(r2, "?keep=10");
  check("the real call does", status === 200 && !done.dry_run && tagsOf(r2, "javis-os").length === 11, done);
}

if (failed) {
  console.log(`\nFAIL - test_registry_cleanup: ${failed}`);
  process.exit(1);
}
console.log("\nOK - test_registry_cleanup: all pass");
