const fs=require('fs'), assert=require('assert'),path=require('path');
const data=process.argv[2]||'data', nodes={};
function node(){
 const childrenBySelector={};
 return {dataset:{},style:{},children:[],options:[],value:'',
  append(...x){this.children.push(...x)},replaceChildren(){this.children=[]},
  querySelector(s){return s==='#rrSector'?null:childrenBySelector[s]??=node()},
  querySelectorAll(){return []},addEventListener(){},before(el){this.picker=el},
  add(o){this.options.push(o)},focus(){}};
}
global.Option=class{constructor(text,value){this.text=text;this.value=value}};
global.window=global;global.document={getElementById:k=>nodes[k]??=node(),createElement:node};
require('../flow-radar.js');
const read=k=>JSON.parse(fs.readFileSync(path.join(data,k),'utf8'));
(async()=>{
 await loadFlowRadar(read);
 assert(nodes.rrMain && !nodes.rrMain.hidden);
 assert(nodes.rrStats.innerHTML.includes('60日'));
 const q=read('flow_radar.json');
 const picker=nodes.rrTabs.picker, select=picker.querySelector('select');
 const names=select.children.flatMap(g=>g.children.map(o=>o.value));
 for(const key of [...Object.keys(q.groups),...Object.keys(q.themes||{})])assert(names.includes(key));
 select.value=Object.keys(q.themes||{})[0]||Object.keys(q.groups)[0];
 select.onchange();
 assert.equal(nodes.rrList.children.length,1);
 assert(nodes.rrList.children[0].open && nodes.rrList.children[0].innerHTML.includes(select.value));
 picker.querySelector('button').onclick();
 assert.equal(select.value,'');
 nodes.rrList.children.at(-1).onclick();
 assert.equal(nodes.rrList.children.length,1+Object.keys(q.groups).length+Object.keys(q.themes||{}).length);
 console.log(nodes.rrStatus.textContent,nodes.rrCount.textContent);
})().catch(e=>{console.error(e);process.exitCode=1});
