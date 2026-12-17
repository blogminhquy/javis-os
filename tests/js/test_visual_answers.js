// Exercise the public render path, including two cards between paragraphs.
const assert = require("node:assert/strict");
const cards = require("../../dashboard/chat-card.js");
const draw = data => cards.html(cards.parse(JSON.stringify(data)));
const item = {label:"Trail", detail:"<script>", icon:"flag", src:"attachments/hill.png", value:50};
for (const type of ["timeline","list","checklist","gallery","progress","details","choice","flow"]) {
  const output = draw({type, items:[item]});
  assert(output.includes("Trail"), type);
  assert(!output.includes("<script>"));
}
assert(!draw({type:"gallery",items:[{...item,src:"javascript:alert(1)"}]}).includes("javascript:"));
assert(!draw({type:"sources",items:[{...item,url:"javascript:alert(1)"}]}).includes("javascript:"));
assert(draw({type:"sources",items:[{...item,url:"https://example.org"}]}).includes("example.org"));
assert(!draw({type:"checklist",items:[{...item,id:"m_privileged",brain:"secret-brain"}]}).includes("m_privileged"));
for (const kind of ["horizontal","area","pie"]) {
  const c = cards.parse(JSON.stringify({type:"chart",kind,labels:["A","B"],series:[{data:[0,6]}]}));
  assert.equal(c.kind,kind);
  assert(!/NaN|Infinity/.test(cards.html(c)));
}
assert(draw({type:"table",columns:["Product","Price"],rows:[["A",3]]}).includes("<th"));
assert(draw({type:"calculator",fields:[{label:"Hours",value:5,min:1,max:10}],results:[{label:"Total",formula:"a*10"}]}).includes('type="range"'));
assert(draw({type:"form",fields:[{label:"Name"}]}).includes("Name"));
global.window={JavisCard:cards};
const render = require("../../dashboard/chat-render.js").mdToHtml;
const block = '<!-- JAVIS_CARD: '+JSON.stringify({type:"gallery",items:[item]})+' -->';
const html = render('First\n'+block+'\nMiddle\n'+block+'\nLast','Other');
assert.equal((html.match(/brain=Other/g)||[]).length >= 2,true);
assert(html.indexOf("First") < html.indexOf("Trail") && html.lastIndexOf("Trail") < html.indexOf("Last"));
const svg = render('```svg-inline\n<svg xmlns="http://www.w3.org/2000/svg"><script>bad()</script></svg>\n```');
assert(svg.includes("<img") && !svg.includes("<script>"));
assert.equal(cards.compute("a*(b-2)/c",[3,10,2]),12);
assert.equal(cards.compute("a + -b*2",[1,3]),-5);
for (const expr of ["0/0","1/0","alert(1)","a.b","(","a++1","a b","d","constructor()"]) {
  assert.equal(cards.compute(expr,[1]),null,expr);
}
assert(!draw({type:"sources",items:[{...item,url:"https://example.org/sk-abcdefghijk"}]}).includes("sk-"));
assert(!draw({type:"gallery",items:[{...item,src:"../outside.png"}]}).includes("outside.png"));
assert(!draw({type:"calculator",fields:[item],results:[{label:"X",formula:'alert(1)'}]}));
assert(!draw({type:"form",fields:[{label:'"><img src=x>'}]}).includes("<img"));
assert(!render("x\n<!-- JAVIS_CARD: {").includes("JAVIS_CARD"));
const files = require("fs"), path = require("path");
const source = name=> files.readFileSync(path.join(__dirname,"../../dashboard",name),"utf8");
assert(source("app.js").includes("m.visual_content || m.content"));
assert(source("teams.js").includes("JC.onSend(el"));
assert(source("conversations.js").includes('t.sender_type === "ai" && window.mdToHtml'));
assert(source("tasks.js").includes("JavisChecklist.sync"));
assert(source("index.html").includes("/static/chat-controls.js"));
console.log("OK visual answers");
