/* Chart primitives share a single x axis. The DOM outside the plots never moves on touch. */
(function (scope) {
  'use strict';
  const { number, positive, delta, mean } = scope.FlowObserveCore;
  const blue = 'var(--fo-blue)', gray = 'var(--muted)', grid = 'var(--line)';
  const red = 'var(--mark)', green = 'var(--grow)';
  const color = x => x < 0 ? green : red;
  const f = x => Math.round(x * 100) / 100;
  const label = (x, y, value, anchor = 'start') =>
    `<text x="${x}" y="${y}" fill="${gray}" font-size="11.5" text-anchor="${anchor}">${value}</text>`;
  const line = (x1, y1, x2, y2, c, more = '') =>
    `<line x1="${f(x1)}" y1="${f(y1)}" x2="${f(x2)}" y2="${f(y2)}" stroke="${c}" ${more}/>`;
  function trace(a, x, y) {
    let path = '', cont = false;
    a.forEach((v,i) => {
      if (!number(v)) { cont = false; return; }
      path += (cont ? 'L' : 'M') + x(i) + ',' + y(v);
      cont = true;
    });
    return path;
  }

  function scale(values, type) {
    if (type === 'position') return [0, 50, 100];
    const lo = Math.min(...values), hi = Math.max(...values);
    const zero = type === 'bars' || type === 'ratio' || type === 'paths';
    const unit = Math.max(.02, (Math.max(hi, zero ? 0 : hi) - Math.min(lo, zero ? 0 : lo)) / 3);
    const power = 10 ** Math.floor(Math.log10(unit));
    const step = [1, 2, 2.5, 4, 5, 7.5, 10].find(k => k * power >= unit) * power || power * 10;
    const a = Math.floor(Math.min(lo, zero ? 0 : lo) / step);
    const b = Math.ceil(Math.max(hi, zero ? 0 : hi) / step);
    if (a === b) return [f((a - 1)*step), f(a*step), f((b + 1)*step)];
    return Array.from({length:b-a+1}, (_,i) => f((i+a)*step));
  }

  function plot(width, height, values, opt = {}) {
    const left = width < 330 ? 36 : 43, right = width - 9, top = 10, bottom = height - 10;
    const n = values.length, step = (right - left) / Math.max(1, n-1);
    const x = i => f(left + step*i);
    const pool = [...values, ...(opt.extra || [])].filter(number);
    for (const path of (opt.paths||[])) pool.push(Math.min(...path), Math.max(...path));
    if (!pool.length) return { html: '<div class="fo-empty">暂无完整数据</div>', x };
    const ticks = scale(pool, opt.type), low = ticks[0], high = ticks[ticks.length-1];
    const y = v => f(bottom - (v-low) * (bottom-top) / (high-low || 1));
    let body = '';
    for (const t of ticks) {
      body += line(left, y(t), right, y(t), t === 0 ? gray : grid, t === 0 ? 'opacity=".55"' : 'opacity=".72"');
      body += label(left-6, y(t)+4, t, 'end');
    }
    // A dashed event line stays in the same column on every panel.
    for (const e of opt.events || []) {
      body += line(x(e.at),top,x(e.at),bottom,color(e.amount),'stroke-dasharray="3 3" opacity=".46"');
    }
    const path = (a, c, w, extra = '') =>
      `<path d="${trace(a, x, y)}" fill="none" stroke="${c}" stroke-width="${w}" stroke-linejoin="round" stroke-linecap="round" ${extra}/>`;
    if (opt.extra) body += path(opt.extra,gray,1.45,'stroke-dasharray="4 4" opacity=".85"');
    for (const p of opt.paths || []) body += path(p, p.at(-1) >= 0 ? red : green, 1.1,'opacity=".32"');
    if (opt.type === 'bars') {
      const bw = Math.min(12, Math.max(.56, step * .70));
      values.forEach((v,i) => {
        if (!number(v) || v === 0) return;
        const h = Math.max(.65, Math.abs(y(v)-y(0)));
        body += `<rect x="${f(x(i)-bw/2)}" y="${f(v > 0 ? y(0)-h : y(0))}" width="${f(bw)}" height="${f(h)}" rx=".45" fill="${color(v)}"/>`;
      });
    } else if (opt.type === 'ratio') {
      // Split the line and the fill at the actual zero crossing, never across gaps.
      const zero = y(0);
      let segment = [];
      const draw = () => {
        if (segment.length > 1) {
          const d = 'M' + segment.map(v => v[0]+','+v[1]).join('L');
          const c = color(segment.find(p=>p[2]!==0)?.[2] ?? 0);
          body += `<path d="${d}L${segment.at(-1)[0]},${zero}L${segment[0][0]},${zero}Z" fill="${c}" opacity=".09"/>`;
          body += `<path d="${d}" stroke="${c}" stroke-width="1.7" stroke-linejoin="round" fill="none"/>`;
        }
        segment = [];
      };
      values.forEach((v, i) => {
        if (!number(v)) { draw(); return; }
        const prev = segment.at(-1);
        if (prev && prev[2] * v < 0) {
          const cross = [f(prev[0] + (x(i)-prev[0]) * prev[2]/(prev[2]-v)), zero, 0];
          segment.push(cross); draw(); segment.push(cross);
        }
        const point = [x(i),y(v),v];
        segment.push(point);
        if (v === 0) { draw(); segment.push(point); }
      });
      draw();
    } else body += path(values,blue,2);
    if (opt.type === 'price') {
      for (const e of opt.events || []) {
        if (!number(values[e.at])) continue;
        body += `<circle cx="${x(e.at)}" cy="${y(values[e.at])}" r="4" fill="${color(e.amount)}" stroke="var(--panel)" stroke-width="1.25"/>`;
      }
    }
    const html = `<svg viewBox="0 0 ${width} ${height}" role="img" aria-label="${opt.title}" width="${width}" height="${height}">${body}<g class="fo-marker"></g></svg>`;
    return {html, x, y, top, bottom, values, width, step, left};
  }

  function timeline(parent, model, state, dates, events, describe) {
    const { g, benchmark, rolling, position, cumulative } = model;
    const last = dates.length-1;
    parent.onpointerdown=parent.onpointermove=parent.onkeydown=null;
    let start = state.days ? Math.max(0,last-state.days) : 0;
    const first = g.price.findIndex(positive);
    if (first < 0 || last <= first) {
      parent.innerHTML = '<p class="fo-empty">有效记录不足两天</p>';
      state.read(last);
      return;
    }
    start = Math.max(start, first);
    // Both prices share a base of 100 at the first available date of this view.
    let base = start;
    while (base <= last && !positive(g.price[base])) base++;
    if (base > last) {
      parent.innerHTML='<p class="fo-empty">本期无有效净值</p>';
      state.read(last);
      return;
    }
    const day = Math.min(last,Math.max(start,state.day ?? last));
    const width = Math.max(236, Math.floor(parent.clientWidth) || 360);
    const compact = width < 500;
    const marks = events.filter(e=>e.index>=start).map(e=>({at:e.index-start,amount:e.amount}));
    const price = g.price.slice(start).map(v=>positive(v)?100*(v/g.price[base]):null);
    const index = benchmark.slice(start).map((v,i)=>start+i<base?null:100*(v/benchmark[base]));
    const panels = [
      {title:'ETF 走势',type:'price',v:price,extra:index,h:compact?125:163},
      {title:'20 日净申购占比',type:'ratio',v:rolling.slice(start),h:compact?80:106},
      {title:'每日净申购',type:'bars',v:g.flow.slice(start),h:compact?72:92}
    ];
    if (state.more) panels.push(
      {title:'份额指数',type:'stock',v:g.stock.slice(start),h:95},
      {title:'近一年份额分位',type:'position',v:position.slice(start),h:87},
      {title:'累计净申购',type:'sum',v:cumulative.slice(start),h:95});
    const parts = panels.map(p=>plot(width,p.h,p.v,{...p,events:marks}));
    const axis = parts[0].x;
    const ticks = compact ? [0,.5,1] : [0,.25,.5,.75,1];
    const horizontal = (last-start<4?[0,1]:ticks).map(k=>{
      const j = Math.round(k*(last-start));
      return label(axis(j),14,dates[start+j].slice(2).replaceAll('-','/'),k===0?'start':k===1?'end':'middle');
    }).join('');
    parent.innerHTML = panels.map((p,j)=>`
      <div class="fo-plot">
        <div class="fo-flex fo-caption">
          <span>${j===0?'<i class="fo-chipline"></i>':''}${p.title}${j===0?'<span class="fo-bench">沪深300</span>':''}</span>
          <span class="fo-value"></span>
        </div>
        ${parts[j].html}
      </div>`).join('') + `<svg class="fo-axis" viewBox="0 0 ${width} 20" width="${width}" height="20" aria-hidden="true">${horizontal}</svg>`;
    const nodes = [...parent.querySelectorAll('.fo-plot')];
    const show = i => {
      state.day = Math.min(last, Math.max(start,i));
      const j = state.day - start;
      for (const [k, panel] of parts.entries()) {
        nodes[k].querySelector('.fo-value').innerHTML = describe(panels[k].type,panels[k].v[j],index[j],state.day);
        if (!panel.y) continue;
        const x = panel.x(j), val = panel.values[j];
        const dot = number(val) && panels[k].type !== 'bars'
          ? `<circle cx="${x}" cy="${panel.y(val)}" r="3.25" fill="${panels[k].type==='ratio'?color(val):blue}" stroke="var(--panel)" stroke-width="1.2"/>` : '';
        nodes[k].querySelector('.fo-marker').innerHTML = line(x,panel.top,x,panel.bottom,gray,'opacity=".7" stroke-dasharray="2 2"') + dot;
      }
      state.read(state.day);
      parent.setAttribute('aria-valuetext',dates[state.day]);
      parent.setAttribute('aria-valuenow',String(state.day));
    };
    show(day);
    parent.setAttribute('aria-valuemin',String(start));
    parent.setAttribute('aria-valuemax',String(last));
    const pick = e => {
      const box = parent.getBoundingClientRect(), ref = parts[0];
      let local = ((e.clientX-box.left)*width/box.width-ref.left)/ref.step;
      const hit = marks.reduce((best,e)=>Math.abs(e.at-local)<Math.min(5/ref.step,Math.abs((best?.at??Infinity)-local))?e:best,null);
      if (hit && e.type==='pointerdown') local=hit.at;
      show(start + Math.round(local));
    };
    parent.onpointerdown = e => { if(e.button===0) {parent.setPointerCapture?.(e.pointerId);pick(e);} };
    parent.onpointermove = e => { if (e.buttons===1) pick(e); };
    parent.onkeydown = e => {
      const keys = {ArrowLeft:state.day-1,ArrowRight:state.day+1,Home:start,End:last};
      if (Object.hasOwn(keys,e.key)) {e.preventDefault();show(keys[e.key]);}
    };
  }

  function paths(parent, summary, h) {
    if (!summary.count) { parent.innerHTML='<div class="fo-empty">这一期限暂无已满且连续的样本</div>'; return; }
    const curves = summary.items.map(v=>v.path);
    const average = Array.from({length:h+1},(_,j)=>mean(curves.map(v=>v[j])));
    const width = Math.max(236, Math.floor(parent.clientWidth)||360);
    const chart = plot(width,146,average,{type:'paths',paths:curves,title:'异动后累计涨跌幅百分比'});
    const ticks = [0,Math.round(h/2),h].map(t=>label(chart.x(t),14,t+'日',t===0?'start':t===h?'end':'middle')).join('');
    parent.innerHTML=chart.html+`<svg viewBox="0 0 ${width} 20" width="${width}" height="20" aria-hidden="true">${ticks}</svg>`;
  }
  scope.FlowObserveCharts = Object.freeze({timeline, paths});
})(window);
