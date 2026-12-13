const fs = require('fs');
const assert = require('assert');
const path = require('path');
const source = fs.readFileSync(path.join(__dirname, '../../dashboard/console.js'), 'utf8');
// _vtAddFolder asks for the name and posts through two shared helpers (2026-12-13); they are run with it, for real.
const helpers = ['_fileOpError\\(url, fd\\)', '_askFileName\\(o, send\\)']
  .map(sig => source.match(new RegExp('  async function ' + sig + ' \\{[\\s\\S]*?\\n  \\}'))[0]).join('\n');
const fn = helpers + '\n' + source.match(/  async function _vtAddFolder\(rel, isDir\) \{[\s\S]*?\n  \}/)[0];
async function run(rel, isDir, name, ok = true, win = {t:k=>k}) {
  const calls = [], reveals = [], errors = [];
  const add = new Function('prompt','FormData','fbrain','fetch','_vtRevealInTree','alert','window',fn+';return _vtAddFolder')(
    () => name, FormData, () => 'brain', async (url, opts) => {
      calls.push({url, fields: Object.fromEntries(opts.body)});
      return {ok, json: async () => ok ? {ok:true} : {error:'Cannot create'}};
    }, async (...args) => reveals.push(args), msg => errors.push(msg), win);
  await add(rel, isDir); return {calls, reveals, errors};
}
(async () => {
  const folder = await run('brain/Parent', true, 'Child');
  assert.equal(folder.calls[0].url, '/files/mkdir');
  assert.deepStrictEqual(folder.calls[0].fields, {brain:'brain',path:'brain/Parent',name:'Child'});
  assert.deepStrictEqual(folder.reveals, [['brain/Parent/Child',true]]);
  const file = await run('brain/Parent/note.md', false, 'Sibling');
  assert.equal(file.calls[0].fields.path, 'brain/Parent');
  const cancel = await run('brain', true, null); assert.equal(cancel.calls.length,0);
  const error = await run('brain', true, 'Child', false);
  assert.equal(error.reveals.length,0); assert.deepStrictEqual(error.errors,['Cannot create']);
  // With the name box loaded (the normal case) the server's sentence goes back INTO the box, which stays open: no
  // browser alert, and nothing is revealed until a name is accepted.
  const shown = [];
  const box = ok => ({t:k=>k, JavisTextEdit:{open: async o => { const e = await o.save('Child'); shown.push(e); return !e; }}});
  const refused = await run('brain', true, 'unused', false, box());
  assert.deepStrictEqual(shown, ['Cannot create']); assert.equal(refused.reveals.length,0); assert.equal(refused.errors.length,0);
  const accepted = await run('brain/Parent', true, 'unused', true, box());
  assert.deepStrictEqual(accepted.reveals, [['brain/Parent/Child',true]]);
  console.log('OK create folder uses selected parent; cancellation and failures are safe');
})().catch(e=>{console.error(e);process.exit(1)});
