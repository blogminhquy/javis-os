/* chat-card.js - interactive cards inside a Javis answer (0.201.0).

   Idea borrowed from OpenMausBot's chat widgets. An answer may carry hidden blocks
       <!-- JAVIS_CARD: {"type": "chart" | "stats" | "buttons" | "checklist" | "...", ...} -->
   and the chat draws them in place:
     chart    {"title", "kind": "bar"|"line", "labels": [..], "series": [{"name", "data": [numbers]}]}
     stats    {"title", "items": [{"label", "value", "delta"}]}        a row of number tiles
     buttons  {"title", "buttons": [{"label", "reply"}]}               each sends `reply` (or its label) as your message
   The blocks are drawn by markdownToHtml (chat-render.js), so live answers, history and pushed messages
   look the same. Telegram and other text channels get a plain-text version (server/channel_context.py).

   Everything in a card is model output: escaped, numbers coerced, sizes capped, and strings that look like
   secrets are masked before drawing. Only an explicit click can add a task (chat-controls.js).
   See server/channel_context.py for the visual answer vocabulary.

   `parse` and `html` are pure (tested under node). */
(function () {
  "use strict";

  var RE = /<!--\s*JAVIS_CARD:\s*([\s\S]*?)\s*-->/g;
  var MAX_POINTS = 24, MAX_SERIES = 3, MAX_TILES = 6, MAX_BUTTONS = 4, MAX_TEXT = 80;
  var SECRET = /\b(?:(?:sk|gsk|rk|xai)[_-][A-Za-z0-9_-]{8,}|gh[pousr]_[A-Za-z0-9]{8,}|AIza[0-9A-Za-z_-]{20,}|eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}|\d{8,}:[-A-Za-z0-9_]{30,})/g;

  function esc(s) {
    return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  function txt(s, max) {
    if (s && typeof s === "object") return "";
    var v = String(s == null ? "" : s).replace(SECRET, "••••").replace(/\s+/g, " ").trim();
    var m = max || MAX_TEXT;
    return v.length > m ? v.slice(0, m - 1) + "…" : v;
  }
  function num(v) {
    if (v && typeof v === "object") return 0;
    var n = typeof v === "number" ? v : parseFloat(String(v == null ? "" : v).replace(/[^\d.\-]/g, ""));
    return isFinite(n) && Math.abs(n) <= 1e100 ? n : 0;
  }

  function parse(json) {
    var o;
    try { o = JSON.parse(json); } catch (e) { return null; }
    if (!o || typeof o !== "object") return null;
    var title = txt(o.title, 100);
    if (o.type === "chart") {
      var labels = (Array.isArray(o.labels) ? o.labels : []).slice(0, MAX_POINTS).map(function (l) { return txt(l, 24); });
      var series = (Array.isArray(o.series) ? o.series : []).slice(0, MAX_SERIES).map(function (s) {
        return { name: txt(s && s.name, 40), data: (Array.isArray(s && s.data) ? s.data : []).slice(0, labels.length).map(num) };
      }).filter(function (s) { return s.data.length; });
      if (!labels.length || !series.length) return null;
      return { type: "chart", title: title, kind: ["line","area","pie","horizontal"].includes(o.kind) ? o.kind : "bar", labels: labels, series: series };
    }
    if (o.type === "stats") {
      var items = (Array.isArray(o.items) ? o.items : []).map(function (i) {
        return { icon:safeIcon(i && i.icon), label: txt(i && i.label, 40), value: txt(i && i.value, 24), delta: txt(i && i.delta, 24) };
      }).filter(function (i) { return i.label && i.value; }).slice(0, MAX_TILES);
      return items.length ? { type: "stats", title: title, items: items } : null;
    }
    if (o.type === "buttons") {
      var buttons = (Array.isArray(o.buttons) ? o.buttons : []).map(function (b) {
        return { label: txt(b && b.label, 40), reply: txt((b && b.reply) || (b && b.label), 400) };
      }).filter(function (b) { return b.label; }).slice(0, MAX_BUTTONS);
      return buttons.length ? { type: "buttons", title: title, buttons: buttons } : null;
    }
    return parseVisual(o, title);
  }


  function tw(k) {
    return typeof window !== "undefined" && window.t ? window.t(k) : k;
  }
  function icon(name) {
    if (!name || typeof window === "undefined" || !window.ic) return "";
    return window.ic(Object.prototype.hasOwnProperty.call(window.LucideIcons || {}, name) ? name : "info");
  }
  function itemsOf(arr, count) {
    return Array.isArray(arr) ? arr.slice(0, count).filter(i => i && typeof i === "object") : [];
  }
  function safeIcon(name) {
    return typeof name === "string" && /^[a-z][a-z0-9-]{0,31}$/.test(name) ? name : "";
  }
  function link(value, image) {
    if (typeof value !== "string" || value.length > 1024 || /[<>"\\\x00-\x1f]/.test(value)) return "";
    if (value.replace(SECRET, "") !== value) return "";
    if (/^https:\/\//i.test(value)) {
      try {
        const u = new URL(value);
        if (!u.username && !u.password) return u.href;
      } catch (e) {}
    }
    return image && !/^\/|:|(?:^|\/)\.\.(?:\/|$)/.test(value) && /\.(png|webp|jpe?g|gif|svg|avif)$/i.test(value) ? value : "";
  }
  function parseVisual(o, title) {
    const type = o.type;
    if (type === "table") {
      const columns = Array.isArray(o.columns) ? o.columns.slice(0, 8).map(x => txt(x, 48)) : [];
      const rows = itemsOf(o.rows, 50).filter(Array.isArray).map(row => columns.map((_, j) => txt(row[j], 160)));
      return columns.length && rows.length ? {type, title, columns, rows} : null;
    }
    if (type === "calculator" || type === "form") {
      const fields = itemsOf(o.fields, 6).map(f => {
        const min = num(f.min), max = num(f.max);
        return {label:txt(f.label), unit:txt(f.unit, 16), min, max, step:Math.abs(num(f.step)) || "any",
          value: max > min ? Math.max(min, Math.min(max, num(f.value))) : num(f.value)};
      });
      const results = itemsOf(o.results, 6).map(r => ({
        label:txt(r.label), unit:txt(r.unit, 16), formula:txt(r.formula, 100)
      })).filter(r => r.label && /^[a-f0-9.+*/() -]+$/.test(r.formula));
      return fields.length && fields.every(f => f.label) && (type === "form" || results.length) ?
        {type, title, fields, results} : null;
    }
    if (!["checklist","timeline","flow","list","progress","details","choice","gallery","sources"].includes(type)) return null;
    const items = itemsOf(o.items, 24).map(i => ({
      label:txt(i.label, 160), detail:txt(i.detail, 360), icon:safeIcon(i.icon),
      value:Math.min(100, Math.max(0, num(i.value))), done:i.done === true,
      src:link(i.src, true), url:link(i.url, false)
    })).filter(i => i.label && (type !== "sources" || i.url));
    return items.length ? {type, title, items, multi:o.multi === true} : null;
  }

  // Only arithmetic on positional numeric fields. Never interpret model text as JS.
  function compute(formula, values) {
    if (typeof formula !== "string" || !formula || formula.length > 100) return null;
    const tokens = formula.match(/\d+(?:\.\d+)?|[^\s]/g) || [];
    let pos = 0;
    function factor() {
      const token = tokens[pos++];
      if (token === "-") return -factor();
      if (token === "(") {
        const v = sum();
        return tokens[pos++] === ")" ? v : NaN;
      }
      if (/^[a-f]$/.test(token)) return Number(values[token.charCodeAt(0) - 97]);
      return /^\d/.test(token) ? Number(token) : NaN;
    }
    function product() {
      let v = factor();
      while (tokens[pos] === "*" || tokens[pos] === "/") {
        v = tokens[pos++] === "*" ? v * factor() : v / factor();
      }
      return v;
    }
    function sum() {
      let v = product();
      while (tokens[pos] === "+" || tokens[pos] === "-") {
        v = tokens[pos++] === "+" ? v + product() : v - product();
      }
      return v;
    }
    const result = sum();
    return pos === tokens.length && Number.isFinite(result) ? result : null;
  }
  function format(n) {
    const lang = typeof document !== "undefined" && document.documentElement && document.documentElement.lang;
    return n == null ? "?" : n.toLocaleString(lang || undefined, {maximumFractionDigits:4});
  }
  function media(i, ctx) {
    if (!i.src || !ctx || !ctx.image) return "";
    return ctx.image(i.src, i.label);
  }
  function sendButton() {
    return '<button class="vc-send" type="button" disabled>' + icon("send") + esc(tw("visual.send")) + '</button>';
  }
  function fieldsHtml(c) {
    const calc = c.type === "calculator";
    const fields = c.fields.map(f => {
      const bounds = f.max > f.min ? ' min="'+f.min+'" max="'+f.max+'" step="'+f.step+'"' : '';
      return '<div class="vc-field"><span>'+esc(f.label)+'</span>' +
        (calc ? '<input type="number" aria-label="'+esc(f.label)+'" value="'+f.value+'"'+(bounds || ' step="any"')+'><span>'+esc(f.unit)+'</span>' +
          (bounds ? '<input aria-label="'+esc(f.label)+'" type="range" value="'+f.value+'"'+bounds+'>' : '') :
          '<input type="text" aria-label="'+esc(f.label)+'" autocomplete="off" maxlength="180">')+'</div>';
    }).join("");
    if (!calc) return fields + sendButton();
    return fields + '<div class="vc-stats" aria-live="polite">'+c.results.map(r =>
      '<div><span>'+esc(r.label)+'</span><strong><output data-formula="'+esc(r.formula)+'">'+
      format(compute(r.formula,c.fields.map(f=>f.value)))+'</output> '+esc(r.unit)+'</strong></div>').join("")+'</div>';
  }
  function visualHtml(c, ctx) {
    if (c.type === "calculator" || c.type === "form") return fieldsHtml(c);
    if (c.type === "table") {
      return '<input class="vc-filter" type="search" aria-label="'+esc(tw("visual.filter"))+'" placeholder="'+esc(tw("visual.filter"))+'">' +
        '<div class="vc-scroll"><table><thead><tr>'+c.columns.map(x=>'<th><button type="button">'+esc(x)+icon("arrow-up-down")+
        '</button></th>').join("")+'</tr></thead><tbody>'+c.rows.map(row=>'<tr>'+row.map(x=>'<td>'+esc(x)+'</td>').join("")+
        '</tr>').join("")+'</tbody></table></div>';
    }
    let before = "", after = "";
    if (c.type === "checklist") {
      const n = c.items.filter(i=>i.done).length;
      before = '<div class="vc-meter"><progress value="'+n+'" max="'+c.items.length+'"></progress><output aria-live="polite">'+
        n+'/'+c.items.length+'</output></div>';
      after = '<div class="vc-status" role="status"></div>';
    }
    if (c.type === "choice") after = sendButton();
    return before + '<div class="vc-items">'+c.items.map((i, idx) => {
      const label = '<b>'+esc(i.label)+'</b>', detail = i.detail ? '<span class="vc-detail">'+esc(i.detail)+'</span>' : "";
      const copy = '<span class="vc-copy">'+label+detail+'</span>';
      switch (c.type) {
        case "sources": return '<a href="'+esc(i.url)+'" target="_blank" rel="noopener noreferrer">'+icon("arrow-right")+esc(i.label)+'</a>';
        case "gallery": return '<div>'+media(i, ctx)+copy+'</div>';
        case "details": return '<details><summary>'+esc(i.label)+'</summary>'+detail+'</details>';
        case "progress": return '<div>'+label+' <span>'+i.value+'%</span><progress max="100" value="'+i.value+'"></progress>'+detail+'</div>';
        case "choice": return '<label class="vc-row"><input type="'+(c.multi?"checkbox":"radio")+'">'+copy+'</label>';
        case "checklist": return '<div class="vc-row"><label><input type="checkbox" '+(i.done?"checked":"")+'>'+copy+'</label>'+
          '<button type="button" class="vc-add" hidden aria-label="'+esc(tw("visual.add")+" · "+i.label)+'" title="'+esc(tw("visual.add"))+'">'+
          icon("plus")+'</button></div>';
        case "flow": return (idx ? '<div class="vc-arrow">'+icon("arrow-down")+'</div>' : "")+'<div class="vc-step">'+copy+'</div>';
        default: return '<div class="vc-row">'+(i.src ? media(i,ctx) : '<span class="vc-icon">'+
          (i.icon ? icon(i.icon) : c.type==="timeline" ? idx+1 : icon("info"))+'</span>')+copy+'</div>';
      }
    }).join("")+'</div>'+after;
  }
  function chartRows(c) {
    const values = c.series.flatMap(s=>s.data);
    const max = Math.max(0,...values), min = Math.min(0,...values), span = max-min || 1;
    const pie = c.kind==="pie" && c.series.length===1 && min===0 && max>0;
    const colors = COLORS.concat(["var(--red)", "var(--accent2)", "var(--text2)"]);
    let angle = 0;
    const total = values.reduce((a,b)=>a+b,0);
    const slices = [];
    const rows = c.labels.map((label,i)=>c.series.map((s,j)=>{
      if (s.data[i] == null) return "";
      const v = s.data[i], color = colors[(pie ? i : j)%colors.length];
      const text = esc(label)+(c.series.length>1 ? " · "+esc(s.name) : "");
      if (pie) {
        const start = angle;
        angle += v/total*100;
        slices.push(color+' '+start+'% '+angle+'%');
      }
      return '<div class="vc-bar"><span>'+(pie ? '<i style="background:'+color+'"></i>' : '')+
        text+'</span><b>'+format(v)+'</b></div>'+(pie ? '' :
        '<div class="vc-track"><div style="margin-left:'+((Math.min(0,v)-min)/span*100)+'%;width:'+
        Math.abs(v)/span*100+'%;background:'+color+'"></div></div>');
    }).join("")).join("");
    return (pie ? '<div class="vc-pie" style="background:conic-gradient('+slices.join(",")+')"></div>' : '')+rows;
  }
  var COLORS = ["var(--accent, #4f8cff)", "var(--green, #34a853)", "var(--warn-ink, #e0a030)"];

  function chartSvg(c) {
    var W = 320, H = 160, P = 24, n = c.labels.length;
    var all = [];
    c.series.forEach(function (s) { all = all.concat(s.data); });
    var max = Math.max.apply(null, all.concat([0])), min = Math.min.apply(null, all.concat([0]));
    var span = (max - min) || 1;
    var y = function (v) { return H - P - ((v - min) / span) * (H - 2 * P); };
    var step = (W - 2 * P) / n;
    var body = "";
    if (c.kind === "bar") {
      var bw = Math.max(2, step / (c.series.length + 1));
      c.series.forEach(function (s, si) {
        s.data.forEach(function (v, i) {
          var x = P + i * step + si * bw + bw / 2, top = y(Math.max(v, 0)), base = y(Math.min(v, 0));
          body += '<rect x="' + x.toFixed(1) + '" y="' + top.toFixed(1) + '" width="' + bw.toFixed(1) + '" height="'
            + Math.max(1, base - top).toFixed(1) + '" fill="' + COLORS[si] + '"><title>' + esc(s.name + " " + c.labels[i] + ": " + v)
            + "</title></rect>";
        });
      });
    } else {
      c.series.forEach(function (s, si) {
        var pts = s.data.map(function (v, i) { return (P + i * step + step / 2).toFixed(1) + "," + y(v).toFixed(1); }).join(" ");
        if (c.kind === "area" && pts) {
          const baseline = y(0).toFixed(1);
          body += '<polygon points="' + (P + step / 2) + ',' + baseline + ' ' + pts + ' ' +
            (P + (s.data.length - 0.5) * step) + ',' + baseline + '" fill="' + COLORS[si] + '" opacity="0.18"/>';
        }
        body += '<polyline fill="none" stroke="' + COLORS[si] + '" stroke-width="2" points="' + pts + '"/>';
      });
    }
    var axis = '<line x1="' + P + '" y1="' + y(0).toFixed(1) + '" x2="' + (W - P) + '" y2="' + y(0).toFixed(1)
      + '" stroke="var(--hairline, #ccc)"/>';
    var every = Math.ceil(n / 6);
    var lbl = c.labels.map(function (l, i) {
      return i % every ? "" : '<text x="' + (P + i * step + step / 2).toFixed(1) + '" y="' + (H - 6) + '" font-size="10" text-anchor="middle" fill="currentColor">' + esc(l) + "</text>";
    }).join("");
    return '<svg viewBox="0 0 ' + W + " " + H + '" role="img" aria-label="' + esc(c.title || "chart") + '" style="width:100%;max-width:520px;height:auto">'
      + axis + body + lbl + "</svg>";
  }

  function html(card, ctx) {
    if (!card) return "";
    var head = card.title ? '<div class="jv-card-title" style="font-weight:600;margin-bottom:6px">' + esc(card.title) + "</div>" : "";
    var inner = "";
    if (card.type === "chart") {
      var legend = card.series.length > 1 ? '<div style="display:flex;gap:10px;flex-wrap:wrap">' + card.series.map(function (s, i) {
        return '<span><span style="display:inline-block;width:10px;height:10px;background:' + COLORS[i] + ';margin-right:4px"></span>' + esc(s.name) + "</span>";
      }).join("") + "</div>" : "";
      inner = ["horizontal","pie"].includes(card.kind) ? chartRows(card) : chartSvg(card) + legend;
    } else if (card.type === "stats") {
      inner = '<div class="vc-stats">' + card.items.map(function (i) {
        return '<div><span>' + icon(i.icon) + esc(i.label) + '</span><strong>' + esc(i.value) + '</strong>' +
          (i.delta ? '<span class="' + (/^-/.test(i.delta) ? 'vc-negative' : 'vc-positive') + '">' + esc(i.delta) + '</span>' : '') +
          '</div>';
      }).join("") + "</div>";
    } else if (card.type === "buttons") {
      inner = '<div style="display:flex;gap:8px;flex-wrap:wrap">' + card.buttons.map(function (b) {
        return '<button type="button" class="s-btn-ghost jv-card-btn" data-reply="' + esc(b.reply) + '">' + esc(b.label) + "</button>";
      }).join("") + "</div>";
    } else {
      inner = visualHtml(card, ctx);
    }
    const brain = card.type === "checklist" && ctx ? ' data-vc-brain="' + esc(ctx.brain) + '"' : "";
    return '<div class="jv-card vc-' + card.type + '"' + brain + '>' + head + inner + '</div>';
  }

  /* Replaces every JAVIS_CARD block in `raw` with put(html) (chat-render.js placeholder), keeping the rest. */
  function replaceIn(raw, put, ctx) {
    return String(raw == null ? "" : raw).replace(RE, function (_m, json) {
      var c = parse(json);
      return c ? "\n" + put(html(c, ctx)) + "\n" : "";
    });
  }

  /* Where a button press goes. By default the main chat (window.JavisSend). A page with its own chat registers its root:
     onSend(root, fn) sends presses of buttons inside `root` to fn(text, button) instead (the Team chat answers in the
     team). A button with neither, outside an answer (.msg-javis), does nothing. Returns a function that removes the
     registration. The newest registration that contains the button wins. */
  var senders = [];
  function onSend(root, fn) {
    var reg = { root: root, fn: fn };
    senders.push(reg);
    return function () { var i = senders.indexOf(reg); if (i >= 0) senders.splice(i, 1); };
  }
  function senderFor(b) {
    for (var i = senders.length - 1; i >= 0; i--) {
      var r = senders[i].root;
      if (r && r.contains && r.contains(b)) return senders[i].fn;
    }
    return null;
  }

  if (typeof document !== "undefined") {
    document.addEventListener("click", function (e) {
      var b = e.target.closest ? e.target.closest(".jv-card-btn") : null;
      if (!b || b.disabled) return;
      e.preventDefault();
      // Outside an answer (a file open in an editor, a skill's preview, a customer's thread) the words behind the button
      // are somebody else's text, and a press would send them as the owner's own message. Same rule as chat-controls.js.
      var own = senderFor(b);
      if (!own && !b.closest(".msg-javis")) return;
      var row = b.parentNode;
      Array.prototype.forEach.call(row.querySelectorAll(".jv-card-btn"), function (x) { x.disabled = true; });
      b.classList.add("jv-ask-picked");
      if (own) { own(b.getAttribute("data-reply"), b); return; }
      if (typeof window.JavisSend === "function") window.JavisSend(b.getAttribute("data-reply"));
    });
  }

  var API = { compute: compute, format: format, tw: tw, parse: parse, html: html, replaceIn: replaceIn, onSend: onSend, senderFor: senderFor };
  if (typeof window !== "undefined") window.JavisCard = API;
  if (typeof module !== "undefined" && module.exports) module.exports = API;
})();
