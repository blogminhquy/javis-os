const assert = require("node:assert/strict");
const { mdToHtml } = require("../../dashboard/chat-render.js");
for (const ext of ["xlsx", "xls", "xlsm", "CSV"]) {
  const name = "exports/Báo cáo." + ext;
  const link = mdToHtml("[Bảng](" + name + ")");
  assert.match(link, /class="jv-floc"/);
  assert.match(link, /class="jv-fdownload"/);
  assert(link.includes("path=" + encodeURIComponent(name) + "&amp;dl=1"));
  assert.equal((link.match(/<a /g) || []).length, 2);
  assert.equal((mdToHtml("[Bảng](" + name + ")",null,{trinhSua:true}).match(/<a /g) || []).length, 1);
}
assert(!mdToHtml("[Bảng](https://example.org/test.xlsx)").includes("jv-floc"));
console.log("ok spreadsheet links");

const source = require("fs").readFileSync(require.resolve("../../dashboard/app.js"), "utf8");
const start = source.indexOf("function attachHtml(");
const attach = new Function("ic", "t", "escapeHtml",
  source.slice(start, source.indexOf("\n}\n", start) + 2) + ";return attachHtml;")(
    () => "", k => k, s => String(s).replace(/"/g, "&quot;"));
const staged = attach([{kind:"file", name:"A 1.XLSX", url:"/upload/raw?name=A%201.XLSX"}]);
assert(staged.includes("data-sheet-upload") && staged.includes("dl=1") && staged.includes("download"));
assert(!attach([{kind:"file",name:"x.xls",url:"https://example.org/data.xls"}]).includes("data-sheet-upload"));
