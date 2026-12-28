/* steer-acts.js - the two buttons under a message sent while Javis works (2026-12-28), loaded on demand (lazy group
 * "steeracts", first asked for by app.js steerActs when such a message is sent or a chat with a running turn is drawn).
 * They stay until a turn reads the message. Send now: the running step is cut short, the next turn starts with the
 * message and goes on with the cut work. Take back: gone from the chat, never done. Both go over HTTP: a phone's socket
 * can be dead without saying so, and the answer tells whether the message was still there.
 * `host` is what app.js lends: the chat box, the open chat's id, its messages kept for a reload, the status lines. */
window.JavisSteerActs = function (host) {
  "use strict";
  const waiting = new Map();   // steer id -> {div, note, entry, sid, text, goal, acts}, while no turn has read it

  // A message sent during a /goal round has joined the goal (chat-lenh.js themVaoMucTieu). Taken back: later rounds do not
  // carry it. `others`: more of them still wait. Same normalising as there, the newest copy goes.
  function dropAddition(sid, text, others) {
    const lenh = window.JavisLenh, g = lenh && lenh.goalOf(sid);
    if (!g) return;
    const at = (g.them || []).lastIndexOf(String(text || "").replace(/\s+/g, " ").trim().slice(0, 300));
    if (at >= 0) g.them.splice(at, 1);
    if (!others) g.moi = false;
    lenh.saveGoals();
  }
  // Send now: the running round is cut short, so its result decides nothing and the next round, which carries the message,
  // starts as soon as it ends. `on` false: it was too late, the round goes on as usual.
  function nextRoundNow(sid, on) {
    const lenh = window.JavisLenh, g = lenh && lenh.goalOf(sid);
    if (!g || g.state !== "running") return;
    g.tiepNgay = !!on;
    if (on) g.toiDa = Math.min(lenh.goalCap, Math.max(g.toiDa, g.vong + 1));
    lenh.saveGoals();
  }

  function armSteer(id, m, canNow) {
    if (!m) return;   // sent from another tab
    disarmSteer(id);
    const acts = document.createElement("div");
    acts.className = "steer-acts";
    const button = (cls, icon, label, words, op) => {
      const b = document.createElement("button");
      b.type = "button"; b.className = "steer-btn " + cls; b.title = label;
      b.setAttribute("aria-label", label);
      b.innerHTML = Icons.ic(icon) + (words ? "<span>" + escapeHtml(words) + "</span>" : "");
      b.addEventListener("click", (e) => { e.stopPropagation(); steerAct(id, op); });
      acts.appendChild(b);
    };
    if (canNow) button("steer-now", "arrow-up", window.t("app.steer_now_tip"), window.t("app.steer_now"), "now");
    button("steer-x", "x", window.t("app.steer_recall"), "", "recall");
    m.div.appendChild(acts);
    waiting.set(id, { ...m, acts });
  }
  function disarmSteer(id) {
    const m = waiting.get(id);
    if (!m) return;
    m.acts.remove();
    waiting.delete(id);
  }
  async function steerAct(id, op) {
    const m = waiting.get(id);
    if (!m || m.busy) return;
    const lock = (on) => { m.busy = on; m.acts.querySelectorAll("button").forEach(b => { b.disabled = on; }); };
    lock(true);
    // A /goal round is started by this page: tell it before the round is cut, its end may arrive ahead of this answer.
    const goalNow = op === "now" && m.goal ? nextRoundNow : null;
    if (goalNow) goalNow(m.sid, true);
    let d = null;
    try {
      const r = await fetch(`/sessions/${encodeURIComponent(m.sid)}/steer/${id}/${op}`, { method: "POST" });
      if (r.ok) d = await r.json();
    } catch (e) {}
    if (d && d.ok) {
      if (op === "recall") { removeSteerMessage(id); return; }
      if (waiting.has(id)) m.note.textContent = window.t(m.goal ? "app.steer_turn" : "app.steer_now_doing");
      disarmSteer(id);
      return;
    }
    if (goalNow) goalNow(m.sid, false);
    if (d && d.code === "late") {
      if (waiting.has(id)) m.note.textContent = window.t("app.steer_read");
      disarmSteer(id);
      host.notice(window.t(op === "recall" ? "app.steer_late" : "app.steer_now_late"));
      return;
    }
    lock(false);
    host.notice(window.t("app.steer_act_err"));
  }
  // Taken back (here or in another tab): out of the chat, of the copy kept for a reload, and of the goal it had joined.
  function removeSteerMessage(id) {
    const m = waiting.get(id);
    if (!m) return;
    waiting.delete(id);
    delete host.notes["s" + id];
    m.div.remove();
    const at = host.convo().indexOf(m.entry);
    if (at >= 0) host.convo().splice(at, 1);
    if (m.goal) {
      // The goal holds the words only, not the "paperclip path" lines guiBoSung put after them.
      dropAddition(m.sid, m.text.split("\n\n\uD83D\uDCCE ")[0], [...waiting.values()].some(x => x.goal && x.sid === m.sid));
    }
    host.changed(m.sid);
  }
  // A round of a /goal ended: what it never read goes into the next round's own block, so it can no longer be taken back.
  function disarmGoalSteers(sid) {
    [...waiting].forEach(([id, m]) => { if (m.goal && m.sid === sid) disarmSteer(id); });
  }
  // The chat was drawn again (reload, another chat opened and back, a new socket): ask which messages still wait, give those
  // their buttons back and take them off the ones read meanwhile.
  async function redrawSteerButtons(sid) {
    if (!sid || (window.JavisAccount && window.JavisAccount.member())) return;   // an owner route
    const mine = () => [...waiting].filter(([, m]) => m.sid === sid);
    let items, dropped;
    try {
      const r = await fetch(`/sessions/${encodeURIComponent(sid)}/steer`);
      if (!r.ok) return;
      ({ items = [], dropped = [] } = await r.json());
    } catch (e) { return; }
    if (sid !== host.sid()) return;
    mine().forEach(([id, m]) => {
      if (items.some(i => i.id === id)) return;
      const again = items.find(i => !waiting.has(i.id) && host.sameText(i.text) === host.sameText(m.text));
      if (again) {   // Javis started again, and it waits under a new number
        host.notes["s" + again.id] = m.note;
        armSteer(again.id, m, again.can_now);
        disarmSteer(id);
        return;
      }
      const lost = dropped.find(d => host.sameText(d.text) === host.sameText(m.text));   // a Cloud turn ended without it
      m.note.textContent = window.t(!lost ? "app.steer_read" : lost.failed ? "app.steer_failed" : "app.steer_dropped");
      disarmSteer(id);
    });
    const free = [...host.chatArea.querySelectorAll(".msg-user:not(.msg-steer)")], entries = host.convo().filter(c => c.role === "user");
    const lastWith = (list, text, of) => {
      for (let i = list.length - 1; i >= 0; i--) if (host.sameText(of(list[i])) === host.sameText(text)) return list.splice(i, 1)[0];
      return null;
    };
    items.slice().reverse().forEach(i => {
      const old = waiting.get(i.id);
      if (old && old.div.isConnected) return;
      const div = lastWith(free, i.text, el => el.dataset.text), entry = lastWith(entries, i.text, c => c.text);
      if (!div) return;
      div.classList.add("msg-steer");
      const note = document.createElement("div");
      note.className = "steer-note";
      note.textContent = window.t(i.mode === "live" ? "app.steer_live" : i.mode === "goal" ? "app.steer_goal" : "app.steer_after");
      div.appendChild(note);
      host.notes["s" + i.id] = note;
      armSteer(i.id, { div, note, entry, sid, text: i.text, goal: i.goal }, i.can_now);
    });
  }

  return { arm: armSteer, disarm: (ids) => (ids || []).forEach(disarmSteer), act: steerAct,
    gone: (ids) => (ids || []).forEach(removeSteerMessage), disarmGoal: disarmGoalSteers,
    redraw: redrawSteerButtons };
};
