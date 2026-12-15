/* Tab Công việc của một trợ lý ở trang Cộng sự (0.142.0), thay tab Thư mục.
 *
 * Đọc GET /agents/{slug}/jobs: việc của trợ lý gom theo agent_key từ nhóm, chat riêng và Auto (cùng bản ghi gốc, không
 * sao chép). Lọc theo nguồn (Tất cả, Nhóm, Chat riêng, Auto) và theo bốn trạng thái (Đang làm, Đang chờ, Cần bạn, Đã
 * xong); lọc và phân trang làm ở server, nút "Xem thêm" đọc trang sau.
 *
 * Mỗi thẻ: nguồn, vai (Điều phối, Thực hiện, Hỗ trợ, Kiểm chứng), cập nhật lúc nào, bước kế tiếp (server tính), kết quả
 * hay lý do, mục được kiểm (việc kiểm chứng). Thao tác dùng route gốc của từng nguồn: Mở, Huỷ, Tiếp tục (mục tiêu đang
 * dừng, gửi kèm revision), Ưu tiên (việc chờ trong hàng của nhóm), Giao kiểm chứng (mở form với mục này đã gắn).
 *
 * Giao việc: yêu cầu, tiêu chí xong, nơi nhận kết quả (chat riêng hay một nhóm trợ lý đang ở), kiểu việc (thường hay
 * kiểm chứng), rồi một bước xác nhận trước khi tạo. `nonce` giữ nguyên qua các lần gửi lại để server trả đúng việc cũ.
 *
 * Đồng bộ trực tiếp: trong lúc tab đang gắn, nghe gói nhóm (`javis:team-event`), mục tiêu đổi
 * (`javis:resonance-agents-changed`), tin việc nền về (`javis:sessions-changed`) và việc vừa tạo, huỷ ở chính tab
 * (`javis:agent-jobs-changed`), tải lại sau 800ms gộp nhịp. Kanban chưa có gói WS riêng nên thêm một nhịp hỏi thưa lúc
 * trang đang hiện. `destroy` gỡ hết.
 *
 * Lượt trợ lý tự làm (owner, 16/11/2026): mỗi lượt Auto tự nhìn quanh, tự xem lại là một thẻ ở nguồn Auto. Server gửi mã
 * (`title_code`, `outcome`), ở đây đọc bằng lời: tiêu đề nói lượt đó là gì, dòng kết quả nói nó kết thúc ra sao.
 *
 * Việc định kỳ (2026-12-02): nhắc hẹn và vòng lặp chạy dưới tên trợ lý có nguồn riêng, thẻ nói khi nào chạy tới, lặp ra
 * sao, và nút Mở dẫn sang trang Nhiệm vụ, nơi bật tắt và sửa chúng. Ngăn Đã xong gấp lại như Lưu trữ, nhớ lần mở gần
 * nhất (`javis.ajobs.done_open`), để tab mở ra là thấy việc còn đang chạy.
 *
 * Hàm vẽ là hàm THUẦN (test dưới node); `mount` gắn sự kiện và gọi API.
 */
