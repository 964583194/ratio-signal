/* Read-only secondary tab. All user selections stay on this device. */
(function (w) {
  'use strict';
  const C = w.FlowObserveCore, charts = w.FlowObserveCharts;
  if (!C || !charts) return;
  const $ = id => document.getElementById('fo' + id);
  const esc = s => String(s).replace(/[&<>"']/g, c => ({
    '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
  })[c]);
  const number = C.number;
  const cls = n => !number(n) || !n ? '' : n > 0 ? 'fo-in' : 'fo-out';
  const fmt = (n, digits = 2, signed = true) => {
    if (!number(n)) return '—';
    const tiny = n !== 0 && Math.abs(n) < Math.pow(10, -digits);
    const sign = n < 0 ? '−' : signed && n > 0 ? '+' : '';
    return sign + (tiny ? '&lt;' + (10 ** -digits).toFixed(digits) : Math.abs(n).toFixed(digits));
  };
  const val = (n, suffix = '%', digits = 2, signed = true) =>
    number(n) ? `<b class="${cls(n)}">${fmt(n,digits,signed)}${suffix}</b>` : '<span class="fo-dim">—</span>';
  const money = n => !number(n) ? '缺数' : n === 0 ? '净额为零' :
    `<b class="${cls(n)}">净流${n>0?'入':'出'} ${fmt(Math.abs(n),2,false)} 亿</b>`;
  const button = (action, title, attr = '', extra = '') =>
    `<button type="button" data-act="${action}" ${attr} ${extra}>${title}</button>`;
  const options = (list, chosen) => list.map(([id, label]) =>
    `<option value="${esc(id)}"${chosen===id?' selected':''}>${esc(label)}</option>`).join('');
  const select = (id, title, list, chosen) =>
    `<select id="fo${id}" aria-label="${title}">${options(list,chosen)}</select>`;
  const ranges = [[5,'一周'],[20,'一月'],[40,'两月'],[60,'三月'],[120,'半年'],[0,'全部']];
  const periods = [[1,'1日'],[3,'3日'],[5,'5日'],[10,'10日'],[20,'20日']];
  const horizons = C.horizons;
  const state = { name:'', kind:'行业', source:'fixed', days:60, more:false, day:null, expanded:false,
    search:'', only:'all', order:'strength', heat:false, eventWindow:3, direction:0, phase:'', h:20,
    archive:true, listLimit:5, read:readDay };
  let bundle, cache, research = Object.create(null), bound = false;
  const storageKey = 'fo-private-results-v1';
  const array = d => Object.keys(d.groups);
  const dataset = () => state.source==='fixed' ? bundle : bundle.history;
  const archiveAvailable = () => !!bundle.history?.groups[state.name];
  const historySet = () => state.archive && archiveAvailable() ? bundle.history : dataset();
  function model(d = dataset(), name = state.name) {
    const g = d.groups[name];
    if (!cache.has(g)) cache.set(g,C.series(g,d.benchmark));
    return cache.get(g);
  }
  function snapshot(d, name) {
    const a = model(d, name);
    return { name, a, m:a.analyze(3).values.at(-1) };
  }
  const sortRows = rows => rows.sort((a,b) => {
    const k = state.order;
    const l = k==='strength' ? a.m?.strength : a.m?.[k];
    const r = k==='strength' ? b.m?.strength : b.m?.[k];
    return (number(r) ? r : -Infinity) - (number(l) ? l : -Infinity) || a.name.localeCompare(b.name,'zh');
  });
  const names = () => array(dataset()).filter(k => (dataset().groups[k].kind || '行业') === state.kind);
  function allRows() {
    return sortRows(array(bundle).map(name=>snapshot(bundle,name)));
  }
  function row({ name, m, a }, heat = false) {
    const info = m => !m ? '缺数' : !number(m.strength) ? '历史不足' : m.extreme ? '异动' : '';
    const measures = heat ? [1,3,5,20,60].map(n=>{
      const r=a.metric(a.n-1,n)?.ratio;
      return `<span class="fo-cell ${cls(r)}" style="--fo-tint:${number(r)?Math.min(.32,.04+Math.abs(r)*.028):0}">${fmt(r,1)}</span>`;
    }).join('') : `<span>${val(m?.amount,'')}</span><span>${val(m?.ratio)}</span><span>${val(m?.ret)}</span>`;
    const note = state.expanded && !heat && info(m);
    return button('pick',`<span>${esc(name)}${note?`<small class="${m?.extreme?cls(m.amount):''}">${note}</small>`:''}</span>${measures}`,
      `data-name="${esc(name)}" aria-pressed="${state.name===name && state.source==='fixed'}"`,`class="fo-grid fo-row ${heat?'fo-heat':''}"`);
  }
  const head = (first,heat=false) => `<div class="fo-grid fo-head ${heat?'fo-heat':''}"><span>${first}</span>${
    (heat ? ['1日','3日','5日','20日','60日'] : ['净流向 (亿)','占规模','同期涨跌']).map(t=>`<span>${t}</span>`).join('')
  }</div>`;
  function fillList() {
    let picked = allRows();
    if (!state.expanded || state.only==='alert') picked=picked.filter(v=>v.m?.extreme);
    if (state.expanded) {
      const q=state.search.trim().toLowerCase();
      picked=picked.filter(r => r.name.toLowerCase().includes(q) || r.a.g.codes.some(c=>String(c).includes(q)));
      if (state.only==='in') picked=picked.filter(v=>v.m?.amount>0);
      if (state.only==='out') picked=picked.filter(v=>v.m?.amount<0);
      if (state.only==='short') picked=picked.filter(v=>!number(v.m?.strength));
      if (state.only==='out' && ['amount','ratio'].includes(state.order)) picked.reverse();
    }
    const heat=state.expanded && state.heat;
    $('List').innerHTML = picked.length ?
      (heat?'<p class="fo-note">净申购占各期初规模的比例（%）</p>':'') +
      head(heat?'板块':'板块 · 3日',heat) +
      `<div class="fo-scroller">${(state.expanded?picked:picked.slice(0,3)).map(r=>row(r,heat)).join('')}</div>` +
      (!state.expanded&&picked.length>3 ? button('all','另有 '+(picked.length-3)+' 个异动，查看全部') : '') :
      `<div class="fo-empty">${state.expanded?'没有符合条件的板块':'可判断的板块中暂无异动'}</div>`;
  }
  function overview() {
    const all=allRows();
    const up=all.filter(v=>v.m?.extreme && v.m.amount>0).length;
    const down=all.filter(v=>v.m?.extreme && v.m.amount<0).length;
    const valid=all.filter(v=>number(v.m?.strength)).length;
    $('Overview').innerHTML = `
      <div class="fo-flex">
        <h2>近 3 日异动</h2>
        <span class="fo-count"><strong class="fo-in">流入 ${up}</strong>　<strong class="fo-out">流出 ${down}</strong></span>
        ${button('all',state.expanded?'收起 ↑':'全部板块 ›',`aria-expanded="${state.expanded}" aria-controls="foList"`)}
      </div>
      ${state.expanded?`<div class="fo-tools">
        <input type="search" id="foSearch" aria-label="搜索板块或ETF代码" placeholder="板块或代码" value="${esc(state.search)}">
        ${select('Only','筛选板块',[['all','全部'],['alert','仅异动'],['in','净流入'],['out','净流出'],['short','样本不足']],state.only)}
        ${select('Order','排列方式',[['strength','异动强度'],['amount','净额排序'],['ratio','占比排序'],['ret','涨跌排序']],state.order)}
        </div><div class="fo-flex fo-note"><span>行业与细分可能重叠，金额不相加</span>${button('heat',state.heat?'看金额与涨跌':'多周期热力图')}</div>`:''}
      <div id="foList"></div>
      <div class="fo-note fo-flex"><span>${valid}/${all.length} 个板块可判定异动</span><span>其余 ${all.length-valid} 个数据不足</span></div>`;
    fillList();
  }

  function layout() {
    $('Main').innerHTML=`
      <section class="fo-card" id="foOverview"></section>
      <section class="fo-card" id="foDetail"></section>
      <section class="fo-card" id="foPast"></section>
      <section class="fo-card fo-extra">
        <details><summary>统计口径与样本</summary>
          <div id="foSample"></div>
          <p>红色表示净流入或上涨，绿色表示净流出或下跌。金额按份额变化乘当日单位净值估算并校正份额折算。各期占比使用期初规模。行业与细分可能持有同一只 ETF，不能相加。</p>
          <p>全组要求当前选入的 ETF 在相邻交易日都有份额和净值。蓝线为固定初始份额的净值指数，灰虚线为沪深300价格指数，同以图内首个有效日为 100，图右为从该日起的涨跌幅，不含分红再投资。它们不是单只基金的交易价格。</p>
          <p>总览历史沿用资金总览的有效样本及价格指数，可能随时间变动，只有完整窗口才计入资金异动。两种样本独立计算，不拼接。份额指数固定净值，仅反映份额变化。近一年分位要求连续 250 日，累计净申购在缺数处断开并重算。</p>
          <p>异动按同板块净申购占比与当前窗口之前的 120 个同长度窗口比较，至少需要 100 个有效值。净流入高于或净流出低于至少 90% 的历史值记为异动，单日用 95%。同方向触发间隔不超过一个窗口计作一轮，取首次。图上圆点标记 3 日异动起点。</p>
          <p>后续涨跌从首次异动后第 2 个交易日收盘起算，按交易日计。未满、缺数分别标识，均不进入分母。不同事件的观察期可能重叠。当前入选名单会改变，历史统计只供观察。默认优先看与本次异动同方向的样本。全组没有满 20 日的同类记录时，下方单独列出总览历史，可切回全组。</p>
        </details>
        <details><summary>待验证的现象与本机研究</summary>
          <p>下跌时流入和上涨时流入，后面表现有何不同？流出但价格仍涨的板块，随后会回落吗？可按异动前 20 日与异动期的涨跌分组，比较中位数、相对沪深300的表现和走势分布。样本少时先保留观察。</p>
          <div id="foLocal"></div>
          <label>导入历史研究 JSON，仅保留在本机<input type="file" id="foImport" accept=".json,application/json"></label>
          <p id="foMessage" role="status"></p>
        </details>
      </section>`;
    $('Main').hidden=false;
  }
  function readDay(i) {
    const d=dataset(), a=model();
    const change=a.change(i-1,i), today=a.analyze(3).values[i];
    $('Read').innerHTML=`<span>${d.dates[i]}</span><span>当日涨跌 ${val(change)}</span>${
      today?.extreme ? `<strong class="${cls(today.amount)}">3 日异动</strong>` : i===a.n-1?'点图查日期':button('today','回到最新')}`;
  }
  function describe(type,x,bench) {
    if (type==='price') {
      const pct = v => number(v) ? fmt(v-100)+'%' : '—';
      return `<b class="fo-blue">${pct(x)}</b> <span class="fo-dim">${pct(bench)}</span>`;
    }
    if (type==='ratio') return val(x);
    if (type==='bars'||type==='sum') return val(x,' 亿');
    return fmt(x,1,false) + (number(x)&&type==='position'?'%':'');
  }
  function draw() {
    if (!$('Chart') || !$('Chart').clientWidth) return;
    const a=model();
    charts.timeline($('Chart'),a,state,dataset().dates,a.analyze(3).events,describe);
  }
  function detail() {
    const d=dataset(), a=model(), latest=d.dates.at(-1), i=a.n-1, g=a.g;
    const m=a.metric(i,20), recent=a.analyze(3).values[i];
    const available=names().sort((x,y)=>x.localeCompare(y,'zh'));
    const kinds = [['fixed','行业 · 全组']];
    if(bundle.history) for(const k of ['行业','宽基','红利']) {
      if(Object.values(bundle.history.groups).some(g=>g.kind===k)) kinds.push([k,k+' · 总览历史']);
    }
    const total = `${g.codes.length} 只 ETF${number(g.size[i])?' · 规模 '+fmt(g.size[i],1,false)+' 亿':''}`;
    const relation= m && number(m.ret) ? `近 20 日　${money(m.amount)}<span>ETF ${val(m.ret)}</span>` :
      (recent && number(recent.ret) ? `近 3 日　${money(recent.amount)}<span>ETF ${val(recent.ret)}</span>` : '样本或当期数据不足，暂不统计');
    $('Detail').innerHTML = `
      <div class="fo-flex fo-select">
        ${select('Name','选择板块',available.map(n=>[n,n]),state.name)}
        ${select('Source','选择样本',kinds,state.source==='fixed'?'fixed':state.kind)}
      </div>
      <div class="fo-flex fo-note"><span>${total}</span><span>截至 ${latest.slice(5)}</span></div>
      <div class="fo-brief">${relation}</div>
      <div class="fo-ranges" role="group" aria-label="图表时间">${ranges.map(([n,t])=>button('range',t,`data-n="${n}" aria-pressed="${n===state.days}"`)).join('')}</div>
      <div id="foChart" role="slider" tabindex="0" aria-label="同日对照，左右方向键选日期"></div>
      <div id="foRead" class="fo-flex fo-note"></div>
      ${state.source==='fixed' && archiveAvailable() && g.price.filter(C.positive).length<100?
        `<div class="fo-note">全组仅有 ${g.price.filter(C.positive).length} 个交易日。${button('archive','查看总览历史 ›')}</div>`:''}
      <div class="fo-flex fo-actions">
        ${button('extra',state.more?'收起附图 ↑':'份额、分位与累计 ›',`aria-expanded="${state.more}"`)}
        ${button('periods','各周期对比 ›',`aria-expanded="false" aria-controls="foWindows"`)}
      </div>
      <div id="foWindows" hidden>${head('周期')}${ranges.slice(0,5).map(([n,label])=>{
        const q=a.metric(i,n);
        return `<div class="fo-grid"><span>${label}</span><span>${val(q?.amount,'')}</span><span>${val(q?.ratio)}</span><span>${val(q?.ret)}</span></div>`;
      }).join('')}</div>`;
    $('Sample').textContent=state.name+' · '+(state.source==='fixed'?'全组':'总览历史')+'，样本代码 '+g.codes.join('、')+'。';
    if (state.source==='archive') $('Sample').textContent+='份额附图使用全段连续的 '+(g.shareCodes?.length||0)+' 只。';
    draw();
    localView();
  }

  function eventsFor(d) {
    const a=model(d);
    const all=a.analyze(state.eventWindow).events;
    const filtered=all.filter(e=>(!state.direction||state.direction===Math.sign(e.amount)) &&
      (!state.phase||C.phase(e)===state.phase));
    return { a, all, filtered };
  }
  function paths() {
    if (!$('Paths')?.clientWidth) return;
    const {a,filtered}=eventsFor(historySet());
    const s=a.stats(filtered,state.h);
    charts.paths($('Paths'),s,state.h);
    $('Extremes').innerHTML = s.count ? `跑赢沪深300 ${fmt(s.beat,0,false)}%　平均最高 ${val(s.high)}　平均最低 ${val(s.low)}`:'';
  }
  function samples() {
    const d=historySet(), {a,filtered}=eventsFor(d);
    const rows=filtered.slice().reverse().slice(0,state.listLimit);
    $('Entries').innerHTML=(!rows.length?'<p class="fo-note">该条件下暂无异动。</p>':
      rows.map(e=>`<div class="fo-entry">
        <div class="fo-flex"><span>${d.dates[e.index]} · ${C.phase(e)}</span>${button('locate','图上查看 ›',`data-i="${e.index}"`)}</div>
        <div class="fo-flex"><span>${money(e.amount)}　占比 ${val(e.ratio)}</span><span>同期 ${val(e.ret)}</span></div>
        <div class="fo-returns">${horizons.map(h=>{const o=a.outcome(e.index,h);
          return `<span>${h}日<br>${number(o.ret)?val(o.ret):o.status}</span>`;
        }).join('')}</div></div>`).join('')) +
      (filtered.length>state.listLimit ? button('next','再看 10 条 ›') : '');
  }
  function past() {
    const d=historySet(), {a,all,filtered}=eventsFor(d);
    const first=filtered.at(-1), archive=d!==bundle;
    const phases=[...new Set(all.map(C.phase))].sort();
    const switcher=state.source==='fixed'&&archiveAvailable() ?
      select('Scope','统计样本',[['a','总览历史'],['f','当前全组']],archive?'a':'f') :
      (archive?'总览历史':'当前全组');
    const n=state.eventWindow;
    const detailsOpen=$('MoreHistory')?.open || false;
    const pathsOpen=$('Curves')?.open || false;
    const historyEnough=a.analyze(n).values.some(v=>number(v?.strength));
    const eventLabel = first ? `<div class="fo-recent">
      <div class="fo-flex"><span>最近触发 · ${d.dates[first.index]}</span>
      ${button('locate','图上查看 ›',`data-i="${first.index}"`)}</div>
      <div class="fo-flex"><span>${n} 日${money(first.amount)}　占比 ${val(first.ratio)}</span><span>同期 ${val(first.ret)}</span></div>
      </div>` : (historyEnough ? '<p class="fo-note">此条件下没有可统计的异动。</p>' : '<p class="fo-note">可比历史不足，无法判断异动。</p>');
    const result=horizons.map(h=>{
      const s=a.stats(filtered,h);
      return `<div class="fo-grid fo-stats">
        <span>${h} 日</span><span>${s.count?s.items.filter(x=>x.ret>0).length+'/'+s.count:'—'}</span>
        <span>${s.count?fmt(s.up,0,false)+'%':'—'}</span><span>${val(s.avg)}</span><span>${val(s.median)}</span></div>`;
    }).join('');
    $('Past').innerHTML=`
      <div class="fo-flex"><h2>异动后涨跌</h2>${switcher}</div>
      <div class="fo-note">${esc(state.name)} · ${d.dates[0].slice(2)} 至 ${d.dates.at(-1).slice(2)}${archive?' · 变动样本':''}</div>
      <div class="fo-tools">
        ${select('Window','异动窗口',periods.map(([k,v])=>[k,v+'异动']),n)}
        ${select('Direction','资金方向',[[0,'全部方向'],[1,'仅流入'],[-1,'仅流出']],state.direction)}
        ${select('Phase','前20日与异动期涨跌',[['','全部形态'],...phases.map(k=>[k,k])],state.phase)}
      </div>
      ${eventLabel}
      <div class="fo-grid fo-head fo-stats"><span>之后</span><span>涨/样本</span><span>上涨率</span><span>平均</span><span>中位数</span></div>
      ${result}
      <div class="fo-note">共 ${filtered.length} 轮，异动后第 2 日收盘起算。未满或缺数不计。${filtered.length<10?'样本较少，仅供观察。':''}</div>
      <details id="foCurves" ${pathsOpen?'open':''}><summary>逐次走势与沪深300对比</summary>
        <div class="fo-flex fo-note">细线为单次走势，蓝线为平均涨跌（%）${select('Horizon','后续观察期',horizons.map(h=>[h,h+'日']),state.h)}</div>
        <div id="foPaths"></div><div id="foExtremes" class="fo-note"></div>
      </details>
      <details id="foMoreHistory" ${detailsOpen?'open':''}><summary>逐次异动明细（${filtered.length} 轮）</summary>
        <p class="fo-note">形态依次为异动前 20 日、异动期的价格方向。</p>
        <div id="foEntries"></div>
      </details>`;
    $('Curves').ontoggle=paths;
    if (pathsOpen) paths();
    samples();
  }
  function localView() {
    const found=research[state.name];
    $('Local').innerHTML=(found?Object.entries(found).map(([k,r])=>`<p>${esc(k)}　收益 ${val(r.ret)}　回撤 ${val(r.dd)}</p>`).join(''):
      `<p>${esc(state.name)} 暂无本机结果。</p>`)+(Object.keys(research).length?button('clear','清除本机结果'):'');
  }
  async function readFile(input) {
    const file=input.files?.[0];
    if (!file) return;
    try {
      if (file.size>2_000_000) throw Error('文件过大');
      research=C.privateRows(JSON.parse(await file.text()),array(bundle));
      $('Message').textContent='已导入本机，未上传。';
      try { localStorage.setItem(storageKey,JSON.stringify(research)); }
      catch { $('Message').textContent='本机存储不可用，仅在当前页面有效。'; }
      localView();
    } catch { $('Message').textContent='无法导入，请核对文件格式与板块名称。'; }
    input.value='';
  }
  function choose(source,kind,name,focus=false) {
    state.source=source;
    state.kind=kind;
    const list=names();
    state.name=list.includes(name)?name:list[0];
    state.day=null;
    state.phase='';
    const current=model().analyze(state.eventWindow).values.at(-1);
    state.direction=current?.extreme?Math.sign(current.amount):0;
    state.listLimit=5;
    state.archive=source!=='fixed'||!eventsFor(dataset()).filtered.some(e=>number(model().outcome(e.index,20).ret));
    if (focus) {state.expanded=false; state.search=''; state.only='all'; state.heat=false; state.order='strength';}
    overview(); detail(); past();
    if (focus) $('Detail').scrollIntoView({block:'start'});
  }
  function onClick(e) {
    const b=e.target.closest('button[data-act]');
    if(!b)return;
    const {act,name,n,i}=b.dataset;
    switch(act) {
      case 'all': state.expanded=!state.expanded; state.search=''; state.only='all'; state.order='strength'; state.heat=false; overview(); break;
      case 'heat': state.heat=!state.heat; overview(); break;
      case 'pick': choose('fixed','行业',name,true); break;
      case 'range':
        state.days=Number(n); state.day=null;
        for (const el of b.parentNode.children) el.setAttribute('aria-pressed',String(el===b));
        draw(); break;
      case 'extra': state.more=!state.more; b.textContent=state.more?'收起附图 ↑':'份额、分位与累计 ›'; b.setAttribute('aria-expanded',String(state.more)); draw(); break;
      case 'periods': $('Windows').hidden=!$('Windows').hidden;
        b.setAttribute('aria-expanded',String(!$('Windows').hidden));
        b.textContent=$('Windows').hidden?'各周期对比 ›':'收起周期 ↑'; break;
      case 'today': state.day=null; draw(); break;
      case 'archive': choose('archive','行业',state.name); break;
      case 'locate': {
        const d=historySet();
        state.source=d===bundle?'fixed':'archive';
        state.day=Number(i);
        if(d.dates.length-1-state.day>state.days)state.days=0;
        fillList(); detail(); past(); $('Detail').scrollIntoView({block:'start'}); break;
      }
      case 'next': state.listLimit+=10; samples(); break;
      case 'clear':
        research=Object.create(null);
        try { localStorage.removeItem(storageKey); $('Message').textContent='已清除。'; }
        catch { $('Message').textContent='已清空当前页面，本机存储暂不可用。'; }
        localView(); break;
    }
  }
  function onChange(e) {
    const v=e.target.value;
    switch(e.target.id) {
      case 'foOnly': state.only=v; fillList(); return;
      case 'foOrder': state.order=v; fillList(); return;
      case 'foName': choose(state.source,state.kind,v); return;
      case 'foSource': choose(v==='fixed'?'fixed':'archive', v==='fixed'?'行业':v,state.name); return;
      case 'foImport': readFile(e.target);return;
      case 'foHorizon': state.h=Number(v); paths(); return;
      case 'foScope': state.archive=v==='a'; state.phase=''; break;
      case 'foWindow': state.eventWindow=Number(v); state.phase=''; break;
      case 'foDirection': state.direction=Number(v); break;
      case 'foPhase': state.phase=v; break;
      default: return;
    }
    state.listLimit=5;
    past();
  }
  function bind() {
    $('Main').addEventListener('click',onClick);
    $('Main').addEventListener('input',e=>{
      if(e.target.id==='foSearch') {state.search=e.target.value;fillList();}
    });
    $('Main').addEventListener('change',onChange);
    try {
      const groups=JSON.parse(localStorage.getItem(storageKey));
      if (groups) research=C.privateRows({schema:1,groups},array(bundle));
    } catch { /* Local results are optional. */ }
    let frame=0, width=-1;
    const resize=()=>{
      if ($('Main').clientWidth===width)return;
      width=$('Main').clientWidth;
      cancelAnimationFrame(frame);
      frame=requestAnimationFrame(()=>{draw();paths();});
    };
    if (w.ResizeObserver) new ResizeObserver(resize).observe($('Main'));
    else w.addEventListener('resize',resize);
    bound=true;
  }

  // Only called with a full, validated payload. Preserve the current tab and time period on refresh.
  function render(d, newer, error) {
    if (!d) {
      $('Status').innerHTML='暂时无法读取观察数据，稍后自动重试。'+button('retry','立即重试');
      return;
    }
    const stale=newer>d.latest;
    const lag=Date.now()-Date.parse(d.date+'T15:00:00+08:00')>86400_000*4;
    const status=error?'刷新失败，沿用上次数据':stale?newer.slice(5)+' 行情已更新，观察待同步':
      d.date!==d.latest?d.latest.slice(5)+' 仅 '+d.latestCoverage+'/'+d.total+'，待补齐':
      lag?'请留意数据日期':'';
    $('Status').innerHTML=`<span>${d.date} · ${d.coverage}/${d.total} 板块齐全（观察口径：行业≥85%齐全即推进，与资金总览榜单日期可能不同）</span><span class="fo-warning">${status}</span>`;
    if(bundle===d) return;
    const first=!bundle;
    const selectedDay=first || state.day==null || state.day===dataset().dates.length-1 ? null : dataset().dates[state.day];
    bundle=d; cache=new WeakMap();
    if(!bound) {layout();bind();}
    if(!first && !dataset()?.groups[state.name]) {state.source='fixed';state.kind='行业';}
    if (!dataset().groups[state.name]) {
      const groups=allRows();
      const initial=groups.find(r=>r.m?.extreme)||groups.find(r=>number(r.m?.strength))||groups[0];
      choose('fixed','行业',initial.name);
    } else {
      const i=selectedDay?dataset().dates.indexOf(selectedDay):-1;
      state.day=i<0?null:i;
      if (!eventsFor(historySet()).all.some(e=>C.phase(e)===state.phase)) state.phase='';
      overview(); detail(); past();
    }
  }
  w.FlowObserveView=Object.freeze({render});
})(window);
