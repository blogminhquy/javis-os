/* A folder download says it is zipping until the download really starts (owner, 2026-12-14).

       node tests/js/test_folder_download.js

   The server builds the whole .zip before it sends the first byte, and until then the browser shows nothing: a big
   folder looked like a lost tap for seconds or minutes. The toolbar button did say "Zipping", but only while the
   folder was being measured, and on a phone that button sits inside a closed menu. Now one note covers the whole
   wait, from every place that starts a folder download, and leaves when the server's marker cookie shows up. */
const fs = require("fs");
const path = require("path");
const ROOT = path.join(__dirname, "../..");
const read = (rel) => fs.readFileSync(path.join(ROOT, rel), "utf8");

let fails = 0;
function check(name, ok, extra) {
  console.log((ok ? "ok   " : "FAIL ") + name + (!ok && extra !== undefined ? "  [" + String(extra).slice(0, 300) + "]" : ""));
  if (!ok) fails++;
}

const FD = require(path.join(ROOT, "dashboard", "folder-download.js"));

// ---- a small page to run start() in ----
function page(opt) {
  opt = opt || {};
  const nodes = {};
  const doc = {
    cookie: "",
    body: { appendChild(n) { n.parentNode = doc.body; nodes[n.id] = n; }, removeChild(n) { n.parentNode = null; delete nodes[n.id]; } },
    getElementById: (id) => nodes[id] || null,
    createElement: () => ({ attrs: {}, setAttribute(k, v) { this.attrs[k] = v; }, textContent: "", parentNode: null }),
  };
  const cookieWrites = [];
  Object.defineProperty(doc, "cookie", { get: () => doc._cookie || "", set: (v) => { cookieWrites.push(v); if (/Max-Age=0/.test(v)) doc._cookie = ""; } });
  const timers = [];
  const win = {
    navigator: opt.navigator || { userAgent: "Mozilla/5.0 (X11; Linux x86_64)", platform: "Linux", maxTouchPoints: 0 },
    t: (k, v) => k + (v ? "(" + Object.keys(v).map(x => x + "=" + v[x]).join(",") + ")" : ""),
    alerts: [], alert(m) { win.alerts.push(m); },
    confirms: [], confirm(m) { win.confirms.push(m); return opt.confirm !== false; },
    fetch: async (url) => { win.fetched.push(url); if (opt.fetchThrows) throw new Error("offline"); if (opt.hold) await opt.hold; return { json: async () => (opt.badJson ? Promise.reject(new Error("x")) : opt.probe) }; },
    fetched: [],
    setInterval(fn, ms) { timers.push({ fn, ms, on: true }); return timers.length; },
    clearInterval(id) { if (timers[id - 1]) timers[id - 1].on = false; },
  };
  const went = [];
  return { doc, win, timers, went, cookieWrites, nodes,
    tick() { timers.filter(t => t.on).forEach(t => t.fn()); },
    args(name) { return { url: "/files/zip?brain=b&path=x", name: name || "Tai lieu", go: (u) => went.push(u), win, doc }; } };
}