(function () {
  "use strict";

  var STR = {};
  function tw(khoa, bien) {
    var s = (typeof window !== "undefined" && window.t) ? window.t(khoa, bien) : (STR[khoa] || khoa);
    if (bien) {
      s = String(s).replace(/\{(\w+)\}/g, function (m, ten) {
        return Object.prototype.hasOwnProperty.call(bien, ten) ? String(bien[ten]) : m;
      });
    }
    return s;
  }
  function esc(t) {
    return String(t == null ? "" : t).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  var ic = function (n) { return (typeof window !== "undefined" && window.ic) ? window.ic(n) : ""; };

  var PAGE = 30;
  var RELOAD_MS = 800;
  var POLL_MS = 20000;
  var BUCKETS = ["needs_you", "running", "waiting", "done"];
  var SOURCES = ["team", "chat", "auto", "workflow", "schedule"];
  var BUCKET_KEY = { needs_you: "ajobs.b.needs_you", running: "ajobs.b.running", waiting: "ajobs.b.waiting",
    done: "ajobs.b.done" };
  // Bốn vai hiển thị. Mã cũ (assignee, owner, reviewer) vẫn đọc được để dữ liệu cũ không hiện mã thô.
  var ROLE_KEY = { coordinator: "ajobs.role.coordinator", worker: "ajobs.role.worker", helper: "ajobs.role.helper",
    verifier: "ajobs.role.verifier", verifier_legacy: "ajobs.role.verifier_legacy",
    assignee: "ajobs.role.worker", owner: "ajobs.role.worker", reviewer: "ajobs.role.verifier_legacy" };
  var SOURCE_KEY = { team: "ajobs.src.team", chat: "ajobs.src.chat", auto: "ajobs.src.auto", workflow: "ajobs.src.workflow",
    schedule: "ajobs.src.schedule" };
  var SOURCE_CHIP = { team: "ajobs.srcf.team", chat: "ajobs.srcf.chat", auto: "ajobs.srcf.auto",
    workflow: "ajobs.srcf.workflow", schedule: "ajobs.srcf.schedule" };
  var REASON_KEY = { review_removed: "ajobs.reason.review_removed", paused: "ajobs.reason.paused",
    stuck_closed: "ajobs.reason.stuck_closed" };
  var SOURCE_ICON = { team: "users", chat: "message-circle", auto: "zap", workflow: "workflow", schedule: "repeat" };
  var DONE_OPEN_KEY = "javis.ajobs.done_open";

  // Tên nhóm đã mở đầu bằng chữ "Nhóm" thì không ghép thêm chữ đó lần nữa ("Nhóm Nhóm kiểm thử"): `teamLabel` cho nhãn
  // "Nhóm {name}", `bareTeam` bỏ chữ đầu khi câu đã có sẵn "nhóm {team}".
  function teamHead() { return tw("ajobs.src.team", { name: "" }).trim().toLowerCase(); }
  function teamLabel(name) {
    name = String(name || "");
    var head = teamHead();
    return head && name.toLowerCase().indexOf(head + " ") === 0 ? name : tw("ajobs.src.team", { name: name });
  }
  function bareTeam(name) {
    name = String(name || "");
    var head = teamHead();
    return head && name.toLowerCase().indexOf(head + " ") === 0 ? name.slice(head.length + 1) : name;
  }

  function sourceText(j) {
    if (j.source === "team") {
      // Tên nhóm đã mở đầu bằng chữ "Nhóm" thì không ghép thêm ("Nhóm Nhóm kiểm thử").
      var name = String(j.source_label || ""), head = tw("ajobs.src.team", { name: "" }).trim().toLowerCase();
      return head && name.toLowerCase().indexOf(head) === 0 ? name : tw("ajobs.src.team", { name: name });
    }
    return tw(SOURCE_KEY[j.source] || "ajobs.src.chat");
  }

  // "5 phút trước": dùng chung khoá thời gian tương đối của chuông thông báo.
  function relTime(ts, nowSec) {
    if (!ts) return "";
    var now = nowSec != null ? nowSec : Date.now() / 1000;
    var s = Math.max(0, Math.floor(now - Number(ts)));
    if (s < 60) return tw("noti.ago_now");
    if (s < 3600) return tw("noti.ago_min", { count: Math.floor(s / 60) });
    if (s < 86400) return tw("noti.ago_hour", { count: Math.floor(s / 3600) });
    return tw("noti.ago_day", { count: Math.floor(s / 86400) });
  }

  // Lý do "Chờ bạn" (0.175.0): mục tiêu Auto gửi MÃ (engine_blocked, budget, guard...), chủ repo thấy nguyên văn
  // "Chờ bạn: engine_blocked". Mã đọc bằng lời qua bảng trạng thái của thẻ mục tiêu (chat-resonance.js); mã lạ thì một câu
  // chung, không lộ mã thô. Lý do là câu chữ (việc nhóm, việc chat) thì giữ nguyên.
  function reasonText(r) {
    r = String(r || "");
    if (!/^[a-z][a-z0-9_]*$/.test(r)) return r;
    var RS = typeof window !== "undefined" ? window.JavisResonance : null;
    var k = RS && RS.stateKey ? RS.stateKey({ status: "active", block_reason: r }) : "";
    if (k && k !== "resonance.st_working" && k !== "resonance.st_blocked" && k !== "resonance.st_running") return tw(k);
    return tw("ajobs.reason.code_generic");
  }

  // Bước kế tiếp do server tính (mã + tham số), đọc bằng lời.
  function nextText(j) {
    var n = j && j.next;
    if (!n || !n.code) return "";
    if (n.code === "queue") return n.n ? tw("ajobs.next.queue", { n: n.n, team: bareTeam(n.team) }) : "";
    if (n.code === "busy") return tw("ajobs.next.busy", { team: bareTeam(n.team) });
    // Stuck on the background engine (30/11/2026): name the fix, the card carries the buttons for it.
    if (n.code === "engine") return tw("ajobs.next.engine");
    if (n.code === "needs_you") return n.reason ? tw("ajobs.next.needs_you", { reason: reasonText(n.reason) }) : tw("ajobs.next.needs_you_plain");
    if (n.code === "board_off") return tw("ajobs.next.board_off");
    if (n.code === "agent_busy") return tw("ajobs.next.agent_busy");
    if (n.code === "queued") return tw("ajobs.next.queued");
    if (n.code === "resume") return tw("ajobs.next.resume");
    // A workflow run the assistant takes part in (owner, 08/11/2026): which step runs now, and whose.
    if (n.code === "wf_mine") return tw("ajobs.next.wf_mine", { n: n.n });
    if (n.code === "wf_other") return n.agent ? tw("ajobs.next.wf_other", { n: n.n, agent: n.agent }) : tw("ajobs.next.wf_other_plain", { n: n.n });
    if (n.code === "wf_review") return tw("ajobs.next.wf_review");
    if (n.code === "wf_stale") return tw("ajobs.next.wf_stale");
    // A reminder or loop running as the assistant: when it runs next, or why it does not.
    if (n.code === "sched_next") return n.at ? tw("ajobs.next.sched_next", { when: whenText(n.at, n.now) }) : "";
    if (n.code === "sched_paused") return tw("ajobs.next.sched_paused");
    if (n.code === "loop_off") return tw("ajobs.next.loop_off");
    if (n.code === "loop_paused") return tw("ajobs.next.loop_paused");
    return "";
  }

  // A coming time, short: "15:00" today, "15:00 ngày mai" tomorrow, "15:00 03/12" later.
  function whenText(ts, nowSec) {
    var d = new Date(Number(ts) * 1000), now = new Date((nowSec != null ? nowSec : Date.now() / 1000) * 1000);
    if (isNaN(d.getTime())) return "";
    var hm = (d.getHours() < 10 ? "0" : "") + d.getHours() + ":" + (d.getMinutes() < 10 ? "0" : "") + d.getMinutes();
    var day = function (x) { return new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime(); };
    var diff = Math.round((day(d) - day(now)) / 86400000);
    if (diff <= 0) return hm;
    if (diff === 1) return tw("ajobs.when_tomorrow", { time: hm });
    return hm + " " + (d.getDate() < 10 ? "0" : "") + d.getDate() + "/" + (d.getMonth() < 9 ? "0" : "") + (d.getMonth() + 1);
  }
  function repeatText(j) {
    var r = j && j.repeat;
    if (!r) return "";
    if (r.text) return r.text;
    if (r.every_min) return r.every_min % 60 === 0 && r.every_min >= 60
      ? tw("ajobs.repeat_hours", { n: r.every_min / 60 }) : tw("ajobs.repeat_min", { n: r.every_min });
    return "";
  }

  // A run the assistant started by itself: the server sends codes, read here in words.
  var RUN_TITLE = { scan: "ajobs.run.scan", review: "ajobs.run.review", reaction_review: "ajobs.run.reaction_review",
    judge: "ajobs.run.judge" };
  var RUN_OUT = { none: "ajobs.run.out.none", did: "ajobs.run.out.did", said: "ajobs.run.out.said",
    held: "ajobs.run.out.held", proposed: "ajobs.run.out.proposed", enqueued: "ajobs.run.out.enqueued" };
  function titleText(j) {
    if (j && j.title_code) return tw(RUN_TITLE[j.title_code] || RUN_TITLE.scan);
    return String((j && j.title) || "");
  }
  function outcomeText(j) {
    var o = j && j.outcome;
    if (!o || !o.code) return "";
    if (o.code === "reviewed") return o.n ? tw("ajobs.run.out.reviewed", { n: o.n }) : tw("ajobs.run.out.reviewed_none");
    return RUN_OUT[o.code] ? tw(RUN_OUT[o.code]) : "";
  }
  // What a job ended in: for a self-run, how it ended, then the work itself ("Đã tự làm: gửi báo giá").
  function resultText(j) {
    var o = outcomeText(j), r = String((j && j.result) || "");
    return o && r ? o + ": " + r : (o || r);
  }

  // ───────────── the Needs you card (2026-12-09) ─────────────
  // The old card read "Waiting for you: <a sentence>" with Open and Cancel: it did not say what to do, a failed check
  // looked like a question, and the buttons that resolve each case lived on the Tasks page only. Now the first line
  // names the decision, the body says who says what (the assistant's question, the checker's points), "Done so far"
  // shows the work, and the buttons do the job right on the card. Open and Cancel sit in a quiet footer, Cancel last.
  var ASK_LABEL = { question: "ajobs.ask.k.question", check: "ajobs.ask.k.check", review: "ajobs.ask.k.review",
    permission: "ajobs.ask.k.permission", stuck: "ajobs.ask.k.stuck", engine: "ajobs.ask.k.engine", other: "ajobs.ask.k.other" };
  var ASK_ICON = { question: "circle-help", check: "list-checks", review: "eye", permission: "key-round", stuck: "circle-alert",
    engine: "cpu", other: "hand" };
  // Box on the card: what the text goes with. "answer" is always open on a question.
  var BOX_SEND = { answer: "ajobs.ask.send_answer", fix: "ajobs.ask.fix_send", change: "ajobs.ask.change_send" };
  var BOX_PH = { answer: "ajobs.ask.answer_ph", fix: "ajobs.ask.fix_ph", change: "ajobs.ask.change_ph" };

  function askKind(j) {
    if (j && j.ask && ASK_LABEL[j.ask.kind]) return j.ask.kind;
    var c = j && j.next && j.next.code;
    if (c === "engine") return "engine";
    if (c === "wf_review") return "review";
    return "other";
  }
  // How long it has waited: "5 phút", "10 giờ", "3 ngày"; under a minute says nothing.
  function waitText(ts, nowSec) {
    if (!ts) return "";
    var s = Math.max(0, Math.floor((nowSec != null ? nowSec : Date.now() / 1000) - Number(ts)));
    if (s < 60) return "";
    if (s < 3600) return tw("ajobs.dur.min", { n: Math.floor(s / 60) });
    if (s < 86400) return tw("ajobs.dur.hour", { n: Math.floor(s / 3600) });
    return tw("ajobs.dur.day", { n: Math.floor(s / 86400) });
  }
  // A file path in a sentence reads as its file name: "trading/nhat-ky.md" -> "nhat-ky.md". Links stay whole.
  function shortPaths(s) {
    return String(s == null ? "" : s).split(/(\s+)/).map(function (w) {
      if (w.indexOf("://") >= 0) return w;
      return w.replace(/^([`"'(]*)(?:[\w.\-]+\/)+([\w.\-]+\.[A-Za-z0-9]{1,6})([`"'),.;:!?]*)$/, "$1$2$3");
    }).join("");
  }
  // The tab is the assistant's own: its name in the title is noise ("Miêu Miêu review lệnh" -> "Review lệnh",
  // "Viết bài · Miêu Miêu" -> "Viết bài").
  function cleanTitle(title, name) {
    var t = String(title || ""), n = String(name || "").trim();
    if (!n) return t;
    var low = t.toLowerCase(), nl = n.toLowerCase();
    if (low.indexOf(nl + " ") === 0 && t.length > n.length + 1) {
      t = t.slice(n.length + 1).replace(/^[\s:,\-]+/, "");
      t = t.charAt(0).toUpperCase() + t.slice(1);
    }
    var tail = " · " + n;
    if (t.length > tail.length && t.slice(-tail.length).toLowerCase() === tail.toLowerCase()) t = t.slice(0, -tail.length);
    return t;
  }
  function boxOf(j, ui) {
    var k = askKind(j);
    if (k === "question") return "answer";
    var open = ui.askBox && ui.askBox[j.id];
    return (k === "check" && open === "fix") || (k === "review" && open === "change") ? open : "";
  }
  function boxId(j) { return "ajAsk-" + String(j.id).replace(/[^A-Za-z0-9_-]/g, "_"); }

  // ───────────── the failed-check card (2026-12-15) ─────────────
  // It led with a question ("Accept the result or fix it?"), put the checker's one long sentence of ids and times in a
  // single bullet, showed "Done so far" last with raw markdown, a hint seen on almost every card (the job always fixes
  // itself once first) and made "Fix" the main button though a fix round had just failed. Now: the first line says what
  // happened and how many points are open, "Done so far" comes first (three lines, Show all), each point is one short
  // line with a tick box (details folded), "Use the result" is the main button until a point is ticked, then
  // "Redo N points" sends only those. A note is optional, behind "Add a note".
  function checkPoints(j) {
    return ((j.ask && j.ask.points) || []).map(function (p) {
      return typeof p === "string" ? { text: p, detail: "", minor: false }
        : { text: String((p && p.text) || ""), detail: String((p && p.detail) || ""), minor: !!(p && p.minor) };
    }).filter(function (p) { return p.text; });
  }
  function picksOf(j, ui) {
    var n = checkPoints(j).length;
    return ((ui.askPick && ui.askPick[j.id]) || []).filter(function (i) { return i >= 0 && i < n; });
  }
  // The note sent with a redo: the ticked points when only some are, then the owner's own words.
  function fixNote(j, ui, text) {
    var pts = checkPoints(j), pick = picksOf(j, ui), head = "";
    if (pick.length && pick.length < pts.length) {
      head = tw("ajobs.ask.fix_only") + "\n" + pick.map(function (i) {
        var p = pts[i];
        return "- " + p.text + (p.detail ? " (" + p.detail + ")" : "");
      }).join("\n");
    }
    return [head, String(text || "").trim()].filter(Boolean).join("\n\n");
  }
  var DID_FOLD = 160;
  function didHtml(j, ui, text) {
    if (!text) return "";
    var long = text.length > DID_FOLD, open = !!(ui.askMore && ui.askMore[j.id]);
    return '<div class="aj-ask-sec"><div class="aj-ask-who">' + esc(tw("ajobs.ask.did_l")) + "</div>" +
      '<div class="aj-ask-did-t' + (long && !open ? " aj-clamp" : "") + '">' + esc(shortPaths(text)) + "</div>" +
      (long ? '<button type="button" class="aj-link-btn" data-aj-ask-more="' + esc(j.id) + '">' +
        esc(tw(open ? "ajobs.ask.less" : "ajobs.ask.more")) + "</button>" : "") + "</div>";
  }
  function checkBodyHtml(j, ui) {
    var pts = checkPoints(j), pick = picksOf(j, ui), id = esc(j.id);
    var showDetail = !!(ui.askDetail && ui.askDetail[j.id]);
    var hasDetail = pts.some(function (p) { return p.detail; });
    var list = pts.map(function (p, i) {
      var on = pick.indexOf(i) >= 0;
      return '<li><label class="aj-pt' + (on ? " aj-pt-on" : "") + '"><input type="checkbox" class="aj-pt-ck" data-aj-pt="' + id +
        '" data-i="' + i + '"' + (on ? " checked" : "") + "><span>" + esc(shortPaths(p.text)) +
        (p.minor ? ' <span class="aj-pt-minor">' + esc(tw("ajobs.ask.minor")) + "</span>" : "") + "</span></label>" +
        (showDetail && p.detail ? '<div class="aj-pt-detail">' + esc(shortPaths(p.detail)) + "</div>" : "") + "</li>";
    }).join("");
    var points = pts.length
      ? '<div class="aj-ask-sec"><div class="aj-ask-who">' + esc(tw("ajobs.ask.check_head")) + "</div>" +
        '<ul class="aj-ask-pts aj-ask-pick">' + list + "</ul>" +
        (hasDetail ? '<button type="button" class="aj-link-btn" data-aj-ask-detail="' + id + '">' +
          esc(tw(showDetail ? "ajobs.ask.details_hide" : "ajobs.ask.details")) + "</button>" : "") + "</div>"
      : '<div class="aj-ask-q">' + esc(tw("ajobs.ask.check_none")) + "</div>";
    return '<div class="aj-ask-body">' + didHtml(j, ui, (j.ask && j.ask.did) || "") + points + "</div>";
  }

  function askBodyHtml(j, ui, k, parts) {
    var a = j.ask || {}, name = ui.name || "";
    if (k === "question") {
      return '<div class="aj-ask-body"><div class="aj-ask-who">' + esc(name ? tw("ajobs.ask.asks", { name: name }) : tw("ajobs.ask.asks_plain")) +
        '</div><div class="aj-ask-q">' + esc(shortPaths(a.text || reasonText(j.reason))) + "</div></div>";
    }
    if (k === "check") return checkBodyHtml(j, ui);
    var text = k === "review" ? (j.ask ? tw("ajobs.ask.review_body") : tw("ajobs.next.wf_review"))
      : k === "permission" ? tw("ajobs.ask.permission_body")
      : k === "stuck" ? (a.text || tw("ajobs.ask.stuck_body"))
      : k === "engine" ? tw("ajobs.next.engine")
      : (parts.why || (j.next && j.next.code !== "needs_you" ? nextText(j) : "") || reasonText((j.next && j.next.reason) || j.reason) ||
        tw("ajobs.next.needs_you_plain"));
    return '<div class="aj-ask-body"><div class="aj-ask-q">' + esc(shortPaths(text)) + "</div></div>";
  }

  // The first line: what to decide, or for a failed check what happened ("Done, 3 points not met").
  function kindLabel(j, k) {
    var n = k === "check" && j.ask ? checkPoints(j).length : 0;
    return n ? tw("ajobs.ask.k.check_n", { n: n }) : tw(ASK_LABEL[k]);
  }

  function askHtml(j, ui, parts) {
    ui = ui || {};
    var k = askKind(j), a = j.ask || {}, id = esc(j.id);
    var working = !!(ui.busy && ui.busy[j.id]);
    var dis = working ? " disabled" : "";
    function btn(cls, attr, icon, key) {
      return '<button type="button" class="ws-btn ' + cls + '" ' + attr + '="' + id + '"' + dis + ">" + (icon ? ic(icon) : "") +
        esc(tw(key)) + "</button>";
    }
    var box = boxOf(j, ui), acts = "", rowExtra = "";
    // The decision buttons, main one first. A question answers in its box; a job from Auto, a team or a workflow keeps
    // the buttons its source offers (change engine, resume, priority).
    if (j.ask && k === "check" && box !== "fix") {
      var picked = picksOf(j, ui).length;
      var redo = '<button type="button" class="ws-btn ' + (picked ? "primary " : "") + 'aj-ask-redo" data-aj-ask-redo="' + id + '"' + dis +
        ">" + ic("rotate-cw") + esc(picked ? tw("ajobs.ask.fix_n", { n: picked }) : tw("ajobs.ask.fix")) + "</button>";
      var keep = btn((picked ? "" : "primary ") + "aj-ask-accept", "data-aj-ask-accept", "check", "ajobs.ask.accept");
      acts = picked ? redo + keep : keep + redo;
      rowExtra = '<button type="button" class="aj-link-btn aj-ask-note" data-aj-ask-box="' + id + '">' + esc(tw("ajobs.ask.note")) + "</button>";
    } else if (j.ask && k === "review" && box !== "change") {
      acts = btn("primary aj-ask-approve", "data-aj-ask-approve", "check", "ajobs.ask.approve") +
        btn("aj-ask-change", "data-aj-ask-box", "", "ajobs.ask.change");
    } else if (j.ask && k === "permission") {
      acts = btn("primary aj-ask-grant", "data-aj-ask-grant", "key-round", "ajobs.ask.grant");
    } else if (j.ask && k === "stuck") {
      acts = btn("primary aj-ask-retry", "data-aj-ask-retry", "rotate-cw", "ajobs.retry");
    } else if (!j.ask) {
      // Only a button that clears the block is the main one; priority never is. With none (a blocked team job), Open
      // is the way forward and keeps the row, priority beside it.
      var main = parts.fix + parts.resume;
      if (main) acts = main.replace('class="ws-btn ', 'class="ws-btn primary ') + parts.prio;
      else rowExtra = parts.prio;
    }
    var boxHtml = "";
    if (box) {
      var bid = boxId(j), draft = (ui.askDraft && ui.askDraft[j.id]) || "";
      boxHtml = '<div class="aj-ask-box"><label class="aj-sr" for="' + bid + '">' + esc(tw(BOX_PH[box])) + "</label>" +
        '<textarea id="' + bid + '" class="aj-ask-ta" data-aj-ask-ta="' + id + '" rows="2" maxlength="2000" placeholder="' +
        esc(tw(BOX_PH[box])) + '">' + esc(draft) + "</textarea>" +
        '<div class="aj-acts">' + btn("primary aj-ask-send", "data-aj-ask-send", "send", BOX_SEND[box]) +
        (box === "answer" ? "" : '<button type="button" class="ws-btn aj-ask-close" data-aj-ask-close="' + id + '">' +
          esc(tw("ajobs.ask.close")) + "</button>") + "</div></div>";
    }
    var err = ui.askErr && ui.askErr[j.id] ? '<div class="aj-err" role="alert">' + esc(ui.askErr[j.id]) + "</div>" : "";
    // A workflow run waiting for review has no ask; its last step's output is what the owner approves.
    var didText = k === "check" ? "" : a.did || (!j.ask && k === "review" ? String(j.result || "").slice(0, 400) : "");
    var did = didText ? '<div class="aj-ask-did"><span class="aj-ask-did-l">' + esc(tw("ajobs.ask.did")) + "</span> " +
      esc(shortPaths(didText)) + "</div>" : "";
    var wait = waitText(j.updated_at, ui.now);
    // With no decision button of its own, Open is the way forward, so it stays in the action row.
    var inFoot = !!(acts || box), open = inFoot ? parts.open : "", row = acts || (inFoot ? "" : parts.open + rowExtra);
    var note = k === "check" && acts ? '<div class="aj-ask-sub">' + rowExtra + "</div>" : "";
    var foot = '<div class="aj-ask-foot"><span class="aj-src">' + ic(SOURCE_ICON[j.source] || "circle") + esc(sourceText(j)) + "</span>" +
      (k === "check" && a.retried ? '<span class="aj-chip-soft">' + esc(tw("ajobs.ask.check_retried")) + "</span>" : "") +
      (parts.roles || "") +
      (parts.lines.length ? '<span class="aj-ask-line">' + esc(parts.lines.join(" · ")) + "</span>" : "") +
      (open || parts.cancel ? '<span class="aj-ask-more">' + open + parts.cancel + "</span>" : "") + "</div>";
    return '<li class="aj-job aj-needs_you aj-ask aj-ask-' + k + '" data-aj-id="' + id + '">' +
      '<div class="aj-ask-top"><span class="aj-ask-kind">' + ic(ASK_ICON[k]) + esc(kindLabel(j, k)) + "</span>" +
        (wait ? '<span class="aj-ask-wait">' + esc(tw("ajobs.ask.waited", { when: wait })) + "</span>" : "") + "</div>" +
      '<div class="aj-title" title="' + esc(parts.title) + '">' + esc(cleanTitle(parts.title, ui.name)) + "</div>" +
      askBodyHtml(j, ui, k, parts) + did + parts.link + boxHtml + err +
      (row ? '<div class="aj-acts aj-ask-acts">' + row + "</div>" : "") + note + foot + "</li>";
  }

  // ───────────── the Waiting card (2026-12-09) ─────────────
  // It wore an amber "Waiting" badge under a "Waiting" heading, a bold "Waiting for a turn in the background queue" and
  // two big buttons, Open and Cancel, though nothing was asked of the owner. It now stays calm (grey edge, no badge):
  // the title, one plain line on what it waits for (the job it waits behind, by name), and a quiet footer with when
  // it joined the queue, Open and Cancel. The one wait the owner must clear, AI self-running switched off, turns
  // amber and offers to turn it on or run this job alone.
  function waitWhy(j) {
    var n = (j && j.next) || {};
    if (n.code === "agent_busy" && n.title) return { icon: "hourglass", text: tw("ajobs.wait.after", { title: n.title }) };
    if (n.code === "agent_busy") return { icon: "hourglass", text: tw("ajobs.next.agent_busy") };
    if (n.code === "queued") return { icon: "clock", text: tw("ajobs.wait.queued") };
    var t = nextText(j);
    return t ? { icon: n.code === "queue" ? "list-ordered" : "clock", text: t } : null;
  }

  function waitHtml(j, ui, parts) {
    ui = ui || {};
    var id = esc(j.id), off = !!(j.board_off || (j.next && j.next.code === "board_off"));
    var dis = ui.busy && (ui.busy[j.id] || ui.busy.orch) ? " disabled" : "";
    var why = off ? null : waitWhy(j);
    var body = off ? '<div class="aj-wait-off">' + ic("power") + "<span>" + esc(tw("ajobs.board_off")) + "</span></div>"
      : why ? '<div class="aj-wait-why">' + ic(why.icon) + "<span>" + esc(why.text) + "</span></div>" : "";
    var acts = (off ? '<button type="button" class="ws-btn primary aj-orch-on" data-aj-orch-on="' + id + '"' + dis + ">" + ic("power") +
        esc(tw("ajobs.wait.turn_on")) + "</button>" : "") +
      (off && j.start ? '<button type="button" class="ws-btn aj-start" data-aj-start="' + id + '"' + dis + ">" + ic("play") +
        esc(tw("ajobs.wait.run_one")) + "</button>" : "");
    // A paused Auto goal keeps its Resume (main button) and Change engine; a team queue keeps Priority.
    var own = parts.fix + parts.resume + parts.prio;
    if (own && !acts) own = own.replace('class="ws-btn ', 'class="ws-btn primary ');
    acts += own;
    // A Kanban or team job sits in a queue: "queued 5 min ago". Anything else says when it last changed.
    var queued = j.source === "chat" || j.source === "team";
    var ago = relTime(j.updated_at, ui.now);
    var since = !ago ? "" : !queued ? tw("ajobs.updated", { when: ago })
      : ago === tw("noti.ago_now") ? tw("ajobs.wait.since_now") : tw("ajobs.wait.since", { when: ago });
    var info = parts.lines.concat(since ? [since] : []);
    var foot = '<div class="aj-ask-foot"><span class="aj-src">' + ic(SOURCE_ICON[j.source] || "circle") + esc(sourceText(j)) + "</span>" +
      (parts.roles || "") + (info.length ? '<span class="aj-ask-line">' + esc(info.join(" · ")) + "</span>" : "") +
      (parts.open || parts.cancel ? '<span class="aj-ask-more">' + parts.open + parts.cancel + "</span>" : "") + "</div>";
    return '<li class="aj-job aj-waiting aj-wait' + (off ? " aj-wait-stuck" : "") + '" data-aj-id="' + id + '">' +
      '<div class="aj-title" title="' + esc(parts.title) + '">' + esc(cleanTitle(parts.title, ui.name)) + "</div>" +
      body + parts.link + (acts ? '<div class="aj-acts aj-ask-acts">' + acts + "</div>" : "") + foot + "</li>";
  }

  function jobHtml(j, ui) {
    ui = ui || {};
    var roles = (j.roles || []).filter(function (r, i, a) { return a.indexOf(r) === i; }).map(function (r) {
      return '<span class="aj-role aj-role-' + esc(r) + '">' + esc(tw(ROLE_KEY[r] || "ajobs.role.worker")) + "</span>";
    }).join("");
    var lines = [];
    if (j.progress && j.progress.total) lines.push(tw("ajobs.progress", { done: j.progress.done, total: j.progress.total }));
    if (j.queue_pos && !j.next) lines.push(tw("ajobs.queue_pos", { n: j.queue_pos }));
    if (j.board_off && !(j.next && j.next.code === "board_off")) lines.push(tw("ajobs.board_off"));
    if (j.cancelled) lines.push(tw("ajobs.cancelled"));
    if (j.failed) lines.push(tw("ajobs.failed"));
    if (j.auto_close_days) lines.push(tw("ajobs.auto_close", { n: j.auto_close_days }));
    var sched = j.source === "schedule";
    var rep = repeatText(j);
    if (rep) lines.push(rep);
    if (sched && j.bucket === "running") lines.push(tw("ajobs.sched_running"));
    var askLines = lines.slice();     // a Needs you card says how long it has waited instead of "Updated ..."
    var when = relTime(j.updated_at, ui.now);
    if (when) lines.push(tw(sched ? "ajobs.sched_last" : "ajobs.updated", { when: when }));
    var nxt = nextText(j);
    // Mã lý do của mục tiêu Auto (đang dừng, đã gỡ người review cố định) đọc bằng lời thường; lý do khác hiện nguyên văn.
    // Bước kế "Chờ bạn: <lý do>" đã mang lý do thì không lặp lại dòng lý do.
    // A self-run that broke says so in plain words; its raw cause (an error class name) stays out of the card.
    var why = sched ? (j.last_error ? tw("ajobs.sched_err", { why: j.last_error }) : "")
      : j.kind === "auto_run" ? (j.failed ? tw("ajobs.run.failed") : "")
      : REASON_KEY[j.reason_code] ? tw(REASON_KEY[j.reason_code])
      : (j.next && (j.next.code === "engine" || (j.next.code === "needs_you" && j.next.reason)) ? "" : reasonText(j.reason));
    var reason = why ? '<div class="aj-reason">' + esc(why) + "</div>" : "";
    var res = resultText(j), title = titleText(j);
    var result = res ? '<div class="aj-result">' + esc(res) + "</div>" : "";
    var link = "";
    if (j.link) {
      var lt = j.link.title || (j.link.missing ? tw("ajobs.link_missing") : j.link.id);
      link = '<div class="aj-link">' + ic("circle-check") + '<span>' + esc(tw("ajobs.link_label", { title: lt })) + "</span>" +
        (j.link.open ? '<button type="button" class="ws-btn aj-link-open" data-aj-link="' + esc(j.id) + '">' + esc(tw("ajobs.open")) +
          "</button>" : "") + "</div>";
    }
    var openable = j.open && (j.open.team_id || j.open.session_id || j.open.task_id || (j.open.kind === "workflow" && j.open.slug) ||
      j.open.kind === "tasks");
    var busy = ui.cancelling && ui.cancelling[j.id];
    var working = ui.busy && ui.busy[j.id];
    var retry = j.resume && j.resume.label === "retry";
    var fixBtn = j.fix === "models" ? '<button type="button" class="ws-btn aj-fix" data-aj-fix="models">' + ic("cpu") +
      esc(tw("ajobs.fix_models")) + "</button>" : "";
    var resumeBtn = j.resume ? '<button type="button" class="ws-btn aj-resume" data-aj-resume="' + esc(j.id) + '"' + (working ? " disabled" : "") + ">" +
      esc(tw(retry ? "ajobs.retry" : "ajobs.resume")) + "</button>" : "";
    var openBtn = openable ? '<button type="button" class="ws-btn aj-open" data-aj-open="' + esc(j.id) + '">' + ic("external-link") +
      esc(tw("ajobs.open")) + "</button>" : "";
    var prioBtn = j.priority ? '<button type="button" class="ws-btn aj-prio" data-aj-prio="' + esc(j.id) + '"' + (working ? " disabled" : "") + ">" +
      esc(tw(j.priority.on ? "ajobs.prio_on" : "ajobs.prio_off")) + "</button>" : "";
    var cancelBtn = j.cancel ? '<button type="button" class="ws-btn aj-cancel" data-aj-cancel="' + esc(j.id) + '"' + (busy ? " disabled" : "") + ">" +
      esc(tw(busy ? "ajobs.cancelling" : "ajobs.cancel")) + "</button>" : "";
    // The plain "Doing" role says nothing on a card of the assistant's own tab; a team role (lead, helper) still does.
    var askRoles = (j.roles || []).some(function (r) { return r !== "worker" && r !== "assignee" && r !== "owner"; }) ? roles : "";
    if (j.bucket === "waiting" && j.source !== "schedule" && j.source !== "workflow") {
      return waitHtml(j, ui, { title: title, lines: askLines.filter(function (x) { return x !== tw("ajobs.board_off"); }), link: link,
        roles: askRoles, fix: fixBtn, resume: resumeBtn, open: openBtn, prio: prioBtn, cancel: cancelBtn });
    }
    if (j.bucket === "needs_you") {
      return askHtml(j, ui, { title: title, lines: askLines, why: why, link: link, roles: askRoles, fix: fixBtn, resume: resumeBtn,
        open: openBtn, prio: prioBtn, cancel: cancelBtn });
    }
    var acts = fixBtn + resumeBtn + openBtn + prioBtn +
      // A workflow run or a self-run cannot be the subject of a verify job (resolve_link knows goals, team and Kanban
      // jobs only). Since 30/11/2026 only a job that finished with a result offers it: a stuck, running or cancelled
      // job has nothing to check yet.
      (ui.canVerify && j.bucket === "done" && !j.cancelled && !j.failed && j.kind !== "verify" && j.kind !== "auto_run" &&
        j.source !== "workflow" ? '<button type="button" class="ws-btn aj-verify" data-aj-verify="' + esc(j.id) + '">' +
        esc(tw("ajobs.verify_this")) + "</button>" : "") + cancelBtn +
      // 0.193.0: a finished job stays until the owner checks it and presses Done; Done moves it to the Archive.
      (j.bucket === "done" && !j.archived_at ? '<button type="button" class="ws-btn aj-done-btn" data-aj-archive="' + esc(j.id) + '">' +
        ic("check") + esc(tw("ajobs.mark_done")) + "</button>" : "");
    return '<li class="aj-job aj-' + esc(j.bucket) + '" data-aj-id="' + esc(j.id) + '">' +
      '<div class="aj-top"><span class="aj-title" title="' + esc(title) + '">' + esc(title) + "</span>" +
        '<span class="aj-state aj-state-' + esc(j.bucket) + '">' + esc(tw(BUCKET_KEY[j.bucket] || "ajobs.b.waiting")) + "</span></div>" +
      '<div class="aj-meta"><span class="aj-src">' + ic(SOURCE_ICON[j.source] || "circle") + esc(sourceText(j)) + "</span>" + roles + "</div>" +
      (nxt ? '<div class="aj-next">' + esc(nxt) + "</div>" : "") +
      (lines.length ? '<div class="aj-line">' + esc(lines.join(" · ")) + "</div>" : "") + link + reason + result +
      (acts ? '<div class="aj-acts">' + acts + "</div>" : "") + "</li>";
  }

  // 0.193.0: jobs the owner pressed Done on, folded at the bottom. Only here can a job be deleted (one, or all).
  function archiveHtml(list, ui) {
    if (!list.length) return "";
    var open = !!ui.archOpen;
    return '<section class="aj-sec aj-arch"><div class="aj-arch-head"><button type="button" class="aj-arch-toggle" aria-expanded="' +
      (open ? "true" : "false") + '">' + ic(open ? "chevron-down" : "chevron-right") + esc(tw("ajobs.archive")) +
      ' <span class="aj-n">' + list.length + "</span></button>" +
      (open ? '<button type="button" class="ws-btn aj-arch-clear">' + ic("trash-2") + esc(tw("ajobs.archive_clear")) + "</button>" : "") +
      "</div>" + (open ? '<ul class="aj-list">' + list.map(function (j) {
        return '<li class="aj-job aj-archived" data-aj-id="' + esc(j.id) + '"><div class="aj-top"><span class="aj-title" title="' +
          esc(titleText(j)) + '">' + esc(titleText(j)) + "</span></div>" +
          (resultText(j) ? '<div class="aj-result">' + esc(resultText(j)) + "</div>" : "") +
          '<div class="aj-acts"><button type="button" class="ws-btn" data-aj-unarchive="' + esc(j.id) + '">' + esc(tw("ajobs.archive_back")) +
          '</button><button type="button" class="ws-btn aj-cancel" data-aj-delete="' + esc(j.id) + '">' + ic("trash-2") +
          esc(tw("ajobs.archive_delete")) + "</button></div></li>";
      }).join("") + "</ul>" : "") + "</section>";
  }

  // Owner 02/12/2026: finished jobs fold away like the archive, so the tab opens on what is still going. Choosing the
  // Done status lists them as before.
  function doneHtml(part, n, ui) {
    var open = !!ui.doneOpen;
    return '<section class="aj-sec aj-done-sec"><div class="aj-arch-head"><button type="button" class="aj-arch-toggle aj-done-toggle" aria-expanded="' +
      (open ? "true" : "false") + '">' + ic(open ? "chevron-down" : "chevron-right") + esc(tw(BUCKET_KEY.done)) +
      ' <span class="aj-n">' + esc(n) + "</span></button></div>" +
      (open ? '<ul class="aj-list">' + part.map(function (j) { return jobHtml(j, ui); }).join("") + "</ul>" : "") + "</section>";
  }

  function chipHtml(attr, key, label, n, on, extra) {
    return '<button type="button" class="aj-chip' + (on ? " is-on" : "") + (extra || "") + '" ' + attr + '="' + esc(key) +
      '" aria-pressed="' + (on ? "true" : "false") + '">' + esc(label) + (n != null ? ' <span class="aj-n">' + esc(n) + "</span>" : "") +
      "</button>";
  }

  // One compact row of two native selects (0.158.0). They work with the keyboard and screen readers,
  // phones open their own picker, and nothing scrolls sideways in the narrow column.
  function toolbarHtml(data, ui) {
    ui = ui || {};
    var sc = (data && data.source_counts) || {}, counts = (data && data.counts) || {};
    var partial = data && data.counts_partial && data.counts_partial.done;
    var srcTotal = SOURCES.reduce(function (a, s) { return a + (sc[s] || 0); }, 0);
    var stTotal = BUCKETS.reduce(function (a, b) { return a + (counts[b] || 0); }, 0);
    var src = ui.source || "", st = ui.filter || "";
    function opt(value, label, n, cur) {
      return '<option value="' + esc(value) + '"' + (cur === value ? " selected" : "") + ">" + esc(label) + " (" + esc(n) + ")</option>";
    }
    var dot = (counts.needs_you || 0) > 0 && st !== "needs_you"
      ? '<span class="aj-dot" title="' + esc(tw("ajobs.b.needs_you")) + '" aria-hidden="true"></span>' : "";
    return '<div class="aj-toolbar">' +
      '<label class="aj-tb-field"><span class="aj-tb-lbl">' + esc(tw("ajobs.tb_source")) + "</span>" +
      '<select class="aj-sel aj-tb-sel aj-src-sel" id="ajSrcSel" aria-label="' + esc(tw("ajobs.srcf.label")) + '">' +
      opt("", tw("ajobs.srcf.all"), srcTotal, src) +
      SOURCES.map(function (s) { return opt(s, tw(SOURCE_CHIP[s]), sc[s] || 0, src); }).join("") + "</select></label>" +
      '<label class="aj-tb-field"><span class="aj-tb-lbl">' + esc(tw("ajobs.tb_status")) + dot + "</span>" +
      '<select class="aj-sel aj-tb-sel aj-status-sel" id="ajStatusSel" aria-label="' + esc(tw("ajobs.filter")) + '">' +
      opt("", tw("ajobs.all"), stTotal + (partial ? "+" : ""), st) +
      ["running", "waiting", "needs_you", "done"].map(function (b) {
        return opt(b, tw(BUCKET_KEY[b]), (counts[b] || 0) + (b === "done" && partial ? "+" : ""), st);
      }).join("") + "</select></label></div>";
  }

  // Tên nơi nhận kết quả cho ô chọn và cho bước xác nhận.
  function destLabel(ui, data, target) {
    var name = ui.verifyFor ? verifierName(ui) : (ui.name || "");
    if (!target || target === "chat") return tw("ajobs.dest_chat", { name: name });
    var id = target.slice(5);
    var tm = ((data && data.teams) || []).filter(function (x) { return x.team_id === id; })[0];
    return teamLabel(tm ? tm.name : id);
  }
  function verifierName(ui) {
    var a = (ui.agents || []).filter(function (x) { return x.slug === ui.verifier; })[0];
    return a ? (a.name || a.slug) : "";
  }
  function linkTitle(ui) {
    if (ui.verifyFor) return ui.verifyFor.title || ui.verifyFor.id;
    var it = (ui.targets || []).filter(function (x) { return x.id === ui.link; })[0];
    return it ? it.title : "";
  }

  function assignHtml(ui, data) {
    ui = ui || {};
    // 0.191.0: Javis Core takes no jobs of its own (no agent file, no team seat), so it gets no Assign button.
    if (ui.noAssign) return "";
    // 2026-11-30 (owner): no "Assign a job" button, jobs are given in the chat. The form still opens from a card's
    // "Verify this" (data-aj-verify).
    if (!ui.assignOpen) return "";
    if (ui.step === "confirm") return confirmHtml(ui, data);
    var verify = ui.kind === "verify";
    var kindRow = ui.verifyFor ? "" : '<div class="aj-kind" role="group" aria-label="' + esc(tw("ajobs.kind_label")) + '">' +
      chipHtml("data-aj-kind", "task", tw("ajobs.kind_task"), null, !verify) +
      chipHtml("data-aj-kind", "verify", tw("ajobs.kind_verify"), null, verify) + "</div>";
    var head = ui.verifyFor
      ? '<div class="aj-assign-label">' + esc(tw("ajobs.verify_for", { title: ui.verifyFor.title || ui.verifyFor.id })) + "</div>"
      : '<div class="aj-assign-label">' + esc(tw(verify ? "ajobs.verify_label" : "ajobs.assign_label", { name: ui.name || "" })) +
        "</div>";
    var verifier = "";
    if (ui.verifyFor) {
      var others = ui.agents || [];
      verifier = '<label class="aj-field-label" for="ajVerifier">' + esc(tw("ajobs.verifier_label")) + "</label>" +
        (others.length ? '<select id="ajVerifier" class="aj-sel aj-verifier">' + others.map(function (a) {
          return '<option value="' + esc(a.slug) + '"' + (a.slug === ui.verifier ? " selected" : "") + ">" + esc(a.name || a.slug) + "</option>";
        }).join("") + "</select>" : '<div class="aj-help">' + esc(tw("ajobs.verifier_none")) + "</div>");
    }
    var linkSel = "";
    if (verify && !ui.verifyFor) {
      var opts = ui.targets || [];
      linkSel = '<label class="aj-field-label" for="ajLink">' + esc(tw("ajobs.link_pick")) + "</label>" +
        (ui.targetsLoading ? '<div class="aj-help pg-loading">' + esc(tw("ajobs.loading")) + "</div>"
          : '<select id="ajLink" class="aj-sel aj-link-sel"><option value="">' + esc(tw("ajobs.link_none")) + "</option>" +
            opts.map(function (x) {
              return '<option value="' + esc(x.id) + '"' + (x.id === ui.link ? " selected" : "") + ">" +
                esc(tw("ajobs.link_option", { title: x.title, name: x.name || x.slug })) + "</option>";
            }).join("") + "</select>");
    }
    var dest = "";
    if (!ui.verifyFor) {
      var teams = (data && data.teams) || [];
      dest = '<label class="aj-field-label" for="ajTarget">' + esc(tw("ajobs.dest_label")) + "</label>" +
        '<select id="ajTarget" class="aj-sel aj-target"><option value="chat"' + (!ui.target || ui.target === "chat" ? " selected" : "") + ">" +
        esc(destLabel(ui, data, "chat")) + "</option>" + teams.map(function (tm) {
          var v = "team:" + tm.team_id;
          return '<option value="' + esc(v) + '"' + (ui.target === v ? " selected" : "") + ">" + esc(teamLabel(tm.name)) +
            "</option>";
        }).join("") + "</select>";
    }
    return '<div class="aj-assign">' + head + kindRow + verifier +
      '<label class="aj-field-label" for="ajText">' + esc(tw("ajobs.req_label")) + "</label>" +
      '<textarea id="ajText" class="aj-text" rows="3" maxlength="4000" placeholder="' + esc(tw(verify ? "ajobs.verify_ph" : "ajobs.assign_ph")) + '">' +
      esc(ui.draft || "") + "</textarea>" +
      '<label class="aj-field-label" for="ajCrit">' + esc(tw(verify ? "ajobs.crit_label_req" : "ajobs.crit_label")) + "</label>" +
      '<textarea id="ajCrit" class="aj-text aj-crit" rows="2" maxlength="2000" placeholder="' + esc(tw("ajobs.crit_ph")) + '">' +
      esc(ui.criteria || "") + "</textarea>" +
      linkSel + dest +
      '<div class="aj-help">' + esc(tw("ajobs.assign_help")) + "</div>" +
      (ui.assignError ? '<div class="aj-err" role="alert">' + esc(ui.assignError) + "</div>" : "") +
      '<div class="aj-acts"><button type="button" class="ws-btn aj-assign-cancel">' + esc(tw("ajobs.cancel_form")) + "</button>" +
      '<button type="button" class="ws-btn primary aj-assign-next">' + esc(tw("ajobs.next_step")) + "</button></div></div>";
  }

  // Bước xác nhận: tóm tắt đúng cái sẽ tạo, Xác nhận hay Sửa.
  function confirmHtml(ui, data) {
    var verify = ui.kind === "verify";
    var who = ui.verifyFor ? verifierName(ui) : (ui.name || "");
    var rows = [tw(verify ? "ajobs.sum_verify_to" : "ajobs.sum_to", { name: who, text: ui.draft || "" }),
      ui.criteria ? tw("ajobs.sum_crit", { crit: ui.criteria }) : tw("ajobs.sum_crit_none")];
    var lt = verify ? linkTitle(ui) : "";
    if (lt) rows.push(tw("ajobs.sum_link", { title: lt }));
    rows.push(tw("ajobs.sum_dest", { dest: destLabel(ui, data, ui.verifyFor ? "chat" : ui.target) }));
    return '<div class="aj-assign aj-confirm" role="group" aria-label="' + esc(tw("ajobs.confirm_label")) + '">' +
      '<div class="aj-assign-label">' + esc(tw("ajobs.confirm_label")) + "</div>" +
      '<ul class="aj-sum">' + rows.map(function (r) { return "<li>" + esc(r) + "</li>"; }).join("") + "</ul>" +
      (ui.assignError ? '<div class="aj-err" role="alert">' + esc(ui.assignError) + "</div>" : "") +
      '<div class="aj-acts"><button type="button" class="ws-btn aj-assign-edit"' + (ui.sending ? " disabled" : "") + ">" +
      esc(tw("ajobs.edit")) + "</button>" +
      '<button type="button" class="ws-btn primary aj-assign-send"' + (ui.sending ? " disabled" : "") + ">" +
      esc(tw(ui.sending ? "ajobs.sending" : "ajobs.confirm")) + "</button></div></div>";
  }

  // The assistant's chat turn running right now (owner, 08/11/2026): a chat turn is not a queued job, so the tab used to
  // look empty while the assistant was plainly working in the chat beside it. `live`: { running, steps, buoc } from
  // app.js (JavisChatLive). Shows the step count and the engine's plan when it made one (chat-steps.js planHtml).
  function liveHtml(live) {
    if (!live || !live.running) return "";
    var S = typeof window !== "undefined" ? window.JavisSteps : null;
    var plan = live.buoc && Array.isArray(live.buoc.plan) && live.buoc.plan.length ? live.buoc.plan : null;
    var line = live.steps ? tw("ajobs.live_steps", { n: live.steps }) : tw("ajobs.live_thinking");
    return '<section class="aj-sec aj-live"><h4 class="aj-sec-h">' + esc(tw("ajobs.live_title")) + "</h4>" +
      '<div class="aj-live-card"><div class="aj-live-line">' + ic("message-circle") + "<span>" + esc(line) + "</span></div>" +
      (plan && S && S.planHtml ? '<div class="steps-plan aj-live-plan">' + S.planHtml(plan, true) + "</div>" : "") +
      "</div></section>";
  }

  function html(data, ui) {
    ui = ui || {};
    var head = '<div class="aj-head">' + assignHtml(ui, data) + "</div>" + liveHtml(ui.live);
    if (ui.note) head += '<div class="aj-note" role="status">' + esc(ui.note) + "</div>";
    if (!data) return '<div class="aj">' + head + '<div class="aj-empty">' + esc(tw(ui.error ? "ajobs.load_err" : "ajobs.loading")) +
      (ui.error ? ' <button type="button" class="ws-btn aj-reload">' + esc(tw("ajobs.reload")) + "</button>" : "") + "</div></div>";
    var jobs = (data.jobs || []).filter(function (j) {
      return (!ui.filter || j.bucket === ui.filter) && (!ui.source || j.source === ui.source);
    });
    var errs = (data.errors || []).map(function (e) {
      return '<div class="aj-err">' + esc(tw("ajobs.source_err", { src: tw(SOURCE_KEY[e.source] || "ajobs.src.chat", { name: "" }) })) + "</div>";
    }).join("");
    var body;
    var anyAtAll = SOURCES.some(function (s) { return ((data.source_counts || {})[s] || 0) > 0; }) || (data.jobs || []).length;
    if (!jobs.length) {
      // The running chat turn above already says the assistant is working: no "no jobs yet" under it.
      body = (ui.live && ui.live.running && !anyAtAll) ? "" :
        '<div class="aj-empty">' + esc(tw(anyAtAll ? "ajobs.empty_filter" : ui.noAssign ? "ajobs.empty_core" : "ajobs.empty")) + "</div>";
    } else if (ui.filter) {
      body = '<ul class="aj-list">' + jobs.map(function (j) { return jobHtml(j, ui); }).join("") + "</ul>";
    } else {
      body = BUCKETS.map(function (b) {
        var part = jobs.filter(function (j) { return j.bucket === b; });
        if (!part.length) return "";
        var n = (data.counts && data.counts[b] != null) ? data.counts[b] : part.length;
        if (b === "done") return doneHtml(part, n, ui);
        return '<section class="aj-sec"><h4 class="aj-sec-h">' + esc(tw(BUCKET_KEY[b])) + ' <span class="aj-n">' + esc(n) +
          '</span></h4><ul class="aj-list">' + part.map(function (j) { return jobHtml(j, ui); }).join("") + "</ul></section>";
      }).join("");
    }
    body += archiveHtml(data.archived || [], ui);
    // Later pages hold finished jobs (they sort last): no "See more" under a folded Done.
    var folded = !ui.filter && !ui.doneOpen && jobs.some(function (j) { return j.bucket === "done"; });
    var more = data.next && !folded ? '<button type="button" class="ws-btn aj-more"' + (ui.loadingMore ? " disabled" : "") + ">" +
      esc(tw(ui.loadingMore ? "ajobs.loading" : "ajobs.more")) + "</button>" : "";
    var foot = '<div class="aj-foot">' + esc(tw(data.board === "off" ? "ajobs.foot_off" : "ajobs.foot", { n: data.max_workers || 2 })) +
      "</div>";
    return '<div class="aj">' + head + toolbarHtml(data, ui) + errs + body + more + foot + "</div>";
  }

  // Huy hiệu việc trên thẻ trợ lý (trang Cộng sự), tách khỏi công tắc Auto. 0.175.0: nói bằng CHỮ ("Cần bạn 1"); biểu
  // tượng bàn tay cũ đứng cạnh dấu ghim nên bị đọc thành "ghim bàn tay". 2026-12-03: chỉ còn "Cần bạn n". Việc đang chạy
  // đã có vòng xanh xoay quanh ảnh (statusOf), nên chữ "Đang làm n" chỉ lặp lại điều mắt đã thấy.
  function badgeHtml(c) {
    if (!c || !c.needs_you) return "";
    var label = tw("ajobs.dot_need", { n: c.needs_you });
    return '<span class="ws-jb" role="img" aria-label="' + esc(label) + '" title="' + esc(label) + '">' +
      '<span class="ws-jb-need">' + esc(tw("ajobs.chip_needs", { n: c.needs_you })) + "</span></span>";
  }

  // 0.191.1: one state per assistant, the most urgent first, drawn as a ring around the avatar (2026-12-02). 2026-12-03:
  // the ring tells which CHAT is busy, not which background job: red needs you (blocked, to review, or failed in the last
  // day), blue a chat turn of this assistant running now (`chatting`), green it answered and the owner has not read it
  // yet (`unread`, the count on the avatar). A job running, waiting or done in the background lights nothing.
  function statusOf(c, unread) {
    if (c && (c.needs_you || c.failed)) return "need";
    if (c && c.chatting) return "run";
    if (unread > 0) return "done";
    return "";
  }
  function statusText(c, unread) {
    var st = statusOf(c, unread);
    if (st === "need") return tw("ajobs.dot_need", { n: (c.needs_you || 0) + (c.failed || 0) });
    if (st === "run") return tw("ajobs.dot_chat");
    if (st === "done") return tw("ajobs.dot_replied");
    return "";
  }

  function readDoneOpen() {
    try { return typeof localStorage !== "undefined" && localStorage.getItem(DONE_OPEN_KEY) === "1"; } catch (e) { return false; }
  }

  function newNonce() {
    try { if (typeof crypto !== "undefined" && crypto.randomUUID) return crypto.randomUUID(); } catch (e) { /* cũ */ }
    return "n" + Date.now().toString(36) + Math.random().toString(36).slice(2, 10);
  }

  function changed() {
    try { window.dispatchEvent(new CustomEvent("javis:agent-jobs-changed")); } catch (e) { /* node */ }
  }

  // ───────────── gắn vào trang ─────────────
  // opts: { slug, name, brain: () => string, agents: () => [{slug, name}] (trợ lý KHÁC, để chọn người kiểm chứng),
  //         openChat(sessionId), openTeam(teamId, taskId), openWork(taskId) }
  function mount(host, opts) {
    if (!host) return null;
    var st = { data: null, nonce: "",
      ui: { filter: "", source: "", assignOpen: false, step: "edit", kind: "task", draft: "", criteria: "", target: "chat",
        link: "", verifier: "", verifyFor: null, targets: null, name: opts.name, cancelling: {}, busy: {}, canVerify: true,
        agents: [], noAssign: !!opts.noAssign, doneOpen: readDoneOpen(), askBox: {}, askDraft: {}, askErr: {},
        askPick: {}, askMore: {}, askDetail: {} } };
    var alive = true, seq = 0, timer = null, poll = null;
    function q(s) { return encodeURIComponent(s); }
    function others() {
      try { return (opts.agents ? opts.agents() : []) || []; } catch (e) { return []; }
    }
    function liveTurn() {
      try { return opts.liveTurn ? opts.liveTurn() : null; } catch (e) { return null; }
    }
    function draw() {
      if (!alive || !host.isConnected) return;
      st.ui.agents = others();
      st.ui.live = liveTurn();
      st.ui.canVerify = st.ui.agents.length > 0;
      var act = typeof document !== "undefined" ? document.activeElement : null;
      var keepId = act && host.contains && host.contains(act) && act.id ? act.id : "";
      var keep = keepId && act.selectionStart != null ? { s: act.selectionStart, e: act.selectionEnd } : null;
      host.innerHTML = html(st.data, st.ui);
      if (keepId && host.querySelector) {
        var nt = host.querySelector("#" + keepId);
        if (nt) { nt.focus(); if (keep) { try { nt.setSelectionRange(keep.s, keep.e); } catch (e) {} } }
      }
    }
    function listUrl(cursor, limit) {
      return "/agents/" + q(opts.slug) + "/jobs?brain=" + q(opts.brain()) + "&source=" + q(st.ui.source || "all") +
        "&bucket=" + q(st.ui.filter || "") + "&limit=" + limit + (cursor ? "&cursor=" + q(cursor) : "");
    }
    // keep: tải lại tại chỗ (đồng bộ trực tiếp) giữ số việc đang xem, không thu về trang đầu.
    function load(keep) {
      var forSlug = opts.slug, my = ++seq;
      var shown = keep && st.data ? (st.data.jobs || []).length : 0;
      var limit = Math.min(100, Math.max(PAGE, shown));
      return fetch(listUrl("", limit)).then(function (r) { return r.json(); }).then(function (j) {
        if (!alive || forSlug !== opts.slug || my !== seq) return;
        if (!j || !j.ok) { st.ui.error = true; draw(); return; }
        st.data = j; st.ui.error = false; draw();
      }, function () { if (alive && my === seq) { st.ui.error = true; draw(); } });
    }
    function loadMore() {
      if (!st.data || !st.data.next || st.ui.loadingMore) return;
      var my = seq, forSlug = opts.slug;
      st.ui.loadingMore = true; draw();
      fetch(listUrl(st.data.next, PAGE)).then(function (r) { return r.json(); }).then(function (j) {
        st.ui.loadingMore = false;
        if (!alive || forSlug !== opts.slug || my !== seq) return;
        if (!j || !j.ok) { st.ui.note = tw("ajobs.load_err"); draw(); return; }
        var have = {};
        (st.data.jobs || []).forEach(function (x) { have[x.id] = true; });
        st.data.jobs = (st.data.jobs || []).concat((j.jobs || []).filter(function (x) { return !have[x.id]; }));
        st.data.next = j.next; st.data.counts = j.counts; st.data.source_counts = j.source_counts;
        draw();
      }, function () { st.ui.loadingMore = false; st.ui.note = tw("ajobs.net_err"); draw(); });
    }
    // Đang gõ trong form Giao việc (hay đang dùng bộ gõ IME): không vẽ lại cả khung, kẻo mất chữ hay nhảy con trỏ (review
    // 0.142.0, #3). Hẹn lại tới khi rời form; đóng form thì tải lại như thường.
    function typing() {
      var act = typeof document !== "undefined" ? document.activeElement : null;
      return st.ui.assignOpen || !!host._ajComposing || !!(act && host.contains && host.contains(act) &&
        (act.tagName === "TEXTAREA" || act.tagName === "INPUT" || act.tagName === "SELECT"));
    }
    function schedule() {
      if (!alive) return;
      if (timer) clearTimeout(timer);
      timer = setTimeout(function () {
        timer = null;
        if (!alive || !host.isConnected) return;
        if (typing()) { schedule(); return; }
        load(true);
      }, RELOAD_MS);
    }
    function loadTargets() {
      st.ui.targetsLoading = true; draw();
      fetch("/agents/" + q(opts.slug) + "/jobs/verify-targets?brain=" + q(opts.brain())).then(function (r) { return r.json(); })
        .then(function (j) { st.ui.targetsLoading = false; st.ui.targets = (j && j.ok && j.items) || []; draw(); },
          function () { st.ui.targetsLoading = false; st.ui.targets = []; draw(); });
    }
    function markJobs(ids, state) {
      return jsonPost("/jobs/marks", { brain: opts.brain(), ids: ids, state: state }).then(function (r) {
        if (!r.ok) { st.ui.note = tw("ajobs.mark_err"); draw(); return; }
        changed(); load(true);
      });
    }
    function byId(id) { return ((st.data && st.data.jobs) || []).filter(function (x) { return x.id === id; })[0]; }
    function jsonPost(url, body) {
      return fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) })
        .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j2) { return { ok: r.ok && j2.ok !== false, j: j2, status: r.status }; }); });
    }
    function cancelJob(j) {
      var c = j.cancel || {};
      if (typeof confirm === "function" && !confirm(tw("ajobs.cancel_confirm", { title: titleText(j) }))) return;
      st.ui.cancelling[j.id] = true; draw();
      var b = q(opts.brain()), req;
      if (c.kind === "team") req = jsonPost("/teams/" + q(c.team_id) + "/tasks/" + q(c.task_id) + "/cancel?brain=" + b);
      else if (c.kind === "kanban") {
        var fd = new FormData(); fd.append("id", c.task_id); fd.append("brain", opts.brain());
        req = fetch("/kanban/task/cancel", { method: "POST", body: fd })
          .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j2) { return { ok: r.ok && j2.ok !== false, j: j2 }; }); });
      } else if (c.kind === "goal") {
        req = jsonPost("/goals/" + q(c.goal_id) + "/commands?brain=" + b, { command: "cancel", expected_revision: c.revision });
      } else return;
      req.then(function (res) {
        delete st.ui.cancelling[j.id];
        st.ui.note = res.ok ? tw("ajobs.cancelled_note", { title: titleText(j) }) : tw("ajobs.cancel_err", { e: (res.j && res.j.error) || "" });
        changed(); load(true);
      }, function () { delete st.ui.cancelling[j.id]; st.ui.note = tw("ajobs.net_err"); draw(); });
    }
    function postForm(url, fields) {
      var fd = new FormData();
      Object.keys(fields).forEach(function (k) { fd.append(k, fields[k]); });
      return fetch(url, { method: "POST", body: fd })
        .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j2) { return { ok: r.ok && j2.ok !== false, j: j2 }; }); });
    }
    // One decision on a Needs you card, through the same routes the Tasks page uses. `what`: send (the text in the
    // card's box: an answer, a fix note or a change request), accept, approve, grant, retry.
    var ASK_OK = { answer: "ajobs.ask.ok.answer", fix: "ajobs.ask.ok.fix", change: "ajobs.ask.ok.change", accept: "ajobs.ask.ok.accept",
      approve: "ajobs.ask.ok.approve", grant: "ajobs.ask.ok.grant", retry: "ajobs.ask.ok.retry" };
    function askDo(j, what) {
      var a = j.ask || {}, b = opts.brain(), id = a.task_id, req;
      if (!id || st.ui.busy[j.id]) return;
      var text = String(st.ui.askDraft[j.id] || "").trim();
      if (what === "send") what = boxOf(j, st.ui);
      if (what === "redo") { what = "fix"; text = ""; }
      if ((what === "answer" || what === "change") && !text) {
        st.ui.askErr[j.id] = tw("ajobs.ask.need_text"); draw();
        var ta = host.querySelector && host.querySelector("#" + boxId(j)); if (ta && ta.focus) ta.focus();
        return;
      }
      if (what === "grant" && typeof confirm === "function" && !confirm(tw("kanban.confirm_grant"))) return;
      if (what === "answer" && a.via === "answer") req = postForm("/kanban/task/answer", { id: id, answer: text, brain: b });
      else if (what === "answer" || what === "change") req = postForm("/kanban/task/followup", { id: id, text: text, brain: b });
      else if (what === "fix") req = postForm("/kanban/task/acceptance", { id: id, decision: "fix", note: fixNote(j, st.ui, text), brain: b });
      else if (what === "accept") req = postForm("/kanban/task/acceptance", { id: id, decision: "accept", brain: b });
      else if (what === "approve") req = postForm("/kanban/task/move", { id: id, status: "done", brain: b });
      else if (what === "grant") req = postForm("/kanban/task/grant", { id: id, brain: b });
      else if (what === "retry") req = postForm("/kanban/task/retry", { id: id, brain: b });
      else return;
      st.ui.busy[j.id] = true; delete st.ui.askErr[j.id]; draw();
      req.then(function (res) {
        delete st.ui.busy[j.id];
        if (!res.ok) { st.ui.askErr[j.id] = tw("ajobs.action_err", { e: (res.j && res.j.error) || "" }); draw(); return; }
        delete st.ui.askDraft[j.id]; delete st.ui.askBox[j.id]; delete st.ui.askPick[j.id];
        // Queued is not running: with AI self-running off the job only waits in the queue, so say so.
        st.ui.note = tw(ASK_OK[what], { title: cleanTitle(titleText(j), opts.name) }) +
          (res.j && res.j.orchestration === "off" && what !== "accept" && what !== "approve" ? " " + tw("ajobs.ask.ok_board_off") : "");
        changed(); load(true);
      }, function () { delete st.ui.busy[j.id]; st.ui.askErr[j.id] = tw("ajobs.net_err"); draw(); });
    }
    // AI self-running off: turn it on for the brain (the Tasks page's own switch), or run this one job now.
    function turnOn() {
      st.ui.busy.orch = true; draw();
      postForm("/kanban/orchestration", { mode: "auto", brain: opts.brain() }).then(function (res) {
        delete st.ui.busy.orch;
        st.ui.note = res.ok ? tw("ajobs.wait.ok_on") : tw("ajobs.action_err", { e: (res.j && res.j.error) || "" });
        changed(); load(true);
      }, function () { delete st.ui.busy.orch; st.ui.note = tw("ajobs.net_err"); draw(); });
    }
    function startJob(j) {
      var id = j.start && j.start.task_id;
      if (!id || st.ui.busy[j.id]) return;
      st.ui.busy[j.id] = true; draw();
      postForm("/kanban/run", { id: id, brain: opts.brain() }).then(function (res) {
        delete st.ui.busy[j.id];
        st.ui.note = res.ok ? tw("ajobs.wait.ok_run", { title: cleanTitle(titleText(j), opts.name) })
          : tw("ajobs.action_err", { e: (res.j && res.j.error) || "" });
        changed(); load(true);
      }, function () { delete st.ui.busy[j.id]; st.ui.note = tw("ajobs.net_err"); draw(); });
    }
    function onKey(e) {
      var t = e.target;
      if (!t || !t.classList || !t.classList.contains("aj-ask-ta")) return;
      var j = byId(t.dataset.ajAskTa);
      if (!j) return;
      if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); askDo(j, "send"); return; }
      if (e.key === "Escape" && boxOf(j, st.ui) !== "answer") { delete st.ui.askBox[j.id]; draw(); }
    }
    function resumeJob(j) {
      var r0 = j.resume || {};
      st.ui.busy[j.id] = true; draw();
      jsonPost("/goals/" + q(r0.goal_id) + "/commands?brain=" + q(opts.brain()), { command: "resume", expected_revision: r0.revision })
        .then(function (res) {
          delete st.ui.busy[j.id];
          var ok = r0.label === "retry" ? "ajobs.retried_note" : "ajobs.resumed_note";
          st.ui.note = res.ok ? tw(ok, { title: titleText(j) }) : tw("ajobs.action_err", { e: (res.j && res.j.error) || "" });
          changed(); load(true);
        }, function () { delete st.ui.busy[j.id]; st.ui.note = tw("ajobs.net_err"); draw(); });
    }
    function prioJob(j) {
      var p = j.priority || {};
      st.ui.busy[j.id] = true; draw();
      jsonPost("/teams/" + q(p.team_id) + "/queue/" + q(p.task_id) + "/priority?brain=" + q(opts.brain()),
        { on: !!p.on, expected_queue_version: p.version })
        .then(function (res) {
          delete st.ui.busy[j.id];
          st.ui.note = res.ok ? "" : (res.j && res.j.code === "queue_changed" ? tw("ajobs.queue_changed")
            : tw("ajobs.action_err", { e: (res.j && res.j.error) || "" }));
          load(true);
        }, function () { delete st.ui.busy[j.id]; st.ui.note = tw("ajobs.net_err"); draw(); });
    }
    function resetForm() {
      st.nonce = "";
      st.ui.assignOpen = false; st.ui.step = "edit"; st.ui.kind = "task"; st.ui.draft = ""; st.ui.criteria = "";
      st.ui.target = "chat"; st.ui.link = ""; st.ui.verifyFor = null; st.ui.verifier = ""; st.ui.assignError = "";
    }
    function openForm(verifyJob) {
      resetForm();
      st.ui.assignOpen = true; st.ui.note = "";
      if (verifyJob) {
        st.ui.kind = "verify"; st.ui.verifyFor = { id: verifyJob.id, title: titleText(verifyJob) };
        st.ui.link = verifyJob.id;
        var o = others(); st.ui.verifier = o.length ? o[0].slug : "";
      }
      draw();
      var ta = host.querySelector && host.querySelector(".aj-text"); if (ta && ta.focus) ta.focus();
    }
    function validate() {
      if (!String(st.ui.draft || "").trim()) return tw("ajobs.need_text");
      if (st.ui.kind === "verify" && !String(st.ui.criteria || "").trim()) return tw("ajobs.need_crit");
      if (st.ui.verifyFor && !st.ui.verifier) return tw("ajobs.need_verifier");
      return "";
    }
    function send() {
      var bad = validate();
      if (bad) { st.ui.step = "edit"; st.ui.assignError = bad; draw(); return; }
      if (!st.nonce) st.nonce = newNonce();   // gửi lại sau rớt mạng: cùng mã, server trả đúng việc cũ
      st.ui.sending = true; st.ui.assignError = ""; draw();
      var slug = st.ui.verifyFor ? st.ui.verifier : opts.slug;
      var body = { text: String(st.ui.draft).trim(), criteria: String(st.ui.criteria || "").trim(), nonce: st.nonce,
        kind: st.ui.kind, target: st.ui.verifyFor ? "chat" : (st.ui.target || "chat") };
      if (st.ui.kind === "verify" && st.ui.link) body.link = st.ui.link;
      var forOther = !!st.ui.verifyFor, who = forOther ? verifierName(st.ui) : opts.name;
      jsonPost("/agents/" + q(slug) + "/jobs?brain=" + q(opts.brain()), body).then(function (res) {
        st.ui.sending = false;
        var j = res.j || {};
        if (!res.ok) { st.ui.assignError = j.error || tw("ajobs.net_err"); draw(); return; }
        var team = String(body.target).indexOf("team:") === 0;
        resetForm();
        st.ui.note = team ? tw("ajobs.assigned_team") : forOther ? tw("ajobs.assigned_other", { name: who })
          : tw(j.board === "off" ? "ajobs.assigned_off" : "ajobs.assigned");
        changed(); load(true);
      }, function () { st.ui.sending = false; st.ui.assignError = tw("ajobs.net_err"); draw(); });
    }
    function openTarget(open) {
      if (!open) return;
      if (open.kind === "team" && opts.openTeam) opts.openTeam(open.team_id, open.task_id);
      else if (open.kind === "workflow") { if (opts.openWorkflow) opts.openWorkflow(open.slug, open.session_id || ""); }
      else if (open.kind === "chat" && open.session_id && opts.openChat) opts.openChat(open.session_id);
      // A reminder or loop lives on the Tasks page, where it is switched on, off, edited or run now.
      else if (open.kind === "tasks") {
        if (typeof window !== "undefined" && window.JavisNav && window.JavisNav.go) window.JavisNav.go("tasks");
      }
      else if (opts.openWork) opts.openWork(open.task_id);
    }
    function onInput(e) {
      var t = e.target, cl = t && t.classList;
      if (!cl) return;
      if (cl.contains("aj-src-sel") || cl.contains("aj-status-sel")) {
        if (e.type === "input") return;            // a select fires input AND change: act once, on change
        if (cl.contains("aj-src-sel")) st.ui.source = t.value; else st.ui.filter = t.value;
        draw(); load(false); return;
      }
      if (cl.contains("aj-ask-ta")) { st.ui.askDraft[t.dataset.ajAskTa] = t.value; return; }
      if (cl.contains("aj-pt-ck")) {
        if (e.type === "input") return;            // a tick box fires input AND change: act once, on change
        var pid = t.dataset.ajPt, pi = Number(t.dataset.i), cur = (st.ui.askPick[pid] || []).filter(function (x) { return x !== pi; });
        if (t.checked) cur.push(pi);
        st.ui.askPick[pid] = cur.sort(function (x, y) { return x - y; });
        draw(); return;
      }
      if (cl.contains("aj-crit")) { st.ui.criteria = t.value; st.nonce = ""; return; }
      if (cl.contains("aj-text")) { st.ui.draft = t.value; st.nonce = ""; return; }
      if (cl.contains("aj-target")) { st.ui.target = t.value; st.nonce = ""; return; }
      if (cl.contains("aj-link-sel")) { st.ui.link = t.value; st.nonce = ""; return; }
      if (cl.contains("aj-verifier")) { st.ui.verifier = t.value; st.nonce = ""; return; }
    }
    function onClick(e) {
      var t = e.target.closest ? e.target.closest("button") : null;
      if (!t || !host.contains(t)) return;
      var d = t.dataset || {};
      if (d.ajKind !== undefined) {
        st.ui.kind = d.ajKind === "verify" ? "verify" : "task"; st.nonce = ""; st.ui.assignError = "";
        if (st.ui.kind === "verify" && st.ui.targets == null && !st.ui.targetsLoading) loadTargets(); else draw();
        return;
      }
      if (t.classList.contains("aj-assign-open")) { openForm(null); return; }
      if (t.classList.contains("aj-assign-cancel")) { resetForm(); draw(); return; }
      if (t.classList.contains("aj-assign-next")) {
        var bad = validate();
        st.ui.assignError = bad; if (!bad) st.ui.step = "confirm";
        draw(); return;
      }
      if (t.classList.contains("aj-assign-edit")) { st.ui.step = "edit"; draw(); return; }
      if (t.classList.contains("aj-assign-send")) { send(); return; }
      if (t.classList.contains("aj-reload")) { st.ui.error = false; draw(); load(false); return; }
      if (t.classList.contains("aj-more")) { loadMore(); return; }
      if (d.ajArchive) { markJobs([d.ajArchive], "archived"); return; }
      if (d.ajUnarchive) { markJobs([d.ajUnarchive], ""); return; }
      if (d.ajDelete) { markJobs([d.ajDelete], "deleted"); return; }
      if (t.classList.contains("aj-done-toggle")) {
        st.ui.doneOpen = !st.ui.doneOpen;
        try { localStorage.setItem(DONE_OPEN_KEY, st.ui.doneOpen ? "1" : "0"); } catch (e) { /* private window */ }
        draw(); return;
      }
      if (t.classList.contains("aj-arch-toggle")) { st.ui.archOpen = !st.ui.archOpen; draw(); return; }
      if (t.classList.contains("aj-arch-clear")) {
        var all = ((st.data && st.data.archived) || []).map(function (x) { return x.id; });
        if (all.length && (typeof window === "undefined" || window.confirm(tw("ajobs.archive_clear_confirm", { n: all.length })))) {
          markJobs(all, "deleted");
        }
        return;
      }
      if (d.ajOrchOn) { if (!st.ui.busy.orch) turnOn(); return; }
      if (d.ajStart) { var js = byId(d.ajStart); if (js) startJob(js); return; }
      if (d.ajAskMore) { st.ui.askMore[d.ajAskMore] = !st.ui.askMore[d.ajAskMore]; draw(); return; }
      if (d.ajAskDetail) { st.ui.askDetail[d.ajAskDetail] = !st.ui.askDetail[d.ajAskDetail]; draw(); return; }
      var ja = byId(d.ajAskSend || d.ajAskAccept || d.ajAskApprove || d.ajAskGrant || d.ajAskRetry || d.ajAskRedo || d.ajAskBox ||
        d.ajAskClose || "");
      if (ja) {
        if (d.ajAskBox) {
          st.ui.askBox[ja.id] = askKind(ja) === "check" ? "fix" : "change"; delete st.ui.askErr[ja.id]; draw();
          var box = host.querySelector && host.querySelector("#" + boxId(ja)); if (box && box.focus) box.focus();
          return;
        }
        if (d.ajAskClose) { delete st.ui.askBox[ja.id]; delete st.ui.askErr[ja.id]; draw(); return; }
        askDo(ja, d.ajAskSend ? "send" : d.ajAskAccept ? "accept" : d.ajAskApprove ? "approve" : d.ajAskGrant ? "grant"
          : d.ajAskRedo ? "redo" : "retry");
        return;
      }
      if (d.ajCancel) { var jc = byId(d.ajCancel); if (jc) cancelJob(jc); return; }
      if (d.ajResume) { var jr = byId(d.ajResume); if (jr) resumeJob(jr); return; }
      if (d.ajFix === "models") {
        if (typeof window !== "undefined" && window.JavisNav && window.JavisNav.go) window.JavisNav.go("models");
        return;
      }
      if (d.ajPrio) { var jp = byId(d.ajPrio); if (jp) prioJob(jp); return; }
      if (d.ajVerify) { var jv = byId(d.ajVerify); if (jv) openForm(jv); return; }
      if (d.ajLink) { var jl = byId(d.ajLink); if (jl && jl.link) openTarget(jl.link.open); return; }
      if (d.ajOpen) { var j = byId(d.ajOpen); if (j) openTarget(j.open); }
    }
    // Khung `host` sống qua nhiều lần gắn (đổi trợ lý, đổi tab). Trình nghe gắn MỘT lần cho khung và chuyển cho lần gắn
    // đang sống; gắn chồng là một lần bấm Giao gửi nhiều việc, một lần Huỷ hỏi nhiều lần (review 0.142.0, #1).
    host._ajActive = { input: onInput, click: onClick, key: onKey };
    if (!host._ajWired) {
      host._ajWired = true;
      host.addEventListener("input", function (e) { if (host._ajActive) host._ajActive.input(e); });
      host.addEventListener("change", function (e) { if (host._ajActive) host._ajActive.input(e); });
      host.addEventListener("click", function (e) { if (host._ajActive) host._ajActive.click(e); });
      host.addEventListener("keydown", function (e) { if (host._ajActive && host._ajActive.key) host._ajActive.key(e); });
      host.addEventListener("compositionstart", function () { host._ajComposing = true; });
      host.addEventListener("compositionend", function () { host._ajComposing = false; });
    }
    var mine = host._ajActive;
    // Đồng bộ trực tiếp: các sự kiện của app gộp nhịp rồi tải lại tại chỗ. Gỡ ở destroy.
    var EVENTS = ["javis:team-event", "javis:resonance-agents-changed", "javis:sessions-changed", "javis:agent-jobs-changed"];
    var hasWin = typeof window !== "undefined" && window.addEventListener;
    // Performance (2026-11-05): switching to another chat (reason "open") adds no job: no reload for it.
    var onEvent = function (e) { if (e && e.detail && e.detail.reason === "open") return; schedule(); };
    if (hasWin) EVENTS.forEach(function (ev) { window.addEventListener(ev, onEvent); });
    // A step of the chat turn beside: redraw only (no server call). Not while the owner types in the Assign form.
    // When the turn ends the card goes and the list reloads, since the turn may have queued a job.
    var wasLive = false;
    var onTurn = function () {
      if (!alive || typing()) return;
      var lv = liveTurn(), now = !!(lv && lv.running);
      if (now || wasLive) draw();
      if (wasLive && !now) schedule();
      wasLive = now;
    };
    if (hasWin) window.addEventListener("javis:chat-turn", onTurn);
    if (typeof setInterval === "function") {
      poll = setInterval(function () {
        if (typeof document !== "undefined" && document.hidden) return;
        schedule();
      }, POLL_MS);
      if (poll && poll.unref) poll.unref();   // node (test): nhịp hỏi không giữ tiến trình sống
    }
    draw();
    load(false);
    return { reload: function () { return load(true); }, state: function () { return st; }, schedule: schedule,
      destroy: function () {
        alive = false;
        if (host._ajActive === mine) host._ajActive = null;
        if (timer) { clearTimeout(timer); timer = null; }
        if (poll) { clearInterval(poll); poll = null; }
        if (hasWin && window.removeEventListener) {
          EVENTS.forEach(function (ev) { window.removeEventListener(ev, onEvent); });
          window.removeEventListener("javis:chat-turn", onTurn);
        }
      } };
  }

  // Huy hiệu cho cả brain: GET /agents/jobs/counts -> { slug: {running, needs_you} }. Lỗi thì null (giữ bản cũ).
  function loadCounts(brain) {
    return fetch("/agents/jobs/counts?brain=" + encodeURIComponent(brain)).then(function (r) { return r.json(); })
      .then(function (j) { return j && j.ok ? (j.counts || {}) : null; }, function () { return null; });
  }

  var api = { html: html, liveHtml: liveHtml, jobHtml: jobHtml, askHtml: askHtml, askKind: askKind, fixNote: fixNote, waitHtml: waitHtml, cleanTitle: cleanTitle,
    shortPaths: shortPaths, waitText: waitText, toolbarHtml: toolbarHtml, assignHtml: assignHtml,
    confirmHtml: confirmHtml, titleText: titleText, outcomeText: outcomeText, resultText: resultText, badgeHtml: badgeHtml, archiveHtml: archiveHtml, doneHtml: doneHtml, whenText: whenText, repeatText: repeatText, statusOf: statusOf, statusText: statusText, nextText: nextText, reasonText: reasonText, relTime: relTime, mount: mount, loadCounts: loadCounts,
    RELOAD_MS: RELOAD_MS, setStrings: function (o) { STR = o || {}; } };
  if (typeof window !== "undefined") window.JavisAgentJobs = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})();
