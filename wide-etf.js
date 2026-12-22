/* Display only: ETF active trading is not ETF creation/redemption or investor identity. */
window.WideETF=(()=>{
 const groups=[['沪深300',['510300','510310','510330','159919']],['科创50',['588000','588080','588050']],['上证50',['510050','530000','510100']],['中证500',['510500','159922','512500']],['中证1000',['512100','159845','159633']],['A500',['563360','159352','159338']],['创业板',['159915','159949','159952']]];
 const codes=groups.flatMap(x=>x[1]), sym=c=>(c[0]==='1'?'sz':'sh')+c, sid=c=>(c[0]==='1'?'0.':'1.')+c;
 const num=x=>x!==null&&x!==undefined&&String(x).trim()!==''&&Number.isFinite(Number(x))?Number(x):null;
 const bjParts=t=>{const d=new Date(t+8*3600000);return Number.isFinite(d.getTime())?d.toISOString().slice(0,16).replace('T',' '):''};
 function valid(code,amount,volume,buy,sell,ratio,time){
  amount=num(amount);volume=num(volume);buy=num(buy);sell=num(sell);ratio=num(ratio);
  if(!codes.includes(code)||!/^\d{4}-\d\d-\d\d \d\d:\d\d$/.test(time)||amount===null||amount<0||volume===null||volume<0)return null;
  const sum=buy!==null&&sell!==null?buy+sell:0;
  const consistent=buy!==null&&sell!==null&&buy>=0&&sell>=0&&sum>0&&volume>0&&Math.abs(sum-volume)/volume<=.10;
  return {code,amount,ratio:ratio!==null&&ratio>0?ratio:null,buy:consistent?buy/sum:null,time};
 }
 function em(by){return codes.map(c=>{const r=by[c]||{};const q=valid(c,r.f6,r.f5,r.f34,r.f35,r.f10, num(r.f124)>0?bjParts(Number(r.f124)*1000):'');if(q)q.source='东方财富';return q}).filter(Boolean)}
 function tq(f){if(f.length<50||!/^\d{14}$/.test(f[30]))return null;const t=f[30];const q=valid(f[2],num(f[37])===null?null:Number(f[37])*1e4,f[6],f[7],f[8],f[49],t.slice(0,4)+'-'+t.slice(4,6)+'-'+t.slice(6,8)+' '+t.slice(8,10)+':'+t.slice(10,12));if(q)q.source='腾讯';return q}
 function merge(...lists){const by=new Map();for(const rows of lists)for(const r of rows){if(!r||!codes.includes(r.code)||typeof r.time!=="string")continue;const old=by.get(r.code);if(!old||r.time>old.time||(r.time===old.time&&old.buy==null&&r.buy!=null))by.set(r.code,r)}return [...by.values()]}
 function groupsFor(rows,now){
  const by=new Map((rows||[]).filter(r=>r&&codes.includes(r.code)&&typeof r.time==='string'&&r.time<=now).map(r=>[r.code,r]));
  return groups.map(([name,cs])=>{
   const latest=cs.map(c=>by.get(c)?.time.slice(0,10)||'').sort().at(-1), r=cs.map(c=>by.get(c)).filter(x=>x&&x.time.slice(0,10)===latest);
   const times=r.map(x=>x.time).sort(),final=r.length===cs.length&&r.every(x=>x.time.slice(11)>='15:00')&&latest<=now.slice(0,10)&&now.slice(11)>='15:00';const coherent=times.length&&((Date.parse(times.at(-1).replace(' ','T')+':00+08:00')-Date.parse(times[0].replace(' ','T')+':00+08:00'))<=5*60000||final);const total=r.reduce((s,x)=>s+x.amount,0), direction=r.filter(x=>x.buy!==null&&x.buy>=0&&x.buy<=1&&x.amount>0), dAmount=direction.reduce((s,x)=>s+x.amount,0);
   const ratioRows=r.filter(x=>x.ratio!==null&&x.ratio>0),rAmount=ratioRows.reduce((s,x)=>s+x.amount,0);
   return {name,n:cs.length,covered:r.length,at:times[0]||'',latestAt:times.at(-1)||'',sources:[...new Set(r.map(x=>x.source).filter(Boolean))].join('、'),final,amount:r.length?total:null,ratio:coherent&&rAmount>0&&ratioRows.length===cs.length?ratioRows.reduce((s,x)=>s+x.ratio*x.amount,0)/rAmount:null,buy:coherent&&dAmount>0&&direction.length===cs.length?direction.reduce((s,x)=>s+x.buy*x.amount,0)/dAmount:null,dCovered:direction.length,codes:cs};
  });
 }
 function settlement(q,name){const s=q?.series,g=s?.g?.[name];if(!g)return null;for(let i=s.dates.length-1;i>=0;i--)if(g.complete?.[i]===true&&typeof g.f[i]==='number')return {d:s.dates[i],value:g.f[i]};return null}
 function render(el,rows,now,from,q){
  const today=now.slice(0,10), cards=groupsFor(rows,now),fmt=n=>n==null?'—':(n/1e8).toFixed(1)+'亿';
  const status=c=>!c.at?'未取得行情':c.at.slice(0,10)!==today?c.at+' 历史快照':c.final?'收盘行情 '+c.at.slice(11):'盘中快照 '+c.at.slice(11);
  el.innerHTML='<p class="note">成交额及主动成交方向（外盘/内盘，按样本成交额加权）；量比为行情接口提供的量比、按成交额加权。<br>ETF净申购另按交易所份额及净值计算，非机构身份判断。</p>'+cards.map(c=>{
   let direction=c.buy==null?'<b style="color:var(--muted)">未取得完整主动买卖数据 '+c.dCovered+'/'+c.n+'</b>':(()=>{const p=Math.round(100*c.buy),lab=p>=55?'主动买盘占优':p<=45?'主动卖盘占优':'买卖相近',color=p>=55?'var(--mark)':p<=45?'var(--grow)':'var(--muted)';return '<b style="color:'+color+'">'+lab+'</b><div style="display:flex;height:7px;border-radius:4px;overflow:hidden;margin:4px 0"><i style="width:'+p+'%;background:var(--mark)"></i><i style="width:'+(100-p)+'%;background:var(--grow)"></i></div><div style="display:flex;justify-content:space-between;font-size:12px"><b style="color:var(--mark)">买 '+p+'%</b><b style="color:var(--grow)">卖 '+(100-p)+'%</b></div>'})();
   const f=settlement(q,c.name), ft=f?f.d+' '+(f.value>=0?'+':'')+f.value.toFixed(1)+'亿':'未取得完整净申购', old=f&&f.d<today?' · '+today+'待更新':'';
   return '<div style="border-top:1px solid var(--line);padding:9px 0"><div style="display:flex;justify-content:space-between;gap:5px"><b>'+c.name+' <small style="color:var(--muted)">'+c.covered+'/'+c.n+'只</small></b><b>'+fmt(c.amount)+(c.covered!==c.n?'（部分）':'')+' '+(c.ratio===null?'':c.ratio.toFixed(1)+'倍')+'</b></div><div class="note" style="font-size:12px">'+status(c)+(c.sources?' · '+c.sources:'')+(c.latestAt!==c.at?' 至 '+c.latestAt.slice(11):'')+'</div>'+direction+'<p class="note" style="margin:3px 0">全组ETF净申购 '+ft+old+'</p></div>';
  }).join('');
 }
 return {groups,codes,sym,sid,em,tq,merge,groupsFor,settlement,render};
})();
