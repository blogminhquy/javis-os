// The navbar bell, two stores kept apart on purpose: "Mine" = /inbox (results of background work, reports; read state
// on the server, a press goes back to the chat it answers) and "News" = /notifications (releases, community posts,
// read state on the server since 0.187.0). One merged list buried real results under changelog lines.
(function () {
  var READ_KEY = "javis.notifications.read";
  var INIT_KEY = "javis.notifications.initialized";
  // News items removed with their X (0.408.0). News comes from the changelog feed, so it cannot be deleted at the
  // source: this device remembers the ids and never shows them again, not even under "Show read".
  var HIDE_KEY = "javis.notifications.hidden";
  // `f` the filter (all, need, done, remind, news), `view` list / filtered (Javis Core kept them quiet) / filter (its
  // settings), `menu` the filter menu open, `pop` the notice whose ... menu is open.
  var state = { items: [], read: new Set(), loadedAt: 0, loading: false,
                thu: [], thuChuaDoc: 0, f: "all", view: "list", menu: false, pop: null, note: {}, policy: null,
                // 0.408.0 (owner: "read notices must hide, Mark all read must clear them"): the list shows unread only;
                // `xemDaDoc` is the "Show N read" link at the bottom, for this opening of the panel only.
                xemDaDoc: false, an: new Set(), flash: "" };
  // 0.403.0, Javis Core as the notification commander (docs/dev/2026-10-javis-core-chi-huy-thong-bao.md): notices its
  // rules kept quiet are `filtered`; the bell's filter menu shows them and Javis Core's settings (bell-panel.js).
  var FILTER_KEY = "javis.notifications.filter";
  function icon(n) { return typeof window.ic === "function" ? window.ic(n) : ""; }
  // Member bell (2026-12-17): its own items over /me/inbox, mark read only; no news, push, filter, reactions, delete.
  function member() { return !!(window.JavisAccount && window.JavisAccount.member()); }
  function loadAn() {
    try { state.an = new Set(JSON.parse(localStorage.getItem(HIDE_KEY) || "[]").map(String)); } catch (e) { state.an = new Set(); }
  }
  function saveAn() {
    // Newest 300 are plenty: the feed itself only carries the last few dozen.
    try { localStorage.setItem(HIDE_KEY, JSON.stringify(Array.from(state.an).slice(-300))); } catch (e) {}
  }
  // Dates follow the chosen language.
  function LOC() { return (window.JavisI18n && JavisI18n.locale()) || "vi-VN"; }

  function byId(id) { return document.getElementById(id); }
  function esc(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  function safeUrl(value) {
    var url = String(value || "").trim();
    return /^https?:\/\//i.test(url) ? url : "";
  }
  function loadRead() {
    try {
      var raw = JSON.parse(localStorage.getItem(READ_KEY) || "[]");
      state.read = new Set(Array.isArray(raw) ? raw.map(String) : []);
    } catch (e) { state.read = new Set(); }
  }
  function saveRead(moi) {
    try { localStorage.setItem(READ_KEY, JSON.stringify(Array.from(state.read).slice(-300))); } catch (e) {}
    // 0.187.0: the server keeps this account's read set, so every device agrees.
    if (moi && moi.length) guiDaDoc({ ids: moi });
  }
  function guiDaDoc(body) {
    try {
      return fetch("/notifications/read", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body) }).then(function (r) { return r.json(); }).catch(function () {});
    } catch (e) { return Promise.resolve(); }
  }
  // Read set from the server, merged with this browser's old local one (pushed up once).
  var daDocTuServer = null;
  function taiDaDoc() {
    if (daDocTuServer) return daDocTuServer;
    daDocTuServer = fetch("/notifications/read", { cache: "no-store" }).then(function (r) { return r.json(); })
      .then(function (d) {
        var sv = new Set(((d && d.read) || []).map(String));
        var chiMayNay = Array.from(state.read).filter(function (x) { return !sv.has(x); });
        sv.forEach(function (x) { state.read.add(x); });
        state.serverInit = !!(d && d.initialized);
        if (chiMayNay.length || (!state.serverInit && localStorage.getItem(INIT_KEY) === "1")) {
          state.serverInit = true;
          guiDaDoc({ ids: chiMayNay, initialized: true });
        }
      }).catch(function () {});
    return daDocTuServer;
  }
  function firstRun(items) {
    try {
      if (state.serverInit || localStorage.getItem(INIT_KEY) === "1") return;
      // A first opening keeps only important news unread, not the whole release history.
      items.forEach(function (item) {
        var important = item.priority === "high" &&
          (item.kind !== "update" || item.is_current || item.update_available);
        if (!important) state.read.add(String(item.id));
      });
      localStorage.setItem(INIT_KEY, "1");
      state.serverInit = true;
      saveRead();
      guiDaDoc({ ids: Array.from(state.read), initialized: true });
    } catch (e) {}
  }
  // An INSTALLED release never counts as unread (2026-08-12): releases that came out after "Read all" and were then
  // installed kept the bell ringing for a version already on the machine.
  function chuaDoc(item) {
    if (item.kind === "update" && item.installed) return false;
    return !state.read.has(String(item.id));
  }
  function unreadItems() {
    return state.items.filter(chuaDoc);
  }
  function markRead(id) {
    var moi = !state.read.has(String(id));
    state.read.add(String(id));
    saveRead(moi ? [String(id)] : null);
    render();
  }
  // 2026-11-29 (owner): one list with a filter. "Read all" reads what the filter shows: every kind, or the chosen one.
  function markAll() {
    state.xemDaDoc = false;
    var f = state.f, n = unreadOf(f);
    if (f === "all") {
      if (state.thuChuaDoc || state.thu.some(function (t) { return !t.read; })) {
        var ids = noteRead(state.thu);
        state.thuChuaDoc = 0;
        docThu({ all: true }, ids).then(render);   // read state of the inbox is on the server
      }
    } else readItems(state.thu.filter(function (x) { return !x.filtered && catOf(x) === f; }));
    if ((f === "all" || f === "news") && unreadItems().length) {
      state.items.forEach(function (item) { state.read.add(String(item.id)); });
      saveRead();
      guiDaDoc({ all: true });
    }
    state.flash = window.t("noti.read_done", { count: n });
    render();
  }
  // The four kinds of the filter (owner, 2026-11-29). News is the /notifications feed plus "Store has updates".
  var NEED = { question: 1, chatbot: 1, connection: 1, incident: 1, cost: 1 };
  function catOf(x) {
    if (x.source === "mytask" || x.source === "habit" || x.group === "reminder") return "remind";
    if (NEED[x.group] || x.level === "urgent") return "need";
    if (x.channel === "store:updates" || x.group === "update") return "news";
    return "done";
  }
  // Unread notices of a kind; "all" is the bell's own count.
  function unreadOf(f) {
    var news = f === "all" || f === "news" ? unreadItems().length : 0;
    if (f === "all") return news + state.thuChuaDoc;
    return news + state.thu.filter(function (x) { return !x.read && !x.filtered && catOf(x) === f; }).length;
  }
  // 2026-12-27: a press reads a notice at once, before the server answers. A load that left before the press and came
  // back after it still said "unread" and brought the notice back with its red dot, so every load is corrected with
  // what was read (`readHere`) or deleted (`goneHere`) on this page. A read that never reached the server
  // (`lostReads`) goes out again with the next load.
  var readHere = new Set(), lostReads = new Set(), goneHere = new Set(), readSeq = 0;
  // On this page only. Returns the ids that were unread.
  function noteRead(items) {
    var ids = [];
    items.forEach(function (x) {
      if (x.read) return;
      x.read = true;
      readHere.add(String(x.id));
      ids.push(x.id);
    });
    return ids;
  }
  function readItems(items) {
    var ids = noteRead(items);
    if (!ids.length) return;
    state.thuChuaDoc = Math.max(0, state.thuChuaDoc - ids.length);
    render();
    docThu({ ids: ids }, ids).then(render);
  }
  function readInboxItem(item) { readItems([item]); }
  // Notices about one customer chat open the same chat: pressing one reads them all.
  function sameTarget(item) {
    var ch = String(item.channel || "");
    if (!/^(?:chatbot-chat|me-inbox):[1-9]/.test(ch)) return [item];
    return [item].concat(state.thu.filter(function (x) { return x !== item && x.channel === ch; }));
  }
  function openUpdates() {
    closePanel();
    try {
      if (window.Alpine && Alpine.store("nav")) Alpine.store("nav").go("logs");
    } catch (e) {}
  }
  function openItem(item) {
    markRead(item.id);
    var action = item.action || (item.cta && item.cta.action);
    var url = safeUrl(item.cta && item.cta.url);
    if (url) {
      window.open(url, "_blank", "noopener");
      return;
    }
    if (item.kind === "update" || action === "changelog") openUpdates();
  }
  // ---------- Hòm thư "Của tôi" ----------
  function thoiGian(ts) {
    var d = new Date((Number(ts) || 0) * 1000);
    if (!ts || isNaN(d.getTime())) return "";
    var cach = (Date.now() - d.getTime()) / 1000;
    if (cach < 60) return window.t("noti.ago_now");
    if (cach < 3600) return window.t("noti.ago_min", { count: Math.floor(cach / 60) });
    if (cach < 86400) return window.t("noti.ago_hour", { count: Math.floor(cach / 3600) });
    return d.toLocaleDateString(LOC(), { day: "2-digit", month: "2-digit" }) + " " +
           d.toLocaleTimeString(LOC(), { hour: "2-digit", minute: "2-digit" });
  }
  // Could this chat have an unread inbox item? Only a sure "no" returns false: the inbox has loaded, and either nothing
  // is unread at all, or every unread item is in the list we hold and none of them is this chat's.
  function coThuChuaDocCua(sid) {
    if (!state.thuTai) return true;
    if (!state.thuChuaDoc) return false;
    var chua = (state.thu || []).filter(function (x) { return x && !x.read; });
    if (chua.length < state.thuChuaDoc) return true;
    return chua.some(function (x) { return x.session_id === sid; });
  }
  async function docThu(body, ids) {
    var mine = ++readSeq;
    ids = (ids || []).map(String);
    try {
      var opts = { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
      var r = await (window.JavisAccount && window.JavisAccount.member() ? fetch("/me/inbox/read", opts) : fetch("/inbox/read", opts));
      if (r.ok === false) throw new Error("HTTP " + r.status);
      var d = await r.json();
      ids.forEach(function (id) { lostReads.delete(id); });
      // Something else was read meanwhile: its answer has the newer count.
      if (typeof d.unread === "number" && mine === readSeq) state.thuChuaDoc = d.unread;
    } catch (e) { ids.forEach(function (id) { lostReads.add(id); }); }
  }
  // The partner or workflow a notice's chat belongs to; null for a plain chat and for old notices without a channel.
  function congSuCuaThu(item) {
    var m = /^(agent|workflow):(.+)$/.exec(String((item && item.channel) || ""));
    return m ? { loai: m[1], slug: m[2] } : null;
  }
  // A press goes back to the chat that asked, never to a new one: the context is there.
  // 0.188.0 (Javis Core spec 9): an item of another brain switches the dashboard to that brain FIRST (only on this
  // click, never when a report arrives), so the chat opens in the right brain and what you type goes there.
  // Returns true when it switched (the caller then waits for the pages to redraw on the new brain).
  function chuyenBrainNeuCan(item) {
    var gs = (typeof document !== "undefined" && document.getElementById) ? document.getElementById("graphSource") : null;
    var v = item && item.brain_ui;
    if (!gs || !v || gs.value === v) return false;
    if (!Array.prototype.some.call(gs.options || [], function (o) { return o.value === v; })) return false;
    gs.value = v;
    gs.dispatchEvent(new Event("change"));
    return true;
  }
  function moThu(item) {
    readItems(sameTarget(item));
    if (window.JavisAccount && window.JavisAccount.member()) {
      // Its own chat when the notice points at one (the server sends session_id only then), else just read.
      closePanel();
      if (item.session_id) moPhien(item.session_id);
      return;
    }
    // 0.191.0 (owner, 16/10/2026): a notice with no chat of its own opens in Javis Core (copied there with its source
    // and time, once); a notice that answers a chat opens that chat. No separate "Ask Javis Core" button.
    // 0.335.0: "Store has updates" opens the Javis Store, whose banner lists what can be updated.
    if (item.channel === "store:updates" && (window.JavisPacks || window.JavisNapCham)) {
      closePanel();
      // packs.js nạp chậm (nap-cham.js, 0.417.0).
      // 2026-11-23: straight to the "has an update" group, so the packs to update are all that shows.
      var moStore = function () { if (window.JavisPacks && window.JavisPacks.moKho) window.JavisPacks.moKho("all", "", "", "", true); };
      if (window.JavisNapCham) window.JavisNapCham.goi("packs", moStore); else moStore();
      return;
    }
    // 2026-12-21: "Javis Business is out" (server/locked_slots.py) opens the locked item's page, now in its Upgrade
    // state; once the pack is installed that page hands over to the plugin's own.
    var mLock = /^locked:([a-z][a-z0-9_]{0,31})$/.exec(String(item.channel || ""));
    if (mLock && window.Alpine) {
      closePanel();
      try { Alpine.store("nav").go("lock:" + mLock[1]); } catch (e) {}
      return;
    }
    // 2026-12-22: a plugin's notice for the owner (ctx.notify_owner) opens that plugin's page, at the part it names.
    var mExt = /^ext:\/ext\/([a-z0-9][a-z0-9._-]{0,63})\/[^\s#]*(#[^\s]{0,300})?$/.exec(String(item.channel || ""));
    if (mExt && window.Alpine) {
      closePanel();
      window.JavisExtHash = { id: "ext:" + mExt[1], hash: mExt[2] || "" };
      try { Alpine.store("nav").go("ext:" + mExt[1]); } catch (e) {}
      return;
    }
    // 2026-12-22: a notice about a channel handed to this account opens that chat in its own inbox (member-inbox.js).
    var mMine = /^me-inbox:([1-9][0-9]{0,11})$/.exec(String(item.channel || ""));
    if (mMine && window.Alpine) {
      closePanel();
      var want = +mMine[1];
      var nap = window.JavisNapCham;
      var open = function () { if (window.JavisMemberInbox) window.JavisMemberInbox.openId(want); };
      if (window.JavisMemberInbox) open();
      else if (nap && nap.goi) { try { Promise.resolve(nap.goi("memberinbox", open)).catch(function () {}); } catch (e) {} }
      try { Alpine.store("nav").go("conversations"); } catch (e) {}
      return;
    }
    // #1864: a bot's "needs a human" opens that customer chat.
    var mChat = /^chatbot-chat:([1-9][0-9]{0,11})$/.exec(String(item.channel || ""));
    if (mChat && window.JavisOpenConv) { closePanel(); window.JavisOpenConv(+mChat[1]); return; }
    // 2026-11-29: a reminder from the Tasks page's "Mine" opens that task there, in its brain, not Javis Core.
    var my = myTaskRef(item);
    if (my) {
      closePanel();
      if (chuyenBrainNeuCan(item)) { setTimeout(function () { openMyTask(my); }, 450); return; }
      openMyTask(my);
      return;
    }
    if (!item.session_id) { closePanel(); hoiCore("inbox", item.id); return; }
    closePanel();
    if (chuyenBrainNeuCan(item)) { setTimeout(function () { moThuTiep(item); }, 450); return; }
    moThuTiep(item);
  }
  // `dedup` is "appt|task|habit:<task id>:<day>" (my_tasks.py tick); the morning list has none: the page only.
  function myTaskRef(item) {
    if (!item || (item.source !== "mytask" && item.source !== "habit")) return null;
    var m = /^(?:appt|task|habit):([\w.-]{1,80}):/.exec(String(item.dedup || ""));
    return { id: m ? "m:" + m[1] : "" };
  }
  function openMyTask(ref) {
    try { Alpine.store("nav").go("tasks"); } catch (e) { return; }
    if (!ref || !ref.id) return;
    var tries = 0;
    (function wait() {
      var nv = window.JavisTasks;   // loads lazily
      if (nv && typeof nv.ready === "function" && nv.ready() && typeof nv.openItem === "function") {
        try { nv.openItem(ref.id); } catch (e) {}
        return;
      }
      if (++tries < 150) setTimeout(wait, 100);
    })();
  }
  function moThuTiep(item) {
    // A partner's or workflow's chat opens on the Partners page and a team's on the Team page, never in the main chat:
    // there the next message typed would go into that session (0.59.15).
    var mNhom = /^team:(.+)$/.exec(String(item.channel || ""));
    // teams.js loads lazily: load it, then open.
    if (mNhom && !window.JavisTeams && window.JavisNapCham) {
      var nhomCho = mNhom[1];
      window.JavisNapCham.goi(["congviec", "teams"], function () {
        if (window.JavisTeams && window.JavisTeams.open) window.JavisTeams.open(nhomCho);
      });
      return;
    }
    if (mNhom && window.JavisTeams && window.JavisTeams.open) {
      var nhom = mNhom[1];
      try { window.JavisTeams.open(nhom); return; } catch (e) {}
    }
    var cs = congSuCuaThu(item);
    // 2026-11-23: workspace.js is a lazy file. Load its group, then open the partner; if it still is not there, open
    // the session in the main chat as before.
    var openInChat = function () {
      try {
        if (window.Alpine && Alpine.store("nav") && Alpine.store("nav").active !== "home"
            && Alpine.store("nav").active !== "chat") Alpine.store("nav").go("home");
      } catch (e) {}
      try { if (window.JavisSessions) window.JavisSessions.open(item.session_id); } catch (e) {}
    };
    if (cs && (window.JavisWorkspace || window.JavisNapCham)) {
      var openPartner = function () {
        try {
          if (window.JavisWorkspace && window.JavisWorkspace.openCommand) {
            window.JavisWorkspace.openCommand(cs.loai, cs.slug, item.session_id);
            return;
          }
        } catch (e) {}
        openInChat();
      };
      if (window.JavisNapCham) window.JavisNapCham.goi("congviec", openPartner); else openPartner();
      return;
    }
    openInChat();
  }
  // Javis Core (0.187.0, spec 7.3): the notice goes into this person's own Javis Core chat, with its source and time,
  // and the chat opens there. The shared notice itself never changes.
  async function hoiCore(src, id) {
    var brain = "brain";
    try { if (window.JavisSessions && window.JavisSessions.brain) brain = window.JavisSessions.brain() || "brain"; } catch (e) {}
    try {
      var r = await (await fetch("/javis-core/cite", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ source: src, id: id, brain: brain }) })).json();
      if (!r || !r.id) return;
      closePanel();
      var openCore = function () {
        if (window.JavisWorkspace && window.JavisWorkspace.openCommand) window.JavisWorkspace.openCommand("agent", "javis-core", r.id);
      };
      if (window.JavisNapCham) window.JavisNapCham.goi("congviec", openCore); else openCore();
    } catch (e) {}
  }
  async function guiPhanHoi(item, axis) {
    var re = item.reaction || {};
    var body = { id: item.id, value: "", axis: axis };
    if (re.axis === axis) body.axis = "";   // pressing the lit button again takes it back
    try {
      var r = await (await fetch("/inbox/react", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body) })).json();
      if (!r || !r.ok) { state.note[item.id] = (r && r.error) || window.t("noti.react_err"); render(); return; }
      item.reaction = r.reaction || null;
      state.note[item.id] = [window.t("noti.react_saved")].concat(r.messages || []).join(" ");
      state.policy = null;
      // 0.408.0 (owner: "I pressed Not needed and it still shows"): Not needed also reads this notice, so it leaves
      // the list at once. Its card is gone, so what Javis Core learned shows above the list instead.
      if (body.axis === "not_needed") {
        state.flash = state.note[item.id];
        delete state.note[item.id];
        readItems([item]);
      }
      render();
    } catch (e) { state.note[item.id] = window.t("noti.react_err"); render(); }
  }
  // A markdown link shows its words only: `[Javis OS K8 Buổi 2](https://...)` -> `Javis OS K8 Buổi 2`, images keep their
  // alt text. Owner, 22/11/2026: the raw link printed in a card's title and its unbroken URL ran past the card's edge.
  // The server strips links from new notices; this covers the ones already in the bell, whose title was cut at 120
  // characters, often in the middle of the URL (no closing bracket).
  function plainLinks(s) {
    return String(s || "").replace(/!?\[([^\]\n]+)\]\((?:[^)\s]*\)|[^)\s]*$)/g, "$1");
  }
  // The line under the title (owner, 2026-11-19: "the notices are hard to read"). The server's one-line `summary` when
  // there is one; else the text without the title it starts with. A card used to print the title twice when the text
  // was a single sentence.
  function dongPhu(item) {
    var delivery = (item.delivery || {}).external;
    if (delivery === "pending") return window.t("noti.delivery_pending");
    if (delivery === "failed" || delivery === "unconfirmed") return window.t("noti.delivery_failed");
    // Owner, 19/11/2026: "headline and content the same: one line, not two". Compared without punctuation, marks,
    // spaces or case, so "- **Em kiểm tra ...**" under "Em kiểm tra ..." also counts as the same line.
    function gon(s) { return plainLinks(s).toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ""); }
    var tieuDe = gon(item.title);
    function trung(dong) {
      var d = gon(dong);
      return !!d && !!tieuDe && (d.indexOf(tieuDe) === 0 || tieuDe.indexOf(d) === 0);
    }
    if (item.summary) return trung(item.summary) ? "" : plainLinks(item.summary);
    var than = String(item.body || "").trim();
    // The title is the text's first line, cut at 120 characters: drop that whole line, never leave its cut-off tail
    // ("...is not signed in on this machine.)") as a line of its own.
    var xuong = than.indexOf("\n");
    var dau = xuong < 0 ? than : than.slice(0, xuong);
    if (trung(dau)) than = xuong < 0 ? "" : than.slice(xuong + 1).trim();
    return plainLinks(than.replace(/\*\*|__|`/g, ""));
  }
  // X on an inbox card: gone from the queue for good (`/inbox/delete`), on every device. It leaves the list at once;
  // a failed delete brings it back on the next load.
  async function xoaThu(item) {
    goneHere.add(String(item.id));
    state.thu = state.thu.filter(function (x) { return x !== item; });
    if (!item.read) state.thuChuaDoc = Math.max(0, state.thuChuaDoc - 1);
    render();
    try {
      var d = await (await fetch("/inbox/delete", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id: item.id }) })).json();
      if (d && typeof d.unread === "number") { state.thuChuaDoc = d.unread; render(); }
    } catch (e) { goneHere.delete(String(item.id)); taiThu(); }
  }
  // X on a news card: read, and hidden on this device for good.
  function anTin(id) {
    id = String(id);
    var moi = !state.read.has(id);
    state.read.add(id);
    state.an.add(id);
    saveAn();
    saveRead(moi ? [id] : null);
    render();
  }
  function setFilter(f) {
    state.f = f === "need" || f === "done" || f === "remind" || f === "news" ? f : "all";
    state.view = "list"; state.menu = false; state.pop = null; state.xemDaDoc = false; state.flash = ""; state.limit = 0;
    try { localStorage.setItem(FILTER_KEY, state.f); } catch (e) {}
    render();
  }
  function setView(v) { state.view = v; state.menu = false; state.pop = null; state.xemDaDoc = false; state.limit = 0; render(); }

  // What bell-panel.js draws with (it loads lazily, nap-cham.js group "bellpanel").
  var PANEL = { state: state, esc: esc, thoiGian: thoiGian, plainLinks: plainLinks, dongPhu: dongPhu, chuaDoc: chuaDoc,
    catOf: catOf, unreadOf: unreadOf, moThu: moThu, openItem: openItem, readInboxItem: readInboxItem, markRead: markRead, anTin: anTin,
    xoaThu: xoaThu, guiPhanHoi: guiPhanHoi, setFilter: setFilter, setView: setView, openUpdates: openUpdates,
    member: member, render: function () { render(); } };

  function render() {
    var trigger = byId("notificationTrigger");
    var badge = byId("notificationBadge");
    if (!trigger || !badge) return;
    var unread = unreadItems();
    // Chấm đỏ trên chuông đếm CẢ HAI tầng: thư riêng chưa đọc + tin chung chưa đọc.
    var tong = unread.length + state.thuChuaDoc;
    trigger.classList.toggle("has-unread", tong > 0);
    badge.hidden = tong === 0;
    badge.textContent = tong > 99 ? "99+" : String(tong);
    var count = byId("notificationCount");
    if (count) { count.hidden = tong === 0; count.textContent = tong > 99 ? "99+" : String(tong); }
    if (window.JavisStatusLine) window.JavisStatusLine.sync();   // a notice pinned on the header leaves once read
    var panel = byId("notificationPanel");
    if (!panel || panel.hidden) return;
    if (window.JavisBellPanel) { window.JavisBellPanel.draw(PANEL); return; }
    if (window.JavisNapCham) window.JavisNapCham.cho("bellpanel").then(function () {
      if (window.JavisBellPanel) { render(); return; }
      var l = byId("notificationList");   // the file failed to load: say so instead of "Loading" forever
      if (l) l.innerHTML = '<div class="noti-empty">' + esc(window.t("noti.load_fail")) + "</div>";
    });
  }
  // The inbox loads apart from /notifications and more often: it is what just happened, the changelog rarely changes.
  async function taiThu() {
    try {
      var d = await (await (window.JavisAccount && window.JavisAccount.member() ? fetch("/me/inbox?limit=40", { cache: "no-store" })
        : fetch("/inbox?limit=40", { cache: "no-store" }))).json();
      var unread = Number(d.unread) || 0, again = [];
      state.thu = (Array.isArray(d.items) ? d.items : []).filter(function (x) {
        if (!goneHere.has(String(x.id))) return true;
        if (!x.read) unread--;
        return false;
      });
      state.thu.forEach(function (x) {
        if (x.read || !readHere.has(String(x.id))) return;   // see readHere: this load is older than the press
        x.read = true;
        unread--;
        if (lostReads.has(String(x.id))) again.push(x.id);
      });
      state.thuChuaDoc = Math.max(0, unread);
      state.thuTai = true;
      if (again.length) docThu({ ids: again }, again).then(render);
      render();
      // Header status line (status-line.js, lazy: ask now, idle loading comes after the big groups).
      if (window.JavisNapCham) window.JavisNapCham.cho("statusline");
      try { window.dispatchEvent(new CustomEvent("javis:inbox", { detail: { items: state.thu } })); } catch (e) {}
    } catch (e) {}
  }

  async function load(force) {
    taiThu();
    if ((window.JavisAccount && window.JavisAccount.member()) || state.loading || (!force && Date.now() - state.loadedAt < 300000)) return;
    state.loading = true;
    try {
      var response = await fetch("/notifications", { cache: "no-store" });
      if (!response.ok) throw new Error("HTTP " + response.status);
      var data = await response.json();
      state.items = Array.isArray(data.items) ? data.items : [];
      state.loadedAt = Date.now();
      await taiDaDoc();
      firstRun(state.items);
      render();
    } catch (e) {
      // News failed to load: the inbox still shows; the next opening asks again.
    } finally { state.loading = false; }
  }
  function openPanel() {
    var panel = byId("notificationPanel"), shade = byId("notificationShade"), trigger = byId("notificationTrigger");
    if (!panel || !trigger) return;
    panel.hidden = false; panel.setAttribute("aria-hidden", "false");
    if (shade) shade.hidden = false;
    trigger.setAttribute("aria-expanded", "true");
    render();
    load(false);
    if (!(window.JavisAccount && window.JavisAccount.member())) veNutPush();
  }
  function closePanel() {
    state.flash = ""; state.menu = false; state.pop = null; state.xemDaDoc = false; state.limit = 0;
    var panel = byId("notificationPanel"), shade = byId("notificationShade"), trigger = byId("notificationTrigger");
    if (panel) { panel.hidden = true; panel.setAttribute("aria-hidden", "true"); }
    if (shade) shade.hidden = true;
    if (trigger) trigger.setAttribute("aria-expanded", "false");
  }
  // ---------- Công tắc thông báo đẩy ----------
  // `loi`: a failed press keeps its reason on screen.
  // The push row is one switch (owner, 2026-11-30). Its note says the state: on here and how many devices get it (naming
  // a failing one), off, or why this browser cannot push at all. Send test and the two options are in the filter
  // settings (bell-panel.js).
  async function veNutPush(loi) {
    var hop = byId("notificationPush"), nut = byId("notificationPushToggle"), ghi = byId("notificationPushNote");
    if (!hop || !nut || !window.JavisPush) return;
    hop.hidden = false;
    if (!JavisPush.batDuoc()) {
      nut.hidden = true;
      if (ghi) ghi.textContent = loi || JavisPush.lyDo();
      return;
    }
    nut.hidden = false;
    var on = await JavisPush.dangBat();
    nut.setAttribute("aria-checked", on ? "true" : "false");
    nut.title = window.t(on ? "noti.push_off" : "noti.push_on");
    if (ghi) ghi.textContent = loi || window.t(on ? "noti.push_on_here" : "noti.push_note");
    if (ghi) ghi.classList.toggle("loi", !!loi);
    if (loi || !on) return;
    var tb = await JavisPush.thietBi();
    if (!ghi || !tb.length) return;
    var hong = tb.filter(function (x) { return x.lan_cuoi && !x.ok_lan_cuoi; });
    ghi.textContent = hong.length ? window.t("noti.push_dev_err", { count: tb.length, dv: hong[0].dich_vu,
      loi: String(hong[0].loi_lan_cuoi || "").slice(0, 80) }) : window.t("noti.push_dev_ok", { count: tb.length });
    ghi.classList.toggle("loi", !!hong.length);
  }
  function gaNutPush() {
    var nut = byId("notificationPushToggle");
    if (nut) nut.addEventListener("click", async function () {
      if (!window.JavisPush) return;
      nut.disabled = true;
      var dangBat = await JavisPush.dangBat();
      var r = dangBat ? await JavisPush.tat() : await JavisPush.bat();
      nut.disabled = false;
      await veNutPush(r.ok ? "" : (r.error || window.t("noti.push_err")));
    });
  }

  function init() {
    var trigger = byId("notificationTrigger");
    if (!trigger) return;
    var me = !!(window.JavisAccount && window.JavisAccount.member());
    loadRead();
    loadAn();
    if (!me) taiDaDoc().then(render);
    try { state.f = localStorage.getItem(FILTER_KEY) || "all"; } catch (e) {}
    trigger.addEventListener("click", function () {
      byId("notificationPanel").hidden ? openPanel() : closePanel();
    });
    byId("notificationClose").addEventListener("click", closePanel);
    byId("notificationShade").addEventListener("click", closePanel);
    byId("notificationReadAll").addEventListener("click", markAll);
    var rf = byId("notificationRefresh");
    if (rf) rf.addEventListener("click", function () { load(true); });
    if (!me) { gaNutPush(); veNutPush(); }
    document.addEventListener("keydown", function (event) { if (event.key === "Escape") closePanel(); });
    document.addEventListener("visibilitychange", function () { if (!document.hidden) load(false); });
    load(true);

    // Deep-link từ thông báo đẩy: /?mo_thu=<id>. Mở panel rồi nhảy thẳng vào mẩu thư đó.
    try {
      var phienTu = new URLSearchParams(location.search).get("mo_phien");
      if (phienTu) {
        history.replaceState(null, "", location.pathname);
        setTimeout(function () { moPhien(phienTu); }, 1200);
      }
      var idTu = new URLSearchParams(location.search).get("mo_thu");
      if (idTu) {
        history.replaceState(null, "", location.pathname);   // đừng để tham số dính lại khi F5
        setTimeout(function () { moTheoId(idTu); }, 1200);
      }
    } catch (e) {}
  }

  // A "Javis has answered" push opens its chat (/?mo_phien=<id>). The chat code may still be loading on a cold start.
  function moPhien(sid) {
    var lan = 0;
    (function thu() {
      if (window.JavisSessions && window.JavisSessions.open) {
        try { window.JavisSessions.open(sid); } catch (e) {}
        return;
      }
      if (++lan < 40) setTimeout(thu, 250);
    })();
  }

  async function moTheoId(id) {
    await taiThu();
    var it = state.thu.find(function (x) { return String(x.id) === String(id); });
    if (it) moThu(it); else openPanel();
  }

  // API cho phần còn lại của app: app.js gọi refresh() khi WebSocket báo có thư mới, push.js
  // gọi moTu() khi người dùng bấm vào thông báo của hệ điều hành.
  window.JavisInbox = {
    refresh: function () { taiThu(); },
    // Hội thoại đang mở thì thư của nó coi như đã đọc - không thì một kết quả bị đếm hai lần.
    docPhien: function (sid) {
      if (!sid) return;
      // Performance (2026-11-05): every chat switch posted a "read" and reloaded the inbox, two round trips, even
      // when nothing was unread. Skip them when the inbox we hold says this chat has nothing unread.
      if (!coThuChuaDocCua(sid)) return;
      var ids = noteRead(state.thu.filter(function (x) { return x && x.session_id === sid; }));
      if (ids.length) { state.thuChuaDoc = Math.max(0, state.thuChuaDoc - ids.length); render(); }
      docThu({ session_id: sid }, ids).then(function () { taiThu(); });
    },
    // For the header status line (status-line.js).
    open: function () { state.f = "all"; state.view = "list"; openPanel(); },
    items: function () { return state.thuTai ? state.thu : null; },
    isOpen: function () { var p = byId("notificationPanel"); return !!(p && !p.hidden); },
    openItem: function (id) { moTheoId(id); },
    // Runs `then` in the brain with that menu value: at once when it is the one on screen, else once the pages are redrawn.
    inBrain: function (brainUi, then) { if (chuyenBrainNeuCan({ brain_ui: brainUi })) setTimeout(then, 450); else then(); },
    openTask: function (id, brainUi) {
      var ref = { id: id ? "m:" + id : "" };
      if (chuyenBrainNeuCan({ brain_ui: brainUi })) { setTimeout(function () { openMyTask(ref); }, 450); return; }
      openMyTask(ref);
    },
    lines: function (item) { return { title: plainLinks(item && item.title) || window.t("noti.msg_title"), sub: item ? dongPhu(item) : "" }; },
    moTu: function (url) {
      var id = "", phien = "";
      try { id = new URL(url, location.origin).searchParams.get("mo_thu") || ""; } catch (e) {}
      try { phien = new URL(url, location.origin).searchParams.get("mo_phien") || ""; } catch (e) {}
      if (phien) { moPhien(phien); return; }
      if (id && id !== "test") moTheoId(id); else openPanel();
    },
  };

  // The dictionary arrives after the first draw, and the language can change: draw again.
  window.addEventListener("javis:i18n", function () {
    render();
    var hop = byId("notificationPush");
    if (hop && !hop.hidden) veNutPush();
  });

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
