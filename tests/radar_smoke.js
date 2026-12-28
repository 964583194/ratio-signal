const fs=require('fs'), assert=require('assert'),path=require('path');
const data=process.argv[2]||'data', nodes={};
function node(){return {dataset:{},children:[],append(...x){this.children.push(...x)},replaceChildren(){this.children=[]},querySelector(){return {}},querySelectorAll(){return []},addEventListener(){}}}
global.window=global;global.document={getElementById:k=>nodes[k]??=node(),createElement:node};
require('../flow-radar.js');
const read=k=>JSON.parse(fs.readFileSync(path.join(data,k),'utf8'));
(async()=>{
 await loadFlowRadar(read);
 assert(nodes.rrMain && !nodes.rrMain.hidden);
 assert(nodes.rrStats.innerHTML.includes('60日'));
 nodes.rrList.children.at(-1).onclick();
 const q=read('flow_radar.json');
 assert.equal(nodes.rrList.children.length,1+Object.keys(q.groups).length+Object.keys(q.themes||{}).length);
 console.log(nodes.rrStatus.textContent,nodes.rrCount.textContent);
})().catch(e=>{console.error(e);process.exitCode=1});