(async () => {
  // ---- 1. the normal run ----
  let p = page({ probe: { ok: true, files: 12, bytes: 5 * 1048576 } });
  let res = await FD.start(p.args());
  let note = p.nodes.dlNote;
  check("the folder is measured first", p.win.fetched.join() === "/files/zip?brain=b&path=x&probe=1", p.win.fetched.join());
  check("start() reports that the download was started", res === "started", res);
  check("a note is on the screen, a status for a screen reader", !!note && note.className === "mp-toast dl-note" && note.attrs.role === "status");
  check("it names the folder, the number of files and the size", note.textContent === "cs.dl_zipping(ten=Tai lieu,so=12,mb=5.0)", note.textContent);
  const token = (/&t=([a-z0-9]+)$/.exec(p.went[0] || "") || [])[1] || "";
  check("the download is asked for once, with a token", p.went.length === 1 && p.went[0].startsWith("/files/zip?brain=b&path=x&t=") && token.length === 8, p.went.join());
  check("the token is one the server accepts", /^[a-z0-9]{4,16}$/.test(token) && /_ZIP_TOKEN_RE = re\.compile\(r"\[a-z0-9\]\{4,16\}"\)/.test(read("server/main.py")), token);
  check("the page looks for the marker twice a second", p.timers.length === 1 && p.timers[0].ms === 500);
  p.tick();
  check("the note stays while the server is still zipping", !!p.nodes.dlNote);
  p.doc._cookie = "other=1; " + FD.cookieName(token) + "=1";
  p.tick();
  check("it leaves when the marker cookie shows up", !p.nodes.dlNote);
  check("the watch stops", p.timers[0].on === false);
  check("and the marker is cleared", p.cookieWrites.length === 1 && p.cookieWrites[0] === "jvdl_" + token + "=; Max-Age=0; path=/", p.cookieWrites.join("|"));

  // ---- 2. the cookie test is exact ----
  check("a cookie for another token does not count", !FD.hasCookie("jvdl_abc123456=1", "abc12345") && !FD.hasCookie("xjvdl_abc12345=1", "abc12345"));
  check("a cookie anywhere in the list counts", FD.hasCookie("a=1; jvdl_abc12345=1; b=2", "abc12345") && FD.hasCookie("jvdl_abc12345=1", "abc12345"));
  check("no cookies at all is a plain no", !FD.hasCookie("", "abc12345") && !FD.hasCookie(undefined, "abc12345"));
  const tokens = Array.from({ length: 200 }, () => FD.newToken());
  check("every token has the shape the server accepts", tokens.every(t => /^[a-z0-9]{8}$/.test(t)), tokens.find(t => !/^[a-z0-9]{8}$/.test(t)));
  check("sizes read naturally", FD.megabytes(0) === "0.0" && FD.megabytes(5 * 1048576) === "5.0" && FD.megabytes(150000000) === "143" && FD.megabytes("x") === "0.0");

  // ---- 3. the ways it ends early ----
  p = page({ probe: { ok: true, files: 0, bytes: 0 } });
  res = await FD.start(p.args("Rong"));
  check("an empty folder: said in words, no note left, nothing downloaded",
    res === "empty" && p.win.alerts.join() === "cs.dl_empty(ten=Rong)" && !p.nodes.dlNote && p.went.length === 0, res + " " + p.win.alerts.join());
  p = page({ probe: { error: "Too big" } });
  res = await FD.start(p.args());
  check("the server's refusal is shown as it is", res === "error" && p.win.alerts.join() === "Too big" && !p.nodes.dlNote && p.went.length === 0);
  p = page({ fetchThrows: true });
  res = await FD.start(p.args());
  check("a network failure is said, no note left", res === "error" && p.win.alerts.join() === "cs.dl_read_erroffline" && !p.nodes.dlNote, p.win.alerts.join());
  p = page({ badJson: true });
  res = await FD.start(p.args("X"));
  check("an answer that is not JSON counts as an empty folder, as before", res === "empty" && p.win.alerts.join() === "cs.dl_empty(ten=X)");
  p = page({ probe: { ok: true, files: 900, bytes: 300 * 1048576 }, confirm: false });
  res = await FD.start(p.args("Nang"));
  check("a folder over 200 MB asks first, and No downloads nothing",
    res === "declined" && p.win.confirms.join() === "cs.dl_confirm(ten=Nang,so=900,mb=300)" && p.went.length === 0 && !p.nodes.dlNote, res + " " + p.win.confirms.join());
  p = page({ probe: { ok: true, files: 900, bytes: 300 * 1048576 } });
  res = await FD.start(p.args("Nang"));
  check("Yes downloads it", res === "started" && p.went.length === 1 && !!p.nodes.dlNote);
  p.nodes.dlNote.onclick();
  check("a tap on the note puts it away", !p.nodes.dlNote && p.timers[0].on === false);

  // ---- 4. two taps ----
  let release; const hold = new Promise(r => { release = r; });
  p = page({ probe: { ok: true, files: 3, bytes: 1048576 }, hold });
  const first = FD.start(p.args());
  await Promise.resolve();
  check("the note is up while the folder is being measured", !!p.nodes.dlNote && p.nodes.dlNote.textContent === "cs.fm_zipping");
  const second = await FD.start(p.args());
  check("a second tap during the measuring does nothing", second === "busy" && p.win.fetched.length === 1);
  release();
  check("the first one goes on", (await first) === "started" && p.went.length === 1);
  const third = await FD.start(p.args("Khac"));
  check("a new download after that takes over the note", third === "started" && p.went.length === 2 && p.timers[0].on === false && p.timers[1].on === true
    && p.nodes.dlNote.textContent === "cs.dl_zipping(ten=Khac,so=3,mb=1.0)", p.nodes.dlNote && p.nodes.dlNote.textContent);
  p.nodes.dlNote.onclick();

  // ---- 5. it never stays for good ----
  const realNow = Date.now;
  p = page({ probe: { ok: true, files: 3, bytes: 1048576 } });
  await FD.start(p.args());
  let now = realNow();
  Date.now = () => now;
  now += 9 * 60 * 1000; p.tick();
  check("nine minutes without the marker: still waiting", !!p.nodes.dlNote);
  now += 2 * 60 * 1000; p.tick();
  check("after ten minutes the note leaves on its own", !p.nodes.dlNote);
  Date.now = realNow;
  p = page({ probe: { ok: true, files: 3, bytes: 1048576 }, navigator: { userAgent: "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)", platform: "iPhone", maxTouchPoints: 5 } });
  await FD.start(p.args());
  now = realNow(); Date.now = () => now;
  now += 3000; p.tick();
  const at3 = !!p.nodes.dlNote;
  now += 2000; p.tick();
  check("on an iPhone, where the .zip opens in a window over the app, it stays a few seconds only", at3 && !p.nodes.dlNote);
  Date.now = realNow;
  check("an iPad that says it is a Mac is told apart from a real Mac",
    FD.isIOS({ userAgent: "Macintosh", platform: "MacIntel", maxTouchPoints: 5 }) && !FD.isIOS({ userAgent: "Macintosh", platform: "MacIntel", maxTouchPoints: 0 }) && !FD.isIOS(undefined));

  // ---- 6. the wiring ----
  const con = read("dashboard/console.js");
  check("console.js hands every folder download to the lazy file",
    /const _dlFolder = \(rel, name\) => _goiNhom\("folderdl", \(\) => window\.JavisFolderDownload\.start\(\{ url: _dlZipUrl\(rel\), name, go: _dlGo \}\)\);/.test(con));
  check("the toolbar button no longer swaps its own text", /el\.querySelector\("#fmZipCur"\)\.onclick = \(\) => _dlFolder\(cur, cur\.split\("\/"\)\.pop\(\) \|\| "brain"\);/.test(con)
    && !/b\.textContent = window\.t\("cs\.fm_zipping"\)/.test(con));
  check("the folder row and the Vault tree use the same entry", (con.match(/_dlFolder\(rel, it\.name\)/g) || []).length >= 2);
  const html = read("dashboard/index.html");
  const lazy = JSON.parse((html.match(/<script id="javis-lazy" type="application\/json">([\s\S]*?)<\/script>/) || [])[1] || "{}");
  check("the file is a lazy group, not start-up code", (lazy.folderdl || []).join() === "/static/folder-download.js?v=1" && !/<script[^>]*folder-download\.js/.test(html));
  const css = read("dashboard/console.css");
  check("the note can be tapped, and shows a turning ring", /\.mp-toast\.dl-note \{[^}]*pointer-events: auto;/.test(css) && /\.mp-toast\.dl-note::before \{[^}]*animation: dlSpin/.test(css));
  for (const lang of ["vi", "en"]) {
    const d = JSON.parse(read("dashboard/i18n/" + lang + ".json"));
    const s = d["cs.dl_zipping"] || "";
    check("the note's text is in the " + lang + " dictionary, with its three blanks", ["{ten}", "{so}", "{mb}"].every(k => s.includes(k)) && s.length <= 100 && !!d["cs.fm_zipping"], s);
  }

  console.log(fails ? "\n" + fails + " FAILED" : "\nALL PASS");
  process.exit(fails ? 1 : 0);
})();
