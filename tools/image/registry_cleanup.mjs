// Drops old images from the Docker registry behind git.javisos.com, so its R2 bucket stops growing with every release.
//
// Part of the javisos-registry Worker: its worker.js, kept on Cloudflare, imports this file and answers
// POST /_push/cleanup/<repository>?keep=<n>[&dry_run=1] with cleanupRoute(). tools/image/cleanup.py calls it at the end
// of publish-image.yml. Changing this file changes nothing until the Worker is deployed with it.
//
// What goes, in this order, so a run cut short anywhere leaves no tag without its manifest and no manifest without its
// blobs, and the next run finishes the work:
//   1. version tags (x.y.z) of the repository past the `keep` highest numbers. Every other tag (latest) stays, and so
//      does a version that is the same image as a kept tag.
//   2. manifests of the repository that no kept tag reaches, directly or through a manifest list
//   3. blobs that no manifest left in ANY repository names: layers are shared between versions and repositories
// A push uploads its blobs first, then the manifest, then the tags, so until its last step it looks unused. That is why
// 2 and 3 leave everything younger than GRACE_MS alone.
// Every manifest must be readable before the first delete: anything unexpected throws and nothing is deleted.
// Only registry/ is read or written. The bucket also holds the backup of the code, the store files and the downloads.

const REPOS = "registry/repos/";
const BLOBS = "registry/blobs/sha256/";
const VERSION = /^(\d+)\.(\d+)\.(\d+)$/;
const DELETE_MAX = 1000;       // keys R2 takes in one delete call

export const GRACE_MS = 24 * 3600 * 1000;
export const MIN_KEEP = 5;     // a slip in the caller must not empty the registry

async function listAll(bucket, prefix) {
  const objects = [];
  let cursor;
  do {
    const page = await bucket.list({ prefix, cursor });
    objects.push(...page.objects);
    cursor = page.truncated ? page.cursor : undefined;
  } while (cursor);
  return objects;
}

async function deleteAll(bucket, keys) {
  for (let i = 0; i < keys.length; i += DELETE_MAX) await bucket.delete(keys.slice(i, i + DELETE_MAX));
}

async function readText(bucket, key) {
  const object = await bucket.get(key);
  if (!object) throw new Error(key + " is listed but cannot be read");
  return (await object.text()).trim();
}

function hexOf(digest, where) {
  if (!/^sha256:[a-f0-9]{64}$/.test(digest || "")) throw new Error("unexpected digest " + digest + " in " + where);
  return digest.slice(7);
}

/** What a manifest names: its config and layers, or the manifests in a manifest list. */
function readManifest(text, key) {
  const doc = JSON.parse(text);
  const isList = Array.isArray(doc.manifests);
  if (!isList && !(doc.config && Array.isArray(doc.layers))) throw new Error("unknown kind of manifest: " + key);
  const named = isList ? doc.manifests : [doc.config, ...doc.layers];
  return { isList, names: named.map((entry) => hexOf(entry && entry.digest, key)) };
}

/** Tags and manifests of every repository. manifests: key -> { repository, hex, uploaded, isList, names }. */
async function readRepositories(bucket) {
  const tags = [];
  const manifests = new Map();
  for (const { key, uploaded } of await listAll(bucket, REPOS)) {
    const path = key.slice(REPOS.length);
    const manifest = path.match(/^(.+)\/manifests\/sha256\/([a-f0-9]{64})$/);
    const tag = path.match(/^(.+)\/tags\/([^/]+)$/);
    if (manifest) {
      manifests.set(key, { repository: manifest[1], hex: manifest[2], uploaded: +uploaded,
        ...readManifest(await readText(bucket, key), key) });
    } else if (tag) {
      tags.push({ key, repository: tag[1], name: tag[2], hex: hexOf(await readText(bucket, key), key) });
    } else {
      throw new Error("unexpected key " + key);
    }
  }
  return { tags, manifests };
}

function byNewestVersion(a, b) {
  const x = a.name.match(VERSION);
  const y = b.name.match(VERSION);
  return y[1] - x[1] || y[2] - x[2] || y[3] - x[3];
}

