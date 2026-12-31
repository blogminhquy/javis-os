// The browser's own recognizer (Web Speech, vi-VN, what a computer shows in the box while speaking) over a list of clips.
import { chromium } from 'playwright-core'; import http from 'http'; import fs from 'fs'; import { spawn, execSync } from 'child_process';
const [,, list, shard, n] = process.argv; const rows = fs.readFileSync(list,'utf8').trim().split('\n').map(JSON.parse).filter((_, i) => i % n == shard);
const srv = http.createServer((q, s) => { s.setHeader('content-type','text/html'); s.end(fs.readFileSync('sr.html')); }).listen(8123);
const b = await chromium.launch({ channel: 'chrome', headless: false, args: ['--use-fake-ui-for-media-stream','--autoplay-policy=no-user-gesture-required'] });
const ctx = await b.newContext({ permissions: ['microphone'] }); const page = await ctx.newPage(); await page.goto('http://localhost:8123/');
console.log('CHROME', b.version());
for (const r of rows) { let res = {};
  for (let k = 0; k < 2; k++) {
    await page.evaluate(() => { window.started = false; });
    const p = page.evaluate(ms => window.go(ms), Math.round(r.sec*1000) + 2300);
    await page.waitForFunction(() => window.started, null, { timeout: 5000 }).catch(() => {});
    await new Promise(d => setTimeout(d, 400));
    spawn('paplay', ['--device=mic', r.path]); res = await p; if (res.text) break; }
  console.log('ROW ' + JSON.stringify({ e: 'chrome', id: r.id, hyp: res.text, err: res.err || undefined })); }
await b.close(); srv.close();
