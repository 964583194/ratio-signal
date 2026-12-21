// Loaded only on the funds tab. No order, reminder or strategy side effects.
window.loadFlowRadar = async function(getJ) {
 const root=document.getElementById('rr');
 if (!root || root.dataset.ready) return;
 root.dataset.ready='1';
 const el=id=>document.getElementById('rr'+id);
 try {
 const [q,data]=await Promise.all([getJ('flow_radar.json'),getJ('secflow.json')]);
 if(!q?.dates?.length || !data || q.dates.at(-1)!==data.date) throw Error('等待 ETF 与指数日期对齐');
 const {dates,bench,groups}=q, end=dates.length-1;
 const sum=a=>a.reduce((x,y)=>x+y,0), change=(p,t)=>100*(p[end]/p[t]-1);
 const fmt=(x,u='%')=>'<span class="'+(x>0?'red':x<0?'green':'')+'">'+(x>0?'+':'')+x.toFixed(2)+u+'</span>';
 const safe=s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
 const rows=[], items=[];
 const labels=['潜伏','启动','跟踪','预警'];
 for (const [name,g] of Object.entries(groups)){
   const {p,f,events}=g;
   for(const [i,j,r] of events) if(j!=null && j<end) rows.push([safe(name),i,j,p,f,r]);
   const active=events.filter(([i,j])=>j!==null && end-j<=41).at(-1);
   const wait=events.findLast(a=>a[1]===null);
   const [i,j]=active||wait||[null,null],t=j===null?null:j+1;
   const weak=p[end]<sum(p.slice(-5))/5;
   const why=[weak?'低于5日线':'',g.out?'持续大额流出':f.slice(-3).every(x=>x<0)?'连续3天流出':''].filter(Boolean);
   const kind=active?(why.length?3:end<=t?1:2):wait?0:4;
   items.push({name:safe(name),g,i,j,t,kind,why,wait});
 }
 items.sort((a,b)=>a.kind-b.kind||b.g.rank-a.g.rank);
 rows.sort((a,b)=>b[2]-a[2]);
 const age=(Date.now()-Date.parse(data.date+'T15:00:00+08:00'))/86400000;
 el('Date').textContent=data.date+' 收盘';
 el('Status').textContent='已扫描 '+items.length+' / '+q.total+' 个行业 · '+(q.total-items.length)+' 个历史不足'+(age>4?' · 数据可能滞后':'');
 const show=(o)=>{
   const {name,g,i,j,t,kind,why}=o,{p,f}=g;
   const r=change(p,end-5),net=sum(f.slice(-5)), tracking=t!=null&&t<=end;
   const peak=tracking?Math.max(...p.slice(t)):0;
   const position=p.length>=250? (p.slice(-250).filter(x=>x<=p[end]).length*.4).toFixed(1)+'%':'不足250天';
   const desc=kind===0?'等待突破 · 剩 '+(5-end+i)+' 天':kind===4?'未触发':dates[j].slice(5)+' 突破 · '+(tracking?'跟踪 '+(end-t)+' 天':'待次日收盘');
   const metric=(title,value)=>'<div><small>'+title+'</small><b>'+value+'</b></div>';
   const chart=(days)=>{
     const a=p.slice(-days),v=f.slice(-days),start=p.length-a.length;
     const ma=w=>a.map((_,h)=>sum(p.slice(start+h-w+1,start+h+1))/w);
     const paths=[a,ma(5),ma(10),ma(20)],low=Math.min(...paths.flat()),high=Math.max(...paths.flat());
     const x=h=>6+292*h/(a.length-1),mx=Math.max(.01,...v.map(Math.abs));
     const color=['var(--blue)','var(--div)','var(--grow)','var(--muted)'];
     let svg='<svg viewBox="0 0 304 168" aria-label="板块及均线，下方为净申购"><path d="M3 12H301M3 54H301M3 96H301M3 132H301" stroke="var(--line)"/>';
     paths.forEach((z,b)=>svg+='<polyline points="'+z.map((u,h)=>x(h)+','+(94-78*(u-low)/(high-low||1))).join(' ')+'" fill="none" stroke="'+color[b]+'" stroke-width="'+(b?1.2:2.3)+'"/>');
     for(const [idx,label] of [[i,'潜'],[j,'破'],[kind===3?end:null,'警']])if(idx!==null && idx>=start)svg+='<path d="M'+x(idx-start)+' 14V99" stroke="var(--muted)" stroke-dasharray="3 3"/><text y="10" x="'+x(idx-start)+'" text-anchor="middle" font-size="10" fill="var(--ink)">'+label+'</text>';
     v.forEach((n,h)=>{const w=195/a.length,z=24*Math.abs(n)/mx;svg+='<rect x="'+(x(h)-w/2)+'" width="'+w+'" y="'+(132-(n>0?z:0))+'" height="'+z+'" fill="var(--'+(n>0?'mark':'grow')+')"/>'});
     return svg+'<g font-size="10" fill="var(--muted)"><text y="166" x="2">'+dates[start]+'</text><text y="166" x="302" text-anchor="end">'+dates[end]+'</text></g></svg>';
   };
   const entry=document.createElement('details');
   entry.className='rrEntry';
   entry.innerHTML='<summary><div class="flex"><strong>'+name+'</strong><span class="rrBadge">'+(labels[kind]||'观察')+'</span></div><small>'+desc+'</small>'+
    '<div class="grid">'+metric('5日净申购',fmt(net,'亿'))+metric(tracking?'跟踪涨跌':'5日涨跌',fmt(tracking?change(p,t):r))+metric(tracking?'高点回撤':'资金分位',tracking?fmt(100*(p[end]/peak-1)):g.rank+'%')+'</div>'+
    (kind===3?'<div class="flag">'+why.join(' · ')+'</div>':'')+'<div class="flex"><small>5日超额 '+fmt(r-change(bench,end-5),' 个百分点')+'</small><small class="rrExpand"></small></div></summary>'+
    '<div class="grid">'+metric('5日涨跌',fmt(r))+metric('5日沪深300',fmt(change(bench,end-5)))+metric('250日位置',position)+metric('流入占规模',fmt(g.ratio))+metric('资金分位',g.rank+'%')+metric('异常分位',g.abnormal==null?'—':g.abnormal+'%')+
    metric('今日净申购',fmt(f[end],'亿'))+metric('日均增量',fmt((sum(f.slice(-3))-sum(f.slice(-6,-3)))/3,'亿'))+metric('量能倍数',g.volume!=null?g.volume+'倍':(g.volumeDays||0)+'/25天')+
    (tracking?metric('跟踪最高',fmt(100*(peak/p[t]-1)))+metric('资金回吐',Math.max(0,-sum(f.slice(t+1))/sum(f.slice(i-4,i+1))*100).toFixed(1)+'%')+metric('跟踪超额',fmt(change(p,t)-change(bench,t),'百分点')):'')+'</div>'+
    '<div class="flex"><small>净申购　<span class="red">▮ 入</span>　<span class="green">▮ 出</span></small><span>'+[20,60,120].map(w=>'<button data-w="'+w+'">'+w+'日</button>').join('')+'</span></div><div class="rrChart"></div><small style="color:var(--blue)">━ 板块</small>　<small style="color:var(--div)">━ 5日</small>　<small style="color:var(--grow)">━ 10日</small>　<small>━ 20日</small>';
   const draw=w=>{entry.querySelector('.rrChart').innerHTML=chart(w);entry.querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',+b.dataset.w===w))};
   entry.ontoggle=()=>{if(entry.open&&!entry.querySelector('svg'))draw(20)};
   entry.querySelectorAll('button').forEach(b=>b.onclick=()=>draw(+b.dataset.w));
   return entry;
 };
 let chosen=-1,expanded=false;
 function paint(){
   const tabs=el('Tabs'),list=el('List');
   tabs.innerHTML=labels.map((l,i)=>'<button aria-pressed="'+(chosen===i)+'">'+l+'<b>'+items.filter(o=>o.kind===i).length+'</b></button>').join('');
   tabs.querySelectorAll('button').forEach((b,i)=>b.onclick=()=>{chosen=chosen===i?-1:i;expanded=false;paint()});
   list.replaceChildren();
   const current=items.filter(o=>chosen<0?o.kind<4:o.kind===chosen);
   if(!current.length)list.textContent=chosen<0?'本期没有触发信号。':'本期没有'+labels[chosen]+'信号。';
   for(const item of current)list.append(show(item));
   const more=document.createElement('button');
   more.className='rrMore';more.textContent=chosen>=0?'返回全部信号':expanded?'收起其他行业':'查看其他行业 · 按资金分位排序';
   more.onclick=()=>{if(chosen>=0)chosen=-1;else expanded=!expanded;paint()};
   list.append(more);
   if(expanded)for(const item of items.filter(o=>o.kind===4))list.append(show(item));
 }
 paint();el('Main').hidden=false;
 el('Count').textContent=rows.length+' 次突破';
 if(!rows.length){el('History').hidden=true;return}
 el('Stats').innerHTML='<div class="grid">'+[5,10,20].map(h=>{
 const a=rows.filter(z=>z[2]+1+h<=end).map(z=>100*(z[3][z[2]+1+h]/z[3][z[2]+1]-1));
 return '<div><small>'+h+'日 · '+a.length+' 次</small><b>'+(a.length?fmt(sum(a)/a.length):'—')+'</b><small>'+(a.length?'上涨 '+(100*a.filter(x=>x>0).length/a.length).toFixed(0)+'%':'待观察')+'</small></div>';
 }).join('')+'</div><p>按突破次日收盘起算的平均涨跌，不含交易费用。按现有 ETF 分组回算，历史可能随样本更新。</p>';
 const s=el('Sel'),d=el('Day'),play=el('Play');
s.innerHTML=rows.map(([k,i,j],a)=>'<option value="'+a+'">'+k+' · '+dates[j]+' 突破 ▾</option>').join('')
s.value=0
let timer
function stop(){clearInterval(timer);play.textContent='播放'}
function init(){stop();d.min=0;d.max=Math.min(40,dates.length-rows[s.value][2]-2);d.value=Math.min(10,+d.max);render()}
function render(){
const [k,i,j,p,f,ratio]=rows[s.value],t=j+1,e=t+Number(d.value),start=i-5,sum=a=>a.reduce((a,b)=>a+b,0),net=sum(f.slice(e-4,e+1)),base=sum(f.slice(i-4,i+1)),peak=Math.max(...p.slice(t,e+1)),ma=a=>sum(p.slice(a-4,a+1))/5,weak=p[e]<ma(e),n=f.slice(e-4,e+1).filter(x=>x<0).length
const fmt=(x,u='%')=>'<b class="'+(x>0?'red':x<0?'green':'')+'">'+(x>0?'+':'')+x.toFixed(2)+u+'</b>',cell=(l,v)=>'<div><small>'+l+'</small>'+v+'</div>'
let a=p.slice(start,e+1),lo=Math.min(...a,...a.map((_,h)=>ma(start+h))),hi=Math.max(...a,...a.map((_,h)=>ma(start+h))),x=h=>12+280*h/(a.length-1),y=q=>20+76*(hi-q)/(hi-lo||1),mx=Math.max(...f.slice(start,e+1).map(Math.abs),.01)
const line=(fn,col)=>'<polyline points="'+a.map((v,h)=>x(h)+','+y(fn(v,h))).join(' ')+'" stroke="'+col+'" fill="none" stroke-width="2" stroke-linejoin="round"/>'
let svg='<svg viewBox="0 0 308 188" role="img" aria-label="板块走势、五日均线与每日ETF净申购">'+[20,58,96,145].map(h=>'<path d="M4 '+h+'H304" stroke="var(--line)"/>').join('')+
'<path d="M'+x(j-start)+' 14V174" stroke="var(--muted)" stroke-dasharray="3 3"/><text x="'+Math.min(x(j-start),274)+'" y="11" font-size="10" text-anchor="middle" fill="var(--muted)">突破</text>'+line((v,h)=>ma(start+h),'var(--div)')+line(v=>v,'var(--blue)')+
'<circle cx="292" cy="'+y(p[e])+'" r="3.4" fill="var(--blue)"/>'+
a.map((v,h)=>{let b=f[start+h],z=28*Math.abs(b)/mx,w=Math.min(12,190/a.length);return '<rect x="'+(x(h)-w/2)+'" y="'+(145-(b>0?z:0))+'" width="'+w+'" height="'+z+'" rx="1" fill="var(--'+(b>0?'mark':'grow')+')"/>'}).join('')+
'<g font-size="10" fill="var(--muted)"><text x="3" y="186">'+dates[start].slice(5)+'</text><text x="304" y="186" text-anchor="end">'+dates[e].slice(5)+'</text></g></svg>'
el('Body').innerHTML='<small>筛选期净流入 '+base.toFixed(2)+' 亿 · 占规模 '+ratio+'%</small><div class="grid">'+cell('跟踪涨跌',fmt(100*(p[e]/p[t]-1)))+cell('最高涨幅',fmt(100*(peak/p[t]-1)))+cell('高点回撤',fmt(100*(p[e]/peak-1)))+cell('5日净流入',fmt(net,'亿'))+cell('资金回吐','<b>'+Math.max(0,-sum(f.slice(t+1,e+1))/base*100).toFixed(1)+'%</b>')+cell('成交量能','<b style="font-size:13px;line-height:19px;color:var(--muted)">—</b>')+'</div><div class="flag"><strong>'+(weak?'低于 5 日线':'站在 5 日线上方')+'</strong> · 近 5 天有 '+n+' 天净流出<br>今日净'+(f[e]>=0?'流入':'流出')+' '+Math.abs(f[e]).toFixed(2)+' 亿，5 日合计净'+(net>=0?'流入':'流出')+'。</div><div class="flex"><small><span style="color:var(--blue)">━ 板块</span>　<span style="color:var(--div)">━ 5 日线</span></small><small>ETF　<span class="red">▮ 流入</span>　<span class="green">▮ 流出</span></small></div>'+svg+'<div class="flex" style="margin-top:8px"><strong>'+dates[e]+'</strong><small>'+ (+d.value?'跟踪第 '+d.value+' 天':'跟踪起点')+' / '+d.max+' 天</small></div>'
el('Prev').disabled=+d.value===0;el('Next').disabled=d.value===d.max
}
s.onchange=init;d.oninput=()=>{stop();render()}
for(let [id,v] of [['Prev',-1],['Next',1]])el(id).onclick=()=>{stop();d.value=+d.value+v;render()}
play.onclick=()=>{if(play.textContent==='暂停')return stop();if(d.value===d.max)d.value=0;render();play.textContent='暂停';timer=setInterval(()=>{d.value=+d.value+1;render();if(d.value===d.max)stop()},850)}
init()

 el('History').addEventListener('toggle',()=>{if(!el('History').open)stop()});
 root.addEventListener('toggle',()=>{if(!root.open)stop()});
 }catch(err){
  el('Status').textContent='雷达数据暂不可用，等待下一次同步。原资金模块仍可使用。';
  root.dataset.ready='';
  console.warn('flow radar',err);
 }
};