function splitTags(tags, keep) {
  const versions = tags.filter((t) => VERSION.test(t.name)).sort(byNewestVersion);
  const past = new Set(versions.slice(keep));
  const kept = tags.filter((t) => !past.has(t));
  const keptImages = new Set(kept.map((t) => t.hex));
  const old = [...past].filter((t) => !keptImages.has(t.hex));
  return { old, kept: tags.filter((t) => !old.includes(t)) };
}

/** Keys of the repository's manifests that no kept tag reaches and that are not part of a push still going on. */
function unusedManifests(manifests, repository, keptTags, youngest) {
  const own = new Map([...manifests].filter(([, m]) => m.repository === repository).map(([key, m]) => [m.hex, { key, ...m }]));
  const reached = new Set();
  const next = keptTags.map((t) => t.hex);
  for (const m of own.values()) if (m.uploaded > youngest) next.push(m.hex);
  while (next.length) {
    const hex = next.pop();
    if (reached.has(hex)) continue;
    const m = own.get(hex);
    if (!m) throw new Error(repository + " needs manifest " + hex + ", which is not here");
    reached.add(hex);
    if (m.isList) next.push(...m.names);
  }
  return [...own.values()].filter((m) => !reached.has(m.hex)).map((m) => m.key);
}

/** Drop what the rules at the top of this file name, and say what went. dryRun: only say it. */
export async function cleanup(bucket, repository, { keep, dryRun = false, now = Date.now() }) {
  if (!Number.isInteger(keep) || keep < MIN_KEEP) throw new Error("keep must be a whole number from " + MIN_KEEP);
  const youngest = now - GRACE_MS;
  const before = await readRepositories(bucket);
  const { old, kept } = splitTags(before.tags.filter((t) => t.repository === repository), keep);
  if (!kept.length) throw new Error("no image in " + repository);
  const goneManifests = unusedManifests(before.manifests, repository, kept, youngest);
  if (!dryRun) {
    await deleteAll(bucket, old.map((t) => t.key));
    await deleteAll(bucket, goneManifests);
  }

  // Read again instead of trusting the first look: an image pushed meanwhile may use a blob that was free a moment ago.
  // Every manifest found now counts, one pushed back under a name dropped above included.
  const left = new Map(dryRun ? before.manifests : (await readRepositories(bucket)).manifests);
  if (dryRun) for (const key of goneManifests) left.delete(key);
  const named = new Set([...left.values()].flatMap((m) => (m.isList ? [] : m.names)));
  const blobs = await listAll(bucket, BLOBS);
  const unused = blobs.filter((o) => !named.has(o.key.slice(BLOBS.length)));
  const goneBlobs = unused.filter((o) => +o.uploaded <= youngest);
  if (!dryRun) await deleteAll(bucket, goneBlobs.map((o) => o.key));

  const here = new Set(blobs.map((o) => o.key.slice(BLOBS.length)));
  const size = (list) => list.reduce((sum, o) => sum + o.size, 0);
  return {
    repository, keep, dry_run: dryRun,
    kept: kept.map((t) => t.name),
    removed_tags: old.map((t) => t.name),
    removed_manifests: goneManifests.length,
    removed_blobs: goneBlobs.length,
    removed_bytes: size(goneBlobs),
    // Free, but younger than GRACE_MS: a later run takes them, unless a push turns out to need them.
    waiting_blobs: unused.length - goneBlobs.length,
    left_bytes: size(blobs) - size(goneBlobs),
    // Blobs a remaining image needs and the registry does not have. Never the work of this file: it says so out loud.
    missing_blobs: [...named].filter((hex) => !here.has(hex)),
  };
}

export async function cleanupRoute(req, env, repository) {
  const query = new URL(req.url).searchParams;
  const keep = Number(query.get("keep"));
  if (!Number.isInteger(keep) || keep < MIN_KEEP) {
    const message = "keep must be a whole number from " + MIN_KEEP;
    return Response.json({ errors: [{ code: "UNSUPPORTED", message }] }, { status: 400 });
  }
  return Response.json(await cleanup(env.MIRROR, repository, { keep, dryRun: query.get("dry_run") === "1" }));
}
