// Loaded only on the funds tab. No order, reminder or strategy side effects.
window.loadFlowRadar = async function(getJ) {
 const root=document.getElementById('rr');
 if (!root || root.dataset.ready) return;
 root.dataset.ready='1';
 const el=id=>document.getElementById('rr'+id);
 try {
 const [q,data]=await Promise.all([getJ('flow_radar.json'),getJ('secflow.json')]);
 if(!q?.dates?.length || !data || q.dates.at(-1)!==data.date) throw Error('等待 ETF 与指数日期对齐');
 const {dates,bench}=q, groups={...q.groups,...q.themes}, end=dates.length-1;
 if(JSON.stringify(dates)!==JSON.stringify(data.series?.dates)) throw Error('日期序列不一致');
 const sum=a=>a.reduce((x,y)=>x+y,0), change=(p,t)=>100*(p[end]/p[t]-1);
 const fmt=(x,u='%')=>'<span class="'+(x>0?'red':x<0?'green':'')+'">'+(x>0?'+':'')+x.toFixed(2)+u+'</span>';
 const safe=s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
 const rows=[], items=[];
 const labels=['潜伏','启动','跟踪','预警','资金异动','观察','价格先行','资金流入但走弱'];
 for (const [name,g] of Object.entries(groups)){
   const {p,f,events}=g;
   const mask=g.complete||data.series?.g?.[name]?.complete||[];
   // 历史回放需要资金连续可用；缺数段不以 0 项参与回吐和净流入统计。
   for(const [i,j,r] of events) if(!q.themes?.[name] && j!=null && j<end && i>=9 && mask.slice(i-9,Math.min(end,j+41)+1).length===Math.min(end,j+41)-i+10 && mask.slice(i-9,Math.min(end,j+41)+1).every(x=>x===true)) rows.push([safe(name),i,j,p,f,r,mask]);
   const active=events.filter(([i,j])=>j!==null && end-j<=41).at(-1);
   const wait=events.findLast(a=>a[1]===null);
   const [i,j]=active||wait||[null,null],t=j===null?null:j+1;
   const weak=p[end]<sum(p.slice(-5))/5;
   const why=[weak?'低于5日线':'',g.out?'持续大额流出':f.slice(-3).every(x=>x<0)?'连续3天流出':''].filter(Boolean);
   const unusual=g.rank>=90 && g.ratio>0 && f.slice(-5).filter(x=>x>0).length>=4;
   const kind=active?(why.length?3:end<=t?1:2):wait?0:unusual?4:5;
   items.push({name:safe(name),key:name,g,i,j,t,kind,why,wait,unusual});
 }
 items.sort((a,b)=>a.kind-b.kind||b.g.rank-a.g.rank);
 rows.sort((a,b)=>b[2]-a[2]);
 const age=(Date.now()-Date.parse(data.date+'T15:00:00+08:00'))/86400000;
 el('Date').textContent='资金 '+data.date;
 const market=q.marketDate;
 const lag=market>data.date?' · 指数 '+market.slice(5)+'，资金待补':'';
 const status=el('Status'), count=Object.keys(q.groups).length;
 status.textContent='行业 '+count+'/'+q.total+' · 独立细分 '+Object.keys(q.themes||{}).length+lag+(age>4?' · 请核对数据日期':'');
 if(q.excluded){
   const detail=document.createElement('details'), head=document.createElement('summary');
   head.textContent=count===q.total?'行业已全部扫描 · 查看细分样本':'未扫描 '+(q.total-count)+' 个行业 · 查看缺数与样本';
   detail.append(head);
   const note=document.createElement('p');
   note.textContent='近125日不完整天数或历史不足：'+(Object.entries(q.excluded).map(([k,v])=>k+' '+v+'天').join('、')||'无')+
    '。独立细分只作观察，与行业有重叠，不计入行业回测。'+Object.entries(q.themes||{}).map(([k,v])=>k+' '+v.codes.join('/')).join('；')+
    (q.themeMissing?.length?'。细分缺数：'+q.themeMissing.join('、'):'');
   detail.append(note);status.append(detail);
 }
 const pool=el('Prices');
 if(pool && q.watch){
   pool.innerHTML='<small>'+dates[end]+' 收盘 · 当日 / 近5日</small>'+Object.entries(q.watch).map(([label,rows])=>
     '<h3 style="margin:10px 0 4px;font-size:14px">'+safe(label)+'</h3>'+rows.map(([n,c])=>{
       const v=q.watchPrices?.[c];
       return '<div class="flex" style="font-size:13px;padding:4px 0"><span>'+safe(n)+' <small>'+safe(c.replace(/^(sz|sh)/,''))+'</small></span><span>'+(v?.length===2?v.map(x=>fmt(x)).join(' / '):'待更新')+'</span></div>';
     }).join('')).join('');
 }
 const money=x=>x==null?'数据不足':x!==0&&Math.abs(x)<.01?fmt(x*10000,'万'):fmt(x,'亿');
 function samples(g){
   if(!g.contributions)return '';
   const rows=Object.entries(g.contributions), extra=rows.filter(([c,x])=>!g.codes.includes(c)&&x!=null);
   const fixed=sum(g.f.slice(-5)),combined=fixed+sum(extra.map(x=>x[1]));
   const note=extra.length?'<div class="flag">'+(fixed*combined<0?'样本分歧 · ':'')+'含可比新基金 '+(g.codes.length+extra.length)+' 只合计 '+money(combined)+'，仅供对照</div>':'';
   return note+'<details><summary>5日净申购明细 · 固定样本 '+g.codes.length+' 只</summary>'+rows.map(([c,x])=>'<div class="flex"><small>'+safe(c)+(g.codes.includes(c)?'':' · 新样本')+'</small>'+money(x)+'</div>').join('')+'<small>新样本不计入信号。未满 5 个变化日不计算净申购。</small></details>';
 }
 const show=(o)=>{
   const {name,g,i,j,t,kind,why}=o,{p,f}=g;
   const r=change(p,end-5),net=sum(f.slice(-5)), tracking=t!=null&&t<=end;
   const peak=tracking?Math.max(...p.slice(t)):0;
   const mask=g.complete||data.series?.g?.[o.key]?.complete||[];
   const position=p.length>=250&&mask.length>=250&&mask.slice(-250).every(Boolean)? (p.slice(-250).filter(x=>x<=p[end]).length*.4).toFixed(1)+'%':'不足250天';
   const desc=kind===0?'等待突破 · 剩 '+(5-end+i)+' 天':kind===4?'近5日资金异常 · 仅观察':kind===5?(g.observing?'新口径积累中 · '+g.validDays+'/125 天':g.notes?.length?'辅助观察 · 原规则未启动':'未触发'):dates[j].slice(5)+' 突破 · '+(tracking?'跟踪 '+(end-t)+' 天':'待次日收盘');
   const metric=(title,value)=>'<div><small>'+title+'</small><b>'+value+'</b></div>';
   const primary=g.complete?g:data.series?.g?.[o.key], complete=new Map((data.series?.dates||[]).map((d,k)=>[d,primary?.complete?.[k]===true]));
   const ma=w=>p.map((_,h)=>h<w-1||p.slice(h-w+1,h+1).some(v=>!Number.isFinite(v))?null:sum(p.slice(h-w+1,h+1))/w);
   const overlays=[{v:ma(5),c:'var(--div)'},{v:ma(10),c:'var(--grow)'},{v:ma(20),c:'var(--muted)'}];
   const marks=[[i,'潜'],[j,'破'],[kind===3?end:null,'警']].filter(([k])=>k!=null).map(([k,t])=>({d:dates[k],t,c:'var(--blue)'}));
   const common=(v)=>v.map(x=>Number.isFinite(x)&&v[0]>0?100*x/v[0]:null);
   const board100=common(p), bench100=common(bench), ma100=overlays.map(l=>({...l,v:l.v.map(x=>Number.isFinite(x)&&p[0]>0?100*x/p[0]:null)}));
   const chartId='rrBoardChart'+Object.keys(groups).indexOf(o.key);
   const entry=document.createElement('details');
   entry.className='rrEntry';
   entry.innerHTML='<summary><div class="flex"><strong>'+name+'</strong><span class="rrBadge">'+(o.unusual&&kind!==4?'资金异动 · ':'')+(labels[kind]||'观察')+'</span></div><small>'+desc+'</small>'+
    '<div class="grid">'+metric('5日净申购',fmt(net,'亿'))+metric(tracking?'跟踪涨跌':'5日涨跌',fmt(tracking?change(p,t):r))+metric(tracking?'高点回撤':'资金分位',tracking?fmt(100*(p[end]/peak-1)):(g.rank==null?'积累中':g.rank+'%'))+'</div>'+
    (kind===3?'<div class="flag">'+why.join(' · ')+'</div>':'')+
    (g.notes?.length?'<small style="display:block;color:var(--blue)">辅助观察 · '+g.notes.map(safe).join(' · ')+'</small>':'')+
    (g.breakout?'<small style="display:block">'+(g.breakout.held?'仍在突破位上方':'已回到突破位或下方')+' · 距突破位 '+fmt(g.breakout.buffer)+'</small>':'')+'<div class="flex"><small>5日超额 '+fmt(r-change(bench,end-5),' 个百分点')+'</small><small class="rrExpand"></small></div></summary>'+
    '<div class="grid">'+metric('5日涨跌',fmt(r))+metric('5日沪深300',fmt(change(bench,end-5)))+metric('250日位置',position)+metric('流入占规模',fmt(g.ratio))+metric('资金分位',(g.rank==null?'积累中':g.rank+'%'))+metric('异常分位',g.abnormal==null?'—':g.abnormal+'%')+
    metric(data.date.slice(5)+' 净申购',fmt(f[end],'亿'))+metric('日均增量',fmt((sum(f.slice(-3))-sum(f.slice(-6,-3)))/3,'亿'))+metric('量能倍数',g.volume!=null?g.volume+'倍':g.volumeDays?g.volumeDays+'/25天':'待采集')+
    (tracking?metric('跟踪最高',fmt(100*(peak/p[t]-1)))+metric('资金回吐',Math.max(0,-sum(f.slice(t+1))/sum(f.slice(i-4,i+1))*100).toFixed(1)+'%')+metric('跟踪超额',fmt(change(p,t)-change(bench,t),'百分点')):'')+'</div>'+
    (g.breakout?'<p class="note">组合突破位 '+g.breakout.level.toFixed(2)+' · 最新 '+p[end].toFixed(2)+' · 组合走势点位，非单只基金净值</p>':'')+
    samples(g)+'<p class="note" style="margin:5px 0">量能倍数 = 近5日ETF日均成交额 ÷ 此前20日日均成交额。高于1倍表示放量，低于1倍表示缩量。'+(g.volume==null?'天数是近25个交易日中成分成交额齐全的天数，满25天才计算。':'放量本身不能判断资金流向。')+'</p>'+
    '<h3 class="h3">'+name+'走势<button type="button" class="bigbtn" data-big="'+chartId+'">⤢ 横屏看大图</button></h3>'+
    '<div class="ranges" aria-label="走势图时间范围">'+[[20,'20日'],[60,'60日'],[120,'120日'],[0,'全部']].map(([w,t])=>'<button type="button" data-w="'+w+'" data-r="'+w+'">'+t+'</button>').join('')+'</div>'+
    '<div class="ranges" style="margin-top:4px"><button type="button" data-extra aria-pressed="false">均线与信号 ▾</button></div>'+'<div class="chartwrap"><svg class="chart" id="'+chartId+'" role="img" aria-label="板块走势和ETF净申购" style="touch-action:pan-y"></svg><div class="tip" hidden></div></div>'+
    '<p class="note" style="margin:4px 0">左轴：ETF净申购（亿元，<span class="red">红进</span><span class="green">绿出</span>） · 右轴：走势（同一历史起点 = 100）</p>'+
    '<p class="note" style="margin:4px 0"><span style="color:var(--blue)">━━ 板块</span>　<span style="color:var(--muted)">┄┄ 沪深300</span>。点图查看单日；缺数不画柱。来源：沪深交易所ETF份额与基金净值，截至 '+dates[end]+'。</p>';
   let range=60, extras=false;
   const draw=w=>{
     range=w;
     const start=Math.max(w?p.length-w:0,g.validDays?p.length-g.validDays-1:0), ds=dates.slice(start), fv=f.slice(start).map((v,k)=>complete.get(ds[k])&&Number.isFinite(v)?v:null);
     const max=Math.max(1,...fv.filter(Number.isFinite).map(Math.abs)), step=niceStep(max*1.6), ticks=[];
     for(let x=-Math.ceil(max/step)*step;x<=max+step/2;x+=step)ticks.push(+x.toFixed(6));
     const wrap=entry.querySelector('.chartwrap'), sv=wrap.querySelector('svg'), fresh=sv.cloneNode(false);
     sv.replaceWith(fresh);wrap.querySelector('.tip').hidden=true;
     DualChart(fresh,{W:720,H:270,inlineTip:true,dates:ds,leftRange:[ticks[0],ticks.at(-1)],leftTicks:ticks,leftFmt:x=>x.toLocaleString(),left:[],
       bars:{v:fv,pos:'var(--mark)',neg:'var(--grow)',w:1},
       right:{v:board100.slice(start),c:'var(--blue)',fmt:x=>Math.round(x)},
       rightOverlays:[{v:bench100.slice(start),c:'var(--muted)',w:1.55,dash:'6 4'},...(extras?ma100.map(l=>({...l,v:l.v.slice(start)})):[])],marks:extras?marks:[],
       tip:k=>{
         const idx=start+k, fx=fv[k], value=(n,d=2)=>Number.isFinite(n)?n.toFixed(d):'—';
         const pct=(v,t)=>t>0&&v[t-1]>0&&v[t]>0?100*(v[t]/v[t-1]-1):null;
         const pr=pct(p,idx),br=pct(bench,idx),spread=pr===null||br===null?null:pr-br;
         const signed=(n,unit)=>Number.isFinite(n)?(n>0?'+':'')+value(n)+unit:'—';
         return '<b>'+ds[k]+'</b><br>当日：板块 '+signed(pr,'%')+' · 沪深300 '+signed(br,'%')+
           '<br>当日超额 '+signed(spread,' 个百分点')+
           '<br>ETF净申购 '+(fx===null?'数据不完整':signed(fx,' 亿'))+
           '<br>走势：板块 '+value(board100[idx])+' · 沪深300 '+value(bench100[idx]);
       }});
     entry.querySelectorAll('[data-w]').forEach(b=>b.setAttribute('aria-pressed',+b.dataset.w===w));
   };
   entry.ontoggle=()=>{if(entry.open&&!entry.querySelector('svg').__opt)draw(range)};
   entry.querySelectorAll('[data-w]').forEach(b=>b.onclick=()=>draw(+b.dataset.w)); entry.querySelector('[data-extra]').onclick=()=>{extras=!extras; entry.querySelector('[data-extra]').setAttribute('aria-pressed',String(extras));entry.querySelector('[data-extra]').textContent=extras?'均线与信号 ▴':'均线与信号 ▾';draw(range)};
   return entry;
 };
 let chosen=-1,expanded=false;
 const picker=document.createElement('div');
 picker.style.cssText='display:flex;gap:8px;align-items:center;margin-top:12px';
 picker.innerHTML='<label for="rrSector" style="font-size:14px;white-space:nowrap">选板块</label>'+
   '<select id="rrSector" style="appearance:auto;max-width:100%;flex:1;min-width:0;height:42px;border:1px solid var(--line);border-radius:8px;background:var(--panel);color:var(--ink);padding:0 8px;font-size:16px"></select>'+
   '<button type="button" style="white-space:nowrap;font-size:13px" hidden>返回全部</button>';
 const select=picker.querySelector('select'),reset=picker.querySelector('button');
 select.add(new Option('全部信号',''));
 const byName=new Map(items.map(o=>[o.key,o]));
 function addGroup(label,names){
   if(!names.length)return;
   const group=document.createElement('optgroup');
   group.label=label;
   for(const name of names.sort((a,b)=>a.localeCompare(b,'zh-CN')))group.append(new Option(name,name));
   select.append(group);
 }
 addGroup('行业',Object.keys(q.groups));
 addGroup('独立细分',Object.keys(q.themes||{}));
 addGroup('未扫描 · 数据不足',[...Object.keys(q.excluded||{}),...(q.themeMissing||[])]);
 el('Main').querySelector('#rrSector')?.parentElement.remove();
 el('Tabs').before(picker);
 select.onchange=()=>{chosen=-1;expanded=false;paint()};
 reset.onclick=()=>{select.value='';select.onchange();select.focus()};
 function logRows(){
   const log=el('LogRows');
   if(!log)return;
   const archive=(q.journal||[]).filter(x=>!select.value||x.name===select.value)
     .sort((a,b)=>b.seen.localeCompare(a.seen)||b.date.localeCompare(a.date));
   const real=archive.filter(x=>!x.replay).length;
   el('LogCount').textContent='新记录 '+real+' · 回算 '+(archive.length-real);
   log.innerHTML=archive.map(x=>{
     const stats=[5,20,60].map(n=>{
       const r=x.results?.[n];
       return r?'<div>'+n+'日 '+fmt(r.return)+' · 超额 '+fmt(r.excess,'个百分点')+' · 回撤 '+fmt(r.drawdown)+'</div>':'';
     }).join('');
     return '<article><strong>'+safe(x.name)+' · '+safe(x.type)+'</strong>'+(x.replay?'（回算）':'')+
       '<br><small>信号日 '+safe(x.date)+' · 首次留档 '+safe(x.seen)+'<br>模拟起算 '+safe(x.start||'待收盘确认')+'</small>'+
       (stats||'<br><small>待满观察期并核对数据</small>')+'</article>';
   }).join('')||'本板块暂无信号记录';
 }
 function paint(){
   const tabs=el('Tabs'),list=el('List'), extra=el('Extra');
   const matches=(o,i)=>i===4?o.unusual:i>5?o.g.notes?.includes(labels[i]):o.kind===i;
   logRows();
   if(extra){
     extra.innerHTML=[6,7].map(i=>'<button type="button" aria-pressed="'+(chosen===i)+'">'+labels[i]+' · '+items.filter(o=>matches(o,i)).length+'</button>').join('');
     extra.querySelectorAll('button').forEach((b,i)=>b.onclick=()=>{select.value='';chosen=chosen===i+6?-1:i+6;expanded=false;paint()});
   }
   const order=[4,0,1,2,3];
   tabs.innerHTML=order.map(i=>'<button aria-pressed="'+(chosen===i)+'">'+labels[i]+'<b>'+items.filter(o=>matches(o,i)).length+'</b></button>').join('');
   tabs.querySelectorAll('button').forEach((b,i)=>b.onclick=()=>{select.value='';chosen=chosen===order[i]?-1:order[i];expanded=false;paint()});
   list.replaceChildren();
   reset.hidden=!select.value;
   select.options[0].textContent=chosen<0?'全部信号':labels[chosen]+'板块';
   if(select.value){
     const item=byName.get(select.value);
     if(!item){
       list.textContent=select.value+' · 数据不足，暂未扫描';
       return;
     }
     const entry=show(item);
     list.append(entry);
     entry.open=true;
     return;
   }
   const current=items.filter(o=>chosen<0?o.kind<5:matches(o,chosen));
   if(!current.length)list.textContent=chosen<0?'本期没有触发信号。':'本期没有'+labels[chosen]+'信号。';
   for(const item of current)list.append(show(item));
   const more=document.createElement('button');
   more.className='rrMore';more.textContent=chosen>=0?'返回全部信号':expanded?'收起其他行业':'查看其他行业与细分 · 按资金分位排序';
   more.onclick=()=>{if(chosen>=0)chosen=-1;else expanded=!expanded;paint()};
   list.append(more);
   if(expanded)for(const item of items.filter(o=>o.kind===5))list.append(show(item));
 }
 paint();el('Main').hidden=false;
 el('Count').textContent=rows.length+' 次突破';
 if(!rows.length){el('History').hidden=true;return}
 el('Stats').innerHTML='<div class="grid">'+[5,10,20,40,60].map(h=>{
 const a=rows.filter(z=>z[2]+1+h<=end && z[6].slice(z[2]+1,z[2]+2+h).every(Boolean)).map(z=>100*(z[3][z[2]+1+h]/z[3][z[2]+1]-1));
 return '<div><small>'+h+'日 · '+a.length+' 次</small><b>'+(a.length?fmt(sum(a)/a.length):'—')+'</b><small>'+(a.length?'上涨 '+(100*a.filter(x=>x>0).length/a.length).toFixed(0)+'%':'待观察')+'</small></div>';
 }).join('')+'</div><p>突破次日收盘起算，固定持有各期限，回放上限40日。未模拟预警卖出或扣费。按现有 ETF 分组回算，历史可能随样本更新。</p>';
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
