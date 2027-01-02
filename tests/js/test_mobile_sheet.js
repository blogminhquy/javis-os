const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const src = fs.readFileSync(require.resolve("../../dashboard/chat-render.js"), "utf8");
const viewer = require("../../dashboard/doc-view.js");
const html = viewer.rowsHtml({offset:0, frozen:0, cols:1, rows:[{r:2, c:["16"], f:{"0":"=A2*B2"}}]});
assert(html.includes('data-formula="=A2*B2"') && html.includes(">16</td>"));
assert(require("../../dashboard/chat-render.js").mdToHtml("[A](a.xlxs)").includes("jv-fdownload"));

async function mobile() {
  const listeners = [], sent = [], actions = [];
  const node = tag => ({ tag, setAttribute(){}, append(...children){this.children = children;},
    showModal(){this.open=true;actions.push(this);}, close(){this.open=false;this.onclose();}, remove(){} });
  const document = {createElement:node, body:{appendChild(){}}, addEventListener:(ev,f)=>{if(ev==="click") listeners.push(f);}};
  const location = new URL("https://app.example/");
  const navigator = {userAgent:"iPhone",canShare:()=>true,share:async data=>{sent.push(data.files[0]);}};
  const window = {document,location, navigator, t:k=>k,addEventListener(){}, open(){throw Error("unexpected popup");}};
  const ctx={document, window, navigator, location, URL, HTMLDialogElement:class {}, AbortController, File:require("node:buffer").File,
    fetch:async(url,opt)=>{assert.equal(opt.cache,"no-store");return {ok:true,headers:{get:()=>""},blob:async()=>new Blob(["v"+actions.length])};}};
  window.JavisNapCham={goi:(group,fn)=>{assert.equal(group,"sheetedit");return Promise.resolve(fn());}};
  vm.runInNewContext(fs.readFileSync(require.resolve("../../dashboard/sheet-edit.js"),"utf8"),ctx);
  vm.runInNewContext(src,ctx);
  function tap(url) {
    const a = {href:new URL(url,location).href, getAttribute:k=>k==="href"?url:null,
      hasAttribute:k=>k==="download", closest:s=>s==="a[href]"?a:null};
    const e={target:a,preventDefault(){this.defaultPrevented=true;},stopImmediatePropagation(){this.stop=true;}};
    for (const listener of listeners){listener(e);if(e.stop)break;}
    return e;
  }
  const url="/files/raw?path=folder%2FB%C3%A1o.xlsx&dl=1";
  assert(tap(url).defaultPrevented);
  await new Promise(setImmediate);
  assert.equal(sent[0].name,"Báo.xlsx");
  assert.equal(await sent[0].text(),"v1");
  navigator.userActivation={isActive:false};
  tap("/upload/raw?name=A.xlxs&dl=1");
  await new Promise(setImmediate);
  assert.equal(sent.length,1);
  const button=actions.at(-1).children.find(n=>n.className==="share");
  await button.onclick();
  assert.equal(sent[1].name,"A.xlsx");
  assert.equal(await sent[1].text(),"v2");
  navigator.share=undefined;
  assert(!tap(url).defaultPrevented);
  console.log("OK iPhone file share, delayed activation, fallback and calculated cell");
}
mobile().catch(err=>{console.error(err);process.exitCode=1;});
