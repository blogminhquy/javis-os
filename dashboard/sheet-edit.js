/* Loaded only when the document viewer opens a spreadsheet. A save always targets the full
   source, never the rows currently loaded or the rounded value shown in the grid. */
(function () {
  "use strict";
  const t = (key) => window.t(key);
  const errors = { changed: "dv.changed", locked: "dv.protected", too_big: "dv.err_too_big",
    complex: "dv.complex", missing: "cs.ne_notfound", network: "dv.err_network" };
  function button(label, action) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "dv-more";
    b.textContent = t(label);
    b.onclick = action;
    return b;
  }

  function attach(host, o, d, reload) {
    const state = host._dvState;
    const live = () => host.isConnected && host._dvState === state;
    const status = host.querySelector(".dv-status");
    const bar = host.querySelector(".dv-cellbar");
    const tools = host.querySelector(".dv-tools");
    const previous = bar.querySelector("button");
    if (previous) previous.remove();
    const call = async (args) => {
      const body = new FormData();
      const params = { brain: o.brain, path: d.path || o.rel, staged: !!o.staged, sheet: d.sheet, version: d.version, ...args };
      for (const [k, v] of Object.entries(params)) body.append(k, v);
      try {
        const resp = await fetch("/files/sheet", { method: "POST", body });
        const result = await resp.json();
        if (resp.ok && (result.ok || result.path)) return result;
        throw new Error(t(errors[result.error] || "dv.write_failed"));
      } catch (e) {
        if (e instanceof TypeError || e instanceof SyntaxError) throw new Error(t("dv.err_network"));
        throw e;
      }
    };
    if (o.ext === ".xls") {
      status.textContent = t("dv.values_only");
      const convert = button("dv.convert", async () => {
        convert.disabled = true;
        try {
          const copy = await call({ convert: 1 });
          if (live()) o.openCopy(copy);
        } catch (e) {
          if (live()) status.textContent = e.message;
        } finally { convert.disabled = false; }
      });
      tools.querySelector("button")?.remove();
      tools.insertBefore(convert, tools.lastChild);
      return;
    }
    status.textContent = t(o.staged ? "dv.temporary" : "dv.pick");
    const edit = button("common.edit", async () => {
      const cell = bar.querySelector(".dv-ref").textContent;
      edit.disabled = true;
      let original;
      try { original = (await call({ cell })).value; }
      catch (e) { if (live()) status.textContent = e.message; return; }
      finally { edit.disabled = false; }
      if (!live() || bar.hidden || cell !== bar.querySelector(".dv-ref").textContent) return;
      const dialog = document.createElement("dialog");
      dialog.className = "dv-edit";
      const label = document.createElement("label");
      label.textContent = cell;
      const field = document.createElement("textarea");
      field.rows = 3;
      field.maxLength = 32767;
      field.value = original;
      label.append(field);
      const note = document.createElement("div");
      note.setAttribute("role", "alert");
      const cancel = button("common.cancel", () => dialog.close());
      const save = button("common.save", async () => {
        if (!live() || field.value === original) { dialog.close(); return; }
        save.disabled = cancel.disabled = field.disabled = true;
        try {
          await call({ cell, value: field.value, save: 1 });
          dialog.close();
          if (live()) await reload();
        } catch (e) {
          note.textContent = e.message;
          save.disabled = cancel.disabled = field.disabled = false;
        }
      });
      dialog.append(label, note, cancel, save);
      dialog.onclose = () => dialog.remove();
      dialog.oncancel = (e) => { if (save.disabled) e.preventDefault(); };
      dialog.onkeydown = (e) => {
        if (["Enter", "s", "S"].includes(e.key) && (e.ctrlKey || e.metaKey)) { e.preventDefault(); save.click(); }
      };
      host.append(dialog);
      dialog.showModal();
      field.focus();
      field.select();
    });
    bar.append(edit);

    const grid = host.querySelector(".dv-scroll");
    grid.ondblclick = (e) => { if (live() && e.target.closest("td")) edit.click(); };
  }

  window.JavisSheetEdit = { attach };
})();
