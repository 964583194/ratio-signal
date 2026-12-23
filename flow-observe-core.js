/* Pure calculations for the read-only board. Money in 亿元, returns in percent. */
(function (scope) {
  'use strict';
  const number = Number.isFinite;
  const positive = x => number(x) && x > 0;
  const delta = (a, b) => positive(a) && positive(b) ? (a / b - 1) * 100 : null;
  const mean = a => a.length ? a.reduce((s, x) => s + x, 0) / a.length : null;
  const horizons = [5, 20, 60, 120];

  function median(a) {
    if (!a.length) return null;
    const b = [...a].sort((x, y) => x - y);
    return (b[(b.length - 1) >> 1] + b[b.length >> 1]) / 2;
  }

  function validate(data, archive = false) {
    const fail = () => { throw Error('观察数据未通过日期或完整性检查'); };
    if (!data || !Array.isArray(data.dates) || !data.dates.length || !data.groups) fail();
    const { dates, groups, benchmark } = data;
    const n = dates.length;
    if (n > 30000 || !Array.isArray(benchmark) || benchmark.length !== n || !benchmark.every(positive)) fail();
    if (dates.some((d, i) => typeof d!=='string' || !/^\d{4}-\d\d-\d\d$/.test(d) || isNaN(Date.parse(d)) || new Date(d).toISOString().slice(0,10)!==d || (i && d <= dates[i-1]))) fail();
    const all = Object.values(groups);
    if (!all.length) fail();
    for (const g of all) {
      if (!g || !Array.isArray(g.codes) || !g.codes.length || g.codes.some(k=>typeof k!=='string')) fail();
      if (archive && !['行业','宽基','红利'].includes(g.kind)) fail();
      for (const k of ['flow', 'size', 'stock', 'price']) {
        if (!Array.isArray(g[k]) || g[k].length !== n || g[k].some(x => x !== null && !number(x))) fail();
      }
    }
    if (!archive) {
      if (typeof data.latest!=='string' || !/^\d{4}-\d\d-\d\d$/.test(data.latest) ||
          !Number.isInteger(data.latestCoverage) || data.latestCoverage<0 || data.latestCoverage>data.total ||
          ![1, 2].includes(data.schema) || dates[n-1] !== data.date || data.latest < data.date ||
          data.total !== all.length || all.filter(g => number(g.flow[n-1])).length !== data.coverage) fail();
      if (data.coverage < .85*data.total) fail();
      if (data.history && validate(data.history,true).dates.at(-1)>data.date) fail();
    }
    return data;
  }

  // Prefix counts keep a real zero distinct from a missing observation.
  function series(g, benchmark) {
    const n = g.price.length;
    const money = [0], gaps = [0], holes = [0], windows = new Map();
    const position = [], cumulative = [], rolling = [];
    let running = 0;
    for (let i = 0; i < n; i++) {
      const f = g.flow[i], known = number(f);
      money.push(money[i] + (known ? f : 0));
      gaps.push(gaps[i] + (known ? 0 : 1));
      holes.push(holes[i] + (positive(g.price[i]) ? 0 : 1));
      running = known ? running + f : 0;
      cumulative.push(known ? running : null);
      const sample = i >= 249 ? g.stock.slice(i - 249, i + 1) : [];
      position.push(sample.length === 250 && sample.every(positive)
        ? sample.filter(x => x <= g.stock[i]).length * 100 / 250 : null);
    }
    const change = (start, end) => start >= 0 && end >= start && end < n &&
      holes[end + 1] === holes[start] ? delta(g.price[end], g.price[start]) : null;

    function metric(i, w) {
      if (!Number.isInteger(i) || !Number.isInteger(w) || w < 1 || i < w || i >= n) return null;
      const j = i - w;
      if (!positive(g.size[j]) || gaps[i + 1] !== gaps[j + 1]) return null;
      const amount = Math.round((money[i + 1] - money[j + 1]) * 1e6) / 1e6;
      return { amount, ratio: 100 * amount / g.size[j], ret: change(j, i), pre: change(j - 20, j) };
    }
    for (let i = 0; i < n; i++) rolling.push(metric(i, 20)?.ratio ?? null);

    // Only compare with past windows ending on/before the current window's first base day.
    function analyze(w) {
      if (windows.has(w)) return windows.get(w);
      const values = Array.from({ length: n }, (_, i) => metric(i, w));
      const events = [];
      let previous = -Infinity, direction = 0;
      for (let i = 0; i < n; i++) {
        const m = values[i];
        if (!m) continue;
        let below = 0, above = 0, count = 0;
        for (let j = Math.max(w, i - w - 119); j <= i - w; j++) {
          if (!values[j]) continue;
          count++;
          if (values[j].ratio < m.ratio) below++;
          if (values[j].ratio > m.ratio) above++;
        }
        m.index = i;
        m.count = count;
        m.strength = count >= 100 ? (m.amount > 0 ? below : above) / count : null;
        m.extreme = !!m.amount && number(m.strength) && m.strength >= (w === 1 ? .95 : .9);
        if (!m.extreme) continue;
        const sign = Math.sign(m.amount);
        if (sign !== direction || i - previous > w) events.push({ ...m, last: i });
        else events[events.length - 1].last = i;
        previous = i;
        direction = sign;
      }
      const result = { values, events };
      windows.set(w, result);
      return result;
    }

    function outcome(i, h) {
      const start = i + 2, end = start + h;
      if (end >= n) return { status: '未满' };
      const ret = change(start, end);
      if (!number(ret)) return { status: '缺数' };
      const path = g.price.slice(start, end + 1).map(v => delta(v, g.price[start]));
      return { status: '完成', ret, path, high: Math.max(...path), low: Math.min(...path),
        excess: ret - delta(benchmark[end], benchmark[start]) };
    }
    function stats(events, h) {
      const items = events.map(e => outcome(e.index, h)).filter(a => number(a.ret));
      const count = items.length, returns = items.map(a => a.ret);
      const positiveRate = a => a.length ? 100 * a.filter(x => x > 0).length / a.length : null;
      return { count, items, avg: mean(returns), median: median(returns), up: positiveRate(returns),
        beat: positiveRate(items.map(x => x.excess)), high: mean(items.map(x => x.high)),
        low: mean(items.map(x => x.low)) };
    }
    return { n, g, benchmark, rolling, position, cumulative, metric, change, analyze, outcome, stats };
  }

  function phase(m) {
    if (!number(m?.pre) || !number(m?.ret)) return '资料不足';
    const label = x => x < 0 ? '跌' : x > 0 ? '涨' : '平';
    return label(m.pre) + '→' + label(m.ret);
  }

  function privateRows(input, names) {
    if (!input || input.schema !== 1 || !input.groups) throw Error('请使用历史研究 JSON 文件');
    const result = Object.create(null);
    for (const [name, methods] of Object.entries(input.groups)) {
      if (!names.includes(name) || !methods || typeof methods !== 'object') continue;
      const rows = Object.create(null);
      for (const [method, entry] of Object.entries(methods)) {
        if (number(entry?.ret) && number(entry?.dd)) rows[method.slice(0, 80)] = { ret: entry.ret, dd: entry.dd };
      }
      if (Object.keys(rows).length) result[name] = rows;
    }
    if (!Object.keys(result).length) throw Error('未找到与板块匹配的历史结果');
    return result;
  }
  const api = { number, positive, delta, mean, horizons, series, phase, validate, privateRows };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else scope.FlowObserveCore = Object.freeze(api);
})(typeof window === 'object' ? window : null);
