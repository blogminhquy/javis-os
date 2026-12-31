// Red dot on the rail (owner, 19/11/2026): "answers of partners, chats and teams do not need a notification, a red dot on
// the menu is enough, like the dot already on chat folders". Chat, Partners and Team each get a dot while something
// there is unread; the bell keeps only what needs the owner.
//
// Counts come from the server, which already knows what is unread. Since 2026-12-13 they travel in ONE request,
// GET /rail/summary: unread chats of the Chat page, unread partner and workflow chats, and teams with messages since
// the owner last read them. Before, every refresh made one request per part. Refreshed when the page loads, when a
// chat or a team changes (events app.js dispatches), when the tab comes back, and once a minute as a safety net.
// Tasks has no mark (owner, 2026-12-14: a number there, or any signal, only added noise).
(function () {
  var timer = null;
  var busy = false;

  function brain() {
    try { return (window.JavisSessions && window.JavisSessions.brain()) || "brain"; } catch (e) { return "brain"; }
  }
  function nav() {
    try { return (window.Alpine && window.Alpine.store && window.Alpine.store("nav")) || null; } catch (e) { return null; }
  }
  function getJson(url) {
    return fetch(url, { cache: "no-store" }).then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; });
  }

  function refresh() {
    if (busy) return;
    var st = nav();
    if (!st) return;
    // A member's menu has one page these counts are for: Team, once they are in one (2026-12-31).
    if (window.JavisAccount && window.JavisAccount.member()) return refreshMember(st);
    busy = true;
    var b = encodeURIComponent(brain());
    // Chats still running or open on screen are not unread yet (sessions-ui.js unreadSkipQuery, owner 2026-11-20).
    var skip = "";
    try { skip = (window.JavisChatSide && window.JavisChatSide.unreadSkipQuery && window.JavisChatSide.unreadSkipQuery()) || ""; }
    catch (e) { skip = ""; }
    getJson("/rail/summary?brain=" + b + skip).then(function (d) {
      busy = false;
      // No answer at all (offline, the server restarting): every mark stays as it is. The server also leaves out a
      // part it could not count, and that part keeps its last value here.
      if (!d) return;
      var has = function (k) { return d[k] !== undefined && d[k] !== null; };
      var cur = st.unread || {};
      var next = { chat: has("chat") ? Number(d.chat) > 0 : !!cur.chat,
        workspace: has("workspace") ? Number(d.workspace) > 0 : !!cur.workspace,
        teams: has("teams") ? Number(d.teams) > 0 : !!cur.teams };
      // The page on screen is being read: no dot on the very entry the owner is looking at.
      if (document.visibilityState === "visible" && st.active && next[st.active] && st.active !== "workspace" &&
          st.active !== "teams") next[st.active] = false;
      if (!!cur.chat !== next.chat || !!cur.workspace !== next.workspace || !!cur.teams !== next.teams) st.unread = next;
    });
  }

  function refreshMember(st) {
    var L = window.JavisRailLayout;
    if (!L || !L.memberPage || !L.memberPage("teams")) return;
    busy = true;
    getJson("/me/teams/unread").then(function (d) {
      busy = false;
      if (!d || d.teams === undefined) return;
      var on = Number(d.teams) > 0, cur = st.unread || {};
      if (!!cur.teams !== on) st.unread = Object.assign({}, cur, { teams: on });
    });
  }

  // Many events can fire for one answer: they collapse into one request.
  function soon(ms) {
    clearTimeout(timer);
    timer = setTimeout(refresh, ms == null ? 600 : ms);
  }

  ["javis:session-read", "javis:agent-read", "javis:team-event", "javis:chat-activity"].forEach(function (name) {
    window.addEventListener(name, function () { soon(); });
  });
  // A chat turn that ends can leave an unread answer the counts skipped while it ran: count again when the set of
  // running chats changes (javis:chat-turn also fires on every step, so compare the set, not the event).
  var lastRunning = "";
  window.addEventListener("javis:chat-turn", function () {
    var now = "";
    try { now = window.JavisRunning ? Array.from(window.JavisRunning).sort().join(",") : ""; } catch (e) { now = ""; }
    if (now !== lastRunning) { lastRunning = now; soon(); }
  });
  document.addEventListener("visibilitychange", function () { if (document.visibilityState === "visible") soon(200); });
  document.addEventListener("change", function (e) { if (e.target && e.target.id === "graphSource") soon(800); });
  document.addEventListener("alpine:initialized", function () { soon(300); });
  setInterval(function () { if (document.visibilityState === "visible") refresh(); }, 60000);
  soon(1500);

  window.JavisRailUnread = { refresh: refresh };
})();
